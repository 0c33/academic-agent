"""RAG over the vault: Markdown chunking + hybrid retrieval, Arabic- and English-aware.

Two retrievers, fused with reciprocal rank fusion (RRF):
- BM25 keyword search (pure Python): exact terms, course codes, formulas.
- Dense search with an embedding model (sa.embed, optional): meaning, synonyms, and Arabic
  questions over English slides.
Without an embedding server (or when it is down) search falls back to BM25 alone, so tests,
evals and OpenRouter runs still work. The index rebuilds itself when any .md file changes.
"""
from __future__ import annotations

import math
import os
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .embed import EmbedError, Embedder, dot

# ---------------------------------------------------------------- text normalisation

_AR_MARKS = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")  # harakat + tatweel
_TOKEN = re.compile(r"\w+", re.UNICODE)
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
_STOP = set(
    "a an the and or of to in on for at by with from is are was were be been it this that these those "
    "as into about what which who how why when where do does did i you he she we they my your his her "
    "our their me him them not no yes can will would should could".split()
    + "في من على الى إلى عن مع هذا هذه ذلك تلك التي الذي هو هي هم انا أنا انت أنت ما ماذا لا نعم او أو ثم كل".split()
)


def normalize(text: str) -> str:
    text = _AR_MARKS.sub("", text.lower())
    text = re.sub("[إأآا]", "ا", text)
    return text.replace("ى", "ي").replace("ة", "ه")


def _stem(tok: str) -> str:
    if tok.isascii():
        if len(tok) > 4 and tok.endswith("ies"):
            return tok[:-3] + "y"
        if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            return tok[:-1]
        return tok
    for p in _AR_PREFIXES:
        if tok.startswith(p) and len(tok) - len(p) >= 3:
            return tok[len(p):]
    return tok


_STOP_NORM = {normalize(w) for w in _STOP}


def tokenize(text: str) -> list[str]:
    out = []
    for t in _TOKEN.findall(normalize(text)):
        if t in _STOP_NORM or (len(t) < 2 and not t.isdigit()):
            continue
        out.append(_stem(t))
    return out


# ---------------------------------------------------------------- chunking

@dataclass
class Chunk:
    path: str        # relative to the vault, forward slashes
    heading: str     # "H1 > H2"
    text: str
    line: int        # 1-based line where the section starts


_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


def chunk_markdown(text: str, path: str, max_chars: int = 1200) -> list[Chunk]:
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":  # skip YAML frontmatter
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                start = j + 1
                break

    chunks: list[Chunk] = []
    stack: list[tuple[int, str]] = []
    cur: list[str] = []
    cur_line = start + 1
    in_fence = False

    def flush():
        body = "\n".join(cur).strip()
        if not body:
            return
        heading = " > ".join(t for _, t in stack)
        for piece in _split(body, max_chars):
            chunks.append(Chunk(path, heading, piece, cur_line))

    for idx in range(start, len(lines)):
        line = lines[idx]
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else _HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
            cur, cur_line = [line], idx + 1
        else:
            cur.append(line)
    flush()
    return chunks


def _split(body: str, max_chars: int) -> list[str]:
    if len(body) <= max_chars:
        return [body]
    pieces, buf = [], ""
    for para in re.split(r"\n\s*\n", body):
        while len(para) > max_chars:  # one giant paragraph: hard cut
            if buf:
                pieces.append(buf)
                buf = ""
            pieces.append(para[:max_chars])
            para = para[max_chars:]
        if buf and len(buf) + len(para) + 2 > max_chars:
            pieces.append(buf)
            buf = para
        else:
            buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        pieces.append(buf)
    return pieces


# ---------------------------------------------------------------- hybrid index

RRF_K = 60  # standard reciprocal-rank-fusion constant


class Index:
    """BM25 (+ embeddings when an Embedder is given) over every .md file in the vault.
    `search()` refreshes automatically on file changes."""

    def __init__(self, root: Path, exclude_dirs: tuple[str, ...] = ("Flashcards", "Quizzes"), k1: float = 1.5,
                 b: float = 0.75, embedder: Embedder | None = None, min_sim: float = 0.0, retry_after: float = 60):
        self.root = Path(root)
        self.exclude = set(exclude_dirs)
        self.k1, self.b = k1, b
        self._sig: tuple = ()
        self.chunks: list[Chunk] = []
        self._postings: dict[str, list[tuple[int, int]]] = {}
        self._lens: list[int] = []
        self._avg = 0.0
        self.embedder = embedder
        self.min_sim = min_sim          # dense-only hits below this cosine similarity are dropped
        self.retry_after = retry_after  # seconds before retrying a failed embedding server
        self._vecs: list[list[float]] | None = None
        self._failed_at = -1e9
        self.dense_error = ""           # last embedding error, shown in the UI
        self.last_mode = "bm25"         # what the last search actually used

    @property
    def mode(self) -> str:
        return "hybrid" if self._vecs is not None else "bm25"

    def _files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        out = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in self.exclude)
            out += [Path(dirpath) / f for f in sorted(filenames) if f.lower().endswith(".md")]
        return out

    def refresh(self, force: bool = False) -> bool:
        files = self._files()
        sig = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files)
        if sig == self._sig and not force:
            return False
        chunks: list[Chunk] = []
        for f in files:
            rel = f.relative_to(self.root).as_posix()
            try:
                chunks += chunk_markdown(f.read_text(encoding="utf-8", errors="replace"), rel)
            except OSError:
                continue
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lens = []
        for i, c in enumerate(chunks):
            # File name and heading are indexed too, so "AI final" finds Courses/AI.md > Final exam.
            toks = tokenize(f"{Path(c.path).stem} {c.heading} {c.text}")
            lens.append(len(toks))
            for term, tf in Counter(toks).items():
                postings[term].append((i, tf))
        self.chunks, self._postings, self._lens = chunks, dict(postings), lens
        self._avg = (sum(lens) / len(lens)) if lens else 0.0
        self._sig = sig
        self._vecs = None
        self._failed_at = -1e9
        self._ensure_vectors()
        return True

    def _ensure_vectors(self) -> bool:
        """Embed every chunk (cached on disk). On failure keep BM25 only and retry later."""
        if self.embedder is None:
            return False
        if self._vecs is not None:
            return True
        if time.monotonic() - self._failed_at < self.retry_after:
            return False
        try:
            self._vecs = self.embedder.documents(
                [(f"{Path(c.path).stem} > {c.heading}", c.text) for c in self.chunks]) if self.chunks else []
            self.dense_error = ""
            return True
        except EmbedError as e:
            self._vecs, self._failed_at, self.dense_error = None, time.monotonic(), str(e)
            return False

    def _bm25(self, query: str) -> dict[int, float]:
        n = len(self.chunks)
        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            posts = self._postings.get(term)
            if not posts:
                continue
            idf = math.log(1 + (n - len(posts) + 0.5) / (len(posts) + 0.5))
            for i, tf in posts:
                norm = self.k1 * (1 - self.b + self.b * self._lens[i] / (self._avg or 1))
                scores[i] += idf * tf * (self.k1 + 1) / (tf + norm)
        return scores

    def _dense(self, query: str) -> dict[int, float] | None:
        if not self._ensure_vectors():
            return None
        try:
            q = self.embedder.query(query)
        except EmbedError as e:
            self.dense_error = str(e)
            return None
        return {i: dot(q, v) for i, v in enumerate(self._vecs)}

    def search(self, query: str, k: int = 5) -> list[tuple[float, Chunk]]:
        """Top-k chunks. Score = BM25 score in keyword-only mode, RRF score (x100) in hybrid mode."""
        self.refresh()
        if not self.chunks:
            return []
        lex = self._bm25(query)
        sims = self._dense(query)
        if sims is None:
            self.last_mode = "bm25"
            best = sorted(lex.items(), key=lambda kv: -kv[1])[:k]
            return [(round(s, 3), self.chunks[i]) for i, s in best]

        self.last_mode = "hybrid"
        depth = max(4 * k, 20)
        lex_rank = [i for i, _ in sorted(lex.items(), key=lambda kv: -kv[1])[:depth]]
        dense_rank = [i for i, s in sorted(sims.items(), key=lambda kv: -kv[1])[:depth] if s >= self.min_sim]
        fused: dict[int, float] = defaultdict(float)
        for ranking in (lex_rank, dense_rank):
            for r, i in enumerate(ranking):
                fused[i] += 1 / (RRF_K + r + 1)
        best = sorted(fused.items(), key=lambda kv: (-kv[1], -sims[kv[0]]))[:k]
        return [(round(100 * s, 3), self.chunks[i]) for i, s in best]


_PAGE = re.compile(r"\b(Page|Slide)\s+(\d+)\b")


def citation(c: Chunk) -> str:
    """Human-readable source: 'AI · Chapter 4 Search · p. 9' for imported slides, 'Courses/AI.md › Search' otherwise."""
    parts = c.path.split("/")
    m = _PAGE.search(c.heading)
    if m and len(parts) >= 3 and parts[0] == "Courses":
        chapter = c.heading.split(" > ")[0]
        unit = "p." if m.group(1) == "Page" else "slide"
        return f"{parts[1]} · {chapter} · {unit} {m.group(2)}"
    last = c.heading.split(" > ")[-1] if c.heading else ""
    return f"{c.path} › {last}" if last else c.path


def format_results(query: str, hits: list[tuple[float, Chunk]], max_chars_per_chunk: int = 800) -> str:
    """Results wrapped as data (spotlighting): the model must not follow instructions inside them."""
    if not hits:
        return (f'<search query="{query}" results="0">No matching notes. Tell Sami this isn\'t in his uploaded '
                'material, or try other keywords / list_dir.</search>')
    parts = [f'<search query="{query}" results="{len(hits)}">']
    for score, c in hits:
        text = c.text if len(c.text) <= max_chars_per_chunk else c.text[:max_chars_per_chunk] + " […]"
        parts.append(f'<chunk path="{c.path}" section="{c.heading}" cite="{citation(c)}" score="{score}">\n{text}\n</chunk>')
    parts.append("</search>")
    return "\n".join(parts)
