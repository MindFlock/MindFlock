"""Creating a session — the core of ``POST /api/instances``, callable without HTTP.

The route is a thin wrapper around :func:`create`; a team run
(``core.team_run_driver``) creates its task sessions through the very same
code, so a run's session is validated, named, claimed under the registry lock,
red-zone-prompted, queued and started exactly as one from the New dialog.

Like the other extracted modules this calls back through the server namespace
(``srv.<name>``) for everything that lives there, which keeps
``monkeypatch.setattr(server, "_foo", ...)`` working in tests.
"""

from __future__ import annotations

import asyncio
import contextvars
import concurrent.futures
import json
import os
import re
import threading
import time
from typing import Dict, Optional, Tuple

from fastapi.responses import JSONResponse

from backend.web.core import git_merge as _git_merge
from backend.web.core import hidden_sessions as _hidden_sessions
from backend.web.core import quiet_sessions as _quiet_sessions
from backend.web.core import launch_gate as _launch_gate
from backend.web.core import lineage as _lineage
from backend.web.core import pending as _pending
from backend.web.core import rename as _rename
from backend.web.core import person_sessions as _person_sessions
from backend.web.core import plain_repo as _plain_repo
from backend.web.core import projects as _projects
from backend.web.core import session_teardown as _session_teardown
from backend.web.core import repo_branches as _repo_branches
from backend.web.core import shared_branch as _shared_branch
from backend.web.core import spawn_intent as _spawn_intent

__all__ = [
    "create",
    "create_gated",
    "create_requested",
    "create_result",
    "free_title",
    "memory_refusal",
    "note_started",
    "pool_account",
    "route_check",
    "start_batch",
    "STARTED_FROM",
    "title_from_prompt",
]


def _server():
    """The ``backend.web.server`` module, imported lazily (circular import)."""
    from backend.web import server

    return server


def _name_taken(title: str) -> dict:
    """The 409 body for a title a live session already has. ``detail`` is the
    sentence a person reads (the web client shows it over ``error``);
    ``error`` keeps the ``instance … already exists`` text the MCP tools, the
    team-run and flight drivers and the CLI match on."""
    return {
        "error": "instance %s already exists" % title,
        "detail": "Another session is already named %s. Pick a different name." % title,
    }


def _still_closing(title: str) -> dict:
    """The 409 body for a title whose last session has not finished closing."""
    return {
        "error": "instance %s is still closing" % title,
        "detail": "The last session called %s is still closing. Try again in a moment."
        % title,
        "closing": True,
    }


async def create(
    payload: dict,
    *,
    peer_share: str = "",
    person: str = "",
    carry_ref: str = "",
    branched_from: str = "",
    gated: bool = False,
    drained: bool = False,
    kind: str = "",
    admitted: str = "",
) -> JSONResponse:
    """Create a session and Start it in the background (returns 202 immediately).

    Accepted ``payload`` keys:

    * ``title`` — session name (also the ENGINE.instances key). Blank is
      named from the ``prompt`` (:func:`title_from_prompt`, numbered ``-N`` to
      stay unique), or with no prompt quick-launches an auto-numbered
      ``untitled`` / ``untitled-N``. For a provisioned
      session a title that is itself a branch path (``feature/sc-123/foo``,
      matching ``^[A-Za-z0-9._/-]+$``) is used verbatim as ``new_branch`` and the
      title becomes its last segment.
    * ``program`` — agent CLI to launch (defaults to the engine default).
    * ``provisioned`` — provisioned mode (git base-clone + per-session worktree/
      clone); requires git and either a configured ``[repository].url`` or a
      chosen ``repo_path``.
    * ``workspace_strategy`` — ``"worktree"`` (default) or ``"clone"``.
    * ``story_id`` — ticket id; seeds a default title/branch when the title is
      blank.
    * ``prompt`` — initial prompt (held in the prompt queue instead of seeded
      directly when the worktree declares a setup pass, so it survives setup,
      or when the CLI takes no prompt argument). The 202 body's
      ``prompt_delivery`` says which: ``seeded`` / ``queued`` / ``none``.
    * ``repo_path`` — a user-chosen local repo to base the session on.
    * ``in_place`` — run directly in ``repo_path`` (no worktree); forced on for a
      non-git folder. Ignored in provisioned mode.
    * ``general`` — ``true``: a General session ("Ask or do anything on this
      computer"): no repo, no git, no branch; the agent runs in a folder of
      its own under ``~/.mindflock/general`` (:mod:`backend.session.general`).
      ``repo_path`` / ``in_place`` / ``init_repo`` are ignored; 400 with
      ``provisioned``, a ``playbook``, ``base_ref`` / ``base_branch`` /
      ``continue_branch`` or ``fence``.
    * ``guess_place`` — ``true`` with no ``repo_path`` (and not ``general``):
      MindFlock picks the place from the prompt
      (:func:`backend.web.core.repo_guess.guess_now`: a repo, or General) —
      what voice, the To-do list and MCP spawns without a repo send. The 202
      body's ``place_guess`` says what was picked and why.
    * ``init_repo`` — ``git init`` an empty folder first (plus an initial commit).
      Combines with ``in_place``: init the folder and then work directly in it.
    * ``launch_args`` — per-session agent flags; absent means inherit the global
      default, present (even ``[]``) means use exactly these.
    * ``extra_launch_args`` — flags ADDED to the global default (ignored when
      ``launch_args`` is present).
    * ``profile_id`` — auth profile the agent runs under; absent/blank means
      inherit the global default profile, ``"default"`` pins the CLI's own
      ambient login, anything else must name a configured profile.
    * ``profile_model`` — this session's model override of the profile's own
      model pin (e.g. an OpenRouter model id); blank keeps the pin.
    * ``plan_first`` — append the plan-first instruction to ``prompt``: the
      agent lists every file it intends to touch (a ``mindflock-plan`` block)
      and waits for Go before editing. The repo's red zones are named in the
      prompt either way.
    * ``parent`` — title of a LIVE local session this one works for (an
      orchestrator agent spawning a worker); 400 ``unknown parent session``
      otherwise, 409 when the parent is over budget.
    * ``spawned`` — boolean (strict): an agent, not a human, created this
      session. Only settable here, never afterwards; it is what lets an agent
      later delete the session.
    * ``hidden_by`` — the feature that owns this session and keeps it off the
      rail, the window numbers and the prompt-target pickers (the row's
      ``hidden_by``; core.hidden_sessions). ``"verify"`` is the only value —
      what ``run_test_plan`` passes for a checklist run; absent/``""`` is an
      ordinary session; anything else is 400. The title is never the signal.
    * ``quiet`` — ``"todo_check"`` / ``"followup_check"``: an agent check the
      To-do window's chat shows, kept out of the grid and the rail (the row's
      ``quiet``; core.quiet_sessions) until "Open as session" un-quiets it.
      It closes itself once its check is over. Absent/``""`` is an ordinary
      session; anything else is 400.
    * ``after`` — titles this worker runs after (needs ``parent``): created
      now, its task held in its prompt queue until they are done
      (core.worker_order). ``fence`` — ``{"only", "keep_out", "reason"}``: a
      per-session fence, in place before its task starts. ``overlap`` —
      ``"wait"`` (default: a fence overlapping an unfinished sibling's runs
      after it) or ``"parallel"``. ``run_member`` — a team run's own member:
      never ordered here. The 202 says ``prompt_delivery: "held"`` and
      ``order`` when the task is held.
    * ``base_ref`` — plain worktree sessions only (400 for provisioned or
      in-place): cut the new branch from this commit-ish of ``repo_path``
      instead of its HEAD; 400 when it names no commit. ``repo_path`` stays the
      canonical repo, so cleanup never depends on where the ref came from.
    * ``base_branch`` — with ``base_ref``: the branch recorded as the session's
      diff/stage base (default: ``base_ref`` itself when it is a local branch,
      else the repo's current branch).
    * ``continue_branch`` — with ``base_ref: "<remote>/<x>"``: work ON branch
      ``x`` itself (shared with whoever pushed it) instead of cutting a new
      branch. The remote is fetched (bounded) and must have ``x``; the local
      ``x`` is created tracking it when absent (fast-forwarded when strictly
      behind). 409 naming the worktree when ``x`` is already checked out in
      one of this repo's worktrees; 400 for a non-remote ``base_ref``, a
      provisioned or in-place session. The engine records ``x`` as the
      session's branch and base exactly as for any existing branch (and never
      deletes it); the row carries ``shared_branch: true``
      (core.shared_branch).
    * ``playbook`` — ``"split"`` (the New dialog's "Split across workers"):
      decorate ``prompt`` with the split playbook (the task stays its first
      line; idempotent) so the agent splits it across worker sessions through
      its MindFlock tools. Forces a worktree (``in_place`` is ignored). 400
      for any other playbook, an empty prompt, a non-git folder, or a CLI
      that doesn't get the MindFlock tools (attach off or unsupported). The
      session records it (``Playbook``, the row's ``playbook``): it is an
      orchestrator from its first prompt, before its first worker exists.

    Spawn limits, checked under the registry lock as the title is claimed (409
    naming the knob): a ``parent`` keeps at most ``MINDFLOCK_MAX_CHILDREN``
    (8) live children and the new session's depth (root = 0) at most
    ``MINDFLOCK_MAX_SPAWN_DEPTH`` (3); a ``spawned`` session keeps the live
    total of spawned sessions at most ``MINDFLOCK_MAX_SPAWNED`` (24). The env
    knobs are read per request.

    The three creation modes are provisioned, plain-worktree, and in-place. A
    409 is returned when the title already exists; the instance registers as
    Loading and its real Start (worktree/clone + provisioning + tmux) runs in a
    background task, so a failure is surfaced via a ``session.create_failed``
    event rather than in the 202 response. ``session.created`` carries
    ``parent`` / ``spawned`` in its data when set.

    ``person`` (a keyword, never a payload key — a caller can't name someone
    else) is the person the create is for: the route passes the request's
    (:func:`backend.web.core.auth.request_person`); blank means this
    device's own. Recorded in core.person_sessions; a peer-link session
    records none (the peer is not this person).

    ``carry_ref`` and ``branched_from`` are keywords too, passed only by
    ``POST /api/instances/{title}/branch`` (core.session_branch): a snapshot
    commit of the source worktree's uncommitted changes, laid over the new
    worktree before its agent starts (needs ``base_ref``; the engine's
    ``InstanceOptions.carry_ref``), and the source's title, which
    ``session.created`` carries as ``branched_from``.

    A typed title that is already WAITING to be created (the launch gate's
    queue, an intake start in flight) is taken too: 409, as for a live one.
    ``drained`` (keyword; :func:`queued_launch` only): this IS that waiting
    create, made now — its own placeholder row is no collision, and a failed
    background Start keeps the row as a visible failure
    (:func:`note_start_failed`; ``kind`` = what queued it). The checks a
    create can answer before anything is claimed are shared with
    :func:`create_gated` (:func:`_check_request`, :func:`_check_shape`), so
    a create about to wait hears the same 4xx at once.

    ``admitted`` (keyword): the launch-gate key :func:`create_gated` let
    this create go under (its start noted as warming); a refusal takes that
    back (``launch_gate.unnote_start``) so a create that never started
    holds no warming slot.

    **The one start path** (SPEC §8.5): every start goes through here.

    * ``plan`` — the route the new session starts on, by id: a saved
      route, a built-in (``builtin:…``), one of the four lane routes
      (``builtin:lane-*``: the session's lane is armed, no flight), or
      ``"none"`` / blank / absent: Just the agent, nothing after the agent
      (a repository's default is never applied here: the caller picks).
      ``start_at`` — the stop it starts at (a flight route only). Checked
      BEFORE anything is created (400 ``{error, code, field}``: ``code``
      ``bad_plan`` / ``unknown_plan`` / ``unknown_step`` / ``needs_project``
      / ``preflight`` with ``problems``); a create that waits in the launch
      gate's queue is checked now and started on its route when it is
      made. The route starts on the session as ``POST /api/flights/start
      {title, plan_id, start_at}`` would; the 202 says how in ``route``:
      ``{plan, flight}`` (``flight`` the flight id, null for a lane route)
      or ``{plan, error}`` when it could not start after the session was
      made (the session stays, on Just the agent). Steps drawn by hand are
      not taken here (they go through ``POST /api/flights/start``, with
      its paired-phone check).
    * ``from`` — where the start came from: one of :data:`STARTED_FROM`.
      Absent: ``agent`` for an agent's spawn or a team run's member,
      ``new`` otherwise (:func:`create_result` fills in its automatic
      kinds). Every start emits one ``session.started`` event
      ``{from, title, program, route, account?}`` (none for a quiet or
      hidden session).
    * No ``profile_id`` (blank or absent): the account comes from the
      agent's pool, the next with room (:func:`pool_account`): the default
      account, unless it is at its limit, past the pool's early switch
      (90 % of its 5-hour window) or — for an automatic start — the one
      kept for sessions you start. The 202's ``account`` names the pick
      and why; with no other account with room it stays on the default.
    """
    resp = await _create_started(
        payload,
        peer_share=peer_share,
        person=person,
        carry_ref=carry_ref,
        branched_from=branched_from,
        gated=gated,
        drained=drained,
        kind=kind,
    )
    if admitted and resp.status_code >= 400:
        try:
            await asyncio.to_thread(_launch_gate.unnote_start, admitted)
        except Exception:  # noqa: BLE001 — the refusal stands either way
            pass
    elif admitted:
        # A blank-titled create was admitted under a placeholder key; it now
        # has a name (create() noted the start under it too). Move the
        # admission over, or the one agent counts as two warming.
        made = str(_json_result(resp)[1].get("title") or "")
        if made and made != admitted:
            _launch_gate.rename(admitted, made)
    return resp


# --------------------------------------------------------------------------- #
# The one start path (SPEC §8.5): the route, the account, one event per start
# --------------------------------------------------------------------------- #
#: Where a start came from (``session.started``'s ``from``): New (``new``),
#: an Incoming ticket, issue or pull request (``incoming``), Your list's
#: Ideas (``idea``), a timer or Scheduled's Run now (``schedule``), the top
#: box (``sent``), an agent's spawn or a team run's member (``agent``), and a
#: route stop that makes a session (``route``).
STARTED_FROM = ("new", "incoming", "idea", "schedule", "sent", "agent", "route")

#: :func:`create_result`'s automatic kinds → their ``from``.
_AUTO_FROM = {"flight": "route", "schedule": "schedule", "spawn": "agent"}

#: Create keys of the start path, taken out before the create itself.
_START_KEYS = ("plan", "start_at", "from")


def _bad_route(error: str, code: str, field: str = "plan", **extra) -> JSONResponse:
    body = {"error": error, "code": code, "field": field}
    body.update(extra)
    return JSONResponse(body, status_code=400)


def route_check(payload: dict) -> Tuple[Optional[JSONResponse], Optional[dict]]:
    """The create's ``plan`` / ``start_at`` / ``from``, checked before
    anything is made (blocking: reads the routes store and the driver's
    pre-check) → ``(refusal, route)``. ``route`` is None for Just the agent,
    else ``{"plan", "start_at", "lane"}``. Nothing is written."""
    src = payload.get("from")
    if src is not None and src != "" and src not in STARTED_FROM:
        return (
            _bad_route(
                "from must be one of: %s" % ", ".join(STARTED_FROM),
                "bad_from",
                "from",
            ),
            None,
        )
    plan = payload.get("plan")
    start_at = payload.get("start_at")
    if start_at is not None and not isinstance(start_at, str):
        return _bad_route("start_at is a stop's id", "bad_plan", "start_at"), None
    start_at = (start_at or "").strip()
    if plan is not None and not isinstance(plan, str):
        return (
            _bad_route(
                "plan is a saved route's id (draw steps with POST /api/flights/start)",
                "bad_plan",
            ),
            None,
        )
    from backend.web.core import lanes as _lanes

    plan = (plan or "").strip()
    if not plan or plan == _lanes.JUST_THE_AGENT:
        if start_at:
            return (
                _bad_route("start_at needs a route (plan)", "bad_plan", "start_at"),
                None,
            )
        return None, None
    general = payload.get("general") is True
    if _lanes.is_lane_route(plan):
        if start_at:
            return (
                _bad_route(
                    "%s has no stops to start at" % _lanes.route_name(plan),
                    "unknown_step",
                    "start_at",
                ),
                None,
            )
        if general:
            return (
                _bad_route(
                    "%s ships a branch — a General session has none; pick a project"
                    % _lanes.route_name(plan),
                    "needs_project",
                ),
                None,
            )
        return None, {"plan": plan, "start_at": "", "lane": True}
    from backend.web.core import flights as _flights

    found = _flights.get_plan(plan)
    if found is None:
        return _bad_route("no such route: %s" % plan, "unknown_plan"), None
    try:
        _flights.start_cursor(found, start_at, attach=True)
    except _flights.FlightError as err:
        return _bad_route(err.detail, err.error, "start_at"), None
    from backend.web.core import flight_driver as _driver

    try:
        problems = _driver._preflight_safe(
            found,
            repo=str(payload.get("repo_path") or "").strip(),
            session=None,
            attach=True,
            start_at=start_at,
        )
    except _flights.FlightError as err:
        return _bad_route(err.detail, err.error, "plan"), None
    if problems:
        first = problems[0]
        return (
            _bad_route(
                str(first.get("detail") or "this route can't start here"),
                "preflight",
                str(first.get("field") or "plan"),
                problems=problems,
            ),
            None,
        )
    return None, {"plan": plan, "start_at": start_at, "lane": False}


def _started_from(payload: dict) -> str:
    src = str(payload.get("from") or "")
    if src in STARTED_FROM:
        return src
    if payload.get("spawned") is True or payload.get("run_member"):
        return "agent"
    return "new"


def _route_by(src: str, payload: dict) -> str:
    """Who a flight started by the create says started it (flights'
    ``by``)."""
    if src == "schedule":
        return "schedule"
    if src == "incoming":
        return "intake"
    if src == "agent" and str(payload.get("parent") or "").strip():
        return "agent:%s" % str(payload.get("parent")).strip()
    return "user"


def _cli_of(program: str) -> str:
    prog = str(program or "").strip().split(" ")[0]
    return prog.replace("\\", "/").rsplit("/", 1)[-1].lower()


def _fresh_pct(ph, agent: str, profile_id: str, now: float) -> Optional[float]:
    """``profile_id``'s 5-hour window, % used, from a reading under 30
    minutes old (``profile_home._reading``; "" = the agent's own login), else
    None: unknown."""
    r = ph._reading(agent, profile_id)
    if not isinstance(r, dict):
        return None
    try:
        if now - float(r.get("fetched_at") or 0) >= ph._READING_FRESH_S:
            return None
    except (TypeError, ValueError):
        return None
    pct = r.get("percent_used")
    return float(pct) if isinstance(pct, (int, float)) else None


def next_with_room(
    program: str, *, automatic: bool = False, now: Optional[float] = None
) -> Optional[dict]:
    """The account a new session with no account picked starts on, from its
    agent's pool (SPEC §13.2, "next with room") → None when the agent has no
    pool of two or more accounts here (one account: nothing changes), else
    ``{"profile_id", "label", "from", "why"}``. ``why`` is ``""`` when the
    start stays on the default account (``profile_id`` is then that account,
    ``"default"`` for the agent's own login); New shows it as "Next with room
    (Personal)" and preselects the account it names.

    The default account stays unless it is cooling down after a limit
    (``why`` ``limit``), a reading under 30 minutes old has it at or past
    the pool's early switch (90 % of its 5-hour window; ``early``), or the
    start is ``automatic`` and it is the account kept for sessions you start
    (``kept``). Then the pool's own walk (``profile_home.limit_swap_target``:
    in order or spread evenly, skipping accounts left out, signed out, on
    the same login, cooling or spent) picks the next one. One that is itself
    past the early switch is walked past, to the next with room; when every
    other one is past it too, the one with the most room is taken, and for
    an early switch only when it has more room than the default. With none
    the start stays on the default. A pool set to "Ask me" or "Wait" never
    moves a start by itself. Blocking (reads files, never a login); never
    raises."""
    try:
        from backend.providers import auth_profiles as ap
        from backend.providers import profile_home as ph

        name = _cli_of(program)
        pool = ap.pool(name)
        order = list(pool.get("order") or []) if pool else []
        if len(order) < 2 or ph.spec_for(name) is None:
            return None
        now = time.time() if now is None else float(now)
        labels = pool.get("labels") or {}
        current = ap.effective_profile_id("") or ap.AMBIENT_ID
        here = str(labels.get(current) or current)
        stay = {"profile_id": current, "label": here, "from": here, "why": ""}
        if pool.get("on_limit") != "switch":
            # "Ask me" and "Wait": a start never changes account by itself.
            return stay
        early = pool.get("early_pct", 90)

        def reading_id(pid: str) -> str:
            return "" if pid == ap.AMBIENT_ID else pid

        cur_pct = None
        why = ""
        if automatic and current == pool.get("reserve_id"):
            why = "kept"
        elif ph.cooling_until(name, reading_id(current), now) is not None:
            why = "limit"
        else:
            cur_pct = _fresh_pct(ph, name, reading_id(current), now)
            if cur_pct is not None and cur_pct >= early:
                why = "early" if cur_pct < 100 else "limit"
        if not why:
            return stay
        # Walk the pool from the default: each step asks the chooser for the
        # account after the last one it named, until one has room.
        picks = []
        seen = {current}
        pin = ""
        for _ in order:
            target = ph.limit_swap_target(program, pin, now=now, automatic=automatic)
            pid = target.get("profile_id")
            if not pid or pid in seen:
                break
            seen.add(pid)
            pct = _fresh_pct(ph, name, reading_id(pid), now)
            picks.append((pid, str(target.get("label") or labels.get(pid) or pid), pct))
            if pct is None or pct < early:
                break
            pin = pid
        roomy = [p for p in picks if p[2] is None or p[2] < early]
        if roomy:
            pick = roomy[0]
        elif picks:
            pick = min(picks, key=lambda p: p[2])
            if why == "early" and cur_pct is not None and pick[2] >= cur_pct:
                return stay
        else:
            return stay
        return {"profile_id": pick[0], "label": pick[1], "from": here, "why": why}
    except Exception:  # noqa: BLE001 — the default account is always a start
        return None


def pool_account(
    program: str, *, automatic: bool = False, now: Optional[float] = None
) -> Optional[dict]:
    """:func:`next_with_room` for the start itself → None to stay on the
    default account (today's behaviour), else ``{"profile_id", "label",
    "from", "why"}`` of the account it moves to. A pool of one account is
    never read. Blocking; never raises."""
    pick = next_with_room(program, automatic=automatic, now=now)
    return pick if pick and pick.get("why") else None


def next_with_room_all(now: Optional[float] = None) -> Dict[str, dict]:
    """:func:`next_with_room` for a person's start of every agent with a
    pool of two or more accounts, by agent name (what New preselects).
    Never raises."""
    out: Dict[str, dict] = {}
    try:
        from backend.providers import auth_profiles as ap

        agents = sorted(getattr(ap, "POOL_AGENTS", ()) or ())
    except Exception:  # noqa: BLE001
        return out
    for agent in agents:
        pick = next_with_room(agent, now=now)
        if pick is not None:
            out[agent] = pick
    return out


def note_started(
    title: str,
    src: str,
    *,
    program: str = "",
    route: str = "",
    account: Optional[dict] = None,
    project: str = "",
) -> None:
    """One ``session.started`` event for a start (SPEC §8.5): ``{from,
    title, program, route, account?}`` — what the bell ("Started from
    Ideas: …"), History and the lower bar's counts read. Starts that make
    their session outside :func:`create` (Incoming's ticket, issue, epic
    and pull-request starts) call it next to their ``session.created``.
    Never raises."""
    try:
        if not route and src == "incoming":
            # Intake arms its flight before the session exists
            # (flights.arm_pending): that is the route it starts on.
            try:
                from backend.web.core import flights as _flights

                armed = _flights.for_session(title) or {}
                route = str(armed.get("plan_id") or "")
            except Exception:  # noqa: BLE001
                route = ""
        data = {
            "from": src if src in STARTED_FROM else "new",
            "title": title,
            "program": program,
            "route": route,
        }
        if account:
            data["account"] = dict(account)
        _server()._events.BUS.emit("session.started", session=title, data=data)
    except Exception:  # noqa: BLE001 — an event never fails a start
        pass
    if src == "incoming":
        # Intake's ticket, issue, epic and pull-request starts make their
        # session outside create(): they find their project here, by the
        # ticket's text (core.projects; one stat while there is none).
        try:
            with _server().ENGINE.lock:
                inst = _server().ENGINE.instances.get(title)
            if inst is not None:
                _projects.on_session_created(
                    str(getattr(inst, "lineage_id", "") or ""),
                    prompt=str(
                        getattr(inst, "Task", "") or getattr(inst, "Prompt", "") or ""
                    ),
                    project=project,
                    ticket=True,
                )
        except Exception:  # noqa: BLE001 — never fails a start
            pass


async def _arm_lane_route(title: str, plan: str) -> dict:
    """A lane route on a session just made: its lane armed now, before its
    workspace exists (``require_workspace=False``, the way a scheduled
    template run arms its new session), with the ``/lane`` route's own
    refusals (no git, a folder or branch another session drives) → ``{flight:
    None}`` or ``{error}``. Blocking work in threads; raises nothing it does
    not catch in :func:`_start_route`."""
    import json as _json

    from backend.web.core import lanes as _lanes

    srv = _server()
    lane = _lanes.lane_of_route(plan)
    if not srv.git_available():
        return {
            "error": "%s needs git, and git isn't installed here"
            % (_lanes.route_name(plan))
        }
    refused = await asyncio.to_thread(srv._lane_refusal, title, lane)
    if refused is not None:
        try:
            err = _json.loads(bytes(refused.body).decode("utf-8") or "{}")
        except (ValueError, AttributeError):
            err = {}
        return {"error": str(err.get("error") or "the route did not start")}
    await asyncio.to_thread(
        lambda: _lanes.arm_session(title, lane, require_workspace=False, by="user")
    )
    try:
        srv._publish_autopilot(title)
    except Exception:  # noqa: BLE001 — the row catches up on its next poll
        pass
    return {"flight": None}


async def _start_route(title: str, route: dict, by: str) -> dict:
    """Put the just-made session ``title`` on ``route`` → the 202's
    ``route`` block. Never raises: a route that could not start leaves the
    session on Just the agent, and says why."""
    out: dict = {"plan": route["plan"]}
    try:
        if route["lane"]:
            out.update(await _arm_lane_route(title, route["plan"]))
            return out
        from backend.web.core import flight_driver as _driver

        flight = await _driver.start(
            {
                "title": title,
                "plan_id": route["plan"],
                "start_at": route["start_at"],
                "by": by,
            }
        )
        out["flight"] = str((flight or {}).get("id") or "") or None
    except Exception as err:  # noqa: BLE001 — FlightError, PreflightError, …
        detail = (
            getattr(err, "detail", "")
            or getattr(err, "message", "")
            or str(err)
            or err.__class__.__name__
        )
        out["error"] = str(detail)
    return out


async def _create_started(
    payload: dict,
    *,
    peer_share: str = "",
    person: str = "",
    carry_ref: str = "",
    branched_from: str = "",
    gated: bool = False,
    drained: bool = False,
    kind: str = "",
) -> JSONResponse:
    """:func:`_create` on the start path: the route checked first, the
    account from the pool, then the create, the route started on the new
    session and its ``session.started`` event."""
    payload = dict(payload or {})
    refused, route = await asyncio.to_thread(route_check, payload)
    if refused is not None:
        return refused
    if peer_share and route is not None:
        # A shared-folder session never ships or runs a route's stops.
        return _bad_route("a shared-folder session runs no route", "bad_plan")
    src = _started_from(payload)
    for key in _START_KEYS:
        payload.pop(key, None)
    account = None
    if not str(payload.get("profile_id") or "").strip() and not peer_share:
        srv = _server()
        program = (
            str(payload.get("program") or "").strip() or srv.ENGINE.default_program()
        )
        automatic = bool(
            gated or payload.get("spawned") is True or payload.get("run_member")
        )
        account = await asyncio.to_thread(pool_account, program, automatic=automatic)
        if account is not None:
            payload["profile_id"] = account["profile_id"]
    resp = await _create(
        payload,
        peer_share=peer_share,
        person=person,
        carry_ref=carry_ref,
        branched_from=branched_from,
        gated=gated,
        drained=drained,
        kind=kind,
    )
    if resp.status_code != 202:
        return resp
    status, body = _json_result(resp)
    title = str(body.get("title") or "")
    if not title:
        return resp
    if route is not None:
        body["route"] = await _start_route(title, route, _route_by(src, payload))
    if account is not None:
        body["account"] = account
        # The pool's pick, not a person's: it may switch at a limit.
        from backend.web.core import limit_switch as _limit_switch

        _limit_switch.note_pool_pin(title, account["profile_id"])
    if not payload.get("quiet") and not payload.get("hidden_by"):
        note_started(
            title,
            src,
            program=str(body.get("program") or ""),
            route=route["plan"] if route is not None else "",
            account=account,
        )
    return JSONResponse(body, status_code=status)


async def _create(
    payload: dict,
    *,
    peer_share: str = "",
    person: str = "",
    carry_ref: str = "",
    branched_from: str = "",
    gated: bool = False,
    drained: bool = False,
    kind: str = "",
) -> JSONResponse:
    """:func:`create`'s body (the wrapper takes back a gate admission whose
    create was refused)."""
    srv = _server()
    payload = payload or {}
    refused = handoff_prompt_refusal(payload)
    if refused is not None:
        return refused
    await resolve_place(payload, peer_share)
    general = payload.get("general") is True and not peer_share
    if general:
        refused = _general_refusal(payload)
        if refused is not None:
            return refused
    title = (payload.get("title", "") or "").strip()
    program = (payload.get("program", "") or "").strip() or srv.ENGINE.default_program()
    # A session of this very name was just closed and is still being torn
    # down: wait for that, or its teardown would stop OUR tmux session and
    # drop OUR per-title state (core.session_teardown).
    # (The same wait every other start path gets through
    # user_guards.check_start; here first, before anything is prepared.)
    if title and _session_teardown.pending(title):
        if await asyncio.to_thread(_session_teardown.start_refusal, title):
            return JSONResponse(_still_closing(title), status_code=409)

    err_resp, req = await _check_request(payload, program, peer_share)
    if err_resp is not None:
        return err_resp
    launch_args = req["launch_args"]
    profile_id = req["profile_id"]
    profile_model = req["profile_model"]
    parent = req["parent"]
    spawned = req["spawned"]
    hidden_by = req["hidden_by"]
    quiet = req["quiet"]
    from backend.web.core import peer_guard as _peer_guard

    # Worker order + fences (see core.worker_order): the fence was checked
    # above, before anything is claimed, so a bad fence costs nothing.
    order_files = None
    _f = req["fence"]
    if _f and _f.get("only") and parent:
        # The parent's tracked files: two fences covering one existing
        # file overlap even when their globs look unrelated.
        try:
            pwt = srv.ENGINE.instances[parent].GetWorktreePath()
            order_files = await asyncio.to_thread(_git_merge.tracked_files, pwt)
        except Exception:  # noqa: BLE001
            order_files = None
    # Memory guard: an agent fanning out workers is how a big job runs the
    # machine out of memory, so an agent's create waits for headroom. A team
    # run's own members are held by its planner instead (they stay queued
    # rather than failing here), and a person's create is never refused: the
    # memory banner already says what they are walking into.
    # ``gated``: the launch gate (core.launch_gate) already admitted this
    # create — the route's, a queued create's (whose Start anyway is a
    # person overriding memory), a flight's, a schedule's.
    if spawned and not payload.get("run_member") and not gated:
        mem_refusal = await asyncio.to_thread(memory_refusal)
        if mem_refusal is not None:
            return JSONResponse(mem_refusal, status_code=409)

    # --- Optional provisioned mode --------------------------------------------
    is_provisioned = bool(payload.get("provisioned", False))
    workspace_strategy = (payload.get("workspace_strategy") or "worktree").strip()
    story_id = str(payload.get("story_id", "") or "").strip()
    prompt = payload.get("prompt", "") or ""
    repo_path = str(payload.get("repo_path", "") or "")
    new_branch = ""
    err_resp, shape = _check_shape(payload, program, prompt, is_provisioned)
    if err_resp is not None:
        return err_resp
    split = shape["split"]
    # Fork point: cut the worktree from this commit-ish instead of the repo's
    # HEAD (a worker forking from its orchestrator's commit), recording
    # ``base_branch`` as the session's diff base. Plain worktree sessions only.
    base_ref = shape["base_ref"]
    base_branch = shape["base_branch"]
    continue_branch = shape["continue_branch"]

    if is_provisioned:
        # If the Name field is itself a full branch (e.g. a Shortcut ticket
        # branch like "feature/sc-17436/grafana-dashboard-…"), use it verbatim
        # as the branch and set the session name to just its last segment.
        if title and "/" in title and re.match(r"^[A-Za-z0-9._/-]+$", title):
            new_branch = title.strip("/")
            title = new_branch.split("/")[-1]
        else:
            # Default the title from the story id when one is given.
            if not title and story_id:
                title = "sc-%s" % story_id
            if title:
                # Deterministic branch: feature/sc-<id>/<slug> with a story,
                # else mindflock/<title>.
                new_branch = srv.provisioning.branch_name_for(story_id or None, title)

    # A title is a URL path segment, a tmux name and a file name: a typed
    # "feature/sc-1/x" (a branch, as a Name) becomes "feature-sc-1-x" here, or
    # every /api/instances/<title>/… route — close included — would 404.
    if title and title != _rename.safe_title(title):
        title = _rename.safe_title(title)
    if title:
        terr = _rename.title_error(title)
        if terr:
            return JSONResponse({"error": terr}, status_code=400)

    # Whether WE invented this name. A title the caller typed is theirs and a
    # collision is theirs to hear about; one we generated is ours to make unique,
    # which is what the numbering below is for — and what the claim further down
    # has to keep doing rather than answering 409 for a request in which nobody
    # typed a name at all.
    auto_title = not title
    # An empty Name with a task is named FROM the task ("add-readme-section-
    # setup"), so the row says what it is doing; with no task either it is
    # named for the folder it works in ("sitecheck-bot7"), and only a launch
    # with neither is "untitled". Either way numbered to stay unique (titles
    # key ENGINE.instances).
    title_base = (
        ""
        if title
        else (
            title_from_prompt(str(payload.get("name_from") or ""))
            or title_from_prompt(prompt)
            or ("general" if general else title_from_place(repo_path))
        )
    )
    if not title:
        title = free_title(title_base) if title_base else srv._free_untitled()
        # Provisioned sessions derive their branch from the title; the empty
        # title skipped that above, so derive it from the generated one.
        if is_provisioned and not new_branch:
            new_branch = srv.provisioning.branch_name_for(story_id or None, title)
    if title in srv.ENGINE.instances:
        return JSONResponse(_name_taken(title), status_code=409)
    # A renamed session goes by its new name everywhere, so that name is taken
    # too — a new session may not be called what another one is called.
    renamed = srv._aliases.owner_of(title, srv._session_branches())
    if renamed:
        return JSONResponse(
            {
                "error": "another session is already named “%s”" % title,
                "session": renamed,
            },
            status_code=409,
        )
    # …and so is a name WAITING to be created (the launch gate's queue, an
    # intake start in flight): claiming it now would make the waiting
    # create fail later, its task lost. Not for that create itself (nor for
    # the gated create whose admission reserved this title for it).
    if not auto_title and not drained and title in _waiting_names(claiming=False):
        return JSONResponse(_name_taken(title), status_code=409)
    # The person's guard hooks (core.user_guards): session.create, then
    # agent.launch, before anything is made. No hooks = nothing runs.
    from backend.web.core import user_guards as _user_guards

    guard_refusal, guard_warnings = await _user_guards.refuse_create(
        title=title,
        repo=repo_path,
        agent=program,
        prompt=prompt,
        launch_args=launch_args,
        source=kind or ("agent" if spawned else "person"),
    )
    if guard_refusal is not None:
        return guard_refusal

    # --- Sessions based off a user-chosen local repo --------------------------
    # Without this, plain sessions would default to the server's own cwd (the
    # mindflock repo). The session still uses CS's isolated-worktree model — the
    # worktree is created off the picked repo's HEAD on a fresh branch. A
    # provisioned session with a chosen repo runs the SAME provisioning
    # (setup commands / cache env) against that repo (universal flow).
    plain_path = "."
    provision_repo = ""
    in_place = False
    git_enabled = True
    if general:
        # No repo, no git: the engine makes the session's own folder under
        # ~/.mindflock/general at Start (backend.session.general). The root
        # stands in until then.
        from backend.session import general as _general_mod

        plain_path = _general_mod.GeneralRoot()
        git_enabled = False
        in_place = True
    elif repo_path or not is_provisioned:
        in_place = (
            bool(payload.get("in_place", False)) and not is_provisioned and not split
        )
        # Combinable with in_place, deliberately: "git init this folder, then work
        # directly in it" is the natural way to start a brand-new project, and
        # suppressing the init for in-place sessions silently dropped the tick and
        # handed the user a git-less session in the folder they had just asked to
        # make a repo of. _prepare_plain_repo inits + makes the initial commit, so
        # the in-place session comes up on a real branch with git features on.
        # The pair that genuinely cannot coexist is in_place and provisioning
        # (a separate worktree/clone), which the line above already enforces.
        init_repo = bool(payload.get("init_repo", False))
        # A folder that doesn't exist is made only when the request says so
        # (the New dialog's explicit "Create this folder"): a typo must not
        # become a new repo, a running agent and the next Recent folder.
        # (Passed only when set, so the two-argument call stays the default.)
        create_kw = (
            {"create_folder": True} if payload.get("create_folder") is True else {}
        )
        try:
            plain_path, git_enabled = await asyncio.to_thread(
                srv._prepare_plain_repo, repo_path, init_repo, **create_kw
            )
        except _plain_repo.NoFolderError as err:
            return JSONResponse(
                {
                    "error": str(err),
                    "detail": str(err),
                    "reason": "no_folder",
                    "path": err.path,
                },
                status_code=400,
            )
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=400)
        if not peer_share:
            refused = _peer_guard.path_refusal(plain_path)
            if refused is not None:
                return refused
        # A non-git folder has no HEAD to fork a worktree from and can't be
        # provisioned — run it in-place, with git features simply disabled.
        if not git_enabled:
            if is_provisioned:
                return JSONResponse(
                    {
                        "error": "provisioning needs a git repo — pick a git repo, or "
                        "tick 'Create a git repo in this folder' in Advanced"
                    },
                    status_code=400,
                )
            if split:
                return JSONResponse(
                    {
                        "error": "Split across workers needs a git repo — workers "
                        "fork from its commits; pick a git repo, or tick 'Create "
                        "a git repo in this folder' in Advanced"
                    },
                    status_code=400,
                )
            in_place = True
        if is_provisioned:
            provision_repo = plain_path
    if (
        payload.get("from_main") is True
        and git_enabled
        and not (in_place or is_provisioned)
        and not (base_ref or base_branch or continue_branch)
    ):
        # A person's new session starts from the project's main branch, not
        # from whatever branch its folder happens to have open.
        base_ref, base_branch = await asyncio.to_thread(
            _repo_branches.start_point, plain_path
        )
    shared_remote = ""
    if continue_branch:
        # Work ON the pushed branch: validated (and the local branch readied)
        # now, so a bad pick is a 400/409 here rather than a create_failed.
        if in_place:
            return JSONResponse(
                {
                    "error": "continue_branch is only supported for plain worktree "
                    "sessions (not in-place)"
                },
                status_code=400,
            )
        status, shared_remote, err = await asyncio.to_thread(
            _shared_branch.prepare_continue,
            plain_path,
            base_ref or "origin/" + continue_branch,
            continue_branch,
        )
        if status:
            return JSONResponse({"error": err}, status_code=status)
        # The engine's existing-branch path takes it from here: no fork point.
        base_ref = base_branch = ""
    if base_ref or base_branch:
        # An in-place session runs ON the folder's checkout — there is no new
        # branch to cut from anywhere.
        if in_place:
            return JSONResponse(
                {
                    "error": "base_ref is only supported for plain worktree sessions "
                    "(not in-place)"
                },
                status_code=400,
            )
        err = await asyncio.to_thread(
            srv._lineage.base_ref_error, plain_path, base_ref, base_branch
        )
        if err:
            return JSONResponse({"error": err}, status_code=400)
        # The engine refuses to cut a base_ref branch whose name is taken (a
        # closed or paused namesake keeps its branch) — say so NOW, as a 409,
        # rather than 202 and an asynchronous create_failed nobody reads.
        if base_ref:
            err = await asyncio.to_thread(
                srv._lineage.branch_taken_error,
                plain_path,
                srv._session_branch_name(title),
            )
            # A name WE derived from the task is ours to renumber: a closed
            # namesake's branch is no reason to refuse a request that typed
            # no name at all.
            n = 2
            while err and auto_title and title_base and n < 10:
                cand = free_title("%s-%d" % (title_base, n))
                n += 1
                err = await asyncio.to_thread(
                    srv._lineage.branch_taken_error,
                    plain_path,
                    srv._session_branch_name(cand),
                )
                if not err:
                    title = cand
            if err:
                return JSONResponse({"error": err}, status_code=409)
    # The provisioned twin: a closed session keeps its worktree (holding the
    # deterministic branch) or its clone (at a deterministic path) — say so as
    # a 409 now, not a create_failed later or a silently adopted old clone.
    if is_provisioned and new_branch:
        err = await asyncio.to_thread(
            srv.provisioning.provisioned_branch_taken_error,
            workspace_strategy,
            new_branch,
            provision_repo,
        )
        if err:
            return JSONResponse({"error": err}, status_code=409)

    # Shared files codes in the first prompt (a picture from the top box or
    # New window): expanded here, as /send and the queue expand theirs — a
    # seeded prompt never passes either. Not for another person's
    # shared-folder session, nor a brief handed over from another computer
    # (its codes name that computer's items).
    if prompt and not peer_share and payload.get("handoff") is None:
        prompt = await asyncio.to_thread(_first_prompt_codes, prompt)

    # Red zones + plan-first: the launch prompt names the repo's zones and, when
    # the New Session "Plan first" box was ticked, asks for a file plan before
    # any edit. Keyed off the folder the session is cut from — its repo
    # identity is the future worktree's (same origin).
    if split:
        # First, so the task stays the prompt's first line (the pane pins it)
        # and the zone / plan-first notes follow the split instructions.
        try:
            prompt = srv._playbooks.decorate_prompt(
                "split", prompt, {"provider": srv.providers.resolve(program).name}
            )
        except srv._playbooks.PlaybookError as perr:
            return JSONResponse({"error": str(perr)}, status_code=400)
    if prompt and general:
        prompt += await asyncio.to_thread(agent_cli_note, program, prompt)
    elif prompt and not peer_share:

        def _decorate(p=prompt, local=bool(repo_path or not is_provisioned)):
            dirs = [plain_path] if local else srv._repo_url_workdirs("")
            return srv._red_zone_prompt(
                p, program, dirs, bool(payload.get("plan_first"))
            )

        prompt = await asyncio.to_thread(_decorate)
        prompt += await asyncio.to_thread(agent_cli_note, program, prompt)

    # O2: prepare the worktree (repo-committed .mindflock.toml [workspace] +
    # the user's repository.worktree_setup + the automatic recipe: pin files,
    # dependencies). Plain worktree sessions only — provisioned workspaces run
    # their own setup, and in-place sessions share the repo dir (deps already
    # there). When dependencies will be made ready in the background (and
    # nothing declared holds the prompt), the first prompt says so.
    setup_cfg = None
    if git_enabled and not is_provisioned and not in_place and not peer_share:

        def _setup_plan():
            cfg = srv._wt_setup.load_setup_config(plain_path)
            return cfg, srv._wt_setup.dependency_plan(plain_path, cfg)

        setup_cfg, _dep_steps = await asyncio.to_thread(_setup_plan)
        if prompt and not setup_cfg.holds_prompts:
            prompt += srv._wt_setup.prompt_note(_dep_steps)
    # A session moved here from another device keeps its identity
    # (remote.carried_identity); any other create is a new one.
    from backend.web.core import remote as _remote_id

    placed = _PLACED_FROM.get()
    lineage_id, moved = _remote_id.carried_identity(
        payload, dict(placed, **(_PLACED_WHY.get() or {})) if placed else None
    )
    inst = srv.session.NewInstance(
        srv.session.InstanceOptions(
            title=title,
            path=plain_path,
            program=program,
            branch=continue_branch,
            provisioned=is_provisioned,
            workspace_strategy=workspace_strategy,
            provision_repo=provision_repo,
            new_branch=new_branch,
            prompt=prompt,
            launch_args=launch_args,
            in_place=in_place,
            profile_id=profile_id,
            profile_model=profile_model,
            base_ref=base_ref,
            base_branch=base_branch,
            parent=parent,
            spawned=spawned,
            playbook="split" if split else "",
            peer_share=peer_share,
            carry_ref=carry_ref if base_ref else "",
            general=general,
            lineage_id=lineage_id,
            moved=moved,
        )
    )
    # O4: every session gets a deterministic dev-server port block, injected
    # into the agent's tmux env at launch (PORT / MINDFLOCK_PORT_BASE). Not a
    # shared-folder one: nothing of the host env rides into its sandbox. Off
    # the event loop: it reads and rewrites (fsyncs) the ports file.
    inst.ExtraEnv = (
        {} if peer_share else await asyncio.to_thread(srv._ports.env_for, title)
    )

    if setup_cfg is not None:
        # Prepared between worktree creation and the agent's launch (inside
        # Start): the pin files are there before the agent can look.
        def _prepare(wt: str, _cfg=setup_cfg) -> None:
            srv._wt_setup.start_setup(title, plain_path, wt, _cfg)

        inst.OnWorktreeReady = _prepare
    # Start does the heavy lifting (git worktree/clone + provisioning + tmux),
    # which can take minutes on the first worktree run (one-time base clone +
    # uv sync). Register the instance as "loading" and run Start in the
    # background so the create request returns immediately and the session shows
    # as provisioning in the grid instead of freezing the dialog on "Creating…".
    inst.SetStatus(srv.Loading)
    # THE TITLE IS CLAIMED UNDER THE LOCK, AND RE-CHECKED THERE. The 409 above
    # is a read with no claim, and everything between it and here can await —
    # `_prepare_plain_repo` alone is a whole thread hop — so two creates for one
    # title (two tabs, a stale row, the same Run pressed twice) both passed the
    # gate and the second overwrote the first's record. Nothing then owned the
    # first session: its tmux and its worktree carried on, invisible, and the
    # next attempt at that title died in Start with "tmux session already
    # exists". That is where the orphan verify sessions come from, and it is why
    # this re-check is not merely defensive.
    # Read before the lock: the launch gate's own lock is taken around its
    # change callback, which may want the registry lock.
    waiting_now = _waiting_names() if auto_title and title_base else None
    if payload.get("handoff") is not None:
        # What an interrupted move left under this name goes before this copy
        # takes it: after that, the left-over is no longer looked for.
        from backend.web.core import placement_handoff as _handoff

        await asyncio.to_thread(_handoff.settle_left_over)
    with srv.ENGINE.lock:
        if title in srv.ENGINE.instances:
            # A NAME WE INVENTED IS OURS TO RE-INVENT. The numbering above ran
            # before the thread hop, so two quick launches inside that window
            # both derived "untitled" and the second would have been refused —
            # a hard error for a request in which the user typed nothing at all.
            # Provisioned sessions are excluded because their BRANCH is derived
            # from the title too, and re-naming here would leave the two saying
            # different things.
            if auto_title and not is_provisioned:
                title = (
                    free_title(title_base, waiting=waiting_now)
                    if title_base
                    else srv._free_untitled()
                )
                inst.Title = title
            else:
                return JSONResponse(_name_taken(title), status_code=409)
        # Lineage, re-checked where it counts: the parent may have gone while
        # the repo was prepared, and the spawn caps only hold if the count and
        # the claim happen under one lock (two concurrent spawns must not both
        # squeeze under the last slot).
        if parent and parent not in srv.ENGINE.instances:
            return JSONResponse(
                {"error": "unknown parent session: %s" % parent}, status_code=400
            )
        limit_err = srv._lineage.spawn_limit_error(
            srv.ENGINE.instances, parent, spawned
        )
        if limit_err:
            return JSONResponse({"error": limit_err}, status_code=409)
        srv.ENGINE.instances[title] = inst
    # A placed create (a request id from another device of yours) made its
    # session under this title: the receipt answers "started" by it, never by
    # the name it asked for (core.spawn_intent.place_made).
    _spawn_intent.place_made(title)
    # Under the claimed title (an untitled quick-launch was renumbered above).
    # A reused title starts unhidden: delete drops the entry, and setting ""
    # here is a no-op, so an ordinary session never inherits a dead run's flag.
    _hidden_sessions.set_hidden_by(title, hidden_by)
    # Quiet (core.quiet_sessions): an agent check kept out of the grid and the
    # rail. A reused title starts loud: the close/delete path drops the mark.
    if quiet:
        _quiet_sessions.mark(title, quiet)
    # Who it's for (core.person_sessions) — also resets a reused title.
    _person_sessions.set_person(title, "" if peer_share else _creator(person))
    # Working on someone's pushed branch (core.shared_branch) — also resets a
    # reused title.
    _shared_branch.set_shared(title, shared_remote, continue_branch)
    # A session handed over from another device (core.placement_handoff),
    # armed once its title is claimed (it may have been renumbered): its
    # uncommitted work arrives as a patch, laid over the worktree before the
    # agent starts, the result hashed for the sender to compare — and its
    # input HELD (core.input_hold) until the sender, having closed its own
    # copy, releases it. Nothing typed into it, its brief included.
    if payload.get("handoff") is not None:
        from backend.web.core import placement_handoff as _handoff

        herr = await asyncio.to_thread(
            _handoff.arm_receive,
            inst,
            title,
            payload.get("handoff"),
            in_place=bool(in_place),
            repo_path=plain_path,
            sender=str((_PLACED_FROM.get() or {}).get("device") or ""),
            sender_verified=bool((_PLACED_FROM.get() or {}).get("verified")),
        )
        if herr:
            with srv.ENGINE.lock:
                if srv.ENGINE.instances.get(title) is inst:
                    srv.ENGINE.instances.pop(title, None)
            return JSONResponse({"error": herr, "code": "handoff"}, status_code=400)

    # An ordered worker (it runs after another, is fenced, or waits for a free
    # slot) is created now but its task is parked until its turn.
    order = None
    if parent or payload.get("fence"):
        # It parks the task itself (queue off + held) before registering the
        # worker, so the order loop never sees a held worker without it.
        order, order_err = srv._worker_order_driver.on_create(
            parent, title, inst, payload, order_files, prompt
        )
        if order_err:
            with srv.ENGINE.lock:
                if srv.ENGINE.instances.get(title) is inst:
                    srv.ENGINE.instances.pop(title, None)
            return JSONResponse({"error": order_err}, status_code=400)
    # How the initial prompt reaches the agent: seeded at launch (the CLI takes
    # a prompt argument, or the provisioned launcher types it in), or held in
    # the prompt queue and typed once the agent is idle. A plain session on a
    # CLI with no prompt argument (a custom script, aider, goose, …) has no
    # launch-time seed at all — without the queue its task silently vanished.
    prompt_delivery = "seeded" if prompt else "none"
    # A held worker's agent starts only when its turn comes: its session is
    # made now (worktree, branch, fence, queued task) but no agent CLI runs —
    # no tmux, no memory — until the order releases it (through the launch
    # gate, core.worker_order_driver.start_on_turn). Workers of an
    # orchestrator only: a person's fenced session waits a moment for its
    # fence and is never queued behind other launches.
    deferred = False
    if prompt and order and order.get("held"):
        inst.Prompt = ""  # parked in its queue by on_create
        prompt_delivery = "held"
        # Never a copy handed over from another device: its sender waits for
        # its agent to launch (the proof), and a moved session's turn in its
        # worker order was over before it moved.
        if parent and payload.get("handoff") is None:
            deferred = srv._worker_order_driver.defer_agent(inst)
            if deferred:
                order["agent_deferred"] = True
    # A session handed over from another device: its agent launches (so the
    # sender can see it is up) but its brief is NEVER seeded — it waits in
    # its queue, PARKED (held, drain off: a restart of this device that
    # outlives the input hold still starts nothing), and only the sender's
    # release for this move unparks it (core.placement_handoff.release): two
    # agents never work on one branch at once. Already parked ("held" by its
    # worker order): it is in the queue, not seeded; the order unparks it.
    if payload.get("handoff") is not None and prompt:
        from backend.web.core import placement_handoff as _handoff

        try:
            if prompt_delivery == "held":
                _handoff.note_brief(title, prompt, order_held=True)
            else:
                inst.Prompt = ""
                srv._prompt_queue.set_flags(title, held=True, enabled=False)
                # The moved session's first line: it carries the conversation.
                srv._prompt_queue.enqueue(title, prompt, carries=True)
                _handoff.note_brief(title, prompt)
                prompt_delivery = "held_for_handoff"
        except Exception as err:  # noqa: BLE001 — refuse rather than seed it
            with srv.ENGINE.lock:
                if srv.ENGINE.instances.get(title) is inst:
                    srv.ENGINE.instances.pop(title, None)
            _handoff.forget_received(title)
            return JSONResponse(
                {
                    "error": "could not hold the handoff's brief: %s" % err,
                    "code": "handoff",
                },
                status_code=409,
            )
    hold_prompt = (
        bool(prompt)
        and prompt_delivery not in ("held", "held_for_handoff")
        and (
            (setup_cfg is not None and setup_cfg.holds_prompts)
            or (not is_provisioned and not srv._provider_seeds_prompt(program))
            # A sandboxed launch can't read the seed file (it lives outside
            # the sandbox): a shared session's prompt is always typed in.
            or bool(peer_share)
        )
    )
    if hold_prompt:
        # Hold the initial prompt until setup succeeds: deliver it via the
        # prompt queue (drained only once setup is ok + the agent is idle)
        # instead of seeding the agent CLI directly. A failed setup keeps
        # the prompt visible in the queue rather than losing it.
        #
        # AFTER the claim above, not before: a create that loses the race must
        # not leave its prompt in the winner's queue, which is a real prompt
        # sent to a real agent by a request that answered 409.
        try:
            inst.Prompt = ""
            # The first task prompt: what a later line builds on.
            srv._prompt_queue.enqueue(title, prompt, carries=True)
            # held=False: a namesake's stale "held" must not park this one.
            srv._prompt_queue.set_flags(title, enabled=True, held=False)
            prompt_delivery = "queued"
        except Exception as err:  # noqa: BLE001
            # A FULL OR UNWRITABLE QUEUE MUST NOT COST THE SESSION. Both calls
            # can raise (`prompt_queue._save` re-raises, and `enqueue` refuses a
            # full queue), and this is the one window where an exception is
            # unrecoverable: the title is claimed and `_bg_start` has not been
            # scheduled yet, so the session would sit in the list as Loading for
            # ever. A launch that CARRIES a prompt (a provisioned launcher's
            # seeder, a CLI with a prompt argument) seeds it the ordinary way:
            # it loses the "hold it until setup succeeds" guarantee, a smaller
            # loss than the session. A plain launch of a CLI with no prompt
            # argument carries none: there the prompt is KEPT (core.
            # send_outcome.keep) — shown on the row and in Needs you — and
            # the drain puts it in the queue as soon as the queue takes it.
            carries = (is_provisioned or srv._provider_seeds_prompt(program)) and (
                not peer_share
            )
            if carries:
                inst.Prompt = prompt
                prompt_delivery = "seeded"
            else:
                inst.Prompt = ""
                srv._send_outcome.keep(
                    title,
                    prompt,
                    srv._send_outcome.VIA_FIRST_PROMPT,
                    srv._send_outcome.WHY_NOT_QUEUED,
                )
                prompt_delivery = "kept"
            if srv.log.ErrorLog is not None:
                srv.log.ErrorLog.Printf(
                    "queueing the initial prompt for %s failed (%v) — %s",
                    title,
                    err,
                    (
                        "seeding it at launch instead"
                        if carries
                        else "kept on its row; the queue is retried every pass"
                    ),
                )
    # What this session was asked to do, for its spawn record in the parent's
    # Thread — the queue path above clears inst.Prompt.
    srv._thread.note_seed(title, srv._created_epoch(inst), prompt)
    srv._mark_onboarded()  # the checklist's "Pick a repo" step: done on the first-ever session

    def _remember_folder() -> None:
        # Remember the folder this session chose so the NEXT New Session dialog
        # opens on it and the repo suggestions rank it first — the second
        # session in a repo should not be another walk down the folder tree.
        # "." is the server's own cwd (a provisioned session with no chosen
        # repo), which the user never picked, so it isn't worth remembering.
        # Only once the session has actually STARTED: a create that dies in
        # the background must not become the next Recent folder.
        # Nor the copy of a session that moved here (it lives in the inbox).
        if plain_path and plain_path != "." and not peer_share and not general:
            try:
                from backend.config import settings as _settings
                from backend.web.core import inbox as _inbox

                inbox = os.path.realpath(_inbox.root()) + os.sep
                if os.path.realpath(plain_path).startswith(inbox):
                    return

                _settings.update_settings(general={"last_repo_path": plain_path})
            except Exception:  # noqa: BLE001 — a convenience hint never fails a create
                pass

    async def _bg_start() -> None:
        try:
            await asyncio.to_thread(inst.Start, True)
            if deferred:
                # Its agent never ran: nothing revives it, and a person's early
                # Start begins a fresh conversation (see mark_never_ran).
                srv._worker_order_driver.mark_never_ran(title, inst)
            # It is up: publish its row and say so now (``session.status_changed``
            # loading -> running), so the page attaches the terminal when the
            # start finishes and not at the next tick, up to four seconds on.
            await asyncio.to_thread(srv._republish_session, title)
            await asyncio.to_thread(srv.ENGINE.save)
            await asyncio.to_thread(_remember_folder)
        except Exception as err:  # noqa: BLE001
            # Told below: its receipt stays "started", nothing retries it.
            await asyncio.to_thread(
                _spawn_intent.place_saved, (), _spawn_intent.place_now()
            )
            if srv.log.ErrorLog is not None:
                srv.log.ErrorLog.Printf("failed to create instance %s: %v", title, err)
            if payload.get("handoff") is not None:
                # The computer that sent it is waiting to hear: say why.
                from backend.web.core import placement_handoff as _handoff

                _handoff.note_start_failed(payload.get("handoff"), str(err))
            # ONLY OUR OWN RECORD, and only OUR failure to report — see
            # :func:`_drop_failed_start`. A title that now belongs to a live
            # session must not be popped (that is how an orphan is minted) and
            # must not be reported (stamping "the verify session couldn't start"
            # on a plan whose agent is working is worse than saying nothing).
            # A title nobody owns is still ours to report: the session was
            # deleted while it provisioned, and the checklist waiting on it has
            # to hear that rather than sit in ``running`` until prune.
            if not srv._drop_failed_start(title, inst):
                return
            # ...and if a CHECKLIST was waiting on this session, tell the
            # checklist. `POST /run` answered 202 long before this point and
            # stamped the plan `running`, so without this the row goes on saying
            # an agent is checking something for the thirty seconds until
            # `prune` releases it — and then reverts with the reason recorded
            # nowhere. See `test_plans.fail_run`.
            try:
                pid = srv._test_plans.find_by_run_session(title)
                if pid:
                    srv._test_plans.fail_run(pid, title, str(err))
            except Exception:  # noqa: BLE001 — never mask the create failure
                pass
            # Surface the failure to watchers (UI toast, `mindflock events`,
            # the CLI's create poll) — a session silently vanishing from the
            # list is the worst failure mode.
            if drained or spawned:
                # It waited in the launch gate's queue, or an agent spawned it
                # (let through at once): its row stays as a failure (with the
                # task to retry), wait_for_session reads failed_to_start, and
                # its parent is told. Before, an agent's spawn admitted at once
                # only dropped its row — a worker of a batch whose worktree
                # add failed simply vanished.
                note_start_failed(
                    title,
                    str(err),
                    parent=parent,
                    kind=kind or "spawn",
                    prompt=str(payload.get("prompt") or ""),
                    spawned=spawned if spawned else None,
                    request={
                        "payload": dict(payload, title=title),
                        "person": person,
                        "kind": kind or "spawn",
                    },
                )
                return
            srv._note_create_failure(title, str(err))
            srv._events.BUS.emit(
                "session.create_failed", session=title, data={"error": str(err)}
            )

    # Tracked in _BG_TASKS so lifespan teardown cancels it (an untracked task
    # can also be GC'd mid-flight).
    # Counted as warming from now (core.launch_gate), before its tmux exists —
    # unless its agent waits for its turn (it is counted when that comes).
    if not deferred:
        _launch_gate.note_start(title)
    srv._register_task(_bg_start())
    # Seed the *_changed diff snapshot with the initial state so the first real
    # transition (loading->running etc.) emits instead of being swallowed (F6).
    srv._seed_event_snapshot(title)
    created_data = {
        "program": program,
        "provisioned": is_provisioned,
    }
    if parent:
        created_data["parent"] = parent
    if spawned:
        created_data["spawned"] = True
    if branched_from:
        created_data["branched_from"] = branched_from
    if quiet:
        # A client's optimistic row must not flash in the grid / rail.
        created_data["quiet"] = True
    srv._events.BUS.emit(
        "session.created",
        session=title,
        new="loading",
        data=created_data,
    )
    # Projects: join the project it was started from, its parent's, or the
    # one its typed prompt fits (core.projects; one stat while there is none).
    joined = _projects.on_session_created(
        str(getattr(inst, "lineage_id", "") or ""),
        prompt=str(payload.get("prompt") or ""),
        parent=parent or "",
        project=str(payload.get("project_id") or ""),
    )
    body = srv._instance_json(inst)
    # The project it joined (started from one, its parent's, or the one its
    # prompt fits), or null: every start says which.
    body["project_id"] = joined
    body["prompt_delivery"] = prompt_delivery
    if isinstance(payload.get("place_guess"), dict):
        body["place_guess"] = payload["place_guess"]
    if order:
        body["order"] = order
    if guard_warnings:
        body["guard"] = {"allowed": True, "warnings": guard_warnings}
    # An account with no route for this agent runs the session on the CLI's own
    # login. The New dialog says so at selection time; API and CLI callers had
    # no way to hear it at all, and a session quietly launching as the wrong
    # identity is the one outcome this feature cannot be silent about.
    try:
        from backend.providers import auth_profiles

        note = auth_profiles.unsupported_note(program or "", profile_id)
        if note:
            body["note"] = note
    except Exception:  # noqa: BLE001 — the note is enrichment only
        pass
    return JSONResponse(body, status_code=202)


# --------------------------------------------------------------------------- #
# The checks a create answers before anything is claimed — shared by create()
# itself and create_gated(), so a create about to WAIT hears them at once
# --------------------------------------------------------------------------- #
async def _check_request(
    payload: dict, program: str, peer_share: str
) -> Tuple[Optional[JSONResponse], dict]:
    """The request-level checks of :func:`create`, in its order: peer links,
    launch flags, auth profile, lineage (``spawned``, ``parent``),
    ``hidden_by``, the fence, the parent's budget. → ``(refusal, req)``;
    ``req`` = ``{launch_args, profile_id, profile_model, parent, spawned,
    hidden_by, fence}`` when there is no refusal. No side effects."""
    srv = _server()
    # --- Peer links -------------------------------------------------------------
    # ``peer_share`` is a keyword only the peer service passes (never a payload
    # key): it creates THAT share's sandboxed session, in place, on exactly its
    # folder. Every other create is refused a folder under the peer root —
    # checked on the RESOLVED path (symlinks, "..") before anything touches it.
    from backend.web.core import peer_guard as _peer_guard

    if peer_share:
        err = _peer_share_payload_error(payload, peer_share, program)
        if err:
            return JSONResponse({"error": err}, status_code=400), {}
    else:
        raw_repo = str(payload.get("repo_path", "") or "")
        refused = _peer_guard.path_refusal(os.path.expanduser(raw_repo))
        if refused is not None:
            return refused, {}
        parent_title = str(payload.get("parent", "") or "").strip()
        if parent_title and _peer_guard.is_peer_session(
            srv.ENGINE.instances.get(parent_title)
        ):
            return (
                JSONResponse(
                    {"error": "a shared-folder (peer) session can't spawn sessions"},
                    status_code=409,
                ),
                {},
            )
    # Per-session launch flags (e.g. --dangerously-skip-permissions for just
    # this session), appended after the provider's own saved defaults every time
    # this session's agent (re)starts. The New dialog pre-fills this field with
    # the global default and always sends the key, so what arrives IS the
    # session's flags — a default the user toggled off is honored, not
    # re-applied. When the key is ABSENT (other creators / API callers), we pass
    # None so the session inherits the global default (Settings → Coding CLI).
    # Validated with the same rules as provider-level saved args so a malformed
    # payload never reaches the shell command builder.
    if "launch_args" in payload:
        try:
            launch_args = srv.provider_config.validate_launch_args(
                payload.get("launch_args") or []
            )
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=400), {}
    elif "extra_launch_args" in payload:
        # ADDITIVE flags (the MCP's spawn_session): the user's configured
        # defaults for this CLI stay, these are appended — an orchestrator
        # adding "--model x" must not strip a worker's skip-permissions.
        try:
            extra = srv.provider_config.validate_launch_args(
                payload.get("extra_launch_args") or []
            )
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=400), {}
        launch_args = srv._instance.merge_launch_args(
            srv._instance.provider_default_launch_args(program), extra
        )
    else:
        launch_args = None  # not specified -> inherit the global default

    # Auth profile pin. Rejecting an unknown id HERE beats a session that
    # launches half-authenticated and only fails when the CLI does.
    profile_id = str(payload.get("profile_id", "") or "").strip()
    err = srv._profile_id_error(profile_id)
    if err:
        return JSONResponse({"error": err}, status_code=400), {}
    profile_model = str(payload.get("profile_model", "") or "").strip()
    err = srv._profile_model_error(profile_model)
    if err:
        return JSONResponse({"error": err}, status_code=400), {}

    # Lineage. ``parent`` names the live session this one works for (an
    # orchestrator spawning a worker); ``spawned`` marks an agent-made session
    # and is only ever set here. Both are checked again under the registry lock
    # in create(), with the spawn limits, at the moment the title is claimed.
    parent = str(payload.get("parent", "") or "").strip()
    spawned = payload.get("spawned", False)
    if spawned is None:
        spawned = False
    if not isinstance(spawned, bool):
        # Strict on purpose: "spawned" unlocks agent-driven deletion, so a
        # string "false" must not read as True.
        return (
            JSONResponse({"error": "spawned must be a boolean"}, status_code=400),
            {},
        )
    if parent and parent not in srv.ENGINE.instances:
        return (
            JSONResponse(
                {"error": "unknown parent session: %s" % parent}, status_code=400
            ),
            {},
        )
    # ``hidden_by``: the feature that owns this session and keeps it off the
    # rail (core.hidden_sessions). Validated here, recorded once the title is
    # claimed. The TITLE is never the signal — ``verify-anything`` is a fine
    # name for a person's own session and it stays listed.
    hidden_by = payload.get("hidden_by") or ""
    hidden_err = _hidden_sessions.validate(hidden_by)
    if hidden_err:
        return JSONResponse({"error": hidden_err}, status_code=400), {}
    # ``quiet``: an agent check kept out of the grid and the rail
    # (core.quiet_sessions). Validated here, marked once the title is claimed.
    quiet = payload.get("quiet") or ""
    quiet_err = _quiet_sessions.validate(quiet)
    if quiet_err:
        return JSONResponse({"error": quiet_err}, status_code=400), {}
    # Worker order + fences (see core.worker_order): checked before anything
    # is claimed, so a bad fence costs nothing.
    fence = None
    if payload.get("fence") or payload.get("after"):
        fence, fence_problems = srv._worker_order_driver.fence_from(payload)
        if fence_problems:
            return (
                JSONResponse({"error": "; ".join(fence_problems)}, status_code=400),
                {},
            )
    if parent and await asyncio.to_thread(srv._budget_locked, parent):
        return (
            JSONResponse(
                {
                    "error": "parent session %s is over budget — raise its budget "
                    "before it spawns more sessions" % parent,
                    "budget_locked": True,
                },
                status_code=409,
            ),
            {},
        )
    return None, {
        "launch_args": launch_args,
        "profile_id": profile_id,
        "profile_model": profile_model,
        "parent": parent,
        "spawned": spawned,
        "hidden_by": hidden_by,
        "quiet": quiet,
        "fence": fence,
    }


#: The first prompt's pointer for a session whose CLI the MindFlock MCP is not
#: attached to: its agent reaches the same tools from its shell
#: (``mindflock agent``, :mod:`backend.mcp.agent_cli`).
AGENT_CLI_NOTE = (
    "\n\nMindFlock: your CLI has no MindFlock tools built in; run `mindflock "
    "guide` in your shell to message, spawn or report with `mindflock agent`."
)


async def resolve_place(payload: dict, peer_share: str = "") -> Optional[dict]:
    """Fill in WHERE a create runs when it asked MindFlock to guess
    (``guess_place: true``, no ``repo_path``, not ``general``, not
    provisioned): :func:`backend.web.core.repo_guess.guess_now` on its
    prompt, written back INTO ``payload`` — ``repo_path`` for a repo,
    ``general: true`` for General — with the guess itself under
    ``place_guess`` (echoed in the 202 body). Idempotent: ``guess_place`` is
    dropped once answered, so the launch gate's queue and the create it
    releases see the same place. Returns the guess, or None."""
    if not payload.pop("guess_place", False) or peer_share:
        return None
    if (
        payload.get("general") is True
        or str(payload.get("repo_path") or "").strip()
        or payload.get("provisioned")
    ):
        return None
    from backend.web.core import repo_guess as _repo_guess

    try:
        guess = await asyncio.to_thread(
            _repo_guess.guess_now, str(payload.get("prompt") or "")
        )
    except Exception:  # noqa: BLE001 — no guess: General is the safe place
        guess = {
            "kind": "general",
            "path": "",
            "name": "General",
            "why": "no guess could be made",
            "confident": False,
        }
    if guess.get("kind") == "repo" and guess.get("path"):
        payload["repo_path"] = guess["path"]
    else:
        payload["general"] = True
    payload["place_guess"] = {
        k: guess.get(k) for k in ("kind", "path", "name", "why", "confident")
    }
    return guess


def _general_refusal(payload: dict) -> Optional[JSONResponse]:
    """Why a General create is malformed (None = fine): it has no repo, so
    nothing that needs one — provisioning, a playbook (workers fork from
    commits), a fork point, a fence (zones are repo paths)."""
    for key in (
        "provisioned",
        "playbook",
        "base_ref",
        "base_branch",
        "continue_branch",
        "fence",
    ):
        if payload.get(key):
            return JSONResponse(
                {
                    "error": "%s needs a repository — a General session has none" % key,
                    "code": "general",
                },
                status_code=400,
            )
    return None


def agent_cli_note(program: str, prompt: str) -> str:
    """:data:`AGENT_CLI_NOTE` when the agent tools are on (Settings) and
    ``program`` is a known agent CLI the MCP is not attached to, else "".

    Never for a bare shell (its "prompt" is typed into bash, which would run
    the note's backticks) nor an unknown program (``generic``: maybe not an
    agent at all). Never twice: a prompt that already names ``mindflock
    agent`` (a spawned worker's report-back footer) gets nothing. Blocking
    (reads the settings file)."""
    if "mindflock agent" in prompt:
        return ""
    srv = _server()
    try:
        exe = os.path.basename((program or "").split()[0]).lower()
    except IndexError:
        return ""
    if exe in srv._BARE_SHELLS:
        return ""
    caps = srv._agent_mcp_caps()
    if not caps.get("enabled"):
        return ""
    try:
        name = srv.providers.resolve(program or "").name
    except Exception:  # noqa: BLE001 — an unknown CLI gets no pointer
        return ""
    if name in ("", "generic") or name in (caps.get("providers") or ()):
        return ""
    return AGENT_CLI_NOTE


def handoff_prompt_refusal(payload: dict) -> Optional[JSONResponse]:
    """A moved session's create (``handoff``) whose brief is over the first
    prompt limit (``session_handoff.FIRST_PROMPT_MAX_BYTES``, in bytes) →
    413 ``{code: "too_long"}``, first, before anything is prepared; else
    None. Never cut: the brief carries what waited for an asleep session
    whole, and the sender takes that off the original once the move is
    done. The sender measures the same text first and refuses the move."""
    if payload.get("handoff") is None:
        return None
    from backend.web.core import session_handoff as _handoff_conv

    why = _handoff_conv.too_long(payload.get("prompt"))
    if not why:
        return None
    return JSONResponse({"error": "not taken: " + why, "code": "too_long"}, 413)


def _check_shape(
    payload: dict, program: str, prompt: str, is_provisioned: bool
) -> Tuple[Optional[JSONResponse], dict]:
    """The mode checks of :func:`create`, in its order: the playbook, the fork
    point (``base_ref`` / ``base_branch`` / ``continue_branch``) against the
    mode, and what provisioned mode needs. → ``(refusal, shape)``; ``shape``
    = ``{split, base_ref, base_branch, continue_branch}`` (``base_branch``
    with a detached ``HEAD`` read as none: lineage.normalize_base_branch).
    No side effects, no git probes but ``git --version``."""
    srv = _server()
    # Split across workers: the agent fans the task out through its own
    # MindFlock tools, so it must GET them (attach on, a CLI that attaches)
    # and must have a task. Workers fork from its commits, so it runs in a
    # worktree of its own — never in place.
    playbook = payload.get("playbook")
    if playbook is not None and playbook != "":
        if playbook != "split":
            return (
                JSONResponse(
                    {"error": 'playbook must be "split" (got %r)' % (playbook,)},
                    status_code=400,
                ),
                {},
            )
        reason = srv._mcp_unattachable(program)
        if reason is not None:
            return (
                JSONResponse(
                    {
                        "error": "Split across workers needs the MindFlock tools: %s"
                        % reason
                    },
                    status_code=400,
                ),
                {},
            )
        if not str(prompt).strip():
            return (
                JSONResponse(
                    {
                        "error": "Split across workers needs a task: describe what to split"
                    },
                    status_code=400,
                ),
                {},
            )
    split = playbook == "split"
    base_ref = str(payload.get("base_ref", "") or "").strip()
    # A detached HEAD's "branch" is the literal HEAD: no branch at all, so the
    # session forks from base_ref and names no diff-base branch (a 400
    # "invalid base_branch: HEAD" lost every worker of a detached orchestrator).
    base_branch = _lineage.normalize_base_branch(
        base_ref, str(payload.get("base_branch", "") or "")
    )
    continue_branch = str(payload.get("continue_branch", "") or "").strip()
    if continue_branch and is_provisioned:
        return (
            JSONResponse(
                {
                    "error": "continue_branch is only supported for plain worktree "
                    "sessions (not provisioned)"
                },
                status_code=400,
            ),
            {},
        )
    if (base_ref or base_branch) and is_provisioned:
        return (
            JSONResponse(
                {
                    "error": "base_ref is only supported for plain worktree sessions "
                    "(not provisioned)"
                },
                status_code=400,
            ),
            {},
        )
    if is_provisioned:
        repo_path = str(payload.get("repo_path", "") or "")
        workspace_strategy = (payload.get("workspace_strategy") or "worktree").strip()
        # Provisioning is all git (base clone + worktree/clone per session).
        if not srv.git_available():
            return (
                JSONResponse(
                    {
                        "error": "provisioned mode needs git installed — install "
                        "git, or start a plain session (any folder works)"
                    },
                    status_code=400,
                ),
                {},
            )
        # Provisioning works for the configured [repository].url OR any local
        # repo the user picked (repo_path). Only the no-repo-chosen flow needs
        # the config to resolve.
        if not repo_path and not srv.provisioning.provisioning_available():
            return (
                JSONResponse(
                    {
                        "error": "provisioned mode needs a configured repository "
                        "(config.toml [repository].url) or a chosen local repo"
                    },
                    status_code=400,
                ),
                {},
            )
        if workspace_strategy not in ("worktree", "clone"):
            return (
                JSONResponse(
                    {"error": "workspace_strategy must be 'worktree' or 'clone'"},
                    status_code=400,
                ),
                {},
            )
    return None, {
        "split": split,
        "base_ref": base_ref,
        "base_branch": base_branch,
        "continue_branch": continue_branch,
    }


# Words that say nothing about a task, dropped from a name made from it.
_TITLE_FILLER = frozenset(
    "a an the to of in on at for and or with by from into please can could "
    "you we i my our your this that it is be some".split()
)
# Small words a name never ends on ("add-readme-section-about" reads as cut
# off): dropped from the end of a name made from a task, with the filler.
_TITLE_DANGLING = _TITLE_FILLER | frozenset(
    "about after before so if when then than as but not up via per vs also "
    "just only which who how why what more very while until without "
    "through over under".split()
)
#: Longest name made from a task (a branch is ``<prefix><name>``).
TITLE_FROM_PROMPT_MAX = 32
# A word of a task, a hyphenated one whole: "to-do" stays "to-do", never "do".
_TITLE_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# A shared file's code in a task (core.hub HANDLE_RE's shape, without a
# lookbehind so the phone's copy of this rule can be the same).
_TITLE_CODE = re.compile(
    r"(^|[^A-Za-z0-9_./:@-])(?:file|hub)(?:@[A-Za-z0-9-]{1,63})?"
    r":[A-Za-z0-9]{4,8}(?![A-Za-z0-9_])",
    re.I,
)


def title_from_prompt(prompt: str) -> str:
    """A session name made from its task: the first non-empty line's first
    few words, lowercased and hyphenated, filler dropped — "Add a README
    section about setup" → ``add-readme-section-about-setup``. A hyphenated
    word stays whole ("to-do"), and a name never ends on a small word
    ("about", "with"). "" when the task has no letters or digits. The New
    dialog and the phone page preview the same rule
    (``frontend/src/components/dialogs/newSession.ts``: titleFromPrompt;
    ``static/mobile.js``: titleFromPrompt)."""
    first = next((ln for ln in str(prompt or "").splitlines() if ln.strip()), "")
    # A pasted picture's code ("file:rmbw") is not a word of the task.
    first = _TITLE_CODE.sub(r"\1 ", first)
    words = _TITLE_WORD.findall(first.lower())
    kept = [w for w in words if w not in _TITLE_FILLER]
    filtered = bool(kept)
    kept = kept or words
    use: list = []
    for w in kept[:6]:
        if len("-".join(use + [w])) > TITLE_FROM_PROMPT_MAX:
            break
        use.append(w)
    while filtered and len(use) > 1 and use[-1] in _TITLE_DANGLING:
        use.pop()
    out = "-".join(use)
    if not out and kept:
        out = kept[0][:TITLE_FROM_PROMPT_MAX].strip("-")
    return out


def title_from_place(repo_path: str) -> str:
    """A session name made from WHERE it works when it has no task to be named
    from: the folder's own name, lowercased, non-word runs hyphenated —
    ``/home/me/Allure/sitecheck-bot7`` → ``sitecheck-bot7``. "" for no folder
    or one with no letters or digits in its name (the caller then falls back
    to ``untitled``). The New dialog previews the same rule
    (``newSession.ts``: titleFromFolder)."""
    # Split on both separators: a Windows path from the desktop app's folder
    # picker names its folder the same way.
    name = re.split(r"[\\/]", str(repo_path or "").rstrip("/\\"))[-1]
    words = re.findall(r"[a-z0-9]+", name.lower())
    return "-".join(words)[:TITLE_FROM_PROMPT_MAX].strip("-")


def free_title(base: str, *, waiting: Optional[set] = None) -> str:
    """``base``, or ``base-2``, ``base-3``… — the first name no session (live,
    renamed, or still WAITING to be created: :func:`_waiting_names`) has.
    :func:`server._free_untitled` for a name made from a task. ``waiting``:
    those names read beforehand (a caller holding the registry lock must not
    take the launch gate's)."""
    srv = _server()
    branches = srv._session_branches()
    if waiting is None:
        waiting = _waiting_names()
    title, n = base, 2
    while (
        title in srv.ENGINE.instances
        or title in waiting
        or srv._aliases.owner_of(title, branches)
        or _session_teardown.pending(title)
    ):
        title = "%s-%d" % (base, n)
        n += 1
    return title


#: Typed titles a gated create was let through for, until its create()
#: returns (title -> expiry): a second gated create of that name, which would
#: otherwise pass the checks while the first is still preparing its repo and
#: then wait for a name about to be taken, is refused at once.
_CLAIMING: Dict[str, float] = {}
_CLAIM_TTL_S = 300.0
_CLAIM_LOCK = threading.Lock()


def _claim(title: str) -> None:
    if title:
        with _CLAIM_LOCK:
            _CLAIMING[title] = time.time() + _CLAIM_TTL_S


def _unclaim(title: str) -> None:
    if title:
        with _CLAIM_LOCK:
            _CLAIMING.pop(title, None)


def _claiming() -> set:
    now = time.time()
    with _CLAIM_LOCK:
        for t in [t for t, exp in _CLAIMING.items() if exp <= now]:
            _CLAIMING.pop(t, None)
        return set(_CLAIMING)


def _waiting_names(*, claiming: bool = True) -> set:
    """Names taken by creates that are accepted but not sessions yet: the
    launch gate's queue, the starts in flight (core.pending — not a failed
    one's row, whose retry is welcome) and, with ``claiming``, the titles
    gated creates were just let through for. Never raises; takes the launch
    gate's lock (never call it holding the registry lock)."""
    names = set(_pending.snapshot())
    try:
        names |= {str(it.get("title") or "") for it in _launch_gate.items()}
    except Exception:  # noqa: BLE001
        pass
    if claiming:
        names |= _claiming()
    names.discard("")
    return names


def _creator(person: str) -> str:
    """``person``, else this device's own person id. Never raises."""
    if person:
        return person
    try:
        from backend.web.core import person as _person

        return _person.person_id()
    except Exception:  # noqa: BLE001
        return ""


def memory_refusal() -> Optional[dict]:
    """The 409 body refusing an agent-spawned create while memory is low, or
    None. It carries ``memory`` (the reading) so a caller can tell this apart
    from the other 409s and wait instead of giving up. Blocking (reads
    /proc) — call it off the event loop."""
    from backend import memory_pressure as _mem

    snap = _mem.snapshot()
    if snap.get("level") not in ("low", "critical"):
        return None
    return {
        "error": "%s — new agent-spawned sessions wait until it recovers; "
        "try again in a few minutes, or finish/close some sessions first"
        % _mem.describe(snap),
        "memory": snap,
    }


def _peer_share_payload_error(payload: dict, peer_share: str, program: str) -> str:
    """Why a shared-folder session create is malformed ("" = fine): it runs
    in place on exactly its share's folder, on a CLI with a sandbox profile,
    with no lineage, fence, playbook, fork point or provisioning."""
    import os

    from backend.peer import launch as _peer_launch
    from backend.peer import paths as _peer_paths

    try:
        work = _peer_paths.share_paths(peer_share)["work"]
    except ValueError:
        return "bad share id"
    repo = str(payload.get("repo_path", "") or "")
    if not repo or os.path.realpath(repo) != os.path.realpath(work):
        return "a shared-folder session runs in its share's folder"
    try:
        _peer_launch.provider_name(program)
    except _peer_launch.PeerLaunchError as err:
        return str(err)
    for key in (
        "parent",
        "spawned",
        "hidden_by",
        "quiet",
        "after",
        "fence",
        "playbook",
        "base_ref",
        "base_branch",
        "continue_branch",
        "provisioned",
        "init_repo",
        "story_id",
    ):
        if payload.get(key):
            return "%s is not allowed for a shared-folder session" % key
    if not payload.get("in_place"):
        return "a shared-folder session runs in place"
    return ""


async def create_result(
    payload: dict, *, peer_share: str = "", person: str = "", auto: str = ""
) -> Tuple[int, dict]:
    """:func:`create` as ``(status_code, body)`` for in-process callers: 202
    with the new row (plus ``prompt_delivery``), or 4xx with ``{"error"}``.

    ``auto`` (``"flight"``, ``"schedule"``, ``"spawn"``): an automatic start,
    so it asks the launch gate first (:func:`create_gated`). When it has to
    wait the answer is 202 ``{"title", "queued": true, "status": "queued:
    waiting for memory", ...}`` and the session is created later. Its title is
    listed as a pending row meanwhile, the way an intake start is.

    A payload with no ``from`` says where its start came from by ``auto``
    (:data:`_AUTO_FROM`: a route stop's session is ``route``, a timer's
    ``schedule``, an agent's ``agent``)."""
    if auto and not payload.get("from") and auto in _AUTO_FROM:
        payload = dict(payload, **{"from": _AUTO_FROM[auto]})
    if auto:
        held, key = await _create_gated(payload, person=person, kind=auto)
        if held is not None:
            return _json_result(held)
        title = str(payload.get("title") or "").strip()
        try:
            resp = await create(
                payload,
                peer_share=peer_share,
                person=person,
                gated=True,
                admitted=key,
            )
        finally:
            _unclaim(title)
        return _json_result(resp)
    resp = await create(payload, peer_share=peer_share, person=person, gated=False)
    return _json_result(resp)


def _json_result(resp: JSONResponse) -> Tuple[int, dict]:
    try:
        body = json.loads(resp.body)
    except Exception:  # noqa: BLE001 — every branch above answers JSON
        body = {}
    return resp.status_code, body if isinstance(body, dict) else {}


# --------------------------------------------------------------------------- #
# The launch gate's side of a create (core.launch_gate)
# --------------------------------------------------------------------------- #
#: The server's event loop, for a queued create (a coroutine) that the gate's
#: drainer thread starts later.
_LAUNCH_LOOP: dict = {"loop": None}

#: The kinds of create the gate may queue (and bring back after a restart).
QUEUED_CREATE_KINDS = ("spawn", "flight", "schedule")

#: How long a queued create's launch (in the drainer thread) waits for its
#: create() to answer on the server's loop.
QUEUED_CREATE_TIMEOUT_S = 600.0


def _tell_parent(parent: str, title: str, error: str) -> bool:
    """One line to the orchestrator whose worker could not start — "worker X
    could not start: <error>" — through its mailbox, as MindFlock's own note
    (typed in once it is idle, like any message). Names the workers held
    after it, which would otherwise wait for ever. True if posted; never
    raises (a note is never worth a second failure)."""
    if not parent:
        return False
    try:
        srv = _server()
        if parent not in srv.ENGINE.instances:
            return False
        from backend.web.core import mailbox as _mailbox

        text = "worker %s could not start: %s" % (title, error)
        held = srv._worker_order_driver.held_after(parent, title)
        if held:
            text += " (held after it, so still waiting: %s)" % ", ".join(held)
        _mailbox.post(parent, text[:1000], kind=_mailbox.NOTE_KIND)
        return True
    except Exception:  # noqa: BLE001
        return False


def note_start_failed(
    title: str,
    error: str,
    *,
    parent: str = "",
    kind: str = "spawn",
    prompt: str = "",
    spawned: Optional[bool] = None,
    request: Optional[dict] = None,
) -> dict:
    """A start that WAITED (the launch gate's queue) and then could not start,
    made visible on every channel instead of a row that just vanishes: its
    placeholder row stays with ``start_failed`` (core.pending: ``error``,
    ``at``, ``prompt_preview`` — the task's first characters, to retry it —
    and ``kind``) for ten minutes or until dismissed; the create-failure note
    (``GET /api/create_failures``); a ``session.create_failed`` event with
    ``{title, parent, error, kind}``; and one line to ``parent``'s mailbox.
    ``request`` (``{"payload", "person", "kind"}``): the request itself,
    held with the row (core.pending ``hold``) so its Needs you card can
    offer Try again (:func:`try_again`).

    → the ``start_failed`` record. Never raises."""
    error = str(error or "").strip() or "the session could not be started"
    meta: dict = {}
    if parent:
        meta["parent"] = parent
    if spawned is not None:
        meta["spawned"] = bool(spawned)
    rec = _pending.fail(title, error, kind=kind, prompt=prompt, **meta)
    if request:
        _pending.hold(title, dict(request, kind=request.get("kind") or kind))
    try:
        srv = _server()
        srv._note_create_failure(title, error)
        srv._events.BUS.emit(
            "session.create_failed",
            session=title,
            data={"title": title, "parent": parent, "error": error, "kind": kind},
        )
    except Exception:  # noqa: BLE001
        pass
    _tell_parent(parent, title, error)
    return rec


async def try_again(title: str) -> Tuple[int, dict]:
    """Its Needs you card's Try again: make a failed start again from the
    request held with its row (core.pending ``take``), exactly once — a
    second press finds nothing held and starts nothing (409). It asks the
    launch gate as an automatic start does (:func:`_create_gated`): it may
    wait in the queue again, or go now. A refusal before anything started
    holds the request again, with its new reason on the row.

    → ``(status, body)``: the create's own answer (202 queued, 201/200
    made, 4xx refused); 409 ``{"error", "held": false}`` with nothing
    held."""
    rec = _pending.take(title)
    if rec is None:
        return 409, {
            "error": "%s's request is no longer held here: dismiss it and start "
            "it again from its words" % title,
            "held": False,
        }
    payload = dict(rec["payload"], title=title)
    person = str(rec.get("person") or "")
    kind = str(rec.get("kind") or "spawn")
    # Its failed row goes: the start is under way again (or queued, which
    # puts its own row back).
    _pending.dismiss(title)
    try:
        held, key = await _create_gated(dict(payload), person=person, kind=kind)
        if held is not None:
            status, body = _json_result(held)
        else:
            try:
                resp = await create(
                    dict(payload), person=person, gated=True, admitted=key, kind=kind
                )
            finally:
                _unclaim(title)
            status, body = _json_result(resp)
    except Exception as err:  # noqa: BLE001 — said on the row, like any failure
        status, body = 500, {"error": str(err) or err.__class__.__name__}
    if status >= 400:
        note_start_failed(
            title,
            str(body.get("error") or "it could not be started (%d)" % status),
            parent=str(payload.get("parent") or ""),
            kind=kind,
            prompt=str(payload.get("prompt") or ""),
            spawned=bool(payload.get("spawned")) or None,
            request={"payload": payload, "person": person, "kind": kind},
        )
    return status, body


def queued_launch(
    title: str,
    payload: dict,
    person: str = "",
    kind: str = "spawn",
    placed: Optional[dict] = None,
):
    """The gate's launch for a create that waited: make the session now →
    the error, or None. Runs in the gate's drainer thread (or a Start anyway
    route's worker thread), on the server's loop when it is running.

    Every way it can fail — a refusal (4xx), the create raising, or no
    answer within :data:`QUEUED_CREATE_TIMEOUT_S` (the create is cancelled)
    — is :func:`note_start_failed`: the row stays, as a failure. Made, its
    placeholder row goes (the real row replaces it).

    ``placed``: the link whose placement asked for it (``{device,
    verified}``): its "placed" record is written once the session exists,
    pinned to its creation time (remote_origin.note_placed) — never for a
    create that doesn't happen."""

    async def _create() -> Tuple[int, dict]:
        # gated: the gate admitted it (or a person chose Start anyway), so its
        # own memory check doesn't refuse it a second time. drained: its own
        # placeholder row is not a name collision.
        resp = await create(
            dict(payload, title=title),
            person=person,
            gated=True,
            drained=True,
            kind=kind,
        )
        return _json_result(resp)

    def _failed(err: str) -> str:
        note_start_failed(
            title,
            err,
            parent=str(payload.get("parent") or ""),
            kind=kind,
            prompt=str(payload.get("prompt") or ""),
            spawned=bool(payload.get("spawned")),
            request={"payload": payload, "person": person, "kind": kind},
        )
        return err

    def _launch() -> Optional[str]:
        coro = _create()
        loop = _LAUNCH_LOOP.get("loop")
        try:
            if isinstance(loop, asyncio.AbstractEventLoop) and loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(coro, loop)
                try:
                    status, body = fut.result(timeout=QUEUED_CREATE_TIMEOUT_S)
                except concurrent.futures.TimeoutError:
                    # Cancelled before it claims the title (nothing after the
                    # claim awaits), so a late create can't follow the failure.
                    fut.cancel()
                    raise TimeoutError(
                        "the create did not finish within %d s"
                        % QUEUED_CREATE_TIMEOUT_S
                    ) from None
            else:
                # The loop is gone (a test client between requests).
                status, body = asyncio.run(coro)
        except Exception as exc:  # noqa: BLE001 — the gate records it too
            return _failed(str(exc) or exc.__class__.__name__)
        if status >= 400:
            return _failed(str(body.get("error") or "create failed (%d)" % status))
        # Created: its real row replaces the placeholder.
        _pending.drop(title)
        if isinstance(placed, dict) and placed.get("device"):
            try:
                from backend.web.core import remote_origin as _remote_origin

                inst = _server().ENGINE.instances.get(str(body.get("title") or title))
                if inst is not None:
                    _remote_origin.note_placed(
                        str(body.get("title") or title), placed, inst
                    )
            except Exception:  # noqa: BLE001 — steering is a convenience
                pass
        return None

    return _launch


def _restore_create(rec: dict):
    """A saved queued create, after a restart: its placeholder row again, and
    its launch. None (dropped) when its name was taken meanwhile or its
    saved request can't be read — then recorded as a failed start
    (:func:`note_start_failed`), not only logged."""
    args = rec.get("args") or {}
    title = str(rec.get("title") or "")
    kind = str(rec.get("kind") or "spawn")
    payload = args.get("payload")
    if not title:
        return None
    if not isinstance(payload, dict):
        note_start_failed(
            title,
            "its saved request could not be read back after a restart",
            parent=str(rec.get("parent") or ""),
            kind=kind,
        )
        return None
    parent = str(rec.get("parent") or payload.get("parent") or "")
    try:
        taken = title in _server().ENGINE.instances
    except Exception:  # noqa: BLE001
        taken = False
    if taken:
        note_start_failed(
            title,
            "another session took the name %s while this one waited for memory "
            "(across a restart) — its task was not started" % title,
            parent=parent,
            kind=kind,
            prompt=str(payload.get("prompt") or ""),
            spawned=bool(payload.get("spawned")),
        )
        return None
    _pending.add(
        title,
        kind,
        parent=parent,
        spawned=bool(payload.get("spawned")),
    )
    placed = args.get("placed")
    return queued_launch(
        title,
        payload,
        str(args.get("person") or ""),
        kind=kind,
        placed=placed if isinstance(placed, dict) else None,
    )


for _kind in QUEUED_CREATE_KINDS:
    _launch_gate.register_kind(_kind, _restore_create)


def _orphan_failed(rec: dict, sentence: str) -> None:
    """A queued create taken over from a server that stopped, which this
    server cannot carry out (launch_gate.on_orphan_failed): its row stays
    as a failed start, its parent is told. A relaunch of a session that
    exists has its row already; only a create needs one."""
    if not rec.get("creates"):
        return
    args = rec.get("args") or {}
    payload = args.get("payload") if isinstance(args.get("payload"), dict) else {}
    note_start_failed(
        str(rec.get("title") or ""),
        sentence,
        parent=str(rec.get("parent") or payload.get("parent") or ""),
        kind=str(rec.get("kind") or "spawn"),
        prompt=str(payload.get("prompt") or ""),
        spawned=bool(payload.get("spawned")) if payload else None,
    )


_launch_gate.on_orphan_failed = _orphan_failed


#: One per event loop: a gated create's check → name → queue is one step, so
#: two of them can't both pass the "already waiting" check (the second would
#: replace the first's queued launch) or both pick one free name.
_GATE_LOCKS: Dict[object, asyncio.Lock] = {}


def _gate_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _GATE_LOCKS.get(loop)
    if lock is None:
        for old in [lp for lp in _GATE_LOCKS if lp is not loop]:
            if old.is_closed():  # type: ignore[attr-defined]
                _GATE_LOCKS.pop(old, None)
        lock = _GATE_LOCKS[loop] = asyncio.Lock()
    return lock


def _waiting_creates() -> list:
    """``(title, parent, spawned)`` of every create accepted but not made yet
    (the starts in flight, the creates in the launch gate's queue) — the
    slots they will take (lineage.spawn_limit_error). Never raises."""
    out: Dict[str, tuple] = {}
    for t, meta in _pending.snapshot().items():
        out[t] = (t, str(meta.get("parent") or ""), bool(meta.get("spawned")))
    try:
        for it in _launch_gate.items():
            t = str(it.get("title") or "")
            if it.get("creates") and t and t not in out:
                out[t] = (
                    t,
                    str(it.get("parent") or ""),
                    it.get("kind") == "spawn" or it.get("source") == "agent",
                )
    except Exception:  # noqa: BLE001
        pass
    return list(out.values())


def _title_refusal(title: str) -> Optional[JSONResponse]:
    """The 409 a gated create gets for a name that is taken: a live session,
    a renamed one, a create waiting in the gate's queue (its record rides
    along), a start in flight, or a gated create just let through."""
    srv = _server()
    if title in srv.ENGINE.instances:
        return JSONResponse(_name_taken(title), status_code=409)
    renamed = srv._aliases.owner_of(title, srv._session_branches())
    if renamed:
        return JSONResponse(
            {
                "error": "another session is already named “%s”" % title,
                "session": renamed,
            },
            status_code=409,
        )
    rec = _launch_gate.waiting(title)
    if rec is not None:
        return JSONResponse(
            {
                "error": "a session named %s already exists (it is waiting for "
                "memory)" % title,
                "waiting_for_memory": rec,
            },
            status_code=409,
        )
    if _pending.has(title) or title in _claiming():
        return JSONResponse(
            {"error": "a session named %s already exists (it is starting)" % title},
            status_code=409,
        )
    return None


def _check_folder(
    payload: dict, shape: dict, is_provisioned: bool
) -> Tuple[Optional[JSONResponse], str]:
    """The fork-point checks create() makes once its folder is prepared,
    asked without preparing it (no init, no folder made, no first commit):
    only for a folder that already IS a git repo with commits. → ``(refusal,
    repo)``; ``repo`` = the resolved repo when a ``base_ref`` was checked
    against it (for the branch-name probe), else ``""``. Blocking."""
    repo_path = str(payload.get("repo_path", "") or "").strip()
    base_ref, base_branch = shape["base_ref"], shape["base_branch"]
    if is_provisioned or not repo_path or shape["continue_branch"]:
        return None, ""
    if not (base_ref or base_branch):
        return None, ""
    srv = _server()
    abs_path = os.path.realpath(os.path.expanduser(repo_path))
    if not os.path.isdir(abs_path):
        return None, ""
    try:
        git_ok = bool(srv._is_git_repo(abs_path))
    except Exception:  # noqa: BLE001 — create() asks again
        return None, ""
    in_place = bool(payload.get("in_place", False)) and not shape["split"]
    if in_place or (not git_ok and not payload.get("init_repo")):
        if not git_ok and shape["split"]:
            return None, ""  # create() names the missing repo first
        return (
            JSONResponse(
                {
                    "error": "base_ref is only supported for plain worktree sessions "
                    "(not in-place)"
                },
                status_code=400,
            ),
            "",
        )
    try:
        if not git_ok or not srv._git_has_commits(abs_path):
            return None, ""
    except Exception:  # noqa: BLE001
        return None, ""
    err = srv._lineage.base_ref_error(abs_path, base_ref, base_branch)
    if err:
        return JSONResponse({"error": err}, status_code=400), ""
    return None, abs_path if base_ref else ""


async def _branch_free(
    repo: str, title: str, base: str
) -> Tuple[Optional[JSONResponse], str]:
    """create()'s branch-name probe for a fork-point create, asked before it
    waits: a typed name whose branch is taken is a 409; a name WE made
    (``base`` set) is renumbered, as create() does. → ``(refusal, title)``."""
    srv = _server()

    def _taken(t: str) -> Optional[str]:
        return srv._lineage.branch_taken_error(repo, srv._session_branch_name(t))

    err = await asyncio.to_thread(_taken, title)
    n = 2
    while err and base and n < 10:
        cand = await asyncio.to_thread(free_title, "%s-%d" % (base, n))
        n += 1
        err = await asyncio.to_thread(_taken, cand)
        if not err:
            title = cand
    if err:
        return JSONResponse({"error": err}, status_code=409), title
    return None, title


async def preflight(payload: dict) -> Tuple[Optional[JSONResponse], dict]:
    """Everything a create would refuse that does not depend on its name,
    asked BEFORE it waits (so a doomed create is a 4xx now, not a task lost
    when the queue gets to it): the request and mode checks create() itself
    uses (:func:`_check_request`, :func:`_check_shape`) and the fork point
    against an existing repo. → ``(refusal, ctx)``; ``ctx`` = ``{parent,
    spawned, base_ref, repo}``. No side effects.

    The route (``plan`` / ``start_at`` / ``from``: :func:`route_check`) is
    asked here too, so a create bound for a route that does not exist never
    waits in the queue."""
    srv = _server()
    program = (payload.get("program", "") or "").strip() or srv.ENGINE.default_program()
    refused, _route = await asyncio.to_thread(route_check, payload)
    if refused is not None:
        return refused, {}
    err_resp, req = await _check_request(payload, program, "")
    if err_resp is not None:
        return err_resp, {}
    is_provisioned = bool(payload.get("provisioned", False))
    err_resp, shape = _check_shape(
        payload, program, str(payload.get("prompt") or ""), is_provisioned
    )
    if err_resp is not None:
        return err_resp, {}
    err_resp, repo = await asyncio.to_thread(
        _check_folder, payload, shape, is_provisioned
    )
    if err_resp is not None:
        return err_resp, {}
    return None, {
        "parent": req["parent"],
        "spawned": req["spawned"],
        "base_ref": shape["base_ref"],
        "repo": repo,
    }


def _queue_checks(title: str, payload: dict, ctx: dict) -> Optional[JSONResponse]:
    """The name-dependent checks, under the gate lock: the spawn limits
    counting the creates still waiting (each holds its slot), and the
    worker order (``after`` may name a sibling still waiting to be created;
    one whose create failed is refused, naming it)."""
    srv = _server()
    parent, spawned = ctx["parent"], ctx["spawned"]
    waiting = [w for w in _waiting_creates() if w[0] != title]
    with srv.ENGINE.lock:
        limit_err = srv._lineage.spawn_limit_error(
            srv.ENGINE.instances, parent, spawned, waiting
        )
    if limit_err:
        return JSONResponse({"error": limit_err}, status_code=409)
    order_err = srv._worker_order_driver.check_create(parent, title, payload)
    if order_err:
        return JSONResponse({"error": order_err}, status_code=400)
    return None


async def create_gated(
    payload: dict, *, person: str = "", kind: str = "spawn"
) -> Optional[JSONResponse]:
    """:func:`_create_gated` without the admission key."""
    held, _key = await _create_gated(payload, person=person, kind=kind)
    return held


async def _create_gated(
    payload: dict, *, person: str = "", kind: str = "spawn"
) -> Tuple[Optional[JSONResponse], str]:
    """An automatic create (an agent's ``spawn_session``, a flight step, a
    schedule) asks the launch gate. None = go: create it now (the start is
    noted). Otherwise the **202** ``{"title", "queued": true, "status":
    "queued: waiting for memory", "reason", "position",
    "waiting_for_memory"}`` of a create that waits in the gate's queue. The
    queue creates it when memory allows, one at a time. A full queue is
    **409** ``{"memory_queue_full": true}``; a title already waiting is
    **409** ``… already exists``. A blank title is named now, by the rule
    create itself uses, skipping every name still waiting to be created.

    Before it can wait, the create is checked as create() would check it
    (:func:`preflight`, then the spawn limits counting the parent's waiting
    creates and the worker order) and refused INLINE with the same 4xx —
    the queue never holds a create that is bound to fail. Check → name →
    queue is one step (:func:`_gate_lock`).

    → ``(refusal | queued 202 | None, key)``: ``key`` is what the gate noted
    the start under when it let the create go (``create(admitted=key)``
    takes it back should the create be refused)."""
    await resolve_place(payload)
    if payload.get("general") is True:
        refused = _general_refusal(payload)
        if refused is not None:
            return refused, ""
    title = str(payload.get("title") or "").strip()
    err_resp, ctx = await preflight(payload)
    if err_resp is not None:
        return err_resp, ""
    # No room here for an automatic start: a device of yours with room may
    # take it (core.placement_apply.place_held, SPEC §13.1 step 1). None =
    # it starts or waits here, as before (always so with one computer).
    from backend.web.core import placement_apply as _placement_apply

    placed = await _placement_apply.place_held(payload, kind=kind)
    if placed is not None:
        return placed, ""
    async with _gate_lock():
        if title:
            refusal = _title_refusal(title)
            if refusal is not None:
                return refusal, ""
        refusal = _queue_checks(title, payload, ctx)
        if refusal is not None:
            return refusal, ""
        if title and ctx["repo"]:
            refusal, title = await _branch_free(ctx["repo"], title, "")
            if refusal is not None:
                return refusal, ""
        key = title or "%s-%d" % (kind, time.time_ns())
        # The rest of New's lines (kind "new", intent ``list``) wait only
        # behind other starts a person asked for, never behind an automatic
        # one the live-agent cap holds (judge 7 daily 4).
        go, _reason, _why = await asyncio.to_thread(
            _launch_gate.admit, key, _spawn_intent.of(kind, kind)
        )
        if go:
            _claim(title)
            return None, key
        typed = bool(title)
        if not typed:
            # A route's run is named for the route (``name_from``), never
            # just "worker" (judge 8 finding 3); else its task, its folder.
            base = (
                title_from_prompt(str(payload.get("name_from") or ""))
                or title_from_prompt(str(payload.get("prompt") or ""))
                or title_from_place(str(payload.get("repo_path") or ""))
                or "worker"
            )
            title = await asyncio.to_thread(free_title, base)
            if ctx["repo"]:
                refusal, title = await _branch_free(ctx["repo"], title, base)
                if refusal is not None:
                    return refusal, ""
        queued_payload = dict(payload, title=title)
        _LAUNCH_LOOP["loop"] = asyncio.get_running_loop()
        parent = ctx["parent"]
        spawned = bool(payload.get("spawned"))
        # Its row first: the name is taken from now on (a create or a
        # free_title that runs while the gate is asked sees it). Meanwhile it
        # is the provisioning placeholder intake starts use (core.pending), so
        # the rail, a flight and an orchestrator's wait_for_session see it,
        # marked waiting_for_memory.
        _pending.add(title, kind, parent=parent, spawned=spawned)
        # Placed here by another device: its record is written when the
        # queued create is made (pinned), never now.
        placed = _PLACED_FROM.get()
        args = {"payload": queued_payload, "person": person}
        if placed:
            args["placed"] = dict(placed)
        # A placed create from another device (a request id): the queued
        # start carries its id, so that device's cancel can take it out of
        # the queue (core.placement_apply.received_cancel).
        place_request = _spawn_intent.place_now()
        if place_request:
            args["place_request"] = place_request
        try:
            rec = await asyncio.to_thread(
                _launch_gate.gate_auto,
                title,
                queued_launch(title, queued_payload, person, kind=kind, placed=placed),
                kind=kind,
                source="agent" if kind == "spawn" else kind,
                parent=parent,
                creates=True,
                args=args,
            )
        except _launch_gate.QueueFull as err:
            _pending.drop(title)
            return (
                JSONResponse(
                    {
                        "error": "%s — try again later, or finish/close some sessions"
                        % err,
                        "memory_queue_full": True,
                    },
                    status_code=409,
                ),
                "",
            )
        except BaseException:
            _pending.drop(title)
            raise
        if rec is None:
            # Let go after all (gate_auto noted it under this title). A
            # blank-titled create names itself, so only a typed one claims.
            _pending.drop(title)
            if typed:
                _claim(title)
            return None, title
        # Queued: the start will be made later, under this title. A placed
        # create's receipt answers "started" by it (a queued start counts
        # as existing: core.placement_apply._local_exists).
        _spawn_intent.place_made(title)
    body = {
        "title": title,
        "queued": True,
        "status": "queued: waiting for memory",
        "reason": rec["reason"],
        "position": rec["position"],
        "waiting_for_memory": rec,
        "parent": parent,
        "spawned": spawned,
    }
    if rec.get("why"):
        body["why"] = rec.get("why")
    return JSONResponse(body, status_code=202), ""


def _log_spawn(payload: dict, resp: JSONResponse, path: str) -> None:
    """One info line per agent spawn the server answered: which title, for
    which parent, and what became of it (queued / created / refused, with the
    error). With the start's own outcome (``failed to create instance`` or
    the launch gate's ``could not start``) every spawn of a batch can be
    followed in the log. Never raises."""
    try:
        status, body = _json_result(resp)
        if body.get("queued"):
            what = "queued (%s, position %s)" % (
                body.get("why") or "queue",
                body.get("position"),
            )
        elif status < 400:
            what = "creating"
        else:
            what = "refused %d: %s" % (status, body.get("error") or "")
        srv = _server()
        if srv.log.InfoLog is not None:
            srv.log.InfoLog.Printf(
                "spawn %s (parent %s, %s): %s",
                str(body.get("title") or payload.get("title") or "?"),
                str(payload.get("parent") or "-"),
                path,
                what,
            )
    except Exception:  # noqa: BLE001 — a log line never fails a create
        pass


#: The device link a placed create came over (set by the outer
#: create_requested, read by the inner one past create_over_link).
_PLACED_LINK: "contextvars.ContextVar[Optional[dict]]" = contextvars.ContextVar(
    "placed_link", default=None
)
#: The link (``{device, verified}``, its identity as remote_origin.caller
#: read it) whose placement is creating a session here: a handoff copy names
#: its sender from it, and a create the launch gate queues carries it, so the
#: "placed" record is written — pinned — only when THAT create is made.
_PLACED_FROM: "contextvars.ContextVar[Optional[dict]]" = contextvars.ContextVar(
    "placed_from", default=None
)
#: Why the placement in ``_PLACED_FROM`` happens (its ``placed_by``'s
#: ``{reason, auto, kind}``): a handoff copy's ``moved`` record.
_PLACED_WHY: "contextvars.ContextVar[Optional[dict]]" = contextvars.ContextVar(
    "placed_why", default=None
)


async def _note_placed(resp, link: dict) -> None:
    """A session placement put here from ``link``'s device stays steerable
    from there (remote_origin.note_placed)."""
    if getattr(resp, "status_code", 0) not in (200, 201, 202):
        return
    try:
        import json as _json

        from backend.web.core import remote_origin as _remote_origin

        title = str(_json.loads(resp.body).get("title") or "")
        if not title:
            return
        inst = None
        try:
            from backend.web import server as _server

            inst = _server.ENGINE.instances.get(title)
        except Exception:  # noqa: BLE001
            inst = None
        if inst is None:
            # Queued (memory): written when that create is made (pinned),
            # by its queued_launch — never unpinned now.
            return
        await asyncio.to_thread(_remote_origin.note_placed, title, link, inst)
    except Exception:  # noqa: BLE001 — steering is a convenience, never a failure
        pass


def _first_prompt_codes(prompt: str) -> str:
    """``prompt`` with this computer's shared-file codes expanded
    (core.hub.expand: the item's path, name and kind); unknown codes stay as
    typed. Never fails a create."""
    from backend.web.core import hub as _hub

    if not _hub.has_code(prompt):
        return prompt
    try:
        return _hub.expand(prompt)[0]
    except Exception:  # noqa: BLE001 — never break a create over shared files
        return prompt


async def create_requested(
    payload: dict, *, person: str = "", link: Optional[dict] = None
) -> JSONResponse:
    """``POST /api/instances``: a create asks the launch gate, then
    :func:`create`. ``person``: who the request is for (the route stamps it
    from the request, never from the payload).

    * An agent-spawned create (``spawned: true``) is an automatic start: when
      it has to wait it is queued and answered 202 ``{"queued": true,
      "status": "queued: waiting for memory", ...}`` (:func:`create_gated`);
      the queue creates it when memory allows.
    * A person's create while memory is low is **409** ``{"memory_confirm":
      true, "level", "message", ...}`` (:func:`launch_gate.person_refusal`)
      until it is resent with ``start_anyway: true``; once it goes it counts
      as warming from now. With a computer of yours that has room it also
      carries ``elsewhere: {device, label}`` (:func:`launch_gate.elsewhere`).
    * A team run's member (``run_member``) skips the gate: the run's own
      planner paces its starts.

    ``start_anyway`` is taken out of ``payload`` (it is not a create key).

    ``link``: the device that asked, when the create came over the device
    link (:func:`remote_origin.link_of`) — its ``origin`` is recorded and an
    agent origin's prompt says where it came from
    (:func:`remote_origin.create_over_link`); ``origin`` is dropped from any
    other create."""
    # Which device placed it here is the LINK's word, never a payload's.
    if link is not None and isinstance(payload.get("placed_by"), dict):
        _PLACED_LINK.set(dict(link))
    if link is not None or "origin" in payload:
        from backend.web.core import remote_origin as _remote_origin

        return await _remote_origin.create_over_link(
            payload, link, lambda p: create_requested(p, person=person)
        )
    # Auto placement across your devices (core.placement_apply): ``place:
    # "auto"`` may start the session on another device instead; otherwise
    # the 202 says where it stayed and why. Before the launch gate: a start
    # another device takes never queues for THIS machine's memory.
    placed_by = payload.pop("placed_by", None)
    if "place" in payload:
        from backend.web.core import placement_apply as _placement_apply

        moved, decision = await _placement_apply.place_create(payload, person=person)
        if moved is not None:
            return moved
        resp = await create_requested(payload, person=person)
        return _placement_apply.with_decision(resp, decision)
    if isinstance(placed_by, dict):
        from backend.web.core import placement_log as _placement_log

        _placement_log.record(
            "place.received",
            str(payload.get("title") or ""),
            str(placed_by.get("from") or "")[:63],
            str(placed_by.get("reason") or "")[:300],
        )
        placed_link = _PLACED_LINK.get()
        if placed_link:
            _PLACED_LINK.set(None)
            _PLACED_FROM.set(
                {
                    "device": str(placed_link.get("device") or "")[:63],
                    "verified": bool(placed_link.get("verified")),
                }
            )
            # Why it moved, for a handoff's ``moved`` record
            # (remote.carried_identity).
            _PLACED_WHY.set(
                {
                    "reason": str(placed_by.get("reason") or "")[:300],
                    "auto": placed_by.get("auto") is True,
                    "kind": str(placed_by.get("kind") or "")[:16],
                }
            )
            # A start that carries its route arms it on the title first
            # (core.placement_apply.receive_carried, T-111).
            from backend.web.core import placement_apply as _placement_apply

            try:
                carried, refused = await asyncio.to_thread(
                    _placement_apply.receive_carried, payload, _PLACED_FROM.get()
                )
                if refused is not None:
                    return refused
                resp = await create_requested(payload, person=person)
                resp = _placement_apply.finish_carried(carried, resp)
            finally:
                _PLACED_FROM.set(None)
                _PLACED_WHY.set(None)
            await _note_placed(resp, placed_link)
            return resp
    if payload.get("route_start") is not None or isinstance(
        payload.get("ticket"), dict
    ):
        # Only a start placed here by one of your computers carries these.
        from backend.web.core import placement_apply as _placement_apply

        _carried, refused = _placement_apply.receive_carried(payload, None)
        if refused is not None:
            return refused
    start_anyway = payload.pop("start_anyway", None) is True
    # A session handed over from another device (core.placement_handoff)
    # starts NOW or is refused, like a person's: never the queued spawn path,
    # whose create would outlive the sender's rollback and start later.
    handoff = payload.get("handoff") is not None
    if handoff:
        start_anyway = False
    if payload.get("run_member"):
        return await create(payload, person=person)
    if payload.get("spawned") is True and not handoff:
        held, key = await _create_gated(payload, person=person, kind="spawn")
        if held is not None:
            _log_spawn(payload, held, "gate")
            return held
        title = str(payload.get("title") or "").strip()
        try:
            resp = await create(payload, person=person, gated=True, admitted=key)
            _log_spawn(payload, resp, "admitted")
            return resp
        finally:
            _unclaim(title)
    if not start_anyway:
        verdict = await asyncio.to_thread(_launch_gate.decide, "person")
        body = _launch_gate.person_refusal(verdict)
        if body is not None:
            # A computer of yours with room: New presets its Where chip to
            # it rather than asking (OD-64). None: the app asks, as before.
            there = (
                None
                if handoff
                else await asyncio.to_thread(_launch_gate.elsewhere, payload)
            )
            if there:
                body["elsewhere"] = there
            return JSONResponse(body, status_code=409)
    title = str(payload.get("title") or "")
    _launch_gate.note_start(title or "new-%d" % time.time_ns())
    return await create(payload, person=person)


#: Most sessions one ``POST /api/instances/batch`` starts (the New box's
#: lines; past this the person splits the list).
BATCH_MAX = 20

#: Keys a batch never takes from its body: each session's own (its title and
#: task are made per line) or another path's (an agent's spawn, a team run's
#: member, a device handoff).
_BATCH_DROP = (
    "title",
    "prompt",
    "spawned",
    "parent",
    "run_member",
    "handoff",
    "placed_by",
)


def batch_titles(tasks, repo_path: str = "") -> list:
    """One free name per task, by :func:`title_from_prompt` (else the
    folder's name, else ``untitled``), none of them a name a session or a
    waiting create has, nor one an earlier task of the same batch took
    ("fix-login", "fix-login-2")."""
    taken = set(_waiting_names())
    out = []
    for task in tasks:
        base = title_from_prompt(task) or title_from_place(repo_path) or "untitled"
        name = free_title(base, waiting=taken)
        taken.add(name)
        out.append(name)
    return out


async def start_batch(
    payload: dict, *, person: str = "", link: Optional[dict] = None
) -> JSONResponse:
    """``POST /api/instances/batch``: several sessions at once, one per task
    (the New box's lines, SPEC §8.4.1), each through the one start path with
    the same choices (agent, account, folder, computer, ``plan``…: every key
    ``POST /api/instances`` takes, but ``title`` and ``prompt``).

    ``{"tasks": ["…", "…"], ...create keys, "start_anyway"?}``. A task may
    be ``{"task": "…", "repo_path": "…"}``: that one starts in its own
    folder (never General), the others in the body's:

    * 2 to :data:`BATCH_MAX` non-empty tasks, else **400** (one task is
      ``POST /api/instances``).
    * The launch gate is asked ONCE, as for one person's start: while memory
      is low the whole batch is **409** ``{"memory_confirm": true, ...,
      "count": n}`` and nothing starts, until it is resent with
      ``start_anyway``.
    * The first task starts now, as a person's start does. Each other one
      asks the gate as an automatic start (:func:`create_result` with
      ``auto="new"``): it starts now while this computer has room, else it
      waits its turn in the gate's queue (``queued: true``) and starts when
      memory allows. ``GET /api/memory/capacity``'s ``room`` is how many fit
      now (the New box says so before Start).
    * Over the device link (``link``) every task goes through
      :func:`create_requested` (the far computer's own gate decides).

    **202** ``{"titles": [names in task order, the ones that start or wait],
    "started": [{"title", "queued"?, "position"?}], "waiting": n, "failed":
    [{"task", "error", "status"}], "count": n}``. A task that is refused
    does not stop the others; when every one is refused the answer is the
    first refusal's status with its ``error`` and the same lists."""
    body = dict(payload or {})
    raw = body.pop("tasks", None)
    if not isinstance(raw, list):
        return JSONResponse(
            {"error": "tasks must be a list of what each session should do"},
            status_code=400,
        )
    # A line is its words, or {"task", "repo_path"}: a line the person put
    # in a project of its own (New, SPEC §8.4.1). The rest share the body's.
    tasks: list = []
    folders: list = []
    for t in raw:
        own = ""
        if isinstance(t, dict):
            own = str(t.get("repo_path") or "").strip()
            t = t.get("task")
        if isinstance(t, str) and t.strip():
            tasks.append(t.strip())
            folders.append(own)
    if len(tasks) < 2:
        return JSONResponse(
            {
                "error": "several sessions need two tasks or more; "
                "start one with POST /api/instances"
            },
            status_code=400,
        )
    if len(tasks) > BATCH_MAX:
        return JSONResponse(
            {
                "error": "%d sessions at once is the most; this asked for %d"
                % (BATCH_MAX, len(tasks))
            },
            status_code=400,
        )
    for key in _BATCH_DROP:
        body.pop(key, None)
    start_anyway = body.pop("start_anyway", None) is True
    body.setdefault("from", "new")
    if link is None and not start_anyway:
        verdict = await asyncio.to_thread(_launch_gate.decide, "person")
        refusal = _launch_gate.person_refusal(verdict)
        if refusal is not None:
            refusal = dict(refusal, count=len(tasks))
            return JSONResponse(refusal, status_code=409)
    titles = await asyncio.to_thread(
        batch_titles, tasks, str(body.get("repo_path") or "")
    )
    started: list = []
    failed: list = []
    for i, (task, title) in enumerate(zip(tasks, titles)):
        one = dict(body, prompt=task, title=title)
        if folders[i]:
            # Its own project: a repository, never General.
            one["repo_path"] = folders[i]
            one.pop("general", None)
            # The branches picked are the other project's: this one starts
            # from its own default.
            for key in ("base_ref", "base_branch", "continue_branch"):
                one.pop(key, None)
        if link is not None or i == 0:
            # A person's start: the gate was asked above (or by the far
            # computer), so it is not asked again per task.
            one["start_anyway"] = True
            resp = await create_requested(one, person=person, link=link)
            status, rb = _json_result(resp)
        else:
            # Placement is the gate's own question here (place_held).
            one.pop("place", None)
            status, rb = await create_result(one, person=person, auto="new")
        if status < 300:
            got = {"title": str(rb.get("title") or title)}
            if rb.get("queued"):
                got["queued"] = True
                got["position"] = rb.get("position")
            started.append(got)
        else:
            failed.append(
                {
                    "task": task,
                    "error": str(rb.get("detail") or rb.get("error") or status),
                    "status": status,
                }
            )
    out = {
        "titles": [s["title"] for s in started],
        "started": started,
        "waiting": sum(1 for s in started if s.get("queued")),
        "failed": failed,
        "count": len(tasks),
    }
    if not started:
        out["error"] = failed[0]["error"]
        return JSONResponse(out, status_code=int(failed[0]["status"]))
    return JSONResponse(out, status_code=202)
