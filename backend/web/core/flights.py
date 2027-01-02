"""Flights — one route from arrival to merge (docs/flights.md).

A **plan** is a row of blocks (steps); a **flight** is one run of a plan bound
to one session; a **step** is a robot step the server carries out by itself or
a *you* step that parks the flight until a person presses Done.

THIS MODULE IS THE PURE HALF, plus the two small stores. It never touches git,
tmux, GitHub or the bus: :mod:`backend.web.core.flight_driver` gathers an
observation, asks :func:`next_action` what to do, performs the side effect and
hands the verdict back to :func:`apply`. That split is what makes every rule
here unit-testable with plain dicts, the way ``team_runs.plan_actions`` is.

WHY THE POSITION IS STORED, unlike autopilot. The autopilot carries a session
to a TARGET, so its position is re-derived from git on every pass. A flight is a
SCRIPT the owner drew — "wait 5 minutes, then ask me, then merge" has no
git-visible position — so the cursor is persisted. What is re-derived on every
pass is whether the CURRENT step is done (the session row, the autopilot
record, the checklist store, the clock). A restart therefore resumes from the
stored cursor with fresh eyes.

TWO FILES under ``<config dir>/flights/`` (``$MINDFLOCK_FLIGHTS_DIR`` in
tests): ``plans.json`` (synced across devices like templates, through
``sync_stores``) and ``flights.json`` (local, like ``autopilot.json``). Every
accessor takes the module lock and re-reads the file under it; every write is
atomic, and every read-modify-write also holds an advisory lock file
(``<store>.lock``, :func:`_store_write`) so the ticket pipeline's process and
the server's flight driver, which both rewrite ``flights.json``, never lose
each other's update. ``_normalize_*`` IS the migration mechanism — there is no version key:
a record written by an older build gains new fields at their defaults, and a
hand-mangled one cannot crash a pass.
"""

from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import math
import os
import re
import secrets
import threading
import time
from contextlib import contextmanager
from typing import Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from backend import untrusted_text
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json
from backend.web.core import flight_kinds as _kinds
from backend.web.core import flight_when as _when
from backend.web.core import lanes as _lanes

# A Verify stop in words ("Verify on sandbox · agent, then you · 15 min after
# the stop before"): one helper, in the stdlib-only cookbook.
from backend.web.core.flight_cookbook import verify_sentence  # noqa: F401

__all__ = [
    "STEP_KINDS",
    "install_kinds",
    "judge_for",
    "ON_FAIL",
    "TRIGGER_KINDS",
    "MAIN_TRIGGERS",
    "TRIGGER_QUIET_MINUTES",
    "mint_hook_token",
    "SUBJECT_KINDS",
    "BUILTIN_IDS",
    "PlanError",
    "FlightError",
    "flights_dir",
    "kinds_dto",
    "normalize_step",
    "normalize_plan",
    "list_plans",
    "starred_plans",
    "star_plans",
    "needs_you_sentence",
    "MAX_STARRED",
    "get_plan",
    "save_plan",
    "delete_plan",
    "reset_plan",
    "plan_for_depth",
    "intake_plan_of",
    "LANE_ROUTE_IDS",
    "fill_prompt",
    "take_off",
    "arm_pending",
    "list_flights",
    "get",
    "for_session",
    "mutate",
    "delete",
    "claim",
    "prune",
    "row_dto",
    "event_data",
    "next_action",
    "fail_action",
    "apply",
    "op_done",
    "op_skip",
    "op_retry",
    "op_jump",
    "op_pause",
    "op_resume",
    "op_cancel",
    "adhoc_plan",
    "with_lead",
    "absorb_steps",
    "op_add_step",
    "op_edit_step",
    "op_remove_step",
    "op_remove_group",
    "op_add_steps",
    "op_add_plan",
    "op_merge_plan",
    "merge_point",
    "op_group",
    "op_ungroup",
    "ground",
    "attach",
    "join_view",
    "child_state",
    "split_prompts",
    "spawned_titles",
    "branch_step",
    "join_dto",
]

#: This process's lock on both stores. Readers take only this one.
_LOCK = threading.Lock()
_PLANS_FILE = "plans.json"
_FLIGHTS_FILE = "flights.json"
#: One thread of this process at a time at the cross-process lock file.
_FLOCK_MUTEX = threading.Lock()
#: How long a writer waits for another process's hold on a store before
#: going on without it. A write takes milliseconds: only a wedged holder
#: keeps it this long.
FLOCK_WAIT_S = 5.0

# --- Limits and clocks --------------------------------------------------------
MAX_STEPS = 40
#: At most this many routes are in the route picker: they take the digits
#: 1–9 (0 is Just the agent).
MAX_STARRED = 9
MAX_HISTORY = 200
MAX_TEXT = 8000
#: A Reviews stop's "Also, every round" text (added to each round's prompt).
MAX_EACH_ROUND = 8000
#: Finished flights kept on disk (the Board shows the last 20).
KEEP_FINISHED = 200
#: The driver's pass interval (it also wakes on bus taps and route changes).
RUN_INTERVAL_S = 5.0
#: Consecutive idle before an agent step counts as settled — autopilot's rule.
IDLE_SETTLE_S = 30.0
#: How many times one step hands its failure to the agent (``on_fail: agent``)
#: before the flight halts instead (a review stop sets its own:
#: :func:`fix_round_limit`).
MAX_FIX_ROUNDS = 2
#: How many times a stop may be started beyond its fix rounds before the route
#: stops it (:func:`run_limit`): room for a review's re-asks
#: (``review.MAX_REASKS``) and one start a restart interrupted.
RUN_SPARE = 3
#: How many "why it ran again" entries a stop keeps (``repeats``).
MAX_REPEATS = 20
#: ``detail.ask`` of a stop parked on the person because it finished and its
#: result could not be read (:func:`unread_ask`): never counted as a failure,
#: never as a pass. Done counts it as passed, Retry runs it again.
ASK_UNREAD = "unread"
#: How much of what an unread stop said rides on the session's row.
ROW_SAID_CHARS = 600
#: ``detail.again``: why the stop's NEXT start is a repeat (set by whatever
#: sends it round again; :func:`apply` moves it into ``repeats``).
AGAIN = "again"
#: What a stop's detail keeps through a hand-off to the agent (a review's
#: earlier findings, which its next round follows up, the verdict of each
#: round so far, and its re-asks) …
FIX_CARRY = ("followup", "review_log", "reasks")
#: … and through a person's Retry or hand-off (a follow-up too; re-asks
#: start over).
RETRY_CARRY = ("followup", "review_log")
#: An intake flight is armed BEFORE its session exists (autopilot's
#: ``ARM_GRACE_S`` idea): it is never pruned for a missing session this young.
ARM_GRACE_S = 1800.0
#: A flight whose session has been gone this long is cancelled by :func:`prune`.
GONE_GRACE_S = 1800.0
#: An unrefreshed driver lease is honoured this long (autopilot's value).
LEASE_STALE_S = 45.0
#: An agent step whose agent never showed any work gives up after this.
AGENT_START_DEADLINE_S = 7200.0
#: A verify step that never gets a plan to check under gives up after this.
VERIFY_WRITE_DEADLINE_S = 3600.0

# A Verify stop is NEVER silently stuck (docs/flights.md "Verify stops: when
# the check can't go on"). Found live 2026-11-09: a check whose start the
# memory guard refused read as running forever, and a checker that ended its
# turn with a background job and no answers read as "checking" for the two
# hours until the plan's own give-up.
#: A check the memory guard refused is retried this often…
VERIFY_START_RETRY_S = 30.0
#: …for this long, then the stop parks on you with the reason.
#: (5 min: the same as the driver's own memory park.)
VERIFY_MEMORY_WAIT_S = 5 * 60.0
#: A check marked started with no run record this long after → it never started.
VERIFY_START_CHECK_S = 60.0
#: No new answer for this long and the checker's turn over → one nudge.
VERIFY_STALL_NUDGE_S = 8 * 60.0
#: Still nothing this long after the nudge → the check is closed.
VERIFY_STALL_CLOSE_S = 15 * 60.0
#: Past the run's own budget (test_plans.RUN_BUDGET_MIN) plus this → closed.
VERIFY_BUDGET_GRACE_S = 5 * 60.0
#: The nudge typed into a stalled checker.
VERIFY_NUDGE = (
    "Write your results file now: every step you have checked with its answer, "
    'every other step of yours "blocked" with a note saying what you were '
    'waiting for, each step only a person can do as actor "human" (and tell '
    'them what to do), "finished": true — and stop any background job before '
    "you end your turn."
)
#: A reviews step with no pull request to watch gives up after this.
NO_PR_DEADLINE_S = 1800.0
#: A step's side effect is recorded as ``detail.performing`` BEFORE it is
#: carried out; a mark older than this (a server that died mid-effect) no
#: longer stops the step from being tried again.
PERFORM_STALE_S = 600.0
#: Right after a push a PR can report no checks for a moment; "none" only
#: counts as "nothing to wait for" once this has passed.
CHECKS_NONE_GRACE_S = 120.0

#: Flight states. ``grounded`` is a row of stops on the board with no session
#: yet (nothing drives it until one is attached); ``paused`` is held by a
#: person (resume carries on where it was); ``halted`` is stopped on a failure
#: (retry / skip / resume); ``done``/``cancelled`` are final. ``ready``
#: (docs/flights.md "Round 19") is attached to a session but not flying yet:
#: it takes off on Run, or on the session's next prompt (``start_on``).
STATES = (
    "grounded",
    "ready",
    "running",
    "waiting_you",
    "paused",
    "halted",
    "done",
    "cancelled",
)
GROUNDED = "grounded"
READY = "ready"
#: States the driver moves.
ACTIVE = frozenset({"running", "waiting_you"})
#: States that hold their session (a new start is 409 ``in_flight``).
HOLDING = frozenset({"ready", "running", "waiting_you", "paused"})
UNFINISHED = frozenset(
    {"grounded", "ready", "running", "waiting_you", "paused", "halted"}
)
#: How a chain built on a session takes off (``flight.start_on``):
#: ``prompt`` — on Run or the session's next prompt; ``run`` — only on Run;
#: ``now`` — at once (today's behaviour; never stored as ready).
START_ON = ("prompt", "run", "now")
#: Who took a ready flight off (history ``took_off``'s ``by``).
TOOK_OFF_BY = ("run", "prompt")
#: A ready flight that took off on a prompt waits for that prompt's turn to
#: start this long; a turn that never shows up then counts as over.
AFTER_TURN_START_S = 600.0
#: An agent stop that counts as the prompt's own turn says so.
YOUR_PROMPT = "your prompt"
FINAL = frozenset({"done", "cancelled"})
STEP_STATES = ("pending", "running", "waiting_you", "done", "skipped", "failed")
HISTORY_EVENTS = (
    "started",
    "done",
    "failed",
    "skipped",
    "you",
    "halted",
    "paused",
    "resumed",
    "jumped",
    "added",
    "edited",
    "removed",
    "moved",
    "halted_at",
    "attached",
    "looped",
    "took_off",
    # A side note on a stop (a Verify stop's results posted to the PR, or why
    # they were not).
    "noted",
)
ON_FAIL = ("halt", "agent", "skip", "you")
TRIGGER_KINDS = (
    "manual",
    "ticket",
    "pr",
    "issue",
    "schedule",
    "main_push",
    "main_red",
    "hook",
)
#: The triggers that watch a repository's default branch (``trigger.repo``
#: required): see backend.web.core.flight_triggers.
MAIN_TRIGGERS = ("main_push", "main_red")
#: ``trigger.quiet_minutes`` when a plan names none: no re-fire inside it.
TRIGGER_QUIET_MINUTES = 60
_HOOK_TOKEN_RE = re.compile(r"^[a-f0-9]{32}$")
SUBJECT_KINDS = ("ticket", "pr", "issue", "schedule", "manual")
#: Who started a flight (``by``), besides ``agent:<title>``: the user, an
#: intake, a schedule, or one of the round-15 triggers by name.
BY_KINDS = ("user", "intake", "schedule", "main_push", "main_red", "hook")
SHIP_LANES = ("commit", "push", "pr", "merge")
VERIFY_WHO = ("agent", "you", "both")
#: When a Verify stop's check may start (docs/flights.md "Verify stops"):
#: right away, once the work has reached the environment's branch (+ its
#: deploy minutes), or N minutes after the stop before finished.
VERIFY_READY = ("now", "on_branch", "after_prev")
#: ``where`` names: "branch" (this branch's own code) or an environment's name.
VERIFY_WHERE_BRANCH = "branch"
_VERIFY_WHERE_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
#: What a Verify stop does when its check needs a person (``ask``): "here" —
#: the route waits at the stop (as always); "end" — the stop is done, the
#: person's checks are OWED on the flight (``flight.owed``) and asked for
#: once, before the route finishes (docs/flights.md "Verify stops").
VERIFY_ASK = ("here", "end")
#: The title of the perch a route adds at its end for the checks it owes.
OWED_PERCH_TITLE = "Your checks"
#: A join waits for every live child of the session, or only the workers the
#: nearest split before it spawned.
JOIN_OF = ("all", "spawned")
JOIN_ON_FAILED = ("halt", "continue")
#: At most this many workers per split (``wait_for_session``'s target cap).
MAX_SPLIT = 20

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_HHMM_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class PlanError(ValueError):
    """A plan (or step) that cannot be stored: ``field`` names the culprit
    (``steps[2].config.lane``) so the editor can point at it."""

    def __init__(self, message: str, field: str = "", code: str = "bad_step") -> None:
        super().__init__(message)
        self.message = message
        self.field = field
        # The machine word a route answers with (``bad_step``; a refused
        # parallel grouping is ``not_parallel_safe``).
        self.code = code


class FlightError(Exception):
    """A flight operation refused: ``status`` + the machine word in
    ``error`` (``in_flight``, ``not_waiting``…) + a sentence in ``detail``."""

    def __init__(self, error: str, status: int = 400, detail: str = "") -> None:
        super().__init__(detail or error)
        self.error = error
        self.status = status
        self.detail = detail or error


# --------------------------------------------------------------------------- #
# The step registry (served by GET /api/flights/kinds)
# --------------------------------------------------------------------------- #
def _f(
    name,
    type_,
    label,
    default=None,
    options=None,
    placeholder=None,
    dynamic=None,
    option_labels=None,
) -> dict:
    """One ``fields`` row. ``dynamic`` (a select whose options the editor
    fills from the line, e.g. ``"stops_before"``: the Loop's ``back_to``)
    rides through :func:`kinds_dto` unchanged; ``option_labels`` (option ->
    words) lets a select say more than its value."""
    out = {"name": name, "type": type_, "label": label}
    if options is not None:
        out["options"] = list(options)
    if option_labels is not None:
        out["option_labels"] = dict(option_labels)
    if default is not None:
        out["default"] = default
    if placeholder is not None:
        out["placeholder"] = placeholder
    if dynamic is not None:
        out["dynamic"] = str(dynamic)
    return out


#: kind -> {label, actor, summary, fields, default_title}. The editor's palette
#: and forms are driven by this, so a field added here shows up in the UI.
STEP_KINDS: Dict[str, dict] = {
    "agent": {
        "label": "Agent",
        "actor": "robot",
        "summary": "Give the session's agent a prompt and wait until its turn has settled.",
        "default_title": "Agent works",
        "fields": [
            _f(
                "prompt",
                "textarea",
                "Prompt",
                default="",
                placeholder="What should the agent do? {ticket} {pr} {branch} {subject} are filled in.",
            ),
            _f("fresh", "bool", "Start a new session for this stop", default=False),
            _f("join", "bool", "Wait for its workers", default=True),
            _f(
                "program",
                "text",
                "CLI for a fresh session (empty = the same)",
                default="",
            ),
            _f(
                "model",
                "text",
                "Model for a fresh session (empty = the same)",
                default="",
            ),
        ],
    },
    "split": {
        "label": "Split",
        "actor": "robot",
        "summary": "Spawn workers in parallel, one per prompt — follow it with a Join.",
        "default_title": "Split",
        "fields": [
            _f(
                "prompts",
                "textarea",
                "Prompts (one worker per line)",
                default="",
                placeholder="Each line is one worker's task. {index} and {n} are filled in.",
            ),
            _f("count", "int", "Workers (when there is one prompt)", default=1),
            _f("model", "text", "Model (empty = the CLI's default)", default=""),
            _f(
                "fence_only",
                "text",
                "Each worker may only change (comma-separated paths)",
                default="",
                placeholder="src/api/, tests/api/",
            ),
            _f("report_back", "bool", "Workers report back when done", default=True),
        ],
    },
    "join": {
        "label": "Join",
        "actor": "robot",
        "summary": "Wait until every worker has finished.",
        "default_title": "Join",
        "fields": [
            _f("of", "select", "Wait for", default="all", options=JOIN_OF),
            _f(
                "on_failed",
                "select",
                "When a worker failed",
                default="halt",
                options=JOIN_ON_FAILED,
            ),
        ],
    },
    "ship": {
        "label": "Ship",
        "risk": ["remote"],
        "actor": "robot",
        "summary": "Commit, push, open the PR or merge it when green — as far as you pick.",
        "default_title": "Push",
        "fields": [
            _f(
                "lane",
                "select",
                "Carries the work to",
                default="push",
                options=SHIP_LANES,
            ),
            _f(
                "ask_first",
                "bool",
                "Ask me before it leaves the machine",
                default=False,
            ),
            _f("message", "text", "Commit message hint", default=""),
        ],
    },
    "verify": {
        "label": "Verify",
        "actor": "robot",
        # The stop picker's blurb (docs/behaviors.md §5, docs/vision/verify.md):
        # Verify is a stop on the route, not a place.
        "summary": "The session's agent verifies its own work and shows its evidence; anything only you can check waits for you.",
        "default_title": "Verify",
        # A failed behavior HALTS the route (the owner: "I kind of like the
        # halt thing") — Retry · Skip · Let the agent fix it on its card.
        "default_on_fail": "halt",
        # Where / ready when / who / notes / post to the PR (docs/flights.md
        # "Verify stops"). `where` is text: the repo's environments are not
        # known statically, so the editor offers them itself.
        "fields": [
            _f(
                "where",
                "text",
                "Where",
                default=VERIFY_WHERE_BRANCH,
                placeholder="branch or an environment name",
            ),
            _f(
                "ready",
                "select",
                "Ready when",
                default="now",
                options=VERIFY_READY,
                option_labels={
                    "now": "Right away",
                    "on_branch": "When it reaches the environment's branch",
                    "after_prev": "Minutes after the stop before",
                },
            ),
            _f("ready_minutes", "int", "Minutes", default=0),
            _f(
                "who",
                "select",
                "Who checks",
                default="both",
                options=("both", "agent", "you"),
                option_labels={
                    "both": "Agent, then me",
                    "agent": "Agent only — it attempts every step itself and "
                    "shows its evidence; the route waits on you only if "
                    "something ends blocked or failed",
                    "you": "Agent, then my sign-off",
                },
            ),
            _f(
                "ask",
                "select",
                "When it needs you",
                default="here",
                options=VERIFY_ASK,
                option_labels={
                    "here": "Wait here",
                    "end": "Carry on, ask me at the end",
                },
            ),
            _f("notes", "textarea", "Notes for this check", default=""),
            _f("post_to_pr", "bool", "Post the results to the PR", default=False),
        ],
    },
    "you": {
        "label": "Wait for me",
        "actor": "you",
        "summary": "The route waits until you are done: it asks you to do something and carries on when you press Done.",
        "default_title": "Check it",
        "fields": [
            _f(
                "text",
                "textarea",
                "What to do",
                default="",
                placeholder="Look over the PR",
            ),
            _f("items", "textarea", "Things to tick off (one per line)", default=""),
            _f("notify", "bool", "Notify me", default=True),
        ],
    },
    "wait": {
        "label": "Wait",
        "actor": "robot",
        "summary": "Wait a while (seconds, minutes or hours), or until a time of day.",
        "default_title": "Wait",
        "fields": [
            _f("seconds", "duration", "How long", default=600),
            _f("until", "text", "Or until (HH:MM)", default="", placeholder="18:00"),
        ],
    },
    "reviews": {
        "label": "Reviews settle",
        "actor": "robot",
        "summary": "Send each batch of new review comments to the agent and push, until the PR goes quiet.",
        "default_title": "Reviews settle",
        "fields": [
            _f("quiet_minutes", "int", "Quiet for (minutes)", default=10),
            _f("max_rounds", "int", "At most this many rounds", default=5),
            _f("include_bots", "bool", "Include bot reviewers", default=True),
            _f(
                "require_reviewer",
                "text",
                "Wait for this reviewer (empty = nobody)",
                default="",
                placeholder="e.g. coderabbit",
            ),
            _f(
                "reviewer_wait_minutes",
                "int",
                "Give that reviewer (minutes)",
                default=10,
            ),
            # Superseded: every request gets a reply now, declined or not
            # (docs/pr-review-rounds.md). Still parsed so old plans load.
            _f(
                "reply_declined",
                "bool",
                "Reply on the PR to comments it declines (always on now)",
                default=False,
            ),
            _f(
                "each_round",
                "textarea",
                "Also, every round",
                default="",
                placeholder="e.g. re-run your code review on this round's "
                "changes before the push",
            ),
        ],
    },
    "checks": {
        "label": "CI checks",
        "actor": "robot",
        "summary": "Wait for the PR's CI checks to pass; a failing check fails the stop.",
        "default_title": "CI checks",
        "fields": [_f("timeout_minutes", "int", "Give up after (minutes)", default=60)],
    },
    "command": {
        "label": "Command",
        "actor": "robot",
        "summary": "Run a shell command in the session's folder; a non-zero exit fails the stop.",
        "default_title": "Run a command",
        "fields": [
            _f("command", "textarea", "Command", default="", placeholder="make test"),
            _f("timeout_minutes", "int", "Give up after (minutes)", default=30),
        ],
    },
    "ticket": {
        "label": "Ticket",
        "risk": ["remote"],
        "actor": "robot",
        "summary": "Move the route's ticket and/or comment on it (skipped without a ticket).",
        "default_title": "Ticket: update",
        "fields": [
            _f(
                "state",
                "text",
                "Move to state (its exact name or id; empty = comment only)",
                default="",
                placeholder="Done",
            ),
            _f("comment", "textarea", "Comment", default=""),
        ],
    },
    "notify": {
        "label": "Notify",
        "actor": "robot",
        "summary": "Send a notification to your phone and the bell; never waits.",
        "default_title": "Notify me",
        "fields": [_f("text", "textarea", "Message", default="")],
    },
}
#: Kinds that need the flight's session to exist (and not be paused).
SESSION_KINDS = frozenset(
    {"agent", "ship", "verify", "reviews", "checks", "command", "split", "join"}
)
#: Kinds that type into the session's agent (the driver wakes it first).
AGENT_KINDS = frozenset({"agent", "reviews"})
#: Session kinds a FREE chain (no session, a folder) still runs: a command
#: runs in the folder, a Loop that repeats earlier stops needs nothing.
FOLDER_KINDS = frozenset({"command", "loop"})


#: The palette's grouping (docs/flights.md "Round 15"): work (the agent and
#: what judges its work), ship (the way to main), outside (the world beyond
#: the worktree), people (perches), flow (one chain driving another: the
#: Handoff). A plug-in names its own in ``spec``.
_FAMILY = {
    "agent": "work",
    "split": "work",
    "join": "work",
    "command": "work",
    "ship": "ship",
    "checks": "ship",
    "reviews": "ship",
    "wait": "outside",
    "notify": "outside",
    "ticket": "outside",
    "you": "people",
    "verify": "people",
}
FAMILIES = ("work", "ship", "outside", "people", "flow")


def kinds_dto() -> dict:
    """The ``GET /api/flights/kinds`` payload."""
    out = []
    for kind, spec in STEP_KINDS.items():
        out.append(
            {
                "kind": kind,
                "label": spec["label"],
                "actor": spec["actor"],
                "summary": spec["summary"],
                "fields": copy.deepcopy(spec["fields"]),
                "default_title": spec["default_title"],
                "risk": list(spec.get("risk") or []),
                "family": spec.get("family") or _FAMILY.get(kind, "outside"),
                "default_on_fail": spec.get("default_on_fail") or "halt",
                "parallel_safe": parallel_safe(kind),
                "can_fail": can_fail(kind),
                # Waits for the route's session (:func:`_session_hold`): with
                # that session closed, Retry only waits — Run again reopens it.
                "needs_session": kind in SESSION_KINDS,
            }
        )
    return {"kinds": out, "on_fail": list(ON_FAIL)}


#: Kinds that never fail: a Wait for me only waits for the person's Done (its
#: on_fail is forced to halt, :func:`_step`), a Wait only counts down
#: (:func:`_judge_wait` is done or waiting). Their stop dialog offers no "If
#: it fails" (docs/flights.md "Kinds").
NEVER_FAILS = frozenset({"you", "wait"})


def can_fail(kind: str) -> bool:
    """Whether a step of ``kind`` can fail (and so whether its ``on_fail``
    means anything). A plug-in kind says so with ``spec["can_fail"]``."""
    if kind in NEVER_FAILS:
        return False
    plug = _kinds.get(kind)
    if plug is not None and plug.spec.get("can_fail") is False:
        return False
    return True


# --------------------------------------------------------------------------- #
# Parallel stops (docs/flights.md "Round 20 … B. Parallel stops")
# --------------------------------------------------------------------------- #
#: Kinds that never run side by side: they use the session's agent (agent,
#: reviews, verify's agent half, a Loop's prompt mode) or its worktree lanes
#: (ship, sync, land), or they ARE the flight's own fan-out (split, join).
#: A plug-in that types to the agent (``Kind.types_to_agent``, a Judge) or
#: sets ``spec["parallel_safe"] = False`` is refused too.
NOT_PARALLEL = frozenset(
    {"agent", "ship", "reviews", "verify", "split", "join", "land", "sync", "loop"}
)
NOT_PARALLEL_HINT = "use a Split for agents"
_PARALLEL_RE = re.compile(r"^p_[A-Za-z0-9]{1,16}$")


def parallel_safe(kind: str) -> bool:
    """Whether a step of ``kind`` may sit in a parallel group."""
    if kind in NOT_PARALLEL or kind not in STEP_KINDS:
        return False
    plug = _kinds.get(kind)
    if plug is not None and (
        plug.types_to_agent or plug.spec.get("parallel_safe") is False
    ):
        return False
    return True


def not_parallel_safe(kind: str, field: str = "step.parallel") -> PlanError:
    """The 400 ``not_parallel_safe`` refusal naming ``kind``."""
    label = (STEP_KINDS.get(kind) or {}).get("label") or kind
    return PlanError(
        "%s can't run in parallel — %s" % (label, NOT_PARALLEL_HINT),
        field,
        code="not_parallel_safe",
    )


def _normalize_parallel(raw) -> Optional[dict]:
    """A step's ``parallel`` — ``{id}`` (``p_<hex>``) — or None."""
    if not isinstance(raw, dict):
        return None
    pid = _text(raw.get("id"), 40)
    return {"id": pid} if _PARALLEL_RE.match(pid) else None


def parallel_id(step: Optional[dict]) -> str:
    return str(((step or {}).get("parallel") or {}).get("id") or "")


def _tidy_parallel(steps: List[dict]) -> None:
    """Groups are RUNS of consecutive steps sharing a ``parallel`` id: a run
    of one is no group (its ``parallel`` goes); a second run reusing an id an
    earlier run has is given an id of its own (derived, so a read never
    changes it twice). In place."""
    seen: set = set()
    i, n = 0, len(steps)
    while i < n:
        pid = parallel_id(steps[i])
        if not pid:
            i += 1
            continue
        j = i + 1
        while j < n and parallel_id(steps[j]) == pid:
            j += 1
        if j - i < 2:
            steps[i].pop("parallel", None)
        else:
            if pid in seen:
                k = 0
                while True:
                    new = (
                        "p_"
                        + hashlib.sha1(("%s:%d:%d" % (pid, i, k)).encode()).hexdigest()[
                            :6
                        ]
                    )
                    if new not in seen:
                        break
                    k += 1
                for s in steps[i:j]:
                    s["parallel"] = {"id": new}
                pid = new
            seen.add(pid)
        i = j


def group_span(steps: Sequence[dict], i: int) -> Tuple[int, int]:
    """``(lo, hi)``: the parallel group holding step ``i`` (``hi`` exclusive);
    ``(i, i + 1)`` for a step of its own."""
    pid = parallel_id(steps[i]) if 0 <= i < len(steps) else ""
    if not pid:
        return i, i + 1
    lo, hi = i, i + 1
    while lo > 0 and parallel_id(steps[lo - 1]) == pid:
        lo -= 1
    while hi < len(steps) and parallel_id(steps[hi]) == pid:
        hi += 1
    return lo, hi


def _passed(ss: dict) -> bool:
    """A group member the flight no longer waits for: done, skipped, or
    failed and moved on past (``on_fail: skip``)."""
    return ss["state"] in ("done", "skipped") or (
        ss["state"] == "failed" and bool(ss["detail"].get("moved_on"))
    )


def current_group(flight: dict) -> Tuple[int, int]:
    """The cursor's group span (``(c, c + 1)`` for a lone step)."""
    return group_span(flight["steps"], flight["cursor"])


def open_members(flight: dict) -> List[int]:
    """The indices the driver works this pass: every member of the cursor's
    parallel group not yet passed, or just the cursor for a lone step (none
    past the end)."""
    steps = flight["steps"]
    c = flight["cursor"]
    if not 0 <= c < len(steps):
        return []
    lo, hi = group_span(steps, c)
    if hi - lo < 2:
        return [c]
    return [
        k for k in range(lo, hi) if not _passed(flight["step_states"][steps[k]["id"]])
    ]


def member_view(flight: dict, i: int) -> dict:
    """``flight`` as seen from member ``i`` of its current group: a shallow
    copy whose ``cursor`` is ``i`` (steps, states and history shared), for
    :func:`next_action`, the driver's ``observe`` and ``_perform``."""
    if flight["cursor"] == i:
        return flight
    return dict(flight, cursor=i)


def _group_state(flight: dict) -> None:
    """A flight in the air at a parallel group waits on you while any open
    member does, else runs."""
    if flight["state"] not in ACTIVE:
        return
    lo, hi = current_group(flight)
    if hi - lo < 2:
        return
    waiting = any(
        flight["step_states"][flight["steps"][k]["id"]]["state"] == "waiting_you"
        for k in range(lo, hi)
    )
    flight["state"] = "waiting_you" if waiting else "running"


def apply_at(flight: dict, i: int, action: dict, now: float) -> dict:
    """:func:`apply` for member ``i`` of the cursor's parallel group (just
    :func:`apply` for the cursor of a lone step): the verdict lands on that
    member's own state; the cursor stays on the group's first member until
    every member is passed."""
    lo, hi = current_group(flight)
    if hi - lo < 2 or not lo <= i < hi:
        return apply(flight, action, now)
    view = dict(flight, cursor=i)
    apply(view, action, now)
    if lo <= view["cursor"] < hi:
        view["cursor"] = lo
    flight.update(view)
    _group_state(flight)
    return flight


def waiting_step(flight: dict) -> Optional[dict]:
    """The step a waiting flight waits on you at: the first member of the
    current group parked on you, else the current step."""
    lo, hi = current_group(flight)
    for k in range(lo, min(hi, len(flight["steps"]))):
        if flight["step_states"][flight["steps"][k]["id"]]["state"] == "waiting_you":
            return flight["steps"][k]
    return _current(flight)


# --------------------------------------------------------------------------- #
# Normalisers (one for a POSTed plan, a describe answer and a stored file)
# --------------------------------------------------------------------------- #
def _text(value, limit: int = MAX_TEXT) -> str:
    return str(value if value is not None else "").replace("\x00", "").strip()[:limit]


def _int(value, default: int, lo: int, hi: int) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError, OverflowError):  # OverflowError: inf
        return default
    return max(lo, min(hi, n))


def _float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _bool(value, default: bool) -> bool:
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _items(value) -> List[str]:
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        return []
    out = [_text(v, 500) for v in value]
    return [v for v in out if v][:40]


def _verify_config(c: dict, strict: bool, at: str) -> dict:
    """A Verify stop's config (docs/flights.md "Verify stops"). An old
    ``wait_live`` reads as where/ready: true → live, on_branch; false →
    branch, now (it is never written back)."""
    who = _text(c.get("who"), 8).lower() or "both"
    if who not in VERIFY_WHO:
        if strict:
            raise PlanError("who is agent, you or both", at + ".who")
        who = "both"
    legacy = _bool(c.get("wait_live"), False)
    where = _text(c.get("where"), 64).lower()
    if not where:
        where = "live" if legacy else VERIFY_WHERE_BRANCH
    elif not _VERIFY_WHERE_RE.match(where):
        if strict:
            raise PlanError(
                "where is branch or an environment's name (letters, digits, - and _)",
                at + ".where",
            )
        where = VERIFY_WHERE_BRANCH
    ready = _text(c.get("ready"), 16).lower()
    if not ready:
        ready = "on_branch" if legacy and where != VERIFY_WHERE_BRANCH else "now"
    elif ready not in VERIFY_READY:
        if strict:
            raise PlanError("ready is now, on_branch or after_prev", at + ".ready")
        ready = "now"
    if where == VERIFY_WHERE_BRANCH and ready == "on_branch":
        # This branch's own code is there already.
        ready = "now"
    raw_min = c.get("ready_minutes")
    minutes = _int(raw_min, 0, 0, 1440)
    if strict and raw_min not in (None, ""):
        try:
            ok = 0 <= int(raw_min) <= 1440
        except (TypeError, ValueError, OverflowError):
            ok = False
        if not ok:
            raise PlanError("ready_minutes is 0 to 1440", at + ".ready_minutes")
    ask = _text(c.get("ask"), 8).lower() or "here"
    if ask not in VERIFY_ASK:
        if strict:
            raise PlanError("ask is here or end", at + ".ask")
        ask = "here"
    return {
        "where": where,
        "ready": ready,
        "ready_minutes": minutes,
        "who": who,
        "ask": ask,
        "notes": _text(c.get("notes"), 2000),
        "post_to_pr": _bool(c.get("post_to_pr"), False),
    }


#: Older spellings a kind still READS (never writes back): allowed in a
#: strict config on top of the kind's fields and what it stores.
_LEGACY_OPTIONS = {
    "verify": ("wait_live",),
    "wait": ("minutes",),
    "loop": ("every_minutes",),
}
_TRUE_WORDS = ("1", "true", "yes", "on")
_FALSE_WORDS = ("0", "false", "no", "off")


def _step_config(kind: str, raw: dict, strict: bool, where: str) -> dict:
    """``raw`` coerced to ``kind``'s config, raising :class:`PlanError` (in
    strict mode) for the few things that make a step meaningless — and, in
    strict mode, for any option the stop would silently change: an unknown
    key, a number out of range or not a number, a true/false that is
    neither, a choice that is not one of its choices (:func:`_check_options`).
    Lenient mode (a stored or synced plan) coerces as it always has."""
    config = _step_config_body(kind, raw, strict, where)
    if strict:
        _check_options(kind, raw if isinstance(raw, dict) else {}, config, where)
    return config


def _option_value(value) -> str:
    text = repr(value) if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= 40 else text[:39] + "…"


def _check_options(kind: str, raw: dict, config: dict, where: str) -> None:
    """Refuse (:class:`PlanError` naming the stop's kind, the option, what was
    wrong and what is allowed) what :func:`_step_config_body` would have
    quietly dropped, clamped or defaulted."""
    spec = STEP_KINDS.get(kind) or {}
    label = str(spec.get("label") or kind)
    # "on a CI checks stop" / "on an Agent stop"
    label = ("n " if label[:1].lower() in "aeiou" else " ") + label
    fields = {f["name"]: f for f in spec.get("fields") or []}
    allowed = set(fields) | set(config) | set(_LEGACY_OPTIONS.get(kind, ()))
    unknown = sorted(str(k) for k in raw if str(k) not in allowed)
    if unknown:
        raise PlanError(
            "unknown option %r on a%s stop — it has: %s"
            % (unknown[0], label, ", ".join(fields) or "no options"),
            "%s.%s" % (where, unknown[0]),
        )
    for name, f in fields.items():
        value = raw.get(name)
        if value is None or value == "":
            continue
        at = "%s.%s" % (where, name)
        if f["type"] == "int":
            ok = not isinstance(value, bool)
            n = 0
            if ok:
                try:
                    n = int(value)  # 15.7 reads as 15, as it always has
                except (TypeError, ValueError, OverflowError):
                    ok = False
            if not ok:
                raise PlanError(
                    "%s on a%s stop must be a whole number (got %s)"
                    % (name, label, _option_value(value)),
                    at,
                )
            got = config.get(name)
            if isinstance(got, int) and not isinstance(got, bool) and got != n:
                raise PlanError(
                    "%s on a%s stop must be %s %d (got %d)"
                    % (name, label, "at most" if got < n else "at least", got, n),
                    at,
                )
        elif f["type"] == "bool":
            if isinstance(value, bool) or (isinstance(value, int) and value in (0, 1)):
                continue
            if isinstance(value, str) and value.strip().lower() in (
                _TRUE_WORDS + _FALSE_WORDS
            ):
                continue
            raise PlanError(
                "%s on a%s stop is true or false (got %s)"
                % (name, label, _option_value(value)),
                at,
            )
        elif f["type"] == "select" and f.get("options") and not f.get("dynamic"):
            options = [str(o) for o in f["options"]]
            if str(value).strip().lower() not in [o.lower() for o in options]:
                raise PlanError(
                    "%s on a%s stop is one of %s (got %s)"
                    % (name, label, ", ".join(options), _option_value(value)),
                    at,
                )


def _step_config_body(kind: str, raw: dict, strict: bool, where: str) -> dict:
    """:func:`_step_config` without the strict option checks."""
    c = raw if isinstance(raw, dict) else {}
    if kind == "agent":
        return {
            "prompt": _text(c.get("prompt")),
            "fresh": _bool(c.get("fresh"), False),
            "join": _bool(c.get("join"), True),
            "program": _text(c.get("program"), 100),
            "model": _text(c.get("model"), 200),
        }
    if kind == "split":
        prompts = c.get("prompts")
        if isinstance(prompts, list):
            prompts = "\n".join(str(p) for p in prompts)
        prompts = _text(prompts)
        if not prompts.strip() and strict:
            raise PlanError(
                "a Split stop needs at least one prompt", where + ".prompts"
            )
        return {
            "prompts": prompts,
            "count": _int(c.get("count"), 1, 1, MAX_SPLIT),
            "model": _text(c.get("model"), 200),
            "fence_only": _text(c.get("fence_only"), 2000),
            "report_back": _bool(c.get("report_back"), True),
        }
    if kind == "join":
        of = _text(c.get("of"), 16).lower() or "all"
        if of not in JOIN_OF:
            if strict:
                raise PlanError("of is all or spawned", where + ".of")
            of = "all"
        on_failed = _text(c.get("on_failed"), 16).lower() or "halt"
        if on_failed not in JOIN_ON_FAILED:
            if strict:
                raise PlanError("on_failed is halt or continue", where + ".on_failed")
            on_failed = "halt"
        return {"of": of, "on_failed": on_failed}
    if kind == "ship":
        lane = _text(c.get("lane"), 16).lower() or "push"
        if lane not in SHIP_LANES:
            if strict:
                raise PlanError(
                    "a ship step goes to commit, push, pr or merge", where + ".lane"
                )
            lane = "push"
        return {
            "lane": lane,
            "ask_first": _bool(c.get("ask_first"), False),
            "message": _text(c.get("message"), 500),
        }
    if kind == "verify":
        return _verify_config(c, strict, where)
    if kind == "you":
        return {
            "text": _text(c.get("text")),
            "items": _items(c.get("items")),
            "notify": _bool(c.get("notify"), True),
        }
    if kind == "wait":
        until = _text(c.get("until"), 5)
        if until and not _HHMM_RE.match(until):
            if strict:
                raise PlanError("Until is a time of day, like 18:00", where + ".until")
            until = ""
        # How long, in SECONDS (2026-11-02: the owner wants seconds and hours,
        # not only minutes); an older `minutes` still reads. `minutes` stays in
        # the config (rounded up) for readers that only know it.
        seconds = _int(c.get("seconds"), 0, 0, 60 * 60 * 24 * 14)
        if strict and c.get("seconds") not in (None, ""):
            try:
                ok = 0 <= int(c["seconds"]) <= 60 * 60 * 24 * 14
            except (TypeError, ValueError, OverflowError):
                ok = False
            if not ok:
                raise PlanError(
                    "seconds on a Wait stop is 0 to 1209600 (14 days), got %s"
                    % _option_value(c["seconds"]),
                    where + ".seconds",
                )
        if seconds <= 0:
            seconds = _int(c.get("minutes"), 0, 0, 60 * 24 * 14) * 60
        if not until and seconds <= 0:
            if strict and (
                c.get("seconds") not in (None, "") or c.get("minutes") not in (None, "")
            ):
                raise PlanError(
                    "a Wait stop waits at least one second", where + ".seconds"
                )
            seconds = 600
        if until:
            seconds = 0
        return {"seconds": seconds, "minutes": -(-seconds // 60), "until": until}
    if kind == "reviews":
        return {
            "quiet_minutes": _int(c.get("quiet_minutes"), 10, 1, 24 * 60),
            "max_rounds": _int(c.get("max_rounds"), 5, 1, 50),
            "include_bots": _bool(c.get("include_bots"), True),
            "require_reviewer": _text(c.get("require_reviewer"), 100),
            "reviewer_wait_minutes": _int(
                c.get("reviewer_wait_minutes"), 10, 1, 24 * 60
            ),
            "reply_declined": _bool(c.get("reply_declined"), False),
            "each_round": _text(c.get("each_round"), MAX_EACH_ROUND),
        }
    if kind == "checks":
        return {"timeout_minutes": _int(c.get("timeout_minutes"), 60, 1, 24 * 60)}
    if kind == "command":
        cmd = _text(c.get("command"), 4000)
        if not cmd and strict:
            raise PlanError("a Command stop needs a command", where + ".command")
        return {
            "command": cmd,
            "timeout_minutes": _int(c.get("timeout_minutes"), 30, 1, 24 * 60),
        }
    if kind == "ticket":
        return {"state": _text(c.get("state"), 200), "comment": _text(c.get("comment"))}
    if kind == "notify":
        out = {"text": _text(c.get("text"), 1000)}
        # Where the note leads (a URL or an app path; placeholders filled at
        # send time, e.g. Start right's "{proof}"). Not on the stop's form.
        link = _text(c.get("link"), 500)
        if link:
            out["link"] = link
        return out
    plug = _kinds.get(kind)
    if plug is not None:
        return plug.config(c, strict, where)
    return {}


def _normalize_group(raw) -> Optional[dict]:
    """A step's ``group`` — the stop with sub-steps it belongs to (docs/flights.md
    "Groups"): ``{id, name, plan_id}``, or None when its id or name is empty.
    Never refuses, strict or not: a group is a label on the board."""
    if not isinstance(raw, dict):
        return None
    gid = _text(raw.get("id"), 40)
    name = _text(raw.get("name"), 80)
    if not gid or not name:
        return None
    return {"id": gid, "name": name, "plan_id": _text(raw.get("plan_id"), 64)}


#: How far a stop's ``pos`` may sit from its chain's origin (plane px).
MAX_POS = 100000


def _normalize_pos(raw) -> Optional[dict]:
    """A step's ``pos`` (docs/flights.md "Round 18: Free positions"): ``{x, y}``
    as ints, rounded and clamped to ±:data:`MAX_POS`; None (dropped, never an
    error) for anything but two finite numbers."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for key in ("x", "y"):
        v = raw.get(key)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if not math.isfinite(v):
            return None
        out[key] = max(-MAX_POS, min(MAX_POS, int(round(v))))
    return out


def normalize_step(
    raw,
    index: int = 0,
    strict: bool = True,
    taken=None,
    config_strict: Optional[bool] = None,
) -> Optional[dict]:
    """One step coerced to ``{id, kind, title, config, on_fail}`` plus
    ``halt: True`` on a halt point (omitted when false), ``group`` on a
    sub-step of a compound stop (omitted when it has none), ``pos`` (its
    free position on the Sky, :func:`_normalize_pos`; omitted when unset) and
    ``parallel: {id}`` on a member of a parallel group (round 20; a kind
    that is not :func:`parallel_safe` is refused strictly, dropped leniently).

    Strict (a POSTed plan, a describe answer): raises :class:`PlanError`. Lenient
    (a stored file): returns None for a step that cannot be a step. ``taken``
    is the set of ids already used in this plan — a duplicate gets a new id.
    """
    where = "steps[%d]" % index
    if not isinstance(raw, dict):
        if strict:
            raise PlanError("a step is an object", where)
        return None
    kind = _text(raw.get("kind"), 16).lower()
    if kind not in STEP_KINDS:
        if strict:
            raise PlanError(
                "unknown step kind %r — one of %s" % (kind, ", ".join(STEP_KINDS)),
                where + ".kind",
            )
        return None
    # The config may be checked more gently than the shape (a block on the
    # ground: its kind must be real, its prompts may still be empty).
    cstrict = strict if config_strict is None else config_strict
    config = _step_config(kind, raw.get("config"), cstrict, where + ".config")
    on_fail = _text(raw.get("on_fail"), 8).lower() or str(
        STEP_KINDS[kind].get("default_on_fail") or "halt"
    )
    if on_fail not in ON_FAIL:
        if strict:
            raise PlanError("on_fail is halt, agent, skip or you", where + ".on_fail")
        on_fail = "halt"
    if kind == "you":
        on_fail = "halt"  # a you step cannot fail
    halt = raw.get("halt")
    if halt is not None and not isinstance(halt, bool):
        if strict:
            raise PlanError("halt is true or false", where + ".halt")
        halt = _bool(halt, False)
    taken = taken if taken is not None else set()
    sid = _text(raw.get("id"), 32)
    if not _ID_RE.match(sid) or sid in taken:
        n = index + 1
        while "s%d" % n in taken:
            n += 1
        sid = "s%d" % n
    taken.add(sid)
    title = _text(raw.get("title"), 120) or _default_title(kind, config)
    if kind == "ship" and title in _LANE_LABEL.values():
        # A Push stop's name follows where it carries the work to until the
        # person renames it (judge 7 newcomer 8): "Push" set to pr is "Open PR".
        title = _default_title(kind, config)
    step = {
        "id": sid,
        "kind": kind,
        "title": title,
        "config": config,
        "on_fail": on_fail,
    }
    if halt:
        step["halt"] = True
    group = _normalize_group(raw.get("group"))
    if group is not None:
        step["group"] = group
    when = _normalize_when(raw.get("when"), strict, where)
    if when:
        step["when"] = when
    pos = _normalize_pos(raw.get("pos"))
    if pos is not None:
        step["pos"] = pos
    par = _normalize_parallel(raw.get("parallel"))
    if par is not None:
        if parallel_safe(kind):
            step["parallel"] = par
        elif strict:
            raise not_parallel_safe(kind, where + ".parallel")
    return step


def _normalize_when(raw, strict: bool, where: str) -> str:
    """A step's ``when`` (docs/flights.md "Round 15") in its canonical
    spelling, "" when none. Strict: a bad one is ``PlanError(message,
    where + ".when")``; lenient: it is dropped."""
    text = str(raw if raw is not None else "").replace("\x00", "").strip()
    if not text:
        return ""
    try:
        if len(text) > _when.MAX_LEN:
            raise _when.WhenError(
                "when is at most %d characters" % _when.MAX_LEN, _when._HINT
            )
        return _when.canonical(_when.parse(text))
    except _when.WhenError as err:
        if strict:
            raise PlanError(err.message, where + ".when")
        # Kept as written: dropping it would make the stop run unconditionally;
        # the stop halts on it instead (:func:`_when_verdict`).
        return text[: _when.MAX_LEN * 2]


def _default_title(kind: str, config: dict) -> str:
    if kind == "ship":
        return {
            "commit": "Commit",
            "push": "Push",
            "pr": "Open PR",
            "merge": "Merge when green",
        }[config.get("lane") or "push"]
    if kind == "wait":
        if config.get("until"):
            return "Wait until %s" % config["until"]
        return "Wait %s" % duration_word(wait_seconds(config))
    plug = _kinds.get(kind)
    if plug is not None and plug.default_title is not None:
        return (
            str(plug.default_title(config) or "") or STEP_KINDS[kind]["default_title"]
        )
    return STEP_KINDS[kind]["default_title"]


def normalize_steps(
    raw, strict: bool = True, config_strict: Optional[bool] = None
) -> List[dict]:
    """A step list, 1..:data:`MAX_STEPS` long in strict mode."""
    if not isinstance(raw, list):
        if strict:
            raise PlanError("steps is a list", "steps")
        return []
    if strict and not raw:
        raise PlanError("a route needs at least one stop", "steps")
    if strict and len(raw) > MAX_STEPS:
        raise PlanError("a route has at most %d stops" % MAX_STEPS, "steps")
    taken: set = set()
    out = []
    for i, s in enumerate(raw[:MAX_STEPS]):
        step = normalize_step(
            s, i, strict=strict, taken=taken, config_strict=config_strict
        )
        if step is not None:
            if strict and step["kind"] == "land" and i != len(raw) - 1:
                # It closes the session: nothing can fly after it.
                raise PlanError("a Finish stop is the last stop", "steps[%d].kind" % i)
            out.append(step)
    _tidy_parallel(out)
    return out


def _normalize_schedule(raw, strict: bool):
    if raw in (None, "", {}, False):
        return None
    try:
        from backend.web.core import template_schedule as _ts

        return _ts.normalize_schedule(raw)
    except ValueError as err:
        if strict:
            raise PlanError(str(err), "trigger.schedule")
        return None
    except Exception:  # noqa: BLE001 — the schedule module failing is not a plan error
        return raw if isinstance(raw, dict) else None


def _is_repo(path: str) -> bool:
    """Whether ``path`` is a git work tree (a ``.git`` dir, or a worktree's
    ``.git`` file) — cheap, no subprocess: the strict check of
    ``trigger.repo``."""
    try:
        return os.path.isdir(path) and os.path.exists(os.path.join(path, ".git"))
    except OSError:
        return False


def mint_hook_token(plan: dict, previous: Optional[dict] = None) -> None:
    """A ``hook`` trigger's token, in place: the one the client sent, else
    the stored plan's (``previous``: a save that left it out keeps it), else
    a fresh ``token_hex(16)``. Any other kind keeps what it has (switching
    back to hook keeps the URL)."""
    trig = plan.get("trigger") or {}
    if trig.get("token"):
        return
    prev = (previous or {}).get("trigger") or {}
    if prev.get("token"):
        trig["token"] = prev["token"]
    elif trig.get("kind") == "hook":
        trig["token"] = secrets.token_hex(16)


def normalize_plan(raw, strict: bool = True) -> dict:
    """A plan coerced to its stored shape (see docs/flights.md). Strict raises
    :class:`PlanError`; lenient never raises. ``id`` / ``builtin`` /
    ``updated`` are the STORE's to assign — the caller sets them after."""
    if not isinstance(raw, dict):
        if strict:
            raise PlanError("a saved route is an object", "")
        raw = {}
    name = _text(raw.get("name"), 120)
    if not name:
        if strict:
            raise PlanError("a saved route needs a name", "name")
        name = "Untitled route"
    trig = raw.get("trigger") if isinstance(raw.get("trigger"), dict) else {}
    tkind = _text(trig.get("kind"), 16).lower() or "manual"
    if tkind not in TRIGGER_KINDS:
        if strict:
            raise PlanError(
                "trigger is manual, ticket, pr, issue, schedule, main_push, "
                "main_red or hook",
                "trigger.kind",
            )
        tkind = "manual"
    trepo = _text(trig.get("repo"), 1000)
    if tkind in MAIN_TRIGGERS and strict:
        if not trepo:
            raise PlanError("a repository to watch is needed", "trigger.repo")
        if not os.path.isabs(trepo):
            raise PlanError("the repository is an absolute path", "trigger.repo")
        if not _is_repo(trepo):
            raise PlanError("not a git repository: %s" % trepo, "trigger.repo")
    ttoken = _text(trig.get("token"), 64).lower()
    if not _HOOK_TOKEN_RE.match(ttoken):
        ttoken = ""
    sess = raw.get("session") if isinstance(raw.get("session"), dict) else {}
    return {
        "id": _text(raw.get("id"), 64),
        "name": name,
        "description": _text(raw.get("description"), 2000),
        "builtin": bool(raw.get("builtin")),
        "trigger": {
            "kind": tkind,
            "schedule": _normalize_schedule(trig.get("schedule"), strict),
            "paused": _bool(trig.get("paused"), False),
            "repo": trepo,
            "quiet_minutes": _int(
                trig.get("quiet_minutes"), TRIGGER_QUIET_MINUTES, 0, 7 * 24 * 60
            ),
            "token": ttoken,
        },
        "session": {
            "repo_path": _text(sess.get("repo_path"), 1000),
            "program": _text(sess.get("program"), 200),
            "model": _text(sess.get("model"), 200),
            "in_place": _bool(sess.get("in_place"), False),
        },
        "steps": normalize_steps(raw.get("steps"), strict=strict),
        # The route picker (SPEC §7.3): a starred route is a chip, at its
        # place ``order`` (1, 2, 3…) among the starred ones.
        "starred": _bool(raw.get("starred"), False),
        "order": _int(raw.get("order"), 0, 0, MAX_STARRED),
        "updated": _float(raw.get("updated")),
    }


# --------------------------------------------------------------------------- #
# Built-in plans
# --------------------------------------------------------------------------- #
def _s(sid: str, kind: str, title: str, on_fail: str = "halt", **config) -> dict:
    return {
        "id": sid,
        "kind": kind,
        "title": title,
        "config": config,
        "on_fail": on_fail,
    }


_BOT_PR_PROMPT = (
    "This pull request was opened by a bot (a dependency or tooling update). "
    "Read what it changes and the release notes or changelog of every package "
    "it bumps, looking for breaking changes, deprecations and new defaults "
    "that touch this codebase. Search the code for the APIs those notes name. "
    "If something needs adapting, make the smallest change that does it and "
    "commit it on this branch; if nothing does, change nothing. End with one "
    "line saying what the update changes for this project."
)
_RED_MAIN_PROMPT = (
    "The default branch is red: a check on its latest commit is failing. Find "
    "out which check fails and why: read its log, then reproduce the failure "
    "locally. Look at the commits that landed since main was last green and "
    "find the one that broke it. Fix the cause, not the symptom: never skip, "
    "delete or loosen a test to make it pass. Keep the change as small as the "
    "fix allows, and end with one line naming the cause and the commit that "
    "introduced it."
)
_NIGHTLY_PROMPT = (
    "Nightly chores: update this project's dependencies to their latest "
    "versions within the ranges its manifests allow (pip/uv, npm, go, cargo: "
    "whichever it uses), and refresh the lock files. Read the changelog of "
    "anything that moved a minor version or more and adapt the code where an "
    "API changed. Leave major-version bumps out and list them at the end for a "
    "person to decide. Do not change behaviour beyond what an update needs."
)
_NOTES_PROMPT = (
    "Prepare a release. Find the latest release tag and read every commit and "
    "merged pull request since it. Pick the next version by semver: a breaking "
    "change bumps major, a feature minor, fixes only patch. Write the release "
    "notes in the project's own style (its CHANGELOG, else a new section at the "
    "top of CHANGELOG.md) grouped as Breaking, Added, Fixed and Changed, each "
    "line saying what a user notices, not how it was done. Bump the version "
    "wherever the project records it. Do not tag yet."
)
_PUBLISH_PROMPT = (
    "The release pull request is merged. Check out the default branch, pull, "
    "and tag the merge commit with the version from the release notes "
    "(annotated, in the format the earlier tags use), then push the tag. "
    "Publish the release with the notes you wrote (gh release create, or the "
    "project's own release script if it has one) and attach the build "
    "artifacts if the project builds any. End with the release's URL."
)
_REPRODUCE_PROMPT = (
    "Before fixing anything, reproduce the report with a test. Write the "
    "smallest automated test, next to the existing tests for that code, that "
    "fails today because of exactly the bug described, and that will pass "
    "once it is fixed. Run it and confirm it fails for the right reason (the "
    "bug, not a typo or an import error). Do not change any code under test "
    "yet."
)
_MAKE_IT_PASS_PROMPT = (
    "Now fix the bug. Make the failing test you wrote pass by changing the "
    "code under test, not the test. Find the root cause and fix it there, "
    "and check whether the same mistake exists elsewhere. Run the whole test "
    "suite, not just the new test, and keep it green."
)
#: Start right (core.start_right): the stops after the checks the first
#: prompt asked for.
_SR_BUILD_PROMPT = (
    "Now build the feature until the checks you wrote pass. Keep to the three "
    "notes in your first prompt: what it is for, how it looks, and what must "
    "stay safe. Change the checks only if one of them was wrong, and say "
    "which and why. Run the whole test suite, not just your new checks, and "
    "keep it green."
)
_SR_PROOF_PROMPT = (
    "Show that it works, for the person who asked. Write one self-contained "
    "HTML page at .mindflock_proof/index.html in this folder (git ignores "
    "it), in plain words, with exactly these three parts, in this order, "
    "each under its own heading:\n"
    "1. How to try it myself: two or three steps a person can do in a "
    "minute, and what they will see.\n"
    "2. What was checked: the checks you wrote first (and that they failed "
    "before the feature), what the second agent's review found, and what "
    "was fixed after it.\n"
    "3. What changed in the code: a plain-language map of the files you "
    "changed and the idea that ties them together.\n"
    "Before and after screenshots are welcome, not required. Put any "
    "picture or output in the page itself (data: URLs, no outside links or "
    "scripts). Use only made-up sample data, never real names, keys or "
    "tokens."
)
#: The note a finished Start right route sends (bell and phone), linking the
#: page above (``{proof}``, :func:`fill_prompt`).
_SR_DONE_TEXT = "{subject}: finished and checked. See it working."

#: The presets: saved stops of one agent step each (trigger manual), dragged
#: onto a line from the shelf. ``{id: (name, description, prompt)}``.
_PRESETS = {
    "builtin:preset-docs": (
        "Update the docs",
        "Bring the docs in line with what this branch changed.",
        "Read the diff of {branch} against the default branch and find every "
        "piece of documentation it makes wrong or incomplete: the README, the "
        "docs folder, docstrings, CLI help, config references, examples. "
        "Update them to describe the code as it now is, in the style already "
        "there. Add docs for anything new a user can see. Change no code.",
    ),
    "builtin:preset-tests": (
        "Write tests",
        "Cover what this branch changed with tests.",
        "Read the diff of {branch} against the default branch and write tests "
        "for the behaviour it adds or changes, next to the existing tests and "
        "in their style. Cover the edge cases and the failure paths, not just "
        "the happy path. Run the suite and make sure every new test passes; "
        "if one exposes a bug, report it rather than weakening the test.",
    ),
    "builtin:preset-security": (
        "Security pass",
        "Look over this branch's changes for security problems and fix them.",
        "Review the diff of {branch} against the default branch for security "
        "problems: injection (SQL, shell, path), unchecked input, secrets in "
        "code or logs, missing auth or permission checks, unsafe "
        "deserialisation, SSRF, and new dependencies with known advisories. "
        "Fix what you find with the smallest change that closes the hole. "
        "List each finding with its file and line, including the ones you "
        "chose not to fix and why.",
    ),
    "builtin:preset-selfreview": (
        "Self-review",
        "Review your own work like a strict reviewer would, then fix it.",
        "Review the diff of {branch} against the default branch as a strict "
        "reviewer would: bugs, missed edge cases, error handling, naming, "
        "dead code, leftover debugging, and changes the task did not ask "
        "for. Fix every real problem you find and run the tests. End with a "
        "short list of what you changed and anything you left for a person "
        "to decide.",
    ),
    "builtin:preset-explain": (
        "Explain the diff",
        "A plain-language explanation of what this branch changes.",
        "Explain the diff of {branch} against the default branch to someone "
        "who has not read it. Say what it changes and why, file by file in "
        "order of importance, and call out anything risky, surprising or "
        "hard to undo. Keep it short enough to read in two minutes. Change "
        "no files.",
    ),
}


_LANE_LABEL = {
    "commit": "Commit",
    "push": "Push",
    "pr": "Open PR",
    "merge": "Merge when green",
}


def _builtin_defaults() -> Dict[str, dict]:
    raw = {
        "builtin:ticket": {
            "name": "Ticket to merge",
            "description": "Work the ticket, ship it as a PR, let reviews and checks settle, ask you, merge.",
            "trigger": {"kind": "ticket"},
            "steps": [
                _s("s1", "agent", "Agent works the ticket", prompt=""),
                _s("s2", "ship", "Commit", lane="commit"),
                _s("s3", "ship", "Push", lane="push"),
                _s("s4", "verify", "Verify", where="branch", ready="now", who="agent"),
                _s("s5", "ship", "Open PR", lane="pr"),
                _s("s6", "reviews", "Reviews settle", quiet_minutes=10),
                _s("s7", "checks", "CI checks", on_fail="agent"),
                _s(
                    "s8",
                    "you",
                    "Approve the merge",
                    text="Look over the pull request and press Done to merge it.",
                ),
                _s("s9", "ship", "Merge when green", lane="merge"),
                _s("s10", "ticket", "Ticket: comment", comment="Merged by MindFlock"),
                # Merged is not done (wave 1.28): checked where it runs;
                # skipped in a project with nowhere set up.
                _s("s11", "live", "Check it live"),
            ],
        },
        "builtin:pr": {
            "name": "Pull request",
            "description": "Address the review comments, push, let reviews and checks settle.",
            "trigger": {"kind": "pr"},
            "steps": [
                _s("s1", "agent", "Agent addresses the review comments", prompt=""),
                _s("s2", "ship", "Commit", lane="commit"),
                _s("s3", "ship", "Push", lane="push"),
                _s("s4", "reviews", "Reviews settle", quiet_minutes=10),
                _s("s5", "checks", "CI checks", on_fail="agent"),
            ],
        },
        # Named for what it does, not "Scheduled task": it sat under
        # Incoming › Scheduled's "Not scheduled" and read as a contradiction
        # (newcomer judge 5, finding 9). The id stays, so saved schedules,
        # depth variants and links by id keep working.
        "builtin:schedule": {
            "name": "Work, then open a PR",
            "description": "Run the agent, then commit, push and open a PR.",
            "trigger": {"kind": "schedule"},
            "steps": [
                _s("s1", "agent", "Agent works", prompt=""),
                _s("s2", "ship", "Commit", lane="commit"),
                _s("s3", "ship", "Push", lane="push"),
                _s("s4", "ship", "Open PR", lane="pr"),
            ],
        },
        "builtin:verify": {
            "name": "Verify on live",
            "description": "Once the branch has reached live, the agent verifies its work, then you confirm.",
            "trigger": {"kind": "manual"},
            "steps": [
                _s(
                    "s1",
                    "verify",
                    "Verify on live",
                    where="live",
                    ready="on_branch",
                    who="both",
                )
            ],
        },
        # Round 15: more built-ins, after the four above (whose order the depth
        # cut and the shelf rely on).
        "builtin:botpr": {
            "name": "Bot PR",
            "description": "A dependency bot's PR: read it, test it, bring it up to date, merge once checks pass.",
            "trigger": {"kind": "pr"},
            "steps": [
                _s("s1", "agent", "Agent reads it", prompt=_BOT_PR_PROMPT),
                _s("s2", "test", "Test", on_fail="agent"),
                _s("s3", "sync", "Sync with main", on_fail="agent"),
                _s("s4", "checks", "CI checks", on_fail="agent"),
                _s("s5", "ship", "Merge when green", lane="merge"),
                _s("s6", "live", "Check it live"),
            ],
        },
        "builtin:redmain": {
            "name": "Red main",
            "description": "The default branch went red: find out why, fix it, open a PR and ask you.",
            # The repository to watch is the owner's to pick in the inspector:
            # an empty repo loads (lenient) and the trigger loop skips it.
            "trigger": {"kind": "main_red", "repo": ""},
            "steps": [
                _s("s1", "agent", "Agent investigates", prompt=_RED_MAIN_PROMPT),
                _s("s2", "test", "Test", on_fail="agent"),
                _s("s3", "ship", "Commit", lane="commit"),
                _s("s4", "ship", "Push", lane="push"),
                _s("s5", "ship", "Open PR", lane="pr"),
                _s(
                    "s6",
                    "you",
                    "Look at the fix",
                    text="Main was red. Look over the fix's pull request and press Done.",
                ),
            ],
        },
        "builtin:nightly": {
            "name": "Nightly chores",
            "description": "Every night at 03:00: update the dependencies, run the tests, open a PR.",
            # Seeded paused: it fires only once the owner set its folder and
            # switched it on (an armed seed would start a session on every
            # install, every night).
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "03:00", "days": "daily"},
                "paused": True,
            },
            "steps": [
                _s("s1", "agent", "Agent updates deps", prompt=_NIGHTLY_PROMPT),
                _s("s2", "test", "Test", on_fail="agent"),
                _s("s3", "ship", "Commit", lane="commit"),
                _s("s4", "ship", "Push", lane="push"),
                _s("s5", "ship", "Open PR", lane="pr"),
            ],
        },
        "builtin:release": {
            "name": "Release",
            "description": "Write the release notes, ship them as a PR, merge on your go, tag and publish, finish.",
            "trigger": {"kind": "manual"},
            "steps": [
                _s("s1", "agent", "Agent writes the notes", prompt=_NOTES_PROMPT),
                _s("s2", "ship", "Commit", lane="commit"),
                _s("s3", "ship", "Push", lane="push"),
                _s("s4", "ship", "Open PR", lane="pr"),
                _s("s5", "checks", "CI checks", on_fail="agent"),
                _s(
                    "s6",
                    "you",
                    "Approve the release",
                    text="Read the release notes in the pull request and press Done to merge and publish.",
                ),
                _s("s7", "ship", "Merge when green", lane="merge"),
                _s(
                    "s8",
                    "agent",
                    "Agent tags and publishes",
                    prompt=_PUBLISH_PROMPT,
                ),
                _s("s9", "land", "Finish"),
            ],
        },
        "builtin:bugreport": {
            "name": "Bug report",
            "description": "Reproduce the report with a failing test first, make it pass, ship it, merge on your go.",
            "trigger": {"kind": "ticket"},
            "steps": [
                _s(
                    "s1",
                    "agent",
                    "Write a failing test that reproduces the report",
                    prompt=_REPRODUCE_PROMPT,
                ),
                _s(
                    "s2",
                    "test",
                    "Write the failing test first",
                    on_fail="agent",
                    expect="fail",
                ),
                _s("s3", "agent", "Make it pass", prompt=_MAKE_IT_PASS_PROMPT),
                _s("s4", "test", "Test", on_fail="agent"),
                _s("s5", "ship", "Commit", lane="commit"),
                _s("s6", "ship", "Push", lane="push"),
                _s("s7", "verify", "Verify", where="branch", ready="now", who="agent"),
                _s("s8", "ship", "Open PR", lane="pr"),
                _s("s9", "reviews", "Reviews settle", quiet_minutes=10),
                _s("s10", "checks", "CI checks", on_fail="agent"),
                _s(
                    "s11",
                    "you",
                    "Approve the merge",
                    text="Look over the fix and its test and press Done to merge it.",
                ),
                _s("s12", "ship", "Merge when green", lane="merge"),
                _s("s13", "ticket", "Ticket: comment", comment="Fixed by MindFlock"),
            ],
        },
        "builtin:startright": {
            "name": "Start right",
            "description": "For a feature: the agent writes its checks first, builds until they pass, a second agent reviews, and a page shows it working.",
            "trigger": {"kind": "manual"},
            "steps": [
                # No prompt: the session's first prompt (core.start_right
                # first_prompt: the request, the three notes, "write the
                # checks first") is this stop.
                _s("s1", "agent", "Write the checks first"),
                _s(
                    "s2",
                    "test",
                    "The checks fail first",
                    on_fail="agent",
                    expect="fail",
                ),
                _s("s3", "agent", "Build it", prompt=_SR_BUILD_PROMPT),
                _s("s4", "test", "Checks pass", on_fail="agent"),
                _s("s5", "review", "A second agent reviews", on_fail="agent"),
                _s("s6", "agent", "Show it working", prompt=_SR_PROOF_PROMPT),
                _s("s7", "ship", "Commit", lane="commit"),
                # Finished: one note, in the bell and on the phone, that
                # links the page (the owner: "Needs me + finished").
                _s(
                    "s8",
                    "notify",
                    "Tell me it is finished",
                    text=_SR_DONE_TEXT,
                    link="{proof}",
                ),
            ],
        },
    }
    # 1.0 (SPEC §7.3, OD-24): "Goes as far as" is four one-stop built-in
    # routes. Their one stop is the lane itself; starting one on a session
    # arms that lane (core.lanes.start_route), so they ship exactly as the
    # ⏩ button did. Fixed: a stored copy keeps only its star (_stored_plan).
    for lane, (pid, desc) in _LANE_ROUTES.items():
        raw[pid] = {
            "name": _lanes.ROUTE_NAME[lane],
            "description": desc,
            "trigger": {"kind": "manual"},
            "steps": [_s("s1", "ship", _LANE_LABEL[lane], lane=lane)],
        }
    for pid, (name, description, prompt) in _PRESETS.items():
        raw[pid] = {
            "name": name,
            "description": description,
            "trigger": {"kind": "manual"},
            "steps": [_s("s1", "agent", name, prompt=prompt)],
        }
    out = {}
    for pid, p in raw.items():
        plan = normalize_plan(p, strict=False)
        plan["id"] = pid
        plan["builtin"] = True
        plan["updated"] = 0.0
        if pid in LANE_ROUTE_IDS:
            # The lane that carries it: the client starts it as that lane.
            plan["lane"] = _lanes.lane_of_route(pid)
        out[pid] = plan
    return out


#: The lane routes, ``{lane: (id, description)}``, nearest first.
_LANE_ROUTES = {
    "commit": (
        _lanes.ROUTE_OF_LANE["commit"],
        "Once the agent is done and your hooks pass, commit its work with a "
        "message written from the diff.",
    ),
    "push": (
        _lanes.ROUTE_OF_LANE["push"],
        "Once the agent is done and your hooks pass, commit and push.",
    ),
    "pr": (
        _lanes.ROUTE_OF_LANE["pr"],
        "Once the agent is done and your hooks pass, commit, push and open a "
        "pull request.",
    ),
    "merge": (
        _lanes.ROUTE_OF_LANE["merge"],
        "Commit, push, open a pull request and merge it once its checks pass.",
    ),
}
LANE_ROUTE_IDS = tuple(pid for pid, _ in _LANE_ROUTES.values())
BUILTIN_IDS = tuple(_builtin_defaults().keys())
#: Which built-in a trigger kind's depth cut starts from. An issue is worked
#: like a ticket (there is no separate built-in for it).
_BUILTIN_FOR_KIND = {
    "ticket": "builtin:ticket",
    "issue": "builtin:ticket",
    "pr": "builtin:pr",
    "schedule": "builtin:schedule",
}
_CUT_RE = re.compile(r"^(builtin:[a-z]+)@(commit|push|pr|merge)$")


# --------------------------------------------------------------------------- #
# Stores
# --------------------------------------------------------------------------- #
def flights_dir() -> str:
    """``$MINDFLOCK_FLIGHTS_DIR`` (tests), else ``<config dir>/flights``.
    Raises (an ``OSError``) under pytest when neither is redirected."""
    env = os.environ.get("MINDFLOCK_FLIGHTS_DIR")
    if env:
        return guard(env, "flights store")
    return os.path.join(GetConfigDir(), "flights")


def plans_path() -> str:
    return os.path.join(flights_dir(), _PLANS_FILE)


def flights_path() -> str:
    return os.path.join(flights_dir(), _FLIGHTS_FILE)


@contextmanager
def _store_write(path: str) -> Iterator[None]:
    """The lock for one read-modify-write of the store at ``path``: an
    exclusive advisory lock on ``<path>.lock`` (``fcntl.flock``; on Windows
    ``LockFileEx`` through :func:`backend.compat.flock`), then :data:`_LOCK`.

    Two processes rewrite ``flights.json``: the server (its flight driver,
    the routes) and the ticket pipeline (``session_runner`` arms a flight
    for each ticket session and cancels one it abandons). With only the
    in-process lock and an atomic replace, one process's whole-file rewrite
    dropped what the other had just written — an arm that its autopilot hand
    -off then disarmed left the session with neither. The flock FIRST, then
    :data:`_LOCK`: while another process holds the file, this one's readers
    (every row build) carry on; only its writers wait. The kernel releases
    the flock if its holder dies. A holder wedged past :data:`FLOCK_WAIT_S`
    is not waited for (the write goes on unlocked, as before) — a route
    calls this on the event loop. Where the lock file can't be opened at all
    (a read-only dir) the write goes on under :data:`_LOCK` alone."""
    from backend import compat

    with _FLOCK_MUTEX:
        fd: Optional[int] = None
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
        except OSError:
            fd = None
        if fd is not None:
            deadline = time.monotonic() + FLOCK_WAIT_S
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
                except BaseException:
                    os.close(fd)
                    raise
        try:
            with _LOCK:
                yield
        finally:
            if fd is not None:
                os.close(fd)  # closing releases the flock


def _load_plans_raw() -> List[dict]:
    data = read_json(plans_path(), {}, expect=dict)
    items = data.get("plans") if isinstance(data, dict) else None
    return [p for p in items if isinstance(p, dict)] if isinstance(items, list) else []


def read_plans_strict() -> Dict[str, dict]:
    """``{id: plan}`` as stored, raising when the file exists but cannot be
    read — what the sync store needs (an empty answer would tombstone every
    plan on every device). A missing file is the built-ins."""
    with _LOCK:
        try:
            with open(plans_path(), encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
    items = data.get("plans") if isinstance(data, dict) else None
    if items is not None and not isinstance(items, list):
        raise ValueError("plans.json: plans is not a list")
    out = _builtin_defaults()
    for p in items or []:
        if isinstance(p, dict) and str(p.get("id") or ""):
            out[str(p["id"])] = _stored_plan(p)
    return out


def _stored_plan(raw: dict) -> dict:
    pid = str(raw.get("id") or "")
    if pid in LANE_ROUTE_IDS:
        # A lane route is fixed (it is the lane); only its place in the
        # picker is the person's, so only the star survives the store.
        plan = _builtin_defaults()[pid]
        plan["starred"] = _bool(raw.get("starred"), False)
        plan["order"] = _int(raw.get("order"), 0, 0, MAX_STARRED)
        return plan
    plan = normalize_plan(raw, strict=False)
    plan["id"] = pid
    plan["builtin"] = pid in BUILTIN_IDS
    if not plan["steps"] and plan["builtin"]:
        plan = _builtin_defaults()[pid]
    return plan


#: Built-ins whose default name changed: ``id -> old default name``. Every
#: save writes the built-ins back to the store, so an install that saved
#: any route holds the old name; one still called that takes the new
#: default on load (a name the person typed stays).
RENAMED_BUILTINS: Dict[str, str] = {"builtin:schedule": "Scheduled task"}


def _plans_locked() -> Dict[str, dict]:
    """Every plan, built-ins seeded (caller holds the lock)."""
    plans = _builtin_defaults()
    for raw in _load_plans_raw():
        pid = str(raw.get("id") or "")
        if pid:
            plan = _stored_plan(raw)
            if (
                pid in RENAMED_BUILTINS
                and plan.get("name") == RENAMED_BUILTINS[pid]
                and pid in plans
            ):
                plan["name"] = plans[pid]["name"]
            plans[pid] = plan
    return plans


def _save_plans_locked(plans: Dict[str, dict], writing: str = "") -> None:
    """Write ``plans``. A saved route that holds a stop of a kind this build
    does not know (:func:`unknown_kinds`) goes back exactly as stored —
    normalised, that stop was dropped and the save erased it — unless it is
    the one being written (``writing``)."""
    stored = {str(r.get("id") or ""): r for r in _load_plans_raw() if unknown_kinds(r)}
    out = [
        stored[pid] if pid in stored and pid != writing else plan
        for pid, plan in plans.items()
    ]
    atomic_write_json(plans_path(), {"plans": out}, prefix=".flp.")


def _plan_order(plan: dict) -> tuple:
    if plan["builtin"]:
        return (
            0,
            BUILTIN_IDS.index(plan["id"]) if plan["id"] in BUILTIN_IDS else 99,
            "",
        )
    return (1, 0, plan["name"].lower())


def list_plans() -> List[dict]:
    """Every plan, built-ins first (in their fixed order), then by name."""
    with _LOCK:
        plans = _plans_locked()
    return sorted(plans.values(), key=_plan_order)


# --- The route picker (SPEC §7.3) ------------------------------------------
def _starred_order(plan: dict) -> tuple:
    return (plan.get("order") or MAX_STARRED + 1, plan["name"].lower(), plan["id"])


def starred_plans() -> List[dict]:
    """The routes in the picker, in their order (``order``, then name)."""
    return sorted((p for p in list_plans() if p.get("starred")), key=_starred_order)


def star_plans(ids, now: Optional[float] = None) -> List[dict]:
    """Make ``ids`` the picker's routes, in this order: each is starred at its
    place (``order`` 1, 2, 3…) and every other route is unstarred. Raises
    :class:`PlanError` for more than :data:`MAX_STARRED` or a depth cut,
    :class:`FlightError` 404 for an id nobody has. Returns
    :func:`starred_plans`."""
    if not isinstance(ids, (list, tuple)):
        raise PlanError("ids is a list of saved route ids", "ids")
    want: List[str] = []
    for raw in ids:
        pid = str(raw or "").strip()
        if pid and pid not in want:
            want.append(pid)
    if len(want) > MAX_STARRED:
        raise PlanError("at most %d routes fit in the picker" % MAX_STARRED, "ids")
    ts = float(now if now is not None else time.time())
    with _store_write(plans_path()):
        plans = _plans_locked()
        for pid in want:
            if _CUT_RE.match(pid):
                raise PlanError("a depth cut of a built-in can't be starred", "ids")
            if pid not in plans:
                raise FlightError("unknown_plan", 404, "no such saved route: %s" % pid)
        changed = False
        for pid, plan in plans.items():
            starred = pid in want
            order = want.index(pid) + 1 if starred else 0
            if plan.get("starred") != starred or plan.get("order") != order:
                plan["starred"], plan["order"], plan["updated"] = starred, order, ts
                changed = True
        if changed:
            _save_plans_locked(plans)
    return starred_plans()


_CI_END = "at green CI"


def _lower_first(text: str) -> str:
    """ "Look over the guide" -> "look over the guide"; "PR notes" stays."""
    if len(text) > 1 and text[1].isupper():
        return text
    return text[:1].lower() + text[1:]


def needs_you_asks(steps: Sequence[dict]) -> List[Tuple[str, str]]:
    """Where a route asks you on a run that goes to plan, in order, as
    ``(how, words)``: ``("pause", "before Push")`` for a halt point or a
    Ship stop that asks first, ``("ask", "to look over the guide")`` for a
    Wait-for-me stop, ``("ask", "to verify")`` for a Verify stop you sign
    off, and ``("ask", "at green CI")`` when the route ends waiting on CI
    with nothing merged: its work then waits for you to look it over. A
    failed stop is not counted: it asks you only if it fails."""
    out: List[Tuple[str, str]] = []
    steps = [s for s in steps or () if isinstance(s, dict)]
    for s in steps:
        kind = str(s.get("kind") or "")
        title = str(s.get("title") or "").strip() or _default_title(
            kind, s.get("config") or {}
        )
        config = s.get("config") if isinstance(s.get("config"), dict) else {}
        if kind == "you":
            out.append(("ask", "to " + _lower_first(title)))
        elif s.get("halt") or (
            kind == "ship" and _bool(config.get("ask_first"), False)
        ):
            out.append(("pause", "before " + title))
        elif kind == "verify" and (config.get("who") or "both") in ("you", "both"):
            out.append(("ask", "to verify"))
    if steps and steps[-1].get("kind") == "checks":
        merges = any(
            s.get("kind") == "ship" and (s.get("config") or {}).get("lane") == "merge"
            for s in steps
        )
        if not merges:
            out.append(("ask", _CI_END))
    return out


_TIMES = {1: "once", 2: "twice"}


def needs_you_sentence(plan_or_steps) -> str:
    """One sentence on when a route will need you, for the route picker's
    preview and the Routes page (SPEC §7.3): "asks you once, at green CI",
    "pauses before Push, as you asked", "asks you twice: to verify and at
    green CI", "never asks you unless it fails". Lower-case first, so it
    reads after "5 stops · "; "" for a route with no stops."""
    steps = (
        plan_or_steps.get("steps") if isinstance(plan_or_steps, dict) else plan_or_steps
    )
    steps = [s for s in steps or () if isinstance(s, dict)]
    if not steps:
        return ""
    asks = needs_you_asks(steps)
    if not asks:
        return "never asks you unless it fails"
    if len(asks) == 1:
        how, words = asks[0]
        if how == "pause":
            return "pauses %s, as you asked" % words
        return "asks you once, %s" % words
    words = [w for _, w in asks]
    times = _TIMES.get(len(words)) or "%d times" % len(words)
    return "asks you %s: %s and %s" % (times, ", ".join(words[:-1]), words[-1])


def get_plan(plan_id: str) -> Optional[dict]:
    """A plan by id. ``builtin:<kind>@<lane>`` is a VIRTUAL plan: the ship
    ladder a per-source fast-track depth means (see :func:`plan_for_depth`)."""
    pid = str(plan_id or "")
    m = _CUT_RE.match(pid)
    with _LOCK:
        plans = _plans_locked()
    if m is None:
        plan = plans.get(pid)
        return copy.deepcopy(plan) if plan else None
    base = plans.get(m.group(1))
    if base is None:
        return None
    return _ladder_plan(pid, base, m.group(2))


def _ladder_plan(pid: str, base: dict, depth: str) -> dict:
    """The SHIP LADDER for ``depth``: ``base``'s first agent step (as edited),
    then commit → push → pr → merge cut at ``depth``, nothing else. This is
    what a per-source depth did before Flights existed (a fast-track), so an
    existing setup gains no verify / reviews / checks / you / ticket step it
    never asked for; the full built-in is opt-in (pick it as the plan)."""
    steps: List[dict] = []
    agent = next((s for s in base["steps"] if s["kind"] == "agent"), None)
    if agent is not None:
        steps.append(dict(copy.deepcopy(agent), id="s1", on_fail="halt"))
    for lane in SHIP_LANES[: SHIP_LANES.index(depth) + 1]:
        steps.append(
            {
                "id": "s%d" % (len(steps) + 1),
                "kind": "ship",
                "title": _LANE_LABEL[lane],
                "config": {"lane": lane, "ask_first": False, "message": ""},
                "on_fail": "halt",
            }
        )
    return {
        "id": pid,
        # The route this depth is (SPEC §14.3): a source's saved depth now
        # reads as its default route, by the same name.
        "name": _lanes.ROUTE_NAME[depth],
        "description": "The plain ladder: the agent, then %s."
        % " → ".join(_LANE_LABEL[l] for l in SHIP_LANES[: SHIP_LANES.index(depth) + 1]),
        "builtin": True,
        "trigger": copy.deepcopy(base["trigger"]),
        "session": copy.deepcopy(base["session"]),
        "steps": steps,
        "updated": base["updated"],
    }


def plan_for_depth(kind: str, depth: str) -> str:
    """The plan a per-source fast-track ``depth`` means for an intake ``kind``
    (``ticket``/``pr``/``issue``/``schedule``): ``builtin:<kind>@<depth>``,
    the ship ladder only (:func:`_ladder_plan`) — every existing setup behaves
    exactly as before. ``""`` for ``off``/``agent``/unknown. An issue uses
    the ticket built-in's agent step."""
    base = _BUILTIN_FOR_KIND.get(str(kind or "").strip().lower())
    depth = str(depth or "").strip().lower()
    if base is None or depth not in SHIP_LANES:
        return ""
    return "%s@%s" % (base, depth)


def intake_plan_of(kind: str, plan_id: str, *, source: bool = False) -> str:
    """The plan an intake start of ``kind`` flies for ``plan_id``: a lane
    route (Commit / Push / Open a PR / Merge when green) is the plain ladder
    of that depth (:func:`plan_for_depth`) — the agent works the item, then
    the ladder, exactly what that depth flew before routes had names —
    and any other id is itself. A lane route on a kind with no ladder is
    ``""`` (no flight). ``source``: a source's STANDING choice, which never
    merges by itself (Merge when green reads as Open a PR, as
    ``server._cap_source_depth`` reads a merge depth)."""
    pid = str(plan_id or "").strip()
    lane = _lanes.lane_of_route(pid) if _lanes.is_lane_route(pid) else ""
    if not lane:
        return pid
    if source and lane == "merge":
        lane = "pr"
    return plan_for_depth(kind, lane)


def _new_id(prefix: str, taken) -> str:
    while True:
        pid = prefix + secrets.token_hex(3)
        if pid not in taken:
            return pid


def save_plan(raw, now: Optional[float] = None) -> dict:
    """Create (no ``id``) or replace (``id``) a plan. Raises :class:`PlanError`
    for a bad plan, :class:`FlightError` 404 for an id nobody has."""
    plan = normalize_plan(raw, strict=True)
    ts = float(now if now is not None else time.time())
    with _store_write(plans_path()):
        plans = _plans_locked()
        pid = plan["id"]
        if pid:
            if _CUT_RE.match(pid):
                raise PlanError("a depth cut of a built-in can't be edited", "id")
            if pid in LANE_ROUTE_IDS:
                raise PlanError(
                    "%s is built in and can't be edited — duplicate it to make "
                    "your own" % plans[pid]["name"],
                    "id",
                )
            if pid not in plans:
                raise FlightError("unknown_plan", 404, "no such saved route: %s" % pid)
        else:
            pid = _new_id("p_", plans)
        plan["id"] = pid
        plan["builtin"] = pid in BUILTIN_IDS
        plan["updated"] = ts
        _keep_star(plan, raw, plans.get(pid))
        mint_hook_token(plan, plans.get(pid))
        plans[pid] = plan
        _save_plans_locked(plans, writing=pid)
    return copy.deepcopy(plan)


def _keep_star(plan: dict, raw, previous: Optional[dict]) -> None:
    """An editor that does not know the picker sends no ``starred``: the
    route keeps its place in the picker instead of falling out of it."""
    if previous is None or not isinstance(raw, dict):
        return
    for key in ("starred", "order"):
        if key not in raw:
            plan[key] = previous.get(key, plan[key])


def put_plan(pid: str, raw, now: Optional[float] = None) -> dict:
    """Write a plan under ``pid`` whether or not it exists (the sync store's
    write: an id minted on another device). Lenient — a synced plan is never
    refused for a step this build does not know; that step is dropped."""
    if pid in LANE_ROUTE_IDS:
        # Fixed: another device may only move its star.
        plan = _builtin_defaults()[pid]
        if isinstance(raw, dict):
            plan["starred"] = _bool(raw.get("starred"), False)
            plan["order"] = _int(raw.get("order"), 0, 0, MAX_STARRED)
        with _store_write(plans_path()):
            plans = _plans_locked()
            plans[pid] = plan
            _save_plans_locked(plans, writing=pid)
        return plan
    plan = normalize_plan(raw, strict=False)
    if not plan["steps"]:
        raise ValueError("a synced plan with no usable steps")
    with _store_write(plans_path()):
        plans = _plans_locked()
        plan["id"] = pid
        plan["builtin"] = pid in BUILTIN_IDS
        plan["updated"] = (
            _float((raw or {}).get("updated"), 0.0) if isinstance(raw, dict) else 0.0
        )
        if not plan["updated"]:
            plan["updated"] = float(now if now is not None else time.time())
        _keep_star(plan, raw, plans.get(pid))
        mint_hook_token(plan, plans.get(pid))
        plans[pid] = plan
        _save_plans_locked(plans, writing=pid)
    return plan


def delete_plan(plan_id: str) -> str:
    """Remove a plan: ``"deleted"``, ``"reset"`` (a built-in goes back to its
    default instead) or ``""`` (no such plan)."""
    pid = str(plan_id or "")
    with _store_write(plans_path()):
        plans = _plans_locked()
        if pid not in plans:
            return ""
        if pid in BUILTIN_IDS:
            plans[pid] = _builtin_defaults()[pid]
            _save_plans_locked(plans, writing=pid)
            return "reset"
        plans.pop(pid, None)
        _save_plans_locked(plans)
    return "deleted"


def reset_plan(plan_id: str) -> Optional[dict]:
    """A built-in back to its default (None for anything else)."""
    pid = str(plan_id or "")
    if pid not in BUILTIN_IDS:
        return None
    delete_plan(pid)
    return get_plan(pid)


# --- flights.json -------------------------------------------------------------
#: The parsed flights.json, keyed on the file's identity: every session row
#: of every instances snapshot asks :func:`for_session`, and N rows must cost
#: one read, not N. ``(path, ino, mtime_ns, size)`` -> {id: flight}, plus
#: the digest of the bytes it was parsed from. Never handed out: readers copy
#: what they return. Guarded by :data:`_LOCK`.
_CACHE: Dict[str, object] = {
    "key": None,
    "flights": {},
    "digest": None,
    # Routes holding a stop of a kind this build does not know, as stored.
    "foreign": {},
}


def _file_key(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return (path, None)
    return (path, st.st_ino, st.st_mtime_ns, st.st_size)


def _read_bytes(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _digest(blob: Optional[bytes]):
    return hashlib.sha1(blob).digest() if blob is not None else None


def unknown_kinds(raw) -> List[str]:
    """The stop kinds of a stored route (raw) that this build does not know:
    a newer server's kind on a state dir two servers share, a plug-in that
    was removed or failed to load."""
    steps = raw.get("steps") if isinstance(raw, dict) else None
    out: List[str] = []
    for s in steps if isinstance(steps, list) else []:
        kind = _text(s.get("kind"), 16).lower() if isinstance(s, dict) else ""
        if kind and kind not in STEP_KINDS and kind not in out:
            out.append(kind)
    return out


def _parse_flights(
    blob: Optional[bytes], foreign: Optional[Dict[str, dict]] = None
) -> Dict[str, dict]:
    """The stored routes. One holding a stop of a kind this build does not
    know goes to ``foreign`` exactly as stored instead: normalising would
    drop that stop (its cursor then standing on the next one) and the next
    write would erase it for every server. Nothing here drives it; every
    write keeps it (:func:`_save_flights_locked`)."""
    try:
        data = json.loads(blob.decode("utf-8")) if blob is not None else {}
    except ValueError:
        data = {}
    items = data.get("flights") if isinstance(data, dict) else None
    out: Dict[str, dict] = {}
    if isinstance(items, dict):
        for fid, raw in items.items():
            if foreign is not None and unknown_kinds(raw):
                foreign[str(fid)] = raw
                continue
            f = _normalize_flight(fid, raw)
            if f is not None:
                out[f["id"]] = f
    return out


def _cached_flights_locked(verify: bool = False) -> Dict[str, dict]:
    """The parsed store (shared — callers must not mutate it). Re-read only
    when the file changed (another process, an atomic replace). ``verify``
    (a read-modify-write): compare the BYTES, not just the stat key — an
    atomic replace can reuse the old inode within one mtime tick, and a
    stale copy written back is exactly the lost update the lock prevents."""
    path = flights_path()
    key = _file_key(path)
    if not verify and _CACHE["key"] == key and key[1] is not None:
        return _CACHE["flights"]  # type: ignore[return-value]
    blob = _read_bytes(path)
    digest = _digest(blob)
    if digest is not None and digest == _CACHE["digest"]:
        _CACHE["key"] = key
        return _CACHE["flights"]  # type: ignore[return-value]
    foreign: Dict[str, dict] = {}
    out = _parse_flights(blob, foreign)
    _CACHE["key"] = key
    _CACHE["flights"] = out
    _CACHE["digest"] = digest
    _CACHE["foreign"] = foreign
    return out


def _load_flights_locked() -> Dict[str, dict]:
    """A private, mutable copy of the store as it is on disk NOW (for
    read-modify-write, under :func:`_store_write`)."""
    return copy.deepcopy(_cached_flights_locked(verify=True))


def _taken_ids(flights: Dict[str, dict]) -> set:
    """Every route id in the store, the ones kept as stored included."""
    return set(flights) | set(_CACHE.get("foreign") or {})  # type: ignore[arg-type]


def _save_flights_locked(flights: Dict[str, dict]) -> None:
    path = flights_path()
    # The routes this build cannot read go back exactly as they were read
    # (under this same lock, by the read-modify-write's own read).
    kept = {
        k: v
        for k, v in dict(_CACHE.get("foreign") or {}).items()  # type: ignore[call-overload]
        if k not in flights
    }
    atomic_write_json(path, {"flights": dict(kept, **flights)}, prefix=".flf.")
    _CACHE["key"] = _file_key(path)
    _CACHE["flights"] = copy.deepcopy(flights)
    # Read back (cheap; no parse): the writer still holds the lock, so these
    # are this write's bytes, and the next read-modify-write skips the parse.
    _CACHE["digest"] = _digest(_read_bytes(path))


def _blank_step_state() -> dict:
    # ``runs``: how many times the stop was started since a person (or the
    # route's own jump) last set it going — what :func:`bounded` caps.
    # ``starts``: every start of this visit; ``repeats``: why each start
    # after the first happened, oldest first (:func:`note_repeat`).
    return {
        "state": "pending",
        "since": 0.0,
        "note": "",
        "detail": {},
        "rounds": 0,
        "runs": 0,
        "starts": 0,
        "repeats": [],
    }


def _repeats(raw) -> List[dict]:
    """A stop's stored ``repeats`` log, read defensively."""
    out = []
    for e in raw if isinstance(raw, list) else []:
        if isinstance(e, dict) and str(e.get("why") or "").strip():
            out.append(
                {
                    "run": _int(e.get("run"), 2, 1, 10**6),
                    "at": _float(e.get("at")),
                    "why": _text(e.get("why"), 300),
                }
            )
    return out[-MAX_REPEATS:]


def note_repeat(ss: dict, now: float, why: str) -> None:
    """Record on the stop's ``repeats`` why it is being started again (its
    start number ``run``, when, the reason on one line) — what the route's
    status shows a person next to "ran 3 times"."""
    why = re.sub(r"\s+", " ", str(why or "")).strip() or "started again"
    log = _repeats(ss.get("repeats"))
    log.append({"run": int(ss.get("starts") or 0), "at": now, "why": why[:300]})
    ss["repeats"] = log[-MAX_REPEATS:]


def _normalize_subject(raw) -> dict:
    s = raw if isinstance(raw, dict) else {}
    kind = _text(s.get("kind"), 16).lower() or "manual"
    return {
        "kind": kind if kind in SUBJECT_KINDS else "manual",
        "source": _text(s.get("source"), 500),
        "id": _text(s.get("id"), 200),
        "title": _text(s.get("title"), 500),
        "url": _text(s.get("url"), 1000),
    }


#: The intake sources a default belongs to (``flight_intake_default.KINDS``).
EDITS_DEFAULT_KINDS = ("tickets", "prs", "issues")
EDITS_DEFAULT_REFUSED = (
    "this route edits a source's default stops; save it as the default instead"
)


def normalize_edits_default(raw) -> Optional[dict]:
    """A grounded chain's ``edits_default`` (docs/flights.md "A source's
    default stops, edited in the Sky"): ``{kind: tickets|prs|issues, target}``
    — the intake source whose default stops it edits — or None when absent
    or malformed (dropped, never an error)."""
    if not isinstance(raw, dict):
        return None
    kind = _text(raw.get("kind"), 16).lower()
    target = _text(raw.get("target"), 500)
    if kind not in EDITS_DEFAULT_KINDS or not target:
        return None
    return {"kind": kind, "target": target}


def _refuse_editor(flight: dict) -> None:
    """A chain that edits a source's default is never flown (409)."""
    if normalize_edits_default(flight.get("edits_default")) is not None:
        raise FlightError("edits_default", 409, EDITS_DEFAULT_REFUSED)


def _normalize_flight(fid, raw) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    fid = _text(raw.get("id") or fid, 64)
    if not fid:
        return None
    steps = normalize_steps(raw.get("steps"), strict=False)
    if not steps:
        return None
    states = raw.get("step_states") if isinstance(raw.get("step_states"), dict) else {}
    step_states = {}
    for s in steps:
        e = states.get(s["id"]) if isinstance(states.get(s["id"]), dict) else {}
        st = _blank_step_state()
        state = str(e.get("state") or "pending")
        st["state"] = state if state in STEP_STATES else "pending"
        st["since"] = _float(e.get("since"))
        st["note"] = _text(e.get("note"), 1000)
        st["detail"] = dict(e["detail"]) if isinstance(e.get("detail"), dict) else {}
        st["rounds"] = _int(e.get("rounds"), 0, 0, 1000)
        st["runs"] = _int(e.get("runs"), 0, 0, 10**6)
        st["starts"] = _int(e.get("starts"), 0, 0, 10**6)
        st["repeats"] = _repeats(e.get("repeats"))
        step_states[s["id"]] = st
    state = str(raw.get("state") or "running")
    hist = []
    for h in raw.get("history") if isinstance(raw.get("history"), list) else []:
        if isinstance(h, dict) and h.get("event") in HISTORY_EVENTS:
            entry = {
                "at": _float(h.get("at")),
                "step": _text(h.get("step"), 32),
                "event": h["event"],
                "note": _text(h.get("note"), 1000),
            }
            if h.get("by"):
                entry["by"] = _text(h.get("by"), 16)
            hist.append(entry)
    by = _text(raw.get("by"), 200) or "user"
    if by not in BY_KINDS and not by.startswith("agent:"):
        by = "user"
    start_on = _text(raw.get("start_on"), 16) or "now"
    out = {
        "id": fid,
        "plan_id": _text(raw.get("plan_id"), 64),
        "plan_name": _text(raw.get("plan_name"), 120),
        "steps": steps,
        "subject": _normalize_subject(raw.get("subject")),
        "session": _text(raw.get("session"), 300),
        "repo_root": _text(raw.get("repo_root"), 1000),
        "branch": _text(raw.get("branch"), 300),
        "state": state if state in STATES else "running",
        "cursor": _int(raw.get("cursor"), 0, 0, len(steps)),
        "step_states": step_states,
        "reason": _text(raw.get("reason"), 1000),
        "history": hist[-MAX_HISTORY:],
        "started": _float(raw.get("started")),
        "updated": _float(raw.get("updated")),
        "finished": _float(raw.get("finished")),
        "by": by,
        # When this flight's session was first seen missing (prune's clock).
        "gone_since": _float(raw.get("gone_since")),
        # What has been announced already, so a restart never repeats a
        # needs_you / finished push: "<step id>:<rounds>:you", "finished".
        "announced": (
            [str(a)[:80] for a in raw.get("announced") or [] if a][-20:]
            if isinstance(raw.get("announced"), list)
            else []
        ),
        "boot": _text(raw.get("boot"), 64),
        "owner": _text(raw.get("owner"), 64),
        "owner_at": _float(raw.get("owner_at")),
        # Round 19: how a chain built on a session takes off, and when it
        # became ready (a turn that started before then never counts).
        "start_on": start_on if start_on in START_ON else "now",
        "ready_since": _float(raw.get("ready_since")),
    }
    trig = _normalize_triggered_by(raw.get("triggered_by"))
    if trig is not None:
        out["triggered_by"] = trig
    edits = normalize_edits_default(raw.get("edits_default"))
    if edits is not None:
        # An EDITOR: a source's default stops on the board, never flown.
        out["edits_default"] = edits
    if raw.get("auto"):
        # Started by the ticket pipeline's own auto-start (nobody pressed
        # anything): with ``by`` "intake", an unattended run (core.unattended).
        # A person's Intake start never carries it.
        out["auto"] = True
    if raw.get("free"):
        # A chain on the board, run in a folder with no session (n8n's
        # workflow: the run is an execution, the chain stays).
        out["free"] = True
    failure = raw.get("failure")
    if isinstance(failure, dict) and failure.get("text"):
        # Why an unattended run didn't succeed (core.unattended.make_reason):
        # kept on the route so its session row carries it everywhere.
        out["failure"] = {
            k: (
                _float(failure.get(k))
                if k == "at"
                else _text(failure.get(k), 300 if k == "text" else 200)
            )
            for k in ("code", "text", "fix", "retry", "step", "at", "device", "source")
        }
    last = raw.get("last_run")
    if isinstance(last, dict) and last.get("state") in FINAL:
        out["last_run"] = {
            "state": last["state"],
            "reason": _text(last.get("reason"), 1000),
            "at": _float(last.get("at")),
        }
    owed = _normalize_owed(raw.get("owed"))
    if owed:
        # Checks a Verify stop (``ask`` "end") left for the person, asked for
        # once before the route finishes (:func:`_owed_perch`).
        out["owed"] = owed
    ids = {s["id"] for s in steps}
    perch = _text(raw.get("owed_perch"), 32)
    if perch and perch in ids:
        out["owed_perch"] = perch
    added = raw.get("owed_added") if isinstance(raw.get("owed_added"), list) else []
    added = [a for a in (_text(x, 32) for x in added) if a in ids]
    if added:
        # Every perch the route added for owed checks (before a stop that
        # can't be undone, or at the end): never part of the chain itself.
        out["owed_added"] = added[-MAX_OWED:]
    if out["cursor"] < len(steps):
        # At a parallel group the cursor stands on its first member.
        out["cursor"] = group_span(steps, out["cursor"])[0]
    return out


#: At most this many owed entries on one flight (one per Verify stop).
MAX_OWED = 40


def _normalize_owed(raw) -> List[dict]:
    """A flight's ``owed`` list: ``[{step, title, plan, items, since, run_at,
    perch}]`` — per Verify stop with ``ask`` "end" whose check needed a
    person: its stop id and title, the verify plan, what the person is asked
    to check, when it was owed, the run it was owed for, and the stop asking
    for it now (``""``: none yet). Unknown keys and entries without a stop id
    are dropped."""
    out: List[dict] = []
    seen: set = set()
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict):
            continue
        sid = _text(e.get("step"), 32)
        if not sid or sid in seen:
            continue
        seen.add(sid)
        out.append(
            {
                "step": sid,
                "title": _text(e.get("title"), 120),
                "plan": _text(e.get("plan"), 500),
                "items": _items(e.get("items")),
                "since": _float(e.get("since")),
                "run_at": _float(e.get("run_at")),
                "perch": _text(e.get("perch"), 32),
            }
        )
    return out[:MAX_OWED]


def _normalize_triggered_by(raw) -> Optional[dict]:
    """A flight's ``triggered_by`` (docs/flights.md "Round 18: One chain
    triggers another"): ``{flight, step, session}`` — the flight and Handoff
    stop that started it and the session THAT flight runs in. None (omitted)
    when it has no flight id."""
    if not isinstance(raw, dict):
        return None
    fid = _text(raw.get("flight"), 64)
    if not fid:
        return None
    return {
        "flight": fid,
        "step": _text(raw.get("step"), 32),
        "session": _text(raw.get("session"), 300),
    }


def list_flights(include_finished: bool = True) -> List[dict]:
    """Every flight, newest first."""
    with _LOCK:
        flights = _cached_flights_locked()
        out = [
            copy.deepcopy(f)
            for f in flights.values()
            if include_finished or f["state"] not in FINAL
        ]
    return sorted(out, key=lambda f: -(f["started"] or 0.0))


def list_where(keep: Callable[[dict], bool]) -> List[dict]:
    """The flights ``keep`` says yes to, newest first. ``keep`` is shown the
    stored record and must only read it; only the kept ones are copied (the
    driver's pass wants the unfinished few, not 200 finished ones)."""
    with _LOCK:
        out = [copy.deepcopy(f) for f in _cached_flights_locked().values() if keep(f)]
    return sorted(out, key=lambda f: -(f["started"] or 0.0))


def get(flight_id: str) -> Optional[dict]:
    with _LOCK:
        f = _cached_flights_locked().get(str(flight_id or ""))
        return copy.deepcopy(f) if f is not None else None


def for_session(title: str, unfinished_only: bool = True) -> Optional[dict]:
    """The flight bound to ``title`` (the newest unfinished one), or None."""
    if not title:
        return None
    best = None
    with _LOCK:
        for f in _cached_flights_locked().values():
            if f["session"] != title:
                continue
            if unfinished_only and f["state"] not in UNFINISHED:
                continue
            if best is None or f["started"] > best["started"]:
                best = f
        return copy.deepcopy(best) if best is not None else None


def review_key(item) -> str:
    """A reviews stop's comment id as PR intake keys it
    (``pr_rounds.comment_key``): ``c:`` / ``r:`` / ``b:`` / ``i:`` + id. A
    bare id (a stop that ran before the ids were keyed read only inline
    review comments) is ``c:<id>``."""
    s = str(item)
    return s if ":" in s else "c:" + s


def reviews_handled(flight: Optional[dict]) -> List[str]:
    """The request keys (:func:`review_key`) ``flight``'s ``reviews`` stops
    delivered to the agent (their ``seen``), in any state: once PR intake
    owns the PR again they count as handled and are never sent twice."""
    out: List[str] = []
    if not isinstance(flight, dict):
        return out
    states = flight.get("step_states") or {}
    for step in flight.get("steps") or []:
        if not isinstance(step, dict) or step.get("kind") != "reviews":
            continue
        ss = states.get(step.get("id"))
        detail = (ss or {}).get("detail") if isinstance(ss, dict) else None
        for item in (detail or {}).get("seen") or []:
            key = review_key(item)
            if key not in out:
                out.append(key)
    return out


def review_owner(titles: Sequence[str]) -> dict:
    """Who owns a PR's review comments, given the live sessions on its
    branch (docs/pr-review-rounds.md "Routes"): ``{"owner": "route",
    "title"}`` while one flies a flight whose ``reviews`` stop is not passed
    (:func:`reviews_pending`), else ``{"owner": "intake", "title": ""}``;
    both with ``handled`` — every key those sessions' flights' ``reviews``
    stops delivered (:func:`reviews_handled`)."""
    want = set(t for t in titles if t)
    owner, handled = "", []
    for f in list_flights(include_finished=True) if want else []:
        if f.get("session") not in want:
            continue
        if not owner and reviews_pending(f):
            owner = f["session"]
        for key in reviews_handled(f):
            if key not in handled:
                handled.append(key)
    return {
        "owner": "route" if owner else "intake",
        "title": owner,
        "handled": handled,
    }


def reviews_pending(flight: Optional[dict]) -> bool:
    """Whether ``flight`` still owns its PR's review comments: unfinished,
    with a ``reviews`` stop it has not passed (done, skipped, or failed and
    moved on). PR intake leaves such a PR's comments to the route instead of
    handing them to the session as well (docs/pr-review-rounds.md
    "Routes")."""
    if not isinstance(flight, dict) or flight.get("state") not in UNFINISHED:
        return False
    states = flight.get("step_states") or {}
    for step in flight.get("steps") or []:
        if not isinstance(step, dict) or step.get("kind") != "reviews":
            continue
        ss = states.get(step.get("id"))
        if not isinstance(ss, dict):
            return True
        state = ss.get("state")
        moved_on = bool((ss.get("detail") or {}).get("moved_on"))
        if state in ("done", "skipped") or (state == "failed" and moved_on):
            continue
        return True
    return False


def mutate(flight_id: str, fn: Callable[[dict], None]) -> Optional[dict]:
    """Read-modify-write one flight under the lock; ``fn`` may raise
    :class:`FlightError` (nothing is written then)."""
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        f = flights.get(str(flight_id or ""))
        if f is None:
            return None
        fn(f)
        f = _normalize_flight(f["id"], f) or f
        flights[f["id"]] = f
        _save_flights_locked(flights)
    return copy.deepcopy(f)


def delete(flight_id: str) -> bool:
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        if flights.pop(str(flight_id or ""), None) is None:
            return False
        _save_flights_locked(flights)
    return True


def _put_new(flight: dict, replaced: Optional[list] = None) -> dict:
    """Store a new flight (caller-built), enforcing one unfinished flight per
    session: a running/waiting/paused one is a 409 ``in_flight``; a halted one
    is cancelled ("replaced") so a parked flight never blocks a fresh start.
    Each replaced flight is appended to ``replaced`` (the caller announces
    it; the driver's pass also sweeps any it missed)."""
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        title = flight["session"]
        for f in flights.values():
            if not title or f["session"] != title:
                continue
            if f["state"] in HOLDING:
                raise FlightError(
                    "in_flight",
                    409,
                    "%s is already on a route (%s)" % (title, f["plan_name"]),
                )
            if f["state"] == "halted":
                _finish(f, "cancelled", "replaced by a new route", flight["started"])
                if replaced is not None:
                    replaced.append(copy.deepcopy(f))
        flight["id"] = _new_id("f_", _taken_ids(flights))
        flights[flight["id"]] = flight
        _keep_finished(flights)
        _save_flights_locked(flights)
    return copy.deepcopy(flight)


def _keep_finished(flights: Dict[str, dict]) -> None:
    done = sorted(
        (f for f in flights.values() if f["state"] in FINAL),
        key=lambda f: f["finished"] or f["updated"],
    )
    for f in done[: max(0, len(done) - KEEP_FINISHED)]:
        flights.pop(f["id"], None)


# --------------------------------------------------------------------------- #
# Taking off
# --------------------------------------------------------------------------- #
def proof_url(flight: dict) -> str:
    """The app path of the page a Start right session made to show its work
    (``/api/start-right/proof/<session>``), "" while that page does not
    exist (:mod:`start_right`)."""
    from urllib.parse import quote

    from backend.web.core import start_right as _sr

    title = str(flight.get("session") or "")
    if not title:
        return ""
    try:
        row = _sr.session_row(title)
    except Exception:  # noqa: BLE001 — no session list here: no link
        return ""
    if not row or not _sr.proof_path(_sr.folder_of(row)):
        return ""
    return "/api/start-right/proof/" + quote(title, safe="")


def fill_prompt(text: str, flight: dict) -> str:
    """``{ticket} {pr} {branch} {subject} {preview} {proof}`` filled from the
    flight (``{preview}``: the latest done Preview stop's ``detail.url``, ""
    when none; ``{proof}``: :func:`proof_url`). An unknown brace is left as typed (a prompt may legitimately
    contain braces)."""
    subj = flight.get("subject") or {}
    kind = subj.get("kind") or "manual"
    ident = subj.get("id") or ""
    values = {
        "ticket": ident if kind in ("ticket", "issue") else "",
        "pr": (
            (subj.get("url") or ("#%s" % ident if ident else ""))
            if kind == "pr"
            else ""
        ),
        "branch": flight.get("branch") or "",
        # A subject's title is a PR's, an issue's, a ticket's or a webhook
        # caller's words: one clean line, never new lines of the prompt.
        "subject": untrusted_text.inline(
            subj.get("title") or ident or flight.get("plan_name") or "", 500
        ),
        "preview": preview_url(flight),
        "proof": proof_url(flight) if "{proof}" in str(text or "") else "",
    }
    return re.sub(
        r"\{(ticket|pr|branch|subject|preview|proof)\}",
        lambda m: values[m.group(1)],
        str(text or ""),
    )


#: "Route so far" (:func:`route_so_far`): one stop's line, and all of them,
#: at most this long (the newest stops are kept).
ROUTE_LINE_CHARS = 200
ROUTE_SO_FAR_CHARS = 2000
_ROUTE_STATES = ("done", "skipped", "failed")


def route_so_far(flight: dict, step: dict) -> str:
    """What the stops before ``step`` came to, as recorded on ``flight`` —
    the appendix of an Agent stop's prompt and of a Reviews stop's first
    round, so the agent states what the route did (a review that passed with
    no findings ran in ANOTHER session; the agent never saw it) from the
    record, not from memory. One line per earlier stop that is done, skipped
    or failed: ``- <title>: <state>, <receipt or note>``. "" when there is
    none."""
    lines = []
    for s in flight["steps"][: _step_index(flight, step["id"])]:
        ss = flight["step_states"].get(s["id"]) or {}
        state = str(ss.get("state") or "")
        if state not in _ROUTE_STATES:
            continue
        d = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
        word = "failed, moved on" if state == "failed" and d.get("moved_on") else state
        what = str(d.get("receipt") or "").strip() or short_reason(ss.get("note"))
        what = re.sub(r"\s+", " ", untrusted_text.clean(what)).strip()
        line = "- %s: %s" % (
            re.sub(r"\s+", " ", str(s.get("title") or s["kind"])),
            word,
        )
        if what and what != state:
            line += ", " + what
        if len(line) > ROUTE_LINE_CHARS:
            line = line[: ROUTE_LINE_CHARS - 1].rstrip() + "…"
        lines.append(line)
    if not lines:
        return ""
    head = "Route so far (the stops before this one, as MindFlock recorded them):"
    kept: List[str] = []
    size = len(head)
    for line in reversed(lines):
        if size + len(line) + 1 > ROUTE_SO_FAR_CHARS:
            break
        kept.insert(0, line)
        size += len(line) + 1
    if len(kept) < len(lines):
        kept.insert(0, "- … %s before these" % plural(len(lines) - len(kept), "stop"))
    return "\n".join([head] + kept)


def with_route_so_far(text: str, flight: dict, step: dict) -> str:
    """``text`` (a prompt for the session's agent) with :func:`route_so_far`
    appended after a blank line; unchanged when there is nothing to tell."""
    tail = route_so_far(flight, step)
    if not tail or not str(text or "").strip():
        return text
    return str(text).rstrip() + "\n\n" + tail


def preview_url(flight: dict) -> str:
    """The URL of the latest done ``preview`` stop of ``flight``, "" when
    none has flown."""
    url = ""
    states = flight.get("step_states") or {}
    for s in flight.get("steps") or []:
        if s.get("kind") != "preview":
            continue
        ss = states.get(s.get("id")) or {}
        if ss.get("state") == "done":
            url = str((ss.get("detail") or {}).get("url") or "") or url
    return url


def _first_agent_index(steps: List[dict]) -> Optional[int]:
    for i, s in enumerate(steps):
        if s["kind"] == "agent":
            return i
    return None


def start_cursor(plan: dict, start_at: str = "", attach: bool = False) -> int:
    """Where a flight of ``plan`` starts: ``start_at``'s index; when attaching
    to an existing session, past each LEADING Agent stop with no prompt (the
    work the agent already did is that stop) — an Agent stop that has a
    prompt is the author's instruction and is sent; else 0. Raises
    :class:`FlightError` ``unknown_step`` — call it BEFORE creating anything
    for the flight."""
    steps = plan["steps"]
    if start_at:
        ids = [s["id"] for s in steps]
        if start_at not in ids:
            raise FlightError(
                "unknown_step", 400, "no stop %s on this route" % start_at
            )
        return ids.index(start_at)
    if attach:
        return next(
            (
                i
                for i, s in enumerate(steps)
                if s["kind"] != "agent"
                or str((s.get("config") or {}).get("prompt") or "").strip()
            ),
            len(steps),
        )
    return 0


def take_off(
    plan: dict,
    *,
    session: str,
    subject: Optional[dict] = None,
    by: str = "user",
    attach: bool = False,
    start_at: str = "",
    seeded: bool = False,
    repo_root: str = "",
    branch: str = "",
    now: Optional[float] = None,
    replaced: Optional[list] = None,
    start_on: str = "now",
    busy: str = "",
    note: str = "",
    sent: bool = False,
    intake: bool = False,
    auto: bool = False,
) -> dict:
    """Create a ``running`` flight of ``plan`` bound to ``session``.

    ``auto``: nobody pressed anything — the ticket pipeline's own auto-start
    (core.unattended treats it as unattended; unknown is attended).

    ``note``: the history line of a start that does not begin at the first
    stop, in place of "started at <stop>" (a carry-on says where from).
    ``sent`` (with ``attach`` and ``start_at``): the stop it starts at is an
    Agent stop whose prompt this session got already (a route carried on or
    flown again from it) — never sent twice: with ``busy`` it starts
    ``running`` on that work in progress, as the leading agent step of an
    attach does; idle, the work it did counts as the stop and the route
    starts after it.

    * ``start_on`` ``"prompt"`` / ``"run"`` (docs/flights.md "Round 19"): the
      flight is stored ``ready`` instead — cursor 0, nothing skipped, nothing
      started (``attach``, ``start_at`` and ``seeded`` do not apply) — and
      takes off on Run (:func:`op_take_off`) or, for ``"prompt"``, the
      session's next prompt (:func:`on_prompt`).

    * ``attach`` (an EXISTING session): the cursor starts at ``start_at`` or at
      the first non-``agent`` step — the work the agent did is the agent step.
      ``busy`` (that work is still going: the agent is working, still
      loading, or its task waits in its queue): the leading agent step is
      that work — it starts ``running`` (nothing is sent) and ends when the
      turn settles. ``busy`` says why (``"working"``: the turn is under way,
      so the stop counts it as started — a turn that ended a moment before
      the row said so must not wait two hours for "the agent to start"). Skipping it started a review of a branch with nothing on
      it yet.
    * ``seeded`` (the session was created — or is being created by intake —
      with the plan's first agent step as its INITIAL prompt): that step is
      already running, so the driver never sends it a second time.
      ``intake`` (:func:`arm_pending`) on a PR (subject ``kind`` ``pr``):
      that prompt was built by intake from the PR's comments open right
      then — recorded as the step's
      ``detail.pr_comments_at``, so a later Reviews stop counts those as
      handed to the agent already (:func:`_handed_at`).
    * otherwise the cursor is at 0, pending.

    Steps before the cursor are recorded ``skipped`` (history ``jumped``).
    A halted flight it replaces on ``session`` is appended to ``replaced``.
    Raises :class:`FlightError` (``in_flight`` 409, ``unknown_step`` 400).
    """
    ts = float(now if now is not None else time.time())
    steps = copy.deepcopy(plan["steps"])
    ready = start_on in ("prompt", "run")
    cursor = 0 if ready else start_cursor(plan, start_at, attach)
    in_progress = bool(
        busy
        and attach
        and not ready
        and not start_at
        and _first_agent_index(steps) == 0
    )
    if in_progress:
        cursor = 0
    work_at = 0 if in_progress else -1
    passed_sent = False
    if (
        sent
        and attach
        and not ready
        and start_at
        and cursor < len(steps)
        and steps[cursor]["kind"] == "agent"
    ):
        if busy:
            work_at = cursor
        else:
            passed_sent = True
    flight = _normalize_flight(
        "pending",
        {
            "id": "pending",
            "plan_id": plan.get("id") or "",
            "plan_name": plan.get("name") or "",
            "steps": steps,
            "subject": subject or {"kind": "manual"},
            "session": session,
            "repo_root": repo_root,
            "branch": branch,
            "state": READY if ready else "running",
            "cursor": cursor,
            "started": ts,
            "updated": ts,
            "by": by,
            "start_on": start_on if ready else "now",
            "ready_since": ts if ready else 0.0,
            **({"auto": True} if auto else {}),
        },
    )
    if flight is None:
        raise FlightError("bad_plan", 400, "the route has no stops")
    if ready:
        return _put_new(flight, replaced)
    for i, s in enumerate(flight["steps"][:cursor]):
        flight["step_states"][s["id"]]["state"] = "skipped"
        flight["step_states"][s["id"]]["since"] = ts
        if attach and not start_at:
            # One line per stop passed over, saying why (it had no prompt).
            _hist(
                flight,
                ts,
                s["id"],
                "skipped",
                "no prompt to send — the session's own work counts as this stop",
            )
    if cursor and (start_at or not attach):
        _hist(
            flight,
            ts,
            steps[cursor - 1]["id"],
            "jumped",
            note
            or "started at %s"
            % (steps[cursor]["title"] if cursor < len(steps) else "the end"),
        )
    elif note and not cursor:
        _hist(flight, ts, steps[0]["id"], "noted", note)
    first_agent = _first_agent_index(flight["steps"])
    if passed_sent:
        sid = steps[cursor]["id"]
        flight["step_states"][sid]["state"] = "skipped"
        flight["step_states"][sid]["since"] = ts
        _hist(
            flight,
            ts,
            sid,
            "skipped",
            "its prompt went out already — the session's work counts as this stop",
        )
        cursor += 1
        flight["cursor"] = cursor
    if work_at >= 0:
        ss = flight["step_states"][steps[work_at]["id"]]
        ss["state"] = "running"
        ss["since"] = ts
        ss["detail"] = {"seeded": True}
        if busy == "working":
            ss["detail"]["worked_at"] = ts
        _hist(
            flight,
            ts,
            steps[work_at]["id"],
            "started",
            "the session's work in progress",
        )
    elif seeded and not attach and first_agent == cursor and cursor < len(steps):
        ss = flight["step_states"][steps[cursor]["id"]]
        ss["state"] = "running"
        ss["since"] = ts
        ss["detail"] = {"seeded": True}
        if intake and flight["subject"].get("kind") == "pr":
            ss["detail"]["pr_comments_at"] = ts
        _hist(flight, ts, steps[cursor]["id"], "started", "the session's first prompt")
    if cursor >= len(steps):
        _finish(flight, "done", "", ts)
    return _put_new(flight, replaced)


def arm_pending(
    title: str,
    plan_id: str,
    subject,
    by: str = "intake",
    replaced: Optional[list] = None,
    branch: str = "",
    auto: bool = False,
) -> dict:
    """The intake hook: a ``running`` flight for ``title`` BEFORE its session
    exists (keyed like autopilot — an intake title is deterministic). The plan's
    first agent step is the session's initial prompt (the intake-built one), so
    it is recorded as already running. ``branch``: the branch the start will
    cut (fills ``{branch}``). Raises :class:`FlightError` (``unknown_plan``
    404, ``in_flight`` 409)."""
    plan = get_plan(plan_id)
    if plan is None:
        raise FlightError("unknown_plan", 404, "no such saved route: %s" % plan_id)
    who = by if by in BY_KINDS or str(by).startswith("agent:") else "intake"
    return take_off(
        plan,
        session=str(title or ""),
        subject=_normalize_subject(subject),
        by=who,
        seeded=True,
        replaced=replaced,
        branch=str(branch or ""),
        intake=True,
        auto=bool(auto),
    )


# --------------------------------------------------------------------------- #
# Carrying on: where an earlier flight of the same route stopped
# --------------------------------------------------------------------------- #
#: ``start_at`` that means "where the earlier flight of this route stopped, or
#: the normal start when there is none" (:func:`resume_point`).
RESUME = "resume"
#: The states of an earlier flight a new one may carry on from: it did not
#: finish (``done`` did; ``grounded`` / ``ready`` never flew).
CARRY_ON_FROM = frozenset({"cancelled", "halted", "running", "waiting_you", "paused"})
#: The states a flight may be flown again from (:func:`again_plan`).
AGAIN_FROM = frozenset({"cancelled", "done", "halted"})
#: Branches too common to say two flights worked on the same thing.
SHARED_BRANCHES = frozenset({"main", "master", "staging", "develop", "dev", "trunk"})
_SHARED_BRANCHES = SHARED_BRANCHES
_PASSED_STATES = ("done", "skipped")


def reached(flight: dict) -> int:
    """The index of the first stop ``flight`` had not finished: from its
    cursor on, the first that is neither done nor skipped (``len(steps)``
    when it got past every one). Pure."""
    steps = flight.get("steps") or []
    states = flight.get("step_states") or {}
    k = min(max(int(flight.get("cursor") or 0), 0), len(steps))
    while (
        k < len(steps)
        and (states.get(steps[k].get("id")) or {}).get("state") in _PASSED_STATES
    ):
        k += 1
    return k


def own_steps(flight: dict) -> List[dict]:
    """``flight``'s stops without the "Your checks" stops the route added
    itself for owed checks (``owed_perch``, and every id in ``owed_added``: one
    in front of a stop that cannot be undone, one at the end): what the
    person drew."""
    added = {str(flight.get("owed_perch") or "")}
    added.update(str(a) for a in flight.get("owed_added") or [])
    added.discard("")
    return [
        s
        for s in flight.get("steps") or []
        if isinstance(s, dict) and s.get("id") not in added
    ]


def carry_index(flight: dict) -> int:
    """Where ``flight`` carries on, as an index into :func:`own_steps`: the
    first of its own stops it had not finished (:func:`reached`; standing on
    its end perch = past every own stop) — but never past a Verify stop whose
    check it still owed the person: the earliest of those, so that check runs
    (and is asked) again. ``len(own_steps)`` = it got past them all. Pure."""
    steps = flight.get("steps") or []
    own = own_steps(flight)
    k = reached(flight)
    here = steps[k].get("id") if k < len(steps) else None
    ids = [s.get("id") for s in own]
    if here in ids:
        k_own = ids.index(here)
    else:
        # On a stop the route added: the next of its own stops (none = the end).
        after = [x.get("id") for x in steps[k + 1 :] if isinstance(x, dict)]
        k_own = next((ids.index(x) for x in after if x in ids), len(own))
    owed = {e.get("step") for e in flight.get("owed") or [] if isinstance(e, dict)}
    for i, s in enumerate(own[:k_own]):
        if s.get("id") in owed:
            return i
    return k_own


def _stop_key(step: dict) -> tuple:
    return (step.get("kind"), str(step.get("title") or "").strip().lower())


def _same_stop(
    steps: List[dict], old: List[dict], k: int, by_id: bool
) -> Optional[int]:
    """The index in ``steps`` of ``old[k]``: by id (and kind) when ``by_id``,
    else (or when the id is gone) the same occurrence of its kind + title."""
    target = old[k]
    if by_id:
        for i, s in enumerate(steps):
            if s.get("id") == target.get("id") and s.get("kind") == target.get("kind"):
                return i
    key = _stop_key(target)
    nth = sum(1 for s in old[:k] if _stop_key(s) == key)
    for i, s in enumerate(steps):
        if _stop_key(s) == key:
            if nth == 0:
                return i
            nth -= 1
    return None


def _all_flown_before(
    steps: List[dict], i: int, old: List[dict], states: dict, by_id: bool
) -> bool:
    """Whether every stop of ``steps`` before ``i`` was done (or skipped) by
    the earlier flight: its own stop of that id when ``by_id``, else an
    unused stop of the same kind + title. A stop of the new route the old one
    never flew must not be skipped by carrying on."""
    passed = [
        s for s in old if (states.get(s.get("id")) or {}).get("state") in _PASSED_STATES
    ]
    by = {s.get("id"): s for s in old}
    pool: Dict[tuple, int] = {}
    for s in passed:
        pool[_stop_key(s)] = pool.get(_stop_key(s), 0) + 1
    for s in steps[:i]:
        mine = by.get(s.get("id")) if by_id else None
        if mine is not None and mine.get("kind") == s.get("kind"):
            if (states.get(mine.get("id")) or {}).get("state") not in _PASSED_STATES:
                return False
            continue
        key = _stop_key(s)
        if not pool.get(key):
            return False
        pool[key] -= 1
    return True


def _ended_at(flight: dict) -> float:
    return float(
        flight.get("finished") or flight.get("updated") or flight.get("started") or 0
    )


def resume_point(plan: dict, previous: Sequence[dict]) -> Optional[dict]:
    """Where a new flight of ``plan`` carries on from the earlier flights
    ``previous`` (those on the same session, branch or subject —
    :func:`resume_candidates`), newest first: the first that did not finish
    (:data:`CARRY_ON_FROM`) and whose carry-on stop (:func:`carry_index`: its
    first unfinished stop, or the earliest Verify stop that still owed a
    check) is a stop of ``plan`` — matched by id when it flew the same saved
    plan, else by kind + title in order — and every stop of ``plan`` before
    it was done (or skipped) by that flight. ``None`` = the normal start:
    nothing matches, the newest flight of this very plan landed (``done``),
    or the point is the first stop anyway. Pure.

    → ``{stop, index, title, from_flight, session, state, reason, at,
    in_progress}`` (``state`` / ``reason`` the earlier flight's, ``at`` when
    it ended or last moved; ``in_progress``: the stop is an Agent stop that
    was running — its prompt went out already, so it must not be sent
    again)."""
    steps = list(plan.get("steps") or [])
    pid = str(plan.get("id") or "")
    if not steps:
        return None
    for f in sorted(previous, key=lambda x: -float(x.get("started") or 0.0)):
        if f.get("free") or f.get("edits_default"):
            continue
        same = bool(pid) and pid != ADHOC_PLAN_ID and f.get("plan_id") == pid
        state = f.get("state")
        if state == "done" and same:
            return None
        if state not in CARRY_ON_FROM:
            continue
        old = own_steps(f)
        k = carry_index(f)
        if k >= len(old):
            if same:
                return None
            continue
        i = _same_stop(steps, old, k, same)
        if i is None:
            continue
        if i == 0:
            return None
        olds = f.get("step_states") or {}
        if not _all_flown_before(steps, i, old, olds, same):
            continue
        return {
            "stop": steps[i]["id"],
            "index": i,
            "title": steps[i].get("title") or steps[i]["id"],
            "from_flight": f.get("id") or "",
            "session": f.get("session") or "",
            "state": state,
            "reason": f.get("reason") or "",
            "at": _ended_at(f),
            "in_progress": was_sent(f, old[k]) and steps[i].get("kind") == "agent",
        }
    return None


def was_sent(flight: dict, step: dict) -> bool:
    """Whether ``step`` of ``flight`` is an Agent stop whose prompt already
    went out: it was running (sent, or the session's own first prompt) when
    the flight ended. Pure."""
    if step.get("kind") != "agent":
        return False
    ss = (flight.get("step_states") or {}).get(step.get("id")) or {}
    return ss.get("state") == "running"


def _same_subject(a: Optional[dict], b: Optional[dict]) -> bool:
    a, b = a or {}, b or {}
    return (
        a.get("kind") in ("ticket", "pr", "issue")
        and a.get("kind") == b.get("kind")
        and bool(a.get("id"))
        and str(a.get("id")) == str(b.get("id"))
        and str(a.get("source") or "") == str(b.get("source") or "")
    )


def same_folder(a: str, b: str) -> bool:
    """Both set and the same folder (normalised, not resolved). Pure."""
    return bool(a) and bool(b) and os.path.normpath(a) == os.path.normpath(b)


_same_folder = same_folder


def resume_candidates(
    flights: Sequence[dict],
    *,
    session: str = "",
    repo_root: str = "",
    branch: str = "",
    subject: Optional[dict] = None,
    exclude: Sequence[str] = (),
) -> List[dict]:
    """The flights a start may carry on from (:func:`resume_point`): those on
    ``session``, on ``branch`` of ``repo_root`` (never a shared branch —
    :data:`SHARED_BRANCHES`: unrelated work shares those), or of the same
    ticket / PR / issue ``subject`` — but none in ``exclude`` (ids). Pure."""
    out = []
    skip = set(exclude or ())
    for f in flights:
        if f.get("id") in skip:
            continue
        on_session = bool(session) and f.get("session") == session
        on_branch = (
            bool(branch)
            and branch not in SHARED_BRANCHES
            and f.get("branch") == branch
            and same_folder(repo_root, f.get("repo_root") or "")
        )
        if on_session or on_branch or _same_subject(subject, f.get("subject")):
            out.append(f)
    return out


def resume_at(
    plan: dict, start_at: str, previous: Sequence[dict]
) -> Tuple[str, Optional[dict]]:
    """``start_at`` for a start: an explicit stop id stays as it is (a stop
    whose id IS ``"resume"`` too); :data:`RESUME` becomes the
    :func:`resume_point` stop's id, or "" (the normal start) when there is
    none → ``(start_at, resume)``. Pure."""
    at = str(start_at or "").strip()
    if at != RESUME or any(s.get("id") == RESUME for s in plan.get("steps") or []):
        return at, None
    point = resume_point(plan, previous)
    return (point["stop"] if point else ""), point


def carry_on_note(point: dict) -> str:
    """The history line of a flight that carries on from ``point``."""
    why = point.get("reason") or point.get("state") or ""
    return "carried on where route %s stopped%s, at %s" % (
        point.get("from_flight") or "?",
        " (%s)" % why if why else "",
        point.get("title") or point.get("stop"),
    )


def again_plan(flight: dict, at: str = "") -> Tuple[dict, str, bool]:
    """``(plan, start_at, in_progress)`` to fly ``flight`` again: its own
    stops (as they were when it ended, nothing of their state, without the
    end perch it added for owed checks — the checks themselves are not
    carried: their Verify stop runs again and asks again), starting at ``at``
    — a stop id of it; "" or :data:`RESUME` = :func:`carry_index` (the first
    stop it had not finished, the earliest Verify stop that still owed a
    check), or the first stop when it got past them all. ``in_progress``:
    that implicit start is an Agent stop whose prompt went out already
    (:func:`was_sent`). Raises :class:`FlightError` (``not_flown`` 409 for a
    chain that never flew, ``in_flight`` 409 for one still going,
    ``unknown_step`` 400). Pure."""
    if flight.get("edits_default") or flight.get("state") in (GROUNDED, READY):
        raise FlightError(
            "not_flown", 409, "this route has not flown yet — Run it instead"
        )
    if flight.get("state") not in AGAIN_FROM:
        raise FlightError(
            "in_flight",
            409,
            "this route is still going (%s) — press Carry on or Run it again instead"
            % flight.get("state"),
        )
    own = own_steps(flight)
    steps = [{k: copy.deepcopy(v) for k, v in s.items()} for s in own]
    if not steps:
        raise FlightError("bad_plan", 400, "the route has no stops")
    plan = {
        "id": flight.get("plan_id") or ADHOC_PLAN_ID,
        "name": flight.get("plan_name") or "",
        "session": _blank_session(),
        "steps": steps,
    }
    want = str(at or "").strip()
    if want and want != RESUME:
        if want not in [s["id"] for s in steps]:
            raise FlightError("unknown_step", 400, "no stop %s on this route" % want)
        return plan, want, False
    k = carry_index(flight)
    if k >= len(steps):
        return plan, steps[0]["id"], False
    return plan, steps[k]["id"], was_sent(flight, own[k])


def op_carry_on(
    flight: dict,
    session: str,
    cursor: int,
    note: str,
    now: Optional[float] = None,
    working: bool = False,
) -> dict:
    """Move an armed intake flight (nothing of it has run but the seeded
    first prompt, which never went out) onto ``session`` — the session that
    already holds its branch — starting at ``cursor``: every stop state is
    reset, those before ``cursor`` are recorded skipped, and the history
    says why (``note``). ``working``: the stop at ``cursor`` is an Agent stop
    whose prompt that session is already working on — it starts running on
    that work, nothing is sent."""
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    steps = flight["steps"]
    cursor = max(0, min(int(cursor), len(steps)))
    flight["session"] = session
    flight["gone_since"] = 0.0
    flight["cursor"] = cursor
    for i, s in enumerate(steps):
        st = _blank_step_state()
        if i < cursor:
            st["state"] = "skipped"
            st["since"] = ts
        flight["step_states"][s["id"]] = st
    flight["state"] = "running"
    flight["reason"] = ""
    flight["updated"] = ts
    _hist(
        flight,
        ts,
        steps[cursor - 1]["id"] if cursor else (steps[0]["id"] if steps else ""),
        "jumped" if cursor else "noted",
        note,
    )
    if working and cursor < len(steps) and steps[cursor]["kind"] == "agent":
        ss = flight["step_states"][steps[cursor]["id"]]
        ss.update(state="running", since=ts, detail={"seeded": True, "worked_at": ts})
        _hist(
            flight, ts, steps[cursor]["id"], "started", "the session's work in progress"
        )
    if cursor >= len(steps):
        _finish(flight, "done", "", ts)
    return flight


#: The ``plan_id`` of a flight drawn at take-off rather than from a saved plan.
ADHOC_PLAN_ID = "adhoc"


def adhoc_plan(
    raw_steps,
    base: Optional[dict] = None,
    name: str = "",
    id_map: Optional[dict] = None,
) -> dict:
    """The plan an ad-hoc ``POST /api/flights/start`` flies: ``raw_steps``
    validated like a plan's (strict: :class:`PlanError` with ``steps[i]…``),
    after ``base``'s steps when a ``plan_id`` came too — those keep their ids,
    the given ones take the next free ``sN``. Alone, the given steps are
    numbered ``s1..sN`` and the plan is :data:`ADHOC_PLAN_ID`.

    The author's own ids are not kept, but what names them follows: a Loop's
    ``back_to`` naming one of the given steps is re-aimed at its new id, and
    ``id_map`` (a dict, filled in place) maps each author id to its new id —
    the caller translates a ``start_at`` with it."""
    if not isinstance(raw_steps, list):
        raise PlanError("steps is a list", "steps")
    was = [_text(s.get("id"), 32) if isinstance(s, dict) else "" for s in raw_steps]
    stripped = [dict(s, id="") if isinstance(s, dict) else s for s in raw_steps]
    given = normalize_steps(stripped, strict=True)
    if base is not None:
        if len(base["steps"]) + len(given) > MAX_STEPS:
            raise PlanError("a route has at most %d stops" % MAX_STEPS, "steps")
        _renumber_after(base["steps"], given)
    _follow_loop_targets(given, was)
    if id_map is not None:
        id_map.update({old: st["id"] for old, st in zip(was, given) if old})
    if base is None:
        return {
            "id": ADHOC_PLAN_ID,
            "name": _text(name, 120) or "Ad-hoc route",
            "session": _blank_session(),
            "steps": given,
        }
    steps = copy.deepcopy(base["steps"])
    return dict(copy.deepcopy(base), steps=steps + given)


def _blank_session() -> dict:
    return {"repo_path": "", "program": "", "model": "", "in_place": False}


def _sid_number(sid: str) -> int:
    m = re.match(r"^s(\d+)$", str(sid or ""))
    return int(m.group(1)) if m else 0


def _renumber_after(existing: List[dict], new: List[dict], used=()) -> None:
    """Give each of ``new`` the next free ``sN`` after every id in
    ``existing`` (and ``used``: ids history still names), in place."""
    n = max(
        [_sid_number(s["id"]) for s in existing] + [_sid_number(u) for u in used] + [0]
    )
    for s in new:
        n += 1
        s["id"] = "s%d" % n


def with_lead(
    plan: dict, lead: List[dict], start_at: str = "", attach: bool = False
) -> Tuple[dict, str]:
    """``plan`` with ``lead`` (absorbed ship steps) placed where its flight
    starts — before the plan's own steps from that point — and the
    ``start_at`` that makes the flight begin on the first of them. Steps
    before the start are recorded skipped either way. Raises
    :class:`FlightError` ``unknown_step`` / :class:`PlanError` (over 40)."""
    if not lead:
        return plan, start_at
    cursor = start_cursor(plan, start_at, attach)
    steps = copy.deepcopy(plan["steps"])
    if len(steps) + len(lead) > MAX_STEPS:
        raise PlanError("a route has at most %d stops" % MAX_STEPS, "steps")
    lead = copy.deepcopy(lead)
    _renumber_after(steps, lead)
    return (
        dict(plan, steps=steps[:cursor] + lead + steps[cursor:]),
        lead[0]["id"],
    )


#: Which ship rung a session stage proves done (``autopilot._STAGE_ACHIEVED``).
_STAGE_RUNG = {"committed": "commit", "pushed": "push", "pr": "pr"}


def absorb_steps(rec: Optional[dict], stage: str) -> List[dict]:
    """The ship steps that carry on an armed fast-track run ``rec`` (the
    autopilot record) from the observed session ``stage``: every rung after
    the one the stage proves, up to the run's target (its ``lane``, else its
    ``depth``), in :data:`_DEPTH_ORDER` order. ``merge`` is never proven by a
    stage. ``ask_first`` lands on the one step the run would have asked
    before — the commit for a commit lane, else the push — and only while
    that ask is still ahead (the record is held short of its lane). The run's
    own commit message rides along unless it was a placeholder. Pure."""
    if not rec:
        return []
    lane = str(rec.get("lane") or "")
    depth = str(rec.get("depth") or "")
    target = lane if lane in SHIP_LANES else depth
    if target not in SHIP_LANES:
        return []
    got = _STAGE_RUNG.get(str(stage or ""), "")
    first = _DEPTH_ORDER.index(got) + 1 if got else _DEPTH_ORDER.index("commit")
    rungs = [
        r
        for r in _DEPTH_ORDER[first : _DEPTH_ORDER.index(target) + 1]
        if r in SHIP_LANES
    ]
    held = (
        bool(rec.get("ask_first"))
        and depth in _DEPTH_ORDER
        and _DEPTH_ORDER.index(depth) < _DEPTH_ORDER.index(target)
    )
    ask_at = "commit" if target == "commit" else "push"
    message = (
        ""
        if rec.get("message_auto") or rec.get("message_written")
        else _text(rec.get("message"), 500)
    )
    return [
        normalize_step(
            {
                "kind": "ship",
                "config": {
                    "lane": r,
                    "ask_first": held and r == ask_at,
                    "message": message,
                },
            },
            i,
        )
        for i, r in enumerate(rungs)
    ]


def note_absorbed(
    flight: dict, lead_ids: List[str], halted: str = "", now: Optional[float] = None
) -> dict:
    """History for the steps a start took over from a fast-track run (an
    ``added`` event on the first of them; a run that had stopped keeps its
    reason there)."""
    ts = float(now if now is not None else time.time())
    titles = [s["title"] for s in flight["steps"] if s["id"] in lead_ids]
    if not titles:
        return flight
    note = "taken over from this session's Fast-track: %s" % " → ".join(titles)
    if halted:
        note += " (it had stopped: %s)" % halted
    _hist(flight, ts, lead_ids[0], "added", note)
    return flight


# --------------------------------------------------------------------------- #
# Lease, prune
# --------------------------------------------------------------------------- #
def claim(
    flight_id: str, owner: str, now: Optional[float] = None
) -> Tuple[Optional[dict], bool]:
    """Take or refresh the driver lease (autopilot's :func:`claim`, per
    flight). ``(flight, took_over)`` or ``(None, False)`` while another live
    server holds it. A new owner re-earns the current step's idle dwell."""
    if not flight_id or not owner:
        return None, False
    ts = float(now if now is not None else time.time())
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        f = flights.get(flight_id)
        if f is None:
            return None, False
        held = f["owner"]
        if held and held != owner and ts - f["owner_at"] <= LEASE_STALE_S:
            return None, False
        took = held != owner
        f["owner"] = owner
        f["owner_at"] = ts
        if took:
            f["boot"] = owner
            cur = _current(f)
            if cur is not None:
                f["step_states"][cur["id"]]["detail"].pop("idle_since", None)
        _save_flights_locked(flights)
    return copy.deepcopy(f), took


def _prune_needed(flights: Dict[str, dict], live: set, ts: float) -> bool:
    """Whether :func:`prune` would write anything. Reads only."""
    for f in flights.values():
        if f["state"] not in UNFINISHED or not f["session"]:
            continue
        if f["session"] in live:
            if f["gone_since"]:
                return True
            continue
        if not f["gone_since"]:
            return True  # newly gone: the stamp is a write
        gone_for = ts - max(f["gone_since"], f["started"] + ARM_GRACE_S - GONE_GRACE_S)
        if gone_for > GONE_GRACE_S:
            return True  # the grace is up: cancel it
    return False


def refresh_leases(flight_ids, owner: str, now: Optional[float] = None) -> int:
    """Refresh ``owner``'s lease on each of ``flight_ids`` it already holds,
    in ONE write of the store (:func:`claim` writes the whole store per
    flight). Never takes a lease over: that stays :func:`claim`'s. Returns
    how many were refreshed."""
    ids = [str(i) for i in (flight_ids or []) if i]
    if not ids or not owner:
        return 0
    ts = float(now if now is not None else time.time())
    done = 0
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        for fid in ids:
            f = flights.get(fid)
            if f is None or f["owner"] != owner or f["state"] in FINAL:
                continue
            f["owner_at"] = ts
            done += 1
        if done:
            _save_flights_locked(flights)
    return done


def prune(live_titles, now: Optional[float] = None) -> List[dict]:
    """Cancel unfinished flights whose session has been gone longer than
    :data:`GONE_GRACE_S` (a flight armed before its session exists keeps
    :data:`ARM_GRACE_S` from take-off). Returns the cancelled flights (the
    driver announces them)."""
    live = set(live_titles or [])
    ts = float(now if now is not None else time.time())
    out = []
    # The driver calls this every pass. Most passes change nothing, so the
    # decision is made on the cached read first: no lock file, no re-read and
    # no copy of the whole store unless a flight really has to be written.
    with _LOCK:
        if not _prune_needed(_cached_flights_locked(), live, ts):
            return out
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        changed = False
        for f in flights.values():
            if f["state"] not in UNFINISHED or not f["session"]:
                continue
            if f["session"] in live:
                if f["gone_since"]:
                    f["gone_since"] = 0.0
                    changed = True
                continue
            if not f["gone_since"]:
                f["gone_since"] = ts
                changed = True
            gone_for = ts - max(
                f["gone_since"], f["started"] + ARM_GRACE_S - GONE_GRACE_S
            )
            if gone_for > GONE_GRACE_S:
                _finish(f, "cancelled", "its session is gone", ts)
                out.append(copy.deepcopy(f))
                changed = True
        if changed:
            _save_flights_locked(flights)
    return out


# --------------------------------------------------------------------------- #
# Views
# --------------------------------------------------------------------------- #
def _current(flight: dict) -> Optional[dict]:
    c = flight["cursor"]
    return flight["steps"][c] if 0 <= c < len(flight["steps"]) else None


def _actor(step: dict, ss: dict) -> str:
    if step["kind"] == "you" or ss["state"] == "waiting_you":
        return "you"
    return STEP_KINDS[step["kind"]]["actor"]


def step_view(flight: dict) -> dict:
    """``{id, kind, title, state, actor}`` of the current step (``{}`` past the
    end)."""
    cur = _current(flight)
    if cur is None:
        return {}
    ss = flight["step_states"][cur["id"]]
    out = {
        "id": cur["id"],
        "kind": cur["kind"],
        "title": cur["title"],
        "state": ss["state"],
        "actor": _actor(cur, ss),
        "note": ss["note"],
        "since": ss["since"],
    }
    lo, hi = current_group(flight)
    if hi - lo > 1:
        # Round 20: the cursor stands on a parallel group — every member.
        out["parallel"] = [
            {
                "id": s["id"],
                "kind": s["kind"],
                "title": s["title"],
                "state": flight["step_states"][s["id"]]["state"],
                "actor": _actor(s, flight["step_states"][s["id"]]),
                "note": flight["step_states"][s["id"]]["note"],
            }
            for s in flight["steps"][lo:hi]
        ]
    return out


def join_dto(flight: dict) -> Optional[dict]:
    """``{waiting, total}`` while the current step (an agent step that waits
    for its workers, or a join) has workers outstanding, else None."""
    cur = _current(flight)
    if cur is None or flight["state"] not in UNFINISHED:
        return None
    if cur["kind"] != "join" and not (
        cur["kind"] == "agent" and cur["config"].get("join", True)
    ):
        return None
    d = flight["step_states"][cur["id"]]["detail"]
    waiting = _int(d.get("waiting"), 0, 0, 10000)
    if not waiting:
        return None
    return {"waiting": waiting, "total": _int(d.get("total"), waiting, waiting, 10000)}


def branch_step(flight: dict, child: str, created: Optional[float] = None) -> str:
    """The step of ``flight`` during which worker ``child`` was spawned: the
    split that names it, else the step whose ``since`` ≤ ``created`` < the
    next started step's ``since``, else the current step."""
    for s in flight["steps"]:
        if s["kind"] == "split" and child in (
            flight["step_states"][s["id"]]["detail"].get("children") or []
        ):
            return s["id"]
    cur = _current(flight) or flight["steps"][-1]
    if not created:
        return cur["id"]
    found = ""
    for s in flight["steps"]:
        since = flight["step_states"][s["id"]]["since"]
        if since <= 0:
            continue
        if since <= created:
            found = s["id"]
        else:
            break
    return found or cur["id"]


def row_dto(
    title: str, parent: str = "", created: Optional[float] = None
) -> Optional[dict]:
    """The ``flight`` field of a session's ``/api/instances`` row, or None.

    ``parent`` (the row's live parent) adds ``branch: {parent, step}`` while
    the parent is in a flight — a worker drawn as a branch of that flight. A
    worker with no flight of its own then gets a dto with only that: ``id``
    ``""``, ``state`` ``""`` (never live, so nothing reads it as a flight)."""
    f = for_session(title)
    pf = for_session(parent) if parent and parent != title else None
    branch = (
        {"parent": parent, "step": branch_step(pf, title, created)}
        if pf is not None
        else None
    )
    if f is None:
        if branch is None:
            return None
        return {
            "id": "",
            "plan_name": pf["plan_name"],
            "cursor": 0,
            "total": 0,
            "state": "",
            "reason": "",
            "step": None,
            "join": None,
            "branch": branch,
        }
    step = step_view(f)
    return {
        "id": f["id"],
        "plan_name": f["plan_name"],
        "cursor": f["cursor"],
        "total": len(f["steps"]),
        "state": f["state"],
        "reason": f["reason"],
        "step": _row_step(f, step) if step else None,
        "join": join_dto(f),
        "branch": branch,
        # Who started it (``user`` / ``schedule`` / ``hook`` / …) and, for a
        # run that started by itself and didn't succeed, why — with the fix
        # and what Retry does (core.unattended; docs/web-api.md).
        "by": f.get("by") or "user",
        "failure": _unattended_failure(f),
        **(
            # Checks a Verify stop left for the end (``ask`` "end"), while
            # the route still flies: the list, and its line.
            {"owed": owed_groups(f["owed"]), "owed_note": owed_line(f)}
            if f.get("owed")
            else {}
        ),
    }


def _unattended_failure(f: dict) -> Optional[dict]:
    """The row's ``flight.failure`` (core.unattended.failure_of), None on
    any error — a row build never fails on it."""
    try:
        from backend.web.core import unattended

        return unattended.failure_of(f)
    except Exception:  # noqa: BLE001
        return None


def _row_step(f: dict, step: dict) -> dict:
    """The session row's ``flight.step``: ``{id, kind, title, state, actor,
    note}`` plus ``failed_reason`` when the stop failed — so the phone page
    and the pane strip can say WHY a stop waits — and ``gap`` ``{kind, why,
    how}`` when a push failed for want of a remote or a sign-in. A stop parked because its
    result could not be read (:func:`unread_ask`) adds ``ask: "unread"`` and
    ``said`` (what it said, at most :data:`ROW_SAID_CHARS`), so the phone
    page offers that ask's own answers."""
    out = {k: step[k] for k in ("id", "kind", "title", "state", "actor")}
    out["note"] = str(step.get("note") or "")
    ss = f["step_states"].get(step["id"]) or {}
    detail = ss.get("detail") or {}
    failed = detail.get("failed_reason")
    if failed:
        out["failed_reason"] = str(failed)
        # A push or PR that failed for want of a remote or a sign-in: no
        # agent can fix that (core.remote_gap, judge 7 daily 2). The phone's
        # tile and the desktop's rows offer Skip / Run it again instead.
        if step.get("kind") in ("ship", "ticket"):
            try:
                from backend.web.core import remote_gap as _gap

                gap = _gap.of_failure("%s %s" % (failed, out["note"]))
            except Exception:  # noqa: BLE001 — a row build never fails on it
                gap = None
            if gap:
                out["gap"] = {k: gap[k] for k in ("kind", "why", "how")}
    elif ss.get("state") == "waiting_you" and detail.get("ask") == ASK_UNREAD:
        out["ask"] = ASK_UNREAD
        said = str(detail.get("said") or "").strip()
        if len(said) > ROW_SAID_CHARS:
            said = said[: ROW_SAID_CHARS - 1].rstrip() + "…"
        out["said"] = said
    return out


def you_text(flight: dict) -> Tuple[str, List[str]]:
    """What a parked step asks of you: ``(text, items)`` — at a parallel
    group, the member parked on you (:func:`waiting_step`)."""
    cur = waiting_step(flight)
    if cur is None:
        return "", []
    d = flight["step_states"][cur["id"]]["detail"]
    if d.get("failed_reason"):
        return "%s failed: %s" % (cur["title"], d["failed_reason"]), []
    if cur["kind"] == "you" and d.get("owed"):
        # A perch asking for the checks Verify stops left for the end: its
        # sentence, its own items, then each owed check under its stop.
        note = str(flight["step_states"][cur["id"]].get("note") or "")
        items = list(cur["config"].get("items") or [])
        for g in d["owed"] if isinstance(d["owed"], list) else []:
            if isinstance(g, dict):
                items += [
                    "%s: %s" % (g.get("title") or "Verify", i)
                    for i in g.get("items") or []
                ]
        return note or cur["config"].get("text") or cur["title"], items
    if cur["kind"] in ("you", "someone"):
        # A perch, yours or someone else's (docs/flights.md "Round 15"):
        # the bell says what was asked, not the stop's name.
        return cur["config"].get("text") or cur["title"], list(
            cur["config"].get("items") or []
        )
    if cur["kind"] == "verify":
        items = [str(i) for i in d.get("items") or []]
        if d.get("ask") in ("blocked", "memory", "confirm"):
            # Why the check came to you (flights._verify_guard /
            # _judge_verify): the stop's own sentence, not a count.
            note = str(flight["step_states"][cur["id"]].get("note") or "")
            return ("%s: %s" % (cur["title"], note) if note else cur["title"]), items
        return (
            "Check %d step%s" % (len(items), "" if len(items) == 1 else "s"),
            items,
        )
    if d.get("ask") == ASK_UNREAD:
        # "Security review finished but its result could not be read".
        note = str(flight["step_states"][cur["id"]].get("note") or "")
        return note or cur["title"], []
    if cur["kind"] == "review" and d.get("ask") == "unresolved":
        # "2 findings still open after 3 rounds": the stop's own sentence.
        note = str(flight["step_states"][cur["id"]].get("note") or "")
        return ("%s: %s" % (cur["title"], note) if note else cur["title"]), []
    return cur["title"], []


#: The states a route ends in.
FINISHED_STATES = ("done", "halted", "cancelled")


def finish_title(flight: dict) -> str:
    """A finished route's headline, the same words everywhere it is said:
    "Route finished", "Route finished; CI failed and was skipped" or "Route
    stopped at Verify". A route that stopped, or passed a failure by
    skipping it, never reads a plain "finished" (day-two audit)."""
    if flight.get("state") in ("halted", "cancelled"):
        return "Route stopped at %s" % (step_view(flight).get("title") or "a stop")
    skipped = skipped_failures(flight)
    if not skipped:
        return "Route finished"
    return "Route finished; %s failed and %s skipped" % (
        ", ".join(skipped[:3]) + (" and more" if len(skipped) > 3 else ""),
        "was" if len(skipped) == 1 else "were",
    )


def skipped_failures(flight: dict) -> List[str]:
    """The titles of the stops that failed and were moved past
    (``on_fail: skip``), in route order."""
    states = flight.get("step_states") or {}
    out: List[str] = []
    for s in flight.get("steps") or []:
        ss = states.get(s.get("id")) if isinstance(s, dict) else None
        if not isinstance(ss, dict) or ss.get("state") != "failed":
            continue
        if (ss.get("detail") or {}).get("moved_on"):
            out.append(
                re.sub(r"\s+", " ", str(s.get("title") or s.get("kind") or "a stop"))
            )
    return out


def event_data(flight: dict) -> dict:
    """The ``flight.*`` event payload (docs/flights.md "Events")."""
    step = step_view(flight)
    detail = "%s · %s" % (flight["plan_name"], step.get("title") or flight["state"])
    if flight["state"] == "waiting_you":
        text, _items_ = you_text(flight)
        detail = "%s: %s" % (flight["session"] or flight["plan_name"], text)
    elif flight["state"] == "paused" and flight["reason"] == HALT_POINT:
        # A halt point pauses (docs/vocabulary.md), it never "halts": the
        # bell's words, "paused before Push — your halt point" (round 5).
        detail = "%s: paused before %s — your halt point" % (
            flight["session"] or flight["plan_name"],
            step.get("title") or "the next stop",
        )
    elif flight["state"] == "paused":
        detail = "%s: paused" % (flight["session"] or flight["plan_name"])
    elif flight["state"] == READY:
        detail = "%s: ready · %s" % (
            flight["session"] or flight["plan_name"],
            (
                "runs on your next prompt"
                if flight.get("start_on") == "prompt"
                else "runs when you press Run"
            ),
        )
    elif flight["state"] in ("halted", "cancelled") and flight["reason"]:
        detail = "%s: %s" % (flight["plan_name"], flight["reason"])
    elif flight["state"] == "halted":
        # No reason kept: at least where it stopped (day-two audit: the
        # push read "Route finished" over "plan · step").
        detail = "%s: stopped at %s" % (
            flight["plan_name"],
            step.get("title") or "a stop",
        )
    elif flight["state"] == "cancelled":
        detail = "%s: stopped" % flight["plan_name"]
    elif flight["state"] == "done":
        detail = "%s finished" % flight["plan_name"]
        skipped = skipped_failures(flight)
        if skipped:
            # A failed stop set to move on is passed, not fine: the finish
            # says so, never a plain "finished".
            detail += "; %s failed and %s skipped" % (
                ", ".join(skipped[:3]) + (" and more" if len(skipped) > 3 else ""),
                "was" if len(skipped) == 1 else "were",
            )
    extra = {}
    if flight["state"] in FINISHED_STATES:
        # The push's headline (notify "flight_finished" is "{title}").
        extra["title"] = finish_title(flight)
    return {
        **extra,
        "id": flight["id"],
        "plan_name": flight["plan_name"],
        "session": flight["session"],
        "state": flight["state"],
        "cursor": flight["cursor"],
        "step": (
            {k: step.get(k) for k in ("id", "kind", "title", "state")} if step else {}
        ),
        "reason": flight["reason"],
        "detail": detail[:300],
    }


# --------------------------------------------------------------------------- #
# The pure planner
# --------------------------------------------------------------------------- #
def _wait(note: str, **detail) -> dict:
    out = {"action": "wait", "note": note}
    if detail:
        out["detail"] = detail
    return out


def wait_seconds(config: dict) -> int:
    """A Wait's length in seconds (`seconds`, else the older `minutes`)."""
    s = int(config.get("seconds") or 0)
    return s if s > 0 else int(config.get("minutes") or 0) * 60


def duration_word(seconds: float) -> str:
    """ "45 s", "10 min", "1 h 30 min", "2 h" — a duration as a box says it."""
    n = int(round(max(0.0, float(seconds))))
    if n < 60:
        return "%d s" % n
    if n % 3600 == 0:
        return "%d h" % (n // 3600)
    if n < 3600:
        return (
            "%d min" % (n // 60) if n % 60 == 0 else "%d min %d s" % (n // 60, n % 60)
        )
    return "%d h %d min" % (n // 3600, (n % 3600) // 60)


def _mins(seconds: float) -> str:
    """:func:`duration_word` to the whole minute ("23 h 5 min", "12 min"),
    seconds only under a minute — a countdown that doesn't tick every pass."""
    n = max(0.0, float(seconds))
    return duration_word(n if n < 60 else (int(n) // 60) * 60)


_ACTIVITY_WORDS = {
    "working": "the agent is working",
    "clarify": "the agent is asking you something",
    "limit": "usage limit — waiting for the window to reopen",
    "offline": "the agent is offline",
    "": "the agent's state is unknown",
}


def _session_hold(flight: dict, step: dict, sess: dict) -> Optional[dict]:
    """A visible wait while the session cannot take this step, else None."""
    if step["kind"] not in SESSION_KINDS:
        return None
    if not flight["session"]:
        if flight.get("free") and step["kind"] in FOLDER_KINDS:
            return None  # runs in the chain's folder; no session needed
        return _wait("no session yet")
    if not sess.get("present"):
        if sess.get("pending"):
            return _wait("the session is starting")
        return _wait("waiting for %s to start" % flight["session"])
    if sess.get("status") == "loading":
        return _wait("the session is starting")
    if sess.get("status") == "paused":
        return _wait("the session is paused — resume it to carry on")
    # A SLEEPING session is not a hold: the sleep sweep only ever stops an idle
    # agent, so its turn is over (see :func:`_settle`), and a step that types
    # into it wakes it first (the driver's ``sleep.ensure_awake``). Waiting on
    # it instead would park a flight forever behind a sweep that put it there
    # BECAUSE it was waiting.
    return None


def _settle(
    detail: dict,
    sess: dict,
    since: float,
    now: float,
    need_work: bool = True,
    deadline: float = AGENT_START_DEADLINE_S,
) -> Optional[dict]:
    """The agent-settled gate (autopilot's ``_agent_settled`` + ``worked_at``):
    a wait/fail action while the agent's turn is not over, else None."""
    upd = {}
    worked = float(detail.get("worked_at") or 0.0)
    activity = "idle" if sess.get("sleeping") else str(sess.get("activity") or "")
    if not worked and (
        activity == "working"
        or float(sess.get("turn_ended_at") or 0.0) > since
        or float(sess.get("worked_at") or 0.0) > since
    ):
        worked = now
        upd["worked_at"] = now
    if sess.get("limited") or activity == "limit":
        return _wait(_ACTIVITY_WORDS["limit"], idle_since=None, **upd)
    if activity != "idle":
        return _wait(
            _ACTIVITY_WORDS.get(activity, "the agent is %s" % activity),
            idle_since=None,
            **upd,
        )
    if sess.get("queue_pending"):
        return _wait("the prompt queue still has work", idle_since=None, **upd)
    if sess.get("background_waiting"):
        return _wait(
            "a background job the agent started is still waiting",
            idle_since=None,
            **upd,
        )
    idle_since = detail.get("idle_since")
    if idle_since is None:
        return _wait("the agent just went idle", idle_since=now, **upd)
    if now - float(idle_since) < IDLE_SETTLE_S:
        return _wait("confirming the agent is done", **upd)
    if need_work and not worked:
        if now - since > deadline:
            return {
                "action": "fail",
                "reason": "the agent never started working in %s — look at its "
                "window, then press Run it again" % duration_word(deadline),
            }
        return _wait("waiting for the agent to start", **upd)
    return None


def _merge_detail(action: dict, upd: dict) -> dict:
    if upd:
        action.setdefault("detail", {}).update(upd)
    return action


# --- Receipts -------------------------------------------------------------------
#: A receipt (``detail.receipt`` on ``done``) is what the stop did, in a few
#: words: the box shows it once the stop has flown.
MAX_RECEIPT = 80
_PR_NUMBER_RE = re.compile(r"/(?:pull|pulls|merge_requests)/(\d+)")


def plural(n: int, word: str) -> str:
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _span(seconds: float) -> str:
    """A duration a person reads: ``"12 min"``, ``"2 h 5 min"``."""
    m = max(1, int(round(max(0.0, seconds) / 60.0)))
    if m < 60:
        return "%d min" % m
    return "%d h" % (m // 60) + (" %d min" % (m % 60) if m % 60 else "")


def _receipt(action: dict, text: str) -> dict:
    """``action`` (a ``done``) carrying ``text`` as its receipt."""
    action.setdefault("detail", {})["receipt"] = str(text)[:MAX_RECEIPT]
    return action


def ship_receipt(lane: str, url: str = "") -> str:
    """A ship stop's receipt: ``"PR #291"`` for the pr lane (from the PR's
    url), else what the lane did."""
    if lane == "pr":
        m = _PR_NUMBER_RE.search(str(url or ""))
        return "PR #%s" % m.group(1) if m else "PR opened"
    return {"commit": "committed", "push": "pushed", "merge": "merged"}.get(
        lane, "shipped"
    )


def ticket_receipt(config: dict) -> str:
    """A ticket stop's receipt: ``"→ Done"`` when it moved the ticket, else
    ``"commented"``."""
    state = str((config or {}).get("state") or "").strip()
    if state:
        return "→ %s" % state
    return "commented" if (config or {}).get("comment") else "nothing to do"


def _judge_agent(flight, step, ss, obs, now) -> dict:
    d = ss["detail"]
    need = not d.get("no_prompt")
    sess = obs.get("session") or {}
    held = _settle(d, sess, ss["since"], now, need_work=need)
    kids = obs.get("children")
    if not step["config"].get("join", True) or not isinstance(kids, list):
        if held is not None:
            return held
        return _receipt(
            {"action": "done", "note": "the agent's turn settled"},
            "settled after %s" % _span(now - ss["since"]),
        )
    view = join_view(kids, d, ss["since"], now)
    upd = view["detail"] if (view["total"] or "children" in d) else {}
    if held is not None:
        return _merge_detail(held, upd)
    if view["waiting"]:
        return _wait(view["note"], **upd)
    if sess.get("messages_pending"):
        # A worker's report is typed into the agent once it is idle: the agent
        # has not read it yet, so its turn is not over.
        return _wait(
            "a worker's report is on its way to the agent", idle_since=None, **upd
        )
    if view["last_finish"] and float(d.get("idle_since") or 0.0) < view["last_finish"]:
        # The last worker finished after the agent went idle: give the agent
        # one settle window to pick its report up before calling it done.
        return _wait("the agent is reading its workers' reports", idle_since=now, **upd)
    return _receipt(
        _merge_detail(
            {
                "action": "done",
                "note": (
                    "the agent and its %d worker%s are done"
                    % (view["total"], "" if view["total"] == 1 else "s")
                    if view["total"]
                    else "the agent's turn settled"
                ),
            },
            upd,
        ),
        "settled after %s" % _span(now - ss["since"]),
    )


# --- Fan-out and join ---------------------------------------------------------
#: A worker's idle-settle gates — ``wait_for_session``'s (``backend/mcp/
#: tools.py`` SETTLE_CLAUDE_S / SETTLE_OTHER_S / OFFLINE_DONE_S /
#: DISPATCH_QUIET_S), so a join and an orchestrator's wait agree on "finished".
CHILD_SETTLE_CLAUDE_S = 8.0
CHILD_SETTLE_OTHER_S = 30.0
CHILD_OFFLINE_DONE_S = 30.0
#: A worker this young that idles has not visibly started its task yet.
CHILD_QUIET_S = 60.0
#: Child states: still going (``working``, ``asking``) or finished.
CHILD_OPEN = ("working", "asking")


def child_settle_s(provider: str) -> float:
    return CHILD_SETTLE_CLAUDE_S if provider == "claude" else CHILD_SETTLE_OTHER_S


def child_state(child: dict, prev: Optional[dict], since: float, now: float) -> dict:
    """One worker's join entry ``{title, state, report?}`` from its observed
    facts (``present``, ``status``, ``activity``, ``activity_since``,
    ``sleeping``, ``held``, ``queue_pending``, ``background_waiting``,
    ``messages_pending``, ``created``, ``settle_s``, ``report``). ``state`` is
    ``working | asking | done | failed | gone``.

    Finished = a report newer than ``since`` (``failed`` when it says so), or
    idle-settled by ``wait_for_session``'s gates, or offline long enough, or
    closed / deleted. A ``blocked`` report is a question: ``asking`` until the
    worker works again (``prev`` remembers that it did)."""
    out: dict = {"title": str(child.get("title") or "")}
    if not child.get("present") or child.get("status") == "paused":
        out["state"] = "gone"
        return out
    activity = str(child.get("activity") or "")
    if child.get("sleeping") and activity == "offline":
        activity = "idle"  # asleep: stopped only once its turn was over
    act_since = _float(child.get("activity_since"))
    rep = child.get("report") if isinstance(child.get("report"), dict) else None
    if rep is not None and _float(rep.get("ts")) <= since:
        rep = None  # an earlier step's report
    if rep is not None:
        rts = _float(rep.get("ts"))
        out["report"] = {
            "id": str(rep.get("id") or ""),
            "status": str(rep.get("status") or ""),
            "summary": str(rep.get("summary") or ""),
            "ts": rts,
        }
        busy_again = activity not in ("idle", "offline") and act_since > rts
        status = out["report"]["status"]
        if status == "blocked":
            resumed = busy_again or (
                isinstance(prev, dict)
                and prev.get("state") in ("working", "done")
                and ((prev.get("report") or {}).get("id") == out["report"]["id"])
            )
            if not resumed:
                out["state"] = "asking"
                return out
        elif not busy_again:
            out["state"] = "failed" if status == "failed" else "done"
            return out
    out["state"] = _activity_state(child, activity, act_since, now)
    return out


def _activity_state(child: dict, activity: str, act_since: float, now: float) -> str:
    """``wait_for_session``'s observed verdict for a worker with no report:
    ``done`` once idle-settled (or offline long enough), else open."""
    if activity == "clarify":
        return "asking"
    if child.get("status") == "loading" or child.get("held"):
        return "working"
    if activity == "offline":
        if act_since > 0 and now - act_since >= CHILD_OFFLINE_DONE_S:
            return "done"
        return "working"
    if activity != "idle":
        return "working"
    if (
        child.get("queue_pending")
        or child.get("background_waiting")
        or child.get("messages_pending")
    ):
        return "working"
    if act_since <= 0:
        return "working"  # a placeholder idle the tick has not probed yet
    settle = _float(child.get("settle_s"), CHILD_SETTLE_OTHER_S)
    if now - act_since < settle:
        return "working"
    if now - _float(child.get("created")) < CHILD_QUIET_S:
        return "working"
    return "done"


def join_view(children: List[dict], detail: dict, since: float, now: float) -> dict:
    """The join over ``children`` (observed facts, see :func:`child_state`):
    ``{detail: {waiting, total, children}, waiting, total, note, failed,
    last_finish}``. ``detail`` is the step's own (its last entries are the
    ``prev`` each worker is judged against)."""
    prev = {
        str(e.get("title") or ""): e
        for e in detail.get("children") or []
        if isinstance(e, dict)
    }
    kids = [c for c in children if isinstance(c, dict) and c.get("title")]
    entries = [child_state(c, prev.get(str(c["title"])), since, now) for c in kids]
    open_ = [e for e in entries if e["state"] in CHILD_OPEN]
    asking = [e["title"] for e in entries if e["state"] == "asking"]
    failed = [e for e in entries if e["state"] == "failed"]
    # When the last worker finished (its report, else when it went idle): the
    # agent step gives its agent one settle window after it.
    last = 0.0
    for e, c in zip(entries, kids):
        if e["state"] in ("done", "failed"):
            at = _float((e.get("report") or {}).get("ts")) or _float(
                c.get("activity_since")
            )
            last = max(last, at)
    if asking:
        note = "worker%s %s %s asking" % (
            "" if len(asking) == 1 else "s",
            ", ".join(asking[:4]) + (" …" if len(asking) > 4 else ""),
            "is" if len(asking) == 1 else "are",
        )
    elif open_:
        note = "waiting for %d of %d worker%s" % (
            len(open_),
            len(entries),
            "" if len(entries) == 1 else "s",
        )
    else:
        note = ""
    return {
        "detail": {"waiting": len(open_), "total": len(entries), "children": entries},
        "waiting": len(open_),
        "total": len(entries),
        "note": note,
        "failed": failed,
        "last_finish": last,
    }


def split_step_before(flight: dict, index: Optional[int] = None) -> Optional[dict]:
    """The nearest ``split`` step before ``index`` (default: the cursor)."""
    i = flight["cursor"] if index is None else index
    for s in reversed(flight["steps"][: max(0, i)]):
        if s["kind"] == "split":
            return s
    return None


def spawned_titles(flight: dict, index: Optional[int] = None) -> List[str]:
    """The workers the nearest split before ``index`` spawned (``of: spawned``)."""
    s = split_step_before(flight, index)
    if s is None:
        return []
    kids = flight["step_states"][s["id"]]["detail"].get("children") or []
    return [str(t) for t in kids if isinstance(t, str) and t]


def join_since(flight: dict) -> float:
    """What a join step counts reports from: the step before it began (the
    agent or split that put the workers to work), else the join itself."""
    i = flight["cursor"]
    own = flight["step_states"][flight["steps"][i]["id"]]["since"]
    if i > 0:
        before = flight["step_states"][flight["steps"][i - 1]["id"]]["since"]
        if before > 0:
            return min(before, own) if own else before
    return own


def split_prompts(config: dict, flight: dict) -> List[str]:
    """A split step's worker prompts: one per non-empty line, or the one line
    ``count`` times; ``{index}`` (1-based) and ``{n}`` filled, plus the
    flight's own placeholders."""
    lines = [
        ln.strip() for ln in str(config.get("prompts") or "").splitlines() if ln.strip()
    ][:MAX_SPLIT]
    if len(lines) == 1:
        lines = lines * _int(config.get("count"), 1, 1, MAX_SPLIT)
    n = len(lines)
    return [
        fill_prompt(ln, flight).replace("{index}", str(i + 1)).replace("{n}", str(n))
        for i, ln in enumerate(lines)
    ]


def _judge_join(flight, step, ss, obs, now) -> dict:
    kids = obs.get("children")
    if not isinstance(kids, list):
        return _wait("looking for the workers")
    view = join_view(kids, ss["detail"], join_since(flight), now)
    upd = view["detail"]
    if step["config"].get("on_failed", "halt") == "halt" and view["failed"]:
        bad = view["failed"][0]
        return {
            "action": "fail",
            "reason": "worker %s failed: %s"
            % (
                bad["title"],
                (bad.get("report") or {}).get("summary") or "no summary",
            ),
            "detail": upd,
        }
    if view["waiting"]:
        return _wait(view["note"], **upd)
    words = join_words(upd.get("children") or [])
    return _receipt(
        {
            "action": "done",
            "note": words if view["total"] else "no workers to wait for",
            "detail": upd,
        },
        words if view["total"] else "no workers",
    )


def join_words(entries: Sequence[dict]) -> str:
    """How a join's workers ended, every one counted: "all 3 workers
    finished" only when each did, else "3 of 5 finished, 1 closed, 1
    failed" (day-two audit: a closed or failed worker was counted among
    "all finished")."""
    n = len(entries)
    by: Dict[str, int] = {}
    for e in entries:
        st = str(e.get("state") or "")
        by[st] = by.get(st, 0) + 1
    done = by.get("done", 0)
    if done == n:
        return "all %d worker%s finished" % (n, "" if n == 1 else "s")
    parts = ["%d of %d finished" % (done, n)]
    for st, word in (("gone", "closed"), ("failed", "failed")):
        if by.get(st):
            parts.append("%d %s" % (by[st], word))
    return ", ".join(parts)


def _ours(flight: dict, rec: dict, lane: str) -> bool:
    """Whether an autopilot record is the one THIS flight armed for ``lane`` —
    a person's own ⏩ run on the same session is not this step's outcome."""
    return (
        rec.get("source") == "flight"
        and rec.get("item") == flight["id"]
        and (rec.get("lane") or rec.get("depth")) == lane
    )


_BUSY_NOTE = "this session's own Fast-track is already shipping it — stop that or wait"


def _judge_ship(flight, step, ss, obs, now) -> dict:
    rec = obs.get("autopilot")
    lane = step["config"]["lane"]
    if not rec:
        # The record can be gone once its lane has finished (Just the agent
        # picked, a reset, a restart's prune). A rung git proves reached is
        # DONE: recording it failed made Retry ship it a second time.
        reached = agent_did(step, obs)
        if reached is not None:
            receipt = str((reached.get("detail") or {}).get("receipt") or "")
            detail = {"receipt": receipt}
            if (reached.get("detail") or {}).get("url"):
                detail["url"] = reached["detail"]["url"]
            return {"action": "done", "note": receipt, "detail": detail}
        return {
            "action": "fail",
            "reason": "the shipping for %s was turned off before it finished — "
            "press Run it again to ship it, or Skip" % step["title"],
        }
    if not _ours(flight, rec, lane):
        return _wait(_BUSY_NOTE)
    if (
        rec.get("state") == "running"
        and not int(rec.get("commits") or 0)
        and not rec.get("step")
    ):
        # The lane has not acted ("already at pr — waiting for new work"):
        # when git says the agent did this rung itself, the stop is done.
        did = agent_did(step, obs)
        if did is not None:
            return did
    out = _judge_ship_lane(step, rec, lane)
    fix = lane_fix(flight, step, rec)
    if fix is not None:
        out["fix"] = fix
    return out


#: The Ship lane a session's git stage proves is done (autopilot
#: ``_STAGE_ACHIEVED``, from ``agent_state._session_stage``): a clean tree with
#: commits ahead of its base is ``committed``, origin holding HEAD is
#: ``pushed``, an open PR for the branch is ``pr``. A dirty tree is ``agent``
#: (nothing proven) — uncommitted work means Commit still has work. Merge is
#: never proven by a stage.
STAGE_RUNG = {"committed": "commit", "pushed": "push", "pr": "pr"}


def agent_did(step: dict, obs: dict) -> Optional[dict]:
    """A Ship stop the agent already did itself (docs/vision/fixwire.md "Done
    by the agent"): a ``done`` action with ``by_agent`` and ``detail.by`` =
    "agent", when the session's git stage (``obs["git"]``: ``stage``,
    ``pr_url``, ``ahead``) is at or past the stop's lane and the agent is not
    mid-turn; None otherwise. Pure."""
    lane = str(step["config"].get("lane") or "")
    git = obs.get("git") if isinstance(obs.get("git"), dict) else {}
    got = STAGE_RUNG.get(str(git.get("stage") or ""))
    if lane not in SHIP_LANES or lane == "merge" or not got:
        return None
    if SHIP_LANES.index(got) < SHIP_LANES.index(lane):
        return None
    if (obs.get("session") or {}).get("activity") == "working":
        return None  # its turn may still add work: let the lane wait for it
    url = str(git.get("pr_url") or (obs.get("session") or {}).get("pr_url") or "")
    ahead = _int(git.get("ahead"), 0, 0, 10**6)
    if lane == "commit":
        receipt = "already committed" + (
            " · " + plural(ahead, "commit") if ahead else ""
        )
    elif lane == "push":
        receipt = "already pushed"
    else:
        receipt = ship_receipt("pr", url)
    detail: dict = {"by": "agent", "receipt": receipt}
    if url and lane == "pr":
        detail["url"] = url
    return {
        "action": "done",
        "note": "done by the agent — " + receipt,
        "detail": detail,
        "by_agent": True,
    }


def _judge_ship_lane(step, rec, lane) -> dict:
    state = rec.get("state")
    if state == "done" and _awaiting_go(rec):
        return _wait("waiting for your go — it asks before it ships")
    if state == "done":
        receipt = ship_receipt(lane, rec.get("url") or "")
        if rec.get("base_note") and lane in ("pr", "merge"):
            # "PR #291 · Using main: this repository has no staging branch"
            receipt += " · " + str(rec["base_note"])
        return _receipt({"action": "done", "note": rec.get("url") or ""}, receipt)
    if state == "halted":
        return {"action": "fail", "reason": rec.get("reason") or "shipping stopped"}
    return _wait(rec.get("note") or "shipping: %s" % (rec.get("step") or lane))


#: The autopilot ladder (``autopilot.DEPTH_ORDER``); the ship lanes share its
#: rung names.
_DEPTH_ORDER = ("off", "agent", "commit", "push", "pr", "merge")


def _awaiting_go(rec: dict) -> bool:
    """``lanes.awaiting_approval``: an ask-first record parked done at its held
    rung, short of its lane."""
    if not rec.get("ask_first"):
        return False
    lane, held = str(rec.get("lane") or ""), str(rec.get("depth") or "")
    if lane not in _DEPTH_ORDER or held not in _DEPTH_ORDER:
        return False
    return _DEPTH_ORDER.index(held) < _DEPTH_ORDER.index(lane)


def _judge_verify(flight, step, ss, obs, now) -> dict:
    """A Verify stop (docs/flights.md "Verify stops"): SELF-VERIFY — the
    session's own agent is told to verify the work it just did; it writes its
    own steps and walks them, and tells the person about any only they can do.

    * no check from this attempt yet → start one (``agent_run``); one already
      running when the stop arrived is waited on rather than restarted;
    * ``verifying`` → wait (the guard: progress, stall nudge, budget close);
    * ``needs_you`` → park on the person until they confirm (``POST
      /api/test-plans/{id}/confirm``, or Done here = "verified") — it never
      passes silently;
    * ``passed`` → done; ``failed`` → fail with the failing steps (HALTS the
      route by default); ``blocked`` (closed, its session gone, no steps) →
      park on the person with the reason: Retry or Skip.

    ``who`` "you" asks a person to sign off even when every step passes;
    "agent" has the agent attempt a person's steps with its own tools."""
    v = obs.get("verify") or {}
    d = ss["detail"]
    if v.get("env_missing"):
        return {
            "action": "fail",
            "reason": "no environment named %s in this repo — edit this stop's "
            "Where, or Skip" % v["env_missing"],
            "no_fix": True,
        }
    if v.get("plan_gone"):
        # Its record was deleted (by hand, a cleanup): nothing to wait on.
        return {
            "action": "fail",
            "reason": "the check's record is gone — press Run it again for a new one",
            "no_fix": True,
        }
    if not v.get("plan") and str(v.get("error") or "").strip():
        # Reading the check failed: say so now, never "getting the check
        # ready" for an hour.
        why = str(v["error"]).strip()[:300]
        return {
            "action": "you",
            "note": "the check couldn't be read: %s — press Run it again, or Skip"
            % why,
            "detail": dict(
                ask="blocked",
                items=[
                    "The check couldn't be read (%s) — press Run it again or Skip" % why
                ],
            ),
        }
    if not v.get("plan"):
        if now - ss["since"] > VERIFY_WRITE_DEADLINE_S:
            return {
                "action": "fail",
                "reason": "no check could be set up for this branch in %s — "
                "press Run it again, or Skip" % duration_word(VERIFY_WRITE_DEADLINE_S),
                "no_fix": True,
            }
        return _wait("getting the check ready")
    up = {"plan": v["plan"], "branch": v.get("branch") or flight.get("branch") or ""}
    gate = _verify_ready_gate(step["config"], ss, v, now)
    if gate:
        return _wait(gate, **up)
    state = v.get("state") or ""
    latest = float(v.get("latest_run_at") or 0.0)
    if state == "running" and not d.get("run_started") and not d.get("adopted_run_at"):
        # A check already under way when the stop got here (started from the
        # session's own Verify): this attempt waits on it, never restarts it.
        return _wait(
            "the agent is verifying its work", **dict(up, adopted_run_at=latest)
        )
    guard = _verify_guard(ss, v, now, up)
    if guard is not None:
        return guard
    started = float(d.get("run_started_at") or 0.0) if d.get("run_started") else 0.0
    mine = latest > 0 and (
        latest >= float(ss["since"] or 0.0) - 1.0
        or (started and latest >= started - 1.0)
        or latest == float(d.get("adopted_run_at") or -1.0)
    )
    if not mine:
        if d.get("run_started"):
            return _wait("starting the check", **up)
        return {
            "action": "run",
            "phase": "agent_run",
            "note": "the agent is verifying its work",
            "detail": up,
        }
    outcome = str(v.get("outcome") or "")
    if outcome == "verifying" and state != "running":
        outcome = "blocked"  # released without a report (window gone, deadline)
    if outcome == "passed":
        return _receipt(
            {"action": "done", "note": "verified"},
            _verify_receipt(v),
        )
    if outcome == "failed":
        failed = list(v.get("failed") or [])
        if failed:
            return {
                "action": "fail",
                "reason": _verify_failed_reason(failed, v.get("failed_notes")),
            }
        return {
            "action": "fail",
            "reason": "a person said it doesn't work"
            + (": %s" % v["outcome_note"] if v.get("outcome_note") else ""),
        }
    if outcome == "needs_you":
        items = [str(i) for i in v.get("confirm_items") or []][:40]
        if not items:
            items = ["Every step passed — confirm it works"]
        if step["config"].get("ask") == "end":
            # "Carry on, ask me at the end": the stop is done, the person's
            # checks are owed on the flight and asked for once, before the
            # route finishes (:func:`_owe`, :func:`_owed_perch`). The plan
            # stays needs_you until they confirm — never a pass.
            return _receipt(
                {
                    "action": "done",
                    "note": "%s for you, asked at the end"
                    % plural(len(items), "check"),
                    "detail": dict(up, owes=len(items)),
                    "owe": {"plan": v["plan"], "items": items, "run_at": latest},
                },
                _verify_receipt(v),
            )
        return {
            "action": "you",
            "note": (
                "%d step%s for you to check, then confirm"
                % (len(items), "" if len(items) == 1 else "s")
                if v.get("confirm_items")
                else "confirm the check"
            ),
            "detail": dict(up, ask="confirm", items=items),
        }
    why = _verify_blocked_why(v)
    return {
        "action": "you",
        "note": "the check couldn't finish: %s" % why,
        "detail": dict(
            up,
            ask="blocked",
            items=["%s — press Run it again, or Skip" % why],
        ),
    }


def _verify_guard(ss: dict, v: dict, now: float, up: dict) -> Optional[dict]:
    """What keeps a Verify stop from being SILENTLY stuck, or None.

    * The memory guard refused the check's session (``d.run_wait`` "memory",
      set by the driver from the run route's ``reason``): wait with the reason
      on screen, retry every :data:`VERIFY_START_RETRY_S`, and after
      :data:`VERIFY_MEMORY_WAIT_S` park on the person.
    * The stop believes a check started but the checklist has no run from this
      attempt after :data:`VERIFY_START_CHECK_S`: fail, saying so. (This is
      also what rescues a route that started before refusals had reasons.)
    * A run is open: say its progress; nudge a checker whose turn is over and
      that has answered nothing for :data:`VERIFY_STALL_NUDGE_S` (once);
      close the check (unanswered → blocked) when the nudge changed nothing
      for :data:`VERIFY_STALL_CLOSE_S`, or past the run's budget."""
    d = ss["detail"]
    if d.get("run_wait") == "memory":
        since = float(d.get("memory_since") or ss["since"] or now)
        why = str(d.get("memory_detail") or "memory is low")
        if now - since > VERIFY_MEMORY_WAIT_S:
            return {
                "action": "you",
                "note": "couldn't start the check: %s" % why,
                "detail": dict(
                    up,
                    ask="memory",
                    items=[
                        "Free some memory (close a session or an app), then "
                        "press Run it again — or Skip this check",
                    ],
                ),
            }
        if now - float(d.get("last_try") or 0.0) >= VERIFY_START_RETRY_S:
            return {
                "action": "run",
                "phase": "agent_run",
                "note": "trying again to start the check",
                "detail": dict(up),
            }
        note = "waiting for memory to start the check (%s)" % why
        if now - since >= 60:
            note += " · waited %s" % _mins(now - since)
        return _wait(note, **up)
    state = v.get("state") or ""
    if d.get("run_started") and state != "running" and "latest_run_at" in v:
        started = float(d.get("run_started_at") or ss["since"] or 0.0)
        latest = float(v.get("latest_run_at") or 0.0)
        if latest < started - 1.0 and now - started > VERIFY_START_CHECK_S:
            if str(v.get("outcome") or "") == "blocked":
                # The run was released (its agent's window died …) and kept
                # its sentence: park on the person with it — blocked parks
                # on you, it never halts the route.
                why = _verify_blocked_why(v)
                return {
                    "action": "you",
                    "note": "the check couldn't finish: %s" % why,
                    "detail": dict(
                        up,
                        ask="blocked",
                        items=["%s — press Run it again, or Skip" % why],
                    ),
                }
            why = str(d.get("start_error") or "")
            return {
                "action": "fail",
                "reason": "the check never started"
                + (": %s" % why if why else "")
                + " — press Run it again, or Skip",
            }
    if state != "running":
        return None
    p = v.get("progress") if isinstance(v.get("progress"), dict) else {}
    started = float(p.get("started_at") or 0.0) or float(ss["since"] or now)
    quiet = now - (float(p.get("progress_at") or 0.0) or started)
    checker = v.get("checker") if isinstance(v.get("checker"), dict) else {}
    budget = float(v.get("run_budget_s") or 30 * 60.0)
    if now - started > budget + VERIFY_BUDGET_GRACE_S:
        return {
            "action": "run",
            "phase": "close",
            "note": "closing the check: it ran out of time",
            "detail": dict(
                up,
                close_reason="not checked: the check ran out of time (%d min)"
                % int(budget // 60),
            ),
        }
    nudged = float(d.get("nudged_at") or 0.0)
    if nudged:
        if now - nudged > VERIFY_STALL_CLOSE_S and quiet > VERIFY_STALL_CLOSE_S:
            return {
                "action": "run",
                "phase": "close",
                "note": "closing the check: the agent stopped answering",
                "detail": dict(
                    up, close_reason="not checked: the agent stopped answering"
                ),
            }
    elif quiet > VERIFY_STALL_NUDGE_S and str(checker.get("activity") or "") in (
        "idle",
        "",
    ):
        return {
            "action": "run",
            "phase": "nudge",
            "note": "nudging the agent: nothing new for %d min" % int(quiet // 60),
            "detail": dict(up),
        }
    answered, total = int(p.get("answered") or 0), int(p.get("total") or 0)
    note = "the agent is verifying its work"
    if total:
        note += " · %d of %d answered" % (answered, total)
    if quiet > 120:
        note += " · quiet %d min" % int(quiet // 60)
    if nudged:
        note += " · nudged"
    if checker.get("background_waiting"):
        note += " · its background job is still running"
    return _wait(note, **up)


def _verify_ready_gate(cfg: dict, ss: dict, v: dict, now: float) -> str:
    """Why the check may not start yet (``""``: it may). ``ready``: "now" —
    no gate; "on_branch" — the plan's commit has reached the environment's
    branch (``v["env_reached_at"]``), then ``ready_minutes`` (0 = the
    environment's deploy minutes) more; "after_prev" — that many minutes
    after this stop started (= the stop before finished). Without the
    environment's facts, "on_branch" on live falls back to the checklist's
    own live mark (``v["live"]``)."""
    ready = cfg.get("ready") or "now"
    where = str(cfg.get("where") or VERIFY_WHERE_BRANCH)
    if ready == "now":
        return ""
    env = v.get("env") if isinstance(v.get("env"), dict) else None
    minutes = _int(cfg.get("ready_minutes"), 0, 0, 1440)
    if not minutes and env is not None:
        minutes = _int(env.get("deploy_minutes"), 0, 0, 1440)
    if ready == "after_prev":
        start = float(ss.get("since") or 0.0)
        if minutes and now < start + minutes * 60:
            return "%d min for %s to be ready" % (
                max(1, int((start + minutes * 60 - now + 59) // 60)),
                "this branch" if where == VERIFY_WHERE_BRANCH else where,
            )
        return ""
    # on_branch
    if env is None:
        if v.get("live"):
            return ""
        return "waiting for the work to reach %s" % (
            v.get("live_branch") or "the %s branch" % where
        )
    reached = _float(v.get("env_reached_at"))
    if reached <= 0:
        return "waiting for the work to reach %s" % (
            env.get("branch") or "the %s branch" % where
        )
    if now < reached + minutes * 60:
        left = max(1, int((reached + minutes * 60 - now + 59) // 60))
        return "%d min for %s to be ready" % (left, where)
    return ""


#: How much of one failed step's evidence a halt reason carries.
VERIFY_EVIDENCE_CLIP = 160


def _verify_failed_reason(failed: list, notes=None) -> str:
    """``"Failed · 2: login works — saw: 500 on /login; logout works"`` — the
    count leads (the stop's face and the halted route say it), then which
    ones, each with what the agent saw (its evidence note, clipped) so the
    halt and the agent's fix prompt say what was seen. ``failed`` items are
    step texts or ``{"text", "note"}``; ``notes`` (``obs["failed_notes"]``,
    optional) runs parallel to plain texts."""
    notes = list(notes) if isinstance(notes, list) else []
    parts = []
    for k, item in enumerate(failed[:3]):
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("step") or "")
            note = str(item.get("note") or "")
        else:
            text, note = str(item), str(notes[k] if k < len(notes) else "")
        if "— saw:" in text:
            note = ""  # the driver's text carries its evidence already
        note = re.sub(r"\s+", " ", note).strip()
        if len(note) > VERIFY_EVIDENCE_CLIP:
            note = note[: VERIFY_EVIDENCE_CLIP - 1].rstrip() + "…"
        parts.append("%s — saw: %s" % (text, note) if note else text)
    more = " …" if len(failed) > 3 else ""
    return "Failed · %d: %s%s" % (len(failed), "; ".join(parts), more)


def _verify_blocked_why(v: dict) -> str:
    """Why a check ended blocked, in plain words, once ("not checked: " is a
    step note's prefix, not the stop's)."""
    why = str(v.get("outcome_note") or v.get("error") or "").strip()
    if why.lower().startswith("not checked:"):
        why = why[len("not checked:") :].strip()
    return why or "the check stopped before it finished"


def _verify_receipt(v: dict) -> str:
    """``"k of n"``: the steps with an answer, of all of them."""
    n = len(v.get("steps") or [])
    k = v.get("answered")
    if not isinstance(k, int):
        k = n - len(v.get("open_agent") or []) - len(v.get("open_human") or [])
    return "%d of %d" % (max(0, min(k, n)), n)


def _judge_wait(flight, step, ss, obs, now) -> dict:
    until = float(ss["detail"].get("until") or 0.0)
    if not until:
        return {"action": "run", "note": "setting the timer"}
    if now >= until:
        cfg = step["config"]
        return _receipt(
            {"action": "done", "note": ""},
            (
                "until %s" % cfg["until"]
                if cfg.get("until")
                else duration_word(wait_seconds(cfg))
            ),
        )
    return _wait("%s left" % _mins(until - now))


def _judge_reviews(flight, step, ss, obs, now) -> dict:
    cfg = step["config"]
    d = ss["detail"]
    sess = obs.get("session") or {}
    if not sess.get("pr_url"):
        if now - ss["since"] > NO_PR_DEADLINE_S:
            return {
                "action": "fail",
                "reason": "there is no pull request to watch — add an Open PR "
                "stop before this one, or Skip",
                "no_fix": True,
            }
        return _wait("waiting for the pull request")
    phase = d.get("phase") or "watch"
    if phase == "agent":
        held = _settle(d, sess, float(d.get("phase_since") or ss["since"]), now)
        if held is not None:
            return held
        return {"action": "run", "phase": "push", "note": "pushing the review fixes"}
    if phase == "push":
        rec = obs.get("autopilot")
        if not rec:
            return {
                "action": "fail",
                "reason": "the push of the review fixes was turned off before it "
                "finished — press Run it again to push them, or Skip",
            }
        if not _ours(flight, rec, "push"):
            return _wait(_BUSY_NOTE)
        if rec.get("state") == "halted":
            return {"action": "fail", "reason": rec.get("reason") or "the push stopped"}
        if rec.get("state") == "done":
            return _wait(
                "pushed — watching for new comments",
                phase="watch",
                quiet_since=now,
                idle_since=None,
            )
        if (
            rec.get("state") == "running"
            and not int(rec.get("commits") or 0)
            and not rec.get("step")
            and agent_did({"config": {"lane": "push"}}, obs) is not None
        ):
            # The lane has not acted ("already at pr — waiting for new work")
            # and git says there is nothing to push: the agent pushed the
            # round itself (its prompt tells it to commit and push), or the
            # round changed nothing (it only replied). Waiting on the lane
            # here sat out its 2-hour arm deadline and failed the stop while
            # the reviewer's new comments went unread: watch again instead.
            out = _wait(
                "pushed by the agent — watching for new comments",
                phase="watch",
                quiet_since=now,
                idle_since=None,
            )
            out["by_agent"] = True
            return out
        return _wait(rec.get("note") or "pushing the review fixes")
    r = obs.get("reviews") or {}
    ids = r.get("ids")
    who = str(cfg.get("require_reviewer") or "")
    if not isinstance(ids, list):
        # The comments could not be read: never "quiet" — a stop that ends
        # on a PR it could not read has reviewed nothing.
        return _reviews_unreadable(d, r, now)
    if d.get("unknown_since"):
        return _wait("watching for review comments", unknown_since=None)
    first: dict = {}
    if not d.get("seeded"):
        # What is already open on the PR is this stop's first round — unless
        # an earlier stop of this flight handed it to the agent already
        # (intake built the session's first prompt from the comments open
        # then). Those, and only those, start out seen.
        first.update(seen=_handed_comments(flight, step, ids, r), seeded=True)
    if who and not d.get("pr_since"):
        # The required reviewer's clock starts once there is a PR to review
        # and this stop is watching it, whichever came later.
        first["pr_since"] = now
    if first:
        return _wait("watching for review comments", **first)
    seen = set(review_key(i) for i in d.get("seen") or [])
    new = [str(i) for i in ids if review_key(i) not in seen]
    if new:
        if int(d.get("review_rounds") or 0) >= cfg["max_rounds"]:
            return {
                "action": "fail",
                "reason": "comments still open after %s — it needs a human review"
                % plural(cfg["max_rounds"], "round"),
                # Out of its own rounds: the agent's fix rounds on top would
                # start the count over and run them all again.
                "no_fix": True,
            }
        return {
            "action": "run",
            "phase": "send",
            "note": "%d new review comment%s for the agent"
            % (len(new), "" if len(new) == 1 else "s"),
            "comments": new,
        }
    name = str(r.get("reviewer_name") or who)
    if name:
        held = _required_reviewer(
            cfg, d, r.get("reviewer"), now, who=name, required=bool(who)
        )
        if held is not None:
            return held
        clean = _clean_review(d, r, name)
        if clean is not None:
            return clean
    quiet_since = float(d.get("quiet_since") or ss["since"])
    quiet = cfg["quiet_minutes"] * 60.0
    if now - quiet_since >= quiet:
        rounds = int(d.get("review_rounds") or 0)
        return _receipt(
            {
                "action": "done",
                "note": "no new review comments for %d min" % cfg["quiet_minutes"],
            },
            "%s, quiet" % (plural(rounds, "round") if rounds else "no rounds"),
        )
    return _wait(
        "quiet for %s of %d min" % (_mins(now - quiet_since), cfg["quiet_minutes"])
    )


#: A Reviews stop whose PR comments can't be read this long in a row fails
#: (saying why) instead of settling as "quiet" on a PR it never read.
REVIEWS_UNKNOWN_FAIL_S = 5 * 60.0


def _reviews_unreadable(d: dict, r: dict, now: float) -> dict:
    why = str(r.get("why") or "").strip() or "no answer about this PR's comments"
    since = _float(d.get("unknown_since")) or now
    if now - since >= REVIEWS_UNKNOWN_FAIL_S:
        return {
            "action": "fail",
            "reason": "can't read the PR's review comments: %s — fix that and "
            "press Run it again, or Skip" % why,
            "no_fix": True,
        }
    return _wait("can't read the review comments yet: %s" % why, unknown_since=since)


def _handed_at(flight: dict, step: dict) -> Optional[float]:
    """When an earlier stop of ``flight`` handed the PR's open comments to the
    agent: the newest ``pr_comments_at`` of an Agent stop before ``step``
    (intake's seeded first prompt, :func:`take_off` ``intake``), else None —
    no stop did, or it can't be told (a re-run wiped the record)."""
    at = None
    for s in flight["steps"][: _step_index(flight, step["id"])]:
        if s["kind"] != "agent":
            continue
        got = _float((flight["step_states"][s["id"]]["detail"]).get("pr_comments_at"))
        if got and (at is None or got > at):
            at = got
    return at


def _handed_comments(flight: dict, step: dict, ids: list, r: dict) -> List[str]:
    """Of the comments open when a Reviews stop begins (``ids``), those an
    earlier stop already handed to the agent: created (``r["created"]``, epoch
    seconds) no later than :func:`_handed_at`. A comment whose time is unknown
    was not handed — sending it again is the safe side."""
    at = _handed_at(flight, step)
    if at is None:
        return []
    created = r.get("created") if isinstance(r.get("created"), dict) else {}
    out = []
    for i in ids:
        t = _float(created.get(str(i)))
        if t and t <= at:
            out.append(str(i))
    return out


def _required_reviewer(
    cfg: dict,
    d: dict,
    rv,
    now: float,
    who: Optional[str] = None,
    required: bool = True,
) -> Optional[dict]:
    """A reviews stop's reviewer gate: None (open) once the reviewer ``who``
    (default ``require_reviewer``) has reviewed the PR's CURRENT head
    (``detail.reviewer_head`` == ``detail.head``); else a wait, failing once
    ``reviewer_wait_minutes`` have passed since this stop first saw that head
    (``head_since``, else ``pr_since``). Every new head — the first one seen,
    each push of the stop's own fixes — closes the gate again. Its review
    restarts the quiet clock: ``quiet_minutes`` is the wait after its review
    of this head, never a settle on a commit it has not looked at yet.

    ``required`` false is CodeRabbit found on the PR with no
    ``require_reviewer`` named (docs/flights.md "Reviews: done when clean"):
    the same wait, but once ``reviewer_wait_minutes`` pass without its review
    the gate opens (the quiet rule decides) instead of failing the stop.

    ``rv`` is the driver's :func:`flight_driver._reviewer_on_head` answer
    ``{"head", "since", "reviewed", "any", "skipped"}``, or None (GitHub
    could not be asked)."""
    who = who or cfg["require_reviewer"]
    rv = rv if isinstance(rv, dict) else None
    head = str((rv or {}).get("head") or "")
    known = str(d.get("head") or "")
    if known and d.get("reviewer_head") == known and head in ("", known):
        return None
    short = (head or known)[:7]
    upd: dict = {}
    if head and head != known:
        upd = {"head": head, "head_since": _float(rv.get("since")) or now}
        if not rv.get("reviewed"):
            return _wait("waiting for %s to review %s" % (who, short), **upd)
    if rv is not None and rv.get("reviewed") and head:
        return _wait(
            "%s reviewed %s — watching for new review comments" % (who, short),
            reviewer_head=head,
            quiet_since=now,
            **upd,
        )
    limit = cfg["reviewer_wait_minutes"]
    since = _float(d.get("head_since")) or _float(d.get("pr_since")) or now
    skipped = str((rv or {}).get("skipped") or "")
    instead = ' — it posted "%s" instead' % skipped if skipped else ""
    if now - since < limit * 60.0:
        return _wait(
            "waiting for %s to review%s%s (%s of %d min)"
            % (who, " " + short if short else "", instead, _mins(now - since), limit)
        )
    if not required:
        return None
    if rv is None:
        return {
            "action": "fail",
            "reason": "could not tell whether %s reviewed this PR — it needs a "
            "human review" % who,
            "no_fix": True,
        }
    what = (
        "this PR's latest commit (%s)" % short
        if rv.get("any") and short and not skipped
        else "this PR"
    )
    return {
        "action": "fail",
        "reason": "%s never reviewed %s%s — it needs a human review"
        % (who, what, instead),
        "no_fix": True,
    }


def _clean_review(d: dict, r: dict, who: str) -> Optional[dict]:
    """A Reviews stop's clean finish (docs/flights.md "Reviews: done when
    clean"), checked once nothing new is left to hand over and the reviewer
    gate is open: ``done`` when ``who`` has reviewed the PR's CURRENT head
    (``reviewer_head`` == ``head``), that head is not the one the last round
    was handed on (``round_head``: a round that pushed nothing has had no
    review of its work — the quiet rule waits for the reviewer's answers to
    its replies), and every review thread is resolved (``open_threads`` 0;
    unknown never is). Its review's body items were read with it: an
    actionable one would have been a new request. None otherwise."""
    head = str(d.get("head") or "")
    if not head or d.get("reviewer_head") != head:
        return None
    if head == str(d.get("round_head") or ""):
        return None
    threads = r.get("open_threads")
    if isinstance(threads, bool) or not isinstance(threads, int) or threads:
        return None
    rounds = int(d.get("review_rounds") or 0)
    return _receipt(
        {
            "action": "done",
            "note": "%s reviewed %s: nothing left to address" % (who, head[:7]),
        },
        "%s, clean review" % (plural(rounds, "round") if rounds else "no rounds"),
    )


#: A CI checks stop whose checks can't be read this long in a row fails
#: (saying why) instead of waiting out its timeout.
CHECKS_UNKNOWN_FAIL_S = 5 * 60.0


def _judge_checks(flight, step, ss, obs, now) -> dict:
    c = obs.get("checks") or {}
    verdict = c.get("verdict") or ""
    waited = now - ss["since"]
    if verdict == "ok":
        return _receipt({"action": "done", "note": "every check passed"}, "all green")
    if verdict == "none" and waited >= CHECKS_NONE_GRACE_S:
        return _receipt(
            {"action": "done", "note": "no checks report on this commit"}, "no checks"
        )
    if verdict == "failed":
        # Check names are the CI config's words, one clean line each.
        names = [untrusted_text.inline(n, 120) for n in c.get("failing") or []]
        return {
            "action": "fail",
            "reason": "failing checks: %s"
            % (", ".join(names[:8]) or "a check is failing"),
        }
    if verdict in ("", "unknown"):
        # The checks can't be read (no token, no remote, GitHub down): say
        # why, and fail after CHECKS_UNKNOWN_FAIL_S of it — never wait out
        # the whole timeout on something that will not change by itself.
        d = ss["detail"]
        why = str(c.get("why") or "").strip() or "no answer about this commit's checks"
        since = _float(d.get("unknown_since")) or now
        if now - since >= CHECKS_UNKNOWN_FAIL_S or (
            waited > step["config"]["timeout_minutes"] * 60.0
        ):
            return {
                "action": "fail",
                "reason": "can't read the CI checks: %s — fix that and press Run it again, or Skip"
                % why,
                # Not a red check: nothing the agent's fix round could mend.
                "no_fix": True,
            }
        return _wait("can't read the CI checks yet: %s" % why, unknown_since=since)
    if waited > step["config"]["timeout_minutes"] * 60.0:
        return {
            "action": "fail",
            "reason": "checks still not finished after %s — press Run it again to wait longer, "
            "or Skip" % duration_word(step["config"]["timeout_minutes"] * 60),
            "no_fix": True,
        }
    return _wait("checks are running", unknown_since=None)


def _judge_command(flight, step, ss, obs, now) -> dict:
    c = obs.get("command")
    if not c:
        return {
            "action": "run",
            "note": "running the command again (it was interrupted)",
        }
    if c.get("running"):
        lines = str(step["config"].get("command") or "").splitlines() or ["the command"]
        return _wait("running: %s" % lines[0][:80])
    out = str(c.get("output") or "")
    if c.get("exit") == 0:
        return {
            "action": "done",
            "note": "exit 0",
            "detail": {"output": out, "receipt": "exit 0"},
        }
    return {
        "action": "fail",
        "reason": "exited %s: %s" % (c.get("exit"), out[-2000:].strip() or "no output"),
        "detail": {"output": out},
    }


def _judge_rerun(flight, step, ss, obs, now) -> dict:
    """ticket / notify / you after a restart mid-effect: do it again."""
    return {"action": "run", "note": ""}


_JUDGES = {
    "agent": _judge_agent,
    "ship": _judge_ship,
    "verify": _judge_verify,
    "wait": _judge_wait,
    "reviews": _judge_reviews,
    "checks": _judge_checks,
    "command": _judge_command,
    "ticket": _judge_rerun,
    "notify": _judge_rerun,
    "you": _judge_rerun,
    # A split interrupted mid-spawn runs again; the executor adopts the
    # workers it already made instead of spawning them twice.
    "split": _judge_rerun,
    "join": _judge_join,
}


def judge_for(kind: str) -> Callable:
    """The judge of a running step of ``kind``: a built-in's, else the
    registered plug-in's (:mod:`backend.web.core.flight_kinds`)."""
    judge = _JUDGES.get(kind)
    if judge is not None:
        return judge
    plug = _kinds.get(kind)
    if plug is None:
        raise KeyError(kind)
    return plug.judge


def fix_round_limit(step: dict) -> int:
    """How many times ``step`` hands its failure to the agent: a review
    stop's own ``rounds``, every other stop :data:`MAX_FIX_ROUNDS`."""
    if step.get("kind") == "review":
        from backend.web.core.flight_kinds import review as _review

        return _review.rounds_of(step.get("config") or {})
    return MAX_FIX_ROUNDS


def run_limit(step: dict) -> int:
    """How many times ``step`` may be started before the route stops it
    (:func:`bounded`): once, once more after each fix round it is allowed
    (:func:`fix_round_limit`), and :data:`RUN_SPARE` over."""
    return 1 + fix_round_limit(step) + RUN_SPARE


def bounded(flight: dict, action: dict) -> dict:
    """THE cap on repeats (docs/flights.md "A stop never repeats silently"):
    ``action`` unless it would start the current stop once more than
    :func:`run_limit` allows — then a fail that HALTS the route, whatever the
    stop's ``on_fail``, saying how often it ran and why it last ran again.

    Every start goes through here (:func:`next_action` returns through it;
    the driver's own respawn of a worker that never started calls it too), and
    every start is counted in ``runs`` by :func:`apply` on the stored record:
    a restart, another server taking the lease over and an agent's fix round
    change nothing. Only a person's own go (Retry, Let the agent fix it, a
    jump) or a Loop stop's repeat starts the count over. A sub-step
    (``phase``) is not a start."""
    if action.get("action") != "run" or action.get("phase"):
        return action
    step = _current(flight)
    if step is None:
        return action
    ss = flight["step_states"][step["id"]]
    runs = _int(ss.get("runs"), 0, 0, 10**6)
    if runs < run_limit(step):
        return action
    why = str(
        ss["detail"].get(AGAIN) or action.get("note") or ss.get("note") or ""
    ).strip()
    reason = (
        "%s was started %d times without finishing — the route stopped here "
        "so it can't go round again" % (step["title"], runs)
    )
    if why:
        reason += ". Last time: %s" % short_reason(why)
    return {
        "action": "fail",
        "then": "halt",
        "no_fix": True,
        "reason": reason,
        "detail": {"run_cap": runs},
    }


def unread_ask(step: dict, detail: Optional[dict] = None) -> dict:
    """The action for a stop that FINISHED but whose result could not be
    read: park on the person (``detail.ask`` :data:`ASK_UNREAD`) — never a
    failure handed to the agent, never a pass. Done counts it as passed,
    Retry runs it again, and the route can be stopped."""
    return {
        "action": "you",
        "note": "%s finished but its result could not be read" % step["title"],
        "detail": dict(detail or {}, ask=ASK_UNREAD),
    }


def _carry(detail: dict, keys) -> dict:
    return {k: detail[k] for k in keys if k in detail}


def _resolve_fail(flight: dict, step: dict, ss: dict, action: dict, sess: dict) -> dict:
    """Attach ``then`` (what ``on_fail`` means right now) to a fail action.
    ``no_fix`` (a review whose reviewer gave no verdict): nothing the agent
    can fix — ``agent`` halts for the person, with the plain reason."""
    then = step["on_fail"]
    reason = action.get("reason") or "failed"
    if then == "agent":
        if not flight["session"] or not sess.get("present"):
            then = "halt"
        elif action.get("no_fix"):
            then = "halt"
        elif _gap_of(step, reason):
            # No agent can add your remote or sign you in (judge 7 daily 2):
            # it halts for you, and the card says what to do.
            then = "halt"
        elif ss["rounds"] >= fix_round_limit(step):
            then = "halt"
            reason = "%s (after %d fix rounds)" % (reason, ss["rounds"])
    action = dict(action, then=then, reason=reason)
    return action


def _guard_trip(flight: dict, ss: dict, obs: dict, now: float, sess: dict):
    """The first guard that trips among the done steps before the cursor
    (``Kind.guard``: a budget stop watching the whole flight), as an action
    for the CURRENT step (``ss``) with ``guard`` = the guard step's id and a
    fail resolved by the GUARD step's ``on_fail``; None when none trips."""
    for gstep in flight["steps"][: flight["cursor"]]:
        plug = _kinds.get(gstep["kind"])
        if plug is None or plug.guard is None:
            continue
        if flight["step_states"][gstep["id"]]["state"] != "done":
            continue
        out = plug.guard(flight, gstep, obs, now)
        if out is None:
            continue
        if out.get("action") == "fail":
            out = _resolve_fail(flight, gstep, ss, out, sess)
        return dict(out, guard=gstep["id"])
    return None


def fail_action(flight: dict, reason: str, obs: Optional[dict] = None) -> dict:
    """A ``fail`` action for the current step with its ``on_fail`` resolved —
    what the driver turns a side effect that raised into."""
    step = _current(flight)
    if step is None:
        return {"action": "finish", "note": ""}
    ss = flight["step_states"][step["id"]]
    return _resolve_fail(
        flight,
        step,
        ss,
        {"action": "fail", "reason": str(reason or "failed")},
        (obs or {}).get("session") or {},
    )


def _when_verdict(step: dict, obs: dict) -> Optional[dict]:
    """A pending step's ``when`` (docs/flights.md "Round 15"): None to carry
    on; ``skip_when`` when the condition is false against ``obs["facts"]``;
    a halting ``fail`` when it can't be read (a stored plan keeps it as
    written: :func:`_normalize_when`);
    a visible wait while the facts are missing (the driver gathers them for
    every pending step with a ``when``, so that is a safety net)."""
    when = str(step.get("when") or "")
    if not when:
        return None
    try:
        if len(when) > _when.MAX_LEN:
            raise _when.WhenError("too long", _when._HINT)
        cond = _when.parse(when)
    except _when.WhenError:
        # Never run a stop whose condition nobody can read as if it had none.
        return {
            "action": "fail",
            "then": "halt",
            "reason": "this stop's 'Only when' can't be read — edit or remove it",
        }
    facts = obs.get("facts")
    if not isinstance(facts, dict):
        return _wait("checking %s" % when)
    ok, why = _when.evaluate(cond, facts)
    if ok:
        return None
    return {"action": "skip_when", "note": "skipped: %s — %s" % (when, why)}


# --------------------------------------------------------------------------- #
# Checks owed to the person (a Verify stop with ``ask`` "end")
# --------------------------------------------------------------------------- #
def owed_count(flight: dict) -> int:
    """How many checks the route owes the person (every owed item)."""
    return sum(len(e.get("items") or []) or 1 for e in flight.get("owed") or [])


def owed_line(flight: dict) -> str:
    """``"2 checks owed to you at the end"`` while a route owes any, else
    ``""`` — what a status line says next to a route still flying."""
    n = owed_count(flight)
    return "%s owed to you at the end" % plural(n, "check") if n else ""


def cannot_undo(step: Optional[dict]) -> bool:
    """A stop whose effect can't be undone (the same rule a route needs
    ``confirm_merge`` for): a Ship stop that merges, or a kind whose ``risk``
    says ``irreversible`` (Land)."""
    if not step:
        return False
    kind = step.get("kind")
    if kind == "ship" and (step.get("config") or {}).get("lane") == "merge":
        return True
    return "irreversible" in ((STEP_KINDS.get(kind) or {}).get("risk") or [])


def _owed_ask(n: int, before: Optional[dict] = None) -> str:
    """The ask of a perch for ``n`` owed checks: before the route finishes,
    or before ``before`` — the stop that can't be undone it stands in front
    of ("Before this route merges", "Before this route runs Land")."""
    if before is None:
        when = "Before this route finishes"
    elif before.get("kind") == "ship":
        when = "Before this route merges"
    else:
        when = "Before this route runs %s" % before.get("title")
    return "%s: %s for you" % (when, plural(n, "check"))


def _added_perches(flight: dict) -> List[str]:
    """The perches the route itself added for owed checks."""
    out = list(flight.get("owed_added") or [])
    last = flight.get("owed_perch")
    if last and last not in out:
        out.append(last)  # a flight from before ``owed_added``
    return out


def _guarded_by(flight: dict, sid: str) -> Optional[dict]:
    """The stop that can't be undone right after the route's own perch
    ``sid``, or None (an end perch)."""
    steps = flight["steps"]
    k = next((n for n, s in enumerate(steps) if s["id"] == sid), -1)
    nxt = steps[k + 1] if 0 <= k < len(steps) - 1 else None
    return nxt if cannot_undo(nxt) else None


def owed_groups(entries: Sequence[dict]) -> List[dict]:
    """Owed entries as a perch shows them: ``[{step, title, plan, items}]``,
    one per Verify stop (= grouped by the stop's title)."""
    return [
        {
            "step": e["step"],
            "title": e.get("title") or "Verify",
            "plan": e.get("plan") or "",
            "items": list(e.get("items") or []),
        }
        for e in entries
    ]


def _set_owed(flight: dict, entries: List[dict]) -> None:
    """Store ``entries`` as the flight's ``owed`` (``[]`` once it owes
    nothing; a stored flight drops the empty key). Set, never popped: a
    parallel member's verdict lands on a copy merged back by update."""
    flight["owed"] = list(entries)


def _owe(flight: dict, step: dict, owe: dict, now: float) -> None:
    """A Verify stop (``ask`` "end") finished with checks for the person:
    record them on the flight — replacing what an earlier attempt of the
    same stop owed."""
    entries = [e for e in flight.get("owed") or [] if e.get("step") != step["id"]]
    entries.append(
        {
            "step": step["id"],
            "title": step.get("title") or "Verify",
            "plan": str(owe.get("plan") or ""),
            "items": [str(i) for i in owe.get("items") or []][:40]
            or ["Confirm it works"],
            "since": now,
            "run_at": _float(owe.get("run_at")),
            "perch": "",
        }
    )
    _set_owed(flight, entries[-MAX_OWED:])


def _owed_open(flight: dict, sid: str) -> List[dict]:
    """The owed entries stop ``sid`` may ask for: asked nowhere yet, asked at
    ``sid``, or asked at a stop no longer waiting on the person (skipped by a
    jump, reset)."""
    out = []
    for e in flight.get("owed") or []:
        at = e.get("perch") or ""
        if at and at != sid:
            other = flight["step_states"].get(at)
            if other is not None and other["state"] == "waiting_you":
                continue
        out.append(e)
    return out


def _owed_here(flight: dict, sid: str) -> List[dict]:
    """The owed entries stop ``sid`` is asking for."""
    return [e for e in flight.get("owed") or [] if e.get("perch") == sid]


def _perch_note(flight: dict, step: dict, entries: Sequence[dict]) -> str:
    """A perch's sentence: the route's own end perch says only what is owed;
    a person's own Wait-for-me stop says its own ask, then what is owed."""
    own = str(step["config"].get("text") or step["title"])
    if not entries:
        return own
    n = sum(len(e.get("items") or []) or 1 for e in entries)
    if step["id"] in _added_perches(flight):
        return _owed_ask(n, _guarded_by(flight, step["id"]))
    ask = _owed_ask(n)
    return "%s · %s" % (own, ask[:1].lower() + ask[1:])


def _add_perch(flight: dict, at: int, now: float) -> None:
    """Put the route's own "Your checks" perch at index ``at`` (in front of
    the stop there, or at the end) and stand the cursor on it — it parks on
    the next pass. Back at the end after a jump, the end perch is reused."""
    steps = flight["steps"]
    before = steps[at] if at < len(steps) else None
    text = _owed_ask(owed_count(flight), before if cannot_undo(before) else None)
    added = _added_perches(flight)
    if before is None and steps and steps[-1]["id"] in added:
        step = steps[-1]
        step["config"]["text"] = text
        at = len(steps) - 1
    else:
        step = normalize_step(
            {
                "kind": "you",
                "title": OWED_PERCH_TITLE,
                "config": {"text": text, "notify": True},
            },
            len(steps),
            strict=False,
            taken={s["id"] for s in steps},
        )
        _renumber_after(steps, [step], used=[h["step"] for h in flight["history"]])
        steps.insert(at, step)
        added.append(step["id"])
        _hist(
            flight,
            now,
            step["id"],
            "added",
            "asks for the checks owed to you"
            + (" before %s" % before["title"] if before is not None else ""),
        )
    flight["owed_perch"] = step["id"]
    flight["owed_added"] = added[-MAX_OWED:]
    flight["step_states"][step["id"]] = _blank_step_state()
    flight["cursor"] = at
    flight["state"] = "running"


def _owed_perch(flight: dict, now: float) -> bool:
    """At the route's end with checks still owed: never finish — add (or
    reuse) one Wait-for-me stop at the end that asks for them all
    (:func:`_add_perch`). False when nothing is owed."""
    if not flight.get("owed") or not flight["steps"] or flight["state"] in FINAL:
        return False
    _add_perch(flight, len(flight["steps"]), now)
    return True


def _drop_owed_perch(flight: dict, after: int = -1) -> None:
    """Take the perches the route added for owed checks off — those past
    index ``after`` (a check went back to its stop), or all of them (a free
    chain's run is over). The cursor keeps pointing at the same stop."""
    added = _added_perches(flight)
    gone = [
        k
        for k, s in enumerate(flight["steps"])
        if s["id"] in added and k > after and len(flight["steps"]) > 1
    ]
    for k in reversed(gone):
        sid = flight["steps"][k]["id"]
        del flight["steps"][k]
        flight["step_states"].pop(sid, None)
        if flight["cursor"] > k:
            flight["cursor"] -= 1
    ids = {s["id"] for s in flight["steps"]}
    if flight.get("owed_perch") and flight["owed_perch"] not in ids:
        flight["owed_perch"] = ""
    if "owed_added" in flight or added:
        flight["owed_added"] = [a for a in added if a in ids]
    flight["cursor"] = min(flight["cursor"], len(flight["steps"]))


def _judge_owed(flight: dict, step: dict, obs: dict) -> Optional[dict]:
    """A perch asking for owed checks, against what their plans say now
    (``obs["owed"]``: plan id -> ``{outcome, run_at}``): a check a person
    said doesn't work (the confirm route with ``verified: false``) sends the
    route back to its Verify stop's failure handling; one confirmed already
    (the session's own Verify) is settled. None: nothing changed."""
    facts = obs.get("owed")
    mine = _owed_here(flight, step["id"])
    if not mine or not isinstance(facts, dict):
        return None
    settled = []
    for e in mine:
        f = facts.get(e.get("plan"))
        if not isinstance(f, dict):
            continue
        run_at = _float(f.get("run_at"))
        same = abs(run_at - _float(e.get("run_at"))) < 1.0
        outcome = str(f.get("outcome") or "")
        if outcome == "failed" and same:
            return {
                "action": "owed",
                "back": e["step"],
                "note": "%s: a person said it doesn't work"
                % (e.get("title") or "Verify"),
            }
        if outcome == "passed" and (same or run_at > _float(e.get("run_at"))):
            settled.append(e["step"])
    if not settled:
        return None
    return {"action": "owed", "settled": settled, "note": "confirmed already"}


def _land_back(flight: dict, vsid: str, now: float, note: str) -> None:
    """A person said an owed check doesn't work: the route goes back to that
    Verify stop, which reads its (now failed) check again and fails through
    its own ``on_fail``; every stop after it runs again, as a jump back. Its
    owed entry goes (the failure is the stop's now); the others wait for the
    end again."""
    steps = flight["steps"]
    i = next((k for k, s in enumerate(steps) if s["id"] == vsid), -1)
    rest = [dict(e, perch="") for e in flight.get("owed") or [] if e["step"] != vsid]
    if i < 0:
        # Its stop was removed: halt at the perch, saying so.
        cur = _current(flight)
        _set_owed(flight, rest)
        flight["state"] = "halted"
        flight["reason"] = note
        if cur is not None:
            ss = flight["step_states"][cur["id"]]
            ss["state"] = "failed"
            ss["note"] = note
            _hist(flight, now, cur["id"], "halted", note)
        return
    _set_owed(flight, rest)
    _drop_owed_perch(flight, after=i)
    steps = flight["steps"]
    for s in steps[i + 1 :]:
        ran = flight["step_states"][s["id"]]["state"] in ("done", "running")
        if cannot_undo(s) and ran:
            continue  # a merge that happened stays done: never run it twice
        flight["step_states"][s["id"]] = _blank_step_state()
    vss = flight["step_states"][vsid]
    vss["state"] = "running"
    vss["note"] = note
    for k in ("owes", "receipt"):
        vss["detail"].pop(k, None)
    flight["cursor"] = group_span(steps, i)[0]
    flight["state"] = "running"
    flight["reason"] = ""
    _group_state(flight)
    _hist(flight, now, vsid, "jumped", "back to %s — %s" % (steps[i]["title"], note))


def _apply_owed(flight: dict, step: dict, action: dict, now: float) -> None:
    """:func:`apply` for an ``owed`` verdict (:func:`_judge_owed`, or an
    ``insert`` in front of a stop that can't be undone)."""
    if action.get("insert"):
        # In front of the stop (of its whole parallel group).
        _add_perch(flight, group_span(flight["steps"], flight["cursor"])[0], now)
        return
    back = str(action.get("back") or "")
    if back:
        _land_back(flight, back, now, str(action.get("note") or ""))
        return
    sid = step["id"]
    ss = flight["step_states"][sid]
    gone = set(action.get("settled") or [])
    titles = [
        e.get("title") or "Verify" for e in _owed_here(flight, sid) if e["step"] in gone
    ]
    _set_owed(flight, [e for e in flight.get("owed") or [] if e["step"] not in gone])
    _hist(flight, now, sid, "noted", "confirmed already: %s" % ", ".join(titles))
    left = _owed_here(flight, sid)
    if left:
        ss["detail"]["owed"] = owed_groups(left)
        ss["note"] = _perch_note(flight, step, left)
        return
    for k in ("owed", "ask"):
        ss["detail"].pop(k, None)
    if sid in _added_perches(flight):
        ss["state"] = "done"
        ss["note"] = "your checks were confirmed"
        _hist(flight, now, sid, "done", ss["note"])
        _advance(flight, now)
    else:
        ss["note"] = _perch_note(flight, step, [])


def next_action(flight: dict, obs: dict, now: float) -> dict:
    """:func:`_next_action`, through the one cap on repeats
    (:func:`bounded`)."""
    return bounded(flight, _next_action(flight, obs, now))


def _next_action(flight: dict, obs: dict, now: float) -> dict:
    """What the driver should do for ``flight`` now — one of ``wait | run |
    done | fail | you | advance | finish | hold`` plus a ``note`` (the visible wait
    sentence) and per-action keys (``detail`` updates, ``phase`` for a
    sub-step effect, ``then`` + ``reason`` on a fail).

    ``obs`` is a plain dict snapshot: ``session`` (row facts: present, pending,
    status, sleeping, activity, limited, queue_pending, background_waiting,
    worked_at, turn_ended_at, branch, pr_url), ``autopilot`` (the session's
    record or None), ``verify`` (checklist facts), ``reviews`` (``ids`` of the
    actionable comments, None = unknown), ``checks`` (``verdict``,
    ``failing``), ``command`` (the running job or None), ``guard`` (guard
    step id -> what its kind observed; see :func:`_guard_trip`). Pure: no I/O.
    """
    if flight["state"] not in ACTIVE:
        return _wait("")
    step = _current(flight)
    if step is None:
        return {"action": "finish", "note": "every step is done"}
    ss = flight["step_states"][step["id"]]
    sess = obs.get("session") or {}
    st = ss["state"]
    lo, hi = current_group(flight)
    if hi - lo > 1 and all(
        _passed(flight["step_states"][flight["steps"][k]["id"]]) for k in range(lo, hi)
    ):
        # Every member of a parallel group is through (a route skipped the
        # last one): go on past it.
        return {"action": "advance", "note": "", "keep": True}
    performing = ss["detail"].get("performing")
    if (
        isinstance(performing, dict)
        and now - float(performing.get("at") or 0.0) < PERFORM_STALE_S
    ):
        # A side effect for this step is being carried out (by this pass or
        # another server's): never start it a second time.
        return _wait("running %s" % step["title"])
    if st in ("done", "skipped"):
        return {"action": "advance", "note": "", "keep": True}
    if st == "failed":
        return _wait(flight["reason"] or "the step failed")
    hold = _session_hold(flight, step, sess)
    if st == "pending":
        if _armed_halt(step, ss):
            return {"action": "hold", "note": HALT_POINT}
        if ss["detail"].get("after_turn"):
            # Round 19: took off on a prompt — fly after that prompt's turn.
            gate = _after_turn(flight, step, ss, sess, now)
            if gate is not None:
                return gate
        skip = _when_verdict(step, obs)
        if skip is not None:
            return skip
        if step["kind"] == "ticket" and (
            flight["subject"].get("kind") not in ("ticket", "issue")
            or not flight["subject"].get("id")
        ):
            return {"action": "advance", "note": "no ticket on this route"}
        if cannot_undo(step) and _owed_open(flight, step["id"]):
            # Checks are owed and this stop can't be undone: ask for them
            # first — "at the end" means at the last safe moment.
            return {
                "action": "owed",
                "insert": True,
                "note": "asking for the checks owed to you before %s" % step["title"],
            }
        if step["kind"] == "you":
            text = step["config"].get("text") or step["title"]
            detail = {"items": list(step["config"].get("items") or [])}
            owed = _owed_open(flight, step["id"])
            if step["id"] in _added_perches(flight) and not owed:
                return {"action": "advance", "note": "nothing owed to you"}
            if owed:
                # The checks a Verify stop left for the end ride on this
                # perch: one ask, and its Done settles them too.
                return {
                    "action": "you",
                    "note": _perch_note(flight, step, owed),
                    "detail": dict(detail, ask="owed", owed=owed_groups(owed)),
                    "owed_for": [e["step"] for e in owed],
                }
            return {
                "action": "you",
                "note": text,
                "detail": detail,
            }
        if hold is not None:
            return hold
        if (
            step["kind"] == "command"
            and not str(step["config"].get("command") or "").strip()
        ):
            # A synced plan's lenient normalisation lets an empty one through.
            return _resolve_fail(
                flight,
                step,
                ss,
                {"action": "fail", "reason": "no command to run — edit this stop"},
                sess,
            )
        tripped = _guard_trip(flight, ss, obs, now, sess)
        if tripped is not None:
            return tripped
        if step["kind"] == "ship":
            # The agent already did this rung (committed, pushed, opened the
            # PR itself): done without arming the lane — and the route rolls
            # on through every Ship stop after it that is done too.
            did = agent_did(step, obs)
            if did is not None:
                return did
        return {"action": "run", "note": "starting %s" % step["title"]}
    if hold is not None:
        return hold
    if st == "waiting_you":
        if step["kind"] == "verify" and not ss["detail"].get("failed_reason"):
            out = _judge_verify(flight, step, ss, obs, now)
            if out["action"] in ("done", "fail"):
                return (
                    _resolve_fail(flight, step, ss, out, sess)
                    if out["action"] == "fail"
                    else out
                )
        if step["kind"] == "you":
            owed = _judge_owed(flight, step, obs)
            if owed is not None:
                return owed
        # Keep the stop's own reason ("2 steps for you to check, then
        # confirm"): a bare "needs you" would overwrite it on the next pass.
        return _wait(str(ss.get("note") or "") or "needs you")
    # running
    tripped = _guard_trip(flight, ss, obs, now, sess)
    if tripped is not None:
        return tripped
    if ss["detail"].get("phase") == "fix":
        held = _settle(ss["detail"], sess, ss["since"], now)
        if held is not None:
            if held["action"] == "fail":
                return _resolve_fail(flight, step, ss, held, sess)
            held["note"] = "waiting for the agent's fix: " + held["note"]
            return held
        return {
            "action": "run",
            "retry": True,
            "note": "retrying %s after the agent's fix" % step["title"],
        }
    out = judge_for(step["kind"])(flight, step, ss, obs, now)
    if out["action"] == "fail":
        out = _resolve_fail(flight, step, ss, out, sess)
    if out["action"] == "you" and st == "waiting_you":
        return _wait(out["note"])
    return out


# --------------------------------------------------------------------------- #
# Applying a verdict
# --------------------------------------------------------------------------- #
def _hist(flight: dict, now: float, sid: str, event: str, note: str = "") -> None:
    flight["history"].append(
        {"at": now, "step": sid, "event": event, "note": str(note or "")[:1000]}
    )
    if len(flight["history"]) > MAX_HISTORY:
        del flight["history"][: len(flight["history"]) - MAX_HISTORY]


#: Why a free chain is really over (not just this run): it goes for good.
_FREE_GONE = (
    "replaced by a new route",
    "replaced by a new flight",  # the wording before 2026-11-03, on old records
    "its last stop was removed",
)


def _finish(flight: dict, state: str, reason: str, now: float) -> None:
    flight["state"] = state
    flight["reason"] = reason
    flight["finished"] = now
    flight["updated"] = now
    if (
        flight.get("free")
        and not flight.get("session")
        and flight.get("steps")
        and reason not in _FREE_GONE
    ):
        # A free chain is a chain on the board, not a run: when a run ends
        # (landed or stopped) the chain goes back on the ground, its stops
        # still showing how the run went, ready to run again.
        _drop_owed_perch(flight)  # the run's own end perch is not the chain's
        if flight.get("owed"):
            flight["owed"] = []
        flight["last_run"] = {"state": state, "reason": reason, "at": now}
        flight["state"] = GROUNDED
        flight["reason"] = ""
        flight["finished"] = 0.0


def _advance(flight: dict, now: float) -> None:
    """Move the cursor past every step already done/skipped; finish at the end.
    A parallel group is passed only when every member is (:func:`_passed`);
    until then the cursor stands on its first member."""
    steps = flight["steps"]
    while flight["cursor"] < len(steps):
        lo, hi = group_span(steps, flight["cursor"])
        if hi - lo > 1:
            if all(
                _passed(flight["step_states"][steps[k]["id"]]) for k in range(lo, hi)
            ):
                flight["cursor"] = hi
                continue
            flight["cursor"] = lo
            break
        if flight["step_states"][steps[flight["cursor"]]["id"]]["state"] in (
            "done",
            "skipped",
        ):
            flight["cursor"] += 1
            continue
        break
    if flight["cursor"] >= len(steps):
        if _owed_perch(flight, now):
            return  # checks are owed: one perch asks for them first
        _finish(flight, "done", "", now)
    else:
        flight["state"] = "running"
        _group_state(flight)
        _hit_halt_point(flight, now)


#: ``reason`` of a flight paused at a halt point.
HALT_POINT = "halt point"


def _armed_halt(step: dict, ss: dict) -> bool:
    """A halt point the flight has not stopped at yet: the step is marked
    ``halt``, has not started, and was never let through (``halt_hit``)."""
    return (
        bool(step.get("halt"))
        and ss["state"] == "pending"
        and not ss["detail"].get("halt_hit")
        and not ss["detail"].get("performing")
    )


def _hit_halt_point(flight: dict, now: float) -> bool:
    """Pause the flight before its current step when that step is an armed
    halt point (``paused``, reason ``halt point``, history ``halted_at``).
    The step keeps ``detail.halt_hit``, so Resume carries on into it."""
    step = _current(flight)
    if step is None or flight["state"] in FINAL:
        return False
    ss = flight["step_states"][step["id"]]
    if not _armed_halt(step, ss):
        return False
    ss["detail"]["halt_hit"] = True
    flight["state"] = "paused"
    flight["reason"] = HALT_POINT
    flight["updated"] = now
    _hist(
        flight,
        now,
        step["id"],
        "halted_at",
        "paused before %s — your halt point" % step["title"],
    )
    return True


def _let_through(flight: dict) -> None:
    """A "go" on the current step (resume, retry, a jump onto it) carries on
    into it: its halt point, if any, counts as passed."""
    step = _current(flight)
    if step is not None and step.get("halt"):
        flight["step_states"][step["id"]]["detail"]["halt_hit"] = True


def apply(flight: dict, action: dict, now: float) -> dict:
    """Mutate ``flight`` by ``action`` (from :func:`next_action`, possibly
    amended by the driver with an effect's outcome) and return it."""
    kind = action.get("action")
    flight["updated"] = now
    for key in ("session", "repo_root", "branch"):
        if action.get(key):
            flight[key] = str(action[key])
    step = _current(flight)
    if kind == "finish" and step is not None:
        # A step was added after the pass read the flight: never land over it.
        _advance(flight, now)
        return flight
    if kind == "finish" or step is None:
        if flight["state"] not in FINAL and not _owed_perch(flight, now):
            _finish(flight, "done", "", now)
        return flight
    sid = step["id"]
    ss = flight["step_states"][sid]
    was = ss["detail"].get("fix")
    old_fix = dict(was) if isinstance(was, dict) else None
    note = str(action.get("note") or "")
    upd = action.get("detail") if isinstance(action.get("detail"), dict) else {}
    gss = flight["step_states"].get(str(action.get("guard") or ""))
    if gss is not None and isinstance(action.get("guard_detail"), dict):
        gss["detail"].update(action["guard_detail"])  # a guard's high-water mark
    if kind == "hold":
        _hit_halt_point(flight, now)
    elif kind == "wait":
        ss["detail"].update(upd)
        for k in [k for k, v in ss["detail"].items() if v is None]:
            ss["detail"].pop(k, None)
        ss["note"] = note
    elif kind == "run":
        if action.get("phase"):
            ss["detail"].update(upd)
            ss["note"] = note
        else:
            hit = {"halt_hit": True} if ss["detail"].get("halt_hit") else {}
            # What the stop's next ask builds on (a review's earlier
            # findings, its re-asks this visit) survives the fresh detail:
            # the driver's intent mark applies this run with an empty one
            # before the kind's run reads it.
            hit.update(_carry(ss["detail"], FIX_CARRY))
            # Every start is counted here, on the stored record (what
            # :func:`bounded` caps), and a start after the first says why.
            again = str(ss["detail"].get(AGAIN) or "")
            ss["runs"] = _int(ss.get("runs"), 0, 0, 10**6) + 1
            ss["starts"] = _int(ss.get("starts"), 0, 0, 10**6) + 1
            said = ""
            if ss["starts"] > 1:
                note_repeat(ss, now, again or note)
                said = "run %d: %s" % (ss["starts"], ss["repeats"][-1]["why"])
            ss["state"] = "running"
            ss["since"] = now
            ss["detail"] = dict(hit, **upd)
            if old_fix is not None:
                # A retry after the agent's fix: the fix is over (its turn
                # ended), its record stays on the stop.
                ss["detail"]["fix"] = dict(old_fix, active=False)
            ss["note"] = note
            _hist(
                flight,
                now,
                sid,
                "started",
                # A start after the first says why, in the route's history.
                said or ("retry after the agent's fix" if action.get("retry") else ""),
            )
        flight["state"] = "running"
    elif kind == "done":
        ss["state"] = "done"
        ss["note"] = note
        ss["detail"].update(upd)
        ss["detail"].pop("idle_since", None)
        _hist(flight, now, sid, "done", note)
        if isinstance(action.get("owe"), dict):
            _owe(flight, step, action["owe"], now)
        _advance(flight, now)
    elif kind == "owed":
        _apply_owed(flight, step, action, now)
    elif kind == "loop":
        # A Loop stop's repeat (docs/flights.md "Round 16"): its kind's run
        # names the stop to go back to (or the session's agent, which it
        # has just prompted: back to stop 0 behind that turn); the core
        # does the jump.
        agent = str(action.get("to") or "") == LOOP_AGENT
        if agent:
            ahead = _step_index(flight, sid)
            to = 0 if ahead > 0 else None
        else:
            to = loop_target(flight, step, str(action.get("to") or ""))
        if to is None:
            reason = NOTHING_TO_REPEAT
            ss["state"] = "failed"
            ss["note"] = reason
            flight["state"] = "halted"
            flight["reason"] = reason
            _hist(flight, now, sid, "failed", reason)
            _hist(flight, now, sid, "halted", reason)
        elif agent:
            loop_back(
                flight,
                sid,
                to,
                now,
                to_agent=True,
                sent_at=action.get("sent_at"),
                why=str(action.get("why") or ""),
            )
        else:
            loop_back(flight, sid, to, now, why=str(action.get("why") or ""))
    elif kind == "advance":
        if not action.get("keep"):
            ss["state"] = "skipped"
            ss["note"] = note
            _hist(flight, now, sid, "skipped", note)
        _advance(flight, now)
    elif kind == "skip_when":
        # The step's ``when`` is false: skipped by the planner, never run.
        ss["state"] = "skipped"
        ss["note"] = note
        ss["detail"].update(upd)
        _hist(flight, now, sid, "skipped", note)
        _advance(flight, now)
    elif kind == "you":
        ss["state"] = "waiting_you"
        ss["since"] = (
            now if ss["since"] == 0.0 or step["kind"] == "you" else ss["since"]
        )
        ss["note"] = note
        ss["detail"].update(upd)
        flight["state"] = "waiting_you"
        for e in flight.get("owed") or []:
            if e["step"] in (action.get("owed_for") or ()):
                e["perch"] = sid  # these checks are asked for here
        _hist(flight, now, sid, "you", note)
    elif kind == "fail":
        reason = str(action.get("reason") or "failed")
        then = action.get("then") or "halt"
        ss["detail"].update(upd)
        if then == "skip":
            ss["state"] = "failed"
            ss["note"] = reason
            ss["detail"]["moved_on"] = True
            _hist(flight, now, sid, "failed", reason + " — moving on")
            lo, hi = group_span(flight["steps"], flight["cursor"])
            if hi - lo < 2:
                flight["cursor"] += 1
            _advance(flight, now)
        elif then == "agent":
            ss["rounds"] += 1
            ss["state"] = "running"
            ss["since"] = now
            ss["note"] = "the agent is fixing: " + reason
            ss["detail"] = dict(
                _carry(ss["detail"], FIX_CARRY), phase="fix", reason=reason
            )
            ss["detail"][AGAIN] = "after the agent's fix (round %d): %s" % (
                ss["rounds"],
                short_reason(reason),
            )
            _hist(flight, now, sid, "failed", reason + " — handed to the agent")
            flight["state"] = "running"
            action = dict(
                action,
                fix={
                    "active": True,
                    "round": ss["rounds"],
                    "rounds": ss["rounds"],
                    "of": fix_round_limit(step),
                    "reason": short_reason(reason),
                    "since": now,
                    "to": fix_target(flight, step),
                },
            )
        elif then == "you":
            ss["state"] = "waiting_you"
            ss["since"] = now
            ss["note"] = reason
            ss["detail"]["failed_reason"] = reason
            flight["state"] = "waiting_you"
            _hist(flight, now, sid, "failed", reason)
            _hist(flight, now, sid, "you", reason)
        else:
            ss["state"] = "failed"
            ss["note"] = reason
            flight["state"] = "halted"
            flight["reason"] = reason
            _note_gap(step, ss, reason)
            _hist(flight, now, sid, "failed", reason)
            _hist(flight, now, sid, "halted", reason)
    if flight["step_states"].get(sid) is ss:
        _track_fix(flight, step, ss, old_fix, action, now)
    return flight


def _gap_of(step: dict, reason: str) -> Optional[dict]:
    """The remote gap (core.remote_gap) a push or PR stop's failure names,
    else None. Never raises."""
    if step.get("kind") not in ("ship", "ticket"):
        return None
    try:
        from backend.web.core import remote_gap as _gap

        return _gap.of_failure(reason)
    except Exception:  # noqa: BLE001 — a word on a card, never a failure
        return None


def _note_gap(step: dict, ss: dict, reason: str) -> None:
    """A push or PR stop that failed for want of a remote or a sign-in
    (core.remote_gap, judge 7 daily 2): its detail says so (``gap``: ``{kind,
    why, how}``), so no surface offers the agent fix for it — no agent can
    add your remote or sign you in."""
    gap = _gap_of(step, reason)
    if gap and isinstance(ss.get("detail"), dict):
        ss["detail"]["gap"] = {k: gap[k] for k in ("kind", "why", "how")}


# --------------------------------------------------------------------------- #
# Operations behind the routes (pure on a flight dict; ``mutate`` stores them)
# --------------------------------------------------------------------------- #
def _step_index(flight: dict, sid: str) -> int:
    for i, s in enumerate(flight["steps"]):
        if s["id"] == sid:
            return i
    raise FlightError("unknown_step", 404, "no stop %s on this route" % sid)


def _not_final(flight: dict) -> None:
    if flight["state"] in FINAL:
        raise FlightError(
            "finished",
            409,
            "this route has already %s"
            % ("finished" if flight["state"] == "done" else "been stopped"),
        )


def _airborne(flight: dict) -> None:
    """Done / skip / retry / jump / pause / resume need a flight with a
    session: 409 ``grounded`` on one still on the board (attach it first)."""
    _not_final(flight)
    if flight["state"] == GROUNDED:
        raise FlightError(
            "grounded", 409, "this route has no session yet — run it on one first"
        )
    if flight["state"] == READY:
        raise FlightError(
            "not_running", 409, "this route has not started yet — press Run first"
        )


def _on_ground(flight: dict) -> bool:
    """Not flying yet (grounded, or ready on its session): no current step,
    so every stop may change and a removal never pauses anything."""
    return flight["state"] in (GROUNDED, READY)


def op_done(
    flight: dict, sid: str, note: str = "", now: Optional[float] = None
) -> dict:
    """Done on a parked step (a *you* step, a verify step waiting on you, or
    a step whose failure was handed to you)."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    i = _step_index(flight, sid)
    ss = flight["step_states"][sid]
    lo, hi = current_group(flight)
    if not lo <= i < hi or ss["state"] != "waiting_you":
        raise FlightError(
            "not_waiting", 409, "%s does not need you now" % flight["steps"][i]["title"]
        )
    unread = ss["detail"].get("ask") == ASK_UNREAD
    if unread and not note:
        # Its result could not be read and the person looked: said as it is.
        note = "counted as passed by you — its result could not be read"
        ss["detail"]["receipt"] = "counted as passed by you"
    ss["state"] = "done"
    ss["note"] = str(note or "")[:1000]
    ss["detail"].pop("failed_reason", None)
    _hist(flight, ts, sid, "done", note or "you pressed Done")
    settled = _owed_here(flight, sid)
    if settled:
        # The checks owed to the person, confirmed with this Done (the driver
        # recorded each on its plan first: flight_driver.operate).
        _set_owed(flight, [e for e in flight.get("owed") or [] if e not in settled])
        _hist(
            flight,
            ts,
            sid,
            "noted",
            "you confirmed %s: %s"
            % (
                plural(sum(len(e["items"]) or 1 for e in settled), "check"),
                ", ".join(e.get("title") or "Verify" for e in settled),
            ),
        )
    flight["reason"] = ""
    flight["updated"] = ts
    _advance_keeping_pause(flight, ts)
    return flight


def _advance_keeping_pause(flight: dict, now: float) -> None:
    """:func:`_advance`, but a paused flight stays paused: ticking a step off
    is not the same as pressing Resume."""
    paused = flight["state"] == "paused"
    _advance(flight, now)
    if paused and flight["state"] not in FINAL:
        flight["state"] = "paused"


def skipped_by(by: str = "") -> str:
    """Who a skip's note names: "you" (the person: the app, the CLI) or the
    agent session that asked (``by`` = ``agent:<title>``)."""
    by = str(by or "").strip()
    if by.startswith("agent:") and by[6:].strip():
        return 'the agent "%s"' % untrusted_text.clean(by[6:].strip())[:80]
    return "you"


def skip_note(flight: dict, step: dict, ss: dict, by: str = "") -> str:
    """A skip's note: who skipped the stop and, for a kind that says so
    (``Kind.skip_note``), what it had done by then — "skipped by you after
    round 1: 1 finding, answered · round 2 not finished", so a later stop
    tells "never reviewed" from "reviewed, then dismissed"."""
    note = "skipped by " + skipped_by(by)
    plug = _kinds.get(step["kind"])
    if plug is None or plug.skip_note is None:
        return note
    try:
        ran = str(plug.skip_note(flight, step, ss) or "").strip()
    except Exception:  # noqa: BLE001 — a kind's words never block a skip
        ran = ""
    return "%s %s" % (note, ran) if ran else note


def op_skip(flight: dict, sid: str, now: Optional[float] = None, by: str = "") -> dict:
    """Skip a step: the current one moves the flight on; a later one is marked
    so the cursor passes over it when it gets there. A stop already done
    (a member of the current parallel group that finished) stays done: 409
    ``already_done`` — a skip never overwrites what a stop did. ``by``: who
    asked (``agent:<title>`` from an agent, else the person)."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    i = _step_index(flight, sid)
    if i < flight["cursor"]:
        raise FlightError("behind", 409, "that stop is already behind the route")
    ss = flight["step_states"][sid]
    if ss["state"] == "done":
        raise FlightError(
            "already_done",
            409,
            "%s is already done — there is nothing to skip"
            % flight["steps"][i]["title"],
        )
    note = skip_note(flight, flight["steps"][i], ss, by)
    ss["state"] = "skipped"
    ss["note"] = note
    if note != "skipped by " + skipped_by(by):
        # What it did is in the note; an earlier round's receipt ("1
        # finding") would read as the stop's outcome.
        ss["detail"].pop("receipt", None)
    _hist(flight, ts, sid, "skipped", note)
    dropped = _owed_here(flight, sid) if ss["detail"].get("ask") == "owed" else []
    if dropped:
        # Skipping the perch that asks for owed checks drops them from the
        # route; their checks stay unconfirmed (needs you) on their plans.
        _set_owed(flight, [e for e in flight.get("owed") or [] if e not in dropped])
        _hist(
            flight,
            ts,
            sid,
            "noted",
            "skipped %s owed to you — left unconfirmed"
            % plural(sum(len(e["items"]) or 1 for e in dropped), "check"),
        )
    flight["updated"] = ts
    lo, hi = current_group(flight)
    # Skipping one member of a group halted on ANOTHER's failure leaves it halted.
    stuck = flight["state"] == "halted" and any(
        k != i
        and flight["step_states"][flight["steps"][k]["id"]]["state"] == "failed"
        and not flight["step_states"][flight["steps"][k]["id"]]["detail"].get(
            "moved_on"
        )
        for k in range(lo, hi)
    )
    if lo <= i < hi and not stuck:
        flight["reason"] = ""
        _advance_keeping_pause(flight, ts)
    return flight


def _other_failed(flight: dict, i: int) -> List[str]:
    """The ids of the other members of the cursor's group that failed and
    were not moved past (the ones that halted it)."""
    lo, hi = current_group(flight)
    out = []
    for k in range(lo, hi):
        ss = flight["step_states"][flight["steps"][k]["id"]]
        if k != i and ss["state"] == "failed" and not ss["detail"].get("moved_on"):
            out.append(flight["steps"][k]["id"])
    return out


def _halted_or_running(flight: dict, i: int) -> None:
    """After a go on member ``i`` (Retry, Let the agent fix it): the route
    flies again — unless another member of its group still failed. Then it
    stays halted on that one (Retry or Skip it): flying with a failed member
    nobody is asked about would wait on it forever."""
    left = _other_failed(flight, i)
    if left:
        flight["state"] = "halted"
        flight["reason"] = flight["step_states"][left[0]]["note"] or "a stop failed"
        return
    flight["state"] = "running"
    flight["reason"] = ""
    _group_state(flight)


def op_retry(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """Run a failed (or parked-on-failure) current step again."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    i = _step_index(flight, sid)
    ss = flight["step_states"][sid]
    retryable = (
        ss["state"] in ("failed", "running")
        or ss["detail"].get("failed_reason")
        # Halted: its stop runs again — never a group member already through
        # (a done one would run a second time while the failed one sat).
        or (flight["state"] == "halted" and not _passed(ss))
        # A Verify stop parked because the check couldn't finish (blocked,
        # unreadable) or memory refused to start it: its own sentence says
        # "press Retry" — the stop runs again from a fresh check.
        or (
            ss["state"] == "waiting_you"
            and flight["steps"][i]["kind"] == "verify"
            and ss["detail"].get("ask") in ("blocked", "memory")
        )
        # A review stop out of rounds with findings still open: Retry gives
        # the agent another set of rounds (a follow-up review first).
        or (
            ss["state"] == "waiting_you"
            and flight["steps"][i]["kind"] == "review"
            and ss["detail"].get("ask") == "unresolved"
        )
        # A stop that finished with a result nobody could read: run it again.
        or (ss["state"] == "waiting_you" and ss["detail"].get("ask") == ASK_UNREAD)
    )
    lo, hi = current_group(flight)
    if not lo <= i < hi or not retryable:
        raise FlightError(
            "not_failed", 409, "%s has nothing to retry" % flight["steps"][i]["title"]
        )
    keep = _carry(ss["detail"], RETRY_CARRY)
    why = "you pressed Run it again"
    if ss["detail"].get("ask") == ASK_UNREAD:
        why = "you ran it again — its result could not be read"
    elif ss["detail"].get("ask") == "unresolved":
        why = "you gave it another round"
    elif ss["state"] == "failed" or ss["detail"].get("failed_reason"):
        why = "you pressed Run it again after: %s" % short_reason(
            ss["detail"].get("failed_reason") or ss["note"] or "it failed"
        )
    # A person's go starts the cap's count over (``runs``); what ran before,
    # and why, stays on the stop.
    flight["step_states"][sid] = dict(
        _blank_step_state(),
        since=ts,
        starts=_int(ss.get("starts"), 0, 0, 10**6),
        repeats=_repeats(ss.get("repeats")),
    )
    # A review's next round follows up its last findings, not a fresh pass.
    flight["step_states"][sid]["detail"].update(keep)
    if ss.get("starts"):
        flight["step_states"][sid]["detail"][AGAIN] = why
    _let_through(flight)
    if hi - lo > 1 and flight["steps"][i].get("halt"):
        flight["step_states"][sid]["detail"]["halt_hit"] = True  # a go, as Resume
    _halted_or_running(flight, i)
    flight["updated"] = ts
    _hist(flight, ts, sid, "resumed", "retry")
    return flight


def op_fix(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """The "Let the agent fix it" op on a halted (failed) current stop: the stop
    goes back to running in the ``fix`` phase — the agent's turn on the
    failure, then the stop runs again (:func:`next_action`'s fix branch, what
    ``on_fail: agent`` does by itself). Counts as one of the stop's fix rounds.
    The driver hands the failure to the agent (``flight_driver.fix``).

    Also "Send it to the agent" on a stop parked because its result could not
    be read (``detail.ask`` :data:`ASK_UNREAD`): what the stop said
    (``detail.said``) is handed to the agent as findings, and a round is
    counted the same way."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    i = _step_index(flight, sid)
    ss = flight["step_states"][sid]
    lo, hi = current_group(flight)
    failed = ss["state"] == "failed" and not ss["detail"].get("moved_on")
    handed = ss["state"] == "waiting_you" and ss["detail"].get("failed_reason")
    # A stop whose result could not be read (:func:`unread_ask`), and the
    # person read real findings in it: what it said goes to the agent.
    said = ""
    if ss["state"] == "waiting_you" and ss["detail"].get("ask") == ASK_UNREAD:
        said = str(ss["detail"].get("said") or "").strip()
    if not lo <= i < hi or not (failed or handed or said):
        raise FlightError(
            "not_failed", 409, "%s has not failed" % flight["steps"][i]["title"]
        )
    step = flight["steps"][i]
    reason = str(
        ss["detail"].get("failed_reason") or ss["note"] or flight["reason"] or "failed"
    )
    keep = _carry(ss["detail"], RETRY_CARRY)
    if said:
        who = "the reviewer" if step["kind"] == "review" else "it"
        reason = "%s reported:\n%s" % (who, said)
        if step["kind"] == "review":
            # The next review follows these up, as it does numbered findings.
            keep["followup"] = {
                "findings": said,
                "sha": str(ss["detail"].get("reviewed_sha") or ""),
                "round": _int(ss["detail"].get("round"), 1, 1, 1000),
            }
    ss["rounds"] = int(ss.get("rounds") or 0) + 1
    ss["state"] = "running"
    ss["since"] = ts
    ss["note"] = "the agent is fixing: " + reason
    # A person's hand-off: a follow-up next, with the re-asks starting over.
    ss["detail"] = dict(keep, phase="fix", reason=reason)
    ss["detail"][AGAIN] = (
        "you sent what it said to the agent as findings"
        if said
        else "you let the agent fix it: %s" % short_reason(reason)
    )
    ss["runs"] = 0  # a person's go: the cap's count starts over
    _hist(
        flight,
        ts,
        sid,
        "resumed",
        (
            "you sent what it said to the agent as findings"
            if said
            else "handed to the agent: " + reason
        ),
    )
    _halted_or_running(flight, i)
    flight["updated"] = ts
    return flight


def op_fix_failed(
    flight: dict, sid: str, why: str, now: Optional[float] = None
) -> dict:
    """The agent could not be asked to fix it (the session is gone, asleep
    for good): the stop halts again, saying why."""
    ts = float(now if now is not None else time.time())
    ss = flight["step_states"].get(sid)
    if ss is None or ss["detail"].get("phase") != "fix":
        return flight
    reason = "%s (the agent could not be asked: %s)" % (
        ss["detail"].get("reason") or "failed",
        why,
    )
    ss["state"] = "failed"
    ss["note"] = reason
    ss["detail"] = {}
    flight["state"] = "halted"
    flight["reason"] = reason
    _hist(flight, ts, sid, "halted", reason)
    flight["updated"] = ts
    return flight


def op_jump(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """Move the cursor to ``sid``: forward marks the steps in between skipped,
    backward resets the target and everything after it to pending."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    i = group_span(flight["steps"], _step_index(flight, sid))[0]
    steps = flight["steps"]
    if i >= flight["cursor"]:
        for s in steps[flight["cursor"] : i]:
            if flight["step_states"][s["id"]]["state"] not in (
                "done",
                "skipped",
                "failed",
            ):
                flight["step_states"][s["id"]]["state"] = "skipped"
    for s in steps[i:]:
        flight["step_states"][s["id"]] = _blank_step_state()
    _hist(flight, ts, sid, "jumped", "moved to %s" % steps[i]["title"])
    flight["cursor"] = i
    _let_through(flight)
    flight["state"] = "running"
    flight["reason"] = ""
    flight["updated"] = ts
    return flight


#: Why a Loop stop with no earlier stop to go back to fails.
NOTHING_TO_REPEAT = "nothing to repeat"

#: A Loop's ``back_to`` naming the session's AGENT (the head of a session's
#: chain, not a stop; docs/flights-loop-agent.md): each repeat sends the agent
#: a prompt, then flies the chain again from stop 0 once that turn has ended.
#: Any other ``back_to`` is a stop id, as before.
LOOP_AGENT = "agent"
#: A Loop back to the agent on a chain with no session (it runs in a folder).
LOOP_AGENT_NO_SESSION = "Loop back to the agent needs a session"
#: A Loop back to the agent with no prompt of its own and none known.
LOOP_AGENT_NO_PROMPT = "Loop back to the agent needs a prompt"


def loops_to_agent(step: dict) -> bool:
    """``step`` is a Loop whose ``back_to`` is :data:`LOOP_AGENT`."""
    return step.get("kind") == "loop" and (
        str((step.get("config") or {}).get("back_to") or "") == LOOP_AGENT
    )


def check_agent_loops(flight: dict) -> None:
    """Refuse (:class:`PlanError` on ``steps[i].config.back_to``) a Loop back
    to the agent on a stops-only chain: a free chain running in a folder, with
    no session and so no agent. A grounded chain may still get a session when
    it is attached, so it is not refused here (:func:`op_attach` is)."""
    if flight.get("session") or not flight.get("free"):
        return
    if flight.get("state") == GROUNDED:
        return
    for i, s in enumerate(flight.get("steps") or []):
        if loops_to_agent(s):
            raise PlanError(
                LOOP_AGENT_NO_SESSION + " — this route runs in a folder",
                "steps[%d].config.back_to" % i,
            )


def loop_target(
    flight: dict, step: dict, back_to: Optional[str] = None
) -> Optional[int]:
    """The index a Loop stop (``step``) sends the flight back to, None when
    there is nothing to repeat. ``back_to`` (default: the step's
    ``config.back_to``) ``""`` is the first stop of the flight, or of the
    loop's own group when it has one; a named stop must come before the
    loop."""
    steps = flight["steps"]
    try:
        i = next(n for n, s in enumerate(steps) if s["id"] == step["id"])
    except StopIteration:
        return None
    want = step["config"].get("back_to", "") if back_to is None else back_to
    want = str(want or "")
    if want:
        to = next((n for n, s in enumerate(steps) if s["id"] == want), None)
    elif step.get("group"):
        gid = step["group"].get("id")
        to = next(
            (n for n, s in enumerate(steps) if (s.get("group") or {}).get("id") == gid),
            None,
        )
    else:
        to = 0
    if to is None or to >= i:
        return None
    return to


def loop_back(
    flight: dict,
    loop_sid: str,
    to_index: int,
    now: float,
    to_agent: bool = False,
    sent_at: Optional[float] = None,
    why: str = "",
) -> dict:
    """A Loop stop's repeat (docs/flights.md "Round 16"): one more run
    counted on the loop step's detail (``runs`` += 1, ``last_start`` =
    ``now``), every step from ``to_index`` up to the loop (exclusive) back to
    pending — their configs untouched, a halt point among them armed again —
    the loop step itself left ``running`` with its detail, and the cursor on
    ``to_index`` (let through, as a jump onto it is).

    ``to_agent`` (``back_to: "agent"``, docs/flights-loop-agent.md): the
    repeat went to the session's agent — a prompt was sent at ``sent_at`` —
    so ``to_index`` is 0 and stop 0 (its parallel group) carries
    ``detail.after_turn`` / ``turn_from``: it does not fly until that prompt's
    turn has ended (:func:`_after_turn`, the gate a chain that took off on a
    prompt uses).

    ``why``: what the run could not do as asked, said after the note (the
    Loop kind's "has no clear-context command" when its agent can't clear)."""
    steps = flight["steps"]
    i = _step_index(flight, loop_sid)
    if not 0 <= to_index < i:
        raise FlightError("nothing_to_repeat", 409, NOTHING_TO_REPEAT)
    ss = flight["step_states"][loop_sid]
    d = ss["detail"]
    d["runs"] = _int(d.get("runs"), 0, 0, 10**6) + 1
    d["last_start"] = now
    d["target"] = LOOP_AGENT if to_agent else steps[to_index]["id"]
    d.pop("next_at", None)
    for s in steps[to_index:i]:
        flight["step_states"][s["id"]] = _blank_step_state()
    if to_agent:
        lo, hi = group_span(steps, to_index)
        for k in range(lo, min(hi, i)):
            gd = flight["step_states"][steps[k]["id"]]["detail"]
            gd["after_turn"] = True
            gd["turn_from"] = float(sent_at if sent_at is not None else now)
    times = _int(steps[i]["config"].get("times"), 0, 0, 10**6)
    run = d["runs"] + 1
    note = "run %d%s — back to %s" % (
        run,
        " of %d" % times if times else "",
        "the agent" if to_agent else steps[to_index]["title"],
    )
    if why:
        note += " — " + why
    ss["state"] = "running"
    ss["note"] = note
    _hist(flight, now, loop_sid, "looped", note)
    flight["cursor"] = to_index
    _let_through(flight)
    flight["state"] = "running"
    flight["reason"] = ""
    flight["updated"] = now
    return flight


# --------------------------------------------------------------------------- #
# Going back to the agent: which stops can, and the fix under way
# (docs/flights.md "As built: return wires explain themselves")
# --------------------------------------------------------------------------- #
#: How many failures one Ship stop's lane hands back to the agent before it
#: halts instead (``autopilot.MAX_FIX_ROUNDS``; a lane's record is fresh per
#: arm, so the count is per stop).
LANE_FIX_ROUNDS = 2
#: What the commit lane hands back to the agent at each rung it climbs
#: (autopilot ``_ladder`` / ``_interrupt_action`` / ``_blocker_fix``): a failed
#: pre-commit hook at commit, a failed verification check before the push,
#: red CI or a conflicting branch before the merge. Opening the PR hands
#: nothing back.
LANE_RUNG_FIXES: Dict[str, Tuple[str, ...]] = {
    "commit": ("precommit",),
    "push": ("check",),
    "pr": (),
    "merge": ("ci", "conflict"),
}
#: A lane fix kind as the case on its return wire ("if " + the cases joined).
FIX_CASE = {
    "precommit": "pre-commit fails",
    "check": "the checks fail",
    "ci": "CI fails",
    "conflict": "the branch conflicts",
}
#: The case of an ``on_fail: agent`` stop, by kind ("if it fails" otherwise).
ON_FAIL_CASE = {
    "checks": "if CI checks fail",
    "command": "if the command fails",
    "test": "if the tests fail",
    "sync": "if the sync conflicts",
}
#: Kinds that themselves never go back to the agent (they ARE the agent, or
#: hold no work it could fix).
_NO_RETURN = frozenset({"agent", "loop", "split", "join", "you"})


def _lane_rungs(steps: Sequence[dict], i: int) -> Tuple[str, ...]:
    """The rungs Ship stop ``steps[i]`` climbs: from past the lane of the
    Ship stop before it on the route (from the bottom when there is none) up
    to its own lane."""
    lane = str(steps[i]["config"].get("lane") or "")
    if lane not in SHIP_LANES:
        return ()
    top = SHIP_LANES.index(lane)
    low = 0
    for s in reversed(steps[:i]):
        if s["kind"] == "ship" and s["config"].get("lane") in SHIP_LANES:
            low = SHIP_LANES.index(s["config"]["lane"]) + 1
            break
    if low > top:
        low = top  # a second Ship to the same rung: that rung again
    return SHIP_LANES[low : top + 1]


def fix_target(flight: dict, step: dict) -> str:
    """Where a failure at ``step`` goes back to: the nearest Agent stop
    before it on the route (its id), else the session's agent
    (:data:`LOOP_AGENT`, the agent tile — as a Loop back to the agent)."""
    steps = flight["steps"]
    i = _step_index(flight, step["id"])
    for s in reversed(steps[: max(0, i)]):
        if s["kind"] == "agent":
            return s["id"]
    return LOOP_AGENT


def returns_of(flight: dict, lane_notes: bool = True) -> Dict[str, dict]:
    """Every stop of ``flight`` that may send work back to the agent, by step
    id: ``{to, case, of, kinds}`` — ``to`` (:func:`fix_target`), ``case`` the
    words on its return wire ("if pre-commit fails"), ``of`` the most rounds
    (None: no cap), ``kinds`` the lane fix kinds it covers (Ship stops).

    A Ship stop returns for what its lane really hands back on the rungs it
    climbs (:data:`LANE_RUNG_FIXES`; ``lane_notes`` false — the owner turned
    the failure notes off — and it hands nothing back); a Reviews stop always
    (new comments go to the agent); any other stop only with ``on_fail:
    agent``. A route running in a folder (a free chain with no session) has
    no agent to go back to: none. Pure."""
    if not flight.get("session") and flight.get("free"):
        if flight.get("state") != GROUNDED:
            return {}
    steps = flight.get("steps") or []
    out: Dict[str, dict] = {}
    for i, s in enumerate(steps):
        kind = s.get("kind")
        if kind in _NO_RETURN:
            continue
        ret: Optional[dict] = None
        if kind == "ship":
            kinds = (
                [k for r in _lane_rungs(steps, i) for k in LANE_RUNG_FIXES[r]]
                if lane_notes
                else []
            )
            if kinds:
                ret = {
                    "case": "if " + " or ".join(FIX_CASE[k] for k in kinds),
                    "of": LANE_FIX_ROUNDS,
                    "kinds": kinds,
                }
        elif kind == "reviews":
            ret = {
                "case": "if reviewers ask for changes",
                "of": _int((s.get("config") or {}).get("max_rounds"), 5, 1, 50),
            }
        if ret is None and s.get("on_fail") == "agent":
            ret = {
                "case": ON_FAIL_CASE.get(kind, "if it fails"),
                "of": fix_round_limit(s),
            }
        if ret is not None:
            ret.setdefault("kinds", [])
            ret["to"] = fix_target(flight, s)
            out[s["id"]] = ret
    return out


def with_returns(flight: dict, lane_notes: bool = True) -> dict:
    """``flight`` as the API sends it: plus ``returns`` (:func:`returns_of`).
    A shallow copy — the stored flight never carries it."""
    return dict(flight, returns=returns_of(flight, lane_notes))


def short_reason(text) -> str:
    """A failure reason on one short line (a wire's label, its pill)."""
    line = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "")
    line = re.sub(r"\s+", " ", line)
    return line if len(line) <= 90 else line[:89].rstrip() + "…"


def lane_fix(flight: dict, step: dict, rec: dict) -> Optional[dict]:
    """A Ship stop's fix from its lane's record (the lane's own fix loop:
    ``fixing`` / ``fix_rounds`` / ``fix_reason`` / ``fix_since``), None when
    the lane has handed nothing back."""
    rounds = _int(rec.get("fix_rounds"), 0, 0, 1000)
    if rounds <= 0:
        return None
    active = bool(rec.get("fixing")) and rec.get("state") == "running"
    out = {
        "active": active,
        "round": rounds,
        "rounds": rounds,
        "of": LANE_FIX_ROUNDS,
        "reason": short_reason(rec.get("fix_reason")),
        "since": float(rec.get("fix_since") or 0.0),
        "to": fix_target(flight, step),
    }
    if rec.get("fixing"):
        out["kind"] = str(rec["fixing"])
    return out


def _reviews_fix(flight: dict, step: dict, ss: dict) -> Optional[dict]:
    """A Reviews stop's fix: its comments are with the agent (phase
    ``agent``), round ``review_rounds`` of ``max_rounds``."""
    d = ss["detail"]
    rounds = _int(d.get("review_rounds"), 0, 0, 1000)
    if rounds <= 0:
        return None
    return {
        "active": d.get("phase") == "agent" and ss["state"] == "running",
        "round": rounds,
        "rounds": rounds,
        "of": _int(step["config"].get("max_rounds"), 5, 1, 50),
        "reason": "new review comments",
        "since": float(d.get("phase_since") or ss["since"] or 0.0),
        "to": fix_target(flight, step),
    }


def fix_note(fix: dict) -> str:
    """``fixing`` history: "pre-commit failed at ruff — the agent is fixing
    it (round 1 of 2)"."""
    rnd = _int(fix.get("round"), 1, 1, 1000)
    of = fix.get("of")
    return "%s — the agent is fixing it (round %d%s)" % (
        fix.get("reason") or "it failed",
        rnd,
        " of %d" % of if of else "",
    )


def _track_fix(
    flight: dict, step: dict, ss: dict, old: Optional[dict], action: dict, now: float
) -> None:
    """Keep ``detail.fix`` of the step ``apply`` just moved: the fix a Ship
    judge read off its lane (``action["fix"]``), a Reviews stop's rounds, an
    ``on_fail: agent`` hand-off (set by ``apply``). The history gets one
    ``fixing`` per round and one ``fixed`` when the stop then passes — never
    one per driver pass. A fix that is over stays on the step (``active``
    false, ``outcome`` "fixed" / "halted")."""
    d = ss["detail"]
    new = action.get("fix") if isinstance(action.get("fix"), dict) else None
    if new is None and step["kind"] == "reviews":
        new = _reviews_fix(flight, step, ss)
    if new is not None:
        d["fix"] = dict(old or {}, **new)
    elif old is not None and not isinstance(d.get("fix"), dict):
        d["fix"] = dict(old)
    fix = d.get("fix")
    if not isinstance(fix, dict):
        return
    if ss["state"] != "running" and fix.get("active"):
        fix["active"] = False
    if fix.get("active"):
        fix.pop("outcome", None)
        if not (old and old.get("active") and old.get("round") == fix.get("round")):
            _hist(flight, now, step["id"], "fixing", fix_note(fix))
        return
    if fix.get("outcome"):
        return
    if ss["state"] == "done":
        fix["outcome"] = "fixed"
        n = _int(fix.get("rounds") or fix.get("round"), 1, 1, 1000)
        _hist(flight, now, step["id"], "fixed", "fixed after " + plural(n, "round"))
    elif ss["state"] == "failed":
        fix["outcome"] = "halted"


def op_pause(flight: dict, now: Optional[float] = None) -> dict:
    """Hold a running / waiting flight where it is (``paused``). A halted one
    is already stopped and stays halted; pausing twice is a no-op."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    if flight["state"] in ACTIVE:
        cur = _current(flight)
        flight["state"] = "paused"
        flight["reason"] = ""
        _hist(flight, ts, cur["id"] if cur else "", "paused", "paused by you")
    flight["updated"] = ts
    return flight


def op_resume(flight: dict, now: Optional[float] = None) -> dict:
    """Carry on: a paused flight where it was (back to waiting on you if the
    step is parked), a failure-halted one by running its step again. A halt
    point the flight stopped at (or was about to) is let through."""
    ts = float(now if now is not None else time.time())
    _airborne(flight)
    cur = _current(flight)
    if cur is None:
        # At the end: it lands — or first asks for the checks still owed.
        flight["reason"] = ""
        _advance(flight, ts)
        return flight
    ss = flight["step_states"][cur["id"]]
    lo, hi = current_group(flight)
    for k in range(lo, hi):
        mid = flight["steps"][k]["id"]
        mss = flight["step_states"][mid]
        if mss["state"] == "failed" and not mss["detail"].get("moved_on"):
            flight["step_states"][mid] = dict(_blank_step_state(), since=ts)
    ss = flight["step_states"][cur["id"]]
    _let_through(flight)
    flight["state"] = "waiting_you" if ss["state"] == "waiting_you" else "running"
    _group_state(flight)
    flight["reason"] = ""
    flight["updated"] = ts
    ss["detail"].pop("idle_since", None)
    _hist(flight, ts, cur["id"], "resumed", "")
    return flight


def validate_for_takeoff(flight: dict) -> None:
    """Every step as strict as a plan's (``steps[i]…`` in the error), before a
    grounded flight binds to a session: a Split with no prompts, a Wait with
    no minutes… is refused here, with the field, not when it was placed. A
    chain carrying ``edits_default`` is refused outright (409
    ``edits_default``): it edits a source's default, it never flies."""
    _refuse_editor(flight)
    normalize_steps(copy.deepcopy(flight["steps"]), strict=True)


def op_rename(flight: dict, name: str, now: Optional[float] = None) -> dict:
    """``PATCH /api/flights/{id} {plan_name}``: the flight's own name — its
    line's title (a grounded one's especially). Any unfinished state; empty
    is 400 ``bad_name``."""
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    text = _text(name, 120).strip()
    if not text:
        raise FlightError("bad_name", 400, "a name needs some letters")
    flight["plan_name"] = text
    flight["updated"] = ts
    cur = _current(flight)
    _hist(flight, ts, cur["id"] if cur else "", "edited", "renamed to %s" % text)
    return flight


def op_cancel(
    flight: dict, reason: str = "cancelled by you", now: Optional[float] = None
) -> dict:
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    cur = _current(flight)
    _hist(flight, ts, cur["id"] if cur else "", "halted", reason)
    _finish(flight, "cancelled", reason, ts)
    return flight


#: Why a flight was cancelled because its session was closed or deleted
#: (``flight_driver.on_session_removed``) — the one cancel a reopen undoes.
SESSION_REMOVED = "its session was deleted"


def removal_snapshot(title: str) -> Optional[dict]:
    """What a closed session's Recently-closed entry keeps so a reopen can
    bring its chain back (docs/flights-reopen.md): the unfinished flight on
    ``title`` — its id and the state it was in before the close cancels it —
    or None when it has none."""
    f = for_session(title)
    if f is None:
        return None
    return {"id": f["id"], "state": f["state"], "reason": f.get("reason") or ""}


def op_restore(
    flight: dict, snap: dict, title: str, now: Optional[float] = None
) -> dict:
    """Undo the cancel a session's close did: the flight comes back in the
    state it was in (same cursor, same step states — exactly as a pause and
    Carry on would leave them) on the reopened session ``title``. Only a flight
    cancelled BY that close (:data:`SESSION_REMOVED`) comes back — one the
    owner cancelled, or that ended some other way, stays history."""
    ts = float(now if now is not None else time.time())
    state = str((snap or {}).get("state") or "")
    if flight["state"] != "cancelled" or flight.get("reason") != SESSION_REMOVED:
        raise FlightError(
            "not_restorable", 409, "this route did not end with its session"
        )
    if state not in UNFINISHED:
        raise FlightError("not_restorable", 409, "this route had already ended")
    flight["state"] = state
    flight["reason"] = str(snap.get("reason") or "")
    flight["finished"] = 0.0
    flight["session"] = title
    flight["updated"] = ts
    # Its close announced it finished; a later real finish must say so again.
    flight["announced"] = [
        k for k in flight.get("announced") or [] if not str(k).startswith("finished:")
    ]
    cur = _current(flight)
    _hist(
        flight,
        ts,
        cur["id"] if cur else "",
        "resumed",
        "restored when the session was reopened",
    )
    return flight


def _editable(flight: dict) -> None:
    """Steps change on any flight not yet over: in the air (running, waiting,
    paused), halted on a failure (the owner tacks on or takes out stops to
    get it going again) or still on the ground. A landed or cancelled one is
    history."""
    if flight["state"] not in UNFINISHED:
        raise FlightError(
            "finished",
            409,
            "this route has %s — its stops can't change"
            % {"done": "finished", "cancelled": "been cancelled"}.get(
                flight["state"], "ended"
            ),
        )


def _first_open(flight: dict) -> int:
    """The first index a step may be edited, moved or placed at: every one on
    a grounded or ready flight (it has no current step), else the one after
    the cursor."""
    if _on_ground(flight):
        return 0
    return max(current_group(flight)[1], flight["cursor"] + 1)


def _pending_index(flight: dict, sid: str) -> int:
    """The index of ``sid`` if it can still change — ahead of the flight and
    untouched, or any step of a grounded one — else 409 ``in_progress``."""
    i = _step_index(flight, sid)
    ss = flight["step_states"][sid]
    if i < _first_open(flight) or ss["state"] != "pending" or ss["detail"]:
        raise FlightError(
            "in_progress",
            409,
            "%s has already started — only a step still ahead can change"
            % flight["steps"][i]["title"],
        )
    return i


def _lenient(flight: dict) -> bool:
    """A block on the ground may be incomplete (a Split with no prompts yet):
    the owner fills it in before it flies, and :func:`validate_for_takeoff`
    checks it then. In the air every step is validated as a plan's."""
    return flight["state"] == GROUNDED


def _one_step(raw, index: int, taken, strict: bool = True) -> dict:
    """A single body step validated like a plan's (``field`` names ``step…``)."""
    try:
        return normalize_step(
            raw, index, strict=True, config_strict=strict, taken=taken
        )
    except PlanError as err:
        raise PlanError(
            err.message, re.sub(r"^steps\[\d+\]", "step", err.field), err.code
        )


def _insert_index(flight: dict, at, n: int = 1) -> int:
    """Where ``n`` new steps go: the end, or index ``at``, which must be after
    the current step (409 ``in_progress``) — or AT it on a paused flight whose
    current step has not started (it sits right before that step, so the new
    one flies first: what Undo of a removed flying stop needs). 400
    ``bad_at``; 409 ``too_many_steps`` past :data:`MAX_STEPS`."""
    steps = flight["steps"]
    if len(steps) + n > MAX_STEPS:
        raise FlightError(
            "too_many_steps", 409, "a route has at most %d stops" % MAX_STEPS
        )
    if at is None:
        return len(steps)
    try:
        if isinstance(at, bool):
            raise TypeError(at)
        i = int(at)
    except (TypeError, ValueError, OverflowError):
        raise FlightError("bad_at", 400, "at is a step index")
    if i < 0 or i > len(steps):
        raise FlightError("bad_at", 400, "at is 0..%d" % len(steps))
    first = _first_open(flight)
    cur = _current(flight)
    if (
        flight["state"] == "paused"
        and i == flight["cursor"]
        and (
            cur is None
            or (
                flight["step_states"][cur["id"]]["state"] == "pending"
                and not flight["step_states"][cur["id"]]["detail"].get("performing")
            )
        )
    ):
        first = flight["cursor"]
    if i < first:
        raise FlightError(
            "in_progress", 409, "a step can only be added after the current one"
        )
    return i


def _insert_steps(
    flight: dict, new: List[dict], i: int, now: float, was: Sequence[str] = ()
) -> dict:
    """Place validated ``new`` steps at index ``i``: each takes the next free
    ``sN`` (never one history still names), starts pending, and gets an
    ``added`` history event. ``was`` (the ids the steps had where they came
    from, in order): a Loop among them whose ``back_to`` names one of them
    follows it to its new id."""
    steps = flight["steps"]
    _renumber_after(steps, new, [h["step"] for h in flight["history"]])
    _follow_loop_targets(new, was)
    _adopt_group(steps, new, i)
    steps[i:i] = new
    nxt = i + len(new)
    where = "at the end" if nxt >= len(steps) else "before %s" % steps[nxt]["title"]
    for step in new:
        flight["step_states"][step["id"]] = _blank_step_state()
        _hist(flight, now, step["id"], "added", "%s, %s" % (step["title"], where))
    flight["updated"] = now
    return flight


def _inside_group(steps: Sequence[dict], i: int) -> str:
    """The parallel id of the group index ``i`` falls strictly inside
    (between two of its members), "" when none."""
    if 0 < i < len(steps):
        pid = parallel_id(steps[i - 1])
        if pid and parallel_id(steps[i]) == pid:
            return pid
    return ""


def _adopt_group(steps: Sequence[dict], new: List[dict], i: int) -> None:
    """Steps placed strictly inside a parallel group join it (a step that
    brings its own ``parallel`` keeps that); a kind that can't run in
    parallel is 400 ``not_parallel_safe``. In place, before the insert."""
    pid = _inside_group(steps, i)
    if not pid:
        return
    for s in new:
        if parallel_id(s):
            continue
        if not parallel_safe(s["kind"]):
            raise not_parallel_safe(s["kind"], "at")
        s["parallel"] = {"id": pid}


def _follow_loop_targets(new: List[dict], was: Sequence[str]) -> None:
    """Re-aim each Loop of ``new`` whose ``config.back_to`` names a step of
    the same batch by its old id (``was[k]`` is ``new[k]``'s) at that step's
    new id, in place. Any other ``back_to`` stays as it is."""
    moved = {old: s["id"] for old, s in zip(was, new) if old}
    if not moved:
        return
    for s in new:
        cfg = s.get("config")
        if (
            isinstance(cfg, dict)
            and isinstance(cfg.get("back_to"), str)
            and cfg["back_to"] in moved
        ):
            s["config"] = dict(cfg, back_to=moved[cfg["back_to"]])


def op_add_step(
    flight: dict, raw, at: Optional[int] = None, now: Optional[float] = None
) -> dict:
    """Add a step to a flight in the air (or on the ground): appended, or
    inserted at index ``at`` (see :func:`_insert_index`). It takes the next
    free ``sN``. A flight whose last step is finishing gains a step to go on
    to (the planner only lands with nothing left ahead)."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    i = _insert_index(flight, at)
    step = _one_step(
        (
            dict(
                raw,
                id="",
                strict=not _lenient(flight),
            )
            if isinstance(raw, dict)
            else raw
        ),
        i,
        {s["id"] for s in flight["steps"]},
    )
    return _insert_steps(flight, [step], i, ts)


def _parallel_ids(flight: dict) -> set:
    return {parallel_id(s) for s in flight["steps"]} - {""}


def _group_of(flight: dict, with_sid: str, field: str) -> str:
    """The parallel id of ``with_sid``'s group — minted (and set on it) when
    it has none, which only a step still ahead may take. Refuses a kind that
    can't run in parallel."""
    j = _step_index(flight, with_sid)
    other = flight["steps"][j]
    if not parallel_safe(other["kind"]):
        raise not_parallel_safe(other["kind"], field)
    pid = parallel_id(other)
    if not pid:
        _pending_index(flight, with_sid)
        pid = _new_id("p_", _parallel_ids(flight))
        other["parallel"] = {"id": pid}
    return pid


def op_add_parallel(
    flight: dict,
    raw,
    with_sid: str,
    at: Optional[int] = None,
    now: Optional[float] = None,
) -> dict:
    """``POST /steps {step, parallel_with: sid, at?}`` (round 20): a new step
    in ``sid``'s parallel group — one made of ``sid`` and it when ``sid`` has
    none (``sid`` must then be a step still ahead). It goes after the group's
    last member, or at ``at`` within the group (``lo..hi``; 400 ``bad_at``
    outside it). 400 ``not_parallel_safe`` for either kind; the rest as
    :func:`op_add_step`."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    if not isinstance(raw, dict):
        raise PlanError("step is an object", "step")
    j = _step_index(flight, with_sid)
    kind = _text(raw.get("kind"), 16).lower()
    if kind in STEP_KINDS and not parallel_safe(kind):
        raise not_parallel_safe(kind, "step.kind")
    lo, hi = group_span(flight["steps"], j)
    if at is not None:
        if isinstance(at, bool) or not isinstance(at, int) or not lo <= at <= hi:
            raise FlightError(
                "bad_at", 400, "at is %d..%d (within the group)" % (lo, hi)
            )
    i = _insert_index(flight, hi if at is None else at)
    pid = _group_of(flight, with_sid, "parallel_with")
    step = _one_step(
        dict(raw, id="", parallel={"id": pid}),
        i,
        {s["id"] for s in flight["steps"]},
        strict=not _lenient(flight),
    )
    _insert_steps(flight, [step], i, ts)
    _hist(
        flight,
        ts,
        step["id"],
        "edited",
        "%s runs in parallel with %s" % (step["title"], flight["steps"][j]["title"]),
    )
    return flight


def op_leave_parallel(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """``PATCH …/steps/{sid} {parallel: null}``: a step still ahead leaves its
    parallel group and flies right after it (a group left with one member is
    no group). No-op on a step in none."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    i = _pending_index(flight, sid)
    steps = flight["steps"]
    if not parallel_id(steps[i]):
        return flight
    _lo, hi = group_span(steps, i)
    step = steps.pop(i)
    step.pop("parallel", None)
    steps.insert(hi - 1, step)
    _tidy_parallel(steps)
    _hist(flight, ts, sid, "edited", "%s: out of its parallel group" % step["title"])
    flight["updated"] = ts
    return flight


def op_join_parallel(
    flight: dict, sid: str, with_sid: str, now: Optional[float] = None
) -> dict:
    """``PATCH …/steps/{sid} {parallel_with: other}`` (the Sky's Shift-drop):
    a step still ahead joins ``other``'s parallel group (making one with it
    when it has none), moving to after the group's last member. 400
    ``not_parallel_safe`` / ``bad_parallel`` (itself)."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    if not with_sid or with_sid == sid:
        raise FlightError("bad_parallel", 400, "parallel_with names another step")
    i = _pending_index(flight, sid)
    j = _step_index(flight, with_sid)
    steps = flight["steps"]
    for k in (i, j):
        if not parallel_safe(steps[k]["kind"]):
            raise not_parallel_safe(steps[k]["kind"], "parallel_with")
    pid = parallel_id(steps[j])
    if pid and parallel_id(steps[i]) == pid:
        return flight
    if not pid:
        _pending_index(flight, with_sid)
        pid = _new_id("p_", _parallel_ids(flight))
    first = _first_open(flight)  # sid is ahead of the cursor: it never moves
    step = dict(steps[i], parallel={"id": pid})
    other = dict(steps[j], parallel={"id": pid})
    rest = [other if k == j else s for k, s in enumerate(steps) if k != i]
    _tidy_parallel(rest)  # sid's old group may be left with one member
    other["parallel"] = {"id": pid}
    _lo, hi = group_span(rest, rest.index(other))
    if hi < first:
        raise FlightError(
            "in_progress", 409, "a step can only join a group still ahead"
        )
    rest.insert(hi, step)
    steps[:] = rest
    _tidy_parallel(steps)
    _hist(
        flight,
        ts,
        sid,
        "edited",
        "%s runs in parallel with %s" % (step["title"], other["title"]),
    )
    flight["updated"] = ts
    return flight


def _group_ids(flight: dict) -> set:
    return {s["group"]["id"] for s in flight["steps"] if s.get("group")}


def _fresh_group(flight: dict, name: str, plan_id: str = "") -> dict:
    """A new ``group`` (``g_<6hex>``) no step of ``flight`` uses yet."""
    name = _text(name, 80)
    if not name:
        raise FlightError("bad_group", 400, "a stop needs a name")
    return {
        "id": _new_id("g_", _group_ids(flight)),
        "name": name,
        "plan_id": _text(plan_id, 64),
    }


def op_add_steps(
    flight: dict,
    raws,
    at: Optional[int] = None,
    group=None,
    now: Optional[float] = None,
) -> dict:
    """Several steps at once (``POST /steps {steps, at?, group?}``), validated
    like a plan's (``steps[i]…``) and placed as :func:`op_add_step` places
    one. ``group`` (``{name}``) makes them ONE new stop; without it each keeps
    the ``group`` it came with."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    if not isinstance(raws, list):
        raise PlanError("steps is a list", "steps")
    # The ids they had (another line's): a Loop among them keeps its target.
    was = [str(r.get("id") or "") if isinstance(r, dict) else "" for r in raws]
    stripped = [dict(r, id="") if isinstance(r, dict) else r for r in raws]
    new = normalize_steps(stripped, strict=True, config_strict=not _lenient(flight))
    i = _insert_index(flight, at, len(new))
    if group is not None:
        g = _fresh_group(flight, group.get("name") if isinstance(group, dict) else "")
        for s in new:
            s["group"] = dict(g)
    return _insert_steps(flight, new, i, ts, was)


def op_add_plan(
    flight: dict, plan: dict, at: Optional[int] = None, now: Optional[float] = None
) -> dict:
    """A saved stop's steps (``POST /steps {plan_id, at?}``) as ONE new group:
    fresh step ids, ``group.name`` = the plan's name, ``group.plan_id`` = its
    id."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    new = copy.deepcopy(plan["steps"])
    i = _insert_index(flight, at, len(new))
    g = _fresh_group(flight, plan.get("name") or "Stop", plan.get("id") or "")
    for s in new:
        s["group"] = dict(g)
    return _insert_steps(flight, new, i, ts, [s["id"] for s in new])


#: Kinds a merged-in plan goes in front of when one is already ahead
#: (:func:`op_merge_plan`): the PR's own review loop and the ship rungs. A
#: kind whose ``risk`` says ``irreversible`` (Land) counts too.
MERGE_BEFORE_KINDS = frozenset({"reviews", "ship"})


def _merge_gate(step: dict) -> bool:
    """Whether a merged-in plan goes before ``step`` (see
    :data:`MERGE_BEFORE_KINDS`)."""
    kind = step.get("kind")
    if kind in MERGE_BEFORE_KINDS:
        return True
    return "irreversible" in ((STEP_KINDS.get(kind) or {}).get("risk") or [])


def _merge_counts(flight: dict, i: int) -> bool:
    """Whether step ``i`` of ``flight`` makes a same step of a merged-in plan
    redundant: it ran (done), is running or waiting on you now, or is still
    ahead (pending at or after the cursor). One skipped, or one that failed,
    did not do the work — the plan's copy is added."""
    s = flight["steps"][i]
    st = flight["step_states"].get(s["id"], {}).get("state")
    if st in ("done", "running", "waiting_you"):
        return True
    return st == "pending" and i >= flight["cursor"]


def merge_point(flight: dict) -> int:
    """Where :func:`op_merge_plan` inserts: right after the current stop (its
    whole parallel group), or, on a flight that has not taken off (ready /
    grounded), after its first stop — then moved back in front of the first
    :func:`_merge_gate` stop ahead, but never before the first open index
    nor strictly inside a parallel group."""
    steps = flight["steps"]
    first = _first_open(flight)
    if flight["cursor"] < len(steps):
        at = max(first, current_group(flight)[1])
    else:
        at = len(steps)
    at = min(at, len(steps))
    for j in range(at, len(steps)):
        if _merge_gate(steps[j]):
            at = j
            break
    if _inside_group(steps, at):
        at = max(first, group_span(steps, at)[0])
    return at


def op_merge_plan(
    flight: dict, plan: dict, now: Optional[float] = None, added=None
) -> dict:
    """Merge a saved plan's steps into a flight already in the air — how "Run
    the PR review" (``core.pr_review.run_pr_review``) adds a review route to a
    session that already flies one (one route per session).

    The merge rule:

    1. **Where.** Right after the current stop (:func:`merge_point`); when a
       ``reviews`` or ``ship`` stop (or a Land: anything irreversible) is
       already ahead, in front of the first of them instead — so the review
       runs, and its fixes are made, before the PR's comment loop, a ship
       rung or a merge, which then carry those fixes on.
    2. **Dedupe.** A plan step is left out when the flight already has a
       step of the same ``kind`` and the same ``config`` that ran (done), is
       on now, or is still ahead (:func:`_merge_counts`): no second CodeRabbit
       loop when the route already waits for one. A skipped or failed one
       does not count. A Loop whose target was left out goes too (it would
       repeat stops that are not there).
    3. **Ids.** Every added step takes the next free ``sN`` (never one the
       steps or history name), so nothing collides with the flight's own
       ids; a Loop aimed at another added step follows it to its new id.
    4. **Group.** The added steps become ONE new group named after the plan
       (``group.plan_id`` = its id), as ``POST /steps {plan_id}`` makes one.

    ``added`` (a list): the added steps are appended to it. Nothing added
    (every step already there) changes nothing. Raises :class:`FlightError`
    (``finished`` 409, ``too_many_steps`` 409)."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    steps = flight["steps"]
    have = [
        (s["kind"], s.get("config") or {})
        for i, s in enumerate(steps)
        if _merge_counts(flight, i)
    ]
    keep: List[dict] = []
    dropped: set = set()
    for s in plan.get("steps") or []:
        if (s["kind"], s.get("config") or {}) in have:
            dropped.add(s["id"])
            continue
        keep.append(copy.deepcopy(s))
    keep = [
        s
        for s in keep
        if not (
            s["kind"] == "loop"
            and str((s.get("config") or {}).get("back_to") or "") in dropped
        )
    ]
    if not keep:
        return flight
    # A parallel group that lost a member to the dedupe may be a run of one.
    _tidy_parallel(keep)
    i = merge_point(flight)
    if len(steps) + len(keep) > MAX_STEPS:
        raise FlightError(
            "too_many_steps", 409, "a route has at most %d stops" % MAX_STEPS
        )
    g = _fresh_group(flight, plan.get("name") or "Stop", plan.get("id") or "")
    for s in keep:
        s["group"] = dict(g)
    was = [s["id"] for s in keep]
    _insert_steps(flight, keep, i, ts, was)
    if added is not None:
        added.extend(keep)
    return flight


def op_edit_step(flight: dict, sid: str, patch, now: Optional[float] = None) -> dict:
    """Change a step still ahead of the flight: ``title`` / ``config`` (the
    whole config, validated like a plan step's) / ``on_fail`` / ``halt`` /
    ``group``; its kind and id stay. ``halt`` alone may also change on the
    current step (any flight not yet over, a halted one too): clearing it
    there un-marks a halt point without resuming. ``group`` is
    :func:`_edit_group`'s. ``pos`` is layout only (:func:`_set_pos`): any
    step of any flight, never refused for where the flight is."""
    ts = float(now if now is not None else time.time())
    patch = dict(patch) if isinstance(patch, dict) else {}
    if "pos" in patch:
        _set_pos(flight, sid, patch.pop("pos"))
        if not patch:
            return flight
    if "group" in patch:
        _edit_group(flight, sid, patch.pop("group"), ts)
        if not patch:
            return flight
    if "parallel" in patch:
        if patch.pop("parallel") is not None:
            raise FlightError(
                "bad_parallel",
                400,
                "parallel is null (out of its group) — join one with parallel_with",
            )
        op_leave_parallel(flight, sid, ts)
        if not patch:
            return flight
    if "parallel_with" in patch:
        op_join_parallel(flight, sid, str(patch.pop("parallel_with") or ""), ts)
        if not patch:
            return flight
    redo = False
    if set(patch) & {"title", "config", "on_fail", "when"} or "halt" not in patch:
        _editable(flight)
        cur = _current_editable(flight, sid)
        redo = cur is not None
        i = cur if cur is not None else _pending_index(flight, sid)
    else:
        _not_final(flight)
        i = _step_index(flight, sid)
        st = flight["step_states"][sid]["state"]
        if not _on_ground(flight) and (
            i < flight["cursor"]
            or st in ("done", "skipped")
            or (i > flight["cursor"] and st != "pending")
        ):
            raise FlightError(
                "in_progress",
                409,
                "%s is already behind — only a stop not yet done can halt"
                % flight["steps"][i]["title"],
            )
    raw = copy.deepcopy(flight["steps"][i])
    for key in ("title", "config", "on_fail", "halt", "when"):
        if key in patch:
            raw[key] = patch[key]
    if "when" in patch and not str(patch["when"] or "").strip():
        raw.pop("when", None)  # "" clears the condition
    step = _one_step(
        raw, i, {s["id"] for s in flight["steps"]} - {sid}, strict=not _lenient(flight)
    )
    if step == flight["steps"][i]:
        return flight
    was = bool(flight["steps"][i].get("halt"))
    flight["steps"][i] = step
    note = step["title"]
    if bool(step.get("halt")) != was:
        note += ": halt point %s" % ("set" if step.get("halt") else "cleared")
    if redo:
        _redo_with_edit(flight, sid, ts)
        note += " — it runs as edited at the next go"
    _hist(flight, ts, sid, "edited", note)
    flight["updated"] = ts
    return flight


def _current_editable(flight: dict, sid: str) -> Optional[int]:
    """``sid``'s index when it is a CURRENT stop whose options may still
    change (flow-polish round: the owner edits where it matters), else None:

    * the route is paused (at its halt point, or by the person) before it and
      nothing of it has run (pending, no detail but ``halt_hit``);
    * it failed: the route halted on it, or the failure was handed to the
      person (``detail.failed_reason``)."""
    if _on_ground(flight) or flight["state"] in FINAL:
        return None
    i = _step_index(flight, sid)
    lo, hi = current_group(flight)
    if not lo <= i < hi:
        return None
    ss = flight["step_states"][sid]
    if (
        flight["state"] == "paused"
        and ss["state"] == "pending"
        and set(ss["detail"]) <= {"halt_hit"}
    ):
        return i
    if ss["state"] == "failed" and not ss["detail"].get("moved_on"):
        return i
    if ss["detail"].get("failed_reason"):
        return i
    return None


def _redo_with_edit(flight: dict, sid: str, now: float) -> None:
    """The edited current stop starts over: its state blank (``halt_hit``
    kept, so Carry on goes into it). A failure that was waiting on the person
    becomes a halt on it, whose Retry runs the edited stop."""
    ss = flight["step_states"][sid]
    hit = {"halt_hit": True} if ss["detail"].get("halt_hit") else {}
    failed = str(ss["detail"].get("failed_reason") or "")
    flight["step_states"][sid] = dict(_blank_step_state(), detail=hit)
    lo, hi = current_group(flight)
    others = any(
        flight["step_states"][st["id"]]["state"] == "waiting_you"
        for st in flight["steps"][lo:hi]
    )
    if flight["state"] == "waiting_you" and failed and not others:
        title = next(st["title"] for st in flight["steps"] if st["id"] == sid)
        flight["state"] = "halted"
        flight["reason"] = (
            "%s was edited after it failed (%s) — press Run it again to run it"
            % (title, short_reason(failed))
        )


def _set_pos(flight: dict, sid: str, value) -> None:
    """A step's free position on the Sky (``pos``): layout only, so ANY step
    (flown, current, ahead) of any flight may move — no history, no
    ``updated`` bump. ``None`` or anything that is not two finite numbers
    clears it. 404 ``unknown_step``."""
    i = _step_index(flight, sid)
    pos = _normalize_pos(value)
    if pos is None:
        flight["steps"][i].pop("pos", None)
    else:
        flight["steps"][i]["pos"] = pos


def op_layout(flight: dict, positions) -> dict:
    """``POST /api/flights/{id}/layout {positions: {<sid>: {x, y} | null}}``:
    many :func:`_set_pos` at once; ids the flight does not have are ignored.
    400 ``bad_layout`` when ``positions`` is not an object."""
    if not isinstance(positions, dict):
        raise FlightError("bad_layout", 400, "positions is {step id: {x, y} | null}")
    ids = {s["id"] for s in flight["steps"]}
    for sid, value in positions.items():
        if sid in ids:
            _set_pos(flight, sid, value)
    return flight


def _edit_group(flight: dict, sid: str, value, now: float) -> None:
    """PATCH's ``group``. ``{name}`` renames the step's group — every step of
    it, flown ones too (a name is only a label), on any flight not yet over;
    on a step with no group, one that can change becomes a stop of its own
    under that name. ``null`` takes this one step (one that can change) out
    of its group."""
    if value is not None and not isinstance(value, dict):
        raise PlanError("group is {name} or null", "step.group")
    _not_final(flight)
    i = _step_index(flight, sid)
    step = flight["steps"][i]
    if value is None:
        _editable(flight)
        _pending_index(flight, sid)
        if step.get("group"):
            name = step.pop("group")["name"]
            _hist(flight, now, sid, "edited", "%s: out of %s" % (step["title"], name))
            flight["updated"] = now
        return
    name = _text(value.get("name"), 80)
    if not name:
        raise FlightError("bad_group", 400, "a stop needs a name")
    if not step.get("group"):
        _editable(flight)
        _pending_index(flight, sid)
        step["group"] = _fresh_group(flight, name)
        _hist(flight, now, sid, "edited", "%s: a stop of its own" % step["title"])
        flight["updated"] = now
        return
    gid = step["group"]["id"]
    if step["group"]["name"] == name:
        return
    for s in flight["steps"]:
        if s.get("group") and s["group"]["id"] == gid:
            s["group"]["name"] = name
    _hist(flight, now, sid, "edited", "the stop is now %s" % name)
    flight["updated"] = now


def op_group(flight: dict, sids, name, now: Optional[float] = None) -> dict:
    """Make the steps ``sids`` (side by side, each able to change) ONE new
    stop named ``name``; returns the new ``group``. 409 ``in_progress`` for a
    step that can't change, 400 ``bad_group`` when they are not consecutive
    (or no name / no steps)."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    if not isinstance(sids, list) or not sids:
        raise FlightError("bad_group", 400, "steps is a list of step ids")
    g = _fresh_group(flight, name)
    idx = sorted({_pending_index(flight, str(sid)) for sid in sids})
    if idx != list(range(idx[0], idx[-1] + 1)):
        raise FlightError("bad_group", 400, "only stops side by side can make one stop")
    for i in idx:
        flight["steps"][i]["group"] = dict(g)
    _hist(
        flight,
        ts,
        flight["steps"][idx[0]]["id"],
        "edited",
        "%d stops grouped as %s" % (len(idx), g["name"]),
    )
    flight["updated"] = ts
    return g


def op_ungroup(flight: dict, gid: str, now: Optional[float] = None) -> dict:
    """Every step of group ``gid`` loses it (404 ``unknown_group``) — on any
    flight not yet over, flown sub-steps too (a group is only a label)."""
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    mine = [s for s in flight["steps"] if s.get("group") and s["group"]["id"] == gid]
    if not mine:
        raise FlightError("unknown_group", 404, "no stop %s on this route" % gid)
    for s in mine:
        name = s.pop("group")["name"]
    _hist(flight, ts, mine[0]["id"], "edited", "%s taken apart" % name)
    flight["updated"] = ts
    return flight


#: ``reason`` of a flight paused because its current stop was removed.
STOP_REMOVED = "stop removed"


def _remove_at(flight: dict, i: int, now: float) -> dict:
    """Pop step ``i``: one ahead (or any on a grounded flight) just goes; a
    flown one behind the cursor shifts the cursor down with it; the CURRENT
    one leaves the flight ``paused`` (``stop removed``) with its cursor on the
    step that followed — it sits right before it. Returns the removed step."""
    lo, hi = current_group(flight)
    in_group = not _on_ground(flight) and hi - lo > 1 and lo <= i < hi
    step = flight["steps"].pop(i)
    flight["step_states"].pop(step["id"], None)
    note = step["title"]
    if in_group:
        # A member of the group in the air: the others fly on without it.
        note = "removed %s while its group flew" % step["title"]
        flight["cursor"] = lo
        _tidy_parallel(flight["steps"])
        if flight["state"] in ACTIVE:
            _advance(flight, now)
    elif not _on_ground(flight) and i < flight["cursor"]:
        flight["cursor"] -= 1
    elif not _on_ground(flight) and i == flight["cursor"]:
        flight["state"] = "paused"
        flight["reason"] = STOP_REMOVED
        note = "removed %s while it flew" % step["title"]
    _hist(flight, now, step["id"], "removed", note)
    flight["updated"] = now
    return step


LAST_STOP_REMOVED = "its last stop was removed"


def _last_ones(flight: dict, n: int, ts: float) -> bool:
    """Removing ``n`` steps would leave none: the flight has nothing left to
    fly, so it is cancelled instead (the owner's "get rid of it" on a one-stop
    line — round 12). True when that happened; the caller returns."""
    if n < len(flight["steps"]):
        return False
    op_cancel(flight, LAST_STOP_REMOVED, ts)
    return True


def _keep_loops(flight: dict, after: Sequence[dict]) -> None:
    """Refuse (409 ``loop_target``, naming the Loop) an edit whose result
    ``after`` (the steps it would leave) breaks a Loop that works now: the
    stop it repeats from removed, or moved to / past it. Such a Loop can only
    fail when it runs ("nothing to repeat"), and Undo re-adds a removed stop
    under a new id, so the edit says so instead. A Loop removed with it, or
    one already broken, is no reason to refuse."""
    titles = {s["id"]: s.get("title") or s["id"] for s in flight["steps"]}
    for loop in after:
        want = str((loop.get("config") or {}).get("back_to") or "")
        if loop.get("kind") != "loop" or not want or want == LOOP_AGENT:
            continue
        if loop_target(flight, loop) is None:
            continue  # already broken: not this edit's doing
        if loop_target({"steps": list(after)}, loop) is None:
            raise FlightError(
                "loop_target",
                409,
                "%s repeats from %s — point it at another stop, or remove it "
                "too" % (loop.get("title") or "A Loop", titles.get(want, want)),
            )


def op_remove_step(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """Take a step out of a flight not yet over — any step (docs/flights.md
    "Removing the stop that is flying", :func:`_remove_at`). Taking the last
    one out cancels the flight (:func:`_last_ones`). The step's side effects
    (an armed lane, a command) are the driver's to stop."""
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    i = _step_index(flight, sid)
    if _last_ones(flight, 1, ts):
        return flight
    _keep_loops(flight, flight["steps"][:i] + flight["steps"][i + 1 :])
    _remove_at(flight, i, ts)
    return flight


def op_remove_group(flight: dict, sid: str, now: Optional[float] = None) -> dict:
    """``DELETE …/steps/{sid}?group=1``: every step of ``sid``'s group (just
    ``sid`` when it has none), by :func:`op_remove_step`'s rules, last first
    so the cursor lands right before what followed the group. The group is
    the box the person pointed at: the run of CONSECUTIVE steps sharing the
    id around ``sid`` — another run of the same id is a box of its own."""
    ts = float(now if now is not None else time.time())
    _not_final(flight)
    i = _step_index(flight, sid)
    steps = flight["steps"]
    gid = (steps[i].get("group") or {}).get("id")

    def _same(k: int) -> bool:
        return bool(gid) and (steps[k].get("group") or {}).get("id") == gid

    lo, hi = i, i + 1
    while lo > 0 and _same(lo - 1):
        lo -= 1
    while hi < len(steps) and _same(hi):
        hi += 1
    idx = list(range(lo, hi))
    if _last_ones(flight, len(idx), ts):
        return flight
    _keep_loops(flight, steps[:lo] + steps[hi:])
    for k in reversed(idx):
        _remove_at(flight, k, ts)
    return flight


def op_move_step(flight: dict, sid: str, at, now: Optional[float] = None) -> dict:
    """Move a step still ahead of the flight to index ``at`` of the final
    list (pop then insert, like ``list.insert``). ``at`` past the end is the
    last place; at/before the current step is 409 ``in_progress`` (a grounded
    flight has none). Its ``step_states`` record moves with it; the same
    index changes nothing. Groups are left alone."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    if isinstance(at, bool) or not isinstance(at, int):
        raise PlanError("at is a step index", "at")
    i = _pending_index(flight, sid)
    steps = flight["steps"]
    if at < _first_open(flight):
        raise FlightError(
            "in_progress", 409, "a step can only move after the current one"
        )
    j = min(at, len(steps) - 1)
    if j == i:
        return flight
    moved = steps[:i] + steps[i + 1 :]
    _keep_loops(flight, moved[:j] + [steps[i]] + moved[j:])
    step = steps.pop(i)
    pid = _inside_group(steps, j)
    if pid and parallel_id(step) != pid:
        steps.insert(i, step)
        if not parallel_safe(step["kind"]):
            raise not_parallel_safe(step["kind"], "at")
        steps.pop(i)
        step["parallel"] = {"id": pid}
    steps.insert(j, step)
    _hist(flight, ts, sid, "moved", "%s, %d → %d" % (step["title"], i, j))
    flight["updated"] = ts
    return flight


# --------------------------------------------------------------------------- #
# Grounded flights: stops with no session yet
# --------------------------------------------------------------------------- #
def ground(
    plan: Optional[dict] = None,
    raw_steps=None,
    name: str = "",
    by: str = "user",
    now: Optional[float] = None,
    edits_default=None,
) -> dict:
    """Store a ``grounded`` flight (``POST /start {grounded: true}``): no
    session, cursor 0, every step pending; the driver never touches it until
    :func:`attach`. ``plan``'s steps come as ONE group (as the add route
    makes them), then ``raw_steps`` validated like a plan's — grouped under
    ``name`` when it is set. Steps are ``s1..sN``. ``plan_id`` is the plan's
    (or ``adhoc``); ``plan_name`` is ``name``, else the plan's, else "Stops".
    ``edits_default`` (``{kind, target}``, :func:`normalize_edits_default`)
    makes it an EDITOR of that intake source's default stops: stored on the
    flight, refused take-off. Raises :class:`PlanError` (``steps…``) and
    :class:`FlightError` (``needs_steps`` 400)."""
    ts = float(now if now is not None else time.time())
    name = _text(name, 120)
    steps: List[dict] = []
    taken: set = set()
    if plan is not None:
        g = {
            "id": _new_id("g_", taken),
            "name": _text(plan.get("name") or "Stop", 80),
            "plan_id": _text(plan.get("id"), 64),
        }
        taken.add(g["id"])
        for s in copy.deepcopy(plan["steps"]):
            steps.append(dict(s, group=dict(g)))
    if raw_steps is not None:
        if not isinstance(raw_steps, list):
            raise PlanError("steps is a list", "steps")
        stripped = [dict(s, id="") if isinstance(s, dict) else s for s in raw_steps]
        # On the ground a block may be incomplete (its config); take-off
        # validates. Its kind and shape are checked as always.
        given = normalize_steps(stripped, strict=True, config_strict=False)
        if name:
            g = {"id": _new_id("g_", taken), "name": name[:80], "plan_id": ""}
            for s in given:
                s["group"] = dict(g)
        steps += given
    if not steps:
        raise FlightError(
            "needs_steps", 400, "a route on the Overview needs plan_id or steps"
        )
    if len(steps) > MAX_STEPS:
        raise PlanError("a route has at most %d stops" % MAX_STEPS, "steps")
    _renumber_after([], steps)
    flight = _normalize_flight(
        "pending",
        {
            "id": "pending",
            "plan_id": (plan or {}).get("id") or ADHOC_PLAN_ID,
            "plan_name": name or (plan or {}).get("name") or "Stops",
            "steps": steps,
            "subject": {"kind": "manual"},
            "session": "",
            "state": GROUNDED,
            "cursor": 0,
            "started": ts,
            "updated": ts,
            "by": by,
            "edits_default": edits_default,
        },
    )
    return _put_new(flight)


def op_attach(
    flight: dict,
    title: str,
    repo_root: str = "",
    branch: str = "",
    seeded: bool = False,
    now: Optional[float] = None,
    triggered_by: Optional[dict] = None,
    start_on: str = "now",
) -> dict:
    """Bind a grounded ``flight`` to session ``title`` and take off from its
    cursor: ``running`` (history ``attached``), or ``paused`` at a halt point
    on that step. ``seeded``: the session was just created with the first
    (agent) step as its initial prompt, so that step is already running —
    :func:`take_off`'s rule. ``triggered_by`` (a Handoff stop started it):
    recorded on the flight. ``start_on`` ``"prompt"`` / ``"run"``
    (docs/flights.md "Round 19"): bound but left ``ready`` (nothing started,
    ``seeded`` ignored). 409 ``not_grounded`` on any other flight; 409
    ``edits_default`` on a chain editing a source's default stops."""
    ts = float(now if now is not None else time.time())
    if flight["state"] != GROUNDED:
        raise FlightError("not_grounded", 409, "this route already has a session")
    _refuse_editor(flight)
    if not title:
        # Bound to a folder, no session: a Loop back to the agent has none.
        check_agent_loops(dict(flight, session="", free=True, state="running"))
    trig = _normalize_triggered_by(triggered_by)
    if trig is not None:
        flight["triggered_by"] = trig
    if flight.pop("last_run", None) is not None:
        # Run again: every stop pending, from the top.
        for s in flight["steps"]:
            flight["step_states"][s["id"]] = _blank_step_state()
        flight["cursor"] = 0
    flight["session"] = str(title)
    flight["repo_root"] = str(repo_root or "")
    flight["branch"] = str(branch or "")
    # No session: a free chain, run in the folder ``repo_root``.
    if title:
        flight.pop("free", None)
    else:
        flight["free"] = True
    flight["state"] = "running"
    flight["reason"] = ""
    flight["started"] = ts
    flight["updated"] = ts
    flight["gone_since"] = 0.0
    cur = _current(flight)
    _hist(
        flight,
        ts,
        cur["id"] if cur else "",
        "attached",
        ("attached to %s" % title) if title else ("running in %s" % repo_root),
    )
    if start_on in ("prompt", "run") and cur is not None:
        flight["state"] = READY
        flight["start_on"] = start_on
        flight["ready_since"] = ts
        return flight
    if cur is None:
        _finish(flight, "done", "", ts)
    elif seeded and cur["kind"] == "agent":
        ss = flight["step_states"][cur["id"]]
        ss["state"] = "running"
        ss["since"] = ts
        ss["detail"] = {"seeded": True}
        _hist(flight, ts, cur["id"], "started", "the session's first prompt")
    else:
        _hit_halt_point(flight, ts)
    return flight


def attach(
    flight_id: str,
    title: str,
    repo_root: str = "",
    branch: str = "",
    seeded: bool = False,
    now: Optional[float] = None,
    triggered_by: Optional[dict] = None,
    start_on: str = "now",
) -> dict:
    """:func:`op_attach` under the store lock, refusing (404 ``unknown_flight``,
    409 ``not_grounded``, 409 ``in_flight`` when ``title`` already has an
    unfinished flight) against the store as it is."""
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        f = flights.get(str(flight_id or ""))
        if f is None:
            raise FlightError("unknown_flight", 404, "no such route")
        if f["state"] != GROUNDED:
            raise FlightError("not_grounded", 409, "this route already has a session")
        for g in flights.values():
            if title and g["session"] == title and g["state"] in UNFINISHED:
                raise FlightError(
                    "in_flight",
                    409,
                    "%s is already on a route (%s)" % (title, g["plan_name"]),
                )
        op_attach(f, title, repo_root, branch, seeded, now, triggered_by, start_on)
        f = _normalize_flight(f["id"], f) or f
        flights[f["id"]] = f
        _save_flights_locked(flights)
    return copy.deepcopy(f)


def op_split_off(flight: dict, sid: str, pos=None, now: Optional[float] = None) -> dict:
    """``POST /api/flights/{id}/steps/{sid}/split_off`` (docs/flights.md
    "Round 18: Split off"): ``sid`` and every step after it leave ``flight``
    for a new grounded flight (returned, not stored — :func:`split_off` stores
    both), named "<plan name> (from <step title>)", its steps ``s1..sN`` with
    a Loop among them re-aimed at its target's new id. Each keeps its ``pos``;
    the first one's becomes ``pos`` (the drop) when given. 409
    ``not_pending`` when any of them has started (or sits at/before the
    current step), 409 ``whole_chain`` when it would take every step,
    ``finished`` on a flight that is over, 404 ``unknown_step``."""
    ts = float(now if now is not None else time.time())
    _editable(flight)
    i = _step_index(flight, sid)
    moved = flight["steps"][i:]
    for k, s in enumerate(moved):
        ss = flight["step_states"][s["id"]]
        if i + k < _first_open(flight) or ss["state"] != "pending" or ss["detail"]:
            raise FlightError(
                "not_pending",
                409,
                "%s has already started — only stops still ahead can split off"
                % s["title"],
            )
    if i == 0:
        raise FlightError(
            "whole_chain", 409, "that is the whole route — move the route instead"
        )
    # A Loop leaving without the stop it repeats from would name a stop its
    # new line does not have.
    _keep_loops(flight, moved)
    was = [s["id"] for s in moved]
    new = copy.deepcopy(moved)
    _renumber_after([], new)
    _follow_loop_targets(new, was)
    drop = _normalize_pos(pos)
    if drop is not None:
        new[0]["pos"] = drop
    name = "%s (from %s)" % (flight["plan_name"] or "Stops", moved[0]["title"])
    chain = _normalize_flight(
        "pending",
        {
            "id": "pending",
            "plan_id": ADHOC_PLAN_ID,
            "plan_name": name[:120],
            "steps": new,
            "subject": {"kind": "manual"},
            "session": "",
            "state": GROUNDED,
            "cursor": 0,
            "started": ts,
            "updated": ts,
            "by": flight.get("by") or "user",
        },
    )
    if chain is None:  # pragma: no cover — moved is never empty
        raise FlightError("needs_steps", 400, "nothing to split off")
    del flight["steps"][i:]
    for s in moved:
        flight["step_states"].pop(s["id"], None)
        _hist(flight, ts, s["id"], "removed", "%s, split off" % s["title"])
    flight["cursor"] = min(flight["cursor"], len(flight["steps"]))
    flight["updated"] = ts
    return chain


def split_off(
    flight_id: str, sid: str, pos=None, now: Optional[float] = None
) -> Tuple[dict, dict]:
    """:func:`op_split_off` under the store lock → ``(flight, chain)``, both
    written at once (404 ``unknown_flight``)."""
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        f = flights.get(str(flight_id or ""))
        if f is None:
            raise FlightError("unknown_flight", 404, "no such route")
        f = copy.deepcopy(f)
        chain = op_split_off(f, sid, pos, now)
        f = _normalize_flight(f["id"], f) or f
        flights[f["id"]] = f
        chain["id"] = _new_id("f_", _taken_ids(flights))
        flights[chain["id"]] = chain
        _save_flights_locked(flights)
    return copy.deepcopy(f), copy.deepcopy(chain)


# --------------------------------------------------------------------------- #
# Ready chains (docs/flights.md "Round 19: a chain starts when you say so")
# --------------------------------------------------------------------------- #
#: A body's ``start_on`` for a route a PERSON picked for a session (the
#: Canvas, a tile's switch popover, the selection bar; SPEC §7.2, OD-25/90):
#: it starts at once, unless Settings › Experimental "Picked routes wait for
#: Run" (``wait-run``) is on, when it waits ready for Run as in 0.x. Never
#: stored: :func:`normalize_start_on` turns it into ``"now"`` or ``"run"``.
PICKED = "picked"


def picked_start_on() -> str:
    """How a picked route starts on this computer: ``"run"`` while the
    ``wait-run`` experiment is on, else ``"now"``."""
    from backend.web.core import experimental

    return "run" if experimental.is_on("wait-run") else "now"


def normalize_start_on(raw) -> str:
    """A body's ``start_on``: absent / null / ``""`` is ``"now"`` (today's
    behaviour); :data:`PICKED` is :func:`picked_start_on`; anything else
    outside :data:`START_ON` is 400 ``bad_start_on``."""
    if raw is None or raw == "":
        return "now"
    value = str(raw).strip().lower()
    if value == PICKED:
        return picked_start_on()
    if value not in START_ON:
        raise FlightError(
            "bad_start_on", 400, "start_on is one of %s" % " | ".join(START_ON)
        )
    return value


def _not_ready(flight: dict) -> None:
    if flight["state"] != READY:
        raise FlightError(
            "not_ready",
            409,
            "this route is not waiting to start (it is %s)" % flight["state"],
        )


def op_take_off(flight: dict, by: str = "run", now: Optional[float] = None) -> dict:
    """A ``ready`` flight takes off at cursor 0: ``running``, history
    ``took_off`` with ``by`` (``"run"`` | ``"prompt"``). ``by="prompt"``: it
    flies AFTER the session's turn — the first stop carries
    ``detail.after_turn`` (and ``turn_from``, the take-off time) and waits
    for that turn to end (:func:`_after_turn`); a halt point on it still
    holds first. Every stop is validated as a plan's first
    (:class:`PlanError`). 409 ``not_ready`` on any other state."""
    ts = float(now if now is not None else time.time())
    _not_ready(flight)
    validate_for_takeoff(flight)
    who = by if by in TOOK_OFF_BY else "run"
    flight["state"] = "running"
    flight["reason"] = ""
    flight["cursor"] = 0
    flight["updated"] = ts
    cur = _current(flight)
    flight["history"].append(
        {
            "at": ts,
            "step": cur["id"] if cur else "",
            "event": "took_off",
            "note": "on your next prompt" if who == "prompt" else "Run pressed",
            "by": who,
        }
    )
    if len(flight["history"]) > MAX_HISTORY:
        del flight["history"][: len(flight["history"]) - MAX_HISTORY]
    if cur is None:
        _finish(flight, "done", "", ts)
        return flight
    if who == "prompt":
        lo, hi = current_group(flight)
        for k in range(lo, hi):
            d = flight["step_states"][flight["steps"][k]["id"]]["detail"]
            d["after_turn"] = True
            d["turn_from"] = ts
    _hit_halt_point(flight, ts)
    return flight


def op_start_on(flight: dict, value, now: Optional[float] = None) -> dict:
    """``PATCH /api/flights/{id} {start_on}`` on a ``ready`` flight (else 409
    ``not_ready``): ``"prompt"`` / ``"run"`` change how it starts;
    ``"now"`` runs it (:func:`op_take_off` by Run). 400 ``bad_start_on``."""
    ts = float(now if now is not None else time.time())
    if value is None or value == "":
        raise FlightError(
            "bad_start_on", 400, "start_on is one of %s" % " | ".join(START_ON)
        )
    want = normalize_start_on(value)
    _not_ready(flight)
    if want == "now":
        return op_take_off(flight, "run", ts)
    if want != flight["start_on"]:
        flight["start_on"] = want
        flight["updated"] = ts
        _hist(
            flight,
            ts,
            "",
            "edited",
            "starts %s"
            % ("on your next prompt" if want == "prompt" else "when you press Run"),
        )
    return flight


def on_prompt(title: str, now: Optional[float] = None) -> Optional[Tuple[dict, dict]]:
    """A prompt went into session ``title`` (a server send path): its
    ``ready`` flight with ``start_on: "prompt"`` takes off after that turn
    (:func:`op_take_off` by ``prompt``) → ``(before, after)``, else None.
    A flight whose stops are not ready to fly (a :class:`PlanError`) stays
    ready. Never raises a refusal."""
    if not title:
        return None
    ts = float(now if now is not None else time.time())
    with _store_write(flights_path()):
        flights = _load_flights_locked()
        f = None
        for g in flights.values():
            if g["session"] == title and g["state"] == READY:
                if f is None or g["started"] > f["started"]:
                    f = g
        if f is None or f["start_on"] != "prompt":
            return None
        before = copy.deepcopy(f)
        after = copy.deepcopy(f)
        try:
            op_take_off(after, "prompt", ts)
        except (FlightError, PlanError):
            return None
        after = _normalize_flight(after["id"], after) or after
        flights[after["id"]] = after
        _save_flights_locked(flights)
    return before, copy.deepcopy(after)


def ready_turn_started(flight: dict, row: dict) -> bool:
    """The driver tick's catch for a turn typed straight into the terminal:
    ``flight`` is ``ready`` on ``start_on: "prompt"`` and its session's
    ``row`` (``/api/instances`` facts) is working on a turn that started
    AFTER it became ready (``activity_since`` > ``ready_since``). A turn
    already under way then does not count. Pure."""
    if flight.get("state") != READY or flight.get("start_on") != "prompt":
        return False
    if str((row or {}).get("activity") or "") != "working":
        return False
    since = _float((row or {}).get("activity_since"))
    return since > float(flight.get("ready_since") or 0.0) > 0.0


def _your_turn_is_it(flight: dict, step: dict) -> bool:
    """The first stop is an Agent stop with no prompt of its own (nor a fresh
    session of its own): the prompt that took the flight off IS that stop."""
    return (
        step["kind"] == "agent"
        and not step["config"].get("fresh")
        and not fill_prompt(step["config"].get("prompt") or "", flight).strip()
    )


def _after_turn(flight: dict, step: dict, ss: dict, sess: dict, now: float):
    """The gate on the first stop of a flight that took off on a prompt
    (``detail.after_turn``): a visible wait while that prompt's turn has not
    started (up to :data:`AFTER_TURN_START_S`) or is still going, else
    None — or, when that stop is an empty Agent stop, its ``done`` with
    receipt :data:`YOUR_PROMPT`."""
    d = ss["detail"]
    since = float(d.get("turn_from") or 0.0)
    held = _settle(d, sess, since, now, need_work=True, deadline=AFTER_TURN_START_S)
    activity = "idle" if sess.get("sleeping") else str(sess.get("activity") or "")
    if held is not None and held["action"] != "fail":
        if activity == "clarify" and (
            d.get("worked_at") or held.get("detail", {}).get("worked_at")
        ):
            held = None  # the turn stopped on a question for you: it is over
        else:
            held["note"] = "after your turn — %s" % held["note"]
            return held
    if _your_turn_is_it(flight, step):
        return _receipt(
            {"action": "done", "note": "your prompt's turn settled"}, YOUR_PROMPT
        )
    return None


def next_until(spec: str, now: float) -> float:
    """Epoch of the next local ``HH:MM`` after ``now`` (today or tomorrow)."""
    m = _HHMM_RE.match(str(spec or ""))
    if m is None:
        return now
    here = _dt.datetime.fromtimestamp(now)
    at = here.replace(
        hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0
    )
    if at.timestamp() <= now:
        at = at + _dt.timedelta(days=1)
    return at.timestamp()


# --------------------------------------------------------------------------- #
# Plug-in kinds (docs/flights.md "Round 15"): every module of
# ``core/flight_kinds/`` registers one kind; installed here, after everything
# a plug-in may use at import time is defined.
# --------------------------------------------------------------------------- #
def install_kinds() -> None:
    """Merge the registered plug-in kinds into :data:`STEP_KINDS`,
    :data:`SESSION_KINDS` and :data:`AGENT_KINDS` (idempotent; a test that
    registers a fake kind calls it again)."""
    global SESSION_KINDS, AGENT_KINDS
    _kinds.load()
    for plug in _kinds.all_kinds():
        STEP_KINDS[plug.kind] = plug.spec
        if plug.needs_session:
            SESSION_KINDS = SESSION_KINDS | {plug.kind}
        else:
            SESSION_KINDS = SESSION_KINDS - {plug.kind}
        if plug.types_to_agent:
            AGENT_KINDS = AGENT_KINDS | {plug.kind}
        else:
            AGENT_KINDS = AGENT_KINDS - {plug.kind}


install_kinds()
