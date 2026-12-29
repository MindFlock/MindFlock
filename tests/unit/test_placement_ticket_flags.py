"""An Incoming ticket's effort level and launch flags travel with its start
to another computer through a strict allow-list, or the ticket stays here
and says why (core.placement_flags; core.placement_apply "carried_launch").

Pinned here:
* the allow-list itself, as a hostile table: only flags the provider's own
  data names (model, effort) with a value of a plain shape travel; anything
  unknown keeps the ticket here, and the reason names the FLAG, never its
  value; permission-lowering flags are never carried (the receiving
  computer's own default launch flags decide);
* the sender: the rung (not flags) and the checked flags ride their own key
  (``carried_launch``), the program goes bare, the prompt is NOT decorated
  here; a computer whose report does not list ``launch`` is skipped with a
  reason, while a ticket with neither still goes to it;
* the receiver re-checks with the same function and refuses (4xx: the sender
  starts it at home), then translates the rung for its own CLI once;
* the pipeline sends its effort, and a start here keeps the Settings
  default flags beside the effort flag.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from backend.providers import effort as E
from backend.web.core import flights as F
from backend.web.core import placement_apply as A
from backend.web.core import placement_flags as PF


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(tmp_path / "u.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_REQUESTS_FILE", str(tmp_path / "r.json"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    from backend.web.core import placement_log as L

    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(A, "_local_exists", lambda t: False)
    # The receiver resolves an empty program to its own default: pinned.
    monkeypatch.setattr(A, "_receiver_program", lambda: "claude")
    A._TICKET_LOCKS.clear()
    yield


UNKNOWN = "which may hold something only this computer has"


# --------------------------------------------------------------------------- #
# The allow-list: a hostile table
# --------------------------------------------------------------------------- #
GOES = [
    ("claude", ["--model", "opus"], ("--model", "opus")),
    ("claude", ["--model", "claude-opus-4-1"], ("--model", "claude-opus-4-1")),
    ("claude", ["--model", "sonnet[1m]"], ("--model", "sonnet[1m]")),
    ("claude", ["--effort", "high"], ("--effort", "high")),
    ("claude", ["--effort", "ultracode"], ("--effort", "ultracode")),
    (
        "claude",
        ["--model", "opus", "--effort", "max"],
        ("--model", "opus", "--effort", "max"),
    ),
    ("codex", ["-m", "gpt-5"], ("-m", "gpt-5")),
    (
        "codex",
        ["-c", "model_reasoning_effort=high"],
        ("-c", "model_reasoning_effort=high"),
    ),
    ("gemini", ["--model", "gemini-2.5-pro"], ("--model", "gemini-2.5-pro")),
    ("copilot", ["--reasoning-effort", "low"], ("--reasoning-effort", "low")),
    ("claude", [], ()),
]


@pytest.mark.parametrize("agent,argv,flags", GOES)
def test_named_flags_with_plain_values_travel(agent, argv, flags):
    assert PF.check(agent, argv) == (flags, "")


#: Permission-lowering flags: never carried, and they keep nothing here (the
#: receiving computer applies its own default launch flags to the create).
DROPPED = [
    ("claude", ["--dangerously-skip-permissions"], ()),
    (
        "claude",
        ["--model", "opus", "--dangerously-skip-permissions"],
        ("--model", "opus"),
    ),
    ("codex", ["--dangerously-bypass-approvals-and-sandbox"], ()),
    ("gemini", ["--approval-mode", "yolo"], ()),
    ("devin", ["--permission-mode", "bypass"], ()),
    ("copilot", ["--yolo"], ()),
    ("mytool", ["--yolo"], ()),
    ("mytool", ["--skip-permissions"], ()),
]


@pytest.mark.parametrize("agent,argv,flags", DROPPED)
def test_permission_lowering_flags_are_never_carried(agent, argv, flags):
    assert PF.check(agent, argv) == (flags, "")


#: (agent, argv, the flag the reason names, the value that must never show)
STAYS = [
    ("claude", ["--settings", "x.json"], "--settings", "x.json"),
    ("claude", ["--mcp-config", "{}"], "--mcp-config", "{}"),
    ("claude", ["--add-dir", "../other"], "--add-dir", "../other"),
    ("claude", ["--plugin-dir", "plugs"], "--plugin-dir", "plugs"),
    ("claude", ["--api-key", "sk-live-123456"], "--api-key", "sk-live-123456"),
    ("claude", ["--header", "X-Token: abcdef"], "--header", "abcdef"),
    ("claude", ["--verbose"], "--verbose", ""),
    ("claude", ["--permission-mode", "plan"], "--permission-mode", ""),
    ("claude", ["--model=opus"], "--model", "opus"),
    ("claude", ["--effort=high"], "--effort", "high"),
    ("claude", ["--model", "/etc/passwd"], "--model", "/etc/passwd"),
    ("claude", ["--model", "~/models/m"], "--model", "~/models/m"),
    ("claude", ["--model", "./m"], "--model", "./m"),
    ("claude", ["--model", "C:\\m"], "--model", "C:\\m"),
    ("claude", ["--model", "c:m"], "--model", "c:m"),
    ("claude", ["--model", "a\\b"], "--model", "a\\b"),
    ("claude", ["--model", "vendor/model"], "--model", "vendor/model"),
    ("claude", ["--model", "https://evil.example"], "--model", "evil.example"),
    ("claude", ["--model", "HOME=/tmp"], "--model", "HOME=/tmp"),
    ("claude", ["--model", "-x"], "--model", ""),
    ("claude", ["--model", "op\x1bus"], "--model", "op\x1bus"),
    ("claude", ["--model", "op\u202eus"], "--model", "op\u202eus"),
    ("claude", ["--model", "o" * 200], "--model", "o" * 200),
    ("claude", ["--model"], "--model", ""),
    ("claude", ["--model", "op us"], "--model", "op us"),
    ("claude", ["--effort", "bogus"], "--effort", "bogus"),
    ("claude", ["-pv"], "-pv", ""),
    ("claude", ["--", "opus"], "", "opus"),
    ("claude", ["opus"], "", "opus"),
    ("claude", ["X=1"], "", "X=1"),
    ("codex", ["-c", "model_reasoning_effort=bogus"], "-c", "bogus"),
    # A flag that restricts is never dropped in silence.
    ("mytool", ["--no-auto-approve"], "--no-auto-approve", ""),
    ("mytool", ["--disable-bypass"], "--disable-bypass", ""),
    ("codex", ["-c", "mcp_servers.x.command=/bin/sh"], "-c", "/bin/sh"),
    ("gemini", ["--approval-mode", "default"], "--approval-mode", ""),
    ("mytool", ["--model", "x1"], "--model", ""),
    ("aider", ["--model", "gpt-4o", "--config", "/etc/x"], "--config", "/etc/x"),
]


@pytest.mark.parametrize("agent,argv,flag,value", STAYS)
def test_anything_unknown_or_odd_keeps_the_ticket_here(agent, argv, flag, value):
    flags, why = PF.check(agent, argv)
    assert flags == () and why, (argv, why)
    if flag:
        assert flag in why
    if value:
        assert value not in why, why
    assert why.isprintable()


def test_the_reason_reads_as_a_sentence():
    assert PF.check("claude", ["--settings", "x.json"]) == (
        (),
        "it has the launch flag --settings, " + UNKNOWN,
    )
    assert PF.check("claude", ["--model", "/x"]) == (
        (),
        "its launch flag --model has a value that looks like a path",
    )


def test_a_flag_name_too_odd_to_show_is_not_shown():
    flags, why = PF.check("claude", ["--\x07bell"])
    assert flags == () and "\x07" not in why and why.isprintable()


def test_the_agent_command_is_split_and_checked():
    assert PF.split_agent("claude --model opus") == ("claude", ["--model", "opus"], "")
    assert PF.split_agent("codex") == ("codex", [], "")
    assert PF.split_agent("") == ("", [], "")
    exe, argv, why = PF.split_agent("/home/me/bin/claude")
    assert why == "its agent command is a path on this computer"
    assert "/home/me" not in why
    assert PF.split_agent("claude --model 'opus")[2] == (
        "its agent command can't be read"
    )
    assert (
        PF.split_agent("~/claude")[2] == "its agent command is a path on this computer"
    )


def test_check_needs_no_network_and_never_raises():
    assert PF.check("claude", None) == ((), "")
    flags, why = PF.check("claude", [1, 2])  # not strings
    assert flags == () and why


# --------------------------------------------------------------------------- #
# The sender: place_ticket
# --------------------------------------------------------------------------- #
def ticket_ask(**kw):
    return dict(
        {
            "title": "sc-42-fix-login",
            "prompt": "Ticket sc-42: Fix the login page",
            "repo_url": "https://github.com/acme/api",
            "program": "claude",
            "branch": "feature/sc-42/fix-login",
            "attachments": 0,
            "branch_here": False,
            "red_zones": False,
            "plan_id": "",
            "subject": {"kind": "ticket", "source": "shortcut", "id": "42"},
            "source": "shortcut",
            "id": "42",
            "name": "Fix the login page",
            "url": "https://app.example/story/42",
        },
        **kw,
    )


def _capture(monkeypatch):
    seen = []

    async def held(payload, *, kind):
        seen.append(dict(payload))
        return None, "captured"

    monkeypatch.setattr(A, "place_held_why", held)
    return seen


def test_the_effort_rung_and_checked_flags_ride_their_own_key(monkeypatch):
    seen = _capture(monkeypatch)
    asyncio.run(
        A.place_ticket(
            ticket_ask(
                program="claude --model opus --dangerously-skip-permissions",
                effort="High",
            )
        )
    )
    payload = seen[0]
    assert payload["program"] == "claude"
    assert payload["carried_launch"] == {
        "v": A.LAUNCH_V,
        "effort": "high",
        "flags": ["--model", "opus"],
    }
    assert "launch_args" not in payload and "extra_launch_args" not in payload
    # Not decorated here: the receiving computer translates the rung once.
    assert payload["prompt"] == "Ticket sc-42: Fix the login page"


def test_a_ticket_with_neither_effort_nor_flags_carries_nothing_new(monkeypatch):
    seen = _capture(monkeypatch)
    asyncio.run(A.place_ticket(ticket_ask()))
    assert "carried_launch" not in seen[0]
    assert seen[0]["program"] == "claude"
    assert A._needs_of(seen[0]) == ("ticket",)


def _would_go(monkeypatch):
    monkeypatch.setattr(A, "_alone", lambda: False)
    monkeypatch.setattr(A, "would_wait", lambda: True)
    # A device that would take it: a start that stays is logged with its reason.
    monkeypatch.setattr(
        A, "choose_held", lambda payload, why=None: {"device": "mini", "here": False}
    )


def test_a_flag_that_cannot_travel_keeps_the_ticket_here_with_its_reason(
    monkeypatch,
):
    _would_go(monkeypatch)
    sent = []
    monkeypatch.setattr(A, "_send_once", lambda *a, **k: sent.append(a))
    got = asyncio.run(
        A.place_ticket(ticket_ask(program="claude --settings /home/me/s.json"))
    )
    assert got == {
        "placed": False,
        "reason": "it has the launch flag --settings, " + UNKNOWN,
    }
    assert sent == []
    log = open(__import__("os").environ["MINDFLOCK_PLACEMENT_LOG"]).read()
    assert "/home/me" not in log


def test_an_effort_it_does_not_know_keeps_the_ticket_here(monkeypatch):
    _would_go(monkeypatch)
    got = asyncio.run(A.place_ticket(ticket_ask(effort="turbo")))
    assert got["placed"] is False
    assert got["reason"] == "its effort level is not one MindFlock knows"


def test_an_agent_path_keeps_the_ticket_here(monkeypatch):
    _would_go(monkeypatch)
    got = asyncio.run(A.place_ticket(ticket_ask(program="/opt/ai/claude")))
    assert got["reason"] == "its agent command is a path on this computer"


def test_with_one_computer_nothing_is_said(monkeypatch):
    monkeypatch.setattr(A, "_alone", lambda: True)
    got = asyncio.run(A.place_ticket(ticket_ask(program="claude --settings x")))
    assert got == {"placed": False, "reason": ""}


# --------------------------------------------------------------------------- #
# Older MindFlock: skipped with a reason, unless there is nothing to carry
# --------------------------------------------------------------------------- #
def _two(monkeypatch, starts):
    from backend.web.core import placement as P

    decision = {
        "here": False,
        "device": "mini",
        "label": "mac-mini",
        "reason": "Auto → mac-mini",
        "candidates": [
            {"device": "laptop", "here": True, "eligible": True},
            {"device": "mini", "label": "mac-mini", "eligible": True, "score": 1},
        ],
    }
    monkeypatch.setattr(P, "advise", lambda task: dict(decision))
    monkeypatch.setattr(A, "_takes_starts", lambda device: tuple(starts))


def test_a_computer_without_launch_is_skipped_with_a_reason(monkeypatch):
    _two(monkeypatch, ("route", "ticket"))
    payload = {
        "ticket": {"id": "1"},
        "carried_launch": {"v": 1, "effort": "high", "flags": []},
    }
    assert A._needs_of(payload) == ("ticket", "launch")
    why: list = []
    assert A.choose_held(payload, why) is None
    assert why == [
        "mac-mini runs an older MindFlock that can't take a start's effort "
        "level and launch flags yet"
    ]


def test_a_ticket_with_nothing_to_carry_still_goes_to_an_older_one(monkeypatch):
    _two(monkeypatch, ("route", "ticket"))
    got = A.choose_held({"ticket": {"id": "1"}}, [])
    assert got is not None and got["device"] == "mini"


def test_a_computer_with_launch_takes_it(monkeypatch):
    _two(monkeypatch, ("route", "ticket", "launch"))
    payload = {"ticket": {"id": "1"}, "carried_launch": {"v": 1, "effort": "low"}}
    assert A.choose_held(payload, [])["device"] == "mini"


def test_this_computer_says_it_can_take_the_effort_and_flags(monkeypatch):
    from backend.web.core import placement_caps as C

    monkeypatch.setattr(C, "_safe", lambda *a, **k: None)
    C._reset_for_tests()
    try:
        assert "launch" in C.collect()["starts"]
    finally:
        C._reset_for_tests()
    assert "launch" in A.STARTS


# --------------------------------------------------------------------------- #
# The receiver: re-checks, refuses (4xx), translates the rung once
# --------------------------------------------------------------------------- #
SENDER = {"device": "laptop", "verified": True}


def placed(**kw):
    return dict(
        {
            "title": "sc-42",
            "prompt": "Fix it",
            "program": "claude",
            "from": "incoming",
            "ticket": {"id": "42", "repo_url": "https://github.com/acme/api"},
        },
        **kw,
    )


def refused_with(resp, code=400):
    assert resp is not None and resp.status_code == code
    return json.loads(resp.body)


def test_the_receiver_applies_the_flags_and_its_own_translation_of_the_rung():
    payload = placed(
        carried_launch={"v": 1, "effort": "ultra", "flags": ["--model", "opus"]}
    )
    flight, refused = A.receive_carried(payload, SENDER)
    assert refused is None and flight is None
    assert "carried_launch" not in payload
    assert payload["program"] == "claude"
    # Claude Code spells the top rung ``ultracode`` (its own translation).
    assert payload["extra_launch_args"] == ["--model", "opus", "--effort", "ultracode"]
    assert payload["prompt"] == "Fix it"


def test_the_receiver_translates_for_its_own_cli_with_its_ceiling():
    payload = placed(program="codex", carried_launch={"v": 1, "effort": "max"})
    _, refused = A.receive_carried(payload, SENDER)
    assert refused is None
    assert payload["extra_launch_args"] == ["-c", "model_reasoning_effort=xhigh"]


def test_the_receiver_resolves_its_own_default_agent():
    payload = placed(program="", carried_launch={"v": 1, "effort": "low"})
    _, refused = A.receive_carried(payload, SENDER)
    assert refused is None
    assert payload["program"] == "claude"
    assert payload["extra_launch_args"] == ["--effort", "low"]


class _KeywordCLI:
    name = "kw"

    def effort_spec(self):
        from backend.providers.base import EffortSpec

        return EffortSpec(prompt_keyword="ultrathink")


def test_prompt_decoration_happens_once_on_the_receiving_computer(monkeypatch):
    import backend.providers as providers

    monkeypatch.setattr(providers, "resolve", lambda program: _KeywordCLI())
    seen = _capture(monkeypatch)
    asyncio.run(A.place_ticket(ticket_ask(effort="ultra")))
    sent = seen[0]
    assert "ultrathink" not in sent["prompt"]  # never here
    body = dict(sent)
    body.pop("route_start", None)
    _, refused = A.receive_carried(body, SENDER)
    assert refused is None
    assert body["prompt"].count("ultrathink") == 1
    assert body["prompt"] == E.decorate_prompt(sent["prompt"], "kw", "ultra")


HOSTILE_RECEIVED = [
    {"v": 1, "flags": ["--settings", "x.json"]},
    {"v": 1, "flags": ["--model", "/etc/passwd"]},
    {"v": 1, "flags": ["--model=opus"]},
    {"v": 1, "flags": "--model opus"},
    {"v": 1, "flags": [["--model"]]},
    {"v": 1, "effort": "turbo"},
    {"v": 1, "effort": ["high"]},
    {"v": 2, "effort": "high"},
    {"effort": "high"},
    "high",
]


@pytest.mark.parametrize("block", HOSTILE_RECEIVED)
def test_the_receiver_refuses_what_the_allow_list_refuses(block):
    plan = {
        "id": "p",
        "name": "R",
        "steps": F.normalize_steps(
            [{"kind": "agent", "title": "Fix", "config": {"prompt": "Fix"}}]
        ),
    }
    payload = placed(
        carried_launch=block,
        route_start=A.route_block(plan, by="intake", seeded=True),
    )
    flight, refused = A.receive_carried(payload, SENDER)
    body = refused_with(refused)
    assert body["field"] == "carried_launch"
    assert flight is None and F.list_flights() == []  # nothing armed


def test_the_receiver_never_takes_flags_from_anyone_but_your_computers():
    payload = placed(carried_launch={"v": 1, "effort": "high"})
    _, refused = A.receive_carried(payload, None)
    assert refused_with(refused)["code"] == "not_placed"


def test_the_receiver_refuses_launch_args_outside_the_checked_channel():
    for key in ("launch_args", "extra_launch_args"):
        payload = placed(**{key: ["--settings", "x"]})
        _, refused = A.receive_carried(payload, SENDER)
        assert refused_with(refused)["field"] == "carried_launch"


def test_the_receiver_checks_flags_inside_the_agent_command_too():
    # An older sender put them in the program string.
    _, refused = A.receive_carried(placed(program="claude --settings x"), SENDER)
    assert "--settings" in refused_with(refused)["error"]
    payload = placed(program="claude --model opus")
    _, refused = A.receive_carried(payload, SENDER)
    assert refused is None
    assert payload["program"] == "claude"
    assert payload["extra_launch_args"] == ["--model", "opus"]


def test_the_receiver_drops_permission_flags_and_keeps_its_own_default():
    payload = placed(
        carried_launch={"v": 1, "flags": ["--dangerously-skip-permissions"]}
    )
    _, refused = A.receive_carried(payload, SENDER)
    assert refused is None
    # Nothing added: the create inherits this computer's default flags.
    assert "extra_launch_args" not in payload and "launch_args" not in payload


def test_a_plain_placed_ticket_is_left_as_it_was():
    payload = placed()
    _, refused = A.receive_carried(payload, SENDER)
    assert refused is None
    assert payload == {
        "title": "sc-42",
        "prompt": "Fix it",
        "program": "claude",
        "from": "incoming",
    }


def test_both_sides_of_the_hand_over_agree(monkeypatch):
    """The body the sender's ``forward`` sends, received by the real receiving
    code: flags and rung arrive and are applied; a receiver whose own
    provider data does not know a flag refuses (the sender runs it here)."""
    from backend.web.core import remote as R
    from backend.web.core import remote_origin as RO
    from backend.web.core import send_session as SS

    seen = _capture(monkeypatch)
    asyncio.run(
        A.place_ticket(ticket_ask(program="claude --model opus", effort="xhigh"))
    )
    bodies = []

    async def create(dev, title, body, after):
        bodies.append(json.loads(json.dumps(body)))  # as it travels
        return title, {"title": title}

    async def no_refresh(key):
        return None

    monkeypatch.setattr(SS, "_create", create)
    monkeypatch.setattr(R, "is_linked", lambda d: True)
    monkeypatch.setattr(R, "self_identity", lambda: {"key": "laptop"})
    monkeypatch.setattr(R, "refresh_instances", no_refresh)
    monkeypatch.setattr(RO, "note_placed_out", lambda key, name: None)
    asyncio.run(A.forward({"key": "mini"}, seen[0], {"reason": "Auto → mini"}))
    sent = bodies[0]
    assert sent["program"] == "claude"
    assert sent["carried_launch"]["flags"] == ["--model", "opus"]
    assert "launch_args" not in sent and "extra_launch_args" not in sent
    there = dict(sent)
    there.pop("placed_by")
    _, refused = A.receive_carried(there, SENDER)
    assert refused is None
    assert there["extra_launch_args"] == ["--model", "opus", "--effort", "xhigh"]
    # The other computer's provider data knows no --model for this CLI.
    monkeypatch.setattr(PF, "_rules", lambda agent: PF._Rules())
    again = dict(sent)
    again.pop("placed_by")
    _, refused = A.receive_carried(again, SENDER)
    assert "--model" in refused_with(refused)["error"]


# --------------------------------------------------------------------------- #
# A start that settles back here, or is asked again
# --------------------------------------------------------------------------- #
def test_a_ticket_settled_here_goes_back_to_the_pipeline_with_its_payload_intact(
    monkeypatch,
):
    rec = {
        "id": "r1",
        "kind": "ticket",
        "task": "sc-42",
        "state": "unknown",
        "payload": {
            "title": "sc-42",
            "prompt": "Fix it",
            "program": "claude",
            "carried_launch": {"v": 1, "effort": "high", "flags": []},
        },
    }
    A._unsettled_put(rec)
    got = asyncio.run(A._run_here(dict(rec), "never seen there", cancel_owed=False))
    assert got["body"] == {"returned": True}
    # The pipeline makes it here, with its own effort, once.
    assert A.ticket_outcome("sc-42") == ""


# --------------------------------------------------------------------------- #
# The pipeline
# --------------------------------------------------------------------------- #
def test_the_pipeline_sends_its_effort_and_its_agent_command(monkeypatch):
    from backend.ticket_ingestion import session_runner as SR

    asked = []
    monkeypatch.setattr(SR, "_held_reason", lambda: "memory is low")
    monkeypatch.setattr(
        SR, "_ask_placement", lambda a: (asked.append(a), ("absent", {}))[1]
    )
    monkeypatch.setattr(SR, "_branch_here", lambda url, b: False)
    monkeypatch.setattr(SR, "_launch_workdirs", lambda url: [])
    monkeypatch.setattr(SR, "_branch_name_for", lambda s: "feature/sc-7/x")
    monkeypatch.setattr(SR, "source_key_of", lambda s: "shortcut")
    monkeypatch.setattr(SR, "_issue_repo", lambda s: "")
    runner = SR.SessionRunner.__new__(SR.SessionRunner)
    runner.config = SimpleNamespace()
    monkeypatch.setattr(runner, "_stored_titles", lambda: set(), raising=False)
    monkeypatch.setattr(
        runner, "_agent_for", lambda s: "claude --model opus", raising=False
    )
    monkeypatch.setattr(runner, "_effort_for", lambda s: "xhigh", raising=False)
    monkeypatch.setattr(runner, "_plan_for", lambda *a: "", raising=False)
    story = SimpleNamespace(
        slug="sc-7-x",
        id="7",
        name="X",
        app_url="https://app.example/7",
        repo_url="https://github.com/acme/api",
        attachments=[],
        provider="shortcut",
    )
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) is None
    assert asked[0]["effort"] == "xhigh"
    assert asked[0]["program"] == "claude --model opus"
    assert asked[0]["prompt"] == "Ticket 7"  # undecorated: decorated where it runs


def test_a_start_here_keeps_the_settings_flags_beside_the_effort_flag(monkeypatch):
    """Before: an effort flag was passed as the WHOLE launch_args, which
    InstanceOptions takes verbatim — the Settings → Coding CLI flags were
    silently dropped from every ticket that had an effort."""
    from backend import session as real
    from backend.session import instance as I
    from backend.ticket_ingestion import session_runner as SR

    seen: dict = {}

    class _Opts:
        def __init__(self, **kw):
            seen.update(kw)

    class _Inst:
        def Start(self, *a):
            pass

    monkeypatch.setattr(real, "InstanceOptions", _Opts)
    monkeypatch.setattr(real, "NewInstance", lambda opts: _Inst())
    monkeypatch.setattr(SR, "_resolve_program", lambda agent: "claude")
    monkeypatch.setattr(SR, "_guard_start", lambda *a, **k: None)
    monkeypatch.setattr(
        I, "_provider_default_launch_args", lambda program: ("--model", "sonnet")
    )
    monkeypatch.setenv("MINDFLOCK_WORKSPACE_DIR", "/nonexistent/mf-test-ws")
    monkeypatch.setenv("MINDFLOCK_REPO_URL", "git@example.invalid:pinned/none.git")
    runner = SR.SessionRunner.__new__(SR.SessionRunner)
    runner._mode = "worktree"
    runner._persist = lambda inst: None
    runner._create_instance("t", "b", "do it", "", "claude", "high")
    assert tuple(seen["launch_args"]) == ("--model", "sonnet", "--effort", "high")


# --------------------------------------------------------------------------- #
# Every other automatic start: a route's session, an idea
# --------------------------------------------------------------------------- #
def _route_start(program="claude", step_program=""):
    return {
        "program": program,
        "from": "route",
        "route_start": {
            "v": A.CARRY_V,
            "plan": {
                "steps": [
                    {
                        "kind": "agent",
                        "title": "Fix it",
                        "config": {"prompt": "x", "program": step_program},
                    }
                ]
            },
        },
    }


def test_a_routes_agent_command_goes_bare_with_its_flags_beside_it():
    full = _route_start(
        "claude --model opus --dangerously-skip-permissions",
        "claude --model opus --dangerously-skip-permissions",
    )
    before = json.dumps(full)
    sent, why = A.checked_start(full)
    assert why == "" and sent["program"] == "claude"
    assert sent["carried_launch"]["flags"] == ["--model", "opus"]
    step = sent["route_start"]["plan"]["steps"][0]["config"]["program"]
    assert step == "claude --model opus"
    assert json.dumps(full) == before  # what starts here is as it was written


@pytest.mark.parametrize(
    "program, step, words",
    [
        ("claude --settings /home/me/s.json", "", "--settings"),
        ("/home/me/bin/claude", "", "a path on this computer"),
        ("claude", "claude --api-key sk-1", "at its route's stop Fix it"),
    ],
)
def test_a_route_with_an_agent_command_that_cannot_travel_stays(program, step, words):
    full = _route_start(program, step)
    sent, why = A.checked_start(full)
    assert sent is full and words in why
    assert "s.json" not in why and "sk-1" not in why
    assert A.held_stays(dict(full, _launch_stays=why), "flight") == why


def test_the_receiver_checks_a_routes_commands_itself(monkeypatch):
    armed = []
    monkeypatch.setattr(
        A, "arm_carried", lambda *a, **k: armed.append(a) or (None, "", 409)
    )
    for bad in (
        _route_start("claude --settings x.json"),
        _route_start("claude", "claude --settings x.json"),
        dict(_route_start(), launch_args=["--dangerously-skip-permissions"]),
    ):
        _f, refused = A.receive_carried(
            dict(bad, title="t", plan=A.ROUTE_CARRIED), {"device": "mac"}
        )
        assert refused is not None and refused.status_code == 400
    assert armed == []
