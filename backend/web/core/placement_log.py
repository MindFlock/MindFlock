"""One decision log for placement and the local scheduler
(``GET /api/placement/log``; docs/placement.md "The audit line").

Every decision is ONE line a person can read: where a session was started
and why, a move proposed / made / undone / rolled back, an offload declined.
fair-share writes its own local decisions (demote, boost, admit) here too
with ``kind="local.*"``, so the Devices view shows one timeline.

Stored as JSON lines in ``<config dir>/placement_log.jsonl``, trimmed to the
newest :data:`KEEP` rows. Each row::

    {"at", "kind", "session", "device", "reason", ...extra (plain data)}

``kind``: ``place`` · ``place.override`` · ``move.proposed`` ·
``move.started`` · ``move.done`` · ``move.failed`` · ``move.rolled_back`` ·
``move.undone`` · ``offload.skipped`` · ``local.*``. Never raises.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

KEEP = 500
_LOCK = threading.Lock()


def path() -> str:
    env = os.environ.get("MINDFLOCK_PLACEMENT_LOG", "").strip()
    if env:
        return env
    from backend.config import config

    return os.path.join(config.GetConfigDir(), "placement_log.jsonl")


def _plain(v: Any, depth: int = 0) -> Any:
    if depth > 3:
        return None
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v[:500] if isinstance(v, str) else v
    if isinstance(v, (list, tuple)):
        return [_plain(x, depth + 1) for x in list(v)[:20]]
    if isinstance(v, dict):
        return {str(k)[:40]: _plain(x, depth + 1) for k, x in list(v.items())[:20]}
    return str(v)[:200]


def record(
    kind: str, session: str = "", device: str = "", reason: str = "", **extra: Any
) -> Dict[str, Any]:
    """Append one decision. Returns the row."""
    row = {
        "at": time.time(),
        "kind": str(kind)[:40],
        "session": str(session or "")[:200],
        "device": str(device or "")[:63],
        "reason": str(reason or "")[:500],
    }
    for k, v in extra.items():
        if k not in row:
            row[k] = _plain(v)
    fs = _fair_share()
    wrote = False
    if fs is not None and hasattr(fs, "log_decision"):
        # ONE log for both schedulers (fair-share owns the file).
        try:
            extra_plain = {
                k: v
                for k, v in row.items()
                if k not in ("at", "kind", "session", "reason")
            }
            fs.log_decision(
                "placement", row["kind"], row["session"], row["reason"], **extra_plain
            )
            wrote = True
        except Exception:  # noqa: BLE001 — fall back to our own file
            wrote = False
    if not wrote:
        p = path()
        with _LOCK:
            try:
                os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
                with open(p, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                _trim(p)
            except OSError:
                pass
    try:
        from backend.web.core import events as _events

        _events.BUS.emit("placement.decision", session=row["session"], data=row)
    except Exception:  # noqa: BLE001 — the log works without the event bus
        pass
    return row


def _trim(p: str) -> None:
    try:
        if os.path.getsize(p) < KEEP * 600:
            return
        with open(p, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) <= KEEP:
            return
        from backend.fsutil import atomic_write_text

        atomic_write_text(p, "".join(lines[-KEEP:]))
    except OSError:
        pass


def _fair_share():
    """fair-share's module when it is on this build (its decision log is the
    one file both write), else None. Tests swap it via ``FAIR_SHARE``."""
    if FAIR_SHARE.get("mod") is not None:
        return FAIR_SHARE["mod"] or None
    try:
        from backend.web.core import fair_share as _fs  # type: ignore[attr-defined]

        return _fs
    except Exception:  # noqa: BLE001
        return None


#: {"mod": None (look it up) | False (none) | a module} — for tests.
FAIR_SHARE: Dict[str, Any] = {"mod": None}


def normalize(r: Dict[str, Any]) -> Dict[str, Any]:
    """fair-share's row ``{at, source, action, title, reason, ...}`` or ours
    → ours ``{at, kind, session, device, reason, source, ...}``."""
    out = dict(r)
    if "kind" not in out and "action" in out:
        src = str(out.get("source") or "")
        act = str(out.pop("action") or "")
        out["kind"] = act if src == "placement" else "local." + act
    if "session" not in out and "title" in out:
        out["session"] = out.pop("title")
    out.setdefault("device", "")
    out.setdefault("reason", "")
    out.setdefault(
        "source",
        (
            "placement"
            if not str(out.get("kind", "")).startswith("local.")
            else "fair_share"
        ),
    )
    return out


def rows(
    limit: int = 100, session: str = "", kind_prefix: str = ""
) -> List[Dict[str, Any]]:
    """Newest first — one timeline: fair-share's file (both schedulers' rows)
    when it is on this build, else placement's own."""
    fs = _fair_share()
    reader = getattr(fs, "read_decisions", None) if fs is not None else None
    if reader is not None:
        try:
            got = [normalize(r) for r in (reader(KEEP) or []) if isinstance(r, dict)]
            got.sort(key=lambda r: -float(r.get("at") or 0))
            out = [
                r
                for r in got
                if (not session or r.get("session") == session)
                and (not kind_prefix or str(r.get("kind", "")).startswith(kind_prefix))
            ]
            return out[: max(1, min(int(limit), KEEP))]
        except Exception:  # noqa: BLE001 — fall through to our own file
            pass
    p = path()
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return []
    out: List[Dict[str, Any]] = []
    for line in reversed(lines):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        r = normalize(r)
        if session and r.get("session") != session:
            continue
        if kind_prefix and not str(r.get("kind", "")).startswith(kind_prefix):
            continue
        out.append(r)
        if len(out) >= max(1, min(int(limit), KEEP)):
            break
    return out


def last_for(session: str) -> Optional[Dict[str, Any]]:
    """The newest ``place``/``move.*`` row of ``session`` — its audit line."""
    for r in rows(KEEP, session=session):
        if r.get("kind", "").startswith(("place", "move.")):
            return r
    return None
