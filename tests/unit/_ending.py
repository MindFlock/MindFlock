"""Shared stand-ins for the tests of ending a session (the commit in
``core.session_end`` and the teardown in ``core.session_teardown``): a fake
engine and instance, and every slow seam of the server module replaced by a
recorder. Nothing here touches tmux, git or the real stores."""

from __future__ import annotations

import datetime
import os
import threading
from types import SimpleNamespace

from backend.web import server
from backend.web.core import recently_closed as rc
from backend.web.core import session_teardown as td


class Inst:
    def __init__(self, title, path="", in_place=False, parent=""):
        self.Title = title
        self.Branch = "b-" + title
        self.Path = str(path)
        self.InPlace = in_place
        self.Provisioned = False
        self.Parent = parent
        self.PeerShare = ""
        self.CreatedAt = datetime.datetime(2026, 12, 1, 12, 0, 0)
        self.kills = 0
        #: What ``Kill`` does to the folder: "remove" or "leave".
        self.kill_mode = "remove"

    def GetWorktreePath(self):
        return self.Path

    def Kill(self):
        self.kills += 1
        if self.kill_mode == "remove" and self.Path and os.path.isdir(self.Path):
            os.rmdir(self.Path)

    def ToInstanceData(self):
        title = self.Title
        return SimpleNamespace(to_dict=lambda: {"title": title, "status": 0})


class Engine:
    def __init__(self):
        self.instances = {}
        self.lock = threading.RLock()
        self.saves = []

    def save(self, exclude_titles=()):
        self.saves.append(set(exclude_titles))


def world(monkeypatch, tmp_path):
    """Patch the server's seams and return ``(engine, calls)``. ``calls`` is
    the ordered list of ``(name, arg)`` the teardown made; ``calls.live`` is
    the set of tmux names that count as still running (a kill removes its
    name unless ``calls.stuck`` holds it)."""
    eng = Engine()

    class _Calls(list):
        live: set = set()
        stuck: set = set()
        events: list = []
        rc_saves: list = []

    calls = _Calls()
    calls.live, calls.stuck, calls.events, calls.rc_saves = set(), set(), [], []

    def _rec(name):
        return lambda *a, **k: calls.append((name, a[0] if a else None))

    def _kill_agent(title):
        calls.append(("kill_agent", title))
        name = td.tmux.to_mindflock_tmux_name(title)
        if name not in calls.stuck:
            calls.live.discard(name)

    def _kill_shell(title):
        calls.append(("kill_shell", title))
        name = server._shell_tmux_name(title)
        if name not in calls.stuck:
            calls.live.discard(name)

    def _kill_named(name):
        calls.append(("kill_named", name))
        if name not in calls.stuck:
            calls.live.discard(name)

    path = tmp_path / "recently_closed.json"
    monkeypatch.setattr(server, "_recently_closed_path", lambda: str(path))
    real_save = rc._save_recently_closed
    monkeypatch.setattr(
        server,
        "_save_recently_closed",
        lambda items: (calls.rc_saves.append(len(items)), real_save(items)),
    )
    monkeypatch.setattr(server, "_load_recently_closed", rc._load_recently_closed)
    monkeypatch.setattr(server, "ENGINE", eng)
    monkeypatch.setattr(server, "_kill_agent_session", _kill_agent)
    monkeypatch.setattr(server, "_kill_shell_session", _kill_shell)
    monkeypatch.setattr(server, "_kill_named_session", _kill_named)
    monkeypatch.setattr(server, "_close_cursor_window", _rec("window"))
    monkeypatch.setattr(server, "_remove_trust_entry", _rec("trust"))
    monkeypatch.setattr(server, "_forget_session_state", _rec("forget"))
    monkeypatch.setattr(server, "_on_session_removed", _rec("removed"))
    monkeypatch.setattr(server._ports, "release", _rec("ports"))
    monkeypatch.setattr(server._aliases, "drop", _rec("alias"))
    monkeypatch.setattr(server._code_outline, "forget", _rec("outline"))
    monkeypatch.setattr(server._red_zone_monitor, "forget", _rec("rz_forget"))
    monkeypatch.setattr(server._red_zone_monitor, "after_kill", _rec("rz_after"))
    monkeypatch.setattr(
        server._events.BUS,
        "emit",
        lambda name, **k: calls.events.append((name, k.get("session"), k.get("data"))),
    )
    monkeypatch.setattr(server._events, "sessions_snapshot", lambda: [])
    monkeypatch.setattr(td, "_tmux_live", lambda name: name in calls.live)
    monkeypatch.setattr(td, "_tmux_gone", lambda name: name not in calls.live)
    from backend.web.core import sleep as _sleep

    monkeypatch.setattr(_sleep, "_pane_tree", lambda name: [])
    return eng, calls


def add(eng, calls, title, path="", **kw):
    """Register a fake session whose agent and shell tmux sessions run."""
    inst = Inst(title, path, **kw)
    eng.instances[title] = inst
    calls.live.add(td.tmux.to_mindflock_tmux_name(title))
    calls.live.add(server._shell_tmux_name(title))
    return inst


def names(calls):
    return [c[0] for c in calls]
