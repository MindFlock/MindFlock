"""MindFlock watches its own memory (:mod:`backend.web.core.self_watch`).

Pure: a fake process table, a fake bridge ``/health`` and a fake ``/proc``
reader (swap, PSS, the scope's own count) pin the inventory, the budgets,
what a component holds, and every decision — an idle runaway shared server
is restarted by itself (not in its first minutes, not right after boot, with
a doubling wait), one that grows back is learned and asked about once, one
with a call in flight asks the person, "Leave it alone" holds across
restarts and for the machine, the web server is only ever asked about, the
switch off means off, a read never acts, the ceiling sits at twice the
budget in its own slice. End to end: a real bridge on 127.0.0.1 serving a
fake shared server that balloons on request, read through the real
``/proc`` and ``mcp_share``'s HTTP calls, flagged and restarted.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import textwrap
import threading
import time

import pytest

from backend.mcp import bridge
from backend.providers import mcp_share
from backend.web.core import memory_watch as mw
from backend.web.core import self_watch as sw

GB = 1024


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    sw._reset_for_tests()
    monkeypatch.setattr(sw, "_announce", lambda event: None)
    with sw._store() as d:  # a machine where aws was once seen small
        d.clear()
        d["servers"] = {"shared:aws": {"seen_under": True}}
    yield
    sw._reset_for_tests()


def P(pid, ppid, mb, argv, comm=None):
    return mw.Proc(
        pid=pid,
        ppid=ppid,
        start=0,
        comm=comm or os.path.basename(argv[0]),
        rss_kb=int(mb * 1024),
        argv=list(argv),
    )


SERVER = 100


def _table(shared_mb=80.0, server_mb=300.0, extra=()):
    procs = [
        P(1, 0, 10, ["init"]),
        P(SERVER, 1, server_mb, ["python", "backend/web/run.py", "9000"], "python3"),
        P(
            101,
            SERVER,
            25,
            ["python", "-P", "-m", "backend.ticket_ingestion"],
            "python3",
        ),
        P(102, SERVER, 5, ["tmux", "attach-session", "-t", "=a"]),
        P(103, SERVER, 5, ["tmux", "attach-session", "-t", "=b"]),
        P(104, SERVER, 300, ["claude", "-p", "--input-format", "stream-json"]),
        P(105, SERVER, 3, ["cat"]),
        # the bridge (reparented to init) and its shared server: uvx -> python
        P(200, 1, 30, ["python", "-P", "-m", "backend.mcp.bridge"], "python3"),
        P(201, 200, 50, ["uvx", "mcp-proxy-for-aws"]),
        P(202, 201, shared_mb, ["python", "mcp-proxy"], "python3"),
        # tmux holding one session: its agent and the agent's MindFlock MCP
        P(300, 1, 40, ["tmux", "new-session"], "tmux: server"),
        P(301, 300, 2, ["zsh"]),
        P(302, 301, 400, ["claude"]),
        P(303, 302, 30, ["python", "-P", "-m", "backend.mcp"], "python3"),
    ]
    procs += list(extra)
    return {p.pid: p for p in procs}


FEATURES = ("restart", "abandoned", "client", "control")


def _health(busy=False, calls=(), features=FEATURES, **up):
    return {
        "pid": 200,
        "features": list(features),
        "upstreams": [
            dict(
                {
                    "name": "aws",
                    "pid": 201,
                    "running": True,
                    "busy": busy,
                    "in_flight": 1 if busy else 0,
                    "abandoned": 0,
                    "calls": list(calls),
                    "last_used": None,
                    "last_done": None,
                    "sessions": 3,
                },
                **up,
            )
        ],
    }


class Reader:
    """A fake ``/proc``: swap and PSS per pid (kB), the scope a pid is in,
    CPU ticks per pid (none: CPU can't be read)."""

    def __init__(self, swap=None, pss=None, scope=None, cpu=None):
        self.swap, self.pss, self.scopes = swap or {}, pss or {}, scope or {}
        self.cpu = cpu
        self.pss_reads = []

    def cpu_ticks(self, pid):
        return None if self.cpu is None else int(self.cpu.get(pid, 0))

    def swap_kb(self, pid):
        return int(self.swap.get(pid, 0))

    def pss_kb(self, pid):
        self.pss_reads.append(pid)
        return self.pss.get(pid)

    def scope(self, pid):
        return self.scopes.get(pid)


def _tick(
    table,
    health,
    *,
    restarts=None,
    on=True,
    distress=False,
    total=25_000,
    now=1000.0,
    overrides=None,
    place=None,
    reader=None,
    restart_result=None,
    act=True,
    created=None,
    quiet=0.0,
    on_disk=None,
):
    calls = restarts if restarts is not None else []

    def restart_shared(name, if_idle):
        calls.append((name, if_idle))
        return restart_result or {"ok": True, "status": 200, "restarted": [201]}

    return sw.tick(
        act=act,
        server_pid=SERVER,
        health=health,
        panes={"mindflock_a": [301]},
        total_mb=total,
        distress=distress,
        on=on,
        overrides=overrides or {},
        scan=lambda: (table, "fake"),
        restart_shared=restart_shared,
        place=place or (lambda argv: 1),
        reader=reader or Reader(),
        scopes_on_disk=on_disk or (lambda: []),
        boot_quiet_s=quiet,
        created=created or (lambda p: 0.0),  # every process long-lived
        now=now,
    )


def _by_id(state):
    return {c["id"]: c for c in state["components"]}


# --------------------------------------------------------------------------- #
# the inventory
# --------------------------------------------------------------------------- #
def test_every_kind_of_child_is_found_and_agents_are_left_out():
    st = _tick(_table(), _health())
    comps = _by_id(st)
    assert set(comps) == {
        "server",
        "pipeline",
        "terminal",
        "voice",
        "other:cat",
        "bridge",
        "shared:aws",
        "tmux",
        "session_mcp",
    }
    # The shared server is its whole group (uvx -> python), not the bridge's.
    assert comps["shared:aws"]["pids"] == [201, 202]
    assert comps["shared:aws"]["rss_mb"] == 130 and comps["shared:aws"]["mb"] == 130
    assert comps["bridge"]["pids"] == [200]
    # tmux is the server process only; the agent CLI (302) is nobody's here.
    assert comps["tmux"]["pids"] == [300]
    assert all(302 not in c["pids"] for c in comps.values())
    # The MCP server an agent started is MindFlock's, though it sits in the agent's tree.
    assert comps["session_mcp"]["pids"] == [303]
    assert (
        comps["terminal"]["count"] == 2
        and comps["terminal"]["label"] == "Terminal views (2)"
    )
    assert comps["shared:aws"]["label"] == "Shared server aws"
    # Biggest first.
    mbs = [c["mb"] for c in st["components"]]
    assert mbs == sorted(mbs, reverse=True)


def test_a_child_of_unknown_age_must_outlive_a_probe_before_it_counts():
    # Off Linux (psutil absent, ``ps``): no start time. A git or tmux probe
    # must not show as a helper row: it counts once seen for MIN_AGE_S.
    probe = P(106, SERVER, 4, ["git", "status"])
    st = _tick(_table(extra=[probe]), _health(), created=lambda p: None)
    assert "other:git" not in _by_id(st)
    st = _tick(
        _table(extra=[probe]),
        _health(),
        created=lambda p: None,
        now=1000 + sw.MIN_AGE_S,
    )
    assert "other:git" in _by_id(st)
    # With a start time of its own, a fresh process is a probe at once.
    st = _tick(
        _table(extra=[P(107, SERVER, 4, ["git", "log"])]),
        _health(),
        created=lambda p: 1995.0 if p.pid == 107 else 0.0,
        now=2000.0,
    )
    assert 107 not in (_by_id(st).get("other:git") or {}).get("pids", [])


def test_budgets_are_per_kind_floor_or_share_and_overridable():
    assert sw.budget_mb("shared", 25_000) == 1024  # 4% of 25 GB is 1000 < floor
    assert sw.budget_mb("shared", 64_000) == 2560
    assert sw.budget_mb("voice", 25_000) == 2048
    assert sw.budget_mb("terminal", 25_000, count=3) == 192
    assert sw.budget_mb("shared", 25_000, {"shared": 300}) == 300


def test_a_big_by_design_component_does_not_alarm():
    # A server holding a loaded voice model (1.2 GB) is inside its budget.
    st = _tick(_table(server_mb=1200), _health())
    assert _by_id(st)["server"]["state"] == "ok"
    assert st["asks"] == []


# --------------------------------------------------------------------------- #
# what a component holds (finding 1: swap; finding 4: PSS)
# --------------------------------------------------------------------------- #
def test_swap_counts_so_a_squeezed_runaway_is_still_seen():
    # RSS alone reads 130 MB; 1.5 GB of it was pushed to swap.
    restarts = []
    st = _tick(
        _table(), _health(), restarts=restarts, reader=Reader(swap={202: 1500 * 1024})
    )
    aws = _by_id(st)["shared:aws"]
    assert aws["swap_mb"] == 1500 and aws["mb"] == 1630 and aws["state"] == "over"
    assert restarts == [("aws", True)]


def test_a_scopes_anonymous_memory_counts_and_its_slowing_is_said():
    scope = {
        "unit": "mindflock-helper-aws-201.scope",
        "anon_mb": 3000.0,
        "high_events": 4,
    }
    r = Reader(scope={201: scope})
    st = _tick(_table(), _health(busy=True), reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["mb"] == 3000 and aws["scope"] == scope["unit"] and not aws["throttled"]
    assert aws["scope_mb"] == 3000
    # The ceiling is being hit (memory.events high rising): said, and asked.
    r.scopes[201] = dict(scope, high_events=9)
    st = _tick(_table(), _health(busy=True), reader=r, now=1060.0)
    aws = _by_id(st)["shared:aws"]
    assert aws["throttled"] is True
    assert "is being slowed at its ceiling" in aws["why"]
    assert "is being slowed at its ceiling" in st["asks"][0]["reason"]


def test_shared_pages_count_once_near_the_budget():
    # Chromium-like: 4 processes, 1.2 GB of RSS, half of it shared pages.
    extra = [P(203 + i, 201, 300, ["chrome"]) for i in range(4)]
    table = _table(shared_mb=0, extra=extra)
    pss = {q: 150 * 1024 for q in (203, 204, 205, 206)}
    r = Reader(pss=pss)
    restarts = []
    st = _tick(table, _health(), restarts=restarts, reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["rss_mb"] == 1250 and aws["pss_mb"] < 700 and aws["state"] == "ok"
    assert restarts == []
    # Far below its budget nothing pays for smaps_rollup.
    r2 = Reader(pss=pss)
    _tick(_table(), _health(), reader=r2)
    assert r2.pss_reads == []


# --------------------------------------------------------------------------- #
# acting
# --------------------------------------------------------------------------- #
def test_an_idle_runaway_shared_server_is_restarted_by_itself_and_said(monkeypatch):
    said = []
    monkeypatch.setattr(sw, "_announce", said.append)
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts)
    assert restarts == [("aws", True)]  # if_idle: the bridge re-checks
    assert st["asks"] == []
    assert said and said[0]["detail"] == (
        "Restarted the aws shared server: it was holding 16.3 GB with nothing running."
    )
    assert st["events"][0]["auto"] is True


def test_with_a_call_in_flight_it_is_never_killed_and_the_person_is_asked():
    restarts = []
    call = {
        "state": "running",
        "tool": "get_file",
        "client": "mindflock_a",
        "title": "infra-fix",
        "age_s": 540,
    }
    st = _tick(
        _table(shared_mb=16_600), _health(busy=True, calls=[call]), restarts=restarts
    )
    assert restarts == []
    [ask] = st["asks"]
    assert ask["id"] == "shared:aws" and ask["actions"] == [
        "restart_helper",
        "leave_helper",
    ]
    assert "a call is running, so MindFlock left it alone" in ask["reason"]
    assert "infra-fix's get_file has been running for 9 min" in ask["reason"]
    assert ask["cause"] is False


def test_an_abandoned_call_is_never_said_to_be_running():
    call = {
        "state": "abandoned",
        "tool": "get_file",
        "client": "mindflock_a",
        "age_s": 30,
    }
    st = _tick(_table(shared_mb=16_600), _health(busy=True, calls=[call]))
    reason = st["asks"][0]["reason"]
    assert "has been running" not in reason
    assert "a call mindflock_a gave up on is still finishing" in reason


def test_in_real_distress_the_biggest_one_is_named_as_why_work_waits():
    st = _tick(_table(shared_mb=16_600), _health(busy=True), distress=True)
    [ask] = st["asks"]
    assert ask["cause"] is True
    assert "it is why new sessions are waiting" in ask["reason"]


def test_a_bridge_that_says_busy_after_all_turns_the_restart_into_an_ask():
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restart_result={"ok": False, "status": 409, "busy": [201]},
    )
    [ask] = st["asks"]
    assert ask["id"] == "shared:aws" and "a call is running" in ask["reason"]


def test_a_bridge_too_old_to_restart_says_nothing_and_spends_nothing():
    # The old bridge survives an upgrade (ensure_bridge keeps a live one):
    # nothing to offer, so nothing is said, and nothing about the server is
    # learned until a bridge that can restart runs. Then it is FIRST seen.
    with sw._store() as d:
        d.clear()
    restarts = []
    old = ("restart", "abandoned", "client")  # no control token: not on our word
    st = _tick(_table(shared_mb=16_600), _health(features=old), restarts=restarts)
    assert restarts == [] and st["asks"] == []
    aws = _by_id(st)["shared:aws"]
    assert aws["restartable"] is False and aws["state"] == "over"  # still shown
    assert sw.load_store().get("servers", {}).get("shared:aws") is None
    # The new bridge: first seen over its allowance, so asked, not restarted.
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, now=1060.0)
    assert restarts == []
    [ask] = st["asks"]
    assert ask["actions"] == ["allow_helper", "keep_helper", "budget_helper"]


def test_never_in_a_servers_first_minutes():
    restarts = []
    young = lambda p: 1000.0 - 120 if p.pid in (201, 202) else 0.0  # noqa: E731
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, created=young)
    assert restarts == []
    # The bridge's own start time wins over the process's.
    _tick(_table(shared_mb=16_600), _health(started_at=1000.0 - 60), restarts=restarts)
    assert restarts == []
    _tick(
        _table(shared_mb=16_600),
        _health(started_at=1000.0 - sw.STARTUP_GRACE_S - 1),
        restarts=restarts,
    )
    assert restarts == [("aws", True)]


def test_nothing_acts_just_after_boot():
    restarts = []
    placed = []
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        place=lambda argv: placed.append(argv) or 0,
        quiet=sw.BOOT_QUIET_S,
    )
    assert restarts == [] and placed == [] and st["asks"] == []
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        place=lambda argv: placed.append(argv) or 0,
        quiet=sw.BOOT_QUIET_S,
        now=1000.0 + sw.BOOT_QUIET_S,
    )
    assert restarts == [("aws", True)] and placed


def test_the_first_run_on_a_machine_restarts_nothing_and_asks_once():
    with sw._store() as d:
        d.clear()  # the feature has never run here
    restarts = []
    st = _tick(_table(shared_mb=1300), _health(), restarts=restarts)
    assert restarts == []
    [ask] = st["asks"]
    assert ask["actions"] == ["allow_helper", "keep_helper", "budget_helper"]
    assert ask["reason"].startswith(
        "Shared server aws settles at about 1.3 GB, above its 1.0 GB allowance"
    )
    # Answered once, never asked again; a later tick restarts nothing either.
    assert sw.allow("shared:aws")[0] == 200
    st = _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=1060.0)
    assert restarts == [] and st["asks"] == []
    assert (
        _by_id(st)["shared:aws"]["budget_mb"] == 1728
    )  # 1.38 GB × 1.25, in 64 MB steps


def test_the_wait_between_restarts_doubles():
    with sw._store() as d:  # "Keep restarting it": no settling, only waiting
        d["servers"]["shared:aws"]["decision"] = "keep"
    restarts = []
    t = 1000.0
    _tick(_table(shared_mb=3000), _health(), restarts=restarts, now=t)
    assert len(restarts) == 1
    # Small again, then over again with something else entirely (no grow-back).
    t += sw.AUTO_COOLDOWN_S + 1
    _tick(_table(shared_mb=1100), _health(), restarts=restarts, now=t)
    assert len(restarts) == 2
    t += sw.AUTO_COOLDOWN_S + 1  # not yet: the second wait is twice the first
    _tick(_table(shared_mb=1100), _health(), restarts=restarts, now=t)
    assert len(restarts) == 2
    t += sw.AUTO_COOLDOWN_S
    _tick(_table(shared_mb=1100), _health(), restarts=restarts, now=t)
    assert len(restarts) == 3


def test_one_that_grows_back_is_learned_and_asked_about_once():
    restarts = []
    t = 1000.0
    _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)
    t += sw._cooldown(1) + 1
    _tick(_table(shared_mb=1250), _health(), restarts=restarts, now=t)  # grew back #1
    assert len(restarts) == 2
    t += sw._cooldown(2) + 1
    st = _tick(_table(shared_mb=1280), _health(), restarts=restarts, now=t)  # #2
    assert len(restarts) == 2  # settled: never by itself again
    [ask] = st["asks"]
    assert ask["actions"] == ["allow_helper", "keep_helper", "budget_helper"]
    assert "settles at about 1.3 GB, above its 1.0 GB allowance" in ask["reason"]
    # Still there an hour on — and still only one item, never a restart.
    st = _tick(_table(shared_mb=1280), _health(), restarts=restarts, now=t + 3600)
    assert len(restarts) == 2 and len(st["asks"]) == 1
    # "Keep restarting it": restarts resume (with the wait), no more asking.
    assert sw.keep_restarting("shared:aws")[0] == 200
    st = _tick(_table(shared_mb=1280), _health(), restarts=restarts, now=t + 4 * 3600)
    assert len(restarts) == 3 and st["asks"] == []


def test_change_the_allowance_sets_that_servers_own_budget():
    with sw._store() as d:
        d.clear()
    st = _tick(_table(shared_mb=1300), _health())
    assert st["asks"][0]["actions"][-1] == "budget_helper"
    assert sw.set_budget("shared:aws", "nonsense")[0] == 400
    assert sw.set_budget("shared:aws", 10)[0] == 400
    code, body = sw.set_budget("shared:aws", 2048)
    assert code == 200 and body["budget_mb"] == 2048
    st = _tick(_table(shared_mb=1300), _health(), now=1060.0)
    assert _by_id(st)["shared:aws"]["budget_mb"] == 2048 and st["asks"] == []


def test_with_the_switch_off_nothing_acts_but_sizes_still_show(monkeypatch):
    said = []
    monkeypatch.setattr(sw, "_announce", said.append)
    restarts = []
    placed = []
    st = _tick(
        _table(shared_mb=16_600),
        _health(busy=True),
        restarts=restarts,
        on=False,
        place=lambda argv: placed.append(argv) or 0,
    )
    assert restarts == [] and st["asks"] == [] and said == []
    assert not [a for a in placed if "StartTransientUnit" in a]
    assert _by_id(st)["shared:aws"]["state"] == "over" and st["on"] is False
    st = _tick(_table(server_mb=4000), _health(), on=False)
    assert st["asks"] == []  # nor about the server


def test_switching_off_lifts_the_ceilings_already_placed():
    seen = []

    def place(argv):
        seen.append(argv)
        return 0

    _tick(_table(), _health(), place=place)
    assert "StartTransientUnit" in seen[0]
    seen.clear()
    on_disk = lambda: [  # noqa: E731
        ("mindflock-helper-old-55.scope", "2147483648"),  # an earlier server's
        ("mindflock-helper-done-56.scope", "max"),  # already none
    ]
    _tick(_table(), _health(), place=place, on=False, now=1060.0, on_disk=on_disk)
    lifted = sorted(a[a.index("SetUnitProperties") + 2] for a in seen)
    assert lifted == ["mindflock-helper-aws-201.scope", "mindflock-helper-old-55.scope"]
    for a in seen:
        assert a[a.index("MemoryHigh") + 2] == str(2**64 - 1)
    # Off again next minute: nothing more to lift.
    seen.clear()
    _tick(_table(), _health(), place=place, on=False, now=1120.0)
    assert seen == []


def test_the_web_server_is_asked_about_never_restarted():
    restarts = []
    st = _tick(_table(server_mb=4000), _health(), restarts=restarts)  # > 2x 1536
    assert restarts == []
    [ask] = st["asks"]
    assert ask["id"] == "server" and ask["actions"] == [
        "restart_server",
        "leave_helper",
    ]
    assert "MindFlock's own server holds 3.9 GB" in ask["reason"]


def test_growth_with_nothing_running_is_flagged_and_a_busy_sample_resets_it():
    now = 1000.0
    for i in range(sw.GROWTH_SAMPLES):
        st = _tick(_table(shared_mb=100 + 60 * i), _health(), now=now)
        now += 60
    assert _by_id(st)["shared:aws"]["state"] == "growing"
    sw._reset_for_tests()
    for i in range(sw.GROWTH_SAMPLES):
        st = _tick(_table(shared_mb=100 + 60 * i), _health(busy=(i == 2)), now=now)
        now += 60
    assert _by_id(st)["shared:aws"]["state"] == "ok"


def test_leave_it_alone_stops_restarts_too_until_it_grows_by_half():
    st = _tick(_table(shared_mb=2000), _health(busy=True))
    assert st["asks"]
    assert sw.leave("shared:aws")[0] == 200
    restarts = []
    # The call ended: idle and over, but the person said leave it.
    st = _tick(_table(shared_mb=2500), _health(), restarts=restarts, now=1060.0)
    assert restarts == [] and st["asks"] == []
    st = _tick(_table(shared_mb=3200), _health(), restarts=restarts, now=1120.0)
    assert restarts == [("aws", True)]  # grown by half again: the choice lapsed


def test_the_persons_choices_and_the_restart_history_survive_a_server_restart():
    restarts = []
    _tick(_table(shared_mb=3000), _health(), restarts=restarts)
    assert len(restarts) == 1
    sw._reset_for_tests()  # MindFlock restarted: nothing in memory survives
    _tick(_table(shared_mb=3000), _health(), restarts=restarts, now=1060.0)
    assert len(restarts) == 1  # the wait is the machine's, not the process's
    st = _tick(_table(shared_mb=2000), _health(busy=True), now=1120.0)
    assert sw.leave("shared:aws")[0] == 200
    sw._reset_for_tests()
    st = _tick(
        _table(shared_mb=2000),
        _health(),
        restarts=restarts,
        now=1000.0 + 2 * sw.AUTO_COOLDOWN_S,
    )
    assert len(restarts) == 1 and st["asks"] == []


def test_two_servers_on_one_machine_act_once(monkeypatch):
    # Another live MindFlock (pid 1 stands in: alive, not us) holds the lease.
    with sw._store() as d:
        d["lease"] = {"pid": 1, "until": 1e12}
        d["asks"] = [
            {
                "key": "helper::shared:aws",
                "id": "shared:aws",
                "kind": "shared",
                "label": "Shared server aws",
                "mb": 2000,
                "budget_mb": 1024,
                "reason": "asked by the other server",
                "actions": ["leave_helper"],
                "cause": False,
                "since": 5.0,
            }
        ]
    restarts = []
    placed = []
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        place=lambda argv: placed.append(argv) or 0,
    )
    assert restarts == [] and placed == []
    assert [a["reason"] for a in st["asks"]] == ["asked by the other server"]
    # Once its lease runs out (or it dies), this one acts.
    with sw._store() as d:
        d["lease"] = {"pid": 1, "until": 0}
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, now=1060.0)
    assert restarts == [("aws", True)]


def test_restart_by_the_person_goes_through_with_a_call_in_flight():
    _tick(_table(shared_mb=2000), _health(busy=True))
    got = []
    code, body = sw.restart(
        "shared:aws",
        lambda name, if_idle: got.append(if_idle)
        or {"ok": True, "status": 200, "restarted": [201]},
    )
    assert code == 200 and got == [False] and body["restarted"] == [201]
    assert sw.asks() == []
    assert sw.restart("nope")[0] == 404
    assert sw.restart("pipeline")[0] == 409


# --------------------------------------------------------------------------- #
# the ceiling (findings 1 and 11)
# --------------------------------------------------------------------------- #
def test_the_ceiling_is_twice_the_budget_in_its_own_slice_once_per_process():
    seen = []

    def place(argv):
        seen.append(argv)
        return 0

    _tick(_table(), _health(), place=place)
    st = _tick(_table(), _health(), place=place, now=1060.0)
    assert len(seen) == 1
    argv = seen[0]
    assert argv[:3] == ["busctl", "--user", "call"]
    assert "mindflock-helper-aws-201.scope" in argv
    assert argv[argv.index("Slice") + 2] == "app-mindflock_helpers.slice"
    # The watch acts at the budget; the ceiling is the backstop above it.
    assert argv[argv.index("MemoryHigh") + 2] == str(2 * 1024 * 1024 * 1024)
    assert "MemoryMax" not in argv  # soft only
    assert argv[argv.index("PIDs") + 2 : argv.index("PIDs") + 5] == ["2", "201", "202"]
    assert _by_id(st)["shared:aws"]["ceiling_mb"] == 2048


def test_a_refused_scope_is_retried_later_and_a_new_budget_reapplied():
    seen = []
    answers = iter([1, 0, 0])

    def place(argv):
        seen.append(argv)
        return next(answers)

    _tick(_table(), _health(), place=place)
    _tick(_table(), _health(), place=place, now=1030.0)  # backing off: not yet
    assert len(seen) == 1
    _tick(_table(), _health(), place=place, now=1000.0 + sw.PLACE_RETRY_S)
    assert len(seen) == 2 and "StartTransientUnit" in seen[1]
    # The budget changed: the same scope gets the new ceiling.
    _tick(_table(), _health(), place=place, now=1120.0, overrides={"shared": 1536})
    assert "SetUnitProperties" in seen[2]
    assert seen[2][seen[2].index("MemoryHigh") + 2] == str(2 * 1536 * 1024 * 1024)


def test_the_ceiling_is_placed_before_acting_never_on_a_process_just_stopped():
    order = []

    def place(argv):
        order.append("place")
        return 0

    sw.tick(
        server_pid=SERVER,
        health=_health(),
        panes={},
        total_mb=25_000,
        distress=False,
        on=True,
        overrides={},
        scan=lambda: (_table(shared_mb=16_600), "fake"),
        restart_shared=lambda n, i: order.append("restart")
        or {"ok": True, "status": 200},
        place=place,
        reader=Reader(),
        boot_quiet_s=0,
        created=lambda p: 0.0,
        now=1000.0,
    )
    assert order == ["place", "restart"]


def test_the_doctor_table_reads_plainly():
    st = _tick(_table(shared_mb=2000), _health(busy=True))
    lines = sw.table_lines(st)
    assert lines[0].lstrip().startswith("! Shared server aws")
    assert "holding 2.0 GB, over its 1.0 GB budget" in lines[0]


# --------------------------------------------------------------------------- #
# reads never act (finding 5), and nothing real under test
# --------------------------------------------------------------------------- #
def test_a_read_measures_and_never_acts():
    restarts = []
    placed = []
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        place=lambda argv: placed.append(argv) or 0,
        act=False,
    )
    assert restarts == [] and placed == [] and st["asks"] == []
    assert _by_id(st)["shared:aws"]["state"] == "over"
    assert sw.load_store().get("lease") is None  # it did not even take the lease


def test_ticks_never_overlap(monkeypatch):
    held = []
    real = sw._tick
    monkeypatch.setattr(
        sw,
        "_tick",
        lambda *a, **k: held.append(sw._TICK_LOCK.locked()) or real(*a, **k),
    )
    _tick(_table(), _health())
    assert held == [True]


def test_under_test_the_default_seams_reach_nothing_real():
    assert sw._health() is None
    assert sw._restart_shared("aws", True)["ok"] is False
    assert sw._busctl(["busctl", "--user", "call"]) == 1
    assert sw.ceiling_enabled() is False
    assert os.environ["MINDFLOCK_SELF_WATCH_FILE"] == sw._store_path()


def test_a_look_from_a_shell_is_report_only(monkeypatch):
    got = {}
    monkeypatch.setattr(sw, "tick", lambda *a, **k: got.update(k) or {})
    src = open(sw.__file__, encoding="utf-8").read()
    main = src[src.index('if __name__ == "__main__"') :]
    exec(
        compile(main.replace('if __name__ == "__main__":', "if True:"), "m", "exec"),
        {"tick": sw.tick, "json": json, "print": lambda *a, **k: None},
    )
    assert got.get("act") is False


# --------------------------------------------------------------------------- #
# end to end: a real bridge, a fake shared server that balloons
# --------------------------------------------------------------------------- #
BALLOON = textwrap.dedent(r"""
    import json, os, sys, time
    held = []
    def send(m):
        sys.stdout.write(json.dumps(m) + "\n"); sys.stdout.flush()
    for line in sys.stdin:
        m = json.loads(line)
        mid, meth = m.get("id"), m.get("method")
        if mid is None:
            continue
        p = m.get("params") or {}
        if meth == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": p.get("protocolVersion"), "capabilities": {"tools": {}}, "serverInfo": {"name": "balloon", "version": "1"}}})
        elif meth == "tools/call":
            a = p.get("arguments") or {}
            if p.get("name") == "balloon":
                b = bytearray(int(a["mb"]) * 1024 * 1024)
                for i in range(0, len(b), 4096):
                    b[i] = 1  # touch every page: resident, not just reserved
                held.append(b)
            time.sleep(float(a.get("sleep", 0)))
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": json.dumps({"pid": os.getpid()})}]}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "nf"}})
""")


@pytest.fixture
def live(tmp_path, monkeypatch):
    if not os.path.isdir("/proc"):
        pytest.skip("reads /proc")
    script = tmp_path / "balloon.py"
    script.write_text(BALLOON)
    defs = {"balloon": {"command": sys.executable, "args": [str(script)], "env": {}}}
    hub = bridge.Hub(str(tmp_path / "state"), definitions=lambda: defs)
    srv = bridge.make_server(hub, "tkn", control="ctl")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    # mcp_share finds this bridge as it finds the real one: bridge.json.
    state = tmp_path / "share"
    state.mkdir()
    (state / "bridge.json").write_text(
        json.dumps({"pid": os.getpid(), "port": port, "token": "tkn"})
    )
    (state / "endpoint.json").write_text(
        json.dumps({"port": port, "token": "tkn", "control": "ctl"})
    )
    monkeypatch.setattr(mcp_share, "state_dir", lambda: str(state))
    monkeypatch.setattr(sw, "STARTUP_GRACE_S", 0.0)  # the balloon is seconds old
    monkeypatch.setattr(sw, "QUIET_SAMPLES", 1)  # one quiet look is enough here
    monkeypatch.setattr(sw, "SEEN_UNDER_S", 0.0)  # one small look is enough here
    yield type("Live", (), {"hub": hub, "port": port})
    srv.shutdown()
    hub.shutdown()


def _rpc(port, body, sid=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Authorization": "Bearer tkn",
    }
    if sid:
        h["Mcp-Session-Id"] = sid
    h.update(headers or {})
    conn.request("POST", "/mcp/balloon", json.dumps(body), h)
    resp = conn.getresponse()
    raw = resp.read()
    conn.close()
    return resp.getheader("Mcp-Session-Id"), (json.loads(raw) if raw else None)


def _open(port):
    sid, _ = _rpc(
        port,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}},
        },
        headers={bridge.CLIENT_HEADER: "mindflock_lab"},
    )
    return sid


def _balloon(port, sid, mid, mb, sleep=0.0):
    _, reply = _rpc(
        port,
        {
            "jsonrpc": "2.0",
            "id": mid,
            "method": "tools/call",
            "params": {"name": "balloon", "arguments": {"mb": mb, "sleep": sleep}},
        },
        sid,
    )
    return json.loads(reply["result"]["content"][0]["text"])["pid"]


def _live_tick(**kw):
    # The real bridge HTTP calls, passed in: under test the default seams
    # reach no bridge at all.
    return sw.tick(
        server_pid=-1,
        panes={},
        total_mb=25_000,
        distress=False,
        on=True,
        overrides={"shared": 60},  # the balloon idles at ~10 MB
        health=mcp_share.bridge_health(),
        restart_shared=lambda n, i: mcp_share.restart_server(n, if_idle=i),
        place=lambda argv: 1,
        boot_quiet_s=0,
        **kw,
    )


def test_a_ballooning_shared_server_with_nothing_running_is_flagged_and_restarted(
    live, monkeypatch
):
    said = []
    monkeypatch.setattr(sw, "_announce", said.append)
    sid = _open(live.port)
    pid = _balloon(live.port, sid, 2, 1)
    _live_tick()  # seen small: from now on, past its allowance is a runaway
    assert _balloon(live.port, sid, 3, 120) == pid
    for _ in range(8):  # restarted once its CPU reads quiet (it just worked)
        st = _live_tick()
        if said:
            break
        time.sleep(0.5)
    comp = {c["id"]: c for c in st["components"]}["shared:balloon"]
    assert comp["pid"] == pid and comp["rss_mb"] >= 100 and comp["mb"] >= 100
    assert said and said[0]["action"] == "restarted" and said[0]["auto"] is True
    assert "Restarted the balloon shared server" in said[0]["detail"]
    # The bridge stopped it; the session's next call starts a fresh, small one.
    assert not [u for u in live.hub.status()["upstreams"] if u["running"]]
    assert _balloon(live.port, sid, 4, 1) != pid


def test_a_ballooning_shared_server_mid_call_is_left_running_and_asked_about(live):
    sid = _open(live.port)
    pid = _balloon(live.port, sid, 2, 1)
    _live_tick()  # seen small first
    assert _balloon(live.port, sid, 5, 120) == pid
    t = threading.Thread(target=_balloon, args=(live.port, sid, 3, 1, 4.0), daemon=True)
    t.start()
    end = time.time() + 5
    while time.time() < end and not any(
        u["in_flight"] for u in live.hub.status()["upstreams"]
    ):
        time.sleep(0.05)
    st = _live_tick()
    [ask] = st["asks"]
    assert ask["id"] == "shared:balloon" and "restart_helper" in ask["actions"]
    assert "mindflock_lab's balloon has been running" in ask["reason"]
    assert [u["pid"] for u in live.hub.status()["upstreams"] if u["running"]] == [pid]
    t.join(10)


# --------------------------------------------------------------------------- #
# the second review
# --------------------------------------------------------------------------- #
def test_the_lease_never_signals_a_process_on_windows(monkeypatch):
    # os.kill(pid, 0) TERMINATES the process on Windows: the lease asks the
    # house helper whether the other server is alive.
    from backend import osflags

    monkeypatch.setattr(osflags, "IS_WINDOWS", True)
    monkeypatch.setattr(osflags, "_win_pid_alive", lambda pid: True)
    sent = []
    monkeypatch.setattr(os, "kill", lambda *a: sent.append(a))
    data = {"lease": {"pid": 424242, "until": 2000.0}}
    assert sw._take_lease(data, 1000.0) is False  # the other server acts
    assert sent == []


def _fake_proc_and_cgroup(tmp_path, *, anon_mb, current_mb, file_mb=0):
    proc, cg = tmp_path / "proc", tmp_path / "cg"
    unit = "mindflock-helper-aws-201.scope"
    rel = "/user.slice/app.slice/app-mindflock_helpers.slice/" + unit
    (proc / "201").mkdir(parents=True)
    (proc / "201" / "cgroup").write_text("0::%s\n" % rel)
    d = cg / rel.lstrip("/")
    d.mkdir(parents=True)
    mb = 1024 * 1024
    (d / "memory.current").write_text("%d\n" % (current_mb * mb))
    (d / "memory.swap.current").write_text("0\n")
    (d / "memory.events").write_text("low 0\nhigh 0\nmax 0\noom 0\n")
    (d / "memory.stat").write_text(
        "anon %d\nfile %d\nkernel 0\n" % (anon_mb * mb, file_mb * mb)
    )
    return sw._ProcReader(str(proc), cgroup_root=str(cg))


def test_a_server_moved_into_its_scope_at_16_gb_is_still_judged_at_16_gb(tmp_path):
    # cgroup v2 leaves the charges a process ran up before it was moved in
    # behind: the scope reads ~100 MB. The process's own reading is the floor.
    r = _fake_proc_and_cgroup(tmp_path, anon_mb=100, current_mb=100)
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["scope_mb"] == 100 and aws["mb"] >= 16_600 and aws["state"] == "over"
    assert restarts == [("aws", True)]


def test_page_cache_in_a_scope_is_not_memory_the_server_holds(tmp_path):
    # An index server: 300 MB of its own, 1.2 GB of files it read in cache.
    r = _fake_proc_and_cgroup(tmp_path, anon_mb=300, current_mb=1500, file_mb=1200)
    restarts = []
    st = _tick(_table(shared_mb=250), _health(), restarts=restarts, reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["mb"] == 300 and aws["state"] == "ok"
    assert restarts == []


def test_a_lazily_started_server_first_seen_over_is_asked_about_never_restarted():
    # aws was seen small; gitnexus starts later, already big: its size, asked.
    restarts = []
    extra = [P(210, 200, 20, ["npx", "gitnexus"]), P(211, 210, 1400, ["node"])]
    up = {
        "name": "gitnexus",
        "pid": 210,
        "running": True,
        "busy": False,
        "in_flight": 0,
        "abandoned": 0,
        "calls": [],
        "sessions": 1,
    }
    _tick(_table(), _health(), restarts=restarts)  # the watch has run a while
    health = _health()
    health["upstreams"].append(up)
    st = _tick(_table(extra=extra), health, restarts=restarts, now=1060.0)
    assert restarts == []
    [ask] = st["asks"]
    assert ask["id"] == "shared:gitnexus"
    assert ask["actions"] == ["allow_helper", "keep_helper", "budget_helper"]
    assert "settles at about 1.4 GB, above its 1.0 GB allowance" in ask["reason"]
    # Still waiting for the answer a day on: never restarted by itself.
    st = _tick(_table(extra=extra), health, restarts=restarts, now=1000.0 + 86400)
    assert restarts == [] and [a["id"] for a in st["asks"]] == ["shared:gitnexus"]


def test_a_grow_back_counts_however_long_it_took():
    # A big server that refills slowly (5 h) still settles after two.
    restarts = []
    t = 1000.0
    _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)
    t += 5 * 3600
    _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)  # #1
    assert len(restarts) == 2
    t += 5 * 3600
    st = _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)  # #2
    assert len(restarts) == 2
    assert st["asks"][0]["actions"] == ["allow_helper", "keep_helper", "budget_helper"]


def test_automatic_restarts_are_capped_per_day_then_asked():
    with sw._store() as d:  # "Keep restarting it": only the daily cap stops it
        d["servers"]["shared:aws"]["decision"] = "keep"
    restarts = []
    t = 1000.0
    for n in range(1, sw.AUTO_MAX_PER_DAY + 1):
        st = _tick(_table(shared_mb=3000), _health(), restarts=restarts, now=t)
        assert len(restarts) == n
        t += sw._cooldown(n) + 1
    st = _tick(_table(shared_mb=3000), _health(), restarts=restarts, now=t)
    assert len(restarts) == sw.AUTO_MAX_PER_DAY
    [ask] = st["asks"]
    assert ask["actions"] == ["allow_helper", "keep_helper", "budget_helper"]


def test_switched_off_by_the_environment_the_ceilings_are_lifted_at_boot(
    monkeypatch,
):
    monkeypatch.setenv("MINDFLOCK_SELF_WATCH", "0")
    ran = []
    disk = lambda: [("mindflock-helper-aws-201.scope", "2147483648")]  # noqa: E731
    assert sw.lift_when_off(run=lambda a: ran.append(a) or 0, on_disk=disk) == 1
    assert ran == [sw.high_argv("mindflock-helper-aws-201.scope", sw.MEMORY_HIGH_OFF)]
    # On: nothing is touched.
    monkeypatch.setenv("MINDFLOCK_SELF_WATCH", "1")
    ran.clear()
    assert sw.lift_when_off(run=lambda a: ran.append(a) or 0, on_disk=disk) == 0
    assert ran == []
    # The server calls it when the loop is off.
    src = open(os.path.join(os.path.dirname(sw.__file__), "..", "server.py")).read()
    assert "_self_watch.lift_when_off" in src


def test_unreadable_settings_mean_measure_only(tmp_path, monkeypatch):
    bad = tmp_path / "settings.json"
    bad.write_text("{not json")
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(bad))
    restarts = []
    st = sw.tick(
        server_pid=SERVER,
        health=_health(),
        panes={"mindflock_a": [301]},
        total_mb=25_000,
        distress=False,
        scan=lambda: (_table(shared_mb=16_600), "fake"),
        restart_shared=lambda n, i: restarts.append(n) or {"ok": True},
        place=lambda argv: 0,
        reader=Reader(),
        scopes_on_disk=lambda: [],
        boot_quiet_s=0,
        created=lambda p: 0.0,
        now=1000.0,
    )
    assert restarts == [] and st["asks"] == []
    assert _by_id(st)["shared:aws"]["mb"] >= 16_600  # still measured
    assert "settings.json can't be read" in st["stopped"]
    assert any("settings.json can't be read" in x for x in sw.table_lines(st))


def test_a_corrupt_record_is_kept_aside_and_nothing_acts_until_answered():
    path = sw._store_path()
    with open(path, "w") as fh:
        fh.write('{"servers": {"shared:aws": {"decision": "allow", "bud')
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts)
    assert restarts == [] and st["asks"] == []
    assert "can't be read" in st["stopped"] and ".corrupt" in st["stopped"]
    with open(path) as fh:  # never overwritten by the watch
        assert fh.read().endswith('"bud')
    with open(path + ".corrupt") as fh:
        assert fh.read().endswith('"bud')
    # A person's answer starts the record afresh.
    assert sw.leave("shared:aws")[0] == 200
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, now=1060.0)
    assert st["stopped"] == ""
    assert sw.load_store()["servers"]["shared:aws"]["left_mb"] >= 16_600


def test_wrong_typed_fields_are_dropped_on_load_not_raised_every_tick():
    path = sw._store_path()
    with open(path, "w") as fh:
        json.dump(
            {
                "lease": {"pid": "me", "until": "soon"},
                "servers": {
                    "shared:aws": {
                        "seen_under": True,
                        "restarts": [{"at": "yesterday"}, "x"],
                        "budget_mb": "lots",
                    }
                },
                "asks": [{"id": 3}],
            },
            fh,
        )
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts)
    assert restarts == [("aws", True)] and st["stopped"] == ""


def test_a_failing_tick_is_logged_once_per_error_and_said(monkeypatch):
    import asyncio

    logged = []
    monkeypatch.setattr(mw, "_info", lambda fmt, *a: logged.append(fmt % a))

    async def boom():
        raise RuntimeError("the scan broke")

    async def fine():
        return None

    for _ in range(3):
        asyncio.run(sw._run_once(boom))
    assert [x for x in logged if "failed" in x] == [
        "self-watch: a tick failed: RuntimeError: the scan broke"
    ]
    assert sw.snapshot()["stopped"] == (
        "The memory watch stopped: RuntimeError: the scan broke"
    )
    asyncio.run(sw._run_once(fine))
    assert "stopped" not in sw.snapshot() or not sw.snapshot()["stopped"]


def test_an_allow_it_landing_mid_tick_calls_the_restart_off():
    restarts = []
    _tick(_table(shared_mb=1300), _health(), act=False)  # the person sees it

    def place(argv):
        # The person presses "Change the allowance" while the tick acts.
        t = threading.Thread(target=sw.set_budget, args=("shared:aws", 2048))
        t.start()
        t.join(3)
        assert not t.is_alive(), "the person's click waited on the tick"
        return 0

    _tick(_table(shared_mb=1300), _health(), restarts=restarts, place=place)
    assert restarts == []
    assert sw.load_store()["servers"]["shared:aws"]["budget_mb"] == 2048


def test_the_slow_restart_call_is_made_outside_the_records_lock():
    waited = []

    def probe():
        with sw._store():
            pass

    def restart_shared_probe():
        t = threading.Thread(target=probe, daemon=True)
        t.start()
        t.join(3)
        waited.append(t.is_alive())

    calls = []

    def restart(name, if_idle):
        restart_shared_probe()
        calls.append(name)
        return {"ok": True}

    sw.tick(
        server_pid=SERVER,
        health=_health(),
        panes={},
        total_mb=25_000,
        distress=False,
        on=True,
        overrides={},
        scan=lambda: (_table(shared_mb=16_600), "fake"),
        restart_shared=restart,
        place=lambda argv: 1,
        reader=Reader(),
        scopes_on_disk=lambda: [],
        boot_quiet_s=0,
        created=lambda p: 0.0,
        now=1000.0,
    )
    assert calls == ["aws"] and waited == [False]


def test_after_a_wake_from_sleep_nothing_acts_for_a_while():
    restarts = []
    q = sw.BOOT_QUIET_S
    t = 1000.0
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, quiet=q, now=t)
    t += q
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, quiet=q, now=t)
    assert len(restarts) == 1
    t += 3 * 3600  # the laptop slept: every wait has "passed"
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, quiet=q, now=t)
    assert len(restarts) == 1
    t += q
    _tick(_table(shared_mb=16_600), _health(), restarts=restarts, quiet=q, now=t)
    assert len(restarts) == 2


def test_a_restart_that_keeps_failing_backs_off_and_is_said():
    restarts = []
    fail = {"ok": False, "status": 502, "error": "the bridge did not answer"}
    t = 1000.0
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        restart_result=fail,
        now=t,
    )
    assert len(restarts) == 1 and st["notes"] == []
    # Not again the next minute: it waits longer each time.
    st = _tick(
        _table(shared_mb=16_600),
        _health(),
        restarts=restarts,
        restart_result=fail,
        now=t + 30,
    )
    assert len(restarts) == 1
    for wait in (61, 121 + 61):
        _tick(
            _table(shared_mb=16_600),
            _health(),
            restarts=restarts,
            restart_result=fail,
            now=t + wait,
        )
    assert len(restarts) == 3
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, act=False)
    assert st["notes"] == ["Couldn't restart aws: the bridge did not answer"]
    assert any("Couldn't restart aws" in x for x in sw.table_lines(st))


def test_a_server_busy_on_its_own_is_asked_about_not_restarted():
    # No call in flight, but its tree uses half a CPU (indexing): left alone.
    cpu = {202: 0}
    r = Reader(cpu=cpu)
    restarts = []
    t = 1000.0
    st = None
    for _ in range(sw.QUIET_SAMPLES + 1):
        st = _tick(
            _table(shared_mb=3000), _health(), restarts=restarts, reader=r, now=t
        )
        cpu[202] += int(30 * sw._CLK)  # 30 s of CPU a minute
        t += 60
    assert restarts == []
    [ask] = st["asks"]
    assert "busy on its own (50% of a CPU)" in ask["reason"]
    assert ask["actions"] == ["restart_helper", "leave_helper"]
    # Quiet again for a few minutes (the first look still sees the last busy
    # minute): then it is restarted.
    for _ in range(sw.QUIET_SAMPLES + 1):
        st = _tick(
            _table(shared_mb=3000), _health(), restarts=restarts, reader=r, now=t
        )
        t += 60
    assert restarts == [("aws", True)]


# --------------------------------------------------------------------------- #
# where a person sees it: the outbox row, the setting, the routes
# --------------------------------------------------------------------------- #
def test_an_ask_is_a_session_less_needs_you_row():
    from backend.web.core import outbox

    st = _tick(_table(shared_mb=2000), _health(busy=True))
    out = outbox.build([], [], {}, now=1000.0, today_start=0.0, helpers=st["asks"])
    [row] = out["groups"]["waiting"]
    assert row["kind"] == "helper_memory" and row["title"] == ""
    assert row["key"] == "helper::shared:aws"
    assert row["actions"] == ["restart_helper", "leave_helper"]
    assert row["helper"]["id"] == "shared:aws" and row["helper"]["mb"] == 2050
    # A run's view never carries it.
    assert (
        outbox.build(
            [], [], {}, now=1.0, today_start=0.0, group="r_x", helpers=st["asks"]
        )["groups"]["waiting"]
        == []
    )


def test_the_setting_round_trips_and_keeps_known_kinds_only():
    from backend.config.settings import GeneralSettings

    g = GeneralSettings.from_dict(
        {
            "self_watch": False,
            "self_watch_budgets_mb": {
                "shared": 2048,
                "bogus": 5,
                "server": -1,
                "voice": True,
            },
        }
    )
    assert g.self_watch is False and g.self_watch_budgets_mb == {"shared": 2048}
    d = g.to_dict()
    assert d["self_watch"] is False and d["self_watch_budgets_mb"] == {"shared": 2048}
    assert "self_watch" not in GeneralSettings.from_dict({}).to_dict()


def test_the_routes(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web.server import app

    _tick(_table(shared_mb=2000), _health(busy=True), now=time.time())
    monkeypatch.setattr(
        sw, "tick", lambda *a, **k: pytest.fail("a fresh reading needs no new tick")
    )
    got = []
    monkeypatch.setattr(
        sw,
        "_restart_shared",
        lambda name, if_idle: got.append((name, if_idle))
        or {"ok": True, "status": 200, "restarted": [201]},
    )
    c = TestClient(app)
    body = c.get("/api/self/memory").json()
    assert (
        body["components"][0]["id"] == "shared:aws"
        and "start" not in body["components"][0]
    )
    assert [a["id"] for a in body["asks"]] == ["shared:aws"]
    assert c.post("/api/self/leave/nope").status_code == 404
    assert c.post("/api/self/restart/pipeline").status_code == 409
    r = c.post("/api/self/restart/shared:aws")
    assert r.status_code == 200 and got == [("aws", False)]
    assert c.get("/api/self/memory").json()["asks"] == []
    assert c.post("/api/self/leave/shared:aws").json() == {"ok": True}
    assert c.post("/api/self/keep/pipeline").status_code == 404
    assert c.post("/api/self/budget/shared:aws", json={"mb": 3}).status_code == 400
    r = c.post("/api/self/budget/shared:aws", json={"mb": 2048})
    assert r.status_code == 200 and r.json()["budget_mb"] == 2048
    # Answered: no item waits, so there is no size to allow.
    assert c.post("/api/self/allow/shared:aws").status_code == 409


def test_a_stale_get_measures_and_never_restarts_or_caps(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web.server import app

    # An over-budget idle shared server is right there, and nothing would stop
    # an acting tick: the GET must still only measure.
    monkeypatch.setattr(
        sw._mw, "scan", lambda root=None: (_table(shared_mb=16_600), "fake")
    )
    monkeypatch.setattr(sw, "_health", _health)
    monkeypatch.setattr(sw, "ceiling_enabled", lambda: True)
    monkeypatch.setattr(
        sw, "_busctl", lambda argv: pytest.fail("a read placed a scope")
    )
    monkeypatch.setattr(
        sw, "_restart_shared", lambda n, i: pytest.fail("a read restarted a server")
    )
    sw._W.first_tick = -1e12  # long past boot
    body = TestClient(app).get("/api/self/memory").json()
    assert {c["id"]: c for c in body["components"]}["shared:aws"]["state"] == "over"
    assert body["asks"] == []


def test_only_the_owner_on_this_device_reaches_it():
    from fastapi.testclient import TestClient

    from backend.web.core import guests, remote
    from backend.web.server import app

    guest = {"id": "g1", "label": "pair", "sessions": ["x"]}
    for method, path in (
        ("GET", "/api/self/memory"),
        ("POST", "/api/self/restart/shared:aws"),
        ("POST", "/api/self/leave/shared:aws"),
        ("POST", "/api/self/allow/shared:aws"),
        ("POST", "/api/self/budget/shared:aws"),
    ):
        assert guests.path_allowed(method, path, guest) is False  # guest links
        assert remote._fwd_target(method, path) is None  # the device forwarder
    # What is about the owner's computer is never a guest's event.
    assert guests.event_allowed({"event": "system.helper_restarted"}, guest) is False
    assert guests.event_allowed({"event": "system.update_available"}, guest) is False
    assert guests.event_allowed({"event": "hello"}, guest) is True
    # Relayed by another MindFlock: refused, like every configure route.
    _tick(_table(shared_mb=2000), _health(busy=True), now=time.time())
    c = TestClient(app)
    for path in (
        "/api/self/restart/shared:aws",
        "/api/self/leave/shared:aws",
        "/api/self/allow/shared:aws",
        "/api/self/keep/shared:aws",
    ):
        assert c.post(path, headers={"X-MindFlock-Remote": "laptop"}).status_code == 403


def test_doctor_prints_the_same_table():
    import io

    from backend import cli

    st = _tick(_table(shared_mb=2000), _health(busy=True))
    buf = io.StringIO()
    cli._print_self_memory(out=buf, fetch=lambda: st)
    text = buf.getvalue()
    assert "MindFlock itself" in text
    assert (
        "! Shared server aws" in text
        and "holding 2.0 GB, over its 1.0 GB budget" in text
    )
    # No reading at all: nothing printed, nothing raised.
    buf = io.StringIO()
    cli._print_self_memory(out=buf, fetch=lambda: 1 / 0)
    assert buf.getvalue() == ""


# --------------------------------------------------------------------------- #
# the third review
# --------------------------------------------------------------------------- #
def _fake_status(tmp_path, per_pid):
    """A fake ``/proc`` holding only ``status`` files: ``{pid: {field: MB}}``."""
    proc = tmp_path / "proc"
    for pid, fields in per_pid.items():
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "status").write_text(
            "".join("%s:\t%d kB\n" % (k, v * 1024) for k, v in fields.items())
        )
    return sw._ProcReader(str(proc), cgroup_root=str(tmp_path / "no-cgroup"))


def test_files_a_server_maps_are_not_memory_it_holds(tmp_path):
    # An index server: 1.5 GB resident, 1.4 GB of it a file it mapped.
    r = _fake_status(
        tmp_path,
        {
            201: {"RssAnon": 50, "RssFile": 0, "RssShmem": 0, "VmSwap": 0},
            202: {"RssAnon": 100, "RssFile": 1400, "RssShmem": 0, "VmSwap": 0},
        },
    )
    restarts = []
    st = _tick(_table(shared_mb=1500), _health(), restarts=restarts, reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["rss_mb"] == 1550 and aws["mb"] == 150 and aws["state"] == "ok"
    assert aws["own"] is True and restarts == []


def test_own_memory_is_anon_plus_shmem_plus_swap_and_the_words_name_it(tmp_path):
    r = _fake_status(
        tmp_path,
        {
            201: {"RssAnon": 50, "RssFile": 0, "RssShmem": 0, "VmSwap": 0},
            202: {"RssAnon": 900, "RssFile": 400, "RssShmem": 300, "VmSwap": 500},
        },
    )
    st = _tick(_table(shared_mb=1600), _health(busy=True), reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["mb"] == 1750 and aws["state"] == "over"
    assert "holding 1.7 GB of its own memory, over its 1.0 GB budget" in aws["why"]
    assert "of its own memory" in st["asks"][0]["reason"]


def test_without_proc_the_unique_set_size_is_judged_near_the_budget(monkeypatch):
    # macOS / Windows: psutil's uss, read only near the budget.
    read = []

    class Info:
        def __init__(self, pid):
            read.append(pid)
            self.uss = {201: 40, 202: 160}.get(pid, 1) * 1024 * 1024

    fake = type(
        "psutil",
        (),
        {
            "Process": lambda pid: type(
                "P", (), {"memory_full_info": lambda s: Info(pid)}
            )()
        },
    )
    monkeypatch.setitem(sys.modules, "psutil", fake)
    restarts = []
    st = _tick(
        _table(shared_mb=1500), _health(), restarts=restarts, reader=sw._NullReader()
    )
    aws = _by_id(st)["shared:aws"]
    assert aws["mb"] == 200 and aws["state"] == "ok" and restarts == []
    read.clear()
    _tick(_table(shared_mb=80), _health(), reader=sw._NullReader(), now=1060.0)
    assert read == []  # far below its budget nothing walks its memory


def test_a_failing_read_says_the_watch_stopped_not_a_500(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import cli
    from backend.web.server import app

    def boom(**kw):
        raise RuntimeError("the process table vanished")

    monkeypatch.setattr(sw, "inventory", boom)
    r = TestClient(app).get("/api/self/memory")  # never measured: stale
    assert r.status_code == 200
    stopped = "The memory watch stopped: RuntimeError: the process table vanished"
    assert r.json()["stopped"] == stopped
    # The doctor's own look when no server answers says it too.
    st = cli._self_memory_here()
    assert st["stopped"] == stopped
    assert ("    " + stopped) in sw.table_lines(st)


def test_small_while_warming_up_is_not_seen_within_its_allowance():
    with sw._store() as d:
        d["servers"] = {}  # aws never seen
    restarts = []
    t0 = 1000.0
    born = lambda p: t0 - 60  # noqa: E731 — every process a minute old
    for i in range(5):  # small for its first minutes
        _tick(_table(), _health(), restarts=restarts, now=t0 + 60 * i, created=born)
    st = _tick(
        _table(shared_mb=1300), _health(), restarts=restarts, now=t0 + 700, created=born
    )
    assert restarts == []
    assert st["asks"][0]["actions"] == ["allow_helper", "keep_helper", "budget_helper"]


def test_small_for_a_moment_is_not_seen_within_its_allowance():
    with sw._store() as d:
        d["servers"] = {}
    restarts = []
    t = 1000.0
    for _ in range(10):  # ten minutes small, long past its grace
        _tick(_table(), _health(), restarts=restarts, now=t)
        t += 60
    st = _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)
    assert restarts == [] and st["asks"][0]["id"] == "shared:aws"
    # Held small for half an hour of samples: then past it is a runaway.
    with sw._store() as d:
        d["servers"] = {}
        d["asks"] = []
    for _ in range(31):
        _tick(_table(), _health(), restarts=restarts, now=t)
        t += 60
    assert sw.load_store()["servers"]["shared:aws"]["seen_under"] is True
    _tick(_table(shared_mb=1300), _health(), restarts=restarts, now=t)
    assert restarts == [("aws", True)]


def test_an_infinite_allowance_is_refused_like_nan():
    from fastapi.testclient import TestClient

    from backend.web.server import app

    _tick(_table(shared_mb=2000), _health(busy=True), now=time.time())
    assert sw.set_budget("shared:aws", float("inf"))[0] == 400
    assert sw.set_budget("shared:aws", float("nan"))[0] == 400
    r = TestClient(app).post(
        "/api/self/budget/shared:aws",
        content=b'{"mb": Infinity}',
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 400


def test_allow_it_needs_an_item_and_never_lowers_the_default():
    _tick(_table(shared_mb=30), _health())  # small, nothing asked
    code, body = sw.allow("shared:aws")
    assert code == 409 and "budget_mb" not in sw.load_store()["servers"]["shared:aws"]
    # A settled item about a 30 MB server: allowed at its kind's default, not
    # 30 MB × 1.25.
    with sw._store() as d:
        d["servers"]["shared:aws"].update(decision=None, settled_mb=30.0)
    default = _by_id(_tick(_table(shared_mb=30), _health(), now=1060.0))["shared:aws"][
        "budget_mb"
    ]
    code, body = sw.allow("shared:aws")
    assert code == 200 and body["budget_mb"] == default >= 1024


def _no_shared():
    return {"pid": 200, "features": list(FEATURES), "upstreams": []}


def test_with_no_shared_server_no_lease_no_write_and_no_ceiling_probe(monkeypatch):
    path = sw._store_path()
    before = open(path, "rb").read()
    probes = []
    monkeypatch.setattr(sw, "ceiling_enabled", lambda: probes.append(1) or True)
    for i in range(3):
        st = sw.tick(
            server_pid=SERVER,
            health=_no_shared(),
            panes={},
            total_mb=25_000,
            distress=False,
            on=True,
            overrides={},
            scan=lambda: (_table(), "fake"),
            reader=Reader(),
            boot_quiet_s=0,
            created=lambda p: 0.0,
            now=1000.0 + 60 * i,
        )
    assert not [c for c in st["components"] if c["kind"] == "shared"]
    assert probes == [] and open(path, "rb").read() == before
    assert "lease" not in sw.load_store()


def test_the_lease_is_renewed_every_few_minutes_not_every_tick():
    path = sw._store_path()
    _tick(_table(), _health(), now=1000.0)
    first = sw.load_store()["lease"]
    ino = os.stat(path).st_ino  # a write replaces the file
    for t in (1060.0, 1120.0, 1240.0):
        _tick(_table(), _health(), now=t)
        assert os.stat(path).st_ino == ino  # nothing to write
    assert sw.load_store()["lease"] == first
    _tick(_table(), _health(), now=1000.0 + sw.LEASE_RENEW_S + 1)
    assert sw.load_store()["lease"]["until"] > first["until"]


def test_work_in_short_lived_subprocesses_is_not_quiet():
    # Each minute a new child runs and exits: its CPU time leaves with it,
    # so the tree's ticks never advance.
    restarts = []
    r = Reader(cpu={})
    st = None
    for n in range(sw.QUIET_SAMPLES + 3):
        kid = [P(230 + n, 202, 5, ["sh", "-c", "index"])]
        st = _tick(
            _table(shared_mb=3000, extra=kid),
            _health(),
            restarts=restarts,
            reader=r,
            now=1000.0 + 60 * n,
        )
    assert restarts == []
    [ask] = st["asks"]
    assert ask["actions"] == ["restart_helper", "leave_helper"]
    assert "its processes keep starting and ending" in ask["reason"]
