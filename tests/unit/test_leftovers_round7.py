"""Round 7 of the leftover cleanup: the families around judge 7's seven
faults (tests/unit/test_judge_leftovers7.py). The stance: wherever the
code can't PROVE nothing is lost or nothing runs, the folder stays and the
reason says why.

* git's "clean" is no proof under a filter or a line-ending rule: by
  itself such a folder stays (check, may_go); Put it away pins the bytes
  as they are on disk, and Reopen gives them back.
* What stands in a folder whose Put it away stopped before its removal is
  the person's: Reopen and the pass keep it, the pin's older copies go
  aside with a note that says they are older.
* A program's arguments are read on both readers (relative ones too).
* The reading that grants a removal is taken then; away() reads again.
* settle changes nothing in a folder but what the mark says MindFlock's
  own removal took; with cleanup off, nothing at all.
* An editor, a pager or a multiplexer is never ended by a reap.

Scratch homes and repositories only (judge 7's fixture); the only
processes signalled are ones this file started.
"""

from __future__ import annotations

import os
import shutil
import time

import pytest

from backend.web.core import disk_ledger as dl
from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import removals
from backend.web.core import session_reap
from backend.web.core import worktree_gc as gc
from tests.unit.test_judge_leftovers7 import (  # noqa: F401 — home: a fixture
    closed,
    commit,
    git,
    home,
    no_programs,
    read,
    stop_before_removal,
    stored,
    write,
)


def _left_notes():
    out = []
    for dirpath, _dirs, files in os.walk(os.path.join(gc.kept_root(), ft.LEFT_SUBDIR)):
        if "README.txt" in files:
            out.append((dirpath, read(os.path.join(dirpath, "README.txt"))))
    return out


def _filtered(home):
    repo = home["repo"]
    git(repo, "config", "filter.strip.clean", "sed -e /OUTPUT/d")
    git(repo, "config", "filter.strip.smudge", "cat")
    commit(repo, ".gitattributes", "*.ipynb filter=strip\n")
    commit(repo, "nb.ipynb", "cell: train()\n")


# ------------------------------------------------------- 1. filters, line ends


def test_may_go_keeps_a_folder_under_a_filter(home):
    """Disk cleanup's door (may_go) asks the same as the tidy."""
    _filtered(home)
    _entry, path = closed(home, "m1")
    why = ft.may_go(path, no_programs())
    assert not isinstance(why, removals.Pass) and "filter" in why, why


def test_bytes_a_line_ending_rule_changes_keep_the_folder(home):
    """``eol=crlf``: git keeps LF and checks out CRLF. A file written with LF
    is clean to git, yet its bytes are not what git would check out."""
    repo = home["repo"]
    commit(repo, ".gitattributes", "*.txt text eol=crlf\n")
    entry, path = closed(home, "l1")
    with open(os.path.join(path, "l1.txt"), "wb") as f:
        f.write(b"work of l1\n")  # LF; a checkout writes CRLF
    git(path, "add", "l1.txt")
    assert git(path, "status", "--porcelain") == ""
    res = ft.tidy(entry, no_programs())
    assert not res["ok"] and os.path.isdir(path), res
    assert "check out" in res["why"], res


def test_a_clean_folder_under_no_filter_still_goes(home):
    entry, path = closed(home, "n1")
    res = ft.tidy(entry, no_programs())
    assert res["ok"] and not os.path.exists(path), res


def test_put_it_away_pins_the_bytes_a_filter_hides_and_reopen_gives_them_back(home):
    _filtered(home)
    entry, path = closed(home, "f2")
    nb = os.path.join(path, "nb.ipynb")
    with open(nb, "a") as f:
        f.write("OUTPUT: accuracy 0.93\n")
    git(path, "add", "nb.ipynb")
    assert git(path, "status", "--porcelain") == ""
    res = ft.tidy(entry, no_programs(), person=True)
    assert res["ok"] and not os.path.exists(path), res
    # 1.0: the folder moved whole, the bytes on disk with it.
    from backend.web.core import holding

    rec = holding.read(ft.tidied(stored("f2-1"))["held"])
    assert "OUTPUT: accuracy 0.93" in read(os.path.join(rec["folder"], "nb.ipynb"))
    assert ft.bring_back(stored("f2-1"), prepare=False)
    assert "OUTPUT: accuracy 0.93" in read(nb)


# ------------------------------------- 2. the person's folder wins on Reopen


def test_reopen_without_a_pass_keeps_the_newer_text_and_sets_the_older_aside(
    home, monkeypatch
):
    entry, path = closed(home, "w1")
    work = os.path.join(path, "w1.txt")
    write(work, "first draft\n")
    stop_before_removal(monkeypatch, entry, person=True)
    write(work, "second draft\n")

    ft.bring_back(stored("w1-1"), prepare=False)

    # 1.0: Put it away is one rename, so a folder it stopped before moving
    # was never touched: there is no older copy to set aside, and no pin.
    assert read(work) == "second draft\n"
    assert _left_notes() == []
    assert not ft.tidied(stored("w1-1"))
    assert (
        git(home["repo"], "for-each-ref", "refs/mindflock/") == ""
    )  # nothing orphaned


def test_the_pass_keeps_the_newer_text_and_sets_the_older_aside(home, monkeypatch):
    entry, path = closed(home, "w2")
    work = os.path.join(path, "w2.txt")
    write(work, "first draft\n")
    stop_before_removal(monkeypatch, entry, person=True)
    write(work, "second draft\n")
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    assert res["settled"] == {"w2-1": "back"}, res
    assert read(work) == "second draft\n" and not ft.tidied(stored("w2-1"))
    assert _left_notes() == []  # 1.0: nothing older exists to set aside


def test_cleanup_off_leaves_a_worked_on_put_away_as_it_is(home, monkeypatch):
    entry, path = closed(home, "w3")
    work = os.path.join(path, "w3.txt")
    write(work, "first draft\n")
    stop_before_removal(monkeypatch, entry, person=True)
    write(work, "second draft\n")
    # 1.0: its mark is taken back, and that is all: no file is touched.
    assert ft.settle(rc._load_recently_closed(), None, finish=False) == {"w3-1": "back"}
    assert read(work) == "second draft\n" and _left_notes() == []
    assert not ft.tidied(stored("w3-1"))  # the person's folder, as it is


# 1.0: "a Put it away cut once its removal began" can't happen any more: the
# removal is one rename (tests/unit/test_holding.py, the traced runs).


# --------------------------------------------- 3. arguments, on both readers


def test_a_relative_argument_is_read_from_the_programs_folder():
    assert "/a/b/x/notes.txt" in dl._arg_paths("../x/notes.txt", "/a/b/c")
    assert "/a/b/c" in dl._arg_paths(".", "/a/b/c")
    assert dl._arg_paths("--flag", "/a") == []


def test_an_argument_line_naming_the_folder_never_holds_it(tmp_path):
    """Judge 19, B1: only a working folder or an open file makes a folder in
    use; a name in an argument line (``refs``) never does. (Leftovers, next:
    an editor's arguments are read as files it edits, ``edits``, when the
    processes are read: tests/unit/test_leftovers_next.py.)"""
    w = tmp_path / "my folder" / "w"
    w.mkdir(parents=True)
    (tmp_path / "my folder" / "w2").mkdir()
    real = os.path.realpath(str(w))
    p = dl.Procs(
        [
            {
                "pid": 7,
                "comm": "nano",
                "cwd": "/elsewhere",
                "files": [],
                "refs": [],
                "env": {},
                "argline": "nano %s/notes.txt" % real,
            }
        ]
    )
    assert p.using(str(w)) == ""
    assert p.using(str(w) + "2") == ""


def test_arguments_that_cant_be_read_leave_only_an_editor_unable_to_tell(
    tmp_path, monkeypatch
):
    """Leftovers, next (1): ``ps`` failing threw lsof's whole reading away.
    Arguments only say whose a folder is, but an editor's are the files it
    edits: only a running editor can't tell now."""
    here, other = tmp_path / "here", tmp_path / "other"
    here.mkdir()
    other.mkdir()
    fake = tmp_path / "lsof"
    fake.write_text("#!/bin/sh\nprintf 'p424242\\ncsh\\nfcwd\\nn%s\\n'\n" % here)
    fake.chmod(0o755)
    monkeypatch.setattr(dl, "_ps_args", lambda pids: None)
    got = dl.Procs.scan_lsof(lsof=str(fake), skip=())
    assert got.blind == dl.OTHERS
    assert "is running in it" in got.using(str(here))
    assert got.using(str(other)) == ""
    fake.write_text("#!/bin/sh\nprintf 'p424242\\ncnano\\nfcwd\\nn/\\n'\n")
    why = dl.Procs.scan_lsof(lsof=str(fake), skip=()).using(str(other))
    assert dl.cant_tell(why) and why.endswith(dl.K_NO_ARGS), why


@pytest.mark.skipif(not shutil.which("ps"), reason="needs ps")
def test_ps_reads_this_process_and_drops_one_that_cant_exist():
    got = dl._ps_args([os.getpid(), 999991])
    assert got is not None and os.getpid() in got and 999991 not in got


# --------------------------------------- 4. no removal on an old reading


def test_disk_cleanups_usage_reads_again_now(home, monkeypatch):
    from backend.web.core import worktree_gc_driver as drv

    u = drv.build_usage(None, after_days=0)
    assert u.refresh_procs is drv.procs_now


def test_away_reads_once_more_before_it_removes(home):
    _entry, path = closed(home, "a1")
    calls = []
    u = gc.Usage()
    free, busy = dl.Procs([]), dl.Procs(
        [{"pid": 4242, "comm": "node", "cwd": path, "files": [], "refs": [], "env": {}}]
    )
    u.proc_index, u.procs, u.procs_at = free, free.using, time.monotonic()

    def again():
        calls.append(1)
        return free if len(calls) == 1 else busy  # it started after the grant

    u.refresh_procs = again
    ok = ft.may_go(path, u)
    assert isinstance(ok, removals.Pass) and len(calls) == 1
    err = removals.away(ok, "test")
    assert err and "process 4242" in err and os.path.isdir(path), err


def test_a_reading_that_fails_now_is_blind_not_the_older_one(home):
    _entry, path = closed(home, "a2")
    u = gc.Usage()
    free = dl.Procs([])
    u.proc_index, u.procs, u.procs_at = free, free.using, time.monotonic()

    def broken():
        raise OSError("no lsof")

    u.refresh_procs = broken
    why = ft.may_go(path, u)
    assert not isinstance(why, removals.Pass) and why == ft.K_BLIND, why


def test_a_usage_whose_reader_raises_cant_tell():
    u = gc.Usage()

    def boom(_p):
        raise RuntimeError("x")

    u.procs = boom
    assert u.using("/tmp/x") == dl.BLIND_WHY


# ------------------------------- 5. settle writes back only what it took


def test_cleanup_off_never_mends_a_cut_automatic_removal(home, monkeypatch):
    entry, path = closed(home, "k1")
    stop_before_removal(monkeypatch, entry)
    os.remove(os.path.join(path, "README"))
    # 1.0: its removal is one rename, so a missing file is not MindFlock's
    # doing: nothing is written back, the mark is taken back.
    assert ft.settle(rc._load_recently_closed(), None, finish=False) == {"k1-1": "back"}
    assert not os.path.exists(os.path.join(path, "README"))
    assert not ft.tidied(stored("k1-1"))


def test_the_pass_mends_a_cut_removal_and_its_env_then_finishes(home, monkeypatch):
    repo = home["repo"]
    commit(repo, ".gitignore", ".env\n")
    write(os.path.join(repo, ".env"), "API_KEY=from-main\n")
    entry, path = closed(home, "k2")
    shutil.copy2(os.path.join(repo, ".env"), os.path.join(path, ".env"))
    stop_before_removal(monkeypatch, entry)
    os.remove(os.path.join(path, ".env"))
    os.remove(os.path.join(path, "README"))
    seen = {}
    real = ft.may_go

    def look(p, usage=None, **kw):
        seen["readme"] = os.path.isfile(os.path.join(p, "README"))
        seen["env"] = os.path.isfile(os.path.join(p, ".env"))
        return real(p, usage, **kw)

    monkeypatch.setattr(ft, "may_go", look)
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    # 1.0: nothing is written into a folder that stands; asked as it is,
    # its missing tracked file keeps it, and its mark is taken back.
    assert res["settled"] == {"k2-1": "back"}, res
    assert seen == {"readme": False, "env": False}, seen


def test_a_file_the_mark_never_took_is_not_written_back(home, monkeypatch):
    """A mark with no ``took`` (an older install's Put it away) writes
    nothing back, though a tracked file is missing."""
    entry, path = closed(home, "k3")
    stop_before_removal(monkeypatch, entry)

    def no_took(items):
        for e in items:
            if e["id"] == "k3-1":
                e[ft.MARK].pop("took", None)
        return items

    rc.update(no_took)
    os.remove(os.path.join(path, "README"))
    ft.settle(rc._load_recently_closed(), no_programs())
    assert not os.path.exists(os.path.join(path, "README"))


def test_the_automatic_mark_says_what_its_removal_takes(home, monkeypatch):
    entry, _path = closed(home, "k4")
    stop_before_removal(monkeypatch, entry)
    mark = ft.tidied(stored("k4-1"))
    # 1.0: its removal takes nothing in place: it moves the folder whole.
    assert mark["moves"] is True and "took" not in mark


# -------------------------------- 6. editors, pagers, multiplexers: spared


@pytest.mark.parametrize(
    "exe",
    [
        "/usr/bin/vim.basic",
        "/Applications/Emacs.app/Contents/MacOS/Emacs-arm64-11",
        "/usr/bin/less",
        "/usr/bin/screen",
        "/opt/homebrew/bin/zellij",
        "/usr/bin/nano",
        "/usr/local/bin/hx",
    ],
)
def test_an_editor_pager_or_multiplexer_in_the_pane_is_left_running(monkeypatch, exe):
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    captured = {"tree": [{"pid": 910010, "start": 1000.0, "exe": exe}], "left": []}
    ok, left = session_reap.judge([(910010, 1000.0)], captured)
    assert ok == [] and "yours to close" in left[0]["why"], left


def test_any_other_program_in_the_pane_still_ends(monkeypatch):
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    captured = {"tree": [{"pid": 910011, "start": 1000.0, "exe": "/usr/bin/python3"}]}
    ok, _left = session_reap.judge([(910011, 1000.0)], captured)
    assert ok == [(910011, 1000.0)]


def test_a_sleeps_reap_spares_an_editor(monkeypatch):
    """sleep._reap asks never_ended: a program named vim is left. A real
    process (this one, never signalled: never_ended only decides) stands in,
    its program read as vim."""
    monkeypatch.setattr(session_reap, "_spared", lambda table: set())
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    monkeypatch.setattr(session_reap, "command", lambda pid: "vim")
    assert "yours to close" in session_reap.never_ended([os.getpid()], table=[]).get(
        os.getpid(), ""
    )
    monkeypatch.setattr(session_reap, "command", lambda pid: "python3")
    assert os.getpid() not in session_reap.never_ended([os.getpid()], table=[])


def test_slim_reads_the_programs_now_before_it_drops_a_rebuildable_folder(home):
    """slim's removal of node_modules asks the processes read NOW: a dev
    server started a moment ago, after the pass's reading, keeps it."""
    commit(home["repo"], ".gitignore", "node_modules/\n")
    entry, path = closed(home, "sl1")
    write(os.path.join(path, "node_modules", "dep", "index.js"), "x\n")
    write(os.path.join(path, "draft.txt"), "keeps the folder\n")
    u = gc.Usage()
    free = dl.Procs([])
    busy = dl.Procs(
        [{"pid": 4243, "comm": "node", "cwd": path, "files": [], "refs": [], "env": {}}]
    )
    u.proc_index, u.procs, u.procs_at = free, free.using, time.monotonic()
    u.refresh_procs = lambda: busy
    assert ft.slim(stored("sl1-1"), u) == 0
    assert os.path.isdir(os.path.join(path, "node_modules"))
    u.refresh_procs = lambda: free
    # 1.0: slim deletes nothing in place, even when nothing runs.
    assert ft.slim(stored("sl1-1"), u) == 0
    assert os.path.isdir(os.path.join(path, "node_modules"))
