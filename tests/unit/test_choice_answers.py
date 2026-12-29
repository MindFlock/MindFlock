"""A choice card carries its answers, on every surface (judge 4, daily 2).

The phone drew "Which database should the dashboard stats use?" with no
answers: the session row leaves a question-tool prompt's answers out (the
probe's capture has no colours, and its keys are read from them), and the
server built the card from the row alone. ``decisions.read_prompts`` reads
the prompt off the screen with ``GET /dialog``'s own reader, once per ask, so
the server's card has the same rows as the desktop's (SPEC §6.5). A question
that asks several things at once, or one whose answers can't be read, says
so on the card.
"""

from __future__ import annotations

import json

import pytest

from backend.web.core import agent_io
from backend.web.core import decisions as D

from .test_decisions import DIALOG, NOW, _row
from .test_decisions_gaps import sources  # noqa: F401 — the fixture

#: What Claude Code draws for its question tool (and the preview's stub).
ASK_SCREEN = """● The stats need somewhere to live before I build the endpoint.

────────────────────────────────────────────────────────────
 ☐ Database

Which database should the dashboard stats use?

❯ 1. Postgres
     what the API already uses
  2. SQLite
     one file, no server
  3. Redis
     fast, but not kept on disk
  4. Type something.
────────────────────────────────────────────────────────────
  5. Chat about this

Enter to select · ↑/↓ to navigate · Esc to cancel
"""


def _asking_row(title="worker-schema", seq=1):
    """The row as the probe gives it for a question-tool prompt: the
    question and ``select``, no dialog (core.asking ``_first_paint``)."""
    return _row(
        title,
        activity="clarify",
        asking={
            "kind": "dialog",
            "text": "Which database should the dashboard stats use?",
            "ts": NOW - 60,
            "dialog_id": "probe-1",
            "parsed": True,
            "seq": seq,
            "select": True,
        },
    )


def _waiting(title="worker-schema"):
    return [{"kind": "prompt", "title": title, "since": NOW - 60}]


def _choice(cards):
    got = [c for c in cards if c["kind"] == "choice"]
    assert len(got) == 1, [c["kind"] for c in cards]
    return got[0]


def _real_reader(monkeypatch, screen=ASK_SCREEN):
    """``GET /dialog``'s reader over a fake pane holding ``screen``."""
    calls = []

    def capture(name, colors=False, back=0):
        calls.append((name, colors, back))
        return screen, None

    monkeypatch.setattr(agent_io, "capture_screen", capture)
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    return calls


def test_a_question_tool_prompt_card_has_its_answers(monkeypatch):
    calls = _real_reader(monkeypatch)
    rows = D.read_prompts([_asking_row()], now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    assert card["headline"] == "Which database should the dashboard stats use?"
    assert [(o["key"], o["label"]) for o in card["choice"]["options"]] == [
        ("1", "Postgres"),
        ("2", "SQLite"),
        ("3", "Redis"),
    ]
    # Each answer keeps its one-line explanation, for the phone (newcomer
    # judge 5, finding 10).
    assert [o.get("desc") for o in card["choice"]["options"]] == [
        "what the API already uses",
        "one file, no server",
        "fast, but not kept on disk",
    ]
    # "Type something" and "Chat about this" are reached through More…
    assert card["choice"]["more"] is True
    assert "why" not in card and not card.get("unreadable")
    # Each row presses its own option's keys, pinned to the prompt read.
    plan = D.acts(card, "pick_2")
    assert plan[0]["path"] == "/api/instances/worker-schema/answer"
    assert plan[0]["json"]["keys"] and plan[0]["json"]["seq"] == 1
    assert plan[0]["json"]["dialog_id"]
    # Read with the colours the keys need.
    assert calls and calls[0][1] is True


def test_the_list_reads_the_prompt_itself(sources, monkeypatch):  # noqa: F811
    sources[:] = [_asking_row()]
    monkeypatch.setattr(
        "backend.web.core.outbox.outbox",
        lambda which, gaps=None: {"groups": {"waiting": _waiting()}},
    )
    _real_reader(monkeypatch)
    card = _choice(D.decisions())
    assert [o["label"] for o in card["choice"]["options"]] == [
        "Postgres",
        "SQLite",
        "Redis",
    ]
    public = D.public(card)
    assert public["choice"]["options"][0] == {
        "key": "1",
        "label": "Postgres",
        "desc": "what the API already uses",
        "op": "pick_1",
    }


def test_the_rows_given_are_never_changed(monkeypatch):
    _real_reader(monkeypatch)
    row = _asking_row()
    before = json.dumps(row, sort_keys=True)
    D.read_prompts([row], now=NOW)
    assert json.dumps(row, sort_keys=True) == before


def test_one_ask_is_read_once_and_a_new_ask_again(monkeypatch):
    seen = []

    def read(title, row):
        seen.append(row["asking"]["seq"])
        return dict(DIALOG, kind="select", id="d-%s" % row["asking"]["seq"])

    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    D.read_prompts([_asking_row(seq=1)], read=read, now=NOW)
    D.read_prompts([_asking_row(seq=1)], read=read, now=NOW + 5)
    assert seen == [1]
    D.read_prompts([_asking_row(seq=2)], read=read, now=NOW + 6)
    assert seen == [1, 2]
    # A failed read is tried again soon, not kept for the whole ask.
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    misses = []
    D.read_prompts([_asking_row()], read=lambda t, r: misses.append(1), now=NOW)
    D.read_prompts([_asking_row()], read=lambda t, r: misses.append(1), now=NOW + 1)
    D.read_prompts(
        [_asking_row()],
        read=lambda t, r: misses.append(1),
        now=NOW + D.PROMPT_RETRY_S + 1,
    )
    assert misses == [1, 1]


def test_a_row_that_carries_its_prompt_or_asks_nothing_is_not_read(monkeypatch):
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})

    def read(title, row):
        raise AssertionError("read " + title)

    pushed = _row(
        "p", activity="clarify", asking={"ts": NOW, "seq": 1, "dialog": DIALOG}
    )
    rows = [pushed, _row("idle"), _row("q", asking={"kind": "question", "text": "Ok?"})]
    assert D.read_prompts(rows, read=read, now=NOW) == rows


def test_a_question_with_several_parts_says_so_on_the_card(monkeypatch):
    multi = dict(DIALOG, kind="select", multi=True, id="m1")
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    rows = D.read_prompts([_asking_row()], read=lambda t, r: multi, now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    assert card["choice"]["options"] == []
    assert card["why"] == D.CHOICE_SEVERAL
    assert not card.get("unreadable")
    review = dict(
        DIALOG, kind="select", steps=[{"title": "Q"}, {"submit": True}], step=1
    )
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    rows = D.read_prompts([_asking_row()], read=lambda t, r: review, now=NOW)
    assert _choice(D.build(rows, _waiting(), now=NOW))["why"] == D.CHOICE_SEVERAL


def test_answers_that_cant_be_read_are_said_on_the_card(monkeypatch):
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    rows = D.read_prompts([_asking_row()], read=lambda t, r: None, now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    assert card["choice"]["options"] == [] and card["choice"]["more"] is True
    assert card["why"] == D.CHOICE_UNREAD and card["unreadable"] is True
    assert card["extras"] == [{"label": "Open session", "op": "open"}]
    # A permission whose buttons can't be read says it too.
    odd = _row(
        "odd",
        activity="clarify",
        asking={"ts": NOW, "seq": 2, "dialog": dict(DIALOG, parsed=False)},
    )
    perm = D.build([odd], _waiting("odd"), now=NOW)[0]
    assert perm["kind"] == "permission" and perm["why"] == D.PROMPT_UNREAD


def test_another_clis_numbered_question_is_a_choice():
    numbered = {
        "kind": "dialog",
        "id": "n1",
        "parsed": True,
        "question": "How should I store the sessions?",
        "command": None,
        "options": [
            {"key": "1", "label": "In memory", "kind": "other"},
            {"key": "2", "label": "In Redis", "kind": "other"},
            {"key": "3", "label": "In Postgres", "kind": "other"},
        ],
    }
    row = _row(
        "n", activity="clarify", asking={"ts": NOW, "seq": 3, "dialog": numbered}
    )
    card = _choice(D.build([row], _waiting("n"), now=NOW))
    assert [o["label"] for o in card["choice"]["options"]] == [
        "In memory",
        "In Redis",
        "In Postgres",
    ]
    # A plain Yes / No prompt stays a permission.
    perm = _row("y", activity="clarify", asking={"ts": NOW, "seq": 4, "dialog": DIALOG})
    assert D.build([perm], _waiting("y"), now=NOW)[0]["kind"] == "permission"


@pytest.mark.parametrize(
    "bad", [{"kind": "dialog", "parsed": True, "options": []}, {"parsed": False}]
)
def test_a_screen_that_shows_another_prompt_leaves_the_row_alone(monkeypatch, bad):
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    row = _asking_row()
    assert D.read_prompts([row], read=lambda t, r: bad, now=NOW) == [row]


# --------------------------------------------------------------------------- #
# The phone draws the server's card: its answers as full-width rows
# --------------------------------------------------------------------------- #
def _phone(card, script):
    from .test_phone_stack import _body, screen, shutil

    if shutil.which("node") is None:
        pytest.skip("node not installed")
    return screen(_body(D.public(card)), script)


PHONE_LOOK = (
    "S.open(); await tick(); await tick();\n"
    "const btns = all(home, cls('v1s-btns'))[0];\n"
    "done({ rows: btns.className.includes('v1s-rows'),\n"
    "  btns: all(btns, cls('v1s-btn')).map((b) => b.textContent),\n"
    "  why: (all(home, cls('v1s-why'))[0] || { textContent: null }).textContent,\n"
    "  hint: all(home, cls('v1s-hint'))[0].textContent });"
)


def test_the_phone_card_has_the_answers_as_rows(monkeypatch):
    _real_reader(monkeypatch)
    rows = D.read_prompts([_asking_row()], now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    got = _phone(card, PHONE_LOOK)
    assert got == {
        "rows": True,
        # Each answer, numbered as the terminal numbers it, with its one-line
        # explanation, as on the desktop (w138: the terminal's own answers,
        # every one; none sent to the session).
        "btns": [
            "1. Postgreswhat the API already uses",
            "2. SQLiteone file, no server",
            "3. Redisfast, but not kept on disk",
        ],
        "why": None,
        "hint": "Tap an answer \u00b7 Swipe \u2191 next",
    }


def test_a_phone_tap_on_an_answer_posts_that_answer(monkeypatch):
    _real_reader(monkeypatch)
    rows = D.read_prompts([_asking_row()], now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    got = _phone(
        card,
        "S.open(); await tick(); await tick();\n"
        "byText(home, 'v1s-btn', 'SQLite').fire('click'); await tick(); await tick();\n"
        "done(made.posts);",
    )
    assert got == [{"url": "/api/decisions/%s/pick_2" % card["id"], "body": {}}]


@pytest.mark.parametrize(
    "read,why",
    [
        (lambda t, r: None, D.CHOICE_UNREAD),
        (lambda t, r: dict(DIALOG, kind="select", multi=True), D.CHOICE_SEVERAL),
    ],
)
def test_the_phone_says_why_a_choice_has_no_answers(monkeypatch, read, why):
    monkeypatch.setattr(D, "_PROMPT_MEMO", {})
    rows = D.read_prompts([_asking_row()], read=read, now=NOW)
    card = _choice(D.build(rows, _waiting(), now=NOW))
    got = _phone(card, PHONE_LOOK)
    assert got["why"] == why
    assert got["btns"] == ["Open sessionAnswer it there"]
