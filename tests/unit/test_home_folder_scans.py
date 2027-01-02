"""Issue #632: a session in the home folder must not make MindFlock walk it.

On macOS every child process that enters ``~/Library`` raises its own privacy
prompt, so what matters is whether git reads the directories at all. git says
so itself: with trace2 on, each walk for untracked files logs a
``read_directory`` entry.
"""

from __future__ import annotations

import subprocess

import pytest

from backend import gitutil
from backend.config import red_zones
from backend.session.git.diff import GitWorktreeDiffMixin, scratch_index_env
from backend.web import server
from backend.web.core import code_map, flight_driver, git_ops, snapshot
from backend.web.core import workspaces as ws


def _git(cwd, *args):
    subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


def _repo(path):
    (path / "Library" / "App").mkdir(parents=True)
    (path / "Library" / "App" / "data.env").write_text("x\n")
    (path / ".zshrc").write_text("a\n")
    _git(path, "init", "-q")
    _git(path, "add", ".zshrc")
    _git(path, "commit", "-qm", "init")
    (path / ".zshrc").write_text("a\nb\n")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "Users" / "me"
    h.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("USERPROFILE", str(h))
    return h


class _Worktree(GitWorktreeDiffMixin):
    def __init__(self, path):
        self.worktreePath = str(path)

    def run_git_command(self, path, *args):
        return gitutil.git(args, path, timeout=30).stdout


def _scratch_diff(p):
    with scratch_index_env(p) as env:
        return gitutil.git(["diff", "--stat"], p, timeout=30, env=env).stdout


PROBES = {
    "is_dirty": git_ops._is_dirty,
    "fingerprint": lambda p: snapshot._worktree_fingerprint(p, "HEAD"),
    "scratch_index": _scratch_diff,
    "diff": lambda p: _Worktree(p)._diff_uncached().Content,
    "map": lambda p: code_map.list_files(p)[0],
    "zones": lambda p: red_zones.zone_files(
        p, [{"re": red_zones.compile_pattern(s), "pattern": s} for s in RULES]
    )[0],
    "when_diff": lambda p: flight_driver.when_diff({"id": p}, p),
}
RULES = (".zshrc", "*.env")


@pytest.mark.parametrize("name", PROBES)
def test_background_probes_never_walk_a_home_repo(name, home, tmp_path, monkeypatch):
    def walked(path, log):
        monkeypatch.setenv("GIT_TRACE2_EVENT", str(log))
        assert PROBES[name](str(path))  # still answers, from tracked files
        monkeypatch.delenv("GIT_TRACE2_EVENT")
        text = log.read_text()
        assert '"event":"start"' in text
        return "read_directory" in text or '"fill_directory"' in text

    project = tmp_path / "project"
    project.mkdir()
    assert walked(_repo(project), tmp_path / "project.log")  # the control
    assert not walked(_repo(home), tmp_path / "home.log")


def test_zone_in_a_home_repo_still_lists_a_named_path(home):
    _repo(home)
    (home / ".ssh").mkdir()
    (home / ".ssh" / "config").write_text("x")
    # The second rule can't be scoped to a path; the first still is.
    rules = [
        {"re": red_zones.compile_pattern(s), "pattern": s} for s in ("/.ssh/", "[ab].x")
    ]
    assert red_zones.zone_files(str(home), rules)[0] == [".ssh/config"]


def test_in_home_repo(home, tmp_path):
    assert not gitutil.in_home_repo(str(home))  # no repo at all
    sub = home / "notes"
    sub.mkdir()
    project = home / "project"
    project.mkdir()
    _repo(project)
    assert not gitutil.in_home_repo(str(project))
    _repo(home)
    assert gitutil.in_home_repo(str(home))
    assert gitutil.in_home_repo(str(sub))  # `git status` there covers ~
    assert not gitutil.in_home_repo(str(project))  # its own root
    wt = home / "wt"
    _git(home, "worktree", "add", "-q", str(wt))
    assert not gitutil.in_home_repo(str(wt))


def test_is_home_or_parent(home, tmp_path):
    assert gitutil.is_home_or_parent(str(home))
    assert gitutil.is_home_or_parent(str(home.parent))
    assert gitutil.is_home_or_parent("/")
    link = tmp_path / "link"
    link.symlink_to(home)
    assert gitutil.is_home_or_parent(str(link))
    (home / "project").mkdir()
    assert not gitutil.is_home_or_parent(str(home / "project"))
    assert not gitutil.is_home_or_parent(str(home / "missing"))
    assert not gitutil.is_home_or_parent("")


@pytest.mark.parametrize("where", ["~", "parent"])
def test_git_init_is_refused_in_home_and_above(where, home):
    target = home if where == "~" else home.parent
    with pytest.raises(ValueError, match="home folder"):
        server._prepare_plain_repo("~" if where == "~" else str(target), True)
    assert not (target / ".git").exists()
    # Without a repo the session still starts there.
    assert server._prepare_plain_repo(str(target), False) == (
        str(target.resolve()),
        False,
    )


def test_git_init_still_works_below_home_and_an_existing_home_repo_opens(home):
    (home / "project").mkdir()
    assert server._prepare_plain_repo("~/project", True)[1] is True
    _repo(home)
    assert server._prepare_plain_repo("~", True) == (str(home.resolve()), True)


def test_recent_measures_neither_in_place_folders_nor_home(home, tmp_path, monkeypatch):
    own = tmp_path / "own"
    plain = tmp_path / "plain"
    root = tmp_path / "managed"
    managed = root / "pr-1"
    for d in (own, plain, managed):
        d.mkdir(parents=True)
    closed = [
        {"id": "1", "title": "own", "folder": str(own), "in_place": True},
        {"id": "2", "title": "home", "folder": str(home), "in_place": True},
        {"id": "3", "title": "old", "folder": str(home)},  # flag missing
        {"id": "4", "title": "plain", "folder": str(plain)},
        # In place, but in a directory under MindFlock's own roots.
        {"id": "5", "title": "copy", "folder": str(managed), "in_place": True},
    ]
    monkeypatch.setattr(server, "_load_recently_closed", lambda: closed)
    monkeypatch.setattr(server, "_workspace_roots", lambda: [str(root)])
    monkeypatch.setattr(server.ENGINE, "instances", {}, raising=False)
    monkeypatch.setattr(server, "_dir_size_bytes", lambda p: 4096)
    rows = {r["title"]: r["size_bytes"] for r in ws.recent_rows(sizes=True)["rows"]}
    assert rows == {
        "own": None,
        "home": None,
        "old": None,
        "plain": 4096,
        "copy": 4096,
    }
