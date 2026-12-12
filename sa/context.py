"""Builds the system prompt: AGENTS.md + current date/time + Data.md + MEMORY.MD."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import PROJECT_DIR, Settings


def now(tz: str) -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(tz))
    except Exception:  # Windows without the tzdata package
        if tz == "Asia/Riyadh":
            return datetime.now(timezone(timedelta(hours=3)))
        return datetime.now().astimezone()


def _vault_file(root: Path, name: str) -> str:
    p = root / name
    if not p.is_file():
        return f"({name} not found in the vault; create it when needed.)"
    return p.read_text(encoding="utf-8", errors="replace").strip() or f"({name} is empty.)"


def build(settings: Settings, inject_memory: bool = True) -> str:
    agents = (PROJECT_DIR / "AGENTS.md").read_text(encoding="utf-8")
    t = now(settings.tz)
    parts = [
        agents.strip(),
        f"# NOW\n{t:%A %d %B %Y, %H:%M} ({settings.tz})",
        f'# DATA.MD (Sami\'s college data)\n<file path="Data.md">\n{_vault_file(settings.root, "Data.md")}\n</file>',
    ]
    if inject_memory:
        parts.append(f'# MEMORY.MD (your long-term memory, as of this task)\n<file path="MEMORY.MD">\n'
                     f'{_vault_file(settings.root, "MEMORY.MD")}\n</file>')
    return "\n\n".join(parts)
