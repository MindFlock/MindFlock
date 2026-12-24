"""Account profiles provisioned as a view of the real CLI home
(:mod:`backend.providers.profile_home`).

Every test runs on a temp ``$HOME`` with a fake ``~/.claude`` / ``~/.codex``;
no real CLI is started and no real login is read. The invariants pinned here:
links point FROM the profile TO the real home and nothing is ever written into
the real home; a login file is never linked, copied or moved by provisioning;
the profile's own keys and files win; history is shared by the pool by
default (the merge rules live in test_share_history.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.delenv(ph._OFF_ENV, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(home / ".claude.json"))
    S.invalidate()
    yield home
    S.invalidate()


def _w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _real_claude(home):
    c = home / ".claude"
    _w(c / "skills" / "deploy" / "SKILL.md", "---\nname: deploy\n---\n")
    _w(c / "agents" / "reviewer.md", "reviewer")
    _w(c / "commands" / "ship.md", "ship")
    _w(c / "keybindings.json", '{"bindings": []}')
    _w(c / "CLAUDE.md", "be terse\n")
    _w(
        c / "settings.json",
        json.dumps(
            {
                "model": "opus",
                "theme": "dark",
                "apiKeyHelper": "/bin/echo real-key",
                "env": {
                    "MAX_THINKING_TOKENS": "8000",
                    "ANTHROPIC_API_KEY": "sk-real",  # pragma: allowlist secret
                    "CLAUDE_CODE_OAUTH_TOKEN": "t",
                },
            }
        ),
    )
    _w(
        c / ".credentials.json",
        json.dumps({"claudeAiOauth": {"refreshToken": "rt-real"}}),
    )
    _w(c / "projects" / "-repo" / "abc.jsonl", "{}\n")
    _w(c / "history.jsonl", "{}\n")
    _w(
        home / ".claude.json",
        json.dumps(
            {
                "oauthAccount": {"email": "me@x"},
                "mcpServers": {"gh": {"command": "gh-mcp"}},
            }
        ),
    )
    return c


def _snapshot(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for f in files:
            p = os.path.join(d, f)
            out[p] = open(p, "rb").read()
    return out


def _prof(tmp_path, pid="work", provider="claude"):
    return ap.AuthProfileConfig(
        id=pid,
        kind="account",
        provider=provider,
        config_dir=str(tmp_path / "acct" / pid),
    )


# --------------------------------------------------------------------------- #
# the data
# --------------------------------------------------------------------------- #
def test_specs_never_share_a_credential_or_login_state():
    for spec in ph.SPECS.values():
        touched = (
            set(spec.link)
            | set(spec.sync)
            | set(spec.merge_json)
            | set(spec.import_md)
            | set(spec.history)
        )
        assert spec.credential_file in spec.never
        assert not touched & set(spec.never), spec.provider
        assert spec.state_file not in touched


def test_new_claude_profile_gets_the_real_homes_surroundings(tmp_path, _home):
    real = _real_claude(_home)
    before = _snapshot(real)
    before_json = (_home / ".claude.json").read_bytes()
    p = _prof(tmp_path)
    res = ph.ensure(p)
    assert res["ok"], res
    d = tmp_path / "acct" / "work"

    for name in ("skills", "agents", "commands"):
        assert os.path.islink(d / name)
        assert os.path.realpath(d / name) == os.path.realpath(real / name)
    assert (d / "skills" / "deploy" / "SKILL.md").read_text().startswith("---")
    # keybindings copied (not linked); CLAUDE.md is a one-line import
    assert not os.path.islink(d / "keybindings.json")
    assert (d / "keybindings.json").read_text() == '{"bindings": []}'
    assert (d / "CLAUDE.md").read_text() == "@%s\n" % (real / "CLAUDE.md")
    # settings merged; identity keys and credential-looking env never inherited
    st = json.loads((d / "settings.json").read_text())
    assert st["model"] == "opus" and st["theme"] == "dark"
    assert "apiKeyHelper" not in st
    assert st["env"] == {"MAX_THINKING_TOKENS": "8000"}
    # MCP servers added; nothing else from .claude.json
    cj = json.loads((d / ".claude.json").read_text())
    assert cj == {"mcpServers": {"gh": {"command": "gh-mcp"}}}
    # never the login; history is linked to the pool's shared folder (on by
    # default, OWNER-DECISIONS 27)
    assert not os.path.lexists(d / ".credentials.json")
    assert os.path.realpath(d / "projects") == os.path.realpath(real / "projects")
    assert os.path.islink(d / "history.jsonl")
    # the real home is byte-identical
    assert _snapshot(real) == before
    assert (_home / ".claude.json").read_bytes() == before_json


def test_ensure_is_idempotent_and_cheap(tmp_path, _home):
    _real_claude(_home)
    p = _prof(tmp_path)
    ph.ensure(p)
    assert ph.ensure(p)["changed"] == []


def test_profiles_own_settings_win_and_inherited_ones_follow(tmp_path, _home):
    real = _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    _w(d / "settings.json", json.dumps({"theme": "light"}))  # set before provisioning
    ph.ensure(p)
    st = json.loads((d / "settings.json").read_text())
    assert st["theme"] == "light" and st["model"] == "opus"

    # The profile's /model saves into its own settings: that key is now its own.
    st["model"] = "sonnet"
    _w(d / "settings.json", json.dumps(st))
    # The real home changes an inherited key and the one the profile owns.
    base = json.loads((real / "settings.json").read_text())
    base.update(
        {"model": "fable", "env": {"MAX_THINKING_TOKENS": "9000"}, "verbose": True}
    )
    _w(real / "settings.json", json.dumps(base))
    ph.ensure(p)
    st = json.loads((d / "settings.json").read_text())
    assert st["model"] == "sonnet"  # the profile's own
    assert st["env"] == {"MAX_THINKING_TOKENS": "9000"}  # inherited, followed
    assert st["verbose"] is True  # new in the real home
    assert st["theme"] == "light"

    # A key the profile removed stays removed.
    st.pop("verbose")
    _w(d / "settings.json", json.dumps(st))
    ph.ensure(p)
    assert "verbose" not in json.loads((d / "settings.json").read_text())


def test_unreadable_settings_are_never_written_over(tmp_path, _home):
    _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    _w(d / "settings.json", "{not json")
    ph.ensure(p)
    assert (d / "settings.json").read_text() == "{not json"


def test_profile_content_is_kept_and_empty_dirs_are_taken(tmp_path, _home):
    _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    _w(d / "agents" / "mine.md", "mine")  # its own agents
    (d / "commands").mkdir(parents=True)  # an empty dir the CLI made
    _w(d / "keybindings.json", '{"own": 1}')
    ph.ensure(p)
    assert not os.path.islink(d / "agents") and (d / "agents" / "mine.md").exists()
    assert os.path.islink(d / "commands")
    assert (d / "keybindings.json").read_text() == '{"own": 1}'
    st = {e["name"]: e["state"] for e in ph.home_status(p)["entries"]}
    assert st["agents"] == "own" and st["commands"] == "linked"
    assert st["keybindings.json"] == "own"
    assert st["projects"] == "linked" or st["projects"] == "pending"


def test_synced_file_follows_until_the_profile_edits_it(tmp_path, _home):
    real = _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    ph.ensure(p)
    _w(real / "keybindings.json", '{"v": 2}')
    ph.ensure(p)
    assert (d / "keybindings.json").read_text() == '{"v": 2}'
    _w(d / "keybindings.json", '{"mine": true}')
    _w(real / "keybindings.json", '{"v": 3}')
    ph.ensure(p)
    assert (d / "keybindings.json").read_text() == '{"mine": true}'


def test_mcp_server_the_profile_removed_is_not_re_added(tmp_path, _home):
    _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    ph.ensure(p)
    cj = json.loads((d / ".claude.json").read_text())
    cj["mcpServers"] = {}
    cj["oauthAccount"] = {"email": "work@x"}  # the profile's own login identity
    _w(d / ".claude.json", json.dumps(cj))
    rj = json.loads((_home / ".claude.json").read_text())
    rj["mcpServers"]["linear"] = {"command": "linear-mcp"}
    _w(_home / ".claude.json", json.dumps(rj))
    os.utime(_home / ".claude.json", (1, 1))
    ph.ensure(p)
    cj = json.loads((d / ".claude.json").read_text())
    assert cj["mcpServers"] == {"linear": {"command": "linear-mcp"}}
    assert cj["oauthAccount"] == {"email": "work@x"}


def test_history_sharing_is_on_by_default_and_reversible(tmp_path, _home):
    real = _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    ph.ensure(p)
    assert ph.pool_share_history("claude")
    assert os.path.realpath(d / "projects") == os.path.realpath(real / "projects")
    assert os.path.islink(d / "history.jsonl")
    assert not os.path.lexists(d / "sessions")  # never shared

    ph.set_pool_share_history("claude", False)
    ph.ensure(p)
    assert os.path.isdir(d / "projects") and not os.path.islink(d / "projects")
    assert not os.path.lexists(d / "history.jsonl")
    assert (real / "projects" / "-repo" / "abc.jsonl").exists()  # transcripts stay

    ph.set_pool_share_history("claude", True)
    ph.ensure(p)
    assert os.path.realpath(d / "projects") == os.path.realpath(real / "projects")


def test_history_keeps_the_profiles_own_transcripts(tmp_path, _home, monkeypatch):
    real = _real_claude(_home)
    p = _prof(tmp_path)
    d = tmp_path / "acct" / "work"
    _w(d / "projects" / "-repo" / "own.jsonl", "{}\n")
    # No MindFlock session runs on the account; the person said yes to moving
    # the history out of this folder of its own (test_share_history pins
    # that nothing moves without that yes).
    monkeypatch.setattr(ph, "_session_source", lambda pid: [])
    monkeypatch.setattr(ph, "_agent_source", lambda: [])
    ph._update_options(
        lambda doc: doc.__setitem__("share_history_dirs", {"work": str(d)})
    )
    ph.ensure(p)
    assert os.path.islink(d / "projects")
    assert (d / "projects" / "-repo" / "own.jsonl").read_text() == "{}\n"
    assert (real / "projects" / "-repo" / "own.jsonl").exists()


def test_profile_dir_that_is_the_real_home_is_left_alone(tmp_path, _home):
    real = _real_claude(_home)
    p = ap.AuthProfileConfig(id="same", kind="account", config_dir=str(real))
    before = _snapshot(real)
    res = ph.ensure(p)
    assert not res["ok"] and "own home" in res["reason"]
    assert _snapshot(real) == before


def test_turned_off_writes_nothing(tmp_path, _home, monkeypatch):
    _real_claude(_home)
    monkeypatch.setenv(ph._OFF_ENV, "0")
    p = _prof(tmp_path)
    assert not ph.ensure(p)["ok"]
    assert not (tmp_path / "acct" / "work").exists()


def test_non_account_profiles_are_untouched(tmp_path, _home):
    _real_claude(_home)
    p = ap.AuthProfileConfig(id="k", kind="api_key", api_key="sk")
    assert not ph.ensure(p)["ok"]


def test_ensure_never_raises(tmp_path, _home, monkeypatch):
    _real_claude(_home)
    monkeypatch.setattr(ph, "_ensure_link", lambda *a: 1 / 0)
    res = ph.ensure(_prof(tmp_path))
    assert res["ok"] is False and "ZeroDivisionError" in res["reason"]


def test_codex_profile(tmp_path, _home):
    c = _home / ".codex"
    _w(c / "skills" / "s" / "SKILL.md", "s")
    _w(c / "prompts" / "p.md", "p")
    _w(c / "config.toml", 'model = "gpt-5"\n')
    _w(c / "AGENTS.md", "rules")
    _w(c / "auth.json", json.dumps({"tokens": {"refresh_token": "rt-codex"}}))
    _w(c / "sessions" / "2026" / "r.jsonl", "{}")
    p = _prof(tmp_path, "cx", "codex")
    assert ph.ensure(p)["ok"]
    d = tmp_path / "acct" / "cx"
    assert os.path.islink(d / "skills") and os.path.islink(d / "prompts")
    assert (d / "config.toml").read_text() == 'model = "gpt-5"\n'
    assert (d / "AGENTS.md").read_text() == "rules"
    assert not os.path.lexists(d / "auth.json")
    assert os.path.realpath(d / "sessions") == os.path.realpath(c / "sessions")


def test_launch_overlay_provisions_an_account_session(tmp_path, _home):
    _real_claude(_home)
    S.set_auth_profiles(
        [
            dict(
                id="work",
                kind="account",
                provider="claude",
                config_dir=str(tmp_path / "acct" / "work"),
            )
        ]
    )
    env, _ = ap.launch_overlay("claude", "work")
    assert env["CLAUDE_CONFIG_DIR"] == str(tmp_path / "acct" / "work")
    assert os.path.islink(tmp_path / "acct" / "work" / "skills")
    # another CLI on the same profile: no route, nothing provisioned for it
    assert ap.launch_overlay("aider", "work") == ({}, ())


# --------------------------------------------------------------------------- #
# copied-login detection
# --------------------------------------------------------------------------- #
def test_copied_login_is_detected_by_hash(tmp_path, _home):
    _real_claude(_home)
    a, b, c = (_prof(tmp_path, x) for x in ("a", "b", "c"))
    cred = json.dumps({"claudeAiOauth": {"refreshToken": "rt-real"}})
    _w(tmp_path / "acct" / "a" / ".credentials.json", cred)  # a copy of the real login
    _w(
        tmp_path / "acct" / "b" / ".credentials.json",
        json.dumps({"claudeAiOauth": {"refreshToken": "rt-b"}}),
    )
    out = ph.copied_logins([a, b, c])
    assert out == {"a": ["your own login (~/.claude)"]}
    # The fingerprint is a hash, not the token.
    fp = ph.login_fingerprint(ph.CLAUDE, str(tmp_path / "acct" / "a"))
    assert "rt-real" not in fp
    assert fp == hashlib.sha256(b"rt-real").hexdigest()[:24]


def test_two_profiles_sharing_one_login_both_warn(tmp_path, _home):
    a, b = _prof(tmp_path, "a"), _prof(tmp_path, "b")
    cred = json.dumps({"claudeAiOauth": {"refreshToken": "rt-x"}})
    _w(tmp_path / "acct" / "a" / ".credentials.json", cred)
    _w(tmp_path / "acct" / "b" / ".credentials.json", cred)
    assert ph.copied_logins([a, b]) == {"a": ["b"], "b": ["a"]}


# --------------------------------------------------------------------------- #
# staged codex re-login
# --------------------------------------------------------------------------- #
def test_first_codex_sign_in_is_not_staged(tmp_path):
    assert ph.staged_login_command(_prof(tmp_path, "cx", "codex"), "codex login") == ""
    assert ph.staged_login_command(_prof(tmp_path, "w", "claude"), "claude") == ""


def _fake_login(tmp_path, body):
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    f = bin_ / "fakelogin"
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(0o755)
    return str(f)


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell")
def test_staged_relogin_swaps_in_on_success(tmp_path):
    p = _prof(tmp_path, "cx", "codex")
    d = tmp_path / "acct" / "cx"
    _w(d / "auth.json", '{"old": 1}')
    _w(d / "config.toml", "x = 1\n")
    # The fake login, like codex: wipe whatever auth is in CODEX_HOME, then
    # write the new one there; it must see the profile's config.
    login = _fake_login(
        tmp_path,
        'rm -f "$CODEX_HOME/auth.json"; test -f "$CODEX_HOME/config.toml" || exit 3; '
        'echo \'{"new": 1}\' > "$CODEX_HOME/auth.json"\n',
    )
    cmd = ph.staged_login_command(p, login)
    r = subprocess.run(
        ["sh", "-c", cmd + '; echo "HOME=$CODEX_HOME"'], capture_output=True, text=True
    )
    assert json.loads((d / "auth.json").read_text()) == {"new": 1}
    assert not (d / ph.STAGING_NAME).exists()
    assert "HOME=%s" % d in r.stdout


@pytest.mark.skipif(os.name != "posix", reason="POSIX shell")
def test_staged_relogin_keeps_the_old_login_on_failure(tmp_path):
    p = _prof(tmp_path, "cx", "codex")
    d = tmp_path / "acct" / "cx"
    _w(d / "auth.json", '{"old": 1}')
    login = _fake_login(tmp_path, 'rm -f "$CODEX_HOME/auth.json"; exit 1\n')
    r = subprocess.run(
        ["sh", "-c", ph.staged_login_command(p, login)], capture_output=True, text=True
    )
    assert (d / "auth.json").read_text() == '{"old": 1}'
    assert "untouched" in r.stdout
    assert not (d / ph.STAGING_NAME).exists()


def test_provider_login_uses_the_staged_command(tmp_path, monkeypatch):
    from backend.web.core import provider_login

    d = tmp_path / "acct" / "cx"
    _w(d / "auth.json", "{}")
    S.set_auth_profiles(
        [dict(id="cx", kind="account", provider="codex", config_dir=str(d))]
    )
    seen = {}
    monkeypatch.setattr(
        provider_login,
        "ensure_command_session",
        lambda s, c: seen.setdefault("cmd", c) and None,
    )
    _sess, err = provider_login.ensure_login_session("codex", "cx")
    assert err is None
    assert ph.STAGING_NAME in seen["cmd"] and "mv -f" in seen["cmd"]


# --------------------------------------------------------------------------- #
# limit swap
# --------------------------------------------------------------------------- #
def test_limit_swap_mode_reads_the_pool_default_and_validates(tmp_path):
    # Unset reads what pools with no on_limit of their own do
    # (auth_profiles.pool): with no pool yet, "auto" (a new pool switches)...
    assert ph.limit_swap_mode() == "auto"
    # ...and over an updater's pool of two, which waits, "off", never "auto".
    S.settings_path().parent.mkdir(parents=True, exist_ok=True)
    S.settings_path().write_text(
        json.dumps(
            {
                "auth_profiles": {
                    "profiles": [
                        dict(id=n, kind="account", config_dir=str(tmp_path / n))
                        for n in ("a", "b")
                    ]
                }
            }
        )
    )
    S.invalidate()
    assert ap.pool("claude")["on_limit"] == "wait"
    assert ph.limit_swap_mode() == "off"
    ph.set_limit_swap_mode("ask")
    assert ph.limit_swap_mode() == "ask"
    with pytest.raises(ValueError):
        ph.set_limit_swap_mode("sometimes")


def _swap_accounts(tmp_path, home):
    """Five claude accounts: ``work`` (the limited one), ``spent``, ``copy``
    (work's own login copied), ``nolog`` (no login file) and ``room``."""
    _real_claude(home)
    dirs = {
        x: tmp_path / "acct" / x for x in ("work", "spent", "copy", "nolog", "room")
    }
    S.set_auth_profiles(
        [
            dict(id=x, kind="account", provider="claude", config_dir=str(d))
            for x, d in dirs.items()
        ]
    )
    for x in ("work", "spent", "room"):
        _w(
            dirs[x] / ".credentials.json",
            json.dumps({"claudeAiOauth": {"refreshToken": "rt-" + x}}),
        )
    _w(
        dirs["copy"] / ".credentials.json",
        json.dumps({"claudeAiOauth": {"refreshToken": "rt-work"}}),
    )


def test_limit_swap_target_skips_spent_unsigned_and_same_login(
    tmp_path, _home, monkeypatch
):
    # A CLI that keeps its login in a file (claude everywhere but macOS): a
    # dir without one is not signed in. The macOS case is the test below.
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: False)
    _swap_accounts(tmp_path, _home)
    now = 1_000_000.0
    readings = {
        "spent": {"percent_used": 100, "fetched_at": now - 60},
        "room": {"percent_used": 40, "fetched_at": now - 60},
        "": {"percent_used": 100, "fetched_at": now - 60},
    }
    monkeypatch.setattr(ph, "_reading", lambda prov, pid: readings.get(pid))
    t = ph.limit_swap_target("claude", "work", now=now)
    assert t["profile_id"] == "room" and t["known_room"] and t["on_limit"] == "switch"

    readings["room"] = {"percent_used": 100, "fetched_at": now - 60}
    assert ph.limit_swap_target("claude", "work", now=now)["profile_id"] is None

    # A stale reading says nothing: "room" is a candidate again, unknown room.
    readings["room"]["fetched_at"] = now - 3 * 3600
    t = ph.limit_swap_target("claude", "work", now=now)
    assert t["profile_id"] == "room" and not t["known_room"]


def test_limit_swap_target_with_a_keychain_login_keeps_a_dir_without_a_file(
    tmp_path, _home, monkeypatch
):
    """Claude on macOS keeps its login in the Keychain: a missing login file
    proves nothing, so that account stays a candidate (room unknown), and an
    unknown account is eligible in its place in the order (SPEC §13.2: it
    comes before ``room``). A spent reading and a copied login still rule
    accounts out."""
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: spec.provider == "claude")
    _swap_accounts(tmp_path, _home)
    now = 1_000_000.0
    readings = {
        "spent": {"percent_used": 100, "fetched_at": now - 60},
        "room": {"percent_used": 40, "fetched_at": now - 60},
        "": {"percent_used": 100, "fetched_at": now - 60},
    }
    monkeypatch.setattr(ph, "_reading", lambda prov, pid: readings.get(pid))
    t = ph.limit_swap_target("claude", "work", now=now)
    assert t["profile_id"] == "nolog" and not t["known_room"]
    assert t["skipped"] == {"spent": "limit", "copy": "same_login"}

    ap.set_pool("claude", {"left_out": ["nolog"]})
    t = ph.limit_swap_target("claude", "work", now=now)
    assert t["profile_id"] == "room" and t["known_room"]


# --------------------------------------------------------------------------- #
# the API
# --------------------------------------------------------------------------- #
def test_accounts_api_reports_and_saves(tmp_path, _home, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server

    _real_claude(_home)
    d = tmp_path / "acct" / "work"
    S.set_auth_profiles(
        [
            dict(id="work", kind="account", provider="claude", config_dir=str(d)),
            dict(id="k", kind="api_key", api_key="sk"),  # pragma: allowlist secret
        ]
    )
    _w(
        d / ".credentials.json",
        json.dumps({"claudeAiOauth": {"refreshToken": "rt-real"}}),
    )
    client = TestClient(server.app)
    r = client.get("/api/connections/accounts").json()
    assert set(r["profiles"]) == {"work"}
    w = r["profiles"]["work"]
    assert w["copied_login_with"] == ["your own login (~/.claude)"]
    assert w["share_history"] is True and r["limit_swap"] == "auto"
    states = {e["name"]: e["state"] for e in w["entries"]}
    assert states["skills"] == "pending" and states["projects"] == "pending"
    assert "rt-real" not in json.dumps(r)

    r = client.post(
        "/api/connections/accounts", json={"profile_id": "work", "share_history": True}
    ).json()
    states = {e["name"]: e["state"] for e in r["profiles"]["work"]["entries"]}
    assert states["projects"] == "linked" and states["skills"] == "linked"
    # Sharing is per pool: switching it off for one account turns off the pool.
    r = client.post(
        "/api/connections/accounts", json={"profile_id": "work", "share_history": False}
    ).json()
    assert r["profiles"]["work"]["share_history"] is False
    states = {e["name"]: e["state"] for e in r["profiles"]["work"]["entries"]}
    assert states["projects"] == "own"
    assert not ph.pool_share_history("claude")
    r = client.post("/api/connections/accounts", json={"limit_swap": "ask"}).json()
    assert r["limit_swap"] == "ask"
    assert (
        client.post("/api/connections/accounts", json={"limit_swap": "x"}).status_code
        == 400
    )
    assert (
        client.post(
            "/api/connections/accounts", json={"profile_id": "k", "share_history": True}
        ).status_code
        == 404
    )
