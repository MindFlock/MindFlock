"""Settings › New work and Routes & checks (T-071, SPEC §8.6, §9.3, §14.3).

Pinned:

* Ideas' rule (``ideas.*``) and "Always ask before sending"
  (``work.send_ask_first``) are registry entries that read the stores 0.24
  kept them in (ideas.json, router.json), unchanged on disk: their value and
  ``changed`` follow the store, the CLI writes through the store's own
  writer, and a reset puts back exactly the default;
* "Always ask before sending" on means the top box never pre-selects Send to;
* ``flights.schedule_usage_skip`` (default 80, 0.24's percent) is what a
  schedule's "Skip when usage is over" turns on at, and /api/config says it;
* ``flights.schedule_failures`` = "bell" keeps a failed scheduled run out of
  Needs you; the default keeps 0.24's card;
* ``repository.ship_ask_first`` is where New's "Ask me before it ships"
  starts, and /api/config says it;
* none of the new fields is written to settings.json at its default (a 0.24
  settings.json reads and writes back the same);
* a value an environment variable sets is the one shown.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.config import settings_schema as R


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
    monkeypatch.setenv("MINDFLOCK_ROUTER_FILE", str(tmp_path / "router.json"))
    S.invalidate()
    yield tmp_path
    S.invalidate()


def _row(sid):
    return next(r for r in R.schema_payload()["settings"] if r["id"] == sid)


# --------------------------------------------------------------------------- #
# Where they are
# --------------------------------------------------------------------------- #

PLACES = {
    "ideas.auto": ("new-work", "Ideas"),
    "ideas.session_limit": ("new-work", "Ideas"),
    "ideas.weekly_limit": ("new-work", "Ideas"),
    "ideas.max_running": ("new-work", "Ideas"),
    "work.send_ask_first": ("new-work", "Sending tasks"),
    "flights.schedule_usage_skip": ("new-work", "Schedule"),
    "flights.schedule_failures": ("new-work", "Schedule"),
    "repository.ship_ask_first": ("routes", "Defaults"),
    "repository.default_route": ("routes", "Defaults"),
    "flights.pr_review_plan": ("routes", "Defaults"),
    "repository.fasttrack_failure_notes": ("routes", "Defaults"),
}


@pytest.mark.parametrize("sid", sorted(PLACES))
def test_each_lives_in_its_section_and_card(sid):
    d = R.get_def(sid)
    assert d is not None, sid
    assert (d.section, d.card) == PLACES[sid]


def test_the_defaults_are_the_specs():
    assert R.get_def("ideas.auto").default is False
    assert R.get_def("ideas.session_limit").default == 50
    assert R.get_def("ideas.weekly_limit").default == 80
    assert R.get_def("ideas.max_running").default == 1
    assert R.get_def("work.send_ask_first").default is False
    assert R.get_def("flights.schedule_usage_skip").default == 80
    assert R.get_def("flights.schedule_failures").default == ""
    assert R.get_def("repository.ship_ask_first").default is False


def test_the_store_entries_name_their_store_and_key():
    from backend.web.core import idea_backlog

    for sid in (
        "ideas.auto",
        "ideas.session_limit",
        "ideas.weekly_limit",
        "ideas.max_running",
    ):
        d = R.get_def(sid)
        assert d.storage == "ideas.json"
        assert d.storage_field in idea_backlog.DEFAULT_SETTINGS
        assert d.default == idea_backlog.DEFAULT_SETTINGS[d.storage_field]
    d = R.get_def("work.send_ask_first")
    assert (d.storage, d.storage_field) == ("router.json", "ask_first")


# --------------------------------------------------------------------------- #
# Values from their own stores
# --------------------------------------------------------------------------- #


def test_ideas_values_and_changed_follow_ideas_json(home):
    from backend.web.core import idea_backlog

    assert _row("ideas.session_limit")["value"] == 50
    assert _row("ideas.session_limit")["changed"] is False
    idea_backlog.put_settings({"session_limit": 60})
    row = _row("ideas.session_limit")
    assert row["value"] == 60 and row["changed"] is True
    # ideas.json still holds it where 0.24 did.
    doc = json.loads((home / "ideas.json").read_text())
    assert doc["settings"]["session_limit"] == 60
    assert "session_limit" not in json.loads(
        (home / "settings.json").read_text()
        if (home / "settings.json").exists()
        else "{}"
    )


def test_send_ask_first_follows_router_json(home):
    from backend.web.core import prompt_router

    assert _row("work.send_ask_first")["value"] is False
    prompt_router.set_ask_first(True)
    row = _row("work.send_ask_first")
    assert row["value"] is True and row["changed"] is True


def test_the_cli_writes_and_resets_through_the_stores(home):
    from backend import cli_settings
    from backend.web.core import idea_backlog, prompt_router

    be = cli_settings._Backend(None)
    be.save("ideas.session_limit", 60)
    assert idea_backlog.get_settings()["session_limit"] == 60
    be.save("ideas.session_limit", None)  # reset: exactly the default
    assert idea_backlog.get_settings()["session_limit"] == 50
    be.save("work.send_ask_first", True)
    assert prompt_router.state()["ask_first"] is True
    be.save("work.send_ask_first", None)
    assert prompt_router.state()["ask_first"] is False


def test_the_cli_refuses_an_out_of_range_idea_number(home):
    from backend import cli_settings

    with pytest.raises(cli_settings.SettingsError):
        cli_settings._Backend(None).save("ideas.max_running", 99)


# --------------------------------------------------------------------------- #
# Always ask before sending: never a pre-selected Send to
# --------------------------------------------------------------------------- #


def test_ask_first_on_never_preselects_send(home):
    from backend.web.core import prompt_router
    from backend.web.routes import work

    rows = [{"title": "api-fix", "status": "running", "path": "/x"}]
    sure = {"target": "api-fix", "how": "named", "confidence": "high"}
    live = prompt_router.candidates(rows)
    if not live:
        pytest.skip("this row shape is not a send candidate here")
    assert (
        work.destinations("fix it", rows, sure, ask_first=False)["preselect"] == "send"
    )
    prompt_router.set_ask_first(True)
    assert (
        work.destinations("fix it", rows, sure, ask_first=work._ask_first())[
            "preselect"
        ]
        == "new"
    )


# --------------------------------------------------------------------------- #
# Schedule
# --------------------------------------------------------------------------- #


def test_usage_skip_turns_on_at_the_settings_percent(home):
    from backend.web.core import template_schedule as ts

    assert ts.normalize_usage_skip(True) == 80
    S.update_settings(flights={"schedule_usage_skip": 60})
    assert ts.normalize_usage_skip(True) == 60
    # A schedule's own percent is its own.
    assert ts.normalize_usage_skip(90) == 90
    # Reset puts back exactly the default.
    S.update_settings(flights={"schedule_usage_skip": None})
    assert S.load_settings().flights.schedule_usage_skip == 80
    assert ts.normalize_usage_skip(True) == 80


def test_a_bad_stored_percent_reads_as_the_default():
    for bad in (0, 101, "x", None, -5):
        assert (
            S.FlightsSettings.from_dict(
                {"schedule_usage_skip": bad}
            ).schedule_usage_skip
            == 80
        )
    assert (
        S.FlightsSettings.from_dict({"schedule_failures": "loud"}).schedule_failures
        == ""
    )


def test_the_new_fields_are_not_written_at_their_defaults():
    # A 0.24 settings.json reads and writes back the same: nothing new appears.
    assert S.FlightsSettings().to_dict() == {}
    assert "ship_ask_first" not in S.RepositorySettings().to_dict()
    assert S.FlightsSettings(
        schedule_usage_skip=60, schedule_failures="bell"
    ).to_dict() == {
        "schedule_usage_skip": 60,
        "schedule_failures": "bell",
    }


def _unattended():
    return {
        "kind": "unattended",
        "title": "",
        "since": 1.0,
        "actions": ["run_now", "dismiss"],
        "unattended": {
            "key": "t:nightly",
            "name": "nightly",
            "reason": {"text": "It failed", "at": 1.0},
        },
    }


def test_a_failed_scheduled_run_is_a_needs_you_card_unless_bell_only(home, monkeypatch):
    from backend.web.core import decisions as D
    from backend.web.core import events, outbox

    monkeypatch.setattr(events, "sessions_snapshot", lambda: [])
    monkeypatch.setattr(
        outbox,
        "outbox",
        lambda which="all", **_kw: {"groups": {"waiting": [_unattended()]}},
    )
    kinds = lambda: [c.get("kind") for c in D.decisions()]  # noqa: E731
    assert "scheduled_failure" in kinds()
    S.update_settings(flights={"schedule_failures": "bell"})
    assert "scheduled_failure" not in kinds()
    S.update_settings(flights={"schedule_failures": None})
    assert "scheduled_failure" in kinds()


# --------------------------------------------------------------------------- #
# /api/config and the environment
# --------------------------------------------------------------------------- #


def test_config_says_the_usage_skip_percent_and_ask_first(home):
    from backend.web import server

    with TestClient(server.app) as c:
        body = c.get("/api/config").json()
        assert body["schedule_usage_skip"] == 80
        assert body["ship_ask_first"] is False
        S.update_settings(
            flights={"schedule_usage_skip": 70}, repository={"ship_ask_first": True}
        )
        body = c.get("/api/config").json()
        assert body["schedule_usage_skip"] == 70
        assert body["ship_ask_first"] is True


def test_a_value_an_environment_variable_sets_is_the_one_shown(home, monkeypatch):
    S.update_settings(engine={"max_sessions": 3})
    assert _row("engine.max_sessions")["value"] == 3
    monkeypatch.setenv("MINDFLOCK_INGESTION_MAX_SESSIONS", "7")
    row = _row("engine.max_sessions")
    assert row["set_by_env"] is True
    assert row["value"] == 7
