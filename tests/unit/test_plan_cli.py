"""`mindflock answer` on a plan waiting for a go (core.plan_card; judge
finding 1): ``answer NAME`` shows the plan and every answer the card takes,
as the command that sends it; ``yes`` presses the careful choice; ``--pick
N`` starts another way, by the agent's own number. Driven through the real
app (tests/unit/test_cli_plain.py's bridge).
"""

from __future__ import annotations

import pytest

from backend import cli
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import plan_card as P
from tests.unit.test_cli_plain import _Bridge, _serve, app, steps  # noqa: F401
from tests.unit.test_decisions import NOW, _row

OPTIONS = [
    {"key": "1", "label": "Yes, clear context and auto-accept edits", "kind": "always"},
    {"key": "2", "label": "Yes, auto-accept edits", "kind": "always"},
    {"key": "3", "label": "Yes, manually approve edits", "kind": "yes"},
    {"key": "4", "label": "No, keep planning", "kind": "no"},
]
PLAN = "# Per-key rate limiter\n\n1. Add a token bucket\n2. Test it"


def _plan_rows(plan_text=PLAN):
    body = {
        "id": "d7",
        "parsed": True,
        "kind": "dialog",
        "question": "Ready to code? Would you like to proceed?",
        "options": OPTIONS,
    }
    recs = (
        [{"ts": NOW - 90, "ev": "pre", "kind": "plan", "id": "t", "plan": plan_text}]
        if plan_text
        else []
    )
    dialog = P.enrich(body, "", "mf", NOW - 60, records=lambda _n: recs)
    asking = {
        "kind": "dialog",
        "ts": NOW - 60,
        "seq": 3,
        "dialog_id": "d7",
        "dialog": dialog,
    }
    rows = [_row("rate-limit-plan", activity="clarify", asking=asking)]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
        "waiting"
    ]
    return rows, D.build(rows, waiting, now=NOW)


def test_answer_with_no_answer_shows_the_plan_and_what_each_answer_sends(
    monkeypatch, capsys, app, steps  # noqa: F811
):
    rows, cards = _plan_rows()
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "rate-limit-plan"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "rate-limit-plan: Wants to start on this plan: Per-key rate limiter\n"
    )
    assert "  | # Per-key rate limiter\n" in out and "  | 2. Test it\n" in out
    assert (
        "  yes             Start, and ask before each edit — It starts on this plan "
        "and asks you before it changes each file. Answers “3. Yes, manually approve "
        "edits”\n"
    ) in out
    # Keep planning takes the note the agent plans again with.
    assert (
        "  no --note TEXT  Keep planning… — It keeps planning and reads your note. "
        "Answers “4. No, keep planning”, then your note\n"
    ) in out
    assert "  --pick 1        Start fresh, and edit without asking — " in out
    assert "Answers “1. Yes, clear context and auto-accept edits”" in out
    assert "  --pick 2        Start, and edit without asking — " in out
    assert "permission" not in out.lower()
    assert bridge.posts == [] and steps == []  # showing sends nothing


def test_a_plan_it_could_not_read_is_said_plainly(
    monkeypatch, capsys, app, steps
):  # noqa: F811
    rows, cards = _plan_rows(plan_text="")
    _serve(monkeypatch, cards)
    _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "rate-limit-plan"]) == 0
    assert "  | " + P.MISSING in capsys.readouterr().out


def test_yes_presses_the_careful_choice_and_pick_another_by_its_own_number(
    monkeypatch, capsys, app, steps  # noqa: F811
):
    rows, cards = _plan_rows()
    card = cards[0]
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "rate-limit-plan", "yes"]) == 0
    assert bridge.posts[-1][0] == "/api/decisions/%s/yes" % card["id"]
    assert [b["keys"] for _m, _p, b in steps] == [["3"]]
    # The answer is pinned to the prompt it was shown for.
    assert steps[0][2]["dialog_id"] == "d7"
    assert "  Start, and ask before each edit — " in capsys.readouterr().out


def test_pick_starts_another_way_by_the_agents_own_number(
    monkeypatch, capsys, app, steps  # noqa: F811
):
    rows, cards = _plan_rows()
    card = cards[0]
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "rate-limit-plan", "--pick", "9"]) == 3
    assert "it has no answer 9: 1) Start fresh" in capsys.readouterr().err
    assert steps == []
    assert cli.main(["answer", "rate-limit-plan", "--pick", "2"]) == 0
    assert bridge.posts[-1][0] == "/api/decisions/%s/start_2" % card["id"]
    assert [b["keys"] for _m, _p, b in steps] == [["2"]]
    assert "  Start, and edit without asking — " in capsys.readouterr().out


def test_two_names_and_no_answer_is_still_a_usage_error(
    monkeypatch, capsys, app
):  # noqa: F811
    _Bridge(monkeypatch, app, [_row("a"), _row("b")])
    assert cli.main(["answer", "a", "b"]) == 2
    assert "say yes or no (or --pick N) after the name" in capsys.readouterr().err
