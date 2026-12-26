"""A team is one thing (core.team_ops, T-180, SPEC §5.2.2): who is in a
team, its changes in one list, Pause team at the end of each turn, Resume
team, and Close the team as one act with one Undo."""

from __future__ import annotations

import asyncio

import pytest

from backend.web import server
from backend.web.core import guests
from backend.web.core import recently_closed as rc
from backend.web.core import session_teardown as td
from backend.web.core import team_ops
from backend.web.core import unattended

from tests.unit._ending import add, world

# --- who is in the team -----------------------------------------------------


class _I:
    def __init__(self, parent=""):
        self.Parent = parent


def test_members_are_the_direct_workers_and_the_rest_are_named_left_alone():
    instances = {
        "lead": _I(),
        "w-api": _I("lead"),
        "w-ui": _I("lead"),
        "w-move": _I("lead"),
        "w-acct": _I("lead"),
        "grand": _I("w-api"),
        "other": _I(),
    }
    remote = [
        # A worker of ours on another computer: its parent reads
        # "<this computer>::lead" after core.remote namespaces it.
        {
            "title": "mini::w-far",
            "device": "mini",
            "device_label": "mac-mini",
            "parent": "laptop::lead",
        },
        # A session whose lead is on ITS OWN computer is not ours.
        {"title": "mini::w2", "device": "mini", "parent": "mini::lead"},
    ]
    got = team_ops.members(
        "lead",
        rows=[],
        remote_rows=remote,
        instances=instances,
        moving_why=lambda t: "being moved to mac-mini" if t == "w-move" else "",
        switching=lambda t: t == "w-acct",
    )
    assert got["workers"] == ["w-api", "w-ui"]
    assert got["left"] == [
        {"title": "w-acct", "why": "is switching accounts, so it is left alone"},
        {"title": "w-move", "why": "is being moved to mac-mini, so it is left alone"},
        {
            "title": "mini::w-far",
            "why": "is on mac-mini, so it is left alone",
            "computer": "mac-mini",
        },
    ]
    # Plain words: a computer, never a "device".
    assert all("device" not in e["why"] for e in got["left"])


def test_the_changes_list_marks_a_file_two_workers_changed():
    files = {
        "lead": [],
        "worker-ui": [
            {"path": "src/a.ts", "added": 3, "removed": 1},
            {"path": "src/shared.ts", "added": 2, "removed": 0},
        ],
        "worker-api": [
            {"path": "api/b.py", "added": 5, "removed": 2},
            {"path": "src/shared.ts", "added": 1, "removed": 4},
        ],
    }
    got = team_ops.changes(files, ["lead", "worker-ui", "worker-api"])
    # Every file once; the shared one first, with both names.
    assert [e["path"] for e in got] == ["src/shared.ts", "api/b.py", "src/a.ts"]
    assert got[0] == {
        "path": "src/shared.ts",
        "by": ["worker-ui", "worker-api"],
        "added": 3,
        "removed": 4,
    }
    assert (
        team_ops.changed_by_words(got[0]["by"]) == "changed by worker-ui and worker-api"
    )
    assert team_ops.changed_by_words(["worker-ui"]) == ""


# --- Close the team: one act, one Undo -------------------------------------


@pytest.fixture
def api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    eng, calls = world(monkeypatch, tmp_path)
    monkeypatch.setattr(td, "start", lambda record, wait=False: None)
    monkeypatch.setattr(team_ops, "_remote_rows", lambda: [])
    return eng, calls, TestClient(server.app)


def test_closing_the_team_closes_the_lead_and_its_three_workers_in_one_write(
    api, tmp_path
):
    eng, calls, client = api
    for d in ("o", "w1", "w2", "w3", "b"):
        (tmp_path / d).mkdir()
    add(eng, calls, "orch", tmp_path / "o")
    for w in ("w1", "w2", "w3"):
        add(eng, calls, w, tmp_path / w, parent="orch")
    add(eng, calls, "bystander", tmp_path / "b")
    r = client.post("/api/instances/orch/team/close")
    assert r.status_code == 200
    body = r.json()
    assert body["team"] == ["orch", "w1", "w2", "w3"]
    assert sorted(e["title"] for e in body["ended"]) == ["orch", "w1", "w2", "w3"]
    assert body["left"] == [] and body["failed"] == {}
    # Nothing is wiped: worktrees and branches stay for the Undo.
    assert all(e["wiped"] is False for e in body["ended"])
    assert all((tmp_path / d).is_dir() for d in ("o", "w1", "w2", "w3"))
    # One Recently closed write holding all four: what one Undo reopens.
    assert calls.rc_saves == [4]
    assert sorted(e["title"] for e in rc._load_recently_closed()) == [
        "orch",
        "w1",
        "w2",
        "w3",
    ]
    assert sorted(eng.instances) == ["bystander"]


def test_close_leaves_a_moving_worker_alone_and_says_so(api, tmp_path, monkeypatch):
    eng, calls, client = api
    add(eng, calls, "orch", tmp_path / "o")
    add(eng, calls, "w1", tmp_path / "w1", parent="orch")
    add(eng, calls, "w2", tmp_path / "w2", parent="orch")
    monkeypatch.setattr(
        team_ops,
        "_moving_why",
        lambda t: "being moved to mac-mini" if t == "w2" else "",
    )
    body = client.post("/api/instances/orch/team/close").json()
    assert sorted(e["title"] for e in body["ended"]) == ["orch", "w1"]
    assert body["left"] == [
        {"title": "w2", "why": "is being moved to mac-mini, so it is left alone"}
    ]
    assert "w2" in eng.instances


def test_close_waits_while_the_lead_itself_moves(api, tmp_path, monkeypatch):
    eng, calls, client = api
    add(eng, calls, "orch", tmp_path / "o")
    add(eng, calls, "w1", tmp_path / "w1", parent="orch")
    monkeypatch.setattr(
        server._input_hold,
        "reason",
        lambda t: "being moved to mac-mini" if t == "orch" else "",
    )
    r = client.post("/api/instances/orch/team/close")
    assert r.status_code == 409 and r.json()["moving"] is True
    assert sorted(eng.instances) == ["orch", "w1"]


def test_an_unknown_lead_is_404(api):
    _eng, _calls, client = api
    assert client.post("/api/instances/ghost/team/close").status_code == 404
    assert client.post("/api/instances/ghost/team/pause").status_code == 404
    assert client.get("/api/instances/ghost/team").status_code == 404


# --- Pause team and Resume team ----------------------------------------------


def _rows(monkeypatch, rows):
    monkeypatch.setattr(team_ops, "_local_rows", lambda: rows)
    monkeypatch.setattr(unattended, "_snapshot", lambda: rows)


def test_pause_team_pauses_each_working_member_at_the_end_of_its_turn(
    api, tmp_path, monkeypatch
):
    eng, calls, client = api
    add(eng, calls, "orch", tmp_path / "o")
    for w in ("w1", "w2", "w3"):
        add(eng, calls, w, tmp_path / w, parent="orch")
    _rows(
        monkeypatch,
        [
            {"title": "orch", "status": "running", "activity": "idle"},
            {
                "title": "w1",
                "status": "running",
                "activity": "working",
                "parent": "orch",
            },
            {
                "title": "w2",
                "status": "running",
                "activity": "working",
                "parent": "orch",
            },
            {"title": "w3", "status": "running", "activity": "idle", "parent": "orch"},
        ],
    )
    stops = {}
    monkeypatch.setattr(
        unattended,
        "mark_stopped",
        lambda rid, e, now=None: stops.__setitem__(rid, dict(e)) or e,
    )
    paused_now = []
    monkeypatch.setattr(
        unattended,
        "_pause_now",
        lambda t: paused_now.append(t) or asyncio.sleep(0, True),
    )
    body = client.post("/api/instances/orch/team/pause").json()
    assert body["pausing"] == ["w1", "w2"]
    assert body["not_working"] == ["orch", "w3"]
    # Marked to pause when the turn ends, never stopped mid-turn.
    assert stops == {
        "agent:w1": {"kind": "agent", "title": "w1", "pending": True},
        "agent:w2": {"kind": "agent", "title": "w2", "pending": True},
    }
    assert paused_now == []
    # The turn's end does it (unattended.settle_pauses, session.turn_ended).
    monkeypatch.setattr(unattended, "load_stops", lambda now=None: dict(stops))
    _rows(
        monkeypatch,
        [
            {"title": "w1", "status": "running", "activity": "idle"},
            {"title": "w2", "status": "running", "activity": "working"},
        ],
    )
    done = asyncio.run(unattended.settle_pauses())
    assert done == ["w1"] and paused_now == ["w1"]


def test_resume_team_calls_off_waiting_pauses_and_starts_the_paused(
    api, tmp_path, monkeypatch
):
    eng, calls, client = api
    add(eng, calls, "orch", tmp_path / "o")
    for w in ("w1", "w2", "w3"):
        add(eng, calls, w, tmp_path / w, parent="orch")
    _rows(
        monkeypatch,
        [
            {"title": "orch", "status": "running", "activity": "idle"},
            {"title": "w1", "status": "running", "activity": "working"},
            {"title": "w2", "status": "paused", "activity": "idle"},
            {"title": "w3", "status": "paused", "activity": "idle"},
        ],
    )
    stops = {
        "agent:w1": {"kind": "agent", "title": "w1", "pending": True},
        "agent:w2": {"kind": "agent", "title": "w2", "pending": False},
    }
    monkeypatch.setattr(unattended, "load_stops", lambda now=None: dict(stops))
    monkeypatch.setattr(unattended, "unmark_stopped", lambda rid: stops.pop(rid, None))
    monkeypatch.setattr(unattended, "_find_row", lambda rid, rows=None: None)
    resumed = []

    async def _resume(title, request):
        from fastapi.responses import JSONResponse

        resumed.append(title)
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_resume", _resume)
    body = client.post("/api/instances/orch/team/resume").json()
    assert body["kept_going"] == ["w1"]
    assert body["resumed"] == ["w2", "w3"]
    assert sorted(resumed) == ["w2", "w3"]
    assert stops == {}


# --- no new power for a guest or an answer-only phone --------------------------


def test_a_guest_link_cannot_pause_resume_or_close_a_team():
    link = {"sessions": ["orch"]}
    for verb in ("pause", "resume", "close"):
        path = "/api/instances/orch/team/" + verb
        assert guests.path_allowed("POST", path, dict(link)) is False


def test_the_routes_refuse_a_guest_scope_themselves(api, tmp_path, monkeypatch):
    eng, calls, client = api
    add(eng, calls, "orch", tmp_path / "o")
    add(eng, calls, "w1", tmp_path / "w1", parent="orch")
    monkeypatch.setattr(guests, "scope_guest", lambda req: {"sessions": ["orch"]})
    for verb in ("pause", "resume", "close"):
        r = client.post("/api/instances/orch/team/" + verb)
        assert r.status_code == 403 and r.json()["code"] == "guest"
    assert sorted(eng.instances) == ["orch", "w1"]


def test_an_answer_only_phone_reaches_none_of_the_team_routes():
    from backend.web.core import phone_gate

    for verb in ("pause", "resume", "close"):
        path = "/api/instances/orch/team/" + verb
        assert phone_gate.answer_only_allowed("http", "POST", path) is False
