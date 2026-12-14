"""Which sessions have work Ready to check: the row field ``ready_to_check``.

To-do's "Ready to check" lists open check cards (``addons/todo/review.py``),
and the top bar and the phone count them ("3 to check", the badge's
``ready``). The sessions themselves never said so: a finished session read
"Committed" on the grid and "Idle" in the finder, on the Sky and on the phone,
so nobody could find the three things to check (pass-2 judge M2).

So every session row carries ``ready_to_check``: ``{"card": <id>, "since":
<epoch s the work finished>}`` when the session has an OPEN card — the very
cards the count counts (``review.open_count``: verdict ``open``, not closed)
— else ``null``. The frontend (lib/sessionState ``readyToCheckOf``) and the
phone (static/mobile.js) paint an idle session with one as "Ready to check".

One read of ``review.json`` serves every row of a snapshot (cached
``_TTL_S``); a missing or broken todo add-on reads as "nothing to check".
"""

from __future__ import annotations

import threading
import time
from typing import Dict, Optional

_TTL_S = 2.0
_LOCK = threading.Lock()
_CACHE: Dict[str, object] = {"at": 0.0, "map": {}}


def _open_cards() -> Dict[str, dict]:
    """``{session title: {"card", "since"}}`` from the open check cards, the
    newest finished card per session."""
    try:
        from backend.web.addons.todo import review  # noqa: PLC0415 — optional
    except Exception:  # noqa: BLE001
        return {}
    try:
        cards = review.list_cards()
    except Exception:  # noqa: BLE001 — the row never fails on it
        return {}
    out: Dict[str, dict] = {}
    for c in cards:
        if (c.get("verdict") or {}).get("state") != "open" or c.get("closed"):
            continue
        title = str(c.get("session") or "")
        if not title:
            continue
        since = float(c.get("finished_at") or 0.0)
        prev = out.get(title)
        if prev is None or since > prev["since"]:
            out[title] = {"card": str(c.get("id") or ""), "since": since}
    return out


def by_session(now: Optional[float] = None) -> Dict[str, dict]:
    """The open cards by session, cached ``_TTL_S``."""
    now = time.monotonic() if now is None else now
    with _LOCK:
        if now - float(_CACHE["at"]) < _TTL_S:  # type: ignore[arg-type]
            return _CACHE["map"]  # type: ignore[return-value]
    fresh = _open_cards()
    with _LOCK:
        _CACHE["at"] = now
        _CACHE["map"] = fresh
    return fresh


def row_field(title: str) -> Optional[dict]:
    """The row's ``ready_to_check``: ``{"card", "since"}`` or None."""
    hit = by_session().get(title)
    return dict(hit) if hit else None


def forget() -> None:
    """Drop the cache (a card opened or closed: the next row reads fresh)."""
    with _LOCK:
        _CACHE["at"] = 0.0
        _CACHE["map"] = {}
