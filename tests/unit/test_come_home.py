"""A session that moved to another computer by bundle, brought back, lands in
its OWN repository, branch and folder (core.come_home; docs/devices.md
"When it comes back").

Every case runs real git on both sides of the trip: the session's worktree
here, the bundle export (core.session_bundle) and its unpack in a stand-in
for the other computer's inbox, work done there, the bundle back and its
unpack in this computer's inbox, then core.come_home. What is pinned:

- a plain return, commits made away (same hashes for the commits it left
  with, the new ones on top with their messages, authors and dates), and
  uncommitted, untracked, deleted, renamed and executable files;
- it falls back, writing nothing, when the folder or the branch here moved
  on, when nothing records the repository, when the repository is gone;
- a folder tidied away gets a new worktree of its repository;
- a stop before any step loses nothing and leaves the next try right;
- a second trip there and back, and a return from an older sender (a move
  record from before this change, a sender the link can't confirm).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.web.core import come_home as CH
from backend.web.core import inbox as Inbox
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L
from backend.web.core import session_bundle as SB

BRANCH = "sess/x"
HID = "abcdef012345"
HID2 = "abcdef678901"
WHO = ["-c", "user.name=Away Person", "-c", "user.email=away@example.invalid"]


def git(cwd, *args, env=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env=dict(os.environ, **(env or {})),
    ).stdout.strip()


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


@pytest.fixture(autouse=True)
def _iso(monkeypatch, tmp_path):
    # This computer's MindFlock home (its inbox) is a scratch folder.
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "mfhome"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    CH._reset_for_tests()
    monkeypatch.setattr(CH, "_STEP", None)
    yield
    CH._reset_for_tests()


class World:
    """This computer's repository and the session's worktree on its branch,
    with a commit of its own and uncommitted work; ``leave()`` moves it away
    by bundle, ``back()`` brings it back by bundle."""

    def __init__(self, tmp):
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
        self.wt = os.path.join(self.tmp, "here", "worktrees", "x")
        git(self.repo, "worktree", "add", "-q", "-b", BRANCH, self.wt, "main")
        write(os.path.join(self.wt, "feature.py"), "def f():\n    return 1\n")
        git(self.wt, "add", "feature.py")
        git(self.wt, "commit", "-q", "-m", "Add the feature")
        self.head = git(self.wt, "rev-parse", "HEAD")
        self.n = 0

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
        exp = SB.export(self.wt, BRANCH, fork, out)
        self.away = os.path.join(self._inbox("there"), "project")
        SB.unpack(exp["path"], self.away, BRANCH)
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
            "remote_title": "x",
            "left_folder": self.wt,
            "left_tree": snap["full_tree"],
            "left_out": snap["left_out"],
            "finished": time.time(),
        }
        if not record_old:
            m.update(
                left_head=git(self.wt, "rev-parse", "HEAD"),
                left_branch=BRANCH,
                left_repo=git(
                    self.wt, "rev-parse", "--path-format=absolute", "--git-common-dir"
                ),
            )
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
        exp = SB.export(self.away, BRANCH, "", out)
        received = os.path.join(self._inbox("here"), "project")
        res = SB.unpack(exp["path"], received, BRANCH)
        patch = ""
        if snap["patch"]:
            patch = os.path.join(out, "handoff.patch")
            with open(patch, "wb") as f:
                f.write(snap["patch"])
        self.sent_tree = snap["tree"]
        return dict(
            received=received,
            received_branch=BRANCH,
            received_head=res["head"],
            tree=snap["tree"],
            patch=patch,
        )

    def state(self):
        return {
            "head": git(self.repo, "rev-parse", "refs/heads/" + BRANCH),
            "status": status(self.wt) if os.path.isdir(self.wt) else None,
            "tree": Hd.tree_of(self.wt) if os.path.isdir(self.wt) else None,
            "refs": git(self.repo, "for-each-ref", "--format=%(refname)", "refs/heads"),
        }


def noted(m):
    return lambda mid, fields: m.update(fields)


@pytest.fixture
def w(tmp_path):
    return World(tmp_path)


# --------------------------------------------------------------------------- #
class TestItComesHome:
    def test_plain_return_lands_in_its_own_folder(self, w):
        w.dirty()
        m = w.leave()
        before = w.state()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "original", res
        assert res["folder"] == w.wt and res["added"] == 0
        after = w.state()
        # Nothing made away: the branch and the work are exactly as they left.
        assert after["head"] == before["head"] == w.head
        assert after["tree"] == before["tree"] == w.sent_tree
        assert read(os.path.join(w.wt, "app.py")) == "print('v2, not committed')\n"
        # The ignored file it had is still there, untouched.
        assert read(os.path.join(w.wt, "build", "out.o")) == "ignored\n"
        assert "came back as a separate copy" not in CH.words(dict(res, title="x"))

    def test_commits_made_away_go_on_top_same_hashes_below(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "original" and res["added"] == 1, res
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        # The commits it left with keep their hashes; the new one is on top.
        assert git(w.repo, "rev-parse", tip + "^") == w.head
        assert git(
            w.repo, "log", "-1", "--format=%an|%ae|%ad|%cd", "--date=raw", tip
        ) == ("Away Person|away@example.invalid|1767000000 +0100|1767000100 +0100")
        raw = git(w.repo, "cat-file", "commit", tip)
        assert raw.endswith("Work done away\n\nWith a body.")
        assert subprocess.run(
            ["git", "cat-file", "commit", tip], cwd=w.repo, capture_output=True
        ).stdout.endswith(b"With a body.\n")
        assert read(os.path.join(w.wt, "away.py")) == "made away\n"
        # The folder is on the new tip; its own work back uncommitted.
        assert git(w.wt, "rev-parse", "HEAD") == tip
        assert Hd.tree_of(w.wt) == w.sent_tree
        # Written first under refs of its own, and the move record knows
        # where the folder stands now.
        assert git(w.repo, "rev-parse", CH.HOME_REF + HID) == tip
        assert git(w.repo, "rev-parse", CH.LEFT_REF + HID)
        assert m["left_head"] == tip and m["left_tree"] == w.sent_tree

    def test_uncommitted_untracked_deleted_renamed_and_exec_files(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "original", res
        st = status(w.wt)
        assert st.get("app.py") == " M"  # edited, unstaged
        assert st.get("notes.md") == "??"  # new, untracked
        assert st.get("old.txt") == " D"  # deleted
        assert st.get("a.txt") == " D" and st.get("b.txt") == "??"  # renamed
        assert read(os.path.join(w.wt, "notes.md")) == "# untracked, edited away\n"
        assert is_exec(os.path.join(w.wt, "run.sh"))
        assert git(w.wt, "ls-files", "-s", "run.sh").startswith("100755")

    def test_an_exec_bit_and_a_new_exec_file_committed_before_leaving(self, w):
        os.chmod(os.path.join(w.wt, "app.py"), 0o755)
        write(os.path.join(w.wt, "tool.sh"), "#!/bin/sh\n", 0o755)
        git(w.wt, "add", "-A")
        git(w.wt, "commit", "-q", "-m", "exec bits")
        w.head = git(w.wt, "rev-parse", "HEAD")
        m = w.leave()
        w.work_away(also_dirty=False)
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "original", res
        assert is_exec(os.path.join(w.wt, "app.py"))
        assert is_exec(os.path.join(w.wt, "tool.sh"))
        assert git(w.wt, "status", "--porcelain") == ""


class TestItFallsBack:
    def _fallback(self, w, m, why_part):
        before = w.state()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "copy", res
        assert why_part in res["why"], res["why"]
        assert w.state() == before  # nothing in the folder or branch changed
        return res

    def test_the_folder_here_changed_since_it_left(self, w):
        w.dirty()
        m = w.leave()
        write(os.path.join(w.wt, "app.py"), "someone typed here meanwhile\n")
        res = self._fallback(w, m, "changed since it left")
        assert read(os.path.join(w.wt, "app.py")) == "someone typed here meanwhile\n"
        words = CH.words(dict(res, title="x", copy="/inbox/x", own=w.wt))
        assert "separate copy in /inbox/x" in words and w.wt in words
        assert "Nothing in its own folder was changed" in words

    def test_the_branch_here_moved_on(self, w):
        w.dirty()
        m = w.leave()
        git(w.wt, "commit", "-q", "--allow-empty", "-m", "made here meanwhile")
        self._fallback(w, m, "moved on since it left")

    def test_the_folder_is_on_another_branch(self, w):
        m = w.leave()
        git(w.wt, "checkout", "-q", "-b", "other")
        self._fallback(w, m, "on the branch other now")

    def test_an_older_record_and_a_folder_on_another_branch(self, w):
        """No left_branch recorded: the folder's branch must still be the
        one that came back."""
        m = w.leave(record_old=True)
        git(w.wt, "checkout", "-q", "-b", "other")
        self._fallback(w, m, "not other, the one its folder is on")

    def test_a_secret_stayed_here(self, w):
        w.dirty()
        m = w.leave()
        m["left_out"] = [".env"]
        self._fallback(w, m, "stayed here as secrets")

    def test_a_file_in_the_way_is_never_overwritten(self, w):
        """Made away at a path where this folder has an ignored file."""
        m = w.leave()
        write(os.path.join(w.away, "build", "out.o"), "committed away\n")
        git(w.away, "add", "-f", "build/out.o")
        git(w.away, *WHO, "commit", "-q", "-m", "commit a built file")
        write(os.path.join(w.wt, "build", "out.o"), "mine, ignored\n")
        self._fallback(w, m, "would not lay")
        assert read(os.path.join(w.wt, "build", "out.o")) == "mine, ignored\n"

    def test_commits_that_do_not_start_from_its_own(self, w):
        m = w.leave()
        # The away copy's history rewritten: its first commits no longer match.
        git(w.away, *WHO, "commit", "-q", "--amend", "-m", "rewritten there")
        self._fallback(w, m, "do not start from the ones it left with")

    def test_a_branch_that_moves_mid_way_is_put_back(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        before = w.state()

        def step(name):
            if name == "branch":
                git(w.wt, "update-ref", "refs/heads/" + BRANCH, w.head + "^")

        monkeypatch.setattr(CH, "_STEP", step)
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **kw)
        assert res["into"] == "copy" and "moved while" in res["why"], res
        assert res["undone"] is True
        # The folder's files are back as they were (the branch is whatever
        # moved it: not ours to touch).
        assert Hd.tree_of(w.wt) == before["tree"]
        assert git(w.repo, "rev-parse", "refs/heads/" + BRANCH) == git(
            w.repo, "rev-parse", w.head + "^"
        )


class TestTidiedAway:
    def test_a_tidied_folder_gets_a_new_worktree(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        kw = w.back()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **kw)
        assert res["into"] == "new_worktree" and res["applied"] is False, res
        new = res["folder"]
        assert new == w.wt + "-back-" + HID[:8] and os.path.isdir(new)
        assert not os.path.exists(w.wt)
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        assert git(w.repo, "rev-parse", tip + "^") == w.head
        assert git(new, "rev-parse", "--abbrev-ref", "HEAD") == BRANCH
        # The uncommitted work then arrives the usual way (receive_now).
        Hd.apply_patch(new, kw["patch"])
        assert Hd.tree_of(new) == w.sent_tree
        assert m["left_folder"] == new
        assert "new folder" in CH.words(dict(res, title="x"))

    def test_the_repository_is_gone(self, w):
        m = w.leave()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        shutil.move(w.repo, w.repo + "-elsewhere")
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "copy" and "is gone" in res["why"], res
        assert "repository" in res["why"]

    def test_tidied_and_the_move_did_not_record_its_repository(self, w):
        m = w.leave(record_old=True)
        git(w.repo, "worktree", "remove", "--force", w.wt)
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "copy" and "did not record" in res["why"], res

    def test_tidied_and_the_branch_is_checked_out_elsewhere(self, w):
        m = w.leave()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        other = os.path.join(w.tmp, "here", "other")
        git(w.repo, "worktree", "add", "-q", other, BRANCH)
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "copy" and "checked out in" in res["why"], res


class Stop(BaseException):
    """A stop: the process dies here; nothing after it runs."""


FOLDER_STEPS = [
    "choose",
    "import",
    "align",
    "pin",
    "files",
    "index",
    "check",
    "branch",
    "done",
]


class TestAStopLosesNothing:
    @pytest.mark.parametrize("at", FOLDER_STEPS)
    def test_stop_before_each_step_then_try_again(self, w, monkeypatch, at):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        t0 = Hd.tree_of(w.wt)

        def step(name):
            if name == at:
                raise Stop(name)

        monkeypatch.setattr(CH, "_STEP", step)
        with pytest.raises(Stop):
            CH.come_home(m, hid=HID, title="x", note=noted(m), **kw)
        monkeypatch.setattr(CH, "_STEP", None)
        # Nothing lost: the commits it left with are still the branch's, the
        # folder holds either what it had or what came back, and every new
        # commit is under refs of its own.
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        home = subprocess.run(
            ["git", "rev-parse", "-q", "--verify", CH.HOME_REF + HID],
            cwd=w.repo,
            capture_output=True,
            text=True,
        ).stdout.strip()
        assert tip in (w.head, home)
        assert bool(home) == (at not in ("choose", "import"))
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", w.head, tip], cwd=w.repo, check=True
        )
        assert Hd.tree_of(w.wt) in (t0, w.sent_tree)
        # The next try (a new return of the same move) comes home, or falls
        # back without touching anything.
        before = w.state()
        res = CH.come_home(m, hid=HID2, title="x", note=noted(m), **kw)
        if res["into"] == "original":
            assert Hd.tree_of(w.wt) == w.sent_tree
            assert git(w.wt, "log", "-1", "--format=%s") == "Work done away"
        else:
            assert w.state() == before, res
            assert at in ("index", "check", "branch"), res  # files changed, branch not
        if at in ("choose", "import", "align", "pin", "files", "done"):
            assert res["into"] == "original", res

    @pytest.mark.parametrize("at", ["branch", "worktree", "done"])
    def test_stop_in_a_tidied_return(self, w, monkeypatch, at):
        m = w.leave()
        w.work_away()
        git(w.repo, "worktree", "remove", "--force", w.wt)
        kw = w.back()

        def step(name):
            if name == at:
                raise Stop(name)

        monkeypatch.setattr(CH, "_STEP", step)
        with pytest.raises(Stop):
            CH.come_home(m, hid=HID, title="x", note=noted(m), **kw)
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", w.head, tip], cwd=w.repo, check=True
        )
        assert git(w.repo, "rev-parse", CH.HOME_REF + HID)


class TestTripsAndSenders:
    def test_a_second_trip_there_and_back(self, w):
        w.dirty()
        m = w.leave()
        w.work_away()
        assert CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())[
            "into"
        ] == ("original")
        first_tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        # It works here a little, then leaves again — now IN PLACE in its
        # folder (the came-home session), so no fork point.
        write(os.path.join(w.wt, "second.txt"), "second trip\n")
        m2 = w.leave(in_place=True)
        write(os.path.join(w.away, "third.txt"), "made on the second trip\n")
        git(w.away, "add", "third.txt")
        git(w.away, *WHO, "commit", "-q", "-m", "Second trip work")
        res = CH.come_home(m2, hid=HID2, title="x", note=noted(m2), **w.back())
        assert res["into"] == "original" and res["added"] == 1, res
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        assert git(w.repo, "rev-parse", tip + "^") == first_tip
        assert git(w.repo, "rev-parse", first_tip + "^") == w.head
        assert read(os.path.join(w.wt, "second.txt")) == "second trip\n"
        assert Hd.tree_of(w.wt) == w.sent_tree

    def test_a_move_recorded_before_this_change(self, w):
        """No left_head / left_branch / left_repo on the record: with its
        folder still there, the folder's branch is the one to match."""
        w.dirty()
        m = w.leave(record_old=True)
        w.work_away()
        res = CH.come_home(m, hid=HID, title="x", note=noted(m), **w.back())
        assert res["into"] == "original" and res["added"] == 1, res
        tip = git(w.repo, "rev-parse", "refs/heads/" + BRANCH)
        assert git(w.repo, "rev-parse", tip + "^") == w.head


# --------------------------------------------------------------------------- #
# arrive: matched to the move by what this computer recorded
# --------------------------------------------------------------------------- #
class TestArrive:
    def _received(self, w, m, kw, *, from_session="x", verified=False):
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
            SimpleNamespace(), "x", self._handoff(monkeypatch, kw), path, "mini", False
        )
        assert res["into"] == "original" and res["folder"] == w.wt, res
        assert res["move"] == m["id"] and res["copy"] == path
        assert CH.outcome(m["id"])["into"] == "original"
        assert "back in its own folder" in res["words"]

    def test_verified_from_the_computer_it_went_to(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=True)
        res = CH.arrive(
            SimpleNamespace(), "x", self._handoff(monkeypatch, kw), path, "mini", True
        )
        assert res["into"] == "original", res
        # Not asked from here: the log says it went back, with the words.
        rows = [json.loads(x) for x in open(os.environ["MINDFLOCK_PLACEMENT_LOG"])]
        assert any(r["kind"] == "move.undone" and w.wt in r["reason"] for r in rows)

    def test_an_unconfirmed_sender_gets_a_separate_copy(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=False)
        before = w.state()
        res = CH.arrive(
            SimpleNamespace(), "x", self._handoff(monkeypatch, kw), path, "mini", False
        )
        assert res["into"] == "copy" and "could not confirm" in res["why"], res
        assert w.state() == before
        assert path in res["words"] and w.wt in res["words"]

    def test_another_computer_is_not_matched(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        path = self._received(w, m, kw, verified=True)
        assert (
            CH.arrive(
                SimpleNamespace(),
                "x",
                self._handoff(monkeypatch, kw),
                path,
                "studio",
                True,
            )
            == {}
        )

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
            SimpleNamespace(), "x", self._handoff(monkeypatch, kw), path, "mini", False
        )
        assert res["into"] == "original", res

    def test_not_from_the_inbox_is_not_matched(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        with Hd._LOCK:
            Hd._DONE[m["id"]] = m
        CH.expect(m)
        assert (
            CH.arrive(
                SimpleNamespace(),
                "x",
                self._handoff(monkeypatch, kw),
                kw["received"],
                "mini",
                True,
            )
            == {}
        )

    def test_a_move_that_came_home_is_not_matched_again(self, w, monkeypatch):
        m = w.leave()
        kw = w.back()
        m["came_home"] = {"at": time.time()}
        path = self._received(w, m, kw, verified=True)
        assert (
            CH.arrive(
                SimpleNamespace(),
                "x",
                self._handoff(monkeypatch, kw),
                path,
                "mini",
                True,
            )
            == {}
        )


class TestArmReceive:
    """placement_handoff.arm_receive runs the session in its own folder."""

    def test_the_session_runs_in_its_own_folder(self, w, monkeypatch):
        w.dirty()
        m = w.leave()
        w.work_away()
        kw = w.back()
        path = TestArrive()._received(w, m, kw, verified=True)
        handoff = TestArrive()._handoff(monkeypatch, kw)
        from datetime import datetime, timezone

        inst = SimpleNamespace(
            Title="x",
            Path=path,
            OnWorktreeReady=None,
            CreatedAt=datetime.fromtimestamp(time.time() - 5, timezone.utc),
        )
        monkeypatch.setattr(
            Hd,
            "_srv",
            lambda: SimpleNamespace(ENGINE=SimpleNamespace(instances={"x": inst})),
        )
        err = Hd.arm_receive(
            inst,
            "x",
            handoff,
            in_place=True,
            repo_path=path,
            sender="mini",
            sender_verified=True,
        )
        assert err == "", err
        assert inst.Path == w.wt
        rec = Hd.received(HID)
        assert rec["state"] == "applied" and rec["wt"] == w.wt
        assert rec["home"]["into"] == "original"
        # The inbox copy is left as it arrived (no patch laid over it).
        assert not os.path.exists(os.path.join(path, "notes.md"))
        # While it runs here, the closed one is not reopened in the same folder.
        m_now = Hd.finished_moves()[0]
        Hd.note_move(m_now["id"], came_home={"at": time.time(), "folder": w.wt})
        away = Hd.still_away("x", w.wt)
        assert away and away["here_as"] == "x" and away["device"] == ""
        assert "came back to this computer" in Hd.still_away_words(away)
        assert Hd.left_from(w.wt) is None
