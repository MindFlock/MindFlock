"""An abort and a placement of one session's carried conversation, and the
proof that the copy resumed it (third read of #584, findings 4, 5, the
"reused pid" Low item; docs/placement.md "The conversation").

What is pinned:

- **The proof asks the copy's own config dir** (finding 4): Claude Code's
  list of its live sessions (``claude agents --json``) holds only the
  sessions of its ``CLAUDE_CONFIG_DIR``. A stub ``claude`` executable on
  ``PATH`` answers from the dir it is run with, so the environment is really
  passed; the list is cached per dir, and the ambient login's probe runs as
  before.
- **Placing and undoing exclude each other** (finding 5), across threads
  and across processes: an abort that arrives at ANY step of a placement
  waits for it and undoes it, or marks it so it stops before it changes an
  existing file; a placement that arrives during an undo waits. Either
  way the person's old file ends under its own name, nothing is left only
  as ``.kept-N``, and the race "replace between the undo's check and its
  unlink" can't happen. A lock holder that died frees the lock; an undo
  that must not wait goes on in the background.
- **A pid another process took since** does not keep a crashed plan from
  being repaired at start (Low a).
- **The abort undoes only once the copy's agent really stopped** (fourth
  read, item 1): with the teardown on its pool, as in a server, and a kill
  that takes time; an agent still stopping, or whose stop failed, is undone
  later, once tmux answers that it is gone.
- **A late undo never touches a newer placement** (fourth read, item 7),
  and an undo from the move's own record compares bytes first.

Scratch homes (tmp_path), a stub ``claude`` script; never a real CLI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import pytest

from backend.providers import auth_profiles as AP
from backend.providers import claude as C
from backend.providers import profile_home as PH
from backend.providers import thread_markers as TM
from backend.session import tmux
from backend.web.core import session_handoff as SH
from tests.unit.test_carry_conversation import (  # noqa: F401 — the fixture
    SID,
    TRANSCRIPT,
    _bundle_files,
    _conv,
    _file_sha,
    _scratch,
    _sha,
    _tree,
    _write,
)
from tests.unit.test_carry_conversation_safety import (
    OLD,
    OLD_TODO,
    _dest,
    _land,
    _target,
)

POSIX = pytest.mark.skipif(os.name == "nt", reason="a POSIX stub script")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --------------------------------------------------------------------------- #
# Finding 4: the proof is asked in the config dir the copy launched with
# --------------------------------------------------------------------------- #
@pytest.fixture
def stub_claude(tmp_path, monkeypatch):
    """A ``claude`` on PATH that answers ``agents --json`` with the
    sessions listed in ``$CLAUDE_CONFIG_DIR/live.json`` (``[]`` without
    one), and logs each run's ``CLAUDE_CONFIG_DIR``. The agents caches
    start empty."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "claude-runs.log"
    script = bin_dir / "claude"
    script.write_text(
        "#!/bin/sh\n"
        '[ "$1" = agents ] || exit 2\n'
        'echo "${CLAUDE_CONFIG_DIR:-unset}" >> "%s"\n'
        'f="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/live.json"\n'
        'if [ -f "$f" ]; then cat "$f"; else echo "[]"; fi\n' % log
    )
    script.chmod(0o755)
    # Only the stub: never a real claude from the user's own PATH.
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % bin_dir)
    monkeypatch.delenv("MINDFLOCK_DISABLE_AGENTS_JSON", raising=False)
    monkeypatch.setattr(
        C,
        "_agents_cache",
        {
            "at": float("-inf"),
            "map": {},
            "good": {},
            "good_at": float("-inf"),
            "inflight": False,
        },
    )
    monkeypatch.setattr(C, "_agents_caches_by_dir", {})
    monkeypatch.setattr(C, "helper_skip_reason", lambda argv, env=None: "")

    def runs():
        return log.read_text().split() if log.exists() else []

    return runs


def _live(cfg: str, *sids: str) -> None:
    os.makedirs(cfg, exist_ok=True)
    with open(os.path.join(cfg, "live.json"), "w", encoding="utf-8") as f:
        json.dump([{"sessionId": s, "status": "idle"} for s in sids], f)


@POSIX
class TestTheProofAsksTheCopysConfigDir:
    @pytest.fixture
    def accounts(self, tmp_path, monkeypatch, _scratch):
        """The copy runs as account "dst" (its own config dir); the server's
        own login (ambient) is ``cfg-src``, as _scratch sets it."""
        dst = AP.AuthProfileConfig(id="dst", kind="account", config_dir=_scratch["dst"])
        monkeypatch.setattr(AP, "load_profiles", lambda: [dst])
        record = {"value": None}
        monkeypatch.setattr(PH, "_launch_profile", lambda name: record["value"])
        # The account's list names the resumed conversation; the ambient
        # login's list names another one.
        _live(_scratch["dst"], SID)
        _live(_scratch["src"], "99999999-2222-4333-8444-555555555555")
        return record

    def test_the_launch_record_names_the_dir(self, accounts, stub_claude, _scratch):
        name = tmux.to_mindflock_tmux_name("moved")
        accounts["value"] = "dst"  # its tmux session: launched as "dst"
        assert C.moved_resume_seen(name, SID)
        assert stub_claude() == [_scratch["dst"]]
        # The same copy launched on the ambient login: that login's list.
        accounts["value"] = ""
        assert not C.moved_resume_seen(name, SID)
        assert stub_claude()[-1] == _scratch["src"]  # the server's own env

    def test_without_a_launch_record_the_stored_profile_names_it(
        self, accounts, stub_claude, _scratch
    ):
        name = tmux.to_mindflock_tmux_name("moved")
        assert C.moved_resume_seen(name, SID, profile_id="dst")
        assert stub_claude() == [_scratch["dst"]]
        assert not C.moved_resume_seen(name, SID)  # unknown: the ambient list

    def test_decide_asks_with_the_copys_profile(self, accounts, stub_claude, _scratch):
        """The whole path: decide() → moved_resume_seen() → the stub run
        with the copy's CLAUDE_CONFIG_DIR."""
        name = tmux.to_mindflock_tmux_name("moved")
        C.expect_moved_conversation(name, SID)
        TM.record(name, SID)
        from backend.providers import carried

        carried.mark_launched(name, C._MOVED_SUFFIX)
        rec = {"state": "continued", "agent": "claude", "id": SID, "name": name}
        assert SH.decide(dict(rec, profile="dst"), 1.0) == ("continued", "")
        # An older record without the copy's profile: the ambient list.
        assert SH.decide(rec, 1.0) == ("", "")

    def test_each_dir_has_its_own_cache_and_the_ambient_one_is_unchanged(
        self, accounts, stub_claude, _scratch
    ):
        assert C._agents_state_map() == {"99999999-2222-4333-8444-555555555555": "idle"}
        assert C._agents_state_map(_scratch["dst"]) == {SID: "idle"}
        # Within the TTL each list is served from its own cache.
        assert C._agents_state_map() == {"99999999-2222-4333-8444-555555555555": "idle"}
        assert C._agents_state_map(_scratch["dst"]) == {SID: "idle"}
        assert stub_claude() == [_scratch["src"], _scratch["dst"]]
        assert C._agents_cache["map"] == {
            "99999999-2222-4333-8444-555555555555": "idle"
        }

    def test_the_ambient_probe_passes_no_env(self, monkeypatch):
        """The ambient login's probe is the call it always was."""
        seen = []

        def run(argv, **kw):
            seen.append(kw)
            return subprocess.CompletedProcess(argv, 0, b"[]", b"")

        monkeypatch.setattr(subprocess, "run", run)
        monkeypatch.delenv("MINDFLOCK_DISABLE_AGENTS_JSON", raising=False)
        monkeypatch.setattr(C, "helper_skip_reason", lambda argv, env=None: "")
        monkeypatch.setattr(
            C,
            "_agents_cache",
            {"at": float("-inf"), "map": {}, "good": {}, "good_at": float("-inf")},
        )
        monkeypatch.setattr(C, "_agents_caches_by_dir", {})
        C._agents_state_map()
        C._agents_state_map("/some/account")
        assert "env" not in seen[0]
        assert seen[1]["env"]["CLAUDE_CONFIG_DIR"] == "/some/account"


# --------------------------------------------------------------------------- #
# Finding 5: placing and undoing exclude each other
# --------------------------------------------------------------------------- #
_OPS = ("link", "replace", "rename", "unlink", "mkdir", "rmdir")


class _Pauser:
    """Every file-system change made by ONE thread is a numbered step; that
    thread stops before step ``k`` until :meth:`go`. ``where``: a predicate
    on the call that alone counts (default: every change)."""

    def __init__(self, m, k: int, where=None) -> None:
        self.k = k
        self.n = 0
        self.tid = None
        self.at = threading.Event()
        self._go = threading.Event()
        self.where = where
        self.what = ""

        def wrap(name, real, flags_of=None):
            def f(*a, **kw):
                if threading.get_ident() == self.tid and (
                    flags_of is None or flags_of(a) & os.O_CREAT
                ):
                    if self.where is None or self.where(name, a):
                        self.n += 1
                        if self.n == self.k:
                            self.what = "%s %s" % (name, a[:2])
                            self.at.set()
                            assert self._go.wait(20), "never let go"
                return real(*a, **kw)

            return f

        for name in _OPS:
            m.setattr(os, name, wrap(name, getattr(os, name)))
        m.setattr(os, "open", wrap("open", os.open, lambda a: a[1]))

    def run(self, fn, out: dict, key: str) -> threading.Thread:
        def body():
            self.tid = threading.get_ident()
            try:
                out[key] = fn()
            finally:
                self.at.set()  # finished before step k: nothing waits

        t = threading.Thread(target=body, daemon=True)
        t.start()
        return t

    def go(self) -> None:
        self._go.set()


def _holds(name: str, tid) -> bool:
    cur = SH._HELD.get(name)
    return bool(cur) and cur[0] == tid


def _undone(cfg: str, before: dict, d: dict, name: str) -> None:
    """The person's files are back as they were, under their own names;
    nothing placed, kept or planned is left; the copy resumes nothing."""
    assert _tree(cfg) == before
    assert _file_sha(d["transcript"]) == _sha(OLD)
    assert _file_sha(d["todo"]) == _sha(OLD_TODO)
    assert not os.path.exists(d["history"])
    assert not os.path.exists(SH._plan_path(name))
    assert not os.path.exists(SH._named_path(name, SH.PLACED_SUFFIX))
    assert TM.read(name) != SID and C.moved_conversation(name) == ""


def _setup(tmp_path, dirs, key):
    inst, title, cfg, wt = _target(tmp_path, dirs, key)
    d = _dest(cfg, wt)
    _write(d["transcript"], OLD)
    _write(d["todo"], OLD_TODO)
    return inst, title, cfg, wt, d, _tree(cfg), tmux.to_mindflock_tmux_name(title)


class _Crash(BaseException):
    """The process dies here."""


def _crashed_half_way(monkeypatch, inst, title, wt, d, key="K1"):
    """A placement cut off right before the transcript's replace: its plan
    on disk, the old transcript's second name (``.kept-1``) beside it."""
    real = os.replace

    def replace(a, b, **kw):
        if b == d["transcript"] and ".mf-incoming-" in str(a):
            raise _Crash()
        return real(a, b, **kw)

    with monkeypatch.context() as m:
        m.setattr(os, "replace", replace)
        with pytest.raises(_Crash):
            SH.receive_conversation(
                inst, title, wt, _conv(_land(_bundle_files())), "laptop", key=key
            )
    assert os.path.isfile(d["transcript"] + ".kept-1")
    assert _file_sha(d["transcript"]) == _sha(OLD)


class TestAnAbortDuringAPlacement:
    def test_at_every_step_of_the_placement(self, tmp_path, monkeypatch, _scratch):
        """The abort arrives while the placement is stopped at step k (for
        every k): it waits for the placement's lock (or, before the
        placement took it, takes it first and the placement then stops on
        its mark). At the end: the old files back under their own names,
        nothing else, whichever came first."""
        finished = False
        for k in range(1, 200):
            inst, title, cfg, wt, d, before, name = _setup(
                tmp_path, _scratch, "s%d" % k
            )
            conv = _conv(_land(_bundle_files()))
            out: dict = {}
            with monkeypatch.context() as m:
                p = _Pauser(m, k)
                placer = p.run(
                    lambda: SH.receive_conversation(
                        inst, title, wt, conv, "laptop", key="K1"
                    ),
                    out,
                    "placed",
                )
                assert p.at.wait(20)
                if not placer.is_alive() or p.n < k:
                    finished = True  # every step passed: k is past the end
                aborter = threading.Thread(
                    target=lambda: out.setdefault(
                        "undone", SH.unplace_conversation(None, title, key="K1")
                    ),
                    daemon=True,
                )
                aborter.start()
                if _holds(name, p.tid):
                    # The placement holds the lock: the abort waits for it.
                    aborter.join(0.3)
                    assert aborter.is_alive(), (k, p.what)
                p.go()
                placer.join(20)
                aborter.join(20)
                assert not placer.is_alive() and not aborter.is_alive(), k
            assert out["undone"] is True, k
            _undone(cfg, before, d, name)
            assert out["placed"]["state"] in ("summary", "continued"), k
            if out["placed"]["state"] == "summary":
                assert out["placed"]["reason"] == SH.CALLED_OFF, (k, out)
            if finished:
                break
        else:
            pytest.fail("the placement never finished")
        assert k > 15  # the lock, the plan, folders, three files, the marker

    def test_at_every_step_of_the_undo(self, tmp_path, monkeypatch, _scratch):
        """The other order: the abort is undoing a placement that stopped
        half-way (stopped at each of its steps) when the placement of the
        same move comes again: it waits, then stops on the abort's mark.
        The old files end under their own names, nothing else."""
        finished = False
        for k in range(1, 100):
            inst, title, cfg, wt, d, before, name = _setup(
                tmp_path, _scratch, "u%d" % k
            )
            _crashed_half_way(monkeypatch, inst, title, wt, d)
            conv = _conv(_land(_bundle_files()))
            out: dict = {}
            with monkeypatch.context() as m:
                p = _Pauser(m, k)
                aborter = p.run(
                    lambda: SH.unplace_conversation(None, title, key="K1"),
                    out,
                    "undone",
                )
                assert p.at.wait(20)
                if not aborter.is_alive() or p.n < k:
                    finished = True
                placer = threading.Thread(
                    target=lambda: out.setdefault(
                        "placed",
                        SH.receive_conversation(
                            inst, title, wt, conv, "laptop", key="K1"
                        ),
                    ),
                    daemon=True,
                )
                placer.start()
                if _holds(name, p.tid):
                    placer.join(0.3)
                    assert placer.is_alive(), (k, p.what)
                p.go()
                aborter.join(20)
                placer.join(20)
                assert not placer.is_alive() and not aborter.is_alive(), k
            _undone(cfg, before, d, name)
            assert out["placed"]["state"] == "summary", k
            assert out["placed"]["reason"] == SH.CALLED_OFF, (k, out)
            if finished:
                break
        else:
            pytest.fail("the undo never finished")
        assert k > 4

    def test_the_replace_between_check_and_unlink_cannot_happen(
        self, tmp_path, monkeypatch, _scratch
    ):
        """Reader's 5(b): the undo found the old file still in place and is
        about to drop its second name (``.kept-1``) when a placement (here
        a NEW move, which the abort's mark does not stop) wants to replace
        the transcript. It can't before the undo is done: the old file is
        never lost; afterwards it is kept beside the new one."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "race")
        _crashed_half_way(monkeypatch, inst, title, wt, d)
        conv = _conv(_land(_bundle_files()))
        aside = d["transcript"] + ".kept-1"
        out: dict = {}
        with monkeypatch.context() as m:
            p = _Pauser(m, 1, where=lambda n, a: n == "unlink" and a[0] == aside)
            aborter = p.run(
                lambda: SH.unplace_conversation(None, title, key="K1"), out, "undone"
            )
            assert p.at.wait(20) and p.n == 1  # checked, not yet unlinked
            assert _holds(name, p.tid)
            placer = threading.Thread(
                target=lambda: out.setdefault(
                    "placed",
                    SH.receive_conversation(inst, title, wt, conv, "laptop", key="K2"),
                ),
                daemon=True,
            )
            placer.start()
            placer.join(0.3)
            assert placer.is_alive()
            assert _file_sha(d["transcript"]) == _sha(OLD)  # never replaced yet
            p.go()
            aborter.join(20)
            placer.join(20)
        assert out["placed"]["state"] == "continued"
        assert _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
        assert _file_sha(aside) == _sha(OLD)  # the old file, kept beside it

    def test_an_abort_after_the_placement_puts_the_old_file_back(
        self, tmp_path, _scratch
    ):
        """The move's record reached the abort too late (rec None): the
        record of the whole placement on disk is what it undoes."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "late")
        got = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="K1"
        )
        assert got["state"] == "continued"
        assert os.path.isfile(SH._named_path(name, SH.PLACED_SUFFIX))
        # Another move's abort undoes nothing of it.
        assert SH.unplace_conversation(None, title, key="K9")
        assert _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
        assert SH.unplace_conversation(None, title, key="K1")
        _undone(cfg, before, d, name)

    def test_what_the_copy_added_is_kept_and_the_old_file_comes_back(
        self, tmp_path, _scratch
    ):
        """The copy's agent wrote to the placed transcript before the abort:
        the old file still comes back under its own name, and what was
        written is kept as a new ``.kept-N``: nothing is lost."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "wrote")
        SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="K1"
        )
        with open(d["transcript"], "ab") as f:
            f.write(b'{"type":"user","message":{"content":"a turn there"}}\n')
        grown = _file_sha(d["transcript"])
        assert SH.unplace_conversation(None, title, key="K1")
        assert _file_sha(d["transcript"]) == _sha(OLD)
        folder = os.path.dirname(d["transcript"])
        kept = [n for n in os.listdir(folder) if ".kept-" in n]
        assert len(kept) == 1  # what the copy wrote, and nothing else
        assert _file_sha(os.path.join(folder, kept[0])) == grown

    def test_a_released_placement_is_never_undone(self, tmp_path, _scratch):
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "kept")
        got = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="K1"
        )
        SH.keep_placement(title, "K1")
        placed = SH._read_json(SH._named_path(name, SH.PLACED_SUFFIX))
        assert placed["key"] == "K1" and placed["kept"] is True
        assert not os.path.exists(SH._named_path(name, SH.ABORT_SUFFIX))
        # Not even from the move's own record.
        SH.unplace_conversation(got, title, key="K1")
        assert _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
        assert TM.read(name) == SID and C.moved_conversation(name) != ""


# --------------------------------------------------------------------------- #
# Fourth read, item 7: a late undo never touches a newer placement's files
# --------------------------------------------------------------------------- #
class TestALateUndo:
    """The undo of move 1 can come late (it waited for the lock in the
    background) — after move 2 placed the same conversation for the same
    session. Move 2's files, its resume marker and its record stay."""

    def _twice(self, tmp_path, dirs, key):
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, dirs, key)
        r1 = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="move1"
        )
        r2 = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="move2"
        )
        assert r1["state"] == r2["state"] == "continued"
        return title, d, name, r1, r2

    def _move2_intact(self, d, name):
        assert _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
        assert TM.read(name) == SID and C.moved_conversation(name) != ""
        folder = os.path.dirname(d["transcript"])
        # The person's old file was never lost: kept beside it.
        kept = [n for n in os.listdir(folder) if ".kept-" in n]
        assert any(_file_sha(os.path.join(folder, n)) == _sha(OLD) for n in kept)

    def test_after_the_newer_move_placed(self, tmp_path, _scratch):
        title, d, name, r1, r2 = self._twice(tmp_path, _scratch, "late1")
        assert SH.unplace_conversation(r1, title, key="move1")
        self._move2_intact(d, name)
        placed = SH._read_json(SH._named_path(name, SH.PLACED_SUFFIX))
        assert placed["key"] == "move2"
        # Move 2's own abort still undoes move 2.
        assert SH.unplace_conversation(r2, title, key="move2")
        assert not os.path.exists(SH._named_path(name, SH.PLACED_SUFFIX))

    def test_after_the_newer_move_was_released(self, tmp_path, _scratch):
        title, d, name, r1, r2 = self._twice(tmp_path, _scratch, "late2")
        SH.keep_placement(title, "move2")
        assert SH.unplace_conversation(r1, title, key="move1")
        self._move2_intact(d, name)

    def test_the_record_undo_removes_only_its_own_bytes(self, tmp_path, _scratch):
        """No record of the whole placement on disk (an older MindFlock's
        move): the undo from the move's record compares bytes. A file the
        copy's agent wrote to is kept under a new ``.kept-N`` name before
        the old one comes back; a placed file with other bytes now stays."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "rec")
        got = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="K1"
        )
        assert got["sha"][d["transcript"]] == _sha(TRANSCRIPT)
        os.unlink(SH._named_path(name, SH.PLACED_SUFFIX))
        with open(d["transcript"], "ab") as f:
            f.write(b'{"type":"user","message":{"content":"a turn there"}}\n')
        grown = _file_sha(d["transcript"])
        hist = os.path.join(d["history"], "abc123@v1")
        _write(hist, b"someone else's bytes\n")
        assert SH.unplace_conversation(got, title, key="K1")
        assert _file_sha(d["transcript"]) == _sha(OLD)
        folder = os.path.dirname(d["transcript"])
        kept = [n for n in os.listdir(folder) if ".kept-" in n]
        assert [_file_sha(os.path.join(folder, n)) for n in kept] == [grown]
        assert _file_sha(hist) == _sha(b"someone else's bytes\n")


class TestTheLock:
    def test_an_undo_that_must_not_wait_goes_on_in_the_background(
        self, tmp_path, monkeypatch, _scratch
    ):
        """The orphan sweep runs on the event loop: it never waits for the
        lock, and the undo still happens once the lock is free."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "bg")
        _crashed_half_way(monkeypatch, inst, title, wt, d)
        held, free = threading.Event(), threading.Event()

        def holder():
            with SH._carry_lock(name):
                held.set()
                free.wait(20)

        threading.Thread(target=holder, daemon=True).start()
        assert held.wait(5)
        t0 = time.monotonic()
        assert SH.unplace_conversation(None, title, key="K1", wait=False) is False
        # Waiting for the lock would last the holder's 20 s: half that is
        # room for any runner, and still far from a wait.
        assert time.monotonic() - t0 < 10
        assert os.path.isfile(SH._plan_path(name))  # not yet
        free.set()
        for _ in range(200):
            if not os.path.exists(SH._plan_path(name)):
                break
            time.sleep(0.05)
        _undone(cfg, before, d, name)

    def test_another_process_holds_it_and_its_death_frees_it(
        self, tmp_path, monkeypatch, _scratch
    ):
        """Two servers on one home: the lock is the other process's too.
        That process dies holding it: the waiting undo goes on."""
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "proc")
        _crashed_half_way(monkeypatch, inst, title, wt, d)
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys, time\n"
                "from backend.web.core import session_handoff as SH\n"
                "with SH._carry_lock(sys.argv[1], None):\n"
                "    print('held', flush=True)\n"
                "    time.sleep(60)\n",
                name,
            ],
            cwd=REPO,
            stdout=subprocess.PIPE,
            text=True,
        )
        try:
            assert child.stdout.readline().strip() == "held"
            with pytest.raises(SH._Busy):
                with SH._carry_lock(name, 0.2):
                    pass
            monkeypatch.setattr(SH, "LOCK_WAIT_S", 0.3)
            assert SH.unplace_conversation(None, title, key="K1") is False
            assert os.path.isfile(SH._plan_path(name))  # it waited, undid nothing
            child.kill()  # dies holding it
            child.wait(10)
            for _ in range(200):
                if not os.path.exists(SH._plan_path(name)):
                    break
                time.sleep(0.05)
            _undone(cfg, before, d, name)
        finally:
            if child.poll() is None:
                child.kill()

    def test_a_thread_that_holds_it_takes_it_again(self, _scratch):
        with SH._carry_lock("mindflock_x", 0):
            with SH._carry_lock("mindflock_x", 0):
                pass
            assert SH._HELD["mindflock_x"][1] == 1
        assert "mindflock_x" not in SH._HELD


# --------------------------------------------------------------------------- #
# Low (a): a pid another process took since
# --------------------------------------------------------------------------- #
class TestAReusedPid:
    def test_a_plan_whose_pid_is_another_process_now_is_repaired(self, _scratch):
        live = subprocess.Popen(["sleep", "30"])
        try:
            started = SH._proc_start(live.pid)
            assert started is not None
            name = tmux.to_mindflock_tmux_name("reused")
            # Written by a process that had this pid before (another start).
            SH._save_plan(
                name,
                {
                    "v": 1,
                    "name": name,
                    "pid": live.pid,
                    "pid_start": started - 1,
                    "files": [],
                },
            )
            assert SH.repair_placements() == [name]
            # Its own process, still running: left to it.
            SH._save_plan(
                name,
                {
                    "v": 1,
                    "name": name,
                    "pid": live.pid,
                    "pid_start": started,
                    "files": [],
                },
            )
            assert SH.repair_placements() == []
            assert os.path.isfile(SH._plan_path(name))
        finally:
            live.kill()
            live.wait()

    def test_a_placement_stores_its_process_start(
        self, tmp_path, monkeypatch, _scratch
    ):
        inst, title, cfg, wt, d, before, name = _setup(tmp_path, _scratch, "pid")
        _crashed_half_way(monkeypatch, inst, title, wt, d)
        with open(SH._plan_path(name), encoding="utf-8") as f:
            plan = json.load(f)
        assert plan["pid"] == os.getpid()
        assert plan["pid_start"] == SH._proc_start(os.getpid()) is not None
        assert plan["key"] == "K1"


# --------------------------------------------------------------------------- #
# Finding 6 in the orphan path: undone only once its agent is closed
# --------------------------------------------------------------------------- #
class TestTheOrphanPath:
    def test_the_conversation_goes_only_after_the_agent_closed(self, monkeypatch):
        from types import SimpleNamespace

        from backend.web.core import placement_handoff as Hd

        undone = []
        kill = {"fails": True}

        def kill_agent(title):
            if kill["fails"]:
                raise RuntimeError("tmux did not answer")

        srv = SimpleNamespace(
            _kill_agent_session=kill_agent,
            _shell_tmux_name=lambda t: t + "_sh",
            _kill_named_session=lambda n: None,
            _prompt_queue=SimpleNamespace(remove_item=lambda t, i: None),
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(Hd, "_tmux_is_copys", lambda rec, n: ("other", ""))
        monkeypatch.setattr(Hd, "_drop_received", lambda hid: None)
        monkeypatch.setattr(
            SH,
            "unplace_conversation",
            lambda rec, title="", key="", wait=True: undone.append((key, wait)),
        )
        stopped = {"yes": False}
        later = []
        monkeypatch.setattr(Hd, "copy_stopped", lambda t, timeout=0: stopped["yes"])
        monkeypatch.setattr(
            Hd, "undo_when_stopped", lambda h, conv, t: later.append((h, t))
        )
        hid = "abc123def456"  # pragma: allowlist secret
        rec = {"title": "moved", "conversation": {"name": "mindflock_moved"}}
        Hd._end_orphan(hid, rec, kill=True)
        # Its agent may still run on it: undone later, once it has stopped.
        assert undone == [] and later == [(hid, "moved")]
        kill["fails"] = False
        Hd._end_orphan(hid, rec, kill=True)  # killed, but still stopping
        assert undone == [] and len(later) == 2
        stopped["yes"] = True
        Hd._end_orphan(hid, rec, kill=True)
        # In the sweep (the event loop): never waits for the lock.
        assert undone == [(hid, False)] and len(later) == 2
        Hd._end_orphan(hid, rec, kill=False)  # nothing of it runs
        assert undone[-1] == (hid, False) and len(later) == 2


# --------------------------------------------------------------------------- #
# Fourth read, item 1: the abort undoes only once the copy's agent stopped
# --------------------------------------------------------------------------- #
@pytest.fixture
def ending(monkeypatch, tmp_path):
    """A server whose closes run as in production: the answer comes once
    the close is recorded, the tmux kill later on the teardown pool
    (``INLINE`` off; tests/conftest.py turns it on for every other test)."""
    from backend.web.core import session_teardown as td
    from tests.unit._ending import world

    eng, calls = world(monkeypatch, tmp_path)
    monkeypatch.setattr(td, "INLINE", False)
    monkeypatch.setattr(td, "_sleep_between", lambda s: None)
    yield eng, calls
    assert td.drain(10)


class TestAnAbortWaitsForTheAgent:
    """The sender's abort reaches the route; the copy closes for real (a
    fake tmux whose kill takes time and whose agent writes its exit record
    into the transcript it runs on, as Claude Code does)."""

    def _abort(self, monkeypatch, tmp_path, dirs, calls, eng, key, kill):
        import asyncio

        from backend.web import server
        from backend.web.core import placement_handoff as Hd
        from backend.web.routes import placement_moves as PM
        from tests.unit._ending import add

        inst, title, cfg, wt, d, before, name = _setup(tmp_path, dirs, key)
        rec = SH.receive_conversation(
            inst, title, wt, _conv(_land(_bundle_files())), "laptop", key="K1"
        )
        add(eng, calls, title, tmp_path)
        log = []

        def kill_agent(t):
            kill(name)
            with open(d["transcript"], "ab") as f:
                f.write(b'{"type":"system","subtype":"exit"}\n')
            log.append("agent stopped")
            if name not in calls.stuck:
                calls.live.discard(name)

        monkeypatch.setattr(server, "_kill_agent_session", kill_agent)
        monkeypatch.setattr(PM, "_sender_refusal", lambda r, t: None)
        monkeypatch.setattr(
            Hd, "received", lambda hid: {"title": title, "conversation": rec}
        )
        monkeypatch.setattr(
            Hd,
            "abort",
            lambda hid: {"ok": True, "title": title, "queued": ["typed there"]},
        )
        monkeypatch.setattr(Hd, "is_copy", lambda h, i: True)
        real = Hd.finish_abort

        def finish(*a):
            log.append("undo")
            return real(*a)

        monkeypatch.setattr(Hd, "finish_abort", finish)
        resp = asyncio.run(PM.post_abort("K1", None))
        return resp, d, name, log

    def test_the_undo_waits_for_a_kill_that_takes_time(
        self, monkeypatch, tmp_path, _scratch, ending
    ):
        eng, calls = ending
        resp, d, name, log = self._abort(
            monkeypatch,
            tmp_path,
            _scratch,
            calls,
            eng,
            "slow",
            lambda n: time.sleep(0.4),
        )
        assert resp.status_code == 200
        assert log == ["agent stopped", "undo"]
        # The old conversation is back, untouched by the exit record (that
        # went with the copy's transcript, kept beside it).
        assert _file_sha(d["transcript"]) == _sha(OLD)

    def test_an_agent_still_stopping_is_undone_later(
        self, monkeypatch, tmp_path, _scratch, ending
    ):
        from backend.web.core import placement_handoff as Hd

        eng, calls = ending
        monkeypatch.setattr(Hd, "ABORT_STOP_WAIT_S", 0.2)
        monkeypatch.setattr(Hd, "UNDO_LATER_POLL_S", 0.05)
        gate = threading.Event()
        resp, d, name, log = self._abort(
            monkeypatch,
            tmp_path,
            _scratch,
            calls,
            eng,
            "slower",
            lambda n: gate.wait(10),
        )
        body = json.loads(resp.body)
        assert resp.status_code == 409 and body["code"] == "close_failed"
        assert body["closing"] is True
        assert body["queued"] == ["typed there"]  # the close cleared its queue
        # Nothing undone: the placement and its record stay.
        assert log == [] and _file_sha(d["transcript"]) == _sha(TRANSCRIPT)
        assert SH._read_json(SH._named_path(name, SH.PLACED_SUFFIX))["key"] == "K1"
        gate.set()
        _until(lambda: _file_sha(d["transcript"]) == _sha(OLD))
        assert log == ["agent stopped", "undo"]

    def test_a_stop_that_failed_undoes_nothing_until_the_agent_is_gone(
        self, monkeypatch, tmp_path, _scratch, ending
    ):
        from backend.web.core import placement_handoff as Hd
        from backend.web.core import session_teardown as td

        eng, calls = ending
        monkeypatch.setattr(Hd, "UNDO_LATER_POLL_S", 0.05)
        resp, d, name, log = self._abort(
            monkeypatch,
            tmp_path,
            _scratch,
            calls,
            eng,
            "x",
            lambda n: calls.stuck.add(n),
        )
        assert resp.status_code == 409 and json.loads(resp.body)["closing"]
        assert td.drain(10) and td.failed()
        time.sleep(0.3)
        assert "undo" not in log  # its agent still runs on it, on the copy's
        with open(d["transcript"], "rb") as f:
            assert f.read().startswith(TRANSCRIPT)
        calls.stuck.discard(name)
        calls.live.discard(name)  # stopped by hand at last
        _until(lambda: _file_sha(d["transcript"]) == _sha(OLD))

    def test_the_waits_fit_inside_the_senders_wait(self):
        from backend.web.core import placement_handoff as Hd

        assert Hd.ABORT_STOP_WAIT_S + Hd.ABORT_LOCK_WAIT_S <= Hd.ABORT_ASK_S - 5


def _until(ok, timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not ok():
        assert time.monotonic() < end, "never happened"
        time.sleep(0.02)
