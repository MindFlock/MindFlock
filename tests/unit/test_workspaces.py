"""Unit tests for :mod:`backend.web.core.workspaces`.

The path-safety helpers now live standalone, so lock them directly — especially
``_remove_worktree_path``, the guarded permanent-deletion path that must refuse
anything outside the managed workspace roots.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import os
import pathlib
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.web import server
from backend.web.core import workspaces as ws
from backend.workspace_setup import refresher_dirname


# --------------------------------------------------------------------------- #
# _strictly_under
# --------------------------------------------------------------------------- #
def test_strictly_under_true_for_child(tmp_path):
    root = tmp_path / "root"
    child = root / "a" / "b"
    child.mkdir(parents=True)
    assert ws._strictly_under(str(child), str(root)) is True


def test_strictly_under_rejects_equal_path(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert ws._strictly_under(str(root), str(root)) is False


def test_strictly_under_rejects_parent_escape(tmp_path):
    root = tmp_path / "root"
    sibling = tmp_path / "sibling"
    root.mkdir()
    sibling.mkdir()
    # A sibling is not under root even though it shares the tmp prefix.
    assert ws._strictly_under(str(sibling), str(root)) is False


# --------------------------------------------------------------------------- #
# _classify_workspace
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "name,root,expected",
    [
        ("_base_foo", "/x", "base"),
        (refresher_dirname("testmon"), "/x", "refresher"),
        ("pr-1234", "/x", "pr"),
        ("something.clone-tmp", "/x", "tmp"),
        ("leaf_abc", "/home/u/.mindflock/worktrees", "worktree"),
        ("random-folder", "/x", "workspace"),
    ],
)
def test_classify_workspace(name, root, expected):
    assert ws._classify_workspace(name, root) == expected


# --------------------------------------------------------------------------- #
# _worktree_in_use_by_other
# --------------------------------------------------------------------------- #
def test_worktree_in_use_by_other(monkeypatch, tmp_path):
    wt = tmp_path / "shared"
    wt.mkdir()
    other = SimpleNamespace()
    other.GetWorktreePath = lambda: str(wt)
    monkeypatch.setattr(server.ENGINE, "instances", {"copy": other}, raising=False)
    assert ws._worktree_in_use_by_other(str(wt), exclude_title="origin") is True
    # Excluding the only holder → not in use by anyone *else*.
    assert ws._worktree_in_use_by_other(str(wt), exclude_title="copy") is False
    # A different dir isn't in use.
    assert (
        ws._worktree_in_use_by_other(str(tmp_path / "other"), exclude_title="x")
        is False
    )


def test_worktree_in_use_by_other_blank_path():
    assert ws._worktree_in_use_by_other("", exclude_title="x") is False


# --------------------------------------------------------------------------- #
# _remove_worktree_path — the destructive-operation guard
# --------------------------------------------------------------------------- #
def test_remove_refuses_path_outside_managed_roots(monkeypatch, tmp_path):
    managed = tmp_path / "managed"
    managed.mkdir()
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("do not delete")
    monkeypatch.setattr(server, "_workspace_roots", lambda: [str(managed)])

    assert ws._remove_worktree_path(str(outside)) is False
    assert outside.exists()  # untouched — refused because it's not under a root


def test_remove_returns_false_for_missing_dir(monkeypatch, tmp_path):
    managed = tmp_path / "managed"
    managed.mkdir()
    monkeypatch.setattr(server, "_workspace_roots", lambda: [str(managed)])
    assert ws._remove_worktree_path(str(managed / "gone")) is False


def test_remove_deletes_dir_under_managed_root(monkeypatch, tmp_path):
    managed = tmp_path / "managed"
    leaf = managed / "leaf_abc123"
    leaf.mkdir(parents=True)
    (leaf / "f.txt").write_text("x")
    monkeypatch.setattr(server, "_workspace_roots", lambda: [str(managed)])
    # Neutralise the editor/trust side effects — this test only asserts deletion.
    monkeypatch.setattr(ws, "_close_cursor_window", lambda p: None)
    monkeypatch.setattr(ws, "_remove_trust_entry", lambda p: None)

    assert ws._remove_worktree_path(str(leaf)) is True
    assert not leaf.exists()


# --------------------------------------------------------------------------- #
# _worktree_gitdir / _worktree_repo_path — the "never a repo" discriminator
# --------------------------------------------------------------------------- #
def test_gitdir_empty_for_a_real_repo(tmp_path):
    """A clone's ``.git`` is a DIRECTORY — the sweep must see nothing here."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    assert ws._worktree_gitdir(str(repo)) == ""


def test_gitdir_empty_for_a_plain_folder(tmp_path):
    plain = tmp_path / "notes"
    plain.mkdir()
    assert ws._worktree_gitdir(str(plain)) == ""


def test_gitdir_reads_a_linked_worktree_pointer(tmp_path):
    leaf = tmp_path / "leaf_abc"
    leaf.mkdir()
    admin = tmp_path / "repo" / ".git" / "worktrees" / "leaf_abc"
    admin.mkdir(parents=True)
    (leaf / ".git").write_text("gitdir: %s\n" % admin)
    # git writes this back-pointer for a linked worktree, and only for one.
    (admin / "gitdir").write_text("%s\n" % (leaf / ".git"))
    assert ws._worktree_gitdir(str(leaf)) == str(admin)


def test_gitdir_ignores_a_git_file_that_is_not_a_pointer(tmp_path):
    leaf = tmp_path / "leaf_abc"
    leaf.mkdir()
    (leaf / ".git").write_text("this is not a worktree\n")
    assert ws._worktree_gitdir(str(leaf)) == ""


def test_gitdir_refuses_a_separate_git_dir_repository(tmp_path):
    """`git init --separate-git-dir` makes a REAL repo whose .git is a file.

    So is a submodule checkout. Both would pass a bare "starts with gitdir:"
    test, and both are working trees somebody would be furious to lose — which
    is why the predicate also demands the pointer run through the repo's
    `worktrees/` dir and carry git's back-pointer.
    """
    repo = tmp_path / "sepdir_repo"
    elsewhere = tmp_path / "elsewhere.git"
    subprocess.run(
        ["git", "init", "-q", "--separate-git-dir", str(elsewhere), str(repo)],
        check=True,
    )
    assert (repo / ".git").is_file()  # the shape the naive test would accept
    assert ws._worktree_gitdir(str(repo)) == ""


def test_gitdir_refuses_a_submodule_style_pointer(tmp_path):
    leaf = tmp_path / "sub"
    leaf.mkdir()
    admin = tmp_path / "parent" / ".git" / "modules" / "sub"
    admin.mkdir(parents=True)
    (leaf / ".git").write_text("gitdir: %s\n" % admin)
    (admin / "gitdir").write_text("%s\n" % (leaf / ".git"))
    assert ws._worktree_gitdir(str(leaf)) == ""


@pytest.mark.parametrize(
    "gitdir,expected",
    [
        ("/r/.git/worktrees/leaf", "/r"),
        ("/r/repo.git/worktrees/leaf", "/r/repo.git"),  # bare repo
        ("/r/.git", ""),  # not a worktree pointer at all
        ("", ""),
    ],
)
def test_worktree_repo_path(gitdir, expected):
    assert ws._worktree_repo_path(gitdir) == expected


# --------------------------------------------------------------------------- #
# The merged Recently-closed page + the unused-worktree sweep
# --------------------------------------------------------------------------- #
def _git_q(*args: str, cwd: str) -> None:
    cp = subprocess.run(
        ["git", "-C", cwd, "-c", "user.email=t@t", "-c", "user.name=t", *args],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0, cp.stderr + cp.stdout


def _iso_days_ago(days: float) -> str:
    """A closed_at stamp `days` in the past, in the store's own format."""
    when = datetime.datetime.now().astimezone() - datetime.timedelta(days=days)
    return when.isoformat()


def _age(path: str, days: float, only: str = "all") -> None:
    """Backdate a worktree by ``days``.

    ``only`` picks which signal moves — ``"dir"`` the checkout's own mtime,
    ``"git"`` the linked worktree's admin stamps in the base repo, ``"all"``
    both. The knob matters: ``_last_used`` exists BECAUSE those two disagree, so
    a test that always moves them together cannot see the aggregation at all.
    """
    when = time.time() - days * 86400.0
    targets = [] if only == "git" else [path]
    gitdir = ws._worktree_gitdir(path)
    if gitdir and only != "dir":
        targets += [os.path.join(gitdir, n) for n in ("index", "HEAD", "logs/HEAD", "")]
    for t in targets:
        if t and os.path.exists(t):
            os.utime(t, (when, when))


@pytest.fixture()
def wt_world(tmp_path, monkeypatch):
    """A real base repo plus a tmp worktrees root, wired as the managed roots.

    Real ``git worktree add`` output, not a fabricated ``.git`` file: the sweep
    reads the gitdir pointer, runs ``git status`` in the leaf and prunes the
    registration afterwards, and a fake would quietly bypass all three.
    """
    repo = tmp_path / "base"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    (repo / "a.txt").write_text("one\n")
    _git_q("add", "-A", cwd=str(repo))
    _git_q("commit", "-q", "-m", "init", cwd=str(repo))

    wt_root = tmp_path / "worktrees"
    wt_root.mkdir()
    flat = tmp_path / "workspaces"  # the provisioning root: clones live here
    flat.mkdir()
    real_root = os.path.realpath(str(wt_root))
    monkeypatch.setattr(ws, "_worktrees_root", lambda: real_root)
    monkeypatch.setattr(
        server,
        "_workspace_roots",
        lambda: [os.path.realpath(str(flat)), real_root],
    )
    monkeypatch.setattr(server, "_close_cursor_window", lambda p: None)
    monkeypatch.setattr(server, "_remove_trust_entry", lambda p: None)
    monkeypatch.setattr(ws, "_close_cursor_window", lambda p: None)
    monkeypatch.setattr(ws, "_remove_trust_entry", lambda p: None)
    monkeypatch.setattr(server.ENGINE, "instances", {}, raising=False)
    monkeypatch.setattr(server, "_load_recently_closed", lambda: [])
    monkeypatch.setattr(server, "_save_recently_closed", lambda items: None)

    def add(branch: str, sub: str = "") -> str:
        """A real linked worktree, nested under branch slugs like the engine's."""
        leaf = str(wt_root / (sub or branch))
        _git_q("worktree", "add", "-q", "-b", branch, leaf, cwd=str(repo))
        return leaf

    def add_detached(sub: str) -> str:
        """A detached checkout — the shape MindFlock's verify worktrees have."""
        leaf = str(wt_root / sub)
        _git_q("worktree", "add", "-q", "--detach", leaf, "HEAD", cwd=str(repo))
        return leaf

    return SimpleNamespace(
        repo=repo, root=wt_root, flat=flat, add=add, add_detached=add_detached
    )


def test_recent_rows_merges_closed_and_disk_and_hides_protected(wt_world, monkeypatch):
    stale = wt_world.add("feature/stale", "feature/stale_g7")
    _age(stale, 40)
    fresh = wt_world.add("feature/fresh", "feature/fresh_h8")
    _age(fresh, 1)
    # A protected base clone: counted, never a row. A pr-* review clone in the
    # same root IS a row — it is disk the user can reclaim, just never by the
    # worktree sweep.
    (wt_world.flat / "_base_repo").mkdir()
    (wt_world.flat / "pr-9").mkdir()
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [
            {
                "id": "c1",
                "title": "sess",
                "branch": "feature/stale",
                "folder": stale,
                "closed_at": "2026-01-01T00:00:00+00:00",
            }
        ],
    )
    data = ws.recent_rows()
    rows = {r["name"]: r for r in data["rows"]}
    # The closed session's worktree is ONE row (not one per surface), carrying
    # both identities; the other worktree shows up as an on-disk row.
    assert rows["feature/stale_g7"]["source"] == "closed"
    assert rows["feature/stale_g7"]["title"] == "sess"
    assert rows["feature/fresh_h8"]["source"] == "disk"
    assert rows["pr-9"]["source"] == "disk"
    assert rows["pr-9"]["worktree"] is False  # a clone
    assert "_base_repo" not in rows
    assert data["hidden"]["protected"] == 1
    assert data["hidden"]["protected_names"] == ["_base_repo"]


def test_recent_rows_name_the_project_folder(wt_world, monkeypatch, tmp_path):
    """A worktree's own path names its branch, never the project: each row
    says which folder it was cut from, so the page can be searched by it."""
    closed = wt_world.add("feature/closed", "feature/closed_a1")
    on_disk = wt_world.add("feature/disk", "feature/disk_b2")
    own = tmp_path / "own-repo"
    own.mkdir()
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [
            {
                "id": "c1",
                "title": "wt",
                "branch": "feature/closed",
                "folder": closed,
                "closed_at": "2026-01-01T00:00:00+00:00",
                # The session's own record wins: it outlives the directory.
                "data": {"worktree": {"repo_path": "/somewhere/shop-api"}},
            },
            {
                "id": "c2",
                "title": "inplace",
                "branch": "main",
                "folder": str(own),
                "in_place": True,
                "closed_at": "2026-01-01T00:00:00+00:00",
                "data": {"path": str(own)},
            },
        ],
    )
    rows = {r["id"]: r for r in ws.recent_rows()["rows"]}
    assert rows["c1"]["repo"] == "/somewhere/shop-api"
    # Its own directory IS the folder: nothing to say twice.
    assert rows["c2"]["repo"] == ""
    # A leftover worktree no session accounts for: read from its gitdir.
    disk = rows["disk:" + on_disk]
    assert os.path.realpath(disk["repo"]) == os.path.realpath(str(tmp_path / "base"))


def test_recent_rows_hides_what_a_live_session_is_using(wt_world, monkeypatch):
    live = wt_world.add("feature/busy", "feature/busy_i9")
    inst = SimpleNamespace(Title="busy", GetWorktreePath=lambda: live)
    monkeypatch.setattr(server.ENGINE, "instances", {"busy": inst}, raising=False)
    data = ws.recent_rows()
    assert data["rows"] == []
    assert data["hidden"]["active_titles"] == ["busy"]


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
def test_recent_route_shape(wt_world):
    wt_world.add("feature/r", "feature/r_j0")
    body = json.loads(asyncio.run(server.recent_list()).body)
    assert "stale_days" not in body  # the 7-day sweep went (T2-2)
    assert [r["name"] for r in body["rows"]] == ["feature/r_j0"]
    assert body["rows"][0]["size_bytes"] is None  # the no-du fast path


def test_delete_refuses_a_path_inside_a_workspace(monkeypatch, tmp_path):
    """The "direct child" rule the endpoint's docstring always claimed: a deep
    path used to pass every guard, and the base-clone protection tests only the
    basename — so `<root>/_base_repo/src` deleted a subtree inside a protected
    clone."""
    managed = tmp_path / "ws"
    inside = managed / "_base_repo" / "src"
    inside.mkdir(parents=True)
    (inside / "keep.txt").write_text("do not delete")
    monkeypatch.setattr(
        server, "_workspace_roots", lambda: [os.path.realpath(str(managed))]
    )
    resp = asyncio.run(server.delete_workspace({"path": str(inside)}))
    assert resp.status_code == 400
    assert (inside / "keep.txt").exists()


def test_wipe_refuses_a_worktree_a_live_session_still_shares(wt_world, monkeypatch):
    """A copy and its origin share one worktree, so a closed session's wipe can
    be aimed at a directory a RUNNING session is working in."""
    shared = wt_world.add("feature/shared", "feature/shared_c3")
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [{"id": "c1", "title": "origin", "folder": shared}],
    )
    inst = SimpleNamespace(Title="copy", GetWorktreePath=lambda: shared)
    monkeypatch.setattr(server.ENGINE, "instances", {"copy": inst}, raising=False)
    resp = asyncio.run(server.forget_recently_closed("c1", {"wipe": True}))
    assert resp.status_code == 409
    assert os.path.isdir(shared)


def test_empty_dir_prune_never_reaches_inside_a_worktree(wt_world):
    """Only the branch-slug scaffolding, never a checkout's own empty dirs.

    A running agent's tooling makes them (logs/, dist/, a .venv skeleton), git
    tracks none of them, and nothing would put them back.
    """
    live = wt_world.add("feature/live", "feature/live_e5")
    (pathlib.Path(live) / "logs").mkdir()
    (pathlib.Path(live) / ".venv" / "lib" / "python3.12").mkdir(parents=True)
    scaffold = wt_world.root / "feature" / "left-behind"
    scaffold.mkdir(parents=True)

    removed = ws._prune_empty_worktree_dirs()

    assert (pathlib.Path(live) / "logs").is_dir()
    assert (pathlib.Path(live) / ".venv" / "lib" / "python3.12").is_dir()
    assert not scaffold.exists()
    assert removed == 1
    assert wt_world.root.is_dir()  # never the root itself


# --------------------------------------------------------------------------- #
# recent_rows: sizes are opt-in, and every row carries a stable identity
# --------------------------------------------------------------------------- #
def test_recent_rows_only_measures_the_disk_when_asked(wt_world, monkeypatch):
    """A ``du`` per row stats every file in the tree, which is why the page
    loads without it. So the default must not shell out at all — and ``?sizes=1``
    must fill BOTH the rows and the protected directories it only counts."""
    leaf = wt_world.add("feature/measured", "feature/measured_s1")
    base = wt_world.root / "_base_measured"
    base.mkdir()
    subprocess.run(["git", "init", "-q", str(base)], check=True)

    measured: list = []

    def _du(path: str) -> int:
        measured.append(path)
        return 4096

    monkeypatch.setattr(server, "_dir_size_bytes", _du)

    quiet = ws.recent_rows(sizes=False)
    assert measured == []
    assert all(r["size_bytes"] is None for r in quiet["rows"])
    assert quiet["hidden"]["protected_bytes"] == 0

    loud = ws.recent_rows(sizes=True)
    assert measured  # the du really ran
    assert [r["size_bytes"] for r in loud["rows"] if r["exists"]] == [4096]
    # The protected clone is not a row, but its bytes are still reported: it is
    # exactly the kind of directory the page exists to explain.
    assert loud["hidden"]["protected_names"] == ["_base_measured"]
    assert loud["hidden"]["protected_bytes"] == 4096
    assert leaf  # (the row above)


def test_recent_row_identity_is_the_store_id_or_the_path(wt_world, monkeypatch):
    """Two kinds of row, two id namespaces — and a closed entry always OWNS its
    directory, so a directory that already has a closed row must never turn up a
    second time as a bare disk row."""
    both = wt_world.add("feature/both", "feature/both_i1")
    orphan = wt_world.add("feature/orphan", "feature/orphan_i2")
    gone = str(wt_world.root / "feature" / "vanished_i3")
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [
            {
                "id": "sess-both",
                "title": "both",
                "branch": "feature/both",
                "folder": both,
            },
            {
                "id": "sess-gone",
                "title": "gone",
                "branch": "feature/gone",
                "folder": gone,
            },
        ],
    )
    rows = {r["id"]: r for r in ws.recent_rows()["rows"]}
    assert rows["sess-both"]["source"] == "closed" and rows["sess-both"]["exists"]
    assert rows["disk:" + orphan]["source"] == "disk"
    assert rows["disk:" + orphan]["title"] is None
    # The closed entry whose directory is gone is still a row (its identity is
    # the session, not the disk) — and it is the only row for that path.
    assert rows["sess-gone"]["exists"] is False
    assert "disk:" + gone not in rows
    # ...and the live directory is claimed, so it has exactly one row.
    assert [p for p in rows if p.startswith("disk:")] == ["disk:" + orphan]


def test_scan_skips_a_root_it_cannot_read_and_a_broken_symlink(
    wt_world, tmp_path, monkeypatch
):
    """A managed root can disappear (an unmounted volume, a deleted provisioning
    dir) — that must cost the caller the one root, never the whole listing. And a
    dangling symlink is not a workspace: ``is_dir`` says so, and classifying it
    would put an undeletable row on the page."""
    missing = tmp_path / "not-there"
    os.symlink(str(tmp_path / "nowhere"), str(wt_world.flat / "dangling"))
    real = wt_world.add("feature/real", "feature/real_r1")
    monkeypatch.setattr(
        server,
        "_workspace_roots",
        lambda: [
            os.path.realpath(str(missing)),
            os.path.realpath(str(wt_world.flat)),
            ws._worktrees_root(),
        ],
    )
    names = {e["path"] for e in ws.scan_workspaces({}, False)}
    assert real in names
    assert str(wt_world.flat / "dangling") not in names


# --------------------------------------------------------------------------- #
# _worktree_gitdir: the pointer forms it must resolve, and the ones it refuses
# --------------------------------------------------------------------------- #
def test_gitdir_resolves_a_relative_pointer(wt_world):
    """``git worktree add --relative-paths`` (and git's own
    ``worktree.useRelativePaths``) writes the pointer relative to the leaf. It
    still names a real linked worktree, so it must resolve — the sweep's whole
    safety model hangs off this answering non-empty for exactly these."""
    leaf = wt_world.add("feature/rel", "feature/rel_p1")
    absolute = ws._worktree_gitdir(leaf)
    assert absolute
    rel = os.path.relpath(absolute, leaf)
    pathlib.Path(leaf, ".git").write_text("gitdir: %s\n" % rel)
    assert ws._realpath(ws._worktree_gitdir(leaf)) == ws._realpath(absolute)


def test_gitdir_tolerates_crlf_and_trailing_whitespace(wt_world):
    """The pointer file is written by git, but it is a plain text file a user (or
    a Windows checkout) can round-trip — and a stray ``\\r`` must not make a real
    worktree read as "not a worktree" and stop the sweep from ever taking it."""
    leaf = wt_world.add("feature/crlf", "feature/crlf_p2")
    gitdir = ws._worktree_gitdir(leaf)
    assert gitdir
    pathlib.Path(leaf, ".git").write_bytes(
        ("gitdir: %s   \r\n" % gitdir).encode("utf-8")
    )
    assert ws._worktree_gitdir(leaf) == gitdir


# --------------------------------------------------------------------------- #
# The routes on top: /api/workspaces (delete + list) and the forget endpoint
# --------------------------------------------------------------------------- #
def test_delete_accepts_a_nested_worktree_leaf_and_prunes_its_own_repo(wt_world):
    """The listed-workspace guard must not cost the sweep's main subject: a
    worktree whose branch has slashes in it nests several levels under the root,
    so "a direct child of a managed root" is false for every one of them —
    ``scan_workspaces`` is what makes them listed, and it is what the guard has
    to agree with.

    And the registration is pruned through the worktree's OWN gitdir pointer:
    the old test ("is my parent directory called worktrees") is false for a
    nested leaf, so those registrations were never pruned and later made
    ``git worktree add`` for the same branch fail.
    """
    leaf = wt_world.add("feature/deep/thing", "feature/deep/thing_d1")
    assert os.path.basename(os.path.dirname(leaf)) == "deep"  # NOT "worktrees"

    resp = asyncio.run(server.delete_workspace({"path": leaf}))
    assert resp.status_code == 200
    assert not os.path.isdir(leaf)
    listed = subprocess.run(
        ["git", "-C", str(wt_world.repo), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
    ).stdout
    assert leaf not in listed


def test_list_workspaces_keeps_its_shape_and_its_opt_in_sizes(wt_world, monkeypatch):
    """``/api/workspaces`` still answers the raw disk listing after the scan moved
    into core.workspaces — same envelope, same per-row keys, and ``size_bytes``
    still only measured under ``?sizes=1``."""
    leaf = wt_world.add("feature/listed", "feature/listed_l1")
    measured: list = []
    monkeypatch.setattr(
        server, "_dir_size_bytes", lambda p: (measured.append(p), 512)[1]
    )

    body = json.loads(asyncio.run(server.list_workspaces(0)).body)
    assert set(body) == {"workspaces", "roots"}
    row = next(w for w in body["workspaces"] if w["path"] == leaf)
    assert set(row) >= {
        "name",
        "path",
        "root",
        "kind",
        "size_bytes",
        "mtime",
        "active_session",
        "worktree",
        "gitdir",
        "last_used",
    }
    assert row["kind"] == "worktree" and row["worktree"] is True
    assert row["size_bytes"] is None and measured == []

    sized = json.loads(asyncio.run(server.list_workspaces(1)).body)
    assert (
        next(w for w in sized["workspaces"] if w["path"] == leaf)["size_bytes"] == 512
    )


@pytest.fixture()
def closed_store(tmp_path, monkeypatch):
    """A real recently-closed store file behind the ``_recently_closed_path``
    seam, so the forget endpoint's load/save round trip is the real one."""
    path = tmp_path / "recently_closed.json"
    path.write_text("[]")
    monkeypatch.setattr(server, "_recently_closed_path", lambda: str(path))
    return path


def test_forget_refuses_to_wipe_a_folder_a_live_session_shares(
    tmp_path, monkeypatch, closed_store
):
    """A copy and its origin keep one directory, so "wipe the thing I closed" can
    be aimed at the working directory of a session that is still running. 409,
    and nothing is deleted — not the folder, not even the entry."""
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "work.txt").write_text("live\n")
    closed_store.write_text(
        json.dumps([{"id": "c1", "title": "copy", "folder": str(shared)}])
    )
    monkeypatch.setattr(server, "_worktree_in_use_by_other", lambda p, t: True)
    removed: list = []
    monkeypatch.setattr(
        server, "_remove_worktree_path", lambda f, r="": removed.append(f)
    )

    resp = asyncio.run(server.forget_recently_closed("c1", {"wipe": True}))
    assert resp.status_code == 409
    assert removed == []
    assert (shared / "work.txt").exists()
    assert [e["id"] for e in json.loads(closed_store.read_text())] == ["c1"]


def test_forget_never_wipes_an_in_place_folder(tmp_path, monkeypatch, closed_store):
    """An in-place session's folder is the user's own checkout — the entry goes,
    the directory never does, whatever the wipe flag says."""
    own = tmp_path / "my-repo"
    own.mkdir()
    closed_store.write_text(
        json.dumps(
            [{"id": "c1", "title": "here", "folder": str(own), "in_place": True}]
        )
    )
    removed: list = []
    monkeypatch.setattr(
        server, "_remove_worktree_path", lambda f, r="": removed.append(f)
    )

    resp = asyncio.run(server.forget_recently_closed("c1", {"wipe": True}))
    assert resp.status_code == 200
    assert removed == []
    assert own.is_dir()
    assert json.loads(closed_store.read_text()) == []


def test_a_forget_in_flight_does_not_resurrect_a_sibling(
    tmp_path, monkeypatch, closed_store
):
    """Deleting several rows at once fires these concurrently, and a wipe holds
    the request open for as long as the ``rmtree`` takes. The snapshot read at
    the top of the handler is stale by then, so writing it back re-added every
    sibling that had gone in the meantime — each one offering a Reopen that could
    only 410."""
    a_dir, b_dir = tmp_path / "wt-a", tmp_path / "wt-b"
    a_dir.mkdir()
    b_dir.mkdir()
    closed_store.write_text(
        json.dumps(
            [
                {"id": "a", "title": "a", "folder": str(a_dir)},
                {"id": "b", "title": "b", "folder": str(b_dir)},
            ]
        )
    )
    monkeypatch.setattr(server, "_worktree_in_use_by_other", lambda p, t: False)
    interleaved: list = []

    def _remove(folder, repo_path=""):
        # b's forget lands while a's wipe is still running — which is exactly
        # when a's own snapshot goes stale.
        if not interleaved:
            interleaved.append(asyncio.run(server.forget_recently_closed("b")))
        return True

    monkeypatch.setattr(server, "_remove_worktree_path", _remove)

    resp = asyncio.run(server.forget_recently_closed("a", {"wipe": True}))
    assert resp.status_code == 200
    assert interleaved and interleaved[0].status_code == 200
    assert json.loads(closed_store.read_text()) == []


def test_gitdir_refuses_a_pointer_at_a_path_that_does_not_exist(wt_world, tmp_path):
    """No back-pointer to read means no proof, and "no proof" has exactly one
    safe answer. (This is also the shape a pruned-but-not-deleted worktree has.)"""
    leaf = wt_world.root / "feature" / "ghost_p3"
    leaf.mkdir(parents=True)
    (leaf / ".git").write_text(
        "gitdir: %s\n" % (tmp_path / "nowhere" / ".git" / "worktrees" / "ghost")
    )
    assert ws._worktree_gitdir(str(leaf)) == ""
    assert leaf.is_dir()


def test_a_deleted_sessions_row_is_held_and_reopens(wt_world, monkeypatch):
    """The cleanup story, T2-1's other direction: a deleted session's row in
    Recently closed whose folder waits in Left over is ``held`` and counts as
    there, so Reopen is its main action."""
    from backend.web.core import holding

    gone = str(wt_world.root / "feature" / "deleted_q1")
    monkeypatch.setattr(
        holding, "find", lambda path: {"id": "h1"} if path == gone else None
    )
    monkeypatch.setattr(
        server,
        "_load_recently_closed",
        lambda: [
            {
                "id": "d1",
                "title": "deleted",
                "branch": "feature/deleted",
                "folder": gone,
                "closed_at": "2026-01-01T00:00:00+00:00",
                "wiped": True,
            }
        ],
    )
    (row,) = [r for r in ws.recent_rows()["rows"] if r["id"] == "d1"]
    assert row["wiped"] is True and row["held"] is True and row["exists"] is True
    # The phone's list says the same: Reopen, never "worktree gone".
    import json

    (ent,) = json.loads(server.recently_closed().body)
    assert ent["wiped"] is True and ent["exists"] is True
    monkeypatch.setattr(holding, "find", lambda path: None)  # Moved to Trash
    monkeypatch.setattr(
        holding, "trashed", lambda path: {"id": "h1"} if path == gone else None
    )
    (ent,) = json.loads(server.recently_closed().body)
    assert ent["exists"] is False and ent["in_trash"] is True
    # The row says so (never "0 B": a folder not there has no size).
    (row,) = [r for r in ws.recent_rows(sizes=True)["rows"] if r["id"] == "d1"]
    assert row["in_trash"] is True and row["held"] is False
    assert row["exists"] is False and row["size_bytes"] is None
