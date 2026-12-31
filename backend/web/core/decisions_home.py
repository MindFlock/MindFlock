"""Needs you: Home's own questions as cards like any other (judge fault 1).

Home holds three kinds of question for the person that no session asks:

* ``home_held``: a send Home was not sure where to put ("Not sure where this
  goes"): its places are the card's answers, each the press Home's own row
  makes (``POST /api/home/leg`` ``act: pick``);
* ``home_interview``: a feature waiting at Start right's short interview:
  the question's picks are the answers (``act: answer``), "Skip the rest"
  an extra; at the notes step one Yes starts it with them (``act: yes``);
* ``home_confirm``: Home's agent asks before it closes, deletes, merges or
  pushes: Yes and No are the confirm card's own presses
  (``POST /api/home/confirm``), never under a key.

They go into ``core.decisions.build`` through ``cards_in``, so the one count
(``core.needs_you.overview``) and every surface that prints it count them;
Home no longer counts its own. A part whose session asks is not here: the
session's own card speaks for it.

Read on the home computer only (another computer's Home is a copy). Each
leg's state is read from its Dispatch piece when the piece is kept (the
thread's copy of it may lag while no page listens), else from the thread.
Never raises: an unreadable thread has no cards.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional

__all__ = ["KINDS", "cards"]

KINDS = ("home_held", "home_interview", "home_confirm")

#: The newest entries looked at: Home's own first page (what it counted).
ENTRIES = 100
#: How much of the typed words a headline quotes.
QUOTE_MAX = 90
#: Answers a card offers at most (a held send has four places at most).
OPTIONS_MAX = 9


def _quote(text: str) -> str:
    t = " ".join(str(text or "").split())
    if len(t) > QUOTE_MAX:
        t = t[: QUOTE_MAX - 1].rstrip() + "…"
    return "“%s”" % t


def _leg_call(entry_id: str, leg_id: str, act: str, **extra) -> dict:
    body = {"entry": entry_id, "leg": leg_id, "act": act}
    body.update(extra)
    return {"method": "POST", "path": "/api/home/leg", "json": body, "if_note": False}


def _base(kind: str, key: str, since: float, now: float, headline: str) -> dict:
    from backend.web.core import decisions as _d

    return {
        "id": _d._card_id(kind, key),
        "kind": kind,
        "glyph": _d.GLYPHS.get(kind, "k-question"),
        "band": "blocked",
        "session": None,
        "subject": "Home",
        "since": float(since or 0.0),
        "age_text": _d.age_text(since, now),
        "headline": headline,
        "look_at": None,
        "folds": [],
        "yes": None,
        "no": None,
        "extras": [],
        "_acts": {},
        "_key": key,
    }


def _keyed(card: dict) -> dict:
    """The card with its Yes under the key rule (core.decisions
    ``YES_KEYS``), as every builder's card is."""
    from backend.web.core import decisions as _d

    if card.get("yes"):
        card["yes"] = _d._yes_keys(card["kind"], card["yes"])
    return card


def _held_card(
    entry: dict, leg: dict, choices: List[dict], why: str, now: float
) -> dict:
    text = str(leg.get("text") or entry.get("text") or "")
    card = _base(
        "home_held",
        "home:%s:%s" % (entry["id"], leg.get("id")),
        float(entry.get("at") or 0.0),
        now,
        "Not sure where this goes: %s" % _quote(text),
    )
    options = []
    for i, c in enumerate(choices[:OPTIONS_MAX]):
        op = "pick_%d" % (i + 1)
        card["_acts"][op] = [
            _leg_call(entry["id"], str(leg.get("id")), "pick", choice=i)
        ]
        options.append(
            {"key": str(i + 1), "label": str(c.get("label") or ""), "op": op}
        )
    card["choice"] = {"options": options, "more": False}
    card["topic"] = " ".join(text.split())[:120]
    if why:
        card["story"] = why if why.endswith((".", "?", "!")) else why + "."
        card["story_from"] = "facts"
    return card


def _interview_card(entry: dict, leg: dict, view: dict, now: float) -> Optional[dict]:
    text = str(leg.get("text") or entry.get("text") or "")
    key = "home:%s:%s:start" % (entry["id"], leg.get("id"))
    since = float(entry.get("at") or 0.0)
    eid, lid = entry["id"], str(leg.get("id"))
    if view.get("step") == "asking" and view.get("question"):
        q = view["question"]
        card = _base(
            "home_interview",
            key + ":" + str(q.get("id")),
            since,
            now,
            str(q.get("ask") or ""),
        )
        options = []
        for i, pick in enumerate(list(q.get("picks") or [])[:OPTIONS_MAX]):
            op = "pick_%d" % (i + 1)
            card["_acts"][op] = [
                _leg_call(eid, lid, "answer", q=str(q.get("id") or ""), text=str(pick))
            ]
            options.append({"key": str(i + 1), "label": str(pick), "op": op})
        card["choice"] = {"options": options, "more": False}
        card["_acts"]["skip"] = [_leg_call(eid, lid, "skip")]
        card["extras"] = [{"label": "Skip the rest", "op": "skip"}]
        card["story"] = "Question %d of %d before %s starts as a feature." % (
            int(q.get("n") or 1),
            int(q.get("of") or 1),
            _quote(text),
        )
    elif view.get("step") == "notes":
        card = _base(
            "home_interview",
            key + ":notes",
            since,
            now,
            "Start %s with these notes?" % _quote(text),
        )
        card["_acts"]["yes"] = [_leg_call(eid, lid, "yes")]
        card["yes"] = {
            "label": "Start",
            "effect": "Starts it on Start right with these notes",
            "op": "yes",
        }
        notes = [
            "%s: %s" % (n.get("title"), n.get("text"))
            for n in view.get("notes") or []
            if str(n.get("text") or "").strip()
        ]
        card["story"] = " ".join(x if x.endswith(".") else x + "." for x in notes)
    else:
        return None
    card["if_no_answer"] = {
        "text": "It starts by itself in a moment, with what it has."
    }
    card["story_from"] = "facts"
    card["topic"] = " ".join(text.split())[:120]
    return card


def _confirm_card(entry: dict, conf: dict, now: float) -> dict:
    eid, cid = entry["id"], str(conf.get("id") or "")
    act = str(conf.get("act") or "")
    card = _base(
        "home_confirm",
        "home:%s:confirm:%s" % (eid, cid),
        float(entry.get("at") or 0.0),
        now,
        str(conf.get("words") or "Home's agent asks you to confirm"),
    )
    body = {"entry": eid, "confirm": cid}
    card["_acts"] = {
        "yes": [
            {
                "method": "POST",
                "path": "/api/home/confirm",
                "json": dict(body, yes=True),
                "if_note": False,
            }
        ],
        "no": [
            {
                "method": "POST",
                "path": "/api/home/confirm",
                "json": dict(body, yes=False),
                "if_note": False,
            }
        ],
    }
    card["yes"] = {
        "label": act.capitalize() or "Yes",
        "effect": "Home's agent does it",
        "op": "yes",
    }
    card["no"] = {
        "label": "Don't",
        "effect": "Nothing is done",
        "op": "no",
        "note_required": False,
    }
    card["story"] = "Home's agent asked this after: %s" % _quote(
        entry.get("text") or ""
    )
    card["story_from"] = "facts"
    return card


def _pieces(entries: List[dict]) -> Dict[tuple, dict]:
    wanted = {
        str(l.get("batch"))
        for e in entries
        for l in e.get("legs") or []
        if l.get("batch")
    }
    if not wanted:
        return {}
    from backend.web.core import prompt_router as _pr

    return {
        (b["id"], p.get("id")): p
        for b in _pr.batches()
        if b.get("id") in wanted
        for p in b.get("pieces") or []
    }


def cards(now: Optional[float] = None) -> List[dict]:
    """Every question Home holds for the person, as cards (internal acts
    included). [] off the home computer, or when the thread can't be read."""
    now = time.time() if now is None else now
    try:
        from backend.web.core import home as _home
        from backend.web.core import home_link as _link

        if not _link.is_home():
            return []
        entries = list(_home.all_entries())[-ENTRIES:]
    except Exception:  # noqa: BLE001 — no Home here: nothing of its own
        return []
    try:
        pieces = _pieces(entries)
    except Exception:  # noqa: BLE001 — the thread's copies stand in
        pieces = {}
    try:
        from backend.web.core import start_right as _sr
    except Exception:  # noqa: BLE001
        _sr = None  # type: ignore[assignment]
    out: List[dict] = []
    for e in entries:
        try:
            conf = (e.get("reply") or {}).get("confirm") or {}
            if conf.get("state") == "asked" and conf.get("id"):
                out.append(_keyed(_confirm_card(e, conf, now)))
            for leg in e.get("legs") or []:
                piece = pieces.get((leg.get("batch"), leg.get("piece")))
                state = str((piece or leg).get("state") or "")
                if state == "held":
                    choices = list(leg.get("choices") or [])
                    if piece is not None and piece.get("choices") and not choices:
                        from backend.web.core import prompt_router as _pr

                        choices = [
                            {"label": _pr.place_words(c)}
                            for c in piece["choices"]
                            if isinstance(c, dict)
                        ]
                    why = str((piece or leg).get("why") or "")
                    out.append(_held_card(e, leg, choices, why, now))
                elif (
                    state == "waiting"
                    and piece is not None
                    and _sr is not None
                    and leg.get("kind") in ("new", "ticket")
                ):
                    view = _sr.leg_view(piece.get("start"), piece, now)
                    if view and view.get("step") in ("asking", "notes"):
                        card = _interview_card(e, leg, view, now)
                        if card is not None:
                            out.append(_keyed(card))
        except Exception:  # noqa: BLE001 — one odd entry never hides the rest
            continue
    return out
