"""Server-side keep-awake (core.keep_awake): the off/auto/on state machine,
the inhibitor commands, WSL's honest no-op. No inhibitor is ever spawned:
``spawn`` is a fake process."""

from __future__ import annotations

import pytest

from backend.web.core import keep_awake as ka


class FakeProc:
    def __init__(self, argv):
        self.argv = argv
        self.alive = True
        self.stdin = self

    def poll(self):
        return None if self.alive else 0

    def close(self):  # stdin.close(): cat sees EOF
        self.alive = False

    def terminate(self):
        self.alive = False

    def wait(self, timeout=None):
        if self.alive:
            raise ka.subprocess.TimeoutExpired("x", timeout)
        return 0


@pytest.fixture
def keeper(monkeypatch):
    monkeypatch.setattr(ka.shutil, "which", lambda name: "/usr/bin/" + name)
    spawned = []

    def spawn(argv):
        p = FakeProc(argv)
        spawned.append(p)
        return p

    k = ka.KeepAwake(kind="linux", spawn=spawn, settle_s=60)
    k.spawned = spawned
    return k


def test_mode_env_wins_and_defaults_off(monkeypatch):
    monkeypatch.setenv(ka.ENV, "auto")
    assert ka.mode() == "auto"
    monkeypatch.setenv(ka.ENV, "nonsense")
    assert ka.mode() == "off"
    monkeypatch.delenv(ka.ENV)
    assert ka.mode() == "off"


def test_off_never_holds(keeper):
    assert keeper.update("off", True, now=1) is False
    assert keeper.spawned == []


def test_auto_holds_while_working_and_releases_after_settle(keeper):
    assert keeper.update("auto", False, now=0) is False
    assert keeper.update("auto", True, now=10) is True
    assert len(keeper.spawned) == 1
    argv = keeper.spawned[0].argv
    assert argv[0].endswith("systemd-inhibit")
    assert "--what=sleep:idle" in argv and "--mode=block" in argv
    assert argv[-1].endswith("cat")  # held by a pipe: EOF when the server dies
    # Still within the settle window: kept, no second inhibitor.
    assert keeper.update("auto", False, now=50) is True
    assert len(keeper.spawned) == 1
    # Past it: released, and the pipe was closed.
    assert keeper.update("auto", False, now=71) is False
    assert keeper.spawned[0].alive is False
    # Working again: a fresh lock.
    assert keeper.update("auto", True, now=80) is True
    assert len(keeper.spawned) == 2


def test_on_holds_with_no_work_and_off_releases(keeper):
    assert keeper.update("on", False, now=1) is True
    assert keeper.update("off", False, now=2) is False


def test_macos_uses_caffeinate_bound_to_the_server_pid(monkeypatch):
    monkeypatch.setattr(ka.shutil, "which", lambda name: "/usr/bin/" + name)
    argv = ka.inhibitor_argv("macos", 4321)
    assert argv == ["/usr/bin/caffeinate", "-i", "-s", "-w", "4321"]


def test_wsl_and_windows_hold_nothing_and_say_why(monkeypatch):
    spawned = []
    k = ka.KeepAwake(kind="wsl", spawn=spawned.append)
    assert k.update("on", True, now=1) is False
    assert spawned == []
    st = k.status("on")
    assert st["supported"] is False
    assert "Windows host decides" in st["note"]
    assert "desktop app" in st["note"]
    assert ka.inhibitor_argv("windows", 1) is None


def test_missing_systemd_inhibit_is_reported(monkeypatch):
    monkeypatch.setattr(ka.shutil, "which", lambda name: None)
    k = ka.KeepAwake(kind="linux", spawn=lambda a: pytest.fail("spawned"))
    assert k.update("on", False, now=1) is False
    assert "systemd-inhibit isn't installed" in k.error


def test_any_working_counts_local_sessions_only():
    assert ka.any_working([{"title": "a", "activity": "idle"}]) is False
    assert ka.any_working([{"title": "a", "activity": "working"}]) is True
    assert ka.any_working([{"title": "mac::a", "activity": "working"}]) is False
    assert (
        ka.any_working([{"title": "a", "activity": "working", "sleeping": True}])
        is False
    )


def test_real_spawn_uses_a_close_on_exec_pipe(monkeypatch):
    seen = {}

    class P:
        pass

    def fake_popen(argv, **kw):
        seen.update(kw)
        return P()

    monkeypatch.setattr(ka.subprocess, "Popen", fake_popen)
    ka.KeepAwake._spawn(["x"])
    assert seen["stdin"] is ka.subprocess.PIPE


def test_route_reports_status(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    monkeypatch.setenv(ka.ENV, "auto")
    body = TestClient(server.app).get("/api/server/keep-awake").json()
    assert body["mode"] == "auto"
    assert set(body) >= {"mode", "platform", "holding", "supported", "note"}


def test_service_runs_get_the_redacted_banner(monkeypatch):
    from backend.web import server

    monkeypatch.delenv("MINDFLOCK_SERVICE", raising=False)
    assert server._under_login_service() is False
    monkeypatch.setenv("MINDFLOCK_SERVICE", "1")
    assert server._under_login_service() is True


def test_a_refused_inhibitor_backs_off_instead_of_respawning(monkeypatch):
    monkeypatch.setattr(ka.shutil, "which", lambda name: "/usr/bin/" + name)
    spawned = []

    class Refused(FakeProc):
        def __init__(self, argv):
            super().__init__(argv)
            self.alive = False
            import io

            self.stderr = io.BytesIO(b"Failed to inhibit: Access denied")

    def spawn(argv):
        p = Refused(argv)
        spawned.append(p)
        return p

    k = ka.KeepAwake(kind="linux", spawn=spawn)
    assert k.update("on", False, now=100) is False
    assert "Access denied" in k.error
    assert k.update("on", False, now=105) is False
    assert len(spawned) == 1  # no retry within RETRY_AFTER_S
    k.update("on", False, now=100 + ka.RETRY_AFTER_S + 1)
    assert len(spawned) == 2


def test_settings_keys_round_trip_through_the_api(monkeypatch):
    """general.keep_awake / general.save_scrollback are real settings: saved
    by POST /api/settings, read back by GET, and honoured by the modules."""
    from fastapi.testclient import TestClient

    from backend.config.settings import GeneralSettings, load_settings
    from backend.web import server
    from backend.web.core import scrollback_store

    monkeypatch.delenv(ka.ENV, raising=False)
    monkeypatch.delenv(scrollback_store.ENV, raising=False)
    c = TestClient(server.app)
    r = c.post(
        "/api/settings",
        json={"general": {"keep_awake": "AUTO", "save_scrollback": False}},
    )
    assert r.status_code == 200, r.text
    got = c.get("/api/settings").json()["settings"]["general"]
    assert got["keep_awake"] == "auto" and got["save_scrollback"] is False
    assert load_settings().general.keep_awake == "auto"
    assert ka.mode() == "auto"
    assert scrollback_store.enabled() is False
    # Unknown words read as off; unset is omitted (emit on deviation).
    assert GeneralSettings.from_dict({"keep_awake": "maybe"}).keep_awake == ""
    assert "keep_awake" not in GeneralSettings().to_dict()
    assert "save_scrollback" not in GeneralSettings().to_dict()
