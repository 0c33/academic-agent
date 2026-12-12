"""Academic Agent — web UI.      uv run streamlit run app.py

Pages: Ask (chat with cited answers) · Flashcards · Quiz · Course library (upload slides) · Search notes.
Every write the agent proposes waits for an Approve click unless auto-approve is on.
"""
from __future__ import annotations

import html
import json
import random
import re
from datetime import date
from pathlib import Path

import streamlit as st

from sa import flashcards, graduation, ingest, quizzes, schedule, tools
from sa.assistant import Assistant
from sa.config import PROJECT_DIR, STATE_DIR
from sa.context import now
from sa.llm import LLMError
from sa.rag import citation

ASSETS = PROJECT_DIR / "assets"
st.set_page_config(page_title="Academic Agent", page_icon=str(ASSETS / "icon.svg"), layout="wide")

# A calm palette: warm paper, sage, lavender, peach.
INK, MUTED, SAGE, LINE = "#2D3A3A", "#7A8783", "#4F7A6E", "#E9E5DC"
SAGE_SOFT, LAV_SOFT, PEACH_SOFT, ROSE_SOFT = "#E3EEE8", "#EFE8F6", "#FBEDE3", "#FBE4E1"
st.markdown(f"""
<style>
  @keyframes aaFade {{ from {{ opacity: 0; transform: translateY(6px); }} to {{ opacity: 1; transform: none; }} }}
  .block-container {{ padding-top: 2.6rem; max-width: 1320px; }}
  h1, h2, h3, h4 {{ letter-spacing: -.01em; }}
  .stButton > button, .stFormSubmitButton > button, [data-testid="stPopover"] button {{ border-radius: 999px; }}

  .aa-hero {{ background: linear-gradient(120deg, {SAGE_SOFT} 0%, {LAV_SOFT} 58%, {PEACH_SOFT} 100%);
             border-radius: 26px; padding: 34px 40px; margin-bottom: 1.5rem; animation: aaFade .5s ease; }}
  .aa-hero h1 {{ color: {INK}; font-size: 2.2rem; font-weight: 700; margin: 0; padding: 0; }}
  .aa-hero p {{ color: #55625F; margin: 10px 0 0; font-size: 1.15rem; line-height: 1.55; }}
  .aa-hero .tip {{ display: inline-block; margin-top: 14px; background: rgba(255,255,255,.65); color: #55625F;
                  border-radius: 999px; padding: 6px 16px; font-size: .98rem; }}

  .aa-stat {{ background: #fff; border: 1px solid {LINE}; border-radius: 22px; padding: 20px 22px; height: 100%;
             box-shadow: 0 2px 12px rgba(45,58,58,.04); animation: aaFade .6s ease; }}
  .aa-stat .i {{ display: inline-flex; width: 38px; height: 38px; border-radius: 10px; align-items: center;
                justify-content: center; font-size: 1.15rem; margin-bottom: 10px; }}
  .aa-stat .v {{ font-size: 2rem; font-weight: 700; color: {INK}; line-height: 1.15; }}
  .aa-stat .l {{ font-size: .95rem; color: {MUTED}; margin-top: 2px; }}

  .aa-srcs {{ margin-top: .5rem; }}
  .aa-srcs .t {{ font-size: .9rem; color: {MUTED}; margin-right: 6px; }}
  .aa-src {{ display: inline-block; background: {LAV_SOFT}; color: #5B4A73; border-radius: 999px;
            padding: 4px 14px; margin: 4px 6px 4px 0; font-size: .92rem; }}

  .aa-card {{ background: #fff; border: 1px solid {LINE}; border-radius: 28px; padding: 46px 44px 40px;
             min-height: 280px; text-align: center; box-shadow: 0 10px 30px rgba(45,58,58,.06);
             position: relative; overflow: hidden; animation: aaFade .45s ease; }}
  .aa-card::before {{ content: ""; position: absolute; inset: 0 0 auto 0; height: 6px;
                     background: linear-gradient(90deg, #9CC5AE, #CDB4DB, #F2C6A0); }}
  .aa-card .meta {{ font-size: .95rem; color: {MUTED}; margin-bottom: 18px; }}
  .aa-card .q {{ font-size: 1.75rem; font-weight: 600; color: {INK}; line-height: 1.45; }}
  .aa-card .a {{ margin-top: 22px; padding-top: 18px; border-top: 2px dotted #CFE0D6; font-size: 1.35rem; color: {SAGE}; }}

  .aa-opt {{ background: #fff; border: 1.5px solid {LINE}; border-radius: 18px; padding: 16px 20px; margin: 10px 0;
            color: {INK}; font-size: 1.12rem; animation: aaFade .3s ease; }}
  .aa-opt b {{ display: inline-block; width: 1.6em; color: {MUTED}; }}
  .aa-opt.ok {{ background: {SAGE_SOFT}; border-color: #9CC5AE; }}
  .aa-opt.bad {{ background: {ROSE_SOFT}; border-color: #EDB3AA; }}
  div[data-testid="stRadio"] [role="radiogroup"] {{ width: 100%; gap: 0; align-items: stretch; }}
  div[data-testid="stRadio"] [role="radiogroup"] > div {{ width: 100%; display: flex; flex-direction: column; align-items: stretch; }}
  div[data-testid="stRadio"] label[data-testid="stRadioOption"] {{ display: flex; box-sizing: border-box; max-width: none; }}
  div[data-testid="stRadio"] label[data-testid="stRadioOption"] {{ background: #fff; border: 1.5px solid {LINE}; border-radius: 16px;
             padding: 16px 20px; margin: 10px 0 0; width: 100%; font-size: 1.12rem; transition: border-color .15s, background .15s; }}
  div[data-testid="stRadio"] label[data-testid="stRadioOption"]:hover {{ border-color: #9CC5AE; background: #FAFCFA; }}
  div[data-testid="stRadio"] label[data-testid="stRadioOption"]:has(input:checked) {{ border-color: {SAGE}; background: {SAGE_SOFT}; }}
  .aa-feedback {{ border-radius: 20px; padding: 18px 22px; margin-top: 14px; line-height: 1.6; font-size: 1.08rem; animation: aaFade .35s ease; }}
  .aa-feedback.ok {{ background: {SAGE_SOFT}; color: #2F5A4E; }}
  .aa-feedback.bad {{ background: {PEACH_SOFT}; color: #7A4B2A; }}

  .aa-chip {{ display: inline-block; background: {SAGE_SOFT}; color: {SAGE}; border-radius: 999px; padding: 3px 12px; font-size: .9rem; }}
  .aa-result {{ background: #fff; border: 1px solid {LINE}; border-radius: 20px; padding: 18px 22px; margin-bottom: 12px;
               animation: aaFade .4s ease; }}
  .aa-result .h {{ font-weight: 600; color: {SAGE}; }}
  .aa-result .s {{ float: right; font-size: .75rem; color: #A8B0AD; }}
  .aa-result .b {{ margin-top: 8px; color: #47534F; font-size: 1.05rem; white-space: pre-wrap; }}

  [data-testid="stChatMessage"] {{ background: #fff; border: 1px solid {LINE}; border-radius: 22px; padding: 1.1rem 1.35rem; font-size: 1.05rem;
                                  animation: aaFade .35s ease; }}
  [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{ background: {LAV_SOFT}; border-color: transparent; }}
  [data-testid="stChatMessage"] h1 {{ font-size: 1.5rem; }}
  [data-testid="stChatMessage"] h2 {{ font-size: 1.3rem; }}
  [data-testid="stChatMessage"] h3 {{ font-size: 1.15rem; }}
  .aa-bar {{ background: #EDEAE2; border-radius: 999px; height: 16px; overflow: hidden; margin: 8px 0 4px; }}
  .aa-bar > div {{ height: 100%; border-radius: 999px; background: linear-gradient(90deg, #7FB39B, {SAGE}); }}
  .aa-bar > div.ip {{ background: repeating-linear-gradient(45deg, #CDB4DB, #CDB4DB 6px, #DCC9E6 6px, #DCC9E6 12px); }}
  .aa-bigbar {{ display: flex; background: #EDEAE2; border-radius: 999px; height: 26px; overflow: hidden; margin: 10px 0 8px; }}
  .aa-bigbar .d {{ background: linear-gradient(90deg, #7FB39B, {SAGE}); }}
  .aa-bigbar .p {{ background: repeating-linear-gradient(45deg, #CDB4DB, #CDB4DB 7px, #DCC9E6 7px, #DCC9E6 14px); }}
  .aa-legend {{ font-size: .95rem; color: {MUTED}; }}
  .aa-legend b {{ display: inline-block; width: 12px; height: 12px; border-radius: 4px; margin: 0 6px 0 14px; vertical-align: -1px; }}
  .aa-cat {{ background: #fff; border: 1px solid {LINE}; border-radius: 20px; padding: 18px 22px; margin-bottom: 12px; animation: aaFade .5s ease; }}
  .aa-cat .top {{ display: flex; justify-content: space-between; font-weight: 700; color: {INK}; font-size: 1.08rem; }}
  .aa-cat .top span {{ color: {MUTED}; font-weight: 600; }}
  .aa-chip {{ display: inline-block; border-radius: 999px; padding: 3px 12px; margin: 6px 6px 0 0; font-size: .9rem; }}
  .aa-chip.miss {{ background: {PEACH_SOFT}; color: #8A5A3B; }}
  .aa-chip.ip {{ background: {LAV_SOFT}; color: #5B4A73; }}
  .aa-chip.fail {{ background: {ROSE_SOFT}; color: #8E3B36; }}
  .aa-chip.ok {{ background: {SAGE_SOFT}; color: #3E6458; }}
  .aa-week {{ display: grid; grid-template-columns: 70px repeat(7, 1fr); gap: 6px; margin-top: 10px; }}
  .aa-week .h {{ text-align: center; font-weight: 700; color: {INK}; padding: 6px 0; }}
  .aa-week .t {{ color: {MUTED}; font-size: .88rem; text-align: right; padding: 8px 8px 0 0; }}
  .aa-week .c {{ min-height: 44px; border-radius: 12px; background: rgba(255,255,255,.55); border: 1px dashed #E3DED3; }}
  .aa-week .b {{ min-height: 44px; border-radius: 12px; padding: 6px 10px; font-size: .9rem; line-height: 1.25;
                color: {INK}; animation: aaFade .5s ease; }}
  .aa-week .b small {{ display: block; color: #55625F; font-size: .78rem; }}
  .stButton > button, .stFormSubmitButton > button {{ min-height: 3rem; font-size: 1.02rem; padding: .5rem 1.3rem; }}
  [data-testid="stSidebarNav"] a span {{ font-size: 1.08rem; }}
  [data-testid="stSidebarNav"] a {{ padding-top: .45rem; padding-bottom: .45rem; }}
  [data-testid="stChatInput"] textarea {{ font-size: 1.08rem; }}
</style>
""", unsafe_allow_html=True)
st.logo(str(ASSETS / "logo.svg"), size="large", icon_image=str(ASSETS / "icon.svg"))

ss = st.session_state
ss.setdefault("chat", [])        # [{"role", "content", "events"}]
ss.setdefault("pending", [])     # [{"name", "args"}]
ss.setdefault("auto_approve", False)
ss.setdefault("events", [])

TOOL_LABELS = {"search_notes": ("🔎", "Searching notes"), "read_file": ("📖", "Reading"), "list_dir": ("📂", "Looking in"),
               "write_file": ("✍️", "Writing"), "replace_in_file": ("✏️", "Editing"), "remove_from_file": ("✂️", "Editing"),
               "make_dir": ("📁", "Creating folder"), "save_flashcards": ("🃏", "Saving flashcards"),
               "save_quiz": ("📝", "Saving quiz")}
TIPS = ["Short, regular sessions beat one long cram.", "Test yourself before re-reading: recall makes it stick.",
        "Review missed cards first; the rest can wait.", "A 5-minute break every 25 minutes keeps you fresh.",
        "Explain it out loud as if teaching a friend.", "Sleep is part of studying, not a break from it.",
        "Start with the chapter you're avoiding; it gets lighter after."]


def esc(s: str) -> str:
    return html.escape(str(s)).replace("\n", "<br>")


# ---------------------------------------------------------------- agent wiring

def _on_event(kind: str, data: dict) -> None:
    ss.events.append((kind, data))
    live = ss.get("live")
    if live is not None and kind == "tool_start":
        icon, label = TOOL_LABELS.get(data["name"], ("🛠️", data["name"]))
        a = data["args"]
        target = a.get("query") or a.get("path") or a.get("deck") or a.get("title") or ""
        live.write(f"{icon} {label} **{target}**" if target else f"{icon} {label}")


def _approve(name: str, args: dict) -> bool | str:
    if ss.auto_approve:
        return True
    ss.pending.append({"name": name, "args": args})
    return (f"PENDING: this {name} was NOT applied yet. It is queued for Sami's approval in the UI. "
            "Tell him what you proposed and that it is waiting for his approval; do not claim it is done.")


if "bot" not in ss:
    try:
        ss.bot = Assistant(approve=_approve, on_event=_on_event)
    except FileNotFoundError as e:
        st.error(f"{e}\n\nCopy `.env.example` to `.env`, set `SA_ROOT` to your vault folder, then reload.")
        st.stop()
bot: Assistant = ss.bot
ROOT = bot.sandbox.root


def run_agent(task: str) -> None:
    ss.events = []
    ss.chat.append({"role": "user", "content": task})
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(task)
    try:
        with st.status("Thinking it through…", expanded=True) as status:
            ss.live = status
            run = bot.ask(task)
            status.update(label=f"Done in {run.steps} step(s)", state="complete", expanded=False)
        answer = run.final or "_(no answer)_"
        if run.stopped != "done":
            answer += f"\n\n`stopped: {run.stopped}`"
    except LLMError as e:
        answer = f"❌ The model is unreachable: {e}"
    finally:
        ss.live = None
    ss.chat.append({"role": "assistant", "content": answer, "events": list(ss.events)})


def sources_from(events: list) -> list[str]:
    out: list[str] = []
    for kind, d in events:
        if kind != "tool_end" or d["decision"] not in ("allow", "approved"):
            continue
        if d["name"] == "search_notes":
            out += re.findall(r'cite="([^"]+)"', d["result"])
        elif d["name"] == "read_file":
            m = re.match(r'<file path="([^"]+)">', d["result"])
            if m:
                out.append(m.group(1))
    return list(dict.fromkeys(out))[:8]


# ---------------------------------------------------------------- shared pieces

def hero(title: str, subtitle: str, tip: str = "") -> None:
    tip_html = f'<div class="tip">🌿 {esc(tip)}</div>' if tip else ""
    st.markdown(f'<div class="aa-hero"><h1>{esc(title)}</h1><p>{esc(subtitle)}</p>{tip_html}</div>', unsafe_allow_html=True)


def stat(col, value, label: str, icon: str = "", tint: str = SAGE_SOFT) -> None:
    ic = f'<div class="i" style="background:{tint}">{icon}</div>' if icon else ""
    col.markdown(f'<div class="aa-stat">{ic}<div class="v">{esc(value)}</div><div class="l">{esc(label)}</div></div>',
                 unsafe_allow_html=True)


def next_exam() -> tuple[str, int] | None:
    p = ROOT / "Data.md"
    if not p.is_file():
        return None
    today, best = now(bot.s.tz).date(), None
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", line)
        if not m:
            continue
        try:
            d = date(*map(int, m.groups()))
        except ValueError:
            continue
        label = re.sub(r"\s*\|\s*", " ", line.replace(m.group(0), "")).strip(" |-")
        label = re.sub(r"\b(Upcoming|TBD)\b|[⏰✅]", "", label).strip() or "Exam"
        if d >= today and (best is None or d < best[0]):
            best = (d, label)
    return (best[1], (best[0] - today).days) if best else None


def chapter_options() -> tuple[list[str], list[str]]:
    lib = ingest.library(ROOT)
    labels = ["All my notes"] + [f"{it.course} · {it.chapter}" for v in lib.values() for it in v]
    paths = [""] + [it.path for v in lib.values() for it in v]
    return labels, paths


def upload_form(key: str) -> None:
    lib = ingest.library(ROOT)
    with st.form(f"upload_{key}", clear_on_submit=True, border=False):
        files = st.file_uploader("Slides or notes", type=["pdf", "pptx", "md", "txt"], accept_multiple_files=True,
                                 help="PDF and PowerPoint (.pptx). Old .ppt files: save as .pptx or PDF first.")
        c1, c2 = st.columns(2)
        existing = c1.selectbox("Course", sorted(lib) or ["General"], index=0)
        new_course = c2.text_input("…or a new course", placeholder="e.g. Artificial Intelligence")
        chapter = st.text_input("Chapter title (optional)", placeholder="e.g. Chapter 4 – Informed Search",
                                help="Defaults to the file name. With several files, each keeps its own file name.")
        go = st.form_submit_button("Add to library", type="primary", icon=":material/upload:", use_container_width=True)
    if not go:
        return
    if not files:
        st.warning("Choose at least one file.")
        return
    course = new_course.strip() or existing
    done = []
    with st.spinner(f"Reading {len(files)} file(s)…"):
        for f in files:
            try:
                done.append(ingest.import_file(bot.sandbox, f.name, f.getvalue(), course, chapter if len(files) == 1 else ""))
            except ingest.IngestError as e:
                st.error(f"**{f.name}**: {e}")
    if done:
        bot.index.refresh()
        n_chunks = sum(1 for c in bot.index.chunks if c.path in {r.path for r in done})
        st.success(f"Added {len(done)} file(s) · {n_chunks} passages ready to search.")
        for r in done:
            st.caption("✓ " + r.summary)
        bot.notes.append("[UI note] Sami uploaded course material: " + "; ".join(f"{r.course} / {r.chapter} → {r.path}" for r in done))


def generate_popover(kind: str) -> None:
    """'New deck' / 'New quiz' popover: pick a chapter, optional topic, count → the agent makes it."""
    labels, paths = chapter_options()
    noun = "flashcards" if kind == "cards" else "quiz questions"
    with st.form(f"gen_{kind}", border=False):
        src = st.selectbox("From", range(len(labels)), format_func=lambda i: labels[i])
        topic = st.text_input("Topic (optional)", placeholder="e.g. heuristics and A*")
        name = st.text_input("Name (optional)")
        n = st.slider(f"Number of {noun}", 5, 30 if kind == "cards" else 15, 10 if kind == "cards" else 6)
        go = st.form_submit_button("Create", type="primary", icon=":material/auto_awesome:", use_container_width=True)
    if go:
        where = f"from the note {paths[src]}" if paths[src] else "from my notes"
        about = f' about "{topic.strip()}"' if topic.strip() else ""
        title = name.strip() or topic.strip() or (labels[src] if paths[src] else "General")
        if kind == "cards":
            run_agent(f'Make {n} flashcards{about} {where} and save them to the deck "{title}".')
        else:
            run_agent(f'Make a {n}-question multiple-choice quiz{about} {where} and save it as "{title}".')
        st.switch_page(PAGES["ask"])


# ---------------------------------------------------------------- Ask

def page_ask() -> None:
    top_l, top_r = st.columns([5, 1], vertical_alignment="bottom")
    with top_r.popover("Upload", icon=":material/upload_file:", use_container_width=True):
        upload_form("ask")

    if not ss.chat:
        hour = now(bot.s.tz).hour
        greet = ("Good morning", "☀️") if hour < 12 else ("Good afternoon", "🌿") if hour < 18 else ("Good evening", "🌙")
        with top_l:
            hero(f"{greet[0]}, Sami {greet[1]}",
                 "What would you like to study today? Ask anything about your courses — answers cite the page they come from.",
                 TIPS[date.today().toordinal() % len(TIPS)])
        lib = ingest.library(ROOT)
        decks = flashcards.load_decks(ROOT)
        qz = quizzes.load_quizzes(ROOT)
        exam = next_exam()
        c = st.columns(4)
        stat(c[0], f"{exam[1]} days" if exam else "—", f"until {exam[0]}" if exam else "add exam dates to Data.md", "⏳", PEACH_SOFT)
        stat(c[1], sum(len(v) for v in lib.values()), f"chapters in {len(lib)} course(s)", "📚", SAGE_SOFT)
        stat(c[2], sum(len(v) for v in decks.values()), f"flashcards in {len(decks)} deck(s)", "🃏", LAV_SOFT)
        stat(c[3], sum(len(q.questions) for q in qz.values()), f"quiz questions in {len(qz)} quiz(zes)", "📝", "#E6F0F5")
        st.write("")
        st.caption("Try one of these")
        prompts = ["How many days until my next exam, and what should I focus on?",
                   "Summarise the most recent chapter I uploaded, with page citations.",
                   "Quiz me: make a 6-question quiz on my latest chapter.",
                   "Plan a relaxed study week around my exams."]
        cols = st.columns(2)
        for i, p in enumerate(prompts):
            if cols[i % 2].button(p, key=f"try{i}", use_container_width=True):
                run_agent(p)
                st.rerun()
    else:
        with top_l:
            st.markdown("### Ask")

    for m in ss.chat:
        avatar = ":material/school:" if m["role"] == "assistant" else ":material/person:"
        with st.chat_message(m["role"], avatar=avatar):
            st.markdown(m["content"])
            if m["role"] == "assistant" and m.get("events"):
                srcs = sources_from(m["events"])
                if srcs:
                    chips = "".join(f'<span class="aa-src" dir="auto">📄 {esc(s)}</span>' for s in srcs)
                    st.markdown(f'<div class="aa-srcs"><span class="t">Sources</span>{chips}</div>', unsafe_allow_html=True)
                tool_events = [d for k, d in m["events"] if k == "tool_end"]
                with st.expander(f"How I got this · {len(tool_events)} step(s)", icon=":material/footprint:"):
                    for d in tool_events:
                        icon = {"allow": "✅", "approved": "✅", "pending": "⏳", "deny": "⛔", "rejected": "🚫"}.get(d["decision"], "•")
                        st.markdown(f"{icon} **{d['name']}** `{json.dumps(d['args'], ensure_ascii=False)[:180]}`")
                        st.code(d["result"][:1200], language=None)

    for i, p in enumerate(list(ss.pending)):
        with st.container(border=True):
            st.markdown(f"**✋ May I save this? · {p['name']}**")
            st.code(tools.preview(p["name"], p["args"]), language=None)
            a, r, _ = st.columns([1, 1, 3])
            if a.button("Approve", key=f"ok{i}", icon=":material/check:", type="primary", use_container_width=True):
                result = bot.apply_approved(p["name"], p["args"])
                ss.pending.pop(i)
                ss.chat.append({"role": "assistant", "content": f"✅ Saved · {result}"})
                st.rerun()
            if r.button("Reject", key=f"no{i}", icon=":material/close:", use_container_width=True):
                bot.reject_pending(p["name"], p["args"])
                ss.pending.pop(i)
                ss.chat.append({"role": "assistant", "content": f"🚫 Not saved ({p['name']})."})
                st.rerun()

    if prompt := st.chat_input("Ask about your courses, exams, projects… or “quiz me on …”"):
        run_agent(prompt)
        st.rerun()


# ---------------------------------------------------------------- Flashcards

def page_cards() -> None:
    hero("Flashcards", "Flip, recall, repeat. The cards you miss come back first, so every round gets easier.")
    decks = flashcards.load_decks(ROOT)
    head_l, head_r = st.columns([4, 1], vertical_alignment="bottom")
    with head_r.popover("New deck", icon=":material/auto_awesome:", use_container_width=True):
        generate_popover("cards")
    if not decks:
        st.info("No decks yet. Use **New deck**, or ask in chat: *make flashcards on …*", icon=":material/style:")
        return
    progress = flashcards.Progress(STATE_DIR / "flashcards_progress.json")
    name = head_l.selectbox("Deck", list(decks), format_func=lambda d: f"{d}  ·  {len(decks[d])} cards")
    cards = decks[name]
    if ss.get("deck") != name or "queue" not in ss:
        ss.deck, ss.queue, ss.flipped = name, [c.id for c in progress.queue(cards)], False
    by_id = {c.id: c for c in cards}
    ss.queue = [cid for cid in ss.queue if cid in by_id]

    boxes = [progress.box(c) for c in cards]
    c = st.columns(3)
    stat(c[0], len(cards), "cards in this deck", "🃏", LAV_SOFT)
    stat(c[1], sum(b >= 4 for b in boxes), "mastered", "🌱", SAGE_SOFT)
    stat(c[2], len(ss.queue), "left this round", "⏳", PEACH_SOFT)
    st.write("")

    _, mid, _ = st.columns([1, 4, 1])
    with mid:
        if not ss.queue:
            st.success("Round complete — nicely done. Take a breath before the next one. 🌿")
            if st.button("Start another round", icon=":material/replay:", type="primary", use_container_width=True):
                ss.queue, ss.flipped = [c.id for c in progress.queue(cards)], False
                st.rerun()
            return
        card = by_id[ss.queue[0]]
        answer = f'<div class="a" dir="auto">{esc(card.answer)}</div>' if ss.flipped else ""
        st.markdown(f'<div class="aa-card"><div class="meta">{esc(name)} · box {progress.box(card)} of 5</div>'
                    f'<div class="q" dir="auto">{esc(card.question)}</div>{answer}</div>', unsafe_allow_html=True)
        st.write("")
        if not ss.flipped:
            if st.button("Show answer", icon=":material/visibility:", type="primary", use_container_width=True):
                ss.flipped = True
                st.rerun()
        else:
            a, b = st.columns(2)
            if a.button("Again", icon=":material/replay:", use_container_width=True):
                progress.mark(card, False)
                ss.queue, ss.flipped = ss.queue[1:] + [card.id], False
                st.rerun()
            if b.button("Got it", icon=":material/check:", type="primary", use_container_width=True):
                progress.mark(card, True)
                ss.queue, ss.flipped = ss.queue[1:], False
                st.rerun()


# ---------------------------------------------------------------- Quiz (report Fig. 3.5)

_RNG = random.SystemRandom()


def _start_quiz(title: str, qs: list, only: list[int] | None = None) -> None:
    """Fresh attempt: questions in a new random order, and every question's choices reshuffled.
    Answers are stored as ORIGINAL choice indices, so scoring and review don't depend on the shuffle."""
    order = list(only if only is not None else range(len(qs)))
    _RNG.shuffle(order)
    perms = {k: quizzes.permutation(qs[k], _RNG) for k in order}
    ss.qz = {"title": title, "order": order, "perms": perms, "i": 0, "checked": False, "answers": {}, "recorded": False}


def page_quiz() -> None:
    hero("Quiz", "One question at a time. After each answer you'll see why — and the page to check it on.")
    all_q = quizzes.load_quizzes(ROOT)
    head_l, head_r = st.columns([4, 1], vertical_alignment="bottom")
    with head_r.popover("New quiz", icon=":material/auto_awesome:", use_container_width=True):
        generate_popover("quiz")
    if not all_q:
        st.info("No quizzes yet. Use **New quiz**, or ask in chat: *quiz me on …*", icon=":material/quiz:")
        return
    results = quizzes.Results(STATE_DIR / "quiz_results.json")
    title = head_l.selectbox("Quiz", list(all_q), format_func=lambda t: f"{t}  ·  {len(all_q[t].questions)} questions")
    quiz = all_q[title]
    qs = quiz.questions
    best = results.best(title)
    c = st.columns(3)
    stat(c[0], len(qs), "questions", "📝", "#E6F0F5")
    stat(c[1], f"{best:.0%}" if best is not None else "—", "best score", "🌟", PEACH_SOFT)
    stat(c[2], len(results.attempts(title)), "attempts", "🔁", SAGE_SOFT)
    st.write("")

    state = ss.get("qz")
    if state and (state["title"] != title or any(k >= len(qs) or len(state["perms"][k]) != len(qs[k].choices)
                                                 for k in state["order"])):
        state = ss.qz = None

    _, mid, _ = st.columns([1, 5, 1])
    with mid:
        if not state:
            st.markdown(f'<div class="aa-card"><div class="meta">ready when you are</div>'
                        f'<div class="q" dir="auto">{esc(title)}</div>'
                        f'<div class="meta" style="margin-top:14px">{len(qs)} questions · about {max(1, len(qs) // 2)} min'
                        f'{" · from " + esc(quiz.source) if quiz.source else ""}</div></div>', unsafe_allow_html=True)
            st.write("")
            if st.button("Start quiz", icon=":material/play_arrow:", type="primary", use_container_width=True):
                _start_quiz(title, qs)
                st.rerun()
            return

        order, i = state["order"], state["i"]
        if i >= len(order):  # ---- results
            right = sum(1 for k, v in state["answers"].items() if v == qs[k].answer)
            total = len(order)
            if not state["recorded"]:
                results.record(title, right, total)
                state["recorded"] = True
            pct = right / total
            mood = ("Excellent — you really know this. 🌟" if pct >= .9 else "Solid work. A quick review and you're there. 🌿"
                    if pct >= .6 else "Good start. The explanations below are where the learning happens. 🌱")
            st.markdown(f'<div class="aa-card"><div class="meta">your score</div><div class="q" style="font-size:2.6rem">'
                        f'{right} / {total}</div><div class="meta" style="margin-top:12px;font-size:.95rem">{mood}</div></div>',
                        unsafe_allow_html=True)
            st.write("")
            missed = [k for k in order if state["answers"].get(k) != qs[k].answer]
            a, b = st.columns(2)
            if a.button("Retry all", icon=":material/replay:", use_container_width=True):
                _start_quiz(title, qs)
                st.rerun()
            if missed and b.button(f"Retry {len(missed)} missed", icon=":material/target:", type="primary", use_container_width=True):
                _start_quiz(title, qs, only=missed)
                st.rerun()
            if missed:
                st.markdown("#### Review")
                for k in missed:
                    q = qs[k]
                    yours = state["answers"].get(k)
                    with st.container(border=True):
                        st.markdown(f"**{q.text}**")
                        st.markdown(f"✗ Your answer: {q.choices[yours]}" if yours is not None else "Skipped")
                        st.markdown(f"✅ **{q.choices[q.answer]}**")
                        if q.explanation:
                            st.caption(q.explanation)
                        if q.cite:
                            st.markdown(f'<span class="aa-src" dir="auto">📄 {esc(q.cite)}</span>', unsafe_allow_html=True)
            return

        # ---- one question
        k = order[i]
        q = qs[k]
        st.progress((i + state["checked"]) / len(order), text=f"Question {i + 1} of {len(order)}")
        st.markdown(f'<div class="aa-card" style="min-height:0;padding:30px 32px"><div class="q" dir="auto">{esc(q.text)}</div></div>',
                    unsafe_allow_html=True)
        perm = state["perms"][k]                      # display position j shows original choice perm[j]
        labels = [f"{quizzes.LETTERS[j]}.  {q.choices[o]}" for j, o in enumerate(perm)]
        if not state["checked"]:
            pick = st.radio("Your answer", range(len(labels)), format_func=lambda j: labels[j], index=None,
                            key=f"pick_{title}_{state['i']}_{k}_{id(state)}", label_visibility="collapsed", width="stretch")
            if st.button("Check answer", icon=":material/check_circle:", type="primary", use_container_width=True,
                         disabled=pick is None):
                state["answers"][k] = perm[pick]
                state["checked"] = True
                st.rerun()
        else:
            pick = state["answers"][k]
            rows = []
            for j, o in enumerate(perm):
                cls = "ok" if o == q.answer else "bad" if o == pick else ""
                mark = " ✓" if o == q.answer else " ✗" if o == pick else ""
                rows.append(f'<div class="aa-opt {cls}" dir="auto"><b>{quizzes.LETTERS[j]}</b>{esc(q.choices[o])}{mark}</div>')
            st.markdown("".join(rows), unsafe_allow_html=True)
            good = pick == q.answer
            msg = "Correct! 🌿" if good else f"Not quite — the answer is <b>{quizzes.LETTERS[perm.index(q.answer)]}</b>."
            exp = f"<br>{esc(q.explanation)}" if q.explanation else ""
            cite = f'<br><span class="aa-src" dir="auto">📄 {esc(q.cite)}</span>' if q.cite else ""
            st.markdown(f'<div class="aa-feedback {"ok" if good else "bad"}">{msg}{exp}{cite}</div>', unsafe_allow_html=True)
            st.write("")
            last = i + 1 >= len(order)
            if st.button("See results" if last else "Next question", icon=":material/arrow_forward:", type="primary",
                         use_container_width=True):
                state["i"] += 1
                state["checked"] = False
                st.rerun()


# ---------------------------------------------------------------- Library

def page_library() -> None:
    hero("Course library", "Drop in your chapter slides (PDF or PowerPoint). Every page is indexed so answers can point back to it.")
    left, right = st.columns([2, 3], gap="large")
    with left:
        with st.container(border=True):
            st.markdown("#### :material/upload_file: Add slides")
            upload_form("library")
    with right:
        lib = ingest.library(ROOT)
        if not lib:
            st.info("Your library is empty. Add your first chapter on the left.", icon=":material/library_books:")
            return
        bot.index.refresh()
        per_file: dict[str, int] = {}
        for ch in bot.index.chunks:
            per_file[ch.path] = per_file.get(ch.path, 0) + 1
        for course in sorted(lib):
            items = lib[course]
            with st.expander(f"**{course}** · {len(items)} chapter(s)", expanded=len(lib) <= 3, icon=":material/school:"):
                for it in items:
                    a, b = st.columns([3, 1], vertical_alignment="center")
                    meta = ([f"{it.pages} pages"] if it.pages else []) + [f"{per_file.get(it.path, 0)} passages"]
                    if it.imported:
                        meta.append(f"added {it.imported}")
                    a.markdown(f"**{it.chapter}**  \n<span class='aa-chip'>{' · '.join(meta)}</span>", unsafe_allow_html=True)
                    with b.popover("Study", icon=":material/auto_awesome:", use_container_width=True):
                        if st.button("Summarise", key=f"sum_{it.path}", icon=":material/summarize:", use_container_width=True):
                            run_agent(f"Summarise {it.path} in 8–12 bullet points with page citations.")
                            st.switch_page(PAGES["ask"])
                        if st.button("Flashcards", key=f"fc_{it.path}", icon=":material/style:", use_container_width=True):
                            run_agent(f'Make 10 flashcards from the note {it.path} and save them to the deck "{course} · {it.chapter}".')
                            st.switch_page(PAGES["ask"])
                        if st.button("Quiz", key=f"qz_{it.path}", icon=":material/quiz:", use_container_width=True):
                            run_agent(f'Make a 6-question multiple-choice quiz from the note {it.path} and save it as "{course} · {it.chapter}".')
                            st.switch_page(PAGES["ask"])


# ---------------------------------------------------------------- Search

def page_search() -> None:
    hero("Search notes", "The same search the agent uses — Arabic and English — with the page each passage comes from.")
    q = st.text_input("Search", placeholder="e.g. admissible heuristic  ·  موعد الاختبار", label_visibility="collapsed")
    if not q.strip():
        return
    hits = bot.index.search(q, 10)
    if not hits:
        st.info("Nothing in your notes matches that yet.")
    for score, c in hits:
        text = c.text if len(c.text) < 600 else c.text[:600] + " …"
        st.markdown(f'<div class="aa-result"><span class="s">relevance {score}</span><div class="h" dir="auto">📄 {esc(citation(c))}</div>'
                    f'<div class="b" dir="auto">{html.escape(text)}</div></div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- Graduation (FR-04, FR-05)

TEMPLATE_RECORD = {
    "student": {"student_id": "", "full_name": "", "degree_plan_id": "IT-2023", "enrollment_year": 2023},
    "degree_plan": {"plan_id": "IT-2023", "plan_name": "BSc Information Technology", "total_credits": 132,
                    "department": "IT", "categories": [{"name": "University Requirements", "required_credits": 12},
                                                       {"name": "Core Courses", "required_credits": 90},
                                                       {"name": "Electives", "required_credits": 30}]},
    "courses": [{"course_id": "IT101", "course_name": "Introduction to Programming", "credit_hours": 3,
                 "is_core": True, "category": "Core Courses", "department": "IT"}],
    "enrolments": [{"course_id": "IT101", "semester": "Fall 2023", "grade": "A"}],
}


def record_uploader(key: str) -> None:
    up = st.file_uploader("Academic record (JSON)", type=["json"], key=key,
                          help="Your courses and grades; a grade of null means the course is in progress.")
    c1, c2 = st.columns(2)
    if c1.button("Import record", type="primary", icon=":material/upload:", disabled=up is None, key=key + "_go",
                 use_container_width=True):
        try:
            graduation.save_record(bot.s.root, up.getvalue().decode("utf-8-sig"))
            st.toast("Record imported", icon="🎓")
            st.rerun()
        except (graduation.RecordError, UnicodeDecodeError) as e:
            st.error(f"Record not imported (your previous record is kept): {e}")
    c2.download_button("Template", json.dumps(TEMPLATE_RECORD, indent=1), "record_template.json",
                       icon=":material/download:", key=key + "_tpl", use_container_width=True)


def chips(refs, cls: str) -> str:
    return "".join(f'<span class="aa-chip {cls}">{esc(r.course_id)} · {esc(r.course_name)} · {r.credit_hours}h</span>'
                   for r in refs)


def page_graduation() -> None:
    try:
        rec = graduation.load_record(bot.s.root)
    except graduation.RecordError as e:
        rec = None
        st.error(f"Your saved record can't be read: {e}")
    if rec is None:
        hero("Graduation progress", "Import your academic record once; hours are then counted exactly, in code.",
             "Download the template, fill in your courses and grades, and import it.")
        record_uploader("rec_first")
        return
    p = graduation.compute_progress(rec)
    who = f"{p.student} · " if p.student else ""
    hero("Graduation progress", f"{who}{p.plan_name}",
         f"{p.total_left} credit hours to go — computed from your record, not guessed by the model.")
    c = st.columns(4)
    stat(c[0], f"{p.total_done}", f"of {p.total_required} hours completed", "✅", SAGE_SOFT)
    stat(c[1], f"{p.total_left}", "hours remaining", "🧭", PEACH_SOFT)
    stat(c[2], f"{p.in_progress_hours}", "hours in progress", "⏳", LAV_SOFT)
    stat(c[3], f"{p.percent:.0%}", "of the degree", "🎓", "#E6EEF6")
    d = 100 * p.total_done / p.total_required
    ip = min(100 - d, 100 * p.in_progress_hours / p.total_required)
    st.markdown(f'<div class="aa-bigbar"><div class="d" style="width:{d:.1f}%"></div><div class="p" style="width:{ip:.1f}%"></div></div>'
                f'<div class="aa-legend"><b style="background:{SAGE};margin-left:0"></b>completed'
                f'<b style="background:#CDB4DB"></b>in progress this semester<b style="background:#EDEAE2"></b>remaining</div>',
                unsafe_allow_html=True)
    st.subheader("By requirement category")
    left, right = st.columns(2, gap="medium")
    for i, cat in enumerate(p.categories):
        pct = 100 * cat.done / cat.required if cat.required else 100
        status = "complete ✓" if cat.remaining == 0 else f"{cat.remaining} h remaining"
        body = ""
        if cat.in_progress:
            body += chips(cat.in_progress, "ip")
        missing = [r for r in cat.missing_core if r not in cat.in_progress]
        if missing:
            body += chips(missing, "miss")
        (left if i % 2 == 0 else right).markdown(
            f'<div class="aa-cat"><div class="top">{esc(cat.name)}<span>{cat.done} / {cat.required} h · {status}</span></div>'
            f'<div class="aa-bar"><div style="width:{min(pct, 100):.1f}%"></div></div>{body}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="aa-legend"><span class="aa-chip ip">in progress</span><span class="aa-chip miss">core course not yet taken</span>'
                + ('<span class="aa-chip fail">failed — retake needed</span>' if p.failed else "") + "</div>", unsafe_allow_html=True)
    if p.failed:
        st.markdown(f"**Failed and not yet retaken** &nbsp; {chips(p.failed, 'fail')}", unsafe_allow_html=True)
    with st.expander("Replace academic record", icon=":material/swap_horiz:"):
        record_uploader("rec_replace")


# ---------------------------------------------------------------- Schedule (FR-06)

COURSE_TINTS = ["#DCEBE2", "#EBE2F4", "#FBE6D6", "#DDE8F3", "#F6E0E4", "#E8EED8"]


def page_schedule() -> None:
    hero("Weekly study plan", "Tell me when you're free; study hours are shared by credit weight, doubled for exams in the next 14 days.",
         "Plans are computed in code (Algorithm 4.3), so the hours always add up.")
    try:
        rec = graduation.load_record(bot.s.root)
    except graduation.RecordError:
        rec = None
    data_md = Path(bot.s.root) / "Data.md"
    courses = schedule.courses_from_record(rec, data_md.read_text(encoding="utf-8") if data_md.is_file() else "")
    if not courses:
        st.info("Import your academic record on the **Graduation** page first — the planner uses your in-progress courses.",
                icon=":material/school:")
        return
    today = now(bot.s.tz).date()
    rows = []
    for c in courses:
        days = (c.exam - today).days if c.exam else None
        rows.append({"Course": f"{c.code} · {c.name}", "Hours": c.credits,
                     "Exam": f"{c.exam:%d %b} · {days} d" if c.exam else "—",
                     "Weight": c.credits * (2 if days is not None and 0 <= days <= 14 else 1)})
    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.subheader("This semester")
        st.dataframe(rows, hide_index=True, use_container_width=True)
    with right:
        st.subheader("When are you free?")
        if "slots" not in ss:
            ss.slots = [{"Day": d, "From": f, "To": t} for d, f, t in
                        [("Sun", 16, 19), ("Mon", 17, 19), ("Tue", 16, 19), ("Wed", 18, 20), ("Thu", 9, 12), ("Sat", 10, 13)]]
        edited = st.data_editor(ss.slots, num_rows="dynamic", hide_index=True, use_container_width=True, key="slots_ed",
                                column_config={"Day": st.column_config.SelectboxColumn(options=schedule.DAYS, required=True),
                                               "From": st.column_config.NumberColumn(min_value=0, max_value=23, step=1, format="%d:00"),
                                               "To": st.column_config.NumberColumn(min_value=1, max_value=24, step=1, format="%d:00")})
        go = st.button("Make my plan", type="primary", icon=":material/auto_awesome:", use_container_width=True)
    if go:
        try:
            slots = [schedule.Slot(r["Day"], int(r["From"]), int(r["To"])) for r in edited
                     if r.get("Day") and r.get("From") is not None and r.get("To") is not None]
            bad = [s for s in slots if not s.hours]
            if bad:
                raise ValueError(f"{bad[0].day}: 'To' must be after 'From'")
            ss.week = schedule.allocate(courses, slots, today)
        except ValueError as e:
            st.error(str(e))
    plan = ss.get("week")
    if not plan:
        return
    st.subheader("Your week")
    tint = {c.code: COURSE_TINTS[i % len(COURSE_TINTS)] for i, c in enumerate(courses)}
    for msg in plan.conflicts:
        st.warning(msg, icon=":material/warning:")
    if plan.blocks:
        hours = sorted({b.start for b in plan.blocks})
        at = {(b.day, b.start): b for b in plan.blocks}
        cells = ['<div></div>'] + [f'<div class="h">{d}</div>' for d in schedule.DAYS]
        for h in range(hours[0], hours[-1] + 1):
            cells.append(f'<div class="t">{h:02d}:00</div>')
            for d in schedule.DAYS:
                b = at.get((d, h))
                cells.append(f'<div class="b" style="background:{tint[b.course.code]}">{esc(b.course.code)}'
                             f'<small>{esc(b.course.name)}</small></div>' if b else '<div class="c"></div>')
        st.markdown(f'<div class="aa-week">{"".join(cells)}</div>', unsafe_allow_html=True)
        summary = " ".join(f'<span class="aa-chip" style="background:{tint[c]}">{esc(c)} · {h} h</span>'
                           for c, h in plan.hours.items())
        st.markdown(f'<div style="margin-top:14px">{summary}</div>', unsafe_allow_html=True)
        if st.button("Save plan to my vault", icon=":material/save:"):
            rel = f"Plans/Study plan {today:%Y-%m-%d}.md"
            path = bot.sandbox.safe(rel)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"# Study plan · week of {today:%d %b %Y}\n\n{plan.markdown()}\n", encoding="utf-8")
            st.toast(f"Saved to {rel}", icon="🗓️")


PAGES = {
    "ask": st.Page(page_ask, title="Ask", icon=":material/forum:", default=True),
    "cards": st.Page(page_cards, title="Flashcards", icon=":material/style:"),
    "quiz": st.Page(page_quiz, title="Quiz", icon=":material/quiz:"),
    "grad": st.Page(page_graduation, title="Graduation", icon=":material/school:"),
    "plan": st.Page(page_schedule, title="Study plan", icon=":material/calendar_month:"),
    "library": st.Page(page_library, title="Course library", icon=":material/library_books:"),
    "search": st.Page(page_search, title="Search notes", icon=":material/search:"),
}
nav = st.navigation({"Study": [PAGES["ask"], PAGES["cards"], PAGES["quiz"]],
                     "Progress": [PAGES["grad"], PAGES["plan"]],
                     "Knowledge": [PAGES["library"], PAGES["search"]]})

# ---------------------------------------------------------------- sidebar (below the page list)

with st.sidebar:
    if ss.pending:
        st.warning(f"{len(ss.pending)} item(s) waiting for your approval in **Ask**", icon=":material/pending_actions:")
    with st.expander("Settings", icon=":material/tune:"):
        ss.auto_approve = st.toggle("Auto-approve saves", value=ss.auto_approve,
                                    help="Off: every write waits for your Approve click. The vault sandbox applies either way.")
        bot.auto_rag = st.toggle("Auto-RAG", value=bot.auto_rag,
                                 help="Also pre-load the top note passages into each message (the agent can always search itself).")
        if st.button("New conversation", icon=":material/add_comment:", use_container_width=True):
            bot.reset()
            ss.chat, ss.pending = [], []
            st.rerun()
    led = bot.ledger
    bot.index.refresh()
    search = {"hybrid": "hybrid (embeddings + BM25)", "bm25": "keywords (BM25)"}[bot.index.mode]
    st.caption(f"Model · `{bot.s.model}`  \nVault · `{Path(bot.s.root).name}` · {len(bot.index.chunks)} passages  \n"
               f"Search · {search}  \nUsage · {led.calls} calls · {led.prompt_tokens + led.completion_tokens:,} tokens")
    if bot.index.dense_error:
        st.caption(f"⚠️ Embedding server unavailable, using keywords only: {bot.index.dense_error[:120]}")

nav.run()
