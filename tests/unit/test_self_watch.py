"""MindFlock watches its own memory (:mod:`backend.web.core.self_watch`).

Two halves. Pure: a fake process table and a fake bridge ``/health`` pin the
inventory (what each child of MindFlock is), the budgets per kind, growth,
and the decisions — an idle runaway shared server is restarted by itself, one
with a call in flight asks the person, the web server is only ever asked
about, a server that keeps growing back is left to the person, "Leave it"
holds, the ceiling scope goes in its own slice. End to end: a real bridge on
127.0.0.1 serving a fake shared server that balloons on request, read through
the real ``/proc`` and ``mcp_share``'s HTTP calls, flagged and restarted.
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


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    sw._reset_for_tests()
    monkeypatch.setattr(sw, "_announce", lambda event: None)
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


def _health(busy=False, calls=(), features=("restart", "abandoned", "client"), **up):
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
):
    calls = restarts if restarts is not None else []

    def restart_shared(name, if_idle):
        calls.append((name, if_idle))
        return {"ok": True, "status": 200, "restarted": [201]}

    return sw.tick(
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
    assert (
        comps["shared:aws"]["pids"] == [201, 202]
        and comps["shared:aws"]["rss_mb"] == 130
    )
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
    mbs = [c["rss_mb"] for c in st["components"]]
    assert mbs == sorted(mbs, reverse=True)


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
    assert "a call is still running, so MindFlock left it alone" in ask["reason"]
    assert "infra-fix's get_file has been running for 9 min" in ask["reason"]
    assert ask["cause"] is False


def test_in_real_distress_the_biggest_one_is_named_as_why_work_waits():
    st = _tick(_table(shared_mb=16_600), _health(busy=True), distress=True)
    [ask] = st["asks"]
    assert ask["cause"] is True
    assert "it is why new sessions are waiting" in ask["reason"]


def test_a_bridge_that_says_busy_after_all_turns_the_restart_into_an_ask():
    def restart_shared(name, if_idle):
        return {"ok": False, "status": 409, "busy": [201]}

    st = sw.tick(
        server_pid=SERVER,
        health=_health(),
        panes={},
        total_mb=25_000,
        distress=False,
        on=True,
        overrides={},
        scan=lambda: (_table(shared_mb=16_600), "fake"),
        restart_shared=restart_shared,
        place=lambda argv: 1,
        now=1000.0,
    )
    assert [a["id"] for a in st["asks"]] == ["shared:aws"]


def test_with_the_switch_off_it_reports_but_restarts_nothing():
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, on=False)
    assert restarts == []
    assert _by_id(st)["shared:aws"]["state"] == "over"
    assert st["on"] is False


def test_a_bridge_too_old_to_restart_is_never_asked_to():
    restarts = []
    st = _tick(_table(shared_mb=16_600), _health(features=()), restarts=restarts)
    assert restarts == []
    assert _by_id(st)["shared:aws"]["restartable"] is False
    assert st["asks"][0]["actions"] == ["leave_helper"]


def test_one_that_keeps_growing_back_is_left_to_the_person():
    restarts = []
    now = 1000.0
    for _ in range(sw.AUTO_MAX_PER_HOUR):
        _tick(_table(shared_mb=16_600), _health(), restarts=restarts, now=now)
        now += sw.AUTO_COOLDOWN_S + 1
    assert len(restarts) == sw.AUTO_MAX_PER_HOUR
    st = _tick(_table(shared_mb=16_600), _health(), restarts=restarts, now=now)
    assert len(restarts) == sw.AUTO_MAX_PER_HOUR  # no fourth
    [ask] = st["asks"]
    assert "keeps growing back" in ask["reason"]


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


def test_leave_it_holds_until_it_grows_by_half_again():
    st = _tick(_table(shared_mb=2000), _health(busy=True))
    assert st["asks"]
    assert sw.leave("shared:aws")[0] == 200
    assert _tick(_table(shared_mb=2500), _health(busy=True))["asks"] == []
    assert _tick(_table(shared_mb=3100), _health(busy=True))["asks"]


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


def test_the_ceiling_is_a_soft_scope_in_its_own_slice_once_per_process():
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
    assert argv[argv.index("MemoryHigh") + 2] == str(1024 * 1024 * 1024)
    assert "MemoryMax" not in argv  # soft only
    assert argv[argv.index("PIDs") + 2 : argv.index("PIDs") + 5] == ["2", "201", "202"]
    assert _by_id(st)["shared:aws"]["ceiling_mb"] == 1024


def test_the_doctor_table_reads_plainly():
    st = _tick(_table(shared_mb=2000), _health(busy=True))
    lines = sw.table_lines(st)
    assert lines[0].lstrip().startswith("! Shared server aws")
    assert "holding 2.0 GB, over its 1.0 GB budget" in lines[0]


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
    srv = bridge.make_server(hub, "tkn")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    # mcp_share finds this bridge as it finds the real one: bridge.json.
    state = tmp_path / "share"
    state.mkdir()
    (state / "bridge.json").write_text(
        json.dumps({"pid": os.getpid(), "port": port, "token": "tkn"})
    )
    monkeypatch.setattr(mcp_share, "state_dir", lambda: str(state))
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
    return sw.tick(
        server_pid=-1,
        panes={},
        total_mb=25_000,
        distress=False,
        on=True,
        overrides={"shared": 60},  # the balloon idles at ~10 MB
        place=lambda argv: 1,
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
    assert comp["pid"] == pid and comp["rss_mb"] >= 100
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
