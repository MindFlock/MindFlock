"""The same session name on two computers, and a rename that is quick.

Names are unique on ONE computer; another computer's sessions are
``<device>::<title>`` and never make a name here taken, nor get picked for a
plain name silently. A rename runs its tmux steps side by side, with the
existence check only when a rename fails.
"""

from __future__ import annotations

import asyncio
import subprocess
import types

import pytest

from backend.mcp.policy import Flock, Policy
from backend.mcp.protocol import ToolError
from backend.mcp.tools import Toolbox
from backend.web.core import message_kind as mk
from backend.web.core import prompt_router as pr
from backend.web.core import remote
from backend.web.core import rename
from backend.web.core import send_session

HERE = {
    "title": "acme-api",
    "status": "ready",
    "branch": "u/acme-api",
    "tmux_name": "mindflock_acme-api",
}
DOCS = {
    "title": "docs-site",
    "status": "ready",
    "branch": "u/docs-site",
    "tmux_name": "mindflock_docs-site",
}
THERE = {
    "title": "mac-mini::acme-api",
    "device": "mac-mini",
    "device_label": "mac-mini",
    "display_title": "acme-api",
    "status": "ready",
    "tmux_name": "mindflock_acme-api",
}


def _no_model(_prompt):
    raise RuntimeError("no model in tests")


# --------------------------------------------------------------------------- #
# The rename's tmux steps
# --------------------------------------------------------------------------- #
class _Mux:
    def __init__(self, fail=()):
        self.calls = []
        self.fail = set(fail)

    def run(self, argv, **kw):
        self.calls.append(list(argv))
        rc = 1 if (argv[1], argv[2]) in self.fail else 0
        out = "4242\n" if argv[1] == "display-message" else ""
        return subprocess.CompletedProcess(argv, rc, stdout=out, stderr="")


def test_tmux_rename_is_one_call_per_session_when_it_works(monkeypatch):
    mux = _Mux()
    monkeypatch.setattr(rename.mux, "run", mux.run)
    assert rename._tmux_rename("mf_old", "mf_new") is True
    kinds = sorted((c[1], c[2]) for c in mux.calls)
    assert kinds == [
        ("rename-session", "-t=mf_old"),
        ("rename-session", "-t=mf_old_sh"),
    ]


def test_tmux_rename_asks_whether_it_exists_only_after_a_failed_rename(monkeypatch):
    # The shell session is not there: its rename fails, has-session says
    # it is gone (rc 1): still a success.
    mux = _Mux(
        fail={("rename-session", "-t=mf_old_sh"), ("has-session", "-t=mf_old_sh")}
    )
    monkeypatch.setattr(rename.mux, "run", mux.run)
    assert rename._tmux_rename("mf_old", "mf_new") is True
    assert ["tmux", "has-session", "-t=mf_old_sh"] in mux.calls
    assert ["tmux", "has-session", "-t=mf_old"] not in mux.calls
    # The agent's session is there and will not rename: a failure.
    mux = _Mux(fail={("rename-session", "-t=mf_old")})
    monkeypatch.setattr(rename.mux, "run", mux.run)
    assert rename._tmux_rename("mf_old", "mf_new") is False


def test_a_rename_reads_the_pane_pid_under_the_new_name_and_notes_its_timings(
    monkeypatch, tmp_path
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".mindflock").mkdir(parents=True)
    monkeypatch.setattr(rename, "_MAP", None)
    asked = []
    monkeypatch.setattr(rename, "_tmux_rename", lambda o, n: True)
    monkeypatch.setattr(rename, "_pane_pid", lambda name: asked.append(name) or "4242")
    monkeypatch.setattr(rename, "_rename_stores", lambda old, new, timings=None: [])
    monkeypatch.setattr(rename, "_republish", lambda srv, old, new: None)
    from backend.session import tmux
    from backend.web.core import aliases, peer_guard

    inst = types.SimpleNamespace(
        Title="old",
        Parent="",
        Branch="",
        PeerShare="",
        _tmux_session=types.SimpleNamespace(
            sanitized_name=tmux.to_mindflock_tmux_name("old")
        ),
        _git_worktree=types.SimpleNamespace(sessionName="old"),
    )
    import threading

    eng = types.SimpleNamespace(
        instances={"old": inst},
        lock=threading.RLock(),
        save=lambda exclude_titles=(): None,
    )
    srv = types.SimpleNamespace(
        ENGINE=eng,
        _aliases=aliases,
        _peer_guard=peer_guard,
        _session_branches=lambda: {},
    )
    res = rename.rename_session(srv, "old", "new")
    assert res.status == 200, res.body
    assert asked == [tmux.to_mindflock_tmux_name("new")]
    for step in ("wait", "judge", "tmux", "files", "stores", "save", "publish"):
        assert step in rename.LAST_TIMINGS


def test_a_rename_on_another_computer_refreshes_its_rows_before_answering():
    scope = {"type": "http", "method": "POST"}
    assert remote._is_flock_toggle(scope, "/api/instances/acme-api/rename")
    for verb in ("wake", "sleep", "restart", "pause", "resume"):
        assert remote._is_flock_toggle(scope, "/api/instances/acme-api/" + verb)
    assert not remote._is_flock_toggle(scope, "/api/instances/acme-api/send")


# --------------------------------------------------------------------------- #
# Plain names: never the other computer's silently
# --------------------------------------------------------------------------- #
def test_named_does_not_let_the_other_computers_twin_swallow_this_ones():
    rows = [HERE, DOCS, THERE]
    row, how = mk.named("restart acme-api", rows)
    assert row is None and how == "many"
    assert mk.named("restart acme-api on mac-mini", rows)[0] is THERE
    assert mk.named("restart acme-api on the mac mini", rows)[0] is THERE
    assert mk.named("restart acme-api here", rows)[0] is HERE
    # A longer name still wins over one inside it.
    longer = {"title": "acme-api-v2", "status": "ready"}
    assert mk.named("restart acme-api-v2", [HERE, longer])[0] is longer


def test_bring_back_takes_only_a_copy_that_moved_there():
    closed = {"title": "acme-api", "closed": True, "lineage_id": "L1"}
    twin = dict(THERE, lineage_id="L2")
    # Both could be meant: nothing is picked silently (the twin never
    # moved there, so it is not "brought back" either).
    assert mk._bring_back("bring back acme-api", [closed, twin]) is None
    assert mk._bring_back("bring back acme-api", [closed]) == {
        "verb": "reopen",
        "title": "acme-api",
    }
    moved = dict(THERE, lineage_id="L1", moved={"from": "laptop", "reason": "you"})
    got = mk._bring_back("bring back acme-api", [closed, moved])
    assert got == {"verb": "reopen", "title": "mac-mini::acme-api", "back": True}


@pytest.mark.parametrize(
    "text, target, choices",
    [
        ("tell acme-api to run the tests", None, ["acme-api", "mac-mini::acme-api"]),
        ("@acme-api run the tests", None, ["acme-api", "mac-mini::acme-api"]),
        ("tell acme-api on mac-mini to run the tests", "mac-mini::acme-api", None),
        ("acme-api on the mac mini: run the tests", "mac-mini::acme-api", None),
        ("@acme-api here run the tests", "acme-api", None),
        ("tell acme-api on this computer to run the tests", "acme-api", None),
    ],
)
def test_the_top_box_asks_which_one_when_both_could_be_meant(text, target, choices):
    got = pr.route(text, [HERE, DOCS, THERE], ask=_no_model)
    assert got["target"] == target
    assert got["text"] == "Run the tests"
    if choices:
        assert got["choices"] == choices
        assert got["confidence"] == "low"
        assert got["reason"] == "Which acme-api: here or on mac-mini?"
    else:
        assert got["confidence"] == "high"


def test_a_name_only_this_computer_has_still_goes_straight_there():
    got = pr.route(
        "tell docs-site to fix the links", [HERE, DOCS, THERE], ask=_no_model
    )
    assert got["target"] == "docs-site" and got["confidence"] == "high"


def test_an_unreachable_twin_does_not_make_a_name_ambiguous():
    quiet = dict(THERE, device_quiet=True)
    got = pr.route("tell acme-api to run the tests", [HERE, DOCS, quiet], ask=_no_model)
    assert got["target"] == "acme-api" and got["confidence"] == "high"


def test_the_router_sends_to_the_other_computers_one_over_the_link(monkeypatch):
    from backend.web.routes import router as router_routes

    sent = []
    dev = {"key": "mac-mini", "base_url": "http://mac-mini.invalid:8765"}
    monkeypatch.setattr(
        remote, "_device_by_name", lambda name: dev if name == "mac-mini" else None
    )
    monkeypatch.setattr(remote, "is_connected", lambda d: True)

    async def lend(scope):
        return True

    async def post(d, path, body, timeout=10.0, **kw):
        sent.append((d["key"], path, body))
        return 200, {"ok": True}

    monkeypatch.setattr(remote, "may_lend_credential", lend)
    monkeypatch.setattr(remote, "post_json", post)
    req = types.SimpleNamespace(scope={"type": "http"})
    status, body = asyncio.run(
        router_routes._send_to("mac-mini::acme-api", "run the tests", req)
    )
    assert status == 200
    assert sent == [
        (
            "mac-mini",
            "/api/instances/acme-api/send",
            {"text": "run the tests", "dialog_safe": True},
        )
    ]
    status, body = asyncio.run(router_routes._send_to("rig::acme-api", "x", req))
    assert status == 502 and "rig is not connected" in body["error"]


# --------------------------------------------------------------------------- #
# Agents: spawn_session and send_message
# --------------------------------------------------------------------------- #
def test_spawning_here_a_name_another_computer_uses_is_fine():
    flock = Flock([HERE, DOCS, THERE])
    Toolbox._check_title(None, flock, "docs-api")
    remote_only = Flock([DOCS, THERE])
    Toolbox._check_title(None, remote_only, "acme-api")  # no clash with mac-mini's
    with pytest.raises(ToolError, match="already exists"):
        Toolbox._check_title(None, flock, "acme-api")


def test_worker_names_skip_only_this_computers_names():
    rows = [
        DOCS,
        {
            "title": "mac-mini::orch-w1",
            "device": "mac-mini",
            "tmux_name": "mindflock_orch-w1",
        },
    ]
    assert Toolbox._default_title(None, Flock(rows), "orch") == "orch-w1"
    rows.append({"title": "orch-w1", "tmux_name": "mindflock_orch-w1"})
    assert Toolbox._default_title(None, Flock(rows), "orch") == "orch-w2"


def test_a_plain_name_only_another_computer_has_says_which_title_reaches_it():
    flock = Flock([DOCS, THERE])
    with pytest.raises(
        ToolError, match=r"mac-mini has one: name it 'mac-mini::acme-api'"
    ):
        Policy.require_local(None, flock, "acme-api")


# --------------------------------------------------------------------------- #
# A move to a computer that has the name
# --------------------------------------------------------------------------- #
def test_free_name_steps_past_names_in_use():
    assert send_session.free_name("acme-api", []) == "acme-api"
    assert (
        send_session.free_name("acme-api", ["acme-api", "acme-api-2"]) == "acme-api-3"
    )
    tries = list(send_session._names_to_try("acme-api", ["acme-api", "acme-api-3"]))
    assert tries[0] == "acme-api-2"
    assert "acme-api-3" not in tries and len(tries) == send_session.TITLE_TRIES + 1


def test_a_move_takes_a_free_name_there_at_the_first_try(monkeypatch):
    posted = []

    async def get_json(dev, path, timeout=3.0, **kw):
        assert path == "/api/instances"
        return 200, [
            {"title": "acme-api"},
            {"title": "acme-api-2"},
            {"title": "laptop::x", "device": "laptop"},
        ]

    async def post_json(dev, path, body, timeout=10.0, **kw):
        posted.append(body["title"])
        return 202, {"title": body["title"]}

    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(remote, "post_json", post_json)
    name, _resp = asyncio.run(
        send_session._create({"key": "mac-mini"}, "acme-api", {}, "Nothing was moved")
    )
    assert name == "acme-api-3" and posted == ["acme-api-3"]


def test_a_move_still_steps_by_refusals_when_the_list_does_not_come(monkeypatch):
    posted = []

    async def get_json(dev, path, timeout=3.0, **kw):
        return 0, None

    async def post_json(dev, path, body, timeout=10.0, **kw):
        posted.append(body["title"])
        if body["title"] == "acme-api":
            return 409, {"error": "instance acme-api already exists"}
        return 202, {"title": body["title"]}

    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(remote, "post_json", post_json)
    name, _resp = asyncio.run(
        send_session._create({"key": "mac-mini"}, "acme-api", {}, "Nothing was moved")
    )
    assert name == "acme-api-2" and posted == ["acme-api", "acme-api-2"]
