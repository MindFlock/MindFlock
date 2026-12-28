"""An automatic start sent to another device runs once (core.placement_apply
.place_held; docs/placement.md "Never twice, never lost").

Every forwarded create carries a ``request_id`` made here
(``place-<random>``), written to disk here before it is sent. The other
device keeps its receipt on disk (core.spawn_intent) and answers about it:
started (with the title), in progress, never seen; and it cancels it, after
which a late create with that id is refused there. A create whose answer is
lost settles by that id: started there = placed there; never seen after
every probe AND a confirmed cancel = it goes on here; anything else = the
start waits as "unknown", on disk, until the device answers again or a
person says Start it here. An older device (no request route) that does not
list it leaves the start waiting for a person, never started here silently.

Fake devices only: the receiving device is modelled in-process with the real
receipt store (tmp files) and the real status/cancel functions. No network,
no real ~/.mindflock, nothing is started.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from backend.web.core import placement as P
from backend.web.core import placement_apply as A
from backend.web.core import placement_caps as C
from backend.web.core import placement_exchange as X
from backend.web.core import placement_log as L
from backend.web.core import remote as R
from backend.web.core import spawn_intent as SI
from tests.unit.test_placement_held_starts import HERE, cand, idea_payload, rep


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(tmp_path / "unsettled.json")
    )
    # The other device's receipts (it is modelled in this process).
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_REQUESTS_FILE", str(tmp_path / "mini_requests.json")
    )
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(X, "is_linked_key", lambda key: True)
    monkeypatch.setattr(A, "NO_ANSWER_GAP_S", 0.0)
    C._reset_for_tests()
    X._reset_for_tests()
    SI._reset_receipts_for_tests()
    getattr(A, "_SENDING", set()).clear()
    yield
    C._reset_for_tests()
    X._reset_for_tests()
    SI._reset_receipts_for_tests()


class Mini:
    """The other device ("mini", shown as mac-mini): its sessions, its
    receipts (the real store), and what reaches it.

    ``mode`` for the next create:
      ``ok``       it starts and answers;
      ``lost``     it starts, the answer is lost;
      ``slow``     it is still creating (claimed, not finished) and the
                   answer is lost;
      ``late``     the create has not arrived yet (held; ``deliver()``);
    ``silent``: the device answers nothing at all. ``old``: a MindFlock from
    before the request route (404 there). ``listed_on_start``: a started
    session shows in its list at once (False: still provisioning)."""

    def __init__(self, monkeypatch, *, mode="ok", old=False, wait=True):
        self.mode = mode
        self.silent = False
        self.old = old
        self.listed_on_start = True
        self.sessions = []
        self.provisioning = []
        self.posts = []
        self.held = []
        self.slow = []
        self.status_calls = 0
        self.cancels = 0
        self.seen_on_disk_at_post = None
        self.here = []  # starts made HERE by settling (create_result)

        monkeypatch.setattr(
            P,
            "candidates",
            lambda: [HERE, cand("mini", rep(host="mac-mini"), takes=True)],
        )
        monkeypatch.setattr(X, "linked", lambda: [{"key": "mini"}])
        monkeypatch.setattr(A, "would_wait", lambda: wait)
        self.dev = {"key": "mini", "host": "mac-mini", "base_url": "http://x"}
        monkeypatch.setattr(
            A, "_device", lambda key: dict(self.dev) if key == "mini" else None
        )
        monkeypatch.setattr(R, "is_linked", lambda d: d.get("key") == "mini")
        monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})

        async def no_refresh(key):
            return None

        monkeypatch.setattr(R, "get_json", self.get_json)
        monkeypatch.setattr(R, "post_json", self.post_json)
        monkeypatch.setattr(R, "refresh_instances", no_refresh)
        from backend.web.core import remote_origin as RO

        self.placed_out = []
        monkeypatch.setattr(
            RO, "note_placed_out", lambda key, name: self.placed_out.append((key, name))
        )
        from backend.web.core import session_create as SC

        async def create_result(payload, **kw):
            # A start settled HERE: it must not be offered to a device again.
            again = await A.place_held(dict(payload), kind=kw.get("auto") or "schedule")
            assert again is None, "a start settled here is never placed again"
            self.here.append((dict(payload), kw))
            return 202, {"title": payload.get("title") or "here-title"}

        monkeypatch.setattr(SC, "create_result", create_result)

    # -- what the device runs ------------------------------------------- #
    def _exists(self, title):
        return title in self.sessions or title in self.provisioning

    def _receive(self, body):
        """POST /api/instances there, as server._once_per_request runs it."""
        body = dict(body)
        rid = body.pop("request_id", None)
        title = body["title"]
        if rid is not None:
            got = SI.receipt_begin(
                "spawn",
                rid,
                meta={"title": title, "device": "laptop", "verified": True},
            )
            if got is not None and got[0] == "done":
                return got[1], dict(got[2], replayed=True)
            if got is not None and got[0] == "cancelled":
                return 409, {"error": "cancelled", "cancelled": True}
            if got is not None:
                return 409, {"in_progress": True}
        if title in self.sessions:
            if rid is not None:
                SI.receipt_finish("spawn", rid, 409, {})
            return 409, {"error": "instance %s already exists" % title}
        (self.sessions if self.listed_on_start else self.provisioning).append(title)
        out = {"title": title, "status": "loading"}
        if rid is not None:
            SI.receipt_finish("spawn", rid, 202, out)
        return 202, out

    def deliver(self):
        """The held create finally arrives."""
        got = [self._receive(b) for b in self.held]
        self.held = []
        return got

    def finish_slow(self):
        for rid, title in self.slow:
            self.sessions.append(title)
            SI.receipt_finish("spawn", rid, 202, {"title": title})
        self.slow = []

    # -- the network ---------------------------------------------------- #
    async def get_json(self, dev, path, timeout=3.0, **kw):
        if self.silent:
            return 0, None
        if path == "/api/instances":
            return 200, [{"title": t} for t in self.sessions]
        if path.startswith("/api/placement/requests/"):
            if self.old:
                return 404, None
            self.status_calls += 1
            rid = path.rsplit("/", 1)[-1]
            code, body = A.received_status(
                rid, {"device": "laptop", "verified": True}, exists=self._exists
            )
            return code, body if code == 200 else None
        raise AssertionError(path)

    async def post_json(self, dev, path, body, timeout=10.0, **kw):
        if self.silent:
            return 0, None
        if path == "/api/instances":
            self.posts.append(dict(body))
            rid = body.get("request_id")
            if rid:
                self.seen_on_disk_at_post = any(
                    i["id"] == rid for i in A.unsettled(open_only=False)
                )
            mode = self.mode
            if mode == "ok":
                return self._receive(body)
            if mode == "lost":
                self._receive(body)
                return 0, None
            if mode == "slow":
                SI.receipt_begin("spawn", rid, meta={"title": body["title"]})
                self.slow.append((rid, body["title"]))
                return 0, None
            if mode == "late":
                self.held.append(dict(body))
                return 0, None
            raise AssertionError(mode)
        if path.startswith("/api/placement/requests/") and path.endswith("/cancel"):
            if self.old:
                return 404, None
            self.cancels += 1
            rid = path.split("/")[-2]
            return A.received_cancel(
                rid, {"device": "laptop", "verified": True}, exists=self._exists
            )
        raise AssertionError(path)


def run(payload=None, kind="schedule"):
    resp = asyncio.run(A.place_held(payload or idea_payload(), kind=kind))
    if resp is None:
        return None
    return resp.status_code, json.loads(resp.body)


def settle():
    return asyncio.run(A.settle_once())


# --------------------------------------------------------------------------- #
# Rule 1: an id made here, on disk before it is sent
# --------------------------------------------------------------------------- #
class TestTheRequestId:
    def test_every_forwarded_create_carries_an_id_written_here_first(self, monkeypatch):
        m = Mini(monkeypatch)
        status, body = run()
        assert status == 202 and body["placed"] is True
        rid = m.posts[0].get("request_id") or ""
        assert SI.is_place_id(rid)
        assert m.seen_on_disk_at_post is True, "written here before it is sent"
        assert A.unsettled() == [], "a start that was answered is settled"

    def test_the_receiver_answers_about_the_id(self, monkeypatch):
        m = Mini(monkeypatch)
        run()
        rid = m.posts[0]["request_id"]
        code, st = A.received_status(rid, {"device": "laptop", "verified": True})
        assert code == 200 and st["state"] == "started"
        assert st["title"] == "tidy-readme"
        code, st = A.received_status(SI.new_place_id(), None)
        assert code == 200 and st["state"] == "never_seen"

    def test_another_device_may_not_ask_or_cancel(self, monkeypatch):
        m = Mini(monkeypatch)
        run()
        rid = m.posts[0]["request_id"]
        code, _ = A.received_status(rid, {"device": "intruder", "verified": True})
        assert code == 403
        code, _ = A.received_cancel(rid, {"device": "intruder", "verified": True})
        assert code == 403
        code, _ = A.received_status("not-a-placement-id", None)
        assert code == 400


# --------------------------------------------------------------------------- #
# Rule 2: the lost answer settles by the id
# --------------------------------------------------------------------------- #
class TestLostAnswer:
    def test_answer_lost_after_the_start_worked_is_placed_there_once(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        m.listed_on_start = False  # still provisioning there: not listed yet
        status, body = run()
        assert status == 202 and body["placed"] is True
        assert body["title"] == "mini::tidy-readme"
        assert len(m.posts) == 1, "never sent twice"
        assert m.here == [] and A.unsettled() == []
        assert m.placed_out == [("mini", "tidy-readme")]

    def test_create_in_progress_during_the_probes_waits_as_unknown(self, monkeypatch):
        m = Mini(monkeypatch, mode="slow")
        status, body = run()
        assert status == 202 and body.get("unknown") is True
        assert body.get("placed") is not True
        assert body["title"] == "mini::tidy-readme"
        assert body["waiting"] == (
            "Waiting to hear from mac-mini whether it started this"
        )
        assert m.cancels == 0, "an id being created is not cancelled"
        assert m.here == []
        # It finishes there; the next settle records it as placed there.
        m.finish_slow()
        settle()
        assert A.unsettled() == [] and m.here == []
        assert ("mini", "tidy-readme") in m.placed_out

    def test_a_create_that_arrives_after_the_cancel_is_refused_there(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        assert run() is None, "never seen + a confirmed cancel: it goes on here"
        assert m.cancels == 1
        ((status, body),) = m.deliver()
        assert status == 409 and body.get("cancelled") is True
        assert m.sessions == [] and m.provisioning == []

    def test_never_seen_is_final_only_after_every_probe_and_a_cancel(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        assert run() is None
        assert m.status_calls == A.NO_ANSWER_PROBES
        assert m.cancels == 1
        row = [r for r in L.rows() if r["kind"] == "place"][0]
        assert row.get("fell_back") is True and "cancelled" in row["reason"]

    def test_never_seen_then_it_arrives_mid_probes_is_placed(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        real = m.get_json

        async def get_json(dev, path, timeout=3.0, **kw):
            if path.startswith("/api/placement/requests/") and m.status_calls == 1:
                m.deliver()  # the create lands between two probes
            return await real(dev, path, timeout, **kw)

        monkeypatch.setattr(R, "get_json", get_json)
        status, body = run()
        assert status == 202 and body["placed"] is True
        assert m.cancels == 0 and m.sessions == ["tidy-readme"]


# --------------------------------------------------------------------------- #
# Rule 3: a silent device leaves it "unknown" until it answers or a person
# decides; it survives a restart here
# --------------------------------------------------------------------------- #
def _go_silent_after_post(m, monkeypatch):
    real = m.post_json

    async def post_json(dev, path, body, timeout=10.0, **kw):
        out = await real(dev, path, body, timeout, **kw)
        if path == "/api/instances":
            m.silent = True
        return out

    monkeypatch.setattr(R, "post_json", post_json)


class TestSilentDevice:
    def test_silent_then_back_and_never_seen_goes_on_here_once(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        _go_silent_after_post(m, monkeypatch)
        status, body = run()
        assert body["unknown"] is True and m.here == []
        [item] = A.unsettled()
        assert item["device"] == "mini" and item["label"] == "mac-mini"
        assert item["sentence"] == (
            "Waiting to hear from mac-mini whether it started this"
        )
        assert "here" in item["actions"]
        settle()  # still silent: nothing changes
        assert m.here == [] and len(A.unsettled()) == 1
        m.silent = False
        settle()
        assert m.cancels == 1 and len(m.here) == 1
        assert m.here[0][0]["title"] == "tidy-readme"
        assert A.unsettled() == []
        settle()
        assert len(m.here) == 1, "never started twice"
        ((status, _b),) = m.deliver()
        assert status == 409 and m.sessions == []

    def test_silent_then_back_and_started_there_is_placed_there(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        m.listed_on_start = False
        _go_silent_after_post(m, monkeypatch)
        assert run()[1]["unknown"] is True
        m.silent = False
        settle()
        assert m.here == [] and A.unsettled() == []
        assert m.placed_out == [("mini", "tidy-readme")]
        assert L.rows()[0]["device"] == "mini"

    def test_a_server_restart_here_keeps_the_unknown_start(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        _go_silent_after_post(m, monkeypatch)
        assert run()[1]["unknown"] is True
        A._SENDING.clear()  # a new server process: only the disk remains
        [item] = A.unsettled()
        assert item["title"] == "mini::tidy-readme"
        m.silent = False
        settle()
        assert len(m.here) == 1 and A.unsettled() == []

    def test_a_restart_mid_send_here_is_settled_not_lost(self, monkeypatch):
        """The server here died between writing the id and hearing back: the
        record says "sending"; the next server settles it by the id."""
        m = Mini(monkeypatch, mode="lost")
        m.listed_on_start = False
        rid = SI.new_place_id()
        A._unsettled_put(
            {
                "id": rid,
                "device": "mini",
                "label": "mac-mini",
                "name": "tidy-readme",
                "task": "tidy-readme",
                "payload": idea_payload(),
                "kind": "schedule",
                "how": "held",
                "state": "sending",
                "since": 1.0,
            }
        )
        m._receive(dict(idea_payload(), request_id=rid))
        settle()
        assert m.here == [] and A.unsettled() == []
        assert m.placed_out == [("mini", "tidy-readme")]

    def test_the_receiver_restarting_mid_create(self, monkeypatch):
        m = Mini(monkeypatch)
        rid = SI.new_place_id()
        assert SI.receipt_begin("spawn", rid, meta={"title": "tidy-readme"}) is None
        # The create registered its session (session_create notes the title
        # it made: spawn_intent.place_made), then the server restarted.
        SI.place_made("tidy-readme")
        monkeypatch.setattr(SI, "_BOOT", "a-new-process")
        code, st = A.received_status(rid, None, exists=lambda t: False)
        assert st["state"] == "never_seen"
        code, st = A.received_status(rid, None, exists=lambda t: t == "tidy-readme")
        assert st["state"] == "started" and st["title"] == "tidy-readme"

    def test_the_receiver_restarting_after_it_answered(self, monkeypatch):
        """Answered 202, killed before the session was on disk: lost there."""
        there = lambda t: False  # noqa: E731
        for saved in (False, True):
            rid = SI.new_place_id()
            title = "job-%s" % saved + "x" * 230
            assert SI.receipt_begin("spawn", rid, meta={"title": title}) is None
            SI.place_made(title)
            SI.receipt_finish("spawn", rid, 202, {"title": title})
            # Not on disk yet: it doesn't vouch for it.
            first = A.received_status(rid, None, exists=lambda t: True)[1]["state"]
            assert first == "in_progress"
            if saved:
                SI.place_rename(title[:200], "renamed")  # while it was starting
                SI.place_saved(["renamed", title])
            with monkeypatch.context() as m:
                m.setattr(SI, "_BOOT", "a-new-process")
                ended = []
                m.setattr(
                    A, "_lost_agent_ended", lambda r: ended.append(r["made"]) or True
                )
                # A repeat never runs a second one beside a lost agent.
                again = SI.receipt_begin("spawn", rid, meta={"title": title})
                assert again[0] == ("done" if saved else "running")
                now = A.received_status(rid, None, exists=there)[1]["state"]
                gone = A.received_cancel(rid, None, exists=there)[1]["state"]
            if saved:  # closed since, say: it did start
                assert (now, gone, ended) == ("started", "started", [])
            else:
                assert (now, gone, ended) == ("never_seen", "cancelled", [title[:200]])
                late = SI.receipt_begin("spawn", rid, meta={"title": title})
                assert late[0] == "cancelled"

    def test_a_lost_agent_is_ended_only_when_it_is_certainly_its_own(
        self, monkeypatch, tmp_path
    ):
        import time
        import types

        from backend import config
        from backend.session import mux
        from backend.web import server
        from backend.web.core import placement_handoff as H

        now = time.time()
        monkeypatch.setattr(config, "GetConfigDir", lambda: str(tmp_path))
        state = tmp_path / "state.json"
        inside = str(tmp_path / "worktrees" / "fix")
        ran, tm = [], {}

        def identity(name):
            assert name == "mindflock_fix_login"
            if tm.get("err"):
                raise RuntimeError("tmux didn't answer")
            return dict(tm) if tm else None

        def run(args, **_k):
            ran.append(args[-1])
            if not tm.get("stays"):
                tm.clear()

        monkeypatch.setattr(H, "_tmux_identity", identity)
        monkeypatch.setattr(mux, "run", run)
        engine = types.SimpleNamespace(instances={}, instances_loaded=True)
        monkeypatch.setattr(server, "ENGINE", engine)
        rec = {"made": "fix: login", "began": now}

        def ended(**kw):
            ran.clear()
            tm.clear()
            tm.update(kw)
            return A._lost_agent_ended(rec), len(ran)

        assert ended() == (True, 0)
        assert ended(path=inside, created=now + 2) == (True, 1)
        assert ended(path=inside, created=now + 2, stays=1) == (False, 1)
        assert ended(err=1) == (False, 0)
        assert ended(path="/home/me/repo", created=now + 2) == (False, 0)
        assert ended(path=inside, created=now - 60) == (False, 0)
        # A real session whose title gives the same tmux name.
        for title in ("fix_login", "fix_log"):
            state.write_text(json.dumps({"instances": [{"title": title}]}))
            hit = title == "fix_login"
            got = ended(path=inside, created=now + 2)
            assert got == ((False, 0) if hit else (True, 1))
        state.write_text("{damaged")
        assert ended(path=inside, created=now + 2) == (False, 0)
        state.unlink()
        # The shell of a real session.
        engine.instances["fix"] = object()
        rec["made"], was = "fix_sh", rec["made"]
        monkeypatch.setattr(H, "_tmux_identity", lambda _n: dict(tm))
        assert ended(path=inside, created=now + 2) == (False, 0)
        monkeypatch.setattr(H, "_tmux_identity", identity)
        rec["made"] = was
        engine.instances.clear()
        engine.instances["fix_login"] = object()
        assert ended(path=inside, created=now - 60) == (True, 0)
        assert ended(path=inside, created=now + 2) == (False, 0)

    def test_a_later_session_of_the_same_name_does_not_vouch(self, monkeypatch):
        rid = SI.new_place_id()
        SI.receipt_begin("spawn", rid, meta={"title": "job"})
        SI.place_made("job")
        SI.receipt_finish("spawn", rid, 202, {"title": "job"})
        no = lambda t: False  # noqa: E731
        with monkeypatch.context() as m:
            m.setattr(SI, "_BOOT", "a-new-process")
            SI.place_saved(["other"], loaded=True)
            SI.place_saved(["job"])  # the person's own, made since
            assert A.received_status(rid, None, exists=no)[1]["state"] == "never_seen"
            # Brought back by the restart itself: it is that start.
            SI.place_saved(["job"], loaded=True)
            assert A.received_status(rid, None, exists=no)[1]["state"] == "started"

    def test_a_create_cut_off_before_its_answer_ends_its_agent_too(self, monkeypatch):
        rid = SI.new_place_id()
        SI.receipt_begin("spawn", rid, meta={"title": "job"})
        SI.place_made("job")
        monkeypatch.setattr(SI, "_BOOT", "a-new-process")
        no = lambda t: False  # noqa: E731
        runs = [False, True]
        monkeypatch.setattr(A, "_lost_agent_ended", lambda r: runs.pop(0))
        assert A.received_cancel(rid, None, exists=no)[1]["state"] == "in_progress"
        assert A.received_cancel(rid, None, exists=no)[1]["state"] == "cancelled"

    def test_nothing_is_called_lost_before_the_sessions_are_read(self, monkeypatch):
        import types

        from backend.web import server

        rid = SI.new_place_id()
        SI.receipt_begin("spawn", rid, meta={"title": "job"})
        SI.place_made("job")
        SI.receipt_finish("spawn", rid, 202, {"title": "job"})
        monkeypatch.setattr(SI, "_BOOT", "a-new-process")
        engine = types.SimpleNamespace(instances={}, instances_loaded=False)
        monkeypatch.setattr(server, "ENGINE", engine)
        assert A.received_status(rid)[1]["state"] == "not_known"
        assert A.received_cancel(rid)[1]["state"] == "not_known"


# --------------------------------------------------------------------------- #
# The person decides: Start it here
# --------------------------------------------------------------------------- #
class TestPersonChoosesHere:
    def test_start_it_here_then_the_late_create_is_cancelled(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        _go_silent_after_post(m, monkeypatch)
        assert run()[1]["unknown"] is True
        [item] = A.unsettled()
        code, out = asyncio.run(A.start_here(item["id"]))
        assert code == 202 and len(m.here) == 1
        assert A.unsettled() == [], "no longer waiting"
        code, out = asyncio.run(A.start_here(item["id"]))
        assert code == 409 and len(m.here) == 1, "Start it here starts once"
        m.silent = False
        settle()
        assert m.cancels == 1
        ((status, _b),) = m.deliver()
        assert status == 409 and m.sessions == []
        settle()
        assert m.cancels == 1, "the cancel is owed once"

    def test_start_it_here_when_it_had_started_there_says_both_run(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost")
        m.listed_on_start = False
        _go_silent_after_post(m, monkeypatch)
        assert run()[1]["unknown"] is True
        [item] = A.unsettled()
        code, out = asyncio.run(A.start_here(item["id"]))
        assert code == 202, out
        m.silent = False
        settle()
        row = L.rows()[0]  # newest first
        assert "started on mac-mini after all" in row["reason"]
        assert row["device"] == "mini"


# --------------------------------------------------------------------------- #
# Rule 4: an older device
# --------------------------------------------------------------------------- #
class TestOlderDevice:
    def test_listed_there_is_placed_there(self, monkeypatch):
        m = Mini(monkeypatch, mode="lost", old=True)
        status, body = run()
        assert body["placed"] is True and m.here == []

    def test_not_listed_waits_for_a_person_never_here(self, monkeypatch):
        m = Mini(monkeypatch, mode="late", old=True)
        status, body = run()
        assert body["unknown"] is True and m.here == []
        settle()  # it answers, still not listed: it cannot cancel, so it waits
        assert m.here == [] and len(A.unsettled()) == 1
        [item] = A.unsettled()
        assert "here" in item["actions"]


# --------------------------------------------------------------------------- #
# Rule 5: one computer
# --------------------------------------------------------------------------- #
class TestOneComputer:
    def test_settling_asks_nothing_with_no_waiting_start(self, monkeypatch):
        async def boom(*a, **k):
            raise AssertionError("no network with nothing waiting")

        monkeypatch.setattr(R, "get_json", boom)
        monkeypatch.setattr(R, "post_json", boom)
        assert settle() == 0
        assert A.unsettled() == []


# --------------------------------------------------------------------------- #
# The callers: an unknown start is never picked again
# --------------------------------------------------------------------------- #
async def _held_create(payload, auto=True):
    """The create path's placement step for a caller's payload (the prompt
    kept plain, so the decision is about room, not about the words)."""
    payload = dict(payload, prompt="Tidy the README", **{"from": "idea"})
    resp = await A.place_held(payload, kind="schedule")
    if resp is None:
        raise AssertionError("an unknown start never runs here")
    return resp.status_code, json.loads(resp.body)


class TestCallers:
    def test_ideas_keeps_an_unknown_start_started(self, tmp_path, monkeypatch):
        from backend.web.core import idea_backlog as ib

        monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
        monkeypatch.setattr(ib, "_place", lambda idea: {"general": True})
        m = Mini(monkeypatch, mode="slow")
        iid = ib.add("Tidy the README")["id"]
        status, out = asyncio.run(ib.start_idea(iid, auto=True, create=_held_create))
        assert status == 202 and out["session"].startswith("mini::"), out
        # The device answers again and lists nothing yet: the idea stays
        # started (not done, never waiting again) while the start is unknown.
        monkeypatch.setattr(R, "_connected", lambda d: True)
        monkeypatch.setitem(
            R._DEVICES, "mini", {"key": "mini", "instances_ok": True, "instances": []}
        )
        assert A.placed_alive(out["session"]) is None
        assert ib.reconcile(set(), gate_waiting=lambda t: False, now=1e12) == []
        ideas = ib.list_ideas()
        idea = next(i for i in ideas if i["id"] == iid)
        assert idea["status"] == "started"
        pick, _ = ib.plan_tick(
            ideas,
            {"session": {"percent_used": 1}, "weekly": {"percent_used": 1}},
            {"room": 0, "level": "low", "room_elsewhere": "mac-mini"},
            0,
            False,
            {"auto": True},
            1e9,
        )
        assert pick is None, "an unknown start is never picked again"

    def test_ideas_follow_a_start_settled_here(self, tmp_path, monkeypatch):
        from backend.web.core import idea_backlog as ib

        monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(tmp_path / "ideas.json"))
        monkeypatch.setattr(ib, "_place", lambda idea: {"general": True})
        m = Mini(monkeypatch, mode="late")
        _go_silent_after_post(m, monkeypatch)
        iid = ib.add("Tidy the README")["id"]
        status, out = asyncio.run(ib.start_idea(iid, auto=True, create=_held_create))
        m.silent = False
        settle()
        local = m.here[0][0]["title"]
        live = {"title": local}
        monkeypatch.setattr(A, "_local_exists", lambda t: t == live["title"])
        assert A.placed_alive(out["session"]) is True
        live["title"] = ""
        assert A.placed_alive(out["session"]) is False

    def test_a_schedule_records_an_unknown_start_once(self, monkeypatch):
        from backend.web.core import template_schedule as ts
        from backend.web.addons import templates as T

        m = Mini(monkeypatch, mode="slow")
        runs = []
        monkeypatch.setattr(T, "launch_refusal", lambda tpl: None)
        monkeypatch.setattr(ts, "record_run", lambda key, entry, **kw: runs.append(kw))
        monkeypatch.setattr(ts, "_measure_start", lambda *a, **k: None)
        monkeypatch.setattr(ts, "_emit", lambda *a, **k: None)
        calls = []

        async def create(payload):
            calls.append(payload)
            return await _held_create(dict(payload, general=True))

        status, body = asyncio.run(
            ts.fire(
                {"name": "nightly", "prompt": "x"},
                "schedule",
                create=create,
                taken=lambda t: False,
            )
        )
        assert status == 202 and body["unknown"] is True
        assert len(calls) == 1 and runs[0]["last_session"].startswith("mini::")
        assert m.here == []

    def test_the_gate_handover_never_starts_an_unknown_one_here(self, monkeypatch):
        m = Mini(monkeypatch, mode="slow")
        fails = []

        async def go():
            A.set_loop(asyncio.get_running_loop())
            try:
                assert A.launch_elsewhere(
                    idea_payload(),
                    {"device": "mini", "label": "mac-mini", "reason": "r", "needs": {}},
                    on_fail=lambda: fails.append(1),
                )
                for _ in range(200):
                    if A.unsettled() or m.here:
                        break
                    await asyncio.sleep(0.01)
            finally:
                A.set_loop(None)

        asyncio.run(go())
        assert m.here == [] and fails == []
        [item] = A.unsettled()
        assert item["device"] == "mini"

    def test_incoming_ticket_starts_are_not_offered(self):
        """A ticket start asks the gate with only its launch args: placement
        cannot take it, so it never forwards (and never goes unknown)."""
        assert (
            P.where({"title": "t", "args": {"launch": {"x": 1}}, "creates": True})
            is None
        )


# --------------------------------------------------------------------------- #
# The routes, through the real server (the create's once-per-request_id)
# --------------------------------------------------------------------------- #
from tests.unit.test_mailbox_routes import env  # noqa: E402,F401 — fixture


class TestRoutes:
    def _fake_create(self, server, monkeypatch):
        from fastapi.responses import JSONResponse

        made = []

        async def fake_create(payload, person=None, link=None):
            made.append(payload.get("title"))
            return JSONResponse(
                {"title": payload["title"], "status": "loading"}, status_code=202
            )

        monkeypatch.setattr(server._session_create, "create_requested", fake_create)
        return made

    def test_a_placed_create_is_answered_about_and_a_cancel_refuses_it(
        self, env, monkeypatch  # noqa: F811
    ):
        server, st = env
        c = st.client
        made = self._fake_create(server, monkeypatch)
        # Requests from another device pass the same gate as its create.
        monkeypatch.setattr(R, "remote_control_enabled", lambda: True)
        laptop = {"X-MindFlock-Remote": "laptop"}
        rid = SI.new_place_id()
        r = c.post(
            "/api/instances", json={"title": "w9", "request_id": rid}, headers=laptop
        )
        assert r.status_code == 202 and made == ["w9"]
        got = c.get("/api/placement/requests/" + rid, headers=laptop).json()
        assert got == {"request_id": rid, "state": "started", "title": "w9"}
        # Only the device that sent it may ask.
        other = {"X-MindFlock-Remote": "intruder"}
        assert c.get("/api/placement/requests/" + rid, headers=other).status_code == 403
        # Cancelling a started one cancels nothing.
        r = c.post("/api/placement/requests/%s/cancel" % rid, headers=laptop)
        assert r.json()["state"] == "started"
        # A never-seen id: cancelled, and its late create is refused.
        late = SI.new_place_id()
        assert (
            c.get("/api/placement/requests/" + late, headers=laptop).json()["state"]
            == "never_seen"
        )
        r = c.post("/api/placement/requests/%s/cancel" % late, headers=laptop)
        assert r.status_code == 200 and r.json()["state"] == "cancelled"
        r = c.post(
            "/api/instances", json={"title": "w10", "request_id": late}, headers=laptop
        )
        assert r.status_code == 409 and r.json()["cancelled"] is True
        assert made == ["w9"], "a cancelled create starts nothing"
        assert c.get("/api/placement/requests/not-placed").status_code == 400

    def test_start_it_here_is_this_devices_own(self, env, monkeypatch):  # noqa: F811
        server, st = env
        c = st.client
        assert c.get("/api/placement/unsettled").json() == {"items": []}
        assert c.post("/api/placement/unsettled/place-x/here").status_code == 404
        monkeypatch.setattr(R, "remote_control_enabled", lambda: True)
        r = c.post(
            "/api/placement/unsettled/place-x/here",
            headers={"X-MindFlock-Remote": "mini"},
        )
        assert r.status_code == 403


class TestRename:
    def test_a_renamed_session_is_followed_in_both_stores(self, monkeypatch):
        rid = SI.new_place_id()
        SI.receipt_begin("spawn", rid, meta={"title": "a"})
        SI.receipt_finish("spawn", rid, 202, {"title": "a"})
        A._unsettled_put(
            {
                "id": "place-1",
                "device": "mini",
                "name": "x",
                "state": "here",
                "started": True,
                "local_title": "a",
            }
        )
        from backend.web.core import rename_stores

        rename_stores._placement_requests("a", "b")
        assert SI.place_record(rid)["title"] == "b"
        assert SI.place_record(rid)["body"]["title"] == "b"
        assert A.unsettled(open_only=False)[0]["local_title"] == "b"


class TestEdges:
    def test_a_server_stopping_mid_send_keeps_the_record(self, monkeypatch):
        m = Mini(monkeypatch)

        async def stopped(dev, path, body, timeout=10.0, **kw):
            raise asyncio.CancelledError()

        monkeypatch.setattr(R, "post_json", stopped)
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(A.place_held(idea_payload(), kind="schedule"))
        [item] = A.unsettled()
        assert item["state"] == "sending" and item["device"] == "mini"

    def test_a_start_that_fails_here_stays_visible(self, monkeypatch):
        m = Mini(monkeypatch, mode="late")
        _go_silent_after_post(m, monkeypatch)
        assert run()[1]["unknown"] is True
        from backend.web.core import session_create as SC

        async def refused(payload, **kw):
            return 409, {"error": "instance tidy-readme already exists"}

        monkeypatch.setattr(SC, "create_result", refused)
        m.silent = False
        settle()
        [item] = A.unsettled()
        assert item["sentence"].startswith("It could not start here: instance")
        assert item["actions"] == ["here"]
        settle()
        assert m.cancels == 1, "settled: the device is not asked again"


# --------------------------------------------------------------------------- #
# A 5xx, or an answer that is not JSON or has no title, proves nothing:
# settled by the id like no answer at all. A 4xx stays a refusal.
# --------------------------------------------------------------------------- #
class TestUnsureAnswers:
    def _answer(self, m, monkeypatch, fn):
        real = m.post_json

        async def post_json(dev, path, body, timeout=10.0, **kw):
            if path == "/api/instances":
                m.posts.append(dict(body))
                return fn(body)
            return await real(dev, path, body, timeout, **kw)

        monkeypatch.setattr(R, "post_json", post_json)

    def test_a_5xx_after_it_started_is_placed_there(self, monkeypatch):
        m = Mini(monkeypatch)
        m.listed_on_start = False

        def crash(body):
            b = dict(body)
            rid = b.pop("request_id")
            SI.receipt_begin("spawn", rid, meta={"title": b["title"]})
            m.provisioning.append(b["title"])
            SI.place_made(b["title"])  # as session_create notes it
            SI.receipt_drop("spawn", rid)  # the exception after the create
            return 500, None

        self._answer(m, monkeypatch, crash)
        status, body = run()
        assert status == 202 and body["placed"] is True
        assert m.here == [] and len(m.posts) == 1

    def test_a_5xx_with_nothing_made_goes_on_here_after_a_cancel(self, monkeypatch):
        m = Mini(monkeypatch)
        self._answer(m, monkeypatch, lambda body: (503, {"error": "busy"}))
        assert run() is None
        assert m.cancels == 1 and m.status_calls == A.NO_ANSWER_PROBES

    def test_a_2xx_without_a_title_is_settled_by_the_id(self, monkeypatch):
        m = Mini(monkeypatch)
        self._answer(m, monkeypatch, lambda body: (200, None))  # a proxy page
        assert run() is None, "nothing was made there: it goes on here"
        assert m.cancels == 1

    def test_a_4xx_stays_a_refusal(self, monkeypatch):
        m = Mini(monkeypatch)
        self._answer(m, monkeypatch, lambda body: (400, {"error": "bad"}))
        assert run() is None
        assert m.status_calls == 0 and m.cancels == 0

    def test_a_persons_auto_create_settles_a_5xx_too(self, monkeypatch):
        m = Mini(monkeypatch, mode="ok")
        m.listed_on_start = False

        def crash(body):
            b = dict(body)
            rid = b.pop("request_id")
            SI.receipt_begin("spawn", rid, meta={"title": b["title"]})
            m.provisioning.append(b["title"])
            SI.place_made(b["title"])
            SI.receipt_drop("spawn", rid)
            return 502, None

        self._answer(m, monkeypatch, crash)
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
        resp, _d = asyncio.run(A.place_create(dict(idea_payload(), place="auto")))
        assert resp is not None and json.loads(resp.body)["placed"] is True
