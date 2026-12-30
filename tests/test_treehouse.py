"""Tests for scripts/build_treehouse.py, on a small hand-made how tree and a temporary repository.

Components
----------
- how: How is the treehouse builder's page data checked?
- how_parent: iacs_view_tests
"""

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_treehouse.py"
_spec = importlib.util.spec_from_file_location("build_treehouse", SCRIPT)
treehouse = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(treehouse)


def _node(name, kind="concept", children=(), location=None, path=None, question=None, **extra):
    return dict(name=name, kind=kind, question=question or f"How is {name} done?", description=f"About {name}.",
                location=location, path=path or f"demo/docs/how.yaml:{name}", children=list(children), **extra)


def _how():
    """A mission with two branches. ``core`` hangs under ``engine``; ``helpers`` hangs under ``core``
    (module under module) inside a concept group; ``shared`` hangs under both branches; ``run`` is a
    function recorded straight under a concept, outside the module that defines the function."""
    nodes = {
        "root": _node("how graph", children=["mission", "other_mission"], path=None),
        "mission": _node("demo_mission", children=["engine", "checks"]),
        "other_mission": _node("other_mission", children=["other_mod"], path="other/docs/how.yaml:other_mission"),
        "other_mod": _node("thing", "module", location="other/thing.py", path="other/thing.py:other.thing"),
        "engine": _node("demo_engine", children=["core", "shared", "run", "page"]),
        "checks": _node("demo_checks", children=["test_core", "shared"]),
        "page": _node("demo_page", "file", location="static/page.html"),
        "run": _node("run", "function", location="demo/pkg/core.py::run", path="demo/pkg/core.py:demo.pkg.core.run"),
        "core": _node("core", "module", ["core_fn", "core_group"], "demo/pkg/core.py", "demo/pkg/core.py:demo.pkg.core",
                      source_url="https://example.org/core.py"),
        "core_fn": _node("load", "function", location="demo/pkg/core.py::load", path="demo/pkg/core.py:demo.pkg.core.load"),
        "core_group": _node("demo_core_group", children=["helpers"]),
        "helpers": _node("helpers", "module", [], "demo/pkg/helpers.py", "demo/pkg/helpers.py:demo.pkg.helpers"),
        "shared": _node("shared", "module", [], "demo/pkg/shared.py", "demo/pkg/shared.py:demo.pkg.shared"),
        "test_core": _node("test_core", "module", [], "demo/tests/test_core.py", "demo/tests/test_core.py:demo.tests.test_core"),
    }
    nodes["root"]["path"] = None  # the joined tree's root belongs to no repository
    return {"root": "root", "nodes": nodes}


FILES = {
    "pkg/core.py": "import os\n\n\ndef load():\n    return os.getcwd()\n",
    "pkg/helpers.py": "x = 1\n",
    "pkg/shared.py": "y = 2\nz = 3\n",
    "tests/test_core.py": "def test_core():\n    assert True\n",
}


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "demo"
    for rel, text in FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


def _by_file(data):
    return {p["file"]: p for p in data["pieces"]}


def test_silhouette_is_line_count_and_widest_line_per_slice(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("ab\n\tcd  \n" + "x\n" * 200)
    lines, shape = treehouse.silhouette(f)
    assert lines == 202
    assert len(shape) <= treehouse.SLICES
    assert shape[0] == 6  # the tab counts as four columns, trailing spaces as none


def test_every_module_of_the_repository_is_a_piece(repo):
    pieces = _by_file(treehouse.build_data(_how(), [repo]))
    assert set(pieces) == {"demo/pkg/core.py", "demo/pkg/helpers.py", "demo/pkg/shared.py", "demo/tests/test_core.py"}
    core = pieces["demo/pkg/core.py"]
    assert core["lines"] == 5 and core["repo"] == "demo" and core["shape"] == [9, 0, 0, 11, 22]
    assert core["question"] == "How is core done?" and core["description"] == "About core."
    assert core["url"] == "https://example.org/core.py"
    assert "url" not in pieces["demo/pkg/helpers.py"]


def test_descriptions_are_cut_to_a_short_first_paragraph(repo):
    how = _how()
    how["nodes"]["core"]["description"] = "What core\nis for.\n\nUsage notes nobody needs on a sign."
    how["nodes"]["engine"]["description"] = "word " * 400
    data = treehouse.build_data(how, [repo])
    assert _by_file(data)["demo/pkg/core.py"]["description"] == "What core is for."
    assert len(data["nodes"]["engine"]["description"]) <= treehouse.MAX_TEXT + 2
    assert data["nodes"]["engine"]["description"].endswith(" …")


def test_a_module_whose_file_is_missing_is_not_a_piece(repo):
    (repo / "pkg/helpers.py").unlink()
    assert "demo/pkg/helpers.py" not in _by_file(treehouse.build_data(_how(), [repo]))


def test_board_drops_pieces_and_everything_beneath_them(repo):
    board = treehouse.build_data(_how(), [repo])["nodes"]
    # other_mod is another repository's module, so not a piece: stays, as a house already built.
    assert set(board) == {"root", "mission", "other_mission", "other_mod", "engine", "checks", "page"}
    assert board["engine"]["children"] == ["page"]
    assert board["checks"]["children"] == []
    assert board["engine"] == dict(name="demo_engine", kind="concept", question="How is demo_engine done?",
                                   description="About demo_engine.", children=["page"], repo="demo")
    assert board["page"]["location"] == "static/page.html"


def test_correct_spots_are_the_recorded_parents(repo):
    pieces = _by_file(treehouse.build_data(_how(), [repo]))
    assert pieces["demo/pkg/core.py"]["spots"] == ["engine"]
    assert pieces["demo/tests/test_core.py"]["spots"] == ["checks"]


def test_a_module_under_a_module_belongs_on_the_nearest_kept_ancestor(repo):
    assert _by_file(treehouse.build_data(_how(), [repo]))["demo/pkg/helpers.py"]["spots"] == ["engine"]


def test_a_module_with_several_parents_has_several_spots(repo):
    assert sorted(_by_file(treehouse.build_data(_how(), [repo]))["demo/pkg/shared.py"]["spots"]) == ["checks", "engine"]


def test_each_repository_starts_at_its_own_mission(repo):
    data = treehouse.build_data(_how(), [repo])
    assert data["repos"] == [dict(name="demo", root="mission", extra=[])]


def test_spots_outside_the_repository_stay_reachable(repo):
    how = _how()
    how["nodes"]["other_mission"]["children"].append("shared")
    data = treehouse.build_data(how, [repo])
    assert data["repos"][0]["root"] == "root"
    assert set(data["repos"][0]["extra"]) == {"root", "other_mission"}


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def test_changed_limits_pieces_and_keeps_the_rest_built(repo):
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "--no-verify", "-m", "start")
    _git(repo, "tag", "base")
    (repo / "pkg/helpers.py").write_text("x = 2\n")
    _git(repo, "commit", "-q", "--no-verify", "-am", "change helpers")
    (repo / "pkg/shared.py").write_text("y = 5\n")  # not committed, still a change
    assert treehouse.changed_files(repo, "base") == {"pkg/helpers.py", "pkg/shared.py"}

    data = treehouse.build_data(_how(), [repo], changed="base")
    pieces = _by_file(data)
    assert set(pieces) == {"demo/pkg/helpers.py", "demo/pkg/shared.py"}
    # core is no piece now, so helpers' own parent group is still on the board.
    assert pieces["demo/pkg/helpers.py"]["spots"] == ["core_group"]
    board = data["nodes"]
    assert board["core"]["kind"] == "module" and board["core"]["shape"] == [9, 0, 0, 11, 22] and board["core"]["lines"] == 5
    assert board["core"]["children"] == ["core_group"]  # the function beneath holds nothing, so goes
    assert "run" not in board and "core_fn" not in board


def test_page_embeds_the_data_as_valid_json(repo, tmp_path):
    how = _how()
    how["nodes"]["core"]["description"] = "Ends a </script> early & <b>bold</b>."
    how_path, out = tmp_path / "how.json", tmp_path / "out" / "index.html"
    how_path.write_text(json.dumps(how))
    out.parent.mkdir()
    treehouse.main([str(out), str(how_path), str(repo)])
    page = out.read_text()
    assert page.startswith("<!DOCTYPE html>") and "/*DATA*/" not in page
    blocks = re.findall(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert len(blocks) == 1
    data = json.loads(blocks[0])
    assert data == json.loads(json.dumps(treehouse.build_data(how, [repo])))
    assert _by_file(data)["demo/pkg/core.py"]["description"] == "Ends a </script> early & <b>bold</b>."


def test_a_piece_gets_a_new_hash_when_its_file_changes(repo):
    before = _by_file(treehouse.build_data(_how(), [repo]))["demo/pkg/core.py"]["hash"]
    (repo / "pkg/core.py").write_text(FILES["pkg/core.py"] + "\n\ndef more():\n    return 1\n")
    assert _by_file(treehouse.build_data(_how(), [repo]))["demo/pkg/core.py"]["hash"] != before
