"""A session that waits for its agent's sign-in is a Needs you card (judge 8,
finding 1: such a session was missing from Needs you, which said "Nothing
needs you"), and every surface reads the same state for it.

* ``core.agent_block.row_block``: the one reading, published on the row.
* ``core.decisions`` / ``core.decisions_start``: "Sign in to Codex", one
  card per agent and account, Sign in / Close the session, in the group for
  things that stopped; a start that failed for good gets "Try again".
* ``backend.words``: the CLI's and the phone's row state, "Waits for
  sign-in".

No real account, key or login is read: the login probe is a stand-in.
"""

from __future__ import annotations

import json

from backend import words
from backend.web.core import agent_block as AB
from backend.web.core import decisions as D
from backend.web.core import decisions_start as DS
from backend.web.core import needs_you

NOW = 900_000.0
SECRET = "sk-test-NOT-A-REAL-KEY-0000"


def _row(title, **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "codex",
        "program": "codex",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 120,
    }
    base.update(kw)
    return base


SIGNED_OUT = {"name": "codex", "installed": True, "logged_in": False}
SIGNED_IN = {"name": "codex", "installed": True, "logged_in": True}
UNKNOWN = {"name": "codex", "installed": True, "logged_in": None}
MISSING = {"name": "codex", "installed": False, "logged_in": None}


def _probe(info):
    return lambda name: dict(info, name=name)


def _blocked(title, why="signed_out", exited=False, **kw):
    return _row(
        title, agent_block={"name": "codex", "why": why, "exited": exited}, **kw
    )


# --- the one reading --------------------------------------------------------


def test_signed_out_reads_as_a_block_with_the_agent_and_whether_it_quit():
    assert AB.row_block(_row("a"), _probe(SIGNED_OUT)) == {
        "name": "codex",
        "why": "signed_out",
        "exited": False,
    }
    gone = AB.row_block(_row("a", activity="offline"), _probe(SIGNED_OUT))
    assert gone == {"name": "codex", "why": "signed_out", "exited": True}
    # Its first-run screen reads as a question: still the sign-in.
    assert AB.row_block(_row("a", activity="clarify"), _probe(SIGNED_OUT))


def test_never_for_a_signed_in_or_unknowable_login_or_a_working_agent():
    assert AB.row_block(_row("a"), _probe(SIGNED_IN)) is None
    assert AB.row_block(_row("a"), _probe(UNKNOWN)) is None
    assert AB.row_block(_row("a", activity="working"), _probe(SIGNED_OUT)) is None
    assert AB.row_block(_row("a", activity="limit"), _probe(SIGNED_OUT)) is None


def test_never_for_another_computer_a_start_in_flight_or_an_own_account():
    probe = _probe(SIGNED_OUT)
    assert AB.row_block(_row("a", device="rig"), probe) is None
    assert AB.row_block(_row("a", pending=True), probe) is None
    assert AB.row_block(_row("a", status="loading"), probe) is None
    assert AB.row_block(_row("a", profile_effective="work"), probe) is None
    assert AB.row_block(_row("a", held_offline=True), probe) is None


def test_a_sleeping_finished_session_is_left_as_it_is():
    """Decided: Wake in the sidebar, Ready to review in Needs you."""
    row = _row(
        "search-index",
        activity="offline",
        sleeping={"since": NOW - 600, "reason": "memory"},
        ready_to_check={"card": "c1", "since": NOW - 900},
    )
    assert AB.row_block(row, _probe(SIGNED_OUT)) is None


def test_the_cli_saying_its_login_failed_blocks_even_on_an_account():
    row = _row(
        "a",
        profile_effective="work",
        turn_failure={"kind": "auth", "error": "authentication_failed"},
    )
    b = AB.row_block(row, _probe(SIGNED_IN))
    assert b == {
        "name": "codex",
        "why": "signed_out",
        "exited": False,
        "reported": "authentication_failed",
    }


def test_not_installed_is_its_own_block():
    b = AB.row_block(_row("a", activity="offline"), _probe(MISSING))
    assert b == {"name": "codex", "why": "missing", "exited": True}


def test_the_login_reading_is_kept_a_few_seconds_per_agent(monkeypatch):
    calls = []

    class P:
        name = "codex"

    from backend import providers
    from backend.web.core import setup_steps

    monkeypatch.setattr(providers, "get", lambda name: P())
    monkeypatch.setattr(
        setup_steps,
        "provider_login",
        lambda p, default="": calls.append(p.name) or dict(SIGNED_OUT),
    )
    AB.forget()
    try:
        assert AB.login("codex")["logged_in"] is False
        assert AB.login("codex")["logged_in"] is False
        assert calls == ["codex"]
        assert AB.login("") is None and AB.login("generic") is None
    finally:
        AB.forget()


# --- the card ----------------------------------------------------------------


def _cards(rows, waiting=()):
    return D.build(rows, list(waiting), now=NOW)


def test_a_session_that_waits_for_sign_in_is_one_card_in_the_stopped_group():
    cards = _cards([_blocked("write-tests-list")])
    assert len(cards) == 1
    c = cards[0]
    assert c["kind"] == "sign_in"
    assert c["band"] == "trouble"
    assert c["headline"] == "Sign in to Codex"
    assert c["session"]["title"] == "write-tests-list"
    assert c["look_at"]["text"] == "write-tests-list waits for it"
    assert c["yes"]["label"] == "Sign in"
    assert c["no"]["label"] == "Close the session"
    assert c["no"]["note_required"] is False
    # Sign in opens the session (its terminal shows the agent's sign-in);
    # Close closes it through the endpoint the sidebar uses.
    assert c["_acts"]["yes"] == [D._open("write-tests-list")]
    assert c["_acts"]["no"][0]["path"] == "/api/instances/write-tests-list/close"
    assert c["sessions"] == ["write-tests-list"]
    assert needs_you.short_of(c) == "Waits for sign-in"


def test_nothing_needs_you_never_shows_while_a_session_waits_for_sign_in():
    """The judge's exact case: two sessions working on Claude, one on Codex
    stopped at its sign-in. Needs you counted nothing."""
    rows = [
        _row("small-web-page", provider="claude", program="claude"),
        _row("add-dark-mode", provider="claude", program="claude"),
        _blocked("write-tests-list"),
    ]
    cards = _cards(rows)
    summary = D.summary(cards)
    assert summary["count"] == 1
    assert summary["counts"]["trouble"] == 1
    assert words.count_line(words.groups_of_bands(summary["counts"])) != (
        "Nothing needs you"
    )
    # The CLI's and the phone's own count from the rows says the same.
    line = words.count_line(words.groups_of_rows(rows))
    assert line != "Nothing needs you"
    assert line == "1 needs you: 1 stopped"


def test_several_sessions_on_the_same_agent_and_account_make_one_card():
    rows = [
        _blocked("b", activity_since=NOW - 60),
        _blocked("a", activity_since=NOW - 600, exited=True),
        _blocked("c", activity_since=NOW - 30),
    ]
    cards = _cards(rows)
    assert [c["kind"] for c in cards] == ["sign_in"]
    c = cards[0]
    assert c["session"]["title"] == "a"  # the oldest
    assert c["sessions"] == ["a", "b", "c"]
    assert c["look_at"]["text"] == "a, b and c wait for it"
    assert c["no"]["label"] == "Close the sessions"
    assert [x["path"] for x in c["_acts"]["no"]] == [
        "/api/instances/a/close",
        "/api/instances/b/close",
        "/api/instances/c/close",
    ]
    # One quit at launch: Sign in opens the sign-in window, then starts it.
    assert c["exited"] is True
    assert "starts again" in c["yes"]["effect"]


def test_another_account_or_agent_is_a_card_of_its_own():
    rows = [
        _blocked("a"),
        _row(
            "b",
            profile_effective="work",
            agent_block={"name": "codex", "why": "signed_out", "exited": False},
        ),
        _row(
            "c",
            provider="claude",
            program="claude",
            agent_block={"name": "claude", "why": "signed_out", "exited": False},
        ),
    ]
    cards = _cards(rows)
    assert sorted(c["headline"] for c in cards) == [
        "Sign in to Claude Code",
        "Sign in to Codex",
        "Sign in to Codex",
    ]
    assert len({c["id"] for c in cards}) == 3


def test_its_sign_in_screen_read_as_a_question_is_not_a_second_card():
    row = _blocked(
        "write-tests-list",
        activity="clarify",
        asking={"kind": "dialog", "dialog": {"question": "Choose how to sign in"}},
    )
    waiting = [
        {
            "kind": "prompt",
            "title": "write-tests-list",
            "since": NOW - 30,
            "key": "prompt::write-tests-list",
        }
    ]
    cards = _cards([row], waiting)
    assert [c["kind"] for c in cards] == ["sign_in"]


def test_an_agent_that_quit_at_its_sign_in_is_not_agent_closed():
    cards = _cards([_blocked("a", activity="offline", exited=True)])
    assert [c["kind"] for c in cards] == ["sign_in"]


def test_the_card_goes_by_itself_once_the_session_runs():
    assert _cards([_blocked("a")])
    assert _cards([_row("a", agent_block=None)]) == []
    assert _cards([_row("a", agent_block=None, activity="working")]) == []


def test_a_row_without_the_reading_blocks_nothing():
    """Only the published row decides: a row from an older server (or a
    test) is never probed here, so no machine's own login leaks in."""
    assert _cards([_row("a")]) == []


def test_no_key_token_or_login_output_reaches_the_card():
    row = _row(
        "a",
        turn_failure={
            "kind": "auth",
            "error": "authentication_failed",
            "message": "Invalid API key " + SECRET,
        },
        agent_block={
            "name": "codex",
            "why": "signed_out",
            "exited": False,
            "reported": "authentication_failed",
        },
    )
    cards = _cards([row])
    assert len(cards) == 1
    text = json.dumps(D.public(cards[0]))
    assert SECRET not in text
    assert "API key" not in text
    assert "Codex said its login failed" in cards[0]["look_at"]["text"]


def test_its_keys_glyph_and_push_are_decided():
    from backend.web.addons import notify_app
    from backend.web.core import card_answer

    for kind in ("sign_in", "couldnt_start"):
        assert kind in D.YES_KEYS and kind in D.GLYPHS and kind in D.OWN_ASKS
        assert kind in card_answer.RELAY_KIND
        assert kind in notify_app.RULE_OF
    # Close is one plain answer: the card goes to a phone like any other.
    card = _cards([_blocked("a")])[0]
    assert card_answer.relay_kind(card) == "k-account"
    assert card_answer.plain_op(card, "no") == "no"
    assert card_answer.plain_op(card, "yes") is None  # it opens the session


# --- a start that failed for good -------------------------------------------


def test_an_agent_that_is_not_installed_gets_try_again():
    rows = [
        _blocked("a", why="missing", activity="offline", exited=True),
        _blocked("b", why="missing", activity="offline", exited=True),
    ]
    cards = _cards(rows)
    assert len(cards) == 1
    c = cards[0]
    assert c["kind"] == "couldnt_start" and c["band"] == "trouble"
    assert c["headline"].startswith("Codex isn't installed on this computer")
    assert c["yes"]["label"] == "Try again"
    assert [x["path"] for x in c["_acts"]["yes"]] == [
        "/api/instances/a/revive-send",
        "/api/instances/b/revive-send",
    ]
    assert c["no"]["label"] == "Leave it"


def test_a_start_the_guard_gave_up_on_gets_try_again_with_its_reason():
    row = _row(
        "a",
        activity="offline",
        agent_start={
            "state": "gave_up",
            "text": "Couldn't start: Windows drive not answering.",
            "detail": "A file the agent reads at start couldn't be read.",
            "cause": "io_error",
        },
    )
    cards = _cards([row])
    assert [c["kind"] for c in cards] == ["couldnt_start"]
    c = cards[0]
    assert c["headline"] == "Its agent couldn't start: Windows drive not answering"
    assert c["yes"]["label"] == "Try again"
    assert c["_acts"]["yes"] == [D._send("a", "")]


def test_no_card_for_a_start_that_is_only_queued_retrying_or_loading():
    rows = [
        _row("q", waiting_for_memory={"why": "queue", "position": 2}),
        _row("r", agent_start={"state": "retrying", "text": "Couldn't start: x."}),
        _row("l", status="loading"),
        _row("p", pending=True),
    ]
    kinds = [c["kind"] for c in _cards(rows)]
    assert "couldnt_start" not in kinds and "sign_in" not in kinds


# --- the row's words: CLI and phone ------------------------------------------


def test_the_cli_and_phone_word_is_waits_for_sign_in():
    rs = words.row_status(_blocked("a"))
    assert rs == {"state": "waiting", "needs_you": True, "line": "Waits for sign-in"}
    rs = words.row_status(_blocked("a", why="missing", activity="offline"))
    assert rs == {
        "state": "failed",
        "needs_you": True,
        "line": "Failed: codex isn't installed",
    }
    assert words.wait_word("signin") == "Waits for sign-in"


def test_names_line_says_who_waits():
    assert DS.names_line(["a"], "waits", "wait") == "a waits"
    assert DS.names_line(["a", "b"], "waits", "wait") == "a and b wait"
    six = ["a", "b", "c", "d", "e", "f"]
    assert DS.names_line(six, "waits", "wait") == "a, b, c, d and 2 more wait"
