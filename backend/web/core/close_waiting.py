"""Close on a session that waits for a slot (judge 6 daily 5).

A session waiting in the launch gate (core.launch_gate) is a queued start:
for a new one no instance exists yet, only its pending row (core.pending).
Close used to answer "That session is already gone" while the row stayed.
Now Close takes it out of the queue and removes its row, and the Close's
Undo (``POST /api/launch-gate/{title}/put-back``) puts both back where they
were, for :data:`core.launch_gate.CLOSE_UNDO_SECONDS`.

A waiting relaunch or wake of a session that exists is closed like any
session (Undo is Reopen); its queued start is cancelled so it never starts
after the Close."""

from __future__ import annotations

import threading
from typing import Dict, Optional

from . import launch_gate, pending

_LOCK = threading.Lock()
#: The pending row of a closed queued create, for the Undo.
_ROWS: Dict[str, dict] = {}


def close(title: str) -> Optional[dict]:
    """Take ``title``'s queued start out of the gate for a Close → its
    public record, or None when nothing by that name waits. A queued create
    loses its pending row too (kept for :func:`undo`)."""
    rec = launch_gate.take_for_close(title)
    if rec is None:
        return None
    if rec.get("creates"):
        row = pending.snapshot().get(title)
        with _LOCK:
            if row is not None:
                _ROWS[title] = row
            else:
                _ROWS.pop(title, None)
        pending.drop(title)
    return rec


def undo(title: str) -> Optional[dict]:
    """The Close's Undo: the queued start back in its place, and its row →
    the public record, or None when there is nothing to put back."""
    rec = launch_gate.put_back(title)
    with _LOCK:
        row = _ROWS.pop(title, None)
    if rec is None:
        return None
    if row is not None:
        meta = {k: v for k, v in row.items() if k != "kind"}
        pending.add(title, str(row.get("kind") or ""), **meta)
    return rec
