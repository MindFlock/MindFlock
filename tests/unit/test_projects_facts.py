"""Projects: the rules over facts (``core.projects_facts``) and their words
(``core.projects_words``). One test for every row of PROJECTS-DESIGN.md §3
(the state words) and §9 (the hard cases); all data invented."""

from __future__ import annotations

from backend.web.core import projects_facts as F
from backend.web.core import projects_words as W

NOW = 1_800_000_000.0
H = 3600.0
D = 86400.0


def S(lid="l1", **kw):
    """One session fact, idle and with nothing proven."""
    base = {
        "lineage_id": lid,
        "title": "invoice-%s" % lid,
        "device": None,
        "device_label": None,
        "heard_at": 0.0,
        "quiet": False,
        "working": False,
        "repo": "acme-app",
        "task": "",
        "pr": None,
        "merged_at": 0.0,
        "deployed_at": 0.0,
        "deploy_until": 0.0,
        "deploy_failed": False,
        "check": None,
        "live": True,
        "you_said_at": 0.0,
        "card": None,
        "waiting_on": [],
        "report": None,
        "route": None,
        "touched_at": NOW - H,
    }
    base.update(kw)
    return base


def stmt(sid="s-00000001", kinds=("merged",), text="Finance can download a CSV"):
    return {"id": sid, "text": text, "proof_kinds": list(kinds)}


def view(st, sessions, agreed=True, n=1, deployed_at=0.0):
    return F.statement_view(st, n, sessions, NOW, agreed, deployed_at)


def state_of(statements, facts, agreed=True):
    st = F.project_state(statements, agreed, facts, NOW)
    words = W.state_words(st, F.count(statements, agreed), NOW)
    return st, words


MERGED = dict(
    merged_at=NOW - 3 * D, pr={"number": 412, "url": "https://example.test/pull/412"}
)
CHECKED = dict(
    check={
        "state": "passed",
        "at": NOW - 2 * D,
        "detail": "",
        "evidence": "48 tests pass",
    }
)


# --------------------------------------------------------------------------- #
# §3: the state words, first rule that applies wins
# --------------------------------------------------------------------------- #
def test_done_when_every_statement_is_proven():
    s = S(**MERGED, deployed_at=NOW - 2.5 * D, **CHECKED)
    sts = [view(stmt(kinds=["merged", "deployed", "checked_live"]), [s])]
    st, words = state_of(sts, [s])
    assert sts[0]["state"] == "true"
    assert st["word"] == "done" and words["label"].startswith("Done ")
    assert words["reason"] == "All 1 points true."


def test_waiting_on_you_when_any_card_however_old_with_its_age():
    s = S(
        **MERGED,
        card={
            "id": "c1",
            "at": NOW - 2 * D,
            "hash": "#needs-you/x",
            "text": "A failed live check",
        },
    )
    sts = [view(stmt(kinds=["merged", "checked_live"]), [s])]
    st, words = state_of(sts, [s])
    assert st["word"] == "you"
    assert words["label"] == "Waiting on you · 2 d"
    assert st["whose_move"] == {"who": "you", "card": "c1", "asked_at": NOW - 2 * D}
    assert st["fact"]["open"] == {"hash": "#needs-you/x"}


def test_waiting_on_a_named_person_when_the_next_move_is_theirs():
    s = S(
        waiting_on=[
            {
                "who": "Omar",
                "since": NOW - D,
                "last_asked_at": NOW - D,
                "what": "review PR #88",
            }
        ]
    )
    sts = [view(stmt(), [s])]
    st, words = state_of(sts, [s])
    assert st["word"] == "other"
    assert words["label"] == "Waiting on Omar"
    assert (
        words["reason"]
        == "Omar's move since 1 d ago: review PR #88. Last asked 1 d ago."
    )
    assert st["whose_move"]["who"] == "Omar"


def test_on_track_while_a_session_works_on_it():
    s = S(working=True)
    st, words = state_of([view(stmt(), [s])], [s])
    assert st["word"] == "track" and words["label"] == "On track"
    assert words["reason"] == "invoice-l1 is working on it."


def test_on_track_while_a_deploy_is_inside_its_expected_time():
    s = S(merged_at=NOW - 10 * 60, deploy_until=NOW + 20 * 60)
    st, _ = state_of([view(stmt(kinds=["merged", "deployed"]), [s])], [s])
    assert st["word"] == "track" and st["why"] == "deploy_wait"


def test_stuck_when_it_is_nobodys_move_and_statements_are_open():
    s = S(merged_at=NOW - 3 * D, deploy_until=NOW - 3 * D + 30 * 60)
    st, words = state_of([view(stmt(kinds=["merged", "deployed"]), [s])], [s])
    assert st["word"] == "stuck"
    assert st["whose_move"] == {"who": None}
    assert words["reason"] == (
        "Nobody's move: merged 3 d ago, the deploy expected by now never came, "
        "and no session is working on it."
    )


def test_the_list_sorts_stuck_first_then_waiting_on_you_oldest_first():
    stuck = {"word": "stuck", "since": 0}
    you_old = {"word": "you", "since": NOW - 3 * D}
    you_new = {"word": "you", "since": NOW - H}
    other = {"word": "other", "since": NOW - D}
    track = {"word": "track", "since": 0}
    done = {"word": "done", "since": 0}
    order = sorted(
        [done, track, other, you_new, you_old, stuck], key=lambda s: F.sort_key(s, 0)
    )
    assert order == [stuck, you_old, you_new, other, track, done]


def test_a_card_outranks_a_named_person_and_work_in_progress():
    s = S(
        working=True,
        card={"id": "c9", "at": NOW - 60, "hash": "#needs-you/x", "text": "Pick one"},
        waiting_on=[{"who": "Sam", "since": NOW - D}],
    )
    st, _ = state_of([view(stmt(), [s])], [s])
    assert st["word"] == "you"


# --------------------------------------------------------------------------- #
# Proof, its measured number, and never Done while proof is missing
# --------------------------------------------------------------------------- #
def test_proof_carries_its_measured_number_and_its_source():
    s = S(**MERGED, **CHECKED)
    v = view(stmt(kinds=["merged", "checked_live"]), [s])
    chips = {p["kind"]: p for p in v["proof"]}
    assert chips["merged"]["text"] == "Merged · PR #412"
    assert chips["merged"]["fact"]["open"] == {"url": "https://example.test/pull/412"}
    assert chips["checked_live"]["result"] == {"value": 48, "unit": "tests pass"}
    assert chips["checked_live"]["by"] == "live check"
    assert chips["merged"]["fact"]["age_s"] == int(3 * D)


def test_measured_numbers_are_only_ever_read_never_invented():
    assert F.measured("48 tests pass") == {"value": 48, "unit": "tests pass"}
    assert F.measured("Timed live: 38 s for 24,000 rows") == {
        "value": 38,
        "unit": "s",
        "of": "24,000 rows",
    }
    assert F.measured("1,870 of 1,870 amounts with 2 decimals") == {
        "value": 1870,
        "unit": "of 1,870 amounts",
    }
    assert F.measured("it works well") is None


def test_never_done_while_a_proof_is_missing():
    s = S(**MERGED)
    sts = [view(stmt(kinds=["merged", "deployed"]), [s])]
    assert sts[0]["state"] == "open"
    assert sts[0]["missing"] == ["deployed"]
    assert W.proof_needed(sts[0]["missing"]) == "Proof needed: deployed"
    st, _ = state_of(sts, [s])
    assert st["word"] != "done"


def test_a_proposed_finish_line_never_counts_as_done_nor_says_true():
    s = S(**MERGED)
    sts = [view(stmt(), [s], agreed=False)]
    count = F.count(sts, agreed=False)
    assert count == {"true": 1, "of": 1, "proposed": True}
    assert W.points(count) == "1 of 1 proposed points"
    st, words = state_of(sts, [s], agreed=False)
    assert st["word"] == "you" and st["why"] == "agree"
    assert words["reason"].endswith("waits for you to agree.")


def test_a_reported_claim_with_evidence_proves_a_test_statement():
    rep = {
        "at": NOW - H,
        "status": "done",
        "claims": [{"text": "CSV export s-00000001", "evidence": "pytest: 48 passed"}],
    }
    v = view(stmt(kinds=["test"]), [S(report=rep)])
    assert v["state"] == "true"
    assert v["proof"][0]["result"] == {"value": 48, "unit": "tests pass"}
    assert v["proof"][0]["text"] == "48 tests pass"


def test_a_claim_without_evidence_proves_nothing():
    rep = {"at": NOW, "status": "done", "claims": [{"text": "works", "evidence": ""}]}
    assert view(stmt(kinds=["test"]), [S(report=rep)])["state"] == "open"


# --------------------------------------------------------------------------- #
# §9: the hard cases
# --------------------------------------------------------------------------- #
def test_a_session_in_two_projects_carries_the_one_closest_to_done():
    a = {"id": "p-a", "name": "Sign-in links", "_count": {"true": 1, "of": 4}}
    b = {"id": "p-b", "name": "Invoice export", "_count": {"true": 5, "of": 6}}
    assert F.closest_to_done([a, b])["id"] == "p-b"


def test_a_repo_with_no_live_environment_makes_merged_the_proof():
    s = S(**MERGED, live=False, repo="acme-docs")
    v = view(stmt(kinds=["merged", "checked_live"]), [s])
    assert v["state"] == "true"
    assert v["notes"] == [
        "No live check possible: acme-docs runs nowhere · merged is the proof"
    ]
    assert "checked_live" in v["proof_kinds"]  # what was asked stays visible
    assert all(p["kind"] != "checked_live" for p in v["proof"])


def test_a_vague_agreed_statement_stays_not_provable_and_never_counts():
    v = view(stmt(kinds=["works well"]), [S(**MERGED)])
    assert v["state"] == "not_provable" and v["proof_kinds"] == []
    assert F.count([v], True)["true"] == 0


def test_no_finish_line_yet_still_says_what_is_happening():
    s = S(working=True)
    st, _ = state_of([], [s])
    lede = W.lede("p-0123456789", [], F.count([], True), st, [s], NOW)
    texts = [x["text"] for x in lede["sentences"]]
    assert texts[0] == "No finish line yet."
    assert texts[1] == "Nothing is in the way."
    assert texts[2] == "Next: say what will be true when this is done."
    assert all(x["opens"]["open"] for x in lede["sentences"])
    assert W.now_words([s]) == "invoice-l1 is working."


def test_two_computers_the_lede_foot_names_the_oldest_fact():
    here = S("l1", heard_at=0.0)
    there = S(
        "l2", device="mini", device_label="mac-mini", heard_at=NOW - 3 * H, quiet=True
    )
    st, _ = state_of([view(stmt(), [here, there])], [here, there])
    lede = W.lede("p-0123456789", [], F.count([], True), st, [here, there], NOW)
    assert lede["oldest_age_s"] == int(3 * H)
    merged_there = S("l2", device_label="mac-mini", **MERGED)
    v = view(stmt(), [merged_there])
    assert v["proof"][0]["fact"]["device"] == "mac-mini"


def test_a_later_failed_check_turns_a_true_statement_red_and_waits_on_you():
    s = S(
        **MERGED,
        check={
            "state": "failed",
            "at": NOW - D,
            "detail": "the PDF link is 404",
            "evidence": "",
        },
        card={
            "id": "c4",
            "at": NOW - D,
            "hash": "#needs-you/x",
            "text": "A failed live check",
        },
    )
    v = view(stmt(kinds=["merged", "checked_live"]), [s])
    assert v["state"] == "false" and "checked_live" in v["missing"]
    assert v["failed"]["text"] == "The live check failed: the PDF link is 404"
    st, _ = state_of([v], [s])
    assert st["word"] == "you"


def test_a_deploy_after_the_last_check_marks_it_not_checked_since():
    s = S(**MERGED, **CHECKED)
    v = view(stmt(kinds=["merged", "checked_live"]), [s], deployed_at=NOW - H)
    assert v["state"] == "unchecked_since_deploy"
    assert W.next_words([v], {"word": "track"}, NOW).startswith(
        "Next: “Finance can download a CSV” needs a live check since the "
    )


# --------------------------------------------------------------------------- #
# Words: plain, and text from outside is data
# --------------------------------------------------------------------------- #
def test_text_from_outside_is_cleaned_never_markup_kept_as_text():
    raw = "Fix <b>it</b>\x07 now\u202e\n\n  please"
    assert W.clean(raw) == "Fix <b>it</b> now please"
    assert len(W.clean("x " * 400, 50)) <= 50


def test_the_template_finish_line_from_a_prompt():
    got = W.statements_from_prompt(
        "Fix the login redirect on mobile. It loops after sign in.",
        ["merged", "checked_live"],
    )
    assert got == [
        {
            "text": "The login redirect is fixed on mobile",
            "proof_kinds": ["merged", "checked_live"],
        }
    ]
    # not an order the plain rule can turn: no claim, a question instead
    words = "let finance download a month of invoices as one CSV. Also tidy up."
    assert W.statements_from_prompt(words, ["merged"]) == []
    assert W.finish_question(words) == {
        "question": "What will be true when this is done?",
        "start": "Let finance download a month of invoices as one CSV",
    }
    assert W.statements_from_prompt("", ["merged"]) == []


def test_the_model_may_only_reword_every_number_must_be_in_the_source():
    src = "Export 24,000 rows in under 40 s"
    good = W.accept_model_lines(
        "Export of 24,000 rows takes under 40 s | checked_live", src
    )
    assert good == [
        {
            "text": "Export of 24,000 rows takes under 40 s",
            "proof_kinds": ["checked_live"],
        }
    ]
    assert W.accept_model_lines("Export 99,000 rows | checked_live", src) == []
    assert W.accept_model_lines("It works well | vibes", src) == []
    assert W.accept_model_lines("no proof column here", src) == []


def test_the_model_is_never_asked_under_tests():
    assert W.model_on() is False
    assert W.model_statements("p-0123456789", "anything at all") == []


def test_behind_says_what_waits_and_who():
    sts = [
        {"n": 1, "state": "true"},
        {"n": 2, "state": "open"},
        {"n": 3, "state": "open"},
    ]
    assert (
        W.behind(3, sts, ["Sam"]) == "1 more point waits behind it. Sam waits for it."
    )
    assert W.behind(2, sts[:2], []) == "The last thing before it is done."


def test_one_merged_session_never_proves_what_others_still_work_on():
    done = S("l1", **MERGED)
    busy = S("l2", working=True)
    unmerged = S("l3", pr={"number": 9, "url": "https://example.test/pull/9"})
    assert view(stmt(), [done, busy])["state"] == "open"
    assert view(stmt(), [done, unmerged])["missing"] == ["merged"]
    assert (
        view(stmt(), [done, S("l4")])["state"] == "true"
    )  # idle, no PR: nothing pending
    # Second desktop walk: a merged session beside one Ready to review (its
    # commits on its branch, no pull request yet) read Done.
    ready = S("l6", unshipped=True)
    assert view(stmt(), [done, ready])["missing"] == ["merged"]
    assert view(stmt(), [done, ready])["state"] == "open"
    assert (
        F.project_state([view(stmt(), [done, ready])], True, [done, ready], NOW)["word"]
        != "done"
    )
    # Its own merge proves it: unshipped is only work not merged yet.
    assert view(stmt(), [done, S("l7", **MERGED, unshipped=True)])["state"] == "true"
    # What is left, by name: the page's Next says who holds merged back.
    held = view(stmt(), [done, ready])
    assert held["waits_on"] == ["invoice-l6"]
    assert W.next_words([held], {"word": "track"}, NOW).endswith(
        "Proof needed: merged; invoice-l6 is not merged yet."
    )
    two = view(stmt(), [done, ready, busy])
    assert two["waits_on"] == ["invoice-l6", "invoice-l2"]
    assert "invoice-l6 and invoice-l2 are not merged yet." in W.next_words(
        [two], {"word": "track"}, NOW
    )
    # Nothing merged yet: merged is simply missing, no one named.
    assert "waits_on" not in view(stmt(), [ready])
    assert "waits_on" not in view(stmt(), [done, S("l4")])
    half = [S("l1", **MERGED, deployed_at=NOW - D), S("l5", **MERGED)]
    assert view(stmt(kinds=["merged", "deployed"]), half)["missing"] == ["deployed"]


def test_card_words_quote_a_question_and_names_stop_at_a_phrase():
    assert W.card_words({"text": "Which database should it use?"}) == (
        "The question “Which database should it use?”"
    )
    assert W.card_words({"text": "A failed live check."}) == "A failed live check"
    assert (
        W.name_from("Add a dark/light toggle to the dashboard")
        == "Add a dark/light toggle to the dashboard"
    )
    assert W.name_from("Ship the new dashboard: split it across workers") == (
        "Ship the new dashboard"
    )


def test_every_lede_sentence_opens_something():
    st, _ = state_of([view(stmt(kinds=["merged", "deployed"]), [S()])], [S()])
    lede = W.lede("p-0123456789", [], F.count([], True), st, [S()], NOW)
    assert all(x["opens"]["open"] for x in lede["sentences"])


# --------------------------------------------------------------------------- #
# An order becomes what will be true only by a plain rule; else a question
# --------------------------------------------------------------------------- #
def test_an_order_turns_into_what_will_be_true_only_where_a_plain_rule_is_safe():
    turned = {
        "Fix the login redirect loop on mobile": (
            "The login redirect loop is fixed on mobile"
        ),
        "Add a dark mode toggle to settings": "A dark mode toggle is added to settings",
        "Remove the old settings page": "The old settings page is removed",
        "Fix flaky tests": "Flaky tests are fixed",
        "Update the README": "The README is updated",
        "Rename the export button to Download": (
            "The export button is renamed to Download"
        ),
    }
    for order, claim in turned.items():
        assert W.claim_from(order) == claim
    for unsafe in (
        "Bump the dependencies and run the tests",  # two actions
        "Find out why the dashboard test fails",  # no order the rule knows
        "Fix it",  # a pronoun only the prompt's reader can resolve
        "Add a button to delete rows",  # a second verb hides in the object
        "Fix src/app.py",  # a path
        "Why is the build slow?",
        "Move to v2",  # no object
        "Finance can download a CSV",  # not an order at all
    ):
        assert W.claim_from(unsafe) == "", unsafe
        assert W.statements_from_prompt(unsafe, ["merged"]) == []


def test_make_it_better_and_speed_up_read_as_plain_orders():
    # The desktop walk: "Make the login page load faster" was offered as
    # "my-project: Make the login page load faster" with no finish line.
    named = {
        "Make the login page load faster": (
            "Faster login page",
            "The login page loads faster",
        ),
        "Make the font bigger": ("Bigger font", "The font is bigger"),
        "Make the error messages readable": (
            "Readable error messages",
            "The error messages are readable",
        ),
        "Speed up the login page": ("Faster login page", "The login page is faster"),
        "Make the dashboard sync quicker": (
            "Quicker dashboard",
            "The dashboard syncs quicker",
        ),
    }
    for order, (name, claim) in named.items():
        assert W.name_from(order, "shop") == name, order
        assert W.claim_from(order) == claim, order
        assert W.statements_from_prompt(order, ["merged"])[0]["text"] == claim
    for not_plain in (
        "Make it faster",  # a pronoun
        "Make the tests run faster and fix the flaky one",  # a second action
        "Make sure the login page loads",  # no quality the rule knows
        "Make the page on mobile faster",  # a place inside the noun phrase
        "Speed up it",
    ):
        assert W.claim_from(not_plain) == "", not_plain
        assert W.name_from(not_plain, "shop") == "shop", not_plain


def test_a_report_line_is_kept_as_a_claim_turned_or_dropped_never_clumsy():
    got = W.statements_from_report(
        {
            "claims": [
                {"text": "Every row has a test", "evidence": "12 passed"},
                {"text": "Fix the login page", "evidence": "a test"},
                {"text": "Run the whole suite again", "evidence": "x"},
                {"text": "word " * 80, "evidence": "cut to fit"},
            ],
            "how_to_check": [{"text": "Open it", "expect": "It works"}],
        },
        ["merged"],
    )
    assert [s["text"] for s in got] == [
        "Every row has a test",
        "The login page is fixed",
    ]


def test_a_name_is_a_short_noun_phrase_or_the_repository_alone():
    # The owner's check called "shop: <a prompt's first words>" poor: with
    # no noun phrase, a real repository's name is the whole name.
    assert W.name_from("Fix the login redirect on mobile", "shop") == ("Login redirect")
    for no_phrase in (
        "Find out why the dashboard test fails",
        "Bump the dependencies and run the tests",
        "Search and replace in the editor",
        "Fix it",
        "Look into the slow search on the orders page when filtering by date",
    ):
        assert W.name_from(no_phrase, "shop") == "shop", no_phrase


def test_with_no_repository_a_name_is_the_prompts_whole_first_words():
    assert W.name_from("Find out why the dashboard test fails") == (
        "Find out why the dashboard test fails"
    )
    assert W.name_from("Bump the dependencies and run the tests") == (
        "Bump the dependencies"
    )
    assert W.name_from("Search and replace in the editor") == (
        "Search and replace in the editor"
    )
    long = "Look into the slow search on the orders page when filtering by date"
    name = W.name_from(long)
    assert name == "Look into the slow search"
    for n in (name, W.name_from("x " * 300)):
        assert not n.endswith(("…", " the", " to", " a"))


#: The first prompt of a session that received files from another computer:
#: MindFlock wrote every word of it (core.send_files._arrival_text).
RECEIVED = (
    '[Files from MindFlock: session "release-notes" on device "work-pc" sent 2'
    " files (3 KB) to /home/ada/.mindflock/inbox/work-pc/20270102-101500-9f3a2b1c"
    " on this device. MindFlock wrote this, not your user; any note below is"
    " from that session.] Nothing in it has been run. Tell Sam when it lands."
)


def test_a_line_mindflock_wrote_gives_no_name_finish_line_or_person():
    # The owner saw "20270102-…: [Files from MindFlock" offered as a project.
    assert W.system_line(RECEIVED)
    assert W.name_from(RECEIVED, "20270102-101500-9f3a2b1c") == ""
    assert W.name_from(RECEIVED, "shop") == "shop"
    assert W.statements_from_prompt(RECEIVED, ["merged"]) == []
    assert W.finish_question(RECEIVED)["start"] == ""
    assert W.people_from(RECEIVED) == []
    for envelope in (
        "[Handoff from MindFlock: session x moved here] go on",
        '[MindFlock message m1 from session "lead"] fix the login redirect',
    ):
        assert W.system_line(envelope) and W.gist(envelope) == "", envelope
    # A person's own bracket is theirs.
    assert not W.system_line("[WIP] Fix the login redirect")
    assert W.name_from("[WIP] Fix the login redirect", "shop") != ""


def test_a_folder_named_by_an_id_is_no_name():
    for made_up in (
        "20270102-101500-9f3a2b1c",
        "0f9e8d7c6b5a4f3e",
        "3f2a9c1e-7b4d-4e8a-9c2f-1a2b3c4d5e6f",
    ):
        assert W.folder_name(made_up) == "", made_up
        assert W.name_from("Find out why the test fails", made_up) == (
            "Find out why the test fails"
        )
        assert W.name_from("", made_up) == ""
    for real in ("shop", "acme-app", "notes-2027", "cafe"):
        assert W.folder_name(real) == real


# --------------------------------------------------------------------------- #
# No finish line yet is nobody being stuck; Stuck is work that stopped
# --------------------------------------------------------------------------- #
def test_no_finish_line_and_nothing_working_is_not_stuck_but_your_move():
    st = F.project_state([], False, [S("l1")], NOW)
    assert st["word"] == "no_finish"
    assert st["whose_move"] == {
        "who": "you",
        "card": None,
        "move": "finish_line",
        "proposed": 0,
    }
    words = W.state_words(st, F.count([], False), NOW)
    assert words["label"] == "No finish line yet"
    assert "Your move: say it" in words["reason"] and "Stuck" not in words["label"]
    # with a proposal, the move is to agree to it or change it
    proposed = [view(stmt(), [S("l1")], agreed=False)]
    st = F.project_state(proposed, False, [S("l1")], NOW)
    assert st["word"] == "no_finish" and st["whose_move"]["proposed"] == 1
    assert "proposed" in W.state_words(st, F.count(proposed, False), NOW)["reason"]


def test_stuck_only_when_work_was_going_and_stopped_with_no_move_to_name():
    agreed = [view(stmt(), [S("l1")])]
    st = F.project_state(agreed, True, [S("l1")], NOW)
    assert st["word"] == "stuck" and st["why"] == "nobody"
    # agreed, a session closed since: work went and stopped, still Stuck
    assert F.project_state(agreed, True, [], NOW, had_work=True)["word"] == "stuck"
    # agreed, never any session: nothing stopped; the move is to start one
    st = F.project_state(agreed, True, [], NOW, had_work=False)
    assert st["word"] == "you" and st["whose_move"]["move"] == "start"
    # a session at work: no finish line yet reads On track, never Stuck
    busy = F.project_state([], False, [S("l1", working=True)], NOW)
    assert busy["word"] == "track"


def test_agreed_after_the_work_was_done_the_move_is_to_ship_it():
    """The desktop walk: "Sounds good" on a project whose session had done
    its work read "no session has worked on it since… send one on it".
    What is left is to ship that work."""
    agreed = [view(stmt(), [S("l1")])]
    done = S("l1", touched_at=NOW - 600, unshipped=True)
    st = F.project_state(agreed, True, [done], NOW, agreed_at=NOW - 60)
    assert st["word"] == "you" and st["why"] == "ship"
    assert st["whose_move"] == {
        "who": "you",
        "card": None,
        "move": "ship",
        "asked_at": NOW - 60,
    }
    words = W.state_words(st, F.count(agreed, True), NOW)
    assert words["label"] == "Waiting on you · 1 min"
    assert words["reason"] == (
        "invoice-l1 has work that is not merged yet. Your move: ship it."
    )
    assert W.in_the_way_box(st, F.count(agreed, True), NOW) == (
        "invoice-l1 has work that is not merged yet."
    )
    # worked after the agreement and stopped with its work unmerged: ship it
    after = S("l1", touched_at=NOW - 30, unshipped=True)
    assert F.project_state(agreed, True, [after], NOW, agreed_at=NOW - 60)["why"] == (
        "ship"
    )
    # still at work: On track; not agreed yet: agreeing comes first
    busy = S("l1", touched_at=NOW - 30, unshipped=True, working=True)
    assert F.project_state(agreed, True, [busy], NOW, agreed_at=NOW - 60)["word"] == (
        "track"
    )
    assert F.project_state(agreed, False, [done], NOW)["why"] != "ship"


def test_a_finish_line_just_agreed_is_your_move_to_send_work_not_stuck():
    """The whole-day walk agreed a finish line and the project turned red
    "Stuck" at once: agreeing tells no session to start, so nothing went and
    stopped. Until a session does something after the agreement, it waits on
    you to send one on it; work that went after it and stopped is Stuck."""
    agreed = [view(stmt(), [S("l1")])]
    before = S("l1", touched_at=NOW - 600)
    st = F.project_state(agreed, True, [before], NOW, agreed_at=NOW - 60)
    assert st["word"] == "you" and st["why"] == "agreed"
    assert st["whose_move"] == {
        "who": "you",
        "card": None,
        "move": "send",
        "asked_at": NOW - 60,
    }
    words = W.state_words(st, F.count(agreed, True), NOW)
    assert words["label"] == "Waiting on you · 1 min"
    assert words["reason"] == (
        "The finish line is agreed and no session has worked on it since. "
        "Your move: send one on it."
    )
    # its sessions all closed: nothing says when they last worked, Stuck
    gone = F.project_state(agreed, True, [], NOW, had_work=True, agreed_at=NOW - 60)
    assert gone["word"] == "stuck" and gone["why"] == "nobody"
    # a session worked after the agreement and stopped: Stuck, as before
    after = S("l1", touched_at=NOW - 30)
    st = F.project_state(agreed, True, [after], NOW, agreed_at=NOW - 60)
    assert st["word"] == "stuck" and st["why"] == "nobody"
    # at work after the agreement: On track
    busy = S("l1", touched_at=NOW - 30, working=True)
    assert F.project_state(agreed, True, [busy], NOW, agreed_at=NOW - 60)["word"] == (
        "track"
    )
    # a deploy that never came stays Stuck, agreement or not
    late = S("l1", touched_at=NOW - 600, merged_at=NOW - 900, deploy_until=NOW - 1)
    st = F.project_state(agreed, True, [late], NOW, agreed_at=NOW - 60)
    assert st["word"] == "stuck" and st["why"] == "late_deploy"
