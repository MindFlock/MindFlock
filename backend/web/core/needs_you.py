"""Needs you is one list: four groups, one count, and Your answers (T-173).

:mod:`backend.web.core.decisions` builds the cards (every one carries its
``band``); this module says what the list as a whole says, the same way to
every reader — the lower bar's tab and its tooltip, the bell's first line,
the list head and its group headings, the page head, the OS badge, the
phone's pill and ``mindflock status`` (SPEC §6.4):

* :func:`overview` → ``{count, counts, groups, head, parts}``: ``count`` is
  every card in the four groups (THE number); ``groups`` the four in their
  order, each ``{id, band, heading, short, count}``; ``parts`` "5 waiting ·
  3 stopped · 3 to check · 1 from your list" (a group with nothing left
  out); ``head`` "Needs you 12 · 5 waiting · …". ``GET /api/decisions``
  serves it beside the cards, so nobody counts for themselves.
* :func:`decorate` adds the two fields a list row needs to every card:
  ``short`` (the row's few words, "Agent closed") and ``ref`` (what the card
  is about — ``session:<title>``, ``todo:<id>``, ``unattended:<key>``, else
  ``card:<id>`` — so a reader can find its own drawing of the same card).
* **Your answers** (SPEC §6.3): every answer, what was said, to which
  session, what came of it and when, kept on the server (``answers.json``)
  so the desktop and the phone list the same record. :func:`record_card`
  writes one for an answer given through ``POST /api/decisions/{id}/{op}``;
  :func:`record` takes one the web gave through another endpoint;
  :func:`mark_undone` marks one taken back. (A session's own History, in its
  menu, is another thing and never shares this name.)

The group words come from the one words table (``backend/words.py``
``GROUPS``), never typed here.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from backend import words as _words

__all__ = [
    "ANSWERS_KEEP",
    "ANSWERS_KEEP_S",
    "answers",
    "decorate",
    "groups",
    "head_words",
    "mark_undone",
    "overview",
    "parts_words",
    "record",
    "record_card",
    "ref_of",
    "short_of",
]

#: The four groups in the list's order: the words table's, by band.
_GROUPS: List[dict] = list(_words.GROUPS.values())
#: The bands in that order (core.decisions ``BANDS`` is the same order).
BAND_ORDER = tuple(g["band"] for g in _GROUPS)


# --------------------------------------------------------------------------- #
# The one count and its parts
# --------------------------------------------------------------------------- #
def _counts(cards: List[dict]) -> Dict[str, int]:
    out = {b: 0 for b in BAND_ORDER}
    for c in cards:
        band = str(c.get("band") or "")
        if band in out:
            out[band] += 1
    return out


def groups(counts: Dict[str, int]) -> List[dict]:
    """The four groups, always all four and in the list's order:
    ``{id, band, heading, short, count}``."""
    return [
        {
            "id": g["id"],
            "band": g["band"],
            "heading": g["word"],
            "short": g["short"],
            "count": int(counts.get(g["band"], 0) or 0),
        }
        for g in _GROUPS
    ]


def parts_words(counts: Dict[str, int]) -> str:
    """ "5 waiting · 3 stopped · 3 to check · 1 from your list": a group with
    nothing left out; "" when the list is empty."""
    return " · ".join(
        "%d %s" % (g["count"], g["short"]) for g in groups(counts) if g["count"]
    )


def head_words(counts: Dict[str, int]) -> str:
    """The page head and the tab's tooltip: "Needs you 12 · 5 waiting · 3
    stopped · 3 to check · 1 from your list"; "Needs you 0" when empty."""
    total = sum(int(counts.get(b, 0) or 0) for b in BAND_ORDER)
    parts = parts_words(counts)
    return "Needs you %d" % total + (" · " + parts if parts else "")


def overview(cards: List[dict]) -> dict:
    """``{count, counts, groups, head, parts}`` for ``cards`` (the built
    list: one card per session already)."""
    counts = _counts(cards)
    return {
        "count": sum(counts.values()),
        "counts": counts,
        "groups": groups(counts),
        "head": head_words(counts),
        "parts": parts_words(counts),
    }


# --------------------------------------------------------------------------- #
# What a list row says
# --------------------------------------------------------------------------- #
#: The row's few words per kind, where the headline is long or says the
#: details rather than what kind of thing waits.
_SHORT = {
    "agent_closed": _words.state_word("offline"),
    "sign_in": _words.wait_word("signin"),
    "couldnt_start": "Couldn't start",
    "review": "Ready to review",
    "ready_for_pr": "Ready for a PR",
    "finished": "Finished, not committed",
    "failed_stop": "A stop failed",
    "followup": "A follow-up came back",
    "verify": "Verify waits on you",
    "checks": "Its checks failed",
    "pr_checks": "The PR's checks failed",
    "branch_moved": "The branch moved",
    "budget": "Reached its budget",
    "overlap": "2 sessions change one file",
    "finish_line": "A finish line to agree to",
    "unsent": "Did your message arrive?",
}

#: How long a row's words may be before they are cut (at a word).
SHORT_MAX = 40


def _clip(text: str, limit: int = SHORT_MAX) -> str:
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:·—-")
    return (cut or text[: limit - 1]) + "…"


def short_of(card: dict) -> str:
    """The list row's few words for ``card`` ("Agent closed", "Ready to
    review", "Approve: publish 2.4"); else its headline, cut at a word."""
    kind = str(card.get("kind") or "")
    # The card decided its session's line (core.decisions ``session_line``):
    # the list row says the same words as the sidebar and the phone, so it
    # is never calmer than the card ("PR didn't open", "Landed").
    said = card.get("line") if isinstance(card.get("line"), dict) else None
    if (
        kind == "review"
        and card.get("topic")
        and (said or {}).get("state", "review") == "review"
    ):
        # What is ready, not that something is ("CSV export with a
        # background job"): the group's heading already says "To check".
        return _clip(str(card["topic"]))
    if said and said.get("word"):
        return _clip(str(said["word"]))
    if kind == "scheduled_failure":
        head = str(card.get("headline") or "")
        return (
            "Scheduled run did not start"
            if "did not start" in head
            else "Scheduled run failed"
        )
    if kind == "failed_stop" and card.get("run_by"):
        # A run nobody pressed: which kind of run, as its headline says.
        from backend.web.core.unattended import BY_WORDS

        by = BY_WORDS.get(str(card["run_by"]), "automatic")
        return "%s run failed" % by.capitalize()
    if kind == "approval":
        yes = card.get("yes") if isinstance(card.get("yes"), dict) else {}
        if str(yes.get("label") or "").startswith("Approve"):
            return _clip(str(yes.get("label")))
    if kind in _SHORT:
        return _SHORT[kind]
    if kind == "paused":
        # "Paused before “Push”: you asked it to stop there" — where, not the
        # why cut mid-sentence.
        return _clip(str(card.get("headline") or "").split(": ", 1)[0])
    return _clip(str(card.get("headline") or "")) or "Waits on you"


def ref_of(card: dict) -> str:
    """What the card is about, for a reader that draws its own copy of it:
    ``session:<title>`` (one card per session), ``todo:<id>``,
    ``unattended:<key>``, else ``card:<id>``."""
    title = str((card.get("session") or {}).get("title") or "")
    if title:
        return "session:" + title
    key = str(card.get("_key") or "")
    for prefix in ("todo:", "unattended:"):
        if key.startswith(prefix):
            return prefix + key[len(prefix) :].split("@", 1)[0]
    return "card:" + str(card.get("id") or "")


def decorate(card: dict) -> dict:
    """``card`` with its row words (``short``) and what it is about
    (``ref``) added. A new dict; the card is left as it was."""
    return dict(card, short=short_of(card), ref=ref_of(card))


# --------------------------------------------------------------------------- #
# Your answers: kept on the server
# --------------------------------------------------------------------------- #
#: The record keeps this many answers, newest first, for this long.
ANSWERS_KEEP = 500
ANSWERS_KEEP_S = 30 * 86400.0
#: The longest text a field of an answer keeps.
_FIELD_MAX = 400

_LOCK = threading.Lock()
_ANSWERS: List[dict] = []
_LOADED: List[Optional[str]] = [None]


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "answers.json"
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / "answers.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load_locked() -> Optional[Path]:
    path = _store_path()
    where = str(path) if path else ""
    if _LOADED[0] == where:
        return path
    _LOADED[0] = where
    _ANSWERS.clear()
    if path is None:
        return None
    try:
        data = json.loads(path.read_text("utf-8"))
        for a in data.get("answers") or []:
            if isinstance(a, dict) and a.get("id") and a.get("said"):
                _ANSWERS.append(a)
    except Exception:  # noqa: BLE001 — missing or unreadable: none yet
        pass
    return path


def _save_locked(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        atomic_write_text(path, json.dumps({"answers": _ANSWERS}, indent=1))
    except Exception:  # noqa: BLE001 — memory still holds it
        pass


def _text(value, limit: int = _FIELD_MAX) -> str:
    return " ".join(str(value or "").split())[:limit]


def record(
    *,
    said: str,
    card: str = "",
    ref: str = "",
    kind: str = "",
    session: str = "",
    subject: str = "",
    asked: str = "",
    outcome: str = "",
    note: str = "",
    op: str = "",
    source: str = "web",
    now: Optional[float] = None,
    card_obj: Optional[dict] = None,
) -> Optional[dict]:
    """Write one answer down → the entry (None when ``said`` is empty).
    An answer about a project is also kept with it (core.projects
    ``note_decision``, with ``card_obj`` the card it was given on), and the
    entry says which project (``project: {id, name, statement}``)."""
    said = _text(said, 160)
    if not said:
        return None
    now = time.time() if now is None else float(now)
    entry = {
        "id": uuid.uuid4().hex[:12],
        "at": now,
        "card": _text(card, 80),
        "ref": _text(ref, 200),
        "kind": _text(kind, 40),
        "session": _text(session, 200),
        "subject": _text(subject, 200),
        "asked": _text(asked),
        "said": said,
        "outcome": _text(outcome),
        "note": _text(note, 2000),
        "op": _text(op, 40),
        "source": _text(source, 20) or "web",
        "undone": False,
    }
    try:
        from backend.web.core import projects as _projects

        line = _projects.note_decision(entry, card_obj)
        if line:
            entry["project"] = line
    except Exception:  # noqa: BLE001 — the answer is written down regardless
        pass
    with _LOCK:
        path = _load_locked()
        keep = [a for a in _ANSWERS if now - float(a.get("at") or 0) < ANSWERS_KEEP_S]
        _ANSWERS[:] = ([entry] + keep)[:ANSWERS_KEEP]
        _save_locked(path)
    return dict(entry)


def _said_for(card: dict, op: str) -> str:
    """The words of the button that made ``op`` on ``card``."""
    for btn in (card.get("yes"), card.get("no")):
        if isinstance(btn, dict) and btn.get("op") == op:
            return str(btn.get("label") or "")
    for x in card.get("extras") or []:
        if isinstance(x, dict) and x.get("op") == op:
            return str(x.get("label") or "")
    choice = card.get("choice") if isinstance(card.get("choice"), dict) else {}
    for opt in choice.get("options") or []:
        if isinstance(opt, dict) and opt.get("op") == op:
            return str(opt.get("label") or "")
    return {"yes": "Yes", "no": "No"}.get(op, op)


def record_card(
    card: dict,
    op: str,
    *,
    note: str = "",
    outcome: str = "",
    source: str = "web",
    now: Optional[float] = None,
) -> Optional[dict]:
    """Write down an answer given on a server card (``POST
    /api/decisions/{id}/{op}``): the button's words, the card's session and
    headline, the effect the button promised (or the server's outcome)."""
    effect = ""
    for btn in (card.get("yes"), card.get("no")):
        if isinstance(btn, dict) and btn.get("op") == op:
            effect = str(btn.get("effect") or "")
    return record(
        said=_said_for(card, op),
        card=str(card.get("id") or ""),
        ref=ref_of(card),
        kind=str(card.get("kind") or ""),
        session=str((card.get("session") or {}).get("title") or ""),
        subject=str(card.get("subject") or ""),
        asked=str(card.get("headline") or ""),
        outcome=outcome or effect,
        note=note,
        op=op,
        source=source,
        now=now,
        card_obj=card,
    )


def answers(limit: int = 200) -> List[dict]:
    """The record, newest first (at most ``limit``). Each answer about a
    project says which (``project``), and the newest say what came after
    them (``after: [{text, state: done|now|next, at?}]``, core.projects
    ``answers_after``: from the route and the project's facts only)."""
    with _LOCK:
        _load_locked()
        out = [dict(a) for a in _ANSWERS[: max(0, int(limit))]]
    try:
        from backend.web.core import projects as _projects

        _projects.answers_after(out)
    except Exception:  # noqa: BLE001
        pass
    return out


def mark_undone(card: str) -> bool:
    """Mark the newest answer to ``card`` (a card id, or the web's own card
    key) as taken back. False when there is none."""
    card = str(card or "")
    if not card:
        return False
    with _LOCK:
        path = _load_locked()
        hit = next(
            (a for a in _ANSWERS if a.get("card") == card and not a.get("undone")),
            None,
        )
        if hit is None:
            return False
        hit["undone"] = True
        _save_locked(path)
    try:
        from backend.web.core import projects as _projects

        _projects.note_undone(str(hit.get("id") or ""))
    except Exception:  # noqa: BLE001
        pass
    return True
