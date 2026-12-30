"""A card answered from a phone notification (T-153): core/card_answer.py and
``POST /api/mobile/cards/answer`` (routes/phone_app.py).

The answer goes through the very code ``POST /api/decisions/{id}/{op}``
runs (routes/decisions.py ``carry_out``): every card step here is a spy, so
nothing answers, closes or changes a session. The phone signs in through the
real gate with its own credential (the phone store and the peer identity
point at ``tmp_path``: the fixtures of test_mobile_pair).
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from backend.web.core import card_answer as CA
from backend.web.core import decision_kinds as K
from backend.web.core import decisions as D
from backend.web.core import needs_you
from backend.web.core import phone_gate as pg
from backend.web.routes import decisions as R
from backend.web.server import app
from tests.unit.test_decisions import DIALOG, NOW, _review, _row, _seven
from tests.unit.test_mobile_pair import (  # noqa: F401 — fixtures and helpers
    BROWSER,
    OWNER,
    _owner,
    _pair_app,
    _qr,
    _ticket_of,
    gate,
    store,
)
from tests.unit.test_phone_gate import _answer_only_phone, _typing_phone

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/mobile/cards/answer"


def _one(cards, kind):
    got = [c for c in cards if c["kind"] == kind]
    assert len(got) == 1, [c["kind"] for c in cards]
    return got[0]


# --------------------------------------------------------------------------- #
# The kinds: every card kind is pushed as a relay kind, or listed as not
# --------------------------------------------------------------------------- #
def _every_card_kind() -> set:
    """Every card kind a builder makes: the kinds core.decisions'
    ``_card`` builds (``YES_KEYS``, which test_yes_keys pins to the builders),
    and every kind made outside it with ``_card_id(<KIND>, …)`` anywhere in
    the backend (the cards ``decisions()`` takes in)."""
    kinds = set(D.YES_KEYS)
    for path in (ROOT / "backend").rglob("*.py"):
        src = path.read_text(encoding="utf-8", errors="replace")
        for name in re.findall(r"_card_id\(\s*([A-Z_]+)\s*,", src):
            m = re.search(r'^%s = "([a-z_]+)"$' % name, src, re.M)
            assert m, "%s: %s is not a module constant" % (path, name)
            kinds.add(m.group(1))
        kinds |= set(re.findall(r'_card_id\(\s*"([a-z_]+)"\s*,', src))
    kinds.discard("kind")  # core.decisions' own _card passes its argument
    return kinds


def test_every_card_kind_is_pushed_or_listed_as_not_pushed():
    """A new kind fails here until someone decides how it is pushed."""
    kinds = _every_card_kind()
    assert {"device_takes", "memory_move", "share_history", "account_switch"} <= kinds
    assert len(kinds) >= 29, kinds
    assert set(CA.RELAY_KIND) & set(CA.NOT_PUSHED) == set()
    undecided = kinds - set(CA.RELAY_KIND) - set(CA.NOT_PUSHED)
    assert undecided == set(), "push it (RELAY_KIND) or say why not (NOT_PUSHED)"
    # And the tables name no kind nobody makes.
    assert set(CA.RELAY_KIND) | set(CA.NOT_PUSHED) == kinds
    assert all(len(why) > 20 for why in CA.NOT_PUSHED.values())


def test_the_relay_kinds_are_the_contracts():
    """relay/CONTRACT.md §4.3: the relay refuses any other kind."""
    text = (ROOT / "relay/CONTRACT.md").read_text()
    sec = text[text.index("### 4.3") : text.index("### 4.4")]
    listed = list(dict.fromkeys(re.findall(r"`(k-[a-z]+)`", sec)))
    assert tuple(listed) == CA.RELAY_KINDS + CA.OPEN_ONLY_KINDS
    assert set(CA.RELAY_KIND.values()) <= set(CA.RELAY_KINDS + CA.OPEN_ONLY_KINDS)
    assert not set(CA.RELAY_KINDS) & set(CA.OPEN_ONLY_KINDS)


def test_a_new_kind_nobody_decided_is_not_pushed():
    card = {"id": "x-1", "kind": "brand_new", "yes": {"op": "yes"}}
    card["_acts"] = {"yes": [{"method": "POST", "path": "/x"}]}
    assert CA.relay_kind(card) is None


def test_the_cards_go_out_as_their_kinds():
    cards = _seven()
    want = {
        "permission": "k-permission",
        "question": "k-question",
        "review": "k-review",
        "failed_stop": "k-failed",
        "agent_closed": "k-failed",
        "scheduled_failure": "k-failed",
        "approval": None,  # NOT_PUSHED
    }
    assert {c["kind"]: CA.relay_kind(c) for c in cards} == want


def test_a_choice_or_an_unreadable_ask_is_never_pushed():
    select = dict(DIALOG, kind="select", parsed=True)
    rows = [
        _row(
            "pick", activity="clarify", asking={"ts": NOW, "seq": 1, "dialog": select}
        ),
        _row(
            "odd",
            activity="clarify",
            asking={"ts": NOW, "seq": 2, "dialog": dict(DIALOG, parsed=False)},
        ),
    ]
    waiting = [{"kind": "prompt", "title": t, "since": NOW} for t in ("pick", "odd")]
    cards = D.build(rows, waiting, now=NOW)
    choice, unread = _one(cards, "choice"), _one(cards, "permission")
    assert unread.get("unreadable") and unread["yes"] is None
    assert CA.relay_kind(choice) is None and CA.relay_kind(unread) is None


def test_a_yes_that_only_opens_something_is_not_a_plain_answer():
    card = {
        "id": "x-1",
        "kind": "permission",
        "yes": {"op": "open"},
        "no": {"op": "no"},
        "_acts": {
            "open": [{"method": "OPEN", "path": "t"}],
            "no": [{"method": "POST", "path": "/x"}],
        },
    }
    assert CA.plain_op(card, "yes") is None and CA.plain_op(card, "no") == "no"
    assert CA.relay_kind(card) == "k-permission"  # its No is plain
    card["no"] = {"op": "view"}
    card["_acts"]["view"] = [{"method": "VIEW", "path": "map"}]
    assert CA.relay_kind(card) is None


# --------------------------------------------------------------------------- #
# The id: an answer lands only on the question the person saw
# --------------------------------------------------------------------------- #
def _permission(seq, ts):
    row = _row(
        "api-auth",
        activity="clarify",
        asking={"kind": "dialog", "ts": ts, "seq": seq, "dialog": DIALOG},
    )
    w = {"kind": "prompt", "title": "api-auth", "since": ts}
    return _one(D.build([row], [w], now=NOW), "permission")


def test_a_new_question_in_the_same_session_has_another_id():
    first, second = _permission(4, NOW - 60), _permission(5, NOW - 5)
    assert first["id"] != second["id"]
    assert CA.answer_id(first) != CA.answer_id(second)
    assert CA.card_id_of(CA.answer_id(first)) == first["id"]
    # The same question built again: the same id.
    assert CA.answer_id(_permission(4, NOW - 60)) == CA.answer_id(first)


def _stop(since):
    w = {
        "kind": "flight_you",
        "title": "docs-refresh",
        "since": since,
        "text": "Look over the new guide",
        "flight": {"id": "f2", "step": "s1", "kind": "look"},
    }
    return _one(D.build([_row("docs-refresh")], [w], now=NOW), "stop")


def test_a_stop_that_parks_on_you_again_keeps_its_card_id_but_not_its_answer_id():
    """Found while checking the ids: a route stop's card id is
    ``stop:<flight>:<step>``, so the stop parked again after a fix is a new
    question under the same card id. The phone's id tells them apart."""
    before, again = _stop(NOW - 900), _stop(NOW - 10)
    assert before["id"] == again["id"]
    assert CA.answer_id(before) != CA.answer_id(again)


def test_a_ready_for_pr_pushed_again_is_another_question():
    def card(since, report):
        row = _row(
            "csv-export",
            stage="pushed",
            activity_since=since,
            last_report={"summary": report},
        )
        return _one(D.build([row], [], now=NOW), "ready_for_pr")

    a, b = card(NOW - 900, "Adds CSV export"), card(NOW - 10, "Fixes the totals")
    assert a["id"] == b["id"]  # pr:<title>@<branch>
    assert CA.answer_id(a) != CA.answer_id(b)


def test_a_review_whose_yes_now_ships_is_another_question():
    """Same review, same card id; Fast-track changed so Yes now opens a PR:
    the phone's Yes ("mark it reviewed") must not do that."""

    def card(depth):
        return _one(
            D.build(
                [_row("csv-export")],
                [],
                now=NOW,
                reviews=[_review()],
                autopilot={"csv-export": {"depth": depth, "base": "main"}},
            ),
            "review",
        )

    quiet, ships = card(""), card("pr")
    assert quiet["id"] == ships["id"]
    assert quiet["yes"]["effect"] != ships["yes"]["effect"]
    assert CA.answer_id(quiet) != CA.answer_id(ships)


def test_the_word_set_does_not_change_the_answer_id():
    plain = D.build(
        [_row("csv-export")], [], now=NOW, reviews=[_review()], words="plain"
    )
    casual = D.build(
        [_row("csv-export")], [], now=NOW, reviews=[_review()], words="casual"
    )
    assert plain[0]["yes"]["label"] != casual[0]["yes"]["label"]
    assert CA.answer_id(plain[0]) == CA.answer_id(casual[0])


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #
@pytest.fixture
def seven(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "home"))
    cards = _seven()
    monkeypatch.setattr(D, "decisions", lambda session="", **kw: cards)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    monkeypatch.setattr(D, "dismiss", lambda cid, now=None: None)
    return cards


@pytest.fixture
def steps(monkeypatch):
    """Every card step, spied: (method, path, body); nothing reaches a session."""
    seen = []
    status = {}

    async def spy(request, method, path, body):
        seen.append((method, path, body))
        return status.get(path, 200), {"ok": True, "detail": "Done: " + path}

    monkeypatch.setattr(R, "_call", spy)
    return seen, status


def _ask(client, card, answer, note=None, kind=None):
    body = {
        "id": CA.answer_id(card),
        "kind": kind or CA.relay_kind(card),
        "answer": answer,
    }
    if note is not None:
        body["note"] = note
    return client.post(URL, json=body, headers=BROWSER)


def _shown_yes(card) -> dict:
    """What a pressed Yes on a check card says it was shown to do."""
    return {
        "far": card["review"]["far"],
        "words": {k: card["yes"][k] for k in ("label", "effect")},
    }


def test_yes_from_the_phone_does_what_the_desktops_yes_does(gate, seven, steps):
    seen, _ = steps
    review = _one(seven, "review")
    desk = _owner().post(
        "/api/decisions/%s/yes" % review["id"],
        json=_shown_yes(review),
        headers=BROWSER,
    )
    assert desk.status_code == 200, desk.text
    by_desk = list(seen)
    seen.clear()
    R._ANSWERED.clear()  # the same card again, as if it came back
    phone, _ = _typing_phone(_owner())
    r = _ask(phone, review, "yes")
    assert r.status_code == 200, r.text
    assert r.json() == {
        "ok": True,
        "outcome": "Done: /api/todo/review/c_csv/verdict",
    }
    assert (
        seen
        == by_desk
        == [
            (
                "POST",
                "/api/todo/review/c_csv/verdict",
                {"verdict": "looks_good", **_shown_yes(review)},
            )
        ]
    )
    said = needs_you.answers()[0]
    assert said["source"] == "phone" and said["card"] == review["id"]
    assert said["kind"] == "review"


def test_a_yes_goes_only_as_far_as_the_notification_said(gate, seven, steps):
    """ "Looks good" is set to go further (core.carry) after the push went out:
    the old notification's Yes does nothing; the new card's goes that far."""
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    review = _one(seven, "review")
    old = {"id": CA.answer_id(review), "kind": "k-review", "answer": "yes"}
    review["review"]["far"] = "merge"
    r = phone.post(URL, json=old, headers=BROWSER)
    assert r.status_code == 404 and r.json()["code"] == "gone" and not seen
    assert _ask(phone, review, "yes").status_code == 200
    assert seen[0][2]["far"] == "merge"


def test_the_outcome_is_the_effect_when_the_step_says_nothing(gate, seven, monkeypatch):
    async def quiet(request, method, path, body):
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", quiet)
    phone, _ = _typing_phone(_owner())
    perm = _one(seven, "permission")
    r = _ask(phone, perm, "yes")
    assert r.json() == {"ok": True, "outcome": perm["yes"]["effect"]}


def test_a_no_that_sends_work_back_needs_a_note(gate, seven, steps):
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    review = _one(seven, "review")
    for note in (None, "", "   "):
        r = _ask(phone, review, "no", note=note)
        assert r.status_code == 400 and r.json()["code"] == "note_required", note
    assert seen == []
    r = _ask(phone, review, "no", note="x" * 5000)
    assert r.status_code == 200, r.text
    assert seen == [
        (
            "POST",
            "/api/todo/review/c_csv/verdict",
            {"verdict": "send_back", "note": "x" * R.NOTE_MAX},
        )
    ]


def test_mindflocks_own_no_needs_no_note(gate, seven, steps):
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    r = _ask(phone, _one(seven, "scheduled_failure"), "no")
    assert r.status_code == 200, r.text
    assert seen == [("POST", "/api/unattended/u1/dismiss", {})]


def test_a_card_that_is_gone_or_asks_something_else_does_nothing(
    gate, seven, steps, monkeypatch
):
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    perm = _one(seven, "permission")
    for aid in (
        "permission-000000000000.00000000",  # no such card
        perm["id"],  # the card's id without what it showed
        perm["id"] + ".00000000",  # what it showed is not this
    ):
        r = phone.post(
            URL,
            json={"id": aid, "kind": "k-permission", "answer": "yes"},
            headers=BROWSER,
        )
        assert r.status_code == 404 and r.json()["code"] == "gone", aid
    # The route stop parked again: the old notification's answer is gone.
    before, again = _stop(NOW - 900), _stop(NOW - 10)
    monkeypatch.setattr(D, "decisions", lambda session="", **kw: [again])
    r = _ask(phone, before, "yes")
    assert r.status_code == 404 and r.json()["code"] == "gone"
    assert seen == []
    assert _ask(phone, again, "yes").status_code == 200


def test_the_kind_must_be_the_cards(gate, seven, steps):
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    r = _ask(phone, _one(seven, "review"), "yes", kind="k-stop")
    assert r.status_code == 409 and r.json()["code"] == "kind"
    r = _ask(phone, _one(seven, "approval"), "yes", kind="k-review")
    assert r.status_code == 409 and r.json()["code"] == "kind"  # never pushed
    assert seen == []


def test_a_choice_or_an_open_card_is_refused_plainly(gate, steps, monkeypatch):
    seen, _ = steps
    select = dict(DIALOG, kind="select", parsed=True)
    rows = [
        _row(
            "pick", activity="clarify", asking={"ts": NOW, "seq": 1, "dialog": select}
        ),
        _row(
            "odd",
            activity="clarify",
            asking={"ts": NOW, "seq": 2, "dialog": dict(DIALOG, parsed=False)},
        ),
    ]
    waiting = [{"kind": "prompt", "title": t, "since": NOW} for t in ("pick", "odd")]
    cards = D.build(rows, waiting, now=NOW)
    monkeypatch.setattr(D, "decisions", lambda session="", **kw: cards)
    phone, _ = _typing_phone(_owner())
    for card in cards:
        for answer in ("yes", "no"):
            r = _ask(phone, card, answer, kind="k-question")
            assert r.status_code == 400, (card["kind"], answer, r.text)
            assert r.json() == {"error": CA.NOT_PLAIN, "code": "not_plain"}
    assert seen == []


def test_an_answer_only_phone_may_do_only_what_the_gate_allows(
    gate, steps, monkeypatch
):
    seen, _ = steps
    row = _row(
        "api-auth",
        setup={
            "state": "approval",
            "approval": {"id": "r1", "hash": "h1", "kind": "setup", "text": "make"},
        },
    )
    req = {
        "id": "r1",
        "repo": "acme/api",
        "kind": "setup",
        "hash": "h" * 64,
        "text": "make",
        "first_seen": NOW - 60,
        "sessions": ["api-auth"],
        "session": "api-auth",
        "why": "",
        "folder": "",
        "program": "",
        "whose": "",
        "routes": [],
    }
    setup = K.trust_card(D._Ctx({"api-auth": row}, {}, {}, "friendly", NOW), req)
    review = _one(_seven(), "review")
    monkeypatch.setattr(D, "decisions", lambda session="", **kw: [setup, review])
    monkeypatch.setattr(D, "poke", lambda: None)
    phone, _ = _answer_only_phone(_owner())
    # Approving held-back code: never from a notification's answer, on any
    # phone (it is approved where its exact text is read first).
    r = _ask(phone, setup, "yes")
    assert r.status_code == 400 and r.json()["code"] == "not_plain"
    # Words to the agent: not from such a phone.
    r = _ask(phone, review, "no", note="do it my way")
    assert r.status_code == 403 and r.json()["code"] == "answer_only"
    assert seen == []
    # Its No goes with the fixed note, never the phone's words.
    r = _ask(phone, review, "no")
    assert r.status_code == 200, r.text
    assert seen == [
        (
            "POST",
            "/api/todo/review/c_csv/verdict",
            {
                "verdict": "send_back",
                "note": "Declined from an answer-only iPhone, no note.",
            },
        )
    ]


def test_only_a_paired_phone_may_answer(gate, seven, steps):
    seen, _ = steps
    review = _one(seven, "review")
    body = {"id": CA.answer_id(review), "kind": "k-review", "answer": "yes"}
    owner = _owner()
    r = owner.post(URL, json=body, headers=BROWSER)  # the owner's cookie
    assert r.status_code == 403 and r.json()["code"] == "not_a_phone"
    r = TestClient(app).post(  # an agent's bearer (the owner's token)
        URL, json=body, headers={"authorization": "Bearer " + OWNER}
    )
    assert r.status_code == 403 and r.json()["code"] == "not_a_phone"
    r = TestClient(app).post(URL, json=body)  # nobody
    assert r.status_code in (401, 403)
    assert seen == []


def test_a_guest_or_a_cards_own_step_is_not_a_phone():
    from backend.web.routes import phone_app as P

    def req(**state_and_scope):
        scope = {"type": "http", "method": "POST", "path": URL, "headers": []}
        state = {"phone": "p1"}
        state.update(state_and_scope.pop("state", {}))
        scope.update(state_and_scope, state=state)
        return Request(scope)

    assert P._refuse_non_phone(req()) is None
    for r in (
        req(state={"phone": ""}),
        req(state={"guest": {"id": "g1"}}),
        req(**{pg.CARD_STEP_SCOPE_KEY: True}),
    ):
        refused = P._refuse_non_phone(r)
        assert refused is not None and refused.status_code == 403


def test_a_bad_body_is_refused_before_anything(gate, seven, steps):
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    review = _one(seven, "review")
    good = {"id": CA.answer_id(review), "kind": "k-review", "answer": "yes"}
    for bad in (
        [],
        dict(good, id=""),
        dict(good, id=5),
        dict(good, kind="review"),
        dict(good, kind="clear"),
        dict(good, kind="k-finish"),  # pushed, but it only opens
        dict(good, answer="maybe"),
        dict(good, answer="pick_1"),
    ):
        r = phone.post(URL, json=bad, headers=BROWSER)
        assert r.status_code == 400 and r.json()["code"] == "bad_request", bad
    r = phone.post(URL, json=dict(good, answer="no", note=7), headers=BROWSER)
    assert r.status_code == 400
    assert seen == []


# --------------------------------------------------------------------------- #
# Two answers at once act once
# --------------------------------------------------------------------------- #
def _request(phone="p1"):
    state = {"phone": phone} if phone else {}
    return Request(
        {"type": "http", "method": "POST", "path": URL, "headers": [], "state": state}
    )


def test_two_answers_at_once_act_once(seven, monkeypatch):
    review = _one(seven, "review")
    ran = []
    release = None

    async def slow(request, method, path, body):
        ran.append(body)
        await release.wait()
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", slow)

    async def both(second):
        nonlocal release
        release = asyncio.Event()
        first = asyncio.ensure_future(
            CA.answer(_request(), CA.answer_id(review), "k-review", "yes")
        )
        await asyncio.sleep(0.05)  # the first is under way
        other = asyncio.ensure_future(second())
        # The second must not wait on the first: it is turned away at once.
        await asyncio.wait({other}, timeout=1.0)
        release.set()
        return await first, await other

    # A double tap on the phone.
    one, two = asyncio.run(
        both(lambda: CA.answer(_request(), CA.answer_id(review), "k-review", "yes"))
    )
    assert one[0] == 200 and two[0] == 404 and two[1]["code"] == "gone"
    assert len(ran) == 1
    # The phone's Yes and the desktop's No at the same moment.
    R._ANSWERED.clear()
    ran.clear()
    one, two = asyncio.run(
        both(
            lambda: R.carry_out(
                _request(phone=""), review["id"], "no", {"note": "Not this"}
            )
        )
    )
    assert one[0] == 200 and two[0] == 404 and two[1]["code"] == "gone"
    assert ran == [{"verdict": "looks_good", **_shown_yes(review)}]


def test_an_answered_question_is_held_off_while_the_list_catches_up(
    gate, seven, steps, monkeypatch
):
    """The list is rebuilt from the sessions' state, a few seconds behind: a
    second answer to the question just answered is gone, on either route."""
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    review = _one(seven, "review")
    assert _ask(phone, review, "yes").status_code == 200
    r = _owner().post("/api/decisions/%s/yes" % review["id"], json={}, headers=BROWSER)
    assert r.status_code == 404 and r.json()["code"] == "gone"
    assert _ask(phone, review, "yes").status_code == 404
    assert len(seen) == 1
    # A failed answer holds nothing off; an extra (not an answer) neither.
    perm = _one(seven, "permission")
    _seen, status = steps
    status["/api/instances/api-auth/answer"] = 409
    assert _ask(phone, perm, "yes").status_code == 409
    del status["/api/instances/api-auth/answer"]
    assert _ask(phone, perm, "yes").status_code == 200
    # Once the hold is over, the same card (still on this fake list) answers.
    monkeypatch.setattr(R, "ANSWERED_HOLD_S", 0.0)
    assert _ask(phone, review, "yes").status_code == 200


def test_a_card_that_left_the_list_and_came_back_answers_at_once(
    gate, seven, steps, monkeypatch
):
    """Looks good, then Undo: the card leaves the list and comes back as it
    was. Answering it again is a new answer, not a double tap."""
    seen, _ = steps
    phone, _ = _typing_phone(_owner())
    review = _one(seven, "review")
    assert _ask(phone, review, "yes").status_code == 200
    assert _ask(phone, review, "yes").status_code == 404  # still listed: held
    with monkeypatch.context() as m:
        rest = [c for c in seven if c["id"] != review["id"]]
        m.setattr(R._decisions, "decisions", lambda *a, **kw: rest)
        assert _owner().get("/api/decisions").status_code == 200
    assert _ask(phone, review, "yes").status_code == 200
    assert len(seen) == 2


def test_the_finish_line_is_pushed_but_only_opens():
    """The lead's ruling: agreeing what "done" means deserves the page. The
    card goes out as k-finish with no Yes and no No, and no answer is taken
    under that kind."""
    from backend.web.addons import notify_app as NA

    card = {
        "id": "fl-1",
        "kind": "finish_line",
        "headline": "Is this the finish line for Checkout v2?",
        "yes": {"op": "yes", "label": "Sounds good"},
        "no": {"op": "no", "label": "Change it"},
        "_acts": {
            "yes": [{"method": "POST", "path": "/x"}],
            "no": [{"method": "POST", "path": "/y"}],
        },
    }
    assert CA.relay_kind(card) == "k-finish"
    assert CA.plain_op(card, "yes") is None and CA.plain_op(card, "no") is None
    note = NA.note_card(card, answer_only=False, computer="desk")
    assert "yes" not in note and "no" not in note
    assert note["headline"] == card["headline"]
    assert "k-finish" not in CA.RELAY_KINDS
