"""Projects: how far MindFlock may take a project's work without asking
(docs/web-api.md "Projects" › "How far it goes by itself").

Each project carries one limit, ``limit: {to, check, rollback, track, at}``
(synced with the project as the field ``<pid>~limit``):

* unset (``""``, what every project starts with, and what a project made
  before limits gets): MindFlock adds no stop of its own, so each route
  stops where its own steps say, exactly as before (an update never makes a
  route stop where it did not);
* ``ask``: every merge waits for the person's go;
* ``merge``: a route merges by itself once a second agent has reviewed the
  work and its checks passed, then waits for the person before the deploy
  and the production check;
* ``all``: all the way — merge, the deploy, then the project's own
  production check, without asking. It is never a default and never
  suggested, and it unlocks only when all four hold: the person switched it
  on (person-only, the server refuses an agent), the project names its
  production check (a command that exits 0 when production is fine) and has
  what the route's live stop needs to run (Verify knows where each of its
  repositories runs: a live stop with nowhere to check is skipped), it
  names its way back (a rollback command), and it has a track record: its
  last ``track`` merges (default :data:`TRACK_DEFAULT`) were clean — merged,
  then checked live or confirmed by the person, never sent back, never
  rolled back. A send-back or a rollback starts the count again. A project
  whose locks stop holding later (a rollback, say) goes on as ``merge`` and
  says why.

Under ``all``, when the route's live stop is over, MindFlock runs the
production check in the route's folder. A live stop that would be skipped
(nowhere to check live) is not a check: the route holds for the person
before it, and never goes on unchecked. When the production check fails
(or the live check did) it runs the rollback by itself, then halts the route with one sentence
saying what failed and whether the rollback worked: the halted route is the
person's Needs you card.

The gate (:func:`gate`) is asked by the route driver at the one place a
stop's verdict is made (``flight_driver._project_limit``); it answers None
(the verdict stands) or the verdict to use instead. A session outside every
project is never touched: its routes behave exactly as before. What it
holds, what went ahead without asking, and the commands' runs are kept per
route stop in the projects store's local ``routes`` (never synced: a route
flies on one computer).
"""

from __future__ import annotations

import subprocess
import threading
import time
from typing import Dict, List, Optional, Tuple

from backend import log

LIMITS = ("ask", "merge", "all")
#: Unset: each route decides where it stops, as before limits existed.
UNSET = ""
DEFAULT = UNSET
#: What the person may choose, unset included (to go back to it).
CHOICES = (UNSET,) + LIMITS
#: Clean merges in a row before "All the way" unlocks. Five: several changes
#: through the same route and the same production check, which a project
#: working daily reaches in about a week; one lucky merge proves nothing.
TRACK_DEFAULT = 5
TRACK_MIN, TRACK_MAX = 1, 50
#: The longest a production check or a rollback may run.
COMMAND_TIMEOUT_S = 600
#: How long All the way waits for open work to see a merge before its live
#: stop, then asks the person instead of letting the stop skip.
SEEN_WAIT_S = 900
COMMAND_CHARS = 500
MAX_ROUTES = 500
#: Steps that count as a second agent's review, and as checks, on a route.
REVIEW_KINDS = ("review", "reviews")
CHECK_KINDS = ("checks", "verify", "test")

LABELS = {
    "": "As each route says",
    "ask": "Ask before each merge",
    "merge": "Merge, ask to deploy",
    "all": "All the way",
}


def _clean(text: object, limit: int = COMMAND_CHARS) -> str:
    from backend.web.core import projects_words as W

    return W.clean(text, limit)


def _int(v, lo: int, hi: int, default: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def norm_limit(raw: object) -> dict:
    """The stored limit, made safe: an unknown or missing ``to`` is unset."""
    r = raw if isinstance(raw, dict) else {}
    to = str(r.get("to") or "")
    at = r.get("at")
    return {
        "to": to if to in LIMITS else DEFAULT,
        "check": _clean(r.get("check")),
        "rollback": _clean(r.get("rollback")),
        "track": _int(r.get("track"), TRACK_MIN, TRACK_MAX, TRACK_DEFAULT),
        "at": (
            float(at)
            if isinstance(at, (int, float)) and not isinstance(at, bool)
            else 0.0
        ),
    }


# --------------------------------------------------------------------------- #
# The track record and the locks (pure)
# --------------------------------------------------------------------------- #
def track_record(
    facts: List[dict], rolled_back: Optional[Dict[str, float]] = None
) -> dict:
    """``{clean, merges, last_unclean}``: how many merges since the last one
    that was not clean were clean (a merge still waiting for its check
    neither counts nor breaks the run). ``rolled_back``: ``{lineage id: when}``
    of every rollback MindFlock ran; a rollback breaks the run at its time,
    whatever is known of the merge it undid."""
    rolled = rolled_back or {}
    unclean = [float(at or 0.0) for at in rolled.values()]
    merges = [f for f in facts if float(f.get("merged_at") or 0.0) > 0]
    good = []
    for f in merges:
        lid = str(f.get("lineage_id") or "")
        check = f.get("check") or {}
        at = float(f["merged_at"])
        if lid in rolled or f.get("sent_back") or check.get("state") == "failed":
            unclean.append(at)
        elif check.get("state") == "passed" or float(f.get("you_said_at") or 0) > 0:
            good.append(at)
    last = max(unclean, default=0.0)
    return {
        "clean": sum(1 for at in good if at > last),
        "merges": len(merges),
        "last_unclean": last,
    }


#: The phrase for a missing place to check live (the start; names follow).
NOWHERE = "a place to check it live"


def missing(
    limit: dict, record: dict, nowhere: Optional[List[str]] = None
) -> List[str]:
    """What "All the way" still lacks, in words (empty: it is unlocked).
    ``nowhere``: the project's repositories whose live check cannot run (no
    production answer of "runs" in Verify); ``[""]`` when the project has no
    repository to ask about yet."""
    from backend.web.core import projects_words as W

    out = []
    if not limit.get("check"):
        out.append("a production check")
    names = [n for n in (nowhere or []) if n]
    if names:
        out.append("%s (where %s runs)" % (NOWHERE, W.and_list(names[:3])))
    elif nowhere:
        out.append(NOWHERE)
    if not limit.get("rollback"):
        out.append("a way back (a rollback)")
    need = int(limit.get("track") or TRACK_DEFAULT)
    have = int(record.get("clean") or 0)
    if have < need:
        left = need - have
        out.append(
            "%d more clean %s (%d of %d)"
            % (left, "merge" if left == 1 else "merges", have, need)
        )
    return out


def effective(limit: dict, lacks: List[str]) -> str:
    """The limit routes obey: "all" with anything missing goes on as "merge"."""
    to = limit.get("to") or UNSET
    return "merge" if to == "all" and lacks else to


def words(limit: dict, lacks: List[str]) -> Dict[str, str]:
    """``{label, says}``: the line's choice and what will and will not happen
    without asking, read aloud."""
    from backend.web.core import projects_words as W

    to = limit.get("to") or UNSET
    if to == UNSET:
        says = (
            "Each route stops where its own steps say, as it always has. "
            "Choose a level to decide how far this project's routes go "
            "without asking."
        )
    elif to == "ask":
        says = (
            "MindFlock asks you before each merge. Nothing reaches the main "
            "branch or production without your go."
        )
    elif to == "merge":
        says = (
            "Once a second agent has reviewed it and the checks pass, "
            "MindFlock merges by itself, then asks you before the deploy and "
            "the production check."
        )
    elif lacks:
        says = (
            "All the way is locked: it still needs %s. Until then MindFlock "
            "merges by itself and asks you before the deploy." % W.and_list(lacks)
        )
    else:
        says = (
            "Once a second agent has reviewed it and the checks pass, "
            "MindFlock merges, waits for the deploy and runs the production "
            "check (%s) without asking. If the check fails it runs the "
            "rollback (%s) and tells you." % (limit["check"], limit["rollback"])
        )
    return {"label": LABELS[to], "says": says}


def options(limit: dict, lacks: List[str]) -> List[dict]:
    """The three choices; "All the way" says what it still lacks."""
    from backend.web.core import projects_words as W

    out = []
    for to in CHOICES:
        o = {"to": to, "label": LABELS[to], "locked": False}
        if to == "all" and lacks:
            o["locked"] = True
            o["why"] = "Needs %s." % W.and_list(lacks)
        out.append(o)
    return out


def most_careful(limits: List[str]) -> str:
    """The most careful of the limits that are set (unset only when none is)."""
    chosen = [x for x in limits if x in LIMITS]
    return min(chosen, key=LIMITS.index) if chosen else UNSET


# --------------------------------------------------------------------------- #
# The route gate
# --------------------------------------------------------------------------- #
def _steps_before(flight: dict, step: dict) -> List[Tuple[dict, dict]]:
    out = []
    for s in flight.get("steps") or []:
        if s is step or s.get("id") == step.get("id"):
            break
        out.append((s, flight["step_states"].get(s["id"]) or {}))
    return out


def _next_step(flight: dict, step: dict) -> Optional[dict]:
    steps = flight.get("steps") or []
    for i, s in enumerate(steps):
        if s.get("id") == step.get("id"):
            return steps[i + 1] if i + 1 < len(steps) else None
    return None


def _is_merge(step: Optional[dict]) -> bool:
    return (
        bool(step)
        and step.get("kind") == "ship"
        and ((step.get("config") or {}).get("lane") == "merge")
    )


def reviewed_and_checked(flight: dict, step: dict) -> List[str]:
    """What the route has not done yet before ``step`` that going ahead
    without asking needs: "a second agent's review", "passing checks"."""
    before = _steps_before(flight, step)
    done = lambda kinds: any(  # noqa: E731
        s.get("kind") in kinds and ss.get("state") == "done" for s, ss in before
    )
    lacks = []
    if not done(REVIEW_KINDS):
        lacks.append("a second agent's review")
    if not done(CHECK_KINDS):
        lacks.append("passing checks")
    return lacks


def _what(flight: dict, step: dict, ss: dict, action: dict) -> str:
    """Which outward moment this verdict is, or ""."""
    act = action.get("action")
    state = ss.get("state")
    kind = step.get("kind")
    if action.get("retry") or action.get("phase"):
        return ""
    if _is_merge(step) and act == "run" and state == "pending":
        return "merge"
    if (
        kind == "you"
        and act == "you"
        and state == "pending"
        and not action.get("owed_for")
        and _is_merge(_next_step(flight, step))
    ):
        return "approve"
    if kind == "live" and act == "run" and state == "pending":
        return "check"
    if kind == "live" and state == "running" and act in ("done", "advance", "fail"):
        return "after_check"
    return ""


def _wait(note: str) -> dict:
    return {"action": "wait", "note": note}


def gate(flight: dict, action: dict, now: Optional[float] = None) -> Optional[dict]:
    """The project's limit on one route verdict: None (it stands) or the
    verdict to use instead. Never raises (a failure keeps the verdict)."""
    try:
        return _gate(flight, action, time.time() if now is None else now)
    except Exception as err:  # noqa: BLE001
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("projects: the limit gate failed: %v", err)
        return None


def _gate(flight: dict, action: dict, now: float) -> Optional[dict]:
    from backend.web.core import flights as _flights
    from backend.web.core import projects as P

    step = _flights._current(flight)
    if step is None or not isinstance(action, dict):
        return None
    ss = flight["step_states"].get(step["id"]) or {}
    what = _what(flight, step, ss, action)
    if not what:
        return None
    title = str(flight.get("session") or "")
    found = P.limits_for_session(title)
    if not found:
        return None  # outside every project: exactly as before
    fid, sid = str(flight.get("id") or ""), str(step["id"])
    key = "%s:%s" % (fid, sid)
    pid = found[0]["pid"]
    name = found[0]["name"]
    to = most_careful([f["effective"] for f in found])
    lim = next(f for f in found if f["effective"] == to)
    entry = P.route_entry(key) or {}
    if P.route_undone(fid):
        to = "ask"  # the person took a step back on this route: it asks now
    base = {
        "pid": pid,
        "fid": fid,
        "sid": sid,
        "title": title,
        "lid": found[0]["lid"],
        "what": "merge" if what == "approve" else what.replace("after_", ""),
    }
    if what == "after_check":
        # Finish what "All the way" started at this stop, with the commands it
        # started with, whatever the limit says by now.
        if entry.get("state") == "held":
            return _wait(_held_note(entry))
        if entry.get("state") != "auto" or not entry.get("check"):
            return None
        if action.get("action") == "advance" and _skipped(action):
            # The live stop let itself through with nothing checked: that is
            # not a check, so All the way does not go on. It asks.
            why = (
                "%s stopped before the production check: the live check was "
                "skipped (%s), so nothing was checked" % (name, _skip_words(action))
            )
            return _hold(key, base, now, why)
        return _after_check(key, entry, flight, action, now)
    if entry.get("state") in ("permitted", "go"):
        if entry.get("state") == "permitted":
            P.route_note(key, dict(entry, state="go", go_at=now))
        return None
    if to == UNSET:
        return None  # no level chosen: the route's own steps decide, as before
    if what == "merge":
        before = _steps_before(flight, step)
        if (
            before
            and before[-1][0].get("kind") == "you"
            and (before[-1][1].get("state") == "done")
        ):
            return None  # the person just said go on the route itself
        if to == "ask":
            return _hold(key, base, now, "%s asks you before each merge" % name)
        lacks = reviewed_and_checked(flight, step)
        if lacks:
            return _hold(
                key,
                base,
                now,
                "%s merges by itself only after %s, and this route has not had %s"
                % (name, "a second agent's review and passing checks", _and(lacks)),
            )
        P.route_note(key, dict(base, state="auto", at=now, limit=to))
        return None
    if what == "approve":
        if to == "ask" or reviewed_and_checked(flight, step):
            return None  # the route's own question stands
        nxt = _next_step(flight, step)
        P.route_note(
            key,
            dict(base, state="auto", at=now, limit=to, merge_sid=str(nxt["id"])),
        )
        return {
            "action": "advance",
            "note": "%s merges without asking once it is reviewed and checked" % name,
        }
    # what == "check": the deploy and the production check
    if to == "all":
        got = live_state(flight) or {}
        if _would_skip_state(got):
            if not got.get("id") and now - float(entry.get("at") or now) < SEEN_WAIT_S:
                # The merge is not seen by open work yet: the live stop would
                # skip now, so wait (a while) for it rather than let it.
                if entry.get("state") != "seen_wait":
                    P.route_note(key, dict(base, state="seen_wait", at=now))
                return _wait("waiting for the merge to be seen before checking it live")
            return _hold(
                key,
                base,
                now,
                "%s stopped before the deploy check: there is nowhere to check "
                "it live, so All the way can't run the production check" % name,
            )
    if to == "all":
        P.route_note(
            key,
            dict(
                base,
                state="auto",
                at=now,
                limit=to,
                check=lim["check"],
                rollback=lim["rollback"],
            ),
        )
        return None
    if lim["to"] == "all" and lim["lacks"]:
        why = "%s stopped at the merge: All the way still needs %s" % (
            name,
            _and(lim["lacks"]),
        )
    else:
        why = "%s asks you before the deploy and the production check" % name
    return _hold(key, base, now, why)


def _and(items: List[str]) -> str:
    from backend.web.core import projects_words as W

    return W.and_list(items)


def _held_note(entry: dict) -> str:
    return "waits for your go: %s. Press Go ahead on the project's page." % (
        str(entry.get("why") or "it waits for you")
    )


def _hold(key: str, base: dict, now: float, why: str) -> dict:
    from backend.web.core import projects as P

    entry = P.route_entry(key) or {}
    if entry.get("state") != "held":
        entry = dict(entry, **base)
        entry.update(state="held", at=now, why=why)
        P.route_note(key, entry)
    return _wait(_held_note(dict(entry, why=why)))


def live_state(flight: dict) -> dict:
    """The route's live stop as that stop sees it (``flight_kinds.live``):
    ``{stage, kind, ...}`` (module-level: tests replace it)."""
    from backend.web.core.flight_kinds import live as _live

    return _live.state_of(flight)


def _would_skip_state(got: dict) -> bool:
    """Whether the route's live stop would let itself through unchecked, by
    the live stop's own rule (``flight_kinds.live._run``)."""
    return got.get("kind") != "runs" and got.get("stage") in ("done", "")


def _skipped(action: dict) -> bool:
    from backend.web.core.flight_kinds import live as _live

    return str(action.get("note") or "") == _live.NOWHERE_NOTE


def _skip_words(action: dict) -> str:
    return str(action.get("note") or "nowhere to check live")


# --------------------------------------------------------------------------- #
# All the way: the production check and the rollback
# --------------------------------------------------------------------------- #
def run_command(command: str, cwd: str) -> Tuple[bool, str]:
    """Run one of the project's commands (module-level: tests replace it):
    ``(ok, the last lines it printed)``."""
    try:
        cp = subprocess.run(
            command,
            shell=True,
            cwd=cwd or None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=COMMAND_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return False, "it did not finish in %d minutes" % (COMMAND_TIMEOUT_S // 60)
    except OSError as err:
        return False, str(err)
    tail = cp.stdout.decode("utf-8", "replace").strip().splitlines()[-3:]
    return cp.returncode == 0, _clean(" / ".join(tail), 300)


#: Runs under way in this process, by key: a server restart starts them again.
_RUNNING: Dict[str, threading.Thread] = {}
_RUN_LOCK = threading.Lock()


def _start(key: str, which: str, command: str, cwd: str) -> None:
    from backend.web.core import projects as P

    with _RUN_LOCK:
        t = _RUNNING.get(key + which)
        if t is not None and t.is_alive():
            return

        def work() -> None:
            ok, out = run_command(command, cwd)
            entry = P.route_entry(key) or {}
            runs = dict(entry.get("runs") or {})
            runs[which] = {
                "state": "passed" if ok else "failed",
                "at": time.time(),
                "out": out,
            }
            P.route_note(key, dict(entry, runs=runs))
            try:
                from backend.web.core import flight_driver as _fd

                _fd.wake()
            except Exception:  # noqa: BLE001
                pass

        t = threading.Thread(target=work, name="mf-project-" + which, daemon=True)
        _RUNNING[key + which] = t
    t.start()


def _after_check(
    key: str, entry: dict, flight: dict, action: dict, now: float
) -> Optional[dict]:
    from backend.web.core import projects as P

    lim = {"check": entry["check"], "rollback": entry.get("rollback") or ""}
    cwd = str(flight.get("repo_root") or "")
    runs = dict(entry.get("runs") or {})
    live_failed = action.get("action") == "fail"
    check = runs.get("check") or {}
    if not live_failed and not check:
        runs["check"] = {"state": "running", "at": now}
        P.route_note(key, dict(entry, runs=runs))
        _start(key, "check", lim["check"], cwd)
        return _wait("running the production check: %s" % lim["check"])
    if not live_failed and check.get("state") == "running":
        return _wait("running the production check: %s" % lim["check"])
    if not live_failed and check.get("state") == "passed":
        note = str(action.get("note") or "done")
        return dict(action, note=note + " · the production check passed")
    # The live check or the production check failed: the way back.
    failed = (
        str(action.get("reason") or "the live check failed")
        if live_failed
        else "the production check failed"
        + (": " + check["out"] if check.get("out") else "")
    )
    back = runs.get("rollback") or {}
    if not back:
        runs["rollback"] = {"state": "running", "at": now}
        P.route_note(key, dict(entry, runs=runs, failed=failed))
        _start(key, "rollback", lim["rollback"], cwd)
        return _wait("%s — running the rollback: %s" % (failed, lim["rollback"]))
    if back.get("state") == "running":
        return _wait("%s — running the rollback: %s" % (failed, lim["rollback"]))
    if back.get("state") == "passed":
        said = "MindFlock ran the rollback (%s) and it worked" % lim["rollback"]
    else:
        said = (
            "MindFlock ran the rollback (%s) and it failed too%s — production needs you now"
            % (
                lim["rollback"],
                ": " + back["out"] if back.get("out") else "",
            )
        )
    reason = "%s. %s." % (failed[0].upper() + failed[1:], said)
    P.route_note(key, dict(entry, runs=runs, state="rolled_back", reason=reason))
    return {"action": "fail", "reason": reason, "then": "halt"}
