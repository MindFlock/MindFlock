"""A card answered from a phone notification (T-153), and which cards are pushed.

Two things live here, once:

* :func:`relay_kind`: the relay's card kind for a decision card
  (``relay/CONTRACT.md`` §4.3: ``k-permission`` … ``k-move``), or None when the
  card is never pushed. The push sender reads it; so does the answer route,
  which refuses an answer whose kind is not the card's. Every card kind that
  exists is either in :data:`RELAY_KIND` or in :data:`NOT_PUSHED`, with why;
  ``tests/unit/test_card_answer.py`` fails on a kind in neither.
* :func:`answer`: ``(answer id, relay kind, yes|no, note)`` → the very action
  the desktop's own Yes or No takes. It goes through
  ``routes/decisions.py``'s :func:`carry_out` (the body of
  ``POST /api/decisions/{id}/{op}``): the same steps, the same answer-only
  rules, the same note rule, the same act-once guard, written down in Your
  answers with source ``phone``.

**An answer lands only on the question the person saw.** A card's id is a
hash of what the ask is (core.decisions ``_card_id``), and most kinds put the
moment it was asked in that key, but some keep one id for the next question
on the same thing (a route stop that parks on you again after a fix,
``stop:<flight>:<step>``; a route paused at the same halt point; a pushed
branch that is ready for a PR again, ``pr:<title>@<branch>``). So the id a phone holds is
:func:`answer_id`: the card's id, a dot, and 8 hex of what the person was
shown (when it was asked, but for :data:`SINCE_IS_ACTIVITY`; its headline,
but for :data:`WORDS_COUNT`;
what Yes and No do). A new question,
or a Yes that now does something else, changes it, and the answer is 404
``gone``: nothing is done. The part before the dot is the card's own id (the
Needs you deep link, ``#needs-you/<card id>``).

``gone`` is said only when the card list is complete: a card absent from a
list that could not read all its sources (``decisions.decisions``' gaps, a
server just started) is answered 503 ``busy``, nothing done, try again.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import Request

__all__ = [
    "NOT_PUSHED",
    "OPEN_ONLY_KINDS",
    "RELAY_KIND",
    "RELAY_KINDS",
    "answer",
    "answer_id",
    "card_id_of",
    "plain_op",
    "relay_kind",
]

#: The relay's card kinds a notification can answer (relay/CONTRACT.md
#: §4.3), each one notification category on the phone. ``clear`` is a
#: background push, not a card.
RELAY_KINDS = (
    "k-permission",
    "k-question",
    "k-review",
    "k-paused",
    "k-stop",
    "k-failed",
    "k-plan",
    "k-ship",
    "k-followup",
    "k-account",
    "k-move",
)

#: Relay kinds that are pushed but never answered from the notification: the
#: note shows what the card asks and opens it (no Yes, no No), and
#: ``POST /api/mobile/cards/answer`` refuses them. Agreeing what "done" means
#: for a project deserves its page.
OPEN_ONLY_KINDS = ("k-finish",)

#: Card kind → the relay kind its push goes out as. The note carries the
#: card's own button words, so the kind only groups like with like (and is
#: the card's glyph where the glyph is a relay kind, core.decisions GLYPHS).
RELAY_KIND: Dict[str, str] = {
    # Waiting on you: an agent is stopped until you answer.
    "permission": "k-permission",
    "setup": "k-permission",  # wants to run the project's setup commands
    "scope": "k-permission",  # wants to edit outside its zone
    "question": "k-question",
    "plan": "k-plan",  # a plan waits for Go (a session's or a team run's)
    "team_step": "k-plan",  # a team run's own ask
    "stop": "k-stop",  # a route stop parked on you
    "paused": "k-paused",  # paused at your halt point
    "budget": "k-paused",  # reached its budget; typing is paused
    "ship": "k-ship",  # a ship you asked to see first
    "ready_for_pr": "k-ship",
    "finished": "k-review",
    "branch_moved": "k-ship",
    # Stopped or failing.
    "failed_stop": "k-failed",
    "scheduled_failure": "k-failed",
    "checks": "k-failed",
    "pr_checks": "k-failed",
    "agent_closed": "k-failed",
    "couldnt_start": "k-failed",  # its agent isn't installed / refused to start
    "sign_in": "k-account",  # its agent isn't signed in
    # To check.
    "review": "k-review",
    "verify_stop": "k-review",
    "verify": "k-review",
    "followup": "k-followup",
    "live_check": "k-review",  # does merged work work live (core.work_open_cards)
    # MindFlock's own questions (one-click answers, no note).
    "account_switch": "k-account",  # continue on another account at a limit
    "share_history": "k-account",  # share an account's history
    "memory_move": "k-move",  # move a session to another computer
    "device_takes": "k-move",  # may that computer take sessions
    "memory": "k-move",  # restart a MindFlock helper that holds too much
    # core.projects: "Is this the finish line?" — pushed so the person hears
    # of it, but it only opens (OPEN_ONLY_KINDS).
    "finish_line": "k-finish",
}

#: Card kinds that are never pushed, and why.
NOT_PUSHED: Dict[str, str] = {
    "choice": "its answers are several rows, not a Yes and a No",
    "approval": (
        "a to-do approval that publishes is answered where you can read what "
        "it approves (its Yes is careful: no key, a click on the card)"
    ),
    "overlap": (
        "two sessions in one file: the answer is which goes first, one of two "
        "orders, not a Yes and a No"
    ),
    "project_production": (
        "where a project runs is a form to fill in (where, how a deploy is "
        "seen), asked once per project; a phone push cannot hold it"
    ),
    # Home's own questions (core.decisions_home): listed and counted like any
    # card, answered on the card itself.
    "home_held": "where a send goes: its answers are several places, not a Yes and a No",
    "home_interview": (
        "Start right's question has several picks, and its notes are read "
        "before the one Yes"
    ),
    "home_confirm": (
        "Home's agent asks before it closes, deletes, merges or pushes: "
        "answered where you can read what it names (a click, no key)"
    ),
    # core.send_outcome: a sentence a person sent that may not have arrived.
    "unsent": (
        "whether a sentence arrived is answered where you can read the "
        "agent's screen: Send again types it once more (a click, no key)"
    ),
}


def card_id_of(any_id: str) -> str:
    """The card's own id from an id a phone holds (``<card id>.<8 hex>``)."""
    return str(any_id or "").split(".", 1)[0]


#: Kinds that stay listed while the agent works and whose ``since`` is only the
#: session's last start or stop: it changes twice a turn with nothing asked
#: anew. What they are about is in the card's own id (the commit the checks ran
#: on, the budget, how far the branch is behind), so their ``since`` is left
#: out of :func:`answer_id`; with it, each turn would ring the phone again.
SINCE_IS_ACTIVITY = frozenset({"branch_moved", "budget", "pr_checks"})

#: Kinds whose headline holds a number that keeps counting while the card waits
#: (what the session has spent; how long a helper has been busy, and its size;
#: what was done about tight memory so far). It is left out of
#: :func:`answer_id` too: the card's id names the budget, the helper or the
#: move, and what Yes does stays in.
WORDS_COUNT = frozenset({"budget", "memory", "memory_move"})


def _words_count(card: dict) -> bool:
    """The card's headline counts (:data:`WORDS_COUNT`). A Verify that waits
    for you says how many steps are left, fewer with each one you tick; one
    that failed says what failed, and that is news."""
    kind = card.get("kind")
    return kind in WORDS_COUNT or (kind == "verify" and card.get("band") == "to_check")


#: Kinds where a new answer id under the same card id is the same ask with
#: newer numbers (a budget's Yes names a new limit every half dollar; an
#: account's reset reads "Dec 26 at 3:00 am" until midnight, then "3:00 am"):
#: it replaces the one on the phone without a sound.
SAME_ASK = SINCE_IS_ACTIVITY | WORDS_COUNT | {"account_switch"}


def _shown(card: dict) -> str:
    yes = card.get("yes") if isinstance(card.get("yes"), dict) else {}
    no = card.get("no") if isinstance(card.get("no"), dict) else {}
    try:
        since = "%.3f" % float(card.get("since") or 0.0)
    except (TypeError, ValueError):
        since = ""
    if card.get("kind") in SINCE_IS_ACTIVITY:
        since = ""
    return "\x1f".join(
        str(x)
        for x in (
            since,
            "" if _words_count(card) else card.get("headline") or "",
            yes.get("op") or "",
            yes.get("effect") or "",
            bool(yes.get("outward")),
            bool(yes.get("careful")),
            (card.get("review") or {}).get("far") or "",
            no.get("op") or "",
            no.get("effect") or "",
            bool(no.get("note_required")),
        )
    )


def answer_id(card: dict) -> str:
    """The id a phone answers ``card`` by: its id and what it showed (see the
    module docstring). Words that depend on the person's word set are left
    out, so switching Plain/Friendly does not turn an answer away."""
    digest = hashlib.sha1(_shown(card).encode("utf-8")).hexdigest()[:8]
    return "%s.%s" % (card.get("id") or "", digest)


def plain_op(card: dict, answer: str) -> Optional[str]:
    """The card's op for ``answer`` (``yes`` / ``no``), or None when that
    answer is not one plain action here: the card has no such button (a
    choice, a card the server could not read), or the button opens something
    (a session, a view) instead of acting."""
    btn = card.get(answer) if answer in ("yes", "no") else None
    if not isinstance(btn, dict) or not btn.get("op"):
        return None
    if RELAY_KIND.get(str(card.get("kind") or "")) in OPEN_ONLY_KINDS:
        return None  # answered on its page, never from a notification
    if answer == "yes" and card.get("kind") == "setup":
        # Code MindFlock held back (core.setup_trust) is approved where the
        # exact text can be read first, never from a notification.
        return None
    op = str(btn["op"])
    calls = (card.get("_acts") or {}).get(op)
    if not calls or any(c.get("method") in ("OPEN", "VIEW") for c in calls):
        return None
    return op


def relay_kind(card: dict) -> Optional[str]:
    """The relay kind ``card`` is pushed as, or None: never pushed (its kind
    is in :data:`NOT_PUSHED`, or nobody decided it yet, or neither its Yes nor
    its No is one plain action, unless its kind only opens)."""
    kind = RELAY_KIND.get(str((card or {}).get("kind") or ""))
    if kind is None:
        return None
    if kind in OPEN_ONLY_KINDS:
        return kind
    if plain_op(card, "yes") is None and plain_op(card, "no") is None:
        return None
    return kind


# --------------------------------------------------------------------------- #
# The answer
# --------------------------------------------------------------------------- #
#: What the phone is told when its answer is not one plain action on the card.
NOT_PLAIN = (
    "This card's answer is not a plain Yes or No. Open it in MindFlock to answer."
)


BUSY = (
    "This computer could not read all of its cards just now, so it can't tell "
    "whether that one was answered. Nothing was done. Try again in a moment."
)
#: Seconds the phone waits before asking again after a 503 ``busy``.
BUSY_RETRY = 5


#: Called with the answer id of each card answered here (200), on the
#: answering request's thread: must not block (addons/notify_app clears it
#: from the phones at once).
ON_ANSWERED: List[Callable[[str], None]] = []


def _list_has_gaps() -> bool:
    """Whether the card list, read now, lacks a part (``decisions``' gaps)."""
    from backend.web.core import decisions as _decisions

    gaps: list = []
    try:
        _decisions.decisions(gaps=gaps)
    except Exception:  # noqa: BLE001 - a list that can't be built is not whole
        return True
    return bool(gaps)


def _refusal(status: int, code: str, error: str) -> Tuple[int, dict]:
    return status, {"error": error, "code": code}


async def answer(
    request: Request, aid: str, kind: str, said: str, note=None
) -> Tuple[int, dict]:
    """Answer the card a phone was shown: ``aid`` its :func:`answer_id`,
    ``kind`` the relay kind it came as, ``said`` ``yes`` or ``no``, ``note``
    the No's words. → ``(status, body)``: 200 ``{ok, outcome}``; 404 ``gone``
    (no card with that id shows that question now: nothing was done); 400
    ``not_plain`` (that answer is not one plain action on this card); 409
    ``kind`` (the card is another kind now); and what
    ``POST /api/decisions/{id}/{op}`` answers otherwise (400
    ``note_required``, 403 ``answer_only``, a refused step's own status)."""
    from backend.web.routes import decisions as _routes

    missed = [False]

    def pick(cards, _id):
        want = str(aid or "")
        card = next(
            (
                c
                for c in cards
                if c.get("id") == card_id_of(want) and answer_id(c) == want
            ),
            None,
        )
        missed[0] = card is None
        return card

    def vet(card):
        if plain_op(card, said) is None:
            return _refusal(400, "not_plain", NOT_PLAIN)
        if relay_kind(card) != kind:
            return _refusal(
                409, "kind", "That card is another kind of card now. Nothing was done."
            )
        yes = card.get("yes") or {}
        trust = card.get("trust") if isinstance(card.get("trust"), dict) else {}
        if trust.get("hash"):
            # The answer id matched, and the card's id names the hash of its
            # text: this is the text the notification was about.
            payload["hash"] = trust["hash"]
        if said == "yes" and card.get("kind") == "review":
            # A check card's Yes says how far it was shown to go (core.carry
            # check_seen refuses another). The answer id matched, so this is
            # what the notification showed; a rule changed since is refused.
            payload["far"] = (card.get("review") or {}).get("far") or ""
            payload["words"] = {
                "label": yes.get("label") or "",
                "effect": yes.get("effect") or "",
            }
        return None

    payload = {"note": note} if note is not None else {}
    status, body = await _routes.carry_out(
        request,
        card_id_of(aid),
        lambda card: plain_op(card, said) or said,
        payload,
        find=pick,
        vet=vet,
    )
    if status == 404 and missed[0] and await asyncio.to_thread(_list_has_gaps):
        return _refusal(503, "busy", BUSY)
    if status >= 400:
        return status, body
    for hook in list(ON_ANSWERED):
        try:
            hook(str(aid))
        except Exception:  # noqa: BLE001 - an answer never fails on a hook
            pass
    outcome = str(body.get("outcome") or body.get("effect") or "")
    return 200, {"ok": True, "outcome": outcome}
