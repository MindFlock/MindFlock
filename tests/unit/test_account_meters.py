"""Usage per account (SPEC §13.2, §5.5.1, ticket T-115).

Each pooled account has its own 5-hour and week meter: Claude from the
statusline feed and an on-demand read with that account's own token, Codex
from the newest rollout in its own ``CODEX_HOME``. ``/api/usage`` serves them
per pool and per account.

The hard rule under test: reading usage never renews, refreshes or rewrites a
login. Every test runs on a temp ``$HOME`` with temp account dirs; the HTTP
call is stubbed at ``claude_usage_api._urlopen`` (a stub that records the token
it was sent, or fails the test if it is called at all). No real network, no
real ``~/.claude``, ``~/.codex`` or ``~/.mindflock``.
"""

from __future__ import annotations

import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.providers import claude_signals as cs
from backend.providers import claude_usage_api as api
from backend.providers import codex_usage_api as cx
from backend.providers import profile_home as ph

OLD_MTIME = 1_600_000_000  # a fixed past mtime, so "unchanged" is provable


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(tmp_path / "markers"))
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: False)
    monkeypatch.setattr(api.sys, "platform", "linux")
    monkeypatch.setattr(api, "_SHARED", None)
    monkeypatch.setattr(api, "_ACCOUNTS", {})
    monkeypatch.setattr(api, "_ACCOUNT_DIRS", {})
    monkeypatch.setattr(api, "_fold_at", 0.0)
    monkeypatch.setattr(cx, "_acct_cache", {})
    S.invalidate()
    yield home
    S.invalidate()


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def _login(d, token, expires_in=3600.0):
    """A Claude login file in ``d`` with access token ``token``, pinned to an
    old mtime. Returns its path."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / ".credentials.json"
    p.write_text(
        json.dumps(
            {
                "claudeAiOauth": {
                    "accessToken": token,
                    "refreshToken": "rt-" + token,
                    "expiresAt": int((time.time() + expires_in) * 1000),
                    "scopes": ["user:inference"],
                }
            }
        )
    )
    os.utime(p, (OLD_MTIME, OLD_MTIME))
    return p


def _snapshot(p):
    st = os.stat(p)
    return p.read_bytes(), st.st_mtime_ns, sorted(os.listdir(p.parent))


def _payload(five, week):
    return {
        "five_hour": {"utilization": five, "resets_at": "2099-01-01T15:40:00+00:00"},
        "seven_day": {"utilization": week, "resets_at": "2099-01-05T00:00:00+00:00"},
    }


class _Endpoint:
    """Stands in for ``urlopen``: answers per bearer token, records each."""

    def __init__(self, answers):
        self.answers = answers
        self.tokens = []

    def __call__(self, req, timeout=None):
        tok = req.get_header("Authorization").split(" ", 1)[1]
        self.tokens.append(tok)
        doc = self.answers[tok]

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps(doc).encode()

        return _Resp()


def _no_network(*a, **k):
    raise AssertionError("usage read went over the network")


def _claude_accounts(tmp_path, *names):
    S.set_auth_profiles(
        [
            dict(
                id=n,
                label=n.capitalize(),
                kind="account",
                provider="claude",
                config_dir=str(tmp_path / "acct" / n),
            )
            for n in names
        ]
    )
    return {n: tmp_path / "acct" / n for n in names}


# --------------------------------------------------------------------------- #
# Claude: the own-token read never touches the login
# --------------------------------------------------------------------------- #
def test_own_token_read_uses_that_accounts_token_and_leaves_its_login_alone(
    tmp_path, monkeypatch
):
    d = tmp_path / "acct" / "work"
    cred = _login(d, "tok-work")
    before = _snapshot(cred)
    ep = _Endpoint({"tok-work": _payload(72, 41)})
    monkeypatch.setattr(api, "_urlopen", ep)

    r = api.account_reading("work", str(d), fetch=True)

    assert ep.tokens == ["tok-work"]
    assert r["session"]["percent_used"] == 72
    assert r["weekly"]["percent_used"] == 41
    assert r["source"] == "oauth"
    # The login file: same bytes, same mtime, nothing added beside it.
    assert _snapshot(cred) == before


def test_token_expiring_within_ten_minutes_is_skipped(tmp_path, monkeypatch):
    d = tmp_path / "acct" / "work"
    cred = _login(d, "tok-work", expires_in=9 * 60)
    before = _snapshot(cred)
    monkeypatch.setattr(api, "_urlopen", _no_network)

    assert api.account_token(str(d)) == (None, "expiring")
    assert api.account_reading("work", str(d), fetch=True) is None
    assert _snapshot(cred) == before


def test_token_with_more_than_ten_minutes_left_is_read(tmp_path, monkeypatch):
    d = tmp_path / "acct" / "work"
    _login(d, "tok-work", expires_in=11 * 60)
    ep = _Endpoint({"tok-work": _payload(10, 5)})
    monkeypatch.setattr(api, "_urlopen", ep)
    assert api.account_reading("work", str(d), fetch=True)["percent_used"] == 10
    assert ep.tokens == ["tok-work"]


def test_expired_and_missing_logins_are_never_sent(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_urlopen", _no_network)
    gone = tmp_path / "acct" / "gone"
    _login(gone, "tok-gone", expires_in=-60)
    assert api.account_token(str(gone)) == (None, "expiring")
    assert api.account_token(str(tmp_path / "acct" / "nobody")) == (None, "signed_out")
    assert api.account_reading("gone", str(gone), fetch=True) is None
    assert api.account_reading("nobody", str(tmp_path / "x"), fetch=True) is None


def test_own_login_meter_skips_a_token_about_to_expire(tmp_path, monkeypatch):
    cfg = tmp_path / "home" / ".claude"
    cred = _login(cfg, "tok-own", expires_in=5 * 60)
    before = _snapshot(cred)
    monkeypatch.setattr(api, "_urlopen", _no_network)
    assert api._token() is None
    assert api.live_usage() is None
    assert _snapshot(cred) == before


def test_no_refresh_endpoint_is_ever_called(tmp_path, monkeypatch):
    """Only the usage endpoint is asked, and only with GET."""
    d = tmp_path / "acct" / "work"
    _login(d, "tok-work")
    seen = []

    def _urlopen(req, timeout=None):
        seen.append((req.get_method(), req.full_url, req.data))
        return _Endpoint({"tok-work": _payload(1, 1)})(req, timeout)

    monkeypatch.setattr(api, "_urlopen", _urlopen)
    api.account_reading("work", str(d), fetch=True)
    assert seen == [("GET", api._ENDPOINT, None)]


# --------------------------------------------------------------------------- #
# Claude: readings are kept for 30 minutes, per account
# --------------------------------------------------------------------------- #
def test_readings_are_kept_for_thirty_minutes_and_shared(tmp_path, monkeypatch):
    clock = [1_000_000.0]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    calls = []

    def _fetch(config_dir):
        calls.append(config_dir)
        return {"percent_used": 64.0, "session": {"percent_used": 64.0}}, 200, None

    monkeypatch.setattr(api, "_fetch_account_raw", _fetch)
    d = str(tmp_path / "acct" / "work")
    assert api.account_reading("work", d, fetch=True)["percent_used"] == 64
    assert calls == [d]

    # Another process (fresh module state) reads the kept file, no fetch.
    monkeypatch.setattr(api, "_ACCOUNTS", {})
    clock[0] += 29 * 60
    r = api.account_reading("work", d)
    assert r["percent_used"] == 64 and r["stale"] is True
    # The pool's chooser sees it through the provider's account_usage.
    assert cs.account_usage("work")["percent_used"] == 64
    assert calls == [d]

    clock[0] += 2 * 60  # 31 minutes old: dropped
    assert api.account_reading("work", d) is None
    assert cs.account_usage("work") is None
    assert calls == [d]


def test_one_read_per_account_per_minute(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        api,
        "_fetch_account_raw",
        lambda d: (calls.append(d) or ({"percent_used": 3.0}, 200, None)),
    )
    a, b = str(tmp_path / "a"), str(tmp_path / "b")
    api.account_reading("a", a, fetch=True)
    api.account_reading("a", a, fetch=True)
    api.account_reading("b", b, fetch=True)
    assert calls == [a, b]


def test_statusline_report_is_kept_per_account(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "_urlopen", _no_network)
    markers = tmp_path / "markers"
    markers.mkdir()
    now = time.time()
    (markers / ("mindflock_w" + cs.LIMITS_SUFFIX)).write_text(
        json.dumps(
            {
                "ts": now - 10,
                "profile": "work",
                "config_dir": "",
                "rate_limits": {
                    "five_hour": {"used_percentage": 81, "resets_at": now + 3600},
                    "seven_day": {"used_percentage": 30, "resets_at": now + 86400},
                },
            }
        )
    )
    r = api.account_reading("work", str(tmp_path / "acct" / "work"))
    assert r["source"] == "statusline"
    assert r["session"]["percent_used"] == 81 and r["weekly"]["percent_used"] == 30
    assert api.account_reading("spare", str(tmp_path / "acct" / "spare")) is None
    # Kept: the drop going away does not lose the reading.
    (markers / ("mindflock_w" + cs.LIMITS_SUFFIX)).unlink()
    assert api.account_reading("work")["percent_used"] == 81


# --------------------------------------------------------------------------- #
# Codex: the newest rollout per CODEX_HOME
# --------------------------------------------------------------------------- #
def _rollout(home, name, rl, ts="2026-01-01T10:00:00Z"):
    p = home / "sessions" / "2026" / "12" / "24" / ("rollout-%s.jsonl" % name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(
            {
                "type": "event_msg",
                "timestamp": ts,
                "payload": {"type": "token_count", "rate_limits": rl},
            }
        )
        + "\n"
    )
    return p


def test_codex_reads_each_accounts_own_home(tmp_path, monkeypatch):
    own = tmp_path / "home" / ".codex"
    work = tmp_path / "acct" / "cx-work"
    future = time.time() + 3600
    _rollout(
        own,
        "a",
        {
            "primary": {"used_percent": 12, "window_minutes": 300, "resets_at": future},
            "secondary": {"used_percent": 4, "window_minutes": 10080},
        },
    )
    _rollout(
        work,
        "b",
        {
            "primary": {"used_percent": 88, "window_minutes": 300, "resets_at": future},
            "secondary": {"used_percent": 51, "window_minutes": 10080},
            "plan_type": "plus",
        },
    )
    S.set_auth_profiles(
        [
            dict(
                id="cx-work",
                label="Work",
                kind="account",
                provider="codex",
                config_dir=str(work),
            )
        ]
    )
    mine = cx.account_usage("")
    theirs = cx.account_usage("cx-work")
    assert mine["session"]["percent_used"] == 12 and mine["weekly"]["percent_used"] == 4
    assert theirs["session"]["percent_used"] == 88
    assert theirs["weekly"]["percent_used"] == 51 and theirs["plan"] == "plus"
    assert (
        theirs["source"] == "rollout" and theirs["stale"] is True
    )  # recorded 2026-01-01
    assert cx.account_usage("nobody") is None


def test_codex_newest_rollout_wins_and_a_passed_reset_is_a_fresh_window(tmp_path):
    home = tmp_path / "h"
    old = _rollout(home, "old", {"primary": {"used_percent": 99}})
    os.utime(old, (OLD_MTIME, OLD_MTIME))
    _rollout(
        home,
        "new",
        {
            "primary": {"used_percent": 100, "resets_at": time.time() - 5},
            "secondary": {"used_percent": 20},
        },
    )
    r = cx.account_usage(home=home)
    assert r["session"] == {} and "percent_used" not in r
    assert r["weekly"]["percent_used"] == 20


def test_the_pool_chooser_sees_a_codex_accounts_reading(tmp_path):
    """CodexProvider.account_usage feeds the chooser: Work's rollout says it
    is spent, so a session limited on the own login continues on Spare
    (without the reading Work, unknown, would be taken)."""
    from datetime import datetime, timezone

    from backend.providers import resolve

    own = tmp_path / "home" / ".codex"
    work = tmp_path / "acct" / "cx-work"
    spare = tmp_path / "acct" / "cx-spare"
    for d in (own, work, spare):
        d.mkdir(parents=True, exist_ok=True)
        (d / "auth.json").write_text(
            json.dumps({"tokens": {"refresh_token": "rt-" + d.name}})
        )
    fresh = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    future = time.time() + 3600
    _rollout(
        work,
        "w",
        {"primary": {"used_percent": 100, "window_minutes": 300, "resets_at": future}},
        ts=fresh,
    )
    S.set_auth_profiles(
        [
            dict(id=n, label=lbl, kind="account", provider="codex", config_dir=str(d))
            for n, lbl, d in (("cx-work", "Work", work), ("cx-spare", "Spare", spare))
        ]
    )
    reading = resolve("codex").account_usage("cx-work")
    assert reading["percent_used"] == 100 and reading["source"] == "rollout"
    assert resolve("codex").account_usage("cx-spare") is None

    got = ph.limit_swap_target("codex", "default")
    assert got["skipped"] == {"cx-work": "limit"}
    assert got["profile_id"] == "cx-spare" and got["label"] == "Spare"


# --------------------------------------------------------------------------- #
# /api/usage: per pool, per account
# --------------------------------------------------------------------------- #
def test_api_usage_serves_each_accounts_own_numbers(tmp_path, monkeypatch):
    from backend.web import server

    dirs = _claude_accounts(tmp_path, "personal", "work", "spare")
    creds = {n: _login(d, "tok-" + n) for n, d in dirs.items()}
    before = {n: _snapshot(p) for n, p in creds.items()}
    ep = _Endpoint(
        {
            "tok-personal": _payload(72, 41),
            "tok-work": _payload(15, 60),
            "tok-spare": _payload(0, 2),
        }
    )
    monkeypatch.setattr(api, "_urlopen", ep)
    client = TestClient(server.app)

    body = client.get("/api/usage?refresh=1").json()

    pool = body["pools"]["claude"]
    got = {
        a["label"]: (
            a["reading"]["session"]["percent_used"],
            a["reading"]["weekly"]["percent_used"],
        )
        for a in pool["accounts"]
    }
    assert got == {"Personal": (72, 41), "Work": (15, 60), "Spare": (0, 2)}
    assert [a["id"] for a in pool["accounts"]] == ["personal", "work", "spare"]
    assert [a["position"] for a in pool["accounts"]] == [1, 2, 3]
    assert pool["accounts"][2]["kept"] is True  # a pool of 3 keeps its last
    assert all(a["signed_in"] is True for a in pool["accounts"])
    assert pool["updated_at"] is not None
    assert sorted(ep.tokens) == ["tok-personal", "tok-spare", "tok-work"]
    # No account's login was touched by reading its usage.
    assert {n: _snapshot(p) for n, p in creds.items()} == before

    # The 60 s poll (no refresh) goes nowhere, and still has the readings.
    monkeypatch.setattr(api, "_urlopen", _no_network)
    again = client.get("/api/usage").json()["pools"]["claude"]["accounts"]
    assert [a["reading"]["percent_used"] for a in again] == [72, 15, 0]


def test_api_usage_says_why_an_account_has_no_reading(tmp_path, monkeypatch):
    from backend.web import server

    dirs = _claude_accounts(tmp_path, "personal", "work", "spare")
    _login(dirs["personal"], "tok-personal", expires_in=60)
    _login(dirs["work"], "tok-work")
    monkeypatch.setattr(api, "_urlopen", _Endpoint({"tok-work": {}}))
    accounts = (
        TestClient(server.app)
        .get("/api/usage?refresh=1")
        .json()["pools"]["claude"]["accounts"]
    )
    by = {a["id"]: a for a in accounts}
    assert by["personal"]["unread"] == "expiring" and by["personal"]["reading"] is None
    assert by["work"]["unread"] == "no_reading"
    assert by["spare"]["unread"] == "signed_out"
    assert by["spare"]["signed_in"] is False


# --------------------------------------------------------------------------- #
# Second read of 580, M3: with history shared every account's ``sessions`` is
# the same folder, so "the newest rollout there" is the pool's, not the
# account's. Only rollouts known to be the account's count; else unknown.
# --------------------------------------------------------------------------- #
T_WORK = "aaaaaaaa-0000-4000-8000-000000000001"
T_OTHER = "bbbbbbbb-0000-4000-8000-000000000002"


def _shared_codex_pool(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "threads"))
    own = tmp_path / "home" / ".codex"
    (own / "sessions").mkdir(parents=True)
    accts = {}
    for n in ("cx-work", "cx-spare"):
        d = tmp_path / "acct" / n
        d.mkdir(parents=True)
        (d / "auth.json").write_text(json.dumps({"tokens": {"refresh_token": n}}))
        os.symlink(own / "sessions", d / "sessions")  # what sharing makes
        accts[n] = d
    (own / "auth.json").write_text(json.dumps({"tokens": {"refresh_token": "own"}}))
    S.set_auth_profiles(
        [
            dict(id=n, label=n, kind="account", provider="codex", config_dir=str(d))
            for n, d in accts.items()
        ]
    )
    future = time.time() + 3600
    mine = _rollout(
        own,
        "2026-12-24T10-00-00-" + T_WORK,
        {"primary": {"used_percent": 88, "window_minutes": 300, "resets_at": future}},
    )
    os.utime(mine, (OLD_MTIME, OLD_MTIME))
    # The pool's newest rollout, written by an account nobody can name.
    _rollout(
        own,
        "2026-12-24T11-00-00-" + T_OTHER,
        {"primary": {"used_percent": 7, "window_minutes": 300, "resets_at": future}},
    )
    return own, accts


def test_with_history_shared_a_codex_account_reads_only_its_own_rollouts(
    tmp_path, monkeypatch
):
    from backend.providers import thread_markers as tm

    _shared_codex_pool(tmp_path, monkeypatch)
    tm.record("mindflock_w1", T_WORK, "cx-work")
    work = cx.account_usage("cx-work")
    assert work is not None and work["session"]["percent_used"] == 88
    # Nothing in the shared folder is known to be Spare's or the own login's:
    # unknown, never the pool's newest (7%) under their names.
    assert cx.account_usage("cx-spare") is None
    assert cx.account_usage("") is None


def test_a_conversation_two_accounts_ran_counts_for_neither(tmp_path, monkeypatch):
    from backend.providers import thread_markers as tm

    _shared_codex_pool(tmp_path, monkeypatch)
    tm.record("mindflock_w1", T_WORK, "cx-work")
    tm.record("mindflock_w2", T_WORK, "cx-spare")  # carried from Work to Spare
    assert cx.account_usage("cx-work") is None
    assert cx.account_usage("cx-spare") is None


def test_the_usage_view_says_a_shared_codex_account_is_unknown(tmp_path, monkeypatch):
    from backend.providers import thread_markers as tm
    from backend.web.core import usage_api

    _shared_codex_pool(tmp_path, monkeypatch)
    tm.record("mindflock_w1", T_WORK, "cx-work")
    pool = usage_api.account_pools()["codex"]
    by = {a["id"]: a for a in pool["accounts"]}
    assert by["cx-work"]["reading"]["percent_used"] == 88
    assert by["cx-spare"]["reading"] is None
    assert by["cx-spare"]["unread"] == "shared_history"
    assert by["default"]["unread"] == "shared_history"
    # The chooser treats an unknown account as one it may use.
    got = ph.limit_swap_target("codex", "cx-work")
    assert got["profile_id"] in ("cx-spare", "default")
