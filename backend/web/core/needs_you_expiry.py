"""Needs you cards that leave the list by themselves
(``general.needs_you_expire_days``).

One pass on the server's slow loop (``server._inbox_partials_loop``, every
5 minutes; never per request, never a model call), at most
:data:`MAX_PER_PASS` cards a pass:

* A finished card (:data:`EXPIRING`: ``review``, "Ready to check"; and
  ``finished``, "changed, not committed yet") that nobody touched for the
  set number of days (:data:`DEFAULT_DAYS` when unset) leaves Needs you.
* Any card whose session is closed or gone leaves at once.
* Nothing else leaves while its session lives: a permission, a question,
  a failure, a person's to-do, MindFlock's own questions.
* ``0`` turns all of it off: nothing leaves by itself.

**Touched** is any action pressed on the card — Yes, No, Open session, an
extra (``POST /api/decisions/{id}/{op}``, :func:`touched`) — or an answer
written down for it (``POST /api/decisions/answers`` with ``card``). The
clock then runs from the touch, not from when the card came. Review and
finished cards have no snooze (only a to-do has one, and a to-do never
expires while its session lives).

Leaving is :func:`decisions.dismiss` — the same as a person's "Leave it
closed" — and nothing else: the work, its branch and its folder are
untouched, and a "Ready to check" card's verdict stays ``open`` (not
reviewed; never "looks good"). Each card put away is one log line (which
session, what kind, how old) and one record here (:func:`put_away_of`, the
session's own mark that nobody looked). A new finish makes a new card (its
id holds the finish time), so a card put away never hides later work.

The count the list shows once (:func:`notice`, ``GET /api/decisions``
``put_away_notice``) stays until :func:`notice_seen`
(``POST /api/needs-you/put-away-notice/seen``), like Recently closed's
``removed_notice``.

The store is ``needs_you_expiry.json`` in MindFlock's home (core.made_by_us).
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

#: Days a finished card waits untouched when ``general.needs_you_expire_days``
#: is unset.
DEFAULT_DAYS = 3

#: The kinds of card the age rule puts away: "finished, does it look right?".
EXPIRING = frozenset({"review", "finished"})

#: Cards put away in one pass, at most; the rest wait for the next.
MAX_PER_PASS = 50

#: A touch or a put-away record is kept this long, and this many at most.
KEEP_S = 90 * 86400.0
MAX_KEPT = 2000

STORE = "needs_you_expiry.json"

#: Why a card was put away.
OLD = "old"
CLOSED = "closed"

_LOCK = threading.Lock()


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / STORE
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / STORE
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load() -> dict:
    path = _store_path()
    data: dict = {}
    if path is not None:
        try:
            got = json.loads(path.read_text("utf-8"))
            data = got if isinstance(got, dict) else {}
        except Exception:  # noqa: BLE001 — missing or unreadable: start empty
            data = {}
    for k in ("touched", "put_away"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    if not isinstance(data.get("notice"), dict):
        data["notice"] = {}
    return data


def _save(data: dict) -> None:
    path = _store_path()
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps(data, indent=1))
    except Exception:  # noqa: BLE001 — the next pass tries again
        pass


def _stamp(rec) -> float:
    if isinstance(rec, dict):
        rec = rec.get("at")
    try:
        return float(rec or 0)
    except (TypeError, ValueError):
        return 0.0


def _prune(data: dict, now: float) -> None:
    for k in ("touched", "put_away"):
        kept = {i: v for i, v in data[k].items() if now - _stamp(v) <= KEEP_S}
        if len(kept) > MAX_KEPT:
            newest = sorted(kept, key=lambda i: _stamp(kept[i]))[-MAX_KEPT:]
            kept = {i: kept[i] for i in newest}
        data[k] = kept


def days() -> int:
    """``general.needs_you_expire_days``: unset = :data:`DEFAULT_DAYS`, ``0``
    = off. Never raises."""
    try:
        from backend.config import settings as _settings

        val = getattr(_settings.load_settings().general, "needs_you_expire_days")
    except Exception:  # noqa: BLE001 — unreadable settings: the default
        val = None
    if val is None:
        return DEFAULT_DAYS
    try:
        return max(0, int(val))
    except (TypeError, ValueError):
        return DEFAULT_DAYS


def touched(card_id: str, now: Optional[float] = None) -> None:
    """A person acted on the card ``card_id``: its clock starts again."""
    if not card_id:
        return
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        data["touched"][str(card_id)] = now
        _prune(data, now)
        _save(data)


def _title(card: dict) -> str:
    s = card.get("session")
    return str((s or {}).get("title") or "") if isinstance(s, dict) else ""


def plan(
    cards: Iterable[dict],
    live: Iterable[str],
    now: float,
    n_days: int,
    touches: Dict[str, float],
) -> List[Tuple[dict, str]]:
    """Which of ``cards`` leave now → ``[(card, OLD | CLOSED)]``, at most
    :data:`MAX_PER_PASS`. ``live``: the titles of the sessions that exist
    (a closed session is not among them); ``touches``: card id → when a
    person last acted on it. Pure: reads nothing else."""
    if n_days <= 0:
        return []
    alive = set(live)
    limit = n_days * 86400.0
    out: List[Tuple[dict, str]] = []
    for c in cards:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        title = _title(c)
        if title and title not in alive:
            out.append((c, CLOSED))
        elif str(c.get("kind") or "") in EXPIRING:
            try:
                since = float(c.get("since") or 0)
            except (TypeError, ValueError):
                since = 0.0
            ref = max(since, float(touches.get(str(c["id"])) or 0))
            if ref > 0 and now - ref > limit:
                out.append((c, OLD))
        if len(out) >= MAX_PER_PASS:
            break
    return out


def _age_words(seconds: float) -> str:
    d = seconds / 86400.0
    if d >= 1:
        return "%d days" % int(d) if int(d) != 1 else "1 day"
    h = int(seconds // 3600)
    return "%d hours" % h if h != 1 else "1 hour"


def _log(title: str, kind: str, why: str, age: str) -> None:
    try:
        from backend import log

        if log.InfoLog is not None:
            log.InfoLog.Printf(
                "needs you: put away a %s card of %s (%s old%s)",
                kind,
                title or "no session",
                age,
                ", its session is closed" if why == CLOSED else ", untouched",
            )
    except Exception:  # noqa: BLE001 — the card is put away all the same
        pass


def _live_titles() -> List[str]:
    from backend.web.core import events as _events

    titles = [
        str(r.get("title") or "")
        for r in _events.sessions_snapshot()
        if isinstance(r, dict)
    ]
    try:
        from backend.web.core import pending as _pending

        titles += [str(r.get("title") or "") for r in _pending.rows()]
    except Exception:  # noqa: BLE001 — a queued start is still a session
        pass
    return [t for t in titles if t]


def run_pass(now: Optional[float] = None) -> dict:
    """One pass → ``{"old": n, "closed": n, "skipped": why}``. Skipped
    (nothing put away) while the setting is 0 and while the list is not
    complete (a source unread, or the session rows not published yet): a
    card is never put away on what MindFlock could not see."""
    from backend.web.core import decisions as _decisions

    now = time.time() if now is None else now
    out = {"old": 0, "closed": 0, "skipped": ""}
    n_days = days()
    if n_days <= 0:
        out["skipped"] = "off"
        return out
    gaps: List[str] = []
    cards = _decisions.decisions(gaps=gaps)
    if gaps:
        out["skipped"] = "incomplete: " + ", ".join(gaps)
        return out
    live = _live_titles()
    with _LOCK:
        data = _load()
        todo = plan(cards, live, now, n_days, data["touched"])
        if not todo:
            return out
        for card, why in todo:
            cid = str(card["id"])
            _decisions.dismiss(cid, now=now)
            if cid in data["put_away"]:
                # Back after its dismissal was forgotten: away again,
                # counted and logged once only.
                continue
            since = float(card.get("since") or 0)
            age = _age_words(now - since) if since else "unknown"
            title = _title(card)
            kind = str(card.get("kind") or "")
            _log(title, kind, why, age)
            data["put_away"][cid] = {
                "at": now,
                "session": title,
                "kind": kind,
                "since": since,
                "why": why,
            }
            out[why] += 1
        if out["old"] or out["closed"]:
            n = data["notice"]
            n["old"] = int(n.get("old") or 0) + out["old"]
            n["closed"] = int(n.get("closed") or 0) + out["closed"]
            n["days"] = n_days
            n["at"] = now
        _prune(data, now)
        _save(data)
    return out


def put_away_of(title: str) -> List[dict]:
    """The cards of session ``title`` that left by themselves, oldest first
    (``{at, kind, since, why}``): its mark that nobody looked at them."""
    with _LOCK:
        data = _load()
    got = [
        {k: v.get(k) for k in ("at", "kind", "since", "why")}
        for v in data["put_away"].values()
        if isinstance(v, dict) and v.get("session") == title
    ]
    return sorted(got, key=lambda v: _stamp(v))


def rename_session(old: str, new: str) -> None:
    """Session ``old`` is now ``new``: its put-away records follow."""
    if not old or not new or old == new:
        return
    with _LOCK:
        data = _load()
        moved = False
        for v in data["put_away"].values():
            if isinstance(v, dict) and v.get("session") == old:
                v["session"] = new
                moved = True
        if moved:
            _save(data)


def _cards(n: int) -> str:
    return "1 card" if n == 1 else "%d cards" % n


def notice() -> Optional[dict]:
    """The cards put away by themselves since the person last saw it →
    ``{"count", "old", "closed", "at", "words"}``, or None."""
    with _LOCK:
        n = _load()["notice"]
    try:
        old, closed = int(n.get("old") or 0), int(n.get("closed") or 0)
        at, d = float(n.get("at") or 0), int(n.get("days") or DEFAULT_DAYS)
    except (TypeError, ValueError):
        return None
    if old + closed <= 0:
        return None
    parts = []
    if old:
        parts.append(
            "%s older than %s"
            % (
                "1 finished card" if old == 1 else "%d finished cards" % old,
                "1 day" if d == 1 else "%d days" % d,
            )
        )
    if closed:
        parts.append("%s of closed sessions" % _cards(closed))
    words = "%s %s put away" % (
        " and ".join(parts),
        "was" if old + closed == 1 else "were",
    )
    return {
        "count": old + closed,
        "old": old,
        "closed": closed,
        "at": at,
        "words": words,
    }


def notice_seen() -> bool:
    """The person saw the notice: it goes → whether there was one."""
    with _LOCK:
        data = _load()
        had = bool(
            int(data["notice"].get("old") or 0) + int(data["notice"].get("closed") or 0)
        )
        if had:
            data["notice"] = {}
            _save(data)
    return had
