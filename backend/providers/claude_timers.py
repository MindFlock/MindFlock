"""Timers a Claude Code session has armed: a ``/loop`` wakeup or a cron job.

``ScheduleWakeup`` (``/loop``'s self-paced tick, what ``/steward``-style
watchers sleep on) and ``CronCreate`` are timers INSIDE the CLI: no process,
no background task. Measured 2026-12-01 on Claude Code 2.1.333 with the turn
over and only the timer armed: ``claude agents --json`` says ``idle`` and the
background-job scan (:mod:`claude_background`) finds nothing — the session
reads finished, though it will wake itself (an armed ``Monitor`` by contrast
reads ``busy``). So the sweep that closes finished workers asks this module.

The transcript records each timer, structured:

* ``ScheduleWakeup`` — the ``tool_use`` (``input.delaySeconds`` or
  ``input.stop``) and its result's ``toolUseResult.scheduledFor`` (epoch ms).
  The newest call rules: ``stop`` cancels, a new delay replaces. Pending
  while ``scheduledFor`` is ahead (it fires, the agent works, and re-arms with
  a new call or not).
* ``CronCreate`` — its result's ``toolUseResult {id, recurring, nextFireAt}``;
  ``CronDelete`` (``input.id``) removes one; each firing is a
  ``system``/``scheduled_task_fire`` record naming ``taskId``. A one-shot job
  is pending until it fired (or :data:`ONESHOT_LATE_S` past its time — the
  CLI that held it is gone); a recurring one until deleted or its 30 days
  run out.

Session-only, like the CLI's own store: a CLI that exited took its timers with
it, which this cannot see — it errs towards "pending" (a recurring cron keeps
a worker open), never towards closing one that would wake.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from ._timeparse import ts_epoch

__all__ = ["pending", "scan_file"]

#: A one-shot cron this long past its time with no firing recorded is gone.
ONESHOT_LATE_S = 10 * 60.0
#: Recurring cron jobs auto-expire after this (Claude Code's own rule).
RECURRING_MAX_S = 30 * 86400.0
#: A wakeup this close past its time still counts (it is firing right now).
WAKEUP_SLACK_S = 30.0

_KEYS = (
    b'"ScheduleWakeup"',
    b'"CronCreate"',
    b'"CronDelete"',
    b"scheduledFor",
    b"nextFireAt",
    b"scheduled_task_fire",
)
_NAMES = ("ScheduleWakeup", "CronCreate", "CronDelete")

_LOCK = threading.Lock()
#: path -> ((mtime_ns, size), timers) — an idle session's transcript is still.
_CACHE: Dict[str, Tuple[tuple, List[dict]]] = {}
_CACHE_MAX = 256


def scan_file(path: str) -> List[dict]:
    """Every timer the transcript at ``path`` armed, in order, WITHOUT the
    "is it still pending" judgement: ``{"kind": "wakeup", "at", "stop"}`` /
    ``{"kind": "cron", "id", "recurring", "at", "created"}`` plus
    ``{"kind": "cron_delete", "id"}`` and ``{"kind": "fire", "id"}``.
    Cached by the file's mtime and size. [] when unreadable."""
    try:
        st = os.stat(path)
    except OSError:
        return []
    sig = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        hit = _CACHE.get(path)
        if hit is not None and hit[0] == sig:
            return list(hit[1])
    out = _parse(path)
    with _LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[path] = (sig, out)
    return list(out)


def _parse(path: str) -> List[dict]:
    uses: Dict[str, Tuple[str, dict, float]] = {}  # tool_use id -> name, input, ts
    events: List[Tuple[int, dict]] = []  # (line, record): file order
    try:
        f = open(path, "rb")
    except OSError:
        return []
    with f:
        for n, raw in enumerate(f):
            if not any(k in raw for k in _KEYS):
                continue
            try:
                o = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            if o.get("type") == "system" and o.get("subtype") == "scheduled_task_fire":
                events.append((n, {"kind": "fire", "id": str(o.get("taskId") or "")}))
                continue
            if o.get("type") not in ("user", "assistant"):
                continue
            msg = o.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if not isinstance(content, list):
                continue
            ts = ts_epoch(o.get("timestamp")) or 0.0
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and b.get("name") in _NAMES:
                    tid = str(b.get("id") or "")
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    uses[tid] = (str(b.get("name")), inp, ts)
                    if b.get("name") == "CronDelete":
                        events.append(
                            (n, {"kind": "cron_delete", "id": str(inp.get("id") or "")})
                        )
                    elif b.get("name") == "ScheduleWakeup" and inp.get("stop"):
                        events.append((n, {"kind": "wakeup", "at": 0.0, "stop": True}))
                elif b.get("type") == "tool_result":
                    tid = str(b.get("tool_use_id") or "")
                    use = uses.get(tid)
                    res = o.get("toolUseResult")
                    if use is None or not isinstance(res, dict) or b.get("is_error"):
                        continue
                    name, inp, used_at = use
                    if name == "ScheduleWakeup" and not inp.get("stop"):
                        at = res.get("scheduledFor")
                        events.append(
                            (
                                n,
                                {
                                    "kind": "wakeup",
                                    "at": float(at) / 1000.0 if at else 0.0,
                                    "stop": bool(inp.get("stop")),
                                },
                            )
                        )
                    elif name == "CronCreate" and res.get("id"):
                        at = res.get("nextFireAt")
                        events.append(
                            (
                                n,
                                {
                                    "kind": "cron",
                                    "id": str(res.get("id")),
                                    "recurring": bool(res.get("recurring")),
                                    "at": float(at) / 1000.0 if at else 0.0,
                                    "created": used_at or ts,
                                },
                            )
                        )
    events.sort(key=lambda e: e[0])
    return [e for _, e in events]


def pending(path: Optional[str], now: Optional[float] = None) -> List[dict]:
    """The timers still armed in the transcript at ``path`` → a list of
    ``{"kind": "wakeup" | "cron", "at": epoch, "id"?}`` (empty when none, or
    the transcript is unknown). Never raises."""
    if not path:
        return []
    now = time.time() if now is None else now
    try:
        recs = scan_file(path)
    except Exception:  # noqa: BLE001 — a probe never fails the caller
        return []
    out: List[dict] = []
    wake = None
    for r in recs:
        if r["kind"] == "wakeup":
            wake = r
    if wake is not None and not wake.get("stop") and wake["at"] > now - WAKEUP_SLACK_S:
        out.append({"kind": "wakeup", "at": wake["at"]})
    deleted = {r["id"] for r in recs if r["kind"] == "cron_delete"}
    fired = {r["id"] for r in recs if r["kind"] == "fire"}
    for r in recs:
        if r["kind"] != "cron" or r["id"] in deleted:
            continue
        if r["recurring"]:
            if now - float(r.get("created") or 0.0) < RECURRING_MAX_S:
                out.append({"kind": "cron", "id": r["id"], "at": r["at"]})
        elif r["id"] not in fired and r["at"] > now - ONESHOT_LATE_S:
            out.append({"kind": "cron", "id": r["id"], "at": r["at"]})
    return out
