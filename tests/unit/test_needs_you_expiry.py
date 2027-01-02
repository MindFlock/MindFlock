"""Needs you cards that leave by themselves (core.needs_you_expiry):
old finished cards, and cards of closed sessions; nothing else."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.web.core import decisions
from backend.web.core import needs_you_expiry as E

DAY = 86400.0
NOW = 1_900_000_000.0
ROOT = Path(__file__).resolve().parents[2]


def card(cid, kind, title="s1", age_days=10.0, **more):
    c = {
        "id": cid,
        "kind": kind,
        "session": {"title": title} if title else None,
        "since": NOW - age_days * DAY,
    }
    c.update(more)
    return c


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    return tmp_path


# --------------------------------------------------------------------------- #
# The rules (plan: pure)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["review", "finished"])
def test_a_finished_card_untouched_for_3_days_leaves(kind):
    got = E.plan([card("a", kind, age_days=3.1)], ["s1"], NOW, 3, {})
    assert [(c["id"], why) for c, why in got] == [("a", E.OLD)]


@pytest.mark.parametrize("kind", ["review", "finished"])
def test_a_finished_card_younger_than_3_days_stays(kind):
    assert E.plan([card("a", kind, age_days=2.9)], ["s1"], NOW, 3, {}) == []


@pytest.mark.parametrize(
    "kind",
    [
        "question",
        "choice",
        "permission",
        "plan",
        "failed_stop",
        "scheduled_failure",
        "followup",
        "agent_closed",
        "stop",
        "verify_stop",
        "ship",
        "home_interview",
    ],
)
def test_a_question_a_permission_a_failure_a_todo_never_expire(kind):
    """While their session lives, nothing but a finished card leaves, however
    old."""
    assert E.plan([card("a", kind, age_days=400)], ["s1"], NOW, 3, {}) == []


def test_a_card_with_no_session_never_expires():
    """MindFlock's own questions (a device asks, Home asks) have no session."""
    for kind in ("device_takes", "memory_move", "home_held", "setup"):
        c = card("a", kind, title="", age_days=400)
        assert E.plan([c], [], NOW, 3, {}) == []


@pytest.mark.parametrize("kind", ["question", "permission", "review", "followup"])
def test_any_card_of_a_closed_session_leaves_at_once(kind):
    c = card("a", kind, title="gone-one", age_days=0.001)
    got = E.plan([c], ["s1"], NOW, 3, {})
    assert [(x["id"], why) for x, why in got] == [("a", E.CLOSED)]


def test_a_touched_cards_clock_starts_again():
    c = card("a", "review", age_days=10)
    assert E.plan([c], ["s1"], NOW, 3, {"a": NOW - 1 * DAY}) == []
    got = E.plan([c], ["s1"], NOW, 3, {"a": NOW - 3.5 * DAY})
    assert [why for _, why in got] == [E.OLD]


def test_the_days_setting_sets_the_age():
    c = card("a", "review", age_days=5)
    assert E.plan([c], ["s1"], NOW, 7, {}) == []
    assert len(E.plan([c], ["s1"], NOW, 4, {})) == 1


def test_zero_turns_it_off():
    cards = [card("a", "review", age_days=90), card("b", "question", title="gone")]
    assert E.plan(cards, ["s1"], NOW, 0, {}) == []


def test_a_card_with_no_time_never_ages_out():
    c = card("a", "review")
    c["since"] = 0
    assert E.plan([c], ["s1"], NOW, 3, {}) == []


def test_one_pass_does_a_bounded_amount():
    cards = [card("c%d" % i, "review") for i in range(E.MAX_PER_PASS + 20)]
    assert len(E.plan(cards, ["s1"], NOW, 3, {})) == E.MAX_PER_PASS


# --------------------------------------------------------------------------- #
# A pass
# --------------------------------------------------------------------------- #
@pytest.fixture
def world(monkeypatch, home):
    """A list and the live sessions, and what the pass dismissed."""
    state = {"cards": [], "live": ["s1"], "gaps": [], "dismissed": [], "logs": []}

    def fake_decisions(session="", *, gaps=None):
        if gaps is not None:
            gaps.extend(state["gaps"])
        return [dict(c) for c in state["cards"]]

    monkeypatch.setattr(decisions, "decisions", fake_decisions)
    monkeypatch.setattr(
        decisions, "dismiss", lambda cid, now=None: state["dismissed"].append(cid)
    )
    monkeypatch.setattr(E, "_live_titles", lambda: list(state["live"]))
    monkeypatch.setattr(
        E,
        "_log",
        lambda title, kind, why, age: state["logs"].append((title, kind, why, age)),
    )
    monkeypatch.setattr(E, "days", lambda: 3)
    return state


def test_a_pass_puts_away_dismisses_logs_and_counts(world):
    world["cards"] = [
        card("old", "review", age_days=10),
        card("young", "review", age_days=1),
        card("ask", "question", age_days=30),
        card("closed", "permission", title="gone", age_days=0.5),
    ]
    got = E.run_pass(now=NOW)
    assert got == {"old": 1, "closed": 1, "skipped": ""}
    assert sorted(world["dismissed"]) == ["closed", "old"]
    assert sorted(world["logs"]) == [
        ("gone", "permission", E.CLOSED, "12 hours"),
        ("s1", "review", E.OLD, "10 days"),
    ]
    n = E.notice()
    assert n["count"] == 2 and n["old"] == 1 and n["closed"] == 1
    assert n["words"] == (
        "1 finished card older than 3 days and 1 card of closed sessions were put away"
    )


def test_the_session_keeps_its_mark_and_a_review_stays_not_reviewed(world):
    """The only thing a pass changes is the list: dismiss, never a verdict."""
    world["cards"] = [card("old", "review", age_days=10)]
    E.run_pass(now=NOW)
    marks = E.put_away_of("s1")
    assert [(m["kind"], m["why"]) for m in marks] == [("review", E.OLD)]
    src = (ROOT / "backend/web/core/needs_you_expiry.py").read_text()
    assert "set_verdict" not in src and "looks_good" not in src


def test_a_card_back_after_its_dismissal_lapsed_is_put_away_but_not_counted_again(
    world,
):
    world["cards"] = [card("old", "review", age_days=10)]
    E.run_pass(now=NOW)
    E.notice_seen()
    world["logs"].clear()
    # decisions forgets a dismissal after 14 days; the card shows again.
    got = E.run_pass(now=NOW + 15 * DAY)
    assert world["dismissed"] == ["old", "old"]
    assert got["old"] == 0 and world["logs"] == [] and E.notice() is None


def test_nothing_goes_while_the_list_is_incomplete(world):
    world["cards"] = [card("old", "review", age_days=10)]
    world["gaps"] = ["sessions"]
    got = E.run_pass(now=NOW)
    assert got["skipped"].startswith("incomplete")
    assert world["dismissed"] == [] and E.notice() is None


def test_nothing_goes_when_it_is_off(world, monkeypatch):
    monkeypatch.setattr(E, "days", lambda: 0)
    world["cards"] = [card("old", "review"), card("c", "question", title="gone")]
    assert E.run_pass(now=NOW)["skipped"] == "off"
    assert world["dismissed"] == []


def test_the_notice_adds_up_and_goes_once_seen(world):
    world["cards"] = [card("a", "review"), card("b", "finished")]
    E.run_pass(now=NOW)
    world["cards"] = [card("c", "review")]
    E.run_pass(now=NOW + 60)
    n = E.notice()
    assert n["count"] == 3 and n["at"] == NOW + 60
    assert n["words"] == "3 finished cards older than 3 days were put away"
    assert E.notice_seen() is True
    assert E.notice() is None and E.notice_seen() is False


def test_touched_is_kept_in_the_store(home):
    E.touched("a", now=NOW)
    data = json.loads((home / E.STORE).read_text())
    assert data["touched"] == {"a": NOW}


def test_the_store_is_bounded(home, monkeypatch):
    monkeypatch.setattr(E, "MAX_KEPT", 3)
    for i in range(6):
        E.touched("c%d" % i, now=NOW + i)
    data = json.loads((home / E.STORE).read_text())
    assert sorted(data["touched"]) == ["c3", "c4", "c5"]
    E.touched("late", now=NOW + E.KEEP_S + 10)
    data = json.loads((home / E.STORE).read_text())
    assert list(data["touched"]) == ["late"]


def test_an_unreadable_store_is_an_empty_one(home):
    (home / E.STORE).write_text("{not json")
    assert E.notice() is None
    E.touched("a", now=NOW)
    assert json.loads((home / E.STORE).read_text())["touched"] == {"a": NOW}


# --------------------------------------------------------------------------- #
# The routes: a touch, the notice, its seen
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch, home):
    from backend.web import server

    review = card("rv-1", "review", age_days=10)
    review.update(
        {
            "band": "to_check",
            "headline": "Ready to check",
            "yes": None,
            "no": None,
            "extras": [{"label": "Open session", "op": "open"}],
            "_acts": {"open": [decisions._open("s1")]},
        }
    )
    monkeypatch.setattr(decisions, "decisions", lambda *a, **k: [dict(review)])
    return TestClient(server.app)


def test_opening_the_session_from_a_card_is_a_touch(client, home):
    r = client.post("/api/decisions/rv-1/open", json={})
    assert r.status_code == 200, r.text
    data = json.loads((home / E.STORE).read_text())
    assert "rv-1" in data["touched"]


def test_an_op_the_card_does_not_offer_is_not_a_touch(client, home):
    r = client.post("/api/decisions/rv-1/nonsense", json={})
    assert r.status_code == 400
    assert not (home / E.STORE).exists()


def test_an_answer_written_down_for_a_card_is_a_touch(client, home):
    r = client.post(
        "/api/decisions/answers", json={"said": "Looks good", "card": "rv-1"}
    )
    assert r.status_code == 200, r.text
    assert "rv-1" in json.loads((home / E.STORE).read_text())["touched"]


def test_the_list_carries_the_notice_until_it_is_seen(client, world):
    world["cards"] = [card("old", "review")]
    E.run_pass(now=NOW)
    r = client.get("/api/decisions")
    assert r.json()["put_away_notice"]["count"] == 1
    seen = client.post("/api/needs-you/put-away-notice/seen")
    assert seen.json() == {"ok": True, "had": True}
    assert client.get("/api/decisions").json()["put_away_notice"] is None
    assert client.post("/api/needs-you/put-away-notice/seen").json()["had"] is False


# --------------------------------------------------------------------------- #
# The setting, and settings from 0.24
# --------------------------------------------------------------------------- #
def test_the_setting_reads_3_by_default_and_0_as_off():
    g = S.GeneralSettings.from_dict({})
    assert g.needs_you_expire_days is None
    assert "needs_you_expire_days" not in g.to_dict()
    assert (
        S.GeneralSettings.from_dict({"needs_you_expire_days": 0}).needs_you_expire_days
        == 0
    )
    assert (
        S.GeneralSettings.from_dict({"needs_you_expire_days": 7}).to_dict()[
            "needs_you_expire_days"
        ]
        == 7
    )
    for bad in (-1, "x", None):
        assert (
            S.GeneralSettings.from_dict(
                {"needs_you_expire_days": bad}
            ).needs_you_expire_days
            is None
        )


def test_days_follows_the_setting(monkeypatch):
    general = type("G", (), {"needs_you_expire_days": None})()
    monkeypatch.setattr(
        S, "load_settings", lambda: type("X", (), {"general": general})()
    )
    assert E.days() == E.DEFAULT_DAYS == 3
    general.needs_you_expire_days = 0
    assert E.days() == 0
    general.needs_you_expire_days = 5
    assert E.days() == 5


def test_settings_from_0_24_load_and_read_3(monkeypatch, tmp_path):
    src = ROOT / "tests/fixtures/home-0.24/home/settings.json"
    dst = tmp_path / "settings.json"
    shutil.copy(src, dst)
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(dst))
    g = S.load_settings().general
    assert g.needs_you_expire_days is None
    assert E.days() == 3


def test_the_pass_is_off_under_pytest():
    from backend.web import server

    assert server._needs_you_expiry_enabled() is False


def test_the_log_line_names_the_session_the_kind_and_the_age(monkeypatch):
    from backend import log

    lines = []

    class _Log:
        def Printf(self, fmt, *args):
            lines.append(fmt % args)

    monkeypatch.setattr(log, "InfoLog", _Log())
    E._log("billing-export", "review", E.OLD, "5 days")
    E._log("gone-one", "question", E.CLOSED, "2 hours")
    assert lines == [
        "needs you: put away a review card of billing-export (5 days old, untouched)",
        "needs you: put away a question card of gone-one (2 hours old, its session is closed)",
    ]


def test_a_renamed_session_keeps_its_put_away_cards(world):
    world["cards"] = [card("old", "review", title="s1")]
    E.run_pass(now=NOW)
    from backend.web.core import rename_stores

    rename_stores._needs_you_expiry("s1", "s1-renamed")
    assert E.put_away_of("s1") == []
    assert [m["kind"] for m in E.put_away_of("s1-renamed")] == ["review"]
