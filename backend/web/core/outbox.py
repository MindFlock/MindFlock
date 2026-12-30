"""``GET /api/outbox``: what is shipping, what shipped, and what is waiting on you.

One payload answers "what's waiting on me / what shipped" for EVERY session —
a team run's members and the sessions you started on your own — so juggling
several workstreams costs a glance, not a tour of the rail. (The module and
the route keep the name of the web UI's old Outbox; the UI has no such place
any more.)

PURE: :func:`build` turns the instance rows (the ``/api/instances`` listing,
with their ``autopilot`` / ``lane`` / ``run`` blocks), the run records, the
autopilot store and the Verify plans into the payload ``GET /api/outbox``
serves. Rows are de-duplicated on ``(repo, branch)``: duplicate windows share a
branch (``foo`` + ``foo-copy``), and one branch's work is one row, named
after the window that drives it. :func:`outbox` is the one impure adapter: it
gathers those inputs from the live server and calls :func:`build`.

Groups, in order:

* ``waiting`` — answer or approve; nothing else needs you. A session on a
  dialog (``prompt``), one whose turn ended on a question asked in prose
  (``question``, the row's ``asking`` — answered with a prompt), a lane parked by "ask me before it ships"
  (``approve``, with the commit message and diff stat to approve), and a run's
  escalations (``stuck`` / ``blocked`` / ``ship_halted`` / ``restart`` /
  ``budget`` / ``failed``) with the next action for each.
* ``shipping`` — MindFlock is doing these; no action.
* ``shipped`` — today's commits, pushes and PRs, with checks and the Verify
  checklist when there is one.
* ``queued`` — a run's tasks waiting for a free slot.

The payload keeps all four groups. The web UI reads two things from it:
``waiting`` renders in the bell's *Needs attention* list, merged with the
per-session attention rows, so there is one place anything waits on you; and a
finished group's rail header copies its entry from ``summaries`` ("Copy
summary"). ``shipping``, ``shipped`` and ``queued`` are for other clients.
"""

from __future__ import annotations

import datetime as _dt
import time
from typing import Callable, Dict, Iterable, List, Optional

from backend.web.core import lanes as _lanes
from backend.web.core import team_runs as _runs

__all__ = ["build", "outbox", "WAITING_ACTIONS"]

#: The buttons each kind of waiting item offers.
WAITING_ACTIONS = {
    "prompt": ["answer", "open"],
    # Asked in prose (core.asking): the answer is a prompt; dismiss drops it.
    "question": ["answer", "open", "dismiss"],
    "approve": ["ship", "diff", "edit_message"],
    "stuck": ["open", "retry", "skip"],
    "blocked": ["open", "retry", "skip"],
    "ship_halted": ["retry", "open", "skip"],
    "restart": ["retry", "retry_fresh", "skip"],
    "conflict": ["retry", "open", "skip"],
    "budget": ["raise_budget", "stop"],
    "failed": ["retry", "retry_fresh", "skip"],
    # A one-for-all group's own asks (their title is the group's lead).
    "plan": ["approve", "open"],
    "release": ["release", "open"],
    "check_failed": ["open", "retry_check"],
    "lead_gone": ["cancel_group"],
    # A to-do of Your list that waits on the person: its answers are there.
    "todo": ["open_list"],
    # A same-folder split: changes (or a commit) in the lead's folder that no
    # piece owns — yours to commit, discard or undo.
    "stray": ["open"],
    # A flight parked on a *you* step (core.flights): Done / Skip go to
    # POST /api/flights/{id}/steps/{sid}/done|skip (the row's ``flight``).
    "flight_you": ["done", "skip", "open"],
    # One of MindFlock's own processes holds far more memory than its kind
    # needs and MindFlock would not restart it by itself (core.self_watch):
    # a shared MCP server with a call in flight, or the server itself.
    "helper_memory": [
        "restart_helper",
        "restart_server",
        "leave_helper",
        "allow_helper",
        "keep_helper",
        "budget_helper",
    ],
    # A run that started by itself and didn't succeed, with no route stop to
    # Retry (core.unattended: a missed schedule, a refused start, a ticket
    # the pipeline gave up on): Run it now / Open / Dismiss go to
    # POST /api/unattended/{key}/run|dismiss (the row's ``unattended``).
    "unattended": ["run_now", "schedule", "open", "dismiss"],
}
#: Waiting kinds that are the agent stopped on your answer — listed first.
_ANSWER_KINDS = frozenset({"prompt", "question"})
#: The step the autopilot is on, as a ``shipping`` row names it.
_STEP = {
    "commit": "commit",
    "check": "check",
    "push": "push",
    "pr": "make_pr",
    "merge": "merge",
}
_STEP_NOTE = {
    "commit": "committing",
    "check": "running checks",
    "push": "pushing",
    "make_pr": "opening PR",
    "merge": "merging",
}
_CHECKS = {"ok": "pass", "failed": "fail", "pending": "pending", "none": "none"}
#: How long a finished run's summary stays in ``summaries``.
SUMMARY_DAYS = 7


def _key(row: dict) -> str:
    return _lanes.branch_key(row) or "title::" + str(row.get("title") or "")


def _run_ref(run: Optional[dict], task: Optional[dict]) -> Optional[dict]:
    if not run:
        return None
    return {"id": run["id"], "name": run["name"], "task": task["id"] if task else None}


def _first_line(text: str) -> str:
    text = str(text or "").strip()
    return text.splitlines()[0][:200] if text else ""


def build(
    rows: Iterable[dict],
    runs: Iterable[dict],
    autopilot: Dict[str, dict],
    *,
    now: float,
    today_start: float,
    group: str = "all",
    verify: Optional[Callable[[dict], Optional[dict]]] = None,
    flights: Iterable[dict] = (),
    helpers: Iterable[dict] = (),
    unattended: Iterable[dict] = (),
    todos: Iterable[dict] = (),
) -> dict:
    """The ``GET /api/outbox`` payload (see the module docstring).

    ``group``: ``"all"``, a run id (that group's members and tasks only), or
    ``"own"`` (sessions in no group). ``verify(row)`` → ``{"id", "state"}`` of
    the checklist covering the row's branch, or None. ``flights``: the flight
    records (core.flights) — each one parked on you is a ``flight_you`` row.
    ``helpers``: MindFlock's own processes that need the person
    (core.self_watch ``asks``) — a ``helper_memory`` row each, about no
    session. ``unattended``: the open items of core.unattended — each one that is not
    a route's (the route's own card says it) is an ``unattended`` row.
    ``todos``: the to-dos of Your list that wait on the person (the To-do
    add-on's ``store.for_person``: an action waiting for Approve, a wait or
    check that came back) — a ``todo`` row each, about no session."""
    rows = [r for r in rows if isinstance(r, dict) and not r.get("device")]
    runs = list(runs)
    by_title: Dict[str, dict] = {}
    for r in rows:
        by_title.setdefault(str(r.get("title") or ""), r)
    member: Dict[str, tuple] = {}
    for run in runs:
        for t in run["tasks"]:
            if t["title"] and t["state"] not in ("cancelled", "skipped"):
                member.setdefault(t["title"], (run, t))

    def wanted(title: str, run: Optional[dict]) -> bool:
        if group in ("", "all"):
            return True
        if group == "own":
            return run is None and title not in member
        return bool(run) and run["id"] == group

    # One row per branch: prefer the window that drives it (holds the record).
    owners: Dict[str, dict] = {}
    for r in rows:
        key = _key(r)
        cur = owners.get(key)
        title = str(r.get("title") or "")
        if cur is None:
            owners[key] = r
            continue
        cur_t = str(cur.get("title") or "")
        if (title in autopilot and cur_t not in autopilot) or (
            title in member and cur_t not in member
        ):
            owners[key] = r
    keep = {id(r) for r in owners.values()}

    waiting: List[dict] = []
    shipping: List[dict] = []
    shipped: List[dict] = []
    queued: List[dict] = []
    listed_wait = set()
    listed_ship = set()

    for r in rows:
        if r.get("pending"):
            continue
        title = str(r.get("title") or "")
        run, task = member.get(title, (None, None))
        if not wanted(title, run):
            continue
        key = _key(r)
        rec = autopilot.get(title)
        # A verify checker (``hidden_by``) is kept off the rail and never
        # pops the ask pop-up: its agent asking is not a person's to answer
        # (only its verify is, which the session row says).
        hidden = bool(r.get("hidden_by"))
        # Every window asks for itself: each runs its own agent, so a second
        # window on the driver's branch that asks is waiting too (one row per
        # branch is for what ships, below).
        asks = str(r.get("activity") or "") == "clarify" or (
            (r.get("asking") or {}).get("kind") == "question"
            if isinstance(r.get("asking"), dict)
            else False
        )
        if id(r) not in keep and not asks:
            continue
        if str(r.get("activity") or "") == "clarify" and not hidden:
            waiting.append(
                {
                    "key": key,
                    "title": title,
                    "run": _run_ref(run, task),
                    "kind": "prompt",
                    "reason": "its agent is asking",
                    "since": float(r.get("activity_since") or 0.0),
                    "preview": None,
                    "actions": list(WAITING_ACTIONS["prompt"]),
                }
            )
            listed_wait.add(title)
            continue
        asking = r.get("asking") if isinstance(r.get("asking"), dict) else {}
        if (
            asking.get("kind") == "question"
            and not hidden
            and asking.get("text")
            and str(r.get("activity") or "") == "idle"
        ):
            waiting.append(
                {
                    "key": key,
                    "title": title,
                    "run": _run_ref(run, task),
                    "kind": "question",
                    "reason": "its agent asked a question",
                    "since": float(asking.get("ts") or 0.0),
                    "text": str(asking["text"]),
                    "preview": None,
                    "actions": list(WAITING_ACTIONS["question"]),
                }
            )
            listed_wait.add(title)
            continue
        if id(r) not in keep:
            continue
        if rec and _lanes.awaiting_approval(rec):
            held = str(rec.get("depth") or "")
            lane = _lanes.normalize_lane(rec.get("lane"))
            ds = r.get("diff_stat") if isinstance(r.get("diff_stat"), dict) else {}
            if held == "agent" and isinstance(ds.get("uncommitted"), dict):
                # Approving a COMMIT: what will be committed is the working
                # tree's change, not everything since the fork point (which
                # also counts local base commits never pushed — "3 files" for a
                # one-file change in the live run).
                ds = ds["uncommitted"]
            # A placeholder (message_auto: the task line, a "Work on …") is
            # replaced at commit time by a message written from the diff, so
            # it is not previewed as THE message — only a person's is.
            # A model-written subject (message_written) described an earlier
            # commit's diff — it is not this work's message either. The FULL
            # message is previewed (a person's multi-line message keeps its
            # body when edited); the card shows its first line.
            said = (
                ""
                if rec.get("message_auto")
                or (rec.get("message_written") and not rec.get("message_drafted"))
                else str(rec.get("message") or "").strip()
            )
            waiting.append(
                {
                    "key": key,
                    "title": title,
                    "run": _run_ref(run, task),
                    "kind": "approve",
                    "step": "commit" if held == "agent" else "push",
                    "lane": lane,
                    "reason": "waiting for your go",
                    "since": float(rec.get("updated") or 0.0),
                    # This approval's identity (when the lane was armed): an
                    # edit made on one card never carries to the next.
                    "armed_at": float(rec.get("started") or 0.0),
                    "preview": {
                        "commit_message": said or None,
                        # Only a title someone SET is previewed: otherwise the
                        # PR is filled from the branch's commits when it opens,
                        # which is not knowable (nor promised) here.
                        "pr_title": (
                            str(rec.get("pr_title") or "") or None
                            if lane in ("pr", "merge")
                            else None
                        ),
                        "files": int(ds.get("files") or 0),
                        "add": int(ds.get("additions") or 0),
                        "del": int(ds.get("deletions") or 0),
                    },
                    "actions": list(WAITING_ACTIONS["approve"]),
                }
            )
            listed_wait.add(title)
            continue
        if rec and rec.get("state") == "running":
            step = _STEP.get(str(rec.get("step") or ""))
            if step:
                lane = _lanes.normalize_lane(rec.get("lane")) or _lanes.lane_of_depth(
                    rec.get("depth")
                )
                shipping.append(
                    {
                        "key": key,
                        "title": title,
                        "run": _run_ref(run, task),
                        "step": step,
                        "note": str(rec.get("note") or "") or _STEP_NOTE[step],
                        "lane": lane,
                    }
                )
                listed_ship.add(title)
                continue
        if (
            rec
            and rec.get("state") == "done"
            and float(rec.get("updated") or 0) >= (today_start)
            # A one-for-all member's commit is internal to the group's branch
            # — not something that shipped; the group ships once, as one PR.
            and not (run and _runs.is_together(run))
        ):
            if rec.get("step") or rec.get("url"):
                shipped.append(_shipped_row(r, rec, run, task, verify))
                listed_ship.add(title)

    for run in runs:
        for t in run["tasks"]:
            title = t["title"]
            if not wanted(title, run):
                continue
            if t["state"] == "queued":
                queued.append(
                    {
                        "run": {"id": run["id"], "name": run["name"], "task": t["id"]},
                        "ref": _runs.ref_of(t) if t["kind"] == "ticket" else None,
                        "text": t["text"],
                        "title": title or None,
                        "retry_at": t["retry_at"] or None,
                    }
                )
                continue
            row = by_title.get(title)
            key = _key(row) if row else "run::%s::%s" % (run["id"], t["id"])
            if t["state"] == "needs_you" and t["reason"] not in ("prompt", "approve"):
                if title in listed_wait:
                    continue
                waiting.append(
                    {
                        "key": key,
                        "title": title,
                        "run": _run_ref(run, t),
                        "kind": t["reason"],
                        "reason": t["detail"] or t["reason"],
                        "since": _since(run, t),
                        "preview": None,
                        "actions": list(WAITING_ACTIONS.get(t["reason"], ["open"])),
                    }
                )
                listed_wait.add(title)
            elif t["state"] == "failed" and run["state"] != "cancelled":
                if (
                    float(run.get("finished_at") or 0)
                    and now - float(run["finished_at"]) > 86400.0
                ):
                    continue
                waiting.append(
                    {
                        "key": key,
                        "title": title,
                        "run": _run_ref(run, t),
                        "kind": "failed",
                        "reason": t["detail"] or "it could not be started",
                        "since": t["finished_at"] or _since(run, t),
                        "preview": None,
                        "actions": list(WAITING_ACTIONS["failed"]),
                    }
                )
            elif t["state"] == "integrating" and title not in listed_ship:
                lead = (run.get("lead") or {}).get("title") or "the lead"
                shipping.append(
                    {
                        "key": key,
                        "title": title,
                        "run": _run_ref(run, t),
                        "step": "integrate",
                        "note": (
                            t["detail"]
                            if t["reason"] == "conflict"
                            else "merging back into %s" % lead
                        ),
                        "lane": "commit",
                    }
                )
                listed_ship.add(title)
            elif (
                t["state"] in ("shipped", "integrated")
                and title not in listed_ship
                and not _runs.is_together(run)
            ):
                if float(t["finished_at"] or 0.0) < today_start:
                    continue
                rec = autopilot.get(title) or {}
                shipped.append(
                    _shipped_row(row or {"title": title}, rec, run, t, verify)
                )
                listed_ship.add(title)
        ask = _run_ask(run, now) if wanted("", run) else None
        if ask is not None:
            waiting.append(ask)
        # Not once the run has finished: a member still working when the cap
        # was reached can ship afterwards, the run finishes, and nothing
        # un-pauses it — Raise budget / Stop would ask about a run that is done.
        if (
            run["paused"]
            and run["pause_reason"] == "budget"
            and run["state"] not in _runs.RUN_FINISHED
            and wanted("", run)
        ):
            waiting.append(
                {
                    "key": "run::%s" % run["id"],
                    "title": "",
                    "run": _run_ref(run, None),
                    "kind": "budget",
                    "reason": "%s hit $%.2f" % (run["name"], run["budget_usd"]),
                    "since": _runs.asked_since(run),
                    "preview": None,
                    "actions": list(WAITING_ACTIONS["budget"]),
                }
            )

    if group in ("", "all", "own"):
        for fl in flights or ():
            row = _flight_row(fl, by_title)
            if row is not None:
                waiting.append(row)
        for h in helpers or ():
            waiting.append(_helper_row(h))
        for it in unattended or ():
            row = _unattended_row(it)
            if row is not None:
                waiting.append(row)

    if group in ("", "all", "own"):
        for t in todos:
            row = _todo_row(t)
            if row is not None:
                waiting.append(row)

    summaries = []
    for run in runs:
        if run["state"] not in _runs.RUN_FINISHED or not run.get("summary"):
            continue
        if now - float(run.get("finished_at") or 0.0) > SUMMARY_DAYS * 86400.0:
            continue
        if group not in ("", "all") and group != run["id"]:
            continue
        summaries.append(
            {
                "run": run["id"],
                "name": run["name"],
                "state": run["state"],
                "finished_at": run["finished_at"],
                "text_md": run["summary"].get("text_md") or "",
            }
        )

    # Every item says what the work IS beside the session's name: a group
    # member's ticket title or task line (None for a session on its own).
    for item in waiting + shipping + shipped:
        _run_hit, task_hit = member.get(str(item.get("title") or ""), (None, None))
        item.setdefault("text", (task_hit or {}).get("text") or None)
    for item in shipped:
        ds = (by_title.get(item["title"]) or {}).get("diff_stat")
        item["files"] = int(ds.get("files") or 0) if isinstance(ds, dict) else None
    # Answers first (a dialog or a prose question: the agent is stopped on
    # you), then everything else; oldest first within each.
    waiting.sort(
        key=lambda w: (
            0 if w.get("kind") in _ANSWER_KINDS else 1,
            float(w.get("since") or 0.0),
        )
    )
    return {
        "counts": {
            "waiting": len(waiting),
            "shipping": len(shipping),
            "shipped": len(shipped),
            "queued": len(queued),
        },
        "groups": {
            "waiting": waiting,
            "shipping": shipping,
            "shipped": shipped,
            "queued": queued,
        },
        "summaries": summaries,
    }


def _unattended_row(item: dict) -> Optional[dict]:
    """An open unattended item that is not a route's as a ``waiting`` row
    (a route's failure is that route's own halted card), or None."""
    if not isinstance(item, dict) or item.get("state") != "open":
        return None
    if item.get("kind") == "flight" or item.get("flight"):
        return None
    reason = item.get("reason") if isinstance(item.get("reason"), dict) else {}
    action = item.get("action") if isinstance(item.get("action"), dict) else {}
    acts = []
    if action.get("kind") in ("run_template", "run_plan"):
        acts.append("run_now")
    if action.get("kind") == "schedule":
        # Several schedules missed while this device was away: each one's
        # own Run now is in Schedule.
        acts.append("schedule")
    if item.get("session"):
        acts.append("open")
    acts.append("dismiss")
    try:
        from backend.web.core import unattended as _unattended

        headline = _unattended.title_line(item)
    except Exception:  # noqa: BLE001
        headline = str(item.get("name") or "")
    return {
        "key": "unattended::%s" % item.get("key"),
        "title": str(item.get("session") or ""),
        "run": None,
        "kind": "unattended",
        "reason": str(reason.get("text") or ""),
        "since": float(item.get("at") or 0.0),
        "text": headline,
        "preview": None,
        "actions": acts,
        "unattended": {
            "key": str(item.get("key") or ""),
            "name": str(item.get("name") or ""),
            "by": str(item.get("by") or ""),
            "device": str(item.get("device") or ""),
            "reason": reason,
            "action": action,
        },
    }


def _flight_row(flight: dict, by_title: Dict[str, dict]) -> Optional[dict]:
    """A flight waiting on you as a ``waiting`` item, or None."""
    from backend.web.core import flights as _flights

    if not isinstance(flight, dict) or flight.get("state") != "waiting_you":
        return None
    step = _flights.step_view(flight)
    if not step:
        return None
    text, items = _flights.you_text(flight)
    title = str(flight.get("session") or "")
    row = by_title.get(title)
    return {
        "key": "flight::%s::%s" % (flight["id"], step["id"]),
        "title": title,
        "run": None,
        "kind": "flight_you",
        "reason": text or step["title"],
        "since": float(step.get("since") or flight.get("updated") or 0.0),
        "text": text or None,
        "preview": None,
        "actions": list(WAITING_ACTIONS["flight_you"]),
        "flight": {
            "id": flight["id"],
            "plan_name": flight.get("plan_name") or "",
            "step": step["id"],
            "step_title": step["title"],
            "kind": step["kind"],
            "items": items,
        },
        "branch": str((row or {}).get("branch") or flight.get("branch") or ""),
    }


def _run_ask(run: dict, now: float = 0.0) -> Optional[dict]:
    """A one-for-all group's own "waiting on you" item, or None: its lead's
    plan to approve, its one PR to open, a check that keeps failing — or a
    lead that has been gone long enough that nothing can move."""
    lead = (run.get("lead") or {}).get("title") or ""
    state = run["state"]
    base = {
        "key": "run::%s::%s" % (run["id"], state),
        "title": lead,
        "run": _run_ref(run, None),
        "since": _runs.asked_since(run),
    }
    gone = _runs.lead_gone(run, now) if now else ""
    if gone:
        return dict(
            base,
            kind="lead_gone",
            reason=gone,
            preview=None,
            actions=list(WAITING_ACTIONS["lead_gone"]),
        )
    if state == "plan_ready" and run.get("plan"):
        pieces = run["plan"]["pieces"]
        return dict(
            base,
            kind="plan",
            reason="%s proposed %d pieces — approve to start them"
            % (lead or "the lead", len(pieces)),
            preview={
                "pieces": [
                    {"title": p["title"], "paths": list(p["paths"])} for p in pieces
                ]
            },
            actions=list(WAITING_ACTIONS["plan"]),
        )
    rel = run.get("release") or {}
    if state == "release_ready" and rel.get("state") in ("ready", "failed"):
        merged = sum(1 for t in run["tasks"] if t["state"] == "integrated")
        # A same-folder split's pieces are committed on the branch, not merged.
        into = "committed on" if _runs.same_folder(run) else "merged into"
        reason = "%d %s %s — one PR is ready to open" % (
            merged,
            into,
            rel.get("branch") or lead or "one branch",
        )
        local = str(rel.get("local_origin") or "")
        if local:
            # The lead's origin is a folder on this machine: the release can
            # only push there — never promise a PR it cannot open.
            reason = (
                "%d %s %s — its origin is a folder on this machine "
                "(%s): releasing pushes there, no PR can be opened"
                % (merged, into, rel.get("branch") or lead or "one branch", local)
            )
        if rel.get("state") == "failed" and rel.get("detail"):
            reason = "the release stopped: %s" % rel["detail"]
        return dict(
            base,
            kind="release",
            reason=reason,
            preview={
                "pr_title": rel.get("title") or None,
                "base": rel.get("base") or None,
                "branch": rel.get("branch") or None,
                "files": int(rel.get("files") or 0),
                "add": int(rel.get("add") or 0),
                "del": int(rel.get("del") or 0),
                "check": (run.get("check") or {}).get("state") or None,
                # The group's lane labels the buttons: "Open the PR" never
                # merges; a merge group's primary is "merge when checks pass".
                "lane": "push" if local else run["policy"]["lane"],
                "local_origin": local or None,
            },
            actions=list(WAITING_ACTIONS["release"]),
        )
    chk = run.get("check") or {}
    if state == "checking" and chk.get("state") == "failed":
        return dict(
            base,
            kind="check_failed",
            reason="the check failed on the merged branch: %s"
            % (chk.get("summary") or chk.get("command") or "see its log"),
            preview=None,
            actions=list(WAITING_ACTIONS["check_failed"]),
        )
    sf = run.get("sf") or {}
    stray = list(sf.get("stray") or [])
    stray_commits = list(sf.get("stray_commits") or [])
    if (
        _runs.same_folder(run)
        and (stray or stray_commits)
        and state not in _runs.RUN_FINISHED
    ):
        parts = []
        if stray:
            parts.append(
                "changes no piece owns in %s's folder (%s) — commit or discard "
                "them yourself" % (lead or "the lead", ", ".join(stray[:4]))
            )
        if stray_commits:
            parts.append(
                "a commit no piece made is on the team run's branch (%s)"
                % ", ".join(c[:9] for c in stray_commits[:3])
            )
        return dict(
            base,
            key="run::%s::stray" % run["id"],
            kind="stray",
            reason="; ".join(parts),
            preview={"paths": stray[:20], "commits": stray_commits[:5]},
            actions=list(WAITING_ACTIONS["stray"]),
        )
    return None


def _since(run: dict, task: dict) -> float:
    for ev in reversed(run.get("events") or []):
        if ev.get("task") == task["id"]:
            return float(ev.get("ts") or 0.0)
    return float(task.get("started_at") or 0.0)


def _shipped_row(row, rec, run, task, verify) -> dict:
    ms = row.get("merge_state") if isinstance(row.get("merge_state"), dict) else None
    url = str((rec or {}).get("url") or "") or str(row.get("pr_url") or "")
    if task is not None and not url:
        url = task.get("pr_url") or ""
    if ms and ms.get("state"):
        pr_state = str(ms["state"]).lower()
    elif (rec or {}).get("step") == "merge":
        pr_state = "merged"
    else:
        pr_state = "open" if url else None
    checks = _CHECKS.get(str((ms or {}).get("checks") or ""))
    if task is not None and task.get("flag") == "checks_failed":
        checks = "fail"
    return {
        "key": _key(row),
        "title": str(row.get("title") or ""),
        "run": _run_ref(run, task),
        "pr_url": url or None,
        "pr_state": pr_state,
        "checks": checks,
        "commit_subject": _first_line((rec or {}).get("message")) or None,
        "lane": _lanes.normalize_lane((rec or {}).get("lane"))
        or _lanes.lane_of_depth((rec or {}).get("depth"))
        or None,
        "verify": verify(row) if (verify and row.get("branch")) else None,
    }


def _todo_row(t: dict) -> Optional[dict]:
    """A ``todo`` waiting row: a to-do of Your list that is stopped until
    the person acts (an action waiting for Approve, a wait or check that
    came back to them). It counts in Needs you like any other waiting row;
    its one button opens Your list, where its answers are."""
    if not isinstance(t, dict) or not t.get("id"):
        return None
    approval = t.get("why") == "approval"
    what = str(t.get("what") or "").strip()
    text = _first_line(str(t.get("text") or "")) or "A to-do"
    return {
        "key": "todo::%s" % t["id"],
        "title": "",
        "run": None,
        "kind": "todo",
        "reason": (
            (
                "Waits for your approval: %s" % what
                if what
                else "Waits for your approval"
            )
            if approval
            else "Its check could not finish. It is yours again"
        ),
        "since": float(t.get("since") or 0.0),
        "text": text,
        "preview": None,
        "actions": list(WAITING_ACTIONS["todo"]),
        "todo": {
            "id": str(t["id"]),
            "why": "approval" if approval else "trouble",
            "what": what,
        },
    }


def _helper_row(h: dict) -> dict:
    """A ``helper_memory`` waiting row from a core.self_watch ask."""
    allowed = WAITING_ACTIONS["helper_memory"]
    return {
        "key": str(h.get("key") or "helper::" + str(h.get("id") or "")),
        "title": "",
        "run": None,
        "kind": "helper_memory",
        "reason": str(h.get("reason") or ""),
        "since": float(h.get("since") or 0.0),
        "preview": None,
        "actions": [a for a in h.get("actions") or [] if a in allowed],
        "helper": {
            "id": h.get("id"),
            "kind": h.get("kind"),
            "label": h.get("label"),
            "mb": h.get("mb"),
            "budget_mb": h.get("budget_mb"),
            "settled_mb": h.get("settled_mb"),
            "allow_mb": h.get("allow_mb"),
            "cause": bool(h.get("cause")),
        },
    }


def outbox(group: str = "all", *, gaps: Optional[List[str]] = None) -> dict:
    """``GET /api/outbox``: :func:`build` over the live rows, runs, autopilot
    store and Verify plans. ``gaps``: when a list, the name of each source
    that could not be read is added to it (``flights``, ``helpers``,
    ``todos``, ``unattended``): the waiting group then lacks its rows."""
    from backend.web import server as srv
    from backend.web.core import autopilot as _autopilot
    from backend.web.core import events as _events

    rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    try:
        rows += srv._pending_rows()
    except Exception:  # noqa: BLE001
        pass
    try:
        # An ask just answered is waiting no more, while its row catches up.
        from backend.web.core import agent_io as _agent_io

        rows = _agent_io.answered_off(rows)
    except Exception:  # noqa: BLE001
        pass
    now = time.time()
    today = _dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    def _verify(row: dict):
        try:
            pid = srv._test_plans.owner_for_branch(
                str(row.get("title") or ""),
                str(row.get("path") or ""),
                str(row.get("branch") or ""),
            )
        except Exception:  # noqa: BLE001
            return None
        return {"id": pid} if pid else None

    try:
        from backend.web.core import flights as _flights

        flights = _flights.list_flights(include_finished=False)
    except Exception:  # noqa: BLE001 — the bell never fails on the flights store
        _gap(gaps, "flights")
        flights = []
    return build(
        rows,
        _runs.list_runs(),
        _autopilot.snapshot(),
        now=now,
        today_start=today.timestamp(),
        group=group or "all",
        verify=_verify,
        flights=flights,
        helpers=_helpers(gaps),
        unattended=_open_unattended(gaps),
        todos=_todos_for_person(gaps),
    )


def _gap(gaps: Optional[List[str]], name: str) -> None:
    if gaps is not None and name not in gaps:
        gaps.append(name)


def _helpers(gaps: Optional[List[str]] = None) -> List[dict]:
    try:
        from backend.web.core import self_watch as _self_watch

        return _self_watch.asks()
    except Exception:  # noqa: BLE001 — the bell never fails on the watch
        _gap(gaps, "helpers")
        return []


def _todos_for_person(gaps: Optional[List[str]] = None) -> List[dict]:
    try:
        from backend.web.addons.todo import store as _todo_store

        return _todo_store.for_person()
    except Exception:  # noqa: BLE001 — the bell never fails on the to-do list
        _gap(gaps, "todos")
        return []


def _open_unattended(gaps: Optional[List[str]] = None) -> List[dict]:
    try:
        from backend.web.core import unattended as _unattended

        return _unattended.items()
    except Exception:  # noqa: BLE001 — the bell never fails on this store
        _gap(gaps, "unattended")
        return []
