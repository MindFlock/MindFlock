"""Review notes on the Diff tab: the store (core.review_notes), the text
contract, the outdated check, the routes (routes/review_notes.py) over a real
git worktree, and the MCP pull tool (backend/mcp/review_notes.py)."""

from __future__ import annotations

import asyncio
import json
import subprocess

import pytest

from backend.web import server
from backend.web.core import review_notes as rn
from backend.web.routes import review_notes as routes


@pytest.fixture(autouse=True)
def _store(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_REVIEW_NOTES_FILE", str(tmp_path / "rn.json"))
    yield


def _note(**kw):
    base = {
        "file": "src/app.py",
        "side": "new",
        "start": 2,
        "end": 2,
        "quote": ["b = 2"],
        "text": "rename b",
    }
    base.update(kw)
    return base


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_add_list_update_delete_roundtrip():
    a = rn.add_note("s", _note(), now=100.0)
    b = rn.add_note("s", _note(file="README.md", side="", text="docs"), now=101.0)
    assert a["id"].startswith("rn_") and a["sent"] is None
    assert b["start"] is None and b["quote"] == []
    # file / line / creation order
    assert [n["file"] for n in rn.list_notes("s")] == ["README.md", "src/app.py"]
    assert rn.list_notes("other") == []
    got = rn.update_note("s", a["id"], {"text": "rename b to total"}, now=200.0)
    assert got["text"] == "rename b to total" and got["updated"] == 200.0
    assert rn.delete_note("s", b["id"]) is True
    assert rn.delete_note("s", b["id"]) is False
    assert [n["id"] for n in rn.list_notes("s")] == [a["id"]]


def test_bad_notes_are_refused_with_the_reason():
    with pytest.raises(rn.NotesError, match="text"):
        rn.add_note("s", _note(text="   "))
    with pytest.raises(rn.NotesError, match="file"):
        rn.add_note("s", _note(file=""))
    with pytest.raises(rn.NotesError, match="start"):
        rn.add_note("s", _note(start=0))
    with pytest.raises(rn.NotesError, match="at most"):
        rn.add_note("s", _note(start=1, end=rn.MAX_RANGE + 1))
    with pytest.raises(rn.NotesError, match="characters"):
        rn.add_note("s", _note(text="x" * (rn.MAX_TEXT + 1)))
    # a reversed range is put the right way round
    n = rn.add_note("s", _note(start=9, end=4, quote=["x"] * 6))
    assert (n["start"], n["end"]) == (4, 9)


def test_editing_a_sent_note_makes_it_unsent_again():
    a = rn.add_note("s", _note())
    rn.mark_sent("s", [a["id"]], now=50.0)
    assert rn.list_notes("s")[0]["sent"] == 50.0
    assert rn.unsent("s") == []
    # same text: still sent
    rn.update_note("s", a["id"], {"text": "rename b"})
    assert rn.list_notes("s")[0]["sent"] == 50.0
    rn.update_note("s", a["id"], {"text": "rename b, please"})
    assert rn.list_notes("s")[0]["sent"] is None


def test_counts_rename_drop_prune():
    rn.add_note("a", _note())
    rn.add_note("a", _note(start=3, quote=["c"]))
    x = rn.add_note("b", _note())
    rn.mark_sent("b", [x["id"]])
    assert rn.counts() == {"a": 2}
    rn.rename("a", "a2")
    assert rn.list_notes("a") == [] and len(rn.list_notes("a2")) == 2
    rn.drop("a2")
    assert rn.list_notes("a2") == []
    rn.prune(["nobody"])
    assert rn.list_notes("b") == []


def test_a_corrupt_entry_never_breaks_the_list(tmp_path):
    rn.add_note("s", _note())
    path = rn.notes_path()
    data = json.loads(open(path).read())
    data["s"].append({"junk": True})
    data["t"] = "not a list"
    with open(path, "w") as fh:
        json.dump(data, fh)
    assert len(rn.list_notes("s")) == 1
    assert rn.list_notes("t") == []


# --------------------------------------------------------------------------- #
# Outdated: kept, never re-anchored
# --------------------------------------------------------------------------- #
def _reader(files):
    return lambda side, file: files.get((side, file))


def test_anchor_status_current_outdated_unknown():
    note = rn._checked(_note(start=2, end=3, quote=["b = 2", "c = 3"]))
    files = {("new", "src/app.py"): ["a = 1", "b = 2", "c = 3"]}
    assert rn.anchor_status(note, _reader(files)) == "current"
    # the line moved down: outdated, and the note keeps its line and quote
    moved = {("new", "src/app.py"): ["x", "a = 1", "b = 2", "c = 3"]}
    assert rn.anchor_status(note, _reader(moved)) == "outdated"
    assert (note["start"], note["quote"]) == (2, ["b = 2", "c = 3"])
    # file gone, or shorter than the note
    assert rn.anchor_status(note, _reader({})) == "outdated"
    assert rn.anchor_status(note, _reader({("new", "src/app.py"): ["a"]})) == "outdated"

    def broken(side, file):
        raise OSError("nope")

    assert rn.anchor_status(note, broken) == "unknown"
    # a whole-file note is never outdated
    whole = rn._checked(_note(side="", text="t"))
    assert rn.anchor_status(whole, _reader({})) == "current"
    # CRLF files compare like LF ones
    crlf = {("new", "src/app.py"): ["a = 1\r", "b = 2\r", "c = 3\r"]}
    assert rn.anchor_status(note, _reader(crlf)) == "current"


# --------------------------------------------------------------------------- #
# The text contract
# --------------------------------------------------------------------------- #
def test_format_is_deterministic_and_escapes():
    n1 = rn._checked(
        _note(text='say "hi"\nthen go', quote=["x = `a` + ```b```"]), now=1.0
    )
    n2 = rn._checked(_note(file='we"ird\nname.py', side="", text="whole file"), now=2.0)
    n3 = rn._checked(_note(side="old", start=5, end=7, quote=["p", "q", "r"]), now=3.0)
    n3["status"] = "outdated"
    n1["image"] = "/w/.mindflock_pastes/shot.png"
    text = rn.format_notes([n1, n2, n3])
    assert text == rn.format_notes([n1, n2, n3])
    blocks = text.split("\n\n")
    assert blocks[0].startswith("Review notes from the person reading your diff")
    assert "(3)" in blocks[0]
    assert blocks[1].split("\n") == [
        "Note 1 of 3",
        "File: src/app.py",
        "Line: 2",
        "Code:",
        "````",
        "x = `a` + ```b```",
        "````",
        'Comment: "say \\"hi\\"\\nthen go"',
        "Image: /w/.mindflock_pastes/shot.png",
    ]
    assert blocks[2].split("\n") == [
        "Note 2 of 3",
        'File: "we\\"ird\\nname.py"',
        "Scope: whole file",
        'Comment: "whole file"',
    ]
    lines3 = blocks[3].split("\n")
    assert (
        lines3[2] == "Lines: 5-7 (removed: numbered as in the base, before this change)"
    )
    assert lines3[3].startswith("Status: outdated")


def test_long_quotes_are_cut_for_the_prompt_but_stored_whole():
    quote = ["line %d %s" % (i, "y" * 400) for i in range(40)]
    n = rn._checked(_note(start=1, end=40, quote=quote))
    assert len(n["quote"]) == 40 and len(n["quote"][0]) > 300
    text = rn.format_notes([n])
    assert "(10 more lines not shown)" in text
    assert max(len(s) for s in text.split("\n")) <= 400


def test_plan_batch_caps_and_counts_the_rest():
    notes = [
        rn._checked(_note(start=i, end=i, quote=["q"], text="t" * 3000), now=float(i))
        for i in range(1, 20)
    ]
    batch, text, left = rn.plan_batch(notes)
    assert batch and left == len(notes) - len(batch)
    assert len(text) <= rn.MAX_BATCH_CHARS
    assert [n["start"] for n in batch] == list(range(1, len(batch) + 1))
    # one huge note still goes alone
    big = [rn._checked(_note(text="x" * rn.MAX_TEXT, quote=["z" * 500] * 200, end=201))]
    b, t, left = rn.plan_batch(big)
    assert len(b) == 1 and left == 0
    many = [
        rn._checked(_note(start=i, end=i, quote=["q"]), now=float(i))
        for i in range(1, 80)
    ]
    b, _t, left = rn.plan_batch(many)
    assert len(b) == rn.MAX_BATCH_NOTES and left == 79 - rn.MAX_BATCH_NOTES


# --------------------------------------------------------------------------- #
# The routes, over a real worktree
# --------------------------------------------------------------------------- #
def _git(wt, *args):
    return (
        subprocess.run(
            ["git", "-C", str(wt), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        .stdout.decode()
        .strip()
    )


class _Inst:
    def __init__(self, wt):
        self.wt = str(wt)

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self.wt


@pytest.fixture
def sess(tmp_path, monkeypatch):
    wt = tmp_path / "repo"
    wt.mkdir()
    _git(wt, "init", "-q")
    _git(wt, "config", "user.email", "t@example.com")
    _git(wt, "config", "user.name", "T")
    (wt / "app.py").write_text("a = 1\nold = 0\nc = 3\n")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "init")
    base = _git(wt, "rev-parse", "HEAD")
    (wt / "app.py").write_text("a = 1\nb = 2\nc = 3\n")
    monkeypatch.setitem(server.ENGINE.instances, "rn-sess", _Inst(wt))
    monkeypatch.setattr(server, "_session_fork_point", lambda inst, wtp: base)
    return wt


def _run(coro):
    return json.loads(asyncio.run(coro).body)


def _body(resp):
    return resp.status_code, json.loads(resp.body)


def test_route_crud_status_and_counts(sess):
    code, got = _body(
        routes.review_notes_add(
            "rn-sess",
            {
                "file": "app.py",
                "side": "new",
                "start": 2,
                "quote": ["b = 2"],
                "text": "why b?",
            },
        )
    )
    assert code == 200
    nid = got["note"]["id"]
    _body(
        routes.review_notes_add(
            "rn-sess",
            {
                "file": "app.py",
                "side": "old",
                "start": 2,
                "quote": ["old = 0"],
                "text": "keep old",
            },
        )
    )
    listed = _run(routes.review_notes_list("rn-sess"))
    assert [n["status"] for n in listed["notes"]] == ["current", "current"]
    assert listed["unsent"] == 2
    assert _body(routes.review_note_counts()) == (200, {"counts": {"rn-sess": 2}})
    # the code under the new-side note changes: outdated, still there, same line
    (sess / "app.py").write_text("a = 1\nb = 22\nc = 3\n")
    listed = _run(routes.review_notes_list("rn-sess"))
    new = [n for n in listed["notes"] if n["id"] == nid][0]
    assert (
        new["status"] == "outdated" and new["start"] == 2 and new["quote"] == ["b = 2"]
    )
    # junk in: 400 with the reason; unknown session: 404
    code, got = _body(
        routes.review_notes_add("rn-sess", {"file": "app.py", "text": ""})
    )
    assert code == 400 and "text" in got["error"]
    assert routes.review_notes_add("nope-sess", _note()).status_code == 404
    assert (
        _body(routes.review_notes_update("rn-sess", "rn_missing", {"text": "x"}))[0]
        == 404
    )
    assert _body(routes.review_notes_delete("rn-sess", nid)) == (200, {"ok": True})


def test_a_note_outside_the_worktree_is_never_read(sess):
    rn.add_note("rn-sess", _note(file="../../etc/passwd", start=1, quote=["root"]))
    listed = _run(routes.review_notes_list("rn-sess"))
    assert listed["notes"][0]["status"] == "unknown"


def test_send_delivers_one_prompt_and_stamps_sent(sess, monkeypatch):
    told = []
    monkeypatch.setattr(
        server,
        "_deliver_to_agent",
        lambda inst, title, text, **kw: (
            told.append((title, text, kw)) or ("queued", None)
        ),
    )
    a = rn.add_note("rn-sess", _note(file="app.py", quote=["b = 2"], text="one"))
    b = rn.add_note("rn-sess", _note(file="app.py", side="", text="two"))
    got = _run(routes.review_notes_send("rn-sess", None))
    assert got == {"told": "queued", "sent": 2, "left": 0}
    assert len(told) == 1 and told[0][2] == {"boot": False}
    assert "Note 1 of 2" in told[0][1] and "Note 2 of 2" in told[0][1]
    assert all(n["sent"] and n["sent_via"] == "send" for n in rn.list_notes("rn-sess"))
    # nothing left to send
    resp = asyncio.run(routes.review_notes_send("rn-sess", None))
    assert resp.status_code == 400
    # a re-send of one sent note by id
    got = _run(routes.review_notes_send("rn-sess", {"ids": [a["id"]]}))
    assert got["sent"] == 1 and "Note 1 of 1" in told[-1][1] and "one" in told[-1][1]
    assert b["id"] not in told[-1][1]


def test_send_failure_stamps_nothing(sess, monkeypatch):
    monkeypatch.setattr(
        server,
        "_deliver_to_agent",
        lambda *a, **k: (
            False,
            "the agent isn't running — open the session to start it",
        ),
    )
    rn.add_note("rn-sess", _note(file="app.py"))
    resp = asyncio.run(routes.review_notes_send("rn-sess", None))
    assert resp.status_code == 409 and "isn't running" in json.loads(resp.body)["error"]
    assert rn.list_notes("rn-sess")[0]["sent"] is None


def test_take_marks_pulled_only_unsent(sess):
    a = rn.add_note("rn-sess", _note(file="app.py"))
    b = rn.add_note("rn-sess", _note(file="app.py", start=3, quote=["c = 3"]))
    rn.mark_sent("rn-sess", [b["id"]])
    got = _body(routes.review_notes_take("rn-sess", {"ids": [a["id"], b["id"]]}))
    assert got == (200, {"taken": [a["id"]]})
    assert {n["sent_via"] for n in rn.list_notes("rn-sess")} == {"pulled", "send"}
    assert routes.review_notes_take("rn-sess", {}).status_code == 400


def test_list_with_text_is_the_send_prompt(sess):
    rn.add_note("rn-sess", _note(file="app.py", quote=["b = 2"]))
    got = _run(routes.review_notes_list("rn-sess", unsent=1, text=1))
    assert got["left"] == 0 and len(got["ids"]) == 1
    assert got["text"].startswith("Review notes from the person")
    assert "File: app.py\nLine: 2\nCode:\n```\nb = 2\n```" in got["text"]


def test_routes_are_mounted(sess):
    from fastapi.testclient import TestClient

    c = TestClient(server.app)
    r = c.post(
        "/api/instances/rn-sess/review-notes",
        json={
            "file": "app.py",
            "side": "new",
            "start": 1,
            "quote": ["a = 1"],
            "text": "hi",
        },
    )
    assert r.status_code == 200, r.text
    r = c.get("/api/instances/rn-sess/review-notes")
    assert r.status_code == 200 and r.json()["notes"][0]["status"] == "current"
    assert c.get("/api/review-notes/counts").json() == {"counts": {"rn-sess": 1}}


# --------------------------------------------------------------------------- #
# The MCP pull tool
# --------------------------------------------------------------------------- #
from backend.mcp.protocol import ToolError  # noqa: E402
from tests.unit._mcp_fakes import FakeCtx, make_box, row  # noqa: E402


def _box(me="w1", scope=None):
    rows = [row("orch"), row("w1", parent="orch"), row("other")]
    return make_box(rows, me=me, scope=scope)


NOTES_DOC = {
    "notes": [
        {"id": "rn_1", "status": "current", "sent": None},
        {"id": "rn_2", "status": "outdated", "sent": None},
    ],
    "unsent": 2,
    "text": "Review notes from the person reading your diff in MindFlock (2). …",
    "ids": ["rn_1", "rn_2"],
    "left": 0,
}


def test_mcp_tool_is_served_and_known():
    from backend.mcp import playbooks
    from backend.mcp.tools import build_tools

    box, _, _ = _box()
    tools = {t.name: t for t in build_tools(box)}
    assert "list_review_notes" in tools and "list_review_notes" in playbooks.TOOL_NAMES
    assert len(tools["list_review_notes"].description) < 1500
    assert tools["list_review_notes"].annotations["destructiveHint"] is False
    assert tools["list_review_notes"].annotations["openWorldHint"] is False


def test_mcp_pull_own_notes_and_take():
    box, api, clock = _box()
    api.routes[("GET", "review-notes")] = NOTES_DOC
    api.routes[("POST", "review-notes/take")] = lambda t, p, q: {"taken": p["ids"]}
    got = box.list_review_notes({}, FakeCtx(clock))
    assert (
        got["unsent"] == 2 and got["outdated"] == 1 and got["text"] == NOTES_DOC["text"]
    )
    assert "taken" not in got and "take=true" in got["hint"]
    assert not [c for c in api.calls if c[0] == "POST"]
    got = box.list_review_notes({"take": True}, FakeCtx(clock))
    assert got["taken"] == 2
    posts = [(p, b) for m, p, b in api.calls if m == "POST"]
    assert posts[-1][0] == "/api/instances/w1/review-notes/take"
    assert posts[-1][1] == {"ids": ["rn_1", "rn_2"]}


def test_mcp_nothing_to_pull():
    box, api, clock = _box()
    api.routes[("GET", "review-notes")] = {
        "notes": [],
        "unsent": 0,
        "text": "",
        "ids": [],
        "left": 0,
    }
    got = box.list_review_notes({"take": True}, FakeCtx(clock))
    assert got["unsent"] == 0 and "no unsent" in got["hint"]
    assert not [c for c in api.calls if c[0] == "POST"]


def test_mcp_scope_child_yes_stranger_no_readonly_no_take():
    box, api, clock = _box(me="orch")
    api.routes[("GET", "review-notes")] = NOTES_DOC
    assert box.list_review_notes({"title": "w1"}, FakeCtx(clock))["unsent"] == 2
    with pytest.raises(ToolError):
        box.list_review_notes({"title": "other"}, FakeCtx(clock))
    ro, api2, clock2 = _box(scope="readonly")
    api2.routes[("GET", "review-notes")] = NOTES_DOC
    assert ro.list_review_notes({}, FakeCtx(clock2))["unsent"] == 2
    with pytest.raises(ToolError, match="readonly"):
        ro.list_review_notes({"take": True}, FakeCtx(clock2))
