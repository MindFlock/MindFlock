"""The phone's Projects list speaks as the desktop's does: mobile-projects.js
run under node, its words held against the desktop's (projectWords.ts)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "backend" / "web" / "static" / "mobile-projects.js"
WORDS_TS = ROOT / "frontend" / "src" / "components" / "projects" / "projectWords.ts"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def _run(expr):
    code = "const P = require(%s);\nprocess.stdout.write(JSON.stringify(%s));" % (
        json.dumps(str(PROJECTS)),
        expr,
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_phone_says_a_finish_line_one_point_a_line_as_the_desktop_sends_it():
    # u10: the phone showed the question and had no way to answer it.
    got = _run(
        "P.finishPoints(%s)"
        % json.dumps("- The site shows the new hours\n\n2. Closed on Sunday\n   ")
    )
    assert got == [
        {"text": "The site shows the new hours", "proof_kinds": ["you_said"]},
        {"text": "Closed on Sunday", "proof_kinds": ["you_said"]},
    ]
    assert _run("P.finishPoints('  \\n ')") == []
    # kindsForNew's fallback: a first point is always provable.
    src = (ROOT / "frontend/src/components/projects/projectWords.ts").read_text()
    assert ': ["you_said"]' in src


_NO_FINISH = {
    "statements": [],
    "lede": {
        "sentences": [
            {"text": "No finish line yet.", "opens": {"kind": "finish_line"}},
            {"text": "Your move: say it.", "opens": {"kind": "finish_line"}},
            {"text": "2 sessions work on it.", "opens": {"kind": "work"}},
        ]
    },
    "estimate": {"kind": "no_finish", "text": "No estimate yet: no finish line."},
}


def test_with_no_finish_line_the_page_says_so_once():
    # u10 walk: "No finish line yet" three times, "Your move: say it." twice.
    page = json.dumps(_NO_FINISH)
    assert _run("P.ledeShown(%s).map(s => s.text)" % page) == ["2 sessions work on it."]
    assert _run("P.estimateShown(%s)" % page) is None


def test_with_a_finish_line_the_lede_and_estimate_are_whole():
    page = dict(_NO_FINISH, statements=[{"id": "s1", "text": "x"}])
    page["estimate"] = {"kind": "days", "text": "About 2 days."}
    p = json.dumps(page)
    assert len(_run("P.ledeShown(%s)" % p)) == 3
    assert _run("P.estimateShown(%s).text" % p) == "About 2 days."


def test_the_pill_counts_projects_shown_and_never_a_group_to_sort():
    """w200: nothing is offered to sort; folded projects (done a day ago,
    quiet a week) are not counted on the pill."""
    got = _run(
        "[P.pill({projects: [], summary: {}, offers: [{offer_id: 'o1'}]}),"
        " P.pill({projects: [{id: 'p1'}, {id: 'p2', folded: true}], summary: {you: 2}}),"
        " P.pill(null)]"
    )
    assert got == [
        {"n": 0, "you": 0, "sort": 0},
        {"n": 1, "you": 2, "sort": 0},
        {"n": None, "you": 0, "sort": 0},
    ]


def test_the_phone_says_the_desktops_words_for_a_project():
    """w200: the same row words on both: "1 session", and the word before
    "Now" (Moving, Stuck, Now, Idle, Done). "Waiting on you" is gone: the
    one phrase is "needs you", and with cards the line is their count."""
    assert _run("[P.sessionsWords(1), P.sessionsWords(3)]") == [
        "1 session",
        "3 sessions",
    ]
    got = _run("['moving','stuck','waiting','idle','done'].map(P.nowWord)")
    assert got == ["Moving", "Stuck", "Now", "Idle", "Done"]
    src = WORDS_TS.read_text()
    assert 'stuck: "Stuck", waiting: "Now"' in src
    assert 'stateWord("moving")' in src and 'stateWord("idle")' in src
    assert "`${n} sessions`" in src and '"1 session"' in src


def test_nothing_on_the_phone_offers_or_asks_for_a_project():
    src = PROJECTS.read_text()
    for gone in (
        "/api/projects/make",
        "/api/projects/not-one",
        "Not one",
        "Is this the finish line?",
        "Save the finish line",
        "groups to sort",
    ):
        assert gone not in src, gone
    # Leaving a project's page marks it looked: "since" counts from there.
    assert '"/looked"' in src


def test_the_phone_counts_and_links_a_projects_tickets():
    """w200: a project from a ticket or an epic, on the phone as on the
    computer: the merged step's "(3 of 7 tickets)" and its tickets linked as
    "SC-12 Refunds", a done one ticked."""
    src = PROJECTS.read_text()
    assert '(x.note ? " (" + x.note + ")" : "")' in src
    assert "p.tied_to.tickets" in src and "v1-pj-link-done" in src


def test_the_phone_takes_the_judges_fixes_with_the_desktop():
    """The judge's list, on the phone as on the computer: steps told apart
    by a tick, a filled dot and the -ing word (no separator to stick to a
    word); "needs you: N" right after the name and a dot only then; one
    button named for its session; cards named for what they are, only the
    first filled; the computer only when it is another; a "Not in a
    project" row so the numbers add up; the same bold section heads."""
    src = PROJECTS.read_text()
    assert _run("P.cardAct('review')") == "Look it over"
    assert _run("P.cardAct('failed_stop')") == "See what failed"
    assert _run("P.cardAct('question')") == "Answer"
    assert 'x.state === "now" ? "\\u25cf " : ""' in src
    assert '(i ? "\\u00b7 " : "")' not in src
    assert 'el("span", "v1-pj-needs-n", "needs you: " + r.needs_you)' in src
    assert '"Open " + p.go.title' in src and "Go to it" not in src
    assert '"v1-pj-btn" + (i ? "" : " v1-pj-primary"), cardAct(c.kind)' in src
    assert '"on " + w.device' in src
    assert "body.not_in_project" in src and '"Not in a project"' in src
    assert "Waiting on you" not in src
    assert 'el("h3", "v1-pj-h", "Needs you \\u00b7 "' in src
