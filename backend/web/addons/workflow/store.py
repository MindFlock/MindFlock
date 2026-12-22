"""Workflow Optimizer — the timeline store.

One JSON line per observation, appended as the recorder notices a change, in
the extension's own file (``~/.mindflock/workflow_optimizer.jsonl``, mode
0600 — never settings.json). Row kinds (``k``):

* ``ph``    — a session's phase changed: ``{t, k, s, ph, a}`` (``a`` = someone
  was at the keyboard);
* ``meta``  — what a session is: ``{t, k, s, repo, branch, ticket, name, pr,
  created}``, written when first seen and when any of it changes;
* ``merge`` — the session's PR was merged: ``{t, k, s, pr}``;
* ``end``   — the session is gone (closed / deleted): ``{t, k, s}``;
* ``hb``    — the recorder is alive: ``{t, k}`` (once per
  :data:`~.recorder.HEARTBEAT_S`; a gap between them is server downtime,
  counted as untracked rather than as whatever phase was last seen);
* ``head``  — the commit a session's branch was first seen at: ``{t, k, s,
  sha}``;
* ``commit`` — its HEAD moved: ``{t, k, s, sha, n, merge}`` (``n`` commits,
  how many of them merges). These two feed the report's commit counts; they
  were written from the start but dropped on every read (and deleted by a
  compaction) until the kind filter below named them.

Appending is the write path; a compaction (drop rows older than
:data:`RETENTION_S`, rewrite atomically) runs when the file is over
:data:`_COMPACT_BYTES` or its oldest row is more than a day past retention —
checked on the first use after the server starts and every few hundred rows
after that. Reads keep the parsed rows and pick up only what was appended
since (:mod:`backend.web.addons.jsonl_store`).
``$MINDFLOCK_WORKFLOW_FILE`` redirects the file (tests point it at a tmp path;
the home guard refuses the real one under pytest).

The extension's settings — ``include_me``, whether the person's own time
counts toward bottlenecks (default off), and ``hidden``, the phase ids the
person chose not to look at (default none), and ``count_after``, the
handoffs after the commit (pushing, the PR, review) the person counts
toward the headline (default none) — live beside the store in
``workflow_optimizer.settings.json`` (mode 0600, written atomically): an
extension's state is its own file, never a group in settings.json, so it is
this device's, like the timeline it reads.
"""

from __future__ import annotations

import json
import os
import threading
from typing import List, Optional

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_text
from backend.web.addons.jsonl_store import Tail

__all__ = [
    "path",
    "append",
    "read",
    "compact",
    "RETENTION_S",
    "settings_path",
    "load_settings",
    "save_settings",
    "DEFAULT_SETTINGS",
]

_FILE = "workflow_optimizer.jsonl"
_SETTINGS_FILE = "workflow_optimizer.settings.json"
#: Every setting at its default; a missing / unreadable file means these.
DEFAULT_SETTINGS = {"include_me": False, "hidden": [], "count_after": []}
#: Rows older than this are dropped at compaction: a 90-day view plus the
#: work items that straddle its edge.
RETENTION_S = 100 * 86400.0
#: Compact once the file is over this.
_COMPACT_BYTES = 4 * 1024 * 1024
_KINDS = ("ph", "meta", "merge", "end", "hb", "head", "commit")

_LOCK = threading.Lock()
_TAIL = Tail(
    lambda obj: "t" in obj and obj.get("k") in _KINDS,
    RETENTION_S,
    _COMPACT_BYTES,
    ".wfo.",
)


def path() -> str:
    env = os.environ.get("MINDFLOCK_WORKFLOW_FILE")
    if env:
        return guard(env, "workflow optimizer store")
    return guard(os.path.join(GetConfigDir(), _FILE), "workflow optimizer store")


def append(rows: List[dict]) -> None:
    """Append ``rows`` (one JSON object per line), joined first and written
    once, so a crash never leaves half of a batch."""
    if not rows:
        return
    with _LOCK:
        _TAIL.append(path(), rows)


def read(since: Optional[float] = None) -> List[dict]:
    """All rows (optionally since an epoch), oldest first. The file is parsed
    once; later reads add what was appended since (a file replaced or cut
    underneath is parsed again)."""
    with _LOCK:
        p = path()
        _TAIL.maybe_compact(p)  # the first use after a start: the boot check
        rows = _TAIL.rows(p)
        if since is not None:
            rows = [r for r in rows if float(r.get("t") or 0) >= since]
        return list(rows)


def compact() -> int:
    """Drop rows past retention and rewrite the file. Returns rows kept."""
    with _LOCK:
        return _TAIL.compact(path())


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def settings_path() -> str:
    """Beside the timeline (so ``$MINDFLOCK_WORKFLOW_FILE`` moves both)."""
    return guard(
        os.path.join(os.path.dirname(path()) or ".", _SETTINGS_FILE),
        "workflow optimizer settings",
    )


def _ids(v) -> Optional[list]:
    """A list of phase-id strings (deduplicated, in order), or None when
    ``v`` isn't a list. The analysis drops ids it doesn't know."""
    if not isinstance(v, list):
        return None
    out: list = []
    for x in v:
        if isinstance(x, str) and x and len(x) <= 40 and x not in out:
            out.append(x)
    return out[:40]


def _clean(raw) -> dict:
    out = {
        k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_SETTINGS.items()
    }
    if isinstance(raw, dict) and isinstance(raw.get("include_me"), bool):
        out["include_me"] = raw["include_me"]
    for k in ("hidden", "count_after"):
        if isinstance(raw, dict) and _ids(raw.get(k)) is not None:
            out[k] = _ids(raw.get(k))
    return out


def load_settings() -> dict:
    """The settings, every key present (defaults for missing or bad ones)."""
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            return _clean(json.load(f))
    except (OSError, ValueError):
        return _clean(None)


def save_settings(patch: dict) -> dict:
    """Merge the known keys of ``patch`` into the settings, write them
    atomically (0600) and return the result. Unknown keys and values of the
    wrong type are ignored."""
    with _LOCK:
        cur = load_settings()
        patch = patch if isinstance(patch, dict) else {}
        if isinstance(patch.get("include_me"), bool):
            cur["include_me"] = patch["include_me"]
        for k in ("hidden", "count_after"):
            if _ids(patch.get(k)) is not None:
                cur[k] = _ids(patch.get(k))
        p = settings_path()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        atomic_write_text(
            p, json.dumps(cur, indent=2) + "\n", mode=0o600, prefix=".wfo-settings."
        )
        return cur
