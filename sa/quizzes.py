"""Multiple-choice quizzes stored in the vault as readable Markdown (FR-07).

    Quizzes/<title>.md

    ## Q1. Which node does A* expand?
    - [ ] The deepest node
    - [x] The node with the lowest f(n) = g(n) + h(n)
    - [ ] The node with the lowest h(n)
    > Explanation: A* combines path cost and heuristic.
    > Source: AI · Chapter 4 · p. 9

Scores are app state, kept in `.sa/quiz_results.json` outside the vault.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .flashcards import slug

QUIZ_DIR = "Quizzes"
MAX_QUESTIONS_PER_CALL = 30
LETTERS = "ABCDEF"


@dataclass
class Question:
    text: str
    choices: list[str]
    answer: int                # index into choices
    explanation: str = ""
    cite: str = ""


@dataclass
class Quiz:
    title: str
    path: str
    questions: list[Question] = field(default_factory=list)
    source: str = ""


def _one_line(s) -> str:
    return re.sub(r"\s*\n\s*", " ", str(s or "").strip())


def _answer_index(raw, choices: list[str]) -> int:
    """Accept 'B', 'b)', 1, '1', or the exact choice text: models are not consistent about this."""
    if isinstance(raw, bool):
        raise ValueError("answer must be a letter (A-F)")
    if isinstance(raw, int):
        idx = raw
    else:
        s = str(raw).strip()
        m = re.fullmatch(r"([A-Fa-f])[\).:]?", s)
        if m:
            idx = LETTERS.index(m.group(1).upper())
        elif s.isdigit():
            idx = int(s)
        else:
            norm = [_one_line(c).lower() for c in choices]
            if s.lower() not in norm:
                raise ValueError(f"answer '{s}' is not a letter or one of the choices")
            idx = norm.index(s.lower())
    if not 0 <= idx < len(choices):
        raise ValueError(f"answer {raw!r} is out of range for {len(choices)} choices")
    return idx


def validate(questions) -> list[Question]:
    if not isinstance(questions, list) or not questions:
        raise ValueError("questions must be a non-empty list")
    if len(questions) > MAX_QUESTIONS_PER_CALL:
        raise ValueError(f"at most {MAX_QUESTIONS_PER_CALL} questions per call (got {len(questions)})")
    out = []
    for i, q in enumerate(questions):
        if not isinstance(q, dict):
            raise ValueError(f"question {i} must be an object")
        text = _one_line(q.get("question"))
        choices = [_one_line(c) for c in (q.get("choices") or [])]
        if not text:
            raise ValueError(f"question {i} has no text")
        if not 2 <= len(choices) <= 6 or not all(choices):
            raise ValueError(f"question {i} needs 2-6 non-empty choices")
        if len(set(c.lower() for c in choices)) != len(choices):
            raise ValueError(f"question {i} has duplicate choices")
        out.append(Question(text, choices, _answer_index(q.get("answer"), choices),
                            _one_line(q.get("explanation")), _one_line(q.get("cite"))))
    return out


# Choices whose meaning depends on position stay at the end, in their original order.
_PINNED = re.compile(r"^(all|none|both|neither)\b.*\b(above|these|options|of them)\b|^both [a-f] and [a-f]\b|"
                     r"^[a-f] and [a-f]$|كل ما سبق|جميع ما سبق|لا شيء مما سبق|ليس مما سبق", re.I)
_RNG = random.SystemRandom()  # OS entropy: no seed, no pattern between runs


def permutation(q: Question, rng: random.Random | None = None) -> list[int]:
    """A random order of q's choice indices; pinned choices ('All of the above', ...) stay last."""
    rng = rng or _RNG
    free = [i for i, c in enumerate(q.choices) if not _PINNED.search(c.strip())]
    pinned = [i for i in range(len(q.choices)) if i not in free]
    rng.shuffle(free)
    return free + pinned


def shuffled(q: Question, rng: random.Random | None = None) -> Question:
    perm = permutation(q, rng)
    return Question(q.text, [q.choices[i] for i in perm], perm.index(q.answer), q.explanation, q.cite)


def to_markdown(qs: list[Question], start: int = 1) -> str:
    parts = []
    for n, q in enumerate(qs, start):
        lines = [f"## Q{n}. {q.text}"]
        lines += [f"- [{'x' if i == q.answer else ' '}] {c}" for i, c in enumerate(q.choices)]
        if q.explanation:
            lines.append(f"> Explanation: {q.explanation}")
        if q.cite:
            lines.append(f"> Source: {q.cite}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"


def parse_quiz(text: str, default_title: str, path: str = "") -> Quiz:
    quiz = Quiz(default_title, path)
    body = text
    if text.startswith("---"):
        front, _, body = text[3:].partition("\n---")
        for line in front.splitlines():
            k, _, v = line.partition(":")
            if k.strip() == "quiz" and v.strip():
                quiz.title = v.strip().strip('"')
            elif k.strip() == "source":
                quiz.source = v.strip().strip('"')
    cur: dict | None = None

    def flush():
        if cur and len(cur["choices"]) >= 2 and cur["answer"] is not None:
            quiz.questions.append(Question(cur["text"], cur["choices"], cur["answer"], cur["exp"], cur["cite"]))

    for line in body.splitlines():
        m = re.match(r"^##\s+Q\d+[.)]\s*(.+)$", line)
        if m:
            flush()
            cur = {"text": m.group(1).strip(), "choices": [], "answer": None, "exp": "", "cite": ""}
            continue
        if cur is None:
            continue
        m = re.match(r"^\s*-\s*\[([ xX])\]\s*(.+)$", line)
        if m:
            if m.group(1).lower() == "x" and cur["answer"] is None:
                cur["answer"] = len(cur["choices"])
            cur["choices"].append(m.group(2).strip())
        elif line.startswith("> Explanation:"):
            cur["exp"] = line.split(":", 1)[1].strip()
        elif line.startswith("> Source:"):
            cur["cite"] = line.split(":", 1)[1].strip()
    flush()
    return quiz


def save_quiz(root: Path, title: str, questions: list[dict], source: str = "", today: date | None = None,
              rng: random.Random | None = None) -> str:
    """Create Quizzes/<title>.md, or append to it skipping questions it already has.
    Choices are shuffled before saving: models tend to put the right answer in the same few positions."""
    if not title or not title.strip():
        raise ValueError("quiz title is empty")
    qs = [shuffled(q, rng) for q in validate(questions)]
    rel = f"{QUIZ_DIR}/{slug(title)}.md"
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[Question] = []
    if path.exists():
        existing = parse_quiz(path.read_text(encoding="utf-8"), title).questions
    else:
        src = f'source: "{source}"\n' if source else ""
        path.write_text(f"---\nquiz: {title.strip()}\n{src}created: {(today or date.today()).isoformat()}\n"
                        f"tags: [quiz]\n---\n# {title.strip()}\n\n", encoding="utf-8")
    seen = {q.text.lower() for q in existing}
    new = []
    for q in qs:
        if q.text.lower() not in seen:
            seen.add(q.text.lower())
            new.append(q)
    if new:
        with path.open("a", encoding="utf-8") as f:
            f.write(("\n" if existing else "") + to_markdown(new, start=len(existing) + 1))
    return (f"Saved {len(new)} new question(s) to {rel} ({len(qs) - len(new)} duplicate(s) skipped). "
            f"Quiz now has {len(existing) + len(new)} questions.")


def load_quizzes(root: Path) -> dict[str, Quiz]:
    d = Path(root) / QUIZ_DIR
    out: dict[str, Quiz] = {}
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.md")):
        q = parse_quiz(f.read_text(encoding="utf-8", errors="replace"), f.stem, f"{QUIZ_DIR}/{f.name}")
        if q.questions:
            out[q.title] = q
    return out


class Results:
    """Score history per quiz."""

    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.data: dict = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def record(self, title: str, score: int, total: int) -> None:
        self.data.setdefault(title, []).append(
            {"score": score, "total": total, "time": datetime.now().isoformat(timespec="minutes")})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def attempts(self, title: str) -> list[dict]:
        return self.data.get(title, [])

    def best(self, title: str) -> float | None:
        runs = self.attempts(title)
        return max(r["score"] / r["total"] for r in runs) if runs else None
