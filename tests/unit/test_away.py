"""While you were away (core.away, routes/away; SPEC §6.4.1, T-183)."""

from __future__ import annotations

import json

import pytest

from backend.web.core import away as A

H = 3600.0
T0 = 1_800_000_000.0


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
    A._LOADED[0] = None
    yield tmp_path
    A._LOADED[0] = None


def card(cid, band, since, title="", kind="review"):
    return {
        "id": cid,
        "kind": kind,
        "glyph": "k-review",
        "band": band,
        "session": {"title": title} if title else None,
        "subject": title or cid,
        "since": since,
        "headline": "secret words the agent said",
    }


def row(title, activity="idle", **more):
    return dict({"title": title, "status": "running", "activity": activity}, **more)


# --------------------------------------------------------------------------- #
# Input and absences
# --------------------------------------------------------------------------- #
def test_input_after_30_minutes_ends_an_absence_and_5_minutes_does_not():
    assert A.note_input(T0) is None  # the first input ever: nothing to end
    assert A.note_input(T0 + 5 * 60) is None
    assert A.absence(T0 + 5 * 60 + 60) is None  # 6 minutes idle: no strip
    assert A.absence(T0 + 5 * 60 + 29 * 60) is None
    ended = A.note_input(T0 + 5 * 60 + 31 * 60)
    assert ended == {"start": T0 + 5 * 60, "end": T0 + 36 * 60}


def test_still_away_then_back_then_shown_for_an_hour_only():
    A.note_input(T0)
    # No input for 40 minutes: still away, the window runs to now.
    a = A.absence(T0 + 40 * 60)
    assert a == {"start": T0, "end": T0 + 40 * 60, "back": False}
    # Back at 50 minutes: the absence is the one that ended.
    A.note_input(T0 + 50 * 60)
    assert A.absence(T0 + 51 * 60) == {
        "start": T0,
        "end": T0 + 50 * 60,
        "back": True,
    }
    # Working ever since: an hour after coming back it is no longer news.
    for k in range(1, 7):
        A.note_input(T0 + 50 * 60 + k * 10 * 60)
    assert A.absence(T0 + 50 * 60 + A.SHOW_S + 1) is None


def test_the_store_keeps_times_and_names_only(home):
    A.note_input(T0)
    A.note_input(T0 + H)
    A._on_event(
        {
            "event": "session.pr_state_changed",
            "session": "api",
            "new": "MERGED",
            "ts": T0 + 10,
        }
    )
    A._on_event({"event": "session.pr_state_changed", "session": "x", "new": "OPEN"})
    A._on_event({"event": "session.turn_ended", "session": "y"})
    data = json.loads((home / "away.json").read_text())
    assert set(data) == {"last_input", "absence", "landed"}
    assert data["absence"] == {"start": T0, "end": T0 + H}
    assert data["landed"] == [{"session": "api", "at": T0 + 10}]
    # It reads back the same after a restart.
    A._LOADED[0] = None
    assert A.absence(T0 + H + 60)["start"] == T0


# --------------------------------------------------------------------------- #
# The four numbers
# --------------------------------------------------------------------------- #
AWAY = {"start": T0, "end": T0 + 18 * H, "back": True}


def test_two_finished_and_one_failed_while_away_and_each_number_is_its_rows():
    cards = [
        card("c1", "blocked", T0 - H, "old-ask", kind="permission"),
        card("c2", "blocked", T0 + H, "new-ask", kind="permission"),
        card("c3", "trouble", T0 - 2 * H, "broke-before", kind="agent_closed"),
        card("c4", "trouble", T0 + 3 * H, "broke-away", kind="agent_closed"),
        card("c5", "to_check", T0 + 4 * H, "done-a"),
        card("c6", "to_check", T0 + 5 * H, "done-b"),
        card("c7", "to_check", T0 - H, "done-before"),
    ]
    rows = [
        row(t)
        for t in (
            "old-ask",
            "new-ask",
            "broke-before",
            "broke-away",
            "done-a",
            "done-b",
            "done-before",
        )
    ]
    rows += [row("busy-1", "working"), row("busy-2", "working")]
    # Another computer's session counts, as on the lower bar (judge 8 daily,
    # finding 1: leaving it out made the strip say less than the bar).
    rows += [row("mini::far", "working", device="mini")]
    s = A.summary(cards, rows, now=T0 + 18 * H, landed=[], away=AWAY)
    assert s["away"] is True and s["id"] == str(int(T0))
    assert s["finished"]["count"] == 2 == len(s["finished"]["rows"])
    assert [r["session"] for r in s["finished"]["rows"]] == ["done-a", "done-b"]
    assert s["stopped"]["count"] == 1 == len(s["stopped"]["rows"])
    assert s["stopped"]["rows"][0]["card"] == "c4"
    # Need you: the whole list, the one count, its oldest wait.
    assert s["need"] == {"count": 7, "oldest": T0 - 2 * H}
    assert s["running"]["count"] == 3 == len(s["running"]["rows"])
    assert {r["session"] for r in s["running"]["rows"]} == {
        "busy-1",
        "busy-2",
        "mini::far",
    }
    # Nothing a session said goes out of here.
    assert "secret" not in json.dumps(s)


def test_a_landed_session_is_a_finished_row_once_and_only_while_it_exists():
    cards = [card("c5", "to_check", T0 + H, "done-a")]
    rows = [row("done-a"), row("merged-1"), row("merged-2")]
    landed = [
        {"session": "merged-1", "at": T0 + 2 * H},
        {"session": "done-a", "at": T0 + 3 * H},  # has its card already
        {"session": "gone", "at": T0 + 2 * H},  # deleted since
        {"session": "merged-2", "at": T0 - H},  # before you left
    ]
    s = A.summary(cards, rows, now=T0 + 18 * H, landed=landed, away=AWAY)
    got = [(r["session"], r["card"]) for r in s["finished"]["rows"]]
    assert got == [("done-a", "c5"), ("merged-1", "")]
    assert s["finished"]["count"] == 2


def work(title, since, stage="done", line="Checked live, it works"):
    return {
        "id": "w-" + title,
        "title": title,
        "stage": stage,
        "line": line,
        "since": since,
    }


def test_work_checked_live_while_away_is_a_finished_row_once():
    """The web counted these on its own (AwayStrip withCheckedLive) while the
    phone read the server's rows: each screen had its own "finished". The
    server counts them now, so every screen reads one number."""
    cards = [card("c5", "to_check", T0 + H, "done-a")]
    rows = [row("done-a"), row("live-b"), row("merged-c")]
    items = [
        work("live-b", T0 + 2 * H),
        work("done-a", T0 + 3 * H),  # has its card already
        work("merged-c", T0 + 2 * H, line="Merged"),  # merged is not done
        work("live-old", T0 - H),  # before you left
        work("deploying", T0 + 2 * H, stage="deploy", line="Checked live, it works"),
    ]
    s = A.summary(cards, rows, now=T0 + 18 * H, away=AWAY, landed=[], work=items)
    got = [(r["session"], r["card"]) for r in s["finished"]["rows"]]
    assert got == [("done-a", "c5"), ("live-b", "")]
    assert s["finished"]["rows"][1]["short"] == "Checked live, it works"
    assert s["finished"]["rows"][1]["at"] == T0 + 2 * H
    assert s["finished"]["count"] == len(s["finished"]["rows"]) == 2
    # Landed and checked live, the same session: one row.
    both = A.summary(
        [],
        rows,
        now=T0 + 18 * H,
        away=AWAY,
        landed=[{"session": "live-b", "at": T0 + H}],
        work=items[:1],
    )
    assert [r["session"] for r in both["finished"]["rows"]] == ["live-b"]


def test_nothing_changed_while_away_is_no_strip():
    cards = [card("c1", "blocked", T0 - H, "old-ask")]
    rows = [row("old-ask"), row("busy", "working")]
    assert A.summary(cards, rows, now=T0 + 2 * H, landed=[], away=AWAY) == {
        "away": False
    }


def test_after_coming_back_only_what_changed_while_away_counts():
    away = {"start": T0, "end": T0 + H, "back": True}
    cards = [
        card("c1", "trouble", T0 + 30 * 60, "broke-away"),
        card("c2", "trouble", T0 + 2 * H, "broke-since-back"),
    ]
    rows = [row("broke-away"), row("broke-since-back")]
    s = A.summary(cards, rows, now=T0 + 2 * H, landed=[], away=away)
    assert [r["card"] for r in s["stopped"]["rows"]] == ["c1"]
    assert s["need"]["count"] == 2


def test_no_absence_is_no_strip():
    A.note_input(T0)
    assert A.summary([card("c", "trouble", T0, "x")], [row("x")], now=T0 + 60) == {
        "away": False
    }


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import away as routes

    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def test_here_and_the_numbers_over_http(client, monkeypatch):
    clock = [T0]
    monkeypatch.setattr(A.time, "time", lambda: clock[0])
    from backend.web.core import decisions as D
    from backend.web.core import events as E

    monkeypatch.setattr(
        D, "decisions", lambda session="": [card("c4", "trouble", T0 + H, "b")]
    )
    monkeypatch.setattr(E, "sessions_snapshot", lambda: [row("b")])
    r = client.post("/api/away/here")
    assert r.status_code == 200 and r.json() == {"ok": True, "ended": None}
    assert client.get("/api/away").json() == {"away": False}
    clock[0] = T0 + 2 * H
    got = client.get("/api/away").json()  # still away: no input yet
    assert got["away"] is True and got["back"] is False
    assert got["stopped"]["count"] == 1
    clock[0] = T0 + 2 * H + 5
    r = client.post("/api/away/here").json()
    assert r["ended"] == {"start": T0, "end": T0 + 2 * H + 5}
    got = client.get("/api/away").json()
    assert got["back"] is True and got["stopped"]["rows"][0]["card"] == "c4"


# --------------------------------------------------------------------------- #
# Still running is the lower bar's "N working" (judge 8 daily, finding 1)
# --------------------------------------------------------------------------- #
def test_still_running_counts_by_the_lower_bars_rule_on_the_shared_fixture():
    """The same rows the web bar and the phone are checked on
    (frontend/src/words/parity.fixture.json, whose ``counts`` are the bar's):
    the server's buckets give the same numbers, and still running lists the
    bar's working rows, another computer's included."""
    from pathlib import Path

    fx = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "frontend/src/words/parity.fixture.json"
        ).read_text()
    )
    got = {"working": 0, "queued": 0, "held": 0, "asleep": 0}
    for r in fx["sessions"]:
        b = A.fleet_bucket(r)
        if b:
            got[b] += 1
    assert got == {k: fx["counts"][k] for k in got}
    cards = [card("c1", "to_check", T0 + H, "release-notes")]
    s = A.summary(cards, fx["sessions"], now=T0 + 18 * H, landed=[], away=AWAY)
    names = [r["session"] for r in s["running"]["rows"]]
    assert s["running"]["count"] == fx["counts"]["working"] == len(names)
    assert "mac-mini::docs-search" in names and "orchestrator" in names
    # Theirs (shared to you) and a start still being made are not yours yet.
    assert "theirs" not in names and "being-made" not in names


def test_a_working_session_with_a_route_waiting_or_none_counts_the_same():
    rows = [
        row("no-route", "working"),
        row("on-route", "working", flight={"id": "f1", "state": "running"}),
        row("queued", "offline", waiting_for_memory={"position": 1}),
        row("held", "offline", order={"state": "held"}),
        row("asleep", "idle", sleeping={"since": 1}),
    ]
    # Another computer's session whose computer missed its last ask
    # (core.remote device_quiet): not known to be working, in no count.
    rows.append(row("mini::quiet", "working", device="mini", device_quiet=True))
    cards = [card("c1", "to_check", T0 + H, "no-route")]
    s = A.summary(cards, rows, now=T0 + 18 * H, landed=[], away=AWAY)
    assert [r["session"] for r in s["running"]["rows"]] == ["no-route", "on-route"]


def test_current_reads_this_computers_rows_and_the_other_computers(monkeypatch):
    from backend.web.core import decisions as D
    from backend.web.core import events as E
    from backend.web.core import remote as R

    monkeypatch.setattr(E, "sessions_snapshot", lambda: [row("here", "working")])
    monkeypatch.setattr(
        R,
        "merged_instances",
        lambda: [row("mini::far", "working", device="mini")],
    )
    monkeypatch.setattr(
        D, "decisions", lambda: [card("c1", "to_check", T0 + H, "here")]
    )
    monkeypatch.setattr(A, "absence", lambda now=None: dict(AWAY))
    from backend.web.core import work_open as W

    monkeypatch.setattr(
        W,
        "listing",
        lambda rows=None, with_done=False, now=None: {
            "items": [work("checked", T0 + 2 * H)] if with_done else []
        },
    )
    s = A.current(now=T0 + 18 * H)
    assert [r["session"] for r in s["running"]["rows"]] == ["here", "mini::far"]
    # Work checked live comes from the same list GET /api/work-open?done=1 reads.
    assert [r["session"] for r in s["finished"]["rows"]] == ["here", "checked"]
