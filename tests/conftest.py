import json
from pathlib import Path

import pytest

from sa.config import Settings


@pytest.fixture
def vault(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    (root / "Courses").mkdir(parents=True)
    (root / "Data.md").write_text("# DATA\n| 2026-12-20 | AI Final |\n", encoding="utf-8")
    (root / "MEMORY.MD").write_text("# MEMORY.MD\n## Active Context\n- Studying for AI final\n", encoding="utf-8")
    (root / "Courses" / "AI.md").write_text(
        "# Artificial Intelligence\n\n## Search\nA* search uses f(n) = g(n) + h(n). "
        "An admissible heuristic never overestimates the cost.\n\n"
        "## Learning\nGradient descent minimises the loss function.\n", encoding="utf-8")
    (root / "Courses" / "Networks.md").write_text(
        "# الشبكات\n\n## بروتوكول TCP\nالبروتوكول يضمن وصول البيانات بالترتيب.\n", encoding="utf-8")
    return root


@pytest.fixture
def settings(vault: Path, tmp_path: Path) -> Settings:
    return Settings(provider="custom", base_url="http://fake", api_key="none", model="fake",
                    small_model="fake", fallbacks=[], root=vault, state_dir=tmp_path / ".sa")


class FakeLLM:
    """Scripted chat(): each item is either a final text or a list of (tool_name, args) calls."""

    def __init__(self, script):
        self.script = list(script)
        self.seen: list[list[dict]] = []

    def __call__(self, messages, schemas):
        self.seen.append([dict(m) for m in messages])
        step = self.script.pop(0)
        if isinstance(step, str):
            return {"role": "assistant", "content": step}
        return {"role": "assistant", "content": None, "reasoning_content": "hidden",
                "tool_calls": [{"id": f"c{len(self.seen)}_{i}", "type": "function",
                                "function": {"name": n, "arguments": a if isinstance(a, str) else json.dumps(a)}}
                               for i, (n, a) in enumerate(step)]}


@pytest.fixture
def fake_llm():
    return FakeLLM
