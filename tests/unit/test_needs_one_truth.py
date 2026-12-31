"""One truth for "what needs me" (the whole-day judge's faults 1 and 11).

Fault 1: what needs you was counted in four places, four ways — the Needs
you tab, a Home line counting only Home's own questions, the sidebar's "All
waiting on you" (one group of four) and the phone. Now one server function
counts (``core.needs_you.overview``, served by ``GET /api/decisions``) and
Home's own questions ("Not sure where this goes", an interview waiting) are
cards on that list (``core.decisions_home``). Here a mixed fleet — a
permission, a question, a plan, a stop, a held Home send and an interview —
goes through the real builders; the served count is six, each surface's
reader gives six (the phone's two readers run under node), and the
desktop's readers are pinned to the same field
(``frontend/src/__tests__/needsOneTruth.test.ts`` reads the fixture this
file writes, ``MF_UPDATE_FIXTURE=1``).

Fault 11: a stop card's paragraph said the task it was asked ("It was asked
to rewrite the getting-started guide"); now it says what was changed and
what the person decides, from the change itself (``core.decisions_story``).
All names and data invented.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import decisions as D
from backend.web.core import decisions_home as DH
from backend.web.core import decisions_story as S
from backend.web.core import needs_you as NY
from backend.web.core import outbox
from tests.unit import test_plan_card as PC
from tests.unit.test_decisions import DIALOG, NOW, _row
from tests.unit.test_decisions_gaps import sources  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "frontend" / "src" / "__tests__" / "fixtures" / "needsOneTruth.json"
PHONE_HOME = ROOT / "backend" / "web" / "static" / "mobile-home.js"
PHONE_THREAD = ROOT / "backend" / "web" / "static" / "mobile-thread.js"

#: Home's real builder (the gaps fixture stubs it out).
_HOME_CARDS = DH.cards

HELD_TEXT = "Add a settings screen to switch the theme, saved per user"
FEATURE_TEXT = "Build a webhook so customers hear when a receipt is emailed"


def _home_thread(monkeypatch):
    """Home's thread on this computer: one send Home was not sure where to
    put, one feature waiting at Start right's first question."""
    from backend.web.core import home as _home
    from backend.web.core import home_link as _link
    from backend.web.core import prompt_router as _pr

    entries = [
        {
            "id": "h000000000001",
            "at": NOW - 240,
            "text": HELD_TEXT,
            "legs": [
                {
                    "id": "l1",
                    "text": HELD_TEXT,
                    "kind": "session",
                    "batch": "b1",
                    "piece": "p1",
                    "state": "held",
                    "why": "Only 'theme' points to theme-toggle",
                    "choices": [
                        {"label": "theme-toggle · rig", "to": {"kind": "session"}},
                        {"label": "A new session · rig", "to": {"kind": "new"}},
                    ],
                }
            ],
        },
        {
            "id": "h000000000002",
            "at": NOW - 60,
            "text": FEATURE_TEXT,
            "legs": [
                {
                    "id": "l1",
                    "text": FEATURE_TEXT,
                    "kind": "new",
                    "batch": "b2",
                    "piece": "p1",
                    "state": "waiting",
                    "choices": [],
                }
            ],
        },
        # Sent and done: no question left.
        {
            "id": "h000000000003",
            "at": NOW - 30,
            "text": "@api-auth run the tests again",
            "legs": [
                {
                    "id": "l1",
                    "kind": "session",
                    "batch": "b3",
                    "piece": "p1",
                    "state": "sent",
                }
            ],
        },
    ]
    batches = [
        {
            "id": "b1",
            "pieces": [
                {
                    "id": "p1",
                    "state": "held",
                    "why": "Only 'theme' points to theme-toggle",
                }
            ],
        },
        {
            "id": "b2",
            "pieces": [
                {
                    "id": "p1",
                    "state": "waiting",
                    "goes_at": NOW + 100,
                    "start": {
                        "size": "feature",
                        "why": "a new screen",
                        "way": "auto",
                        "step": "asking",
                        "q": 0,
                    },
                }
            ],
        },
        {"id": "b3", "pieces": [{"id": "p1", "state": "sent"}]},
    ]
    monkeypatch.setattr(_home, "all_entries", lambda: entries)
    monkeypatch.setattr(_link, "is_home", lambda: True)
    monkeypatch.setattr(_pr, "batches", lambda: batches)


def _fleet(monkeypatch) -> list:
    """The mixed fleet through the real builders, as GET /api/decisions
    serves its cards."""
    _home_thread(monkeypatch)
    plan = PC._row("rate-limit-plan", dict(PC._body("claude_plan"), kind="dialog"))
    plan["asking"]["ts"] = NOW - 30
    plan["activity_since"] = NOW - 30
    rows = [
        _row(
            "api-auth",
            activity="clarify",
            asking={
                "kind": "dialog",
                "ts": NOW - 120,
                "seq": 4,
                "dialog": DIALOG,
                "dialog_id": "d1",
                "parsed": True,
            },
        ),
        _row(
            "search-index",
            asking={
                "kind": "question",
                "ts": NOW - 600,
                "text": "Should the index skip archived projects too?",
            },
        ),
        plan,
        _row("docs-refresh"),
        _row("quiet-one"),
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
        "waiting"
    ]
    waiting.append(
        {
            "kind": "flight_you",
            "title": "docs-refresh",
            "since": NOW - 900,
            "text": "Look over the new guide",
            "flight": {"id": "f2", "step": "s1", "kind": "look"},
        }
    )
    built = D.build(rows, waiting, now=NOW, cards_in=DH.cards(now=NOW))
    return [D.public(c) for c in built]


def _served(monkeypatch) -> dict:
    cards = _fleet(monkeypatch)
    return dict(D.summary(cards), cards=cards)


def test_one_server_function_counts_the_mixed_fleet_home_questions_included(
    monkeypatch,
):
    body = _served(monkeypatch)
    kinds = sorted(c["kind"] for c in body["cards"])
    assert kinds == sorted(
        ["permission", "question", "plan", "stop", "home_held", "home_interview"]
    )
    assert body["count"] == 6 == len(body["cards"])
    assert body["head"].startswith("Needs you 6")
    # Home's own questions wait on you like any card, with nobody's session.
    home = [c for c in body["cards"] if c["kind"].startswith("home_")]
    assert all(c["band"] == "blocked" and c["session"] is None for c in home)
    assert NY.overview(body["cards"])["count"] == body["count"]


def test_the_served_list_takes_homes_questions_in(sources, monkeypatch):  # noqa: F811
    """GET /api/decisions itself (the route every surface reads) holds Home's
    held send and its interview, counted with the rest."""
    from fastapi.testclient import TestClient

    from backend.web import server

    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    _home_thread(monkeypatch)
    monkeypatch.setattr(DH, "cards", lambda now=None: _HOME_CARDS(now=NOW))
    body = TestClient(server.app).get("/api/decisions").json()
    assert sorted(c["kind"] for c in body["cards"]) == ["home_held", "home_interview"]
    assert body["count"] == 2


def test_home_questions_are_answered_through_homes_own_presses(monkeypatch):
    _home_thread(monkeypatch)
    held, interview = DH.cards(now=NOW)
    assert held["headline"].startswith("Not sure where this goes")
    assert [o["label"] for o in held["choice"]["options"]] == [
        "theme-toggle · rig",
        "A new session · rig",
    ]
    (call,) = D.acts(held, "pick_2")
    assert call["path"] == "/api/home/leg"
    assert call["json"] == {
        "entry": "h000000000001",
        "leg": "l1",
        "act": "pick",
        "choice": 1,
    }
    assert interview["headline"] == "Who is it for?"
    (call,) = D.acts(interview, "pick_1")
    assert call["json"]["act"] == "answer" and call["json"]["q"] == "for"
    (skip,) = D.acts(interview, "skip")
    assert skip["json"]["act"] == "skip"
    assert interview["if_no_answer"]["text"].startswith("It starts by itself")


def test_a_part_whose_session_asks_is_that_sessions_card_not_homes(monkeypatch):
    """Home counted a leg whose session asks; the session's own card speaks
    for it now, so it is never counted twice."""
    from backend.web.core import home as _home
    from backend.web.core import home_link as _link
    from backend.web.core import prompt_router as _pr

    entry = {
        "id": "h000000000009",
        "at": NOW,
        "text": "@api-auth go on",
        "legs": [
            {
                "id": "l1",
                "kind": "session",
                "session": "api-auth",
                "state": "sent",
                "asking": {"kind": "dialog"},
            }
        ],
    }
    monkeypatch.setattr(_home, "all_entries", lambda: [entry])
    monkeypatch.setattr(_link, "is_home", lambda: True)
    monkeypatch.setattr(_pr, "batches", lambda: [])
    assert DH.cards(now=NOW) == []
    # Off the home computer, Home's copy holds no cards of its own.
    monkeypatch.setattr(_link, "is_home", lambda: False)
    assert DH.cards(now=NOW) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_phone_says_the_same_number_on_its_pill_and_on_home(monkeypatch):
    body = _served(monkeypatch)
    code = (
        f"const H = require({json.dumps(str(PHONE_HOME))});\n"
        "global.window = global.window || {};\n"
        f"const T = require({json.dumps(str(PHONE_THREAD))});\n"
        f"const body = {json.dumps(body)};\n"
        "const rows = T.needsRows(body, 5);\n"
        "process.stdout.write(JSON.stringify({pill: H.needsYouCount(body), home: rows.count,"
        " rows: rows.rows.length, more: rows.more, words: T.needsWords(rows.count)}));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got == {
        "pill": 6,
        "home": 6,
        "rows": 5,
        "more": "and 1 more",
        "words": "6 need you",
    }


def test_the_fixture_the_desktop_reads_is_this_fleet(monkeypatch):
    """The desktop's tab, Home, sidebar and corner card read one list; the
    vitest needsOneTruth.test.ts gives this body to each and wants 6."""
    body = _served(monkeypatch)
    text = json.dumps(body, indent=1, sort_keys=True) + "\n"
    if os.environ.get("MF_UPDATE_FIXTURE"):
        FIXTURE.write_text(text)
    assert (
        FIXTURE.read_text() == text
    ), "run with MF_UPDATE_FIXTURE=1, then needsOneTruth.test.ts"


# --------------------------------------------------------------------------- #
# Fault 11: a stop card's paragraph is the change, not the task
# --------------------------------------------------------------------------- #
STOP = {
    "kind": "stop",
    "headline": "Look over the new guide",
    "yes": {"label": "All good", "effect": "Goes on to “Build the docs”", "op": "yes"},
}
TASK_ROW = {
    "task": "Rewrite the getting-started guide",
    "diff_stat": {"files": 1, "additions": 40, "deletions": 12},
}


def test_a_stop_with_a_diff_says_what_changed_and_what_you_decide():
    change = {
        "files": [{"path": "docs/getting-started.md", "added": 40, "removed": 12}],
        "subjects": ["Shorter install steps, one command per platform"],
    }
    out = S.compose(STOP, TASK_ROW, change=change)
    assert out["from"] == "change"
    assert out["story"] == (
        "Its commit “Shorter install steps, one command per platform” changed "
        "docs/getting-started.md: 40 lines added, 12 lines removed. You are "
        "deciding whether this is right before it goes on to “Build the docs”."
    )
    assert "asked" not in out["story"]


def test_before_git_is_read_the_stop_says_the_size_of_the_change_never_the_task():
    out = S.compose(STOP, TASK_ROW)
    assert "It was asked" not in out["story"]
    assert out["story"].startswith(
        "It changed 1 file: 40 lines added, 12 lines removed."
    )
    assert out["story"].endswith("before it goes on to “Build the docs”.")


def test_many_files_are_counted_by_folder_and_the_agents_words_stay():
    change = {
        "files": [
            {"path": "src/api/a.py", "added": 30, "removed": 2},
            {"path": "src/api/b.py", "added": 10, "removed": 0},
            {"path": "docs/api.md", "added": 4, "removed": 1},
        ],
        "subjects": ["Add the receipts endpoint", "Document it"],
    }
    out = S.compose(
        dict(STOP, kind="review", headline="Finished: receipts API"),
        {},
        reply="I added the endpoint. I did not run the slow suite.",
        change=change,
    )
    assert out["story"].startswith(
        "In 2 commits, the last “Add the receipts endpoint”, it changed 3 files, most in src/api and docs"
    )
    assert "I did not run the slow suite." in out["story"]
    assert "You are deciding" not in out["story"]  # a review's Yes says it


def test_the_background_read_keeps_the_change_paragraph(monkeypatch):
    S.reset()
    card = dict(STOP, id="stop-x", session={"title": "docs-refresh"})
    got = S.attach(
        [card],
        {"docs-refresh": dict(TASK_ROW, title="docs-refresh")},
        reply=lambda t: "",
        model=lambda c, r: "",
        change=lambda t, r: {
            "files": [{"path": "docs/g.md", "added": 3, "removed": 1}],
            "subjects": ["Fix the guide's links"],
        },
        background=False,
    )
    assert got[0]["story_from"] == "change"
    assert got[0]["story"].startswith(
        "Its commit “Fix the guide's links” changed docs/g.md"
    )
    S.reset()
