"""While you were away: four numbers after an absence (SPEC §6.4.1, T-183).

An absence is 30 minutes or more with no input from the person on any of
their MindFlock windows or phones. The web and the phone page say so
(``POST /api/away/here``) on the person's own key presses, clicks, taps and
scrolls; an agent, a schedule or a poll never calls it, so nothing they do
counts as the person being there. :func:`note_input` keeps the last such
moment and, when it ends a gap of :data:`AWAY_S` or more, the absence it
ended.

:func:`summary` (``GET /api/away``) says what happened in that absence, the
same four numbers to every window and phone:

* **finished**: the cards to check that came in while away (none about
  merged work: core.decisions hands those out to no screen), the sessions
  that landed while away with their work done, and the work checked live
  while away, as plain rows: one number for the web and the phone alike;
* **stopped**: the cards of the stopped or failing group that came in while
  away (one that already waited before is in the list, not here);
* **need**: the whole Needs you list, its one count (core.needs_you) and how
  long its oldest card has waited;
* **running**: the sessions working now, by the lower bar's own rule
  (:func:`fleet_bucket`, the same as the web's ``fleetBucket`` and the
  phone's ``bucket``) over every row of the session list: sessions on your
  other computers and sessions with no route count too, so the strip's
  "still running" and the bar's "N working" agree (judge 8 daily, finding 1).

Each number is ``len(rows)`` of the rows it serves (need's rows are the list
itself), so a number never says more than its list can show. The strip shows
while the person is still away (no input yet) and for :data:`SHOW_S` after
they came back, and only when something changed in that time.

What is kept (``away.json``): when the last input was, the last absence
(start, end) and the sessions that landed, each as ``{session, at}`` for
:data:`LANDED_KEEP_S`. Only what kind of thing happened and when: nothing a
session said or showed is stored here.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

from backend import words as _words

__all__ = [
    "AWAY_S",
    "FILTERS",
    "LANDED_KEEP_S",
    "SHOW_S",
    "absence",
    "fleet_bucket",
    "note_input",
    "note_landed",
    "subscribe",
    "summary",
]

#: No input for this long is an absence (SPEC §6.4.1: 30 minutes or more).
AWAY_S = 30 * 60.0
#: An absence that ended (the person came back) stays on the strip this long,
#: unless it is put away first (✕, or leaving Needs you).
SHOW_S = 60 * 60.0
#: How long a landing is remembered.
LANDED_KEEP_S = 3 * 86400.0
#: The most landings kept.
LANDED_MAX = 500
#: Input is written to disk at most this often (an absence ending, always).
_WRITE_EVERY_S = 60.0

#: The four filters, in the strip's order (``#needs-you/away/<filter>``).
FILTERS = ("finished", "stopped", "need", "running")

_LOCK = threading.Lock()
_STATE: Dict[str, object] = {"last_input": 0.0, "absence": None, "landed": []}
_LOADED: List[Optional[str]] = [None]
_WRITTEN: List[float] = [0.0]
_UNSUB: List[Optional[Callable[[], None]]] = [None]


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "away.json"
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / "away.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _num(v) -> float:
    try:
        return float(v or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _load_locked() -> Optional[Path]:
    path = _store_path()
    where = str(path) if path else ""
    if _LOADED[0] == where:
        return path
    _LOADED[0] = where
    _STATE.update(last_input=0.0, absence=None, landed=[])
    _WRITTEN[0] = 0.0
    if path is None:
        return None
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001 — missing or unreadable: nothing yet
        return path
    if not isinstance(data, dict):
        return path
    _STATE["last_input"] = _num(data.get("last_input"))
    a = data.get("absence")
    if isinstance(a, dict) and _num(a.get("start")) > 0:
        _STATE["absence"] = {"start": _num(a.get("start")), "end": _num(a.get("end"))}
    _STATE["landed"] = [
        {"session": str(x.get("session")), "at": _num(x.get("at"))}
        for x in data.get("landed") or []
        if isinstance(x, dict) and x.get("session") and _num(x.get("at")) > 0
    ]
    return path


def _save_locked(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        atomic_write_text(
            path,
            json.dumps(
                {
                    "last_input": _STATE["last_input"],
                    "absence": _STATE["absence"],
                    "landed": _STATE["landed"],
                },
                indent=1,
            ),
        )
        _WRITTEN[0] = time.time()
    except Exception:  # noqa: BLE001 — memory still holds it
        pass


# --------------------------------------------------------------------------- #
# Input, absences, landings
# --------------------------------------------------------------------------- #
def note_input(now: Optional[float] = None) -> Optional[dict]:
    """The person put input into one of their windows or phones at ``now``.
    Returns the absence this input ended (``{start, end}``), else None."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        path = _load_locked()
        last = _num(_STATE["last_input"])
        ended = None
        if last > 0 and now - last >= AWAY_S:
            ended = {"start": last, "end": now}
            _STATE["absence"] = ended
        if now > last:
            _STATE["last_input"] = now
        if ended is not None or last <= 0 or now - _WRITTEN[0] >= _WRITE_EVERY_S:
            _save_locked(path)
        return dict(ended) if ended else None


def note_landed(title: str, at: Optional[float] = None, short: str = "") -> None:
    """``title``'s work landed (its PR merged) at ``at``. ``short``: what the
    strip says instead of "Landed" (``core.work_open_driver``'s "Checked
    live, it works": a live check that passed with no card; such an entry is
    shown even once its session is closed)."""
    title = str(title or "")
    if not title:
        return
    at = time.time() if at is None else float(at)
    with _LOCK:
        path = _load_locked()
        keep = [
            x
            for x in _STATE["landed"]  # type: ignore[union-attr]
            if at - _num(x.get("at")) < LANDED_KEEP_S and x.get("session") != title
        ]
        keep.append(
            {"session": title, "at": at, **({"short": short[:80]} if short else {})}
        )
        _STATE["landed"] = keep[-LANDED_MAX:]
        _save_locked(path)


def _on_event(env: dict) -> None:
    try:
        if env.get("event") == "session.pr_state_changed":
            if str(env.get("new") or "").upper() == "MERGED":
                note_landed(str(env.get("session") or ""), _num(env.get("ts")) or None)
    except Exception:  # noqa: BLE001 — a subscriber never breaks the bus
        pass


def subscribe() -> None:
    """Tap the bus for landings (idempotent); the lifespan calls it."""
    if _UNSUB[0] is None:
        from backend.web.core import events as _events

        _UNSUB[0] = _events.BUS.subscribe(_on_event)


def absence(now: Optional[float] = None) -> Optional[dict]:
    """The absence the strip is about: ``{start, end, back}``. ``back`` False
    while the person is still away (no input for :data:`AWAY_S`; ``end`` is
    then ``now``); True once they came back, for :data:`SHOW_S`. None when
    there is none."""
    now = time.time() if now is None else float(now)
    with _LOCK:
        _load_locked()
        last = _num(_STATE["last_input"])
        a = _STATE["absence"]
    if last > 0 and now - last >= AWAY_S:
        return {"start": last, "end": now, "back": False}
    if isinstance(a, dict) and now - _num(a.get("end")) < SHOW_S:
        return {"start": _num(a.get("start")), "end": _num(a.get("end")), "back": True}
    return None


def _landed() -> List[dict]:
    with _LOCK:
        _load_locked()
        return [dict(x) for x in _STATE["landed"]]  # type: ignore[union-attr]


# --------------------------------------------------------------------------- #
# The four numbers
# --------------------------------------------------------------------------- #
def fleet_bucket(row: dict) -> str:
    """Which of the lower bar's counts ``row`` is in: ``working``,
    ``queued``, ``held``, ``asleep`` or ``""``. The one rule for "working",
    step for step the web's ``fleetBucket`` (bars/items/fleet/fleetItemModel)
    and the phone's ``bucket`` (mobile-flock.js): a session shared to you
    from someone else's computer is theirs; one on your other computer that
    did not answer its last ask is not known; a start waiting in the launch
    gate is queued; a row still being made otherwise is nothing yet; a
    worker its lead holds is held; then the agent's own activity."""
    if not isinstance(row, dict) or row.get("peer_share"):
        return ""
    # Another computer's session whose computer did not answer its last ask
    # (core.remote merged_instances): what it does now is not known.
    if row.get("device") and row.get("device_quiet"):
        return ""
    if row.get("waiting_for_memory"):
        return "queued"
    if row.get("pending"):
        return ""
    order = row.get("order")
    if isinstance(order, dict) and order.get("state") == "held":
        return "held"
    if row.get("activity") == "working":
        return "working"
    if row.get("sleeping"):
        return "asleep"
    return ""


def _title(card: dict) -> str:
    return str((card.get("session") or {}).get("title") or "")


def _card_row(card: dict) -> dict:
    from backend.web.core import needs_you as _needs_you

    return {
        "card": str(card.get("id") or ""),
        "session": _title(card),
        "subject": str(card.get("subject") or ""),
        "short": _needs_you.short_of(card),
        "glyph": str(card.get("glyph") or ""),
        "at": _num(card.get("since")),
    }


def summary(
    cards: Iterable[dict],
    rows: Iterable[dict],
    *,
    now: Optional[float] = None,
    landed: Optional[Iterable[dict]] = None,
    away: Optional[dict] = None,
    work: Optional[Iterable[dict]] = None,
) -> dict:
    """``GET /api/away``. ``cards``: the Needs you list as built
    (core.decisions, one per session, in the list's order); ``rows``: the
    session rows (this computer's and your other computers', as
    ``GET /api/instances`` lists them). ``{away: false}`` when there is no absence to tell, or
    nothing changed in it; else ``{away: true, id, start, end, back,
    finished, stopped, need, running}``, each of the four ``{count, rows}``
    (need: ``{count, oldest}``, its rows are the list). ``work``: every
    piece of work, done ones too (``GET /api/work-open?done=1``'s items):
    one checked live during the absence is a finished row, once per session,
    as the web counted it on its own (AwayStrip withCheckedLive), so every
    screen reads the same number from here."""
    now = time.time() if now is None else float(now)
    a = absence(now) if away is None else away
    if not a:
        return {"away": False}
    start, end = _num(a.get("start")), _num(a.get("end"))
    cards = [c for c in cards if isinstance(c, dict)]
    rows = [r for r in rows if isinstance(r, dict)]
    local = [r for r in rows if not r.get("device") and not r.get("pending")]
    titles = {str(r.get("title") or "") for r in local}

    def inside(t: float) -> bool:
        return start <= t <= end

    finished = [
        _card_row(c)
        for c in cards
        if c.get("band") == "to_check" and inside(_num(c.get("since")))
    ]
    with_card = {r["session"] for r in finished if r["session"]}
    work_of = {
        str(r.get("title") or ""): r.get("work")
        for r in local
        if isinstance(r.get("work"), dict)
    }
    for x in sorted(
        _landed() if landed is None else landed, key=lambda x: _num(x.get("at"))
    ):
        t = str(x.get("session") or "")
        short = str(x.get("short") or "")
        # Merged is not done (wave 1.28): a merge whose work still waits for
        # its deploy or live check has not finished anything yet.
        if not short and (work_of.get(t) or {}).get("stage") not in (None, "done"):
            continue
        if (t in titles or short) and t not in with_card and inside(_num(x.get("at"))):
            with_card.add(t)
            finished.append(
                {
                    "card": "",
                    "session": t,
                    "subject": t,
                    "short": short or _words.state_word("landed"),
                    "glyph": "st-landed",
                    "at": _num(x.get("at")),
                }
            )
    # Checked live while away: the work is done (merged is not done, wave
    # 1.28; a live check that works is).
    for i in sorted(
        (i for i in work or () if isinstance(i, dict)),
        key=lambda i: _num(i.get("since")),
    ):
        t = str(i.get("title") or "")
        line = str(i.get("line") or "")
        if not t or t in with_card or i.get("stage") != "done":
            continue
        if not line.lower().startswith("checked live"):
            continue
        if not inside(_num(i.get("since"))):
            continue
        with_card.add(t)
        finished.append(
            {
                "card": "",
                "session": t,
                "subject": t,
                "short": line,
                "glyph": "st-landed",
                "at": _num(i.get("since")),
            }
        )
    stopped = [
        _card_row(c)
        for c in cards
        if c.get("band") == "trouble" and inside(_num(c.get("since")))
    ]
    running = [
        {
            "card": "",
            "session": str(r.get("title") or ""),
            "subject": str(r.get("title") or ""),
            "short": _words.state_word("working"),
            "glyph": "st-working",
            "at": 0.0,
        }
        for r in rows
        if r.get("title") and fleet_bucket(r) == "working"
    ]
    new_asks = sum(1 for c in cards if inside(_num(c.get("since"))))
    if not (finished or stopped or new_asks):
        return {"away": False}
    from backend.web.core import needs_you as _needs_you

    waits = [_num(c.get("since")) for c in cards if _num(c.get("since")) > 0]
    return {
        "away": True,
        "id": "%d" % int(start),
        "start": start,
        "end": end,
        "back": bool(a.get("back")),
        "finished": {"count": len(finished), "rows": finished},
        "stopped": {"count": len(stopped), "rows": stopped},
        "need": {
            "count": _needs_you.overview(cards)["count"],
            "oldest": min(waits) if waits else None,
        },
        "running": {"count": len(running), "rows": running},
    }


def current(now: Optional[float] = None) -> dict:
    """:func:`summary` over the live server's list and rows."""
    from backend.web.core import decisions as _decisions

    now = time.time() if now is None else float(now)
    a = absence(now)
    if not a:
        return {"away": False}
    return summary(
        _decisions.decisions(), _session_rows(), now=now, away=a, work=_work_items()
    )


def _work_items() -> List[dict]:
    """Every piece of work, done ones too: ``GET /api/work-open?done=1``'s
    items, from the same call ([] when it can't be read: the strip counts
    without it)."""
    try:
        from backend.web.core import work_open as _work_open

        return list(_work_open.listing(with_done=True)["items"])
    except Exception:  # noqa: BLE001 — the numbers without checked-live rows
        return []


def _session_rows() -> List[dict]:
    """The session list as ``GET /api/instances`` serves it, for the counts:
    this computer's rows (with a wake that just happened) and your other
    computers' (without a copy a move is still making of a session here)."""
    from backend.web.core import events as _events

    rows = _events.sessions_snapshot()
    try:
        from backend.web.core import sleep as _sleep

        _sleep.overlay(rows)
    except Exception:  # noqa: BLE001 — the rows as the tick left them
        pass
    try:
        from backend.web.core import remote as _remote

        rows += _remote.without_arriving_copies(_remote.merged_instances(), rows)
    except Exception:  # noqa: BLE001 — no other computers: this one's rows
        pass
    return rows
