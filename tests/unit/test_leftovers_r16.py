"""Judge 15's rulings X1-X5 and its two person-checks, by their premises.

X1: only refs/heads, refs/tags and MindFlock's pins (kept/, held/) hold a
commit; every other ref MindFlock owns is deleted or moved through
``holding.move_ref``, which keeps the old value first. X2: Forget keeps
what was staged and leaves git's note to git; a folder found in the holding
folder with no record is a row. X3: a repository is not put away while a
note in it belongs to a live record; Commits kept always names a
repository that exists. X4: one Commits kept row per held record. X5: in
the agent pane what descends from the agent is the agent's; a Delete names
whatever would keep running in the folder that moves.

Each test has its own MindFlock home and Trash (``env``); tmux runs on a
scratch server under the short temp root (tests/short_tmp.py).
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401
from tests.unit.test_leftovers_r13 import _admin, _aged_gc, _has, _worktree
from tests.unit.test_leftovers_r14 import scratch_tmux  # noqa: F401


def _rec(hid):
    return holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))


def _sha(repo, ref):
    cp = subprocess.run(
        ["git", "-C", repo, "rev-parse", "-q", "--verify", ref],
        capture_output=True,
        text=True,
    )
    return cp.stdout.strip() if cp.returncode == 0 else ""


def _kept_refs(repo):
    out = git(repo, "for-each-ref", "--format=%(refname)", "refs/mindflock/kept")
    return [r for r in out.split() if r]


def _side_commit(env, name="side", text="only one ref will hold this\n"):
    """A commit on a branch, the branch then deleted by hand: on no ref."""
    repo = env["repo"]
    git(repo, "checkout", "-q", "-b", name)
    c = commit(repo, name + ".txt", text)
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-q", "-D", name)
    return c


# --- X1: what holds a commit, and the one door for MindFlock's other refs -------


def test_x1_only_branches_tags_and_pins_hold_a_commit(env):
    repo = env["repo"]
    c = _side_commit(env)
    for ref in (
        "refs/remotes/origin/x",
        "refs/mindflock/flights/f/s",
        "refs/mindflock/pr/7",
        "refs/mindflock/home/h",
        "refs/mindflock/merged/20260101/x",
    ):
        git(repo, "update-ref", ref, c)
        assert not holding.held_by(repo, c), ref
        git(repo, "update-ref", "-d", ref)
    for ref in (
        "refs/heads/keep",
        "refs/tags/keep",
        "refs/mindflock/kept/a",
        "refs/mindflock/held/b",
    ):
        git(repo, "update-ref", ref, c)
        assert holding.held_by(repo, c), ref
        assert not holding.held_by(repo, c, but=(ref,)), ref
        git(repo, "update-ref", "-d", ref)
    assert holding.HOLDERS == (
        "refs/heads",
        "refs/tags",
        "refs/mindflock/kept",
        "refs/mindflock/held",
    )


def test_x1_a_branch_moved_off_a_commit_only_a_pr_ref_holds_is_pinned(env):
    repo = env["repo"]
    git(repo, "checkout", "-q", "-b", "u/pr")
    t = commit(repo, "pr.txt", "the PR head\n")
    git(repo, "checkout", "-q", "main")
    git(repo, "update-ref", "refs/mindflock/pr/7", t)
    ok, why = holding.move_branch(
        repo, "u/pr", "main", "refresh", how="ref", label="pr-refresh"
    )
    assert ok, why
    assert any(_sha(repo, r) == t for r in _kept_refs(repo))


def test_x1_move_ref_deletes_after_keeping_what_only_it_holds(env):
    repo = env["repo"]
    c = _side_commit(env)
    git(repo, "update-ref", "refs/mindflock/flights/f1/s1", c)
    ok, why = holding.move_ref(
        repo, "refs/mindflock/flights/f1/s1", "", "the route went", label="checkpoint"
    )
    assert ok, why
    assert not _sha(repo, "refs/mindflock/flights/f1/s1")
    kept = [r for r in _kept_refs(repo) if _sha(repo, r) == c]
    assert kept and kept[0].startswith("refs/mindflock/kept/checkpoint-tip-")
    assert any(p["sha"] == c for p in holding.kept_pins(flat=True))
    _aged_gc(repo)
    assert _has(os.path.join(repo, ".git"), c)


def test_x1_move_ref_keeps_nothing_a_branch_already_holds(env):
    repo = env["repo"]
    head = _sha(repo, "HEAD")
    git(repo, "update-ref", "refs/mindflock/flights/f1/s1", head)
    ok, _ = holding.move_ref(repo, "refs/mindflock/flights/f1/s1", "", "the route went")
    assert ok and _kept_refs(repo) == []


def test_x1_move_ref_moving_on_keeps_the_old_value_unless_the_new_one_has_it(env):
    repo = env["repo"]
    a = _side_commit(env, "a")
    git(repo, "update-ref", "refs/mindflock/pr/7", a)
    # Fetched again after a force-push: the old head is not in the new one.
    b = _side_commit(env, "b")
    ok, _ = holding.move_ref(
        repo, "refs/mindflock/pr/7", b, "fetched again", expect=a, label="pr-head"
    )
    assert ok and _sha(repo, "refs/mindflock/pr/7") == b
    assert [r for r in _kept_refs(repo) if _sha(repo, r) == a]
    # A plain push on top: the old head is in the new one's history.
    git(repo, "checkout", "-q", "-b", "c", b)
    c = commit(repo, "c.txt", "on top\n")
    git(repo, "checkout", "-q", "main")
    git(repo, "branch", "-q", "-D", "c")
    before = len(_kept_refs(repo))
    ok, _ = holding.move_ref(repo, "refs/mindflock/pr/7", c, "fetched again", expect=b)
    assert ok and len(_kept_refs(repo)) == before


def test_x1_move_ref_refuses_a_ref_that_moved_meanwhile(env):
    repo = env["repo"]
    a = _side_commit(env, "a")
    git(repo, "update-ref", "refs/mindflock/pr/7", a)
    ok, why = holding.move_ref(repo, "refs/mindflock/pr/7", "", "x", expect="0" * 40)
    assert not ok and "moved" in why
    assert _sha(repo, "refs/mindflock/pr/7") == a


def test_x1_a_checkpoint_taken_again_keeps_the_one_before(env, monkeypatch):
    from backend.web.core import flight_driver
    from backend.web.core.flight_kinds import checkpoint

    repo = env["repo"]
    w = _worktree(env, "w-cp")
    first = commit(w, "a.txt", "first\n")
    flight, step = {"id": "f9", "name": "route"}, {"id": "s1"}
    monkeypatch.setattr(flight_driver, "worktree_of", lambda f: w)
    d1 = checkpoint._take(flight, step)
    assert d1["sha"] == first
    git(w, "reset", "-q", "--hard", "HEAD~1")
    second = commit(w, "b.txt", "second\n")
    checkpoint._take(flight, step)
    assert _sha(repo, d1["ref"]) == second
    assert [r for r in _kept_refs(repo) if _sha(repo, r) == first]


def test_x1_a_merged_pin_of_the_same_name_and_day_is_never_overwritten(env):
    from backend.web.core import branch_tidy

    repo = env["repo"]
    a, b = _side_commit(env, "a"), _side_commit(env, "b")
    ref = branch_tidy.PIN_PREFIX + "20261231/u/x"
    assert branch_tidy._new_pin(repo, ref, a) == ref
    assert branch_tidy._new_pin(repo, ref, b) == ref + "-2"
    assert branch_tidy._new_pin(repo, ref, a) == ref
    assert _sha(repo, ref) == a and _sha(repo, ref + "-2") == b


def test_x1_an_expired_merged_pin_only_a_remote_holds_is_kept_not_dropped(env):
    from backend.web.core import branch_tidy

    repo = env["repo"]
    c = _side_commit(env)
    ref = branch_tidy.PIN_PREFIX + "20200101/u/old"
    git(repo, "update-ref", ref, c)
    assert branch_tidy._drop_ref(repo, ref, c, "an expired pin")
    assert not _sha(repo, ref)
    assert [r for r in _kept_refs(repo) if _sha(repo, r) == c]


# --- X2: Forget keeps what was staged; git's note is left to git ---------------


def _trash_staged(env, name):
    repo = env["repo"]
    w = _worktree(env, name)
    commit(w, "a.txt", "committed\n")
    write(os.path.join(w, "s.txt"), "staged only\n")
    git(w, "add", "s.txt")
    blob = git(w, "rev-parse", ":s.txt").strip()
    rec, err = holding.put(w, "t", repo=repo)
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])
    return rec, blob


def test_x2_forget_keeps_what_was_staged_as_a_commit(env):
    repo = env["repo"]
    rec, blob = _trash_staged(env, "w-st")
    row = [r for r in holding.lost() if r["id"] == rec["id"]][0]
    assert row["repo"] == repo
    assert holding.forget(rec["id"], row["name"]) == ""
    staged = [p for p in holding.kept_pins(flat=True) if p["from"] == "staged"]
    assert len(staged) == 1 and staged[0]["ref"].endswith("/staged")
    msg = git(repo, "log", "-1", "--format=%s", staged[0]["sha"]).strip()
    assert msg.startswith("w-st-staged")
    assert git(repo, "rev-parse", staged[0]["sha"] + ":s.txt").strip() == blob
    _aged_gc(repo)
    assert subprocess.run(["git", "-C", repo, "cat-file", "-e", blob]).returncode == 0


def test_x2_nothing_staged_beyond_head_keeps_no_staged_commit(env):
    repo = env["repo"]
    w = _worktree(env, "w-clean")
    commit(w, "a.txt", "committed\n")
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])
    assert holding.forget(rec["id"], "w-clean") == ""
    assert not [p for p in holding.kept_pins(flat=True) if p["from"] == "staged"]


def test_x2_forget_removes_the_note_and_a_folder_put_back_is_a_stray_row(env):
    """Forget means gone (the owner's rule, 2027-01-02, over judge 15 X2's
    "left to git" so ``git worktree repair`` could bring it back): git's one
    note goes at Forget. A folder that turns up again in the holding folder
    is a stray row, its files kept, moved to the Trash only by a press."""
    repo = env["repo"]
    rec, _ = _trash_staged(env, "w-back")
    admin = _admin(repo, "w-back")
    assert holding.forget(rec["id"], "w-back") == ""
    assert not os.path.isdir(admin)
    assert "prunable" not in git(repo, "worktree", "list", "--porcelain")
    # The folder turns up again where MindFlock had it: a row.
    os.makedirs(rec["folder"])
    write(os.path.join(rec["folder"], "f.txt"), "found again\n")
    strays = holding.summary()["strays"]
    assert [s["name"] for s in strays] == ["w-back"]
    assert strays[0]["words"] == "w-back: a folder without its git record"


def test_x2_a_stray_folder_moves_to_the_trash_only_with_its_name(env):
    folder = os.path.join(holding.root(), "20261231-000000_ab_cd", "lost")
    os.makedirs(folder)
    write(os.path.join(folder, "f.txt"), "mine\n")
    row = holding.strays()[0]
    assert row["id"] == "20261231-000000_ab_cd/lost"
    assert holding.empty_stray(row["id"], "other")[1] == holding.K_NOT_SEEN_NAME
    n, why = holding.empty_stray(row["id"], "lost")
    assert why == "" and not os.path.exists(folder)
    assert not os.path.exists(os.path.dirname(folder))
    trash = os.environ["MINDFLOCK_TRASH_DIR"]
    assert open(os.path.join(trash, "files", "lost", "f.txt")).read() == "mine\n"
    assert holding.strays() == []


def test_x2_a_record_folder_being_written_is_no_stray(env):
    d = os.path.join(holding.root(), "20261231-000000_ab_ef")
    os.makedirs(os.path.join(d, "x"))
    write(os.path.join(d, ".held.json.1.tmp"), "{}")
    assert holding.strays() == []


# --- X3: a repository whose worktree note a live record names stays -----------


def _clone_with_worktree(env, name="w-of-c"):
    clone = os.path.join(env["root"], "c")
    git(env["tmp"], "clone", "-q", env["repo"], clone)
    w = os.path.join(env["root"], name)
    git(clone, "worktree", "add", "-q", "-b", "u/" + name, w)
    commit(w, "w.txt", "the worktree's own commit\n")
    commit(w, "x.txt", "only its reflog will have this\n")
    git(w, "reset", "-q", "--hard", "HEAD~1")
    return clone, w


def _sentences_true():
    """Every repository a row names exists at that path (W5's sentence)."""
    s = holding.summary()
    for p in s["kept_pins"]:
        for m in p.get("members") or [p]:
            assert os.path.isdir(m["repo"]), m
    for r in s["lost"]:
        assert not r["repo"] or os.path.isdir(r["repo"]), r
    for h in s["items"]:
        for word in (h.get("commits") or "").split():
            if word.startswith("/") and "held" not in word:
                assert os.path.exists(word.rstrip(",.")), h


@pytest.mark.parametrize("steps", ["held", "trashed", "lost", "forgot"])
def test_x3_put_of_the_clone_after_each_step_of_its_worktree(env, steps):
    clone, w = _clone_with_worktree(env)
    rec, err = holding.put(w, "t", repo=clone)
    assert rec and not err, err
    if steps != "held":
        assert holding.empty(rec["id"])[1] == ""
    if steps in ("lost", "forgot"):
        shutil.rmtree(_rec(rec["id"])["trash_path"])
    if steps == "forgot":
        assert holding.forget(rec["id"], "w-of-c") == ""
    _sentences_true()
    rec2, why = holding.put(clone, "the session was deleted")
    if steps in ("lost", "forgot"):
        # The record is gone (an emptied Trash is forgotten by the first look
        # at Left over: the owner's rule, 2027-01-02) and so is its note: the
        # clone may go, and the rows of its pins name where it is now.
        assert rec2 and not why, why
        assert [p for p in holding.kept_pins(flat=True)]
        _sentences_true()
        assert all(
            p["repo"].startswith(holding.root()) for p in holding.kept_pins(flat=True)
        )
        assert holding.put_back(rec2["id"])[1] == ""
        _sentences_true()
        assert all(p["repo"].startswith(clone) for p in holding.kept_pins(flat=True))
    else:
        assert rec2 is None and "w-of-c" in why, why
        assert os.path.isdir(os.path.join(clone, ".git"))
        _sentences_true()


def test_x3_a_clone_in_the_trash_takes_its_rows_with_it(env):
    clone, w = _clone_with_worktree(env)
    rec, _ = holding.put(w, "t", repo=clone)
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])
    assert holding.forget(rec["id"], "w-of-c") == ""
    assert holding.kept_pins(flat=True)
    rec2, _ = holding.put(clone, "the session was deleted")
    assert holding.empty(rec2["id"])[1] == ""
    assert holding.kept_pins() == []
    _sentences_true()


# --- X4: one Commits kept row per held record ----------------------------------


def _amended(env, n=12):
    repo = env["repo"]
    w = _worktree(env, "w-amend")
    commit(w, "f.txt", "v0\n")
    for i in range(n):
        write(os.path.join(w, "f.txt"), "v%d\n" % (i + 1))
        git(w, "commit", "-q", "-a", "--amend", "-m", "amend %d" % i)
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])
    assert holding.forget(rec["id"], "w-amend") == ""
    return rec


def test_x4_one_row_one_drop_per_record(env):
    repo = env["repo"]
    rec = _amended(env)
    rows = holding.kept_pins()
    assert len(rows) == 1, rows
    g = rows[0]
    assert g["group"] == rec["id"] and g["ref"] == "group:" + rec["id"]
    assert g["count"] == len(g["members"]) >= 12
    assert g["only"] >= 12
    assert g["words"] == "w-amend: %d commits from its history" % g["only"]
    # amend 11 is the branch's tip (nothing to keep): amend 10 is the newest
    # commit only the group holds.
    assert g["newest"] == "amend 10"
    assert len(holding.kept_pins(flat=True)) == g["count"]
    assert holding.drop_kept_group(rec["id"], seen=g["only"] - 1) == (
        holding.K_MORE_IN_GROUP % ("%d commits" % g["only"])
    )
    assert holding.drop_kept_group(rec["id"], seen=g["only"]) == ""
    assert holding.kept_pins() == [] and _kept_refs(repo) == []
    assert holding.drop_kept_group(rec["id"], seen=0) == holding.K_NO_GROUP


def test_x4_pins_of_no_record_stay_single_rows(env):
    repo = env["repo"]
    for name in ("a", "b"):
        git(repo, "checkout", "-q", "-b", "u/" + name)
        commit(repo, name + ".txt", name + "\n")
        git(repo, "checkout", "-q", "main")
        holding.move_branch(repo, "u/" + name, "", "tidy", how="delete", label="tidy")
    rows = holding.kept_pins()
    assert len(rows) == 2 and not any(r.get("group") for r in rows)


def test_x4_the_drop_route_takes_a_group(env, monkeypatch):
    import asyncio

    from backend.web.routes import cleanup

    async def _yes(request):
        return True

    monkeypatch.setattr(cleanup, "_owner", _yes)
    rec = _amended(env, 3)
    g = holding.kept_pins()[0]
    drop = cleanup.post_leftovers_drop_pin
    r = asyncio.run(drop(None, {"group": rec["id"], "seen": max(0, g["only"] - 1)}))
    assert r.status_code == 409 and holding.kept_pins()
    r = asyncio.run(drop(None, {"group": rec["id"], "seen": g["only"]}))
    assert r.status_code == 200, r.body
    assert holding.kept_pins() == []
    r = asyncio.run(drop(None, {"group": "", "seen": 0}))
    assert r.status_code == 400


# --- X5: the agent pane's own, and what would run on in the moved folder -------


CHILD_THEN_ORPHAN = r"""
import os, subprocess, sys, time
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)", sys.argv[1]],
                     start_new_session=True)
open(sys.argv[2], "w").write(str(p.pid))
time.sleep(float(sys.argv[3]))
"""


def test_x5_a_tool_command_in_its_own_session_is_the_agents(tmp_path):
    from backend.web.core import session_reap

    mark, pidf = "mf-r16-tool-" + tmp_path.name[-6:], str(tmp_path / "p")
    root = subprocess.Popen(
        [sys.executable, "-c", CHILD_THEN_ORPHAN, mark, pidf, "60"],
        start_new_session=True,
    )
    try:
        for _ in range(100):
            if os.path.exists(pidf) and open(pidf).read():
                break
            time.sleep(0.1)
        child = int(open(pidf).read())
        cap = session_reap.capture([root.pid])
        assert child in {r["pid"] for r in cap["tree"]}
        assert child not in set(cap["detached"])
        # The Shell tab's rule is as it was: another session is detached there.
        cap = session_reap.capture([root.pid], ttys={root.pid: ""})
        assert child in set(cap["detached"])
    finally:
        for p in (locals().get("child"), root.pid):
            try:
                os.kill(int(p), signal.SIGKILL)
            except (OSError, TypeError):
                pass
        root.wait(timeout=5)


def test_x5_a_nohup_child_of_the_agent_is_detached(tmp_path):
    from backend.web.core import session_reap

    pidf = str(tmp_path / "p")
    script = (
        "import subprocess, sys, time\n"
        "p = subprocess.Popen(['nohup', sys.executable, '-c', 'import time; time.sleep(120)'],"
        " stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "open(%r, 'w').write(str(p.pid))\n"
        "time.sleep(60)\n" % pidf
    )
    root = subprocess.Popen([sys.executable, "-c", script], start_new_session=True)
    child = 0
    try:
        for _ in range(100):
            if os.path.exists(pidf) and open(pidf).read():
                child = int(open(pidf).read())
                if session_reap.hup_ignored(child):
                    break
            time.sleep(0.1)
        cap = session_reap.capture([root.pid])
        assert child in set(cap["detached"]), cap
    finally:
        for p in (child, root.pid):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        root.wait(timeout=5)


def test_x5_a_reparented_descendant_seen_earlier_is_still_the_agents(tmp_path):
    """The agent's tool shell ends and its child is reparented (to init /
    launchd): what was seen in the tree, with its start time, is still
    taken into it — and a process with another start time is not."""
    from backend.web.core import session_reap

    pidf = str(tmp_path / "p")
    root = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
    )
    mid = subprocess.Popen(
        [sys.executable, "-c", CHILD_THEN_ORPHAN, "x", pidf, "1"],
        start_new_session=True,
    )
    child = 0
    try:
        for _ in range(100):
            if os.path.exists(pidf) and open(pidf).read():
                child = int(open(pidf).read())
                break
            time.sleep(0.1)
        start = session_reap._start_now(child)
        mid.wait(timeout=10)  # its parent ended: reparented
        cap = session_reap.capture([root.pid])
        assert child not in {r["pid"] for r in cap["tree"]}
        cap = session_reap.capture([root.pid], known={child: start})
        assert child in {r["pid"] for r in cap["tree"]}
        cap = session_reap.capture([root.pid], known={child: start - 1000})
        assert child not in {r["pid"] for r in cap["tree"]}
    finally:
        for p in (child, root.pid):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        root.wait(timeout=5)


def test_x5_remember_keeps_what_the_agent_pane_ran(scratch_tmux, tmp_path):
    from backend.web.core import session_reap

    t = scratch_tmux
    pidf = str(tmp_path / "p")
    script = str(tmp_path / "agent.py")
    with open(script, "w") as f:
        f.write(CHILD_THEN_ORPHAN)
    t["tmux"](
        "new-session",
        "-d",
        "-s",
        "mfr16_agent",
        "-x",
        "80",
        "-y",
        "20",
        "%s %s x %s 3" % (sys.executable, script, pidf),
    )
    child = 0
    for _ in range(100):
        if os.path.exists(pidf) and open(pidf).read():
            child = int(open(pidf).read())
            break
        time.sleep(0.1)
    assert child
    t["started"].append(child)
    try:
        assert session_reap.remember("mfr16_agent") >= 1
        assert child in session_reap.seen("mfr16_agent")
        session_reap.remember_all(["other"])  # a session that went: let go
        assert session_reap.seen("mfr16_agent") == {}
        session_reap.remember("mfr16_agent")
    finally:
        session_reap.forget_seen("mfr16_agent")


def _not_ours(monkeypatch):
    """This test's own children stand for a pane's processes: the reap never
    signals what the server (here: pytest) started, so that rule is off."""
    from backend.web.core import session_reap

    monkeypatch.setattr(session_reap, "_spared", lambda table: {0, 1, os.getpid()})


def test_x5_still_in_names_what_runs_inside_the_folder(tmp_path, monkeypatch):
    from backend.web.core import session_reap

    _not_ours(monkeypatch)
    inside = tmp_path / "wt"
    (inside / "sub").mkdir(parents=True)
    root = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True
    )
    there = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], cwd=str(inside / "sub")
    )
    elsewhere = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], cwd="/"
    )
    try:
        caps = [
            session_reap.capture([root.pid]),
            {**session_reap.capture([there.pid, elsewhere.pid]), "roots": []},
        ]
        got = session_reap.still_in(str(inside), caps)
        assert [r["pid"] for r in got] == [there.pid], got
    finally:
        for p in (root, there, elsewhere):
            p.kill()
            p.wait(timeout=5)


def test_x5_a_delete_names_what_runs_on_in_the_folder_and_ends_it_on_the_press(
    env, monkeypatch
):
    from backend.web.core import session_end, session_reap

    monkeypatch.setattr(
        session_reap, "shell_programs", lambda n: {"running": [], "detached": []}
    )
    monkeypatch.setattr(
        session_reap,
        "survivors_in",
        lambda a, s, folder: [{"pid": 77, "start": 1.0, "command": "node"}],
    )
    monkeypatch.setattr(
        session_end,
        "_server",
        lambda: type(
            "S", (), {"_shell_tmux_name": staticmethod(lambda t: t + "_sh")}
        )(),
    )
    calls = []
    monkeypatch.setattr(
        session_end,
        "end_sessions",
        lambda *a, **k: calls.append(k)
        or {"ended": [{"title": "s"}], "in_use": {}, "failed": {}},
    )
    inst = type("I", (), {"GetWorktreePath": lambda self: "/w", "InPlace": False})()
    engine = type("E", (), {"instances": {"s": inst}})()
    with pytest.raises(session_end.ShellBusy) as exc:
        session_end.end_session(engine, "s", wipe=True, pressed=True)
    assert exc.value.to_json() == {
        "error": "shell busy",
        "programs": [],
        "detached": [],
        "here": ["node"],
    }
    assert calls == []
    session_end.end_session(engine, "s", wipe=True, pressed=True, end_shell=True)
    assert calls[-1]["reap_shell"] is True
    # An in-place session's folder never moves: nothing to name.
    inst.InPlace = True
    assert session_end.shell_busy("s", inst) is None


def test_x5_end_them_and_delete_ends_what_runs_in_the_folder(tmp_path, monkeypatch):
    from backend.web.core import session_reap, session_teardown as st

    wt = tmp_path / "wt"
    wt.mkdir()
    p = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import signal, time; signal.signal(signal.SIGHUP, signal.SIG_IGN); time.sleep(60)",
        ],
        cwd=str(wt),
        start_new_session=True,
    )
    try:
        time.sleep(0.3)
        _not_ours(monkeypatch)
        monkeypatch.setattr(session_reap, "GRACE_S", 1.0)
        cap = {**session_reap.capture([p.pid]), "roots": []}
        rec = st.Teardown(
            title="s", worktree=str(wt), agent_tmux="a", shell_tmux="b", wipe=True
        )
        rec.panes = {"agent": cap}
        st._end_in_folder(rec)
        p.wait(timeout=10)
        assert p.returncode is not None
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=5)


# --- judge 15's person-checks ----------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS Trash")
def test_a_folder_whose_name_ends_in_a_space_goes_to_the_mac_trash(env, monkeypatch):
    from backend.web.core import os_trash

    home = os.path.join(str(env["tmp"]), "home-of-the-test")
    os.makedirs(os.path.join(home, ".Trash"))
    fake = os.path.join(str(env["tmp"]), "osascript")
    with open(fake, "w") as f:
        f.write(
            "#!/bin/sh\n"
            'eval "last=\\${$#}"\n'
            'dest="%s/.Trash/$(basename "$last")"\n'
            'mv "$last" "$dest" && printf "OK %%s\\n" "$dest"\n' % home
        )
    os.chmod(fake, 0o755)
    monkeypatch.setattr(os_trash, "OSASCRIPT", fake)
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    p = os.path.join(env["root"], "trailing ")
    os.makedirs(p)
    write(os.path.join(p, "f.txt"), "mine\n")
    rec, _ = holding.put(p, "t", kind="put_away")
    assert rec["folder"].endswith("trailing ")
    assert holding.empty(rec["id"])[1] == ""
    gone = _rec(rec["id"])
    assert gone["trash_path"] == os.path.join(home, ".Trash", "trailing ")
    assert os.path.isdir(gone["trash_path"])
    assert [r for r in holding.summary()["lost"] if r["id"] == rec["id"]] == []


class _Shell32:
    def __init__(self, rc=0, aborted=False, delete=True):
        self.rc, self.aborted, self.delete, self.flags = rc, aborted, delete, None

    def SHFileOperationW(self, ref):  # noqa: N802 — Windows' name
        op = ref._obj
        self.flags = op.fFlags
        if self.aborted:
            op.fAnyOperationsAborted = True
        if self.rc == 0 and not self.aborted and self.delete:
            shutil.rmtree(op.pFrom.rstrip("\0"))
        return self.rc


def test_windows_flags_ask_to_recycle_and_never_silence_the_nuke_warning():
    from backend.web.core import os_trash

    f = os_trash.WIN_FLAGS
    assert f & os_trash.FOF_ALLOWUNDO
    assert f & os_trash.FOF_WANTNUKEWARNING
    assert not f & 0x0200  # FOF_NOCONFIRMMKDIR: FOF_NO_UI would be complete
    assert f == 0x40 | 0x10 | 0x04 | 0x400 | 0x4000


def test_windows_refuses_before_asking_when_the_bin_would_delete_outright(tmp_path):
    from backend.web.core import os_trash

    d = tmp_path / "w"
    d.mkdir()
    (d / "big.bin").write_bytes(b"x" * (3 * 1024 * 1024))
    sh = _Shell32()
    dest, why = os_trash._move_windows(
        str(d), shell32=sh, policy=lambda p: (True, None)
    )
    assert dest == "" and why == os_trash.K_NUKE and sh.flags is None and d.is_dir()
    dest, why = os_trash._move_windows(str(d), shell32=sh, policy=lambda p: (False, 2))
    assert dest == "" and "3 MB" in why and "at most 2 MB" in why and sh.flags is None


def test_windows_a_refusal_or_an_abort_leaves_the_folder(tmp_path):
    from backend.web.core import os_trash

    d = tmp_path / "w"
    d.mkdir()
    for sh in (_Shell32(rc=0x78), _Shell32(aborted=True), _Shell32(delete=False)):
        dest, why = os_trash._move_windows(
            str(d), shell32=sh, policy=lambda p: (None, None)
        )
        assert dest == "" and why and d.is_dir(), (sh.rc, sh.aborted)
        assert sh.flags == os_trash.WIN_FLAGS
    sh = _Shell32()
    dest, why = os_trash._move_windows(
        str(d), shell32=sh, policy=lambda p: (False, 100)
    )
    assert (dest, why) == ("Recycle Bin", "") and not d.exists()
