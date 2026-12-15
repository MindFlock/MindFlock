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
    with sw._store() as d:  # a machine where the watch has run before
        d.clear()
        d["adopted"] = 1.0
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
    """A fake ``/proc``: swap and PSS per pid (kB), the scope a pid is in."""

    def __init__(self, swap=None, pss=None, scope=None):
        self.swap, self.pss, self.scopes = swap or {}, pss or {}, scope or {}
        self.pss_reads = []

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


def test_in_its_scope_a_server_is_judged_on_the_scopes_own_count():
    scope = {"unit": "mindflock-helper-aws-201.scope", "mb": 3000.0, "high_events": 4}
    r = Reader(scope={201: scope})
    st = _tick(_table(), _health(busy=True), reader=r)
    aws = _by_id(st)["shared:aws"]
    assert aws["mb"] == 3000 and aws["scope"] == scope["unit"] and not aws["throttled"]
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


def test_a_bridge_too_old_to_restart_is_never_asked_to():
    restarts = []
    old = ("restart", "abandoned", "client")  # no control token: not on our word
    st = _tick(_table(shared_mb=16_600), _health(features=old), restarts=restarts)
    assert restarts == []
    assert _by_id(st)["shared:aws"]["restartable"] is False
    [ask] = st["asks"]
    assert ask["actions"] == ["leave_helper"]
    assert "a call is running" not in ask["reason"]  # it is idle
    assert "started by an older MindFlock" in ask["reason"]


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
    pid = _balloon(live.port, sid, 2, 120)
    st = _live_tick()
    comp = {c["id"]: c for c in st["components"]}["shared:balloon"]
    assert comp["pid"] == pid and comp["rss_mb"] >= 100 and comp["mb"] >= 100
    assert said and said[0]["action"] == "restarted" and said[0]["auto"] is True
    assert "Restarted the balloon shared server" in said[0]["detail"]
    # The bridge stopped it; the session's next call starts a fresh, small one.
    assert not [u for u in live.hub.status()["upstreams"] if u["running"]]
    assert _balloon(live.port, sid, 3, 1) != pid


def test_a_ballooning_shared_server_mid_call_is_left_running_and_asked_about(live):
    sid = _open(live.port)
    pid = _balloon(live.port, sid, 2, 120)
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
    assert c.post("/api/self/allow/shared:aws").status_code == 200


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
    # The "restarted" notice names the owner's servers: never a guest's event.
    assert guests.event_allowed({"event": "system.helper_restarted"}, guest) is False
    assert guests.event_allowed({"event": "system.update_available"}, guest) is True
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
