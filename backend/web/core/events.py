"""Process-wide session event bus + user shell hooks (roadmap B1/B3).

Today's UI polls ``/api/instances`` every 4s and diff-computes everything
client-side; nothing in the server *announces* that a session was created,
paused, or changed state. This module is that seam: a small, thread-safe bus
that the route handlers (and the ``list_instances`` poll diff) emit into, that
the ``/api/events`` websocket (B2) streams out of, and that runs the user's
``~/.mindflock/hooks/`` executables on every event (B3).

Event envelope (the exact JSON the websocket sends and the shell hooks get on
stdin)::

    {"seq": 42, "event": "session.status_changed", "session": "my-title",
     "old": "loading", "new": "running", "ts": 1719900000.0, "data": {}}

``seq`` increases monotonically per process; the last ~100 envelopes are kept
in a ring buffer so a (re)connecting websocket client can replay what it missed
(``/api/events?since=<seq>``).

Thread-safety: sync FastAPI routes run in the worker threadpool, so ``emit()``
can be called from any thread. Subscriber callbacks are invoked synchronously
on the emitting thread — a subscriber that lives on the event loop (the
websocket) must trampoline via ``loop.call_soon_threadsafe``. Shell hooks are
fire-and-forget (spawned on the loop, or a throwaway thread when none exists)
and never block the request path.
"""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Dict, List, Optional

from backend import compat
from backend import log

# The complete vocabulary. Emitters stick to these; hook authors key their
# ~/.mindflock/hooks/<event-name>/ directories off them.
EVENT_NAMES = (
    "session.created",
    # One event per start, whatever started it (SPEC §8.5; core.session_create
    # note_started): data {"from": new|incoming|idea|schedule|sent|agent|route,
    # "title", "program", "route", "account"?}. What the bell ("Started from
    # Ideas: …"), History and the lower bar's counts read.
    "session.started",
    "session.deleted",
    "session.paused",
    "session.resumed",
    "session.status_changed",
    "session.activity_changed",
    "session.stage_changed",
    # J5 cost guardrail: emitted once per session when its estimated cost
    # crosses the configured budget (data: {"cost": float, "budget": float}).
    "session.budget_exceeded",
    # Prompt queue (M-series): a queued prompt was auto-sent to the agent
    # (data: {"text": str, "remaining": int, "loop": bool}); and the queue
    # contents/flags changed (data: {"pending": int, "enabled": bool,
    # "loop": bool}).
    "session.prompt_sent",
    "session.queue_changed",
    # A session's pull request genuinely changed state: ``old``/``new`` are the
    # GitHub states ("" | OPEN | MERGED | CLOSED), data: {"url": str}. This is
    # NOT derivable from ``session.stage_changed``: the stage ladder drops off
    # "pr" whenever the tree goes dirty or a commit runs (see
    # ``agent_state._session_stage``), so a PR that stayed open the whole time
    # used to look like it had closed and re-opened on every edit/commit/push
    # cycle — firing "PR merged or closed" and then "PR open" over and over.
    # Emitted only when the PR lookup itself reports a different state, so it
    # fires once per real transition.
    "session.pr_state_changed",
    # A reviewer decided: ``old``/``new`` are "" | "approved" |
    # "changes_requested", data: {"url": str}. Read from the PR's review list
    # (github_pr.pr_review_state), which is the only place the verdict lives —
    # ``mergeable_state`` says "blocked" for a missing review but says nothing
    # at all once one arrives, and it also says "blocked" for a failing required
    # CHECK, which is not a review. Seeded silently per branch, so a restart
    # never re-announces an approval that was already there.
    "session.pr_review_changed",
    # Usage limits (roadmap D): the provider's window reopened for a session
    # that had run out — emitted once per reopening, by the drain-loop watcher
    # that also nudges such a session to carry on (data: {"resumed": bool}).
    # Running OUT needs no event of its own: that is
    # ``session.activity_changed`` with ``new == "limit"``.
    "session.usage_restored",
    # A session's TURN genuinely ended: it was observed working in its current
    # tmux incarnation, has been idle continuously since (server.
    # _TURN_END_DWELL_S), and has nothing queued to wake it back up
    # (data: {"idle_for": float}). Emitted once per cycle of observed work.
    #
    # Not the same fact as ``session.activity_changed`` with ``new == "idle"``,
    # which is a chip colour: that fires at the end of EVERY assistant turn (a
    # ten-turn conversation fires it ten times), on /clear, on a session that
    # merely booted to a bare prompt, and on any reading that settles to idle
    # out of offline. This is the one that is worth telling a human about.
    "session.turn_ended",
    # The turn's end is the agent's own word (its Stop hook or reply file)
    # and nothing is pending: said at once, before turn_ended's dwell, for
    # the review card alone (data: {"withdrawn": false}); if the agent works
    # again first, the same event with {"withdrawn": true} takes it back.
    # Once per cycle of work; state_events ``_early_finish``.
    "session.turn_finishing",
    # A session's reply ENDED with a question in plain words (core.asking):
    # once per distinct reply, after the same settle/boot gates as the idle
    # announcement (data: {"title", "text", "ts", "kind": "question",
    # "say"?}). A drawn dialog is still activity_changed new="clarify".
    "session.question",
    # A prompt was ANSWERED through MindFlock (``POST /answer`` with a
    # settling key, or keys typed into the pane while a dialog was up):
    # every window drops that session's card, row state and count at once
    # instead of on its next poll (data: {"dialog_id", "seq", "by":
    # "user"|"agent"|"pane"}; ``dialog_id`` / ``seq`` are null when the
    # answer named none). What the agent does next is the usual
    # ``session.activity_changed``.
    "session.answered",
    # One STEP of a question in steps was answered through MindFlock and the
    # question is still up (the next tab, its review, or a box ticked in a
    # multi-select): the card stays, the row follows (data: as
    # session.answered plus {"step", "of", "goes_on": true}). Never sent
    # with session.answered for the same keys.
    "session.step_answered",
    # Verify (test plans): a session's branch genuinely REACHED origin — emitted
    # by the live_stage push watcher at the instant the remote branch head equals
    # the local one (data: {"branch": str, "sha": str, "wt": str}). This is not
    # the same fact as ``session.stage_changed`` to "pushed": the stage ladder is
    # recomputed from a snapshot and falls back off "pushed" as soon as the tree
    # goes dirty again, so it fires repeatedly and cannot name the sha that
    # landed. Everything else in the app knows only that a push was *asked for*
    # (``POST /push-branch`` types a shell one-liner into tmux and returns), so
    # this event is the only "that sha is on origin now", delivered once.
    "session.pushed",
    # The push the Push button typed FAILED for want of a credential or a git
    # identity — read from the push's own output by the live_stage push
    # watcher (data: {"reason": "https_auth"|"ssh_auth"|"identity"|…,
    # "message", "fix", "detail"}). Once per push. Other failures (a rejected
    # non-fast-forward) are git's to explain in the shell, and emit nothing.
    "session.push_failed",
    # A test plan finished generating and has steps worth showing
    # (data: {"plan": str, "steps": int}).
    "session.test_plan_ready",
    # …and, later, that plan's sha became an ancestor of the live branch, so the
    # work is in front of users and the manual checks are now worth doing
    # (data: {"plan": str, "title": str, "live_branch": str}). Deliberately two
    # events rather than one: "ready" is about the plan coming into existence,
    # "due" is about the world changing underneath it — minutes or days later,
    # from a merge this process may have had nothing to do with.
    "session.test_plan_due",
    # A generation FAILED (data: {"plan": str, "error": str, "refreshed": bool}).
    # A sibling of "ready" and deliberately not a widening of it: "ready" means
    # "there are steps worth showing" and the dialog refetches on that meaning.
    # It exists because a rewrite that fails is otherwise completely silent — the
    # user pressed a button, was told "up to three minutes", and then nothing
    # happens for as long as the poll takes.
    "session.test_plan_failed",
    # An agent finished working a checklist (data: {"plan", "title", "failed",
    # "needs_you"}). The other end of the run: starting one is loud (a toast, a
    # row that changes) and finishing one was silent, so the answers landed
    # somewhere the user had usually navigated away from.
    "session.test_plan_checked",
    # A PERSON's Fail turned a checklist from not-failed to failed (data:
    # {"plan", "title", "branch", "step": 1-based index, "text"}). The agent's
    # runs say the same through ``test_plan_checked``; this is the hand-answered
    # half, so the bell hears about every failed checklist. Once per transition.
    "session.test_plan_step_failed",
    # A PERSON answered the last open human item of a checklist (data:
    # {"plan", "title", "branch"}). The hand-answered twin of
    # ``test_plan_checked``: once per transition from "something is yours" to
    # "nothing is", so a flight's verify step waiting on you moves on at once
    # rather than at the driver's next pass.
    "session.test_plan_settled",
    # A run was RELEASED without ever reporting (data: {"plan", "title",
    # "run_session", "hours", "reason"}). Two things end a run this way — an
    # agent window that died, and the two-hour deadline — and both used to be
    # completely silent: the plan simply went back to "not checked yet", so a
    # session that had been started, billed and abandoned was indistinguishable
    # from a button nobody pressed. ``reason`` is the sentence the row shows.
    "session.test_plan_gave_up",
    # Autopilot: a fast-track / intake run changed state (``new`` is
    # "running"|"halted"|"done"; data: {"depth", "step", "state", "reason",
    # "item", "skipped"}). A halted run always carries a human-readable reason —
    # a chain that stops silently is the one failure mode that destroys trust in
    # the feature.
    "session.autopilot_changed",
    # A session's auth profile changed — the identity its agent runs as (data:
    # {"profile_id": str}, the stored pin: "" = inherit the app default,
    # "default" = the CLI's own ambient login, anything else a configured
    # profile id). Emitted by the hot-swap route, which restarts the agent, so
    # a hook can re-key whatever it tracks per identity.
    "session.profile_changed",
    # A session at its account's usage limit was switched to the pool's next
    # account and continues (core.limit_switch, SPEC §13.2): ``old``/``new``
    # are the account ids ("default" = the CLI's own login), data: {"from",
    # "from_label", "to", "to_label", "line" — the terminal's flash line
    # "⟳ Continued on Work (Personal hit its limit)", "how": "resume" | "summary",
    # "reason" (why a summary took the conversation's place, else ""),
    # "batch" — one id per group switched off one account together (one bell
    # entry per batch; no toast), "reset_at"}. Once per switch, never repeated
    # by a restart.
    "session.account_switched",
    # Inter-agent mailbox (core.mailbox): a message was left for this session
    # (data: {"id", "from" — the sending session's title, "" for the CLI or an
    # external client, "kind": "message"|"result", "text" — its first 200
    # chars, sanitised to one line, "delivery": "delivered"|"pending"|"held" —
    # typed already, waiting for the agent to be idle, or kept in the inbox}).
    "session.message",
    # Owner / driver / viewers (core.ownership): someone opened or closed a
    # terminal on the session, started typing, took or released its keyboard,
    # or it changed owner (data: {"owner", "driver", "driver_name",
    # "viewers"} — the row fields). And the keyboard changed hands: ``old`` /
    # ``new`` are person ids ("" = nobody), data: {"reason":
    # "take"|"attach"|"input"|"release"|"left"|"idle", "name",
    # "previous_name"} — how the previous driver hears they lost it.
    "session.presence_changed",
    "session.driver_changed",
    # The owner renamed a session (``POST /api/aliases`` delta): ``new`` is
    # the name it is now called, "" when the rename was cleared (data:
    # {"name": str}). Every open browser — the owner's others, a guest's —
    # re-reads the alias map on it, so a rename shows everywhere at once.
    "session.renamed",
    # A quiet session (core.quiet_sessions: a to-do's or a follow-up's agent
    # check, kept out of the grid and the rail) was opened as an ordinary
    # one — POST /api/instances/{title}/unquiet (data: {"quiet": false}).
    "session.quiet_changed",
    # A session's agent was put to sleep, or woke (core.sleep): ``new`` is
    # "asleep" or "awake" (data: {"sleeping": bool, "reason": str}). The
    # row's activity does not change with it (a sleeping agent reads as
    # idle), so nothing else tells an open page before its next poll.
    "session.sleep_changed",
    # A session's workspace moved to a new folder (POST /api/instances/
    # {title}/move, core.move_session): ``old``/``new`` are the folders, data:
    # {"title", "from", "to"}. Or the move failed, data: {"title", "error",
    # "path"} (``path`` = where the workspace is now).
    "session.moved",
    "session.move_failed",
    # A closed or deleted session could not be fully cleaned up behind the
    # answer (core.session_teardown) after its retries: its tmux session is
    # still running, or its folder could not be removed (data: {"id",
    # "title", "step": "agent"|"shell"|"window"|"state", "error", "folder",
    # "wipe"}). It stays listed (GET /api/leftovers ``teardowns``) until
    # POST /api/teardowns/{id}/retry finishes it.
    "session.teardown_failed",
    # A background job the agent left running first passed the duration it
    # was expected to take (a person's, the agent's, or the command's own
    # MINDFLOCK_EXPECT=; see providers.claude_background) — at 1×, not the
    # 1.5× where it may turn stuck. Once per job (deduped per (pid, start),
    # and by job id across restarts), emitted from the snapshot probe
    # (server._background_jobs) (data: {"title", "job_id", "command_head",
    # "expect_s", "elapsed_s", "state", "detail"}). "Stuck" is NOT an event:
    # the row chip is that signal.
    "session.job_past_expected",
    # A command the agent started has run past general.long_command_minutes
    # (default 5) while still using CPU or disk (core.long_commands) — the
    # 2026-12-14 grep over ~ that held load at 34. Once per process, also
    # across restarts; never inside the post-launch quiet window. Its row
    # carries ``long_commands`` with Stop / Leave (data: {"title", "pid",
    # "command", "elapsed_s", "cpu_pct", "io_mb_s", "blocked", "how":
    # "scope"|"pane"|"env", "detail"}).
    "session.long_command",
    # Red zones (core.red_zone_monitor). All three are SEEDED rather than
    # boot-gated: the loop's first sight of a session/worktree records what is
    # already there without emitting, so a restart never re-announces.
    #
    # The guard denied the agent an edit inside a red zone — or, in green
    # mode, outside every green zone (``kind: "green"``: one scope request
    # per work cycle whatever the file) — or a push/PR while zone breaches
    # are committed on the branch (``push: true``, keyed apart from zone
    # blocks). Once per (session, zone | green | push) per work cycle — a
    # denied agent retries a few ways; the cycle resets when the session goes
    # idle (data: {"count": int, "zone_ids": [str], "patterns": [str],
    # "paths": [str ≤5], "tool": str, "push": bool, "kind": "red"|"green",
    # "detail": str}).
    "session.red_zone_blocked",
    # A file inside a red zone — or outside the green scope, not a companion
    # and not exempt — actually changed (git-visible change, a git-ignored
    # red-zoned file's content, a nested-sandbox change; a Bash backstop
    # record is only evidence, confirmed against git/the content baseline
    # first). Once per (worktree, path), attributed to the first session on
    # that worktree (data: {"paths": [new ≤5], "patterns": [str — a red
    # pattern or "outside green"], "total": int, "blocks_push": bool — a new
    # path is already committed, "kind": "red"|"green", "detail": str — ends
    # with what the breach blocks}).
    "session.red_zone_breached",
    # The protection itself was interfered with: the guard file rewritten or
    # deleted, the hook removed/disabled (re-armed immediately), or the zone
    # store changed outside MindFlock (reported, never reverted). Only on a
    # transition away from armed; ``session`` may be "" for a store change no
    # live session is on (data: {"what": "guard"|"hooks"|"store",
    # "detail": str}).
    "session.red_zone_tampered",
    # Team runs (core.team_run_driver is their ONE emitter; ``session`` is the
    # member's title where there is one, "" for the group as a whole).
    #
    # Any material change to a group — a task moved, the group paused, a
    # line added (data: {"run", "state", "counts"}). For UI refetch only; no
    # rule notifies on it.
    "run.changed",
    # An escalation the GROUP originated, once per (run, task, reason,
    # incarnation): stuck after two nudges, ship halted twice, a blocked
    # report, a conflict, the budget spent, a session gone after a restart.
    # Never for a dialog — the needs_input rule (activity_changed new="clarify"
    # and session.question) covers that (data: {"run", "task", "title",
    # "reason", "text", "detail"}).
    "run.needs_you",
    # A member reached its lane (data: {"run", "task", "title", "pr_url",
    # "detail"}).
    "run.task_shipped",
    # The group's last task is done, once (persisted; a group that finished
    # while the server was down announces after the boot quiet window)
    # (data: {"run", "name", "shipped", "failed", "cost_usd", "duration_s",
    # "detail"}).
    "run.finished",
    # Flights (core.flight_driver is their ONE emitter; ``session`` is the
    # flight's session title, "" before it has one). docs/flights.md.
    #
    # Any state / cursor / step change of a flight (data: {"id", "plan_name",
    # "session", "state", "cursor", "step": {"id", "kind", "title", "state"},
    # "reason", "detail"}). Also, from core.template_schedule, a scheduled
    # plan's run that made NO flight — skipped or refused (data: {"id": "",
    # "plan_id", "plan_name", "trigger", "skipped"|"error", "detail"}). For UI
    # refetch only; no rule notifies on it.
    "flight.changed",
    # A flight parked on a *you* step (or a verify step with open human
    # checklist items, or a failure handed to you), once per step and round —
    # also a bell row (outbox kind ``flight_you``) (data: as flight.changed
    # plus "text", "items").
    "flight.needs_you",
    # A flight landed, halted or was cancelled, once (data: as
    # flight.changed).
    "flight.finished",
    # A Notify stop ran (flight_driver._run_notify), once per stop: the bell
    # lists it, so "shown in the bell" is true even with phone notifications
    # off (data: as flight.changed plus "text", "title", "phone": whether the
    # phone got it, "why": why not).
    "flight.notified",
    # A timed todo came due, or its snooze ran out (addons/assistant.py; the
    # reminder dialog and the "A todo comes due" push). data: {id, text, due,
    # detail}.
    "todo.due",
    # An agent answered the person's question about a to-do it added
    # (addons/todo: PATCH /api/todo/items/<id> with "answer", the MCP
    # update_todo(answer=…); ``session`` is the answering session). data:
    # {id, text, session, detail}. The "An agent answers your question" push.
    "todo.answered",
    # An agent check of a to-do reported (addons/todo/check.py: the person's
    # "Have an agent check"; the agent's update_todo(answer=…) or its reply
    # left in the terminal). ``session`` is the checking session. data: {id,
    # text, session, state: "done"|"needs_you", detail}. The "An agent
    # checked a to-do" push.
    "todo.checked",
    # A to-do's wait happened (addons/todo/waits.py) and its one action needs
    # the person's approval before any agent starts: it is needs-you with
    # "Ready: <seen>. Approve to have an agent <what>.". data: {id, text,
    # what, seen, detail}. The "A to-do is ready for your approval" push.
    "todo.approval_wanted",
    # A "Ready to check" card (addons/todo/review.py; docs/vision/todo.md)
    # was filed, refreshed, answered or closed. ``new``: "ready" when a card
    # (re)opened (the "Work ready to check" push keys on it), else
    # "changed". data: {reason, id, session, open}. The To-do dialog and
    # badge refetch on it.
    "todo.review",
    # Follow-ups (addons/followup; docs/followups.md). A check started — an
    # agent asked (the origin session, or a new check-<slug> one) or a command
    # running (``session`` is the check's session or ""; data: {id, title,
    # via: "origin"|"new"|"command", session}). For UI refetch only.
    "followup.checking",
    # A follow-up turned needs_you: a verdict came back, its check stalled, or
    # a "remind me" check came due (data: {id, title, verdict, detail}). The
    # notify rule followup_needs_you pushes it; a To-do item opens with it.
    "followup.needs_you",
    # A follow-up's own check said it worked and closed it (auto_close: the
    # default for agent and command checks; data: {id, title, summary,
    # detail}). No push: the activity feed and the list show it.
    "followup.closed_worked",
    # The hub changed: an item was added, changed, removed, restored or
    # expired (core.hub is the one emitter; ``session`` is always "";
    # data: {"count": int}). For UI refetch only; never sent to a guest.
    "hub.changed",
    # An agent drafted a report about MindFlock itself for the person to
    # send (routes/feedback.py; ``session`` is the drafting session or "";
    # data: {"id", "title", "kind"}). The app offers the draft; never sent
    # to a guest.
    "feedback.draft",
    # Template runs (core.template_schedule is their one emitter). A template
    # started a fresh session — Run now or its schedule (``session`` is the
    # new one; data: {"template", "trigger": "manual"|"schedule"}). For UI
    # refetch only; no rule notifies on it.
    "template.run_started",
    # A SCHEDULED run couldn't start (``session`` ""; data: {"template",
    # "trigger", "error", "detail"}). Run now's own failures are a toast.
    "template.run_failed",
    # A scheduled run was skipped because the template's previous run is
    # still working / waiting on a question / at a usage limit (``session``
    # is that previous run; data: {"template", "trigger", "reason",
    # "detail"}).
    "template.run_skipped",
    # A scheduled run with "Skip when usage is over" on was skipped because
    # the account it would use is at its limit (``session`` ""; data:
    # {"template", "trigger", "reason", "detail"}). For UI refetch only: a
    # skip over usage is not news, so no rule notifies and the bell is quiet.
    "template.usage_skipped",
    # A run that started by itself (a schedule, a webhook, a watched branch,
    # the ticket pipeline) didn't succeed — or a schedule's due time passed
    # with no run (core.unattended is the one emitter; once per run, kept
    # across restarts and devices). ``session`` the run's session ("" none);
    # data: the item {"key", "kind", "name", "by", "session", "device",
    # "flight", "plan_id", "template", "reason": {"code", "text", "fix",
    # "retry", "step", "at", "device", "source"}, "action", "push", "origin",
    # "title", "detail"}. The item went (it succeeded on retry, ran again,
    # was dismissed): ``run.unattended_cleared``, same data.
    "run.unattended_failed",
    "run.unattended_cleared",
    # The Needs-you list (core.decisions, the one emitter) really changed:
    # a card came, went, moved group or changed its words (``session`` "";
    # data: {"count", "counts": {band: n}, "ids"}). Clients refetch
    # GET /api/decisions; no rule notifies on it.
    "decisions.changed",
    # A project's page really changed (core.projects, the one emitter: a
    # recompute after an event, or an edit; ``session`` ""; data {"type":
    # "projects", "changed": [project id]}). Clients refetch those pages
    # and the list; no rule notifies on it.
    "projects.changed",
    # "Your devices" (core.fleet is their emitter; ``session`` is always "").
    #
    # A computer asked to join and waits for approval HERE (data: {"device",
    # "host", "code", "id", "detail": "<host> · code 123 456"} — the same
    # 6-digit code shows on the asking computer, which is how the user tells
    # it's the right one). Also emitted on every OTHER member that holds a
    # copy (approve from wherever you are), with "via" (the asked device's
    # key) and "via_host" added — the asked device alone pushes it to ntfy.
    "device.join_requested",
    # A computer became one of the user's devices — by code, approval, or
    # one-click add (data: {"device", "host", ...}).
    "device.joined",
    # A device left or was removed (data: {"device", "host", "by", "detail"};
    # ``device`` is this one's own key when it was this device that left or
    # was removed; ``by`` the device that made the removal — the leaver for a
    # leave, "" when unknown).
    "device.removed",
    # A pairing code (Add a device → It isn't on my network) was used — the
    # devices' key went out to whoever used it — but the join didn't finish
    # (they stopped, never confirmed, or this server stopped mid-way), or a
    # second computer used the same code. Loud on purpose: if it wasn't the
    # person, someone holds the key; the row on Your devices offers Change
    # key (data: {"device", "host", "outcome": "aborted"|"unconfirmed"|
    # "error"|"interrupted"|"used", "id", "detail"}). core.devices_pair.
    "device.pair_unfinished",
    # Shared settings changed here: adopted from another of the user's devices
    # (data: {"paths": [unit ids], "from": <its device key>}) or written
    # locally through POST /api/prefs ("from": ""). For UI refetch only; no
    # rule notifies on it.
    "settings.synced",
    # Settings sync paused itself here: a background scan would have cleared
    # most of this device's settings at once (a reset or replaced
    # settings.json), so nothing is shared until the person chooses whose
    # values to keep in Settings → Your devices (data: {"cleared": n, "held": n,
    # "detail"}). Once per pause.
    "settings.sync_paused",
    # Peer links (backend.peer.service is their one emitter; ``session`` is
    # always ""). None carries a key, an invite code or a relay token.
    #
    # Someone paired with this computer — or re-paired an existing link,
    # which keeps its link id and shared folder (data: {"link_id",
    # "peer_name", "sas" — the safety number both people compare, "role":
    # "listener" (they joined our invite) | "dialer" (we joined theirs),
    # "repaired": bool}).
    "peer.link_added",
    # A link is gone (data: {"link_id", "peer_name", "by": "peer" — they
    # unlinked | "you" — unlinked here, "kept_folder": the folder of this
    # side's shared session, CLOSED and never deleted — or null}).
    "peer.link_removed",
    # A link's connection came up or dropped (data: {"link_id", "peer_name",
    # "connected": bool}). For UI refetch only; no rule notifies on it —
    # except a re-pair: + "sas_changed": true, "sas" — a new safety number,
    # un-confirmed on both sides ("confirm it with <name> again").
    "peer.state",
    # A slow invite or join moved on a stage (data: {"op_id" — the id the
    # request carried, "op": "invite"|"join", "stage", "text" — the line to
    # show}). For the screen that asked; no rule notifies on it.
    "peer.progress",
    # A message from the peer arrived — every one (data: {"link_id",
    # "peer_name", "text_head" — first 200 chars, one line ("text": the same,
    # for older listeners), "stored": bool — true when no shared session took
    # it, so it waits in the link's messages for you, "delivered_to": the
    # shared session that took it, or null}).
    "peer.message",
    # This computer's relay got a new public address while people who joined
    # through the old one still exist — they need a fresh invite to
    # reconnect (data: {"host", "peers": [names]}; never the ingress token).
    "peer.relay_changed",
    # The standing mirror fetched their newest checkpoint into your repo
    # (backend.peer.mirror; data: {"link_id", "peer_name", "repo_path",
    # "branch" — "peer/…", "sha" — the branch's new tip, "head" — their
    # share's HEAD}).
    "peer.mirror_updated",
    # A mirror update failed (data: {"link_id", "peer_name", "repo_path",
    # "branch", "error" — what to do}). Once per distinct error.
    "peer.mirror_failed",
    # Joint tasks (backend.peer.joint; data always carries "link_id",
    # "peer_name", "joint_id"). The peer proposes one — accept or decline it
    # in People (data: + "brief" — first 200 chars, one line).
    "peer.joint_proposed",
    # A joint task moved, or my half's shared session started or failed
    # (data: + "state": "proposed"|"active"|"done"|"cancelled", "by": "you" |
    # "peer", optional "reason", "mine_shared", "error"). For UI refetch.
    "peer.joint_state",
    # The contract changed or a change was proposed or decided (data: +
    # "kind": "revision"|"proposal", "rev", "by": "you"|"peer"|"agent",
    # "open": bool — true for a proposal waiting on a person, and for a
    # proposal "proposal_id" + "state"). Notify only on an open proposal by
    # the peer ("<name>'s agent proposes a contract change").
    "peer.joint_contract",
    # The joint check moved: steps written, a result recorded on either side,
    # an ask of my agent started or ran out (backend.peer.joint_check; data: +
    # "verdict": "verified"|"failed"|"needs_you"|"in_progress"|"empty", "by":
    # "you"|"agent"|"peer", "kind": "steps"|"result"|"run"|"ask"|"ask_failed"|
    # "results", "rev", "notify": bool — true when the verdict just became
    # failed or verified, then also "text" for the bell).
    "peer.joint_check",
    # A newer MindFlock version is out and this device, or another of "Your
    # devices", runs an older one (core.update_watch; ``session`` is ""). Only
    # when updates.mode is "ask" and someone can act on it (a development
    # checkout that can't update, mode off and mode auto are quiet). Once per
    # version and set of devices behind it (data: {"latest", "tag",
    # "current", "here", "blocked", "behind": [{"key", "host", "version"}],
    # "count", "detail", "auto": false}; a checkout's new commits add "dev":
    # true and an empty "tag").
    "update.available",
    # An engine update started installing — clicked, or by itself in mode
    # auto (core.self_update; data: {"version", "tag" — "" for a development
    # checkout, "auto": bool}).
    "update.installing",
    # The server is back on the new version — once, from the restarted
    # process (core.update_watch; data: {"version", "from_version", "auto":
    # bool, "notes_url" — the release page, "" when it isn't a release}).
    "update.done",
    # An update attempt failed, was interrupted or was rolled back — once per
    # attempt (core.update_watch; data: {"version", "error" — one plain
    # sentence, "auto": bool}). An automatic attempt is not retried for 6 h.
    "update.failed",
    # A guest link's page selected a session, or came back after a while
    # (core.guests.note_focus): ``session``/``new`` are the title it is on,
    # ``old`` the one before ("" when they had been away), data: {"link",
    # "label", "title", "joined"}. The owner's rail moves the guest's pill
    # on it, and follows when asked to.
    "guest.focus_changed",
    # A person wrote in a session's chat (core.chat): the owner, a guest on
    # the session, or a peer with it open. data: {"id", "from" (person id,
    # "guest:<link>" or "peer:<link>"), "name", "text", "ts"}.
    "session.chat",
    # One of my sessions was shared with / withdrawn from a peer link
    # (backend.peer: shared sessions), or a peer shared one of theirs with
    # me. data: {"link_id", "peer_name", "title", "mode": "gated"|"full",
    # "by": "you"|"peer", "theirs": bool}.
    "peer.session_shared",
    "peer.session_unshared",
    # The machine's memory headroom changed level (backend.memory_pressure,
    # the server's memory watch; ``session`` is ""). ``old``/``new`` are
    # "ok" | "low" | "critical"; while low or critical, agent spawns, team-run
    # starts and the revive sweep hold back (data: {"message", "memory"}).
    "system.memory_changed",
    # The ladder's CPU level (core.cpu_level, T-146) turned busy or stopped
    # being busy; ``session`` is "". ``old``/``new`` are "ok" | "busy" |
    # "unknown" (unknown counts as ok: it never acts). While busy, automatic
    # starts wait ("Waits for CPU") after 30 s; while MindFlock's own sessions
    # are a meaningful part of the load, step 3 may propose moving the
    # session using the most CPU (half a core or more) after 3 min, and new
    # turns pause after 5 min, for at most 10 (data: {"level", "why", "cpu"}).
    "system.cpu_changed",
    # Sessions stayed HELD OFFLINE after the server restarted (core.held:
    # their agents died with it, and general.revive_on_start is off, so none
    # comes back until a person presses Start). Once per boot, after the
    # quiet window, only when there are any; ``session`` is "", ``new`` the
    # count (data: {"count", "titles", "detail"} — ``detail`` is "N sessions
    # stayed offline after the restart — press Start on the ones you need.").
    "system.sessions_held",
    # The sleep sweep put idle agents to sleep because memory read low
    # (core.sleep.announce_memory_sleep): ONE per pass, never per agent.
    # ``session`` is "", ``new`` the count (data: {"count", "titles",
    # "reason": "memory", "memory", "detail"} — ``detail`` is "Memory is low
    # (…), so 2 idle agents were put to sleep: a, b. They wake on your next
    # message.").
    "system.sessions_slept",
    # A memory episode ended (core.memory_episode): memory turned tight and
    # eased again; ONE per episode, after the fact, instead of a notice per
    # step. ``session`` is "", ``new`` the episode id (data: {"id",
    # "started", "ended", "peak", "slept": [title], "moved": [{"title",
    # "device", "label", "id", "line"}], "held": [title], "paused": [title],
    # "failed": [{"title", "device", "label", "why"}], "detail", "bell",
    # "lines", "undo"} — ``detail`` is "Memory was tight: moved search-index
    # to mac-mini and put 2 idle sessions to sleep"; ``bell`` false when
    # nothing was done). One bell entry, no toast.
    "system.memory_eased",
    # Ladder step 4 (core.turn_pause): a session's next automatic turn waits
    # because memory stays critical, or the CPU stays busy with load
    # MindFlock's own sessions are a meaningful part of; ONCE per session per
    # pause. ``session`` is the session (data: {"reason": "memory" | "cpu"
    # (memory when both hold), "titles": [title], "what":
    # "queue"|"mail"|"resume"|"route"|"autopilot"}). Counted by the memory
    # episode; no notice of its own.
    "system.turns_paused",
    # The pause ended (memory no longer reads critical and the CPU no longer
    # holds it: not busy, or its CPU pause ran its 10 min): everything that
    # waited goes on by itself. ``session`` is "" (data: {"reason":
    # "memory" | "cpu", "titles": [title], "since"}).
    "system.turns_resumed",
    # MindFlock restarted one of its own helpers (a shared MCP server) that
    # held far more memory than its kind needs with nothing running
    # (core.self_watch): said once, after the fact. ``session`` is "",
    # ``new`` the component id (data: {"at", "id", "action": "restarted",
    # "auto": true, "mb", "detail"} — ``detail`` is "Restarted the aws
    # shared server: it was holding 16.6 GB with nothing running.").
    "system.helper_restarted",
    # The auto-close sweep closed finished workers of one parent
    # (core.auto_close.announce): ONE per parent per pass. ``session`` is the
    # parent ("" when it is gone), ``new`` the count (data: {"parent",
    # "count", "titles", "entries": [{"title", "id"}], "detail"} — ``id`` the
    # Recently closed entry the toast's Undo reopens, ``detail`` "Closed 2
    # finished workers of lead: a, b.").
    "system.subsessions_closed",
    # The worktree garbage collector found a meaningful amount of leftover
    # worktrees that can go safely to Left over (core.worktree_gc_driver.maybe_notify,
    # cleanup.mode "ask"): ONE notice, again only after a collection and a new
    # pile. ``session`` is "", ``new`` the count (data: {"count", "bytes",
    # "detail"} — ``detail`` is "12 leftovers (31.2 GB) can go safely to
    # Left over: … Settings → Disk cleanup.").
    "system.cleanup_available",
    # Placement across your devices (core.placement_log, docs/placement.md):
    # one decision was made — a session placed, a move proposed / made /
    # undone / rolled back (data: the log row {"at", "kind", "session",
    # "device", "reason", ...}). For the Devices view and the toast.
    "placement.decision",
    # A running session was handed to another device (core.placement_handoff):
    # ``session`` is the old title, data: {"title", "device", "remote_title",
    # "auto", "undo": bool, "reason"}. The toast offers "Move it back".
    "placement.moved",
    # A move was proposed and waits for one confirmation (auto_move "ask"):
    # data: {"title", "device", "reason", "id"}.
    "placement.move_proposed",
    # A move a person asked for (Move to ›, core.move_wait) failed and the
    # session is still here: ``session`` is its title, data: {"title",
    # "device", "label", "error"}. The toast says why, with Try again.
    "placement.move_failed",
)

_HISTORY = 100  # envelopes kept for ?since= replay
_HOOK_TIMEOUT = 10.0  # seconds a user hook may run before it is killed


def _log_error(fmt: str, *args) -> None:
    if log.ErrorLog is not None:
        try:
            log.ErrorLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# User shell hooks (B3)
#
# ~/.mindflock/hooks/<event-name>/* and ~/.mindflock/hooks/all/* executables run
# on each event with MINDFLOCK_EVENT / MINDFLOCK_SESSION / MINDFLOCK_OLD /
# MINDFLOCK_NEW in the env and the full JSON envelope on stdin. Simple and
# language-agnostic (desktop notification on clarify, Slack ping on PR merge…).
# --------------------------------------------------------------------------- #
def _hooks_root() -> Path:
    env = os.environ.get("MINDFLOCK_HOOKS_DIR")
    if env is not None:
        return Path(env)
    from backend.config.config import GetConfigDir

    return Path(GetConfigDir()) / "hooks"


def hook_executables(event: str) -> List[Path]:
    """Executable files registered for ``event`` (its own dir, then ``all/``),
    each dir's entries in name order. Missing dirs are simply no hooks."""
    out: List[Path] = []
    try:
        root = _hooks_root()
    except OSError:  # no resolvable config dir: no hooks
        return out
    for sub in (event, "all"):
        if not sub:
            continue
        d = root / sub
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for n in names:
            p = d / n
            if p.is_file() and os.access(p, os.X_OK):
                out.append(p)
    return out


def _hook_argv(path: Path) -> List[str]:
    """How to start a hook: the file itself (its shebang picks the
    interpreter). Native Windows has no shebangs: an ``.exe``/``.bat``/
    ``.cmd``/``.com`` runs itself, a ``.ps1`` runs under PowerShell, anything
    else — a shell script, as on Linux — under Git for Windows' bash."""
    if not compat.IS_WINDOWS:
        return [str(path)]
    ext = path.suffix.lower()
    if ext in (".exe", ".com", ".bat", ".cmd"):
        return [str(path)]
    if ext == ".ps1":
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(path),
        ]
    return [compat.posix_shell(bash=True), str(path)]


async def _run_hook(path: Path, env: dict, payload: bytes) -> None:
    """Run one hook: envelope on stdin, 10s budget, failures logged not raised.

    The executable is spawned directly (no shell interpolation of the payload),
    so event fields can never be shell-injected into the hook invocation.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *_hook_argv(path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
        )
        try:
            await asyncio.wait_for(proc.communicate(payload), timeout=_HOOK_TIMEOUT)
        except asyncio.TimeoutError:
            proc.kill()
            _log_error("event hook %s timed out after %ss", str(path), _HOOK_TIMEOUT)
    except Exception as err:  # noqa: BLE001 — a broken hook must never surface
        _log_error("event hook %s failed: %v", str(path), err)


async def run_shell_hooks(envelope: dict) -> None:
    """Run every user hook registered for this envelope's event (awaitable form
    — the bus schedules this fire-and-forget; tests can await it directly).
    Settings › Experimental › Shell hooks folder turns them off (on by itself
    where hooks were already in use: core.experimental)."""
    paths = hook_executables(str(envelope.get("event") or ""))
    if not paths:
        return
    from backend.web.core import experimental

    if not experimental.is_on("shell-hooks"):
        return
    payload = json.dumps(envelope).encode("utf-8")
    env = {
        **os.environ,
        "MINDFLOCK_EVENT": str(envelope.get("event") or ""),
        "MINDFLOCK_SESSION": str(envelope.get("session") or ""),
        "MINDFLOCK_OLD": "" if envelope.get("old") is None else str(envelope["old"]),
        "MINDFLOCK_NEW": "" if envelope.get("new") is None else str(envelope["new"]),
    }
    await asyncio.gather(*(_run_hook(p, env, payload) for p in paths))


# --------------------------------------------------------------------------- #
# The bus (B1)
# --------------------------------------------------------------------------- #
class EventBus:
    """Thread-safe pub/sub with a replayable ring buffer of recent events."""

    def __init__(self, history: int = _HISTORY) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._ring: deque = deque(maxlen=history)
        self._subs: Dict[int, Callable[[dict], None]] = {}
        self._next_id = 0
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Event loop shell hooks are spawned on (the server's, via lifespan).
        Without one, hooks run on a throwaway daemon thread instead."""
        self._loop = loop

    def subscribe(self, callback: Callable[[dict], None]) -> Callable[[], None]:
        """Register ``callback(envelope)``; returns an unsubscribe callable.

        The callback runs synchronously on whatever thread emits — keep it tiny
        (the websocket subscriber just trampolines onto its loop)."""
        with self._lock:
            sid = self._next_id
            self._next_id += 1
            self._subs[sid] = callback

        def _unsubscribe() -> None:
            with self._lock:
                self._subs.pop(sid, None)

        return _unsubscribe

    def backlog(self, since: int = 0) -> List[dict]:
        """Buffered envelopes with ``seq > since`` (all of them for since=0)."""
        with self._lock:
            return [e for e in self._ring if e.get("seq", 0) > since]

    def emit(
        self,
        event: str,
        *,
        session: str = "",
        old=None,
        new=None,
        data: Optional[dict] = None,
    ) -> dict:
        """Publish one event; returns the sequenced envelope.

        Never raises: a failing subscriber or hook is logged and skipped, so
        emit() is safe to sprinkle through request handlers."""
        envelope = {
            "seq": 0,  # assigned under the lock below
            "event": event,
            "session": session,
            "old": old,
            "new": new,
            "ts": time.time(),
            "data": data or {},
        }
        with self._lock:
            self._seq += 1
            envelope["seq"] = self._seq
            self._ring.append(envelope)
            subs = list(self._subs.values())
        for cb in subs:
            try:
                cb(envelope)
            except (
                Exception
            ) as err:  # noqa: BLE001 — one bad subscriber can't stop the rest
                _log_error("event subscriber failed for %s: %v", event, err)
        self._dispatch_hooks(envelope)
        return envelope

    # --- shell-hook dispatch ------------------------------------------------ #
    def _dispatch_hooks(self, envelope: dict) -> None:
        """Fire-and-forget the user's shell hooks off the request path."""
        try:
            if not hook_executables(str(envelope.get("event") or "")):
                return  # cheap early-out: no hooks installed (the common case)
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            target = running or self._loop
            if target is not None and not target.is_closed():
                if running is target:
                    target.create_task(run_shell_hooks(envelope))
                else:
                    asyncio.run_coroutine_threadsafe(run_shell_hooks(envelope), target)
                return
            # No usable loop (bare sync context, e.g. unit tests / CLI): run the
            # hooks on a throwaway daemon thread with its own loop.
            threading.Thread(
                target=lambda: asyncio.run(run_shell_hooks(envelope)), daemon=True
            ).start()
        except Exception as err:  # noqa: BLE001 — hooks are best-effort
            _log_error(
                "event hook dispatch failed for %s: %v", envelope.get("event"), err
            )


# The process-wide bus every emitter/subscriber shares (mirrors ENGINE's
# module-singleton pattern in core.engine).
BUS = EventBus()


# --------------------------------------------------------------------------- #
# Last-known sessions snapshot (Addon API v2, roadmap B4)
#
# The /api/instances poll is where session state (status/activity/stage/tokens)
# is actually computed; it publishes its freshly built payload here so
# AppContext.sessions() can hand addons a read-only view WITHOUT duplicating
# that computation. Empty until the first poll after startup.
# --------------------------------------------------------------------------- #
_SESSIONS_LOCK = threading.Lock()
_SESSIONS_SNAPSHOT: List[dict] = []
#: Told (with nothing) when a published row's state or question changed.
#: Not the bus: a ``session.*`` event is news for a person, held back while
#: the server starts and silent when one question follows another. What is
#: built from the rows (core.decisions) has to look again either way.
_ROW_WATCHERS: List[Callable[[], None]] = []


def on_rows_changed(cb: Callable[[], None]) -> Callable[[], None]:
    """Call ``cb`` when a published row's state or question changes (from the
    publishing thread, so it must be quick). -> unsubscribe."""
    _ROW_WATCHERS.append(cb)

    def off() -> None:
        try:
            _ROW_WATCHERS.remove(cb)
        except ValueError:
            pass

    return off


def _row_state(row: dict) -> tuple:
    """What of a row can put a session on (or take it off) Needs you."""
    asking = row.get("asking")
    asking = asking if isinstance(asking, dict) else {}
    dialog = asking.get("dialog")
    dialog = dialog if isinstance(dialog, dict) else {}
    return (
        row.get("status"),
        row.get("activity"),
        row.get("stage"),
        asking.get("dialog_id") or dialog.get("id"),
        asking.get("seq"),
        asking.get("text") or dialog.get("question"),
    )


def _rows_changed() -> None:
    for cb in list(_ROW_WATCHERS):
        try:
            cb()
        except Exception:  # noqa: BLE001 (a watcher never breaks a publish)
            pass


def set_sessions_snapshot(sessions: List[dict]) -> None:
    """Publish the latest full ``/api/instances`` payload (the server's poll
    handler calls this on every list)."""
    global _SESSIONS_SNAPSHOT
    with _SESSIONS_LOCK:
        before = {s.get("title"): _row_state(s) for s in _SESSIONS_SNAPSHOT}
        _SESSIONS_SNAPSHOT = [dict(s) for s in sessions]
        changed = before != {s.get("title"): _row_state(s) for s in _SESSIONS_SNAPSHOT}
    if changed:
        _rows_changed()


def patch_session_snapshot(title: str, row: dict) -> None:
    """Replace ONE session's published row (append it if it wasn't there).

    :func:`sessions_snapshot` deliberately hands out copies, so a caller that
    recomputes a single session cannot otherwise reach the list ``GET
    /api/instances`` serves. Without this publish-through the UI flickers
    BACKWARDS: the on-demand fresh read says "pushed", then the next poll serves
    the tick's list, still saying "committed".

    This is a SECOND writer to a structure that had exactly one (the instances
    tick). Last writer wins, and the worst case is one row that is one tick
    stale — the same staleness the tick already has.
    """
    if not title:
        return
    changed = True
    with _SESSIONS_LOCK:
        for i, s in enumerate(_SESSIONS_SNAPSHOT):
            if s.get("title") == title:
                changed = _row_state(s) != _row_state(row)
                _SESSIONS_SNAPSHOT[i] = dict(row)
                break
        else:
            _SESSIONS_SNAPSHOT.append(dict(row))
    if changed:
        _rows_changed()


def drop_session_snapshot(titles) -> None:
    """Take ended sessions' rows out of the published snapshot.

    ``GET /api/instances`` serves the snapshot only while its titles match
    the registry, and otherwise rebuilds every row for every poll until the
    next tick. An end changes the registry by exactly these titles, so
    dropping them here keeps the cheap path: the first read after a close
    answers at once, without the closed session."""
    gone = {titles} if isinstance(titles, str) else set(titles or ())
    if not gone:
        return
    global _SESSIONS_SNAPSHOT
    with _SESSIONS_LOCK:
        _SESSIONS_SNAPSHOT = [
            s for s in _SESSIONS_SNAPSHOT if s.get("title") not in gone
        ]


def sessions_snapshot() -> List[dict]:
    """Copies of the last-known session dicts (mutating them affects nothing)."""
    with _SESSIONS_LOCK:
        return [dict(s) for s in _SESSIONS_SNAPSHOT]
