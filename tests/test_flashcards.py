import pytest

from sa import flashcards as fc


def test_save_parse_and_dedupe(vault):
    msg = fc.save_cards(vault, "AI Final", [
        {"question": "What is A*?", "answer": "Best-first search with f = g + h."},
        {"question": "Admissible?", "answer": "Never overestimates\nthe true cost."},
    ], source="Courses/AI.md")
    assert "Saved 2 new" in msg
    text = (vault / "Flashcards" / "AI-Final.md").read_text(encoding="utf-8")
    assert text.startswith("---\ndeck: AI Final") and "#flashcards/ai-final" in text
    assert "Admissible?::Never overestimates<br>the true cost." in text

    msg = fc.save_cards(vault, "AI Final", [{"question": "What is A*?", "answer": "dup"},
                                            {"question": "BFS?", "answer": "Breadth-first"}])
    assert "Saved 1 new" in msg and "1 duplicate" in msg and "3 cards" in msg

    decks = fc.load_decks(vault)
    assert list(decks) == ["AI Final"]
    assert decks["AI Final"][1].answer == "Never overestimates\nthe true cost."


def test_slug_collapses_separators():
    assert fc.slug("AI Final - Search") == "AI-Final-Search"
    assert fc.slug("  --x--  ") == "x" and fc.slug("???") == "deck"


def test_arabic_deck_name(vault):
    fc.save_cards(vault, "شبكات الفصل ٣", [{"question": "ما هو TCP؟", "answer": "بروتوكول نقل"}])
    assert (vault / "Flashcards" / "شبكات-الفصل-٣.md").exists()
    assert fc.load_decks(vault)["شبكات الفصل ٣"][0].question == "ما هو TCP؟"


@pytest.mark.parametrize("cards", [[], [{"question": "q"}], "nope", [{"question": " ", "answer": "a"}]])
def test_invalid_cards_rejected(vault, cards):
    with pytest.raises(ValueError):
        fc.save_cards(vault, "D", cards)


def test_progress_leitner(tmp_path):
    p = fc.Progress(tmp_path / "p.json")
    a, b = fc.Card("D", "a", "1"), fc.Card("D", "b", "2")
    p.mark(a, True)
    p.mark(a, True)
    assert p.box(a) == 3 and p.box(b) == 1
    assert p.queue([a, b], seed=1)[0] == b          # weakest first
    p.mark(a, False)
    assert fc.Progress(tmp_path / "p.json").box(a) == 1  # persisted, reset by "Again"
