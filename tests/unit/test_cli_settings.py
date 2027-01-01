"""``mindflock settings get|set|list|reset`` (backend/cli_settings.py, SPEC
§9.5): run through ``cli.main`` against a throwaway settings.json, once with
no server (the local files) and once through the real app's routes (a
TestClient standing in for the HTTP client)."""

from __future__ import annotations

import io
import json
import sys
import threading
from contextlib import redirect_stderr, redirect_stdout
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from backend import cli, cli_settings, client, providers
from backend.config import settings as S
from backend.config import settings_schema as R
from backend.web.addons import notify


class _OwnLines:
    """A stream that keeps what this thread writes and passes every other
    thread's writes on. The ``server`` fixture's app prints its phone banner
    from its own thread whenever its startup gets there: under load that
    was in the middle of a command's --json."""

    def __init__(self, other):
        self.other, self.me, self.buf = other, threading.get_ident(), io.StringIO()

    def write(self, s):
        if threading.get_ident() == self.me:
            return self.buf.write(s)
        return self.other.write(s)

    def flush(self):
        self.other.flush()


def _run(capsys, *argv):
    """Run ``mindflock settings …`` and return its code and only its own
    output."""
    capsys.readouterr()
    out, err = _OwnLines(sys.stdout), _OwnLines(sys.stderr)
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["settings", *argv])
    return code, out.buf.getvalue(), err.buf.getvalue()


def test_a_line_another_thread_prints_is_not_the_commands(local, capsys):
    """Another thread printing while a command runs (the server's banner)
    never lands in the command's output."""
    stop = threading.Event()

    def chatter():
        while not stop.wait(0.001):
            print("  ┌─ MindFlock mobile view ──", flush=True)

    t = threading.Thread(target=chatter)
    t.start()
    try:
        runs = [_run(capsys, "list", "--json") for _ in range(20)]
    finally:
        stop.set()
        t.join()
    for code, out, _ in runs:
        assert code == 0
        assert "mobile view" not in out
        json.loads(out)


def _default_on_rule():
    return next(
        r
        for r in notify.NOTIFY_RULES
        if r.get("default_enabled", True) and not r.get("was_opt_in")
    )


# --------------------------------------------------------------------------- #
# No server: the local settings.json
# --------------------------------------------------------------------------- #


@pytest.fixture()
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    for var in ("MINDFLOCK_HOST", "MINDFLOCK_PORT"):
        monkeypatch.delenv(var, raising=False)

    def no_server(host=None, port=None, env=None):
        raise client.ServerNotFound("no server at %s:%s" % (host, port))

    monkeypatch.setattr(client, "discover", no_server)
    S.invalidate()
    yield tmp_path
    S.invalidate()


def test_get_prints_the_default_when_nothing_is_saved(local, capsys):
    code, out, _ = _run(capsys, "get", "cleanup.after_days")
    assert code == 0
    assert out.strip() == "14"


def test_set_saves_and_get_reads_it_back(local, capsys):
    code, out, _ = _run(capsys, "set", "cleanup.after_days", "30")
    assert code == 0
    assert "cleanup.after_days = 30" in out
    assert "isn't running" in out  # said where it went
    S.invalidate()
    assert S.load_settings().cleanup.after_days == 30
    assert _run(capsys, "get", "cleanup.after_days")[1].strip() == "30"


def test_set_refuses_a_number_out_of_range(local, capsys):
    code, _, err = _run(capsys, "set", "ui.terminal_font_size", "99")
    assert code == 1
    assert "at most 24 px" in err
    S.invalidate()
    assert S.load_settings().ui.terminal_font_size is None


def test_set_a_switch_and_a_choice(local, capsys):
    assert _run(capsys, "set", "prefs.reduce_motion", "on")[0] == 0
    assert _run(capsys, "set", "cleanup.mode", "AUTO")[0] == 0
    S.invalidate()
    s = S.load_settings()
    assert s.prefs.reduce_motion is True
    assert s.cleanup.mode == "auto"
    code, _, err = _run(capsys, "set", "cleanup.mode", "sometimes")
    assert code == 1 and "auto, ask, off" in err
    code, _, err = _run(capsys, "set", "prefs.reduce_motion", "maybe")
    assert code == 1 and "on or off" in err


def test_reset_puts_the_default_back(local, capsys):
    S.update_settings(cleanup={"after_days": 30})
    code, out, _ = _run(capsys, "reset", "cleanup.after_days")
    assert code == 0
    assert "reset to its default: 14" in out
    S.invalidate()
    assert R.is_changed(R.get_def("cleanup.after_days")) is False


def test_a_notification_rule_is_set_and_reset_like_its_switch(local, capsys):
    rule = _default_on_rule()
    sid = "notifications.rule." + rule["id"]
    assert _run(capsys, "set", sid, "off")[0] == 0
    S.invalidate()
    assert rule["id"] in S.load_settings().notifications.muted_rules
    assert _run(capsys, "get", sid)[1].strip() == "false"
    assert _run(capsys, "reset", sid)[0] == 0
    S.invalidate()
    assert rule["id"] not in S.load_settings().notifications.muted_rules


def test_a_first_saved_rule_leaves_every_other_rule_as_it_was(local, capsys):
    from backend.web.addons import notify

    def effect():
        S.invalidate()
        return {r["id"]: (r["enabled"], r["phone"]) for r in notify._rules_with_state()}

    before = effect()
    assert any(
        r.get("was_opt_in") and before[r["id"]][0] for r in notify.NOTIFY_RULES
    ), "a once-opt-in rule is on for a new install"
    rid = _default_on_rule()["id"]
    assert _run(capsys, "set", "notifications.rule." + rid, "off")[0] == 0
    after = effect()
    assert after.pop(rid) == (False, False)
    before.pop(rid)
    assert after == before


def test_a_rule_set_from_the_cli_is_set_for_both_channels(local, capsys):
    rid = _default_on_rule()["id"]
    other = "session_offline@phone"
    S.update_settings(notifications={"muted_rules": [rid + "@phone", other]})
    assert _run(capsys, "set", "notifications.rule." + rid, "on")[0] == 0
    S.invalidate()
    muted = S.load_settings().notifications.muted_rules
    assert rid + "@phone" not in muted
    assert rid == "session_offline" or other in muted


def test_a_browser_setting_is_listed_but_not_changed(local, capsys):
    code, _, err = _run(capsys, "set", "browser.card_words", "casual")
    assert code == 1
    assert "each browser" in err
    out = _run(capsys, "list", "--section", "general")[1]
    assert "browser.card_words" in out and "(each browser)" in out


def test_a_secret_is_read_without_echo_and_never_printed(local, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("ghp_from_a_pipe\n"))
    code, out, _ = _run(capsys, "set", "github.token", "-")
    assert code == 0
    assert "ghp_from_a_pipe" not in out
    S.invalidate()
    assert S.load_settings().github.token == "ghp_from_a_pipe"
    code, out, _ = _run(capsys, "get", "github.token")
    assert out.strip() == "\u2022\u2022\u2022set"
    code, _, err = _run(capsys, "reset", "github.token")
    assert code == 1 and "secret" in err
    S.invalidate()
    assert S.load_settings().github.token == "ghp_from_a_pipe"


def test_an_unknown_id_suggests_close_ones(local, capsys):
    code, _, err = _run(capsys, "get", "accnet")
    assert code == 1
    assert "no setting called 'accnet'" in err
    assert "ui.accent" in err


def test_list_changed_counts_what_the_schema_counts(local, capsys):
    S.update_settings(cleanup={"after_days": 30}, ui={"accent": "cardinal"})
    code, out, _ = _run(capsys, "list", "--changed")
    assert code == 0
    assert out.startswith("2 settings changed from default")
    assert "cleanup.after_days" in out and "ui.accent" in out
    assert "changed (default 14)" in out
    payload = R.schema_payload(changed_only=True)
    listed = json.loads(_run(capsys, "list", "--changed", "--json")[1])
    assert [r["id"] for r in listed] == [r["id"] for r in payload["settings"]]


def test_list_a_section_by_its_name(local, capsys):
    code, out, _ = _run(capsys, "list", "--section", "Disk cleanup")
    assert code == 0
    assert "cleanup.after_days" in out
    assert "ui.accent" not in out
    code, _, err = _run(capsys, "list", "--section", "nowhere")
    assert code == 1 and "no settings section" in err


def test_bare_settings_lists_everything(local, capsys):
    code, out, _ = _run(capsys)
    assert code == 0
    for d in R.registry():
        assert d.id in out


def test_a_named_address_that_answers_nothing_is_an_error(local, capsys):
    code, _, err = _run(capsys, "set", "cleanup.after_days", "30", "--port", "1")
    assert code == 1
    assert "no server" in err
    S.invalidate()
    assert S.load_settings().cleanup.after_days is None


def test_an_unreadable_store_is_never_overwritten(local, capsys):
    (local / "settings.json").write_text("{not json")
    code, _, err = _run(capsys, "set", "cleanup.after_days", "30")
    assert code == 1
    assert (local / "settings.json").read_text() == "{not json"


# --------------------------------------------------------------------------- #
# A running server: the app's own routes
# --------------------------------------------------------------------------- #


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "providers"))
    S.invalidate()
    providers.rebuild_registry()
    from backend.web.server import app

    calls = []
    with TestClient(app) as tc:

        def _path(url):
            parts = urlsplit(url)
            return parts.path + ("?" + parts.query if parts.query else "")

        def get(base, path, timeout=None):
            calls.append(("GET", path))
            r = tc.get(path)
            if r.status_code >= 400:
                raise client.ApiError(r.status_code, r.json().get("error", ""))
            return r.json()

        def post(base, path, payload=None, timeout=None):
            calls.append(("POST", path))
            r = tc.post(path, json=payload or {})
            if r.status_code >= 400:
                raise client.ApiError(r.status_code, r.json().get("error", ""))
            return r.json()

        monkeypatch.setattr(client, "discover", lambda *a, **k: "http://test")
        monkeypatch.setattr(client, "get", get)
        monkeypatch.setattr(client, "post", post)
        yield tc, calls
    S.invalidate()
    providers.rebuild_registry()


def test_set_goes_through_the_server(server, capsys):
    tc, calls = server
    code, out, _ = _run(capsys, "set", "ui.accent", "cardinal", "--port", "9100")
    assert code == 0
    assert "ui.accent = cardinal" in out
    assert "isn't running" not in out
    assert ("POST", "/api/settings") in calls
    assert tc.get("/api/settings").json()["settings"]["ui"]["accent"] == "cardinal"


def test_list_changed_matches_the_changed_route(server, capsys):
    tc, _ = server
    _run(capsys, "set", "ui.accent", "cardinal")
    _run(capsys, "set", "cleanup.after_days", "30")
    _run(capsys, "set", "notifications.rule." + _default_on_rule()["id"], "off")
    route = tc.get("/api/settings/schema?changed=1").json()
    listed = json.loads(_run(capsys, "list", "--changed", "--json")[1])
    assert [r["id"] for r in listed] == [r["id"] for r in route["settings"]]
    out = _run(capsys, "list", "--changed")[1]
    assert out.startswith("%d settings changed from default" % route["changed"])


def test_a_rule_goes_through_the_notify_route(server, capsys):
    _, calls = server
    rid = _default_on_rule()["id"]
    assert _run(capsys, "set", "notifications.rule." + rid, "off")[0] == 0
    assert ("POST", "/api/notify/rules/%s" % rid) in calls


def test_a_value_the_server_keeps_out_is_an_error(server, capsys):
    # The accounts list has its own editor; POST /api/settings drops it.
    code, _, err = _run(
        capsys, "set", "auth_profiles.profiles", '[{"id": "x", "kind": "api_key"}]'
    )
    assert code == 1
    assert "Accounts & limits" in err
    S.invalidate()
    assert S.load_settings().auth_profiles.profiles == []


def test_the_servers_refusal_is_passed_on(server, capsys):
    code, _, err = _run(capsys, "set", "coding_cli.default_provider", "nosuchcli")
    assert code == 1
    assert "not installed" in err


# --------------------------------------------------------------------------- #
# Values
# --------------------------------------------------------------------------- #


def _row(sid):
    return R.get_def(sid).to_dict()


@pytest.mark.parametrize(
    "sid,text,want",
    [
        ("ui.scroll_speed", "0.5", 0.5),
        ("ui.scroll_speed", "2", 2),
        ("cleanup.after_days", "30.0", 30),
        ("general.agent_mcp_scope", "All", "all"),
        ("ui.accent", "heron", "heron"),  # a choice with open options
        ("github.repos", "a/b, c/d", ["a/b", "c/d"]),
        ("github.repos", '["a/b"]', ["a/b"]),
    ],
)
def test_parse_value(sid, text, want):
    got = cli_settings.parse_value(_row(sid), text)
    assert got == want and type(got) is type(want)


@pytest.mark.parametrize(
    "sid,text",
    [
        ("cleanup.after_days", "soon"),
        ("cleanup.after_days", "nan"),
        ("cleanup.after_days", "0"),
        ("github.repos", "[1"),
    ],
)
def test_parse_value_refuses(sid, text):
    with pytest.raises(cli_settings.SettingsError):
        cli_settings.parse_value(_row(sid), text)
