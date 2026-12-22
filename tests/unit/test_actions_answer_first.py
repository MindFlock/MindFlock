"""Session actions answer before their slow tail (audit-actions ranks 3 to 6).

* Pause, Resume, Set parent, Set profile and the background starts never run
  ``ENGINE.save()`` on the event loop: the state lock and the read-merge-write
  used to hold every request and every terminal socket while they ran.
* Sleep answers once the agent's tmux session is gone and the row says so;
  reaping what is left of its process tree (up to 9 s) runs behind it.
* Merge PR answers when the merge has landed; the fetch of the base (up to
  120 s on a slow remote) runs behind it and republishes the row.
* Rename runs its tmux calls outside the registry lock, with the new name
  reserved meanwhile.
"""

from __future__ import annotations

import ast
import asyncio
import json
import threading
import time
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend import session as session_mod
from backend.web import server
from backend.web.core import rename, session_teardown, sleep

ROOT = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------- #
# Rank 3: no engine save on the event loop                                     #
# --------------------------------------------------------------------------- #
def _own_calls(fn: ast.AsyncFunctionDef):
    """Call nodes that run in ``fn`` itself: not in a nested plain ``def`` or
    lambda (those run where they are called: a thread), but including nested
    ``async def`` bodies, which run on the loop too."""
    out = []
    stack = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.Lambda)):
            continue
        if isinstance(node, ast.Call):
            out.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def test_no_async_function_in_the_server_saves_the_engine_on_the_loop():
    tree = ast.parse((ROOT / "backend" / "web" / "server.py").read_text())
    bad = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.AsyncFunctionDef):
            continue
        for call in _own_calls(fn):
            f = call.func
            if (
                isinstance(f, ast.Attribute)
                and f.attr == "save"
                and isinstance(f.value, ast.Name)
                and f.value.id == "ENGINE"
            ):
                bad.append("%s:%d" % (fn.name, call.lineno))
    assert bad == []


class _PauseInst:
    Title = "w"
    PeerShare = ""
    Status = session_mod.Paused

    def __init__(self):
        self.paused_on = None

    def Pause(self):
        self.paused_on = threading.current_thread()


@pytest.fixture
def pausable(monkeypatch):
    inst = _PauseInst()
    seen = SimpleNamespace(inst=inst, save_on=None, drops=[])
    monkeypatch.setattr(server, "_moving_refusal", lambda t: None)
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (inst, None))
    monkeypatch.setattr(server, "_instance_json", lambda i: {"title": i.Title, "status": "paused"})
    monkeypatch.setattr(server._sleep, "drop", lambda t: seen.drops.append(("sleep", threading.current_thread())))
    monkeypatch.setattr(server._held, "drop", lambda t: seen.drops.append(("held", threading.current_thread())))

    def slow_save(*a, **k):
        seen.save_on = threading.current_thread()
        time.sleep(0.3)

    monkeypatch.setattr(server.ENGINE, "save", slow_save)
    return seen


def test_pause_keeps_the_event_loop_free_while_it_saves(pausable):
    async def go():
        ticks = 0
        stop = asyncio.Event()

        async def beat():
            nonlocal ticks
            while not stop.is_set():
                ticks += 1
                await asyncio.sleep(0.01)

        beating = asyncio.create_task(beat())
        resp = await server.instance_pause("w")
        stop.set()
        await beating
        return resp, ticks

    resp, ticks = asyncio.run(go())
    assert resp.status_code == 200 and json.loads(bytes(resp.body))["status"] == "paused"
    main = threading.main_thread()
    assert pausable.save_on is not None and pausable.save_on is not main
    assert [t is not main for _, t in pausable.drops] == [True, True]
    # A 0.3 s save on the loop would leave one or two beats; off it, dozens.
    assert ticks >= 10


# --------------------------------------------------------------------------- #
# Rank 4: Sleep answers after the kill                                         #
# --------------------------------------------------------------------------- #
class _SleepSrv(SimpleNamespace):
    def __init__(self):
        super().__init__()
        self.live = {"a"}
        self.republished = []
        self.killed = []

    def _live_session_name(self, name):
        return name if name == "mindflock_a" and "a" in self.live else None

    def _kill_agent_session(self, title):
        self.killed.append(title)
        self.live.discard(title)

    def _clear_exit_marker(self, name):
        pass

    def _republish_session(self, title):
        self.republished.append(title)
        return {}


@pytest.fixture
def sleeping(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".mindflock").mkdir()
    sleep._STORE.reset()
    monkeypatch.setattr(sleep, "_outside_clients", lambda name: 0)
    monkeypatch.setattr(sleep, "_pane_tree", lambda name: [(4242, 1)])
    monkeypatch.setattr(sleep, "_tree_mb", lambda tree: 10)
    yield
    sleep._STORE.reset()


def test_sleep_returns_once_the_agent_is_stopped_and_reaps_behind_it(sleeping, monkeypatch):
    monkeypatch.setattr(session_teardown, "INLINE", False)
    release = threading.Event()
    reaped = threading.Event()

    def slow_reap(tree, wait=0):
        release.wait(5)
        reaped.set()
        return 1

    monkeypatch.setattr(sleep, "_reap", slow_reap)
    srv = _SleepSrv()
    t0 = time.monotonic()
    assert sleep.put_to_sleep(srv, object(), "a", sleep.REASON_MANUAL) is None
    took = time.monotonic() - t0
    try:
        assert took < 1.0
        assert srv.killed == ["a"] and srv.republished == ["a"]  # the row already says asleep
        assert sleep.is_sleeping("a") and not reaped.is_set()
    finally:
        release.set()
    assert reaped.wait(5)


def test_sleep_reaps_inline_under_the_test_switch(sleeping, monkeypatch):
    monkeypatch.setattr(session_teardown, "INLINE", True)
    order = []
    monkeypatch.setattr(sleep, "_reap", lambda tree, wait=0: order.append("reap") or 0)
    srv = _SleepSrv()
    srv._republish_session = lambda t: order.append("republish") or {}
    assert sleep.put_to_sleep(srv, object(), "a", sleep.REASON_MANUAL) is None
    # The row first, then the reaping: never the other way round.
    assert order == ["republish", "reap"]


def test_a_kill_that_did_not_take_still_refuses(sleeping, monkeypatch):
    srv = _SleepSrv()
    srv._kill_agent_session = lambda title: None
    assert sleep.put_to_sleep(srv, object(), "a", sleep.REASON_MANUAL) == "the agent did not stop"
    assert srv.republished == [] and not sleep.is_sleeping("a")


# --------------------------------------------------------------------------- #
# Rank 5: Merge PR answers before the fetch                                    #
# --------------------------------------------------------------------------- #
@pytest.fixture
def merging(monkeypatch, tmp_path):
    inst = SimpleNamespace(Title="w", Branch="feat", GetWorktreePath=lambda: str(tmp_path))
    seen = SimpleNamespace(calls=[], release=threading.Event(), fetched=threading.Event(), republished=[])
    monkeypatch.setattr(server, "git_available", lambda: True)
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (inst, None))
    monkeypatch.setattr(server._peer_guard, "refusal", lambda i, what: None)
    monkeypatch.setattr(server, "_current_branch", lambda wt: "feat")

    async def no_gate(*a, **k):
        return None

    monkeypatch.setattr(server, "_red_zone_gate", no_gate)
    monkeypatch.setattr(server, "gh_available", lambda: True)
    monkeypatch.setattr(server, "_default_pr_base", lambda wt, i: "main")
    monkeypatch.setattr(server, "_forget_probes", lambda t: None)
    monkeypatch.setattr(server, "_release_tracker_claim", lambda t: None)
    monkeypatch.setattr(server, "_republish_session", lambda t: seen.republished.append(t) or {})

    def run(argv, **kw):
        seen.calls.append(list(argv[:4]))
        if argv[0] == "git" and "fetch" in argv:
            seen.release.wait(5)
            seen.fetched.set()
            return SimpleNamespace(returncode=0, stdout=b"")
        return SimpleNamespace(returncode=0, stdout=b"merged")

    monkeypatch.setattr(server, "_run_capped", run)
    yield seen
    seen.release.set()


def test_merge_answers_when_the_merge_landed_not_when_the_fetch_did(merging, monkeypatch):
    monkeypatch.setattr(session_teardown, "INLINE", False)
    t0 = time.monotonic()
    resp = asyncio.run(server.instance_merge_pr("w", {}))
    took = time.monotonic() - t0
    assert resp.status_code == 200
    assert json.loads(bytes(resp.body)) == {"ok": True, "base": "main"}
    assert took < 2.0 and not merging.fetched.is_set()
    assert merging.calls[0][:3] == ["gh", "pr", "merge"]
    merging.release.set()
    assert merging.fetched.wait(5)
    # The row is read again once origin/<base> is fresh.
    for _ in range(100):
        if merging.republished:
            break
        time.sleep(0.02)
    assert merging.republished == ["w"]


def test_a_refused_merge_fetches_nothing(merging, monkeypatch):
    def run(argv, **kw):
        merging.calls.append(list(argv[:4]))
        return SimpleNamespace(returncode=1, stdout=b"review required")

    monkeypatch.setattr(server, "_run_capped", run)
    resp = asyncio.run(server.instance_merge_pr("w", {}))
    assert resp.status_code == 400 and "review required" in json.loads(bytes(resp.body))["error"]
    assert all("fetch" not in c for c in merging.calls)


# --------------------------------------------------------------------------- #
# Rank 6: Rename's tmux calls run outside the registry lock                    #
# --------------------------------------------------------------------------- #
class _Inst:
    def __init__(self, title):
        self.Title = title
        self.Parent = ""
        self.Branch = ""
        self.PeerShare = ""
        self._tmux_session = types.SimpleNamespace(sanitized_name="mindflock_" + title)
        self._git_worktree = types.SimpleNamespace(sessionName=title)


@pytest.fixture
def renaming(monkeypatch, tmp_path):
    from backend.web.core import aliases, events, peer_guard

    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".mindflock").mkdir()
    monkeypatch.setattr(aliases, "_ALIASES", None)
    monkeypatch.setattr(rename, "_MAP", None)
    monkeypatch.setattr(rename, "_RENAMING", {})
    monkeypatch.setattr(rename, "_rename_stores", lambda old, new: [])
    monkeypatch.setattr(rename, "_move_named_files", lambda *a, **k: None)
    monkeypatch.setattr(rename, "_move_exit_marker", lambda *a, **k: None)
    monkeypatch.setattr(rename, "_move_mcp_run_file", lambda *a, **k: None)
    monkeypatch.setattr(rename, "_republish", lambda *a, **k: None)
    monkeypatch.setattr(rename, "_pane_pid", lambda name: "1")
    eng = SimpleNamespace(instances={}, lock=threading.RLock(), save=lambda exclude_titles=(): None)
    for t in ("a", "b"):
        eng.instances[t] = _Inst(t)
    srv = SimpleNamespace(
        ENGINE=eng,
        _aliases=aliases,
        _events=events,
        _peer_guard=peer_guard,
        _session_branches=lambda: {},
        _live_session_name=lambda name: None,
    )
    return srv


def _lock_free(lock) -> bool:
    """Whether another thread can take ``lock`` right now."""
    got = []
    t = threading.Thread(target=lambda: got.append(lock.acquire(timeout=0.5)) or (got[0] and lock.release()))
    t.start()
    t.join(2)
    return bool(got and got[0])


def test_tmux_is_called_with_the_registry_lock_free(renaming, monkeypatch):
    free = []

    def tmux_rename(old_n, new_n):
        free.append(_lock_free(renaming.ENGINE.lock))
        return True

    monkeypatch.setattr(rename, "_tmux_rename", tmux_rename)
    monkeypatch.setattr(rename, "_pane_pid", lambda name: free.append(_lock_free(renaming.ENGINE.lock)) or "1")
    res = rename.rename_session(renaming, "a", "c")
    assert res.status == 200 and res.body["title"] == "c"
    assert free == [True, True]
    assert "c" in renaming.ENGINE.instances and "a" not in renaming.ENGINE.instances
    assert rename._RENAMING == {}


def test_the_new_name_is_reserved_while_tmux_runs(renaming, monkeypatch):
    during = {}

    def tmux_rename(old_n, new_n):
        # A second rename of the same session, and another session wanting
        # the same new name: both refused while this one is on its way.
        during["again"] = rename.rename_session(renaming, "a", "d")
        during["other"] = rename.rename_session(renaming, "b", "c")
        return True

    monkeypatch.setattr(rename, "_tmux_rename", tmux_rename)
    assert rename.rename_session(renaming, "a", "c").status == 200
    assert during["again"].status == 409 and during["again"].body["renaming"] is True
    assert during["other"].status == 409 and during["other"].body["session"] == "a"
    assert sorted(renaming.ENGINE.instances) == ["b", "c"]


def test_a_refused_tmux_rename_frees_the_reservation(renaming, monkeypatch):
    monkeypatch.setattr(rename, "_tmux_rename", lambda o, n: False)
    assert rename.rename_session(renaming, "a", "c").status == 409
    assert rename._RENAMING == {} and "a" in renaming.ENGINE.instances
    monkeypatch.setattr(rename, "_tmux_rename", lambda o, n: True)
    assert rename.rename_session(renaming, "b", "c").status == 200


def test_a_session_closed_while_tmux_renamed_it_gets_its_names_back(renaming, monkeypatch):
    calls = []

    def tmux_rename(old_n, new_n):
        calls.append((old_n, new_n))
        if len(calls) == 1:
            renaming.ENGINE.instances.pop("a")  # closed in the gap
        return True

    monkeypatch.setattr(rename, "_tmux_rename", tmux_rename)
    monkeypatch.setattr(session_teardown, "pending", lambda title: True)
    res = rename.rename_session(renaming, "a", "c")
    assert res.status == 404
    # Renamed back, so the teardown (which works from the old names) finds it.
    assert calls == [("mindflock_a", "mindflock_c"), ("mindflock_c", "mindflock_a")]
    assert "c" not in renaming.ENGINE.instances and rename._RENAMING == {}


def test_a_raising_tmux_call_frees_the_reservation(renaming, monkeypatch):
    def boom(old_n, new_n):
        raise RuntimeError("tmux went away")

    monkeypatch.setattr(rename, "_tmux_rename", boom)
    with pytest.raises(RuntimeError):
        rename.rename_session(renaming, "a", "c")
    assert rename._RENAMING == {}
