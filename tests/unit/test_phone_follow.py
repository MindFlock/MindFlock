"""A session followed on the phone as a Live Activity (T-153 I; relay/CONTRACT.md §4.4).

core/phone_follow.py over a scripted relay transport and a scratch push
store: the start and its answers, updates only on a real change and at most
one every 15 s, the end when the session closes or the person unfollows,
``seq`` on disk across a restart, at most 8 per phone, and follows that end
with a sign-out or dropped keys. Each sealed state is opened as the phone
opens it. No network.
"""

from __future__ import annotations

import json

import pytest

from backend.config import settings as settings_store
from backend.web.core import phone_follow as PF
from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from tests.unit.test_decisions import _row

from . import push_sender_kit as kit


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    # The process's own sender (a sign-out makes it) is a server more, which
    # would take the lease when the switch changes: none from an earlier
    # test, and none left for the next.
    monkeypatch.setattr(ps, "_SENDER", None)
    settings_store.invalidate()
    ps.SWITCH.forget()
    yield tmp_path


class Mono:
    def __init__(self) -> None:
        self.t = 5000.0

    def __call__(self) -> float:
        return self.t


class Rig:
    def __init__(self, phones=("p1",)):
        self.script = kit.Script(path="/v1/activity/send")
        self.switch = kit.Switch()
        self.sender = kit.sender(self.script, switch=self.switch)
        self.keys = {pid: kit.pair(pid)[1] for pid in phones}
        self.rows = [_row("api", activity="working"), _row("web", activity="idle")]
        self.mono = Mono()
        self.live = set()  # the engine's titles
        self.renamed = {}  # old title -> new (core.rename's map)
        self.published = True  # the server's first tick ran
        self.follows = self.new()

    def new(self):
        return PF.Follows(
            self.sender,
            rows=lambda: list(self.rows),
            published=lambda: self.published,
            computer=lambda: "studio-laptop",
            monotonic=self.mono,
            live=lambda: set(self.live),
            resolve=lambda t: self.renamed.get(t, t),
        )

    def row(self, title, **kw):
        self.rows = [r for r in self.rows if r["title"] != title] + [_row(title, **kw)]

    def look(self):
        n = self.follows.look()
        assert self.sender.wait_idle()
        return n

    def sent(self, pid="p1"):
        """[(body, opened state, opened attributes|None)] of every
        /v1/activity/send, then forgotten."""
        k = self.keys[pid]
        out = []
        for url, _, raw in self.script.requests:
            if not url.endswith("/v1/activity/send"):
                continue
            body = json.loads(raw)
            if body["event"] == "start":
                attrs = pe.open_sealed(k, pe.AAD_ACTIVITY_ATTRIBUTES, body["a"])
                aid = attrs["aid"]
            else:
                attrs, aid = None, body["activity_id"]
            state = pe.open_sealed(k, pe.aad_activity_state(aid), body["c"])
            out.append((body, state, attrs))
        self.script.requests.clear()
        return out


def test_follow_starts_a_live_activity_sealed_for_the_phone():
    rig = Rig()
    status, body, _ = rig.follows.follow("p1", "api", True)
    assert status == 200 and body["ok"] is True
    aid = body["activity_id"]
    assert pe.ACTIVITY_ID.fullmatch(aid)
    ((req, state, attrs),) = rig.sent()
    assert set(req) == {"event", "c", "a"} and req["event"] == "start"
    assert attrs["aid"] == aid
    assert attrs["session"] == "api" and attrs["computer"] == "studio-laptop"
    assert state["aid"] == aid and state["event"] == "start" and state["seq"] == 0
    assert state["state"] == {
        "session": "api",
        "state": "working",
        "word": "Working",
        "line": "",
    }
    assert state["exp"] - state["iat"] == pe.ACTIVITY_TTL
    rec = pp.get("p1")
    assert rec.activities == {aid: 0}
    assert rec.follows[aid]["session"] == "api"
    # The relay sees no word of it.
    for url, _, raw in rig.script.requests:
        assert b"api" not in raw and b"Working" not in raw
    # Asked again: the same activity, nothing sent.
    assert rig.follows.follow("p1", "api", True)[1]["activity_id"] == aid
    assert rig.sent() == []


def test_follow_refusals():
    rig = Rig(phones=("p1", "p2"))
    assert rig.follows.follow("p1", "nope", True)[:2] == (
        404,
        {"error": PF.NOT_FOUND[2], "code": "not_found"},
    )
    pp.no_push("p2", "no_key")
    assert rig.follows.follow("p2", "api", True)[1]["code"] == "no_push"
    rig.switch.on = False
    assert rig.follows.follow("p1", "api", True)[1]["code"] == "push_off"
    assert rig.script.requests == []
    rig.switch.on = True
    for code, want in (
        ("too_many_activities", (409, "too_many")),
        ("no_start_address", (409, "no_start_address")),
    ):
        rig.script.answers = [(409, json.dumps({"error": code}).encode())]
        status, body, _ = rig.follows.follow("p1", "api", True)
        assert (status, body["code"]) == want
        assert pp.get("p1").follows == {} and pp.get("p1").activities == {}
    rig.script.requests.clear()
    rig.script.answers = [OSError("down")]
    assert rig.follows.follow("p1", "api", True)[:1] == (502,)
    assert rig.sender.wait_idle()
    # No answer: it may have started, so it is ended, never left alone.
    start, end = rig.sent()
    assert start[0]["event"] == "start" and end[0]["event"] == "end"
    assert end[0]["activity_id"] == start[2]["aid"]
    assert pp.get("p1").follows == {}
    rig.script.answers = [(429, b"{}", {"Retry-After": "30"})]
    status, body, retry = rig.follows.follow("p1", "api", True)
    assert (status, body["code"], retry) == (429, "rate_limited", 30)
    assert pp.get("p1").follows == {}


def test_never_more_than_eight_per_phone():
    rig = Rig()
    rig.rows = [_row("s%d" % i) for i in range(10)]
    for i in range(PF.MAX_FOLLOWS):
        assert rig.follows.follow("p1", "s%d" % i, True)[0] == 200
    status, body, _ = rig.follows.follow("p1", "s9", True)
    assert (status, body["code"]) == (409, "too_many")
    assert len(pp.get("p1").follows) == 8
    rig.follows.follow("p1", "s0", False)
    assert rig.sender.wait_idle()
    assert rig.follows.follow("p1", "s9", True)[0] == 200


def test_an_update_only_when_the_shown_state_changes_and_at_most_every_15_s():
    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.sent()
    rig.mono.t += 60
    assert rig.look() == 0  # nothing changed
    rig.row("api", activity="clarify")  # now it asks you
    assert rig.look() == 1
    ((req, state, _),) = rig.sent()
    assert req == {"event": "update", "activity_id": aid, "c": req["c"]}
    assert state["seq"] == 1 and state["state"]["state"] == "asks"
    assert state["state"]["line"] == "Answer its question"
    # Two changes within 15 s: none yet, then one with the newest state.
    rig.mono.t += 5
    rig.row("api", activity="working")
    assert rig.look() == 0
    rig.row("api", activity="idle")
    rig.mono.t += 4
    assert rig.look() == 0
    rig.mono.t += PF.UPDATE_EVERY - 9
    assert rig.look() == 1
    ((_, state, _),) = rig.sent()
    assert state["seq"] == 2 and state["state"]["state"] == "idle"
    assert pp.get("p1").activities[aid] == 2


def test_no_activity_stops_updating():
    rig = Rig()
    rig.follows.follow("p1", "api", True)
    rig.sent()
    rig.sender.clock.advance(PF.START_GRACE)  # the phone had time to say
    rig.mono.t += 60
    rig.row("api", activity="idle")
    rig.script.answers = [(404, b'{"error":"no_activity"}')]
    rig.look()
    assert pp.get("p1").follows == {}
    rig.mono.t += 60
    rig.row("api", activity="working")
    rig.look()
    assert len(rig.sent()) == 1  # just the update the relay refused


def test_a_try_with_no_answer_is_tried_again():
    rig = Rig()
    rig.follows.follow("p1", "api", True)
    rig.sent()
    rig.mono.t += 60
    rig.row("api", activity="idle")
    rig.script.answers = [OSError("down")]
    rig.look()
    rig.mono.t += 60
    rig.look()
    seqs = [s["seq"] for _, s, _ in rig.sent()]
    assert seqs == [1, 2]  # never a number twice


def test_the_session_closing_ends_it():
    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.sent()
    rig.rows = [r for r in rig.rows if r["title"] != "api"]
    rig.look()
    ((req, state, _),) = rig.sent()
    assert req["event"] == "end" and req["activity_id"] == aid
    assert state["event"] == "end" and state["seq"] == 1
    assert state["state"]["state"] == "closed"
    assert pp.get("p1").follows == {} and pp.get("p1").activities == {}


def test_no_rows_yet_ends_nothing():
    rig = Rig()
    rig.follows.follow("p1", "api", True)
    rig.sent()
    rig.rows = []
    rig.look()
    assert rig.sent() == [] and len(pp.get("p1").follows) == 1


def test_the_deleted_event_ends_it_and_other_events_look_again():
    rig = Rig()
    rig.follows.follow("p1", "api", True)
    rig.sent()
    rig.mono.t += 60
    rig.row("api", activity="idle")
    rig.follows.on_event({"event": "session.activity_changed", "session": "api"})
    assert rig.sender.wait_idle()
    assert [s["event"] for _, s, _ in rig.sent()] == ["update"]
    rig.follows.on_event({"event": "session.deleted", "session": "api"})
    assert rig.sender.wait_idle()
    assert [s["event"] for _, s, _ in rig.sent()] == ["end"]
    assert pp.get("p1").follows == {}


def test_unfollow_ends_it_with_the_state_as_it_is():
    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.sent()
    assert rig.follows.follow("p1", "api", False) == (200, {"ok": True}, None)
    assert rig.sender.wait_idle()
    ((req, state, _),) = rig.sent()
    assert req["event"] == "end" and req["activity_id"] == aid
    assert state["state"]["state"] == "working"
    assert rig.follows.follow("p1", "api", False)[0] == 200
    assert rig.sent() == []


def test_a_restart_never_reuses_a_seq_or_resends_an_unchanged_state():
    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.mono.t += 60
    rig.row("api", activity="idle")
    rig.look()
    rig.sent()
    # A new process: a new Follows, a fresh read of the store.
    pp._CACHE.update({"path": None, "sig": None, "phones": {}})
    rig.follows = rig.new()
    assert rig.look() == 0  # the state shown is on disk: unchanged
    rig.row("api", activity="working")
    rig.look()
    ((_, state, _),) = rig.sent()
    assert state["seq"] == 2 and pp.get("p1").activities[aid] == 2


def test_follows_end_with_a_sign_out_or_dropped_keys():
    rig = Rig(phones=("p1", "p2"))
    rig.follows.follow("p1", "api", True)
    rig.follows.follow("p2", "api", True)
    pp.delete("p1")
    assert pp.get("p1") is None
    pp.no_push("p2", "version")  # keys dropped, the record kept
    assert pp.get("p2").follows == {} and pp.get("p2").activities == {}
    rig.script.requests.clear()
    rig.mono.t += 60
    rig.row("api", activity="idle")
    assert rig.look() == 0 and rig.script.requests == []


def test_an_activity_push_never_proves_the_registration():
    rig = Rig()
    assert pp.get("p1").unproven is True
    rig.follows.follow("p1", "api", True)
    assert pp.get("p1").unproven is True
    rig.script.answers = [(410, b'{"error":"gone"}')]
    rig.mono.t += 60
    rig.row("api", activity="idle")
    rig.look()
    assert pp.get("p1").gone is True


def test_while_off_nothing_is_sealed():
    rig = Rig()
    rig.follows.follow("p1", "api", True)
    rig.sent()
    rig.switch.on = False
    rig.mono.t += 60
    rig.row("api", activity="idle")
    assert rig.look() == 0 and rig.script.requests == []


def _unreadable(monkeypatch):
    """The store is there but can't be read now (no free handle, a lost
    permission): every read and change raises, nothing is cached."""

    def boom(_p):
        raise PermissionError("denied")

    monkeypatch.setattr(pp, "_read", boom)
    pp._CACHE["sig"] = None


def test_a_store_that_cant_be_read_is_busy_never_no_push(monkeypatch):
    rig = Rig()
    _s, body, _r = rig.follows.follow("p1", "api", True)
    aid = body["activity_id"]
    rig.script.requests.clear()
    with monkeypatch.context() as m:
        _unreadable(m)
        for on in (True, False):
            assert rig.follows.follow("p1", "web" if on else "api", on) == (
                503,
                {"error": PF.BUSY[2], "code": "busy"},
                PF.BUSY_RETRY,
            )
        assert rig.look() == 0
    assert rig.script.requests == []
    pp._CACHE["sig"] = None
    rec = pp.get("p1")
    assert list(rec.follows) == [aid] and rec.activities == {aid: 0}  # kept


def test_a_phone_no_longer_paired_gets_no_live_activity():
    rig = Rig()
    rig.sender = kit.sender(rig.script, switch=rig.switch, paired=lambda: ())
    rig.follows = rig.new()
    status, body, _ = rig.follows.follow("p1", "api", True)
    assert (status, body["code"]) == (409, "no_push")
    assert rig.script.requests == [] and pp.get("p1").follows == {}


def test_a_follow_that_cant_be_saved_is_busy_and_sends_nothing(monkeypatch):
    rig = Rig()
    assert pp.get("p1").push  # read now: the cache holds it

    def boom(_p):
        raise PermissionError("denied")

    with monkeypatch.context() as m:
        m.setattr(pp, "_read", boom)  # every change reads the file again
        status, body, retry = rig.follows.follow("p1", "api", True)
    assert (status, body["code"], retry) == (503, "busy", PF.BUSY_RETRY)
    assert rig.script.requests == []
    pp._CACHE["sig"] = None
    assert pp.get("p1").follows == {}


# --- a rename ------------------------------------------------------------------------------


def _rename_rows(rig, old, new):
    rows = []
    for r in rig.rows:
        if r["title"] == old:
            r = dict(r, title=new)
        rows.append(r)
    rig.rows = rows


def test_a_rename_moves_the_follow_and_the_next_state_names_it():
    from backend.web.core import rename_stores

    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.sent()
    rig.mono.t += PF.UPDATE_EVERY
    # core.rename: the stores first (this registry entry), then the rows.
    rename_stores._phone_follows("api", "api-v2")
    assert pp.get("p1").follows[aid]["session"] == "api-v2"
    rig.live = {"api-v2", "web"}
    rig.look()  # the rows still say "api": its row is not published yet
    assert rig.sent() == [] and aid in pp.get("p1").follows
    _rename_rows(rig, "api", "api-v2")
    rig.look()
    ((req, state, _),) = rig.sent()
    assert req["event"] == "update" and req["activity_id"] == aid
    assert state["state"]["session"] == "api-v2"
    assert pp.get("p1").follows[aid]["session"] == "api-v2"


def test_a_rename_the_registry_missed_is_found_by_its_old_title():
    rig = Rig()
    aid = rig.follows.follow("p1", "api", True)[1]["activity_id"]
    rig.sent()
    rig.mono.t += PF.UPDATE_EVERY
    _rename_rows(rig, "api", "api-v2")
    rig.renamed = {"api": "api-v2"}
    rig.look()
    ((req, state, _),) = rig.sent()
    assert req["event"] == "update" and state["state"]["session"] == "api-v2"
    assert pp.get("p1").follows[aid]["session"] == "api-v2"
    # The phone still says the old title: it means the same session.
    assert rig.follows.follow("p1", "api", True)[1]["activity_id"] == aid
    assert rig.follows.follow("p1", "api", False)[0] == 200
    assert rig.sender.wait_idle()
    ((req, state, _),) = rig.sent()
    assert req["event"] == "end" and pp.get("p1").follows == {}
    assert state["state"]["session"] == "api-v2"


def test_a_rename_with_nothing_followed_writes_nothing():
    Rig(phones=())
    pp.rename_session("api", "api-v2")
    import os

    assert not os.path.exists(pp.path())
    assert not os.path.exists(pp.path() + ".lock")  # not even its lock taken
