"""Account pools and the limit-swap chooser (SPEC §13.2, ticket T-112).

A pool is one agent's accounts on this computer, in order
(:func:`backend.providers.auth_profiles.pool`); the chooser
(:func:`backend.providers.profile_home.limit_swap_target`) walks it from the
current account to the next one that can take a limited session, or says in
one sentence why none can.

Every test runs on a temp ``$HOME`` with temp account dirs and faked usage
readings: no real CLI runs, no real login is read, nothing signs in or out.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph

NOW = 1_000_000.0
FRESH = NOW - 60  # a reading taken a minute ago
STALE = NOW - 31 * 60  # older than the 30-minute window


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    # Logins in files (claude on Linux): a dir with no login file is signed out.
    monkeypatch.setattr(ph, "_keychain_login", lambda spec: False)
    S.invalidate()
    yield home
    S.invalidate()


@pytest.fixture()
def readings(monkeypatch):
    """``{profile_id: reading}``; a profile missing here has no reading."""
    table: dict = {}
    monkeypatch.setattr(ph, "_reading", lambda prov, pid: table.get(pid))
    return table


def _w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _login(d, token):
    _w(d / ".credentials.json", json.dumps({"claudeAiOauth": {"refreshToken": token}}))


def _accounts(tmp_path, *names, signed_in=None):
    """Claude account profiles labelled ``Personal``, ``Work`` …, each signed
    in with its own login unless left out of ``signed_in``."""
    signed_in = names if signed_in is None else signed_in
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
    for n in signed_in:
        _login(tmp_path / "acct" / n, "rt-" + n)
    return {n: tmp_path / "acct" / n for n in names}


def _spent(at=FRESH, end=None):
    r = {"percent_used": 100, "fetched_at": at}
    if end is not None:
        r["end"] = end
    return r


def _room(pct=40, at=FRESH):
    return {"percent_used": pct, "fetched_at": at}


def _swap(current, **kw):
    return ph.limit_swap_target("claude", current, now=kw.pop("now", NOW), **kw)


# --------------------------------------------------------------------------- #
# acceptance
# --------------------------------------------------------------------------- #
def test_personal_spent_and_work_left_out_continues_on_spare(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare")
    ap.set_pool("claude", {"left_out": ["work"]})
    readings["personal"] = _spent()
    t = _swap("personal")
    assert t["profile_id"] == "spare" and t["label"] == "Spare"
    assert t["reason"] == "" and t["skipped"] == {"work": "left_out"}


def test_every_account_spent_returns_none_with_the_reason(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare")
    for n in ("personal", "work", "spare"):
        readings[n] = _spent(end=NOW + 3600)
    readings["spare"]["end"] = NOW + 1200
    t = _swap("personal")
    assert t["profile_id"] is None
    assert t["reason"] == (
        "Every Claude account is at its limit: Personal, Work and Spare."
    )
    assert t["resets_at"] == NOW + 1200  # the soonest one back


# --------------------------------------------------------------------------- #
# each skip rule on its own: Work fails it, so the session has nowhere to go
# (pool of two) or goes on to Spare (pool of three)
# --------------------------------------------------------------------------- #
def test_left_out_is_skipped(tmp_path, readings):
    _accounts(tmp_path, "personal", "work")
    ap.set_pool("claude", {"left_out": ["work"]})
    t = _swap("personal")
    assert t["profile_id"] is None
    assert t["reason"] == "Your other accounts are left out of rotation."


def test_signed_out_is_skipped(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", signed_in=("personal",))
    t = _swap("personal")
    assert t["profile_id"] is None and t["skipped"] == {"work": "signed_out"}
    assert t["reason"] == "Work needs signing in again."


def test_same_login_is_skipped(tmp_path, readings):
    dirs = _accounts(tmp_path, "personal", "work")
    _login(dirs["work"], "rt-personal")  # Personal's login copied into Work
    t = _swap("personal")
    assert t["profile_id"] is None and t["skipped"] == {"work": "same_login"}
    assert t["reason"] == "Work is the same login as Personal, so it adds no room."


def test_cooling_is_skipped_until_its_reset(tmp_path, readings):
    _accounts(tmp_path, "personal", "work")
    assert ph.mark_cooling("claude", "work", resets_at=NOW + 600, now=NOW) == (
        NOW + 600
    )
    t = _swap("personal")
    assert t["profile_id"] is None and t["skipped"] == {"work": "limit"}
    assert t["reason"] == "Every Claude account is at its limit: Personal and Work."
    assert t["resets_at"] == NOW + 600
    assert _swap("personal", now=NOW + 599)["profile_id"] is None
    assert _swap("personal", now=NOW + 601)["profile_id"] == "work"


def test_cooling_with_no_reset_time_lasts_five_hours(tmp_path, readings):
    _accounts(tmp_path, "personal", "work")
    ph.mark_cooling("claude", "work", now=NOW)
    five_h = 5 * 3600
    assert _swap("personal", now=NOW + five_h - 1)["profile_id"] is None
    assert _swap("personal", now=NOW + five_h + 1)["profile_id"] == "work"
    ph.clear_cooling("claude", "work")
    assert ph.cooling_until("claude", "work", now=NOW) is None
    assert _swap("personal")["profile_id"] == "work"


def test_spent_reading_under_30_minutes_old_is_skipped(tmp_path, readings):
    _accounts(tmp_path, "personal", "work")
    readings["work"] = _spent(at=NOW - 29 * 60)
    t = _swap("personal")
    assert t["profile_id"] is None and t["skipped"] == {"work": "limit"}
    # Older than 30 minutes it says nothing: unknown, so eligible.
    readings["work"] = _spent(at=STALE)
    t = _swap("personal")
    assert t["profile_id"] == "work" and t["known_room"] is False


def test_kept_account_is_skipped_for_automatic_work_only(tmp_path, readings):
    _accounts(tmp_path, "personal", "work")
    ap.set_pool("claude", {"reserve_id": "work"})
    t = _swap("personal", automatic=True)
    assert t["profile_id"] is None and t["skipped"] == {"work": "kept"}
    assert t["reason"] == (
        "Work is kept for sessions you start, so automatic work does not use it."
    )
    t = _swap("personal", automatic=False)  # a session the person started
    assert t["profile_id"] == "work"


def test_unknown_state_is_eligible(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare")
    readings["spare"] = _room(10)
    t = _swap("personal")
    # Work has no reading at all and comes first in the order: it is taken,
    # ahead of Spare's known room.
    assert t["profile_id"] == "work" and t["known_room"] is False


def test_a_skipped_account_lets_the_walk_go_on(tmp_path, readings):
    dirs = _accounts(tmp_path, "personal", "work", "spare")
    _login(dirs["work"], "rt-personal")
    readings["spare"] = _room()
    t = _swap("personal")
    assert t["profile_id"] == "spare" and t["known_room"] is True
    assert t["skipped"] == {"work": "same_login"}


# --------------------------------------------------------------------------- #
# the walk and the reasons
# --------------------------------------------------------------------------- #
def test_the_walk_starts_after_the_current_account_and_wraps(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare")
    assert _swap("work")["profile_id"] == "spare"
    assert _swap("spare")["profile_id"] == "personal"
    ap.set_pool("claude", {"order": ["spare", "work", "personal"]})
    assert _swap("spare")["profile_id"] == "work"
    assert _swap("personal")["profile_id"] == "spare"


def test_the_default_account_is_the_current_one(tmp_path, readings, monkeypatch):
    _accounts(tmp_path, "personal", "work")
    S.update_settings(auth_profiles={"default_profile": "work"})
    assert _swap("")["profile_id"] == "personal"


def test_only_one_account(tmp_path, readings):
    _accounts(tmp_path, "personal")
    t = _swap("personal")
    assert t["profile_id"] is None
    assert t["reason"] == (
        "Only one Claude account here, so there's nothing to switch to. "
        "Add one in Accounts & limits."
    )


def test_mixed_causes_name_each_account(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare", signed_in=("personal", "work"))
    ap.set_pool("claude", {"left_out": ["work"]})
    t = _swap("personal")
    assert t["profile_id"] is None
    assert t["reason"] == (
        "Spare needs signing in again. Work is left out of rotation."
    )


def test_some_at_limit_is_not_every(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare", signed_in=("personal", "work"))
    readings["work"] = _spent()
    t = _swap("personal")
    assert t["reason"] == (
        "Personal and Work are at their limit. Spare needs signing in again."
    )


def test_a_broken_check_waits_on_the_current_account(tmp_path, readings, monkeypatch):
    _accounts(tmp_path, "personal", "work")

    def boom(*a, **k):
        raise OSError("disk")

    monkeypatch.setattr(ph, "login_fingerprint", boom)
    t = _swap("personal")
    assert t["profile_id"] is None
    assert t["reason"] == (
        "Couldn't check the other accounts, so this session waits on Personal."
    )


def test_an_agent_without_pools(tmp_path, readings):
    t = ph.limit_swap_target("aider", "", now=NOW)
    assert t["profile_id"] is None and t["reason"]


def test_spread_evenly_takes_the_most_room(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare", "extra")
    ap.set_pool("claude", {"policy": "spread", "reserve_id": ""})
    readings.update(personal=_spent(), work=_room(70), spare=_room(20))
    assert _swap("personal")["profile_id"] == "spare"
    readings["spare"] = _spent()
    assert _swap("personal")["profile_id"] == "work"  # known room beats unknown
    readings["work"] = _spent()
    assert _swap("personal")["profile_id"] == "extra"


# --------------------------------------------------------------------------- #
# the agent's own login
# --------------------------------------------------------------------------- #
def test_own_login_joins_the_pool_when_signed_in(tmp_path, _home, readings):
    _accounts(tmp_path, "work", "spare")
    assert ap.pool("claude")["order"] == ["work", "spare"]
    _login(_home / ".claude", "rt-own")
    assert ap.pool("claude")["order"] == ["default", "work", "spare"]
    assert ap.pool("claude")["labels"]["default"] == "your own login"
    t = _swap("spare")
    assert t["profile_id"] == "default"
    readings[""] = _spent()  # the own login's reading is keyed ""
    readings["work"] = _spent()
    t = _swap("spare")
    assert t["reason"] == (
        "Every Claude account is at its limit: Spare, your own login and Work."
    )


def test_a_signed_out_own_login_the_person_placed_stays(tmp_path, readings):
    _accounts(tmp_path, "work")
    ap.set_pool("claude", {"order": ["work", "default"]})
    t = _swap("work")
    assert t["profile_id"] is None
    assert t["reason"] == "Your own login needs signing in again."


# --------------------------------------------------------------------------- #
# the pool model
# --------------------------------------------------------------------------- #
def test_pool_defaults(tmp_path):
    _accounts(tmp_path, "personal", "work")
    p = ap.pool("claude")
    assert p == {
        "agent": "claude",
        "order": ["personal", "work"],
        "labels": {"personal": "Personal", "work": "Work"},
        "policy": "in_order",
        "reserve_id": "",
        "reserve_default": True,
        "early_pct": 90,
        "on_limit": "switch",
        "on_limit_default": True,
        "all_out": "wait",
        "left_out": [],
        "share_history": True,
        "share_history_state": "on",
        "share_history_line": (
            "Accounts in a pool share conversation history on this computer"
        ),
    }
    assert ap.pool("aider") is None
    assert set(ap.pools()) == {"claude", "codex"}


def test_a_pool_of_three_keeps_its_last_account_by_default(tmp_path, readings):
    _accounts(tmp_path, "personal", "work", "spare")
    assert ap.pool("claude")["reserve_id"] == "spare"
    readings.update(personal=_spent(), work=_spent())
    assert _swap("personal", automatic=True)["profile_id"] is None
    assert _swap("personal")["profile_id"] == "spare"
    ap.set_pool("claude", {"reserve_id": ""})  # keep none
    p = ap.pool("claude")
    assert p["reserve_id"] == "" and p["reserve_default"] is False
    assert _swap("personal", automatic=True)["profile_id"] == "spare"
    ap.set_pool("claude", {"reserve_id": None})  # back to the default
    assert ap.pool("claude")["reserve_id"] == "spare"


def test_set_pool_saves_and_keeps_other_fields(tmp_path):
    _accounts(tmp_path, "personal", "work", "spare")
    ap.set_pool("claude", {"order": ["spare", "personal", "work"], "early_pct": 85})
    p = ap.set_pool("claude", {"on_limit": "ask", "all_out": "offer"})
    assert p["order"] == ["spare", "personal", "work"] and p["early_pct"] == 85
    assert p["on_limit"] == "ask" and p["all_out"] == "offer"
    S.invalidate()
    stored = S.load_settings().auth_profiles.pools["claude"]
    assert stored.order == ["spare", "personal", "work"]
    assert stored.on_limit == "ask" and stored.early_pct == 85
    # Saving the profiles list keeps the pools.
    S.set_auth_profiles([p.to_dict() for p in S.load_settings().auth_profiles.profiles])
    assert ap.pool("claude")["order"] == ["spare", "personal", "work"]


def test_new_accounts_join_the_end_and_removed_ones_drop_out(tmp_path):
    _accounts(tmp_path, "personal", "work")
    ap.set_pool("claude", {"order": ["work", "personal"], "left_out": ["personal"]})
    _accounts(tmp_path, "work", "spare")  # personal removed, spare added
    p = ap.pool("claude")
    assert p["order"] == ["work", "spare"] and p["left_out"] == []


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"order": ["work", "nobody"]}, "no claude account named nobody"),
        ({"order": ["work", "work"]}, "order names an account twice"),
        ({"left_out": "work"}, "left_out must be a list of account ids"),
        ({"policy": "random"}, "policy must be one of in_order, spread"),
        ({"on_limit": "panic"}, "on_limit must be one of switch, ask, wait"),
        ({"all_out": "cry"}, "all_out must be one of wait, offer"),
        ({"early_pct": 0}, "early_pct must be a whole number from 1 to 100"),
        ({"early_pct": True}, "early_pct must be a whole number from 1 to 100"),
        ({"reserve_id": "nobody"}, "no claude account named nobody"),
        ({"colour": "red"}, "unknown pool field: colour"),
    ],
)
def test_set_pool_refuses_bad_values(tmp_path, changes, message):
    _accounts(tmp_path, "personal", "work")
    before = S.load_settings().auth_profiles.to_dict().get("pools")
    with pytest.raises(ValueError) as err:
        ap.set_pool("claude", changes)
    assert str(err.value) == message
    S.invalidate()
    assert S.load_settings().auth_profiles.to_dict().get("pools") == before


def test_set_pool_refuses_an_agent_without_pools():
    with pytest.raises(ValueError, match="aider has no account pool"):
        ap.set_pool("aider", {"policy": "spread"})


def test_on_limit_follows_the_old_hidden_option_until_chosen(tmp_path):
    _accounts(tmp_path, "personal", "work")
    assert ap.pool("claude")["on_limit"] == "switch"  # a new pool
    ph.set_limit_swap_mode("off")
    assert ap.pool("claude")["on_limit"] == "wait"
    # Never switching by itself: in 0.24 the option did nothing.
    ph.set_limit_swap_mode("auto")
    assert ap.pool("claude")["on_limit"] == "ask"
    ph.set_limit_swap_mode("ask")
    assert ap.pool("claude")["on_limit"] == "ask"
    assert _swap("personal")["on_limit"] == "ask"
    ap.set_pool("claude", {"on_limit": "wait"})
    assert ap.pool("claude")["on_limit"] == "wait"


def test_a_hand_edited_pool_is_read_tolerantly(tmp_path):
    _accounts(tmp_path, "personal", "work")
    S.update_settings(
        auth_profiles={
            "pools": {
                "claude": {
                    "order": ["work", 7, "ghost"],
                    "policy": "sideways",
                    "early_pct": "lots",
                    "all_out": "x",
                }
            }
        }
    )
    p = ap.pool("claude")
    assert p["order"] == ["work", "personal"] and p["policy"] == "in_order"
    assert p["early_pct"] == 90 and p["all_out"] == "wait"


def test_cooling_marks_expire_on_write(tmp_path):
    ph.mark_cooling("claude", "work", resets_at=NOW + 10, now=NOW)
    ph.mark_cooling("claude", "", now=NOW + 20)  # the own login
    doc = json.loads((tmp_path / "opts.json").read_text())
    assert set(doc["cooling"]["claude"]) == {"default"}
    assert ph.cooling_until("claude", "default", now=NOW + 21) == NOW + 20 + 5 * 3600


# --------------------------------------------------------------------------- #
# the API
# --------------------------------------------------------------------------- #
def test_pools_api(tmp_path, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from backend.web import server

    _accounts(tmp_path, "personal", "work", "spare")
    client = TestClient(server.app)
    r = client.get("/api/settings/auth-profiles/pools")
    assert r.status_code == 200
    claude = r.json()["pools"]["claude"]
    assert claude["order"] == ["personal", "work", "spare"]
    assert claude["reserve_id"] == "spare"

    r = client.put(
        "/api/settings/auth-profiles/pools/claude",
        json={"left_out": ["work"], "order": ["work", "spare", "personal"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["pool"]["left_out"] == ["work"]
    got = client.get("/api/settings/auth-profiles/pools").json()["pools"]["claude"]
    assert got["order"] == ["work", "spare", "personal"]

    r = client.put("/api/settings/auth-profiles/pools/claude", json={"policy": "x"})
    assert r.status_code == 400
    assert r.json()["error"] == "policy must be one of in_order, spread"
    r = client.put("/api/settings/auth-profiles/pools/aider", json={})
    assert r.status_code == 400

    # The generic settings save does not write pools around the validation.
    client.post(
        "/api/settings",
        json={"auth_profiles": {"pools": {"claude": {"policy": "x"}}}},
    )
    assert ap.pool("claude")["left_out"] == ["work"]
    assert S.load_settings().auth_profiles.pools["claude"].policy == "in_order"


# --------------------------------------------------------------------------- #
# on_limit's default: nobody gets automatic switching they did not choose
# (SPEC §14.3: Wait for reset for updaters until they add a second account;
# Switch and continue for new pools)
# --------------------------------------------------------------------------- #
def _updater(tmp_path, *names, pools=None):
    """settings.json as an install from before this version left it: the
    accounts are there, the pools hold no stamp (written straight to disk,
    not through :func:`S.set_auth_profiles`)."""
    group = {
        "profiles": [
            dict(
                id=n,
                label=n.capitalize(),
                kind="account",
                provider="claude",
                config_dir=str(tmp_path / "acct" / n),
            )
            for n in names
        ]
    }
    if pools:
        group["pools"] = pools
    path = S.settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"auth_profiles": group}))
    S.invalidate()
    for n in names:
        _login(tmp_path / "acct" / n, "rt-" + n)


def _stored(agent="claude"):
    S.invalidate()
    return S.load_settings().auth_profiles.to_dict().get("pools", {}).get(agent, {})


def test_an_updaters_pool_of_two_waits_by_default(tmp_path):
    _updater(tmp_path, "personal", "work")
    p = ap.pool("claude")
    assert p["order"] == ["personal", "work"]
    assert p["on_limit"] == "wait" and p["on_limit_default"] is True
    assert _swap("personal")["on_limit"] == "wait"
    assert ph.limit_swap_mode() == "off"  # the screen does not say "auto"


def test_an_updater_with_the_own_login_and_one_account_waits(tmp_path, _home):
    _login(_home / ".claude", "rt-own")
    _updater(tmp_path, "work")
    p = ap.pool("claude")
    assert p["order"] == ["default", "work"]
    assert p["on_limit"] == "wait" and p["on_limit_default"] is True


@pytest.mark.parametrize("old, new", [("off", "wait"), ("ask", "ask"), ("auto", "ask")])
def test_the_old_option_still_maps_and_is_a_choice(tmp_path, old, new):
    _updater(tmp_path, "personal", "work")
    ph.set_limit_swap_mode(old)
    p = ap.pool("claude")
    assert p["on_limit"] == new and p["on_limit_default"] is False
    # On a new pool too (a new install's): the old option was the person's
    # choice. (Going down to one account no longer makes an updater's pool
    # new: its first save records that it existed.)
    S.settings_path().write_text("{}")
    S.invalidate()
    _accounts(tmp_path, "solo")
    _accounts(tmp_path, "solo", "second")
    assert _stored()["new_pool_on_limit"] == "switch"
    p = ap.pool("claude")
    assert p["on_limit"] == new and p["on_limit_default"] is False


def test_a_second_account_added_from_now_on_makes_a_new_pool_that_switches(tmp_path):
    _accounts(tmp_path, "personal")
    p = ap.pool("claude")
    assert p["order"] == ["personal"] and p["on_limit"] == "wait"
    assert _stored() == {}  # one account: nothing stamped, nothing changes
    _accounts(tmp_path, "personal", "work")
    assert _stored() == {"new_pool_on_limit": "switch"}
    p = ap.pool("claude")
    assert p["on_limit"] == "switch" and p["on_limit_default"] is True
    assert ph.limit_swap_mode() == "auto"


def test_one_account_beside_a_signed_in_own_login_is_a_new_pool(tmp_path, _home):
    _login(_home / ".claude", "rt-own")
    _accounts(tmp_path, "work")
    assert _stored() == {"new_pool_on_limit": "switch"}
    assert ap.pool("claude")["on_limit"] == "switch"


def test_a_third_account_does_not_flip_an_updaters_pool(tmp_path):
    _updater(tmp_path, "personal", "work")
    _accounts(tmp_path, "personal", "work", "spare")
    assert _stored() == {"new_pool_on_limit": "wait"}  # it existed: for good
    p = ap.pool("claude")
    assert p["order"] == ["personal", "work", "spare"]
    assert p["on_limit"] == "wait" and p["on_limit_default"] is True


def test_an_updaters_stored_pool_without_a_stamp_is_not_flipped_either(tmp_path):
    # An updater who had already reordered: a pool is stored, with no stamp.
    _updater(tmp_path, "personal", "work", pools={"claude": {"order": ["work"]}})
    _accounts(tmp_path, "personal", "work", "spare")
    assert _stored() == {"order": ["work"], "new_pool_on_limit": "wait"}
    assert ap.pool("claude")["on_limit"] == "wait"


def test_an_explicit_choice_survives_everything(tmp_path):
    _updater(tmp_path, "personal", "work")
    ap.set_pool("claude", {"on_limit": "switch"})  # the updater opts in
    _accounts(tmp_path, "personal", "work", "spare")
    ph.set_limit_swap_mode("off")  # the old option never overrides a choice
    assert _stored() == {"on_limit": "switch"}
    p = ap.pool("claude")
    assert p["on_limit"] == "switch" and p["on_limit_default"] is False


def test_a_new_pools_choice_survives_removing_and_adding(tmp_path):
    _accounts(tmp_path, "a")
    _accounts(tmp_path, "a", "b")
    ap.set_pool("claude", {"on_limit": "wait"})
    _accounts(tmp_path, "a")
    _accounts(tmp_path, "a", "b", "c")
    assert _stored()["on_limit"] == "wait"
    assert ap.pool("claude")["on_limit"] == "wait"
    # Other pool edits keep the choice and the stamp.
    ap.set_pool("claude", {"early_pct": 80})
    assert _stored() == {
        "on_limit": "wait",
        "new_pool_on_limit": "switch",
        "early_pct": 80,
    }


def test_the_default_survives_a_restart(tmp_path):
    _accounts(tmp_path, "new")
    _accounts(tmp_path, "new", "two")  # a second account: a new pool now
    stored = S.settings_path().read_text()
    S.invalidate()  # a restart reads only settings.json
    assert "new_pool_on_limit" in stored
    assert ap.pool("claude")["on_limit"] == "switch"
    # Saving the same list again (a rename of a label, say) stamps nothing new.
    S.set_auth_profiles([p.to_dict() for p in S.load_settings().auth_profiles.profiles])
    assert _stored() == {"new_pool_on_limit": "switch"}
    # And an updater's pool stays waiting across restarts: nothing was stored.
    _updater(tmp_path, "personal", "work")
    S.invalidate()
    assert ap.pool("claude")["on_limit"] == "wait"


def test_an_updater_who_removes_and_adds_back_an_account_still_waits(tmp_path, _home):
    """Review finding 6: own login + one account, nothing stored. Saving
    without the account and then with it again made a "new" pool."""
    _login(_home / ".claude", "rt-own")
    _updater(tmp_path, "work")
    _accounts(tmp_path)  # every account removed
    assert _stored() == {"new_pool_on_limit": "wait"}
    _accounts(tmp_path, "work")  # and added back
    _accounts(tmp_path, "work", "spare")
    assert _stored() == {"new_pool_on_limit": "wait"}
    p = ap.pool("claude")
    assert p["on_limit"] == "wait" and p["on_limit_default"] is True


def test_an_updater_whose_own_login_check_misses_still_waits(tmp_path, _home):
    """The own login lives where the credential check can't see it, but the
    CLI's own home is there: a third account is not a new pool."""
    (_home / ".claude").mkdir()  # used here, no credential file
    _updater(tmp_path, "work")
    _accounts(tmp_path, "work", "spare")
    assert _stored() == {"new_pool_on_limit": "wait"}
    assert ap.pool("claude")["on_limit"] == "wait"


def test_a_new_install_with_the_cli_home_gets_switch_on_its_first_account(
    tmp_path, _home
):
    (_home / ".claude").mkdir()  # the CLI ran once, never signed in
    _accounts(tmp_path, "personal")
    assert _stored() == {"new_pool_on_limit": "switch"}
    _accounts(tmp_path, "personal", "work")
    assert _stored() == {"new_pool_on_limit": "switch"}
    assert ap.pool("claude")["on_limit"] == "switch"


def test_a_save_of_another_agent_records_an_updaters_pool_too(tmp_path):
    _updater(tmp_path, "personal", "work")
    S.set_auth_profiles(
        [p.to_dict() for p in S.load_settings().auth_profiles.profiles]
        + [dict(id="cx", label="Cx", kind="account", provider="codex")]
    )
    assert _stored() == {"new_pool_on_limit": "wait"}
    assert "new_pool_on_limit" not in _stored("codex")  # one account: no pool
