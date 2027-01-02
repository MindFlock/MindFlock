"""The ticket a session was started from, and where that ticket stands now.

A session started from Incoming work (a Shortcut, Jira, Linear, GitHub
Issues or Asana ticket) remembers its ticket here when it starts
(:func:`remember`, called by ``core.ticket_start``). Its row carries
``ticket`` = ``{source, id, key, name, url, state, moved_at}``
(:func:`row_field`): the pane and the card link straight to the ticket, so
nobody copies an id into the tracker's search box.

While the session lives, :func:`run_loop` asks the tracker for the
ticket's state now and then (one ticket at most every
:data:`CHECK_EVERY_S`, read through the same provider the Incoming list
uses): a ticket someone moved on the board (to In review, Done, back to To
do) shows its new state on the session at the next row poll, no reload,
with ``moved_at`` set so the pane can say it moved.

Stored in ``<config dir>/session_tickets.json``
(``$MINDFLOCK_SESSION_TICKETS_FILE``).
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json, stat_sig

_FileName = "session_tickets.json"
_LOCK = threading.Lock()
#: One ticket is asked about at most this often.
CHECK_EVERY_S = 300.0
#: How often the loop wakes to see whose turn it is.
TICK_S = 60.0


def store_path() -> str:
    env = os.environ.get("MINDFLOCK_SESSION_TICKETS_FILE")
    if env:
        return guard(env, "session tickets")
    return os.path.join(GetConfigDir(), _FileName)


_MEMO: Dict[str, Any] = {"key": None, "data": {}}


def _load() -> Dict[str, dict]:
    """The store, re-read only when the file changed (every row of every
    poll reads it)."""
    path = store_path()
    try:
        st = os.stat(path)
        key = (path,) + stat_sig(st, path)
    except OSError:
        return {}
    if _MEMO["key"] == key:
        return {k: dict(v) for k, v in _MEMO["data"].items()}
    data = read_json(path, {}, expect=dict)
    clean = {k: v for k, v in data.items() if isinstance(v, dict)}
    _MEMO["key"], _MEMO["data"] = key, clean
    return {k: dict(v) for k, v in clean.items()}


def _save(data: Dict[str, dict]) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, data, prefix=".st.")


def _s(v: Any, n: int = 500) -> str:
    return str(v or "")[:n]


def remember(title: str, source: str, story: Any, now: Optional[float] = None) -> None:
    """Note that ``title`` was started from ``story`` on ``source``."""
    if not title or story is None:
        return
    ts = float(now if now is not None else time.time())
    rec = {
        "source": _s(source, 120),
        "id": _s(getattr(story, "id", ""), 120),
        "key": _s(getattr(story, "slug", ""), 120),
        "name": _s(getattr(story, "name", ""), 300),
        "url": _s(getattr(story, "app_url", ""), 1000),
        "state": _s(getattr(story, "state", ""), 120),
        "moved_at": 0.0,
        "checked_at": ts,
    }
    with _LOCK:
        data = _load()
        data[title] = rec
        _save(data)


def set_state(title: str, state: str, now: Optional[float] = None) -> bool:
    """Record ``title``'s ticket state → whether it changed (``moved_at`` is
    stamped then). A state MindFlock itself set (the start move) counts too."""
    ts = float(now if now is not None else time.time())
    with _LOCK:
        data = _load()
        rec = data.get(title)
        if rec is None:
            return False
        rec["checked_at"] = ts
        changed = bool(state) and state != rec.get("state")
        if changed:
            rec["state"] = _s(state, 120)
            rec["moved_at"] = ts
        data[title] = rec
        _save(data)
        return changed


def recheck(title: str) -> None:
    """Ask for ``title``'s ticket state on the loop's next round."""
    with _LOCK:
        data = _load()
        if title in data:
            data[title]["checked_at"] = 0.0
            _save(data)


def get(title: str) -> Optional[dict]:
    with _LOCK:
        rec = _load().get(title)
    return dict(rec) if rec else None


def row_field(title: str) -> Optional[dict]:
    """The row's ``ticket``, or None for a session not started from one."""
    rec = get(title)
    if not rec:
        return None
    return {
        k: rec.get(k)
        for k in ("source", "id", "key", "name", "url", "state", "moved_at")
    }


def rename(old: str, new: str) -> None:
    """A renamed session keeps its ticket (``core.rename_stores``)."""
    with _LOCK:
        data = _load()
        if old not in data:
            return
        data[new] = data.pop(old)
        _save(data)


def forget(title: str) -> None:
    with _LOCK:
        data = _load()
        if data.pop(title, None) is not None:
            _save(data)


def due(titles: List[str], now: Optional[float] = None) -> List[str]:
    """Which of ``titles`` have a ticket not asked about for
    :data:`CHECK_EVERY_S`, oldest first. Pure over the store."""
    ts = float(now if now is not None else time.time())
    with _LOCK:
        data = _load()
    rows = [
        (float(data[t].get("checked_at") or 0.0), t)
        for t in titles
        if t in data and data[t].get("id") and data[t].get("source")
    ]
    return [t for at, t in sorted(rows) if ts - at >= CHECK_EVERY_S]


Fetch = Callable[[str, str], Awaitable[Any]]


async def _default_fetch(source: str, ticket_id: str) -> Any:
    from backend.web.core.ticket_start import find_ticket

    return await find_ticket(source, ticket_id)


async def refresh(
    titles: List[str], fetch: Optional[Fetch] = None, now: Optional[float] = None
) -> List[str]:
    """Ask the tracker about every due ticket of ``titles`` → the titles
    whose ticket moved. A tracker that can't answer (offline, no token, the
    ticket deleted) leaves the state as it was and is asked again later."""
    fetch = fetch or _default_fetch
    moved = []
    for title in due(titles, now):
        rec = get(title) or {}
        try:
            story = await fetch(str(rec.get("source")), str(rec.get("id")))
            state = str(getattr(story, "state", "") or "")
        except Exception:  # noqa: BLE001 — try again next round
            state = ""
        # An empty state only stamps the check (set_state never clears one).
        if set_state(title, state, now):
            moved.append(title)
    return moved


async def run_loop(
    live_titles: Callable[[], List[str]],
) -> None:  # pragma: no cover - timing loop
    """Forever: every :data:`TICK_S`, refresh the due tickets of the live
    sessions. A closed session's record stays (a reopen finds it again)."""
    while True:
        try:
            await refresh(list(live_titles()))
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — the loop never dies
            pass
        await asyncio.sleep(TICK_S)
