"""A move a person asked for is kept by the server until the session's next
pause, and "Never move this one" (core.move_wait, T-188, SPEC §13.1.1).

The handoff itself (core.placement_handoff.move) is faked here: these tests
pin when a kept move starts, waits, ends and says why, what a restart does
to it, Cancel, and the pin. A "restart" is ``_reset_for_tests`` (nothing in
memory) and a read back of ``move_wait.json`` from tmp_path.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json
from types import SimpleNamespace

import pytest

from backend.web.core import move_wait as MW
from backend.web.core import placement_handoff as Hd
from backend.web.core import send_session as SS
from backend.web.core.send_session import Refusal

CREATED = _dt.datetime(2026, 12, 1, 9, 0, 0)


class _World:
    """Sessions here, a linked computer "mini", and a fake handoff."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.insts = {}
        self.typed = {}
        self.refusal = None  # what checks() raises now
        self.result = {"state": "done"}
        self.moved = []
        self.target = ""
        self.live = None
        self.gate = None  # an asyncio.Event a move waits on
        monkeypatch.setenv("MINDFLOCK_MOVE_WAIT_FILE", str(tmp_path / "move_wait.json"))
        srv = SimpleNamespace(
            ENGINE=SimpleNamespace(instances=self.insts),
            _HUMAN_INPUT_AT=self.typed,
        )
        monkeypatch.setattr(MW, "_srv", lambda: srv)
        monkeypatch.setattr(MW, "_publish", lambda title: None)
        monkeypatch.setattr(MW, "target_why", lambda device, program="": self.target)
        monkeypatch.setattr(
            SS,
            "resolve_device",
            lambda name: (
                {"key": "mini", "host": "mac-mini"}
                if name in ("mini", "mac-mini")
                else (_ for _ in ()).throw(Refusal(400, "no_device", "no %s" % name))
            ),
        )

        def checks(title, *, auto=False, unchecked_ok=False):
            MW.refuse(title, self.insts.get(title), auto=auto)
            if self.refusal is not None:
                raise self.refusal
            return self.insts[title], {}

        async def move(title, device, **kw):
            self.moved.append((title, device, kw))
            if self.gate is not None:
                await self.gate.wait()
            return dict(self.result, title=title, device=device)

        monkeypatch.setattr(Hd, "checks", checks)
        monkeypatch.setattr(Hd, "move", move)
        monkeypatch.setattr(Hd, "_row", lambda t: {"title": t, "activity": "idle"})
        monkeypatch.setattr(Hd, "moves", lambda: [self.live] if self.live else [])
        MW._reset_for_tests()

    def add(self, title, created=CREATED, program="claude"):
        self.insts[title] = SimpleNamespace(
            Title=title, Program=program, CreatedAt=created, Path="/w/" + title
        )
        return self.insts[title]

    def file(self):
        return json.loads((self.tmp / "move_wait.json").read_text())


@pytest.fixture
def w(tmp_path, monkeypatch):
    world = _World(tmp_path, monkeypatch)
    yield world
    MW._reset_for_tests()


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


async def _tick_and_settle():
    started = await MW.tick()
    for t in list(MW._TASKS.values()):
        try:
            await t
        except BaseException:  # noqa: BLE001
            pass
    return started


# --------------------------------------------------------------------------- #
# the server keeps it
# --------------------------------------------------------------------------- #
def test_a_kept_move_is_on_the_row_and_in_the_file(w):
    w.add("api")
    got = MW.request("api", "mini", by="phone")
    assert got["wait"]["stage"] == "waiting"
    assert got["wait"]["label"] == "mac-mini" and got["wait"]["device"] == "mini"
    assert got["wait"]["cancel"] is True and got["wait"]["by"] == "phone"
    rec = w.file()["waits"]["api"]
    assert rec["device"] == "mini" and rec["stage"] == "waiting" and rec["at"] > 0


def test_it_survives_a_restart_and_starts_at_the_pause(w):
    """The window is gone and the server restarted: the move still goes."""
    w.add("api")
    w.refusal = Refusal(
        409,
        "not_at_turn_boundary",
        "api can't move now: its agent is mid-turn (working)",
    )
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert w.moved == []
    MW._reset_for_tests()  # a restart
    assert MW.row("api")["wait"]["stage"] == "waiting"
    w.refusal = None  # its turn ended
    started = run(_tick_and_settle())
    assert started == ["api"]
    assert [m[:2] for m in w.moved] == [("api", "mini")]
    assert w.moved[0][2]["reason"] == "moved by hand"
    assert MW.row("api") is None and w.file()["waits"] == {}


@pytest.mark.parametrize(
    "code",
    ["not_at_turn_boundary", "switching", "draft", "moving", "recovering", "in_flight"],
)
def test_it_never_starts_during_a_turn_a_question_a_switch_or_typed_text(w, code):
    w.add("api")
    w.refusal = Refusal(409, code, "api can't move now")
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert w.moved == []
    assert MW.row("api")["wait"]["stage"] == "waiting"


def test_the_row_says_why_it_still_waits(w):
    w.add("api")
    w.refusal = Refusal(
        409,
        "switching",
        "api is switching to another account — move it once the switch is done",
    )
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert MW.row("api")["wait"]["held"] == "its account is being switched"


def test_it_never_starts_under_a_person_who_is_typing(w):
    import time

    w.add("api")
    w.typed["api"] = time.time() - 3
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert w.moved == []
    w.typed["api"] = time.time() - MW.TYPING_S - 1
    run(_tick_and_settle())
    assert [m[0] for m in w.moved] == ["api"]


def test_a_refusal_that_is_not_about_the_pause_ends_it_with_one_line(w):
    w.add("api")
    w.refusal = Refusal(
        409,
        "fenced",
        "api has a fence (red zones, its worker order or its team run) that holds only on this device — clear it first, or keep it here",
    )
    MW.request("api", "mini")
    run(_tick_and_settle())
    wait = MW.row("api")["wait"]
    assert wait["stage"] == "failed" and w.moved == []
    assert (
        wait["error"]
        == "has a fence (red zones, its worker order or its team run) that holds only on this device"
    )


def test_what_could_not_be_checked_asks_and_move_anyway_allows_it(w):
    w.add("api")
    w.refusal = Refusal(
        409,
        "unchecked",
        "Couldn't check its prompt box for api. Move it anyway?",
        ask=True,
    )
    MW.request("api", "mini")
    run(_tick_and_settle())
    wait = MW.row("api")["wait"]
    assert wait["stage"] == "failed" and wait["ask"].startswith("Couldn't check")
    assert wait["cancel"] is True
    MW.anyway("api")
    assert MW.waiting("api")["unchecked_ok"] is True
    w.refusal = None
    run(_tick_and_settle())
    assert w.moved and w.moved[0][2]["unchecked_ok"] is True


def test_no_answer_from_the_other_computer_keeps_it_here_and_says_so(w):
    w.add("api")
    w.result = {
        "state": "rolled_back",
        "code": "timeout",
        "error": "api: mac-mini did not answer in time — api stays here, nothing lost",
    }
    MW.request("api", "mini")
    run(_tick_and_settle())
    wait = MW.row("api")["wait"]
    assert wait["stage"] == "failed"
    assert wait["error"] == "mac-mini did not answer in time"
    # The line goes at the session's next change.
    run(_tick_and_settle())  # notes what it looked like
    assert MW.row("api")["wait"]["stage"] == "failed"


def _said(monkeypatch):
    """The events emitted while the test runs: [(event, session, data)]."""
    from backend.web.core import events as _events

    said = []
    monkeypatch.setattr(
        _events.BUS,
        "emit",
        lambda event, *, session="", data=None, **kw: said.append(
            (event, session, data)
        ),
    )
    return said


def test_a_failed_move_is_said_once_with_the_computer_and_its_reason(w, monkeypatch):
    """Judge 1.0, first time: the only sign of a failed move was the row's
    grey line. One ``placement.move_failed`` for the toast (Try again, the
    computer in Settings), with the reason in words."""
    said = _said(monkeypatch)
    w.add("api")
    w.result = {"state": "rolled_back", "error": "mac-mini refused the transfer"}
    MW.request("api", "mini")
    run(_tick_and_settle())
    run(_tick_and_settle())  # a second look says nothing again
    failed = [x for x in said if x[0] == "placement.move_failed"]
    assert failed == [
        (
            "placement.move_failed",
            "api",
            {
                "title": "api",
                "device": "mini",
                "label": "mac-mini",
                "error": MW.row("api")["wait"]["error"],
            },
        )
    ]
    assert "refused the transfer" in failed[0][2]["error"]


def test_a_move_that_only_asks_raises_no_toast(w, monkeypatch):
    """ "Couldn't check … Move it anyway?" is asked on the row, not a failure."""
    said = _said(monkeypatch)
    w.add("api")
    w.refusal = Refusal(
        409,
        "unchecked",
        "Couldn't check its prompt box for api. Move it anyway?",
        ask=True,
    )
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert MW.row("api")["wait"]["stage"] == "failed"
    assert [x for x in said if x[0] == "placement.move_failed"] == []


def test_a_failed_line_goes_at_the_next_change(w, monkeypatch):
    w.add("api")
    w.result = {"state": "rolled_back", "error": "mac-mini went offline"}
    MW.request("api", "mini")
    run(_tick_and_settle())
    run(_tick_and_settle())
    monkeypatch.setattr(Hd, "_row", lambda t: {"title": t, "activity": "working"})
    run(_tick_and_settle())
    assert MW.row("api") is None


def test_a_race_with_a_new_turn_goes_back_to_waiting(w):
    w.add("api")
    w.result = {"state": "refused", "code": "not_at_turn_boundary", "error": "mid-turn"}
    MW.request("api", "mini")
    run(_tick_and_settle())
    assert MW.row("api")["wait"]["stage"] == "waiting"


def test_a_restart_in_the_middle_never_starts_the_move_again(w):
    """It was under way: the handoff's own recovery settles it; this module
    says it was cut short and never asks for it again."""
    w.add("api")
    (w.tmp / "move_wait.json").write_text(
        json.dumps(
            {
                "v": 1,
                "waits": {
                    "api": {
                        "device": "mini",
                        "label": "mac-mini",
                        "stage": "moving",
                        "at": 1,
                        "created": CREATED.timestamp(),
                    }
                },
                "pins": {},
            }
        )
    )
    MW._reset_for_tests()
    wait = MW.row("api")["wait"]
    assert wait["stage"] == "failed"
    assert wait["error"] == "MindFlock restarted in the middle of the move"
    run(_tick_and_settle())
    run(_tick_and_settle())
    assert w.moved == []
    assert w.file()["waits"]["api"]["stage"] == "failed"


def test_a_session_that_is_gone_after_the_restart_drops_its_line(w):
    """It had closed here before the restart: it lives on the other computer."""
    (w.tmp / "move_wait.json").write_text(
        json.dumps({"waits": {"api": {"device": "mini", "stage": "moving", "at": 1}}})
    )
    MW._reset_for_tests()
    run(_tick_and_settle())
    assert MW.row("api") is None


def test_one_moving_at_most_max_running(w):
    for t in ("a", "b", "c"):
        w.add(t)
        MW.request(t, "mini")

    async def go():
        w.gate = asyncio.Event()
        await MW.tick()
        n = len(w.moved)
        w.gate.set()
        for t in list(MW._TASKS.values()):
            await t
        return n

    assert run(go()) == MW.MAX_RUNNING


# --------------------------------------------------------------------------- #
# the target
# --------------------------------------------------------------------------- #
def test_a_target_that_can_no_longer_take_it_ends_the_move_after_the_grace(w):
    w.add("api")
    MW.request("api", "mini")
    w.target = "it is not connected"
    run(MW.tick(now=1000.0))
    assert MW.row("api")["wait"]["stage"] == "waiting"
    run(MW.tick(now=1000.0 + MW.UNFIT_GRACE_S - 1))
    assert MW.row("api")["wait"]["stage"] == "waiting"
    run(MW.tick(now=1000.0 + MW.UNFIT_GRACE_S + 1))
    wait = MW.row("api")["wait"]
    assert wait["stage"] == "failed" and wait["error"] == "it is not connected"
    assert w.moved == []


def test_a_target_back_within_the_grace_keeps_the_move(w):
    w.add("api")
    MW.request("api", "mini")
    w.target = "it is not connected"
    run(MW.tick(now=1000.0))
    w.target = ""
    run(_tick_and_settle())
    assert [m[0] for m in w.moved] == ["api"]


def test_target_why_reads_the_peer_report(monkeypatch):
    from backend.web.core import placement_exchange as Ex

    monkeypatch.setattr(Ex, "is_linked_key", lambda k: k != "gone")
    peers = {
        "off": {"stale": True, "report": {}},
        "unsigned": {
            "stale": False,
            "report": {"agents": [{"name": "claude", "signed_in": False}]},
        },
        "battery": {"stale": False, "report": {"power": {"on_battery": True}}},
        "full": {"stale": False, "report": {"headroom": {"room_for": 0}}},
        "ok": {
            "stale": False,
            "report": {"agents": [{"name": "claude", "signed_in": True}]},
        },
    }
    monkeypatch.setattr(Ex, "peers", lambda: peers)
    assert MW.target_why("gone", "claude") == "it is no longer one of your computers"
    assert MW.target_why("off", "claude") == "it is not connected"
    assert MW.target_why("unsigned", "claude") == "Claude isn't signed in there"
    assert MW.target_why("battery", "claude") == "it is on battery"
    assert MW.target_why("full", "claude") == "it has no room"
    assert MW.target_why("ok", "claude") == ""
    assert MW.target_why("nobody-reported-yet", "claude") == ""


# --------------------------------------------------------------------------- #
# Cancel
# --------------------------------------------------------------------------- #
def test_cancel_before_it_starts_drops_it(w):
    w.add("api")
    w.refusal = Refusal(409, "not_at_turn_boundary", "mid-turn")
    MW.request("api", "mini")
    got = MW.cancel("api")
    assert got["wait"] is None and w.file()["waits"] == {}
    w.refusal = None
    run(_tick_and_settle())
    assert w.moved == []


def test_cancel_under_way_stops_it_while_here_can_keep_it(w):
    w.add("api")
    MW.request("api", "mini")
    w.live = {"title": "api", "state": "running", "step": "sending the branch"}

    async def go():
        w.gate = asyncio.Event()
        await MW.tick()
        row = MW.row("api")["wait"]
        assert row["stage"] == "moving" and row["cancel"] is True
        MW.cancel("api")
        for t in list(MW._TASKS.values()):
            try:
                await t
            except BaseException:  # noqa: BLE001
                pass

    run(go())
    assert MW.row("api") is None


def test_once_it_is_closing_here_cancel_is_too_late_and_says_so(w):
    w.add("api")
    MW.request("api", "mini")
    w.live = {"title": "api", "state": "running", "closing": True}

    async def go():
        w.gate = asyncio.Event()
        await MW.tick()
        row = MW.row("api")["wait"]
        assert row["cancel"] is False
        assert (
            row["cancel_why"]
            == "It is closing here and starting on mac-mini: too late to cancel."
        )
        with pytest.raises(MW.TooLate) as e:
            MW.cancel("api")
        assert e.value.code == "too_late"
        w.gate.set()
        for t in list(MW._TASKS.values()):
            await t

    run(go())
    assert MW.row("api") is None  # it went


# --------------------------------------------------------------------------- #
# Never move this one
# --------------------------------------------------------------------------- #
def test_a_pinned_session_is_refused_by_every_move(w):
    inst = w.add("api")
    MW.set_pin("api", True)
    for auto in (True, False):
        with pytest.raises(Refusal) as e:
            MW.refuse("api", inst, auto=auto)
        assert e.value.code == "pinned" and e.value.extra["stays"] == "you pinned it"
    with pytest.raises(Refusal) as e:
        MW.request("api", "mini")
    assert e.value.code == "pinned"
    assert Hd.STAYS_WORDS["pinned"] == "you pinned it"


def test_the_pin_is_kept_through_restart_and_rename_and_bound_to_the_session(w):
    w.add("api")
    MW.set_pin("api", True)
    MW._reset_for_tests()
    assert MW.pinned("api") and MW.row("api") == {"pinned": True, "wait": None}
    MW.rename("api", "api-v2")
    w.insts["api-v2"] = w.insts.pop("api")
    assert MW.pinned("api-v2") and not MW.pinned("api")
    MW._reset_for_tests()
    assert MW.pinned("api-v2")
    # A later session of the same name is not the pinned one.
    w.insts["api-v2"] = SimpleNamespace(
        Title="api-v2", Program="claude", CreatedAt=_dt.datetime(2026, 12, 2), Path="/w"
    )
    assert not MW.pinned("api-v2")


def test_the_rename_registry_carries_it():
    from backend.web.core import rename as R
    from backend.web.core import rename_stores  # noqa: F401 — registers

    assert "move_wait.json" in R.registered_files()


def test_unpin_lets_it_move_again(w):
    w.add("api")
    MW.set_pin("api", True)
    MW.set_pin("api", False)
    assert MW.row("api") is None
    assert MW.request("api", "mini")["wait"]["stage"] == "waiting"


def test_pinning_drops_a_waiting_move(w):
    w.add("api")
    w.refusal = Refusal(409, "not_at_turn_boundary", "mid-turn")
    MW.request("api", "mini")
    got = MW.set_pin("api", True)
    assert got == {"pinned": True, "wait": None}
    w.refusal = None
    run(_tick_and_settle())
    assert w.moved == []


def test_an_automatic_move_leaves_a_session_a_person_asked_to_move(w):
    inst = w.add("api")
    MW.request("api", "mini")
    with pytest.raises(Refusal) as e:
        MW.refuse("api", inst, auto=True)
    assert e.value.code == "move_asked"
    MW.refuse("api", inst, auto=False)  # the person's own move goes


def test_checks_honours_the_pin_for_a_person_and_the_ladder(tmp_path, monkeypatch):
    """The real gate (placement_handoff.checks): one session here, idle, at a
    turn boundary; pinned, nothing moves it."""
    from tests.unit.test_placement_never_move import _Here

    monkeypatch.setenv("MINDFLOCK_MOVE_WAIT_FILE", str(tmp_path / "move_wait.json"))
    MW._reset_for_tests()
    here = _Here(tmp_path, monkeypatch)
    monkeypatch.setattr(MW, "_inst", lambda t: here.inst if t == "web" else None)
    monkeypatch.setattr(MW, "_publish", lambda title: None)
    Hd.checks("web")  # movable by hand before the pin
    MW.set_pin("web", True)
    for auto in (False, True):
        with pytest.raises(Refusal) as e:
            Hd.checks("web", auto=auto)
        assert e.value.code == "pinned"
    assert Hd.stays("web") == "you pinned it"
    MW._reset_for_tests()


# --------------------------------------------------------------------------- #
# the routes
# --------------------------------------------------------------------------- #
class TestRoutes:
    @pytest.fixture
    def c(self, w, monkeypatch):
        from fastapi.testclient import TestClient

        from backend.web import server

        monkeypatch.delenv("CS_WEB_MODE", raising=False)
        monkeypatch.setenv("MINDFLOCK_AUTH", "0")
        monkeypatch.setattr(
            server, "ENGINE", SimpleNamespace(instances=w.insts), raising=False
        )
        return TestClient(server.app)

    def test_move_to_cancel_pin(self, c, w):
        w.add("api")
        r = c.post(
            "/api/instances/api/move-to", json={"device": "mini", "from": "phone"}
        )
        assert r.status_code == 202, r.text
        assert r.json()["move"]["wait"]["label"] == "mac-mini"
        r = c.get("/api/placement/waiting")
        assert r.json()["waits"]["api"]["stage"] == "waiting"
        r = c.post("/api/instances/api/move-to/cancel")
        assert r.status_code == 200 and r.json()["move"]["wait"] is None
        r = c.post("/api/instances/api/never-move", json={"pinned": True})
        assert r.status_code == 200 and r.json()["move"]["pinned"] is True
        r = c.post("/api/instances/api/move-to", json={"device": "mini"})
        assert r.status_code == 409 and r.json()["code"] == "pinned"
        r = c.post("/api/instances/api/never-move", json={"pinned": False})
        assert r.json()["move"] == {"pinned": False, "wait": None}

    def test_unknown_device_and_session(self, c, w):
        w.add("api")
        r = c.post("/api/instances/api/move-to", json={"device": "nowhere"})
        assert r.status_code == 400 and r.json()["code"] == "no_device"
        r = c.post("/api/instances/ghost/move-to", json={"device": "mini"})
        assert r.status_code == 404


# --------------------------------------------------------------------------- #
# Coming back (T-110)
# --------------------------------------------------------------------------- #
class _Eps:
    """core.memory_episode.EPISODES as Coming back reads it."""

    def __init__(self, open_=None, ok_since=None, short=None, closed=()):
        import threading

        self._lock = threading.RLock()
        self.open, self.ok_since = open_, ok_since
        self.short = dict(short or {})
        self.closed = list(closed)

    def load(self):
        pass


@pytest.fixture
def back(w, monkeypatch):
    from backend.web.core import memory_episode as Ep
    from backend.web.core import remote as Rm

    state = SimpleNamespace(
        eps=_Eps(closed=[{"ended": 1000.0}]),
        there=["mini::docs", "mini::api", "mini::mine"],
        undone=[],
        moves=[
            {
                "id": "m3",
                "title": "mine",
                "state": "done",
                "auto": False,
                "namespaced": "mini::mine",
                "device": "mini",
            },
            {
                "id": "m2",
                "title": "docs",
                "state": "done",
                "auto": True,
                "namespaced": "mini::docs",
                "device": "mini",
            },
            {
                "id": "m1",
                "title": "api",
                "state": "done",
                "auto": True,
                "namespaced": "mini::api",
                "device": "mini",
            },
            {
                "id": "m0",
                "title": "gone",
                "state": "done",
                "auto": True,
                "namespaced": "mini::gone",
                "device": "mini",
            },
            {
                "id": "mx",
                "title": "x",
                "state": "rolled_back",
                "auto": True,
                "namespaced": "mini::x",
            },
        ],
    )
    monkeypatch.setattr(Ep, "EPISODES", state.eps)
    monkeypatch.setattr(
        Rm, "merged_instances", lambda: [{"title": t} for t in state.there]
    )
    monkeypatch.setattr(Hd, "moves", lambda: list(state.moves))

    async def undo(mid, **kw):
        state.undone.append(mid)
        return {"ok": True}

    monkeypatch.setattr(Hd, "undo", undo)
    return state


def test_coming_back_is_ask_me_by_default_and_kept(w):
    assert MW.come_back_mode() == "ask"
    assert MW.set_come_back("auto") == "auto"
    MW._reset_for_tests()
    assert MW.come_back_mode() == "auto"
    assert w.file()["come_back"] == "auto"
    with pytest.raises(Refusal):
        MW.set_come_back("sometimes")


def test_ok_for_reads_the_episodes(back):
    assert MW.ok_seconds(now=1000.0 + 600) == 600
    back.eps.open = {"id": "e"}
    assert MW.ok_seconds(now=5000.0) == 0.0  # short now
    back.eps.ok_since, back.eps.short = 4000.0, {}
    assert MW.ok_seconds(now=5000.0) == 1000.0  # easing, not closed yet
    back.eps.short = {"cpu": True}
    assert MW.ok_seconds(now=5000.0) == 0.0
    assert MW.ok_seconds.__doc__
    none = _Eps()
    import backend.web.core.memory_episode as Ep

    Ep.EPISODES = none  # restored by monkeypatch at teardown
    assert MW.ok_seconds(now=5000.0) is None


def test_only_the_ladders_moves_that_still_live_there_may_come_back(back):
    st = MW.come_back_state(now=1000.0 + MW.OK_FOR_S + 1)
    assert st["ok"] is True and st["mode"] == "ask"
    assert [m["id"] for m in st["moves"]] == ["m2", "m1"]
    # Not fine for 15 minutes yet: nothing offered.
    st = MW.come_back_state(now=1000.0 + MW.OK_FOR_S - 1)
    assert st["ok"] is False and st["moves"] == []


def test_automatically_brings_back_one_at_a_time_never_a_hand_move(w, back):
    MW.set_come_back("auto")
    now = 1000.0 + MW.OK_FOR_S + 1

    async def go():
        got = [MW.come_back_tick(now=now)]
        got.append(MW.come_back_tick(now=now))  # one at a time
        await MW._COMING["task"]
        got.append(MW.come_back_tick(now=now))
        await MW._COMING["task"]
        got.append(MW.come_back_tick(now=now))  # m1, m2 tried; mine is by hand
        got.append(MW.come_back_tick(now=now + MW.COME_BACK_RETRY_S + 1))
        await MW._COMING["task"]
        return got

    got = run(go())
    assert got == ["m1", None, "m2", None, "m1"]
    assert back.undone == ["m1", "m2", "m1"]
    assert "m3" not in back.undone


def test_ask_me_and_never_bring_nothing_back_by_themselves(w, back):
    now = 1000.0 + MW.OK_FOR_S + 1
    for mode in ("ask", "never"):
        MW.set_come_back(mode)
        assert run(_async(MW.come_back_tick, now=now)) is None
    assert back.undone == []


def test_not_while_this_computer_is_short(w, back):
    MW.set_come_back("auto")
    back.eps.open = {"id": "e"}
    assert run(_async(MW.come_back_tick, now=99999.0)) is None


async def _async(fn, **kw):
    return fn(**kw)


def test_the_come_back_routes(w, back, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    c = TestClient(server.app)
    r = c.get("/api/placement/come-back")
    assert r.status_code == 200 and r.json()["mode"] == "ask"
    r = c.put("/api/placement/come-back", json={"mode": "never"})
    assert r.status_code == 200 and r.json()["mode"] == "never"
    r = c.put("/api/placement/come-back", json={"mode": "maybe"})
    assert r.status_code == 400 and r.json()["code"] == "bad_mode"
