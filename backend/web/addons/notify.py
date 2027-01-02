"""Notify addon: session-event notifications over two channels (roadmap B5).

The reference implementation of the *generic* extension path — manifest →
``core/slots.js`` imports the descriptor's ``module`` → the module registers
itself in ``window.mindflockAddons`` → ``init(ctx)`` subscribes to the client
event bus (``window.mindflock.events``). See docs/extensions.md.

What it does: notifies you when a session needs you (activity →
``clarify``), when its open PR leaves the review stage (merged / closed), when it
blows its cost budget, and a few opt-in transitions besides. One rule list
(:data:`NOTIFY_RULES`), two delivery channels:

* **Browser** — ``static/addons/notify.js`` applies the rules client-side, where
  the Notification API (and its permission prompt) lives. Only fires while a tab
  is open on a secure origin.
* **ntfy** (optional, off by default) — this module applies the same rules
  *server-side* on the event bus and pushes to the user's ntfy topic
  (:mod:`backend.web.core.ntfy`), so the alert reaches a phone with nothing open
  at all. That is the channel that makes "go check on session X" work while
  you're away from the machine.

The rules stay server-side data so the backend remains the one source of truth
for which transitions matter. Each rule has a switch per channel (This
computer, Phone: :data:`CHANNELS`), set per group in Settings › Notifications'
matrix (:data:`NOTIFY_GROUPS`) or per rule in a group's drill-in; a rule's
own switch, as a 0.24 settings file saved it, still governs both.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from backend.config import settings as settings_store
from backend.web.core import agent_io as _agent_io
from backend.web.core import aliases as _aliases
from backend.web.core import auth as _web_auth
from backend.web.core import events as _events
from backend.web.core import mobile_access, mobile_announce, ntfy, voice_actions
from backend.web.core import plan_card as _plan_card

from .base import SECRET_MASK, Addon, AppContext, FrontendDescriptor

#: Event → notification rules both channels apply. ``old``/``new`` of ``None``
#: match any value; ``{session}`` in title/body is replaced with the envelope's
#: session title and ``{detail}`` with the envelope's ``data.detail`` (a
#: sentence the emitter wrote for humans; empty when the event has none). Each rule has a stable ``id``, a short ``label`` and a
#: one-line ``description`` for the settings UI (plain words, no placeholders —
#: ``title``/``body`` are the notification's own text), and a ``default_enabled`` flag: default-on rules are opt-out
#: (muted via settings.notifications.muted_rules); default-off rules are opt-in
#: (turned on via settings.notifications.enabled_rules) because they're noisy.
#:
#: ``priority``/``tags`` are ntfy-only presentation: priority 4 buzzes a phone
#: through most do-not-disturb setups, 2 lands silently, 3 is normal — so the
#: "come look at this" rules ring and the ambient ones don't. Tags are ntfy's
#: emoji shortcodes, kept to widely-supported names.
NOTIFY_RULES: List[dict] = [
    {
        # The rail's Offline state (sessionState.ts names this rule id for
        # its toast and badge gating): the agent process is gone and the chip
        # offers Restart.
        "id": "session_offline",
        "label": "A session's agent closes",
        "was": ["A session stops unexpectedly"],
        "description": "The agent closed by itself. Restart it from the sidebar.",
        "event": "session.activity_changed",
        "old": None,
        "new": "offline",
        "title": "{session}: agent closed",
        "body": "Its agent closed by itself — Restart it from the sidebar.",
        "default_enabled": True,
        "priority": 3,
        "tags": ["zzz"],
    },
    {
        # Both ways an agent waits on you: a dialog (activity → clarify) and a
        # question asked in plain prose at the end of its turn
        # (``session.question``, core.asking) — ``also`` lists the second
        # event shape. One identity per dialog/question: see _NEEDS_INPUT_MEMORY_S.
        "id": "needs_input",
        "label": "A session asks you something",
        "was": ["A session asks you a question"],
        "description": "The agent waits for your answer.",
        "event": "session.activity_changed",
        "old": None,
        "new": "clarify",
        "also": [{"event": "session.question", "old": None, "new": None}],
        "title": "{session} asks you",
        "body": "The agent is waiting on a clarification.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["question"],
    },
    {
        # Keyed on the PR lookup's own state, NOT on the stage leaving "pr".
        # The stage ladder drops off "pr" whenever the tree goes dirty or a
        # commit runs (agent_state._session_stage returns "agent"/"precommit"
        # before it ever consults the PR), so the old `stage_changed old="pr"`
        # rule fired "PR merged or closed" on every edit of a PR that was open
        # the whole time — then fired again as the session climbed back to "pr".
        # `old: "OPEN"` covers both real endings (MERGED and CLOSED).
        "id": "pr_closed",
        "label": "A pull request merges or closes",
        "was": ["A pull request is merged or closed"],
        "description": "The pull request is no longer open.",
        "event": "session.pr_state_changed",
        "old": "OPEN",
        "new": None,
        "title": "{session}: PR merged or closed",
        "body": "The pull request is no longer open.",
        "default_enabled": True,
        "priority": 3,
        "tags": ["white_check_mark"],
    },
    {
        # The other side of a PR's life, and the one that is actually waiting on
        # a human: somebody approved it. Keyed on the REVIEW verdict rather than
        # on `mergeable_state`, which says "blocked" both for a missing review
        # and for a failing required check, and says nothing at all once the
        # approval lands. Emitted per real transition (agent_state.
        # _track_pr_review), so an approval that was already there when the
        # server started is never re-announced.
        "id": "pr_approved",
        "label": "A pull request is approved",
        "description": "A reviewer approved it. It's ready to merge.",
        "event": "session.pr_review_changed",
        "old": None,
        "new": "approved",
        "title": "{session}: PR approved",
        "body": "A reviewer approved the pull request — it is ready to merge.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["white_check_mark"],
    },
    {
        # Opt-in twin: the review came back asking for changes. Off by default
        # because the agent is usually still working in that session anyway, so
        # for most people it lands on a window they are already looking at.
        "id": "pr_changes_requested",
        "label": "A reviewer asks for changes",
        "description": "Someone requested changes on a session's pull request.",
        "event": "session.pr_review_changed",
        "old": None,
        "new": "changes_requested",
        "title": "{session}: changes requested",
        "body": "A reviewer asked for changes on the pull request.",
        "default_enabled": False,
        "priority": 3,
        "tags": ["memo"],
    },
    {
        # J5 — cost guardrail: emitted once per session when its estimated
        # cost crosses the configured per-session budget (data: {cost, budget}).
        "id": "budget_exceeded",
        "label": "A session passes its cost budget",
        "was": ["A session goes over its cost budget"],
        "description": "Set the budget in Settings › Accounts & limits.",
        "event": "session.budget_exceeded",
        "old": None,
        "new": None,
        "title": "{session} passed its cost budget",
        "body": "The session's estimated cost passed its budget.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["moneybag"],
    },
    {
        # Roadmap D: the agent ran out of usage and is parked on its CLI's
        # limit screen. Actionable in the "stop waiting for this one" sense —
        # nothing will move until the provider's window resets, and MindFlock
        # picks it back up on its own when it does.
        "id": "usage_limit",
        "label": "A session runs out of usage",
        "description": "It waits until your plan's usage resets.",
        "event": "session.activity_changed",
        "old": None,
        "new": "limit",
        "title": "{session} ran out of usage",
        "body": "The agent hit its usage limit. MindFlock resumes it when the window resets.",
        "default_enabled": True,
        "priority": 3,
        "tags": ["hourglass"],
    },
    {
        # The other end of the same story. Emitted once per reopening by the
        # drain-loop watcher (server._watch_one_limited), which only ever looks
        # at sessions that had run out — so this cannot fire on a window that
        # merely rolled over while everything was fine.
        "id": "usage_restored",
        "label": "Usage comes back",
        "description": "A session that ran out of usage can run again.",
        "event": "session.usage_restored",
        "old": None,
        "new": None,
        "title": "Usage is back",
        "body": "The provider's window reset — {session} can run again.",
        "default_enabled": True,
        "priority": 3,
        "tags": ["arrows_counterclockwise"],
    },
    {
        # Opt-in: a session's work really is over — useful for babysitting a
        # long autonomous run.
        #
        # Keyed on ``session.turn_ended``, NOT on ``session.activity_changed``
        # with ``new == "idle"``. That was the same rule this used to be, and it
        # fired on a chip colour: at the end of every assistant turn (ten per
        # conversation), on a session that had merely booted to a bare prompt,
        # between two prompts of a draining queue, and on every re-opened window
        # — because the CLI's Stop hook says a turn ENDED and says nothing about
        # whether one ever began. ``turn_ended`` asserts the three things this
        # sentence has always claimed: the agent was observed working, it has
        # stayed idle since, and nothing is queued to wake it up.
        #
        # The id is unchanged on purpose: an existing opt-in in
        # settings.notifications.enabled_rules carries straight over and simply
        # gets quieter, with no migration.
        "id": "session_idle",
        "label": "A session finishes its work",
        "description": "The agent stopped and nothing else is queued.",
        "event": "session.turn_ended",
        "old": None,
        "new": None,
        "title": "{session} has finished",
        "body": "The agent finished its turn and has been idle since, with nothing queued.",
        # On by default (it is what a new user leaves sessions running FOR),
        # but it was opt-in until 2026-10: anyone who has saved a rule choice
        # keeps what they had — see ``was_opt_in`` in :func:`_rule_enabled`.
        "default_enabled": True,
        "was_opt_in": True,
        "priority": 2,
        "tags": ["zzz"],
    },
    {
        # Team runs (core.team_run_driver is the ONE emitter): an escalation
        # the RUN originated — stalled after two nudges, hooks failed twice, a
        # blocked report, a session gone after a restart, the budget spent.
        # Each fires once per (run, task, reason, incarnation). A dialog is
        # NOT re-announced here: needs_input already fired for that session.
        # The emitter writes the whole sentence into ``detail`` ("Q4
        # payments: PAY-421 hooks failed twice").
        "id": "run_needs_you",
        "label": "A team run needs you",
        "description": "A session in a team run is stuck or blocked.",
        "event": "run.needs_you",
        "old": None,
        "new": None,
        "title": "A team run needs you",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["raising_hand"],
    },
    {
        # Once per group, when its last task is done (persisted, so a restart
        # never repeats it; a group that finished while the server was down
        # announces once after the boot quiet window).
        "id": "run_finished",
        "label": "A team run finishes",
        "description": "Every session in the team run is done.",
        "event": "run.finished",
        "old": None,
        "new": None,
        "title": "A team run finished",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 3,
        "tags": ["checkered_flag"],
    },
    {
        # Opt-in: every member that reaches its lane. Its rail row and the
        # bell already show these; a push per PR is ambient, not actionable.
        "id": "run_task_shipped",
        "label": "A team run session ships",
        "description": "One session in a team run reached its goal, such as opening its pull request.",
        "event": "run.task_shipped",
        "old": None,
        "new": None,
        "title": "Shipped",
        "body": "{detail}",
        "default_enabled": False,
        "priority": 2,
        "tags": ["package"],
    },
    {
        # Opt-in (noisy): the commit hit the pre-commit lock — hooks are running
        # (stage -> "precommit"). See server._session_stage.
        "id": "precommit_running",
        "label": "Pre-commit hooks start",
        "description": "A commit is running your repo's pre-commit checks.",
        "event": "session.stage_changed",
        "old": None,
        "new": "precommit",
        "title": "{session}: pre-commit hooks running",
        "body": "A commit triggered the pre-commit hooks.",
        "default_enabled": False,
        "priority": 2,
        "tags": ["hourglass"],
    },
    {
        # Default-on (actionable, not noisy): a commit was blocked by the
        # pre-commit hooks and the tree is still dirty, so the session parks in
        # the "interrupt" stage (see server._session_stage). This is the failure
        # counterpart to precommit_running — it fires once per block, and the
        # session needs a re-commit to move on.
        "id": "precommit_failed",
        "label": "Pre-commit hooks block a commit",
        "description": "The commit didn't land. The session needs to commit again.",
        "event": "session.stage_changed",
        "old": None,
        "new": "interrupt",
        "title": "{session}: pre-commit hooks failed",
        "body": "A commit was blocked by the pre-commit hooks — re-commit to continue.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["x"],
    },
    {
        # Verify, opt-in: the headless one-shot finished WRITING a checklist.
        # ``session.test_plan_ready`` means "there are steps worth showing" —
        # the same narrow meaning the Verify dialog refetches on.
        #
        # Worth a rule because generation announces itself nowhere a human is:
        # a push kicks it off, it runs on a thread for up to
        # ``test_plans.TIMEOUT_GENERATE``, and the row says "writing…" until
        # somebody happens to be looking at it. Opt-in because a flock that
        # pushes all day writes one of these per session per branch, which is
        # ambient rather than actionable.
        "id": "verify_plan_ready",
        "label": "Verify steps are written",
        "description": "Verify finished writing the steps for a push.",
        "event": "session.test_plan_ready",
        "old": None,
        "new": None,
        "title": "{session}: Verify steps written",
        "body": "The steps to verify this work are written.",
        "default_enabled": False,
        "priority": 2,
        "tags": ["clipboard"],
    },
    {
        # The failure half of that same moment, and its own rule because a rule
        # matches exactly ONE event and ``test_plan_ready`` deliberately keeps
        # its success-only meaning (see ``server._generate_test_plan``).
        # Folded in, "tell me when the plan is written" would go silent in the
        # one case most worth telling a human about: the attempt that produced
        # no checklist at all.
        #
        # ON by default since round 4 (was opt-in): a push whose checklist
        # silently failed was the one Verify outcome nobody heard about. Anyone
        # who already saved a rule choice keeps it (``was_opt_in``).
        "id": "verify_plan_failed",
        "label": "Verify steps couldn't be written",
        "description": "Verify couldn't write the steps for a push.",
        "event": "session.test_plan_failed",
        "old": None,
        "new": None,
        "title": "{session}: couldn't write the Verify steps",
        "body": "No steps were written — open Verify on the session to see why.",
        "default_enabled": True,
        "was_opt_in": True,
        "priority": 3,
        "tags": ["warning"],
    },
    {
        # A checklist came DUE: the work shipped (merged, deploy wait over) and
        # its steps are ready to check — "your turn". On by default: it is the
        # moment the whole feature exists to deliver, and it lands minutes or
        # days after the push, usually while nobody is looking.
        #
        # ``ntfy: False`` — the phone push for this moment is
        # ``test_plans_driver._notify_test_plan_due``, which sends it at most
        # once per checklist and says how many steps are yours; this rule's
        # switch gates that push too, so one toggle governs both channels.
        "id": "verify_plan_due",
        "label": "Shipped work is ready to verify",
        "description": "The work shipped and its Verify steps are ready to check.",
        "event": "session.test_plan_due",
        "old": None,
        "new": None,
        "title": "{session} shipped — ready to verify",
        "body": "Its Verify steps are ready to check.",
        "default_enabled": True,
        "ntfy": False,
        "priority": 3,
        "tags": ["white_check_mark"],
    },
    {
        # An agent's check FOUND A FAILURE — the most valuable outcome Verify
        # has, and the one that must not wait for somebody to open the dialog.
        # The emitter stamps ``new = "failed"`` on ``test_plan_checked`` when
        # any step failed, so this matches only those; the opt-in rule below
        # still hears every finished run.
        "id": "verify_run_failed",
        "label": "Verify fails",
        "description": "A Verify step didn't do what was expected.",
        "event": "session.test_plan_checked",
        "old": None,
        "new": "failed",
        "title": "{session}: Verify failed",
        # The emitter's sentence names the step ("1 step failed: …") — never
        # "the Verify stop on its route", which an on-demand Verify has none of.
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["x"],
    },
    {
        # A check that NEEDS THE PERSON: steps only they can do, or a sign-off
        # (``needs_you``). It waits on them until they confirm, so it is the
        # one Verify moment that must ring — the emitter stamps ``new =
        # "needs_you"`` and writes what to do into ``detail``.
        "id": "verify_needs_you",
        "label": "Verify needs you",
        "description": "Verify is waiting for you to check something and confirm.",
        "event": "session.test_plan_checked",
        "old": None,
        "new": "needs_you",
        "title": "{session}: Verify needs you",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["eyes"],
    },
    {
        # Verify, opt-in: an agent finished WORKING a checklist — the far end of
        # a run. Starting one is loud (a toast, a row that changes, a terminal
        # that opens) and it lands its answers minutes later in a dialog the
        # user has almost certainly navigated away from.
        #
        # The envelope carries ``failed`` and ``needs_you``, which is what lets
        # the in-app toast say "8 passed, 3 need your eyes". A push cannot: the
        # templates fill ``{session}`` and ``{detail}``, and this event writes
        # no ``detail``. So the body says where the numbers are rather than
        # inventing them.
        "id": "verify_run_finished",
        "label": "Verify finishes",
        "description": "The agent finished verifying its work.",
        "event": "session.test_plan_checked",
        "old": None,
        "new": None,
        "title": "{session}: Verify finished",
        "body": "The agent finished verifying — open the session to see what it found.",
        "default_enabled": False,
        "priority": 3,
        "tags": ["ballot_box_with_check"],
    },
    {
        # …and the way a run ends having reported NOTHING: the agent window died,
        # or the two-hour deadline released it. Separate for the same reason as
        # ``verify_plan_failed`` — one rule, one event — and it earns the switch
        # more than most, because a released run reverts the plan to "not checked
        # yet", making a run that was started, billed and abandoned
        # indistinguishable from a button nobody ever pressed.
        "id": "verify_run_gave_up",
        "label": "Verify stops without answers",
        "description": "Verify stopped before the agent recorded anything.",
        "event": "session.test_plan_gave_up",
        "old": None,
        "new": None,
        "title": "{session}: Verify gave up",
        "body": "{detail}",
        "default_enabled": False,
        "priority": 3,
        "tags": ["warning"],
    },
    {
        # A command an agent started has run past the long-command threshold
        # while still busy (core.long_commands): the machine may be crawling
        # because of it. Default-on, said once per process; the app's card
        # and the row's chip hold Stop / Leave.
        "id": "long_command",
        "label": "An agent's command runs long",
        "was": ["A command an agent started runs long"],
        "description": "It has run for minutes and still uses CPU or disk.",
        "event": "session.long_command",
        "old": None,
        "new": None,
        "title": "{session}: a command has run long",
        "body": "{detail}.",
        "default_enabled": True,
        "priority": 3,
        "tags": ["hourglass"],
    },
    {
        # Zones: the guard DID its job — the agent tried to edit a red-zone
        # path, or (green mode) a path outside its green scope, and was
        # refused (`data.kind` says which; `detail` names it). Opt-in: a block is the system working, and a
        # denied agent usually re-plans on its own. The monitor already dedupes
        # to once per (session, zone) per work cycle, so turning it on is one
        # push per zone per turn, not one per attempt.
        "id": "red_zone_blocked",
        "label": "An off-limits edit is blocked",
        "was": ["An edit to an off-limits file is blocked"],
        "description": "An agent tried to change a file in a zone you protected.",
        "event": "session.red_zone_blocked",
        "old": None,
        "new": None,
        "title": "{session}: zone guard held",
        "body": "MindFlock {detail}.",
        "default_enabled": False,
        "priority": 3,
        "tags": ["no_entry"],
    },
    {
        # …and the case the guard could NOT stop: a red-zone file — or, in
        # green mode, a file outside the scope — really changed
        # (a shell write past the heuristic, a detect-only CLI, an edit made
        # before the zone existed is excluded — that is seeded, not announced).
        # Default-on: this is the "go look before it gets pushed" moment.
        #
        # The body claims nothing about pushing on its own: the push gate
        # reads COMMITTED changes only and a git-ignored file never leaves
        # the machine, so the monitor's `detail` ends with what THIS breach
        # does ("pushing is blocked until it is reverted" / "committing it
        # would block pushes, PRs and merges" / "git-ignored, so never
        # pushed; restore it by hand"); `data.blocks_push` says the same.
        "id": "red_zone_breached",
        "label": "An off-limits file was changed",
        "description": "Look at it before it's pushed.",
        "event": "session.red_zone_breached",
        "old": None,
        "new": None,
        "title": "{session}: zone breached",
        "body": "The agent {detail}.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["warning"],
    },
    {
        # The protection itself was interfered with (guard file, hook config,
        # zone store). Default-on and loud: whatever did it, a human should know.
        "id": "red_zone_tampered",
        "label": "Zone protection was tampered with",
        "description": "Something changed the files that enforce your zones.",
        "event": "session.red_zone_tampered",
        "old": None,
        "new": None,
        "title": "{session}: red-zone guard tampered",
        "body": "{detail}.",
        "default_enabled": True,
        "priority": 4,
        "tags": ["rotating_light"],
    },
    {
        # A computer asks to join "Your devices" and waits for someone to
        # approve it on THIS one. Default-on and loud: nothing happens until a
        # human answers, and the request expires in 10 minutes. The body is the
        # emitter's "<host> · code 123 456" — the code is how the user checks
        # it's the computer in front of them (core.fleet.open_request).
        "id": "device_join",
        "label": "A computer asks to join",
        "was": ["A computer asks to join your computers"],
        "description": "Approve it on this computer within 10 minutes.",
        "event": "device.join_requested",
        "old": None,
        "new": None,
        "title": "Computer wants to join",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["computer"],
    },
    {
        # A pairing code was used but the join didn't finish (or two computers
        # used one code): the devices' key may be with someone else. Loud and
        # on by default — Change key on Your devices is the answer
        # (core.devices_pair).
        "id": "device_pair_unfinished",
        "label": "A join started but didn't finish",
        "was": ["A pairing code was used but the join didn't finish"],
        "description": "If that wasn't you, change your computers' key.",
        "event": "device.pair_unfinished",
        "old": None,
        "new": None,
        "title": "Check your computers",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["warning"],
    },
    {
        # A flight parked on you (core.flight_driver emits it once per step
        # and round): a *you* step, open checklist items, a failure handed to
        # you. The flight waits until you press Done, so it rings by default.
        "id": "flight_needs_you",
        "label": "A route needs you",
        "description": "A route reached a stop only you can do, like approving the merge.",
        "event": "flight.needs_you",
        "old": None,
        "new": None,
        "title": "A route needs you",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["raising_hand"],
    },
    {
        # A timed todo came due (or its snooze ran out) — the Assistant's
        # todo list (addons/assistant.py), once per due time. You asked to be
        # reminded, so it rings by default.
        "id": "todo_due",
        "label": "A list item comes due",
        "was": ["A todo comes due"],
        "description": 'An item you gave a time to ("Tuesday at 9 AM") is due.',
        "event": "todo.due",
        "old": None,
        "new": None,
        "title": "Reminder",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["alarm_clock"],
    },
    {
        # An agent answered the question you asked about one of its to-dos
        # (addons/todo/ask.py). You asked and are waiting, so it rings by
        # default. ``detail``: who answered, the to-do, the answer's start.
        "id": "todo_answered",
        "label": "An agent answers your list question",
        "was": ["An agent answers your to-do question"],
        "description": "You asked about an item on Your list and its agent answered.",
        "event": "todo.answered",
        "old": None,
        "new": None,
        "title": "Your list: answered",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["speech_balloon"],
    },
    {
        # An agent you handed a to-do to ("Have an agent check", addons/todo/
        # check.py) reported: it checked it off, or it needs you. You asked
        # and are waiting, so it rings by default. ``detail``: who, the
        # verdict, the to-do, the report's start.
        "id": "todo_checked",
        "label": "An agent checks a list item",
        "was": ["An agent checks a to-do for you"],
        "description": "You had an agent check an item on Your list and it reported.",
        "event": "todo.checked",
        "old": None,
        "new": None,
        "title": "Your list: checked",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["white_check_mark"],
    },
    {
        # What a to-do waited on happened (addons/todo/waits.py) and its one
        # action changes something outside the code, so no agent starts
        # until you approve. Nothing moves without you, so it rings by
        # default. Generic words: the to-do and its action stay off the push
        # server; the card in Your list says exactly what Approve does.
        "id": "todo_approval_wanted",
        "label": "A list item waits for approval",
        "was": ["A to-do is ready for your approval"],
        "description": "What it waited for happened; its one action waits for you in Your list.",
        "event": "todo.approval_wanted",
        "old": None,
        "new": None,
        "title": "Approval wanted",
        "body": "An item on Your list waits for your approval",
        "default_enabled": True,
        "priority": 4,
        "tags": ["raised_hand"],
    },
    {
        # A top-level session's unshipped work is ready for you to check
        # (addons/todo/review.py: a check card opened or reopened). On by
        # default for a new install (SPEC §6.6, OD-21): finished work is what
        # a session is left running FOR. It was opt-in until 1.0, so anyone
        # who has saved a rule choice keeps what they had — see
        # ``was_opt_in`` in :func:`_rule_enabled` — and a home used before
        # 1.0 keeps it off even with no choice saved (``off_for_updaters``,
        # SPEC §14.3: unchanged for updaters).
        "id": "todo_review_ready",
        "label": "Work ready to check",
        "description": "A session finished work that hasn't shipped; it waits in Needs you → To check.",
        "event": "todo.review",
        "old": None,
        "new": "ready",
        "title": "To check",
        "body": "{detail}",
        "default_enabled": True,
        "was_opt_in": True,
        "off_for_updaters": True,
        "priority": 3,
        "tags": ["mag"],
    },
    {
        # A follow-up turned needs_you (addons/followup): a check came back
        # worked / didn't work / couldn't tell, stalled, or a "remind me"
        # check came due. You asked to be told, so it rings by default.
        # ``detail`` carries the follow-up's title and the verdict.
        "id": "followup_needs_you",
        "label": "A follow-up needs you",
        "description": "A check on something you made came back, or is due.",
        "event": "followup.needs_you",
        "old": None,
        "new": None,
        "title": "Follow-up",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["mag"],
    },
    {
        # A flight landed, halted or was cancelled — once per finish.
        "id": "flight_finished",
        "label": "A route finishes",
        "description": "A route finished, failed on a problem or was stopped.",
        "event": "flight.finished",
        "old": None,
        "new": None,
        # "Route finished", "Route finished; CI failed and was skipped" or
        # "Route stopped at Verify" (core.flights finish_title): a route
        # that stopped never rings finished.
        "title": "{title}",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 3,
        "tags": ["bird"],
    },
    {
        # Sessions stayed offline after a restart (core.held): their agents
        # died with the server and nothing restarts them by itself, so a crash
        # can't refill memory. ONE notice per boot (core.revive.announce_held,
        # after the quiet window) instead of an Offline alarm per session.
        "id": "sessions_held",
        "label": "Sessions stay closed after a crash",
        "was": ["Sessions stay offline after a crash"],
        "description": "After a restart, sessions whose agent died wait for you to press Start.",
        "event": "system.sessions_held",
        "old": None,
        "new": None,
        "title": "Sessions stayed closed",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 3,
        "tags": ["zzz"],
    },
    {
        # Memory read low, so the sleep sweep put the longest-idle agents to
        # sleep (core.sleep): ONE notice per pass naming them and why — they
        # wake on use, so nothing is lost, but the person should know where
        # their agents went.
        "id": "sessions_slept",
        "label": "Idle agents sleep to free memory",
        "was": ["Idle agents are put to sleep to free memory"],
        "description": "When memory is tight, the longest-idle agents sleep; using one wakes it.",
        "event": "system.sessions_slept",
        "old": None,
        "new": None,
        "title": "Agents put to sleep",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 3,
        "tags": ["zzz"],
    },
    {
        # One of MindFlock's own helpers (a shared MCP server) held far more
        # memory than its kind needs with nothing running, so MindFlock
        # restarted it (core.self_watch): said once, after the fact — the
        # next call brings it back, so nothing waits on the person.
        "id": "helper_restarted",
        "label": "A helper restarts to free memory",
        "was": ["A MindFlock helper is restarted to free memory"],
        "description": "A shared MCP server holding too much memory, with nothing running, restarted.",
        "event": "system.helper_restarted",
        "old": None,
        "new": None,
        "title": "Freed memory",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 2,
        "tags": ["broom"],
    },
    {
        # The worktree garbage collector (core.worktree_gc_driver, "Ask me"
        # mode) found leftover worktrees worth reclaiming that it can remove
        # without losing anything. Said once; the person decides in Settings.
        "id": "cleanup_available",
        "label": "Old copies can be cleaned up",
        "was": ["Leftover worktrees can be cleaned up"],
        "description": "Once, when merged and unused copies take enough disk to be worth removing.",
        "event": "system.cleanup_available",
        "old": None,
        "new": None,
        "title": "Disk space to reclaim",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 2,
        "tags": ["broom"],
    },
    {
        # A template's SCHEDULED run couldn't start (no folder any more, the
        # repo moved, no free name). It fired with nobody watching — at 21:00
        # or overnight — so without a push the failure waits on a card in the
        # Templates dialog until someone happens to look. Default-on: only a
        # user with a schedule can ever get one.
        "id": "template_run_failed",
        "label": "A scheduled run can't start",
        "was": ["A scheduled template run can't start"],
        "description": "A scheduled run was refused. Incoming › Scheduled says why.",
        "event": "template.run_failed",
        "old": None,
        "new": None,
        "title": "Scheduled run failed",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["warning"],
    },
    {
        # Something that started by itself — a schedule, a webhook, a watched
        # branch, the ticket pipeline — didn't succeed, or a schedule's time
        # passed with no run (core.unattended: once per run, with the reason
        # and the fix, across restarts and devices). Default-on: it is
        # exactly what a person running things unattended asked to be told.
        # It covers the route's "finished" and the template's "can't start"
        # notices for that run (their events carry ``covered_by``), so one
        # failure is one notification. Only the device the run belongs to
        # pushes the phone (``push`` false on a copy from another device).
        "id": "unattended_failed",
        "label": "An automatic run didn't succeed",
        "was": ["A scheduled or automatic run didn't succeed"],
        "description": "A scheduled, hook or pipeline run failed or never started: why, and the fix.",
        "event": "run.unattended_failed",
        "old": None,
        "new": None,
        "title": "{title}",
        "body": "{detail}",
        "default_enabled": True,
        "priority": 4,
        "tags": ["warning"],
    },
    {
        # A scheduled run skipped because the previous one hasn't finished.
        # Opt-in: a skip is the guard working (it stops a slow job stacking
        # sessions), and the card already says so.
        "id": "template_run_skipped",
        "label": "A scheduled run is skipped",
        "was": ["A scheduled template run is skipped"],
        "description": "Its previous run hadn't finished, so this one didn't start.",
        "event": "template.run_skipped",
        "old": None,
        "new": None,
        "title": "Scheduled run skipped",
        "body": "{detail}",
        "default_enabled": False,
        "priority": 3,
        "tags": ["hourglass"],
    },
]

#: The 8 groups Settings › Notifications shows the rules in (SPEC §9.3, "What
#: sends one"), in screen order, each with the ids of its rules. Every rule is
#: in exactly one group (tests/unit/test_notify_groups.py); a rule added later
#: must be placed here, or the screen would show it under an extra "Other".
#: The ids are stable: the group switch posts to /api/notify/groups/<id>.
NOTIFY_GROUPS: List[dict] = [
    {
        "id": "sessions",
        "label": "Sessions",
        "rules": (
            "needs_input",
            "session_idle",
            "session_offline",
            "run_needs_you",
            "run_finished",
            "run_task_shipped",
        ),
    },
    {
        "id": "routes",
        "label": "Routes",
        "rules": ("flight_needs_you", "flight_finished"),
    },
    {
        "id": "prs",
        "label": "Pull requests",
        "rules": ("pr_approved", "pr_changes_requested", "pr_closed"),
    },
    {
        "id": "needs",
        "label": "Needs you",
        "rules": (
            "todo_review_ready",
            "todo_approval_wanted",
            "todo_answered",
            "todo_checked",
            "todo_due",
            "followup_needs_you",
        ),
    },
    {
        "id": "verify",
        "label": "Verify",
        "rules": (
            "verify_plan_due",
            "verify_needs_you",
            "verify_run_failed",
            "verify_run_finished",
            "verify_run_gave_up",
            "verify_plan_ready",
            "verify_plan_failed",
        ),
    },
    {
        "id": "usage",
        "label": "Usage & money",
        "rules": ("usage_limit", "usage_restored", "budget_exceeded"),
    },
    {
        "id": "safety",
        "label": "Safety",
        "rules": (
            "red_zone_breached",
            "red_zone_tampered",
            "red_zone_blocked",
            "device_join",
            "device_pair_unfinished",
        ),
    },
    {
        "id": "computer",
        "label": "This computer",
        "rules": (
            "long_command",
            "precommit_failed",
            "precommit_running",
            "unattended_failed",
            "template_run_failed",
            "template_run_skipped",
            "sessions_held",
            "sessions_slept",
            "helper_restarted",
            "cleanup_available",
        ),
    },
]
_GROUP_IDS = frozenset(g["id"] for g in NOTIFY_GROUPS)
#: rule id -> its group id (a rule in no group has none; the test forbids it).
_GROUP_OF = {rid: g["id"] for g in NOTIFY_GROUPS for rid in g["rules"]}

#: The places a rule can send to, each with its own switch per rule:
#: ``computer`` (the desktop notification, the in-app toast and the tab badge
#: — what ``static/addons/notify.js`` and the toasts read as a rule's
#: ``enabled``), ``phone`` (the ntfy push this module sends) and ``app`` (the
#: MindFlock iPhone app's push, addons/notify_app.py, which maps each card
#: kind to the rule that governs it). The bell is not a channel here: it
#: lists everything.
#:
#: Storage keeps a 0.24 settings.json meaning exactly what it meant: a rule's
#: own on/off is still its id in ``muted_rules`` / ``enabled_rules`` and
#: governs every channel; on top of that, ``"<rule>@<channel>"`` in
#: ``muted_rules`` turns a rule that is on off for that one channel (the
#: delivery switches already keep their ids in that list). A 0.24 file has
#: no such entry, so every channel follows the rule as before; an older
#: MindFlock reading a newer file ignores the ids it does not know, and
#: sends to every channel it knows.
CHANNELS = ("computer", "phone", "app")


def _channel_key(rule_id: str, channel: str) -> str:
    return rule_id + "@" + channel


#: Rule fields the client never needs: opt-in/opt-out semantics (it gets the
#: resolved ``enabled``), the ntfy-only presentation hints, and a renamed
#: rule's old names (``was``: the settings registry's search aliases).
_INTERNAL_RULE_FIELDS = (
    "default_enabled",
    "was",
    "was_opt_in",
    "off_for_updaters",
    "priority",
    "tags",
    "ntfy",
)

#: At most one push per (session, RULE) per this many seconds — the key is the
#: rule id, not the event name, because three rules ride
#: ``session.activity_changed`` and an event-keyed window lets whichever fires
#: first swallow the others (a ``limit`` push eating a ``needs_input`` push,
#: both default-on). ``DEDUPE_MS`` in static/addons/notify.js keys the same way,
#: so both channels collapse a flapping transition identically.
#:
#: This is a FLAP collapser and nothing more. It is meaningless at turn cadence,
#: which is why "the agent has finished" is deduped by spending its evidence
#: instead — see ``server._note_turn_boundary``.
_DEDUPE_SECONDS = 5.0

#: ``needs_input`` is deduped on WHAT is asked, not on the rule: one push per
#: (session, dialog id) or (session, question ts) for this long. A second,
#: different dialog seconds after the first still pushes (the 5 s rule window
#: would have eaten it); the same dialog read again — a clarify flap, a
#: re-parse — does not. Without an identity (the screen could not be read)
#: the 5 s window applies as before.
_NEEDS_INPUT_MEMORY_S = 300.0


def _unreadable_response() -> JSONResponse:
    """409 for a save refused because settings.json exists but can't be read
    (saving would replace it with defaults — and settings sync would spread
    "everything deleted" to every device)."""
    return JSONResponse({"error": settings_store.UNREADABLE_HINT}, status_code=409)


def _rule_enabled(rule: dict, muted: set, opted_in: set) -> bool:
    """Whether ``rule`` is active given the muted (opt-out) and enabled (opt-in)
    id sets. Default-on rules fire unless muted; default-off rules fire only when
    explicitly opted in.

    ``was_opt_in`` marks a rule that USED to be default-off. Its new default
    applies only to someone who never saved a rule choice (both lists empty):
    for anyone else, absence from ``enabled_rules`` was their answer — "off" —
    and a new default must not flip it. Its toggle keeps both lists in step
    (see ``set_rule``).

    ``off_for_updaters`` marks a rule whose new default came WITH 1.0: on a
    MindFlock home used before 1.0 (:func:`_home_updated`) it stays off even
    when both lists are empty, because nothing saved was the 0.x person's
    "off" too (SPEC §14.3). The older ``was_opt_in`` flips shipped in 0.x, so
    their empty-lists reading is what 0.24 already did."""
    rid = rule["id"]
    if rule.get("default_enabled", True):
        if rid in muted:
            return False
        if rule.get("was_opt_in") and (muted or opted_in) and rid not in opted_in:
            return False
        if (
            rule.get("off_for_updaters")
            and rid not in opted_in
            and not (muted or opted_in)
            and _home_updated()
        ):
            return False
        return True
    return rid in opted_in


def rule_default_here(rule: dict) -> bool:
    """What ``rule`` reads with nothing saved on THIS home: its default, or
    off for an ``off_for_updaters`` rule on a home used before 1.0. What
    "changed from default" compares against (``settings_schema.is_changed``),
    so an updater is never told they changed a rule they never touched."""
    if not rule.get("default_enabled", True):
        return False
    return not (rule.get("off_for_updaters") and _home_updated())


#: :func:`_home_updated`'s answer per carry store path (decided once per home).
_UPDATED_HOME: Dict[str, bool] = {}


def _home_updated() -> bool:
    """Whether this MindFlock home was used before 1.0: the once-per-home
    reading ``core.carry`` records (``carry.json`` ``seed``: ``"before"`` for
    an update, ``"new"`` for a new install; unknown reads as an update, the
    side where nothing starts notifying by itself). Never raises."""
    try:
        from backend.web.core import carry as _carry

        key = str(_carry.store_path() or "")
        if key not in _UPDATED_HOME:
            _UPDATED_HOME[key] = _carry.seed() != "new"
        return _UPDATED_HOME[key]
    except Exception:  # noqa: BLE001
        return True


def _rule_on(rule: dict, channel: Optional[str], muted: set, opted_in: set) -> bool:
    """Whether ``rule`` sends to ``channel`` (one of :data:`CHANNELS`): on by
    its own switch and not turned off for that channel. ``None`` asks for
    the rule's own switch (on for at least one channel)."""
    if not _rule_enabled(rule, muted, opted_in):
        return False
    return channel is None or _channel_key(rule["id"], channel) not in muted


def _saved_lists() -> "tuple[set, set]":
    """``(muted_rules, enabled_rules)`` as sets; empty when settings can't be
    read (settings must never break dispatch or the config read)."""
    try:
        notifs = settings_store.load_settings().notifications
        return set(notifs.muted_rules), set(notifs.enabled_rules)
    except Exception:  # noqa: BLE001
        return set(), set()


def _enabled_rules(channel: Optional[str] = None) -> List[dict]:
    """The raw rules currently switched on for ``channel`` (``None``: on for
    any), internal fields intact — the server-side dispatch view, not the
    client payload."""
    muted, opted_in = _saved_lists()
    return [r for r in NOTIFY_RULES if _rule_on(r, channel, muted, opted_in)]


def rule_enabled(rule_id: str, channel: Optional[str] = None) -> bool:
    """Whether one rule is switched on — for a sender outside this module that
    owns a rule's push (``ntfy: False``) and must still honour its switch:
    pass ``channel="phone"`` for a phone push. ``None``: on for any channel."""
    return any(r["id"] == rule_id for r in _enabled_rules(channel))


def _rules_with_state() -> List[dict]:
    """NOTIFY_RULES each tagged with its current state from settings:
    ``enabled`` (This computer: what the desktop notification, the toasts and
    the tab badge read, as they always have), ``phone`` (the push), ``app``
    (the iPhone app's push), its
    ``group`` (:data:`NOTIFY_GROUPS`) and ``default_on`` (what a new install
    starts with, shown on the screen).

    Internal fields (:data:`_INTERNAL_RULE_FIELDS`) are NOT exposed to the
    client.
    """
    muted, opted_in = _saved_lists()
    return [
        {
            **{k: v for k, v in rule.items() if k not in _INTERNAL_RULE_FIELDS},
            "enabled": _rule_on(rule, "computer", muted, opted_in),
            "phone": _rule_on(rule, "phone", muted, opted_in),
            "app": _rule_on(rule, "app", muted, opted_in),
            "group": _GROUP_OF.get(rule["id"], ""),
            "default_on": bool(rule.get("default_enabled", True)),
        }
        for rule in NOTIFY_RULES
    ]


def _groups_view() -> List[dict]:
    """The groups for the screen: ``[{id, label}]`` in screen order."""
    return [{"id": g["id"], "label": g["label"]} for g in NOTIFY_GROUPS]


def _write_rule_states(
    muted: List[str], opted_in: List[str], want: dict
) -> "tuple[List[str], List[str]]":
    """The ``(muted_rules, enabled_rules)`` that give each rule in ``want``
    (``{rule_id: {channel: bool}}``; a channel left out keeps its state) its
    new states, and every other rule exactly the effect it had.

    A rule's own switch is on while any channel is; ``"<id>@<channel>"``
    marks the channel that is off. Default-on rules persist as an opt-out
    (``muted_rules``), default-off rules as an opt-in (``enabled_rules``),
    and a once-opt-in rule (``was_opt_in``) records "on" as an opt-in too.
    That last one is also why every once-opt-in rule that is on gets its
    opt-in written here: its new default holds only while nothing at all is
    saved, so the first saved choice (this one) would otherwise turn it off.
    """
    m0, o0 = set(muted), set(opted_in)
    before = {
        r["id"]: {ch: _rule_on(r, ch, m0, o0) for ch in CHANNELS} for r in NOTIFY_RULES
    }
    muted, opted_in = list(muted), list(opted_in)
    for rule in NOTIFY_RULES:
        rid = rule["id"]
        states = {**before[rid], **(want.get(rid) or {})}
        if rid not in want and not (rule.get("was_opt_in") and any(states.values())):
            continue
        on = any(states.values())
        if rule.get("default_enabled", True):
            muted = [m for m in muted if m != rid]
            if not on:
                muted.append(rid)
            if rule.get("was_opt_in"):
                opted_in = [e for e in opted_in if e != rid]
                if on:
                    opted_in.append(rid)
        else:
            opted_in = [e for e in opted_in if e != rid]
            if on:
                opted_in.append(rid)
        for ch in CHANNELS:
            key = _channel_key(rid, ch)
            muted = [m for m in muted if m != key]
            if on and not states[ch]:
                muted.append(key)
    return muted, opted_in


def _save_rule_states(want: dict) -> Optional[JSONResponse]:
    """Save :func:`_write_rule_states`' lists; a refusal response, or None."""
    notifs = settings_store.load_settings().notifications
    muted, opted_in = _write_rule_states(
        list(notifs.muted_rules), list(notifs.enabled_rules), want
    )
    try:
        settings_store.update_settings(
            notifications={"muted_rules": muted, "enabled_rules": opted_in}
        )
    except settings_store.SettingsUnreadable:
        return _unreadable_response()
    return None


def _channel_arg(payload: dict) -> "tuple[Optional[str], Optional[str]]":
    """``(channel, error)`` from a save's ``channel`` (absent/empty: all)."""
    ch = (payload or {}).get("channel")
    if ch in (None, ""):
        return None, None
    if ch not in CHANNELS:
        return None, "channel is one of: " + ", ".join(CHANNELS)
    return str(ch), None


def _matches(rule: dict, envelope: dict) -> bool:
    """Whether ``envelope`` satisfies ``rule`` (``None`` constraint = any value)
    — its own ``event``/``old``/``new``, or any shape in its ``also`` list
    (each ``{event, old, new}``, same semantics).

    The server-side twin of ``ruleMatches`` in static/addons/notify.js — keep the
    two in step, they decide the same thing for their own channel.
    """
    for shape in [rule] + [a for a in rule.get("also") or () if isinstance(a, dict)]:
        if shape.get("event") != envelope.get("event"):
            continue
        if shape.get("old") is not None and shape["old"] != envelope.get("old"):
            continue
        if shape.get("new") is not None and shape["new"] != envelope.get("new"):
            continue
        return True
    return False


def _own_push(rule: dict, data: dict) -> bool:
    """Whether ``rule`` pushes this event: not when another rule covers it
    (``covered_by``: a failed unattended run is told by
    ``unattended_failed``, not again as "a route finished"), and not a copy
    of another device's item (``push`` false: that device pushes)."""
    cover = str(data.get("covered_by") or "")
    if cover and cover != rule.get("id"):
        # This function judges the phone push: a covering rule that is off
        # for the phone tells it nothing, so the covered rule still does.
        known = any(r["id"] == cover for r in NOTIFY_RULES)
        if not known or rule_enabled(cover, "phone"):
            return False
    if rule.get("id") == "unattended_failed" and (
        data.get("push") is False or data.get("quiet")
    ):
        return False
    return True


def _session_branch(title: str) -> str:
    """The session's branch, off the ``/api/instances`` snapshot the bus keeps.

    Only naming needs it, so an empty answer is not a failure: a session the
    poll has not seen yet (or one on a device this node only proxies) simply
    gets named by its title, which is what happened before this looked at all.
    """
    try:
        for inst in _events.sessions_snapshot():
            if isinstance(inst, dict) and inst.get("title") == title:
                return str(inst.get("branch") or "")
    except Exception:  # noqa: BLE001 — naming must never break a push
        pass
    return ""


def _fill(template: str, envelope: dict) -> str:
    """``{session}`` → the session's DISPLAY name (the JS ``fill``'s twin).

    The envelope carries the raw title; the user reads the name in the rail. Two
    things stand between them and both belong here, or the push describes a
    session that does not appear to exist:

    * **The rename**, which the SPA syncs into ``core.aliases``.
    * **The pipeline label** for the sessions nobody renamed. A ticket session is
      titled by its provider slug — "shortcut-21431" — and the sidebar shows
      "(tix) sitecheck-social-stop-producing/shortcut-21431", built from the
      branch. Naming the push by the slug alone made the reader match a
      notification against a rail that agrees with it nowhere.

    The raw title remains the last resort, which is also the right answer for a
    hand-made session: that IS its name.

    ``{title}`` → ``data.title``, a headline its emitter wrote (an
    unattended run's "Scheduled run of “Weekly post” didn't succeed").

    ``{detail}`` → ``data.detail``, the human sentence an emitter wrote for
    exactly this purpose (the red-zone events: "blocked 3 edits to
    config.toml"); empty when the event carries none."""
    title = str(envelope.get("session") or "")
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    out = str(template or "")
    if "{session}" in out:
        out = out.replace(
            "{session}",
            _aliases.display_name(title, _session_branch(title)) or "session",
        )
    out = out.replace("{title}", str(data.get("title") or ""))
    return out.replace("{detail}", str(data.get("detail") or ""))


# --------------------------------------------------------------------------- #
# Pocket mode: the agent's words in the push, and one-tap dialog buttons
# --------------------------------------------------------------------------- #
#: The two pushes that carry the agent's own words when
#: ``notifications.ntfy_agent_words`` is on, and whose click URL is the phone
#: page's VOICE deep link (``/m?s=<title>&voice=1``): a finished turn (its
#: spoken ``Say:`` line rides in the event) and a dialog (its question is read
#: off the screen at fire time). While the phone is locked nothing on the web
#: can speak, so the push body itself is what iOS Announce Notifications (or
#: any read-aloud app) says through the earbuds.
_SPOKEN_RULES = frozenset({"session_idle", "needs_input"})

#: Ceiling on a dialog push's body: the question plus the command it asks
#: about. ntfy truncates the iOS push itself at 100 characters and its app
#: restores the full text, so long is fine; unbounded is not.
MAX_DIALOG_BODY = 300

#: ntfy shows at most this many buttons.
MAX_ACTIONS = 3


def _agent_words_on() -> bool:
    """``notifications.ntfy_agent_words`` — off keeps every body generic
    (the words would travel through the ntfy server)."""
    try:
        return bool(settings_store.load_settings().notifications.ntfy_agent_words)
    except Exception:  # noqa: BLE001 — an unreadable store says nothing
        return False


def _prose_questions_on() -> bool:
    """``notifications.prose_questions`` (default off)."""
    try:
        return bool(settings_store.load_settings().notifications.prose_questions)
    except Exception:  # noqa: BLE001
        return False


def _ask_popup_on() -> bool:
    """``notifications.ask_popup`` (default on; an unreadable store says on)."""
    try:
        return bool(settings_store.load_settings().notifications.ask_popup)
    except Exception:  # noqa: BLE001
        return True


def _read_dialog(title: str) -> Optional[dict]:
    """The dialog on ``title``'s visible screen, as ``GET /dialog`` serves it
    (``{id, parsed, question, command, options: [{key, label, kind}]}``) —
    only when its provider PARSED one; ``None`` for no session, no live
    pane, a capture failure, or an unparsed screen. Never raises: this runs
    inside the event dispatch, where a push is never worth an exception."""
    return _screen_dialog(title, parsed_only=True)


def _read_unparsed_dialog(title: str) -> Optional[dict]:
    """:func:`_read_dialog` for a screen its provider could NOT parse: the
    ``/dialog`` body with its best-effort question line (no options), so a
    dialog push still says what is asked. None as :func:`_read_dialog`."""
    return _screen_dialog(title, parsed_only=False)


def _screen_dialog(title: str, parsed_only: bool) -> Optional[dict]:
    try:
        from backend.web import server as _server  # lazy: the addon loads first

        inst = _server.ENGINE.instances.get(title)
        if inst is None:
            return None
        name = _server._live_session_name(_server.tmux.to_mindflock_tmux_name(title))
        if name is None:
            return None
        body, err = _agent_io.current_dialog(name, getattr(inst, "Program", "") or "")
        if err is not None or not isinstance(body, dict):
            return None
        if parsed_only and not body.get("parsed"):
            return None
        return body
    except Exception:  # noqa: BLE001
        return None


def dialog_body(dialog: Optional[dict]) -> str:
    """The spoken body of a dialog push: the parsed question, then `` — `` and
    the command it asks about when there is one, capped at
    :data:`MAX_DIALOG_BODY`. ``""`` when there is nothing to say."""
    if not isinstance(dialog, dict):
        return ""
    if isinstance(dialog.get("plan"), dict):
        # A plan waiting for a go: what it wants, as its card says it.
        text = " ".join(_plan_card.headline(dialog["plan"]).split())
        if len(text) > MAX_DIALOG_BODY:
            text = text[: MAX_DIALOG_BODY - 1].rstrip() + "…"
        return text
    question = " ".join(str(dialog.get("question") or "").split())
    command = " ".join(str(dialog.get("command") or "").split())
    if not question:
        return ""
    text = question + (" — " + command if command else "")
    if len(text) > MAX_DIALOG_BODY:
        text = text[: MAX_DIALOG_BODY - 1].rstrip() + "…"
    return text


def push_body(rule: dict, envelope: dict, dialog: Optional[dict]) -> "tuple[str, bool]":
    """``(body, spoken)`` for one push. ``spoken`` means the body IS the
    agent's words — a finished turn's ``data.say``, a dialog's question — so
    the caller leaves the click URL out of the text (a read-aloud app would
    spell it out letter by letter). Anything else gets the rule's own
    template, exactly as before."""
    generic = _fill(rule.get("body", ""), envelope)
    if rule.get("id") == "unattended_failed":
        # Always our own fixed words (whatever "include what the agent said"
        # says): these fire with nobody watching, so nothing an agent or a
        # command printed rides a third-party push server; the full reason
        # is one tap away in the app.
        data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
        return (
            str(data.get("plain") or "It didn't succeed. Open MindFlock to see why"),
            False,
        )
    if rule.get("id") not in _SPOKEN_RULES or not _agent_words_on():
        return generic, False
    data = envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
    if rule["id"] == "session_idle":
        say = " ".join(str(data.get("say") or "").split())
        return (say, True) if say else (generic, False)
    if envelope.get("event") == "session.question":
        # A question asked in prose: its words ARE the body.
        text = " ".join(str(data.get("text") or "").split())
        if len(text) > MAX_DIALOG_BODY:
            text = text[: MAX_DIALOG_BODY - 1].rstrip() + "…"
        return (text, True) if text else (generic, False)
    text = dialog_body(dialog)
    return (text, True) if text else (generic, False)


def one_tap_allowed(cfg) -> bool:
    """Whether a dialog push may carry Yes/No buttons at all. They are a
    permission channel, so the owner's "approve dialogs by voice" setting
    governs them too (off = the push still says what is asked, Open is the
    only button), and they never ride the public ntfy.sh: a URL that approves
    a permission prompt is not something a public server should store, even
    single-use and ten minutes long. Never raises (fails closed)."""
    try:
        if cfg is not None and getattr(cfg, "is_public_server", False):
            return False
        return bool(settings_store.load_settings().voice.approve_dialogs)
    except Exception:  # noqa: BLE001 — unreadable settings = no buttons
        return False


def dialog_actions(
    base: str, click: str, title: str, dialog: Optional[dict], note: str = ""
) -> List[dict]:
    """The buttons of a dialog push, ntfy's action shape, at most
    :data:`MAX_ACTIONS`: **Yes** as an ``http`` POST to
    ``<base>/api/notify/act/<token>``; **No…** (when the dialog offers a No)
    as a ``view`` of ``note`` — the phone page on the session with its note
    sheet open (``&no=1``, :func:`mobile_announce.click_for`): a No sends the
    agent back to work, so it always says why (SPEC §6.3), and a lock-screen
    tap cannot; then **Open** as a ``view`` of the click URL. ``[]`` unless
    the dialog parsed with a ``yes`` option — a free-text question has no
    one-tap answer.

    Each button is a single-use token bound to this dialog's id and key
    (:mod:`backend.web.core.voice_actions`) — nothing standing travels to the
    ntfy server or sits on a lock screen, and ``always`` is never offered: a
    standing permission must not be one tap away. No ``base`` (no tailnet,
    or the shared link — see ``mobile_announce.act_base``) means no http
    buttons at all; Open alone still helps."""
    if not isinstance(dialog, dict) or not dialog.get("parsed"):
        return []
    options = [o for o in (dialog.get("options") or []) if isinstance(o, dict)]
    yes = next((o for o in options if o.get("kind") == "yes"), None)
    no = next((o for o in options if o.get("kind") == "no"), None)
    yes_label, no_label = "Yes", "No…"
    plan = dialog.get("plan")
    if isinstance(plan, dict):
        # A plan: its careful way to start, named (core.plan_card); a plan
        # that offers only standing ways to start gets no Yes here at all.
        items = _plan_card.choices(options)
        first = _plan_card.default_choice(items)
        keep = next((c for c in items if c["role"] == "keep"), None)
        yes = next((o for o in options if first and o.get("key") == first["key"]), None)
        no = next((o for o in options if keep and o.get("key") == keep["key"]), None)
        yes_label = _plan_card.button_words(first)[0] if first else ""
        no_label = "Keep planning…"
    if yes is None:
        return []
    actions: List[dict] = []
    dialog_id = str(dialog.get("id") or "")
    key = str(yes.get("key") or "")
    if base and dialog_id and key in _agent_io.ANSWER_KEYS:
        token = voice_actions.issue(title, dialog_id, key)
        url, _ = ntfy.strip_token_param("%s/api/notify/act/%s" % (base, token))
        actions.append(
            {
                "action": "http",
                "label": yes_label,
                "url": url,
                "method": "POST",
                "clear": True,
            }
        )
    if no is not None and note:
        url, _ = ntfy.strip_token_param(note)
        actions.append({"action": "view", "label": no_label, "url": url})
    if click:
        url, _ = ntfy.strip_token_param(click)
        actions.append({"action": "view", "label": "Open", "url": url})
    return actions[:MAX_ACTIONS]


# --------------------------------------------------------------------------- #
# Quiet when you are looking: presence, delivery switches, slots, retraction
# --------------------------------------------------------------------------- #
# The phone push (ntfy) is for when you are NOT at the screen. Three checks at
# the emitter, each erring toward notifying:
#
# * **Viewing** — no push about a session someone has in front of them right
#   now on any device: an app window that is visible and focused, on that
#   session, with input in the last :data:`ACTIVE_IDLE_S`. The app reports it
#   (``POST /api/notify/presence``, a few seconds after every change and
#   every :data:`PRESENCE_EVERY_S`); a report older than
#   :data:`PRESENCE_FRESH_S` counts for nothing. No report = not looking =
#   notify.
# * **Away** — a phone push only while no DESKTOP is active (a visible,
#   focused app window with input in the last :data:`ACTIVE_IDLE_S`); the
#   desktop says it itself (its toast, its own OS notification). A question
#   (``needs_input``) is never dropped for this: it waits
#   (:data:`DEFER_MAX_S` at most) and is pushed the moment the desktop goes
#   idle or away, unless it was answered meanwhile.
# * **One slot per session per burst** — pushes about one session within
#   :data:`BURST_S` of each other share one ntfy ``sequence_id``: the newest
#   replaces the older in the phone's drawer instead of stacking.
#
# And **retraction**: when a session's ask is answered anywhere (its activity
# leaves ``clarify``, or it is working again after a question), the question's
# notification is cleared on the phone (ntfy ``PUT /<topic>/<id>/clear``).
#
# The first two are switches (:data:`DELIVERY_POLICIES`, Settings →
# Notifications), on by default, saved with the rule switches
# (``muted_rules``). Presence is in memory: a restart knows nobody is
# looking, so it notifies.

#: A presence report counts for this long after it arrives.
PRESENCE_FRESH_S = 45.0
#: How often the app re-reports while nothing changes (the app's constant —
#: frontend lib/presence.ts — must stay under PRESENCE_FRESH_S).
PRESENCE_EVERY_S = 20.0
#: Input this recent makes a focused window ACTIVE (else: idle, away).
ACTIVE_IDLE_S = 180.0
#: Pushes about one session this close together share one ntfy slot.
BURST_S = 600.0
#: How long a question held back by an active desktop waits for it to go idle.
DEFER_MAX_S = 3600.0
#: How often held-back questions are looked at again.
DEFER_CHECK_S = 15.0
_MAX_CLIENTS = 64

#: The phone push's two delivery switches (Settings › Notifications › More
#: options). Words follow the row grammar: a label of at most 6 words, one
#: line of help under 80 characters (docs/web-ui.md has the full rule).
DELIVERY_POLICIES: List[dict] = [
    {
        "id": "quiet_while_viewing",
        "label": "Quiet while you're looking",
        "description": "No push about a session open in front of you, on any device",
        "default_enabled": True,
    },
    {
        "id": "push_only_when_away",
        "label": "Phone only when away",
        "description": "While you use the desktop app, it tells you there; idle, the phone",
        "default_enabled": True,
    },
]
_POLICY_IDS = frozenset(p["id"] for p in DELIVERY_POLICIES)

_PRESENCE_LOCK = threading.Lock()
#: client id -> {"kind", "visible", "focused", "session", "idle_s", "at"}
_PRESENCE: dict = {}


def note_presence(payload: dict, now: Optional[float] = None) -> Optional[str]:
    """Store one app window's presence report → an error string, or None.
    ``{"client": str, "kind": "desktop"|"browser"|"phone", "visible",
    "focused", "session": str|null, "idle_s": seconds since its last
    input}``; ``"gone": true`` forgets the client (a window closing)."""
    if not isinstance(payload, dict):
        return "body must be an object"
    client = str(payload.get("client") or "").strip()[:64]
    if not client:
        return "client is required"
    now = time.time() if now is None else float(now)
    with _PRESENCE_LOCK:
        if payload.get("gone"):
            _PRESENCE.pop(client, None)
            return None
        try:
            idle = max(0.0, float(payload.get("idle_s") or 0.0))
        except (TypeError, ValueError):
            idle = ACTIVE_IDLE_S * 10
        kind = str(payload.get("kind") or "browser")
        _PRESENCE[client] = {
            "kind": kind if kind in ("desktop", "browser", "phone") else "browser",
            "visible": bool(payload.get("visible")),
            "focused": bool(payload.get("focused")),
            "session": str(payload.get("session") or "")[:200],
            "idle_s": idle,
            "at": now,
        }
        for k in [k for k, v in _PRESENCE.items() if now - v["at"] > PRESENCE_FRESH_S]:
            del _PRESENCE[k]
        while len(_PRESENCE) > _MAX_CLIENTS:
            del _PRESENCE[min(_PRESENCE, key=lambda k: _PRESENCE[k]["at"])]
    return None


def _active(rec: dict, now: float) -> bool:
    """A fresh report of a visible, focused window with recent input."""
    age = now - float(rec.get("at") or 0.0)
    if age > PRESENCE_FRESH_S:
        return False
    if not (rec.get("visible") and rec.get("focused")):
        return False
    return float(rec.get("idle_s") or 0.0) + age <= ACTIVE_IDLE_S


def viewing(session: str, now: Optional[float] = None) -> bool:
    """Whether someone has ``session`` in front of them right now, on any
    device (see the block comment). False when unsure."""
    if not session:
        return False
    now = time.time() if now is None else float(now)
    with _PRESENCE_LOCK:
        return any(
            r.get("session") == session and _active(r, now) for r in _PRESENCE.values()
        )


def desktop_active(now: Optional[float] = None) -> bool:
    """Whether a desktop app window (or a desktop browser tab) is in use right
    now. False when unsure."""
    now = time.time() if now is None else float(now)
    with _PRESENCE_LOCK:
        return any(
            r.get("kind") != "phone" and _active(r, now) for r in _PRESENCE.values()
        )


def presence_view(now: Optional[float] = None) -> dict:
    """``{"desktop_active", "viewing": [titles]}`` — what the push checks see."""
    now = time.time() if now is None else float(now)
    with _PRESENCE_LOCK:
        recs = list(_PRESENCE.values())
    return {
        "desktop_active": any(
            r.get("kind") != "phone" and _active(r, now) for r in recs
        ),
        "viewing": sorted(
            {r["session"] for r in recs if r.get("session") and _active(r, now)}
        ),
    }


def policy_enabled(policy_id: str) -> bool:
    """Whether a delivery switch is on (saved like a rule: a default-on
    switch is off only while its id is in ``muted_rules``). Never raises."""
    rule = next((p for p in DELIVERY_POLICIES if p["id"] == policy_id), None)
    if rule is None:
        return False
    try:
        notifs = settings_store.load_settings().notifications
        return _rule_enabled(rule, set(notifs.muted_rules), set(notifs.enabled_rules))
    except Exception:  # noqa: BLE001 — unreadable settings: the default
        return bool(rule.get("default_enabled", True))


def _policies_with_state() -> List[dict]:
    return [
        {
            **{k: v for k, v in p.items() if k != "default_enabled"},
            "enabled": policy_enabled(p["id"]),
        }
        for p in DELIVERY_POLICIES
    ]


def _session_hash(session: str) -> str:
    import hashlib

    return hashlib.sha1(session.encode("utf-8", "replace")).hexdigest()[:12]


#: The ``needs_input`` events that ASK (their answer retracts the push).
def _answered(envelope: dict) -> bool:
    """Whether ``envelope`` says a session's ask was answered: its activity
    left ``clarify`` for anything but offline, or it is working again."""
    if envelope.get("event") != "session.activity_changed":
        return False
    old, new = envelope.get("old"), envelope.get("new")
    if new == "working":
        return True
    return old == "clarify" and new not in ("clarify", "offline", None)


def _same_server(a: str, b: str) -> bool:
    """Whether two ntfy server URLs (already normalized) are the same server
    exactly: scheme, host, port, user and password, and path. Netloc alone
    is not enough: ``https://host/other-topic`` would publish to that topic,
    and ``http://host`` would send the token in the clear."""
    import urllib.parse

    try:
        x, y = urllib.parse.urlsplit(a), urllib.parse.urlsplit(b)
        return (
            x.scheme.lower(),
            (x.hostname or "").lower(),
            x.port,
            x.username,
            x.password,
            x.path.rstrip("/"),
        ) == (
            y.scheme.lower(),
            (y.hostname or "").lower(),
            y.port,
            y.username,
            y.password,
            y.path.rstrip("/"),
        )
    except ValueError:  # a port that isn't a number
        return False


class NotifyAddon(Addon):
    id = "notify"
    label = "Notifications"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()
        self._unsubscribe = None
        # (session, event) -> monotonic ts of the last push, for _DEDUPE_SECONDS.
        self._last_push: dict = {}
        # (session, dialog id | "q:<ts>") -> monotonic ts of its needs_input
        # push, for _NEEDS_INPUT_MEMORY_S.
        self._asked: dict = {}
        self._push_lock = threading.Lock()
        # session -> {"seq", "at", "ask"}: its ntfy slot for this burst, and
        # whether the push in it is a question (retracted when answered).
        self._slots: dict = {}
        # session -> {"at", "publish": kwargs}: a question held back while the
        # desktop is active (pushed when it goes idle, dropped when answered).
        self._deferred: dict = {}
        self._defer_timer: Optional[threading.Timer] = None

    # --- ntfy channel (server-side dispatch) ------------------------------- #
    async def on_startup(self, ctx: AppContext) -> None:
        """Subscribe the ntfy channel to the event bus.

        Always subscribed, cheaply: the callback's first act is to check whether
        ntfy is configured at all, so an unconfigured install pays one settings
        read per event. Subscribing unconditionally means turning ntfy on in
        Settings takes effect immediately instead of on the next restart.
        """
        try:
            ntfy.set_loop(asyncio.get_running_loop())
        except RuntimeError:  # no loop: publish_soon falls back to a thread
            pass
        if self._unsubscribe is None and ctx is not None:
            self._unsubscribe = ctx.subscribe("*", self._on_event)

    async def on_shutdown(self, ctx: AppContext) -> None:
        if self._unsubscribe is not None:
            try:
                self._unsubscribe()
            finally:
                self._unsubscribe = None

    def _on_event(self, envelope: dict) -> None:
        """Push a matching event to ntfy. Runs on the emitting thread — so it
        stays tiny and hands the HTTP call off to the loop.

        Unlike the browser channel there is no replay to guard against (the bus
        replays only to reconnecting websockets) and no first-poll burst after a
        restart (``server._emit_state_changes`` seeds on first sighting without
        emitting), so a restart doesn't re-push old news.
        """
        try:
            cfg = ntfy.load()
            if not cfg.active:
                return
            data = envelope.get("data") or {}
            if _answered(envelope):
                self._retract(cfg, str(envelope.get("session") or ""))
            if envelope.get("event") == "device.join_requested" and data.get("via"):
                # A copy of a request waiting on another member (shown here
                # so it can be approved here): that member already pushed it.
                return
            for rule in _enabled_rules("phone"):
                # ``ntfy: False``: another sender owns this moment's phone push
                # (see the rule), so the generic dispatch stays out of it.
                if rule.get("ntfy") is False or not _matches(rule, envelope):
                    continue
                if not _own_push(rule, data):
                    continue
                session = str(envelope.get("session") or "")
                if (
                    rule["id"] == "session_idle"
                    and data.get("question")
                    and rule_enabled("needs_input", "phone")
                ):
                    # The turn ended on a question: needs_input pushes it
                    # (session.question) — one push, not "has finished" too.
                    continue
                # A dialog push reads the dialog off the screen now (the same
                # parse GET /dialog serves): its question is the body, its
                # yes/no options become one-tap buttons. The emitter already
                # captured this screen to decide "clarify"; one more capture
                # per push is what the route costs too. Unparsed, its
                # best-effort question line is still the body.
                dialog = None
                if (
                    rule["id"] == "needs_input"
                    and envelope.get("event") != "session.question"
                ):
                    dialog = _read_dialog(session) or _read_unparsed_dialog(session)
                key = (session, str(rule["id"]))
                if rule["id"] == "unattended_failed":
                    # One push per RUN: items with no session (a missed
                    # schedule, a refused start, a ticket) raised in one
                    # pass all share session "", so the rule's 5 s window
                    # would have kept all but the first off the phone.
                    key = ("unattended:" + str(data.get("key") or ""), str(rule["id"]))
                asked = self._asked_key(session, rule, envelope, dialog)
                now = time.monotonic()
                with self._push_lock:
                    if asked is not None:
                        for k, at in list(self._asked.items()):
                            if now - at >= _NEEDS_INPUT_MEMORY_S:
                                del self._asked[k]
                        if asked in self._asked:
                            continue
                        self._asked[asked] = now
                    elif now - self._last_push.get(key, 0.0) < _DEDUPE_SECONDS:
                        continue
                    self._last_push[key] = now
                # Tap the notification -> the mobile view, already on the
                # session it is about (the voice deep link for the two pushes
                # that carry words). Cached, never probed here: this runs on
                # the emitting thread. Empty when there's no tailnet — and then
                # publish() falls back to the user's own configured click URL.
                # (Two call shapes on purpose: every other push keeps the
                # one-argument call it always made.)
                click = (
                    mobile_announce.click_for(session, voice=True)
                    if rule["id"] in _SPOKEN_RULES
                    else mobile_announce.click_for(session)
                )
                if click and rule["id"] == "device_join" and data.get("id"):
                    # Straight to the phone's Approve card for this request.
                    click += "#approve=" + str(data["id"])
                message, spoken = push_body(rule, envelope, dialog)
                tap = dialog is not None and one_tap_allowed(cfg)
                actions = (
                    dialog_actions(
                        mobile_announce.act_base() if tap else "",
                        click,
                        session,
                        dialog,
                        mobile_announce.click_for(session, note=True) if tap else "",
                    )
                    if dialog is not None
                    else []
                )
                if click and not spoken:
                    # Also in the text: a notification you have to go find the
                    # server for is a notification that made you get up. The
                    # click action covers most clients; the line covers the rest
                    # (and a phone that shows the push without acting on it).
                    # Not under the agent's words: that body is read aloud, and
                    # the click action (plus Open) carries the URL anyway.
                    message += "\n" + click
                publish = dict(
                    title=_fill(rule.get("title", ""), envelope),
                    message=message,
                    priority=rule.get("priority"),
                    tags=rule.get("tags"),
                    click=click or None,
                    actions=actions or None,
                )
                self._deliver(cfg, session, rule, publish)
        except Exception as err:  # noqa: BLE001 — a push never breaks an emit
            ntfy.log_error(
                "ntfy dispatch for %s failed: %s", envelope.get("event"), err
            )

    @staticmethod
    def _asked_key(session: str, rule: dict, envelope: dict, dialog) -> Optional[tuple]:
        """The identity a ``needs_input`` push is deduped on —
        ``(session, dialog id)`` or ``(session, "q:<ts>")`` — or None (any
        other rule, or a dialog that could not be read)."""
        if rule.get("id") != "needs_input":
            return None
        if envelope.get("event") == "session.question":
            data = (
                envelope.get("data") if isinstance(envelope.get("data"), dict) else {}
            )
            try:
                return (session, "q:%.3f" % float(data.get("ts") or 0.0))
            except (TypeError, ValueError):
                return None
        if isinstance(dialog, dict) and dialog.get("id"):
            return (session, str(dialog["id"]))
        return None

    # --- quiet when you are looking (see the block above the class) -------- #
    def _deliver(self, cfg, session: str, rule: dict, publish: dict) -> str:
        """Push now, hold back, or stay quiet → ``"pushed"`` / ``"deferred"``
        / ``"viewing"`` / ``"desktop"``. Only a session's own push is gated:
        a push about no session (a device asking to join) always goes."""
        ask = rule.get("id") == "needs_input"
        now = time.time()
        if session and policy_enabled("quiet_while_viewing") and viewing(session, now):
            return "viewing"
        if session and policy_enabled("push_only_when_away") and desktop_active(now):
            if not ask:
                return "desktop"
            with self._push_lock:
                self._deferred[session] = {"at": now, "publish": publish}
            self._arm_defer()
            return "deferred"
        self._publish(cfg, session, publish, ask, now)
        return "pushed"

    def _publish(self, cfg, session: str, publish: dict, ask: bool, now: float) -> None:
        """Publish into ``session``'s slot for this burst (a new slot after
        :data:`BURST_S` of quiet)."""
        seq = None
        if session:
            with self._push_lock:
                slot = self._slots.get(session)
                if slot is None or now - slot["at"] > BURST_S:
                    slot = {
                        "seq": "mf-%s-%d" % (_session_hash(session), int(now)),
                        "at": now,
                        "ask": False,
                    }
                    self._slots[session] = slot
                slot["at"] = now
                slot["ask"] = ask
                seq = slot["seq"]
                for k in [
                    k for k, v in self._slots.items() if now - v["at"] > BURST_S * 6
                ]:
                    del self._slots[k]
        ntfy.publish_soon(cfg, sequence_id=seq, **publish)

    def _retract(self, cfg, session: str) -> bool:
        """``session``'s ask was answered: drop its held-back question, and
        clear its question push from the phone. True when a clear was sent."""
        if not session:
            return False
        with self._push_lock:
            self._deferred.pop(session, None)
            slot = self._slots.get(session)
            if slot is None or not slot.get("ask"):
                return False
            slot["ask"] = False
            seq = slot["seq"]
        ntfy.clear_soon(cfg, seq)
        return True

    def _arm_defer(self) -> None:
        with self._push_lock:
            if self._defer_timer is not None:
                return
            t = threading.Timer(DEFER_CHECK_S, self._flush_deferred)
            t.daemon = True
            self._defer_timer = t
        t.start()

    def _flush_deferred(self, now: Optional[float] = None) -> List[str]:
        """Push the held-back questions once no desktop is active (or they
        waited :data:`DEFER_MAX_S`… then dropped — the bell and the app still
        hold them); re-arm while any wait. Returns the sessions pushed."""
        now = time.time() if now is None else float(now)
        pushed: List[str] = []
        with self._push_lock:
            self._defer_timer = None
            due = list(self._deferred.items())
        try:
            cfg = ntfy.load()
        except Exception:  # noqa: BLE001
            cfg = None
        active = desktop_active(now)
        for session, rec in due:
            if now - rec["at"] > DEFER_MAX_S:
                with self._push_lock:
                    self._deferred.pop(session, None)
                continue
            if active or cfg is None or not cfg.active:
                continue
            with self._push_lock:
                if self._deferred.pop(session, None) is None:
                    continue  # answered meanwhile
            if policy_enabled("quiet_while_viewing") and viewing(session, now):
                continue
            self._publish(cfg, session, rec["publish"], True, now)
            pushed.append(session)
        with self._push_lock:
            waiting = bool(self._deferred)
        if waiting:
            self._arm_defer()
        return pushed

    # --- routes ----------------------------------------------------------- #
    def _build_router(self) -> APIRouter:
        router = APIRouter(prefix="/api/notify")

        @router.get("/config")
        def get_config() -> JSONResponse:
            """The notification rules the frontend subscribes with, each tagged
            with its current ``enabled`` (This computer) and ``phone`` state so
            the client skips muted ones, its ``group`` and ``default_on``; the
            ``groups`` in screen order; the phone's delivery ``policies``."""
            return JSONResponse(
                {
                    "rules": _rules_with_state(),
                    "groups": _groups_view(),
                    "policies": _policies_with_state(),
                }
            )

        @router.post("/presence")
        def post_presence(payload: dict) -> JSONResponse:
            """One app window says whether it is visible, focused, on which
            session, and how long since its last input (the push checks:
            quiet while viewing, phone only when away). Any signed-in
            client; it changes no setting. ``{"ok": true}``."""
            err = note_presence(payload or {})
            if err:
                return JSONResponse({"error": err}, status_code=400)
            return JSONResponse({"ok": True})

        @router.get("/presence")
        def get_presence() -> JSONResponse:
            """What the push checks see now: ``{"desktop_active", "viewing"}``."""
            return JSONResponse(presence_view())

        @router.post("/policies/{policy_id}")
        def set_policy(
            policy_id: str,
            payload: dict,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Turn one delivery switch on/off (:data:`DELIVERY_POLICIES`),
            saved like a default-on rule (off = its id in ``muted_rules``).
            Owner only. Returns ``{"policies": [...]}``."""
            if not allowed:
                return _web_auth.configure_refused()
            if policy_id not in _POLICY_IDS:
                return JSONResponse(
                    {"error": f"unknown switch: {policy_id}"}, status_code=404
                )
            enabled = bool((payload or {}).get("enabled", True))
            notifs = settings_store.load_settings().notifications
            # Every rule keeps its effect (a once-opt-in rule's new default
            # holds only while nothing is saved: see _write_rule_states).
            muted, opted_in = _write_rule_states(
                list(notifs.muted_rules), list(notifs.enabled_rules), {}
            )
            muted = [m for m in muted if m != policy_id]
            if not enabled:
                muted.append(policy_id)
            try:
                settings_store.update_settings(
                    notifications={
                        "muted_rules": muted,
                        "enabled_rules": opted_in,
                    }
                )
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            return JSONResponse({"policies": _policies_with_state()})

        @router.post("/rules/{rule_id}")
        def set_rule(
            rule_id: str,
            payload: dict,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Turn one rule on/off: ``{"enabled": bool, "channel":
            "computer"|"phone"|"app"}``, or with no ``channel`` for every channel.
            Default-on rules persist as an opt-out (``muted_rules``);
            default-off rules persist as an opt-in (``enabled_rules``); a
            channel that is off while the other is on is ``<id>@<channel>``
            in ``muted_rules`` (:func:`_write_rule_states`). Unknown ids are
            rejected. Owner only (``auth.may_configure``): the rules are
            synced, and muting ``device_join`` everywhere would hide a
            stranger's join request. Returns ``{"rules": [...]}``."""
            if not allowed:
                return _web_auth.configure_refused()
            rule = next((r for r in NOTIFY_RULES if r["id"] == rule_id), None)
            if rule is None:
                return JSONResponse(
                    {"error": f"unknown rule: {rule_id}"}, status_code=404
                )
            channel, err = _channel_arg(payload)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            enabled = bool((payload or {}).get("enabled", True))
            chans = (channel,) if channel else CHANNELS
            refused = _save_rule_states({rule_id: {ch: enabled for ch in chans}})
            return refused or JSONResponse({"rules": _rules_with_state()})

        @router.post("/groups/{group_id}")
        def set_group(
            group_id: str,
            payload: dict,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Turn every rule of one group (:data:`NOTIFY_GROUPS`) on/off for
            one channel, in one save: ``{"enabled": bool, "channel":
            "computer"|"phone"|"app"}`` (no ``channel``: all). The matrix's
            switch in Settings › Notifications. Owner only, like a rule.
            Returns ``{"rules": [...]}``."""
            if not allowed:
                return _web_auth.configure_refused()
            group = next((g for g in NOTIFY_GROUPS if g["id"] == group_id), None)
            if group is None:
                return JSONResponse(
                    {"error": f"unknown group: {group_id}"}, status_code=404
                )
            channel, err = _channel_arg(payload)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            enabled = bool((payload or {}).get("enabled", True))
            chans = (channel,) if channel else CHANNELS
            want = {rid: {ch: enabled for ch in chans} for rid in group["rules"]}
            refused = _save_rule_states(want)
            return refused or JSONResponse({"rules": _rules_with_state()})

        @router.get("/ntfy")
        def get_ntfy() -> JSONResponse:
            """The ntfy channel's state for Settings → Notifications.

            Never returns the token — only ``has_token``. Includes a scannable
            QR of the subscribe URL (the fastest path from "configured here" to
            "subscribed on the phone") and, when no topic is set yet, a random
            one to offer.
            """
            return JSONResponse(_ntfy_view())

        @router.post("/ntfy")
        def set_ntfy(
            payload: dict,
            request: Request,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Save the ntfy channel config; returns the same view as ``GET``.

            Only the keys present are touched. The token follows the store's
            secret convention (empty / the mask sentinel = keep the saved one),
            with one extra safety: retargeting the channel at a *different host*
            without supplying a new token drops the old one rather than shipping
            server A's credential to server B.

            That convention has no way to say "I want no token at all", which
            matters here more than for the app's other secrets: an ntfy token is
            *optional* (public topics need none), and a wrong one is worse than
            none — ntfy rejects a bad credential with 401 instead of ignoring
            it, so a stray token breaks a push that would otherwise work.
            ``{"clear_token": true}`` is that escape hatch, and it wins over any
            ``token`` in the same payload: it is the destructive intent, and the
            only way to send both is to mean it.

            Owner only (``auth.may_configure``): the channel is synced, and
            a server/topic of someone else's would get every device's pushes.

            The topic and server are kept as stored when a paired phone saves
            (its view never showed them, so it would send back a blank topic
            and a server without its password) and when anyone sends the
            mask (``phone_gate.keeps_stored``).
            """
            from backend.web.core import phone_gate as _phone_gate

            if not allowed:
                return _web_auth.configure_refused()
            payload = dict(payload or {})
            for key in ("topic", "server"):
                if key in payload and _phone_gate.keeps_stored(
                    request.scope, payload.get(key)
                ):
                    payload.pop(key)
            stored = settings_store.load_settings().notifications
            patch: dict = {}
            note = ""

            server = stored.ntfy_server
            if "server" in payload:
                server = ntfy.normalize_server(str(payload.get("server") or ""))
                patch["ntfy_server"] = server
            topic = stored.ntfy_topic
            if "topic" in payload:
                topic = str(payload.get("topic") or "").strip()
                patch["ntfy_topic"] = topic
            if "click_url" in payload:
                click, stripped = ntfy.strip_token_param(
                    str(payload.get("click_url") or "")
                )
                patch["ntfy_click_url"] = click
                if stripped:
                    note = (
                        "The access token was removed from the tap-to-open URL — "
                        "it would have been stored on the ntfy server."
                    )
            if "enabled" in payload:
                patch["ntfy_enabled"] = bool(payload.get("enabled"))
            if "agent_words" in payload:
                # The agent's words in push bodies (pocket mode). Synced like
                # the rest of the channel; the toggle sits in the same fold.
                patch["ntfy_agent_words"] = bool(payload.get("agent_words"))
            if "ask_popup" in payload:
                # Not an ntfy field, but the Notifications screen reads and
                # writes through this view: a session's question pops up in
                # the middle of the screen (desktop and phone).
                patch["ask_popup"] = bool(payload.get("ask_popup"))
            if "prose_questions" in payload:
                # Whether a question in plain words counts at all (default
                # off): the switch under the pop-up's, same view.
                patch["prose_questions"] = bool(payload.get("prose_questions"))

            # Validate whenever the channel is (or is becoming) on, and whenever
            # a topic is present at all — but not "pick a topic" for someone who
            # is clearing the field on their way to switching the channel off.
            will_be_on = bool(patch.get("ntfy_enabled", stored.ntfy_enabled))
            if will_be_on or topic:
                problem = ntfy.validate(server, topic)
                if problem:
                    return JSONResponse({"error": problem}, status_code=400)

            token = str(payload.get("token") or "").strip()
            if payload.get("clear_token"):
                patch["ntfy_token"] = ""  # "" clears (see update_settings)
                if stored.ntfy_token:
                    note = (
                        (note + " ") if note else ""
                    ) + "The saved access token was cleared."
            elif token and token != SECRET_MASK:
                patch["ntfy_token"] = token
            elif stored.ntfy_token and not ntfy.same_host(
                stored.ntfy_server or ntfy.DEFAULT_SERVER, server
            ):
                patch["ntfy_token"] = ""  # "" clears (see update_settings)
                note = (
                    ((note + " ") if note else "")
                    + "The saved access token was cleared — it belonged to the previous ntfy server."
                )

            if patch:
                try:
                    settings_store.update_settings(notifications=patch)
                except settings_store.SettingsUnreadable:
                    return _unreadable_response()
            # Channel just came on: the first thing worth pushing to a phone
            # that has never heard from this machine is how to reach it.
            if patch.get("ntfy_enabled") and not stored.ntfy_enabled:
                mobile_announce.announce_soon(mobile_announce.REASON_NTFY)
            view = _ntfy_view()
            if note:
                view["note"] = note
            return JSONResponse(view)

        @router.post("/ntfy/test")
        async def test_ntfy(
            request: Request, payload: Optional[dict] = None
        ) -> JSONResponse:
            """Send one test push and report the verdict.

            Takes its config from the request body when supplied, so the user can
            verify a topic *before* saving it (same shape as the ticketing
            connection test). Exempt from the rate cap: it is an explicit,
            hand-driven action.
            """
            from backend.web.core import phone_gate as _phone_gate

            payload = payload or {}
            stored = settings_store.load_settings().notifications
            saved_server = ntfy.normalize_server(stored.ntfy_server or "")
            asked = str(payload.get("server") or "").strip()
            if not _phone_gate.may_receive_lasting_credential(request.scope):
                asked = ""  # a phone tests the saved server, never its own
            server = (
                ntfy.normalize_server(asked)
                if asked and asked != SECRET_MASK
                else saved_server
            )
            # The saved topic and token are only ever sent to the saved
            # server, exactly (scheme, host, port, path, user): a test aimed
            # anywhere else must bring its own (for every caller: a topic is
            # a read key to every push, and on ntfy a POST to /<topic>
            # publishes; http would carry the token in the clear).
            same = _same_server(saved_server, server)
            topic = str(payload.get("topic") or "").strip()
            if not topic or topic == SECRET_MASK:
                topic = stored.ntfy_topic if same else ""
            token = str(payload.get("token") or "").strip()
            if not token or token == SECRET_MASK:
                token = stored.ntfy_token if same else ""
            problem = ntfy.validate(server, topic)
            if problem:
                return JSONResponse({"ok": False, "error": problem})
            click, _ = ntfy.strip_token_param(
                str(payload.get("click_url") or stored.ntfy_click_url or "")
            )
            cfg = ntfy.NtfyConfig(
                enabled=True,
                server=server,
                topic=topic,
                token=token,
                click_url=click,
            )
            # The test push is the first one anyone sees, so it shows what the
            # real ones will: the phone URL, tappable. Probed here (an async
            # route can afford it) rather than read from the cache — this is
            # also where a first-run install *fills* that cache.
            phone_url, _live = await asyncio.to_thread(mobile_access.tailnet_url)
            mobile_announce.remember_url(phone_url)
            message = (
                "Push notifications are working — this is where session "
                "alerts will land."
            )
            if phone_url:
                message += "\n" + phone_url
            ok, error = await ntfy.publish(
                cfg,
                title="MindFlock is connected",
                message=message,
                priority=3,
                tags=["bell"],
                click=phone_url or None,
                budgeted=False,
            )
            return JSONResponse({"ok": ok, "error": error})

        @router.post("/act/{token}")
        async def act(token: str) -> JSONResponse:
            """A dialog push's Yes / No button, pressed on the phone.

            ``token`` is the single-use capability the push carried
            (:mod:`backend.web.core.voice_actions`): it stands for one
            ``(session, dialog_id, key)`` and nothing else. Consuming it, this
            does exactly what ``POST /api/instances/{title}/answer`` does with
            ``{"keys": [key], "dialog_id": …, "by": "user"}`` — the same
            helper, so the dialog-id pin, the per-session answer lock, the
            budget lock and the "just answered" guard all apply — and answers
            the same way: 200 ``{"ok": true, "activity_before"}``, the answer
            route's own 409s passed through (``dialog_changed`` when the
            prompt on screen is no longer the one the button was made for,
            ``dialog_answered``, not waiting, over budget), 502 when tmux
            refused the key. 404 ``{error}`` for a token that is unknown,
            already used or older than ten minutes — the same answer for all
            three, on purpose.

            Public (no bearer token — the ntfy app on the phone holds none):
            ``auth._PUBLIC_VOICE_ACT`` opens POST on exactly this path shape.
            """
            grant = voice_actions.consume(token)
            if grant is None:
                return JSONResponse(
                    {"error": "that button has expired — open MindFlock to answer"},
                    status_code=404,
                )
            from backend.web import server as _server  # lazy: the addon loads first

            title = grant["title"]
            inst, err = _server._inst_or_404(title)
            if err is not None:
                return err
            text, keys, perr = _agent_io.parse_answer({"keys": [grant["key"]]})
            if perr:
                return JSONResponse({"error": perr}, status_code=400)
            dialog_id, by, perr = _agent_io.parse_answer_meta(
                {"dialog_id": grant["dialog_id"], "by": "user"}
            )
            if perr:
                return JSONResponse({"error": perr}, status_code=400)
            if await asyncio.to_thread(_server._budget_locked, title):
                return JSONResponse(
                    {
                        "error": "session is over budget — raise the budget to send",
                        "budget_locked": True,
                    },
                    status_code=409,
                )
            body, status = await asyncio.to_thread(
                _server._answer_dialog, inst, title, text, keys, dialog_id, by
            )
            return JSONResponse(body, status_code=status)

        return router

    @property
    def router(self) -> APIRouter:
        return self._router

    # --- frontend --------------------------------------------------------- #
    def frontend(self) -> List[FrontendDescriptor]:
        return [
            FrontendDescriptor(
                id="notify",
                label="Notifications",
                where="settings",
                module="/addons/notify.js",
                api_base="/api/notify",
                order=40,
                # where="settings": no sidebar bar. slots.js still imports the
                # module (it keys on `module`, not `where`); the module has no
                # visible surface of its own — it subscribes to the event bus
                # and exposes enable/disable/state. The on/off toggle lives in
                # the bell dropdown and Settings → Notifications.
            )
        ]


def _ntfy_view() -> dict:
    """The ntfy channel as the settings screen needs it — never the token.

    ``suggested_topic`` is always a fresh random name: it seeds the field's
    placeholder when nothing is set AND backs the Generate button, so the client
    never has to invent a topic with its own weaker randomness.
    """
    cfg = ntfy.load()
    return {
        "enabled": cfg.enabled,
        "server": cfg.server,
        "server_default": ntfy.DEFAULT_SERVER,
        "topic": cfg.topic,
        "has_token": bool(cfg.token),
        "click_url": cfg.click_url,
        # Pocket mode: the agent's words (a finished turn's spoken line, a
        # dialog's question) in push bodies.
        "agent_words": _agent_words_on(),
        # A session's question pops up mid-screen (desktop + phone follow it).
        "ask_popup": _ask_popup_on(),
        # A reply ending with a question in plain words counts as asking.
        "prose_questions": _prose_questions_on(),
        "configured": cfg.configured,
        "active": cfg.active,
        "public_server": cfg.is_public_server,
        "subscribe_url": cfg.subscribe_url,
        "last": ntfy.last_result(),
        "suggested_topic": ntfy.random_topic(),
        # Same renderer as the Settings → Your phone QR; None when segno is absent.
        "qr_svg": mobile_access.qr_svg(cfg.subscribe_url) if cfg.topic else None,
    }


def ntfy_status() -> dict:
    """The ntfy channel's state for Settings → Connections — never the token
    or the topic: ``{enabled, configured, active, server, last}`` where
    ``last`` is :func:`ntfy.last_result` (``{}`` before the first push)."""
    cfg = ntfy.load()
    return {
        "enabled": bool(cfg.enabled),
        "configured": bool(cfg.configured),
        "active": bool(cfg.active),
        # Never userinfo a person typed into the server URL.
        "server": str(cfg.host or "").rsplit("@", 1)[-1],
        "last": ntfy.last_result(),
    }
