"""Student-Assistant CLI.

    uv run main.py                 # interactive chat
    uv run main.py ask "<task>"    # one task, then exit
    uv run main.py --yes ...       # auto-approve writes (the vault sandbox still applies)
    uv run streamlit run app.py    # web UI (chat, flashcards, note search)
"""
from __future__ import annotations

import argparse
import json
import sys

from sa import tools
from sa.assistant import Assistant
from sa.llm import LLMError


def _print_event(kind: str, data: dict) -> None:
    if kind == "thought":
        print(f"  💭 {data['text'][:300]}")
    elif kind == "tool_start":
        args = json.dumps(data["args"], ensure_ascii=False)
        print(f"  → {data['name']} {args[:160]}{'…' if len(args) > 160 else ''}")
    elif kind == "tool_end":
        res = data["result"]
        mark = "✗" if res.startswith('{"error"') or data["decision"] in ("deny", "rejected") else "←"
        print(f"  {mark} [{data['decision']}] {res[:160].replace(chr(10), ' ')}")


def _approve_cli(auto: bool):
    def approve(name: str, args: dict) -> bool:
        print(f"\n  ✋ Approval needed: {name}\n" + "\n".join("     " + ln for ln in tools.preview(name, args).splitlines()))
        if auto:
            print("     (auto-approved: --yes)")
            return True
        return input("     Approve? [y/N] ").strip().lower() in ("y", "yes")
    return approve


def main() -> int:
    ap = argparse.ArgumentParser(description="Student-Assistant")
    ap.add_argument("command", nargs="?", default="chat", choices=["chat", "ask"])
    ap.add_argument("task", nargs="?", help="task for `ask`")
    ap.add_argument("--yes", action="store_true", help="auto-approve writes inside the vault")
    ap.add_argument("--allow-self-edit", action="store_true", help="allow writes to the harness's own files")
    ap.add_argument("--auto-rag", action="store_true", help="inject top note passages into every task")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Arabic on Windows consoles

    try:
        bot = Assistant(ask_user=lambda q: input(f"\n❓ {q}\n> "), approve=_approve_cli(a.yes), on_event=_print_event,
                        allow_self_edit=a.allow_self_edit, auto_rag=a.auto_rag or None)
    except FileNotFoundError as e:
        print(f"Error: {e}")
        return 1
    print(f"Vault: {bot.s.root} · model: {bot.s.model}")

    def one(task: str) -> None:
        try:
            run = bot.ask(task)
        except LLMError as e:
            print(f"\n❌ {e}")
            return
        print(f"\n{run.final}\n\n  [{run.steps} steps · {run.stopped} · tokens {bot.ledger.prompt_tokens}+{bot.ledger.completion_tokens}]")

    if a.command == "ask":
        if not a.task:
            ap.error("ask needs a task")
        one(a.task)
        return 0

    print("Type a request. /new = fresh conversation, /quit or empty line = exit.")
    while True:
        try:
            task = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not task or task == "/quit":
            break
        if task == "/new":
            bot.reset()
            print("(new conversation)")
            continue
        one(task)
    return 0


if __name__ == "__main__":
    sys.exit(main())
