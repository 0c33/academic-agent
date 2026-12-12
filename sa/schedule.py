"""Weekly study schedule (FR-06): Algorithm 4.3 AllocateStudyBlocks, computed in code.

Study time is shared in proportion to each course's credit hours, doubled for a course whose exam is within
14 days; one-hour blocks are then placed in the student's free slots, always to the course with the most
unassigned hours. Courses that get no block are flagged as a conflict with a suggested adjustment.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]          # Saudi week starts on Sunday
_DAY_ALIASES = {d.lower(): d for d in DAYS} | {
    "sunday": "Sun", "monday": "Mon", "tuesday": "Tue", "wednesday": "Wed", "thursday": "Thu", "friday": "Fri",
    "saturday": "Sat", "الأحد": "Sun", "الاحد": "Sun", "الاثنين": "Mon", "الإثنين": "Mon", "الثلاثاء": "Tue",
    "الأربعاء": "Wed", "الاربعاء": "Wed", "الخميس": "Thu", "الجمعة": "Fri", "السبت": "Sat"}


@dataclass
class StudyCourse:
    code: str
    name: str
    credits: int
    exam: date | None = None


@dataclass
class Slot:
    day: str
    start: int   # hour, 0-23
    end: int     # exclusive

    @property
    def hours(self) -> int:
        return max(0, self.end - self.start)


@dataclass
class Block:
    day: str
    start: int
    course: StudyCourse


@dataclass
class WeekPlan:
    blocks: list[Block]
    hours: dict[str, int]                       # course code → hours assigned
    weights: dict[str, float]
    conflicts: list[str] = field(default_factory=list)

    def markdown(self) -> str:
        out = ["| Day | Time | Course |", "|---|---|---|"]
        for b in self.blocks:
            out.append(f"| {b.day} | {b.start:02d}:00–{b.start + 1:02d}:00 | {b.course.code} {b.course.name} |")
        out.append("")
        out.append("Hours per course: " + ", ".join(f"{c} {h}h" for c, h in self.hours.items()))
        if self.conflicts:
            out.append("⚠️ " + " ".join(self.conflicts))
        return "\n".join(out)


def parse_slot(text: str) -> Slot:
    """'Sun 16-19', 'Monday 18:00-20:00', 'الخميس 9-12' → Slot."""
    m = re.match(r"^\s*(\S+)\s+(\d{1,2})(?::00)?\s*[-–to]+\s*(\d{1,2})(?::00)?\s*$", text.strip())
    if not m:
        raise ValueError(f"can't read slot '{text}'; use e.g. 'Sun 16-19'")
    day = _DAY_ALIASES.get(m.group(1).lower().strip(",")) or _DAY_ALIASES.get(m.group(1).lower()[:3])
    if not day:
        raise ValueError(f"unknown day '{m.group(1)}'")
    start, end = int(m.group(2)), int(m.group(3))
    if not (0 <= start < end <= 24):
        raise ValueError(f"slot '{text}' must have start < end within 0-24")
    return Slot(day, start, end)


def allocate(courses: list[StudyCourse], slots: list[Slot], today: date) -> WeekPlan:
    """Algorithm 4.3."""
    active = [c for c in courses if c.exam is None or c.exam >= today]
    if not active:
        return WeekPlan([], {}, {}, ["No upcoming courses to schedule."])
    weight = {c.code: c.credits * (2 if c.exam and (c.exam - today).days <= 14 else 1) for c in active}
    total_w = sum(weight.values()) or 1
    blocks_free = [(s.day, h) for s in sorted(slots, key=lambda s: (DAYS.index(s.day), s.start))
                   for h in range(s.start, s.end)]
    blocks_free = list(dict.fromkeys(blocks_free))       # overlapping slots count once
    total = len(blocks_free)
    target = {c.code: total * weight[c.code] / total_w for c in active}
    left = dict(target)
    by_code = {c.code: c for c in active}
    soon = lambda c: (c.exam or date.max)
    plan: list[Block] = []
    for day, hour in blocks_free:
        prev = plan[-1].course.code if plan and plan[-1].day == day and plan[-1].start == hour - 1 else None
        # most unassigned hours first; avoid a third consecutive hour of the same course when possible
        order = sorted(active, key=lambda c: (-left[c.code], soon(c), c.code))
        pick = order[0]
        if prev == pick.code and len(plan) >= 2 and plan[-2].course.code == prev and len(order) > 1 and left[order[1].code] > 0:
            pick = order[1]
        left[pick.code] -= 1
        plan.append(Block(day, hour, pick))
    hours = {c.code: sum(1 for b in plan if b.course.code == c.code) for c in active}
    conflicts = []
    starved = [by_code[k] for k, h in hours.items() if h == 0]
    if starved:
        need = len(active) - total
        conflicts.append(f"Not enough free time: {', '.join(c.code for c in starved)} got no study block. "
                         f"Add at least {max(need, len(starved))} more free hour(s) this week, or drop a lower-priority course.")
    for c in active:
        if c.exam and 0 <= (c.exam - today).days <= 7 and hours[c.code] < 2:
            conflicts.append(f"{c.code}'s exam is on {c.exam:%a %d %b}; give it at least 2 hours this week.")
    return WeekPlan(plan, hours, weight, conflicts)


def exams_from_data_md(text: str) -> list[tuple[date, str]]:
    out = []
    for line in text.splitlines():
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", line)
        if m:
            try:
                out.append((date(*map(int, m.groups())), line))
            except ValueError:
                pass
    return out


def courses_from_record(record: dict | None, data_md: str = "") -> list[StudyCourse]:
    """Courses in progress (no grade yet) from the record, with exam dates matched from Data.md lines."""
    if not record:
        return []
    exams = exams_from_data_md(data_md)
    by_id = {c["course_id"]: c for c in record.get("courses", [])}
    from .graduation import PASSING
    passed = {e["course_id"] for e in record.get("enrolments", []) if (e.get("grade") or "").strip().upper() in PASSING}
    out = []
    for e in record.get("enrolments", []):
        if (e.get("grade") or "").strip().upper() not in ("", "IP") or e["course_id"] in passed:
            continue
        c = by_id[e["course_id"]]
        name = c.get("course_name", c["course_id"])
        exam = next((d for d, line in exams if c["course_id"].lower() in line.lower() or name.lower() in line.lower()), None)
        if all(x.code != c["course_id"] for x in out):
            out.append(StudyCourse(c["course_id"], name, c["credit_hours"], exam))
    return out
