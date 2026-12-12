"""The inner loop: model → tool calls → results, until the model answers or a budget runs out."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .llm import Ledger
from .tools import Registry, err

ChatFn = Callable[[list[dict], list[dict]], dict]
_KEEP = ("role", "content", "tool_calls", "tool_call_id", "name")


@dataclass
class Run:
    final: str
    history: list[dict]
    steps: int
    stopped: str                      # done | max_steps | max_cost
    cost: float
    tool_calls: list[dict] = field(default_factory=list)


def _clean(msg: dict, step: int) -> dict:
    """Keep only standard fields (drops reasoning_content etc.); give every tool call an id."""
    out = {k: msg[k] for k in _KEEP if k in msg and msg[k] is not None}
    out["role"] = "assistant"
    out.setdefault("content", "")
    if out.get("tool_calls"):
        calls = []
        for i, c in enumerate(out["tool_calls"]):
            c = dict(c)
            c.setdefault("type", "function")
            c["id"] = c.get("id") or f"call_{step}_{i}"
            calls.append(c)
        out["tool_calls"] = calls
    else:
        out.pop("tool_calls", None)
    return out


def cap(text: str, limit: int) -> str:
    if limit and len(text) > limit:
        return text[:limit] + f"\n[… {len(text) - limit} chars cut]"
    return text


def audit(path: Path | None, **rec) -> None:
    if not path:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"time": datetime.now().isoformat(timespec="seconds"), **rec}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


def _short_args(args: dict) -> dict:
    return {k: (v[:200] + "…" if isinstance(v, str) and len(v) > 200 else v) for k, v in args.items()}


def run_task(task: str, history: list[dict], registry: Registry, chat: ChatFn, *,
             max_steps: int = 20, max_cost: float = 0.05, ledger: Ledger | None = None,
             permission: Callable[[str, dict], str] | None = None,
             approve: Callable[[str, dict], bool | str] | None = None,
             on_event: Callable[[str, dict], None] | None = None,
             max_result_chars: int = 4000, audit_path: Path | None = None) -> Run:
    history = list(history) + [{"role": "user", "content": task}]
    emit = on_event or (lambda kind, data: None)
    start_cost = ledger.cost if ledger else 0.0
    steps, log, final, stopped = 0, [], "", "done"

    while True:
        spent = (ledger.cost - start_cost) if ledger else 0.0
        if steps >= max_steps:
            stopped, final = "max_steps", f"⚠️ Stopped: step budget reached ({max_steps} steps)."
            break
        if spent > max_cost:
            stopped, final = "max_cost", f"⚠️ Stopped: cost budget reached (${spent:.4f} > ${max_cost})."
            break

        msg = _clean(chat(history, registry.schemas()), steps)
        steps += 1
        history.append(msg)                      # the FULL assistant message, tool_calls included
        calls = msg.get("tool_calls") or []
        if msg.get("content") and calls:
            emit("thought", {"text": msg["content"]})
        if not calls:
            final = msg.get("content") or ""
            break

        for c in calls:
            fn = c.get("function") or {}
            name, raw = fn.get("name", ""), fn.get("arguments") or "{}"
            decision = "allow"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
                if not isinstance(args, dict):
                    raise ValueError("arguments must be a JSON object")
            except (ValueError, TypeError) as e:
                args, result, decision = {}, err(f"arguments are not valid JSON ({e}); resend the call"), "bad_args"
            else:
                decision = permission(name, args) if permission else "allow"
                emit("tool_start", {"name": name, "args": args, "decision": decision})
                if decision == "deny":
                    result = err(f"{name} on '{args.get('path', '')}' is denied by policy (the harness's own files "
                                 "are read-only). Tell Sami instead of retrying.")
                elif decision == "ask":
                    verdict = approve(name, args) if approve else False
                    if verdict is True:
                        decision, result = "approved", registry.call(name, args)
                    elif isinstance(verdict, str):
                        decision, result = "pending", verdict
                    else:
                        decision, result = "rejected", err(f"Sami rejected this {name}. Do not retry it; ask what he wants instead.")
                else:
                    result = registry.call(name, args)
            result = cap(result, max_result_chars)
            history.append({"role": "tool", "tool_call_id": c["id"], "content": result})
            log.append({"name": name, "args": args, "decision": decision, "result_chars": len(result)})
            audit(audit_path, tool=name, args=_short_args(args), decision=decision, result_chars=len(result))
            emit("tool_end", {"name": name, "args": args, "decision": decision, "result": result})

    cost = ((ledger.cost - start_cost) if ledger else 0.0)
    return Run(final, history, steps, stopped, cost, log)


# ---------------------------------------------------------------- compaction

def _size(msgs: list[dict]) -> int:
    return sum(len(str(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or "")) for m in msgs)


def compact(history: list[dict], max_chars: int = 48_000) -> list[dict]:
    """Drop the oldest messages to fit the budget (≈ chars/4 tokens). The kept tail always starts at a
    user message, so it never begins with a tool result or splits tool_calls from their results."""
    has_sys = bool(history) and history[0].get("role") == "system"
    system, rest = history[:1] if has_sys else [], history[1:] if has_sys else history
    if _size(rest) <= max_chars:
        return history
    i = 0
    while i < len(rest) and _size(rest[i:]) > max_chars:
        i += 1
    while i < len(rest) and rest[i].get("role") != "user":
        i += 1
    if i >= len(rest):  # nothing fits: keep from the last user message
        users = [j for j, m in enumerate(rest) if m.get("role") == "user"]
        i = users[-1] if users else len(rest)
    if system:
        note = f"\n\n[Context note: {i} older messages were dropped to fit the context budget.]"
        system = [{**system[0], "content": system[0]["content"] + note}]
    return system + rest[i:]
