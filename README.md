# Academic Agent

An AI study assistant for university students. It answers course questions from your own slides, with the course, chapter and page for every claim. It also tracks graduation progress, plans your study week around exams, and makes quizzes and flashcards.

Everything is in pure Python with no agent framework. It talks to any OpenAI-compatible model server: a self-hosted model (SGLang, vLLM, llama.cpp) or OpenRouter. All notes stay in a local Markdown vault that works with Obsidian.

Graduation project (GP2) of the Information Technology Department, College of Computer and Information Sciences, Imam Mohammad Ibn Saud Islamic University, 2026–2027.
It is also the capstone for SDAIA Academy's *Agentic AI Systems Engineering* course (Track 2 · your own harness).

![Cited answer](docs/screenshots/02_chat_citations.png)

## Features

| | |
|---|---|
| **Ask** | Chat in Arabic or English. Answers come from your indexed slides and cite course · chapter · page. |
| **Course library** | Upload chapter slides (PDF / PPTX). Each page or slide becomes a searchable, citable section. |
| **Hybrid RAG** | BM25 keyword search plus dense search with an embedding model, merged with reciprocal rank fusion. If the embedding server is down, search falls back to keywords alone. |
| **Quiz** | Multiple-choice questions generated from a chapter, with shuffled options, explanations and page references. |
| **Flashcards** | Decks generated from your notes, reviewed with a Leitner schedule. |
| **Graduation** | Completed, in-progress and remaining credit hours per requirement category. Computed in code from your academic record, never guessed by the model. |
| **Study plan** | A weekly timetable from your free time. Hours are weighted by credit hours and doubled for exams within 14 days. |

| Graduation progress | Weekly study plan |
|---|---|
| ![](docs/screenshots/09_graduation.png) | ![](docs/screenshots/10_study_plan.png) |

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+.

```bash
uv sync
cp .env.example .env        # then set the model server, the vault folder and (optionally) the embedding server
uv run streamlit run app.py # web app
uv run main.py              # or: command-line chat
uv run main.py ask "When is my AI final?"
uv run pytest               # 85 offline tests (fake model, fake embedder)
```

Main settings in `.env` (see `.env.example` for all of them):

| Variable | Meaning |
|---|---|
| `SA_PROVIDER` | `openrouter` or `custom` (any OpenAI-compatible server) |
| `SA_BASE_URL`, `SA_MODEL` | model server and model name when `SA_PROVIDER=custom` |
| `SA_ROOT` | your vault folder; every file tool is confined to it |
| `SA_EMBED_URL`, `SA_EMBED_MODEL` | `/v1/embeddings` server for hybrid search (empty = keywords only) |
| `SA_EMBED_MIN_SIM` | dense-only hits below this cosine similarity are dropped (0.60 for EmbeddingGemma) |
| `SA_MAX_STEPS`, `SA_MAX_COST_USD` | step and cost budget per task |

## How it works

```
Streamlit UI / CLI
      │
Assistant ── context: AGENTS.md + current date + Data.md + MEMORY.MD
      │
Agent loop (sa/harness.py) ── native tool calling, step & cost budgets, compaction, audit log
      │   permission policy: reads → allow · writes → ask the student · own code → deny
      │
Tools (one typed registry → JSON schemas)
  search_notes · graduation_status · study_schedule · save_quiz · save_flashcards
  read_file · write_file · replace_in_file · list_dir · user_input
      │
Model server (OpenAI-compatible)   Embedding server (optional)   Vault (Markdown, sandboxed)
```

| Module | Role |
|---|---|
| `sa/harness.py` | the loop: tool calls → permission → run → result, with budgets |
| `sa/tools.py` | tools, schema generation, path sandbox, permission policy |
| `sa/rag.py` | Markdown chunking, BM25, hybrid fusion, citations |
| `sa/embed.py` | embeddings client with an on-disk cache |
| `sa/ingest.py` | PDF / PPTX → Markdown, one section per page or slide |
| `sa/graduation.py`, `sa/schedule.py` | exact progress and study-plan algorithms |
| `sa/quizzes.py`, `sa/flashcards.py` | study aids |
| `app.py`, `main.py` | web app and CLI |

## Evaluation

`evals/report_eval.py` builds a synthetic vault (three chapters, 18 slide pages, imported through the same upload code). It then asks 25 questions in fresh conversations: 22 written from the slides (3 in Arabic) and 3 on topics not in the slides.
An answer counts as correct only if it has the key facts, is in the question's language, and cites the right chapter and page.

| Measure (self-hosted Qwen 35B-A3B, keyword retrieval) | Result | Target |
|---|---|---|
| Correct answer with correct citation | 86% (19/22); 91% after manual review | ≥ 80% |
| Response time, mean / p95 | 5.6 s / 9.8 s | < 10 s |
| Arabic questions answered correctly in Arabic | 3/3 | |
| Out-of-material questions refused cleanly | 1/3 | |
| Test cases (report Table 5.3) | 15/16 | |

Retrieval alone, on the same 22 questions (right page in the top 3):

| Retrieval | Recall@3 |
|---|---|
| BM25 only | 20/22 |
| Hybrid (BM25 + EmbeddingGemma) | **22/22**, including an Arabic question over English slides |

Known weaknesses are the out-of-material questions (the agent says the topic isn't in the notes, then sometimes adds a labelled general answer) and occasional replies in the wrong language.

## Security

The agent reads untrusted content (uploaded slides, notes) and holds private data (academic record, memory). It has no network or send tool, so the main risk is integrity, not exfiltration. The controls are enforced in code, not left to the prompt:

- **Path sandbox:** `..`, absolute paths and symlinks out of the vault are refused.
- **Human approval:** the student approves every write and sees a diff preview first.
- **Self-edit protection:** the agent's own code and `AGENTS.md` are off-limits.
- **Spotlighting:** search and file results are wrapped as data.
- **Audit log:** every tool call is recorded in `.sa/audit.jsonl`.

## Project layout

```
app.py, main.py      web app and CLI
AGENTS.md            the agent's instructions (system prompt)
sa/                  harness, tools, RAG, embeddings, ingest, study tools
tests/               offline unit tests
evals/               demo vault builder, questions, evaluation script
docs/                graduation report, poster, screenshots
```

## Team

Sami Mohammed AL-Robiuan · Mshari Mohammed AL-Ghwari. Supervisor: Wafi Mohammed AL-Mustahi.
