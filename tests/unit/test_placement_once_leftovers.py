"""The once-only starts, third reading: what was left (docs/placement.md
"One start, never twice").

A. A device refuses a start and its record can't be cleared: it waits as
   unknown (a round runs it here once), never "start it here" now AND again.
B. A lost answer settled as "started there" is recorded as such before the
   device's list is refreshed: a restart in between still finds it.
C. A damaged store file: a send is refused with one sentence that names the
   file before anything is pushed; the receiver answers "not known" with
   that sentence, which the waiting start shows; a DAMAGED file older than
   anything in it is kept is set aside (kept) and the store starts empty.
D. An idea is matched only to a start made since it began.
E. A start queued in the receiving device's launch gate answers "started"
   by its name even when its receipt was never finished, and a cancel takes
   a waiting start of that id out of the queue.

Fakes and tmp files only (test_placement_held_once.Mini, test_create_queue's
registry); nothing starts a real session.
"""

from __future__ import annotations

import asyncio
import glob
import json
import os
import time

import pytest

from backend.web.core import idea_backlog as IB
from backend.web.core import launch_gate as gate
from backend.web.core import placement_log
from backend.web.core import send_session as S
from backend.web.core import session_create as SC
from tests.unit.test_create_queue import _drain, _spawn, env  # noqa: F401
from tests.unit.test_placement_held_once import (  # noqa: F401
    A,
    Mini,
    R,
    SI,
    _isolated,
    run,
    settle,
)
from tests.unit.test_placement_once_review import _fail_once, rec


def _age(path, seconds):
    t = time.time() - seconds
    os.utime(path, (t, t))


# --------------------------------------------------------------------------- #
# A. refused, and the record can't be cleared
# --------------------------------------------------------------------------- #
def test_a_refusal_whose_record_cant_be_cleared_waits_and_runs_here_once(
    monkeypatch,
):
    m = Mini(monkeypatch)
    real = m.post_json

    async def post(dev, path, body, timeout=10.0, **kw):
        if path == "/api/instances":
            return 400, {"error": "bad request"}
        return await real(dev, path, body, timeout, **kw)

    monkeypatch.setattr(R, "post_json", post)
    drop = A._unsettled_drop
    monkeypatch.setattr(
        A, "_unsettled_drop", lambda rid: (_ for _ in ()).throw(PermissionError(13))
    )
    r = run()
    monkeypatch.setattr(A, "_unsettled_drop", drop)
    assert r is not None and r[1]["unknown"] is True, "not 'start it here' now"
    settle()
    settle()
    assert len(m.here) == 1, "a round runs it here, once"


# --------------------------------------------------------------------------- #
# B. "started there" is on the disk before the list is refreshed
# --------------------------------------------------------------------------- #
@pytest.fixture
def idea(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
    monkeypatch.setattr(IB, "_place", lambda i: {"general": True})
    return IB.add("Tidy the README")["id"]


def _idea(iid):
    return next(i for i in IB._load()["ideas"] if i["id"] == iid)


def _reconcile(live=()):
    return IB.reconcile(set(live), gate_waiting=lambda t: False, now=time.time() + 1e6)


async def _create(payload, auto):
    resp = await A.place_held(dict(payload, prompt="Tidy the README"), kind="schedule")
    return resp.status_code, json.loads(resp.body)


def test_a_restart_while_the_list_refreshes_keeps_started_there(monkeypatch, idea):
    m = Mini(monkeypatch, mode="lost")

    async def dies(key):
        raise asyncio.CancelledError  # the server stops during the refresh

    monkeypatch.setattr(R, "refresh_instances", dies)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(IB.start_idea(idea, auto=True, create=_create))
    A._SENDING.clear()
    assert len(m.sessions) == 1
    _reconcile()
    got = _idea(idea)
    assert got["status"] == "started", "not back in line: it runs there"
    assert got["session"] == "mini::" + m.sessions[0]


def test_a_start_that_answered_is_kept_as_started_there(monkeypatch):
    Mini(monkeypatch)
    r = run()
    assert r is not None and r[1]["placed"] is True
    (kept,) = A._u_load().values()
    assert kept["state"] == "there" and kept["name"] == r[1]["remote_title"]
    assert A.unsettled() == [], "nothing waits"


# --------------------------------------------------------------------------- #
# C. a damaged store file
# --------------------------------------------------------------------------- #
class TestDamagedStore:
    def test_a_send_names_the_file_and_is_a_refusal(self):
        open(A.unsettled_path(), "w").write("{half")
        with pytest.raises(S.Refusal) as got:
            asyncio.run(A.send_once({"key": "mini"}, "tw", {}, "The branch IS pushed"))
        assert got.value.code == "placement_store"
        assert A.unsettled_path() in got.value.message

    @pytest.mark.parametrize("how", ["git", "bundle"])
    def test_a_send_is_refused_before_anything_is_pushed(self, how):
        open(A.unsettled_path(), "w").write("{half")
        ran = []

        async def run_(fn, *a, **k):
            ran.append(getattr(fn, "__name__", fn))
            return {}

        facts = {"wt": "/nowhere", "branch": "b", "remote": "origin", "url": "u"}
        if how == "git":
            go = S._send_git(
                None, "tw", {"key": "mini"}, facts, ("p", "o", 1), "", "", run_
            )
        else:
            go = S._send_bundle(
                None, "tw", {"key": "mini"}, facts, "", [], "", "", run_
            )
        with pytest.raises(S.Refusal) as got:
            asyncio.run(go)
        assert got.value.code == "placement_store" and ran == [], "nothing pushed"

    def test_a_recent_damaged_file_is_kept_and_named_in_the_log(self, monkeypatch):
        rows = []
        monkeypatch.setattr(
            placement_log, "record", lambda *a, **k: rows.append(a) or {}
        )
        monkeypatch.setattr(SI, "_TROUBLE_LOGGED", {})
        open(A.unsettled_path(), "w").write("{half")
        with pytest.raises(SI.StoreUnreadable) as got:
            A.unsettled()
        assert A.unsettled_path() in str(got.value)
        assert open(A.unsettled_path()).read() == "{half", "kept as it is"
        assert any(A.unsettled_path() in r[3] for r in rows), "said in the log"

    def test_an_old_damaged_file_is_set_aside_and_starts_empty(self):
        path = A.unsettled_path()
        open(path, "w").write("{half")
        _age(path, SI.PLACE_KEEP_S + 60)
        assert A.unsettled() == []
        (aside,) = glob.glob(path + ".damaged-*")
        assert open(aside).read() == "{half", "kept, renamed"
        A._unsettled_put(rec(SI.new_place_id(), "one"))
        assert len(A.unsettled()) == 1

    def test_an_old_file_that_only_cant_be_read_is_never_set_aside(self, monkeypatch):
        path = A.unsettled_path()
        A._unsettled_put(rec(SI.new_place_id(), "one"))
        _age(path, SI.PLACE_KEEP_S + 60)
        _fail_once(monkeypatch, path)
        with pytest.raises(SI.StoreUnreadable):
            A.unsettled()
        assert glob.glob(path + ".damaged-*") == []
        assert len(A.unsettled()) == 1

    def test_the_receivers_damaged_file_is_shown_then_heals(self, monkeypatch):
        m = Mini(monkeypatch)
        real = m.post_json

        async def post(dev, path, body, timeout=10.0, **kw):
            try:
                return await real(dev, path, body, timeout, **kw)
            except SI.StoreUnreadable:
                return 500, None  # its create route can't keep a receipt

        monkeypatch.setattr(R, "post_json", post)
        open(SI.place_path(), "w").write("{half")
        r = run()
        assert r is not None and r[1]["unknown"] is True
        (waiting,) = A.unsettled()
        assert SI.place_path() in waiting["sentence"], "the waiting start says why"
        settle()
        assert m.here == [] and len(A.unsettled()) == 1, "still waits, not here"
        _age(SI.place_path(), SI.PLACE_KEEP_S + 60)
        settle()
        assert len(m.here) == 1 and A.unsettled() == [], "healed: settled once"
        settle()
        assert len(m.here) == 1


# --------------------------------------------------------------------------- #
# D. an idea is matched only to a start made since it began
# --------------------------------------------------------------------------- #
def test_an_older_start_of_the_same_title_is_not_the_ideas(monkeypatch, idea):
    Mini(monkeypatch)
    week_ago = time.time() - 86400
    A._unsettled_put(
        rec(
            SI.new_place_id(),
            "tidy-the-readme",
            state="there",
            since=week_ago,
            settled_at=week_ago,
        )
    )

    async def dies(payload, auto):
        raise asyncio.CancelledError  # stops before anything is made or sent

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(IB.start_idea(idea, auto=True, create=dies))
    tried = _idea(idea)["trying"]
    data = A._u_load()
    for r in data.values():
        r["task"] = tried
    A._u_save(data)
    _reconcile()
    got = _idea(idea)
    assert got["session"] == "" and got["status"] == "waiting", "it runs again"


# --------------------------------------------------------------------------- #
# E. a start queued in the receiving device's launch gate
# --------------------------------------------------------------------------- #
def _queue_placed(rid, title):
    async def go():
        assert SI.receipt_begin("spawn", rid, meta={"title": title}) is None
        return await SC.create_result(_spawn(title=title, prompt="a"), auto="spawn")

    return asyncio.run(go())


def test_a_queued_start_whose_receipt_was_not_kept_answers_started(env, monkeypatch):
    rid = SI.new_place_id()
    status, body = _queue_placed(rid, "w1")
    assert status == 202 and body["queued"] is True
    monkeypatch.setattr(SI, "_BOOT", "a-new-run")  # it stopped before the receipt
    _, got = A.received_status(rid, None)
    assert got["state"] == "started" and got["title"] == "w1"
    _, got = A.received_cancel(rid, None)
    assert got["state"] == "started", "never cancelled: the queue starts it"
    assert gate.waiting("w1") is not None


def test_a_cancel_takes_a_waiting_start_of_that_id_out_of_the_queue(env, monkeypatch):
    rid = SI.new_place_id()
    _queue_placed(rid, "w1")
    os.remove(SI.place_path())  # its receipt is gone
    _, got = A.received_cancel(rid, None)
    assert got["state"] == "cancelled"
    assert gate.waiting("w1") is None, "it no longer waits"
    _drain(monkeypatch)
    assert "w1" not in env.instances, "and is never made"


def test_a_cancel_while_its_create_still_runs_leaves_it_queued(env, monkeypatch):
    rid = SI.new_place_id()
    _queue_placed(rid, "w1")  # receipt still "running" in this server
    _, got = A.received_cancel(rid, None)
    assert got["state"] == "in_progress"
    assert gate.waiting("w1") is not None
