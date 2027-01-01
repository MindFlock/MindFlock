"""The leftover cleanup, round 3: one test (or a few) per fault the second
judge found, plus the cross-server race. Real git, real processes, scratch
folders only; nothing here touches a real home, tmux server or port."""

from __future__ import annotations

import ast
import os
import shutil
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from backend.web.core import branch_tidy as bt
from backend.web.core import disk_ledger as dl
from backend.web.core import finished_tidy as ft
from backend.web.core import kept_work as kw
from backend.web.core import made_by_us as mbu
from backend.web.core import session_reap as sr
from backend.web.core import sleep as sl
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as wgd

ROOT = Path(__file__).resolve().parents[2]


def git(cwd, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check
    ).stdout.strip()


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "a")
    return path


def _spawn(*argv, cwd=None):
    return subprocess.Popen(
        list(argv),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _stop(p):
    if p.poll() is None:
        p.kill()
    p.wait(timeout=10)


# --------------------------------------------------------------------------- #
# Fault 1: the process check on a Mac (no /proc), and a blind one keeps
# --------------------------------------------------------------------------- #
def test_lsof_output_is_read_into_who_uses_what(tmp_path):
    """The parser, on any OS: a fake lsof prints the -F fields."""
    busy = tmp_path / "busy"
    busy.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    me = os.getpid()
    fake = tmp_path / "lsof"
    fake.write_text(textwrap.dedent("""\
            #!/bin/sh
            printf 'p4242\\ncvim\\nfcwd\\nn%s\\nftxt\\nn/usr/bin/vim\\n'
            printf 'p4343\\ncnode\\nfcwd\\nn/\\nf5\\nn%s/log.txt (deleted)\\n'
            printf 'p%d\\ncpython\\nfcwd\\nn%s\\n'
            """ % (busy, other, me, other)))
    fake.chmod(0o755)
    procs = dl.Procs.scan_lsof(lsof=str(fake))
    assert (
        procs.blind is not True
    )  # not fully blind; it can't see other users' programs (judge 8)
    assert procs.using(str(busy)) and "4242" in procs.using(str(busy))
    assert procs.using(str(other)) and "4343" in procs.using(str(other))
    assert procs.using(str(tmp_path / "idle")) == ""


def test_no_lsof_is_blind_and_blind_keeps(tmp_path):
    procs = dl.Procs.scan_lsof(lsof=str(tmp_path / "no-such-lsof"))
    assert procs.blind is True
    assert procs.using(str(tmp_path)) == dl.BLIND_WHY
    # Every caller keeps the folder and says so in plain words.
    assert ft._in_use(dl.BLIND_WHY) == ft.K_BLIND
    assert "can't see which programs" in ft.K_BLIND


@pytest.mark.skipif(
    os.path.isdir("/proc/self") or not shutil.which("lsof"),
    reason="the lsof reading is for systems without /proc",
)
def test_on_this_mac_a_real_process_in_a_folder_is_seen(tmp_path):
    busy = tmp_path / "busy"
    busy.mkdir()
    p = _spawn("sleep", "60", cwd=str(busy))
    try:
        time.sleep(0.3)
        procs = dl.Procs.scan()  # no /proc: lsof
        assert (
            procs.blind is not True
        )  # not fully blind; it can't see other users' programs (judge 8)
        assert str(p.pid) in procs.using(str(busy))
        assert str(p.pid) in procs.using(str(tmp_path))  # a parent folder too
    finally:
        _stop(p)


def test_throw_away_refuses_when_the_check_is_blind_or_missing(monkeypatch, tmp_path):
    def usage(procs):
        return type(
            "U",
            (),
            {"in_use": {}, "live_titles": set(), "folders": {}, "procs": procs},
        )()

    monkeypatch.setattr(kw, "_ours", lambda folder: True)
    monkeypatch.setattr(ft, "folder_of", lambda e: str(tmp_path))
    cases = (
        (usage(staticmethod(lambda p: dl.BLIND_WHY)), "can't see which programs"),
        (usage(None), "couldn't be checked"),
        (usage(staticmethod(lambda p: "")), ""),
    )
    for u, words in cases:
        monkeypatch.setattr(wgd, "build_usage", lambda *a, _u=u, **k: _u)
        why = kw._refusal({"id": "x"}, None)
        assert (words in why) if words else why == "", why


# --------------------------------------------------------------------------- #
# Fault 3: Throw it away's patch is binary-safe, ignores textconv / external
# diff, and is PROVEN before anything is thrown away
# --------------------------------------------------------------------------- #
@pytest.fixture
def tricky(tmp_path, monkeypatch):
    """A worktree whose git config would spoil a plain ``git diff``: an
    external diff and a textconv filter; with a binary file changed."""
    repo = _repo(tmp_path / "repo")
    (repo / "pic.bin").write_bytes(bytes(range(256)))
    (repo / ".gitattributes").write_text("*.txt diff=shout\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "b")
    junk = tmp_path / "junk-diff"
    junk.write_text("#!/bin/sh\necho NOT A PATCH\n")
    junk.chmod(0o755)
    git(repo, "config", "diff.external", str(junk))
    git(repo, "config", "diff.shout.textconv", "tr a-z A-Z")
    git(repo, "config", "color.diff", "always")
    wt = tmp_path / "wt"
    git(repo, "worktree", "add", "-q", "-b", "agent/x", str(wt))
    (wt / "a.txt").write_text("changed text\n")
    (wt / "pic.bin").write_bytes(bytes(reversed(range(256))))
    (wt / "new.txt").write_text("new\n")
    monkeypatch.setattr(gc, "kept_root", lambda: str(tmp_path / "kept"))
    return repo, wt


def test_the_saved_patch_applies_and_gives_back_the_folder(tricky, tmp_path):
    repo, wt = tricky
    saved = gc.save_work(
        {
            "path": str(wt),
            "repo": str(repo),
            "kind": gc.KIND_WORKTREE,
            "tracked_changes": 2,
            "untracked_files": 1,
        }
    )
    patch = Path(saved["patch"]).read_bytes()
    assert b"NOT A PATCH" not in patch and b"CHANGED TEXT" not in patch
    assert b"\x1b[" not in patch  # no colour codes
    assert b"GIT binary patch" in patch
    # Applied to a fresh checkout of HEAD, it gives back exactly the folder.
    fresh = tmp_path / "fresh"
    git(repo, "worktree", "add", "-q", "--detach", str(fresh), "agent/x")
    git(fresh, "apply", "--binary", saved["patch"])
    for name in ("a.txt", "pic.bin", "new.txt"):
        assert (fresh / name).read_bytes() == (wt / name).read_bytes(), name


def test_a_patch_that_is_not_proven_throws_nothing_away(tricky):
    repo, wt = tricky
    want = gc.folder_tree(str(wt))
    assert want
    assert gc.prove_patch(str(wt), "HEAD", b"garbage\n", want)
    assert gc.prove_patch(str(wt), "HEAD", b"", want)  # empty: not the folder
    assert gc.prove_patch(str(wt), "HEAD", b"", "")  # unreadable folder
    # save_work raises when the proof fails, so its callers remove nothing.
    orig = gc.prove_patch
    try:
        gc.prove_patch = lambda *a, **k: "the saved patch does not apply"
        with pytest.raises(RuntimeError):
            gc.save_work(
                {
                    "path": str(wt),
                    "repo": str(repo),
                    "kind": gc.KIND_WORKTREE,
                    "tracked_changes": 1,
                }
            )
    finally:
        gc.prove_patch = orig
    assert (wt / "new.txt").exists()


def test_hidden_edits_are_seen(tricky):
    _repo_, wt = tricky
    git(wt, "checkout", "--", "a.txt")
    assert not ft._hidden_edits(str(wt))
    git(wt, "update-index", "--skip-worktree", "a.txt")
    (wt / "a.txt").write_text("hidden from git status\n")
    assert ft._hidden_edits(str(wt))


def test_no_patch_maker_left_without_the_safe_flags():
    """Every ``git diff`` that saves a patch in the cleanup and the move
    turns off textconv and external diffs."""
    for rel in (
        "backend/web/core/worktree_gc.py",
        "backend/web/core/kept_work.py",
        "backend/web/core/finished_tidy.py",
        "backend/web/core/placement_handoff.py",
    ):
        tree = ast.parse((ROOT / rel).read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            src = ast.unparse(node)
            if "'diff'" in src and ("'--binary'" in src or "PATCH_FLAGS" in src):
                assert "PATCH_FLAGS" in src or (
                    "--no-textconv" in src and "--no-ext-diff" in src
                ), (rel, src)


# --------------------------------------------------------------------------- #
# Faults 4 and 5: never a server (judge 5: one that serves a port or socket,
# whatever it is called — no list of names); never a MindFlock server, its
# parents or what it started; the server's own pane env
# --------------------------------------------------------------------------- #
def _named(tmp_path, name, listen=False):
    """A program whose executable is named ``name`` (a symlink would be
    read as the program it points to: names are full executable paths);
    ``listen``: it serves a port of its own, as a database does."""
    from tests.unit.test_judge_leftovers2 import _program_named

    return _program_named(str(tmp_path), name, listen=listen)


def _serving(pid):
    for _ in range(100):
        if sr.listening([pid]).get(pid):
            return
        time.sleep(0.05)
    raise AssertionError("the stand-in server never listened")


def test_never_ended_spares_servers_whatever_their_name_and_editors_by_theirs(tmp_path):
    vim = _spawn(str(_named(tmp_path, "vim")), "60")  # serves nothing
    pg = _spawn(str(_named(tmp_path, "postgres", listen=True)))
    plain = _spawn("sleep", "60")
    server = _spawn("sleep", "61")
    child = _spawn("sleep", "62")
    try:
        _serving(pg.pid)
        table = [
            {"pid": server.pid, "ppid": 1, "cmd": "python -m backend.web.run local"},
            {"pid": child.pid, "ppid": server.pid, "cmd": "sleep 62"},
            {"pid": plain.pid, "ppid": 1, "cmd": "sleep 60"},
            {"pid": vim.pid, "ppid": 1, "cmd": "vim"},
            {"pid": pg.pid, "ppid": 1, "cmd": "postgres"},
        ]
        out = sr.never_ended([vim.pid, pg.pid, plain.pid, server.pid, child.pid], table)
        # An editor is spared by its name too (judge 7, rule 4); a plain
        # program that serves nothing is not.
        assert set(out) == {vim.pid, pg.pid, server.pid, child.pid}, out
        assert "yours to close" in out[vim.pid]
        assert "MindFlock server" in out[server.pid] == out[child.pid]
        assert out[pg.pid].startswith("it serves port ")
    finally:
        for p in (vim, pg, plain, server, child):
            _stop(p)


def test_a_server_and_its_parents_are_spared():
    me = os.getpid()
    table = [
        {"pid": 900001, "ppid": 1, "cmd": "launchd-ish"},
        {"pid": 900002, "ppid": 900001, "cmd": "tmux new -d"},
        {"pid": 900003, "ppid": 900002, "cmd": "mindflock serve --port 9"},
        {"pid": 900004, "ppid": 900003, "cmd": "bash"},
        {"pid": 900005, "ppid": 900004, "cmd": "npm run dev"},
        {"pid": 900006, "ppid": 1, "cmd": "agent cli"},
    ]
    keep = sr._spared(table)
    assert {900002, 900003, 900004, 900005, me} <= keep
    assert 900006 not in keep


def _orphan(*argv) -> int:
    """Start ``argv`` with no parent of ours (as a pane's program is: the
    tmux server's, not this process's) → its pid."""
    out = subprocess.run(
        ["sh", "-c", '"$@" >/dev/null 2>&1 </dev/null & echo $!', "sh", *argv],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return int(out.strip())


def _alive(pid, start=0):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    st = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    ).stdout.strip()
    return st[:1] not in ("", "Z")


def _end(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def test_the_reap_after_a_sleep_leaves_what_is_never_ended(tmp_path, monkeypatch):
    pg = _orphan(str(_named(tmp_path, "postgres", listen=True)))
    plain = _orphan("sleep", "60")
    try:
        _serving(pg)
        monkeypatch.setattr(sl, "_alive", _alive)
        n = sl._reap([(pg, 0), (plain, 0)], wait=0.3)
        assert n == 1
        for _ in range(40):
            if not _alive(plain):
                break
            time.sleep(0.1)
        assert not _alive(plain)
        assert _alive(pg)  # the server still runs
    finally:
        _end(pg)
        _end(plain)


def test_what_this_server_started_is_never_reaped(monkeypatch):
    mine = _spawn("sleep", "60")  # a child of this process: the server's own
    try:
        time.sleep(0.2)
        monkeypatch.setattr(sl, "_alive", _alive)
        assert sl._reap([(mine.pid, 0)], wait=0.1) == 0
        assert mine.poll() is None
    finally:
        _stop(mine)


def test_a_reap_that_cant_judge_ends_nothing(monkeypatch):
    p = _spawn("sleep", "60")
    try:
        monkeypatch.setattr(sl, "_alive", lambda pid, s: p.poll() is None)
        monkeypatch.setattr(sr, "never_ended", lambda *a, **k: 1 / 0)
        assert sl._reap([(p.pid, 0)], wait=0.1) == 0
        assert p.poll() is None
    finally:
        _stop(p)


def test_a_server_drops_its_own_pane_env(tmp_path, monkeypatch):
    monkeypatch.delenv("TMUX_TMPDIR", raising=False)
    default = "/tmp/tmux-%d/default" % os.getuid()
    env = {"TMUX": default + ",123,0", "TMUX_PANE": "%7"}
    assert sr.leave_pane_env(env) == "dropped"
    assert "TMUX" not in env and "TMUX_PANE" not in env
    sock = str(tmp_path / "sock")
    env = {"TMUX": sock + ",456,2", "TMUX_PANE": "%1"}
    assert sr.leave_pane_env(env) == "socket kept"
    assert "TMUX_PANE" not in env
    assert env["TMUX"].endswith(",0,0") and "456" not in env["TMUX"]
    env = {}
    assert sr.leave_pane_env(env) == "" and env == {}


def test_the_server_start_calls_it():
    src = (ROOT / "backend/web/run.py").read_text()
    assert "leave_pane_env()" in src


# --------------------------------------------------------------------------- #
# Fault 6: a stale origin/<branch> is no copy; offline keeps the pin
# --------------------------------------------------------------------------- #
@pytest.fixture
def pinned(tmp_path):
    repo = _repo(tmp_path / "repo")
    git(repo, "checkout", "-q", "-b", "agent/a")
    (repo / "b.txt").write_text("b\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "b")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "main")
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "agent/a")
    git(repo, "fetch", "-q", "origin")
    git(repo, "update-ref", "%s20200101/agent/a" % bt.PIN_PREFIX, sha)
    git(repo, "branch", "-q", "-D", "agent/a")
    return repo, remote, sha


def _pins(repo):
    return git(repo, "for-each-ref", "--format=%(refname)", bt.PIN_PREFIX)


def test_a_stale_remote_tracking_ref_is_no_copy(pinned):
    repo, remote, sha = pinned
    git(remote, "update-ref", "-d", "refs/heads/agent/a")  # deleted on the server
    assert git(repo, "rev-parse", "origin/agent/a") == sha  # still here, stale
    kept = []
    assert bt.expire_pins(str(repo), kept=kept) == []
    assert _pins(repo) and kept and "no remote answered" in kept[0][1]


def test_offline_keeps_the_pin(pinned):
    repo, remote, sha = pinned
    git(repo, "remote", "set-url", "origin", str(remote) + "-gone")
    assert bt.expire_pins(str(repo)) == []
    assert _pins(repo)


def test_a_remote_that_answers_now_frees_the_pin(pinned):
    repo, _remote, _sha = pinned
    assert bt.expire_pins(str(repo)) != []
    assert not _pins(repo)


def test_a_local_tag_frees_the_pin(pinned):
    repo, remote, sha = pinned
    git(repo, "remote", "remove", "origin")
    git(repo, "tag", "v1", sha)
    assert bt.expire_pins(str(repo)) != []


def test_a_closed_sessions_branch_says_why_in_its_own_words():
    assert bt.K_LIVE == "a session still works on it"
    out = bt.tidy_repo("/nonexistent", {}, live={"x": bt.K_CLOSED_REOPEN})
    assert out["removed"] == []
    assert "closed session" in bt.K_CLOSED_REOPEN
    assert "closed session" in bt.K_CLOSED_THERE


# --------------------------------------------------------------------------- #
# Fault 8: a newer MindFlock's state copy is never removed
# --------------------------------------------------------------------------- #
def test_newer_state_copies_stay(tmp_path, monkeypatch):
    monkeypatch.setattr(mbu, "_mode_off", lambda: False)
    home = tmp_path / "home"
    home.mkdir()
    for i in range(9):
        p = home / ("state.json.newer-%d" % i)
        p.write_text("{}")
        os.utime(p, (1000 + i, 1000 + i))
    mbu.tidy_home(str(home))
    assert len([n for n in os.listdir(home) if n.startswith("state.json.newer-")]) == 9


# --------------------------------------------------------------------------- #
# Never a repo-wide `git worktree prune` (forget_gone went: only the step
# that removed a folder forgets its registration, by name — test_removals)
# --------------------------------------------------------------------------- #
def test_no_backend_code_runs_a_repo_wide_prune():
    hits = []
    for path in (ROOT / "backend").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.Call, ast.List, ast.Tuple)):
                ss = [
                    c.value
                    for c in ast.walk(node)
                    if isinstance(c, ast.Constant) and isinstance(c.value, str)
                ]
                for a, b in zip(ss, ss[1:]):
                    if a == "worktree" and b == "prune":
                        hits.append("%s:%d" % (path.relative_to(ROOT), node.lineno))
    assert not hits, hits


# --------------------------------------------------------------------------- #
# Crashed sessions and renamed folders: offered, never automatic
# --------------------------------------------------------------------------- #
def test_the_auto_pass_only_offers_a_folder_no_closed_entry_names(monkeypatch):
    entry = {"data": {"worktree": {"worktree_path": "/w/known"}}}
    monkeypatch.setattr(wgd, "_closed_entries", lambda srv: [entry])
    items = [
        {"path": "/w/known", "safe": True, "kind": gc.KIND_WORKTREE},
        {"path": "/w/crashed", "safe": True, "kind": gc.KIND_WORKTREE},
        {"path": "/w/renamed", "safe": True, "kind": gc.KIND_CLONE},
        {"path": "/w/agent", "safe": True, "kind": gc.KIND_WORKTREE, "agent": "x"},
    ]
    keep, offered = wgd._auto_only(None, items)
    assert [i["path"] for i in keep] == ["/w/known", "/w/agent"]
    assert sorted(o["path"] for o in offered) == ["/w/crashed", "/w/renamed"]
    assert all(o["reason"] == wgd.K_OFFER_ONLY for o in offered)


# --------------------------------------------------------------------------- #
# Names with no pid: each row waits its own age
# --------------------------------------------------------------------------- #
def _aged(p: Path, age: float) -> Path:
    t = time.time() - age
    os.utime(p, (t, t))
    return p


def test_a_name_with_no_pid_waits_its_rows_age(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_TEMP_SWEEP", "1")
    monkeypatch.setattr(mbu, "_mode_off", lambda: False)
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: False)  # cleanup.mode auto
    root = tmp_path / "T"
    root.mkdir()
    move_young = root / "mf-send-abc12345"  # a move: 2 days
    move_young.mkdir()
    _aged(move_young, 1.5 * 86400)
    move_old = root / "mf-send-def12345"
    move_old.mkdir()
    _aged(move_old, 2.5 * 86400)
    prev = root / "mfpv-abc12345"  # a preview: 3 days
    prev.mkdir()
    _aged(prev, 2.5 * 86400)
    out = mbu.sweep_temp((mbu.MOVE, mbu.PREVIEW), roots=[str(root)], holders=[])
    removed = {os.path.basename(p) for p in out["removed"]}
    assert removed == {"mf-send-def12345"}
    assert move_young.exists() and prev.exists()
    reasons = " ".join(str(k) for k in out.get("kept", []))
    assert "carries no pid" in reasons


# --------------------------------------------------------------------------- #
# Two servers on one home: a tidy never runs inside the other's Reopen
# --------------------------------------------------------------------------- #
def test_the_tidy_lock_holds_across_processes(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(gc, "config_dir", lambda: str(home))
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            textwrap.dedent("""
                import fcntl, os, sys, time
                fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600)
                fcntl.flock(fd, fcntl.LOCK_EX)
                print("held", flush=True)
                time.sleep(float(sys.argv[2]))
                """),
            str(home / "finished_tidy.lock"),
            "1.5",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        took = []

        def tidy():
            t0 = time.monotonic()
            with ft._lock:
                took.append(time.monotonic() - t0)

        th = threading.Thread(target=tidy)
        th.start()
        th.join(10)
        assert took and took[0] >= 1.0, took  # it waited for the other server
    finally:
        holder.wait(timeout=10)


def test_a_reopen_on_one_server_holds_the_folder_on_every_server():
    e = {ft.BACK_AT: time.time()}
    assert ft._just_back(e)
    assert not ft._just_back({ft.BACK_AT: time.time() - ft.RESTORED_HOLD_S - 1})
    assert not ft._just_back({ft.BACK_AT: "garbage"})
    assert ft._just_back({ft.BACK_AT: time.time() + 3600})  # a clock ahead: held


# --------------------------------------------------------------------------- #
# A kill between any two steps of a tidy: a Reopen still gives back every
# file (committed, changed, new, small ignored), whatever step it died at
# --------------------------------------------------------------------------- #
from tests.unit.test_finished_tidy import (  # noqa: E402  (the same scratch home)
    closed,
    env,  # noqa: F401 — a fixture
    ignore,
    stored,
    usage,
    write,
)

from backend.web.core import holding  # noqa: E402
from backend.web.core import removals as _removals  # noqa: E402

# 1.0 (after judge 8): the tidy's steps are git's reads, the mark, the one
# rename into the holding folder and telling git where it went.
STEPS = (
    (gc, "_git"),
    (holding, "_git"),
    (_removals, "move"),
    (ft, "_mark_all"),
)


class _Died(BaseException):
    """The process ends here (not an Exception: no handler catches it)."""


def _world(env, name):
    ignore(env, "*.local")
    entry, path = closed(env, name, ago=20 * 86400)
    write(os.path.join(path, "README"), "changed, not committed\n")
    write(os.path.join(path, "new.txt"), "new, never added\n")
    write(os.path.join(path, "keys.local"), "small ignored file\n")
    return entry, path


def _files(path):
    out = {}
    for n in ("README", "new.txt", "keys.local", os.path.basename(path) + ".txt"):
        p = os.path.join(path, n)
        out[n] = Path(p).read_text() if os.path.isfile(p) else None
    return out


def _count_steps(env, monkeypatch):
    entry, path = _world(env, "count")
    n = [0]
    with monkeypatch.context() as m:  # never undo the scratch home itself
        for mod, name in STEPS:
            real = getattr(mod, name)

            def wrap(*a, _real=real, **k):
                n[0] += 1
                return _real(*a, **k)

            m.setattr(mod, name, wrap)
        r = ft._tidy_locked(entry, usage(env), None, person=True)
    assert r["ok"], r
    return n[0]


def test_a_kill_at_any_step_of_a_tidy_loses_nothing(env, monkeypatch):
    total = _count_steps(env, monkeypatch)
    assert total > 10
    rebuilt = 0
    for k in range(1, total + 1):
        for after in (False, True):
            name = "k%d%s" % (k, "a" if after else "b")
            monkeypatch.setattr(ft, "_restored", {})
            entry, path = _world(env, name)
            want = _files(path)
            n = [0]
            with monkeypatch.context() as m:
                for mod, attr in STEPS:
                    real = getattr(mod, attr)

                    def wrap(*a, _real=real, **kw):
                        n[0] += 1
                        if n[0] == k and not after:
                            raise _Died
                        out = _real(*a, **kw)
                        if n[0] == k:
                            raise _Died
                        return out

                    m.setattr(mod, attr, wrap)
                try:
                    ft._tidy_locked(entry, usage(env), None, person=True)
                except _Died:
                    pass
            # The next start: a Reopen brings the folder back as it was.
            e = stored(entry["id"])
            if not os.path.isdir(path):
                rebuilt += 1
            if ft.tidied(e) or not os.path.isdir(path):
                ft.bring_back(e, prepare=False)
            assert _files(path) == want, (name, _files(path), want)
    # Some of those deaths came after the folder went: rebuilt, not just kept.
    assert rebuilt >= 2, (rebuilt, total)
    print("steps", total, "rebuilt", rebuilt)


def test_a_kill_at_any_step_of_a_reopen_loses_nothing(env, monkeypatch):
    """A Reopen that dies part way: the next Reopen still gives back every
    file (the kept copies and the pin are dropped only after they are back)."""
    steps = STEPS + ((holding, "put_back"), (ft, "_take_back"))
    k = 0
    while True:
        k += 1
        monkeypatch.setattr(ft, "_restored", {})
        entry, path = _world(env, "r%d" % k)
        want = _files(path)
        assert ft.tidy(entry, usage(env), person=True)["ok"]
        assert not os.path.isdir(path)
        n = [0]
        died = False
        with monkeypatch.context() as m:
            for mod, attr in steps:
                real = getattr(mod, attr)

                def wrap(*a, _real=real, **kw):
                    n[0] += 1
                    if n[0] == k:
                        raise _Died
                    return _real(*a, **kw)

                m.setattr(mod, attr, wrap)
            try:
                ft.bring_back(stored(entry["id"]), prepare=False)
            except _Died:
                died = True
        if not died:
            break  # past the last step
        e = stored(entry["id"])
        if ft.tidied(e) or not os.path.isdir(path):
            ft.bring_back(e, prepare=False)
        assert _files(path) == want, (k, _files(path), want)
    assert k > 5


# --------------------------------------------------------------------------- #
# Records 0.24 wrote: a closed entry with exactly 0.24.2's keys, and a
# teardown capture with no server pid or time
# --------------------------------------------------------------------------- #
def test_a_024_closed_entry_tidies_and_comes_back_whole(env, monkeypatch):
    import datetime as _dt

    from backend.session.git import created
    from backend.web.core import recently_closed as rc

    path = os.path.join(env["root"], "old")
    git(env["repo"], "worktree", "add", "-q", "-b", "old", path, "main")
    created.record_created(path, env["repo"], "old", title="old")
    write(os.path.join(path, "README"), "changed in 0.24\n")
    write(os.path.join(path, "new.txt"), "new in 0.24\n")
    at = _dt.datetime.fromtimestamp(time.time() - 20 * 86400).astimezone()
    entry = {  # backend/web/core/recently_closed.py at v0.24.2, key for key
        "id": "old-1",
        "title": "old",
        "branch": "old",
        "folder": path,
        "in_place": False,
        "provisioned": False,
        "closed_at": at.isoformat(),
        "wiped": False,
        "hidden_by": "",
        "shared_branch": "",
        "person": "",
        "data": {
            "title": "old",
            "path": env["repo"],
            "branch": "old",
            "worktree": {
                "repo_path": env["repo"],
                "worktree_path": path,
                "session_name": "old",
                "branch_name": "old",
                "base_commit_sha": git(env["repo"], "rev-parse", "main"),
            },
        },
    }
    rc.update(lambda items: items + [entry])
    want = {n: Path(path, n).read_text() for n in ("README", "new.txt")}
    assert not ft.started_by_agent(entry)  # 0.24 never said: a person's wait
    assert not ft.tidy(entry, usage(env))["ok"]  # its changes keep it by itself
    r = ft.tidy(entry, usage(env), person=True)
    assert r["ok"], r
    assert ft.bring_back(stored("old-1"), prepare=False)
    assert {n: Path(path, n).read_text() for n in want} == want


def test_a_024_capture_ends_nothing():
    old = {"socket": "/tmp/tmux-%d/default" % os.getuid(), "ids": ["%0", "%1"]}
    assert sr.find([old], since=0.0) == []
    assert sr.find([dict(old, server=123)], since=0.0) == []  # no time either


# --------------------------------------------------------------------------- #
# Two servers on one home, as two real processes: a tidy against a Reopen
# --------------------------------------------------------------------------- #
_SIDE = textwrap.dedent("""
    import json, sys, time
    sys.path.insert(0, %(root)r)
    from backend.web.core import finished_tidy as ft
    from backend.web.core import recently_closed as rc
    from backend.web.core import worktree_gc as gc
    what, eid, store, delay = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
    rc._path_fn = lambda: (lambda: store)
    time.sleep(delay)
    e = next(x for x in rc._load_recently_closed() if x["id"] == eid)
    if what == "tidy":
        u = gc.Usage(repos=[sys.argv[5]])
        u.procs = lambda p: ""
        print(json.dumps(ft.tidy(e, u, None, person=True)))
    else:
        try:
            print(json.dumps({"back": ft.bring_back(e, prepare=False)}))
        except Exception as x:
            print(json.dumps({"refused": str(x)}))
    """)


def test_two_servers_race_a_tidy_against_a_reopen(env, monkeypatch, tmp_path):
    import json

    store = str(Path(env["home"]) / "recently_closed.json")
    side = tmp_path / "side.py"
    side.write_text(_SIDE % {"root": str(ROOT)})
    rounds = ((False, 0.0, 0.0), (False, 0.4, 0.0), (True, 0.0, 0.4), (True, 0.0, 0.0))
    for i, (tidied_first, d_tidy, d_back) in enumerate(rounds):
        monkeypatch.setattr(ft, "_restored", {})
        entry, path = _world(env, "race%d" % i)
        want = _files(path)
        if tidied_first:
            assert ft.tidy(entry, usage(env), person=True)["ok"]
        run = [sys.executable, str(side)]
        ps = [
            subprocess.Popen(
                run + ["tidy", entry["id"], store, str(d_tidy), env["repo"]],
                stdout=subprocess.PIPE,
                text=True,
            ),
            subprocess.Popen(
                run + ["reopen", entry["id"], store, str(d_back)],
                stdout=subprocess.PIPE,
                text=True,
            ),
        ]
        t_out, r_out = (
            json.loads(p.communicate(timeout=120)[0].strip().splitlines()[-1])
            for p in ps
        )
        if r_out.get("back") is False:  # reopened as it was: never taken after
            assert t_out.get("ok") is not True, (i, t_out, r_out)
            assert os.path.isdir(path)
        if r_out.get("back") is True:
            assert os.path.isdir(path) and _files(path) == want, (i, t_out, r_out)
        e = stored(entry["id"])
        if ft.tidied(e) or not os.path.isdir(path):
            ft.bring_back(e, prepare=False)
        assert _files(path) == want, (i, t_out, r_out)


def test_a_process_with_mindflocks_environment_is_no_server():
    """Every process a session starts carries MindFlock's environment; on a
    Mac the process table is read with ``ps -E``. Only the command line
    tells a server, never what its environment holds."""
    env = dict(os.environ, MF_SERVER_ARGV="python -m backend.web.run local")
    pid = int(
        subprocess.run(
            ["sh", "-c", "sleep 60 >/dev/null 2>&1 </dev/null & echo $!"],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        ).stdout.strip()
    )
    try:
        time.sleep(0.3)
        table = sr.rows()
        assert table, "the process table can't be read here"
        row = next(r for r in table if r["pid"] == pid)
        assert "backend.web.run" not in row["cmd"] and "sleep" in row["cmd"]
        assert pid not in sr._spared(table)
    finally:
        _end(pid)
