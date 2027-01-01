"""Needs you: the count, the list, the stack and the phone hold the same cards
(SPEC §6.4, OD-84), for every card kind the server can send.

The judge of 1.0 found a card that was counted ("Needs you 10") and drawn on
the phone but could not be answered on the desktop: ``device_takes`` ("Can
mac-mini take sessions when this computer runs short?") opened an empty Your
list, and J stepped past it. A new kind must never again be counted but not
drawn.

This file keeps ``frontend/src/__tests__/fixtures/serverCardKinds.json``: one
card of every kind the server makes (core.card_answer's two tables, which
``test_card_answer`` pins to every builder), passed through the server's own
:func:`decisions.build` and :func:`decisions.public`. A new kind fails here
until the fixture has it (``MF_UPDATE_FIXTURE=1`` rewrites it). Here: the
count is one per card, and the phone (``mobile-stack.js`` under node) can
answer each. ``frontend/src/__tests__/servedCards.test.ts`` reads the same
file: the desktop's stack and list column hold exactly these cards, each one
answerable.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import needs_you as NY
from backend.web.core import placement as P

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "frontend" / "src" / "__tests__" / "fixtures" / "serverCardKinds.json"
STACK = ROOT / "backend" / "web" / "static" / "mobile-stack.js"
NOW = 1_800_000_000.0

#: Each kind's group as its builder sets it (the test's own reading of
#: SPEC §6.4's table; MindFlock's own asks are set by ``build`` itself).
BAND = {
    "finish_line": "to_check",
    "permission": "blocked",
    "choice": "blocked",
    "question": "blocked",
    "plan": "blocked",
    "team_step": "blocked",
    "stop": "blocked",
    "paused": "blocked",
    "ship": "blocked",
    "ready_for_pr": "blocked",
    "setup": "blocked",
    "scope": "blocked",
    "budget": "blocked",
    "memory": "blocked",
    "unsent": "blocked",  # a sentence that may not have reached its agent
    "failed_stop": "trouble",
    "scheduled_failure": "trouble",
    "agent_closed": "trouble",
    "sign_in": "trouble",
    "couldnt_start": "trouble",
    "checks": "trouble",
    "pr_checks": "trouble",
    "branch_moved": "trouble",
    "review": "to_check",
    # Finished, nobody committed it (walk F7): work to look over.
    "finished": "to_check",
    "verify_stop": "to_check",
    "verify": "to_check",
    "followup": "to_check",
    "overlap": "to_check",
    "live_check": "to_check",
    "project_production": "blocked",
    "approval": "yours",
    "home_held": "blocked",
    "home_interview": "blocked",
    "home_confirm": "blocked",
}

#: Kinds whose card is about no one session.
NO_SESSION = {
    "overlap",
    "approval",
    "scheduled_failure",
    "project_production",
    "finish_line",
    "home_held",
    "home_interview",
    "home_confirm",
} | set(D.MINDFLOCK_ASKS)


def every_kind() -> list:
    return sorted(set(CA.RELAY_KIND) | set(CA.NOT_PUSHED))


def _takes_card() -> dict:
    """The real "Can mac-mini take sessions…?" card, from core.placement."""
    asks = [
        {
            "device": "mac-mini",
            "label": "mac-mini",
            "question": P.TAKES_QUESTION % "mac-mini",
            "since": NOW - 600,
        }
    ]
    orig = P.takes_asks
    P.takes_asks = lambda now=None: asks
    try:
        (card,) = P.takes_cards(NOW)
    finally:
        P.takes_asks = orig
    return card


def _home_card(kind: str) -> dict:
    """Home's own question, from core.decisions_home's real builders."""
    from backend.web.core import decisions_home as DH

    entry = {
        "id": "h0123456789ab",
        "at": NOW - 300,
        "text": "Add a CSV export to the usage report",
    }
    leg = {"id": "l1", "text": entry["text"], "kind": "new"}
    if kind == "home_held":
        return DH._held_card(
            entry,
            dict(leg, state="held"),
            [{"label": "usage-report · rig"}, {"label": "A new session · rig"}],
            "Only 'usage' points to usage-report",
            NOW,
        )
    if kind == "home_interview":
        view = {
            "step": "asking",
            "question": {
                "id": "for",
                "ask": "Who is it for?",
                "picks": ["Me", "My team"],
                "n": 1,
                "of": 4,
            },
        }
        return DH._keyed(DH._interview_card(entry, leg, view, NOW))
    conf = {
        "id": "c0123456789",
        "act": "close",
        "words": "Close usage-report?",
        "state": "asked",
    }
    return DH._keyed(DH._confirm_card(entry, conf, NOW))


def _card(kind: str, i: int) -> dict:
    if kind == "device_takes":
        return _takes_card()
    if kind.startswith("home_"):
        return _home_card(kind)
    title = "" if kind in NO_SESSION else "s-" + kind.replace("_", "-")
    card = {
        "id": D._card_id(kind, "fixture:%s" % kind),
        "kind": kind,
        "glyph": D.GLYPHS.get(kind, "k-question"),
        "band": BAND.get(kind, "yours"),
        "session": {"title": title, "agent": "claude", "device": ""} if title else None,
        "subject": "mac-mini" if kind in D.MINDFLOCK_ASKS else "acme-api",
        "since": NOW - 3600 + i * 60,
        "age_text": "",
        "headline": "The %s card: what happened, in a sentence" % kind,
        "look_at": {"text": "The one thing to look at"},
        "folds": [],
        "yes": D._yes("Yes", "What Yes does"),
        "no": D._no("No", "What No does"),
        "extras": [],
    }
    if kind == "todo" or kind == "approval":
        card["_key"] = "todo:t-fixture"
    if kind == "scheduled_failure":
        card["_key"] = "unattended:nightly@1"
    if kind == "choice":
        card["yes"] = card["no"] = None
        card["choice"] = {
            "options": [
                {"key": "1", "label": "Redis", "op": "pick:1"},
                {"key": "2", "label": "Postgres", "op": "pick:2"},
            ],
            "more": False,
        }
    if kind == "overlap":
        card["alt"] = D._btn("Or: the other goes first", "The other order", "alt")
        card["overlap"] = {
            "path": "src/a.py",
            "paths": ["src/a.py"],
            "sessions": ["s-a", "s-b"],
        }
    return card


def served() -> list:
    """Every kind's card as ``GET /api/decisions`` serves it."""
    cards = [_card(k, i) for i, k in enumerate(every_kind())]
    built = D.build([], [], now=NOW, cards_in=cards)
    return [D.public(c) for c in built]


def test_the_fixture_holds_every_kind_the_server_makes():
    cards = served()
    body = (
        json.dumps({"kinds": every_kind(), "cards": cards}, indent=1, sort_keys=True)
        + "\n"
    )
    if os.environ.get("MF_UPDATE_FIXTURE"):
        FIXTURE.write_text(body)
    assert (
        FIXTURE.read_text() == body
    ), "a kind changed: run with MF_UPDATE_FIXTURE=1 and run servedCards.test.ts"
    assert sorted(c["kind"] for c in cards) == every_kind()


def test_every_kind_has_its_group_here_none_by_default():
    """A new kind (the plan-approval card another worker builds among them)
    must say where it waits: a kind missing from :data:`BAND` would fall into
    From your list here, and this file would then pin it there unseen."""
    missing = [k for k in every_kind() if k not in BAND and k not in D.MINDFLOCK_ASKS]
    assert (
        missing == []
    ), "a new card kind needs its group in BAND (SPEC §6.4): %s" % ", ".join(missing)
    # The card for approving a plan is one of them, and waits on you.
    assert "plan" in every_kind() and BAND["plan"] == "blocked"
    assert {c["kind"]: c["band"] for c in served()}["plan"] == "blocked"


def test_the_count_is_one_per_card():
    cards = served()
    over = NY.overview(cards)
    assert over["count"] == len(cards) == len(every_kind())
    assert sum(g["count"] for g in over["groups"]) == len(cards)
    # Every card has a ref of its own: the list, the stack and the phone find
    # each by it, and none stands for two.
    assert len({c["ref"] for c in cards}) == len(cards)


def test_mindflocks_own_questions_wait_on_you_with_their_own_glyph():
    """SPEC §6.4: "account or memory asks" are in Waiting on you; From your
    list is to-dos only. The glyphs are SPEC §6.2's (k-move, k-account)."""
    by_kind = {c["kind"]: c for c in served()}
    for kind, glyph in D.MINDFLOCK_ASKS.items():
        assert (by_kind[kind]["band"], by_kind[kind]["glyph"]) == ("blocked", glyph)
    assert by_kind["device_takes"]["glyph"] == "k-move"
    assert by_kind["account_switch"]["glyph"] == "k-account"
    # And only a to-do is From your list.
    assert [c["kind"] for c in by_kind.values() if c["band"] == "yours"] == ["approval"]


def test_the_takes_card_is_answered_by_its_yes_and_no():
    card = _takes_card()
    assert (
        card["yes"]["label"] == "Yes, it can"
        and card["no"]["label"] == "No, keep them here"
    )
    assert card["_acts"]["yes"][0]["path"] == "/api/placement/takes/mac-mini"
    assert card["_acts"]["yes"][0]["json"] == {"answer": "yes"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_phone_can_answer_every_card():
    cards = served()
    code = (
        f"const S = require({json.dumps(str(STACK))});\n"
        f"const cards = {json.dumps(cards)};\n"
        "process.stdout.write(JSON.stringify(cards.map((c) => {"
        " const f = S.face(c, false);"
        " return [c.kind, !!(f.yes || f.no || f.rows.length)]; })));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    got = dict(json.loads(out.stdout))
    assert got == {k: True for k in every_kind()}
