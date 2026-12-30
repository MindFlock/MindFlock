"""The plan card (``backend.web.core.plan_card``; judge finding 1 of
docs/qa/1.0-judge-first-time.md).

An agent that wrote a plan and asks "Would you like to proceed?" got a
permission card: "Wants your permission", none of the plan, and a Yes that
read "Sure, just this once" while it pressed "2. Yes, and manually approve
edits". These pin what it is now: the plan on the card (the agent's own copy
from its tool feed, else its screen, else a plain "could not read it"), a
title in plain words, a Yes that names the choice it presses — the careful
one — and "Keep planning…" with a note.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import providers
from backend.providers import dialogs
from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import plan_card as P

DATA = Path(__file__).parent / "data" / "dialogs"
NOW = 500_000.0


def _body(name: str, records=None, since: float = 0.0) -> dict:
    screen = (DATA / ("%s.screen.txt" % name)).read_text(encoding="utf-8")
    parsed = providers.resolve("claude").parse_dialog(screen)
    body = dialogs.describe(parsed, screen)
    return P.enrich(
        body,
        screen,
        "mf_plan" if records is not None else "",
        since,
        records=(lambda _name: records) if records is not None else None,
    )


def _row(title, dialog, **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "clarify",
        "activity_since": NOW - 30,
        "asking": {"kind": "dialog", "ts": NOW - 30, "seq": 4, "dialog": dialog},
    }
    base.update(kw)
    return base


def _card(dialog: dict, words: str = D.DEFAULT_WORDS) -> dict:
    rows = [_row("rate-limit-plan", dict(dialog, kind="dialog"))]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    cards = D.build(rows, waiting, now=NOW, words=words)
    assert len(cards) == 1
    return cards[0]


def _pressed(card: dict, op: str) -> list:
    calls = D.acts(card, op)
    assert calls, op
    return calls


# --------------------------------------------------------------------------- #
# Reading the prompt
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "name", ["claude_plan", "claude_plan_bypass", "claude_plan_2_1_358"]
)
def test_a_plan_prompt_is_read_as_a_plan(name):
    body = _body(name)
    assert body["plan"]["found"] is True
    assert body["plan"]["source"] == "screen"


@pytest.mark.parametrize(
    "name", ["claude_bash", "claude2_bash", "claude_edit_file", "claude_trust_folder"]
)
def test_a_permission_prompt_is_not_a_plan(name):
    assert "plan" not in _body(name)


def test_the_roles_come_from_the_agents_own_words():
    roles = [
        (c["key"], c["role"], c["fresh"])
        for c in _body("claude_plan_2_1_358")["plan"]["choices"]
    ]
    assert roles == [
        ("1", "auto", True),
        ("2", "auto", False),
        ("3", "manual", False),
        ("4", "keep", False),
    ]
    bypass = [c["role"] for c in _body("claude_plan_bypass")["plan"]["choices"]]
    assert bypass == ["bypass", "manual", "keep"]


@pytest.mark.parametrize(
    "label, kind, role",
    [
        ("Yes, and auto-accept edits (shift+tab)", "always", "auto"),
        ("Yes, manually approve edits", "yes", "manual"),
        ("Yes, and bypass permissions", "always", "bypass"),
        ("Yes", "yes", "start"),
        ("Yes, implement this plan", "yes", "start"),
        ("No, keep planning", "no", "keep"),
        ("No, stay in plan mode", "no", "keep"),
        ("Type here to tell Claude what to change", "other", "tell"),
        # Typed words that ALSO approve: never read as a No.
        ("Tell Claude what to change and auto-accept edits", "other", "typed"),
    ],
)
def test_each_label_gets_its_role(label, kind, role):
    assert P.choices([{"key": "1", "label": label, "kind": kind}])[0]["role"] == role


def test_the_plan_off_the_screen_keeps_its_markdown_and_its_numbered_list():
    text = _body("claude_plan_2_1_358")["plan"]["text"]
    assert text.startswith("# Per-key rate limiter")
    assert "1. Add a token bucket per API key in `app/ratelimit.py`." in text
    assert "2. Answer 429 with a Retry-After header." in text
    assert "```python\nbucket = TokenBucket(rate=10, burst=20)\n```" in text
    # Not the prompt's own words, nor its box.
    assert "proceed" not in text and "│" not in text and "Yes, manually" not in text


# --------------------------------------------------------------------------- #
# The agent's own copy (its ExitPlanMode call, from the tool feed)
# --------------------------------------------------------------------------- #
PLAN = "# Per-key rate limiter\n\n- Add a token bucket\n- Answer 429\n"


def _pre(ts, plan=PLAN, id_="toolu_1"):
    return {
        "v": 1,
        "ts": ts,
        "ev": "pre",
        "tool": "ExitPlanMode",
        "kind": "plan",
        "id": id_,
        "plan": plan,
    }


def test_the_agents_own_plan_wins_over_the_screen():
    body = _body("claude_plan", records=[_pre(NOW - 31)], since=NOW - 30)
    assert body["plan"]["source"] == "agent"
    assert body["plan"]["text"] == PLAN
    assert body["plan"]["title"] == "Per-key rate limiter"


def test_an_answered_plan_never_shows_on_a_new_prompt():
    answered = [
        _pre(NOW - 600),
        {"ts": NOW - 590, "ev": "post", "kind": "plan", "id": "toolu_1"},
    ]
    body = _body("claude_plan", records=answered, since=NOW - 30)
    # The screen's copy, not the answered one.
    assert body["plan"]["source"] == "screen"
    rejected = [
        _pre(NOW - 600),
        {"ts": NOW - 590, "ev": "fail", "kind": "plan", "id": "toolu_1"},
    ]
    assert (
        _body("claude_plan", records=rejected, since=NOW - 30)["plan"]["source"]
        == "screen"
    )


def test_a_plan_call_made_after_the_prompt_went_up_is_not_this_prompts():
    assert P.feed_plan([_pre(NOW + 60)], since=NOW) is None
    assert P.feed_plan([_pre(NOW + 5)], since=NOW) == (PLAN, False)


def test_the_newest_waiting_call_is_the_plan():
    recs = [_pre(NOW - 900, "old plan", "a"), _pre(NOW - 40, "new plan", "b")]
    assert P.feed_plan(recs, since=NOW - 30) == ("new plan", False)


def test_a_plan_the_hook_cut_says_so():
    assert P.feed_plan([_pre(NOW - 1, "x" * 12000)])[1] is True
    assert P.feed_plan([_pre(NOW - 1, "x" * 1000)])[1] is True


# --------------------------------------------------------------------------- #
# The card
# --------------------------------------------------------------------------- #
def test_the_card_is_a_plan_with_the_plan_on_it():
    card = _card(_body("claude_plan_2_1_358"))
    assert card["kind"] == "plan"
    assert card["glyph"] == "k-plan"
    assert card["headline"] == "Wants to start on this plan: Per-key rate limiter"
    assert card["plan"]["text"].startswith("# Per-key rate limiter")
    assert card["plan"]["note"] == P.FROM_SCREEN
    public = D.public(card)
    assert (
        "permission"
        not in str({k: v for k, v in public.items() if k != "plan"}).lower()
    )


def test_yes_presses_the_careful_choice_and_says_so():
    card = _card(_body("claude_plan_2_1_358"))
    assert card["yes"]["label"] == "Start, and ask before each edit"
    assert "asks you before it changes each file" in card["yes"]["effect"]
    assert card["yes"]["effect"].endswith("Answers “3. Yes, manually approve edits”")
    [call] = _pressed(card, "yes")
    assert call["path"] == "/api/instances/rate-limit-plan/answer"
    assert call["json"]["keys"] == ["3"]
    # Pinned to the prompt it was shown for.
    assert call["json"]["dialog_id"] and call["json"]["seq"] == 4
    # A plan keeps plain Y (it stays on this computer, SPEC §6.3).
    assert card["yes"]["outward"] is False and card["yes"]["careful"] is False


def test_no_keeps_planning_with_a_note_that_reaches_the_agent():
    card = _card(_body("claude_plan_2_1_358"))
    assert card["no"]["label"] == "Keep planning…"
    assert card["no"]["note_required"] is True
    press, note = _pressed(card, "no")
    assert press["json"]["keys"] == ["4"]
    assert note["path"] == "/api/instances/rate-limit-plan/revive-send"
    assert note["json"]["text"] == D.NOTE and note["if_note"] is True
    assert "plans again" in D.note_refusal(card)


def test_the_other_ways_to_start_are_one_click_away():
    card = _card(_body("claude_plan_2_1_358"))
    extras = {x["label"]: x for x in card["extras"]}
    assert set(extras) == {
        "Start fresh, and edit without asking",
        "Start, and edit without asking",
        "Open session",
    }
    fresh = extras["Start fresh, and edit without asking"]
    assert _pressed(card, fresh["op"])[0]["json"]["keys"] == ["1"]
    assert fresh["effect"].endswith(
        "Answers “1. Yes, clear context and auto-accept edits”"
    )
    auto = extras["Start, and edit without asking"]
    assert _pressed(card, auto["op"])[0]["json"]["keys"] == ["2"]


def test_the_word_set_never_changes_what_a_plan_button_says_it_does():
    for words in D.WORD_SETS:
        card = _card(_body("claude_plan"), words)
        assert card["yes"]["label"] == "Start, and ask before each edit"
        assert card["no"]["label"] == "Keep planning…"


def test_a_plan_it_could_not_read_is_said_plainly():
    body = _body("claude_plan")
    body["plan"] = dict(body["plan"], text="", found=False, source=None, title="")
    card = _card(body)
    assert card["headline"] == "Wants to start on this plan"
    assert card["plan"]["found"] is False
    assert card["plan"]["note"] == P.MISSING
    assert any(x["op"] == "open" for x in card["extras"])


def test_a_prompt_with_only_standing_modes_picks_none_silently():
    body = {
        "id": "d9",
        "parsed": True,
        "question": "Ready to code? Would you like to proceed?",
        "options": [
            {"key": "1", "label": "Yes, and auto-accept edits", "kind": "always"},
            {"key": "2", "label": "Yes, and bypass permissions", "kind": "always"},
            {"key": "3", "label": "No, keep planning", "kind": "no"},
        ],
    }
    card = _card(P.enrich(body, ""))
    assert card["yes"] is None
    rows = card["choice"]["options"]
    assert [r["label"] for r in rows] == [
        "Start, and edit without asking",
        "Start, and never ask",
    ]
    assert [_pressed(card, r["op"])[0]["json"]["keys"] for r in rows] == [["1"], ["2"]]
    assert card["no"]["label"] == "Keep planning…"


def test_a_typed_answer_that_approves_is_left_to_the_session():
    body = {
        "id": "d8",
        "parsed": True,
        "question": "Ready to code? Would you like to proceed?",
        "options": [
            {"key": "1", "label": "Yes, manually approve edits", "kind": "yes"},
            {
                "key": "2",
                "label": "Tell Claude what to change and auto-accept edits",
                "kind": "other",
            },
        ],
    }
    card = _card(P.enrich(body, ""))
    assert card["yes"]["label"] == "Start, and ask before each edit"
    assert card["no"] is None
    labels = [x["label"] for x in card["extras"]]
    assert labels == ["Answer in your own words…"]
    assert D.acts(card, "open") and D.acts(card, "open")[0]["method"] == "OPEN"


# --------------------------------------------------------------------------- #
# A long plan whose start scrolled off the screen: read from the scrollback
# --------------------------------------------------------------------------- #
def _long_plan_screens(rows: int = 120, visible: int = 40):
    """The 2.1.358 prompt with a plan of ``rows`` lines: the whole of it
    (screen + scrollback) and the last ``visible`` rows (the screen)."""
    plan = ["# A long plan", ""] + [
        "%d. Step %d of the work" % (i, i) for i in range(1, rows - 1)
    ]
    full = (
        [
            "● Here it is.",
            "",
            "─" * 60,
            " Ready to code?",
            "",
            " Here is Claude's plan:",
        ]
        + [" ╭" + "─" * 58 + "╮"]
        + [" │ " + ln.ljust(56) + " │" for ln in plan]
        + [" ╰" + "─" * 58 + "╯", "", " Would you like to proceed?", ""]
        + [
            " ❯ 1. Yes, clear context and auto-accept edits (shift+tab)",
            "   2. Yes, auto-accept edits",
            "   3. Yes, manually approve edits",
            "   4. No, keep planning",
            "",
            " ctrl-g to edit in Vim",
        ]
    )
    return "\n".join(plan), "\n".join(full) + "\n", "\n".join(full[-visible:]) + "\n"


def _parsed(screen: str) -> dict:
    return dialogs.describe(providers.resolve("claude").parse_dialog(screen), screen)


def test_a_long_plan_whose_start_scrolled_off_is_read_from_the_scrollback():
    P._BACK_MEMO.clear()
    plan, full, visible = _long_plan_screens()
    # The row's path: the body as GET /dialog read it (deep), the probe's
    # screen as it is (the last rows).
    body = _parsed(full)
    assert body["parsed"] and not _parsed(visible).get("parsed")
    # The screen alone holds no lead-in: never a guess at part of it.
    alone = P.enrich(body, visible, "mf", NOW, records=lambda _n: [])
    assert alone["plan"]["found"] is False and alone["plan"]["text"] == ""
    asked = []
    got = P.enrich(
        body,
        visible,
        "mf",
        NOW,
        records=lambda _n: [],
        more=lambda: asked.append(1) or full,
    )
    assert got["plan"]["text"] == plan
    assert got["plan"]["source"] == "screen" and got["plan"]["found"] is True
    assert got["plan"]["title"] == "A long plan" and got["plan"]["cut"] is False
    # Read once per prompt, however often a probe asks.
    P.enrich(
        body,
        visible,
        "mf",
        NOW,
        records=lambda _n: [],
        more=lambda: asked.append(1) or full,
    )
    assert asked == [1]


def test_the_agents_copy_wins_and_the_scrollback_is_not_read():
    P._BACK_MEMO.clear()
    _plan, full, visible = _long_plan_screens()
    recs = [
        {"ts": NOW - 5, "ev": "pre", "kind": "plan", "id": "t", "plan": "# Mine\n1. x"}
    ]
    got = P.enrich(
        _parsed(full),
        visible,
        "mf",
        NOW,
        records=lambda _n: recs,
        more=lambda: pytest.fail("the scrollback was read"),
    )
    assert got["plan"]["text"] == "# Mine\n1. x" and got["plan"]["source"] == "agent"


def test_a_scrollback_plan_longer_than_the_hook_keeps_is_cut_and_says_so():
    P._BACK_MEMO.clear()
    _plan, full, visible = _long_plan_screens(rows=400, visible=40)
    full = full.replace("Step", "Step " + "x" * 30)
    visible = "\n".join(full.splitlines()[-40:]) + "\n"
    got = P.enrich(
        _parsed(full), visible, "mf", NOW, records=lambda _n: [], more=lambda: full
    )
    assert got["plan"]["cut"] is True and len(got["plan"]["text"]) == 12000


def test_a_long_plan_prompt_is_read_as_a_plan_from_deep_in_the_scrollback(
    monkeypatch,
):
    """`GET /dialog` on a plan longer than the screen: the prompt's heading
    scrolled off with the plan's top, so neither the screen nor 40 rows back
    parse; the plan's own choices on the screen send it 400 rows back, where
    the prompt and the whole plan are."""
    import subprocess

    from backend.web.core import agent_io
    from backend.web.core import proc

    P._BACK_MEMO.clear()
    plan, full, visible = _long_plan_screens(rows=120, visible=40)
    lines = full.splitlines()
    calls = []

    def run(args, **kw):
        calls.append(list(args))
        back = int(args[args.index("-S") + 1].lstrip("-")) if "-S" in args else 0
        out = "\n".join(lines[-(40 + back) :]) + "\n"
        return subprocess.CompletedProcess(args, 0, out, "")

    monkeypatch.setattr(proc, "run_capped", run)
    body, err = agent_io.current_dialog("mindflock_p", "claude")
    assert err is None and body["parsed"] is True
    assert [c[c.index("-S") + 1] for c in calls if "-S" in c][:2] == ["-40", "-400"]
    assert body["plan"]["text"] == plan and body["plan"]["source"] == "screen"
    assert [o["key"] for o in body["options"]] == ["1", "2", "3", "4"]


def test_the_rows_line_on_a_plan_says_what_the_card_says():
    from backend import words

    dialog = dict(_body("claude_plan_2_1_358"))
    dialog["question"] = "# Per-key rate limiter — ## Steps. Would you like to proceed?"
    inst = {
        "title": "rate-limit-plan",
        "status": "running",
        "stage": "agent",
        "activity": "clarify",
        "asking": {"kind": "dialog", "dialog": dialog},
    }
    got = words.row_status(inst)
    assert got["state"] == "asks" and got["needs_you"] is True
    assert got["line"] == "Plan: Per-key rate limiter"


def test_a_plan_titled_plan_is_not_said_twice_and_drops_its_markdown():
    """The live run (w152): the headline read "Wants to start on this plan:
    Plan: add `page_size` …". The title says the plan's subject once, with
    no Markdown marks (the phone, the bell and the corner print it too)."""
    text = '# Plan: add `page_size` (default "A4") to **greet()** in app.py\n\n## Steps\n1. Define it.\n'
    assert P.plan_title(text) == 'add page_size (default "A4") to greet() in app.py'
    assert P.plan_title("# Per-key rate limiter\n") == "Per-key rate limiter"
    assert P.plan_title("# Plan\n") == "Plan"
    assert P.headline({"title": P.plan_title(text)}) == (
        'Wants to start on this plan: add page_size (default "A4") to greet() in app.py'
    )
