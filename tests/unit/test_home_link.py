"""One Home for every computer (HOME-DESIGN.md "One Home for all computers";
``core.home_link`` and its routes). The other computers are fakes here; the
two-real-server proof is ``scripts/qa/home_pair.py``."""

from __future__ import annotations

import asyncio
import time

import pytest

from backend.web.core import home as core
from backend.web.core import home_link as link
from tests.unit.test_dispatch import client  # noqa: F401
from tests.unit.test_home import ME, _grace, home  # noqa: F401
from tests._timing import cheapest, returns_within


def dev(key, host=None, reachable=True, proto=1, version="1.0.0"):
    return {
        "key": key,
        "host": host or key,
        "reachable": reachable,
        "home": proto,
        "version": version,
        "instances_ok": False,
    }


@pytest.fixture
def fleet(home, monkeypatch):  # noqa: F811
    devs = []
    calls = []
    answers = {}

    async def get(d, path):
        calls.append(("GET", d["key"], path, None))
        return answers.get(("GET", d["key"], path), (0, None))

    async def post(d, path, body, timeout=6.0):
        calls.append(("POST", d["key"], path, body))
        return answers.get(
            ("POST", d["key"], path), (200, {"merged": len(body.get("entries") or [])})
        )

    monkeypatch.setattr(home.home_rt, "_devices", lambda: [dict(d) for d in devs])
    monkeypatch.setattr(
        home.home_rt,
        "_agent",
        lambda: dict(home.agent) if link.is_home() else link.agent_there(),
    )
    monkeypatch.setattr(link, "_get", get)
    monkeypatch.setattr(link, "_post", post)
    monkeypatch.setattr(
        link, "_STATE", {"home_on": None, "home_seen": 0.0, "task": None}
    )
    monkeypatch.setattr(link, "ensure_loop", lambda: None)
    home.devs, home.calls, home.answers = devs, calls, answers
    return home


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- #
# Choosing and agreeing
# --------------------------------------------------------------------------- #
def test_the_better_record_rule():
    a = {"computer": "laptop", "epoch": 2}
    assert link.better(a, {"computer": "mini", "epoch": 1})
    assert link.better({"computer": "a", "epoch": 1}, {"computer": "b", "epoch": 1})
    assert not link.better({"computer": "b", "epoch": 1}, {"computer": "a", "epoch": 1})
    assert not link.better({"computer": "a", "epoch": 0}, {"computer": "b", "epoch": 0})


def test_alone_this_computer_is_home(fleet):
    assert link.is_home() and link.record()["epoch"] == 0
    v = fleet.get("/api/home").json()["host"]
    assert v["computer"] == "laptop" and v["this_computer"] and v["on"]


def test_the_lowest_key_chooses_the_computer_on_most_hours(fleet):
    fleet.devs.append(dev("mini", "mac-mini"))
    core.note_on(["mini"], 3600 * 50)
    core.note_on(["laptop"], 3600 * 10)
    out = run(link.look())  # "laptop" < "mini": laptop chooses
    assert out["chose"] == "mini"
    rec = link.record()
    assert rec["computer"] == "mini" and rec["epoch"] == 1 and not link.is_home()
    assert (
        "POST",
        "mini",
        "/api/home/adopt",
        {"host": {"computer": "mini", "label": "mac-mini", "epoch": 1}},
    ) in fleet.calls


def test_a_tie_goes_to_where_home_was_opened_first():
    assert core.choose_host(["a", "b"], {"a": 5, "b": 5}, {"b": 100, "a": 200}) == "b"
    assert core.choose_host(["a", "b"], {}, {}) == "a"
    assert core.choose_host([], {}, {}) == ""


def test_a_024_computer_is_never_chosen_and_says_its_version(fleet):
    fleet.devs.append(dev("rig", proto=0, version="0.24.2"))
    out = run(link.look())
    assert "chose" not in out and link.is_home()
    comps = fleet.get("/api/home").json()["host"]["computers"]
    rig = next(c for c in comps if c["name"] == "rig")
    assert rig == {
        "name": "rig",
        "this_computer": False,
        "on": True,
        "version": "0.24.2",
        "can_host": False,
    }


def test_a_computer_whose_key_sorts_later_waits_for_the_choice(fleet, monkeypatch):
    monkeypatch.setattr(fleet.home_rt, "_me", lambda: {"key": "zz", "label": "zz"})
    fleet.devs.append(dev("mini", "mac-mini"))
    out = run(link.look())
    assert "chose" not in out and link.record()["epoch"] == 0
    # It adopts what mini chose when it hears it.
    fleet.answers[("GET", "mini", "/api/home/host")] = (
        200,
        {"host": {"computer": "mini", "label": "mac-mini", "epoch": 1}},
    )
    run(link.look())
    assert link.record()["computer"] == "mini" and not link.is_home()


def test_the_first_choice_hands_this_computers_entries_to_home(fleet):
    _grace(fleet, 5)
    e = fleet.post(
        "/api/home/say", json={"text": "write the release notes", "mode": "new"}
    ).json()["entry"]
    fleet.devs.append(dev("mini", "mac-mini"))
    core.note_on(["mini"], 3600 * 9)
    out = run(link.look())
    assert out["chose"] == "mini" and out["handed_over"] is True
    merged = [c for c in fleet.calls if c[2] == "/api/home/merge"]
    assert merged and [x["id"] for x in merged[0][3]["entries"]] == [e["id"]]
    # The first choice is not a move: no "moved" banner.
    assert not link.record().get("read_only")


# --------------------------------------------------------------------------- #
# Not home: sends go through, kept until home has them
# --------------------------------------------------------------------------- #
def _not_home(fleet, on=True):
    fleet.devs.append(dev("mini", "mac-mini", reachable=on))
    core.set_host("mini", "mac-mini", 1)


def test_a_send_while_home_is_on_is_merged_at_once(fleet):
    _grace(fleet, 5)
    _not_home(fleet)
    e = fleet.post(
        "/api/home/say", json={"text": "write the release notes", "mode": "new"}
    ).json()["entry"]
    assert e["legs"][0]["sent_by"] == "laptop" and e["kept"] is None
    merges = [c for c in fleet.calls if c[2] == "/api/home/merge"]
    assert [x["id"] for x in merges[-1][3]["entries"]] == [e["id"]]


def test_a_send_while_home_is_off_waits_and_joins_when_it_is_back(fleet):
    _grace(fleet, 5)
    _not_home(fleet, on=False)
    r = fleet.post(
        "/api/home/say", json={"text": "write the release notes", "mode": "new"}
    )
    e = r.json()["entry"]
    assert e["kept"] == "waiting" and e["legs"][0]["state"] == "waiting"
    got = fleet.get("/api/home").json()
    assert got["host"]["on"] is False and got["host"]["can_move_here"] is True
    assert got["host"]["pending"] == 1
    assert [x["id"] for x in got["entries"]] == [
        e["id"]
    ]  # never a send that can't be seen
    assert got["agent"]["state"] == "off"
    # Back: merged once, kept no more.
    fleet.devs[0]["reachable"] = True
    run(link.look())
    merges = [c for c in fleet.calls if c[2] == "/api/home/merge"]
    assert sum(1 for m in merges for x in m[3]["entries"] if x["id"] == e["id"]) == 1
    assert core.pending()[0]["kept"] is None
    run(link.look())
    merges = [c for c in fleet.calls if c[2] == "/api/home/merge"]
    assert sum(1 for m in merges for x in m[3]["entries"] if x["id"] == e["id"]) == 1


def test_a_question_for_homes_agent_while_home_is_off_waits_for_it(fleet):
    _not_home(fleet, on=False)
    e = fleet.post(
        "/api/home/say", json={"text": "what is on rig?", "mode": "ask"}
    ).json()["entry"]
    assert e["reply"]["state"] == "off" and "wait for mac-mini" in e["reply"]["text"]
    assert fleet.asked == []


def test_a_leg_change_of_ours_reaches_home(fleet):
    _grace(fleet, 5)
    _not_home(fleet)
    e = fleet.post(
        "/api/home/say", json={"text": "write the release notes", "mode": "new"}
    ).json()["entry"]
    r = fleet.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "undo"})
    assert r.status_code == 200 and r.json()["entry"]["legs"][0]["state"] == "undone"
    last = [c for c in fleet.calls if c[2] == "/api/home/merge"][-1][3]
    assert [x["legs"][0]["state"] for x in last["update"]] == ["undone"]


def test_a_leg_another_computer_sent_is_acted_on_there(fleet):
    fleet.devs.append(dev("mini", "mac-mini"))
    e = core.make_entry("x", computer="mac-mini")
    e["legs"] = [
        dict(
            core.home_leg("x", ME),
            kind="session",
            batch="bX",
            piece="p1",
            sent_by="mac-mini",
        )
    ]
    core.add(e)
    fleet.answers[("POST", "mini", "/api/home/leg")] = (200, {"entry": e})
    r = fleet.post("/api/home/leg", json={"entry": e["id"], "leg": "l1", "act": "undo"})
    assert r.status_code == 200
    assert (
        "POST",
        "mini",
        "/api/home/leg",
        {"entry": e["id"], "leg": "l1", "act": "undo"},
    ) in fleet.calls


# --------------------------------------------------------------------------- #
# On home: the merge
# --------------------------------------------------------------------------- #
def _foreign(text="from the laptop", at=None, legs_state="sent"):
    e = core.make_entry(text, computer="laptop", now=at)
    e["legs"] = [
        dict(
            core.home_leg(text, ME),
            kind="session",
            session="csv-export",
            batch="bL",
            piece="p1",
            sent_by="laptop",
            state=legs_state,
        )
    ]
    e["kept"] = "waiting"
    return e


def test_merge_writes_each_send_once_in_time_order(fleet):
    t0 = time.time() - 3600
    a = core.add(
        core.make_entry("here first", computer="mini", now=t0 + 100), now=t0 + 100
    )
    b, c = _foreign("b", at=t0 + 50), _foreign("c", at=t0 + 150)
    r = fleet.post("/api/home/merge", json={"from": "laptop", "entries": [c, b]})
    assert r.json()["merged"] == 2
    r = fleet.post("/api/home/merge", json={"from": "laptop", "entries": [b]})
    assert r.json() == dict(r.json(), merged=0, skipped=1)
    ids = [e["id"] for e in core.all_entries()]
    assert ids == [b["id"], a["id"], c["id"]]
    assert all(e["kept"] is None for e in core.all_entries())


def test_merge_updates_only_the_senders_own_legs(fleet):
    e = _foreign()
    e["legs"].append(
        dict(
            core.home_leg("y", ME, "l2"),
            kind="session",
            batch="bM",
            piece="p1",
            sent_by="mac-mini",
            state="sent",
        )
    )
    fleet.post("/api/home/merge", json={"from": "laptop", "entries": [e]})
    later = dict(
        e, legs=[dict(e["legs"][0], state="undone"), dict(e["legs"][1], state="undone")]
    )
    r = fleet.post("/api/home/merge", json={"from": "laptop", "update": [later]})
    assert r.json()["updated"] == 1
    legs = core.get(e["id"])["legs"]
    assert [l["state"] for l in legs] == ["undone", "sent"]


def test_a_merged_question_goes_to_homes_agent(fleet):
    e = core.make_entry("what is on rig?", mode="ask", computer="laptop")
    e["legs"] = [dict(core.home_leg("what is on rig?", ME), sent_by="laptop")]
    e["reply"] = {
        "state": "off",
        "at": None,
        "text": "waits",
        "rows": None,
        "confirm": None,
    }
    fleet.post("/api/home/merge", json={"from": "laptop", "entries": [e]})
    assert fleet.asked == [e["id"]]
    assert core.get(e["id"])["reply"]["state"] == "waiting"


def test_merge_is_refused_where_home_does_not_live(fleet):
    _not_home(fleet)
    r = fleet.post("/api/home/merge", json={"from": "x", "entries": [_foreign()]})
    assert r.status_code == 409 and r.json()["code"] == "not_home"
    assert r.json()["host"]["computer"] == "mini"


def test_server_to_server_routes_refuse_agents(fleet):
    h = {"X-MindFlock-Agent": "session"}
    for path in ("/api/home/merge", "/api/home/adopt", "/api/home/move"):
        assert fleet.post(path, json={}, headers=h).status_code == 403, path


# --------------------------------------------------------------------------- #
# Moving
# --------------------------------------------------------------------------- #
def test_moving_home_here_while_home_is_off_raises_the_epoch(fleet):
    _not_home(fleet, on=False)
    fleet.devs.append(dev("rig2"))
    r = fleet.post("/api/home/move", json={"to": "laptop"})
    assert r.status_code == 200, r.text
    rec = link.record()
    assert rec["computer"] == "laptop" and rec["epoch"] == 2 and link.is_home()
    assert (
        "POST",
        "rig2",
        "/api/home/adopt",
        {"host": {"computer": "laptop", "label": "laptop", "epoch": 2}},
    ) in fleet.calls


def test_the_old_home_back_after_a_move_hands_over_and_turns_read_only(fleet):
    core.add(core.make_entry("kept on the old home", computer="laptop"))
    core.set_host("laptop", "laptop", 1)
    fleet.devs.append(dev("mini", "mac-mini"))
    fleet.answers[("GET", "mini", "/api/home/host")] = (
        200,
        {"host": {"computer": "mini", "label": "mac-mini", "epoch": 2}},
    )
    out = run(link.look())
    assert out["handed_over"] is True
    rec = link.record()
    assert rec["read_only"] and rec["moved_to"] == "mac-mini" and not link.is_home()
    v = fleet.get("/api/home").json()["host"]
    assert v["read_only"] and v["moved_to"] == "mac-mini" and not v["this_computer"]


def test_moving_to_a_024_computer_is_refused(fleet):
    fleet.devs.append(dev("rig", proto=0, version="0.24.2"))
    r = fleet.post("/api/home/move", json={"to": "rig"})
    assert r.status_code == 409 and "1.0" in r.json()["error"]


def test_homes_agent_may_not_move_home(fleet):
    r = fleet.post(
        "/api/home/move", json={"to": "laptop"}, headers={"X-MindFlock-Agent": "home"}
    )
    assert r.status_code == 403 and r.json()["code"] == "home_confirm"


def test_the_hello_says_this_build_holds_home():
    from backend.web.core import remote

    assert remote.hello_json()["home"] == remote.HOME_PROTO == link.PROTO


def test_not_home_opens_from_its_copy_without_waiting_on_home(fleet, monkeypatch):
    """Home slow to answer: the copy answers at once, 300 entries in 200 ms."""
    import time as _t

    _not_home(fleet)
    base = _t.time() - 3600
    copy = [
        core.make_entry("copied %d" % i, computer="mac-mini", now=base + i)
        for i in range(300)
    ]
    core.keep_copy(copy, {"computer": "mini", "label": "mac-mini", "epoch": 1})
    pulls = []

    async def slow_get(d, path):
        pulls.append(path)
        await asyncio.sleep(60)  # Home never answers in time
        return 0, None

    monkeypatch.setattr(link, "_get", slow_get)
    fleet.get("/api/home?limit=300")  # warm
    # Without waiting on Home: answered while Home takes a minute, so a
    # route that waited would be stuck far past the cap.
    got = {}
    assert returns_within(lambda: got.update(r=fleet.get("/api/home?limit=300")))
    r = got["r"]
    assert r.status_code == 200 and len(r.json()["entries"]) == 300
    # And cheaply: the CPU it costs, the best of three.
    took = cheapest(lambda: fleet.get("/api/home?limit=300"))
    assert took < 0.2, took
