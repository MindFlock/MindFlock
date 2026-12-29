"""What still waits on a shared file (core.hub): its expiry and a chip's ✕.

A picture pasted into the top box is a code in the words (``file:k7m2``).
Those words may wait a long time before an agent reads the file: on a
session's prompt queue (the queue expands the code only as it types it), as
an idea, a reminder on Your list, a scheduled task's prompt, or a top-box
piece still waiting or held. :func:`held_ids` is the set of items any of
those name — by code, or by the item's path once expanded — and
:func:`core.hub.prune` never expires one of them (the clock starts again
once nothing waits on it). :func:`in_use` answers the top box's ✕ and Undo:
an item pasted for a message is taken back out of Shared files only when
nothing else names it.

Every store is read, never written; one that can't be read holds nothing
(and costs nothing but that).
"""

from __future__ import annotations

import json
import re
from typing import Iterable, Iterator, List, Set

#: A shared file's path, once its code was expanded: ``…/hub/<id>/<name>``.
_PATH_RE = re.compile(r"[/\\]hub[/\\]+([A-Za-z0-9]{4,8})[/\\]")
#: Top-box pieces that have not gone anywhere yet (core.prompt_router).
_WAITING = ("waiting", "sending", "held", "asking")


def ids_in(text: str) -> Set[str]:
    """The item ids ``text`` names: its codes (any device part: a copy
    fetched here keeps the other computer's id as its origin, never ours)
    and expanded paths."""
    from backend.web.core import hub as _hub

    out: Set[str] = set()
    if not text:
        return out
    for m in _hub.HANDLE_RE.finditer(text):
        if _hub._code_match(m) and not m.group(2):
            out.add(m.group(3).lower())
    for m in _PATH_RE.finditer(text):
        out.add(m.group(1).lower())
    return out


def _queued() -> Iterator[str]:
    from backend.web.core import prompt_queue as _pq

    for entry in (_pq.snapshot() or {}).values():
        for it in (entry or {}).get("items") or []:
            if isinstance(it, dict):
                yield str(it.get("text") or "")


def _ideas() -> Iterator[str]:
    from backend.web.core import idea_backlog as _ib

    for idea in _ib._load().get("ideas") or []:
        if idea.get("status") == "waiting":
            yield str(idea.get("text") or "")


def _reminders() -> Iterator[str]:
    from backend.web.addons.todo import store as _todo

    for it in _todo._read_items():
        if isinstance(it, dict) and not it.get("done"):
            yield json.dumps(it)


def _schedules() -> Iterator[str]:
    from backend.web.addons import templates as _tpl

    for t in _tpl.list_templates():
        if isinstance(t, dict):
            yield str(t.get("prompt") or "")


def _pieces() -> Iterator[str]:
    from backend.web.core import prompt_router as _pr

    for b in _pr.batches():
        for p in b.get("pieces") or []:
            if isinstance(p, dict) and p.get("state") in _WAITING:
                yield json.dumps(p)


#: Where words wait (each a generator of texts; tests replace them).
SOURCES = [_queued, _ideas, _reminders, _schedules, _pieces]


def _texts(sources: Iterable) -> List[str]:
    out: List[str] = []
    for src in sources:
        try:
            out.extend(src())
        except Exception:  # noqa: BLE001 — an unreadable store holds nothing
            continue
    return out


def held_ids() -> Set[str]:
    """Every item something still waiting names."""
    out: Set[str] = set()
    for t in _texts(SOURCES):
        out |= ids_in(t)
    return out


def in_use(iid: str) -> bool:
    """Whether anything still waiting names item ``iid``."""
    return str(iid or "").lower() in held_ids()
