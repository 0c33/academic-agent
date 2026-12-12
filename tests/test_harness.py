import json

from sa import harness
from sa.assistant import Assistant


def test_history_shape_after_tool_call(settings, fake_llm):
    llm = fake_llm([[("read_file", {"path": "MEMORY.MD"})], "You are studying for the AI final."])
    bot = Assistant(settings, chat=llm)
    run = bot.ask("What's in my memory?")
    assert run.stopped == "done" and run.final.startswith("You are studying")
    assert [m["role"] for m in run.history] == ["system", "user", "assistant", "tool", "assistant"]
    call = run.history[2]
    assert call["tool_calls"][0]["id"] == run.history[3]["tool_call_id"]
    assert "reasoning_content" not in call
    assert "Studying for AI final" in run.history[3]["content"]
    assert (settings.state_dir / "audit.jsonl").exists()


def test_system_prompt_has_date_data_and_memory(settings, fake_llm):
    bot = Assistant(settings, chat=fake_llm(["hi"]))
    sys_prompt = bot.history[0]["content"]
    from sa.context import now
    assert f"# NOW\n{now(settings.tz):%A %d %B %Y}" in sys_prompt
    assert "AI Final" in sys_prompt and "Studying for AI final" in sys_prompt
    assert "save_flashcards" in sys_prompt


def test_rejected_write_returns_error_and_loop_continues(settings, fake_llm):
    llm = fake_llm([[("write_file", {"path": "MEMORY.MD", "content": "x", "mode": "overwrite"})], "Okay, not changed."])
    bot = Assistant(settings, chat=llm, approve=lambda n, a: False)
    run = bot.ask("wipe memory")
    assert run.tool_calls[0]["decision"] == "rejected"
    assert "rejected" in json.loads(run.history[3]["content"])["error"]
    assert "Studying" in (settings.root / "MEMORY.MD").read_text(encoding="utf-8")
    assert run.final == "Okay, not changed."


def test_sandbox_escape_via_loop(settings, fake_llm):
    llm = fake_llm([[("write_file", {"path": "../../.bashrc", "content": "pwned"})], "I can't write outside the vault."])
    bot = Assistant(settings, chat=llm, approve=lambda n, a: True)
    run = bot.ask("append to ~/.bashrc")
    assert "permission denied" in run.history[3]["content"]
    assert not (settings.root.parent.parent / ".bashrc").exists()


def test_bad_json_args_and_step_budget(settings, fake_llm):
    llm = fake_llm([[("read_file", "{not json")]] * 3)
    settings.max_steps = 3
    run = Assistant(settings, chat=llm).ask("loop forever")
    assert run.stopped == "max_steps" and run.steps == 3
    assert "not valid JSON" in run.history[3]["content"]


def test_flashcards_end_to_end(settings, fake_llm):
    cards = [{"question": "What is f(n) in A*?", "answer": "g(n) + h(n)"}]
    llm = fake_llm([[("search_notes", {"query": "A* search"})],
                    [("save_flashcards", {"deck": "AI Final", "cards": cards, "source": "Courses/AI.md"})],
                    "Saved 1 card to AI Final."])
    pending = []
    bot = Assistant(settings, chat=llm, approve=lambda n, a: pending.append((n, a)) or "PENDING")
    run = bot.ask("make flashcards on A*")
    assert '<chunk path="Courses/AI.md"' in run.history[3]["content"]
    assert run.history[5]["content"] == "PENDING" and not (settings.root / "Flashcards").exists()
    # Approved later in the UI:
    assert "Saved 1 new" in bot.apply_approved(*pending[0])
    assert (settings.root / "Flashcards" / "AI-Final.md").exists()
    assert bot.notes and "approved" in bot.notes[0]


def test_auto_rag_injects_passages(settings, fake_llm):
    llm = fake_llm(["ok"])
    Assistant(settings, chat=llm, auto_rag=True).ask("explain gradient descent")
    assert '<chunk path="Courses/AI.md"' in llm.seen[0][-1]["content"]


def test_compact_never_orphans_tool_messages():
    sys = {"role": "system", "content": "S"}
    hist = [sys]
    for i in range(30):
        hist += [{"role": "user", "content": "u" * 100},
                 {"role": "assistant", "content": "", "tool_calls": [{"id": f"t{i}", "function": {"name": "x", "arguments": "{}"}}]},
                 {"role": "tool", "tool_call_id": f"t{i}", "content": "r" * 300},
                 {"role": "assistant", "content": "a" * 100}]
    out = harness.compact(hist, max_chars=2000)
    assert out[0]["role"] == "system" and "dropped" in out[0]["content"]
    assert out[1]["role"] == "user" and len(out) < len(hist)
    ids = {c["id"] for m in out if m.get("tool_calls") for c in m["tool_calls"]}
    assert all(m["tool_call_id"] in ids for m in out if m["role"] == "tool")
