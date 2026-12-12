"""Builds the synthetic demo vault used for screenshots and for the report evaluation (evals/report_eval.py).

Three course chapters are generated as real PDF files and imported through sa.ingest, exactly like an upload in
the app, plus a synthetic academic record (no real student data).

    uv run python evals/demo_vault.py <empty folder>
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sa import graduation, ingest, tools  # noqa: E402


def pdf(pages: list[tuple[str, list[str]]]) -> bytes:
    def esc(t): return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    kids = []
    for title, lines in pages:
        ops = [f"BT /F2 20 Tf 60 740 Td ({esc(title)}) Tj ET"]
        y = 700
        for ln in lines:
            ops.append(f"BT /F1 13 Tf 70 {y} Td ({esc(ln)}) Tj ET"); y -= 24
        stream = "\n".join(ops)
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        cid = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {cid} 0 R "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell()); out.write(f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1"))
    x = out.tell()
    out.write(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{o:010d} 00000 n \n" for o in offs).encode())
    out.write(f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode())
    return out.getvalue()

AI = [
 ("Chapter 3: Informed Search", ["Lecture 6 - Artificial Intelligence (CS 461)", "Topics: heuristics, greedy best-first search, A* search,", "admissibility and consistency, designing heuristics."]),
 ("Heuristic functions", ["A heuristic h(n) estimates the cost from node n to the nearest goal.", "h(n) = 0 at every goal node.", "Example: straight-line distance to Bucharest in the Romania map.", "A good heuristic is cheap to compute and close to the true cost."]),
 ("Greedy best-first search", ["Expands the node that appears closest to the goal: f(n) = h(n).", "Fast in practice, but it is NOT optimal and NOT complete", "in infinite spaces (it can get stuck in loops)."]),
 ("A* search", ["Evaluation function: f(n) = g(n) + h(n).", "g(n) = cost so far to reach n; h(n) = estimated cost to the goal.", "A* expands the node with the lowest f(n).", "A* is complete and optimal when h is admissible (tree search)."]),
 ("Admissible heuristics", ["h is admissible if it never overestimates: h(n) <= h*(n) for every n.", "Example: straight-line distance never overestimates road distance.", "Admissible heuristics are optimistic by nature."]),
 ("Consistent heuristics", ["h is consistent if h(n) <= c(n, a, n') + h(n') for every successor n'.", "Every consistent heuristic is also admissible.", "With a consistent h, A* graph search is optimal and f never decreases."]),
 ("Designing heuristics: 8-puzzle", ["h1 = number of misplaced tiles.", "h2 = total Manhattan distance of the tiles from their goal squares.", "h2 dominates h1 (h2 >= h1), so A* with h2 expands fewer nodes.", "Relaxed problems are a systematic way to invent admissible heuristics."]),
]
DS = [
 ("Chapter 5: AVL Trees", ["Data Structures (CS 214)", "Topics: balance factor, rotations, insertion, complexity."]),
 ("Balance factor", ["An AVL tree is a binary search tree that stays height-balanced.", "Balance factor = height(left subtree) - height(right subtree).", "Every node must have a balance factor of -1, 0 or +1."]),
 ("Rotations", ["Single right rotation fixes a Left-Left imbalance.", "Single left rotation fixes a Right-Right imbalance.", "Left-Right case: left rotation on the child, then right rotation.", "Right-Left case: right rotation on the child, then left rotation."]),
 ("Insertion", ["Insert as in a normal BST, then walk back up to the root.", "Update heights and rebalance the first unbalanced node found.", "At most one (single or double) rotation is needed per insertion."]),
 ("Complexity", ["Height of an AVL tree with n nodes is O(log n).", "Search, insertion and deletion all run in O(log n) time.", "Compared with a plain BST, AVL avoids the O(n) worst case."]),
]
NET = [
 ("Chapter 4: Transport Layer", ["Computer Networks (IT241)", "Topics: UDP, TCP, three-way handshake, flow and congestion control."]),
 ("UDP", ["User Datagram Protocol: connectionless, no handshake, no delivery guarantee.", "Header is only 8 bytes: source port, destination port, length, checksum.", "Used by DNS, streaming and online games, where low delay matters more than reliability."]),
 ("TCP", ["Transmission Control Protocol: connection-oriented, reliable, in-order byte stream.", "Uses sequence numbers, acknowledgements and retransmission on timeout.", "Header is at least 20 bytes."]),
 ("Three-way handshake", ["1. Client sends SYN with an initial sequence number.", "2. Server replies SYN-ACK.", "3. Client sends ACK; the connection is established.", "Closing uses FIN and ACK segments from each side."]),
 ("Flow control", ["The receiver advertises a receive window (rwnd) in every segment.", "The sender never has more unacknowledged data in flight than rwnd.", "This prevents a fast sender from overflowing a slow receiver's buffer."]),
 ("Congestion control", ["The sender keeps a congestion window (cwnd).", "Slow start: cwnd doubles every RTT until it reaches ssthresh.", "Congestion avoidance: cwnd grows by 1 MSS per RTT (additive increase).", "On loss, cwnd is cut (multiplicative decrease): AIMD."]),
]


DATA_MD = """# DATA.MD - College Data (demo)

## Current Semester (Fall 2026)
| Course | Code | Credit hours |
|---|---|---|
| Artificial Intelligence | CS461 | 3 |
| Data Structures | CS214 | 3 |
| IT Project Management | IT411 | 3 |
| Graduation Project 2 | IT499 | 4 |

## Exams & Deadlines
| Date | Subject | Status |
|---|---|---|
| 2026-12-20 | Artificial Intelligence final | Upcoming |
| 2026-12-24 | Data Structures final | Upcoming |
| 2027-01-05 | IT Project Management final | Upcoming |
| 2027-01-14 | Graduation Project 2 defence | Upcoming |
"""

DECKS = [("Artificial Intelligence", "Chapter 3 - Informed Search", "AI_Ch3_Informed_Search.pdf", AI),
         ("Data Structures", "Chapter 5 - AVL Trees", "DS_Ch5_AVL_Trees.pdf", DS),
         ("Computer Networks", "Chapter 4 - Transport Layer", "NET_Ch4_Transport_Layer.pdf", NET)]


def record() -> dict:
    C = []

    def add(cat, items):
        for cid, name, h, core, grade, sem in items:
            C.append(({"course_id": cid, "course_name": name, "credit_hours": h, "is_core": core, "category": cat}, grade, sem))
    add("University Requirements", [("ARB101","Arabic Language Skills",2,True,"A","Fall 2023"),("ISL101","Islamic Culture 1",2,True,"A+","Fall 2023"),
        ("ISL102","Islamic Culture 2",2,True,"B+","Spring 2024"),("ENG101","English Language 1",3,True,"A","Fall 2023"),("ENG102","English Language 2",3,True,"B+","Spring 2024")])
    add("College Requirements", [("MATH101","Calculus 1",3,True,"B","Fall 2023"),("MATH102","Calculus 2",3,True,"C+","Spring 2024"),
        ("MATH151","Discrete Mathematics",3,True,"B+","Spring 2024"),("STAT101","Probability and Statistics",3,True,"A","Fall 2024"),
        ("PHYS101","General Physics",4,True,"B","Fall 2023"),("CS101","Introduction to Computing",3,True,"A+","Fall 2023"),
        ("CS102","Programming 1",4,True,"A","Spring 2024"),("CS103","Programming 2",4,True,"B+","Fall 2024"),("MATH201","Linear Algebra",3,True,"B","Fall 2024")])
    add("Core Courses", [("IT211","Computer Organization",3,True,"B","Fall 2024"),("IT221","Database Systems",3,True,"A","Spring 2025"),
        ("IT231","Operating Systems",3,True,"B+","Spring 2025"),("IT241","Computer Networks",3,True,"A","Spring 2025"),
        ("IT251","Software Engineering",3,True,"A","Fall 2025"),("IT261","Web Development",3,True,"A+","Fall 2025"),
        ("IT311","Information Security",3,True,"B+","Fall 2025"),("IT321","Human-Computer Interaction",3,True,"A","Spring 2026"),
        ("IT331","Systems Analysis and Design",3,True,"A","Spring 2026"),("IT341","Cloud Computing",3,True,"B+","Spring 2026"),
        ("IT351","Mobile Application Development",3,True,"A","Spring 2026"),("IT398","Graduation Project 1",3,True,"A","Spring 2026"),
        ("CS214","Data Structures",3,True,None,"Fall 2026"),("CS461","Artificial Intelligence",3,True,None,"Fall 2026"),
        ("IT411","IT Project Management",3,True,None,"Fall 2026"),("IT499","Graduation Project 2",4,True,None,"Fall 2026"),
        ("IT421","Machine Learning",3,True,None,None),("IT431","Data Mining",3,True,None,None),("IT441","Network Administration",3,True,None,None),
        ("IT451","IT Ethics and Professional Practice",2,True,None,None)])
    add("Electives", [("IT371","Natural Language Processing",3,False,"A","Fall 2025"),("IT372","Computer Vision",3,False,"F","Fall 2025"),
        ("IT373","Internet of Things",3,False,"B+","Spring 2026"),("IT374","Game Development",3,False,"A","Spring 2026"),
        ("IT375","Big Data Analytics",3,False,"B","Spring 2026"),("IT376","Digital Forensics",3,False,None,None)])
    rec = {"student": {"student_id": "DEMO-0001", "full_name": "Demo Student", "degree_plan_id": "IT-2023", "enrollment_year": 2023},
           "degree_plan": {"plan_id": "IT-2023", "plan_name": "BSc Information Technology (sample plan)", "total_credits": 132, "department": "IT",
                           "categories": [{"name": "University Requirements", "required_credits": 12},
                                          {"name": "College Requirements", "required_credits": 30},
                                          {"name": "Core Courses", "required_credits": 72},
                                          {"name": "Electives", "required_credits": 18}]},
           "courses": [c for c, g, s in C],
           "enrolments": [{"course_id": c["course_id"], "semester": s, "grade": g} for c, g, s in C if s]}
    return rec


def build(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "Data.md").write_text(DATA_MD, encoding="utf-8")
    (root / "MEMORY.MD").write_text("# MEMORY.MD\n## Active Context\n- Preparing for the AI final (20 Dec) and the Data "
                                    "Structures final (24 Dec).\n## Recent Decisions\n## Pending / Follow-up\n"
                                    "## Lessons & Patterns\n", encoding="utf-8")
    sb = tools.Sandbox(root)
    for course, chapter, fname, pages in DECKS:
        print(ingest.import_file(sb, fname, pdf(pages), course, chapter).summary)
    graduation.save_record(root, json.dumps(record()))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
