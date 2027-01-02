"""The owner's rulings after judge 14 (W1–W5), on real repositories, a real
git gc, real renames and a scratch tmux server. Each test has its own
MindFlock home and its own Trash folder (``MINDFLOCK_TRASH_DIR``,
tests/conftest.py): never the owner's; the tmux tests run their own server
under the short temp root (tests/short_tmp.py), with ``$TMUX`` unset so nothing reaches the real one.

* W1 — MindFlock never knows a Trash was emptied: nothing goes because a
  folder is absent. Such a record is a row, "No longer in the Trash", with
  Forget it / Forget all; until that press git's note stays locked and
  pinned; the press pins what the note names AND its HEAD reflog, then the
  note goes. A folder that shows up again is its old row again.
* W2 — Close and Move never signal the Shell tab; Delete asks (409) when it
  runs programs, and ends them only on "End them and delete"; nothing
  detached on purpose (nohup, setsid) is ever signalled.
* W3 — one door moves a branch (``holding.move_branch``): the old tip is
  kept first unless a LOCAL branch or tag holds it.
* W4 — keep_worktree keeps the staged tree as its own commit.
* W5 — every row says where its commits are; a whole clone says they leave
  with it.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401
from tests.unit.test_leftovers_r13 import _admin, _aged_gc, _has, _worktree
from tests import short_tmp


def _rec(hid):
    return holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))


def _trash(env, name, keep_commit=""):
    """A worktree with a commit only its HEAD reflog has, put away and moved
    to the Trash → (record, the commit)."""
    repo = env["repo"]
    w = _worktree(env, name)
    commit(w, "a.txt", "on the branch\n")
    lost = keep_commit or commit(w, "b.txt", "only the reflog will have this\n")
    git(w, "reset", "-q", "--hard", "HEAD~1")
    rec, err = holding.put(w, "t", repo=repo)
    assert not err
    assert holding.empty(rec["id"])[1] == ""
    return rec, lost


def _gone_from_the_trash(hid):
    """The person empties the Trash (MindFlock can't tell: it might as well
    have been dragged out)."""
    shutil.rmtree(_rec(hid)["trash_path"])


# --- W1 -------------------------------------------------------------------------


def test_w1_an_emptied_trash_is_forgotten_with_no_row(env):
    """The owner's rule (2027-01-02), over judge 14's row until Forget it:
    an emptied Trash asks the person for nothing. The next look forgets
    it: its commits pinned, git's one note removed, no row."""
    repo = env["repo"]
    rec, lost = _trash(env, "w-row")
    _gone_from_the_trash(rec["id"])
    s = holding.summary()
    assert _rec(rec["id"]) is None
    assert s["lost"] == [] and s["items"] == []
    assert not os.path.isdir(_admin(repo, "w-row"))  # not even "prunable"
    assert lost in {p["sha"] for p in holding.kept_pins()}


def test_w1_forget_pins_the_note_and_its_reflog_then_the_note_goes(env):
    """Judge 14's test 4 by its premise, through the person's press (the
    API's Forget, before any look at Left over): a commit only the
    worktree's HEAD reflog had survives the Forget and an aged gc with
    --prune=now; the note itself goes at once (Forget means gone)."""
    repo = env["repo"]
    rec, lost = _trash(env, "w-reflog")
    _gone_from_the_trash(rec["id"])
    assert holding.forget(rec["id"], "w-wrong") == holding.K_NOT_SEEN_NAME
    assert holding.forget(rec["id"], "w-reflog") == ""
    assert _rec(rec["id"]) is None
    assert not os.path.isdir(_admin(repo, "w-reflog"))
    kept = [p for p in holding.kept_pins() if p["sha"] == lost]
    assert kept and kept[0]["from"] == "reflog", holding.kept_pins()
    _aged_gc(repo)
    assert _has(os.path.join(repo, ".git"), lost)


def test_w1_a_folder_dragged_out_of_the_trash_is_forgotten_too(env):
    """MindFlock can't tell a folder dragged out of the Trash from an
    emptied Trash (judge 14): it is forgotten too. It keeps its files; its
    link to the repository goes with git's note."""
    rec, _lost = _trash(env, "w-out")
    aside = os.path.join(str(env["tmp"]), "dragged-out")
    os.rename(_rec(rec["id"])["trash_path"], aside)
    assert holding.summary()["lost"] == []
    assert _rec(rec["id"]) is None
    assert open(os.path.join(aside, "a.txt")).read()


def test_w1_a_folder_put_back_from_the_trash_is_its_old_row_again(env):
    rec, _lost = _trash(env, "w-back")
    where = _rec(rec["id"])["trash_path"]
    assert holding.summary()["lost"] == []
    assert holding.forget(rec["id"], "w-back") == holding.K_BACK
    # The Trash's Put Back, into the holding folder: a held row again.
    os.rename(where, rec["folder"])
    s = holding.summary()
    assert s["lost"] == [] and rec["id"] in [i["id"] for i in s["items"]]
    assert _rec(rec["id"])["state"] == "held"


def test_w1_a_recycle_bin_with_no_path_keeps_it_with_no_row(env, monkeypatch):
    from backend.web.core import os_trash

    repo = env["repo"]
    w = _worktree(env, "w-bin")
    rec, _ = holding.put(w, "t", repo=repo)

    def _bin(folder, why):
        shutil.rmtree(folder)  # where it went can't be named
        return "Recycle Bin", ""

    monkeypatch.setattr(os_trash, "move", _bin)
    assert holding.empty(rec["id"])[1] == ""
    assert holding.summary()["lost"] == []  # no row (the owner's rule)
    # Unsure: kept, git's note locked; the API still names it.
    assert [r["words"] for r in holding.lost()] == [
        "w-bin: in the Recycle Bin, where MindFlock can't see it"
    ]
    assert os.path.exists(os.path.join(_admin(repo, "w-bin"), "locked"))


def test_w1_a_trashing_record_whose_folder_went_is_trashed_never_dropped(env):
    rec, _lost = _trash(env, "w-half")
    full = os.path.join(holding.root(), rec["id"])
    r = _rec(rec["id"])
    _gone_from_the_trash(rec["id"])
    holding._write(full, dict(r, state="trashing", trash_path=""))
    holding.clear_stuck(now=time.time() + 86400)
    assert _rec(rec["id"])["state"] == "trashed"
    assert [x["id"] for x in holding.lost()] == [rec["id"]]


def test_a_lost_row_names_this_computers_trash(env, monkeypatch):
    # Forget's question said "Recycle Bin" on every computer: the row says
    # what this one calls it.
    from backend.web.core import os_trash

    rec, _lost = _trash(env, "w-name")
    _gone_from_the_trash(rec["id"])
    monkeypatch.delenv(os_trash.ENV, raising=False)
    monkeypatch.setattr(os_trash.sys, "platform", "darwin")
    assert [x["bin"] for x in holding.lost()] == ["Trash"]
    monkeypatch.setattr(os_trash.sys, "platform", "win32")
    assert [x["bin"] for x in holding.lost()] == ["Recycle Bin"]


def test_w1_the_forget_route_is_owner_only_and_forget_all_needs_each_name(
    env, monkeypatch
):
    from backend.web.routes import cleanup

    async def _yes(request):
        return True

    async def _no(request):
        return False

    a, _ = _trash(env, "w-fa")
    b, _ = _trash(env, "w-fb")
    _gone_from_the_trash(a["id"])
    _gone_from_the_trash(b["id"])
    monkeypatch.setattr(cleanup, "_owner", _no)
    r = asyncio.run(cleanup.post_leftovers_forget(None, {"all": True, "seen": {}}))
    assert r.status_code == 403
    monkeypatch.setattr(cleanup, "_owner", _yes)
    r = asyncio.run(cleanup.post_leftovers_forget(None, {"ids": [a["id"]]}))
    assert r.status_code == 400
    r = asyncio.run(
        cleanup.post_leftovers_forget(None, {"all": True, "seen": {a["id"]: "w-fa"}})
    )
    import json

    body = json.loads(bytes(r.body))
    assert body["forgot"] == [a["id"]] and list(body["kept"]) == [b["id"]]
    assert [x["id"] for x in holding.lost()] == [b["id"]]


# --- W2: a scratch tmux server --------------------------------------------------


@pytest.fixture
def scratch_tmux(monkeypatch):
    if not shutil.which("tmux"):
        pytest.skip("tmux is not installed")
    base = short_tmp.path("mf-r14-%s" % uuid.uuid4().hex[:8])
    os.makedirs(base)
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    monkeypatch.setenv("TMUX_TMPDIR", base)
    sock = os.path.join(base, "tmux-%d" % os.getuid(), "default")
    clean = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*args, check=True):
        return subprocess.run(
            ["tmux", "-S", sock, *args],
            env=clean,
            capture_output=True,
            text=True,
            check=check,
        )

    os.makedirs(os.path.dirname(sock), mode=0o700)
    started = []
    yield {"tmux": tmux, "sock": sock, "base": base, "started": started}
    tmux("kill-server", check=False)
    for pid in started:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    shutil.rmtree(base, ignore_errors=True)


def _pids_of(mark):
    out = subprocess.run(
        ["ps", "-axo", "pid=,command="], capture_output=True, text=True
    ).stdout
    return [
        int(ln.split(None, 1)[0])
        for ln in out.splitlines()
        if mark in ln and "ps -axo" not in ln
    ]


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _shell_with_programs(t, name, tmp):
    """A Shell tab running: a program that catches the hangup (``catch``),
    one under nohup (``nohup``) and one in a session of its own
    (``setsid``) → {mark: pid}."""
    tag = uuid.uuid4().hex[:6]
    script = os.path.join(tmp, "programs.sh")
    py = sys.executable
    with open(script, "w") as f:
        f.write(
            "%s -c 'import signal,time; signal.signal(signal.SIGHUP, lambda *a: None); "
            "time.sleep(300)' catch-%s &\n" % (py, tag)
            + "nohup sleep 301 >/dev/null 2>&1 &\n"
            + '%s -c \'import os; os.setsid(); os.execvp("sleep", '
            '["sleep", "302"])\' &\n' % py + "wait\n"
        )
    t["tmux"]("new-session", "-d", "-s", name, "-x", "80", "-y", "24", "sh")
    t["tmux"]("send-keys", "-t", "=" + name + ":", "sh %s" % script, "Enter")
    got = {}
    deadline = time.time() + 10
    while time.time() < deadline:
        got = {
            "catch": _pids_of("catch-" + tag),
            "nohup": _pids_of("sleep 301"),
            "setsid": _pids_of("sleep 302"),
        }
        if all(got.values()):
            break
        time.sleep(0.2)
    assert all(got.values()), got
    out = {k: v[0] for k, v in got.items()}
    t["started"].extend(out.values())
    return out


def test_w2_hup_ignored_reads_nohup_on_this_os(tmp_path):
    plain = subprocess.Popen(["sleep", "30"])
    nohup = subprocess.Popen(
        ["nohup", "sleep", "31"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        time.sleep(0.3)
        from backend.web.core import session_reap

        assert session_reap.hup_ignored(plain.pid) is False
        assert session_reap.hup_ignored(nohup.pid) is True
    finally:
        plain.kill()
        nohup.kill()


def test_w2_the_proc_reader_finds_the_hangup_bit(tmp_path):
    """Linux's /proc/<pid>/status ``SigIgn`` mask, read from a copy here (the
    real /proc only on Linux: the next tests)."""
    from backend.web.core import session_reap

    d = tmp_path / "proc" / "77"
    d.mkdir(parents=True)
    (d / "status").write_text("Name:\tsleep\nSigIgn:\t0000000000000001\n")
    assert session_reap._sigign_linux(77, str(tmp_path / "proc")) & 1
    (d / "status").write_text("Name:\tsleep\nSigIgn:\t0000000000001000\n")
    assert not session_reap._sigign_linux(77, str(tmp_path / "proc")) & 1


def test_w2_shell_programs_names_what_runs_and_what_was_detached(
    scratch_tmux, tmp_path
):
    from backend.web.core import session_reap

    pids = _shell_with_programs(scratch_tmux, "mfr14_sh", str(tmp_path))
    got = session_reap.shell_programs("mfr14_sh")
    running = {r["pid"] for r in got["running"]}
    detached = {r["pid"] for r in got["detached"]}
    assert pids["catch"] in running
    assert pids["nohup"] in detached and pids["setsid"] in detached
    assert not running & detached


class _Srv:
    def __init__(self, t, name):
        self.t, self.name, self.kills = t, name, []

    def _kill_shell_session(self, title):
        self.kills.append(title)
        self.t["tmux"]("kill-session", "-t", "=" + self.name, check=False)

    def _kill_agent_session(self, title):
        pass


def _teardown(name, **kw):
    from backend.web.core import session_teardown as st

    return st.Teardown(title="s", shell_tmux=name, agent_tmux="none-" + name, **kw)


def test_w2_a_close_never_signals_the_shell_tab(
    scratch_tmux, tmp_path, env, monkeypatch
):
    from backend.web.core import session_reap, session_teardown as st

    pids = _shell_with_programs(scratch_tmux, "mfr14_close", str(tmp_path))
    listed = []
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, w, rows: listed.extend(rows)
    )
    srv = _Srv(scratch_tmux, "mfr14_close")
    st._end_shell(_teardown("mfr14_close", pressed=True), srv)
    assert srv.kills == []  # the tab stays open
    assert (
        scratch_tmux["tmux"](
            "has-session", "-t", "=mfr14_close", check=False
        ).returncode
        == 0
    )
    assert all(_alive(p) for p in pids.values())
    assert pids["catch"] in {r["pid"] for r in listed}


def test_w2_a_delete_without_the_press_moves_nothing(scratch_tmux, tmp_path, env):
    from backend.web.core import session_teardown as st

    pids = _shell_with_programs(scratch_tmux, "mfr14_del", str(tmp_path))
    srv = _Srv(scratch_tmux, "mfr14_del")
    with pytest.raises(RuntimeError) as exc:
        st._end_shell(_teardown("mfr14_del", wipe=True, pressed=True), srv)
    assert "End them and delete" in str(exc.value) and "Shell tab" in str(exc.value)
    assert srv.kills == [] and all(_alive(p) for p in pids.values())


def test_w2_end_them_and_delete_ends_them_never_the_detached(
    scratch_tmux, tmp_path, env, monkeypatch
):
    from backend.web.core import session_reap, session_teardown as st

    pids = _shell_with_programs(scratch_tmux, "mfr14_end", str(tmp_path))
    listed = []
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, w, rows: listed.extend(rows)
    )
    srv = _Srv(scratch_tmux, "mfr14_end")
    rec = _teardown("mfr14_end", wipe=True, pressed=True, reap_shell=True)
    st._end_shell(rec, srv, reap=rec.reap_shell)
    assert srv.kills == ["s"]
    deadline = time.time() + 10
    while _alive(pids["catch"]) and time.time() < deadline:
        time.sleep(0.2)
    assert not _alive(pids["catch"])  # it caught the hangup: ended by the press
    assert _alive(pids["nohup"]) and _alive(pids["setsid"])
    whys = {r["pid"]: r["why"] for r in listed}
    assert whys.get(pids["nohup"]) == session_reap.W_DETACHED
    assert whys.get(pids["setsid"]) == session_reap.W_DETACHED


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="sleep._pane_tree reads /proc, which only Linux has (on macOS it "
    "is [] and the reap goes by the ps-read capture, tested above)",
)
def test_w2_linux_pane_tree_never_hands_a_detached_pid_to_the_reap(
    scratch_tmux, tmp_path, env
):
    from backend.web.core import session_teardown as st
    from backend.web.core import sleep as _sleep

    pids = _shell_with_programs(scratch_tmux, "mfr14_lx", str(tmp_path))
    tree = _sleep._pane_tree("mfr14_lx")
    in_tree = {p for p, _s in tree}
    assert pids["catch"] in in_tree and pids["nohup"] in in_tree
    rec = _teardown("mfr14_lx", wipe=True, pressed=True, reap_shell=True)
    st._capture_panes(rec)
    kept = {p for p, _s in st._not_detached(rec, "shell", tree)}
    assert pids["catch"] in kept
    assert pids["nohup"] not in kept and pids["setsid"] not in kept


def test_w2_a_pressed_delete_answers_409_with_the_names(env, monkeypatch):
    from backend.web.core import session_end, session_reap

    monkeypatch.setattr(
        session_reap,
        "shell_programs",
        lambda name: {
            "running": [{"pid": 9, "start": 1.0, "command": "npm"}],
            "detached": [{"pid": 10, "start": 1.0, "command": "caffeinate"}],
        },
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
    engine = type("E", (), {"instances": {"s": object()}})()
    with pytest.raises(session_end.ShellBusy) as exc:
        session_end.end_session(engine, "s", wipe=True, pressed=True)
    assert exc.value.to_json() == {
        "error": "shell busy",
        "programs": ["npm"],
        "detached": ["caffeinate"],
        "here": [],
    }
    assert calls == []  # nothing changed
    session_end.end_session(engine, "s", wipe=True, pressed=True, end_shell=True)
    assert calls[-1]["reap_shell"] is True
    session_end.end_session(engine, "s", wipe=False, pressed=True)  # a Close
    assert calls[-1]["reap_shell"] is False


# --- W3 -------------------------------------------------------------------------


def _branch_with_own_commit(repo, name):
    git(repo, "branch", name, "main")
    wt = os.path.join(os.path.dirname(repo), "wt-" + name)
    git(repo, "worktree", "add", "-q", wt, name)
    sha = commit(wt, name + ".txt", "only %s has this\n" % name)
    git(repo, "worktree", "remove", "--force", wt)
    return sha


def test_w3_move_branch_keeps_a_tip_only_it_holds(env):
    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-own")
    ok, why = holding.move_branch(repo, "b-own", "main", "t", how="ref", label="t")
    assert ok, why
    assert git(repo, "rev-parse", "b-own") == git(repo, "rev-parse", "main")
    kept = [p for p in holding.kept_pins() if p["sha"] == own]
    assert kept and kept[0]["from"] == "t-tip"


def test_w3_a_tip_a_local_branch_holds_is_not_pinned_again(env):
    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-two")
    git(repo, "branch", "b-copy", "b-two")
    assert holding.move_branch(repo, "b-two", "", "t", how="delete")[0]
    assert own not in {p["sha"] for p in holding.kept_pins()}


def test_w3_a_remote_tracking_ref_does_not_count(env):
    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-rem")
    git(repo, "update-ref", "refs/remotes/origin/b-rem", own)
    assert holding.move_branch(repo, "b-rem", "", "t", how="delete")[0]
    assert own in {p["sha"] for p in holding.kept_pins()}
    # keep_tip too: only a local branch, a tag or a MindFlock ref counts. The
    # held worktree's branch moved on to a commit only a remote-tracking ref
    # has (the Put's own pin holds the old one): keep_tip pins it.
    w = _worktree(env, "w-rem2", branch="b-rem2-wt")
    rec, _ = holding.put(w, "t", repo=repo)
    own2 = _branch_with_own_commit(repo, "b-rem2")
    git(repo, "update-ref", "refs/remotes/origin/b-rem2", own2)
    git(repo, "update-ref", "refs/heads/b-rem2-wt", own2)
    git(repo, "update-ref", "-d", "refs/heads/b-rem2")
    assert own2 not in {p["sha"] for p in holding.read(rec["id"])["pins"]}
    assert holding.keep_tip(repo, "b-rem2-wt", w) == ""  # pinned it, so it may go
    assert own2 in {p["sha"] for p in holding.read(rec["id"])["pins"]}


def test_w3_nothing_moves_when_the_tip_cant_be_kept(env, monkeypatch):
    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-stuck")
    monkeypatch.setattr(holding, "pin_tip", lambda *a, **k: ("", "no room"))
    ok, why = holding.move_branch(repo, "b-stuck", "main", "t")
    assert not ok and "no room" in why
    assert git(repo, "rev-parse", "b-stuck") == own


def test_w3_a_compare_and_swap_refuses_a_branch_that_moved(env):
    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-cas")
    ok, why = holding.move_branch(
        repo, "b-cas", "", "t", how="delete", expect=git(repo, "rev-parse", "main")
    )
    assert not ok and "no longer names" in why
    assert git(repo, "rev-parse", "b-cas") == own


def test_w3_cleanup_of_a_squash_merged_branch_keeps_its_tip(env):
    from backend.web.core import worktree_gc

    repo = env["repo"]
    own = _branch_with_own_commit(repo, "b-squash")
    assert worktree_gc._delete_branch(repo, "b-squash", own)
    assert (
        git(repo, "rev-parse", "-q", "--verify", "refs/heads/b-squash", check=False)
        == ""
    )
    assert own in {p["sha"] for p in holding.kept_pins()}


def test_w3_a_story_branch_checkout_keeps_the_old_tip(env):
    from backend.ticket_ingestion.provisioner import EnvironmentProvisioner

    repo = env["repo"]
    own = _branch_with_own_commit(repo, "sc-1")
    p = EnvironmentProvisioner.__new__(EnvironmentProvisioner)
    story = type("T", (), {"id": "1"})()
    asyncio.run(p._git_checkout(story, __import__("pathlib").Path(repo), "sc-1"))
    assert git(repo, "symbolic-ref", "HEAD") == "refs/heads/sc-1"
    assert git(repo, "rev-parse", "sc-1") == git(repo, "rev-parse", "main")
    assert own in {p["sha"] for p in holding.kept_pins()}


def test_w3_dev_update_move_back_keeps_what_it_leaves(env):
    from backend.web.core import dev_update

    repo = env["repo"]
    prev = git(repo, "rev-parse", "HEAD")
    newer = commit(repo, "n.txt", "the update\n")
    assert dev_update.move_back(repo, prev, refresh=False)
    assert git(repo, "rev-parse", "HEAD") == prev
    assert newer in {p["sha"] for p in holding.kept_pins()}


def test_w3_a_detached_head_reset_keeps_its_commit(env):
    w = _worktree(env, "w-det")
    git(w, "checkout", "-q", "--detach")
    mine = commit(w, "d.txt", "made on a detached HEAD\n")
    ok, why = holding.move_branch(w, "", "main", "t", how="reset-hard", label="t")
    assert ok, why
    assert git(w, "rev-parse", "HEAD") == git(env["repo"], "rev-parse", "main")
    assert mine in {p["sha"] for p in holding.kept_pins()}


# --- W4 -------------------------------------------------------------------------


def _tree_of(repo, rev):
    return git(repo, "rev-parse", rev + "^{tree}")


def test_w4_a_staged_tree_unlike_both_is_kept_as_its_own_commit(env):
    repo = env["repo"]
    w = _worktree(env, "w-idx")
    write(os.path.join(w, "f.txt"), "staged\n")
    git(w, "add", "f.txt")
    staged = git(w, "write-tree")
    write(os.path.join(w, "f.txt"), "and then edited again\n")
    ok, why = holding.keep_worktree(w, "idx", "t")
    assert ok, why
    idx = [
        p
        for p in holding.kept_pins()
        if p["ref"].split("/")[-1].startswith("idx-index-")
    ]
    assert len(idx) == 1 and _tree_of(repo, idx[0]["sha"]) == staged
    assert git(w, "write-tree") == staged  # the person's index untouched


def test_w4_a_staged_tree_like_the_working_tree_is_not_kept_twice(env):
    w = _worktree(env, "w-idx2")
    write(os.path.join(w, "f.txt"), "staged, nothing more\n")
    git(w, "add", "f.txt")
    ok, why = holding.keep_worktree(w, "idx2", "t")
    assert ok, why
    assert not [p for p in holding.kept_pins() if "-index-" in p["ref"]]


# --- W5 -------------------------------------------------------------------------


def test_w5_every_row_says_where_its_commits_are(env):
    repo = env["repo"]
    w = _worktree(env, "w-words")
    clone = os.path.join(env["root"], "c-words")
    subprocess.run(["git", "clone", "-q", repo, clone], check=True)
    nest = _worktree(env, "w-nest")
    subprocess.run(
        ["git", "clone", "-q", repo, os.path.join(nest, "inner")], check=True
    )
    a, _ = holding.put(w, "t", repo=repo)
    b, _ = holding.put(clone, "t")
    c, _ = holding.put(nest, "t", repo=repo)
    items = {i["id"]: i for i in holding.summary()["items"]}
    # Leftovers, next (2): the repository's name, not its path.
    # ... then what Put back does with its branch (test_holding).
    assert items[a["id"]]["commits"].split("; ")[0] == holding.K_COMMITS_IN % (
        os.path.basename(repo)
    )
    assert items[a["id"]]["clone"] is False
    assert (
        items[b["id"]]["commits"]
        == "A whole clone: commits never pushed exist only in it"
    )
    assert items[b["id"]]["clone"] is True
    assert items[c["id"]]["commits"] == (
        "Holds a whole clone (inner): commits never pushed exist only in it"
    )
    assert items[c["id"]]["clone"] is True
