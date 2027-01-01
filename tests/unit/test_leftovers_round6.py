"""Round 6 of the leftover cleanup: the families around judge 6's four
faults (tests/unit/test_judge_leftovers6.py) and its notes.

* A tidy stopped between its "going" mark and its removal is settled by
  the next pass (finished through may_go, asked again, or its mark taken
  back) and is never called tidied while its folder stands.
* A Put it away stopped there stays the person's: listed in Left over,
  Put it away again and Reopen both work from it, nothing orphaned.
* A process reading that was cut or failed can't tell (both readers).
* A Pass is frozen and short-lived.

Scratch homes and repositories only (judge 6's fixture).
"""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import disk_ledger as dl
from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import removals
from backend.web.core import worktree_gc as gc
from tests.unit.test_judge_leftovers6 import (  # noqa: F401 — home: a fixture
    Killed,
    closed,
    git,
    home,
    no_programs,
    stored,
)
from tests import short_tmp


def _kill_before_removal(monkeypatch, entry, *, person=False):
    def die(p):
        raise Killed()

    monkeypatch.setattr(ft, "_before_remove", die)
    with pytest.raises(Killed):
        ft.tidy(entry, no_programs(), person=person)
    monkeypatch.setattr(ft, "_before_remove", None)


def _pins(repo):
    return git(repo, "for-each-ref", "--format=%(refname)", ft.REF_PREFIX).split()


# ---------------------------------------------------------------- settle


def test_a_clean_folder_whose_tidy_died_is_finished_by_the_next_pass(home, monkeypatch):
    entry, path = closed(home, "s1")
    _kill_before_removal(monkeypatch, entry)
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    assert res["settled"] == {"s1-1": "finished"}, res
    assert not os.path.exists(path)
    assert ft.tidied(stored("s1-1"))["state"] == "held"  # 1.0: moved whole
    assert ft.bring_back(stored("s1-1"))  # and Reopen puts it back
    assert open(os.path.join(path, "s1.txt")).read() == "work of s1\n"


def test_a_folder_changed_since_its_tidy_died_gets_its_mark_back(home, monkeypatch):
    """Asked again, fresh: a file written since the kill keeps the folder,
    and the mark is taken back (never "tidied" while it stands)."""
    entry, path = closed(home, "s2")
    _kill_before_removal(monkeypatch, entry)
    with open(os.path.join(path, "new.txt"), "w") as f:
        f.write("written after the kill\n")
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    assert res["settled"] == {"s2-1": "back"}, res
    assert ft.tidied(stored("s2-1")) is None
    assert open(os.path.join(path, "new.txt")).read() == "written after the kill\n"


def test_a_removal_cut_half_way_by_an_older_version_stays_as_it_is(home, monkeypatch):
    """An older version killed inside git's removal: some tracked files
    gone. 1.0 writes nothing over a folder and deletes nothing in it: the
    mark is taken back and the folder stays as it is (git still has the
    file; nothing is lost, and the person decides)."""
    entry, path = closed(home, "s3")
    _kill_before_removal(monkeypatch, entry)
    os.remove(os.path.join(path, "README"))
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    assert res["settled"] == {"s3-1": "back"}, res
    assert os.path.isdir(path) and ft.tidied(stored("s3-1")) is None
    assert git(path, "show", "HEAD:README")


def test_with_cleanup_off_a_dead_tidy_only_gets_its_mark_back(home, monkeypatch):
    entry, path = closed(home, "s4")
    _kill_before_removal(monkeypatch, entry)
    done = ft.settle(rc._load_recently_closed(), None, finish=False)
    assert done == {"s4-1": "back"}
    assert os.path.isdir(path) and ft.tidied(stored("s4-1")) is None


def test_a_mark_whose_folder_went_says_gone(home, monkeypatch):
    """Killed after git's removal and before the mark said so."""
    entry, path = closed(home, "s5")
    _kill_before_removal(monkeypatch, entry)
    git(home["repo"], "worktree", "remove", path)
    assert ft.settle(rc._load_recently_closed(), no_programs()) == {"s5-1": "gone"}
    assert ft.tidied(stored("s5-1"))["state"] == "gone"


def test_recently_closed_never_says_tidied_while_the_folder_stands(home, monkeypatch):
    entry, path = closed(home, "s6")
    _kill_before_removal(monkeypatch, entry)
    e = stored("s6-1")
    assert ft.tidied(e) and ft.half_away(e)


# ------------------------------------------------------ the person's door


def _with_edit(home, name):
    entry, path = closed(home, name)
    with open(os.path.join(path, name + ".txt"), "w") as f:
        f.write("an edit nobody committed\n")
    with open(os.path.join(path, ".env.local"), "w") as f:
        f.write("SECRET=1\n")
    git(path, "check-ignore", "-q", ".env.local", check=False)
    return entry, path


def test_a_put_away_that_died_is_taken_back_with_nothing_orphaned(home, monkeypatch):
    entry, path = _with_edit(home, "p1")
    _kill_before_removal(monkeypatch, entry, person=True)
    # 1.0: Put it away pins only as it moves; killed before, nothing to orphan.
    res = ft.pass_once(rc._load_recently_closed(), no_programs())
    assert res["settled"] == {"p1-1": "back"}, res
    assert ft.tidied(stored("p1-1")) is None
    assert not _pins(home["repo"]), "the dead Put it away's pin is left behind"
    assert open(os.path.join(path, "p1.txt")).read() == "an edit nobody committed\n"


def test_put_it_away_again_works_from_a_put_away_that_died(home, monkeypatch):
    from backend.web.core import kept_work

    entry, path = _with_edit(home, "p2")
    _kill_before_removal(monkeypatch, entry, person=True)
    monkeypatch.setattr(kept_work, "_cache", {"at": 0.0, "items": []})
    monkeypatch.setattr(
        "backend.web.core.worktree_gc_driver.build_usage", lambda *a, **k: no_programs()
    )
    r = kept_work.put_away("p2-1")
    assert r.get("ok"), r
    assert not os.path.exists(path)
    all_pins = git(
        home["repo"], "for-each-ref", "--format=%(refname)", "refs/mindflock/"
    ).split()
    assert len(all_pins) == 1, "a second pin beside the first: %s" % all_pins
    assert ft.bring_back(stored("p2-1"))
    assert open(os.path.join(path, "p2.txt")).read() == "an edit nobody committed\n"


def test_reopen_works_from_a_put_away_that_died(home, monkeypatch):
    entry, path = _with_edit(home, "p3")
    _kill_before_removal(monkeypatch, entry, person=True)
    ft.bring_back(stored("p3-1"))
    assert open(os.path.join(path, "p3.txt")).read() == "an edit nobody committed\n"


# ------------------------------------------------------- a cut reading


def _fake_proc(root, pid, cwd, nfds, last):
    base = os.path.join(root, str(pid))
    os.makedirs(os.path.join(base, "fd"))
    with open(os.path.join(base, "comm"), "w") as f:
        f.write("indexer\n")
    os.symlink(cwd, os.path.join(base, "cwd"))
    for i in range(nfds - 1):
        os.symlink(
            short_tmp.path("j6-other", "f%d" % i), os.path.join(base, "fd", "%05d" % i)
        )
    os.symlink(last, os.path.join(base, "fd", "99999"))  # read last


def test_the_proc_reader_says_cant_tell_past_its_cap(home, tmp_path):
    _entry, path = closed(home, "c1")
    root = str(tmp_path / "proc")
    # More files open than are read, none of the read ones in the folder:
    # the one past the cap may be there.
    _fake_proc(
        root, 4242, short_tmp.root(), dl.FDS_MAX + 1, short_tmp.path("j6-other", "last")
    )
    procs = dl.Procs.scan(proc_root=root)
    why = procs.using(path)
    assert dl.cant_tell(why) and "4242" in why and "more than" in why, why
    u = gc.Usage()
    u.proc_index, u.procs = procs, procs.using
    assert not isinstance(ft.may_go(path, u), removals.Pass)


def test_the_proc_reader_under_its_cap_reads_nothing_here(home, tmp_path):
    _entry, path = closed(home, "c2")
    root = str(tmp_path / "proc")
    _fake_proc(root, 4243, short_tmp.root(), 10, short_tmp.path("elsewhere"))
    assert dl.Procs.scan(proc_root=root).using(path) == ""


def test_an_lsof_that_fails_part_way_cant_tell(tmp_path):
    """lsof's 1: something couldn't be read, and it doesn't say which."""
    fake = tmp_path / "lsof"
    fake.write_text(
        "#!/bin/sh\nprintf 'p1\\ncx\\nfcwd\\nn%s\\n'\nexit 1\n" % short_tmp.root()
    )
    fake.chmod(0o755)
    assert dl.Procs.scan_lsof(lsof=str(fake)).blind


def test_lsof_permission_denied_on_a_file_cant_tell(tmp_path):
    fake = tmp_path / "lsof"
    fake.write_text(
        "#!/bin/sh\nprintf 'p7\\ncx\\nfcwd\\nn%s\\nf3\\n"
        "n%s (stat: Permission denied)\\n'\n" % (short_tmp.root(), short_tmp.path("x"))
    )
    fake.chmod(0o755)
    procs = dl.Procs.scan_lsof(lsof=str(fake))
    assert dl.cant_tell(procs.using(short_tmp.path("somewhere-else"))), procs.procs


# ---------------------------------------------------------- the pass


def test_a_pass_is_frozen(home):
    _entry, path = closed(home, "k1")
    ok = ft.may_go(path, no_programs())
    assert isinstance(ok, removals.Pass), ok
    for name in ("path", "repo", "_granted"):
        with pytest.raises(AttributeError):
            setattr(ok, name, "/")
    import copy

    with pytest.raises(TypeError):
        copy.copy(ok)
    assert os.path.isdir(path)


def test_a_pass_expires_and_works_once(home, monkeypatch):
    _entry, path = closed(home, "k2")
    ok = ft.may_go(path, no_programs())
    real = time.monotonic
    monkeypatch.setattr(
        removals.time, "monotonic", lambda: real() + removals.PASS_TTL_S + 1
    )
    assert "too old" in removals.away(ok, "a test")
    assert os.path.isdir(path)
    monkeypatch.setattr(removals.time, "monotonic", real)
    ok = ft.may_go(path, no_programs())
    assert removals.away(ok, "a test") == ""
    assert "used already" in removals.away(ok, "a test")
