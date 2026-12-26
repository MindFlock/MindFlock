"""The once-only starts under an independent reading: a start never runs
twice, whatever overlaps (docs/placement.md "One start, never twice").

1. A settle round acts on each record as it is NOW, not as the round first
   read it: a person's Start it here, or a send that ended, meanwhile is
   never started here a second time.
2. Bookkeeping after the device answered (a disk error) never leads to a
   second start.
3. A restart of this server in the middle of a send: the idea finds the
   session its start became, and is not put back in line.
4. "Did it start here?" on the receiving device goes by the title the
   session was really made under, never the name the request asked for; an
   older device's list is read before the create.
5. A store that can't be read is not an empty store.
6. A repeat send's refusal says nothing about the first try.

The other device is test_placement_held_once.Mini (the real receipt store
and receiving functions in this process); fakes and tmp files only.
"""

from __future__ import annotations

import asyncio
import builtins
import json
import time

import pytest

from backend.web import server
from backend.web.core import idea_backlog as IB
from backend.web.core import remote
from backend.web.core import send_session as S
from backend.web.core import session_create as SC
from tests.unit.test_placement_held_once import (  # noqa: F401
    A,
    Mini,
    P,
    R,
    SI,
    _isolated,
    idea_payload,
    run,
    settle,
)


def rec(rid, name, **kw):
    r = dict(
        id=rid,
        device="mini",
        label="mac-mini",
        name=name,
        task=name,
        payload=dict(idea_payload(), title=name),
        kind="schedule",
        how="held",
        state="unknown",
        since=1.0,
        before=[],
    )
    r.update(kw)
    return r


def _auto(monkeypatch):
    monkeypatch.setattr(
        P,
        "advise",
        lambda p: {
            "device": "mini",
            "label": "mac-mini",
            "here": False,
            "reason": "r",
            "needs": {},
            "candidates": [],
        },
    )


# --------------------------------------------------------------------------- #
# 1. A settle round reads each record again once it holds it
# --------------------------------------------------------------------------- #
class TestRoundReadsNow:
    def test_start_here_pressed_while_the_round_asks_about_another(self, monkeypatch):
        m = Mini(monkeypatch)
        a, b = SI.new_place_id(), SI.new_place_id()
        A._unsettled_put(rec(a, "one"))
        A._unsettled_put(rec(b, "two"))
        real = m.get_json

        async def go():
            asked, resume = asyncio.Event(), asyncio.Event()

            async def slow(dev, path, timeout=3.0, **kw):
                if path.endswith(a) and not asked.is_set():
                    asked.set()
                    await resume.wait()
                return await real(dev, path, timeout, **kw)

            monkeypatch.setattr(R, "get_json", slow)
            t = asyncio.create_task(A.settle_once())
            await asked.wait()
            status, _ = await A.start_here(b)
            assert status == 202
            resume.set()
            await t

        asyncio.run(go())
        titles = [p["title"] for p, _ in m.here]
        assert titles.count("two") == 1, titles

    def test_a_send_refused_while_the_round_runs_is_not_started_twice(
        self, monkeypatch
    ):
        m = Mini(monkeypatch)
        a = SI.new_place_id()
        A._unsettled_put(rec(a, "one"))
        realg, realp = m.get_json, m.post_json

        async def go():
            posted, asked, r1, r2 = (asyncio.Event() for _ in range(4))

            async def g(dev, path, timeout=3.0, **kw):
                if path.endswith(a) and not asked.is_set():
                    asked.set()
                    await r1.wait()
                return await realg(dev, path, timeout, **kw)

            async def p(dev, path, body, timeout=10.0, **kw):
                if path == "/api/instances":
                    posted.set()
                    await r2.wait()
                    return 400, {"error": "bad"}
                return await realp(dev, path, body, timeout, **kw)

            monkeypatch.setattr(R, "get_json", g)
            monkeypatch.setattr(R, "post_json", p)
            send = asyncio.create_task(A.place_held(idea_payload(), kind="schedule"))
            await posted.wait()
            t = asyncio.create_task(A.settle_once())
            await asked.wait()
            r2.set()
            resp = await send
            r1.set()
            await t
            return resp

        assert asyncio.run(go()) is None, "refused: its caller starts it here"
        assert "tidy-readme" not in [p["title"] for p, _ in m.here]

    def test_run_here_stops_when_its_record_is_gone(self, monkeypatch):
        m = Mini(monkeypatch)
        rid = SI.new_place_id()
        r = rec(rid, "one")
        got = asyncio.run(A._run_here(r, "test", cancel_owed=False))
        assert got["status"] == 409 and m.here == []

    def test_run_here_stops_when_its_record_changed(self, monkeypatch):
        m = Mini(monkeypatch)
        rid = SI.new_place_id()
        A._unsettled_put(rec(rid, "one", state="there"))
        got = asyncio.run(A._run_here(rec(rid, "one"), "test", cancel_owed=False))
        assert got["status"] == 409 and m.here == []


# --------------------------------------------------------------------------- #
# 2. A disk error after the device answered
# --------------------------------------------------------------------------- #
class TestBookkeepingAfterTheAnswer:
    def test_a_drop_that_fails_after_202_is_still_placed_there(self, monkeypatch):
        m = Mini(monkeypatch)

        def bad(rid):
            raise PermissionError("os.replace")

        monkeypatch.setattr(A, "_unsettled_drop", bad)
        r = run()
        assert m.sessions and r is not None and r[1]["placed"] is True

    def test_a_drop_that_fails_after_started_there_is_placed_there(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        monkeypatch.setattr(A, "_unsettled_drop", lambda rid: 1 / 0)
        r = run()
        assert r is not None and r[1]["placed"] is True and m.here == []

    def test_a_drop_that_fails_after_never_seen_waits_and_runs_here_once(
        self, monkeypatch
    ):
        m = Mini(monkeypatch, mode="late")
        real = A._unsettled_drop
        monkeypatch.setattr(A, "_unsettled_drop", lambda rid: 1 / 0)
        r = run()
        assert r is not None and r[1]["unknown"] is True, "never None: not here now"
        monkeypatch.setattr(A, "_unsettled_drop", real)
        settle()
        assert [p["title"] for p, _ in m.here] == ["tidy-readme"]
        settle()
        assert len(m.here) == 1

    def test_an_unknown_note_that_fails_still_waits(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        m.listed_on_start = False
        monkeypatch.setattr(A, "_unsettled_update", lambda *a, **k: 1 / 0)
        real = m.post_json

        async def post_json(dev, path, body, timeout=10.0, **kw):
            out = await real(dev, path, body, timeout, **kw)
            if path == "/api/instances":
                m.silent = True
            return out

        monkeypatch.setattr(R, "post_json", post_json)
        r = run()
        assert r is not None and r[1]["unknown"] is True


# --------------------------------------------------------------------------- #
# 3. A restart of this server in the middle of an idea's send
# --------------------------------------------------------------------------- #
class TestIdeaRestartMidSend:
    @pytest.fixture
    def idea(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
        monkeypatch.setattr(IB, "_place", lambda idea: {"general": True})
        return IB.add("Tidy the README")["id"]

    def _start_and_die(self, m, monkeypatch, iid, *, arrived):
        real = m.post_json

        async def post_json(dev, path, body, timeout=10.0, **kw):
            if path == "/api/instances":
                if arrived:
                    m._receive(body)
                raise asyncio.CancelledError  # the server stops here
            return await real(dev, path, body, timeout, **kw)

        monkeypatch.setattr(R, "post_json", post_json)

        async def create(payload, auto):
            payload = dict(payload, prompt="Tidy the README")
            resp = await A.place_held(payload, kind="schedule")
            return resp.status_code, json.loads(resp.body)

        with pytest.raises(asyncio.CancelledError):
            asyncio.run(IB.start_idea(iid, auto=True, create=create))
        # A new process: nothing of the old one runs.
        A._SENDING.clear()
        monkeypatch.setattr(R, "post_json", real)

    def _idea(self, iid):
        return next(i for i in IB._load()["ideas"] if i["id"] == iid)

    def _reconcile(self, live=()):
        return IB.reconcile(
            set(live), gate_waiting=lambda t: False, now=time.time() + 10**6
        )

    def test_never_arrived_runs_here_once_and_the_idea_has_it(self, monkeypatch, idea):
        m = Mini(monkeypatch)
        self._start_and_die(m, monkeypatch, idea, arrived=False)
        settle()
        assert len(m.here) == 1
        title = m.here[0][0]["title"]
        self._reconcile(live={title})
        got = self._idea(idea)
        assert got["status"] == "started" and got["session"] == title

    def test_arrived_there_the_idea_has_that_session(self, monkeypatch, idea):
        m = Mini(monkeypatch)
        self._start_and_die(m, monkeypatch, idea, arrived=True)
        settle()
        assert m.here == []
        self._reconcile()
        got = self._idea(idea)
        assert got["status"] == "started"
        assert got["session"] == "mini::" + m.sessions[0]

    def test_not_known_yet_it_stays_claimed(self, monkeypatch, idea):
        m = Mini(monkeypatch)
        self._start_and_die(m, monkeypatch, idea, arrived=True)
        m.silent = True
        settle()
        self._reconcile()
        got = self._idea(idea)
        assert got["status"] == "started" and got["session"] == ""

    def test_a_crash_before_it_was_sent_goes_back_in_line(self, monkeypatch, idea):
        IB._claim(idea, time.time())
        self._reconcile()
        assert self._idea(idea)["status"] == "waiting"


# --------------------------------------------------------------------------- #
# 4. "Did it start here?" by the title it was made under
# --------------------------------------------------------------------------- #
class TestMadeTitle:
    @pytest.fixture
    def reg(self, monkeypatch):
        from tests.unit.test_webui import _stub_create

        instances: dict = {}
        monkeypatch.setattr(server.ENGINE, "instances", instances)
        monkeypatch.setattr(server, "_seed_event_snapshot", lambda t: None)
        _stub_create(monkeypatch, [], git_enabled=True)
        return instances

    def test_an_older_session_of_that_name_is_not_this_start(self, monkeypatch):
        m = Mini(monkeypatch)
        m.sessions.append("tripwire")
        rid = SI.new_place_id()
        assert SI.receipt_begin("spawn", rid, meta={"title": "tripwire"}) is None
        SI.receipt_drop("spawn", rid)  # raised before anything was made
        _, st = A.received_status(rid, None, exists=m._exists)
        assert st["state"] == "never_seen"

    def test_a_cleaned_title_made_then_raised_reads_started(self, reg):
        raw = "feature/sc-1/x"
        rid = SI.new_place_id()

        async def go():
            assert SI.receipt_begin("spawn", rid, meta={"title": raw}) is None
            status, body = await SC.create_result(
                {"title": raw, "program": "bash", "repo_path": "/tmp/x"}
            )
            assert status == 202
            SI.receipt_drop("spawn", rid)  # made it, then raised

        asyncio.run(go())
        _, st = A.received_status(rid, None, exists=lambda t: t in reg)
        assert st["state"] == "started" and st["title"] == "feature-sc-1-x"

    def test_a_repeat_of_a_made_request_replays_it(self, reg):
        rid = SI.new_place_id()

        async def go():
            SI.receipt_begin("spawn", rid, meta={"title": "a/b"})
            await SC.create_result(
                {"title": "a/b", "program": "bash", "repo_path": "/x"}
            )
            SI.receipt_drop("spawn", rid)

        asyncio.run(go())
        got = SI.receipt_begin("spawn", rid, meta={"title": "a/b"})
        assert got is not None and got[0] == "done" and got[2]["title"] == "a-b"

    def test_an_older_device_with_that_name_before_is_not_placed(self, monkeypatch):
        m = Mini(monkeypatch, mode="late", old=True)
        m.sessions.append("tidy-readme")
        _auto(monkeypatch)
        resp, _ = asyncio.run(A.place_create(dict(idea_payload(), place="auto")))
        b = json.loads(resp.body)
        assert b["placed"] is False and b["unknown"] is True

    def test_an_older_device_that_lists_a_new_name_is_placed(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost", old=True)
        r = run()
        assert r is not None and r[1]["placed"] is True


# --------------------------------------------------------------------------- #
# 5. A store that can't be read is not empty
# --------------------------------------------------------------------------- #
def _fail_once(monkeypatch, path):
    ro = builtins.open
    n = [0]

    def op(p, mode="r", *a, **k):
        if str(p) == path and "r" in mode and n[0] == 0:
            n[0] = 1
            raise OSError(24, "Too many open files")
        return ro(p, mode, *a, **k)

    monkeypatch.setattr(builtins, "open", op)


class TestUnreadableStore:
    def test_receipts_are_not_overwritten(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        rid = SI.new_place_id()
        m._receive({"title": "x", "request_id": rid})
        _fail_once(monkeypatch, SI.place_path())
        with pytest.raises(SI.StoreUnreadable):
            SI.receipt_begin("spawn", SI.new_place_id(), meta={"title": "y"})
        assert SI.place_record(rid)["state"] == "done"

    def test_status_says_not_known_never_never_seen(self, monkeypatch):
        rid = SI.new_place_id()
        SI.receipt_begin("spawn", rid, meta={"title": "x"})
        _fail_once(monkeypatch, SI.place_path())
        code, body = A.received_status(rid, None, exists=lambda t: False)
        assert body["state"] == "not_known" and SI.place_path() in body["error"]
        _fail_once(monkeypatch, SI.place_path())
        code, body = A.received_cancel(rid, None, exists=lambda t: False)
        assert body["state"] == "not_known"
        assert SI.place_record(rid)["state"] == "running", "not cancelled"

    def test_unsettled_records_are_not_overwritten(self, monkeypatch):
        a = SI.new_place_id()
        A._unsettled_put(rec(a, "one"))
        _fail_once(monkeypatch, A.unsettled_path())
        with pytest.raises(SI.StoreUnreadable):
            A._unsettled_put(rec(SI.new_place_id(), "two"))
        assert [i["id"] for i in A.unsettled()] == [a]

    def test_a_send_with_an_unreadable_store_sends_nothing(self, monkeypatch):
        m = Mini(monkeypatch)
        A._unsettled_put(rec(SI.new_place_id(), "one"))
        real = A._u_load
        monkeypatch.setattr(
            A, "_u_load", lambda: (_ for _ in ()).throw(SI.StoreUnreadable("x"))
        )
        assert run() is None, "nothing sent: it goes on here"
        assert m.posts == []
        monkeypatch.setattr(A, "_u_load", real)


# --------------------------------------------------------------------------- #
# 6. A repeat send's refusal keeps the first try's id
# --------------------------------------------------------------------------- #
def test_a_repeat_refused_keeps_the_id(monkeypatch):
    dev = {"key": "mini", "host": "mac-mini"}
    ids, there = [], []
    plan = ["lost", "401", "ok"]

    async def post(d, path, body, timeout=10.0, **kw):
        if path.endswith("/cancel"):
            return 0, None
        ids.append(body["request_id"])
        mode = plan.pop(0)
        if mode == "401":
            return 401, {"error": "auth"}
        rid = body["request_id"]
        got = SI.receipt_begin("spawn", rid, meta={"title": body["title"]})
        if got and got[0] == "done":
            return 202, dict(got[2], replayed=True)
        if body["title"] in there:
            SI.receipt_finish("spawn", rid, 409, {})
            return 409, {"error": "instance %s already exists" % body["title"]}
        there.append(body["title"])
        SI.receipt_finish("spawn", rid, 202, {"title": body["title"]})
        return (0, None) if mode == "lost" else (202, {"title": body["title"]})

    async def get(*a, **k):
        return 0, None

    monkeypatch.setattr(remote, "post_json", post)
    monkeypatch.setattr(remote, "get_json", get)

    async def go():
        out = []
        for _ in range(3):
            try:
                out.append(("ok", await A.send_once(dev, "tw", {}, "x")))
            except S.Refusal as e:
                out.append(("refusal", e.code))
        return out

    got = asyncio.run(go())
    assert got[0] == ("refusal", "maybe_started")
    assert got[1][0] == "refusal" and got[1][1] != "maybe_started"  # the 401
    assert there == ["tw"], "never a second session"
    assert len(set(ids)) == 1, "every repeat asked by the first id"
    assert got[2][0] == "ok" and got[2][1][0] == "tw"
