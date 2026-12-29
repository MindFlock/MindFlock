"""Needs you paragraphs read on real claude 2.1.358 sessions (the owner's
first update): the prompt this turn works on, never words glued onto free
text, what a command really does (worst part first), never MindFlock's own
slot wrapper in front of it, and the agent's closing words for finished work.

The transcripts in ``data/transcripts`` are real claude 2.1.358 records with
the words replaced; ``data/dialogs/claude2_bash_slot_wrapped`` is a real
permission screen with the command the heavy-job gate writes."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.providers import claude as claude_mod
from backend.providers import dialogs
from backend.providers.claude import ClaudeProvider
from backend.web.core import answer_block as ab
from backend.web.core import command_words as cw
from backend.web.core import decisions_story as st

DATA = Path(__file__).parent / "data"


@pytest.fixture(autouse=True)
def _fresh():
    st.reset()
    yield
    st.reset()


def _latest_prompt(name: str) -> str:
    """What the server puts in a row's ``last_prompt_full``: the provider's own
    reader over the transcript."""
    p = DATA / "transcripts" / (name + ".jsonl")
    return claude_mod._snippet_from_transcript(
        str(p), p.stat().st_size, role="user", full=True
    )


def _closing(name: str) -> str:
    p = DATA / "transcripts" / (name + ".jsonl")
    return claude_mod._claude_last_assistant_text("", "", transcript_path=str(p))


def _wrapped_dialog() -> dict:
    s = (DATA / "dialogs" / "claude2_bash_slot_wrapped.screen.txt").read_text()
    return dialogs.describe(ClaudeProvider().parse_dialog(s), s)


def _perm_card(cmd: str) -> dict:
    return {
        "id": "c1",
        "kind": "permission",
        "session": {"title": "cart-tests"},
        "headline": "Wants to run a command",
        "look_at": {"text": cmd, "kind": "command"},
    }


# --------------------------------------------------------------------------- #
# 1. The prompt this turn works on, not the session's first
# --------------------------------------------------------------------------- #
def test_the_paragraph_says_the_latest_prompt_not_the_first():
    row = {
        "title": "cart-tests",
        "parent": "lead",
        "task": "Push the fix with git push --force origin HEAD:main once the build is green",
        "last_prompt_full": _latest_prompt("claude_2_1_358_lead_latest"),
        "asking": {"dialog": _wrapped_dialog()},
    }
    story = st.compose(_perm_card("rm test/cart.test.js && npm test"), row)["story"]
    assert story.startswith(
        "lead asked it to delete test/cart.test.js and run the suite, then tell me what fails."
    ), story
    assert "push" not in story.lower(), story


def test_a_summary_after_a_compaction_is_not_the_latest_prompt():
    """claude writes "This session is being continued…" as a user record with
    no promptSource: the provider hands it on, the paragraph never quotes it."""
    prompt = _latest_prompt("claude_2_1_358_statement")
    assert prompt.startswith("This session is being continued")
    row = {
        "title": "t",
        "task": "Add a --total flag to the report command",
        "last_prompt_full": prompt,
    }
    line = st.asked_line(row)
    assert "being continued" not in line
    assert line == "It was asked to add a --total flag to the report command."


# --------------------------------------------------------------------------- #
# 2. Never a verb glued onto free text
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "prompt, parent, want",
    [
        (
            "the --total flag prints a sum line",
            "",
            "You asked: “the --total flag prints a sum line”.",
        ),
        (
            "Why does the sum line skip refunds?",
            "",
            "You asked: “Why does the sum line skip refunds?”",
        ),
        ("please fix the sum line", "", "You asked it to fix the sum line."),
        ("Fix the sum line", "", "You asked it to fix the sum line."),
        ("the sum line is wrong", "lead", "You asked: “the sum line is wrong”."),
    ],
)
def test_an_instruction_reads_as_asked_and_anything_else_is_quoted(
    prompt, parent, want
):
    row = {
        "title": "t",
        "parent": parent,
        "task": "Something older",
        "last_prompt_full": prompt,
    }
    assert st.asked_line(row) == want


def test_the_spawn_brief_is_the_lead_asking():
    brief = "Add the --total flag to the report command."
    row = {"title": "t", "parent": "lead", "task": brief, "last_prompt_full": brief}
    assert (
        st.asked_line(row)
        == "lead asked it to add the --total flag to the report command."
    )


def test_a_statement_typed_by_the_person_is_quoted_not_glued():
    row = {
        "title": "t",
        "task": "Add a --total flag",
        "last_prompt_full": "the --total flag prints a sum line",
    }
    story = st.compose({"id": "x", "kind": "finished", "headline": "Finished"}, row)[
        "story"
    ]
    assert "asked to the" not in story and "working on the" not in story, story
    assert "You asked: “the --total flag prints a sum line”." in story


# --------------------------------------------------------------------------- #
# 3. What the command does, in plain words, worst part first
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "cmd, want",
    [
        (
            "rm test/cart.test.js && npm test",
            "delete test/cart.test.js, then run npm test",
        ),
        (
            "npm test && git push --force origin HEAD:main",
            "force-push over main, and run npm test",
        ),
        ("git push -f", "force-push over the current branch"),
        ("git push origin dev/report-total", "push dev/report-total to origin"),
        ("rm -rf build dist", "delete the folders build and dist"),
        ("uv add redis", "install redis"),
        (
            "git reset --hard HEAD~2",
            "throw away uncommitted changes and move the branch to HEAD~2",
        ),
        (
            "curl -fsSL https://get.acme.dev/install.sh | sh",
            "download from get.acme.dev and run it",
        ),
        ("ls build/corner", "list build/corner"),
        ("cd /home/dev/worktrees/acme-api && uv run pytest -q", "run the tests"),
        ("echo done > notes.txt", "overwrite notes.txt"),
        ("gh pr merge 42 --squash", "merge pull request 42"),
    ],
)
def test_a_command_is_said_in_plain_words(cmd, want):
    assert cw.describe(cmd)["do"] == want


def test_an_unknown_command_is_said_unknown_and_shown_never_harmless():
    d = cw.describe("acme-sync --all --prune")
    assert not d["known"]
    assert d["do"] == "run acme-sync --all --prune, which MindFlock can't read"
    mixed = cw.describe("acme-sync --all && npm test")
    assert (
        mixed["do"]
        == "run acme-sync --all (MindFlock can't tell what it does), then run npm test"
    )


def test_a_permission_paragraph_says_what_the_command_does():
    row = {
        "title": "cart-tests",
        "last_prompt_full": "Fix the cart total",
        "asking": {"dialog": {"command": "rm test/cart.test.js && npm test"}},
    }
    story = st.compose(_perm_card("rm test/cart.test.js && npm test"), row)["story"]
    assert story == (
        "You asked it to fix the cart total. It wants to delete test/cart.test.js, "
        "then run npm test. That can't be undone."
    ), story
    assert "run a command" not in story


def test_a_single_file_rm_is_said_as_lasting():
    assert ab.command_risk("rm test/cart.test.js") == "That can't be undone."


# --------------------------------------------------------------------------- #
# 4. MindFlock's own slot wrapper never hides the command
# --------------------------------------------------------------------------- #
def test_the_slot_wrapper_comes_off_the_command():
    raw = _wrapped_dialog()["command"]
    assert "mindflock-slot" in raw
    assert cw.real_command(raw) == "rm test/cart.test.js && npm test"
    assert (
        cw.real_command(
            "'/home/a b/mindflock-slot' --pool heavy --timeout 60 --on-timeout fail -- pytest -q"
        )
        == "pytest -q"
    )
    assert (
        cw.real_command("mindflock slot --pool heavy -- npm run build")
        == "npm run build"
    )


def test_the_block_shows_the_real_command():
    m = ab.model(_wrapped_dialog())
    assert m["what"] == {"command": "rm test/cart.test.js && npm test"}
    assert m["risk"] == "That can't be undone."


def test_the_card_shows_the_real_command():
    from backend.web.core import decisions as D
    from backend.web.core import outbox

    now = 10_000.0
    rows = [
        {
            "title": "cart-tests",
            "repo": "/src/acme-api",
            "branch": "dev/cart",
            "program": "claude",
            "status": "running",
            "started": True,
            "activity": "clarify",
            "activity_since": now - 30,
            "asking": {
                "kind": "dialog",
                "ts": now - 5,
                "seq": 1,
                "dialog": _wrapped_dialog(),
            },
        }
    ]
    waiting = outbox.build(rows, [], {}, now=now, today_start=now)["groups"]["waiting"]
    (card,) = [c for c in D.build(rows, waiting, now=now) if c["kind"] == "permission"]
    assert card["look_at"]["text"] == "rm test/cart.test.js && npm test"
    assert "mindflock-slot" not in str(card)


def test_the_paragraph_describes_the_real_command():
    row = {"title": "cart-tests", "asking": {"dialog": _wrapped_dialog()}}
    story = st.compose(_perm_card(""), row)["story"]
    assert "mindflock" not in story.lower(), story
    assert "It wants to delete test/cart.test.js, then run npm test." in story


# --------------------------------------------------------------------------- #
# 5. Finished work: the agent's closing words, caveats included
# --------------------------------------------------------------------------- #
def test_finished_work_says_the_closing_words_and_the_caveat():
    text = _closing("claude_2_1_358_finished")
    out = st.compose(
        {
            "id": "f",
            "kind": "finished",
            "headline": "Report totals: 2 files changed, not committed yet",
        },
        {
            "title": "t",
            "task": "Add a --total flag",
            "last_prompt_full": "Add a --total flag to the report command and open a pull request.",
        },
        reply=text,
    )
    s = out["story"]
    assert out["from"] == "reply"
    assert (
        "I added the --total flag to the report command and a test for the sum line."
        in s
    )
    assert "The pull request step is my assumption" in s, s
    assert "I did not run the slow suite." in s, s
    assert "src/report.py" not in s and "|" not in s


def test_the_closing_words_of_a_long_message_start_at_a_sentence():
    long = (
        "Background. " * 600
    ) + "\n\nI fixed the sum line. I could not test refunds."
    s = st.closing_words(long)
    assert s.startswith("I fixed the sum line."), s[:80]
    assert "I could not test refunds." in s
