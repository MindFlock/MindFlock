"""What a scheduled job costs: how long each run takes, the tokens it spends,
and how much of Claude's 5-hour window and weekly limit it eats.

A *job* is something that starts by itself or from one click: a template
(``template:<name>``: its schedule and its Run now) or a saved route
(``route:<plan id>``: its schedule, its triggers and its Run now) —
:mod:`backend.web.core.template_schedule` fires both and calls
:func:`open_run` the moment a run starts.

**A run's life.** :func:`open_run` records the job, the sessions it started
and a CACHE-ONLY reading of the Claude usage meter (no network, ever, at
start). The schedule loop's tick (:func:`tick`) then watches every open run:

* it notes, per session, whether it has been seen busy, keeps the latest
  token reading (a session closed later would take its figures with it), and
  whether any OTHER session was working meanwhile (``shared``);
* on its first look it snapshots the whole fleet's token totals
  (``fleet_before``), the baseline the attribution below needs;
* a run is DONE when its route's flight has ended (``done`` / ``cancelled`` /
  ``halted``), or when every session it started is gone, or idle after it was
  seen working (or after its turn ended — the ``session.turn_ended`` signal
  the flight driver keeps) for :data:`SETTLE_S` (an autopilot's commit/push
  turn lands inside that). A run open past :data:`MAX_OPEN_S` is closed as
  ``timed_out``. Open runs live in the store, so a restart loses none: the
  next tick carries on.

On close the meter is read through the shared cached reading
(``claude_usage_api.live_usage``: one fetch per minute per machine at most,
only when a run closes) and :func:`measure` turns the before/after readings
into the run's share.

**The account** (SPEC §13.2: a pool of accounts per agent). A run records
the account its sessions ran on (``account``: the pool id, ``"default"`` =
the agent's own login; ``account_label`` its name when the run closed;
``accounts``: every account seen, in order). The meter is THAT account's:
the own login's through the machine reading above, any other account's
from its own kept reading (``claude_usage_api.account_reading``, a file
read: the statusline feed or an earlier own-token read; never a fetch, never
a login touched). The account is known once the tracker sees a session (its
first look); when it is not the one the start reading came from, the
"before" reading is taken again then, from the right account. The fleet a
run's share is taken against is the Claude sessions on the SAME account
(only they move that meter). A run whose sessions ran on more than one
account (a switch at a limit) gets ``switched: true`` and no percents: no
one meter saw all of its work.

**The math** (pure functions, injected inputs):

* :func:`window_part` — the meter's move over the run, per window. A window
  that reset mid-run (its end moved forward, or the percent went DOWN) gives
  the after value as the run's part since the reset, flagged ``reset``.
* :func:`job_share` — the job's fraction of the fleet's work over the run:
  its sessions' estimated cost ÷ every Claude session's cost added over the
  same interval (tokens when no cost is known), clamped to [0, 1].
* :func:`attribute` — the job's percent: the move × that share when the
  fleet total is known; else the raw move, flagged ``shared`` when other
  sessions were busy (the number then also holds their work).
* A job on another agent gets duration and tokens; its percents are None.

The store is ``<config dir>/job_usage.json`` (``$MINDFLOCK_JOB_USAGE_FILE``
for tests): ``{"open": [run], "jobs": {id: {kind, key, name, runs}}}``, the
last :data:`RUNS_MAX` finished runs per job, newest first. Written atomically
under a thread lock plus an advisory file lock (two servers share one home).

:func:`summaries` is what ``GET /api/job-usage`` answers: per job the run
count, average and median duration, average tokens, average percent of each
window, how often its schedule runs a week (:func:`runs_per_week`, from
:mod:`backend.web.core.cronspec`) and so what share of a week it eats.
"""

from __future__ import annotations

import datetime as _dt
import os
import statistics
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.fsutil import atomic_write_json, read_json

_FILE_NAME = "job_usage.json"
_LOCK = threading.Lock()
_FLOCK_WAIT_S = 5.0

#: Finished runs kept per job.
RUNS_MAX = 50
#: Runs sent with each job's summary (the card's expand, the popover).
RECENT_MAX = 10
#: Every session idle this long (after it worked) closes the run.
SETTLE_S = 90.0
#: A session never seen working is taken as finished after this long idle.
NEVER_BUSY_S = 1800.0
#: A run still open after this long is closed as ``timed_out``.
MAX_OPEN_S = 24 * 3600.0
#: How old a meter reading may be when a run closes.
METER_MAX_AGE = 600.0
#: Activities that mean the session is still on the job.
BUSY = frozenset({"working", "clarify", "limit"})
#: A row listed before its agent was read (server.UNREAD_ACTIVITY): not
#: usage, and not a sign that the run finished either.
UNREAD = "starting"
#: Flight states that end a route's run.
FLIGHT_ENDED = frozenset({"done", "cancelled", "halted"})
#: A job kind -> the id prefix.
KINDS = ("template", "route")
_TOKEN_KEYS = ("in", "out", "cache_read", "cache_write")


# --------------------------------------------------------------------------- #
# Pure math
# --------------------------------------------------------------------------- #
def _num(x) -> Optional[float]:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None  # NaN -> None


def meter_reading(live: Optional[dict], now: Optional[float] = None) -> Optional[dict]:
    """A normalized Claude usage reading (``claude_usage_api._normalize``'s
    shape) -> ``{"session": pct|None, "session_end", "weekly": pct|None,
    "weekly_end", "at"}``; None when it holds neither window."""
    if not isinstance(live, dict):
        return None
    out: dict = {"at": _num(live.get("fetched_at")) or (now or time.time())}
    any_window = False
    for name in ("session", "weekly"):
        w = live.get(name) if isinstance(live.get(name), dict) else None
        pct = _num((w or {}).get("percent_used"))
        out[name] = pct
        out[name + "_end"] = _num((w or {}).get("end"))
        any_window = any_window or pct is not None
    return out if any_window else None


#: A window's end moving by more than this means it rolled over.
_END_SLACK_S = 120.0


def window_part(
    before_pct: Optional[float],
    before_end: Optional[float],
    after_pct: Optional[float],
    after_end: Optional[float],
) -> Tuple[Optional[float], bool]:
    """The meter's move over a run for ONE window -> ``(part, reset)``.

    None when either reading is missing. A reset (the window's end moved
    forward, or the percent went down) gives ``after_pct`` — what was used
    since the reset — flagged True."""
    if before_pct is None or after_pct is None:
        return None, False
    reset = after_pct < before_pct or (
        before_end is not None
        and after_end is not None
        and after_end - before_end > _END_SLACK_S
    )
    if reset:
        return max(0.0, after_pct), True
    return max(0.0, after_pct - before_pct), False


def work_of(tokens: Optional[dict]) -> Tuple[float, float]:
    """``(cost, tokens)`` of one token reading (``_session_tokens``' shape)."""
    t = tokens or {}
    total = sum(max(0.0, _num(t.get(k)) or 0.0) for k in _TOKEN_KEYS)
    return max(0.0, _num(t.get("cost")) or 0.0), total


def fleet_delta(before: Optional[dict], after: Optional[dict]) -> Optional[dict]:
    """The fleet's work over the run from two ``{title: {cost, tokens}}``
    snapshots -> ``{"cost", "tokens"}``. A session new since ``before``
    counts from 0; one that closed meanwhile is lost (so the share below is
    clamped). None when either snapshot is missing."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return None
    cost = tokens = 0.0
    for title, now_w in after.items():
        was = before.get(title) or {}
        cost += max(
            0.0, (_num(now_w.get("cost")) or 0.0) - (_num(was.get("cost")) or 0.0)
        )
        tokens += max(
            0.0, (_num(now_w.get("tokens")) or 0.0) - (_num(was.get("tokens")) or 0.0)
        )
    return {"cost": cost, "tokens": tokens}


def job_share(job: Tuple[float, float], fleet: Optional[dict]) -> Optional[float]:
    """The job's fraction of the fleet's work: by cost when both have one,
    else by tokens; clamped to [0, 1]. None when the fleet total is unknown
    or zero (nothing to divide by)."""
    if not fleet:
        return None
    jc, jt = job
    fc, ft = _num(fleet.get("cost")) or 0.0, _num(fleet.get("tokens")) or 0.0
    # The job's own sessions are part of the fleet: a fleet total below the
    # job's (a session closed mid-run) is raised to it.
    fc, ft = max(fc, jc), max(ft, jt)
    if jc > 0 and fc > 0:
        return min(1.0, jc / fc)
    if ft > 0:
        return min(1.0, jt / ft)
    return None


def attribute(
    part: Optional[float], share: Optional[float], others_busy: bool
) -> Tuple[Optional[float], bool]:
    """The job's percent of one window -> ``(pct, shared)``: ``part × share``
    when the share is known (``shared`` False: the others are taken out);
    else the raw part, ``shared`` True when other sessions were busy."""
    if part is None:
        return None, False
    if share is not None:
        return part * share, False
    return part, bool(others_busy)


def sum_tokens(readings: List[dict]) -> dict:
    """Several sessions' token readings added: the four counts + cost."""
    out = {k: 0 for k in _TOKEN_KEYS}
    cost = 0.0
    for r in readings:
        for k in _TOKEN_KEYS:
            out[k] += int(max(0.0, _num((r or {}).get(k)) or 0.0))
        cost += max(0.0, _num((r or {}).get("cost")) or 0.0)
    out["total"] = sum(out[k] for k in _TOKEN_KEYS)
    out["cost"] = round(cost, 4)
    return out


def measure(
    run: dict,
    ended_at: float,
    meter_after: Optional[dict],
    fleet_after: Optional[dict],
    claude: bool,
    how: str = "finished",
) -> dict:
    """An open run + what was read at its end -> the finished record."""
    started = _num(run.get("started_at"))
    started = ended_at if started is None else started
    toks = sum_tokens(list((run.get("tokens") or {}).values()))
    rec = {
        "id": run.get("id") or "",
        "trigger": run.get("trigger") or "",
        "started_at": started,
        "ended_at": ended_at,
        "duration_s": max(0.0, ended_at - started),
        "sessions": list(run.get("sessions") or []),
        "flight": run.get("flight") or "",
        "tokens": toks,
        "cost": toks["cost"],
        "agent": run.get("agent") or "",
        "how": how,
        "shared": bool(run.get("shared")),
        "session_pct": None,
        "weekly_pct": None,
    }
    if not claude:
        rec["metered"] = False
        return rec
    rec["metered"] = True
    before = (
        run.get("meter_before") if isinstance(run.get("meter_before"), dict) else None
    )
    after = meter_after if isinstance(meter_after, dict) else None
    rec["meter_before"] = before
    rec["meter_after"] = after
    fleet = fleet_delta(run.get("fleet_before"), fleet_after)
    share = job_share((toks["cost"], float(toks["total"])), fleet)
    rec["fleet"] = fleet
    rec["share"] = None if share is None else round(share, 4)
    any_shared = False
    for name in ("session", "weekly"):
        part, reset = window_part(
            (before or {}).get(name),
            (before or {}).get(name + "_end"),
            (after or {}).get(name),
            (after or {}).get(name + "_end"),
        )
        pct, shared = attribute(part, share, bool(run.get("shared")))
        rec[name + "_pct"] = None if pct is None else round(pct, 3)
        rec[name + "_raw_pct"] = None if part is None else round(part, 3)
        if reset:
            rec[name + "_reset"] = True
        any_shared = any_shared or shared
    # ``shared`` on a record: its percents are the raw move and include
    # other sessions' work (no fleet total to take them out with).
    rec["shared"] = any_shared
    rec["others_busy"] = bool(run.get("shared"))
    return rec


def close_decision(
    run: dict, obs: dict, now: float
) -> Tuple[Optional[str], float, dict]:
    """Whether an open run is over -> ``(how, ended_at, updates)``.

    ``how`` None = still running; ``"finished"`` / ``"closed"`` (its sessions
    are gone) / ``"flight_<state>"`` / ``"timed_out"``. ``updates`` are the
    run's bookkeeping fields to persist either way (``seen_busy``,
    ``idle_since``). ``obs``::

        {"sessions": {title: {"exists", "activity", "turn_ended_at"}},
         "flight": {"state"} | None}
    """
    started = _num(run.get("started_at"))
    started = now if started is None else started
    seen = dict(run.get("seen_busy") or {})
    sess = obs.get("sessions") or {}
    upd: dict = {}
    fl = obs.get("flight")
    if run.get("flight") and isinstance(fl, dict):
        state = str(fl.get("state") or "")
        if state in FLIGHT_ENDED or fl.get("gone"):
            return "flight_" + (state or "gone"), now, upd
    titles = list(run.get("sessions") or [])
    all_gone = bool(titles)
    finished = bool(titles)
    for title in titles:
        o = sess.get(title) or {}
        if not o.get("exists"):
            continue
        all_gone = False
        act = str(o.get("activity") or "")
        if act in BUSY:
            seen[title] = True
            finished = False
            continue
        if act == UNREAD:
            # Not read yet: neither work to count nor a sign it finished.
            finished = False
            continue
        te = _num(o.get("turn_ended_at")) or 0.0
        ended = te > 0 and te >= started
        if not (seen.get(title) or ended or now - started >= NEVER_BUSY_S):
            finished = False
    if seen != (run.get("seen_busy") or {}):
        upd["seen_busy"] = seen
    if titles and all_gone:
        return "closed", now, upd
    # A route whose flight is still flying is not finished, whatever its
    # session looks like between stops.
    if run.get("flight") and isinstance(fl, dict):
        finished = False
    if not titles and not run.get("flight"):
        finished = now - started >= NEVER_BUSY_S
    if now - started >= MAX_OPEN_S:
        return "timed_out", now, upd
    if not finished:
        if run.get("idle_since") is not None:
            upd["idle_since"] = None
        return None, now, upd
    idle = _num(run.get("idle_since"))
    if idle is None:
        upd["idle_since"] = now
        return None, now, upd
    if now - idle >= SETTLE_S:
        return "finished", idle, upd
    return None, now, upd


def runs_per_week(
    sched: Optional[dict], now: Optional[float] = None
) -> Optional[float]:
    """How many runs a week a normalized schedule makes (``{at, days}``,
    ``{cron}``, ``{once}``): 0 for a paused one, None for a one-off or none.
    A cron counts its slots over the next four weeks (a monthly one is ~0.23)."""
    if not isinstance(sched, dict):
        return None
    if sched.get("paused"):
        return 0.0
    if "once" in sched:
        return None
    if "cron" in sched:
        from backend.web.core import cronspec

        try:
            cron = cronspec.parse(str(sched["cron"]))
        except Exception:  # noqa: BLE001
            return None
        today = _dt.date.fromtimestamp(now if now is not None else time.time())
        per_day = len(cron.hours) * len(cron.minutes)
        days = sum(1 for i in range(28) if cron.day_ok(today + _dt.timedelta(days=i)))
        return round(days * per_day / 4.0, 2)
    if "at" in sched:
        return 5.0 if sched.get("days") == "weekdays" else 7.0
    return None


def _avg(xs: List[float]) -> Optional[float]:
    return round(sum(xs) / len(xs), 3) if xs else None


def summarize(runs: List[dict], per_week: Optional[float] = None) -> dict:
    """Finished runs (newest first) -> the job's averages."""
    runs = [r for r in runs or [] if isinstance(r, dict)]
    durs = [float(r.get("duration_s") or 0.0) for r in runs]
    toks = [float(((r.get("tokens") or {}).get("total")) or 0) for r in runs]
    costs = [float(r.get("cost") or 0.0) for r in runs]
    sess = [r["session_pct"] for r in runs if _num(r.get("session_pct")) is not None]
    week = [r["weekly_pct"] for r in runs if _num(r.get("weekly_pct")) is not None]
    out = {
        "runs": len(runs),
        "avg_duration_s": _avg(durs),
        "median_duration_s": round(statistics.median(durs), 1) if durs else None,
        "avg_tokens": round(sum(toks) / len(toks)) if toks else None,
        "avg_cost": _avg(costs),
        "avg_session_pct": _avg(sess),
        "avg_weekly_pct": _avg(week),
        "metered_runs": len(week) or len(sess),
        "shared_runs": sum(1 for r in runs if r.get("shared")),
        "runs_per_week": per_week,
        "week_share_pct": None,
        "last": runs[0] if runs else None,
    }
    if per_week is not None and out["avg_weekly_pct"] is not None:
        out["week_share_pct"] = round(per_week * out["avg_weekly_pct"], 3)
    return out


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    """``$MINDFLOCK_JOB_USAGE_FILE`` (tests), else ``<config dir>/job_usage.json``."""
    from backend.config.home_guard import guard

    env = os.environ.get("MINDFLOCK_JOB_USAGE_FILE")
    return guard(env or os.path.join(GetConfigDir(), _FILE_NAME), "job usage")


def load(path: Optional[str] = None) -> dict:
    with _LOCK:
        data = read_json(path or store_path(), {}, expect=dict)
    return _clean(data)


def _clean(data) -> dict:
    data = data if isinstance(data, dict) else {}
    opened = [r for r in data.get("open") or [] if isinstance(r, dict)]
    jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
    return {"open": opened, "jobs": dict(jobs)}


@contextmanager
def _writing(path: Optional[str] = None) -> Iterator[dict]:
    """One read-modify-write of the store: the thread lock, then an advisory
    lock on ``<store>.lock`` (another server on this home ticks too). Yields
    the loaded data; whatever it holds on exit is written."""
    from backend import compat

    target = path or store_path()
    with _LOCK:
        fd: Optional[int] = None
        try:
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            fd = os.open(target + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            fd = None
        if fd is not None:
            deadline = time.monotonic() + _FLOCK_WAIT_S
            while True:
                try:
                    compat.flock(fd, compat.LOCK_EX | compat.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        os.close(fd)
                        fd = None
                        break
                    time.sleep(0.01)
        try:
            data = _clean(read_json(target, {}, expect=dict))
            yield data
            atomic_write_json(target, data, prefix=".jobuse.")
        finally:
            if fd is not None:
                os.close(fd)


def rename_session(old: str, new: str, path: Optional[str] = None) -> int:
    """A renamed session: every run (open or kept) that lists it lists its
    new title, so an open run never reads it as gone (core.rename_stores).
    → runs changed."""
    if not old or not new or old == new:
        return 0
    n = 0
    with _writing(path) as data:
        runs = list(data["open"])
        for job in data["jobs"].values():
            if isinstance(job, dict) and isinstance(job.get("runs"), list):
                runs.extend(r for r in job["runs"] if isinstance(r, dict))
        for run in runs:
            titles = run.get("sessions")
            if isinstance(titles, list) and old in titles:
                run["sessions"] = [new if t == old else t for t in titles]
                n += 1
    return n


def job_id(kind: str, key: str) -> str:
    return "%s:%s" % (kind, str(key or "").strip().lower())


#: The pool id of an agent's own login (``auth_profiles.AMBIENT_ID``).
OWN_LOGIN = "default"


def _own(account: str) -> bool:
    return not account or account == OWN_LOGIN


def open_run(
    kind: str,
    key: str,
    name: str,
    trigger: str,
    sessions: List[str],
    *,
    flight: str = "",
    now: Optional[float] = None,
    meter: Optional[dict] = None,
    account: str = "",
    path: Optional[str] = None,
) -> Optional[dict]:
    """Start measuring one run (called as the run starts). ``account`` is
    the pool account it runs on when the caller knows it ("" = not known
    yet: the tracker's first look finds it). ``meter`` is the usage reading
    before it (default: that account's cached one, never a fetch). Never
    raises: measuring is never a reason a run fails."""
    try:
        now = time.time() if now is None else now
        if meter is None:
            meter = meter_reading(
                _cached_meter() if _own(account) else _account_meter(account), now
            )
        run = {
            "id": uuid.uuid4().hex[:12],
            "job": job_id(kind, key),
            "kind": kind,
            "key": str(key or "").strip().lower(),
            "name": name or key,
            "trigger": trigger,
            "started_at": now,
            "sessions": [s for s in sessions if s],
            "flight": flight or "",
            "meter_before": meter,
            "meter_account": account or OWN_LOGIN,
            "account": account,
            "accounts": [account] if account else [],
            "seen_busy": {},
            "idle_since": None,
            "shared": False,
            "tokens": {},
        }
        with _writing(path) as data:
            data["open"].append(run)
        return run
    except Exception:  # noqa: BLE001
        return None


def _finish(data: dict, run: dict, rec: dict) -> None:
    jid = run.get("job") or job_id(run.get("kind", ""), run.get("key", ""))
    job = dict(data["jobs"].get(jid) or {})
    job.update(kind=run.get("kind"), key=run.get("key"), name=run.get("name"))
    runs = [r for r in job.get("runs") or [] if isinstance(r, dict)]
    job["runs"] = ([rec] + runs)[:RUNS_MAX]
    data["jobs"][jid] = job


# --------------------------------------------------------------------------- #
# Reading the live world (all injectable for tests)
# --------------------------------------------------------------------------- #
def _cached_meter() -> Optional[dict]:
    """The machine's last Claude usage reading WITHOUT fetching."""
    try:
        from backend.providers import claude_usage_api as api

        # A Claude session's own statusline report is a local file: the
        # freshest reading there is without a fetch.
        api._fold_statusline()
        shared = api._shared()
        return shared.view(shared.load(), time.time(), METER_MAX_AGE)
    except Exception:  # noqa: BLE001
        return None


def _live_meter() -> Optional[dict]:
    """The shared cached reading (one fetch a minute per machine at most)."""
    try:
        from backend.providers import claude_usage_api as api

        return api.live_usage(max_age=METER_MAX_AGE)
    except Exception:  # noqa: BLE001
        return None


def _account_meter(account: str) -> Optional[dict]:
    """One pooled Claude account's own kept reading (not the own login):
    the newest statusline report from a session on it, else an earlier
    own-token read. File reads only — never a fetch, never a login read
    with or renewed."""
    try:
        from backend.providers import claude_usage_api as api

        got = api.account_reading(account, fetch=False)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(got, dict):
        return None
    at = _num(got.get("fetched_at"))
    if at is not None and time.time() - at > METER_MAX_AGE:
        return None
    return got


def _account_of(inst) -> str:
    """The pool account ``inst`` runs on: its pinned profile, else the
    default profile, else the agent's own login (:data:`OWN_LOGIN`)."""
    try:
        from backend.providers import auth_profiles as ap

        pid = ap.effective_profile_id(getattr(inst, "ProfileId", "") or "")
    except Exception:  # noqa: BLE001
        pid = ""
    return pid or OWN_LOGIN


def _account_label(account: str) -> str:
    """How the account is named (its pool label), "" when not known."""
    if not account:
        return ""
    try:
        from backend.providers import auth_profiles as ap

        if account == OWN_LOGIN:
            return ap.AMBIENT_LABEL
        prof = ap.get_profile(account)
        return prof.display_label() if prof is not None else account
    except Exception:  # noqa: BLE001
        return account


def _is_claude(inst) -> bool:
    try:
        from backend import providers

        return providers.resolve(getattr(inst, "Program", "") or "").name == "claude"
    except Exception:  # noqa: BLE001
        return False


def _tokens_of(inst) -> dict:
    try:
        from backend.web.core import session_stats

        return session_stats._session_tokens(inst)
    except Exception:  # noqa: BLE001
        return {}


def _instances() -> Dict[str, object]:
    try:
        from backend.web import server

        return dict(server.ENGINE.instances)
    except Exception:  # noqa: BLE001
        return {}


def _activities() -> Dict[str, str]:
    try:
        from backend.web.core import events

        return {
            str(r.get("title")): str(r.get("activity") or "")
            for r in events.sessions_snapshot()
            if isinstance(r, dict) and r.get("title")
        }
    except Exception:  # noqa: BLE001
        return {}


def _turn_ended(title: str) -> float:
    """The last ``session.turn_ended`` of ``title`` the flight driver heard."""
    try:
        from backend.web.core import flight_driver as fd

        with fd._EV_LOCK:
            return float(fd._TURN_ENDED.get(title, 0.0))
    except Exception:  # noqa: BLE001
        return 0.0


def _flight(fid: str) -> Optional[dict]:
    try:
        from backend.web.core import flights

        f = flights.get(fid)
    except Exception:  # noqa: BLE001
        return None
    if f is None:
        return {"state": "", "gone": True}
    return {"state": str(f.get("state") or ""), "session": str(f.get("session") or "")}


# --------------------------------------------------------------------------- #
# The tracker
# --------------------------------------------------------------------------- #
def tick(
    now: Optional[float] = None,
    *,
    path: Optional[str] = None,
    instances: Optional[Dict[str, object]] = None,
    activities: Optional[Dict[str, str]] = None,
    turn_ended: Optional[Callable[[str], float]] = None,
    flight_of: Optional[Callable[[str], Optional[dict]]] = None,
    live_meter: Optional[Callable[[], Optional[dict]]] = None,
    tokens_of: Optional[Callable[[object], dict]] = None,
    is_claude: Optional[Callable[[object], bool]] = None,
    account_of: Optional[Callable[[object], str]] = None,
    account_meter: Optional[Callable[[str], Optional[dict]]] = None,
    cached_meter: Optional[Callable[[], Optional[dict]]] = None,
) -> List[dict]:
    """One pass over the open runs (blocking; the schedule loop runs it off
    the event loop). Returns the records it closed. Reads the meter only when
    a run closes (and once more on the first look at a run whose account
    is not the one its start reading came from), and nothing at all when no
    run is open. ``live_meter`` reads the own login's meter,
    ``account_meter(id)`` another pooled account's, ``cached_meter`` the own
    login's without a fetch; ``account_of(inst)`` names a session's account."""
    now = time.time() if now is None else now
    target = path or store_path()
    if not load(target)["open"]:
        return []
    insts = instances if instances is not None else _instances()
    acts = activities if activities is not None else _activities()
    turn_ended = turn_ended or _turn_ended
    flight_of = flight_of or _flight
    tokens_of = tokens_of or _tokens_of
    is_claude = is_claude or _is_claude
    account_of = account_of or _account_of
    account_meter = account_meter or _account_meter
    cached_meter = cached_meter or (lambda: _cached_meter())
    fleets: Dict[str, Dict[str, dict]] = {}

    def fleet(account: str = "") -> Dict[str, dict]:
        """Every Claude session's work on ``account`` ("" = every one)."""
        key = account or ""
        if key not in fleets:
            got = {}
            for title, inst in insts.items():
                if not is_claude(inst):
                    continue
                if key and account_of(inst) != key:
                    continue
                c, t = work_of(tokens_of(inst))
                got[title] = {"cost": round(c, 4), "tokens": t}
            fleets[key] = got
        return fleets[key]

    def first_account(run: dict, titles: List[str]) -> str:
        """The run's account (its first session's), noting each one seen."""
        seen = [a for a in run.get("accounts") or [] if a]
        for t in titles:
            if t in insts:
                acc = account_of(insts[t]) or OWN_LOGIN
                if acc not in seen:
                    seen.append(acc)
        run["accounts"] = seen
        if not run.get("account") and seen:
            run["account"] = seen[0]
        return str(run.get("account") or "")

    # Phase 1, outside the store's lock (token reads scan transcripts): look
    # at every open run and decide.
    decided: Dict[str, Tuple[dict, Optional[dict]]] = {}
    meters_now: Dict[str, Optional[dict]] = {}
    for run in load(target)["open"]:
        run = dict(run)
        fl = flight_of(run["flight"]) if run.get("flight") else None
        if fl and fl.get("session") and fl["session"] not in run.get("sessions", []):
            run["sessions"] = list(run.get("sessions") or []) + [fl["session"]]
        titles = list(run.get("sessions") or [])
        account = first_account(run, titles)
        if "fleet_before" not in run:
            # The job's own sessions start at 0: they were made as it began
            # (this first look may come a tick later).
            run["fleet_before"] = {
                t: v for t, v in fleet(account).items() if t not in titles
            }
            run["fleet_before_at"] = now
        if account and account != run.get("meter_account", OWN_LOGIN):
            # The start reading was another account's meter: take "before"
            # again from the account this run is on (cache only).
            if not run.get("agent") or run.get("agent") == "claude":
                run["meter_before"] = meter_reading(
                    cached_meter() if _own(account) else account_meter(account),
                    now,
                )
            run["meter_account"] = account
        # Remember each session's latest tokens while it still exists.
        toks = dict(run.get("tokens") or {})
        for t in titles:
            if t in insts:
                got = tokens_of(insts[t]) or {}
                toks[t] = {k: got.get(k) for k in _TOKEN_KEYS + ("cost",)}
                if not run.get("agent"):
                    run["agent"] = (
                        "claude"
                        if is_claude(insts[t])
                        else str(getattr(insts[t], "Program", "") or "other")
                    )
        run["tokens"] = toks
        mine = set(titles)
        if any(a == "working" for t, a in acts.items() if t not in mine):
            run["shared"] = True
        obs = {
            "sessions": {
                t: {
                    "exists": t in insts,
                    "activity": acts.get(t, "offline"),
                    "turn_ended_at": turn_ended(t),
                }
                for t in titles
            },
            "flight": fl,
        }
        how, ended, upd = close_decision(run, obs, now)
        run.update(upd)
        rec = None
        if how is not None:
            claude = run.get("agent", "claude") == "claude"
            switched = len(run.get("accounts") or []) > 1
            meter_now = None
            if claude and not switched:
                key = account or OWN_LOGIN
                if key not in meters_now:
                    raw = (
                        (live_meter or _live_meter)()
                        if _own(key)
                        else account_meter(key)
                    )
                    meters_now[key] = meter_reading(raw, now)
                meter_now = meters_now[key]
            rec = measure(
                run,
                ended,
                meter_now,
                fleet(account) if claude else None,
                claude,
                how,
            )
            rec["account"] = account
            rec["account_label"] = _account_label(account)
            rec["accounts"] = list(run.get("accounts") or [])
            if switched and claude:
                # No one meter saw all of its work: no percents.
                rec["switched"] = True
                for name in ("session", "weekly"):
                    rec[name + "_pct"] = None
                    rec[name + "_raw_pct"] = None
        decided[run["id"]] = (run, rec)
    # Phase 2, under the lock: write back. A run opened meanwhile (not
    # looked at) stays as it is; one another process closed is not redone.
    closed: List[dict] = []
    with _writing(target) as data:
        keep: List[dict] = []
        for cur in data["open"]:
            got = decided.get(cur.get("id"))
            if got is None:
                keep.append(cur)
                continue
            run, rec = got
            if rec is None:
                keep.append(run)
                continue
            _finish(data, run, rec)
            closed.append(rec)
        data["open"] = keep
    return closed


# --------------------------------------------------------------------------- #
# What the UI reads
# --------------------------------------------------------------------------- #
def scheduled_jobs() -> List[dict]:
    """Every job that has a schedule now: ``{id, kind, key, name, schedule,
    schedule_text}``. Never raises."""
    out: List[dict] = []
    try:
        from backend.web.addons import templates
        from backend.web.core import template_schedule as ts

        for tpl in templates.list_templates():
            sched = ts.schedule_or_none(tpl.get("schedule"))
            if sched:
                key = ts._key(tpl.get("name"))
                out.append(
                    {
                        "id": job_id("template", key),
                        "kind": "template",
                        "key": key,
                        "name": str(tpl.get("name") or ""),
                        "schedule": sched,
                        "schedule_text": ts.describe(sched),
                    }
                )
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import flights
        from backend.web.core import template_schedule as ts

        for row in ts.flight_plan_rows(flights.list_plans()):
            sched = ts.schedule_or_none(row.get("schedule"))
            if sched:
                key = ts._key(row["name"])
                out.append(
                    {
                        "id": job_id("route", key),
                        "kind": "route",
                        "key": key,
                        "name": str(row["plan"].get("name") or row["name"]),
                        "schedule": sched,
                        "schedule_text": ts.describe(sched),
                    }
                )
    except Exception:  # noqa: BLE001
        pass
    return out


def _short(rec: dict) -> dict:
    """A run as the UI lists it (no meter internals)."""
    keep = (
        "id",
        "trigger",
        "started_at",
        "ended_at",
        "duration_s",
        "sessions",
        "tokens",
        "cost",
        "session_pct",
        "weekly_pct",
        "shared",
        "how",
        "metered",
        "session_reset",
        "weekly_reset",
        "agent",
        "account",
        "account_label",
        "switched",
    )
    return {k: rec[k] for k in keep if k in rec}


def summaries(
    scheduled: Optional[List[dict]] = None,
    path: Optional[str] = None,
    now: Optional[float] = None,
) -> dict:
    """``GET /api/job-usage``: ``{"jobs": [...], "open": n}`` — every
    scheduled job and every job with a measured run, scheduled first."""
    data = load(path)
    scheduled = scheduled_jobs() if scheduled is None else scheduled
    seen = set()
    jobs: List[dict] = []

    def row(jid: str, kind: str, key: str, name: str, sched: Optional[dict], text: str):
        stored = data["jobs"].get(jid) or {}
        runs = [r for r in stored.get("runs") or [] if isinstance(r, dict)]
        s = summarize(runs, runs_per_week(sched, now))
        s["last"] = _short(s["last"]) if s["last"] else None
        s.update(
            id=jid,
            kind=kind,
            key=key,
            name=name or stored.get("name") or key,
            scheduled=bool(sched),
            schedule_text=text,
            recent=[_short(r) for r in runs[:RECENT_MAX]],
            running=sum(1 for r in data["open"] if r.get("job") == jid),
        )
        return s

    for j in scheduled:
        seen.add(j["id"])
        jobs.append(
            row(
                j["id"],
                j["kind"],
                j["key"],
                j["name"],
                j["schedule"],
                j["schedule_text"],
            )
        )
    for jid, stored in sorted(data["jobs"].items()):
        if jid in seen or not isinstance(stored, dict):
            continue
        jobs.append(
            row(
                jid,
                str(stored.get("kind") or ""),
                str(stored.get("key") or ""),
                str(stored.get("name") or ""),
                None,
                "",
            )
        )
    return {"jobs": jobs, "open": len(data["open"])}


def runs_of(jid: str, path: Optional[str] = None) -> Optional[dict]:
    """``GET /api/job-usage/<id>``: the job's every kept run + open ones;
    None when the id names nothing measured and nothing scheduled."""
    data = load(path)
    jid = str(jid or "").strip()
    kind, _, key = jid.partition(":")
    jid = job_id(kind, key)
    stored = data["jobs"].get(jid)
    opened = [
        {k: r.get(k) for k in ("id", "trigger", "started_at", "sessions", "flight")}
        for r in data["open"]
        if r.get("job") == jid
    ]
    if stored is None and not opened:
        if not any(j["id"] == jid for j in scheduled_jobs()):
            return None
        stored = {}
    runs = [r for r in (stored or {}).get("runs") or [] if isinstance(r, dict)]
    return {
        "id": jid,
        "kind": kind,
        "key": key.strip().lower(),
        "name": (stored or {}).get("name") or key,
        "runs": runs,
        "open": opened,
        "summary": summarize(runs),
    }
