"""The consumers of Claude's own StopFailure signal (claude_signals):

* agent_state: an idle marker whose turn Claude says ended on ``rate_limit``
  reads ``limit`` with no capture, the failure scoped to the tmux incarnation;
  the row's ``turn_failure`` names a signed-out / billing stop;
* queue_driver: the drain names the session, so the provider answers first;
* uninstall: the chaining statusLine goes with the hooks, and the signal
  files with the run files.
"""

from __future__ import annotations

import json
import time
import types

import pytest

from backend.providers import activity_markers as am
from backend.providers import claude_signals as cs
from backend.providers.claude import ClaudeProvider
from backend.web import server
from backend.web.core import agent_state

from tests.unit.test_limit_after_stop_hook import (  # noqa: F401 — fixture
    _BANNER,
    _CLEAN,
    _StopHookProvider,
    harness,
)


def _fail(markers, name, error, ts=None):
    ts = time.time() if ts is None else ts
    markers.mkdir(parents=True, exist_ok=True)
    (markers / (name + cs.FAILURE_SUFFIX)).write_text(
        json.dumps({"ts": ts, "error": error, "message": "API Error: x"})
    )
    (markers / (name + ".json")).write_text(
        json.dumps({"state": "idle", "ts": int(ts)})
    )


@pytest.fixture
def markers(tmp_path, monkeypatch):
    d = tmp_path / "markers"
    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(d))
    monkeypatch.delenv(cs.ENV_SIGNALS, raising=False)
    return d


# --------------------------------------------------------------------------- #
# agent_state
# --------------------------------------------------------------------------- #
class _Reporting(_StopHookProvider):
    def __init__(self, kind):
        self.kind = kind
        self.calls = []

    def turn_failure(self, name, since=None):
        self.calls.append((name, since))
        return {"kind": self.kind, "error": "x"} if self.kind else None


def test_idle_or_limit_believes_the_cli_before_the_pane(monkeypatch):
    agent_state._LIMIT_PROBE.pop("t", None)
    captured = []
    monkeypatch.setattr(
        agent_state, "_limit_on_pane", lambda *a, **k: captured.append(1) or False
    )
    p = _Reporting("limit")
    assert agent_state._idle_or_limit(None, "t", "n", p, since=5.0) == "limit"
    assert p.calls == [("n", 5.0)] and captured == []
    # Any other failure, or none: the pane check, as before.
    for kind in ("auth", "error", None):
        agent_state._LIMIT_PROBE.pop("t", None)
        assert agent_state._idle_or_limit(None, "t", "n", _Reporting(kind)) == "idle"
    # A provider with no such report (or one that raises) is the old path.
    agent_state._LIMIT_PROBE.pop("t", None)
    assert agent_state._idle_or_limit(None, "t", "n", _StopHookProvider()) == "idle"


def test_idle_or_limit_with_the_real_claude_provider(markers, monkeypatch):
    agent_state._LIMIT_PROBE.pop("t", None)
    monkeypatch.setattr(agent_state, "_limit_on_pane", lambda *a, **k: False)
    _fail(markers, "mindflock_t", "rate_limit")
    p = ClaudeProvider()
    assert agent_state._idle_or_limit(None, "t", "mindflock_t", p) == "limit"
    # From a previous tmux incarnation: not this run's failure.
    assert (
        agent_state._idle_or_limit(None, "t", "mindflock_t", p, since=time.time() + 60)
        == "idle"
    )


def test_agent_activity_reads_a_reported_limit_on_a_clean_pane(harness, monkeypatch):
    inst, pane, _ = harness
    assert pane["text"] == _CLEAN
    p = _Reporting("limit")
    monkeypatch.setattr(server.providers, "resolve", lambda prog: p)
    assert server._agent_activity(inst, "t") == "limit"
    # The incarnation's start (the harness pane was created at 1.0) is passed.
    assert p.calls and p.calls[-1] == ("t", 1.0)


def test_agent_activity_banner_still_reads_limit_without_a_report(harness):
    inst, pane, _ = harness
    pane["text"] = _BANNER
    assert server._agent_activity(inst, "t") == "limit"


def test_turn_failure_row(markers, monkeypatch):
    monkeypatch.setattr(agent_state.providers, "resolve", lambda prog: ClaudeProvider())
    inst = types.SimpleNamespace(Title="w", Program="claude", Started=lambda: True)
    assert agent_state.turn_failure_row(inst, "idle") is None
    _fail(markers, "mindflock_w", "authentication_failed")
    row = agent_state.turn_failure_row(inst, "idle")
    assert row["kind"] == "auth" and row["error"] == "authentication_failed"
    assert row["message"] == "API Error: x"
    # Only behind an idle (or limit) reading, and only for a started session.
    assert agent_state.turn_failure_row(inst, "working") is None
    stopped = types.SimpleNamespace(Title="w", Program="claude", Started=lambda: False)
    assert agent_state.turn_failure_row(stopped, "idle") is None


# --------------------------------------------------------------------------- #
# queue_driver
# --------------------------------------------------------------------------- #
@pytest.fixture
def drain(monkeypatch):
    monkeypatch.setattr(server.time, "time", lambda: 1000.0)
    monkeypatch.setattr(
        server.subprocess,
        "run",
        lambda *a, **k: types.SimpleNamespace(returncode=0, stdout=b"all clear"),
    )
    server._LIMIT_STATE.pop("t", None)
    yield types.SimpleNamespace(Program="claude")
    server._LIMIT_STATE.pop("t", None)


def test_drain_names_the_session(drain, monkeypatch):
    seen = []

    class _Prov:
        def usage_limit_state(self, text, now=None, session_name=""):
            seen.append(session_name)
            return {"limited": True, "reset_at": now + 600}

        def usage_live(self):
            return None

    monkeypatch.setattr(server.providers, "resolve", lambda prog: _Prov())
    assert server._refresh_limit_state(drain, "t", "sess") == pytest.approx(1600.0)
    assert seen == ["sess"]


def test_base_provider_takes_the_session_and_reads_the_pane():
    """The base method accepts ``session_name`` and still reads the pane alone;
    the base ``turn_failure`` reports nothing."""
    from backend.providers.base import BaseProvider

    p = ClaudeProvider()
    st = BaseProvider.usage_limit_state(
        p, "Weekly limit reached", 1000.0, session_name="x"
    )
    assert st["limited"] is True
    assert (
        BaseProvider.usage_limit_state(p, "all clear", 1000.0, session_name="x")[
            "limited"
        ]
        is False
    )
    assert BaseProvider.turn_failure(p, "x") is None


def test_drain_holds_on_claudes_own_limit_with_no_banner(drain, markers, monkeypatch):
    now = 1000.0
    monkeypatch.setattr(server.providers, "resolve", lambda prog: ClaudeProvider())
    monkeypatch.setattr(ClaudeProvider, "usage_live", lambda self: None)
    markers.mkdir(parents=True, exist_ok=True)
    (markers / ("sess" + cs.FAILURE_SUFFIX)).write_text(
        json.dumps({"ts": now, "error": "rate_limit", "message": "limit resets in 2h"})
    )
    (markers / "sess.json").write_text(json.dumps({"state": "idle", "ts": int(now)}))
    monkeypatch.setattr(cs.time, "time", lambda: now)
    assert server._refresh_limit_state(drain, "t", "sess") == pytest.approx(now + 7200)


# --------------------------------------------------------------------------- #
# uninstall
# --------------------------------------------------------------------------- #
def test_uninstall_strips_the_statusline_and_deletes_a_file_left_empty(
    markers, tmp_path, monkeypatch
):
    import subprocess

    from backend import uninstall
    from backend.providers import claude as claude_mod

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    wd = tmp_path / "wt"
    wd.mkdir()
    subprocess.run(["git", "init", "-q", str(wd)], check=True)
    claude_mod.install_activity_hooks(str(wd), "mindflock_wt")
    path = wd / ".claude" / "settings.local.json"
    assert cs.statusline_installed(path)

    dry = uninstall.Report()
    uninstall.clean_workdir(str(wd), dry, dry_run=True)
    assert any("would strip" in a for a in dry.actions)

    report = uninstall.Report()
    uninstall.clean_workdir(str(wd), report)
    assert not path.exists()
    assert not report.errors


def test_uninstall_keeps_the_users_own_statusline(markers, tmp_path):
    from backend import uninstall

    wd = tmp_path / "wt"
    path = wd / ".claude" / "settings.local.json"
    path.parent.mkdir(parents=True)
    own = {"type": "command", "command": "my-line"}
    path.write_text(json.dumps({"statusLine": own, "hooks": {}}))
    cs.merge_signals(path, str(wd))
    uninstall.clean_workdir(str(wd), uninstall.Report())
    data = json.loads(path.read_text())
    assert data["statusLine"] == own
    assert not any(
        am.is_mindflock_hook_entry(e) for v in data.get("hooks", {}).values() for e in v
    )


def test_uninstall_deletes_the_signal_files_only(markers):
    from backend import uninstall

    markers.mkdir(parents=True, exist_ok=True)
    keep = [markers / "mindflock_a.json", markers / "mindflock_a.reply.json"]
    gone = [
        markers / ("mindflock_a" + cs.FAILURE_SUFFIX),
        markers / ("mindflock_b" + cs.LIMITS_SUFFIX),
        markers / ("mindflock_b" + cs.LIMITS_SUFFIX + ".123.tmp"),
    ]
    for p in keep + gone:
        p.write_text("{}")
    plan = uninstall.build_plan()
    assert sorted(plan.signal_files) == sorted(str(p) for p in gone)

    dry = uninstall.execute(plan, dry_run=True, keep_worktrees=True)
    assert sum("would delete Claude signal file" in a for a in dry.actions) == 3
    assert all(p.exists() for p in gone)

    report = uninstall.execute(plan, keep_worktrees=True)
    assert not any(p.exists() for p in gone)
    assert all(p.exists() for p in keep)
    assert not report.errors
