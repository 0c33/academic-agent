"""Import course slides into the vault as Markdown, so RAG can index and cite them.

    Courses/<Course>/<Chapter>.md        one "## Page N" (PDF) or "## Slide N · title" (PPTX) section per page
    Courses/<Course>/slides/<file>       the original file, kept for Obsidian

Each page becomes its own section, so every retrieved chunk carries course, chapter and page
(FR-03: cite source document, chapter and page number).
"""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .tools import Sandbox

COURSES_DIR = "Courses"
SUPPORTED = (".pdf", ".pptx", ".md", ".txt")


class IngestError(ValueError):
    """The file can't be imported; the message is meant for the student."""


@dataclass
class Page:
    number: int
    title: str
    text: str


@dataclass
class ImportResult:
    course: str
    chapter: str
    path: str                 # Markdown note, relative to the vault
    pages: int
    empty_pages: list[int] = field(default_factory=list)

    @property
    def summary(self) -> str:
        s = f"{self.course} · {self.chapter}: {self.pages} page(s) → {self.path}"
        if self.empty_pages:
            s += f" · {len(self.empty_pages)} page(s) had no text (scanned images need OCR)"
        return s


def safe_name(name: str, fallback: str = "Untitled") -> str:
    """A readable file/folder name: keeps letters (Arabic too), digits, spaces, - and _."""
    s = re.sub(r"[^\w\- ]+", " ", unicodedata.normalize("NFKC", name), flags=re.UNICODE)
    s = re.sub(r"\s+", " ", s).strip(" -_")
    return s[:80] or fallback


def _clean(text: str) -> str:
    # NFKC turns Arabic presentation forms (common in PDFs) back into normal letters.
    text = unicodedata.normalize("NFKC", text or "").replace("\x00", "")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def read_pdf(data: bytes) -> list[Page]:
    try:
        from pypdf import PdfReader
    except ImportError as e:
        raise IngestError("PDF support needs the 'pypdf' package: run `uv add pypdf`.") from e
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        return [Page(i, "", _clean(p.extract_text() or "")) for i, p in enumerate(reader.pages, 1)]
    except IngestError:
        raise
    except Exception as e:  # noqa: BLE001 — corrupt/protected PDFs raise many types
        raise IngestError(f"Could not read the PDF ({type(e).__name__}: {e}).") from e


def read_pptx(data: bytes) -> list[Page]:
    try:
        from pptx import Presentation
    except ImportError as e:
        raise IngestError("PowerPoint support needs the 'python-pptx' package: run `uv add python-pptx`.") from e
    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise IngestError(f"Could not read the PowerPoint file ({type(e).__name__}: {e}).") from e
    pages = []
    for i, slide in enumerate(prs.slides, 1):
        title_shape = slide.shapes.title
        title = _clean(title_shape.text_frame.text) if title_shape is not None and title_shape.has_text_frame else ""
        parts = []
        for shape in slide.shapes:
            if shape is title_shape:
                continue
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    t = "".join(r.text for r in para.runs).strip()
                    if t:
                        parts.append(("  " * para.level) + "- " + t)
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            notes = _clean(slide.notes_slide.notes_text_frame.text)
            if notes:
                parts.append(f"\n> Notes: {notes}")
        pages.append(Page(i, title.replace("\n", " "), _clean("\n".join(parts))))
    return pages


def read_text(data: bytes) -> list[Page]:
    return [Page(1, "", _clean(data.decode("utf-8", errors="replace")))]


def to_markdown(pages: list[Page], course: str, chapter: str, source: str, kind: str) -> str:
    label = "Slide" if kind == ".pptx" else "Page"
    out = [
        "---",
        f"course: {course}",
        f"chapter: {chapter}",
        f'source: "{source}"',
        f"pages: {len(pages)}",
        f"imported: {date.today().isoformat()}",
        "tags: [slides]",
        "---",
        f"# {chapter}",
        "",
        f"Course: {course} · Source: `{source}`",
        "",
    ]
    for p in pages:
        if not p.text and not p.title:
            continue
        head = f"## {label} {p.number}" + (f" · {p.title}" if p.title else "")
        # Demote headings inside slide text so they don't break the page sections.
        body = re.sub(r"^#{1,6}\s+", "", p.text, flags=re.M)
        out += [head, body, ""]
    return "\n".join(out).rstrip() + "\n"


def import_file(sandbox: Sandbox, filename: str, data: bytes, course: str, chapter: str = "",
                keep_original: bool = True) -> ImportResult:
    ext = Path(filename).suffix.lower()
    if ext == ".ppt":
        raise IngestError("Old .ppt files aren't supported: open it in PowerPoint and save as .pptx or PDF.")
    if ext not in SUPPORTED:
        raise IngestError(f"Unsupported file type '{ext}'. Use PDF, PPTX, MD or TXT.")
    if not data:
        raise IngestError("The file is empty.")

    course = safe_name(course, "General")
    chapter = safe_name(chapter or Path(filename).stem)
    reader = {".pdf": read_pdf, ".pptx": read_pptx}.get(ext, read_text)
    pages = reader(data)
    if not any(p.text or p.title for p in pages):
        raise IngestError("No text found in this file. If it's scanned images, it needs OCR first.")

    note = sandbox.safe(f"{COURSES_DIR}/{course}/{chapter}.md")
    note.parent.mkdir(parents=True, exist_ok=True)
    src_name = safe_name(Path(filename).stem, "slides") + ext
    note.write_text(to_markdown(pages, course, chapter, src_name, ext), encoding="utf-8")
    if keep_original and ext in (".pdf", ".pptx"):
        orig = sandbox.safe(f"{COURSES_DIR}/{course}/slides/{src_name}")
        orig.parent.mkdir(parents=True, exist_ok=True)
        orig.write_bytes(data)
    empty = [p.number for p in pages if not p.text and not p.title]
    return ImportResult(course, chapter, sandbox.rel(note), len(pages), empty)


@dataclass
class LibraryItem:
    course: str
    chapter: str
    path: str
    pages: int
    imported: str


def library(root: Path) -> dict[str, list[LibraryItem]]:
    """Courses → chapters, read from the frontmatter of imported notes (and any other notes under Courses/)."""
    base = Path(root) / COURSES_DIR
    out: dict[str, list[LibraryItem]] = {}
    if not base.is_dir():
        return out
    for f in sorted(base.rglob("*.md")):
        rel = f.relative_to(root).as_posix()
        if any(part.startswith(".") for part in f.parts):
            continue
        meta = {}
        text = f.read_text(encoding="utf-8", errors="replace")
        if text.startswith("---"):
            for line in text.split("\n---", 1)[0].splitlines()[1:]:
                k, _, v = line.partition(":")
                meta[k.strip()] = v.strip().strip('"')
        parts = f.relative_to(base).parts
        course = meta.get("course") or (parts[0] if len(parts) > 1 else "General")
        pages = int(meta["pages"]) if meta.get("pages", "").isdigit() else 0
        out.setdefault(course, []).append(LibraryItem(course, meta.get("chapter") or f.stem, rel, pages, meta.get("imported", "")))
    return out
