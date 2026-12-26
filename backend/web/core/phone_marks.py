"""Change marks for the phone page: one short hash per part it reads.

The phone page (``/m``) reads ``GET /api/instances`` every 4 s. Asked as
``GET /api/instances?marks=1``, that answer also carries the header
``X-MindFlock-Marks: fleet=1a2b3c4d,decisions=…,outbox=…,todo=…,review=…``:
for each other part the page reads, a hash of what that part's read would
answer now. The page reads a part again only when its mark moved (and once a
minute whatever, in case), instead of on a clock of its own each — the
phone's requests per minute went from 58 to the ~36 of 0.24
(docs/qa/1.0-performance.md).

The body of ``/api/instances`` is unchanged: an older phone page ignores the
header, and a newer page against an older server gets none and keeps its
clocks. A part whose source fails (an addon off, an error) is left out of
the header, and the page keeps that part's clock.

What each mark covers is what the phone draws from that part:

- ``fleet``: the join requests waiting (``GET /api/fleet`` ``requests``).
- ``decisions``: ``GET /api/decisions``' count, groups and cards, without
  ``age_text`` ("3 min ago" moves by itself; Home does not show it, and
  the Needs you stack reads on its own clock while it is open).
- ``outbox``: ``GET /api/outbox``' waiting rows.
- ``todo``: the To-do items (``GET /api/todo``).
- ``review``: the open Ready to check cards (``GET /api/todo/review``).

The marks are worked out at most once per :data:`TTL_S` for every phone
together, in the request's own worker thread (``list_instances`` is a sync
route), each part costing what one of its reads costs."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from typing import Any, Callable, Dict, List, Tuple

HEADER = "X-MindFlock-Marks"
#: The query that asks for them: ``GET /api/instances?marks=1``.
QUERY = "marks"
#: Marks this fresh are served again (several phones, one server).
TTL_S = 1.5

_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"at": 0.0, "value": ""}


def _fleet() -> Any:
    from backend.web.core import fleet

    rows = list(fleet.pending_requests()) + list(fleet.relayed_requests())
    return [
        [str(r.get(k) or "") for k in ("id", "code", "host", "device", "via")]
        for r in rows
        if isinstance(r, dict)
    ]


def _decisions() -> Any:
    from backend.web.core import decisions

    cards = decisions.decisions()
    public = []
    for c in cards:
        p = dict(decisions.public(c))
        p.pop("age_text", None)
        public.append(p)
    return [decisions.summary(cards), public]


def _outbox() -> Any:
    from backend.web.core import outbox

    body = outbox.outbox("all") or {}
    return ((body.get("groups") or {}).get("waiting")) or []


def _todo() -> Any:
    from backend.web.addons.todo import store

    return store.snapshot().get("todos") or []


def _review() -> Any:
    from backend.web.addons.todo import review

    return review.list_cards(False)


#: ``(name, source)``, in header order.
PARTS: List[Tuple[str, Callable[[], Any]]] = [
    ("fleet", _fleet),
    ("decisions", _decisions),
    ("outbox", _outbox),
    ("todo", _todo),
    ("review", _review),
]


def mark_of(value: Any) -> str:
    """Eight hex characters that change when ``value`` does."""
    raw = json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]


def compute() -> str:
    """``name=mark,...`` for every part whose source answers."""
    out = []
    for name, source in PARTS:
        try:
            out.append("%s=%s" % (name, mark_of(source())))
        except Exception:  # noqa: BLE001 — that part keeps the page's clock
            continue
    return ",".join(out)


def current(now: float = 0.0) -> str:
    """The marks, worked out again when older than :data:`TTL_S`."""
    now = now or time.time()
    with _LOCK:
        if _CACHE["value"] and now - _CACHE["at"] < TTL_S:
            return _CACHE["value"]
    value = compute()
    with _LOCK:
        _CACHE["at"] = now
        _CACHE["value"] = value
    return value


def reset() -> None:
    """Forget the cached marks (tests)."""
    with _LOCK:
        _CACHE["at"] = 0.0
        _CACHE["value"] = ""


def wanted(request) -> bool:
    """The owner's phone page asking with ``?marks=1``: not a guest link,
    not another MindFlock mirroring our rows."""
    try:
        if str(request.query_params.get(QUERY) or "") in ("", "0"):
            return False
        from backend.web.core import guests, remote

        if guests.scope_guest(request) is not None:
            return False
        return not remote.from_remote(request)
    except Exception:  # noqa: BLE001
        return False


def attach(request, response):
    """``response`` with the marks header when ``request`` asked for it."""
    if wanted(request):
        value = current()
        if value:
            response.headers[HEADER] = value
    return response
