"""Unattended runs that didn't succeed: say why, say it once, say it where the
person is (docs/flights.md "Unattended runs").

Something that starts by itself — a template's schedule, a saved route's
schedule, a route's webhook (``hook``) or watched branch (``main_push`` /
``main_red``), the ticket pipeline (``intake``) — runs with nobody watching.
When it does not succeed the person must be TOLD, at the time, with the
reason in plain words and the one thing to do about it. This module is that
whole job:

* **The reason** (:func:`make_reason`): ``{code, text, fix, retry, step, at,
  device, source}`` — ``text`` the sentence ("Couldn't start: Claude is
  logged out on ethans-mac-mini"), ``fix`` the one thing to do ("Log in
  there, then press Retry"), ``retry`` what Retry does. Built only from what
  the system already knows: the session row (``agent_start`` — the start
  guard's own words when that lands —, ``start_failed``, ``turn_failure``,
  ``asking``, ``activity``), the provider's signed-out screens
  (:meth:`BaseProvider.signed_out_patterns`: providers own those), the
  step's failure text and exit code, the launch's refusal, the device.
* **The alert store** (``<config dir>/unattended.json``,
  ``$MINDFLOCK_UNATTENDED_FILE``): one item per failed RUN, keyed so the
  same run has the same key on every device (``flight:<id>``,
  ``template:<name>:<at>``, ``missed:<kind>:<id>``, ``ticket:<slug>:<at>``).
  :func:`report` emits ``run.unattended_failed`` only for a NEW key — a retry
  that fails again, a poll that sees it again, a restart, a second device
  relaying it: no second notification. :func:`clear` closes it (the run
  succeeded on retry, a later run started, the person dismissed it) and
  emits ``run.unattended_cleared``.
* **The scans** (:func:`tick`, every :data:`TICK_S` from the server's loop):
  unattended routes whose agent never ran (signed out, a prompt nobody
  answered, a usage limit) or that stalled; template runs whose session
  never got going; the ticket pipeline's failed tickets; and the linked
  devices' own items (``GET /api/unattended?mine=1`` on each), so a run that
  failed on the Mac mini is told HERE.
* **The missed-run watchdog** (:func:`scan_missed`, at boot and hourly): a
  due time in the last :data:`MISSED_WINDOW_S` with no run (started, failed
  or skipped) before the next one is a "didn't start" item, per schedule,
  with why (MindFlock wasn't running, this computer was asleep, the device
  that runs schedules was offline) and Run it now.

Phone pushes: only the device the run belongs to pushes (``push`` false on a
relayed item), and for a device that was offline the first of the others by
name — so three devices never push the same failure.
"""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.fsutil import atomic_write_json, read_json

_FileName = "unattended.json"
_LOCK = threading.RLock()

#: The ``by`` of a route that started by itself (core.flights.BY_KINDS minus
#: the person's own ``user``; ``agent:<title>`` is an agent's, supervised).
UNATTENDED_BY = frozenset({"schedule", "main_push", "main_red", "hook", "intake"})
#: How each one is said ("A scheduled run …").
BY_WORDS = {
    "schedule": "scheduled",
    "main_push": "branch-watch",
    "main_red": "failing-checks",
    "hook": "webhook",
    "intake": "ticket pipeline",
}

#: Seconds between scans.
TICK_S = 60.0
#: Seconds between missed-run checks (and the first one this long after boot,
#: so a server that just came up has fired its own catch-up slot first).
MISSED_EVERY_S = 3600.0
MISSED_FIRST_S = 120.0
#: How far back the watchdog looks for due times that produced no run.
MISSED_WINDOW_S = 24 * 3600.0
#: A due time counts as missed only this long after it (a tick, the spread,
#: the launch gate's queue).
MISSED_LATE_S = 15 * 60.0
#: A prompt on an unattended session nobody answered for this long is a
#: failure (the trust gate is dismissed in seconds; a permission prompt on a
#: run nobody watches waits forever).
DIALOG_GRACE_S = 10 * 60.0
#: A signed-out screen is said at once (nothing will change it by itself)
#: but after this, so a CLI's own brief start-up screens never count.
SIGNED_OUT_GRACE_S = 60.0
#: Template runs are watched this long after they start.
TEMPLATE_WATCH_S = 6 * 3600.0
#: A stall: no new step event for STALL_FACTOR × the route's usual length,
#: at least STALL_FLOOR_S; STALL_DEFAULT_S with no finished run to go by.
STALL_FACTOR = 3.0
STALL_FLOOR_S = 3600.0
STALL_DEFAULT_S = 3 * 3600.0
#: Items kept: cleared ones this long, at most MAX_ITEMS in all.
KEEP_S = 14 * 24 * 3600.0
MAX_ITEMS = 300

#: The reason codes (docs/web-api.md "Unattended runs"). A start-failure cause
#: from the start guard arrives as ``start_failed`` with its own words.
CODES = (
    "signed_out",
    "dialog",
    "usage_limit",
    "billing",
    "agent_error",
    "start_failed",
    "agent_missing",
    "folder_missing",
    "refused",
    "step_failed",
    "stalled",
    "nothing_done",
    "missed",
    "device_offline",
    "ticket_failed",
    "trigger_error",
)


# --------------------------------------------------------------------------- #
# The reason
# --------------------------------------------------------------------------- #
def make_reason(
    code: str,
    text: str,
    fix: str = "",
    *,
    retry: str = "",
    step: str = "",
    at: Optional[float] = None,
    device: str = "",
    source: str = "",
) -> dict:
    """The reason a run didn't succeed, as every surface shows it."""
    return {
        "code": code if code in CODES else "agent_error",
        "text": _clip(text, 300),
        "fix": _clip(fix, 200),
        "retry": _clip(retry, 200),
        "step": _clip(step, 120),
        "at": float(at) if at else time.time(),
        "device": str(device or ""),
        "source": str(source or ""),
    }


def normalize_reason(raw) -> Optional[dict]:
    """A stored or relayed reason, or None when it isn't one."""
    if not isinstance(raw, dict) or not str(raw.get("text") or "").strip():
        return None
    try:
        at = float(raw.get("at") or 0) or None
    except (TypeError, ValueError):
        at = None
    return make_reason(
        str(raw.get("code") or ""),
        str(raw.get("text") or ""),
        str(raw.get("fix") or ""),
        retry=str(raw.get("retry") or ""),
        step=str(raw.get("step") or ""),
        at=at,
        device=str(raw.get("device") or ""),
        source=str(raw.get("source") or ""),
    )


def _clip(text, limit: int) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def agent_name(program: str) -> str:
    """ "Claude" for ``claude`` — the provider's own name, as a person says it."""
    name = ""
    try:
        from backend import providers

        name = str(providers.resolve(program or "").name or "")
    except Exception:  # noqa: BLE001
        name = ""
    if not name or name == "generic":
        name = os.path.basename((str(program or "").split() or [""])[0])
    if not name:
        return "The agent"
    return name[:1].upper() + name[1:]


def this_device() -> str:
    """This device's name as the others know it (its tailnet key)."""
    try:
        from backend.web.core import remote

        return str(remote.self_identity().get("key") or "")
    except Exception:  # noqa: BLE001
        return ""


def _on(device: str) -> str:
    return " on %s" % device if device else ""


def signed_out_screen(program: str, text: str) -> bool:
    """Whether ``text`` (a prompt on the agent's screen) is ``program``'s
    signed-out screen — the provider's own patterns, never the engine's."""
    if not text:
        return False
    try:
        from backend import providers

        pats = providers.resolve(program or "").signed_out_patterns()
    except Exception:  # noqa: BLE001
        return False
    for pat in pats or ():
        try:
            if re.search(pat, text, re.IGNORECASE | re.MULTILINE):
                return True
        except re.error:
            continue
    return False


def session_reason(
    row: Optional[dict], device: str = "", now: Optional[float] = None
) -> Optional[dict]:
    """Why an unattended session's agent never got its work done, from its
    ``/api/instances`` row alone — None when nothing says it failed. Order:
    the agent could not start at all, then it is signed out, then the CLI
    said its turn failed, then a usage limit, then a prompt nobody answered
    (after :data:`DIALOG_GRACE_S`)."""
    if not isinstance(row, dict):
        return None
    now = time.time() if now is None else now
    device = device or str(row.get("device") or "")
    program = str(row.get("program") or "")
    agent = agent_name(program)
    on = _on(device)
    start = row.get("agent_start")
    if isinstance(start, dict) and start.get("state") == "gave_up":
        # The start guard's own words (backend core/start_guard.py, when it
        # lands): what could not be read, and the fix.
        return make_reason(
            "start_failed",
            str(start.get("text") or "Couldn't start the agent") + on,
            str(start.get("detail") or "Fix it there, then press Retry"),
            retry="Retry starts the agent again",
            device=device,
            source="start_guard:%s" % (start.get("cause") or ""),
        )
    failed = row.get("start_failed")
    if isinstance(failed, dict) and failed.get("error"):
        return make_reason(
            "start_failed",
            "Couldn't start%s: %s" % (on, failed.get("error")),
            "Fix what it names, then press Retry",
            retry="Retry starts it again",
            at=failed.get("at"),
            device=device,
            source="start_failed",
        )
    asking = row.get("asking") if isinstance(row.get("asking"), dict) else None
    ask_text = str((asking or {}).get("text") or "")
    since = float(row.get("activity_since") or 0)
    waited = now - since if since else 0.0
    if (
        asking
        and asking.get("kind") == "dialog"
        and signed_out_screen(program, ask_text)
    ):
        if waited >= SIGNED_OUT_GRACE_S or not since:
            return _signed_out(agent, device)
    tf = row.get("turn_failure") if isinstance(row.get("turn_failure"), dict) else None
    if tf:
        kind = str(tf.get("kind") or "")
        msg = str(tf.get("message") or tf.get("error") or "")
        if kind == "auth":
            return _signed_out(agent, device, at=tf.get("ts"))
        if kind == "billing":
            return make_reason(
                "billing",
                "%s refused the run%s: an account or billing problem%s"
                % (agent, on, (" (%s)" % msg) if msg else ""),
                "Check the account there, then press Retry",
                retry="Retry runs the stop again",
                at=tf.get("ts"),
                device=device,
                source="turn_failure",
            )
        if kind == "limit":
            return _limit(agent, device, tf.get("ts"))
        return make_reason(
            "agent_error",
            "%s stopped on an error%s%s" % (agent, on, (": " + msg) if msg else ""),
            "Open the session to see it, then press Retry",
            retry="Retry runs the stop again",
            at=tf.get("ts"),
            device=device,
            source="turn_failure",
        )
    if str(row.get("activity") or "") == "limit":
        return _limit(agent, device, since or None)
    if asking and asking.get("kind") == "dialog" and waited >= DIALOG_GRACE_S:
        first = next((ln.strip() for ln in ask_text.splitlines() if ln.strip()), "")
        return make_reason(
            "dialog",
            "%s is waiting on a prompt nobody answered%s%s"
            % (agent, on, (": " + _clip(first, 120)) if first else ""),
            "Open the session and answer it",
            retry="Answering lets the run carry on",
            at=since or None,
            device=device,
            source="asking",
        )
    return None


def _signed_out(agent: str, device: str, at=None) -> dict:
    return make_reason(
        "signed_out",
        "Couldn't start: %s is logged out%s" % (agent, _on(device)),
        "Log in there, then press Retry",
        retry="Retry starts the agent again with the same task",
        at=at,
        device=device,
        source="provider",
    )


def _limit(agent: str, device: str, at=None) -> dict:
    return make_reason(
        "usage_limit",
        "%s hit its usage limit%s" % (agent, _on(device)),
        "It carries on when the limit resets, or press Retry later",
        retry="Retry runs the stop again",
        at=at,
        device=device,
        source="usage_limit",
    )


#: Lines that sum up a test run ("2 failed, 41 passed", "Tests: 2 failed").
_SUMMARY_RE = re.compile(
    r"\b\d+\s+(?:failed|failing|errors?|passed|passing)\b", re.IGNORECASE
)
_EXIT_RE = re.compile(r"^exited (-?\d+|None):\s*(.*)$", re.DOTALL)


def summarize_failure(text: str) -> Tuple[str, str]:
    """A step's failure text (``exited 1: <output>`` for a command) →
    ``(summary, exit code)``: a test summary line when the output has one
    ("2 failed, 41 passed"), else its last line."""
    raw = str(text or "").strip()
    code = ""
    m = _EXIT_RE.match(raw)
    if m:
        code, raw = m.group(1), m.group(2)
    lines = [ln.strip(" =-*\t") for ln in raw.splitlines() if ln.strip(" =-*\t")]
    summary = ""
    for ln in reversed(lines):
        if _SUMMARY_RE.search(ln) and len(ln) <= 200:
            summary = re.sub(r"\s+in\s+[\d.]+s.*$", "", ln)
            break
    if not summary and lines:
        summary = lines[-1]
    return _clip(summary, 200), code


def step_reason(flight: dict) -> Optional[dict]:
    """The reason of a halted (or parked-on-failure) route: which stop
    failed, what it said, its exit code — "Run the tests failed: 2 failed, 41
    passed (exit 1)"."""
    if not isinstance(flight, dict):
        return None
    steps = flight.get("steps") or []
    states = flight.get("step_states") or {}
    failed = None
    for s in steps:
        ss = states.get(s.get("id")) or {}
        if ss.get("state") == "failed" or (ss.get("detail") or {}).get("failed_reason"):
            failed = (s, ss)
    if failed is None and not flight.get("reason"):
        return None
    step, ss = failed if failed else ({}, {})
    title = str(step.get("title") or "A stop")
    why = str(
        (ss.get("detail") or {}).get("failed_reason")
        or ss.get("note")
        or flight.get("reason")
        or ""
    )
    summary, code = summarize_failure(why)
    text = "%s failed" % title
    if summary:
        text += ": " + summary
    if code and code not in ("0", "None"):
        text += " (exit %s)" % code
    return make_reason(
        "step_failed",
        text,
        "Open the session to see what it said, fix it, then press Retry",
        retry="Retry runs “%s” again" % title,
        step=title,
        at=flight.get("updated") or ss.get("since"),
        source="step",
    )


def is_unattended(flight: Optional[dict]) -> bool:
    return isinstance(flight, dict) and str(flight.get("by") or "") in UNATTENDED_BY


def _agent_stop(flight: dict) -> Optional[dict]:
    """The stop the route is at when it is an agent's turn (its kind
    ``agent``/``prompt``), else None — where a session that never ran stops
    the route."""
    steps = flight.get("steps") or []
    cur = int(flight.get("cursor") or 0)
    if 0 <= cur < len(steps) and steps[cur].get("kind") in ("agent", "prompt", "task"):
        return steps[cur]
    return None


def flight_reason(
    flight: dict, row: Optional[dict] = None, device: str = ""
) -> Optional[dict]:
    """Why an unattended route didn't succeed: its session's agent first
    (signed out, a prompt nobody answered — the route's stop failing is the
    symptom), else its failed stop."""
    sess = session_reason(row, device) if row else None
    if sess is not None:
        stop = _agent_stop(flight)
        if stop is not None:
            sess["step"] = _clip(stop.get("title") or "", 120)
        return sess
    return step_reason(flight)


def usual_length(plan_id: str, flights: Iterable[dict]) -> Optional[float]:
    """The median seconds a route of ``plan_id`` took on its last finished
    runs (up to 5), or None with none to go by."""
    spans = []
    for f in flights:
        if f.get("plan_id") != plan_id or f.get("state") != "done":
            continue
        start, end = float(f.get("started") or 0), float(f.get("finished") or 0)
        if start and end > start:
            spans.append((end, end - start))
    spans = [s for _, s in sorted(spans)[-5:]]
    if not spans:
        return None
    spans.sort()
    return spans[len(spans) // 2]


def stall_reason(flight: dict, flights: Iterable[dict], now: float) -> Optional[dict]:
    """A running unattended route with no new event for much longer than
    this route usually takes (:data:`STALL_FACTOR` × its median, at least
    :data:`STALL_FLOOR_S`) → a ``stalled`` reason, else None."""
    if flight.get("state") not in ("running",):
        return None
    hist = flight.get("history") or []
    last = max(
        [float(h.get("at") or 0) for h in hist if isinstance(h, dict)]
        + [float(flight.get("started") or 0)]
    )
    if not last:
        return None
    usual = usual_length(str(flight.get("plan_id") or ""), flights)
    limit = max(STALL_FLOOR_S, STALL_FACTOR * usual) if usual else STALL_DEFAULT_S
    quiet = now - last
    if quiet < limit:
        return None
    stop = _agent_stop(flight) or {}
    steps = flight.get("steps") or []
    cur = int(flight.get("cursor") or 0)
    if not stop and 0 <= cur < len(steps):
        stop = steps[cur]
    title = str(stop.get("title") or "its current stop")
    return make_reason(
        "stalled",
        "Stuck at “%s”: nothing has happened for %s%s"
        % (
            title,
            _span(quiet),
            (" (it usually takes %s)" % _span(usual)) if usual else "",
        ),
        "Open the session to see where it stopped",
        retry="Retry runs “%s” again" % title,
        step=title,
        at=now,
        source="stall",
    )


def _span(seconds: float) -> str:
    m = int(max(0, seconds) // 60)
    if m < 60:
        return "%d min" % max(1, m)
    h, m = divmod(m, 60)
    return "%d h %02d min" % (h, m) if m else "%d h" % h


# --------------------------------------------------------------------------- #
# The alert store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    from backend.config.home_guard import guard

    env = os.environ.get("MINDFLOCK_UNATTENDED_FILE")
    if env:
        return guard(env, "unattended runs")
    return guard(os.path.join(GetConfigDir(), _FileName), "unattended runs")


_CACHE: Dict[str, object] = {"sig": None, "data": None}


def _load() -> dict:
    """The store (a copy), re-read only when the file changed — every
    session row with a route reads it."""
    path = store_path()
    try:
        st = os.stat(path)
        sig = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        sig = (path, None, None)
    if _CACHE["sig"] != sig or _CACHE["data"] is None:
        data = read_json(path, {}, expect=dict)
        items = data.get("items") if isinstance(data.get("items"), dict) else {}
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
        _CACHE.update(sig=sig, data={"items": items, "meta": meta})
    cached = _CACHE["data"]
    assert isinstance(cached, dict)
    return {
        "items": {
            k: dict(v) for k, v in cached["items"].items() if isinstance(v, dict)
        },
        "meta": dict(cached["meta"]),
    }


def _save(data: dict, now: float) -> None:
    items = data["items"]
    for key in [
        k
        for k, v in items.items()
        if v.get("state") == "cleared"
        and now - float(v.get("cleared_at") or 0) > KEEP_S
    ]:
        items.pop(key, None)
    if len(items) > MAX_ITEMS:
        keep = sorted(items, key=lambda k: float(items[k].get("at") or 0))[-MAX_ITEMS:]
        data["items"] = {k: items[k] for k in keep}
    atomic_write_json(store_path(), data, prefix=".unattended.")
    _CACHE.update(sig=None, data=None)


def items(include_cleared: bool = False, mine: bool = False) -> List[dict]:
    """The items, newest first: open ones (and cleared ones too with
    ``include_cleared``); ``mine`` — only those that happened on THIS device
    (what another device polls)."""
    with _LOCK:
        data = _load()
    me = this_device()
    out = []
    for v in data["items"].values():
        if not include_cleared and v.get("state") != "open":
            continue
        if mine and str(v.get("origin") or "") not in ("", me):
            continue
        out.append(dict(v))
    out.sort(key=lambda v: float(v.get("at") or 0), reverse=True)
    return out


def get(key: str) -> Optional[dict]:
    with _LOCK:
        v = _load()["items"].get(key)
    return dict(v) if isinstance(v, dict) else None


def report(
    key: str,
    *,
    kind: str,
    name: str,
    reason: dict,
    by: str = "schedule",
    session: str = "",
    device: str = "",
    flight: str = "",
    plan_id: str = "",
    template: str = "",
    origin: str = "",
    push: bool = True,
    action: Optional[dict] = None,
    now: Optional[float] = None,
    emit: bool = True,
) -> Optional[dict]:
    """Record a run that didn't succeed. A NEW key (or one cleared before
    and failing again for a newer reason) is announced once
    (``run.unattended_failed``) and returned; a key already open is updated
    in place (its reason may sharpen) and None is returned — never a second
    notification for the same run."""
    now = time.time() if now is None else now
    me = this_device()
    item = {
        "key": key,
        "kind": kind,
        "name": _clip(name, 160),
        "by": by,
        "session": session,
        "device": device,
        "flight": flight,
        "plan_id": plan_id,
        "template": template,
        "reason": reason,
        "at": float(reason.get("at") or now),
        "seen_at": now,
        "state": "open",
        "origin": origin or me,
        "push": bool(push),
        "action": action or _default_action(kind, flight, plan_id, template, session),
    }
    with _LOCK:
        data = _load()
        old = data["items"].get(key)
        fresh = old is None or (
            old.get("state") == "cleared"
            and float(item["at"]) > float(old.get("cleared_at") or 0)
        )
        if not fresh:
            # Same run: keep its first sighting, take the newer words.
            merged = dict(old)
            if old.get("state") == "open":
                merged.update(
                    reason=reason,
                    session=session or old.get("session") or "",
                    seen_at=now,
                )
                data["items"][key] = merged
                _save(data, now)
            return None
        item["notified_at"] = now
        data["items"][key] = item
        _save(data, now)
    if emit:
        _emit("run.unattended_failed", item)
    return item


def clear(
    key: str, why: str = "succeeded", now: Optional[float] = None
) -> Optional[dict]:
    """Close the open item ``key`` (``why``: succeeded | ran | dismissed |
    cleared_there) and say so (``run.unattended_cleared``) — the bell row,
    the Decisions card and the phone's push go. None when it wasn't open."""
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        old = data["items"].get(key)
        if not isinstance(old, dict) or old.get("state") != "open":
            return None
        old = dict(old, state="cleared", cleared_at=now, cleared_why=why)
        data["items"][key] = old
        _save(data, now)
    _emit("run.unattended_cleared", old)
    return old


def _default_action(
    kind: str, flight: str, plan_id: str, template: str, session: str
) -> dict:
    """What the card's main button does: Retry the route's stop, Run the
    schedule now, or Open the session."""
    if flight:
        return {"kind": "retry", "flight": flight}
    if plan_id:
        return {"kind": "run_plan", "plan_id": plan_id}
    if template:
        return {"kind": "run_template", "template": template}
    if session:
        return {"kind": "open", "session": session}
    return {"kind": "none"}


def detail_line(item: dict) -> str:
    """The notification's body: the reason, then the fix."""
    r = item.get("reason") or {}
    text = str(r.get("text") or "")
    fix = str(r.get("fix") or "")
    return (text + (" — " + fix if fix else "")).strip()


def title_line(item: dict) -> str:
    """ "Scheduled run of “Weekly post” didn't succeed"."""
    by = BY_WORDS.get(str(item.get("by") or ""), "automatic")
    name = str(item.get("name") or "")
    head = "%s run" % by.capitalize()
    if name:
        head += " of “%s”" % name
    if item.get("kind") == "missed" or (item.get("reason") or {}).get("code") in (
        "missed",
        "device_offline",
    ):
        return head + " didn't start"
    return head + " didn't succeed"


def _emit(event: str, item: dict) -> None:
    try:
        from backend.web.core import events

        data = dict(item)
        data["title"] = title_line(item)
        data["detail"] = detail_line(item)
        events.BUS.emit(event, session=str(item.get("session") or ""), data=data)
    except Exception:  # noqa: BLE001 — an alert never breaks its caller
        pass


# --------------------------------------------------------------------------- #
# Routes (core.flight_driver._announce calls this on every change)
# --------------------------------------------------------------------------- #
def flight_key(flight: dict) -> str:
    return "flight:%s" % flight.get("id")


def _row_for(title: str) -> Optional[dict]:
    if not title:
        return None
    try:
        from backend.web.core import events

        for row in events.sessions_snapshot():
            if isinstance(row, dict) and row.get("title") == title:
                return row
    except Exception:  # noqa: BLE001
        pass
    return None


def on_flight(before: Optional[dict], after: Optional[dict]) -> Optional[dict]:
    """An unattended route changed: halted (or parked on a failed stop) →
    its item, raised once (returned when raised now, so the caller marks
    the route's own ``flight.finished`` / ``needs_you`` as covered); done →
    the item clears (it succeeded on retry); cancelled → it clears too (a
    person dealt with it). Never raises."""
    try:
        if not is_unattended(after):
            return None
        key = flight_key(after)
        state = after.get("state")
        if state == "done":
            clear(key, "succeeded")
            return None
        if state == "cancelled":
            clear(key, "cancelled")
            return None
        parked = state == "waiting_you" and any(
            (ss.get("detail") or {}).get("failed_reason")
            for ss in (after.get("step_states") or {}).values()
        )
        if state != "halted" and not parked:
            return None
        if before and before.get("state") == state and get(key) is not None:
            return None
        row = _row_for(str(after.get("session") or ""))
        reason = flight_reason(after, row, "") or make_reason(
            "step_failed", after.get("reason") or "A stop failed"
        )
        return _report_flight(after, reason)
    except Exception:  # noqa: BLE001
        return None


def _report_flight(
    flight: dict, reason: dict, now: Optional[float] = None
) -> Optional[dict]:
    item = report(
        flight_key(flight),
        kind="flight",
        name=str(
            flight.get("plan_name") or (flight.get("subject") or {}).get("title") or ""
        ),
        reason=reason,
        by=str(flight.get("by") or ""),
        session=str(flight.get("session") or ""),
        flight=str(flight.get("id") or ""),
        plan_id=str(flight.get("plan_id") or ""),
        now=now,
    )
    _note_failure(flight, reason)
    return item


def _note_failure(flight: dict, reason: dict) -> None:
    """Keep the reason on the route itself (``flight.failure``): its
    session row carries it to every surface and every linked device."""
    try:
        from backend.web.core import flights

        def fn(f: dict) -> None:
            f["failure"] = dict(reason)

        flights.mutate(str(flight.get("id") or ""), fn)
    except Exception:  # noqa: BLE001
        pass


def failure_of(flight: dict) -> Optional[dict]:
    """A route's ``failure`` for its row: the stored one while it is still
    stopped, else None (a retry that runs again drops it from the row)."""
    if not is_unattended(flight):
        return None
    if flight.get("state") not in ("halted", "waiting_you", "running"):
        return None
    f = normalize_reason(flight.get("failure"))
    if f is None:
        return None
    item = get(flight_key(flight))
    if item is not None and item.get("state") != "open":
        return None
    return f


# --------------------------------------------------------------------------- #
# Scans
# --------------------------------------------------------------------------- #
#: Reasons read off the session (they go when the agent gets going).
_SESSION_CODES = frozenset({"signed_out", "dialog", "usage_limit", "stalled"})


def scan_flights(now: float, flights: List[dict], rows: Dict[str, dict]) -> List[dict]:
    """Unattended routes still in the air whose agent never ran (signed
    out, a prompt nobody answered, a limit) or that stalled → raised items."""
    raised = []
    for f in flights:
        if not is_unattended(f) or f.get("state") not in ("running", "waiting_you"):
            continue
        reason = None
        row = rows.get(str(f.get("session") or ""))
        if _agent_stop(f) is not None:
            reason = session_reason(row, "", now)
            if reason is not None:
                reason["step"] = _clip(_agent_stop(f).get("title") or "", 120)
        if reason is None:
            reason = stall_reason(f, flights, now)
        if reason is None:
            # Its agent got going after all (logged in, the prompt
            # answered): the item it raised goes.
            item = get(flight_key(f))
            if (
                item
                and item.get("state") == "open"
                and (item.get("reason") or {}).get("code") in _SESSION_CODES
                and row
                and row.get("activity") == "working"
            ):
                clear(flight_key(f), "recovered", now)
            continue
        item = _report_flight(f, reason, now)
        if item:
            raised.append(item)
    return raised


def scan_templates(
    now: float, rows: Dict[str, dict], runs: Optional[dict] = None
) -> List[dict]:
    """Each template's last scheduled session, for :data:`TEMPLATE_WATCH_S`
    after it started: an agent that never ran is that run's item; a session
    that then works clears it."""
    from backend.web.core import template_schedule as ts

    runs = ts.load_runs() if runs is None else runs
    raised = []
    for name, rec in runs.items():
        if not isinstance(rec, dict) or rec.get("last_trigger") != "schedule":
            continue
        at = float(rec.get("last_run_at") or 0)
        title = str(rec.get("last_session") or "")
        if not title or now - at > TEMPLATE_WATCH_S:
            continue
        key = "template:%s:%d" % (name, int(at))
        row = rows.get(title)
        reason = session_reason(row, "", now)
        if reason is None:
            if row and row.get("activity") == "working":
                clear(key, "succeeded", now)
            continue
        item = report(
            key,
            kind="template",
            name=name,
            reason=reason,
            by="schedule",
            session=title,
            template=name,
            action={"kind": "open", "session": title},
            now=now,
        )
        if item:
            raised.append(item)
    return raised


def report_template_failure(
    tpl_name: str, err: str, at: float, *, refusal: Optional[dict] = None
) -> Optional[dict]:
    """A template's scheduled run couldn't start (refused, or its create
    failed): its item, with the launch's own words."""
    code = "refused"
    fix = "Fix it, then press Run it now"
    reason_code = str((refusal or {}).get("reason") or "")
    if "folder" in reason_code or "folder" in err:
        code, fix = "folder_missing", "Edit the template and pick a folder that exists"
    elif "agent" in reason_code or "not installed" in err:
        code, fix = (
            "agent_missing",
            "Install the agent here (Settings → Agents), then Run it now",
        )
    return report(
        "template:%s:%d" % (str(tpl_name).strip().lower(), int(at)),
        kind="template",
        name=tpl_name,
        reason=make_reason(
            code,
            "Couldn't start: %s" % err,
            fix,
            retry="Run it now starts a new run",
            at=at,
            source="launch",
        ),
        by="schedule",
        template=tpl_name,
        now=at,
    )


def report_plan_failure(
    plan: dict, trigger: str, err: str, at: float
) -> Optional[dict]:
    """A saved route's unattended run couldn't take off: its item."""
    code = "refused"
    fix = "Fix it, then press Run it now"
    low = err.lower()
    if "folder" in low or "no such file" in low or "not a git" in low:
        code, fix = "folder_missing", "Open the route and pick a folder that exists"
    elif "not installed" in low:
        code, fix = (
            "agent_missing",
            "Install the agent here (Settings → Agents), then Run it now",
        )
    return report(
        "plan:%s:%d" % (plan.get("id"), int(at)),
        kind="plan",
        name=str(plan.get("name") or ""),
        reason=make_reason(
            code,
            "Couldn't start: %s" % err,
            fix,
            retry="Run it now takes it off again",
            at=at,
            source="launch",
        ),
        by=trigger if trigger in UNATTENDED_BY else "schedule",
        plan_id=str(plan.get("id") or ""),
        now=at,
    )


def report_trigger_error(plan: dict, kind: str, err: str, at: float) -> Optional[dict]:
    """A watched-branch trigger's check errored (it can't tell whether to
    fire): one item per plan until it works again."""
    return report(
        "trigger:%s" % plan.get("id"),
        kind="trigger",
        name=str(plan.get("name") or ""),
        reason=make_reason(
            "trigger_error",
            "Can't watch the branch: %s" % err,
            "Check the repository and its remote, then it tries again by itself",
            at=at,
            source="trigger",
        ),
        by=kind,
        plan_id=str(plan.get("id") or ""),
        now=at,
    )


def scan_pipeline(now: float, ledger: Optional[List[dict]] = None) -> List[dict]:
    """The ticket pipeline's failed tickets of the last day (its ledger's
    newest entry per ticket) → items; a ticket that later completes clears."""
    if ledger is None:
        ledger = _pipeline_ledger()
    latest: Dict[str, dict] = {}
    for e in ledger:
        if isinstance(e, dict) and isinstance(e.get("story_id"), str):
            latest[e["story_id"]] = e
    raised = []
    for slug, e in latest.items():
        at = _iso_epoch(e.get("processed_at"))
        if not at or now - at > MISSED_WINDOW_S:
            continue
        key = "ticket:%s" % slug
        if e.get("status") == "completed":
            clear(key, "succeeded", now)
            continue
        if e.get("status") != "failed":
            continue
        why = str(e.get("failure_reason") or "it failed")
        item = report(
            key,
            kind="ticket",
            name=slug,
            reason=make_reason(
                "ticket_failed",
                "Ticket %s couldn't be worked on: %s" % (slug, why),
                "Fix it, then start the ticket again from Intake",
                at=at,
                source="pipeline",
            ),
            by="intake",
            action={"kind": "intake", "ticket": slug},
            now=now,
        )
        if item:
            raised.append(item)
    return raised


_LEDGER_CACHE: Dict[str, object] = {"mtime": None, "rows": []}


def _pipeline_ledger() -> List[dict]:
    try:
        from backend.web.core import ticket_start

        path = os.path.join(str(ticket_start._REPO_ROOT), "state.json")
        mtime = os.path.getmtime(path)
        if _LEDGER_CACHE["mtime"] == mtime:
            return list(_LEDGER_CACHE["rows"])  # type: ignore[arg-type]
        data = read_json(path, {}, expect=dict)
        rows = data.get("processed_stories")
        rows = (
            [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        )
        _LEDGER_CACHE.update(mtime=mtime, rows=rows)
        return rows
    except Exception:  # noqa: BLE001 — no pipeline, nothing to read
        return []


def _iso_epoch(raw) -> float:
    import datetime as _dt

    try:
        return _dt.datetime.fromisoformat(str(raw)).timestamp()
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- #
# Linked devices
# --------------------------------------------------------------------------- #
def adopt_remote(
    device: str, remote_items: List[dict], now: Optional[float] = None
) -> List[dict]:
    """Items another device reported about its own runs → items here (same
    key: a run told once whichever device relays it; ``push`` off — the
    device it ran on pushes the phone). One it cleared clears here."""
    now = time.time() if now is None else now
    raised = []
    for it in remote_items or []:
        if not isinstance(it, dict) or not it.get("key"):
            continue
        key = str(it["key"])
        if it.get("state") == "cleared":
            clear(key, "cleared_there", now)
            continue
        reason = normalize_reason(it.get("reason"))
        if reason is None:
            continue
        reason["device"] = reason["device"] or device
        item = report(
            key,
            kind=str(it.get("kind") or "flight"),
            name=str(it.get("name") or ""),
            reason=reason,
            by=str(it.get("by") or "schedule"),
            session=_remote_title(device, str(it.get("session") or "")),
            device=device,
            flight=str(it.get("flight") or ""),
            plan_id=str(it.get("plan_id") or ""),
            template=str(it.get("template") or ""),
            origin=str(it.get("origin") or device),
            push=False,
            action=(
                {
                    "kind": "open",
                    "session": _remote_title(device, str(it.get("session") or "")),
                }
                if it.get("session")
                else {"kind": "none"}
            ),
            now=now,
        )
        if item:
            raised.append(item)
    return raised


def _remote_title(device: str, title: str) -> str:
    if not title or "::" in title:
        return title
    return "%s::%s" % (device, title)


async def scan_remote(now: float) -> List[dict]:
    """Ask each connected device for its own items (``GET
    /api/unattended?mine=1``) and adopt them."""
    try:
        from backend.web.core import remote
    except Exception:  # noqa: BLE001
        return []
    raised: List[dict] = []
    for dev in remote.connected_devices():
        status, body = await remote.get_json(
            dev, "/api/unattended?mine=1&cleared=1", timeout=4.0
        )
        if status != 200 or not isinstance(body, dict):
            continue
        got = body.get("items")
        if isinstance(got, list):
            raised += adopt_remote(str(dev.get("key") or ""), got, now)
    return raised


# --------------------------------------------------------------------------- #
# The missed-run watchdog
# --------------------------------------------------------------------------- #
def due_times(sched: dict, start: float, end: float, limit: int = 200) -> List[float]:
    """Every due epoch of ``sched`` in ``(start, end]``, oldest first."""
    from backend.web.core import template_schedule as ts

    out: List[float] = []
    at: Optional[float] = start
    while at is not None and len(out) < limit:
        at = ts.next_due(at, sched)
        if at is None or at > end:
            break
        out.append(at)
    return out


def missed_dues(
    sched: Optional[dict],
    rec: Optional[dict],
    now: float,
    window: float = MISSED_WINDOW_S,
) -> List[float]:
    """The due times of the last ``window`` that produced no run: no history
    entry (started, failed or skipped) between the due time and the next
    one. A paused schedule, a skipped-by-hand slot, a slot before the
    schedule was set and one still inside :data:`MISSED_LATE_S` never
    count. Pure."""
    if not sched or sched.get("paused"):
        return []
    rec = rec or {}
    armed = float(rec.get("armed_at") or 0)
    if not armed:
        return []
    start = max(armed, now - window)
    dues = due_times(sched, start, now - MISSED_LATE_S)
    if not dues:
        return []
    hist = [h for h in rec.get("history") or [] if isinstance(h, dict)]
    ats = sorted(float(h.get("at") or 0) for h in hist)
    skip_until = float(sched.get("skip_until") or 0)
    out = []
    for i, due in enumerate(dues):
        if due <= skip_until:
            continue
        nxt = dues[i + 1] if i + 1 < len(dues) else now + 1
        if any(due - 60 <= a < nxt for a in ats):
            continue
        out.append(due)
    return out


#: This process's start, and the last time a tick ran (in memory): a due time
#: in a gap between ticks fell while the computer slept.
_BOOT_AT = time.time()
_TICKS: List[float] = []


def why_missed(due: float, meta: dict, boot_at: float, ticks: List[float]) -> str:
    """Why nothing ran at ``due`` on THIS device, in words."""
    last_alive = float(meta.get("last_alive") or 0)
    if due < boot_at:
        if last_alive and last_alive < due:
            return (
                "MindFlock wasn't running then (it stopped at %s and started again at %s)"
                % (
                    _clock(last_alive),
                    _clock(boot_at),
                )
            )
        return "MindFlock wasn't running then (it started at %s)" % _clock(boot_at)
    before = [t for t in ticks if t <= due]
    after = [t for t in ticks if t > due]
    if before and after and after[0] - before[-1] > 5 * TICK_S:
        return "this computer was asleep then (from %s to %s)" % (
            _clock(before[-1]),
            _clock(after[0]),
        )
    return "the schedule didn't start it"


def _clock(at: float) -> str:
    try:
        return time.strftime("%a %H:%M", time.localtime(at))
    except (OverflowError, OSError, ValueError):
        return "?"


def _schedules() -> List[Tuple[str, str, str, Optional[dict], dict]]:
    """``(kind, key, name, schedule, run record)`` for every scheduled
    template (``template``) and saved route (``plan``)."""
    from backend.web.core import template_schedule as ts

    out: List[Tuple[str, str, str, Optional[dict], dict]] = []
    try:
        from backend.web.addons import templates

        truns = ts.load_runs()
        for tpl in templates.list_templates():
            sched = ts.schedule_or_none(tpl.get("schedule"))
            if sched:
                key = ts._key(tpl.get("name"))
                out.append(
                    (
                        "template",
                        key,
                        str(tpl.get("name") or ""),
                        sched,
                        truns.get(key) or {},
                    )
                )
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import flights

        pruns = ts.load_runs(ts.flight_runs_path())
        for row in ts.flight_plan_rows(flights.list_plans()):
            sched = ts.schedule_or_none(row.get("schedule"))
            if sched:
                key = ts._key(row["name"])
                out.append(
                    (
                        "plan",
                        key,
                        str(row["plan"].get("name") or ""),
                        sched,
                        pruns.get(key) or {},
                    )
                )
    except Exception:  # noqa: BLE001
        pass
    return out


def scan_missed(
    now: float,
    *,
    schedules: Optional[List[Tuple[str, str, str, Optional[dict], dict]]] = None,
    here: Optional[bool] = None,
    runner: Optional[str] = None,
    runner_seen: Optional[Callable[[str], Tuple[bool, float]]] = None,
    first_watcher: Optional[bool] = None,
) -> List[dict]:
    """The watchdog: each schedule whose due times of the last day produced
    no run gets ONE "didn't start" item (its newest missed time and how
    many), with why and Run it now; a schedule that ran again since clears
    it.

    On the device that fires schedules the reason is this device's (it
    wasn't running, it slept). On another device, only when the device that
    fires them was offline over a due time (it can't say for itself): "it
    didn't start on <device>: offline" — pushed by the first of the other
    devices only (``first_watcher``)."""
    from backend.web.core import template_schedule as ts

    if here is None:
        here = ts.automation_here()
    if schedules is None:
        schedules = _schedules()
    with _LOCK:
        meta = _load()["meta"]
    raised: List[dict] = []
    for kind, key, name, sched, rec in schedules:
        akey = "missed:%s:%s" % (kind, key)
        if here:
            missed = missed_dues(sched, rec, now)
            why = lambda due: why_missed(
                due, meta, _BOOT_AT, list(_TICKS)
            )  # noqa: E731
            device, push, code = "", True, "missed"
        else:
            runner = runner if runner is not None else _runner_name()
            if not runner:
                continue
            seen = runner_seen or _runner_seen
            reachable, last_seen = seen(runner)
            if reachable:
                continue  # it is up: it says for itself
            dues = due_times(
                sched or {},
                max(
                    now - MISSED_WINDOW_S,
                    float(rec.get("armed_at") or 0) or now - MISSED_WINDOW_S,
                ),
                now - MISSED_LATE_S,
            )
            missed = (
                [d for d in dues if d > last_seen]
                if sched and not sched.get("paused")
                else []
            )
            why = lambda due: "%s was offline then" % runner  # noqa: E731
            device = runner
            push = _first_watcher(runner) if first_watcher is None else first_watcher
            code = "device_offline"
        if not missed:
            item = get(akey)
            if (
                item
                and item.get("state") == "open"
                and _ran_since(rec, float(item.get("at") or 0))
            ):
                clear(akey, "ran", now)
            continue
        last = missed[-1]
        n = len(missed)
        text = "Didn't start at %s: %s" % (_clock(last), why(last))
        if n > 1:
            text += " — %d runs missed in the last day" % n
        reason = make_reason(
            code,
            text,
            "Press Run it now to run it, or check that %s stays awake at its times"
            % ("this computer" if here else device),
            retry="Run it now starts it now",
            at=last,
            device=device,
            source="watchdog",
        )
        item = report(
            akey,
            kind="missed",
            name=name,
            reason=reason,
            by="schedule",
            device=device,
            plan_id=key if kind == "plan" else "",
            template=name if kind == "template" else "",
            push=push,
            action=(
                {"kind": "run_plan", "plan_id": key}
                if kind == "plan"
                else {"kind": "run_template", "template": name}
            ),
            now=now,
        )
        if item:
            raised.append(item)
    return raised


def _ran_since(rec: dict, at: float) -> bool:
    return any(
        float(h.get("at") or 0) > at
        for h in (rec.get("history") or [])
        if isinstance(h, dict)
    )


def _runner_name() -> str:
    try:
        from backend.web.core import settings_hooks

        return str(settings_hooks.automation_device() or "")
    except Exception:  # noqa: BLE001
        return ""


def _runner_seen(name: str) -> Tuple[bool, float]:
    """``(reachable now, last answered)`` for the device called ``name``."""
    try:
        from backend.web.core import remote

        dev = remote.find_device(name)
        if not dev:
            return True, 0.0  # unknown: never accuse it
        return bool(dev.get("reachable")), remote.last_seen(str(dev.get("key") or ""))
    except Exception:  # noqa: BLE001
        return True, 0.0


def _first_watcher(runner: str) -> bool:
    """Whether THIS device is the one that pushes about ``runner`` being
    offline: the first by name of the reachable devices other than it."""
    try:
        from backend.web.core import remote

        me = this_device()
        names = {me} | {
            str(d.get("key") or "")
            for d in remote.connected_devices()
            if remote.name_key(str(d.get("key") or "")) != remote.name_key(runner)
        }
        names.discard("")
        return bool(me) and min(names) == me
    except Exception:  # noqa: BLE001
        return True


# --------------------------------------------------------------------------- #
# Schedule health (the Schedule dialog, the CLI)
# --------------------------------------------------------------------------- #
def health(
    kind: str,
    key: str,
    sched: Optional[dict],
    rec: Optional[dict],
    now: Optional[float] = None,
) -> dict:
    """A schedule's last outcome: ``{state, at, text, reason?, missed,
    missed_at?}`` — ``state`` one of ``running`` | ``succeeded`` | ``failed``
    | ``did_not_start`` | ``skipped`` | ``stopped`` | ``none``; ``missed`` the due times of
    the last day with no run. Never raises."""
    now = time.time() if now is None else now
    rec = rec or {}
    out: dict = {"state": "none", "at": None, "text": "", "missed": 0}
    try:
        hist = [h for h in rec.get("history") or [] if isinstance(h, dict)]
        last = hist[0] if hist else None
        if last is not None:
            out["at"] = last.get("at")
            if last.get("skipped"):
                out.update(state="skipped", text="Skipped: %s" % last["skipped"])
            elif last.get("error") or last.get("status") == "failed":
                out.update(
                    state="did_not_start",
                    text="Didn't start: %s"
                    % (last.get("error") or last.get("reason") or ""),
                )
                item = _item_for(kind, key, last)
                if item:
                    out["reason"] = item.get("reason")
            else:
                out.update(_outcome(kind, key, last))
        missed = missed_dues(sched, rec, now)
        if missed:
            out["missed"] = len(missed)
            out["missed_at"] = missed[-1]
        item = get("missed:%s:%s" % (kind, key))
        if item and item.get("state") == "open":
            out["missed"] = max(out["missed"], 1)
            out["missed_at"] = out.get("missed_at") or item.get("at")
            out.setdefault("reason", item.get("reason"))
    except Exception:  # noqa: BLE001
        pass
    return out


def _item_for(kind: str, key: str, entry: dict) -> Optional[dict]:
    at = int(float(entry.get("at") or 0))
    return get("%s:%s:%d" % ("plan" if kind == "plan" else "template", key, at))


def _outcome(kind: str, key: str, entry: dict) -> dict:
    """A started run's outcome: its route's state (a saved route), else its
    session's item and row (a template)."""
    if kind == "plan" and entry.get("flight"):
        try:
            from backend.web.core import flights

            f = flights.get(str(entry["flight"]))
        except Exception:  # noqa: BLE001
            f = None
        if f is None:
            return {"state": "succeeded", "text": "Ran"}
        st = f.get("state")
        if st == "done":
            return {"state": "succeeded", "text": "Succeeded"}
        if st in ("halted",) or (st == "waiting_you" and failure_of(f)):
            r = failure_of(f) or step_reason(f)
            return {
                "state": "failed",
                "text": "Failed: %s" % ((r or {}).get("text") or f.get("reason") or ""),
                "reason": r,
            }
        if st == "cancelled":
            return {"state": "stopped", "text": "Stopped before the end"}
        if st == "waiting_you":
            return {"state": "running", "text": "Waiting for you"}
        r = failure_of(f)
        if r:
            return {"state": "failed", "text": "Failed: %s" % r["text"], "reason": r}
        return {"state": "running", "text": "Running"}
    item = get("template:%s:%d" % (key, int(float(entry.get("at") or 0))))
    if item and item.get("state") == "open":
        r = item.get("reason") or {}
        return {
            "state": "failed",
            "text": "Failed: %s" % r.get("text", ""),
            "reason": r,
        }
    row = _row_for(str(entry.get("session") or ""))
    if row and row.get("activity") == "working":
        return {"state": "running", "text": "Running"}
    return {"state": "succeeded", "text": "Ran"}


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #
async def tick(now: Optional[float] = None) -> List[dict]:
    """One scan of everything (:data:`TICK_S`): routes, template runs, the
    pipeline, the linked devices; the watchdog at boot and hourly. Returns
    what it raised (tests)."""
    import asyncio

    now = time.time() if now is None else now
    raised: List[dict] = []
    rows = {
        str(r.get("title")): r
        for r in _snapshot()
        if isinstance(r, dict) and r.get("title")
    }
    try:
        from backend.web.core import flights

        fl = await asyncio.to_thread(flights.list_flights)
        raised += await asyncio.to_thread(scan_flights, now, fl, rows)
    except Exception:  # noqa: BLE001
        pass
    for step in (
        lambda: scan_templates(now, rows),
        lambda: scan_pipeline(now),
    ):
        try:
            raised += await asyncio.to_thread(step)
        except Exception:  # noqa: BLE001
            pass
    try:
        raised += await scan_remote(now)
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        data = _load()
        meta = data["meta"]
        due = (
            now - float(meta.get("missed_at") or 0) >= MISSED_EVERY_S
            and now - _BOOT_AT >= MISSED_FIRST_S
        )
    if due:
        try:
            raised += await asyncio.to_thread(scan_missed, now)
        except Exception:  # noqa: BLE001
            pass
    _TICKS.append(now)
    del _TICKS[:-200]
    with _LOCK:
        data = _load()
        data["meta"]["last_alive"] = now
        if due:
            data["meta"]["missed_at"] = now
        _save(data, now)
    return raised


def _snapshot() -> List[dict]:
    try:
        from backend.web.core import events

        return events.sessions_snapshot()
    except Exception:  # noqa: BLE001
        return []


async def run_loop() -> None:
    """Forever: :func:`tick` every :data:`TICK_S` (server.py starts it; off
    under pytest). One bad pass never stops it. The first pass waits out
    the boot quiet window (core.state_events): rows read right after a start
    are not settled yet."""
    import asyncio

    try:
        from backend.web.core import state_events

        quiet = float(getattr(state_events, "_BOOT_QUIET_SECONDS", 30.0))
    except Exception:  # noqa: BLE001
        quiet = 30.0
    await asyncio.sleep(quiet + 15.0)
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001
            try:
                from backend import log

                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("unattended tick failed: %v", err)
            except Exception:  # noqa: BLE001
                pass
        await asyncio.sleep(TICK_S)
