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
