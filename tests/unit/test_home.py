"""Home's thread (HOME-DESIGN.md "Server parts" 1–2; HOME-API.md):
``core.home`` and ``routes/home.py``. Sends go through the real Dispatch
split and batches (``tests/unit/test_dispatch.py``'s ``client``: never a
real model, never a real session)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from backend.web.core import home as core
from backend.web.core import prompt_router as pr
from backend.web.routes.dispatch import _start_new as REAL_START_NEW
from tests.unit.test_dispatch import EXAMPLE, TICKETS, _flush, client  # noqa: F401
from tests.unit.test_mobile_pair import gate, store  # noqa: F401 — phone fixtures
from tests._timing import cheapest

ME = {"key": "laptop", "label": "laptop"}


@pytest.fixture
def home(client, monkeypatch):  # noqa: F811 — the dispatch client
    from backend.web.routes import home as rt

    monkeypatch.setattr(rt, "_me", lambda: dict(ME))
    monkeypatch.setattr(rt, "_devices", lambda: [])
    # A returning person (a new install's first sentence is not sized).
    from backend.web.routes import dispatch as _dispatch_routes

    monkeypatch.setattr(_dispatch_routes, "_first_start_due", lambda: False)
    rows = {}
    monkeypatch.setattr(rt, "_rows", lambda: rows)
    monkeypatch.setattr(rt, "_closed", lambda: [])
    asked = []
    monkeypatch.setattr(rt, "_hand_to_agent", lambda entry: asked.append(entry["id"]))
    agent = {"state": "asleep", "line": "", "program": "claude", "enabled": True}
    monkeypatch.setattr(rt, "_agent", lambda: dict(agent))
    # Never the real Home's agent: its transcript, its screen, its keys.
    typed = []
    monkeypatch.setattr(rt, "_agent_transcript", lambda: (None, ""))
    monkeypatch.setattr(rt, "_transcript_fresh", lambda: False)
    monkeypatch.setattr(rt, "_agent_box", lambda text: "unknown")
    monkeypatch.setattr(
        rt,
        "_type_again",
        lambda entry, enter_only: typed.append((entry["id"], enter_only)) or True,
    )
    monkeypatch.setattr(rt, "_follow", lambda: None)
    monkeypatch.setattr(rt, "_SEEN", {})
    monkeypatch.setattr(rt, "_BOOT", 0.0)  # no restart unless a test says so
    client.home_rt, client.rows, client.asked, client.agent = rt, rows, asked, agent
    client.typed = typed
    return client


def _say(c, text=EXAMPLE, **kw):
    r = c.post("/api/home/say", json=dict({"text": text, "tickets": TICKETS}, **kw))
    assert r.status_code == 200, r.text
    return r.json()["entry"]


def _grace(c, s):
    assert c.post("/api/dispatch/settings", json={"grace_s": s}).status_code == 200


# --------------------------------------------------------------------------- #
# say → legs from Dispatch's pieces
# --------------------------------------------------------------------------- #
def test_a_send_becomes_one_entry_with_a_leg_per_piece(home):
    _grace(home, 5)
    e = _say(home)
    assert e["text"] == EXAMPLE  # whole, never cut
    assert e["mode"] == "auto" and e["from"]["computer"] == "laptop"
    assert e["from"]["this_computer"] is True and e["from"]["via"] == "home"
    batch = pr.batches()[-1]
    assert [(l["batch"], l["piece"]) for l in e["legs"]] == [
        (batch["id"], p["id"]) for p in batch["pieces"]
    ]
    states = [l["state"] for l in e["legs"]]
    assert states == ["waiting", "waiting", "waiting", "waiting", "held", "waiting"]
    first = e["legs"][0]
    assert first["kind"] == "session" and first["session"] == "csv-export"
    assert first["computer"] == "laptop" and first["this_computer"] is True
    assert first["undo"]["can"] is True and 0 < first["seconds_left"] <= 5
    held = e["legs"][4]
    assert held["session"] is None and len(held["choices"]) == 2
    assert all(c["label"] and c["to"]["kind"] for c in held["choices"])
    assert held["why"]  # the server's own "not sure"
    assert e["state"] == "needs_you"


def test_the_thread_lists_it_and_follows_the_pieces_after_the_grace(home):
    _grace(home, 5)
    e = _say(home)
    _flush(home)
    got = home.get("/api/home").json()
    assert [x["id"] for x in got["entries"]] == [e["id"]]
    legs = got["entries"][0]["legs"]
    # "Add a /health endpoint …" sizes as a feature (core.start_right): at
    # the end of its grace it keeps waiting, as Start right's interview.
    assert [l["state"] for l in legs] == [
        "sent",
        "sent",
        "queued",
        "waiting",
        "held",
        "sent",
    ]
    assert legs[3]["start"]["step"] == "asking"
    assert "seconds_left" not in legs[0]
    # Nobody answers: past the interview's wait it starts by itself, on the
    # route, with notes written from the request.
    _flush(home, ahead=24 * 3600.0)
    legs = home.get("/api/home").json()["entries"][0]["legs"]
    new_leg = legs[3]
    assert new_leg["state"] == "sent"
    assert new_leg["kind"] == "new" and new_leg["session"] == "health-endpoint"
    assert new_leg["start"]["step"] == "started"
    assert home.chosen[-1]["plan"] == "builtin:startright"
    assert got["host"]["computer"] == "laptop" and got["host"]["this_computer"]
    assert got["agent"]["state"] == "asleep"


def test_a_leg_shows_what_its_session_does_now(home):
    _grace(home, 0)
    e = _say(home)
    home.rows["csv-export"] = {
        "title": "csv-export",
        "activity": "working",
        "last_say": "Reading src/export.py to find the refund rows",
    }
    home.rows["api-auth"] = {
        "title": "api-auth",
        "activity": "clarify",
        "asking": {"question": "Keep 30 minutes for admins?", "options": ["Yes", "No"]},
    }
    legs = home.get("/api/home").json()["entries"][0]["legs"]
    by = {l["session"]: l for l in legs if l["session"]}
    assert by["csv-export"]["session_state"] == "working"
    assert by["csv-export"]["line"] == "Reading src/export.py to find the refund rows"
    assert by["api-auth"]["session_state"] == "asks"
    assert by["api-auth"]["asking"]["question"] == "Keep 30 minutes for admins?"
    # The answer lands: the question leaves the leg on the next read.
    home.rows["api-auth"] = {"title": "api-auth", "activity": "working"}
    legs = home.get("/api/home").json()["entries"][0]["legs"]
    assert {l["session"]: l for l in legs if l["session"]}["api-auth"]["asking"] is None
    assert e["id"]


def test_undo_on_a_leg_inside_the_grace_reaches_nobody(home):
    _grace(home, 5)
    e = _say(home)
    r = home.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "undo"})
    assert r.status_code == 200, r.text
    leg = r.json()["entry"]["legs"][0]
    assert leg["state"] == "undone" and "never reached" in leg["undo"]["words"]
    _flush(home)
    assert "csv-export" not in [t for t, _ in home.sent]


def test_undo_on_a_typed_prompt_says_dispatchs_words(home):
    _grace(home, 0)
    e = _say(home)
    _flush(home)
    r = home.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "undo"})
    assert r.status_code == 409 and r.json()["cannot_undo"] is True


def test_picking_a_held_legs_choice_sends_it_there(home):
    _grace(home, 0)
    e = _say(home)
    r = home.post(
        "/api/home/leg",
        json={"entry": e["id"], "leg": "l5", "act": "pick", "choice": 0},
    )
    assert r.status_code == 200, r.text
    leg = r.json()["entry"]["legs"][4]
    assert leg["state"] != "held" and leg["choices"] == []


def test_leg_bodies_are_checked(home):
    e = _say(home)
    bad = [
        ({"entry": e["id"], "leg": "l1", "act": "eat"}, 400),
        ({"entry": "hnope", "leg": "l1", "act": "undo"}, 404),
        ({"entry": e["id"], "leg": "l99", "act": "undo"}, 404),
    ]
    for body, status in bad:
        assert home.post("/api/home/leg", json=body).status_code == status, body


def test_the_same_request_id_is_one_entry_and_one_batch(home):
    before = len(pr.batches())
    a = _say(home, request_id="abc12345-home")
    r = home.post(
        "/api/home/say", json={"text": EXAMPLE, "request_id": "abc12345-home"}
    )
    assert r.json()["replayed"] is True and r.json()["entry"]["id"] == a["id"]
    assert len(pr.batches()) == before + 1
    assert len(home.get("/api/home").json()["entries"]) == 1


def test_new_mode_starts_one_session_per_line(home):
    _grace(home, 5)
    e = _say(home, text="add a health endpoint\nwrite the release notes", mode="new")
    assert [l["kind"] for l in e["legs"]] == ["new", "new"]
    assert [l["text"] for l in e["legs"]] == [
        "add a health endpoint",
        "write the release notes",
    ]


def test_ask_mode_is_a_home_leg_and_the_agent_gets_it(home):
    e = _say(home, text="what is running on rig?", mode="ask")
    assert [l["kind"] for l in e["legs"]] == ["home"]
    assert e["legs"][0]["batch"] is None
    assert e["reply"]["state"] == "waiting" and e["state"] == "working"
    assert home.asked == [e["id"]]
    assert pr.batches() == []  # nothing went through Dispatch


def test_a_question_about_mindflock_in_auto_goes_to_homes_agent(home):
    e = _say(home, text="how do I pair my phone with MindFlock?")
    assert [l["kind"] for l in e["legs"]] == ["home"]
    assert home.asked == [e["id"]]


def test_ask_with_the_assistant_off_is_refused_and_sends_still_work(home):
    home.agent["enabled"] = False
    r = home.post("/api/home/say", json={"text": "what is on rig?", "mode": "ask"})
    assert r.status_code == 409 and r.json()["code"] == "agent_off"
    assert _say(home)["legs"]


def test_the_computer_picked_beside_the_field_goes_with_the_send(home, monkeypatch):
    from backend.web.routes import home as rh

    sent = []

    async def dispatch(payload, request):
        sent.append(payload)
        return 409, {"error": "stop here"}

    monkeypatch.setattr(rh, "_dispatch", dispatch)
    body = {"text": "fix the login", "mode": "auto"}
    home.post("/api/home/say", json=dict(body, computer="laptop-key"))
    home.post("/api/home/say", json=body)
    assert sent[0]["computer"] == "laptop-key"
    assert "computer" not in sent[1]


def test_who_the_field_talks_to_goes_with_the_send(home, monkeypatch):
    """The field sends who it shows as ``target`` ("" = Best place), and
    Dispatch places a line that names nothing there; without it (the top
    box, the phone) nothing is added."""
    from backend.web.routes import home as rh

    sent = []

    async def dispatch(payload, request):
        sent.append(payload)
        return 409, {"error": "stop here"}

    monkeypatch.setattr(rh, "_dispatch", dispatch)
    body = {"text": "also cover the empty case", "mode": "auto"}
    home.post("/api/home/say", json=dict(body, target="search-index"))
    home.post("/api/home/say", json=dict(body, target=None))
    home.post("/api/home/say", json=body)
    assert sent[0]["target"] == "search-index"
    assert sent[1]["target"] == ""
    assert "target" not in sent[2]


def test_homes_target_is_dispatchs(home, monkeypatch):
    """Home's field reads and sets who it talks to on Home's own routes:
    Dispatch's answers, the same refusals."""
    from backend.web.routes import dispatch as d

    monkeypatch.setattr(d, "_session_rows", lambda request: [{"title": "search-index"}])
    r = home.get("/api/home/target")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"target", "quiet_s"}
    assert home.post("/api/home/target", json={"title": "nobody"}).status_code == 400
    r = home.post("/api/home/target", json={"title": "search-index"})
    assert r.status_code == 200, r.text
    assert r.json()["target"]["title"] == "search-index"
    assert (
        home.get("/api/home/target").json() == home.get("/api/dispatch/target").json()
    )
    r = home.post("/api/home/target", json={"title": ""})
    assert r.json()["target"] is None


def test_bad_says(home):
    for body in (
        {"text": "  "},
        {"text": "x", "mode": "shout"},
        {"text": "x", "request_id": "no"},
    ):
        assert home.post("/api/home/say", json=body).status_code == 400, body


def test_send_again_is_a_new_entry_with_the_same_words(home):
    e = _say(home, text="write the release notes", mode="new")
    r = home.post("/api/home/again", json={"entry": e["id"]})
    assert r.status_code == 200
    again = r.json()["entry"]
    assert again["id"] != e["id"] and again["text"] == e["text"]
    assert again["mode"] == "new"


def test_a_guest_link_gets_nothing(home, monkeypatch):
    from backend.web.core import guests

    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"label": "Pat"})
    assert home.get("/api/home").status_code == 403
    assert home.post("/api/home/say", json={"text": "hi"}).status_code == 403
    assert home.post("/api/home/leg", json={}).status_code == 403


def test_an_answer_only_phone_may_read_home_but_not_send(home, monkeypatch):
    from backend.web.core import phone_gate as pg

    assert pg.answer_only_allowed("http", "GET", "/api/home")
    assert pg.answer_only_allowed("websocket", "", "/api/home/live")
    assert not pg.answer_only_allowed("http", "POST", "/api/home/say")
    monkeypatch.setattr(pg, "is_answer_only", lambda scope: True)
    r = home.post("/api/home/say", json={"text": "tell api-auth to push"})
    assert r.status_code == 403 and r.json()["code"] == "answer_only"
    assert home.get("/api/home").status_code == 200


# --------------------------------------------------------------------------- #
# Live
# --------------------------------------------------------------------------- #
def test_live_sends_host_agent_recent_entries_then_each_change(home, monkeypatch):
    monkeypatch.setattr(home.home_rt, "LIVE_TICK_S", 0.05)
    _grace(home, 5)
    first = _say(home, text="write the release notes", mode="new")
    with home.websocket_connect("/api/home/live") as ws:
        assert ws.receive_json()["type"] == "host"
        assert ws.receive_json()["type"] == "agent"
        got = ws.receive_json()
        assert got["type"] == "entry" and got["entry"]["id"] == first["id"]
        second = _say(home, text="add a health endpoint", mode="new")
        seen = None
        for _ in range(20):
            frame = ws.receive_json()
            if frame["type"] == "entry" and frame["entry"]["id"] == second["id"]:
                seen = frame["entry"]
                break
        assert seen is not None and seen["legs"][0]["state"] == "waiting"
        # Undo shows as a change of the same entry.
        home.post(
            "/api/home/leg", json={"entry": second["id"], "leg": "l1", "act": "undo"}
        )
        for _ in range(20):
            frame = ws.receive_json()
            if (
                frame["type"] == "entry"
                and frame["entry"]["id"] == second["id"]
                and frame["entry"]["legs"][0]["state"] == "undone"
            ):
                break
        else:
            pytest.fail("the undo never reached the page")


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def _entry(text="x", at=None, **kw):
    e = core.make_entry(text, computer="laptop", now=at, **kw)
    e["legs"] = [core.home_leg(text, ME)]
    return e


def test_entries_page_back_oldest_first():
    ids = [core.add(_entry("n%d" % i, at=1000 + i), now=1100)["id"] for i in range(7)]
    got, more = core.entries(limit=3)
    assert [e["id"] for e in got] == ids[-3:] and more
    got, more = core.entries(before=ids[4], limit=3)
    assert [e["id"] for e in got] == ids[1:4] and more
    got, more = core.entries(before=ids[1], limit=3)
    assert [e["id"] for e in got] == ids[:1] and not more


def test_entries_older_than_30_days_go_and_waiting_ones_stay():
    now = 10_000_000.0
    old = core.add(_entry("old", at=now - core.KEEP_S - 5), now=now - core.KEEP_S)
    kept = _entry("kept", at=now - core.KEEP_S - 5)
    kept["kept"] = "waiting"
    core.add(kept, now=now - core.KEEP_S)
    core.add(_entry("new", at=now), now=now)
    ids = [e["id"] for e in core.all_entries()]
    assert old["id"] not in ids and kept["id"] in ids and len(ids) == 2


def test_three_hundred_entries_read_and_view_in_well_under_200_ms(home):
    from backend.web.core import home as h

    data = h._blank()
    now = time.time()
    for i in range(300):
        e = _entry("a long line of work number %d " % i * 4, at=now - 300 + i)
        e["legs"] = [
            {
                **core.home_leg("x", ME, "l1"),
                "kind": "session",
                "session": "csv-export",
                "batch": "bnone",
                "piece": "p1",
            }
        ]
        data["entries"].append(e)
    h._save(data)
    r = home.get("/api/home?limit=300")  # warm
    assert r.status_code == 200 and len(r.json()["entries"]) == 300
    # The CPU it costs, the best of three (tests/_timing.py): one wall-clock
    # reading on a busy runner measured the runner.
    took = cheapest(lambda: home.get("/api/home?limit=300"))
    assert took < 0.2, took


def test_a_rename_follows_the_legs():
    e = _entry("x")
    e["legs"][0].update(kind="session", session="old-name")
    core.add(e)
    assert core.rename_session("old-name", "new-name") == 1
    assert core.get(e["id"])["legs"][0]["session"] == "new-name"


def test_session_states_map_to_the_chip():
    assert core.session_state(None) is None
    assert core.session_state(None, closed=True) == "closed"
    assert core.session_state({"sleeping": {"at": 1}, "activity": "idle"}) == "asleep"
    assert core.session_state({"activity": "clarify"}) == "asks"
    assert core.session_state({"activity": "limit"}) == "working"
    assert core.session_state({"activity": "idle"}) == "idle"
    assert core.session_state({"activity": "offline"}) == "closed"


def test_finished_work_waiting_for_a_check_is_done_not_idle():
    """Newcomer walk N4: a finished session read "· idle" on Home while its
    check card was open. An open card (the row's ready_to_check) is done."""
    rtc = {"card": "c1", "since": 1.0}
    assert core.session_state({"activity": "idle", "ready_to_check": rtc}) == "done"
    asleep = {"activity": "idle", "sleeping": {"at": 1}, "ready_to_check": rtc}
    assert core.session_state(asleep) == "done"
    # Working or asking again outranks it; a closed window is closed.
    assert core.session_state({"activity": "working", "ready_to_check": rtc}) == (
        "working"
    )
    assert core.session_state({"activity": "clarify", "ready_to_check": rtc}) == "asks"
    assert core.session_state({"activity": "offline", "ready_to_check": rtc}) == (
        "closed"
    )


def test_a_leg_on_another_computer_names_it():
    piece = {
        "id": "p1",
        "text": "fix it",
        "state": "sent",
        "to": {
            "kind": "session",
            "title": "mm::invoice-pdf",
            "device_label": "mac-mini",
        },
    }
    leg = core.leg_from_piece(piece, "b1", "laptop", ME, lambda k: k)
    assert leg["session"] == "invoice-pdf" and leg["computer"] == "mac-mini"
    assert leg["this_computer"] is False
    view = core.view_entry(
        {"id": "h000000000001", "legs": [leg], "from": {}},
        {"mm::invoice-pdf": {"activity": "idle", "last_say": "Done."}},
        ME,
        {"mac-mini": "mm"},
    )
    assert view["legs"][0]["session_state"] == "idle"
    assert view["legs"][0]["line"] == "Done."


# --------------------------------------------------------------------------- #
# + New: plan and start
# --------------------------------------------------------------------------- #
def test_a_plan_has_chips_per_line_and_a_fit_when_the_router_is_sure(home, monkeypatch):
    rt = home.home_rt
    monkeypatch.setattr(
        rt,
        "_computer_for",
        lambda line, repo: {
            "name": "laptop",
            "key": "laptop",
            "this_computer": True,
            "why": "This computer",
        },
    )
    monkeypatch.setattr(rt, "_default_agent", lambda: "claude")

    def fits(line, here, rows, request):
        if "csv" in line:
            return [
                {
                    "title": "csv-export",
                    "name": "csv-export",
                    "computer": "",
                    "state": "idle",
                    "sure": "yes",
                    "why": "It changed src/export.py today",
                    "score": 0.9,
                }
            ]
        return []

    monkeypatch.setattr(rt, "_fits", fits)
    r = home.post(
        "/api/home/plan",
        json={
            "text": "make the csv export handle refunds\nadd a dark mode toggle to settings"
        },
    )
    assert r.status_code == 200, r.text
    got = r.json()
    a, b = got["items"]
    assert a["line"] == "make the csv export handle refunds"
    assert a["action"] == "continue" and a["fits"][0]["title"] == "csv-export"
    assert b["action"] == "new" and b["fits"] == []
    for it in (a, b):
        assert it["name"] and it["agent"] == "claude"
        assert it["computer"] == {
            "name": "laptop",
            "this_computer": True,
            "why": "This computer",
        }
        assert it["route"] == {"id": "", "label": "Just the agent"}
        assert it["stops"] == []
    assert a["name"] != b["name"]
    assert got["button"] == "Start 1, send 1 to a session that fits"


def test_a_plan_says_what_stops_start(home, monkeypatch, tmp_path):
    rt = home.home_rt
    plain = tmp_path / "notes"
    plain.mkdir()
    monkeypatch.setattr(
        rt,
        "_repo_for",
        lambda line, h, l: {"path": str(plain), "name": "notes", "why": "You named it"},
    )
    monkeypatch.setattr(rt, "_agent_installed", lambda program: False)
    monkeypatch.setattr(rt, "_fits", lambda *a: [])
    item = home.post("/api/home/plan", json={"text": "tidy my notes"}).json()["items"][
        0
    ]
    assert [s["kind"] for s in item["stops"]] == ["plain_folder", "no_agent"]
    assert all(s["words"] for s in item["stops"])
    assert home.post("/api/home/plan", json={"text": " "}).json() == {
        "items": [],
        "button": "",
    }


def test_the_router_answers_the_fits_when_this_build_has_no_fits_scorer(home):
    from tests.unit.test_dispatch import ROWS

    got = home.home_rt._fits(
        "tell api-auth to make reset tokens last 15 minutes", None, ROWS, None
    )
    assert got and got[0]["title"] == "api-auth" and got[0]["why"]


def test_start_sends_continue_and_plain_new_through_one_dispatch_batch(home):
    _grace(home, 5)
    r = home.post(
        "/api/home/start",
        json={
            "text": "make the csv export handle refunds\nadd a /health endpoint",
            "items": [
                {
                    "line": "make the csv export handle refunds",
                    "action": "continue",
                    "to": "csv-export",
                },
                {
                    "line": "add a /health endpoint",
                    "action": "new",
                    "repo": "/w/acme-api",
                    "agent": "",
                    "route": "",
                },
            ],
        },
    )
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    assert e["mode"] == "new" and e["from"]["via"] == "new"
    assert [(l["id"], l["kind"], l["state"]) for l in e["legs"]] == [
        ("l1", "session", "waiting"),
        ("l2", "new", "waiting"),
    ]
    assert e["legs"][0]["session"] == "csv-export"
    batch = pr.batches()[-1]
    assert batch["pieces"][1]["to"]["repo_path"] == "/w/acme-api"
    # Undo still works on a start that waits.
    r = home.post("/api/home/leg", json={"entry": e["id"], "leg": "l2", "act": "undo"})
    assert r.json()["entry"]["legs"][1]["state"] == "undone"


def test_a_name_changed_on_the_card_is_the_sessions_name(home, monkeypatch):
    """Agent, route and options as planned, only the name changed: it still
    waits with Undo, and starts under that name (it was lost before)."""
    _grace(home, 5)
    r = home.post(
        "/api/home/start",
        json={
            "items": [
                {
                    "line": "add a /health endpoint",
                    "action": "new",
                    "repo": "/w/acme-api",
                    "name": "health-check",
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["entry"]["legs"][0]["state"] == "waiting"
    to = pr.batches()[-1]["pieces"][0]["to"]
    assert to["title"] == "health-check" and to["repo_path"] == "/w/acme-api"

    import asyncio

    from backend.web.core import session_create as sc
    from backend.web.routes import dispatch as rt
    from fastapi.responses import JSONResponse

    made = []

    async def fake_create(payload, *, person="", link=None):
        made.append(dict(payload))
        return JSONResponse({"title": payload["title"]}, status_code=202)

    async def no_fetch(*_a, **_k):
        return None

    monkeypatch.setattr(sc, "create_requested", fake_create)
    monkeypatch.setattr(sc, "free_title", lambda base, **_k: base)
    monkeypatch.setattr(rt._server(), "_hub_prefetch", no_fetch)
    monkeypatch.setattr(rt._router_routes._auth, "request_person", lambda _r: "")
    monkeypatch.setattr(rt, "_start_new", REAL_START_NEW)
    asyncio.run(rt._start_new("add a /health endpoint", "/w/acme-api", False, None))
    asyncio.run(
        rt._start_new(
            "add a /health endpoint", "/w/acme-api", False, None, name=to["title"]
        )
    )
    assert [m["title"] for m in made] == ["add-health-endpoint", "health-check"]


def test_start_with_news_own_choices_creates_it_directly(home, monkeypatch):
    from fastapi.responses import JSONResponse

    from backend.web.core import session_create as sc

    made = []

    async def fake_create(payload, *, person="", link=None):
        made.append(dict(payload))
        return JSONResponse({"title": payload["title"]}, status_code=202)

    monkeypatch.setattr(sc, "create_requested", fake_create)
    monkeypatch.setattr(home.home_rt, "_default_agent", lambda: "claude")
    r = home.post(
        "/api/home/start",
        json={
            "items": [
                {
                    "line": "port the invoice pdf to the new renderer",
                    "action": "new",
                    "repo": "/w/acme-billing",
                    "name": "invoice-renderer",
                    "agent": "codex",
                    "route": "builtin:lane-pr",
                    "options": {"model": "big", "plan_first": True, "not_an_option": 1},
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    leg = r.json()["entry"]["legs"][0]
    assert leg["kind"] == "new" and leg["state"] == "sent"
    assert leg["session"] == "invoice-renderer" and leg["batch"] is None
    body = made[0]
    assert body["program"] == "codex" and body["plan"] == "builtin:lane-pr"
    assert body["repo_path"] == "/w/acme-billing" and body["model"] == "big"
    assert body["plan_first"] is True and "not_an_option" not in body
    assert pr.batches() == []


def test_start_bodies_are_checked(home):
    for body in (
        {},
        {"items": []},
        {"items": [{"line": "", "action": "new"}]},
        {"items": [{"line": "x", "action": "maybe"}]},
        {"items": [{"line": "x", "action": "continue"}]},
    ):
        assert home.post("/api/home/start", json=body).status_code == 400, body


# --------------------------------------------------------------------------- #
# + New's lines as one team run: POST /api/home/start with run
# --------------------------------------------------------------------------- #
@pytest.fixture
def runs(home, monkeypatch):
    """The team-run calls stubbed at Home's door: what was asked, and the
    run the driver hands back (its tasks changeable later)."""
    from backend.web.routes import _server

    rt = home.home_rt
    seen = {"preview": [], "create": [], "skip": []}
    found = {"items": []}
    run = {"id": "run-acme1", "tasks": []}

    async def preview(text, repo, program):
        seen["preview"].append((text, repo, program))
        return {
            "items": [dict(i) for i in found["items"]],
            "name_suggestion": "acme batch",
        }

    async def create(body):
        seen["create"].append(body)
        return dict(run, tasks=[dict(t) for t in run["tasks"]]), []

    monkeypatch.setattr(rt, "_run_preview", preview)
    monkeypatch.setattr(rt, "_run_create", create)
    monkeypatch.setattr(
        rt,
        "_run_get",
        lambda rid: (
            dict(run, tasks=[dict(t) for t in run["tasks"]])
            if rid == run["id"]
            else None
        ),
    )
    monkeypatch.setattr(
        rt, "_run_skip", lambda rid, tid: seen["skip"].append((rid, tid))
    )
    monkeypatch.setattr(rt, "_default_agent", lambda: "claude")
    monkeypatch.setattr(_server(), "git_available", lambda: True)
    home.runs_seen, home.runs_found, home.run = seen, found, run
    return home


def _new(line, **kw):
    return dict(
        {
            "line": line,
            "action": "new",
            "repo": "/w/acme-api",
            "agent": "",
            "route": "",
        },
        **kw,
    )


TWO = ["add a /health endpoint", "bump the lockfile"]


def test_a_plain_start_is_byte_for_byte_what_it_was(home, monkeypatch):
    """No run: the same one Dispatch batch, the same body, the same legs, and
    the team-run code is never asked."""
    rt = home.home_rt
    sent = []
    real = rt._dispatch

    async def spy(body, request):
        sent.append(json.loads(json.dumps(body)))
        return await real(body, request)

    async def never(*_a, **_k):
        raise AssertionError("a plain start never reaches the team-run code")

    monkeypatch.setattr(rt, "_dispatch", spy)
    monkeypatch.setattr(rt, "_run_preview", never)
    monkeypatch.setattr(rt, "_run_create", never)
    _grace(home, 5)
    r = home.post(
        "/api/home/start",
        json={"text": "\n".join(TWO), "items": [_new(TWO[0]), _new(TWO[1])]},
    )
    assert r.status_code == 200, r.text
    e = r.json()["entry"]
    assert sent == [
        {
            "text": "\n".join(TWO),
            "pieces": [
                {
                    "quote": TWO[0],
                    "to": {"kind": "new", "repo_path": "/w/acme-api"},
                    "picked": True,
                },
                {
                    "quote": TWO[1],
                    "to": {"kind": "new", "repo_path": "/w/acme-api"},
                    "picked": True,
                },
            ],
            "request_id": "home-" + e["id"],
            # Sized as Best place is (core.start_right, the whole-day judge).
            "start_right": True,
        }
    ]
    for leg in e["legs"]:
        assert "run" not in leg and "task" not in leg
        assert leg["batch"] and leg["state"] == "waiting"


def test_each_its_own_pr_two_at_a_time_starts_one_run_with_a_leg_per_task(runs):
    runs.run["tasks"] = [
        {"id": "t1", "kind": "task", "text": TWO[0], "title": "", "state": "queued"},
        {
            "id": "t2",
            "kind": "task",
            "text": TWO[1],
            "title": "bump-lockfile",
            "state": "starting",
        },
    ]
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    r = runs.post(
        "/api/home/start",
        json={
            "items": [_new(TWO[0]), _new(TWO[1])],
            "run": {"grouping": "each", "concurrency": 1},
        },
    )
    assert r.status_code == 200, r.text
    assert runs.runs_seen["preview"] == [("\n".join(TWO), "/w/acme-api", "claude")]
    assert runs.runs_seen["create"] == [
        {
            "name": "acme batch",
            "items": [
                {"kind": "task", "text": TWO[0]},
                {"kind": "task", "text": TWO[1]},
            ],
            "policy": {"grouping": "each", "release": "ask"},
            "concurrency": 1,
            "program": "claude",
            "repo_path": "/w/acme-api",
        }
    ]
    e = r.json()["entry"]
    assert e["mode"] == "new" and pr.batches() == []
    l1, l2 = e["legs"]
    assert (l1["id"], l1["kind"], l1["state"], l1["session"]) == (
        "l1",
        "new",
        "queued",
        None,
    )
    assert (l1["run"], l1["task"]) == ("run-acme1", "t1")
    assert l1["undo"] == {
        "can": True,
        "words": "Not started yet: Undo takes it out of the group.",
    }
    assert (l2["state"], l2["session"]) == ("sent", "bump-lockfile")
    assert l2["undo"] == {
        "can": False,
        "words": "bump-lockfile started. To take it back, close it.",
    }
    # In the thread like any start.
    assert [x["id"] for x in runs.get("/api/home").json()["entries"]][-1] == e["id"]


def test_one_pr_for_all_at_once_sends_together_and_one_slot_a_line(runs):
    runs.run["tasks"] = [
        {"id": "t1", "kind": "task", "text": TWO[0], "title": "", "state": "queued"}
    ]
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    r = runs.post(
        "/api/home/start",
        json={
            "items": [_new(TWO[0]), _new(TWO[1])],
            "run": {"grouping": "together", "concurrency": 0},
        },
    )
    assert r.status_code == 200, r.text
    body = runs.runs_seen["create"][0]
    assert body["policy"] == {"grouping": "together", "release": "ask"}
    assert body["concurrency"] == 2
    # No lane: Settings' fast-track default (the driver's rule for a group).
    assert "lane" not in body["policy"]


def test_ticket_ids_are_read_first_and_a_missing_one_starts_nothing(runs):
    runs.runs_found["items"] = [
        {
            "kind": "ticket",
            "ref": "SC-12",
            "source": "shortcut",
            "id": "12",
            "title": "Invoice rounding",
        },
        {"kind": "ticket", "ref": "SC-99", "error": "not found"},
    ]
    r = runs.post(
        "/api/home/start",
        json={
            "items": [_new("SC-12"), _new("SC-99")],
            "run": {"grouping": "each", "concurrency": 0},
        },
    )
    assert r.status_code == 400
    assert r.json() == {
        "error": "SC-99 couldn't be found — remove it or fix the ID first.",
        "code": "ticket_missing",
        "missing": ["SC-99"],
    }
    assert runs.runs_seen["create"] == []
    assert runs.get("/api/home").json()["entries"] == []


def test_a_found_ticket_goes_as_a_ticket_and_its_leg_says_so(runs):
    runs.runs_found["items"] = [
        {"kind": "ticket", "ref": "SC-12", "source": "shortcut", "id": "12"},
        {"kind": "task", "text": TWO[1]},
    ]
    runs.run["tasks"] = [
        {
            "id": "t1",
            "kind": "ticket",
            "ticket_id": "SC-12",
            "text": "",
            "title": "",
            "state": "queued",
        },
        {"id": "t2", "kind": "task", "text": TWO[1], "title": "", "state": "queued"},
    ]
    r = runs.post(
        "/api/home/start",
        json={
            "items": [_new("SC-12"), _new(TWO[1])],
            "run": {"grouping": "each", "concurrency": 0},
        },
    )
    assert r.status_code == 200, r.text
    assert runs.runs_seen["create"][0]["items"][0] == {
        "kind": "ticket",
        "source": "shortcut",
        "id": "12",
    }
    l1 = r.json()["entry"]["legs"][0]
    assert (l1["kind"], l1["text"]) == ("ticket", "SC-12")


def test_a_group_is_refused_for_what_a_run_cant_hold(runs, monkeypatch):
    monkeypatch.setattr(
        runs.home_rt, "_devices", lambda: [{"host": "mac-mini", "key": "mac-mini"}]
    )
    for items, run, words in (
        (
            [_new(TWO[0]), {"line": TWO[1], "action": "continue", "to": "csv-export"}],
            {},
            "A group starts new sessions only",
        ),
        (
            [_new(TWO[0]), _new(TWO[1], computer="mac-mini")],
            {},
            "A group starts on this computer",
        ),
        (
            [_new(TWO[0]), _new(TWO[1], repo="/w/acme-web")],
            {},
            "A group works in one project",
        ),
        (
            [_new(TWO[0]), _new(TWO[1])],
            {"grouping": "both"},
            "run.grouping must be each or together",
        ),
        (
            [_new(TWO[0]), _new(TWO[1])],
            {"concurrency": "lots"},
            "run.concurrency must be a number",
        ),
        ([_new(TWO[0]), _new(TWO[1])], "fast", "run is {grouping, concurrency}"),
    ):
        r = runs.post("/api/home/start", json={"items": items, "run": run})
        assert r.status_code == 400, (items, run, r.text)
        assert r.json()["error"].startswith(words), r.json()
    assert runs.runs_seen["create"] == []


def test_the_runs_own_refusal_is_said(runs, monkeypatch):
    from backend.web.core import team_run_driver as trd

    async def refuse(_body):
        raise trd.RunError("one-for-all (one PR for the whole group) isn't available")

    monkeypatch.setattr(runs.home_rt, "_run_create", refuse)
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    r = runs.post(
        "/api/home/start",
        json={"items": [_new(TWO[0]), _new(TWO[1])], "run": {"grouping": "together"}},
    )
    assert r.status_code == 400
    assert (
        r.json()["error"] == "one-for-all (one PR for the whole group) isn't available"
    )


def test_a_queued_task_with_its_name_already_is_still_queued(runs):
    """A run names its tasks when it is made: the name alone is not a start."""
    runs.run["tasks"] = [
        {
            "id": "t1",
            "kind": "task",
            "text": TWO[0],
            "title": "add-health-endpoint",
            "state": "starting",
        },
        {
            "id": "t2",
            "kind": "task",
            "text": TWO[1],
            "title": "bump-lockfile",
            "state": "queued",
        },
    ]
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    legs = runs.post(
        "/api/home/start",
        json={"items": [_new(TWO[0]), _new(TWO[1])], "run": {"concurrency": 1}},
    ).json()["entry"]["legs"]
    assert [(l["state"], l["session"], l["undo"]["can"]) for l in legs] == [
        ("sent", "add-health-endpoint", False),
        ("queued", None, True),
    ]


def test_run_legs_follow_their_tasks(runs):
    runs.run["tasks"] = [
        {"id": "t1", "kind": "task", "text": TWO[0], "title": "", "state": "queued"},
        {"id": "t2", "kind": "task", "text": TWO[1], "title": "", "state": "queued"},
    ]
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    e = runs.post(
        "/api/home/start",
        json={"items": [_new(TWO[0]), _new(TWO[1])], "run": {"concurrency": 1}},
    ).json()["entry"]
    runs.run["tasks"][0].update(title="add-health-endpoint", state="working")
    runs.run["tasks"][1].update(state="failed", detail="the agent could not start")
    assert runs.home_rt._refresh() == [e["id"]]
    legs = core.get(e["id"])["legs"]
    assert (legs[0]["state"], legs[0]["session"]) == ("sent", "add-health-endpoint")
    assert legs[0]["undo"]["can"] is False
    assert (legs[1]["state"], legs[1]["error"]) == (
        "failed",
        "the agent could not start",
    )
    # Nothing moved: nothing changed.
    assert runs.home_rt._refresh() == []


def test_undo_takes_a_waiting_line_out_of_its_group_and_only_that(runs):
    runs.run["tasks"] = [
        {"id": "t1", "kind": "task", "text": TWO[0], "title": "", "state": "queued"},
        {
            "id": "t2",
            "kind": "task",
            "text": TWO[1],
            "title": "bump-lockfile",
            "state": "working",
        },
    ]
    runs.runs_found["items"] = [
        {"kind": "task", "text": TWO[0]},
        {"kind": "task", "text": TWO[1]},
    ]
    e = runs.post(
        "/api/home/start",
        json={"items": [_new(TWO[0]), _new(TWO[1])], "run": {"concurrency": 1}},
    ).json()["entry"]
    r = runs.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "undo"})
    assert r.status_code == 200, r.text
    assert runs.runs_seen["skip"] == [("run-acme1", "t1")]
    assert r.json()["entry"]["legs"][0]["state"] == "undone"
    r = runs.post("/api/home/leg", json={"entry": e["id"], "leg": "l2", "act": "undo"})
    assert r.status_code == 409
    assert r.json()["error"] == "bump-lockfile started. To take it back, close it."
    r = runs.post(
        "/api/home/leg",
        json={"entry": e["id"], "leg": "l2", "act": "move", "to": {"kind": "new"}},
    )
    assert (r.status_code, r.json()["error"]) == (
        409,
        "A line of a group stays in its group.",
    )
    assert runs.runs_seen["skip"] == [("run-acme1", "t1")]


def test_send_now_sends_a_waiting_piece_at_once_through_dispatch(home, monkeypatch):
    """router-seamless fault E: "goes in 5 s · Send now"; Home's leg route
    calls Dispatch's /now for the piece, and answers with the entry."""
    rt = home.home_rt
    calls = []

    async def piece_act(act, batch, piece, payload, request):
        calls.append((act, batch, piece))
        return 200, {}

    monkeypatch.setattr(rt, "_piece_act", piece_act)
    _grace(home, 5)
    e = _say(home)
    l = next(x for x in e["legs"] if x.get("batch"))
    r = home.post(
        "/api/home/leg", json={"entry": e["id"], "leg": l["id"], "act": "now"}
    )
    assert r.status_code == 200, r.text
    assert calls == [("now", l["batch"], l["piece"])]
    assert r.json()["entry"]["id"] == e["id"]
    bad = home.post(
        "/api/home/leg", json={"entry": e["id"], "leg": l["id"], "act": "soon"}
    )
    assert bad.status_code == 400 and "undo, now, move or pick" in bad.json()["error"]


def test_send_now_reaches_dispatchs_own_route():
    """The act is Dispatch's POST /api/dispatch/{batch}/{piece}/now."""
    import inspect

    from backend.web.routes import home as rt

    src = inspect.getsource(rt._piece_act)
    assert (
        'elif act == "now":' in src and "_d.dispatch_now(batch, piece, request)" in src
    )


def test_a_choice_names_its_computer_without_dot_local():
    """The desktop walk: a Needs you card offered "A new session ·
    laptop.local" where Home said "on laptop"; the page's own rule
    (lib/hostName shortHost) drops ".local"."""
    from backend.web.core import home as core

    me = {"key": "laptop.local", "label": "laptop.local"}
    label_of = lambda k: {"mac-mini": "mac-mini.LOCAL"}.get(k, "")  # noqa: E731
    assert core._choice_label({"kind": "new"}, me, label_of) == "A new session · laptop"
    assert (
        core._choice_label({"kind": "session", "title": "docs"}, me, label_of)
        == "docs · laptop"
    )
    assert (
        core._choice_label(
            {"kind": "session", "title": "mac-mini::search-index"}, me, label_of
        )
        == "search-index · mac-mini"
    )
    # A name that only has "local" in it keeps it.
    assert core._shown_computer("localhost-box") == "localhost-box"
