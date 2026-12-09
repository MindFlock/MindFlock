"""To-do auto worker (addons/todo/auto.py) after the dedupe (docs/vision/todo.md
"Dedupe"): Verify, a route at a Wait-for-me stop and a team-run escalation no
longer get To-do copies — the To-do dialog's Blocking group shows them live.
The slow pass closes any copy still open (``auto_closed``, History keeps it)
and never touches an agent's or a person's to-do. The To-do store is a tmp
dir (never the real ``~/.mindflock-assistant``)."""

from __future__ import annotations

import threading

import pytest

from backend.web.addons import assistant as A
from backend.web.addons.todo import auto, store as S


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")
    return d


@pytest.fixture()
def emitted(monkeypatch):
    """Every ``addon.todo.changed`` the store announces."""
    from backend.web.core import events

    seen = []
    real = events.BUS.emit

    def emit(name, *a, **kw):
        if name == "addon.todo.changed":
            seen.append(kw.get("data"))
        return real(name, *a, **kw)

    monkeypatch.setattr(events.BUS, "emit", emit)
    return seen


def _add(**kw):
    added, _ = S.add_items([S.clean_new(kw)])
    return added[0]


def _open():
    return [i for i in S.list_items() if not i["done"]]


# What the old copying code wrote, one of each kind.
OLD_COPIES = (
    dict(
        text="Click Save",
        kind="manual_test",
        source="verify",
        session="sess-a",
        key="verify:sess-a:s1",
    ),
    dict(
        text="Pick a branch",
        kind="needs_you",
        source="flight",
        session="sess-b",
        key="flight:f1:s2:100",
    ),
    dict(
        text="alice: stuck",
        kind="needs_you",
        source="run",
        session="alice",
        key="run:r_abcd:t1:stuck",
    ),
)


# --------------------------------------------------------------------------- #
# No more copies
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "env",
    [
        {"event": "session.test_plan_checked", "session": "sess-a", "data": {}},
        {"event": "session.test_plan_settled", "session": "sess-a", "data": {}},
        {"event": "flight.needs_you", "data": {"id": "f1", "text": "Go?"}},
        {
            "event": "run.needs_you",
            "session": "alice",
            "data": {"run": "r_abcd", "task": "t1", "reason": "stuck"},
        },
    ],
)
def test_a_needs_you_event_adds_no_item(env):
    auto.handle(env)
    assert S.list_items() == []


def test_the_bus_callback_ignores_the_old_auto_events():
    src = auto.AutoSources()
    for name in ("flight.needs_you", "run.needs_you", "session.test_plan_checked"):
        src.on_event({"event": name, "data": {}})
    assert src._q.qsize() == 0


# --------------------------------------------------------------------------- #
# Retiring the old copies
# --------------------------------------------------------------------------- #
def test_the_pass_closes_every_old_copy_once(emitted):
    for c in OLD_COPIES:
        _add(**c)
    emitted.clear()
    auto.reconcile()
    items = S.list_items()
    assert len(items) == 3
    assert all(i["done"] and i[S.AUTO_CLOSED] is True for i in items)
    assert len(emitted) == 1  # one change, one event
    # Nothing left: the next pass writes nothing and announces nothing.
    auto.reconcile()
    assert len(emitted) == 1
    # History still lists them.
    assert {h["key"] for h in S.history()} == {c["key"] for c in OLD_COPIES}


def test_the_pass_keeps_agent_person_and_follow_up_items():
    keep = [
        _add(text="Try the login on a phone", kind="manual_test", source="agent"),
        _add(text="Decide on the name", kind="needs_you"),
        _add(text="Plain task"),
        _add(
            text="Follow-up: deploy — failed",
            kind="needs_you",
            source="agent",
            key="followup:ab12cd34",
        ),
    ]
    _add(**OLD_COPIES[1])
    assert auto.retire() and len(_open()) == 4
    assert {i["id"] for i in _open()} == {k["id"] for k in keep}


def test_a_copy_already_ticked_off_stays_a_persons_close():
    item = _add(**OLD_COPIES[0])
    S.patch_item(item["id"], {"done": True})
    assert auto.retire() == []
    assert S.AUTO_CLOSED not in S.list_items()[0]


def test_an_unreadable_list_is_left_alone(files):
    (files / "todos.json").write_text("[{broken", encoding="utf-8")
    auto.reconcile()  # never raises, never overwrites
    assert (files / "todos.json").read_text(encoding="utf-8") == "[{broken"


# --------------------------------------------------------------------------- #
# What the worker still does
# --------------------------------------------------------------------------- #
def test_the_bus_callback_only_queues_what_it_watches():
    src = auto.AutoSources()
    src.on_event({"event": "session.deleted", "session": "x", "data": {}})
    src.on_event({"event": "session.created", "data": {}})
    src.on_event("not even a dict")  # never raises
    assert src._q.qsize() == 1


def test_a_failing_handler_does_not_kill_the_worker(monkeypatch):
    calls = []
    done = threading.Event()

    def handle(env):
        calls.append(env["event"])
        if len(calls) == 1:
            raise RuntimeError("boom")
        done.set()

    monkeypatch.setattr(auto, "handle", handle)
    monkeypatch.setattr(auto, "FIRST_RECONCILE_S", 3600.0)
    src = auto.AutoSources()
    subs = []
    src.start(lambda name, cb: subs.append(cb) or (lambda: None))
    subs[0]({"event": "session.turn_ended", "session": "a", "data": {}})
    subs[0]({"event": "session.deleted", "session": "a", "data": {}})
    assert done.wait(5)
    src.stop()
    assert calls == ["session.turn_ended", "session.deleted"]


def test_the_first_pass_retires_old_copies(monkeypatch):
    _add(**OLD_COPIES[2])
    monkeypatch.setattr(auto, "FIRST_RECONCILE_S", 0.0)
    passed = threading.Event()
    real = auto.reconcile

    def reconcile():
        real()
        passed.set()

    monkeypatch.setattr(auto, "reconcile", reconcile)
    src = auto.AutoSources()
    src.start(lambda name, cb: lambda: None)
    try:
        assert passed.wait(5)
    finally:
        src.stop()
    assert _open() == []
