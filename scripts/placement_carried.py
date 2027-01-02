#!/usr/bin/env python3
"""Automatic starts that go to another computer with their route or ticket,
end to end on real MindFlock servers (docs/placement.md, T-111).

    uv run --group dev --group web python scripts/placement_carried.py \\
        --run-dir /tmp/carried --part routes|tickets|three [--json out.json]

The devices are the sealed preview sandboxes of scripts/placement_pair.py
(own home, tmux socket, stub ``claude``; never the real ``~/.mindflock``,
tmux server or ports 9000/8765). Between them runs a small faulty network
(:class:`Wire`): the mac-mini's tailnet address is a relay in this process,
which can lose an answer, lose a request, or cut the mac-mini off. The
servers know nothing of it; nothing inside them is faked.

Linux gives each device its own loopback address on one port. macOS has only
127.0.0.1, so there each device has its own **port** (:class:`PortDevice`,
as in scripts/qa/move_pair.py): the tailnet stand-in names each peer's server
with ``MindFlockPreviewURL``. The one thing that differs: a request between
them comes from 127.0.0.1, so the receiver knows the caller by its remote
marker rather than by its address.

"No room here" is the launch gate's own cap (``general.max_live_agents`` 1
with one session running), not a stub.

Each part starts its own servers on its own port, so the parts can run at
the same time:

* **routes** (laptop, mac-mini): a scheduled route and a hook's route start
  there and fly there only; the next run waits while the last one is still
  going there; an answer that is lost, a request that is lost, a restart of
  either computer in between: one start, one route, on exactly one computer;
  the other computer full: it stays here;
* **tickets** (laptop, mac-mini): the ticket pipeline's own runner on the
  laptop places a ticket there, once, whatever is lost or restarted;
* **three** (laptop, rig, mac-mini): two computers send to the third at the
  same moment, the same names included; Move to and Bring back with a third
  computer looking on, and a session whose route is flying.

Exit 0 when every step passed.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import placement_pair as pp  # noqa: E402
from placement_pair import (  # noqa: E402
    LAPTOP,
    MINI,
    REPO_KEY,
    REPO_URL,
    Device,
    Run,
    dirty,
    make_session,
    same_files,
    settled,
    wait,
    worktree,
)

RIG = "rig"
pp.IPS[RIG] = "127.0.0.3"
#: Where the mac-mini really serves; its tailnet address is the wire's.
MINI_BEHIND = "127.0.1.2"
#: One address, a port per device (no 127.0.0.2 without admin rights).
BY_PORT = not sys.platform.startswith("linux")
CREATE = b"POST /api/instances HTTP/"
REPORT = b"GET /api/placement/capabilities"
#: Flight states that are over (core.flights.FINAL).
OVER = ("done", "cancelled")
STEPS = [
    {
        "kind": "agent",
        "title": "Fix it",
        "config": {"prompt": "{name}"},
    },
    {"kind": "verify", "title": "Look at it", "config": {"who": "you"}},
]


def steps_for(name: str) -> List[dict]:
    """:data:`STEPS`, the prompt being the plan's name: a route's session is
    named from its prompt, so ``name`` finds the session too."""
    out = json.loads(json.dumps(STEPS))
    out[0]["config"]["prompt"] = name
    return out


class Wire:
    """The network in front of one device: a TCP relay on its tailnet
    address. ``lose_answers`` / ``lose_requests``: how many creates to lose
    (the answer after the device handled it; the request before it arrives).
    ``cut``: nothing gets through (connections are closed at once)."""

    def __init__(self, ip: str, port: int, to: str, to_port: int = 0) -> None:
        import asyncio

        self.ip, self.port, self.to = ip, port, to
        self.to_port = to_port or port
        self.lose_answers = 0
        self.lose_requests = 0
        self.slow_reports = 0  # how many report exchanges to hold up
        self.cut = False
        self.cut_on_loss = False  # cut in the instant an answer is lost
        self.lost: List[str] = []
        self.creates = 0
        self._open: set = set()
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        async def serve() -> None:
            self.srv = await asyncio.start_server(self._client, ip, port)
            ready.set()

        def run() -> None:
            asyncio.set_event_loop(self.loop)
            self.loop.run_until_complete(serve())
            self.loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        if not ready.wait(10):
            raise RuntimeError("the wire did not open on %s:%d" % (ip, port))

    def set_cut(self, on: bool) -> None:
        self.cut = on
        if on:
            self.loop.call_soon_threadsafe(
                lambda: [w.close() for w in list(self._open)]
            )

    async def _client(self, r, w) -> None:
        import asyncio

        up_w = None
        state = {"lose": False}
        self._open.add(w)
        try:
            if self.cut:
                return
            # From the caller's own address: that is how a device is known.
            up_r, up_w = await asyncio.open_connection(
                self.to, self.to_port, local_addr=(w.get_extra_info("peername")[0], 0)
            )
            self._open.add(up_w)

            async def there() -> None:
                while True:
                    data = await r.read(65536)
                    if not data:
                        return
                    if REPORT in data and self.slow_reports > 0:
                        self.slow_reports -= 1
                        self.lost.append("report")
                        # Longer than the exchange waits (its TIMEOUT, 4 s).
                        await asyncio.sleep(5)
                    if CREATE in data:
                        self.creates += 1
                        if self.lose_requests > 0:
                            self.lose_requests -= 1
                            self.lost.append("request")
                            return
                        if self.lose_answers > 0:
                            self.lose_answers -= 1
                            self.lost.append("answer")
                            state["lose"] = True
                            if self.cut_on_loss:
                                # Before a retry can hear; this one still arrives.
                                self.cut_on_loss, self.cut = False, True
                                for x in list(self._open):
                                    if x not in (w, up_w):
                                        x.close()
                    up_w.write(data)
                    await up_w.drain()

            async def back() -> None:
                while True:
                    data = await up_r.read(65536)
                    if not data or state["lose"]:
                        return  # the device handled it; its answer is lost
                    w.write(data)
                    await w.drain()

            jobs = [asyncio.ensure_future(there()), asyncio.ensure_future(back())]
            _done, rest = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            for j in rest:
                j.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
        except OSError:
            pass
        finally:
            for x in (w, up_w):
                self._open.discard(x)
                if x is not None:
                    x.close()


# --------------------------------------------------------------------------- #
# What a device holds
# --------------------------------------------------------------------------- #
#: The memory every pretend computer reads (a fake ``/proc/meminfo``,
#: ``MINDFLOCK_MEMORY_PROC_ROOT``, read on every OS): roomy and the same on
#: every run. They all run on this one machine, so its real memory made
#: their room whatever it had free while other tests ran beside the walk:
#: the mac-mini read no room with 6 GB free (the reserve and the agents
#: still starting on every pretend computer counted against one machine).
#: Room is the walk's to say: ``cap`` (1 = full, 0 = no cap).
ROOMY_MEMINFO_KB = {
    "MemTotal": 64 * 1024 * 1024,
    "MemFree": 40 * 1024 * 1024,
    "MemAvailable": 48 * 1024 * 1024,
    "SwapTotal": 0,
    "SwapFree": 0,
}


def _roomy_memory(dev: Device) -> None:
    """``dev`` reads :data:`ROOMY_MEMINFO_KB`, no memory stall and no swap,
    from a fake ``/proc`` in its own scratch folder, set after every env it
    builds (its start and any restart)."""
    build = dev.build_env

    def build_env() -> Dict[str, str]:
        env = build()
        root = dev.scratch / "fakeproc"
        (root / "pressure").mkdir(parents=True, exist_ok=True)
        (root / "meminfo").write_text(
            "".join("%s: %d kB\n" % kv for kv in ROOMY_MEMINFO_KB.items())
        )
        quiet = "avg10=0.00 avg60=0.00 avg300=0.00 total=0\n"
        (root / "pressure" / "memory").write_text("some " + quiet + "full " + quiet)
        (root / "vmstat").write_text("pswpin 0\npswpout 0\noom_kill 0\n")
        env["MINDFLOCK_MEMORY_PROC_ROOT"] = str(root)
        dev.env = env
        return env

    dev.build_env = build_env  # type: ignore[method-assign]


def cap(dev: Device, n: int) -> None:
    """``general.max_live_agents``: 1 = no room once one session runs, 0 = no
    cap. Returns once the server goes by it (it re-reads every 30 s)."""
    st, body = dev.api(
        "POST", "/api/settings", {"general": {"max_live_agents": n}}, timeout=60
    )
    if st != 200:
        raise RuntimeError("the cap was refused: %s %s" % (st, body))
    seen: List[Any] = []

    def goes_by_it() -> bool:
        t0 = time.time()
        code, gate = dev.api("GET", "/api/launch-gate")
        now = (gate or {}).get("cap") if isinstance(gate, dict) else gate
        seen[:] = [code, now, round(time.time() - t0, 1)]
        return now == n

    try:
        wait("%s to go by a cap of %d" % (dev.name, n), goes_by_it, 60, 1)
    except TimeoutError as err:
        saved = (dev.api("GET", "/api/settings")[1] or {}).get("general") or {}
        raise TimeoutError(
            "%s; last answer [status, cap, seconds] %s; saved max_live_agents %r"
            % (err, seen, saved.get("max_live_agents"))
        ) from None


def flights(dev: Device) -> List[dict]:
    st, body = dev.api("GET", "/api/flights")
    got = (body or {}).get("flights") if isinstance(body, dict) else body
    return list(got.values()) if isinstance(got, dict) else list(got or [])


def flying(dev: Device, needle: str) -> List[dict]:
    return [
        f
        for f in flights(dev)
        if f.get("state") not in OVER and needle in json.dumps(f.get("plan_name") or "")
    ]


def own(dev: Device, needle: str) -> List[str]:
    """The sessions ON ``dev`` (not the ones it lists for other devices)."""
    return [
        r["title"]
        for r in dev.rows()
        if needle in str(r.get("title")) and "::" not in r["title"]
    ]


def _receipts(dev: Device, title: str) -> List[dict]:
    """What ``dev`` keeps about the starts of ``title`` sent to it."""
    try:
        data = json.loads((dev.mf_home / "placement_requests.json").read_text())
    except (OSError, ValueError):
        return []
    rows = data.get("requests") if isinstance(data.get("requests"), dict) else data
    return [
        {k: r.get(k) for k in ("state", "made", "saved", "status", "at")}
        for r in rows.values()
        if isinstance(r, dict) and title in (r.get("title"), r.get("made"))
    ]


def unsettled(dev: Device) -> List[dict]:
    return (dev.api("GET", "/api/placement/unsettled")[1] or {}).get("items") or []


def placed(dev: Device, body: Dict[str, Any], timeout: float = 90.0):
    return dev.api("POST", "/api/placement/ticket-start", body, timeout=timeout)


def hook_plan(dev: Device, name: str) -> Dict[str, Any]:
    st, body = dev.api(
        "POST",
        "/api/flights/plans",
        {
            "name": name,
            "steps": steps_for(name),
            "session": {"repo_path": str(dev.checkout), "program": "claude"},
            "trigger": {"kind": "hook", "quiet_minutes": 0},
        },
    )
    plan = (body or {}).get("plan") or body
    if st >= 300 or not (plan.get("trigger") or {}).get("token"):
        raise RuntimeError("the plan %s was refused: %s %s" % (name, st, body))
    return plan


def fire(dev: Device, plan: Dict[str, Any], timeout: float = 120.0):
    return dev.api(
        "POST",
        "/api/hooks/flyway/" + plan["trigger"]["token"],
        {"title": plan["name"]},
        timeout=timeout,
    )


def log_reasons(dev: Device, n: int = 3) -> List[str]:
    _st, log = dev.api("GET", "/api/placement/log?limit=%d" % n)
    return [str(x.get("reason") or "") for x in (log or {}).get("rows", [])]


# --------------------------------------------------------------------------- #
def free_ports(n: int) -> List[int]:
    """``n`` different free ports, never a real server's."""
    import socket

    held, out = [], []
    while len(out) < n:
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        held.append(s)  # held until all are picked, so none comes twice
        if s.getsockname()[1] not in (8765, 9000):
            out.append(s.getsockname()[1])
    for s in held:
        s.close()
    return out


class PortDevice(Device):
    """A device on 127.0.0.1 and its own port (:data:`BY_PORT`). ``reach``:
    device name → the port the others find it on (the wire's, for the
    mac-mini)."""

    def __init__(self, name: str, *peers: str, reach: Dict[str, int], **kw) -> None:
        super().__init__(name, *peers, **dict(kw, listen="127.0.0.1"))
        self.reach = reach

    def lay_out(self) -> None:
        super().lay_out()
        path = self.scratch / "no-tailnet.json"
        doc = json.loads(path.read_text())
        # Made-up tailnet addresses: they only tell the nodes apart.
        ips = {n: "100.90.0.%d" % (i + 1) for i, n in enumerate(sorted(self.reach))}
        doc["Self"]["TailscaleIPs"] = [ips[self.name]]
        for node in doc["Peer"].values():
            who = node["HostName"]
            node["TailscaleIPs"] = [ips[who]]
            node["MindFlockPreviewURL"] = "http://127.0.0.1:%d" % self.reach[who]
        path.write_text(json.dumps(doc))

    def _boot(self, timeout: float) -> None:
        # Its own port: run.py's double-launch guard sees nothing there.
        pp.Sandbox._boot(self, timeout)


class World:
    """The devices of one part, linked, the mac-mini behind the wire and
    switched on to take sessions; the senders have no room."""

    def __init__(self, run_dir: Path, senders: List[str]) -> None:
        self.shared = run_dir / "shared"
        self.shared.mkdir(parents=True)
        bare = pp.seed_repo(self.shared)
        names = list(senders) + [MINI]
        self.devs: Dict[str, Device] = {}
        self.wire: Optional[Wire] = None
        self.ports: Dict[str, int] = {}
        if BY_PORT:
            got = free_ports(len(names) + 1)
            self.ports = dict(zip(names, got))
            self.wire_port = got[-1]
        for n in names:
            kind: Any = Device
            kw: Dict[str, Any] = {"listen": MINI_BEHIND if n == MINI else ""}
            if BY_PORT:
                kind = PortDevice
                kw = {"reach": dict(self.ports, **{MINI: self.wire_port})}
            self.devs[n] = kind(
                n,
                *[x for x in names if x != n],
                bare=bare,
                **kw,
                run_dir=run_dir / n,
                scratch_parent=str(self.shared),
            )
        for d in self.devs.values():
            _roomy_memory(d)
        self.senders = [self.devs[n] for n in senders]
        self.mini = self.devs[MINI]
        self.laptop = self.devs[LAPTOP]

    def up(self) -> None:
        if BY_PORT:
            self.laptop.start_at(self.ports[LAPTOP])
            self.wire = Wire("127.0.0.1", self.wire_port, "127.0.0.1", self.ports[MINI])
        else:
            self.laptop.start()
            self.wire = Wire(pp.IPS[MINI], self.laptop.port, MINI_BEHIND)
        rest = [d for d in self.devs.values() if d is not self.laptop]
        for d in rest:
            # On this thread: a server dies with the thread that started it
            # (PR_SET_PDEATHSIG), so never from a pool.
            d.start_at(self.ports.get(d.name) or self.laptop.port)
        for d in self.devs.values():
            d.api("PUT", "/api/placement/settings", {"seat": "no", "label": d.name})
        pairs = [(a, b) for a in self.devs.values() for b in self.devs.values()]
        pairs = [(a, b) for a, b in pairs if a is not b]

        def paired() -> bool:
            ok = True
            for a, b in pairs:
                a.api("POST", "/api/devices/refresh", {})
                st, _b = a.api(
                    "POST", "/api/devices/%s/connect" % b.name, {"token": b.token}
                )
                ok = ok and st == 200
            return ok

        wait("the devices to pair", paired, 120, 2)
        for d in self.senders:
            d.api(
                "PUT",
                "/api/placement/settings",
                {"targets": {MINI: {"takes": True}}},
            )
            make_session(d, "busy-" + d.name, "Keep this computer busy")
            cap(d, 1)
            self.fresh(d)

    def fresh(self, d: Device, room: Optional[bool] = True) -> None:
        """``d`` has a current report of the mac-mini (``room``: that it has
        room, or that it has none)."""

        last: Dict[str, Any] = {}

        def seen() -> bool:
            d.api("POST", "/api/devices/refresh", {})
            st, devs = d.api("POST", "/api/placement/refresh", {})
            last.clear()
            last.update(status=st, mini="not listed")
            for p in (devs or {}).get("peers", []):
                if p.get("device") != MINI:
                    continue
                h = (p.get("report") or {}).get("headroom") or {}
                # What it lacked, for the failure: the wait says only False.
                last.update(
                    mini="listed",
                    ok=p.get("ok"),
                    report=bool(p.get("report")),
                    rtt_ms=p.get("rtt_ms"),
                    room_for=h.get("room_for"),
                    memory=(h.get("memory") or {}).get("level"),
                    available_mb=(h.get("memory") or {}).get("available_mb"),
                )
                if p.get("ok") and p.get("report"):
                    left = h.get("room_for")
                    fast = (p.get("rtt_ms") or 0) <= pp.SLOW_LINK_MS
                    return fast and (room is None or (left != 0) is room)
            return False

        try:
            wait("%s to know the mac-mini's room" % d.name, seen, 60, 1)
        except TimeoutError as e:
            # The mini's own reading of why: its launch gate's budget.
            _c, gate = self.mini.api("GET", "/api/launch-gate")
            b = ((gate or {}).get("budget") or {}) if isinstance(gate, dict) else {}
            keys = ("why", "free_mb", "reserve_mb", "penalty_mb", "to_come_mb")
            keys += ("session_mb", "live", "cap")
            raise TimeoutError(
                "%s; wanted room %s, last reading: %r; the mini says: %r"
                % (e, room, last, {k: b.get(k) for k in keys})
            ) from None

    def down(self) -> None:
        for d in reversed(list(self.devs.values())):
            try:
                d.stop()
            except Exception:  # noqa: BLE001
                pass


def once_there(w: World, sender: Device, name: str, title: str = "") -> Dict[str, Any]:
    """Wait until everything about the start ``name`` is settled, then say
    where its sessions and its flying routes are."""
    wait("%s to be settled" % name, lambda: not unsettled(sender), 150, 1)
    time.sleep(2)  # a second start, if there were one, would show by now
    needle = title or name.lower().replace(" ", "-")
    return {
        "sessions": {d.name: own(d, needle) for d in (sender, w.mini)},
        "routes": {d.name: len(flying(d, name)) for d in (sender, w.mini)},
        "queued_here": [
            x.get("title")
            for x in (sender.api("GET", "/api/launch-gate")[1] or {}).get("queued", [])
            if needle in str(x.get("title"))
        ],
    }


def counts(e: Dict[str, Any], sender: Device) -> List[int]:
    """``[sessions here, sessions there, routes here, routes there]``."""
    return [
        len(set(e["sessions"][sender.name]) | set(e["queued_here"])),
        len(e["sessions"][MINI]),
        e["routes"][sender.name],
        e["routes"][MINI],
    ]


# --------------------------------------------------------------------------- #
# Part: routes
# --------------------------------------------------------------------------- #
def part_routes(w: World, r: Run) -> None:
    laptop, mini, wire = w.laptop, w.mini, w.wire

    # R1. a scheduled route, from its own timer ------------------------------
    at = _dt.datetime.now() + _dt.timedelta(seconds=65)
    st, body = laptop.api(
        "POST",
        "/api/flights/plans",
        {
            "name": "Nightly tidy",
            "steps": steps_for("Nightly tidy"),
            "session": {"repo_path": str(laptop.checkout), "program": "claude"},
            "trigger": {
                "kind": "schedule",
                "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
            },
        },
    )
    if st >= 300:
        raise RuntimeError("the schedule was refused: %s %s" % (st, body))
    # Waited for here, before a later step cuts the mac-mini off, restarts it or
    # fills it: a minute that came during one of those rightly stays here.
    ruled_out: List[str] = []
    looked = [0.0]

    def went() -> List[str]:
        if time.time() - looked[0] > 5:
            looked[0], now = time.time(), chosen(laptop)
            if not now.startswith("picks %s " % MINI):
                ruled_out[:] = ruled_out[-3:] + [time.strftime("%T ") + now]
        return own(mini, "nightly")

    try:
        wait("the timer", went, 120, 1)
    except TimeoutError:
        pass
    e = once_there(w, laptop, "Nightly tidy", "nightly")
    r.step(
        "R1. a scheduled route starts by its timer, there, and flies there only",
        counts(e, laptop) == [0, 1, 0, 1],
        log=log_reasons(laptop, 2),
        not_the_mini=ruled_out,
        **e,
    )

    # R2. a hook's route, and its next run ------------------------------------
    plan = hook_plan(laptop, "Hook fix")
    st, got = fire(laptop, plan)
    e = once_there(w, laptop, "Hook fix")
    r.step(
        "R2. a hook's route starts on the mac-mini and flies there only",
        st == 202 and counts(e, laptop) == [0, 1, 0, 1],
        status=st,
        answer=got,
        **e,
    )
    mini_title = (e["sessions"][MINI] or [""])[0]
    if mini_title:
        wait("the turn there to end", lambda: settled(mini, mini_title), 60)
    laptop.api("POST", "/api/devices/refresh", {})
    st, got = fire(laptop, plan)
    e = once_there(w, laptop, "Hook fix")
    r.step(
        "R3. the next run waits while the last one's route is still going there",
        st == 409 and counts(e, laptop) == [0, 1, 0, 1],
        status=st,
        answer=got,
        **e,
    )
    wire.set_cut(True)
    st, got = fire(laptop, plan)
    wire.set_cut(False)
    r.step(
        "R4. ... and while the mac-mini can't be reached",
        st == 409,
        status=st,
        answer=got,
    )
    w.fresh(laptop)
    for f in flying(mini, "Hook fix"):
        mini.api("POST", "/api/flights/%s/cancel" % f["id"], {})

    def next_goes() -> Optional[tuple]:
        laptop.api("POST", "/api/devices/refresh", {})
        got_ = fire(laptop, plan)
        return got_ if got_[0] == 202 else None

    try:
        st, got = wait("the next run to go", next_goes, 60, 3)
    except TimeoutError as err:
        st, got = 0, str(err)
    r.step("R5. once that route is over, the next run goes", st == 202, answer=got)

    # R6. the answer is lost ----------------------------------------------------
    plan = hook_plan(laptop, "Lost answer")
    w.fresh(laptop)
    wire.lose_answers = 1
    st, got = fire(laptop, plan)
    e = once_there(w, laptop, "Lost answer")
    r.step(
        "R6. the create's answer is lost: one session and one route, there",
        "answer" in wire.lost and counts(e, laptop) == [0, 1, 0, 1],
        status=st,
        lost=list(wire.lost),
        **e,
    )

    # R7. the request is lost ---------------------------------------------------
    del wire.lost[:]
    plan = hook_plan(laptop, "Lost request")
    w.fresh(laptop)
    wire.lose_requests = 1
    st, got = fire(laptop, plan)
    e = once_there(w, laptop, "Lost request")
    c = counts(e, laptop)
    r.step(
        "R7. the create never arrives: one start and one route, here",
        "request" in wire.lost and c[1] == 0 and c[3] == 0 and c[0] == 1 and c[2] <= 1,
        status=st,
        answer=got,
        log=log_reasons(laptop),
        **e,
    )

    # R8. the answer is lost and the laptop restarts before it hears ----------
    del wire.lost[:]
    plan = hook_plan(laptop, "Laptop restart")
    w.fresh(laptop)
    wire.cut_on_loss = True
    wire.lose_answers = 1
    out: Dict[str, Any] = {}
    t = threading.Thread(target=lambda: out.update(r=_quiet_fire(laptop, plan)))
    t.start()
    wait("the answer to be lost", lambda: "answer" in wire.lost, 60, 0.05)
    time.sleep(1)
    laptop.restart()
    t.join(130)
    open_before = unsettled(laptop)
    wire.set_cut(False)
    w.fresh(laptop)
    e = once_there(w, laptop, "Laptop restart")
    r.step(
        "R8. the laptop restarts before it hears: one session, one route, there",
        counts(e, laptop) == [0, 1, 0, 1] and bool(open_before),
        waiting_after_restart=[x.get("sentence") for x in open_before],
        **e,
    )

    # R9. the mac-mini restarts right after it made the session ---------------
    del wire.lost[:]
    plan = hook_plan(laptop, "Mini restart")
    w.fresh(laptop)
    wire.lose_answers = 1
    out = {}
    t = threading.Thread(target=lambda: out.update(r=_quiet_fire(laptop, plan)))
    t.start()
    wait("the answer to be lost", lambda: "answer" in wire.lost, 60, 0.05)
    mini.restart()
    t.join(130)
    w.fresh(laptop)
    e = once_there(w, laptop, "Mini restart")
    c = counts(e, laptop)
    r.step(
        "R9. the mac-mini restarts as it answers: one start, one route, one place",
        c in ([0, 1, 0, 1], [1, 0, 1, 0]),
        answer=out.get("r"),
        **e,
    )

    # R10. the mac-mini is full -------------------------------------------------
    cap(mini, 1)
    w.fresh(laptop, room=False)
    plan = hook_plan(laptop, "Other full")
    before = wire.creates
    st, got = fire(laptop, plan)
    e = once_there(w, laptop, "Other full")
    c = counts(e, laptop)
    r.step(
        "R10. the mac-mini is full: nothing is sent, it waits here",
        wire.creates == before and c[1] == 0 and c[3] == 0 and c[0] == 1,
        status=st,
        answer=got,
        log=log_reasons(laptop, 2),
        **e,
    )
    cap(mini, 0)

    # R11. room here again: what waited here starts, with its route ----------
    cap(laptop, 0)
    for name in ("Lost request", "Other full"):
        slug = name.lower().replace(" ", "-")
        try:
            wait("%s to start here" % name, lambda: own(laptop, slug), 120, 1)
            wait("its route here", lambda: flying(laptop, name), 30, 1)
        except TimeoutError:
            pass
        e = once_there(w, laptop, name)
        r.step(
            "R11. room again: “%s” runs here once, with its route" % name,
            counts(e, laptop) == [1, 0, 1, 0],
            **e,
        )
    cap(laptop, 1)


def _quiet_fire(dev: Device, plan: Dict[str, Any]):
    try:
        return fire(dev, plan)
    except Exception as err:  # noqa: BLE001 — the server was killed under it
        return "no answer: %s" % type(err).__name__


# --------------------------------------------------------------------------- #
# Part: tickets
# --------------------------------------------------------------------------- #
#: The ticket pipeline's own runner, in the laptop's sealed environment.
RUNNER = """
import asyncio, json, logging, sys
logging.basicConfig(level=logging.INFO)
from datetime import datetime, timezone
from backend.ticket_ingestion.config import PipelineConfig, TicketProviderConfig
from backend.ticket_ingestion.models import Ticket
from backend.ticket_ingestion import session_runner as SR

story = Ticket(id=%(id)r, name=%(name)r, description="It answers 500 on Mondays.",
    acceptance_criteria=[], owner_ids=[], app_url="https://app.example/story/1",
    created_at=datetime.now(timezone.utc), repo_url=%(repo)r, agent="claude")
cfg = PipelineConfig(ticketing=TicketProviderConfig(provider="shortcut",
    api_token="scratch-not-a-token", member_id="m"), repo_url=%(repo)r,
    workspace_dir="ws", min_description_length=1, log_file="p.log", log_level="INFO")
told = []
async def _told(story, config, **kw):
    told.append(kw.get("title") or story.slug)
async def _nothing(*a, **k):
    return None
# The tracker: never reached from a scratch run; what would be written is kept.
SR.move_started = _nothing
SR.mirror_started = _told
async def go():
    runner = SR.SessionRunner(cfg)
    try:
        ask = SR._ask_placement
        def _asked(q):
            answer = ask(q)
            print("ANSWER", answer, flush=True)
            return answer
        SR._ask_placement = _asked
        got = await runner._try_elsewhere(story, "Ticket %(id)s: %(name)s")
        return {"branch": got}
    except SR.NotLaunched as err:
        return {"held": str(err)}
held = SR._held_reason()
print("RESULT " + json.dumps(dict(asyncio.run(go()), told=told, held_here=held)))
"""


def run_ticket(dev: Device, tid: int, name: str) -> Dict[str, Any]:
    env = dict(dev.env, MINDFLOCK_SERVER_PORT=str(dev.port))
    p = subprocess.run(
        [sys.executable, "-c", RUNNER % {"id": tid, "name": name, "repo": REPO_URL}],
        cwd=str(dev.scratch / "cwd"),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    for ln in p.stdout.splitlines():
        if ln.startswith("RESULT "):
            got = json.loads(ln[7:])
            if not got.get("branch"):  # nothing started: what it said about it
                got["log"] = (p.stdout + p.stderr)[-1500:]
            return got
    return {"error": (p.stdout + p.stderr)[-1500:]}


def chosen(dev: Device) -> str:
    """What ``dev`` would pick now and why not the others, for a failure."""
    ask = {"prompt": "x", "repo_url": REPO_URL, "spawned": True, "program": "claude"}
    d = dev.api("POST", "/api/placement/decide", dict(ask, automatic_move=True))[1]
    d = d if isinstance(d, dict) else {}
    rows = [
        {k: c.get(k) for k in ("device", "here", "eligible", "blocked", "why", "score")}
        for c in d.get("candidates") or []
    ]
    peers = (dev.api("GET", "/api/placement/devices")[1] or {}).get("peers") or []
    return "picks %s (%s), blocked %r; %s; heard %s" % (
        d.get("device"),
        d.get("reason"),
        d.get("blocked"),
        json.dumps(rows),
        [
            (p.get("device"), p.get("ok"), p.get("stale"), p.get("rtt_ms"))
            + ((p.get("report") or {}).get("power"),)
            + (((p.get("report") or {}).get("headroom") or {}).get("memory"),)
            for p in peers
        ],
    )


def part_tickets(w: World, r: Run) -> None:
    laptop, mini, wire = w.laptop, w.mini, w.wire

    def there(tid: int) -> List[int]:
        slug = "sc-%d" % tid
        return [len(own(laptop, slug)), len(own(mini, slug))]

    got = run_ticket(laptop, 101, "Fix the login page")
    then = "" if got.get("branch") else chosen(laptop)  # while it is still so
    try:
        wait("the ticket there", lambda: own(mini, "sc-101"), 60)
    except TimeoutError as err:
        gates = {d.name: d.api("GET", "/api/launch-gate")[1] for d in (laptop, mini)}
        raise TimeoutError(
            "%s; the start answered %s; on laptop %s; %s; gates %s"
            % (
                err,
                got,
                own(laptop, "sc-101"),
                "right after: " + then,
                json.dumps(gates, default=str),
            )
        ) from None
    row = mini.row("sc-101") or {}
    r.step(
        "T1. a ticket's session starts on the mac-mini, told to the tracker once",
        there(101) == [0, 1] and bool(got.get("branch")) and len(got["told"]) == 1,
        got=got,
        row_there={k: row.get(k) for k in ("title", "branch", "program")},
    )
    again = run_ticket(laptop, 101, "Fix the login page")
    r.step(
        "T2. the same ticket scanned again starts nothing more",
        there(101) == [0, 1],
        got=again,
    )

    wire.lose_answers = 1
    w.fresh(laptop)
    got = run_ticket(laptop, 102, "Lost answer")
    more = run_ticket(laptop, 102, "Lost answer")
    r.step(
        "T3. the answer is lost: one session, there, and the pipeline is told so",
        "answer" in wire.lost and there(102) == [0, 1] and bool(more.get("branch")),
        got=got,
        again=more,
    )

    del wire.lost[:]
    w.fresh(laptop)
    wire.cut_on_loss = True
    wire.lose_answers = 1
    out: Dict[str, Any] = {}
    t = threading.Thread(
        target=lambda: out.update(r=run_ticket(laptop, 103, "Laptop restarts"))
    )
    t.start()
    wait("the answer to be lost", lambda: "answer" in wire.lost, 60, 0.05)
    time.sleep(1)
    laptop.restart()
    t.join(200)
    held = run_ticket(laptop, 103, "Laptop restarts")
    in_the_dark = there(103)
    wire.set_cut(False)
    w.fresh(laptop)
    wait("it to be settled", lambda: not unsettled(laptop), 150, 1)
    done = run_ticket(laptop, 103, "Laptop restarts")
    r.step(
        "T4. the laptop restarts before it hears: held, then found there, once",
        bool(held.get("held"))
        and in_the_dark == [0, 1]
        and bool(done.get("branch"))
        and there(103) == [0, 1],
        first=out.get("r"),
        while_cut_off=held,
        after=done,
    )

    del wire.lost[:]
    w.fresh(laptop)
    wire.lose_answers = 1
    out = {}
    t = threading.Thread(
        target=lambda: out.update(r=run_ticket(laptop, 104, "Mini restarts"))
    )
    t.start()
    wait("the answer to be lost", lambda: "answer" in wire.lost, 60, 0.05)
    mini.restart()
    t.join(200)
    w.fresh(laptop)
    wait("it to be settled", lambda: not unsettled(laptop), 150, 1)
    n = there(104)
    r.step(
        "T5. the mac-mini restarts as it answers: never two",
        sum(n) <= 1 and (n[1] == 1 or not (out.get("r") or {}).get("branch")),
        got=out.get("r"),
        here_there=n,
        lost=list(wire.lost),
        saved_there=mini.saved("sc-104"),
        receipts_there=_receipts(mini, "sc-104"),
    )

    cap(mini, 1)
    w.fresh(laptop, room=False)
    before = wire.creates
    got = run_ticket(laptop, 105, "Other full")
    r.step(
        "T6. the mac-mini is full: nothing is sent, the pipeline waits here",
        got.get("branch") is None and "error" not in got and wire.creates == before,
        got=got,
    )
    cap(mini, 0)

    # A ticket with its route: it flies there; closed there, a new scan is new.
    plan = hook_plan(laptop, "Ticket route")
    w.fresh(laptop)
    ask = {
        "title": "sc-106",
        "prompt": "Ticket 106: with its route",
        "repo_url": REPO_URL,
        "program": "claude",
        "branch": "feature/sc-106/with-its-route",
        "plan_id": plan["id"],
        "subject": {"kind": "ticket", "source": "shortcut", "id": "106", "title": "R"},
        "source": "shortcut",
        "id": "106",
    }
    with ThreadPoolExecutor(3) as ex:  # three scans of it at one moment
        got3 = [f.result() for f in [ex.submit(placed, laptop, ask) for _ in "abc"]]
    e = once_there(w, laptop, "Ticket route", "sc-106")
    r.step(
        "T7. three asks of one ticket at once: one session, one route, there",
        counts(e, laptop) == [0, 1, 0, 1]
        and all((b or {}).get("placed") for _s, b in got3),
        answers=[[s, (b or {}).get("title")] for s, b in got3],
        **e,
    )

    def plain(tid: int) -> Dict[str, Any]:
        return {
            "title": "sc-%d" % tid,
            "prompt": "Ticket %d" % tid,
            "repo_url": REPO_URL,
            "program": "claude",
            "source": "shortcut",
            "id": str(tid),
        }

    # A busy mac-mini answers ONE exchange too late: it did not go away.
    del wire.lost[:]
    w.fresh(laptop)
    wire.slow_reports = 1
    laptop.api("POST", "/api/placement/refresh", {})
    st, body = placed(laptop, plain(107))
    r.step(
        "T8. one answer that comes too late: the ticket still goes there",
        "report" in wire.lost and bool((body or {}).get("placed")),
        got=[st, body],
        lost=list(wire.lost),
    )

    # The mac-mini is unplugged: nothing goes there, and the answer says why.
    mini.env["MINDFLOCK_POWER"] = "battery"
    mini.restart()
    w.fresh(laptop)
    before = wire.creates
    st, body = placed(laptop, plain(108))
    r.step(
        "T9. the mac-mini on battery: it stays here and says why",
        not (body or {}).get("placed")
        and "on battery" in str((body or {}).get("reason"))
        and wire.creates == before,
        got=[st, body],
    )


# --------------------------------------------------------------------------- #
# Part: three
# --------------------------------------------------------------------------- #
def move(dev: Device, title: str, to: str) -> tuple:
    for _try in range(10):
        st, mv = dev.api(
            "POST",
            "/api/instances/%s/handoff" % urllib.parse.quote(title, safe=""),
            {"device": to, "wait": True},
            timeout=400,
        )
        if (mv or {}).get("code") not in ("not_at_turn_boundary", "draft"):
            break
        time.sleep(3)
    return st, mv or {}


def part_three(w: World, r: Run) -> None:
    laptop, rig, mini = w.laptop, w.devs[RIG], w.mini
    both = (laptop, rig)

    # W1. two computers send the same-named start at one moment ----------------
    plans = {d.name: hook_plan(d, "Same name") for d in both}
    with ThreadPoolExecutor(2) as ex:
        got = list(ex.map(lambda d: fire(d, plans[d.name]), both))
    for d in both:
        wait("%s settled" % d.name, lambda d=d: not unsettled(d), 150, 1)
    time.sleep(2)
    names = own(mini, "same-name")
    # The hook's caller hears only that it was placed; each sender's own
    # placement log names the session it started there.
    told = []
    for d in both:
        log = (d.api("GET", "/api/placement/log?limit=5")[1] or {}).get("rows") or []
        names_told = [str(x.get("session") or "") for x in log]
        told.append(next((t for t in names_told if t.startswith(MINI + "::")), ""))
    r.step(
        "W1. two computers start “Same name” on the third at once: two sessions, "
        "two routes, each sender told its own",
        len(set(names)) == 2
        and len(flying(mini, "Same name")) == 2
        and sorted(t.partition("::")[2] for t in told) == sorted(names)
        and all((b or {}).get("flight") == {"id": "", "placed": True} for _s, b in got)
        and not own(laptop, "same-name")
        and not own(rig, "same-name"),
        there=names,
        told=told,
        statuses=[s for s, _b in got],
    )

    # W2. tickets of the same id from both --------------------------------------
    with ThreadPoolExecutor(2) as ex:
        got = list(ex.map(lambda d: run_ticket(d, 201, "Both have it"), both))
    names = own(mini, "sc-201")
    r.step(
        "W2. the same ticket from two computers: each sender has one answer, "
        "nothing runs on the senders",
        1 <= len(names) <= 2 and not own(laptop, "sc-201") and not own(rig, "sc-201"),
        there=names,
        got=got,
    )

    # W3. Move to, from both at once, same title; then Bring back --------------
    trees, files = {}, {}
    for d in both:
        cap(d, 0)
        make_session(d, "shared-work", "Write the notes on " + d.name)
        trees[d.name] = worktree(d, "shared-work")
        files[d.name] = dirty(trees[d.name])
        Path(trees[d.name], "who.txt").write_text("from %s\n" % d.name)
        files[d.name]["who.txt"] = "from %s\n" % d.name
        w.fresh(d)
    with ThreadPoolExecutor(2) as ex:
        moved = list(ex.map(lambda d: move(d, "shared-work", MINI), both))
    names = own(mini, "shared-work")
    remote = {
        d.name: str(m.get("remote_title") or "") for d, (_s, m) in zip(both, moved)
    }
    states = [(s, m.get("state"), m.get("code"), m.get("error")) for s, m in moved]
    r.step(
        "W3. both move a session of the same name to the third: two copies there",
        all(m.get("state") == "done" for _s, m in moved)
        and len(set(names)) == 2
        and sorted(remote.values()) == sorted(names)
        and not own(laptop, "shared-work")
        and not own(rig, "shared-work"),
        moves=states,
        there=names,
    )
    back = {}
    for d, (_s, m) in zip(both, moved):
        if m.get("state") != "done":
            continue
        wait("the copy there", lambda: settled(mini, remote[d.name]), 90)
        for _try in range(10):
            st, b = d.api(
                "POST", "/api/placement/moves/%s/undo" % m["id"], {}, timeout=400
            )
            code = ((b or {}).get("move") or b or {}).get("code")
            if code not in ("not_at_turn_boundary", "draft"):
                break
            time.sleep(3)
        home = worktree(d, "shared-work", not_=trees[d.name])
        back[d.name] = {
            "status": st,
            "error": (b or {}).get("error"),
            "differs": (
                [
                    x
                    for x in same_files(home, files[d.name], secret_here=False)
                    if not x.startswith(".env")
                ]
                if home
                else ["no folder here"]
            ),
            "who": (Path(home, "who.txt").read_text() if home else ""),
        }
    r.step(
        "W4. Bring back: each computer gets its own work home, not the other's",
        len(back) == 2
        and all(
            b["status"] == 200 and not b["differs"] and b["who"] == "from %s\n" % name
            for name, b in back.items()
        )
        and not own(mini, "shared-work"),
        back=back,
        left_there=own(mini, "shared-work"),
    )

    # W5. a session whose route is flying ----------------------------------------
    st, got5 = laptop.api(
        "POST",
        "/api/flights/start",
        {"plan_id": hook_plan(laptop, "Flying one")["id"], "by": "user"},
        timeout=120,
    )
    title = str(((got5 or {}).get("flight") or {}).get("session") or "")
    if not title:
        raise RuntimeError("no route started here: %s %s" % (st, got5))
    wait("it to settle", lambda: settled(laptop, title), 90)
    st, mv = move(laptop, title, MINI)
    here, away = flying(laptop, "Flying one"), flying(mini, "Flying one")
    where = [bool(own(laptop, title)), bool(own(mini, title))]
    r.step(
        "W5. Move to with a route flying: the session and its route stay together",
        (where == [True, False] and len(here) == 1 and not away)
        or (where == [False, True] and len(away) == 1 and not here),
        move=[st, mv.get("state"), mv.get("code"), mv.get("error")],
        session_here_there=where,
        routes_here_there=[len(here), len(away)],
    )


PARTS = {
    "routes": (part_routes, [LAPTOP]),
    "tickets": (part_tickets, [LAPTOP]),
    "three": (part_three, [LAPTOP, RIG]),
}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-dir", required=True, help="a new, empty folder")
    ap.add_argument("--part", required=True, choices=sorted(PARTS))
    ap.add_argument("--json", help="write the transcript here")
    a = ap.parse_args(argv)
    run_dir = Path(a.run_dir).resolve()
    if (run_dir / "shared").exists():
        ap.error("%s already holds a run: use a new folder" % run_dir)
    fn, senders = PARTS[a.part]
    # A sandbox reads no memory by default, and a computer that can't read its
    # memory rightly takes no sessions: the guard stays on, and each computer
    # reads the fixed memory _roomy_memory gives it (nothing is written).
    os.environ["MFPREVIEW_MEMORY_GUARD"] = "1"
    r = Run()
    w = World(run_dir, senders)
    try:
        w.up()
        fn(w, r)
        r.step(
            "Z. nothing was pointed at a real server's port",
            not pp.real_ports_seen(list(w.devs.values())),
        )
    except Exception as err:  # noqa: BLE001
        import traceback

        r.step(
            "run",
            False,
            error="%s: %s" % (type(err).__name__, err),
            at=traceback.format_exc()[-900:],
        )
        for d in w.devs.values():
            try:
                print("--- %s log tail ---\n%s" % (d.name, d.log_tail()))
            except Exception:  # noqa: BLE001
                pass
    finally:
        if a.json:
            Path(a.json).write_text(json.dumps(r.steps, indent=2))
        w.down()
    ok = bool(r.steps) and all(s["ok"] for s in r.steps)
    print("\n%d/%d steps passed" % (sum(s["ok"] for s in r.steps), len(r.steps)))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
