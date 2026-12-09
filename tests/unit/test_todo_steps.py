"""A to-do's steps can be checked off: ``[{text, expect, done}]`` in the store
(addons/todo/store.py), the one-step toggle ``PATCH {"step": {index, text,
done}}`` on ``/api/todo/items/<id>`` (409 when the list changed under it),
and the MCP side — ``update_todo(steps=…)`` replaces the list, list_todos
rows show how far the person got.

Store/REST tests point the store at a tmp dir (the Assistant module's
``ASSIST_DIR`` / ``ASSIST_TODOS``), never the real ``~/.mindflock-assistant``;
MCP tests run over the fake ``/api/todo`` in :mod:`tests.unit._mcp_fakes`."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.mcp import todos
from backend.mcp.protocol import ToolError, validate
from backend.mcp.tools import build_tools
from backend.web import server
from backend.web.addons import assistant as A
from backend.web.addons.todo import store as S
from backend.web.core import events as E

from tests.unit._mcp_fakes import FakeCtx, make_box, row


@pytest.fixture()
def files(tmp_path, monkeypatch):
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")

    class F:
        todos = d / "todos.json"

        @staticmethod
        def write(items):
            F.todos.write_text(json.dumps(items), encoding="utf-8")

        @staticmethod
        def read():
            return json.loads(F.todos.read_text(encoding="utf-8"))

    return F


@pytest.fixture()
def client(files):
    return TestClient(server.app)  # no lifespan: no auto-source thread


@pytest.fixture()
def changed():
    seen = []

    def cb(env):
        if env["event"] == "addon.todo.changed":
            seen.append(env["data"])

    unsub = E.BUS.subscribe(cb)
    yield seen
    unsub()


STEPS = [
    {"text": "Open staging", "expect": "the login page"},
    {"text": "Click Forgot password", "expect": "an email"},
    "Open the email",
]


def _add(**fields):
    (added,), _ = S.add_items([S.clean_new(dict({"text": "Try reset"}, **fields))])
    return added


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
def test_clean_steps_keeps_done_and_defaults_it_false():
    got = S.clean_steps([{"text": "a", "done": True}, {"text": "b"}, "c"])
    assert got == [
        {"text": "a", "expect": "", "done": True},
        {"text": "b", "expect": "", "done": False},
        {"text": "c", "expect": "", "done": False},
    ]
    with pytest.raises(ValueError, match="done"):
        S.clean_steps([{"text": "a", "done": "yes"}])


def test_old_steps_without_done_read_as_not_done(files):
    files.write(
        [
            {
                "id": "t1",
                "text": "old",
                "done": False,
                "steps": [{"text": "x", "expect": "y"}, "z", {"expect": "no text"}],
            }
        ]
    )
    (item,) = S.list_items()
    assert item["steps"] == [
        {"text": "x", "expect": "y", "done": False},
        {"text": "z", "expect": "", "done": False},
    ]


def test_toggle_one_step_in_place(files, changed):
    item = _add(steps=STEPS)
    tid = item["id"]
    got = S.patch_item(
        tid,
        S.clean_patch(
            {"step": {"index": 1, "text": "Click Forgot password", "done": True}}
        ),
    )
    assert [s["done"] for s in got["steps"]] == [False, True, False]
    assert changed[-1]["reason"] == "updated" and changed[-1]["id"] == tid
    # Stored, and the other steps untouched.
    stored = files.read()[0]["steps"]
    assert stored[1] == {
        "text": "Click Forgot password",
        "expect": "an email",
        "done": True,
    }
    assert stored[0]["text"] == "Open staging" and stored[0]["done"] is False
    # Same state again: nothing to write, nothing announced.
    n = len(changed)
    S.patch_item(
        tid,
        S.clean_patch(
            {"step": {"index": 1, "text": "Click Forgot password", "done": True}}
        ),
    )
    assert len(changed) == n
    # Unticked.
    got = S.patch_item(
        tid,
        S.clean_patch(
            {"step": {"index": 1, "text": "Click Forgot password", "done": False}}
        ),
    )
    assert not any(s["done"] for s in got["steps"])
    # The to-do itself stays open: steps never check it off on their own.
    assert got["done"] is False


def test_toggle_refused_when_the_list_changed(files):
    item = _add(steps=STEPS)
    tid = item["id"]
    with pytest.raises(S.StepConflict):
        S.patch_item(
            tid,
            S.clean_patch(
                {"step": {"index": 0, "text": "Something else", "done": True}}
            ),
        )
    with pytest.raises(S.StepConflict):
        S.patch_item(
            tid,
            S.clean_patch({"step": {"index": 5, "text": "Open staging", "done": True}}),
        )
    # Nothing was written.
    assert not any(s.get("done") for s in files.read()[0]["steps"])
    # A to-do with no steps at all: a conflict too.
    bare = _add(text="no steps")
    with pytest.raises(S.StepConflict):
        S.patch_item(
            bare["id"], S.clean_patch({"step": {"index": 0, "text": "x", "done": True}})
        )


@pytest.mark.parametrize(
    "bad",
    [
        "nope",
        {"text": "a", "done": True},
        {"index": -1, "text": "a", "done": True},
        {"index": True, "text": "a", "done": True},
        {"index": "0", "text": "a", "done": True},
        {"index": 0, "done": True},
        {"index": 0, "text": "  ", "done": True},
        {"index": 0, "text": "a"},
        {"index": 0, "text": "a", "done": 1},
    ],
)
def test_step_toggle_validation(bad):
    with pytest.raises(ValueError):
        S.clean_patch({"step": bad})


def test_step_and_steps_together_are_refused():
    with pytest.raises(ValueError, match="not both"):
        S.clean_patch({"steps": ["a"], "step": {"index": 0, "text": "a", "done": True}})


def test_replacing_steps_starts_the_ticks_over(files):
    item = _add(steps=STEPS)
    S.patch_item(
        item["id"],
        S.clean_patch({"step": {"index": 0, "text": "Open staging", "done": True}}),
    )
    got = S.patch_item(item["id"], S.clean_patch({"steps": ["One", "Two"]}))
    assert got["steps"] == [
        {"text": "One", "expect": "", "done": False},
        {"text": "Two", "expect": "", "done": False},
    ]


# --------------------------------------------------------------------------- #
# REST
# --------------------------------------------------------------------------- #
def test_patch_route_toggles_a_step_and_409s_on_a_stale_one(client, changed):
    r = client.post("/api/todo/items", json={"text": "x", "steps": STEPS})
    tid = r.json()["added"][0]["id"]
    assert [s["done"] for s in r.json()["added"][0]["steps"]] == [False] * 3
    url = "/api/todo/items/%s" % tid
    r = client.patch(
        url, json={"step": {"index": 2, "text": "Open the email", "done": True}}
    )
    assert r.status_code == 200
    assert [s["done"] for s in r.json()["todo"]["steps"]] == [False, False, True]
    assert changed[-1]["reason"] == "updated"
    got = client.get("/api/todo").json()["todos"][0]
    assert got["steps"][2]["done"] is True
    r = client.patch(url, json={"step": {"index": 2, "text": "Moved on", "done": True}})
    assert r.status_code == 409 and "changed" in r.json()["error"]
    r = client.patch(url, json={"step": {"index": "x", "text": "a", "done": True}})
    assert r.status_code == 400
    assert (
        client.patch(
            "/api/todo/items/zz", json={"step": {"index": 0, "text": "a", "done": True}}
        ).status_code
        == 404
    )


# --------------------------------------------------------------------------- #
# MCP
# --------------------------------------------------------------------------- #
def _box(me="w1"):
    box, api, clock = make_box(
        [row("orch"), row("w1", parent="orch", spawned=True), row("other")], me=me
    )
    return box, api, FakeCtx(clock)


def test_update_todo_replaces_steps():
    box, api, ctx = _box()
    api.todos.append({"id": "s0", "text": "x", "done": False, "session": "w1"})
    box.update_todo(
        {
            "id": "s0",
            "answer": "Needs you: try it on staging",
            "steps": [
                {"text": " Open  staging ", "expect": "the login page"},
                "Click Forgot password",
            ],
        },
        ctx,
    )
    (body,) = [b for (m, _, b) in api.calls if m == "PATCH"]
    assert body["steps"] == [
        {"text": "Open staging", "expect": "the login page"},
        {"text": "Click Forgot password"},
    ]
    assert body["answer"] == "Needs you: try it on staging"
    # [] clears; steps alone is a change.
    box.update_todo({"id": "s0", "steps": []}, ctx)
    assert [b for (m, _, b) in api.calls if m == "PATCH"][-1] == {"steps": []}
    with pytest.raises(ToolError, match="steps"):
        box.update_todo({"id": "s0", "steps": [{"expect": "no text"}]}, ctx)
    by = {t.name: t for t in build_tools(box)}
    validate(
        by["update_todo"].input_schema,
        {"id": "s0", "steps": [{"text": "a", "expect": "b", "done": True}]},
    )


def test_list_rows_show_step_progress():
    box, api, ctx = _box()
    api.todos.append(
        {
            "id": "s0",
            "text": "x",
            "done": False,
            "session": "w1",
            "steps": [
                {"text": "a", "expect": "A", "done": True},
                {"text": "b", "expect": ""},
                "c",
            ],
        }
    )
    (r,) = box.list_todos({}, ctx)["todos"]
    assert r["steps_done"] == "1/3" and "steps" not in r
    full = box.list_todos({"id": "s0"}, ctx)["todo"]
    assert full["steps"] == [
        {"text": "a", "expect": "A", "done": True},
        {"text": "b", "done": False},
        {"text": "c", "done": False},
    ]


def test_descriptions_ask_for_hands_on_steps():
    for d in (todos.D_ADD, todos.D_UPDATE):
        assert "steps" in d and "one" in d.lower() and "expect" in d
        assert len(d) <= 1500
    assert "checkbox" in todos.D_ADD
    assert "steps_done" in todos.D_LIST
