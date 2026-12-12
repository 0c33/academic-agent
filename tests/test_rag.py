from sa import rag


def test_normalize_arabic():
    assert rag.normalize("إِختبارٌ") == rag.normalize("اختبار")
    assert rag.normalize("مدرسة") == "مدرسه"


def test_tokenize_drops_stopwords_and_strips_al():
    assert rag.tokenize("the heuristics of A*") == ["heuristic"]
    assert "بروتوكول" in rag.tokenize("البروتوكول")


def test_chunking_tracks_headings_and_skips_frontmatter():
    text = "---\ntags: [x]\n---\n# Course\nintro\n## Week 1\nalpha\n```\n# not a heading\n```\n### Lab\nbeta\n"
    chunks = rag.chunk_markdown(text, "c.md")
    assert [c.heading for c in chunks] == ["Course", "Course > Week 1", "Course > Week 1 > Lab"]
    assert "# not a heading" in chunks[1].text
    assert all("tags:" not in c.text for c in chunks)
    assert chunks[0].line == 4


def test_long_sections_are_split():
    body = "\n\n".join(f"paragraph {i} " + "x" * 300 for i in range(10))
    chunks = rag.chunk_markdown("# H\n" + body, "c.md", max_chars=1000)
    assert len(chunks) > 2 and all(len(c.text) <= 1000 for c in chunks)


def test_search_finds_right_section(vault):
    idx = rag.Index(vault)
    top = idx.search("admissible heuristic", 3)[0][1]
    assert top.path == "Courses/AI.md" and top.heading.endswith("Search")
    assert idx.search("بروتوكول", 3)[0][1].path == "Courses/Networks.md"
    assert idx.search("zzzz") == []


def test_index_refreshes_on_change_and_excludes_flashcards(vault):
    idx = rag.Index(vault)
    assert idx.search("kubernetes") == []
    (vault / "Courses" / "Cloud.md").write_text("# Cloud\nKubernetes runs containers.", encoding="utf-8")
    assert idx.search("kubernetes")[0][1].path == "Courses/Cloud.md"
    (vault / "Flashcards").mkdir()
    (vault / "Flashcards" / "d.md").write_text("Quokka?::An animal\n", encoding="utf-8")
    assert idx.search("quokka") == []


def test_format_results_is_wrapped(vault):
    out = rag.format_results("q", rag.Index(vault).search("gradient", 2))
    assert out.startswith('<search query="q"') and '<chunk path="Courses/AI.md"' in out
