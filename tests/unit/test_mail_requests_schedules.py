"""Typed mail, request receipts, the revive wording and schedule hygiene.

Pinned:

* core.mailbox — ``status`` is stored and never typed; a bare status to a
  session waiting on the sender's answer is refused (AnswerOwed); a
  ``question`` stays open until replied to and is typed with a reply hint at
  any depth; ``handoff`` says the work changed hands; the type rides inside
  the ``[MindFlock message …]`` frame; a CLI without the MCP is pointed at
  ``mindflock agent <tool>``; an old stored message reads as plain.
* the routes — ``type`` on POST messages (409 ``answer_owed``),
  ``request_id`` replay on POST messages and POST /api/instances, the
  ``ship:`` receipt routes.
* core.spawn_intent receipts.
* backend.mcp — send_message / spawn_session pass ``type`` / ``request_id``;
  ship_session replays a finished receipt.
* core.revive — the restart prompt is attributed and safe to send twice;
  a queue holding the old wording gets no second copy; a person's Start all
  is paced but never refused.
* core.schedules — precheck and spread.
"""

from __future__ import annotations

import pytest
from fastapi.responses import JSONResponse

from backend.web.core import launch_gate as gate
from backend.web.core import mailbox as mb
from backend.web.core import revive, schedules, send_outcome, spawn_intent
from tests.unit.test_mailbox_routes import _post, env  # noqa: F401 — fixture


@pytest.fixture(autouse=True)
def _clean_receipts():
    spawn_intent._reset_receipts_for_tests()
    yield
    spawn_intent._reset_receipts_for_tests()


# --------------------------------------------------------------------------- #
# mailbox: typed mail
# --------------------------------------------------------------------------- #
def test_status_is_stored_never_typed():
    m = mb.post("a", "tests are green", sender="b", mail_type="status")
    assert m["state"] == "held" and m["type"] == "status"
    assert "never typed" in m["detail"]
    with pytest.raises(ValueError, match="bad type"):
        mb.post("a", "x", sender="b", mail_type="memo")


def test_a_question_stays_open_and_a_bare_status_to_the_asker_is_refused():
    q = mb.post("worker", "which port?", sender="orch", mail_type="question")
    assert [m["id"] for m in mb.open_questions("orch", "worker")] == [q["id"]]
    with pytest.raises(mb.AnswerOwed) as owed:
        mb.post("orch", "still busy", sender="worker", mail_type="status")
    assert owed.value.question_id == q["id"]
    # A plain message and a reply are fine; the reply closes the question.
    mb.post("orch", "hmm", sender="worker")
    mb.post("orch", "8080", sender="worker", reply_to=q["id"])
    assert mb.open_questions("orch", "worker") == []
    mb.post("orch", "now busy", sender="worker", mail_type="status")


def test_typed_framing_rides_inside_the_message_frame():
    q = mb.post("w", "which port?", sender="orch", mail_type="question", now=1.0)
    line, full = mb.render_delivery(dict(q, hop=5), "claude")
    assert full and line.startswith("[MindFlock message %s (question) from" % q["id"])
    # Answered at any depth (the hop hint rule doesn't drop it).
    assert 'reply_to="%s"' % q["id"] in line and "waiting on your answer" in line
    h = mb.post("w", "yours now", sender="orch", mail_type="handoff")
    assert "This work is yours now" in mb.render_delivery(h, "claude")[0]
    # The headline parser still sees the frame.
    from backend.task_headline import _ENVELOPE

    assert _ENVELOPE.match(line)


def test_an_old_message_reads_as_plain():
    assert mb._normalize_msg({"id": "m1_1", "text": "x"})["type"] == ""
    assert mb._normalize_msg({"id": "m1_1", "type": "bogus"})["type"] == ""


def test_pointer_names_the_shell_command_for_a_cli_without_the_mcp(monkeypatch):
    from backend.providers import mcp_attach

    monkeypatch.setattr(mcp_attach, "enabled", lambda: True)
    monkeypatch.setattr(mcp_attach, "supported_providers", lambda: ["claude", "codex"])
    long = mb.post("w", "x " * 2000, sender="orch")
    line, full = mb.render_delivery(long, "aider")
    assert not full and "`mindflock agent check_inbox`" in line
    assert "the check_inbox tool" in mb.render_delivery(long, "codex")[0]
    assert "mcp__mindflock__check_inbox" in mb.render_delivery(long, "claude")[0]
    # Unknown provider: today's wording.
    assert "the check_inbox tool" in mb.render_delivery(long, "")[0]


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
def test_route_type_and_answer_owed(env):  # noqa: F811
    _, st = env
    r = _post(st, "w1", text="which port?", **{"from": "orch", "type": "question"})
    assert r.status_code == 201
    qid = r.json()["message"]["id"]
    r = _post(st, "orch", text="busy", **{"from": "w1", "type": "status"})
    assert r.status_code == 409 and r.json()["answer_owed"] == qid
    assert _post(st, "orch", text="x", type="memo").status_code == 400
    r = _post(st, "w1", text="fyi", **{"from": "orch", "type": "status"})
    assert r.json()["delivery"] == "held"


def test_route_request_id_replays_a_send(env):  # noqa: F811
    _, st = env
    a = _post(st, "w1", text="do it", request_id="r-1", **{"from": "orch"})
    b = _post(st, "w1", text="do it", request_id="r-1", **{"from": "orch"})
    assert a.status_code == b.status_code == 201
    assert b.json()["replayed"] is True
    assert a.json()["message"]["id"] == b.json()["message"]["id"]
    assert len(mb.fetch("w1", unread_only=False)["messages"]) == 1
    # Another recipient is another scope; a bad id is refused.
    assert "replayed" not in _post(st, "other", text="x", request_id="r-1").json()
    assert _post(st, "w1", text="x", request_id=" sp ").status_code == 400


def test_route_request_id_replays_a_spawn(env, monkeypatch):  # noqa: F811
    server, st = env
    made = []

    async def fake_create(payload, person=None, link=None):
        assert "request_id" not in payload
        made.append(payload.get("title"))
        return JSONResponse({"title": "w9", "status": "loading"}, status_code=202)

    monkeypatch.setattr(server._session_create, "create_requested", fake_create)
    one = st.client.post("/api/instances", json={"title": "w9", "request_id": "s1"})
    two = st.client.post("/api/instances", json={"title": "w9", "request_id": "s1"})
    assert one.status_code == two.status_code == 202
    assert two.json() == {
        "title": "w9",
        "status": "loading",
        "replayed": True,
        "request_id": "s1",
    }
    assert made == ["w9"]


def test_ship_receipt_routes(env):  # noqa: F811
    _, st = env
    c = st.client
    body = {"scope": "ship:w1", "request_id": "x1"}
    assert c.post("/api/receipts/claim", json=body).json() == {"state": "new"}
    assert c.post("/api/receipts/claim", json=body).json() == {"state": "running"}
    c.post("/api/receipts/finish", json=dict(body, body={"ok": 1}))
    assert c.post("/api/receipts/claim", json=body).json() == {
        "state": "done",
        "body": {"ok": 1},
    }
    assert (
        c.post(
            "/api/receipts/claim", json={"scope": "spawn", "request_id": "x"}
        ).status_code
        == 400
    )


def test_receipts_unit():
    assert spawn_intent.receipt_begin("s", "a", now=0) is None
    assert spawn_intent.receipt_begin("s", "a", now=1) == ("running", 0, None)
    # A claim that died long ago may run again.
    assert (
        spawn_intent.receipt_begin("s", "a", now=spawn_intent.RECEIPT_STALE_S + 5)
        is None
    )
    spawn_intent.receipt_finish("s", "a", 500, {"error": "x"})
    assert spawn_intent.receipt_get("s", "a") is None  # failures aren't kept
    spawn_intent.receipt_begin("s", "a", now=10)
    spawn_intent.receipt_finish("s", "a", 201, {"id": 1}, now=10)
    assert spawn_intent.receipt_begin("s", "a", now=20) == ("done", 201, {"id": 1})
    assert (
        spawn_intent.receipt_begin("s", "a", now=10 + spawn_intent.RECEIPT_TTL_S + 1)
        is None
    )
    assert not spawn_intent.valid_request_id("") and not spawn_intent.valid_request_id(
        "x" * 129
    )


# --------------------------------------------------------------------------- #
# MCP
# --------------------------------------------------------------------------- #
def test_mcp_passes_type_and_request_id():
    from tests.unit._mcp_fakes import FakeCtx, make_box, row

    box, api, clock = make_box([row("orch"), row("w1", parent="orch", spawned=True)])
    box.send_message(
        {"to": "w1", "text": "q?", "type": "question", "request_id": "r9"},
        FakeCtx(clock),
    )
    posted = [
        p for (m, path, p) in api.calls if m == "POST" and path.endswith("/messages")
    ]
    assert posted[-1]["type"] == "question" and posted[-1]["request_id"] == "r9"


def test_mcp_ship_replays_a_finished_receipt():
    from tests.unit._mcp_fakes import FakeCtx, make_box, row

    box, api, clock = make_box([row("orch"), row("w1", parent="orch", spawned=True)])
    api.top_routes[("POST", "/api/receipts/claim")] = {
        "state": "done",
        "body": {"title": "w1", "depth": "commit", "steps": []},
    }
    out = box.ship_session(
        {"title": "w1", "depth": "commit", "request_id": "k"}, FakeCtx(clock)
    )
    assert out["replayed"] is True and out["title"] == "w1"
    assert not [c for c in api.calls if c[1].endswith("/commit")]


def test_mcp_schemas_take_the_new_fields():
    from backend.mcp import ship as mcp_ship
    from backend.mcp import tools as mcp_tools

    assert mcp_tools._S_SEND["properties"]["type"]["enum"] == [
        "status",
        "question",
        "handoff",
    ]
    assert "request_id" in mcp_tools._S_SEND["properties"]
    assert "request_id" in mcp_tools._S_SPAWN["properties"]
    assert "request_id" in mcp_ship.S_SHIP["properties"]


# --------------------------------------------------------------------------- #
# revive
# --------------------------------------------------------------------------- #
def test_restart_prompt_is_attributed_and_safe_to_send_twice():
    assert revive.CONTINUE_PROMPT == send_outcome.CONTINUE_AFTER_RESTART
    assert revive.CONTINUE_PROMPT.startswith("[MindFlock note: sent automatically")
    assert "do not repeat it" in revive.CONTINUE_PROMPT
    from backend.task_headline import headline

    assert headline(revive.CONTINUE_PROMPT).text == "Continue"


def test_a_queue_with_the_old_wording_gets_no_second_continue(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from backend.web.core import prompt_queue

    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "pq.json"))
    prompt_queue.enqueue("t", revive._LEGACY_CONTINUE_PROMPTS[0])
    srv = SimpleNamespace(_emit_queue_changed=lambda t: None)
    assert revive.queue_continue(srv, "t") is False
    assert revive.queue_continue(srv, "u") is True
    assert revive.queue_continue(srv, "u") is False


def test_a_persons_paced_start_waits_but_is_never_refused(monkeypatch):
    from backend import memory_pressure

    gate._reset_for_tests()
    monkeypatch.setattr(gate, "AUTO_DRAIN", False)
    monkeypatch.setenv("MINDFLOCK_LAUNCH_QUEUE_MAX", "1")
    gate.set_probe(lambda: [])
    GiB = 1024**3
    snap = {
        "level": "critical",
        "available": GiB,
        "total": 20 * GiB,
        "available_pct": 5.0,
        "psi": None,
    }
    monkeypatch.setattr(memory_pressure, "snapshot", lambda fresh=False: dict(snap))
    monkeypatch.setattr(
        memory_pressure,
        "thresholds",
        lambda: {
            "low": (0.15, 2 * GiB, 20.0, 5.0),
            "critical": (0.07, GiB, 40.0, 15.0),
        },
    )
    try:
        gate.enqueue("a", lambda: None, kind="revive", source="boot")
        ran = []
        pub = gate.enqueue(
            "b",
            lambda: ran.append("b"),
            kind="revive",
            source="on demand",
            intent=spawn_intent.PERSON,
            paced=True,
        )
        assert pub["position"] == 2 and not pub.get("started") and ran == []
        assert pub["intent"] == "person"
        assert gate.refused() == []
    finally:
        gate.set_probe(None)
        gate._reset_for_tests()


# --------------------------------------------------------------------------- #
# schedules
# --------------------------------------------------------------------------- #
def test_precheck_normalize():
    assert schedules.normalize_precheck(None) is None
    assert schedules.normalize_precheck("  ") is None
    assert schedules.normalize_precheck("git fetch -q") == {"command": "git fetch -q"}
    assert schedules.normalize_precheck({"command": "x", "timeout_s": 5}) == {
        "command": "x",
        "timeout_s": 5,
    }
    for bad in (
        {"command": "a\nb"},
        {"command": "x", "timeout_s": 0},
        {"command": "x" * 3000},
        5,
    ):
        with pytest.raises(ValueError):
            schedules.normalize_precheck(bad)


def test_precheck_runs_and_reports(tmp_path):
    (tmp_path / "flag").write_text("1")
    ok = schedules.run_precheck({"command": "test -f flag"}, str(tmp_path))
    assert ok["ok"] is True and ok["code"] == 0
    no = schedules.run_precheck({"command": "echo nothing new; exit 1"}, str(tmp_path))
    assert no == {
        "ok": False,
        "code": 1,
        "detail": "precheck exited 1: nothing new",
        "timed_out": False,
    }
    slow = schedules.run_precheck({"command": "sleep 5", "timeout_s": 1})
    assert slow["timed_out"] and not slow["ok"]
    assert schedules.run_precheck(None)["ok"] is True


def test_spread_only_on_the_hour_and_stable():
    on = {"at": "09:00", "days": "daily"}
    off = {"at": "09:17", "days": "daily"}
    a = schedules.spread_offset("nightly", on)
    assert 0 <= a < schedules.SPREAD_MAX_S and a == schedules.spread_offset(
        "nightly", on
    )
    assert schedules.spread_offset("nightly", off) == 0
    assert schedules.spread_offset("x", {"once": "2026-12-10T09:00"}) == 0
    assert schedules.on_the_hour({"cron": "0 9 * * 1-5"})
    assert not schedules.on_the_hour({"cron": "15 9 * * *"})
    assert not schedules.on_the_hour({"cron": "*/30 * * * *"})
    offs = {schedules.spread_offset("t%d" % i, on) for i in range(20)}
    assert len(offs) > 10  # ten schedules at 09:00 don't start together
    slot = 1000.0
    assert not schedules.due_after_spread(slot, "nightly", on, slot + a - 1) or a == 0
    assert schedules.due_after_spread(slot, "nightly", on, slot + a)
    assert schedules.within_spread(slot, "nightly", on, slot) == (a > 0)
