"""PR watch (backend/web/core/pr_watch.py): arming, what counts as a change,
delivery through the prompt queue between turns, de-duplication, parking
behind a paused queue, deadlines, the bus events and the routes.

No server, no GitHub: the module's ``_server`` / ``_head_of`` /
``_failing_names`` / ``_wake`` seams are swapped, rows are handed to
``tick`` directly, and both stores live in tmp files.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.web.core import prompt_queue as pq
from backend.web.core import pr_watch as pw


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "pq.json"))
    monkeypatch.setenv("MINDFLOCK_PR_WATCH_FILE", str(tmp_path / "prw.json"))
    live = {"s1": object(), "s2": object()}
    monkeypatch.setattr(
        pw, "_server", lambda: SimpleNamespace(ENGINE=SimpleNamespace(instances=live))
    )
    monkeypatch.setattr(pw, "_head_of", lambda title: "a" * 40)
    monkeypatch.setattr(pw, "_failing_names", lambda title, head: ["lint", "test\nx"])
    monkeypatch.setattr(pw, "_wake", lambda title: None)
    monkeypatch.setattr(pw, "_row", lambda title: {})
    yield live


def _row(title="s1", checks="pending", state="clean", number=7):
    return {
        "title": title,
        "stage": "pr",
        "merge_state": {
            "number": number,
            "url": "https://github.com/o/r/pull/%d" % number,
            "state": state,
            "checks": checks,
            "can_merge": False,
            "blockers": [],
        },
    }


def _texts(title="s1"):
    return [i["text"] for i in pq.list_queue(title)]


SETTLED = 1000.0 + pw.HEAD_SETTLE_S + 1


class TestArming:
    def test_off_by_default_and_modes(self):
        assert pw.status("s1")["mode"] == "off"
        with pytest.raises(ValueError):
            pw.set_watch("s1", "sometimes")
        with pytest.raises(ValueError):
            pw.set_watch("s1", "once", minutes=0)
        st = pw.set_watch("s1", "once", by="agent:s1")
        assert st["mode"] == "once" and st["by"] == "agent:s1"
        assert st["until"] - st["since"] == pw.DEFAULT_ONCE_MINUTES * 60
        assert st["events"] == list(pw.EVENTS)
        st = pw.set_watch("s1", "standing", events=["ci", "bogus"])
        assert st["events"] == ["ci"] and st["until"] == 0.0
        assert pw.set_watch("s1", "off")["mode"] == "off"

    def test_arming_seeds_the_current_state_silently(self, monkeypatch):
        monkeypatch.setattr(pw, "_row", lambda title: _row(checks="failed"))
        pw.set_watch("s1", "standing")
        assert pw.tick(now=SETTLED + 10_000, rows=[_row(checks="failed")]) == 0
        assert _texts() == []


class TestRowEvents:
    def test_settle_then_ci_and_conflict(self):
        last, ev = pw.row_events({}, _row(checks="failed"), "a" * 40, now=1000.0)
        assert ev == []  # the head is new: merge_state may still be the old head's
        last, ev = pw.row_events(last, _row(checks="failed"), "a" * 40, now=SETTLED)
        assert [e[0] for e in ev] == ["ci"] and ev[0][1] == "ci:%s:failed" % ("a" * 40)
        last, ev = pw.row_events(last, _row(checks="failed"), "a" * 40, now=SETTLED + 5)
        assert ev == []
        last, ev = pw.row_events(
            last, _row(checks="pending", state="dirty"), "a" * 40, now=SETTLED + 9
        )
        assert [e[0] for e in ev] == ["conflict"]
        _, ev = pw.row_events(
            last, {"title": "s1", "stage": "agent"}, "a" * 40, now=SETTLED + 20
        )
        assert ev == []  # no merge_state: nothing is known, nothing reported

    def test_pending_is_not_a_result(self):
        last, ev = pw.row_events(
            {}, _row(checks="pending"), "b" * 40, now=0.0, seed=True
        )
        _, ev = pw.row_events(last, _row(checks="pending"), "b" * 40, now=SETTLED)
        assert ev == []


class TestDelivery:
    def test_standing_delivers_each_change_once_first_in_line(self):
        pq.enqueue("s1", "the user's own next prompt")
        pw.set_watch("s1", "standing")
        pw.tick(now=1000.0, rows=[_row(checks="pending")])
        assert pw.tick(now=SETTLED, rows=[_row(checks="failed")]) == 1
        texts = _texts()
        assert (
            texts[0].startswith(pw.NOTE_PREFIX)
            and "CI failed on aaaaaaa: lint, test x" in texts[0]
        )
        assert texts[1] == "the user's own next prompt"
        assert pw.tick(now=SETTLED + 10, rows=[_row(checks="failed")]) == 0
        assert pw.status("s1")["notes"][-1]["key"].startswith("ci:")

    def test_once_ends_after_the_first_note(self):
        pw.set_watch("s1", "once")
        pw.tick(now=1000.0, rows=[_row(checks="pending")])
        pw.tick(now=SETTLED, rows=[_row(checks="ok")])
        assert pw.status("s1")["mode"] == "off"
        assert "every check passed" in _texts()[0]

    def test_once_deadline_says_nothing_changed(self, monkeypatch):
        monkeypatch.setattr(pw, "_now", lambda: 1000.0)
        pw.set_watch("s1", "once", minutes=30)
        assert pw.tick(now=1000.0 + 31 * 60, rows=[_row()]) == 1
        assert "nothing changed on PR #7 in 30 min" in _texts()[0]
        assert pw.status("s1")["mode"] == "off"

    def test_events_filter(self):
        pw.set_watch("s1", "standing", events=["merged"])
        pw.tick(now=1000.0, rows=[_row()])
        pw.tick(now=SETTLED, rows=[_row(checks="failed")])
        assert _texts() == []

    def test_paused_queue_with_prompts_parks_the_note(self):
        pq.enqueue("s1", "parked work")
        pq.set_flags("s1", enabled=False)
        pw.set_watch("s1", "standing")
        pw.tick(now=1000.0, rows=[_row()])
        pw.tick(now=SETTLED, rows=[_row(checks="failed")])
        assert _texts() == ["parked work"] and pq.get_state("s1")["enabled"] is False
        assert pw.status("s1")["parked"] == 1
        pq.set_flags("s1", enabled=True)
        pw.tick(now=SETTLED + 10, rows=[_row(checks="failed")])
        assert len(_texts()) == 2 and _texts()[0].startswith(pw.NOTE_PREFIX)
        assert pw.status("s1")["parked"] == 0

    def test_held_queue_parks_too(self):
        pq.set_flags("s1", held=True)
        pw.set_watch("s1", "standing")
        pw.tick(now=1000.0, rows=[_row()])
        pw.tick(now=SETTLED, rows=[_row(checks="ok")])
        assert _texts() == [] and pw.status("s1")["parked"] == 1

    def test_a_gone_session_is_dropped(self, _env):
        pw.set_watch("s2", "standing")
        del _env["s2"]
        pw.tick(now=1000.0, rows=[])
        assert pw.status("s2")["mode"] == "off"


class TestBus:
    def _ev(self, event, new, old="", session="s1"):
        return {
            "event": event,
            "session": session,
            "old": old,
            "new": new,
            "data": {"url": "https://github.com/o/r/pull/7"},
        }

    def test_merged_and_review_notes(self):
        pw.set_watch("s1", "standing")
        pw._on_event(self._ev("session.pr_review_changed", "changes_requested"))
        pw._on_event(self._ev("session.pr_review_changed", "changes_requested"))
        pw._on_event(self._ev("session.pr_state_changed", "MERGED", "OPEN"))
        texts = _texts()
        assert len(texts) == 2
        assert "PR #7 was merged." in texts[0]  # newest first in line
        assert "requested changes" in texts[1]

    def test_unwatched_sessions_hear_nothing(self):
        pw._on_event(self._ev("session.pr_state_changed", "CLOSED", "OPEN"))
        assert _texts() == []

    def test_deleted_session_forgets_its_watch(self):
        pw.set_watch("s1", "standing")
        pw._on_event({"event": "session.deleted", "session": "s1"})
        assert pw.status("s1")["mode"] == "off"


def test_routes(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    monkeypatch.setattr(pw, "_row", lambda title: _row(checks="pending"))
    app = FastAPI()
    app.include_router(pw.router)
    c = TestClient(app)
    got = c.get("/api/instances/s1/pr-watch").json()
    assert got["mode"] == "off" and got["now"]["checks"] == "pending"
    got = c.post(
        "/api/instances/s1/pr-watch", json={"mode": "once", "minutes": 45}
    ).json()
    assert got["mode"] == "once" and got["until"] - got["since"] == 45 * 60
    assert c.post("/api/instances/s1/pr-watch", json={"mode": "x"}).status_code == 400
    assert (
        c.post(
            "/api/instances/s1/pr-watch", json={"mode": "once", "events": ["nope"]}
        ).status_code
        == 400
    )
    assert (
        c.post("/api/instances/zz/pr-watch", json={"mode": "once"}).status_code == 404
    )
    assert c.get("/api/instances/d::s1/pr-watch").status_code == 409


def test_a_renamed_session_keeps_its_watch(tmp_path, monkeypatch):
    """The store is keyed by session title: a rename moves the entry."""
    from backend.fsutil import atomic_write_json, read_json
    from backend.web.core import pr_watch, rename_stores

    path = tmp_path / "pr_watch.json"
    monkeypatch.setenv("MINDFLOCK_PR_WATCH_FILE", str(path))
    atomic_write_json(
        str(path), {"old-name": {"mode": "standing"}, "other": {"mode": "once"}}
    )
    rename_stores._pr_watch("old-name", "new-name")
    assert read_json(str(path), {}, expect=dict) == {
        "new-name": {"mode": "standing"},
        "other": {"mode": "once"},
    }
    assert pr_watch.store_path() == str(path)
