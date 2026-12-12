"""chat(): one Chat Completions call with timeout, retries, fallback models and a token/cost ledger."""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from .config import Settings


class LLMError(RuntimeError):
    """Every model failed; the message says why."""


@dataclass
class Ledger:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0

    def add(self, usage: dict, price_in_per_m: float, price_out_per_m: float) -> None:
        p = int(usage.get("prompt_tokens") or 0)
        c = int(usage.get("completion_tokens") or 0)
        self.calls += 1
        self.prompt_tokens += p
        self.completion_tokens += c
        self.cost += p * price_in_per_m / 1e6 + c * price_out_per_m / 1e6


class LLM:
    def __init__(self, settings: Settings, ledger: Ledger | None = None, retries: int = 3, timeout: int = 120):
        self.s = settings
        self.ledger = ledger or Ledger()
        self.retries = retries
        self.timeout = timeout

    def _headers(self) -> dict:
        h = {"Authorization": f"Bearer {self.s.api_key}", "Content-Type": "application/json"}
        if self.s.provider == "openrouter":
            h["X-Title"] = "Student-Assistant"
        return h

    def chat(self, messages: list[dict], tools: list[dict] | None = None, model: str | None = None) -> dict:
        """Return the assistant message dict. Raises LLMError when all models fail."""
        first = model or self.s.model
        models = [first] + [m for m in self.s.fallbacks if m != first]
        last_err = "no attempt made"
        for m in models:
            payload = {"model": m, "messages": messages}
            if tools:
                payload["tools"] = tools
            for attempt in range(self.retries):
                try:
                    r = requests.post(f"{self.s.base_url}/chat/completions", headers=self._headers(),
                                      json=payload, timeout=self.timeout)
                except requests.RequestException as e:
                    last_err = f"{m}: {type(e).__name__}: {e}"
                    time.sleep(2 ** attempt)
                    continue
                if r.status_code == 429 or r.status_code >= 500:
                    last_err = f"{m}: HTTP {r.status_code}: {r.text[:300]}"
                    time.sleep(2 ** attempt)
                    continue
                if r.status_code >= 400:
                    last_err = f"{m}: HTTP {r.status_code}: {r.text[:300]}"
                    break  # a 4xx won't fix itself; try the next model
                try:
                    data = r.json()
                except ValueError:
                    last_err = f"{m}: response is not JSON: {r.text[:200]}"
                    break
                if data.get("error"):  # OpenRouter sometimes reports errors with HTTP 200
                    last_err = f"{m}: {data['error']}"
                    break
                choices = data.get("choices") or []
                if not choices or not isinstance(choices[0].get("message"), dict):
                    last_err = f"{m}: no choices in response"
                    break
                self.ledger.add(data.get("usage") or {}, self.s.price_in_per_m, self.s.price_out_per_m)
                return choices[0]["message"]
        raise LLMError(f"All models failed. Last error: {last_err}")
