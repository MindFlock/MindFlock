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
* ``POST /api/decisions/answers`` ``{said, card?, ref?, kind?, session?,
  subject?, asked?, outcome?, note?}`` writes down an answer the web gave
  through another endpoint; ``{card, undone: true}`` marks one taken back.
* ``POST /api/decisions/{id}/{op}`` ``{note?}`` → ``{ok, id, op, steps,
  effect, outcome}`` (``outcome``: the last step's own ``detail``, "" when
  it gave none): carry one of the card's actions out — ``yes``, ``no``, or an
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
from typing import List, Optional, Tuple
from urllib.parse import unquote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from backend.web.core import carry as _carry
from backend.web.core import decisions as _decisions
from backend.web.core import guests as _guests
from backend.web.core import needs_you as _needs_you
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


@router.get("/api/decisions")
async def decisions_list(request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    session = str(request.query_params.get("session") or "")
    cards = await asyncio.to_thread(_decisions.decisions)
    out = dict(_decisions.summary(cards), words=_decisions.button_words())
    if session:
        cards = [
            c for c in cards if ((c.get("session") or {}).get("title") or "") == session
        ]
    out["cards"] = [_decisions.public(c) for c in cards]
    # Two sessions, one file (core.overlap): every live overlap, card or not.
    out["overlaps"] = _overlap.public()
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


@router.post("/api/decisions/{card_id}/{op}")
async def decisions_op(card_id: str, op: str, request: Request) -> JSONResponse:
    refused = _refuse_guest(request)
    if refused is not None:
        return refused
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — an empty body is fine
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    note = payload.get("note", "")
    if note is None:
        note = ""
    if not isinstance(note, str):
        return JSONResponse({"error": "note must be a string"}, status_code=400)
    note = note.strip()[:NOTE_MAX]
    if note and _answer_only_phone(request):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_REFUSAL, "code": "answer_only"},
            status_code=403,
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
    calls = _decisions.acts(card, op)
    if calls is None:
        return JSONResponse(
            {"error": "this card has no %r action" % op, "code": "unknown_op"},
            status_code=400,
        )
    if _answer_only_phone(request) and not _phone_gate.answer_only_card_op(
        str(card.get("kind") or ""), op
    ):
        return JSONResponse(
            {"error": _phone_gate.ANSWER_ONLY_CARD_REFUSAL, "code": "answer_only"},
            status_code=403,
        )
    # The note rule (SPEC §6.3): the one place a No without a note is
    # refused; MindFlock's own asks never carry ``note_required``.
    no = card.get("no") or {}
    if op == no.get("op") and no.get("note_required") and not note:
        if _answer_only_phone(request):
            # Such a phone may decline but not write: the No goes with a fixed
            # note so the agent knows it was turned down without a reason.
            note = declined_note(request)
    if op == no.get("op") and no.get("note_required") and not note:
        return JSONResponse(
            {"error": _decisions.note_refusal(card), "code": "note_required"},
            status_code=400,
        )
    effect = ""
    for btn in [card.get("yes"), card.get("no")]:
        if btn and btn.get("op") == op:
            effect = str(btn.get("effect") or "")
    steps = []
    # What really came of it, in the step's own words ("On its way: …"),
    # for a reader that prints the outcome after the effect (`mindflock
    # answer`): the last step's ``detail``.
    outcome = ""
    for call in calls:
        call = _decisions.fill_note(call, note)
        method = call["method"]
        if call.get("if_note") and not note:
            continue
        if method == "OPEN":
            return JSONResponse(
                {"ok": True, "id": card_id, "op": op, "open": call["path"]}
            )
        if method == "VIEW":
            out = {"ok": True, "id": card_id, "op": op, "view": call["path"]}
            if (call.get("json") or {}).get("session"):
                out["session"] = call["json"]["session"]
            return JSONResponse(out)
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
            out.update(ok=False, id=card_id, op=op, step=path, steps=steps)
            return JSONResponse(out, status_code=status)
        if isinstance(answer, dict) and isinstance(answer.get("detail"), str):
            outcome = answer["detail"].strip()[:400] or outcome
    _decisions.poke()
    # Your answers: what was said, to whom, what it does (core.needs_you).
    await asyncio.to_thread(
        lambda: _needs_you.record_card(
            card, op, note=note, outcome=effect, source=_source(request)
        )
    )
    return JSONResponse(
        {
            "ok": True,
            "id": card_id,
            "op": op,
            "steps": steps,
            "effect": effect,
            "outcome": outcome,
        }
    )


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
