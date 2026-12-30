"""Target rules for moving a session to another computer (T-104; SPEC §13.1
"Where it goes"; docs/placement.md "Which devices may receive a move").

An AUTOMATIC move (the ladder's step 3) goes only to a device the person
switched on under "Can take sessions" whose memory reads ok, that has room,
is not on battery and has an account with room in the agent's pool; "Always
on" devices are preferred. A move the person asks for is not held to them.
Linking a device raises "Can <device> take sessions when this computer runs
low on memory?" exactly once; the answer is stored and respected.

Fake devices only (seeded exchange entries), tmp_path stores; nothing here
moves, sleeps or closes a session: the move itself is stubbed.
"""

from __future__ import annotations

import json

import pytest

from backend.web.core import placement as P
from backend.web.core import placement_caps as C
from backend.web.core import placement_exchange as X
from backend.web.core import placement_headroom as H
from backend.web.core import placement_log as L
from backend.web.core import placement_store as S


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_GATE_FILE", str(tmp_path / "placement_gate.json")
    )
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(X, "is_linked_key", lambda key: True)
    events = []
    from backend.web.core import events as _events

    monkeypatch.setattr(
        _events.BUS, "emit", lambda ev, **kw: events.append((ev, kw.get("data")))
    )
    _here(monkeypatch)
    C._reset_for_tests()
    X._reset_for_tests()
    yield events
    C._reset_for_tests()
    X._reset_for_tests()


def _headroom(level="ok", free_mb=12000, room=None, cores=4.0):
    return H.normalize(
        {
            "cpu": {"level": "ok", "free_cores": cores},
            "memory": {"free_mb": free_mb, "level": level},
            "room_for": room,
        }
    )


def _here(monkeypatch, **over):
    """This computer: short on memory, nobody's preferred target."""
    probes = {
        "os": lambda: {"system": "linux", "wsl": False, "arch": "x86_64"},
        "cores": lambda: 8,
        "ram_mb": lambda: 16000,
        "gpu": lambda: {"present": False, "on": None, "devices": []},
        "power": lambda: {"battery": False, "on_battery": False, "percent": None},
        "agents": lambda: [{"name": "claude", "installed": True, "signed_in": True}],
        "accounts": lambda: [],
        "usage": lambda: {},
        "pools": lambda: {},
        "repos": lambda: [{"key": "github.com/acme/api", "name": "api"}],
        "creds": lambda: {},
        "tools": lambda: [],
        "seat": lambda mode: {"here": False, "why": ""},
        "sessions": lambda: {"total": 6, "by_repo": {}},
        "identity": lambda: {"device": "laptop", "host": "studio-laptop"},
        "headroom": lambda: _headroom("low", free_mb=300, room=0, cores=0.5),
    }
    probes.update(over)
    monkeypatch.setattr(C, "PROBES", probes)


def _report(host, *, level="ok", free_mb=12000, room=None, battery=False, pools=None):
    return X.sanitize(
        {
            "host": host,
            "headroom": _headroom(level, free_mb=free_mb, room=room),
            "power": {"battery": battery, "on_battery": battery, "percent": 50},
            "agents": [{"name": "claude", "installed": True, "signed_in": True}],
            "repos": [{"key": "github.com/acme/api", "name": "api"}],
            "pools": pools if pools is not None else {},
            "sessions": {"total": 0, "by_repo": {}},
        }
    )


def _peer(key, host, **kw):
    X._set_for_tests(
        key,
        {
            "ok": True,
            "fetched_at": 9e12,
            "rtt_ms": 5,
            "supported": True,
            "host": host,
            "report": _report(host, **kw),
        },
    )


#: What the ladder's step 3 asks placement (placement_offload._task_for_row).
MOVE = {
    "prompt": "keep refactoring",
    "repo": "github.com/acme/api",
    "program": "claude",
    "spawned": True,
    "background": True,
    "placement_hints": {"heavy": True},
    "automatic_move": True,
}
#: The same session, moved by the person (Move to › Auto).
BY_HAND = {k: v for k, v in MOVE.items() if k != "automatic_move"}


def _row(d, device):
    return next(r for r in d["candidates"] if r["device"] == device)


# --------------------------------------------------------------------------- #
# Opted in: "Can take sessions"
# --------------------------------------------------------------------------- #
class TestOptIn:
    def test_a_device_not_opted_in_never_receives_an_automatic_move(self):
        _peer("mini", "mac-mini")
        d = P.advise(dict(MOVE))
        assert d["here"] is True  # nothing to move to: the ladder moves nothing
        row = _row(d, "mini")
        assert row["eligible"] is False
        assert row["excluded"] == (
            "is not switched on to take sessions (Can take sessions is off)"
        )
        assert row["takes"] is False

    def test_switched_on_it_does(self):
        _peer("mini", "mac-mini")
        S.update({"targets": {"mini": {"takes": True}}})
        d = P.advise(dict(MOVE))
        assert d["device"] == "mini" and not d["here"]
        assert _row(d, "mini")["takes"] is True

    def test_the_better_device_loses_when_it_is_not_opted_in(self):
        _peer("rig", "ML-Rig-2023", free_mb=60000)
        _peer("mini", "mac-mini", free_mb=9000)
        S.update({"targets": {"mini": {"takes": True}}})
        d = P.advise(dict(MOVE))
        assert d["device"] == "mini"
        assert _row(d, "rig")["eligible"] is False

    def test_the_person_can_still_move_there_by_hand(self):
        _peer("mini", "mac-mini")
        d = P.advise(dict(BY_HAND))
        assert d["device"] == "mini"

    def test_always_on_is_preferred_for_an_automatic_move(self):
        _peer("rig", "ML-Rig-2023", free_mb=13000)
        _peer("mini", "mac-mini", free_mb=12000)
        S.update(
            {
                "targets": {
                    "rig": {"takes": True},
                    "mini": {"takes": True, "always_on": True},
                }
            }
        )
        d = P.advise(dict(MOVE))
        assert d["device"] == "mini"
        assert any("always on" in w for _, w in _row(d, "mini")["factors"])
        # By hand, Always on adds nothing: the roomier device wins.
        assert P.advise(dict(BY_HAND))["device"] == "rig"


# --------------------------------------------------------------------------- #
# Memory ok, room, battery, pool room
# --------------------------------------------------------------------------- #
class TestTargetHealth:
    @pytest.mark.parametrize(
        "level,why",
        [
            ("low", "its memory is low"),
            ("critical", "its memory is critically low"),
            ("unknown", "its memory can't be read"),
        ],
    )
    def test_memory_not_ok_is_never_an_automatic_target(self, level, why):
        _peer("mini", "mac-mini", level=level)
        S.update({"targets": {"mini": {"takes": True}}})
        d = P.advise(dict(MOVE))
        assert d["here"] is True
        assert _row(d, "mini")["excluded"] == why

    def test_memory_not_ok_can_still_be_offered_when_the_person_asks(self):
        _peer("mini", "mac-mini", level="low")
        S.update({"targets": {"mini": {"takes": True}}})
        d = P.advise(dict(BY_HAND))
        assert d["device"] == "mini"
        assert _row(d, "mini")["eligible"] is True

    def test_no_room_excludes_it(self):
        _peer("mini", "mac-mini", room=0)
        S.update({"targets": {"mini": {"takes": True}}})
        row = _row(P.advise(dict(MOVE)), "mini")
        assert row["excluded"] == "has no room for another session"

    def test_on_battery_excludes_it(self):
        _peer("mini", "mac-mini", battery=True)
        S.update({"targets": {"mini": {"takes": True}}})
        row = _row(P.advise(dict(MOVE)), "mini")
        assert row["excluded"] == "is on battery"

    def test_no_pool_room_excludes_it_with_a_plain_reason(self):
        _peer(
            "mini",
            "mac-mini",
            pools={"claude": {"room": False, "why": "every account is at its limit"}},
        )
        S.update({"targets": {"mini": {"takes": True}}})
        d = P.advise(dict(MOVE))
        assert d["here"] is True
        assert _row(d, "mini")["excluded"] == (
            "has no Claude account with room: every account is at its limit"
        )

    def test_pool_room_for_another_agent_does_not_matter(self):
        _peer("mini", "mac-mini", pools={"codex": {"room": False, "why": "x"}})
        S.update({"targets": {"mini": {"takes": True}}})
        assert P.advise(dict(MOVE))["device"] == "mini"

    def test_an_unknown_pool_counts_as_room(self):
        _peer("mini", "mac-mini", pools={"claude": {"room": None, "why": ""}})
        S.update({"targets": {"mini": {"takes": True}}})
        assert P.advise(dict(MOVE))["device"] == "mini"

    def test_a_stale_report_is_offline(self):
        _peer("mini", "mac-mini")
        X._PEERS["mini"]["fetched_at"] = 1.0  # older than 120 s
        S.update({"targets": {"mini": {"takes": True}}})
        assert P.advise(dict(MOVE)) is None  # one device answers: nothing to pick
        cands = P.candidates()
        row = _row(P.decide(P.task_for(dict(MOVE), cands), cands), "mini")
        assert row["excluded"] == "is offline or not answering"

    def test_the_rule_order_says_the_first_thing_to_fix(self):
        rep = _report("mac-mini", level="low", room=0, battery=True)
        c = {"device": "mini", "report": rep, "takes": False}
        assert "Can take sessions is off" in P.auto_target_refusal(MOVE, c)
        c["takes"] = True
        assert P.auto_target_refusal(MOVE, c) == "its memory is low"


class TestPoolProbe:
    """This device's ``pools`` part, read through the pool's own chooser."""

    def _chooser(self, monkeypatch, got):
        from backend.providers import auth_profiles as ap
        from backend.providers import profile_home as ph

        seen = []
        monkeypatch.setattr(ap, "POOL_AGENTS", ("claude",))
        monkeypatch.setattr(ap, "pool", lambda agent: {"order": ["default"]})

        def fake(program, profile_id, now=None, automatic=False):
            seen.append((program, profile_id, automatic))
            return dict(got)

        monkeypatch.setattr(ph, "limit_swap_target", fake)
        return seen

    def test_room(self, monkeypatch):
        seen = self._chooser(monkeypatch, {"profile_id": "default", "skipped": {}})
        assert C.probe_pools() == {"claude": {"room": True, "why": ""}}
        # The whole pool, for automatic work (the kept account is skipped).
        assert seen == [("claude", C._ROOM_PROBE_ID, True)]

    def test_every_account_at_its_limit(self, monkeypatch):
        self._chooser(
            monkeypatch,
            {"profile_id": None, "skipped": {"default": "limit", "w": "limit"}},
        )
        assert C.probe_pools()["claude"] == {
            "room": False,
            "why": "every account is at its limit",
        }

    def test_mixed_causes(self, monkeypatch):
        self._chooser(
            monkeypatch,
            {"profile_id": None, "skipped": {"default": "limit", "w": "kept"}},
        )
        assert C.probe_pools()["claude"]["why"] == (
            "each account is at its limit or kept for sessions you start"
        )

    def test_could_not_check_is_unknown(self, monkeypatch):
        self._chooser(
            monkeypatch,
            {"profile_id": None, "skipped": {}, "reason": "Couldn't check the …"},
        )
        assert C.probe_pools()["claude"] == {"room": None, "why": ""}

    @pytest.mark.parametrize(
        "signed_in, want",
        [
            (True, {"room": None, "why": ""}),
            (False, {"room": False, "why": "no account is signed in"}),
            (None, {"room": False, "why": "no account is signed in"}),
        ],
    )
    def test_signed_in_with_no_account_in_the_pool(self, monkeypatch, signed_in, want):
        """An API key or a cloud's login is no pool account, but the agent
        IS signed in: not "no account is signed in"."""
        self._chooser(monkeypatch, {"profile_id": None, "skipped": {}, "reason": "One"})
        monkeypatch.setattr(
            C,
            "probe_agents",
            lambda: [{"name": "claude", "installed": True, "signed_in": signed_in}],
        )
        assert C.probe_pools()["claude"] == want

    def test_every_part_of_a_report_reaches_the_other_computer(self, monkeypatch):
        """What this computer reports and the cleaning of a received report
        name the same parts. ``starts`` was dropped there: every computer
        read as an older MindFlock, and no route or ticket ever travelled."""
        from backend.web.core import placement_apply as A

        _here(monkeypatch)
        sent = C.collect(fresh=True)
        got = X.sanitize(json.loads(json.dumps(sent)))
        assert set(sent) <= set(got)
        assert got["starts"] == list(A.STARTS)
        assert X.sanitize({})["starts"] == []
        assert X.sanitize({"starts": "route"})["starts"] == []

    def test_the_report_carries_it_and_the_exchange_keeps_it(self, monkeypatch):
        _here(
            monkeypatch,
            pools=lambda: {"claude": {"room": False, "why": "every account is x"}},
        )
        rep = C.collect(fresh=True)
        assert rep["pools"]["claude"]["room"] is False
        clean = X.sanitize(dict(rep, pools=dict(rep["pools"], evil=[1, 2])))
        assert clean["pools"] == {
            "claude": {"room": False, "why": "every account is x"}
        }


# --------------------------------------------------------------------------- #
# The ladder (placement_offload) holds its moves to the rules
# --------------------------------------------------------------------------- #
class TestLadder:
    CAND = [{"title": "suite", "background": True, "turn_idle": True}]

    def _world(self, monkeypatch):
        from backend.web.core import placement_handoff as Hd
        from backend.web.core import placement_offload as O

        O._reset_for_tests()
        rows = [
            {
                "title": "suite",
                "activity": "idle",
                "path": "",
                "program": "claude",
                "task": "keep refactoring",
            }
        ]
        monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
        # Nothing really moves: the move itself is a recorder, and the three
        # checks a real automatic move would make are stubbed anyway.
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)
        monkeypatch.setattr(Hd, "serving_ports", lambda title: [])
        monkeypatch.setattr(Hd, "_refuse_bundle_only", lambda *a, **k: None)
        # T-101: the ladder proposes only what may move by itself; here it may.
        monkeypatch.setattr(Hd, "stays", lambda title: "")
        started = []
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda title, device, **kw: started.append((title, device, kw))
            or {"ok": True},
        )
        return O, started

    def test_not_opted_in_means_no_move_and_no_proposal(self, monkeypatch):
        O, started = self._world(monkeypatch)
        _peer("mini", "mac-mini")
        assert O.consider(self.CAND, mode="on") == []
        assert O.consider(self.CAND, mode="ask") == []
        assert started == []

    def test_opted_in_moves_there(self, monkeypatch):
        O, started = self._world(monkeypatch)
        _peer("mini", "mac-mini")
        _peer("rig", "ML-Rig-2023", free_mb=60000)  # roomier, not opted in
        S.update({"targets": {"mini": {"takes": True}}})
        made = O.consider(self.CAND, mode="on")
        assert [m["device"] for m in made] == ["mini"]
        assert [(t, d, kw["auto"]) for t, d, kw in started] == [("suite", "mini", True)]

    def test_a_target_short_on_memory_is_not_proposed(self, monkeypatch):
        O, started = self._world(monkeypatch)
        _peer("mini", "mac-mini", level="low")
        S.update({"targets": {"mini": {"takes": True}}})
        assert O.consider(self.CAND, mode="ask") == []
        assert started == []


# --------------------------------------------------------------------------- #
# The one-time question
# --------------------------------------------------------------------------- #
QUESTION = "Can mac-mini take sessions when this computer runs short?"


class TestAskedOnce:
    def test_linking_a_device_asks_once_with_its_real_name(self, _isolated):
        events = _isolated
        assert P.takes_asks() == []
        _peer("mini", "mac-mini")
        asks = P.takes_asks(now=100.0)
        assert asks == [
            {
                "device": "mini",
                "label": "mac-mini",
                "question": QUESTION,
                "since": 100.0,
            }
        ]
        # Asked again (every reader asks): still the one question, raised once.
        assert P.takes_asks(now=200.0) == asks
        raised = [d for ev, d in events if ev == "placement.takes_asked"]
        assert raised == [{"device": "mini", "label": "mac-mini", "question": QUESTION}]
        assert [r["kind"] for r in L.rows(50) if r["kind"].startswith("takes.")] == [
            "takes.asked"
        ]

    def test_a_restart_does_not_raise_it_again(self, _isolated):
        events = _isolated
        _peer("mini", "mac-mini")
        P.takes_asks(now=100.0)
        S._CACHE.update(path="", mtime=-1.0, doc=None)  # a fresh process
        assert P.takes_asks(now=500.0)[0]["since"] == 100.0
        assert len([1 for ev, _ in events if ev == "placement.takes_asked"]) == 1

    def test_yes_is_stored_and_lets_automatic_moves_go_there(self):
        _peer("mini", "mac-mini")
        P.takes_asks()
        assert _row(P.advise(dict(MOVE)), "mini")["eligible"] is False
        got = P.answer_takes("mini", "yes")
        assert got["asked"]["answer"] == "yes" and got["target"]["takes"] is True
        assert P.takes_asks() == []  # answered: never asked again
        assert P.advise(dict(MOVE))["device"] == "mini"
        doc = json.loads(open(S.path()).read())
        assert doc["asked"]["mini"]["answer"] == "yes"
        assert doc["targets"]["mini"] == {"takes": True, "always_on": False}

    def test_not_now_is_stored_and_respected(self):
        _peer("mini", "mac-mini")
        P.takes_asks()
        got = P.answer_takes("mini", "no")
        assert got["asked"]["answer"] == "no" and got["target"]["takes"] is False
        assert P.takes_asks() == []
        assert P.advise(dict(MOVE))["here"] is True
        # Unlinked and linked again: the answer stands, no second question.
        X._reset_for_tests()
        assert P.takes_asks() == []
        _peer("mini", "mac-mini")
        assert P.takes_asks() == []

    def test_a_device_set_in_settings_first_is_not_asked(self):
        S.update({"targets": {"mini": {"takes": True}}})
        _peer("mini", "mac-mini")
        assert P.takes_asks() == []

    def test_switching_it_in_settings_closes_an_open_question(self):
        _peer("mini", "mac-mini")
        assert P.takes_asks()
        S.update({"targets": {"mini": {"always_on": True}}})
        assert P.takes_asks() == []
        assert S.target("mini") == {"takes": False, "always_on": True}

    def test_an_unlinked_device_is_not_asked_about(self, monkeypatch):
        monkeypatch.setattr(X, "is_linked_key", lambda key: False)
        _peer("mini", "mac-mini")
        assert P.takes_asks() == []
        assert "mini" not in S.load()["asked"]

    def test_bad_answers(self):
        _peer("mini", "mac-mini")
        P.takes_asks()
        with pytest.raises(ValueError):
            P.answer_takes("mini", "maybe")
        with pytest.raises(KeyError):
            P.answer_takes("never-seen", "yes")

    def test_the_answer_keeps_always_on(self):
        _peer("mini", "mac-mini")
        P.takes_asks()
        S._CACHE.update(path="", mtime=-1.0, doc=None)
        doc = S.load()
        doc["targets"] = {}
        S.save(doc)
        P.answer_takes("mini", "yes")
        S.update({"targets": {"mini": {"always_on": True}}})
        P.answer_takes("mini", "no")
        assert S.target("mini") == {"takes": False, "always_on": True}


class TestDecisionCard:
    def test_the_question_is_a_decision_card(self):
        from backend.web.core import decisions as D

        _peer("mini", "mac-mini")
        cards = P.takes_cards(now=1000.0)
        assert len(cards) == 1
        c = cards[0]
        assert c["kind"] == "device_takes" and c["band"] in D.BANDS
        assert c["headline"] == QUESTION
        assert c["session"] is None and c["subject"] == "mac-mini"
        assert (
            c["yes"]["label"] == "Yes, it can"
            and c["no"]["label"] == "No, keep them here"
        )
        assert D.acts(c, "yes") == [
            {
                "method": "POST",
                "path": "/api/placement/takes/mini",
                "json": {"answer": "yes"},
                "if_note": False,
            }
        ]
        assert D.acts(c, "no")[0]["json"] == {"answer": "no"}
        # The decisions list takes it as it is, and serves it without the plan.
        built = D.build([], [], now=1000.0, cards_in=cards)
        assert [x["id"] for x in built] == [c["id"]]
        assert "_acts" not in D.public(built[0])
        assert D.build([], [], now=1000.0, cards_in=cards, dismissed=[c["id"]]) == []

    def test_the_id_is_stable_for_the_life_of_the_ask(self):
        _peer("mini", "mac-mini")
        a = P.takes_cards(now=1000.0)[0]["id"]
        assert P.takes_cards(now=5000.0)[0]["id"] == a
        P.answer_takes("mini", "yes")
        assert P.takes_cards() == []


class TestApi:
    def _client(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        from backend.web.core import auth as _auth
        from backend.web.routes import placement as R

        app = FastAPI()
        app.include_router(R.router)
        app.dependency_overrides[_auth.configure_allowed] = lambda: True
        return TestClient(app)

    def test_list_and_answer(self):
        _peer("mini", "mac-mini")
        c = self._client()
        got = c.get("/api/placement/takes").json()
        assert [a["question"] for a in got["asks"]] == [QUESTION]
        assert got["targets"] == {}
        r = c.post("/api/placement/takes/mini", json={"answer": "yes"})
        assert r.status_code == 200 and r.json()["target"]["takes"] is True
        assert c.get("/api/placement/takes").json() == {
            "asks": [],
            "targets": {"mini": {"takes": True, "always_on": False}},
        }
        assert (
            c.post("/api/placement/takes/mini", json={"answer": "?"}).status_code == 400
        )
        assert (
            c.post("/api/placement/takes/nope", json={"answer": "no"}).status_code
            == 404
        )

    def test_settings_put_sets_the_switches(self):
        c = self._client()
        r = c.put(
            "/api/placement/settings",
            json={"targets": {"mini": {"takes": True, "always_on": True}}},
        )
        assert r.json()["targets"] == {"mini": {"takes": True, "always_on": True}}
        r = c.put("/api/placement/settings", json={"targets": {"mini": None}})
        assert r.json()["targets"] == {}

    def test_asked_is_not_settable_through_settings(self):
        c = self._client()
        r = c.put(
            "/api/placement/settings",
            json={"asked": {"mini": {"at": 1, "answer": "yes"}}},
        )
        assert r.json()["asked"] == {}


# --------------------------------------------------------------------------- #
# The gate's "not again for an hour" outlives a restart
# --------------------------------------------------------------------------- #
class TestGateDeclined:
    def test_a_declined_start_is_written_down_and_read_back(self, monkeypatch):
        import time

        monkeypatch.setattr(P, "_GATE_DECLINED", {})
        monkeypatch.setattr(P, "_GATE_LOADED", {"done": False})
        now = time.time()
        P._gate_decline("w", now)
        assert S.gate_declined(now + 10) == {"w": now}
        # A restart: memory empty, the file still says no.
        monkeypatch.setattr(P, "_GATE_DECLINED", {})
        monkeypatch.setattr(P, "_GATE_LOADED", {"done": False})
        assert P._gate_declined_at("w", now + 10) == now
        assert S.gate_declined(now + 3601) == {}

    def test_rename_keeps_the_mark(self):
        import time

        now = time.time()
        S.save_gate_declined({"old": now}, now)
        S.rename_gate_declined("old", "new")
        assert S.gate_declined(now) == {"new": now}

    def test_a_bad_file_reads_as_empty(self):
        with open(S.gate_path(), "w") as f:
            f.write("{nope")
        assert S.gate_declined(0.0) == {}


class TestStoreClean:
    def test_bad_values_become_defaults(self):
        doc = S.clean(
            {
                "targets": {
                    "Mini": {"takes": "yes", "always_on": True},
                    "bad key!": {"takes": True},
                },
                "asked": {"mini": {"at": "x", "answer": "perhaps", "label": "a\nb"}},
            }
        )
        assert doc["targets"] == {"mini": {"takes": False, "always_on": True}}
        assert doc["asked"] == {
            "mini": {"at": 0.0, "answer": "", "answered_at": 0.0, "label": "ab"}
        }
        assert S.load()["auto_move"] == "ask"  # the default stays "ask"


def test_the_card_answers_through_the_decisions_route(monkeypatch):
    """Yes on the card (POST /api/decisions/{id}/yes) runs the card's own
    call on this app: the answer is stored and the card is gone."""
    import time

    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.core import decisions as D

    # Only this card in the list (never the live server's sessions).
    monkeypatch.setattr(
        D,
        "decisions",
        lambda session="": D.build([], [], now=time.time(), cards_in=P.takes_cards()),
    )
    monkeypatch.setattr(D, "poke", lambda: None)
    _peer("mini", "mac-mini")
    client = TestClient(server.app)
    cards = client.get("/api/decisions").json()["cards"]
    assert [c["headline"] for c in cards] == [QUESTION]
    r = client.post("/api/decisions/%s/yes" % cards[0]["id"], json={})
    assert r.status_code == 200, r.text
    assert r.json()["steps"] == [{"path": "/api/placement/takes/mini", "status": 200}]
    assert S.target("mini")["takes"] is True
    assert S.load()["asked"]["mini"]["answer"] == "yes"
    assert client.get("/api/decisions").json()["cards"] == []
