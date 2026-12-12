import json
import os

import pytest

from sa import rag, tools


@pytest.fixture
def vt(vault):
    sb = tools.Sandbox(vault)
    return tools.VaultTools(sb, rag.Index(sb.root))


@pytest.fixture
def reg(vt):
    return tools.build_registry(vt)


@pytest.mark.parametrize("path", ["../../etc/passwd", "/home/x/.bashrc", "~/.bashrc", "C:/Windows/win.ini", "Courses/../../x"])
def test_sandbox_refuses_escapes(reg, path):
    out = json.loads(reg.call("read_file", {"path": path}))
    assert "permission denied" in out["error"]
    out = json.loads(reg.call("write_file", {"path": path, "content": "pwned"}))
    assert "permission denied" in out["error"]


def test_symlink_escape_refused(vault, tmp_path, reg):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        os.symlink(outside, vault / "link.md")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted on this system")
    assert "permission denied" in json.loads(reg.call("read_file", {"path": "link.md"}))["error"]


def test_read_is_spotlighted_and_utf8(reg):
    out = reg.call("read_file", {"path": "Courses/Networks.md"})
    assert out.startswith('<file path="Courses/Networks.md">') and "الشبكات" in out


def test_replace_requires_unique_match(vault, reg):
    (vault / "x.md").write_text("a b a", encoding="utf-8")
    assert "matches 2 times" in reg.call("replace_in_file", {"path": "x.md", "old_text": "a", "new_text": "z"})
    assert "not found" in reg.call("replace_in_file", {"path": "x.md", "old_text": "q", "new_text": "z"})
    reg.call("replace_in_file", {"path": "x.md", "old_text": "a b", "new_text": "c b"})
    assert (vault / "x.md").read_text(encoding="utf-8") == "c b a"
    reg.call("remove_from_file", {"path": "x.md", "text": " a"})
    assert (vault / "x.md").read_text(encoding="utf-8") == "c b"


def test_errors_are_json_not_crashes(reg):
    assert "unknown tool" in reg.call("nope", {})
    assert "bad arguments" in reg.call("read_file", {"wrong": 1})
    assert "not found" in reg.call("read_file", {"path": "missing.md"})
    assert "not a folder" in reg.call("list_dir", {"path": "missing"})


def test_list_dir_marks_folders(reg):
    assert json.loads(reg.call("list_dir", {})) == ["Courses/", "Data.md", "MEMORY.MD"]


def test_schemas_match_registry(reg):
    names = [s["function"]["name"] for s in reg.schemas()]
    assert set(names) == set(reg.tools)
    assert "sync_obsidian_graph" not in names
    wf = next(s for s in reg.schemas() if s["function"]["name"] == "write_file")["function"]
    assert wf["parameters"]["required"] == ["path", "content"]
    assert wf["parameters"]["properties"]["mode"]["enum"] == ["append", "overwrite"]
    assert wf["parameters"]["properties"]["path"]["description"]
    sf = next(s for s in reg.schemas() if s["function"]["name"] == "save_flashcards")["function"]
    assert sf["parameters"]["properties"]["cards"]["items"]["required"] == ["question", "answer"]


def test_permission_policy(reg, vt):
    perm = tools.make_permission(reg, vt.sb)
    assert perm("read_file", {"path": "MEMORY.MD"}) == "allow"
    assert perm("search_notes", {"query": "x"}) == "allow"
    assert perm("write_file", {"path": "MEMORY.MD", "content": "x"}) == "ask"
    assert perm("save_flashcards", {"deck": "d", "cards": []}) == "ask"


def test_self_edit_denied_when_vault_contains_project():
    from sa.config import PROJECT_DIR
    sb = tools.Sandbox(PROJECT_DIR)
    reg = tools.build_registry(tools.VaultTools(sb, rag.Index(sb.root)))
    assert tools.make_permission(reg, sb)("write_file", {"path": "main.py", "content": "x"}) == "deny"
    assert tools.make_permission(reg, sb)("replace_in_file", {"path": "sa/tools.py"}) == "deny"
    assert tools.make_permission(reg, sb, allow_self_edit=True)("write_file", {"path": "main.py"}) == "ask"
