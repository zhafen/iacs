#!/usr/bin/env python3
"""Build the treehouse builder: a one-page browser game in which the how tree is a tree to climb,
every Python file is a blueprint drawn from the outline of its own text, and the player says what
each file is for by building its house on the right branch.

    uv run python scripts/build_treehouse.py OUT.html HOW.json REPO_DIR [REPO_DIR ...] [--changed BASE]

HOW.json is the joined how tree (story-simulator's scripts/build_how_graph.sh writes it). A REPO_DIR's
name is the first part of each ``location`` in the tree (``iacs/iacs/registrar.py``). With
``--changed BASE`` only the files changed since the git ref BASE are handed out, and every other
file's house stands on its branch already. The page is static/treehouse.html with the data put in;
the game itself, the judging and the saved progress live there. Standard library only.

Components
----------
- how: How is the game of placing files on the how tree put together?
- how_parent: iacs_review_treehouse
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "static" / "treehouse.html"
SLICES = 48  # most slices in one silhouette
CODE_KINDS = {"function", "class", "variable", "call"}
MAX_TEXT = 420  # longest description put in the page, in characters; only a first paragraph is used


def silhouette(path: Path) -> tuple[int, list[int]]:
    """Line count and per-slice widths (longest line in each run of lines) of a text file,
    as the infrastructure tower of emc2p draws a column.

    Components
    ----------
    - how: How does a file's text become an outline to draw?
    - how_parent: scripts.build_treehouse.find_pieces
    """
    lines = path.read_text(errors="replace").expandtabs(4).splitlines() or [""]
    per = max(1, -(-len(lines) // SLICES))
    return len(lines), [max(len(line.rstrip()) for line in lines[i:i + per]) for i in range(0, len(lines), per)]


def changed_files(repo: Path, base: str) -> set[str]:
    """Paths, relative to the repository, that differ from where the checkout left BASE,
    uncommitted edits and new files included.

    Components
    ----------
    - how: How is what differs from a git ref found?
    - how_parent: scripts.build_treehouse.find_pieces
    """
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)

    fork = git("merge-base", base, "HEAD")
    start = fork.stdout.strip() if fork.returncode == 0 else base
    diff = git("diff", "--name-only", start)
    if diff.returncode != 0:
        raise SystemExit(f"{repo.name}: cannot compare with {base}: {diff.stderr.strip()}")
    new = git("ls-files", "--others", "--exclude-standard")
    return {line for line in (diff.stdout + new.stdout).splitlines() if line}


def find_pieces(nodes: dict, repos: list[Path], only: dict[str, set[str]] | None = None) -> dict[str, dict]:
    """The blueprints, by node id: one per module node whose file exists in one of the repositories.
    ``only`` maps a repository's name to the relative paths that may become pieces.

    Components
    ----------
    - how: How is a file turned into a blueprint to place?
    - how_parent: scripts.build_treehouse
    """
    dirs = {r.name: r for r in repos}
    pieces = {}
    for node_id, node in nodes.items():
        repo, _, rel = (node.get("location") or "").partition("/")
        if node.get("kind") != "module" or repo not in dirs or not (dirs[repo] / rel).is_file():
            continue
        if only is not None and rel not in only.get(repo, ()):
            continue
        lines, shape = silhouette(dirs[repo] / rel)
        piece = dict(file=node["location"], repo=repo, lines=lines, shape=shape,
                     hash=hashlib.sha1(json.dumps([lines, shape]).encode()).hexdigest()[:10],
                     question=node.get("question") or "", description=_clip(node.get("description")))
        if node.get("source_url"):
            piece["url"] = node["source_url"]
        pieces[node_id] = piece
    return pieces


def _clip(text: str | None) -> str:
    text = " ".join((text or "").strip().split("\n\n")[0].split())  # the first paragraph says what the thing is
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT].rsplit(" ", 1)[0] + " …"


def _parents(nodes: dict) -> dict[str, list[str]]:
    parents: dict[str, list[str]] = {}
    for node_id, node in nodes.items():
        for child in node.get("children", ()):
            if child in nodes:
                parents.setdefault(child, []).append(node_id)
    return parents


def kept_nodes(how: dict, pieces: set[str]) -> set[str]:
    """Ids still reachable from the root when no path may pass through a piece: the pieces and all
    that hangs only beneath them are gone.

    Components
    ----------
    - how: How are the files to place, and everything beneath, taken off the tree?
    - how_parent: scripts.build_treehouse.build_data
    """
    nodes, kept, todo = how["nodes"], set(), [how["root"]]
    while todo:
        node_id = todo.pop()
        if node_id in kept or node_id in pieces or node_id not in nodes:
            continue
        kept.add(node_id)
        todo.extend(nodes[node_id].get("children", ()))
    return kept


def correct_spots(piece: str, parents: dict[str, list[str]], kept: set[str]) -> list[str]:
    """Where a piece belongs: each recorded parent, or, for a parent that left the board
    (a module under a module), the nearest ancestors that stayed.

    Components
    ----------
    - how: How is the right branch for a file worked out?
    - how_parent: scripts.build_treehouse.build_data
    """
    spots, seen, todo = [], set(), list(parents.get(piece, ()))
    while todo:
        node_id = todo.pop(0)
        if node_id in seen:
            continue
        seen.add(node_id)
        if node_id in kept:
            spots.append(node_id)
        else:
            todo.extend(parents.get(node_id, ()))
    return spots


def board_tree(how: dict, kept: set[str], spots: set[str], repos: list[Path]) -> dict[str, dict]:
    """The tree the player climbs: of each kept node only what the page shows. Functions, classes and
    variables stay only where a spot or a branch hangs from them. A module that is no piece keeps
    the outline of its file, to stand as a house already built.

    Components
    ----------
    - how: How is the tree to climb cut down to what the page shows?
    - how_parent: scripts.build_treehouse.build_data
    """
    nodes, dirs, useful = how["nodes"], {r.name: r for r in repos}, {}

    def is_useful(node_id: str) -> bool:
        if node_id not in useful:
            useful[node_id] = False  # a guard, should the graph ever hold a loop
            useful[node_id] = (nodes[node_id].get("kind") not in CODE_KINDS or node_id in spots
                               or any(is_useful(c) for c in nodes[node_id].get("children", ()) if c in kept))
        return useful[node_id]

    board = {}
    for node_id in kept:
        if not is_useful(node_id):
            continue
        node = nodes[node_id]
        entry = dict(name=node.get("name") or "", kind=node.get("kind") or "concept", question=node.get("question") or "",
                     description=_clip(node.get("description")),
                     children=[c for c in node.get("children", ()) if c in kept and is_useful(c)])
        owner = (node.get("path") or "").partition("/")[0] if "/" in (node.get("path") or "") else ""
        if owner:
            entry["repo"] = owner
        if node.get("location"):
            entry["location"] = node["location"]
        if entry["kind"] == "module":
            repo, _, rel = node["location"].partition("/")
            if repo in dirs and (dirs[repo] / rel).is_file():
                entry["lines"], entry["shape"] = silhouette(dirs[repo] / rel)
        board[node_id] = entry
    return board


def repo_views(how: dict, board: dict[str, dict], pieces: list[dict], repos: list[Path]) -> list[dict]:
    """For each repository with pieces, where its game starts and which branches of other
    repositories it shows. The start is the repository's own mission when every spot can be reached
    from there, else the root of the whole tree. Branches of other repositories show only on the way
    to a spot.

    Components
    ----------
    - how: How does each repository get a tree of only the relevant branches?
    - how_parent: scripts.build_treehouse.build_data
    """
    parents = _parents(board)
    views = []
    for repo in repos:
        mine = [p for p in pieces if p["repo"] == repo.name]
        if not mine:
            continue
        above, todo = set(), [s for p in mine for s in p["spots"]]
        while todo:
            node_id = todo.pop()
            if node_id not in above:
                above.add(node_id)
                todo.extend(parents.get(node_id, ()))
        root = next((c for c in board[how["root"]]["children"] if board[c].get("repo") == repo.name), how["root"])
        below, todo = set(), [root]
        while todo:
            node_id = todo.pop()
            if node_id not in below:
                below.add(node_id)
                todo.extend(board[node_id]["children"])
        if any(s not in below for p in mine for s in p["spots"]):
            root = how["root"]
        else:
            above &= below
        views.append(dict(name=repo.name, root=root,
                          extra=sorted(n for n in above if board[n].get("repo") != repo.name)))
    return views


def build_data(how: dict, repos: list[Path], changed: str | None = None) -> dict:
    """Everything the page needs: the repositories to pick from, the board and the pieces.

    Components
    ----------
    - how: How are the pieces and the tree gathered for the page?
    - how_parent: scripts.build_treehouse
    """
    repos = [Path(r).resolve() for r in repos]
    only = {r.name: changed_files(r, changed) for r in repos} if changed else None
    pieces = find_pieces(how["nodes"], repos, only)
    kept, parents = kept_nodes(how, set(pieces)), _parents(how["nodes"])
    for node_id, piece in pieces.items():
        piece["spots"] = correct_spots(node_id, parents, kept)
    placeable = [p for p in pieces.values() if p["spots"]]
    board = board_tree(how, kept, {s for p in placeable for s in p["spots"]}, repos)
    return dict(repos=repo_views(how, board, placeable, repos), nodes=board,
                pieces=sorted(placeable, key=lambda p: p["file"]), changed=changed)


def main(argv: list[str] | None = None) -> None:
    """Read the how tree and the repositories, write the page.

    Components
    ----------
    - how: How is the page written from the command line?
    - how_parent: scripts.build_treehouse
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("out", type=Path, help="the HTML page to write")
    parser.add_argument("how", type=Path, help="the how tree, as JSON")
    parser.add_argument("repos", type=Path, nargs="+", help="repository directories, named as in the tree")
    parser.add_argument("--changed", metavar="BASE", help="hand out only files changed since this git ref")
    args = parser.parse_args(argv)
    data = build_data(json.loads(args.how.read_text()), args.repos, args.changed)
    # "</" never occurs in the embedded JSON, so nothing in the data can end the script element.
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    args.out.write_text(TEMPLATE.read_text().replace("/*DATA*/", text))
    by_repo = ", ".join(f"{v['name']} {sum(p['repo'] == v['name'] for p in data['pieces'])}" for v in data["repos"])
    print(f"wrote {args.out}: {len(data['pieces'])} blueprints ({by_repo}), {len(data['nodes'])} branches, "
          f"{args.out.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main(sys.argv[1:])
