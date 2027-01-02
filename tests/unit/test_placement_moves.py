"""Moves, proposals and cooldowns outlive a restart (core.placement_moves,
T-105, SPEC §13.1).

A "restart" here is what a new process starts with: every in-memory dict of
core.placement_handoff and core.placement_offload emptied
(``_reset_for_tests``), then read back from ``placement_moves.json`` in
tmp_path. Nothing moves, sleeps or closes a real session: the move runs
against test_placement_handoff's fake world, and the other device is a fake
``post_json``.
"""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L
from backend.web.core import placement_moves as M
from backend.web.core import placement_offload as O
from tests.unit.test_placement_handoff import _World


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_MOVES_FILE", str(tmp_path / "placement_moves.json")
    )
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(Hd, "_tmux_activity", lambda name: None)
    # The sessions these proposals name are here (T-105 drops a gone one's).
    monkeypatch.setattr(O, "_session_gone", lambda title: False)
    _restart()
    yield
    _restart()


def _restart():
    """What a new server process starts with: nothing in memory."""
    Hd._reset_for_tests()
    O._reset_for_tests()


def _file(tmp_path):
    return json.loads((tmp_path / "placement_moves.json").read_text())


def _write(tmp_path, doc):
    (tmp_path / "placement_moves.json").write_text(
        doc if isinstance(doc, str) else json.dumps(doc)
    )


def _fake_other_device(monkeypatch):
    """The device the session went to: answers the move back as done."""
    from backend.web.core import remote as R
    from backend.web.core import send_session as SS

    calls = []

    async def post_json(dev, path, body, timeout=0):
        calls.append((dev["key"], path, body))
        return 200, {"state": "done", "title": "build"}

    monkeypatch.setattr(R, "post_json", post_json)
    monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})
    monkeypatch.setattr(SS, "resolve_device", lambda d: {"key": d, "host": "ML-Rig"})
    return calls


# --------------------------------------------------------------------------- #
# Move it back
# --------------------------------------------------------------------------- #
class TestMoveItBack:
    def test_a_finished_move_survives_a_restart_and_moves_back(
        self, tmp_path, monkeypatch
    ):
        w = _World(tmp_path, monkeypatch)
        res = w.move(reason="this computer is short on memory")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        mid = res["id"]
        assert mid in _file(tmp_path)["done"]

        _restart()
        assert Hd._DONE == {}
        listed = Hd.moves()
        assert [m["id"] for m in listed] == [mid]
        assert listed[0]["state"] == "done" and listed[0]["device"] == "rig"

        calls = _fake_other_device(monkeypatch)
        got = asyncio.run(Hd.undo(mid))
        assert got["ok"] is True, got
        dev, path, body = calls[0]
        assert dev == "rig" and path == "/api/instances/build/handoff"
        assert body["device"] == "laptop" and body["reason"] == "moved back (undo)"
        assert L.rows()[0]["kind"] == "move.undone"

    def test_move_it_back_over_the_routes_after_a_restart(self, tmp_path, monkeypatch):
        """What the device chip calls: the moves list, then undo."""
        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        from fastapi.testclient import TestClient

        from backend.web import server

        w = _World(tmp_path, monkeypatch)
        mid = w.move()["id"]
        _restart()

        c = TestClient(server.app)
        r = c.get("/api/placement/moves")
        assert r.status_code == 200
        assert [m["id"] for m in r.json()["moves"]] == [mid]
        calls = _fake_other_device(monkeypatch)
        r = c.post("/api/placement/moves/%s/undo" % mid, json={})
        assert r.status_code == 200 and r.json()["ok"] is True, r.text
        assert calls and calls[0][1] == "/api/instances/build/handoff"

    def test_a_rolled_back_move_is_listed_but_never_undone(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch, verify="the device said no")
        res = w.move()
        assert res["state"] == "rolled_back"
        _restart()
        assert Hd.move_by_id(res["id"])["state"] == "rolled_back"
        got = asyncio.run(Hd.undo(res["id"]))
        assert got["ok"] is False and "did not finish" in got["error"]

    def test_a_move_a_restart_resolved_as_done_offers_move_it_back(
        self, tmp_path, monkeypatch
    ):
        """Closed here, then the restart: the copy there lives, and Move it
        back is offered as after any move."""
        _write(
            tmp_path,
            {
                "build": {
                    "id": "abc123abc123",
                    "title": "build",
                    "device": "rig",
                    "remote_title": "build",
                    "closing": True,
                    "state": "running",
                    "started": time.time() - 60,
                }
            },
        )

        async def resolve(m):
            return {"title": m["title"], "state": "done", "reason": "lives on rig"}

        monkeypatch.setattr(Hd, "_resolve_one", resolve)
        out = asyncio.run(Hd.recover())
        assert out[0]["state"] == "done"
        doc = _file(tmp_path)
        assert doc["running"] == {} and "abc123abc123" in doc["done"]
        _restart()
        m = Hd.move_by_id("abc123abc123")
        assert m["state"] == "done" and m["remote_title"] == "build"

    def test_a_move_a_restart_rolled_back_is_listed_too(self, tmp_path, monkeypatch):
        """The sending computer stopped mid-move, and its restart rolled the
        move back: the moves list says so, as for a move rolled back while
        running (a disk walk found it silent), and it is never undone."""
        _write(
            tmp_path,
            {
                "sent": {
                    "id": "def456def456",
                    "title": "sent",
                    "device": "rig",
                    "remote_title": "sent",
                    "state": "running",
                    "started": time.time() - 60,
                }
            },
        )
        words = "the move was cut short — sent stays here, nothing lost"

        async def resolve(m):
            return {"title": m["title"], "state": "rolled_back", "reason": words}

        monkeypatch.setattr(Hd, "_resolve_one", resolve)
        out = asyncio.run(Hd.recover())
        assert out[0]["state"] == "rolled_back"
        doc = _file(tmp_path)
        assert doc["running"] == {} and "def456def456" in doc["done"]
        _restart()
        m = Hd.move_by_id("def456def456")
        assert m["state"] == "rolled_back" and m["error"] == words
        got = asyncio.run(Hd.undo("def456def456"))
        assert got["ok"] is False and "did not finish" in got["error"]

    def test_the_newest_hundred_are_kept(self, tmp_path):
        now = time.time()
        _write(
            tmp_path,
            {
                "version": 2,
                "done": {
                    "m%03d"
                    % i: {"title": "s%d" % i, "state": "done", "started": now + i}
                    for i in range(130)
                },
            },
        )
        done = M.read()["done"]
        assert len(done) == 100 and "m129" in done and "m029" not in done


# --------------------------------------------------------------------------- #
# Proposals and cooldowns
# --------------------------------------------------------------------------- #
CAND = [{"title": "suite", "background": True, "turn_idle": True}]


@pytest.fixture
def offload(monkeypatch):
    from backend.web.core import events
    from backend.web.core import placement as P

    rows = [{"title": "suite", "activity": "idle", "path": "/r", "program": "claude"}]
    monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
    monkeypatch.setattr(
        P,
        "advise",
        lambda task: {
            "device": "rig",
            "label": "ML-Rig-2023",
            "here": False,
            "blocked": False,
            "reason": "Auto → ML-Rig-2023: 12 free cores",
        },
    )
    moved = []
    monkeypatch.setattr(
        Hd,
        "start_background",
        lambda t, d, **kw: moved.append((t, d, kw)) or {"state": "running"},
    )
    monkeypatch.setattr(Hd, "checks", lambda t, unchecked_ok=False: (None, {}))
    # T-101: the ladder proposes only what may move by itself; here it may.
    monkeypatch.setattr(Hd, "stays", lambda title: "")
    monkeypatch.setattr(events.BUS, "emit", lambda ev, **kw: None)
    return SimpleNamespace(moved=moved)


class TestProposalsAndCooldowns:
    def test_an_open_proposal_survives_a_restart_and_a_click_moves(
        self, tmp_path, offload
    ):
        made = O.consider(CAND, mode="ask")
        pid = made[0]["id"]
        doc = _file(tmp_path)
        assert pid in doc["proposals"] and "suite" in doc["recent"]

        _restart()
        assert O._PROPOSALS == {} and O._RECENT == {}
        props = O.proposals()
        assert [p["id"] for p in props] == [pid]
        assert props[0]["title"] == "suite" and props[0]["device"] == "rig"
        # The cooldown came back too: not proposed a second time.
        assert O.consider(CAND, mode="ask") == []

        O.accept(pid)
        assert offload.moved and offload.moved[0][:2] == ("suite", "rig")
        assert offload.moved[0][2]["auto"] is False
        _restart()
        assert O.proposals() == []  # accepted stays accepted
        assert M.read()["last_move"] > 0

    def test_a_dismissed_proposal_stays_dismissed(self, tmp_path, offload):
        pid = O.consider(CAND, mode="ask")[0]["id"]
        _restart()
        assert O.dismiss(pid) is True
        _restart()
        assert O.proposals() == []
        assert "suite" in _file(tmp_path)["recent"]  # still cooling down

    def test_an_automatic_move_paces_across_a_restart(self, tmp_path, offload):
        O.consider(CAND, mode="on")
        assert len(offload.moved) == 1
        _restart()
        other = [dict(CAND[0], title="docs")]
        assert O.consider(other, mode="on") == []  # within PACE of the last
        assert len(offload.moved) == 1

    def test_expired_cooldowns_are_dropped(self, tmp_path, offload):
        long_ago = time.time() - O.COOLDOWN - 5
        _write(
            tmp_path,
            {
                "version": 2,
                "recent": {"suite": long_ago, "fresh": time.time() - 10},
                "last_move": time.time() - O.PACE - 5,
            },
        )
        doc = M.read()
        assert doc["recent"].keys() == {"fresh"} and doc["last_move"] == 0.0
        made = O.consider(CAND, mode="ask")
        assert made and made[0]["title"] == "suite"
        assert set(_file(tmp_path)["recent"]) == {"suite", "fresh"}

    def test_a_rename_keeps_the_proposal_and_the_cooldown(self, tmp_path, offload):
        from backend.web.core import rename

        pid = O.consider(CAND, mode="ask")[0]["id"]
        _restart()
        step = next(s for s in rename.REGISTRY if s.name == "placement moves")
        assert "placement_moves.json" in step.files
        step.rename("suite", "suite-2")
        assert O.proposals()[0]["title"] == "suite-2"
        _restart()
        doc = _file(tmp_path)
        assert doc["proposals"][pid]["title"] == "suite-2"
        assert "suite-2" in doc["recent"] and "suite" not in doc["recent"]


class TestProposalsExpire:
    """PR 580 item 7: a written-down proposal does not stand forever, and
    accepting it re-checks the device it named."""

    def _kinds(self):
        return [r["kind"] for r in L.rows()]

    def test_one_past_the_cooldown_goes_even_after_a_restart(self, tmp_path, offload):
        pid = O.consider(CAND, mode="ask")[0]["id"]
        _restart()
        doc = _file(tmp_path)
        doc["proposals"][pid]["at"] = time.time() - O.COOLDOWN - 1
        (tmp_path / "placement_moves.json").write_text(json.dumps(doc))
        assert O.proposals() == []
        assert _file(tmp_path)["proposals"] == {}
        assert "move.expired" in self._kinds()
        assert O.accept(pid) is None and offload.moved == []

    def test_one_whose_session_is_gone_goes(self, tmp_path, offload, monkeypatch):
        pid = O.consider(CAND, mode="ask")[0]["id"]
        assert [p["id"] for p in O.proposals()] == [pid]
        monkeypatch.setattr(O, "_session_gone", lambda title: title == "suite")
        assert O.accept(pid) is None and offload.moved == []
        assert O.proposals() == [] and _file(tmp_path)["proposals"] == {}

    def test_the_memory_episode_closing_drops_its_proposals(
        self, tmp_path, offload, monkeypatch
    ):
        from backend.web.core import memory_episode as E

        ep = E.Episodes(
            str(tmp_path / "episodes.json"),
            emit=lambda *a, **k: None,
            here=lambda: "me",
        )
        now = time.time()
        ep.observe("low", now)
        mem = O.consider(CAND, mode="ask", cause="this computer is short on memory")[0]
        ep.on_event({"event": "placement.move_proposed", "ts": now, "data": dict(mem)})
        # A CPU proposal is not the episode's: it stays.
        cpu = O._propose(
            "other",
            {"device": "rig", "label": "rig"},
            "this machine is overloaded",
            now,
        )
        ep.observe("ok", now + 1)
        assert {p["id"] for p in O.proposals()} == {mem["id"], cpu["id"]}
        closed = ep.observe("ok", now + 1 + E.EASE_SECONDS)
        assert closed is not None
        assert [p["id"] for p in O.proposals()] == [cpu["id"]]
        assert list(_file(tmp_path)["proposals"]) == [cpu["id"]]

    def test_accept_rechecks_the_device_and_refuses_plainly(
        self, tmp_path, offload, monkeypatch
    ):
        from backend.web.core import placement as P

        pid = O.consider(CAND, mode="ask")[0]["id"]
        monkeypatch.setattr(
            Hd, "checks", lambda t, unchecked_ok=False: (SimpleNamespace(), {})
        )
        # rig is still there but now on battery (the real target rules).
        monkeypatch.setattr(
            P,
            "candidates",
            lambda: [{"device": "rig", "here": False, "linked": True}],
        )
        monkeypatch.setattr(P, "auto_target_refusal", lambda task, c: "is on battery")
        got = O.accept(pid)
        assert got["state"] == "refused" and got["code"] == "target_refused"
        assert (
            got["error"] == "Not moved: ML-Rig-2023 is on battery, so suite stays here"
        )
        assert offload.moved == []
        assert O.proposals() == [] and "move.refused" in self._kinds()

    def test_accept_moves_when_the_device_still_takes_it(self, offload, monkeypatch):
        from backend.web.core import placement as P

        pid = O.consider(CAND, mode="ask")[0]["id"]
        monkeypatch.setattr(
            Hd, "checks", lambda t, unchecked_ok=False: (SimpleNamespace(), {})
        )
        monkeypatch.setattr(
            P,
            "candidates",
            lambda: [{"device": "rig", "here": False, "linked": True}],
        )
        monkeypatch.setattr(P, "auto_target_refusal", lambda task, c: "")
        assert O.accept(pid)["state"] == "running"
        assert offload.moved[0][:2] == ("suite", "rig")

    def test_the_route_answers_a_refused_accept_with_409(self, offload, monkeypatch):
        from fastapi.testclient import TestClient

        from backend.web import server

        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        pid = O.consider(CAND, mode="ask")[0]["id"]
        monkeypatch.setattr(
            Hd, "checks", lambda t, unchecked_ok=False: (SimpleNamespace(), {})
        )

        def refuse(inst, title, dev, run):
            raise Hd.Refusal(
                409, "target_refused", "x", label="ML-Rig-2023", why="is offline"
            )

        monkeypatch.setattr(Hd, "_refuse_target", refuse)
        r = TestClient(server.app).post("/api/placement/proposals/%s/accept" % pid)
        assert r.status_code == 409 and r.json()["code"] == "target_refused"
        assert "ML-Rig-2023 is offline" in r.json()["error"]


# --------------------------------------------------------------------------- #
# "Gone" only from a session list that is known (lead's #580 item 6)
# --------------------------------------------------------------------------- #
_REAL_SESSION_GONE = O._session_gone


class TestGoneNeedsAKnownSessionList:
    """``expire`` drops a proposal whose session is not in the engine. An
    engine whose saved sessions could not be read (state.json unreadable at
    boot) starts with an empty list: that is "unknown", and so is an empty
    list before this process has seen a session at all. Neither drops a
    proposal; only the age rule does."""

    @pytest.fixture
    def engine(self, monkeypatch):
        monkeypatch.setattr(O, "_session_gone", _REAL_SESSION_GONE)
        eng = SimpleNamespace(instances={}, instances_loaded=True)
        monkeypatch.setattr(Hd, "_srv", lambda: SimpleNamespace(ENGINE=eng))
        return eng

    def _propose(self, title, at=None):
        return O._propose(
            title,
            {"device": "rig", "label": "rig"},
            "this computer is short on memory",
            time.time() if at is None else at,
        )["id"]

    def _open(self):
        with O._LOCK:
            return sorted(p["title"] for p in O._PROPOSALS.values())

    def test_an_empty_list_at_boot_drops_nothing(self, engine):
        self._propose("suite")
        assert O.expire() == 0 and self._open() == ["suite"]
        # The list is known once it holds a session: now suite is gone.
        engine.instances["other"] = object()
        assert O.expire() == 1 and self._open() == []
        # From then on an empty list is real: every session was closed.
        engine.instances.clear()
        self._propose("later")
        assert O.expire() == 1 and self._open() == []

    def test_an_unread_list_drops_nothing_even_with_sessions(self, engine):
        engine.instances_loaded = False
        engine.instances["other"] = object()
        self._propose("suite")
        assert O.expire() == 0 and self._open() == ["suite"]

    def test_the_age_rule_still_holds_on_an_unknown_list(self, engine):
        engine.instances_loaded = False
        self._propose("suite", at=time.time() - O.COOLDOWN - 1)
        assert O.expire() == 1 and self._open() == []

    def test_a_restart_with_an_empty_list_keeps_the_written_proposals(
        self, tmp_path, engine
    ):
        self._propose("suite")
        M.save_offload()  # written down, as consider() does
        _restart()  # a new process: nothing in memory, nothing seen yet
        assert [p["title"] for p in O.proposals()] == ["suite"]
        assert [p["title"] for p in _file(tmp_path)["proposals"].values()] == ["suite"]

    def test_the_engine_says_whether_it_read_its_sessions(self, tmp_path, monkeypatch):
        from backend.web.core import engine as E

        monkeypatch.setenv("HOME", str(tmp_path))

        class _State:
            tombstones: dict = {}

            def __init__(self, raw):
                self.raw = raw

            def GetInstances(self):
                if isinstance(self.raw, Exception):
                    raise self.raw
                return self.raw

        for raw, loaded in (
            ("[]", True),
            (b"[]", True),
            ("{not json", False),
            (OSError("unreadable"), False),
        ):
            monkeypatch.setattr(E.config, "LoadState", lambda raw=raw: _State(raw))
            eng = E.Engine()
            assert eng.instances == {} and eng.instances_loaded is loaded, raw


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
class TestTheFile:
    def test_a_missing_file_is_empty(self, tmp_path):
        assert not (tmp_path / "placement_moves.json").exists()
        assert M.read() == {
            "running": {},
            "done": {},
            "proposals": {},
            "recent": {},
            "last_move": 0.0,
        }
        assert Hd.moves() == [] and O.proposals() == []

    @pytest.mark.parametrize(
        "raw",
        [
            "{not json",
            "\x00\x01\x02",
            "[1, 2, 3]",
            "null",
            json.dumps({"version": 2, "done": [1], "proposals": "x", "recent": 5}),
        ],
    )
    def test_a_corrupt_file_is_survived(self, tmp_path, raw):
        _write(tmp_path, raw)
        assert Hd.moves() == [] and O.proposals() == []
        M.save(recent={"suite": time.time()})
        doc = _file(tmp_path)
        assert doc["version"] == M.VERSION and "suite" in doc["recent"]

    def test_bad_entries_are_dropped_and_good_ones_kept(self, tmp_path):
        now = time.time()
        _write(
            tmp_path,
            {
                "version": 2,
                "done": {
                    "ok1": {"title": "a", "state": "done", "started": now},
                    "bad1": "not a move",
                    "bad2": {"state": "done"},
                    "bad3": {"title": "b", "started": "yesterday"},
                },
                "proposals": {
                    "p1": {"title": "a", "device": "rig", "at": now},
                    "p2": {"title": "b", "device": "rig"},
                    "p3": {"title": "", "device": "rig", "at": now},
                    "p4": {"title": "c", "at": now},
                },
                "recent": {"a": now, "b": "soon", "c": None},
            },
        )
        doc = M.read()
        assert set(doc["done"]) == {"ok1"}
        assert set(doc["proposals"]) == {"p1"}
        assert doc["proposals"]["p1"]["label"] == "rig"  # filled in
        assert set(doc["recent"]) == {"a"}
        assert [p["id"] for p in O.proposals()] == ["p1"]

    def test_a_file_from_before_reads_as_moves_under_way(self, tmp_path):
        """Before 1.0 the file was title → running move: a restart still
        resolves them, and writing the finished moves keeps them."""
        old = {"build": {"id": "abc123abc123", "title": "build", "device": "rig"}}
        _write(tmp_path, old)
        assert M.read()["running"] == old
        assert Hd._pending() == old
        M.save(done={"m1": {"title": "x", "state": "done", "started": 1.0}})
        doc = _file(tmp_path)
        assert doc["running"] == old and "m1" in doc["done"]

    def test_each_section_write_keeps_the_others(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        mid = w.move()["id"]
        with O._LOCK:
            O._PROPOSALS["p1"] = {"id": "p1", "title": "x", "device": "rig", "at": 1.0}
        O._RECENT["x"] = time.time()
        M.save_offload()
        with Hd._LOCK:
            Hd._persist()  # the moves under way: none now
        doc = _file(tmp_path)
        assert mid in doc["done"] and "p1" in doc["proposals"]
        assert "x" in doc["recent"] and doc["running"] == {}

    def test_a_write_before_the_load_keeps_what_was_written_down(self, tmp_path):
        now = time.time()
        _write(
            tmp_path,
            {"version": 2, "done": {"old": {"title": "a", "started": now - 5}}},
        )
        # Not loaded yet in this process: the new one joins the old one.
        M.save(done={"new": {"title": "b", "started": now}})
        assert set(_file(tmp_path)["done"]) == {"old", "new"}
        assert {m["id"] for m in Hd.moves()} == {"old", "new"}


class TestTwoProcessesOnOneHome:
    """Second read m10: two servers on one MindFlock home write this file."""

    def test_a_write_waits_for_the_other_processs_file_lock(self, tmp_path):
        import os
        import threading

        from backend import compat

        p = tmp_path / "placement_moves.json"
        # Another process holding the lock (flock conflicts across open
        # file descriptions, so a second fd here stands in for it).
        fd = os.open(str(p) + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        compat.flock(fd, compat.LOCK_EX)
        t = threading.Thread(
            target=M.save, kwargs={"running": {"b": {"id": "m2", "title": "b"}}}
        )
        try:
            t.start()
            t.join(0.5)
            assert t.is_alive() and not p.exists()  # it waits its turn
        finally:
            compat.flock(fd, compat.LOCK_UN)
            os.close(fd)
        t.join(5)
        assert not t.is_alive() and "b" in _file(tmp_path)["running"]

    def test_each_write_goes_through_a_temp_file_of_its_own(
        self, tmp_path, monkeypatch
    ):
        import os

        p = str(tmp_path / "placement_moves.json")
        real_replace = os.replace
        used = []

        def replace(src, dst):
            used.append(str(src))
            return real_replace(src, dst)

        monkeypatch.setattr(os, "replace", replace)
        M.save(running={"a": {"id": "m1", "title": "a"}})
        M.save(recent={"a": time.time()})
        assert len(used) == 2 and len(set(used)) == 2
        assert p + ".tmp" not in used  # a fixed name two writers would share
        assert all(os.path.dirname(u) == str(tmp_path) for u in used)
        left = sorted(f for f in os.listdir(tmp_path) if f.endswith(".tmp"))
        assert left == []
        assert "a" in _file(tmp_path)["running"] and "a" in _file(tmp_path)["recent"]


# --------------------------------------------------------------------------- #
# Why a session stays (This computer's Biggest sessions here, T-109)
# --------------------------------------------------------------------------- #
class TestStays:
    def _client(self, monkeypatch):
        from fastapi.testclient import TestClient

        from backend.web import server

        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        return TestClient(server.app)

    def test_each_named_session_gets_its_words(self, monkeypatch):
        words = {"web": "dev server on :5173", "suite": ""}
        monkeypatch.setattr(Hd, "stays", lambda t: words[t])
        r = self._client(monkeypatch).get(
            "/api/placement/stays", params=[("title", "web"), ("title", "suite")]
        )
        assert r.status_code == 200, r.text
        assert r.json() == {"stays": {"web": "dev server on :5173", "suite": ""}}

    def test_a_check_that_fails_reads_as_staying(self, monkeypatch):
        def boom(t):
            raise RuntimeError("git broke")

        monkeypatch.setattr(Hd, "stays", boom)
        r = self._client(monkeypatch).get("/api/placement/stays?title=web")
        assert r.json()["stays"]["web"] == "couldn't check it (git broke)"

    def test_at_most_eight_and_no_repeats(self, monkeypatch):
        seen = []
        monkeypatch.setattr(Hd, "stays", lambda t: seen.append(t) or "")
        names = [("title", "s%d" % (i % 10)) for i in range(20)]
        r = self._client(monkeypatch).get("/api/placement/stays", params=names)
        assert list(r.json()["stays"]) == ["s%d" % i for i in range(8)]
        assert seen == ["s%d" % i for i in range(8)]

    def test_none_named_is_empty(self, monkeypatch):
        r = self._client(monkeypatch).get("/api/placement/stays")
        assert r.json() == {"stays": {}}
