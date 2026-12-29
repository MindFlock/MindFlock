"""Automatic starts that would wait here start on a device with room
(SPEC §13.1 step 1, T-111; core.placement_apply.place_held): Ideas, a
scheduled start, an Incoming start.

What is pinned: with one computer nothing changes and nothing is asked; only
a device switched on to take sessions, with memory ok and room, receives
one; a refusal or a device that goes away never loses the start and never
starts it twice (a device that does not answer leaves it waiting:
test_placement_held_once); a start aimed at a computer, a worker and a route's own
session stay here; the create path answers the device's 202 and queues
nothing here; the Ideas picker starts an idea when a device has room and
keeps it "started" while that device can't be read.

Fake devices only (the remote calls are replaced): no network, no real
~/.mindflock (the stores are tmp files).
"""

from __future__ import annotations

import asyncio
import json

import pytest

from backend.web.core import placement as P
from backend.web.core import placement_apply as A
from backend.web.core import placement_caps as C
from backend.web.core import placement_exchange as X
from backend.web.core import placement_headroom as H
from backend.web.core import placement_log as L
from backend.web.core import placement_store as S
from backend.web.core import remote as R


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(X, "is_linked_key", lambda key: True)
    monkeypatch.setattr(A, "NO_ANSWER_GAP_S", 0.0)
    C._reset_for_tests()
    X._reset_for_tests()
    yield
    C._reset_for_tests()
    X._reset_for_tests()


def rep(*, host, level="ok", free_mb=12000, room=None, battery=False):
    return {
        "host": host,
        "label": "",
        "tags": [],
        "headroom": H.normalize(
            {
                "cpu": {"level": "ok", "free_cores": 6},
                "memory": {"free_mb": free_mb, "level": level},
                "room_for": room,
            }
        ),
        "gpu": {"present": False, "on": None, "devices": []},
        "power": {"battery": battery, "on_battery": battery, "percent": None},
        "seat": {"here": False},
        "agents": [{"name": "claude", "installed": True, "signed_in": True}],
        "repos": [{"key": "github.com/acme/api", "name": "api"}],
        "creds": {"aws_profiles": []},
        "rules": {"stays": [], "hints": {}},
        "sessions": {"total": 0, "by_repo": {}},
        "auto": "on",
    }


def cand(device, report, here=False, **kw):
    return dict(
        {
            "device": device,
            "here": here,
            "report": report,
            "rtt_ms": 20,
            "stale": False,
            "supported": True,
        },
        **kw,
    )


#: This computer: low on memory, no room.
HERE = cand("laptop", rep(host="laptop", level="low", free_mb=300, room=0), here=True)


def idea_payload(**kw):
    return dict(
        {
            "title": "tidy-readme",
            "prompt": "Tidy the README",
            "general": True,
            "from": "idea",
            "plan": "ship-it",
        },
        **kw,
    )


class World:
    """The fake devices: what placement sees and what the device answers."""

    def __init__(self, monkeypatch, *, takes=True, mini=None, wait=True):
        self.posts = []
        self.lists = 0
        #: What POST /api/instances answers: (status, body) or a callable.
        self.post_answer = None
        #: What GET /api/instances answers, in order (the last one repeats).
        self.list_answers = [(200, [])]
        self.listed = set()
        mini_rep = mini or rep(host="mac-mini")
        self.cands = [HERE, cand("mini", mini_rep, takes=takes)]
        monkeypatch.setattr(P, "candidates", lambda: self.cands)
        monkeypatch.setattr(X, "linked", lambda: [{"key": "mini"}])
        monkeypatch.setattr(A, "would_wait", lambda: wait)
        monkeypatch.setattr(
            A,
            "_device",
            lambda key: {"key": key, "host": "mac-mini", "base_url": "http://x"},
        )
        monkeypatch.setattr(R, "is_linked", lambda d: d.get("key") == "mini")
        monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})

        async def get_json(dev, path, timeout=3.0, **kw):
            if path.startswith("/api/placement/requests/"):
                # A MindFlock from before request ids (404 there), silent
                # when its list is (test_placement_held_once models the new).
                i = min(self.lists, len(self.list_answers) - 1)
                return (0, None) if self.list_answers[i][0] == 0 else (404, None)
            assert path == "/api/instances", path
            self.lists += 1
            i = min(self.lists - 1, len(self.list_answers) - 1)
            status, rows = self.list_answers[i]
            if status != 200:
                return status, None
            return 200, list(rows) + [{"title": t} for t in sorted(self.listed)]

        async def post_json(dev, path, body, timeout=10.0, **kw):
            assert path == "/api/instances"
            self.posts.append(dict(body))
            ans = self.post_answer
            if callable(ans):
                return ans(body)
            if ans is not None:
                return ans
            self.listed.add(body["title"])
            return 202, {"title": body["title"], "status": "loading"}

        async def no_refresh(key):
            return None

        monkeypatch.setattr(R, "get_json", get_json)
        monkeypatch.setattr(R, "post_json", post_json)
        monkeypatch.setattr(R, "refresh_instances", no_refresh)
        from backend.web.core import remote_origin as RO

        monkeypatch.setattr(RO, "note_placed_out", lambda key, name: None)


def run(payload, kind="schedule"):
    resp = asyncio.run(A.place_held(payload, kind=kind))
    if resp is None:
        return None
    return resp.status_code, json.loads(resp.body)


class TestOneComputer:
    def test_nothing_is_asked_and_the_start_stays(self, monkeypatch):
        def no_probe():
            raise AssertionError("one computer: nothing is probed or scored")

        monkeypatch.setattr(X, "linked", lambda: [])
        monkeypatch.setattr(P, "candidates", no_probe)
        monkeypatch.setattr(A, "would_wait", no_probe)

        async def boom(*a, **k):
            raise AssertionError("no device may be contacted")

        monkeypatch.setattr(R, "get_json", boom)
        monkeypatch.setattr(R, "post_json", boom)
        assert run(idea_payload()) is None
        assert L.rows() == []

    def test_the_ideas_picker_sees_no_room_elsewhere(self, monkeypatch):
        monkeypatch.setattr(X, "linked", lambda: [])
        monkeypatch.setattr(P, "candidates", lambda: [HERE])
        assert A.room_elsewhere() == ""

    def test_a_linked_device_that_stopped_answering_scores_none(self, monkeypatch):
        """Linked but the only candidate is this computer (the other's
        report is gone): advise answers None, so the start stays."""
        monkeypatch.setattr(X, "linked", lambda: [{"key": "mini"}])
        monkeypatch.setattr(P, "candidates", lambda: [HERE])
        monkeypatch.setattr(A, "would_wait", lambda: True)
        assert run(idea_payload()) is None and A.room_elsewhere() == ""


class TestStartsOnTheOptedInDevice:
    def test_an_idea_starts_there_with_its_route(self, monkeypatch):
        w = World(monkeypatch)
        status, body = run(idea_payload())
        assert status == 202
        assert body["title"] == "mini::tidy-readme" and body["device"] == "mini"
        assert body["placed"] is True
        assert body["placement"]["device"] == "mini"
        assert len(w.posts) == 1
        sent = w.posts[0]
        # The route travels (the device's own driver flies it) and so does
        # where the start came from; nothing of this computer's own state.
        assert sent["plan"] == "ship-it" and sent["from"] == "idea"
        assert sent["general"] is True and sent["placed_by"]["from"] == "laptop"
        assert "automatic_move" not in sent and "spawned" not in sent
        row = L.rows()[-1]
        assert row["device"] == "mini" and row.get("held") is True

    def test_a_taken_name_there_is_stepped_past_first(self, monkeypatch):
        w = World(monkeypatch)
        w.listed.add("tidy-readme")
        status, body = run(idea_payload())
        assert body["title"] == "mini::tidy-readme-2"
        assert [p["title"] for p in w.posts] == ["tidy-readme-2"]

    def test_scheduled_and_incoming_starts_go_too(self, monkeypatch):
        World(monkeypatch)
        assert run(idea_payload(**{"from": "schedule"}))[0] == 202
        assert run(idea_payload(title="t2", **{"from": "incoming"}))[0] == 202

    def test_nothing_moves_while_this_computer_has_room(self, monkeypatch):
        w = World(monkeypatch, wait=False)
        assert run(idea_payload()) is None
        assert w.posts == [] and w.lists == 0


class TestTargetRules:
    @pytest.mark.parametrize(
        "kw, mini",
        [
            ({"takes": False}, None),
            ({}, rep(host="mac-mini", level="low")),
            ({}, rep(host="mac-mini", room=0)),
            ({}, rep(host="mac-mini", battery=True)),
        ],
        ids=["not-opted-in", "memory-low-there", "no-room-there", "on-battery"],
    )
    def test_only_a_device_that_may_take_it(self, monkeypatch, kw, mini):
        w = World(monkeypatch, mini=mini, **kw)
        assert run(idea_payload()) is None
        assert w.posts == []
        assert A.room_elsewhere() == ""

    def test_the_picker_names_the_device_that_may(self, monkeypatch):
        World(monkeypatch)
        assert A.room_elsewhere() == "mac-mini"


class TestStaysHere:
    @pytest.mark.parametrize(
        "extra, kind, why",
        [
            ({"place": "here"}, "schedule", "started for this computer"),
            ({"device": "laptop"}, "schedule", "started for this computer"),
            ({"parent": "lead"}, "schedule", "stays with its lead"),
            ({"from": "new"}, "schedule", "only automatic starts"),
            ({"from": "agent"}, "spawn", "only automatic starts"),
            ({"from": "route"}, "flight", "route is flown on this computer"),
        ],
    )
    def test_aimed_workers_and_routes_stay(self, monkeypatch, extra, kind, why):
        w = World(monkeypatch)
        payload = idea_payload(**extra)
        assert why in A.held_stays(payload, kind)
        assert run(payload, kind) is None
        assert w.posts == [] and w.lists == 0

    def test_a_route_session_says_why_in_the_log(self, monkeypatch):
        World(monkeypatch)
        assert run(idea_payload(**{"from": "route"}), "flight") is None
        row = L.rows()[-1]
        assert (
            row["device"] == "" and "route is flown on this computer" in row["reason"]
        )

    def test_what_only_this_computer_can_honour_stays(self, monkeypatch):
        w = World(monkeypatch)
        assert run(idea_payload(continue_branch="feat/x")) is None
        assert w.posts == []


class TestNeverLostNeverTwice:
    def test_a_refusal_starts_nothing_there_and_it_goes_on_here(self, monkeypatch):
        w = World(monkeypatch)
        # A 4xx: the device made nothing (a 5xx proves nothing and is settled
        # by the request id: test_placement_held_once.TestUnsureAnswers).
        w.post_answer = (400, {"error": "boom"})
        assert run(idea_payload()) is None
        assert len(w.posts) == 1
        row = L.rows()[-1]
        assert row.get("fell_back") is True and "could not take it" in row["reason"]

    def test_no_answer_then_listed_there_is_started_there_once(self, monkeypatch):
        w = World(monkeypatch)

        def lost_answer(body):
            w.listed.add(body["title"])  # it did start, the answer was lost
            return 0, None

        w.post_answer = lost_answer
        status, body = run(idea_payload())
        assert status == 202 and body["title"] == "mini::tidy-readme"
        assert len(w.posts) == 1, "a create with no answer is never sent again"

    def test_no_answer_and_not_listed_on_an_older_device_waits(self, monkeypatch):
        """Not listed is not proof: the create may still arrive, and an
        older device can't cancel it. It waits (unknown), never starts here
        silently (test_placement_held_once has the rest)."""
        w = World(monkeypatch)
        w.post_answer = (0, None)
        status, body = run(idea_payload())
        assert status == 202 and body["unknown"] is True
        assert body["waiting"] == (
            "Waiting to hear from mac-mini whether it started this"
        )
        assert len(w.posts) == 1
        # Placing it, the names in use there, then the probes.
        assert w.lists == 2 + A.NO_ANSWER_PROBES

    def test_no_answer_and_gone_quiet_waits(self, monkeypatch):
        w = World(monkeypatch)
        w.post_answer = (0, None)
        # The name check before the create answers; every one after does not.
        w.list_answers = [(200, []), (0, None)]
        status, body = run(idea_payload())
        assert status == 202 and body["unknown"] is True
        assert len(w.posts) == 1
        assert [i["device"] for i in A.unsettled()] == ["mini"]

    def test_a_device_that_does_not_answer_is_not_sent_the_start(self, monkeypatch):
        w = World(monkeypatch)
        w.list_answers = [(0, None)]
        assert run(idea_payload()) is None
        assert w.posts == []
        assert "is not answering" in L.rows()[-1]["reason"]

    def test_the_gate_handover_falls_back_through_the_gate(self, monkeypatch):
        """launch_elsewhere's fallback: an automatic start again (it starts
        or waits here), never a person's create that low memory refuses."""
        from backend.web.core import session_create as SC

        got = []

        async def create_result(payload, **kw):
            got.append(kw)
            return 202, {"title": payload.get("title"), "queued": True}

        async def person(*a, **k):
            raise AssertionError("never a person's create")

        monkeypatch.setattr(SC, "create_result", create_result)
        monkeypatch.setattr(SC, "create_requested", person)
        monkeypatch.setattr(A, "_device", lambda key: None)  # it went away

        async def go():
            A.set_loop(asyncio.get_running_loop())
            try:
                fails = []
                ok = A.launch_elsewhere(
                    idea_payload(),
                    {"device": "mini", "label": "mac-mini"},
                    on_fail=lambda: fails.append(1),
                )
                assert ok
                for _ in range(50):
                    if got:
                        break
                    await asyncio.sleep(0.01)
                return fails
            finally:
                A.set_loop(None)

        fails = asyncio.run(go())
        assert fails == [1] and got == [{"auto": "schedule"}]


class TestPlacedAlive:
    def _dev(self, monkeypatch, *, connected=True, ok=True, rows=()):
        dev = {"key": "mini", "instances_ok": ok, "instances": list(rows)}
        monkeypatch.setitem(R._DEVICES, "mini", dev)
        monkeypatch.setattr(R, "_connected", lambda d: connected)

    def test_listed_gone_and_unknown(self, monkeypatch):
        self._dev(monkeypatch, rows=[{"title": "tidy-readme"}])
        assert A.placed_alive("mini::tidy-readme") is True
        assert A.placed_alive("mini::other") is False
        assert A.placed_alive("tidy-readme") is None
        self._dev(monkeypatch, connected=False)
        assert A.placed_alive("mini::tidy-readme") is None
        assert A.placed_alive("rig::x") is None


# --------------------------------------------------------------------------- #
# The create path (session_create._create_gated) answers the device's 202
# --------------------------------------------------------------------------- #
class TestCreatePath:
    def test_an_automatic_create_is_answered_by_the_device(self, monkeypatch):
        from backend.web.core import launch_gate as G
        from backend.web.core import session_create as SC

        async def placed(payload, *, kind):
            from fastapi.responses import JSONResponse

            assert kind == "schedule" and payload["from"] == "idea"
            return JSONResponse(
                {"title": "mini::tidy-readme", "placed": True}, status_code=202
            )

        async def ok_preflight(payload):
            return None, {"repo": "", "parent": ""}

        def no_admit(*a, **k):
            raise AssertionError("nothing is admitted or queued here")

        monkeypatch.setattr(A, "place_held", placed)
        monkeypatch.setattr(SC, "preflight", ok_preflight)
        monkeypatch.setattr(G, "admit", no_admit)
        monkeypatch.setattr(G, "gate_auto", no_admit)
        status, body = asyncio.run(SC.create_result(idea_payload(), auto="schedule"))
        assert status == 202 and body["title"] == "mini::tidy-readme"
        assert body["placed"] is True and not body.get("queued")

    def test_with_no_device_it_queues_here_as_before(self, monkeypatch):
        from backend.web.core import launch_gate as G
        from backend.web.core import session_create as SC

        calls = []

        async def none(payload, *, kind):
            calls.append(kind)
            return None

        async def ok_preflight(payload):
            return None, {"repo": "", "parent": ""}

        monkeypatch.setattr(A, "place_held", none)
        monkeypatch.setattr(SC, "preflight", ok_preflight)
        monkeypatch.setattr(SC, "_queue_checks", lambda *a: None)
        monkeypatch.setattr(SC, "_title_refusal", lambda t: None)
        monkeypatch.setattr(
            G, "admit", lambda key, intent="": (False, "memory is low", "memory")
        )
        rec = {"reason": "memory is low", "position": 1, "why": "memory"}
        monkeypatch.setattr(G, "gate_auto", lambda *a, **k: dict(rec))
        dropped = []
        monkeypatch.setattr(SC._pending, "add", lambda *a, **k: None)
        monkeypatch.setattr(SC._pending, "drop", lambda t: dropped.append(t))
        status, body = asyncio.run(SC.create_result(idea_payload(), auto="schedule"))
        assert calls == ["schedule"]
        assert status == 202 and body["queued"] is True and body["why"] == "memory"


# --------------------------------------------------------------------------- #
# Ideas: the picker starts an idea when a device has room
# --------------------------------------------------------------------------- #
class TestIdeas:
    def test_the_picker_starts_when_a_device_has_room(self):
        from backend.web.core import idea_backlog as ib

        ideas = [{"id": "i1", "status": "waiting", "text": "x", "order": 0}]
        usage = {"session": {"percent_used": 1}, "weekly": {"percent_used": 1}}
        settings = {"auto": True}
        for cap, picked in (
            ({"room": 0, "level": "low"}, None),
            ({"room": 0, "level": "low", "room_elsewhere": "mac-mini"}, "i1"),
            ({"room": None, "level": "critical", "room_elsewhere": "mac-mini"}, "i1"),
            ({"room": None, "level": "critical"}, None),
        ):
            pick, reason = ib.plan_tick(ideas, usage, cap, 0, False, settings, 1e9)
            assert pick == picked, (cap, reason)
            if picked:
                assert "mac-mini" in reason

    def test_capacity_asks_placement_only_when_full(self, monkeypatch):
        from backend.web.core import idea_backlog as ib
        from backend.web.core import launch_gate as G

        asked = []

        def elsewhere():
            asked.append(1)
            return "mac-mini"

        monkeypatch.setattr(A, "room_elsewhere", elsewhere)
        monkeypatch.setattr(G, "capacity", lambda: {"room": 2, "level": "ok"})
        assert "room_elsewhere" not in ib._capacity_now() and asked == []
        monkeypatch.setattr(G, "capacity", lambda: {"room": 0, "level": "low"})
        assert ib._capacity_now()["room_elsewhere"] == "mac-mini"

    def test_a_placed_idea_stays_started_while_its_device_cant_be_read(
        self, tmp_path, monkeypatch
    ):
        from backend.web.core import idea_backlog as ib

        monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
        added = ib.add("Tidy the README")
        iid = added["id"] if isinstance(added, dict) and "id" in added else None
        assert iid

        async def create(payload, auto):
            return 202, {"title": "mini::" + payload["title"], "placed": True}

        status, out = asyncio.run(ib.start_idea(iid, auto=True, create=create))
        assert status == 202 and out["session"].startswith("mini::")
        later = 1e12
        state = {"alive": None}
        monkeypatch.setattr(A, "placed_alive", lambda t: state["alive"])
        assert ib.reconcile(set(), gate_waiting=lambda t: False, now=later) == []
        state["alive"] = True
        assert ib.reconcile(set(), gate_waiting=lambda t: False, now=later) == []
        state["alive"] = False
        assert ib.reconcile(set(), gate_waiting=lambda t: False, now=later) == [iid]
