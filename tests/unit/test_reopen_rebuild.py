"""Reopen makes a closed session's missing folder again from its branch.

Recently closed offered Reopen on every row whose branch was still there,
but a row whose folder was gone and had never been put away answered 410
("workspace directory no longer exists"): most of the owner's 342 rows
offered a button that failed. The owner's ruling (2027-01-02): Reopen makes
a new worktree at the session's old path (or a free sibling name when
something stands there) on its local branch; with only a remote's copy (any
remote, as last fetched, no network) the local branch is made from it
first. The agent picks up its conversation where the provider can find it,
else starts fresh, and the answer says which. No branch anywhere, or the
repository gone: a plain sentence.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from tests.unit.test_finished_tidy import closed, env, git  # noqa: F401


@pytest.fixture
def reopen(monkeypatch):
    """The real Reopen route, with the session build and the agent launch
    stubbed: → ``(run, seen)``; ``seen`` has the folder the session was
    built on and whether it was there then."""
    from backend.session import instance as inst_mod
    from backend.web import server

    class _Inst:
        def __init__(self, title):
            self.Title, self.Parent = title, ""

    seen: dict = {}

    def fake_from(data, attach=False):
        seen["path"] = data.worktree.worktree_path if data.worktree else data.path
        seen["exists_at_build"] = os.path.isdir(seen["path"])
        return _Inst(data.title)

    monkeypatch.setattr(inst_mod, "FromInstanceData", fake_from)
    monkeypatch.setattr(server, "_ensure_agent_session", lambda i, t: (t, None))
    monkeypatch.setattr(server.ENGINE, "save", lambda: None)
    monkeypatch.setattr(server, "_instance_json", lambda i: {"title": i.Title})
    monkeypatch.setattr(ft, "_free_bytes", lambda p: 10**12)
    from backend.web.core import worktree_setup

    monkeypatch.setattr(worktree_setup, "start_setup", lambda *a, **k: None)

    def run(entry_id):
        try:
            resp = asyncio.run(server._reopen_closed_entry(entry_id))
            return resp.status_code, json.loads(resp.body)
        finally:
            for t in list(server.ENGINE.instances):
                if t.startswith("rb-"):
                    server.ENGINE.instances.pop(t, None)

    return run, seen


def _program(entry, program):
    def _set(items):
        for e in items:
            if e.get("id") == entry["id"]:
                e["data"]["program"] = program
        return items

    rc.update(_set)


def _deleted_by_hand(env, name, program="claude"):
    """A closed session whose folder the person deleted by hand: git still
    lists it (missing), its branch is there."""
    entry, path = closed(env, name)
    _program(entry, program)
    shutil.rmtree(path)
    return entry, path


def _carries(monkeypatch):
    """Record the provider's conversation carry instead of copying transcript
    folders (never under the person's real home)."""
    from backend import providers

    calls = []
    prov = providers.resolve("claude")
    monkeypatch.setattr(
        type(prov), "carry_workdir", lambda self, old, new: calls.append((old, new))
    )
    return calls


def test_a_folder_deleted_by_hand_is_made_again_on_its_branch(env, reopen):
    run, seen = reopen
    entry, path = _deleted_by_hand(env, "rb-local")
    status, body = run(entry["id"])
    assert status == 200, body
    assert seen["exists_at_build"] and os.path.realpath(
        seen["path"]
    ) == os.path.realpath(path)
    assert git(path, "rev-parse", "--abbrev-ref", "HEAD") == "u/rb-local"
    assert os.path.isfile(os.path.join(path, "rb-local.txt"))  # its commit
    rb = body["rebuilt"]
    assert rb["path"] == path and rb["from"] == "" and rb["conversation"] == "resumed"
    assert rb["words"] == (
        "Its folder was gone, so it was made again from its branch; the agent "
        "picks up its conversation."
    )
    # git's note of the missing folder went; only the new one is listed.
    listed = git(env["repo"], "worktree", "list", "--porcelain")
    assert listed.count("worktree %s\n" % os.path.realpath(path)) == 1
    assert "prunable" not in listed


def test_something_at_the_old_path_makes_it_at_a_free_sibling_name(
    env, reopen, monkeypatch
):
    run, seen = reopen
    calls = _carries(monkeypatch)
    entry, path = _deleted_by_hand(env, "rb-taken")
    os.makedirs(path)
    with open(os.path.join(path, "someone-elses.txt"), "w") as f:
        f.write("not ours\n")
    status, body = run(entry["id"])
    assert status == 200, body
    sib = path + "-2"
    assert os.path.realpath(seen["path"]) == os.path.realpath(sib)
    assert git(sib, "rev-parse", "--abbrev-ref", "HEAD") == "u/rb-taken"
    assert os.listdir(path) == ["someone-elses.txt"]  # untouched
    assert "prunable" not in git(env["repo"], "worktree", "list", "--porcelain")
    rb = body["rebuilt"]
    assert rb["path"] == sib and rb["conversation"] == "resumed"
    assert calls == [(path, sib)]  # the conversation carried to the new folder
    assert "at %s (something else was at %s)" % (sib, path) in rb["words"]


def test_a_provider_that_cannot_carry_starts_fresh_at_a_new_name(
    env, reopen, monkeypatch
):
    run, seen = reopen
    entry, path = _deleted_by_hand(env, "rb-fresh", program="aider")
    from backend import providers

    prov = providers.resolve("aider")
    monkeypatch.setattr(type(prov), "carries_conversation", lambda self: False)
    os.makedirs(path)
    status, body = run(entry["id"])
    assert status == 200, body
    assert body["rebuilt"]["conversation"] == "fresh"
    assert body["rebuilt"]["words"].endswith(
        "the agent starts fresh (its conversation can't follow it there)."
    )


@pytest.mark.parametrize("remote", ["origin", "fork"])
def test_only_a_remote_copy_makes_the_local_branch_first(env, reopen, remote):
    run, seen = reopen
    entry, path = closed(env, "rb-remote-" + remote)
    branch = entry["branch"]
    sha = git(path, "rev-parse", "HEAD")
    git(env["repo"], "remote", "add", remote, str(env["tmp"] / "no-such-remote"))
    git(env["repo"], "update-ref", "refs/remotes/%s/%s" % (remote, branch), sha)
    shutil.rmtree(path)
    git(env["repo"], "worktree", "prune")
    git(env["repo"], "branch", "-D", branch)
    status, body = run(entry["id"])
    assert status == 200, body
    assert git(env["repo"], "rev-parse", "refs/heads/" + branch) == sha
    assert git(path, "rev-parse", "--abbrev-ref", "HEAD") == branch
    assert body["rebuilt"]["from"] == "%s/%s" % (remote, branch)
    assert (
        "from its branch's copy on %s/%s (as last fetched)"
        % (
            remote,
            branch,
        )
        in body["rebuilt"]["words"]
    )
    upstream = git(env["repo"], "config", "branch.%s.remote" % branch, check=False)
    assert upstream == remote


def test_origin_is_taken_before_another_remote(env, reopen):
    run, _seen = reopen
    entry, path = closed(env, "rb-both")
    branch = entry["branch"]
    sha = git(path, "rev-parse", "HEAD")
    older = git(env["repo"], "rev-parse", "main")
    git(env["repo"], "update-ref", "refs/remotes/aaa/%s" % branch, older)
    git(env["repo"], "update-ref", "refs/remotes/origin/%s" % branch, sha)
    shutil.rmtree(path)
    git(env["repo"], "worktree", "prune")
    git(env["repo"], "branch", "-D", branch)
    status, body = run(entry["id"])
    assert status == 200, body
    assert body["rebuilt"]["from"] == "origin/" + branch
    assert git(env["repo"], "rev-parse", "refs/heads/" + branch) == sha


def test_no_branch_anywhere_says_so_plainly(env, reopen):
    run, seen = reopen
    entry, path = closed(env, "rb-none")
    shutil.rmtree(path)
    git(env["repo"], "worktree", "prune")
    git(env["repo"], "branch", "-D", entry["branch"])
    status, body = run(entry["id"])
    assert status == 410
    assert body["error"] == (
        "rb-none's folder and its branch u/rb-none are gone, so there is nothing "
        "to reopen."
    )
    assert "path" not in seen and not os.path.exists(path)


def test_the_repository_gone_says_so_plainly(env, reopen):
    run, seen = reopen
    entry, path = closed(env, "rb-norepo")
    shutil.rmtree(path)
    shutil.rmtree(env["repo"])
    status, body = run(entry["id"])
    assert status == 410
    assert body["error"] == (
        "rb-norepo's folder is gone, and so is its project %s, so there is "
        "nothing to make it again from." % env["repo"]
    )
    assert "no longer exists" not in body["error"]


def test_a_repository_that_cannot_be_read_says_so_plainly(env, reopen):
    run, seen = reopen
    entry, path = closed(env, "rb-badrepo")
    shutil.rmtree(path)
    shutil.rmtree(os.path.join(env["repo"], ".git"))
    status, body = run(entry["id"])
    assert status == 410
    assert "can't be read as a git repository" in body["error"]


def test_its_branch_open_in_another_folder_is_named(env, reopen):
    run, seen = reopen
    entry, path = _deleted_by_hand(env, "rb-open")
    git(env["repo"], "worktree", "prune")
    other = os.path.join(env["root"], "elsewhere")
    git(env["repo"], "worktree", "add", "-q", other, entry["branch"])
    status, body = run(entry["id"])
    assert status == 409
    assert body["error"].startswith(
        "rb-open can't be reopened on its branch u/rb-open: that branch is open in "
        "another folder now"
    )


def test_an_in_place_session_is_never_made_again(env, reopen):
    run, seen = reopen
    entry, path = _deleted_by_hand(env, "rb-inplace")

    def _in_place(items):
        for e in items:
            if e.get("id") == entry["id"]:
                e["in_place"] = True
        return items

    rc.update(_in_place)
    status, body = run(entry["id"])
    assert status == 410
    assert "it was your own folder, so MindFlock doesn't make it again" in body["error"]
    assert not os.path.exists(path)


def test_a_general_session_gets_its_folder_back(env, reopen, monkeypatch, tmp_path):
    from backend.session import general

    root = tmp_path / "General"
    root.mkdir()
    monkeypatch.setattr(general, "GeneralRoot", lambda: str(root))
    folder = str(root / "rb-general")
    entry = {
        "id": "rb-general-1",
        "title": "rb-general",
        "branch": "",
        "folder": folder,
        "in_place": True,
        "closed_at": "2027-01-01T10:00:00+00:00",
        "data": {
            "title": "rb-general",
            "general": True,
            "in_place": True,
            "path": folder,
            "program": "claude",
        },
    }
    rc.update(lambda items: items + [entry])
    status, body = reopen[0](entry["id"])
    assert status == 200, body
    assert os.path.isdir(folder) and body["rebuilt"]["path"] == folder
    assert body["rebuilt"]["words"] == (
        "Its folder was gone, so it was made again as an empty folder; the agent "
        "picks up its conversation."
    )


def test_the_two_lists_keep_offering_reopen_for_such_a_row(env):
    from backend.web import server

    entry, path = _deleted_by_hand(env, "rb-listed")
    rc._branch_seen.clear()
    row = {e["id"]: e for e in json.loads(server.recently_closed().body)}[entry["id"]]
    assert row["reopenable"] is True and row["exists"] is False


def test_a_locked_note_is_never_forgotten(env, reopen):
    """A held folder's note is locked: the folder standing at the path is
    left, the note too, and the answer names the branch still in use."""
    run, seen = reopen
    entry, path = _deleted_by_hand(env, "rb-locked")
    git(env["repo"], "worktree", "lock", path)
    os.makedirs(path)
    status, body = run(entry["id"])
    assert status == 409
    assert "that branch is open in another folder now" in body["error"]
    assert "locked" in git(env["repo"], "worktree", "list", "--porcelain")
    assert os.listdir(path) == [] and not os.path.exists(path + "-2")
