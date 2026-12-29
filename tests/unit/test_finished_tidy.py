"""Finished work leaves no folder behind, and nothing is ever lost
(backend/web/core/finished_tidy.py), against throwaway repositories and a
scratch MindFlock home only.

Each guard has a test that tidies the folder when the guard is taken away
(``_without``) and keeps it with the guard in place, so a guard that stops
working fails here, not on someone's disk."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import time

import pytest

from backend.session.git import created
from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import worktree_gc as gc


def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def commit(cwd, name, text="x\n"):
    p = os.path.join(str(cwd), name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)
    return git(cwd, "rev-parse", "HEAD")


def write(path, text="x\n"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("[maintenance]\n\tautoDetach = false\n[gc]\n\tautoDetach = false\n")
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.com")
    gc._caches.clear()
    monkeypatch.setattr(ft, "_restored", {})
    store = home / "recently_closed.json"
    monkeypatch.setattr(rc, "_path_fn", lambda: (lambda: str(store)))
    import sys

    srv = sys.modules.get("backend.web.server")
    if srv is not None:
        monkeypatch.setattr(srv, "_recently_closed_path", lambda: str(store))
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "README", "hello\n")
    root = home / "worktrees"
    root.mkdir()
    return {"tmp": tmp_path, "home": home, "repo": str(repo), "root": str(root)}


AGO = 3600.0  # closed an hour ago: past an agent's wait


def closed(env, name, *, spawned=True, ago=AGO, in_place=False, branch=None):
    """A worker's worktree with one commit of its own, closed ``ago`` s ago,
    and its Recently closed entry → (entry, path)."""
    path = os.path.join(env["root"], "u", name)
    branch = branch or ("u/" + name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path, "main")
    created.record_created(path, env["repo"], branch, title=name)
    commit(path, name + ".txt", "work of %s\n" % name)
    at = dt.datetime.fromtimestamp(time.time() - ago).astimezone().isoformat()
    entry = {
        "id": "%s-1" % name,
        "title": name,
        "branch": branch,
        "folder": path,
        "in_place": in_place,
        "closed_at": at,
        "data": {
            "title": name,
            "spawned": spawned,
            "worktree": {
                "repo_path": env["repo"],
                "worktree_path": path,
                "branch_name": branch,
            },
        },
    }
    rc.update(lambda items: items + [entry])
    return entry, path


def ignore(env, pattern):
    with open(os.path.join(env["repo"], ".git", "info", "exclude"), "a") as f:
        f.write(pattern + "\n")


def stored(entry_id):
    return next(e for e in rc._load_recently_closed() if e["id"] == entry_id)


def usage(env, **kw):
    u = gc.Usage(repos=[env["repo"]], **kw)
    u.procs = lambda p: ""
    return u


# ------------------------------------------------------------------ the round trip


def test_a_finished_folder_goes_and_comes_back_at_the_same_path(env):
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    r = ft.tidy(entry, usage(env))
    assert r["ok"], r
    assert not os.path.exists(path)
    # The branch, the entry and the commit all stay.
    assert git(env["repo"], "rev-parse", "refs/heads/u/w1") == head
    e = stored("w1-1")
    assert e[ft.MARK]["state"] == "gone" and e[ft.MARK]["head"] == head
    assert ft.restorable(e)
    assert path not in git(env["repo"], "worktree", "list")

    assert ft.bring_back(e, prepare=False) is True
    assert os.path.isdir(path)
    assert git(path, "rev-parse", "HEAD") == head
    assert git(path, "symbolic-ref", "--short", "HEAD") == "u/w1"
    assert open(os.path.join(path, "w1.txt")).read() == "work of w1\n"
    # Same path: an agent CLI files its conversation under the working
    # directory, so the same string is what finds it again.
    assert gc.norm(git(path, "rev-parse", "--show-toplevel")) == gc.norm(path)
    assert ft.MARK not in stored("w1-1")
    # The pin went with the way back.
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_an_untidied_entry_is_left_to_the_reopen_as_before(env):
    entry, path = closed(env, "w1")
    assert ft.bring_back(entry, prepare=False) is False  # folder there
    os.rename(path, path + ".moved")
    assert ft.bring_back(entry, prepare=False) is False  # never tidied: 410 as before


def test_the_branch_deleted_meanwhile_comes_back_from_the_pin(env):
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env))["ok"]
    git(env["repo"], "branch", "-D", "u/w1")
    git(env["repo"], "gc", "--prune=now", "-q")  # unpinned objects would go
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert git(path, "rev-parse", "HEAD") == head
    assert git(path, "symbolic-ref", "--short", "HEAD") == "u/w1"


def test_a_branch_that_moved_on_comes_back_at_its_new_tip(env):
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    other = os.path.join(str(env["tmp"]), "other")
    git(env["repo"], "worktree", "add", "-q", other, "u/w1")
    newer = commit(other, "later.txt")
    git(env["repo"], "worktree", "remove", other)
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert git(path, "rev-parse", "HEAD") == newer


def test_a_path_taken_by_something_else_is_refused_and_left_alone(env):
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    write(os.path.join(path, "mine.txt"), "someone's\n")
    with pytest.raises(ft.BringBackError) as ei:
        ft.bring_back(stored("w1-1"), prepare=False)
    assert ei.value.status == 409 and "something else is there" in str(ei.value)
    assert os.listdir(path) == ["mine.txt"]
    assert stored("w1-1")[ft.MARK]  # still restorable once the path is free


def test_a_full_disk_is_refused_before_anything_is_made(env, monkeypatch):
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    monkeypatch.setattr(ft, "_free_bytes", lambda p: 1024)
    with pytest.raises(ft.BringBackError) as ei:
        ft.bring_back(stored("w1-1"), prepare=False)
    assert ei.value.status == 507 and not os.path.exists(path)
    monkeypatch.setattr(ft, "_free_bytes", lambda p: 10**12)
    assert ft.bring_back(stored("w1-1"), prepare=False)


def test_a_disk_that_fills_while_putting_files_back_takes_the_half_made_folder_out(
    env, monkeypatch
):
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    assert ft.tidy(entry, usage(env))["ok"]

    def full(kept, p, **_kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(ft, "_put_back_files", full)
    with pytest.raises(ft.BringBackError):
        ft.bring_back(stored("w1-1"), prepare=False)
    assert not os.path.exists(path)
    assert path not in git(env["repo"], "worktree", "list")
    e = stored("w1-1")
    assert os.path.isfile(os.path.join(e[ft.MARK]["kept"], "ignored", ".env"))
    monkeypatch.undo()


def test_a_crash_after_the_mark_leaves_the_folder_and_a_later_pass_finishes(
    env, monkeypatch
):
    entry, path = closed(env, "w1")

    def crash(p):
        raise KeyboardInterrupt  # the process dies here

    monkeypatch.setattr(ft, "_before_remove", crash)
    with pytest.raises(KeyboardInterrupt):
        ft._tidy_locked(entry, usage(env), None)
    assert os.path.isdir(path)  # nothing removed
    e = stored("w1-1")
    assert e[ft.MARK]["state"] == "going"
    assert ft.bring_back(e, prepare=False) is False  # folder there: reopen as is
    monkeypatch.setattr(ft, "_before_remove", None)
    monkeypatch.setattr(ft, "_restored", {})  # that reopen's session closed again
    e.pop(ft.MARK)
    assert ft.tidy(e, usage(env))["ok"]


def test_a_crash_after_the_removal_still_comes_back(env, monkeypatch):
    entry, path = closed(env, "w1")
    real = gc._remove_worktree

    def remove_then_die(repo, p, force=False):
        real(repo, p, force)
        raise KeyboardInterrupt

    monkeypatch.setattr(gc, "_remove_worktree", remove_then_die)
    with pytest.raises(KeyboardInterrupt):
        ft._tidy_locked(entry, usage(env), None)
    assert not os.path.exists(path)
    assert stored("w1-1")[ft.MARK]["state"] == "going"
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert os.path.isfile(os.path.join(path, "w1.txt"))


def test_two_sessions_sharing_a_folder_both_come_back(env):
    entry, path = closed(env, "w1")
    twin = dict(entry, id="twin-1", title="twin")
    rc.update(lambda items: items + [twin])
    assert ft.tidy(entry, usage(env))["ok"]
    assert stored("twin-1")[ft.MARK]["head"]
    assert ft.bring_back(stored("twin-1"), prepare=False)
    assert ft.MARK not in stored("w1-1")
    assert ft.bring_back(stored("w1-1"), prepare=False) is False  # already back


def test_a_folder_shared_with_a_live_session_stays(env):
    entry, path = closed(env, "w1")
    u = usage(env)
    u.use(path, "session 'copy' (running)")
    r = ft.tidy(entry, u)
    assert not r["ok"] and "copy" in r["why"] and os.path.isdir(path)


# ------------------------------------------------------------------ kept aside


def test_small_ignored_files_are_kept_aside_and_put_back(env):
    entry, path = closed(env, "w1")
    write(os.path.join(env["repo"], ".gitignore"), ".env\nnotes/\n.venv/\n")
    git(env["repo"], "add", ".gitignore")
    git(env["repo"], "commit", "-q", "-m", "ignore")
    git(path, "merge", "-q", "main", "-m", "m")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    write(os.path.join(path, "notes", "plan.md"), "my plan\n")
    write(os.path.join(path, ".venv", "lib", "big.py"), "x" * 1000)
    assert ft.tidy(entry, usage(env))["ok"]
    kept = stored("w1-1")[ft.MARK]["kept"]
    assert sorted(os.listdir(os.path.join(kept, "ignored"))) == [".env", "notes"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert open(os.path.join(path, ".env")).read() == "TOKEN=1\n"
    assert open(os.path.join(path, "notes", "plan.md")).read() == "my plan\n"
    assert not os.path.exists(os.path.join(path, ".venv"))  # rebuilt, not kept
    assert not os.path.exists(kept)


def test_local_settings_mindflock_wrote_are_no_work(env):
    entry, path = closed(env, "w1")
    write(
        os.path.join(path, ".claude", "settings.local.json"),
        json.dumps({"hooks": {"Stop": []}, "statusLine": {"type": "command"}}),
    )
    git(path, "config", "--worktree", "status.showUntrackedFiles", "no", check=False)
    excl = os.path.join(env["repo"], ".git", "info", "exclude")
    with open(excl, "a") as f:
        f.write(".claude/settings.local.json\n")
    assert gc.at_risk_ignored(path, env["repo"])["count"] == 0
    # A permission someone added makes it theirs: kept aside, put back.
    write(
        os.path.join(path, ".claude", "settings.local.json"),
        json.dumps({"hooks": {}, "permissions": {"allow": ["Bash(ls)"]}}),
    )
    assert gc.at_risk_ignored(path, env["repo"])["count"] == 1
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert (
        "Bash(ls)" in open(os.path.join(path, ".claude", "settings.local.json")).read()
    )


# ------------------------------------------------------------------ guards


def _keeps(env, entry, path, why, u=None):
    r = ft.tidy(entry, u or usage(env))
    assert not r["ok"], r
    assert why in r["why"], r
    assert os.path.isdir(path)
    assert ft.MARK not in stored(entry["id"])
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def _without(monkeypatch, name, value):
    """Take one guard away: the same folder is then tidied (proves the guard,
    not something else, kept it)."""
    monkeypatch.setattr(ft.gc if hasattr(ft.gc, name) else ft, name, value)


def test_uncommitted_changes_keep_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    write(os.path.join(path, "w1.txt"), "changed\n")
    _keeps(env, entry, path, ft.K_UNCOMMITTED)
    monkeypatch.setattr(gc, "status_counts", lambda p: {"tracked": 0, "untracked": 0})
    # git itself still refuses a tree with changes (no --force): kept anyway.
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and os.path.isfile(os.path.join(path, "w1.txt"))
    assert open(os.path.join(path, "w1.txt")).read() == "changed\n"


def test_untracked_files_keep_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    write(os.path.join(path, "new.txt"), "new\n")
    _keeps(env, entry, path, ft.K_UNTRACKED)


def test_a_detached_head_with_commits_of_its_own_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    commit(path, "lone.txt")
    _keeps(env, entry, path, ft.K_DETACHED)
    monkeypatch.setattr(ft, "_held_elsewhere", lambda r, s: True)
    assert ft.tidy(entry, usage(env))["ok"]


def test_a_detached_head_a_branch_has_may_go_and_comes_back_detached(env):
    entry, path = closed(env, "w1")
    head = git(path, "rev-parse", "HEAD")
    git(path, "checkout", "-q", "--detach")
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert git(path, "rev-parse", "HEAD") == head
    assert git(path, "symbolic-ref", "-q", "HEAD", check=False) == ""


def test_a_stash_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    write(os.path.join(path, "w1.txt"), "stashed\n")
    git(path, "stash", "-q")
    _keeps(env, entry, path, ft.K_STASH)
    monkeypatch.setattr(gc, "stash_made_on", lambda r, b, h: 0)
    assert ft.tidy(entry, usage(env))["ok"]


def test_a_live_process_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    u = usage(env)
    u.procs = lambda p: "process 4242 (node) works in it" if p == gc.norm(path) else ""
    _keeps(env, entry, path, "process 4242", u)
    assert ft.tidy(entry, usage(env))["ok"]


def test_a_process_that_starts_right_before_the_removal_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    u = usage(env)
    started = []
    monkeypatch.setattr(ft, "_before_remove", lambda p: started.append(p))
    u.procs = lambda p: "process 7 (vim)" if started else ""
    r = ft.tidy(entry, u)
    assert not r["ok"] and os.path.isdir(path)
    assert ft.MARK not in stored("w1-1")
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_an_in_place_session_is_never_touched(env, monkeypatch):
    entry, path = closed(env, "w1", in_place=True)
    _keeps(env, entry, path, ft.K_IN_PLACE)

    def flip(items):
        for e in items:
            e["in_place"] = False
        return items

    rc.update(flip)
    assert ft.tidy(entry, usage(env))["ok"]


def test_a_folder_mindflock_didnt_make_is_never_touched(env, monkeypatch):
    path = os.path.join(str(env["tmp"]), "elsewhere")
    git(env["repo"], "worktree", "add", "-q", "-b", "mine", path, "main")
    entry = {
        "id": "x-1",
        "title": "x",
        "folder": path,
        "closed_at": "2026-01-01T00:00:00+00:00",
        "data": {"spawned": True, "worktree": {"worktree_path": path}},
    }
    rc.update(lambda items: items + [entry])
    _keeps(env, entry, path, ft.K_NOT_OURS)
    monkeypatch.setattr(gc, "strictly_under", lambda p, r: True)
    assert ft.tidy(entry, usage(env))["ok"]


def test_a_full_clone_is_never_touched(env):
    path = os.path.join(env["root"], "u", "clone")
    git(env["tmp"], "clone", "-q", env["repo"], path)
    entry, _ = closed(env, "w1")
    entry = dict(entry, id="c-1", folder=path)
    entry["data"] = {"spawned": True, "worktree": {"worktree_path": path}}
    rc.update(lambda items: items + [entry])
    _keeps(env, entry, path, ft.K_NOT_WORKTREE)


def test_a_locked_worktree_is_never_touched(env, monkeypatch):
    entry, path = closed(env, "w1")
    git(env["repo"], "worktree", "lock", path)
    _keeps(env, entry, path, ft.K_LOCKED)


def test_another_checkout_inside_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    write(os.path.join(env["repo"], ".gitignore"), "inner/\n")
    git(env["repo"], "add", ".gitignore")
    git(env["repo"], "commit", "-q", "-m", "ignore")
    git(path, "merge", "-q", "main", "-m", "m")
    inner = os.path.join(path, "inner")
    os.makedirs(inner)
    git(inner, "init", "-q")
    _keeps(env, entry, path, ft.K_NESTED)
    monkeypatch.setattr(gc, "nested_checkout", lambda p: "")
    monkeypatch.setattr(
        gc, "at_risk_ignored", lambda *a, **k: {"files": [], "complete": True}
    )
    assert ft.tidy(entry, usage(env))["ok"]


def test_large_ignored_work_keeps_it_and_says_why(env, monkeypatch):
    entry, path = closed(env, "w1")
    write(os.path.join(env["repo"], ".gitignore"), "data/\n")
    git(env["repo"], "add", ".gitignore")
    git(env["repo"], "commit", "-q", "-m", "ignore")
    git(path, "merge", "-q", "main", "-m", "m")
    write(os.path.join(path, "data", "set.csv"), "x" * 4096)
    monkeypatch.setattr(ft, "KEEP_MAX_BYTES", 1024)
    _keeps(env, entry, path, "too large to keep aside")


def test_unreadable_ignored_files_keep_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    monkeypatch.setattr(
        gc, "at_risk_ignored", lambda *a, **k: {"files": [], "complete": False}
    )
    _keeps(env, entry, path, ft.K_IGNORED_UNREAD)


def test_the_branch_is_never_deleted(env):
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    assert git(env["repo"], "branch", "--list", "u/w1")


# ------------------------------------------------------------------ when


def test_an_agents_session_waits_minutes_and_a_persons_a_day(env):
    a, _ = closed(env, "agent", spawned=True, ago=60)
    b, _ = closed(env, "agentlater", spawned=True, ago=ft.WAIT_S + 5)
    c, _ = closed(env, "person", spawned=False, ago=3 * 3600)
    d, _ = closed(env, "personlater", spawned=False, ago=ft.PERSON_WAIT_S + 5)
    got = [e["title"] for e in ft.candidates([a, b, c, d])]
    assert got == ["personlater", "agentlater"]


def test_the_backlog_waits_for_the_person(env):
    old, _ = closed(env, "old", ago=5 * 3600)
    new, _ = closed(env, "new", ago=AGO)
    since = time.time() - 2 * 3600
    assert [e["title"] for e in ft.candidates([old, new], since=since)] == ["new"]
    both = ft.candidates([old, new], since=since, include_backlog=True)
    assert {e["title"] for e in both} == {"old", "new"}


def test_a_pass_tidies_what_is_due_and_says_why_the_rest_stays(env):
    a, pa = closed(env, "a")
    b, pb = closed(env, "b")
    write(os.path.join(pb, "draft.txt"), "wip\n")
    res = ft.pass_once([a, b], usage(env))
    assert res["tidied"] == [pa]
    assert res["bytes"] > 0  # what it gave back is measured
    assert res["kept"] == {pb: ft.K_UNTRACKED}
    assert not os.path.exists(pa) and os.path.isdir(pb)
    assert not os.path.exists(os.path.join(env["root"], "u", "a"))
    assert os.path.isdir(os.path.join(env["root"], "u"))  # b still in it


def test_an_emptied_owner_folder_goes_too(env):
    a, pa = closed(env, "a")
    assert ft.tidy(a, usage(env))["ok"]
    assert not os.path.exists(os.path.join(env["root"], "u"))
    assert os.path.isdir(env["root"])
    assert ft.bring_back(stored("a-1"), prepare=False)  # parents made again


def test_forgetting_a_tidied_entry_drops_its_pin_and_copies(env):
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    assert ft.tidy(entry, usage(env))["ok"]
    e = stored("w1-1")
    assert os.path.isdir(e[ft.MARK]["kept"])
    ft.forget(e, wiped=True)
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)
    assert not os.path.exists(e[ft.MARK]["kept"])
    assert git(env["repo"], "branch", "--list", "u/w1")  # the branch stays


def test_remove_from_the_list_takes_the_row_only(env):
    """ "Remove from the list" says nothing on disk goes: the pin and the only
    copy of the folder's own .env stay."""
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    assert ft.tidy(entry, usage(env))["ok"]
    e = stored("w1-1")
    ft.forget(e)
    assert git(env["repo"], "for-each-ref", ft.REF_PREFIX)
    found = [f for _d, _s, fs in os.walk(e[ft.MARK]["kept"]) for f in fs]
    assert ".env" in found


def test_deleting_one_of_two_entries_of_a_folder_leaves_the_other_its_work(env):
    from backend.web.core import recently_closed as rc

    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    rc.update(lambda items: items + [dict(entry, id="twin-1", title="twin")])
    assert ft.tidy(entry, usage(env))["ok"]
    ft.forget(stored("w1-1"), wiped=True)
    rc.remove("w1-1")
    assert ft.bring_back(stored("twin-1"), prepare=False)
    with open(os.path.join(path, ".env")) as f:
        assert f.read() == "TOKEN=1\n"
    ft.forget(stored("twin-1"), wiped=True)  # the last one: now they go


# ------------------------------------------------------------------ every door


def _server_reopen(monkeypatch):
    """The server's one reopen, with the engine side stubbed (no agent, no
    state file): what is tested is the folder coming back first."""
    import asyncio

    from backend.session import instance as inst_mod
    from backend.web import server

    class _Inst:
        def __init__(self, title):
            self.Title, self.Parent = title, ""

    seen = {}

    def fake_from(data, attach=False):
        seen["path"] = data.worktree.worktree_path if data.worktree else ""
        seen["exists_at_build"] = os.path.isdir(seen["path"])
        return _Inst(data.title)

    monkeypatch.setattr(inst_mod, "FromInstanceData", fake_from)
    monkeypatch.setattr(server, "_ensure_agent_session", lambda i, t: (t, None))
    monkeypatch.setattr(server.ENGINE, "save", lambda: None)
    monkeypatch.setattr(server, "_instance_json", lambda i: {"title": i.Title})
    monkeypatch.setattr(ft, "_free_bytes", lambda p: 10**12)
    monkeypatch.setattr(
        ft.bring_back, "__kwdefaults__", {"prepare": False}, raising=False
    )

    def run(entry_id):
        try:
            return asyncio.run(server._reopen_closed_entry(entry_id))
        finally:
            for t in list(server.ENGINE.instances):
                if t.startswith(("w1", "door")):
                    server.ENGINE.instances.pop(t, None)

    return run, seen, server


def test_the_reopen_every_door_uses_puts_the_folder_back_first(env, monkeypatch):
    run, seen, server = _server_reopen(monkeypatch)
    entry, path = closed(env, "door")
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env))["ok"]
    listed = {e["id"]: e for e in json.loads(server.recently_closed().body)}
    assert listed["door-1"]["exists"] is True and listed["door-1"]["tidied"] is True
    resp = run("door-1")
    assert resp.status_code == 200, resp.body
    assert seen["exists_at_build"] and gc.norm(seen["path"]) == gc.norm(path)
    assert git(path, "rev-parse", "HEAD") == head


def test_the_reopen_says_why_when_the_path_is_taken(env, monkeypatch):
    run, seen, server = _server_reopen(monkeypatch)
    entry, path = closed(env, "door")
    assert ft.tidy(entry, usage(env))["ok"]
    write(os.path.join(path, "x"), "x")
    resp = run("door-1")
    assert resp.status_code == 409
    assert "something else is there" in json.loads(resp.body)["error"]
    assert "path" not in seen


# ------------------------------------------------------------------ a reopen and the pass at once


class _Srv:
    """A server with one live session working in ``path``."""

    def __init__(self, title, path):
        class _I:
            def GetWorktreePath(self):
                return path

        class _E:
            instances = {title: _I()}

        self.ENGINE = _E()


def test_a_folder_a_reopen_just_brought_back_is_left_alone(env, monkeypatch):
    monkeypatch.setattr(ft, "_restored", {})
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    # The entry is still in the store while the agent boots: the pass must
    # not take the folder straight back out.
    r = ft.tidy(stored("w1-1"), usage(env))
    assert not r["ok"] and r["why"] == ft.K_JUST_BACK and os.path.isdir(path)
    monkeypatch.setattr(ft, "_restored", {})
    assert ft.tidy(stored("w1-1"), usage(env))["ok"]  # the hold, not else


def test_a_reopen_of_an_untidied_folder_holds_it_too(env, monkeypatch):
    monkeypatch.setattr(ft, "_restored", {})
    entry, path = closed(env, "w1")
    assert ft.bring_back(entry, prepare=False) is False
    assert ft.tidy(entry, usage(env))["why"] == ft.K_JUST_BACK


def test_a_session_live_in_the_folder_now_keeps_it(env, monkeypatch):
    monkeypatch.setattr(ft, "_restored", {})
    entry, path = closed(env, "w1")
    r = ft.tidy(entry, usage(env), _Srv("w1 (2)", path))
    assert not r["ok"] and "w1 (2)" in r["why"] and os.path.isdir(path)


def test_an_entry_reopened_since_the_pass_read_it_is_skipped(env, monkeypatch):
    monkeypatch.setattr(ft, "_restored", {})
    entry, path = closed(env, "w1")
    rc.remove("w1-1")
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_REOPENED and os.path.isdir(path)


def test_a_reopen_that_read_the_entry_before_the_tidy_still_brings_it_back(env):
    entry, path = closed(env, "w1")
    before = dict(entry)  # read by the reopen before the pass marked it
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(before, prepare=False) is True
    assert os.path.isdir(path)


# ------------------------------------------------------------------ strays


def old(*paths):
    """Make ``paths`` look untouched for two hours."""
    past = time.time() - 2 * ft.EMPTY_IDLE_S
    for p in paths:
        os.utime(p, (past, past))


def test_strays_go_and_everything_else_stays(env):
    root = env["root"]
    old_tmp = os.path.join(root, "w.clone-tmp")
    write(os.path.join(old_tmp, "f"), "x")
    fresh_tmp = os.path.join(root, "v.clone-tmp")
    write(os.path.join(fresh_tmp, "f"), "x")
    past = time.time() - 2 * ft.CLONE_TMP_IDLE_S
    for p in (old_tmp, os.path.join(old_tmp, "f")):
        os.utime(p, (past, past))
    busy_tmp = os.path.join(root, "b.clone-tmp")
    write(os.path.join(busy_tmp, "f"), "x")
    for p in (busy_tmp, os.path.join(busy_tmp, "f")):
        os.utime(p, (past, past))
    os.makedirs(os.path.join(root, "owner", "empty"))
    old(os.path.join(root, "owner", "empty"))
    entry, path = closed(env, "w1")  # a live worktree with files: stays
    gone = os.path.join(root, "u", "gone")
    git(env["repo"], "worktree", "add", "-q", "-b", "gone", gone, "main")
    import shutil

    shutil.rmtree(gone)
    u = usage(env)
    u.procs = lambda p: "process 9" if p == gc.norm(busy_tmp) else ""
    res = ft.sweep_strays([root], [env["repo"]], u)
    assert res["clone_tmp"] == [gc.norm(old_tmp)]
    assert os.path.isdir(fresh_tmp) and os.path.isdir(busy_tmp)
    assert not os.path.exists(os.path.join(root, "owner", "empty"))
    # Its owner folder was touched just now (the rmdir): it goes an hour on.
    assert os.path.isdir(os.path.join(root, "owner"))
    assert os.path.isdir(path) and os.path.isdir(root)
    assert res["pruned"] == [gc.norm(env["repo"])]
    assert "gone" not in git(env["repo"], "worktree", "list")
    assert git(env["repo"], "branch", "--list", "gone")  # branches stay


def test_a_stale_entry_outside_mindflocks_folders_blocks_the_prune(env):
    elsewhere = os.path.join(str(env["tmp"]), "mine")
    git(env["repo"], "worktree", "add", "-q", "-b", "mine", elsewhere, "main")
    import shutil

    shutil.rmtree(elsewhere)  # maybe an unplugged drive: not ours to forget
    res = ft.sweep_strays([env["root"]], [env["repo"]], usage(env))
    assert res["pruned"] == []
    assert "mine" in git(env["repo"], "worktree", "list")


# ------------------------------------------------------------------ empty folders
#
# The sweep looks at the worktrees root's own levels only: never inside a
# worktree, never at a folder something names, never at one made just now.


def test_an_open_sessions_empty_folders_stay(env):
    entry, path = closed(env, "w1")
    logs = os.path.join(path, "logs")
    os.makedirs(logs)
    old(logs)
    # Named by its session, and a worktree (a .git): either rule keeps it.
    res = ft.sweep_strays([env["root"]], [], usage(env), keep=[path])
    assert os.path.isdir(logs) and res["empty"] == []
    res = ft.sweep_strays([env["root"]], [], usage(env))  # the .git alone
    assert os.path.isdir(logs) and res["empty"] == []


def test_a_named_folder_stays_even_empty_and_old(env):
    """A folder a session or a record names stays; without the name it goes."""
    named = os.path.join(env["root"], "u", "being-made")
    os.makedirs(named)
    old(named)
    res = ft.sweep_strays([env["root"]], [], usage(env), keep=[named])
    assert os.path.isdir(named) and res["empty"] == []
    res = ft.sweep_strays([env["root"]], [], usage(env))  # without: it goes
    assert res["empty"] == [gc.norm(named)]


def test_a_worktree_folder_made_just_now_stays_while_empty(env):
    """A worktree being made is an empty folder for a moment: it stays; the
    same folder untouched for an hour goes."""
    fresh = os.path.join(env["root"], "u", "feature_18a2b3c4d5e6f708")
    os.makedirs(fresh)
    res = ft.sweep_strays([env["root"]], [], usage(env))
    assert os.path.isdir(fresh) and res["empty"] == []
    old(fresh)
    res = ft.sweep_strays([env["root"]], [], usage(env))  # without the wait
    assert res["empty"] == [gc.norm(fresh)]


def test_the_sweep_never_walks_into_worktrees(env, monkeypatch):
    """Its cost is one look per folder of the root's own levels, however
    much the worktrees hold (the owner's Mac: 144 GB of them)."""
    paths = [closed(env, "w%d" % i)[1] for i in range(3)]
    for p in paths:
        d = p
        for i in range(40):  # deep insides, each level with an empty folder
            d = os.path.join(d, "d%d" % i)
            os.makedirs(os.path.join(d, "empty"))
            old(os.path.join(d, "empty"))
    calls = []
    real = os.scandir

    def counting(p="."):
        calls.append(str(p))
        return real(p)

    monkeypatch.setattr(os, "scandir", counting)
    res = ft.sweep_strays([env["root"]], [], usage(env))
    monkeypatch.setattr(os, "scandir", real)
    assert res["empty"] == []
    # root (clone-tmp look + empty look), u twice (peek + look), 3 worktrees.
    assert len(calls) <= 7, calls
    assert not any("/d0" in c for c in calls)


# ------------------------------------------------------------------ fresh processes


class _Busy:
    def __init__(self, why):
        self.why = why

    def using(self, p):
        return self.why


def test_a_terminal_opened_during_a_long_pass_is_seen(env, monkeypatch):
    """One pass may run for minutes: an older process list is read again
    before it decides (at the check: nothing is marked); a fresh one is
    used as it is."""
    entry, path = closed(env, "w1")
    u = usage(env)  # its list says: nobody
    u.refresh_procs = lambda: _Busy("process 42 (zsh)")
    u.procs_at = time.monotonic() - 2 * ft.PROCS_FRESH_S
    reached = []
    monkeypatch.setattr(ft, "_before_remove", reached.append)
    r = ft.tidy(entry, u)
    assert not r["ok"] and "process 42" in r["why"] and os.path.isdir(path)
    assert reached == []  # decided at the check, before any mark
    monkeypatch.setattr(ft, "_before_remove", None)
    u.procs = lambda p: ""
    u.procs_at = time.monotonic()  # fresh: not read again, so it goes
    assert ft.tidy(stored("w1-1"), u)["ok"]


def test_a_process_seen_only_right_before_the_removal_keeps_it(env, monkeypatch):
    entry, path = closed(env, "w1")
    u = usage(env)
    seen = {"busy": False}
    u.refresh_procs = lambda: _Busy("process 7 (vim)" if seen["busy"] else "")
    u.procs_at = 0.0
    monkeypatch.setattr(ft, "PROCS_FRESH_S", 0.0)  # read every time
    monkeypatch.setattr(ft, "_before_remove", lambda p: seen.update(busy=True))
    r = ft.tidy(entry, u)
    assert not r["ok"] and "process 7" in r["why"] and os.path.isdir(path)
    assert ft.MARK not in stored("w1-1")


# ------------------------------------------------------------------ forget


def test_only_the_persons_forget_drops_the_pin_and_copies():
    """The pin and the kept-aside files go only when the person forgets or
    deletes an entry: Recently closed has no cap, and nothing else calls
    forget."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "backend"
    hits = []
    for f in root.rglob("*.py"):
        if f.name == "finished_tidy.py":
            continue
        for m in re.finditer(r"\b\w*finished_tidy\.forget\(", f.read_text()):
            hits.append(f.relative_to(root.parent).as_posix())
    assert hits == ["backend/web/server.py"], hits
    src = (root / "web" / "server.py").read_text()
    route = src[src.index("async def forget_recently_closed") :]
    route = route[: route.index("\n@app.")]
    assert "_finished_tidy.forget(entry, wiped=wipe)" in route


def test_an_entry_dropped_any_other_way_keeps_its_pin_and_copies(env):
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "KEY=1\n")
    assert ft.tidy(entry, usage(env))["ok"]
    mark = stored("w1-1")[ft.MARK]
    rc.remove("w1-1")
    assert git(env["repo"], "rev-parse", mark["ref"])
    assert os.path.isfile(os.path.join(mark["kept"], "ignored", ".env"))


# ------------------------------------------------------------------ cut half way


def _cut_half_way(monkeypatch, *, drop):
    """``git worktree remove`` killed half way: it deleted ``drop`` (paths
    inside the folder) and then stopped (a kill escapes every handler) →
    the real remover, to put back."""
    real = gc._remove_worktree

    def remove(repo, path, force=False):
        for rel in drop:
            p = os.path.join(path, rel)
            if os.path.isfile(p):
                os.remove(p)
        raise SystemExit("killed")

    monkeypatch.setattr(gc, "_remove_worktree", remove)
    return real


def test_a_removal_killed_after_its_git_file_went_is_put_back(env, monkeypatch):
    entry, path = closed(env, "w1")
    commit(path, "more.txt", "more\n")
    head = git(path, "rev-parse", "HEAD")
    real = _cut_half_way(monkeypatch, drop=[".git", "w1.txt"])
    with pytest.raises(SystemExit):
        ft.tidy(entry, usage(env))
    monkeypatch.setattr(gc, "_remove_worktree", real)
    e = stored("w1-1")
    assert e[ft.MARK]["state"] == "going"
    assert os.path.isdir(path) and not os.path.exists(os.path.join(path, ".git"))
    gc._caches.clear()
    assert ft.bring_back(e, prepare=False) is True
    assert git(path, "rev-parse", "HEAD") == head
    assert open(os.path.join(path, "w1.txt")).read() == "work of w1\n"
    assert git(path, "status", "--porcelain") == ""
    # What was left is kept aside, never deleted.
    left = os.path.join(gc.kept_root(), ft.LEFT_SUBDIR)
    (kept,) = os.listdir(left)
    assert os.path.isfile(os.path.join(left, kept, "more.txt"))
    assert os.path.isfile(os.path.join(left, kept, "README.txt"))
    assert ft.MARK not in stored("w1-1")


def test_a_removal_killed_before_its_git_file_went_is_mended(env, monkeypatch):
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "KEY=1\n")
    real = _cut_half_way(monkeypatch, drop=["w1.txt", ".env"])
    with pytest.raises(SystemExit):
        ft.tidy(entry, usage(env))
    monkeypatch.setattr(gc, "_remove_worktree", real)
    e = stored("w1-1")
    mark = e[ft.MARK]
    assert mark["state"] == "going"
    assert ft.bring_back(e, prepare=False) is False  # used where it is
    assert open(os.path.join(path, "w1.txt")).read() == "work of w1\n"
    assert open(os.path.join(path, ".env")).read() == "KEY=1\n"
    assert git(path, "status", "--porcelain") == ""
    assert (
        git(env["repo"], "rev-parse", "-q", "--verify", mark["ref"], check=False) == ""
    )
    assert not os.path.exists(mark["kept"])
    assert ft.MARK not in stored("w1-1")


def test_a_half_removed_folder_edited_since_is_left_as_it_is(env, monkeypatch):
    """After the cut someone changed a file there: nothing is written over."""
    entry, path = closed(env, "w1")
    commit(path, "notes.md", "a\n")
    real = _cut_half_way(monkeypatch, drop=["w1.txt"])
    with pytest.raises(SystemExit):
        ft.tidy(entry, usage(env))
    monkeypatch.setattr(gc, "_remove_worktree", real)
    write(os.path.join(path, "notes.md"), "edited after\n")
    assert ft.bring_back(stored("w1-1"), prepare=False) is False
    assert open(os.path.join(path, "notes.md")).read() == "edited after\n"
    assert not os.path.exists(os.path.join(path, "w1.txt"))  # still git's to restore


def test_something_else_at_a_gone_folders_path_is_still_refused(env):
    entry, path = closed(env, "w1")
    assert ft.tidy(entry, usage(env))["ok"]
    write(os.path.join(path, "theirs.txt"), "not ours\n")
    with pytest.raises(ft.BringBackError) as err:
        ft.bring_back(stored("w1-1"), prepare=False)
    assert err.value.status == 409
    assert open(os.path.join(path, "theirs.txt")).read() == "not ours\n"


# ------------------------------------------------------ work git never mentions


@pytest.mark.parametrize(
    "rel",
    [
        "out/report.csv",
        "vendor/patch.diff",
        "dist/notes.md",
        "build/result.json",
        "target/numbers.txt",
        "coverage/summary.txt",
        "bench.log",
        "scratch.tmp",
        "deep/out/a/b.csv",
    ],
)
def test_ignored_output_is_kept_aside_and_put_back(env, rel):
    entry, path = closed(env, "w1")
    ignore(env, rel.split("/")[0] + ("/" if "/" in rel else ""))
    write(os.path.join(path, rel), "only here\n")
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert open(os.path.join(path, rel)).read() == "only here\n"


def test_output_its_tool_marked_is_rebuilt_not_kept(env):
    entry, path = closed(env, "w1")
    ignore(env, "target/")
    ignore(env, "node_modules/")
    write(os.path.join(path, "target", "CACHEDIR.TAG"), "Signature\n")
    write(os.path.join(path, "target", "debug", "big.o"), "x" * 5000)
    write(os.path.join(path, "node_modules", "a", "dist", "x.js"), "x")
    write(os.path.join(path, "node_modules", "a", "npm.log"), "x")
    res = ft.check(entry, usage(env))
    assert res["ok"] and res["keep"] == []


def test_large_ignored_output_keeps_the_folder(env, monkeypatch):
    entry, path = closed(env, "w1")
    ignore(env, "out/")
    write(os.path.join(path, "out", "data.bin"), "x" * 100)
    monkeypatch.setattr(ft, "KEEP_MAX_BYTES", 50)
    res = ft.tidy(entry, usage(env))
    assert not res["ok"] and "too large" in res["why"] and os.path.isdir(path)


@pytest.mark.parametrize("flag", ["--assume-unchanged", "--skip-worktree"])
def test_an_edit_git_does_not_look_at_keeps_it(env, flag):
    entry, path = closed(env, "w1")
    git(path, "update-index", flag, "README")
    assert ft.check(entry, usage(env))["ok"]  # marked, not edited
    write(os.path.join(path, "README"), "my local edit\n")
    res = ft.tidy(entry, usage(env))
    assert not res["ok"] and res["why"] == ft.K_HIDDEN
    assert open(os.path.join(path, "README")).read() == "my local edit\n"


def test_a_commit_made_off_the_branch_keeps_it(env):
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    commit(path, "try.txt", "an experiment\n")
    git(path, "checkout", "-q", "u/w1")
    res = ft.tidy(entry, usage(env))
    assert not res["ok"] and res["why"] == ft.K_LOOSE
    # Named by a branch, it is safe: the folder may go.
    git(path, "branch", "experiment", "HEAD@{1}")
    assert ft.tidy(entry, usage(env))["ok"]


def test_amended_and_rebased_commits_do_not_keep_it(env):
    entry, path = closed(env, "w1")
    git(path, "commit", "-q", "--amend", "-m", "better words")
    commit(env["repo"], "other.txt", "main went on\n")
    git(path, "rebase", "-q", "main")
    assert ft.tidy(entry, usage(env))["ok"]


def test_delete_names_the_commits_made_off_the_branch(env):
    _entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    commit(path, "a.txt", "one\n")
    commit(path, "b.txt", "two\n")
    tip = gc._out(path, "rev-parse", "HEAD")
    names = ft.name_loose_commits(path, "u/w1")
    assert names == ["u/w1-loose-" + tip[:7]]  # the tip holds the other
    assert gc._out(env["repo"], "rev-parse", names[0]) == tip
    assert ft.name_loose_commits(path, "u/w1") == []


def test_an_env_file_like_the_main_checkouts_comes_back_too(env):
    entry, path = closed(env, "w1")
    ignore(env, ".env")
    for where in (env["repo"], path):
        write(os.path.join(where, ".env"), "TOKEN=1\n")
    assert ft.tidy(entry, usage(env))["ok"]
    assert ft.bring_back(stored("w1-1"), prepare=False)
    assert open(os.path.join(path, ".env")).read() == "TOKEN=1\n"


def test_a_queued_in_place_session_holds_its_folder(tmp_path):
    """A session that came back to the folder it left, its agent not started
    yet: the old closed entry must not let that folder go."""
    from types import SimpleNamespace

    from backend.web.core import finished_tidy

    def srv(**kw):
        inst = SimpleNamespace(GetWorktreePath=lambda: "", **kw)
        return SimpleNamespace(ENGINE=SimpleNamespace(instances={"back": inst}))

    here = str(tmp_path)
    assert "back" in finished_tidy._live_user(here, srv(InPlace=True, Path=here))
    # A worktree session's Path is the project itself, not its folder.
    assert finished_tidy._live_user(here, srv(InPlace=False, Path=here)) == ""


# ------------------------------------- a folder a session came home from


def _left_work(path):
    """Uncommitted work as a session leaves with it: a changed file, a new
    one, a removed one, an executable one."""
    write(os.path.join(path, "w1.txt"), "changed, not committed\n")
    write(os.path.join(path, "notes", "new.md"), "new, untracked\n")
    write(os.path.join(path, "run.sh"), "#!/bin/sh\necho hi\n")
    os.chmod(os.path.join(path, "run.sh"), 0o755)
    os.remove(os.path.join(path, "README"))


def _came_home(env, monkeypatch, *, record=True, before=None, work=False):
    """``closed`` + its session moved away and came back into a NEW folder
    on a NEW branch (core.come_home): the folder it left and its branch are
    as they were, the new worktree is on ``u/w1-back``, and the branch is
    merged (nothing else keeps the old folder) → (entry, old, new).
    ``record=False``: no come-home record (as before this rule);
    ``before(old)`` runs first."""
    from backend.web.core import placement_handoff as Hd
    from backend.web.core import placement_moves as PM

    entry, old = closed(env, "w1")
    if before is not None:
        before(old)
    if work:
        _left_work(old)
    left_tree = Hd.tree_of(old)
    head = git(old, "rev-parse", "HEAD")
    new = old + "-back-abcdef01"
    git(env["repo"], "worktree", "add", "-q", "-b", "u/w1-back", new, "u/w1")
    if work:
        _left_work(new)  # the work came back into the new folder
    git(env["repo"], "merge", "-q", "--ff-only", "u/w1")
    rec = {
        "id": "mv1",
        "state": "done",
        "title": "w1",
        "device": "mac-mini",
        "remote_title": "w1",
        "left_folder": old,
        "left_branch": "u/w1",
        "left_head": head,
        "left_tree": left_tree,
        "finished": 10.0,
        "came_home": {
            "at": 20.0,
            "folder": new,
            "old": old,
            "branch": "u/w1-back",
            "title": "w1",
        },
    }
    monkeypatch.setattr(PM, "ensure_loaded", lambda: None)
    rec["left_repo"] = git(
        env["repo"], "rev-parse", "--path-format=absolute", "--git-common-dir"
    )
    monkeypatch.setattr(Hd, "_DONE", {"mv1": rec} if record else {})
    return entry, old, new


def _disk(env, path):
    """Disk cleanup's verdict on ``path`` (its rule, as the look runs it)."""
    u = usage(env)
    for x in gc.discover(u):
        if gc.norm(x["path"]) == gc.norm(path):
            return gc.classify(x, u, after_days=0, measure=False)
    raise AssertionError("Disk cleanup did not find %s" % path)


def _rebuildable_and_copied(env, old, new):
    for p in ("node_modules/", "__pycache__/", "build/", ".env"):
        ignore(env, p)
    write(os.path.join(old, "node_modules", "a", "index.js"), "module\n")
    write(os.path.join(old, "__pycache__", "m.cpython-312.pyc"), "bytes\n")
    write(os.path.join(old, "build", "out.bin"), "built\n")
    write(os.path.join(old, ".env"), "KEY=1\n")
    write(os.path.join(new, ".env"), "KEY=1\n")  # copied, the same bytes


def test_a_came_home_folder_with_only_rebuildable_or_copied_files_goes(
    env, monkeypatch
):
    entry, old, new = _came_home(env, monkeypatch)
    _rebuildable_and_copied(env, old, new)
    assert ft.came_home_keeps(old, env["repo"]) == ""
    assert _disk(env, old)["state"] == gc.SAFE
    r = ft.tidy(entry, usage(env))
    assert r["ok"], r
    assert not os.path.exists(old) and os.path.isdir(new)


def test_a_came_home_folder_with_a_file_nowhere_else_stays_through_both_doors(
    env, monkeypatch
):
    entry, old, new = _came_home(env, monkeypatch)
    _rebuildable_and_copied(env, old, new)
    ignore(env, "notes.private")
    write(os.path.join(old, "notes.private"), "only here\n")
    why = ft.K_CAME_HOME_IGNORED % (new, "notes.private")
    assert ft.check(entry, usage(env))["why"] == why
    item = _disk(env, old)
    assert item["state"] == gc.HOLDS_WORK and why in item["kept"]
    assert not ft.tidy(entry, usage(env))["ok"] and os.path.isdir(old)


def test_without_a_come_home_record_the_same_folder_is_judged_as_before(
    env, monkeypatch
):
    entry, old, new = _came_home(env, monkeypatch, record=False)
    _rebuildable_and_copied(env, old, new)
    ignore(env, "notes.private")
    write(os.path.join(old, "notes.private"), "only here\n")
    assert ft.came_home_keeps(old, env["repo"]) == ""
    got = ft.check(entry, usage(env))
    assert got["ok"] and "notes.private" in got["keep"], got  # set aside, as ever
    assert not any("came back" in k for k in _disk(env, old)["kept"])


def test_a_dotenv_that_differs_from_the_new_folders_keeps_it(env, monkeypatch):
    entry, old, new = _came_home(env, monkeypatch)
    _rebuildable_and_copied(env, old, new)
    write(os.path.join(new, ".env"), "KEY=2\n")
    assert ft.check(entry, usage(env))["why"] == ft.K_CAME_HOME_IGNORED % (new, ".env")


def test_when_git_cant_say_the_came_home_folder_stays(env, monkeypatch):
    entry, old, new = _came_home(env, monkeypatch)
    real = gc.at_risk_ignored

    def unread(path, *a, **k):
        out = real(path, *a, **k)
        return dict(out, complete=False) if gc.norm(path) == gc.norm(old) else out

    monkeypatch.setattr(gc, "at_risk_ignored", unread)
    assert ft.check(entry, usage(env))["why"] == ft.K_CAME_HOME_UNREAD % new


def test_a_stash_on_its_branch_keeps_it_as_before(env, monkeypatch):
    """The folder it left stays on its branch (core.come_home touches
    nothing): a stash made on that branch keeps it, record or not."""

    def stash_then_commit(old):
        write(os.path.join(old, "w1.txt"), "stashed change\n")
        git(old, "stash", "-q")
        commit(old, "more.txt")

    entry, old, new = _came_home(env, monkeypatch, before=stash_then_commit)
    assert ft.check(entry, usage(env))["why"] == ft.K_STASH
    from backend.web.core import placement_handoff as Hd

    monkeypatch.setattr(Hd, "_DONE", {})
    assert ft.check(entry, usage(env))["why"] == ft.K_STASH


def test_a_came_home_folder_with_bytes_a_filter_drops_stays_through_both_doors(
    env, monkeypatch
):
    """A clean filter that drops lines: git calls the old file unchanged,
    but its bytes are not the new folder's. They are nowhere else."""

    def filtered(old):
        git(env["repo"], "config", "filter.strip.clean", "sed '/^OUTPUT/d'")
        git(env["repo"], "config", "filter.strip.smudge", "cat")
        write(os.path.join(old, ".gitattributes"), "*.nb filter=strip\n")
        write(os.path.join(old, "a.nb"), "cell\nOUTPUT result\n")
        git(old, "add", "-A")
        git(old, "commit", "-q", "-m", "nb")  # committed as "cell\n"

    entry, old, new = _came_home(env, monkeypatch, before=filtered)
    assert git(old, "status", "--porcelain") == ""  # git sees nothing
    assert git(old, "show", "HEAD:a.nb") == "cell"
    why = ft.K_CAME_HOME_FILTERED % (new, "a.nb")
    assert ft.check(entry, usage(env))["why"] == why
    item = _disk(env, old)
    assert item["state"] == gc.HOLDS_WORK and why in item["kept"]
    # The same bytes in the new folder: nothing only here, it goes.
    write(os.path.join(new, "a.nb"), "cell\nOUTPUT result\n")
    assert ft.came_home_keeps(old, env["repo"]) == ""


# ------------------- a folder left behind with uncommitted work, came home


def _files(path):
    """Every file under ``path`` but .git → {rel: (mode, bytes)}."""
    out = {}
    for d, dirs, files in os.walk(path):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            p = os.path.join(d, f)
            if f == ".git":
                continue
            with open(p, "rb") as fh:
                out[os.path.relpath(p, path)] = (
                    os.stat(p).st_mode & 0o111 != 0,
                    fh.read(),
                )
    return out


def _commit_files(repo, sha):
    """Every file a commit holds → {rel: (executable, bytes)}."""
    out = {}
    raw = subprocess.run(
        ["git", "ls-tree", "-r", "-z", sha],
        cwd=repo,
        check=True,
        capture_output=True,
    ).stdout
    for row in raw.split(b"\0"):
        if not row:
            continue
        meta, rel = row.split(b"\t", 1)
        mode, _kind, blob = meta.split()
        data = subprocess.run(
            ["git", "cat-file", "blob", blob.decode()],
            cwd=repo,
            check=True,
            capture_output=True,
        ).stdout
        out[rel.decode()] = (mode == b"100755", data)
    return out


def test_left_with_work_as_it_left_goes_pinned_and_gives_every_file_back(
    env, monkeypatch
):
    """Before: a folder left behind with uncommitted work stayed forever
    after a come-home (K_UNCOMMITTED). Now it goes at its normal time, its
    work pinned first, and that commit gives back every file byte for
    byte."""
    entry, old, new = _came_home(env, monkeypatch, work=True)
    before = _files(old)
    head = git(old, "rev-parse", "HEAD")
    r = ft.check(entry, usage(env))
    assert r["ok"], r
    assert r["moved"]["home"] == new
    assert ft.tidy(entry, usage(env))["ok"]
    assert not os.path.exists(old) and os.path.isdir(new)
    mark = stored("w1-1")[ft.MARK]
    pin = git(env["repo"], "rev-parse", mark["ref"])
    assert pin == mark["snapshot"] != head
    assert git(env["repo"], "rev-parse", pin + "^") == head
    assert "came back into %s" % new in git(
        env["repo"], "log", "-1", "--format=%B", pin
    )
    assert _commit_files(env["repo"], pin) == before


def test_left_with_work_goes_through_the_disk_cleanup_clear_too(env, monkeypatch):
    """Disk cleanup's "Clear it" for finished work is ft.pass_once with the
    backlog: the same rule, the same pin."""
    entry, old, new = _came_home(env, monkeypatch, work=True)
    res = ft.pass_once([stored("w1-1")], usage(env), include_backlog=True, limit=0)
    assert res["tidied"] == [old], res
    assert stored("w1-1")[ft.MARK]["snapshot"]
    # The scan itself never removes a folder with uncommitted work: it says
    # so, as it does for any moved folder.
    entry2, old2, new2 = _came_home_again(env, monkeypatch)
    assert _disk(env, old2)["state"] == gc.HOLDS_WORK


def _came_home_again(env, monkeypatch):
    """A second come-home folder, for the Disk cleanup scan (whose own
    verdict keeps any folder with uncommitted work)."""
    from backend.web.core import placement_handoff as Hd

    entry, old = closed(env, "w2")
    _left_work(old)
    head = git(old, "rev-parse", "HEAD")
    tree = Hd.tree_of(old)
    new = old + "-back-abcdef02"
    git(env["repo"], "worktree", "add", "-q", "-b", "u/w2-back", new, "u/w2")
    rec = {
        "id": "mv2",
        "state": "done",
        "title": "w2",
        "left_folder": old,
        "left_branch": "u/w2",
        "left_head": head,
        "left_tree": tree,
        "finished": 11.0,
        "came_home": {"at": 21.0, "folder": new, "branch": "u/w2-back", "title": "w2"},
    }
    Hd._DONE["mv2"] = rec
    return entry, old, new


@pytest.mark.parametrize("door", ["tidy", "clear"])
def test_left_with_work_changed_since_it_left_stays(env, monkeypatch, door):
    entry, old, new = _came_home(env, monkeypatch, work=True)
    write(os.path.join(old, "w1.txt"), "changed here after it came home\n")
    why = ft.K_MOVED_CHANGED
    assert ft.check(entry, usage(env))["why"] == why
    if door == "tidy":
        assert ft.tidy(entry, usage(env))["why"] == why
    else:
        res = ft.pass_once([stored("w1-1")], usage(env), include_backlog=True, limit=0)
        assert res["kept"] == {old: why}, res
    assert os.path.isdir(old) and ft.MARK not in stored("w1-1")
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)
    assert _disk(env, old)["state"] == gc.HOLDS_WORK


def test_left_with_work_and_a_commit_made_there_since_goes_the_commit_stays(
    env, monkeypatch
):
    """Its HEAD is its branch's, as before the return: a commit made there
    since is on that branch, and the folder goes pinned like moved work."""
    entry, old, new = _came_home(env, monkeypatch, work=True)
    git(old, "commit", "-q", "--allow-empty", "-m", "typed later")  # tree unchanged
    mine = git(old, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env))["ok"]
    assert git(env["repo"], "rev-parse", "u/w1") == mine


def test_left_with_work_and_its_new_folder_gone_stays_unless_that_was_pinned(
    env, monkeypatch
):
    entry, old, new = _came_home(env, monkeypatch, work=True)
    git(env["repo"], "worktree", "remove", "--force", new)
    assert ft.check(entry, usage(env))["why"] == ft.K_CAME_HOME_GONE % new
    # The new folder was tidied with its work pinned: the old one may go.
    git(env["repo"], "update-ref", ft.REF_PREFIX + gc.item_id(new), "u/w1")
    assert ft.check(entry, usage(env))["ok"]


def test_left_with_work_and_an_ignored_file_only_there_stays(env, monkeypatch):
    entry, old, new = _came_home(env, monkeypatch, work=True)
    ignore(env, "notes.private")
    write(os.path.join(old, "notes.private"), "only here\n")
    assert ft.check(entry, usage(env))["why"] == ft.K_CAME_HOME_IGNORED % (
        new,
        "notes.private",
    )


def test_left_with_work_stays_when_its_pin_cant_be_made(env, monkeypatch):
    entry, old, new = _came_home(env, monkeypatch, work=True)
    monkeypatch.setattr(ft, "_pin_moved", lambda *a, **k: "")
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_MOVED_PIN
    assert os.path.isdir(old) and not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_reopen_of_the_old_entry_points_at_the_new_session_after_it_went(
    env, monkeypatch
):
    entry, old, new = _came_home(env, monkeypatch, work=True)
    assert ft.tidy(entry, usage(env))["ok"]
    with pytest.raises(ft.BringBackError) as err:
        ft.bring_back(stored("w1-1"), prepare=False)
    assert err.value.status == 409
    assert "came back to this computer as w1, in a new folder, %s" % new in str(
        err.value
    )
    assert not os.path.exists(old)  # nothing put back
    assert stored("w1-1")[ft.MARK]["state"] == "gone"
