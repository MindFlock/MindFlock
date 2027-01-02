"""The phone's Projects list speaks as the desktop's does: mobile-projects.js
run under node, its words held against FirstSort.tsx's."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "backend" / "web" / "static" / "mobile-projects.js"
FIRST_SORT = ROOT / "frontend" / "src" / "components" / "projects" / "FirstSort.tsx"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def _offer_heads(*counts):
    code = (
        "const P = require(%s);\n"
        "process.stdout.write(JSON.stringify(%s.map(P.offerHead)));"
        % (json.dumps(str(PROJECTS)), json.dumps(list(counts)))
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_one_session_is_a_piece_of_work_of_its_own_never_these_1_sessions():
    # The phone walk: "These 1 sessions look like one piece of work".
    assert _offer_heads(1, 3) == [
        "This session looks like a piece of work of its own:",
        "These 3 sessions look like one piece of work:",
    ]


def test_the_offer_words_are_the_desktops():
    src = FIRST_SORT.read_text()
    one = re.search(r'n === 1 \? "(This session[^"]+)"', src).group(1)
    many = re.search(r"`(These \$\{n\} sessions[^`]+)`", src).group(1)
    assert _offer_heads(1, 4) == [one, many.replace("${n}", "4")]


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


def test_the_pill_counts_the_groups_waiting_to_be_sorted():
    got = _run(
        "[P.pill({projects: [], summary: {}, offers: [{offer_id: 'o1'}]}),"
        " P.pill({projects: [{id: 'p1'}], summary: {you: 2}}), P.pill(null)]"
    )
    assert got == [
        {"n": 0, "you": 0, "sort": 1},
        {"n": 1, "you": 2, "sort": 0},
        {"n": None, "you": 0, "sort": 0},
    ]


def test_before_the_first_project_the_page_says_what_one_is():
    # u10: a newcomer took the project to be the folder.
    src = PROJECTS.read_text()
    assert (
        "A project is a piece of work with a finish line, not the folder it is in"
        in src
    )
    assert (
        'if (!rows.length) box.appendChild(el("p", "v1-pj-quiet v1-pj-what", WHAT_A_PROJECT));'
        in src
    )
