"""A session's line is never calmer than its card (judge 8 daily 5).

Its card said "Pushed, but couldn't open the PR…" while Needs you's list said
"Ready for a PR" and the sidebar "Ready to review"; a landed session's card
said "Already landed: PR #312 merged" while its line said "Ready to review".

The card decides its session's line where the card is built
(core.decisions ``session_line``): ``{state, word}``. Needs you's list row
(``short``), the sidebar (web rowStatus) and the phone's list (mobile-flock
``stateOf``) all read it from the card. Here: each card and its line."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import decisions as D
from backend.web.core import needs_you

NOW = 500_000.0
FLOCK = Path(__file__).resolve().parents[2] / "backend/web/static/mobile-flock.js"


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


def _review(session="csv-export", **kw):
    base = {
        "id": "c_csv",
        "session": session,
        "title": "Add CSV export",
        "branch": "feat/csv-export",
        "base": "main",
        "diff": {"files": 2, "added": 71, "removed": 4},
        "finished_at": NOW - 360,
        "summary": "Invoices can now be downloaded as a CSV file.",
        "verdict": {"state": "open"},
    }
    base.update(kw)
    return base


def _pushed(**ap):
    row = _row("release-notes", stage="pushed", purpose="Draft 1.4 release notes")
    rec = {"depth": "pr", "base": "main", **ap}
    return D.build([row], [], now=NOW, autopilot={"release-notes": rec})


def _said(card):
    """The card, its line, and Needs you's list row for it."""
    pub = D.public(card)
    return pub["line"], pub["short"]


def test_a_pr_that_failed_is_failed_on_its_line_too():
    (card,) = _pushed(state="halted", step="push", reason="gh not available.")
    assert card["headline"].startswith("Pushed, but couldn't open the PR")
    line, short = _said(card)
    assert line == {"state": "failed", "word": "PR didn't open"}
    # Needs you's own list row says the same, not "Ready for a PR".
    assert short == "PR didn't open"


def test_a_plain_pushed_card_reads_ready_for_a_pr():
    (card,) = _pushed(state="done")
    assert _said(card) == (
        {"state": "review", "word": "Ready for a PR"},
        "Ready for a PR",
    )


def test_a_landed_card_says_landed_not_ready_to_review():
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    row = _row(
        "csv-export", pr_merged=True, pr_url="https://github.com/acme/api/pull/312"
    )
    # Merged work is past review: no check card is handed out for it (its
    # line is the row's own "Landed")...
    assert D.build([row], [], now=NOW, reviews=[_review()], autopilot=ap) == []
    # ...and a screen still holding one reads "Landed" on it, never calmer.
    ctx = D._Ctx({"csv-export": row}, {}, ap, None, NOW)
    card = D._review_card(ctx, _review())
    assert card["headline"].startswith("Already landed: PR #312 merged")
    assert _said(card) == ({"state": "landed", "word": "Landed"}, "Landed")


def test_a_review_that_stopped_half_way_says_what_did_not_happen():
    half = {
        "far": "pr",
        "done": ["commit", "push"],
        "rest": ["pr"],
        "reason": "needs gh",
        "at": NOW,
    }
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    (card,) = D.build(
        [_row("csv-export")],
        [],
        now=NOW,
        reviews=[_review(verdict={"state": "open", "half": half})],
        autopilot=ap,
    )
    assert card["headline"].startswith("Committed and pushed. Not done: open the PR")
    assert _said(card) == (
        {"state": "failed", "word": "PR didn't open"},
        "PR didn't open",
    )


def test_a_plain_review_is_still_ready_to_review():
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    (card,) = D.build(
        [_row("csv-export")], [], now=NOW, reviews=[_review()], autopilot=ap
    )
    assert _said(card) == (
        {"state": "review", "word": "Ready to review"},
        "Ready to review",
    )


def test_a_card_that_decides_no_line_keeps_its_short_words():
    card = {"kind": "agent_closed", "headline": "x"}
    assert needs_you.short_of(card) == "Agent closed"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_phone_list_reads_the_same_line_from_the_same_card():
    (failed,) = _pushed(state="halted", step="push", reason="gh not available.")
    body = {"cards": [D.public(failed)]}
    code = (
        "const F = require(%s);const b = %s;const c = F.cardLineOf(b, 'release-notes');"
        "process.stdout.write(JSON.stringify([c,"
        " F.stateOf({needs: 'review', state: 'idle', card: c}),"
        " F.stateOf({state: 'idle', checkable: true, card: c}),"
        # Asleep, its card still leads (judge 9, finding 3: Needs you and
        # the row agree; it used to stay Asleep).
        " F.stateOf({state: 'idle', asleep: true, checkable: true, card: c}),"
        # Asleep with work to check and no card: Review it.
        " F.stateOf({state: 'idle', asleep: true, checkable: true}),"
        # Asleep with nothing to check: Asleep.
        " F.stateOf({state: 'idle', asleep: true}),"
        " F.stateOf({state: 'working', card: c}),"
        " F.cardLineOf(b, 'other')]))"
    ) % (json.dumps(str(FLOCK)), json.dumps(body))
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    line, needs, checkable, asleep, asleep_check, asleep_bare, working, other = (
        json.loads(out.stdout)
    )
    assert line == {"state": "failed", "word": "PR didn't open"}
    assert (needs, checkable, asleep, asleep_check, asleep_bare, working, other) == (
        "failed",
        "failed",
        "failed",
        "review",
        "asleep",
        "working",
        None,
    )


def test_the_phone_row_says_ready_to_review_asleep_and_keeps_wake():
    """Judge 9, finding 3: the phone's Home row and its session page lead
    with the review, "asleep" second; Wake is still offered."""
    src = (FLOCK.parent / "mobile.js").read_text(encoding="utf-8")
    assert '(cardSaid ? card.word : "Ready to review") + " · asleep"' in src
    assert 'label: "Ready to review · asleep"' in src
    assert 'if (inst.sleeping) return { how: "wake", label: "Wake" };' in src
