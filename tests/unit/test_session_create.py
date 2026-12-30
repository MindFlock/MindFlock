"""``core.session_create`` — the create route's body, callable without HTTP.

``POST /api/instances`` is a one-line wrapper around ``session_create.create``
(its behaviour is pinned by the route's own tests, which pass unchanged); a
team run creates its task sessions through ``create_result``. These pin that
the two are the same code and that ``create_result`` speaks plain
``(status, body)``.
"""

from __future__ import annotations

import asyncio
import inspect

import pytest

from backend.web import server
from backend.web.core import session_create
from tests.unit.test_webui import _stub_create


@pytest.fixture
def reg(monkeypatch):
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    monkeypatch.setattr(server, "_seed_event_snapshot", lambda t: None)
    return instances


def test_the_route_is_a_thin_wrapper():
    src = inspect.getsource(server.create_instance)
    body = src.split('"""')[-1]  # past the docstring: the code itself
    # One call into core.session_create (the launch gate's asking lives there
    # too, in create_requested), at most once per request_id…
    assert "return await _once_per_request(" in body
    assert "lambda: _session_create.create_requested(" in body
    assert body.count("await ") == 1
    # …stamping the person the request is for, never one named in the payload.
    assert "person=_auth.request_person(request)" in body
    # And every branch of create_requested ends in create() itself (the
    # spawn branch logs the answer first: session_create._log_spawn).
    gated = inspect.getsource(session_create.create_requested)
    assert gated.count("await create(payload, person=person") == 3
    assert gated.count("return await create(payload, person=person") == 2
    assert "_log_spawn(payload, resp, " in gated


def test_create_result_claims_the_title_and_answers_202(reg, monkeypatch):
    captured: list = []
    _stub_create(monkeypatch, captured, git_enabled=True)
    status, body = asyncio.run(
        session_create.create_result(
            {"title": "q4-ratelimit", "program": "bash", "repo_path": "/tmp/x"}
        )
    )
    assert status == 202
    assert body["title"] == "q4-ratelimit"
    assert "q4-ratelimit" in reg
    (opts,) = captured
    assert opts.title == "q4-ratelimit" and opts.in_place is False


def test_a_branch_typed_as_the_name_becomes_a_path_safe_title(reg, monkeypatch):
    """A title is one URL path segment: "feature/sc-1/x" as a Name used to
    make a session whose every route 404'd (it couldn't even be closed)."""
    captured: list = []
    _stub_create(monkeypatch, captured, git_enabled=True)
    status, body = asyncio.run(
        session_create.create_result(
            {
                "title": "feature/sc-26339/v2-spelunk-1",
                "program": "bash",
                "repo_path": "/tmp/x",
            }
        )
    )
    assert status == 202
    assert body["title"] == "feature-sc-26339-v2-spelunk-1"
    assert list(reg) == ["feature-sc-26339-v2-spelunk-1"]
    (opts,) = captured
    assert opts.title == "feature-sc-26339-v2-spelunk-1"


def test_create_result_reports_a_refusal_as_status_and_error(reg, monkeypatch):
    _stub_create(monkeypatch, git_enabled=True)
    reg["taken"] = object()
    status, body = asyncio.run(
        session_create.create_result({"title": "taken", "program": "bash"})
    )
    assert status == 409
    assert "already exists" in body["error"]


# --------------------------------------------------------------------------- #
# A blank Name is named from the task
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "prompt,title",
    [
        ("Add a README section about setup", "add-readme-section-about-setup"),
        ("  \n\nFix the login bug in acme-api!\nmore detail", "fix-login-bug-acme-api"),
        ("please update the CHANGELOG for 0.9", "update-changelog-0-9"),
        ("a the to", "a-the-to"),  # all filler: keep the words rather than nothing
        ("🙂 ✨", ""),
        ("", ""),
        ("x" * 50, "x" * session_create.TITLE_FROM_PROMPT_MAX),
        (
            "refactor authentication middleware session handling cleanup tests",
            "refactor-authentication",
        ),
        # A hyphenated word stays whole ("to-do" never becomes "do"), and a
        # name never ends on a small word (judge 6 newcomer 2).
        (
            "Make a small web page that keeps a to-do list",
            "make-small-web-page-keeps-to-do",
        ),
        ("Write tests for adding and removing to-dos", "write-tests-adding-removing"),
        ("Fix the typo in the README", "fix-typo-readme"),
        ("fix the bug with", "fix-bug"),
        ("Write the follow-up note about", "write-follow-up-note"),
        # A pasted picture's code is not a word of the task.
        ("file:rmbw make the header look like this", "make-header-look-like"),
        ("Match this mock file@mac-mini:k3pq and hub:abcd", "match-mock"),
        ("file:rmbw", ""),
    ],
)
def test_title_from_prompt(prompt, title):
    assert session_create.title_from_prompt(prompt) == title


def test_free_title_numbers_past_taken_names(reg, monkeypatch):
    monkeypatch.setattr(server, "_session_branches", lambda: {})
    reg["fix-login"] = object()
    reg["fix-login-2"] = object()
    assert session_create.free_title("fix-login") == "fix-login-3"
    assert session_create.free_title("other") == "other"


def test_blank_title_with_a_task_is_named_from_it(reg, monkeypatch):
    _stub_create(monkeypatch, git_enabled=True)
    monkeypatch.setattr(server._thread, "note_seed", lambda *a, **k: None)
    monkeypatch.setattr(server._prompt_queue, "enqueue", lambda *a, **k: None)
    monkeypatch.setattr(server._prompt_queue, "set_flags", lambda *a, **k: None)
    body = {"title": "", "program": "bash", "repo_path": "/tmp/x"}
    s1, b1 = asyncio.run(
        session_create.create_result({**body, "prompt": "Fix the login bug"})
    )
    s2, b2 = asyncio.run(
        session_create.create_result({**body, "prompt": "fix the login bug"})
    )
    s3, b3 = asyncio.run(session_create.create_result(dict(body)))
    assert (s1, b1["title"]) == (202, "fix-login-bug")
    assert (s2, b2["title"]) == (202, "fix-login-bug-2")
    # No task either: named for the folder it works in (/tmp/x → "x").
    assert (s3, b3["title"]) == (202, "x")


def test_title_from_place():
    assert (
        session_create.title_from_place("/home/me/Allure/sitecheck-bot7")
        == "sitecheck-bot7"
    )
    assert session_create.title_from_place("/home/me/My Repo.git/") == "my-repo-git"
    assert session_create.title_from_place("C:\\\\work\\\\App") == "app"
    # No folder, or nothing nameable in it: the caller falls back to untitled.
    assert session_create.title_from_place("") == ""
    assert session_create.title_from_place("/tmp/---") == ""
    assert (
        len(session_create.title_from_place("/x/" + "a" * 80))
        == session_create.TITLE_FROM_PROMPT_MAX
    )


@pytest.mark.parametrize(
    "program,caps,noted",
    [
        ("aider", {"enabled": True, "providers": ["claude"]}, True),
        ("claude", {"enabled": True, "providers": ["claude"]}, False),
        ("aider", {"enabled": False, "providers": []}, False),
        # Never into a bare shell (bash would run the note's backticks), nor
        # an unknown program that may not be an agent at all.
        ("bash", {"enabled": True, "providers": ["claude"]}, False),
        ("/x/fakeagent.sh", {"enabled": True, "providers": ["claude"]}, False),
    ],
)
def test_a_cli_without_the_mcp_is_pointed_at_mindflock_agent(
    reg, monkeypatch, program, caps, noted
):
    """A session started from the UI on a CLI the MCP is not attached to is
    told, once, how its agent reaches the MindFlock tools from its shell —
    only while the agent tools are on."""
    captured: list = []
    _stub_create(monkeypatch, captured)
    monkeypatch.setattr(server._thread, "note_seed", lambda *a, **k: None)
    monkeypatch.setattr(server._prompt_queue, "enqueue", lambda *a, **k: None)
    monkeypatch.setattr(server._prompt_queue, "set_flags", lambda *a, **k: None)
    monkeypatch.setattr(server, "_agent_mcp_caps", lambda: caps)
    status, _body = asyncio.run(
        session_create.create_result(
            {"title": "t", "program": program, "prompt": "Fix it", "repo_path": "/x"}
        )
    )
    assert status == 202
    prompt = captured[0].prompt
    assert prompt.startswith("Fix it")
    assert prompt.endswith(session_create.AGENT_CLI_NOTE) is noted
    assert "`mindflock guide`" in session_create.AGENT_CLI_NOTE


def test_the_pointer_is_never_doubled(monkeypatch):
    monkeypatch.setattr(
        server, "_agent_mcp_caps", lambda: {"enabled": True, "providers": []}
    )
    footer = "task\n\n---\nYou are MindFlock worker session … `mindflock agent report_result`"
    assert session_create.agent_cli_note("aider", footer) == ""
    assert (
        session_create.agent_cli_note("aider", "task") == session_create.AGENT_CLI_NOTE
    )
