"""Hand edits a person saved in the file view, waiting to be told to the agent.

A person who fixes a line by hand does not want the agent to put the old
line back on its next turn. Each save in the file view is noted here
(:func:`note`); the next prompt the agent gets carries ONE line naming
every file and line range edited since its last prompt (:func:`ride`), and
the notes are gone once told.

"The next prompt" is every way a prompt reaches an agent, the same for all
44 CLIs (no CLI hook involved):

* a prompt MindFlock types: the send box, the top box, a route's stop, the
  prompt queue's drain (``server._deliver_to_agent`` and
  ``queue_driver``) — the line goes in front of the prompt;
* Enter pressed in the session's own terminal while the agent is idle at
  its input — the line is typed after what the person typed, before the
  Enter (``server`` terminal socket, :func:`ride_enter`).

A slash command (``/model``…) never carries it: the CLI would read the line
as the command's argument. The note then waits for the next real prompt.

Stored in ``<config dir>/hand_edits.json`` (``$MINDFLOCK_HAND_EDITS_FILE``)
so a server restart between the save and the next prompt does not drop it.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

_FileName = "hand_edits.json"
_LOCK = threading.Lock()
#: Files named in the line before "and N more".
_SHOWN = 4
#: A note older than this is dropped unread (the session moved on long ago).
_MAX_AGE_S = 7 * 24 * 3600


def store_path() -> str:
    env = os.environ.get("MINDFLOCK_HAND_EDITS_FILE")
    if env:
        return guard(env, "hand edits")
    return os.path.join(GetConfigDir(), _FileName)


def _load() -> Dict[str, List[dict]]:
    data = read_json(store_path(), {}, expect=dict)
    return {k: v for k, v in data.items() if isinstance(v, list)}


def _save(data: Dict[str, List[dict]]) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, {k: v for k, v in data.items() if v}, prefix=".he.")


def note(
    title: str, path: str, start: int, end: int, now: Optional[float] = None
) -> None:
    """Remember that the person changed ``path`` lines ``start``..``end``
    (``end`` < ``start``: the lines were removed) in ``title``'s worktree."""
    if not title or not path:
        return
    ts = float(now if now is not None else time.time())
    with _LOCK:
        data = _load()
        rows = [
            r for r in data.get(title, []) if ts - float(r.get("ts") or 0) < _MAX_AGE_S
        ]
        rows.append({"path": str(path), "start": int(start), "end": int(end), "ts": ts})
        data[title] = rows[-50:]
        _save(data)


def pending(title: str) -> List[dict]:
    with _LOCK:
        return list(_load().get(title, []))


def _span(a: int, b: int) -> str:
    if b < a:
        return "line %d (removed lines)" % a
    return "line %d" % a if a == b else "lines %d-%d" % (a, b)


def line_for(rows: List[dict]) -> str:
    """The one line the agent reads for ``rows`` ("" for none). Pure."""
    if not rows:
        return ""
    by_path: Dict[str, List[Tuple[int, int]]] = {}
    for r in rows:
        try:
            a, b = int(r.get("start")), int(r.get("end"))
        except (TypeError, ValueError):
            continue
        spans = by_path.setdefault(str(r.get("path") or ""), [])
        if (a, b) not in spans:
            spans.append((a, b))
    parts = []
    for p, spans in list(by_path.items())[:_SHOWN]:
        parts.append("%s %s" % (p, ", ".join(_span(a, b) for a, b in sorted(spans))))
    if len(by_path) > _SHOWN:
        parts.append("and %d more files" % (len(by_path) - _SHOWN))
    return (
        "[MindFlock: since your last turn the person edited by hand %s. "
        "Keep their change; don't overwrite it.]" % "; ".join(parts)
    )


def is_command(text: str) -> bool:
    """A slash command (``/model x``): never carries the line."""
    return str(text or "").lstrip().startswith("/")


def take(title: str) -> List[dict]:
    """The pending notes of ``title``, removed from the store."""
    with _LOCK:
        data = _load()
        rows = data.pop(title, [])
        if rows:
            _save(data)
        return list(rows)


def put_back(title: str, rows: List[dict]) -> None:
    """Undo :func:`take` after a prompt that never landed."""
    if not rows:
        return
    with _LOCK:
        data = _load()
        data[title] = (list(rows) + data.get(title, []))[-50:]
        _save(data)


def ride(title: str, text: str) -> Tuple[str, List[dict]]:
    """``(text_to_type, taken)``: ``text`` with the pending line in front
    of it, and the notes it carries (hand them to :func:`put_back` if the
    send fails). A slash command or an empty text carries nothing."""
    if not str(text or "").strip() or is_command(text):
        return text, []
    rows = take(title)
    line = line_for(rows)
    if not line:
        return text, []
    return line + " " + text, rows


def ride_enter(title: str) -> Tuple[str, List[dict]]:
    """``(text, taken)`` for Enter pressed in the terminal: the line to type
    before the Enter (with a leading space so it follows the person's own
    words), or ``("", [])``."""
    rows = take(title)
    line = line_for(rows)
    if not line:
        return "", []
    return " " + line, rows


def rename(old: str, new: str) -> None:
    """A renamed session keeps its untold edits (``core.rename_stores``)."""
    with _LOCK:
        data = _load()
        if old not in data:
            return
        data[new] = data.get(new, []) + data.pop(old)
        _save(data)


def forget(title: str) -> None:
    """A closed session's notes go with it."""
    take(title)


def counts() -> Dict[str, int]:
    with _LOCK:
        return {k: len(v) for k, v in _load().items() if v}
