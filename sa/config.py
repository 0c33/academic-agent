"""Settings from the environment (.env). Loaded on demand so tests can override env vars."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
STATE_DIR = PROJECT_DIR / ".sa"          # audit log, flashcard progress (never inside the vault)

# Files the agent must never edit unless started with --allow-self-edit.
PROTECTED = ["main.py", "app.py", "AGENTS.md", "CLAUDE.md", "pyproject.toml", ".env", "sa"]


def _list(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def _env(name: str, default: str) -> str:
    # Strip inline comments ("20   # note") that some .env editors leave in.
    return os.getenv(name, default).split(" #")[0].strip()


@dataclass
class Settings:
    provider: str
    base_url: str
    api_key: str
    model: str
    small_model: str
    fallbacks: list[str]
    root: Path
    tz: str = "Asia/Riyadh"
    max_steps: int = 20
    max_cost: float = 0.05
    max_result_chars: int = 4000
    price_in_per_m: float = 0.0
    price_out_per_m: float = 0.0
    rag_k: int = 5
    auto_rag: bool = False
    embed_url: str = ""             # empty = BM25 only
    embed_model: str = "embedding"
    embed_api_key: str = "none"
    embed_min_sim: float = 0.0
    state_dir: Path = field(default_factory=lambda: STATE_DIR)


def load() -> Settings:
    load_dotenv(PROJECT_DIR / ".env")
    provider = _env("SA_PROVIDER", "openrouter").lower()
    if provider == "openrouter":
        base_url = "https://openrouter.ai/api/v1"
        api_key = _env("OPENROUTER_API_KEY", "")
    else:
        base_url = _env("SA_BASE_URL", "http://localhost:8080/v1").rstrip("/")
        api_key = _env("SA_API_KEY", "none")
    model = _env("SA_MODEL", "google/gemma-4-31b-it:free")
    return Settings(
        provider=provider,
        base_url=base_url,
        api_key=api_key,
        model=model,
        small_model=_env("SA_SMALL_MODEL", model),
        fallbacks=_list(_env("SA_FALLBACKS", "")),
        root=Path(_env("SA_ROOT", "~/Documents/LifeLogs")).expanduser(),
        tz=_env("SA_TZ", "Asia/Riyadh"),
        max_steps=int(_env("SA_MAX_STEPS", "20")),
        max_cost=float(_env("SA_MAX_COST_USD", "0.05")),
        max_result_chars=int(_env("SA_MAX_RESULT_CHARS", "4000")),
        price_in_per_m=float(_env("SA_PRICE_IN_PER_M", "0")),
        price_out_per_m=float(_env("SA_PRICE_OUT_PER_M", "0")),
        rag_k=int(_env("SA_RAG_K", "5")),
        auto_rag=_env("SA_AUTO_RAG", "0") in ("1", "true", "yes"),
        embed_url=_env("SA_EMBED_URL", "").rstrip("/"),
        embed_model=_env("SA_EMBED_MODEL", "embedding"),
        embed_api_key=_env("SA_EMBED_API_KEY", "none"),
        embed_min_sim=float(_env("SA_EMBED_MIN_SIM", "0")),
    )
