"""Delete keeps a branch whose commits are nowhere else (judge 10 daily 5).

SPEC's command table: Delete "removes the session and its copy of the
project. The branch stays unless you tick it". Real git repositories here:
a session's worktree on its own branch, the teardown's real ``Kill`` →
``GitWorktree.Cleanup``, and the branch looked for afterwards.
"""

from __future__ import annotations

import subprocess

import pytest

from backend.session.git.worktree import GitWorktree
from backend.web import server
from backend.web.core import branch_keep
from backend.web.core import session_end
from backend.web.core import session_teardown as td

from tests.unit._ending import Inst, world


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "acme-api"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "README").write_text("hi\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "first")
    return repo


class GitInst(Inst):
    """A session whose Kill is the engine's real worktree cleanup."""

    def __init__(self, title, repo, wt, *, commits=0):
        super().__init__(title, wt)
        self.Branch = "crustacean/" + title
        _git(repo, "worktree", "add", "-q", "-b", self.Branch, str(wt))
        _git(wt, "config", "user.email", "t@example.com")
        _git(wt, "config", "user.name", "t")
        for i in range(commits):
            (wt / ("%s-%d.txt" % (title, i))).write_text("work %d\n" % i)
            _git(wt, "add", "-A")
            _git(wt, "commit", "-q", "-m", "work %d" % i)
        self._gw = GitWorktree(str(repo), str(wt), title, self.Branch)

    def GetGitWorktree(self):
        return self._gw

    def Kill(self):
        self.kills += 1
        self._gw.Cleanup()


def _branches(repo):
    return set(_git(repo, "branch", "--format=%(refname:short)").split())


@pytest.fixture
def w(monkeypatch, tmp_path):
    return world(monkeypatch, tmp_path)


def _add(eng, inst):
    eng.instances[inst.Title] = inst
    return inst


def test_a_delete_keeps_a_branch_with_commits_that_are_nowhere_else(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("search-index", repo, tmp_path / "wt", commits=2))
    assert branch_keep.at_risk(inst) == {"branch": inst.Branch, "commits": 2}
    session_end.end_session(eng, "search-index", wipe=True, scrub=True)
    assert not (tmp_path / "wt").exists()  # the copy goes
    assert inst.Branch in _branches(repo)  # the branch and its 2 commits stay
    assert _git(repo, "rev-list", "--count", "main.." + inst.Branch) == "2"


def test_the_explicit_word_deletes_it(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("search-index", repo, tmp_path / "wt", commits=2))
    session_end.end_session(
        eng, "search-index", wipe=True, scrub=True, delete_branch=True
    )
    assert inst.Branch not in _branches(repo)


def test_a_merged_or_pushed_or_empty_branch_still_goes(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    merged = _add(eng, GitInst("merged", repo, tmp_path / "a", commits=1))
    _git(repo, "merge", "-q", "--no-edit", merged.Branch)
    pushed = _add(eng, GitInst("pushed", repo, tmp_path / "b", commits=1))
    sha = _git(repo, "rev-parse", pushed.Branch)
    _git(repo, "update-ref", "refs/remotes/origin/" + pushed.Branch, sha)
    empty = _add(eng, GitInst("empty", repo, tmp_path / "c"))
    for i in (merged, pushed, empty):
        assert branch_keep.at_risk(i) is None
    session_end.end_sessions(
        eng, ["merged", "pushed", "empty"], wipe=True, scrub=True, wait=True
    )
    assert _branches(repo) == {"main"}


def test_a_squash_merged_branch_goes_too(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("squashed", repo, tmp_path / "wt", commits=2))
    _git(repo, "merge", "-q", "--squash", inst.Branch)
    _git(repo, "commit", "-q", "-m", "squash")
    assert branch_keep.at_risk(inst) is None
    session_end.end_session(eng, "squashed", wipe=True, scrub=True)
    assert inst.Branch not in _branches(repo)


def test_the_kept_branch_is_journalled_with_the_word(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("x", repo, tmp_path / "wt", commits=1))
    rec = td.capture(eng, inst, "x", wipe=True, delete_branch=True)
    assert rec.to_json()["delete_branch"] is True
    assert td.Teardown(**rec.to_json()).delete_branch is True
    assert (
        td.Teardown(**dict(rec.to_json(), delete_branch=False)).delete_branch is False
    )


def test_the_confirm_words():
    assert branch_keep.commits_text(1) == "1 commit is nowhere else"
    assert branch_keep.commits_text(2) == "2 commits are nowhere else"


# --- the routes ----------------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    return TestClient(server.app)


def test_the_check_says_the_number_before_the_press(w, tmp_path, client):
    eng, _ = w
    repo = _repo(tmp_path)
    _add(eng, GitInst("search-index", repo, tmp_path / "a", commits=2))
    _add(eng, GitInst("empty", repo, tmp_path / "b"))
    r = client.get("/api/delete-check", params={"titles": "search-index,empty"})
    assert r.status_code == 200, r.text
    assert r.json() == {
        "sessions": [
            {
                "title": "search-index",
                "branch": "crustacean/search-index",
                "commits": 2,
            }
        ],
        "commits": 2,
    }
    assert client.get("/api/delete-check").status_code == 400


def test_one_sessions_check_has_its_own_route_for_another_computer(w, tmp_path, client):
    # The rail asks another computer per session (the proxy forwards only
    # /api/instances/<dev>::<title>/...); the same answer as the list route.
    eng, _ = w
    repo = _repo(tmp_path)
    _add(eng, GitInst("search-index", repo, tmp_path / "a", commits=2))
    r = client.get("/api/instances/search-index/delete-check")
    assert r.status_code == 200, r.text
    assert r.json()["commits"] == 2
    assert r.json()["sessions"][0]["title"] == "search-index"
    assert client.get("/api/instances/nobody/delete-check").json()["commits"] == 0


def test_every_delete_door_passes_the_word_and_defaults_to_keeping(
    w, tmp_path, client, monkeypatch
):
    eng, _ = w
    seen = []

    def fake_one(engine, title, **kw):
        seen.append(("one", title, kw.get("delete_branch")))
        return {"title": title, "wiped": True, "children": []}

    def fake_many(engine, titles, **kw):
        seen.append(("many", list(titles), kw.get("delete_branch")))
        return {"ended": [], "in_use": {}, "failed": {}}

    monkeypatch.setattr(session_end, "end_session", fake_one)
    monkeypatch.setattr(session_end, "end_sessions", fake_many)
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server._peer_guard, "refusal", lambda *a: None)
    for t in ("a", "b"):
        eng.instances[t] = Inst(t, tmp_path)
    assert client.delete("/api/instances/a").status_code == 200
    assert client.delete("/api/instances/a?delete_branch=1").status_code == 200
    assert client.post("/api/instances/a/cleanup").status_code == 200
    assert (
        client.post("/api/instances/a/cleanup", json={"delete_branch": True})
    ).status_code == 200
    body = {"titles": ["a", "b"], "wipe": True, "scrub": True}
    assert client.post("/api/instances/end", json=body).status_code == 200
    body["delete_branch"] = True
    assert client.post("/api/instances/end", json=body).status_code == 200
    assert seen == [
        ("one", "a", False),
        ("one", "a", True),
        ("one", "a", False),
        ("one", "a", True),
        ("many", ["a", "b"], False),
        ("many", ["a", "b"], True),
    ]


def _detached_commit(wt, branch):
    _git(wt, "checkout", "-q", "--detach")
    (wt / "try.txt").write_text("an experiment\n")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "experiment")
    sha = _git(wt, "rev-parse", "HEAD")
    _git(wt, "checkout", "-q", branch)
    return sha


@pytest.mark.parametrize("tick", [True, False])
def test_a_commit_made_off_the_branch_survives_a_delete_with_or_without_the_tick(
    w, tmp_path, client, tick
):
    """Judge 12, blocker 2: with "Also delete its branch" ticked, a commit
    made on a detached HEAD was lost, and the count beside the box left it
    out."""
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("search-index", repo, tmp_path / "wt", commits=1))
    sha = _detached_commit(tmp_path / "wt", inst.Branch)
    r = client.get("/api/delete-check", params={"titles": "search-index"})
    assert r.json()["commits"] == 2  # the branch's one and the loose one
    assert r.json()["sessions"][0]["loose"] == 1
    session_end.end_session(
        eng, "search-index", wipe=True, scrub=True, delete_branch=tick
    )
    assert not (tmp_path / "wt").exists()
    loose = inst.Branch + "-loose-" + sha[:7]
    assert loose in _branches(repo)
    assert _git(repo, "rev-parse", loose) == sha
    assert (inst.Branch in _branches(repo)) is (not tick)


def test_only_a_loose_commit_counts_and_keeps_no_branch_without_work(w, tmp_path):
    eng, _ = w
    repo = _repo(tmp_path)
    inst = _add(eng, GitInst("empty", repo, tmp_path / "wt"))
    sha = _detached_commit(tmp_path / "wt", inst.Branch)
    risk = branch_keep.at_risk(inst)
    assert risk == {
        "branch": inst.Branch,
        "commits": 1,
        "branch_commits": 0,
        "loose": 1,
    }
    assert not branch_keep.holds_branch(risk)
    session_end.end_session(eng, "empty", wipe=True, scrub=True)
    assert inst.Branch not in _branches(repo)  # nothing of its own
    assert _git(repo, "rev-parse", inst.Branch + "-loose-" + sha[:7]) == sha
