import json

import pytest

from sa import quizzes as qz
from sa import rag, tools
from sa.assistant import Assistant

Q1 = {"question": "Which node does A* expand?", "choices": ["Deepest", "Lowest f(n)", "Lowest h(n)", "Random"],
      "answer": "B", "explanation": "A* uses f = g + h.", "cite": "AI · Chapter 4 · p. 9"}
Q2 = {"question": "Admissible means?", "choices": ["Never overestimates", "Always zero", "Consistent"], "answer": 0}


def test_save_parse_roundtrip_and_dedupe(vault):
    msg = qz.save_quiz(vault, "AI Ch4", [Q1, Q2], source="Courses/AI.md")
    assert "Saved 2 new" in msg
    text = (vault / "Quizzes" / "AI-Ch4.md").read_text(encoding="utf-8")
    assert "## Q1. Which node does A* expand?" in text and "- [x] Lowest f(n)" in text  # order is shuffled
    assert "> Source: AI · Chapter 4 · p. 9" in text

    msg = qz.save_quiz(vault, "AI Ch4", [Q1, {**Q2, "question": "What is h(n)?", "answer": "a)"}])
    assert "Saved 1 new" in msg and "1 duplicate" in msg and "3 questions" in msg
    assert "## Q3. What is h(n)?" in (vault / "Quizzes" / "AI-Ch4.md").read_text(encoding="utf-8")

    quiz = qz.load_quizzes(vault)["AI Ch4"]
    assert quiz.source == "Courses/AI.md" and len(quiz.questions) == 3
    q = quiz.questions[0]
    assert q.choices[q.answer] == "Lowest f(n)" and sorted(q.choices) == sorted(Q1["choices"]) and q.explanation == "A* uses f = g + h." and q.cite == "AI · Chapter 4 · p. 9"


@pytest.mark.parametrize("raw,idx", [("B", 1), ("b", 1), ("C)", 2), (0, 0), ("3", 3), ("Lowest h(n)", 2)])
def test_answer_formats(raw, idx):
    assert qz._answer_index(raw, Q1["choices"]) == idx


@pytest.mark.parametrize("bad", [
    [], "nope", [{"question": "x", "choices": ["a"], "answer": "A"}],
    [{"question": "x", "choices": ["a", "b"], "answer": "E"}],
    [{"question": "x", "choices": ["a", "a"], "answer": "A"}],
    [{"question": "", "choices": ["a", "b"], "answer": "A"}],
    [{"question": "x", "choices": ["a", "b"], "answer": True}],
])
def test_invalid_questions_rejected(vault, bad):
    with pytest.raises(ValueError):
        qz.save_quiz(vault, "Q", bad)


def test_results_best(tmp_path):
    r = qz.Results(tmp_path / "r.json")
    assert r.best("Q") is None
    r.record("Q", 3, 6)
    r.record("Q", 5, 6)
    assert qz.Results(tmp_path / "r.json").best("Q") == pytest.approx(5 / 6)


def test_quizzes_not_indexed(vault):
    qz.save_quiz(vault, "Zebra quiz", [{"question": "Zebrafish?", "choices": ["y", "n"], "answer": "A"}])
    assert rag.Index(vault).search("zebrafish") == []


def test_save_quiz_tool_is_a_write_with_schema(vault):
    sb = tools.Sandbox(vault)
    reg = tools.build_registry(tools.VaultTools(sb, rag.Index(sb.root)))
    assert tools.make_permission(reg, sb)("save_quiz", {"title": "x"}) == "ask"
    schema = next(s for s in reg.schemas() if s["function"]["name"] == "save_quiz")["function"]
    assert schema["parameters"]["properties"]["questions"]["items"]["required"] == ["question", "choices", "answer"]
    assert "2 question(s) → Quizzes/AI-Ch4.md" in tools.preview("save_quiz", {"title": "AI Ch4", "questions": [Q1, Q2]})
    err = json.loads(reg.call("save_quiz", {"title": "x", "questions": [{"question": "q", "choices": ["a"], "answer": "A"}]}))
    assert "2-6" in err["error"]


def test_quiz_end_to_end(settings, fake_llm):
    llm = fake_llm([[("search_notes", {"query": "A* search"})],
                    [("save_quiz", {"title": "AI Ch4", "questions": [Q1, Q2], "source": "Courses/AI.md"})],
                    "Your quiz 'AI Ch4' is ready: 2 questions."])
    run = Assistant(settings, chat=llm, approve=lambda n, a: True).ask("quiz me on A*")
    assert run.tool_calls[-1]["decision"] == "approved"
    assert len(qz.load_quizzes(settings.root)["AI Ch4"].questions) == 2


def test_shuffle_keeps_the_right_answer_and_is_uniform():
    import random
    from collections import Counter
    q = qz.Question("q", ["right", "w1", "w2", "w3"], 0)
    rng = random.Random(42)
    pos = Counter()
    for _ in range(4000):
        s = qz.shuffled(q, rng)
        assert s.choices[s.answer] == "right" and sorted(s.choices) == sorted(q.choices)
        pos[s.answer] += 1
    assert set(pos) == {0, 1, 2, 3}
    assert all(800 < n < 1200 for n in pos.values()), pos   # ~1000 each: no position favoured


def test_pinned_choices_stay_last():
    import random
    q = qz.Question("q", ["All of the above", "x", "y", "None of the above"], 1)
    for seed in range(50):
        s = qz.shuffled(q, random.Random(seed))
        assert s.choices[-2:] == ["All of the above", "None of the above"]
        assert s.choices[s.answer] == "x"
    ar = qz.Question("س", ["كل ما سبق", "أ", "ب"], 1)
    assert qz.shuffled(ar, random.Random(1)).choices[-1] == "كل ما سبق"


def test_model_bias_is_removed_on_save(vault):
    """A model that always puts the right answer first must not produce a quiz where it's always A."""
    import random
    qs = [{"question": f"Q{i}?", "choices": ["right", "w1", "w2", "w3"], "answer": "A"} for i in range(20)]
    qz.save_quiz(vault, "Biased", qs, rng=random.Random(7))
    answers = [q.answer for q in qz.load_quizzes(vault)["Biased"].questions]
    assert len(set(answers)) >= 3 and answers.count(0) < 10
