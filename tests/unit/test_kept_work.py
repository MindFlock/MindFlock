"""core.kept_work: a closed session kept only by unfinished work is said
once, and its two ways out never lose that work."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import kept_work as kw
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as wgd

#: The real refusal (the fixture wraps it with a usage that finds nothing).
_REAL_REFUSAL = kw._refusal


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repo, a worktree of a closed session under the worktrees root, and
    its Recently closed entry (closed long enough ago to be due)."""
    repo = tmp_path / "acme-api"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a")
    root = tmp_path / "worktrees"
    root.mkdir()
    wt = root / "nl-work"
    git(repo, "worktree", "add", "-q", "-b", "agent/nl-work", str(wt))
    entry = {
        "id": "rc1",
        "title": "nl-work",
        "closed_at": time.time() - 30 * 86400,
        "data": {
            "worktree": {
                "worktree_path": str(wt),
                "repo_path": str(repo),
                "branch_name": "agent/nl-work",
            }
        },
    }
    monkeypatch.setattr(gc, "worktrees_root", lambda: str(root))
    monkeypatch.setattr(wgd, "_closed_entries", lambda srv: [entry])
    monkeypatch.setattr(ft, "folder_of", lambda e: str(wt))
    monkeypatch.setattr(ft, "due", lambda e, now: True)
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    monkeypatch.setattr(kw, "_refusal", _refusal_without_usage(kw._refusal))
    monkeypatch.setattr(gc, "kept_root", lambda: str(tmp_path / "kept-work"))
    kw._cache["at"] = 0.0
    return {"repo": repo, "wt": wt, "entry": entry, "tmp": tmp_path}


def _refusal_without_usage(real):
    """The real refusal, with who-uses-what (a process scan) standing in as
    one that found nothing running (no check at all refuses)."""

    def inner(e, srv=None):
        from backend.web.core import worktree_gc_driver as d

        saved = d.build_usage
        d.build_usage = lambda *a, **k: type(
            "U",
            (),
            {
                "in_use": {},
                "procs": staticmethod(lambda path: ""),
                "live_titles": set(),
                "folders": {},
            },
        )()
        try:
            return real(e, srv)
        finally:
            d.build_usage = saved

    return inner


def test_a_clean_closed_folder_is_not_listed(world):
    assert kw.scan(fresh=True) == []


def test_uncommitted_and_untracked_work_is_listed_once(world):
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "shots").mkdir()
    (world["wt"] / "shots" / "one.png").write_bytes(b"x")
    rows = kw.scan(fresh=True)
    assert len(rows) == 1
    r = rows[0]
    assert r["title"] == "nl-work" and r["changed"] == 1 and r["untracked"] == 1
    assert r["branch"] == "agent/nl-work"


def test_save_commits_everything_to_its_own_branch_never_pushed(world):
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "new.txt").write_text("new\n")
    before = git(world["repo"], "rev-parse", "agent/nl-work")
    out = kw.save("rc1")
    assert out["ok"], out
    assert git(world["repo"], "rev-parse", "agent/nl-work") == out["commit"] != before
    assert git(world["wt"], "status", "--porcelain") == ""
    assert kw.scan(fresh=True) == []


def _late_reads_nothing(monkeypatch, world):
    """The entry in the Recently closed store (the tidy reads it there),
    and the fixture's "never tidied" stand-in kept from reading as
    "reopened meanwhile" by the last look."""
    monkeypatch.setattr(ft, "_current", lambda entry, srv=None: entry)
    monkeypatch.setattr(ft, "_late", lambda *a, **k: "")


def test_throw_away_needs_a_yes_and_moves_it_whole(world, monkeypatch):
    """1.0 (after judge 8): Throw away moves the folder whole into the
    holding folder; Put back brings every byte back; only Empty deletes."""
    from backend.web.core import holding

    _late_reads_nothing(monkeypatch, world)
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "new.txt").write_text("new\n")
    assert not kw.discard("rc1", confirm=False)["ok"]
    assert (world["wt"] / "new.txt").exists()
    out = kw.discard("rc1", confirm=True)
    assert out["ok"] and out["held"], out
    assert not world["wt"].exists()
    holding.put_back(holding.find(str(world["wt"]))["id"])
    assert (world["wt"] / "new.txt").read_text() == "new\n"
    assert (world["wt"] / "a.txt").read_text() == "changed\n"


def test_nothing_thrown_away_when_the_move_fails(world, monkeypatch):
    from backend.web.core import removals

    _late_reads_nothing(monkeypatch, world)
    (world["wt"] / "new.txt").write_text("new\n")
    monkeypatch.setattr(removals, "move", lambda src, dst, why: "disk full")
    out = kw.discard("rc1", confirm=True)
    assert (
        not out["ok"]
        and not out["held"]
        and "it stays" in (out.get("error") or out.get("why") or "")
    ), out
    assert (world["wt"] / "new.txt").read_text() == "new\n"


def test_a_folder_mindflock_didnt_make_is_left_alone(world, monkeypatch, tmp_path):
    elsewhere = tmp_path / "mine"
    elsewhere.mkdir()
    monkeypatch.setattr(ft, "folder_of", lambda e: str(elsewhere))
    assert kw.scan(fresh=True) == []
    assert not kw.save("rc1")["ok"]
    assert not kw.discard("rc1", confirm=True)["ok"]


def test_a_symlinked_folder_is_left_alone(world, monkeypatch):
    link = world["wt"].parent / "link"
    os.symlink(world["wt"], link)
    monkeypatch.setattr(ft, "folder_of", lambda e: str(link))
    (world["wt"] / "new.txt").write_text("new\n")
    assert kw.scan(fresh=True) == []
    assert not kw.discard("rc1", confirm=True)["ok"]
    assert (world["wt"] / "new.txt").exists()


def test_a_folder_another_session_uses_is_refused(world, monkeypatch):
    (world["wt"] / "new.txt").write_text("new\n")
    monkeypatch.setattr(
        kw, "_refusal", lambda e, srv=None: "It is in use: session other."
    )
    assert "in use" in kw.save("rc1")["error"]
    assert (world["wt"] / "new.txt").exists()


# --------------------------------------------------------------------------- #
# Every folder the tidy kept is offered, with its one reason and its size
# --------------------------------------------------------------------------- #
def test_a_folder_kept_for_ignored_files_is_listed_with_its_reason_and_size(
    world, monkeypatch
):
    from backend.web.core import finished_tidy_driver as ftd

    key = gc.norm(str(world["wt"]))
    monkeypatch.setitem(
        ftd._why_said, key, "it holds 1 file git ignores that exist nowhere else (.env)"
    )
    monkeypatch.setitem(ftd._kept_bytes, key, 4096)
    rows = kw.scan(fresh=True)
    assert len(rows) == 1
    r = rows[0]
    assert r["why"] == "It holds 1 file git ignores that exist nowhere else (.env)"
    assert r["bytes"] == 4096 and r["changed"] == 0 and "ignored" not in r


def test_a_folder_kept_only_while_in_use_is_not_offered(world, monkeypatch):
    from backend.web.core import finished_tidy_driver as ftd

    key = gc.norm(str(world["wt"]))
    monkeypatch.setitem(
        ftd._why_said, key, ft.K_IN_USE % "process 7 (vim) is running in it"
    )
    assert kw.scan(fresh=True) == []


def test_put_away_is_the_persons_door_through_the_tidy(world, monkeypatch):
    seen = {}

    def tidy(e, usage, srv=None, drop_ignored=False, *, person=False):
        seen.update(person=person, drop=drop_ignored)
        return {"ok": True, "path": str(world["wt"]), "bytes": 123}

    monkeypatch.setattr(ft, "tidy", tidy)
    monkeypatch.setattr(kw, "_find", lambda i, srv=None: world["entry"])
    r = kw.put_away("rc1")
    assert r == {"ok": True, "folder": str(world["wt"]), "bytes": 123}
    assert seen == {"person": True, "drop": False}
    monkeypatch.setattr(
        ft, "tidy", lambda *a, **k: {"ok": False, "why": "git kept it: x"}
    )
    assert kw.put_away("rc1") == {"ok": False, "error": "It was kept: git kept it: x."}


def test_a_kept_copy_a_reopen_could_not_put_back_is_listed_until_the_person_deletes_it(
    world, monkeypatch
):
    """Judge 4's fault 3: a kept copy is the only copy once a Reopen
    couldn't put it back. Nothing removes it by itself; Tidy up lists it
    (never while a tidied folder still takes it back), and only Delete, with
    the person's yes, takes it away."""
    copy = world["tmp"] / "kept-work" / ft.KEPT_SUBDIR / "abc123"
    (copy / "ignored").mkdir(parents=True)
    (copy / "ignored" / ".env.local").write_text("API_KEY=mine\n")
    monkeypatch.setattr(ft, "tidied", lambda e: {"kept": str(copy)})
    assert [r for r in kw.scan(fresh=True) if r.get("copy")] == []
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    rows = [r for r in kw.scan(fresh=True) if r.get("copy")]
    assert len(rows) == 1 and rows[0]["files"] == [".env.local"], rows
    assert ".env.local" in rows[0]["why"]
    assert not kw.discard(rows[0]["id"], confirm=False)["ok"]
    assert copy.is_dir()
    assert kw.discard(rows[0]["id"], confirm=True)["ok"]
    assert not copy.exists()


# --------------------------------------------------------------------------- #
# Put away straight after Close waits for the Close's own teardown
# --------------------------------------------------------------------------- #
SHELL = "process 41 (zsh) is running in it"


def _closing_world(monkeypatch, world, left_running=""):
    """A Close of nl-work whose teardown is still stopping the agent: until
    it ends, the process reading finds the Close's own shell in the folder;
    after it, only ``left_running`` (a program the person left there).
    → ``(teardown record, seen)``: ``seen["procs"]`` says whether the
    teardown had ended at each process reading, ``seen["tidy"]`` counts
    the moves."""
    from backend.session.tmux import tmux
    from backend.web.core import session_teardown as st

    rec = st.Teardown(
        title="nl-work", agent_tmux=tmux.to_mindflock_tmux_name("nl-work")
    )
    monkeypatch.setitem(st.ENDING, rec.agent_tmux, rec)
    seen = {"procs": [], "tidy": 0}

    def procs(path):
        ended = rec.finished.is_set()
        seen["procs"].append(ended)
        return left_running if ended else SHELL

    usage = type(
        "U",
        (),
        {
            "in_use": {},
            "procs": staticmethod(procs),
            "live_titles": set(),
            "folders": {},
        },
    )()
    monkeypatch.setattr(wgd, "build_usage", lambda *a, **k: usage)
    monkeypatch.setattr(kw, "_refusal", _REAL_REFUSAL)
    monkeypatch.setattr(kw, "_find", lambda i, srv=None: world["entry"])

    def tidy(e, usage, srv=None, drop_ignored=False, *, person=False):
        seen["tidy"] += 1
        return {"ok": True, "path": str(world["wt"]), "bytes": 7}

    monkeypatch.setattr(ft, "tidy", tidy)
    return rec, seen


def _end_later(rec, after=0.3):
    import threading

    from backend.web.core import session_teardown as st

    def end():
        time.sleep(after)
        st.ENDING.pop(rec.agent_tmux, None)
        rec.finished.set()

    t = threading.Thread(target=end, daemon=True)
    t.start()
    return t


def test_put_away_straight_after_close_waits_for_the_close_then_goes(
    world, monkeypatch
):
    """Before the wait, a Put away pressed while the Close was still
    stopping the agent was refused: "A program is still running in it:
    process … (zsh)" (the Close's own shell)."""
    rec, seen = _closing_world(monkeypatch, world)
    t = _end_later(rec)
    r = kw.put_away("rc1")
    t.join()
    assert r == {"ok": True, "folder": str(world["wt"]), "bytes": 7}, r
    assert seen["procs"] and all(seen["procs"]), seen
    assert seen["tidy"] == 1


def test_a_program_the_person_left_running_still_refuses_after_the_close(
    world, monkeypatch
):
    left = "process 42 (npm run dev) is running in it"
    rec, seen = _closing_world(monkeypatch, world, left_running=left)
    t = _end_later(rec)
    r = kw.put_away("rc1")
    t.join()
    assert r == {"ok": False, "error": "A program is still running in it: %s." % left}
    assert seen["tidy"] == 0


def test_a_close_that_does_not_end_in_time_refuses_in_its_own_words(world, monkeypatch):
    monkeypatch.setattr(kw, "CLOSE_WAIT_S", 0.2)
    rec, seen = _closing_world(monkeypatch, world)
    r = kw.put_away("rc1")
    assert r == {"ok": False, "error": kw.K_STILL_CLOSING}
    assert "program" not in r["error"]
    assert seen == {"procs": [], "tidy": 0}
    assert (world["wt"] / "a.txt").exists()


def test_with_no_close_pending_put_away_judges_at_once(world, monkeypatch):
    from backend.web.core import session_teardown as st

    rec, seen = _closing_world(monkeypatch, world, left_running="")
    st.ENDING.pop(rec.agent_tmux, None)
    rec.finished.set()
    monkeypatch.setattr(
        st, "wait", lambda *a, **k: pytest.fail("waited with nothing pending")
    )
    assert kw.put_away("rc1")["ok"]


def test_the_route_the_cli_and_recently_closed_press_waits_too(world, monkeypatch):
    """``mindflock put-away`` and Recently closed's Put away both POST
    /api/kept-work/{id}/put-away: the route answers only once the Close has
    ended, with the move done."""
    from fastapi.testclient import TestClient

    from backend.web import server

    rec, seen = _closing_world(monkeypatch, world)
    t = _end_later(rec)
    with TestClient(server.app) as c:
        resp = c.post("/api/kept-work/rc1/put-away", json={})
    t.join()
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] and seen["tidy"] == 1
    assert seen["procs"] and all(seen["procs"])


def _dying(monkeypatch, rec, pids, seen, exits_after=None):
    """The Close's panes, read before the kill, hold ``pids``; each stays
    running until ``exits_after`` seconds after the teardown ends (None:
    never). The process reading names each one still running."""
    from backend.web.core import session_reap

    ended_at = {}

    def alive():
        if not rec.finished.is_set():
            return list(pids)
        ended_at.setdefault("t", time.monotonic())
        if exits_after is not None and time.monotonic() - ended_at["t"] >= exits_after:
            return []
        return list(pids)

    monkeypatch.setattr(
        session_reap, "find", lambda caps, **k: [(p, 1.0) for p in alive()]
    )
    monkeypatch.setattr(session_reap, "left_running", lambda: [])

    def procs(path):
        now = alive()
        seen["procs"].append(not now)
        return "process %d (zsh) is running in it" % now[0] if now else ""

    usage = wgd.build_usage()
    usage.procs = staticmethod(procs)
    monkeypatch.setattr(wgd, "build_usage", lambda *a, **k: usage)


def test_put_away_also_waits_for_the_closes_shell_to_finish_exiting(world, monkeypatch):
    """Seen live: the teardown had ended, yet the shell its hangup reached
    was still exiting, and Put away said "A program is still running in it:
    process … (bash)"; a moment later it went."""
    rec, seen = _closing_world(monkeypatch, world)
    rec.panes = {"shell": {"boot": "b", "tree": [{"pid": 41, "start": 1.0}]}}
    _dying(monkeypatch, rec, [41], seen, exits_after=0.5)
    t = _end_later(rec, after=0.1)
    r = kw.put_away("rc1")
    t.join()
    assert r["ok"], r
    assert seen["procs"] and all(seen["procs"]), seen


def test_a_shell_tab_job_of_the_persons_is_not_waited_for(world, monkeypatch):
    rec, seen = _closing_world(monkeypatch, world)
    rec.panes = {
        "shell": {"boot": "b", "tree": [{"pid": 43, "start": 1.0}], "jobs": [43]}
    }
    _dying(monkeypatch, rec, [43], seen, exits_after=None)
    t = _end_later(rec, after=0.1)
    t0 = time.monotonic()
    r = kw.put_away("rc1")
    t.join()
    assert time.monotonic() - t0 < kw.GONE_WAIT_S
    assert r == {
        "ok": False,
        "error": "A program is still running in it: process 43 (zsh) is running in it.",
    }
    assert seen["tidy"] == 0


def test_what_the_close_stopped_but_will_not_go_is_named_after_the_wait(
    world, monkeypatch
):
    monkeypatch.setattr(kw, "GONE_WAIT_S", 0.3)
    rec, seen = _closing_world(monkeypatch, world)
    rec.panes = {"agent": {"boot": "b", "tree": [{"pid": 44, "start": 1.0}]}}
    _dying(monkeypatch, rec, [44], seen, exits_after=None)
    t = _end_later(rec, after=0.1)
    r = kw.put_away("rc1")
    t.join()
    assert "process 44 (zsh)" in r["error"] and seen["tidy"] == 0


def test_a_press_is_judged_on_the_processes_running_now(world, monkeypatch):
    """Seen live, with no Close pending any more: ``mindflock put-away``
    read Recently closed first, which filled the few-seconds process cache
    while the Close's shell was still exiting; the press then read that
    cache and refused "A program is still running in it: process … (bash)".
    A press reads the processes again, now."""
    stale = type("P", (), {"using": staticmethod(lambda path: SHELL)})()
    now = type("P", (), {"using": staticmethod(lambda path: "")})()
    usage = type(
        "U",
        (),
        {
            "in_use": {},
            "procs": staticmethod(stale.using),
            "proc_index": stale,
            "refresh_procs": staticmethod(lambda: now),
            "procs_at": time.monotonic(),
            "live_titles": set(),
            "folders": {},
        },
    )()
    monkeypatch.setattr(wgd, "build_usage", lambda *a, **k: usage)
    assert _REAL_REFUSAL(world["entry"]) == ""
    now.using = staticmethod(lambda path: "process 42 (npm run dev) is running in it")
    assert _REAL_REFUSAL(world["entry"]) == (
        "A program is still running in it: process 42 (npm run dev) is running in it."
    )
