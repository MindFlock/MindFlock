"""A card says one thing about each of its buttons (judge 3, D1).

The judge's blocker: a Ready to check card's filled button said "Looks great:
commit, push, open PR · Commits, pushes and opens a PR into main" while
Details, on the same card, said "Approve: Marks it reviewed — nothing ships".

The phone and the corner card print the server's words for a button
(``GET /api/decisions``); the desktop's big card, its tile, its Details and
the ask pop-up print the desktop's face of the same card (lib/cardFace),
which takes the server's effect line whenever the server served the card.
This file writes ``frontend/src/__tests__/fixtures/oneEffect.json``: the
server's cards, built by the real builders, for every "how far it goes"
setting and every word set of a card to check, and for the other main kinds
(a permission with and without a command, a question, a failed stop, a
paused route, a scheduled run that failed). ``oneEffect.test.ts`` builds the
desktop's card for each and holds every surface to the server's effect.
``MF_UPDATE_FIXTURE=1`` rewrites the file.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from backend.web.core import decisions as D
from backend.web.core import outbox

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "frontend" / "src" / "__tests__" / "fixtures" / "oneEffect.json"
NOW = 500_000.0
FARS = ("", "commit", "push", "pr", "merge")


def _row(title, **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
        "diff_stat": {"files": 2, "additions": 48, "deletions": 3},
    }
    base.update(kw)
    return base


def _review(failed: bool) -> dict:
    return {
        "id": "c_rn",
        "session": "release-notes",
        "title": "Draft 1.4 release notes",
        "branch": "feat/release-notes",
        "base": "main",
        "diff": {"files": 1, "added": 2, "removed": 1},
        "finished_at": NOW - 120,
        "summary": "Drafted the 1.4 release notes.",
        "claims": [
            {
                "text": "The notes build",
                "evidence": {"result": "fail" if failed else "pass"},
            }
        ],
        "steps": [],
        "verdict": {"state": "open"},
        "closed": None,
        "live": True,
    }


def _dialog(command: str) -> dict:
    return {
        "kind": "dialog",
        "id": "d1",
        "parsed": True,
        "question": "Do you want to proceed?",
        "command": command,
        "options": [
            {"key": "1", "label": "Yes", "kind": "yes"},
            {"key": "2", "label": "Yes, and don't ask again", "kind": "always"},
            {"key": "3", "label": "No", "kind": "no"},
        ],
    }


def _flight(state: str, reason: str = "", cursor: int = 1) -> dict:
    return {
        "id": "f1",
        "session": "flaky-ci",
        "state": state,
        "plan_name": "Fix and ship",
        "cursor": cursor,
        "reason": reason,
        "updated": NOW - 900,
        "steps": [
            {"id": "s1", "kind": "agent", "title": "Do the work", "config": {}},
            {"id": "s2", "kind": "check", "title": "Run the tests", "config": {}},
            {"id": "s3", "kind": "ship", "title": "Push", "config": {"lane": "push"}},
        ],
        "step_states": {
            "s1": {"state": "done", "note": "", "since": NOW - 1200, "detail": {}},
            "s2": {
                "state": "failed" if state == "halted" else "done",
                "note": "",
                "since": NOW - 900,
                "detail": (
                    {"failed_reason": "The tests failed: 2 of 43"}
                    if state == "halted"
                    else {}
                ),
            },
            "s3": {"state": "pending", "note": "", "since": 0, "detail": {}},
        },
    }


def _one(rows, waiting=(), **kw) -> dict:
    cards = D.build(rows, list(waiting), now=NOW, **kw)
    assert len(cards) == 1, [c["kind"] for c in cards]
    return D.public(cards[0])


def _asking(dialog: dict) -> dict:
    return {
        "kind": "dialog",
        "ts": NOW - 120,
        "seq": 4,
        "dialog": dialog,
        "dialog_id": "d1",
        "parsed": True,
    }


def cases() -> list:
    out = []
    for words in D.WORD_SETS:
        for far in FARS:
            for failed in (False, True):
                ap = {"release-notes": {"depth": far, "base": "main"}} if far else {}
                card = _one(
                    [_row("release-notes")],
                    reviews=[_review(failed)],
                    autopilot=ap,
                    words=words,
                )
                out.append(
                    {
                        "case": "review",
                        "words": words,
                        "far": far,
                        "failed": failed,
                        "card": card,
                    }
                )
        for command in ("npm test -- --watch=false", ""):
            dialog = _dialog(command)
            rows = [_row("api-auth", activity="clarify", asking=_asking(dialog))]
            waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)[
                "groups"
            ]["waiting"]
            out.append(
                {
                    "case": "permission",
                    "words": words,
                    "command": command,
                    "dialog": dialog,
                    "card": _one(rows, waiting, words=words),
                }
            )
        q = "Should the index skip archived projects too?"
        rows = [
            _row(
                "search-index",
                asking={"kind": "question", "ts": NOW - 600, "text": q},
            )
        ]
        waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
            "waiting"
        ]
        out.append(
            {
                "case": "question",
                "words": words,
                "question": q,
                "card": _one(rows, waiting, words=words),
            }
        )
        out.append(
            {
                "case": "failed_stop",
                "words": words,
                "card": _one(
                    [_row("flaky-ci")],
                    flights=[_flight("halted", "the tests failed")],
                    words=words,
                ),
            }
        )
        out.append(
            {
                "case": "paused",
                "words": words,
                "card": _one(
                    [_row("flaky-ci")],
                    flights=[_flight("paused", "halt point", cursor=2)],
                    words=words,
                ),
            }
        )
        unattended = outbox._unattended_row(
            {
                "key": "u1",
                "state": "open",
                "kind": "template",
                "name": "Nightly docs sweep",
                "at": NOW - 4000,
                "reason": {
                    "code": "refused",
                    "text": "The nightly docs sweep did not start: the folder is gone",
                    "fix": "Pick its folder again in Schedule",
                    "at": NOW - 4000,
                },
                "action": {"kind": "run_template", "template": "docs"},
            }
        )
        out.append(
            {
                "case": "scheduled_failure",
                "words": words,
                "waiting": unattended,
                "card": _one([], [unattended], words=words),
            }
        )
    return out


def test_the_fixture_is_the_servers_cards():
    body = json.dumps({"now": NOW, "cases": cases()}, indent=1, sort_keys=True) + "\n"
    if os.environ.get("MF_UPDATE_FIXTURE"):
        FIXTURE.write_text(body, encoding="utf-8")
    assert FIXTURE.read_text(encoding="utf-8") == body, (
        "the server's card words changed: run with MF_UPDATE_FIXTURE=1, then"
        " frontend's oneEffect.test.ts"
    )


def test_every_far_setting_says_how_far_on_the_server():
    """The server's own half: the Yes of a card to check names how far it
    goes, and its effect line says the same reach, in every word set."""
    reach = {
        "": "nothing ships",
        "commit": "Commits the work",
        "push": "pushes it to origin",
        "pr": "opens a PR into main",
        "merge": "merges it when checks pass",
    }
    for c in cases():
        if c["case"] != "review":
            continue
        yes = c["card"]["yes"]
        assert reach[c["far"]] in yes["effect"], c
        assert yes["label"].endswith(D.FAR_WORDS[c["far"]]), c


def test_no_button_is_named_approve_or_reject():
    for c in cases():
        for b in (c["card"].get("yes"), c["card"].get("no")):
            if b:
                assert b["label"] not in ("Approve", "Reject"), c


# --------------------------------------------------------------------------- #
# No two buttons with the same words (judge 3, D5 and N6)
# --------------------------------------------------------------------------- #
#: The skip under every card, on the desktop (J) and the phone: never also
#: the words of one of a card's own answers.
SKIP = "Not now"


def _words_of(card: dict) -> list:
    out = [SKIP]
    for b in (card.get("yes"), card.get("no")):
        if b:
            out.append(b["label"])
    out += [x["label"] for x in card.get("extras") or []]
    out += [o["label"] for o in ((card.get("choice") or {}).get("options") or [])]
    return [w.strip().rstrip("…").strip().lower() for w in out]


def _more_cards() -> list:
    """Cards outside :func:`cases` whose No once said "Not now": the
    computer card ("Can mac-mini take sessions…?"), a branch that moved."""
    from backend.web.core import placement as P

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
        takes = P.takes_cards(NOW)
    finally:
        P.takes_asks = orig
    moved = D.build([_row("api-auth", shared_branch=True, behind=3)], [], now=NOW)
    return [D.public(c) for c in D.build([], [], now=NOW, cards_in=takes)] + [
        D.public(c) for c in moved
    ]


def test_no_card_has_two_buttons_with_the_same_words():
    cards = [c["card"] for c in cases()] + _more_cards()
    kinds = {c["kind"] for c in cards}
    assert {"device_takes", "branch_moved", "question", "review"} <= kinds
    for card in cards:
        words = _words_of(card)
        assert len(words) == len(set(words)), (card["kind"], words)


def test_the_computer_card_says_what_no_keeps():
    (card,) = [c for c in _more_cards() if c["kind"] == "device_takes"]
    assert card["no"]["label"] == "No, keep them here"
    assert "mac-mini" in card["no"]["effect"]


# --------------------------------------------------------------------------- #
# A ship whose PR step failed (judge 3, D10)
# --------------------------------------------------------------------------- #
def _pushed(**ap) -> list:
    row = _row("release-notes", stage="pushed", purpose="Draft 1.4 release notes")
    rec = {"depth": "pr", "base": "main", **ap}
    return D.build([row], [], now=NOW, autopilot={"release-notes": rec})


def test_a_pr_step_that_failed_says_why_with_try_again():
    (card,) = _pushed(state="halted", step="push", reason="gh not available.")
    assert card["kind"] == "ready_for_pr"
    assert card["headline"] == "Pushed, but couldn't open the PR: gh not available"
    # The PR route's own words ("failed to open a pull request: <tool>")
    # are not said twice after "couldn't open the PR" (day-two walk).
    (card,) = _pushed(
        state="halted",
        step="pr",
        reason="failed to open a pull request: gh: not available here",
    )
    assert (
        card["headline"] == "Pushed, but couldn't open the PR: gh: not available here"
    )
    (card,) = _pushed(state="halted", step="pr", reason="failed to open a pull request")
    assert card["headline"] == "Pushed, but couldn't open the PR"
    assert card["yes"]["label"] == "Try again"
    assert card["yes"]["effect"] == "Opens the PR into main again"
    assert card["yes"]["outward"] is True
    assert card["_acts"]["yes"][0]["path"] == "/api/instances/release-notes/make-pr"


def test_a_pushed_session_with_no_failure_is_the_plain_card():
    (card,) = _pushed(state="done")
    assert card["headline"] == "Pushed: Draft 1.4 release notes"
    assert card["yes"]["label"] == "Open the PR"
    # On its way: no card at all (the run opens the PR itself).
    assert _pushed(state="running") == []
    # A run that only went to push never says the PR failed.
    (card,) = _pushed(state="halted", depth="push", reason="stopped")
    assert not card["headline"].startswith("Pushed, but")


# --------------------------------------------------------------------------- #
# A failed scheduled run says which run it was (judge 3, D12)
# --------------------------------------------------------------------------- #
def test_a_scheduled_route_that_failed_says_it_was_the_scheduled_run():
    from backend.web.core import needs_you

    fl = dict(_flight("halted", "the tests failed"), by="schedule")
    fl["plan_name"] = "weekly-digest"
    card = _one([_row("flaky-ci")], flights=[fl])
    assert card["headline"] == (
        "Scheduled run of “weekly-digest” failed at “Run the tests”: "
        "The tests failed: 2 of 43"
    )
    assert needs_you.short_of(card) == "Scheduled run failed"
    # One somebody started is a stop that failed, as before.
    card = _one([_row("flaky-ci")], flights=[_flight("halted", "x")])
    assert card["headline"].startswith("“Run the tests” failed")
    assert needs_you.short_of(card) == "A stop failed"


def test_what_to_do_names_the_button_that_is_there():
    from backend.web.core import decisions_extra as DX

    fix = "Open the session to see it, then Run it again"
    assert DX.fix_in_words(fix, "Try again") == (
        "Open the session to see it, then Try again"
    )
    assert DX.fix_in_words(fix, "") == (
        "Open the session to see it, then run it again from Incoming › Scheduled"
    )
    for words in ("plain", "friendly", "casual"):
        unattended = outbox._unattended_row(
            {
                "key": "u2",
                "state": "open",
                "kind": "template",
                "name": "weekly-digest",
                "by": "schedule",
                "at": NOW - 4000,
                "reason": {
                    "code": "agent_error",
                    "text": "claude stopped on an error",
                    "fix": fix,
                    "at": NOW - 4000,
                },
                "action": {"kind": "run_template", "template": "digest"},
            }
        )
        card = _one([], [unattended], words=words)
        assert card["headline"] == "Scheduled run of “weekly-digest” didn't succeed"
        assert card["look_at"]["text"] == (
            "claude stopped on an error — Open the session to see it, then %s"
            % card["yes"]["label"]
        )
