import json
from datetime import date

import pytest

from sa import graduation, schedule, tools


def record():
    cat = lambda n, r: {"name": n, "required_credits": r}
    c = lambda cid, name, h, category, core=True: {"course_id": cid, "course_name": name, "credit_hours": h,
                                                   "category": category, "is_core": core}
    return {
        "student": {"student_id": "4400", "full_name": "Test Student", "degree_plan_id": "IT"},
        "degree_plan": {"plan_id": "IT", "plan_name": "BSc IT", "total_credits": 20,
                        "categories": [cat("University", 6), cat("Core", 14)]},
        "courses": [c("ARB101", "Arabic", 3, "University"), c("ISL101", "Islamic Culture", 3, "University"),
                    c("IT101", "Programming", 4, "Core"), c("IT214", "Data Structures", 3, "Core"),
                    c("IT461", "Artificial Intelligence", 3, "Core"), c("IT499", "Graduation Project", 4, "Core")],
        "enrolments": [{"course_id": "ARB101", "grade": "A"}, {"course_id": "ISL101", "grade": "F"},
                       {"course_id": "IT101", "grade": "B+"}, {"course_id": "IT214", "grade": None},
                       {"course_id": "IT461", "grade": "IP"}],
    }


def test_progress_hand_calculated():
    p = graduation.compute_progress(record())
    assert (p.total_done, p.total_left, p.in_progress_hours) == (7, 13, 6)   # ARB101 3 + IT101 4
    uni, core = p.categories
    assert (uni.done, uni.remaining) == (3, 3)
    assert (core.done, core.remaining) == (4, 10)
    assert [r.course_id for r in core.missing_core] == ["IT214", "IT461", "IT499"]
    assert [r.course_id for r in core.in_progress] == ["IT214", "IT461"]
    assert [r.course_id for r in p.failed] == ["ISL101"]                      # F not counted (TC-06)


def test_retake_after_fail_counts_once():
    r = record()
    r["enrolments"].append({"course_id": "ISL101", "grade": "B"})
    p = graduation.compute_progress(r)
    assert p.total_done == 10 and not p.failed


def test_summary_has_exact_numbers():
    s = graduation.summary(graduation.compute_progress(record()))
    assert "Completed 7 of 20 credit hours (35%); 13 remaining" in s
    assert "IT499 Graduation Project" in s


@pytest.mark.parametrize("bad", ["{not json", "[]", json.dumps({"courses": []}),
                                 json.dumps({**record(), "enrolments": [{"course_id": "NOPE"}]})])
def test_invalid_record_rejected_old_kept(tmp_path, bad):
    graduation.save_record(tmp_path, json.dumps(record()))
    with pytest.raises(graduation.RecordError):
        graduation.save_record(tmp_path, bad)
    assert graduation.load_record(tmp_path)["student"]["full_name"] == "Test Student"   # TC-08


def test_tool_without_record_asks_to_import(vault):
    vt = tools.VaultTools(tools.Sandbox(vault), None)
    assert "import" in vt.graduation_status()


def test_parse_slot():
    assert schedule.parse_slot("Sun 16-19") == schedule.Slot("Sun", 16, 19)
    assert schedule.parse_slot("monday 18:00-20:00") == schedule.Slot("Mon", 18, 20)
    assert schedule.parse_slot("الخميس 9-12") == schedule.Slot("Thu", 9, 12)
    for bad in ("Sun", "Xyz 1-2", "Sun 19-16"):
        with pytest.raises(ValueError):
            schedule.parse_slot(bad)


def test_allocation_proportional_to_weight():
    today = date(2026, 12, 1)
    cs = [schedule.StudyCourse("A", "A", 3), schedule.StudyCourse("B", "B", 3, exam=date(2026, 12, 10)),
          schedule.StudyCourse("C", "C", 3, exam=date(2027, 1, 20))]
    plan = schedule.allocate(cs, [schedule.parse_slot("Sun 8-20")], today)   # 12 hours
    assert plan.weights == {"A": 3, "B": 6, "C": 3}                           # exam within 14 days doubles
    assert plan.hours == {"A": 3, "B": 6, "C": 3}
    assert not plan.conflicts


def test_insufficient_time_flags_conflict():
    cs = [schedule.StudyCourse(f"C{i}", f"C{i}", 3) for i in range(5)]
    plan = schedule.allocate(cs, [schedule.parse_slot("Mon 18-19")], date(2026, 12, 1))   # TC-10
    assert sum(plan.hours.values()) == 1
    assert plan.conflicts and "Not enough free time" in plan.conflicts[0]


def test_study_schedule_tool_uses_record_and_exams(vault):
    graduation.save_record(vault, json.dumps(record()))
    (vault / "Data.md").write_text("| 2026-12-08 | IT461 Artificial Intelligence final |\n", encoding="utf-8")
    vt = tools.VaultTools(tools.Sandbox(vault), None, today=lambda: date(2026, 12, 1))
    out = vt.study_schedule(["Sun 16-19", "Tue 16-19"])
    assert "IT461 4h" in out and "IT214 2h" in out                           # 6 hours, weights 6:3
    reg = tools.build_registry(vt)
    schema = next(s for s in reg.schemas() if s["function"]["name"] == "study_schedule")
    assert schema["function"]["parameters"]["properties"]["free_slots"]["type"] == "array"
