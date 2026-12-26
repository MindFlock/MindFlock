"""Settings › Notifications' matrix (SPEC §9.3, T-065): the 42 rules in 8
groups, a switch per group and channel (This computer, Phone), and a
person's saved rules keeping their exact effect.

Covers the group ids in ``addons/notify.py`` (``NOTIFY_GROUPS``), the
per-channel state on ``GET /api/notify/config``, ``POST
/api/notify/groups/<id>`` and the ``channel`` of ``POST
/api/notify/rules/<id>``, the phone push reading its own channel, and a
settings.json saved by 0.24.0 (tests/fixtures/settings-0.24-notifications.json,
with what each rule did under 0.24.0's own code).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from backend.config import settings as S
from backend.web import server
from backend.web.addons import notify

client = TestClient(server.app)
ROOT = Path(__file__).resolve().parents[2]
FIXTURE = json.loads(
    (ROOT / "tests/fixtures/settings-0.24-notifications.json").read_text()
)


@pytest.fixture(autouse=True)
def _isolate_store(isolate_settings_store):
    """Delegate to the shared settings-store isolation (tests/conftest.py)."""


@pytest.fixture()
def new_install():
    """This test's home is a new install (tests start as an update: see
    ``_carry_store`` in tests/conftest.py): the rules new in 1.0 read on."""
    from backend.web.core import carry

    carry.store_path().write_text('{"seed": "new", "seed_at": 1}\n')
    notify._UPDATED_HOME.clear()


def _config() -> dict:
    return client.get("/api/notify/config").json()


def _states(rules) -> dict:
    return {r["id"]: (r["enabled"], r["phone"]) for r in rules}


def _save_0_24():
    S.update_settings(notifications=FIXTURE["settings"]["notifications"])


# --------------------------------------------------------------------------- #
# The groups
# --------------------------------------------------------------------------- #
def test_eight_groups_in_the_specs_order_with_its_counts():
    # SPEC §9.3: Sessions 6 · Routes 2 · Pull requests 3 · Needs you 6 ·
    # Verify 7 · Usage & money 3 · Safety 5 · This computer 10 = 42.
    assert [(g["label"], len(g["rules"])) for g in notify.NOTIFY_GROUPS] == [
        ("Sessions", 6),
        ("Routes", 2),
        ("Pull requests", 3),
        ("Needs you", 6),
        ("Verify", 7),
        ("Usage & money", 3),
        ("Safety", 5),
        ("This computer", 10),
    ]


def test_every_rule_is_in_exactly_one_group():
    placed = [rid for g in notify.NOTIFY_GROUPS for rid in g["rules"]]
    assert len(placed) == len(set(placed))
    assert sorted(placed) == sorted(r["id"] for r in notify.NOTIFY_RULES)


def test_config_carries_groups_group_ids_defaults_and_both_channels(new_install):
    cfg = _config()
    assert cfg["groups"] == [
        {"id": g["id"], "label": g["label"]} for g in notify.NOTIFY_GROUPS
    ]
    for r in cfg["rules"]:
        assert r["group"] in {g["id"] for g in notify.NOTIFY_GROUPS}
        assert isinstance(r["phone"], bool) and isinstance(r["enabled"], bool)
        assert isinstance(r["default_on"], bool)
        # Fresh install: every rule sends to both channels as its default says.
        assert r["enabled"] is r["phone"] is r["default_on"], r["id"]
        assert "default_enabled" not in r and "was_opt_in" not in r


# --------------------------------------------------------------------------- #
# A 0.24 rules file keeps its exact effect
# --------------------------------------------------------------------------- #
def test_a_0_24_rules_file_has_its_exact_effect_on_both_channels():
    _save_0_24()
    want = FIXTURE["effect_0_24"]
    assert len(want) == 42
    got = _states(_config()["rules"])
    for rid, on in want.items():
        assert got[rid] == (on, on), rid
    # And what the server itself sends to the phone, and tells other senders.
    assert {r["id"] for r in notify._enabled_rules("phone")} == {
        rid for rid, on in want.items() if on
    }
    for rid, on in want.items():
        assert notify.rule_enabled(rid, "phone") is on, rid
        assert notify.rule_enabled(rid) is on, rid


def test_a_matrix_switch_on_a_0_24_file_changes_its_group_on_its_channel_only():
    _save_0_24()
    want = FIXTURE["effect_0_24"]
    prs = next(g for g in notify.NOTIFY_GROUPS if g["id"] == "prs")["rules"]

    r = client.post(
        "/api/notify/groups/prs", json={"channel": "phone", "enabled": False}
    )
    assert r.status_code == 200
    got = _states(r.json()["rules"])
    for rid, on in want.items():
        if rid in prs:
            assert got[rid] == (on, False), rid
        else:
            assert got[rid] == (on, on), rid

    r = client.post(
        "/api/notify/groups/prs", json={"channel": "phone", "enabled": True}
    )
    got = _states(r.json()["rules"])
    for rid, on in want.items():
        assert got[rid] == ((on, True) if rid in prs else (on, on)), rid
    # The rest of the file is untouched.
    S.invalidate()
    n = S.load_settings().notifications
    assert n.ntfy_enabled is True and n.ntfy_agent_words is False
    assert "quiet_while_viewing" in n.muted_rules


def test_a_rule_switch_without_a_channel_still_sets_both():
    _save_0_24()
    r = client.post("/api/notify/rules/pr_approved", json={"enabled": False})
    assert _states(r.json()["rules"])["pr_approved"] == (False, False)
    S.invalidate()
    n = S.load_settings().notifications
    # Saved exactly as 0.24 saved it: the id in muted_rules, no channel entry.
    assert "pr_approved" in n.muted_rules
    assert not [m for m in n.muted_rules if m.startswith("pr_approved@")]


# --------------------------------------------------------------------------- #
# One channel at a time
# --------------------------------------------------------------------------- #
def test_one_channel_off_is_a_channel_entry_and_all_off_is_a_plain_mute():
    r = client.post(
        "/api/notify/rules/needs_input", json={"channel": "phone", "enabled": False}
    )
    assert _states(r.json()["rules"])["needs_input"] == (True, False)
    S.invalidate()
    assert "needs_input@phone" in S.load_settings().notifications.muted_rules

    r = client.post(
        "/api/notify/rules/needs_input", json={"channel": "computer", "enabled": False}
    )
    rule = next(x for x in r.json()["rules"] if x["id"] == "needs_input")
    # The iPhone app's channel is still on: the rule's own switch with it.
    assert (rule["enabled"], rule["phone"], rule["app"]) == (False, False, True)
    S.invalidate()
    muted = S.load_settings().notifications.muted_rules
    assert "needs_input" not in muted
    assert {"needs_input@computer", "needs_input@phone"} <= set(muted)

    r = client.post(
        "/api/notify/rules/needs_input", json={"channel": "app", "enabled": False}
    )
    rule = next(x for x in r.json()["rules"] if x["id"] == "needs_input")
    assert (rule["enabled"], rule["phone"], rule["app"]) == (False, False, False)
    S.invalidate()
    muted = S.load_settings().notifications.muted_rules
    assert "needs_input" in muted
    assert not [m for m in muted if m.startswith("needs_input@")]

    # The phone back on: the rule is on again, off for the other two only.
    r = client.post(
        "/api/notify/rules/needs_input", json={"channel": "phone", "enabled": True}
    )
    assert _states(r.json()["rules"])["needs_input"] == (False, True)
    S.invalidate()
    muted = S.load_settings().notifications.muted_rules
    assert "needs_input" not in muted
    assert {"needs_input@computer", "needs_input@app"} <= set(muted)


def test_a_default_off_rule_on_for_the_phone_only():
    r = client.post(
        "/api/notify/rules/precommit_running",
        json={"channel": "phone", "enabled": True},
    )
    assert _states(r.json()["rules"])["precommit_running"] == (False, True)
    S.invalidate()
    n = S.load_settings().notifications
    assert "precommit_running" in n.enabled_rules
    assert "precommit_running@computer" in n.muted_rules


def test_the_first_saved_choice_keeps_the_new_defaults_on(new_install):
    """A fresh install has the once-opt-in rules (ready to check, finished,
    Verify steps couldn't be written) on only while nothing is saved: the
    first switch must not turn them off."""
    once = [r["id"] for r in notify.NOTIFY_RULES if r.get("was_opt_in")]
    assert set(once) >= {"todo_review_ready", "session_idle"}
    client.post("/api/notify/groups/prs", json={"channel": "phone", "enabled": False})
    got = _states(_config()["rules"])
    for rid in once:
        assert got[rid] == (True, True), rid
    # A delivery switch is a first saved choice too.
    S.update_settings(notifications={"muted_rules": [], "enabled_rules": []})
    client.post("/api/notify/policies/quiet_while_viewing", json={"enabled": False})
    got = _states(_config()["rules"])
    for rid in once:
        assert got[rid] == (True, True), rid


def test_a_group_switch_for_both_channels_and_bad_input():
    r = client.post("/api/notify/groups/routes", json={"enabled": False})
    got = _states(r.json()["rules"])
    assert got["flight_needs_you"] == got["flight_finished"] == (False, False)
    assert (
        client.post("/api/notify/groups/nope", json={"enabled": False}).status_code
        == 404
    )
    assert (
        client.post(
            "/api/notify/groups/routes", json={"channel": "bell", "enabled": False}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/notify/rules/needs_input", json={"channel": "tv", "enabled": False}
        ).status_code
        == 400
    )


def test_group_and_rule_saves_are_owner_only():
    from backend.web.core import auth

    server.app.dependency_overrides[auth.configure_allowed] = lambda: False
    try:
        for path in ("/api/notify/groups/prs", "/api/notify/rules/pr_closed"):
            assert client.post(path, json={"enabled": False}).status_code == 403
    finally:
        server.app.dependency_overrides.pop(auth.configure_allowed, None)


# --------------------------------------------------------------------------- #
# The phone push reads the phone channel
# --------------------------------------------------------------------------- #
@pytest.fixture
def pushes(monkeypatch):
    sent: list = []
    monkeypatch.setattr(notify.ntfy, "publish_soon", lambda cfg, **kw: sent.append(kw))
    monkeypatch.setattr(notify, "_read_dialog", lambda title: None)
    monkeypatch.setattr(notify, "_read_unparsed_dialog", lambda title: None)
    yield sent


def _clarify(session="alpha") -> dict:
    return {
        "seq": 1,
        "event": "session.activity_changed",
        "session": session,
        "old": "working",
        "new": "clarify",
        "ts": 0.0,
        "data": {},
    }


def test_the_phone_push_follows_the_phone_column(pushes):
    S.update_settings(
        notifications={
            "ntfy_enabled": True,
            "ntfy_topic": "t1",
            "ntfy_server": "https://ntfy.example.test",
        }
    )
    client.post(
        "/api/notify/groups/sessions", json={"channel": "phone", "enabled": False}
    )
    notify.NotifyAddon()._on_event(_clarify("alpha"))
    assert pushes == []
    # This computer still has it.
    assert _states(_config()["rules"])["needs_input"] == (True, False)
    client.post(
        "/api/notify/groups/sessions", json={"channel": "phone", "enabled": True}
    )
    notify.NotifyAddon()._on_event(_clarify("beta"))
    assert len(pushes) == 1 and "beta" in pushes[0]["title"]


def test_a_cover_that_is_off_for_the_phone_does_not_silence_the_phone():
    fin = next(r for r in notify.NOTIFY_RULES if r["id"] == "flight_finished")
    assert notify._own_push(fin, {"covered_by": "unattended_failed"}) is False
    client.post(
        "/api/notify/rules/unattended_failed",
        json={"channel": "phone", "enabled": False},
    )
    assert notify._own_push(fin, {"covered_by": "unattended_failed"}) is True
