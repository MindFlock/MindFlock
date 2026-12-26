"""Add an account (T-118, SPEC §9.4): who a login is, the same-account
refusal, an abandoned sign-in leaving nothing behind, the sign-in terminal
counted by the busy check, "Copy sign-in link", and ``mindflock accounts
login``.

Every test runs on a temp ``$HOME`` with fake login files written here: no
CLI is started, no real account, key or sign-in is read, and nothing talks to
a network. Tokens in the fake files are checked never to come back out.
"""

from __future__ import annotations

import base64
import json
import os
import types

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph

TOKEN = "rt-secret-never-shown"  # pragma: allowlist secret


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.delenv("MINDFLOCK_HOME", raising=False)
    monkeypatch.delenv(ph._OFF_ENV, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(home / ".claude.json"))
    # No engine, no sign-in terminal, no agents: each test says otherwise.
    monkeypatch.setattr(ph, "_session_source", lambda pid: [])
    monkeypatch.setattr(ph, "_agent_source", lambda: [])
    monkeypatch.setattr(ph, "_signin_source", lambda pid: False)
    ph._busy_memo.clear()
    S.invalidate()
    yield home
    S.invalidate()


def _w(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc))


def _claude_login(d, email, uuid, org="org-1", plan="team"):
    """What Claude Code leaves in a config dir after a sign-in."""
    _w(
        d / ".claude.json",
        {
            "oauthAccount": {
                "emailAddress": email,
                "accountUuid": uuid,
                "organizationUuid": org,
            }
        },
    )
    _w(
        d / ".credentials.json",
        {"claudeAiOauth": {"refreshToken": TOKEN + uuid, "subscriptionType": plan}},
    )


def _jwt(claims):
    body = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    return "e30." + body.decode() + ".sig"


def _codex_login(d, email, account, plan="plus"):
    _w(
        d / "auth.json",
        {
            "tokens": {
                "id_token": _jwt(
                    {
                        "email": email,
                        "sub": "user-" + email,
                        "https://api.openai.com/auth": {
                            "chatgpt_account_id": account,
                            "chatgpt_plan_type": plan,
                        },
                    }
                ),
                "access_token": TOKEN,
                "refresh_token": TOKEN,
            }
        },
    )


def _accounts_root(home):
    return home / ".mindflock" / "accounts"


def _add(*profiles):
    S.set_auth_profiles([dict(p) for p in profiles])
    S.invalidate()


# --------------------------------------------------------------------------- #
# who a login is
# --------------------------------------------------------------------------- #
def test_plan_label_reads_the_vendor_words():
    assert ph.plan_label("team") == "Team plan"
    assert ph.plan_label("claude_max") == "Max plan"
    assert ph.plan_label("plus") == "Plus plan"
    assert ph.plan_label("") == ""
    assert ph.plan_label(None) == ""


def test_identity_of_a_claude_account_is_its_email_and_plan(_home):
    _add(dict(id="work", label="Work", kind="account", provider="claude"))
    _claude_login(_accounts_root(_home) / "work", "you@company.com", "u-1")
    who = ph.identity(ap.get_profile("work"))
    assert who == {"email": "you@company.com", "plan": "Team plan"}
    assert TOKEN not in json.dumps(who)


def test_identity_of_a_codex_account_comes_from_its_id_token(_home):
    _add(dict(id="w", kind="account", provider="codex"))
    _codex_login(_accounts_root(_home) / "w", "dev@company.com", "ws-1", "team")
    who = ph.identity(ap.get_profile("w"))
    assert who == {"email": "dev@company.com", "plan": "Team plan"}
    assert TOKEN not in json.dumps(who)


def test_no_identity_before_a_sign_in(_home):
    _add(dict(id="work", kind="account", provider="claude"))
    assert ph.identity(ap.get_profile("work")) is None
    assert ph.same_account_as(ap.get_profile("work")) == []


def test_a_second_sign_in_of_one_account_names_the_first(_home):
    _add(
        dict(id="personal", label="Personal", kind="account", provider="claude"),
        dict(id="work", label="Work", kind="account", provider="claude"),
    )
    root = _accounts_root(_home)
    _claude_login(root / "personal", "me@x.com", "u-1")
    _claude_login(root / "work", "me@x.com", "u-1")
    assert ph.same_account_as(ap.get_profile("work")) == ["Personal"]
    assert ph.same_account_as(ap.get_profile("personal")) == ["Work"]


def test_the_same_person_in_another_organization_is_another_account(_home):
    _add(
        dict(id="personal", label="Personal", kind="account", provider="claude"),
        dict(id="work", label="Work", kind="account", provider="claude"),
    )
    root = _accounts_root(_home)
    _claude_login(root / "personal", "me@x.com", "u-1", org="org-home", plan="pro")
    _claude_login(root / "work", "me@x.com", "u-1", org="org-work")
    assert ph.same_account_as(ap.get_profile("work")) == []


def test_the_agents_own_login_counts_as_a_login(_home):
    _claude_login(_home / ".claude", "me@x.com", "u-1")
    # Claude Code keeps the own login's account in ~/.claude.json.
    _w(
        _home / ".claude.json",
        json.loads((_home / ".claude" / ".claude.json").read_text()),
    )
    _add(dict(id="work", label="Work", kind="account", provider="claude"))
    _claude_login(_accounts_root(_home) / "work", "me@x.com", "u-1")
    assert ph.same_account_as(ap.get_profile("work")) == [ap.AMBIENT_LABEL]


def test_codex_accounts_compare_by_workspace(_home):
    _add(
        dict(id="a", label="A", kind="account", provider="codex"),
        dict(id="b", label="B", kind="account", provider="codex"),
    )
    root = _accounts_root(_home)
    _codex_login(root / "a", "me@x.com", "ws-1")
    _codex_login(root / "b", "me@x.com", "ws-1")
    assert ph.same_account_as(ap.get_profile("b")) == ["A"]
    _codex_login(root / "b", "me@x.com", "ws-2")
    assert ph.same_account_as(ap.get_profile("b")) == []


def test_home_status_carries_the_readout_and_a_keychain_sign_in(_home, monkeypatch):
    _add(dict(id="work", label="Work", kind="account", provider="claude"))
    d = _accounts_root(_home) / "work"
    _claude_login(d, "you@company.com", "u-1")
    os.unlink(d / ".credentials.json")  # the Keychain holds it on a Mac
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: spec.provider == "claude")
    st = ph.home_status(ap.get_profile("work"))
    assert st["identity"] == {"email": "you@company.com", "plan": ""}
    assert st["same_account_as"] == []
    assert st["signed_in"] is True


def test_the_accounts_route_never_returns_a_token(_home, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server

    _add(dict(id="work", label="Work", kind="account", provider="claude"))
    _claude_login(_accounts_root(_home) / "work", "you@company.com", "u-1")
    r = TestClient(server.app).get("/api/connections/accounts")
    body = r.json()["profiles"]["work"]
    assert body["identity"] == {"email": "you@company.com", "plan": "Team plan"}
    assert TOKEN not in r.text


# --------------------------------------------------------------------------- #
# the busy check sees a sign-in
# --------------------------------------------------------------------------- #
def test_an_open_sign_in_keeps_its_new_account(_home, monkeypatch):
    """Any open sign-in window stops the delete. The history merge asks the
    finer check (test_share_history.py: a window left on its shell holds
    nothing)."""
    _prof, d, _ = _made_account(_home)
    monkeypatch.setattr(ph, "_signin_source", lambda pid: pid == "work")
    res = ph.discard_new_account("work")
    assert res == {"discarded": False, "reason": "a sign-in for it is open"}
    assert d.exists()


def test_the_sign_in_check_asks_the_login_terminal(_home, monkeypatch):
    from backend.web.core import provider_login

    _add(dict(id="work", kind="account", provider="codex"))
    seen = []
    monkeypatch.setattr(
        provider_login,
        "login_session_live",
        lambda name, pid: seen.append((name, pid)) or True,
    )
    assert ph._signing_in("work") is True
    assert seen == [("codex", "work")]
    assert ph._signing_in("nobody") is False


def test_login_session_live_reads_a_plain_pty(monkeypatch):
    from backend.web.core import provider_login, pty_run

    runs = {
        provider_login.login_session_name("claude", "work"): types.SimpleNamespace(
            alive=lambda: True
        )
    }
    monkeypatch.setattr(pty_run, "get", lambda name: runs.get(name))
    monkeypatch.setattr(provider_login, "_have_tmux", lambda: False)
    assert provider_login.login_session_live("claude", "work") is True
    assert provider_login.login_session_live("claude", "home") is False


# --------------------------------------------------------------------------- #
# Copy sign-in link
# --------------------------------------------------------------------------- #
def test_the_sign_in_link_is_read_from_a_plain_pty(monkeypatch):
    from backend.web.core import provider_login, pty_run

    url = "https://auth.example.com/oauth/authorize?client_id=c&state=s"
    raw = (
        "\x1b[2mBrowser didn't open? Use this link:\x1b[0m\r\n"
        "\x1b]8;;" + url + "\x07\x1b[4m" + url + "\x1b[0m\x1b]8;;\x07\r\n"
    ).encode()
    run = types.SimpleNamespace(_backlog=bytearray(raw), alive=lambda: True)
    monkeypatch.setattr(pty_run, "get", lambda name: run)
    assert provider_login.login_link("claude", "work") == url


def test_the_sign_in_link_joins_the_lines_tmux_wrapped(monkeypatch):
    from backend.web.core import provider_login, pty_run

    monkeypatch.setattr(pty_run, "get", lambda name: None)
    monkeypatch.setattr(provider_login, "_have_tmux", lambda: True)
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        out = b"Sign in here:\nhttps://auth.example.com/a?x=1&y=2\n[mindflock] login\n"
        return types.SimpleNamespace(returncode=0, stdout=out)

    monkeypatch.setattr(provider_login.mux, "run", run)
    assert (
        provider_login.login_link("codex", "w") == "https://auth.example.com/a?x=1&y=2"
    )
    assert "-J" in calls[0]  # wrapped lines come back joined


def test_no_link_before_the_cli_shows_one(monkeypatch):
    from backend.web.core import provider_login, pty_run

    monkeypatch.setattr(pty_run, "get", lambda name: None)
    monkeypatch.setattr(provider_login, "_have_tmux", lambda: False)
    assert provider_login.login_link("claude", "work") == ""


# --------------------------------------------------------------------------- #
# an abandoned sign-in leaves nothing behind
# --------------------------------------------------------------------------- #
def _made_account(home, pid="work", provider="claude"):
    _add(dict(id=pid, label=pid.title(), kind="account", provider=provider))
    prof = ap.get_profile(pid)
    d = _accounts_root(home) / pid
    d.mkdir(parents=True)
    # What provisioning puts there: links to the real home and a state file.
    real_skills = home / ".claude" / "skills"
    _w(real_skills / "deploy" / "SKILL.md", "x")
    os.symlink(real_skills, d / "skills")
    _w(d / ph.STATE_NAME, {})
    return prof, d, real_skills


def test_an_unsigned_account_goes_with_its_folder(_home):
    _prof, d, real_skills = _made_account(_home)
    res = ph.discard_new_account("work")
    assert res == {"discarded": True, "reason": ""}
    S.invalidate()
    assert ap.get_profile("work") is None
    assert not d.exists()
    assert (real_skills / "deploy" / "SKILL.md").read_text() == "x"  # link target kept


def test_a_signed_in_account_of_its_own_is_never_discarded(_home):
    _prof, d, _ = _made_account(_home)
    _claude_login(d, "you@company.com", "u-1")
    res = ph.discard_new_account("work")
    assert res["discarded"] is False and "account of its own" in res["reason"]
    S.invalidate()
    assert ap.get_profile("work") is not None
    assert (d / ".credentials.json").exists()


def test_a_duplicate_sign_in_is_discarded(_home):
    _add(dict(id="personal", label="Personal", kind="account", provider="claude"))
    _claude_login(_accounts_root(_home) / "personal", "me@x.com", "u-1")
    S.set_auth_profiles(
        [
            dict(id="personal", label="Personal", kind="account", provider="claude"),
            dict(id="work", label="Work", kind="account", provider="claude"),
        ]
    )
    S.invalidate()
    d = _accounts_root(_home) / "work"
    _claude_login(d, "me@x.com", "u-1")
    assert ph.discard_new_account("work")["discarded"] is True
    S.invalidate()
    assert [p.id for p in ap.load_profiles()] == ["personal"]
    assert not d.exists()
    assert (_accounts_root(_home) / "personal" / ".credentials.json").exists()


def test_a_folder_the_person_picked_is_never_deleted(_home, tmp_path):
    mine = tmp_path / "my-claude"
    mine.mkdir()
    _add(dict(id="work", kind="account", provider="claude", config_dir=str(mine)))
    res = ph.discard_new_account("work")
    assert res["discarded"] is False and "folder you picked" in res["reason"]
    assert mine.exists()


@pytest.mark.parametrize("why", ["signin", "session", "default"])
def test_a_busy_or_used_account_is_kept(_home, monkeypatch, why):
    _prof, d, _ = _made_account(_home)
    if why == "signin":
        monkeypatch.setattr(ph, "_signin_source", lambda pid: True)
    elif why == "session":
        monkeypatch.setattr(
            ph, "_session_source", lambda pid: [{"title": "fix-auth", "tmux": ""}]
        )
    else:
        S.update_settings(auth_profiles={"default_profile": "work"})
        S.invalidate()
    res = ph.discard_new_account("work")
    assert res["discarded"] is False and res["reason"]
    assert d.exists()


def test_an_account_with_conversations_of_its_own_is_kept(_home):
    _prof, d, _ = _made_account(_home)
    _w(d / "history.jsonl", "{}\n")
    res = ph.discard_new_account("work")
    assert res["discarded"] is False and "conversations" in res["reason"]
    assert (d / "history.jsonl").exists()


def test_login_close_discard_runs_the_cleanup(_home, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server
    from backend.web.core import provider_login

    killed = []
    monkeypatch.setattr(
        provider_login, "kill_login_session", lambda n, p="": killed.append((n, p))
    )
    _prof, d, _ = _made_account(_home)
    client = TestClient(server.app)
    r = client.post("/api/providers/claude/login-close?profile=work&discard=1")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "discarded": True, "reason": ""}
    assert killed == [("claude", "work")]
    assert not d.exists()
    # Without discard it only closes the terminal.
    r = client.post("/api/providers/claude/login-close?profile=x")
    assert r.json() == {"ok": True}


def test_the_link_route_answers_the_owner(_home, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server
    from backend.web.core import provider_login

    monkeypatch.setattr(
        provider_login, "login_link", lambda n, p="": "https://a.example/x?n=" + n + p
    )
    r = TestClient(server.app).get("/api/providers/claude/login-link?profile=work")
    assert r.json() == {"url": "https://a.example/x?n=claudework"}


# --------------------------------------------------------------------------- #
# mindflock accounts login
# --------------------------------------------------------------------------- #
def _login_args(pid):
    return types.SimpleNamespace(id=pid, host=None, port=None)


def test_cli_login_provisions_then_reads_back_who_signed_in(_home, monkeypatch, capsys):
    from backend import cli

    _add(dict(id="work", label="Work", kind="account", provider="claude"))
    order = []
    monkeypatch.setattr(
        ph, "ensure", lambda p, **kw: order.append("ensure") or {"ok": True}
    )
    d = _accounts_root(_home) / "work"

    def run(cmd, shell, env):
        order.append(("run", cmd, env.get("CLAUDE_CONFIG_DIR")))
        _claude_login(d, "you@company.com", "u-1")
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli._cmd_accounts_login(_login_args("work")) == 0
    assert order[0] == "ensure"
    assert order[1] == ("run", "claude", str(d))
    out = capsys.readouterr().out
    assert "Signed in as you@company.com · Team plan" in out
    assert TOKEN not in out


def test_cli_login_uses_the_staged_codex_relogin(_home, monkeypatch):
    from backend import cli

    _add(dict(id="w", kind="account", provider="codex"))
    d = _accounts_root(_home) / "w"
    _codex_login(d, "me@x.com", "ws-1")  # already signed in: a re-login stages
    monkeypatch.setattr(ph, "ensure", lambda p, **kw: {"ok": True})
    ran = []
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda cmd, shell, env: ran.append(cmd) or types.SimpleNamespace(returncode=0),
    )
    assert cli._cmd_accounts_login(_login_args("w")) == 0
    assert ph.STAGING_NAME in ran[0] and "mv -f" in ran[0]


def test_cli_login_refuses_a_second_sign_in_of_one_account(_home, monkeypatch, capsys):
    from backend import cli

    _add(
        dict(id="personal", label="Personal", kind="account", provider="claude"),
        dict(id="work", label="Work", kind="account", provider="claude"),
    )
    root = _accounts_root(_home)
    _claude_login(root / "personal", "me@x.com", "u-1")
    monkeypatch.setattr(ph, "ensure", lambda p, **kw: {"ok": True})

    def run(cmd, shell, env):
        _claude_login(root / "work", "me@x.com", "u-1")
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr(cli.subprocess, "run", run)
    assert cli._cmd_accounts_login(_login_args("work")) == 1
    out = capsys.readouterr().out
    assert "That's the same account as Personal, so it adds no room." in out
