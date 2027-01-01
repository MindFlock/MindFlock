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
    # An install that already started something (the first-start line is
    # not due), unless a test says otherwise.
    from backend.web.core import first_start as _fs

    monkeypatch.setattr(_fs, "due", lambda: False)
    # Never the real agent's screen: its input box as the test draws it.
    s["box"] = "ready"
    monkeypatch.setattr(ha, "_box", lambda: s["box"])
    s["looks"] = 0

    def _looked():
        s["looks"] += 1
        return s["box"]

    monkeypatch.setattr(ha, "_box", _looked)
    monkeypatch.setattr(ha, "_SCREEN", {"at": 0.0, "busy_since": 0.0})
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


def _boxes(fake_assistant, monkeypatch, seq):
    """The agent's input box, one value per look (the last one stays); each
    look recorded with what was typed by then."""
    looks = []
    it = iter(seq)
    last = {"v": seq[-1]}

    def box():
        last["v"] = next(it, last["v"])
        looks.append((last["v"], len(fake_assistant["typed"])))
        return last["v"]

    monkeypatch.setattr(ha, "_box", box)
    monkeypatch.setattr(ha, "READY_POLL_S", 0.001)
    return looks


def test_woken_the_question_waits_for_the_cli_to_draw_its_prompt(
    fake_assistant, monkeypatch
):
    """The owner, 22:37: its state read idle before the CLI drew its prompt
    and the question typed then was lost. Now nothing is typed until the
    box is drawn."""
    looks = _boxes(fake_assistant, monkeypatch, ["busy", "busy", "busy", "ready"])
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append(st),
        background=False,
    )
    assert states == ["waking", "answering"]
    assert looks == [("busy", 0), ("busy", 0), ("busy", 0), ("ready", 0)]
    assert len(fake_assistant["typed"]) == 1


def test_a_box_no_sign_can_see_is_typed_at_the_wake_limit_not_dropped(
    fake_assistant, monkeypatch
):
    seq = iter(["offline"] * 5)
    monkeypatch.setattr(ha, "_activity", lambda: next(seq, "offline"))
    looks = _boxes(fake_assistant, monkeypatch, ["unknown"])
    monkeypatch.setattr(ha, "WAKE_WAIT_S", 0.05)
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append(st),
        background=False,
    )
    assert states == ["waking", "answering"] and len(fake_assistant["typed"]) == 1
    # Still offline: its screen is looked at once, at the limit, before typing.
    assert looks == [("unknown", 0)]


def test_never_at_its_prompt_nothing_is_typed_and_it_says_what_to_do(
    fake_assistant, monkeypatch
):
    """Its CLI at a sign-in menu (2026-12-29 in a scratch copy): the
    question plus Enter picked the menu's first row. Now nothing is typed."""
    _boxes(fake_assistant, monkeypatch, ["busy"])
    monkeypatch.setattr(ha, "WAKE_WAIT_S", 0.05)
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append((st, t)),
        background=False,
    )
    assert fake_assistant["typed"] == []
    assert states == [("waking", None), ("failed", ha.NOT_AT_PROMPT)]
    assert ha.NOT_AT_PROMPT.endswith("Open Home's agent, then ask again.")


def test_a_persons_words_in_its_box_are_never_typed_into_until_the_limit(
    fake_assistant, monkeypatch
):
    fake_assistant.update(running=True, activity="idle")
    looks = _boxes(fake_assistant, monkeypatch, ["draft", "draft", "ready"])
    ha.ask(_home_entry(), set_state=lambda i, st, t=None: None, background=False)
    assert [b for b, _t in looks] == ["draft", "draft", "ready"]
    assert len(fake_assistant["typed"]) == 1


def test_awake_but_redrawing_waits_briefly_for_its_box(fake_assistant, monkeypatch):
    fake_assistant.update(running=True, activity="idle")
    looks = _boxes(fake_assistant, monkeypatch, ["busy", "busy", "busy", "ready"])
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append(st),
        background=False,
    )
    assert states == ["answering"] and len(fake_assistant["typed"]) == 1
    assert [b for b, _t in looks] == ["busy", "busy", "busy", "ready"]


def test_awake_and_never_at_its_prompt_nothing_is_typed(fake_assistant, monkeypatch):
    fake_assistant.update(running=True, activity="idle")
    _boxes(fake_assistant, monkeypatch, ["busy"])
    monkeypatch.setattr(ha, "READY_WAIT_AWAKE_S", 0.05)
    states = []
    ha.ask(
        _home_entry(),
        set_state=lambda i, st, t=None: states.append(st),
        background=False,
    )
    assert states == ["failed"] and fake_assistant["typed"] == []


def test_still_starting_its_state_offline_the_question_waits(
    fake_assistant, monkeypatch
):
    looks = _boxes(fake_assistant, monkeypatch, ["ready"])
    seq = iter(["offline", "offline", "idle"])
    monkeypatch.setattr(ha, "_activity", lambda: next(seq, "idle"))
    ha.ask(_home_entry(), set_state=lambda i, st, t=None: None, background=False)
    assert len(fake_assistant["typed"]) == 1 and len(looks) == 1


@pytest.mark.parametrize(
    "pattern,reads,draft,holds,screen,want",
    [
        ("^> ?$", False, None, None, "> ", "ready"),
        ("^> ?$", False, None, None, "starting…", "busy"),
        ("", True, None, None, "starting…", "busy"),
        ("", True, False, None, "box", "ready"),
        ("", True, True, None, "box", "draft"),
        ("", True, None, True, "box", "holds"),
        ("", False, None, None, "anything", "unknown"),
        ("", True, False, None, None, "unknown"),  # no screen: no evidence
    ],
)
def test_the_input_box_by_the_providers_own_signs(
    monkeypatch, pattern, reads, draft, holds, screen, want
):
    from backend import providers
    from backend.web.core import agent_io, send_outcome

    class P:
        def input_holds(self, s, t):
            return holds

        def reads_input_box(self):
            return reads

        def input_draft(self, a):
            return draft

    monkeypatch.setattr(providers, "resolve", lambda prog: P())
    monkeypatch.setattr(send_outcome, "ready_pattern_of", lambda p: pattern)
    monkeypatch.setattr(ha, "_program", lambda: "claude")
    monkeypatch.setattr(
        agent_io,
        "capture_screen",
        lambda name, colors=False, back=0: (screen, None if screen else "gone"),
    )
    assert ha.input_box("[Home entry h1]" if holds else "") == want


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


def test_before_it_ever_ran_it_is_not_called_asleep(fake_assistant, monkeypatch):
    """The desktop walk: a new install's Home said "Asleep · wakes on your
    next message" before anything had ever run. Until the first start is
    done or Home wakes it, the line says when it starts."""
    from backend.web.core import first_start as fs

    monkeypatch.setattr(fs, "due", lambda: True)
    st = ha.agent_state()
    assert (st["state"], st["line"]) == ("asleep", "Starts when you ask it something")
    # Woken once (then asleep again): asleep, in the usual words.
    ha._STATE["woke_at"] = 1000.0
    assert ha.agent_state()["line"] == ha.LINES["asleep"]
    # Something was started on this install: the usual words too.
    ha._STATE["woke_at"] = 0.0
    monkeypatch.setattr(fs, "due", lambda: False)
    assert ha.agent_state()["line"] == ha.LINES["asleep"]


def test_idle_at_a_screen_of_its_own_is_never_ready(fake_assistant, monkeypatch):
    """The real agent at its first-run theme picker read "idle", and the
    header said "Ready". With no input box for 3 s by its provider's own
    sign, the header says it sits at a screen of its own (state asks, so
    Home's thread treats it as waiting on the person)."""
    clock = {"t": 1000.0}
    monkeypatch.setattr(ha.time, "time", lambda: clock["t"])
    fake_assistant.update(running=True, activity="idle", box="busy")
    st = ha.agent_state()
    assert (st["state"], st["line"], st["screen"]) == ("idle", "Ready", False)
    clock["t"] += 2.0
    assert ha.agent_state()["state"] == "idle"  # 2 s: a redraw, maybe
    clock["t"] += 2.0
    st = ha.agent_state()
    assert st["state"] == "asks" and st["screen"] is True
    assert st["line"] == ha.SCREEN_LINE
    assert "screen of its own" in st["line"] and "Ready" not in st["line"]
    # Its box back: Ready again on the next look.
    fake_assistant["box"] = "ready"
    clock["t"] += 2.0
    st = ha.agent_state()
    assert (st["state"], st["line"], st["screen"]) == ("idle", "Ready", False)


def test_the_screen_is_read_at_most_every_2_s_and_only_while_idle(
    fake_assistant, monkeypatch
):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ha.time, "time", lambda: clock["t"])
    fake_assistant.update(running=True, activity="working", box="busy")
    for _ in range(5):
        assert ha.agent_state()["state"] == "working"
    assert fake_assistant["looks"] == 0  # working: no capture at all
    fake_assistant["activity"] = "idle"
    for _ in range(5):
        ha.agent_state()
    assert fake_assistant["looks"] == 1  # one capture per 2 s, not per call
    clock["t"] += 2.0
    ha.agent_state()
    assert fake_assistant["looks"] == 2


def test_a_box_no_sign_can_read_and_a_draft_are_not_a_screen(
    fake_assistant, monkeypatch
):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ha.time, "time", lambda: clock["t"])
    for box in ("unknown", "draft", "holds", "ready"):
        fake_assistant.update(running=True, activity="idle", box=box)
        for _ in range(4):
            assert ha.agent_state()["state"] == "idle", box
            clock["t"] += 2.0


def test_a_brief_screen_while_waking_then_working_starts_over(
    fake_assistant, monkeypatch
):
    """busy, then working, then busy again: the 3 s count starts again."""
    clock = {"t": 1000.0}
    monkeypatch.setattr(ha.time, "time", lambda: clock["t"])
    fake_assistant.update(running=True, activity="idle", box="busy")
    ha.agent_state()
    clock["t"] += 2.0
    fake_assistant["activity"] = "working"
    ha.agent_state()
    clock["t"] += 2.0
    fake_assistant["activity"] = "idle"
    assert ha.agent_state()["state"] == "idle"
    clock["t"] += 3.0
    assert ha.agent_state()["state"] == "asks"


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


# The ready gate against Claude Code's own box reader, on its screens: never
# typed into its folder-trust or sign-in screen (typed there, the question
# was lost, or it picked a menu row).
_RULE = "\x1b[38;5;245m" + "─" * 40 + "\x1b[39m"


def _claude_box(line: str) -> str:
    return "\n".join(["● Done.", _RULE, line, _RULE, "  ? for shortcuts"])


_SIGN_IN = "\n".join(
    [
        " Welcome to Claude Code v2.1.358",
        " Select login method:",
        " ❯ 1. Claude account with subscription · Individual, Team, or Enterprise",
        "   2. Anthropic Console account · API usage billing",
    ]
)


def _dialog(name: str) -> str:
    from pathlib import Path

    return (Path(__file__).parent / "data" / "dialogs" / name).read_text()


@pytest.mark.parametrize(
    "screen,text,want",
    [
        (_claude_box("\x1b[38;5;240m❯\xa0\x1b[39m"), "", "ready"),
        (_claude_box("\x1b[39m❯\xa0\x1b[38;5;240mrun the tests\x1b[39m"), "", "ready"),
        (_claude_box("\x1b[39m❯\xa0half a thought"), "", "draft"),
        (
            _claude_box("\x1b[39m❯\xa0[Pasted text #1 +3 lines]"),
            "[Home entry h1 · from…]\nhi",
            "holds",
        ),
        (_dialog("claude_trust_folder_2_1_358.screen.txt"), "", "busy"),
        (_SIGN_IN, "", "busy"),
    ],
)
def test_the_input_box_on_claude_codes_own_screens(monkeypatch, screen, text, want):
    from backend.web.core import agent_io

    monkeypatch.setattr(ha, "_program", lambda: "claude")
    monkeypatch.setattr(
        agent_io, "capture_screen", lambda name, colors=False, back=0: (screen, None)
    )
    assert ha.input_box(text) == want
