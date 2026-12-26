"""Claude Code's own state reports (backend.providers.claude_signals).

The StopFailure hook and the chaining statusLine are run here for real (the
exact command string MindFlock installs, under ``bash -c`` with a JSON payload
on stdin), with HOME, the marker dir and CLAUDE_CONFIG_DIR in tmp and a fake
``tmux`` first on PATH, so nothing touches the real tmux server or ~/.claude.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time

import pytest

from backend.providers import _usage_cache
from backend.providers import activity_markers as am
from backend.providers import claude_signals as cs
from backend.providers import claude_usage_api as api
from backend.providers.claude import ClaudeProvider

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None,
    reason="needs bash + python3 to run the hook commands",
)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A sealed environment for running the hook commands."""
    home = tmp_path / "home"
    home.mkdir()
    markers = tmp_path / "markers"
    cfg = home / ".claude"
    cfg.mkdir()
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    tmux = fakebin / "tmux"
    # The pane's tmux session name comes from $FAKE_TMUX_SESSION.
    tmux.write_text('#!/bin/sh\nprintf "%s\\n" "$FAKE_TMUX_SESSION"\n')
    tmux.chmod(tmux.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(markers))
    monkeypatch.delenv(cs.ENV_SIGNALS, raising=False)
    monkeypatch.delenv(cs.ENV_STATUSLINE, raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    base = {
        "PATH": "%s:%s" % (fakebin, os.environ.get("PATH", "")),
        "HOME": str(home),
        "MINDFLOCK_ACTIVITY_MARKER_DIR": str(markers),
        "CLAUDE_CONFIG_DIR": str(cfg),
    }
    return {"base": base, "markers": markers, "cfg": cfg, "home": home, "tmp": tmp_path}


def _run(cmd, payload, env, **extra):
    e = dict(env["base"])
    e.update(extra)
    raw = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
    if isinstance(raw, str):
        raw = raw.encode()
    cp = subprocess.run(
        ["bash", "-c", cmd],
        input=raw,
        env=e,
        cwd=str(env["tmp"]),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
    )
    return cp


def _json(path):
    return json.loads(path.read_text())


# --------------------------------------------------------------------------- #
# The StopFailure hook
# --------------------------------------------------------------------------- #
_FAIL = {
    "session_id": "abc123",
    "hook_event_name": "StopFailure",
    "error": "rate_limit",
    "error_details": "429 Too Many Requests",
    "last_assistant_message": "API Error: Rate limit reached",
}


def test_stop_failure_hook_records_error_and_marks_idle(env):
    cp = _run(
        cs.stop_failure_command(),
        _FAIL,
        env,
        MINDFLOCK_SESSION_NAME="mindflock_w1",
        MINDFLOCK_PROFILE_ID="work",
    )
    assert cp.returncode == 0, cp.stderr
    doc = _json(env["markers"] / "mindflock_w1.stopfail.json")
    assert doc["error"] == "rate_limit"
    assert doc["details"] == "429 Too Many Requests"
    assert doc["message"] == "API Error: Rate limit reached"
    assert doc["session_id"] == "abc123"
    assert doc["profile"] == "work"
    marker = _json(env["markers"] / "mindflock_w1.json")
    assert marker["state"] == "idle"
    assert int(marker["ts"]) == int(doc["ts"])
    assert cs.SIGNAL_TAG in cs.stop_failure_command()


def test_stop_failure_hook_names_the_session_from_its_own_pane(env):
    cp = _run(
        cs.stop_failure_command(),
        _FAIL,
        env,
        TMUX_PANE="%1",
        FAKE_TMUX_SESSION="mindflock_pane",
    )
    assert cp.returncode == 0, cp.stderr
    assert (env["markers"] / "mindflock_pane.stopfail.json").exists()


@pytest.mark.parametrize(
    "extra",
    [
        {},  # not in tmux, no session env: a hand-run claude
        {"TMUX_PANE": "%1", "FAKE_TMUX_SESSION": "my-own-tmux"},  # user's tmux
    ],
)
def test_stop_failure_hook_is_inert_outside_mindflock(env, extra):
    cp = _run(cs.stop_failure_command(), _FAIL, env, **extra)
    assert cp.returncode == 0
    assert cp.stdout == b""
    assert not env["markers"].exists() or not any(env["markers"].iterdir())


def test_stop_failure_hook_survives_garbage_stdin(env):
    cp = _run(
        cs.stop_failure_command(),
        b"not json",
        env,
        MINDFLOCK_SESSION_NAME="mindflock_g",
    )
    assert cp.returncode == 0
    assert _json(env["markers"] / "mindflock_g.stopfail.json")["error"] == "unknown"


# --------------------------------------------------------------------------- #
# turn_failure / limit_state
# --------------------------------------------------------------------------- #
def _write_failure(markers, name, error, ts, message="", marker_ts=None, state="idle"):
    markers.mkdir(parents=True, exist_ok=True)
    (markers / (name + cs.FAILURE_SUFFIX)).write_text(
        json.dumps(
            {"ts": ts, "error": error, "details": "", "message": message, "profile": ""}
        )
    )
    (markers / (name + ".json")).write_text(
        json.dumps({"state": state, "ts": int(ts if marker_ts is None else marker_ts)})
    )


@pytest.mark.parametrize(
    "error,kind",
    [
        ("rate_limit", "limit"),
        ("authentication_failed", "auth"),
        ("oauth_org_not_allowed", "auth"),
        ("cloud_credential_error", "auth"),
        ("billing_error", "billing"),
        ("account_on_hold", "billing"),
        ("server_error", "error"),
        ("max_output_tokens", "error"),
        ("something_new", "error"),
    ],
)
def test_turn_failure_kinds(env, error, kind):
    _write_failure(env["markers"], "mindflock_k", error, time.time())
    f = cs.turn_failure("mindflock_k")
    assert f["kind"] == kind and f["error"] == error


@pytest.mark.parametrize(
    "error,message,cause",
    [
        (
            "invalid_request",
            "This conversation came from another organization",
            "refused",
        ),
        (
            "unknown",
            'API Error: 403 {"type":"permission_error","message":"This '
            'organization cannot access this conversation"}',
            "refused",
        ),
        (
            "unknown",
            "Conversation belongs to another organization. Start a new one and "
            "try again.",
            "refused",
        ),
        # Review of #584 item 9: a bare 403 names no cause (it gets the one
        # retry), and a passing fault that quotes a 403 is a passing fault.
        ("unknown", 'API Error: 403 {"type":"permission_error"}', ""),
        ("permission_error", "", ""),
        ("unknown", "API Error: 503 upstream: 403", "transient"),
        ("invalid_request", "API Error: 400 messages.403: image too large", ""),
        ("unknown", "Something broke, please try again", "transient"),
        ("server_error", "", "transient"),
        ("unknown", "API Error: 529 Overloaded", "transient"),
        ("unknown", "Request timed out", "transient"),
        ("unknown", "", ""),
        ("max_output_tokens", "", ""),
        ("rate_limit", "403", ""),  # a limit is a limit, whatever it says
        ("authentication_failed", "organization", ""),
    ],
)
def test_turn_failure_says_a_refused_conversation_from_a_passing_fault(
    env, error, message, cause
):
    _write_failure(env["markers"], "mindflock_c", error, time.time(), message)
    assert cs.turn_failure("mindflock_c")["cause"] == cause


def test_turn_failure_is_superseded_by_any_later_event(env):
    now = time.time()
    _write_failure(env["markers"], "mindflock_s", "rate_limit", now - 30)
    assert cs.turn_failure("mindflock_s")
    # The next prompt (or any hook event) writes a newer marker.
    (env["markers"] / "mindflock_s.json").write_text(
        json.dumps({"state": "working", "ts": int(now)})
    )
    assert cs.turn_failure("mindflock_s") is None
    (env["markers"] / "mindflock_s.json").write_text(
        json.dumps({"state": "idle", "ts": int(now)})
    )
    assert cs.turn_failure("mindflock_s") is None


def test_turn_failure_belongs_to_its_tmux_incarnation_and_ages_out(env):
    now = time.time()
    _write_failure(env["markers"], "mindflock_i", "rate_limit", now - 100)
    assert cs.turn_failure("mindflock_i", since=now - 200)
    assert cs.turn_failure("mindflock_i", since=now - 50) is None
    _write_failure(env["markers"], "mindflock_o", "rate_limit", now - 7 * 3600)
    assert cs.turn_failure("mindflock_o") is None


def test_turn_failure_off_switch(env, monkeypatch):
    _write_failure(env["markers"], "mindflock_x", "rate_limit", time.time())
    monkeypatch.setenv(cs.ENV_SIGNALS, "0")
    assert cs.turn_failure("mindflock_x") is None


def test_limit_state_reset_from_the_error_text(env):
    now = time.time()
    _write_failure(
        env["markers"],
        "mindflock_r",
        "rate_limit",
        now,
        message="Claude usage limit reached. Your limit resets in 2h 30m.",
    )
    st = cs.limit_state("mindflock_r", now)
    assert st["limited"] is True and st["credits"] is False
    assert st["source"] == "stopfailure"
    assert st["reset_at"] == pytest.approx(now + 9000, abs=2)


def test_limit_state_reset_from_the_spent_statusline_window(env):
    now = time.time()
    _write_failure(
        env["markers"], "mindflock_w", "rate_limit", now, message="API Error"
    )
    (env["markers"] / ("mindflock_w" + cs.LIMITS_SUFFIX)).write_text(
        json.dumps(
            {
                "ts": now,
                "rate_limits": {
                    "five_hour": {"used_percentage": 100, "resets_at": now + 600},
                    "seven_day": {"used_percentage": 40, "resets_at": now + 86400},
                },
            }
        )
    )
    assert cs.limit_state("mindflock_w", now)["reset_at"] == pytest.approx(now + 600)


def test_limit_state_none_for_other_failures(env):
    _write_failure(env["markers"], "mindflock_a", "authentication_failed", time.time())
    assert cs.limit_state("mindflock_a") is None


def test_provider_prefers_stopfailure_then_falls_back_to_the_banner(env):
    p = ClaudeProvider()
    now = time.time()
    _write_failure(env["markers"], "mindflock_p", "rate_limit", now)
    # The pane shows nothing; Claude's own word says limited.
    st = p.usage_limit_state("", now, session_name="mindflock_p")
    assert st["limited"] and st["source"] == "stopfailure"
    # No session named: the banner match, exactly as before.
    assert p.usage_limit_state("", now)["limited"] is False
    banner = "5-hour limit reached ∙ resets 3am"
    assert p.usage_limit_state(banner, now, session_name="mindflock_none")["limited"]
    assert p.turn_failure("mindflock_p")["kind"] == "limit"


# --------------------------------------------------------------------------- #
# The statusLine feed
# --------------------------------------------------------------------------- #
def _status_payload(pct=12.5, end=None, project_dir=None):
    end = end or int(time.time()) + 3600
    p = {
        "session_id": "s-1",
        "model": {"id": "claude-opus", "display_name": "Opus"},
        "rate_limits": {
            "five_hour": {"used_percentage": pct, "resets_at": end},
            "seven_day": {"used_percentage": 30, "resets_at": end + 86400},
        },
    }
    if project_dir:
        p["workspace"] = {"current_dir": project_dir, "project_dir": project_dir}
    return p


def _user_statusline(env, command, **more):
    doc = {"statusLine": dict({"type": "command", "command": command}, **more)}
    (env["cfg"] / "settings.json").write_text(json.dumps(doc))


def test_statusline_drops_rate_limits_and_chains_the_users_command(env):
    _user_statusline(env, "printf 'USER:'; cat")
    cp = _run(
        cs.statusline_command(),
        _status_payload(),
        env,
        MINDFLOCK_SESSION_NAME="mindflock_sl",
        MINDFLOCK_PROFILE_ID="",
    )
    assert cp.returncode == 0, cp.stderr
    out = cp.stdout.decode()
    # The user's command saw the same stdin JSON and its output passed through.
    assert out.startswith("USER:")
    assert json.loads(out[len("USER:") :])["session_id"] == "s-1"
    drop = _json(env["markers"] / "mindflock_sl.limits.json")
    assert drop["rate_limits"]["five_hour"]["used_percentage"] == 12.5
    assert drop["profile"] == ""
    assert os.path.realpath(drop["config_dir"]) == os.path.realpath(env["cfg"])


def test_statusline_prefers_the_project_statusline_it_hides(env, tmp_path):
    _user_statusline(env, "printf USER")
    proj = tmp_path / "proj"
    (proj / ".claude").mkdir(parents=True)
    (proj / ".claude" / "settings.json").write_text(
        json.dumps({"statusLine": {"type": "command", "command": "printf PROJECT"}})
    )
    cp = _run(cs.statusline_command(), _status_payload(project_dir=str(proj)), env)
    assert cp.stdout == b"PROJECT"


def test_statusline_never_chains_itself(env):
    _user_statusline(env, cs.statusline_command())
    cp = _run(cs.statusline_command(), _status_payload(), env)
    assert cp.returncode == 0
    assert cp.stdout == b""


def test_statusline_outside_mindflock_still_shows_the_users_line(env):
    _user_statusline(env, "printf USER")
    cp = _run(
        cs.statusline_command(),
        _status_payload(),
        env,
        TMUX_PANE="%1",
        FAKE_TMUX_SESSION="my-own-tmux",
    )
    assert cp.stdout == b"USER"
    assert not env["markers"].exists() or not any(env["markers"].iterdir())


def test_statusline_with_no_user_command_prints_nothing(env):
    cp = _run(
        cs.statusline_command(),
        _status_payload(),
        env,
        MINDFLOCK_SESSION_NAME="mindflock_n",
    )
    assert cp.returncode == 0 and cp.stdout == b""
    assert (env["markers"] / "mindflock_n.limits.json").exists()


def test_statusline_drop_is_throttled_except_at_a_full_window(env):
    name = "mindflock_t"
    _run(cs.statusline_command(), _status_payload(10), env, MINDFLOCK_SESSION_NAME=name)
    path = env["markers"] / (name + cs.LIMITS_SUFFIX)
    assert _json(path)["rate_limits"]["five_hour"]["used_percentage"] == 10
    # Within 15 s a changed reading is not rewritten ...
    _run(cs.statusline_command(), _status_payload(11), env, MINDFLOCK_SESSION_NAME=name)
    assert _json(path)["rate_limits"]["five_hour"]["used_percentage"] == 10
    # ... unless a window just hit 100 %.
    _run(
        cs.statusline_command(), _status_payload(100), env, MINDFLOCK_SESSION_NAME=name
    )
    assert _json(path)["rate_limits"]["five_hour"]["used_percentage"] == 100
    # An older drop is rewritten.
    doc = _json(path)
    doc["ts"] = time.time() - 60
    path.write_text(json.dumps(doc))
    _run(cs.statusline_command(), _status_payload(42), env, MINDFLOCK_SESSION_NAME=name)
    assert _json(path)["rate_limits"]["five_hour"]["used_percentage"] == 42


def test_statusline_without_rate_limits_writes_nothing(env):
    p = _status_payload()
    del p["rate_limits"]
    cp = _run(cs.statusline_command(), p, env, MINDFLOCK_SESSION_NAME="mindflock_z")
    assert cp.returncode == 0
    assert not (env["markers"] / "mindflock_z.limits.json").exists()


# --------------------------------------------------------------------------- #
# normalize / account_usage
# --------------------------------------------------------------------------- #
def test_normalize_rate_limits_shape_and_reset_windows():
    now = 1_000_000.0
    r = cs.normalize_rate_limits(
        {
            "five_hour": {"used_percentage": 55, "resets_at": now + 100},
            "seven_day": {"used_percentage": 20, "resets_at": now + 9000},
        },
        now,
    )
    assert r == {
        "session": {"percent_used": 55.0, "end": now + 100},
        "weekly": {"percent_used": 20.0, "end": now + 9000},
        "window_kind": "session",
        "percent_used": 55.0,
        "end": now + 100,
    }
    # A window whose reset has passed is a fresh window, not a spent one.
    r = cs.normalize_rate_limits(
        {"five_hour": {"used_percentage": 100, "resets_at": now - 1}}, now
    )
    assert r["session"] == {} and "percent_used" not in r
    # Weekly-only.
    r = cs.normalize_rate_limits({"seven_day": {"used_percentage": 5}}, now)
    assert r["window_kind"] == "weekly" and r["session"] is None
    assert cs.normalize_rate_limits({}, now) is None
    assert cs.normalize_rate_limits("junk", now) is None


def _drop(markers, name, ts, pct, profile="", config_dir=""):
    markers.mkdir(parents=True, exist_ok=True)
    (markers / (name + cs.LIMITS_SUFFIX)).write_text(
        json.dumps(
            {
                "ts": ts,
                "profile": profile,
                "config_dir": config_dir,
                "rate_limits": {
                    "five_hour": {"used_percentage": pct, "resets_at": ts + 3600}
                },
            }
        )
    )


def test_account_usage_is_per_account_and_newest_wins(env):
    now = time.time()
    cfg = str(env["cfg"])
    _drop(env["markers"], "mindflock_a", now - 30, 20, config_dir=cfg)
    _drop(env["markers"], "mindflock_b", now - 5, 25, config_dir=cfg)
    _drop(env["markers"], "mindflock_c", now - 1, 90, profile="work")
    _drop(env["markers"], "mindflock_d", now, 70, config_dir="/elsewhere")
    _drop(env["markers"], "mindflock_e", now - 7 * 3600, 99, config_dir=cfg)
    amb = cs.account_usage("")
    assert amb["percent_used"] == 25 and amb["source"] == "statusline"
    assert amb["fetched_at"] == pytest.approx(now - 5)
    assert cs.account_usage("work")["percent_used"] == 90
    assert cs.account_usage("nobody") is None


def test_provider_account_usage(env):
    _drop(env["markers"], "mindflock_q", time.time(), 33, profile="p1")
    assert ClaudeProvider().account_usage("p1")["percent_used"] == 33


# --------------------------------------------------------------------------- #
# Install into the worktree's local settings
# --------------------------------------------------------------------------- #
def _local(wd):
    return wd / ".claude" / "settings.local.json"


def test_merge_signals_adds_both_and_is_idempotent(env, tmp_path):
    wd = tmp_path / "wt"
    path = _local(wd)
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "permissions": {"allow": ["Bash(ls)"]},
                "hooks": {
                    "StopFailure": [{"hooks": [{"type": "command", "command": "mine"}]}]
                },
            }
        )
    )
    assert cs.merge_signals(path, str(wd)) is True
    data = _json(path)
    assert data["permissions"] == {"allow": ["Bash(ls)"]}
    cmds = [h["command"] for e in data["hooks"]["StopFailure"] for h in e["hooks"]]
    assert cmds[0] == "mine" and cs.SIGNAL_TAG in cmds[1] and len(cmds) == 2
    assert cs.STATUSLINE_TAG in data["statusLine"]["command"]
    assert data["statusLine"]["type"] == "command"
    assert cs.merge_signals(path, str(wd)) is False  # nothing changed: no write
    # Uninstall's hook pass recognises the StopFailure entry as MindFlock's.
    assert am.is_mindflock_hook_entry(data["hooks"]["StopFailure"][1])
    assert not am.is_mindflock_hook_entry(data["hooks"]["StopFailure"][0])


def test_merge_signals_never_touches_a_users_local_statusline(env, tmp_path):
    wd = tmp_path / "wt"
    path = _local(wd)
    path.parent.mkdir(parents=True)
    own = {"type": "command", "command": "my-line"}
    path.write_text(json.dumps({"statusLine": own}))
    cs.merge_signals(path, str(wd))
    assert _json(path)["statusLine"] == own


def test_merge_signals_copies_the_hidden_lines_display_keys(env, tmp_path):
    _user_statusline(env, "x", padding=2, refreshInterval=5)
    wd = tmp_path / "wt"
    cs.merge_signals(_local(wd), str(wd))
    sl = _json(_local(wd))["statusLine"]
    assert sl["padding"] == 2 and sl["refreshInterval"] == 5


def test_merge_signals_switches(env, tmp_path, monkeypatch):
    wd = tmp_path / "wt"
    path = _local(wd)
    cs.merge_signals(path, str(wd))
    monkeypatch.setenv(cs.ENV_STATUSLINE, "0")
    assert cs.merge_signals(path, str(wd)) is True
    data = _json(path)
    assert "statusLine" not in data and data["hooks"]["StopFailure"]
    monkeypatch.setenv(cs.ENV_SIGNALS, "0")
    cs.merge_signals(path, str(wd))
    assert "StopFailure" not in _json(path).get("hooks", {})


def test_merge_signals_leaves_an_unparsable_file_alone(env, tmp_path):
    wd = tmp_path / "wt"
    path = _local(wd)
    path.parent.mkdir(parents=True)
    path.write_text('{"permissions": {,}')
    assert cs.merge_signals(path, str(wd)) is False
    assert path.read_text() == '{"permissions": {,}'


def test_remove_signals_keeps_the_users_entries(env, tmp_path):
    wd = tmp_path / "wt"
    path = _local(wd)
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "hooks": {
                    "StopFailure": [{"hooks": [{"type": "command", "command": "mine"}]}]
                }
            }
        )
    )
    cs.merge_signals(path, str(wd))
    assert cs.remove_signals(path) is True
    data = _json(path)
    assert "statusLine" not in data
    assert data["hooks"]["StopFailure"] == [
        {"hooks": [{"type": "command", "command": "mine"}]}
    ]
    assert cs.remove_signals(path) is False


def test_install_activity_hooks_carries_the_signals_and_repins_quietly(env, tmp_path):
    from backend.providers import claude as claude_mod

    wd = tmp_path / "wt"
    wd.mkdir()
    subprocess.run(["git", "init", "-q", str(wd)], check=True)
    claude_mod.install_activity_hooks(str(wd), "mindflock_wt")
    path = _local(wd)
    data = _json(path)
    assert "PreToolUse" in data["hooks"] and "Stop" in data["hooks"]
    assert cs.SIGNAL_TAG in data["hooks"]["StopFailure"][0]["hooks"][0]["command"]
    assert cs.STATUSLINE_TAG in data["statusLine"]["command"]
    body = path.read_text()
    mtime = path.stat().st_mtime_ns
    claude_mod.install_activity_hooks(str(wd), "mindflock_wt")
    assert path.read_text() == body and path.stat().st_mtime_ns == mtime
    # The activity merge alone (the Codex-shaped path) keeps our entries.
    am.merge_activity_hooks(path, claude_mod._HOOK_EVENT_STATES, "mindflock_wt")
    data = _json(path)
    assert data["hooks"]["StopFailure"] and "statusLine" in data


# --------------------------------------------------------------------------- #
# The shared reading: Claude's own report folded in
# --------------------------------------------------------------------------- #
_HTTP = {
    "window_kind": "session",
    "percent_used": 10.0,
    "end": 5000.0,
    "session": {"percent_used": 10.0, "end": 5000.0},
    "weekly": {"percent_used": 3.0},
    "extra": {"used": 1.0, "limit": 50.0, "currency": "USD"},
}
_LIVE = {
    "window_kind": "session",
    "percent_used": 64.0,
    "end": 6000.0,
    "session": {"percent_used": 64.0, "end": 6000.0},
    "weekly": {"percent_used": 9.0},
}


def _sr(tmp_path, fetch):
    return _usage_cache.SharedReading(
        "claude_usage",
        fetch,
        path=str(tmp_path / "run" / "claude_usage.json"),
        plan_update=api._plan_update,
        live_keys=api._LIVE_KEYS,
    )


def test_push_overlays_the_live_windows_and_keeps_fetched_extras(tmp_path):
    sr = _sr(tmp_path, lambda: (dict(_HTTP), 200, None))
    first = sr.get()
    assert first["percent_used"] == 10.0 and "source" not in first
    t = time.time() + 1
    assert sr.push(dict(_LIVE), t) is True
    out = sr.get()
    assert out["percent_used"] == 64.0 and out["session"]["end"] == 6000.0
    assert out["extra"] == _HTTP["extra"]  # the statusline has no credits
    assert out["source"] == "statusline" and out["fetched_at"] == t
    assert out["http_fetched_at"] == first["fetched_at"]
    # Never a rollback to an older report.
    assert sr.push(dict(_LIVE, percent_used=1.0), t - 5) is False
    # Nor one from the future.
    assert sr.push(dict(_LIVE), time.time() + 3600) is False


def test_a_fresh_live_reading_holds_off_the_http_fetch(tmp_path):
    calls = []
    sr = _sr(tmp_path, lambda: calls.append(1) or (dict(_HTTP), 200, None))
    sr.get()
    assert calls == [1]
    # Past the 60 s TTL the fetch is due again ...
    st = sr.load()
    st["fetched_at"] = st["attempt_at"] = time.time() - 120
    sr._save(st)
    # ... but Claude reported 2 s ago: no HTTP until live_fetch_every.
    sr.push(dict(_LIVE), time.time() - 2)
    assert sr.get()["source"] == "statusline"
    assert calls == [1]
    # Once the HTTP reading is older than live_fetch_every, one fetch runs.
    st = sr.load()
    st["fetched_at"] = st["attempt_at"] = time.time() - 1000
    sr._save(st)
    sr.get()
    assert calls == [1, 1]


def test_a_live_reading_alone_is_served(tmp_path):
    sr = _sr(tmp_path, lambda: (None, 429, None))
    sr.push(dict(_LIVE), time.time())
    out = sr.get()
    assert out["percent_used"] == 64.0 and out["source"] == "statusline"


def test_live_usage_folds_the_ambient_sessions_statusline(env, tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setattr(api, "_SHARED", None)
    monkeypatch.setattr(api, "_fold_at", 0.0)
    calls = []
    monkeypatch.setattr(api, "_fetch_raw", lambda: calls.append(1) or (None, 429, None))
    _drop(env["markers"], "mindflock_amb", time.time(), 77, config_dir=str(env["cfg"]))
    out = api.live_usage()
    assert out["percent_used"] == 77 and out["source"] == "statusline"
    # A session on another profile never stands in for the server's login.
    monkeypatch.setattr(api, "_SHARED", None)
    monkeypatch.setattr(api, "_fold_at", 0.0)
    (tmp_path / "run" / "claude_usage.json").unlink()
    (env["markers"] / ("mindflock_amb" + cs.LIMITS_SUFFIX)).unlink()
    _drop(env["markers"], "mindflock_prof", time.time(), 88, profile="work")
    assert api.live_usage() is None
