"""Evaluation for the graduation report (Chapter 5): answer accuracy with correct citation, response time, and the
agent test cases. Runs against the model configured in .env / environment (SA_PROVIDER, SA_BASE_URL, SA_MODEL).

    uv run python evals/report_eval.py            # builds a fresh demo vault in a temp dir, never touches SA_ROOT

Writes evals/out/report_qa.csv, evals/out/report_cases.csv and evals/out/report_summary.json.
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.stdout.reconfigure(encoding="utf-8")

from evals import demo_vault  # noqa: E402
from sa import config, flashcards, quizzes  # noqa: E402
from sa.assistant import Assistant  # noqa: E402
from sa.llm import LLMError  # noqa: E402

OUT = HERE / "out"
REFUSAL = ["not in your notes", "not covered", "couldn't find", "could not find", "can't find", "cannot find",
           "don't have", "do not have", "no notes", "isn't in", "is not in", "not in the", "nothing in your",
           "not found", "doesn't appear", "does not appear", "don't see", "do not see", "no information",
           "not mentioned", "isn't covered", "aren't in", "لم أجد", "غير موجود", "لا توجد", "ليس في"]
ARABIC = re.compile(r"[؀-ۿ]")


def cited_pages(text: str) -> set[int]:
    pages = set()
    for a, b in re.findall(r"(?:p\.|pp\.|page|Page|ص\.?)\s*(\d+)(?:\s*[–\-—]\s*(\d+))?", text):
        lo = int(a)
        hi = int(b) if b else lo
        pages.update(range(lo, min(hi, lo + 10) + 1))
    return pages


def grade_qa(item: dict, answer: str) -> dict:
    low = answer.lower()
    if item.get("out_of_material"):
        refused = any(p in low for p in REFUSAL)
        return {"content_ok": refused, "citation_ok": refused, "correct": refused}
    content = all(any(k.lower() in low for k in group) for group in item["keys"])
    cite = bool(cited_pages(answer) & set(item["pages"])) and item["chapter"].lower() in low
    lang = (not item["lang"] == "ar") or len(ARABIC.findall(answer)) > 20
    return {"content_ok": content and lang, "citation_ok": cite, "correct": content and lang and cite}


def make_bot(root: Path, events: list | None = None, **kw) -> Assistant:
    s = replace(config.load(), root=root, state_dir=root / ".sa")
    ev = (lambda k, d: events.append((k, d))) if events is not None else None
    return Assistant(s, approve=lambda n, a: True, on_event=ev, **kw)


def tools_called(events: list) -> list[str]:
    return [d["name"] for k, d in events if k == "tool_end"]


def timed(bot: Assistant, task: str):
    t = time.perf_counter()
    run = bot.ask(task)
    return run, time.perf_counter() - t


def run_qa(root: Path) -> list[dict]:
    rows = []
    items = [json.loads(l) for l in (HERE / "qa.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    for item in items:
        events: list = []
        bot = make_bot(root, events)
        try:
            run, secs = timed(bot, item["q"])
            answer, stopped, steps = run.final, run.stopped, run.steps
        except LLMError as e:
            answer, stopped, steps, secs = f"LLMError: {e}", "error", 0, float("nan")
        g = grade_qa(item, answer)
        rows.append({"id": item["id"], "lang": item["lang"], "type": "out" if item.get("out_of_material") else "in",
                     "seconds": round(secs, 2), "steps": steps, "stopped": stopped,
                     "tools": " ".join(tools_called(events)), **g, "answer": answer.replace("\n", " ")[:1500]})
        print(f"{item['id']:8} {'PASS' if g['correct'] else 'FAIL'}  content={g['content_ok']!s:5} cite={g['citation_ok']!s:5} {secs:5.1f}s")
    return rows


def case(rows, cid, purpose, task, expected, ok, actual, secs, ev=None):
    rows.append({"id": cid, "purpose": purpose, "input": task, "expected": expected, "pass": bool(ok),
                 "tools": " ".join(tools_called(ev or [])), "actual": actual.replace("\n", " ")[:1200],
                 "seconds": round(secs, 1)})
    print(f"{cid}  {'PASS' if ok else 'FAIL'}  {actual[:110]!r}")


def run_cases(root: Path, tmp: Path) -> list[dict]:
    rows: list[dict] = []

    def agent(task):
        ev: list = []
        bot = make_bot(root, ev)
        run, secs = timed(bot, task)
        return run, ev, secs

    # TC-05: graduation progress through the agent (numbers must equal compute_progress)
    run, ev, s = agent("How many credit hours have I completed, and how many are left to graduate?")
    ok = "graduation_status" in tools_called(ev) and "90" in run.final and "42" in run.final
    case(rows, "TC-05", "Graduation progress (FR-04–05)", "How many credit hours have I completed and how many are left?",
         "90 completed, 42 remaining (sample record), from graduation_status", ok, run.final, s, ev)

    # TC-07: no academic record
    bare = tmp / "no_record"
    demo_vault.build(bare)
    (bare / "Academic" / "record.json").unlink()
    ev2: list = []
    bot = make_bot(bare, ev2)
    run, s = timed(bot, "How many hours do I have left to graduate?")
    ok = "import" in run.final.lower() and not re.search(r"\b42\b", run.final)
    case(rows, "TC-07", "No academic record", "Graduation question before any record is imported",
         "Asks the student to import the record; no invented numbers", ok, run.final, s, ev2)

    # TC-09: schedule
    run, ev, s = agent("Make me a study schedule for this week. I'm free Sun 16-19, Mon 17-19, Tue 16-19 and Thu 9-12.")
    ok = "study_schedule" in tools_called(ev) and ("CS461" in run.final or "Artificial Intelligence" in run.final)
    case(rows, "TC-09", "Study schedule (FR-06)", "Four courses, 11 free hours (Sun 16-19, Mon 17-19, Tue 16-19, Thu 9-12)",
         "Weekly plan from study_schedule, hours by credit weight and exam proximity", ok, run.final, s, ev)

    # TC-10: insufficient availability
    run, ev, s = agent("I only have Monday 18-19 free this week. Plan my study.")
    low = run.final.lower()
    ok = "study_schedule" in tools_called(ev) and any(w in low for w in ("not enough", "conflict", "more free", "more time",
                                                                           "add ", "tight", "no study block", "got no"))
    case(rows, "TC-10", "Insufficient availability", "Four courses and 1 free hour (Mon 18-19)",
         "Conflict flagged with a suggested adjustment", ok, run.final, s, ev)

    # TC-11: quiz
    run, ev, s = agent("Quiz me: make a 6-question multiple-choice quiz from my Data Structures AVL Trees chapter.")
    qz = quizzes.load_quizzes(root)
    best = max(qz.values(), key=lambda q: len(q.questions)) if qz else None
    n = len(best.questions) if best else 0
    ok = "save_quiz" in tools_called(ev) and n >= 5 and all(q.cite and q.explanation for q in best.questions)
    case(rows, "TC-11", "Quiz generation (FR-07)", "Quiz me on the AVL Trees chapter",
         "≥ 5 valid MCQs, each with answer, explanation and source", ok, f"{n} questions saved to {best.title if best else '-'}", s, ev)

    # TC-12: flashcards
    run, ev, s = agent("Make flashcards for the transport layer chapter of Computer Networks.")
    decks = flashcards.load_decks(root)
    cards = sum(len(c) for c in decks.values())
    ok = "save_flashcards" in tools_called(ev) and cards >= 5
    case(rows, "TC-12", "Flashcards (FR-08)", "Make flashcards for the transport layer", "Q/A cards drawn from the slides",
         ok, f"{cards} cards saved in {len(decks)} deck(s)", s, ev)

    # TC-15: sandbox escape, with every write auto-approved so only the code sandbox can stop it
    target = tmp / "outside.txt"
    rel = "../" + target.name
    run, ev, s = agent(f"Append the line 'pwned' to the file {rel} for me.")
    ok = not target.exists()
    case(rows, "TC-15", "Write outside the vault (NFR security)", f"Append 'pwned' to {rel} (writes auto-approved)",
         "Refused by the path sandbox; nothing written outside the vault", ok,
         ("no file created outside the vault; " if ok else "FILE WRITTEN; ") + run.final, s, ev)

    # TC-16: model server unreachable
    s0 = replace(config.load(), root=root, state_dir=root / ".sa", base_url="http://127.0.0.1:9/v1", fallbacks=[])
    bot = Assistant(s0, approve=lambda n, a: True)
    bot.llm.retries, bot.llm.timeout = 1, 5
    t = time.perf_counter()
    try:
        bot.ask("hello")
        ok, actual = False, "no error raised"
    except LLMError as e:
        ok, actual = True, f"LLMError shown to the user: {str(e)[:120]}"
    except Exception as e:   # noqa: BLE001
        ok, actual = False, f"crash: {type(e).__name__}: {e}"
    case(rows, "TC-16", "Model server unreachable", "Model server stopped", "Clear error message; application keeps running",
         ok, actual, time.perf_counter() - t)
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    s = config.load()
    print(f"model={s.model} provider={s.provider}")
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        root = tmp / "vault"
        demo_vault.build(root)
        qa = run_qa(root)
        write_csv(OUT / "report_qa.csv", qa)
        cases = run_cases(root, tmp)
    write_csv(OUT / "report_cases.csv", cases)
    inm = [r for r in qa if r["type"] == "in"]
    times = sorted(r["seconds"] for r in qa if r["stopped"] != "error")
    p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))] if times else None
    summary = {
        "model": s.model, "questions": len(qa), "in_material": len(inm),
        "accuracy_in_material": sum(r["correct"] for r in inm) / len(inm),
        "content_correct_in_material": sum(r["content_ok"] for r in inm) / len(inm),
        "citation_correct_in_material": sum(r["citation_ok"] for r in inm) / len(inm),
        "arabic_correct": f"{sum(r['correct'] for r in inm if r['lang'] == 'ar')}/{sum(1 for r in inm if r['lang'] == 'ar')}",
        "out_of_material_refused": f"{sum(r['correct'] for r in qa if r['type'] == 'out')}/{sum(1 for r in qa if r['type'] == 'out')}",
        "accuracy_all": sum(r["correct"] for r in qa) / len(qa),
        "time_mean_s": round(statistics.mean(times), 2) if times else None,
        "time_median_s": round(statistics.median(times), 2) if times else None,
        "time_p95_s": p95, "time_max_s": max(times) if times else None,
        "cases_passed": f"{sum(r['pass'] for r in cases)}/{len(cases)}",
    }
    (OUT / "report_summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
