"""Moving asleep and memory-waiting sessions (T-102; SPEC §13.1 step 3,
"asleep with a new message, waiting for memory"; docs/placement.md "Moving a
running session").

What is pinned:

- an asleep session and one waiting for memory are move candidates
  (``_not_running`` lets them through, the never-move rules read no prompt
  box and scan no port for them) and the ladder's fallback offers them; an
  asleep one with nothing waiting is not offered (moving it frees nothing);
- such a session moves with NO live process: its snapshot is git, what
  waited for it (queued prompts, unread messages) rides in the copy's brief
  and is taken off the original once the move is done;
- "wake it there": an asleep session that gets a message while memory is
  tight is moved to the opted-in device and wakes there; it wakes HERE when
  no device is opted in, or memory is fine;
- T-101 leftovers: a never-move session is never proposed; ``in_place`` on
  accept is the "Move it anyway?" question;
- T-104 defence in depth: an automatic move to a device that fails the
  target rules is refused by the move itself.

Fake devices (seeded exchange entries), tmp_path stores (tests/conftest.py);
nothing here moves, sleeps, wakes or closes a real session.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.web.core import launch_gate as G
from backend.web.core import mailbox as M
from backend.web.core import placement_caps as C
from backend.web.core import placement_exchange as X
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_log as L
from backend.web.core import placement_offload as O
from backend.web.core import placement_store as PS
from backend.web.core import sleep as S
from tests.unit.test_placement_handoff import _World
from tests.unit.test_placement_targets import _here, _peer


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_RECENT_FILE", str(tmp_path / "placement_recent.json")
    )
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_GATE_FILE", str(tmp_path / "placement_gate.json")
    )
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(Hd, "_tmux_activity", lambda name: None)
    monkeypatch.setattr(X, "is_linked_key", lambda key: True)
    _here(monkeypatch)
    # The sessions these proposals name are here (T-105 drops a gone one's).
    monkeypatch.setattr(O, "_session_gone", lambda title: False)
    for mod in (C, X, Hd, O):
        mod._reset_for_tests()
    yield
    for mod in (C, X, Hd, O):
        mod._reset_for_tests()


def _asleep_world(tmp_path, monkeypatch, **kw):
    """_World's session "build", put to sleep: no agent tmux session, its
    row reads offline (what an asleep row says), its prompt box unreadable
    (there is no box). Every port scan fails the test: an asleep session's
    agent listens on nothing, so none is made."""
    w = _World(tmp_path, monkeypatch, **kw)
    # The real candidate rule, not _World's stub.
    monkeypatch.setattr(Hd, "_not_running", _REAL_NOT_RUNNING)
    w.srv._live_session_name = lambda name: None
    w.srv._worker_order_driver = SimpleNamespace(agent_deferred=lambda i: False)
    w.srv.ENGINE.instances["build"].Paused = lambda: False
    w.launches = []
    w.srv._ensure_agent_session = lambda inst, title: (
        w.launches.append(title) or ("mf_build", None)
    )
    w.srv._republish_session = lambda title: None
    w.srv._QUEUE_STATE = {}
    monkeypatch.setattr(S, "_server", lambda: w.srv)
    monkeypatch.setattr(
        Hd,
        "_row",
        lambda t: {
            "title": t,
            "activity": "offline",
            "status": "ready",
            "sleeping": {},
        },
    )
    monkeypatch.setattr(Hd, "_draft_in_box", lambda inst, t: None)

    def no_scan(title):
        raise AssertionError("a port scan for a session with no agent")

    monkeypatch.setattr(Hd, "serving_ports", no_scan)
    monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)

    async def has_repo(inst, title, dev, run):
        return None

    monkeypatch.setattr(Hd, "_refuse_bundle_only", has_repo)
    S.mark("build", S.REASON_MEMORY, 900)
    return w


_REAL_NOT_RUNNING = Hd._not_running


def _rig_takes(monkeypatch, *, takes=True, level="ok", mode="on"):
    """rig (the device _World's moves go to) as an exchanged peer, switched
    on to take sessions or not; this computer reads short on memory."""
    _peer("rig", "ML-Rig-2023", level=level)
    PS.update({"auto_move": mode, "targets": {"rig": {"takes": takes}}})


def _tight(monkeypatch, level="low"):
    monkeypatch.setattr(O, "_memory_snapshot", lambda: {"level": level})


# --------------------------------------------------------------------------- #
# Candidates
# --------------------------------------------------------------------------- #
class TestCandidates:
    def test_an_asleep_session_may_move_by_itself(self, tmp_path, monkeypatch):
        _asleep_world(tmp_path, monkeypatch)
        assert Hd.dormant("build") == Hd.DORMANT_ASLEEP
        inst, _row = Hd.checks("build", auto=True)
        assert inst is not None
        assert Hd.stays("build") == ""

    def test_a_session_waiting_for_memory_may_move(self, tmp_path, monkeypatch):
        _asleep_world(tmp_path, monkeypatch)
        S.drop("build")
        monkeypatch.setattr(G, "waiting", lambda t: {"title": t, "position": 1})
        assert Hd.dormant("build") == Hd.DORMANT_WAITING
        Hd.checks("build", auto=True)
        assert Hd.stays("build") == ""

    def test_asleep_since_a_shutdown_moves_only_by_hand(self, tmp_path, monkeypatch):
        """Only a person wakes a boot-sleeper (core.sleep): a move by itself
        would start it there by the back door."""
        _asleep_world(tmp_path, monkeypatch)
        S.mark("build", S.REASON_SHUTDOWN)
        with pytest.raises(Hd.Refusal) as got:
            Hd.checks("build", auto=True)
        assert got.value.code == "boot_asleep"
        assert Hd.stays("build") == "asleep since the computer was turned off"
        Hd.checks("build")  # by hand it may

    def test_a_paused_or_never_started_session_still_stays(self, tmp_path, monkeypatch):
        w = _asleep_world(tmp_path, monkeypatch)
        S.drop("build")
        assert Hd.stays("build") == "its agent isn't running"
        S.mark("build", S.REASON_MEMORY)
        w.srv.ENGINE.instances["build"].Paused = lambda: True
        assert Hd.stays("build") == "its agent isn't running"

    def test_the_ladder_offers_sleepers_with_work_and_memory_waiters(self, monkeypatch):
        rows = [
            {"title": "idle", "activity": "idle"},
            {"title": "nap", "activity": "offline", "sleeping": {}},
            {"title": "nap-mail", "activity": "offline", "sleeping": {}},
            {
                "title": "nap-queue",
                "activity": "offline",
                "sleeping": {},
                "queue": {"pending": 1},
            },
            {"title": "held", "activity": "offline"},
            {"title": "dead", "activity": "offline"},
        ]
        monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
        asleep = {"nap", "nap-mail", "nap-queue"}
        monkeypatch.setattr(S, "is_sleeping", lambda t: t in asleep)
        monkeypatch.setattr(G, "waiting", lambda t: {"at": 1} if t == "held" else None)
        monkeypatch.setattr(Hd, "_unread", lambda t: 1 if t == "nap-mail" else 0)
        got = {c["title"] for c in O._fallback_candidates(limit=0)}
        assert got == {"idle", "nap-mail", "nap-queue", "held"}


# --------------------------------------------------------------------------- #
# The move, with no live process
# --------------------------------------------------------------------------- #
class TestMoveWithoutAnAgent:
    def test_an_asleep_session_moves_and_takes_what_waited(self, tmp_path, monkeypatch):
        w = _asleep_world(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        w.queue["build"]["items"] = [{"id": "q1", "text": "also run the linter"}]
        removed = []
        w.srv._prompt_queue.remove_item = staticmethod(
            lambda t, i: removed.append((t, i))
        )
        msg = M.post("build", "the API changed, rebase first", sender="lead")
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert w.launches == []  # never woken here
        assert w.closed_here == [("build", False)]
        brief = w.created[0]["prompt"]
        assert "While you were asleep" in brief
        assert "Queued prompt: also run the linter" in brief
        assert "Message from lead: the API changed, rebase first" in brief
        # Taken off the original (a reopened one never sends them twice).
        assert removed == [("build", "q1")]
        assert M.unread_count("build") == 0 and M.get("build", msg["id"])
        assert not S.is_sleeping("build")

    def test_a_memory_waiter_moves_and_leaves_the_gate(self, tmp_path, monkeypatch):
        w = _asleep_world(tmp_path, monkeypatch)
        S.drop("build")
        monkeypatch.setattr(G, "waiting", lambda t: {"title": t, "position": 1})
        cancelled = []
        monkeypatch.setattr(G, "cancel", lambda t: cancelled.append(t) or True)
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        assert cancelled == ["build"] and w.launches == []
        assert "While you were waiting for memory" not in w.created[0]["prompt"]

    @pytest.mark.parametrize("what", ["prompt", "message", "agent"])
    def test_anything_new_during_the_move_keeps_it_here(
        self, tmp_path, monkeypatch, what
    ):
        def arrive(w):
            assert Hd.moving("build")
            if what == "prompt":
                w.queue["build"]["items"] = [{"id": "q9", "text": "and this"}]
            elif what == "message":
                M.post("build", "one more thing", sender="lead")
            else:
                w.srv._live_session_name = lambda name: name

        w = _asleep_world(tmp_path, monkeypatch, during=arrive)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed", res
        assert w.closed_here == [] and w.rolled_back == ["build"]
        assert S.is_sleeping("build")  # still asleep here, nothing lost


# --------------------------------------------------------------------------- #
# Nothing a person or agent wrote is lost by a move (second read M1)
# --------------------------------------------------------------------------- #
def _removing(w):
    """The queue's remove_item, really removing (and recorded)."""
    removed = []

    def remove_item(t, i):
        removed.append((t, i))
        items = w.queue.get(t, {}).get("items") or []
        w.queue[t]["items"] = [it for it in items if it["id"] != i]

    w.srv._prompt_queue.remove_item = staticmethod(remove_item)
    return removed


def _conversations(w, monkeypatch, ok=False):
    """send_conversation, recorded: ``ok`` = it travelled (transfer c1)."""
    from backend.web.core import session_handoff as SH

    sent = []

    async def send(dev, inst, title, run):
        sent.append(title)
        if not ok:
            return {"ok": False, "reason": "it can't move", "handoff": None, "sent": []}
        return {
            "ok": True,
            "reason": "",
            "handoff": {"agent": "claude", "id": "s1", "transfer": "c1", "files": []},
            "sent": [],
        }

    monkeypatch.setattr(SH, "send_conversation", send)
    monkeypatch.setattr(SH, "conversation_changed", lambda sent: "")
    return sent


def _gone_answer(w, monkeypatch, discarded):
    """The device made no copy for the move: its abort answers gone, with
    the transfers it dropped (None: an older MindFlock, no such field)."""
    from backend.web.core import remote as R

    async def post_json(dev, path, body, timeout=0):
        if path.endswith("/abort"):
            w.aborted.append(path)
            w.abort_bodies.append(body)
            ans = {"ok": True, "gone": True}
            if discarded is not None:
                ans["discarded"] = list(discarded)
            return 200, ans
        return 200, {}

    monkeypatch.setattr(R, "post_json", post_json)


class TestWhatWaitedTravelsWhole:
    def test_a_long_queued_prompt_and_message_travel_whole(self, tmp_path, monkeypatch):
        w = _asleep_world(tmp_path, monkeypatch)
        long_q = "step " * 2000 + "AND THE LAST STEP"  # 10,017 characters
        long_m = "note " * 1500 + "SIGNED, LEAD"
        w.queue["build"]["items"] = [{"id": "q1", "text": long_q}]
        removed = _removing(w)
        M.post("build", long_m, sender="lead")
        res = w.move()
        assert res["state"] == "done", (res.get("code"), res.get("error"))
        brief = w.created[0]["prompt"]
        assert "Queued prompt: " + long_q in brief
        assert "Message from lead: " + long_m in brief
        assert removed == [("build", "q1")] and M.unread_count("build") == 0

    def test_too_much_text_waiting_refuses_the_move_and_keeps_it_all(
        self, tmp_path, monkeypatch
    ):
        w = _asleep_world(tmp_path, monkeypatch)
        big = "x" * 60_000
        w.queue["build"]["items"] = [
            {"id": "q1", "text": big},
            {"id": "q2", "text": big + "!"},
        ]
        removed = _removing(w)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert "120,001 characters" in res["error"]
        assert w.created == [] and w.closed_here == [] and removed == []
        assert [i["text"] for i in w.queue["build"]["items"]] == [big, big + "!"]
        assert S.is_sleeping("build")
        assert Hd.stays("build") == "too much waiting for it to carry"

    def test_multi_byte_text_under_the_character_count_refuses_the_move(
        self, tmp_path, monkeypatch
    ):
        """Lead's #580 item 8: the copy's first prompt is held to 100,000
        BYTES. A queued prompt of 40,000 characters (under the 100,000
        character count) in three-byte letters is 120,000 bytes: refused
        before anything is sent, nothing taken off here."""
        from backend.web.core import session_handoff as SH

        w = _asleep_world(tmp_path, monkeypatch)
        text = "日" * 40_000
        assert len(text) < Hd.CARRY_MAX_CHARS < SH.prompt_bytes(text)
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        removed = _removing(w)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert "bytes, more than one prompt holds (100,000)" in res["error"]
        assert w.created == [] and w.closed_here == [] and removed == []
        assert [i["text"] for i in w.queue["build"]["items"]] == [text]
        assert S.is_sleeping("build")
        assert Hd.stays("build") == "too much waiting for it to carry"

    def test_the_whole_first_prompt_is_measured_before_the_create(
        self, tmp_path, monkeypatch
    ):
        """Second read #3: what waited fits on its own, but with the brief
        and the conversation's summary around it the first prompt would be
        over the limit. Refused BEFORE anything is sent: no patch, no
        branch, no conversation, no create, nothing to roll back there,
        nothing taken off here, still asleep."""
        from backend.web.core import session_handoff as SH

        w = _asleep_world(tmp_path, monkeypatch)
        convs = _conversations(w, monkeypatch)
        text = "x" * 98_000
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        M.post("build", "é" * 900, sender="lead")  # 1,800 bytes
        removed = _removing(w)
        assert Hd.carry_refusal(Hd.carried_input("build"), Hd.DORMANT_ASLEEP) == ""
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert "its first prompt would be" in res["error"]
        assert "100,000" in res["error"]
        # Nothing was sent to the other device, so nothing to drop there.
        assert w.transfers == [] and w.shipped == [] and convs == []
        assert w.created == [] and w.aborted == [] and w.rolled_back == []
        assert w.closed_here == [] and removed == []
        assert [i["text"] for i in w.queue["build"]["items"]] == [text]
        assert M.unread_count("build") == 1 and S.is_sleeping("build")
        assert SH.FIRST_PROMPT_MAX_BYTES == 100_000
        assert L.rows()[0]["kind"] == "move.refused"

    def test_the_measure_counts_the_conversation_summary(self, tmp_path, monkeypatch):
        """The summary read before sending is part of the measure (and is
        the one sent): a summary that tips it over refuses the move."""
        from backend.web.core import session_handoff as SH

        w = _asleep_world(tmp_path, monkeypatch)
        _conversations(w, monkeypatch)
        w.queue["build"]["items"] = [{"id": "q1", "text": "y" * 70_000}]
        monkeypatch.setattr(SH, "summary_part", lambda inst, here: "")
        assert w.move()["state"] == "done"
        w2 = _asleep_world(tmp_path / "again", monkeypatch)
        _conversations(w2, monkeypatch)
        w2.queue["build"]["items"] = [{"id": "q1", "text": "y" * 70_000}]
        S.mark("build", S.REASON_MEMORY, 900)
        monkeypatch.setattr(
            SH, "summary_part", lambda inst, here: "\n\n" + "s" * 30_000
        )
        res = w2.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert w2.transfers == [] and w2.created == []

    def test_the_git_way_needs_no_room_for_the_bundles_lists(
        self, tmp_path, monkeypatch
    ):
        """The headroom is only for what sending can tell: the git way's
        brief is known whole, so 90,000 bytes waiting still fit; the bundle
        way allows for its two file lists and refuses them."""
        w = _asleep_world(tmp_path, monkeypatch)
        _conversations(w, monkeypatch)
        w.queue["build"]["items"] = [{"id": "q1", "text": "y" * 90_000}]

        async def checkout(dev, facts):
            return "/there/src", "origin"

        monkeypatch.setattr(Hd, "_find_checkout", checkout)
        res = w.move()
        assert res["state"] == "done", res
        assert w.shipped == [("/there/src", "origin")]
        assert Hd.first_prompt_headroom(True) > Hd.first_prompt_headroom(False)
        w2 = _asleep_world(tmp_path / "again", monkeypatch)
        _conversations(w2, monkeypatch)
        S.mark("build", S.REASON_MEMORY, 900)
        w2.queue["build"]["items"] = [{"id": "q1", "text": "y" * 90_000}]

        async def none(dev, facts):
            return "", ""

        monkeypatch.setattr(Hd, "_find_checkout", none)
        res = w2.move()
        assert res["state"] == "refused" and "would be up to" in res["error"], res
        assert w2.transfers == []

    def test_a_refused_first_prompt_is_remembered_for_automatic_moves(
        self, tmp_path, monkeypatch
    ):
        """An automatic mover (offload, wake it there) does not pick it again
        while what waits for it is unchanged, for at most an hour; a move by
        hand measures again (sending nothing when still too long)."""
        w = _asleep_world(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        _conversations(w, monkeypatch)
        snaps = []
        real_snapshot = Hd.snapshot
        monkeypatch.setattr(
            Hd, "snapshot", lambda *a, **k: snaps.append(1) or real_snapshot(*a, **k)
        )
        text = "x" * 98_000
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        assert Hd.stays("build") == ""
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert len(snaps) == 1 and w.transfers == []
        assert Hd.stays("build") == "too much waiting for it to carry"
        with pytest.raises(Hd.Refusal) as got:
            Hd.checks("build", auto=True)
        assert got.value.code == "too_much_waiting"
        assert "its first prompt would be" in got.value.message
        Hd.checks("build")  # by hand it is measured again
        again = w.move(auto=True, reason="this computer is short on memory")
        assert again["state"] == "refused" and len(snaps) == 1  # not even a snapshot
        # What waits changed: measured again.
        w.queue["build"]["items"] = [{"id": "q1", "text": "short now"}]
        assert Hd.stays("build") == ""
        # Unchanged but over an hour old: measured again.
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        w.move(auto=True, reason="this computer is short on memory")
        assert Hd.stays("build") == "too much waiting for it to carry"
        later = time.time() + Hd.PROMPT_REFUSED_S + 1
        monkeypatch.setattr(Hd.time, "time", lambda: later)
        assert Hd.stays("build") == ""

    def test_a_late_refusal_drops_what_was_sent_there(self, tmp_path, monkeypatch):
        """The backstop: the brief came out longer once sent than the
        measure allowed for (here: a brief builder that changes its mind).
        The move rolls back, the device is asked to drop the patch and the
        conversation it was sent, nothing is consumed here, and the refusal
        is remembered."""
        from backend.web.core import send_session as SS

        w = _asleep_world(tmp_path, monkeypatch, real=True)
        _conversations(w, monkeypatch, ok=True)
        calls = []

        async def brief(*a, **kw):
            calls.append(1)
            return "short" if len(calls) == 1 else "b" * 60_000

        monkeypatch.setattr(SS, "_brief", brief)
        _gone_answer(w, monkeypatch, discarded=["t1", "c1"])
        text = "x" * 50_000
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        removed = _removing(w)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "too_much_waiting", res
        assert res["cleanup"] == ""
        assert w.transfers and w.created == []
        assert w.abort_bodies == [{"transfers": ["t1", "c1"]}]
        assert w.closed_here == [] and removed == []
        assert [i["text"] for i in w.queue["build"]["items"]] == [text]
        assert S.is_sleeping("build")
        assert Hd.stays("build") == "too much waiting for it to carry"

    def test_what_the_device_kept_is_said(self, tmp_path, monkeypatch):
        """An older MindFlock there drops nothing: the rollback says the
        transfers wait in its inbox."""
        from backend.web.core import send_session as SS

        w = _asleep_world(tmp_path, monkeypatch, real=True)
        _conversations(w, monkeypatch, ok=True)
        calls = []

        async def brief(*a, **kw):
            calls.append(1)
            return "short" if len(calls) == 1 else "b" * 60_000

        monkeypatch.setattr(SS, "_brief", brief)
        _gone_answer(w, monkeypatch, discarded=None)
        w.queue["build"]["items"] = [{"id": "q1", "text": "x" * 50_000}]
        res = w.move()
        assert res["state"] == "rolled_back", res
        assert "2 file transfers sent for this move stayed in ML-Rig-2023's inbox" in (
            res["cleanup"]
        )

    def test_the_receivers_413_drops_what_was_sent_and_is_remembered(
        self, tmp_path, monkeypatch
    ):
        """The device's own limit refused the create (413): the rollback asks
        it to drop the transfers for this move, nothing is consumed here,
        and an automatic mover does not pick it again."""
        from backend.web.core import send_session as SS

        w = _asleep_world(tmp_path, monkeypatch, real=True)
        _conversations(w, monkeypatch, ok=True)

        async def refuse(dev, title, body, after):
            raise SS.Refusal(
                502,
                "device_refused",
                "rig refused to start the session: not taken. " + after,
                device_status=413,
                device_error="not taken: its first prompt would be 100,001 bytes",
            )

        monkeypatch.setattr(SS, "_create", refuse)
        _gone_answer(w, monkeypatch, discarded=["t1", "c1"])
        w.queue["build"]["items"] = [{"id": "q1", "text": "lint"}]
        removed = _removing(w)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "device_refused", res
        assert w.abort_bodies == [{"transfers": ["t1", "c1"]}]
        assert res["cleanup"] == "" and removed == [] and S.is_sleeping("build")
        assert [i["text"] for i in w.queue["build"]["items"]] == ["lint"]
        assert Hd.stays("build") == "too much waiting for it to carry"
        with pytest.raises(Hd.Refusal) as got:
            Hd.checks("build", auto=True)
        assert "rig refused its first prompt" in got.value.message

    def test_what_waits_is_measured_for_the_sessions_real_state(
        self, tmp_path, monkeypatch
    ):
        """Second read #7: a session waiting for memory carries "While you
        were waiting for memory", longer than "asleep": measured as that."""
        from backend.web.core import session_handoff as SH

        empty = {"queue": [{"id": "q1", "text": ""}], "mail": [], "unread": 0}
        head = SH.prompt_bytes(Hd.carried_text(empty, Hd.DORMANT_ASLEEP))
        text = "x" * (SH.FIRST_PROMPT_MAX_BYTES - head)
        c = dict(empty, queue=[{"id": "q1", "text": text}])
        assert SH.prompt_bytes(Hd.carried_text(c, Hd.DORMANT_ASLEEP)) == 100_000
        assert Hd.carry_refusal(c, Hd.DORMANT_ASLEEP) == ""
        assert "bytes, more than one prompt holds" in Hd.carry_refusal(
            c, Hd.DORMANT_WAITING
        )
        w = _asleep_world(tmp_path, monkeypatch)
        S.drop("build")
        monkeypatch.setattr(G, "waiting", lambda t: {"title": t, "position": 1})
        w.queue["build"]["items"] = [{"id": "q1", "text": text}]
        with pytest.raises(Hd.Refusal) as got:
            Hd.checks("build", auto=True)
        assert got.value.code == "too_much_waiting"

    def test_more_unread_messages_than_a_move_carries_refuses_it(
        self, tmp_path, monkeypatch
    ):
        w = _asleep_world(tmp_path, monkeypatch)
        n = 51  # one past what a move carries (Hd.CARRY_MAX_MESSAGES)
        for i in range(n):
            M.post("build", "message %d" % i, sender="lead", delivery="inbox")
        assert M.unread_count("build") == n
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert "%d unread messages" % n in res["error"]
        assert w.created == [] and M.unread_count("build") == n

    def test_an_inbox_that_cant_be_read_refuses_the_move(self, tmp_path, monkeypatch):
        """Unread messages it can't see would stay behind on the closed
        original: it doesn't move."""
        w = _asleep_world(tmp_path, monkeypatch)
        M.post("build", "keep me", sender="lead", delivery="inbox")

        def broken(*a, **k):
            raise OSError("disk error")

        monkeypatch.setattr(M, "fetch", broken)
        res = w.move()
        assert res["state"] == "refused" and res["code"] == "too_much_waiting", res
        assert "inbox could not be read" in res["error"]
        assert w.created == [] and M.unread_count("build") == 1
        assert Hd.stays("build") == "couldn't read what waits for it"

    def test_a_queued_prompt_edited_during_the_move_keeps_it_here(
        self, tmp_path, monkeypatch
    ):
        def edit(w):
            w.queue["build"]["items"] = [{"id": "q1", "text": "lint, then test"}]

        w = _asleep_world(tmp_path, monkeypatch, during=edit)
        w.queue["build"]["items"] = [{"id": "q1", "text": "lint"}]
        removed = _removing(w)
        res = w.move()
        assert res["state"] == "rolled_back" and res["code"] == "changed", res
        assert "edited" in res["error"]
        assert removed == [] and w.closed_here == []
        assert w.queue["build"]["items"][0]["text"] == "lint, then test"

    def test_only_what_the_brief_carried_is_taken_off(self, monkeypatch):
        """An item edited after the last check is left on the original."""
        queue = {"items": [{"id": "q1", "text": "edited"}, {"id": "q2", "text": "b"}]}
        removed = []
        srv = SimpleNamespace(
            _prompt_queue=SimpleNamespace(
                list_queue=lambda t: list(queue["items"]),
                remove_item=lambda t, i: removed.append(i),
            )
        )
        monkeypatch.setattr(Hd, "_srv", lambda: srv)
        monkeypatch.setattr(G, "cancel", lambda t: True)
        monkeypatch.setattr(S, "drop", lambda t: None)
        carried = {
            "queue": [{"id": "q1", "text": "a"}, {"id": "q2", "text": "b"}],
            "mail": [],
        }
        Hd._consume_carried("build", carried)
        assert removed == ["q2"]


# --------------------------------------------------------------------------- #
# Wake it there
# --------------------------------------------------------------------------- #
def _wake(w, why="a message arrived", *, auto=True, settle=10.0):
    """ensure_awake from a worker thread (as the mailbox lane calls it),
    with the server's loop running; waits for a move it started to end."""

    async def main():
        Hd.remember_loop()
        got = await asyncio.to_thread(
            S.ensure_awake,
            w.srv.ENGINE.instances["build"],
            "build",
            why,
            w.srv,
            auto=auto,
        )
        deadline = time.monotonic() + settle
        await asyncio.sleep(0.05)
        while Hd.moving("build") and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        return got

    return asyncio.run(main())


class TestWakeItThere:
    @pytest.fixture
    def asleep(self, tmp_path, monkeypatch):
        w = _asleep_world(tmp_path, monkeypatch)
        monkeypatch.setattr(G, "gate_auto", lambda *a, **k: None)  # room here
        monkeypatch.setattr(
            O,
            "_rows",
            lambda: [{"title": "build", "path": "", "program": "claude", "task": "x"}],
        )
        M.post("build", "please rebase on main", sender="lead")
        return w

    def test_a_message_while_memory_is_tight_wakes_it_on_the_opted_in_device(
        self, asleep, monkeypatch
    ):
        w = asleep
        _rig_takes(monkeypatch)
        _peer("other", "work-pc")  # linked, fine, but not switched on
        _tight(monkeypatch)
        woke, err = _wake(w)
        assert woke is False and err == S.WAKING_THERE % "ML-Rig-2023"
        assert w.launches == []  # its agent never started here
        assert w.closed_here == [("build", False)]
        body = w.created[0]
        assert body["placed_by"]["auto"] is True
        assert "Message from lead: please rebase on main" in body["prompt"]
        assert not Hd.moving("build")  # the hold ended with the move
        done = [r for r in L.rows() if r["kind"] == "move.done"]
        assert done and done[0]["device"] == "rig"

    def test_no_device_opted_in_wakes_it_here(self, asleep, monkeypatch):
        _rig_takes(monkeypatch, takes=False)
        _tight(monkeypatch)
        woke, err = _wake(asleep)
        assert (woke, err) == (True, None)
        assert asleep.launches == ["build"] and asleep.created == []

    def test_memory_fine_wakes_it_here(self, asleep, monkeypatch):
        _rig_takes(monkeypatch)
        _tight(monkeypatch, level="ok")
        assert _wake(asleep) == (True, None)
        assert asleep.launches == ["build"] and asleep.created == []

    def test_only_on_moves_ask_proposes_and_wakes_it_here(self, asleep, monkeypatch):
        """The default stays ask: one proposal, and it wakes here (through
        the launch gate, where it waits for memory)."""
        _rig_takes(monkeypatch, mode="ask")
        _tight(monkeypatch)
        assert _wake(asleep) == (True, None)
        assert asleep.created == []
        props = O.proposals()
        assert [p["title"] for p in props] == ["build"]
        assert props[0]["device"] == "rig"

    def test_a_person_opening_it_or_a_later_send_wakes_it_here(
        self, asleep, monkeypatch
    ):
        _rig_takes(monkeypatch)
        _tight(monkeypatch)

        # A terminal opened (a person): here.
        async def main():
            return await asyncio.to_thread(
                S.ensure_awake,
                asleep.srv.ENGINE.instances["build"],
                "build",
                "terminal opened",
                asleep.srv,
                auto=True,
                person=True,
            )

        assert asyncio.run(main()) == (True, None)
        assert asleep.created == []

    def test_nothing_waiting_wakes_it_here(self, asleep, monkeypatch):
        _rig_takes(monkeypatch)
        _tight(monkeypatch)
        M.mark_read("build", all_unread=True)
        assert _wake(asleep) == (True, None)
        assert asleep.created == []

    def test_a_failed_move_leaves_it_asleep_and_the_next_wake_is_here(
        self, asleep, monkeypatch
    ):
        _rig_takes(monkeypatch)
        _tight(monkeypatch)

        async def bundle_only(inst, title, dev, run):
            raise Hd.Refusal(409, "bundle_only", "no copy there")

        monkeypatch.setattr(Hd, "_refuse_bundle_only", bundle_only)
        woke, err = _wake(asleep)
        assert woke is False and err.startswith("waking on ")
        assert asleep.created == [] and not Hd.moving("build")
        assert S.is_sleeping("build") and M.unread_count("build") == 1
        # The cooldown: the next wake does not try again, it wakes here.
        assert _wake(asleep) == (True, None)
        assert asleep.launches == ["build"]

    def test_a_wake_while_it_moves_is_refused(self, asleep):
        from backend.web.core import input_hold as IH
        from backend.web.core.agent_sessions import MOVING_REFUSED

        IH.hold("build", "being moved to rig")
        try:
            assert S.ensure_awake(
                asleep.srv.ENGINE.instances["build"], "build", "x", asleep.srv
            ) == (False, MOVING_REFUSED)
        finally:
            IH.release("build")
        assert asleep.launches == []

    def test_without_a_known_loop_it_wakes_here(self, asleep, monkeypatch):
        _rig_takes(monkeypatch)
        _tight(monkeypatch)
        Hd._LOOP["loop"] = None
        got = S.ensure_awake(
            asleep.srv.ENGINE.instances["build"],
            "build",
            "a message arrived",
            asleep.srv,
            auto=True,
        )
        assert got == (True, None) and not Hd.moving("build")


# --------------------------------------------------------------------------- #
# T-101 leftovers and T-104's defence in depth
# --------------------------------------------------------------------------- #
class TestNeverMoveLeftovers:
    def test_a_never_move_session_is_never_proposed(self, monkeypatch):
        from backend.web.core import placement as P

        rows = [
            {"title": "web", "activity": "idle", "path": "", "program": "claude"},
            {"title": "api", "activity": "idle", "path": "", "program": "claude"},
        ]
        monkeypatch.setattr(O, "_rows", lambda: [dict(r) for r in rows])
        monkeypatch.setattr(
            P,
            "advise",
            lambda task: {
                "device": "rig",
                "label": "ML-Rig-2023",
                "here": False,
                "blocked": False,
                "reason": "Auto → ML-Rig-2023",
            },
        )
        monkeypatch.setattr(
            Hd, "stays", lambda t: "dev server on :5173" if t == "web" else ""
        )
        cands = [
            {"title": t, "background": True, "turn_idle": True} for t in ("web", "api")
        ]
        made = O.consider(cands, mode="ask")
        assert [m["title"] for m in made] == ["api"]
        assert [p["title"] for p in O.proposals()] == ["api"]
        # Only "web" offered: nothing at all is proposed.
        made = O.consider(cands[:1], mode="ask")
        assert made == [] and [p["title"] for p in O.proposals()] == ["api"]

    def test_a_stays_check_that_fails_proposes_nothing(self, monkeypatch):
        monkeypatch.setattr(
            Hd, "stays", lambda t: (_ for _ in ()).throw(RuntimeError("git hung"))
        )
        assert O._stays("x").startswith("couldn't check it")

    def test_in_place_on_accept_is_the_move_anyway_question(self, monkeypatch):
        O._PROPOSALS["p1"] = {
            "id": "p1",
            "title": "mine",
            "device": "rig",
            "label": "ML-Rig-2023",
            "reason": "short on memory",
            "at": time.time(),
        }

        def checks(title, unchecked_ok=False):
            if not unchecked_ok:
                raise Hd._in_place_ask(SimpleNamespace(Path="/home/me/api"), title, [])
            return None, {}

        started = []
        monkeypatch.setattr(Hd, "checks", checks)
        monkeypatch.setattr(
            Hd,
            "start_background",
            lambda t, d, **kw: started.append((t, d, kw)) or {"state": "running"},
        )
        got = O.accept("p1")
        assert got["code"] == "in_place" and got["ask"] is True
        assert "Move it anyway?" in got["error"]
        assert started == [] and O.proposals()  # the proposal stays
        got = O.accept("p1", unchecked_ok=True)
        assert got["state"] == "running" and started[0][2]["unchecked_ok"] is True


class TestTargetRulesAtTheMove:
    def _world(self, tmp_path, monkeypatch):
        w = _World(tmp_path, monkeypatch)
        monkeypatch.setattr(Hd, "_has_remote", lambda inst: True)
        monkeypatch.setattr(Hd, "serving_ports", lambda title: [])

        async def has_repo(inst, title, dev, run):
            return None

        monkeypatch.setattr(Hd, "_refuse_bundle_only", has_repo)
        return w

    @pytest.mark.parametrize(
        "how, why",
        [
            ("off", "is not switched on to take sessions"),
            ("low", "its memory is low"),
            ("unknown", "has sent no capability report"),
        ],
    )
    def test_an_automatic_move_to_a_device_failing_the_rules_is_refused(
        self, tmp_path, monkeypatch, how, why
    ):
        w = self._world(tmp_path, monkeypatch)
        if how != "unknown":
            _rig_takes(
                monkeypatch, takes=how != "off", level=how if how == "low" else "ok"
            )
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "refused" and res["code"] == "target_refused", res
        assert why in res["error"]
        assert w.created == [] and not Hd.moving("build")

    def test_a_device_passing_the_rules_takes_it(self, tmp_path, monkeypatch):
        w = self._world(tmp_path, monkeypatch)
        _rig_takes(monkeypatch)
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "done", (res.get("code"), res.get("error"))

    def test_a_move_by_hand_is_not_held_to_them(self, tmp_path, monkeypatch):
        w = self._world(tmp_path, monkeypatch)
        _rig_takes(monkeypatch, takes=False)
        assert w.move()["state"] == "done"


# --------------------------------------------------------------------------- #
# A memory waiter's queued start survives a move that rolls back (PR 580, 6)
# --------------------------------------------------------------------------- #
class TestQueuedStartSurvivesARollback:
    """A session waiting for memory has its first start queued in the launch
    gate. While it moves its input is held, and a launch then would be
    refused (``MOVING_REFUSED``): the gate keeps the start queued instead of
    trying it (and dropping it). A move that rolls back finds it still
    waiting; it starts exactly once when memory allows."""

    @pytest.fixture
    def gate(self, monkeypatch):
        from backend import cpu_pressure
        from tests.unit.test_launch_gate import _memory

        G._reset_for_tests()
        monkeypatch.setattr(G, "AUTO_DRAIN", False)
        monkeypatch.setenv("MINDFLOCK_AUTO_LAUNCH_SPACING", "0")
        G.set_probe(lambda: [])
        monkeypatch.setattr(
            cpu_pressure,
            "snapshot",
            lambda fresh=False, proc_root=None: {"level": "ok", "psi": None},
        )
        _memory(monkeypatch, level="low", available=1024**3)
        yield lambda **kw: _memory(monkeypatch, **kw)
        from backend.web.core import input_hold as IH

        IH.release("build")
        G.set_probe(None)
        G._reset_for_tests()

    @staticmethod
    def _queue_start(started):
        """The start as the real launches answer: refused while the move
        holds its input (agent_sessions), else it starts."""
        from backend.web.core import agent_sessions as AS
        from backend.web.core import input_hold as IH

        def launch():
            if IH.reason("build"):
                return AS.MOVING_REFUSED
            started.append("build")
            return None

        G.enqueue("build", launch, kind="wake")

    def test_a_rolled_back_move_keeps_the_queued_start(
        self, tmp_path, monkeypatch, gate
    ):
        started, drained = [], []

        def memory_frees_and_a_message_arrives(w):
            assert Hd.moving("build")
            gate()  # memory reads fine: the gate drains
            drained.append(G.drain_once())
            M.post("build", "one more thing", sender="lead")  # → rolls back

        w = _asleep_world(
            tmp_path, monkeypatch, during=memory_frees_and_a_message_arrives
        )
        S.drop("build")
        monkeypatch.setattr(Hd, "_refuse_target", lambda *a: None)
        self._queue_start(started)
        assert Hd.dormant("build") == Hd.DORMANT_WAITING
        res = w.move(auto=True, reason="this computer is short on memory")
        assert res["state"] == "rolled_back" and res["code"] == "changed", res
        # Not tried while held, so not dropped: still waiting, nothing started.
        assert drained == [None] and started == []
        assert G.waiting("build") is not None
        # The move is over: it starts here, once.
        assert G.drain_once() == "build" and started == ["build"]
        assert G.waiting("build") is None and G.drain_once() is None
        assert started == ["build"]

    def test_a_move_that_begins_after_admission_puts_it_back(self, gate):
        """The narrow race: admitted, then the move holds its input before
        the launch runs. The refused start goes back to the queue."""
        from backend.web.core import agent_sessions as AS
        from backend.web.core import input_hold as IH

        started, begun = [], []

        def launch():
            if not begun:
                begun.append(1)
                IH.hold("build", "being moved to rig")  # the move begins
            if IH.reason("build"):
                return AS.MOVING_REFUSED
            started.append("build")
            return None

        G.enqueue("build", launch, kind="wake")
        gate()
        assert G.drain_once() == "build"
        assert started == [] and G.waiting("build") is not None
        assert G.last_outcome("build") is None  # not recorded as failed
        assert G.drain_once() is None  # held: it keeps its place, untried
        IH.release("build")  # rolled back
        assert G.drain_once() == "build" and started == ["build"]
        assert G.drain_once() is None and started == ["build"]

    def test_a_move_that_is_done_does_not_put_it_back(self, gate):
        """Cancelled while its refused launch was in flight (the move was
        done: the session lives there now): never re-queued, never started."""
        from backend.web.core import agent_sessions as AS
        from backend.web.core import input_hold as IH

        started = []

        def launch():
            if IH.reason("build") or started:
                started.append("again")
                return None
            IH.hold("build", "being moved to rig")
            assert G.cancel("build") is False  # in flight: can't call it back
            return AS.MOVING_REFUSED

        G.enqueue("build", launch, kind="wake")
        gate()
        assert G.drain_once() == "build"
        IH.release("build")
        assert G.waiting("build") is None and G.drain_once() is None
        assert started == []

    def test_a_cancel_while_the_refused_start_settles_is_not_undone(
        self, gate, monkeypatch
    ):
        """Second read m1: the move is done and cancels the start just as
        its refused launch settles. Whichever comes first, the start is not
        left in the queue for a session that now lives elsewhere."""
        from backend.web.core import agent_sessions as AS
        from backend.web.core import input_hold as IH

        def launch():
            IH.hold("build", "being moved to rig")
            return AS.MOVING_REFUSED

        real_log = G._log
        cancels = []

        def log(msg, *a):
            # The settling start's own log line: the move's cancel lands now
            # (on the old code, between reading "cancelled" and re-queueing).
            if msg.startswith("%s waits:") and not cancels:
                cancels.append("asked")
                cancels.append(G.cancel("build"))
            real_log(msg, *a)

        monkeypatch.setattr(G, "_log", log)
        G.enqueue("build", launch, kind="wake")
        gate()
        assert G.drain_once() == "build"
        IH.release("build")
        assert cancels and G.waiting("build") is None

    def test_a_refused_received_copy_never_blocks_the_starts_behind(
        self, gate, monkeypatch
    ):
        """Lead's #580 item 5: a copy still being received, held, with a
        prompt that is not empty: agent_sessions refuses its launch
        (``may_launch_held`` is False), and the gate's skip used to ask only
        "held and not receiving", so it admitted it, got ``MOVING_REFUSED``,
        put it back at the head and admitted it again, forever, while every
        start behind it waited. Now the gate skips any held start: the one
        behind starts, the copy keeps its place untried."""
        from backend.web.core import agent_sessions as AS
        from backend.web.core import input_hold as IH

        monkeypatch.setattr(Hd, "receiving", lambda title: title == "build")
        copy = SimpleNamespace(Prompt="the brief, seeded")
        tried, started = [], []

        def launch_copy():
            # agent_sessions._ensure_agent_session's own refusal.
            tried.append("build")
            if IH.reason("build") and not Hd.may_launch_held(copy, "build"):
                return AS.MOVING_REFUSED
            started.append("build")
            return None

        def launch_other():
            started.append("other")
            return None

        IH.hold("build", "arriving from laptop")
        G.enqueue("build", launch_copy, kind="wake")
        G.enqueue("other", launch_other, kind="wake")
        gate()
        assert G.drain_once() == "other"
        assert started == ["other"] and tried == []
        assert G.drain_once() is None and G.waiting("build") is not None
        IH.release("build")  # released: it starts now, once
        assert G.drain_once() == "build" and started == ["other", "build"]

    def test_a_refusal_the_gate_cannot_see_goes_behind_the_others(self, gate):
        """Whatever refuses with ``MOVING_REFUSED`` while the gate's predicate
        reads no hold (the hold ended in between, or a launch path the
        predicate does not cover), the refused start goes back BEHIND the
        others, never to the head: it can't block them, and it is not
        dropped."""
        from backend.web.core import agent_sessions as AS

        started, tries = [], []

        def stubborn():
            tries.append(1)
            return AS.MOVING_REFUSED

        def launch_other():
            started.append("other")
            return None

        G.enqueue("build", stubborn, kind="wake")
        G.enqueue("other", launch_other, kind="wake")
        gate()
        assert G.drain_once() == "build" and tries == [1]
        assert G.last_outcome("build") is None  # not recorded as failed
        assert G.drain_once() == "other" and started == ["other"]
        assert G.waiting("build") is not None
