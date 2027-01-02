"""Finished work that passed: the project's "Latest deliverables".

A "Ready to check" card whose work passed (core.card_rules
``review_passed``: its checks all passed, no reviewer found a problem, it
changed no more than was asked) is not a Needs you card. It is recorded
here instead, once per finish, and the Projects page reads it as "Since
you last looked" (:func:`since`, the contract core.project_rows calls).

An entry: ``{key, lineage_id, session, project, words, at, link}`` —
``key`` the check card's finish (``carry.card_key``: a new finish is a new
entry), ``project`` the project key when the session is in one ("" when
not), ``words`` what finished and how it was checked ("Export invoices as
CSV: all 3 passed"), ``at`` when it finished (epoch), ``link`` its pull
request's URL ("" when none).

Recording never changes the work or its check card: the card's verdict
stays ``open`` (nobody looked). The store is ``deliverables.json`` in
MindFlock's home (core.made_by_us), :data:`KEEP_S` and :data:`MAX_KEPT`.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Iterable, List, Optional

STORE = "deliverables.json"

#: An entry is kept this long, and this many at most (newest kept).
KEEP_S = 90 * 86400.0
MAX_KEPT = 1000

_LOCK = threading.Lock()
#: Keys already in the store, so the list's every read writes nothing.
_KNOWN: set = set()
_KNOWN_LOADED = [False]


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / STORE
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / STORE
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load() -> List[dict]:
    path = _store_path()
    if path is None:
        return []
    try:
        got = json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001 — missing or unreadable: none yet
        return []
    items = got.get("items") if isinstance(got, dict) else None
    return [e for e in (items or []) if isinstance(e, dict) and e.get("key")]


def _save(items: List[dict]) -> None:
    path = _store_path()
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps({"items": items}, indent=1))
    except Exception:  # noqa: BLE001 — the next finish writes it again
        pass


def _known() -> set:
    if not _KNOWN_LOADED[0]:
        _KNOWN.update(str(e["key"]) for e in _load())
        _KNOWN_LOADED[0] = True
    return _KNOWN


def _reset_for_tests() -> None:
    with _LOCK:
        _KNOWN.clear()
        _KNOWN_LOADED[0] = False


def _project_of(lineage_id: str, rows: Iterable[dict]) -> str:
    """The key of the project ``lineage_id`` belongs to, "" when none.
    Read only (core.projects); never raises."""
    if not lineage_id:
        return ""
    try:
        from backend.web.core import projects as _projects

        for pid, members in _projects.memberships(list(rows)).items():
            if lineage_id in members:
                return str(pid)
    except Exception:  # noqa: BLE001 — a deliverable without its project
        pass
    return ""


def record(entries: Iterable[dict], rows: Iterable[dict] = ()) -> int:
    """Add each of ``entries`` (``key, lineage_id, session, words, at,
    link``) not recorded yet → how many were new. One write for all of
    them, none when every one is known."""
    fresh = []
    with _LOCK:
        known = _known()
        for e in entries:
            key = str(e.get("key") or "")
            if key and key not in known and key not in {f["key"] for f in fresh}:
                fresh.append(e)
        if not fresh:
            return 0
        rows = list(rows)
        now = time.time()
        items = _load()
        for e in fresh:
            lid = str(e.get("lineage_id") or "")
            items.append(
                {
                    "key": str(e["key"]),
                    "lineage_id": lid,
                    "session": str(e.get("session") or ""),
                    "project": str(e.get("project") or _project_of(lid, rows)),
                    "words": str(e.get("words") or ""),
                    "at": float(e.get("at") or now),
                    "link": str(e.get("link") or ""),
                }
            )
        items = [i for i in items if now - float(i.get("at") or 0) <= KEEP_S]
        items.sort(key=lambda i: float(i.get("at") or 0))
        items = items[-MAX_KEPT:]
        _save(items)
        known.update(str(e["key"]) for e in fresh)
    return len(fresh)


def since(at: float) -> List[dict]:
    """Every deliverable that finished after ``at`` (epoch), newest first:
    ``{lineage_id, session, project, words, at, link}``."""
    with _LOCK:
        items = _load()
    out = [
        {
            k: i.get(k)
            for k in ("lineage_id", "session", "project", "words", "at", "link")
        }
        for i in items
        if float(i.get("at") or 0) > float(at or 0)
    ]
    out.sort(key=lambda i: float(i.get("at") or 0), reverse=True)
    return out


def rename_session(old: str, new: str) -> None:
    """Session ``old`` is now ``new``: its deliverables follow."""
    if not old or not new or old == new:
        return
    with _LOCK:
        items = _load()
        moved = False
        for i in items:
            if i.get("session") == old:
                i["session"] = new
                moved = True
        if moved:
            _save(items)
