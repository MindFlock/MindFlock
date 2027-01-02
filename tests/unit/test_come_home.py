"""A session that moved to another computer by bundle, brought back, lands in
its OWN project, on a NEW branch (``<branch>-back``), in a NEW folder beside
the one it left from (core.come_home; docs/devices.md "When it comes
back"). A return changes nothing that exists.

Every case runs real git on both sides of the trip: the session's worktree
here (under MindFlock's worktrees folder), the bundle export
(core.session_bundle) and its unpack in a stand-in for the other computer's
inbox, work done there, the bundle back and its unpack, then
core.come_home. EVERY return here is checked against a fingerprint of the
whole repository (:func:`whole`: every ref, the HEAD and index of every
worktree, the bytes of every worktree's files, its config) taken before:
after it, success, failure or a kill at any step, all of it is the same but
for what the return added (its branch, its ref, its folder). Nothing a
return made is ever taken away again: it stays, marked and named.

The findings of the reviews are tests here (``test_judge15_<n>_...``,
``test_judge16_<n>_...``, ``test_judge17_<n>_...``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import time
import warnings
from types import SimpleNamespace

import pytest

from backend.session.git.worktree import get_worktree_directory
from backend.web.core import come_home as CH
from backend.web.core import inbox as Inbox
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L
from backend.web.core import session_bundle as SB

BRANCH = "sess/x"
BACK = "sess/x-back"
HID = "abcdef012345"
HID2 = "abcdef678901"
WHO = ["-c", "user.name=Away Person", "-c", "user.email=away@example.invalid"]
QUIET = dict(os.environ, GIT_OPTIONAL_LOCKS="0")


def git(cwd, *args, env=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env=dict(os.environ, **(env or {})),
    ).stdout.strip()


def maybe(cwd, *args):
    cp = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, env=QUIET
    )
    return cp.stdout.strip() if cp.returncode == 0 else ""


def status(cwd):
    """``git status --porcelain`` → {path: XY}, its columns kept."""
    out = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return {ln[3:]: ln[:2] for ln in out.splitlines() if ln}


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def read(path):
    with open(path) as f:
        return f.read()


def is_exec(path):
    return bool(os.stat(path).st_mode & stat.S_IXUSR)


def fingerprint(folder):
    """Every entry under ``folder`` (files with their bytes and modes, links,
    folders with their modes) and the bytes of its index. Read without
    git's optional locks, so looking writes nothing."""
    out = {}
    for dp, dns, fns in os.walk(folder):
        dns.sort()
        for n in sorted(dns) + sorted(fns):
            p = os.path.join(dp, n)
            st = os.lstat(p)
            rel = os.path.relpath(p, folder)
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", stat.S_IMODE(st.st_mode))
            else:
                with open(p, "rb") as f:
                    out[rel] = ("file", stat.S_IMODE(st.st_mode), f.read())
    index = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-path", "index"],
        cwd=folder,
        capture_output=True,
        text=True,
        env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"),
    ).stdout.strip()
    if index and os.path.exists(index):
        with open(index, "rb") as f:
            out[":index"] = f.read()
    else:
        out[":index"] = None
    return out


def _bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def files(folder):
    """Every entry under ``folder`` but a top-level ``.git`` folder (files
    with their bytes and modes, links, folders with their modes)."""
    out = {}
    for dp, dns, fns in os.walk(folder):
        if dp == folder and os.path.isdir(os.path.join(folder, ".git")):
            dns[:] = [d for d in dns if d != ".git"]
        dns.sort()
        for n in sorted(dns) + sorted(fns):
            p = os.path.join(dp, n)
            st = os.lstat(p)
            rel = os.path.relpath(p, folder)
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", stat.S_IMODE(st.st_mode))
            else:
                out[rel] = ("file", stat.S_IMODE(st.st_mode), _bytes(p))
    return out


def whole(repo):
    """The repository as a person would miss it: every ref (with what it
    points at, symbolic ones too), the HEAD file and index bytes of every
    worktree git lists (gone ones too), the files of each, and the config.
    Read without writing anything (no git locks)."""
    common = maybe(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    out = {"config": _bytes(os.path.join(common, "config"))}
    for ln in maybe(
        repo, "for-each-ref", "--format=%(refname) %(objectname) %(symref)"
    ).splitlines():
        name, _, rest = ln.partition(" ")
        out["ref " + name] = rest.strip()
    admins = [(common, os.path.dirname(common))]
    wts = os.path.join(common, "worktrees")
    for n in sorted(os.listdir(wts)) if os.path.isdir(wts) else []:
        gd = (_bytes(os.path.join(wts, n, "gitdir")) or b"").decode().strip()
        admins.append((os.path.join(wts, n), os.path.dirname(gd)))
    for admin, path in admins:
        out["HEAD " + path] = _bytes(os.path.join(admin, "HEAD"))
        out["index " + path] = _bytes(os.path.join(admin, "index"))
        out["files " + path] = files(path) if os.path.isdir(path) else None
    return out


def only_added(before, after, allowed=(), ours=()):
    """``after`` is ``before`` plus only keys of an added branch ``…-back…``,
    ``refs/mindflock/home/…`` or a folder that was not there (``allowed``:
    more such folders): nothing that existed changed. ``ours``: the folders
    and branches an earlier return made, which may go (taken back)."""
    mine = tuple("%s %s" % (k, x) for x in ours for k in ("HEAD", "index", "files"))
    mine += tuple("ref refs/heads/" + x for x in ours)
    changed = sorted(
        k
        for k in before
        if after.get(k) != before[k] and not (k in mine and after.get(k) in (None,))
    )
    assert not changed, "changed: %s" % (
        [(k, before[k], after.get(k)) for k in changed if k.startswith("ref")] + changed
    )
    for k in sorted(set(after) - set(before)):
        kind, _, what = k.partition(" ")
        if kind == "ref":
            assert what.startswith(CH.HOME_REF) or (
                what.startswith("refs/heads/") and re.search(r"-back(-\d+)?$", what)
            ), k
        else:
            assert "-back-" in os.path.basename(what) or what in allowed, k


@pytest.fixture(autouse=True)
def _iso(monkeypatch, tmp_path):
    # This computer's MindFlock home (its inbox, its worktrees) is scratch.
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "mfhome"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    CH._reset_for_tests()
    monkeypatch.setattr(CH, "_STEP", None)
    with Hd._LOCK:
        Hd._DONE.clear()
    yield
    CH._reset_for_tests()
    with Hd._LOCK:
        Hd._DONE.clear()


class World:
    """This computer's repository and the session's worktree (made by
    MindFlock: under its worktrees folder) on its branch, with a commit of
    its own; ``dirty()`` adds uncommitted work; ``leave()`` moves it away by
    bundle, ``back()`` brings it back by bundle; ``home()`` runs the return
    and checks it added only its branch, ref and folder."""

    def __init__(self, tmp, monkeypatch):
        self.tmp = str(tmp)
        self.repo = os.path.join(self.tmp, "here", "project")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "here@example.invalid")
        git(self.repo, "config", "user.name", "Here Person")
        write(os.path.join(self.repo, "app.py"), "print('v1')\n")
        write(os.path.join(self.repo, "old.txt"), "going away\n")
        write(os.path.join(self.repo, "a.txt"), "to be renamed\n")
        write(os.path.join(self.repo, "run.sh"), "#!/bin/sh\necho hi\n", 0o755)
        write(os.path.join(self.repo, ".gitignore"), "build/\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        self.wt = os.path.join(get_worktree_directory(), "project", "x")
        git(self.repo, "worktree", "add", "-q", "-b", BRANCH, self.wt, "main")
        write(os.path.join(self.wt, "feature.py"), "def f():\n    return 1\n")
        git(self.wt, "add", "feature.py")
        git(self.wt, "commit", "-q", "-m", "Add the feature")
        self.head = git(self.wt, "rev-parse", "HEAD")
        from backend.session.git import created

        created.record_created(self.wt, self.repo, BRANCH, title="x")
        self.n = 0
        self.branch = BRANCH
        # The sessions this computer runs (none, until a test adds one).
        self.insts = {}
        monkeypatch.setattr(
            Hd,
            "_srv",
            lambda: SimpleNamespace(ENGINE=SimpleNamespace(instances=self.insts)),
        )

    @property
    def new(self):
        return self.wt + "-back-" + HID[:8]

    # -- the session's uncommitted work as it leaves ------------------------
    def dirty(self):
        write(os.path.join(self.wt, "app.py"), "print('v2, not committed')\n")
        write(os.path.join(self.wt, "notes.md"), "# untracked\n")
        os.remove(os.path.join(self.wt, "old.txt"))
        os.rename(os.path.join(self.wt, "a.txt"), os.path.join(self.wt, "b.txt"))
        write(os.path.join(self.wt, "build", "out.o"), "ignored\n")

    def _inbox(self, side):
        self.n += 1
        d = os.path.join(self.tmp, side, "inbox", "%d" % self.n)
        os.makedirs(d)
        return d

    # -- there ----------------------------------------------------------------
    def leave(self, *, in_place=False, record_old=False):
        """Move it away: the snapshot and the bundle the move sends, unpacked
        and patched on the other side (as its inbox and arm_receive do) →
        the move record this computer keeps."""
        snap = Hd.snapshot(self.wt, lambda rel: None)
        fork = "" if in_place else git(self.wt, "merge-base", "main", "HEAD")
        out = self._inbox("out")
        exp = SB.export(self.wt, self.branch, fork, out)
        self.away = os.path.join(self._inbox("there"), "project")
        SB.unpack(exp["path"], self.away, self.branch)
        if snap["patch"]:
            p = os.path.join(out, "handoff.patch")
            with open(p, "wb") as f:
                f.write(snap["patch"])
            Hd.apply_patch(self.away, p)
        assert Hd.tree_of(self.away) == snap["tree"]
        m = {
            "id": "m%d" % self.n,
            "state": "done",
            "title": "x",
            "device": "mini",
            "where": "mini",
            "remote_title": "x",
            "left_folder": self.wt,
            "left_tree": snap["full_tree"],
            "left_out": snap["left_out"],
            "finished": time.time(),
        }
        if not record_old:
            m.update(
                left_head=git(self.wt, "rev-parse", "HEAD"),
                left_branch=self.branch,
                left_repo=git(
                    self.wt, "rev-parse", "--path-format=absolute", "--git-common-dir"
                ),
            )
        with Hd._LOCK:
            Hd._DONE[m["id"]] = m
        return m

    def work_away(self, *, commit=True, also_dirty=True):
        if commit:
            write(os.path.join(self.away, "away.py"), "made away\n")
            write(os.path.join(self.away, "feature.py"), "def f():\n    return 2\n")
            git(self.away, "add", "away.py", "feature.py")
            git(
                self.away,
                *WHO,
                "commit",
                "-q",
                "-m",
                "Work done away\n\nWith a body.",
                env={
                    "GIT_AUTHOR_DATE": "1767000000 +0100",
                    "GIT_COMMITTER_DATE": "1767000100 +0100",
                },
            )
        if also_dirty:
            write(os.path.join(self.away, "notes.md"), "# untracked, edited away\n")

    # -- back -----------------------------------------------------------------
    def back(self):
        """The bundle back (the away copy is in place: no fork point), its
        unpack in this computer's inbox, and the patch → kwargs for
        come_home."""
        snap = Hd.snapshot(self.away, lambda rel: None)
        out = self._inbox("back-out")
        exp = SB.export(self.away, self.branch, "", out)
        received = os.path.join(self._inbox("here"), "project")
        res = SB.unpack(exp["path"], received, self.branch)
        patch = ""
        if snap["patch"]:
            patch = os.path.join(out, "handoff.patch")
            with open(patch, "wb") as f:
                f.write(snap["patch"])
        self.sent_tree = snap["tree"]
        return dict(
            received=received,
            received_branch=self.branch,
            received_head=res["head"],
            tree=snap["tree"],
            patch=patch,
            merges=exp["merges"],
        )

    # -- here -----------------------------------------------------------------
    def home(self, m, hid=HID, allowed=(), ours=(), **kw):
        """The return, checked against :func:`whole` before and after."""
        before = whole(self.repo)
        try:
            return CH.come_home(m, hid=hid, title="x", **kw)
        finally:
            only_added(before, whole(self.repo), allowed, ours)

    def tip(self, branch=BRANCH):
        return maybe(self.repo, "rev-parse", "--verify", "-q", "refs/heads/" + branch)

    def head_of(self, folder):
        """``(branch or "", commit)`` of a folder's HEAD."""
        ref = maybe(folder, "symbolic-ref", "-q", "HEAD")
        return ref.replace("refs/heads/", ""), git(folder, "rev-parse", "HEAD")

    def released(self, res, **kw):
        """The sender let go: the words then (nothing written here)."""
        before = whole(self.repo)
        done = CH.finished(dict(res, title="x", own=self.wt, **{"from": "mini"}, **kw))
        only_added(before, whole(self.repo))
        return done["words"]


def new_of(w, hid=HID):
    return w.wt + "-back-" + hid[:8]


@pytest.fixture
def w(tmp_path, monkeypatch):
    from backend.web.core import placement_moves as PM

    monkeypatch.setattr(PM, "_LOADED", True)
    return World(tmp_path, monkeypatch)


def landed_right(w, res, m, hid=HID, name=BACK):
    """It came home: a new branch ``name`` on the commit it left with plus
    the commits made away, in a new folder holding the sent work."""
    new = new_of(w, hid)
    assert res["into"] == "back", res
    assert res["folder"] == new and os.path.isdir(new)
    assert res["branch"] == name
    assert w.head_of(new) == (name, w.tip(name))
    assert Hd.tree_of(new) == w.sent_tree
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", m["left_head"], w.tip(name)],
        cwd=w.repo,
        check=True,
    )
    assert try_of(m, hid)["state"] == "landed"


def try_of(m, hid=HID):
    """The move's record of the return ``hid`` (``home_tries``)."""
    mv = Hd.move_by_id(m["id"]) or {}
    return next(t for t in mv.get("home_tries") or [] if t.get("hid") == hid)


class TestItComesHome:
    def test_plain_return_adds_a_branch_and_a_folder_and_nothing_else(self, w):
        w.dirty()
        m = w.leave()
        res = w.home(m, **w.back())  # the whole-repository check is in home()
        landed_right(w, res, m)
        assert res["added"] == 0 and w.tip(BACK) == w.head == w.tip()
        assert w.head_of(w.wt) == (BRANCH, w.head)
        assert read(os.path.join(res["folder"], "app.py")) == (
            "print('v2, not committed')\n"
        )
        # Before release, the words never say it is back.
        assert "is back" not in CH.words(dict(res, title="x", state="landed"))

    def test_commits_made_away_go_on_top_of_where_it_left(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert res["added"] == 1
        tip = w.tip(BACK)
        assert git(w.repo, "rev-parse", tip + "^") == w.head == w.tip()
        assert git(
            w.repo, "log", "-1", "--format=%an|%ae|%ad|%cd", "--date=raw", tip
        ) == ("Away Person|away@example.invalid|1767000000 +0100|1767000100 +0100")
        assert subprocess.run(
            ["git", "cat-file", "commit", tip], cwd=w.repo, capture_output=True
        ).stdout.endswith(b"Work done away\n\nWith a body.\n")
        assert git(w.repo, "rev-parse", CH.HOME_REF + HID) == tip
        assert read(os.path.join(res["folder"], "away.py")) == "made away\n"
        # Merging it into its own branch is a plain fast-forward.
        git(w.wt, "merge", "-q", "--ff-only", BACK)
        assert w.tip() == tip

    def test_uncommitted_untracked_deleted_renamed_and_exec_files(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        st = status(res["folder"])
        assert st.get("app.py") == " M"  # edited, unstaged
        assert st.get("notes.md") == "??"  # new, untracked
        assert st.get("old.txt") == " D"  # deleted
        assert st.get("a.txt") == " D" and st.get("b.txt") == "??"  # renamed
        assert read(os.path.join(res["folder"], "notes.md")) == (
            "# untracked, edited away\n"
        )
        assert is_exec(os.path.join(res["folder"], "run.sh"))

    def test_the_words_once_released(self, w):
        common = git(w.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        write(os.path.join(common, "info", "exclude"), "my.secret\n")
        write(os.path.join(w.wt, "my.secret"), "only here\n")
        w.dirty()
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        words = w.released(res)
        assert words.startswith(
            "x is back in its own project, on %s, in %s. %s itself and %s are as "
            "they were. 1 commit made on mini is on top of where it left."
            % (BACK, new_of(w), BRANCH, w.wt)
        ), words
        # The ignored file it had stays only there, and is said, with the
        # one button that would take it anyway.
        # (build/ is rebuilt output, as for the tidy: not named.)
        assert "Still only in %s: files git ignores (my.secret)." % w.wt in words
        # Recently closed's old week sweep went (the cleanup story), and Disk
        # cleanup keeps a folder for files git ignores: no warning about it.
        assert "unused for a week" not in words

    def test_changes_made_in_the_old_folder_since_it_left_are_said(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        write(os.path.join(w.wt, "app.py"), "someone typed here meanwhile\n")
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert read(os.path.join(w.wt, "app.py")) == "someone typed here meanwhile\n"
        assert "Changes made in %s since it left are there, not on %s." % (
            w.wt,
            BACK,
        ) in w.released(res)

    def test_a_second_trip_of_x_back_gives_x_back_2(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        first_tip = w.tip(BACK)
        with Hd._LOCK:  # released: the move came home
            Hd._DONE[m["id"]]["came_home"] = {"folder": res["folder"]}
        # It works in the new folder, then leaves again from it (in place).
        first_old, w.wt, w.branch = w.wt, res["folder"], BACK
        write(os.path.join(w.wt, "second.txt"), "second trip\n")
        m2 = w.leave(in_place=True)
        write(os.path.join(w.away, "third.txt"), "made on the second trip\n")
        git(w.away, "add", "third.txt")
        git(w.away, *WHO, "commit", "-q", "-m", "Second trip work")
        res2 = w.home(m2, hid=HID2, **w.back())
        assert res2["branch"] == "sess/x-back-2", res2
        assert res2["folder"] == res["folder"] + "-back-" + HID2[:8]
        assert git(w.repo, "rev-parse", "sess/x-back-2^") == first_tip == w.tip(BACK)
        assert read(os.path.join(res2["folder"], "second.txt")) == "second trip\n"
        assert os.path.isdir(first_old)

    def test_the_next_free_name(self, w):
        git(w.repo, "branch", BACK, "main")
        git(w.repo, "branch", "sess/x-back-2/y", "main")  # takes the name too
        m = w.leave()
        res = w.home(m, **w.back())
        assert res["branch"] == "sess/x-back-3", res
        assert w.tip(BACK) == git(w.repo, "rev-parse", "main")


class TestWhatHappenedHereIsNoReason:
    """What happened here meanwhile is touched by nothing, so it no longer
    makes a separate copy; where the person needs to know, it is said."""

    def test_the_branch_here_moved_on(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        git(w.wt, "commit", "-q", "--allow-empty", "-m", "made here meanwhile")
        git(w.wt, "commit", "-q", "--allow-empty", "-m", "and again")
        moved = w.tip()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert w.tip() == moved and git(w.repo, "rev-parse", BACK + "^") == w.head
        assert (
            "%s has 2 commits of its own made here since it left; they are not in "
            "the new branch." % BRANCH in w.released(res)
        )

    def test_the_branch_here_was_moved_elsewhere(self, w):
        m = w.leave()
        git(w.wt, "reset", "-q", "--hard", "main")
        res = w.home(m, **w.back())
        assert res["into"] == "back", res
        assert "the new branch starts from where it was" in w.released(res)

    def test_the_branch_is_gone_but_its_commit_is_there(self, w):
        m = w.leave()
        git(w.wt, "checkout", "-q", "--detach")
        git(w.repo, "branch", "-D", BRANCH)
        res = w.home(m, **w.back())
        assert res["into"] == "back", res
        assert "%s is not in the repository any more." % BRANCH in w.released(res)

    @pytest.mark.parametrize("how", ["other-branch", "detached", "checked-out-twice"])
    def test_the_folder_or_branch_elsewhere(self, w, how):
        m = w.leave()
        if how == "other-branch":
            git(w.wt, "checkout", "-q", "-b", "other")
        elif how == "detached":
            git(w.wt, "checkout", "-q", "--detach")
        else:
            other = os.path.join(w.tmp, "here", "other")
            git(w.repo, "worktree", "add", "-q", "--force", other, BRANCH)
        res = w.home(m, **w.back())
        assert res["into"] == "back", res

    def test_a_folder_mindflock_did_not_make(self, w):
        """It left from the repository's main checkout: back beside it."""
        m = w.leave()
        m["left_folder"], m["left_branch"] = w.repo, "main"
        m["left_head"] = git(w.repo, "rev-parse", "main")
        kw = w.back()
        git(kw["received"], "branch", "main", kw["received_head"])
        res = w.home(m, **dict(kw, received_branch="main"))
        assert res["into"] == "back" and res["branch"] == "main-back", res
        assert res["folder"] == w.repo + "-back-" + HID[:8]
        assert w.head_of(w.repo) == ("main", m["left_head"])

    def test_a_live_session_works_in_the_old_folder(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        w.insts["y"] = SimpleNamespace(
            InPlace=True, Path=w.wt, GetWorktreePath=lambda: ""
        )
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert "The session y works in %s." % w.wt in w.released(res)

    @pytest.mark.parametrize("kind", ["merge", "cherry-pick", "bisect"])
    def test_an_operation_in_progress_there_is_left_alone(self, w, kind):
        if kind == "bisect":
            m = w.leave()
            git(w.wt, "bisect", "start")
        else:
            git(w.repo, "checkout", "-q", "-b", "side", "main")
            write(os.path.join(w.repo, "app.py"), "side\n")
            git(w.repo, "commit", "-q", "-am", "side")
            write(os.path.join(w.wt, "app.py"), "mine\n")
            git(w.wt, "commit", "-q", "-am", "mine")
            args = ["merge", "side"] if kind == "merge" else ["cherry-pick", "side"]
            subprocess.run(["git", *args], cwd=w.wt, capture_output=True)
            assert maybe(w.wt, "ls-files", "-u")  # a conflict
            m = w.leave()
        res = w.home(m, **w.back())
        assert res["into"] == "back", res


class TestItFallsBack:
    def _fallback(self, w, m, why_part, **kw):
        res = w.home(m, **(kw or w.back()))  # nothing but its ref added
        assert res["into"] == "copy", res
        assert why_part in res["why"], res["why"]
        assert not os.path.exists(new_of(w)) and not w.tip(BACK)
        words = CH.words(dict(res, title="x", copy="/inbox/x", own=w.wt))
        assert "separate copy in /inbox/x" in words
        assert "Nothing that was here already was changed." in words
        return res

    def test_the_commit_it_left_with_is_gone(self, w):
        m = w.leave()
        m["left_head"] = "0" * 40
        self._fallback(w, m, "is not in the repository any more")

    def test_a_move_recorded_before_this_change(self, w):
        """No left_head / left_branch on the record: today's copy."""
        m = w.leave(record_old=True)
        self._fallback(w, m, "did not record the branch and commit it left with")

    def test_commits_that_do_not_start_from_its_own(self, w):
        m = w.leave()
        git(w.away, *WHO, "commit", "-q", "--amend", "-m", "rewritten there")
        self._fallback(w, m, "do not start from the ones it left with")

    def test_came_back_on_another_branch(self, w):
        m = w.leave()
        kw = dict(w.back(), received_branch="elsewhere")
        self._fallback(w, m, "on another branch (elsewhere, not sess/x)", **kw)

    def test_a_merge_made_away(self, w):
        m = w.leave()
        git(w.away, "checkout", "-q", "-b", "side")
        write(os.path.join(w.away, "s.txt"), "s\n")
        git(w.away, "add", "-A")
        git(w.away, *WHO, "commit", "-q", "-m", "side work 1")
        git(w.away, "checkout", "-q", BRANCH)
        write(os.path.join(w.away, "t.txt"), "t\n")
        git(w.away, "add", "-A")
        git(w.away, *WHO, "commit", "-q", "-m", "t")
        git(w.away, *WHO, "merge", "-q", "--no-ff", "-m", "merge side", "side")
        kw = w.back()
        assert kw["merges"] == 1
        self._fallback(w, m, "1 merge made on the other computer", **kw)

    def test_a_tree_that_does_not_match(self, w):
        m = w.leave()
        kw = dict(w.back(), tree="0" * 40)
        self._fallback(w, m, "do not make its files there", **kw)

    def test_a_folder_in_the_way(self, w):
        m = w.leave()
        write(os.path.join(new_of(w), "mine.txt"), "a person's\n")
        before = files(new_of(w))
        res = w.home(m, allowed=(new_of(w),), **w.back())
        assert res["into"] == "copy" and "is in the way" in res["why"], res
        assert files(new_of(w)) == before


STEPS = ["choose", "import", "align", "branch", "worktree", "files", "check", "done"]
#: Steps after which a return has made something (its branch, its folder).
MADE = {"worktree": ("branch",), "files": ("branch", "folder")}
MADE.update(check=MADE["files"], done=MADE["files"])


def next_name(at):
    """The next return's branch after one stopped at ``at``: a name chosen
    (from the step "branch" on) stays that return's, made or not."""
    return "sess/x-back-2" if STEPS.index(at) >= STEPS.index("branch") else BACK


class Failed(Exception):
    """A step that fails: the return goes on to its own end."""


def killed_at(w, m, kw, at):
    """The process dies at the step ``at`` (a real exit of a forked copy of
    this test: nothing after it runs, not even a ``finally``); the move's
    record as it was written then (what survives a restart) → into ``m``."""
    state = os.path.join(w.tmp, "move-at-kill.json")

    def step(name):
        if name == at:
            with Hd._LOCK:
                with open(state, "w") as f:
                    json.dump(Hd._DONE[m["id"]], f)
            os._exit(0)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        pid = os.fork()
    if pid == 0:  # the copy that dies
        try:
            CH._STEP = step
            CH.come_home(m, hid=HID, title="x", **kw)
        finally:
            os._exit(3)  # it never got to the step
    _, code = os.waitpid(pid, 0)
    assert os.WIFEXITED(code) and os.WEXITSTATUS(code) == 0, code
    with open(state) as f:
        got = json.load(f)
    m.clear()
    m.update(got)


class TestAStopChangesNothingThatExists:
    @pytest.mark.parametrize("at", STEPS)
    def test_a_kill_at_each_step_then_the_next_return(self, w, at):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        before = whole(w.repo)
        killed_at(w, m, kw, at)
        only_added(before, whole(w.repo))
        made = MADE.get(at, ())
        assert bool(w.tip(BACK)) == ("branch" in made)
        assert os.path.isdir(new_of(w)) == ("folder" in made)
        # The next return leaves what the killed one made, names it, and
        # comes home on the next free name.
        res = w.home(m, hid=HID2, **kw)
        landed_right(w, res, m, hid=HID2, name=next_name(at))
        if made:  # what the killed one made is still there
            assert w.tip(BACK) and os.path.isdir(new_of(w)) == ("folder" in made)
            assert res["earlier"].startswith("An earlier return of it left the branch")
            assert CH.left_by(branch=BACK)["words"] == (
                "left by a return of x that stopped"
            )
        else:
            assert not res["earlier"], res
        if at != "choose":  # (marked from the import on)
            assert try_of(m)["state"] == "stopped"
        only_added(before, whole(w.repo))

    @pytest.mark.parametrize("at", STEPS)
    def test_a_failure_at_each_step(self, w, monkeypatch, at):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()

        def step(name):
            if name == at:
                raise Failed("failed at " + at)

        monkeypatch.setattr(CH, "_STEP", step)
        res = w.home(m, **kw)
        assert res["into"] == "copy" and "failed at " + at in res["why"], res
        made = MADE.get(at, ())
        # What it made stays, said.
        assert bool(w.tip(BACK)) == ("branch" in made)
        assert os.path.isdir(new_of(w)) == ("folder" in made)
        words = CH.words(dict(res, title="x", own=w.wt))
        assert ("What it made here, the branch %s" % BACK in words) == bool(made)
        assert "Nothing that was here already was changed." in words
        if at != "choose":
            assert try_of(m)["state"] == "stopped" and "failed at" in try_of(m)["why"]
        monkeypatch.setattr(CH, "_STEP", None)
        landed_right(w, w.home(m, hid=HID2, **kw), m, hid=HID2, name=next_name(at))

    def test_a_failure_after_someone_wrote_in_the_new_folder_leaves_it(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()

        def step(name):
            if name == "check":
                write(os.path.join(new_of(w), "stray.txt"), "a person's\n")

        monkeypatch.setattr(CH, "_STEP", step)
        res = w.home(m, **w.back())
        assert res["into"] == "copy" and "not the ones it had there" in res["why"]
        assert read(os.path.join(new_of(w), "stray.txt")) == "a person's\n"
        assert res["left"] == {
            "branch": BACK,
            "folder": new_of(w),
            "ref": CH.HOME_REF + HID,
        }
        words = CH.words(dict(res, title="x", own=w.wt))
        assert (
            "What it made here, the branch %s and the folder %s, stays."
            % (BACK, new_of(w))
        ) in words
        # The next return names it and goes on beside it.
        monkeypatch.setattr(CH, "_STEP", None)
        res2 = w.home(m, hid=HID2, **w.back())
        assert res2["branch"] == "sess/x-back-2", res2
        assert res2["earlier"] == (
            "An earlier return of it left the branch %s and the folder %s here; "
            "they stay." % (BACK, new_of(w))
        )

    @pytest.mark.parametrize("at", ["branch", "worktree", "files", "done"])
    def test_a_kill_in_a_tidied_return(self, w, at):
        m = w.leave()
        w.work_away()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        kw = w.back()
        before = whole(w.repo)
        killed_at(w, m, kw, at)
        only_added(before, whole(w.repo))
        res = w.home(m, hid=HID2, **kw)
        assert res["into"] == "back" and res["tidied"], res
        assert Hd.tree_of(res["folder"]) == w.sent_tree
        only_added(before, whole(w.repo))

    def test_twenty_stopped_returns_in_a_row_then_a_good_one(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        before = whole(w.repo)
        hids = ["%02dcdef01234" % i for i in range(1, 21)]
        for n, hid in enumerate(hids):
            at = STEPS[n % len(STEPS)]

            def step(name, at=at):
                if name == at:
                    raise Failed("failed at " + at)

            monkeypatch.setattr(CH, "_STEP", step)
            res = w.home(m, hid=hid, **kw)
            assert res["into"] == "copy", res
            m = Hd.move_by_id(m["id"])
        monkeypatch.setattr(CH, "_STEP", None)
        res = w.home(m, hid=HID2, **kw)
        made = sum(1 for n in range(20) if MADE.get(STEPS[n % len(STEPS)]))
        # Every one that got as far as choosing a name keeps it.
        named = sum(1 for n in range(20) if n % len(STEPS) >= STEPS.index("branch"))
        name = "sess/x-back-%d" % (named + 1)
        landed_right(w, res, m, hid=HID2, name=name)
        assert res["earlier"].startswith(
            "%d earlier returns of it that stopped left their branches" % made
        ), res["earlier"]
        only_added(before, whole(w.repo))

    def test_a_kill_inside_worktree_add_leaves_it_unlocked_by_the_next(self, w):
        m = w.leave()
        kw = w.back()
        killed_at(w, m, kw, "files")
        # What git leaves when it is killed while it fills the folder.
        admin = git(new_of(w), "rev-parse", "--absolute-git-dir")
        write(os.path.join(admin, "locked"), "initializing")
        res = w.home(m, hid=HID2, **kw)
        assert res["into"] == "back", res
        assert not os.path.exists(os.path.join(admin, "locked"))
        assert os.path.isdir(new_of(w))


class TestJudge15:
    """The review of the first design: each case lost or damaged work."""

    def test_judge15_1_folder_to_file_away_with_an_ignored_file_inside_here(self, w):
        write(os.path.join(w.wt, "build2", "x.txt"), "x\n")
        git(w.wt, "add", "-A")
        git(w.wt, "commit", "-q", "-m", "build2")
        common = git(w.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        write(os.path.join(common, "info", "exclude"), "build2/k.cache\n")
        write(os.path.join(w.wt, "build2", "k.cache"), "cache\n")
        write(os.path.join(w.wt, "app.py"), "mine\n")
        m = w.leave()
        os.remove(os.path.join(w.away, "build2", "x.txt"))
        os.rmdir(os.path.join(w.away, "build2"))
        write(os.path.join(w.away, "build2"), "a file now\n")
        git(w.away, "add", "-A")
        git(w.away, *WHO, "commit", "-q", "-m", "folder to file")
        write(os.path.join(w.away, "app.py"), "away\n")
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert read(os.path.join(res["folder"], "build2")) == "a file now\n"

    def test_judge15_1_a_read_only_new_folder_fails_cleanly(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()

        def step(name):
            if name == "files":
                os.chmod(new_of(w), 0o555)  # git can't write there now

        monkeypatch.setattr(CH, "_STEP", step)
        try:
            res = w.home(m, **w.back())
        finally:
            if os.path.isdir(new_of(w)):
                os.chmod(new_of(w), 0o755)
        assert res["into"] == "copy" and "did not go into" in res["why"], res

    def test_judge15_3_what_was_only_staged_stays_staged_there(self, w):
        write(os.path.join(w.wt, "app.py"), "STAGED VERSION\n")
        git(w.wt, "add", "app.py")
        write(os.path.join(w.wt, "app.py"), "working version\n")
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert git(w.wt, "show", ":app.py") == "STAGED VERSION"
        assert "a staged version of 1 file that differs from the file (app.py)" in (
            w.released(res)
        )

    def test_judge15_6_whitespace_fix_cannot_rewrite_anything(self, w):
        git(w.repo, "config", "apply.whitespace", "fix")
        write(os.path.join(w.wt, "app.py"), "x = 1   \ny = 2\t\n")
        m = w.leave()
        write(os.path.join(w.away, "app.py"), "x = 1   \ny = 2\t\nz = 3\n")
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert (
            read(os.path.join(res["folder"], "app.py")) == "x = 1   \ny = 2\t\nz = 3\n"
        )

    def test_judge15_7_a_lossy_clean_filter_is_said(self, w):
        from backend.web.core import finished_tidy as FT

        git(w.repo, "config", "filter.strip.clean", "sed '/^OUTPUT/d'")
        git(w.repo, "config", "filter.strip.smudge", "cat")
        write(os.path.join(w.wt, ".gitattributes"), "*.nb filter=strip\n")
        write(os.path.join(w.wt, "a.nb"), "c\nOUTPUT\n")
        git(w.wt, "add", "-A")
        git(w.wt, "commit", "-q", "-m", "nb")
        m = w.leave()
        write(os.path.join(w.away, "a.nb"), "c\nd\n")
        git(w.away, "add", "a.nb")
        git(w.away, *WHO, "commit", "-q", "-m", "edit nb")
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        assert read(os.path.join(w.wt, "a.nb")) == "c\nOUTPUT\n"
        assert (
            "the bytes of files a git filter changes, which differ in the new "
            "folder (a.nb)" in w.released(res)
        )
        assert FT.filtered_only_here(w.wt, new_of(w)) == ["a.nb"]

    def test_judge15_9_never_back_before_release(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        path = TestArrive()._received(w, m, kw, verified=True)
        before = whole(w.repo)
        res = CH.arrive(
            SimpleNamespace(),
            "x2",
            TestArrive()._handoff(monkeypatch, kw),
            path,
            "mini",
            True,
        )
        only_added(before, whole(w.repo))
        assert res["into"] == "back" and res["state"] == "landed", res
        assert "is coming back" in res["words"] and "is back" not in res["words"]
        log = os.environ["MINDFLOCK_PLACEMENT_LOG"]
        assert not os.path.exists(log) or "is back" not in open(log).read()
        out = CH.stopped(
            HID, "the computer it came from stopped the move", "x2", answered=True
        )
        assert out["state"] == "stopped", out
        assert out["words"] == (
            "Bringing x back stopped before it finished, so it still runs on mini "
            "(the computer it came from stopped the move). What it made here, the "
            "branch %s and the folder %s, stays. Nothing that was here already was "
            "changed." % (BACK, new_of(w))
        )
        only_added(before, whole(w.repo))
        assert w.tip(BACK) and os.path.isdir(new_of(w))
        assert "is back" not in open(log).read()

    def test_judge15_10_kept_aside_files_of_a_tidied_folder_are_named(self, w):
        from backend.web.core import finished_tidy as FT

        m = w.leave()
        w.work_away()
        kept = FT.kept_dir(w.wt)
        write(os.path.join(kept, "notes.private"), "only here\n")
        git(w.repo, "worktree", "remove", "--force", w.wt)
        res = w.home(m, **w.back())
        assert res["into"] == "back" and res["tidied"] and res["kept"] == kept, res
        words = w.released(res)
        assert "the files git ignores that were set aside then are in %s" % kept in (
            words
        )
        assert "%s itself is as it was." % BRANCH in words


class TestJudge16:
    """The review of the second design (it detached the old folder and moved
    the branch): each finding, on this one."""

    def test_judge16_1_a_commit_in_the_old_folder_stays_on_its_branch(self, w):
        from backend.web.core import finished_tidy as FT

        w.dirty()
        m = w.leave()
        w.work_away()
        res = w.home(m, **w.back())
        landed_right(w, res, m)
        git(w.wt, "commit", "-q", "-am", "my work, made in the old folder")
        mine = git(w.wt, "rev-parse", "HEAD")
        assert w.head_of(w.wt) == (BRANCH, mine) == (BRANCH, w.tip())
        # Delete's question asks which commits only that folder has: none.
        assert FT.name_loose_commits(w.wt, BRANCH) == []

    def test_judge16_2_the_copy_closed_before_release_says_so(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        before = whole(w.repo)
        TestArmReceive().arm(w, m, kw, monkeypatch)
        del w.insts["x2"]  # its agent could not start: the copy closes
        Hd.forget_received("x2")
        got = CH.outcome(m["id"])
        assert got["state"] == "stopped" and "was closed" in got["words"], got
        only_added(before, whole(w.repo))
        assert try_of(m)["state"] == "stopped"
        assert not Hd.move_by_id(m["id"]).get("came_home")

    def test_judge16_2_an_orphan_after_a_restart_says_so(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        rec = Hd.received(HID)
        del w.insts["x2"]
        monkeypatch.setattr(Hd, "copy_stopped", lambda title, t=0: True)
        from backend.web.core import session_handoff as SH

        monkeypatch.setattr(SH, "unplace_conversation", lambda *a, **k: True)
        Hd._end_orphan(HID, rec, kill=False)
        got = CH.outcome(m["id"])
        assert got["state"] == "stopped" and "still runs" not in got["words"]
        assert w.tip(BACK) and os.path.isdir(new_of(w))

    def test_judge16_2_a_second_return_while_the_first_lives(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        res2 = w.home(m, hid=HID2, **w.back())
        assert res2["into"] == "copy" and "still arriving here" in res2["why"]
        # The first one's abort still works.
        del w.insts["x2"]
        out = CH.stopped(HID, "stopped", skip="x2")
        assert out and out["left"]["folder"] == new_of(w), out

    def test_judge16_3_the_branch_checked_out_by_the_person_is_never_moved(
        self, w, monkeypatch
    ):
        """A return that left its branch behind, the person checks out the
        original branch in the main checkout and edits; the next return and
        the abort touch none of it."""
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()

        def step(name):
            if name == "check":
                write(os.path.join(new_of(w), "stray.txt"), "x\n")

        monkeypatch.setattr(CH, "_STEP", step)
        w.home(m, **kw)
        monkeypatch.setattr(CH, "_STEP", None)
        git(w.wt, "checkout", "-q", "--detach")
        git(w.repo, "checkout", "-q", BRANCH)
        write(os.path.join(w.repo, "app.py"), "the person's edit\n")
        res = w.home(m, hid=HID2, **kw)
        assert res["into"] == "back", res
        assert status(w.repo) == {"app.py": " M"}
        assert w.head_of(w.repo) == (BRANCH, w.head)
        assert CH.stopped(HID2, "stopped") is not None
        assert status(w.repo) == {"app.py": " M"}

    def test_judge16_4_the_words_never_say_nothing_changed_untruly(
        self, w, monkeypatch
    ):
        """Every return checks the whole repository (home()); a return that
        leaves what it made says so, and the old folder's commit is said."""
        w.dirty()
        m = w.leave()
        w.work_away()
        git(w.wt, "commit", "-q", "--allow-empty", "-m", "typed meanwhile")
        res = w.home(m, **w.back())
        assert (
            "%s has 1 commit of its own made here since it left; it is not in the "
            "new branch." % BRANCH
        ) in w.released(res)

    def test_judge16_5_an_edited_env_and_a_file_inside_a_folder_both_have(self, w):
        common = git(w.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        write(os.path.join(common, "info", "exclude"), ".env\ndata/\n")
        write(os.path.join(w.repo, ".env"), "KEY=main\n")
        write(os.path.join(w.wt, ".env"), "KEY=session-only-secret\n")
        write(os.path.join(w.wt, "data", "results.csv"), "1,2\n")
        m = w.leave()
        res = w.home(m, **w.back())
        # Setup put the main checkout's .env there, and a data/ exists there.
        write(os.path.join(res["folder"], ".env"), "KEY=main\n")
        write(os.path.join(res["folder"], "data", "other.csv"), "3\n")
        words = w.released(res)
        assert (
            "Still only in %s: files git ignores (.env, data/results.csv)." % w.wt
        ) in words, words

    def test_judge16_6_forget_keeps_the_files_the_words_point_to(self, w):
        from backend.web.core import finished_tidy as FT

        m = w.leave()
        w.work_away()
        kept = FT.kept_dir(w.wt)
        write(os.path.join(kept, "notes.private"), "only here\n")
        git(w.repo, "worktree", "remove", "--force", w.wt)
        res = w.home(m, **w.back())
        with Hd._LOCK:
            Hd._DONE[m["id"]]["came_home"] = {"folder": res["folder"], "title": "x"}
        entry = {
            "title": "x",
            "folder": w.wt,
            "data": {"worktree": {"worktree_path": w.wt, "repo_path": w.repo}},
            "tidied": {"repo": w.repo, "ref": "refs/mindflock/tidied/x", "kept": kept},
        }
        FT.forget(entry)
        assert read(os.path.join(kept, "notes.private")) == "only here\n"

    def test_judge16_7_the_new_folder_deleted_by_hand_is_not_stuck(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        shutil.rmtree(new_of(w))
        del w.insts["x2"]
        out = CH.stopped(HID, "stopped", skip="x2")
        assert out["left"] == {"branch": BACK, "ref": CH.HOME_REF + HID}, out
        res = w.home(m, hid=HID2, **w.back())
        assert res["into"] == "back" and res["branch"] == "sess/x-back-2", res
        assert res["earlier"] == (
            "An earlier return of it left the branch %s here; it stays." % BACK
        )

    def test_judge16_8_an_aborted_arrival_is_not_reopened(self, w, monkeypatch):
        from backend.web.core import remote as R

        w.dirty()
        m = w.leave()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        # The person wrote in it: what the return made stays, closed.
        write(os.path.join(new_of(w), "mine.txt"), "x\n")
        del w.insts["x2"]
        Hd.finish_abort(HID, None, "x2")
        assert os.path.isdir(new_of(w))
        monkeypatch.setitem(
            R._DEVICES,
            "mini",
            {"reachable": True, "instances_ok": True, "instances": [{"title": "x"}]},
        )
        away = Hd.still_away("x2", new_of(w))
        assert away and away["where"] == "mini", away
        # And the folder it left from, as before.
        assert Hd.still_away("x", w.wt)["where"] == "mini"

    def test_judge16_9_reopen_words_follow_where_the_session_is(self, w, monkeypatch):
        from backend.web.core import remote as R

        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        Hd._came_home("x2", Hd.received(HID))
        del w.insts["x2"]
        away = Hd.still_away("x", w.wt)
        assert "reopen that one from Recently closed" in Hd.still_away_words(away)
        # It moved away again from the new folder: there it is now.
        m2 = dict(
            id="again",
            state="done",
            title="x2",
            device="mini",
            remote_title="x2",
            left_folder=new_of(w),
            left_tree="t",
            finished=time.time() + 5,
        )
        with Hd._LOCK:
            Hd._DONE["again"] = m2
        monkeypatch.setitem(
            R._DEVICES,
            "mini",
            {"reachable": True, "instances_ok": True, "instances": [{"title": "x2"}]},
        )
        assert Hd.still_away("x", w.wt)["where"] == "mini"
        # Its folder gone with nothing kept: the old one is the only copy.
        with Hd._LOCK:
            del Hd._DONE["again"]
        git(w.repo, "worktree", "remove", "--force", new_of(w))
        assert Hd.still_away("x", w.wt) is None


class TestJudge17:
    """The third review: what failed was taking back what a return made,
    and three sentences. Nothing is taken back now."""

    def test_judge17_2_a_branch_left_behind_and_checked_out_is_never_deleted(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        killed_at(w, m, kw, "worktree")  # the branch made, not the folder
        git(w.repo, "checkout", "-q", BACK)
        write(os.path.join(w.repo, "mine.txt"), "the person's own file\n")
        tip = w.tip(BACK)
        before = whole(w.repo)
        res = w.home(m, hid=HID2, **kw)
        assert res["into"] == "back" and res["branch"] == "sess/x-back-2", res
        assert res["earlier"] == (
            "An earlier return of it left the branch %s here; it stays." % BACK
        )
        CH.stopped(HID2, "the computer it came from stopped the move", answered=True)
        CH.stopped(HID, "its copy here was closed")
        only_added(before, whole(w.repo))
        assert w.head_of(w.repo) == (BACK, tip)
        assert status(w.repo) == {"mine.txt": "??"}

    def test_judge17_3_work_in_a_left_folder_is_never_taken(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        killed_at(w, m, kw, "check")  # the folder made, its files laid in
        new = new_of(w)
        # (a) a commit, then reset away: only in that folder's reflog.
        write(os.path.join(new, "lost.txt"), "only in the reflog\n")
        git(new, "add", "lost.txt")
        git(new, *WHO, "commit", "-q", "-m", "reflog only")
        gone = git(new, "rev-parse", "HEAD")
        git(new, "reset", "-q", "--hard", "HEAD~1")
        # (b) an edit to a file marked skip-worktree.
        git(new, "update-index", "--skip-worktree", "run.sh")
        write(os.path.join(new, "run.sh"), "#!/bin/sh\necho hidden edit\n")
        before = whole(w.repo)
        res = w.home(m, hid=HID2, **kw)
        assert res["into"] == "back" and "the folder %s" % new in res["earlier"]
        assert CH.stopped(HID, "stopped") is None  # (marked stopped already)
        only_added(before, whole(w.repo))
        assert git(new, "cat-file", "-t", gone) == "commit"
        assert gone in git(new, "reflog", "--format=%H")
        assert read(os.path.join(new, "run.sh")) == "#!/bin/sh\necho hidden edit\n"
        assert CH.left_by(new)["words"] == "left by a return of x that stopped"

    def test_judge17_4_a_copy_closed_without_word_never_says_it_runs_there(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        del w.insts["x2"]
        Hd.forget_received("x2")
        got = CH.outcome(m["id"])
        assert got["words"] == (
            "Bringing x back stopped before it finished (its copy here was "
            "closed). mini may have closed its copy already; what came back is "
            "here: %s, on %s. Nothing that was here already was changed."
            % (new_of(w), BACK)
        ), got["words"]
        assert got["short"] == "Bringing x back stopped; what came back is kept here."
        assert w.tip(BACK) and os.path.isdir(new_of(w))

    def test_judge17_4_reopen_is_refused_while_its_copy_runs_here(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        TestArmReceive().arm(w, m, kw, monkeypatch)
        # The release never came; the person works on in the copy here.
        CH.stopped(HID, "its copy here was kept an hour")
        away = Hd.still_away("x", w.wt)
        assert away and away["here_folder"] == new_of(w) and away["here_live"], away
        assert away["here_as"] == "x2"

    def test_judge17_5_what_stays_on_the_other_computer_is_said(self, w):
        base = dict(
            into="back",
            state="back",
            title="x",
            branch=BACK,
            base=BRANCH,
            folder=new_of(w),
            own=w.wt,
            **{"from": "mini"},
        )
        older = CH.words(base)
        assert older.endswith(" Files git ignores on mini did not come along."), older
        said = CH.words(
            dict(
                base,
                there={
                    "ignored": ["results/out.csv"],
                    "secrets": ["new.pem"],
                    "complete": True,
                },
            )
        )
        assert said.endswith(
            " Still only on mini, in the folder of its copy there, which mini "
            "removes once it is 14 days old: files git ignores (results/out.csv); "
            "secrets held back (new.pem)."
        ), said
        nothing = dict(base, there={"ignored": [], "secrets": [], "complete": True})
        assert "Still only on" not in CH.words(nothing)
        assert "did not come along" not in CH.words(nothing)

    def test_judge17_5_the_sender_names_them_and_the_inbox_keeps_names_only(self, w):
        common = git(w.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        write(os.path.join(common, "info", "exclude"), "results/\n")
        write(os.path.join(w.wt, "results", "out.csv"), "1,2\n")
        got = Hd._stays(w.wt, ["new.pem"])
        assert got["ignored"] == ["results/out.csv"] and got["secrets"] == ["new.pem"]
        assert got["complete"] is True
        kept = Inbox._stays(
            {
                "ignored": ["a\x1b[31m.csv", 7] + ["f%d" % i for i in range(40)],
                "secrets": "not a list",
                "ignored_more": True,
                "complete": "yes",
            }
        )
        assert len(kept["ignored"]) == Inbox.STAYS_MAX
        assert "\x1b" not in kept["ignored"][0] and "secrets" not in kept
        assert "ignored_more" not in kept and kept["complete"] is False

    def test_judge17_5_arrive_carries_the_names_to_the_release(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        kw = w.back()
        stays = {"ignored": ["results/out.csv"], "secrets": [], "complete": True}
        path = TestArrive()._received(w, m, kw, verified=True, stays=stays)
        res = CH.arrive(
            SimpleNamespace(),
            "x2",
            TestArrive()._handoff(monkeypatch, kw),
            path,
            "mini",
            True,
        )
        assert res["there"] == stays, res
        assert "files git ignores (results/out.csv)" in w.released(res)

    def test_judge17_the_words_show_where_bring_back_is_pressed(self, w):
        res = dict(into="back", state="back", title="x", branch=BACK, own=w.wt)
        assert (
            CH.short(res) == "x is back, on sess/x-back. Its old folder is as it was."
        )
        copy = dict(into="copy", title="x", why="a merge was made away")
        assert (
            CH.short(copy)
            == "x came back as a separate copy, because a merge was made away."
        )

    def test_judge17_the_main_checkout_gets_no_delete_folders_sentence(self, w):
        common = git(w.wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        write(os.path.join(common, "info", "exclude"), "my.secret\n")
        write(os.path.join(w.repo, "my.secret"), "only here\n")
        write(os.path.join(w.wt, "my.secret"), "only here too\n")
        mine = CH._now_here({"own": w.repo, "folder": w.wt})
        made = CH._now_here({"own": w.wt, "folder": w.repo + "-none"})
        # Both say what stayed; neither carries the old week-sweep warning
        # (it went with the sweep: the cleanup story).
        assert mine["stayed"] and "ignored_only" not in mine, mine
        assert made["stayed"] and "ignored_only" not in made, made

    def test_judge17_a_session_in_a_sub_folder_comes_back_beside_the_top(self, w):
        write(os.path.join(w.wt, "pkg", "a.py"), "x = 1\n")
        git(w.wt, "add", "-A")
        git(w.wt, "commit", "-q", "-m", "pkg")
        m = w.leave()
        m["left_folder"] = os.path.join(w.wt, "pkg")
        res = w.home(m, **w.back())
        assert res["into"] == "back" and res["folder"] == new_of(w), res
        assert status(w.wt) == {}

    def test_judge17_a_name_that_differs_only_in_case_is_taken(self, w):
        git(w.repo, "branch", "sess/X-back", "main")
        git(w.repo, "pack-refs", "--all")
        m = w.leave()
        res = w.home(m, **w.back())
        assert res["branch"] == "sess/x-back-2", res
        assert w.tip("sess/X-back") == git(w.repo, "rev-parse", "main")

    def test_judge17_neither_changed_beside_what_changed_here(self, w):
        w.dirty()
        m = w.leave()
        write(os.path.join(w.wt, "app.py"), "typed meanwhile\n")
        words = w.released(w.home(m, **w.back()))
        assert "The return changed neither %s nor %s." % (BRANCH, w.wt) in words
        assert "are as they were" not in words

    def test_judge17_an_old_folder_deleted_by_hand_is_gone_not_tidied(self, w):
        m = w.leave()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        words = w.released(w.home(m, **w.back()))
        assert "The folder it left from, %s, is gone." % w.wt in words, words
        assert "tidied" not in words


# --------------------------------------------------------------------------- #
# arrive: matched to the move by what this computer recorded
# --------------------------------------------------------------------------- #
class TestArrive:
    def _received(
        self, w, m, kw, *, from_session="x", verified=False, merges=None, stays=None
    ):
        """Put the received copy where this computer's inbox keeps one, with
        its record, as inbox.finish writes it."""
        dev = os.path.join(Inbox.root(), "mini")
        tid = "20261229-120000-0000abcd"
        dest = os.path.join(dev, tid)
        os.makedirs(dest)
        path = os.path.join(dest, "project")
        shutil.move(kw["received"], path)
        rec = {
            "id": tid,
            "kind": "bundle",
            "from_device": "mini",
            "from_verified": verified,
            "from_session": from_session,
            "path": path,
            "branch": BRANCH,
            "head": kw["received_head"],
            "files": [],
        }
        if merges is not None:
            rec["merges"] = merges
        if stays is not None:
            rec["stays"] = stays
        with open(dest + ".json", "w") as f:
            json.dump(rec, f)
        with Hd._LOCK:
            Hd._DONE[m["id"]] = m
        return path

    def _handoff(self, monkeypatch, kw):
        monkeypatch.setattr(Hd, "_patch_path", lambda transfer, file: kw["patch"])
        return {
            "id": HID,
            "transfer": "t1" if kw["patch"] else "",
            "file": Hd.PATCH_NAME,
            "tree": kw["tree"],
        }

    def test_asked_back_from_here_it_comes_home(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        path = self._received(w, m, kw)
        CH.expect(m)
        res = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "mini",
            False,
        )
        assert res["into"] == "back" and res["folder"] == new_of(w), res
        assert res["move"] == m["id"] and res["copy"] == path
        assert CH.outcome(m["id"])["state"] == "landed"

    def test_merges_on_the_record_fall_back(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=True, merges=2)
        res = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "mini",
            True,
        )
        assert res["into"] == "copy" and "2 merges made" in res["why"], res

    def test_an_unconfirmed_sender_gets_a_separate_copy(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=False)
        before = whole(w.repo)
        res = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "mini",
            False,
        )
        assert res["into"] == "copy" and "could not confirm" in res["why"], res
        only_added(before, whole(w.repo))
        assert path in res["words"]

    def test_another_computer_is_not_matched(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=True)
        got = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "studio",
            True,
        )
        assert got == {}

    def test_an_older_sender_without_a_session_name_when_asked_back(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        path = self._received(w, m, kw, from_session="")
        CH.expect(m)
        res = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "mini",
            False,
        )
        assert res["into"] == "back", res

    def test_not_from_the_inbox_is_not_matched(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        with Hd._LOCK:
            Hd._DONE[m["id"]] = m
        CH.expect(m)
        got = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            kw["received"],
            "mini",
            True,
        )
        assert got == {}

    def test_a_move_that_came_home_is_not_matched_again(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        m["came_home"] = {"at": time.time(), "folder": new_of(w)}
        path = self._received(w, m, kw, verified=True)
        got = CH.arrive(
            SimpleNamespace(),
            "x",
            self._handoff(monkeypatch, kw),
            path,
            "mini",
            True,
        )
        assert got == {}


class TestArmReceive:
    """placement_handoff.arm_receive runs the session in the new folder; the
    release says it is back; Reopen of the closed one is refused."""

    def arm(self, w, m, kw, monkeypatch, prepared=None):
        path = TestArrive()._received(w, m, kw, verified=True)
        handoff = TestArrive()._handoff(monkeypatch, kw)
        from datetime import datetime, timezone

        from backend.web.core import worktree_setup as WS

        monkeypatch.setattr(
            WS,
            "start_setup",
            lambda title, repo, wt, *a, **k: (
                prepared if prepared is not None else []
            ).append((title, repo, wt)),
        )
        inst = SimpleNamespace(
            Title="x2",
            Path=path,
            InPlace=True,
            OnWorktreeReady=None,
            GetWorktreePath=lambda: "",
            CreatedAt=datetime.fromtimestamp(time.time() - 5, timezone.utc),
        )
        w.insts["x2"] = inst
        err = Hd.arm_receive(
            inst,
            "x2",
            handoff,
            in_place=True,
            repo_path=path,
            sender="mini",
            sender_verified=True,
        )
        assert err == "", err
        self.path = path
        return inst

    def test_it_runs_in_the_new_folder_and_is_prepared_like_any_new_one(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        prepared = []
        inst = self.arm(w, m, kw, monkeypatch, prepared)
        assert inst.Path == new_of(w)
        rec = Hd.received(HID)
        assert rec["state"] == "applied" and rec["wt"] == new_of(w)
        assert rec["home"]["into"] == "back"
        # The inbox copy is left as it arrived (no patch laid over it).
        assert not os.path.exists(os.path.join(self.path, "notes.md"))
        # What any new worktree session gets, from the main checkout.
        assert prepared == [("x2", os.path.realpath(w.repo), new_of(w))]

    def test_released_it_is_back_and_the_closed_one_is_not_reopened(
        self, w, monkeypatch
    ):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        self.arm(w, m, kw, monkeypatch)
        rec = Hd.received(HID)
        Hd._came_home("x2", rec)
        got = CH.outcome(m["id"])
        assert got["state"] == "back" and got["words"].startswith(
            "x2 is back in its own project, on %s, in %s. %s itself and %s are as "
            "they were." % (BACK, new_of(w), BRANCH, w.wt)
        ), got["words"]
        mv = Hd.move_by_id(m["id"])
        assert mv["came_home"]["folder"] == new_of(w) and mv["came_home"]["old"] == w.wt
        # Running or not, Reopen of the closed one is refused, pointing at
        # the one that came back.
        away = Hd.still_away("x", w.wt)
        assert away and away["here_folder"] == new_of(w)
        assert Hd.still_away_words(away) == (
            "x came back to this computer as x2, in a new folder, %s: open that one"
            % new_of(w)
        )
        del w.insts["x2"]
        away = Hd.still_away("x", w.wt)
        assert "reopen that one from Recently closed" in Hd.still_away_words(away)
        # The folder it left is still the one that move left: the tidy
        # judges it as moved work, the new folder being where it lives on.
        assert Hd.left_from(w.wt)["id"] == m["id"]
        assert Hd.came_home_from(w.wt)["id"] == m["id"]
        assert Hd.came_home_from(new_of(w)) is None

    def test_the_sender_aborts_what_it_made_stays(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        before = whole(w.repo)
        self.arm(w, m, kw, monkeypatch)
        del w.insts["x2"]  # the copy is closed
        Hd.finish_abort(HID, None, "x2")
        only_added(before, whole(w.repo))
        assert w.tip(BACK) and os.path.isdir(new_of(w))
        got = CH.outcome(m["id"])
        assert got["state"] == "stopped" and "so it still runs on mini" in got["words"]
        assert got["short"] == "Bringing x back stopped; it still runs on mini."
        assert try_of(m)["state"] == "stopped"
        assert not Hd.move_by_id(m["id"]).get("came_home")
        assert CH.left_by(new_of(w))["hid"] == HID
