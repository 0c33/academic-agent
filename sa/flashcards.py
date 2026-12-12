"""Flashcard decks stored in the vault as Markdown (Obsidian Spaced Repetition format: `Question::Answer`).

Decks live in `Flashcards/<deck>.md`. Review progress (Leitner boxes 1-5) is app state, kept in
`.sa/flashcards_progress.json` outside the vault.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

FLASH_DIR = "Flashcards"
MAX_CARDS_PER_CALL = 50


@dataclass
class Card:
    deck: str
    question: str
    answer: str

    @property
    def id(self) -> str:
        return hashlib.sha1(f"{self.deck}\0{self.question}".encode("utf-8")).hexdigest()[:12]


def slug(deck: str) -> str:
    s = re.sub(r"[^\w\- ]+", "", deck, flags=re.UNICODE).strip()
    return re.sub(r"[\s\-]+", "-", s).strip("-") or "deck"


def _one_line(s: str) -> str:
    return re.sub(r"\s*\n\s*", "<br>", str(s).strip().replace("\r", ""))


def parse_deck(text: str, default_name: str) -> tuple[str, list[Card]]:
    lines = text.splitlines()
    name, start = default_name, 0
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                start = j + 1
                break
            m = re.match(r"^deck:\s*(.+)$", lines[j].strip())
            if m:
                name = m.group(1).strip().strip('"')
    cards = []
    for line in lines[start:]:
        if "::" not in line or line.lstrip().startswith("#"):
            continue
        q, a = line.split("::", 1)
        if q.strip() and a.strip():
            cards.append(Card(name, q.strip(), a.strip().replace("<br>", "\n")))
    return name, cards


def save_cards(root: Path, deck: str, cards: list[dict], source: str = "", today: date | None = None) -> str:
    """Append cards to Flashcards/<deck>.md, skipping questions already in the deck. Returns a status line."""
    if not deck or not deck.strip():
        raise ValueError("deck name is empty")
    if not isinstance(cards, list) or not cards:
        raise ValueError("cards must be a non-empty list of {question, answer} objects")
    if len(cards) > MAX_CARDS_PER_CALL:
        raise ValueError(f"at most {MAX_CARDS_PER_CALL} cards per call (got {len(cards)})")
    clean = []
    for i, c in enumerate(cards):
        if not isinstance(c, dict) or not str(c.get("question", "")).strip() or not str(c.get("answer", "")).strip():
            raise ValueError(f"card {i} needs a non-empty 'question' and 'answer'")
        clean.append((_one_line(c["question"]).replace("::", ":"), _one_line(c["answer"])))

    rel = f"{FLASH_DIR}/{slug(deck)}.md"
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: set[str] = set()
    if path.exists():
        _, old = parse_deck(path.read_text(encoding="utf-8"), deck)
        existing = {c.question for c in old}
    else:
        tag = slug(deck).lower()
        src = f"source: \"{source}\"\n" if source else ""
        header = (f"---\ndeck: {deck.strip()}\n{src}created: {(today or date.today()).isoformat()}\n"
                  f"tags: [flashcards]\n---\n#flashcards/{tag}\n\n")
        path.write_text(header, encoding="utf-8")

    new = [(q, a) for q, a in clean if q not in existing]
    seen: set[str] = set()
    new = [(q, a) for q, a in new if not (q in seen or seen.add(q))]
    if new:
        with path.open("a", encoding="utf-8") as f:
            f.write("".join(f"{q}::{a}\n" for q, a in new))
    total = len(existing) + len(new)
    return f"Saved {len(new)} new card(s) to {rel} ({len(clean) - len(new)} duplicate(s) skipped). Deck now has {total} cards."


def load_decks(root: Path) -> dict[str, list[Card]]:
    d = Path(root) / FLASH_DIR
    decks: dict[str, list[Card]] = {}
    if not d.is_dir():
        return decks
    for f in sorted(d.glob("*.md")):
        name, cards = parse_deck(f.read_text(encoding="utf-8", errors="replace"), f.stem)
        if cards:
            decks.setdefault(name, []).extend(cards)
    return decks


class Progress:
    """Leitner boxes: 'Got it' moves a card up a box (max 5), 'Again' sends it back to box 1."""

    def __init__(self, path: Path):
        self.path = Path(path)
        try:
            self.data: dict = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def box(self, card: Card) -> int:
        return int(self.data.get(card.id, {}).get("box", 1))

    def mark(self, card: Card, knew_it: bool) -> None:
        rec = self.data.setdefault(card.id, {"box": 1, "seen": 0})
        rec["box"] = min(5, rec["box"] + 1) if knew_it else 1
        rec["seen"] = rec.get("seen", 0) + 1
        rec["last"] = date.today().isoformat()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")

    def queue(self, cards: list[Card], seed: int | None = None) -> list[Card]:
        """Lowest box first, shuffled within a box."""
        rnd = random.Random(seed)
        shuffled = cards[:]
        rnd.shuffle(shuffled)
        return sorted(shuffled, key=self.box)
