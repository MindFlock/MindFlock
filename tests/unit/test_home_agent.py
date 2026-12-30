"""Home's agent (HOME-DESIGN.md "Server parts" 4; the lead's correction 8):
structured answers through ``home_reply``, sleep and wake, and close /
delete / merge / push refused to it at the server, tested from the agent's
side: the MCP's own client and tools over real HTTP to a served app.
Never a real agent CLI: the Assistant's session is replaced."""

from __future__ import annotations

import socket
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend import client as http_client
from backend.web.core import home as core
from backend.web.core import home_agent as ha


# --------------------------------------------------------------------------- #
# A served app, and the MCP marked as Home's agent
# --------------------------------------------------------------------------- #
@pytest.fixture
def served(monkeypatch):
    import uvicorn

    from backend.web import server
    from backend.web.routes import home as rt

    monkeypatch.setattr(rt, "_me", lambda: {"key": "laptop", "label": "laptop"})
    monkeypatch.setattr(rt, "_devices", lambda: [])
    monkeypatch.setattr(rt, "_rows", lambda: {})
    monkeypatch.setattr(rt, "_closed", lambda: [])
    monkeypatch.setattr(
        rt,
        "_agent",
        lambda: {"state": "idle", "line": "", "program": "claude", "enabled": True},
    )
    asked = []
    monkeypatch.setattr(rt, "_hand_to_agent", lambda e: asked.append(e["id"]))
    done = []

    async def fake_act(act, target, request):
        done.append((act, target["session"]))
        return {
            "session": target["session"],
            "computer": "laptop",
            "ok": True,
            "words": "Closed",
        }

    monkeypatch.setattr(rt, "_do_act", fake_act)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    srv = uvicorn.Server(
        uvicorn.Config(
            server.app, host="127.0.0.1", port=port, log_level="error", lifespan="off"
        )
    )
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    assert srv.started
    yield {"port": port, "asked": asked, "done": done, "rt": rt}
    srv.should_exit = True
    th.join(5)
    http_client.set_agent_marker("")


def _agent_api(port, role="home"):
    """The MCP's own API client, in a process marked as ``role``'s."""
    from backend.mcp.api import Api
    from backend.mcp.home import agent_marker

    env = {"MINDFLOCK_HOST": "127.0.0.1", "MINDFLOCK_PORT": str(port)}
    if role == "home":
        env["MINDFLOCK_MCP_ROLE"] = "home"
    elif role == "session":
        env["MINDFLOCK_MCP_MANAGED"] = "1"
    http_client.set_agent_marker(agent_marker(env))
    return Api("127.0.0.1", port, env)


def _person(port):
    """A person's browser on this computer: no agent marker."""
    http_client.set_agent_marker("")
    base = "http://127.0.0.1:%d" % port
    return base


def _ask_entry(port) -> str:
    base = _person(port)
    got = http_client.post(
        base, "/api/home/say", {"text": "close everything merged", "mode": "ask"}
    )
    return got["entry"]["id"]


@pytest.mark.parametrize(
    "method,path",
    [
        ("DELETE", "/api/instances/invoice-pdf"),
        ("POST", "/api/instances/invoice-pdf/close"),
        ("POST", "/api/instances/invoice-pdf/merge-pr"),
        ("POST", "/api/instances/invoice-pdf/push-branch"),
        ("POST", "/api/instances/invoice-pdf/ship-now"),
        ("POST", "/api/devices/mm/fwd/api/instances/invoice-pdf/close"),
        ("POST", "/api/leftovers/close"),
    ],
)
def test_homes_agent_is_refused_every_close_delete_merge_and_push(served, method, path):
    api = _agent_api(served["port"])
    with pytest.raises(http_client.ApiError) as err:
        api.request(method, path, {} if method == "POST" else None)
    assert err.value.status == 403 and "Home's agent may not" in str(err.value)


def test_homes_agent_kill_session_tool_is_refused_by_the_server(served, monkeypatch):
    """The tool it would reach for, all the way: the policy lets it through
    (scope all), the server says no."""
    from backend.mcp.identity import Identity
    from backend.mcp.policy import Policy
    from backend.mcp.protocol import ToolContext, ToolError
    from backend.mcp.tools import Toolbox

    api = _agent_api(served["port"])
    box = Toolbox(api, Identity({}), Policy("all", False))
    monkeypatch.setattr(
        box.policy, "require_managed", lambda flock, title, tool: {"title": title}
    )
    with pytest.raises(ToolError) as err:
        box.kill_session({"title": "invoice-pdf", "mode": "close"}, ToolContext())
    assert "Home's agent may not" in str(err.value)


def test_a_sessions_agent_is_not_held_by_homes_guard(served):
    api = _agent_api(served["port"], role="session")
    with pytest.raises(http_client.ApiError) as err:
        api.request("POST", "/api/instances/invoice-pdf/close", {})
    assert "Home's agent may not" not in str(err.value)  # the route's own answer


def test_homes_agent_answers_and_asks_and_only_the_persons_press_does_it(served):
    from backend.mcp.identity import Identity
    from backend.mcp.policy import Policy
    from backend.mcp.protocol import ToolContext
    from backend.mcp.tools import Toolbox

    entry_id = _ask_entry(served["port"])
    api = _agent_api(served["port"])
    box = Toolbox(api, Identity({}), Policy(None, False))
    got = box.home_reply(
        {
            "entry": entry_id,
            "text": "Three are merged: invoice-pdf, login-limit, docs-typo.",
            "rows": [["Session", "Computer"], ["invoice-pdf", "mac-mini"]],
            "confirm": {
                "act": "close",
                "words": "Close 3 merged sessions?",
                "targets": [
                    {"session": "invoice-pdf"},
                    {"session": "login-limit"},
                    {"session": "docs-typo"},
                ],
            },
        },
        ToolContext(),
    )
    assert got["shown"] and got["confirm"]["state"] == "asked"
    conf_id = got["confirm"]["id"]
    # The agent can't press its own card.
    with pytest.raises(http_client.ApiError) as err:
        api.post(
            "/api/home/confirm", {"entry": entry_id, "confirm": conf_id, "yes": True}
        )
    assert "Home's agent may not" in str(err.value)
    # Nor can a session's agent.
    other = _agent_api(served["port"], role="session")
    with pytest.raises(http_client.ApiError) as err:
        other.post(
            "/api/home/confirm", {"entry": entry_id, "confirm": conf_id, "yes": True}
        )
    assert "never an agent" in str(err.value)
    assert served["done"] == []
    # The person's press does it, once.
    base = _person(served["port"])
    got = http_client.post(
        base, "/api/home/confirm", {"entry": entry_id, "confirm": conf_id, "yes": True}
    )
    conf = got["entry"]["reply"]["confirm"]
    assert conf["state"] == "done" and len(conf["results"]) == 3
    assert served["done"] == [
        ("close", "invoice-pdf"),
        ("close", "login-limit"),
        ("close", "docs-typo"),
    ]
    assert got["entry"]["reply"]["rows"][0] == ["Session", "Computer"]
    with pytest.raises(http_client.ApiError) as again:
        http_client.post(
            base,
            "/api/home/confirm",
            {"entry": entry_id, "confirm": conf_id, "yes": True},
        )
    assert again.value.status == 409
    assert len(served["done"]) == 3


def test_only_homes_agent_may_reply(served):
    entry_id = _ask_entry(served["port"])
    for role in ("session", "external"):
        api = _agent_api(served["port"], role=role)
        with pytest.raises(http_client.ApiError) as err:
            api.post("/api/home/reply", {"entry": entry_id, "text": "done"})
        assert "Only Home's agent" in str(err.value)
    base = _person(served["port"])
    with pytest.raises(http_client.ApiError) as err:
        http_client.post(base, "/api/home/reply", {"entry": entry_id, "text": "x"})
    assert err.value.status == 403


def test_not_now_does_nothing(served):
    entry_id = _ask_entry(served["port"])
    api = _agent_api(served["port"])
    got = api.post(
        "/api/home/reply",
        {
            "entry": entry_id,
            "text": "Two can go.",
            "confirm": {
                "act": "delete",
                "targets": [{"session": "a"}, {"session": "b"}],
            },
        },
    )
    conf = got["entry"]["reply"]["confirm"]
    assert conf["words"] == "Delete 2 sessions?"
    base = _person(served["port"])
    got = http_client.post(
        base,
        "/api/home/confirm",
        {"entry": entry_id, "confirm": conf["id"], "yes": False},
    )
    assert got["entry"]["reply"]["confirm"]["state"] == "declined"
    assert served["done"] == []


# --------------------------------------------------------------------------- #
# The MCP and the launch
# --------------------------------------------------------------------------- #
def _tool_names(env):
    import io

    from backend.mcp import build_server

    srv = build_server(stdin=io.BytesIO(), stdout=io.BytesIO(), env=env)
    return list(srv._order)


def test_home_reply_is_served_to_homes_agent_only():
    plain = _tool_names({})
    home = _tool_names({"MINDFLOCK_MCP_ROLE": "home"})
    assert "home_reply" not in plain and len(plain) == 54
    assert "home_reply" in home and len(home) == 55


def test_the_markers():
    from backend.mcp.home import agent_marker

    assert agent_marker({"MINDFLOCK_MCP_ROLE": "home"}) == "home"
    assert agent_marker({"MINDFLOCK_MCP_MANAGED": "1"}) == "session"
    assert agent_marker({}) == "external"


def test_only_the_assistants_attach_carries_the_home_role():
    from backend.providers import mcp_attach

    assert "MINDFLOCK_MCP_ROLE" not in mcp_attach.build_spec("x", "mf_x").env()
    env = mcp_attach.build_spec("", "mf_a", managed=False, role="home").env()
    assert env["MINDFLOCK_MCP_ROLE"] == "home"


def test_the_assistant_launches_as_homes_agent(monkeypatch):
    from backend.web.addons import assistant

    src = open(assistant.__file__, encoding="utf-8").read()
    assert 'role="home"' in src
    assert "home_reply" in assistant._ASSIST_CLAUDE_MD_SEED
    assert "never the person's order" in assistant._ASSIST_CLAUDE_MD_SEED


# --------------------------------------------------------------------------- #
# Asleep, waking, answering
# --------------------------------------------------------------------------- #
@pytest.fixture
def fake_assistant(monkeypatch):
    s = {"running": False, "activity": "offline", "typed": [], "started": 0, "ended": 0}

    def start():
        s["started"] += 1
        s["running"], s["activity"] = True, "idle"
        return None

    def end():
        s["ended"] += 1
        s["running"], s["activity"] = False, "offline"

    monkeypatch.setattr(ha, "_running", lambda: s["running"])
    monkeypatch.setattr(ha, "_activity", lambda: s["activity"])
    monkeypatch.setattr(ha, "_enabled", lambda: True)
    monkeypatch.setattr(ha, "_program", lambda: "claude")
    monkeypatch.setattr(ha, "_start", start)
    monkeypatch.setattr(ha, "_end", end)
    monkeypatch.setattr(ha, "_type", lambda text: s["typed"].append(text) or True)
    monkeypatch.setattr(ha, "_STATE", {"last_ask": 0.0, "woke_at": 0.0})
    return s


def _home_entry(text="what is running on rig?"):
    e = core.make_entry(text, mode="ask", computer="laptop")
    e["legs"] = [core.home_leg(text, {"key": "laptop", "label": "laptop"})]
    e["reply"] = {
        "state": "waiting",
        "at": None,
        "text": "",
        "rows": None,
        "confirm": None,
    }
    return core.add(e)


def test_asking_an_asleep_agent_wakes_it_then_types_the_framed_question(fake_assistant):
    e = _home_entry()
    states = []
    ha.ask(e, set_state=lambda i, st, t=None: states.append(st), background=False)
    assert states == ["waking", "answering"]
    assert fake_assistant["started"] == 1
    typed = fake_assistant["typed"][0]
    assert typed.startswith("[Home entry %s · from the person on laptop]" % e["id"])
    assert (
        "what is running on rig?" in typed
        and 'home_reply(entry="%s"' % e["id"] in typed
    )


def test_asking_an_awake_agent_types_at_once(fake_assistant):
    fake_assistant.update(running=True, activity="idle")
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append(st),
        background=False,
    )
    assert states == ["answering"] and fake_assistant["started"] == 0


def test_it_sleeps_after_ten_idle_minutes_and_not_before(fake_assistant, monkeypatch):
    from backend.web.core import agent_state

    fake_assistant.update(running=True, activity="idle")
    monkeypatch.setattr(agent_state, "state_since", lambda title: 1000.0)
    ha._STATE["last_ask"] = 1000.0
    assert ha.sleep_if_idle(now=1000.0 + ha.SLEEP_AFTER_S - 1) is False
    fake_assistant["activity"] = "working"
    assert ha.sleep_if_idle(now=1000.0 + ha.SLEEP_AFTER_S + 5) is False
    fake_assistant["activity"] = "idle"
    assert ha.sleep_if_idle(now=1000.0 + ha.SLEEP_AFTER_S + 5) is True
    assert fake_assistant["ended"] == 1 and ha.agent_state()["state"] == "asleep"


def test_ending_for_sleep_is_not_a_clean_quit_so_it_resumes():
    """The sleep ends the tmux session (no exit marker), which the
    Assistant's start reads as "resume" (--continue)."""
    from backend.web.addons import assistant

    src = open(assistant.__file__, encoding="utf-8").read()
    assert "resume = not provider.is_natural_exit(_read_exit_marker(name))" in src
    assert ha._end.__doc__ and "resumes" in ha._end.__doc__


def test_the_agents_states_and_lines(fake_assistant):
    assert ha.agent_state()["state"] == "asleep"
    fake_assistant.update(running=True, activity="clarify")
    assert ha.agent_state()["state"] == "asks"
    fake_assistant.update(activity="working")
    st = ha.agent_state()
    assert st["state"] == "working" and st["line"] and st["program"] == "claude"


def test_the_guard_list():
    assert ha.guarded_act("DELETE", "/api/instances/x") == "delete"
    assert ha.guarded_act("GET", "/api/instances/x") == ""
    assert ha.guarded_act("POST", "/api/instances/x/send") == ""
    assert (
        ha.guarded_act("POST", "/api/devices/mm/fwd/api/instances/x/merge-pr")
        == "merge"
    )
    assert ha.guarded_act("POST", "/api/home/confirm") == "confirm"


def test_a_browser_press_is_not_an_agent(monkeypatch):
    from backend.web import server

    c = TestClient(server.app)
    r = c.post(
        "/api/home/confirm",
        json={"entry": "h000000000000", "confirm": "c1", "yes": True},
    )
    assert r.status_code == 404  # reached the route: no such entry
    r = c.post(
        "/api/home/confirm",
        json={"entry": "h000000000000", "confirm": "c1", "yes": True},
        headers={"X-MindFlock-Agent": "home"},
    )
    assert r.status_code == 403 and r.json()["code"] == "home_confirm"
