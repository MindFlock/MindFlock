"""Needs you: the paragraph on every card (core.decisions_story)."""

from __future__ import annotations

import pytest

from backend.web.core import decisions as D
from backend.web.core import decisions_story as st
from backend.web.core import needs_you as N


@pytest.fixture(autouse=True)
def _fresh():
    st.reset()
    yield
    st.reset()


def _perm(**over):
    card = {
        "id": "c1",
        "kind": "permission",
        "since": 1000.0,
        "session": {"title": "billing-export"},
        "headline": "Wants to run a command: uv add redis",
        "look_at": {"text": "uv add redis", "kind": "command"},
        "yes": {
            "label": "Sure, just once",
            "effect": "Runs this one command",
            "op": "yes",
        },
        "no": {
            "label": "No thanks…",
            "effect": "Answers No and tells it why",
            "op": "no",
        },
    }
    card.update(over)
    return card


ROW = {
    "title": "billing-export",
    "task": "Export invoices as CSV with a background job",
    "asking": {
        "dialog": {
            "question": "Bash command — Add redis as a dependency. Do you want to proceed?",
            "command": "uv add redis",
        }
    },
}


# --------------------------------------------------------------------------- #
# Cleaning
# --------------------------------------------------------------------------- #
def test_clean_drops_markdown_tool_noise_file_lists_and_code():
    raw = (
        "I'll add **redis** as a `dependency` so the export job can queue work.\n\n"
        "⏺ Bash(uv add redis)\n  ⎿  Resolved 3 packages\n\n"
        "- `src/jobs/export.py` (+40 −2)\n- tests/test_export.py\n\n"
        "```python\nx = 1\n```\n"
        "## Summary\n"
        "Then I'll run the tests."
    )
    out = st.clean(raw)
    assert out == (
        "I'll add redis as a dependency so the export job can queue work. "
        "Then I'll run the tests."
    )
    for sign in ("**", "`", "⏺", "⎿", "export.py", "x = 1", "Summary"):
        assert sign not in out


def test_clean_masks_a_key_as_elsewhere():
    out = st.clean("Set it with sk-ant-api03-" + "a" * 40 + " in the env.")
    assert "sk-ant" not in out and "[removed]" in out


def test_clean_keeps_at_most_three_sentences_and_cuts_at_a_word():
    out = st.clean("One. Two. Three. Four. Five.")
    assert out == "One. Two. Three."
    long = st.clean("word " * 200, max_chars=60)
    assert len(long) <= 60 and long.endswith("…") and " wor…" not in long


def test_clean_of_nothing_is_nothing():
    assert st.clean("") == ""
    assert st.clean("```\nonly code\n```") == ""


# --------------------------------------------------------------------------- #
# The paragraph
# --------------------------------------------------------------------------- #
def test_facts_say_only_what_the_card_does_not_owner_example():
    """The owner's billing-export card: the headline, "1 min ago" and each
    button's line are on the card already. The paragraph is the work, why
    it asks now, and what changes."""
    out = st.compose(_perm(), ROW, now=1000.0 + 4 * 60)
    assert out["from"] == "facts"
    assert out["story"] == (
        "It was asked to export invoices as CSV with a background job. It wants "
        "to install redis. That adds a new package to the project."
    )


def test_no_time_no_missing_message_no_yes_no_no_headline_twice():
    out = st.compose(_perm(), ROW, now=1000.0 + 4 * 60)
    for gone in ("minute", "ago", "no message", "Yes:", "No:", "It wants to run"):
        assert gone not in out["story"]


def test_a_check_card_that_only_repeats_its_headline_says_nothing():
    """ "It was asked to draft the 1.4 release notes. Yes: Already committed…"
    under "Drafted the 1.4.0 release notes from the merged PRs.": both are
    on the card already."""
    card = _perm(
        kind="review",
        headline="Drafted the 1.4.0 release notes from the merged PRs.",
        look_at=None,
        yes={"effect": "Already committed; pushes it and opens a PR into main"},
        no={"effect": "You say why and the agent fixes it"},
    )
    out = st.compose(card, {"task": "Draft the 1.4 release notes"})
    assert out["story"] == ""


def test_a_check_card_says_the_work_when_the_headline_does_not():
    card = _perm(kind="review", headline="2 tests failed", look_at=None)
    out = st.compose(card, {"task": "Find out why the dashboard test is flaky"})
    assert out["story"] == "It was asked to find out why the dashboard test is flaky."


def test_its_last_message_comes_before_the_task_alone():
    out = st.compose(
        _perm(), ROW, reply="I need redis for the job queue, so I'm adding it."
    )
    assert out["from"] == "reply"
    assert out["story"] == (
        "It was asked to export invoices as CSV with a background job. It wants "
        "to install redis. Before asking, it said: I need redis for the job queue, "
        "so I'm adding it. That adds a new package to the project."
    )


def test_what_cannot_be_undone_is_said():
    for cmd, does, line in (
        (
            "rm -rf build/cache",
            "delete the folder build/cache",
            "That can't be undone.",
        ),
        (
            "git push --force origin main",
            "force-push over main",
            "That can't be undone.",
        ),
        (
            "git reset --hard HEAD~3",
            "throw away uncommitted changes and move the branch to HEAD~3",
            "That can't be undone.",
        ),
        (
            "git push origin main",
            "push main to origin",
            "That sends work off this computer.",
        ),
        (
            "npm install left-pad",
            "install left-pad",
            "That adds a new package to the project.",
        ),
    ):
        card = _perm(
            headline="Wants to run a command: " + cmd,
            look_at={"text": cmd, "kind": "command"},
        )
        row = {"task": "Tidy the build", "asking": {"dialog": {"command": cmd}}}
        out = st.compose(card, row)
        assert out["story"] == (
            "It was asked to tidy the build. It wants to %s. %s" % (does, line)
        ), cmd


def test_the_report_comes_first():
    card = _perm(
        kind="review",
        headline="Drafted the notes.",
        yes={"effect": "Commits it"},
        no=None,
    )
    out = st.compose(
        card,
        ROW,
        report="Drafted the notes. Wrote one line per merged PR.",
        reply="ignored",
    )
    assert out["from"] == "report"
    assert out["story"] == (
        "It was asked to export invoices as CSV with a background job. "
        "Its report: Wrote one line per merged PR."
    )


def test_a_report_that_is_the_headline_is_not_a_missing_report():
    card = _perm(
        kind="review",
        headline="Drafted the notes.",
        yes={"effect": "Commits it"},
        no=None,
    )
    out = st.compose(card, ROW, report="Drafted the notes.")
    assert out["from"] == "report"
    assert "without a report" not in out["story"]


def test_a_lead_names_itself_as_who_asked():
    card = _perm(kind="review", headline="Ready to check", look_at=None)
    out = st.compose(card, dict(ROW, parent="orchestrator"))
    assert out["story"] == (
        "orchestrator asked it to export invoices as CSV with a background job."
    )


def test_a_choice_says_its_work_and_no_filler():
    card = _perm(
        kind="choice",
        headline="Which database should the dashboard stats use?",
        yes=None,
        no=None,
        look_at=None,
        choice={"options": [{"key": "1"}]},
    )
    out = st.compose(card, {"task": "Add dashboard stats"})
    assert out["story"] == "It was asked to add dashboard stats."


def test_an_ask_with_nothing_known_says_what_the_command_does():
    out = st.compose(_perm(), {"title": "billing-export"})
    assert (
        out["story"]
        == "It wants to install redis. That adds a new package to the project."
    )
    out = st.compose(
        _perm(look_at={"text": "ls", "kind": "command"}), {"title": "billing-export"}
    )
    assert out["story"] == "It wants to list files."


def test_a_task_that_is_not_an_order_is_quoted_never_glued():
    out = st.compose(_perm(look_at=None), {"task": "CSV export for invoices"})
    assert out["story"] == "It was asked: “CSV export for invoices”."


def test_the_model_speaks_only_when_nothing_else_did():
    out = st.compose(
        _perm(),
        ROW,
        model="It is exporting invoices. It waits for an OK to add redis.",
    )
    assert out["from"] == "model"
    assert out["story"] == (
        "It is exporting invoices. It waits for an OK to add redis. "
        "That adds a new package to the project."
    )


def test_the_model_is_asked_for_what_the_card_does_not_show():
    p = st.model_prompt(_perm(), ROW)
    assert "headline" not in p.lower() or "already" in p.lower()
    assert "Do not repeat" in p
    assert "how long ago" in p


# --------------------------------------------------------------------------- #
# Attach: at once, kept, filled in behind
# --------------------------------------------------------------------------- #
def test_attach_reads_the_transcript_once_and_keeps_it():
    calls = []

    def reply(title):
        calls.append(title)
        return "I need redis for the job queue."

    cards = [_perm()]
    st.attach(
        cards,
        {"billing-export": ROW},
        reply=reply,
        model=lambda c, r: "",
        background=False,
        now=1000.0,
    )
    assert cards[0]["story_from"] == "reply"
    assert "I need redis" in cards[0]["story"]
    again = [_perm()]
    st.attach(
        again,
        {"billing-export": ROW},
        reply=reply,
        model=lambda c, r: "",
        background=False,
    )
    assert again[0]["story"] == cards[0]["story"]
    assert calls == ["billing-export"]


def test_a_kept_paragraph_is_written_again_for_a_new_prompt(monkeypatch):
    """Live run: a session's second permission (touch perm-two.txt) said "You
    asked it to … touch perm-ok.txt" — the paragraph was read while the row
    still held the first prompt, then kept for good."""
    monkeypatch.setattr(st, "_stop_reply", lambda title: None)
    old = dict(ROW, task="Run this shell command: touch perm-ok.txt")
    new = dict(old, last_prompt_full="Now run this shell command: touch perm-two.txt")
    card = lambda: _perm(id="p2", headline="Wants to run a command: touch perm-two.txt")
    kw = dict(
        reply=lambda t: "Creating it now.", model=lambda c, r: "", background=False
    )
    first = [card()]
    st.attach(first, {"billing-export": old}, now=1000.0, **kw)
    assert "perm-ok" in first[0]["story"]
    later = [card()]
    st.attach(later, {"billing-export": new}, now=1001.0, **kw)
    assert "perm-two" in later[0]["story"] and "perm-ok" not in later[0]["story"]


def test_an_ask_does_not_quote_the_last_turns_reply_as_said_before_it(monkeypatch):
    """The transcript's newest words were the previous turn's ("I ran touch
    perm-ok.txt…", filed by the Stop hook before this card): not what it
    said before this ask."""
    prev = "I ran touch perm-ok.txt. It produced no output, which means it worked."
    monkeypatch.setattr(st, "_stop_reply", lambda title: (900.0, prev))
    kw = dict(model=lambda c, r: "", background=False, now=1000.0)
    cards = [_perm(id="p3", since=1000.0)]
    st.attach(cards, {"billing-export": ROW}, reply=lambda t: prev, **kw)
    assert "perm-ok" not in cards[0]["story"]
    # A reply of THIS turn (newer than the filed one) is said.
    cards = [_perm(id="p4", since=1000.0)]
    st.attach(
        cards,
        {"billing-export": ROW},
        reply=lambda t: "I need redis for the queue.",
        **kw,
    )
    assert "I need redis" in cards[0]["story"]
    # A finished card's reply is the filed one, and is said.
    cards = [_perm(id="p5", kind="finished", since=1000.0)]
    st.attach(cards, {"billing-export": ROW}, reply=lambda t: prev, **kw)
    assert "perm-ok" in cards[0]["story"]


def test_the_persons_own_prompt_is_never_what_it_said(monkeypatch):
    """Live run: with no transcript words the row's ``last_turn`` stood in,
    and it held the prompt: "Before asking, it said: Now run … touch
    perm-three.txt"."""
    monkeypatch.setattr(st, "_stop_reply", lambda title: None)
    p = "Now run this shell command and nothing else: touch perm-three.txt"
    row = dict(ROW, last_prompt_full=p, last_turn=p)
    cards = [_perm(id="p6")]
    st.attach(
        cards,
        {"billing-export": row},
        reply=lambda t: "",
        model=lambda c, r: "",
        background=False,
        now=1000.0,
    )
    assert "it said" not in cards[0]["story"]


def test_a_prompt_with_a_quoted_question_is_never_cut_inside_it():
    """Live run: a finished card said 'first "Which language for the demo?
    with options …; second "Which test runner?' — the quote after the
    question was eaten and the sentence ended inside the next quote."""
    p = (
        "Use your AskUserQuestion tool to ask me two questions in one go: first "
        '"Which language for the demo?" with options Python and Go; second '
        '"Which test runner?" with options pytest and unittest. Ask them, then stop.'
    )
    line = st.asked_line({"last_prompt_full": p})
    assert '"Which language for the demo?" with options Python and Go' in line
    assert '"Which test runner?" with options pytest and unittest.' in line
    assert line.count('"') % 2 == 0
    # Sentences still end where one does.
    assert st.sentences('It ran. "Done?" he asked. Yes!') == [
        "It ran.",
        '"Done?" he asked.',
        "Yes!",
    ]


def test_attach_asks_the_model_once_when_nothing_was_said():
    asked = []

    def model(card, row):
        asked.append(card["id"])
        return "It waits for an OK to add redis."

    for _ in range(2):
        cards = [_perm()]
        st.attach(
            cards,
            {"billing-export": ROW},
            reply=lambda t: "",
            model=model,
            background=False,
        )
        assert cards[0]["story_from"] == "model"
    assert asked == ["c1"]


def test_attach_with_the_model_off_says_the_facts_never_the_minutes():
    """The card's head says how long ago; the paragraph never does (it would
    go stale while the facts are kept)."""
    cards = [_perm()]
    st.attach(
        cards,
        {"billing-export": ROW},
        reply=lambda t: "",
        model=lambda c, r: "",
        background=False,
        now=1000.0 + 120,
    )
    assert cards[0]["story_from"] == "facts"
    assert cards[0]["story"].startswith("It was asked to export invoices")
    assert "ago" not in cards[0]["story"]


def test_the_model_is_off_under_tests_and_with_words_only(monkeypatch):
    # Under pytest the real CLI is never run: the call answers nothing.
    assert st.ask_model(_perm(), ROW) == ""
    from backend.web.core import prompt_router

    monkeypatch.setattr(prompt_router, "dispatch_settings", lambda: {"model": "words"})
    monkeypatch.setattr(
        prompt_router, "ask_model", lambda p: pytest.fail("asked while off")
    )
    assert st.ask_model(_perm(), ROW) == ""


def test_attach_never_waits_a_report_shows_at_once():
    card = _perm(
        kind="review",
        _report="Wrote the export job and its tests.",
        yes={"effect": "Commits it"},
        no=None,
    )
    st.attach(
        [card],
        {"billing-export": ROW},
        reply=lambda t: pytest.fail("no read needed"),
        background=False,
    )
    assert card["story_from"] == "report"
    assert card["topic"] == "Export invoices as CSV with a background job"


def test_a_remote_session_uses_its_rows_snippet():
    card = _perm(session={"title": "mac-mini::docs"})
    row = dict(ROW, last_turn="Adding redis so the queue works.")
    st.attach([card], {"mac-mini::docs": row}, model=lambda c, r: "", background=False)
    assert card["story_from"] == "reply"
    assert "Adding redis so the queue works." in card["story"]


# --------------------------------------------------------------------------- #
# What the list and readers see
# --------------------------------------------------------------------------- #
def test_a_review_row_says_what_is_ready():
    card = {
        "kind": "review",
        "topic": "CSV export with a background job",
        "line": D.session_line("review", "Ready to review"),
    }
    assert N.short_of(card) == "CSV export with a background job"
    # A landed or half-way line still says its state.
    landed = dict(card, line=D.session_line("landed", "Landed"))
    assert N.short_of(landed) == "Landed"
    assert (
        N.short_of(
            {"kind": "review", "line": D.session_line("review", "Ready to review")}
        )
        == "Ready to review"
    )


def test_the_fingerprint_moves_when_a_paragraph_fills_in():
    a = {"id": "x", "band": "blocked", "headline": "h", "yes": None, "no": None}
    assert D.fingerprint([a]) != D.fingerprint([dict(a, story="It was asked to…")])


def test_public_cards_keep_story_and_drop_internals():
    card = dict(
        _perm(),
        story="s",
        story_from="facts",
        topic="t",
        _report="r",
        _topic="t",
        _acts={},
        _key="k",
    )
    out = D.public(card)
    assert out["story"] == "s" and out["topic"] == "t" and out["story_from"] == "facts"
    assert not [k for k in out if k.startswith("_")]


# --------------------------------------------------------------------------- #
# Headlines say the whole thing (a question a person decides on is never cut)
# --------------------------------------------------------------------------- #
NOW = 1_800_000_000.0


def _asking_row(dialog):
    from backend.web.core import outbox

    row = {
        "title": "billing-export",
        "repo": "/src/acme-api",
        "program": "claude",
        "provider": "claude",
        "status": "running",
        "started": True,
        "activity": "clarify",
        "activity_since": NOW - 60,
        "asking": {"kind": "dialog", "ts": NOW - 5, "seq": 1, "dialog": dialog},
    }
    waiting = outbox.build([row], [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    return D.build([row], waiting, now=NOW)


def test_a_long_command_is_whole_below_and_not_cut_in_the_headline():
    cmd = "python scripts/export_invoices.py " + " ".join(
        "--flag-%d value" % i for i in range(30)
    )
    dialog = {
        "kind": "dialog",
        "id": "d",
        "parsed": True,
        "question": "Do you want to proceed?",
        "command": cmd,
        "options": [
            {"key": "1", "label": "Yes", "kind": "yes"},
            {"key": "3", "label": "No", "kind": "no"},
        ],
    }
    (card,) = _asking_row(dialog)
    assert "…" not in card["headline"]
    assert card["look_at"]["text"] == cmd
    short = dict(dialog, command="uv add redis")
    (card,) = _asking_row(short)
    assert card["headline"].endswith(": uv add redis")


def test_a_prompt_it_could_not_read_says_so_not_a_screen_scrap():
    dialog = {
        "kind": "dialog",
        "id": "d",
        "parsed": False,
        "question": "←/→ to move · Enter to pick",
        "options": [],
    }
    (card,) = _asking_row(dialog)
    assert card["unreadable"] is True
    assert card["headline"] == D.UNREAD_HEADLINE


# --------------------------------------------------------------------------- #
# F11: a Bash permission's headline says what it will run
# --------------------------------------------------------------------------- #
def test_a_bash_permission_that_mentions_writing_says_it_runs_a_command():
    dialog = {
        "kind": "dialog",
        "id": "d",
        "parsed": True,
        "heading": "Bash command",
        "question": "Bash command — Write the invoices to a CSV file. Do you want to proceed?",
        "command": "python scripts/export.py > out/invoices.csv",
        "options": [
            {"key": "1", "label": "Yes", "kind": "yes"},
            {"key": "3", "label": "No", "kind": "no"},
        ],
    }
    assert D.dialog_want(dialog) == "Wants to run a command"
    (card,) = _asking_row(dialog)
    assert (
        card["headline"]
        == "Wants to run a command: python scripts/export.py > out/invoices.csv"
    )
    # A real file edit still says so.
    edit = {
        "heading": "Edit file",
        "question": "Do you want to make this edit to app.py?",
        "command": "",
    }
    assert D.dialog_want(edit) == "Wants to change a file"
    shell = {"heading": "shell", "question": "Delete the old exports?", "command": ""}
    assert D.dialog_want(shell) == "Wants to run a command"


# --------------------------------------------------------------------------- #
# Walk F7: finished, not committed — a card that says what is there
# --------------------------------------------------------------------------- #
def _finished_row(**kw):
    row = {
        "title": "billing-export",
        "repo": "/src/acme-api",
        "branch": "feat/billing-export",
        "program": "claude",
        "provider": "claude",
        "status": "running",
        "started": True,
        "stage": "agent",
        "activity": "idle",
        "activity_since": NOW - 300,
        "task": "Export invoices as CSV with a background job",
        "last_turn": {"at": NOW - 300},
        "diff_stat": {
            "files": 3,
            "additions": 48,
            "deletions": 3,
            "uncommitted": {"files": 3, "additions": 48, "deletions": 3},
        },
    }
    row.update(kw)
    return row


def test_finished_work_not_committed_gets_a_card_with_the_next_step():
    (card,) = D.build([_finished_row()], [], now=NOW)
    assert card["kind"] == "finished"
    assert card["band"] == "to_check"
    assert "3 files" in card["headline"] and "not committed" in card["headline"]
    assert card["yes"]["label"] == "Commit it"
    assert "nothing is pushed" in card["yes"]["effect"].lower()
    assert card["_acts"]["yes"][0]["path"] == "/api/instances/billing-export/ship-now"
    assert card["_acts"]["yes"][0]["json"] == {"lane": "commit"}
    assert card["no"]["note_required"] is True
    assert N.short_of(card) == "Finished, not committed"


def test_no_finished_card_while_it_works_asks_has_a_review_or_nothing_is_left():
    assert D.build([_finished_row(activity="working")], [], now=NOW) == []
    clean = _finished_row(diff_stat={"files": 3, "uncommitted": {"files": 0}})
    assert D.build([clean], [], now=NOW) == []
    assert D.build([_finished_row(stage="committed")], [], now=NOW) == []
    assert D.build([_finished_row(last_turn=None)], [], now=NOW) == []
    assert D.build([_finished_row(hidden_by="verify")], [], now=NOW) == []
    review = {
        "id": "c_be",
        "session": "billing-export",
        "title": "CSV export",
        "finished_at": NOW - 100,
        "claims": [],
        "steps": [],
        "verdict": None,
    }
    cards = D.build([_finished_row()], [], now=NOW, reviews=[review])
    assert [c["kind"] for c in cards] == ["review"]


def test_a_proof_line_is_never_cut_walk_f12():
    how = (
        "ran uv run pytest -q tests/unit/test_export.py "
        + "and checked the CSV by hand " * 10
    )
    review = {
        "id": "c_be",
        "session": "billing-export",
        "title": "CSV export",
        "finished_at": NOW - 100,
        "claims": [
            {"text": "Exports CSV", "evidence": {"result": "pass", "how": how}},
            {"text": "Handles refunds"},
        ],
        "steps": [],
        "verdict": None,
    }
    (card,) = D.build([], [], now=NOW, reviews=[review])
    checks = {c["name"]: c for c in card["review"]["checks"]}
    assert checks["Exports CSV"]["detail"] == " ".join(how.split())
    assert checks["Handles refunds"]["detail"] == D.NO_PROOF


def test_before_its_message_is_read_the_card_never_says_it_left_none():
    """The transcript is read on the background thread: meanwhile the card
    says only what is known, never "without a message" (seen in the
    scratch app: the agent had left one)."""
    import threading

    gate = threading.Event()

    def slow_reply(title):
        gate.wait(5)
        return "I added the stats client with a test."

    card = _perm(id="c-slow")
    st.attach(
        [card],
        {"billing-export": ROW},
        now=1100.0,
        reply=slow_reply,
        model=lambda c, r: "",
        done=lambda: None,
    )
    assert "message" not in card["story"]
    assert card["story_from"] == "facts"
    gate.set()
    # Once read and empty, it may say so.
    card2 = _perm(id="c-none")
    st.attach(
        [card2],
        {"billing-export": ROW},
        now=1100.0,
        reply=lambda t: "",
        model=lambda c, r: "",
        background=False,
    )
    assert "message" not in card2["story"]


def test_a_choice_on_a_route_says_what_waits_on_the_pick():
    """What hangs on a choice, in a person's terms (w152): nothing moves
    until it is picked, then the route goes on, named with its stop."""
    card = _perm(
        kind="choice",
        headline="Which database should the dashboard stats use?",
        yes=None,
        no=None,
        look_at=None,
        choice={"options": [{"key": "1"}]},
    )
    row = {
        "task": "Add dashboard stats",
        "flight": {
            "plan_name": "Ship the dashboard",
            "cursor": 1,
            "total": 5,
            "step": {"id": "s2", "kind": "session", "title": "Write the stats tables"},
        },
    }
    assert st.compose(card, row)["story"] == (
        "It was asked to add dashboard stats. Your pick lets it go on with "
        "“Write the stats tables”, stop 2 of 5 of “Ship the dashboard”."
    )
    # A route it branched from, with no stop of its own: the route by name.
    row["flight"] = {
        "plan_name": "Ship the dashboard",
        "cursor": 0,
        "total": 0,
        "step": None,
    }
    assert st.compose(card, row)["story"].endswith(
        "Your pick lets it go on with “Ship the dashboard”."
    )
    # No route: nothing to say beyond the work.
    assert st.compose(card, {"task": "Add dashboard stats"})["story"] == (
        "It was asked to add dashboard stats."
    )


def test_a_failed_stop_says_the_cause_in_plain_words_and_where_it_stopped():
    """The failed check, rewritten (w152): the cause in plain words, not the
    test runner's raw line, and which stop of which route failed."""
    raw = "exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed"
    card = _perm(
        kind="failed_stop",
        headline="“Run the tests” failed: " + raw,
        look_at={"text": raw},
        yes={
            "label": "Please fix it",
            "effect": "The agent fixes it, then “Run the tests” runs again",
            "op": "yes",
        },
    )
    row = {
        "task": "Find out why the dashboard test is flaky",
        "flight": {
            "plan_name": "Fix flaky CI",
            "cursor": 2,
            "total": 4,
            "step": {
                "id": "s3",
                "kind": "check",
                "title": "Run the tests",
                "failed_reason": raw,
            },
        },
    }
    assert st.compose(card, row)["story"] == (
        "It was asked to find out why the dashboard test is flaky. "
        "“Run the tests”, stop 3 of 4 of “Fix flaky CI”, failed: 2 of 43 tests "
        "fail, in src/App.test.tsx."
    )
    # A failure that is not a test count: where it stopped, and no raw text.
    row["flight"]["step"]["failed_reason"] = "exited 127: sh: pnpm: command not found"
    card["look_at"] = {"text": "exited 127: sh: pnpm: command not found"}
    assert st.compose(card, row)["story"] == (
        "It was asked to find out why the dashboard test is flaky. "
        "“Run the tests”, stop 3 of 4 of “Fix flaky CI”, failed."
    )


def test_finished_work_in_a_folder_another_session_shares_offers_no_commit():
    """The live run (w152): "Commit it · Commits its 4 files on main", then
    the server refused it, because nyw-b worked in the same folder. A commit
    there would hold both sessions' work, so the server never makes one for
    one session (``lanes.shared_checkout``). The card offers no button it
    can't keep: no Commit it, a line that says why, Not yet and Open session
    as before."""
    shared = dict(in_place=True, path="/src/acme-api")
    other = _finished_row(
        title="invoice-pdf", activity="working", in_place=True, path="/src/acme-api/"
    )
    (card,) = D.build([_finished_row(**shared), other], [], now=NOW)
    assert card["kind"] == "finished"
    assert "not committed" in card["headline"]
    assert card["yes"] is None
    assert "yes" not in card["_acts"]
    assert card["look_at"]["text"] == (
        "MindFlock can't commit it by itself: invoice-pdf works in this same "
        "folder, and a commit here would hold both sessions' work."
    )
    assert card["no"]["label"] == "Not yet…"
    assert [x["label"] for x in card["extras"]] == ["Open session"]
    every = [card["no"]["label"]] + [x["label"] for x in card["extras"]]
    assert not any("commit" in w.lower() for w in every)


@pytest.mark.parametrize(
    "mine,theirs",
    [
        (dict(in_place=True, path="/src/acme-api"), dict(path="/src/acme-api-2")),
        # Its own worktree: a commit there holds only its own work.
        (dict(in_place=False, path="/wt/billing-export"), dict(path="/wt/invoice-pdf")),
        # The other session is on another computer: not this folder.
        (
            dict(in_place=True, path="/src/acme-api"),
            dict(path="/src/acme-api", device="mac-mini"),
        ),
    ],
)
def test_finished_work_alone_in_its_folder_still_offers_commit_it(mine, theirs):
    other = _finished_row(
        title="invoice-pdf", activity="working", in_place=True, **theirs
    )
    (card,) = D.build([_finished_row(**mine), other], [], now=NOW)
    assert card["yes"]["label"] == "Commit it"
    assert card["look_at"] is None


# --------------------------------------------------------------------------- #
# F6: the first second of a permission says it is one
# --------------------------------------------------------------------------- #
def _marker(ev):
    import json

    from backend.providers import activity_markers as am

    p = am.marker_path("mindflock_billing-export")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"state": "clarify", "ts": int(NOW), "ev": ev}))


def _first_second_row():
    """A row the instant claude asks: its hook said clarify, its screen not
    read yet (core.asking ``dialog_asking`` with no fresh capture)."""
    from backend.web.core import outbox

    row = {
        "title": "billing-export",
        "tmux_name": "mindflock_billing-export",
        "repo": "/src/acme-api",
        "program": "claude",
        "provider": "claude",
        "status": "running",
        "started": True,
        "activity": "clarify",
        "activity_since": NOW - 1,
        "asking": {
            "kind": "dialog",
            "text": None,
            "ts": NOW - 1,
            "dialog_id": None,
            "parsed": False,
            "source": None,
        },
    }
    waiting = outbox.build([row], [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    return D.build([row], waiting, now=NOW)


def test_a_permission_not_read_yet_says_it_wants_your_permission():
    """F6, live (w150/w152): for its first second a permission card said "It
    asks you something on its screen". Claude's PermissionRequest hook has
    said what it is: the headline says "Wants your permission" until the
    screen is read."""
    _marker("PermissionRequest")
    (card,) = _first_second_row()
    assert card["kind"] == "permission"
    assert card["headline"] == "Wants your permission"


@pytest.mark.parametrize("ev", ["Notification", "Stop", None])
def test_a_prompt_not_read_and_not_known_to_be_a_permission_says_so(ev):
    if ev is not None:
        _marker(ev)
    (card,) = _first_second_row()
    assert card["headline"] == D.UNREAD_HEADLINE


# --------------------------------------------------------------------------- #
# F5: after your No, a finished card doesn't claim the work was done
# --------------------------------------------------------------------------- #
def _no(**kw):
    a = {
        "session": "billing-export",
        "kind": "permission",
        "op": "no",
        "said": "No",
        "note": "",
        "undone": False,
        # The turn ended (activity_since NOW - 300) right after it.
        "at": NOW - 305,
    }
    a.update(kw)
    return a


def test_work_that_stopped_at_your_no_says_so_not_that_it_finished():
    """F5, live (w150): "4. No" to a permission, claude stopped and waited,
    and the card read "Export invoices as CSV…: 3 files changed, not
    committed yet", as if the task were done. Its headline says it stopped
    at your No; its line (the list row, the phone's list) says the same."""
    (card,) = D.build([_finished_row()], [], now=NOW, answers=[_no()])
    assert card["kind"] == "finished"
    assert card["headline"] == "Stopped at your No: 3 files changed, not committed yet"
    assert card["line"] == {"state": "idle", "word": "Stopped at your No"}
    assert N.short_of(card) == "Stopped at your No"
    # The files are still there to commit.
    assert card["yes"]["label"] == "Commit it"


def test_the_answer_blocks_no_counts_too():
    """The answer block writes the button's words down, no op."""
    said = "No, and tell Claude what to do differently"
    (card,) = D.build([_finished_row()], [], now=NOW, answers=[_no(op="", said=said)])
    assert card["headline"].startswith("Stopped at your No: ")


@pytest.mark.parametrize(
    "answer",
    [
        _no(note="Use a temp folder instead"),  # it went on with your words
        _no(at=NOW - 1000),  # long before this turn ended
        _no(op="yes", said="Yes"),
        _no(undone=True),
        _no(session="invoice-pdf"),
        _no(kind="choice", said="No thanks"),
    ],
)
def test_finished_work_after_another_answer_still_says_what_it_did(answer):
    (card,) = D.build([_finished_row()], [], now=NOW, answers=[answer])
    assert card["headline"].startswith("Export invoices as CSV")
    assert N.short_of(card) == D.FINISHED_WORD


def test_only_the_newest_answer_to_the_session_counts():
    newer_yes = _no(op="yes", said="Yes", at=NOW - 302)
    (card,) = D.build([_finished_row()], [], now=NOW, answers=[_no(), newer_yes])
    assert card["headline"].startswith("Export invoices as CSV")


def test_the_answers_are_read_only_when_a_finished_card_needs_them():
    calls = []

    def read():
        calls.append(1)
        return [_no()]

    assert D.build([_finished_row(activity="working")], [], now=NOW, answers=read) == []
    assert calls == []
    two = [
        _finished_row(),
        _finished_row(title="invoice-pdf", task="Render invoice PDFs"),
    ]
    cards = D.build(two, [], now=NOW, answers=read)
    assert len(cards) == 2 and calls == [1]


# --------------------------------------------------------------------------- #
# The helper model's cost: kept on disk, asked only for a list someone reads
# --------------------------------------------------------------------------- #
@pytest.fixture
def helper(monkeypatch, tmp_path):
    """The default helper model switched on and counted, its paragraphs kept
    in a scratch file."""
    from backend.web.core import prompt_router

    asked = []

    def ask(prompt):
        asked.append(prompt)
        return "It waits for an OK to add redis to the export job."

    monkeypatch.setattr(st, "_model_on", lambda: True)
    # This computer's real memory reading stays out of these tests.
    monkeypatch.setattr(st, "_memory_tight", lambda: False)
    monkeypatch.setattr(prompt_router, "ask_model", ask)
    monkeypatch.setattr(st, "STORE_PATH", str(tmp_path / "card-stories.json"))
    return asked


def _read(cards, rows=None):
    with st.reading():
        st.attach(
            cards, rows or {"billing-export": ROW}, reply=lambda t: "", background=False
        )
    return cards


def test_a_restart_with_stored_cards_asks_the_model_nothing(helper):
    """The laptop: after a restart the server asked the model again for all
    70 waiting cards, one after another, before any page was open."""
    n = 5
    _read([_perm(id="c%d" % i) for i in range(n)])
    assert len(helper) == n
    st.reset()  # the restart: nothing in memory, the file stays
    cards = _read([_perm(id="c%d" % i) for i in range(n)])
    assert len(helper) == n, "a restart asked the model again"
    assert {c["story_from"] for c in cards} == {"model"}
    assert cards[0]["story"].startswith("It waits for an OK to add redis")


def test_a_card_whose_facts_changed_is_written_again(helper):
    _read([_perm()])
    st.reset()
    _read([_perm(headline="Wants to run a command: uv add celery")])
    assert len(helper) == 2


def test_the_servers_own_rebuild_asks_nothing_and_a_reader_then_does(helper):
    cards = [_perm()]
    # The watcher's rebuild after a restart: nobody reads the list.
    st.attach(cards, {"billing-export": ROW}, reply=lambda t: "", background=False)
    assert helper == [] and cards[0]["story_from"] == "facts"
    cards = _read([_perm()])
    assert len(helper) == 1 and cards[0]["story_from"] == "model"


def test_a_long_list_is_written_a_few_a_minute(helper, monkeypatch):
    monkeypatch.setattr(st, "MODEL_PER_MIN", 3)
    cards = _read([_perm(id="c%d" % i) for i in range(10)])
    assert len(helper) == 3
    assert [c["story_from"] for c in cards].count("model") == 3
    # Read again within the minute: nothing more is asked.
    _read([_perm(id="c%d" % i) for i in range(10)])
    assert len(helper) == 3
    # A minute on: the next few.
    monkeypatch.setattr(st, "_ASKED", [])
    _read([_perm(id="c%d" % i) for i in range(10)])
    assert len(helper) == 6


def test_no_helper_call_while_memory_reads_low_or_critical(monkeypatch, tmp_path):
    """The owner's laptop dropped off at 0.6 GB free: a helper call is a
    whole CLI process. While memory reads low or critical none starts; the
    cards keep their plain words, are due, and are written once it reads ok."""
    from backend import memory_pressure
    from backend.web.core import prompt_router

    level = {"v": "low"}
    asked = []
    monkeypatch.setattr(memory_pressure, "snapshot", lambda **k: {"level": level["v"]})
    monkeypatch.setattr(st, "_model_on", lambda: True)
    monkeypatch.setattr(st, "STORE_PATH", str(tmp_path / "card-stories.json"))
    monkeypatch.setattr(
        prompt_router, "ask_model", lambda p: asked.append(p) or "It waits for an OK."
    )
    cards = _read([_perm(id="m%d" % i) for i in range(3)])
    assert asked == []
    assert all(c["story_from"] != "model" for c in cards)
    level["v"] = "critical"
    _read([_perm(id="m%d" % i) for i in range(3)])
    assert asked == []
    level["v"] = "ok"
    monkeypatch.setattr(st, "_ASKED", [])
    cards = _read([_perm(id="m%d" % i) for i in range(3)])
    assert len(asked) == 3
    assert [c["story_from"] for c in cards] == ["model"] * 3


def test_only_the_list_a_person_reads_may_ask(monkeypatch):
    from backend.web.routes import decisions as route

    monkeypatch.setattr(route._decisions, "decisions", lambda: st._READING.get())
    assert route._read_cards() is True
    assert st._READING.get() is False


def test_the_kept_file_drops_old_entries_when_it_is_read(helper, monkeypatch):
    """made_by_us THINGS: card-stories.json keeps an entry 14 days, 400 at
    most; what is past that leaves the file when it is read."""
    import json
    import time as _time

    path = st.STORE_PATH
    now = _time.time()
    entry = {"story": "It waits.", "from": "model", "prompt": "", "facts": "f"}
    data = {"old": dict(entry, ts=str(round(now - 15 * 86400)))}
    for i in range(st.KEEP_MAX + 3):
        data["c%d" % i] = dict(entry, ts=str(round(now - i)))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    st._load()
    with open(path, encoding="utf-8") as f:
        left = json.load(f)
    assert "old" not in left
    assert len(left) == st.KEEP_MAX
    # The newest are the ones kept.
    assert "c0" in left and "c%d" % (st.KEEP_MAX + 2) not in left
