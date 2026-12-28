"""A session that has done its work is never "Waits for sign-in" on the
login probe alone (judge 8 review, fix 0).

One probe that finds no login file (a key in the environment, the
keychain, another home, a sign-out later) turned every finished session of
that agent into "Waits for sign-in" and hid its Ready to review. The probe
now blocks only a session that has not completed a turn; one that has is
blocked only on what can really be seen (the CLI's own auth failure, its
sign-in screen up now, or its agent gone while the person tries to go on).
The cases are the shared fixture the web's ``agentBlocked`` reads too."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import words
from backend.web.core import agent_block as AB
from backend.web.core import decisions as D

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "frontend/src/__tests__/fixtures/agentBlock.json"
)
CASES = json.loads(FIXTURE.read_text())["cases"]
LOGINS = {
    "out": {"installed": True, "logged_in": False},
    "in": {"installed": True, "logged_in": True},
    "unknown": {"installed": True, "logged_in": None},
    "missing": {"installed": False, "logged_in": None},
}
NOW = 900_000.0
FINISHED = {"last_turn": "Done: fixed it", "tokens": 52000, "diff_stat": {"files": 3}}


def _row(**kw):
    base = {
        "title": "csv-export",
        "repo": "/src/acme-api",
        "branch": "feat/csv-export",
        "provider": "codex",
        "program": "codex",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def _probe(login):
    return lambda name: dict(LOGINS[login], name=name)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_shared_cases(case):
    got = AB.row_block(
        _row(**case["row"]),
        login_of=_probe(case["login"]),
        screen_of=lambda row: case["screen"],
    )
    want = case["expect"]
    if want is None:
        assert got is None
    else:
        assert got == dict(want, name="codex")


def test_the_screen_is_the_providers_own_sign_in_screen():
    row = _row(
        provider="claude",
        program="claude",
        activity="clarify",
        asking={"kind": "dialog", "text": "Select login method:\n 1. Claude account"},
        **FINISHED,
    )
    got = AB.row_block(row, login_of=_probe("in"))
    assert got == {"name": "claude", "why": "signed_out", "exited": False}
    # A question in prose, or any other dialog, is not its sign-in screen.
    row["asking"] = {"kind": "question", "text": "Please run /login?"}
    assert AB.row_block(row, login_of=_probe("in")) is None
    row["asking"] = {"kind": "dialog", "text": "Allow uv add redis?"}
    assert AB.row_block(row, login_of=_probe("out")) is None


def _finished_row():
    row = _row(ready_to_check={"card": True, "since": NOW - 200}, **FINISHED)
    row["agent_block"] = AB.row_block(row, login_of=_probe("out"))
    return row


def test_a_finished_session_stays_ready_to_review_for_the_cli_and_phone():
    row = _finished_row()
    assert row["agent_block"] is None
    rs = words.row_status(row)
    assert rs["state"] == "review" and rs["line"] == "Ready to review"


def test_a_finished_session_keeps_its_review_card_and_gets_no_sign_in_card():
    row = _finished_row()
    review = {
        "id": "c_csv",
        "session": "csv-export",
        "title": "Add CSV export",
        "branch": "feat/csv-export",
        "base": "main",
        "diff": {"files": 3, "added": 71, "removed": 4},
        "finished_at": NOW - 200,
        "summary": "Invoices can now be downloaded as a CSV file.",
        "verdict": {"state": "open"},
    }
    cards = D.build([row], [], now=NOW, reviews=[review], autopilot={})
    assert [c["kind"] for c in cards] == ["review"]
    assert D.public(cards[0])["line"] == {"state": "review", "word": "Ready to review"}


def test_a_fresh_session_still_waits_for_sign_in_everywhere():
    row = _row(tokens=0)
    row["agent_block"] = AB.row_block(row, login_of=_probe("out"))
    assert row["agent_block"] == {"name": "codex", "why": "signed_out", "exited": False}
    assert words.row_status(row)["state"] == "waiting"
    assert [c["kind"] for c in D.build([row], [], now=NOW)] == ["sign_in"]
