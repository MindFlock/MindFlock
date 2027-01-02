"""Merge into main on this computer (core.merge_here, newcomer walk N1): a
project with no remote still finishes its work, as a person would by hand:
a fast-forward, else a merge commit, refused before anything is touched
when uncommitted changes collide, aborted on a conflict."""

import os
import subprocess

import pytest

from backend.web.core import merge_here as mh


def _g(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=str(cwd), check=True, capture_output=True, text=True
    ).stdout.strip()


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def repo(tmp_path):
    """A project with no remote: ``main`` checked out in ``proj``, a session
    worktree ``wt`` on branch ``feat`` with one commit of its own."""
    proj = tmp_path / "proj"
    proj.mkdir()
    _g(proj, "init", "-q", "-b", "main")
    _g(proj, "config", "user.name", "Test Person")
    _g(proj, "config", "user.email", "person@example.invalid")
    _g(proj, "config", "commit.gpgsign", "false")
    _write(proj / "a.txt", "one\n")
    _write(proj / "b.txt", "bee\n")
    _g(proj, "add", ".")
    _g(proj, "commit", "-q", "-m", "start")
    wt = tmp_path / "wt"
    _g(proj, "worktree", "add", "-q", "-b", "feat", str(wt))
    _write(wt / "a.txt", "one\ntwo\n")
    _g(wt, "commit", "-q", "-am", "the session's work")
    return proj, wt


def test_a_branch_main_has_not_moved_past_fast_forwards(repo):
    proj, wt = repo
    assert mh.offer(str(wt), "main")["ok"] is True
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "merged" and r["how"] == "fast_forward"
    assert r["says"] == "Merged into main on this computer"
    assert _g(proj, "rev-parse", "HEAD") == _g(wt, "rev-parse", "HEAD") == r["head"]
    # Now it is in main: nothing more to merge.
    assert mh.offer(str(wt), "main") == {
        "ok": False,
        "base": "main",
        "checkout": "",
        "why": "Already in main",
    }
    assert mh.merge(str(wt), "feat", "main")["result"] == "up_to_date"


def test_main_moved_on_makes_a_merge_commit_with_both(repo):
    proj, wt = repo
    _write(proj / "b.txt", "bee\nsting\n")
    _g(proj, "commit", "-q", "-am", "main moved on")
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "merged" and r["how"] == "merge_commit"
    assert _g(proj, "log", "-1", "--format=%s") == "Merge feat into main"
    assert _g(proj, "rev-list", "--count", "--merges", "HEAD") == "1"
    assert (proj / "a.txt").read_text() == "one\ntwo\n"
    assert (proj / "b.txt").read_text() == "bee\nsting\n"


def test_uncommitted_changes_in_a_file_the_branch_changed_refuse_before_touching(
    repo,
):
    proj, wt = repo
    before = _g(proj, "rev-parse", "HEAD")
    _write(proj / "a.txt", "one\nmine, not saved\n")
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "refused" and r["files"] == ["a.txt"]
    assert r["says"] == "Uncommitted changes in main touch the same files: a.txt"
    assert _g(proj, "rev-parse", "HEAD") == before
    assert (proj / "a.txt").read_text() == "one\nmine, not saved\n"


def test_uncommitted_changes_elsewhere_stay_through_the_merge(repo):
    proj, wt = repo
    _write(proj / "b.txt", "bee\nnot saved\n")
    _write(proj / "notes.txt", "new and untracked\n")
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "merged" and r["how"] == "fast_forward"
    assert (proj / "b.txt").read_text() == "bee\nnot saved\n"
    assert (proj / "notes.txt").read_text() == "new and untracked\n"
    assert (proj / "a.txt").read_text() == "one\ntwo\n"


def test_a_conflict_is_aborted_and_named_and_main_is_as_it_was(repo):
    proj, wt = repo
    _write(proj / "a.txt", "one\nthree\n")
    _g(proj, "commit", "-q", "-am", "main changed the same line")
    before = _g(proj, "rev-parse", "HEAD")
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "conflict" and r["files"] == ["a.txt"]
    assert r["says"] == "It conflicts with main in a.txt: nothing was changed"
    assert _g(proj, "rev-parse", "HEAD") == before
    assert _g(proj, "status", "--porcelain") == ""
    git_dir = _g(proj, "rev-parse", "--git-dir")
    assert not os.path.exists(os.path.join(str(proj), git_dir, "MERGE_HEAD"))


def test_the_sessions_own_uncommitted_changes_refuse_it(repo):
    proj, wt = repo
    before = _g(proj, "rev-parse", "HEAD")
    _write(wt / "b.txt", "bee\nhalf done\n")
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "refused"
    assert (
        r["says"]
        == "feat has uncommitted changes: commit them first, or they stay behind"
    )
    assert _g(proj, "rev-parse", "HEAD") == before


def test_main_checked_out_nowhere_or_a_merge_under_way_refuses(repo):
    proj, wt = repo
    _g(proj, "checkout", "-q", "-b", "other")
    o = mh.offer(str(wt), "main")
    assert o["ok"] is False
    assert o["why"] == "main is not checked out anywhere on this computer"
    assert mh.merge(str(wt), "feat", "main")["result"] == "refused"
    _g(proj, "checkout", "-q", "main")
    git_dir = _g(proj, "rev-parse", "--git-dir")
    _write(
        os.path.join(str(proj), git_dir, "MERGE_HEAD"),
        _g(proj, "rev-parse", "HEAD") + "\n",
    )
    r = mh.merge(str(wt), "feat", "main")
    assert r["result"] == "refused"
    assert r["says"] == "a merge is under way in main: finish it first"


def test_a_session_on_main_itself_has_nothing_to_merge_here(repo):
    proj, _wt = repo
    _write(proj / "b.txt", "bee\nwork on main\n")
    _g(proj, "commit", "-q", "-am", "work on main")
    o = mh.offer(str(proj), "main")
    assert o["ok"] is False


# ---- wired in: the route, the Yes, the run (N1) ---------------------------


@pytest.fixture
def session(repo, monkeypatch):
    """``repo``'s worktree as the open session "mh-session" (branch feat,
    base main) of a running server."""
    from datetime import datetime, timezone

    from backend.session.instance import FromInstanceData
    from backend.session.storage import GitWorktreeData, InstanceData, Status
    from backend.web import server

    proj, wt = repo
    t = datetime.now(timezone.utc)
    data = InstanceData(
        title="mh-session",
        path=str(proj),
        branch="feat",
        status=Status.Running,
        created_at=t,
        updated_at=t,
        program="bash",
        worktree=GitWorktreeData(
            repo_path=str(proj),
            worktree_path=str(wt),
            session_name="mh-session",
            branch_name="feat",
        ),
    )
    inst = FromInstanceData(data, attach=False)
    monkeypatch.setattr(server.ENGINE, "instances", {"mh-session": inst})
    monkeypatch.setattr(server, "_session_base_branch", lambda i: "main")
    seen = []
    from backend.web.core import work_open_driver

    monkeypatch.setattr(work_open_driver, "merged_here", lambda t: seen.append(t))
    from backend.web.core import carry

    carry._REMOTE_CACHE.clear()
    return proj, wt, seen


def test_an_open_session_merges_into_its_base_and_counts_as_merged(session):
    proj, wt, seen = session
    r = mh.merge_session("mh-session")
    assert r["result"] == "merged" and r["base"] == "main" and r["branch"] == "feat"
    assert r["says"] == "Merged into main on this computer"
    assert _g(proj, "rev-parse", "HEAD") == _g(wt, "rev-parse", "HEAD")
    # The work driver looks at once: it counts as merged for Done.
    assert seen == ["mh-session"]


def test_a_project_with_a_remote_is_never_merged_here(session, tmp_path):
    proj, wt, seen = session
    bare = tmp_path / "shared.git"
    _g(tmp_path, "init", "-q", "--bare", str(bare))
    _g(proj, "remote", "add", "origin", str(bare))
    main_before = _g(proj, "rev-parse", "HEAD")
    r = mh.merge_session("mh-session")
    assert r["result"] == "refused"
    assert r["says"] == "feat has a remote: ship it with a pull request"
    assert _g(proj, "rev-parse", "HEAD") == main_before and seen == []


def test_a_gone_session_is_refused_in_words(monkeypatch):
    from backend.web import server

    monkeypatch.setattr(server.ENGINE, "instances", {})
    r = mh.merge_session("nobody")
    assert r["result"] == "refused" and r["says"] == "its folder is gone"


def test_the_route_says_what_happened_and_refuses_with_409(session):
    from fastapi.testclient import TestClient

    from backend.web import server

    proj, wt, _seen = session
    client = TestClient(server.app)
    _write(proj / "a.txt", "mine\n")  # uncommitted in main, the same file
    got = client.post("/api/instances/mh-session/merge-here")
    assert got.status_code == 409
    body = got.json()
    assert body["code"] == "refused" and body["files"] == ["a.txt"]
    assert body["error"].startswith("Uncommitted changes in main touch the same files")
    _g(proj, "checkout", "--", "a.txt")
    got = client.post("/api/instances/mh-session/merge-here")
    assert got.status_code == 200
    assert got.json()["ok"] is True and got.json()["how"] == "fast_forward"


def test_a_yes_asks_the_commit_lane_to_merge_here(monkeypatch):
    """core.carry.ship: ``here`` rides the commit lane as ``merge_here``."""
    import asyncio

    from starlette.responses import JSONResponse

    from backend.web import server
    from backend.web.core import carry

    sent = []

    async def _ship_now(title, payload=None):
        sent.append(payload)
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_ship_now", _ship_now)
    assert asyncio.run(carry.ship("t", "commit", here=True)) == (True, "")
    assert asyncio.run(carry.ship("t", "commit")) == (True, "")
    assert sent == [{"lane": "commit", "merge_here": True}, {"lane": "commit"}]


def test_the_run_merges_once_committed_and_the_yes_says_so(monkeypatch):
    from backend.web.addons.todo import review
    from backend.web.core import autopilot, autopilot_driver

    updates = []
    monkeypatch.setattr(
        mh, "merge_session", lambda t: {"result": "merged", "says": "Merged"}
    )
    monkeypatch.setattr(autopilot, "update", lambda t, **f: updates.append(f))
    assert autopilot_driver._merge_here_now("t")["result"] == "merged"
    assert updates == [{"step": "merge_here", "merge_here": False}]
    card = {"base": "main", "branch": "feat", "verdict": {"shipping": "commit"}}
    line = review.outcome_line(card, {"state": "done", "step": "merge_here"})
    assert line == ("Merged into main on this computer", True)
    # Refused: nothing noted (the run stops with the words instead).
    updates.clear()
    monkeypatch.setattr(
        mh, "merge_session", lambda t: {"result": "refused", "says": "no"}
    )
    assert autopilot_driver._merge_here_now("t")["result"] == "refused"
    assert updates == []


def test_the_yes_says_it_merges_here(monkeypatch):
    from backend.web.addons.todo import review
    from backend.web.core import decisions

    card = {"base": "main", "branch": "feat"}
    assert review._on_its_way("commit", card, True, here=True) == (
        "Marked reviewed. Already committed; merging feat into main here"
    )
    assert review._on_its_way("commit", card, False, here=True) == (
        "Marked reviewed. Committing feat, then merging it into main here"
    )
    assert decisions._here_effect("main", "feat", True) == (
        "Already committed; merges feat into main on this computer"
    )
    assert decisions._here_effect("", "", False) == (
        "Commits it, then merges the work into main on this computer"
    )
