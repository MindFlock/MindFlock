"""The one answer block's model (core/answer_block.py), from recorded prompts.

Every answer the terminal offers, in its order, with its number and full
words, and what each one allows in plain words; a permission and a question
told apart at a glance (w138)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.providers import dialogs
from backend.providers.claude import ClaudeProvider
from backend.web.core import answer_block as ab

DATA = Path(__file__).parent / "data" / "dialogs"


def _dialog(name: str) -> dict:
    screen = (DATA / (name + ".screen.txt")).read_text()
    return dialogs.describe(ClaudeProvider().parse_dialog(screen), screen)


def _rows(m: dict):
    return [
        (a["n"], a["label"], a["says"], a["kind"], a["field"]) for a in m["answers"]
    ]


# --------------------------------------------------------------------------- #
# A permission: "Allow this?", the command, all three answers
# --------------------------------------------------------------------------- #
def test_a_bash_permission_shows_all_three_answers_with_what_each_allows():
    m = ab.model(
        _dialog("claude2_bash"),
        folder="/home/emandel2630/mindflock-prototypes/mcp-ux/e2e-tests",
    )
    assert m["shape"] == "permission"
    assert m["title"] == "Allow this?"
    assert m["what"]["command"].startswith("git add bye.txt && git commit -m")
    assert m["why"] == "Add and commit bye.txt file"
    assert m["where"] == "e2e-tests"
    assert _rows(m) == [
        ("1", "Yes", "Runs this one command.", "yes", None),
        (
            "2",
            "Yes, and don't ask again for git add and git commit -m ' commands in "
            "/home/emandel2630/mindflock-prototypes/mcp-ux/e2e-…",
            "From now on, it runs “git add” and “git commit -m” commands in "
            "e2e-tests without asking.",
            "always",
            None,
        ),
        (
            "3",
            "No",
            "It does not run it. Say what to do instead, or leave the box empty.",
            "no",
            "why",
        ),
    ]


def test_a_star_grant_says_any_command_that_starts_so():
    m = ab.model(_dialog("claude2_bash_whoami"))
    assert m["answers"][1]["says"] == (
        "From now on, it runs anything that starts with “mcp__mindflock__whoami” "
        "without asking."
    )


def test_a_tool_permission_names_the_tool_and_what_it_passes():
    m = ab.model(
        _dialog("claude2_spawn_w164"),
        folder="/Users/me/.mindflock/worktrees/emandel2630/add-hello-and-bye-files",
        home="/Users/me",
    )
    assert m["shape"] == "permission"
    assert m["what"]["tool"] == "mindflock — Spawn worker session"
    assert m["what"]["detail"].startswith("prompt: Create a bye.txt file")
    assert m["answers"][0]["says"] == "Lets it do this once."
    assert m["answers"][1]["says"] == (
        "From now on, it uses “mindflock — Spawn worker session” in "
        "add-hello-and-bye-files without asking."
    )


def test_what_cannot_be_undone_is_on_the_block():
    d = dict(_dialog("claude2_bash"), command="git push --force origin main")
    assert ab.model(d)["risk"] == "That can't be undone."
    d = dict(d, command="uv add redis")
    assert ab.model(d)["risk"] == "That adds a new package to the project."
    d = dict(d, command="ls")
    assert ab.model(d)["risk"] == ""


# --------------------------------------------------------------------------- #
# An edit: the file, and its own words
# --------------------------------------------------------------------------- #
def test_an_edit_names_its_file_and_lasts_the_session():
    m = ab.model(_dialog("claude_edit_file"))
    assert m["shape"] == "edit"
    assert m["title"] == "Allow this edit?"
    assert m["what"] == {"file": "services/search/limits.py", "created": False}
    assert _rows(m) == [
        ("1", "Yes", "Makes this one change.", "yes", None),
        (
            "2",
            "Yes, allow all edits during this session",
            "Until this session ends, it edits any file without asking.",
            "always",
            None,
        ),
        (
            "3",
            "No, and tell Claude what to do differently",
            "It does not make the change. Say what to do instead, or leave the box empty.",
            "no",
            "why",
        ),
    ]


def test_a_new_file_says_so_and_what_accept_edits_allows():
    m = ab.model(_dialog("claude2_create_file_wide"))
    assert m["shape"] == "edit"
    assert m["title"] == "Allow this new file?"
    assert m["what"] == {"file": "bye.txt", "created": True}
    assert m["answers"][0]["says"] == "Creates this one file."
    assert m["answers"][1]["says"] == (
        "Until this session ends, it edits files and runs common file commands "
        "without asking."
    )


# --------------------------------------------------------------------------- #
# A question: its words, its choices, "1 of 2", boxes, a field in place
# --------------------------------------------------------------------------- #
def test_a_one_step_question_lists_its_choices_and_a_field():
    m = ab.model(_dialog("claude2_ask_single_w100"))
    assert m["shape"] == "question"
    assert m["title"] == "Which framework should the new page use?"
    assert m["steps"] is None
    assert _rows(m) == [
        ("1", "React", "what the app uses", "choice", None),
        ("2", "Svelte", "smaller", "choice", None),
        ("3", "Plain HTML", "no build", "choice", None),
        ("4", "Type something else", "", "text", "text"),
        (
            "5",
            "Chat about this",
            "It stops asking and talks it over with you.",
            "chat",
            None,
        ),
    ]


def test_a_two_step_question_says_1_of_2():
    m = ab.model(_dialog("claude2_ask_tabs_w100"))
    assert m["steps"] == {
        "at": 1,
        "of": 2,
        "labels": ["Color", "Toppings"],
        "review": False,
    }
    assert m["title"] == "Which color should the button be?"


def test_boxes_to_tick_on_the_second_step():
    m = ab.model(_dialog("claude2_ask_multi_two_w100"))
    assert m["steps"]["at"] == 2 and m["steps"]["of"] == 2
    assert m["multi"] is True
    assert m["button"] == "Submit"
    assert [(a["label"], a["checked"]) for a in m["answers"][:3]] == [
        ("Cheese", True),
        ("Olives", False),
        ("Mushrooms", True),
    ]


def test_the_review_step_shows_what_was_answered():
    m = ab.model(_dialog("claude2_ask_review_w100"))
    assert m["title"] == "Check your answers"
    assert m["steps"]["review"] is True
    assert m["review"] == [
        {"question": "Which color should the button be?", "answer": "Red"},
        {"question": "Which toppings do you want?", "answer": "Cheese, Mushrooms"},
    ]
    assert _rows(m) == [
        ("1", "Submit answers", "Sends these answers.", "submit", None),
        ("2", "Cancel", "Sends nothing; it asks again.", "cancel", None),
    ]


# --------------------------------------------------------------------------- #
# A plan, a trust gate, a question in words, an unread prompt
# --------------------------------------------------------------------------- #
def test_a_plan_says_how_each_start_works():
    m = ab.model(_dialog("claude_plan_2_1_358"))
    assert m["shape"] == "plan"
    assert m["title"] == "Start on this plan?"
    assert _rows(m) == [
        (
            "1",
            "Yes, clear context and auto-accept edits",
            "Starts on a fresh context (the planning talk is cleared) and edits without asking.",
            "always",
            None,
        ),
        (
            "2",
            "Yes, auto-accept edits",
            "Starts and edits files without asking.",
            "always",
            None,
        ),
        (
            "3",
            "Yes, manually approve edits",
            "Starts and asks before each edit.",
            "yes",
            None,
        ),
        (
            "4",
            "No, keep planning",
            "It keeps planning. Say what to change.",
            "no",
            "why",
        ),
    ]


def test_a_trust_gate_is_its_own_shape():
    m = ab.model(_dialog("claude_trust_folder"))
    assert m["shape"] == "trust"
    assert m["title"] == "Trust this folder?"
    assert m["what"] == {"folder": "/home/dev/api"}
    assert _rows(m) == [
        (
            "1",
            "Yes, I trust this folder",
            "It works in this folder and won't ask about it again.",
            "yes",
            None,
        ),
        (
            "2",
            "No, exit",
            "The agent quits. The session and its work stay.",
            "no",
            None,
        ),
    ]


def test_a_question_in_words_is_answered_by_typing():
    m = ab.model(
        {
            "id": "q:1",
            "kind": "question",
            "parsed": False,
            "question": "Which port?",
            "options": [],
        }
    )
    assert m["shape"] == "text"
    assert m["title"] == "Which port?"
    assert m["answers"] == []
    assert m["reply"] is True


def test_an_unread_prompt_shows_its_terminal():
    m = ab.model(
        {"id": "x", "parsed": False, "question": "Something odd", "options": []}
    )
    assert m["shape"] == "unread"
    assert m["answers"] == []


@pytest.mark.parametrize(
    "label, says",
    [
        (
            "Yes, and don't ask again for commands that start with `uv add`",
            "From now on, it runs any command that starts with “uv add” without asking.",
        ),
        (
            "Yes, and don't ask again for this command",
            "From now on, it runs this exact command without asking.",
        ),
        (
            "Yes, and don't ask again for these files",
            "From now on, it changes these files without asking.",
        ),
        (
            "Yes, and don't ask again this session",
            "Until this session ends, it won't ask about this again.",
        ),
        ("Yes, and don't ask again", "From now on, it won't ask about this again."),
        (
            "Yes, and don't ask again for uv add commands in /home/dev/api",
            "From now on, it runs “uv add” commands in api without asking.",
        ),
    ],
)
def test_every_grant_says_exactly_what_it_allows(label, says):
    assert ab.grant_words(label) == says


# --------------------------------------------------------------------------- #
# The edit it asks to make now, and the card that carries the model
# --------------------------------------------------------------------------- #
def test_the_pending_change_is_the_newest_edit_without_a_result():
    hunk = {
        "old_start": 12,
        "old_lines": 1,
        "new_start": 12,
        "new_lines": 1,
        "lines": ["-LIMIT = 100", "+LIMIT = RateLimiter(per_user=100)"],
    }
    blocks = [
        {"kind": "edit", "id": "a", "path": "old.py", "hunks": []},
        {"kind": "tool_result", "id": "a"},
        {"kind": "assistant", "text": "Now the limit."},
        {
            "kind": "edit",
            "id": "b",
            "path": "services/search/limits.py",
            "hunks": [hunk],
        },
    ]
    assert ab.pending_change(blocks) == {
        "path": "services/search/limits.py",
        "created": False,
        "hunks": [hunk],
        "more_lines": 0,
    }
    # Answered already: nothing waits.
    assert ab.pending_change(blocks + [{"kind": "tool_result", "id": "b"}]) is None
    assert ab.pending_change([]) is None


def test_an_ask_card_carries_the_model():
    from backend.web.core import decisions as D

    dialog = _dialog("claude2_bash")
    rows = [
        {
            "title": "w1",
            "status": "running",
            "activity": "clarify",
            "path": "/repos/acme-api",
            "repo": "acme-api",
            "asking": {"kind": "dialog", "ts": 100.0, "dialog": dialog, "seq": 1},
        }
    ]
    waiting = [{"kind": "prompt", "title": "w1", "since": 100.0}]
    cards = D.build(rows, waiting, now=200.0)
    card = next(c for c in cards if c["kind"] == "permission")
    assert card["answer"]["shape"] == "permission"
    assert card["answer"]["where"] == "acme-api"
    assert [a["n"] for a in card["answer"]["answers"]] == ["1", "2", "3"]


def test_a_question_in_words_card_carries_a_reply_model():
    from backend.web.core import decisions as D

    rows = [
        {
            "title": "w2",
            "status": "running",
            "activity": "idle",
            "repo": "acme-web",
            "asking": {
                "kind": "question",
                "ts": 100.0,
                "text": "Which port should it use?",
            },
        }
    ]
    waiting = [
        {
            "kind": "question",
            "title": "w2",
            "since": 100.0,
            "text": "Which port should it use?",
        }
    ]
    cards = D.build(rows, waiting, now=200.0)
    card = next(c for c in cards if c["kind"] == "question")
    assert card["answer"]["shape"] == "text"
    assert card["answer"]["title"] == "Which port should it use?"


def test_the_phone_draws_the_same_model():
    """mobile-stack.js draws an ask card's ``answer``: the block, and each
    answer as a numbered row with what it allows, through the card's own ops
    (so an answer-only phone keeps its rules)."""
    js = (Path(__file__).parents[2] / "backend/web/static/mobile-stack.js").read_text()
    assert "function abEl(c, m)" in js
    assert 'str(a.n) + ". " + str(a.label), str(a.says)' in js
    assert 'op = "allow_always"' in js and 'op = "pick_" + (++pick)' in js
    assert "What it said before it asked" in js
    # Steps or boxes: the phone's question sheet, never "in the session".
    # (askSheet: from Home's thread too, Home stepping aside first.)
    assert "if (!askSheet(c.session.title)) openSession(c);" in js
    assert "leaveInline();\n    return S.hooks.ask(t);" in js
    mob = (Path(__file__).parents[2] / "backend/web/static/mobile.js").read_text()
    assert 'ask: function (t) { return askOpenFor(t, "row"); },' in mob


@pytest.mark.parametrize(
    "name, headline",
    [
        ("claude_edit_file", "Wants to change a file: services/search/limits.py"),
        ("claude2_create_file_wide", "Wants to create a file: bye.txt"),
        ("claude_trust_folder", "Wants your OK to work in this folder: /home/dev/api"),
    ],
)
def test_an_edit_card_names_its_file_not_the_terminals_question(name, headline):
    """An edit's headline says the file, never the prompt's own "Edit file —
    …. Do you want to make this edit to limits.py?" (w138: no second copy)."""
    from backend.web.core import decisions as D

    rows = [
        {
            "title": "w1",
            "status": "running",
            "activity": "clarify",
            "path": "/repos/acme-api",
            "repo": "acme-api",
            "asking": {
                "kind": "dialog",
                "ts": 100.0,
                "dialog": _dialog(name),
                "seq": 1,
            },
        }
    ]
    cards = D.build(
        rows, [{"kind": "prompt", "title": "w1", "since": 100.0}], now=200.0
    )
    card = next(c for c in cards if c["kind"] == "permission")
    assert card["headline"] == headline


def test_the_phone_types_a_question_in_words_never_swipes_yes():
    """A question in words on the phone: Answer opens the question sheet; a
    swipe sends no Yes or No and the hint says so (w138)."""
    import json
    import subprocess

    stack = Path(__file__).parents[2] / "backend/web/static/mobile-stack.js"
    card = {
        "id": "q1",
        "kind": "question",
        "session": {"title": "theme-toggle"},
        "headline": "Should it follow the system setting, or start on light?",
        "yes": {"label": "Yes", "op": "yes", "effect": "Sends \u201cYes\u201d"},
        "no": {
            "label": "No\u2026",
            "op": "no",
            "effect": "Sends No and your why",
            "note_required": True,
        },
        "extras": [],
        "answer": {"shape": "text", "title": "x", "answers": [], "reply": True},
    }
    js = (
        "const S = require(%s);\n"
        "const f = S.face(%s, false);\n"
        "process.stdout.write(JSON.stringify([f.reply, S.act(f, 'right'), S.act(f, 'left'), S.hint(f), f.yes.effect]));"
    ) % (json.dumps(str(stack)), json.dumps(card))
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    reply, right, left, hint, effect = json.loads(out.stdout)
    assert reply is True
    assert right == {"act": "none"} and left == {"act": "none"}
    assert hint == "Tap Answer to type it \u00b7 Swipe \u2191 next"
    assert effect == "Sends \u201cYes\u201d"  # the server's words stay (one effect)


def test_the_same_permission_in_several_sessions_names_the_others():
    """Several sessions asking the same command: each card's model names the
    others (`also`: title and card id), so one press can answer all (w138)."""
    from backend.web.core import decisions as D

    dialog = _dialog("claude2_bash")
    rows = [
        {
            "title": t,
            "status": "running",
            "activity": "clarify",
            "path": "/repos/acme-api",
            "repo": "acme-api",
            "asking": {"kind": "dialog", "ts": 100.0, "dialog": dialog, "seq": 1},
        }
        for t in ("w1", "w2", "w3")
    ]
    waiting = [
        {"kind": "prompt", "title": t, "since": 100.0} for t in ("w1", "w2", "w3")
    ]
    cards = [c for c in D.build(rows, waiting, now=200.0) if c["kind"] == "permission"]
    assert len(cards) == 3
    by = {c["session"]["title"]: c for c in cards}
    assert [a["title"] for a in by["w1"]["answer"]["also"]] == ["w2", "w3"]
    assert {a["id"] for a in by["w2"]["answer"]["also"]} == {
        by["w1"]["id"],
        by["w3"]["id"],
    }
    # One session alone: nothing to name.
    one = [
        c
        for c in D.build(rows[:1], waiting[:1], now=200.0)
        if c["kind"] == "permission"
    ]
    assert one[0]["answer"].get("also", []) == []


# --- The key rule of a command (round 2, item 6) ----------------------------
# A Yes that sends work out takes Shift; one that can't be undone, or that
# changes things beyond this computer (deploy, publish, infrastructure, a
# merge), takes no key at all: it is clicked. The same rule for Y on the
# card and for the block's number keys, in the corner, the stack and a tile.


@pytest.mark.parametrize(
    "command, rule",
    [
        ("ls build/corner", ""),
        ("npm test", ""),
        ("uv add redis", ""),
        ("git push origin main", "outward"),
        ("curl -X POST https://x.io -d @a", "outward"),
        ("git push --force", "careful"),
        ("rm -rf build", "careful"),
        ("rm notes.md", "careful"),
        ("git reset --hard HEAD~1", "careful"),
        ("npm run deploy", "careful"),
        ("npm publish", "careful"),
        ("terraform apply", "careful"),
        ("gh pr merge 3", "careful"),
        (
            "/home/dev/.mindflock/bin/mindflock-slot --pool heavy -- git push",
            "outward",
        ),
    ],
)
def test_key_rule_of_a_command(command, rule):
    assert ab.key_rule(command) == rule


def test_the_block_and_the_card_carry_the_key_rule():
    from backend.web.core import decisions as D

    def card(command):
        dialog = dict(_dialog("claude2_bash"), command=command)
        dialog["answer"] = ab.model(dialog, folder="/repos/acme-api")
        row = {
            "title": "w",
            "status": "running",
            "activity": "clarify",
            "path": "/repos/acme-api",
            "repo": "acme-api",
            "asking": {"kind": "dialog", "ts": 100.0, "dialog": dialog, "seq": 1},
        }
        waiting = [{"kind": "prompt", "title": "w", "since": 100.0}]
        return next(
            c for c in D.build([row], waiting, now=200.0) if c["kind"] == "permission"
        )

    plain, push, rm = (
        card("ls build"),
        card("git push origin main"),
        card("rm -rf build"),
    )
    assert (plain["yes"]["outward"], plain["yes"]["careful"]) == (False, False)
    assert (push["yes"]["outward"], push["yes"]["careful"]) == (True, False)
    assert rm["yes"]["careful"] is True
    assert plain["answer"]["care"] == ""
    assert push["answer"]["care"] == "outward"
    assert rm["answer"]["care"] == "careful"


def test_the_phone_offers_yes_in_all_and_presses_each():
    """Round 2, item 7: the phone's card offers "Yes in all 3", named, and a
    tap answers Yes on each session's own card."""
    import shutil

    from backend.web.core import decisions as D

    from .test_phone_stack import _body, screen

    if shutil.which("node") is None:
        pytest.skip("node not installed")
    dialog = _dialog("claude2_bash")
    rows = [
        {
            "title": t,
            "status": "running",
            "activity": "clarify",
            "path": "/repos/acme-api",
            "repo": "acme-api",
            "asking": {"kind": "dialog", "ts": 100.0, "dialog": dialog, "seq": 1},
        }
        for t in ("w1", "w2", "w3")
    ]
    waiting = [
        {"kind": "prompt", "title": t, "since": 100.0} for t in ("w1", "w2", "w3")
    ]
    cards = [c for c in D.build(rows, waiting, now=200.0) if c["kind"] == "permission"]
    by = {c["session"]["title"]: c for c in cards}
    got = screen(
        _body(D.public(by["w1"])),
        "S.open(); await tick(); await tick();\n"
        "const b = byText(home, 'v1s-btn', 'Yes in all 3');\n"
        "const said = b.textContent;\n"
        "b.fire('click'); await tick(); await tick();\n"
        "done({ said, posts: made.posts.map((p) => p.url) });",
    )
    assert got["said"].startswith("Yes in all 3")
    assert "w2" in got["said"] and "w3" in got["said"]
    urls = set(got["posts"])
    for t in ("w2", "w3"):
        assert "/api/decisions/%s/yes" % by[t]["id"] in urls
    assert "/api/decisions/%s/yes" % by["w1"]["id"] in urls


def test_switching_to_auto_mode_says_it_stops_asking_everything():
    """Live run: "Yes, and switch to auto mode · auto mode handles these
    prompts for you" read "From now on, it won't ask about this again", but
    auto mode answers all of its prompts, not this one."""
    from backend.web.core import answer_block as AB

    words = AB.grant_words(
        "Yes, and switch to auto mode · auto mode handles these prompts for you"
    )
    assert "this again" not in words
    assert (
        words
        == "From now on, it works in auto mode and stops asking you before it acts."
    )


def test_the_agents_own_pick_is_marked_and_its_label_said_plainly():
    """A choice whose answer the agent marked "(Recommended)": that answer
    is the agent's pick (w152), its label without the mark; the others are
    not picks."""
    d = {
        "kind": "select",
        "parsed": True,
        "question": "Which database should the dashboard stats use?",
        "options": [
            {
                "key": "1",
                "label": "Postgres (Recommended)",
                "desc": "what the API already uses",
            },
            {"key": "2", "label": "SQLite", "desc": "one file, no server"},
            {"key": "3", "label": "Redis (recommended for caching)", "desc": "fast"},
        ],
    }
    m = ab.model(d)
    assert [(a["label"], a["pick"]) for a in m["answers"]] == [
        ("Postgres", True),
        ("SQLite", False),
        ("Redis (recommended for caching)", False),
    ]


def test_a_plan_whose_no_says_tell_claude_what_to_change_keeps_planning():
    """The live run (w152): claude 2.1.358 words its keep-planning answer
    "Tell Claude what to change". It is the plan's No (it starts nothing),
    so it says it keeps planning and has the box for what to change, as
    "No, keep planning" does."""
    m = ab.model(_dialog("claude_plan_tell_2_1_358"))
    assert m["shape"] == "plan"
    rows = _rows(m)
    assert rows[-1][1] == "Tell Claude what to change"
    assert rows[-1][2] == "It keeps planning. Say what to change."
    assert rows[-1][4] == "why"
    assert [r[2] for r in rows[:-1]] == [
        "Starts and edits files without asking.",
        "Starts and asks before each edit.",
    ]


def test_a_reason_that_only_repeats_the_command_is_not_shown_as_why():
    # The laptop's card read "It says why: python -m pytest -q." under that
    # same command: Claude had written the command as its description.
    screen = (DATA / "claude_bash.screen.txt").read_text()
    screen = screen.replace("uv add redis", "python -m pytest -q").replace(
        "Add redis as a dependency", "python -m pytest -q"
    )
    m = ab.model(dialogs.describe(ClaudeProvider().parse_dialog(screen), screen))
    assert m["what"]["command"] == "python -m pytest -q"
    assert m["why"] == ""
    # A real reason still shows.
    assert ab.model(_dialog("claude_bash"))["why"] == "Add redis as a dependency"
