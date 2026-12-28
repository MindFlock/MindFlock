"""A route's session and an Incoming ticket's session start on another
computer WITH their route, exactly once (T-111; core.placement_apply
"A start that carries its route and its ticket").

Two stand-in computers on loopback: this test process is the computer that
is short of memory ("laptop", the real sending code: place_held, the
request id, settle_once, Start it here, place_ticket, over the real HTTP
client), and ``placement_standin.py`` is the other one ("mini", a separate
process with its own home, running the real receiving code: receipts,
receive_carried / finish_carried, request status and cancel). Only the
sessions themselves are pretend. Each side has its own flights store, so
"exactly one computer flies the route" is read off both stores.

Covered: it starts there and flies there only; the answer is lost; the other
computer restarts after arming and after creating; this computer restarts
mid-send; the other computer is full; a late create races the cancel; both
sides settle at once; an older MindFlock refuses (or is skipped) and never
starts it without its route; a ticket's start and what stays here.

Nothing but 127.0.0.1 is contacted; no real ~/.mindflock, tracker or account.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from backend.web.core import flights as F
from backend.web.core import placement as P
from backend.web.core import placement_apply as A
from backend.web.core import placement_caps as C
from backend.web.core import placement_exchange as X
from backend.web.core import placement_headroom as H
from backend.web.core import placement_log as L
from backend.web.core import remote as R
from backend.web.core import send_session as SS
from backend.web.core import spawn_intent as SI

STANDIN = Path(__file__).with_name("placement_standin.py")
ROOT = Path(__file__).resolve().parents[2]

STEPS = [
    {"kind": "agent", "title": "Fix it", "config": {"prompt": "Fix the flaky test"}},
    {"kind": "ship", "title": "Push", "config": {"lane": "push"}},
]


def rep(host, *, level="ok", room=None, starts=("route", "ticket")):
    out = {
        "host": host,
        "label": "",
        "tags": [],
        "headroom": H.normalize(
            {
                "cpu": {"level": "ok", "free_cores": 6},
                "memory": {"free_mb": 12000 if level == "ok" else 300, "level": level},
                "room_for": room,
            }
        ),
        "gpu": {"present": False, "on": None, "devices": []},
        "power": {"battery": False, "on_battery": False, "percent": None},
        "seat": {"here": False},
        "agents": [{"name": "claude", "installed": True, "signed_in": True}],
        "repos": [{"key": "github.com/acme/api", "name": "api"}],
        "creds": {"aws_profiles": []},
        "rules": {"stays": [], "hints": {}},
        "sessions": {"total": 0, "by_repo": {}},
        "auto": "on",
    }
    if starts is not None:
        out["starts"] = list(starts)
    return out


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


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Mini:
    """The other computer: a stand-in process on 127.0.0.1."""

    def __init__(self, home: Path):
        self.home = home
        self.home.mkdir(parents=True, exist_ok=True)
        self.port = _free_port()
        self.proc = None

    def mode(self, m: str, delay: float = 3.0) -> None:
        (self.home / "mode").write_text(m)
        (self.home / "delay").write_text(str(delay))

    def start(self) -> None:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("MINDFLOCK_") and k not in ("CS_WEB_MODE",)
        }
        env["PYTHONPATH"] = str(ROOT)
        try:
            (self.home / "port").unlink()
        except OSError:
            pass
        self.proc = subprocess.Popen(
            [
                sys.executable,
                str(STANDIN),
                "--dir",
                str(self.home),
                "--port",
                str(self.port),
            ],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=open(self.home / "stderr.log", "ab"),
        )
        deadline = time.time() + 60
        while time.time() < deadline:
            if (self.home / "port").exists():
                try:
                    socket.create_connection(("127.0.0.1", self.port), 0.5).close()
                    return
                except OSError:
                    pass
            if self.proc.poll() is not None:
                break
            time.sleep(0.05)
        raise AssertionError(
            "the stand-in did not start: %s"
            % (self.home / "stderr.log").read_text()[-3000:]
        )

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(10)
        self.proc = None

    def restart(self, mode: str = "ok") -> None:
        if self.proc is not None:
            try:
                self.proc.wait(10)  # a crash mode exits by itself
            except subprocess.TimeoutExpired:
                self.stop()
        self.proc = None
        self.mode(mode)
        self.start()

    # what it holds
    def sessions(self) -> list:
        try:
            return json.loads((self.home / "sessions.json").read_text())
        except (OSError, ValueError):
            return []

    def flights(self) -> list:
        try:
            doc = json.loads((self.home / "flights" / "flights.json").read_text())
        except (OSError, ValueError):
            return []
        return list((doc.get("flights") or {}).values())

    def flying(self) -> list:
        return [f for f in self.flights() if f.get("state") not in F.FINAL]

    def bodies(self) -> list:
        try:
            lines = (self.home / "bodies.jsonl").read_text().splitlines()
        except OSError:
            return []
        return [json.loads(x) for x in lines if x.strip()]

    def log(self) -> str:
        try:
            return (self.home / "placement_log.jsonl").read_text()
        except OSError:
            return ""


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """laptop (this process) and mini (the stand-in), linked on loopback."""
    here = tmp_path / "laptop"
    here.mkdir()
    (here / "flights").mkdir()
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(here / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(here / "placement_log.jsonl"))
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(here / "unsettled.json")
    )
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_REQUESTS_FILE", str(here / "requests.json"))
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(here / "flights"))
    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(X, "is_linked_key", lambda key: True)
    monkeypatch.setattr(A, "NO_ANSWER_GAP_S", 0.0)
    C._reset_for_tests()
    X._reset_for_tests()
    SI._reset_receipts_for_tests()
    A._SENDING.clear()
    A._TICKET_LOCKS.clear()

    mini = Mini(tmp_path / "mini")
    mini.mode("ok")
    mini.start()
    world = type("World", (), {})()
    world.mini = mini
    world.mini_report = rep("mac-mini")
    here_cand = cand("laptop", rep("laptop", level="low", room=0), here=True)
    monkeypatch.setattr(
        P,
        "candidates",
        lambda: [here_cand, cand("mini", world.mini_report, takes=True)],
    )
    monkeypatch.setattr(X, "linked", lambda: [{"key": "mini"}])
    monkeypatch.setattr(A, "would_wait", lambda: True)
    dev = {
        "key": "mini",
        "host": "mac-mini",
        "base_url": "http://127.0.0.1:%d" % mini.port,
    }
    monkeypatch.setattr(A, "_device", lambda key: dict(dev) if key == "mini" else None)
    monkeypatch.setattr(R, "is_linked", lambda d: d.get("key") == "mini")
    monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})
    monkeypatch.setattr(R, "_headers_for", lambda *a, **k: {})

    async def no_refresh(key):
        return None

    monkeypatch.setattr(R, "refresh_instances", no_refresh)
    from backend.web.core import remote_origin as RO

    monkeypatch.setattr(RO, "note_placed_out", lambda key, name: None)
    # What starts HERE (a start settled here): recorded, never placed again.
    world.here = []
    world.local = []
    from backend.web.core import session_create as SC

    async def create_result(payload, **kw):
        again = await A.place_held(dict(payload), kind=kw.get("auto") or "schedule")
        assert again is None, "a start settled here is never placed again"
        assert "route_start" not in payload, "a create here never carries the route"
        world.here.append((dict(payload), kw))
        world.local.append(payload.get("title"))
        return 202, {"title": payload.get("title")}

    monkeypatch.setattr(SC, "create_result", create_result)
    monkeypatch.setattr(A, "_local_exists", lambda t: t in world.local)
    yield world
    mini.stop()

    async def close():
        if R._HTTP is not None and not R._HTTP.closed:
            await R._HTTP.close()

    try:
        asyncio.run(close())
    except Exception:  # noqa: BLE001
        pass
    R._HTTP = None


def run(coro):
    async def go():
        R._HTTP = None  # one client per loop
        try:
            return await coro
        finally:
            if R._HTTP is not None and not R._HTTP.closed:
                await R._HTTP.close()
            R._HTTP = None

    return asyncio.run(go())


def route_payload(title="nightly-fix", **kw):
    plan = {"id": "nightly", "name": "Nightly fix", "steps": F.normalize_steps(STEPS)}
    return dict(
        {
            "title": title,
            "prompt": "Fix the flaky test",
            "repo": "github.com/acme/api",
            "from": "schedule",
            "route_start": A.route_block(
                plan,
                by="schedule",
                subject={"kind": "schedule", "title": "Nightly fix"},
                seeded=True,
            ),
        },
        **kw,
    )


def here_flying(title=None) -> list:
    return [
        f
        for f in F.list_flights(include_finished=False)
        if title is None or f["session"] == title
    ]


def answer(resp):
    return resp.status_code, json.loads(resp.body)


def one_route_in_the_air(world, title_there="", title_here=""):
    """Exactly one computer flies the route, on exactly one session."""
    there = world.mini.flying()
    here = here_flying()
    assert len(there) + len(here) == 1, (there, here)
    sessions = len(world.mini.sessions()) + len(world.local)
    assert sessions == 1, (world.mini.sessions(), world.local)
    if title_there:
        assert there and there[0]["session"] == title_there
        assert world.mini.sessions() == [title_there]
    if title_here:
        assert here and here[0]["session"] == title_here
        assert world.local == [title_here]


# --------------------------------------------------------------------------- #
# A route's own session
# --------------------------------------------------------------------------- #
def test_it_starts_there_and_its_route_flies_there_only(pair):
    payload = route_payload()
    resp = run(A.place_held(payload, kind="flight"))
    status, body = answer(resp)
    assert status == 202 and body["placed"] is True
    assert body["title"] == "mini::nightly-fix"
    # The caller's create never carries the route on.
    assert "route_start" not in payload
    one_route_in_the_air(pair, title_there="nightly-fix")
    f = pair.mini.flying()[0]
    assert f["plan_name"] == "Nightly fix" and [s["kind"] for s in f["steps"]] == [
        "agent",
        "ship",
    ]
    # The session's first prompt was the route's first stop: not sent twice.
    assert f["step_states"][f["steps"][0]["id"]]["state"] == "running"
    assert f["by"] == "schedule"
    # The create carried the plan marker and the route, and nothing of this
    # computer's own (its folder was translated there).
    sent = pair.mini.bodies()[-1]
    assert sent["plan"] == A.ROUTE_CARRIED and sent["route_start"]["v"] == A.CARRY_V
    assert sent["repo_path"].endswith("checkout")
    assert "Its route came with it" in pair.mini.log()


def test_a_lost_answer_settles_as_started_there(pair, monkeypatch):
    monkeypatch.setattr(SS, "CREATE_TIMEOUT_S", 0.5)
    pair.mini.mode("slow", delay=3.0)
    resp = run(A.place_held(route_payload(), kind="flight"))
    status, body = answer(resp)
    assert status == 202 and body["placed"] is True, body
    assert body["title"] == "mini::nightly-fix"
    one_route_in_the_air(pair, title_there="nightly-fix")
    assert pair.here == []


def test_the_other_computer_full_starts_it_here_and_its_armed_route_is_cancelled(
    pair,
):
    pair.mini.mode("full")
    payload = route_payload()
    got, why = run(A.place_held_why(payload, kind="flight"))
    assert got is None
    assert "mac-mini could not take it" in why and "low on memory" in why
    assert "route_start" not in payload  # the caller arms it here itself
    assert pair.mini.flying() == [] and pair.mini.sessions() == []
    # The route it armed before the refusal is cancelled there.
    assert [f["state"] for f in pair.mini.flights()] == ["cancelled"]


def test_the_other_computer_restarts_after_arming_then_it_runs_here_once(pair):
    pair.mini.mode("crash_after_arm")
    resp = run(A.place_held(route_payload(), kind="flight"))
    status, body = answer(resp)
    assert status == 202 and body.get("unknown") is True, body
    assert "Waiting to hear from mac-mini" in body["waiting"]
    # Not started here, not flown here while it is not known.
    assert pair.here == [] and here_flying() == []
    pair.mini.restart("ok")
    n = run(A.settle_once())
    assert n == 1
    # Never seen there (it died before the session): cancelled there, which
    # cancelled the route it armed; started here once, its route armed here.
    assert pair.mini.flying() == [] and pair.mini.sessions() == []
    one_route_in_the_air(pair, title_here="nightly-fix")
    f = here_flying()[0]
    assert f["plan_name"] == "Nightly fix" and f["by"] == "schedule"
    # Settling again changes nothing.
    run(A.settle_once())
    one_route_in_the_air(pair, title_here="nightly-fix")


def test_the_other_computer_restarts_after_creating_then_it_flies_there(pair):
    pair.mini.mode("crash_after_create")
    resp = run(A.place_held(route_payload(), kind="flight"))
    assert answer(resp)[1].get("unknown") is True
    pair.mini.restart("ok")
    assert run(A.settle_once()) == 1
    one_route_in_the_air(pair, title_there="nightly-fix")
    assert pair.here == []


def test_this_computer_restarts_mid_send_then_it_flies_there(pair):
    pair.mini.mode("slow", delay=4.0)

    async def go():
        task = asyncio.ensure_future(A.place_held(route_payload(), kind="flight"))
        for _ in range(200):
            if pair.mini.sessions():
                break
            await asyncio.sleep(0.05)
        task.cancel()  # the server stops in the middle of the send
        try:
            await task
        except asyncio.CancelledError:
            pass

    run(go())
    assert [i["state"] for i in A.unsettled(open_only=False)] == ["sending"]
    A._SENDING.clear()  # a new process: nothing in flight in memory
    pair.mini.mode("ok")
    assert run(A.settle_once()) == 1
    one_route_in_the_air(pair, title_there="nightly-fix")
    assert pair.here == []


def test_a_late_create_after_the_cancel_starts_nothing_there(pair, monkeypatch):
    monkeypatch.setattr(SS, "CREATE_TIMEOUT_S", 0.5)
    pair.mini.mode("late", delay=2.5)
    payload = route_payload()
    got, why = run(A.place_held_why(payload, kind="flight"))
    # Never seen there after every ask, cancelled there: it goes on here (the
    # caller arms the route here, as for any start that stays).
    assert got is None and "never saw it" in why
    time.sleep(3.0)  # the late create reaches the other computer now
    assert pair.mini.sessions() == [] and pair.mini.flights() == []


def test_both_sides_settling_at_once_start_it_once(pair):
    pair.mini.mode("crash_after_arm")
    resp = run(A.place_held(route_payload(), kind="flight"))
    assert answer(resp)[1].get("unknown") is True
    rid = A.unsettled()[0]["id"]
    pair.mini.restart("ok")

    async def go():
        return await asyncio.gather(
            A.settle_once(), A.settle_once(), A.start_here(rid), A.settle_once()
        )

    run(go())
    run(A.settle_once())
    one_route_in_the_air(pair, title_here="nightly-fix")
    assert pair.mini.flying() == []


def test_an_older_mindflock_refuses_it_and_it_stays_here(pair):
    # Its report claims it can (a stale one): the create still can't start
    # without its route — the plan marker is a route it has not got.
    pair.mini.mode("old")
    payload = route_payload()
    got, why = run(A.place_held_why(payload, kind="flight"))
    assert got is None
    assert "no such route" in why
    assert pair.mini.sessions() == []
    sent = pair.mini.bodies()[-1]
    assert sent["plan"] == A.ROUTE_CARRIED


def test_an_older_mindflock_is_skipped(pair):
    pair.mini_report = rep("mac-mini", starts=None)
    payload = route_payload()
    payload.pop("title", None)  # a route's start has none yet
    got, why = run(A.place_held_why(payload, kind="flight"))
    assert got is None
    assert (
        why
        == "mac-mini runs an older MindFlock that can't take a start with its route yet"
    )
    assert pair.mini.bodies() == []  # nothing was sent
    log = Path(os.environ["MINDFLOCK_PLACEMENT_LOG"]).read_text().splitlines()
    (row,) = [json.loads(ln) for ln in log if "older MindFlock" in ln]
    assert row["session"]  # which start it was about, though it has no name yet


# --------------------------------------------------------------------------- #
# An Incoming ticket's session (the pipeline asks place_ticket)
# --------------------------------------------------------------------------- #
def ticket_ask(**kw):
    return dict(
        {
            "title": "sc-42-fix-login",
            "prompt": "Ticket sc-42: Fix the login page\n\nIt 500s.",
            "repo_url": "https://github.com/acme/api",
            "program": "claude",
            "branch": "feature/sc-42/fix-login",
            "attachments": 0,
            "branch_here": False,
            "red_zones": False,
            "plan_id": "",
            "subject": {
                "kind": "ticket",
                "source": "shortcut",
                "id": "42",
                "title": "Fix the login page",
                "url": "https://app.example/story/42",
            },
            "source": "shortcut",
            "id": "42",
            "name": "Fix the login page",
            "url": "https://app.example/story/42",
        },
        **kw,
    )


def test_a_ticket_starts_there_with_its_route_and_no_credential(pair):
    plan = F.save_plan({"name": "Ticket route", "steps": STEPS})
    got = run(A.place_ticket(ticket_ask(plan_id=plan["id"])))
    assert got["placed"] is True and got["title"] == "mini::sc-42-fix-login", got
    f = pair.mini.flying()
    assert len(f) == 1 and f[0]["session"] == "sc-42-fix-login"
    assert f[0]["by"] == "intake" and f[0].get("auto") is True
    assert f[0]["subject"]["kind"] == "ticket" and f[0]["subject"]["id"] == "42"
    assert here_flying() == []
    sent = pair.mini.bodies()[-1]
    assert sent["from"] == "incoming"
    assert set(sent["ticket"]) <= {
        "source",
        "id",
        "name",
        "url",
        "repo_url",
        "branch",
        "attachments",
        "branch_here",
        "red_zones",
        "follows",
    }
    text = json.dumps(sent).lower()
    for word in ("token", "password", "secret", "api_key", "authorization"):
        assert word not in text
    # Asked again (the pipeline lost the answer): told it started there,
    # nothing sent twice.
    again = run(A.place_ticket(ticket_ask(plan_id=plan["id"])))
    assert again["placed"] is True and again["title"] == "mini::sc-42-fix-login"
    assert len(pair.mini.bodies()) == 1
    assert A.ticket_outcome("sc-42-fix-login") == "mini::sc-42-fix-login"


def test_a_ticket_with_attached_files_stays_here(pair):
    got = run(A.place_ticket(ticket_ask(attachments=2)))
    assert got == {
        "placed": False,
        "reason": "its ticket has 2 attached files, and they are downloaded only "
        "on this computer",
    }
    assert pair.mini.bodies() == []


def test_a_ticket_whose_route_updates_the_tracker_stays_here(pair):
    plan = F.save_plan(
        {
            "name": "With ticket stop",
            "steps": STEPS + [{"kind": "ticket", "config": {"state": "Done"}}],
        }
    )
    got = run(A.place_ticket(ticket_ask(plan_id=plan["id"])))
    assert got["placed"] is False
    assert "only this computer signs in to the tracker" in got["reason"]
    assert pair.mini.bodies() == []


def test_a_ticket_whose_answer_was_lost_is_settled_then_told_once(pair):
    pair.mini.mode("crash_after_create")
    got = run(A.place_ticket(ticket_ask()))
    assert got["placed"] is False and got["unknown"] is True
    # The pipeline, reading the store itself: not known yet — start nothing.
    assert A.ticket_outcome("sc-42-fix-login") is None
    # Asked again before it is known: still waiting, nothing sent again.
    again = run(A.place_ticket(ticket_ask()))
    assert again.get("unknown") is True and len(pair.mini.bodies()) == 1
    pair.mini.restart("ok")
    assert run(A.settle_once()) == 1
    assert A.ticket_outcome("sc-42-fix-login") == "mini::sc-42-fix-login"
    told = run(A.place_ticket(ticket_ask()))
    assert told["placed"] is True and told["title"] == "mini::sc-42-fix-login"
    assert len(pair.mini.bodies()) == 1
    assert pair.mini.sessions() == ["sc-42-fix-login"]


def test_a_ticket_never_seen_there_goes_back_to_the_pipeline(pair):
    pair.mini.mode("crash_after_arm")
    got = run(A.place_ticket(ticket_ask()))
    assert got.get("unknown") is True
    pair.mini.restart("ok")
    assert run(A.settle_once()) == 1
    # The server never makes a ticket's session itself: the pipeline does.
    assert pair.here == []
    assert A.ticket_outcome("sc-42-fix-login") == ""
    assert pair.mini.sessions() == []


# --------------------------------------------------------------------------- #
# A ticket's effort level and launch flags (core.placement_flags)
# --------------------------------------------------------------------------- #
def test_a_ticket_carries_its_effort_and_checked_flags_there_once(pair):
    pair.mini_report = rep("mac-mini", starts=("route", "ticket", "launch"))
    ask = ticket_ask(
        program="claude --model opus --dangerously-skip-permissions", effort="high"
    )
    got = run(A.place_ticket(ask))
    assert got["placed"] is True and got["title"] == "mini::sc-42-fix-login", got
    sent = pair.mini.bodies()[-1]
    assert sent["program"] == "claude"
    assert sent["carried_launch"] == {
        "v": A.LAUNCH_V,
        "effort": "high",
        "flags": ["--model", "opus"],
    }
    assert "launch_args" not in sent and "extra_launch_args" not in sent
    assert pair.mini.sessions() == ["sc-42-fix-login"]  # it re-checked and took it
    # Asked again: told it started there; nothing sent (or decorated) twice.
    again = run(A.place_ticket(ask))
    assert again["placed"] is True and len(pair.mini.bodies()) == 1


def test_a_ticket_with_an_effort_skips_an_older_mindflock(pair):
    got = run(A.place_ticket(ticket_ask(effort="high")))
    assert got == {
        "placed": False,
        "reason": "mac-mini runs an older MindFlock that can't take a start's "
        "effort level and launch flags yet",
    }
    assert pair.mini.bodies() == []


def test_a_ticket_with_a_flag_that_cannot_travel_stays_here(pair):
    pair.mini_report = rep("mac-mini", starts=("route", "ticket", "launch"))
    got = run(A.place_ticket(ticket_ask(program="claude --settings /home/me/s.json")))
    assert got["placed"] is False
    assert got["reason"] == (
        "it has the launch flag --settings, which may hold something only this "
        "computer has"
    )
    assert pair.mini.bodies() == []


def test_the_other_computer_refuses_a_flag_the_sender_let_through(pair, monkeypatch):
    from backend.web.core import placement_flags as PF

    pair.mini_report = rep("mac-mini", starts=("route", "ticket", "launch"))
    # A sender whose check is broken: the receiver's own check still holds.
    monkeypatch.setattr(PF, "check", lambda agent, argv: (tuple(argv or ()), ""))
    got = run(A.place_ticket(ticket_ask(program="claude --settings x.json")))
    assert got["placed"] is False
    assert "--settings" in got["reason"] and "x.json" not in got["reason"]
    assert pair.mini.sessions() == []
    assert A.ticket_outcome("sc-42-fix-login") == ""  # the pipeline starts it here
