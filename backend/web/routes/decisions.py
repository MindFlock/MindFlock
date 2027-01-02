"""Decision cards (``core.decisions``; docs/web-api.md "Decisions").

* ``GET /api/decisions`` → ``{cards, count, counts, groups, head, parts,
  words}``: every card that waits on the person, in the list's order, and THE
  count with its four groups (core.needs_you ``overview``; every badge, the
  bell, the list, the phone and ``mindflock status`` print ``count``).
  ``?session=<title>`` only that session's card (there is at most one at a
  time; the count stays the whole list's). ``overlaps``: ``[{path,
  sessions}]``, every file two live sessions change now (core.overlap), with
  a card or not. ``?answers=1`` adds ``answers``:
  Your answers, newest first (core.needs_you).
  ``put_away_notice``: the cards that left by themselves since the person
  last saw it (core.needs_you_expiry), or null;
  ``POST /api/needs-you/put-away-notice/seen`` says it was seen.
* ``POST /api/decisions/answers`` ``{said, card?, ref?, kind?, session?,
  subject?, asked?, outcome?, note?}`` writes down an answer the web gave
  through another endpoint; ``{card, undone: true}`` marks one taken back.
* ``POST /api/decisions/{id}/{op}`` ``{note?}`` → ``{ok, id, op, steps,
  effect, outcome, said?}`` (``outcome``: the last step's own ``detail``, ""
  when it gave none; ``said``: what it did, where a step or the card
  knows): carry one of the card's actions out — ``yes``, ``no``, or an
  extra's / a choice row's ``op``. Each op runs through the endpoint every
  other surface already uses for it (the card's plan, posted in-process with
  the caller's own credentials), so what a card says it does is what that
  endpoint does. **404** ``{code: "gone"}`` when no current card has that id
  (it was answered somewhere else, or the ask changed: an answer never lands
  on a newer question); **400** for an op the card does not offer, and for a
  No that sends work back to an agent without a note (``note_required``);
  a refused step passes its own status and error through, with ``step``.
  ``open`` ops do nothing on the server: ``{ok, open: title}``; nor do the
  extras that open a view (Incoming › Scheduled, Your list, a session's
  Map): ``{ok, view, session?}``.
  One answer at a time (:func:`carry_out`): while an op on the card is
  under way, or for :data:`ANSWERED_HOLD_S` after a Yes, a No or a choice
  went through on that question, another answer to it is 404 ``gone``, so
  the phone's answer and the computer's, or a double press, act once. A
  card that has left the list since (and came back: Undo) answers at once. The
  phone's ``POST /api/mobile/cards/answer`` (routes/phone_app.py) runs
  through :func:`carry_out` too.

A card about code MindFlock held back (``kind: "setup"``, its ``trust``
names the request) is answered with ``{hash}``, the hash of the text the
person read: 400 ``hash_required`` without it, 409 ``changed`` when the text
is not that one any more (:func:`shown_text`). Its Yes reaches
``/api/setup-trust/approve`` with the caller's own credentials, so a guest
link, a call another MindFlock relays and anything that is not the person at
this computer is refused there as on the route itself.

A guest link gets 403; so does a note from a paired phone that may only
answer (``code: "answer_only"``), and an op such a phone may not make on
that kind of card (``core.phone_gate.ANSWER_ONLY_CARD_OPS``: approving a
repository's setup, raising a budget). Such a phone's No on a card that needs a
note goes with a fixed one instead: "Declined from an answer-only iPhone, no
note." (:func:`declined_note`). ``decisions.changed`` (``data: {count, counts, ids}``)
is emitted on the event bus whenever the list really changes.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple, Union
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import carry as _carry
from backend.web.core import decisions as _decisions
from backend.web.core import guests as _guests
from backend.web.core import needs_you as _needs_you
from backend.web.core import needs_you_expiry as _expiry
from backend.web.core import overlap as _overlap
from backend.web.core import phone_gate as _phone_gate

router = APIRouter()


def _answer_only_phone(request: Request) -> bool:
    """The caller is a paired phone that may only answer (a note is free
    text to the agent, which such a phone may not send)."""
    return _phone_gate.is_answer_only(request.scope)


def declined_note(request: Request) -> str:
    """The note a No from an answer-only phone carries in place of the
    person's words: fixed, written here, never the phone's text. It names the
    kind of device, not the phone's name (a phone picks its own name at
    pairing, so the name would be a way to send the agent words)."""
    from backend.web.core import mobile_access as _ma

    state = request.scope.get("state") or {}
    rec = (
        _ma.phone_by_id(str(state.get("phone") or ""))
        if isinstance(state, dict)
        else None
    )
    word = _ma._word_for(rec) if rec else "phone"
    return "Declined from an answer-only %s, no note." % word


#: The longest note a card takes (the review store keeps this much).
NOTE_MAX = 4000


def _refuse_guest(request: Request) -> Optional[JSONResponse]:
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    return None


def _read_cards() -> list:
    """The list as a person reads it: the helper model may write the
    paragraphs its cards lack (core.decisions_story.reading); the server's
    own rebuilds never ask it."""
    from backend.web.core import decisions_story as _story

    with _story.reading():
        return _decisions.decisions()


@router.get("/api/decisions")
async def decisions_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    session = str(request.query_params.get("session") or "")
    cards = await asyncio.to_thread(_read_cards)
    _caught_up(cards)
    out = dict(_decisions.summary(cards), words=_decisions.button_words())
    if session:
        cards = [
            c for c in cards if ((c.get("session") or {}).get("title") or "") == session
        ]
    out["cards"] = [_decisions.public(c) for c in cards]
    # Two sessions, one file (core.overlap): every live overlap, card or not.
    out["overlaps"] = _overlap.public()
    # Cards that left by themselves since the person last saw it.
    out["put_away_notice"] = await asyncio.to_thread(_expiry.notice)
    if str(request.query_params.get("answers") or "") not in ("", "0"):
        out["answers"] = await asyncio.to_thread(_needs_you.answers)
    return JSONResponse(out)


def _source(request: Request) -> str:
    """Where an answer came from, for Your answers: a paired phone, or here."""
    state = request.scope.get("state") or {}
    if isinstance(state, dict) and state.get("phone"):
        return "phone"
    return "web"


@router.post("/api/decisions/answers")
async def decisions_answer_log(request: Request) -> JSONResponse:
    """An answer the web gave through another endpoint (a key sent to the
    prompt, a route stop's Done…), written down for Your answers; or, with
    ``undone: true``, the newest answer to ``card`` marked taken back."""
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        return JSONResponse({"error": "expected an object"}, status_code=400)
    if body.get("undone"):
        ok = await asyncio.to_thread(
            _needs_you.mark_undone, str(body.get("card") or "")
        )
        return JSONResponse({"ok": ok})
    fields = {
        k: str(body.get(k) or "")
        for k in ("card", "ref", "kind", "session", "subject", "asked", "outcome")
    }
    note = str(body.get("note") or "")[:NOTE_MAX]
    entry = await asyncio.to_thread(
        lambda: _needs_you.record(
            said=str(body.get("said") or ""),
            note=note,
            source=_source(request),
            **fields,
        )
    )
    if entry is None:
        return JSONResponse({"error": "said is required"}, status_code=400)
    if fields["card"]:
        # An answer given for the card: its clock starts again.
        await asyncio.to_thread(_expiry.touched, fields["card"])
    return JSONResponse({"ok": True, "answer": entry})


async def _call(
    request: Request, method: str, path: str, body: dict
) -> Tuple[int, dict]:
    """``method path`` on this very app, with the caller's headers (so the
    auth gate, the guest scope and "a person only" checks see the same
    caller) → ``(status, JSON body)``."""
    from backend.web import server as _srv

    raw = json.dumps(body or {}).encode("utf-8")
    path_only, _, query = path.partition("?")
    skip = {
        b"content-length",
        b"content-type",
        b"accept-encoding",
        b"transfer-encoding",
    }
    headers: List[Tuple[bytes, bytes]] = [
        (k, v) for k, v in request.scope.get("headers") or [] if k.lower() not in skip
    ]
    headers += [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(raw)).encode("ascii")),
    ]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": request.scope.get("scheme", "http"),
        "path": unquote(path_only),
        "raw_path": path_only.encode("utf-8"),
        "query_string": query.encode("utf-8"),
        "root_path": "",
        "headers": headers,
        "client": request.scope.get("client"),
        "server": request.scope.get("server"),
        # One of a card's own steps: an answer-only phone may make it
        # (core.phone_gate.phone_verdict). Only built here, in-process.
        _phone_gate.CARD_STEP_SCOPE_KEY: True,
    }
    done = asyncio.Event()
    sent_body = False
    status = 500
    chunks: List[bytes] = []

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": raw, "more_body": False}
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal status
        if message["type"] == "http.response.start":
            status = int(message["status"])
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body") or b"")
            if not message.get("more_body"):
                done.set()

    try:
        await _srv.app(scope, receive, send)
    finally:
        done.set()
    try:
        parsed = json.loads(b"".join(chunks).decode("utf-8") or "{}")
    except Exception:  # noqa: BLE001 — a non-JSON answer still has a status
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {"body": parsed}


async def _approve_body(request: Request, call: dict) -> Tuple[str, dict]:
    """A to-do approval: ``/approve`` must send back the token the list gave
    for the words the person read."""
    tid = str(call.get("path") or "")
    what = str((call.get("json") or {}).get("what") or "")
    status, body = await _call(request, "GET", "/api/todo", {})
    seen = ""
    if status < 400:
        for item in body.get("todos") or []:
            if str(item.get("id")) == tid:
                appr = item.get("approval") or {}
                seen = str(appr.get("token") or "")
                what = str(appr.get("what") or what)
                break
    path = "/api/todo/items/%s/approve" % _decisions._enc(tid)
    return path, {"what": what, "seen": seen}


#: How long an answer that went through keeps a second answer to the same card
#: (the same question: :func:`core.card_answer.answer_id`) off, while the list
#: still shows it (it is rebuilt from the sessions' state, a few seconds
#: behind): the phone's answer and the desktop's, or a double tap, act once.
ANSWERED_HOLD_S = 20.0
#: Card ids an op is being carried out on now, and the questions answered in
#: the last :data:`ANSWERED_HOLD_S` (answer id → when). Checked and set with
#: no ``await`` between (one event loop), under a lock for any other thread.
_BUSY: set = set()
_ANSWERED: Dict[str, float] = {}
_GUARD = threading.Lock()


def _gone() -> Tuple[int, dict]:
    return 404, {
        "error": "That card is no longer waiting: it was answered, or what it asked changed",
        "code": "gone",
    }


def _decides(card: dict, op: str) -> bool:
    """``op`` decides ``card``: its Yes, its No or one of its choice rows (an
    extra such as "Have an agent review it" leaves the question open)."""
    ops = {(card.get("yes") or {}).get("op"), (card.get("no") or {}).get("op")}
    ops |= {x.get("op") for x in ((card.get("choice") or {}).get("options") or [])}
    ops.discard(None)
    return op in ops


def _caught_up(cards: List[dict]) -> None:
    """``cards`` was read just now: an answered question that is not in it has
    left the list, so its hold ends. If it comes back (the person pressed
    Undo), it can be answered again at once."""
    from backend.web.core import card_answer as _card_answer

    with _GUARD:
        if _ANSWERED:
            shown = {_card_answer.answer_id(c) for c in cards}
            for k in [k for k in _ANSWERED if k not in shown]:
                _ANSWERED.pop(k, None)


def _take(card: dict, op: str) -> Optional[str]:
    """Claim ``card`` for ``op``: the key to give back to :func:`_release`, or
    None when another answer to it is under way or just went through."""
    from backend.web.core import card_answer as _card_answer

    now = time.monotonic()
    cid = str(card.get("id") or "")
    with _GUARD:
        for k, at in list(_ANSWERED.items()):
            if now - at > ANSWERED_HOLD_S:
                _ANSWERED.pop(k, None)
        if cid in _BUSY or _card_answer.answer_id(card) in _ANSWERED:
            return None
        _BUSY.add(cid)
    return cid


def _release(card: dict, op: str, done: bool) -> None:
    from backend.web.core import card_answer as _card_answer

    with _GUARD:
        _BUSY.discard(str(card.get("id") or ""))
        if done and _decides(card, op):
            _ANSWERED[_card_answer.answer_id(card)] = time.monotonic()


async def carry_out(
    request: Request,
    card_id: str,
    op: Union[str, Callable[[dict], str]],
    payload: dict,
    *,
    find: Optional[Callable[[List[dict], str], Optional[dict]]] = None,
    vet: Optional[Callable[[dict], Optional[Tuple[int, dict]]]] = None,
) -> Tuple[int, dict]:
    """``POST /api/decisions/{id}/{op}``'s body, the one place a card's op is
    carried out (the phone's ``POST /api/mobile/cards/answer`` comes here
    too, through core.card_answer): ``(status, JSON body)``.

    ``find(cards, card_id)`` picks the card (default: by its id); ``vet(card)``
    may refuse it before anything is done; ``op`` may be worked out from the
    card. One answer to a card at a time, and none to a question answered in
    the last :data:`ANSWERED_HOLD_S` (404 ``gone``)."""
    if _guests.scope_guest(request) is not None:
        return 403, {"error": "not for a guest link", "code": "guest"}
    note = payload.get("note", "")
    if note is None:
        note = ""
    if not isinstance(note, str):
        return 400, {"error": "note must be a string"}
    note = note.strip()[:NOTE_MAX]
    if note and _answer_only_phone(request):
        return 403, {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"}
    cards = await asyncio.to_thread(_decisions.decisions)
    _caught_up(cards)
    card = (find or _decisions.find)(cards, card_id)
    if card is None:
        return _gone()
    if vet is not None:
        refused = vet(card)
        if refused is not None:
            return refused
    if callable(op):
        op = op(card)
    card_id = str(card.get("id") or card_id)
    calls = _decisions.acts(card, op)
    if calls is None:
        return 400, {"error": "this card has no %r action" % op, "code": "unknown_op"}
    # A person acted on it: its clock (core.needs_you_expiry) starts again.
    await asyncio.to_thread(_expiry.touched, card_id)
    if _answer_only_phone(request) and not _phone_gate.answer_only_card_op(
        str(card.get("kind") or ""), op
    ):
        return 403, {
            "error": _phone_gate.ANSWER_ONLY_CARD_REFUSAL,
            "code": "answer_only",
        }
    refused = shown_text(card, op, payload)
    if refused is not None:
        return refused
    # The note rule (SPEC §6.3): the one place a No without a note is
    # refused; MindFlock's own asks never carry ``note_required``.
    no = card.get("no") or {}
    if op == no.get("op") and no.get("note_required") and not note:
        if _answer_only_phone(request):
            # Such a phone may decline but not write: the No goes with a fixed
            # note so the agent knows it was turned down without a reason.
            note = declined_note(request)
    if op == no.get("op") and no.get("note_required") and not note:
        return 400, {"error": _decisions.note_refusal(card), "code": "note_required"}
    effect = ""
    for btn in [card.get("yes"), card.get("no")]:
        if btn and btn.get("op") == op:
            effect = str(btn.get("effect") or "")
    taken = _take(card, op)
    if taken is None:
        return _gone()
    done = False
    try:
        status, out = await _run(
            request, card, card_id, op, calls, note, effect, payload
        )
        done = status < 400 and "steps" in out
    finally:
        _release(card, op, done)
    return status, out


def shown_text(card: dict, op: str, payload: dict) -> Optional[Tuple[int, dict]]:
    """A card about held-back code (core.setup_trust, ``trust``) is answered
    with the hash of the text that was on screen (``payload.hash``): 400
    ``hash_required`` without one, 409 ``changed`` when it is not the text
    the card holds now. Opening the session needs neither."""
    trust = card.get("trust") if isinstance(card.get("trust"), dict) else None
    if not trust or not trust.get("hash") or op == "open":
        return None
    shown = payload.get("hash")
    if not isinstance(shown, str) or not shown:
        return 400, {
            "error": "Send the hash of the text you read (the card's trust.hash)",
            "code": "hash_required",
        }
    if shown != trust["hash"]:
        from backend.web.core import decision_kinds as _kinds

        return 409, {"error": _kinds.CHANGED_WHILE_SHOWN, "code": "changed"}
    return None


async def _run(
    request: Request,
    card: dict,
    card_id: str,
    op: str,
    calls: List[dict],
    note: str,
    effect: str,
    payload: dict,
) -> Tuple[int, dict]:
    steps = []
    # What really came of it, in the step's own words ("On its way: …"),
    # for a reader that prints the outcome after the effect (`mindflock
    # answer`): the last step's ``detail``.
    outcome = ""
    # What a step did, in its own words, with its name (open work's actions:
    # "Set aside: rate-limits"): said after the answer, before the card's own.
    step_said = ""
    for call in calls:
        call = _decisions.fill_note(call, note)
        method = call["method"]
        if call.get("if_note") and not note:
            continue
        if method == "OPEN":
            return 200, {"ok": True, "id": card_id, "op": op, "open": call["path"]}
        if method == "VIEW":
            out = {"ok": True, "id": card_id, "op": op, "view": call["path"]}
            if (call.get("json") or {}).get("session"):
                out["session"] = call["json"]["session"]
            return 200, out
        if method == "LOCAL":
            if call["path"] == "dismiss":
                await asyncio.to_thread(_decisions.dismiss, card_id)
                steps.append({"path": "dismiss", "status": 200})
            continue
        path, body = call["path"], call.get("json") or {}
        if card.get("kind") == "review" and op == (card.get("yes") or {}).get("op"):
            # The check card's Yes carries the work only as far as the
            # button the person pressed said (core.carry check_seen): its
            # far and words go along, and a changed rule is a 409.
            body = dict(body)
            if "far" in payload:
                body["far"] = payload.get("far")
            if isinstance(payload.get("words"), dict):
                body["words"] = payload["words"]
        if method == "APPROVE":
            method = "POST"
            path, body = await _approve_body(request, call)
        status, answer = await _call(request, method, path, body)
        steps.append({"path": path, "status": status})
        if status >= 400:
            out = dict(answer) if isinstance(answer, dict) else {}
            out.setdefault("error", "refused")
            if out.get("dialog_changed"):
                # The prompt moved on between the card and the press (the
                # row a poll behind the screen): the card's answer went
                # nowhere. The CLI and the phone read `code`, the person
                # reads `error` (core.agent_io PROMPT_CHANGED_TEXT).
                out.setdefault("code", "changed")
            out.update(ok=False, id=card_id, op=op, step=path, steps=steps)
            return status, out
        if isinstance(answer, dict) and isinstance(answer.get("detail"), str):
            outcome = answer["detail"].strip()[:400] or outcome
        if isinstance(answer, dict) and isinstance(answer.get("said"), str):
            step_said = answer["said"].strip()[:400] or step_said
    # Your answers: what was said, to whom, what it does (core.needs_you).
    # Written down before the list is looked at again, so a page that
    # refetches on ``decisions.changed`` (Your answers, open) finds the new
    # row (newcomer judge 4, finding 9).
    said = step_said or str(((card.get("_said") or {}).get(op)) or "")
    await asyncio.to_thread(
        lambda: _needs_you.record_card(
            card, op, note=note, outcome=said or effect, source=_source(request)
        )
    )
    _decisions.poke()
    out = {
        "ok": True,
        "id": card_id,
        "op": op,
        "steps": steps,
        "effect": effect,
        "outcome": outcome,
    }
    # What it did, in its own words, where a step or the card knows them
    # ("Set aside: rate-limits", "Skipped Push; the route finished"): every
    # surface says it after the answer, not the button's effect again.
    if said:
        out["said"] = said
    return 200, out


@router.post("/api/needs-you/put-away-notice/seen")
async def decisions_put_away_notice_seen(request: Request) -> JSONResponse:
    """The person saw ``put_away_notice`` (``GET /api/decisions``: cards
    that left Needs you by themselves, core.needs_you_expiry): it goes,
    until more leave → ``{"ok": true, "had": bool}``. The computer's list
    only: a paired phone's allow-list does not name it."""
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    had = await asyncio.to_thread(_expiry.notice_seen)
    return JSONResponse({"ok": True, "had": had})


@router.post("/api/decisions/{card_id}/{op}")
async def decisions_op(card_id: str, op: str, request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — an empty body is fine
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    status, body = await carry_out(request, card_id, op, payload)
    return JSONResponse(body, status_code=status)


# --------------------------------------------------------------------------- #
# How far "looks good" goes (core.carry, SPEC §6.1.1, §9.3)
# --------------------------------------------------------------------------- #
@router.get("/api/carry")
async def carry_get(request: Request) -> JSONResponse:
    """``{seed, options, default, rules, project?}``: the five ends, every
    rule a person picked, and with ``?project=<key>`` that project's rule
    (``{project, name, far, words, source, saved_before}``)."""
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    project = str(request.query_params.get("project") or "").strip()

    def gather() -> dict:
        seed = _carry.seed()
        out = {
            "seed": seed,
            "options": _carry.FAR_OPTIONS,
            "default": _carry.DEFAULT_FAR,
            "before": _carry.BEFORE_WORDS,
            "rules": [_carry.rule_of(p) for p in sorted(_carry.rules())],
        }
        if project:
            out["project"] = dict(
                _carry.rule_of(project), saved_before=_carry.saved_before(project)
            )
        return out

    return JSONResponse(await asyncio.to_thread(gather))


@router.put("/api/carry/rules")
async def carry_set_rule(request: Request) -> JSONResponse:
    """``{project, far}`` → the project's rule (``far: null``: back to the
    default). A setting: the device owner only."""
    from backend.web.core import auth as _auth

    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict) or "far" not in body:
        return JSONResponse(
            {
                "error": 'send {"project": "<key>", "far": "" | "commit" | "push" | "pr" | "merge" | null}'
            },
            status_code=400,
        )
    try:
        rule = await asyncio.to_thread(
            _carry.set_rule, str(body.get("project") or ""), body.get("far")
        )
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except _carry.CarryError as err:
        return JSONResponse(err.body(), status_code=err.status)
    _decisions.poke()
    return JSONResponse({"ok": True, "rule": rule})


@router.post("/api/carry/cards/{card_id}")
async def carry_set_card(card_id: str, request: Request) -> JSONResponse:
    """``{far}`` → how far this check card's Yes goes, for this card only
    (``far: null``: back to the rule). → ``{ok, card}``, the card with its
    new words. Not for a phone that may only answer (the phone gate refuses
    the path): choosing how far is more than answering."""
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict) or "far" not in body:
        return JSONResponse({"error": 'send {"far": …}'}, status_code=400)
    far = body.get("far")
    if far is not None and far not in _carry.FAR_WORDS:
        return JSONResponse(
            {"error": "far must be one of: " + ", ".join(repr(f) for f in _carry.FARS)},
            status_code=400,
        )
    cards = await asyncio.to_thread(_decisions.decisions)
    card = _decisions.find(cards, card_id)
    if card is None:
        return JSONResponse(
            {
                "error": "That card is no longer waiting: it was answered, or what it asked changed",
                "code": "gone",
            },
            status_code=404,
        )
    review = card.get("review") or {}
    if card.get("kind") != "review" or not review.get("far_options"):
        return JSONResponse(
            {
                "error": "how far it goes can't be changed on this card",
                "code": "no_chip",
            },
            status_code=400,
        )
    key = str(card.get("_key") or "")[len("check:") :]
    try:
        await asyncio.to_thread(_carry.set_card, key, far)
    except _carry.CarryError as err:
        return JSONResponse(err.body(), status_code=err.status)
    _decisions.poke()
    cards = await asyncio.to_thread(_decisions.decisions)
    now = _decisions.find(cards, card_id)
    return JSONResponse(
        {"ok": True, "card": _decisions.public(now) if now is not None else None}
    )


# The list is rebuilt on every event, never polled (off under pytest: a test
# that wants it calls ``watch()``).
try:
    from backend.web.core import restart as _restart

    if not _restart._under_pytest():
        _decisions.watch()
except Exception:  # noqa: BLE001
    pass
