"""Judge 8 of the leftover cleanup (brief w166), at 5e6e70780.

Each test is one fault, written so that it FAILS on that commit and passes
once the fault is fixed. Throwaway repositories and a scratch MindFlock home
only (the ``env`` fixture of test_finished_tidy); nothing reaches tmux.
"""

from __future__ import annotations

import inspect
import os
import stat

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import (  # noqa: F401
    closed,
    commit,
    env,
    git,
    ignore,
    stored,
    usage,
    write,
)


class _Free:
    """A process reading that finds nothing in any folder."""

    blind = False

    def using(self, p):
        return ""


def _in_away() -> bool:
    return any(f.function == "away" for f in inspect.stack())


# ---------------------------------------------------------------- 1


def test_a_file_written_during_the_last_process_read_is_not_deleted(env):
    """The pressed Remove (and the auto pass) compares the ignored files one
    last time in may_go, then removals.away reads the processes AGAIN (on a
    Mac one ``lsof`` of every process: seconds) and only then runs ``git
    worktree remove``, which deletes ignored files without asking. A file
    git ignores that is written during that read (an ``.env.local`` saved
    from an editor whose working folder is elsewhere) is deleted."""
    ignore(env, ".env*")
    entry, path = closed(env, "w1")
    late = os.path.join(path, ".env.local")

    def read_procs():
        if _in_away():  # the process read inside removals.away
            write(late, "SECRET=only-here\n")
        return _Free()

    u = usage(env)
    u.refresh_procs = read_procs
    u.procs_at = 0.0
    ft.tidy(entry, u)
    assert os.path.exists(late), (
        "an ignored file written while away() read the processes was "
        "deleted by git worktree remove"
    )


# ---------------------------------------------------------------- 2


def test_a_new_file_in_a_node_modules_git_tracks_is_not_called_rebuildable(env):
    """``node_modules`` is rebuildable by its NAME only. A repository that
    keeps a patched package in git (``git add -f node_modules/...``) and
    ignores the rest: a new file an agent or person adds next to the tracked
    ones is ignored, so ``git status`` is clean, the list says "Nothing to
    lose" and Remove deletes the only copy."""
    repo = env["repo"]
    with open(os.path.join(repo, ".gitignore"), "w") as f:
        f.write("node_modules/\n")
    git(repo, "add", ".gitignore")
    write(os.path.join(repo, "node_modules", "pkg", "index.js"), "patched\n")
    git(repo, "add", "-f", "node_modules/pkg/index.js")
    git(repo, "commit", "-q", "-m", "vendor a patched pkg")
    entry, path = closed(env, "w1")
    mine = os.path.join(path, "node_modules", "pkg", "fix-for-ios.js")
    write(mine, "the person's fix, nowhere else\n")
    assert git(path, "status", "--porcelain") == ""  # git calls it clean
    ft.tidy(entry, usage(env))
    assert os.path.exists(
        mine
    ), "a file next to tracked files in node_modules was taken as rebuildable"


# ---------------------------------------------------------------- 3


def _stuck_node_modules(env, path):
    """A node_modules a container or ``sudo npm install`` made (root-owned):
    rebuildable, so the check lets the folder go, but the user can't delete
    inside it. Simulated by a folder without write permission."""
    ignore(env, "node_modules/")
    inner = os.path.join(path, "node_modules", "left-pad")
    write(os.path.join(inner, "index.js"), "x")
    os.chmod(inner, stat.S_IRUSR | stat.S_IXUSR)
    return inner


def test_a_removal_git_stops_half_way_loses_no_commit(env):
    """``git worktree remove`` deletes the tree entry by entry, stops at the
    first it can't delete, and STILL deletes git's own record of the
    worktree (its HEAD and reflog under .git/worktrees/<name>). The tidy then
    says "git kept it" and drops the pin it wrote for the detached HEAD
    (``_drop_new_pin``): the commits made on that HEAD, which no branch has,
    are held by nothing any more. A pressed Remove loses them."""
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    own = commit(path, "detached-work.txt", "made on a detached HEAD\n")
    inner = _stuck_node_modules(env, path)
    try:
        r = ft.tidy(entry, usage(env))
    finally:
        os.chmod(inner, stat.S_IRWXU)
    assert not r["ok"], r
    holders = git(env["repo"], "for-each-ref", "--contains", own)
    listed = git(env["repo"], "worktree", "list", "--porcelain")
    assert holders or own in listed, (
        "after a removal git stopped half way (%s), commit %s is on no ref and "
        "in no worktree's HEAD" % (r["why"], own[:9])
    )


def test_a_removal_git_stops_half_way_is_not_said_kept_as_it_was(env):
    """Rewritten for today (round 20, the lead's ruling: no red test by a
    premise that no longer holds). The premise was a ``git worktree
    remove`` that deletes entry by entry and stops half way at a folder it
    can't delete in. A removal is one rename into the holding folder now, so
    it can't stop half way; and the automatic tidy doesn't take a folder
    holding something the person could never free: it refuses first, says
    why, and the folder stays whole, every tracked file in place, nothing
    marked as taken (Reopen opens it as it was, never a gutted folder)."""
    from backend.web.core import holding

    entry, path = closed(env, "w1")
    for i in range(5):
        commit(path, "a%d.txt" % i, "tracked %d\n" % i)
    inner = _stuck_node_modules(env, path)
    try:
        r = ft.tidy(entry, usage(env))
    finally:
        held = holding.find(path)
        if held:
            inner = os.path.join(held["folder"], "node_modules", "left-pad")
        os.chmod(inner, stat.S_IRWXU)
    assert not r["ok"] and "node_modules/left-pad" in r["why"], r
    assert held is None, held
    for n in ("a0.txt", "a1.txt", "a2.txt", "a3.txt", "a4.txt", "w1.txt"):
        assert os.path.isfile(os.path.join(path, n)), n
    assert git(path, "rev-parse", "--is-inside-work-tree") == "true"
    assert not stored("w1-1").get(ft.MARK)


# ---------------------------------------------------------------- 4


def test_the_default_pass_drops_no_pin_that_alone_holds_a_commit(env, monkeypatch):
    """A Remove on a detached HEAD pins it, marks the entry "going" and is
    killed before the removal (the server stopped). The person then uses
    the folder again: ``git checkout`` of its branch. With the DEFAULT
    settings and no press, tidy_pass settles the stale mark
    (``finish=False``): the folder isn't cut, so the mark is taken back and
    ``_drop_new_pin`` deletes the pin, the only ref that held the detached
    commit (only the folder's reflog names it now, until git expires it)."""
    from backend.web.core import finished_tidy_driver as ftd

    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "--detach")
    own = commit(path, "detached-work.txt", "made on a detached HEAD\n")

    def killed(p):
        raise RuntimeError("the server was stopped here")

    monkeypatch.setattr(ft, "_before_remove", killed)
    ft.tidy(entry, usage(env))
    monkeypatch.setattr(ft, "_before_remove", None)
    mark = stored("w1-1").get(ft.MARK) or {}
    assert mark.get("state") == "going" and mark.get("ref"), mark
    assert git(env["repo"], "for-each-ref", "--contains", own)  # the pin holds it

    git(path, "checkout", "-q", "u/w1")  # the person reuses the folder
    assert ftd.raw_mode() == ""  # the default
    ftd.tidy_pass(None)
    assert git(env["repo"], "for-each-ref", "--contains", own), (
        "with the default settings and no press, the pin that alone held "
        "commit %s was deleted" % own[:9]
    )


# ---------------------------------------------------------------- 5


def test_an_install_switched_to_off_still_lists_what_a_pressed_close_left(
    env, monkeypatch
):
    """switch_once writes ``off`` over a 0.24 ``auto``, and says blank and off
    now act alike. They don't: ``_reap_marked`` returns at once on ``off``,
    before it lists anything, so on the switched install a pressed Close
    neither ends the agent's leftovers (as the default does) nor lists them
    under Programs still running. The owner who chose the MOST cleanup gets
    the least, and the junk is not even shown."""
    from backend.config.settings import load_settings, update_settings
    from backend.web.core import session_reap, session_teardown as st
    from backend.web.core import tidy_default

    update_settings(cleanup={"mode": "auto"})  # chosen in 0.24
    rec = tidy_default.switch_once()
    assert rec and rec["switched"] and load_settings().cleanup.mode == "off"

    me = os.getpid()
    seen = []
    monkeypatch.setattr(session_reap, "find", lambda caps, since=0: [(me, 1.0)])
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    monkeypatch.setattr(session_reap, "note_left", lambda t, f, rows: seen.extend(rows))
    monkeypatch.setattr(
        session_reap, "end", lambda procs, *a, **k: seen.extend(procs) or []
    )
    cap = {"tree": [{"pid": me, "exe": "/bin/sleep"}]}
    pressed = st.Teardown(
        id="y", title="w", worktree="/f", panes={"agent": cap}, pressed=True
    )
    st._reap_marked(pressed, "agent")
    assert seen, (
        "on an install switched to off, a pressed close neither ended nor "
        "listed what its agent left running"
    )


# ---------------------------------------------------------------- 6


def test_put_it_away_stopped_half_way_by_git_keeps_the_pin_of_the_work(env):
    """Rewritten for today (round 20, the lead's ruling). The premise was
    Put it away's ``git worktree remove --force`` stopping half way, the
    work files it reached deleted. Put it away is one rename into the
    holding folder now: the same folder, with the same root-owned
    node_modules, moves whole, and every uncommitted file and the
    ``.env.local`` are in the held folder byte for byte (Put back brings
    them back as they were)."""
    from backend.web.core import holding

    ignore(env, ".env*")
    entry, path = closed(env, "w1")
    work = {"w1.txt": "an uncommitted edit\n"}
    for i in range(8):
        work["new-%d.txt" % i] = "new file %d, never committed\n" % i
    work[".env.local"] = "TOKEN=only-here\n"
    for rel, text in work.items():
        write(os.path.join(path, rel), text)
    inner = _stuck_node_modules(env, path)
    try:
        r = ft.tidy(entry, usage(env), person=True)
    finally:
        held = holding.find(path)
        if held:
            inner = os.path.join(held["folder"], "node_modules", "left-pad")
        os.chmod(inner, stat.S_IRWXU)
    assert r["ok"], r
    assert held and not os.path.exists(path), (r, held)

    def there(rel):
        p = os.path.join(held["folder"], rel)
        return os.path.isfile(p) and open(p).read() == work[rel]

    lost = sorted(rel for rel in work if not there(rel))
    assert not lost, "Put it away moved the folder but %s are not as they were" % lost


# ------------------------------------------------- listed: wrong words


def test_the_process_reading_that_skips_other_users_is_not_called_complete(
    monkeypatch, tmp_path
):
    """The Mac's reading is ``lsof -u <my uid>``: a program another user
    runs in the folder (``sudo npm install``, a container's process writing
    into a bind mount) is never read, yet the reading is complete, not
    blind, and the folder reads as "no program runs in it". The "cannot
    tell" rule says can tell."""
    import subprocess

    from backend.web.core import disk_ledger as dl

    calls = []

    def fake_run(argv, **kw):
        calls.append(list(argv))
        out = "p4242\ncpython\nfcwd\nn/\n" if "-F" in argv else ""
        return subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(dl, "_ps_args", lambda pids: {p: "" for p in pids})
    procs = dl.Procs.scan_lsof(skip=(), lsof="/usr/sbin/lsof")
    only_mine = any("-u" in c for c in calls)
    assert procs.using(str(tmp_path)) == ""  # read as: no program in it
    assert procs.blind or not only_mine, (
        "a reading of this user's processes only is taken as one of every "
        "process: another user's program in the folder reads as none"
    )


def test_the_finished_status_names_the_default_mode_it_has(env):
    """GET /api/cleanup/finished says ``mode: "ask"`` for an install that never
    chose (``raw_mode() or "ask"``); the default is now ``off``."""
    from backend.web.core import finished_tidy_driver as ftd

    assert ftd.raw_mode() == ""
    assert ftd.status(None)["mode"] == "off"
