"""The turn guard (backend.web.core.turn_guard): a running agent whose turns
end on an error outside its task (a drive that stopped answering under it)
is noticed at the first one, the cause repaired when MindFlock can, the
agent told to carry on, and a person asked at once when it cannot. It never
loops: the continues are bounded.

The provider owns the words: Claude declares its turn faults as data
(``CLAUDE_TURN_FAULTS``), matched against what its ``StopFailure`` hook
recorded.
"""

from __future__ import annotations

import json
import time
import types

import pytest

from backend import providers, wsl_drvfs
from backend.providers import activity_markers as am
from backend.providers import claude_signals
from backend.providers import start_failures as sf
from backend.web.core import prompt_queue, turn_guard
from backend.web.core.send_outcome import CONTINUE_AFTER_FAULT

POLICY = "/mnt/c/Program Files/ClaudeCode/managed-settings.json"
#: What the session's turns said (2026-12-22), as the StopFailure hook keeps it.
API_ERROR = (
    "API Error: Unable to read managed policy settings. This machine may "
    "require organization login enforcement, but the policy file failed to "
    "load. Contact your administrator. Detail: %s: Settings file could not be "
    "read: EIO: i/o error, stat '%s'" % (POLICY, POLICY)
)
TITLE = "longrun"


class Inst:
    Program = "claude"


class Srv:
    def __init__(self):
        self.emitted = []

    def _emit_queue_changed(self, title):
        self.emitted.append(title)


@pytest.fixture(autouse=True)
def _world(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(tmp_path / "activity"))
    (tmp_path / "activity").mkdir()
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "queue.json"))
    todos = []
    from backend.web.addons.todo import store

    def add_items(entries):
        for e in entries:
            hit = next(
                (t for t in todos if not t.get("done") and t["key"] == e["key"]), None
            )
            if hit is not None:
                hit.update(e)
            else:
                todos.append(dict(e, id=str(len(todos)), done=False))
        return todos, []

    def patch_item(item_id, changes):
        next(t for t in todos if t["id"] == item_id).update(changes)

    monkeypatch.setattr(store, "add_items", add_items)
    monkeypatch.setattr(store, "list_items", lambda: list(todos))
    monkeypatch.setattr(store, "patch_item", patch_item)
    # Off WSL unless a test says otherwise; the policy file answers.
    monkeypatch.setattr(wsl_drvfs, "applies", lambda: False)
    monkeypatch.setattr(
        sf,
        "probe_paths",
        lambda paths, timeout=3.0: {p: PROBE["answer"] for p in paths},
    )
    PROBE["answer"] = (sf.PROBE_OK, "")
    turn_guard._reset_for_tests()
    yield todos
    turn_guard._reset_for_tests()


PROBE = {"answer": (sf.PROBE_OK, "")}


def _name():
    return turn_guard._tmux_name(TITLE)


def _turn_failed(message=API_ERROR, error="unknown", ts=None):
    """The StopFailure hook's two files, as it writes them."""
    ts = time.time() if ts is None else ts
    d = am.marker_dir()
    safe = am.safe_session_name(_name())
    (d / (safe + claude_signals.FAILURE_SUFFIX)).write_text(
        json.dumps(
            {"ts": ts, "error": error, "details": "", "message": message, "profile": ""}
        )
    )
    (d / (safe + ".json")).write_text(json.dumps({"state": "idle", "ts": int(ts)}))
    return ts


def _hook(ev, state, ts=None):
    ts = time.time() if ts is None else ts
    am.marker_path(_name()).write_text(
        json.dumps({"state": state, "ts": int(ts), "ev": ev})
    )


def _row():
    """The row's ``turn_failure`` as the server builds it."""
    f = providers.resolve("claude").turn_failure(_name())
    return None if f is None else {"kind": f["kind"], "error": f["error"]}


def _run(fn, *args):
    fn(*args)


def _observe(srv, activity="idle", now=None):
    turn_guard.observe(srv, TITLE, Inst(), activity, _row(), now=now, start=_run)


def _queued():
    return [i["text"] for i in prompt_queue.get_state(TITLE)["items"]]


# --------------------------------------------------------------------------- #
# The provider's data
# --------------------------------------------------------------------------- #
def test_claude_declares_the_fault_and_reads_the_file_from_it():
    _turn_failed()
    failure, ts = providers.resolve("claude").turn_fault(_name())
    assert (failure.cause, failure.errno, failure.path) == (sf.IO_ERROR, "EIO", POLICY)
    assert failure.retry is True and ts > 0


def test_the_sentence_cut_short_is_still_the_fault():
    _turn_failed("API Error: Unable to read managed policy settings. This machine")
    failure, _ts = providers.resolve("claude").turn_fault(_name())
    assert failure.cause == sf.IO_ERROR and failure.path == "" and failure.retry


def test_an_ordinary_api_error_is_not_a_fault():
    _turn_failed("API Error: 529 Overloaded", error="server_error")
    assert providers.resolve("claude").turn_fault(_name()) is None


def test_a_limit_or_a_sign_in_is_never_a_fault():
    # Even with the words in it: the CLI filed it as something else.
    _turn_failed(error="rate_limit")
    assert providers.resolve("claude").turn_fault(_name()) is None
    _turn_failed(error="authentication_failed")
    assert providers.resolve("claude").turn_fault(_name()) is None


def test_a_cli_that_declares_nothing_has_no_faults():
    assert providers.resolve("goose").turn_fault_patterns() == ()
    assert providers.resolve("goose").turn_fault("mindflock_x") is None


# --------------------------------------------------------------------------- #
# Repair, then continue
# --------------------------------------------------------------------------- #
def test_the_file_answers_so_the_agent_is_told_to_carry_on(_world):
    srv = Srv()
    _turn_failed()
    _observe(srv)
    assert _queued() == [CONTINUE_AFTER_FAULT]
    assert srv.emitted == [TITLE]
    assert turn_guard.row_state(TITLE)["state"] == turn_guard.CONTINUED
    assert _world == []  # nobody is asked
    # The same failed turn again on the next tick: nothing more.
    _observe(srv)
    assert _queued() == [CONTINUE_AFTER_FAULT]


def test_under_wsl_the_drive_is_repaired_first(monkeypatch, _world):
    calls = []

    def ensure(force=False, repair=True):
        calls.append(force)
        return [wsl_drvfs.Drive("c", "/mnt/c", wsl_drvfs.REMOUNTED, "EIO")]

    monkeypatch.setattr(wsl_drvfs, "applies", lambda: True)
    monkeypatch.setattr(wsl_drvfs, "ensure", ensure)
    monkeypatch.setattr(wsl_drvfs, "drive_of", lambda p: "c")
    _turn_failed()
    _observe(Srv())
    assert calls == [True]
    assert _queued() == [CONTINUE_AFTER_FAULT]
    assert _world == []


def test_a_drive_that_cannot_be_repaired_asks_a_person_at_once(monkeypatch, _world):
    drive = wsl_drvfs.Drive(
        "c", "/mnt/c", wsl_drvfs.BROKEN, "EIO", wsl_drvfs.NOT_INSTALLED
    )
    monkeypatch.setattr(wsl_drvfs, "applies", lambda: True)
    monkeypatch.setattr(wsl_drvfs, "ensure", lambda force=False, repair=True: [drive])
    monkeypatch.setattr(wsl_drvfs, "drive_of", lambda p: "c")
    monkeypatch.setattr(wsl_drvfs, "last", lambda letter: drive)
    _turn_failed()
    _observe(Srv())
    assert _queued() == []  # nothing is typed into a session that cannot run
    (todo,) = _world
    assert todo["kind"] == "needs_you" and todo["session"] == TITLE
    assert todo["key"] == turn_guard.TODO_KEY + TITLE
    assert todo["text"] == "longrun can't carry on: Windows drive not answering"
    assert POLICY in todo["details"]
    assert "mindflock wsl-drive install" in todo["details"]  # the repair's own words
    assert "Unable to read managed policy settings" in todo["details"]
    assert turn_guard.row_state(TITLE)["state"] == turn_guard.ASKED


def test_a_file_that_still_cannot_be_read_asks_a_person_at_once(_world):
    PROBE["answer"] = (sf.PROBE_ERROR, "EIO")
    _turn_failed()
    _observe(Srv())
    assert _queued() == []
    assert len(_world) == 1 and not _world[0]["done"]


def test_once_the_file_answers_the_asked_session_carries_on(_world):
    srv = Srv()
    PROBE["answer"] = (sf.PROBE_ERROR, "EIO")
    ts = _turn_failed()
    _observe(srv, now=ts + 1)
    # Looked at again only after a while, never every tick.
    PROBE["answer"] = (sf.PROBE_OK, "")
    _observe(srv, now=ts + 5)
    assert _queued() == []
    _observe(srv, now=ts + 1 + turn_guard.RECHECK_S + 1)
    assert _queued() == [CONTINUE_AFTER_FAULT]
    assert _world[0]["done"] is True  # its To-do closed by itself


def test_a_failure_too_old_to_be_current_is_still_watched(_world):
    # Seventeen hours on, the CLI's report is "history" to the row. The
    # session is still stopped where it failed, and still gets its continue.
    srv = Srv()
    PROBE["answer"] = (sf.PROBE_ERROR, "EIO")
    ts = _turn_failed(ts=time.time() - 10)
    _observe(srv, now=ts + 1)
    assert len(_world) == 1
    PROBE["answer"] = (sf.PROBE_OK, "")
    later = ts + 17 * 3600
    turn_guard.observe(srv, TITLE, Inst(), "idle", None, now=later, start=_run)
    assert _queued() == [CONTINUE_AFTER_FAULT]


# --------------------------------------------------------------------------- #
# Never loop
# --------------------------------------------------------------------------- #
def test_the_continues_are_bounded_and_then_a_person_is_asked(_world):
    srv = Srv()
    base = time.time() - 600
    for n in range(turn_guard.MAX_CONTINUES):
        _turn_failed(ts=base + n * 10)
        _observe(srv, now=base + n * 10 + 1)
        assert _queued() == [CONTINUE_AFTER_FAULT], n
        # The queue types it; the turn runs…
        prompt_queue.clear(TITLE)
        _hook("UserPromptSubmit", "working", ts=base + n * 10 + 2)
        _observe(srv, "working", now=base + n * 10 + 3)
    assert _world == []
    # …and fails the same way once more.
    last = base + turn_guard.MAX_CONTINUES * 10
    _turn_failed(ts=last)
    _observe(srv, now=last + 1)
    assert _queued() == []
    (todo,) = _world
    assert "%d times" % turn_guard.MAX_CONTINUES in todo["details"]
    assert "stopped asking" in todo["details"]
    # Nothing more is sent however long it stays that way.
    for k in range(1, 6):
        _observe(srv, now=last + 1 + k * (turn_guard.RECHECK_S + 1))
    turn_guard.observe(
        srv, TITLE, Inst(), "idle", None, now=last + 5 * 3600, start=_run
    )
    assert _queued() == []
    assert len(_world) == 1


def test_a_turn_that_ends_well_ends_it(_world):
    srv = Srv()
    PROBE["answer"] = (sf.PROBE_ERROR, "EIO")
    ts = _turn_failed(ts=time.time() - 60)
    _observe(srv, now=ts + 1)
    assert not _world[0]["done"]
    # A person fixed it and typed something; the turn ended normally.
    _hook("Stop", "idle", ts=ts + 30)
    _observe(srv, now=ts + 31)
    assert _world[0]["done"] is True
    assert turn_guard.row_state(TITLE) is None


def test_a_continue_nobody_took_goes_to_a_person(_world):
    srv = Srv()
    ts = _turn_failed(ts=time.time() - 5)
    _observe(srv, now=ts + 1)
    assert _queued() == [CONTINUE_AFTER_FAULT]
    _observe(srv, now=ts + 1 + turn_guard.UNDELIVERED_S + 1)
    (todo,) = _world
    assert "has not been taken" in todo["details"]
    assert _queued() == [CONTINUE_AFTER_FAULT]  # not queued twice


def test_a_paused_queue_with_prompts_is_left_alone(_world):
    prompt_queue.enqueue(TITLE, "the person's own prompt")
    prompt_queue.set_flags(TITLE, enabled=False)
    _turn_failed()
    _observe(Srv())
    assert _queued() == ["the person's own prompt"]
    (todo,) = _world
    assert "queue is paused" in todo["details"]


def test_a_row_with_no_failure_reads_nothing(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("asked the provider for a row with no failure")

    monkeypatch.setattr(providers, "resolve", boom)
    turn_guard.observe(Srv(), TITLE, Inst(), "idle", None, start=_run)
    turn_guard.observe(Srv(), TITLE, Inst(), "working", None, start=_run)
    assert turn_guard.row_state(TITLE) is None


def test_rename_and_forget(_world):
    PROBE["answer"] = (sf.PROBE_ERROR, "EIO")
    _turn_failed()
    _observe(Srv())
    turn_guard.rename(TITLE, "renamed")
    assert turn_guard.row_state(TITLE) is None
    assert turn_guard.row_state("renamed")["state"] == turn_guard.ASKED
    assert [t["key"] for t in _world if not t["done"]] == ["turn-fault:renamed"]
    turn_guard.forget("renamed")
    assert all(t["done"] for t in _world)


def test_the_continue_reads_as_a_continue_to_the_headline_reader():
    from backend import task_headline
    from backend.web.core import send_outcome

    assert CONTINUE_AFTER_FAULT in send_outcome.CONTINUATIONS
    assert CONTINUE_AFTER_FAULT.startswith(send_outcome.CONTINUE_LEAD)
    assert "your last turn was cut off" in task_headline._RESUME_HEADS
