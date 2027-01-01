"""Leftovers, round 20: what merging v1-wave-1.36 in needed.

Three session-keyed stores v1 added (hand edits waiting to be told, the
ticket a session started from, messages kept for Send again) go with the
session's delete, as made_by_us's table says; the file view's and First
commit's git calls carry the pinned settings (test_git_pins).
"""

from __future__ import annotations

import types

import pytest


@pytest.fixture
def stores(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_HAND_EDITS_FILE", str(tmp_path / "hand_edits.json"))
    monkeypatch.setenv(
        "MINDFLOCK_SESSION_TICKETS_FILE", str(tmp_path / "session_tickets.json")
    )
    monkeypatch.setenv(
        "MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "prompt_queues.json")
    )
    from backend.web.core import send_outcome

    send_outcome._reset_for_tests()
    yield tmp_path
    send_outcome._reset_for_tests()


def _fill(title):
    from backend.web.core import hand_edits, send_outcome, session_tickets

    hand_edits.note(title, "a.py", 3, 4)
    story = types.SimpleNamespace(
        id="1", slug="T-1", name="t", app_url="", state="To do"
    )
    session_tickets.remember(title, "shortcut", story)
    send_outcome.keep(title, "hello", "send box", send_outcome.WHY_NOT_SENT)


def _held(title):
    from backend.web.core import hand_edits, send_outcome, session_tickets

    return (
        bool(hand_edits.counts().get(title)),
        session_tickets.row_field(title) is not None,
        bool(send_outcome.kept(title)),
    )


def test_a_deleted_session_takes_its_hand_edits_ticket_and_kept_messages(stores):
    from backend.web.core import session_removal

    _fill("gone")
    _fill("stays")
    assert _held("gone") == (True, True, True)
    session_removal._forget_session_state("gone")
    assert _held("gone") == (False, False, False)
    assert _held("stays") == (True, True, True)


def test_forget_kept_drops_only_that_session(stores):
    from backend.web.core import send_outcome

    send_outcome.keep("a", "one", "send box", send_outcome.WHY_NOT_SENT)
    send_outcome.keep("b", "two", "send box", send_outcome.WHY_NOT_SENT)
    send_outcome.forget_kept("a")
    send_outcome.forget_kept("nobody")
    assert send_outcome.kept("a") == []
    assert [k["text"] for k in send_outcome.kept("b")] == ["two"]


def test_a_store_that_cannot_be_read_never_stops_the_delete(stores, monkeypatch):
    from backend.web.core import hand_edits, session_removal

    def broken(title):
        raise OSError("unreadable")

    monkeypatch.setattr(hand_edits, "forget", broken)
    _fill("gone")
    session_removal._forget_session_state("gone")
    assert _held("gone")[1:] == (False, False)


@pytest.mark.parametrize(
    "module", ["backend.web.core.first_start", "backend.web.core.workspace_files"]
)
def test_the_new_git_sites_carry_the_pins(module, monkeypatch, tmp_path):
    import importlib
    import subprocess

    from backend import gitutil

    mod = importlib.import_module(module)
    seen = {}

    def fake_run(argv, **kw):
        seen["argv"], seen["env"] = argv, kw.get("env")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    if module.endswith("first_start"):
        mod._git(str(tmp_path), "status")
    else:
        mod._git(str(tmp_path), ["status"])
    assert seen["argv"][: len(gitutil.pin_argv(["git"]))] == gitutil.pin_argv(["git"])
    assert seen["env"] == gitutil.safe_env()
