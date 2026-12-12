"""Graduation tracking (FR-04, FR-05): completed and remaining credit hours, computed in code (Algorithm 4.2).

The academic record is imported as JSON into the vault at `Academic/record.json`. Its shape follows the
data dictionary of the report (Student, DegreePlan, Course, CourseEnrolment):

    {
      "student":     {"student_id": "...", "full_name": "...", "degree_plan_id": "IT-2023", "enrollment_year": 2023},
      "degree_plan": {"plan_id": "IT-2023", "plan_name": "...", "total_credits": 132, "department": "IT",
                      "categories": [{"name": "University Requirements", "required_credits": 12}, ...]},
      "courses":     [{"course_id": "IT401", "course_name": "...", "credit_hours": 3, "is_core": true,
                       "category": "Core Courses", "department": "IT"}, ...],
      "enrolments":  [{"course_id": "IT401", "semester": "Fall 2025", "grade": "B+"}, ...]   # grade null = in progress
    }

The language model never does this arithmetic; it only phrases the result.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

RECORD_PATH = "Academic/record.json"
PASSING = {"A+", "A", "B+", "B", "C+", "C", "D+", "D", "P"}   # F, DN, W, IP, null → not earned


class RecordError(ValueError):
    """The record file is missing fields or malformed; the message is shown to the student."""


@dataclass
class CourseRef:
    course_id: str
    course_name: str
    credit_hours: int


@dataclass
class CategoryProgress:
    name: str
    required: int
    done: int
    remaining: int
    missing_core: list[CourseRef] = field(default_factory=list)
    in_progress: list[CourseRef] = field(default_factory=list)


@dataclass
class Progress:
    student: str
    plan_name: str
    total_required: int
    total_done: int
    total_left: int
    in_progress_hours: int
    categories: list[CategoryProgress]
    failed: list[CourseRef] = field(default_factory=list)

    @property
    def percent(self) -> float:
        return self.total_done / self.total_required if self.total_required else 0.0


def validate(data) -> dict:
    if not isinstance(data, dict):
        raise RecordError("the record must be a JSON object")
    for key in ("degree_plan", "courses", "enrolments"):
        if key not in data:
            raise RecordError(f"missing '{key}'")
    plan = data["degree_plan"]
    if not isinstance(plan, dict) or not isinstance(plan.get("total_credits"), int) or plan["total_credits"] <= 0:
        raise RecordError("degree_plan.total_credits must be a positive integer")
    cats = plan.get("categories") or []
    if not isinstance(cats, list) or not all(isinstance(c, dict) and c.get("name") and
                                             isinstance(c.get("required_credits"), int) for c in cats):
        raise RecordError("each degree_plan.categories item needs 'name' and integer 'required_credits'")
    courses = data["courses"]
    if not isinstance(courses, list):
        raise RecordError("'courses' must be a list")
    ids = set()
    for i, c in enumerate(courses):
        if not isinstance(c, dict) or not c.get("course_id") or not isinstance(c.get("credit_hours"), int):
            raise RecordError(f"course {i} needs 'course_id' and integer 'credit_hours'")
        ids.add(c["course_id"])
    if not isinstance(data["enrolments"], list):
        raise RecordError("'enrolments' must be a list")
    for i, e in enumerate(data["enrolments"]):
        if not isinstance(e, dict) or e.get("course_id") not in ids:
            raise RecordError(f"enrolment {i} refers to an unknown course '{(e or {}).get('course_id')}'")
    return data


def parse(text: str) -> dict:
    try:
        return validate(json.loads(text))
    except json.JSONDecodeError as e:
        raise RecordError(f"not valid JSON (line {e.lineno}): {e.msg}") from e


def load_record(root: Path) -> dict | None:
    p = Path(root) / RECORD_PATH
    if not p.is_file():
        return None
    return parse(p.read_text(encoding="utf-8"))


def save_record(root: Path, text: str) -> dict:
    """Validate first, then replace: a bad file never overwrites a good record (TC-08)."""
    data = parse(text)
    p = Path(root) / RECORD_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def compute_progress(record: dict) -> Progress:
    """Algorithm 4.2 ComputeProgress(record, plan)."""
    courses = {c["course_id"]: c for c in record["courses"]}
    ref = lambda cid: CourseRef(cid, courses[cid].get("course_name", cid), courses[cid]["credit_hours"])

    passed: set[str] = set()
    taking: set[str] = set()
    failed: set[str] = set()
    for e in record["enrolments"]:
        g = (e.get("grade") or "").strip().upper()
        if g in PASSING:
            passed.add(e["course_id"])
        elif not g or g == "IP":
            taking.add(e["course_id"])
        else:
            failed.add(e["course_id"])
    taking -= passed                     # a retake in progress after a pass doesn't matter
    failed -= passed | taking            # failed and not yet passed or retaken

    plan = record["degree_plan"]
    cats = plan.get("categories") or [{"name": "All courses", "required_credits": plan["total_credits"]}]
    default_cat = cats[0]["name"] if len(cats) == 1 else None
    out = []
    for cat in cats:
        in_cat = [cid for cid, c in courses.items() if (c.get("category") or default_cat) == cat["name"]]
        done = sum(courses[cid]["credit_hours"] for cid in in_cat if cid in passed)
        out.append(CategoryProgress(
            cat["name"], cat["required_credits"], done, max(0, cat["required_credits"] - done),
            [ref(cid) for cid in in_cat if courses[cid].get("is_core") and cid not in passed],
            [ref(cid) for cid in in_cat if cid in taking]))
    total_done = sum(courses[cid]["credit_hours"] for cid in passed)
    student = (record.get("student") or {}).get("full_name", "")
    return Progress(student, plan.get("plan_name", ""), plan["total_credits"], total_done,
                    max(0, plan["total_credits"] - total_done),
                    sum(courses[cid]["credit_hours"] for cid in taking), out, [ref(cid) for cid in sorted(failed)])


def summary(p: Progress) -> str:
    """Plain-text result for the agent (numbers are exact; the model only rephrases them)."""
    lines = [f"Degree plan: {p.plan_name}" if p.plan_name else "",
             f"Completed {p.total_done} of {p.total_required} credit hours ({p.percent:.0%}); {p.total_left} remaining; "
             f"{p.in_progress_hours} hours in progress this semester."]
    for c in p.categories:
        status = "done" if c.remaining == 0 else f"{c.remaining} remaining"
        line = f"- {c.name}: {c.done}/{c.required} ({status})"
        if c.missing_core:
            line += "; core courses not yet passed: " + ", ".join(f"{r.course_id} {r.course_name}" for r in c.missing_core)
        lines.append(line)
    if p.failed:
        lines.append("Failed and not yet retaken: " + ", ".join(f"{r.course_id} {r.course_name}" for r in p.failed))
    return "\n".join(x for x in lines if x)
