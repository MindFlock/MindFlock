"""Usage Optimizer — the sample store.

One JSON line per sample, appended as the sampler ticks, in the extension's
own file (``~/.mindflock/usage_optimizer.jsonl``, mode 0600 — never
settings.json). Appending is the write path because a minute-cadence
rewrite of a month of samples would be the most expensive thing the server
does; a compaction (drop lines older than :data:`RETENTION_S`, rewrite
atomically) runs when the file is over :data:`_COMPACT_BYTES` or its oldest
sample is more than a day past retention — checked on the first use after
the server starts and every few hundred samples after that
(:mod:`backend.web.addons.jsonl_store`).

Reads keep the parsed samples and pick up only what was appended since, so
a dashboard that polls every 30 s costs a read of the new lines, not a parse
of the file. ``$MINDFLOCK_OPTIMIZER_FILE`` redirects the file (tests point it
at a tmp path; the home guard refuses the real one under pytest).
"""

from __future__ import annotations

import os
import threading
from typing import Dict, List, Optional

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.web.addons.jsonl_store import Tail

__all__ = ["path", "append", "read", "compact", "RETENTION_S"]

_FILE = "usage_optimizer.jsonl"
#: Samples older than this are dropped at compaction: 35 days keeps a full
#: 30-day view plus the windows that straddle its edge.
RETENTION_S = 35 * 86400.0
#: Compact once the file is over this (35 days of three providers at the
#: heartbeat cadence is about half of it).
_COMPACT_BYTES = 4 * 1024 * 1024

_LOCK = threading.Lock()
_TAIL = Tail(lambda obj: "t" in obj and "p" in obj, RETENTION_S, _COMPACT_BYTES, ".uo.")


def path() -> str:
    env = os.environ.get("MINDFLOCK_OPTIMIZER_FILE")
    if env:
        return guard(env, "usage optimizer store")
    return os.path.join(GetConfigDir(), _FILE)


def append(rows: List[dict]) -> None:
    """Append ``rows`` (one JSON object per line). Never raises to the caller
    with a half-written line: the lines are joined first, then written once."""
    if not rows:
        return
    with _LOCK:
        _TAIL.append(path(), rows)


def read(provider: Optional[str] = None, since: Optional[float] = None) -> List[dict]:
    """All samples (optionally one provider's, optionally since an epoch),
    oldest first. The file is parsed once; later reads add what was appended
    since (a file replaced or cut underneath is parsed again)."""
    with _LOCK:
        p = path()
        _TAIL.maybe_compact(p)  # the first use after a start: the boot check
        rows = _TAIL.rows(p)
        if provider is not None:
            rows = [r for r in rows if r.get("p") == provider]
        if since is not None:
            rows = [r for r in rows if float(r.get("t") or 0) >= since]
        return list(rows)


def compact() -> int:
    """Drop samples past retention and rewrite the file atomically. Returns
    the number of samples kept."""
    with _LOCK:
        return _TAIL.compact(path())


def last_by_provider() -> Dict[str, dict]:
    """The newest sample per provider (what the sampler diffs against)."""
    out: Dict[str, dict] = {}
    for r in read():
        out[str(r.get("p"))] = r
    return out
