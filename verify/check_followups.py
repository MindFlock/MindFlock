"""Explicit-state property check of the follow-up state machine.

The one thing that must not break (docs/followups.md, .100x/project.md):
no follow-up is ever silently lost. Every open follow-up is watching with a
next time, checking with a start time, or needs-you with an open To-do; a
due check fires once; every check ends in a verdict or a stalled verdict.

This visits every state a small model can reach, driving the REAL code:
``backend.web.addons.followup.store`` (create, record_check, close, snooze,
reopen, check_now, delete) and ``runner.tick`` (the scheduler: stall the
silent checks, claim the due ones, fire them). Only the agent launcher is
replaced, by a stub that says "a check session started" the way
``run_agent`` does (``store.set_checking``). The To-do store is the real one,
on a scratch file, so the needs-you ⇔ open To-do invariant is checked
against what the To-do list actually holds.

Model bounds (the pass is exhaustive for these, and only these):
  * one follow-up, three starting schedules (one checkpoint; two
    checkpoints; every 1 h up to 2 checks);
  * a clock in whole hours from 0 to HORIZON_H; timeout_min = 60;
  * at most MAX_CHECKS checks recorded (the model refuses more reports);
  * reports: worked, didnt_work, inconclusive, not_yet (with and without
    next_check "in 1h"); close: worked, didnt_work, dropped; snooze and
    reopen "in 2h"; check now; delete.
Not modelled: two servers racing (the file lock), the network, the agent's
own behaviour, wall-clock drift inside one tick.

Run: ``uv run python verify/check_followups.py`` → exit 0 and a PASS line,
or exit 1 with the shortest list of steps to the first violation.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_SCRATCH = Path(tempfile.mkdtemp(prefix="followup-check-"))
os.environ["MINDFLOCK_FOLLOWUPS_FILE"] = str(_SCRATCH / "followups.json")
os.environ["MINDFLOCK_ASSISTANT_DIR"] = str(_SCRATCH / "assistant")
os.environ.setdefault("MINDFLOCK_HOME_GUARD", "1")

from backend.web.addons import assistant as _assistant  # noqa: E402
from backend.web.addons.followup import runner, store  # noqa: E402
from backend.web.addons.todo import store as todo_store  # noqa: E402

_assistant.ASSIST_TODOS = _SCRATCH / "assistant" / "todos.json"
(_SCRATCH / "assistant").mkdir(parents=True, exist_ok=True)
store._emit = lambda *a, **k: None  # the bus is not part of the model

HOUR = 3600.0
T0 = 1_800_000_000.0  # a fixed local epoch: the model's hour 0
HORIZON_H = int(os.environ.get("CHECK_HORIZON_H", "4"))
MAX_CHECKS = int(os.environ.get("CHECK_MAX_CHECKS", "2"))
MAX_STATES = 200_000
#: Liveness looks this far ahead with nobody acting (every schedule in the
#: model is due within 3 h, and a stall needs timeout + 1 tick).
LIVE_HOURS = 6
_LIVE_OK: set = set()


async def _fake_agent(row: dict) -> None:
    """``run_agent`` minus the session: the check is now running somewhere."""
    store.set_checking(row["id"], "new", "check-model", None)


runner._RUNNERS["agent"] = _fake_agent

FOLLOWUPS = Path(os.environ["MINDFLOCK_FOLLOWUPS_FILE"])
TODOS = Path(_assistant.ASSIST_TODOS)
HISTORY = TODOS.with_name("todos-history.json")


# --------------------------------------------------------------------------- #
# State = the bytes of the two stores + the clock
# --------------------------------------------------------------------------- #
def _read(p: Path) -> str:
    return p.read_text() if p.exists() else ""


def _write(p: Path, text: str) -> None:
    if text:
        p.write_text(text)
    elif p.exists():
        p.unlink()


def snapshot(hour: int) -> tuple:
    return (_read(FOLLOWUPS), _read(TODOS), _read(HISTORY), hour)


def restore(state: tuple) -> None:
    _write(FOLLOWUPS, state[0])
    _write(TODOS, state[1])
    _write(HISTORY, state[2])


def key(state: tuple) -> str:
    """What makes two states the same: the follow-up minus bookkeeping
    stamps, which To-do items are open, and the hour."""
    rows = json.loads(state[0] or "{}").get("followups", [])
    for r in rows:
        r.pop("updated_at", None)
        # What happens next reads only how many checks there were and the
        # last one's verdict (apply_verdict, MAX_CHECKS): older checks'
        # texts and stamps are history, not state.
        checks = r.get("checks") or []
        last = checks[-1] if checks else {}
        r["checks"] = [len(checks), last.get("verdict")]
        # Read by nothing that decides a later step: a closed row only
        # reopens, and the reason is the To-do's words.
        for gone in ("outcome_note", "closed_at", "needs_you_reason"):
            r.pop(gone, None)
    todos = json.loads(state[1] or "{}")
    items = todos.get("todos", todos) if isinstance(todos, dict) else todos
    open_keys = sorted(
        i.get("key", "")
        for i in (items or [])
        if isinstance(i, dict) and not i.get("done")
    )
    return json.dumps([rows, open_keys, state[3]], sort_keys=True)


def now_of(hour: int) -> float:
    return T0 + hour * HOUR


# --------------------------------------------------------------------------- #
# Observations
# --------------------------------------------------------------------------- #
def the_row():
    rows = store.list_rows()
    return rows[0] if rows else None


def open_todo_keys():
    return [
        i.get("key", "")
        for i in todo_store.list_items()
        if not i.get("done") and str(i.get("key", "")).startswith("followup:")
    ]


# --------------------------------------------------------------------------- #
# Invariants (every reachable state)
# --------------------------------------------------------------------------- #
def invariants(hour: int) -> list:
    row = the_row()
    keys = open_todo_keys()
    bad = []
    if row is None:
        if keys:
            bad.append(
                "inv:deleted-leaves-no-todo: a deleted follow-up left %r open" % keys
            )
        return bad
    st, sched = row["status"], row["schedule"]
    k = store.todo_key(row["id"])
    if st not in store.STATUSES:
        bad.append("inv:status-known: %r" % st)
    if (st == "watching") != isinstance(sched.get("next_at"), (int, float)):
        bad.append(
            "inv:watching-iff-next-at: status %s, next_at %r"
            % (st, sched.get("next_at"))
        )
    if (st == "checking") != bool(row.get("checking")):
        bad.append(
            "inv:checking-iff-running: status %s, checking %r"
            % (st, row.get("checking"))
        )
    if (st == "needs_you") != (k in keys):
        bad.append(
            "inv:needs-you-iff-open-todo: status %s, open To-dos %r" % (st, keys)
        )
    if keys.count(k) > 1:
        bad.append("inv:one-todo: %d open To-dos for %s" % (keys.count(k), k))
    if st == "closed" and row.get("outcome") not in store.OUTCOMES:
        bad.append("inv:closed-has-outcome: %r" % row.get("outcome"))
    if st != "closed" and row.get("outcome"):
        bad.append("inv:open-has-no-outcome: %r" % row.get("outcome"))
    ns = [c.get("n") for c in row["checks"]]
    if ns != list(range(1, len(ns) + 1)):
        bad.append("inv:checks-numbered: %r" % ns)
    if st == "needs_you" and not row.get("needs_you_reason"):
        bad.append("inv:needs-you-says-why: empty needs_you_reason")
    q = sched.get("queue") or []
    if q != sorted(q):
        bad.append("inv:queue-ascending: %r" % q)
    return bad


# --------------------------------------------------------------------------- #
# Steps: (name, pre(row, hour) -> bool, run(hour) -> None, post(before, after, hour) -> [errors])
# --------------------------------------------------------------------------- #
def _status(row):
    return row["status"] if row else "gone"


def step_advance(hour):
    return hour + 1


def run_tick(hour):
    asyncio.run(runner.tick(now_of(hour)))
    return hour


def post_tick(before, after, hour):
    errs = []
    if before is None:
        return errs
    due = before["status"] == "watching" and before["schedule"]["next_at"] <= now_of(
        hour
    )
    stalled = (
        before["status"] == "checking"
        and now_of(hour) - (before["checking"] or {}).get("since", 0)
        > before["timeout_min"] * 60
    )
    grew = len(after["checks"]) - len(before["checks"])
    if due and _status(after) != "checking":
        errs.append(
            "post:tick-claims-due: was due at hour %d, now %s" % (hour, _status(after))
        )
    if due and (after.get("checking") or {}).get("via") != "new":
        errs.append(
            "post:tick-fires-claim: claimed but never started (%r)"
            % after.get("checking")
        )
    if due and (after.get("checking") or {}).get("since") != now_of(hour):
        # The stall timer counts from the claim, not from whenever the
        # runner got round to saying how it started.
        errs.append(
            "post:tick-clock-starts-at-claim: since %r, claimed at %r"
            % ((after.get("checking") or {}).get("since"), now_of(hour))
        )
    if not due and not stalled and after != before:
        changed = {k for k in after if after.get(k) != before.get(k)} - {"updated_at"}
        if changed:
            errs.append("post:tick-leaves-the-rest: changed %s" % sorted(changed))
    if stalled:
        if grew != 1 or after["checks"][-1]["verdict"] != "stalled":
            errs.append(
                "post:tick-stalls-silent-check: grew %d, last %r"
                % (grew, after["checks"][-1:])
            )
        elif _status(after) != "needs_you":
            # Never silently rescheduled: a check that never reported is
            # put in front of the person.
            errs.append(
                "post:tick-stalled-needs-you: a stalled check left it %s"
                % _status(after)
            )
    elif grew:
        errs.append("post:tick-records-nothing-else: grew %d" % grew)
    return errs


def make_report(verdict, next_check):
    def run(hour):
        body = {"verdict": verdict, "summary": "model %s" % verdict, "by": "agent"}
        if next_check:
            body["next_check"] = next_check
        store.record_check(the_row()["id"], store.clean_check(body), now_of(hour))
        return hour

    def post(before, after, hour):
        errs = []
        if len(after["checks"]) != len(before["checks"]) + 1:
            errs.append(
                "post:report-adds-one-check: %d → %d"
                % (len(before["checks"]), len(after["checks"]))
            )
        if after["checks"][-1]["verdict"] != verdict:
            errs.append(
                "post:report-keeps-verdict: %r" % after["checks"][-1]["verdict"]
            )
        st = after["status"]
        if verdict in ("worked", "didnt_work") and st != "needs_you":
            errs.append("post:decisive-verdict-needs-you: %s → %s" % (verdict, st))
        if verdict in ("inconclusive", "not_yet") and st not in (
            "watching",
            "needs_you",
        ):
            errs.append("post:open-verdict-watches-or-asks: %s → %s" % (verdict, st))
        if verdict == "not_yet" and next_check and st == "watching":
            want = now_of(hour) + HOUR
            if abs(after["schedule"]["next_at"] - want) > 61:
                errs.append(
                    "post:not-yet-honours-next-check: next_at %r, wanted %r"
                    % (after["schedule"]["next_at"], want)
                )
        if after.get("checking"):
            errs.append("post:report-ends-the-check: still %r" % after["checking"])
        return errs

    return run, post


def make_close(outcome):
    def run(hour):
        store.close(the_row()["id"], outcome, "", now_of(hour))
        return hour

    def post(before, after, hour):
        errs = []
        if after["status"] != "closed" or after["outcome"] != outcome:
            errs.append(
                "post:close-closes: %s/%r" % (after["status"], after["outcome"])
            )
        if after["schedule"]["next_at"] is not None or after.get("checking"):
            errs.append(
                "post:close-stops-checks: next_at %r checking %r"
                % (after["schedule"]["next_at"], after.get("checking"))
            )
        if after["checks"] != before["checks"]:
            errs.append("post:close-keeps-timeline")
        return errs

    return run, post


def run_snooze(hour):
    store.snooze(the_row()["id"], [now_of(hour) + 2 * HOUR], now_of(hour))
    return hour


def post_watch_at(offset_h):
    def post(before, after, hour):
        errs = []
        if (
            after["status"] != "watching"
            or after["schedule"]["next_at"] != now_of(hour) + offset_h * HOUR
        ):
            errs.append(
                "post:reschedule-watches: %s at %r"
                % (after["status"], after["schedule"]["next_at"])
            )
        if after["checks"] != before["checks"]:
            errs.append("post:reschedule-keeps-timeline")
        return errs

    return post


def run_reopen(hour):
    store.reopen(the_row()["id"], [now_of(hour) + 2 * HOUR], now_of(hour))
    return hour


def run_check_now(hour):
    store.check_now(the_row()["id"], now_of(hour))
    return hour


def run_delete(hour):
    store.delete(the_row()["id"], now_of(hour))
    return hour


def post_delete(before, after, hour):
    return [] if after is None else ["post:delete-removes: still there"]


REPORTS = [
    ("worked", None),
    ("didnt_work", None),
    ("inconclusive", None),
    ("not_yet", None),
    ("not_yet", "in 1h"),
]
#: didnt_work closes exactly like worked (only the word differs), so the
#: model takes worked and dropped.
OUTCOMES = ["worked", "dropped"]


def steps():
    """(name, pre, run, post, refuses) — ``refuses`` = which exception the
    real code must raise when ``pre`` is false (None: the step is not tried
    there)."""
    out = [
        (
            "advance",
            lambda r, h: h < HORIZON_H,
            lambda h: h + 1,
            lambda b, a, h: [],
            None,
        ),
        ("tick", lambda r, h: r is not None, run_tick, post_tick, None),
    ]
    for verdict, nxt in REPORTS:
        run, post = make_report(verdict, nxt)
        name = "report(%s%s)" % (verdict, ", " + nxt if nxt else "")
        out.append(
            (
                name,
                lambda r, h: r is not None
                and r["status"] != "closed"
                and len(r["checks"]) < MAX_CHECKS,
                run,
                post,
                ("closed", store.StateError),
            )
        )
    for outcome in OUTCOMES:
        run, post = make_close(outcome)
        out.append(
            (
                "close(%s)" % outcome,
                lambda r, h: r is not None and r["status"] != "closed",
                run,
                post,
                ("closed", store.StateError),
            )
        )
    out += [
        (
            "snooze(in 2h)",
            lambda r, h: r is not None and r["status"] in ("watching", "needs_you"),
            run_snooze,
            post_watch_at(2),
            ("closed|checking", store.StateError),
        ),
        (
            "reopen(in 2h)",
            lambda r, h: r is not None and r["status"] == "closed",
            run_reopen,
            post_watch_at(2),
            ("open", store.StateError),
        ),
        (
            "check now",
            lambda r, h: r is not None and r["status"] in ("watching", "needs_you"),
            run_check_now,
            post_watch_at(0),
            ("closed|checking", store.StateError),
        ),
        ("delete", lambda r, h: r is not None, run_delete, post_delete, None),
    ]
    return out


START = [
    ("one checkpoint (in 1h)", {"when": "in 1h"}),
    ("two checkpoints (in 1h, in 3h)", {"when": "in 1h, in 3h"}),
    ("every 1h, 2 checks", {"when": "in 1h", "every": "1h", "max_checks": 2}),
]


def start_state(sched: dict) -> tuple:
    restore(("", "", "", 0))
    body = {
        "title": "model",
        "question": "did it work?",
        "mode": "agent",
        "repo_path": str(_SCRATCH),
        "timeout_min": 60,
        **sched,
    }
    store.create(store.clean_new(body, now_of(0)), now_of(0))
    return snapshot(0)


# --------------------------------------------------------------------------- #
# The search
# --------------------------------------------------------------------------- #
def system_successor(state: tuple):
    """One step of the world with nobody acting: advance an hour, tick."""
    restore(state)
    hour = state[3] + 1
    run_tick(hour)
    return snapshot(hour)


def liveness(state: tuple, trail: list) -> list:
    """From watching: the scheduler alone reaches checking. From checking:
    it reaches a verdict (needs_you or watching). Assumes the tick runs at
    least once an hour (strong fairness on tick) and the clock moves."""
    restore(state)
    row = the_row()
    if row is None or row["status"] in ("closed", "needs_you"):
        return []
    want = {"watching": ("checking",), "checking": ("needs_you", "watching")}[
        row["status"]
    ]
    k = key(state)
    if k in _LIVE_OK:
        return []
    s = state
    for _ in range(LIVE_HOURS):
        s = system_successor(s)
        restore(s)
        r = the_row()
        if r is not None and r["status"] in want:
            _LIVE_OK.add(k)
            return []
    return [
        "live:%s-moves-on: still %s after %d h of hourly ticks"
        % (row["status"], _status(the_row()), LIVE_HOURS)
    ]


def check() -> int:
    total_states = 0
    tried = {}
    refused_ok = 0
    pruned = 0
    for label, sched in START:
        init = start_state(sched)
        seen = {key(init): []}
        queue = deque([(init, [])])
        errs = invariants(0)
        if errs:
            return report(label, [], errs)
        while queue:
            state, trail = queue.popleft()
            total_states += 1
            if total_states % 500 == 0:
                print("... %d states" % total_states, file=sys.stderr, flush=True)
            if total_states > MAX_STATES:
                print("BOUNDED: stopped at %d states" % MAX_STATES)
                return 1
            live = liveness(state, trail)
            if live:
                return report(label, trail, live)
            for name, pre, run, post, refuses in steps():
                restore(state)
                hour = state[3]
                before = the_row()
                before = json.loads(json.dumps(before)) if before else None
                allowed = pre(before, hour)
                if not allowed:
                    if refuses and before is not None:
                        try:
                            run(hour)
                        except refuses[1]:
                            refused_ok += 1
                            after = the_row()
                            if after != before and not (
                                after
                                and before
                                and after.get("updated_at") != before.get("updated_at")
                                and {**after, "updated_at": 0}
                                == {**before, "updated_at": 0}
                            ):
                                return report(
                                    label,
                                    trail + [name],
                                    ["guard:%s: refused but changed the state" % name],
                                )
                            continue
                        except Exception as err:  # noqa: BLE001
                            return report(
                                label,
                                trail + [name],
                                [
                                    "guard:%s: refused with %r, wanted %s"
                                    % (name, err, refuses[1].__name__)
                                ],
                            )
                        if name.startswith("report(") and before["status"] != "closed":
                            continue  # the model's MAX_CHECKS bound, not a code rule
                        return report(
                            label,
                            trail + [name],
                            [
                                "guard:%s: the code accepted it in status %s"
                                % (name, before["status"])
                            ],
                        )
                    continue
                try:
                    new_hour = run(hour)
                except Exception as err:  # noqa: BLE001
                    return report(
                        label,
                        trail + [name],
                        ["guard:%s: refused an allowed step: %r" % (name, err)],
                    )
                tried[name] = tried.get(name, 0) + 1
                after = the_row()
                errs = invariants(new_hour)
                if after is not None and before is not None:
                    errs += post(before, after, new_hour)
                elif name == "delete":
                    errs += post(before, after, new_hour)
                if errs:
                    return report(label, trail + [name], errs)
                nxt = snapshot(new_hour)
                if after is not None and len(after.get("checks") or []) > MAX_CHECKS:
                    pruned += 1
                    continue  # the model's bound: checked, not explored further
                k = key(nxt)
                if k not in seen:
                    seen[k] = trail + [name]
                    queue.append((nxt, trail + [name]))
    never = [n for n, *_ in steps() if n not in tried]
    if never:
        print("FAIL values: steps never taken in any reachable state: %s" % never)
        return 1
    print(
        "PASS follow-ups never lost. every reachable state within the bounds: %d states from %d starts, "
        "%d steps, 11 invariants, 2 liveness lines, 7 tick postconditions; %d refused steps checked. "
        "Bounds: one follow-up, %d h clock, <= %d checks (%d edge states checked, not expanded), timeout 60 min."
        % (
            total_states,
            len(START),
            len(steps()),
            refused_ok,
            HORIZON_H,
            MAX_CHECKS,
            pruned,
        )
    )
    return 0


def report(label, trail, errs) -> int:
    print("FAIL %s" % errs[0])
    for e in errs[1:]:
        print("     %s" % e)
    print("Start: %s. Steps: %s" % (label, ", ".join(trail) or "(none)"))
    return 1


if __name__ == "__main__":
    try:
        sys.exit(check())
    finally:
        import shutil

        shutil.rmtree(_SCRATCH, ignore_errors=True)
