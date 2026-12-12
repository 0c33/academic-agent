import io

import pytest

from sa import ingest, rag, tools


@pytest.fixture
def sb(vault):
    return tools.Sandbox(vault)


def _pdf(pages: list[str]) -> bytes:
    """A minimal valid PDF with one line of Helvetica text per page (no extra dependency needed)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream.decode()}\nendstream")
        content_id = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
                    f"/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{o:010d} 00000 n \n" for o in offsets).encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return out.getvalue()


def test_safe_name():
    assert ingest.safe_name("Ch. 4: A*/Search?") == "Ch 4 A Search"
    assert ingest.safe_name("../../etc") == "etc"
    assert ingest.safe_name("الفصل الرابع") == "الفصل الرابع"
    assert ingest.safe_name("???") == "Untitled"


def test_markdown_import_and_library(vault, sb):
    r = ingest.import_file(sb, "week5.md", "# Heading inside\nTCP handshake has three steps.".encode(), "Networks", "Chapter 5")
    assert r.path == "Courses/Networks/Chapter 5.md"
    text = (vault / r.path).read_text(encoding="utf-8")
    assert text.startswith("---\ncourse: Networks\nchapter: Chapter 5")
    assert "## Page 1\nHeading inside" in text  # inner headings demoted
    lib = ingest.library(vault)
    assert [i.chapter for i in lib["Networks"]] == ["Chapter 5"]
    assert "Courses" not in lib  # pre-existing notes go under their folder or "General"


def test_rejects_bad_files(sb):
    with pytest.raises(ingest.IngestError, match="save as .pptx"):
        ingest.import_file(sb, "old.ppt", b"x", "AI")
    with pytest.raises(ingest.IngestError, match="Unsupported"):
        ingest.import_file(sb, "x.exe", b"x", "AI")
    with pytest.raises(ingest.IngestError, match="empty"):
        ingest.import_file(sb, "x.pdf", b"", "AI")
    with pytest.raises(ingest.IngestError, match="No text"):
        ingest.import_file(sb, "x.txt", b"   \n ", "AI")


def test_course_names_cannot_escape_vault(vault, sb):
    r = ingest.import_file(sb, "n.txt", b"hello world", "../../outside", "../../x")
    assert (vault / r.path).is_file() and r.path.startswith("Courses/")


def test_pdf_import_cites_pages(vault, sb):
    pytest.importorskip("pypdf")
    data = _pdf(["Intro to search", "A star uses f equals g plus h", "Manhattan distance is an admissible heuristic"])
    r = ingest.import_file(sb, "AI Chapter 4.pdf", data, "AI", "Chapter 4 Informed Search")
    assert r.pages == 3 and not r.empty_pages
    assert (vault / "Courses/AI/slides/AI Chapter 4.pdf").read_bytes() == data
    hit = rag.Index(vault).search("manhattan distance", 1)[0][1]
    assert hit.path == "Courses/AI/Chapter 4 Informed Search.md"
    assert rag.citation(hit) == "AI · Chapter 4 Informed Search · p. 3"
    assert 'cite="AI · Chapter 4 Informed Search · p. 3"' in rag.format_results("q", [(1.0, hit)])


def test_pptx_import_titles_bullets_notes(vault, sb):
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "Gradient descent"
    s.placeholders[1].text_frame.text = "Update w := w - lr * grad"
    s.notes_slide.notes_text_frame.text = "Exam question last year"
    buf = io.BytesIO()
    prs.save(buf)
    r = ingest.import_file(sb, "ml.pptx", buf.getvalue(), "AI")
    text = (vault / r.path).read_text(encoding="utf-8")
    assert "## Slide 1 · Gradient descent" in text and "- Update w := w - lr * grad" in text
    assert "> Notes: Exam question last year" in text
    hit = rag.Index(vault).search("gradient descent update", 1)[0][1]
    assert rag.citation(hit) == "AI · ml · slide 1"


def test_citation_for_plain_notes():
    c = rag.Chunk("Courses/AI.md", "Artificial Intelligence > Search", "x", 3)
    assert rag.citation(c) == "Courses/AI.md › Search"
