"""Everything MindFlock makes, who owns it, and what ends it — one table.

Why: on the owner's Mac on 2026-12-29 ``~/.mindflock`` held 26 GB (25 GB in
37 worktrees of workers closed long before), the temp dir held 1,995
``mindflock-test-extensions-*`` folders, 108 ``mf-presence-*`` and 82
``mf-create-queue-*``, and stores kept entries of sessions deleted months
ago. Each thing had been made by code that never said when it should go.

**The table** (:data:`THINGS`): every kind of file, folder, ref, tmux session
or process MindFlock creates, one :class:`Thing` each — where it lives (a
root and a glob under it), who owns it (a session, a move, the app, the
person, a test run, a preview), what ends it, its bound (age, count or
bytes) and the code that removes it. ``tests/unit/test_made_by_us.py`` scans
the source for every path built under the config home, ``~/.mindflock-
assistant`` and the temp dir and FAILS on one this table doesn't name; a
run test (``tests/integration/test_no_leftovers_run.py``) starts a scratch
server, creates, uses, messages, closes, reopens and deletes sessions and
fails on anything left that the table doesn't name with an end. A new
feature can't add garbage without saying here when it goes.

**The temp sweep** (:func:`sweep_temp`): what a process of ours left in the
temp dir when it crashed — a test run, a preview, a hand-off, a paste —
goes at the next start of the same kind of process, by our own prefixes
only (the table's ``sweep`` rows), and only when ALL hold:

* it is directly in the temp dir, a real folder or file of this user, not
  a symlink;
* it is older than its row's age (an mtime in the future — a clock that
  jumped — keeps it);
* the process that made it is gone: a name that carries a pid (``…-p<pid>-…``)
  needs that pid dead; a name with NO pid (most makers' ``mkdtemp`` prefix)
  is swept too, but only past its row's no-pid age (:meth:`Thing.nopid_age`:
  a move's 2 days, a preview's 3 days, any other 1 day); and no live process
  of this user has its working directory or an open file inside it (one
  ``lsof``, or ``/proc`` on Linux). When that can't be asked (no ``lsof``,
  no ``/proc``) nothing goes.

It runs only with ``cleanup.mode = auto`` (the default removes nothing
without a press: "List, one click"); ``MINDFLOCK_TEMP_SWEEP=0`` turns it off
too. Never raises.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import sys
import stat
import tempfile
import time
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

# Roots ---------------------------------------------------------------------
#: ``~/.mindflock`` (``GetConfigDir``, or ``$MINDFLOCK_HOME``).
HOME = "home"
#: ``~/.mindflock-assistant`` (``$MINDFLOCK_ASSISTANT_DIR``).
ASSISTANT = "assistant"
#: The temp dir (``tempfile.gettempdir()``, and ``/tmp`` for short paths).
TMP = "tmp"
#: Inside a repository MindFlock works in (branches, hidden refs, worktrees
#: an agent made under ``.claude/worktrees``).
REPO = "repo"
#: Live things: tmux sessions, helper processes, sockets.
LIVE = "live"
#: Files an agent CLI keeps in its own home (``~/.claude``): the CLI owns
#: them; listed so nobody wonders.
AGENT = "agent"

ROOTS = (HOME, ASSISTANT, TMP, REPO, LIVE, AGENT)

# Owners --------------------------------------------------------------------
SESSION = "session"
MOVE = "move"
APP = "app"
PERSON = "person"
TEST = "test run"
PREVIEW = "preview"
OWNERS = (SESSION, MOVE, APP, PERSON, TEST, PREVIEW)


@dataclass(frozen=True)
class Thing:
    """One kind of thing MindFlock makes."""

    root: str
    #: A glob under the root (one path segment; ``*`` matches any run).
    name: str
    #: What it holds, in plain words.
    what: str
    owner: str
    #: What ends it.
    end: str
    #: How big it can get: an age, a count or bytes ("one small file" for a
    #: setting that is rewritten whole).
    bound: str
    #: The code that removes or bounds it (``module.function``); "" only for
    #: a file the person owns or one ended by uninstall.
    by: str = ""
    #: Temp leftovers of a crashed process: :func:`sweep_temp` removes them
    #: this many seconds old at the next start (0: never swept).
    sweep: float = 0.0
    #: Not ended yet, and why (a known gap; the test pins how many there are).
    gap: str = ""
    #: A swept name that carries no pid (``-p<pid>-``, :func:`temp_name`):
    #: no live maker can be asked, so it goes only this many seconds old
    #: (and only when no process holds it). 0: the same age as ``sweep``.
    nopid: float = 0.0

    def nopid_age(self) -> float:
        """How old a swept name with no pid must be: decided per row."""
        if self.nopid:
            return self.nopid
        return NOPID_BY_OWNER.get(self.owner, self.sweep)


DAY = 86400.0
#: A swept name with no pid, by owner, when its row says nothing else:
#: a move may run for a day over a slow link (2 days), a preview kept up
#: with ``up --detach`` for days holds its folder but may sit idle (3
#: days); a session's or the app's helper folder lives for seconds, a test
#: run's for minutes (1 day). See :meth:`Thing.nopid_age`.
NOPID_BY_OWNER: Dict[str, float] = {
    MOVE: 2 * DAY,
    PREVIEW: 3 * DAY,
    SESSION: DAY,
    APP: DAY,
    TEST: DAY,
}

#: The default bound of a per-session store: dropped when the session goes.
_PER_SESSION = "one entry per session"
_SESSION_GONE = "the session's removal drops its entry"
_UNINSTALL = "mindflock uninstall --purge (it is a setting)"
_SMALL = "one small file, rewritten whole"


def _s(name, what, end=_SESSION_GONE, by="", bound=_PER_SESSION):
    return Thing(HOME, name, what, SESSION, end, bound, by)


def _a(name, what, end=_UNINSTALL, by="", bound=_SMALL, root=HOME):
    return Thing(root, name, what, APP, end, bound, by)


def _t(name, what, owner, end, by, sweep=DAY, bound="one per run, removed after"):
    return Thing(TMP, name, what, owner, end, bound, by, sweep)


_TEMP_END = "removed by the code that made it, right after use (with / finally)"
_TEST_END = "the test removes it; a crashed run's goes at the next run's sweep"
_SWEEP = "backend.web.core.made_by_us.sweep_temp"


def _test(name, what):
    return _t(name, what, TEST, _TEST_END, _SWEEP)


def _used(name, what, by, owner=SESSION):
    """A temp file or folder its own code removes right after use; a crash
    leaves it for the server's next start."""
    return _t(name, what, owner, _TEMP_END, by + " + " + _SWEEP)


THINGS: Tuple[Thing, ...] = (
    # ---- the config home: worktrees, clones and session folders ----------
    Thing(
        HOME,
        "worktrees",
        "each session's git worktree",
        SESSION,
        "a closed session's folder moves whole to held/ on a press (Remove,"
        " Put it away, Delete; by itself only under auto); Reopen brings it back",
        "one folder per open or recently closed session",
        "backend.web.core.finished_tidy_driver.tidy_pass"
        " + backend.web.core.worktree_gc.collect",
    ),
    Thing(
        HOME,
        "workspaces",
        "session clones and per-repo base clones",
        SESSION,
        "a session's clone goes with it; base clones are shared and stay",
        "one clone per session + one base clone per repository",
        "backend.session.provisioned.ProvisionedCloneWorktree.Cleanup"
        " + backend.web.core.worktree_gc.collect",
    ),
    Thing(
        HOME,
        "general",
        "the folder of each General session",
        SESSION,
        "swept when unused for cleanup.after_days (auto mode)",
        "one folder per General session",
        "backend.web.core.worktree_gc_driver.sweep_general",
    ),
    Thing(
        HOME,
        "worktrees_created.jsonl",
        "which worktrees and branches MindFlock" " made",
        APP,
        "a line goes when its worktree is collected, or at Forget it"
        " once its branch is gone too; it is the proof a branch is"
        " MindFlock's",
        "one line per worktree made",
        "backend.session.git.created.forget_records",
    ),
    Thing(
        HOME,
        "held",
        "folders that went, each moved whole by one rename (core/holding.py)",
        PERSON,
        "never by itself: Put back moves one back; Move to Trash, pressed by"
        " the owner in Left over, moves it whole into the system's Trash",
        "one folder per folder removed, put away, cleared or deleted",
        "backend.web.core.holding.empty",
    ),
    Thing(
        HOME,
        "kept-work",
        "work saved before a folder went: patches, ignored" " files, tidied/<id>",
        PERSON,
        "tidied/<id> goes when its session is reopened or forgotten; the rest"
        " is the person's saved work and never goes by itself",
        "only what a removal saved",
        "backend.web.core.finished_tidy.forget",
    ),
    # ---- per-session stores (keyed by title or tmux name) ----------------
    _s(
        "state.json",
        "the engine's sessions",
        "a Delete drops its session;" " tombstones go after 24 h",
        "backend.web.core.engine._prune_tombstones",
    ),
    Thing(
        HOME,
        "state.json*",
        "state.json's lock and safety copies",
        APP,
        "the lock is one empty file; the newest 5 copies of a state.json that"
        " didn't parse are kept; a newer MindFlock's state.json.newer-* is"
        " never removed (it may be the only copy of its sessions)",
        "5 copies + each newer MindFlock's state",
        "backend.web.core.made_by_us.tidy_home",
    ),
    Thing(
        HOME,
        "backups",
        "hourly copies of state.json",
        APP,
        "the newest 5 are kept",
        "5 copies",
        "backend.web.core.state_backup.snapshot",
    ),
    _s(
        "recently_closed.json",
        "closed sessions, for Reopen and Undo",
        "Reopen or Forget; a deleted session's entry goes past the newest 200"
        " once a week old",
        "backend.web.core.recently_closed.remove"
        " + backend.web.core.recently_closed.cap_wiped",
        bound="one per closed session; 200 deleted (older than a week)",
    ),
    _s(
        "teardowns.json",
        "ends of sessions still in progress",
        "dropped when the teardown finishes; a failed one is shown until"
        " retried or dismissed",
        "backend.web.core.session_teardown._journal_drop",
    ),
    _s("asking.json", "dismissed questions", by="backend.web.core.asking.forget"),
    _s("auto_close.json", "Keep open marks", by="backend.web.core.auto_close.forget"),
    _s("autopilot.json", "autopilot runs", by="backend.web.core.autopilot.disarm"),
    _s(
        "budget_overrides.json",
        "raised cost caps",
        by="backend.web.core.budget._forget_budget",
    ),
    _s("held.json", "sessions held after a crash", by="backend.web.core.held.drop"),
    _s(
        "launch_queue.json",
        "launches waiting for memory",
        by="backend.web.core.launch_gate.cancel",
    ),
    _s(
        "limit_holds.json",
        "usage-limit holds",
        by="backend.web.core.limit_holds.restore",
    ),
    _s(
        "limit_switch.json",
        "account switches",
        by="backend.web.core.limit_switch._tidy",
    ),
    _s(
        "long_commands.json",
        "long commands already said",
        "goes when the" " process is gone",
        "backend.web.core.long_commands.Watch.forget_gone",
    ),
    _s(
        "mailbox.json",
        "messages between sessions",
        by="backend.web.core.mailbox.drop" " + backend.web.core.mailbox.prune",
        bound="500 messages, 1 MB per box",
    ),
    _s("ports.json", "dev port blocks", by="backend.web.core.ports.release"),
    _s("pr_watch.json", "PR watches", by="backend.web.core.pr_watch.tick"),
    _s(
        "prompt_queues.json", "queued prompts", by="backend.web.core.prompt_queue.prune"
    ),
    _s(
        "quiet_sessions.json",
        "check sessions hidden from the rail",
        by="backend.web.core.quiet_sessions.drop",
    ),
    _s("session_aliases.json", "tab names", by="backend.web.core.aliases.drop"),
    _s(
        "session_hidden.json",
        "sessions a feature hides",
        by="backend.web.core.hidden_sessions.drop",
    ),
    _s(
        "session_owner.json",
        "who drives a session",
        by="backend.web.core.ownership.drop",
    ),
    _s(
        "session_person.json",
        "who started a session",
        by="backend.web.core.person_sessions.drop",
    ),
    _s(
        "session_renamed_from.json",
        "old titles of renamed sessions",
        by="backend.web.core.rename.prune",
    ),
    _s(
        "session_shared_branch.json",
        "sessions on someone's branch",
        by="backend.web.core.shared_branch.drop",
    ),
    _s(
        "session-purposes.json",
        "one-line purpose per session",
        "unseen for" " 7 days",
        "backend.web.core.session_purpose._load_locked",
    ),
    _s("sleeping.json", "sleeping sessions", by="backend.web.core.sleep.drop"),
    _s(
        "start_seeds.json",
        "first prompts kept for a start retry",
        "7 days, or" " the session gone",
        "backend.web.core.start_guard.prune",
    ),
    _s(
        "tracker_claims.json",
        "tickets a session claimed",
        by="backend.ticket_ingestion.tracker_claims.release",
    ),
    _s(
        "job_expectations.json",
        "how long background jobs should take",
        "a job" " unseen for a day",
        "backend.providers.claude_background._save_store",
    ),
    _s(
        "finished_children.json",
        "finished workers on a lead's Thread",
        "goes" " with the lead; 50 per lead, 200 leads",
        "backend.web.core.finished_children.forget_parent",
    ),
    _s(
        "worker_order.json",
        "each lead's worker order",
        "goes once the lead and" " its workers are gone",
        "backend.web.core.worker_order_driver._pass_sync",
    ),
    _s(
        "work_open.json",
        "open work per session branch",
        "done items after" " 7 days, 500 at most",
        "backend.web.core.work_open_driver._prune",
    ),
    _s(
        "overlap_orders.json",
        "who-goes-first orders",
        "14 days, 2 once sent",
        "backend.web.core.overlap._prune_locked",
    ),
    _s(
        "remote_origin.json",
        "which device started a session",
        "60 / 14 days",
        "backend.web.core.remote_origin.note_created",
    ),
    _s(
        "move_wait.json",
        "moves waiting to run",
        "the session gone, or 6 h" " after a failure",
        "backend.web.core.move_wait._drop",
    ),
    Thing(
        HOME,
        "fair_share.json",
        "sessions the person pinned never to slow" " down",
        PERSON,
        "the person unpins",
        "one per pin",
        "backend.web.core.fair_share.set_pinned",
    ),
    _s("review_notes.json", "review notes", by="backend.web.core.review_notes.drop"),
    _s(
        "setup_trust.json",
        "approved setup scripts, untrusted-folder marks",
        "capped per repository; a session's mark goes with it",
        "backend.web.core.setup_trust.session_gone",
        bound="50 per repo, 500 marks",
    ),
    _s(
        "tree_guard",
        "launch decisions per untrusted folder",
        "a session's go" " with its Kill",
        "backend.providers.tree_guard.forget",
    ),
    _s(
        "scrollback",
        "saved terminal scrollback",
        "dropped with the session;" " orphans after 14 days",
        "backend.web.core.scrollback_store.drop_title"
        " + backend.web.core.scrollback_store.prune",
        bound="512 KB per session",
    ),
    _s(
        "run",
        "per-session MCP files, slots, the shared-MCP bridge's state",
        "a session's MCP file goes with it; bridge logs are trimmed",
        "backend.providers.mcp_attach.forget + backend.web.core.made_by_us.tidy_home",
    ),
    _s(
        "agent_cli",
        "memory between `mindflock agent` calls",
        "a file untouched" " for 2 days (its entries expire then)",
        "backend.web.core.made_by_us.tidy_home",
    ),
    Thing(
        HOME,
        "epics",
        "an empty claim per epic whose lead started",
        APP,
        "kept: it is what stops an automatic start repeating an epic",
        "one tiny file per epic",
        "",
        gap="it is the record that an epic"
        " started once; removing it would start the epic again",
    ),
    _s(
        "flights",
        "routes and their plans",
        "an unfinished route ends with its" " session; 200 finished kept",
        "backend.web.core.flights.prune" " + backend.web.core.flights._keep_finished",
    ),
    _s(
        "runs",
        "team runs",
        "finished runs archived after 30 days, archives" " removed after 180",
        "backend.web.core.team_runs.archive_old"
        " + backend.web.core.made_by_us.tidy_home",
    ),
    _s(
        "disk_ledger.json",
        "what agents left in the temp dir",
        "30 days after" " gone; 300 log lines",
        "backend.web.core.disk_ledger.observe_paths",
    ),
    Thing(
        HOME,
        "phone_push.json",
        "paired phones' live activities",
        APP,
        "a phone's record goes when it is unpaired",
        "one per phone",
        "backend.web.core.push_pairs.delete",
    ),
    _s(
        "placement_gate.json",
        "starts not to offer again",
        "each mark expires",
        "backend.web.core.placement_store.save_gate_declined",
    ),
    # ---- moves between computers -----------------------------------------
    Thing(
        HOME,
        "inbox",
        "files and bundles received from another computer",
        MOVE,
        "14 days after arrival when no session uses it; unfinished ones after" " 6 h",
        "the inbox quota",
        "backend.web.core.inbox.prune" " + backend.web.core.inbox.prune_partials",
    ),
    Thing(
        HOME,
        "placement_*",
        "moves: sent, received, recent, unsettled",
        MOVE,
        "each record expires (15 min to 30 days)",
        "500 at most",
        "backend.web.core.placement_handoff._expire_keep"
        " + backend.web.core.placement_moves._clean_done"
        " + backend.web.core.placement_apply.settle_once"
        " + backend.web.core.spawn_intent._place_prune",
    ),
    Thing(
        HOME,
        "placement.json",
        "this computer's placement settings",
        APP,
        _UNINSTALL,
        _SMALL,
        "backend.web.core.placement_store.clean",
    ),
    Thing(
        HOME,
        "placement_log.jsonl",
        "placement decisions",
        APP,
        "the last 500" " lines kept",
        "500 lines",
        "backend.web.core.placement_log._trim",
    ),
    Thing(
        HOME,
        "peer",
        "peer links and shared folders",
        APP,
        "a link's files go" " when it is unlinked; a share when unshared",
        "per link",
        "backend.peer.service.PeerService.unlink",
    ),
    # ---- the app's own -----------------------------------------------------
    _a("config.json", "app settings"),
    _a("settings.json", "the person's settings"),
    _a("install.json", "how the engine was installed"),
    _a("session_key.secret", "the per-install key of session routes"),
    _a("clean_stop.json", "an orderly stop's stamp"),
    _a("fleet_update.json", "the current fleet update"),
    _a("update.json", "self-update progress"),
    _a("update.sh", "the generated installer"),
    _a("engine_swap.py", "the engine swap script (Windows)"),
    _a("update_announced.json", "the last update announced"),
    _a(
        "update_auto.json",
        "failed automatic updates",
        "6 h",
        "backend.web.core.update_watch._save_book",
    ),
    _a(
        "card-stories.json",
        "the helper model's paragraph for each Needs you card, kept so a"
        " restart asks the model nothing",
        "an entry older than 14 days is dropped each time the file is read"
        " (at the first list after a start) and written; the file goes with"
        " the home",
        "backend.web.core.decisions_story._load + backend.web.core.decisions_story._save",
        bound="one entry per explained card, at most 400",
    ),
    _a(
        "update.log",
        "the installer's output",
        "trimmed to its last 1 MB past" " 8 MB",
        "backend.web.core.made_by_us.tidy_home",
        bound="8 MB",
    ),
    _a(
        "logs",
        "serve.log, stacks.log, service.log",
        "each trimmed to its last" " 1 MB past 8 MB",
        "backend.web.core.made_by_us.tidy_home",
        bound="8 MB a log",
    ),
    _a("rename_migration.json", "the last alias migration"),
    _a("window_refresh.json", "window refresh settings"),
    _a("window", "the usage-window keepalive's folder", bound="one per agent CLI"),
    _a("turn_pause.json", "pause new turns"),
    _a(
        "home.json",
        "Home's thread: what was typed there and its legs",
        "each entry 30 days after its last change",
        "backend.web.core.home._trim",
        bound="300 entries a page",
    ),
    _a(
        "home_pending.json",
        "Home entries this computer sent while the home was away",
        "each once the home took it",
        "backend.web.core.home",
    ),
    _a(
        "hand_edits.json",
        "lines a person edited by hand in the file view, waiting to be told to the agent",
        "each once told to the agent, or 7 days old; all with its session's delete",
        "backend.web.core.hand_edits.forget",
        bound="50 a session",
    ),
    _a(
        "kept_sentences.json",
        "messages that may not have reached the agent, kept for Send again",
        "each by Send again or It arrived; all with its session's delete",
        "backend.web.core.send_outcome.forget_kept",
        bound="20 a session",
    ),
    _a(
        "session_tickets.json",
        "the ticket each session started from, and where it stands",
        "with its session's delete",
        "backend.web.core.session_tickets.forget",
        bound="one entry a session",
    ),
    _a(
        "start_right.json",
        "Start right's notes per repository",
        "the oldest past 200",
        "backend.web.core.start_right.keep_notes",
        bound="200 notes",
    ),
    Thing(
        HOME,
        "projects.json",
        "the person's projects: their finish lines and who belongs (synced)",
        PERSON,
        "the person deletes a project (a gone~ marker stays, at most 2000)",
        "200 projects",
    ),
    _a(
        "session_topics.json",
        "what came up in each session",
        "14 days after its close; with its delete",
        "backend.web.core.session_topics",
    ),
    _a(
        "profile_home.json",
        "per-machine account options",
        by="backend.providers.profile_home.mark_cooling",
    ),
    _a(
        "model-spent.json",
        "models a plan has used up",
        "until their reset",
        "backend.providers.model_spent._load",
    ),
    _a("pipeline.lock", "the ticket pipeline's lock"),
    _a(
        "finished_tidy.lock",
        "the lock every server on this home takes before it tidies a closed"
        " session's folder or puts one back (empty)",
    ),
    _a("dbclient", "installed database drivers"),
    _a("devices_anywhere", "the anywhere tunnel's state"),
    _a("guest_tunnel", "the guest tunnel's state"),
    _a(
        "voice",
        "installed voice packages",
        "removed with the voice packages",
        "backend.web.core.self_update.forget_voice_packages",
        bound="the models installed",
    ),
    _a(
        "answers.json",
        "answers given to cards",
        "30 days, 500 kept",
        "backend.web.core.needs_you.record",
    ),
    _a(
        "away.json",
        "time away and what landed",
        "3 days, 500 kept",
        "backend.web.core.away.note_landed",
    ),
    _a(
        "carry.json",
        "where looks-good carries",
        "30 days",
        "backend.web.core.carry.set_card",
    ),
    _a(
        "decisions.json",
        "cards left closed",
        "14 days",
        "backend.web.core.decisions.dismiss",
    ),
    _a(
        "needs_you_expiry.json",
        "cards that left Needs you by themselves",
        "90 days, 2000 kept",
        "backend.web.core.needs_you_expiry._save",
    ),
    _a(
        "deliverables.json",
        "finished work that passed, for its project",
        "90 days, 1000 kept",
        "backend.web.core.deliverables._save",
    ),
    _a(
        "danger_list.json",
        "the danger list: permissions never answered by MindFlock itself",
        "until you change it",
        "backend.web.core.danger_list.save",
    ),
    _a(
        "auto_answers.json",
        "permissions MindFlock answered Yes by itself, per session",
        "30 days, 200 per session, 500 sessions",
        "backend.web.core.auto_answer._save",
    ),
    _a(
        "disk_ledger_sizes.json",
        "folder sizes",
        "only current items kept",
        "backend.web.core.worktree_gc.measure_sizes",
    ),
    _a(
        "worktree_gc.json",
        "the cleanup report",
        "500 dismissed kept",
        "backend.web.core.worktree_gc_driver.dismiss",
    ),
    _a(
        "worktree_gc_fetch.json",
        "last fetch per repository",
        bound="one line per repository",
    ),
    _a(
        "left_running.json",
        "what a closed session left running that wasn't ended",
        "a row goes when its process ends",
        "backend.web.core.session_reap.left_running",
        bound="200 rows",
    ),
    _a(
        "worktree_gc_sizes.json",
        "measured sizes",
        "only current folders kept",
        "backend.web.core.worktree_gc.SizeCache.save",
    ),
    _a(
        "job_usage.json",
        "cost of scheduled jobs",
        "50 runs per job",
        "backend.web.core.job_usage._finish",
        bound="50 runs per job",
    ),
    _a("template_runs.json", "runs per template", bound="20 runs per template"),
    _a(
        "*.json.lock",
        "a store's lock file, beside it (empty)",
        bound="one per" " store, 0 bytes",
    ),
    _a("*.json.bak", "a store's one backup copy, beside it", bound="one per" " store"),
    _a(
        "memory_episodes.json",
        "memory-pressure episodes",
        "20 kept",
        "backend.web.core.memory_episode.Episodes._close_locked",
    ),
    _a("ntfy_recent.json", "pushes just sent", "60 s", "backend.web.core.ntfy._claim"),
    _a(
        "phones.json",
        "paired phones",
        "50 phones, 200 revoked",
        "backend.web.core.mobile_access._add_phone",
    ),
    _a(
        "remote_devices.json",
        "tokens of linked computers",
        "forgotten on" " disconnect",
        "backend.web.core.remote.forget_device",
    ),
    _a(
        "rework.jsonl",
        "sent-back verdicts",
        "180 days",
        "backend.web.core.rework.append",
    ),
    _a(
        "router.json",
        "the prompt router's history",
        "200 items",
        "backend.web.core.prompt_router.record",
    ),
    _a(
        "self_watch.json",
        "MindFlock's own memory budgets",
        "24 h",
        "backend.web.core.self_watch._prune",
    ),
    _a(
        "session-search",
        "the transcript search index",
        "rows of gone" " transcripts drop; 512 MB at most",
        "backend.web.core.session_search.refresh",
        bound="512 MB",
    ),
    _a(
        "unattended.json",
        "unattended-run alerts",
        "14 / 90 days, 300 kept",
        "backend.web.core.unattended._save",
    ),
    _a(
        "unattended_stopped.json",
        "runs the person stopped",
        "12 h",
        "backend.web.core.unattended.load_stops",
    ),
    _a(
        "usage_optimizer.jsonl",
        "usage samples",
        "35 days",
        "backend.web.addons.jsonl_store.Tail.maybe_compact",
    ),
    _a(
        "workflow_optimizer.jsonl",
        "workflow samples",
        "100 days",
        "backend.web.addons.jsonl_store.Tail.maybe_compact",
    ),
    _a(
        "reports",
        "bug reports saved when Downloads isn't writable",
        "90 days",
        "backend.web.core.made_by_us.tidy_home",
        bound="90 days",
    ),
    # ---- the person's own -------------------------------------------------
    Thing(
        HOME,
        "accounts",
        "a CLI config folder per account",
        PERSON,
        "the person removes the account",
        "one per account",
    ),
    Thing(
        HOME, "extensions", "the person's extensions", PERSON, "the person", "theirs"
    ),
    Thing(HOME, "hooks", "the person's event hooks", PERSON, "the person", "theirs"),
    Thing(
        HOME,
        "hub",
        "Shared files",
        PERSON,
        "unpinned items after 14 days," " removed ones after 10 min",
        "300 items",
        "backend.web.core.hub.prune",
    ),
    Thing(
        HOME,
        "pastes",
        "pasted screenshots",
        PERSON,
        "the newest 10 are kept",
        "10 files",
        "backend.web.core.uploads._prune_pastes",
    ),
    Thing(
        HOME,
        "dbclient.json",
        "database connections",
        PERSON,
        "the person",
        "theirs",
        "backend.web.addons.dbclient.store.delete_profile",
    ),
    Thing(
        HOME,
        "favorites.json",
        "starred sessions",
        PERSON,
        "un-starring",
        "theirs",
        "backend.web.core.favorites.set_favorite",
    ),
    Thing(
        HOME,
        "feedback_drafts.json",
        "unsent feedback",
        PERSON,
        "20 kept",
        "20",
        "backend.web.core.feedback.add_draft",
    ),
    Thing(
        HOME,
        "followups.json",
        "follow-ups",
        PERSON,
        "the person deletes them",
        "theirs",
        "backend.web.addons.followup.store.delete",
    ),
    Thing(
        HOME,
        "ideas.json",
        "the idea backlog",
        PERSON,
        "the person",
        "500",
        "backend.web.core.idea_backlog.delete",
    ),
    Thing(
        HOME,
        "couldnt_do.json",
        "work an agent couldn't finish",
        PERSON,
        "the person drops it",
        "theirs",
    ),
    Thing(
        HOME,
        "guest_links.json",
        "guest links",
        PERSON,
        "revoked by the person",
        "theirs",
        "backend.web.core.guests.revoke",
    ),
    Thing(
        HOME,
        "red_zones.json",
        "fenced paths",
        PERSON,
        "a worktree's go with" " it; 50 log lines",
        "theirs",
        "backend.config.red_zones.forget_worktree",
    ),
    Thing(
        HOME,
        "session_templates.json",
        "saved templates",
        PERSON,
        "100 kept",
        "100",
        "backend.web.addons.templates.save_template",
    ),
    Thing(
        HOME,
        "ssh_devices.json",
        "SSH computers",
        PERSON,
        "the person removes" " one",
        "theirs",
        "backend.web.core.ssh_device.remove",
    ),
    Thing(
        HOME,
        "test_plans.json",
        "test plans",
        PERSON,
        "200 plans, 20 runs each",
        "200",
        "backend.web.core.test_plans.prune",
    ),
    Thing(
        HOME,
        "user_guards.json",
        "the person's guards",
        PERSON,
        "the person",
        "32",
        "backend.web.core.user_guards.save",
    ),
    # ---- ~/.mindflock-assistant -------------------------------------------
    Thing(
        ASSISTANT,
        ".activity-markers",
        "hook state and last reply per tmux" " session",
        SESSION,
        "7 days after its session is gone",
        "500 per pass",
        "backend.web.core.marker_sweep.sweep",
    ),
    Thing(
        ASSISTANT,
        ".exit-markers",
        "how an agent's last run ended",
        SESSION,
        "7 days after its session is gone",
        "a few files per session",
        "backend.web.core.marker_sweep.sweep_named",
    ),
    Thing(
        ASSISTANT,
        ".seed-prompts",
        "the first prompt per session",
        SESSION,
        "7 days after its session is gone",
        "one file per session",
        "backend.web.core.marker_sweep.sweep_named",
    ),
    Thing(
        ASSISTANT,
        ".thread-markers",
        "conversation ids per session",
        SESSION,
        "kept: Reopen of a closed session reads them",
        "a few hundred bytes" " per session name; 500 history lines",
        "",
        gap="Reopen of a closed session needs them, and no record says yet"
        " when the last Reopen is impossible",
    ),
    Thing(
        ASSISTANT,
        ".tool-feed",
        "tool calls per session",
        SESSION,
        "dropped with the session; orphans after a day",
        "2 MB per session",
        "backend.web.core.red_zone_monitor.drop_feed",
    ),
    Thing(
        ASSISTANT,
        ".red-zones",
        "fence guard files",
        SESSION,
        "a day after" " their folder is gone",
        "one per folder",
        "backend.config.red_zones.gc_guards",
    ),
    Thing(
        ASSISTANT,
        ".mindflock_pastes",
        "pasted screenshots",
        PERSON,
        "the newest 10 kept",
        "10",
        "backend.web.core.uploads._prune_pastes",
    ),
    Thing(
        ASSISTANT,
        "prompts",
        "ticket pipeline prompts",
        SESSION,
        "an hour",
        "an hour's",
        "backend.ticket_ingestion.claude_runner._prune_old_prompts",
    ),
    Thing(
        ASSISTANT,
        "providers",
        "the person's agent CLI definitions",
        PERSON,
        "the person",
        "theirs",
        "backend.web.core.sync_stores.providers_delete",
    ),
    Thing(
        ASSISTANT,
        "todos.json",
        "the to-do list",
        PERSON,
        "done items move" " to history after 7 days",
        "theirs",
        "backend.web.addons.todo.store.archive_now",
    ),
    Thing(
        ASSISTANT,
        "todos-history.json",
        "done to-dos",
        PERSON,
        "2000 kept",
        "2000",
        "backend.web.addons.todo.store.archive_now",
    ),
    Thing(
        ASSISTANT,
        "review.json",
        "Ready to check cards (they outlive the" " session on purpose)",
        PERSON,
        "closed cards after a while; a cap",
        "a fixed number of cards",
        "backend.web.addons.todo.review._prune",
    ),
    Thing(
        ASSISTANT,
        "usage-history*.json",
        "tokens and cost per day",
        APP,
        "a year",
        "366 days",
        "backend.providers.usage_history._compute",
    ),
    Thing(ASSISTANT, "pricing.json", "model prices", APP, _UNINSTALL, _SMALL),
    Thing(
        ASSISTANT, "CLAUDE.md", "the Assistant's agent file", APP, _UNINSTALL, _SMALL
    ),
    Thing(
        ASSISTANT,
        "user_instructions.md",
        "the person's Assistant" " instructions",
        PERSON,
        "the person",
        "theirs",
    ),
    Thing(ASSISTANT, "scroll-speed", "terminal wheel speed", APP, _UNINSTALL, _SMALL),
    Thing(
        ASSISTANT,
        "oneshot",
        "an empty folder one-shot calls run in",
        APP,
        _UNINSTALL,
        "empty",
    ),
    # ---- the temp dir: the app's own, removed right after use ------------
    _used(
        "mf-conversation-*",
        "a conversation being moved",
        "backend.web.core.session_handoff.send_conversation",
        MOVE,
    ),
    _used(
        "mf-pin-*",
        "copies of a folder's git index while its work is pinned",
        "backend.web.core.work_pin.snapshot",
    ),
    _used(
        "mf-proof-*",
        "a scratch git index that proves a saved patch before work is thrown away",
        "backend.web.core.worktree_gc.tree_after_patch",
    ),
    _used(
        "mf-home-ix-*",
        "a returning session's scratch git index",
        "backend.web.core.come_home._tree_after",
        MOVE,
    ),
    _used(
        "mf-home-*",
        "a returning session's bundle",
        "backend.web.core.come_home._import",
        MOVE,
    ),
    _used(
        "mf-handoff-*",
        "a move's git index and bundle",
        "backend.web.core.placement_handoff.snapshot",
        MOVE,
    ),
    _used(
        "mf-send-*",
        "a sent session's bundle",
        "backend.web.core.send_session._send_bundle",
        MOVE,
    ),
    _used("mf-sbx-*", "the sandbox self-test", "backend.peer.seatbelt.available", APP),
    _used(
        "mf-shipped-*",
        "a shipped-content check's git index",
        "backend.web.core.test_plans.probe_content_shipped",
    ),
    _used(
        "mindflock-carry-*",
        "carried changes' git index",
        "backend.session.git.carry.snapshot_changes",
    ),
    _used(
        "mindflock-clip-*",
        "an audio clip being transcribed",
        "backend.web.core.speech._temp_clip",
        APP,
    ),
    _used("mindflock-drvfs-*", "a WSL drive helper", "backend.wsl_drvfs.install", APP),
    _used(
        "mindflock-gc-*",
        "cleanup's scratch git index and size lists",
        "backend.web.core.worktree_gc._walk_find",
        APP,
    ),
    _used(
        "mindflock-index-*",
        "a diff's git index",
        "backend.session.git.diff.scratch_index_env",
    ),
    _used(
        "mindflock-keep-*",
        "the private git index a Rewind or PR refresh keeps a checkout with",
        "backend.web.core.holding.keep_worktree",
    ),
    _used(
        "mindflock-note-*",
        "the private folder a held worktree's note is pointed into before git removes it",
        "backend.web.core.holding._forget_note",
    ),
    _used(
        "mindflock-putback-*",
        "the private git index an aborted rebase or merge compares the checkout with its keep in",
        "backend.web.core.holding.put_back_kept",
    ),
    _used(
        "mindflock-staged-*",
        "the copy of a forgotten worktree's index its staged files are kept from",
        "backend.web.core.holding._pin_staged",
    ),
    _used(
        "mindflock-paste-*",
        "text pasted into a terminal",
        "backend.web.core.agent_sessions._paste_into",
    ),
    _used(
        "mindflock-say-*",
        "spoken text (macOS)",
        "backend.web.core.speech_system._mac_speak",
        APP,
    ),
    Thing(
        TMP,
        "mindflock-self_watch.json",
        "self-watch's record under tests",
        TEST,
        "one file, rewritten",
        _SMALL,
        "backend.web.core.self_watch._prune",
    ),
    # ---- the temp dir: previews and tests --------------------------------
    _t(
        "mfpv-*",
        "a UI preview's scratch home",
        PREVIEW,
        "the preview's stop;" " a crashed one's at the next preview",
        _SWEEP,
    ),
    _t(
        "mindflock-preview-*",
        "a UI preview's run folder",
        PREVIEW,
        "the" " preview's stop; a crashed one's at the next preview",
        _SWEEP,
    ),
    _t(
        "stub-ran-*",
        "the preview stub agent's 'it ran' mark",
        PREVIEW,
        "goes" " with the preview's own temp dir; a crashed one's at the next preview",
        _SWEEP,
    ),
    _test("mindflock-test-extensions-*", "the test run's empty extensions folder"),
    _test("mf-create-queue-*", "a test folder"),
    _test("mf-check-*", "scripts/check.py's run folder (it removes it when done)"),
    _test("mf-presence-*", "the desktop app's tray test folder"),
    Thing(
        TMP,
        "mindflock.log*",
        "the engine's own log",
        APP,
        "rotated at 5 MB" " (MINDFLOCK_LOG_MAX_BYTES), one older copy kept",
        "10 MB",
        "backend.log._rotate",
    ),
    _test("mf-fair-share-smoke-*", "a smoke script's folder"),
    _test("mft????????", "a test's short tmux socket folder"),
    _test("mftt????????", "a test's short tmux socket folder"),
    _test("mfh????????", "a test's short folder"),
    _test("mfha????????", "a test's short folder"),
    _test("mfho????????", "a test's short folder"),
    _test("mfhr*", "a script's short folder"),
    _test("mfdw????????", "a test's short folder"),
    _test("mfsl????????", "a test's short folder"),
    _test("mfp????????", "a test's short folder"),
    _test("mfrp????????", "a test's short tmux folder"),
    _test("mfk-ipc-*", "a test's IPC folder"),
    _test("mfmp-*", "the move pair test's run"),
    _test("mfmx-*", "the move test's run"),
    _test("mfca-*", "a placement test's run"),
    _test("mfpp-*", "a placement test's run"),
    _test("mfrl-*", "a test's run"),
    _test("mfup-*", "the update rehearsal's run"),
    _test("mfsoak-*", "the soak script's run"),
    _test("ears-bench-*", "the voice-command bench's settings file"),
    _test("voice-bench-*", "the voice bench's settings file"),
    _test("mfqa-run-*", "the press-everything run"),
    _test("mfe2e-*", "an end-to-end test's tmux folder"),
    _test("mflr-run-*", "an end-to-end round's run"),
    _test("mfr8-run-*", "an end-to-end round's run"),
    _test("mfa11y-run-*", "the accessibility run"),
    _test("mfplan-run-*", "the plan card run"),
    _test("mfnl-*", "the no-leftovers run test's scratch"),
    _test("route-eval-*", "the route evaluation's run"),
    Thing(
        TMP,
        "tmux-*",
        "tmux's own socket folder",
        TEST,
        "tmux's",
        "one per user",
        "",
        gap="tmux's own; not ours to remove",
    ),
    Thing(
        TMP,
        "tmp*",
        "a Python temp file with no prefix",
        TEST,
        _TEMP_END,
        "removed by its with-block",
        "",
        gap="no prefix: it can't be told" " from anyone else's, so it is never swept",
    ),
    Thing(
        TMP,
        "orig.jsonl",
        "a test fixture's file",
        TEST,
        "the test's tmp_path",
        "one file",
        "",
        gap="a test writes it inside its own tmp_path",
    ),
    # ---- repositories ------------------------------------------------------
    Thing(
        REPO,
        "refs/heads/<session branch>",
        "a session's branch",
        SESSION,
        "an agent's branch, merged, its session gone: pinned 30 days by a"
        " hidden ref, then gone",
        "one per session",
        "backend.web.core.branch_tidy.tidy_repo",
    ),
    Thing(
        REPO,
        "refs/mindflock/merged/*",
        "a removed merged branch's pin",
        APP,
        "30 days",
        "one per removed branch",
        "backend.web.core.branch_tidy.tidy_repo",
    ),
    Thing(
        REPO,
        "refs/mindflock/tidied/*",
        "a tidied folder's HEAD",
        SESSION,
        "its session reopened or forgotten",
        "one per tidied folder",
        "backend.web.core.finished_tidy.forget",
    ),
    Thing(
        REPO,
        "refs/mindflock/landed/*",
        "commits whose work landed",
        SESSION,
        "kept with the tidied ref",
        "one per landed commit",
        "backend.web.core.finished_tidy.forget",
    ),
    Thing(
        REPO,
        ".claude/worktrees/*",
        "a worktree an agent made",
        SESSION,
        "collected when merged and unused",
        "per agent",
        "backend.web.core.worktree_gc.collect",
    ),
    # ---- live things ---------------------------------------------------------
    Thing(
        LIVE,
        "tmux mindflock_<title>, <title>_sh",
        "a session's agent and" " shell",
        SESSION,
        "killed at close; what they left running ends with" " them",
        "one pair per session",
        "backend.web.core.session_teardown.replay"
        " + backend.web.core.session_reap.reap",
    ),
    Thing(
        LIVE,
        "processes a session started",
        "commands, dev servers",
        SESSION,
        "ended with the session: only its own panes' process tree as read"
        " at the close, in the same boot",
        "per session",
        "backend.web.core.session_reap.reap",
    ),
    Thing(
        LIVE,
        "tmux mindflock_login_*, mindflock_setup_install",
        "sign-in and" " install terminals",
        APP,
        "closed when done",
        "one each",
        "backend.web.core.provider_login.kill_session"
        " + backend.web.core.setup_install.close",
    ),
    Thing(
        LIVE,
        "MCP bridge",
        "shared MCP servers",
        APP,
        "exits after 15 idle" " minutes",
        "one per machine",
        "backend.providers.mcp_share.stop_bridge",
    ),
    Thing(
        LIVE,
        "tunnels and forwards",
        "cloudflared, ssh -L",
        APP,
        "stopped with" " the server or the link",
        "one per link",
        "backend.peer.tunnel.QuickTunnel.stop + backend.web.core.ssh_device.shutdown",
    ),
    Thing(
        LIVE,
        "tmux mf-window-*",
        "the usage-window keepalive",
        APP,
        "lives with the tmux server",
        "one per agent CLI",
        "",
        gap="no stop; one per agent CLI, so bounded",
    ),
    # ---- agent-side ------------------------------------------------------
    Thing(
        AGENT,
        "~/.claude/projects/<folder>",
        "the agent CLI's conversations",
        PERSON,
        "the agent CLI's own retention",
        "the CLI's",
    ),
)


# --------------------------------------------------------------------------- #
# Lookup
# --------------------------------------------------------------------------- #
def match(root: str, name: str) -> Optional[Thing]:
    """The row naming ``name`` (one path segment) under ``root``, or None."""
    for t in THINGS:
        if t.root == root and fnmatch.fnmatchcase(name, t.name):
            return t
    return None


def rows() -> List[dict]:
    """The table as plain dicts (for the docs and the report)."""
    return [
        {
            "root": t.root,
            "name": t.name,
            "what": t.what,
            "owner": t.owner,
            "end": t.end,
            "bound": t.bound,
            "by": t.by,
        }
        for t in THINGS
    ]


def root_path(root: str) -> str:
    """The folder a root stands for on this machine ("" for REPO/LIVE/AGENT)."""
    try:
        if root == HOME:
            from backend.config.config import GetConfigDir

            return GetConfigDir()
        if root == ASSISTANT:
            return os.environ.get("MINDFLOCK_ASSISTANT_DIR") or os.path.join(
                os.path.expanduser("~"), ".mindflock-assistant"
            )
        if root == TMP:
            return tempfile.gettempdir()
    except Exception:  # noqa: BLE001
        return ""
    return ""


# --------------------------------------------------------------------------- #
# Temp dirs a crashed process left
# --------------------------------------------------------------------------- #
#: A temp name that carries the pid of the process that made it.
_PID_RE = re.compile(r"-p(\d{1,9})-")


def temp_name(prefix: str) -> str:
    """The prefix to give ``tempfile.mkdtemp`` so :func:`sweep_temp` can
    tell whether its maker is still alive: ``<prefix>p<pid>-``."""
    return "%sp%d-" % (prefix, os.getpid())


def pid_alive(pid: int) -> bool:
    """True when ``pid`` is a live process (or can't be asked)."""
    if pid <= 0:
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True
    return True


def held_paths(skip: Sequence[int] = ()) -> Optional[List[str]]:
    """The working directories and open files of this user's live
    processes (but this one and ``skip``), real paths — or None when that
    can't be asked. Linux reads ``/proc``; elsewhere one ``lsof``."""
    me = {os.getpid(), *skip}
    if os.path.isdir("/proc/self"):
        try:
            from backend.web.core import disk_ledger as dl

            procs = dl.Procs.scan(skip=tuple(skip))
            if dl.fully_blind(procs):
                return None
            out: List[str] = []
            for p in procs.procs:
                if p.get("cwd"):
                    out.append(p["cwd"])
                out.extend(p.get("files") or ())
                out.extend(p.get("refs") or ())
            return out
        except Exception:  # noqa: BLE001
            return None
    lsof = shutil.which("lsof")
    if not lsof or sys.platform == "win32":
        return None
    try:
        r = subprocess.run(
            [lsof, "-w", "-n", "-P", "-F", "pn", "-u", str(os.getuid())],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode not in (0, 1) or not r.stdout:
        return None
    out = []
    pid = 0
    for line in r.stdout.splitlines():
        if line.startswith("p"):
            try:
                pid = int(line[1:])
            except ValueError:
                pid = 0
        elif line.startswith("n") and pid not in me:
            out.append(line[1:])
    return out


def _inside(path: str, holders: Iterable[str]) -> bool:
    base = path.rstrip(os.sep)
    for h in holders:
        if h == base or h.startswith(base + os.sep):
            return True
    return False


def temp_roots() -> List[str]:
    """The temp folders swept: ``tempfile.gettempdir()`` and ``/tmp``."""
    out: List[str] = []
    for d in (tempfile.gettempdir(), "/tmp"):
        try:
            if d and os.path.isdir(d):
                r = os.path.realpath(d)
                if r not in out:
                    out.append(r)
        except OSError:
            continue
    return out


def _mode_off_env() -> bool:
    return os.environ.get("MINDFLOCK_TEMP_SWEEP", "1") == "0"


def _mode_off() -> bool:
    """``MINDFLOCK_TEMP_SWEEP=0`` or ``cleanup.mode = off``."""
    if _mode_off_env():
        return True
    try:
        from backend.config.settings import load_settings

        return str(load_settings().cleanup.mode or "") == "off"
    except Exception:  # noqa: BLE001 — unreadable settings: unsure, so off
        return True


def _not_by_itself() -> bool:
    """Whether what removes by itself here stays still: always, unless the
    person chose ``cleanup.mode = auto`` (Settings › Experimental). The
    default removes nothing without a press; ``MINDFLOCK_TEMP_SWEEP=0``
    stops it too."""
    if _mode_off_env():
        return True
    try:
        from backend.config.settings import load_settings

        return str(load_settings().cleanup.mode or "") != "auto"
    except Exception:  # noqa: BLE001 — unsure: nothing goes
        return True


def sweep_candidates(
    owners: Iterable[str], roots: Optional[Sequence[str]] = None
) -> List[Tuple[str, Thing]]:
    """``(path, row)`` of every entry directly in a temp root that a sweep
    row of ``owners`` names."""
    wanted = [t for t in THINGS if t.root == TMP and t.sweep and t.owner in owners]
    out: List[Tuple[str, Thing]] = []
    for root in roots if roots is not None else temp_roots():
        try:
            names = os.listdir(root)
        except OSError:
            continue
        for n in names:
            for t in wanted:
                if fnmatch.fnmatchcase(n, t.name):
                    out.append((os.path.join(root, n), t))
                    break
    return out


def sweep_temp(
    owners: Iterable[str],
    *,
    roots: Optional[Sequence[str]] = None,
    now: Optional[float] = None,
    holders: Optional[List[str]] = None,
    keep: Iterable[str] = (),
    dry_run: bool = False,
    pressed: bool = False,
) -> Dict[str, list]:
    """Remove what crashed processes of ``owners`` left in the temp dir
    (rules in the module docstring) → ``{"removed": [...], "kept": [(path,
    why)]}``. ``keep``: paths of the caller's own, never touched. By itself
    only with ``cleanup.mode = auto``; ``pressed``: a person started the
    process that sweeps its own kind's leftovers (a test run, tests/conftest).
    Never raises."""
    out: Dict[str, list] = {"removed": [], "kept": []}
    try:
        if _mode_off_env() or (not pressed and _not_by_itself()):
            return out
        owners = tuple(owners)
        if roots is None and TEST in owners:
            # The suite's own leftovers: only in the temp dir this process
            # uses (a TMPDIR elsewhere never reaches into the shared /tmp).
            roots = [os.path.realpath(tempfile.gettempdir())]
        cands = sweep_candidates(owners, roots)
        if not cands:
            return out
        now = time.time() if now is None else now
        keep_set = {os.path.realpath(k) for k in keep}
        uid = os.getuid() if hasattr(os, "getuid") else None
        due: List[Tuple[str, Thing]] = []
        for path, t in cands:
            why = _keep_reason(path, t, now, uid, keep_set)
            if why:
                out["kept"].append((path, why))
            else:
                due.append((path, t))
        if not due:
            return out
        if holders is None:
            holders = held_paths()
        if holders is None:
            out["kept"].extend((p, "can't tell which processes use it") for p, _ in due)
            return out
        for path, _t in due:
            if _inside(path, holders) or _inside(os.path.realpath(path), holders):
                out["kept"].append((path, "a live process uses it"))
                continue
            if dry_run:
                out["removed"].append(path)
                continue
            if _remove(path):
                out["removed"].append(path)
            else:
                out["kept"].append((path, "it couldn't be removed"))
    except Exception:  # noqa: BLE001 — a sweep must never break a start
        pass
    return out


def _keep_reason(path: str, t: Thing, now: float, uid, keep_set: Set[str]) -> str:
    try:
        st = os.lstat(path)
    except OSError:
        return "it is gone"
    import stat as _stat

    if _stat.S_ISLNK(st.st_mode):
        return "it is a symlink"
    if not (_stat.S_ISDIR(st.st_mode) or _stat.S_ISREG(st.st_mode)):
        return "it is not a plain file or folder"
    if uid is not None and st.st_uid != uid:
        return "another user made it"
    if os.path.realpath(path) in keep_set:
        return "it is this run's own"
    if st.st_mtime > now + 60:
        return "its time is in the future"
    if now - st.st_mtime < t.sweep:
        return "it is new"
    m = _PID_RE.search(os.path.basename(path))
    if m and pid_alive(int(m.group(1))):
        return "the process that made it is alive"
    if not m and now - st.st_mtime < t.nopid_age():
        return "its name carries no pid, so it waits %d h" % (t.nopid_age() // 3600)
    return ""


def _remove(path: str) -> bool:
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.unlink(path)
        return True
    except OSError:
        return not os.path.lexists(path)


#: The server's own temp leftovers (hand-offs, sends, pastes, carries).
SERVER_OWNERS = (APP, SESSION, MOVE)


def sweep_server_temp() -> Dict[str, list]:
    """The server's start-time sweep of its own temp leftovers: only its own
    temp dir (``$TMPDIR``), never ``/tmp`` beside it — a scratch server (a
    preview, a test's) must not reach the machine's."""
    try:
        roots = [os.path.realpath(tempfile.gettempdir())]
    except OSError:
        return {"removed": [], "kept": []}
    return sweep_temp(SERVER_OWNERS, roots=roots)


# --------------------------------------------------------------------------- #
# The config home's own bounds
# --------------------------------------------------------------------------- #
#: A log past this many bytes is cut down to its last :data:`LOG_KEEP` bytes.
LOG_MAX = 8 * 1024**2
LOG_KEEP = 1024**2
#: Copies of a state.json that didn't parse kept (``state.json.corrupt-*``).
#: A newer MindFlock's ``state.json.newer-*`` is never removed: after a
#: downgrade it is the only copy of every session's record.
STATE_COPIES = 5
#: ``agent_cli/*.json`` untouched this long hold only expired memory.
AGENT_CLI_S = 2 * DAY
#: Archived team runs and saved bug reports go this old.
ARCHIVE_S = 180 * DAY
REPORTS_S = 90 * DAY
#: Between passes of :func:`run_loop`.
INTERVAL_S = 6 * 3600.0
FIRST_DELAY_S = 90.0


def _plain_under(path: str, root: str) -> bool:
    """``path`` is a plain file or folder strictly under ``root`` with no
    symlink on the way."""
    try:
        rel = os.path.relpath(path, root)
    except ValueError:
        return False
    if rel.startswith("..") or rel == ".":
        return False
    cur = root
    for part in rel.split(os.sep):
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            return False
    return os.path.lexists(path)


#: A log is trimmed only after this long without a write.
LOG_IDLE_S = 60.0


def trim_log(
    path: str,
    max_bytes: Optional[int] = None,
    keep: Optional[int] = None,
    *,
    idle: Optional[float] = None,
    now: Optional[float] = None,
) -> int:
    """Cut a log past ``max_bytes`` (:data:`LOG_MAX`) down to its last
    ``keep`` (:data:`LOG_KEEP`) bytes, in place (a writer that appends keeps
    appending to the same file) → bytes freed. Never loses a line appended
    meanwhile: only a log idle for :data:`LOG_IDLE_S` is trimmed, and what
    grew past the part read is carried over before the cut."""
    max_bytes = LOG_MAX if max_bytes is None else max_bytes
    keep = LOG_KEEP if keep is None else keep
    idle = LOG_IDLE_S if idle is None else idle
    now = time.time() if now is None else now
    try:
        st = os.lstat(path)
        if st.st_size <= max(max_bytes, keep + 4096) or not stat.S_ISREG(st.st_mode):
            return 0  # the new head must stay short of the unread end
        if now - st.st_mtime < idle:
            return 0  # being written: next time
        size = st.st_size
        with open(path, "r+b") as fh:
            fh.seek(size - keep)
            tail = fh.read()
            end = size - keep + len(tail)
            nl = tail.find(b"\n")
            if 0 <= nl < len(tail) - 1:
                tail = tail[nl + 1 :]
            body = b"[older lines removed by MindFlock]\n" + tail
            # Lines appended while reading: carried over.
            grown = os.fstat(fh.fileno()).st_size
            if grown > end:
                fh.seek(end)
                body += fh.read(grown - end)
                end = grown
            fh.seek(0)
            fh.write(body)
            written = len(body)
            # Lines appended while writing sit past ``end`` (an appending
            # writer writes at the end): moved down before the cut.
            for _ in range(100):
                grown = os.fstat(fh.fileno()).st_size
                if grown <= end:
                    break
                fh.seek(end)
                more = fh.read(grown - end)
                end = grown
                fh.seek(written)
                fh.write(more)
                written += len(more)
            fh.truncate(written)
        return max(0, size - os.path.getsize(path))
    except OSError:
        return 0


def _logs(home: str) -> List[str]:
    out = [os.path.join(home, "update.log")]
    for d in (os.path.join(home, "logs"), os.path.join(home, "run")):
        for dp, dn, fn in os.walk(d):
            dn[:] = [x for x in dn if not os.path.islink(os.path.join(dp, x))]
            out.extend(os.path.join(dp, f) for f in fn if f.endswith(".log"))
    return [p for p in out if os.path.isfile(p)]


def _old_children(folder: str, age: float, now: float) -> List[str]:
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    out = []
    for n in names:
        p = os.path.join(folder, n)
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if st.st_mtime > now + 60:  # a clock that jumped: keep
            continue
        if now - st.st_mtime > age:
            out.append(p)
    return out


def tidy_home(
    home: Optional[str] = None, now: Optional[float] = None
) -> Dict[str, list]:
    """One pass over the config home's own unbounded files → ``{"trimmed":
    [...], "removed": [...]}``: logs cut down, old state.json safety copies,
    expired ``agent_cli`` memory, old team-run archives and bug reports.
    Nothing outside the home, never through a symlink; ``cleanup.mode = off``
    does nothing, and anything but ``auto`` (the default included) only
    trims the logs: no file goes without it; a home that isn't there (a drive not mounted) does nothing.
    Never raises."""
    out: Dict[str, list] = {"trimmed": [], "removed": []}
    try:
        if _mode_off():
            return out
        home = home or root_path(HOME)
        if not home or not os.path.isdir(home) or os.path.islink(home):
            return out
        home = os.path.realpath(home)
        now = time.time() if now is None else now
        for p in _logs(home):
            if _plain_under(p, home) and trim_log(p):
                out["trimmed"].append(p)
        # Copies of a state.json that didn't parse: the newest few. Never a
        # state.json.newer-* (a newer MindFlock's sessions, state.py).
        try:
            names = os.listdir(home)
        except OSError:
            names = []
        if _not_by_itself():
            return out  # logs are trimmed; no file goes without auto
        for kind in ("state.json.corrupt-",):
            copies = sorted(
                (os.path.join(home, n) for n in names if n.startswith(kind)),
                key=lambda p: os.lstat(p).st_mtime,
                reverse=True,
            )
            for p in copies[STATE_COPIES:]:
                if _plain_under(p, home) and os.path.isfile(p) and _remove(p):
                    out["removed"].append(p)
        doomed = (
            _old_children(os.path.join(home, "agent_cli"), AGENT_CLI_S, now)
            + _old_children(os.path.join(home, "runs", "archive"), ARCHIVE_S, now)
            + _old_children(os.path.join(home, "reports"), REPORTS_S, now)
        )
        for p in doomed:
            if _plain_under(p, home) and _remove(p):
                out["removed"].append(p)
    except Exception:  # noqa: BLE001 — housekeeping never breaks the server
        pass
    return out


def enabled() -> bool:
    """Off under pytest (the developer's real home) and with
    ``MINDFLOCK_TEMP_SWEEP=0``."""
    if _mode_off_env():
        return False
    try:
        from backend.web.core import restart as _restart

        return not _restart._under_pytest()
    except Exception:  # noqa: BLE001
        return False


def pass_once(srv=None) -> Dict[str, list]:
    """The temp sweep and the home's bounds, logged when they did something."""
    swept = sweep_server_temp()
    tidied = tidy_home()
    branches: Dict[str, list] = {"removed": []}
    try:
        from backend.web.core import branch_tidy

        branches = branch_tidy.pass_once(srv)
    except Exception:  # noqa: BLE001
        pass
    n = (
        len(swept["removed"])
        + len(tidied["removed"])
        + len(tidied["trimmed"])
        + len(branches["removed"])
    )
    if n and srv is not None:
        log = getattr(srv, "log", None)
        logger = getattr(log, "InfoLog", None) or getattr(log, "ErrorLog", None)
        if logger is not None:
            logger.Printf(
                "made_by_us: removed %d temp leftovers, %d old files, %d merged"
                " branches; trimmed %d logs",
                len(swept["removed"]),
                len(tidied["removed"]),
                len(branches["removed"]),
                len(tidied["trimmed"]),
            )
    return {"swept": swept["removed"], "branches": branches["removed"], **tidied}


async def run_loop(srv, first_delay: float = FIRST_DELAY_S) -> None:
    """:func:`pass_once` after ``first_delay`` (the start-time sweep of what a
    crash left), then every :data:`INTERVAL_S`, off the event loop."""
    import asyncio

    await asyncio.sleep(first_delay)
    while True:
        try:
            await srv._in_bg_pool(pass_once, srv)
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(INTERVAL_S)


# --------------------------------------------------------------------------- #
# Honest numbers (Settings → Disk cleanup's one line)
# --------------------------------------------------------------------------- #
#: Blockers that keep a closed session's folder (core.finished_tidy keeps it).
_KEEPS_FOLDER = (
    "uncommitted",
    "untracked",
    "stash",
    "nested",
    "locked",
    "status_unreadable",
    "unchecked",
    "not_ours",
)
_home_bytes: Dict[str, Tuple[float, int]] = {}
#: How long the size of the home's own files (stores, logs, inbox) is reused.
HOME_BYTES_TTL_S = 600.0


def home_bytes(home: Optional[str] = None, now: Optional[float] = None) -> int:
    """Bytes of the config home besides worktrees and clones (stores, logs,
    the inbox, kept work), walked at most every :data:`HOME_BYTES_TTL_S`."""
    home = home or root_path(HOME)
    now = time.time() if now is None else now
    got = _home_bytes.get(home)
    if got and now - got[0] < HOME_BYTES_TTL_S:
        return got[1]
    total = 0
    for dp, dn, fn in os.walk(home):
        if dp == home:
            dn[:] = [d for d in dn if d not in ("worktrees", "workspaces")]
        dn[:] = [d for d in dn if not os.path.islink(os.path.join(dp, d))]
        for f in fn:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    _home_bytes[home] = (now, total)
    return total


def honest(
    items: Sequence[dict],
    summary: Optional[dict] = None,
    *,
    mode: str = "ask",
    entries: Optional[List[dict]] = None,
    next_pass_at: Optional[float] = None,
    since: float = 0.0,
    now: Optional[float] = None,
    home: Optional[str] = None,
) -> dict:
    """What MindFlock uses now and what it frees by itself, and by when →
    ``{"used_bytes", "frees_bytes", "frees_by", "frees_count", "mode"}``.

    ``used_bytes``: what MindFlock made (the report's deduplicated total of
    its worktrees and clones) plus the home's own files. ``frees_*``: the
    folders of closed sessions whose wait (``finished_tidy``) ends and that
    nothing keeps (no uncommitted or untracked files, no stash), plus the
    safe set at the next pass — only with ``cleanup.mode = auto``: anything
    else (the default included) frees nothing by itself. None for a number
    not known yet (sizes still being measured)."""
    now = time.time() if now is None else now
    summary = summary or {}
    made = summary.get("bytes")
    try:
        own = home_bytes(home, now)
    except Exception:  # noqa: BLE001
        own = 0
    used = None if made is None else int(made) + int(own)
    out = {
        "used_bytes": used,
        "frees_bytes": 0,
        "frees_by": None,
        "frees_count": 0,
        "mode": mode,
    }
    if mode != "auto":
        return out
    try:
        from backend.web.core import finished_tidy as ft
        from backend.web.core import worktree_gc as gc
    except Exception:  # noqa: BLE001
        return out
    by_path = {gc.norm(i.get("path") or ""): i for i in items if i.get("path")}
    frees, last, count, unknown = 0, 0.0, 0, False
    for e in entries or ():
        try:
            if e.get("wiped") or ft.tidied(e):
                continue
            data = e.get("data") if isinstance(e.get("data"), dict) else {}
            if e.get("in_place") or data.get("in_place") or data.get("general"):
                continue
            folder = ft.folder_of(e)
            if not folder or not os.path.isdir(folder):
                continue
            if mode != "auto" and ft.backlog(e, since):
                continue
            item = by_path.get(gc.norm(folder)) or {}
            if set(item.get("blockers") or ()) & set(_KEEPS_FOLDER):
                continue
            ts = ft.closed_ts(e)
            if not ts:
                continue
            wait = ft.WAIT_S if ft.started_by_agent(e) else ft.PERSON_WAIT_S
            size = item.get("free_bytes", item.get("size_bytes"))
            if size is None:
                unknown = True
            else:
                frees += int(size)
            count += 1
            last = max(last, ts + wait, now)
        except Exception:  # noqa: BLE001 — one odd entry never breaks the line
            continue
    if mode == "auto" and summary.get("safe_count"):
        safe = summary.get("safe_bytes")
        if safe is None:
            unknown = True
        else:
            frees += int(safe)
        count += int(summary.get("safe_count") or 0)
        last = max(last, float(next_pass_at or now))
    out.update(
        frees_bytes=None if unknown else frees,
        frees_by=last or None,
        frees_count=count,
    )
    return out
