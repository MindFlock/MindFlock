"""Autopilot says plainly when a repository's commands wait on a person
(core/setup_trust.py): setup or a check waiting for approval is a visible
wait, never "checks running", and a check the person declined stops the
chain without sending the agent to "fix" it."""

from __future__ import annotations

import os
import types

import pytest

from backend import session
from backend.web.core import autopilot as ap
from backend.web.core import autopilot_driver as driver
from backend.web.core import worktree_setup as ws


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", os.path.join(tmp_path, "ap.json"))
    monkeypatch.setattr(driver, "_run_member", lambda title: None)


def _rec(**over):
    r = ap._blank()
    r.update({"depth": "push", "state": "running", "commits": 1})
    r.update(over)
    return r


def _snap(**over):
    s = {
        "stage": "committed",
        "failed_step": "",
        "failed_hook": "",
        "dirty": False,
        "beyond_base": 1,
        "activity": "idle",
        "limited": False,
        "queue_pending": False,
        "check": None,
        "check_required": True,
        "pr_checks": "ok",
        "merge_blockers": [],
        "on_base_branch": False,
        "branch": "feature/x",
        "has_origin": True,
        "now": 10_000.0,
    }
    s.update(over)
    return s


def _decide(snap):
    action, detail = ap.next_action(_rec(), snap)
    return driver._check_trust_says(action, detail, snap)


def test_a_check_waiting_for_approval_says_so():
    action, detail = _decide(_snap(check={"state": "approval", "sha": ""}))
    assert action == "wait"
    assert (
        detail["reason"]
        == "waiting for your approval of the repository's check command"
    )


def test_a_declined_check_stops_without_a_fix_for_the_agent():
    check = {"state": "failed", "sha": "", "declined": True}
    action, detail = _decide(_snap(check=check))
    assert action == "stop" and "fix" not in detail
    assert "you declined the repository's check command" in detail["reason"]


def test_an_ordinary_failed_check_is_still_the_agents_to_fix():
    action, detail = _decide(_snap(check={"state": "failed", "sha": ""}))
    assert action == "stop" and detail["fix"] == "check"


def test_setup_waiting_for_approval_is_a_visible_wait(tmp_path, monkeypatch):
    wt = tmp_path / "wt"
    wt.mkdir()
    ws._write_status(str(wt), ws.SETUP_STATUS, {"state": "approval", "hold": True})
    inst = types.SimpleNamespace(
        Started=lambda: True,
        Status=session.Running,
        GetWorktreePath=lambda: str(wt),
    )
    srv = types.SimpleNamespace(
        ENGINE=types.SimpleNamespace(instances={"s1": inst}),
        _budget_locked=lambda title: False,
    )
    monkeypatch.setattr(driver, "_server", lambda: srv)
    ap.arm("s1", "push")
    assert ap.get("s1")["state"] == "running"
    assert driver._autopilot_observe("s1") is None
    rec = ap.get("s1")
    assert rec["note"] == "waiting for your approval of the repository's setup commands"
    assert rec["state"] == "running"  # a wait, not a halt
