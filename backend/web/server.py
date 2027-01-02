"""Web UI backend for mindflock (Python port).

A FastAPI app that drives the *same* ported engine the TUI uses
(``backend.session`` / ``config`` / ``tmux``) but exposes it over HTTP +
websockets so a browser can show a sidebar of sessions and a live ``xterm.js``
terminal for each — connected straight to the underlying tmux sessions.

Run from inside a git repository (same requirement as the ``mindflock`` CLI):

    cd /path/to/your/repo
    uvicorn backend.web.server:app --port 8765       # (run from the src/ dir)

then open http://127.0.0.1:8765 .

The design is intentionally a thin "head" on the engine: instance lifecycle,
git worktrees, tmux sessions and JSON state are all reused unchanged, so the web
UI and the TUI (and the Go build) share the same ``~/.mindflock`` state.

What lives HERE vs in ``backend.web.core``
--------------------------------------------
This module owns the app assembly (lifespan, middleware, auth route), the
HTTP/websocket routes (except the route groups below), and the always-on
background loops (instances tick, events state tick, window-refresh keepalive)
plus the short-TTL probe memo they share. Helper logic lives in focused
modules under
``backend/web/core/``:

    agent_io         another agent's view of a session: /output views (last
                     reply, transcript, screen), /dialog (the parsed dialog)
                     and /answer (dialog keys)
    agent_sessions   tmux plumbing for the agent/shell panes (ensure/send/kill)
    agent_state      activity detection: working/clarify/idle/offline, stage
    auth             the access-token gate
    autopilot_driver the autopilot (Fast-track) loop: snapshot, act (commit,
                     check, push/PR/merge), the autopilot.* event, row lane
    budget           per-session cost budgets: guardrail event + input lock
    code_map         Code Map analysis: files, change set, import graph, blast
                     radius, tool feed, declared plans, zone dry-run
    code_outline     Code Map outlines: symbol outlines, the file view, symbol
                     search
    cronspec         5-field cron expressions for template schedules: parse,
                     slots (DST-safe), describe
    cursor_windows   IDE window adoption/focus/close (Cursor & friends)
    engine           the Engine singleton: instance registry + state reload
    flights          Flights (docs/flights.md): plan + flight stores, the step
                     registry, built-in plans, the pure planner
    flight_driver    Flights: the loop, bus taps, step executors, flight.*
                     events, the operations behind /api/flights*
    flight_describe  Flights: describe a step/plan with the one-shot CLI
    events           the event bus behind /api/events
    git_ops          git primitives (branch/sha/dirty/origin probes, caches)
    held             held offline: a session whose agent died stays down
                     until a person presses Start (held.json)
    ide_launch       launching the configured IDE on a folder
    lanes            ship lanes: how far a session is carried (the /fast-track
                     body, /lane, /ship-now), the row's lane, copy windows
    launch_gate_push the launch gate's on_change: coalesced row patches +
                     system.memory_changed on every queue change
    lineage         parent/child sessions: chain walks, spawn limits, base_ref
    thread           a session's family thread (members, spawn records, the
                     mail between them) and the row's last_report
    mailbox          inter-agent messages: store, exactly-once states, the
                     typed delivery line (the lane + routes live here)
    move_session     moving a session's workspace to a new folder (the
                     /move route's refusals, background run, session.moved)
    send_session     sending a session to another of your devices (push its
                     branch, or carry it as a git bundle; start it there)
    send_files       sending files from a session's worktree to another of
                     your devices (manifest + checksummed chunks)
    inbox            receiving them: /api/transfers, the inbox, bundles
    hub              Shared files: files/images/snippets every session can
                     use, file:<id> codes expanded in sent prompts
    session_bundle   a branch as a standalone git bundle (export / unpack)
    mobile_access    phone access: tailscale URLs, QR codes, startup banner
    pane_find        in-place Ctrl+F in a live pane (tmux copy-mode search)
    pane_scroll_find in-place Ctrl+F for apps that scroll themselves (wheel + look)
    scroll_back      a terminal scrolled back in tmux: told to the pane, left by typing
    plain_repo       base-folder selection/validation for plain sessions
    ports            per-session port-block reservations
    pr_review        automated PR-review pipeline glue
    pr_checks        a session's PR check by check: rows, job-log tails, the
                     Fix checks / Resolve comments prompts, next_step (+ router)
    pr_watch         PR watch: a note between turns when the PR changes
                     (+ router; its loop starts in the lifespan)
    proc             subprocess helpers: run_capped (a hard timeout that
                     never raises; re-exported here as _run_capped)
    queue_driver     the prompt-queue drain loop: per-session sends, the
                     usage-limit gate + resume watch, the mailbox lane
    prompt_queue     the per-session prompt queue store
    recently_closed  the undo store behind reopen / Ctrl+Z
    red_zone_monitor red-zone reconcile loop: guard files, hook health,
                     blocked/breached/tampered events, the row summary
    red_zone_driver  red-zone helpers for the zone routes and push/PR gate:
                     zones doc, breaches (live/uncommitted/committed),
                     green preview + exemptions, guard resync
    remote           tailnet multi-device discovery + proxying
    repo_picker      ranked repo suggestions for the New Session folder field
    revive           background revive: relaunch agents after a restart
    outbox           what is waiting on you / shipping / shipped / queued
                     (GET /api/outbox)
    decisions        the decision cards built on the outbox's waiting list,
                     one contract for every surface (GET /api/decisions)
    session_create   the create route's body (POST /api/instances)
    session_branch   Branch session (POST /api/instances/{title}/branch): a new
                     worktree on a new branch from a session's HEAD, carrying
                     its uncommitted changes
    session_end      ending a session: DELETE / /close / /cleanup / the
                     workspace delete share one path (folder-in-use 409,
                     Recently closed, children re-parented)
    session_removal  the teardown every removal runs (_on_session_removed +
                     hooks), failed-Start records, per-title state forgetting
    session_stats    token/cost telemetry + transcript history rendering
    session_search   opt-in FTS5 index of past sessions' conversations
                     (GET /api/session-search, the indexer thread)
    session_handoff  the hand-off prompt that continues a past conversation
                     in a new session (GET /api/session-handoff)
    sleep            sleeping agents: stop an idle agent's CLI to free memory
                     (the sweep, the rules), wake it on demand (ensure_awake)
    snapshot         per-session JSON descriptors (labels, diff stat)
    state_events     session.*_changed diffing: settle + boot quiet windows,
                     session.turn_ended gates, human-input presence,
                     ReplyWatch (the Stop hook's reply file landing),
                     DialogWatch (a dialog on a working session's screen)
    task_headlines   the row's task_headline: newest MEANINGFUL prompt as a
                     verb phrase (backend/task_headline.py), remembered per
                     session + conversation
    session_purpose  the row's purpose: one sentence a cheap model writes in
                     the background from the session's meaningful prompts
                     (cached per prompt hash, rate-capped, backs off), else
                     the task_headline (GET/PUT /api/session-purposes/settings)
    system_logs      log-tail sources for Settings → System logs
    team_runs        team runs: the record store, goal parser, pure planner
    team_run_driver  team runs: the loop, reconcile, effects, run.* events,
                     the operations behind /api/runs*
    template_schedule templates' Run now + schedules: due-time math, the
                     per-device run record, the loop (started by the
                     templates addon)
    test_plans_driver Verify: the push trigger, the due loop (liveness,
                     running plans, landings, orphan sweep), run-route helpers
    terminal         PTY/tmux attach plumbing shared by the websockets
    terminal_ws      the terminal websockets' PTY client off the event loop:
                     attach (timeout + concurrency cap), writes, detach
    transcript_blocks a transcript as typed blocks (text, tool calls, edits,
                     checklists) for /api/instances/{title}/conversation
    uploads          pasted/dropped file storage + retention
    usage_api        per-provider usage descriptors for /api/usage
    window_refresh   window-refresh keepalive config + scheduling
    workspaces       workspace roots, classification, guarded deletion
    worktree_setup   worktree setup/check (verification gate) runners

Route groups live in ``backend/web/routes/<name>.py``: one module-level
``router = APIRouter()`` per module, full paths (no prefix), routes that only
translate HTTP into core calls. This module ``app.include_router``s each one
AT THE POSITION its routes held here — route order decides path matching —
and re-imports its helpers, so tests that patch ``server._x`` still reach it.

    peer             peer links: /api/peer* (backend.peer.service does the work)
    team_runs        team runs /api/runs* and GET /api/outbox
    flights          Flights /api/flights* (plans, flights, describe, kinds)
    review_notes     the Diff tab's review notes /api/instances/{t}/review-notes*
    workspace_files  the file view: read, list, search, a small hand edit
                     /api/instances/{t}/file, /files, /search, /file/edit
    ideas            the idea backlog /api/ideas* (its picker loop starts below)
    decisions        decision cards GET /api/decisions, POST /api/decisions/{id}/{op}

Convention: extracted modules call back through the server namespace for
anything monkeypatched in tests (``_server()._foo(...)``), and this module
re-imports their private names, so ``monkeypatch.setattr(server, "_foo", …)``
keeps working no matter where ``_foo`` physically lives. When adding a helper
here, prefer growing (or adding) a core module and re-importing its names.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import contextvars
import datetime as _datetime
import functools
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import traceback
import weakref
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from backend import config, log
from backend import providers
from backend import repo_base as _repo_base
from backend import session
from backend import tailscale_cli as _tailscale_cli
from backend.providers import config as provider_config
from backend.providers import effort as _provider_effort
from backend.providers.claude import remove_trust_entry as _remove_trust_entry
from backend.config import ide as ide_cfg
from backend.config import red_zones as _red_zones
from backend.config import repo_zones as _repo_zones
from backend.session import instance as _instance
from backend.session import mux
from backend.session import provisioned as provisioning
from backend.session import tmux
from backend.session.tmux.tmux import exact_pane_target as _exact_pane_target
from backend.session.git import gh_available
from backend.session.git.diff import scratch_index_env_or_none
from backend.session.git import remote_url as _remote_url
from backend.session.storage import Loading, Paused
from backend.workspace_setup import exclude_artifacts as _exclude_artifacts
from backend.workspace_setup import is_refresher_dirname as _is_refresher_dirname

# Core modules the monolith was split into (see backend.web/core/).
from backend.web.core import aliases as _aliases
from backend.web.core import paste_paths as _paste_paths
from backend.web.core import session_view as _session_view
from backend.web.core import session_topics as _session_topics
from backend.web.core import rename as _rename
from backend.web.core import unhandled as _unhandled
from backend.web.core import (
    rename_stores as _rename_stores,
)  # noqa: F401 — registers the stores
from backend.web.core import guests as _guests
from backend.web.core import move_session as _move_session
from backend.web.core import send_session as _send_session
from backend.web.core import send_files as _send_files
from backend.web.core import remote_origin as _remote_origin
from backend.web.core import inbox as _inbox
from backend.web.core import rework as _rework
from backend.web.core import hub as _hub
from backend.web.core import guest_terminal as _guest_terminal
from backend.web.core import terminal_ws as _terminal_ws
from backend.web.core import guest_tunnel as _guest_tunnel
from backend.web.core import devices_anywhere as _devices_anywhere
from backend.web.core import hidden_sessions as _hidden_sessions
from backend.web.core import quiet_sessions as _quiet_sessions
from backend.web.core import work_open as _work_open
from backend.web.core import person_sessions as _person_sessions
from backend.web.core import shared_branch as _shared_branch
from backend.web.core import ownership as _ownership
from backend.web.core import person as _person
from backend.web.core import peer_guard as _peer_guard
from backend.web.core import hand_edits as _hand_edits
from backend.web.core import session_tickets as _session_tickets
from backend.web.core import session_end as _session_end
from backend.web.core import session_teardown as _session_teardown
from backend.web.core import auth as _auth
from backend.web.core import tailnet_bind as _tailnet_bind
from backend.web.core import tailnet_trust as _tailnet_trust
from backend.web.core import fleet_claims as _fleet_claims
from backend.web.core import settings_sync as _settings_sync
from backend.web.core import setup_steps as _setup_steps
from backend.web.core import autopilot as _autopilot
from backend.web.core import lanes as _lanes
from backend.web.core import merge_here as _merge_here
from backend.web.core import team_runs as _team_runs
from backend.web.core import team_run_driver as _team_run_driver
from backend.web.core import flight_driver as _flight_driver
from backend.web.core import flights as _flights
from backend.web.core import worker_order_driver as _worker_order_driver
from backend.web.core import code_map as _code_map
from backend.web.core import code_outline as _code_outline
from backend.web.core import commit_message as _commit_message
from backend.web.core import events as _events
from backend.web.core import ports as _ports
from backend.web.core import session_ports as _session_ports
from backend.web.core import issue_start as _issue_start
from backend.web.core import github_pr as _github_pr
from backend.web.core import live_stage as _live_stage
from backend.web.core import mailbox as _mailbox
from backend.web.core import pr_review as _pr_review
from backend.web.core import projects as _projects
from backend.web.core import reopen as _reopen
from backend.web.core import shared_link as _shared_link
from backend.web.core import worktree_reclaim as _worktree_reclaim
from backend.web.core import ticket_start as _ticket_start
from backend.web.core import ticket_merge as _ticket_merge
from backend.web.core import ticket_compose as _ticket_compose
from backend.web.core import ticket_draft as _ticket_draft
from backend.web.core import remote as _remote
from backend.web.core import stage_reset as _stage_reset
from backend.web.core import pending as _pending
from backend.web.core import prompt_queue as _prompt_queue
from backend.web.core import input_hold as _input_hold
from backend.web.core import send_outcome as _send_outcome
from backend.web.core import spawn_intent as _spawn_intent
from backend.web.core import red_zone_monitor as _red_zone_monitor
from backend.web.core import ntfy as _ntfy
from backend.web.core import find_query as _find_query
from backend.web.core import pane_find as _pane_find
from backend.web.core import pane_scroll_find as _pane_scroll_find
from backend.web.core import scroll_back as _scroll_back
from backend.web.core import pane_table as _pane_table
from backend.web.core import session_plan as _session_plan
from backend.web.core import session_branch as _session_branch
from backend.web.core import session_create as _session_create
from backend.web.core import ship_status as _ship_status
from backend.web.core import agent_io as _agent_io
from backend.web.core import lineage as _lineage
from backend.web.core import thread as _thread
from backend.web.core import finished_children as _finished_children
from backend.mcp import playbooks as _playbooks
from backend.web.core import test_plans as _test_plans
from backend.web.core import window_refresh as _window_refresh
from backend.web.core import worktree_setup as _wt_setup
from backend.web.core import setup_trust as _setup_trust_mod
from backend.web.core.proc import run_capped as _run_capped
from backend.web.core import agent_state as _agent_state
from backend.web.core import agent_block as _agent_block
from backend.web.core import task_headlines as _task_headlines
from backend.web.core import session_purpose as _session_purpose
from backend.web.core.agent_state import (
    _ACTIVITY_CACHE,
    _ACTIVITY_CONFIRM_POLLS,
    _ACTIVITY_IDLE_AFTER,
    _ACTIVITY_NOISE_LINES,
    _BARE_SHELLS,
    _COMMIT_PLUMBING_RE,
    _CPU_ACTIVE_JIFFIES_PER_S,
    _LAST_BRANCH,
    _LIMIT_PROBE,
    _MARKER_TRUST_WINDOW_S,
    _PID_TREE_CACHE,
    _PID_TREE_TTL,
    _PRECOMMIT_LOCK_GRACE_S,
    _PROC_SNAPSHOT_CACHE,
    _PROC_SNAPSHOT_TTL,
    _SHELL_PROMPT_RE,
    _THREAD_RECORD_AT,
    _THREAD_RECORD_EVERY_S,
    _TRUST_DISMISS_AT,
    _TRUST_DISMISS_COOLDOWN,
    _TRUST_GATE_STARTUP_WINDOW_S,
    _agent_activity,
    _agent_exited,
    _capture_shell_pane,
    _clear_precommit_locks,
    _dismiss_trust_prompt,
    _failed_precommit_hook,
    _failed_precommit_step,
    _normalized_pane_hash,
    _pane_cpu_jiffies,
    _pane_has_agent_process,
    _pane_meta,
    _pane_quit_to_shell,
    _parse_failed_hook_id,
    _parse_failed_step,
    _parse_progress_tokens,
    _precommit_lock_is_live,
    _precommit_lock_path,
    _proc_cpu_snapshot,
    _session_conversation,
    _session_find_prompt,
    _session_last_prompt,
    _session_last_prompt_full,
    _session_last_turn,
    _session_stage,
)
from backend.web.core.cursor_windows import (
    _WIN_CURSOR_FOCUS_PS,
    _WIN_CURSOR_MAXIMIZE_PS,
    _activate_x11,
    _close_cursor_window,
    _cursor_autoadopt_loop,
    _cursor_autoadopt_tick,
    _cursor_open_folders,
    _cursor_storage_path,
    _cursor_title_terms,
    _cursor_uri_to_path,
    _cursor_windows_open,
    _find_cursor_windows,
    _focus_cursor_window,
    _maximize_new_cursor_window,
    _maximize_x11,
    _powershell,
    _ps_encoded,
    _win_app_condition,
    _win_title_condition,
)
from backend.web.core.agent_sessions import (
    HELD_REFUSED,
    MOVING_REFUSED,
    PAUSED_REFUSED,
    START_RETRY_REFUSED,
    WAITING_TURN_REFUSED,
    _ensure_agent_session,
    _ensure_shell_session,
    _kill_agent_session,
    _kill_named_session,
    _kill_shell_session,
    _live_session_name,
    _send_escape_to_agent,
    _send_to_agent,
    _send_to_shell,
    _shell_tmux_name,
)
from backend.web.core.plain_repo import (
    _prepare_plain_repo,
    _raise_on_blocked_repo,
)
from backend.web.core import recently_closed as _recently_closed
from backend.web.core import finished_tidy as _finished_tidy
from backend.web.core.recently_closed import (
    _load_recently_closed,
    _record_closed,
    _recently_closed_path,
    _save_recently_closed,
)
from backend.web.core.repo_picker import (
    _has_git_dir,
    check_repo,
    find_repos_by_url,
    search_repos,
    suggest_repos,
)
from backend.web.core.repo_branches import list_branches as _list_branches
from backend.web.core.workspaces import (
    _base_clone_references,
    _classify_workspace,
    _dir_size_bytes,
    _find_worktrees,
    _prune_empty_worktree_dirs,
    _remove_worktree_path,
    _strictly_under,
    _workspace_roots,
    _worktree_gitdir,
    _worktree_in_use_by_other,
    _worktree_repo_path,
    recent_rows,
    scan_workspaces,
)
from backend.web.core.budget import (
    _BUDGET_FIRED,
    _budget_cost_stale,
    _budget_locked,
    _budget_overrides,
    _budget_overrides_path,
    _budget_status_for,
    _check_session_budget,
    _effective_budget,
    _forget_budget,
    _persist_budget_overrides,
    _session_budget_usd,
    _set_budget_override,
    _window_budget_usd,
)
from backend.web.core.session_stats import (
    _TOKENS_CACHE,
    _agent_transcript_text,
    _created_epoch,
    _session_tokens,
    forget_tokens as _forget_tokens,
)
from backend.web.core.snapshot import (
    _DIFF_STAT_CACHE,
    _worktree_fingerprint,
    _folder_label,
    _instance_json,
    _row_verify,
    _live_parent,
    _parse_shortstat,
    _repo_name,
    _session_diff_stat,
    _session_fork_point,
)
from backend.web.core.engine import (
    Engine,
    get_engine,
    _load_disk_tombstones,
    _reload_loop,
    _sync_external_instances,
)
from backend.web.core import mobile_announce
from backend.web.core import restart as _restart
from backend.web.core import keep_awake as _keep_awake
from backend.web.core import scrollback_store as _scrollback
from backend.web.core import state_backup as _state_backup
from backend.web.core import held as _held
from backend.web.core import revive as _revive
from backend.web.core import launch_gate as _launch_gate
from backend.web.core import close_waiting as _close_waiting
from backend.web.core import launch_gate_push as _launch_gate_push
from backend.web.core import sleep as _sleep
from backend.web.core import auto_close as _auto_close
from backend.web.core import memory_watch as _memory_watch
from backend.web.core import self_watch as _self_watch
from backend.web.core import long_commands as _long_commands
from backend.web.core import agent_cgroups as _agent_cgroups
from backend.web.core import fair_share as _fair_share
from backend.web.core import loop_watchdog as _loop_watchdog
from backend.web.core import self_update as _self_update
from backend.web.core import spoken as _spoken
from backend.web.core import asking as _asking
from backend.web.core import draft as _draft
from backend.web.core import update_watch as _update_watch
from backend.web.core import voice as _voice
from backend.web.core import flock_mode as _flock_mode
from backend.web.core import mobile_access as _mobile_access
from backend.web.core import mobile_pair as _mobile_pair
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import phone_marks as _phone_marks
from backend.web.core.mobile_access import (
    _local_only_mode,
    _mobile_banner,
    _mobile_info,
    _mobile_svg,
    _qr_lines,
    _server_port,
    _tailscale_info,
    _tailscale_serves_port,
)
from backend.web.core.system_logs import (
    _LOG_TAIL_MAX,
    _log_sources,
    _read_log_tail,
)
from backend.web.core.uploads import (
    _PASTE_KEEP,
    _clear_all_pastes,
    _paste_dirs,
    _prune_pastes,
    _safe_upload_name,
    write_workspace_paste as _write_workspace_paste,
)
from backend.web.core.usage_api import (
    _PROVIDER_LABELS,
    _provider_label,
    _provider_usage_entry,
    _usage_window_for,
)
from backend.web.core.git_ops import (
    git_available,
    _commits_beyond_base,
    _current_branch,
    _git_count,
    _git_has_commits,
    _git_head_sha,
    _has_origin,
    _has_upstream,
    _is_dirty,
    _is_git_repo,
    _make_initial_commit,
    _origin_branch_sha,
    _ORIGIN_SHA_CACHE,
    mark_origin_push_pending,
)
from backend.web.core.terminal import (
    apply_scroll_speed,
    is_terminal_reply,
    load_scroll_speed,
    pump_pty,
    save_scroll_speed,
    scroll_lines_per_tick,
    spawn_tail,
    spawn_tmux_attach,
    start_pty_reader,
    _clear_exit_marker,
    _exit_marker_path,
    _is_natural_exit,
    _read_exit_marker,
    _wrap_launch_cmd,
)
from backend.web.core.autopilot_driver import (
    _AUTOPILOT_ACTION_COOLDOWN,
    _AUTOPILOT_DEADLINES,
    _AUTOPILOT_INTERVAL,
    _autopilot_act,
    _autopilot_commit,
    _autopilot_default_message,
    _autopilot_draft_for_approval,
    _autopilot_dto,
    _autopilot_finish,
    _autopilot_halt,
    _autopilot_loop,
    _autopilot_note,
    _autopilot_observe,
    _autopilot_pass,
    _autopilot_run_check,
    _autopilot_snapshot,
    _autopilot_step,
    _autopilot_tell_agent,
    _autopilot_wait,
    _autopilot_written_message,
    _emit_autopilot,
    _emit_autopilot_event,
    _fasttrack_default,
    _fasttrack_depth,
    _pending_commit_message,
    _precommit_retry_hooks,
    _publish_autopilot,
    _resp_error,
    _resp_json,
    _row_lane,
    _row_run,
    _run_member,
)
from backend.web.core.test_plans_driver import (
    _TEST_PLAN_DUE_INTERVAL,
    _TEST_PLAN_GEN_ATTEMPTS,
    _TEST_PLAN_LANDED_BUDGET_S,
    _TEST_PLAN_LANDED_CHECKED,
    _TEST_PLAN_LANDED_SETTLE_S,
    _TEST_PLAN_LANDED_TTL_S,
    _TEST_PLAN_LIVE_BUDGET_S,
    _TEST_PLAN_LIVE_CHECKED,
    _TEST_PLAN_RUN_GIVE_UP_S,
    _TEST_PLAN_RUN_POLL_S,
    _VERIFY_DEAD_GRACE_S,
    _VERIFY_DEAD_SINCE,
    _VERIFY_ORPHAN_GRACE_S,
    _announce_test_plan_checked,
    _check_test_plan_landings,
    _check_test_plans_for_liveness,
    _clear_verify_results,
    _closed_session_plan_inputs,
    _deliver_walk,
    _end_verify_session,
    _ensure_verify_plan,
    _run_is_in_session,
    _tell_walk_closed,
    _ensure_test_plan,
    _ensure_test_plan_blocking,
    _free_stale_verify_worktree,
    _generate_test_plan,
    _is_verify_repo_usable,
    _kill_orphan_plan_tmux,
    _liveness_order,
    _merging_is_shipping,
    _notify_test_plan_due,
    _on_session_pushed,
    _poll_running_test_plans,
    _prepare_verify_checkout,
    _read_verify_results,
    _reclaim_plan_worktree,
    _recover_stalled_test_plans,
    _release_wedged_run,
    _start_test_plan_generation,
    _ship_test_plan,
    _sweep_orphan_verify_sessions,
    _test_plan_intent,
    _test_plan_is_live,
    _test_plan_merged_into,
    _test_plan_row,
    _test_plan_run_started_at,
    _test_plan_session_ctx,
    _test_plans_due_loop,
    _test_plans_due_pass,
    _verify_auto_for,
    _verify_checkout_ref,
    _verify_enabled,
    _verify_run_trees,
    _verify_owner_session,
    _verify_session_usable,
    _verify_window_gone,
    _write_test_plan_for_closed,
)
from backend.web.core.state_events import (
    _ACTIVITY_SETTLE_SECONDS,
    _ATTACH_PROBE_GRACE_S,
    _BOOT_MONO,
    _BOOT_QUIET_SECONDS,
    _EVENT_SNAPSHOT,
    _EVENT_SNAPSHOT_LOCK,
    _HUMAN_HOLD_S,
    _HUMAN_INPUT_AT,
    _QUEUE_SEND_GRACE_S,
    _SETTLE_ACTIVITIES,
    _STAGE_SETTLE_SECONDS,
    _TRANSIENT_STAGES,
    DialogRow as _DialogRow,
    DialogWatch as _DialogWatch,
    ReplyWatch as _ReplyWatch,
    _TURN_END_DWELLS,
    _TURN_END_DWELL_MARKER_S,
    _TURN_END_DWELL_S,
    _TURN_END_DWELL_STATUS_S,
    _autopilot_running,
    _emit_state_changes,
    _in_boot_quiet,
    _note_human_input,
    _note_turn_boundary,
    _seed_event_snapshot,
    _tmux_client_input_recent,
)
from backend.web.core.session_removal import (
    _CREATE_FAILURES,
    _CREATE_FAILURES_LOCK,
    _CREATE_FAILURES_MAX,
    _CREATE_FAILURE_TTL_S,
    _SESSION_REMOVED_HOOKS,
    _closed_just_now,
    _disarm_removed_session,
    _drop_failed_start,
    _forget_mcp_run_file,
    _forget_session_state,
    _note_create_failure,
    _on_session_removed,
    _orphan_children,
    _orphan_dangling_parents,
    _prune_session_state,
    _release_tracker_claim,
    _remember_finished_child,
)
from backend.web.core.queue_driver import (
    _LIMIT_EXHAUSTED_PCT,
    _LIMIT_FALLBACK,
    _LIMIT_RESTORE_QUIET,
    _LIMIT_RESUME_PROMPT,
    _LIMIT_STATE,
    _MAIL_ON_PROMPT,
    _MAIL_PRUNE_AFTER_S,
    _MAIL_STATE,
    _QUEUE_BOOT_GRACE,
    _QUEUE_DRAIN_INTERVAL,
    _QUEUE_IDLE_SETTLE,
    _QUEUE_IDLE_SETTLE_MARKER,
    _QUEUE_REARM_IDLE,
    _QUEUE_REBOOT_COOLDOWN,
    _QUEUE_SEND_COOLDOWN,
    _QUEUE_STATE,
    _dialog_on_screen,
    _drain_mailboxes,
    _drain_one_mailbox,
    _drain_one_queue,
    _drain_prompt_queues,
    _half_written,
    _human_at_keys,
    mail_held as _mail_held,
    gate_full_reason as _queue_gate_full_reason,
    wait_why as _queue_wait_why,
    wait_since as _queue_wait_since,
    _idle_settled,
    _limited_titles,
    _live_limit_reset,
    _mail_provider_name,
    _mail_type,
    _meter_is_about_this_session,
    _pane_holds_agent,
    _prompt_queue_drain_loop,
    _queue_wants_turn,
    _refresh_limit_state,
    _resume_on_usage_reset,
    _send_consumed,
    _send_queued_item,
    _session_limited_until,
    _typing_held,
    _watch_limited_sessions,
    _watch_one_limited,
)
from backend.web.core.red_zone_driver import (
    _RZ_SYNC_CAP,
    _clean_rel_arg,
    _green_preview,
    _live_breaches,
    _live_repo_roots,
    _pr_committed_changed,
    _pr_content_ref,
    _red_zone_breaches_for,
    zone_hits_for_paths,
    _rz_changed_paths,
    _rz_doc,
    _rz_exempt_ids,
    _rz_green_exempt,
    _rz_hard,
    _rz_repo,
    _rz_resync_after,
    _sessions_on_worktree,
    _shared_zone_author,
    _shared_zones_body,
    _uncommitted_zone_breaches,
    _zone_breach_message,
)
from backend.web.addons import AppContext as _AddonContext, register_addons
from backend.web.routes import peer as _peer_routes
from backend.web.routes import peer_sessions as _peer_session_routes
from backend.web.routes import chat as _chat_routes
from backend.web.routes import guests as _guest_routes
from backend.web.routes import devices_anywhere as _devices_anywhere_routes
from backend.web.routes import team_runs as _team_runs_routes
from backend.web.routes import flights as _flights_routes
from backend.web.routes import sky as _sky_routes
from backend.web.core import voice_actions as _voice_actions
from backend.web.routes import speech as _speech_routes
from backend.web.routes import voice as _voice_routes
from backend.web.routes import memory as _memory_routes
from backend.web.routes import cleanup as _cleanup_routes
from backend.web.routes import file_facts as _file_facts_routes
from backend.web.routes import overlap as _overlap_routes
from backend.web.core import team_ops as _team_ops
from backend.web.routes import fair_share as _fair_share_routes
from backend.web.routes import self_watch as _self_watch_routes
from backend.web.routes import hub as _hub_routes
from backend.web.routes import feedback as _feedback_routes
from backend.web.routes import help as _help_routes
from backend.web.routes import help_report as _help_report_routes
from backend.web.routes import flock as _flock_routes
from backend.web.routes import review_notes as _review_notes_routes
from backend.web.routes import workspace_files as _workspace_files_routes
from backend.web.routes.peer import (
    _peer_body,
    _peer_call,
    _peer_remote_refusal,
    _peer_service,
)
from backend.web.routes.team_runs import _run_error
from backend import gitutil as _gitutil

# --------------------------------------------------------------------------- #
# Engine bootstrap
# --------------------------------------------------------------------------- #
log.Initialize(False)

_STATIC = Path(__file__).parent / "static"


# Background asyncio tasks started by the lifespan; cancelled on shutdown.
_BG_TASKS: list = []

# Set near the static mount once `app` + `ENGINE` exist; the lifespan reads them
# at startup (by which point they're populated).
ADDONS: list = []
_ADDON_CTX = None


def _register_task(coro):
    """Track a background asyncio task so the lifespan cancels it on shutdown.

    Finished tasks remove themselves so short-lived per-request tasks (session
    starts, PR reviews) don't accumulate for the life of the server.
    """
    t = asyncio.create_task(coro)
    _BG_TASKS.append(t)

    def _discard(task):
        try:
            _BG_TASKS.remove(task)
        except ValueError:  # already cleared by lifespan teardown
            pass

    t.add_done_callback(_discard)
    return t


def _banner_for_stdout(banner: str) -> bool:
    """Whether the startup banner goes to stdout. Local mode prints no mobile
    box (see _mobile_banner), only a one-line phone hint — and run.py's
    preflight prints that inside its three-steps block when it says so
    (``MINDFLOCK_PREFLIGHT_PHONE_HINT``): printed here too, it raced that
    block and landed in the middle of it."""
    if not banner:
        return False
    return not (
        os.environ.get("MINDFLOCK_PREFLIGHT_PHONE_HINT") == "1"
        and banner.strip().startswith("Phone:")
    )


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    """Start background loops + addon startup hooks; tear everything down on exit.

    Replaces the old scattered ``@app.on_event("startup")`` hooks with one
    deterministic place that also CLEANS UP (the old code never cancelled the
    reload / cursor-adopt loops, and leaked the MindFlock child). The referenced
    loops/banner are module-level functions defined further down; they exist by
    the time this runs.
    """
    # Repair PATH first: a GUI-launched backend inherits a minimal PATH (no
    # shell profile), so install detection (Settings → Agent CLIs) and every
    # CLI we spawn would otherwise miss tools that work fine in the terminal.
    # Idempotent + never raises; runs before we serve any request.
    try:
        from backend import pathenv

        await asyncio.to_thread(pathenv.ensure_enriched)
    except Exception:  # noqa: BLE001 — PATH repair must never block startup
        pass
    # A $CLAUDE_CONFIG_DIR / $CODEX_HOME naming an account's folder (a server
    # started inside a session on that account) leaves this environment
    # before anything is launched, so own-login sessions run in the own home
    # (profile_home.settle_inherited_homes). Not under pytest.
    if not _restart._under_pytest():
        try:
            from backend.providers import profile_home as _ph

            for var, path in _ph.settle_inherited_homes().items():
                if log.WarningLog is not None:
                    log.WarningLog.Printf(
                        "%s=%s names an account's folder: own-login sessions "
                        "use the CLI's default home; history is not shared",
                        var,
                        path,
                    )
        except Exception:  # noqa: BLE001 — never block startup
            pass
    # With herdr: a session host an older MindFlock started hands its sessions
    # to one running this code, before anything talks to a session. With tmux
    # nothing of the session host is imported.
    if mux.uses_host() and not mux.IS_WINDOWS:
        try:
            from backend.session.winmux import client as _host_client

            await asyncio.to_thread(_host_client.refresh_host)
        except Exception:  # noqa: BLE001 — the old host still answers
            pass
    # Give the event bus the server loop so user shell hooks (B3) can be
    # spawned fire-and-forget even when emit() happens on a worker thread.
    _events.BUS.set_loop(asyncio.get_running_loop())
    # The person this device belongs to (core.person): an existing store gets
    # its id on this first load, before anything stamps a session with it.
    try:
        await asyncio.to_thread(_person.ensure_id)
    except Exception:  # noqa: BLE001 — never block startup on a label
        pass
    # Flock mode's flags hold the words each prompt carries: an upgrade may
    # have changed the default ones, so sessions already in the mode get the
    # current words (core.flock_mode). Not under pytest: the real flag dir.
    if not _restart._under_pytest():
        try:
            await asyncio.to_thread(_flock_mode.rewrite_all)
        except Exception:  # noqa: BLE001 — never block startup on a flag
            pass
    # One name per session (core.rename): the aliases recorded before a
    # rename renamed become the sessions' real titles, once. Not under pytest:
    # ENGINE is the developer's real state there.
    if not _restart._under_pytest():
        try:
            # A title holding "/" (created before create refused one) 404s on
            # every per-session route — it can't even be closed: rename it.
            await asyncio.to_thread(
                _rename.migrate_unsafe_titles, sys.modules[__name__]
            )
        except Exception:  # noqa: BLE001 — never block startup on a migration
            pass
        try:
            await asyncio.to_thread(_rename.migrate_once, sys.modules[__name__])
        except Exception:  # noqa: BLE001 — never block startup on a migration
            pass
        # Settings › Experimental (core.experimental): on the first 1.0
        # start, keep on what this computer already used; the rest start off.
        try:
            from backend.web.core import experimental as _experimental

            await asyncio.to_thread(_experimental.seed_once)
        except Exception:  # noqa: BLE001 — never block startup on a migration
            pass
        # Nothing is removed by itself in 1.0 (core.tidy_default): an "auto"
        # chosen before is switched to off, once, and the UI says so.
        try:
            from backend.web.core import tidy_default as _tidy_default

            await asyncio.to_thread(_tidy_default.switch_once)
        except Exception:  # noqa: BLE001 — never block startup on a migration
            pass
    # Voice: warmed at boot only when "Read everything" is on (lines will be
    # spoken with nobody asking), 6 s after start on a daemon thread;
    # otherwise a local voice host (Voice Lab, gigabytes) is woken by the
    # first client actually using voice (GET /api/voice). MINDFLOCK_VOICE_WARM=0
    # skips it (the test suite: a warm-up thread left by one app's lifespan
    # would otherwise load a model into the next test).
    if os.environ.get("MINDFLOCK_VOICE_WARM", "1") != "0":
        try:
            from backend.web.core import speech as _speech_warm

            # Recognition is warmed by the speech router's own lifespan
            # (routes/speech.py → core.speech.warm_stt_at_boot: local
            # recognition's models — Moonshine or whisper's streaming one,
            # and the accurate pass's — 8 s in, when ``local`` is set).
            if _voice.say_all():
                _speech_warm.warm_in_background("tts", delay_s=6.0)
        except Exception:  # noqa: BLE001 — warming is best effort
            pass
    # "Read everything" survived the restart: the live sessions' hooks must
    # know the marker (a session launched by an older build does not).
    try:
        if _voice.say_all():
            await asyncio.to_thread(repin_voice_hooks)
    except Exception:  # noqa: BLE001 — enrichment
        pass
    # Adopt loop: pull in instances written by other processes (TUI/pipeline).
    _register_task(_reload_loop())
    # Instances tick: the side effects that used to piggyback on the browser's
    # GET /api/instances poll (budget-crossing notifications, auto check-run
    # kicks, *_changed events, the addon sessions snapshot). Always-on so they
    # keep firing with zero clients connected; the GET is now read-only.
    _register_task(_instances_tick_loop())
    # The transfer inbox: drop unfinished transfers that went idle or ran out
    # of time even when no new one arrives (core.inbox.prune_partials).
    _register_task(_inbox_partials_loop())
    # Red zones: keep every live worktree's guard file current, re-arm hooks
    # that were disarmed, and turn the tool feed into blocked/breached/
    # tampered events. Its own loop (not a piggyback on the instances tick) so
    # its git work can never slow the sidebar snapshot. Off under pytest (see
    # _RED_ZONE_LOOP_ENABLED): ENGINE is the developer's real state there.
    if _red_zone_loop_enabled():
        _register_task(_red_zone_loop())
    # The agent panes' descendants, seen while each session lives (judge 15,
    # X5): one reparented later is still known to be its agent's at Close.
    if _agent_seen_loop_enabled():
        _register_task(_agent_seen_loop())
    # Cursor auto-adopt: always runs; checks its runtime flag each tick.
    _register_task(_cursor_autoadopt_loop())
    # Prompt-queue drain: feed queued prompts to idle agents (keeps runs going
    # unattended and resumes them the moment usage returns after an outage).
    _register_task(_prompt_queue_drain_loop())
    _register_task(_autopilot_loop())
    # Team runs: start queued work as slots free up, carry each member along
    # its lane (through the autopilot above), surface what needs you. Off
    # under pytest like the red-zone loop — ENGINE is the developer's real
    # state there.
    if _team_run_loop_enabled():
        _team_run_driver.subscribe()
        _register_task(_team_run_driver.run_loop())
    # Flights: carry each flight along its plan (ship steps through the
    # autopilot above, prompts through the queue). Off under pytest like the
    # team-run loop — ENGINE is the developer's real state there.
    if _team_run_loop_enabled():
        _flight_driver.subscribe()
        _register_task(_flight_driver.run_loop())
        # What each session is about (core.session_topics): read once a
        # turn ends, never polled.
        _session_topics.subscribe()
    # Unattended runs (core.unattended): a scheduled / automatic run that
    # didn't succeed is told once, with why; the missed-run watchdog; the
    # linked devices' own items. Off under pytest like the flight loop.
    if _team_run_loop_enabled():
        from backend.web.core import unattended as _unattended_loop

        _register_task(_unattended_loop.run_loop())
    # PR watch: a note to a session between its turns when its PR changes
    # (core.pr_watch). Reads the published rows and the bus, polls nothing.
    # Off under pytest like the team-run loop.
    if _team_run_loop_enabled():
        from backend.web.core import pr_watch as _pr_watch_loop

        _pr_watch_loop.subscribe()
        _register_task(_pr_watch_loop.run_loop())
    # The ticket a session came from: its state on the board, now and then
    # (core.session_tickets). Off under pytest like the team-run loop.
    if _team_run_loop_enabled():
        _register_task(_session_tickets.run_loop(lambda: list(ENGINE.instances)))
    # While you were away (core.away): the landings it counts, from the bus.
    if _team_run_loop_enabled():
        from backend.web.core import away as _away_log

        _away_log.subscribe()
    # Worker order: release an orchestrator's held workers when their turn
    # comes, land their fences first (core.worker_order). Off under pytest
    # like the team-run loop.
    if _team_run_loop_enabled():
        _register_task(_worker_order_driver.run_loop())
    # The idea backlog's picker: starts the top waiting idea when there are
    # free cycles (core.idea_backlog). Off under pytest like the team-run loop.
    if _team_run_loop_enabled():
        from backend.web.core import idea_backlog as _idea_backlog_loop

        _register_task(_idea_backlog_loop.run_loop())
    # So the autopilot driver, which runs its blocking half in worker threads, can
    # still start an edge watcher (asyncio.create_task needs the loop).
    _live_stage.set_loop(asyncio.get_running_loop())
    _register_task(_window_refresh_loop())
    # Ctrl+F ahead of time: keep agent panes' find indexes current, build
    # missing ones where nobody is looking (see _find_index_tick).
    _register_task(_find_index_loop())
    # No tmux attach client outlives its terminal socket (core.terminal_ws).
    _register_task(_terminal_ws.run_sweep_loop())
    # A turn's reply goes out the moment the Stop hook files it, not on the
    # next 4s instances tick (see _reply_watch_loop).
    _register_task(_reply_watch_loop())
    # Likewise a permission/choice dialog: on the row within ~0.3s of being
    # drawn, not on the next 4s tick (see _dialog_watch_loop).
    _register_task(_dialog_watch_loop())
    # Verify: watch origin until each generated test plan's work reaches the
    # live branch, and poll the verify sessions that are working through one.
    _register_task(_test_plans_due_loop())
    # Tailnet device discovery + remote session snapshots (multi-device mode).
    _register_task(_remote.discovery_loop(_server_port()))
    _register_task(_remote.instances_loop())
    # Settings sync across the paired devices (a no-op tick while it's off).
    _register_task(_settings_sync.sync_loop())
    # Reach my devices from anywhere: the private tunnel, this device's
    # address in the user's GitHub, and the others' (a no-op tick while off).
    # Its origin is this server's own port, passed as discovery's is — but
    # never the 8765 guess: unknown means the tunnel refuses to start.
    from backend.web.core.mobile_access import server_port_known

    _register_task(_devices_anywhere.run_loop(server_port_known()))
    # Engine updates: re-exec onto a finished install with no browser tab
    # open (core.update_watch), and announce a newer release (update.available).
    _register_task(_update_watch.watch_loop())
    # Shared phone link: keep the Tailscale Service advertisement applied —
    # re-serve when its serve config vanished or this device's tags changed
    # (a no-op tick while general.shared_link is off).
    _register_task(_shared_link.recheck_loop(_server_port))
    # Tailscale mode came up bound to every interface because tailscaled
    # wasn't running yet (run.py's fallback): narrow the bind once it is
    # (core.tailnet_bind). Never registered otherwise — nor in tests.
    if _tailnet_bind.fell_back():
        _register_task(_tailnet_bind.rebind_loop())
    # Peer links: a no-op unless enabled in settings (no identity, no socket).
    try:
        await _peer_service().start()
    except Exception as err:  # noqa: BLE001 — never block startup
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("peer service start failed: %v", err)

    # Non-critical warmups run in the background so the server answers its
    # first request immediately instead of waiting on shell-outs (the
    # Tailscale banner probe alone can hang for seconds on a machine without
    # tailscale).
    async def _startup_warmups() -> None:
        # Tailscale mode is on but this process came up bound to 127.0.0.1 (a
        # `serve local` that predates the toggle, or a CS_WEB_MODE inherited
        # from somewhere): the setting isn't in effect, and the fix is a
        # restart — so take it, up to core.restart's attempt cap. Everything
        # below would be work done by a process on its way out.
        if await asyncio.to_thread(_restart.auto_restart_for_tailscale):
            return
        # Apply the persisted terminal scroll speed to already-running sessions.
        try:
            await asyncio.to_thread(apply_scroll_speed)
        except Exception:  # noqa: BLE001
            pass
        # The local speech models' packages, after an engine rebuild that
        # dropped them (core.speech_install.start_self_heal: once per boot,
        # nothing when they are there or were never installed).
        try:
            from backend.web.core import speech_install as _speech_install

            await asyncio.to_thread(_speech_install.start_self_heal)
        except Exception:  # noqa: BLE001
            pass
        # Verify runs created before the `hidden_by` flag existed were kept off
        # the rail by their title alone; flag the ones a checklist still names
        # so upgrading does not list every old run as work (idempotent).
        try:
            await asyncio.to_thread(_backfill_hidden_verify_sessions)
        except Exception:  # noqa: BLE001
            pass
        # Pasted screenshots are transient: every restart clears them all (each
        # new paste also prunes its directory to the newest _PASTE_KEEP).
        try:
            await asyncio.to_thread(_clear_all_pastes)
        except Exception:  # noqa: BLE001
            pass
        # The shared phone link (general.shared_link): advertise this device as
        # a host of the fleet's one Tailscale Service before the banner, which
        # then prints that URL instead of this machine's own.
        try:
            await asyncio.to_thread(_shared_link.apply, _server_port())
        except Exception:  # noqa: BLE001
            pass
        # Mobile/Tailscale banner (probes shell out -> keep off the event loop).
        # A person's terminal gets the full banner (token + QR). Anywhere
        # else stdout goes — the login service's journal, the desktop app's
        # server log, a pipe, a file — gets the copy without them, as does
        # the log file (mindflock.log is served back out via GET /api/logs).
        try:
            banner = await asyncio.to_thread(_mobile_access.console_banner)
            if _banner_for_stdout(banner):
                print(banner, flush=True)
            if log.ErrorLog is not None:
                try:
                    log.ErrorLog.Printf(
                        "%s",
                        await asyncio.to_thread(lambda: _mobile_banner(for_log=True)),
                    )
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass
        # Same URL, second channel: if ntfy is configured and Tailscale is up,
        # the phone gets the /m URL as a push (without the token) so reaching
        # the mobile view doesn't require being at this console to read it.
        await mobile_announce.announce(mobile_announce.REASON_STARTUP)

    _register_task(_startup_warmups())
    # Held offline (core.held): with general.revive_on_start off (the
    # default) every session whose agent died with the last server is held
    # until a person presses Start — decided HERE, before the first request,
    # so a pane reattaching right after boot is already refused (4424). One
    # notice after the quiet window says how many. Off under pytest — ENGINE
    # is the developer's real state there.
    # Ends the last server answered but did not finish (core.
    # session_teardown): the journal is replayed BEFORE anything looks at
    # which agents are down, so their tmux names are marked as ending and
    # nothing relaunches them. The work itself runs on the teardown pool.
    # Off under pytest — it stops tmux sessions and removes folders.
    if not _restart._under_pytest():
        try:
            await asyncio.to_thread(_session_teardown.replay, ENGINE)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("teardown replay failed: %v", err)
    if _hold_on_start_enabled():
        _boot_hold = await asyncio.to_thread(_revive.hold_on_boot)
        if _boot_hold.get("total"):
            _register_task(_revive.announce_held())
    # Background revive (core.revive): the opt-in old behaviour — after the
    # boot quiet window, relaunch every session whose agent was running at
    # shutdown. Off under pytest — ENGINE is the developer's real state
    # there, and this LAUNCHES agents.
    if _revive_on_start_loop_enabled():
        _register_task(_revive.run_on_start())
    # Sleeping agents (core.sleep): stop the CLI (and its MCP servers) of an
    # agent idle and unwatched for general.sleep_idle_minutes, to give its
    # memory back. Off under pytest — ENGINE is the developer's real state,
    # and this KILLS agents.
    if _sleep_loop_enabled():
        _register_task(_sleep.run_loop())
    # Finished sub-sessions close themselves (core.auto_close): a worker an
    # agent spawned that reported done/failed, sits idle and has its work
    # merged is CLOSED (worktree kept) after general.auto_close_grace_minutes.
    # Off under pytest — ENGINE is the developer's real state, and this
    # CLOSES sessions.
    if _auto_close_loop_enabled():
        _register_task(_auto_close.run_loop())
        # A quiet session (core.quiet_sessions: a to-do's or a follow-up's
        # agent check) closes itself once its check is over and it is idle.
        # Same gate: off under pytest, and it CLOSES sessions.
        _register_task(_quiet_sessions.run_loop())
        # Turn ends of sessions an agent on another device started here go
        # back to that session's inbox there (core.remote_origin).
        _register_task(_remote_origin.run_loop())
    # One model spent while the plan has room ("your Fable limit resets …"):
    # step the session down a model and carry on (core.model_downshift).
    # Off under pytest — ENGINE is the developer's real state, and this
    # TYPES into agents.
    if _model_downshift_loop_enabled():
        from backend.web.core import model_downshift as _model_downshift

        _register_task(_model_downshift.run_loop())
    _register_task(_memory_watch_loop())
    # WSL: a Windows drive mount that has gone bad (every path answers EIO
    # until it is remounted) is repaired within a minute (core.drive_watch).
    # Returns at once off WSL. Off under pytest (the drive and the To-do list
    # are the developer's real ones there).
    if not _restart._under_pytest():
        from backend.web.core import drive_watch as _drive_watch

        _register_task(_drive_watch.run_loop())
    # Server-as-a-service round (off under pytest: the config dir, the tmux
    # server and the machine's sleep are the developer's real ones there):
    # the hourly state.json backup ring and a restored-from-backup to-do
    # (core.state_backup); saving each changed agent pane's scrollback to
    # disk (core.scrollback_store); holding a sleep lock while agents work
    # (core.keep_awake, general.keep_awake, off by default).
    if not _restart._under_pytest():
        _register_task(_state_backup.run_loop())
        try:
            await asyncio.to_thread(_state_backup.announce)
        except Exception:  # noqa: BLE001 — a notice never blocks startup
            pass
        _register_task(_scrollback.run_loop(sys.modules[__name__]))
        _register_task(_keep_awake.run_loop())
    # Per-session memory sampler + logs/memory.jsonl (core.memory_watch), on
    # the ticks' own pool. Off under pytest (ENGINE is the real state there).
    if _memory_watch.enabled():
        _register_task(_memory_watch.run_loop(sys.modules[__name__]))
    # MindFlock's own processes (core.self_watch): the server, the shared MCP
    # servers, the pipeline, tmux… measured each minute; an idle runaway
    # shared server is restarted, the rest asked about. Off under pytest.
    if _self_watch.enabled():
        _register_task(_self_watch.run_loop(sys.modules[__name__]))
    else:  # MINDFLOCK_SELF_WATCH=0: off means off, ceilings placed earlier too
        _register_task(asyncio.to_thread(_self_watch.lift_when_off))
    # Long commands (core.long_commands): a command an agent started that
    # has run past general.long_command_minutes while still busy — said once
    # per process, never inside the boot quiet window. Linux; off under
    # pytest.
    if _long_commands.enabled():
        _register_task(
            _long_commands.run_loop(
                sys.modules[__name__], _announce_long_command, _in_boot_quiet
            )
        )
    # The agents' cgroups (core.agent_cgroups): jobs moved out of each
    # agent's protected group, and the all-agents memory cap kept by slowing
    # the jobs rather than every agent. Linux only; off under pytest.
    if _agent_cgroups.enabled():
        _register_task(_agent_cgroups.run_loop())
    # Fair share of the CPU (core.fair_share): heavy sessions step back
    # (CPUWeight, never a cap) while the CPU is busy, new ones get room;
    # cleared at start and stop. Linux only; off under pytest;
    # general.fair_share turns it off.
    if _fair_share.enabled():
        _register_task(_fair_share.run_loop(sys.modules[__name__]))
    # No agent runs on with no session (core.launch_guard): every Start asks,
    # under the lock a close takes, whether its session was closed meanwhile;
    # the net stops this MindFlock's own agents no session owns for a minute.
    from backend.web.core import launch_guard as _launch_guard

    _launch_guard.install()
    if _launch_guard.enabled():
        _register_task(_launch_guard.run_loop(sys.modules[__name__]))
    # Activity markers of sessions long gone (core.marker_sweep): the reply
    # watch rescans that directory on every hook write. Rare, bounded, on the
    # ticks' pool. Off under pytest (ENGINE is the real state there).
    from backend.web.core import marker_sweep as _marker_sweep

    if _marker_sweep.enabled():
        _register_task(_marker_sweep.run_loop(sys.modules[__name__]))
    # What a crash left in the temp dir, and the config home's own bounds
    # (core.made_by_us: logs, old safety copies). Off under pytest.
    from backend.web.core import made_by_us as _made_by_us

    if _made_by_us.enabled():
        _register_task(_made_by_us.run_loop(sys.modules[__name__]))
    # Shared conversation history that waits for a session to let go of an
    # account (core.history_sweep): retried every minute. Off under pytest.
    from backend.web.core import history_sweep as _history_sweep

    if _history_sweep.enabled():
        _register_task(_history_sweep.run_loop(sys.modules[__name__]))
    # Leftover worktrees (core.worktree_gc_driver): per cleanup.mode, collect
    # the provably safe ones (auto) or say once that there is space to
    # reclaim (ask, the default). Rare, on the ticks' pool; off under pytest.
    from backend.web.core import worktree_gc_driver as _worktree_gc

    if _worktree_gc.enabled():
        _register_task(_worktree_gc.run_loop(sys.modules[__name__]))
        # Finished sessions' folders go minutes after the close and Reopen
        # puts them back (core.finished_tidy_driver); same gate.
        from backend.web.core import finished_tidy_driver as _finished_tidy_driver

        _register_task(_finished_tidy_driver.run_loop(sys.modules[__name__]))
    # Setup trust (core.setup_trust): once per home, approve the repository
    # commands sessions — and provisioned checkouts on disk — were already
    # running before approvals existed, so nobody's fleet stops on the
    # upgrade (the first gate also runs it, whichever process gets there
    # first). Off under pytest (real ENGINE).
    if not _restart._under_pytest():
        from backend.web.core import setup_trust as _setup_trust

        async def _setup_trust_migrate() -> None:
            try:
                await asyncio.to_thread(_setup_trust.migrate_workspaces)
                await asyncio.to_thread(
                    lambda: _setup_trust.migrate(
                        _setup_trust.known_worktrees(sys.modules[__name__])
                    )
                )
            except Exception as err:  # noqa: BLE001 — unmigrated = asks
                if log.WarningLog is not None:
                    log.WarningLog.Printf("setup trust migration: %s", err)

        _register_task(_setup_trust_migrate())
    # Windows' own memory (backend.host_memory): inside WSL, one PowerShell
    # loop feeds memory_pressure so the gate and the shield see a short host,
    # not just the VM. A no-op elsewhere; off under pytest.
    if not _restart._under_pytest():
        try:
            from backend import host_memory as _host_memory

            _host_memory.start()
        except Exception:  # noqa: BLE001 - advisory: the guest reading stands
            pass
    # The all-agents memory ceiling (providers.agent_limits.FLEET_SLICE): put
    # its limits on now, before any agent launches, rather than at the first
    # launch. Linux with a user systemd only; idempotent. Off under pytest.
    if not _restart._under_pytest():
        try:
            from backend.providers import agent_limits as _agent_limits

            asyncio.get_running_loop().run_in_executor(
                None, _agent_limits.ensure_fleet_slice
            )
        except Exception:  # noqa: BLE001 — a guard never blocks startup
            pass
    # The launch gate's queue (core.launch_gate): what waited for memory when
    # the server stopped waits again — automatic starts, so through the gate,
    # one at a time. Off under pytest (ENGINE is the developer's real state).
    if not _restart._under_pytest():
        _session_create._LAUNCH_LOOP["loop"] = asyncio.get_running_loop()
        # Push every queue change (rows + system.memory_changed) instead of
        # leaving it to the 4 s tick and the UI's poll (core.launch_gate_push).
        _launch_gate_push.install(sys.modules[__name__], asyncio.get_running_loop())
        _back = await asyncio.to_thread(_launch_gate.restore)
        if _back and log.InfoLog is not None:
            log.InfoLog.Printf(
                "launch gate: %d launch(es) wait for memory again", _back
            )
    # Event-loop stall watchdog (core.loop_watchdog): a loop stuck for 10 s
    # appends every thread's stack + the memory reading to logs/stacks.log
    # by itself. Off under pytest (a slow CI box is no wedge).
    if _loop_watchdog_enabled():
        _register_task(_loop_watchdog.heartbeat_loop())
        _loop_watchdog.start()
    # The Map's snapshot warmer reads every open session's worktree — never
    # under pytest (ENGINE is the developer's real state there).
    if _code_map_warm_on_start_enabled():
        _register_task(_code_map_warm_on_start())
    # Addon startup hooks (e.g. the Assistant seeds its working dir here).
    for _addon in ADDONS:
        try:
            await _addon.on_startup(_ADDON_CTX)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("addon %s startup failed: %v", _addon.id, err)
    # Guest links on disk: bring their public address (a cloudflared quick
    # tunnel, core.guest_tunnel) back up — the name changes per process, so
    # the People screen shows the new URL to copy. Only with the gate on: a
    # tunnel to a gate-off server would be the whole machine on the internet.
    try:
        if _auth.auth_enabled() and _guests.any_links():
            _guest_tunnel.ensure()
    except Exception:  # noqa: BLE001 — the tunnel is best effort
        pass
    try:
        yield
    finally:
        # An orderly stop: supporting evidence for the next boot's
        # crash-or-shutdown call (core.revive.stop_evidence). Off under
        # pytest like the boot pass — the config dir is the developer's.
        if _hold_on_start_enabled():
            _revive.note_clean_stop()
        # The topics store's change still waiting its 2 s turn: written here,
        # not only at exit — uvicorn re-raises the SIGTERM it caught once the
        # lifespan is done, and a process ended by a signal runs no atexit
        # (tests/unit/test_session_topics.py).
        try:
            _session_topics.flush()
        except Exception:  # noqa: BLE001
            pass
        # The last scrollback save of every pane that changed, and the sleep
        # lock let go (it would go with the process anyway).
        if not _restart._under_pytest():
            try:
                await asyncio.to_thread(_scrollback.flush)
            except Exception:  # noqa: BLE001
                pass
            _keep_awake.KEEPER.release()
        try:
            await _guest_tunnel.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            await _devices_anywhere.stop()
        except Exception:  # noqa: BLE001
            pass
        # Addon shutdown hooks (reverse order), then cancel background tasks.
        for _addon in reversed(ADDONS):
            try:
                await _addon.on_shutdown(_ADDON_CTX)
            except Exception as err:  # noqa: BLE001
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("addon %s shutdown failed: %v", _addon.id, err)
        for _t in _BG_TASKS:
            _t.cancel()
        _BG_TASKS.clear()
        _loop_watchdog.stop()
        # Hand back this server's team-run leases: a restart drives (and
        # reconciles) its runs on the first pass instead of waiting out them.
        try:
            _team_runs.release_leases(_SERVER_BOOT_ID)
        except Exception:  # noqa: BLE001
            pass
        # Stop answering the shared phone link: a machine that is on but not
        # running MindFlock must not keep drawing the phone's traffic.
        try:
            await asyncio.to_thread(_shared_link.withdraw)
        except Exception:  # noqa: BLE001
            pass
        # End every sign-in opened here for another of your computers.
        try:
            from backend.web.core import remote_login as _remote_login

            await _remote_login.shutdown()
        except Exception:  # noqa: BLE001
            pass
        # Close the remote-proxy HTTP session (owned by backend.web.core.remote).
        try:
            await _remote.shutdown()
        except Exception:  # noqa: BLE001
            pass
        # Peer links: close the transport, the share sockets and proxies.
        try:
            await _peer_service().stop()
        except Exception:  # noqa: BLE001
            pass
        # The /api/events state ticker (F6) normally ends itself when the last
        # client disconnects; don't leave it running through shutdown.
        if _EVENTS_TICK_TASK is not None:
            _EVENTS_TICK_TASK.cancel()


app = FastAPI(title="MindFlock", lifespan=lifespan)


@app.exception_handler(Exception)
async def _unhandled_error(request, exc):
    """A route that raised: its traceback goes to ``mindflock.log`` and the
    answer is JSON naming the exception, so the client shows a reason instead
    of "MindFlock hit an error" over a log line that only says ``-> 500``
    (core.unhandled, imported at startup: an exception handler that imported
    lazily would fail the same way a half-deleted install fails a route)."""
    return _unhandled.answer(request, exc)


@app.middleware("http")
async def _revalidate_ui_assets(request, call_next):
    """Make browsers revalidate the UI assets on every load.

    Starlette's StaticFiles sends an etag/last-modified but no Cache-Control, so
    browsers apply *heuristic* caching and can serve a stale style.css/app.js
    after an edit (the page's HTML refreshes but its subresources don't). Tagging
    our own assets ``no-cache`` forces a cheap conditional GET (304 when
    unchanged), so edits always show up without a manual hard-refresh.
    """
    response = await call_next(request)
    path = request.url.path
    # Third-party vendor bundles (xterm.js ~283KB etc.) are versioned and never
    # edited in place — cache them hard so repeat loads don't refetch/revalidate
    # them. Our own hand-edited assets stay no-cache so edits show up on reload.
    if path.startswith("/vendor/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path in ("/", "/m") or path.endswith((".html", ".css", ".js")):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Endpoints the UI polls on a timer. Quiet by DEFAULT: every client polls
# /api/instances every 4s, and each log line is a lock + write + flush on the
# event loop, so logging them stalls concurrent requests and grows the log
# without bound. Errors and slow requests are still always logged. Set
# MINDFLOCK_LOG_QUIET=0 to log every request (comprehensive).
_LOG_QUIET = os.environ.get("MINDFLOCK_LOG_QUIET", "1").lower() not in (
    "0",
    "false",
    "no",
)
_LOG_QUIET_PREFIXES = ("/vendor/", "/static/")
_LOG_QUIET_PATHS = frozenset({"/api/instances", "/api/events", "/favicon.ico"})
# Keep access tokens (and phone links' one-time tickets) out of the log.
_LOG_TOKEN_RE = re.compile(r"((?:token|ticket)=)[^&]*")
_LOG_SLOW_MS = 1500.0


@app.middleware("http")
async def _checklist_store_errors(request, call_next):
    """Answer a checklist request whose STORE WRITE failed in words.

    ``test_plans._save`` re-raises — correctly: a write that did not land must
    not be reported as one — and every route below catches ``ValueError`` only.
    So a full disk, a read-only home or a permissions change came back as
    Starlette's plain-text 500, which the client renders as
    ``/api/test-plans/sc-1/result -> 500``: no sentence, nothing to act on, and
    an answer the person just recorded silently gone.

    Scoped to this feature's own paths, and to ``OSError`` — the one exception
    class the store raises for "the filesystem said no" — so nothing else in the
    app changes shape. 503, not 500: the request was fine and would work again
    once there is somewhere to write.
    """
    if not request.url.path.startswith("/api/test-plans"):
        return await call_next(request)
    try:
        return await call_next(request)
    except OSError as err:
        try:
            if log.ErrorLog is not None:
                log.ErrorLog.Printf(
                    "checklist store write failed on %s: %v", request.url.path, err
                )
        except Exception:  # noqa: BLE001
            pass
        return JSONResponse(
            {
                "error": "couldn't save the behaviors — %s. Nothing was recorded; "
                "try again once there is somewhere to write." % err
            },
            status_code=503,
        )


@app.middleware("http")
async def _activity_log(request, call_next):
    """Log every request to ``mindflock.log`` (Settings → System logs) so normal
    activity — not just errors — is visible: ``METHOD /path -> status ms client``.

    By default it logs everything. Set ``MINDFLOCK_LOG_QUIET=1`` to drop the UI's
    high-frequency poll endpoints (still logging them when they error or run
    slow). Logging is best-effort and never affects the response."""
    start = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        try:
            if log.InfoLog is not None:
                path = request.url.path
                ms = (time.monotonic() - start) * 1000.0
                quiet = _LOG_QUIET and (
                    path in _LOG_QUIET_PATHS or path.startswith(_LOG_QUIET_PREFIXES)
                )
                # A quiet endpoint is still logged when it errors or drags.
                if not quiet or status >= 400 or ms >= _LOG_SLOW_MS:
                    q = request.url.query
                    q = ("?" + _LOG_TOKEN_RE.sub(r"\1<redacted>", q)) if q else ""
                    client = request.client.host if request.client else "-"
                    log.InfoLog.Printf(
                        "%s %s%s -> %d %.0fms %s",
                        request.method,
                        path,
                        q,
                        status,
                        ms,
                        client,
                    )
        except Exception:  # noqa: BLE001 — logging must never break a request
            pass


# Compress text responses (the big win on cold load: app.js + style.css +
# xterm.js are ~510KB of uncompressed text → ~4x smaller gzipped). Added before
# the auth gate so auth stays OUTERMOST.
app.add_middleware(GZipMiddleware, minimum_size=1024)

# A request for an old title (a running agent's MCP server and hooks still say
# the name the agent was launched with) goes to the session it was renamed to
# (core.rename). Inside the auth gate and the device/peer routers.
app.add_middleware(_rename.RenamedTitleMiddleware, live=lambda: ENGINE.instances)

# Remote-device proxy: requests for `<device>::<title>` sessions are forwarded
# to the MindFlock server that owns them (backend.web.core.remote). Added
# BEFORE the auth gate so auth stays outermost — a request must pass the LOCAL
# token check before it can be proxied anywhere.
app.add_middleware(_remote.RemoteProxyMiddleware)

# Peer-link rows (`<peer>::<title>`, routes/peer_sessions.py): answered here
# (their terminal rides the peer link) instead of being proxied to a tailnet
# device of that name. Between the two: inside the auth gate, outside the
# device proxy.
app.add_middleware(_peer_session_routes.PeerRowsMiddleware)

# Home's agent asks, the person presses (core.home_agent): a close, delete,
# merge or push from Home's agent's tools is refused before any route or
# proxy runs. Inside the auth gate, outside the device and peer routers.
from backend.web.core import home_agent as _home_agent  # noqa: E402

app.add_middleware(_home_agent.Guard)

# Bearer-token auth gate (covers HTTP + websockets). Added AFTER the cache
# middleware so it sits OUTERMOST — auth is checked before anything else runs.
# No-op unless enabled (tailnet exposure / configured token / MINDFLOCK_AUTH=1).
app.add_middleware(_auth.AuthMiddleware)

# Outermost of all: record the transport peer, then apply the proxy-headers
# rewrite uvicorn would have (run.py turns uvicorn's own off). The Tailscale
# trust check reads the recorded peer — see backend.web.core.tailnet_trust.
app.add_middleware(_tailnet_trust.PeerCaptureMiddleware)


@app.post("/api/auth")
def auth_login(payload: dict) -> JSONResponse:
    """Validate a token and set the ``mf_auth`` cookie (login-page target).

    Always allowed through the gate (public path). Returns 401 on a bad token
    so the login page can show an error; never echoes the token back."""
    token = str((payload or {}).get("token", "") or "").strip()
    if not _auth.token_valid(token):
        return JSONResponse({"error": "invalid token"}, status_code=401)
    # The plain cookie plus this token's keyed copy, so signing in here never
    # signs the browser out of another device on the shared phone link.
    return _auth.set_auth_cookies(JSONResponse({"ok": True}))


# A state.json that no longer parses comes back from its newest backup
# BEFORE the engine reads it, and the ring of hourly backups gets this boot's
# copy (core.state_backup). Off under pytest: the config dir is the
# developer's real one there.
if not _restart._under_pytest():
    _state_backup.recover()
    _state_backup.snapshot()

# The process-wide Engine singleton (core.engine).
ENGINE = get_engine()


# --------------------------------------------------------------------------- #
# REST API
# --------------------------------------------------------------------------- #


# ---- The background ticks' own thread pool -------------------------------- #
# Every always-on tick (instances, state, dialog watch, Ctrl+F index, red zone,
# sleep) used to borrow asyncio's default executor — the same 12 threads
# (min(32, cpus + 4)) every ``await asyncio.to_thread`` in a request handler
# waits on. Under memory pressure a tick's git/tmux/gh children take minutes
# instead of milliseconds, the ticks hold their threads that long, and the
# handlers queue behind them: the app looks hung while the loop is idle. The
# ticks now share this small pool instead, so they can only slow each other,
# never a request. Bounded: a stuck tick waits its turn, it doesn't grow the
# process by another thread (each one is another glibc arena / stack).
_BG_POOL_WORKERS = 6
_BG_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=_BG_POOL_WORKERS, thread_name_prefix="mf-tick"
)


def _memory_low() -> bool:
    """Whether memory reads low or critical (:mod:`backend.memory_pressure`,
    cached 2 s) — the gate background work sheds on: Ctrl+F's pre-indexing,
    the PR lookups that spawn ``gh`` (a cached answer is served instead), the
    probe pool's width. Never raises; unknown is not low."""
    try:
        from backend import memory_pressure as _mem

        return _mem.is_low()
    except Exception:  # noqa: BLE001
        return False


#: The per-session probe pool's width: ``_PROBE_POOL_LOW`` while memory reads
#: low (each probe forks git/tmux/gh children; fewer at once is less to page
#: in when there is nothing left to page them into).
_PROBE_POOL_MAX = 8
_PROBE_POOL_LOW = 2


async def _in_bg_pool(fn, *args):
    """``await asyncio.to_thread(fn, *args)``, on the ticks' own pool
    (:data:`_BG_POOL`) rather than the default executor the request handlers
    use. The caller's contextvars ride along, as with ``to_thread``."""
    loop = asyncio.get_running_loop()
    ctx = contextvars.copy_context()
    return await loop.run_in_executor(_BG_POOL, functools.partial(ctx.run, fn, *args))


# ---- Short-TTL memo for the expensive per-session probes ------------------- #
# GET /api/instances is polled every ~4s by EVERY client (desktop + phone +
# the /api/events tick + the background instances tick), and the per-session
# probes it runs shell out to git/tmux or scan transcript files. The memo
# collapses those concurrent callers into at most one probe run per session
# per _PROBE_TTL (same pattern as _DIFF_STAT_CACHE: module dict + timestamps +
# a lock, since the HTTP poll runs in worker threads while the ticks run via
# to_thread). Keyed (probe, title) and guarded by a weakref to the instance
# (not id(), which the allocator reuses) so a recreated same-title session
# never serves the old instance's answer. TTL < the 4s poll, so any single
# poller still recomputes every tick; only extra concurrent pollers hit the
# memo (≤ ~2.5s-stale data, by design).
_PROBE_CACHE: Dict[tuple, tuple] = (
    {}
)  # (probe, title) -> (expires_mono, inst_ref, value)
_PROBE_CACHE_LOCK = threading.Lock()
_PROBE_TTL = 2.5


def _probe_cached(probe: str, inst, compute):
    """``compute()`` memoized ~_PROBE_TTL seconds per (probe, session)."""
    title = getattr(inst, "Title", "") or ""
    key = (probe, title)
    now = time.monotonic()
    with _PROBE_CACHE_LOCK:
        hit = _PROBE_CACHE.get(key)
        if hit and hit[0] > now and hit[1]() is inst:
            return hit[2]
    value = compute()
    try:
        ref = weakref.ref(inst)
    except TypeError:  # non-weakref-able stand-in (tests): don't memoize
        return value
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE[key] = (time.monotonic() + _PROBE_TTL, ref, value)
    return value


def _probe_seed(probe: str, inst, value):
    """Publish an already-computed probe result into the memo.

    The counterpart to :func:`_probe_cached`, for the caller that computed the
    value ITSELF and wants everyone else to reuse it. Same key, same TTL, same
    weakref guard — a non-weakref-able stand-in (tests) is simply not memoized,
    exactly as on the read path.

    This exists because the memo is shared by two 4s tickers that are NOT
    phase-locked (``_tick_state_changes`` and ``_instances_tick``). Whichever
    ran first filled the entry, so the *publishing* tick could SERVE a stage up
    to ``_PROBE_TTL`` (2.5s) older than the moment it published it — injecting a
    whole extra publish period into a stage flip, systematically, for the life
    of a server run depending on the startup offset. Seeding inverts that: the
    publisher computes and donates, every other reader still gets the memo's
    cost collapse.
    """
    title = getattr(inst, "Title", "") or ""
    try:
        ref = weakref.ref(inst)
    except TypeError:  # non-weakref-able stand-in (tests): don't memoize
        return value
    with _PROBE_CACHE_LOCK:
        _PROBE_CACHE[(probe, title)] = (time.monotonic() + _PROBE_TTL, ref, value)
    return value


def _free_untitled() -> str:
    """The next free ``untitled`` name (titles key ``ENGINE.instances``).

    Its own function because it is needed twice: once early, to name the
    instance, and again inside the registration lock — where the first answer
    may have gone stale while a repo was being prepared on another thread.
    """
    title = "untitled"
    n = 2
    branches = _session_branches()
    while (
        title in ENGINE.instances
        or _aliases.owner_of(title, branches)
        or _launch_gate.waiting(title) is not None
        or _session_teardown.pending(title)
    ):
        title = "untitled-%d" % n
        n += 1
    return title


def _provider_seeds_prompt(program: str) -> bool:
    """Whether a plain session's initial prompt must NOT be held in the prompt
    queue: the provider declares a ``prompt_arg`` (the launch command carries
    it), or the program is a bare shell — whose "prompt" the queue drain would
    type into bash, which runs it. An unknown program resolves to ``generic``
    with no ``prompt_arg`` and so reads as "no" (held, typed once idle); only
    a provider lookup that RAISES reads as yes."""
    try:
        exe = os.path.basename((program or "").split()[0]).lower()
    except IndexError:
        exe = ""
    if exe in _BARE_SHELLS:
        return True
    try:
        return bool(providers.resolve(program or "").launcher_spec().prompt_arg)
    except Exception:  # noqa: BLE001
        return True


def _session_branch_name(title: str) -> str:
    """The branch a plain worktree session titled ``title`` gets
    (``<branch_prefix><title>``, sanitized exactly as ``new_git_worktree``
    builds it); "" when the config cannot be read."""
    try:
        from backend.config import config as _config
        from backend.session.git.worktree import sanitize_branch_name

        return sanitize_branch_name(
            "{}{}".format(_config.LoadConfig().branch_prefix, title)
        )
    except Exception:  # noqa: BLE001 — the engine's own check is the backstop
        return ""


# The engine drops instances on its own too (another MindFlock deleted them —
# tombstone convergence); those removals get the same teardown
# (core.session_removal; registered here, where ENGINE exists).
ENGINE.add_removal_listener(_on_session_removed)
# A removed session's saved scrollback goes with it (core.scrollback_store).
_SESSION_REMOVED_HOOKS.append(_scrollback.drop_title)
# Its record (core.session_topics): kept 14 days when closed, gone when deleted.
_SESSION_REMOVED_HOOKS.append(_session_topics.on_removed)


def _drop_find_index(title: str) -> None:
    """A removed session's Ctrl+F index (a copy of its scrollback) goes with
    it, its shell tab's too (core.pane_scroll_find)."""
    name = tmux.to_mindflock_tmux_name(title)
    _pane_scroll_find.drop(name)
    _pane_scroll_find.drop(name + "_sh")
    _FIND_INDEX_SEEN.pop(name, None)


_SESSION_REMOVED_HOOKS.append(_drop_find_index)


def _forget_probes(title: str) -> None:
    """Drop the memoized probe RESULTS for one session, so the next read
    recomputes instead of serving a value from before an action.

    The freshness half of what used to be one function. Its callers are the
    workflow verbs — commit, push, make-PR, merge, and autopilot's own commit —
    which all want the same thing: "I just changed this session's git state,
    don't hand anyone a 2.5s-old stage". None of them wants the session's
    ROLLING STATE forgotten, and forgetting it was actively harmful: it wiped
    the record's ``worked_at``, so a session that had genuinely been working
    lost the evidence behind its turn-end announcement the moment you pressed
    Commit. That lives in :func:`_forget_session_state` now, which only the
    delete path calls.
    """
    with _PROBE_CACHE_LOCK:
        for k in [k for k in _PROBE_CACHE if k[1] == title]:
            _PROBE_CACHE.pop(k, None)
    _STAGE_LOW_MEMO.pop(title, None)
    _forget_tokens(title)


def _backfill_hidden_verify_sessions() -> int:
    """Flag the verify runs that predate ``hidden_by`` (startup, once).

    A live ``verify-…`` session that a checklist still names — as its current
    run or any run in its history — gets ``hidden_by: "verify"``, which is what
    kept it off the rail by title before the flag existed. The association is
    required: the prefix alone is the heuristic the flag replaces.
    """
    sessions: set = set()
    for plan in _test_plans.list_plans():
        sessions.add(str(plan.get("run_session") or ""))
        for run in plan.get("runs") or ():
            if isinstance(run, dict):
                sessions.add(str(run.get("session") or ""))
    sessions.discard("")
    return _hidden_sessions.backfill_verify(list(ENGINE.instances.keys()), sessions)


def _session_stage_cached(inst) -> dict:
    """``_session_stage(inst)`` memoized per session (see ``_probe_cached``)."""
    return _probe_cached("stage", inst, lambda: _session_stage(inst))


def _session_stage_fresh(inst) -> dict:
    """``_session_stage(inst)`` computed NOW, then donated to the memo.

    For the snapshot PUBLISHER (and the on-demand single-session read), which
    must never hand out a stage older than the publish it stamps. Everyone else
    keeps using :func:`_session_stage_cached`. See :func:`_probe_seed` for why
    the distinction is worth a second function.
    """
    return _probe_seed("stage", inst, _session_stage(inst))


# ---- The stage probe for sessions nobody is looking at ------------------- #
# The instances tick recomputes every session's stage each 4 s: ~10 git
# children per session (rev-parse, status, rev-list, symbolic-ref, remote),
# measured at 63 subprocesses and ~600 ms of child CPU per tick for 6 live
# sessions on the owner's box (2026-11-19). A session nobody has open in a
# terminal and nobody typed into for :data:`_STAGE_HANDS_ON_S` reuses its
# stage for up to :data:`_STAGE_LOW_TTL` when either
#   - memory reads low or critical (``_memory_low``), or
#   - its agent has read idle or offline for :data:`_STAGE_QUIET_S` (an agent
#     that commits is working while it does, so its own commit is always seen
#     at once; only a change made outside MindFlock can lag).
# A sleeping session (core.sleep: no agent, no tmux session) reuses its stage
# for :data:`_STAGE_SLEEP_TTL`, watched or not. So the stage pill (committed /
# pushed / PR) of a session in the background can lag 20 s, a sleeping one's
# five minutes. The workflow verbs (commit, push, PR, merge) drop the kept
# stage through ``_forget_probes``, so what they produce shows on the next
# tick. The activity probe (tmux, what needs-input rides on) is NOT stretched,
# nor the tick.
_STAGE_LOW_TTL = 20.0
_STAGE_HANDS_ON_S = 60.0
_STAGE_QUIET_S = 60.0
_STAGE_SLEEP_TTL = 300.0
#: title -> (computed monotonic, weakref(inst), stage dict).
_STAGE_LOW_MEMO: Dict[str, tuple] = {}


def _session_watched(title: str) -> bool:
    """Whether a person has ``title`` in front of them: a terminal pane open
    on it (core.ownership), or input from them in the last
    :data:`_STAGE_HANDS_ON_S`. Unknown reads as watched."""
    try:
        if _ownership.terminals(title) > 0:
            return True
    except Exception:  # noqa: BLE001
        return True
    return time.time() - float(_HUMAN_INPUT_AT.get(title, 0.0) or 0.0) <= (
        _STAGE_HANDS_ON_S
    )


def _stage_reuse_ttl(title: str) -> float:
    """How old a kept stage ``title`` may be served at this tick; 0.0 = compute
    it now (see the block comment above). Never raises."""
    try:
        if _sleep.is_sleeping(title):
            return _STAGE_SLEEP_TTL
    except Exception:  # noqa: BLE001
        pass
    if _session_watched(title):
        return 0.0
    if _memory_low():
        return _STAGE_LOW_TTL
    try:
        if _agent_state.quiet_seconds(title) >= _STAGE_QUIET_S:
            return _STAGE_LOW_TTL
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def _session_stage_for_tick(inst) -> dict:
    """The publisher's stage: :func:`_session_stage_fresh`, except that a
    session nobody is looking at reuses one computed in the last
    :func:`_stage_reuse_ttl` seconds (see the block comment above)."""
    title = getattr(inst, "Title", "") or ""
    ttl = _stage_reuse_ttl(title)
    if ttl > 0:
        hit = _STAGE_LOW_MEMO.get(title)
        if hit and time.monotonic() - hit[0] < ttl and hit[1]() is inst:
            # Donate the reused stage to the 2.5 s memo too, so any other
            # reader of the memo serves it instead of recomputing it.
            return _probe_seed("stage", inst, hit[2])
    value = _session_stage_fresh(inst)
    try:
        _STAGE_LOW_MEMO[title] = (time.monotonic(), weakref.ref(inst), value)
    except TypeError:  # non-weakref-able stand-in (tests): don't memoize
        pass
    return value


def _agent_activity_cached(inst, title: str) -> str:
    """``_agent_activity(inst, title)`` memoized per session (working/idle/…).
    ``listed``: its readers probe every session together, so liveness and the
    pane's facts come from one shared tmux listing (core.agent_state)."""

    def probe() -> str:
        if _agent_activity is not _agent_state._agent_activity:
            # Replaced (a test's two-argument stand-in): called as it always was.
            return _agent_activity(inst, title)
        return _agent_activity(inst, title, listed=True)

    return _probe_cached("activity", inst, probe)


#: How long a request for a session's text waits for its activity. A fresh probe
#: can ask the agent's CLI, which takes up to 8 s on a loaded machine.
_ACTIVITY_WAIT_S = 1.0


async def _agent_activity_soon(inst, title: str) -> str:
    """:func:`_agent_activity_cached`, waited for at most ``_ACTIVITY_WAIT_S``:
    after that the last value known for this session (``""`` when there is
    none), while the probe finishes in its thread and fills the memo."""
    probe = asyncio.ensure_future(
        asyncio.to_thread(_agent_activity_cached, inst, title)
    )
    done, _ = await asyncio.wait({probe}, timeout=_ACTIVITY_WAIT_S)
    if done:
        return probe.result()
    # Nobody waits for it any more: read its error so none is logged as lost.
    probe.add_done_callback(lambda f: f.cancelled() or f.exception())
    with _PROBE_CACHE_LOCK:
        hit = _PROBE_CACHE.get(("activity", title))
    return hit[2] if hit and hit[1]() is inst else ""


def _background_jobs(inst, title: str) -> Optional[list]:
    """The background jobs the session's CLI left running past its turn, as
    the activity probe last classified them (running / waiting / stuck), or
    None. Read after the activity probe, never a fresh process walk.

    Runs on every snapshot, so it is also where a job that first passes its
    expected duration is announced: ``session.job_past_expected``, once per
    job (claude_background.announce_past_expected dedupes it)."""
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        jobs = provider.background_jobs(tmux.to_mindflock_tmux_name(title)) or None
    except Exception:  # noqa: BLE001 — a probe never fails a poll
        return None
    if jobs:
        _announce_jobs_past_expected(title, jobs)
    return jobs


def _announce_jobs_past_expected(title: str, jobs: list) -> None:
    """Emit ``session.job_past_expected`` for each job in ``jobs`` that just
    passed its expected duration (never twice for one job). Never raises."""
    try:
        from backend.providers import claude_background as _bg

        due = _bg.announce_past_expected(jobs)
    except Exception:  # noqa: BLE001 — a probe never fails a poll
        return
    for job in due:
        expect_s = float(job.get("expect_s") or 0)
        elapsed = max(0.0, time.time() - float(job.get("started") or 0))
        head = (job.get("command") or "").strip().splitlines()[:1]
        _events.BUS.emit(
            "session.job_past_expected",
            session=title,
            data={
                "title": title,
                "job_id": job.get("id"),
                "command_head": (head[0] if head else "")[:80],
                "expect_s": expect_s,
                "elapsed_s": round(elapsed, 1),
                "state": job.get("state"),
                "detail": "Job on %s is past its expected ~%s — %s"
                % (
                    title,
                    _bg.format_duration(expect_s),
                    "still running" if job.get("state") == "running" else "still quiet",
                ),
            },
        )


def _session_last_turn_cached(inst) -> Optional[str]:
    """``_session_last_turn(inst)`` memoized per session (last-turn timestamp)."""
    return _probe_cached("last_turn", inst, lambda: _session_last_turn(inst))


def _session_last_say(inst) -> Optional[str]:
    """The session's spoken line (``core.spoken.spoken_for``: the reply's
    ``Say:`` line, else a digest), ≤ 320 chars, or None. One stat on the
    reply file; the provider's transcript reader behind the digest fallback
    is mtime-cached. Never raises."""
    try:
        return _spoken.spoken_for(getattr(inst, "Title", "") or "", inst).get("say")
    except Exception:  # noqa: BLE001 — the words are enrichment only
        return None


def _session_last_say_cached(inst) -> Optional[str]:
    """``_session_last_say(inst)`` memoized per session."""
    return _probe_cached("last_say", inst, lambda: _session_last_say(inst))


def _session_asking_cached(inst, activity: str) -> Optional[dict]:
    """The row's ``asking`` (core.asking.current: the dialog on ``clarify``,
    a prose question on ``idle``, else None), memoized per session. Cached
    reads only — the probe's own screen, the reply file, the provider's
    mtime-cached transcript — never a capture."""
    title = getattr(inst, "Title", "") or ""
    return _probe_cached("asking", inst, lambda: _asking.current(title, inst, activity))


def _session_draft(inst, activity: str) -> Optional[dict]:
    """The row's ``draft`` (core.draft: ``{"at"}`` while an idle agent's
    input box holds text a person typed and did not send, else None). Its
    own memo, keyed on the last human input; a capture only for an idle
    session typed into within the hour."""
    title = getattr(inst, "Title", "") or ""
    return _draft.for_row(title, inst, activity, _HUMAN_INPUT_AT.get(title, 0.0))


def _voice_on(title: str) -> bool:
    """Whether voice mode is on for ``title`` (``core.voice``; one stat)."""
    try:
        return _voice.is_on(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001
        return False


def _flock_on(title: str) -> bool:
    """Whether Flock mode is on for ``title`` (``core.flock_mode``; one stat)."""
    try:
        return _flock_mode.is_on(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001
        return False


def _flock_overlay(rows) -> None:
    """Stamp the LIVE ``flock`` and ``voice`` flags on this device's rows of
    a listing, in place. The listing serves the tick's cached snapshot for
    seconds at a time, and a flag the person just flipped must show on the
    very next poll — not on the next tick — or the pane control snaps back to
    its old state and looks slow. One stat per flag per row; never raises."""
    for r in rows:
        if isinstance(r, dict) and r.get("title") and not r.get("device"):
            r["flock"] = _flock_on(str(r["title"]))
            r["voice"] = _voice_on(str(r["title"]))


def _session_last_prompt_cached(inst) -> Optional[str]:
    """``_session_last_prompt(inst)`` memoized per session."""
    return _probe_cached("last_prompt", inst, lambda: _session_last_prompt(inst))


def _session_last_prompt_full_cached(inst) -> Optional[str]:
    """``_session_last_prompt_full(inst)`` memoized per session."""
    return _probe_cached(
        "last_prompt_full", inst, lambda: _session_last_prompt_full(inst)
    )


def _session_purpose_fields(inst, headline, headline_prompt) -> dict:
    """``{"purpose", "purpose_source"}`` for a full row: the stored purpose
    (core.session_purpose), and — when the session's meaningful prompts
    changed and memory is not low — one background call queued for them.
    Never blocks and never raises."""
    try:
        born = getattr(inst, "CreatedAt", None)
        inputs = _session_purpose.Inputs(
            title=inst.Title,
            repo=os.path.basename(os.path.normpath(getattr(inst, "Path", "") or "")),
            branch=getattr(inst, "Branch", "") or "",
            task=getattr(inst, "Task", "") or "",
            latest=headline_prompt or "",
            born=born.isoformat() if hasattr(born, "isoformat") else "",
        )
        return _session_purpose.row_fields(
            inst.Title, headline, inputs, schedule=not _memory_low()
        )
    except Exception:  # noqa: BLE001 — a label must never fail a row
        return {"purpose": headline or None, "purpose_source": "prompt"}


def _purpose_passthrough(rows: list) -> list:
    """Rows from other devices and peers carry the purpose their own server
    wrote; one that predates the field gets its task_headline, so every row
    has the same shape. In place; returns ``rows``."""
    for r in rows:
        if isinstance(r, dict) and "purpose" not in r:
            r["purpose"] = r.get("task_headline") or None
            r["purpose_source"] = "prompt"
    return rows


def _session_task_headline_cached(
    inst, prompt_full: Optional[str], prompt: Optional[str]
) -> "_task_headlines.TaskHeadline":
    """The sidebar's task line (core.task_headlines): the newest MEANINGFUL
    prompt as a short verb phrase plus that prompt, memoized per session like
    the prompt it is read from."""
    return _probe_cached(
        "task_headline",
        inst,
        lambda: _task_headlines.for_session(
            inst.Title,
            prompt_full,
            prompt,
            getattr(inst, "Task", "") or None,
            _session_conversation(inst),
        ),
    )


# ---- /api/events state tick (F6) ------------------------------------------ #
# *_changed events used to exist only as a side effect of GET /api/instances,
# so a headless websocket consumer (no browser polling) saw nothing but
# lifecycle events. While at least one /api/events client is connected, this
# ticker recomputes status/activity/stage every ~4s and pushes diffs through
# the same snapshot. The always-on _instances_tick_loop (P1) now drives the
# same emissions regardless of clients; the shared _EVENT_SNAPSHOT dedupe plus
# the ~2.5s probe memo keep the two tickers from double-emitting or doubling
# the git/tmux probe cost.
_EVENTS_TICK_INTERVAL = 4.0
_EVENTS_WS_CLIENTS = 0
_EVENTS_TICK_TASK = None

# Identifies THIS server process instance. Sent in the /api/events hello frame
# so a client can detect a server restart — the event seq counter resets to 0 on
# restart, so a client reconnecting with a stale ``?since=<high seq>`` from the
# previous instance would be skipped past every fresh event (server: seq <=
# last_seq is treated as already-delivered) and go silent. On a boot_id change
# the client resets its cursor and reconnects clean.
_SERVER_BOOT_ID = f"{int(time.time())}-{os.getpid()}"


def _tick_state_changes() -> None:
    """One pass of the /api/instances state computation, minus the token
    telemetry (the tick only needs what feeds *_changed events)."""
    for i in list(ENGINE.instances.values()):
        try:
            started = time.monotonic()
            status = getattr(i.Status, "name", str(i.Status)).lower()
            stage = _session_stage_cached(i).get("stage") or "agent"
            activity = _agent_activity_cached(i, i.Title)
            if _reply_superseded(i.Title, started):
                continue  # its reply was published while this was read
            _emit_state_changes(i.Title, status, activity, stage)
        except Exception:  # noqa: BLE001 — one bad session can't stop the tick
            pass


def _events_tick_redundant() -> bool:
    """Whether the always-on instances tick published within the last
    :data:`_EVENTS_TICK_INTERVAL`. It emits the same *_changed events for
    every session, so a pass of this ticker then would only rerun the probes
    (the memo is not phase-locked to the publisher, so it often missed)."""
    return time.time() - _SNAPSHOT_AT < _EVENTS_TICK_INTERVAL


async def _events_state_tick_loop() -> None:
    """Drive *_changed events while /api/events has clients; ends itself once
    the last client disconnects (restarted by the next connect). A pass is
    skipped while the instances tick's snapshot is fresh: this loop only
    covers for a publisher that is stalled or slow."""
    while _EVENTS_WS_CLIENTS > 0:
        try:
            if not _events_tick_redundant():
                await _in_bg_pool(_tick_state_changes)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(_EVENTS_TICK_INTERVAL)


def _ensure_state_ticker() -> None:
    """Start the state tick task if it isn't already running (called on the
    event loop by the websocket handler, so no thread races on the globals)."""
    global _EVENTS_TICK_TASK
    if _EVENTS_TICK_TASK is None or _EVENTS_TICK_TASK.done():
        _EVENTS_TICK_TASK = asyncio.create_task(_events_state_tick_loop())


# --- Window-refresh keepalive (roadmap E) ------------------------------------
# When enabled, sends a 1-token ping to a dedicated, connection-free (no-MCP)
# session per provider every N hours, to anchor that provider's rolling usage
# window on a schedule. Config + scheduling live in core.window_refresh; the
# tmux/launch machinery lives here.
_WINDOW_REFRESH_TICK = 60.0  # how often the loop checks whether a provider is due


def _window_session_name(program: str) -> str:
    """Deterministic tmux session name for ``program``'s window-refresh
    keepalive (``mf-window-<slug>``)."""
    slug = (
        re.sub(r"[^A-Za-z0-9_-]+", "-", program or "claude").strip("-")[:40] or "claude"
    )
    return "mf-window-" + slug


def _fire_window_refresh(program: str) -> bool:
    """Best-effort: ensure a minimal (no-MCP) session for ``program`` and send it
    a 1-token ping to anchor the usage window. Never raises."""
    prog = program or ENGINE.default_program()
    try:
        provider = providers.resolve(prog)
        name = _window_session_name(prog)
        scratch = os.path.join(config.GetConfigDir(), "window", name)
        os.makedirs(scratch, exist_ok=True)
        exists = (
            mux.run(
                ["tmux", "has-session", "-t=" + name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        )
        if not exists:
            cmd = provider.minimal_launch_command(scratch, name) or prog
            # An agent CLI like any other: the OOM killer's pick before us.
            cmd = providers.launch_script.oom_score_prefix() + cmd
            r = mux.run(
                ["tmux", "new-session", "-d", "-s", name, "-c", scratch, cmd],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if r.returncode != 0:
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf(
                        "window-refresh: failed to start %s: %s",
                        name,
                        (r.stderr or r.stdout).strip(),
                    )
                return False
            time.sleep(4.0)  # let the CLI reach its prompt before we type
        # A single "." is a ~1-token nudge that anchors the window.
        ok = _send_to_agent(name, ".", submit=True)
        if ok and log.ErrorLog is not None:
            log.ErrorLog.Printf("[MONITORING] window-refresh pinged %s", prog)
        return ok
    except Exception as err:  # noqa: BLE001 — keepalive must never crash the loop
        if log.ErrorLog is not None:
            try:
                log.ErrorLog.Printf("window-refresh error for %s: %v", prog, err)
            except Exception:  # noqa: BLE001
                pass
        return False


async def _window_refresh_loop() -> None:
    """Fire scheduled window-refresh pings forever (started by the lifespan)."""
    while True:
        try:
            due = _window_refresh.due_providers(time.time())
            for prog in due:
                ok = await asyncio.to_thread(_fire_window_refresh, prog)
                if ok:
                    _window_refresh.record_fired(prog, time.time())
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(_WINDOW_REFRESH_TICK)


# The per-session budget guardrail + lock (J5) — _session_budget_usd /
# _window_budget_usd / _check_session_budget / _budget_overrides /
# _set_budget_override / _forget_budget / _effective_budget /
# _budget_status_for / _budget_locked — moved to core.budget (imported above).


def _inst_or_404(title: str):
    """``(inst, error_response_or_None)`` — the shared instance-not-found gate.

    Mirrors :func:`_wt_or_409`: look ``title`` up in ``ENGINE.instances`` and,
    when it is missing, hand back the standard 404 ``JSONResponse`` for the
    route to early-return, keeping the not-found message + status identical
    across every handler."""
    inst = ENGINE.instances.get(title)
    if inst is None:
        return None, JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    return inst, None


@app.get("/api/instances/{title}/budget")
def get_budget(title: str) -> JSONResponse:
    """This session's cost-budget snapshot (cost / base / effective limit /
    raise expiry / locked flag) — what the pane's budget lock reads."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    try:
        cost = float(_session_tokens(inst).get("cost", 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        cost = 0.0
    return JSONResponse(_budget_status_for(title, cost))


#: The most a raise may set: this many times the larger of the session's
#: current budget and its spend, and never less than
#: :data:`BUDGET_RAISE_FLOOR_USD`. Room for any deliberate raise (two more
#: digits than today) while an infinity, a 1e308 or a slip of the keyboard is
#: refused instead of turning the budget off by another name.
BUDGET_RAISE_MAX_MULT = 100.0
BUDGET_RAISE_FLOOR_USD = 1000.0
#: The longest a timed raise may last (a year); longer is "for good".
BUDGET_RAISE_MAX_HOURS = 24.0 * 365


def _finite_number(v) -> Optional[float]:
    """``v`` as a finite float (a JSON number or a numeric string), else None."""
    if isinstance(v, bool):
        return None
    try:
        out = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if math.isfinite(out) else None


@app.post("/api/instances/{title}/budget/raise")
def raise_budget(title: str, payload: dict) -> JSONResponse:
    """Raise this session's budget. Body: ``{"limit": <usd>, "hours": <n>}``.
    For good when ``hours`` is left out (or null), is exactly 0, or
    ``"forever": true``; otherwise the raise expires after that many hours
    (then the global default applies again). 400 for a limit that is not a
    finite positive amount or is past :data:`BUDGET_RAISE_MAX_MULT` times the
    larger of the current budget and the spend (at least
    :data:`BUDGET_RAISE_FLOOR_USD`), and for hours that are not a finite
    number from 0 to :data:`BUDGET_RAISE_MAX_HOURS`."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    payload = payload if isinstance(payload, dict) else {}
    limit = _finite_number(payload.get("limit"))
    if limit is None or limit <= 0:
        return JSONResponse(
            {"error": "limit must be a positive dollar amount"}, status_code=400
        )
    try:
        spent = float(_session_tokens(inst).get("cost", 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        spent = 0.0
    spent = spent if math.isfinite(spent) else 0.0
    cap = max(
        BUDGET_RAISE_MAX_MULT * max(_effective_budget(title), spent, 0.0),
        BUDGET_RAISE_FLOOR_USD,
    )
    if limit > cap:
        return JSONResponse(
            {
                "error": "That is more than this session should need: at most $%.2f"
                % cap,
                "max": round(cap, 2),
            },
            status_code=400,
        )
    hours_raw = payload.get("hours")
    if payload.get("forever") is True or hours_raw is None:
        hours = 0.0
    else:
        hours = _finite_number(hours_raw)
        if hours is None or hours < 0 or hours > BUDGET_RAISE_MAX_HOURS:
            return JSONResponse(
                {
                    "error": "hours must be a number of hours from 0 (for good) to %d"
                    % BUDGET_RAISE_MAX_HOURS
                },
                status_code=400,
            )
    expires = None if hours <= 0 else time.time() + hours * 3600.0
    _set_budget_override(title, limit, expires)
    _events.BUS.emit(
        "session.budget_raised",
        session=title,
        data={"limit": limit, "expires": expires},
    )
    return JSONResponse(_budget_status_for(title, spent))


def _queue_summary(title: str, queues: dict) -> dict:
    """One session's prompt-queue summary (badge + drain state) — cheap."""
    q = queues.get(title)
    # Agents' messages waiting behind words a person left unsent (F14).
    held = _mail_held(title)
    if not q:
        out = {
            "pending": 0,
            "enabled": True,
            "loop": False,
            "wait_for_limit": True,
            "limited_until": 0.0,
        }
        if held:
            out["mail_held"] = held
        # A kept sentence needs no queue entry (core.send_outcome).
        out.update(_send_outcome.row_fields(title, entry={}))
        return out
    out = {
        "pending": len(q["items"]),
        "enabled": q["enabled"],
        "loop": q["loop"],
        "wait_for_limit": q["wait_for_limit"],
        # Epoch the queue is holding until (0 = not usage-limited). Lets
        # the pane's Queue tab show a live "resumes in MM:SS" badge.
        "limited_until": _session_limited_until(title),
    }
    # Why the queue can't relaunch its agent: the launch gate's own queue is
    # full (core.queue_driver). Omitted when nothing holds it.
    waiting = _queue_gate_full_reason(title)
    if waiting:
        out["waiting"] = waiting
        # "memory" while pausing new turns holds it (core.turn_pause).
        if _queue_wait_why(title):
            out["waits"] = _queue_wait_why(title)
            out["waits_since"] = _queue_wait_since(title)
    if held:
        out["mail_held"] = held
    # The newest send MindFlock could not confirm, the queue's held item and
    # the kept sentences (core.send_outcome).
    out.update(_send_outcome.row_fields(title, entry=q))
    return out


def _session_snapshot(i, queues: dict) -> dict:
    """One session's full /api/instances entry — runs every probe (git/tmux
    shell-outs plus a PR lookup when GitHub is reachable, transcript scans),
    each behind its ~2.5s memo."""
    d = _instance_json(i)
    # The publisher COMPUTES the stage and donates it to the memo; it must not
    # serve one the other 4s ticker filled up to 2.5s ago (see _probe_seed).
    # An idle or low-memory unwatched session's may be up to 20 s old.
    d.update(_session_stage_for_tick(i))
    # Mergeability, ONLY at the PR rung: it is two network round trips, and every
    # other stage is indifferent to it. None = "could not find out", which the UI
    # must treat as "leave the button alone", never as "cannot merge".
    d["merge_state"] = None
    d["memory"] = _memory_watch.row(i.Title)  # the sampler's last reading
    d["long_commands"] = _long_commands.for_session(i.Title)  # a list read
    d["fair_share"] = _fair_share.for_session(i.Title)  # None = nothing to show
    if d.get("stage") == "pr":
        try:
            _wt_ms = i.GetWorktreePath()
            _br_ms = _current_branch(_wt_ms) if _wt_ms else ""
            if _br_ms:
                d["merge_state"] = _pr_merge_state(_wt_ms, _br_ms)
        except Exception:  # noqa: BLE001 — a probe never fails a poll
            d["merge_state"] = None
    # The branch its work is measured against (memoised ~30 s): what the Git
    # menu's "Merge into <base> here" names for a project with no remote
    # (core.merge_here).
    try:
        d["base_branch"] = _session_base_branch(i) or ""
    except Exception:  # noqa: BLE001 — a probe never fails a poll
        d["base_branch"] = ""
    d["queue"] = _queue_summary(i.Title, queues)
    # A dict read off an already-loaded store, so it is computed fresh on BOTH
    # snapshot paths and therefore never needs a _SNAPSHOT_PROBE_KEYS carry-over.
    d["autopilot"] = _autopilot_dto(i.Title)
    d["flight"] = _flight_dto(i.Title, i)
    # The Verify pill (core.snapshot._row_verify → test_plans.verify_status):
    # {"state", "plan", "steps", "human_steps", "failed_steps", "detail",
    # "at"} or null — docs/web-api.md. A memoised read of the plans store.
    d["verify"] = _row_verify(i.Title)
    # A killed agent coming back by itself, or left Offline and why
    # (core.revive.auto_state) — a dict read, fresh on both snapshot paths.
    d["auto_revive"] = _revive.auto_state(i.Title)
    # The ticket it was started from and where it stands (core.session_tickets).
    d["ticket"] = _session_tickets.row_field(i.Title)
    d["waiting_for_memory"] = _launch_gate.waiting(i.Title)
    tok = _session_tokens(i)
    d["tokens"] = tok.get("out", 0)  # output tokens
    d["tokens_in"] = tok.get("in", 0)  # real input only (no cache)
    d["tokens_cache_read"] = tok.get("cache_read", 0)
    d["tokens_cache_write"] = tok.get("cache_write", 0)
    d["tokens_ctx"] = tok.get("ctx", 0)  # newest turn's context fill
    d["tokens_ctx_window"] = tok.get("ctx_window", 0)  # that model's window limit
    d["tokens_cost"] = tok.get("cost", 0.0)  # est. USD, priced from feed
    d["tokens_model"] = tok.get("model", "")
    # Per-session budget lock: when at/over the effective ceiling, the UI
    # blocks typing and offers a raise (temporary N hours / forever).
    d["budget"] = _budget_status_for(i.Title, d["tokens_cost"])
    d["activity"] = _agent_activity_cached(
        i, i.Title
    )  # working | clarify | limit | idle | offline
    # Epoch when the reported activity last changed, so the UI can rank how
    # long a session has been waiting (attention ordering + wedged-session
    # watchdog). 0 = unknown — a session with no live reading, e.g. offline.
    # This read used to name a key (``changed_epoch``) that nothing has ever
    # written, so it answered 0.0 for every session and the watchdog branch it
    # feeds never rendered once; ``agent_state.state_since`` is the real thing,
    # and every layer now writes it (see agent_state._verdict).
    d["activity_since"] = _agent_state.state_since(i.Title)
    # How the current idle ended, when "finished" would overclaim
    # (core.agent_io "Honest end states"): ``stopped_by_you`` (epoch of the
    # person's Escape / Ctrl+C) and ``end_unconfirmed`` ("probe" /
    # "no_report"). Dict reads.
    d.update(
        _agent_io.end_state_fields(
            i.Title, getattr(i, "Program", "") or "", d["activity"], d["activity_since"]
        )
    )
    # "It is asking you something" (core.asking): ``{kind: "dialog" |
    # "question", text, ts, dialog_id, parsed, source}`` or null — a dialog
    # while the activity reads clarify, a question the newest reply ended
    # on while it reads idle and nobody has answered.
    d["asking"] = _session_asking_cached(i, d["activity"])
    # Unsent text a person left in the agent's input box (core.draft):
    # ``{"at": <last human input>}`` or null — the UI's "Writing…".
    d["draft"] = _session_draft(i, d["activity"])
    # Moved here from another device and still held for its sender
    # (core.placement_handoff): ``{receiving, from, since}`` or null — the
    # rail's "arriving from …" with Cancel move.
    d["handoff"] = _placement_handoff_row(i.Title)
    d["move"] = _move_wait_row(i.Title)
    # Its last turn ended on an error the CLI reported itself (Claude's
    # StopFailure hook, core.agent_state.turn_failure_row): ``{"kind": "auth" |
    # "billing" | "limit" | "error", "error", "ts", "message"}`` or null — the
    # UI's "Signed out" / "Account problem". A file read, fresh on both paths.
    d["turn_failure"] = _agent_state.turn_failure_row(i, d["activity"])
    # Jobs the agent backgrounded and left running after its turn ended: why
    # an idle session is not finished yet (waiting), or what is wedged (stuck).
    d["background"] = _background_jobs(i, i.Title)
    # L3: latest-turn snippet (≤120 chars) for N-session triage, or null.
    d["last_turn"] = _session_last_turn_cached(i)
    # Voice: the line the phone speaks when this session's turn ends (the
    # reply's ``Say:`` line, else a digest; ≤320 chars, or null) and whether
    # the session is being talked to (its prompts carry the instruction).
    d["last_say"] = _session_last_say_cached(i)
    d["voice"] = _voice_on(i.Title)
    # Flock mode: every prompt asks for MindFlock workers (core.flock_mode).
    d["flock"] = _flock_on(i.Title)
    # The newest USER prompt (first line) — the panes pin it above the
    # terminal — and its whole body for the pin's hover/click expansion.
    d["last_prompt"] = _session_last_prompt_cached(i)
    d["last_prompt_full"] = _session_last_prompt_full_cached(i)
    # That prompt as a short verb phrase ("Fix pin bar below terminal") for
    # the sidebar's task line; "continue"/"yes"/MindFlock's own notes keep the
    # last real task (core.task_headlines). None when there is nothing.
    # task_headline_prompt is the prompt it was read from — the row's tooltip
    # (a later "continue" must not stand in for it).
    d["task_headline"], d["task_headline_prompt"] = _session_task_headline_cached(
        i, d["last_prompt_full"], d["last_prompt"]
    )
    # What the session is FOR, one sentence a cheap model wrote from its
    # meaningful prompts (core.session_purpose) — "model" — else the
    # task_headline — "prompt". A dict read: the model runs in the
    # background (one call per prompt hash), never on this path.
    d.update(_session_purpose_fields(i, d["task_headline"], d["task_headline_prompt"]))
    # What it was asked to do when it was created (Instance.Task) — the
    # pane's "Task:" line until the transcript names a newer prompt, and the
    # only one for an agent whose transcript MindFlock can't read.
    d["task"] = getattr(i, "Task", "") or None
    # O2/O3/O4: worktree setup + verification-gate state and the port block.
    try:
        wt = i.GetWorktreePath()
    except Exception:  # noqa: BLE001
        wt = ""
    d["setup"] = _wt_setup.setup_summary(wt) if wt else None
    d["check"] = _wt_setup.check_summary(wt) if wt else None
    d["approval"] = _setup_trust_mod.waits_row(i.Title)  # core.setup_trust
    pb = _ports.get(i.Title)
    d["ports"] = {"base": pb, "count": _ports.BLOCK_SIZE} if pb else None
    d["listening"] = _session_ports.row(i.Title)  # detected ports (cached)
    # Its agent isn't installed here or isn't signed in (core.agent_block):
    # the one reading every surface and Needs you share.
    d["agent_block"] = _agent_block.row_block(d)
    return d


# Probe-derived entry fields that the cheap (no-shell-out) path may carry over
# stale from the last published snapshot; the 4s tick recomputes them.
_SNAPSHOT_PROBE_KEYS = (
    "diff_stat",
    "has_origin",
    "stage",
    "stage_reset",
    "pr_url",
    "pr_merged",
    "failed_step",
    "failed_hook",
    "failed_at",
    "merge_state",
    "base_branch",
    "tokens",
    "tokens_in",
    "tokens_cache_read",
    "tokens_cache_write",
    "tokens_ctx",
    "tokens_ctx_window",
    "tokens_cost",
    "tokens_model",
    "budget",
    "activity",
    "activity_since",
    "stopped_by_you",
    "end_unconfirmed",
    "asking",
    "draft",
    "background",
    "last_turn",
    "last_say",
    "last_prompt",
    "last_prompt_full",
    "task_headline",
    "task_headline_prompt",
    "purpose",
    "purpose_source",
    "setup",
    "check",
)


#: A cheap row's activity before its session was ever probed (and carried
#: no published reading): the row says so instead of "idle". Readers show
#: it as Starting (words.row_status, the desktop's and the phone's state)
#: and count it as busy (prompt_router.busy_words, the move check).
UNREAD_ACTIVITY = "starting"


def _session_snapshot_cheap(i, queues: dict, prev: Optional[dict] = None) -> dict:
    """One session's /api/instances entry WITHOUT the expensive probes.

    Same key set as :func:`_session_snapshot`, but nothing here shells out to
    git/tmux (plus a PR lookup when GitHub is reachable) or scans transcripts:
    identity/status/queue/ports fields are
    computed fresh, and every probe-derived field is carried over from
    ``prev`` (this title's entry in the last published tick snapshot) when
    available — otherwise a null/zero placeholder the UI already renders (a
    paused session has ``diff_stat: null`` too). The always-on 4s tick fills
    in real values on the next poll; this keeps GET /api/instances instant on
    a cold boot instead of blocking seconds on the first full probe run."""
    d = _instance_json(i, cheap=True)
    d["stage"] = (
        "provisioning" if (not i.Started() and i.Status == Loading) else "agent"
    )
    d["stage_reset"] = False
    d["pr_url"] = None
    d["pr_merged"] = False
    d["merge_state"] = None
    d["base_branch"] = ""
    d["memory"] = _memory_watch.row(i.Title)  # a dict read, fresh on both paths
    d["long_commands"] = _long_commands.for_session(i.Title)  # a list read
    d["fair_share"] = _fair_share.for_session(i.Title)  # None = nothing to show
    d["queue"] = _queue_summary(i.Title, queues)
    d["autopilot"] = _autopilot_dto(i.Title)
    d["flight"] = _flight_dto(i.Title, i)
    # The Verify pill (core.snapshot._row_verify → test_plans.verify_status):
    # {"state", "plan", "steps", "human_steps", "failed_steps", "detail",
    # "at"} or null — docs/web-api.md. A memoised read of the plans store.
    d["verify"] = _row_verify(i.Title)
    d["auto_revive"] = _revive.auto_state(i.Title)
    # The ticket it was started from and where it stands (core.session_tickets).
    d["ticket"] = _session_tickets.row_field(i.Title)
    d["waiting_for_memory"] = _launch_gate.waiting(i.Title)
    d["tokens"] = d["tokens_in"] = 0
    d["tokens_cache_read"] = d["tokens_cache_write"] = 0
    d["tokens_ctx"] = d["tokens_ctx_window"] = 0
    d["tokens_cost"] = 0.0
    d["tokens_model"] = ""
    d["budget"] = _budget_status_for(i.Title, 0.0)
    # Never read yet (a session created a moment ago, or every session on a
    # cold boot before the first tick): not "idle", which every client reads
    # as free to take work while its first turn may be under way.
    d["activity"] = UNREAD_ACTIVITY
    d["activity_since"] = _agent_state.state_since(i.Title)
    d["stopped_by_you"] = d["end_unconfirmed"] = None
    d["asking"] = None
    d["draft"] = None
    d["handoff"] = _placement_handoff_row(i.Title)
    d["move"] = _move_wait_row(i.Title)
    d["background"] = None
    d["last_turn"] = None
    d["last_say"] = None
    d["voice"] = _voice_on(i.Title)  # one stat: fresh on both paths
    d["flock"] = _flock_on(i.Title)
    d["last_prompt"] = None
    d["last_prompt_full"] = None
    d["task"] = getattr(i, "Task", "") or None
    # No transcript read on this path: the remembered headline, else the
    # creation task's (the tick fills in the real one; ``prev`` wins below).
    d["task_headline"], d["task_headline_prompt"] = _task_headlines.for_session(
        i.Title, None, None, d["task"]
    )
    # The stored purpose, never a new call (``prev`` wins below).
    d.update(_session_purpose.row_fields(i.Title, d["task_headline"]))
    d["setup"] = None
    d["check"] = None
    pb = _ports.get(i.Title)
    d["ports"] = {"base": pb, "count": _ports.BLOCK_SIZE} if pb else None
    d["listening"] = _session_ports.row(i.Title)  # detected ports (cached)
    if prev:
        for k in _SNAPSHOT_PROBE_KEYS:
            if k in prev:
                d[k] = prev[k]
    return d


# ---- Force-starts that have not registered a session yet ------------------- #
# The registry lives in core.pending: the ingestion addon reads it too (its
# provisioning_kinds() is what greens the sidebar bars for UI-started work), so
# it can't live in this module without an import cycle. These aliases keep the
# call sites below (and the tests) reading the same as before.
_pending_add = _pending.add
_pending_drop = _pending.drop


def _pending_rows() -> list:
    """:func:`core.pending.rows` (accepted starts with no session yet), each
    with ``waiting_for_memory``: the launch gate's record while it is an
    agent-spawned create waiting for memory (core.launch_gate), else None."""
    out = _pending.rows()
    for r in out:
        r["waiting_for_memory"] = _launch_gate.waiting(str(r.get("title") or ""))
        r["verify"] = None  # no session yet, so nothing verified
        r["purpose"] = r.get("task_headline") or None
        r["purpose_source"] = "prompt"
    return out


_pending_has = _pending.has
_cached_session_title = _pending.cached_session_title


def _build_instances_snapshot() -> list:
    """The full sessions snapshot — READ-ONLY (the tick's producer path).

    All side effects that historically piggybacked on this computation (budget
    crossings, auto check-run kicks, *_changed events, the addon snapshot) live
    in :func:`_instances_tick`, driven by the always-on background loop. The
    expensive per-session probes go through the ~2.5s memo, so N concurrent
    pollers cost one probe run (values may be ≤ ~2.5s stale — by design).

    Sessions are probed in PARALLEL (small thread pool): each probe shells out
    to git/tmux (plus a PR lookup when GitHub is reachable), so the sequential
    cost was the SUM over sessions (seconds
    on big worktrees); now it's the slowest single session. Concurrent probing
    was already the steady state (N pollers + the tick race the same memo), so
    the pool introduces no new concurrency class."""
    # Per-session prompt-queue summary in one read (badge + drain state).
    queues = _prompt_queue.snapshot()
    # Snapshot: this runs in a worker thread while the auto-adopt loop /
    # background Start tasks mutate ENGINE.instances on the event loop —
    # iterating the live dict races ("changed size during iteration").
    insts = list(ENGINE.instances.values())
    # One tmux listing and one batched capture for all of them, instead of a
    # has-session + display-message + capture-pane per session.
    _agent_state.prefetch_screens(insts)
    if len(insts) <= 1:
        rows = [_session_snapshot(i, queues) for i in insts]
    else:
        width = _PROBE_POOL_LOW if _memory_low() else _PROBE_POOL_MAX
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(width, len(insts)), thread_name_prefix="session-probe"
        ) as ex:
            rows = list(ex.map(lambda i: _session_snapshot(i, queues), insts))
    # A copy window shows the lane of the window that drives its branch.
    _lanes.fill_duplicates(rows)
    return rows


def _fresh_lineage(rows: list) -> None:
    """Overwrite each cached row's ``parent`` with the live value, in place.

    Lineage is authority (the MCP's kill / answer / report routing all read it
    from this listing), and a re-parent changes no title, so the tick-snapshot
    fast path would otherwise serve the OLD parent for up to a tick — a
    just-detached former parent could still kill the session. It is a dict
    lookup per row, nothing like the probes the snapshot exists to avoid."""
    for d in rows:
        inst = ENGINE.instances.get(d.get("title"))
        if inst is not None:
            d["parent"] = _live_parent(inst)


@app.get("/api/instances")
def list_instances(request: Request) -> JSONResponse:
    """Hot path: polled every ~4s by every client. Read-only on purpose — the
    side effects it used to fire live in :func:`_instances_tick` (always-on).

    Serves the background tick's snapshot when it is fresh, so N polling
    clients cost ZERO extra per-session probes (the tick is the sole
    producer). When the snapshot is stale (tick not finished yet / wedged) or
    the title set changed (session created/deleted since the last tick), it
    NEVER rebuilds the expensive probes inline — a cold full build blocks
    seconds per big worktree, which made server boot look like a hang.
    Instead each session's cheap fields are computed fresh (title, status,
    queue, ports) and the probe-derived fields are carried over per title
    from the last published snapshot; a brand-new session still appears on
    the very next poll, with placeholder probe fields the ≤4s tick fills in.

    Connected tailnet devices' sessions ride along, title-namespaced as
    ``<device>::<title>`` (cached by :func:`_remote.instances_loop` — no
    network on this path), and so do the sessions connected peer links share
    with us, as ``<peer>::<title>`` (routes/peer_sessions.py — the peer
    service's cache, no network either). Another MindFlock asking (the remote header) gets
    this device's OWN sessions only: the rows it mirrors belong to their own
    devices, and handing them on is how two paired devices echoed each
    other's sessions back as ``a::b::title``."""
    remote = (
        []
        if _remote.from_remote(request)
        else _purpose_passthrough(
            _remote.without_arriving_copies(
                _remote.merged_instances(), list(ENGINE.instances.values())
            )
            + _peer_session_routes.peer_rows()
        )
    )
    cached = _events.sessions_snapshot()
    if time.time() - _SNAPSHOT_AT <= _INSTANCES_TICK_INTERVAL * 2.5:
        if {d.get("title") for d in cached} == set(ENGINE.instances.keys()):
            _fresh_lineage(cached)
            _ownership.overlay(cached)
            _quiet_sessions.overlay(cached)
            _sleep.overlay(cached)
            _aliases.overlay(cached)
            _rename.overlay(cached)
            _flock_overlay(cached)
            _work_open.overlay(cached)
            _session_view.overlay(cached)
            return _phone_marks.attach(
                request,
                JSONResponse(_guest_rows(request, cached + remote + _pending_rows())),
            )
    queues = _prompt_queue.snapshot()
    by_title = {d.get("title"): d for d in cached}
    # The title set moved while the snapshot is still fresh (sessions ending
    # or starting between two publishes): a session the snapshot has keeps
    # its published row, exactly as the fresh path serves it, and only one
    # it lacks is built here. Rebuilding every row in a burst of ends made
    # this poll wait on each session in turn (0.2 to 0.5 s with 15 sessions,
    # seconds before the ends answered at once).
    reuse = time.time() - _SNAPSHOT_AT <= _INSTANCES_TICK_INTERVAL * 2.5
    snap = [
        (
            by_title[i.Title]
            if reuse and i.Title in by_title
            else _session_snapshot_cheap(i, queues, by_title.get(i.Title))
        )
        for i in list(ENGINE.instances.values())
    ]
    if reuse:
        _fresh_lineage(snap)
    _lanes.fill_duplicates(snap)
    _ownership.overlay(snap)
    _quiet_sessions.overlay(snap)
    _sleep.overlay(snap)
    _aliases.overlay(snap)
    _rename.overlay(snap)
    _flock_overlay(snap)
    _work_open.overlay(snap)
    _session_view.overlay(snap)
    return _phone_marks.attach(
        request, JSONResponse(_guest_rows(request, snap + remote + _pending_rows()))
    )


def _guest_rows(request: Request, rows: list) -> list:
    """A guest link (backend.web.core.guests) sees its own sessions whole and
    every other row as a crossed-out stub; the owner sees the list as is.
    Another of the person's computers asking (the device link) gets each
    session's record too (``topics``, core.session_topics): its router then
    knows what these sessions are about. Browsers never get it."""
    if _remote.from_remote(request):
        return _session_topics.attach(rows)
    rows = _session_topics.without(rows)
    guest = _guests.scope_guest(request)
    return _guests.stub_rows(rows, guest) if guest is not None else rows


# ---- Tailnet multi-device control (backend.web.core.remote) -------------- #
@app.get("/api/remote/hello")
def remote_hello(request: Request) -> JSONResponse:
    """Public identity ping other MindFlock devices use for discovery.

    The desktop shell's own engine check sends ``X-MindFlock-Shell: <its
    version>`` from this machine; that is remembered and reported here as
    ``shell_version`` (see :func:`backend.web.core.remote.note_shell_version`)."""
    shell = request.headers.get(_remote.SHELL_HEADER)
    if shell and _auth._from_this_machine(request.scope):
        _remote.note_shell_version(shell)
    return JSONResponse(_remote.hello_json())


@app.get("/api/devices")
def list_devices(request: Request = None) -> JSONResponse:  # type: ignore[assignment]
    """Discovered MindFlock devices on the tailnet (for the sidebar groups).

    A guest link gets the shape with no devices in it: the page needs the
    answer to draw its rail, and the owner's other machines (host names,
    tailnet addresses, versions, session counts) are none of a guest's."""
    body = _remote.devices_json()
    if _guests.scope_guest(request) is not None:
        body = dict(body, devices=[], remote_control=False)
    return JSONResponse(body)


@app.post("/api/devices/{device}/connect")
async def connect_device(device: str, payload: Optional[dict] = None) -> JSONResponse:
    """Pair with a device: validate its access token against it, persist it."""
    token = str((payload or {}).get("token", "") or "").strip()
    ok, err = await _remote.connect_device(device, token)
    if not ok:
        return JSONResponse({"error": err or "could not connect"}, status_code=400)
    return JSONResponse(_remote.devices_json())


@app.post("/api/devices/{device}/disconnect")
def disconnect_device(device: str) -> JSONResponse:
    """Forget a device's stored token (its sessions drop off the sidebar).

    409 for one of "Your devices": the fleet key keeps it connected whatever
    happens to a pasted token, so forgetting the token would say
    "disconnected" and change nothing — it is removed in Settings → Your devices."""
    dev = _remote._DEVICES.get(device)
    if dev is not None and _remote._member_device(dev):
        host = dev.get("host") or device
        return JSONResponse(
            {
                "error": "%s is one of your computers — remove it in Settings → Your computers"
                % host
            },
            status_code=409,
        )
    _remote.forget_device(device)
    return JSONResponse(_remote.devices_json())


@app.post("/api/devices/refresh")
async def refresh_devices() -> JSONResponse:
    """Sweep the tailnet now instead of on the next discovery tick (Settings →
    Devices' Refresh) and return the fresh ``GET /api/devices`` payload."""
    if not _auth.asked_by_stranger():  # they would be asked without the key
        await _remote.discover_now()
    return JSONResponse(_remote.devices_json())


# ---- Always-on instances tick ---------------------------------------------- #
# These side effects used to run inside GET /api/instances, i.e. only while a
# browser was polling (and once PER CLIENT per poll). They now run here every
# _INSTANCES_TICK_INTERVAL regardless of connected clients — the same cadence
# the old single-client 4s poll gave them.
_INSTANCES_TICK_INTERVAL = 4.0
# Epoch of the last snapshot publish by _instances_tick — GET /api/instances
# serves the published snapshot only while this is fresh.
_SNAPSHOT_AT = 0.0


def _instances_tick() -> None:
    """One background pass: recompute the sessions snapshot and fire the side
    effects that used to piggyback on GET /api/instances."""
    started = time.monotonic()
    out = _build_instances_snapshot()
    for d in out:
        title = d.get("title") or ""
        inst = ENGINE.instances.get(title)
        if inst is None:  # deleted while the snapshot was being built
            continue
        if _reply_superseded(title, started):
            continue  # its reply was published after this row was read
        try:
            # J5: announce the first crossing of the per-session cost budget.
            _check_session_budget(title, d.get("tokens_cost") or 0.0)
            try:
                wt = inst.GetWorktreePath()
            except Exception:  # noqa: BLE001
                wt = ""
            # O3 self-driving gate: a repo that declares a check_command gets a
            # run kicked automatically for every fresh commit (no result — or a
            # stale one — for the current HEAD). Failed results match HEAD, so
            # they never re-trigger; is_running + the status file stop storms.
            if (
                wt
                and d.get("stage") in ("committed", "pushed")
                and (d["check"] is None or d["check"].get("stale"))
                and not _wt_setup.is_running(wt, "check")
            ):
                _cfg = _wt_setup.load_config(wt)
                # Never by itself in someone else's folder: it runs their code.
                from backend.providers import tree_guard as _tree_guard

                if _cfg.check_command and not _tree_guard.untrusted(
                    title=title, workdir=wt
                ):
                    _wt_setup.start_check(title, wt, _cfg.check_command)
                    d["check"] = _wt_setup.check_summary(wt)
            # Before the emit: an agent that could not START (a drive not
            # answering, core.start_guard) is retried by itself, or handed to
            # the person — its death is not core.revive's to judge.
            from backend.web.core import start_guard as _start_guard

            if not _start_guard.observe(
                sys.modules[__name__], title, inst, d["activity"]
            ):
                # An agent the kernel just killed is queued to come back by
                # itself (core.revive), and its Offline goes unannounced
                # while it does.
                _revive.observe(sys.modules[__name__], title, inst, d["activity"])
            d["agent_start"] = _start_guard.row_state(title)
            # A running agent whose turn ended on an error outside its task
            # (a drive that stopped answering): repaired and told to carry
            # on, or a person asked at once (core.turn_guard). Reads nothing
            # for a row with no turn failure.
            from backend.web.core import turn_guard as _turn_guard

            _turn_guard.observe(
                sys.modules[__name__], title, inst, d["activity"], d.get("turn_failure")
            )
            d["turn_fault"] = _turn_guard.row_state(title)
            d["auto_revive"] = _revive.auto_state(title)
            d["ticket"] = _session_tickets.row_field(title)
            d["waiting_for_memory"] = _launch_gate.waiting(title)
            # …or is now held offline (core.held), or no longer is.
            for _k in ("held_offline", "held_since", "held_reason"):
                d.pop(_k, None)
            d.update(_held.row_fields(title))
            _emit_state_changes(title, d["status"], d["activity"], d["stage"])
        except Exception:  # noqa: BLE001 — one bad session can't stop the tick
            pass
    # Titles are REUSED after a delete, so a "back to idle" pin left behind by a
    # deleted session could be inherited by its namesake — see stage_reset.prune.
    # One set difference over an almost-always-empty dict.
    try:
        _stage_reset.prune(list(ENGINE.instances.keys()))
    except Exception:  # noqa: BLE001 — housekeeping can't fail the tick
        pass
    # Same sweep for the per-title probe state. Dropping a record used to be a
    # side effect of the offline poll, and before that of `_forget_probes` on
    # every commit — both gone, deliberately, because both destroyed a live
    # session's history. Route-level teardown covers delete/close/cleanup, but
    # not every way a session leaves: a workspace deleted from Settings, or a
    # tombstone converged from another MindFlock on the same state file, pops
    # the instance without passing through a route here. One set difference per
    # tick over dicts that are normally the size of the flock.
    try:
        _prune_session_state(list(ENGINE.instances.keys()))
    except Exception:  # noqa: BLE001 — housekeeping can't fail the tick
        pass
    # And for parent links: every removal path orphans its children, but a
    # parent that never came back after a restart (seeded as dead) leaves a
    # link nobody removed. Lazy validity already hides it from the rows; this
    # erases it before a namesake can make it live again.
    try:
        _orphan_dangling_parents()
    except Exception:  # noqa: BLE001 — housekeeping can't fail the tick
        pass
    # Relaunch (at most) one agent the kernel killed, once memory allows — on
    # its own thread, so it never holds up this tick (core.revive.auto_tick).
    _revive.auto_tick(sys.modules[__name__])
    # Retry (on their own threads) the agents that could not start, once the
    # file they could not read answers again (core.start_guard).
    from backend.web.core import start_guard as _start_guard

    _start_guard.auto_tick(sys.modules[__name__])
    # Publish the freshly computed state so AppContext.sessions() (Addon API
    # v2) and GET /api/instances can serve it without recomputing it — all
    # but a row a landed reply republished after this tick read it.
    _events.set_sessions_snapshot(_keep_reply_rows(out, started))
    global _SNAPSHOT_AT
    _SNAPSHOT_AT = time.time()


def _republish_session(title: str):
    """Recompute ONE session's row, publish it through, and emit its changes.

    The freshness escape hatch for the moments right after an action (commit,
    push, PR, merge), where waiting out the 4s tick is exactly the lag the
    guided workflow was criticised for. Bounded to a single worktree, so it
    never pays the whole flock's probe cost.

    Publish BEFORE emit is load-bearing: ``_instances_tick`` emits state changes
    and only then publishes, so a client that reacts to ``session.stage_changed``
    by re-reading races the publish and sees the PREVIOUS snapshot. Here the row
    is in place before anyone is told to look.

    Deliberately does NOT call :func:`_forget_probes` — it would drop the token
    memo for no benefit, since ``_session_stage_fresh`` already guarantees the
    stage is current. Do not re-add it. (Its original reason, that popping
    ``_ACTIVITY_CACHE`` destroys ``activity_since``, is now handled at the
    source: only :func:`_forget_session_state`, on the delete path, touches the
    rolling record at all.)

    Returns the fresh row, or None if the session is gone. Never raises.
    """
    try:
        inst = ENGINE.instances.get(title)
        if inst is None:
            return None
        d = _session_snapshot(inst, _prompt_queue.snapshot())
        _events.patch_session_snapshot(title, d)
        _emit_state_changes(title, d["status"], d["activity"], d["stage"])
        # A tick that began before this read the session as it was (still
        # paused, still loading): it must not publish that row over this one
        # (measured: one resume in eight read "paused" again for four seconds).
        _REPLY_REPUBLISHED_AT[title] = time.monotonic()
        return d
    except Exception:  # noqa: BLE001 — a freshness nicety must never 500
        return None


#: Probe memos a landed reply makes stale: the reading the Stop hook just
#: flipped and every row field read off the reply file.
_REPLY_PROBES = ("activity", "asking", "last_turn", "last_say")
#: title -> monotonic time its last _republish_reply (or _republish_dialog)
#: finished. A tick that
#: STARTED before then may have read the session before the reply landed
#: (``working``): it must neither emit that reading (idle→working→idle, a
#: flapping chip) nor publish that row over the fresh one.
_REPLY_REPUBLISHED_AT: Dict[str, float] = {}


def _reply_superseded(title: str, started: float) -> bool:
    """Whether a reply republished ``title`` after a reading begun at
    ``started`` (monotonic)."""
    return _REPLY_REPUBLISHED_AT.get(title, 0.0) > started


def _keep_reply_rows(out: list, started: float) -> list:
    """``out`` with each row a reply republished since ``started`` swapped
    for the published (fresher) one; old stamps are dropped."""
    for t, at in list(_REPLY_REPUBLISHED_AT.items()):
        if at < started - 60.0:
            _REPLY_REPUBLISHED_AT.pop(t, None)
    fresh = {t for t, at in list(_REPLY_REPUBLISHED_AT.items()) if at > started}
    if not fresh:
        return out
    rows = {
        r.get("title"): r
        for r in _events.sessions_snapshot()
        if r.get("title") in fresh
    }
    return [rows.get(d.get("title"), d) for d in out]


def _republish_reply(title: str):
    """Publish ``title``'s turn end the moment its reply file lands.

    :func:`_republish_session` without its cost: a reply changes the
    activity and the row fields read off the reply, never git state, so only
    those are recomputed (the 4s tick refreshes the rest, as it always has)
    and patched into the published row, then emitted exactly the way
    :func:`_tick_state_changes` emits — so a reply announces through the same
    settle and boot-quiet windows as the tick. The memos those fields sit
    behind are dropped first: the activity read ≤2.5s ago is the ``working``
    the Stop hook just ended. Publish before emit, as in
    :func:`_republish_session`. A session the tick has not published yet gets
    the full republish. Returns the row, or None. Never raises."""
    return _republish_fast(
        title, _REPLY_PROBES, lambda inst: _agent_activity(inst, title), reply=True
    )


#: Probe memos a dialog appearing (or leaving) makes stale.
_DIALOG_PROBES = ("activity", "asking")


def _republish_dialog(title: str, screen: Optional[str] = None, stable: bool = False):
    """Publish ``title``'s dialog the moment the dialog watch sees it.

    :func:`_republish_reply`'s path for the two fields a dialog changes —
    ``activity`` (``clarify``) and ``asking`` (the dialog off ``screen``) —
    with the same publish-before-emit, settle/boot-quiet windows and tick
    race guard. ``screen`` is the watch's own fresh capture: classified
    first, before the CLI's report (``claude agents --json`` can take 0.4s);
    None probes in full (a hook said clarify and no parser saw a dialog).
    ``stable``: the watch saw the same dialog hold still across two captures
    — recorded as an authoritative ``screen-stable`` reading, so the
    ``activity_changed`` event skips the 3s settle (a first sighting, like
    any single frame, still waits for it; the row does not). Returns the
    row, or None. Never raises."""

    def read(inst):
        if screen is None:
            return _agent_activity(inst, title)
        return _agent_activity(inst, title, screen=screen, screen_stable=stable)

    return _republish_fast(title, _DIALOG_PROBES, read, reply=False)


def _republish_fast(title: str, probes, read_activity, reply: bool):
    """The shared body of :func:`_republish_reply` / :func:`_republish_dialog`:
    drop ``probes``' memos, read the activity (``read_activity(inst)``, then
    donated to the memo, as _session_stage_fresh does: a reader that began
    before the change may still store its ``working``), patch the row's
    activity fields (plus the reply fields when ``reply``) into the
    published row, emit, and stamp the tick race guard."""
    try:
        inst = ENGINE.instances.get(title)
        if inst is None:
            return None
        prev = next(
            (r for r in _events.sessions_snapshot() if r.get("title") == title),
            None,
        )
        if prev is None:
            return _republish_session(title)
        with _PROBE_CACHE_LOCK:
            for probe in probes:
                _PROBE_CACHE.pop((probe, title), None)
        status = getattr(inst.Status, "name", str(inst.Status)).lower()
        stage = _session_stage_cached(inst).get("stage") or "agent"
        activity = _probe_seed("activity", inst, read_activity(inst))
        row = dict(prev)
        row["activity"] = activity
        row["activity_since"] = _agent_state.state_since(title)
        row["asking"] = _session_asking_cached(inst, activity)
        row["draft"] = _session_draft(inst, activity)
        row["handoff"] = _placement_handoff_row(title)
        row["move"] = _move_wait_row(title)
        row["agent_block"] = _agent_block.row_block(row)
        if reply:
            row["background"] = _background_jobs(inst, title)
            row["last_turn"] = _session_last_turn_cached(inst)
            row["last_say"] = _session_last_say_cached(inst)
        _events.patch_session_snapshot(title, row)
        _emit_state_changes(title, status, activity, stage)
        _REPLY_REPUBLISHED_AT[title] = time.monotonic()
        return row
    except Exception:  # noqa: BLE001 — a freshness nicety must never raise
        return None


# ---- Reply watch ------------------------------------------------------------ #
#: How often the marker directory is stat'ed for a landed reply (one syscall;
#: with ReplyWatch's one-poll quiet period a reply publishes ≤ ~2 polls later).
_REPLY_WATCH_INTERVAL = 0.05
#: None = on except under pytest (ENGINE is the developer's real state there);
#: tests that exercise the loop set it True with an isolated ENGINE.
_REPLY_WATCH_LOOP_ENABLED: Optional[bool] = None


def _reply_watch_loop_enabled() -> bool:
    if _REPLY_WATCH_LOOP_ENABLED is not None:
        return bool(_REPLY_WATCH_LOOP_ENABLED)
    return not _restart._under_pytest()


def _reply_titles(names) -> list:
    """The live session titles behind reply-file names (safe session names)."""
    from backend.providers import activity_markers as _am

    wanted = set(names)
    out = []
    for title in list(ENGINE.instances):
        try:
            if _am.safe_session_name(tmux.to_mindflock_tmux_name(title)) in wanted:
                out.append(title)
        except Exception:  # noqa: BLE001
            continue
    return out


#: The reply watch's own thread. Its poll stats the marker directory 20
#: times a second and rescans it (one entry per session ever seen: 1,673 on
#: the owner's box, 2026-11-19) whenever any hook writes a marker. Run on the
#: event loop, that scan was what the loop was doing in 4 of the stalls
#: logs/stacks.log recorded under memory pressure (11-04, 11-10, 11-17):
#: with the directory's pages evicted, every keystroke and pane frame waited
#: on it. One thread, not the ticks' pool: a reply must not queue behind a
#: slow tick, and one poller owns the ReplyWatch (it is not thread-safe).
_WATCH_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=1, thread_name_prefix="mf-reply-watch"
)


async def _reply_watch_loop() -> None:
    """Republish a session the moment its Stop hook files the reply
    (core.state_events.ReplyWatch; started by the lifespan). The poll runs
    on :data:`_WATCH_POOL`, never the event loop."""
    if not _reply_watch_loop_enabled():
        return
    from backend.providers import activity_markers as _am

    watch = _ReplyWatch(_am.marker_dir)
    loop = asyncio.get_running_loop()
    while True:
        try:
            names = await loop.run_in_executor(_WATCH_POOL, watch.poll)
            if names:
                for title in _reply_titles(names):
                    await asyncio.to_thread(_republish_reply, title)
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(_REPLY_WATCH_INTERVAL)


# ---- Dialog watch ----------------------------------------------------------- #
#: The dialog watch's poll period: marker stats every poll, screens on each
#: session's own cadence (core.state_events.DialogWatch: 0.3s working, 1s
#: clarify, 0.1s while a hook's clarify waits for its dialog to be drawn).
_DIALOG_WATCH_INTERVAL = 0.1
#: None = on except under pytest (ENGINE is the developer's real state there).
_DIALOG_WATCH_LOOP_ENABLED: Optional[bool] = None


def _dialog_watch_loop_enabled() -> bool:
    if _DIALOG_WATCH_LOOP_ENABLED is not None:
        return bool(_DIALOG_WATCH_LOOP_ENABLED)
    return not _restart._under_pytest()


def _dialog_watch_rows() -> list:
    """The published rows the dialog watch looks at: this device's sessions
    reading ``working`` or ``clarify`` (idle, offline and remote rows are
    never captured)."""
    out = []
    for r in _events.sessions_snapshot():
        activity = r.get("activity")
        if activity not in ("working", "clarify"):
            continue
        title = r.get("title") or ""
        inst = ENGINE.instances.get(title)
        if inst is None or getattr(inst, "Status", None) == session.Paused:
            continue
        program = getattr(inst, "Program", "") or ""
        try:
            parses = _agent_state._reads_dialogs(providers.resolve(program))
            name = tmux.to_mindflock_tmux_name(title)
        except Exception:  # noqa: BLE001
            continue
        out.append(_DialogRow(title, name, activity, program, parses))
    return out


def _dialog_marker_key(name: str):
    """The activity marker's (mtime, size, inode), or None — one stat."""
    from backend.providers import activity_markers as _am

    try:
        path = _am.marker_path(name)
        st = os.stat(path)
    except OSError:
        return None
    from backend.fsutil import stat_sig

    return stat_sig(st, path)


def _dialog_marker_state(name: str) -> Optional[str]:
    from backend.providers import activity_markers as _am

    return _am.read_activity_marker(name)


def _dialog_watch_load() -> float:
    """1-minute load average per CPU — the dialog watch backs off past ~0.75
    (WSL thrash: memories of the 2026-10 OOM). Critical memory pressure reads
    as maximal load: the watch then polls at its slowest."""
    try:
        from backend import memory_pressure as _mem

        if _mem.level() == "critical":
            return 1e9
    except Exception:  # noqa: BLE001
        pass
    try:
        return os.getloadavg()[0] / float(os.cpu_count() or 1)
    except (OSError, AttributeError):
        return 0.0


#: title -> when (wall clock) an answer or settling input last went into its
#: pane: until the watch has read the pane after that, it is not "still".
_DIALOG_INPUT_AT: Dict[str, float] = {}


def _note_dialog_input(title: str) -> None:
    """Something was typed or pressed into ``title``'s prompt: the dialog
    watch reads its pane on its next pass instead of trusting the listing."""
    if len(_DIALOG_INPUT_AT) > 512:
        _DIALOG_INPUT_AT.clear()
    _DIALOG_INPUT_AT[title] = time.time()


def _dialog_pane_still(row, since: float) -> bool:
    """Whether ``row``'s pane has printed nothing since ``since`` (wall
    clock, when the dialog watch last captured it), going by the listing the
    instances tick already holds (core.pane_table.held: never a tmux call).
    False whenever that cannot be said for sure: no listing held, the session
    not in it, a listing read before the capture, output in the same second
    or later, or input sent to the prompt since."""
    if _DIALOG_INPUT_AT.get(row.title, 0.0) >= since:
        return False
    table = _pane_table.held(3.0)
    if not table:
        return False
    pane = table.get(row.name)
    if pane is None or pane.at <= since or not pane.activity:
        return False
    # tmux stamps output to the second: only output a whole second before
    # the capture is certainly in it.
    return pane.activity < since - 1.0


def _new_dialog_watch():
    return _DialogWatch(
        _agent_state.capture_visible_many,
        _agent_state.dialog_fingerprint,
        marker_key=_dialog_marker_key,
        marker_state=_dialog_marker_state,
        load=_dialog_watch_load,
        still=_dialog_pane_still,
    )


async def _dialog_watch_loop() -> None:
    """Republish a session the moment a dialog appears on (or leaves) its
    screen (core.state_events.DialogWatch; started by the lifespan)."""
    if not _dialog_watch_loop_enabled():
        return
    watch = _new_dialog_watch()
    while True:
        try:
            rows = _dialog_watch_rows()
            acts = await _in_bg_pool(watch.poll, rows) if rows else []
            if not rows:
                watch.poll(())  # forget every session's state
            for title, screen, stable in acts:
                try:
                    await asyncio.to_thread(_republish_dialog, title, screen, stable)
                except Exception:  # noqa: BLE001 — one session can't drop the rest
                    pass
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(_DIALOG_WATCH_INTERVAL)


_INBOX_PRUNE_INTERVAL = 300.0


async def _inbox_partials_loop() -> None:
    """Every :data:`_INBOX_PRUNE_INTERVAL` s, drop stale unfinished
    transfers (their reserved quota with them). Only ``inbox/.partial``."""
    while True:
        await asyncio.sleep(_INBOX_PRUNE_INTERVAL)
        try:
            await asyncio.to_thread(_inbox.prune_partials)
        except Exception:  # noqa: BLE001 — housekeeping must never die
            pass
        try:
            # The hub on the same timer: expiry, Undo's window, stale uploads.
            await asyncio.to_thread(_hub.prune)
        except Exception:  # noqa: BLE001
            pass


async def _instances_tick_loop() -> None:
    """Drive :func:`_instances_tick` forever (started by the lifespan)."""
    while True:
        try:
            await _in_bg_pool(_instances_tick)
        except Exception:  # noqa: BLE001 — the tick must never die
            pass
        await asyncio.sleep(_INSTANCES_TICK_INTERVAL)


# ---- Red-zone reconcile loop ------------------------------------------------ #
_RED_ZONE_INTERVAL = 4.0
#: None = automatic: on in a real server, OFF under pytest. The loop WRITES
#: into worktrees (it re-arms a disarmed hooks file) and ``ENGINE`` is the
#: developer's REAL state.json in a test run, so every ``with TestClient(...)``
#: would otherwise re-arm the owner's live sessions and point them at a tmp
#: guard dir. Tests that exercise the loop set this to True with an isolated
#: ``ENGINE.instances``.
_RED_ZONE_LOOP_ENABLED: Optional[bool] = None


# Ctrl+F ahead of time (core.pane_scroll_find): keep every indexed agent pane's
# index current, and build the first one for a pane nobody is using. None =
# on unless under pytest (ENGINE is the developer's real state there).
_FIND_INDEX_LOOP_ENABLED: Optional[bool] = None
_FIND_INDEX_INTERVAL = 1.5
_FIND_INDEX_QUIET_S = 20.0  # the pane's screen unchanged this long
_FIND_INDEX_HANDS_OFF_S = 30.0  # no human input into it this long
#: How often a pane with no index is looked for (the build itself is rare).
_FIND_INDEX_SEARCH_INTERVAL = 20.0
_FIND_INDEX_SEARCH_AT = 0.0  # monotonic of the last search
#: tmux name -> ((window_activity, history_size, size), epoch looked at): an
#: indexed pane is captured again only once it printed.
_FIND_INDEX_SEEN: Dict[str, tuple] = {}


def _find_index_loop_enabled() -> bool:
    if _FIND_INDEX_LOOP_ENABLED is not None:
        return bool(_FIND_INDEX_LOOP_ENABLED)
    return not _restart._under_pytest()


def _find_index_wanted() -> bool:
    """Whether anyone could press Ctrl+F: a browser is connected (an
    ``/api/events`` socket, or a terminal socket of a page that has none).
    With neither, the loop does nothing at all — an index that falls behind
    meanwhile is caught up or rebuilt when someone is back."""
    if _EVENTS_WS_CLIENTS > 0:
        return True
    try:
        return _terminal_ws.stats(os_count=False)["sockets"] > 0
    except Exception:  # noqa: BLE001
        return True


def _find_index_tick() -> None:
    """One pass, ONE tmux call for every pane (core.pane_table) — nothing at
    all while no browser is connected or memory reads low:

    * a pane that HAS an index and printed since the last look gets one
      observe() (a capture: folds the new output into the index);
    * every :data:`_FIND_INDEX_SEARCH_INTERVAL`, at most ONE missing index is
      built, only where it can't disturb anyone: the app scrolls itself (it
      grabbed the mouse), the agent idle (never while it waits on a question
      — paging keys could move a dialog's selection), no input from a person
      for a while, nothing printed for :data:`_FIND_INDEX_QUIET_S`, and NO
      screen attached. One attached screen used to be allowed (the browser
      freezes its view on the notify event), but the freeze reaches only a
      browser of THIS server: the second server on the same sessions, or a
      notify held up by a busy loop, left the pane on screen jittering
      through the tall window and the PageUp/PageDown sweep until a scroll —
      human input — cancelled it. A pane someone watches builds its index on
      Ctrl+F (which freezes it from the asking browser);
    * the kept state of a session tmux no longer has (closed, asleep) is
      freed.

    A sweep is dozens of tmux round trips per pane, and Ctrl+F still works
    without an index (it builds one on demand), which is why low memory skips
    the lot. This used to ask tmux two to four times per session every 1.5 s,
    with nobody connected and for panes with no index to keep."""
    global _FIND_INDEX_SEARCH_AT
    if _memory_low():
        return
    if mux.IS_WINDOWS:
        return _find_index_tick_each()
    if not _find_index_wanted():
        return
    table = _pane_table.fresh(_FIND_INDEX_INTERVAL)
    if table is None:
        return
    _pane_scroll_find.prune(table)
    for gone in [n for n in _FIND_INDEX_SEEN if n not in table]:
        _FIND_INDEX_SEEN.pop(gone, None)
    search = time.monotonic() - _FIND_INDEX_SEARCH_AT >= _FIND_INDEX_SEARCH_INTERVAL
    activity: Dict[str, str] = {}
    if search:
        _FIND_INDEX_SEARCH_AT = time.monotonic()
        try:
            for row in _events.sessions_snapshot():
                if isinstance(row, dict) and row.get("title"):
                    activity[row["title"]] = str(row.get("activity") or "")
        except Exception:  # noqa: BLE001
            pass
    now = time.time()
    pick = None
    for title in list(ENGINE.instances):
        name = tmux.to_mindflock_tmux_name(title)
        pane = table.get(name)
        if pane is None or not pane.mouse:
            continue
        if _pane_scroll_find.has_index(name):
            # window_activity has one-second resolution: output in the second
            # of the last look (or after it) is looked at again.
            print_mark = (pane.activity, pane.history, pane.size)
            seen = _FIND_INDEX_SEEN.get(name)
            if seen is None or seen[0] != print_mark or pane.activity >= seen[1] - 1:
                _pane_scroll_find.observe(name)
                _FIND_INDEX_SEEN[name] = (print_mark, now)
            continue
        if (
            search
            and pick is None
            and activity.get(title) == "idle"
            and now - _HUMAN_INPUT_AT.get(title, 0.0) > _FIND_INDEX_HANDS_OFF_S
            and pane.activity > 0
            and now - pane.activity >= _FIND_INDEX_QUIET_S
            and pane.attached == 0
        ):
            pick = (title, name)
    if pick is not None:
        title, name = pick
        _pane_scroll_find.background_index(
            name,
            lambda on: _events.BUS.emit(
                "pane.find_index", session=title, data={"active": bool(on)}
            ),
        )


def _find_index_tick_each() -> None:
    """:func:`_find_index_tick` where tmux cannot list every pane in one
    call (native Windows' session host): asks about each session in turn.
    One pass: observe() every scroll-mode agent pane (one capture each —
    folds new output into existing indexes), then build at most ONE missing
    index, only where it can't disturb anyone: the agent idle (never while
    it waits on a question — paging keys could move a dialog's selection),
    no input from a person for a while, the screen still, and NO screen
    attached. One attached screen used to be allowed (the browser freezes
    its view on the notify event), but the freeze reaches only a browser of
    THIS server: the second server on the same sessions, or a notify held
    up by a busy loop, left the pane on screen jittering through the tall
    window and the PageUp/PageDown sweep until a scroll — human input —
    cancelled it. A pane someone watches builds its index on Ctrl+F (which
    freezes it from the asking browser). Skipped whole while memory reads low: a sweep
    is dozens of tmux round trips per pane, and Ctrl+F still works without
    an index (it builds one on demand)."""
    if _memory_low():
        return
    activity: Dict[str, str] = {}
    try:
        for row in _events.sessions_snapshot():
            if isinstance(row, dict) and row.get("title"):
                activity[row["title"]] = str(row.get("activity") or "")
    except Exception:  # noqa: BLE001
        pass
    now = time.time()
    pick = None
    for title in list(ENGINE.instances):
        name = _live_session_name(tmux.to_mindflock_tmux_name(title))
        if not name or _pane_find.find_mode(name) != "scroll":
            continue
        still = _pane_scroll_find.observe(name)
        if (
            pick is None
            and _pane_scroll_find.needs_index(name)
            and activity.get(title) == "idle"
            and now - _HUMAN_INPUT_AT.get(title, 0.0) > _FIND_INDEX_HANDS_OFF_S
            and still >= _FIND_INDEX_QUIET_S
        ):
            out = _pane_find._tmux(
                "display-message",
                "-p",
                "-t",
                _exact_pane_target(name),
                "#{session_attached}",
            )
            if out.returncode == 0 and int(out.stdout.strip() or 0) == 0:
                pick = (title, name)
    if pick is not None:
        title, name = pick
        _pane_scroll_find.background_index(
            name,
            lambda on: _events.BUS.emit(
                "pane.find_index", session=title, data={"active": bool(on)}
            ),
        )


def _find_index_heal_all() -> None:
    """Once at startup: put back every agent pane an index left tall when the
    last server stopped in the middle of one (pane_scroll_find.heal)."""
    for title in list(ENGINE.instances):
        name = _live_session_name(tmux.to_mindflock_tmux_name(title))
        if name:
            _pane_scroll_find.heal(name)


async def _find_index_loop() -> None:
    """Drive :func:`_find_index_tick` forever (started by the lifespan)."""
    if not _find_index_loop_enabled():
        return
    try:
        await _in_bg_pool(_find_index_heal_all)
    except Exception:  # noqa: BLE001
        pass
    while True:
        try:
            await _in_bg_pool(_find_index_tick)
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(_FIND_INDEX_INTERVAL)


#: Test seam, like _RED_ZONE_LOOP_ENABLED: None = on except under pytest.
_TEAM_RUN_LOOP_ENABLED: Optional[bool] = None

#: Test seam for the loop-stall watchdog: None = on except under pytest.
_LOOP_WATCHDOG_ENABLED: Optional[bool] = None


def _loop_watchdog_enabled() -> bool:
    if _LOOP_WATCHDOG_ENABLED is not None:
        return bool(_LOOP_WATCHDOG_ENABLED)
    return _loop_watchdog.enabled() and not _restart._under_pytest()


def _flight_dto(title: str, inst=None):
    """The row's ``flight`` field (core.flights.row_dto), None on any error —
    a row build never fails on the flights store. ``inst`` gives its live
    parent and creation time, so a worker of a flying session is a branch."""
    try:
        parent, created = "", None
        if inst is not None:
            parent = _lineage.live_parent(ENGINE.instances, title)
            at = getattr(inst, "CreatedAt", None)
            created = float(at.timestamp()) if at is not None else None
        return _flights.row_dto(title, parent, created)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _team_run_loop_enabled() -> bool:
    if _TEAM_RUN_LOOP_ENABLED is not None:
        return bool(_TEAM_RUN_LOOP_ENABLED)
    return not _restart._under_pytest()


def _red_zone_loop_enabled() -> bool:
    if _RED_ZONE_LOOP_ENABLED is not None:
        return bool(_RED_ZONE_LOOP_ENABLED)
    return not _restart._under_pytest()


def _red_zone_tick() -> None:
    """One red-zone reconcile pass (see core.red_zone_monitor). Activity comes
    from the published sessions snapshot — an in-memory read, never a probe."""
    activity = {}
    try:
        for row in _events.sessions_snapshot():
            if isinstance(row, dict) and row.get("title"):
                activity[row["title"]] = str(row.get("activity") or "")
    except Exception:  # noqa: BLE001
        pass
    _red_zone_monitor.tick(dict(ENGINE.instances), activity)


_AGENT_SEEN_INTERVAL = 15.0
#: None = on in a real server, off under pytest (ENGINE is the real state).
_AGENT_SEEN_LOOP_ENABLED: Optional[bool] = None


def _agent_seen_loop_enabled() -> bool:
    if _AGENT_SEEN_LOOP_ENABLED is not None:
        return bool(_AGENT_SEEN_LOOP_ENABLED)
    return not _restart._under_pytest()


async def _agent_seen_loop() -> None:
    """Keep core.session_reap's record of each agent pane's descendants
    fresh (started by the lifespan)."""
    from backend.web.core import session_reap as _reap

    while True:
        try:
            names = [tmux.to_mindflock_tmux_name(t) for t in list(ENGINE.instances)]
            await _in_bg_pool(lambda: _reap.remember_all(names))
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(_AGENT_SEEN_INTERVAL)


async def _red_zone_loop() -> None:
    """Drive :func:`_red_zone_tick` forever (started by the lifespan)."""
    if not _red_zone_loop_enabled():
        return
    while True:
        try:
            await _in_bg_pool(_red_zone_tick)
        except Exception:  # noqa: BLE001 — the loop must never die
            pass
        await asyncio.sleep(_RED_ZONE_INTERVAL)


@app.get("/api/mobile")
def get_mobile(request: Request) -> JSONResponse:
    """Mobile (/m) URLs + a scannable QR for phone access (Settings → Your phone).

    The QR's sign-in tokens (this device's own, the devices' key, every
    paired device's) and ``token`` go only to a caller that may see this
    device's own token (:func:`backend.web.core.auth.may_see_own_token`):
    anyone else — a member relaying, a phone signed in with the devices' key —
    gets the bare URLs, ``token: null``."""
    try:
        mine = _auth.may_see_own_token(request.scope)
        # Paired phones (core.mobile_access): the QR's link carries a
        # one-time ticket, minted only for the person at a browser.
        ticket = (
            _mobile_access.mint_ticket()
            if mine
            and _mobile_access.pairing_live()
            and _phone_link_person(request.scope)
            else None
        )
        info = (
            _mobile_info(
                include_tokens=mine,
                ticket=ticket,
                push=_mobile_pair.at_this_computer(request.scope),
            )
            if ticket
            else _mobile_info(include_tokens=mine)
        )
        # The first-run checklist marks "Your phone" only when ITS "Show QR"
        # asked (?setup=1): Settings and the restart poll also read this route.
        if mine and info.get("qr_svg") and request.query_params.get("setup") == "1":
            _setup_steps.mark("phone")
        # The link can carry the code and the push secret: no disk cache.
        return JSONResponse(info, headers={"Cache-Control": "no-store"})
    except Exception:  # noqa: BLE001 — never 500 the settings screen
        return JSONResponse(
            {"urls": [], "qr_svg": None, "token": "", "note": "unavailable"}
        )


@app.post("/api/mobile/shared/recheck")
def recheck_shared_link(request: Request) -> JSONResponse:
    """Settings → Your phone's Re-check: re-read the shared link's setup from
    Tailscale, re-apply what drifted (and re-advertise a tagged host that
    still isn't approved), then return the refreshed ``/api/mobile`` payload."""
    try:
        _shared_link.reconcile(_server_port(), nudge=True)
    except Exception:  # noqa: BLE001 — best-effort, like the module itself
        pass
    return get_mobile(request)


def _under_login_service() -> bool:
    """Whether this server runs as ``mindflock serve service`` (backend.service)."""
    from backend import service as _service

    return _service.under_service()


@app.get("/api/server/keep-awake")
def get_server_keep_awake() -> JSONResponse:
    """Keep-awake (core.keep_awake): the mode, the platform, whether the sleep
    lock is held now, and — on WSL / Windows — why the server can't hold one
    (the desktop app's keep-awake is the one that works there)."""
    return JSONResponse(_keep_awake.status())


@app.post("/api/server/restart")
def post_server_restart(payload: Optional[dict] = None) -> JSONResponse:
    """Re-exec the server process so a changed serve mode (Settings → Your phone
    toggle) takes effect without the user finding the right terminal.

    Safe because the actual work lives outside this process: agent sessions
    are tmux sessions, ingestion is its own process, and state is on disk.
    Clients (desktop app, /m) already retry until the server answers again.

    By default the re-exec deliberately drops the mode from both places it
    could linger — ``CS_WEB_MODE`` (exported by run.py at boot) and any mode
    token in argv — so the fresh process falls through to the *persisted*
    general.serve_mode instead of resurrecting the mode this process happened
    to boot with. ``{"keep_mode": true}`` (``mindflock restart``, install.sh)
    comes back in the mode it runs in instead: that restart is about picking
    up a new engine, not about a changed setting.
    """
    keep_mode = bool((payload or {}).get("keep_mode"))
    # An explicit restart is a fresh intent: whatever the automatic
    # tailscale-mode retries (core.restart) already spent, this one starts over.
    _restart.reset_tailscale_attempts()
    if keep_mode:
        _restart.reexec_soon(keep_mode=True)
    else:
        _restart.reexec_soon()
    return JSONResponse({"ok": True, "restarting": True})


#: None = automatic: on in a real server, OFF under pytest (the startup sweep
#: launches agents for every session in ENGINE, the developer's real state).
_REVIVE_ON_START_ENABLED: Optional[bool] = None


def _revive_on_start_loop_enabled() -> bool:
    if _REVIVE_ON_START_ENABLED is not None:
        return bool(_REVIVE_ON_START_ENABLED)
    # MINDFLOCK_REVIVE_ON_START=0 forces it OFF at boot regardless of the
    # setting (sandboxed servers: the e2e journeys, a scratch `serve`).
    if os.environ.get("MINDFLOCK_REVIVE_ON_START", "1") == "0":
        return False
    return not _restart._under_pytest()


#: None = automatic: on in a real server, OFF under pytest (the boot hold
#: reads every session in ENGINE, the developer's real state, and its tmux).
_HOLD_ON_START_ENABLED: Optional[bool] = None


def _hold_on_start_enabled() -> bool:
    """Whether the lifespan runs :func:`core.revive.hold_on_boot`. Unlike the
    sweep it launches nothing, so ``MINDFLOCK_REVIVE_ON_START=0`` leaves it on
    (a sandboxed server holds its dead agents too)."""
    if _HOLD_ON_START_ENABLED is not None:
        return bool(_HOLD_ON_START_ENABLED)
    return not _restart._under_pytest()


#: None = automatic: on in a real server, OFF under pytest (the sleep sweep
#: stops agents of sessions in ENGINE, the developer's real state).
_SLEEP_LOOP_ENABLED: Optional[bool] = None


def _sleep_loop_enabled() -> bool:
    if _SLEEP_LOOP_ENABLED is not None:
        return bool(_SLEEP_LOOP_ENABLED)
    # MINDFLOCK_SLEEP=0 forces it OFF at boot regardless of the setting
    # (sandboxed servers: the e2e journeys, a scratch `serve`).
    if os.environ.get("MINDFLOCK_SLEEP", "1") == "0":
        return False
    return not _restart._under_pytest()


#: None = automatic: on in a real server, OFF under pytest (the auto-close
#: sweep closes sessions in ENGINE, the developer's real state).
_AUTO_CLOSE_LOOP_ENABLED: Optional[bool] = None

#: None = automatic: on in a real server, OFF under pytest (the model
#: downshift sweep TYPES into agents in ENGINE, the developer's real state).
_MODEL_DOWNSHIFT_LOOP_ENABLED: Optional[bool] = None


def _model_downshift_loop_enabled() -> bool:
    if _MODEL_DOWNSHIFT_LOOP_ENABLED is not None:
        return bool(_MODEL_DOWNSHIFT_LOOP_ENABLED)
    # MINDFLOCK_MODEL_DOWNSHIFT=0 forces it OFF at boot (sandboxed servers).
    if os.environ.get("MINDFLOCK_MODEL_DOWNSHIFT", "1") == "0":
        return False
    return not _restart._under_pytest()


def _auto_close_loop_enabled() -> bool:
    if _AUTO_CLOSE_LOOP_ENABLED is not None:
        return bool(_AUTO_CLOSE_LOOP_ENABLED)
    # MINDFLOCK_AUTO_CLOSE=0 forces it OFF at boot regardless of the setting
    # (sandboxed servers: the e2e journeys, a scratch `serve`).
    if os.environ.get("MINDFLOCK_AUTO_CLOSE", "1") == "0":
        return False
    return not _restart._under_pytest()


@app.post("/api/server/revive-all")
async def post_server_revive_all(request: Request) -> JSONResponse:
    """Run the background-revive sweep now (:mod:`backend.web.core.revive`):
    relaunch every session whose agent should be running but isn't, two at a
    time, through the same path as ``/api/instances/{title}/revive``. Owner
    only (``auth.may_configure``, 403) — it launches agents. Waits for the
    sweep and returns ``{"revived": [...], "continued": [...], "skipped":
    {title: reason}, "already_running": n, "summary": "revived N, skipped M:
    ..."}``. Body ``{"titles": [...]}`` (the rail's "Start all") sweeps
    just those sessions, including agents the user quit — every row it names
    showed a Restart chip — which the plain sweep leaves alone. Either way it
    is a person's Start: sessions held offline (core.held) are released and
    started too."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — no body = the plain sweep
        payload = None
    only = None
    if isinstance(payload, dict) and payload.get("titles") is not None:
        titles = payload.get("titles")
        if not isinstance(titles, list) or not all(isinstance(t, str) for t in titles):
            return JSONResponse(
                {"error": "titles must be a list of session titles"}, status_code=400
            )
        only = titles
    # A person's Start all: while memory is low it asks first (409
    # memory_confirm until resent with start_anyway). Either way the sweep
    # itself still paces its launches through the launch gate.
    refusal = await _person_memory_refusal(payload)
    if refusal is not None:
        return refusal
    return JSONResponse(
        await _revive.sweep(trigger="on demand", only=only, release_held=True)
    )


@app.get("/api/system/memory")
def get_system_memory(sleep_now: int = 0) -> JSONResponse:
    """The machine's memory headroom (:mod:`backend.memory_pressure`):
    ``{"level": "ok"|"low"|"critical"|"unknown", "available", "total",
    "available_pct", "swap_total", "swap_free", "psi", "at", "message"}``.
    While ``level`` is low or critical, agent-spawned sessions are refused,
    team runs start no new lines and the revive sweep waits; ``message`` is
    the one-line reason (empty when ok).

    Also the gauge's CPU line, ``cpu`` (:func:`backend.cpu_pressure.snapshot`:
    ``{"level": "ok"|"busy"|"overloaded"|"unknown", "words", "load",
    "cores", "psi", "why", …}``), and ``long_commands``: every command an
    agent started that has run long while busy (core.long_commands), for
    the app's card.

    ``sleep_now`` (core.sleep.offer: who "Put idle agents to sleep" would
    put to sleep now, who stays and why) comes while memory is short, and
    whenever ``?sleep_now=1`` asks for it (the sidebar's Sleep idle
    sessions counts with it at any level)."""
    from backend import cpu_pressure as _cpu
    from backend import memory_pressure as _mem

    snap = _mem.snapshot()
    snap["message"] = _mem.describe(snap)
    snap["cpu"] = _cpu.snapshot()
    snap["long_commands"] = _long_commands.current()
    # The launch gate (core.launch_gate): what waits for memory, and why.
    snap["gate"] = _launch_gate.status()
    snap["capacity"] = _capacity_brief(_launch_gate.capacity())
    # Open terminal sockets against the tmux clients the server holds
    # (core.terminal_ws.stats): a difference is a leaked client.
    snap["terminals"] = _terminal_ws.stats()
    # What "Put idle agents to sleep" would do now, by the press's own rule
    # (core.sleep.offer), so no button offers more: while memory is short,
    # or when asked.
    if sleep_now or snap.get("level") in ("low", "critical"):
        snap["sleep_now"] = _sleep.offer()
    return JSONResponse(snap)


def _capacity_brief(cap: dict) -> dict:
    """The capacity fields a status read carries (the full set is
    ``GET /api/memory/capacity``)."""
    return {
        k: cap.get(k)
        for k in (
            "room",
            "session_mb",
            "available_mb",
            "reserve_mb",
            "why",
            "hint",
        )
    }


@app.get("/api/memory/capacity")
def get_memory_capacity() -> JSONResponse:
    """How many more agent sessions fit now (core.launch_gate.capacity): the
    admission budget ``room = (available - reserve - penalties - growth still
    to come of the agents warming) / session_mb``. ``{"room": n | null,
    "session_mb", "peak_mb", "available_mb", "reserve_mb", "penalty_mb",
    "to_come_mb", "free_mb", "short_mb", "level", "source":
    "measured"|"default", "samples", "live", "cap", "warming", "why",
    "hint", "shield": {...}}``. ``room`` null: memory is not measured here
    and there is no live cap. ``shield`` is the memory shield's state
    (core.memory_shield.status: the last shed, Voice Lab held back)."""
    from backend.web.core import memory_shield as _shield

    cap = _launch_gate.capacity()
    cap["shield"] = _shield.status()
    return JSONResponse(cap)


# --------------------------------------------------------------------------- #
# The launch gate (core.launch_gate): every agent start asks it first.
# --------------------------------------------------------------------------- #
def _start_anyway(payload) -> bool:
    """Whether a person's request carries ``start_anyway: true`` (the memory
    confirm's Start anyway)."""
    return isinstance(payload, dict) and payload.get("start_anyway") is True


async def _person_memory_refusal(payload=None) -> Optional[JSONResponse]:
    """A person's start (New, Duplicate, Start, Start all, Resume, Wake): None
    when the gate says go or they chose Start anyway, else **409**
    ``{"memory_confirm": true, "level", "message", ...}`` for the app's
    confirm (:func:`core.launch_gate.person_refusal`)."""
    if _start_anyway(payload):
        return None
    verdict = await asyncio.to_thread(_launch_gate.decide, "person")
    body = _launch_gate.person_refusal(verdict)
    return None if body is None else JSONResponse(body, status_code=409)


async def _body_dict(request: Request) -> dict:
    """The request's JSON object body, ``{}`` when there is none."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — no body is the common case
        return {}
    return body if isinstance(body, dict) else {}


@app.get("/api/launch-gate")
def get_launch_gate() -> JSONResponse:
    """What the launch gate (core.launch_gate) is holding: ``{"holding",
    "queued": [{"id", "title", "kind", "source", "parent", "since",
    "reason", "position", "creates"}], "reason", "live", "cap", "warming",
    "projected_available", "projected_level"}``. ``why`` (each item, and the
    head's at the top) names what holds it: memory|warming|cap|spacing|queue|
    restart."""
    return JSONResponse(_launch_gate.status())


@app.post("/api/launch-gate/{title}/start")
async def post_launch_gate_start(title: str, request: Request) -> JSONResponse:
    """Start anyway: launch a session waiting for memory now, past the gate
    (the row's Start-anyway action). Owner only (it launches an agent). **404**
    when nothing by that name waits. A person's start like Start/Restart:
    while memory is low or critical it is **409** ``{"memory_confirm": true,
    ...}`` until resent with ``{"start_anyway": true}``. → ``{"title",
    "started": bool, "error"}``."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if _launch_gate.waiting(title) is None:
        return JSONResponse(
            {"error": "%s is not waiting for memory" % title}, status_code=404
        )
    refusal = await _person_memory_refusal(await _body_dict(request))
    if refusal is not None:
        return refusal
    loops = _session_create._LAUNCH_LOOP
    loops["loop"] = loops["loop"] or asyncio.get_running_loop()
    _was, err = await asyncio.to_thread(_launch_gate.start_now, title)
    if title in ENGINE.instances:
        _republish_session(title)
    return JSONResponse({"title": title, "started": err is None, "error": err or ""})


@app.post("/api/launch-gate/{title}/cancel")
async def post_launch_gate_cancel(title: str, request: Request) -> JSONResponse:
    """Stop waiting: drop a launch from the gate's queue. A queued create is
    never made, and a queued relaunch or wake stays Offline/asleep. **404**
    when nothing by that name waits. → ``{"title", "cancelled": true}``."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    rec = _launch_gate.waiting(title)
    if not _launch_gate.cancel(title):
        # Nothing waits: a start that failed after its wait leaves a row
        # (core.pending start_failed); this is also how a person dismisses it.
        if _pending.dismiss(title):
            return JSONResponse({"title": title, "cancelled": True, "dismissed": True})
        return JSONResponse(
            {"error": "%s is not waiting for memory" % title}, status_code=404
        )
    if rec and rec.get("creates"):
        _pending.drop(title)
    if title in ENGINE.instances:
        _republish_session(title)
    return JSONResponse({"title": title, "cancelled": True})


@app.post("/api/launch-gate/{title}/try-again")
async def post_launch_gate_try_again(title: str, request: Request) -> JSONResponse:
    """A queued start that failed, made again from the request held with its
    row (core.session_create ``try_again``): exactly once — a second press
    is **409** ``{"held": false}``. → the create's own answer."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    status, body = await _session_create.try_again(title)
    return JSONResponse(body, status_code=status)


@app.post("/api/launch-gate/{title}/put-back")
async def post_launch_gate_put_back(title: str, request: Request) -> JSONResponse:
    """The Undo of a Close on a session that waited for a slot
    (core.close_waiting): its start waits again where it stood, with its row.
    **404** when there is nothing to put back (never closed, or closed more
    than two minutes ago). → ``{"title", "position"}``."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    rec = _close_waiting.undo(title)
    if rec is None:
        return JSONResponse(
            {"error": "%s has nothing to put back" % title}, status_code=404
        )
    return JSONResponse({"title": title, "position": rec.get("position")})


@app.post("/api/server/sleep-idle")
async def post_server_sleep_idle(request: Request) -> JSONResponse:
    """Put idle agents to sleep now (the memory confirm's second choice;
    :func:`core.sleep.sleep_idle_now`): every agent whose turn has ended and
    that nobody is watching, longest-idle first, at most ``limit`` (body,
    default 8). Owner only. → ``{"slept": [titles], "freed_mb": n, "stays":
    {title: why}}`` (what it counted is ``GET /api/system/memory``'s
    ``sleep_now``, by the same rule)."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    body = await _body_dict(request)
    try:
        limit = max(1, min(32, int(body.get("limit") or 8)))
    except (TypeError, ValueError):
        limit = 8
    return JSONResponse(await asyncio.to_thread(_sleep.sleep_idle_now, None, limit))


@app.get("/api/system/slots")
def get_system_slots() -> JSONResponse:
    """Heavy-job slots (``mindflock slot``, :mod:`backend.slot`): ``{"slots":
    N, "source": "env"|"setting"|"default", "pools": [{"name", "holders":
    [{"slot", "pid", "cmd", "cwd", "since", "max", "session"}], "waiters":
    [{..., "position"}]}], "running": n, "waiting": n}``. ``session`` is the
    MindFlock session a holder or waiter runs in ("" when none), matched by
    its tmux pane, then its working folder. Read from the lock dir: works
    for jobs started with no server, and is empty when nobody uses slots."""
    from backend import slot as _slot

    sessions = []
    for inst in list(ENGINE.instances.values()):
        try:
            folder = inst.GetWorktreePath() if inst.Started() else (inst.Path or "")
        except Exception:  # noqa: BLE001 — a half-built row maps by name only
            folder = getattr(inst, "Path", "") or ""
        sessions.append(
            {
                "title": inst.Title,
                "tmux_name": tmux.to_mindflock_tmux_name(inst.Title),
                "folder": folder,
            }
        )
    return JSONResponse(_slot.status(sessions))


#: How often the memory watch re-reads (backend.memory_pressure caches 2s).
_MEMORY_WATCH_SECONDS = 10.0


async def _memory_watch_loop() -> None:
    """Log and emit ``system.memory_changed`` when the memory level changes,
    so a user event hook (``~/.mindflock/hooks/system.memory_changed/``) can
    page someone before the OOM killer does. The UI polls the route."""
    from backend import memory_pressure as _mem

    last = "ok"
    while True:
        try:
            snap = await asyncio.to_thread(_mem.snapshot)
            lvl = str(snap.get("level") or "unknown")
            if lvl != "unknown" and lvl != last:
                msg = _mem.describe(snap) or "memory recovered"
                if log.InfoLog is not None:
                    log.InfoLog.Printf("memory: %s -> %s (%s)", last, lvl, msg)
                _events.BUS.emit(
                    "system.memory_changed",
                    old=last,
                    new=lvl,
                    data={"message": msg, "memory": snap},
                )
                last = lvl
            # The memory shield (core.memory_shield): put idle agents to
            # sleep once critical has held. Every pass, so its "critical
            # since" clock resets. Voice is never shed for memory (owner,
            # 2026-11-10).
            if lvl != "unknown":
                await asyncio.to_thread(_memory_shield_tick, snap)
        except Exception:  # noqa: BLE001 — a watch must never die
            pass
        await asyncio.sleep(_MEMORY_WATCH_SECONDS)


def _memory_shield_tick(snap: dict) -> dict:
    """One :func:`core.memory_shield.tick` on this server. Never raises."""
    try:
        from backend.web.core import memory_shield as _shield

        return _shield.tick(sys.modules[__name__], snap)
    except Exception:  # noqa: BLE001
        return {}


# --------------------------------------------------------------------------- #
# Engine updates (Settings → Advanced)
# --------------------------------------------------------------------------- #
# The desktop shell has its own updater (electron/main.js `engine:install`), and
# keeps it: it can install while nothing of its own is being replaced. These
# routes are for every OTHER client — a browser on the tailnet, /m, a second
# machine — which until now could be told it was behind and do nothing about it.
# See core.self_update for why the install is detached and its progress is a
# file rather than a variable in this process.


def _note_local_shell(request: Request) -> None:
    """The desktop app's update poll carries ``X-MindFlock-Shell`` too: it
    keeps ``managed_by_shell`` fresh (core.self_update)."""
    shell = request.headers.get(_remote.SHELL_HEADER) if request is not None else None
    if shell and _auth._from_this_machine(request.scope):
        _remote.note_shell_version(shell)


@app.get("/api/update/check")
async def get_update_check(request: Request, refresh: int = 0) -> JSONResponse:
    """What is installed, what is released, and whether this install can update.

    Never 500s and never turns "couldn't reach GitHub" into "up to date": a
    failed lookup answers ``latest: null``, which the screen renders as exactly
    that. ``refresh=1`` bypasses the 15-minute cache behind the Check button
    (and, for a development checkout, looks at its remote now).

    Also how this machine takes new versions (``mode``, ``mode_set``,
    ``managed_by_shell``, ``auto``) and, for a development checkout, where
    it stands (``dev``) — see core.update_watch.status_fields.
    """
    _note_local_shell(request)
    current = _self_update.installed_version()
    # Mode off: nothing is looked up unless the person asks (refresh=1) —
    # the desktop app still polls this route for the mode alone.
    look = bool(refresh) or _self_update.update_mode()[0] != "off"
    try:
        if look:
            release = await _self_update.latest_release(force=bool(refresh))
        else:
            release = _self_update.cached_release()
    except Exception:  # noqa: BLE001 — a version line never fails a screen
        release = None
    latest = (release or {}).get("version", "")
    kind = _self_update.install_kind()
    dev = None
    if kind == "editable":
        from backend.web.core import dev_update as _dev_update

        try:
            dev = await asyncio.to_thread(
                _dev_update.status, refresh=look, force=bool(refresh)
            )
        except Exception:  # noqa: BLE001
            dev = None
        blocked = (
            ""
            if dev and dev.get("can_update")
            else str((dev or {}).get("why_not") or "")
            or "This development checkout could not be found."
        )
        available = bool(dev and dev.get("can_update") and dev.get("behind", 0) > 0)
    else:
        blocked = _self_update.blocked_reason()
        available = _self_update.is_newer(latest, current)
    if refresh:
        # A "Check now" is a detection like the half-hourly one: in auto mode
        # what it found starts installing; in ask mode it is announced once.
        await _update_watch.announce()
    # Settles a dead installer as interrupted before the state is read.
    await asyncio.to_thread(_self_update.running)
    st = _self_update.read_state()
    tag = (release or {}).get("tag", "")
    return JSONResponse(
        {
            "current": current,
            "commit": _self_update.installed_commit(),
            "latest": latest,
            "tag": tag,
            "release_url": (release or {}).get("url", ""),
            "notes": (release or {}).get("notes", ""),
            "checked": release is not None,
            "available": available,
            "kind": kind,
            # Where `kind` came from: install.sh's install.json, or the path
            # of the running package. A dev checkout always wins the path.
            "method_source": (
                "install.json"
                if kind != "editable"
                and _self_update.read_install_json().get("method") == kind
                else "detected"
            ),
            # For a development checkout: where it is. `editable_commands` is
            # for screens from before checkouts updated themselves (`dev`).
            "checkout": _self_update.install_checkout(),
            "editable_commands": (
                _self_update.editable_update_commands(tag) if kind == "editable" else []
            ),
            "blocked": blocked,
            "repo": _self_update.UPDATE_REPO,
            "state": st.get("state", "idle"),
            # The install finished but this process isn't running it yet: the
            # screen says "Installed — restarting…", never "Update to vX" again.
            "restart_pending": _self_update.restart_pending(st),
            # The last update's outcome, for "was interrupted — Try again" and
            # "rolled back to vX (see log)".
            "last": {
                k: st[k]
                for k in ("ref", "version", "from_version", "error", "code", "healthy")
                if k in st
            },
            **_update_watch.status_fields(blocked, dev),
        }
    )


@app.post("/api/update/mode")
async def post_update_mode(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Set how this machine takes new versions (``updates.mode``): ``auto``
    installs by itself and restarts when nobody is typing, ``ask`` offers
    each version once, ``off`` neither checks nor announces. Owner only,
    like ``/api/update/start``. → ``{mode}``; 400 for any other value."""
    _note_local_shell(request)
    try:
        allowed = bool(await _auth.privileged(request.scope))
    except Exception:  # noqa: BLE001 — fail closed
        allowed = False
    if not allowed:
        return JSONResponse(
            {"error": "updates can only be set by this computer's owner"},
            status_code=403,
        )
    mode = (payload or {}).get("mode") if isinstance(payload, dict) else None
    if not isinstance(mode, str) or mode.strip().lower() not in _self_update.MODES:
        return JSONResponse(
            {"error": "mode must be one of: %s" % ", ".join(_self_update.MODES)},
            status_code=400,
        )
    from backend.config.settings import SettingsUnreadable, UNREADABLE_HINT

    try:
        mode = await asyncio.to_thread(_self_update.set_update_mode, mode)
    except SettingsUnreadable:
        return JSONResponse({"error": UNREADABLE_HINT}, status_code=409)
    # A switch to auto (or ask) acts at the next tick, not in half an hour.
    _update_watch.check_soon()
    return JSONResponse({"mode": mode})


@app.get("/api/version")
async def get_version() -> JSONResponse:
    """Which build this server is running → ``{"version", "commit"}``: the
    engine's version and the full commit it was installed or checked out
    from ("" when unknown). Nothing else: no path, no remote, no account —
    what Settings and the bottom bar's hover say, and what a person can read
    off a laptop to say which build they are on."""
    return JSONResponse(
        {
            "version": _self_update.installed_version(),
            "commit": _self_update.installed_commit(),
        }
    )


@app.post("/api/update/start")
async def post_update_start(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Install the newest release (or an explicit ``ref``) and report back.

    The ref is resolved server-side by default rather than taken from the
    client: the button says "update to the newest version", and the newest
    version is not something a stale settings screen should get to decide.

    Only the owner may start one (:func:`backend.web.core.auth.privileged` —
    a credential, this machine, or a trusted tailnet account; never a request
    another MindFlock relays): with the gate off, any tailnet node could
    otherwise reinstall this engine. And an explicit ``ref`` from anywhere
    but this machine must be a published release tag at or above the running
    version (:func:`~backend.web.core.self_update.check_remote_ref`) — a
    branch or a downgrade is a developer's move, made at this keyboard.
    """
    try:
        allowed = bool(await _auth.privileged(request.scope))
    except Exception:  # noqa: BLE001 — fail closed
        allowed = False
    if not allowed:
        return JSONResponse(
            {
                "ok": False,
                "error": "updates can only be started by this computer's owner",
            },
            status_code=403,
        )
    ref = str((payload or {}).get("ref", "") or "").strip()
    if ref and not _auth._from_this_machine(request.scope):
        reason, status = await _self_update.check_remote_ref(ref)
        if reason:
            return JSONResponse({"ok": False, "error": reason}, status_code=status)
    if _self_update.install_kind() == "editable":
        # A development checkout follows its own branch: no release to find.
        result = await asyncio.to_thread(_self_update.start_update, "")
        return JSONResponse(result, status_code=200 if result.get("ok") else 400)
    if not ref:
        try:
            release = await _self_update.latest_release()
        except Exception:  # noqa: BLE001
            release = None
        if not release:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "could not reach GitHub to find the newest release",
                },
                status_code=502,
            )
        ref = release["tag"]
    result = await asyncio.to_thread(_self_update.start_update, ref)
    if not result.get("ok"):
        return JSONResponse(result, status_code=400)
    return JSONResponse(result)


@app.get("/api/update/state")
def get_update_state() -> JSONResponse:
    """Progress of the running (or last) update, plus the restart it earns.

    The restart is triggered from HERE, on the first poll that sees a finished
    install, rather than by the installer itself — see core.self_update for why
    that is the cheaper half of the deal. ``restarting`` tells the UI to start
    waiting for the server to come back, which is the same wait the Restart
    button already does.
    """
    state, restart_now = _self_update.finish_state()
    if restart_now:
        _restart.reset_tailscale_attempts()
        # Same mode as now (see core.update_watch).
        _restart.reexec_soon(keep_mode=True)
    return JSONResponse({**state, "restarting": restart_now})


# --------------------------------------------------------------------------- #
# System logs (Settings → System logs)
# --------------------------------------------------------------------------- #


@app.get("/api/logs")
def get_logs(name: str = "server") -> JSONResponse:
    """Server (and, when present, ingestion) log tail for Settings → System logs.

    Returns the source list plus the tail of the selected log. Never 500s — the
    settings screen shows whatever it can."""
    try:
        sources = _log_sources()
        by_name = {s["name"]: s for s in sources}
        selected = name if name in by_name else sources[0]["name"]
        text, size, exists = "", 0, False
        chosen = by_name.get(selected)
        if chosen is not None:
            p = Path(chosen["path"])
            try:
                if p.exists():
                    exists = True
                    text, size = _read_log_tail(p)
            except OSError as err:
                text = "could not read log: %s" % err
        return JSONResponse(
            {
                "sources": sources,
                "selected": selected,
                "text": text,
                "size": size,
                "exists": exists,
                "truncated": size > _LOG_TAIL_MAX,
            }
        )
    except Exception:  # noqa: BLE001 — never break the settings screen
        return JSONResponse(
            {
                "sources": [],
                "selected": "",
                "text": "",
                "size": 0,
                "exists": False,
                "truncated": False,
            }
        )


@app.get("/api/usage")
def usage_windows(refresh: int = 0) -> JSONResponse:
    """Rolling-window (24h/7d/30d/365d) token + cost totals across all sessions,
    plus how each active CLI's usage is PAID for and — on subscription plans —
    the state of its active window.

    Extra keys on top of the period totals:
      * ``providers``: one ``{name, label, mode, window, window_note}`` entry
        per provider shown in the cost panel. ``mode`` is ``"metered"`` (own
        API key — dollar estimates are real marginal spend) or ``"windowed"``
        (plan — lead with percent/reset). ``window`` is ``{anchor, end, cost,
        tokens, budget, percent_used, source, …}`` for the active window, or
        ``null`` when idle/metered. ``default`` names the default provider.
      * ``year_estimated_before``: ``"YYYY-MM-DD"`` when the year total includes
        approximate days before that date (also per provider as
        ``estimated_before``); absent when the year is exact.
    """
    try:
        from backend.providers import usage_history

        out: dict = dict(usage_history.windows())
        out["providers"] = []
        out["default"] = ""
        try:
            default_p = providers.resolve(ENGINE.default_program())
            out["default"] = default_p.name
            # The cost panel shows only the providers that opted into it (the
            # bundled default CLIs: claude/codex/antigravity/aider) — always,
            # running or not — so it isn't cluttered by every provider that
            # happens to back a session. Others opt in via usage_panel_visible
            # (user TOMLs: [usage] visible = true).
            order: dict = {}
            entries = []
            for p in providers.all_providers():
                try:
                    if not p.usage_panel_visible():
                        continue
                except Exception:  # noqa: BLE001
                    continue
                entry = _provider_usage_entry(p)
                if not _usage_panel_keeps(p, entry, default_p.name):
                    continue
                order[p.name] = len(order)
                entries.append(entry)
            # Stable order: default first, then registry (registration) order —
            # claude, codex, antigravity, aider.
            entries.sort(
                key=lambda e: (e["name"] != default_p.name, order.get(e["name"], 99))
            )
            out["providers"] = entries
            # Top-level day/week/month/year is now the COMBINED total across
            # every reported provider (was Claude-only). Each provider's own
            # breakdown rides along in its `periods`; the Combined tab sums them.
            keys = ("in", "out", "cache_read", "cache_write", "cost")
            for period in ("day", "week", "month", "year"):
                combined = {k: 0 for k in keys}
                for e in entries:
                    pt = (e.get("periods") or {}).get(period) or {}
                    for k in keys:
                        combined[k] += pt.get(k, 0) or 0
                out[period] = combined
            # The year includes approximate days (an older ledger's figures)
            # before this date in at least one provider — the UI notes it.
            ests = sorted(
                e["estimated_before"] for e in entries if e.get("estimated_before")
            )
            if ests:
                out["year_estimated_before"] = ests[-1]
        except Exception:  # noqa: BLE001 — providers are enrichment only
            pass
        try:  # each pooled account's own meter (core.usage_api.account_pools)
            from backend.web.core.usage_api import account_pools

            out["pools"] = account_pools(refresh=bool(refresh))
        except Exception:  # noqa: BLE001 — enrichment only
            out["pools"] = {}
        # The last day's switches at a limit (core.limit_switch.recent): the
        # Usage popover's Today, the bar's flash, the tile's chip.
        from backend.web.core import limit_switch as _ls

        out["switches"] = _ls.recent()
        return JSONResponse(out)
    except Exception:  # noqa: BLE001 — history is optional; never 500 the UI
        return JSONResponse({})


def _usage_panel_keeps(p, entry: dict, default_name: str) -> bool:
    """Whether a panel provider earns its tab: it is the default agent, its
    CLI is installed here, or it has usage on record. A bundled agent this
    machine never had stays out — on a Codex-only machine a zero "Claude"
    tab (a windowed plan) also flipped the whole panel to plan wording.
    Any doubt keeps the tab."""
    try:
        if p.name == default_name:
            return True
        from backend.web.core import settings_hooks as _sh

        if _sh.provider_installed(p.name):
            return True
        if entry.get("window"):
            return True
        year = (entry.get("periods") or {}).get("year") or {}
        return any(year.get(k) for k in ("in", "out", "cache_read", "cache_write"))
    except Exception:  # noqa: BLE001 — a probe failure keeps the tab
        return True


def _ticketing_connected() -> bool:
    """True when at least one ticketing source is usable (token present, plus
    the project/scope for providers that need one) — mirrors the Connections
    addon's per-source CONNECTED logic without importing the addon."""
    try:
        from backend.config import settings as _settings

        for s in _settings.load_settings().ticketing.sources:
            provider = (s.provider or "").strip().lower()
            has_secret = bool(s.api_token) or provider == "github_issues"
            needs_scope = provider in ("github_issues", "asana")
            scope_ok = bool(s.project) if needs_scope else True
            if has_secret and scope_ok:
                return True
    except Exception:  # noqa: BLE001 — capability probes must never 500
        pass
    return False


_GITHUB_CAP_CACHE: list = [0.0, False]  # [fresh_until_epoch, value]
_GITHUB_CAP_TTL = 60.0


def _github_pr_available() -> bool:
    """Whether MindFlock can open/merge a PR itself right now (cached 60s).

    True when EITHER rung of the PR ladder is usable: an authenticated ``gh``,
    or a resolvable GitHub token for the REST path. False only means the user
    would land on the browser fallback (a prefilled compare page) — pushing is
    unaffected either way, since that is always plain ``git push``.

    Cached because the sibling probes are a PATH stat and this one is not:
    ``gh auth status`` is a subprocess, and /api/config is hit on every page
    load. 60s is short enough that installing gh or pasting a token shows up
    almost immediately, without a restart.
    """
    now = time.time()
    if _GITHUB_CAP_CACHE[0] > now:
        return bool(_GITHUB_CAP_CACHE[1])
    try:
        val = gh_available() or _github_pr.has_token_sync()
    except Exception:  # noqa: BLE001 — capability probes must never 500
        val = False
    _GITHUB_CAP_CACHE[0] = now + _GITHUB_CAP_TTL
    _GITHUB_CAP_CACHE[1] = val
    return val


def _capabilities() -> dict:
    """Which optional integrations are usable right now.

    Only the coding agent is required to run MindFlock; everything else is
    progressive: no git -> sessions run in-place and diff/commit/PR surfaces
    hide; no tailscale -> the Mobile screen explains how to get phone access;
    no ticketing source -> ingestion surfaces point at Intake → Tickets;
    no github -> Make PR / Merge hand the user a prefilled compare page
    instead of opening the PR themselves (they never fail outright).
    ``agent_mcp`` is the one non-boolean: see :func:`_agent_mcp_caps`.
    ``team_runs`` says which team-run shapes the routes accept yet
    (``{"split", "together"}``, from ``core.team_runs.CAPABILITIES``) and
    ``max_pieces``, the most pieces a split may have (MINDFLOCK_MAX_CHILDREN).
    Probed per-request (cheap) so installing/connecting takes effect on the
    next page load without a server restart.
    """
    return {
        "git": git_available(),
        # A CLI this machine can use (PATH, the macOS app bundle, or
        # $MINDFLOCK_TAILSCALE_BIN) — not Windows Tailscale seen from WSL.
        "tailscale": _tailscale_cli.available(),
        "ticketing": _ticketing_connected(),
        "github": _github_pr_available(),
        "agent_mcp": _agent_mcp_caps(),
        "team_runs": dict(
            _team_runs.CAPABILITIES, max_pieces=_team_run_driver._max_pieces()
        ),
        "orchestration": _orchestration_caps(),
    }


def _orchestration_caps() -> dict:
    """The spawn guard-rails as they apply right now, for Settings → Agent
    orchestration: each cap's effective value, built-in default and where it
    comes from (``env`` — an env var overrides the setting — ``settings`` or
    ``default``)."""
    out = {}
    for key, env, default in (
        ("max_children", _lineage.MAX_CHILDREN_ENV, _lineage.DEFAULT_MAX_CHILDREN),
        (
            "max_spawn_depth",
            _lineage.MAX_SPAWN_DEPTH_ENV,
            _lineage.DEFAULT_MAX_SPAWN_DEPTH,
        ),
        ("max_spawned", _lineage.MAX_SPAWNED_ENV, _lineage.DEFAULT_MAX_SPAWNED),
    ):
        out[key] = {
            "value": _lineage.limit(env, default),
            "default": default,
            "source": _lineage.source(env),
            "env": env,
        }
    return out


def _agent_mcp_caps() -> dict:
    """Whether new launches attach the MindFlock MCP, and to which CLIs.

    ``{"enabled": bool, "providers": [names]}`` — what the MCP's spawn tool
    reads to decide whether a child can report back (its report-back footer
    names an MCP tool, which only exists when the child's CLI is attached).
    Never raises: an unreadable state reports attach as off."""
    try:
        from backend.providers import mcp_attach as _mcp_attach

        return {
            "enabled": bool(_mcp_attach.enabled()),
            "providers": list(_mcp_attach.supported_providers()),
        }
    except Exception:  # noqa: BLE001 — a capability probe must never 500
        return {"enabled": False, "providers": []}


def _start_agent_override(payload: dict) -> str:
    """A validated per-start Agent CLI from a force-start body, or ``""``.

    Every Work row can start on a CLI other than the one its source / repo card
    is configured for — you notice mid-review that this one wants a different
    model, and re-configuring the whole queue to run one item is the wrong shape
    of action. ``""`` (the default) means "use the configured chain", so an old
    client that sends nothing behaves exactly as before.

    Raises :class:`ValueError` for a name no provider answers to, rather than
    silently launching the default: a typo that quietly ran the wrong CLI is
    worse than a rejected request.
    """
    name = str((payload or {}).get("agent", "") or "").strip()
    if not name:
        return ""
    # The same set /api/providers offers the picker, `generic` excluded: it is
    # the fallback for an arbitrary typed-in program, not a CLI anyone means to
    # choose, and advertising it in the error would send people to a dead end.
    known = {p.name for p in providers.all_providers() if p.name != "generic"}
    if name not in known:
        raise ValueError(
            "unknown agent %r — pick one of: %s" % (name, ", ".join(sorted(known)))
        )
    return name


def _start_depth_override(payload: dict) -> str:
    """A validated per-start autopilot depth from a force-start body, or ``""``.

    The intake twin of :func:`_start_agent_override`, and deliberately the same
    shape: ``""`` means "use the configured chain", so an old client that sends
    nothing behaves exactly as before, and an unknown rung is rejected rather
    than silently downgraded — an item that quietly stopped at the wrong rung is
    worse than a refused request.

    Unlike a per-SOURCE default, an individual item MAY choose ``merge``: the
    person picking it is looking at the one thing it will merge.
    """
    raw = str((payload or {}).get("depth", "") or "").strip()
    if not raw:
        return ""
    depth = _autopilot.normalize_depth(raw)
    if depth == "off":
        return "off"
    if depth not in _autopilot.DEPTHS:
        raise ValueError(
            "unknown depth %r — pick one of: %s" % (raw, ", ".join(_autopilot.DEPTHS))
        )
    return depth


def _start_plan_override(payload: dict) -> str:
    """A validated per-start flight plan id from a force-start body, or ``""``
    (the server's own resolution, :func:`_intake_plan`). The third sibling of
    :func:`_start_agent_override` / :func:`_start_depth_override`: a plan that
    does not exist is refused, never quietly replaced by the default."""
    raw = (payload or {}).get("plan", "")
    if raw in (None, ""):
        return ""
    if not isinstance(raw, str):
        raise ValueError("plan must be a plan id")
    plan = raw.strip()
    if plan and _flights.get_plan(plan) is None:
        raise ValueError("unknown plan %r — see GET /api/flights/plans" % plan)
    return plan


def _start_effort_override(payload: dict) -> str:
    """A validated per-start thinking-effort rung from a force-start body, or ``""``.

    The third member of the per-item override family (:func:`_start_agent_override`,
    :func:`_start_depth_override`) and the same shape: ``""`` means "whatever the
    CLI does by default", so an old client that sends nothing behaves exactly as
    before, and a junk rung is refused rather than silently downgraded.

    The rungs are neutral; :mod:`backend.providers.effort` translates them into
    whichever CLI is about to run (and clamps a rung above that CLI's ceiling),
    which is why validation here is against the ladder and not against flags.
    """
    return _provider_effort.validate((payload or {}).get("effort", ""))


def _start_launch_args(program: str, effort: str):
    """Per-session launch args for an intake start, or ``None``.

    ``None`` = this start adds nothing, so the session inherits the global
    default launch flags exactly as it always has (``InstanceOptions.launch_args``
    treats an explicit value — even an empty one — as "use verbatim"). When an
    effort rung DOES contribute flags, the provider's configured defaults are
    folded back in first, so asking for more thinking never costs a session the
    flags the user set in Settings → Coding CLI.
    """
    args = _provider_effort.launch_args(program, effort)
    if not args:
        return None
    return _instance.merge_launch_args(
        _instance.provider_default_launch_args(program), args
    )


def _cap_source_depth(depth: str) -> str:
    """Clamp a per-SOURCE default to the rungs a source may choose.

    A source default applies to every future item with no human in the loop, so
    it may not be ``merge`` however the settings file was edited. An individual
    item can still choose it — the person picking it is looking at the one thing
    it will merge.
    """
    d = _autopilot.normalize_depth(depth)
    if d in ("", "off"):
        return ""
    return d if d in _autopilot.SOURCE_DEPTHS else "pr"


def _source_intake_depth(source_id: str) -> str:
    """The configured autopilot depth for a ticketing source, or ``""``."""
    try:
        from backend.config import settings as _settings

        sources = list(_settings.load_settings().ticketing.sources)
        # An exact source key first: two sources may share a provider, and a
        # provider match on the first must not answer for the second.
        for src in sources:
            if getattr(src, "id", "") == source_id:
                return _cap_source_depth(getattr(src, "depth", ""))
        for src in sources:
            if getattr(src, "provider", "") == source_id:
                return _cap_source_depth(getattr(src, "depth", ""))
    except Exception:  # noqa: BLE001
        pass
    return ""


def _repo_intake_depth(repo: str, kind: str) -> str:
    """The configured autopilot depth for a GitHub repo's PRs or issues.

    ``kind`` is ``"prs"`` or ``"issues"`` — the two have separate override maps
    because a repo whose PRs you want reviewed automatically is not necessarily
    one whose issues you want carried to a PR.
    """
    try:
        from backend.config import settings as _settings

        gh = _settings.load_settings().github
        table = gh.issue_repo_settings if kind == "issues" else gh.repo_settings
        block = (table or {}).get(repo) or {}
        return _cap_source_depth(block.get("depth", ""))
    except Exception:  # noqa: BLE001
        return ""


def _arm_intake_autopilot(
    title: str, depth: str, source: str, item: str, message: str = "", by: str = "user"
) -> None:
    """Arm the autopilot for a session an intake start is about to create.

    Called BEFORE the launch task, on purpose: the record is keyed by title, and
    the title an ingested item produces is deterministic, so arming first means
    the target survives a provisioning crash or a server restart mid-launch. A
    record whose session never appears is dropped by the driver's prune.
    """
    if not title or not depth or depth == "off":
        return
    try:
        _autopilot.arm(
            title,
            depth,
            source=source,
            item=item,
            message=message,
            # The intake message is the ITEM'S name ("Fix login redirect loop"),
            # which is the work as REQUESTED, not the change as MADE — and it is
            # identical for every commit a multi-commit run makes. So it is a
            # placeholder like the ⏩ button's: good enough to commit under if
            # nothing better arrives, and replaced at commit time by a message
            # written from the final diff (the ✨ button's generator).
            message_auto=bool(message),
            retryable=_precommit_retry_hooks(),
            boot=_SERVER_BOOT_ID,
            # An agent's spawn_ticket_session(autopilot=...) is the AGENT's
            # choice (it may change it again), never mistaken for the user's.
            by=by,
        )
    except Exception:  # noqa: BLE001 — never fail a launch over the autopilot
        pass


def _source_intake_plan(source_id: str) -> str:
    """The flight plan configured for a ticketing source (``plan``), or ``""``.
    Matched like :func:`_source_intake_depth`: the exact source key first."""
    from backend.config import settings as _settings

    try:
        sources = list(_settings.load_settings().ticketing.sources)
        for match in ("id", "provider"):
            for src in sources:
                if getattr(src, match, "") == source_id:
                    return str(getattr(src, "plan", "") or "").strip()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _repo_intake_plan(repo: str, kind: str) -> str:
    """The flight plan configured for a GitHub repo's PRs or issues (``kind``
    ``"prs"`` / ``"issues"``, the two override maps), or ``""``."""
    from backend.config import settings as _settings

    try:
        gh = _settings.load_settings().github
        table = gh.issue_repo_settings if kind == "issues" else gh.repo_settings
        return str(((table or {}).get(repo) or {}).get("plan", "") or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _intake_plan(
    kind: str,
    plan: str = "",
    depth_override: str = "",
    configured: str = "",
    depth: str = "",
) -> str:
    """The flight plan an intake start of ``kind`` (``ticket``/``pr``/``issue``)
    flies, ``""`` for none (docs/flights.md "How a ticket becomes a flight").

    In order: the start's explicit ``plan``; a per-start ``depth_override``
    (a row's pick, a team run's ``"off"``, an agent's ``autopilot=``) cut from
    the built-in — a choice made for THIS start outranks the source's
    standing one; the source's ``plan`` setting, when that plan still exists;
    the built-in cut at the source's ``depth``. ``off``/``agent`` is no flight,
    which is today's behaviour exactly. Never raises."""
    try:
        # A lane route (Commit … Merge when green) is the ladder of its depth.
        if plan:
            return _flights.intake_plan_of(kind, plan)
        if depth_override:
            return _flights.plan_for_depth(kind, depth_override)
        if configured and _flights.get_plan(configured) is not None:
            return _flights.intake_plan_of(kind, configured, source=True)
        return _flights.plan_for_depth(kind, depth)
    except Exception:  # noqa: BLE001 — an unreadable store is "no flight"
        return ""


def _arm_intake_flight(
    title: str,
    plan_id: str,
    subject: dict,
    by: str = "user",
    branch: str = "",
    armed: Optional[list] = None,
) -> Optional[dict]:
    """:func:`flights.arm_pending` for an intake title, or None when it could
    not be armed (logged). A flight left on the title by an earlier start whose
    session never appeared is cancelled first: no session, nothing to keep.
    ``armed`` (out) gets the new flight's id (see :func:`_arm_intake`)."""
    who = by if str(by).startswith("agent:") else "intake"
    for attempt in (1, 2):
        try:
            flight = _flights.arm_pending(
                title, plan_id, subject, by=who, branch=branch
            )
        except _flights.FlightError as err:
            stale = _flights.for_session(title)
            if (
                attempt == 1
                and err.error == "in_flight"
                and stale is not None
                and title not in ENGINE.instances
            ):
                _cancel_intake_flight(title, "replaced by a new start")
                continue
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("flight for %s not armed: %v", title, err.detail)
        except Exception as err:  # noqa: BLE001 — never fail a launch over it
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("flight for %s not armed: %v", title, err)
        else:
            if armed is not None:
                armed.append(flight["id"])
            try:
                # On the Board from second one (flight.changed is a refetch).
                _flight_driver._announce(None, flight)
            except Exception:  # noqa: BLE001
                pass
            return flight
        return None
    return None


def _arm_intake(
    title: str,
    depth: str,
    source: str,
    item: str,
    message: str = "",
    by: str = "user",
    *,
    plan: str = "",
    subject: Optional[dict] = None,
    branch: str = "",
    armed: Optional[list] = None,
) -> str:
    """What an intake start arms before its session exists: the flight of
    ``plan`` (resolved by :func:`_intake_plan`) when there is one, else the
    autopilot ``depth`` (:func:`_arm_intake_autopilot`). A flight's ship steps
    arm their own lanes, so the depth is armed beside a flight only when its
    plan has none — and an autopilot record left on the title by an earlier
    start is dropped, so it can't ship the session beside the flight.
    ``branch`` is the branch the start cuts (the plan's ``{branch}``).

    Returns the text to append to the intake prompt: the plan's first agent
    step's own ``prompt`` (placeholders filled), ``""`` without one.

    ``armed`` (out): gets the id of the flight this start armed, so its
    failure path cancels that flight and no other
    (:func:`_cancel_intake_flight`)."""
    flight = (
        _arm_intake_flight(title, plan, subject or {}, by, branch, armed=armed)
        if plan
        else None
    )
    if flight is None or not any(s["kind"] == "ship" for s in flight["steps"]):
        _arm_intake_autopilot(title, depth, source, item, message=message, by=by)
    else:
        try:
            _autopilot.disarm(title)
        except Exception:  # noqa: BLE001
            pass
    if flight is None:
        return ""
    first = next((s for s in flight["steps"] if s["kind"] == "agent"), None)
    text = _flights.fill_prompt(
        (first or {}).get("config", {}).get("prompt") or "", flight
    )
    return "\n\n" + text.strip() if text.strip() else ""


def _cancel_intake_flight(
    title: str, reason: str, flight_id: Optional[str] = None
) -> None:
    """Cancel the flight armed for ``title`` whose session could not be
    created (``session.create_failed``) — and say so — and drop the autopilot
    record armed for it: neither may outlive the start that armed it. A title
    that has a live session (this launch lost a race to another) keeps both.

    ``flight_id``: the flight THIS start armed (``_arm_intake(armed=…)``;
    ``""`` = none). Any other flight on the title belongs to another start —
    the ticket pipeline's, say, whose session is still coming up — and is
    left alone, autopilot record included. ``None``: by title, as before."""
    try:
        if title in ENGINE.instances:
            return
        before = _flights.for_session(title)
        if flight_id is not None and before is not None and before["id"] != flight_id:
            return
        _autopilot.disarm(title)
        if before is None:
            return
        after = _flights.mutate(
            before["id"], lambda f: _flights.op_cancel(f, reason[:300])
        )
        _flight_driver._announce(before, after)
    except Exception:  # noqa: BLE001 — a failed launch is already being reported
        pass


#: The longest orchestrator ``note`` an intake start accepts.
_INTAKE_NOTE_MAX = 4000


async def _intake_lineage(payload: dict):
    """The lineage an agent asks for when it starts an intake item as its own
    worker (the MindFlock MCP's ``spawn_ticket_session``) →
    ``(lineage, None)`` or ``(None, error_response)``.

    ``lineage`` is ``{"parent", "spawned", "report_back", "note"}``. A payload
    that names none of them gets the all-empty lineage, and the start behaves
    exactly as it always did — the Intake panel sends none of them.

    Validated the way ``POST /api/instances`` validates the same fields:
    ``spawned`` and ``report_back`` strictly boolean (``spawned`` unlocks
    agent-driven deletion, so a string "false" must not read as True),
    ``parent`` a live session that is not over budget, and the spawn limits
    checked NOW, so the caller gets its 409 naming the knob instead of a 202
    and a failed background start. They are checked once more under the
    registry lock when the launch claims the title
    (:func:`_intake_claim_error`)."""
    parent = str(payload.get("parent", "") or "").strip()
    spawned = payload.get("spawned", False)
    if spawned is None:
        spawned = False
    if not isinstance(spawned, bool):
        return None, JSONResponse(
            {"error": "spawned must be a boolean"}, status_code=400
        )
    report_back = payload.get("report_back", False)
    if report_back is None:
        report_back = False
    if not isinstance(report_back, bool):
        return None, JSONResponse(
            {"error": "report_back must be a boolean"}, status_code=400
        )
    note = payload.get("note", "") or ""
    if not isinstance(note, str):
        return None, JSONResponse({"error": "note must be a string"}, status_code=400)
    note = note.strip()
    if len(note) > _INTAKE_NOTE_MAX:
        return None, JSONResponse(
            {"error": "note is longer than %d characters" % _INTAKE_NOTE_MAX},
            status_code=400,
        )
    if parent:
        if parent not in ENGINE.instances:
            return None, JSONResponse(
                {"error": "unknown parent session: %s" % parent}, status_code=400
            )
        if await asyncio.to_thread(_budget_locked, parent):
            return None, JSONResponse(
                {
                    "error": "parent session %s is over budget — raise its budget "
                    "before it spawns more sessions" % parent,
                    "budget_locked": True,
                },
                status_code=409,
            )
    if parent or spawned:
        limit_err = _lineage.spawn_limit_error(ENGINE.instances, parent, spawned)
        if limit_err:
            return None, JSONResponse({"error": limit_err}, status_code=409)
    lineage = {
        "parent": parent,
        "spawned": spawned,
        "report_back": report_back,
        "note": note,
    }
    return lineage, None


def _intake_claim_error(lineage: dict) -> Optional[str]:
    """Why an intake start's background launch may not claim its title after
    all — its parent went away, or a concurrent spawn took the last slot — or
    None. Called with ``ENGINE.lock`` held, like the create route's re-check."""
    parent = lineage.get("parent") or ""
    spawned = bool(lineage.get("spawned"))
    if not parent and not spawned:
        return None
    if parent and parent not in ENGINE.instances:
        return "parent session %s is gone" % parent
    return _lineage.spawn_limit_error(ENGINE.instances, parent, spawned)


def _intake_prompt_tail(lineage: dict, title: str, program: str):
    """What an agent-spawned intake start appends to its prompt →
    ``(text, report_back, reason)``.

    The orchestrator's ``note`` (scoping the worker: "only the API half"), then
    the MCP's report-back footer — the same text ``spawn_session`` appends —
    when the caller asked for it, has a parent to report to, and the agent
    tools are on. A worker whose CLI the MCP is not attached to gets the footer
    naming ``mindflock agent report_result`` (run from its shell), as
    ``spawn_session`` gives it. ``reason`` says why there is no footer when one
    was asked for."""
    parent = lineage.get("parent") or ""
    text = ""
    if lineage.get("note"):
        text += "\n\n## Note from session %s\n\n%s" % (
            parent or "outside the flock",
            lineage["note"],
        )
    if not lineage.get("report_back"):
        return text, False, ""
    if not parent:
        return text, False, "no parent to report to"
    caps = _agent_mcp_caps()
    if not caps.get("enabled"):
        return text, False, _PB_NO_TOOLS
    from backend.mcp.tools import report_footer

    try:
        provider = providers.resolve(program or "").name
    except Exception:  # noqa: BLE001
        provider = ""
    shell = provider not in (caps.get("providers") or ())
    return text + report_footer(title, parent, provider, cli=shell), True, ""


def _no_git_response() -> JSONResponse:
    """The uniform 409 for git-only endpoints when git isn't installed."""
    return JSONResponse(
        {
            "error": "git is not installed on this machine — install git to use "
            "diffs, commits, branches and PRs (see Settings → Doctor)"
        },
        status_code=409,
    )


@app.get("/api/config")
def get_config(request: Request) -> JSONResponse:
    """Client bootstrap config: default program, optional-integration
    capabilities, home dir, linked IDE name, first-run + auth-gate state."""
    return JSONResponse(
        {
            # Folded to the provider name when the stored value is a resolved
            # path to a known CLI: an existing config.toml carrying
            # "/opt/homebrew/bin/claude" (what a first run used to write) would
            # otherwise seed the New Session dialog with a program it doesn't
            # recognise, which it renders as an extra agent-dropdown entry.
            # Launch paths keep using the stored value — this is what the UI
            # shows and preselects.
            "default_program": providers.normalize_program(ENGINE.default_program()),
            "provisioning_available": provisioning.provisioning_available(),
            # Optional-integration availability (git / tailscale / ticketing):
            # the UI hides absent features and shows "connect X" guidance on
            # their settings screens instead.
            "caps": _capabilities(),
            "home": os.path.expanduser("~"),
            # Display name of the linked IDE (Settings → IDE) so the UI
            # can label its open/focus actions ("Cursor", "VS Code", …).
            "ide_name": ide_cfg.ide_name(),
            # What sessions run in: tmux, herdr or winmux (native Windows).
            # Names Settings' choice and shows the session menu's "Show in
            # herdr".
            "multiplexer": mux.backend(),
            # First-run gate: the setup checklist auto-shows only until the user
            # has ever created a session (or finished setup). See _mark_onboarded.
            "onboarded": _is_onboarded(),
            # An update from 0.x rather than a new install: the UI keeps what
            # 0.24 showed someone who never chose (its sidebar bars).
            "used_before_1_0": _used_before_1_0(),
            # This install's tidy removed by itself before 1.0 and is off now
            # (core.tidy_default): the 1.0 news says so in one line.
            "tidy_switched_off": _tidy_switched_off(),
            # Auth gate state so Settings can show the current effective mode.
            "auth_mode": _auth.effective_mode(),
            "auth_enabled": _auth.auth_enabled(),
            # The resolved fast-track rung, so the ⏩ button can NAME where it will
            # stop. Display only — the server still decides the actual depth when a
            # request omits one, which is what keeps this setting authoritative
            # instead of shadowed by a sticky client value.
            "fasttrack_depth": _fasttrack_depth(),
            # THE default every fast-track picker starts on (the New dialog,
            # Start together): a rung, or "off" — which the resolved rung above
            # can never say.
            "fasttrack_default": _fasttrack_default(),
            # The routes New starts on (SPEC §7.3): a single session's (Settings
            # › Routes & checks, "none" = Just the agent) and a batch's (the
            # fast-track default above, as its route).
            "default_route": _default_route(),
            "batch_route": _lanes.route_of_lane(_fasttrack_default()),
            # The percent a schedule's "Skip when usage is over" turns on at
            # (Settings › New work › Schedule).
            "schedule_usage_skip": _template_schedule_usage_skip(),
            # Where New's "Ask me before it ships" starts (Settings › Routes &
            # checks).
            "ship_ask_first": _ship_ask_first(),
            # A guest link (backend.web.core.guests): {label, sessions} — the
            # rail crosses out every other session; None for the owner.
            "guest": _guests.public_scope(request),
            # Flock mode's words (core.flock_mode): the request with its model
            # filled in — what the hotkey types and Flock mode injects.
            "flock": _flock_config(),
        }
    )


def _flock_config() -> dict:
    """``{request, model, decide, every_prompt}`` for ``/api/config`` —
    never raises."""
    from backend.config.settings import DEFAULT_WORKERS_MODEL, load_settings

    model = DEFAULT_WORKERS_MODEL
    try:
        model = load_settings().general.workers_model or model
    except Exception:  # noqa: BLE001 — the defaults still ask for workers
        pass
    return {
        "request": _flock_mode.request_text(),
        "model": model,
        # "Workers on every prompt": whether the agent places each prompt
        # (general.workers_decide) and the words that mode adds.
        "decide": _flock_mode.decides(),
        "every_prompt": _flock_mode.every_prompt_text(),
    }


def _used_before_1_0() -> bool:
    """This MindFlock home was used before 1.0: the once-per-home reading
    ``core.carry`` records. Unknown reads as a new install here: it only
    decides which sidebar bars show, and a new install starts without them."""
    try:
        from backend.web.core import carry as _carry

        return _carry.seed() == "before"
    except Exception:  # noqa: BLE001
        return False


def _is_onboarded() -> bool:
    """True once the user has ever created a session / finished first-run setup."""
    try:
        from backend.config import settings as _settings

        if _settings.load_settings().general.onboarded:
            return True
    except Exception:  # noqa: BLE001
        pass
    # A returning user is obviously past first-run even if the flag predates this
    # field: they have live sessions, or a history of closed ones.
    if ENGINE.instances:
        return True
    try:
        return bool(_load_recently_closed())
    except Exception:  # noqa: BLE001
        return False


def _mark_onboarded() -> None:
    """The first-run checklist's "Pick a repo" step: done on the first session
    create (idempotent, best-effort). ``general.onboarded`` is derived from it
    by the settings layer — nothing writes that flag directly any more."""
    try:
        _setup_steps.mark("repo")
    except Exception:  # noqa: BLE001 — never block session creation on this
        pass


# --- First-run checklist (core/setup_steps.py) -------------------------------
def _doctor_payload_cached(refresh: bool = False) -> Optional[dict]:
    """The doctor addon's cached ``/api/doctor`` body (its 30 s cache; a
    ``refresh`` re-probes), or a direct probe when the addon isn't up."""
    try:
        for addon in ADDONS:
            if getattr(addon, "id", "") == "doctor":
                return addon._payload(refresh=refresh)
    except Exception:  # noqa: BLE001 — fall through to a direct probe
        pass
    try:
        from backend import doctor as _doctor

        return _doctor.to_payload(_doctor.run_checks())
    except Exception:  # noqa: BLE001 — the checklist works without a doctor
        return None


@app.get("/api/setup")
def get_setup(refresh: bool = False) -> JSONResponse:
    """The first-run checklist and everything the UI draws it from:
    ``{steps: [{id, title, required, group, done, at, skipped, status}], summary:
    {done, total, required_done, complete, next}, doctor: {ok, checks,
    install} | null, tailscale: {status, detail, fix, docs} | null, logins:
    [{name, installed, logged_in, login_cmd, default}], agents: [{name, label,
    installed, installable}] (step ①'s picker), default_provider, report}``. ``report`` is the first-run text ``mindflock serve`` printed at
    boot (``""`` on a later boot). The doctor result is the cached one;
    ``?refresh=1`` re-probes (after an install or a sign-in). sync def: the
    probe shells out, so FastAPI runs it off the event loop."""
    return JSONResponse(_setup_steps.status(_doctor_payload_cached(refresh=refresh)))


@app.post("/api/setup/agent")
async def post_setup_agent(request: Request) -> JSONResponse:
    """Step ①'s agent picker: ``{"provider": "copilot"}`` makes that agent the
    default — installed or not, as long as MindFlock can install it (Settings
    → Agents takes only an installed one). Answers the fresh ``GET /api/setup``
    body (step ① then names the new agent). 400 for an agent setup can't
    offer; owner only (``auth.may_configure``, 403)."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    name = str((body or {}).get("provider") or "") if isinstance(body, dict) else ""
    err = await asyncio.to_thread(_setup_steps.choose_agent, name)
    if err:
        return JSONResponse({"error": err}, status_code=400)
    payload = await asyncio.to_thread(_doctor_payload_cached, True)
    return JSONResponse(await asyncio.to_thread(_setup_steps.status, payload))


@app.post("/api/setup/first-run")
async def post_setup_first_run(request: Request) -> JSONResponse:
    """The first-run card's place (``setup_steps.set_first_run``): ``{"step":
    2}`` as it moves, ``{"done": true}`` from Start, ``{"skipped": true}``
    from Skip setup and Esc. Answers ``{first_run: {step, done, skipped}}``;
    owner only (``auth.may_configure``, 403)."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    body = body if isinstance(body, dict) else {}
    fr = await asyncio.to_thread(
        _setup_steps.set_first_run,
        body.get("step"),
        done=bool(body.get("done")),
        skipped=bool(body.get("skipped")),
    )
    return JSONResponse({"first_run": fr})


@app.post("/api/setup/{step}/skip")
async def post_setup_skip(step: str, request: Request) -> JSONResponse:
    """Skip an OPTIONAL step (``github`` / ``tracker`` / ``phone``): ``{steps, summary}``
    after. 400 for a required or unknown step; owner only
    (``auth.may_configure``, 403)."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if step not in _setup_steps.OPTIONAL:
        return JSONResponse(
            {
                "error": "only an optional step can be skipped: %s"
                % ", ".join(_setup_steps.OPTIONAL)
            },
            status_code=400,
        )
    _setup_steps.skip(step)
    rows = _setup_steps.checklist()
    return JSONResponse({"steps": rows, "summary": _setup_steps.summary(rows)})


@app.post("/api/setup/{step}/unskip")
async def post_setup_unskip(step: str, request: Request) -> JSONResponse:
    """Undo a skip (the step shows as to-do again). Same rules as skip."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if step not in _setup_steps.OPTIONAL:
        return JSONResponse({"error": "not an optional step"}, status_code=400)
    _setup_steps.unskip(step)
    rows = _setup_steps.checklist()
    return JSONResponse({"steps": rows, "summary": _setup_steps.summary(rows)})


async def _paste_for_device(
    request: Request, title: str, data: bytes, orig: str, ext: str
) -> JSONResponse:
    """``/api/paste-image`` for ``<device>::<title>``: only the owner's own
    page (never a guest, a relayed request or an agent), only to one of
    their linked computers that answers."""
    device = title.partition(_remote.NS)[0]
    if not _paste_paths.from_person(request) or not await _remote.may_lend_credential(
        request.scope
    ):
        return JSONResponse(
            {
                "error": "a picture for a session on another computer is sent only "
                "from your own MindFlock window"
            },
            status_code=403,
        )
    dev = _remote._device_by_name(device)
    if dev is None or not _remote.is_connected(dev) or not _remote.is_linked(dev):
        return JSONResponse(
            {"error": "Nothing was sent: computer '%s' is not connected" % device},
            status_code=502,
        )
    stamp = _datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    name = orig or ("paste-%s%s" % (stamp, ext))
    try:
        out = await _paste_paths.send_upload(
            request.scope, dev, data, name, request.query_params.get("name") or ""
        )
    except _paste_paths.Failed as perr:
        return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
    return JSONResponse(_paste_paths.flag({"path": out.text}, out))


@app.post("/api/paste-image")
async def paste_image(request: Request) -> JSONResponse:
    """Save a file pasted or dropped in the browser so the session's CLI can read it.

    The agent CLIs run on this machine and cannot see the *browser's*
    clipboard or filesystem, so ctrl+V / drag-drop of an image or file in a
    terminal pane uploads the bytes here; the UI then pastes the returned
    absolute path into the PTY. ``?session=<title>`` drops the file inside
    that session's workspace (git-excluded via ``.mindflock_pastes/``) so the
    agent needs no out-of-tree read; otherwise it lands under
    ``~/.mindflock/pastes``. ``?name=<filename>`` (dropped files) keeps a
    sanitized copy of the original name so the agent sees "report.pdf", not
    an anonymous blob.
    """
    data = await request.body()
    if not data:
        return JSONResponse({"error": "empty body"}, status_code=400)
    # For a session on another computer Shared files' own limit applies
    # (_paste_for_device), said with the size.
    if len(data) > 20 * 1024 * 1024 and not _remote.is_remote_title(
        request.query_params.get("session") or ""
    ):
        return JSONResponse({"error": "file too large (max 20MB)"}, status_code=413)
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    ext = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
    }.get(ctype, ".png" if ctype.startswith("image/") else ".bin")
    orig = _safe_upload_name(request.query_params.get("name") or "")
    title = request.query_params.get("session") or ""
    # A guest link pastes into the panes it was given and nowhere else. This
    # is a GLOBAL guest POST (guests.GLOBAL_POST_OK), so the gate never sees
    # ``?session=``: without this a guest could write a file into any
    # session's worktree — or, with no session, into the owner's config dir —
    # and read that folder's path in the answer.
    guest = _guests.scope_guest(request)
    if guest is not None and title not in _guests.reach(guest):
        return JSONResponse({"error": "not part of your invite"}, status_code=403)
    if title and _remote.is_remote_title(title):
        # For a session on another computer (core.paste_paths): saved HERE
        # its path would name nothing there. It goes in Shared files and is
        # carried there; the answer is its path THERE.
        return await _paste_for_device(request, title, data, orig, ext)
    inst = ENGINE.instances.get(title) if title else None

    def _store() -> str:
        # Blocking work (git shell-out, up-to-20MB write, retention scan) —
        # runs in a thread so the event loop stays responsive.
        stamp = _datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        # Keep the original (sanitized) name visible so the agent knows what it
        # got; the paste-<stamp>-<hex> prefix keeps retention pruning working.
        tail = "-" + orig if orig else ext
        fname = "paste-%s-%s%s" % (stamp, os.urandom(3).hex(), tail)
        if inst is not None:
            try:
                folder = inst.GetWorktreePath() if inst.Started() else (inst.Path or "")
            except Exception:  # noqa: BLE001
                folder = inst.Path or ""
            if folder and os.path.isdir(folder):
                _exclude_artifacts(folder)  # keep pastes out of the agent's commits
                # Through O_NOFOLLOW dir fds: the workspace's agent (a shared
                # folder's is untrusted) may have made the paste dir a symlink.
                return _write_workspace_paste(folder, fname, data)
        from backend.config.config import GetConfigDir

        base = os.path.join(GetConfigDir(), "pastes")
        os.makedirs(base, exist_ok=True)
        path = os.path.join(base, fname)
        with open(path, "wb") as f:
            f.write(data)
        # Retention: keep only the newest _PASTE_KEEP pastes in this directory.
        _prune_pastes(base)
        return path

    try:
        path = await asyncio.to_thread(_store)
    except OSError as err:
        return JSONResponse(
            {"error": "could not store the paste: %s" % (err.strerror or err)},
            status_code=409,
        )
    return JSONResponse({"path": path})


@app.post("/api/mkdir")
def mkdir(payload: dict) -> JSONResponse:
    """Create a new folder ``name`` under ``path`` and return its absolute path.

    ``name`` is a single path segment (no separators / ``..``) so the new folder
    always lands directly under the browsed directory.
    """
    payload = payload or {}
    parent = str(payload.get("path", "") or "").strip()
    name = str(payload.get("name", "") or "").strip()
    if not parent:
        return JSONResponse({"error": "a parent folder is required"}, status_code=400)
    if not name:
        return JSONResponse({"error": "a folder name is required"}, status_code=400)
    if "/" in name or "\\" in name or name in (".", ".."):
        return JSONResponse(
            {"error": "folder name must not contain a path"}, status_code=400
        )
    parent_abs = os.path.realpath(os.path.expanduser(parent))
    if not os.path.isdir(parent_abs):
        return JSONResponse(
            {"error": "not a directory: %s" % parent_abs}, status_code=400
        )
    target = os.path.join(parent_abs, name)
    if os.path.exists(target):
        return JSONResponse({"error": "already exists: %s" % target}, status_code=400)
    try:
        os.mkdir(target)
    except OSError as err:
        return JSONResponse(
            {"error": "could not create folder: %s" % err}, status_code=400
        )
    return JSONResponse({"path": target})


@app.get("/api/browse")
def browse(path: str = "", hidden: bool = False) -> JSONResponse:
    """List immediate subdirectories of ``path`` (default: home) for the picker.

    Each entry flags whether it is itself a git repo: one stat for a ``.git``
    entry (a folder holding one), never a git process per row — inside a repo
    ``git rev-parse`` answered true for every subfolder, and this runs on every
    move and every Tab completion. ``is_git`` for ``path`` itself is the real
    git answer. Dotfolders are hidden unless ``hidden=1`` (Tab completion of a
    name that starts with a dot).
    """
    raw = path.strip() if path else ""
    base = os.path.realpath(os.path.expanduser(raw)) if raw else os.path.expanduser("~")
    base = os.path.realpath(base)
    if not os.path.isdir(base):
        return JSONResponse({"error": "not a directory: %s" % base}, status_code=400)
    entries = []
    try:
        for name in sorted(os.listdir(base), key=str.lower):
            if name.startswith(".") and not hidden:
                continue
            full = os.path.join(base, name)
            if not os.path.isdir(full):
                continue
            entries.append({"name": name, "path": full, "is_git": _has_git_dir(full)})
    except PermissionError:
        return JSONResponse({"error": "permission denied: %s" % base}, status_code=400)
    parent = os.path.dirname(base)
    return JSONResponse(
        {
            "path": base,
            "parent": parent if parent and parent != base else None,
            "is_git": _is_git_repo(base),
            "entries": entries,
        }
    )


def _recent_repo_paths() -> list:
    """Folders recent work happened in, newest first.

    Most-recent first: the folder the last session (or wizard run) used
    (``settings.general.last_repo_path``), then live sessions newest-touched
    first, then the closed-session undo store — which is already newest-first.
    Every tier is best-effort, so a broken one costs its own suggestions and not
    the whole list.

    Module-level rather than the closure it used to be inside
    :func:`repo_suggestions`, because ``POST /api/session-plan`` has to offer a
    model the *same* folders the dialog's own suggestion chips show. A second
    copy of this ladder is a second ladder that drifts, and it would drift
    silently: the plan route's note tells the user the folder was picked from a
    list, and only this function decides what is on it.

    Blocking (a settings read plus a state-store read), so call it off the loop.
    """

    def _touched_at(inst) -> float:
        """Sort key for live sessions: last-touched epoch, 0 when unknown."""
        try:
            return inst.UpdatedAt.timestamp()
        except Exception:  # noqa: BLE001 — an unset/odd timestamp just sorts last
            return 0.0

    recent: list = []
    try:
        from backend.config import settings as _settings

        recent.append(_settings.load_settings().general.last_repo_path)
    except Exception:  # noqa: BLE001 — no settings store yet is not an error
        pass
    try:
        for inst in sorted(
            list(ENGINE.instances.values()), key=_touched_at, reverse=True
        ):
            recent.append(getattr(inst, "Path", "") or "")
    except Exception:  # noqa: BLE001 — a registry mutating mid-read just skips it
        pass
    try:
        for closed in _load_recently_closed():
            if not isinstance(closed, dict):
                continue
            # The session's repo lives in the serialized instance data; the
            # top-level "folder" is its worktree, which is only the same
            # directory for an in-place session — hence the fallback order.
            data = closed.get("data")
            path = (data or {}).get("path") if isinstance(data, dict) else ""
            recent.append(str(path or closed.get("folder") or ""))
    except Exception:  # noqa: BLE001 — an unreadable history simply adds nothing
        pass
    # A General session's folder (~/.mindflock/general/<session>) is no
    # project: never a Recent folder, a suggestion chip or a guess.
    try:
        from backend.session import general as _general

        recent = [p for p in recent if not _general.IsGeneralFolder(p)]
    except Exception:  # noqa: BLE001
        pass
    return recent


@app.get("/api/repos/suggest")
async def repo_suggestions() -> JSONResponse:
    """Folders the New Session dialog can offer instead of a bare folder tree.

    The dialog used to open on HOME and leave a first-time user to Browse down
    to their own project, so this answers "which repo did you mean?" up front:
    the repos recent sessions ran in, the repo the server was launched from, then
    a shallow sweep of the usual code directories (see
    :mod:`backend.web.core.repo_picker`). ``home`` rides along because the picker
    renders paths relative to it and falls back to it when nothing is suggested.
    """

    def _gather() -> list:
        # Blocking work (a readdir per scan root plus a git probe per surviving
        # candidate, on top of the recency read) — threaded like paste_image's
        # _store so a cold disk or a stalled network mount can't hold up every
        # other request.
        return suggest_repos(recent_paths=_recent_repo_paths(), cwd=os.getcwd())

    return JSONResponse(
        {
            "suggestions": await asyncio.to_thread(_gather),
            "home": os.path.expanduser("~"),
        }
    )


@app.get("/api/often-used")
async def often_used(request: Request) -> JSONResponse:
    """The projects the person uses often, best first (Recently closed's
    "Often used" row): :mod:`backend.web.core.often_used` scores them by how
    often and how lately sessions were started and worked in there, fading
    with age, and leaves out an agent's workers, worktrees (counted for their
    main checkout), General and MindFlock's own folders, and any folder not
    there now. Kept :data:`often_used.CACHE_S` seconds; read off the loop, and
    a folder on a drive that does not answer is left out after a short
    deadline. The owner's only: a guest link is refused by the gate as for
    ``/api/repos/suggest``, and gets nothing here if it ever got this far."""
    from backend.web.core import guests as _guests
    from backend.web.core import often_used as _often

    if _guests.scope_guest(request) is not None:
        return JSONResponse({"projects": []})
    rows = await asyncio.to_thread(_often.cached)
    return JSONResponse({"projects": rows})


@app.get("/api/repos/search")
async def repo_search(q: str = "", limit: int = 20) -> JSONResponse:
    """Find a folder by NAME, for the picker's third way into the folder field.

    :func:`repo_suggestions` guesses (depth-1, so it cannot see a repo nested
    under ``~/code/acme/services``), :func:`repo_check` reports on a path already
    typed in full, and Browse walks a tree one click at a time. None of those is
    "I know it's called ``api``, find it", which is what this answers — a bounded
    depth-3 walk of the usual code directories (see
    :func:`backend.web.core.repo_picker.search_repos`, which owns every budget
    and ranking decision).

    A query under two characters is not an error, just an empty ``matches``: the
    dialog calls this while the user types, the same way it calls
    ``/api/repos/check``, and a 4xx per keystroke lights the field up red at
    someone who is mid-word. ``truncated`` says the walk hit its cap, its 1.5s
    deadline, or ``limit`` — so the UI can offer "narrow the search / use
    Browse…" rather than implying the folder is not there. ``home`` rides along
    for the same reason ``/api/repos/suggest`` returns it: the picker renders
    paths relative to it. Threaded because the walk is thousands of stats plus a
    git probe per surviving match, and a cold mount must not stall the loop.
    """
    home = os.path.expanduser("~")
    # Clamp rather than reject: this is a convenience list, and the only harm a
    # silly limit does is to the scan budget, which the caller does not pay for.
    capped = max(1, min(int(limit or 0), 50))
    result = await asyncio.to_thread(search_repos, q, home, capped)
    return JSONResponse({**result, "home": home})


@app.get("/api/repos/check")
async def repo_check(path: str = "") -> JSONResponse:
    """Report what the folder the user typed into the picker actually is.

    Called on every keystroke, so a folder that does not exist yet answers 200
    with ``exists: false`` — a 4xx per character would light the dialog up red
    while someone is still typing ``/home/me/co``, and the folder may well be one
    MindFlock is about to create. A blank path is the one real error: there is
    nothing to answer about. Threaded for the same reason as
    :func:`repo_suggestions` — the git probes are subprocesses.
    """
    if not (path or "").strip():
        return JSONResponse({"error": "a path is required"}, status_code=400)
    return JSONResponse(await asyncio.to_thread(check_repo, path))


@app.get("/api/repos/find")
async def repo_find(url: str = "") -> JSONResponse:
    """The local checkouts of the repository ``url`` names → ``{"url",
    "matches": [{"path", "name", "remote"}]}`` (best first; ``[]`` when this
    device has none). What a session sent here from another of your devices
    is started in (:mod:`backend.web.core.send_session`). Local git config
    only, no network; threaded like :func:`repo_suggestions`."""
    if not (url or "").strip():
        return JSONResponse({"error": "a url is required"}, status_code=400)

    def _find() -> dict:
        return find_repos_by_url(
            url,
            recent_paths=_recent_repo_paths(),
            cwd=os.getcwd(),
            extra_paths=_repo_url_workdirs(url),
        )

    return JSONResponse(await asyncio.to_thread(_find))


@app.get("/api/repos/branches")
async def repo_branches(path: str = "") -> JSONResponse:
    """The New-session dialog's Base branch menu for the folder in its Folder
    field: local branches (the checked-out one first) then remote-tracking
    refs, capped at 200 and memoised 10 s per folder. A folder that is not a
    git repo answers ``is_git: false`` with an empty list, never a 4xx — the
    picker simply has nothing to offer. See :mod:`backend.web.core.repo_branches`.
    """
    if not (path or "").strip():
        return JSONResponse({"error": "a path is required"}, status_code=400)
    # A paired device reaches this through the forward list: git runs only in
    # a folder this server already works in (home tree, recent repos, live
    # sessions, the workspaces dir), never in an arbitrary path a caller names.
    if not _branches_path_allowed(path):
        return JSONResponse(
            {
                "path": path,
                "is_git": False,
                "current": "",
                "default": "",
                "branches": [],
            }
        )
    return JSONResponse(await asyncio.to_thread(_list_branches, path))


@app.get("/api/repos/project")
async def repo_project(path: str = "") -> JSONResponse:
    """What a project's page set for the repo in the folder ``path`` (the New
    dialog's Folder field): ``{"repo": "owner/name" | "<checkout>" | "", "route":
    "<route id>" | "", "gap": {...} | null}`` — ``route`` is the page's Default
    route, ``""`` for your default; ``gap`` is ``core.remote_gap``'s (no remote:
    a route that pushes stops at commit). Same folders as ``/api/repos/branches`` (a forwarded caller never
    makes git run in an arbitrary folder); anything else answers blanks."""
    blank = {"repo": "", "route": ""}
    if not (path or "").strip() or not _branches_path_allowed(path):
        return JSONResponse(blank)

    def _find() -> dict:
        from backend import repo_base
        from backend.config import settings as _settings

        from backend.web.core import remote_gap as _gap

        # A repo with no forge remote is keyed by its main checkout's path,
        # as /api/repos/bases (the projects list) names it.
        full = os.path.realpath(os.path.expanduser(path))
        key = repo_base.project_key(full)
        # ``gap``: it has no remote, so a route that pushes stops at commit
        # (New's route line says so before Start, judge 7 daily 2).
        return {
            "repo": key,
            "route": _settings.repo_route_for(key) if key else "",
            "gap": _gap.of_path(full) if key else None,
        }

    return JSONResponse(await asyncio.to_thread(_find))


@app.get("/api/repos/bases")
async def repo_bases() -> JSONResponse:
    """Settings → Workspace → Per-repo branches: per known repository, the
    base branch and PR base MindFlock will use and why (``"main · the
    repository's default"``), from :mod:`backend.repo_base`. Read-only;
    threaded (git, at most one cached ``ls-remote`` per remote). See
    :mod:`backend.web.core.repo_bases`."""
    from backend.web.core import repo_bases as _repo_bases

    try:
        return JSONResponse(await asyncio.to_thread(_repo_bases.list_bases, ENGINE))
    except Exception:  # noqa: BLE001 — a hint list, never a 500
        return JSONResponse({"repos": []})


def _branches_path_allowed(path: str) -> bool:
    full = os.path.realpath(os.path.expanduser(str(path or "")))
    roots = [os.path.realpath(os.path.expanduser("~"))]
    try:
        roots.extend(os.path.realpath(p) for p in _recent_repo_paths() if p)
    except Exception:  # noqa: BLE001
        pass
    try:
        with ENGINE.lock:
            roots.extend(
                os.path.realpath(getattr(i, "Path", "") or "")
                for i in ENGINE.instances.values()
                if getattr(i, "Path", "")
            )
    except Exception:  # noqa: BLE001
        pass
    for root in roots:
        if root and (full == root or full.startswith(root.rstrip(os.sep) + os.sep)):
            return True
    return False


@app.post("/api/session-plan")
async def session_plan(payload: dict) -> JSONResponse:
    """Fill in the New Session form from one sentence. Creates nothing.

    The model's whole job is to fill the form the user is already looking at: it
    picks a folder BY NUMBER from a menu this route built by walking the
    filesystem, writes a name and a first prompt, and says worktree or not. It
    never writes a path, and this route would not accept one if it did — a bare
    name reaching ``POST /api/instances`` is realpath'd against the SERVER's cwd
    and then ``makedirs``'d (``plain_repo.py:41,70``), and the only guard against
    that lives in TypeScript (``isNameQuery``, which exists because typing ``api``
    once created a ``MindFlock/api`` directory). Answering with a path we chose
    from a list we built ourselves means that guard can never even fire.

    502 with a sentence when there is no model to ask, or when the answer can't
    be read: the form is still there, still empty, still usable, and the person
    has lost one keystroke. That is the no-model fallback this whole layer
    contracts for — here it is literally the surface the box sits on.

    The folder menu comes from :func:`_recent_repo_paths` so the model chooses
    from the same rows the dialog's own suggestion chips show; the note the
    answer carries is composed in :mod:`backend.web.core.session_plan` from
    resolved facts, never by the model, because a model-written note is a
    sentence that can disagree with the form printed under it.
    """
    raw = str((payload or {}).get("text") or "")
    # Contract tokens go BY LINE, not by substring: substring-stripping silently
    # corrupts ordinary prose ("the code that handles <commit> hooks"), and a
    # sentence that is nothing but a format instruction has to be refused out
    # loud rather than sent on as an empty request.
    text = _session_plan.strip_contract_lines(raw).strip()[: _session_plan.MAX_SENTENCE]
    if not raw.strip():
        return JSONResponse({"error": "say what you want to work on"}, status_code=400)
    if not text:
        return JSONResponse(
            {
                "error": "that reads like an answer format rather than a request — "
                "say what you want to work on"
            },
            status_code=400,
        )
    home = os.path.expanduser("~")

    def _work() -> dict:
        return _session_plan.plan(
            text,
            # The flock's own default CLI, read fresh per request rather than
            # captured once: this is the only program the plan has to go on (no
            # session exists yet to inherit one from), and it goes into
            # pick_argv's FIRST slot. Passing "" there would be a silent no-op —
            # providers.resolve("") always answers claude — which is how a
            # codex-only machine would get "claude is not installed" forever,
            # naming a CLI its owner never chose.
            program=ENGINE.default_program(),
            recent_paths=_recent_repo_paths(),
            cwd=os.getcwd(),
            home=home,
            git_ok=git_available(),
        )

    try:
        # Threaded for both halves: the candidate menu walks the filesystem (up
        # to three search_repos calls, each capped at 1.5s) and the one-shot
        # blocks for the whole model turn — the same posture the ✨ commit-message
        # route uses. A client that aborts just stops waiting; the subprocess
        # stays bounded by session_plan.TIMEOUT_PLAN either way.
        return JSONResponse(await asyncio.to_thread(_work))
    except _session_plan.SessionPlanError as err:
        return JSONResponse({"error": str(err)}, status_code=502)
    except Exception as err:  # noqa: BLE001 — never a 500 for a convenience
        return JSONResponse({"error": str(err)}, status_code=502)


# There is deliberately no endpoint for the frontend to set general.onboarded
# or to mark a checklist step DONE: every step is marked by the backend hook
# that observes the thing itself (the doctor, the first session create, the
# first ticket source, a phone QR fetch — see core/setup_steps.py). The one
# write the UI may ask for is a SKIP of an optional step (POST /api/setup/
# <step>/skip, below) — the web UI's "Set up now" buttons used to mark
# onboarded for anyone who merely clicked past the welcome tour.


def _profile_id_error(profile_id: str) -> str:
    """Validate a session's auth-profile pin: ``""`` (inherit) and
    ``"default"`` (explicitly none) are always fine; anything else must name a
    configured profile. Returns an error message, or ``""`` when valid."""
    from backend.providers import auth_profiles

    if not profile_id or profile_id == auth_profiles.AMBIENT_ID:
        return ""
    if auth_profiles.get_profile(profile_id) is None:
        return (
            "unknown account '%s' — configure it under Settings → Accounts first"
            % profile_id
        )
    return ""


def _rewrite_launcher_for_profile(inst, wt: str) -> bool:
    """Rewrite a provisioned session's launcher so a profile swap also updates
    the profile's baked-in launch FLAGS (e.g. an OpenRouter model pin). See
    :func:`_rewrite_provisioned_launcher`."""
    return _rewrite_provisioned_launcher(inst, wt)


def _rewrite_provisioned_launcher(inst, wt: str, title: str = "") -> bool:
    """Rewrite a provisioned session's launcher from the session's current
    state: the MindFlock MCP attach args (for ``title``, default
    ``inst.Title``), the auth profile's flags, then the session's own launch
    args — the order the engine's first write uses. A profile swap needs it for
    the profile flags; a relaunch needs it when the baked MCP attach went stale
    (a reopen under a de-duplicated title, the attach toggle turned off).

    Only when the worktree carries its own ``_provision_settings`` — the exact
    ``skip_permissions``/cache-env the original write used. Restored sessions
    re-attach them too (``_worktree_from_data`` → ``settings_for_workspace``),
    so the no-settings path is rare: the provisioning config genuinely gone.
    Without them those values are NOT guessable (the configured-repo flavor
    resolves the flag from user settings, the local flavor pins it True), and
    a rewrite that guesses could silently hand a session
    ``--dangerously-skip-permissions`` its owner turned off. No settings, no
    rewrite: the env half of the swap still lands via the relaunch exports,
    only flag-level model routing stays stale. Returns whether the launcher
    was rewritten. Best-effort: any failure is swallowed — flags are
    secondary to env.
    """
    if not getattr(inst, "Provisioned", False):
        return False
    if not (
        provisioning.launch_home(wt) or os.path.isfile(provisioning.launcher_path(wt))
    ):
        return False
    scs = getattr(getattr(inst, "_git_worktree", None), "_provision_settings", None)
    if scs is None:
        return False
    try:
        from backend import workspace_setup as _ws

        prompt_path = provisioning.prompt_path(wt)
        prompt = ""
        if os.path.isfile(prompt_path):
            with open(prompt_path, encoding="utf-8") as f:
                prompt = f.read()
        _, prof_args = providers.launch_script.profile_overlay(
            inst.Program or "",
            getattr(inst, "ProfileId", "") or "",
            getattr(inst, "ProfileModel", "") or "",
        )
        name_title = title or getattr(inst, "Title", "") or ""
        # Without these the rewritten launcher silently dropped the MCP for the
        # rest of the session's life (report_result gone, the parent's wait
        # only ever seeing idle). () when off / unsupported / no title.
        mcp_args = (
            providers.mcp_attach.attach_args(
                providers.resolve(inst.Program or ""),
                title=name_title,
                tmux_name=tmux.to_mindflock_tmux_name(name_title),
                workdir=wt,
            )
            if name_title
            else ()
        )
        provisioning.write_launcher(
            wt,
            prompt,
            program=inst.Program or "claude",
            skip_permissions=scs.skip_permissions,
            cache_env=_ws.merged_cache_env(scs.caches),
            launch_args=tuple(mcp_args)
            + tuple(prof_args)
            + tuple(getattr(inst, "LaunchArgs", ()) or ()),
        )
        return True
    except Exception:  # noqa: BLE001 — flags are secondary to env
        return False


def _session_overlay_env(inst) -> dict:
    """The env a session's tmux needs in order to come back up as ITSELF.

    ``ExtraEnv`` is deliberately not persisted — it is re-derived from settings
    on every start — so any path that hands tmux a *fresh* env dict has to
    rebuild these or the session quietly returns on the CLI's ambient login
    (auth profile) and its hosted API (local models). Local wins on a key
    collision, exactly as it does at launch.
    """
    env: dict = {}
    program = getattr(inst, "Program", "") or ""
    try:
        prof_env, _ = providers.launch_script.profile_overlay(
            program,
            getattr(inst, "ProfileId", "") or "",
            getattr(inst, "ProfileModel", "") or "",
        )
        env.update(prof_env)
    except Exception:  # noqa: BLE001 — never block a resume over settings
        pass
    try:
        local_env, _ = providers.launch_script.local_overlay(program)
        env.update(local_env)
    except Exception:  # noqa: BLE001
        pass
    return env


def _profile_model_error(model: str) -> str:
    """Validate a per-session model override. Model ids are free-form (each
    gateway names its own), so only shell-hostile shapes are rejected — the
    value ends up in an env var / launch flag."""
    if not model:
        return ""
    if len(model) > 200 or "\n" in model or "\x00" in model:
        return "profile_model must be a single line under 200 chars"
    return ""


def _repo_url_workdirs(repo_url: str) -> list:
    """Local checkouts that share ``repo_url``'s repo identity, for decorating
    a provisioned start's prompt BEFORE its worktree exists — the shared
    :func:`provisioning.launch_workdirs`, which the ingestion pipeline's
    SessionRunner uses too, so a ticket gets the same decoration whichever
    path launches it. Never raises."""
    return provisioning.launch_workdirs(repo_url)


def _red_zone_prompt(
    prompt: str, program: str, workdirs, plan_first: Optional[bool]
) -> str:
    """``red_zones.decorate_prompt`` against the first existing dir in
    ``workdirs`` (``""`` when none — plan-first can still apply, zones can't).
    ``plan_first=None`` lets the repo's Plan-first flag decide (intake
    starts); True/False is the New Session checkbox. ``hard_guard`` is the
    provider's: a detect-only CLI is told its zones are flagged, not blocked.

    Plan-first applies only to a provider with ``plan_supported()``: the
    instruction ends "then wait for my go-ahead", and the Go button that
    gives it lives in the Map's Plan section, which exists for those CLIs
    only — any other agent would sit waiting for a button nobody can press.
    Idempotent and best-effort — decoration never fails a start. Blocking."""
    if not prompt:
        return prompt
    try:
        wd = next((d for d in workdirs or () if d and os.path.isdir(d)), "")
        prov = providers.resolve(program)
        hard = bool(prov.red_zone_guard())
        if not _provider_plans(prov):
            plan_first = False
        return _red_zones.decorate_prompt(
            prompt, wd, hard_guard=hard, plan_first=plan_first
        )
    except Exception:  # noqa: BLE001
        return prompt


def _provider_plans(prov) -> bool:
    """``prov.plan_supported()``, False on any doubt."""
    try:
        return bool(prov.plan_supported())
    except Exception:  # noqa: BLE001
        return False


async def _once_per_request(
    scope: str, payload: Optional[dict], run, request: Optional[Request] = None
) -> JSONResponse:
    """Run ``run()`` (→ a JSONResponse) at most once per ``request_id``.

    A body with ``request_id`` (any printable string ≤ 128 chars, chosen by
    the caller) claims it in ``scope`` (core.spawn_intent receipts): the
    first request runs and a success is kept for 24 h; a repeat gets the
    same status and body back with ``"replayed": true`` and changes nothing;
    a repeat while the first still runs is 409 ``{"in_progress": true}``. A
    failure is not kept, so fixing and retrying runs again. Without
    ``request_id``: exactly as before."""
    if (
        scope == "spawn"
        and request is not None
        and isinstance(payload, dict)
        and not payload.get("spawned")
        and isinstance(payload.get("prompt"), str)
    ):
        # A New window's first words with a path (core.paste_paths): another
        # computer's shared file is brought here first (in place: ``run``
        # reads this payload). A failed fetch starts nothing.
        try:
            payload["prompt"], _pasted = await _paste_here(
                request, None, payload["prompt"]
            )
        except _paste_paths.Failed as perr:
            return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
        # Its shared-file codes: an item on another of your computers is
        # fetched now (session_create expands them as it starts).
        await _hub_prefetch(request, None, payload["prompt"])
    rid = (payload or {}).pop("request_id", None) if isinstance(payload, dict) else None
    if rid is None:
        return await run()
    if not _spawn_intent.valid_request_id(rid):
        return JSONResponse(
            {
                "error": "request_id must be a printable string of at most 128 characters"
            },
            status_code=400,
        )
    # A placed create's receipt is kept on disk with who sent it
    # (core.spawn_intent, docs/placement.md "Never twice, never lost").
    who = _remote_origin.link_of(request) if request is not None else None
    got = _spawn_intent.receipt_begin(
        scope,
        rid,
        meta={"title": (payload or {}).get("title"), **(who or {})},
    )
    if got is not None and got[0] == "done":
        body = dict(got[2]) if isinstance(got[2], dict) else {"result": got[2]}
        body["replayed"] = True
        body["request_id"] = rid
        return JSONResponse(body, status_code=got[1])
    if got is not None and got[0] == "cancelled":
        return JSONResponse(
            {
                "error": "request %s was cancelled by the device that sent it — "
                "nothing is started" % rid,
                "cancelled": True,
                "request_id": rid,
            },
            status_code=409,
        )
    if got is not None:
        return JSONResponse(
            {
                "error": "request %s is still being handled — ask again in a moment"
                % rid,
                "in_progress": True,
                "request_id": rid,
            },
            status_code=409,
        )
    try:
        resp = await run()
    except BaseException:
        _spawn_intent.receipt_drop(scope, rid)
        raise
    try:
        body = json.loads(bytes(resp.body).decode("utf-8"))
    except Exception:  # noqa: BLE001 — an answer we can't keep: don't
        _spawn_intent.receipt_drop(scope, rid)
        return resp
    _spawn_intent.receipt_finish(scope, rid, resp.status_code, body)
    return resp


@app.post("/api/receipts/claim")
async def claim_receipt(payload: dict) -> JSONResponse:
    """A multi-step tool (the MCP's ``ship_session``) claims its
    ``request_id`` before it starts: ``{"scope": "ship:<title>",
    "request_id"}`` → ``{"state": "new"}`` (run it, then ``/finish``),
    ``{"state": "done", "body"}`` (it already ran: that was the answer) or
    ``{"state": "running"}``. Only ``ship:`` scopes: spawn and send keep
    their own receipts on their routes."""
    scope = str((payload or {}).get("scope") or "")
    rid = (payload or {}).get("request_id")
    if not scope.startswith("ship:") or not _spawn_intent.valid_request_id(rid):
        return JSONResponse(
            {"error": "scope ship:<title> and a request_id"}, status_code=400
        )
    got = _spawn_intent.receipt_begin(scope, rid)
    if got is None:
        return JSONResponse({"state": "new"})
    if got[0] == "done":
        return JSONResponse({"state": "done", "body": got[2]})
    return JSONResponse({"state": "running"})


@app.post("/api/receipts/finish")
async def finish_receipt(payload: dict) -> JSONResponse:
    """Keep (``{"scope", "request_id", "body"}``) or drop (``"failed":
    true``) a claimed ``ship:`` request's answer."""
    scope = str((payload or {}).get("scope") or "")
    rid = (payload or {}).get("request_id")
    if not scope.startswith("ship:") or not _spawn_intent.valid_request_id(rid):
        return JSONResponse(
            {"error": "scope ship:<title> and a request_id"}, status_code=400
        )
    if (payload or {}).get("failed"):
        _spawn_intent.receipt_drop(scope, rid)
    else:
        _spawn_intent.receipt_finish(scope, rid, 200, (payload or {}).get("body"))
    return JSONResponse({"ok": True})


@app.post("/api/instances")
async def create_instance(payload: dict, request: Request) -> JSONResponse:
    """Create a session and Start it in the background (returns 202 immediately).

    The whole of it lives in :func:`core.session_create.create` (accepted keys,
    the three creation modes, lineage and spawn limits, the claim under the
    registry lock) so a team run creates its sessions through the same code.
    The session records the person the request is for (core.person_sessions).

    Every create asks the launch gate (core.launch_gate) first
    (:func:`core.session_create.create_requested`). An agent-spawned one
    (``spawned: true``) that has to wait is queued and answered 202
    ``{"queued": true, "status": "queued: waiting for memory"}``; the queue
    creates it when memory allows. A person's create while memory is low is
    **409** ``{"memory_confirm": true, ...}`` until it is resent with
    ``start_anyway: true``. A team run's members (``run_member``) are paced by
    the run's own planner.

    ``request_id`` (optional): a retried create with the same id answers the
    first create's response (``replayed: true``) instead of making a second
    session (:func:`_once_per_request`).
    """
    return await _once_per_request(
        "spawn",
        payload,
        lambda: _session_create.create_requested(
            payload,
            person=_auth.request_person(request),
            # Over the device link: who asked (core.remote_origin) — None for
            # this device's own browser/CLI/agents.
            link=_remote_origin.link_of(request),
        ),
        request,
    )


@app.post("/api/instances/batch")
async def create_instances_batch(payload: dict, request: Request) -> JSONResponse:
    """Several sessions at once, one per task, each through the one start
    path (:func:`core.session_create.start_batch`). ``request_id``: pressing
    Start twice answers the first batch again (:func:`_once_per_request`)."""
    return await _once_per_request(
        "spawn-batch",
        payload,
        lambda: _session_create.start_batch(
            payload,
            person=_auth.request_person(request),
            link=_remote_origin.link_of(request),
        ),
    )


@app.get("/api/create_failures")
def list_create_failures(title: str = "") -> JSONResponse:
    """Why recent background creates failed: ``{"failures": {title: {"error",
    "ts"}}}`` for the last ten minutes, or just ``title``'s entry when given
    (``{"failures": {}}`` when there is none). Lets a poller that saw a
    Loading row vanish say WHY instead of "it disappeared"."""
    now = time.time()
    with _CREATE_FAILURES_LOCK:
        items = {
            t: dict(rec)
            for t, rec in _CREATE_FAILURES.items()
            if now - rec.get("ts", 0.0) <= _CREATE_FAILURE_TTL_S
            and (not title or t == title)
        }
    return JSONResponse({"failures": items})


@app.get("/api/aliases")
def get_aliases(request: Request) -> JSONResponse:
    """The synced session display aliases (title -> label). See core.aliases:
    the owner's browsers own renames; this mirror feeds server-originated
    text (ntfy pushes) and is the ONLY source of names for a guest link's
    browser — the owner's renames are what a guest sees, filtered to the
    sessions the link reaches."""
    aliases = _aliases.all_aliases()
    guest = _guests.scope_guest(request)
    if guest is not None:
        aliases = _guests.aliases_for(guest, aliases)
    return JSONResponse({"aliases": aliases})


@app.post("/api/aliases")
def post_aliases(payload: dict) -> JSONResponse:
    """Record renames. Two shapes:

    * ``{"title": ..., "alias": ...}`` — one rename delta (empty or missing
      ``alias`` clears it). The per-rename path: deltas, not whole maps, so
      browsers with different localStorage don't clobber each other.
    * ``{"aliases": {title: label, ...}}`` — the SPA's boot-time seed, folded
      in merge-only (set/overwrite, never delete): it exists for renames made
      before the server mirror did, and must not erase another browser's.
    """
    payload = payload or {}
    if isinstance(payload.get("aliases"), dict):
        seed = {
            t: a
            for t, a in payload["aliases"].items()
            if not _peer_guard.is_peer_session(ENGINE.instances.get(t))
        }
        # A rename IS the title now (core.rename): an alias this browser still
        # keeps becomes the session's real name when it is a free, valid one,
        # and the answer says which moved so the page moves its own state.
        renamed = _rename.migrate_aliases(sys.modules[__name__], seed)
        _aliases.merge({t: a for t, a in seed.items() if t not in renamed})
        return JSONResponse({"aliases": _aliases.all_aliases(), "renamed": renamed})
    title = str(payload.get("title") or "").strip()
    if not title:
        return JSONResponse({"error": "title is required"}, status_code=400)
    peer_err = _peer_guard.title_refusal(title, "renaming")
    if peer_err is not None:
        return peer_err
    alias = str(payload.get("alias") or "").strip()
    taken = _aliases.owner_of(alias, _session_branches(), exclude=title)
    if taken:
        return JSONResponse(
            {
                "error": "another session is already named “%s”" % alias,
                "session": taken,
            },
            status_code=409,
        )
    _aliases.set_alias(title, alias)
    # Every open browser re-reads the map on this — the owner's other devices
    # and a guest's — so the rename shows everywhere at once, not at their
    # next page load.
    _events.BUS.emit("session.renamed", session=title, new=alias, data={"name": alias})
    return JSONResponse({"aliases": _aliases.all_aliases()})


@app.post("/api/instances/{title}/rename")
def rename_instance(title: str, payload: dict) -> JSONResponse:
    """Rename a session: ``{"to": "<new name>"}`` → ``{"title": new, "from":
    old}``. The new name IS the title — every store, the tmux sessions, the
    MCP identity and the row move to it at once (core.rename); the worktree
    folder and branch keep theirs. 400 for a name a title cannot be, 409 when
    another session is called that (``session`` names it) or for a remote or
    shared-folder row, 404 for no such session; the same name is a no-op
    (``unchanged: true``). Emits ``session.renamed {from, to}``."""
    to = str((payload or {}).get("to") or "")
    res = _rename.rename_session(sys.modules[__name__], title, to)
    return JSONResponse(res.body, status_code=res.status)


def _session_branches() -> Dict[str, str]:
    """``title -> branch`` of every live session: what
    :func:`core.aliases.owner_of` needs to know which names are taken."""
    return {
        t: str(getattr(i, "Branch", "") or "")
        for t, i in list(ENGINE.instances.items())
    }


@app.delete("/api/instances/{title}")
async def delete_instance(
    title: str,
    delete_branch: bool = False,
    end_shell: bool = False,
    anyway: bool = False,
) -> JSONResponse:
    """Kill the session and remove it (worktree + branch via ``inst.Kill``).

    One of the four doors through :func:`core.session_end.end_session`
    (``wipe=True``): the session is recorded in Recently closed, its children
    move up to its own parent and are reported, and the per-session state
    (event snapshot, budget, probes, branch baseline, port block, red zones)
    is GC'd. **409** ``{"error": "folder in use", "sessions": [...]}`` — and
    nothing changes — when another live session (a copy made by Duplicate
    session) works in the same folder. → ``{ok, title, wiped, children}``.
    A branch with commits that are nowhere else stays unless
    ``?delete_branch=1`` (core.branch_keep). **409** ``{"error": "shell
    busy", "programs", "detached"}`` — nothing changes — while the Shell tab
    runs programs the person started (session_reap.jobs_of): they are theirs, ended only with
    ``?end_shell=1`` (the dialog's "End them and delete"); what was detached
    (nohup, setsid) is never signalled (core.session_end.ShellBusy).
    **409** ``{"error": "in use", "others": [names]}`` — nothing changes —
    while programs that are not the session's work inside its folder
    (judge 17, Z2): never signalled; ``?anyway=1`` (the card's "Delete
    anyway") moves the folder under them."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst = ENGINE.instances.get(title)
    if inst is None:
        return _session_gone(title)
    how = {"delete_branch": delete_branch, "end_shell": end_shell, "anyway": anyway}
    return await _end_session_response(title, wipe=True, **how)


#: What a person reads when they close/delete a session that is gone already
#: (the web client shows ``detail`` over ``error``). ``error`` keeps the
#: ``instance not found`` text the MCP tools and the CLI match on.
SESSION_GONE_DETAIL = "That session is already gone."


def _session_gone(title: str) -> JSONResponse:
    """The 404 for ending a session that is not there any more."""
    return JSONResponse(
        {"error": "instance not found: %s" % title, "detail": SESSION_GONE_DETAIL},
        status_code=404,
    )


async def _end_session_response(
    title: str,
    *,
    wipe: bool,
    scrub: bool = False,
    delete_branch: bool = False,
    end_shell: bool = False,
    anyway: bool = False,
):
    """Run :func:`core.session_end.end_session` off the event loop and shape
    its answer for the DELETE / /close / /cleanup routes.

    ``wait=False``: the answer is the commit — the session is out of the
    registry and in Recently closed. Stopping tmux and removing the folder
    follow on the teardown pool (:mod:`core.session_teardown`); a teardown
    that fails for good says so with ``session.teardown_failed``."""
    try:
        result = await asyncio.to_thread(
            _session_end.end_session,
            ENGINE,
            title,
            wipe=wipe,
            scrub=scrub,
            wait=False,
            delete_branch=delete_branch,
            pressed=True,
            end_shell=end_shell,
            anyway=anyway,
        )
    except (_session_end.FolderInUse, _session_end.ShellBusy) as err:
        return JSONResponse(err.to_json(), status_code=409)
    except _session_end.SessionNotFound:
        return _session_gone(title)
    return JSONResponse({"ok": True, **result})


#: The summary diff's shape must not depend on the user's gitconfig: per-file
#: paths are parsed out of it (the MCP's get_diff ``files=[...]``), and
#: ``diff.noprefix`` / ``diff.mnemonicPrefix`` / C-quoted non-ASCII paths / an
#: external diff tool / colour each broke that parse.
_DIFF_STABLE_CONFIG = (
    "-c",
    "core.quotePath=false",
    "-c",
    "diff.noprefix=false",
    "-c",
    "diff.mnemonicPrefix=false",
)
_DIFF_STABLE_FLAGS = (
    "--no-ext-diff",
    "--no-color",
    "--src-prefix=a/",
    "--dst-prefix=b/",
)


@app.get("/api/instances/{title}/diff")
async def instance_diff(title: str, base: str = "fork") -> JSONResponse:
    """Diff for the pane's Diff tab.

    ``base=fork`` (default): everything the session has produced vs its fork
    point from the base branch — committed + uncommitted, the same baseline as
    the header's ``diff_stat`` badge, so the tab always matches the number the
    user clicked. ``base=head``: only working-tree changes since the last
    commit. Both count untracked files, via a scratch intent-to-add index
    (``scratch_index_env``), so new files show and the worktree's own index
    is never written.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    mode = "head" if base == "head" else "fork"
    if not inst.Started():
        return JSONResponse(
            {"added": 0, "removed": 0, "content": "", "error": None, "base": mode}
        )

    def _compute() -> dict:
        if mode == "head":
            wt = inst.GetGitWorktree()
            stats = wt.Diff()
            err = getattr(stats, "Error", None)
            return {
                "added": stats.Added,
                "removed": stats.Removed,
                "content": stats.Content,
                "error": str(err) if err else None,
                "base": mode,
            }
        wtp = inst.GetWorktreePath()
        fork = _session_fork_point(inst, wtp)
        with scratch_index_env_or_none(wtp) as env:
            cp = subprocess.run(
                _gitutil.pin_argv(
                    [
                        "git",
                        "-C",
                        wtp,
                        *_DIFF_STABLE_CONFIG,
                        "--no-pager",
                        "diff",
                        *_DIFF_STABLE_FLAGS,
                        fork,
                    ]
                ),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_gitutil.safe_env(env),
                timeout=60,
            )
        if cp.returncode != 0:
            err = cp.stderr.decode("utf-8", "replace").strip() or "git diff failed"
            return {"added": 0, "removed": 0, "content": "", "error": err, "base": mode}
        content = cp.stdout.decode("utf-8", "replace")
        added = removed = 0
        for line in content.split("\n"):
            if line.startswith("+") and not line.startswith("+++"):
                added += 1
            elif line.startswith("-") and not line.startswith("---"):
                removed += 1
        return {
            "added": added,
            "removed": removed,
            "content": content,
            "error": None,
            "base": mode,
        }

    try:
        return JSONResponse(await asyncio.to_thread(_compute))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=400)


@app.get("/api/instances/{title}/diff-stamp")
async def instance_diff_stamp(title: str) -> JSONResponse:
    """``{"stamp"}``: a fingerprint of everything the session's diff depends
    on (HEAD, the fork point, the changed paths with their mtime and size;
    ``snapshot._worktree_fingerprint`` — two quick git reads, no diff), or
    ``null`` when it cannot be told (not started, no folder, too many
    changed paths). An open Diff tab asks every second or so and loads the
    diff again when it moves (frontend ``lib/diffLive.ts``); nothing asks
    while no Diff tab is on screen."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err

    def _compute() -> Optional[str]:
        if not inst.Started():
            return None
        wt = inst.GetWorktreePath()
        if not wt or not os.path.isdir(wt):
            return None
        return _worktree_fingerprint(wt, _session_fork_point(inst, wt))

    try:
        return JSONResponse({"stamp": await asyncio.to_thread(_compute)})
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=400)


@app.get("/api/instances/{title}/file-diff")
async def instance_file_diff(
    title: str, path: str = "", base: str = "fork"
) -> JSONResponse:
    """Whole-file diff for one file: the full file content with added/removed
    lines marked (huge ``--unified`` so every line is shown, not just hunks).

    Same base modes (``fork`` default / ``head``) and scratch-index untracked
    files as the summary diff, so it lines up with the file headers shown
    there. Driven by
    clicking a file in the Diff tab.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    if not inst.Started():
        return JSONResponse({"content": "", "error": None})
    rel = (path or "").strip()
    if not rel:
        return JSONResponse({"error": "path is required"}, status_code=400)

    def _compute() -> dict:
        wt = inst.GetGitWorktree()
        wtp = wt.GetWorktreePath()
        base_ref = "HEAD" if base == "head" else _session_fork_point(inst, wtp)
        with scratch_index_env_or_none(wtp) as env:
            cp = subprocess.run(
                [
                    "git",
                    "-C",
                    wtp,
                    "--no-pager",
                    "diff",
                    "--unified=100000",
                    base_ref,
                    "--",
                    rel,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_gitutil.safe_env(env),
                timeout=60,
            )
        if cp.returncode != 0:
            return {
                "content": "",
                "error": cp.stderr.decode("utf-8", "replace").strip()
                or "git diff failed",
            }
        return {"content": cp.stdout.decode("utf-8", "replace"), "error": None}

    try:
        return JSONResponse(await asyncio.to_thread(_compute))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=400)


@app.post("/api/instances/{title}/pause")
async def instance_pause(title: str) -> JSONResponse:
    """Pause the session: ``inst.Pause`` stops the agent (kills its tmux
    session and PTY) and keeps the worktree and branch exactly as they are —
    no commit, no removal; status becomes ``paused``. Persists the new state
    and emits ``session.paused``. A pause error is a 400."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    if getattr(inst, "PeerShare", ""):
        # A shared-folder session runs sandboxed; stopping and relaunching it
        # is the peer service's job (unshare), not pause/resume.
        return JSONResponse(
            {
                "error": "peer shared sessions cannot be paused — unshare instead",
                "peer_share": True,
            },
            status_code=409,
        )
    try:
        await asyncio.to_thread(inst.Pause)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=400)

    # Paused outranks asleep: Resume relaunches through the engine, which
    # never reads a sleep record, so none may outlive the pause — nor a hold
    # (core.held): Resume is a person's start.
    # Off the event loop: two JSON stores and the engine's save (the state
    # file lock, a read-merge-write) would hold every other request and
    # every terminal socket for as long as they take.
    def _persist_pause() -> None:
        _sleep.drop(title)
        _held.drop(title)
        ENGINE.save()
        # The published row says Paused now, for every window and the phone,
        # not at the next tick.
        _republish_session(title)

    await asyncio.to_thread(_persist_pause)
    _events.BUS.emit(
        "session.paused",
        session=title,
        new=getattr(inst.Status, "name", str(inst.Status)).lower(),
    )
    return JSONResponse(_instance_json(inst))


@app.post("/api/instances/{title}/resume")
async def instance_resume(title: str, request: Request) -> JSONResponse:
    """Resume a paused session: ``inst.Resume`` relaunches the agent in the same
    worktree (a session paused under the old scheme, whose worktree was removed,
    is rebuilt first — the engine's legacy path), re-deriving its port block
    into the fresh tmux env first, then persist and emit ``session.resumed``.
    A resume error is a 400. A person's start: while memory is low it is
    **409** ``{"memory_confirm": true}`` until resent with ``{"start_anyway":
    true}`` (core.launch_gate)."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    refusal = await _person_memory_refusal(await _body_dict(request))
    if refusal is not None:
        return refusal
    _launch_gate.note_start(title)
    # O4: ExtraEnv isn't persisted — re-derive the port block so a resumed
    # session's fresh tmux gets the same env its worktree was set up with.
    # The auth-profile / local-model overlay has to be re-derived here for the
    # same reason: this assignment REPLACES the dict, so a bare port block
    # would resume a profiled session on the CLI's ambient login and a
    # local-model session against its hosted API.
    inst.ExtraEnv = {**_session_overlay_env(inst), **_ports.env_for(title)}
    # The person's agent.launch guard hooks: a deny is 403, nothing resumed.
    guard = await asyncio.to_thread(_user_guards.check_launch, inst, "resume")
    if not guard.allowed:
        return JSONResponse(guard.refusal(), status_code=403)
    try:
        await asyncio.to_thread(inst.Resume)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=400)

    def _persist_resume() -> None:
        ENGINE.save()
        _republish_session(title)  # the row leaves Paused now, as Pause's

    await asyncio.to_thread(_persist_resume)  # off the loop, as Pause's
    _events.BUS.emit(
        "session.resumed",
        session=title,
        new=getattr(inst.Status, "name", str(inst.Status)).lower(),
    )
    return JSONResponse(_instance_json(inst))


@app.post("/api/instances/{title}/move")
async def instance_move(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Move the session's workspace to a new folder, live: ``{"dest": "<absolute
    folder>", "force": false}`` → **202** ``{"title", "from", "to"}``; the
    move runs in the background (:mod:`backend.web.core.move_session`) and
    emits ``session.moved`` or ``session.move_failed``. 404
    ``unknown_session``; 409 ``remote`` / ``exists`` / ``moving``; 400
    ``bad_dest``; 409 ``working`` / ``in_flight`` unless ``force``."""
    refusal, plan = await asyncio.to_thread(
        _move_session.check,
        ENGINE.instances,
        title,
        payload or {},
        lambda inst: _agent_activity(inst, title),
    )
    if refusal is not None:
        return JSONResponse(refusal[1], status_code=refusal[0])
    if not _move_session.start(
        ENGINE,
        plan,
        lambda inst: {**_session_overlay_env(inst), **_ports.env_for(title)},
    ):
        return JSONResponse(
            {"error": "this session is already being moved", "code": "moving"},
            status_code=409,
        )
    return JSONResponse(plan, status_code=202)


@app.post("/api/instances/{title}/move-to-repo")
async def instance_move_to_repo(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """ "Move to repo…": put a session that started in the wrong place — a
    General one, a plain folder, or a worktree with nothing of its own yet —
    into a fresh worktree of ``{"repo_path": "<repo>", "force": false}`` →
    **202** ``{"title", "from", "to"}``. Runs in the background
    (:func:`backend.web.core.move_session.start_to_repo`): the CLI resumes
    the same conversation there when its provider can carry one (Claude,
    Codex), else starts fresh on a summary of the earlier chat; emits
    ``session.moved`` (``data.carried``, ``data.branch``) or
    ``session.move_failed``. 404 ``unknown_session``; 409 ``remote`` /
    ``not_ready`` / ``moving`` / ``peer_share``; 400 ``bad_dest`` /
    ``bad_source``; 409 ``working`` / ``in_flight`` unless ``force``."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    refusal, plan = await asyncio.to_thread(
        _move_session.check_to_repo,
        ENGINE.instances,
        title,
        payload or {},
        lambda inst: _agent_activity(inst, title),
    )
    if refusal is not None:
        return JSONResponse(refusal[1], status_code=refusal[0])
    if not _move_session.start_to_repo(
        ENGINE,
        plan,
        lambda inst: {**_session_overlay_env(inst), **_ports.env_for(title)},
    ):
        return JSONResponse(
            {"error": "this session is already being moved", "code": "moving"},
            status_code=409,
        )
    return JSONResponse(plan, status_code=202)


@app.post("/api/repo-guess")
async def repo_guess_route(payload: Optional[dict] = None) -> JSONResponse:
    """Where a session for ``{"prompt": "..."}`` should run: a repo or
    General, with a few words of why (:mod:`backend.web.core.repo_guess`) →
    ``{"kind": "repo"|"general", "path", "name", "why", "confident",
    "alternatives": [...]}``. Local keyword scoring only (past sessions'
    titles and tasks, repo names, README words) — no model, no network."""
    prompt = str((payload or {}).get("prompt") or "")[:4000]
    from backend.web.core import repo_guess as _repo_guess

    return JSONResponse(await asyncio.to_thread(_repo_guess.guess_now, prompt))


@app.post("/api/instances/{title}/send-to-device")
async def instance_send_to_device(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Send the session to another of your devices: ``{"device", "note",
    "via"?: auto|git|bundle, "paths"?: [..]}`` — ``via`` and the bundle
    fallback are in :func:`backend.web.core.send_session.send`; the answer
    adds ``via`` (``git`` / ``bundle``), ``how`` (one sentence) and, for a
    bundle, ``bundle: {size, sha256, commits, scope, left_out}`` →
    **200** ``{"ok", "title": "<device>::<title>", "device", "remote_title",
    "branch", "remote", "url", "pushed", "already_pushed", "commits",
    "repo_path", "queued", "caveats"}``. Pushes its branch (never a force),
    starts a session on that device ON the branch, and hands it a brief as its
    first prompt — only git and that text travel
    (:mod:`backend.web.core.send_session`). A refusal is ``{"error",
    "code"}`` with a plain next step: 404 ``no_device``, 409 ``not_linked``
    / ``device_offline`` / ``remote_control_off`` / ``not_connected`` /
    ``uncommitted`` / ``repo_missing`` / ``diverged`` / ``red_zone`` /
    ``not_git`` / ``detached``, 400 ``no_remote``, 502 ``push_failed`` /
    ``device_refused``. Never for a guest link, a relayed request (one hop:
    send it from the device it runs on) or a shared-folder session."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {
                "error": "a guest link cannot send sessions to other computers",
                "code": "guest",
            },
            status_code=403,
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {"error": "send a session from the computer it runs on", "code": "remote"},
            status_code=400,
        )
    # It starts an agent there with this computer's key.
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return _closed_send_refusal(title) or err
    peer_err = _peer_guard.refusal(inst, "sending to another computer")
    if peer_err is not None:
        return peer_err
    body = payload if isinstance(payload, dict) else {}
    device = body.get("device")
    note = body.get("note", "")
    via = body.get("via") or "auto"
    paths = body.get("paths") or []
    if (
        not isinstance(device, str)
        or not isinstance(note, str)
        or not isinstance(via, str)
        or not isinstance(paths, list)
        or not all(isinstance(x, str) for x in paths)
    ):
        return JSONResponse(
            {
                "error": "device, note and via must be strings, paths a list of strings",
                "code": "bad_request",
            },
            status_code=400,
        )

    def _last_reply() -> str:
        view, text, fallback, oerr, _status = _agent_output(inst, title, "last_reply")
        if oerr is not None or fallback or view != "last_reply":
            return ""
        return text or ""

    token = _send_session.ORIGIN.set(_send_origin(title, body))
    try:
        status, out = await _send_session.send(
            inst,
            title,
            device,
            note,
            via=via,
            paths=paths[:50],
            last_reply=_last_reply,
            breaches=lambda wt: _red_zone_breaches_for(inst, wt, "HEAD"),
        )
    finally:
        _send_session.ORIGIN.reset(token)
    if status == 200:
        _forget_probes(title)  # its row's pushed/stage probes are stale now
    return JSONResponse(out, status_code=status)


def _send_origin(title: str, body: dict) -> dict:
    """Who a send says started the session on the device (core.
    remote_origin): ``from_session`` — the session doing the sending, when
    it is a live one here (an orchestrator sending a worker's work) — else
    the session sent; ``started_by`` ``person`` (the CLI) or ``agent`` (the
    MCP, and the default). Informational: the device labels it so."""
    frm = body.get("from_session")
    session = frm if isinstance(frm, str) and frm in ENGINE.instances else title
    by = body.get("started_by")
    return {"session": session, "by": by if by in ("agent", "person") else "agent"}


def _closed_send_refusal(title: str) -> Optional[JSONResponse]:
    """When ``title`` is not live but was closed recently (an auto-closed
    worker, say): a 404 that says so — "closed 3 min ago — reopen it" with
    the command — instead of a bare "instance not found". None otherwise."""
    from backend.web.core import recently_closed as _rc

    hit = _rc.closed_hint(title)
    if hit is None:
        return None
    return JSONResponse(
        {
            "error": hit["sentence"],
            "code": "closed",
            "closed_at": hit["closed_at"],
            "reopen": hit["id"],
        },
        status_code=404,
    )


@app.post("/api/instances/{title}/send-files")
async def instance_send_files(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Send files or folders from the session's worktree to another of your
    devices: ``{"device", "paths": [..], "note"?, "to_session"?,
    "include_secrets"?, "include_ignored"?}`` → **200** ``{"ok", "device", "transfer_id",
    "path", "files": [{path, size, sha256}], "total_size", "total_sha256",
    "exec_stripped", "uncommitted", "skipped", "caveats", "messaged"?,
    "title"?}`` (:mod:`backend.web.core.send_files`; the device's half is
    :mod:`backend.web.core.inbox`). A refusal is ``{"error", "code"}`` with
    the next step. Never for a guest link, a relayed request or a
    shared-folder session."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {
                "error": "a guest link cannot send files to other computers",
                "code": "guest",
            },
            status_code=403,
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {
                "error": "send files from the computer the session runs on",
                "code": "remote",
            },
            status_code=400,
        )
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    inst, err = _inst_or_404(title)
    if err is not None:
        return _closed_send_refusal(title) or err
    peer_err = _peer_guard.refusal(inst, "sending files to another computer")
    if peer_err is not None:
        return peer_err
    body = payload if isinstance(payload, dict) else {}
    device, paths = body.get("device"), body.get("paths")
    note, to_session = body.get("note", ""), body.get("to_session", "")
    secrets_flag = body.get("include_secrets", False)
    ignored_flag = body.get("include_ignored", False)
    if (
        not isinstance(device, str)
        or not isinstance(note, str)
        or not isinstance(to_session, str)
        or not isinstance(paths, list)
        or not all(isinstance(x, str) for x in paths)
        or not isinstance(secrets_flag, bool)
        or not isinstance(ignored_flag, bool)
    ):
        return JSONResponse(
            {
                "error": "device, note and to_session must be strings, paths a "
                "list of strings, include_secrets and include_ignored booleans",
                "code": "bad_request",
            },
            status_code=400,
        )
    token = _send_session.ORIGIN.set(_send_origin(title, body))
    try:
        status, out = await _send_files.send(
            inst,
            title,
            device,
            paths,
            note=note,
            to_session=to_session.strip(),
            include_secrets=secrets_flag,
            include_ignored=ignored_flag,
            zone_hits=zone_hits_for_paths,
        )
    finally:
        _send_session.ORIGIN.reset(token)
    return JSONResponse(out, status_code=status)


# --------------------------------------------------------------------------- #
# The inbox: receiving files from another of your devices (core.inbox)
# --------------------------------------------------------------------------- #
def _device_link_refusal(
    request: Request,
    *,
    guest: str,
    not_device: str,
    remote_off: str,
    same_person: bool = False,
) -> Optional[JSONResponse]:
    """Only another of your devices, over the device link, while remote
    control is on here: the remote marker AND a valid credential (this
    device's token or the fleet key) — checked even when the token gate is
    off, so a tailnet stranger never gets in. A guest link never. The
    request arrived over ONE hop: the forwarding middleware never relays a
    request that already carries the marker (core.remote).

    ``same_person`` (Shared files across your devices): a request opened by
    this device's own token (a pasted pairing, not the fleet key — the fleet
    key is the person's own group by construction) that names a different
    person than this device's (``X-MindFlock-Person``, docs/people.md) is
    refused too. The person is never a credential; it can only take away."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse({"error": guest, "code": "guest"}, status_code=403)
    if not _remote.from_remote(request):
        return JSONResponse(
            {"error": not_device, "code": "not_a_device"}, status_code=403
        )
    auth = request.headers.get("authorization") or ""
    tok = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
    if not tok or not _auth.token_valid(tok):
        return JSONResponse(
            {
                "error": "this computer did not accept the sender's credential — "
                "pair the two again in Settings → Your computers",
                "code": "not_linked",
            },
            status_code=401,
        )
    if not _remote.remote_control_enabled():
        return JSONResponse(
            {"error": remote_off, "code": "remote_control_off"}, status_code=403
        )
    if same_person and not _fleet_store().key_valid(tok):
        theirs = (request.headers.get(_remote.PERSON_HEADER) or "").strip()
        try:
            from backend.web.core import person as _person_mod

            mine = _person_mod.known_id()
        except Exception:  # noqa: BLE001 — unknown: nothing to compare
            mine = ""
        if theirs and mine and theirs != mine:
            return JSONResponse(
                {
                    "error": "that computer belongs to someone else — shared files "
                    "are offered only to your own computers",
                    "code": "other_person",
                },
                status_code=403,
            )
    return None


def _fleet_store():
    from backend.web.core import fleet as _fleet_mod

    return _fleet_mod


def _transfer_refusal(request: Request) -> Optional[JSONResponse]:
    """Transfers: :func:`_device_link_refusal` with the inbox's words."""
    return _device_link_refusal(
        request,
        guest="a guest link cannot send files here",
        not_device="transfers come only from your other computers (send_files there)",
        remote_off="Allow remote control is off on this computer — turn it on "
        "in Settings → Your computers → Advanced to receive files",
    )


def _transfer_sender(request: Request) -> Tuple[str, bool]:
    """``(device label, verified)`` for a transfer: the discovered device the
    request's tailnet address belongs to when there is one (verified), else
    the remote marker the sender put on it (only a claim)."""
    try:
        ip = request.client.host if request.client else ""
    except Exception:  # noqa: BLE001
        ip = ""
    seen = _remote.device_for_ip(ip)
    if seen:
        return seen, True
    return request.headers.get(_remote.REMOTE_HEADER, ""), False


# --------------------------------------------------------------------------- #
# Sessions started from another device: control from the origin, and its
# reports back (core.remote_origin). Neither route is under /api/instances/
# (the namespaced-title proxy never forwards it) nor on the fwd/ allow-list:
# no device can relay a third one's request to them.
# --------------------------------------------------------------------------- #
_ORIGIN_ACTIONS = ("status", "message", "close")


def _origin_status(title: str, inst) -> dict:
    """What the origin is told about a session it started: its state, its
    last report there and its last reply."""
    row = next(
        (
            r
            for r in _events.sessions_snapshot()
            if isinstance(r, dict) and r.get("title") == title and not r.get("device")
        ),
        {},
    )
    try:
        _kind, reply, *_ = _agent_output(inst, title, "last_reply")
    except Exception:  # noqa: BLE001
        reply = ""
    reply = str(reply or "")
    if len(reply) > 4000:
        reply = "… " + reply[-4000:]
    ac = row.get("auto_close") if isinstance(row.get("auto_close"), dict) else {}
    return {
        "title": title,
        "closed": False,
        "activity": row.get("activity") or "",
        "activity_since": row.get("activity_since") or 0,
        "asking": bool(row.get("asking")),
        "status": row.get("status"),
        "last_reply": reply,
        "closes_at": (ac or {}).get("closes_at"),
    }


@app.post("/api/origin-control")
async def origin_control(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Another of your devices acts on a session IT started here (core.
    remote_origin): ``{title, action: status|message|close, text?,
    origin_session}`` → status ``{title, closed, activity, …, last_reply}``,
    message ``{ok, delivery, id}``, close ``{ok, closed: true}``. Only over
    the device link (remote marker + this device's token or the fleet key,
    remote control on, never a guest link) and only for a session that the
    calling device's ``origin_session`` started — checked here
    (:func:`remote_origin.control_refusal`): **403** ``not_origin``
    otherwise. **404** ``no_session`` for a title that is not here (``closed:
    true`` when it was just closed, for ``status``)."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    title, action = body.get("title"), body.get("action")
    origin_session, text = body.get("origin_session"), body.get("text", "")
    if (
        not isinstance(title, str)
        or not isinstance(origin_session, str)
        or not isinstance(text, str)
        or action not in _ORIGIN_ACTIONS
    ):
        return JSONResponse(
            {
                "error": "title and origin_session are strings, action is "
                "status, message or close",
                "code": "bad_request",
            },
            status_code=400,
        )
    who = _remote_origin.caller(request)
    inst = ENGINE.instances.get(title)
    if inst is None:
        # Closed? Said only to the session that started it (provenance
        # first): anyone else learns nothing beyond "no session".
        if (
            action == "status"
            and _remote_origin.control_refusal(
                title, None, who, origin_session, closed=True
            )
            is None
        ):
            from backend.web.core import recently_closed as _rc

            hit = _rc.closed_hint(title)
            if hit is not None:
                return JSONResponse(
                    {"title": title, "closed": True, "closed_at": hit["closed_at"]}
                )
        return JSONResponse(
            {"error": "no session named %s there" % title, "code": "no_session"},
            status_code=404,
        )
    why = _remote_origin.control_refusal(
        title, inst, who, origin_session, action=str(action)
    )
    if why is not None:
        status, code, sentence = why
        return JSONResponse({"error": sentence, "code": code}, status_code=status)
    if action == "status":
        return JSONResponse(await asyncio.to_thread(_origin_status, title, inst))
    if action == "close":
        from backend.web.core import session_end as _session_end

        try:
            await asyncio.to_thread(_session_end.end_session, ENGINE, title, wipe=False)
        except Exception as err:  # noqa: BLE001
            return JSONResponse(
                {"error": "could not close %s: %s" % (title, err), "code": "failed"},
                status_code=500,
            )
        return JSONResponse({"ok": True, "closed": True, "title": title})
    if not text.strip():
        return JSONResponse(
            {"error": "empty message", "code": "bad_request"}, status_code=400
        )
    if len(text) > _MSG_MAX_CHARS:
        return JSONResponse(
            {"error": "message too long", "code": "bad_request"}, status_code=400
        )
    sender = _remote.join_title(who["device"], origin_session)
    try:
        msg = await asyncio.to_thread(
            lambda: _mailbox.post(title, text, sender=sender, delivery="auto")
        )
    except ValueError as err:
        return JSONResponse({"error": str(err), "code": "bad_request"}, status_code=400)
    _events.BUS.emit(
        "session.message",
        session=title,
        data={
            "id": msg["id"],
            "from": sender,
            "kind": "message",
            "text": _mailbox.sanitize(text)[:200],
            "delivery": "pending" if msg["state"] == "pending" else msg["state"],
        },
    )
    return JSONResponse(
        {"ok": True, "id": msg["id"], "delivery": msg["state"], "title": title}
    )


@app.post("/api/origin-inbox")
async def origin_inbox(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """A session that one of THIS device's sessions started on another device
    reports back (its report_result, or a turn it ended): ``{to, from, kind:
    result, text, data?}`` → **201** ``{ok, id}`` — stored in ``to``'s inbox
    as a ``result`` from ``<device>::<from>`` (what ``wait_for_session``
    waits on). Over the device link only (remote marker + a valid
    credential; never a guest link) and only when ``to`` started ``from`` on
    the calling device (:func:`remote_origin.started_by`): **403**
    ``not_started_here`` otherwise. Guarded like ``/api/transfers`` (Allow
    remote control included), and only from a device the LINK identifies
    (its tailnet address): a claim is **403** ``unverified``."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    body = payload if isinstance(payload, dict) else {}
    to, frm, text = body.get("to"), body.get("from"), body.get("text")
    data = body.get("data")
    if (
        not isinstance(to, str)
        or not isinstance(frm, str)
        or not isinstance(text, str)
        or not text.strip()
        or (data is not None and not isinstance(data, dict))
        or "::" in frm
    ):
        return JSONResponse(
            {"error": "to, from and text are strings", "code": "bad_request"},
            status_code=400,
        )
    who = _remote_origin.caller(request)
    if not who["verified"]:
        # A claim (the remote marker, e.g. over a tunnel) is not who sent
        # it: a report is typed into an agent's terminal — only from the
        # device the link itself names.
        return JSONResponse(
            {
                "error": "the sending computer was not identified by its tailnet "
                "address; reports come back only over the tailnet",
                "code": "unverified",
            },
            status_code=403,
        )
    if not _remote_origin.started_matches(
        who["device"], frm, to, ENGINE.instances.get(to)
    ):
        return JSONResponse(
            {
                "error": "%s was not started on that computer by %s here" % (frm, to),
                "code": "not_started_here",
            },
            status_code=403,
        )
    if to not in ENGINE.instances:
        return JSONResponse(
            {"error": "no session named %s here" % to, "code": "no_session"},
            status_code=404,
        )
    clean_data = {}
    for k in ("status", "turn_end", "branch", "head_sha"):
        v = (data or {}).get(k)
        if isinstance(v, (str, bool)) and (not isinstance(v, str) or len(v) <= 200):
            clean_data[k] = v
    if len(text) > _MSG_MAX_CHARS:
        text = text[: _MSG_MAX_CHARS - 2] + " …"
    sender = _remote.join_title(who["device"], frm)
    try:
        msg = await asyncio.to_thread(
            lambda: _mailbox.post(
                to, text, sender=sender, kind="result", data=clean_data, delivery="auto"
            )
        )
    except ValueError as err:
        return JSONResponse({"error": str(err), "code": "bad_request"}, status_code=400)
    event = {
        "id": msg["id"],
        "from": sender,
        "kind": "result",
        "text": _mailbox.sanitize(text)[:200],
        "delivery": msg["state"],
    }
    if isinstance(clean_data.get("status"), str):
        event["status"] = _mailbox.sanitize(clean_data["status"])[:24]
    _events.BUS.emit("session.message", session=to, data=event)
    return JSONResponse({"ok": True, "id": msg["id"]}, status_code=201)


@app.post("/api/instances/{title}/remote-control")
async def instance_remote_control(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """``title`` acts on a session IT started on another device: ``{target:
    "<device>::<title>", action: status|message|close, text?}`` → the
    device's answer (``/api/origin-control`` there, which checks that
    ``title`` started it). Refused for a guest link, a relayed request, and
    a target that isn't ``<device>::<title>`` on one of your devices."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {
                "error": "act from the computer the session was started from",
                "code": "remote",
            },
            status_code=400,
        )
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if title not in ENGINE.instances:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    body = payload if isinstance(payload, dict) else {}
    target, action, text = body.get("target"), body.get("action"), body.get("text", "")
    if (
        not isinstance(target, str)
        or not _remote.is_remote_title(target)
        or action not in _ORIGIN_ACTIONS
        or not isinstance(text, str)
    ):
        return JSONResponse(
            {
                "error": "target is <computer>::<title>; action is status, message "
                "or close",
                "code": "bad_request",
            },
            status_code=400,
        )
    device, _, there = target.partition(_remote.NS)
    try:
        dev = _send_session.resolve_device(device)
    except _send_session.Refusal as r:
        return JSONResponse(r.body(), status_code=r.status)
    if not _remote_origin.started_matches(
        dev["key"], there, title, ENGINE.instances.get(title)
    ) and not (
        # Placement put it there (docs/placement.md "Steering"): any session
        # here may still message it or ask how it is, as before it moved.
        action in _remote_origin.PLACED_ACTIONS
        and _remote_origin.placed_out(dev["key"], there)
    ):
        # Checked here too (the device checks it again): this very session
        # — not a later one that took its name — started it there.
        return JSONResponse(
            {
                "error": "%s did not start %s — only the session that started "
                "it may act on it" % (title, target),
                "code": "not_origin",
            },
            status_code=403,
        )
    status, resp = await _remote.post_json(
        dev,
        "/api/origin-control",
        {"title": there, "action": action, "text": text, "origin_session": title},
        30.0,
    )
    if status == 0:
        return JSONResponse(
            {"error": "%s is not answering" % dev["key"], "code": "device_offline"},
            status_code=502,
        )
    if status == 404 and not (isinstance(resp, dict) and resp.get("code")):
        return JSONResponse(
            {
                "error": "%s's MindFlock is too old for this — update it" % dev["key"],
                "code": "device_too_old",
            },
            status_code=502,
        )
    return JSONResponse(resp if isinstance(resp, dict) else {}, status_code=status)


@app.post("/api/instances/{title}/report-origin")
async def instance_report_origin(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """A session another device's agent started here reports back to the
    session that started it (its report_result): ``{text, data?}`` →
    ``{ok, sent_to}`` — posted to ``/api/origin-inbox`` on that device. 409
    ``no_origin`` for a session no agent on another device started."""
    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    if _remote.from_remote(request):
        return JSONResponse(
            {"error": "report from this computer", "code": "remote"}, status_code=400
        )
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    rec = _remote_origin.record(title, inst)
    if not rec or rec.get("by") != "agent" or not rec.get("session"):
        return JSONResponse(
            {
                "error": "%s was not started by a session on another computer" % title,
                "code": "no_origin",
            },
            status_code=409,
        )
    body = payload if isinstance(payload, dict) else {}
    text, data = body.get("text"), body.get("data")
    if (
        not isinstance(text, str)
        or not text.strip()
        or (data is not None and not isinstance(data, dict))
    ):
        return JSONResponse(
            {"error": "text is a string, data an object", "code": "bad_request"},
            status_code=400,
        )
    status, resp = await _remote_origin.deliver(rec, title, text, dict(data or {}))
    where = "%s on %s" % (
        rec.get("session"),
        rec.get("device_name") or rec.get("device"),
    )
    if status in (200, 201):
        _remote_origin.note_reported(title)
        return JSONResponse({"ok": True, "sent_to": where, "id": resp.get("id")})
    if status == 0:
        return JSONResponse(
            {
                "error": "%s — the report was not delivered" % resp.get("error"),
                "code": "device_offline",
            },
            status_code=502,
        )
    return JSONResponse(
        {
            "error": "%s refused the report: %s"
            % (
                rec.get("device_name") or rec.get("device"),
                resp.get("error") or status,
            ),
            "code": str(resp.get("code") or "refused"),
        },
        status_code=502,
    )


def _inbox_in_use(path: str) -> bool:
    """Whether a live session works in (or under) ``path``."""
    real = os.path.realpath(path)
    for inst in list(ENGINE.instances.values()):
        for attr in ("GetWorktreePath",):
            try:
                wt = getattr(inst, attr)() or ""
            except Exception:  # noqa: BLE001
                wt = ""
            if not wt:
                continue
            w = os.path.realpath(wt)
            if w == real or w.startswith(real + os.sep):
                return True
        rp = str(getattr(inst, "Path", "") or "")
        if rp:
            r = os.path.realpath(rp)
            if r == real or r.startswith(real + os.sep):
                return True
    return False


def _inbox_session_check(title: str) -> Optional[str]:
    if title in ENGINE.instances:
        return None
    import difflib

    names = sorted(ENGINE.instances)
    close = difflib.get_close_matches(title, names, n=1, cutoff=0.6)
    return "no session named %s on this computer%s — the files were not sent" % (
        title,
        " (did you mean %s?)" % close[0] if close else "",
    )


def _inbox_answer(fn, *args, ok: int = 200, **kw) -> JSONResponse:
    try:
        return JSONResponse(fn(*args, **kw), status_code=ok)
    except _send_session.Refusal as r:
        return JSONResponse(r.body(), status_code=r.status)


@app.post("/api/transfers")
async def transfer_begin(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Open a transfer from another of your devices: the manifest (``{v: 1,
    kind: files|bundle, files: [{path, size, sha256, exec}], total_sha256,
    note, from_session, to_session, bundle?}``) → **201** ``{id,
    received}``. Every check of :func:`backend.web.core.inbox.check_manifest`
    first; 400 ``bad_manifest`` / 413 ``too_large`` / ``too_many_files`` /
    507 ``inbox_full`` / 404 ``no_session``."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    sender, verified = _transfer_sender(request)
    return await asyncio.to_thread(
        _inbox_answer,
        _inbox.begin,
        payload,
        sender,
        lim=_send_files.limits(),
        session_check=_inbox_session_check,
        in_use=_inbox_in_use,
        from_verified=verified,
        ok=201,
    )


@app.get("/api/transfers/{tid}")
async def transfer_status(tid: str, request: Request) -> JSONResponse:
    """``{id, received: [bytes per file]}`` — where a sender resumes."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    return await asyncio.to_thread(_inbox_answer, _inbox.status, tid)


@app.put("/api/transfers/{tid}/files/{index}")
async def transfer_chunk(
    tid: str, index: int, request: Request, offset: int = -1
) -> JSONResponse:
    """One chunk of file ``index`` at ``offset`` (raw body, at most
    :data:`backend.web.core.inbox.CHUNK_MAX` bytes) → ``{received}``; 409
    ``offset_mismatch`` carries what arrived."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    data = bytearray()
    async for part in request.stream():
        data.extend(part)
        if len(data) > _inbox.CHUNK_MAX:
            return JSONResponse(
                {
                    "error": "a chunk is at most %d bytes" % _inbox.CHUNK_MAX,
                    "code": "chunk_too_large",
                },
                status_code=413,
            )
    return await asyncio.to_thread(
        _inbox_answer, _inbox.write_chunk, tid, index, offset, bytes(data)
    )


@app.post("/api/transfers/{tid}/finish")
async def transfer_finish(tid: str, request: Request) -> JSONResponse:
    """Verify every SHA-256 and move the transfer into the inbox (unpack a
    bundle) → ``{id, path, files, total_sha256, exec_stripped, …}``; 422
    ``checksum_mismatch`` / ``bad_bundle`` drop it."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    return await asyncio.to_thread(
        _inbox_answer, _inbox.finish, tid, lim=_send_files.limits()
    )


@app.post("/api/transfers/{tid}/cancel")
async def transfer_cancel(tid: str, request: Request) -> JSONResponse:
    """Drop an unfinished transfer."""
    refused = _transfer_refusal(request)
    if refused is not None:
        return refused
    return await asyncio.to_thread(_inbox_answer, _inbox.cancel, tid)


@app.post("/api/instances/{title}/background/{pid}/stop")
async def instance_background_stop(title: str, pid: int) -> JSONResponse:
    """Stop one background job the session's agent left running (the row's
    stuck-job chip). Only a CURRENT job root of THIS session can be signalled:
    anything else is a **409**. The agent hears about it the way it hears
    about any job ending, so it may take a short turn to report it.
    → ``{"title", "pid", "stopped": true}``."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    from backend.providers import claude_background as _bg

    ok = await asyncio.to_thread(_bg.stop, tmux.to_mindflock_tmux_name(title), pid)
    if not ok:
        return JSONResponse(
            {"error": "no such background job in this session"}, status_code=409
        )
    return JSONResponse({"title": title, "pid": pid, "stopped": True})


def _announce_long_command(row: dict) -> None:
    """Emit ``session.long_command`` for one long command (core.long_commands
    calls it once per process, outside the boot quiet window)."""
    _events.BUS.emit(
        "session.long_command",
        session=row.get("title") or "",
        data={
            "title": row.get("title"),
            "pid": row.get("pid"),
            "command": row.get("command"),
            "elapsed_s": row.get("elapsed_s"),
            "cpu_pct": row.get("cpu_pct"),
            "io_mb_s": row.get("io_mb_s"),
            "blocked": row.get("blocked"),
            "how": row.get("how"),
            "detail": _long_commands.detail(row),
        },
    )


@app.get("/api/long-commands")
def get_long_commands() -> JSONResponse:
    """Every long command now: a command an agent started that has run past
    ``general.long_command_minutes`` (default 10) while still using CPU or
    disk (core.long_commands; the ones you chose to leave are not listed).
    → ``{"threshold_s", "commands": [{"key", "pid", "start", "title",
    "how", "command", "started", "elapsed_s", "cpu_pct", "io_mb_s",
    "blocked", "procs"}]}``."""
    return JSONResponse(
        {
            "threshold_s": _long_commands.threshold_s(),
            "commands": _long_commands.current(),
        }
    )


@app.post("/api/instances/{title}/long-commands/{pid}/stop")
async def instance_long_command_stop(
    title: str, pid: int, payload: Optional[dict] = None
) -> JSONResponse:
    """Stop one long command of this session: SIGTERM to it and its
    children, SIGKILL after 5 s to whatever of them is left. Only a process
    the watch listed for THIS session, re-checked first (same process, this
    user's, still this session's, not its agent or an MCP server, not
    MindFlock's own); nothing outside its tree is signalled. Body
    ``{"tell_agent": true}`` (the default) also leaves the agent a mailbox
    note saying what was stopped and why. → ``{"title", "pid", "stopped":
    true, "signalled": [pids], "killed": [pids], "told": bool}``; **409**
    when it is not (or no longer) one of this session's long commands."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    body = payload or {}
    sessions = await asyncio.to_thread(
        _long_commands.sessions_from_server, sys.modules[__name__]
    )
    res = await asyncio.to_thread(_long_commands.stop, title, pid, sessions)
    if not res.get("ok"):
        return JSONResponse(
            {"error": res.get("error") or "not a long command of this session"},
            status_code=409,
        )
    told = False
    if body.get("tell_agent", True) is not False:
        try:
            await asyncio.to_thread(
                lambda: _mailbox.post(
                    title,
                    _long_commands.stopped_note(res["row"]),
                    kind=_mailbox.NOTE_KIND,
                    delivery="auto",
                )
            )
            told = True
        except Exception:  # noqa: BLE001 — the stop happened; the note is extra
            told = False
    return JSONResponse(
        {
            "title": title,
            "pid": pid,
            "stopped": True,
            "signalled": res.get("signalled") or [],
            "killed": res.get("killed") or [],
            "told": told,
        }
    )


@app.post("/api/instances/{title}/long-commands/{pid}/leave")
async def instance_long_command_leave(title: str, pid: int) -> JSONResponse:
    """Leave one long command running and stop saying so: it drops off the
    row and the card for good (until the process ends). → ``{"title",
    "pid", "left": true}``; **409** when it is not one of this session's
    long commands now."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    try:
        row = await asyncio.to_thread(_long_commands.leave, title, pid)
    except OSError as e:
        return JSONResponse({"error": "couldn't save it: %s" % e}, status_code=500)
    if row is None:
        return JSONResponse(
            {"error": "not a long command of this session"}, status_code=409
        )
    return JSONResponse({"title": title, "pid": pid, "left": True})


_JOB_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


async def _current_job(title: str, job_id: str):
    """``(inst, job, error response)`` for one background job of ``title``
    (a fresh scan): 404 for an unknown session or a job it isn't running."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return None, None, err
    from backend.providers import claude_background as _bg

    job = None
    if _JOB_ID_RE.fullmatch(job_id or ""):
        job = await asyncio.to_thread(
            _bg.find_job, tmux.to_mindflock_tmux_name(title), job_id
        )
    if job is None:
        return (
            inst,
            None,
            JSONResponse(
                {"error": "no such background job in this session"}, status_code=404
            ),
        )
    return inst, job, None


def _job_expect_answer(title: str, job_id: str, ok: bool) -> dict:
    """The route's answer from a fresh look at the job, which also refreshes
    the session's cached scan so the next snapshot carries the change."""
    from backend.providers import claude_background as _bg

    name = tmux.to_mindflock_tmux_name(title)
    if _bg.recent(name) is not None:
        _bg.scan(name)
    job = _bg.find_job(name, job_id) or {}
    return {
        "ok": ok,
        "title": title,
        "job_id": job_id,
        "expect_s": job.get("expect_s"),
        "expected_by": job.get("expected_by"),
        "eta": job.get("eta"),
        "state": job.get("state"),
        "reason": job.get("reason"),
    }


@app.post("/api/instances/{title}/jobs/{job_id}/expect")
async def instance_job_expect(
    title: str, job_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Say how long one background job should take, so it isn't called stuck
    while inside that window: ``{"duration": "6h" | "1h30m" | "2d" | seconds,
    "by": "you" (default) | "agent"}``. The job id is the one Claude Code
    printed when it backgrounded the command (``background[].id``). Its stuck
    threshold becomes at least 1.5 × the duration (claude_background). A
    person's expectation stands against the agent's: the agent's write is
    then ``ok: false`` and the answer carries the person's. → ``{ok, title,
    job_id, expect_s, expected_by, eta, state, reason}``; 404 unknown session
    or job, 400 bad duration (1 min to 14 days)."""
    from backend.providers import claude_background as _bg

    body = payload or {}
    by = body.get("by") or "you"
    if by not in ("you", "agent"):
        return JSONResponse({"error": "by must be 'you' or 'agent'"}, status_code=400)
    _inst, job, err = await _current_job(title, job_id)
    if err is not None:
        return err
    secs = _bg.parse_duration(body.get("duration"))
    if secs is None:
        return JSONResponse(
            {
                "error": "duration must be like 90m, 6h, 1h30m or 2d (or seconds), "
                "between 1 minute and 14 days"
            },
            status_code=400,
        )
    try:
        ok, _entry = await asyncio.to_thread(
            _bg.set_expectation, job_id, secs, by, title
        )
    except OSError as e:
        return JSONResponse(
            {"error": "couldn't save the expectation: %s" % e}, status_code=500
        )
    return JSONResponse(await asyncio.to_thread(_job_expect_answer, title, job_id, ok))


@app.delete("/api/instances/{title}/jobs/{job_id}/expect")
async def instance_job_expect_clear(title: str, job_id: str) -> JSONResponse:
    """Clear a background job's expected duration (the person's or the
    agent's; a ``MINDFLOCK_EXPECT=`` in its command still applies). → the
    same shape as POST, ``ok`` false when nothing was set; 404 unknown
    session or job."""
    from backend.providers import claude_background as _bg

    _inst, job, err = await _current_job(title, job_id)
    if err is not None:
        return err
    try:
        ok = await asyncio.to_thread(_bg.clear_expectation, job_id)
    except OSError as e:
        return JSONResponse(
            {"error": "couldn't save the expectation: %s" % e}, status_code=500
        )
    return JSONResponse(await asyncio.to_thread(_job_expect_answer, title, job_id, ok))


@app.post("/api/instances/{title}/revive")
async def instance_revive(title: str, request: Request) -> JSONResponse:
    """Restart an offline agent: the Offline chip's Restart action.

    Calls the same lazy revive a terminal attach or a sent prompt does
    (:func:`_ensure_agent_session`): a live agent tmux is reused, a dead one
    is relaunched — resuming the conversation after a crash, fresh after a
    clean quit. A paused session is **409** (resume it instead); a workspace
    that is gone, or a shared folder the agent may not launch in, is **409**
    with the helper's reason.

    An agent that died mid-turn also gets a "continue where you left off" at
    the front of its prompt queue (:func:`core.revive.relaunch`). A person's
    Restart is never queued, but while memory is low (core.launch_gate) it
    is **409** ``{"memory_confirm": true, "level", "message"}`` until resent
    with ``{"start_anyway": true}``. A session waiting for memory in the
    gate's queue leaves the queue: this IS its start.
    It is also the Start of a session HELD OFFLINE (core.held): the hold is
    released, then the agent launched (a failed launch keeps it held).
    → ``{"title", "revived": true, "continued": bool, "memory_warning": str}``."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    if getattr(inst, "Status", None) == Paused:
        return JSONResponse(
            {"error": "session is paused — resume it instead"}, status_code=409
        )
    refusal = await _person_memory_refusal(await _body_dict(request))
    if refusal is not None:
        return refusal
    _launch_gate.cancel(title)
    _launch_gate.note_start(title)
    _, rerr, continued = await asyncio.to_thread(
        lambda: _revive.relaunch(inst, title, release=True)
    )
    if rerr is not None:
        return JSONResponse({"error": rerr}, status_code=409)
    from backend import memory_pressure as _mem

    return JSONResponse(
        {
            "title": title,
            "revived": True,
            "continued": bool(continued),
            "memory_warning": await asyncio.to_thread(_mem.describe),
        }
    )


def _agent_down(title: str) -> bool:
    """No agent to type into: held offline, or no live agent tmux (offline,
    crashed, quit). Blocking (one tmux read)."""
    if _held_down(title):
        return True
    return _live_session_name(tmux.to_mindflock_tmux_name(title)) is None


@app.post("/api/instances/{title}/revive-send")
async def instance_revive_send(title: str, request: Request) -> JSONResponse:
    """Steer a session whatever state it is in (the Decisions deck's Steer,
    docs/web-ui.md "Steer never dead-ends"): bring its agent back the way
    its own button would, then leave ``text`` on its prompt queue. The drain
    types it once the agent is idle at its prompt, so nothing races the
    CLI's start.

    ``{"text"?, "start_anyway"?}`` → ``{"title", "how", "queued"}``, where
    ``how`` is ``up`` (already running: only queued), ``resumed`` (paused:
    ``/resume``), ``woke`` (asleep: ``/wake``), ``restarted`` (offline,
    crashed or held: ``/revive``) or ``reopened`` (not here but in Recently
    closed with its folder: that entry's reopen; ``title`` is then the
    reopened session's). No ``text``: brought back, nothing queued.

    **404** ``{"code": "gone"}`` when it is not here and Recently closed
    cannot bring it back (no entry, or its folder was deleted): start a new
    session instead. A start's refusal (the memory confirm 409, a workspace
    that is gone) is passed through, with nothing queued."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    body = await _body_dict(request)
    text = str(body.get("text") or "")
    inst = ENGINE.instances.get(title)
    how = "up"
    if inst is None:
        from backend.web.core import recently_closed as _rc

        hit = _rc.closed_hint(title)
        if hit is None:
            return JSONResponse(
                {"error": "%s is gone — start a new session" % title, "code": "gone"},
                status_code=404,
            )
        refusal = await _person_memory_refusal(body)
        if refusal is not None:
            return refusal
        resp = await _reopen_closed_entry(hit["id"])
        if resp.status_code in (404, 410):
            return JSONResponse(
                {
                    "error": "%s is gone — its folder was deleted; start a new session"
                    % title,
                    "code": "gone",
                },
                status_code=404,
            )
        if resp.status_code >= 300:
            return resp
        try:
            title = str(json.loads(bytes(resp.body).decode("utf-8")).get("title") or "")
        except Exception:  # noqa: BLE001
            title = ""
        if not title:
            return JSONResponse(
                {"error": "reopened, but no title came back"}, status_code=500
            )
        how = "reopened"
    else:
        busy = _driven_elsewhere(request, title, body)
        if busy is not None:
            return busy
        if getattr(inst, "Status", None) == Paused:
            resp, how = await instance_resume(title, request), "resumed"
        elif _sleep.is_sleeping(title):
            resp, how = await instance_wake(title, request), "woke"
        elif await asyncio.to_thread(_agent_down, title):
            resp, how = await instance_revive(title, request), "restarted"
        else:
            resp = None
        if resp is not None and resp.status_code >= 300:
            return resp
    if not text.strip():
        return JSONResponse({"title": title, "how": how, "queued": False})
    try:
        _prompt_queue.enqueue(title, text)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    _prompt_queue.set_flags(title, enabled=True, held=False)
    _emit_queue_changed(title)
    return JSONResponse({"title": title, "how": how, "queued": True})


@app.post("/api/instances/{title}/sleep")
async def instance_sleep(title: str) -> JSONResponse:
    """Put the session's agent to sleep now (:mod:`backend.web.core.sleep`):
    stop its CLI and MCP servers to give their memory back, keeping the
    session, worktree and conversation. The sweep's safety rules hold — its
    turn has ended (idle, no dialog, no background job), nothing is queued
    for it, no terminal is attached — but not its timing ones (idle long
    enough, nobody typed lately). **409** ``{"error", "veto"}`` when one
    refuses. → ``{"title", "sleeping": {since, reason, freed_mb}}``."""
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    why = await asyncio.to_thread(_sleep.sleep_now, inst, title)
    if why is not None:
        return JSONResponse(
            {"error": "can't sleep %s: %s" % (title, why), "veto": why},
            status_code=409,
        )
    return JSONResponse({"title": title, "sleeping": _sleep.info(title)})


def _placement_handoff_row(title: str):
    """The rows' ``handoff`` (core.placement_handoff.row_state). Never raises."""
    try:
        from backend.web.core import placement_handoff as _ph

        return _ph.row_state(title)
    except Exception:  # noqa: BLE001
        return None


def _move_wait_row(title: str):
    """The rows' ``move`` (core.move_wait.row): a move kept until the
    session's next pause, and "Never move this one". Never raises."""
    try:
        from backend.web.core import move_wait as _mw

        return _mw.row(title)
    except Exception:  # noqa: BLE001
        return None


def _moving_notice(title: str) -> str:
    """What a terminal (the agent's or its shell) says when a key is dropped
    while ``title`` moves between devices (core.input_hold); "" otherwise.
    Keystrokes are dropped, not queued."""
    why = _input_hold.reason(title)
    return "%s is %s — type once the move is done" % (title, why) if why else ""


def _moving_refusal(title: str) -> Optional[JSONResponse]:
    """409 ``{"moving": true}`` while ``title`` moves between devices
    (core.input_hold): nothing may be typed into it or wake it until the move
    ends. None otherwise."""
    why = _input_hold.reason(title)
    if not why:
        return None
    return JSONResponse(
        {
            "error": "%s is %s — try again once the move is done" % (title, why),
            "moving": True,
        },
        status_code=409,
    )


@app.post("/api/instances/{title}/wake")
async def instance_wake(title: str, request: Request) -> JSONResponse:
    """Wake a sleeping session's agent: relaunch it, resuming its
    conversation (the rail's Wake chip; opening it or sending it anything
    does the same). Not asleep is a no-op (``woke: false``). **409** with the
    reason when its workspace is gone. A person's start: while memory is low
    it is **409** ``{"memory_confirm": true}`` until resent with
    ``{"start_anyway": true}`` (core.launch_gate). → ``{"title", "woke":
    bool}``. 409 ``{"moving": true}`` while it moves between devices."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    moving = _moving_refusal(title)
    if moving is not None:
        return moving
    if _sleep.is_sleeping(title):
        refusal = await _person_memory_refusal(await _body_dict(request))
        if refusal is not None:
            return refusal
        _launch_gate.cancel(title)
        _launch_gate.note_start(title)
    woke, werr = await asyncio.to_thread(
        _sleep.ensure_awake, inst, title, "woken on request"
    )
    if werr is not None:
        return JSONResponse({"error": werr}, status_code=409)
    return JSONResponse({"title": title, "woke": woke})


# --------------------------------------------------------------------------- #
# O2/O3: worktree setup + verification-gate endpoints. Status lives in marker
# files inside the worktree (.mindflock_setup.json / .mindflock_check.json),
# so it survives server restarts with zero extra state.
# --------------------------------------------------------------------------- #
def _wt_or_409(title: str):
    """``(inst, wt_path, error_response_or_None)`` for the endpoints below."""
    inst = ENGINE.instances.get(title)
    if inst is None:
        return (
            None,
            "",
            JSONResponse({"error": "instance not found: %s" % title}, status_code=404),
        )
    try:
        wt = inst.GetWorktreePath()
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt or not os.path.isdir(wt):
        return inst, "", JSONResponse({"error": "workspace not ready"}, status_code=409)
    return inst, wt, None


@app.get("/api/instances/{title}/setup")
async def instance_setup_status(title: str, lines: int = 200) -> JSONResponse:
    """The worktree's O2 setup summary plus the tail of the setup log (``lines``),
    read off the event loop — this endpoint is polled while a setup runs."""
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    # File reads + summary run off the event loop — this endpoint is polled
    # while a setup runs, and blocking here stalls every concurrent request.
    payload = await asyncio.to_thread(
        lambda: {
            "status": _wt_setup.setup_summary(wt),
            "log": _wt_setup.log_tail(wt, _wt_setup.SETUP_LOG, lines),
        }
    )
    return JSONResponse(payload)


@app.post("/api/instances/{title}/setup/rerun")
async def instance_setup_rerun(title: str) -> JSONResponse:
    """Re-run the worktree's O2 setup pass (the session menu's action).

    400 when there is nothing to do (no pin file to carry, no lockfile, no
    declared setup), 409 when one is already running, else 202 with the
    fresh setup summary.
    """
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "worktree setup")
    if peer_err is not None:
        return peer_err
    if _wt_setup.is_running(wt, "setup"):
        return JSONResponse({"error": "setup already running"}, status_code=409)
    # .mindflock.toml is committed → read from the worktree; the user's
    # per-repo block is keyed by the source checkout.
    cfg = await asyncio.to_thread(_wt_setup.load_setup_config, wt, inst.Path or wt)
    started = await asyncio.to_thread(
        _wt_setup.start_setup, title, inst.Path or wt, wt, cfg
    )
    if not started:
        if _wt_setup.is_running(wt, "setup"):
            return JSONResponse({"error": "setup already running"}, status_code=409)
        return JSONResponse(
            {
                "error": "nothing to set up: no pin files to carry, no lockfiles, "
                "and no [workspace] setup in .mindflock.toml"
            },
            status_code=400,
        )
    return JSONResponse(
        {"ok": True, "status": _wt_setup.setup_summary(wt)}, status_code=202
    )


@app.get("/api/instances/{title}/check")
async def instance_check_status(title: str, lines: int = 200) -> JSONResponse:
    """The worktree's O3 verification-gate summary plus the tail of the check log
    (``lines``), read off the event loop — this endpoint is polled during a run."""
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    # check_summary shells out to `git rev-parse` and log_tail reads the log
    # file — both blocking, and this endpoint is polled while a check runs.
    payload = await asyncio.to_thread(
        lambda: {
            "status": _wt_setup.check_summary(wt),
            "log": _wt_setup.log_tail(wt, _wt_setup.CHECK_LOG, lines),
        }
    )
    return JSONResponse(payload)


@app.post("/api/instances/{title}/check")
async def instance_check_run(title: str) -> JSONResponse:
    """Kick off the worktree's O3 verification check.

    400 when no ``check_command`` is configured, 409 when a check is already
    running, else 202 with the fresh check summary.
    """
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(_inst, "the verification check")
    if peer_err is not None:
        return peer_err
    cfg = _wt_setup.load_config(wt)
    if not cfg.check_command:
        return JSONResponse(
            {"error": "no [workspace] check_command configured in .mindflock.toml"},
            status_code=400,
        )
    # Off the loop: someone else's folder is read whole before it asks.
    started = await asyncio.to_thread(
        _wt_setup.start_check, title, wt, cfg.check_command
    )
    if not started:
        return JSONResponse({"error": "check already running"}, status_code=409)
    return JSONResponse(
        {"ok": True, "status": _wt_setup.check_summary(wt)}, status_code=202
    )


# --------------------------------------------------------------------------- #
# Setup trust (core.setup_trust): the repository commands waiting for a
# person's approval, and the person's answer. Approve/decline/forget are the
# device owner's only (auth.may_configure; no MCP tool reaches them).
@app.get("/api/setup-trust")
async def setup_trust_list() -> JSONResponse:
    """``{pending: [request], approvals: {repo: {kind: [approval]}}}``."""
    from backend.web.core import setup_trust as _st

    pend, appr = await asyncio.to_thread(lambda: (_st.pending_list(), _st.approvals()))
    return JSONResponse({"pending": [_st.public(p) for p in pend], "approvals": appr})


@app.post("/api/setup-trust/approve")
async def setup_trust_approve(request: Request, payload: dict = None) -> JSONResponse:
    """Approve one waiting request: ``{id, hash}`` (the hash the person was
    shown). Runs what waited on it; ``said`` is what happened, with the
    project's name, for a setup, check or script. 403 unless the person at
    this device; 404 unknown (or the text changed: ``hash`` no longer matches)."""
    from backend.web.core import setup_trust as _st

    if not await _auth.may_configure(request.scope):
        return JSONResponse(
            {"error": "only you can approve commands a repository asks to run"},
            status_code=403,
        )
    body = payload if isinstance(payload, dict) else {}
    pid, digest = str(body.get("id") or ""), str(body.get("hash") or "")
    if not pid or not digest:
        return JSONResponse({"error": "id and hash are required"}, status_code=400)
    req = await asyncio.to_thread(_st.approve, pid, by="person", digest=digest)
    if req is None:
        return JSONResponse(
            {
                "error": "no such request waiting (approved already, or its text changed)"
            },
            status_code=404,
        )
    resumed = await asyncio.to_thread(_st.resume, sys.modules[__name__], req)
    for who in resumed:
        if who in ENGINE.instances:
            await asyncio.to_thread(_republish_session, who)
    out = {"ok": True, "request": _st.public(req), "resumed": resumed}
    # What happened, with the project's name ("acme-api setup is running"):
    # the Needs you answer passes it on (routes/decisions ``said``).
    said = _st.approved_said(req, resumed)
    if said:
        out["said"] = said
    return JSONResponse(out)


@app.post("/api/setup-trust/decline")
async def setup_trust_decline(request: Request, payload: dict = None) -> JSONResponse:
    """Decline one waiting request (``{id}``; with ``session`` only that
    session stops waiting on it: its route stop was skipped, nothing is
    declined for the others): nothing of it runs; the
    sessions that waited stop waiting (setup ``declined``; a check reads as
    failed). The same text asks again next time. 403 unless the person, or
    a Needs you card's own step (the setup card's "Don't run…")."""
    from backend.web.core import setup_trust as _st

    # Declining runs nothing, so a Needs you card's own step may make it from
    # an answer-only phone ("Don't run…"); approving stays the owner's.
    card_step = request.scope.get(_phone_gate.CARD_STEP_SCOPE_KEY) is True
    if not card_step and not await _auth.may_configure(request.scope):
        return JSONResponse(
            {"error": "only you can decline commands a repository asks to run"},
            status_code=403,
        )
    body = payload if isinstance(payload, dict) else {}
    pid = str(body.get("id") or "")
    who = str(body.get("session") or "")
    if pid and who:
        # Only this session stops waiting (its route stop was skipped).
        req = await asyncio.to_thread(_st.withdraw, pid, who)
        if req is None:
            return JSONResponse({"error": "no such request waiting"}, status_code=404)
        return JSONResponse({"ok": True, "declined": [], "withdrawn": who})
    req = await asyncio.to_thread(_st.decline, pid) if pid else None
    if req is None:
        return JSONResponse({"error": "no such request waiting"}, status_code=404)
    stopped = await asyncio.to_thread(_st.decline_waiting, req)
    for who in stopped:
        if who in ENGINE.instances:
            await asyncio.to_thread(_republish_session, who)
    return JSONResponse({"ok": True, "declined": stopped})


@app.post("/api/setup-trust/forget")
async def setup_trust_forget(request: Request, payload: dict = None) -> JSONResponse:
    """Withdraw approvals: ``{repo, kind?, hash?}`` (``repo`` = the key in
    ``approvals``). 403 unless the person."""
    from backend.web.core import setup_trust as _st

    if not await _auth.may_configure(request.scope):
        return JSONResponse({"error": "only you can change approvals"}, status_code=403)
    body = payload if isinstance(payload, dict) else {}
    key = str(body.get("repo") or "")
    if not key:
        return JSONResponse({"error": "repo is required"}, status_code=400)
    n = await asyncio.to_thread(
        _st.forget, key, str(body.get("kind") or ""), str(body.get("hash") or "")
    )
    return JSONResponse({"ok": True, "forgotten": n})


# --------------------------------------------------------------------------- #
# Code Map + red zones. The analysis lives in core.code_map, the store and the
# guard file in config.red_zones, the reconcile loop + events in
# core.red_zone_monitor; these routes are the thin HTTP skin over them. Every
# git/store touch runs off the event loop — the Map polls /live every 2 s.
# --------------------------------------------------------------------------- #


def _code_map_fp(inst, wt: str, zones, fp: Optional[str] = None) -> Optional[str]:
    """The Map's snapshot fingerprint: the worktree fingerprint (``fp`` when
    the caller already has it) plus a digest of the zone set, because a new
    zone changes the snapshot (the zone-matched git-ignored files it adds)
    without touching git at all."""
    if fp is None:
        fp = _code_map.fingerprint(inst, wt)
    if fp is None or not zones:
        return fp
    import hashlib

    sig = "\n".join(
        sorted("%s %s %s" % (z.get("id"), z.get("kind"), z.get("re")) for z in zones)
    )
    return fp + "." + hashlib.sha1(sig.encode("utf-8", "replace")).hexdigest()[:10]


def _snapshot_activity(title: str) -> str:
    """The session's activity off the published snapshot (in-memory; the Map
    polls too often to pay for a pane probe)."""
    try:
        for row in _events.sessions_snapshot():
            if isinstance(row, dict) and row.get("title") == title:
                return str(row.get("activity") or "offline")
    except Exception:  # noqa: BLE001
        pass
    return "offline"


def _feed_out(rec: dict, wt: str, doc: Optional[dict] = None) -> dict:
    """A feed record for the browser: writes/reads made worktree-relative
    (paths outside the worktree dropped — a plan file under ~/.claude/plans is
    not a tile), the transcript path and plan text left out (the plan travels
    as ``plan``). With a green scope in force (``doc``), reads outside it are
    listed as ``peek`` — "peeked outside scope", advisory: reads are never
    blocked (a shell ``cat`` can't be, and blinding the agent to its callers
    breaks them)."""
    out = {k: v for k, v in rec.items() if k not in ("tp", "plan", "writes", "reads")}
    for key in ("writes", "reads"):
        rels = []
        for p in rec.get(key) or []:
            rel = _code_map._rel_in_wt(p, wt)
            if rel and rel not in rels:
                rels.append(rel)
        if rels:
            out[key] = rels
    if doc and doc.get("green") and out.get("reads"):
        ci = bool(doc.get("ci"))
        peek = [
            r
            for r in out["reads"]
            if _red_zones.classify(r, None, doc, ci) == "outside"
        ]
        if peek:
            out["peek"] = peek[:40]
    if isinstance(rec.get("artifact"), list):
        arts = []
        for p in rec["artifact"]:
            p = str(p)
            if p and p not in arts:
                arts.append(p)
        if arts:
            out["artifact"] = arts[:50]
    return out


#: Appended to a snapshot fingerprint whose import graph is still partial,
#: so it never equals the live poll's and the client refetches (see below).
_PARTIAL_FP_SUFFIX = ".partial"


@app.get("/api/instances/{title}/code-map")
async def instance_code_map(title: str, fp: str = "") -> JSONResponse:
    """The Map's structural snapshot: the worktree's files (``[rel, size,
    flags]``; flag 1 = zone-matched git-ignored file, 2 = test file) and the
    import graph over them (``edges`` = ``[src, dst]`` indices, "src imports
    dst"). ``?fp=`` = the fingerprint the client already holds; when it is
    still current the answer is just ``{"unchanged": true, "fingerprint"}``.

    A PARTIAL import graph (the read budget ran out on a big/cold repo) is
    never "unchanged": the next build resumes from the per-file memo, but
    only if a next build happens, and an idle worktree (the agent waiting on
    plan review) never moves the fingerprint. So while the graph is partial
    the route skips the shortcut, and the snapshot's fingerprint carries a
    ``.partial`` suffix — it then differs from the live poll's, which is what
    makes the client come back for the rest until the graph is complete."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    try:
        return JSONResponse(await asyncio.to_thread(_code_map_snapshot, inst, wt, fp))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)


def _code_map_snapshot(inst, wt: str, fp: str = "") -> dict:
    """The snapshot ``GET /code-map`` answers (see the route), built off the
    event loop. Every piece is cached on the worktree fingerprint, so calling
    it for a worktree whose snapshot is current costs one fingerprint."""
    repo_id, repo = _rz_repo(wt)
    zones = _red_zones.effective_zones(wt, repo_id)
    raw = _code_map.fingerprint(inst, wt)
    cur = _code_map_fp(inst, wt, zones, raw)
    if fp and cur is not None and fp == cur and not _code_map.last_graph_partial(wt):
        return {"unchanged": True, "fingerprint": cur}
    extra: list = []
    red = [z for z in zones if z.get("kind", "red") == "red"]
    if red:
        # Git-ignored files are shown for RED zones only ("my config
        # file"); a green scope never makes an ignored file interesting.
        _files, _dirs, extra, _trunc = _red_zones.zone_files(wt, red)
    files, truncated = _code_map.list_files(wt, extra, fp=raw)
    graph = _code_map.build_graph(wt, files, fp=raw)
    partial = bool(graph.get("partial"))
    return {
        "root": wt,
        "repo": repo,
        "fingerprint": (cur + _PARTIAL_FP_SUFFIX) if (cur and partial) else cur,
        "files": files,
        "truncated": truncated,
        "edges": graph.get("edges") or [],
        "graph_partial": partial,
        "langs": graph.get("langs") or {},
    }


# The Map's first open used to pay for everything at once: the file list and
# the import graph (3 s on a 3k-file repo after a restart), then the layout.
# Now the snapshot is warmed in the background — once at boot for every open
# session (serialized, one worktree at a time, starting after the boot quiet
# window AND the background revive's start, so it never competes with the
# terminals and agents coming up), and the page prefetches it for the session
# you are looking at — so opening the tab is a cache hit.
_CODE_MAP_WARM_DELAY_S = _BOOT_QUIET_SECONDS + 15.0
_CODE_MAP_WARM_GAP_S = 0.5
_CODE_MAP_WARM_BUDGET_S = 90.0


def _code_map_warm_all(budget_s: float = _CODE_MAP_WARM_BUDGET_S) -> dict:
    """Build (or confirm) the snapshot of every session that has a worktree.
    One at a time with a breather between, within ``budget_s`` in all; a
    worktree whose build fails is skipped. Returns ``{"warmed": n,
    "skipped": n, "partial": [titles]}`` — the log line. Never raises."""
    out = {"warmed": 0, "skipped": 0, "partial": []}
    if not git_available():
        return out
    deadline = time.monotonic() + max(0.0, budget_s)
    for title in list(ENGINE.instances):
        if time.monotonic() > deadline:
            out["skipped"] += 1
            continue
        inst = ENGINE.instances.get(title)
        try:
            wt = inst.GetWorktreePath() if inst is not None else ""
            if not wt or not os.path.isdir(wt):
                out["skipped"] += 1
                continue
            snap = _code_map_snapshot(inst, wt, "")
            if snap.get("graph_partial"):
                out["partial"].append(title)
            out["warmed"] += 1
        except Exception:  # noqa: BLE001
            out["skipped"] += 1
        time.sleep(_CODE_MAP_WARM_GAP_S)
    return out


def _code_map_warm_on_start_enabled() -> bool:
    """Off: the Code tree (the Map's picture, Settings › Experimental) builds
    only when its tab is opened, never at boot or session start (OD-82).
    ``MINDFLOCK_CODE_MAP_WARM=1`` brings the boot warm-up back for a
    developer who wants it; it is always off under pytest."""
    if os.environ.get("MINDFLOCK_CODE_MAP_WARM", "0") != "1":
        return False
    return not _restart._under_pytest()


async def _code_map_warm_on_start() -> None:
    """Boot: wait out the quiet window (and the revive sweep's start), then
    warm every session's snapshot."""
    try:
        await asyncio.sleep(_CODE_MAP_WARM_DELAY_S)
        res = await asyncio.to_thread(_code_map_warm_all)
        if log.ErrorLog is not None and (res["warmed"] or res["partial"]):
            log.ErrorLog.Printf(
                "code map warmed for %d session(s)%s",
                res["warmed"],
                (
                    (" (partial: %s)" % ", ".join(res["partial"]))
                    if res["partial"]
                    else ""
                ),
            )
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001
        pass


def _child_fences(title: str) -> list:
    """The fences on ``title``'s workers — what the orchestrator's Map lists
    as "Workers' fences": ``[{"session", "only", "keep_out", "reason",
    "by", "last"?}]``; ``last`` = the newest change after the fence was set
    (``red_zones.fence_log``), and a live worker whose fence went is listed
    with empty paths and that ``last`` (*fence lifted by …: why*). Never
    raises."""
    out = []
    try:
        for c in _lineage.children_of(ENGINE.instances, title):
            child = ENGINE.instances.get(c)
            cwt = child.GetWorktreePath() if child is not None else ""
            if not cwt:
                continue
            tname = tmux.to_mindflock_tmux_name(c)
            f = _red_zones.session_fence(cwt, tname)
            log = [
                r
                for r in _red_zones.fence_log(cwt, tname, 5)
                # "ended" belongs to an earlier session that had this name
                if r.get("event") not in ("set", "ended")
            ]
            if not f and not log:
                continue
            row = {
                "session": c,
                "only": [z.get("pattern") for z in (f or {}).get("green") or []],
                "keep_out": [z.get("pattern") for z in (f or {}).get("red") or []],
                "reason": (f or {}).get("reason") or "",
                "by": (f or {}).get("by") or "",
            }
            if log:
                row["last"] = log[-1]
            out.append(row)
    except Exception:  # noqa: BLE001
        return out
    return out


@app.get("/api/instances/{title}/code-map/live")
async def instance_code_map_live(title: str, since: float = 0.0) -> JSONResponse:
    """The Map's 2-second poll: change set, the tool feed since ``since``
    (paths worktree-relative), the agent's current plan and off-plan edits,
    zones (waived included, flagged), breaches, guard state (``detail`` is
    an explanatory sentence for the pill's tooltip), activity, and other
    sessions' recent edits on the same repo. ``fingerprint`` moves when the
    snapshot (``GET /code-map``) is worth refetching. ``ci`` = the worktree's
    filesystem is case-insensitive: the hook matches zones with IGNORECASE
    there, so the Map's zone matchers must too."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err

    def _build() -> dict:
        now = time.time()
        repo_id, repo = _rz_repo(wt)
        tmux_name = tmux.to_mindflock_tmux_name(title)
        zones = _red_zones.effective_zones(wt, repo_id)
        # This session's own fence (an orchestrator set it): drawn and
        # classified like zones, scope "session", locked.
        zones = zones + _red_zones.session_fence_zones(
            _red_zones.session_fence(wt, tmux_name) or {}
        )
        ci = _red_zone_monitor.root_ci(wt)
        doc = _rz_doc(wt, repo_id, zones, ci)
        enforced_n = len(doc["red"]) + len(doc["green"])
        changed = _code_map.changed_files(inst, wt)
        records = _code_map.read_feed(tmux_name, 0.0, 500)
        plan = _code_map.current_plan(inst, tmux_name, wt, records)
        if doc["mode"] and isinstance(plan, dict):
            # Plan items outside the scope (or in a red zone) are flagged
            # every poll — the scope can change after the plan was written.
            items = []
            for it in plan.get("items") or []:
                if isinstance(it, dict) and it.get("path"):
                    v = _red_zones.classify(it["path"], None, doc, ci)
                    it = dict(it)
                    if v == "outside":
                        it["outside"] = True
                    elif v == "blocked":
                        it["blocked"] = True
                items.append(it)
            plan = dict(plan, items=items)
        prov = providers.resolve(getattr(inst, "Program", "") or "")
        try:
            plan_supported = bool(prov.plan_supported())
        except Exception:  # noqa: BLE001
            plan_supported = False
        return {
            "now": now,
            # After changed_files: its `add -N` is part of the state this
            # fingerprint describes, so the next snapshot read agrees with it.
            "fingerprint": _code_map_fp(inst, wt, zones),
            "repo": repo,
            "changed": changed,
            "feed": [
                _feed_out(r, wt, doc)
                for r in records
                if float(r.get("ts") or 0) > since
            ][-300:],
            "plan": plan,
            "off_plan": _code_map.off_plan(plan, changed, records, wt=wt),
            "zones": zones,
            "breaches": _live_breaches(inst, wt, changed, doc, ci),
            "guard": _red_zone_monitor.guard_info(title, inst, enforced_n, doc["mode"]),
            "mode": doc["mode"],
            "exempt": doc["exempt"],
            "companions": [
                {"pattern": c["pattern"], "re": c["re"], "source": c.get("source")}
                for c in doc["companions"]
            ],
            "companion_files": [
                c["pattern"][1:]
                for c in doc["companions"]
                if c.get("source") == "tests"
            ],
            "activity": _snapshot_activity(title),
            "plan_supported": plan_supported,
            "ci": ci,
            "others": _code_map.others(inst, repo_id, 0.0),
            "fences": _child_fences(title),
        }

    try:
        return JSONResponse(await asyncio.to_thread(_build))
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)


# --------------------------------------------------------------------------- #
# Code Map file view + search. The analysis — per-file outlines, the file
# view and search — lives in core.code_outline and is keyed on the worktree's
# content fingerprint, so these routes are plain reads: git gate, worktree
# check, off the event loop (the first call on a big repo builds the index for
# a few seconds), and a bad ``path`` (absolute / ``..`` / not a file) is a
# 400, not a 500.
# --------------------------------------------------------------------------- #
async def _atlas_call(title: str, fn, *args) -> JSONResponse:
    """Run ``fn(inst, wt, *args)`` for ``title``'s worktree off the loop."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    try:
        return JSONResponse(await asyncio.to_thread(fn, inst, wt, *args))
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=500)


@app.get("/api/instances/{title}/code-map/file")
async def instance_code_map_file(title: str, path: str = "") -> JSONResponse:
    """The file view: detailed outline, imports, entry points, used-by and
    what changed vs the session's fork point (``code_outline.file_view``).
    400 for an absolute / ``..`` / escaping / missing path."""
    return await _atlas_call(title, _code_outline.file_view, path)


@app.get("/api/instances/{title}/code-map/search")
async def instance_code_map_search(
    title: str, q: str = "", limit: int = 40
) -> JSONResponse:
    """Files, folders, symbols and routes matching ``q`` (camel/snake-aware,
    ranked; ``code_outline.search``)."""
    return await _atlas_call(title, lambda inst, wt: _code_outline.search(wt, q, limit))


def _told_body(told, reason) -> dict:
    body = {"ok": told is not False, "told": told}
    if reason:
        body["reason"] = reason
    return body


@app.post("/api/instances/{title}/code-map/ask-plan")
async def instance_code_map_ask_plan(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Ask the agent for its file plan: ``{"mode": "plan"}`` (before it starts)
    or ``"remaining"`` (mid-flight: what it changed + what it still intends).
    Typed when the agent is idle, QUEUED while it works or waits on a prompt —
    ``{"ok", "told": "sent"|"queued"|false, "reason"?}``; never reboots it."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    mode = str((payload or {}).get("mode") or "plan")
    if mode not in ("plan", "remaining"):
        return JSONResponse(
            {"error": "mode must be plan or remaining"}, status_code=400
        )
    text = _red_zones.PLAN_PROMPT if mode == "plan" else _red_zones.REMAINING_PROMPT
    told, reason = await asyncio.to_thread(lambda: _deliver_to_agent(inst, title, text))
    return JSONResponse(_told_body(told, reason))


def _plan_scope_patterns(inst, title: str, wt: str) -> list:
    """Anchored green patterns for the agent's current plan: an existing
    file or dir → its exact path; a NEW file → its parent directory (the
    agent must be able to create it; a new file at the root → itself).
    Every path is :func:`red_zones.glob_escape`-d — it is literal."""
    tmux_name = tmux.to_mindflock_tmux_name(title)
    records = _code_map.read_feed(tmux_name, 0.0, 500)
    plan = _code_map.current_plan(inst, tmux_name, wt, records)
    out: list = []
    for it in (plan or {}).get("items") or []:
        rel = str((it or {}).get("path") or "").strip().strip("/")
        if not rel or rel.startswith("..") or os.path.isabs(rel):
            continue
        abs_p = os.path.join(wt, rel)
        # Literal paths: glob-escaped, or `app/[slug]/page.tsx` would be a
        # character class that misses the planned file itself.
        esc = _red_zones.glob_escape
        if os.path.exists(abs_p) or not it.get("new"):
            pat = "/" + esc(rel)
        else:
            parent = os.path.dirname(rel)
            pat = ("/" + esc(parent) + "/") if parent else ("/" + esc(rel))
        try:
            _red_zones.normalize_pattern(pat)
        except ValueError:
            continue
        if pat not in out:
            out.append(pat)
    return out


@app.post("/api/instances/{title}/code-map/go")
async def instance_code_map_go(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """The plan loop's **Go**: one message that green-lights the plan and names
    the zones staged during review (``{"zone_ids": [...]}`` — ids of this
    worktree's effective zones; unknown/waived ids are ignored).

    ``{"scope_to_plan": true}`` is **Go — only the planned files**: every
    plan item becomes an anchored worktree GREEN zone (exact paths; the
    parent dir of a new file), files already changed outside that scope are
    exempted, the guard is synced, and the go message names the scope. The
    answer then also carries ``zones`` (the created green zones) and
    ``exempt``; 409 when the plan names no usable path."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "the code-map go (it writes guard files)")
    if peer_err is not None:
        return peer_err
    p = payload or {}
    ids = [str(i) for i in (p.get("zone_ids") or []) if i]
    scope_to_plan = bool(p.get("scope_to_plan"))

    def _go():
        repo_id, _repo = _rz_repo(wt)
        by_id = {
            z["id"]: z
            for z in _red_zones.effective_zones(wt, repo_id)
            if not z.get("waived")
        }
        chosen = [by_id[i] for i in dict.fromkeys(ids) if i in by_id]
        created: list = []
        exempt: list = []
        if scope_to_plan:
            pats = _plan_scope_patterns(inst, title, wt)
            if not pats:
                return None
            ci = _red_zone_monitor.root_ci(wt)
            old_doc = _rz_doc(wt, repo_id, ci=ci)
            with _red_zone_monitor.route_write():
                for pat in pats:
                    try:
                        created.append(
                            _red_zones.add_zone(
                                "worktree",
                                os.path.realpath(wt),
                                pat,
                                # Unnamed on purpose: the agent's deny reason
                                # and the UI name a zone by its name, and
                                # "planned" x N says nothing; the path does.
                                note="from the plan (Go — only the planned files)",
                                repo_id=repo_id,
                                kind="green",
                            )
                        )
                    except (ValueError, LookupError):
                        continue  # a red zone on the same path wins
                new_doc = _rz_doc(wt, repo_id, ci=ci)
                exempt, _n = _rz_green_exempt(inst, wt, old_doc, new_doc)
            _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        msg = _red_zones.go_message(chosen, scope=created or None, hard=_rz_hard(inst))
        told, reason = _deliver_to_agent(inst, title, msg)
        if told is not False:
            _red_zone_monitor.note_go(title)  # the row's "plan · n" goes out
        return told, reason, created, exempt

    res = await asyncio.to_thread(_go)
    if res is None:
        return JSONResponse(
            {"error": "the plan names no file to scope the session to"},
            status_code=409,
        )
    told, reason, created, exempt = res
    body = _told_body(told, reason)
    if scope_to_plan:
        body["zones"] = created
        body["exempt"] = exempt
    return JSONResponse(body)


@app.get("/api/instances/{title}/red-zones")
async def instance_red_zones(title: str) -> JSONResponse:
    """This worktree's effective zones (repo + worktree scope; waived repo zones
    included and flagged; green ones ``kind: "green"``), its repo's Plan-first
    flag, the zone ``mode``, the green exemption set and the companion rules
    in force."""
    if not git_available():
        return _no_git_response()
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err

    def _read():
        repo_id, repo = _rz_repo(wt)
        zones = _red_zones.effective_zones(wt, repo_id)
        doc = _rz_doc(wt, repo_id, zones)
        return {
            "repo": repo,
            "plan_first": _red_zones.plan_first(repo_id),
            "zones": zones,
            "mode": doc["mode"],
            "exempt": doc["exempt"],
            "companions": _red_zones.companions_config(repo_id),
            "sessions_here": _sessions_on_worktree(wt),
            # The repo's committed zones (.mindflock/zones.toml in this
            # worktree) as the file has them — the Zones dialog's "Shared
            # with the repo" section; `zones` above already enforces them.
            **_shared_zones_body(wt),
        }

    return JSONResponse(await asyncio.to_thread(_read))


@app.get("/api/instances/{title}/shared-zones")
async def instance_shared_zones(title: str) -> JSONResponse:
    """The repo's committed zones as this session's worktree has them
    (``.mindflock/zones.toml``, so they follow its branch)."""
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    return JSONResponse(await asyncio.to_thread(_shared_zones_body, wt))


@app.post("/api/instances/{title}/shared-zones")
async def instance_shared_zones_add(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """ "Add to repo": ``{"pattern", "kind": "red"|"green", "note", "name"}``
    appended to ``.mindflock/zones.toml`` in THIS session's worktree — the
    file rides the session's branch, so teammates get the zone when it merges.
    Nothing is committed here. ``author`` = the person's name, ``added`` =
    today. Repo policy, so the owner only (``auth.may_configure``, 403); 400
    on a bad pattern or an unusable file, 409 when the pattern is already the
    other kind there. Answers the shared-zones body + ``zone`` / ``created``,
    after re-syncing the guard so the zone reaches the next tool call."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    payload = payload if isinstance(payload, dict) else {}

    def _add():
        zone, created = _repo_zones.add(
            wt,
            str(payload.get("pattern") or ""),
            kind=str(payload.get("kind") or "red"),
            note=str(payload.get("note") or ""),
            name=str(payload.get("name") or ""),
            author=_shared_zone_author(),
        )
        repo_id, _repo = _rz_repo(wt)
        _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        return {"zone": zone, "created": created, **_shared_zones_body(wt)}

    try:
        body = await asyncio.to_thread(_add)
    except _red_zones.ZoneConflict as err2:
        return JSONResponse({"error": str(err2)}, status_code=409)
    except (ValueError, OSError) as err2:
        return JSONResponse({"error": str(err2)}, status_code=400)
    return JSONResponse(body)


@app.post("/api/instances/{title}/shared-zones/remove")
async def instance_shared_zones_remove(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"id"}`` — take one shared zone out of this worktree's
    ``.mindflock/zones.toml`` (its block only; every other byte stays). The
    owner only (403); 404 when it isn't there, 400 when the file is
    unusable."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    zid = str((payload or {}).get("id") or "").strip()

    def _rm():
        gone = _repo_zones.remove(wt, zid)
        if gone is None:
            return None
        repo_id, _repo = _rz_repo(wt)
        _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        return {"zone": gone, **_shared_zones_body(wt)}

    try:
        body = await asyncio.to_thread(_rm)
    except (ValueError, OSError) as err2:
        return JSONResponse({"error": str(err2)}, status_code=400)
    if body is None:
        return JSONResponse({"error": "unknown shared zone: %s" % zid}, status_code=404)
    return JSONResponse(body)


@app.post("/api/instances/{title}/red-zones")
async def instance_red_zones_add(
    title: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Add a zone from a session: ``{"pattern", "name", "note", "kind":
    "red"|"green", "scope": "repo"|"worktree", "tell_agent", "exempt"}``.

    RED (default): as v2 — the guard files it reaches are synced before this
    returns, so the agent's very next tool call is checked against it; files
    already changed inside it come back as ``already_changed`` and are
    recorded as pre-existing (never announced as a fresh breach).

    GREEN ("only here"): worktree scope only (``scope: "repo"`` → 400; the
    default scope is the worktree). Every path already changed outside the
    new scope is EXEMPT by default (``"exempt": false`` = treat them as
    breaches) — ``exempt`` / ``committed_outside`` in the answer. The same
    pattern as both kinds → 409. ``tell_agent`` sends the notice (queued
    mid-turn); a green notice never says "revert".

    A REPO-scope zone reaches every worktree of the repo (and settings sync
    spreads it), so it is the owner's only (``auth.may_configure``, 403) —
    as on ``POST /api/red-zones``; a worktree zone is part of driving this
    session."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    p = payload or {}
    pattern = str(p.get("pattern") or "")
    kind = str(p.get("kind") or "red")
    if kind not in ("red", "green"):
        return JSONResponse({"error": "kind must be 'red' or 'green'"}, status_code=400)
    scope = str(p.get("scope") or ("worktree" if kind == "green" else "repo"))
    if scope not in ("repo", "worktree"):
        return JSONResponse(
            {"error": "scope must be 'repo' or 'worktree'"}, status_code=400
        )
    if scope == "repo" and not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if kind == "green" and scope != "worktree":
        return JSONResponse(
            {
                "error": "green zones are worktree-scope only — they scope a task, "
                "not the repo (a repo-wide one would leak into every session of it)"
            },
            status_code=400,
        )
    want_exempt = p.get("exempt", True) is not False

    def _add():
        repo_id, repo = _rz_repo(wt)
        if scope == "repo" and not repo_id:
            raise LookupError(
                "couldn't identify this repo (git failed) — try again, or add "
                "the zone to this worktree only"
            )
        ci = _red_zone_monitor.root_ci(wt)
        old_doc = _rz_doc(wt, repo_id, ci=ci) if kind == "green" else None
        with _red_zone_monitor.route_write():
            zone = _red_zones.add_zone(
                scope,
                repo_id if scope == "repo" else os.path.realpath(wt),
                pattern,
                name=str(p.get("name") or ""),
                note=str(p.get("note") or ""),
                label=(repo or {}).get("label", ""),
                repo_id=repo_id,
                kind=kind,
            )
            exempt, committed_outside = [], 0
            if kind == "green" and want_exempt:
                new_doc = _rz_doc(wt, repo_id, ci=ci)
                exempt, committed_outside = _rz_green_exempt(inst, wt, old_doc, new_doc)
        already: list = []
        if kind == "red":
            already = _code_map.changed_matching(
                inst, wt, _red_zones.compile_pattern(zone["pattern"])
            )
            _red_zone_monitor.seed_breaches(wt, already)
        if scope == "repo":
            targets = _live_repo_roots(repo_id, wt)
        else:
            targets = [(os.path.realpath(wt), wt)]
        _red_zone_monitor.resync(targets, repo_id)
        zones = _red_zones.effective_zones(wt, repo_id)
        green = [z for z in zones if z.get("kind") == "green"]
        return zone, zones, already, exempt, committed_outside, green

    try:
        zone, zones, already, exempt, committed_outside, green = (
            await asyncio.to_thread(_add)
        )
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except LookupError as err:  # incl. ZoneConflict (same pattern, other kind)
        return JSONResponse({"error": str(err)}, status_code=409)
    told, reason = False, None
    if p.get("tell_agent"):
        msg = _red_zones.zone_added_message(
            dict(zone, kind=kind), hard=_rz_hard(inst), green=green
        )
        told, reason = await asyncio.to_thread(
            lambda: _deliver_to_agent(inst, title, msg)
        )
    body = {
        "ok": True,
        "zone": dict(zone, kind=kind),
        "zones": zones,
        "told": told,
        "already_changed": already,
    }
    if kind == "green":
        body["exempt"] = exempt
        body["committed_outside"] = committed_outside
    if reason:
        body["reason"] = reason
    return JSONResponse(body)


@app.post("/api/instances/{title}/red-zones/allow")
async def instance_red_zones_allow(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """**Allow this file** on a green-zone scope request: ``{"path"}`` →
    an anchored worktree green zone for exactly that path, synced now, and
    the agent told it may edit it (``tell_agent: false`` to skip). 409 when
    the worktree has no green scope (a first green zone would suddenly
    scope the whole session to one file) or a red zone covers the path
    (red wins); 400 for an absolute / ``..`` path, and for a folder (its
    pattern would allow everything under it, and the answer says "this
    file")."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    p = payload or {}
    rel = _clean_rel_arg(p.get("path"))
    if rel is None:
        return JSONResponse({"error": "path must be repo-relative"}, status_code=400)
    if await asyncio.to_thread(os.path.isdir, os.path.join(wt, rel)):
        return JSONResponse(
            {
                "error": "%s is a folder: Allow this file takes one file. Add a "
                "green zone for the folder in its zones if it should have all of it"
                % rel
            },
            status_code=400,
        )

    def _allow():
        repo_id, _repo = _rz_repo(wt)
        ci = _red_zone_monitor.root_ci(wt)
        doc = _rz_doc(wt, repo_id, ci=ci)
        if not doc["green"]:
            return 409, "this worktree has no green zones — nothing to allow", None
        if _red_zones.classify(rel, None, doc, ci) == "blocked":
            return 409, "%s is in a red zone — remove that zone first" % rel, None
        with _red_zone_monitor.route_write():
            zone = _red_zones.add_zone(
                "worktree",
                os.path.realpath(wt),
                "/" + _red_zones.glob_escape(rel),  # exactly this path
                note="allowed from a scope request",
                repo_id=repo_id,
                kind="green",
            )
        _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        return 200, zone, _red_zones.effective_zones(wt, repo_id)

    try:
        status, zone, zones = await asyncio.to_thread(_allow)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except LookupError as err:
        return JSONResponse({"error": str(err)}, status_code=409)
    if status != 200:
        return JSONResponse({"error": zone}, status_code=status)
    told, reason = False, None
    if p.get("tell_agent", True) is not False:
        msg = (
            "MindFlock: the user allowed `%s` — you may now edit it (it is part "
            "of your green-zone scope)." % rel
        )
        told, reason = await asyncio.to_thread(
            lambda: _deliver_to_agent(inst, title, msg)
        )
    body = {"ok": True, "zone": dict(zone, kind="green"), "zones": zones, "told": told}
    if reason:
        body["reason"] = reason
    return JSONResponse(body)


@app.post("/api/instances/{title}/red-zones/exempt")
async def instance_red_zones_exempt(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """The green exemption choice: ``{"exempt": false, "paths"?: [...]}`` =
    "Treat as breaches" (drop those / all exemptions); ``{"exempt": true,
    "paths": [...]}`` = exempt those paths at their current content.
    Answers ``{"ok", "exempt": {rel: sha}}``."""
    if not git_available():
        return _no_git_response()
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    p = payload or {}
    raw = p.get("paths")
    paths = None
    if raw is not None:
        if not isinstance(raw, list):
            return JSONResponse({"error": "paths must be a list"}, status_code=400)
        paths = [r for r in (_clean_rel_arg(x) for x in raw) if r]

    def _set():
        repo_id, _repo = _rz_repo(wt)
        with _red_zone_monitor.route_write():
            if p.get("exempt", True) is False:
                left = _red_zones.drop_green_exempt(wt, paths)
            else:
                blobs = _rz_exempt_ids(os.path.realpath(wt), paths or [])
                left = _red_zones.set_green_exempt(wt, blobs)
        _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        return left

    return JSONResponse({"ok": True, "exempt": await asyncio.to_thread(_set)})


@app.post("/api/instances/{title}/red-zones/preview")
async def instance_red_zones_preview(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Dry run a pattern over this worktree (nothing is saved): ``{"re",
    "count", "sample", "ignored_count", "changed", "truncated"}``; 400 for a
    pattern that could never be a zone.

    ``"kind": "green"`` adds what a SCOPE needs to be checked against:
    ``writable_files`` (files it covers), ``changed_outside`` (changed paths
    that would be outside the scope with it added), ``committed_outside``
    (how many of those are committed), ``roots`` (the distinct top paths it
    matches — an unanchored ``tests`` matching ``tests/`` AND
    ``backend/tests/`` shows both), ``unanchored`` + ``anchored`` (the
    anchored twin, offered when it matches exactly one root) and
    ``warnings``."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    pattern = str((payload or {}).get("pattern") or "")
    kind = str((payload or {}).get("kind") or "red")
    try:
        res = await asyncio.to_thread(_code_map.preview, wt, pattern, inst)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if kind == "green":
        try:
            res = dict(res)
            res.update(await asyncio.to_thread(_green_preview, inst, wt, pattern, res))
        except Exception as err:  # noqa: BLE001 — the base preview still stands
            res.setdefault("warnings", []).append("green check failed: %s" % err)
    return JSONResponse(res)


@app.delete("/api/instances/{title}/red-zones/{zone_id}")
async def instance_red_zones_delete(
    title: str, zone_id: str, request: Request, tell_agent: Optional[bool] = None
) -> JSONResponse:
    """Remove a zone (whatever its scope) and re-sync the guards it reached.
    Removing a GREEN zone narrows the scope: work already done inside it is
    exempted (it was legitimate), and the agent is told (``?tell_agent=0``
    to skip). A red removal never messages the agent (as in v2).

    Only a zone scoped to THIS session's worktree is part of driving the
    session; any other (a repo zone, another worktree's) is the owner's only
    (``auth.may_configure``, 403)."""
    if not git_available():
        return _no_git_response()
    inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    where = await asyncio.to_thread(_red_zones.find_zone, zone_id)
    if where is None:
        return JSONResponse({"error": "unknown zone: %s" % zone_id}, status_code=404)
    own = where["scope"] == "worktree" and os.path.realpath(
        where["owner"]
    ) == os.path.realpath(wt)
    if not own and not await _auth.may_configure(request.scope):
        return _auth.configure_refused()

    def _del():
        repo_id, _repo = _rz_repo(wt)
        ci = _red_zone_monitor.root_ci(wt)
        old_doc = _rz_doc(wt, repo_id, ci=ci)
        with _red_zone_monitor.route_write():
            res = _red_zones.remove_zone(zone_id)
            if res is not None and res.get("kind") == "green":
                new_doc = _rz_doc(wt, repo_id, ci=ci)
                if new_doc["green"]:
                    _rz_green_exempt(inst, wt, old_doc, new_doc)
        if res is None:
            return None
        _rz_resync_after(res, wt)
        return res, _red_zones.effective_zones(wt, repo_id)

    out = await asyncio.to_thread(_del)
    if out is None:
        return JSONResponse({"error": "unknown zone: %s" % zone_id}, status_code=404)
    res, zones = out
    green = [z for z in zones if z.get("kind") == "green"]
    told = False
    tell = tell_agent if tell_agent is not None else res.get("kind") == "green"
    body: dict = {"ok": True, "zones": zones}
    if tell and res.get("kind") == "green":
        msg = _red_zones.green_scope_message(res["zone"], green, hard=_rz_hard(inst))
        told, reason = await asyncio.to_thread(
            lambda: _deliver_to_agent(inst, title, msg)
        )
        if reason:
            body["reason"] = reason
    body["told"] = told
    return JSONResponse(body)


@app.post("/api/instances/{title}/red-zones/{zone_id}/waive")
async def instance_red_zones_waive(
    title: str, zone_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Waive ("Allow here") — or un-waive, ``{"waived": false}`` — a REPO zone
    for this worktree only — shown on the map, not enforced here. A worktree zone
    is simply removed instead (400)."""
    if not git_available():
        return _no_git_response()
    _inst, wt, err = _wt_or_409(title)
    if err is not None:
        return err
    waived = bool((payload or {}).get("waived", True))

    def _waive():
        repo_id, _repo = _rz_repo(wt)
        zone = next(
            (
                z
                for z in _red_zones.effective_zones(wt, repo_id)
                if z.get("id") == zone_id
            ),
            None,
        )
        if zone is None:
            return 404, None
        if zone.get("scope") != "repo":
            return 400, None
        with _red_zone_monitor.route_write():
            _red_zones.set_waiver(wt, zone_id, waived)
        _red_zone_monitor.resync([(os.path.realpath(wt), wt)], repo_id)
        return 200, _red_zones.effective_zones(wt, repo_id)

    status, zones = await asyncio.to_thread(_waive)
    if status == 404:
        return JSONResponse({"error": "unknown zone: %s" % zone_id}, status_code=404)
    if status == 400:
        return JSONResponse(
            {"error": "only repo zones can be waived — remove a worktree zone"},
            status_code=400,
        )
    return JSONResponse({"ok": True, "zones": zones})


@app.get("/api/red-zones")
async def red_zones_all() -> JSONResponse:
    """Every repo's zones + Plan-first flag, for Red zones… (outside sessions)."""
    return JSONResponse({"repos": await asyncio.to_thread(_red_zones.all_repos)})


@app.post("/api/red-zones")
async def red_zones_add(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Add a REPO zone by repo id (``{"repo_id", "pattern", "name", "note",
    "label"}``) and re-sync every live worktree of that repo.

    The repo-scope routes here change what agents may edit in every worktree
    of the repo, and settings sync spreads them: the owner's only
    (``auth.may_configure``). A session's own zones (``/api/instances/…``)
    are part of driving that session."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    p = payload or {}
    repo_id = str(p.get("repo_id") or "").strip()
    if not repo_id:
        return JSONResponse({"error": "repo_id is required"}, status_code=400)
    if str(p.get("kind") or "red") != "red":
        return JSONResponse(
            {
                "error": "green zones are worktree-scope only — add one from the "
                "session's Map, not for the whole repo"
            },
            status_code=400,
        )

    def _add():
        with _red_zone_monitor.route_write():
            zone = _red_zones.add_zone(
                "repo",
                repo_id,
                str(p.get("pattern") or ""),
                name=str(p.get("name") or ""),
                note=str(p.get("note") or ""),
                label=str(p.get("label") or ""),
            )
        _red_zone_monitor.resync(_live_repo_roots(repo_id), repo_id)
        return zone, _red_zones.all_repos()

    try:
        zone, repos = await asyncio.to_thread(_add)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except LookupError as err:  # ZoneConflict: already green in a worktree
        return JSONResponse({"error": str(err)}, status_code=409)
    return JSONResponse({"ok": True, "zone": zone, "repos": repos})


@app.get("/api/red-zones/companions")
async def red_zones_companions(repo_id: str = "") -> JSONResponse:
    """A repo's companion patterns — "derived outputs" an agent may write
    outside its green scope (a built bundle, generated clients) — plus the
    built-in defaults (lockfiles, snapshots) for display."""
    rid = str(repo_id or "").strip()
    if not rid:
        return JSONResponse({"error": "repo_id is required"}, status_code=400)
    pats = await asyncio.to_thread(_red_zones.companions_config, rid)
    return JSONResponse(
        {
            "repo_id": rid,
            "patterns": pats,
            "defaults": list(_red_zones.DEFAULT_COMPANIONS),
        }
    )


@app.put("/api/red-zones/companions")
async def red_zones_companions_set(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Replace a repo's companion patterns: ``{"repo_id", "patterns": [...],
    "label"?}``. 400 on a missing repo id or any invalid pattern (nothing is
    saved). Live worktrees of the repo are re-synced at once."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    p = payload or {}
    rid = str(p.get("repo_id") or "").strip()
    pats = p.get("patterns")
    if not rid:
        return JSONResponse({"error": "repo_id is required"}, status_code=400)
    if not isinstance(pats, list) or not all(isinstance(x, str) for x in pats):
        return JSONResponse(
            {"error": "patterns must be a list of strings"}, status_code=400
        )

    def _set():
        with _red_zone_monitor.route_write():
            out = _red_zones.set_companions(rid, pats, label=str(p.get("label") or ""))
        _red_zone_monitor.resync(_live_repo_roots(rid), rid)
        return out

    try:
        stored = await asyncio.to_thread(_set)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    return JSONResponse(
        {
            "ok": True,
            "repo_id": rid,
            "patterns": stored,
            "defaults": list(_red_zones.DEFAULT_COMPANIONS),
        }
    )


@app.post("/api/red-zones/plan-first")
async def red_zones_plan_first(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Turn a repo's Plan-first flag on/off: its intake sessions (tickets,
    issues, PR reviews) open with the plan-first instruction."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    p = payload or {}
    repo_id = str(p.get("repo_id") or "").strip()
    if not repo_id:
        return JSONResponse({"error": "repo_id is required"}, status_code=400)

    def _set():
        with _red_zone_monitor.route_write():
            _red_zones.set_plan_first(
                repo_id, bool(p.get("on")), label=str(p.get("label") or "")
            )
        return _red_zones.all_repos()

    return JSONResponse({"ok": True, "repos": await asyncio.to_thread(_set)})


@app.delete("/api/red-zones/{zone_id}")
async def red_zones_delete(zone_id: str, request: Request) -> JSONResponse:
    """Remove a zone by id (any scope) and re-sync the guards it reached."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()

    def _del():
        with _red_zone_monitor.route_write():
            res = _red_zones.remove_zone(zone_id)
        if res is None:
            return None
        _rz_resync_after(res)
        return _red_zones.all_repos()

    repos = await asyncio.to_thread(_del)
    if repos is None:
        return JSONResponse({"error": "unknown zone: %s" % zone_id}, status_code=404)
    return JSONResponse({"ok": True, "repos": repos})


# --------------------------------------------------------------------------- #
# Send a message to an agent + the per-session prompt queue (M-series).
#
# ``/send`` is the one-off primitive: type a message into an agent window and
# submit it — independent of the ticket-ingestion pipeline, so you can kick a
# fresh session into motion (and start spending its token budget) with a single
# line. The queue endpoints build on the same send primitive: a FIFO the drain
# loop feeds in the background so a run keeps rolling across usage outages.
# --------------------------------------------------------------------------- #
def _agent_session_ready(inst, title: str):
    """Ensure the agent tmux session exists (rebooting a dead one), returning
    ``(name, error_or_None)``. Shared by the /send endpoint (instance_send) and
    the queue /send_now endpoint (post_queue_send_now); the drain loop calls
    _ensure_agent_session directly."""
    return _ensure_agent_session(inst, title)


#: Activities in which typing into the agent's window lands in the wrong place:
#: a clarify/permission prompt (the text would ANSWER it), the usage-limit menu
#: (it would pick a menu item), or a turn in progress (it would interleave with
#: the running turn). The message is queued instead and the drain delivers it
#: the moment the agent is idle.
_DELIVER_QUEUE_ACTIVITIES = ("clarify", "limit", "working")
_SEND_FAILED = "failed to send to agent session"


#: ``_deliver_to_agent``'s reason when a ``dialog_safe`` paste found the
#: agent on a prompt: an unsubmitted paste can't be queued (the drain would
#: submit it), so nothing happens and the caller says why.
_SEND_IN_DIALOG = "Answer its prompt first — typing now would answer the dialog"
#: ``_deliver_to_agent``'s reason when the agent was asleep and the text
#: could not wait on its queue (an unsubmitted paste, or a looping queue that
#: would re-send it forever): it is waking, and the caller sends again.
_SEND_WAKING = "It was asleep — waking it now; send again in a few seconds"


#: Set by ``/send`` for a guest's / relayed / shared-session prompt: if it
#: is queued, its hub references stay as typed when the drain sends it.
_HUB_NOHUB = contextvars.ContextVar("hub_nohub", default=False)


def _say_kw(say: bool, person: bool = False) -> dict:
    """``enqueue``'s ``say`` keyword, passed only when true: a queued text
    asks for a spoken reply only when its ``/send`` did. (And ``nohub`` when
    :data:`_HUB_NOHUB` says the sender may not use the hub; ``person`` for a
    person's own ``/send``, which pausing new turns never holds.)"""
    kw = {"say": True} if say else {}
    if person:
        kw["person"] = True
    if _HUB_NOHUB.get():
        kw["nohub"] = True
    return kw


def _deliver_to_sleeper(
    inst,
    title: str,
    text: str,
    *,
    boot: bool,
    submit: bool,
    say: bool = False,
    auto: bool = False,
):
    """``_deliver_to_agent`` for a SLEEPING session (core.sleep): wake it,
    then put the text on its prompt queue — at the front for a person's
    ``/send``, at the back for a MindFlock-composed message — because a CLI
    that is still booting loses whatever is typed at it. The wake opened the
    queue's boot grace, so the drain sends it once the CLI has drawn its
    prompt and settled idle. Not queueable (an unsubmitted paste; a looping
    queue, which would re-send it forever): it just wakes →
    ``(False, _SEND_WAKING)``. ``say`` rides the queue entry (armed when the
    drain types it).

    ``auto``: nobody asked for this wake (a Verify walk, a close notice, a
    fence notice), so it goes through the launch gate like a queued prompt's
    (``ensure_awake(auto=True)``). When the gate says wait for memory the
    text is still QUEUED — ``("queued", None)``: the wake runs when memory
    allows and the drain sends it then — never a failure."""
    _woke, err = _sleep.ensure_awake(
        inst,
        title,
        "a prompt was sent" if boot else "MindFlock sent it a message",
        auto=auto,
    )
    # A boot-sleeper (core.sleep REASON_SHUTDOWN) wakes only for a person: a
    # message MindFlock composed is QUEUED for it, like a held session's.
    waiting = (
        auto and err == _launch_gate.WAITING_FOR_MEMORY
    ) or err == _sleep.BOOT_WAITS
    if err is not None and not waiting:
        return False, err
    if not submit or _prompt_queue.get_state(title)["loop"]:
        return False, err if waiting else _SEND_WAKING
    try:
        _prompt_queue.enqueue(
            title,
            text,
            index=0 if boot else None,
            # A person's text goes first, but after a line that carries the
            # conversation on (a summary, a first task prompt).
            behind_carries=bool(boot),
            **_say_kw(say, person=boot and not auto),
        )
    except ValueError as qerr:
        return False, str(qerr)
    _emit_queue_changed(title)
    return "queued", None


def _deliver_to_agent(
    inst,
    title: str,
    text: str,
    *,
    boot: bool = False,
    submit: bool = True,
    dialog_safe: bool = False,
    say: bool = False,
    auto: bool = False,
):
    """Type ``text`` into ``title``'s agent → ``(told, reason)``.

    ``told`` is ``"sent"``, ``"queued"`` or ``False`` (with ``reason``).

    ``boot=True`` is ``/send``'s contract: (re)boot a dead agent session, then
    type unconditionally — the human at the send box is looking at the pane.
    ``boot=False`` is for messages MindFlock composes on a button press (the
    Code Map's plan/go/zone notices): it never reboots an agent (a message that
    silently relaunches a session the user closed is worse than "not running"),
    reports an over-budget session instead of 409ing, and QUEUES instead of
    typing while the agent is mid-turn or waiting on a prompt.

    ``dialog_safe`` (with ``boot=True``: ``/send``'s opt-in for the UI's own
    buttons) keeps ``/send``'s boot and its typing into a working agent, but
    re-probes the activity UNCACHED first — and checks the SCREEN for a
    dialog, which outranks the reading — and never types into a prompt or
    the usage-limit menu: a submitted message is queued instead (the drain
    delivers it once the agent is free), an unsubmitted paste is refused
    with :data:`_SEND_IN_DIALOG` (queueing it would submit it later). The
    browser's view of the agent lags by a poll or two; a digit or an Enter
    typed into a permission prompt approves it.

    A SLEEPING agent (core.sleep) is woken either way, and the text queued
    rather than typed into the booting CLI (:func:`_deliver_to_sleeper`).
    ``auto=True`` (a message no person sent — a Verify walk or close notice,
    a fence notice) makes that wake wait its turn in the launch gate.

    A PAUSED session is never typed into nor relaunched, either way:
    ``(False, PAUSED_REFUSED)`` — Resume starts its agent again.

    A session HELD OFFLINE (core.held) is never relaunched either: a
    submitted text is QUEUED (``("queued", None)`` — the drain sends it once
    a person's Start brings the agent back; ``/send`` answers that with 409
    ``{"held": true}``), anything else is ``(False, HELD_REFUSED)``.

    ``say`` (``/send``'s, for a submitted text) asks for THIS reply's
    ``Say:`` line (:func:`_voice_say`) at the last moment — right before the
    keystrokes, after every dialog/queue decision; a queued text carries it
    in its queue entry instead, and a failed send disarms it again.

    Blocking (tmux + an activity probe) — call it via ``asyncio.to_thread``.
    Every collaborator is read off this module so tests patch the server.
    """
    if getattr(inst, "Status", None) == Paused:
        return False, PAUSED_REFUSED
    say = bool(say and submit)
    if _held_down(title):
        if not submit or not str(text or "").strip():
            return False, HELD_REFUSED
        try:
            _prompt_queue.enqueue(title, text, **_say_kw(say, person=boot and not auto))
        except ValueError as err:
            return False, str(err)
        _emit_queue_changed(title)
        return "queued", None
    if _sleep.is_sleeping(title):
        if not boot and _budget_locked(title):
            return False, "over budget"
        return _deliver_to_sleeper(
            inst, title, text, boot=boot, submit=submit, say=say, auto=auto
        )
    if boot:
        name, err = _agent_session_ready(inst, title)
        if err is not None:
            return False, err
        if dialog_safe:
            try:
                activity = _agent_activity(inst, title)
            except Exception:  # noqa: BLE001 — unknown reads as "don't type blind"
                activity = "unknown"
            if (
                activity in _PB_DIALOG_ACTIVITIES
                or activity == "unknown"
                or _dialog_on_screen(inst, name)
            ):
                if not submit:
                    return False, _SEND_IN_DIALOG
                try:
                    _prompt_queue.enqueue(title, text, **_say_kw(say, person=not auto))
                except ValueError as err:
                    return False, str(err)
                _emit_queue_changed(title)
                return "queued", None
            # Words a person typed into the box and has not sent: typing a
            # message onto them and pressing Enter sent both as one prompt
            # (seen live: "…do not act on thisReply with just the word
            # two."). Queued instead; the drain waits behind those words, as
            # it does for any automatic typer. A paste (no Enter) joins them.
            if submit and str(text or "").strip() and _half_written(inst, title, name):
                try:
                    _prompt_queue.enqueue(title, text, **_say_kw(say, person=not auto))
                except ValueError as err:
                    return False, str(err)
                _emit_queue_changed(title)
                return "queued", None
    else:
        if _budget_locked(title):
            return False, "over budget"
        name = _live_session_name(tmux.to_mindflock_tmux_name(title))
        if name is None:
            return False, "the agent isn't running — open the session to start it"
        try:
            activity = _agent_activity(inst, title)
        except Exception:  # noqa: BLE001 — unknown reads as "don't type blind"
            activity = "working"
        if activity in _DELIVER_QUEUE_ACTIVITIES or _dialog_on_screen(inst, name):
            try:
                _prompt_queue.enqueue(title, text, **_say_kw(say))
            except ValueError as err:
                return False, str(err)
            _emit_queue_changed(title)
            return "queued", None
    # Only reachable from human surfaces (the send box, the palette, the
    # prompts dialog, the Map's buttons) — automation types via
    # _send_queued_item and the limit watcher, never through here.
    _note_human_input(title)
    # Typed into a dialog that is up (a send box that is not dialog_safe):
    # a submitted text's Enter answers it — the last answer is stamped.
    _note_pane_input(inst, title, text + ("\r" if submit else ""))
    typed = _voice_say(inst, title, text) if say else text
    # A hand edit saved in the file view since the agent's last prompt rides
    # in front of this one, in one line (core.hand_edits) — every CLI alike.
    told_edits = []
    if submit:
        typed, told_edits = _hand_edits.ride(title, typed)
    if not _send_to_agent(name, typed, submit):
        _hand_edits.put_back(title, told_edits)
        if say:
            _voice_say_cancel(title)
        return False, _SEND_FAILED
    # Sent, or UNCONFIRMED (never seen in the input box before the Enter —
    # core.send_outcome): recorded for the Queue tab, and left in this
    # thread's slot for /send, which says so; ``told`` stays "sent".
    _outcome = _send_outcome.take()
    _send_outcome.record(title, _outcome, "you", text)
    _send_outcome.note(_outcome)
    return "sent", None


def _held_down(title: str) -> bool:
    """Whether ``title`` is held offline (core.held) with no live agent — an
    agent that is up after all is typed into as usual (its hold is stale;
    ``_ensure_agent_session`` drops it). Blocking (one tmux read, only for a
    held session)."""
    if not _held.is_held(title):
        return False
    return _live_session_name(tmux.to_mindflock_tmux_name(title)) is None


#: ``_enter_on_agent``'s reason for a sleeping session: an Enter has no text
#: to queue, and the draft it would submit was typed into a CLI that is gone.
_ENTER_ASLEEP = "It is asleep — open it, then dictate again"
_ENTER_NOT_RUNNING = "the agent isn't running — open the session to start it"


def _enter_on_agent(inst, title: str, *, say: bool = False, extra: str = ""):
    """Press Enter on whatever is in ``title``'s input field → ``(told,
    reason)`` like :func:`_deliver_to_agent` (``told`` is ``"sent"`` or
    False). ``/send``'s ``{"enter": true}`` form: the desktop app types live
    dictation straight into the terminal over its own websocket, so the
    server never sees the draft — only the closing "submit".

    The checks of a ``dialog_safe`` send, minus everything that needs text:
    paused → :data:`PAUSED_REFUSED`; asleep or not running → refused, never
    queued nor booted (there is nothing to queue, and a fresh CLI has no
    draft); a dialog or the usage-limit menu on screen (or an unreadable
    activity) → :data:`_SEND_IN_DIALOG` with nothing pressed — an Enter
    there would answer it. ``say`` arms the one-shot ``Say:`` request
    (:func:`_voice_say` on an empty text: Claude's ``.next``, or the
    instruction typed after the draft for a hook-less CLI) right before the
    keystroke; the Enter is :func:`_send_to_agent`'s own, so a TUI sees a
    real Enter a beat after the last key. ``extra`` is typed after the draft
    first (Flock mode's request, :func:`_flock_suffix`). Blocking — call via
    ``asyncio.to_thread``."""
    if getattr(inst, "Status", None) == Paused:
        return False, PAUSED_REFUSED
    if _sleep.is_sleeping(title):
        return False, _ENTER_ASLEEP
    name = _live_session_name(tmux.to_mindflock_tmux_name(title))
    if name is None:
        return False, HELD_REFUSED if _held.is_held(title) else _ENTER_NOT_RUNNING
    try:
        activity = _agent_activity(inst, title)
    except Exception:  # noqa: BLE001 — unknown reads as "don't press blind"
        activity = "unknown"
    if (
        activity in _PB_DIALOG_ACTIVITIES
        or activity == "unknown"
        or _dialog_on_screen(inst, name)
    ):
        return False, _SEND_IN_DIALOG
    _note_human_input(title)
    typed = _voice_say(inst, title, extra) if say else extra
    if not _send_to_agent(name, typed, True):
        if say:
            _voice_say_cancel(title)
        return False, _SEND_FAILED
    return "sent", None


def _dialog_or_limit_on_screen(inst, name: str) -> bool:
    """:func:`_dialog_on_screen`'s verdict plus the usage-limit menu (its
    "❯ 1. …" options take a typed digit too), from ONE capture of ``name``'s
    visible screen. A capture that fails is no evidence (False), as there."""
    text, err = _agent_io.capture_screen(name)
    if err is not None or not text:
        return False
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "")
        probe = getattr(provider, "dialog_on_screen", None)
        if callable(probe) and probe(text):
            return True
    except Exception:  # noqa: BLE001 — an unresolvable CLI: still check the limit
        pass
    try:
        from backend.providers.usage_limits import is_limit_screen

        return is_limit_screen(text)
    except Exception:  # noqa: BLE001
        return False


def _dictate_on_agent(inst, title: str, text: str, erase: int):
    """One batch of a voice client's live dictation → ``(told, reason)``
    like :func:`_enter_on_agent`: take back ``erase`` characters, then type
    ``text`` (no Enter) — ``/send``'s ``{"voice": true, "submit": false,
    "erase": n}`` form, the desktop's every dictation keystroke.

    The voice gate, checked at send time against the SCREEN (the rows the
    client sees lag the 4 s state tick): a session in clarify, on the
    usage-limit menu, with an unreadable activity or with a dialog on
    screen (a sub-agent's prompt under a "working" row) gets nothing —
    neither the text nor a Backspace (it could act on the dialog) — and
    :data:`_SEND_IN_DIALOG`. Paused → :data:`PAUSED_REFUSED`; asleep or not
    running → refused, never booted (a fresh CLI has no draft to correct).
    Then one tmux call (``agent_io.send_dictation``). Blocking — call via
    ``asyncio.to_thread``."""
    if getattr(inst, "Status", None) == Paused:
        return False, PAUSED_REFUSED
    if _sleep.is_sleeping(title):
        return False, _ENTER_ASLEEP
    name = _live_session_name(tmux.to_mindflock_tmux_name(title))
    if name is None:
        return False, HELD_REFUSED if _held.is_held(title) else _ENTER_NOT_RUNNING
    # The reading is the memoized one (≤ _PROBE_TTL old): a fresh probe asks
    # Claude's `claude agents --json` (0.3-1 s), which stalled every other
    # dictation batch. What a fresh reading would add is caught by the
    # screen read below, taken at send time.
    try:
        activity = _agent_activity_cached(inst, title)
    except Exception:  # noqa: BLE001 — unknown reads as "don't type blind"
        activity = "unknown"
    if (
        activity in _PB_DIALOG_ACTIVITIES
        or activity == "unknown"
        or _dialog_or_limit_on_screen(inst, name)
    ):
        return False, _SEND_IN_DIALOG
    _note_human_input(title)
    if not _agent_io.send_dictation(name, erase, text):
        return False, _SEND_FAILED
    return "sent", None


def _driven_elsewhere(request, title: str, payload) -> Optional[JSONResponse]:
    """409 ``{"error": "driven by <name>", "driver"}`` when another person
    holds ``title``'s keyboard (core.ownership) — the gate on every route that
    types into the terminal for a person (``/send``, the prompt queue's add and
    Send now, ``/answer``). ``{"take": true}`` in the body takes the keyboard
    first; the driver themself (and anyone while nobody drives) passes. None
    to proceed — always for an in-process call (``request`` None: the
    server's own automation, never a person's keyboard)."""
    if request is None:
        return None
    person, device = _ownership.caller(request)
    want = isinstance(payload, dict) and payload.get("take") is True
    body = _ownership.gate(title, person, device, want=want)
    return None if body is None else JSONResponse(body, status_code=409)


@app.post("/api/instances/{title}/driver")
async def instance_driver(title: str, request: Request, payload: dict = None):
    """Take or release the session's keyboard (core.ownership).
    ``{"take": true}`` makes the caller's person the driver — anyone who can
    reach the session may; the previous driver is told by a
    ``session.driver_changed`` event. ``{"release": true}`` gives it up (409
    when someone else drives). → ``{owner, driver, driver_name, viewers,
    previous?}``; 404 unknown, 400 neither."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    payload = payload or {}
    person, device = _ownership.caller(request)
    if payload.get("take") is True:
        prev = _ownership.take(title, person, device)
        return JSONResponse({**_ownership.row_fields(title), "previous": prev})
    if payload.get("release") is True:
        cur = _ownership.driver(title)
        if cur and cur != person:
            body = _ownership.busy(title, person) or {"error": "not the driver"}
            return JSONResponse(body, status_code=409)
        _ownership.release(title, person)
        return JSONResponse(_ownership.row_fields(title))
    return JSONResponse(
        {"error": 'pass {"take": true} or {"release": true}'}, status_code=400
    )


@app.post("/api/instances/{title}/owner")
async def instance_owner(title: str, request: Request, payload: dict = None):
    """Give the session to another person: ``{"person": "<id>"}``. The owner
    otherwise never changes (it is the person the session was created for).
    The device owner's only (``auth.may_configure``, 403). → the presence
    fields; 404 unknown, 400 not a person id."""
    if not await _auth.may_configure(request.scope):
        return JSONResponse(
            {"error": "only this computer's owner can change a session's owner"},
            status_code=403,
        )
    if ENGINE.instances.get(title) is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    try:
        _ownership.set_owner(title, str((payload or {}).get("person") or ""))
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    return JSONResponse(_ownership.row_fields(title))


def repin_voice_hooks() -> int:
    """Re-pin the activity hooks of every live session whose CLI has a prompt
    hook (Claude), so a session launched by an older build picks up the hook
    that reads the standing ``say-all`` marker (Claude Code hot-reloads the
    file). Idempotent and best-effort; returns how many were re-pinned. Run
    when the marker is turned on, and at boot while it is on."""
    done = 0
    for title, inst in list(ENGINE.instances.items()):
        try:
            prov = providers.resolve(getattr(inst, "Program", "") or "")
            if not prov.voice_prompt_hook():
                continue
            wt = inst.GetWorktreePath() or ""
            if not wt:
                continue
            prov.install_activity_hooks(wt, tmux.to_mindflock_tmux_name(title))
            done += 1
        except Exception:  # noqa: BLE001 — one session's hooks never block the rest
            continue
    return done


def _voice_suffix(text: str) -> str:
    """``text`` with the voice instruction typed after it — how a CLI without
    a prompt hook (Codex, the config-driven ones) is asked for a ``Say:``
    line. Idempotent: a text that already ends with it is left alone."""
    if text.rstrip().endswith(_spoken.INSTRUCTION):
        return text
    return text.rstrip("\n") + "\n\n" + _spoken.INSTRUCTION


def _voice_say(inst, title: str, text: str) -> str:
    """Ask ``title``'s agent to end the reply to ``text`` with a ``Say:``
    line → the text to type. Called right before the keystrokes (the
    delivery, the queue drain, Send now) for a prompt sent with ``say:
    true`` — never at request time, so a queued prompt does not arm early.

    A CLI whose provider answers ``voice_prompt_hook()`` (Claude) gets the
    ONE-SHOT ``.next`` request its UserPromptSubmit hook consumes
    (``core.voice.arm_next``), after a re-pin of its hooks so a session
    launched by an older build (whose hook still reads only the sticky
    ``.on``) gets the hook that knows ``.next`` — Claude Code hot-reloads
    the file. Every other CLI, or an arm that fails, gets the instruction
    typed after the prompt (:func:`_voice_suffix`). Never raises: the prompt
    is never lost over the request."""
    try:
        prov = providers.resolve(getattr(inst, "Program", "") or "")
        if not prov.voice_prompt_hook():
            return _voice_suffix(text)
        name = tmux.to_mindflock_tmux_name(title)
        try:
            wt = inst.GetWorktreePath() or ""
            if wt:
                # Idempotent (the merge skips an unchanged file), best-effort.
                prov.install_activity_hooks(wt, name)
        except Exception:  # noqa: BLE001 — the hooks are enrichment
            pass
        try:
            _voice.arm_next(name)
        except OSError:
            return _voice_suffix(text)  # unarmable: say it in the prompt
        return text
    except Exception:  # noqa: BLE001 — never lose the prompt over the request
        return text


def _voice_say_cancel(title: str) -> None:
    """Undo :func:`_voice_say`'s arm after a send that never landed, so the
    request cannot ride the NEXT prompt. Never raises."""
    try:
        _voice.disarm_next(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001
        pass


def _flock_suffix(text: str, sticky: bool = False) -> str:
    """``text`` with Flock mode's words typed after it: the workers request
    (``core.flock_mode.request_text``) for a prompt that asked once, what the
    sticky mode adds to every prompt (``every_prompt_text``) when ``sticky``.
    Idempotent like :func:`_voice_suffix`."""
    req = _flock_mode.every_prompt_text() if sticky else _flock_mode.request_text()
    if not req or text.rstrip().endswith(req):
        return text
    return text.rstrip("\n") + "\n\n" + req


def _flock_typed(inst, title: str, one_shot: bool) -> bool:
    """Whether ``/send`` types the workers request after this prompt: the
    sticky Flock mode is on and the CLI has no prompt hook to inject it
    (``voice_prompt_hook``; Claude's hook prints the ``.flock`` file on every
    prompt itself), or the prompt asked once (``flock: true``) and the hook
    is not already doing it. Never raises."""
    sticky = _flock_on(title)
    if not (sticky or one_shot):
        return False
    try:
        prov = providers.resolve(getattr(inst, "Program", "") or "")
        hook = bool(prov.voice_prompt_hook())
    except Exception:  # noqa: BLE001 — unknown CLI: type it
        hook = False
    return not (hook and sticky)


@app.post("/api/instances/{title}/send")
async def instance_send(
    title: str, payload: dict, request: Request = None
) -> JSONResponse:
    """Send a single message to the session's agent window and (by default)
    submit it. Boots/resumes the agent session first if it isn't running, so a
    just-created session starts working from one call. ``submit=false`` types
    the text without pressing Enter (leave the user to review/edit).

    ``dialog_safe=true`` (the UI's Send now and every paste): re-check the
    agent's live activity first and never type into a prompt or the
    usage-limit menu — a submitted message is queued instead (→ ``{"sent":
    false, "queued": true, "submitted": false}``), an unsubmitted paste is
    409 ``{"in_dialog": true}`` with nothing typed. Words a person left
    unsent in the agent's box queue a submitted message too (typed onto
    them, its Enter sent both as one prompt); a paste still joins them.

    Another person holding the keyboard (core.ownership) is 409 ``{"error":
    "driven by <name>", "driver"}`` unless ``"take": true``. A paused session
    is 409 ``{"error": "session is paused — resume it first", "paused":
    true}``: nothing is typed and the agent is not relaunched.

    ``say=true`` (with ``submit``) asks for THIS reply's ``Say:`` line — the
    client decides per prompt (phone dictation yes, typing no): Claude's
    prompt hook gets a one-shot request armed right before the keystrokes,
    any other CLI the instruction typed after the text (:func:`_voice_say`).
    A queued message keeps it in its queue entry and is armed when the
    drain types it. Absent/false, or ``submit=false``: never asked for.

    ``flock=true`` (with ``submit``) asks THIS prompt for MindFlock workers:
    the workers request (``core.flock_mode``) is typed after the text. A
    session in Flock mode (``POST …/flock``) gets the mode's every-prompt
    words (by default: place the prompt — here, across workers, or as a
    separate session) without asking — injected by Claude's prompt hook,
    typed after the text for any other CLI (:func:`_flock_typed`). Applied before any queueing, so a
    queued prompt carries it in its text.

    ``{"enter": true}`` with NO (or empty) ``text``: press Enter on what is
    already in the input field — the desktop app types live dictation into
    the terminal itself, then submits through here so ``say`` is armed the
    same way (:func:`_enter_on_agent`). Always dialog-safe: a dialog or the
    usage-limit menu on screen is 409 ``{"in_dialog": true}`` with nothing
    pressed; asleep or not running is 409 (never queued, never booted);
    paused, over budget and driven-elsewhere as above. → ``{"sent": true,
    "submitted": true, "entered": true}``. ``enter`` with text, or with
    ``submit: false``, is 400.

    ``voice=true``: the text is a voice client's dictation (live typing is
    ``submit: false``) — it implies ``dialog_safe``, so a session in
    clarify, on the usage-limit menu, with an unreadable activity or with a
    dialog on its screen is 409 ``{"in_dialog": true}`` with nothing typed
    (a submitted voice message is queued, as any dialog-safe send). A
    whitespace-only ``text`` is allowed with ``submit: false`` (the space
    between two dictated words). Typing by a person (the terminal, the send
    box) never sets it and is unchanged.

    ``{"voice": true, "submit": false, "erase": n}``: one batch of live
    dictation — take back ``n`` characters (the BSpace key ×n), then type
    ``text`` (may be empty), in ONE tmux call (:func:`_dictate_on_agent`):
    a recognizer's correction ("fix the bu" → "fix the bag" is erase 1,
    text "ag") lands whole. Gated like voice typing, checked against the
    screen at send time: clarify, limit, unknown or a dialog on screen is
    409 ``{"in_dialog": true}`` with nothing typed and nothing erased.
    Asleep or not running is 409 (never booted). ``text`` is one line (no
    control characters, ≤ 2000); ``n`` is 0–2000. → ``{"sent": true,
    "submitted": false, "erased": n}``. ``erase`` without ``voice: true``
    and ``submit: false`` (or with ``enter``) is 400."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    text = str((payload or {}).get("text", "") or "")
    enter = (payload or {}).get("enter") is True
    submit = bool((payload or {}).get("submit", True))
    # Moving between devices (core.input_hold): a prompt waits in the queue —
    # it goes in once the move ends here, or the move stays here because of
    # it — and the answer says queued, so no client loses the person's text.
    # Live typing (no Enter, Enter alone, dictation) can't wait: 409.
    if _input_hold.reason(title):
        if submit and not enter and text.strip() and "erase" not in (payload or {}):
            try:
                _prompt_queue.enqueue(title, text)
            except Exception as qerr:  # noqa: BLE001 — a full queue: say so
                kept = _send_outcome.keep(
                    title,
                    text,
                    _send_outcome.VIA_PERSON,
                    _send_outcome.WHY_NOT_SENT,
                )
                return JSONResponse(
                    {"error": str(qerr), "moving": True, "kept": bool(kept)},
                    status_code=409,
                )
            return JSONResponse(
                {"sent": False, "queued": True, "submitted": False, "moving": True}
            )
        return _moving_refusal(title) or JSONResponse(
            {"error": "being moved", "moving": True}, status_code=409
        )
    if enter and (text.strip() or not submit):
        return JSONResponse(
            {"error": "enter presses Enter on the draft: no text, submit not false"},
            status_code=400,
        )
    # A voice client's dictation (opt-in ``voice: true``): never typed into a
    # dialog, whatever the client believes is on screen — always dialog-safe.
    # Live typing may be a lone space between two dictated words.
    voice = (payload or {}).get("voice") is True
    # One batch of live dictation: Backspace ×erase, then the text.
    dictating = "erase" in (payload or {})
    erase = 0
    if dictating:
        if not voice or submit or enter:
            return JSONResponse(
                {"error": "erase is voice live typing: voice true, submit false"},
                status_code=400,
            )
        erase, eerr = _agent_io.parse_dictation(text, payload.get("erase"))
        if eerr is not None:
            return JSONResponse({"error": eerr}, status_code=400)
    elif not enter and not text.strip() and not (voice and not submit and text):
        return JSONResponse({"error": "empty message"}, status_code=400)
    dialog_safe = voice or bool((payload or {}).get("dialog_safe", False))
    # "Read everything" on: every prompt asks for its Say line, not only the
    # ones a client marks (core.voice.say_all).
    say = submit and ((payload or {}).get("say") is True or _voice.say_all())
    extra = ""
    asked_once = (payload or {}).get("flock") is True
    if submit and _flock_typed(inst, title, asked_once):
        # Asked for workers on THIS prompt: the workers request. Otherwise it
        # is the sticky mode on a CLI with no prompt hook: its every-prompt
        # words (by default the agent places the prompt).
        if enter:
            extra = _flock_suffix("", sticky=not asked_once)
        else:
            text = _flock_suffix(text, sticky=not asked_once)
    busy = _driven_elsewhere(request, title, payload)
    if busy is not None:
        return busy
    if _budget_locked(title):
        return JSONResponse(
            {
                "error": "session is over budget — raise the budget to send",
                "budget_locked": True,
            },
            status_code=409,
        )
    hub_unknown: List[str] = []
    hub_why: Dict[str, str] = {}
    _HUB_NOHUB.set(not _hub_may_expand(request, inst))
    pasted = None
    if not enter and not dictating and not voice:
        # A path the person pasted or typed (core.paste_paths): a session
        # here keeps it as typed, except another computer's shared file,
        # brought here by its code. A failed fetch sends nothing.
        try:
            text, pasted = await _paste_here(request, inst, text)
        except _paste_paths.Failed as perr:
            return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
    if not enter and not dictating:
        # file:<id> (or hub:<id>) → the item's path, name and kind, one line each
        # (core.hub.expand); a reference to nothing stays as typed. A code for
        # an item on another of your devices fetches it first (core.hub_remote).
        hub_why = await _hub_prefetch(request, inst, text)
        text, hub_unknown = await asyncio.to_thread(_hub_expand, request, inst, text)
    # The person's guard hooks (core.user_guards) on a submitted prompt: a
    # deny is 403 with the reason, nothing typed; a rewrite is typed and said.
    guard, original = _user_guards.ALLOW, text
    if submit and not enter and not dictating:
        guard = await _user_guards.check_prompt_async(inst, title, text, "send")
        if not guard.allowed:
            return JSONResponse(guard.refusal("Prompt"), status_code=403)
        if guard.rewritten:
            text = guard.prompt or ""
    asleep = _sleep.is_sleeping(title)
    held = await asyncio.to_thread(_held_down, title)
    sent_how = _send_outcome.SENT
    if enter:
        told, reason = await asyncio.to_thread(
            lambda: _enter_on_agent(inst, title, say=say, extra=extra)
        )
    elif dictating:
        told, reason = await asyncio.to_thread(
            lambda: _dictate_on_agent(inst, title, text, erase)
        )
    else:
        told, reason, sent_how = await asyncio.to_thread(
            lambda: (
                *_deliver_to_agent(
                    inst,
                    title,
                    text,
                    boot=True,
                    submit=submit,
                    dialog_safe=dialog_safe,
                    say=say,
                ),
                _send_outcome.take(),
            )
        )
    if (
        not enter
        and not dictating
        and told == "sent"
        and sent_how == _send_outcome.UNCONFIRMED
    ):
        # Typed and Enter pressed, but the text never showed in the agent's
        # input box: say so — never resend it (core.send_outcome).
        return JSONResponse(
            _hub_flag(
                {"sent": True, "submitted": submit, "unconfirmed": True},
                hub_unknown,
                hub_why,
                pasted,
            )
        )
    if told is False:
        body = {"error": reason}
        if submit and not enter and not dictating and text.strip():
            # A person's submitted text that did not go (tmux refused, the
            # queue was full, the agent couldn't start or wake): kept whole
            # on the row and in Needs you, Send again one press away
            # (core.send_outcome) — whatever the client does with its draft.
            if _send_outcome.keep(
                title,
                text,
                _send_outcome.VIA_PERSON,
                _send_outcome.WHY_NOT_SENT,
            ):
                body["kept"] = True
        if reason == _SEND_IN_DIALOG:
            body["in_dialog"] = True
        if reason == _SEND_WAKING:
            body["waking"] = True
        if reason == PAUSED_REFUSED:
            body["paused"] = True
        if reason == HELD_REFUSED:
            body["held"] = True
            body["queued"] = False
        return JSONResponse(body, status_code=502 if reason == _SEND_FAILED else 409)
    if told == "queued" and held:
        # Held offline (core.held): the prompt waits on the queue, and only a
        # person's Start brings the agent back to take it.
        return JSONResponse(
            {"error": HELD_REFUSED, "held": True, "queued": True}, status_code=409
        )
    if told == "queued":
        body = {"sent": False, "queued": True, "submitted": False}
        if asleep:
            body["woke"] = True  # it was asleep: it goes in once the agent is back
        if guard.rewritten or guard.warnings:
            body["guard"] = guard.sent_body(original, text)
        return JSONResponse(_hub_flag(body, hub_unknown, hub_why, pasted))
    if enter or (submit and not dictating):
        # A prompt went in: a ready chain waiting on the next prompt takes
        # off after its turn (docs/flights.md "Round 19"). A queued one does
        # when the drain types it.
        await asyncio.to_thread(_flight_driver.on_prompt, title)
        _follow_send_soon(title)
    if enter:
        return JSONResponse({"sent": True, "submitted": True, "entered": True})
    if dictating:
        return JSONResponse({"sent": True, "submitted": False, "erased": erase})
    body = {"sent": True, "submitted": submit}
    if guard.rewritten or guard.warnings:
        body["guard"] = guard.sent_body(original, text)
    return JSONResponse(_hub_flag(body, hub_unknown, hub_why, pasted))


#: After a submitted prompt the row is read again at these delays (seconds
#: from the send) until it says the agent is working: the tick would
#: otherwise leave "Awaiting task" on the row for up to its own interval.
_SEND_FOLLOW_DELAYS = (0.2, 0.6, 1.5)
#: None = on except under pytest (like the answer follow).
_SEND_FOLLOW_ENABLED: Optional[bool] = None


def _follow_send(title: str, sleep=time.sleep) -> int:
    """Re-read ``title``'s row after a prompt went in
    (:data:`_SEND_FOLLOW_DELAYS`) and publish it, so
    ``session.activity_changed`` and the row follow the send within a moment.
    Stops at the first read that is no longer ``idle`` (working, or asking).
    Returns the reads made. Never raises."""
    reads = 0
    waited = 0.0
    for at in _SEND_FOLLOW_DELAYS:
        try:
            sleep(max(0.0, at - waited))
            waited = at
            reads += 1
            row = _republish_dialog(title)
            if not isinstance(row, dict) or row.get("activity") != "idle":
                break
        except Exception:  # noqa: BLE001 — a freshness nicety must never raise
            break
    return reads


def _follow_send_soon(title: str) -> None:
    """Start :func:`_follow_send` behind the answer. Never raises."""
    try:
        on = _SEND_FOLLOW_ENABLED
        if on is None:
            on = not _restart._under_pytest()
        if on:
            threading.Thread(
                target=_follow_send, args=(title,), name="send-follow", daemon=True
            ).start()
    except Exception:  # noqa: BLE001
        pass


def _hub_changed() -> None:
    try:
        n = _hub.usage()["items"]
    except Exception:  # noqa: BLE001
        n = None
    _events.BUS.emit("hub.changed", session="", data={"count": n})


_hub.on_change(_hub_changed)


def _hub_may_expand(request: Optional[Request], inst) -> bool:
    """Whether shared-file codes (``file:<id>``, the first ``hub:<id>``) in
    text sent by this request are
    expanded: the owner (or a local agent / the CLI) yes; a guest link, a
    request another MindFlock relayed, or a shared-folder (peer) session
    never — the hub is this device's owner's."""
    if inst is not None and _peer_guard.is_peer_session(inst):
        return False
    if request is None:
        return True
    return _guests.scope_guest(request) is None and not _remote.from_remote(request)


def _hub_expand(request: Optional[Request], inst, text: str) -> Tuple[str, List[str]]:
    """``(text with its shared-file codes expanded, unknown codes)`` —
    unchanged when :func:`_hub_may_expand` says no."""
    if not text or not _hub.has_code(text) or not _hub_may_expand(request, inst):
        return text, []
    out, _used, unknown = _hub.expand(text)
    return out, unknown


def _hub_flag(
    body: dict, unknown: List[str], why: Optional[Dict[str, str]] = None, pasted=None
) -> dict:
    """The send answer's word on references that matched nothing — with the
    reason for a code another device was asked about (``why``) — and on the
    paths it carried (``pasted``, core.paste_paths)."""
    if unknown:
        body["hub_unknown"] = unknown
        body["hub_note"] = _hub.unknown_note(unknown, why)
    return _paste_paths.flag(body, pasted)


async def _paste_here(request: Optional[Request], inst, text: str):
    """``(text, outcome)`` for words the person sends a session on THIS
    computer (core.paste_paths.prepare): unchanged, outcome None, unless the
    person's own page sent it, shared files may be used for this request
    and it looks like it holds a path. Raises ``paste_paths.Failed``."""
    if (
        request is None
        or not isinstance(text, str)
        or not _paste_paths.looks_like_paths(text)
        or not _hub_may_expand(request, inst)
        or not _paste_paths.from_person(request)
    ):
        return text, None
    out = await _paste_paths.prepare(request.scope, text, dev=None)
    return out.text, out


def _paste_here_sync(request: Optional[Request], inst, text: str):
    """:func:`_paste_here` from a sync route (a worker thread)."""
    if request is None or not _paste_paths.looks_like_paths(text):
        return text, None
    import anyio.from_thread

    try:
        return anyio.from_thread.run(_paste_here, request, inst, text)
    except _paste_paths.Failed:
        raise
    except RuntimeError:  # not in a worker thread (a direct call): as typed
        return text, None


async def _hub_prefetch(
    request: Optional[Request], inst, text: str, session: str = ""
) -> Dict[str, str]:
    """Before a send's codes are expanded: fetch the items its codes name on
    the person's other devices (core.hub_remote.prepare_codes) → ``{code:
    why not}``. Only where :func:`_hub_may_expand` says yes, and only with a
    request (its scope decides what the forwarding path lends); never
    raises."""
    if (
        request is None
        or not text
        or not _hub.has_code(text)
        or not _hub_may_expand(request, inst)
    ):
        return {}
    if session and _peer_guard.is_peer_session(ENGINE.instances.get(session)):
        # Another person's shared-folder session never reaches the owner's
        # other devices through a message it sends.
        return {}
    try:
        from backend.web.core import hub_remote as _hub_remote

        return await _hub_remote.prepare_codes(request.scope, text, session=session)
    except Exception:  # noqa: BLE001 — never break a send over shared files
        return {}


def _queue_state_json(title: str) -> dict:
    """The queue entry shaped for the API/UI (pending items + flags)."""
    st = _prompt_queue.get_state(title)
    return {
        "items": st["items"],
        "loop": st["loop"],
        # Minutes between looped sends (0 = immediate). Powers the timed loop.
        "loop_interval": st["loop_interval"],
        "enabled": st["enabled"],
        # Hold + auto-resume across usage limits (True) vs. stop when limited.
        "wait_for_limit": st["wait_for_limit"],
        "last_sent": st["last_sent"],
        "pending": len(st["items"]),
        # Epoch the queue is holding until because the agent is usage-limited
        # (0 = not limited). Lets the panel show a "resets in MM:SS" countdown.
        "limited_until": _session_limited_until(title),
        # Why the queue can't relaunch its agent ("" = nothing holds it): the
        # launch gate's own queue is full (core.queue_driver).
        "waiting": _queue_gate_full_reason(title),
        # "memory" while pausing new turns holds it (core.turn_pause), else "".
        "waits": _queue_wait_why(title),
        # When it began waiting (epoch, kept across a restart), else null:
        # the screen counts "· 12 min" on by itself.
        "waits_since": _queue_wait_since(title),
        # {"via", "at", "text"} of the newest send that was never seen in the
        # input box (core.send_outcome), or null; ``unsure`` (the queue's held
        # item) and ``kept`` (sentences in no queue) when there are any —
        # each with its plain ``words`` and the two ``actions``.
        "unconfirmed": None,
        **_send_outcome.row_fields(title, full=True),
    }


def _emit_queue_changed(title: str) -> None:
    """Emit ``session.queue_changed`` with the pending count + drain/loop flags."""
    st = _prompt_queue.get_state(title)
    _events.BUS.emit(
        "session.queue_changed",
        session=title,
        data={
            "pending": len(st["items"]),
            "enabled": st["enabled"],
            "loop": st["loop"],
        },
    )


@app.get("/api/instances/{title}/queue")
def get_queue(title: str) -> JSONResponse:
    """The session's pending prompt queue and its drain/loop flags."""
    return JSONResponse(_queue_state_json(title))


@app.post("/api/instances/{title}/queue")
def post_queue(title: str, payload: dict, request: Request = None) -> JSONResponse:
    """Add prompts to the queue. ``{"text": "..."}`` appends one; an optional
    ``index`` (0-based, clamped) inserts it at that position instead — the
    "add above/below this item" path. ``{"texts": ["...", ...]}`` bulk-appends
    (one write) — the drop-a-CSV path — skipping blank rows and dropping
    whatever exceeds the queue cap; the response then carries ``added`` and
    ``skipped`` counts on top of the queue state."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    payload = payload or {}
    busy = _driven_elsewhere(request, title, payload)
    if busy is not None:
        return busy
    # A guest's (or a relayed) prompt keeps its hub references as typed.
    nohub = not _hub_may_expand(request, ENGINE.instances.get(title))
    texts = payload.get("texts")
    # A path the person queued (core.paste_paths): resolved NOW, while their
    # request is here — the drain later has none. A failed fetch queues
    # nothing.
    pasted = None
    try:
        if isinstance(texts, list):
            got = [
                _paste_here_sync(request, ENGINE.instances.get(title), str(t))
                for t in texts
            ]
            texts = [g[0] for g in got]
            outs = [g[1] for g in got if g[1] is not None]
            if outs:
                pasted = outs[0]
                for o in outs[1:]:
                    pasted.notes.extend(o.notes)
        else:
            payload = dict(payload)
            payload["text"], pasted = _paste_here_sync(
                request, ENGINE.instances.get(title), str(payload.get("text", ""))
            )
    except _paste_paths.Failed as perr:
        return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
    if isinstance(texts, list):
        entry, added, skipped = _prompt_queue.enqueue_many(
            title, [str(t) for t in texts], nohub=nohub
        )
        if not added and not skipped:
            return JSONResponse({"error": "no prompts in payload"}, status_code=400)
        if added:
            _emit_queue_changed(title)
        body = _queue_state_json(title)
        body["added"] = added
        body["skipped"] = skipped
        return JSONResponse(_paste_paths.flag(body, pasted))
    text = str(payload.get("text", ""))
    if not text.strip():
        return JSONResponse({"error": "empty prompt"}, status_code=400)
    index = payload.get("index")
    if index is not None:
        try:
            index = int(index)
        except (TypeError, ValueError):
            index = None
    try:
        _prompt_queue.enqueue(title, text, index=index, nohub=nohub)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    _emit_queue_changed(title)
    # Told now, while the sender is here: a reference to nothing in the hub.
    # A code for an item on another of your devices is fetched NOW, while
    # the owner's request is here to carry it — the drain later finds the
    # copy here (it has no request to fetch with).
    why: Dict[str, str] = {}
    if not nohub and _hub.has_code(text):
        try:
            import anyio.from_thread

            why = anyio.from_thread.run(
                _hub_prefetch, request, ENGINE.instances.get(title), text
            )
        except Exception:  # noqa: BLE001 — not in a worker thread (a direct call)
            why = {}
    unknown = [] if nohub else _hub.unknown_refs(text)
    return JSONResponse(_hub_flag(_queue_state_json(title), unknown, why, pasted))


@app.post("/api/instances/{title}/queue/flags")
def post_queue_flags(title: str, payload: dict) -> JSONResponse:
    """Toggle ``enabled`` (auto-drain on/off), ``loop`` (re-queue sent prompts so
    a self-improving prompt cycles forever), ``loop_interval`` (minutes between
    looped sends; 0 = immediate), and/or ``wait_for_limit`` (hold + auto-resume
    across usage limits vs. stop when the agent is limited)."""
    payload = payload or {}
    enabled = payload.get("enabled")
    loop = payload.get("loop")
    loop_interval = payload.get("loop_interval")
    if loop_interval is not None:
        try:
            loop_interval = max(0, int(loop_interval))
        except (TypeError, ValueError):
            loop_interval = None
    wait_for_limit = payload.get("wait_for_limit")
    _prompt_queue.set_flags(
        title,
        enabled=None if enabled is None else bool(enabled),
        loop=None if loop is None else bool(loop),
        loop_interval=loop_interval,
        wait_for_limit=None if wait_for_limit is None else bool(wait_for_limit),
    )
    _emit_queue_changed(title)
    return JSONResponse(_queue_state_json(title))


@app.post("/api/instances/{title}/queue/reorder")
def post_queue_reorder(title: str, payload: dict) -> JSONResponse:
    """Reorder one item: ``{"id", "index": N}`` moves it to an absolute
    0-based position (clamped) — the drag-and-drop path — while
    ``{"id", "direction": "up"|"down"}`` nudges it one slot (kept for older
    clients)."""
    payload = payload or {}
    item_id = str(payload.get("id", ""))
    index = payload.get("index")
    if index is not None:
        try:
            _prompt_queue.move_item_to(title, item_id, int(index))
        except (TypeError, ValueError):
            return JSONResponse({"error": "bad index"}, status_code=400)
    else:
        _prompt_queue.move_item(title, item_id, str(payload.get("direction", "")))
    _emit_queue_changed(title)
    return JSONResponse(_queue_state_json(title))


@app.post("/api/instances/{title}/queue/edit")
def post_queue_edit(title: str, payload: dict, request: Request = None) -> JSONResponse:
    """Replace one queued item's text in place. ``{"id": "...", "text": "..."}``.
    The item keeps its id and position, so editing never loses its turn."""
    payload = payload or {}
    text = str(payload.get("text", ""))
    if not text.strip():
        return JSONResponse({"error": "empty prompt"}, status_code=400)
    try:
        text, pasted = _paste_here_sync(request, ENGINE.instances.get(title), text)
    except _paste_paths.Failed as perr:
        return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
    _prompt_queue.update_item(
        title,
        str(payload.get("id", "")),
        text,
        nohub=not _hub_may_expand(request, ENGINE.instances.get(title)),
    )
    _emit_queue_changed(title)
    return JSONResponse(_paste_paths.flag(_queue_state_json(title), pasted))


@app.post("/api/instances/{title}/queue/send_now")
async def post_queue_send_now(
    title: str, payload: dict, request: Request = None
) -> JSONResponse:
    """Send one queued item to the agent NOW (manual override): skips the
    drain's idle wait, cooldowns, and the usage-limit hold — the user clicked,
    so deliver. ``{"id": "<item id>"}``. The item leaves the queue exactly as
    a drained send would (popped; re-appended when ``loop`` is on). A paused
    session is 409 ``{"paused": true}`` and the item stays queued, as it does
    for a session moving between devices (``{"moving": true}``)."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    moving = _moving_refusal(title)
    if moving is not None:
        return moving
    item_id = str((payload or {}).get("id", ""))
    it = next(
        (i for i in _prompt_queue.get_state(title)["items"] if i["id"] == item_id),
        None,
    )
    if it is None:
        return JSONResponse({"error": "queued item not found"}, status_code=404)
    busy = _driven_elsewhere(request, title, payload)
    if busy is not None:
        return busy
    if getattr(inst, "Status", None) == Paused:
        # Pause stopped the agent on purpose: Send now neither types into it
        # nor relaunches it (the item stays queued for after Resume).
        return JSONResponse({"error": PAUSED_REFUSED, "paused": True}, status_code=409)
    if await asyncio.to_thread(_held_down, title):
        # Held offline (core.held): Send now does not start it either; the
        # item stays queued and goes once a person presses Start.
        return JSONResponse({"error": HELD_REFUSED, "held": True}, status_code=409)
    if _budget_locked(title):
        return JSONResponse(
            {
                "error": "session is over budget — raise the budget to send",
                "budget_locked": True,
            },
            status_code=409,
        )
    if _sleep.is_sleeping(title):
        # Asleep (core.sleep): wake it and put this item first in line — the
        # drain sends it once the CLI has drawn its prompt (typing into a
        # booting CLI loses it). A queue the user paused would not send it:
        # say so, and Send now again sends it straight away.
        _woke, err = await asyncio.to_thread(
            _sleep.ensure_awake, inst, title, "Send now"
        )
        if err is not None:
            return JSONResponse({"error": err}, status_code=409)
        st = _prompt_queue.get_state(title)
        if not st["enabled"] or st.get("held"):
            return JSONResponse(
                {"error": _SEND_WAKING, "waking": True}, status_code=409
            )
        _prompt_queue.move_item_to(title, item_id, 0)
        _emit_queue_changed(title)
        return JSONResponse({**_queue_state_json(title), "woke": True})
    name, err = await asyncio.to_thread(_agent_session_ready, inst, title)
    if err is not None:
        return JSONResponse({"error": err}, status_code=409)
    _note_human_input(title)  # the user clicked Send now
    say = it.get("say") is True or _voice.say_all()
    typed = it["text"]
    if not it.get("nohub"):
        typed = (await asyncio.to_thread(_hub_expand, None, inst, typed))[0]
    # The person's prompt.send guard hooks: a deny is 403 and the item stays
    # queued; a rewrite is typed and the answer says so (core.user_guards).
    guard = await _user_guards.check_prompt_async(inst, title, typed, "send_now")
    if not guard.allowed:
        return JSONResponse(guard.refusal(), status_code=403)
    original = typed
    typed = guard.prompt if guard.rewritten else typed
    if say:
        typed = await asyncio.to_thread(_voice_say, inst, title, typed)
    typed, told_edits = _hand_edits.ride(title, typed)
    ok, sent_how = await asyncio.to_thread(
        lambda: (_send_to_agent(name, typed, True), _send_outcome.take())
    )
    if not ok:
        _hand_edits.put_back(title, told_edits)
        if say:
            _voice_say_cancel(title)
        return JSONResponse(
            {"error": "failed to send to agent session"}, status_code=502
        )
    _send_outcome.record(title, sent_how, "you", it["text"])
    entry = _prompt_queue.record_sent(title, item_id)
    # Sync the drain's in-memory pacing so the next pass doesn't double-send
    # on top of this one (armed flips back once the agent is seen working).
    rec = _QUEUE_STATE.setdefault(
        title, {"armed": True, "sent_at": 0.0, "rebooted_at": 0.0, "idle_since": None}
    )
    rec["armed"] = False
    rec["sent_at"] = time.time()
    rec["sent_text"] = typed
    rec["idle_since"] = None
    _events.BUS.emit(
        "session.prompt_sent",
        session=title,
        data={
            "text": it["text"][:200],
            "remaining": len(entry["items"]),
            "loop": entry["loop"],
            "manual": True,
        },
    )
    _emit_queue_changed(title)
    body = _queue_state_json(title)
    if guard.rewritten or guard.warnings:
        body["guard"] = guard.sent_body(original, guard.prompt or original)
    return JSONResponse(body)


@app.delete("/api/instances/{title}/queue")
def delete_queue(title: str, item: str = "") -> JSONResponse:
    """Remove one item (``?item=<id>``) or clear the whole queue (no ``item``)."""
    if item:
        _prompt_queue.remove_item(title, item)
    else:
        _prompt_queue.clear(title)
    _emit_queue_changed(title)
    return JSONResponse(_queue_state_json(title))


@app.post("/api/instances/{title}/unsure/{op}")
def answer_unsure(title: str, op: str, payload: dict = None) -> JSONResponse:
    """A person's answer to a sentence that may not have reached the agent
    (the row's / Queue tab's ``unsure`` and ``kept``, the Needs you card):
    ``op`` ``again`` (Send again) or ``arrived`` (It arrived). Body
    ``{"item_id"}`` names a queue item, ``{"kept_id"}`` a kept sentence;
    neither means the queue's held item (core.queue_driver.resolve_unsure).
    → the queue state, or 400/404 ``{"error"}`` (409 with ``kept: true`` when
    a kept sentence could not be queued: it stays kept)."""
    if title not in ENGINE.instances:
        return JSONResponse({"error": "no such session"}, status_code=404)
    body = payload if isinstance(payload, dict) else {}
    from backend.web.core import queue_driver as _qd

    res = _qd.resolve_unsure(
        title,
        op,
        item_id=str(body.get("item_id") or ""),
        kept_id=str(body.get("kept_id") or ""),
    )
    if res.get("error"):
        code = 409 if res.get("kept") else (400 if "unknown" in res["error"] else 404)
        return JSONResponse(res, status_code=code)
    return JSONResponse({**_queue_state_json(title), **res})


# --------------------------------------------------------------------------- #
# Inter-agent messages (core.mailbox).
#
# One session's agent (via the mindflock MCP server), the CLI or any client
# leaves a message for another session. It is stored in the recipient's
# mailbox and reaches it exactly once: typed into its pane by the delivery
# lane (see _drain_one_mailbox) or fetched from its inbox, whichever is first.
# --------------------------------------------------------------------------- #
_MSG_MAX_CHARS = 20000
_MSG_DATA_MAX_BYTES = 8192
_MSG_LIST_DEFAULT = 50
_MSG_LIST_MAX = 200
_MSG_WAIT_MAX_S = 30.0
_MSG_POLL_S = 0.5
#: ``delivery: "now"`` types immediately only into these activities: an idle
#: prompt, or a running turn (the CLI queues the text in its input box). Never
#: clarify (the text would ANSWER the permission prompt) or limit (it would
#: pick a menu item), and never an offline agent (it is not booted for this).
_MSG_NOW_ACTIVITIES = ("idle", "working")
_MSG_NOT_RUNNING = (
    "the recipient's agent isn't running — it is typed in once it starts, and "
    "stays in its inbox meanwhile"
)
_MSG_STARTING = (
    "the recipient's agent is still starting — it is typed in once it is ready"
)
_MSG_WAKING = (
    "the recipient was asleep — it is waking up, and the message is typed in "
    "once it is ready"
)
_MSG_WAITING_FOR_MEMORY = (
    "the recipient is asleep and waits for memory to wake (it is queued) — "
    "the message is typed in once it is running"
)
_MSG_LAUNCH_QUEUE_FULL = (
    "the recipient is asleep and can't wake yet (%s) — the message stays in "
    "its inbox and is typed in once it is running"
)
_MSG_BOOT_ASLEEP = (
    "the recipient is asleep since the computer was turned off and wakes only "
    "when someone opens it — the message stays in its inbox until then"
)
_MSG_HUMAN_TYPING = (
    "someone is typing in the recipient's pane — it is typed in once they stop"
)
_MSG_WHY_WAITING = {
    "working": "the recipient is mid-turn",
    "clarify": "the recipient is waiting on a prompt",
    "limit": "the recipient is on a usage-limit screen",
    "offline": "the recipient's agent isn't running",
}


def _is_descendant(title: str, ancestor: str) -> bool:
    """Whether ``ancestor`` is on ``title``'s live ``Parent`` chain. Lineage is
    another unit's field, read defensively; a cycle or a link to a session
    that is not live ends the walk."""
    inst = ENGINE.instances.get(title)
    parent = str(getattr(inst, "Parent", "") or "") if inst is not None else ""
    seen = {title}
    while parent and parent not in seen:
        if parent == ancestor:
            return True
        seen.add(parent)
        nxt = ENGINE.instances.get(parent)
        if nxt is None:
            return False
        parent = str(getattr(nxt, "Parent", "") or "")
    return False


#: A "now" message typed (Enter pressed) whose text was never seen in the
#: recipient's input box (core.send_outcome UNCONFIRMED).
_MSG_UNCONFIRMED = (
    "typed and Enter pressed, but its text was never seen in the recipient's "
    "box — not typed again (it could start the turn twice); check the session "
    "(read_output) before resending"
)


def _mail_deliver_now(inst, title: str, msg: dict, activities=_MSG_NOW_ACTIVITIES):
    """``delivery: "now"`` — type ``msg`` immediately when it is safe to →
    ``(result, detail)`` with result ``"delivered"``, ``"unconfirmed"`` (typed
    and Enter pressed, but the text never seen in the box: not retyped) or
    ``"pending"`` (left for the lane). Unlike the lane there is no idle settle (the sender asked for
    now, and a working agent just queues the text), but every safety gate
    still holds: no boot (nor typing inside the queue's boot grace), no
    clarify/limit, no typing over a long-poll, into a pane whose agent has
    quit (a bare shell), or over a human mid-composition. ``activities``
    narrows when "now" may type (Fast-track's failure note: ``("idle",)``).
    Blocking (tmux + an activity probe) — call it via ``asyncio.to_thread``."""
    if _typing_held(inst, title):
        return "pending", (
            "the recipient can't take input now (paused, over budget or still "
            "setting up) — it is typed in once it can"
        )
    if _mailbox.waiter_active(title):
        return "pending", "the recipient is waiting on its inbox and gets it there"
    if _sleep.is_sleeping(title):
        # Asleep (core.sleep): wake it; the lane types the message once the
        # relaunched CLI has drawn its prompt (the wake opened the boot grace).
        _woke, werr = _sleep.ensure_awake(inst, title, "a message arrived", auto=True)
        if werr == _launch_gate.WAITING_FOR_MEMORY:
            return "pending", _MSG_WAITING_FOR_MEMORY
        if werr == _sleep.BOOT_WAITS:
            return "pending", _MSG_BOOT_ASLEEP
        if werr is not None and "already waiting for memory" in werr:
            # The gate's queue is full (core.launch_gate.QueueFull): say so,
            # not "isn't running" — the wake is asked again next pass.
            return "pending", _MSG_LAUNCH_QUEUE_FULL % werr
        if werr is not None:
            return "pending", _MSG_NOT_RUNNING
        return "pending", _MSG_WAKING
    q = _QUEUE_STATE.get(title) or {}
    if time.time() - q.get("rebooted_at", 0.0) < _QUEUE_BOOT_GRACE:
        # The queue just relaunched the CLI: a quiet relaunching pane reads
        # idle, and text typed before the input box is drawn is lost — while
        # the claim would already have said "delivered".
        return "pending", _MSG_STARTING
    if _human_at_keys(title, probe_tmux=False):
        return "pending", _MSG_HUMAN_TYPING
    name = _live_session_name(tmux.to_mindflock_tmux_name(title))
    if name is None:
        return "pending", _MSG_NOT_RUNNING
    if not _pane_holds_agent(name, getattr(inst, "Program", "") or ""):
        return "pending", _MSG_NOT_RUNNING
    try:
        activity = _agent_activity(inst, title)
    except Exception:  # noqa: BLE001 — unknown reads as "don't type blind"
        activity = "unknown"
    if activity not in activities:
        why = _MSG_WHY_WAITING.get(activity, "the recipient's state is unknown")
        return "pending", "%s — typed in once it is idle" % why
    if _tmux_client_input_recent(title, _HUMAN_HOLD_S):
        return "pending", _MSG_HUMAN_TYPING
    if _half_written(inst, title, name):
        return "pending", _MSG_HUMAN_TYPING
    state = _mail_type(inst, title, name, msg, time.time())
    if state == _MAIL_ON_PROMPT:
        return "pending", "%s — typed in once it is idle" % _MSG_WHY_WAITING["clarify"]
    if state in ("delivered", "held") and (
        (_mailbox.get(title, msg["id"]) or {}).get("unconfirmed") is True
    ):
        return "unconfirmed", _MSG_UNCONFIRMED
    if state == "delivered":
        return "delivered", ""
    if state == "held":
        return "delivered", _mailbox.long_notice_detail()
    cur = _mailbox.get(title, msg["id"]) or {}
    if cur.get("state") == "read":
        return "delivered", "already read from the recipient's inbox"
    return "pending", "could not type it now — the delivery lane retries"


def _fresh_session_diff_stat(inst):
    """``_session_diff_stat`` with this session's cache entry dropped first, so
    the answer reflects the worktree as it is now. None when unavailable."""
    if inst is None:
        return None
    try:
        wt = inst.GetWorktreePath() if inst.Started() else ""
    except Exception:  # noqa: BLE001
        wt = ""
    if wt:
        _DIFF_STAT_CACHE.pop(wt, None)
    try:
        return _session_diff_stat(inst)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _query_bool(raw, default: bool) -> bool:
    if raw is None:
        return default
    return str(raw).strip().lower() not in ("", "0", "false", "no", "off")


@app.post("/api/instances/{title}/messages")
async def post_message(
    title: str, payload: dict, request: Request = None  # type: ignore[assignment]
) -> JSONResponse:
    """Leave a message for ``title``'s agent (:func:`_post_message`), at most
    once per ``request_id`` (:func:`_once_per_request`)."""
    payload = dict(payload or {})
    return await _once_per_request(
        "send:%s" % title,
        payload,
        lambda: _post_message(title, payload, request),
    )


async def _post_message(
    title: str, payload: dict, request: Request = None  # type: ignore[assignment]
) -> JSONResponse:
    """Leave a message for ``title``'s agent.

    Body ``{"text", "from"?, "reply_to"?, "delivery"?: auto|inbox|now,
    "kind"?: message|result, "data"?: object, "type"?: status|question|handoff,
    "request_id"?}``. ``type`` is typed mail (core.mailbox): a status is
    stored, never typed; a question stays open until answered; a bare status
    to a session waiting on the sender's answer is 409 ``{"answer_owed":
    "<question id>"}``. ``from`` is a live session's
    title, or "" (default) for the CLI / an external client. ``auto`` types it
    in when the recipient is next stably idle; ``inbox`` only stores it;
    ``now`` (only into your own descendants, or from "") types it immediately
    when the recipient is idle or working. Safety rules may hold a push in the
    inbox instead (reply chain / rate limit; ``detail`` says which).

    A ``kind: "result"`` from a session gets ``data.diff_stat`` re-measured
    from the sender's worktree at post time (the listing's value lags).

    201 ``{"message", "delivery": delivered|unconfirmed|pending|held,
    "detail"?}`` and a
    ``session.message`` event on the recipient."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    payload = payload or {}

    def bad(msg: str) -> JSONResponse:
        return JSONResponse({"error": msg}, status_code=400)

    text = payload.get("text", "")
    if not isinstance(text, str):
        return bad("text must be a string")
    if not text.strip():
        return bad("empty message")
    if len(text) > _MSG_MAX_CHARS:
        return bad("message too long (%d chars; max %d)" % (len(text), _MSG_MAX_CHARS))
    sender = payload.get("from") or ""
    if not isinstance(sender, str):
        return bad("from must be a session title")
    if _mailbox.is_peer_sender(sender):
        # Only the peer service speaks for a remote collaborator; a client
        # forging "peer:<name>" would borrow the peer framing.
        return bad('"from" may not start with "peer:"')
    if sender == title:
        return bad("a session cannot message itself")
    guest = _guests.scope_guest(request)
    if guest is not None and sender and sender not in _guests.reach(guest):
        # A guest speaks for the sessions on its link only: naming another
        # would put words in the mouth of one of the owner's other agents.
        return JSONResponse({"error": "not part of your invite"}, status_code=403)
    if sender and sender not in ENGINE.instances:
        return bad("unknown sender session: %s" % sender)
    reply_to = payload.get("reply_to") or None
    if reply_to is not None and not isinstance(reply_to, str):
        return bad("reply_to must be a message id")
    delivery = payload.get("delivery") or "auto"
    if delivery not in _mailbox.DELIVERIES:
        return bad("bad delivery: %r (auto, inbox or now)" % (delivery,))
    kind = payload.get("kind") or "message"
    if kind not in _mailbox.KINDS:
        return bad("bad kind: %r (message or result)" % (kind,))
    mail_type = payload.get("type") or ""
    if mail_type and mail_type not in _mailbox.MAIL_TYPES:
        return bad("bad type: %r (status, question or handoff)" % (mail_type,))
    if mail_type and kind == "result":
        return bad("a result has no type")
    data = payload.get("data")
    if data is not None:
        if not isinstance(data, dict):
            return bad("data must be an object")
        if "peer" in data:
            # Only the peer service posts another person's agent message
            # (mailbox.is_cross_user): a client must not borrow its framing.
            return bad('"data.peer" is reserved for messages over a peer link')
        size = len(json.dumps(data, ensure_ascii=False).encode("utf-8"))
        if size > _MSG_DATA_MAX_BYTES:
            return bad(
                "data too large (%d bytes; max %d)" % (size, _MSG_DATA_MAX_BYTES)
            )
    if kind == "result" and sender:
        # The sender's diff stat, measured NOW: the row's value is the tick's,
        # cached up to ~14s, and a worker reports seconds after its last edit.
        stat = await asyncio.to_thread(
            _fresh_session_diff_stat, ENGINE.instances.get(sender)
        )
        if stat is not None:
            data = dict(data or {})
            data["diff_stat"] = stat
    # file:<id> (or hub:<id>) codes → the item's path, name and kind (core.hub); never
    # for a guest's or a relayed message.
    # No cross-device fetch from a message: its "from" is the body's own
    # claim, so it can't say WHICH session (or whether a peer's shared-folder
    # session) asked. A code for another device's item stays as typed with
    # the plain note; an agent brings one here with its hub tool (its own
    # session key) and sends the code after.
    hub_why: Dict[str, str] = {}
    text, hub_unknown = await asyncio.to_thread(_hub_expand, request, inst, text)
    # delivery "now" from any local session: one session may direct another
    # without being its parent (the MCP's "steering" rule, mcp/policy.py).
    detail = ""
    try:
        msg = await asyncio.to_thread(
            lambda: _mailbox.post(
                title,
                text,
                sender=sender,
                kind=kind,
                data=data,
                reply_to=reply_to,
                delivery=delivery,
                detail=detail,
                mail_type=mail_type,
            )
        )
    except _mailbox.AnswerOwed as owed:
        return JSONResponse(
            {"error": str(owed), "answer_owed": owed.question_id}, status_code=409
        )
    except ValueError as err:
        return bad(str(err))
    if msg["state"] == "held":
        result, detail = "held", msg["detail"]
    elif msg["delivery"] == "now":
        result, now_detail = await asyncio.to_thread(
            _mail_deliver_now, inst, title, msg
        )
        detail = now_detail or detail
    else:
        result = "pending"
        live = await asyncio.to_thread(
            _live_session_name, tmux.to_mindflock_tmux_name(title)
        )
        if live is None:
            detail = detail or _MSG_NOT_RUNNING
    # Off the loop: the mailbox lock can be held across another session's
    # whole-store write, and every request and terminal frame shares this loop.
    msg = await asyncio.to_thread(_mailbox.get, title, msg["id"]) or msg
    event_data = {
        "id": msg["id"],
        "from": sender,
        "kind": kind,
        "text": _mailbox.sanitize(text)[:200],
        "delivery": result,
    }
    if mail_type:
        event_data["type"] = mail_type
    if kind == "result":
        # A worker's report: the UI says done / blocked / failed without
        # fetching the message.
        status = (msg.get("data") or {}).get("status")
        if isinstance(status, str) and status:
            event_data["status"] = _mailbox.sanitize(status)[:24]
        if sender and isinstance(status, str):
            # A failed report goes on the "Couldn't do" list; a try's report
            # lands on its try. Never fails the report itself.
            await asyncio.to_thread(_note_couldnt_do, sender, status, text)
        if sender:
            # Projects: a first report proposes the finish line (core.projects).
            await asyncio.to_thread(
                _projects.note_report, sender, msg.get("data"), text
            )
    _events.BUS.emit("session.message", session=title, data=event_data)
    body = {"message": msg, "delivery": result}
    if detail:
        body["detail"] = detail
    return JSONResponse(_hub_flag(body, hub_unknown, hub_why), status_code=201)


def _note_couldnt_do(sender: str, status: str, text: str) -> None:
    """A worker's ``report_result`` → ``core.couldnt_do.note_report``: a
    ``failed`` one becomes an item (once per session), a try's report its
    outcome. Swallows every error: the report was already delivered."""
    try:
        from backend.web.core import couldnt_do as _cd

        facts = _cd.session_facts(ENGINE.instances.get(sender))
        _cd.note_report(
            sender,
            status,
            text,
            task=facts["task"],
            repo=facts["repo"],
            program=facts["program"],
            model=facts["model"],
            models_offered=_cd.models_for(facts["program"]),
        )
    except Exception as err:  # noqa: BLE001
        log.WarningLog.Printf("couldnt-do: report from %s not noted: %s", sender, err)


@app.get("/api/instances/{title}/messages")
async def get_messages(title: str, request: Request) -> JSONResponse:
    """``title``'s inbox → ``{"messages": [...oldest→newest], "unread",
    "version"}``.

    Query: ``unread`` (default 1: pending + held only), ``include_consumed``
    (1 = also delivered/read; the newest ``limit``), ``after`` (a message id),
    ``from``, ``kind``, ``limit`` (default 50, max 200), ``mark_read`` (1 =
    atomically mark the returned messages read — a pending one is then never
    typed), ``wait`` (seconds, max 30: long-poll until a matching message
    arrives). While a long-poll runs, the delivery lane holds this recipient's
    pending messages — the poll is about to hand them over itself."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    q = request.query_params
    try:
        limit = int(q.get("limit") or _MSG_LIST_DEFAULT)
        wait = float(q.get("wait") or 0.0)
    except ValueError:
        return JSONResponse({"error": "bad limit or wait"}, status_code=400)
    limit = max(1, min(limit, _MSG_LIST_MAX))
    wait = max(0.0, min(wait, _MSG_WAIT_MAX_S))  # NaN lands on 0.0 too
    kind = q.get("kind") or None
    if kind is not None and kind not in _mailbox.KINDS:
        return JSONResponse({"error": "bad kind: %r" % kind}, status_code=400)
    unread_only = _query_bool(q.get("unread"), True) and not _query_bool(
        q.get("include_consumed"), False
    )
    query = dict(
        unread_only=unread_only,
        after=q.get("after") or None,
        sender=q.get("from"),
        kind=kind,
        limit=limit,
        mark_read=_query_bool(q.get("mark_read"), False),
    )
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait
    if wait > 0:
        _mailbox.waiter_begin(title)
    try:
        while True:
            try:
                result = await asyncio.to_thread(lambda: _mailbox.fetch(title, **query))
            except ValueError as err:
                return JSONResponse({"error": str(err)}, status_code=400)
            if result["messages"] or loop.time() >= deadline:
                return JSONResponse(result)
            # Nothing yet: watch the box's version (one fstat while the file
            # is unchanged) on the event loop's clock — never a parked thread.
            seen = result["version"]
            while loop.time() < deadline:
                await asyncio.sleep(min(_MSG_POLL_S, max(0.0, deadline - loop.time())))
                if ENGINE.instances.get(title) is None:
                    return JSONResponse(result)
                if await request.is_disconnected():
                    return JSONResponse(result)
                if await asyncio.to_thread(_mailbox.version, title) != seen:
                    break
    finally:
        if wait > 0:
            _mailbox.waiter_end(title)


@app.post("/api/instances/{title}/messages/read")
def post_messages_read(title: str, payload: dict) -> JSONResponse:
    """Mark messages read: ``{"ids": [...]}`` or ``{"all": true}`` →
    ``{"marked", "unread"}``. A pending message marked read is never typed."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    payload = payload or {}
    ids = payload.get("ids")
    every = payload.get("all") is True
    if not every and not (
        isinstance(ids, list) and all(isinstance(i, str) for i in ids)
    ):
        return JSONResponse(
            {"error": 'pass {"ids": [...]} or {"all": true}'}, status_code=400
        )
    marked, unread = _mailbox.mark_read(title, ids or (), all_unread=every)
    return JSONResponse({"marked": marked, "unread": unread})


# K1: the diff/stage/PR base branch is resolved PER SESSION, not from the
# global provision settings (whose base — e.g. "staging" — is wrong for every
# session on any other repo and used to snap the guided workflow back to
# "agent" right after a successful commit). Fallback resolution (for sessions
# persisted before ``base_branch`` was recorded) is cached briefly per
# worktree so the 4s poll doesn't pay 3-4 git calls per session.
_BASE_BRANCH_CACHE: Dict[str, tuple] = {}  # worktree -> (expires_epoch, branch)
_BASE_BRANCH_TTL = 30.0


def _git_ref_exists(wt: str, ref: str) -> bool:
    """True when ``ref`` resolves in worktree ``wt`` (``git show-ref --verify``)."""
    return (
        _run_capped(
            ["git", "-C", wt, "show-ref", "--verify", "--quiet", ref],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=60,
        ).returncode
        == 0
    )


def _resolve_fallback_base_branch(wt: str) -> str:
    """Base branch for a session that predates the stored ``base_branch``.

    Chain: the repo's ``origin/HEAD`` -> a ``main``/``master`` probe (local
    head, then remote-tracking) -> the configured provision base ONLY when this
    session's repo IS the configured repo -> ``main``.
    """
    # 1. origin/HEAD — what the remote calls its default branch.
    cp = _run_capped(
        [
            "git",
            "-C",
            wt,
            "symbolic-ref",
            "--quiet",
            "--short",
            "refs/remotes/origin/HEAD",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    if cp.returncode == 0:
        ref = cp.stdout.decode("utf-8", "replace").strip()  # "origin/main"
        if ref.startswith("origin/"):
            ref = ref[len("origin/") :]
        if ref:
            return ref
    # 2. main / master probe (local branch, then remote-tracking).
    for cand in ("main", "master"):
        if _git_ref_exists(wt, "refs/heads/" + cand) or _git_ref_exists(
            wt, "refs/remotes/origin/" + cand
        ):
            return cand
    # 3. The configured provision base — but only when this session's repo
    #    matches the configured repo (a global "staging" must never leak onto
    #    an unrelated repo; that's the K1 bug) AND the branch is there. Local
    #    refs only: this runs on the poll path.
    try:
        s = provisioning.load_provision_settings()
        if s is not None:
            origin = provisioning._git_origin_url(wt)
            if (
                origin
                and provisioning._same_repo_url(origin, s.repo_url)
                and _repo_base.branch_exists(wt, s.base_branch, network=False)
            ):
                return s.base_branch
    except Exception:  # noqa: BLE001
        pass
    return "main"


def _session_base_branch(inst) -> str:
    """The branch ``inst``'s work is measured against (per-session base, K1).

    Managed worktree/provisioned sessions prefer the value recorded on the
    instance at creation. In-place sessions deliberately do NOT: the user
    switches branches in series there, and the creation-time value (which
    equals the creation branch) would measure later branches against the
    wrong base — so their base is resolved live via
    :func:`_resolve_fallback_base_branch` (cached ~30s per worktree; the
    branch-drift handler pops the cache on checkout).
    """
    stored = getattr(inst, "BaseBranch", "") or ""
    in_place = bool(getattr(inst, "InPlace", False))
    if stored and not in_place:
        return stored
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt or not os.path.isdir(wt):
        return stored or "main"
    now = time.time()
    cached = _BASE_BRANCH_CACHE.get(wt)
    if cached and cached[0] > now:
        return cached[1]
    branch = _resolve_fallback_base_branch(wt)
    if in_place and not (
        _git_ref_exists(wt, "refs/heads/" + branch)
        or _git_ref_exists(wt, "refs/remotes/origin/" + branch)
    ):
        # Degenerate repo (no origin/HEAD, no main/master): fall back to the
        # branch-is-its-own-base semantics instead of wedging at "agent".
        branch = _current_branch(wt) or stored or branch
    _BASE_BRANCH_CACHE[wt] = (now + _BASE_BRANCH_TTL, branch)
    return branch


def _configured_pr_base(wt: str = "") -> str:
    """The user-configured PR base branch for the repo at ``wt``, or ``""``.

    The repo's own ``repository.repo_branches`` block first (its
    ``pr_base_branch``, else its ``base_branch``), then the flock-wide
    ``repository.pr_base_branch`` — that one ONLY when the branch exists on
    this repository (:mod:`backend.repo_base`; a flat "staging" is right for
    one repo and an ``ambiguous argument`` for the next). Read fresh from
    settings on each call so a change takes effect without a restart.
    Blocking (git, maybe one cached ``ls-remote``).
    """
    try:
        return _repo_base.resolve(wt, "pr", fallback=False).branch
    except Exception:  # noqa: BLE001 — settings optional; never break a PR
        return ""


def _pr_base_choice(wt: str, inst) -> "_repo_base.BaseChoice":
    """The Make-PR target when the dialog picked none, and why.

    Your setting for this repository → the flat PR base if this repository
    has it (:func:`_configured_pr_base`) → the session's own base (K1) if the
    repository has THAT → the repository's default branch → main/master.
    ``.note`` says, once, when a configured branch was passed over;
    ``.branch`` is ``""`` (and ``.error`` the plain sentence) when nothing
    resolved. Blocking (settings + git): call it through
    ``asyncio.to_thread`` from a request handler."""
    configured = _configured_pr_base(wt)
    per_repo, flat = _repo_base.configured(wt, "pr")
    if configured:
        source = (
            _repo_base.SOURCE_REPO
            if per_repo and configured == per_repo
            else _repo_base.SOURCE_SETTING
        )
        return _repo_base.BaseChoice(configured, source)
    # Nothing configured came back although a flat value is set: the
    # resolver passed it over because this repository does not have it.
    skipped = flat if (flat and not per_repo) else ""
    session_base = ""
    try:
        session_base = str(_session_base_branch(inst) or "").strip()
    except Exception:  # noqa: BLE001
        session_base = ""
    if session_base and session_base != skipped:
        # Local evidence counts here (the long-standing K1 target: a branch
        # this checkout has); the remote is asked only when the checkout
        # shows nothing — the case of a base recorded from a flat setting.
        if (
            _repo_base.branch_exists(wt, session_base, network=False)
            or _repo_base.branch_exists(wt, session_base) is not False
        ):
            return _repo_base.BaseChoice(
                session_base, _repo_base.SOURCE_SESSION, skipped
            )
        # A session recorded against a branch this repository lacks (one
        # provisioned from a flat setting before the resolver existed).
        skipped = skipped or session_base
    try:
        fell = _repo_base.resolve(wt, "pr", per_repo="", flat="")
    except Exception:  # noqa: BLE001
        fell = _repo_base.BaseChoice()
    return _repo_base.BaseChoice(fell.branch, fell.source, skipped)


def _default_pr_base(wt: str, inst) -> str:
    """The Make-PR target when the dialog picked none (see
    :func:`_pr_base_choice`), or ``""`` when nothing resolved. Blocking."""
    return _pr_base_choice(wt, inst).branch


_PR_CACHE: Dict[str, tuple] = {}  # branch -> (expires_epoch, info_or_None, last_good)
#: How long a previously-seen PR survives lookups that come back empty. Long
#: enough to ride out a rate limit or a network blip, short enough that a PR which
#: really was deleted stops being reported within a few minutes.
_PR_STICKY_S = 600.0
# Mergeability is a SECOND network round trip (a single-PR read, which is also what
# makes GitHub compute `mergeable` at all) plus the check rollup, so it gets its own
# shorter-lived memo: blockers change while you watch — a review lands, a check goes
# green — and a stale "cannot merge" is worse than a slightly late one.
_MERGE_STATE_CACHE: Dict[str, tuple] = {}  # branch -> (expires_epoch, state_or_None)
_MERGE_STATE_TTL = 20.0

#: Review verdict per branch — "approved" / "changes_requested" / "". Cached far
#: longer than the merge state because nothing acts on it: it exists to be told
#: to a human once, and one GitHub call per open PR every two minutes is a
#: budget a flock of sessions can afford.
_REVIEW_CACHE: Dict[str, tuple] = {}  # branch -> (expires_epoch, verdict)
_REVIEW_TTL = 120.0


def _pr_merge_state(wt: str, branch: str, force: bool = False):
    """Whether ``branch``'s PR can be merged and what is blocking it, memoized.

    None means "could not find out" (no token, no GitHub origin, no open PR, or a
    network fault) — never "no". The UI must leave the merge affordance alone in
    that case rather than claim knowledge it does not have.
    """
    if not branch:
        return None
    now = time.time()
    cached = _MERGE_STATE_CACHE.get(branch)
    if not force and cached and (cached[0] > now or _memory_low()):
        return cached[1]  # past its TTL too while memory is low: no new gh
    state = _github_pr.pr_merge_state_sync(wt, branch)
    _MERGE_STATE_CACHE[branch] = (now + _MERGE_STATE_TTL, state)
    return state


def _pr_number(info) -> Optional[int]:
    """A PR's number from whichever rung answered: the REST lookup carries it
    outright, the ``gh`` one only in the URL's ``/pull/<n>`` tail."""
    if not isinstance(info, dict):
        return None
    raw = info.get("number")
    if isinstance(raw, int) and raw > 0:
        return raw
    match = re.search(r"/pull/(\d+)", str(info.get("url") or ""))
    return int(match.group(1)) if match else None


def _pr_review_state(wt: str, branch: str, info, force: bool = False) -> str:
    """Where ``branch``'s open PR stands with its reviewers, memoized.

    ``""`` means "nobody has decided, or we could not ask" — never "not
    approved". The caller announces an approval to a human, so an empty answer
    has to stay indistinguishable from silence.
    """
    number = _pr_number(info)
    if not branch or not number:
        return ""
    now = time.time()
    cached = _REVIEW_CACHE.get(branch)
    if not force and cached and (cached[0] > now or _memory_low()):
        return cached[1]  # past its TTL too while memory is low: no new gh
    verdict = _github_pr.pr_review_state_sync(wt, number)
    _REVIEW_CACHE[branch] = (now + _REVIEW_TTL, verdict)
    return verdict


def _pr_info(wt: str, branch: str, force: bool = False):
    """Most recent PR for ``branch`` (any base) as ``{url, state, base}`` (cached
    60s), or None. ``state`` is OPEN / MERGED / CLOSED; ``base`` is the branch it
    targets, or ``""`` when the rung could not say.

    Matched by head branch alone — deliberately NOT filtered by base. make-pr
    can target any base (a configured default like ``staging``, or one picked
    in the dialog), and the server never learns the dialog choice; filtering
    the lookup by a guessed base misses the real PR and wedges the stage chip
    on "pushed". A branch's most recent PR is the one this workflow cares
    about, whatever it merges into. (The cache is already keyed by branch, so
    this matches the cache's granularity too.)

    ``gh`` is preferred but optional: without it the same question is asked
    over the REST API instead. That matters more here than anywhere else —
    this is the ONLY PR signal the stage machine has, so a gh-less user whose
    lookup returned None used to be stuck on "pushed" forever, still being
    offered "Make PR" for a PR they had already opened by hand."""
    if not branch:
        return None
    now = time.time()
    cached = _PR_CACHE.get(branch)
    if not force and cached and cached[0] > now:
        return cached[1]
    # While memory reads low, a known answer stands past its TTL: each lookup
    # forks `gh` (a ~40 MB Go binary) per branch per minute, which is exactly
    # the background churn a machine out of memory can't page in. A forced
    # lookup (a person pressed something) still asks.
    if not force and cached and _memory_low():
        return cached[1]
    info = (
        _gh_pr_info(wt, branch)
        if gh_available()
        else _github_pr.find_pr_sync(wt, branch)
    )
    # STICKY ON FAILURE, bounded. None means BOTH "there is no PR" and "we could not
    # ask" (a rate limit, a network blip, a slow `gh`), and caching it flapped the
    # stage off "pr" and back every minute — which fired the "PR merged or closed"
    # toast over and over for a PR that was open the whole time. So a previously
    # known PR survives a failed lookup for _PR_STICKY_S, and is retried sooner than
    # the normal TTL; only a persistent absence is finally believed. Same reasoning
    # as _origin_branch_sha's "keep the previous answer rather than flapping".
    if info is None and cached is not None and cached[1] is not None:
        last_good = cached[2] if len(cached) > 2 else now
        if now - last_good < _PR_STICKY_S:
            _PR_CACHE[branch] = (now + 15, cached[1], last_good)
            return cached[1]
    _PR_CACHE[branch] = (now + 60, info, now if info is not None else 0.0)
    return info


def _gh_pr_info(wt: str, branch: str):
    """The ``gh`` rung of :func:`_pr_info` — ``{url, state, base, head}`` or None.

    ``baseRefName`` is asked for because Verify's squash-merge fallback needs it:
    "the PR merged" is only evidence that work SHIPPED if it merged into the
    branch the checklist is waiting for, and that is a fact about the PR rather
    than something to infer from settings.
    """
    cp = _run_capped(
        [
            "gh",
            "pr",
            "list",
            "--head",
            branch,
            "--state",
            "all",
            "--json",
            "url,state,baseRefName,headRefOid",
            "--limit",
            "1",
        ],
        cwd=wt,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=120,
    )
    if cp.returncode != 0:
        return None
    try:
        arr = json.loads(cp.stdout.decode("utf-8", "replace") or "[]")
    except (ValueError, KeyError, IndexError):
        return None
    if not arr:
        return None
    return {
        "url": arr[0].get("url"),
        "state": arr[0].get("state"),
        "base": arr[0].get("baseRefName") or "",
        # The commit the PR was at (when it merged, for a merged one): the
        # stage machine's only way to tell "this branch's work IS that PR"
        # from "there are commits since" after a squash merge.
        "head": arr[0].get("headRefOid") or "",
    }


def _unique_title(base: str) -> str:
    """A title not currently in use (appends -2, -3, … on collision). A
    title whose last session is still being torn down counts as in use: its
    tmux name is not free yet (core.session_teardown)."""

    def _taken(name: str) -> bool:
        return name in ENGINE.instances or _session_teardown.pending(name)

    if not _taken(base):
        return base
    i = 2
    while _taken("%s-%d" % (base, i)):
        i += 1
    return "%s-%d" % (base, i)


def _copy_title(title: str, taken) -> str:
    """A copy's title: the family name plus the lowest free ``-N`` (N >= 2).

    ``sitecheck-bot`` copies to ``sitecheck-bot-2``; with ``sitecheck-bot`` and
    ``sitecheck-bot-3`` open, copying either gives ``sitecheck-bot-2``, and
    copying ``sitecheck-bot7-2`` gives ``sitecheck-bot7-3``. A trailing ``-2`` …
    ``-99`` is a copy number; a longer one is part of the name, so a ticket
    session ``sc-25355`` copies to ``sc-25355-2``, never ``sc-2``.
    """
    m = re.match(r"^(.+)-([2-9]|[1-9]\d)$", title)
    base = m.group(1) if m else title
    i = 2
    while ("%s-%d" % (base, i)) in taken:
        i += 1
    return "%s-%d" % (base, i)


@app.get("/api/ides")
def list_ides() -> JSONResponse:
    """The known-IDE registry with per-host installed flags, plus the currently
    configured editor — so Settings can render a detected-IDE picker (installed
    entries selectable, missing ones grayed out) with a custom-command escape
    hatch."""
    from backend.web.core import ide_launch as _ide_launch

    installed = {spec.command for spec in _ide_launch.detect_ides()}
    return JSONResponse(
        {
            "ides": [
                {
                    "command": spec.command,
                    "name": spec.name,
                    "kind": spec.kind,
                    "installed": spec.command in installed,
                }
                for spec in ide_cfg.known_ide_specs()
            ],
            "current": ide_cfg.ide_command(),
            "current_name": ide_cfg.ide_name(),
        }
    )


@app.post("/api/instances/{title}/show-in-herdr")
def instance_show_in_herdr(title: str) -> JSONResponse:
    """Bring the session's pane to the front in herdr (Settings → General →
    Run sessions in). The herdr window itself is the person's to open."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    if mux.backend() != "herdr":
        return JSONResponse({"error": "sessions do not run in herdr"}, status_code=409)
    name = _live_session_name(tmux.to_mindflock_tmux_name(title))
    if name is None:
        return JSONResponse({"error": "the session is not running"}, status_code=409)
    out = mux.run(
        ["tmux", "select-window", "-t", _exact_pane_target(name)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if out.returncode != 0:
        return JSONResponse(
            {"error": out.stderr.strip() or "herdr refused"}, status_code=502
        )
    return JSONResponse({"ok": True})


@app.post("/api/instances/{title}/ide")
async def instance_cursor(title: str, request: Request) -> JSONResponse:
    """Open (or focus) the workspace in the configured IDE (Settings → Advanced;
    Cursor by default). `<ide> <dir>` reuses an existing window for that folder
    in every VS Code-family editor, so this both opens and focuses. Terminal
    editors (nvim/vim/…) open inside a new terminal window instead.

    An optional body ``{path, line}`` (a worktree-relative file, a 1-based
    line) also opens that file at that line (``ide_launch.goto_tail``): the
    file view's and the diff's "Open in my editor". The file must be one of
    the worktree's (``core.workspace_files.resolve``), else 400.

    When we OPEN a new GUI window we maximize it (on its current monitor); when
    the workspace is already open we just focus it and leave it as-is.
    """
    from backend.web.core import ide_launch as _ide_launch
    from backend.web.core import workspace_files as _ws_files

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001 — no body: open the folder
        body = None
    body = body if isinstance(body, dict) else {}
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "opening in an editor")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("ide: %s open refused: workspace not ready", title)
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    goto = None
    if body.get("path"):
        try:
            _rel, full = _ws_files.resolve(wt, body.get("path"))
            line = int(body.get("line") or 1)
        except (ValueError, TypeError) as bad:
            return JSONResponse({"error": str(bad)}, status_code=400)
        goto = (full, max(1, line))
    # Window focus/maximize ops only apply to GUI editors — a terminal editor
    # always opens a fresh terminal window (no title needle to match).
    is_gui = ide_cfg.ide_kind() != "terminal"
    # A window already showing this workspace → this call just focuses it, so
    # leave its size alone. Otherwise we're opening fresh and resize the new one.
    already_open = is_gui and await asyncio.to_thread(_cursor_windows_open, wt)
    try:
        if goto:
            await asyncio.to_thread(_ide_launch.launch_ide, wt, None, goto)
        else:
            await asyncio.to_thread(_ide_launch.launch_ide, wt)
    except _ide_launch.IdeLaunchError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except Exception as err:  # noqa: BLE001
        return JSONResponse(
            {"error": "failed to launch %s: %s" % (ide_cfg.ide_name(), err)},
            status_code=500,
        )
    opened_new = not already_open
    if opened_new and is_gui:
        asyncio.create_task(asyncio.to_thread(_maximize_new_cursor_window, wt))
    elif already_open:
        # Already open — `cursor <path>` switches the folder but won't restore a
        # minimized window or steal focus, so do the Win32 restore + raise here.
        asyncio.create_task(asyncio.to_thread(_focus_cursor_window, wt))
    return JSONResponse({"ok": True, "opened_new": opened_new})


@app.post("/api/instances/{title}/cleanup")
async def instance_cleanup(title: str, request: Request) -> JSONResponse:
    """Kill the session AND take its workspace folder out of its place.

    Moved whole into the holding folder (Left over; Move to Trash
    there sends it to the Trash), as DELETE does, and the shell session
    killed. The frontend confirms before calling this. Same door as DELETE
    (:func:`core.session_end.end_session`, ``wipe=True, scrub=True``): **409**
    ``{"error": "folder in use", "sessions": [...]}`` and nothing changes
    while another live session works in the folder; the session lands in
    Recently closed; its children move up and are reported.
    → ``{ok, title, wiped, children}``. In-place sessions run in the user's
    OWN repo — it is never deleted. Its branch stays when it holds commits
    that are nowhere else, unless the body says ``{"delete_branch": true}``
    (core.branch_keep).
    """
    inst = ENGINE.instances.get(title)
    if inst is None:
        return _session_gone(title)
    peer_err = _peer_guard.refusal(inst, "cleanup (unshare the folder instead)")
    if peer_err is not None:
        return peer_err
    body = await _body_dict(request)
    how = {
        "delete_branch": body.get("delete_branch") is True,
        "end_shell": body.get("end_shell") is True,
        "anyway": body.get("anyway") is True,
    }
    return await _end_session_response(title, wipe=True, scrub=True, **how)


@app.post("/api/instances/{title}/close")
async def close_instance(title: str) -> JSONResponse:
    """End the agent session but KEEP its worktree on disk.

    Unlike DELETE (which removes the worktree + branch via ``inst.Kill``), this
    only kills the agent + shell tmux sessions and drops the instance from the
    grid (:func:`core.session_end.end_session`, ``wipe=False``). The session
    is stashed in the recently-closed store so it can be reopened later as a
    fresh agent pointed at the same worktree; its children keep running under
    its own parent and are reported. → ``{ok, title, wiped: false, children}``.
    """
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst = ENGINE.instances.get(title)
    if inst is None:
        # A start that waits for a slot: Close takes it out of the queue
        # (core.close_waiting); Undo is POST /api/launch-gate/{title}/put-back.
        if _close_waiting.close(title) is not None:
            return JSONResponse(
                {
                    "ok": True,
                    "title": title,
                    "wiped": False,
                    "children": [],
                    "waiting": True,
                }
            )
        return _session_gone(title)
    if _launch_gate.waiting(title) is not None:
        _launch_gate.cancel(title)  # a queued relaunch never starts after a Close
    return await _end_session_response(title, wipe=False)


#: Most titles one ``POST /api/instances/end`` takes.
END_MANY_MAX = 200


@app.post("/api/instances/end")
async def end_instances(request: Request) -> JSONResponse:
    """End several sessions at once — the bulk bar's Close and Delete.

    Body ``{"titles": [...], "wipe": false, "scrub": false,
    "delete_branch": false}``: ``wipe: false`` is Close (worktree kept,
    reopenable), ``wipe: true, scrub: true`` is Delete (``/cleanup``),
    ``wipe: true`` alone is the DELETE door (what "clean up missing" uses).
    A branch with commits that are nowhere else stays unless
    ``delete_branch`` (core.branch_keep). All of them are committed together
    (:func:`core.session_end.end_sessions`): ONE Recently closed write and
    one save, however many titles; the teardowns follow in the background.

    → ``{"ended": [{title, wiped, children}], "in_use": {title: [sessions]},
    "failed": {title: why}}``. Each title is judged as its single route
    would judge it: an unknown one, one moving between devices and (for
    Delete) a shared-folder session are in ``failed``; a wipe refused because
    another live session works in the folder is in ``in_use``; neither has
    changed anything. Titles are judged in order, each as if the ones before
    it had ended. A Delete of a session whose Shell tab runs programs (beyond
    its shells) is in ``failed`` ("its Shell tab still runs …"): those are
    the person's, ended only by that session's own Delete with "End them and
    delete". So is one whose folder a program that is not the session's
    works in ("also in use by programs MindFlock didn't start: …"), unless
    the body says ``"anyway": true``: one look for all their folders.
    **400** for a bad body. Sessions on other devices
    (``device::title``) are not taken here: end those one by one.
    """
    body = await _body_dict(request)
    titles = body.get("titles")
    if (
        not isinstance(titles, list)
        or not all(isinstance(t, str) and t for t in titles)
        or len(titles) > END_MANY_MAX
    ):
        return JSONResponse(
            {"error": "titles must be a list of at most %d names" % END_MANY_MAX},
            status_code=400,
        )
    wipe = body.get("wipe") is True
    scrub = wipe and body.get("scrub") is True
    # A branch with commits that are nowhere else stays unless this says so.
    drop = wipe and body.get("delete_branch") is True
    # The person's "Delete anyway" over programs MindFlock didn't start
    # (judge 17, Z2): never signalled either way.
    anyway = body.get("anyway") is True
    refused: Dict[str, str] = {}
    go: List[str] = []
    waited: List[str] = []
    for title in dict.fromkeys(titles):
        inst = ENGINE.instances.get(title)
        if inst is None:
            # Close on a start that waits for a slot (core.close_waiting).
            if not wipe and _close_waiting.close(title) is not None:
                waited.append(title)
            else:
                refused[title] = SESSION_GONE_DETAIL
            continue
        # The refusals of the single routes: /cleanup guards shared-folder
        # sessions, /close and DELETE wait for a move between devices.
        resp = (
            _peer_guard.refusal(inst, "cleanup (unshare the folder instead)")
            if scrub
            else _moving_refusal(title)
        )
        if resp is not None:
            try:
                refused[title] = str(
                    json.loads(bytes(resp.body)).get("error") or "refused"
                )
            except Exception:  # noqa: BLE001
                refused[title] = "refused"
            continue
        go.append(title)
    # A Delete never ends what a Shell tab runs without the person's own
    # "End them and delete" (judge 14): a session whose tab runs programs is
    # left out, in ``failed`` with their names; delete it on its own.
    if wipe and go:

        def _busy_all():
            # ONE look at who works in all their folders (judge 17, Z2).
            from backend.web.core import session_reap as _reap

            insts = {t: ENGINE.instances.get(t) for t in go}
            folders = [
                _session_end._worktree_of(i)
                for i in insts.values()
                if i is not None and not getattr(i, "InPlace", False)
            ]
            users = _reap.cwd_users([f for f in folders if f])

            def sibs(t, i):
                f = _session_end._worktree_of(i) if i is not None else ""
                return _session_end.folder_in_use(ENGINE, t, f) if f else []

            return {
                t: _session_end.shell_busy(
                    t, i, others_ok=anyway, users=users, siblings=sibs(t, i)
                )
                for t, i in insts.items()
            }

        busy = await asyncio.to_thread(_busy_all)
        for title, b in busy.items():
            if b is not None:
                j = b.to_json()
                j.setdefault("others", [])
                refused[title] = "; ".join(
                    x
                    for x in (
                        (
                            "its Shell tab still runs %s" % ", ".join(j["programs"])
                            if j["programs"]
                            else ""
                        ),
                        (
                            "%s still running in this folder"
                            % ", ".join(h for h in j["here"] if h not in j["others"])
                            if set(j["here"]) - set(j["others"])
                            else ""
                        ),
                        (
                            "also in use by programs MindFlock didn't start: %s"
                            % ", ".join(j["others"])
                            if j["others"]
                            else ""
                        ),
                    )
                    if x
                )
        go = [t for t in go if busy.get(t) is None]
    out = {"ended": [], "in_use": {}, "failed": {}}
    if go:
        out = await asyncio.to_thread(
            _session_end.end_sessions,
            ENGINE,
            go,
            wipe=wipe,
            scrub=scrub,
            wait=False,
            delete_branch=drop,
            pressed=True,
        )
        for title in out["failed"]:
            out["failed"][title] = SESSION_GONE_DETAIL
    out["failed"].update(refused)
    out["ended"] = list(out["ended"]) + [
        {"title": t, "wiped": False, "children": [], "waiting": True} for t in waited
    ]
    return JSONResponse({"ok": True, **out})


@app.post("/api/instances/{title}/unquiet")
async def post_unquiet(title: str) -> JSONResponse:
    """ "Open as session" on a quiet session (core.quiet_sessions: an agent
    check of a to-do or a follow-up, kept out of the grid and the rail):
    the mark goes, so it is listed and gets a pane like any session, and it
    no longer closes itself when its check is over. Emits
    ``session.quiet_changed`` (data ``{"quiet": false}``) when it was quiet.
    → ``{"ok": true, "title", "was_quiet"}`` (a session that was not quiet
    is fine: nothing changes); **404** for an unknown session."""
    _inst, err = _inst_or_404(title)
    if err is not None:
        return err
    try:
        was = await asyncio.to_thread(_quiet_sessions.unquiet, title)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": "not saved: %s" % err}, status_code=500)
    return JSONResponse({"ok": True, "title": title, "was_quiet": bool(was)})


@app.post("/api/instances/{title}/keep-open")
async def post_keep_open(title: str, request: Request) -> JSONResponse:
    """The session's ⋯ → Keep open: the auto-close sweep (core.auto_close)
    leaves a finished worker with it on. Body ``{"keep": bool}`` (default
    true). → ``{"title", "keep_open"}``; **404** for an unknown session."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    body = await _body_dict(request)
    keep = body.get("keep", True) is not False
    created = getattr(inst, "CreatedAt", None)
    try:
        at = float(created.timestamp()) if created is not None else None
    except Exception:  # noqa: BLE001
        at = None
    try:
        state = await asyncio.to_thread(_auto_close.set_keep_open, title, keep, at)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": "not saved: %s" % err}, status_code=500)
    _republish_session(title)
    return JSONResponse({"title": title, "keep_open": state})


@app.get("/api/favorites")
def get_favorites() -> JSONResponse:
    """The sidebar's Favorites (core.favorites): every starred session,
    first starred first — ``[{"title", "at", "state": open|closed|gone,
    "entry_id", "branch", "folder", "closed_at", "wiped"}]``. A closed one
    reopens through ``POST /api/recently-closed/<entry_id>/reopen``."""
    from backend.web.core import favorites as _favorites

    with ENGINE.lock:
        live = {
            t: {
                "branch": getattr(i, "Branch", "") or "",
                "folder": getattr(i, "Path", "") or "",
            }
            for t, i in ENGINE.instances.items()
        }
    return JSONResponse(_favorites.listing(live, _load_recently_closed()))


@app.post("/api/favorites")
async def post_favorite(request: Request) -> JSONResponse:
    """Star or unstar a session: body ``{"title", "on": bool}`` (default
    true). A closed or gone title can be unstarred too; starring needs a
    session that is open or in Recently closed. → ``{"title", "favorite"}``;
    **400** without a title, **404** for one MindFlock has never seen."""
    from backend.web.core import favorites as _favorites

    body = await _body_dict(request)
    title = str(body.get("title") or "").strip()
    if not title:
        return JSONResponse({"error": "title required"}, status_code=400)
    on = body.get("on", True) is not False
    if on and title not in ENGINE.instances:
        known = any(
            isinstance(e, dict) and e.get("title") == title
            for e in _load_recently_closed()
        )
        if not known:
            return JSONResponse({"error": "no session %r" % title}, status_code=404)
    try:
        state = await asyncio.to_thread(_favorites.set_favorite, title, on)
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": "not saved: %s" % err}, status_code=500)
    if title in ENGINE.instances:
        _republish_session(title)
    return JSONResponse({"title": title, "favorite": state})


@app.post("/api/auto-close/undo")
async def post_auto_close_undo(request: Request) -> JSONResponse:
    """The "Closed N finished workers" toast's Undo: reopen each Recently
    closed entry (body ``{"ids": [...]}``, the event's ``entries[].id``) and
    mark it Keep open so the sweep leaves it be. → ``{"reopened": [titles],
    "failed": {id: error}}``; **400** without ids."""
    body = await _body_dict(request)
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
        return JSONResponse({"error": "ids must be a non-empty list"}, status_code=400)
    return JSONResponse(await _auto_close.undo(ids))


# --- Left over (core.leftovers): the Tidy up window and the MCP tidy -------- #
@app.get("/api/leftovers")
async def get_leftovers(fresh: bool = False) -> JSONResponse:
    """Every finished sub-session auto-close keeps (core.leftovers), oldest
    first per parent: ``{"items": [{title, parent, parent_gone, kind,
    action, safe, reason, branch, repo, folder, age_s, since, asleep,
    report, commits, jobs, intake, held_by}], "count", "safe",
    "teardowns"}``. Cached ~20 s unless ``?fresh=1``.

    ``teardowns`` (never cached) lists closed or deleted sessions whose
    cleanup failed after its retries (core.session_teardown): ``[{id, title,
    folder, wipe, step, error, at}]`` — finish one with ``POST
    /api/teardowns/{id}/retry``."""
    from backend.web.core import leftovers as _leftovers

    items = await asyncio.to_thread(_leftovers.scan, None, None, fresh=fresh)
    ready = await asyncio.to_thread(_leftovers_ready, fresh)
    return JSONResponse(
        {
            # Closed sessions' folders that can go, each with its size and
            # why in one line, judged in the background and never removed
            # without a press (core.finished_tidy_driver.ready): {items:
            # [{id, title, path, branch, bytes, why}], bytes, count, at,
            # judging}. Remove one or all: POST /api/leftovers/remove.
            "ready": ready,
            # Folders in MindFlock's holding folder (core.holding): moved
            # whole by a Remove, Put it away, Clear, Delete or a launch that
            # needed their branch; {items: [{id, title, path, branch, bytes,
            # at, why, loose, state}], count, bytes}. Put back: POST
            # /api/leftovers/put-back; the one real delete: POST
            # /api/leftovers/empty.
            "held": await asyncio.to_thread(_leftovers_held),
            "items": items,
            "count": len(items),
            "safe": sum(1 for i in items if i.get("safe")),
            "teardowns": _session_teardown.failed(),
            # Agents MindFlock started that no session owns, left running
            # for the person (core.launch_guard): [{name, since, why}].
            "loose_agents": _launch_guard_left(),
            # Closed sessions whose folder stays only because of unfinished
            # work (core.kept_work): said once, with Open / Save / Throw away.
            "kept_work": await asyncio.to_thread(_kept_work_scan, fresh),
            # What a closed session left running that wasn't its own to end
            # (core.session_reap.judge), still running now.
            "left_running": await asyncio.to_thread(_left_running),
            # Expired branch pins kept: the only copy of an agent's commits
            # (core.branch_tidy.expire_pins).
            "pins_kept": _branch_pins_kept(),
        }
    )


def _leftovers_held() -> dict:
    from backend.web.core import finished_tidy_driver as _ftd

    try:
        return _ftd.held(sys.modules[__name__])
    except Exception:  # noqa: BLE001 — the list never fails on it
        return {"items": [], "count": 0, "bytes": 0}


def _leftovers_ready(fresh: bool = False) -> dict:
    from backend.web.core import finished_tidy_driver as _ftd

    try:
        return _ftd.ready(sys.modules[__name__], refresh=fresh)
    except Exception:  # noqa: BLE001 — the list never fails on it
        return {"judging": False}


def _tidy_switched_off() -> bool:
    from backend.web.core import tidy_default as _td

    return _td.switched_off()


def _left_running() -> list:
    from backend.web.core import session_reap as _sr

    try:
        return [
            {
                k: r.get(k)
                for k in (
                    "title",
                    "pid",
                    "start",
                    "command",
                    "cwd",
                    "why",
                    "serves",
                    "folder",
                    "at",
                )
            }
            for r in _sr.left_running()
        ]
    except Exception:  # noqa: BLE001
        return []


@app.post("/api/left-running/{pid}/end")
async def post_left_running_end(pid: int, request: Request) -> JSONResponse:
    """The person pressed End it on a program a closed session left running
    (Tidy up): body ``{start}``, the start time the row showed. Ends it only
    while it is that very process (core.session_reap.end_left) → ``{ok}``;
    **409** ``{ok: false, error}`` when it can't."""
    from backend.web.core import session_reap as _sr

    try:
        body = await request.json()
        start = float((body or {}).get("start"))
    except Exception:  # noqa: BLE001
        return JSONResponse(
            {"ok": False, "error": "start is required"}, status_code=400
        )
    err = await asyncio.to_thread(_sr.end_left, pid, start)
    if err:
        return JSONResponse({"ok": False, "error": err}, status_code=409)
    return JSONResponse({"ok": True})


def _branch_pins_kept() -> list:
    from backend.web.core import branch_tidy as _bt

    try:
        return _bt.pins_kept()
    except Exception:  # noqa: BLE001
        return []


def _kept_work_scan(fresh: bool = False) -> list:
    from backend.web.core import kept_work as _kw

    return _kw.scan(None, fresh=fresh)


@app.post("/api/kept-work/{entry_id}/save")
async def post_kept_work_save(entry_id: str) -> JSONResponse:
    """Save a closed session's unfinished work to its own branch: one commit
    of everything (gitignored files stay out), never pushed; its folder then
    goes like any finished one (core.kept_work.save). → ``{ok, commit}``;
    **409** ``{ok: false, error}`` when it can't (in use, gone, git said no)."""
    from backend.web.core import kept_work as _kw

    r = await asyncio.to_thread(_kw.save, entry_id, sys.modules[__name__])
    return JSONResponse(r, status_code=200 if r.get("ok") else 409)


@app.post("/api/kept-work/{entry_id}/put-away")
async def post_kept_work_put_away(entry_id: str) -> JSONResponse:
    """The person's door for a closed folder the tidy kept: its work is
    pinned and its small ignored files kept aside first, then the folder
    goes; Open brings it back as it was (core.kept_work.put_away). →
    ``{ok, folder, bytes}``; **409** ``{ok: false, error}`` when it stays."""
    from backend.web.core import kept_work as _kw

    r = await asyncio.to_thread(_kw.put_away, entry_id, sys.modules[__name__])
    return JSONResponse(r, status_code=200 if r.get("ok") else 409)


@app.post("/api/kept-work/{entry_id}/discard")
async def post_kept_work_discard(entry_id: str, request: Request) -> JSONResponse:
    """Throw a closed session's unfinished work away — only with
    ``{"confirm": true}`` — after saving it as a patch under kept-work/
    (core.kept_work.discard). → ``{ok, saved}``; **409** ``{ok: false,
    error}`` when it can't, and then nothing was thrown away."""
    from backend.web.core import kept_work as _kw

    body = await _body_dict(request)
    r = await asyncio.to_thread(
        _kw.discard, entry_id, body.get("confirm") is True, sys.modules[__name__]
    )
    return JSONResponse(r, status_code=200 if r.get("ok") else 409)


def _launch_guard_left() -> list:
    from backend.web.core import launch_guard as _lg

    return _lg.left_over()


@app.post("/api/teardowns/{record_id}/retry")
async def post_teardown_retry(record_id: str) -> JSONResponse:
    """Try again to finish cleaning up a closed or deleted session whose
    teardown failed (``session.teardown_failed``; listed by ``GET
    /api/leftovers`` as ``teardowns``). → **202** ``{"ok": true}``; the
    outcome is silence (done) or another ``session.teardown_failed``.
    **404** when there is no such record (it finished, or was dismissed)."""
    if not _session_teardown.retry(record_id):
        return JSONResponse({"error": "no such teardown"}, status_code=404)
    return JSONResponse({"ok": True}, status_code=202)


@app.post("/api/teardowns/{record_id}/dismiss")
async def post_teardown_dismiss(record_id: str) -> JSONResponse:
    """Stop listing a failed teardown without finishing it (what was left
    was dealt with by hand). → ``{"ok": true}``; **404** for no such record."""
    if not await asyncio.to_thread(_session_teardown.dismiss, record_id):
        return JSONResponse({"error": "no such teardown"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/leftovers/close")
async def post_leftovers_close(request: Request) -> JSONResponse:
    """Close leftovers the way ✕ does (worktree + branch kept, Recently
    closed). Body ``{"titles": [...]}`` (the Tidy window's ticked rows) or
    ``{"parent": "<title>", "keep_branch": bool}`` (the MCP tidy: every
    finished session under that parent; unmerged ones only with
    keep_branch). Each is re-judged now; anything no longer safe — and
    anything with uncommitted changes, always — is refused with why. →
    ``{"closed": [{title, id, kind}], "refused": {title: why}, "left":
    [items]}``; **400** for a bad body, **404** for an unknown parent."""
    from backend.web.core import leftovers as _leftovers

    body = await _body_dict(request)
    titles = body.get("titles")
    parent = body.get("parent") or ""
    if not isinstance(parent, str):
        return JSONResponse({"error": "parent must be a string"}, status_code=400)
    if parent:
        if parent not in ENGINE.instances:
            return _session_gone(parent)
        titles = None
    elif (
        not isinstance(titles, list)
        or not titles
        or not all(isinstance(t, str) and t for t in titles)
    ):
        return JSONResponse(
            {"error": "titles must be a non-empty list (or give parent)"},
            status_code=400,
        )
    result = await asyncio.to_thread(
        _leftovers.close,
        titles,
        parent=parent,
        keep_branch=bool(body.get("keep_branch")),
        by="agent" if parent else "you",
    )
    return JSONResponse(result)


@app.post("/api/instances/{title}/copy")
async def copy_instance(title: str, request: Request) -> JSONResponse:
    """Open a NEW agent session sharing the source session's worktree.

    Runs in-place in the source's worktree directory — same files, same branch,
    a second live Claude session. Cleanup of the copy never deletes the shared
    worktree (in-place semantics), so the original session keeps owning it.
    A person's start: while memory is low it is **409** ``{"memory_confirm":
    true}`` until resent with ``{"start_anyway": true}`` (core.launch_gate).
    """
    src, err = _inst_or_404(title)
    if err is not None:
        return err
    refusal = await _person_memory_refusal(await _body_dict(request))
    if refusal is not None:
        return refusal
    peer_err = _peer_guard.refusal(src, "copying")
    if peer_err is not None:
        return peer_err
    try:
        wt = src.GetWorktreePath()
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt or not os.path.isdir(wt):
        return JSONResponse({"error": "source workspace not ready"}, status_code=409)
    # Named after what the source SHOWS (a rename is its name everywhere):
    # "sitecheck-bot7-2" (really make-sure-runs-…-copy) copies to
    # "sitecheck-bot7-3", free both as a title and as a shown name.
    branches = _session_branches()
    shown = _aliases.display_name(title, branches.get(title, "")) or title

    class _Taken:
        def __contains__(self, name: object) -> bool:
            return name in ENGINE.instances or bool(
                _aliases.owner_of(str(name), branches)
            )

    new_title = _copy_title(shown, _Taken())
    program = src.Program or ENGINE.default_program()
    # The person's guard hooks: session.create + agent.launch (403 on deny).
    guard_refusal, _ = await _user_guards.refuse_create(
        title=new_title, repo=wt, agent=program, source="copy"
    )
    if guard_refusal is not None:
        return guard_refusal
    inst = session.NewInstance(
        session.InstanceOptions(
            title=new_title,
            path=wt,
            program=program,
            in_place=True,
            # A copy is "another one of THIS session" — same CLI, same identity.
            profile_id=getattr(src, "ProfileId", "") or "",
            profile_model=getattr(src, "ProfileModel", "") or "",
        )
    )
    inst.SetStatus(Loading)
    with ENGINE.lock:
        ENGINE.instances[new_title] = inst
    _launch_gate.note_start(new_title)

    async def _bg_start() -> None:
        try:
            await asyncio.to_thread(inst.Start, True)
            await asyncio.to_thread(ENGINE.save)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to copy instance %s: %v", new_title, err)
            # By identity, with the shared removal teardown — see
            # :func:`_drop_failed_start`.
            _drop_failed_start(new_title, inst)

    _register_task(_bg_start())
    _events.BUS.emit(
        "session.created",
        session=new_title,
        new="loading",
        data={"program": program, "copied_from": title},
    )
    return JSONResponse(_instance_json(inst), status_code=202)


@app.post("/api/instances/{title}/branch")
async def branch_instance(title: str, request: Request) -> JSONResponse:
    """Branch a session: a NEW session in its own worktree, on a new branch
    (``<branch_prefix><title>-branch``, numbered ``-branch-2``… past taken
    names or branches) cut from the source's current HEAD, with a copy of the
    source's uncommitted changes (tracked edits, deletions and untracked,
    non-ignored files — left uncommitted, nothing staged) laid over it before
    its agent starts. The source is untouched. Same agent CLI, launch flags,
    auth profile and model as the source; no parent; a fresh conversation (as
    Duplicate). The recorded base is the source's branch.

    → **202** the new row plus ``branched_from``, ``base_branch`` and
    ``carried`` (whether there were uncommitted changes to copy); the worktree
    is built in the background like any create. **409** with ``{"error"}``:
    a remote ``device::title`` row or a relayed request, a shared-folder
    session, one still starting, a folder that isn't a git repo ("Branch needs
    a git repository — <folder> isn't one") or has no commit, a clone-strategy
    workspace, or changes git can't snapshot. **404** unknown session. A
    person's start: while memory is low it is **409** ``{"memory_confirm":
    true}`` until resent with ``{"start_anyway": true}`` (core.launch_gate).
    See :mod:`core.session_branch`.
    """
    return await _session_branch.branch(
        title,
        person=_auth.request_person(request),
        relayed=bool(request.headers.get(_remote.REMOTE_HEADER)),
        payload=await _body_dict(request),
    )


@app.post("/api/instances/{title}/parent")
async def set_instance_parent(title: str, payload: dict = None) -> JSONResponse:
    """Re-parent a session: ``{"parent": "<title>"}`` adopts it under that live
    session, ``{"parent": ""}`` detaches it to a root.

    404 for an unknown session; 400 for an unknown parent, the session itself,
    or a parent that is the session's own descendant (a cycle); 409 when the
    adoption would break a spawn limit (``MINDFLOCK_MAX_CHILDREN`` /
    ``MINDFLOCK_MAX_SPAWN_DEPTH``, named in the error). ``Spawned`` is
    untouched — it records who created the session, not who manages it now.
    Persists, and answers the updated row (``_instance_json``).
    """
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "re-parenting")
    if peer_err is not None:
        return peer_err
    raw = (payload or {}).get("parent", "")
    if raw is None:
        raw = ""
    if not isinstance(raw, str):
        return JSONResponse({"error": "parent must be a string"}, status_code=400)
    parent = raw.strip()
    with ENGINE.lock:
        if ENGINE.instances.get(title) is not inst:
            return JSONResponse(
                {"error": "instance not found: %s" % title}, status_code=404
            )
        if parent and _peer_guard.is_peer_session(ENGINE.instances.get(parent)):
            return JSONResponse(
                {"error": "a shared-folder (peer) session can't be a parent"},
                status_code=409,
            )
        if parent:
            perr = _lineage.parent_error(ENGINE.instances, title, parent)
            if perr:
                return JSONResponse({"error": perr}, status_code=400)
            # Adopting is a second way to grow a fan-out: it answers to the
            # same caps as a create (detaching is never limited).
            if parent != _lineage.parent_of(inst):
                lerr = _lineage.adopt_limit_error(ENGINE.instances, title, parent)
                if lerr:
                    return JSONResponse({"error": lerr}, status_code=409)
        inst.Parent = parent
    await asyncio.to_thread(ENGINE.save)
    return JSONResponse(_instance_json(inst))


@app.post("/api/instances/{title}/profile")
async def set_instance_profile(title: str, payload: dict) -> JSONResponse:
    """Hot-swap which auth profile a session's agent runs under.

    Body: ``{"profile_id": "<id>" | "default" | ""}`` (same tri-state as
    session creation). The pin is persisted, the agent tmux session is killed,
    and a fresh one is started immediately — the relaunch path re-derives the
    profile overlay from the stored pin, so the CLI comes back as the new
    identity. The kill reads as an unnatural death, so the relaunch takes the
    CLI's resume path, and the thread it names is re-pointed first: a
    conversation belongs to the account that created it, so
    ``thread_markers.switch_profile`` files the outgoing identity's thread
    under its own name and restores whatever the incoming identity last had in
    this window. A swap back therefore reopens the conversation you left; a
    first swap to an identity has nothing to restore and starts fresh
    (``resumed`` in the response says which). The worktree, shell pane and diff
    state are untouched.

    ``"keep_thread": true`` keeps the current conversation instead (the
    switch at a usage limit, core.limit_switch: the next account can read
    it); ``"fresh_thread": true`` starts a new one, and restarts the agent
    even when the account is unchanged.
    """
    moving = _moving_refusal(title)  # moving between devices: wait for it
    if moving is not None:
        return moving
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    payload = payload or {}
    profile_id = str(payload.get("profile_id", "") or "").strip()
    perr = _profile_id_error(profile_id)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    keep_thread = payload.get("keep_thread") is True
    fresh_thread = payload.get("fresh_thread") is True
    if keep_thread and fresh_thread:
        return JSONResponse(
            {"error": "keep_thread and fresh_thread can't both be set"},
            status_code=400,
        )
    prev_profile_id = getattr(inst, "ProfileId", "") or ""
    prev_profile_model = getattr(inst, "ProfileModel", "") or ""
    # The model override rides along only when the caller sends the key — a
    # model-only change (same identity) never has to restate the identity. An
    # IDENTITY change without an explicit model drops the pin: it belonged to
    # the old identity's catalog, and carrying e.g. "openai/gpt-5" onto a
    # Claude-subscription account would launch its CLI pinned to a model its
    # API has never heard of.
    #
    # Resolved BEFORE anything is mutated, so a 400 from this route means "the
    # session is exactly as you left it" — the same contract the auth-profiles
    # PUT keeps.
    if "profile_model" in payload:
        profile_model = str(payload.get("profile_model", "") or "").strip()
        merr = _profile_model_error(profile_model)
        if merr:
            return JSONResponse({"error": merr}, status_code=400)
    elif profile_id != prev_profile_id:
        profile_model = ""
    else:
        profile_model = prev_profile_model

    # Re-picking what is already running is a no-op, not a restart. The popover
    # lists the ACTIVE identity as a clickable row like every other, so the
    # cheapest possible misclick would otherwise hard-kill a working agent and
    # spend its resume position to arrive back where it started.
    if (
        profile_id == prev_profile_id
        and profile_model == prev_profile_model
        and not fresh_thread
    ):
        return JSONResponse(
            {"ok": True, "profile_id": profile_id, "note": "", "unchanged": True}
        )

    # Chosen by anything but the limit switch itself: a person's pin from now
    # on, even when it names the account the pool picked (core.limit_switch).
    # Written before anything changes, or nothing changes: an unrecorded
    # choice could be switched away without asking.
    from backend.web.core import limit_switch as _limit_switch

    if not await asyncio.to_thread(
        _limit_switch.note_person_pin,
        title,
        None,
        _limit_switch.PERSON_PIN_WAIT_S,
    ):
        return JSONResponse(
            {
                "error": "MindFlock couldn't record this choice just now. "
                "Try again in a moment.",
                "code": "busy",
            },
            status_code=503,
        )
    inst.ProfileId = profile_id
    inst.ProfileModel = profile_model
    await asyncio.to_thread(ENGINE.save)

    # A conversation belongs to the account that started it: its transcript
    # lives under that identity's config dir and the other one cannot open it.
    # File the outgoing identity's thread under its own name and restore
    # whatever the incoming identity last had here, so the relaunch resumes a
    # thread it actually owns — and a swap back returns you to the conversation
    # you left instead of a third fresh one.
    restored = ""
    try:
        from backend.providers import auth_profiles as _ap
        from backend.providers import thread_markers as _tm

        restored = _tm.switch_profile(
            tmux.to_mindflock_tmux_name(title),
            _ap.effective_profile_id(prev_profile_id),
            _ap.effective_profile_id(profile_id),
            keep_thread=keep_thread,
            fresh=fresh_thread,
        )
    except Exception:  # noqa: BLE001 — markers are enrichment only
        pass

    # Provisioned launcher scripts carry profile launch FLAGS baked in at write
    # time (env never is — it rides the relaunch exports). Rewrite the script so
    # a swap also updates flag-level routing (e.g. an OpenRouter model pin).
    # Best-effort: a rewrite failure still leaves the env swap working.
    def _restart() -> str:
        try:
            wt = inst.GetWorktreePath()
        except Exception:  # noqa: BLE001
            wt = ""
        if wt:
            _rewrite_launcher_for_profile(inst, wt)
        if inst.Started() and inst.Status == session.Running:
            _kill_agent_session(title)
            _, rerr = _ensure_agent_session(inst, title)
            if rerr is not None:
                return str(rerr)
        return ""

    # The kill already happened, so a relaunch failure leaves the session with
    # no agent at all. Answering {ok: true} there would put a cheerful "Now
    # running as work" toast on top of a dead pane; report it instead.
    restart_err = await asyncio.to_thread(_restart)
    if restart_err:
        return JSONResponse(
            {
                "error": "account saved, but the agent did not come back up: %s"
                % restart_err
            },
            status_code=500,
        )
    note = ""
    try:
        from backend.providers import auth_profiles

        note = auth_profiles.unsupported_note(inst.Program or "", profile_id)
    except Exception:  # noqa: BLE001 — the note is enrichment only
        pass
    _events.BUS.emit(
        "session.profile_changed",
        session=title,
        data={"profile_id": profile_id, "resumed": bool(restored)},
    )
    return JSONResponse(
        {
            "ok": True,
            "profile_id": profile_id,
            "note": note,
            # Whether the incoming identity had a conversation here to go back
            # to. The UI says which of the two things just happened rather than
            # leaving the user to discover it in the pane.
            "resumed": bool(restored),
        }
    )


# --- Recently-closed: list / reopen / forget ---------------------------------
@app.get("/api/recently-closed")
def recently_closed() -> JSONResponse:
    """The recently-closed session store (the reopen / Ctrl+Z undo targets),
    each annotated with whether its preserved folder still exists on disk.
    ``reopenable`` false (with ``reopen_reason``): its folder and its branch
    are gone, nothing to reopen; such a row leaves the store on its own once
    a week old (core.recently_closed.nothing_to_reopen)."""
    out = []
    stale = []
    now = time.time()
    for e in _load_recently_closed():
        folder = e.get("folder") or ""
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        general = bool(data.get("general"))
        repo = "" if general else str(wt.get("repo_path") or data.get("path") or "")
        exists = _finished_tidy.restorable(e) or _finished_tidy.held(e)
        in_trash = _finished_tidy.in_trash(e)
        why_not = _recently_closed.reopen_check(e, exists or in_trash, now)
        if why_not == _recently_closed.NOTHING_TO_REOPEN and (
            _recently_closed.stale_unreopenable(e, now)
        ):
            stale.append(e.get("id"))
            continue
        out.append(
            {
                "id": e.get("id"),
                "title": e.get("title"),
                "branch": e.get("branch"),
                "folder": folder,
                # Where it worked and with which agent: what a new session in
                # its place needs once its own folder is gone (the Decisions
                # deck's "Start a new session with this").
                "repo": repo,
                "program": str(data.get("program") or ""),
                "general": general,
                "in_place": bool(e.get("in_place")),
                "provisioned": bool(e.get("provisioned")),
                "closed_at": e.get("closed_at"),
                # A tidied folder counts, and a deleted one in Left over:
                # Reopen puts either back (the phone offers Reopen on it).
                "exists": exists,
                # Nothing left to reopen: its folder and its branch are gone.
                "reopenable": not why_not,
                "reopen_reason": why_not,
                # Never "tidied" while its folder stands (a tidy that
                # stopped before its removal: the next pass settles it).
                "tidied": bool(_finished_tidy.tidied(e))
                and not _finished_tidy.half_away(e),
                # What its close ended that its panes left running.
                "ended": [str(x) for x in (e.get("ended") or [])][:20],
                "wiped": bool(e.get("wiped")),
                # Its folder went from Left over to the Trash.
                "in_trash": in_trash,
                # Why it left when the user didn't close it ("workspace
                # missing": dropped at load), and whether its branch survives.
                "reason": e.get("reason") or "",
                "branch_exists": e.get("branch_exists"),
                # A session that closed itself when done (started by an
                # agent on another device): what it said last.
                **({"last_reply": e["last_reply"]} if e.get("last_reply") else {}),
            }
        )
    if stale:
        _recently_closed.forget_stale(stale, now)
    return JSONResponse(out)


def _branch_sessions(branch: str) -> list:
    """Live sessions on ``branch`` (never a verify checker), the ticket's own
    before a ``pr-…`` one."""
    return sorted(
        (
            t
            for t, inst in list(ENGINE.instances.items())
            if str(getattr(inst, "Branch", "") or "") == branch
            and not t.startswith("verify-")
        ),
        key=lambda t: 1 if t.startswith("pr-") else 0,
    )


def _review_owner(titles: list) -> dict:
    try:
        return _flights.review_owner(titles)
    except Exception:  # noqa: BLE001 — an unreadable store is "no route"
        return {"owner": "intake", "title": "", "handled": []}


@app.get("/api/sessions/by-branch/review-owner")
def review_owner_by_branch(branch: str = "") -> JSONResponse:
    """Who owns a PR's review comments now (docs/pr-review-rounds.md
    "Routes"): ``{"owner": "route" | "intake", "title", "handled"}``.
    ``route`` while a live session on ``branch`` flies a flight whose
    ``reviews`` stop is not passed; ``handled``: the request keys
    (``c:<id>``, ``i:<id>`` …) those sessions' reviews stops already
    delivered — PR intake never sends them again. Read-only."""
    branch = str(branch or "").strip()
    if not branch:
        return JSONResponse({"error": "branch is required"}, status_code=400)
    return JSONResponse(_review_owner(_branch_sessions(branch)))


@app.post("/api/sessions/by-branch/hand-off")
async def hand_off_by_branch(payload: dict) -> JSONResponse:
    """Give work to the session that BUILT a branch (docs/pr-review-rounds.md
    "The same session"): ``{"branch", "text"}`` → the text goes into that
    session's prompt queue (typed in once its agent is idle), so a PR's review
    lands where the ticket was worked, with all of its context.

    The session: a live one on ``branch`` (the ticket's own session before a
    ``pr-…`` one; never a verify checker) → ``{"title", "how": "queued"}``;
    else the newest recently-closed one on it, REOPENED on its worktree with
    its conversation (as the Recently closed dialog does) → ``"reopened"``;
    else 404 — the caller starts a session of its own.

    A live session on ``branch`` flying a route whose ``reviews`` stop is not
    done yet → ``{"title", "how": "flight"}`` and NOTHING is queued: the
    route already loops on the PR's review comments (docs/pr-review-rounds.md
    "Routes"). A caller that predates ``"flight"`` reads it as handed."""
    body = payload or {}
    branch = str(body.get("branch") or "").strip()
    text = str(body.get("text") or "")
    if not branch or not text.strip():
        return JSONResponse({"error": "branch and text are required"}, status_code=400)

    def _rank(title: str) -> int:
        return 1 if title.startswith("pr-") else 0

    live = _branch_sessions(branch)
    owner = _review_owner(live) if live else {}
    if owner.get("owner") == "route":
        return JSONResponse({"title": owner["title"], "how": "flight"})
    how = "queued"
    title = live[0] if live else ""
    if not title:
        items = _load_recently_closed()
        closed = [
            e
            for e in items
            if str(e.get("branch") or (e.get("data") or {}).get("branch") or "")
            == branch
            and not str(e.get("title") or "").startswith("verify-")
        ]
        # The ticket's own sessions before a pr-… one; newest first within.
        closed.sort(key=lambda e: str(e.get("closed_at") or ""), reverse=True)
        closed.sort(key=lambda e: _rank(str(e.get("title") or "")))
        if not closed:
            return JSONResponse(
                {"error": "no session on this machine built %s" % branch},
                status_code=404,
            )
        resp = await _reopen_closed_entry(str(closed[0].get("id") or ""))
        if resp.status_code >= 300:
            return resp
        try:
            title = str(json.loads(bytes(resp.body).decode("utf-8")).get("title") or "")
        except Exception:  # noqa: BLE001
            title = ""
        if not title:
            return JSONResponse(
                {"error": "reopened, but no title came back"}, status_code=500
            )
        how = "reopened"
    _prompt_queue.enqueue(title, text)
    _prompt_queue.set_flags(title, enabled=True, held=False)
    return JSONResponse({"title": title, "how": how})


@app.post("/api/recently-closed/{entry_id}/reopen")
async def reopen_recently_closed(entry_id: str) -> JSONResponse:
    """Recreate a closed session as a running instance on its preserved worktree."""
    return await _reopen_closed_entry(entry_id)


async def _reopen_closed_entry(entry_id: str) -> JSONResponse:
    """The reopen itself, callable from anywhere that identifies a closed
    session — the Recently closed dialog by entry id, and an intake row that found this
    entry still holding its work (see :func:`intake_reopen`)."""
    from backend.session.instance import FromInstanceData
    from backend.session.storage import InstanceData

    items = _load_recently_closed()
    entry = next((e for e in items if e.get("id") == entry_id), None)
    if entry is None:
        return JSONResponse({"error": "entry not found"}, status_code=404)
    data_dict = dict(entry.get("data") or {})
    wt = (
        (data_dict.get("worktree") or {}).get("worktree_path")
        or entry.get("folder")
        or ""
    )
    # A finished session's folder is tidied away (core.finished_tidy): put it
    # back at the same path from its branch first, for every door.
    try:
        await asyncio.to_thread(_finished_tidy.bring_back, entry)
    except _finished_tidy.BringBackError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status)
    rebuilt = None
    gone = not wt or not os.path.isdir(wt)
    if not gone:
        # A folder there with no .git is not its worktree: something else
        # stands at the path, and it is made again beside it.
        gone = _recently_closed.stands_in(entry, wt)
    if gone:
        # Its folder is gone and wasn't put away (nothing in Left over to
        # bring back): made again from its branch (core.recently_closed
        # .rebuild_folder, the owner's ruling). A folder in the Trash is put
        # back from there first; an in-place one is the person's own.
        words = ""
        if _finished_tidy.in_trash(entry) or _finished_tidy.held(entry):
            words = (
                "Its folder is in the %s: put it back from there first, then "
                "reopen it."
                % ("Trash" if _finished_tidy.in_trash(entry) else "Left over")
            )
        elif not _recently_closed.may_rebuild(entry):
            words = (
                "Its folder %s is gone, and it was your own folder, so MindFlock "
                "doesn't make it again." % (wt or "(none)")
            )
        if words:
            return JSONResponse({"error": words, "detail": words}, status_code=410)
        try:
            rebuilt = await asyncio.to_thread(
                _recently_closed.rebuild_folder, entry, wt
            )
        except _recently_closed.RebuildError as err:
            return JSONResponse(
                {"error": str(err), "detail": str(err)}, status_code=err.status
            )
        if rebuilt["path"] != wt:
            wt = rebuilt["path"]
            if isinstance(data_dict.get("worktree"), dict):
                data_dict["worktree"] = dict(data_dict["worktree"], worktree_path=wt)
            if data_dict.get("general") or data_dict.get("in_place"):
                data_dict["path"] = wt
    base_title = entry.get("title") or data_dict.get("title") or "session"
    # Moved to another computer and still there: never a second copy here.
    from backend.web.core import placement_handoff as _ph

    away = _ph.still_away(base_title, wt)
    if away:
        words = _ph.still_away_words(away)
        return JSONResponse(
            {"error": words, "detail": words, "code": "moved_away", "move": away},
            status_code=409,
        )
    # An Undo pressed right after the close: the session comes back under its
    # own name, once its teardown has let go of it (core.session_teardown).
    if _session_teardown.pending(base_title):
        if not await asyncio.to_thread(_session_teardown.wait, base_title):
            return JSONResponse(
                {
                    "error": "%s is still closing" % base_title,
                    "detail": "%s is still closing. Try again in a moment."
                    % base_title,
                    "closing": True,
                },
                status_code=409,
            )
    title = _unique_title(base_title)
    data_dict["title"] = title
    data_dict["status"] = int(session.Running)
    # Freshen the activity stamp to NOW. Closing wrote a deletion tombstone for
    # this title (L1 convergence); the reopened session must carry a newer
    # last-seen than that tombstone or engine.save() treats it as still-deleted
    # and drops it right back out of memory (window "reopens" then vanishes).
    # This is the "re-created session has newer timestamps and survives" path
    # that _is_tombstoned() is written to expect.
    data_dict["updated_at"] = _datetime.datetime.now().astimezone().isoformat()
    if isinstance(data_dict.get("worktree"), dict):
        data_dict["worktree"]["session_name"] = title
    try:
        inst = await asyncio.to_thread(
            lambda: FromInstanceData(InstanceData.from_dict(data_dict), attach=False)
        )
    except Exception as err:  # noqa: BLE001
        return JSONResponse({"error": "failed to reopen: %s" % err}, status_code=500)
    with ENGINE.lock:
        # The parent it was closed under may be gone by now — a reopened
        # session comes back a root unless that parent is still live. Spawned
        # is the session's own history and stays.
        parent = getattr(inst, "Parent", "") or ""
        if parent and (parent == title or parent not in ENGINE.instances):
            inst.Parent = ""
        ENGINE.instances[title] = inst
        _recently_closed.give_children_back(ENGINE, entry, title)
    # A hidden helper (a Verify run) comes back hidden: the flag was stashed
    # with the entry because `_forget_session_state` dropped the live one.
    _shared = entry.get("shared_branch") or {}
    if isinstance(_shared, dict) and _shared.get("branch"):
        try:
            from backend.web.core import shared_branch as _sb

            _sb.set_shared(
                title, str(_shared.get("remote") or ""), str(_shared["branch"])
            )
        except Exception:  # noqa: BLE001
            pass
    _hidden = str(entry.get("hidden_by") or "")
    if _hidden and _hidden_sessions.validate(_hidden) is None:
        try:
            _hidden_sessions.set_hidden_by(title, _hidden)
        except Exception:  # noqa: BLE001
            pass
    # …and keeps the person it was created for (stashed the same way).
    try:
        _person_sessions.set_person(title, str(entry.get("person") or ""))
    except Exception:  # noqa: BLE001
        pass
    # Its "does it look right?" cards, closed by its Delete, are back.
    try:
        from backend.web.addons.todo import review as _review

        _review.on_reopened(title)
    except Exception:  # noqa: BLE001 — the session still comes back
        pass
    # Eagerly boot the agent tmux session on the preserved worktree instead of
    # leaving a phantom "running" instance whose agent only starts lazily when a
    # terminal happens to attach. Otherwise a reopen in single-pane view (where
    # the pane may not mount) looks like nothing happened. Idempotent and shares
    # the exact launch path used on terminal-connect / queue-reboot; a boot
    # failure is non-fatal — the session still surfaces and can boot lazily.
    _name, boot_err = await asyncio.to_thread(_ensure_agent_session, inst, title)
    if boot_err is not None and log.ErrorLog is not None:
        log.ErrorLog.Printf("reopen %s: agent boot deferred: %s", title, boot_err)
    await asyncio.to_thread(ENGINE.save)
    # Drop THIS entry from the list as it is on disk now, not from the list
    # read at the top: sessions closed while the agent booted keep theirs.
    await asyncio.to_thread(_recently_closed.remove, entry_id)
    # The chain the close cancelled comes back with it (docs/flights-reopen.md).
    restored = None
    if isinstance(entry.get("flight"), dict):
        try:
            from backend.web.core import flight_driver as _flight_driver

            restored = _flight_driver.restore_on_reopen(entry["flight"], title)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("reopen %s: chain not restored: %s", title, err)
    out = _instance_json(inst)
    if restored:
        out["flight_restored"] = restored["id"]
    if rebuilt:
        # Its folder was made again: where, from what, and whether the agent
        # picked up its conversation or started fresh (the row says which).
        out["rebuilt"] = rebuilt
    return JSONResponse(out)


@app.post("/api/recently-closed/removed-notice/seen")
async def recently_closed_removed_notice_seen() -> JSONResponse:
    """The person saw ``removed_notice`` (``GET /api/recent``: closed rows
    with nothing left to reopen that the age rule took off the list): it
    goes, until the rule takes more → ``{"ok": true, "had": bool}``."""
    had = await asyncio.to_thread(_recently_closed.removed_notice_seen)
    return JSONResponse({"ok": True, "had": had})


@app.post("/api/recently-closed/{entry_id}/forget")
async def forget_recently_closed(entry_id: str, payload: dict = None) -> JSONResponse:
    """Drop a recently-closed entry. With ``{"wipe": true}`` also delete its
    worktree directory from disk (skipped for in-place sessions)."""
    payload = payload or {}
    wipe = bool(payload.get("wipe"))
    items = _load_recently_closed()
    entry = next((e for e in items if e.get("id") == entry_id), None)
    if entry is None:
        return JSONResponse({"error": "entry not found"}, status_code=404)
    if wipe and not entry.get("in_place"):
        folder = entry.get("folder") or ""
        # A closed session can SHARE its worktree with one that is still running
        # (a copy and its origin keep the same directory — see
        # _worktree_in_use_by_other). Deleting it here would pull the rug out
        # from under the live session, which is not what "wipe the thing I
        # closed" can possibly mean.
        if folder and _worktree_in_use_by_other(folder, ""):
            return JSONResponse(
                {
                    "error": "a running session is still working in %s — close it "
                    "first" % folder
                },
                status_code=409,
            )
        repo_path = ((entry.get("data") or {}).get("worktree") or {}).get(
            "repo_path", ""
        )
        await asyncio.to_thread(_remove_worktree_path, folder, repo_path)
    _finished_tidy.forget(entry, wiped=wipe)
    # Re-read: `items` was loaded before the delete above, and a page deleting
    # several rows at once fires these concurrently — writing the stale snapshot
    # back would resurrect the sibling entries whose directories just went, each
    # then offering a Reopen that can only 410.
    await asyncio.to_thread(_recently_closed.remove, entry_id)
    return JSONResponse({"ok": True})


# --- Guided workflow: commit -> push -> PR -----------------------------------
# Worktree-relative scratch files the commit flow writes: the commit message
# (read back with ``git commit -F`` so multiline messages can't break the tmux
# command) and the exit-status marker ``_session_stage`` reads to show the
# pre-commit result. Both are swept out of ``git add -A`` via _exclude_artifacts.
_COMMIT_MSG_FILE = ".mindflock_commit_msg"
_COMMIT_STATUS_FILE = ".mindflock_commit_status"
#: worktree -> (when, its folder for the two files). Asked by the stage loop
#: for every session, and the answer costs git calls while any tree is marked.
_COMMIT_DIRS: Dict[str, tuple] = {}
_COMMIT_DIR_S = 60.0


def _commit_file(wt: str, name: str, *, fresh: bool = False) -> str:
    """Where the commit flow keeps ``name`` (:data:`_COMMIT_MSG_FILE`,
    :data:`_COMMIT_STATUS_FILE`) for the worktree ``wt``: in the tree for the
    person's own work, as before; in git's private folder for a tree nobody
    here vouched for, so a file or link the tree commits (or a later pull
    brings) is never believed nor written through. "" when that folder can't
    be found (nothing is read or written then)."""
    now = time.monotonic()
    hit = _COMMIT_DIRS.get(wt)
    if fresh or hit is None or now - hit[0] > _COMMIT_DIR_S:
        if len(_COMMIT_DIRS) > 512:
            _COMMIT_DIRS.clear()
        hit = _COMMIT_DIRS[wt] = (now, _commit_dir(wt, fresh))
    where = hit[1]
    if not where:
        return ""
    return os.path.join(where, name if where == wt else name.lstrip("."))


def _commit_dir(wt: str, fresh: bool) -> str:
    """The folder :func:`_commit_file` keeps its files in, or ""."""
    from backend.providers import tree_guard

    if not tree_guard.untrusted(workdir=wt, fresh=fresh):
        return wt
    try:
        cp = subprocess.run(
            ["git", "-C", wt, "rev-parse", "--absolute-git-dir"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
        return cp.stdout.strip() if cp.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _commit_shell_command(
    skip: str = "", hooks: bool = True, private: Optional[bool] = None
) -> str:
    """The POSIX shell one-liner the commit endpoint types into the session's
    interactive shell (so the user watches the pre-commit hooks run live).

    ``skip`` is a comma-separated list of pre-commit hook IDs to bypass on this
    attempt, rendered as a one-shot ``SKIP=<ids>`` environment prefix. When it is
    empty this function returns the ORIGINAL string byte for byte — the retry
    feature must not perturb the ordinary commit path, and several tests pin
    literal substrings of it.

    ``hooks`` False (a tree nobody here vouched for, someone else's pull
    request): the commit runs no git hook, since those run the tree's own code.

    Only the environment prefix is added: no ``tee``, no log file, no extra
    markers. Piping the commit through ``tee`` to let the shell inspect hook
    output would strip the tty (changing pytest/black colour behaviour and
    breaking any interactive GPG or credential prompt for ``commit.gpgsign``
    users) and would make ``rc`` depend on parsing a stream the hooks also write
    to. The retry decision is made in Python instead, which already reads the
    pane; see :func:`_failed_precommit_hook`.

    ``SKIP`` is pre-commit's own mechanism, read once per run as a comma-separated
    set matched against each hook's id or alias. A wrapper hook script that
    composes an inbound value (``export SKIP="${SKIP:+$SKIP,}<id>"``) keeps
    working, because this prefix is what it sees on the way in.

    lock (stage=precommit) -> stage all -> commit (runs hooks) -> record the
    exit code (non-zero => pre-commit interrupt) -> drop the lock.

    The lock lives in the PRIVATE git dir (``git rev-parse --absolute-git-dir``),
    NOT the worktree root: a root-level scratch file gets swept mid-commit by
    in-tree tooling (``git add -A`` skips it, but ``git clean -fdx`` and agents
    running in the tree delete it), which would strip ``_session_stage``'s only
    "commit running" signal and drop the pill to "idle". The git dir is never
    staged, cleaned, or traversed there.

    Auto-fix hooks (black, gitnexus, end-of-file/trailing-whitespace, ruff
    --fix, …) reformat/regenerate files and exit non-zero, leaving the fixes
    UNSTAGED. Re-staging + committing again then passes. So we loop: if a failed
    commit left unstaged changes (an auto-fixer ran), re-add and retry; if
    nothing was modified (a genuine lint/test failure), stop and surface it as
    the pre-commit interrupt. Bounded to a few rounds. POSIX-only constructs so
    it works under bash or zsh.
    """
    # Read the message from the (git-excluded) message file via -F rather than
    # -m, so a multiline message can't break the shell command typed into tmux
    # (literal newlines in -m would terminate the command early).
    # A tree nobody here vouched for (``private``, by default when ``hooks``
    # is False): both files live in git's private folder
    # (:func:`_commit_file`), never in the tree.
    private = (not hooks) if private is None else private
    msgf = shlex.quote(_COMMIT_MSG_FILE)
    status = _COMMIT_STATUS_FILE
    lock = 'L="$(git rev-parse --absolute-git-dir)/mindflock_precommit.lock"; '
    if private:
        lock = (
            'G="$(git rev-parse --absolute-git-dir)"; L="$G/mindflock_precommit.lock"; '
        )
        msgf = '"$G/%s"' % _COMMIT_MSG_FILE.lstrip(".")
        status = '"$G/%s"' % _COMMIT_STATUS_FILE.lstrip(".")
    return (
        # Resolve the lock path once; keep it out of the worktree so nothing
        # running in the tree can sweep it while the hooks run.
        lock +
        # Drop any stale status marker from a PRIOR attempt up front: a
        # re-commit that is still running must never be read as the old
        # failure (nonzero status + dirty tree -> a false "interrupt" chip
        # while the hooks are live). The real result is written at the end.
        'rm -f {status}; touch "$L"; '
        # Everything below runs in a SUBSHELL whose INT/TERM/HUP trap drops the
        # lock. Ctrl+C on a running hook kills `git` and makes the interactive
        # shell abandon the rest of a `;` list, so the chain's own `rm -f "$L"`
        # never fired: the lock lingered and the pill stayed on "pre-commit"
        # until the stale-lock self-heal noticed (a grace window plus a
        # persistence debounce — most of a minute of a session looking wedged
        # right after the user cancelled it on purpose). The trap turns a cancel
        # back into the "commit" state within a poll. The self-heal stays as the
        # net for what a trap CANNOT catch (SIGKILL, the pane being killed).
        "( trap 'rm -f \"$L\"; exit 130' INT HUP TERM; "
        "git add -A; n=0; rc=1; "
        "while [ $n -lt 5 ]; do "
        # Refresh the lock each round so a multi-round retry (each hook pass
        # can outlast the liveness grace) can't be self-healed mid-flight.
        'touch "$L"; '
        "{sk}git {ident}commit -F {msgf}; rc=$?; "
        "[ $rc -eq 0 ] && break; "
        "git diff --quiet && break; "  # no auto-fix -> real failure
        "git add -A; n=$((n+1)); "
        "done; "
        'echo $rc > {status}; rm -f "$L"'
        # Drop the message file once the commit LANDED. It exists only so a
        # blocked commit can be retried (and re-offered in the dialog) with the
        # same message — but it used to survive success and unrelated work, so the
        # next commit that arrived without a message silently adopted a stale
        # subject. That is not theoretical: a run was caught about to record 19
        # files of one feature under a message describing a database migration.
        # Now a leftover message can only exist while a failure is genuinely
        # pending, which is exactly the case reuse is for.
        "; [ $rc -eq 0 ] && rm -f {msgf} || true )"
    ).format(
        msgf=msgf,
        status=status,
        # Empty by default, so the rendered command is unchanged. shlex.quote
        # leaves a plain id list (letters, digits, '.', '_', '-', ',') unquoted,
        # so `git commit -F .mindflock_commit_msg` survives verbatim as a suffix.
        sk=("SKIP=%s " % shlex.quote(skip)) if skip else "",
        # The person's git identity (Settings → Your devices), when set: this
        # commit is MindFlock's, made on their behalf. Empty otherwise — the
        # repo's git config decides and the command is unchanged.
        ident=("" if hooks else "-c core.hooksPath=%s " % shlex.quote(os.devnull))
        + _commit_identity(),
    )


def _commit_identity() -> str:
    """``-c user.name=… -c user.email=… `` (shell-quoted, trailing space) for
    :func:`_commit_shell_command`, or ``""``. Never raises."""
    try:
        from backend.web.core import person as _person

        args = _person.git_identity_args()
    except Exception:  # noqa: BLE001
        return ""
    return "".join(shlex.quote(a) + " " for a in args)


def _commit_into_shell(title: str, wt: str, msg: str, skip: str = "") -> Optional[str]:
    """Write the message file and type the commit one-liner into the session's
    shell. Returns an error string, or None on success. Blocking — call it in a
    worker thread.

    Extracted from ``instance_commit`` so the fast-track driver can issue a
    commit with a ``skip`` list WITHOUT the list ever coming from a client: the
    route always passes ``skip=""``, and the driver resolves it from settings.
    """
    # Keep our scratch files out of `git add -A`. Works for ANY session
    # type (plain / in-place / provisioned) — a neutral util, no
    # provisioning involved.
    try:
        _exclude_artifacts(Path(wt))
    except Exception:  # noqa: BLE001
        pass
    # Never through a link: the file is replaced, not opened (scratch.write).
    msg_path = _commit_file(wt, _COMMIT_MSG_FILE, fresh=True)
    if not msg_path:
        return "couldn't find this worktree's git folder"
    try:
        from backend.session import scratch as _scratch

        _scratch.write(msg_path, msg)
    except OSError:
        pass
    name, err = _ensure_shell_session(title, wt)
    if err is not None:
        return err
    from backend.providers import tree_guard

    hooks = not tree_guard.untrusted(title=title, workdir=wt, fresh=True)
    # The command reads the message from where it was written just now.
    private = os.path.dirname(msg_path) != wt
    _send_to_shell(name, _commit_shell_command(skip, hooks, private))
    return None


def _is_human_session(inst) -> bool:
    """A person's own window: created by a human, not spawned by an agent
    (no ``Spawned`` flag, no ``Parent``)."""
    return not getattr(inst, "Spawned", False) and not (
        getattr(inst, "Parent", "") or ""
    )


@app.post("/api/instances/{title}/commit")
async def instance_commit(title: str, payload: dict) -> JSONResponse:
    """Stage everything and commit (running the pre-commit hooks) inside the
    session's interactive shell, so the user can watch the hooks live in the
    Terminal tab. A lock file marks the 'pre-commit running' stage."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "commit (use the peer checkpoint)")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    msg = ((payload or {}).get("message", "") or "").strip()
    msg_file = _commit_file(wt, _COMMIT_MSG_FILE)
    # On a re-commit no message is sent — reuse the last one so a pre-commit
    # failure can be retried (re-staging the auto-fixes) without re-typing.
    if not msg and os.path.isfile(msg_file):
        try:
            with open(msg_file) as f:
                msg = f.read().strip()
        except OSError:
            msg = ""
    if not msg:
        return JSONResponse({"error": "commit message required"}, status_code=400)
    # Zones apply to your own windows too — as a WARNING. An agent is stopped
    # at the edit (the guard); a person typing is never blocked, so their
    # commit is where they hear about it: 409 + the same breach list the push
    # gate answers, and the dialog's "Commit anyway" re-POSTs proceed_anyway.
    if not (payload or {}).get("proceed_anyway") and _is_human_session(inst):
        try:
            hits = await asyncio.to_thread(_uncommitted_zone_breaches, wt)
        except Exception:  # noqa: BLE001 — a warning never blocks on its bugs
            hits = []
        if hits:
            return JSONResponse(
                {
                    "error": _zone_breach_message(hits),
                    "red_zone_breaches": hits,
                    "zone_warning": True,
                },
                status_code=409,
            )

    err = await asyncio.to_thread(_commit_into_shell, title, wt, msg)
    if err is not None:
        return JSONResponse({"error": err}, status_code=500)
    # The commit is about to change the stage — drop the probe memo so the
    # client's follow-up refresh sees fresh data instead of the 2.5s cache.
    _forget_probes(title)
    # …and watch for the hooks finishing, so "committed" is published the moment
    # it is true instead of at the next 4s tick.
    _live_stage.watch(title, wt, "commit")
    return JSONResponse({"ok": True, "tmux_name": _shell_tmux_name(title)})


@app.get("/api/instances/{title}/commit-message")
async def instance_commit_message(title: str) -> JSONResponse:
    """The message of a commit that the pre-commit hooks blocked, so the dialog
    can offer it back instead of making the user retype it.

    The message already survives on disk — ``git commit -F`` reads it from a
    git-excluded file in the worktree, and a re-commit with no message reuses it.
    What was missing is any way for the UI to *see* it: the dialog remembered the
    last message in a JS Map, which a page reload (or the server restart that
    prompts one) empties, while the file it was a copy of sat right there.

    Returned only when the recorded exit status is a failure — the same condition
    that raises the "interrupt" stage. After a commit succeeds its message is
    history, and pre-filling the next commit with it would be worse than empty.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)

    def _read() -> str:
        try:
            with open(_commit_file(wt, _COMMIT_STATUS_FILE)) as f:
                if f.read().strip() in ("", "0"):
                    return ""
        except OSError:
            return ""  # no attempt recorded, or unreadable — nothing pending
        try:
            with open(_commit_file(wt, _COMMIT_MSG_FILE)) as f:
                return f.read().strip()
        except OSError:
            return ""

    return JSONResponse({"message": await asyncio.to_thread(_read)})


@app.post("/api/instances/{title}/commit-message/suggest")
async def instance_suggest_commit_message(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Ask a model to write the commit message for this session's work (✨).

    Runs the session's own coding CLI headlessly against the diff — see
    :mod:`backend.web.core.commit_message` for why that is the model access this
    app has. 502 with a sentence when it can't: the dialog shows the reason and
    the message box stays exactly as the user left it, because a failed
    suggestion must not cost anyone a typed message.

    Nothing is committed, staged or written here. It reads the diff and answers.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "commit-message suggestions")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    body = payload or {}
    # Whatever is already in the box travels as context, so a half-written subject
    # ("fix the token refresh thing") shapes the answer instead of being ignored.
    hint = str(body.get("hint") or "")[:500]
    program = str(getattr(inst, "Program", "") or "")

    def _work() -> str:
        return _commit_message.suggest(
            wt,
            program=program,
            hint=hint,
            branch=_current_branch(wt) or "",
            fallback_program=ENGINE.default_program(),
        )

    try:
        message = await asyncio.to_thread(_work)
    except _commit_message.CommitMessageError as err:  # noqa: BLE001
        return JSONResponse({"error": str(err)}, status_code=502)
    except Exception as err:  # noqa: BLE001 — never a 500 for a convenience
        return JSONResponse({"error": str(err)}, status_code=502)
    return JSONResponse({"message": message})


@app.get("/api/instances/{title}/ship-status")
async def instance_ship_status(title: str, tail: int = 0) -> JSONResponse:
    """The commit / push facts a caller of ``/commit`` and ``/push-branch``
    polls to learn whether its step finished — see
    :mod:`backend.web.core.ship_status`.

    Those two routes type into the session's shell and return at once, so
    "did my commit land" is only answerable by looking: the commit one-liner's
    exit status and when it was written, the commit lock, ``HEAD`` against the
    local ``origin/<branch>`` ref, and — with ``?tail=N`` (≤ 200) — the last
    ``N`` lines of the shell pane, which is where a failed hook or a refused
    push says why. Local git only (no network), so it is cheap to poll."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    wt = inst.GetWorktreePath()
    if not wt or not os.path.isdir(wt):
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    lines = max(0, min(int(tail or 0), _ship_status.MAX_TAIL_LINES))
    doc = await asyncio.to_thread(_ship_status.snapshot, inst, title, wt, lines)
    return JSONResponse(doc)


@app.get("/api/instances/{title}/stage")
async def instance_stage(title: str) -> JSONResponse:
    """ONE session's row, recomputed right now and published through.

    The freshness escape hatch ``GET /api/instances`` structurally cannot be:
    that route serves the tick's published snapshot for as long as
    ``time.time() - _SNAPSHOT_AT <= _INSTANCES_TICK_INTERVAL * 2.5`` (10s) and
    deliberately never rebuilds the expensive probes inline, because a cold full
    build blocks for seconds per big worktree and made server boot look hung. So
    a client invalidate within 10s of a publish provably returns the identical
    stale row — which is why the old post-action ``refreshInstances()`` could not
    make "Push" appear any sooner.

    Bounded to a single worktree and on-demand ONLY: never called on a schedule.
    Returns the same shape as one element of ``GET /api/instances``, so a client
    can merge it wholesale into its cached list.
    """
    if not git_available():
        return _no_git_response()
    _inst, err = _inst_or_404(title)
    if err is not None:
        return err
    row = await asyncio.to_thread(_republish_session, title)
    if row is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    return JSONResponse(row)


@app.post("/api/instances/{title}/reset-stage")
async def instance_reset_stage(title: str) -> JSONResponse:
    """Put this window's guided cycle back to the start ("keep working here").

    The stage is git-derived, so it already returns to ``agent`` the moment the
    tree goes dirty. What this answers is the CLEAN-tree case: a branch that is
    committed / pushed / PR'd, where every control on the window is about
    advancing a cycle its owner considers finished, and the next thing they want
    to do is write more code on the same branch.

    NOTHING GIT-FACING HAPPENS HERE. No reset, no revert, no PR close: the pin is
    a display note (:mod:`backend.web.core.stage_reset`) that the UI's guided
    ladder honours and the published ``stage`` deliberately does not, so the
    autopilot driver and the verification-check kicker keep reading git truth. It
    releases itself as soon as the worktree moves — a new commit or a dirty tree.

    Two leftovers from the finished cycle go with it, because "back to idle" that
    leaves the previous run's badges up is not back to idle:
      * a HALTED fast-track record (a live one is left strictly alone — stopping
        someone's running chain is not what this button says it does), and
      * a STALE verification result, whose sha is not HEAD. A current failure is
        never touched: the push gate reads it.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)

    def _work() -> dict:
        head = _git_head_sha(wt)
        dirty = _is_dirty(wt)
        # A dirty tree is ALREADY at the start of the ladder, so there is nothing
        # to pin — say so rather than store a pin the next stage read discards.
        pinned = (not dirty) and _stage_reset.pin(title, head)
        cleared = []
        run = _autopilot.get(title)
        if run and run.get("state") == "halted" and _autopilot.disarm(title):
            cleared.append("its route")
        chk = _wt_setup.check_summary(wt)
        if (
            chk
            and chk.get("stale")
            and not _wt_setup.is_running(wt, "check")
            and _wt_setup.clear_check(wt)
        ):
            cleared.append("checks")
        return {"pinned": bool(pinned), "dirty": bool(dirty), "cleared": cleared}

    res = await asyncio.to_thread(_work)
    # Same freshness contract as GET /stage: hand back the recomputed row so the
    # presser's window flips now instead of on the next 4s tick, and every other
    # client gets it through the publish.
    row = await asyncio.to_thread(_republish_session, title)
    return JSONResponse({"ok": True, "row": row, **res})


async def _red_zone_gate(
    inst, wt: str, payload: Optional[dict], branch: Optional[str] = None
) -> Optional[JSONResponse]:
    """409 when red-zone files are committed on this branch, else None.

    ``branch=None`` gates a push (``fork..HEAD``); a branch name gates a PR or
    merge (``<base>...origin/<branch>`` when pushed — what the forge will
    diff, see :func:`_pr_committed_changed`). ``override_red_zones: true``
    in the payload is the UI's explicit "push anyway". The autopilot calls
    these routes without it, so a fast-track chain halts here with the error
    as its reason — which is the point."""
    if (payload or {}).get("override_red_zones"):
        return None

    def _hits():
        target = "HEAD" if branch is None else _pr_content_ref(wt, branch)
        return _red_zone_breaches_for(inst, wt, target)

    try:
        hits = await asyncio.to_thread(_hits)
    except Exception:  # noqa: BLE001 — the gate fails open on its own bugs
        return None
    if not hits:
        return None
    if hits[0].get("kind") == "green":
        msg = "outside green zone: %s" % hits[0]["path"]
    else:
        msg = "red zone breached: %s (%s)" % (hits[0]["path"], hits[0]["pattern"])
    if len(hits) > 1:
        msg += " and %d more" % (len(hits) - 1)
    return JSONResponse({"error": msg, "red_zone_breaches": hits}, status_code=409)


@app.post("/api/instances/{title}/push-branch")
async def instance_push_branch(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Push the branch from inside the shell (so pre-push hooks are visible)."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "push")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    # Red zones: a zoned file committed on this branch blocks the push (409 +
    # red_zone_breaches; the UI re-POSTs override_red_zones to push anyway).
    # Before the O3 check gate — the graver of the two refusals comes first.
    gate = await _red_zone_gate(inst, wt, payload)
    if gate is not None:
        return gate
    # O3 verification gate (soft): a repo that declares a check_command wants
    # a passing run against the current HEAD before pushing. 409 carries the
    # check state; the UI offers "push anyway" which re-POSTs {"force": true}.
    if not (payload or {}).get("force"):

        def _check_gate():
            # A TOML read, a JSON read and a `git rev-parse`: off the loop.
            if not _wt_setup.load_config(wt).check_command:
                return False, None
            return True, _wt_setup.check_summary(wt)

        needs_check, st = await asyncio.to_thread(_check_gate)
        if needs_check:
            if st is None or st.get("state") != "ok" or st.get("stale"):
                return JSONResponse(
                    {
                        "error": "checks haven't passed for this commit",
                        "check_required": True,
                        "check": st,
                    },
                    status_code=409,
                )
    # L2: without an origin remote the shell push dies with "fatal: 'origin'
    # does not appear..." while this endpoint used to report ok:true and the
    # stage stayed 'committed' forever. Fail loudly instead (fresh check —
    # the user may have just added the remote).
    if not await asyncio.to_thread(_has_origin, wt, True):
        return JSONResponse(
            {"error": "no origin remote — add one with: git remote add origin <url>"},
            status_code=400,
        )
    # The remote branch moved on (a teammate, or this person on another
    # machine, pushed to it): say so — who, how many — instead of letting the
    # shell push be rejected where nobody reads it. Every session, not only
    # shared ones; bounded fetch, fails open. Never a force-push: the way out
    # is POST /rebase-remote.
    push_branch = await asyncio.to_thread(_current_branch, wt)
    if push_branch:
        div = await asyncio.to_thread(
            _shared_branch.divergence, wt, "origin", push_branch
        )
        if div and div["behind"] > 0:
            return JSONResponse(
                {
                    "error": _shared_branch.diverged_message(div),
                    "behind": div["behind"],
                    "authors": div["authors"],
                    "remote": div["remote"],
                    "branch": div["branch"],
                    "diverged": True,
                },
                status_code=409,
            )

    def _do():
        name, err = _ensure_shell_session(title, wt)
        if err is not None:
            return err
        # --no-verify: skip the repo's pre-push hook (which re-runs the whole
        # pre-commit stack). The commit step already ran the hooks.
        # GIT_TERMINAL_PROMPT=0: a missing HTTPS credential fails at once
        # instead of waiting on a Username prompt nobody may be watching; the
        # output is kept in the private git dir, where the push watcher reads
        # an auth failure and says how to fix it (session.push_failed).
        _send_to_shell(name, _live_stage.push_command(wt))
        # The push is fire-and-forget into the shell — the branch is NOT on
        # origin yet when we return here. A one-shot cache pop would just let the
        # next poll re-cache the stale/None SHA for ~10s, stalling the Make PR
        # button. Instead mark the branch pending so every poll re-queries origin
        # until the push actually lands. Keyed by the LIVE branch — the stored
        # inst.Branch can drift when the user switches branches in the workspace.
        mark_origin_push_pending(wt, _current_branch(wt) or inst.Branch or "")
        return None

    err = await asyncio.to_thread(_do)
    if err is not None:
        return JSONResponse({"error": err}, status_code=500)
    _forget_probes(title)
    # Watch for the branch reaching origin, so "pushed" (and with it the Make PR
    # step) appears as soon as it is true.
    _live_stage.watch(title, wt, "push")
    return JSONResponse({"ok": True, "tmux_name": _shell_tmux_name(title)})


@app.post("/api/instances/{title}/rebase-remote")
async def instance_rebase_remote(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """``git pull --rebase <remote> <branch>`` in the worktree — the way out
    of a push refused as ``diverged`` (see core.shared_branch). ``remote``
    (optional, default ``origin`` — where the Push button pushes) must be a
    remote of the worktree; the branch is the one checked out.

    200 ``{"ok", "head", "behind", "row"}``. On a conflict the rebase is
    aborted (the tree and HEAD are exactly as before) and the answer is 409
    ``{"error", "conflicts": [paths]}`` so the person or the agent resolves
    it; 409 too for uncommitted tracked changes or a rebase already in
    progress. Never pushes, never force-pushes."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "push")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt or not os.path.isdir(wt):
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    if _snapshot_activity(title) == "working":
        # A rebase (and its abort, a hard reset) under an agent that is editing
        # files would throw its edits away.
        return JSONResponse(
            {"error": "the agent is working — rebase once its turn ends", "busy": True},
            status_code=409,
        )
    branch = await asyncio.to_thread(_current_branch, wt)
    if not branch:
        return JSONResponse(
            {"error": "no branch checked out (detached HEAD)"}, status_code=409
        )
    remote = str((payload or {}).get("remote") or "origin").strip()
    if remote not in await asyncio.to_thread(_shared_branch.remote_names, wt):
        return JSONResponse({"error": "unknown remote: %s" % remote}, status_code=400)
    status, body = await asyncio.to_thread(
        _shared_branch.rebase_remote, wt, remote, branch
    )
    _forget_probes(title)
    if status == 200:
        body["row"] = await asyncio.to_thread(_republish_session, title)
    return JSONResponse(body, status_code=status)


@app.get("/api/instances/{title}/branches")
async def instance_branches(title: str) -> JSONResponse:
    """Branches this session can open a PR into — the Make-PR dialog's dropdown.

    Remote heads on ``origin`` (authoritative for "a branch that exists to merge
    into"); falls back to local branches when origin is unreachable so the list
    is never blank. Also returns the session's own branch (never a valid target)
    and the current default base, so the dialog can pre-select and warn."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)

    def _list_branches():
        names: list = []
        cp = _run_capped(
            ["git", "-C", wt, "ls-remote", "--heads", "origin"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        if cp.returncode == 0:
            prefix = "refs/heads/"
            for line in cp.stdout.decode("utf-8", "replace").splitlines():
                ref = line.split("\t")[-1].strip()
                if ref.startswith(prefix):
                    names.append(ref[len(prefix) :])
        if not names:  # offline / no origin — fall back to local heads
            cp2 = _run_capped(
                [
                    "git",
                    "-C",
                    wt,
                    "for-each-ref",
                    "--format=%(refname:short)",
                    "refs/heads",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            if cp2.returncode == 0:
                names = [
                    b.strip()
                    for b in cp2.stdout.decode("utf-8", "replace").splitlines()
                    if b.strip()
                ]
        return sorted(set(names))

    branches = await asyncio.to_thread(_list_branches)
    current = await asyncio.to_thread(_current_branch, wt) or inst.Branch or ""
    # A settings parse plus up to a few git processes: off the event loop, so
    # every pane's output doesn't wait behind the dialog opening.
    choice = await asyncio.to_thread(_pr_base_choice, wt, inst)
    # ``note`` / ``error`` are the plain sentences the dialog shows under the
    # picker: a configured branch this repository lacks was passed over, or
    # nothing resolved at all (then the user picks one here).
    return JSONResponse(
        {
            "branches": branches,
            "current": current,
            "default": choice.branch,
            "why": choice.why,
            "note": choice.note,
            "error": choice.error,
        }
    )


# The one remedy sentence every "MindFlock can't do the GitHub half itself"
# message ends with. Kept in one place because it is asserted verbatim in the
# tests and quoted in the docs: both rungs are optional and either one fixes it.
_PR_REMEDY = (
    "add a GitHub token in Settings → Connections → GitHub → Connect, "
    "or install the GitHub CLI"
)
#: Caps on make-pr's optional title / body overrides (GitHub's own body limit
#: is 65536 characters).
_PR_TITLE_MAX = 256
_PR_BODY_MAX = 60000


def _pr_browser_fallback(wt: str, base: str, branch: str) -> JSONResponse:
    """200 + a prefilled compare page when neither gh nor a token is around.

    Deliberately NOT an error status. The user's push already worked (pushing
    is always plain ``git push``), and the PR is one click away on the compare
    page GitHub prefills from the branch — so this is a handoff, not a failure,
    and the UI renders it as a link rather than a red toast."""
    url = _remote_url.compare_url(_github_pr.origin_url(wt), base, branch)
    # Only promise the compare link when there IS one (a non-GitHub origin
    # has none: the branch is pushed, and the PR is opened on its host).
    tail = (
        ". The compare link opens a pull request prefilled from this branch."
        if url
        else ". The branch is pushed — open the pull request on its host."
    )
    return JSONResponse(
        {
            "ok": False,
            "compare_url": url,
            "message": "MindFlock could not open the pull request for you — "
            + _PR_REMEDY
            + tail,
        }
    )


@app.post("/api/instances/{title}/make-pr")
async def instance_make_pr(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Open a PR into the base branch (auto title/body from the branch's commits).

    Three rungs, in order: ``gh`` when it is installed and authenticated, then
    the GitHub REST API with a resolved token, then the browser (a prefilled
    compare URL). gh stays first because it carries the user's own credentials
    and needs nothing configured — but its ABSENCE is never an error, which is
    the whole point: an SSH-remote user who never installed it can still open
    PRs from here.

    ``payload.base`` (the branch chosen in the Make-PR dialog) wins over every
    other source; blank/absent falls through to the configured default and then
    the session's fork-point (the prior behaviour).

    ``payload.title`` / ``payload.body`` (optional strings, capped at 256 /
    60000 chars) replace the commit-derived title / body on both the gh and
    the REST rung; the half not given still comes from the commits. The
    MindFlock MCP's ``ship_session`` sends a worker's report as the body."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "opening a PR")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    # An explicit base from the dialog wins; then a configured default PR base
    # (Settings → "Default PR base branch"), so plain worktree sessions can PR
    # into a fixed branch (e.g. staging) instead of whatever they were cut from;
    # blank falls through to the per-session base (K1) — the prior behaviour.
    chosen = (payload or {}).get("base")

    def _base_and_branch():
        picked = (chosen or "").strip()
        choice = (
            _repo_base.BaseChoice(picked, "picked")
            if picked
            else _pr_base_choice(wt, inst)
        )
        # PR the branch the worktree is *actually* on — the stored inst.Branch
        # can drift when the worktree is switched, which would PR the wrong one.
        return choice, _current_branch(wt) or inst.Branch or ""

    # Up to ~5 git processes plus a settings parse: one hop off the event loop
    # so every pane's output doesn't wait behind them.
    choice, branch = await asyncio.to_thread(_base_and_branch)
    base = choice.branch
    if not base:
        # Never hand git a branch that does not exist: say what to set instead.
        return JSONResponse({"error": choice.error}, status_code=409)
    if not branch or branch == base:
        return JSONResponse(
            {
                "error": "cannot open a PR: this session is on the base branch "
                "'%s' — a branch can't be PR'd into itself. Switch the "
                "session to a feature branch first." % base
            },
            status_code=409,
        )
    gate = await _red_zone_gate(inst, wt, payload, branch)
    if gate is not None:
        return gate
    # Optional title / body overrides (the MindFlock MCP passes a worker's
    # report as the body). Absent, both come from the branch's commits, as
    # before. Strings only — they go to gh as single argv items, never a shell.
    pr_title = (payload or {}).get("title") or ""
    pr_body = (payload or {}).get("body") or ""
    if not isinstance(pr_title, str) or not isinstance(pr_body, str):
        return JSONResponse(
            {"error": "title and body must be strings"}, status_code=400
        )
    pr_title = pr_title.strip()[:_PR_TITLE_MAX]
    pr_body = pr_body.strip()[:_PR_BODY_MAX]

    def _do_gh():
        argv = ["gh", "pr", "create", "--base", base, "--head", branch]
        if pr_title or pr_body:
            # gh's --fill can't be mixed with an explicit body, so fill the
            # other half the same way the REST rung does.
            filled = _github_pr._fill(wt, base, branch)
            if filled is None:
                return 1, "no commits between %s and %s" % (base, branch)
            argv += [
                "--title",
                pr_title or filled[0],
                "--body",
                pr_body or filled[1],
            ]
        else:
            argv.append("--fill")
        cp = _run_capped(
            argv,
            cwd=wt,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
        out = cp.stdout.decode("utf-8", "replace").strip()
        return cp.returncode, out

    # (a) gh, (b) REST, (c) the browser — first rung that can run, wins.
    url, rc, out, handoff = None, 0, "", None
    if gh_available():
        rc, out = await asyncio.to_thread(_do_gh)
        if rc == 0 and out:
            url = out.splitlines()[-1]
    else:
        overrides = {k: v for k, v in (("title", pr_title), ("body", pr_body)) if v}
        res = await _github_pr.create_pr(wt, base, branch, **overrides)
        if res.unavailable:
            # No gh AND no token: hand the browser the prefilled compare page
            # rather than telling the user to go install something.
            handoff = _pr_browser_fallback(wt, base, branch)
        else:
            rc, out, url = (0 if res.ok else 1), res.error, res.url

    _PR_CACHE.pop(branch, None)  # force a fresh stage read next poll
    _MERGE_STATE_CACHE.pop(branch, None)
    _forget_probes(title)
    if handoff is not None:
        return handoff
    if rc != 0:
        # A currently-open PR is the expected bounce — surface its URL. A
        # merged/closed PR is *not* a bounce: the refusal has another reason
        # (usually no new commits), so fall through to the error message.
        existing = await asyncio.to_thread(_pr_info, wt, branch, True)
        if existing and existing.get("state") == "OPEN" and existing.get("url"):
            return JSONResponse(
                {"ok": True, "url": existing["url"], "note": "PR already open"}
            )
        # gh says "no commits between", the API says "No commits between" —
        # match either, so the friendly message doesn't depend on which rung ran.
        low = out.lower()
        if "could not find any commits" in low or "no commits between" in low:
            msg = (
                "nothing to PR: no commits between %s and %s — this branch's "
                "work may already be merged." % (base, branch)
            )
        else:
            # Transport-agnostic lead-in, then whatever the tool actually said.
            msg = "failed to open a pull request"
            if out:
                msg += ": " + out
        return JSONResponse({"error": msg}, status_code=400)
    out_body = {"ok": True, "url": url}
    if choice.note:
        # "Using main: this repository has no staging branch" — said once,
        # where the PR was opened (the ship dialog's toast, the route stop).
        out_body["base_note"] = choice.note
    return JSONResponse(out_body)


def _merge_browser_fallback(
    wt: str, branch: str, pr_url: Optional[str]
) -> JSONResponse:
    """200 + a link to the PR when neither gh nor a token can merge it.

    Same handoff shape as :func:`_pr_browser_fallback`: merging is one click on
    the PR page, so the UI links out instead of reporting a failure. When the
    PR itself couldn't be looked up either, the repo's PR list filtered to this
    branch is the closest thing we can point at."""
    return JSONResponse(
        {
            "ok": False,
            "pr_url": pr_url
            or _remote_url.pr_list_url(_github_pr.origin_url(wt), branch),
            "message": "MindFlock could not merge the pull request for you — "
            + _PR_REMEDY
            + ". The link opens the pull request on GitHub.",
        }
    )


@app.post("/api/instances/{title}/merge-pr")
async def instance_merge_pr(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Merge the branch's PR into the base (a true merge commit). Confirmed in
    the UI; surfaces the underlying refusal (e.g. if the repo requires
    squash/review).

    Same three rungs as :func:`instance_make_pr` — ``gh``, then REST with a
    resolved token, then a link to the PR so the user can press Merge there.
    A red-zone file committed on the pushed branch refuses with 409 unless the
    payload carries ``override_red_zones: true``."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "merging a PR")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    # Merge the PR of the branch the worktree is *actually* on — the stored
    # inst.Branch can drift when the user switches branches in the workspace,
    # which would merge the wrong branch's PR.
    branch = await asyncio.to_thread(_current_branch, wt) or inst.Branch or ""
    gate = await _red_zone_gate(inst, wt, payload, branch)
    if gate is not None:
        return gate

    def _do_gh():
        cp = _run_capped(
            ["gh", "pr", "merge", branch, "--merge"],
            cwd=wt,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
        return cp.returncode, cp.stdout.decode("utf-8", "replace").strip()

    if gh_available():
        rc, out = await asyncio.to_thread(_do_gh)
    else:
        # REST merges by PR NUMBER, so the branch has to be resolved to its PR
        # first — the same lookup the stage chip already uses.
        found = await _github_pr.find_pr(wt, branch)
        number = (found or {}).get("number")
        res = (
            await _github_pr.merge_pr(wt, number)
            if number
            else _github_pr.PRResult(unavailable=True)
        )
        if res.unavailable:
            _PR_CACHE.pop(branch, None)
            return _merge_browser_fallback(wt, branch, (found or {}).get("url"))
        rc, out = (0 if res.ok else 1), res.error

    _PR_CACHE.pop(branch, None)
    if rc != 0:
        msg = "failed to merge the pull request"
        return JSONResponse(
            {"error": (msg + ": " + out) if out else msg}, status_code=400
        )

    def _post_merge() -> str:
        # The flow for this branch is done — reset it to the top. Clear any
        # commit-status leftover and drop the branch's remote-SHA answer.
        try:
            os.unlink(_commit_file(wt, _COMMIT_STATUS_FILE))
        except OSError:
            pass
        _ORIGIN_SHA_CACHE.pop((wt, branch), None)
        return _default_pr_base(wt, inst) or ""

    def _fetch_base(base: str) -> None:
        # Refresh origin/<base> so _commits_beyond_base stops counting the
        # just-merged commits (otherwise the pill lands back on "pushed",
        # offering Make PR again, until the user happens to fetch). Behind
        # the answer: the merge has landed, and a fetch from a slow remote
        # (up to 120 s) is not something the person waits for. The row is
        # read again when it is done.
        try:
            _run_capped(  # best-effort; a failure just leaves the old lag
                ["git", "-C", wt, "fetch", "origin", base],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=120,
            )
        except Exception:  # noqa: BLE001
            pass
        try:
            _forget_probes(title)
            _republish_session(title)
        except Exception:  # noqa: BLE001
            pass

    base = await asyncio.to_thread(_post_merge)
    _forget_probes(title)
    if base:
        _run_behind(lambda: _fetch_base(base), "merge-fetch")
    # Shipped: the ticket's claim label comes off (tracker_claims; the
    # assignment stays). A no-op for a session that mirrored nothing.
    _release_tracker_claim(title)
    # `base` names where it landed, for the UI's "Merged x into main".
    return JSONResponse({"ok": True, "base": base or ""})


def _run_behind(fn, name: str) -> None:
    """Run ``fn`` after the answer, on a thread of its own (work a person
    does not wait for: a post-merge fetch). Inline under pytest
    (``session_teardown.INLINE``), where a test reads the result at once.
    ``fn`` must not raise."""
    if _session_teardown.INLINE:
        fn()
        return
    threading.Thread(target=fn, name=name, daemon=True).start()


@app.post("/api/instances/{title}/fast-track")
async def instance_fast_track(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Arm the autopilot for this session: carry it to ``depth`` and stop.

    Arm-and-WAIT, deliberately: pressing this while the agent is still working
    records the target and lets the driver commit once the agent is verifiably
    done, rather than committing a half-written tree. That is also what makes this
    button and the intake option the same mechanism — the only difference is
    whether the session exists yet.

    ``depth`` defaults to the configured rung (Settings → Workspace, itself
    defaulting to "pr"). A commit message is required only when there is
    uncommitted work AND nothing is on disk to reuse — the same rule
    ``POST /commit`` already applies.
    """
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "autopilot")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    body = payload or {}
    raw_depth = body.get("depth") or _fasttrack_depth()
    depth = _autopilot.normalize_depth(raw_depth)
    if depth not in _autopilot.DEPTHS:
        return JSONResponse({"error": "unknown depth: %s" % raw_depth}, status_code=400)
    if depth == "agent":
        return JSONResponse(
            {"error": "the agent rung is for intake — this session already exists"},
            status_code=400,
        )
    lane = _lanes.lane_of_depth(depth)
    refused = await asyncio.to_thread(_lane_refusal, title, lane)
    if refused is not None:
        return refused
    by = _lane_chooser(body.get("by"))
    # The compatible alias never LOWERS a guard: an "ask me before it ships"
    # someone chose stays on (unticking it is a /lane call with ask_first).
    prev = await asyncio.to_thread(_autopilot.get, title)
    ask_first = bool(prev.get("ask_first")) if prev else None
    try:
        held, ask_first = await asyncio.to_thread(
            _team_run_driver.user_lane, title, lane, ask_first
        )
    except _team_run_driver.RunError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    if held:
        return JSONResponse(
            {
                "error": "its team run is paused — the route is kept and starts again on resume",
                "held": True,
            },
            status_code=409,
        )
    # The lane machinery owns the arm (message rules included) — this route is
    # its oldest caller and stays as the compatible alias of POST /lane.
    try:
        rec = await asyncio.to_thread(
            lambda: _lanes.arm_session(
                title,
                lane,
                ask_first=bool(ask_first),
                message=str(body.get("message") or ""),
                base=str(body.get("base") or ""),
                by=by,
            )
        )
    except _lanes.LaneError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    if rec is None:
        return JSONResponse({"error": "could not put it on the route"}, status_code=500)
    # Cheap: no probes, no network. Arming changes a field in a JSON file, so the
    # press must not wait on a PR lookup (that cost ~700ms on a cold cache, ON the
    # event loop). The response carries the authoritative record so the client can
    # settle its toggle without a follow-up read.
    _publish_autopilot(title)
    return JSONResponse({"ok": True, "autopilot": _autopilot_dto(title)})


@app.post("/api/instances/{title}/lane")
async def instance_set_lane(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Choose this session's ship lane: ``{"lane": "leave"|"commit"|"push"|
    "pr"|"merge", "ask_first": bool}`` → ``{"ok", "lane", "autopilot"}``.

    The lane is carried out by the autopilot (``core.lanes``): arm-and-wait,
    exactly like ``/fast-track``, which stays as its compatible alias.
    ``leave`` disarms (``lane`` comes back null). ``ask_first`` holds the run
    one rung short of its first outward step and parks it in the bell for
    your go (``POST /ship-now``)."""
    peer_err = _peer_guard.title_refusal(title, "ship lanes")
    if peer_err is not None:
        return peer_err
    if not git_available():
        return _no_git_response()
    body = payload or {}
    lane = _lanes.normalize_lane(body.get("lane"))
    if not lane:
        return JSONResponse(
            {"error": "unknown lane — pick one of: " + ", ".join(_lanes.LANES)},
            status_code=400,
        )
    ask_first = body.get("ask_first", False)
    if not isinstance(ask_first, bool):
        return JSONResponse({"error": "ask_first must be a boolean"}, status_code=400)
    refused = await asyncio.to_thread(_lane_refusal, title, lane)
    if refused is not None:
        return refused
    try:
        held, _ask = await asyncio.to_thread(
            _team_run_driver.user_lane, title, lane, ask_first
        )
    except _team_run_driver.RunError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    if held:
        # A paused group's member: the choice is on the task and is armed on
        # resume — nothing ships while the group is paused.
        return JSONResponse(
            {
                "ok": True,
                "held": True,
                "lane": _row_lane(title),
                "autopilot": _autopilot_dto(title),
            }
        )
    try:
        await asyncio.to_thread(
            lambda: _lanes.arm_session(
                title,
                lane,
                ask_first=ask_first,
                message=str(body.get("message") or ""),
                base=str(body.get("base") or ""),
                by=_lane_chooser(body.get("by")),
            )
        )
    except _lanes.LaneError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    _publish_autopilot(title)
    return JSONResponse(
        {
            "ok": True,
            "lane": _lanes.lane_dto(title),
            "autopilot": _autopilot_dto(title),
        }
    )


def _ship_ask_first() -> bool:
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().repository.ship_ask_first is True
    except Exception:  # noqa: BLE001 — New starts unticked, as in 0.24
        return False


def _template_schedule_usage_skip() -> int:
    from backend.web.core import template_schedule as _ts

    return _ts.usage_skip_default()


def _default_route() -> str:
    """Settings › Routes & checks "Default route for new sessions": a saved
    route's id, else ``"none"`` (Just the agent) — blank, unreadable, or a
    route since deleted. Read fresh, like every settings consumer."""
    try:
        from backend.config import settings as _settings

        rid = str(_settings.load_settings().repository.default_route or "").strip()
    except Exception:  # noqa: BLE001
        return _lanes.JUST_THE_AGENT
    if not rid or _lanes.lane_of_route(rid) == "leave":
        return _lanes.JUST_THE_AGENT
    try:
        return rid if _flights.get_plan(rid) is not None else _lanes.JUST_THE_AGENT
    except Exception:  # noqa: BLE001
        return _lanes.JUST_THE_AGENT


def _lane_chooser(raw) -> str:
    """Who is choosing a lane: ``"agent:<title>"`` when the MindFlock MCP says
    so for a live session (its ``set_autopilot``), else the user."""
    by = str(raw or "").strip()
    if by.startswith("agent:") and by[len("agent:") :] in ENGINE.instances:
        return by
    return "user"


def _lane_refusal(title: str, lane: str, ship: bool = False):
    """409 when ``title`` is a COPY window of a branch another window drives:
    arming it would put two drivers on one tree. "Leave it" (which only
    disarms) is always allowed. None = go ahead."""
    if lane == "leave" and not ship:
        return None
    try:
        sharer = _lanes.shared_checkout(title)
    except Exception:  # noqa: BLE001
        sharer = ""
    if sharer:
        return JSONResponse(
            {
                "error": "%s works in this same folder — shipping by itself here would commit "
                "both sessions' work as one; start this session in its own "
                "worktree to let it ship by itself" % sharer,
                "shared_with": sharer,
            },
            status_code=409,
        )
    try:
        driver = _lanes.branch_driver(title)
    except Exception:  # noqa: BLE001 — no answer: do not block
        driver = ""
    if not driver:
        return None
    return JSONResponse(
        {
            "error": "%s drives this branch — set its lane or ship it from that "
            "window (a copy window is never armed)" % driver,
            "driver": driver,
        },
        status_code=409,
    )


#: Why ``ship-now`` refuses, by the agent's activity: shipping now would take
#: half-finished work (or answer a dialog by committing under it).
_SHIP_NOW_BLOCKED = {
    "working": "the agent is mid-turn — stop it first",
    "clarify": "the agent is waiting on a prompt — answer it first",
    "limit": "the agent stopped at its usage limit — its work may be unfinished",
}


@app.post("/api/instances/{title}/ship-now")
async def instance_ship_now(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Ship what is there now: arm the session's lane (or ``{"lane": ...}``)
    WITHOUT the idle dwell and without "ask first" — the approval behind the
    bell's Commit / Open the PR (``{"commit_message": ...}`` commits the
    card's edited message as written), and "take what's there now" from the
    pane menu. ``{"merge_here": true}`` with the commit lane: once committed,
    the run merges it into main on this computer (core.merge_here). 409
    while the agent is mid-turn."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "shipping")
    if peer_err is not None:
        return peer_err
    try:
        wt = inst.GetWorktreePath()
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)
    activity = await asyncio.to_thread(_agent_activity, inst, title)
    if activity in _SHIP_NOW_BLOCKED:
        return JSONResponse(
            {"error": _SHIP_NOW_BLOCKED[activity], "activity": activity},
            status_code=409,
        )
    body = payload or {}
    message = body.get("commit_message", "")
    if not isinstance(message, str):
        return JSONResponse(
            {"error": "commit_message must be a string"}, status_code=400
        )
    refused = await asyncio.to_thread(_lane_refusal, title, "", True)
    if refused is not None:
        return refused
    try:
        await asyncio.to_thread(_team_run_driver.user_lane, title, "", None, True)
    except _team_run_driver.RunError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    try:
        await asyncio.to_thread(
            lambda: _lanes.ship_now(
                title,
                str(body.get("lane") or ""),
                message=message.strip()[:5000],
                merge_here=bool(body.get("merge_here")),
            )
        )
    except _lanes.LaneError as err:
        return JSONResponse({"error": err.message}, status_code=err.status)
    _publish_autopilot(title)
    return JSONResponse(
        {"ok": True, "lane": _lanes.lane_dto(title), "autopilot": _autopilot_dto(title)}
    )


@app.post("/api/instances/{title}/merge-here")
async def instance_merge_here(title: str) -> JSONResponse:
    """Merge the session's branch into its base on this computer, for a
    project with no remote (core.merge_here: the Git menu's "Merge into
    <base> here"; a Yes on its check card does the same once committed) →
    ``{"ok", "result", "how", "says", "base", "branch"}``. 409 with the
    words when it is refused (uncommitted changes in the way, a merge under
    way, a remote to ship through) or conflicts (aborted: nothing changed)."""
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "merging")
    if peer_err is not None:
        return peer_err
    res = await asyncio.to_thread(_merge_here.merge_session, title)
    _publish_autopilot(title)
    if res.get("result") in ("merged", "up_to_date"):
        return JSONResponse(dict(res, ok=True))
    return JSONResponse(
        {
            "error": str(res.get("says") or "couldn't merge"),
            "code": str(res.get("result") or "error"),
            "files": list(res.get("files") or []),
            "base": res.get("base") or "",
        },
        status_code=409,
    )


@app.delete("/api/instances/{title}/fast-track")
async def instance_fast_track_cancel(title: str) -> JSONResponse:
    """Disarm the autopilot. Anything already typed into the shell keeps running —
    this stops the driver from taking the NEXT step, which is the only thing it
    controls."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    stopped = await asyncio.to_thread(_autopilot.disarm, title)
    _publish_autopilot(title)
    return JSONResponse({"ok": True, "stopped": bool(stopped)})


# --- Phone pairing (/pair, the pair call, hello, https): core/mobile_pair.py ---
app.include_router(_mobile_pair.router)
# --- Team runs + the outbox: routes/team_runs.py ------------------------------
app.include_router(_team_runs_routes.router)
# --- Flights: routes/flights.py ------------------------------------------------
app.include_router(_flights_routes.router)
app.include_router(_sky_routes.router)
app.include_router(_speech_routes.router)

# --- Voice mode (talking to a session from the phone): routes/voice.py --------
app.include_router(_voice_routes.router)

# --- Flock mode (every prompt asks for MindFlock workers): routes/flock.py -----
app.include_router(_flock_routes.router)

# --- Per-session memory + its history: routes/memory.py ------------------------
app.include_router(_memory_routes.router)

# --- Disk cleanup (the worktree garbage collector): routes/cleanup.py ---------
app.include_router(_cleanup_routes.router)
# --- A changed file's facts for the Diff tab: routes/file_facts.py ----------
app.include_router(_file_facts_routes.router)
# --- Two sessions, one file: the order: routes/overlap.py (T-178) ---------
app.include_router(_overlap_routes.router)
# --- A team is one thing: core/team_ops.py (T-180) ---------------------
app.include_router(_team_ops.router)
app.include_router(_fair_share_routes.router)

# --- MindFlock's own memory (core.self_watch): routes/self_watch.py ---------
app.include_router(_self_watch_routes.router)

# --- The hub (shared files, images and snippets): routes/hub.py -------------
app.include_router(_hub_routes.router)

# --- Feedback (report a MindFlock problem or idea): routes/feedback.py ------
app.include_router(_feedback_routes.router)
# --- Help › Report a problem (cleaned log tail, versions): routes/help_report.py
app.include_router(_help_report_routes.router)

# --- Ask how something works (questions about MindFlock): routes/help.py -----
app.include_router(_help_routes.router)

# --- Review notes on the Diff tab (sent to the agent as one batch):
# routes/review_notes.py ---------------------------------------------------
app.include_router(_review_notes_routes.router)
# routes/workspace_files.py -------------------------------------------------
app.include_router(_workspace_files_routes.router)

# The "Couldn't do" list (routes/couldnt_do; core.couldnt_do).
from backend.web.routes import delete_check as _delete_check_routes  # noqa: E402

app.include_router(_delete_check_routes.router)
from backend.web.routes import couldnt_do as _couldnt_do_routes  # noqa: E402
from backend.web.routes import unattended as _unattended_routes  # noqa: E402

app.include_router(_couldnt_do_routes.router)
# --- What scheduled jobs cost (duration, tokens, % of the limits):
# routes/job_usage.py ---------------------------------------------------------
from backend.web.routes import job_usage as _job_usage_routes  # noqa: E402

app.include_router(_job_usage_routes.router)
# --- The Router window (one box, the right session): routes/router.py -------
from backend.web.routes import router as _router_routes  # noqa: E402

app.include_router(_router_routes.router)
# --- The words in a tile's input box (wave 1.36): routes/tile_draft.py -----
from backend.web.routes import tile_draft as _tile_draft_routes  # noqa: E402

app.include_router(_tile_draft_routes.router)
# --- Dispatch (one message, each thought placed): routes/dispatch.py -------
from backend.web.routes import dispatch as _dispatch_routes  # noqa: E402

app.include_router(_dispatch_routes.router)
# --- Home (one thread of what was sent, every computer): routes/home.py ---
from backend.web.routes import home as _home_routes  # noqa: E402

app.include_router(_home_routes.router)
# --- The work box's four destinations: routes/work.py -----------------------
from backend.web.routes import work as _work_routes  # noqa: E402

app.include_router(_work_routes.router)
# --- The idea backlog: routes/ideas.py (core.idea_backlog) -----------------
from backend.web.routes import ideas as _ideas_routes  # noqa: E402

app.include_router(_ideas_routes.router)

# --- Start right: the page that shows it working (core/start_right.py) -------
from backend.web.routes import start_right as _start_right_routes  # noqa: E402

app.include_router(_start_right_routes.router)
# --- The first run's project step: routes/projects.py (core.project_pick) ---
from backend.web.routes import projects as _projects_routes  # noqa: E402

app.include_router(_projects_routes.router)
# The first start: Home's one line on a new install (core.first_start).
from backend.web.routes import first_start as _first_start_routes  # noqa: E402

app.include_router(_first_start_routes.router)
# --- Projects, seen through to the finish line: routes/project_board.py ------
from backend.web.routes import project_board as _project_board_routes  # noqa: E402

app.include_router(_project_board_routes.router)
# --- Open work, really done (wave 1.28): routes/work_open.py ---------------
from backend.web.routes import work_open as _work_open_routes  # noqa: E402

app.include_router(_work_open_routes.router)
# --- Unattended runs that didn't succeed: routes/unattended.py ---------------
app.include_router(_unattended_routes.router)
# --- Decision cards, built once for every surface: routes/decisions.py -------
from backend.web.routes import decisions as _decisions_routes  # noqa: E402

app.include_router(_decisions_routes.router)
# The iPhone app's card answer and widget summary: routes/phone_app.py (T-153).
from backend.web.routes import phone_app as _phone_app_routes  # noqa: E402

app.include_router(_phone_app_routes.router)
# The Ask-me answer for a switch at a usage limit (core.limit_switch).
from backend.web.routes import limit_switch as _limit_switch_routes  # noqa: E402

app.include_router(_limit_switch_routes.router)
# --- While you were away, after an absence: routes/away.py (core.away) ---------
from backend.web.routes import away as _away_routes  # noqa: E402

app.include_router(_away_routes.router)
# --- Guard hooks the person configures (owner-only): routes/user_guards.py ---
from backend.web.core import user_guards as _user_guards  # noqa: E402
from backend.web.routes import user_guards as _user_guards_routes  # noqa: E402

app.include_router(_user_guards_routes.router)

# --- Detected listening ports per session (on-screen rows only): routes/session_ports.py
from backend.web.routes import session_ports as _session_ports_routes  # noqa: E402

app.include_router(_session_ports_routes.router)
from backend.web.routes import ports as _ports_routes  # noqa: E402  (GET /api/ports)

app.include_router(_ports_routes.router)
# --- Sign in another of your computers' accounts from here: routes/remote_login.py
from backend.web.routes import remote_login as _remote_login_routes  # noqa: E402

app.include_router(_remote_login_routes.router)

# --- Add a device over SSH (owner-only; its router's lifespan adopts/stops the
# supervised ssh forwards): routes/ssh_device.py, core/ssh_device.py ----------
from backend.web.routes import ssh_device as _ssh_device_routes  # noqa: E402

app.include_router(_ssh_device_routes.router)

# --- Placement across your devices (capability reports, Auto, handoff; its
# router's lifespan runs the report exchange and the overload watch):
# routes/placement.py, core/placement*.py ---------------------------------------
from backend.web.routes import placement as _placement_routes  # noqa: E402

app.include_router(_placement_routes.router)

# --- Moving running sessions between devices (handoff, undo, offload
# proposals): routes/placement_moves.py, core/placement_handoff.py ------------
from backend.web.routes import placement_moves as _placement_moves_routes  # noqa: E402

app.include_router(_placement_moves_routes.router)
# A move kept until the session's next pause; Never move this one:
# routes/move_wait.py, core/move_wait.py
from backend.web.routes import move_wait as _move_wait_routes  # noqa: E402

app.include_router(_move_wait_routes.router)

# --- PR checks, Fix checks / Resolve comments, PR watch: core/pr_checks.py,
# core/pr_watch.py (each module carries its own router) -----------------------
from backend.web.core import pr_checks as _pr_checks  # noqa: E402
from backend.web.core import pr_watch as _pr_watch  # noqa: E402

app.include_router(_pr_checks.router)
app.include_router(_pr_watch.router)

# --- Reports › Projects and Work's project filter: core/project_stats.py ------
from backend.web.core import project_stats as _project_stats  # noqa: E402

app.include_router(_project_stats.router)


# --- Forced PR review (Intake → Pull requests) ----------------------------------
# The automated monitor silently skips PRs that are already in the processed
# ledger, not yours, or too young. These endpoints let the Settings screen show
# every open PR with the skip reason and force-start a review session for one,
# bypassing those filters (see backend.web.core.pr_review).

# PRs/issues/tickets with a force-start currently provisioning live in
# core.pending, which guards a double-click from provisioning the same
# workspace twice, renders the sidebar's provisioning row, and greens the
# sidebar bar's dot while the work is being brought in.


_OPEN_PRS_CACHE: dict = {}  # "v" -> (fresh_until_mono, payload); "task" -> refresh


# How long a fan-out payload counts as fresh, and how far past that it may
# still be SERVED (while a refresh runs behind the request). The settings
# panels unmount on close, so every visit used to pay the full sweep —
# measured at ~3s for the ticket fan-out. Anything older than the stale
# window is worth waiting for instead of showing.
_FANOUT_TTL = 20.0
_FANOUT_MAX_STALE = 300.0
# A sick upstream must not be hit harder than a healthy one: a client that is
# handed a stale payload comes back for the replacement, so without a backoff
# every one of those polls would re-arm a sweep for the whole stale window.
_FANOUT_ERROR_BACKOFF = 30.0
# One sweep may not wedge the panel forever. Without this a hung ls-remote
# holds the single-flight slot indefinitely, so no later refresh can start.
_FANOUT_SWEEP_TIMEOUT = 60.0


def _schedule_fanout_refresh(cache: dict, loader, ttl: float) -> None:
    """Refresh ``cache`` in the background, at most one sweep in flight.

    A failure leaves the stale payload in place (and expires nothing): the
    panel keeps showing the last known list rather than emptying itself
    because GitHub blipped. It also starts a backoff, so the next few reads
    serve that payload without asking the failing upstream again."""
    task = cache.get("task")
    if task is not None and not task.done():
        return

    async def _refresh() -> None:
        try:
            data = await asyncio.wait_for(loader(), _FANOUT_SWEEP_TIMEOUT)
            cache["v"] = (time.monotonic() + ttl, data)
            cache.pop("retry_after", None)
        except Exception as err:  # noqa: BLE001 — token / network / timeout
            cache["retry_after"] = time.monotonic() + _FANOUT_ERROR_BACKOFF
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("background fan-out refresh failed: %v", err)
        finally:
            cache.pop("task", None)

    cache["task"] = asyncio.create_task(_refresh())


async def _cached_fanout(
    cache: dict,
    loader,
    *,
    fresh: bool = False,
    ttl: float = _FANOUT_TTL,
    max_stale: float = _FANOUT_MAX_STALE,
) -> tuple[dict, bool]:
    """A settings panel's upstream fan-out, kept off the request path.

    Returns ``(payload, stale)``. Fresh hit → the cached payload. Past the TTL
    but inside the stale window → the stale payload plus a background refresh,
    so opening the panel does not wait on GitHub/the ticket sources. Nothing
    usable cached (or ``fresh``, from an explicit Refresh click) → await the
    sweep and let the loader's exception reach the 502 path.

    ``stale`` rides along in the response so the client can pull the fresh
    copy in a moment rather than sit on data it knows is being replaced."""
    if not fresh:
        now = time.monotonic()
        cached = cache.get("v")
        if cached is not None:
            if cached[0] > now:
                return cached[1], False
            if cached[0] + max_stale > now:
                # Still marked stale during a backoff — the payload really is
                # old — but no sweep is armed until the upstream gets a rest.
                if cache.get("retry_after", 0.0) <= now:
                    _schedule_fanout_refresh(cache, loader, ttl)
                return cached[1], True
    data = await loader()
    cache["v"] = (time.monotonic() + ttl, data)
    return data, False


# How each panel's rows describe the workspace a run of them would own. ONE
# definition per kind: the listing probes with it (to decide whether the row
# gets a Reopen button) and the reopen endpoint re-resolves with it (to find the
# directory the click meant). Two copies of these would let the button and the
# action disagree about which workspace a row is talking about.
def _ticket_workspace_args(row: dict) -> dict:
    return {
        "title": str(row.get("session") or ""),
        "branch": str(row.get("branch") or ""),
        "repo_url": str(row.get("repo_url") or ""),
        "strategy": str(row.get("strategy") or ""),
    }


def _pr_workspace_args(row: dict) -> dict:
    return {
        "title": str(row.get("session") or ""),
        "branch": str(row.get("head_ref") or ""),
        "workspace_path": str(row.get("workspace_path") or ""),
        # PR review always provisions its own clone of the head.
        "strategy": "clone",
    }


def _issue_workspace_args(row: dict) -> dict:
    return {
        "title": str(row.get("session") or ""),
        "branch": str(row.get("branch") or ""),
        "strategy": str(row.get("strategy") or ""),
    }


async def _annotate_workspaces(rows: list, resolve) -> None:
    """Stamp ``workspace`` onto the rows of a panel response that can be
    reopened rather than started over (see :mod:`backend.web.core.reopen`).

    Annotated here, on the per-request copies, for the same reason
    ``has_session`` is: the listing itself is cached for minutes, while a
    workspace can be deleted or a session closed at any moment, and a Reopen
    button pointing at a directory that is gone is worse than no button.

    Off the event loop, because it is blocking work whose size is the *panel's*,
    not the machine's: a thousand assigned tickets means a thousand ``isdir``
    probes and, when a base clone is involved, a ``git worktree list``. Run
    inline, that stalls every other request the open dialog fires alongside this
    one — which is most of what made opening Intake feel slow even on a warm
    cache.
    """
    try:
        await asyncio.to_thread(_reopen.annotate, rows, resolve)
    except Exception as err:  # noqa: BLE001 — never fail a listing over a probe
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("workspace annotation failed: %v", err)


@app.get("/api/github/prs")
async def github_open_prs(fresh: bool = False) -> JSONResponse:
    """Open PRs on the review repos, annotated with auto-review eligibility.

    The GitHub fan-out (user login + one list call per repo) is cached and
    served stale-while-revalidate (see ``_cached_fanout``); ``fresh=1`` is the
    Refresh button, which means what it says and waits for a real sweep.
    ``has_session`` is annotated on a per-request copy so it stays live even
    on cache hits."""
    try:
        data, stale = await _cached_fanout(
            _OPEN_PRS_CACHE, _pr_review.list_open_prs, fresh=fresh
        )
    except Exception as err:  # noqa: BLE001 — unconfigured / token / network
        return JSONResponse({"error": str(err)}, status_code=502)
    data = {**data, "stale": stale, "prs": [dict(p) for p in data.get("prs", [])]}
    for p in data.get("prs", []):
        p["has_session"] = p.get("session") in ENGINE.instances or _pending_has(
            p.get("session")
        )
    await _annotate_workspaces(data.get("prs", []), _pr_workspace_args)
    return JSONResponse(data)


@app.post("/api/github/prs/review")
async def github_force_review(payload: dict) -> JSONResponse:
    """Force-start a review session for one open PR, bypassing auto filters.
    The launch itself is ``core.pr_review.launch`` (``POST /api/flights/start``
    with a ``pr`` subject runs the same code); ``plan`` picks its flight."""
    if not git_available():
        return _no_git_response()
    payload = payload or {}
    repo = str(payload.get("repo", "") or "").strip()
    if not re.match(r"^[^\s/]+/[^\s/]+$", repo):
        return JSONResponse({"error": "repo must be owner/name"}, status_code=400)
    try:
        number = int(payload.get("number"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "number must be an integer"}, status_code=400)
    try:
        agent_override = _start_agent_override(payload)
        depth_override = _start_depth_override(payload)
        effort_override = _start_effort_override(payload)
        plan_override = _start_plan_override(payload)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    # This start's own pick, then this repo's card, then Intake → Pull
    # requests' screen-wide Agent CLI (same chain the auto monitor uses), then
    # the app-wide default. Mirrors the issue force-start below, which reads
    # the same chain. Resolved here because this start's effort has to be
    # translated into THAT CLI's spelling.
    program = (
        agent_override or _pr_review.review_agent(repo) or ENGINE.default_program()
    )
    try:
        body = await _pr_review.launch(
            repo,
            number,
            program=program,
            depth=depth_override,
            effort=effort_override,
            plan=plan_override,
        )
    except _pr_review.LaunchError as err:
        return JSONResponse(err.body, status_code=err.status)
    return JSONResponse(body, status_code=202)


# --- Ticket force-start (Intake → Tickets) --------------------------------
# The ticket twin of the PR force-review endpoints above: list every ticket
# assigned to you on the configured sources with the reason auto ingestion has
# or hasn't picked it up, and force-start a session for one, bypassing those
# filters (see backend.web.core.ticket_start).

_ASSIGNED_TICKETS_CACHE: dict = {}  # "v" -> (fresh_until_mono, payload)


@app.get("/api/tickets")
async def assigned_tickets(fresh: bool = False) -> JSONResponse:
    """Assigned tickets on the configured sources, annotated with auto-ingest
    eligibility. The provider fan-out (one search per source + a ls-remote per
    repo) is the slowest of the three panels — cached and served
    stale-while-revalidate, like the open-PRs panel; ``has_session`` is
    annotated on a per-request copy so it stays live even on cache hits."""
    try:
        data, stale = await _cached_fanout(
            _ASSIGNED_TICKETS_CACHE, _ticket_start.list_assigned_tickets, fresh=fresh
        )
    except Exception as err:  # noqa: BLE001 — unconfigured / network
        return JSONResponse({"error": str(err)}, status_code=502)
    data = {
        **data,
        "stale": stale,
        "tickets": [dict(t) for t in data.get("tickets", [])],
    }
    for t in data.get("tickets", []):
        t["has_session"] = t.get("session") in ENGINE.instances or _pending_has(
            t.get("session")
        )
    await _annotate_fleet_holders(data.get("tickets", []))
    await _annotate_workspaces(data.get("tickets", []), _ticket_workspace_args)
    data["source_status"] = await asyncio.to_thread(_ticket_source_status, data)
    return JSONResponse(data)


def _ticket_source_status(listing: dict) -> dict:
    """``{source key: {"connect_error", "last_test_ok", "last_test_at"}}`` for
    every CONFIGURED ticket source — so a source that cannot connect is never
    shown as "No tickets are assigned to you" (round 5).

    ``connect_error`` is ``"can't connect — <reason>"`` or ``None``. The reason
    is the listing's own error for that source; a source the listing did not
    reach (the cached fan-out predates it) falls back to its stored Test
    verdict, which is read fresh here, while one the listing reached cleanly
    is connected whatever an older Test said. ``last_test_ok`` /
    ``last_test_at`` restate that stored verdict (``None`` = never tested)."""
    try:
        from backend.config import settings as _settings

        sources = list(_settings.load_settings().ticketing.sources)
    except Exception:  # noqa: BLE001 — no settings yet: nothing configured
        return {}
    errors: dict = {}
    for e in listing.get("errors") or []:
        if isinstance(e, dict) and e.get("source"):
            errors.setdefault(str(e["source"]), str(e.get("error") or ""))
    listed = {str(k) for k in (listing.get("sources") or [])}
    out: dict = {}
    for src in sources:
        key = str(src.id or src.provider or "")
        if not key:
            continue
        test = src.last_test if isinstance(src.last_test, dict) else {}
        test_ok = bool(test["ok"]) if "ok" in test else None
        reason = None
        if key in errors:
            reason = errors[key] or "the tracker refused the request"
        elif key not in listed and test_ok is False:
            reason = str(test.get("message") or "") or "the last test failed"
        out[key] = {
            "connect_error": ("can't connect — %s" % reason) if reason else None,
            "last_test_ok": test_ok,
            "last_test_at": str(test.get("at") or "") or None,
        }
    return out


async def _annotate_fleet_holders(tickets: list) -> None:
    """Mark rows another of the user's devices already holds (fleet_claims):
    ``elsewhere`` names the device, the reason chip says so, and the row is no
    longer eligible — the queue view and the agent tools skip it."""
    try:
        fleet = await _fleet_claims.fleet_claims()
    except Exception:  # noqa: BLE001 — the listing never fails on a peer
        return
    if not fleet:
        return
    for t in tickets:
        if t.get("has_session"):
            continue
        claims = fleet.get(str(t.get("session") or ""))
        if not claims:
            continue
        claim = sorted(claims, key=lambda c: c["kind"] != "session")[0]
        t["elsewhere"] = {
            "device": claim["device"],
            "label": claim["label"],
            "kind": claim["kind"],
        }
        reason = _fleet_claims.describe(claim)
        t["reasons"] = [reason, *[r for r in (t.get("reasons") or []) if r != reason]]
        t["eligible"] = False


@app.get("/api/person")
def get_person() -> JSONResponse:
    """The person this device belongs to (core.person; docs/people.md):
    ``{"id", "name", "git_name", "git_email"}``. Shared by all of the
    person's devices; an identifier, never a credential."""
    return JSONResponse(_person.current())


@app.post("/api/person")
async def post_person(payload: dict, request: Request) -> JSONResponse:
    """``{name?, git_name?, git_email?}`` (``""`` clears; absent = unchanged)
    → the person. The id can't be set here: devices agree on it (pairing,
    then settings sync). Synced fields, so it needs what any synced setting
    needs (:func:`core.auth.may_configure`); 400 on a git email that isn't."""
    from backend.config import settings as _settings

    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    payload = payload if isinstance(payload, dict) else {}
    fields = {
        k: payload[k]
        for k in ("name", "git_name", "git_email")
        if k in payload and payload[k] is not None
    }
    try:
        out = await asyncio.to_thread(_person.update, **fields)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except _settings.SettingsUnreadable as err:
        return JSONResponse({"error": str(err)}, status_code=409)
    try:
        _settings_sync.local_change(["person.%s" % k for k in fields])
    except Exception:  # noqa: BLE001 — the save stands without the nudge
        pass
    return JSONResponse(out)


@app.get("/api/tickets/claims")
def ticket_claims() -> JSONResponse:
    """The tickets THIS device holds — what another of the user's devices asks
    before starting one (backend.web.core.fleet_claims)."""
    return JSONResponse(_fleet_claims.claims_json())


@app.get("/api/tickets/fleet-holder")
async def ticket_fleet_holder(
    request: Request, slug: str, since: float = 0.0
) -> JSONResponse:
    """Which other device holds ``slug`` (``{"holder": null}`` when none) —
    the ingestion pipeline's pre-launch check, asked of its own server. With
    ``since`` (this device's own in_flight marker time) only an older peer
    marker counts, which is what breaks a simultaneous start. Local callers
    only: a device relaying another's question would make it two hops."""
    if _remote.from_remote(request):
        return JSONResponse({"error": "local callers only"}, status_code=403)
    claim = await _fleet_claims.holder(slug, own_since=since or None, fresh=True)
    return JSONResponse(
        {"holder": claim, "reason": _fleet_claims.describe(claim) if claim else ""}
    )


@app.get("/api/epics")
async def list_epics(refresh: str = "") -> JSONResponse:
    """Intake → Epics (docs/epics.md): every not-done epic the person owns on
    each epics-capable source, each with the count of their own open stories,
    whether a lead session already works it, and whether it is in the
    source's auto-start ``epic_states``; plus ``sources`` (one per source)."""
    from backend.web.core import epic_start as _epics

    return JSONResponse(await _epics.list_epics(force=bool(refresh)))


@app.post("/api/epics/start")
async def start_epic(payload: dict) -> JSONResponse:
    """``{"source", "id"}`` → start the epic's LEAD session (docs/epics.md):
    202 ``{started, title, stories}``; 404/409/400 with ``error``."""
    from backend.web.core import epic_start as _epics

    body = payload or {}
    try:
        out = await _epics.launch(
            str(body.get("source") or ""), str(body.get("id") or "")
        )
    except _epics.EpicError as err:
        return JSONResponse(err.body, status_code=err.status)
    return JSONResponse(out, status_code=202)


async def _start_right_ticket(
    payload: dict,
    source: str,
    ticket_id: str,
    way: str,
    plan: str,
    chosen: bool,
    request: Request,
) -> Optional[JSONResponse]:
    """A ticket start that goes through Home (Start right) → its 202, or
    None to launch it as before. Only a person's plain start of a ticket
    whose ``title`` the page sent: Plan it first (``way: full``, or the
    Start right route picked), or a title that sizes as a feature. An
    agent's start, or one with its own agent/depth/effort/repo, launches as
    before (Start right's route when it was picked)."""
    from backend.web.core import start_right as _sr

    title = str(payload.get("title") or "").strip()[:300]
    if way == "just" or chosen or not title:
        return None
    hint = {
        "type": str(payload.get("type") or ""),
        "labels": (
            [str(x) for x in (payload.get("labels") or []) if x][:20]
            if isinstance(payload.get("labels"), list)
            else []
        ),
    }
    forced = way == "full" or plan == _sr.ROUTE_ID
    sized = _sr.size(title, hint)
    if not forced and sized["size"] != _sr.FEATURE:
        return None
    from backend.web.routes import home as _home_routes

    resp = await _home_routes.say(
        {
            "text": "%s %s" % (ticket_id, title),
            "mode": "auto",
            "via": "home",
            "pieces": [
                {
                    "quote": "%s %s" % (ticket_id, title),
                    "to": {
                        "kind": "ticket",
                        "source": source,
                        "id": ticket_id,
                        "title": title,
                    },
                    "picked": True,
                }
            ],
            "way": "full" if forced else "auto",
            "ticket": hint,
        },
        request,
        via_default="home",
    )
    if resp.status_code != 200:
        return resp
    try:
        entry = json.loads(resp.body or b"{}").get("entry") or {}
    except Exception:  # noqa: BLE001
        entry = {}
    return JSONResponse(
        {
            "started": False,
            "home": str(entry.get("id") or ""),
            "size": sized["size"] if not forced else _sr.FEATURE,
            "why": sized["why"],
            "words": "Answer a few questions in Home, or it starts by itself.",
        },
        status_code=202,
    )


@app.post("/api/tickets/start")
async def ticket_force_start(payload: dict, request: Request) -> JSONResponse:
    """Force-start a coding session for one ticket, bypassing auto filters.

    409 with ``claimed_by`` when the tracker says a teammate is on it
    (tracker_claims); ``override_claim: true`` starts it anyway — the owner's
    call only: never for an agent's start (lineage), and only with what any
    owner setting needs (``auth.may_configure``, else 403)."""
    if not git_available():
        return _no_git_response()
    payload = payload or {}
    source = str(payload.get("source", "") or "").strip()
    ticket_id = str(payload.get("id", "") or "").strip()
    if not source or not ticket_id:
        return JSONResponse({"error": "source and id are required"}, status_code=400)
    try:
        agent_override = _start_agent_override(payload)
        depth_override = _start_depth_override(payload)
        effort_override = _start_effort_override(payload)
        plan_override = _start_plan_override(payload)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    # A multi-repo source's ticket, started in a repo picked on the row
    # (validated against the source's repos by the launch).
    repo = payload.get("repo") or ""
    if not isinstance(repo, str):
        return JSONResponse({"error": "repo must be a string"}, status_code=400)
    # An agent starting the ticket as its own worker (parent / spawned /
    # report_back / note); all-empty for the Intake panel.
    lineage, lin_err = await _intake_lineage(payload)
    if lin_err is not None:
        return lin_err
    override_claim = bool(payload.get("override_claim"))
    if override_claim and (
        lineage.get("parent")
        or lineage.get("spawned")
        or not await _auth.may_configure(request.scope)
    ):
        return JSONResponse(
            {"error": "only the owner can start a ticket someone else is on"},
            status_code=403,
        )
    # Start right (core.start_right): a person's start of a ticket that
    # sizes as a feature goes through Home's thread, where it is offered
    # the interview way inside the usual Undo grace.
    way = str(payload.get("way") or "auto")
    if way not in ("auto", "just", "full"):
        return JSONResponse({"error": "way is auto, just or full"}, status_code=400)
    extra_prompt = payload.get("extra_prompt") or ""
    if not isinstance(extra_prompt, str):
        return JSONResponse({"error": "extra_prompt must be text"}, status_code=400)
    homed = await _start_right_ticket(
        payload,
        source,
        ticket_id,
        way,
        plan_override,
        bool(
            lineage.get("parent")
            or lineage.get("spawned")
            or agent_override
            or depth_override
            or effort_override
            or repo
            or override_claim
        ),
        request,
    )
    if homed is not None:
        return homed
    # The launch itself lives in core.ticket_start so a team run starts its
    # ticket tasks through the very same code.
    try:
        body = await _ticket_start.launch(
            source,
            ticket_id,
            depth=depth_override,
            agent=agent_override,
            effort=effort_override,
            lineage=lineage,
            override_claim=override_claim,
            repo=repo,
            plan=plan_override,
            extra_prompt=extra_prompt[:8000],
        )
    except _ticket_start.LaunchError as err:
        return JSONResponse(err.body, status_code=err.status)
    return JSONResponse(body, status_code=202)


# --- Ticket merge (Intake → Tickets) --------------------------------------
# Duplicate tickets are a tracker problem, so the fix writes to the tracker:
# everything on ticket A is appended to ticket B and A is deleted. The step
# order, and why a failed delete comes back in the payload instead of as a 500,
# are in backend.web.core.ticket_merge — read that before changing this.


def _notify_ticket_merged(result: dict) -> None:
    """Push "A is gone, its content is on B" to the user's phone, when ntfy is on.

    Deleting a ticket is the least reversible thing this app does to a system
    it does not own, and the person who pressed the button is frequently not the
    only person who cared about that ticket — so the confirmation is worth
    carrying past the tab that started it. Best effort and fully wrapped: a
    notification must never be able to fail a merge that has already happened.
    """
    try:
        cfg = _ntfy.load()
        if not cfg.active:
            return
        gone = result.get("from") or {}
        kept = result.get("into") or {}
        _ntfy.publish_soon(
            cfg,
            title="%s merged into %s" % (gone.get("slug", "?"), kept.get("slug", "?")),
            message=(
                "%s — %s\n%s"
                % (
                    gone.get("slug", "?"),
                    gone.get("name") or "untitled",
                    (
                        "Deleted; its description, comments and files are on %s."
                        % (kept.get("slug", "?"))
                        if result.get("deleted")
                        # The half-done case says so rather than claiming the tidy
                        # one: the content moved, the original is still sitting
                        # there, and somebody has to go and delete it by hand.
                        else "Copied onto %s, but it could NOT be deleted: %s"
                        % (
                            kept.get("slug", "?"),
                            result.get("delete_error") or "no reason given",
                        )
                    ),
                )
            ),
            # 3 = normal when it worked (news, nothing is waiting on anyone),
            # 4 = high when the original survived, because that one IS a job.
            priority=3 if result.get("deleted") else 4,
            tags=(
                ["twisted_rightwards_arrows"] if result.get("deleted") else ["warning"]
            ),
            click=kept.get("url") or None,
        )
    except Exception as err:  # noqa: BLE001
        _ntfy.log_error("ticket merge push failed: %s", err)


@app.post("/api/tickets/merge")
async def ticket_merge(payload: dict) -> JSONResponse:
    """Merge one ticket into another on the same source and delete the first."""
    payload = payload or {}
    source = str(payload.get("source", "") or "").strip()
    from_id = str(payload.get("from", "") or "").strip()
    into_id = str(payload.get("into", "") or "").strip()
    if not source or not from_id or not into_id:
        return JSONResponse(
            {"error": "source, from and into are required"}, status_code=400
        )
    try:
        result = await _ticket_merge.merge_tickets(source, from_id, into_id)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except LookupError as err:
        return JSONResponse({"error": str(err)}, status_code=404)
    except Exception as err:  # noqa: BLE001 — token / network / provider refusal
        # Nothing was written: merge_tickets only lets the FIRST write raise, and
        # by then both tickets are still exactly as they were.
        return JSONResponse({"error": str(err)}, status_code=502)

    # The panel's cached fan-out still lists the ticket that no longer exists.
    # Dropped rather than refreshed: a re-sweep here would put a provider search
    # per source on this request, and the client refetches immediately anyway.
    _ASSIGNED_TICKETS_CACHE.pop("v", None)
    _notify_ticket_merged(result)
    if log.InfoLog is not None:
        log.InfoLog.Printf(
            "merged ticket %s into %s (deleted: %v)",
            (result.get("from") or {}).get("slug", "?"),
            (result.get("into") or {}).get("slug", "?"),
            result.get("deleted"),
        )
    return JSONResponse(result)


# --- File a ticket from one sentence (New → Ticket) ----------------------
# The one write MindFlock makes INTO a tracker that is not bookkeeping about
# work already happening. Two routes: which sources will accept a ticket, and
# the compose that drafts one and files it.
#
# There is deliberately no route that takes ticket FIELDS. The tracker already
# has a form for filing a ticket by hand, and a worse copy of it living inside
# a session dialog would earn nothing; describing the work is the only thing
# MindFlock can do here that the tracker cannot. See
# :mod:`backend.web.core.ticket_compose`.


@app.get("/api/tickets/sources")
async def ticket_sources() -> JSONResponse:
    """Configured ticketing sources, each with whether it can be filed into.

    Answered per source rather than as a filtered list: a source that cannot
    accept a ticket is usually one field short of being able to (Jira's project
    key, Linear's team), and dropping it from the picker turns a fixable
    misconfiguration into an apparently missing feature. The blocker sentence
    names the field.

    Threaded: resolving the sources reads the layered pipeline config off disk.
    No provider is contacted — ``create_blocker`` is contracted offline
    (``providers/base.py``), so opening the dialog costs no API calls at all.
    """
    try:
        return JSONResponse(await asyncio.to_thread(_ticket_compose.creatable_sources))
    except Exception as err:  # noqa: BLE001 — unconfigured / unreadable config
        return JSONResponse({"error": str(err)}, status_code=502)


def _shown_ticket_draft(raw, sentence: str):
    """The draft a Retry sent back, checked exactly as a model's answer is.

    The dialog only ever sends back the draft a failed filing handed it, but
    the route cannot tell that from a hand-built one, so it goes through
    ``ticket_draft._resolve`` — the same caps, cleaning, rendering and
    refusals as a fresh draft. The rendered criteria section is cut off the
    description first: ``_resolve`` renders it again from ``criteria``.
    """
    if not isinstance(raw, dict):
        raise _ticket_draft.TicketDraftError("the draft to file was unreadable")
    body = str(raw.get("description") or "").split(_ticket_draft.AC_HEADING, 1)[0]
    criteria = raw.get("criteria")
    return _ticket_draft._resolve(
        {
            "title": raw.get("name"),
            "description": body,
            "criteria": criteria if isinstance(criteria, list) else [],
        },
        sentence,
    )


async def _file_shown_ticket_draft(source: str, raw, sentence: str) -> dict:
    """File a draft the dialog already holds on ``source``; the row on success.

    ``ticket_compose.compose`` with the draft handed in, so no model turn: the
    same blocker check, the same refusal to report success without a link, and
    a failure still hands the draft back so the next Retry is cheap too.
    """
    drafted = _shown_ticket_draft(raw, sentence)
    return await _ticket_compose.compose(source, sentence, drafted=drafted)


@app.post("/api/tickets/compose")
async def ticket_compose(payload: dict) -> JSONResponse:
    """Draft a ticket from one sentence, file it on one source, return the link.

    The one route in this file that creates something on a server MindFlock does
    not own, so the failure reporting is not the usual shape: a 502 here may
    carry a ``draft`` alongside the error, which is the ticket text the model
    already wrote. That is the difference between a failed token costing a
    button press and costing the whole 25-second turn again.

    ``text`` is stripped of contract lines the same way ``/api/session-plan``
    strips them, and by the same code — ``newticket`` is registered in
    ``session_plan._CONTRACT_NAMES``, so a sentence carrying a forged
    ``<newticket>`` block is neutralised by the one stripper both routes share.
    """
    payload = payload or {}
    source = str(payload.get("source", "") or "").strip()
    raw = str(payload.get("text", "") or "")
    if not source:
        return JSONResponse(
            {"error": "pick a source to file the ticket on"}, status_code=400
        )
    text = _session_plan.strip_contract_lines(raw).strip()[: _ticket_draft.MAX_SENTENCE]
    if not raw.strip():
        return JSONResponse({"error": "say what the ticket is for"}, status_code=400)
    if not text:
        return JSONResponse(
            {
                "error": "that reads like an answer format rather than a request — "
                "say what the ticket is for"
            },
            status_code=400,
        )
    shown = payload.get("draft")
    try:
        if shown is not None:
            # The Retry after a failed filing: the dialog sends back the draft
            # it is showing, and that is what gets filed — no second model turn.
            row = await _file_shown_ticket_draft(source, shown, text)
        else:
            row = await _ticket_compose.compose(
                source,
                text,
                # The flock's own default CLI, read fresh per request and passed
                # in pick_argv's FIRST slot — passing "" there resolves to claude
                # unconditionally, which is how a codex-only machine ends up being
                # told a CLI it never chose is not installed. Same reasoning as
                # /api/session-plan, which is where this pattern is documented.
                program=ENGINE.default_program(),
            )
    except LookupError as err:
        return JSONResponse({"error": str(err)}, status_code=404)
    except _ticket_draft.TicketDraftError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    except _ticket_compose.ComposeError as err:
        body: dict = {"error": str(err)}
        if err.draft is not None:
            body["draft"] = err.draft.as_dict()
        return JSONResponse(body, status_code=502)
    except Exception as err:  # noqa: BLE001 — never a 500 for a convenience
        return JSONResponse({"error": str(err)}, status_code=502)

    # The assigned-tickets panel's cached fan-out predates this ticket by up to
    # its whole TTL, so Intake would not show the thing the user just filed.
    # Dropped rather than refreshed, exactly as the merge route does it: a
    # re-sweep here would put a provider search per source on this request, and
    # the panel refetches on its own.
    _ASSIGNED_TICKETS_CACHE.pop("v", None)
    if log.InfoLog is not None:
        log.InfoLog.Printf(
            "filed ticket %s on %s (%s)",
            row.get("slug") or row.get("id", "?"),
            row.get("source", "?"),
            row.get("url", ""),
        )
    return JSONResponse(row)


# --- Issue force-start (Intake → Issues) ---------------------------------
# The issue twin of the PR force-review endpoints above: list every open issue
# on the issue-handling repos with the reason auto handling has or hasn't
# picked it up, and force-start a session for one, bypassing those filters
# (see backend.web.core.issue_start).

_OPEN_ISSUES_CACHE: dict = {}  # "v" -> (fresh_until_mono, payload)


@app.get("/api/github/issues")
async def github_open_issues(fresh: bool = False) -> JSONResponse:
    """Open issues on the issue-handling repos, annotated with auto-handling
    eligibility. The GitHub fan-out (one list call per repo) is cached and
    served stale-while-revalidate, like the open-PRs panel; ``has_session`` is
    annotated on a per-request copy so it stays live even on cache hits."""
    try:
        data, stale = await _cached_fanout(
            _OPEN_ISSUES_CACHE, _issue_start.list_open_issues, fresh=fresh
        )
    except Exception as err:  # noqa: BLE001 — unconfigured / token / network
        return JSONResponse({"error": str(err)}, status_code=502)
    data = {**data, "stale": stale, "issues": [dict(i) for i in data.get("issues", [])]}
    for i in data.get("issues", []):
        i["has_session"] = i.get("session") in ENGINE.instances or _pending_has(
            i.get("session")
        )
    await _annotate_workspaces(data.get("issues", []), _issue_workspace_args)
    return JSONResponse(data)


@app.post("/api/github/issues/start")
async def github_issue_force_start(payload: dict) -> JSONResponse:
    """Force-start a coding session for one open issue, bypassing auto filters.
    The launch itself is ``core.issue_start.launch`` (``POST
    /api/flights/start`` with an ``issue`` subject runs the same code);
    ``plan`` picks its flight."""
    if not git_available():
        return _no_git_response()
    payload = payload or {}
    repo = str(payload.get("repo", "") or "").strip()
    if not re.match(r"^[^\s/]+/[^\s/]+$", repo):
        return JSONResponse({"error": "repo must be owner/name"}, status_code=400)
    try:
        number = int(payload.get("number"))
    except (TypeError, ValueError):
        return JSONResponse({"error": "number must be an integer"}, status_code=400)
    try:
        agent_override = _start_agent_override(payload)
        depth_override = _start_depth_override(payload)
        effort_override = _start_effort_override(payload)
        plan_override = _start_plan_override(payload)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    try:
        body = await _issue_start.launch(
            repo,
            number,
            agent=agent_override,
            depth=depth_override,
            effort=effort_override,
            plan=plan_override,
        )
    except _issue_start.LaunchError as err:
        return JSONResponse(err.body, status_code=err.status)
    return JSONResponse(body, status_code=202)


# --- Intake reopen (all three panels) -------------------------------------
# The other half of "Begin work": an item that has been worked once usually
# still HAS its workspace on this machine (ending a session keeps the worktree;
# a restart loses the session but not the directory). Starting over would
# collide with that worktree or duplicate it, so every row whose work is still
# on disk carries a `workspace` annotation (see backend.web.core.reopen) and
# this endpoint puts a window back on it.
#
# The client sends only the item's identity — the same fields it posts to the
# matching /start route — and the workspace is re-resolved HERE, live. Taking a
# path from the payload would let a stale panel (or anything else) name a
# directory the server never offered.

#: The intake kinds a reopen can be asked for. Each names the cached listing its
#: rows come from and the resolver that reads a row — the SAME resolver the
#: listing annotated with, so the button and the action can't disagree.
_INTAKE_KINDS = ("tickets", "prs", "issues")


def _intake_row(kind: str, payload: dict):
    """``(row, workspace_args)`` for one intake item, read from the cached
    listing its panel is showing. ``row`` is ``None`` when the panel's list no
    longer holds the item (a stale tab, or a server restarted since). Raises
    ``ValueError`` for a payload that doesn't identify an item at all."""
    if kind == "tickets":
        source = str(payload.get("source", "") or "").strip()
        ticket_id = str(payload.get("id", "") or "").strip()
        if not source or not ticket_id:
            raise ValueError("source and id are required")
        row = _pending.cached_row(
            _ASSIGNED_TICKETS_CACHE,
            "tickets",
            lambda t: t.get("source") == source and str(t.get("id")) == ticket_id,
        )
        return row, _ticket_workspace_args
    repo = str(payload.get("repo", "") or "").strip()
    if not re.match(r"^[^\s/]+/[^\s/]+$", repo):
        raise ValueError("repo must be owner/name")
    try:
        number = int(payload.get("number"))
    except (TypeError, ValueError):
        raise ValueError("number must be an integer") from None

    def _match(row: dict) -> bool:
        return row.get("repo") == repo and row.get("number") == number

    if kind == "prs":
        return _pending.cached_row(_OPEN_PRS_CACHE, "prs", _match), _pr_workspace_args
    return (
        _pending.cached_row(_OPEN_ISSUES_CACHE, "issues", _match),
        _issue_workspace_args,
    )


@app.post("/api/intake/reopen")
async def intake_reopen(payload: dict) -> JSONResponse:
    """Put a session back on the workspace an earlier run of an intake item
    left on this machine, instead of starting the item over.

    A closed session is restored from its recently-closed entry (branch,
    program, prompt and provisioning flags intact). A workspace with no such
    entry — the run whose session a restart lost — gets a fresh in-place
    session on the directory: in-place because the directory is not ours to
    delete, so ending this session must leave the work exactly where it is.
    """
    payload = payload or {}
    kind = str(payload.get("kind", "") or "").strip()
    if kind not in _INTAKE_KINDS:
        return JSONResponse(
            {"error": "kind must be one of: " + ", ".join(sorted(_INTAKE_KINDS))},
            status_code=400,
        )
    try:
        row, resolve = _intake_row(kind, payload)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if row is None:
        return JSONResponse(
            {"error": "that item is not in the panel's current list — Refresh it"},
            status_code=409,
        )

    title = str(row.get("session") or "")
    if title in ENGINE.instances or _pending_has(title):
        return JSONResponse(
            {"error": "session %s is already open" % title, "title": title},
            status_code=409,
        )

    found = await asyncio.to_thread(lambda: _reopen.find_workspace(**resolve(row)))
    if found is None:
        return JSONResponse(
            {
                "error": "no workspace for this item is left on this machine — "
                "use Start to start it fresh"
            },
            status_code=410,
        )
    if found.get("kind") == "closed" and found.get("entry_id"):
        return await _reopen_closed_entry(str(found["entry_id"]))

    folder = str(found.get("path") or "")
    open_title = _unique_title(title or os.path.basename(folder) or "session")
    program = ENGINE.default_program()
    # The person's guard hooks: session.create + agent.launch (403 on deny).
    guard_refusal, _ = await _user_guards.refuse_create(
        title=open_title, repo=folder, agent=program, source="reopen"
    )
    if guard_refusal is not None:
        return guard_refusal
    inst = session.NewInstance(
        session.InstanceOptions(
            title=open_title,
            path=folder,
            program=program,
            in_place=True,
        )
    )
    inst.ExtraEnv = _ports.env_for(open_title)
    inst.SetStatus(Loading)
    with ENGINE.lock:
        ENGINE.instances[open_title] = inst

    async def _bg_open() -> None:
        try:
            await asyncio.to_thread(inst.Start, True)
            await asyncio.to_thread(ENGINE.save)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to reopen %s: %v", open_title, err)
            if not _drop_failed_start(open_title, inst):
                return
            _events.BUS.emit(
                "session.create_failed", session=open_title, data={"error": str(err)}
            )

    _register_task(_bg_open())
    _seed_event_snapshot(open_title)
    _events.BUS.emit(
        "session.created",
        session=open_title,
        new="loading",
        data={"program": program, "reopened": folder},
    )
    return JSONResponse(_instance_json(inst), status_code=202)


# --- Verify (test plans) ------------------------------------------------------
# The read/act surface over backend.web.core.test_plans, driving the Verify
# dialog. The plans themselves are written by the push triggers and matured by
# _test_plans_due_loop, both further up; nothing here generates on the request
# path — the one-shot takes up to three minutes.
#
# ``{plan_id:path}`` rather than the usual ``{plan_id}``: a plan is keyed by its
# session title, and a session title can be a whole branch path
# (``feature/sc-412/queue-badges`` — create_instance accepts exactly that shape).
# With the default converter those plans would 404 at the router before any
# handler ran, which is the kind of bug that only shows up for the users with the
# tidiest branch names. The converter is greedy, but every route below is pinned
# by a literal suffix (or by its method), so there is nothing for it to swallow.


@app.get("/api/test-plans")
def list_test_plans() -> JSONResponse:
    """Every test plan, newest first, plus the branch that counts as live.

    ``live_branch`` is resolved fresh per request and returned alongside rather
    than read off the plans: a plan carries the branch it was created against,
    and the dialog needs to be able to say "waiting to reach main" for a plan
    that has not been near a settings change.

    Each plan also carries ``effective_live_branch`` — the same question asked
    FOR THAT PLAN'S REPO — and the two are not interchangeable. The top-level one
    is the flock-wide default, which is the right thing for a header and for a
    card's placeholder, and the wrong thing to compare a plan against: plans are
    stamped with the PER-REPO answer at creation
    (``resolve_live_branch(repo_root)``), so a repo that overrides its live
    branch would have every one of its plans read as "written against a branch
    that has since moved" when nothing has moved at all. Resolved here rather than
    in ``test_plans.list_plans`` because it is a derived, settings-dependent view
    of a plan and not part of what the store persists; memoized per repo because
    the chain is one settings read and a list is routinely a hundred plans over a
    handful of repos.
    """
    plans = _test_plans.list_plans()
    resolved: Dict[str, str] = {}
    for plan in plans:
        root = str(plan.get("repo_root") or "")
        if root not in resolved:
            resolved[root] = _test_plans.resolve_live_branch(root)
        _test_plan_row(plan, resolved[root])
    return JSONResponse(
        {
            "plans": plans,
            "live_branch": _test_plans.resolve_live_branch(),
        }
    )


def _known_repo_roots() -> list[dict]:
    """``[{name, root}]`` — the local repos Verify can write a checklist in by
    branch: every checklist's repo, every open session's, every recently closed
    one's. One entry per repo (``norm_repo``), only checkouts still on disk.
    Blocking (a session's repo path may ask git)."""
    roots: list[str] = [str(p.get("repo_root") or "") for p in _test_plans.list_plans()]
    for inst in list(ENGINE.instances.values()):
        try:
            roots.append(inst.GetGitWorktree().GetRepoPath() or "")
        except Exception:  # noqa: BLE001 — not a git session, or not started
            continue
    for entry in _load_recently_closed():
        data = entry.get("data") or {}
        wt = data.get("worktree") or {}
        roots.append(str(wt.get("repo_path") or ""))
    out: list[dict] = []
    seen: set = set()
    for raw in roots:
        root = _test_plans.norm_repo(raw)
        if not root or root in seen:
            continue
        seen.add(root)
        if os.path.isdir(root) and os.path.exists(os.path.join(root, ".git")):
            out.append({"name": os.path.basename(root.rstrip(os.sep)), "root": root})
    out.sort(key=lambda r: (r["name"].lower(), r["root"]))
    return out


@app.get("/api/test-plans/repos")
async def list_test_plan_repos() -> JSONResponse:
    """The repos Verify → New checklist → *Another branch…* can pick from."""
    return JSONResponse({"repos": await asyncio.to_thread(_known_repo_roots)})


# Registered with the other literal GETs, ahead of every
# ``/api/test-plans/{plan_id:path}`` route: that converter is greedy, and a
# future GET on it would otherwise read "environments" as a plan id.
@app.get("/api/test-plans/environments")
async def list_test_plan_environments() -> JSONResponse:
    """Where a route's Verify stop can check: ``{"repos": {"owner/name":
    [env, …]}, "names": [sorted unique names]}`` over ``repository.verify_repos``.

    Each env is ``{name, reach, branch, deploy_minutes, implicit}`` — the
    implicit ``live`` first (see ``test_plans.environments``). ``names`` is
    what a stop's picker offers when it does not yet know which repo the route
    will fly in. Read-only. A thread because resolving the live-branch chain
    reads settings, which may touch disk."""
    repos = await asyncio.to_thread(_test_plans.environments_by_slug)
    names = sorted({e["name"] for envs in repos.values() for e in envs})
    return JSONResponse({"repos": repos, "names": names})


@app.post("/api/test-plans/branch")
async def write_test_plan_for_branch(payload: dict) -> JSONResponse:
    """Ask the agent for a checklist for a BRANCH no session has been on.

    ``{repo, branch}``: ``repo`` is one of :func:`_known_repo_roots` (its root,
    or its name when that is unambiguous). The same answers in the same shapes
    as ``POST /api/instances/<title>/test-plan`` — 200 ``existing: true`` naming
    the checklist that already covers the branch, else 202 while it is written —
    so Verify's one button does not care which it asked. Written diff-only, from
    the repo's own checkout (there is no session, so no ticket text): the
    rewrite box is where to aim it. 400 a missing/unknown repo or a bad branch
    name, 409 a branch the repo doesn't have or the branch it ships from.

    ``empty: true`` creates the checklist EMPTY instead (``origin: "manual"``,
    201) and starts no generation: a person fills it with Add a step."""
    if not git_available():
        return _no_git_response()
    payload = payload or {}
    repo = payload.get("repo")
    branch = payload.get("branch")
    if not isinstance(repo, str) or not repo.strip():
        return JSONResponse({"error": "pick a repo"}, status_code=400)
    if not isinstance(branch, str) or not branch.strip():
        return JSONResponse({"error": "type a branch name"}, status_code=400)
    repo, branch = repo.strip(), branch.strip()
    empty = payload.get("empty") is True

    def _prepare():
        known = _known_repo_roots()
        want = _test_plans.norm_repo(repo)
        hits = [r for r in known if r["root"] == want] or [
            r for r in known if r["name"].lower() == repo.lower()
        ]
        if len(hits) != 1:
            return (
                None,
                "",
                JSONResponse(
                    {"error": "%s isn't one of your repos here" % repo}, status_code=400
                ),
            )
        root = hits[0]["root"]
        if not _test_plans.valid_branch_name(branch):
            return (
                None,
                "",
                JSONResponse(
                    {"error": "%r isn't a branch name" % branch}, status_code=400
                ),
            )
        live = _test_plans.resolve_live_branch(root)
        if branch == live:
            return (
                None,
                "",
                JSONResponse(
                    {
                        "error": "%s is the branch this repo ships from — nothing to compare"
                        % branch
                    },
                    status_code=409,
                ),
            )
        sha = _test_plans.resolve_branch_sha(root, branch)
        if not sha:
            return (
                None,
                "",
                JSONResponse(
                    {
                        "error": "no branch %s in %s (here or on origin)"
                        % (branch, hits[0]["name"])
                    },
                    status_code=409,
                ),
            )
        if not empty and _test_plans.branch_has_no_commits(root, live, sha):
            return None, "", _no_commits_response()
        plan_id = _test_plans.branch_plan_id(root, branch)
        plan = _test_plans.ensure_plan_for(
            plan_id, branch, sha, root, live, intent="", manual=empty
        )
        owner = (
            ""
            if plan is not None
            else _test_plans.owner_for_branch(plan_id, root, branch)
        )
        return plan, owner or plan_id, None

    plan, plan_id, resp = await asyncio.to_thread(_prepare)
    if resp is not None:
        return resp
    if plan is None:
        existing = _test_plans.get(plan_id) or {}
        return JSONResponse(
            {
                "ok": True,
                "plan": plan_id,
                "existing": True,
                "state": existing.get("state", ""),
            }
        )
    if empty:
        # Empty by choice: nothing to write, so nothing is started.
        return JSONResponse(
            {"ok": True, "plan": plan_id, "existing": False, "empty": True},
            status_code=201,
        )
    # No session: the repo's default CLI, reading the diff in its checkout.
    _start_test_plan_generation(plan_id, "", "")
    return JSONResponse(
        {"ok": True, "plan": plan_id, "existing": False}, status_code=202
    )


# The repo list Verify tracks has NO routes of its own, and that absence is the
# design. It is ``repository.verify_repos`` + ``repository.verify_repo_settings``
# — ordinary settings, typed as ``owner/name`` into the same card list Intake
# uses for PR review and issues, and saved through ``POST /api/settings`` like
# every other setting. What used to be here (a GET that DISCOVERED repos from
# open sessions and a POST that patched a block keyed by absolute path) is gone
# along with the discovery: a repo Verify watches is one a person named, not one
# that happened to have a session open, and the name is the GitHub slug because
# that is the only spelling that is the same in every clone and every worktree.


def _no_commits_response() -> JSONResponse:
    """409 for "Ask the agent" on a branch with nothing on it yet. ``detail``
    is the sentence the card shows; ``reason`` lets the picker say it too."""
    return JSONResponse(
        {
            "error": "nothing committed on this branch yet",
            "detail": _test_plans.NO_COMMITS_DETAIL + ".",
            "reason": "no_commits",
        },
        status_code=409,
    )


def _empty_plan_for_closed(title: str) -> JSONResponse:
    """``empty: true`` for a CLOSED session: the checklist is made empty
    (``origin: "manual"``) from what the closed entry remembers, and nothing is
    generated — the closed-session writer would start a model call."""
    branch, sha, repo_root, _program = _closed_session_plan_inputs(title)
    if not repo_root:
        return JSONResponse({"error": "no such session: %s" % title}, status_code=404)
    if not branch or not sha:
        return JSONResponse(
            {
                "error": "that session's branch is gone",
                "detail": "That session's branch is gone, so there is nothing to attach behaviors to.",
            },
            status_code=409,
        )
    plan = _test_plans.ensure_plan_for(
        title,
        branch,
        sha,
        repo_root,
        _test_plans.resolve_live_branch(repo_root),
        intent="",
        manual=True,
    )
    if plan is None:
        owner = _test_plans.owner_for_branch(title, repo_root, branch) or title
        existing = _test_plans.get(owner) or {}
        return JSONResponse(
            {
                "ok": True,
                "plan": owner,
                "existing": True,
                "state": existing.get("state", ""),
            }
        )
    return JSONResponse(
        {"ok": True, "plan": title, "existing": False, "empty": True}, status_code=201
    )


@app.post("/api/instances/{title}/test-plan")
async def instance_write_test_plan(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Write a test plan for this session, because a person asked for one.

    The normal way to get a plan. Automatic generation is opt-in per repo (on
    the Verify list, or ``[workspace] verify_on_push`` in ``.mindflock.toml`` —
    see :func:`_verify_auto_for`) and off everywhere
    else, so without this button the feature would only exist for repos that had
    already been configured for it — and you cannot configure a repo for
    something you have never seen work.

    Unlike the push trigger this answers synchronously about everything it can
    know quickly (is there a session, does it have a workspace, is there already
    a plan) and only then hands the model call to a thread, because a button
    needs to say what happened. An existing plan for the branch is reported as
    ``existing: true`` with a 200 rather than an error: the honest answer to
    "write a plan for this" when one is already written is to point at it, and
    the dialog opens it. Regenerating is a different button and says so.

    ``{"empty": true}`` makes the checklist EMPTY instead (``origin:
    "manual"``, 201) and starts no generation — "Start an empty checklist".
    Without it, a branch with no commits (and a clean tree) is refused with
    409 ``reason: "no_commits"``: there is nothing for the agent to read.
    """
    if not git_available():
        return _no_git_response()
    empty = isinstance(payload, dict) and payload.get("empty") is True
    inst, err = _inst_or_404(title)
    if err is not None:
        if empty:
            return await asyncio.to_thread(_empty_plan_for_closed, title)
        # ...unless the session was merely CLOSED. A checklist is worth asking
        # for precisely when the work is finished and the window has been put
        # away, so refusing there made the button useless at the only moment
        # people reach for it. See `_closed_session_plan_inputs`.
        return await _write_test_plan_for_closed(title)
    peer_err = _peer_guard.refusal(inst, "Verify")
    if peer_err is not None:
        return peer_err
    wt = inst.GetWorktreePath()
    if not wt:
        return JSONResponse({"error": "workspace not ready"}, status_code=409)

    def _prepare():
        try:
            repo_root = inst.GetGitWorktree().GetRepoPath() or ""
        except Exception:  # noqa: BLE001 — raises before Start has finished
            repo_root = ""
        branch = _current_branch(wt)
        sha = _git_head_sha(wt)
        if not branch:
            # A detached HEAD. ``ensure_plan_for`` refuses a branchless plan (it
            # has nothing to watch for going live), and it says so by returning
            # None — which is the SAME answer it gives for "there is already a
            # plan for this branch". Without this the route reports the cheerful
            # one: "already has a checklist — it is in the list below", pointing
            # at a checklist that does not exist and never will.
            return (
                None,
                "",
                JSONResponse(
                    {"error": "this session isn't on a branch"}, status_code=409
                ),
            )
        if not sha:
            # An unborn HEAD: nothing has been committed, so there is no change
            # to describe and a plan would be a list of steps about nothing.
            return (
                None,
                "",
                JSONResponse(
                    {"error": "nothing committed on this branch yet"}, status_code=409
                ),
            )
        # One expression, used twice on purpose: the plan's repo and the repo the
        # live branch is resolved FOR must be the same one, or a repo whose
        # override says "staging" gets a plan that waits for "main" forever.
        root = repo_root or wt
        live = _test_plans.resolve_live_branch(root)
        # A session ON the live branch (this folder directly) is left alone:
        # the writer reads its newest commit instead of a range.
        if not empty and branch != live and _test_plans.branch_has_no_commits(wt, live):
            return None, "", _no_commits_response()
        plan = _test_plans.ensure_plan_for(
            title,
            branch,
            sha,
            root,
            live,
            intent="" if empty else _test_plan_intent(title),
            manual=empty,
        )
        # Which plan the "there is already one" answer is ABOUT. Usually this
        # session's own, but a branch open in two windows has one checklist
        # between them and it is keyed by whichever window got there first —
        # so the id is looked up rather than assumed, or the dialog would point
        # at a plan that does not exist.
        owner = (
            ""
            if plan is not None
            else _test_plans.owner_for_branch(title, root, branch)
        )
        return plan, owner, None

    plan, owner, resp = await asyncio.to_thread(_prepare)
    if resp is not None:
        return resp
    if plan is None:
        existing = _test_plans.get(owner) or {}
        return JSONResponse(
            {
                "ok": True,
                "plan": owner or title,
                "existing": True,
                "state": existing.get("state", ""),
            }
        )
    if empty:
        return JSONResponse(
            {"ok": True, "plan": title, "existing": False, "empty": True},
            status_code=201,
        )
    _start_test_plan_generation(title, getattr(inst, "Program", "") or "", wt)
    return JSONResponse({"ok": True, "plan": title, "existing": False}, status_code=202)


#: Plans whose run route is between its "already running?" check and the
#: run it opens (``test_plans.start_run``) — several awaits apart. A second
#: press meanwhile (a double click, a flight stop and a row press) is
#: answered 409 ``busy`` instead of opening a second run, handing the prompt
#: over twice and clearing the first walk's results file. In-process only;
#: ``start_run``'s compare-and-set (``expect``) covers another server.
_VERIFY_STARTING: set = set()


def _verify_busy(session: str) -> JSONResponse:
    """The run route's 409 for a plan another start is already verifying."""
    return JSONResponse(
        {
            "error": "%s is already verifying this plan" % (session or "another check"),
            "session": session,
            "reason": "busy",
        },
        status_code=409,
    )


@app.post("/api/test-plans/{plan_id:path}/run")
async def run_test_plan(
    plan_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Verify this plan's work.

    SELF-VERIFY IN THE SESSION THAT WROTE THE WORK, when it is still open
    (:func:`_verify_owner_session`): ONE prompt to that session's own agent —
    "verify the work you just did" (``test_plans.build_self_verify_prompt``),
    with no pre-written steps, so a plan with none is fine — queued while it
    is mid-turn or asleep, never typed over a running turn. The agent writes
    its own steps into the results file, walks them and tells the person about
    any only they can do; the run is recorded with ``session`` = that session,
    ``in_session`` and ``self``, and its ``outcome`` is the row's Verify pill.
    ``steps`` is ignored there. ``{"confirm": true}`` (a flight's who "you")
    asks a person to sign off even when every step passes. Nothing is created
    and nothing checked out, so the memory gate does not apply → 202 ``{"ok",
    "started": true, "session", "in_session": true, "queued", "plan"}``. Its
    agent paused, over budget or otherwise unreachable → 409 ``reason:
    "send_failed"`` with the sentence.

    Otherwise (the session was closed or deleted) a separate checker session
    walks the plan's WRITTEN steps, as below — the one path that still needs
    them (409 ``no_steps`` without).

    Deliberately a full session and not a headless one-shot (the asymmetry the
    core module's docstring is built around): checking a feature means checking
    out the live branch, pulling, starting things and reading logs — minutes of
    real work the user must be able to watch, interrupt and take over. So it goes
    through :func:`create_instance` like anything else, which also means its
    failures (a repo that has moved, a title collision, a folder that is no
    longer a git repo) are reported in that endpoint's own words instead of a
    second, subtly different set.

    An optional ``{"steps": ["s3"]}`` narrows the run to those steps — the
    per-step Run button, for re-checking one thing after a fix without paying
    for the whole plan again. **A human step can never be named there.** It is
    refused with a 400 rather than quietly dropped, because the request is a
    category error and silently running nothing would look like it worked: a
    step is ``human`` precisely because no shell can observe what it asks about.

    ``{"environment": …, "notes": …}`` is a route's Verify stop choosing WHERE
    (both optional; absent = exactly the behaviour above). ``"branch"`` checks
    out the plan's own commit with no deployment under test; an environment's
    name (``test_plans.environments``) puts that DEPLOYMENT under test — its
    ``reach`` is the target — with ``origin/<its branch>`` checked out for
    reading code (the plan's commit when it names no branch). An unknown name
    is a 400, never a silent fallback to somewhere else: a check run in the
    wrong place reports on the wrong system. ``notes`` (≤ 2000 chars, longer is
    cut) reach the checker after the repo's standing notes.

    ``{"walk": "agent" | "all"}`` (default ``"agent"``, anything else a 400)
    is which steps the walker attempts: ``"all"`` hands it the person's steps
    too — it may settle one only with stated evidence
    (``test_plans.agent_steps``) — so a plan of human steps alone, or a
    ``steps`` list naming one, is no longer refused.

    ONE START AT A TIME per plan: a second press while the first is still
    starting is 409 ``reason: "busy"`` (:data:`_VERIFY_STARTING`), and so is
    one that loses ``start_run``'s compare-and-set to a run opened meanwhile.
    """
    if plan_id in _VERIFY_STARTING:
        plan = _test_plans.get(plan_id) or {}
        return _verify_busy(str(plan.get("run_session") or ""))
    _VERIFY_STARTING.add(plan_id)
    try:
        return await _start_test_plan_run(plan_id, request, payload)
    finally:
        _VERIFY_STARTING.discard(plan_id)


async def _start_test_plan_run(
    plan_id: str, request: Request, payload: Optional[dict]
) -> JSONResponse:
    """:func:`run_test_plan`'s body, run at most once at a time per plan."""
    payload = payload or {}
    if not isinstance(payload, dict):
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    walk = payload.get("walk")
    if walk is None:
        walk = _test_plans.WALK_AGENT
    if not isinstance(walk, str) or walk.strip().lower() not in _test_plans.WALKS:
        return JSONResponse(
            {"error": "walk must be one of: %s" % ", ".join(_test_plans.WALKS)},
            status_code=400,
        )
    walk = walk.strip().lower()
    walk_all = walk == _test_plans.WALK_ALL
    where = payload.get("environment")
    if where is not None and not isinstance(where, str):
        return JSONResponse({"error": "environment must be a string"}, status_code=400)
    where = str(where or "").strip().lower()
    notes = payload.get("notes")
    if notes is not None and not isinstance(notes, str):
        return JSONResponse({"error": "notes must be a string"}, status_code=400)
    notes = str(notes or "").strip()[:2000]
    confirm = payload.get("confirm") is True
    if not git_available():
        return _no_git_response()
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    # A RECORD IS NOT A SESSION, here as much as below: a run whose workspace has
    # gone (cleared by hand, a disk that went away) keeps its record and its
    # agent window, so `_verify_window_gone` never fires and the two-hour clock
    # was the only way out — while every press of Run answered "already
    # verifying this plan" and never reached the husk-closing path below.
    if plan["state"] == "running" and await asyncio.to_thread(
        _verify_session_usable, plan["run_session"]
    ):
        return _verify_busy(plan["run_session"])
    # What this start saw running ("" — nothing): start_run refuses to open a
    # run when the plan has moved on from it by then.
    expect = _test_plans.run_token(plan)
    # SELF-VERIFY WHEN THE SESSION IS STILL OPEN: its own agent is told to
    # verify the work it just did — it writes its own steps and walks them —
    # so no steps are needed here and none are checked.
    owner = await asyncio.to_thread(_verify_owner_session, plan)
    if owner:
        # ``steps`` on the self path = "re-check only these" (the per-step
        # Run): any step of the plan, a person's too — the agent settles its
        # own and tells the person about theirs.
        only = payload.get("steps")
        if only is not None:
            if not isinstance(only, list) or not only:
                return JSONResponse(
                    {"error": "steps must be a non-empty list of step ids"},
                    status_code=400,
                )
            ids = {s["id"] for s in plan["steps"]}
            unknown = [str(s) for s in only if str(s) not in ids]
            if unknown:
                return JSONResponse(
                    {"error": "no such step: %s" % ", ".join(unknown)},
                    status_code=400,
                )
            only = [str(s) for s in only]
        run_target, checkout, checkout_branch, bad = await _run_where(plan, where)
        if bad is not None:
            return bad
        return await _run_test_plan_in_session(
            plan,
            owner,
            only,
            live=plan["state"] in ("due", "running", "done"),
            where=where,
            run_target=run_target,
            checkout=checkout,
            checkout_branch=checkout_branch,
            notes=notes,
            walk=walk,
            confirm=confirm,
            expect=expect,
        )
    if not plan["steps"]:
        # A plan still generating, or one that failed to: there is nothing for a
        # session to do, and starting one would burn a workspace to print an
        # empty checklist. 409 (not 400) — the request is fine, the plan is not
        # ready, and the regenerate button is the fix.
        return JSONResponse(
            {
                "error": "the session that did this work is closed and it has no "
                "Verify steps yet — regenerate them first",
                "reason": "no_steps",
            },
            status_code=409,
        )
    if not walk_all and not any(s["actor"] != "human" for s in plan["steps"]):
        # Every step is a person's own. An agent is FORBIDDEN from settling one
        # (see ``finish_run``, which coerces any answer it gives to a human step
        # back to "blocked"), so this would provision a workspace and minutes of
        # a billed session for a run that is not allowed to answer anything and
        # hands the whole checklist straight back. Not an exotic case either:
        # ``parse_plan`` defaults an unrecognised actor to "human", so a model
        # that omits the key produces exactly this plan. 409 for the same reason
        # as above — the request is fine, the plan is not one an agent can work.
        return JSONResponse(
            {
                "error": "every step here is for a person to check — "
                "there is nothing here an agent can settle",
                "reason": "human_only",
            },
            status_code=409,
        )
    # THE REPO HAS TO STILL BE THERE. `create_instance` CREATES a missing
    # repo_path and falls back to a git-less in-place session, so a plan whose
    # repo has moved or been deleted did not fail — it made an empty folder,
    # started a real (billed) agent in it, told it to check out `origin/<live>`,
    # and stamped the plan `running` for the two hours until the give-up clock
    # noticed nothing had been written. The route's own docstring promised this
    # was reported "in that endpoint's own words"; now it is.
    repo_root = plan.get("repo_root") or ""
    if not await asyncio.to_thread(_is_verify_repo_usable, repo_root):
        return JSONResponse(
            {
                "error": "the repo this work was done in is gone (%s) — "
                "a run needs it to check out the live branch"
                % (repo_root or "no path recorded"),
                "reason": "repo_gone",
            },
            status_code=409,
        )
    only = payload.get("steps")
    if only is not None:
        if not isinstance(only, list) or not only:
            return JSONResponse(
                {"error": "steps must be a non-empty list of step ids"},
                status_code=400,
            )
        by_id = {s["id"]: s for s in plan["steps"]}
        unknown = [str(s) for s in only if str(s) not in by_id]
        if unknown:
            return JSONResponse(
                {"error": "no such step: %s" % ", ".join(unknown)}, status_code=400
            )
        human = [str(s) for s in only if by_id[str(s)]["actor"] == "human"]
        if human and not walk_all:
            return JSONResponse(
                {
                    "error": "%s %s for a person to check, not an agent"
                    % (
                        ", ".join(human),
                        "is" if len(human) == 1 else "are",
                    ),
                    "human_steps": human,
                },
                status_code=400,
            )
        only = [str(s) for s in only]
    # The session is named for the COMMIT, not just the plan, so every new
    # branch gets a fresh one.
    #
    # A plan is keyed by session title and is REPLACED when that session moves
    # to a different branch (test_plans.ensure_plan_for), but the run session's
    # name was derived from the plan id alone — so the next branch's run reused
    # the previous branch's workspace. Reuse is deliberate and right for
    # re-checking one step of the SAME commit (below), and exactly wrong across
    # commits: that session is checked out at the old sha, its result file holds
    # the old answers, and it is sitting in a worktree cut for work that has
    # already shipped. Putting the sha in the name makes "same commit" and
    # "different commit" different sessions, which is the distinction that
    # actually matters, and it does it without any bookkeeping.
    sha7 = str(plan.get("sha") or "")[:7]
    title = "verify-%s%s" % (plan_id, ("-" + sha7) if sha7 else "")
    # Has this change actually shipped? Not a gate — you may run a plan whenever
    # you like, and wanting to check your own work before it ships is a normal
    # thing to want. It decides WHICH TREE the session checks out; see
    # build_run_prompt. "done" counts as live: it got there and was verified.
    # The repo's standing instructions and its deployed target reach the RUNNER,
    # not only the writer. The settings field's own placeholder is "The UI runs
    # on :3000 — check there, not :8080" — a sentence written for the agent that
    # works the checklist, which until now only the model that wrote it ever saw.
    #
    # A route's explicit "where" overrides both answers: the environment's own
    # reach and branch, or the plan's commit with nothing deployed. Resolved
    # BEFORE any session is touched, so an unknown name costs nothing.
    run_target, checkout, checkout_branch, bad = await _run_where(plan, where)
    if bad is not None:
        return bad
    live = plan["state"] in ("due", "running", "done")
    # The commit the checker must start on, the one step one of the prompt
    # names. The SERVER checks it out (below), not the agent.
    want = _verify_checkout_ref(plan, live, checkout)
    prompt = _test_plans.build_run_prompt(
        plan,
        only,
        live=live,
        repo_notes=_test_plans.repo_notes(repo_root),
        target=(
            _test_plans.verify_target(repo_root) if run_target is None else run_target
        ),
        where=where,
        checkout_branch=checkout_branch,
        notes=notes,
        walk=walk,
        prepared=True,
    )
    # Clear the previous run's answers BEFORE starting another one. The result
    # file is the session's only return channel and the poller believes the
    # first `finished: true` it sees: left in place, a re-run (or a one-step
    # re-check) would be finished by its predecessor's file within 60s — before
    # the agent had so much as checked out the branch — and the plan would take
    # the old verdict as the new one. Silent, and wrong in the direction that
    # matters, since the usual reason to re-run is that something failed.
    #
    # Asked once more first: a run opened since the check above (another
    # server on this state dir) is writing into that very file.
    busy = await _verify_started_meanwhile(plan_id, expect)
    if busy is not None:
        return busy
    await asyncio.to_thread(_clear_verify_results, title)
    # A RECORD IS NOT A USABLE SESSION. The reuse path below tests only for a
    # record, and a verify session whose workspace has since been cleared keeps
    # one — so `instance_send` answered 409 "workspace no longer exists" and the
    # route returned before `start_run`, forever, for that checklist. There is
    # no control anywhere that ends that session either (the rail hides
    # `verify-*`, and the dialog's own End is gated on `plan.run_session`), so
    # it was a permanent dead end reachable by pressing Run twice. Closing the
    # husk drops it back into the reclaim-and-create path below.
    if title in ENGINE.instances and not await asyncio.to_thread(
        _verify_session_usable, title
    ):
        await _end_verify_session(title)
    if title not in ENGINE.instances:
        # Clear this run's own leftovers before creating anything. Both of these
        # prevent a failure that happens on a background task, minutes after
        # this route has answered 202 — which is why they run here and not in an
        # error handler. tmux first: the orphan's shell is sitting IN the
        # worktree the next call reclaims.
        killed = await asyncio.to_thread(_kill_orphan_plan_tmux, title)
        if killed and log.ErrorLog is not None:
            log.ErrorLog.Printf("verify: killed orphan tmux session %s", killed)
        # Free a branch a dead run of this same checklist is still holding.
        freed = await asyncio.to_thread(
            _free_stale_verify_worktree, plan.get("repo_root") or "", title
        )
        if freed and log.ErrorLog is not None:
            log.ErrorLog.Printf("verify: reclaimed stale worktree %s", freed)
    # THE CHECKER STARTS IN THE RIGHT TREE OR NOT AT ALL. A detached linked
    # worktree at `want`, verified to be a work tree at that HEAD — prepared
    # here, before any agent starts (a reused session's tree is re-detached).
    # Handing `repo_root` to create_instance is what put sc-25811's checker
    # in-place in the base clone when its shared config said core.bare=true.
    prep = await asyncio.to_thread(_prepare_verify_checkout, repo_root, title, want)
    if not prep["ok"]:
        return JSONResponse(
            {"error": prep["error"], "reason": prep["reason"]}, status_code=409
        )
    if title in ENGINE.instances:
        # A verify session for this plan is already open — the normal state of
        # things once you have run the plan and are now re-checking one step.
        # Send it the new instructions instead of calling create_instance, which
        # would 409 on the duplicate title and leave "Run step" permanently
        # broken for exactly the case it exists for. Reuse is also the better
        # behaviour on its own terms: the workspace is already provisioned and
        # already sitting on the live branch.
        resp = await instance_send(title, {"text": prompt})
        if resp.status_code >= 400:
            return _run_launch_refusal(resp)
        # A run that predates the flag (hidden by its name alone until now)
        # is flagged the first time it is reused. Idempotent.
        await asyncio.to_thread(_hidden_sessions.set_hidden_by, title, "verify")
    else:
        resp = await create_instance(
            {
                "title": title,
                # The MAIN repo, which is why the plan stores it: the worktree
                # this branch was written in is normally reclaimed by the time a
                # plan comes due.
                "repo_path": prep["path"],
                # In the prepared checkout itself: no second worktree, no
                # branch, and no fallback that could land it in the base clone.
                "in_place": True,
                "prompt": prompt,
                # What keeps it off the rail (the row's `hidden_by`). The
                # title prefix is NOT the signal: a user may name a session
                # `verify-anything` and it must stay listed.
                "hidden_by": "verify",
            },
            request,
        )
        if resp.status_code >= 400:
            return _run_launch_refusal(resp)
        if resp.status_code == 202 and _json_body(resp).get("queued"):
            # QUEUED, not created: the launch gate holds automatic starts while
            # memory is low and answers 202 + queued. No session exists, so no
            # run may be opened — the caller (a route's Verify stop) is told
            # "memory" and retries, instead of believing a check started. The
            # queued launch is withdrawn: left in the queue it would start a
            # checker later that no run record is waiting for, while the stop
            # starts its own on the next retry.
            body = _json_body(resp)
            if _launch_gate.cancel(title):
                if (body.get("waiting_for_memory") or {}).get("creates", True):
                    _pending.drop(title)
            return JSONResponse(
                {
                    "error": "memory is low — Verify is waiting to start",
                    "reason": "memory",
                    "detail": str(body.get("reason") or body.get("message") or ""),
                },
                status_code=409,
            )
    # Only now: start_run stamps the plan "running" and opens the run record the
    # due loop's give-up clock reads, and a plan claiming a session that was
    # never created would be stuck there for two hours.
    try:
        started = await asyncio.to_thread(
            _test_plans.start_run,
            plan_id,
            title,
            where=where,
            target=run_target,
            checkout=checkout,
            walk=walk,
            expect=expect,
        )
    except _test_plans.RunBusy as busy_err:
        return _verify_busy(str(busy_err.args[0] if busy_err.args else ""))
    if started is None:
        # The plan was deleted while the session was being provisioned. Answering
        # `ok` here left a real, billed agent working a checklist that no longer
        # exists — and one nothing would ever collect, since the sweep's grace
        # window measures from the session and the poller only looks at plans.
        await _end_verify_session(title)
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    # The plan comes back with it. The row needs the run record `start_run` just
    # opened (the "last checked" line, the give-up clock, the carried human
    # answers), and the client was hand-synthesising a state without it.
    #
    # SHAPED THE WAY THE LIST ROUTE SHAPES IT, because the client REPLACES its
    # whole row with this object: a raw store record has no
    # `effective_live_branch`, so a repo that ships from `staging` would have
    # its row fall back to the flock-wide branch and start claiming the plan was
    # measured against the wrong one — and it would carry the conversation blob
    # the list route drops on purpose.
    return JSONResponse(
        {"ok": True, "session": title, "plan": _test_plan_row(started)},
        status_code=202,
    )


async def _run_where(plan: dict, where: str) -> tuple:
    """A run's explicit ``where`` → ``(run_target, checkout, checkout_branch,
    refusal)``: ``"branch"`` is the plan's own commit with nothing deployed,
    an environment's name its ``reach`` and branch; ``""`` leaves the repo's
    own target (``run_target`` None). An unknown environment is a 400
    ``refusal`` — a check run in the wrong place reports on the wrong system."""
    if not where:
        return None, "", "", None
    sha = str(plan.get("tip_sha") or plan.get("sha") or "")
    if where == _test_plans.BRANCH_WHERE:
        return "", sha, "", None
    env = await asyncio.to_thread(
        _test_plans.environment, str(plan.get("repo_root") or ""), where
    )
    if env is None:
        return (
            None,
            "",
            "",
            JSONResponse({"error": "no such environment: %s" % where}, status_code=400),
        )
    branch = str(env.get("branch") or "")
    return env["reach"], ("origin/%s" % branch) if branch else sha, branch, None


async def _verify_started_meanwhile(plan_id: str, expect: str):
    """The run route's 409 ``busy`` when the plan's run is no longer the one
    the route saw (``test_plans.run_token`` ≠ ``expect``) — asked right
    before a results file is cleared — else ``None``."""
    cur = await asyncio.to_thread(_test_plans.get, plan_id)
    if cur is not None and _test_plans.run_token(cur) != expect:
        return _verify_busy(str(cur.get("run_session") or ""))
    return None


async def _run_test_plan_in_session(
    plan: dict,
    owner: str,
    only: Optional[list],
    *,
    live: bool,
    where: str,
    run_target: Optional[str],
    checkout: str,
    checkout_branch: str,
    notes: str,
    walk: str,
    confirm: bool = False,
    expect: Optional[str] = None,
) -> JSONResponse:
    """``run_test_plan``'s SELF-VERIFY in the plan's OWN session ``owner``:
    one prompt — "verify the work you just did"
    (``test_plans.build_self_verify_prompt``) — with no pre-written steps;
    the agent writes its own into the results file and walks them, and tells
    the person about any only they can do. ``only`` and ``live`` are not
    used to pick a tree (its tree is its own branch); ``only`` (a re-run's
    ``steps``) asks the agent to re-check just those steps.

    The run is opened FIRST and the prompt handed over second: a session that
    is idle starts answering at once, and its answers need a running plan to
    land on. A hand-over that fails puts the plan back (``cancel_run``: the
    run settles ``blocked`` with the reason and the plan's steps come back)
    and says why — nothing was created, so there is nothing to close.
    ``expect`` is the run the route saw (``test_plans.run_token``): a run
    opened since is 409 ``busy``, before its results file is touched."""
    plan_id = str(plan["id"])
    repo_root = str(plan.get("repo_root") or "")
    prompt = _self_verify_prompt(
        plan,
        repo_notes=_test_plans.repo_notes(repo_root),
        target=(
            _test_plans.verify_target(repo_root) if run_target is None else run_target
        ),
        where=where,
        checkout_branch=checkout_branch,
        notes=_only_these_notes(plan, only, notes),
        confirm=confirm,
        walk=walk,
    )
    # The session's HEAD now: what the tree check holds the walk to.
    tip = ""
    inst = ENGINE.instances.get(owner)
    try:
        wt = inst.GetWorktreePath() if inst is not None else ""
        tip = (await asyncio.to_thread(_git_head_sha, wt)) if wt else ""
    except Exception:  # noqa: BLE001 — unknown, never a refusal
        tip = ""
    # The previous run's answers go first, exactly as for a checker: the
    # poller believes the first `finished: true` it reads. Not when a run
    # was opened meanwhile, though — that file is its walk's.
    if expect is not None:
        busy = await _verify_started_meanwhile(plan_id, expect)
        if busy is not None:
            return busy
    await asyncio.to_thread(_clear_verify_results, owner)
    try:
        started = await asyncio.to_thread(
            _test_plans.start_run,
            plan_id,
            owner,
            where=where,
            target=run_target,
            checkout=checkout,
            walk=walk,
            in_session=True,
            self_authored=True,
            confirm=confirm,
            tip_sha=str(tip or ""),
            expect=expect,
        )
    except _test_plans.RunBusy as busy_err:
        return _verify_busy(str(busy_err.args[0] if busy_err.args else ""))
    if started is None:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    told, reason = await asyncio.to_thread(_deliver_walk, owner, prompt)
    if not told:
        await asyncio.to_thread(
            _test_plans.cancel_run,
            plan_id,
            "couldn't hand the check to %s: %s" % (owner, reason),
        )
        return JSONResponse(
            {
                "error": "couldn't hand the check to %s: %s" % (owner, reason),
                "reason": "send_failed",
                # NOT "session": a 409 naming one reads as "already
                # verifying" to the flight driver.
                "owner": owner,
                "in_session": True,
            },
            status_code=409,
        )
    return JSONResponse(
        {
            "ok": True,
            "started": True,
            "session": owner,
            "in_session": True,
            "queued": told == "queued",
            "plan": _test_plan_row(_test_plans.get(plan_id) or started),
        },
        status_code=202,
    )


def _self_verify_prompt(plan: dict, *, walk: str, **kwargs) -> str:
    """``test_plans.build_self_verify_prompt`` with the run's ``walk`` and the
    previous run's answers (``test_plans.previous_for_prompt``), when the store
    takes them — a re-run is told what it found last time instead of starting
    blind. Falls back to the plain prompt on a store without them."""
    extra: dict = {"walk": walk}
    previous = getattr(_test_plans, "previous_for_prompt", None)
    if previous is not None:
        try:
            extra["previous"] = previous(plan)
        except Exception:  # noqa: BLE001 — a re-run without history still runs
            pass
    try:
        return _test_plans.build_self_verify_prompt(plan, **kwargs, **extra)
    except TypeError:
        return _test_plans.build_self_verify_prompt(plan, **kwargs)


def _only_these_notes(plan: dict, only: Optional[list], notes: str) -> str:
    """``notes`` plus "re-check only these steps" for a re-run of named steps
    (the per-step Run on a self-verify)."""
    if not only:
        return notes
    by_id = {s["id"]: s for s in plan.get("steps") or []}
    named = "; ".join(
        "%s (%s)" % (sid, str(by_id[sid].get("text") or "")[:160])
        for sid in only
        if sid in by_id
    )
    ask = (
        "Re-check ONLY these steps: %s. Write the results file again with "
        "every step — these with their new answers, the others with the "
        "answers you gave last time." % named
    )
    return ("%s\n\n%s" % (notes, ask)) if notes else ask


def _json_body(resp) -> dict:
    """A JSONResponse's body as a dict ({} when it is not one)."""
    try:
        body = json.loads(bytes(resp.body).decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError, AttributeError):
        return {}
    return body if isinstance(body, dict) else {}


def _run_launch_refusal(resp) -> JSONResponse:
    """A run whose verify session could not be created or typed into, with a
    machine-readable ``reason`` (docs/web-api.md, the run route): ``memory``
    when the launch gate refused for low memory (``memory_confirm``; its own
    sentence in ``detail``), ``launch_failed`` otherwise. A route's Verify stop
    reads it: memory → wait and retry with the reason on screen; anything else
    → fail with the sentence. Never a bare 409 a caller could mistake for
    "already verifying"."""
    body = _json_body(resp)
    if body.get("memory_confirm"):
        return JSONResponse(
            {
                "error": "memory is low — Verify can't start yet",
                "reason": "memory",
                "detail": str(body.get("message") or body.get("error") or ""),
            },
            status_code=409,
        )
    out = dict(body)
    out.setdefault("error", "Verify couldn't start")
    out["reason"] = "launch_failed"
    return JSONResponse(out, status_code=resp.status_code)


def _fix_refusal(status: int, error: str, detail: str, **extra) -> JSONResponse:
    """A Fix… refusal: the legacy ``error`` plus ``detail``, the one plain
    sentence the dialog shows as-is (no API path, no traceback, no folder)."""
    body = {"error": error, "detail": detail}
    body.update(extra)
    return JSONResponse(body, status_code=status)


_FIX_GENERIC_DETAIL = (
    "Couldn't start a fix session — MindFlock hit an error (details in the log)."
)


def _fix_detail_for(resp: JSONResponse) -> JSONResponse:
    """Give a downstream failure (create / send) the route's ``detail``.

    Those routes answer in their own ``error`` words, which may name a folder or
    a git line; the sentence is passed through only when it carries neither."""
    try:
        body = json.loads(bytes(resp.body).decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    if body.get("detail"):
        return resp
    err = str(body.get("error") or "").strip().splitlines()
    first = err[0].rstrip(".") if err else ""
    if first and "/" not in first and "Traceback" not in first and len(first) < 200:
        body["detail"] = "Couldn't start a fix session — %s." % first
    else:
        body["detail"] = _FIX_GENERIC_DETAIL
    body.setdefault("error", first or "fix session failed")
    return JSONResponse(body, status_code=resp.status_code)


@app.post("/api/test-plans/{plan_id:path}/confirm")
async def confirm_test_plan(
    plan_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """A PERSON confirms a verify waiting on them (``needs_you``).

    Body ``{"verified": true|false, "note"?: str, "steps"?: {id: "pass" |
    "fail"}}``. ``verified`` true → the steps still waiting are answered pass
    and the verify is ``passed``; false → they are answered fail with the
    note and it is ``failed`` (``test_plans.confirm_verify``; ``steps``
    answers named steps one by one, passed through only when given) → 200
    ``{"ok": true, "plan": <plan>, "delivered": bool}``. ``verified`` false
    also TELLS the session's own agent ("A person checked and says it does
    not work: <note>") when that session is open — ``delivered`` says whether
    it was. 409 ``{"error"}`` when the plan's verify is not in ``needs_you``;
    404 for no such plan; 400 for a body without a boolean ``verified``."""
    payload = payload if isinstance(payload, dict) else {}
    verified = payload.get("verified")
    if not isinstance(verified, bool):
        return JSONResponse(
            {"error": "verified must be true or false"}, status_code=400
        )
    note = payload.get("note")
    if note is not None and not isinstance(note, str):
        return JSONResponse({"error": "note must be a string"}, status_code=400)
    note = str(note or "").strip()
    steps = payload.get("steps")
    if steps is not None:
        if not isinstance(steps, dict) or not all(
            isinstance(k, str) and v in ("pass", "fail") for k, v in steps.items()
        ):
            return JSONResponse(
                {"error": 'steps must map step ids to "pass" or "fail"'},
                status_code=400,
            )
    try:
        if steps:
            try:
                plan = await asyncio.to_thread(
                    _test_plans.confirm_verify, plan_id, verified, note, steps=steps
                )
            except TypeError:  # a store without per-step answers
                plan = await asyncio.to_thread(
                    _test_plans.confirm_verify, plan_id, verified, note
                )
        else:
            plan = await asyncio.to_thread(
                _test_plans.confirm_verify, plan_id, verified, note
            )
    except _test_plans.NotNeedsYou as err:
        return JSONResponse({"error": str(err)}, status_code=409)
    except ValueError as err:  # a step map the store refused
        return JSONResponse({"error": str(err)}, status_code=400)
    if plan is None:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    delivered = False
    # The Workflow report's "Sent back" share: verified or not (never raises).
    await asyncio.to_thread(_rework.note_verify, plan, note)
    if not verified:
        delivered = await asyncio.to_thread(_tell_not_verified, plan, note)
    try:
        _events.BUS.emit(
            "session.test_plan_checked",
            session=plan_id,
            new="" if verified else "failed",
            data={
                "plan": plan_id,
                "title": plan.get("title") or plan_id,
                "confirmed": True,
                "verified": verified,
                "outcome": (plan["runs"][-1] if plan["runs"] else {}).get(
                    "outcome", ""
                ),
                "detail": (
                    ""
                    if verified
                    else "A person checked and says it does not work"
                    + (": %s" % note[:200] if note else ".")
                ),
            },
        )
    except Exception:  # noqa: BLE001 — an announcement never fails a confirm
        pass
    return JSONResponse(
        {"ok": True, "plan": _test_plan_row(plan), "delivered": bool(delivered)}
    )


def _tell_not_verified(plan: dict, note: str) -> bool:
    """A person said "Not verified": tell the session that did the work, when
    it is still open, so its agent can act on it → whether it was told.
    Queued behind its turn, never typed over it. Never raises."""
    try:
        owner = _verify_owner_session(plan)
        if not owner:
            return False
        text = "MindFlock — a person checked your work and says it does not work"
        text += (": %s" % note) if note else "."
        told, _why = _deliver_walk(owner, text)
        return bool(told)
    except Exception:  # noqa: BLE001
        return False


@app.post("/api/instances/{title}/verify")
async def instance_verify(title: str, request: Request, payload: Optional[dict] = None):
    """Verify this session's work NOW: find or create its plan (an empty one —
    nothing is generated; the agent writes its own steps) and start the
    self-verify in the session (``run_test_plan``) → 202 ``{"started": true,
    "plan": "<id>", "session", "queued"}`` (``queued``: the check waits behind
    the agent's current turn). Body ``{"notes"?: str, "environment"?: str}``.

    WHERE: an ``environment`` names a deployment to check (or ``"branch"``);
    without one, work that has NOT SHIPPED yet is checked on its own branch —
    never against the repo's deployed target, which does not have it yet —
    and shipped work against the repo's own target, as before. A refusal is
    the run route's own answer (409 busy / send_failed, 400 unknown
    environment, …); 404 for no such session, 409 for one with no workspace
    or not on a branch."""
    payload = payload if isinstance(payload, dict) else {}
    notes = payload.get("notes")
    if notes is not None and not isinstance(notes, str):
        return JSONResponse({"error": "notes must be a string"}, status_code=400)
    environment = payload.get("environment")
    if environment is not None and not isinstance(environment, str):
        return JSONResponse({"error": "environment must be a string"}, status_code=400)
    if not git_available():
        return _no_git_response()
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    peer_err = _peer_guard.refusal(inst, "Verify")
    if peer_err is not None:
        return peer_err
    pid, why = await asyncio.to_thread(_ensure_verify_plan, title)
    if not pid:
        return JSONResponse({"error": why or "couldn't start Verify"}, status_code=409)
    body = {"notes": str(notes or "")}
    where = str(environment or "").strip()
    if not where:
        plan = _test_plans.get(pid) or {}
        try:
            unshipped = bool(plan) and _test_plans._unshipped(plan)
        except Exception:  # noqa: BLE001 — unknown: the repo's own target
            unshipped = False
        if unshipped:
            where = _test_plans.BRANCH_WHERE
    if where:
        body["environment"] = where
    resp = await run_test_plan(pid, request, body)
    if resp.status_code >= 400:
        return resp
    body = _json_body(resp)
    return JSONResponse(
        {
            "started": True,
            "plan": pid,
            "session": body.get("session") or "",
            "queued": bool(body.get("queued")),
        },
        status_code=202,
    )


@app.post("/api/test-plans/{plan_id:path}/fix")
async def fix_failed_test_plan_steps(
    plan_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Have an agent fix what a check found → **202** ``{session, in_session,
    queued}``.

    Every refusal carries ``detail``: one plain sentence the dialog shows
    verbatim (round 5 — the toast used to print the raw API path of a 500).
    An unexpected failure is a 500 with the same shape, never a traceback.
    """
    try:
        resp = await _fix_failed_test_plan_steps(plan_id, request, payload)
    except Exception:  # noqa: BLE001 — answered as a sentence, logged in full
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("fix %s: %s", plan_id, traceback.format_exc())
        return _fix_refusal(500, "fix session failed", _FIX_GENERIC_DETAIL)
    if resp.status_code >= 400:
        return _fix_detail_for(resp)
    return resp


async def _fix_failed_test_plan_steps(
    plan_id: str, request: Request, payload: Optional[dict]
) -> JSONResponse:
    """Have an agent fix what a check found → **202** ``{session, in_session,
    queued}``.

    IN THE SESSION THAT DID THE WORK when it is still open
    (:func:`_verify_owner_session`), or when the body says ``"in_session":
    true``: its own agent gets the failed steps — each step's text, what was
    expected and the evidence note — queued behind its turn like the check,
    and Verify runs again once that turn ends (``_tpd.expect_fix``, the
    on-demand twin of a route's fix round). ``"in_session": false``, or a
    session that is gone, opens a separate ``fix-<plan>`` session as below
    (``in_session: false``).

    THE LOOP THIS CLOSES. A red checklist is the most valuable thing this feature
    produces — the work shipped, it does not do what it was for, and somebody
    observed exactly how — and until this route it was a dead end: the row's
    button opened the evidence and there was nothing to press next.

    An ORDINARY session, not the verify one. A verify run's entire posture is
    "report, never fix" (the single-file output contract, the git-excluded
    result file, the rule that it may write nothing else); reusing it to make a
    change would dismantle the property that makes its report readable as
    evidence in the first place. So this creates a normal session in the plan's
    repo, named for the plan, and hands it the failures.

    ``{"steps": ["s3"]}`` narrows it; the default is every step whose newest
    answer is ``fail``. 409 when nothing failed — a button that opens an empty
    session is worse than no button.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return _fix_refusal(
            404,
            "no Verify for %s" % plan_id,
            "That Verify no longer exists.",
        )
    in_flag = (payload or {}).get("in_session")
    if in_flag is not None and not isinstance(in_flag, bool):
        return _fix_refusal(
            400,
            "in_session must be true or false",
            "Choose whether to fix it in the same session or a new one.",
        )
    if not git_available():
        return _fix_refusal(
            409,
            "git is not available",
            "Git isn't installed, so MindFlock can't open a fix session.",
        )
    failures = _test_plans.failed_steps(plan)
    only = (payload or {}).get("steps")
    if only is not None:
        # VALIDATED LIKE /run'S, because the two silent answers here were both
        # wrong in the direction that wastes a session. A non-list (``"s3"``)
        # failed the isinstance test and silently widened the request to every
        # failure on the checklist; an id that does not exist, or one that
        # exists and did not fail, answered "nothing failed"
        # on a checklist with three red steps — which reads as the feature being
        # broken rather than the request being wrong.
        if not isinstance(only, list) or not only:
            return _fix_refusal(
                400,
                "steps must be a non-empty list of step ids",
                "Pick at least one failed step to fix.",
            )
        wanted = [str(s) for s in only]
        by_id = {s["id"] for s in plan["steps"]}
        unknown = [s for s in wanted if s not in by_id]
        if unknown:
            return _fix_refusal(
                400,
                "no such step: %s" % ", ".join(unknown),
                "That step isn't on the list any more — refresh and try again.",
                unknown_steps=unknown,
            )
        chosen = {f["step"]["id"] for f in failures if f["step"]["id"] in wanted}
        missing = [s for s in wanted if s not in chosen]
        if missing:
            return _fix_refusal(
                409,
                "%s didn't fail — there is nothing to fix there" % ", ".join(missing),
                "That step didn't fail, so there is nothing to fix there.",
            )
        failures = [f for f in failures if f["step"]["id"] in chosen]
    if not failures:
        return _fix_refusal(
            409,
            "no behavior here failed",
            "No step here failed, so there is nothing to fix.",
        )
    owner = (
        "" if in_flag is False else await asyncio.to_thread(_verify_owner_session, plan)
    )
    if owner or in_flag is True:
        return await _fix_in_session(plan, owner, failures)
    if not plan.get("repo_root"):
        return _fix_refusal(
            409,
            "this Verify has no repository to work in",
            "This Verify isn't tied to a repo, so a fix session has nowhere to work.",
        )
    title = "fix-%s" % plan_id
    prompt = _test_plans.build_fix_prompt(plan, failures)
    reclaimed = ""
    if title in ENGINE.instances and await asyncio.to_thread(
        _verify_session_usable, title
    ):
        # Already open — the normal state once you have pressed this and are
        # coming back with a second failure. Sending beats 409ing on the title.
        # "Open" means a workspace, not merely a record: a fix session whose
        # worktree has gone answers 409 "workspace no longer exists" for ever
        # otherwise, exactly as the run route's reuse path did.
        resp = await instance_send(title, {"text": prompt})
    else:
        if title in ENGINE.instances:
            await _end_verify_session(title)
        # THE REPO HAS TO STILL BE THERE, the same preflight `/run` does and for
        # a worse reason: `create_instance` CREATES a missing `repo_path` and
        # falls back to a git-less in-place session, so a checklist whose clone
        # has been moved or deleted started a real, billed agent in a brand-new
        # empty folder — holding instructions to reproduce and repair code that
        # is not there. Scoped to this branch, because a fix session's own
        # worktree can legitimately outlive the main repo.
        if not await asyncio.to_thread(
            _is_verify_repo_usable, plan.get("repo_root") or ""
        ):
            return _fix_refusal(
                409,
                "the repo this work was done in is gone "
                "(%s) — a fix session needs it to work in"
                % (plan.get("repo_root") or "no path recorded"),
                "The repo this work was done in is gone — "
                "a fix session needs it to work in.",
                repo_root=plan.get("repo_root") or "",
            )
        # THE SAME WEDGE /run CLEARS, and this route had none of it. The title
        # is derived from the plan, so the branch and the tmux name repeat on
        # every press: one leftover — and `close_instance` KEEPS the worktree on
        # purpose, so pressing Fix, ending the session and pressing Fix again is
        # enough — made every later press die inside `_bg_start`, minutes after
        # this route answered 202, with the raw git or tmux line landing in the
        # notifications bell and nowhere near the checklist.
        #
        # Cleared where that is safe, REPORTED where it is not: an empty
        # leftover is removed, a leftover with work in it is named in a 409
        # below. What this must never do is what the run route's own reclaim
        # does — force-remove and delete the branch — because the whole point of
        # a fix session is the changes in that tree.
        killed = await asyncio.to_thread(_kill_orphan_plan_tmux, title)
        if killed and log.ErrorLog is not None:
            log.ErrorLog.Printf("fix: killed orphan tmux session %s", killed)
        reclaimed, held = await asyncio.to_thread(
            _reclaim_plan_worktree, plan.get("repo_root") or "", title
        )
        if reclaimed and log.ErrorLog is not None:
            log.ErrorLog.Printf("fix: reclaimed empty worktree %s", reclaimed)
        if held:
            # DECLINED, which is a different thing from "nothing to do" and the
            # commonest case here: this session's job is to change the tree, so
            # the leftover from the last one usually HAS changes, and taking it
            # would delete them. Said now, naming the directory, instead of
            # dying in `_bg_start` minutes later with a raw git line that lands
            # in the notifications bell and never reaches this checklist.
            return _fix_refusal(
                409,
                "the last fix session's workspace is still holding "
                "this branch and has uncommitted work in it (%s) — reopen it "
                "from Recently closed to finish or discard that work, then "
                "press Fix again" % held,
                "The last fix session still has unsaved work on this branch — "
                "reopen it from Recently closed to finish or discard it, then "
                "press Fix again.",
                worktree=held,
            )
        resp = await create_instance(
            {"title": title, "repo_path": plan["repo_root"], "prompt": prompt},
            request,
        )
    if resp.status_code >= 400:
        return resp
    return JSONResponse(
        {
            "ok": True,
            "session": title,
            "reclaimed": bool(reclaimed),
            "in_session": False,
            "queued": False,
        },
        status_code=202,
    )


def _fix_in_session_prompt(plan: dict, failures: list) -> str:
    """The fix handed to the session that did the work: every failed step's
    text, what was expected, and the evidence note that says what happened."""
    parts = [
        "MindFlock — Verify found %s in the work you just did. Fix %s, then "
        "say what you changed. Verify runs again when you finish."
        % (
            "a problem" if len(failures) == 1 else "%d problems" % len(failures),
            "it" if len(failures) == 1 else "them",
        ),
        "",
    ]
    for n, failure in enumerate(failures, 1):
        step = failure.get("step") or {}
        parts += [
            "%d. %s" % (n, str(step.get("text") or "").strip()),
            "   Expected: %s"
            % (str(step.get("expect") or "").strip() or "(not stated)"),
            "   What happened: %s"
            % (str(failure.get("note") or "").strip() or "(no evidence was recorded)"),
            "",
        ]
    parts.append(
        "Reproduce each one first. If a step itself is wrong, say so instead "
        "of changing the code to satisfy it."
    )
    return "\n".join(parts)


async def _fix_in_session(plan: dict, owner: str, failures: list) -> JSONResponse:
    """``_fix_failed_test_plan_steps`` in the session that did the work: the
    fix prompt to ``owner``'s own agent (queued behind its turn), and Verify
    again once that turn ends → 202 ``{session, in_session: true, queued}``.
    No ``owner`` (the body asked for the same session and it is closed) → 409
    ``reason: "session_gone"``."""
    plan_id = str(plan.get("id") or "")
    if not owner:
        return _fix_refusal(
            409,
            "the session that did this work is closed",
            "The session that did this work is closed — fix it in a new "
            "session instead.",
            reason="session_gone",
        )
    told, why = await asyncio.to_thread(
        _deliver_walk, owner, _fix_in_session_prompt(plan, failures)
    )
    if not told:
        return _fix_refusal(
            409,
            "couldn't hand the fix to %s: %s" % (owner, why),
            "Couldn't hand the fix to %s — %s." % (owner, str(why).rstrip(".")),
            reason="send_failed",
            owner=owner,
        )
    from backend.web.core import test_plans_driver as _tpd

    _tpd.expect_fix(plan_id, owner)
    return JSONResponse(
        {
            "ok": True,
            "session": owner,
            "in_session": True,
            "queued": told == "queued",
        },
        status_code=202,
    )


@app.post("/api/test-plans/{plan_id:path}/regenerate")
async def regenerate_test_plan(
    plan_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Ask the model for this plan's steps again (202 — it lands in the store).

    The escape hatch for every generation failure: a timeout, a CLI with no
    headless mode, an unparseable answer, a worktree that had already gone. It
    is also how a plan whose steps read wrong gets a second draft.

    Runs against the session's own worktree and CLI when the session is still
    alive, and against the plan's repo otherwise (``generate`` falls back to
    ``repo_root`` as its cwd) — so a plan can still be regenerated long after the
    work that produced it has merged.

    ``{"focus": "…"}`` IS THE POINT OF THE SECOND DRAFT. This route used to take
    no body at all, so pressing Rewrite re-ran the identical prompt and hoped for
    a different answer — while the person pressing it had just read the weak
    checklist and knew exactly what should have been checked instead, which is
    the highest-signal input available anywhere in this feature and was being
    thrown away. It is stored on the plan rather than passed through, so a later
    push that re-reads the branch keeps honouring it: a correction you have to
    type twice is one you stop typing.

    409 WHILE A RUN IS IN FLIGHT. ``generate`` sets ``generating``
    unconditionally, and the run poller only ever looks at plans in ``running``
    — so rewriting mid-run orphaned a real, billed session forever: its result
    file was never read, the give-up clock never ran, and Cancel disappeared from
    the row along with the state that offered it.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    if plan["state"] == "running":
        return JSONResponse(
            {
                "error": "an agent is checking these behaviors right now — "
                "cancel the run first"
            },
            status_code=409,
        )
    focus = str((payload or {}).get("focus") or "").strip()
    if focus:
        _test_plans.set_focus(plan_id, focus)
    program, worktree = _test_plan_session_ctx(plan_id)
    _start_test_plan_generation(plan_id, program, worktree)
    return JSONResponse({"ok": True}, status_code=202)


@app.post("/api/test-plans/{plan_id:path}/steps")
async def add_test_plan_step(plan_id: str, payload: dict) -> JSONResponse:
    """Append a step a person wrote to the end of a plan.

    The generator knows what the diff changed and nothing about what the team
    knows: the flow that always breaks, the report nobody remembers to open. A
    checklist that cannot take those is a checklist people keep a second copy of
    somewhere else, and the second copy is the one that never gets run.

    ``actor`` defaults to ``"agent"`` here and only here. Everywhere else in this
    feature an unknown actor becomes ``"human"``, because there the actor is a
    MODEL's guess about a step it invented and the cost of being wrong is an
    agent silently passing something it could not observe. This is a person
    typing a step they have just decided to add; "run this for me" is what they
    are asking for, and they can see the toggle that says otherwise.
    """
    payload = payload or {}
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    # ``needs`` (earlier step ids this one relies on) only when sent, so a
    # body without it calls ``add_step`` exactly as before.
    extra = {"needs": payload["needs"]} if "needs" in payload else {}
    try:
        updated = await asyncio.to_thread(
            _test_plans.add_step,
            plan_id,
            str(payload.get("text") or ""),
            str(payload.get("expect") or ""),
            str(payload.get("actor") or "agent"),
            **extra,
        )
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if updated is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    return JSONResponse({"ok": True, "plan": updated})


@app.delete("/api/test-plans/{plan_id:path}/steps/{step_id}")
async def remove_test_plan_step(plan_id: str, step_id: str) -> JSONResponse:
    """Delete a step a person added. 400 for a generated one, 404 for neither.

    Only manual steps: a generated step comes back on the next regeneration, so
    a button that removed one would be a button whose effect quietly undoes
    itself. See ``test_plans.remove_step``.
    """
    try:
        updated = await asyncio.to_thread(_test_plans.remove_step, plan_id, step_id)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if updated is None:
        return JSONResponse(
            {"error": "no such step on %s: %s" % (plan_id, step_id)}, status_code=404
        )
    return JSONResponse({"ok": True, "plan": updated})


@app.patch("/api/test-plans/{plan_id:path}/steps/{step_id}")
async def edit_test_plan_step(
    plan_id: str, step_id: str, payload: dict
) -> JSONResponse:
    """Fix one step in place — ``{"text"?, "expect"?, "actor"?, "needs"?}``.

    The proportionate alternative to Rewrite. Correcting a single wrong sentence
    used to cost a model call, three minutes and every recorded answer on the
    plan; this costs the answers to the one step whose QUESTION changed, and
    nothing at all when only the actor moved. See ``test_plans.edit_step`` for
    why an edited step then counts as yours.

    An absent key means "leave it alone", which is what makes the actor toggle a
    one-field request rather than a read-modify-write of the whole step.
    """
    fields = {
        key: payload[key]
        for key in ("text", "expect", "actor", "needs")
        if isinstance(payload, dict) and key in payload
    }
    if not fields:
        return JSONResponse(
            {"error": "nothing to change — send text, expect, actor or needs"},
            status_code=400,
        )
    try:
        updated = await asyncio.to_thread(
            _test_plans.edit_step, plan_id, step_id, **fields
        )
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if updated is None:
        return JSONResponse(
            {"error": "no such step on %s: %s" % (plan_id, step_id)}, status_code=404
        )
    return JSONResponse({"ok": True, "plan": updated})


@app.post("/api/test-plans/{plan_id:path}/result")
def record_test_plan_result(plan_id: str, payload: dict) -> JSONResponse:
    """Record one step's outcome — the human half of a run.

    ``{"step_id", "result", "note"}``. Unlike the file a verify session writes
    (whose values are coerced, because a model cannot be told it sent something
    wrong), an unknown ``result`` here is a 400: this comes from our own UI, and
    quietly turning a typo into "blocked" would hide the bug.
    """
    payload = payload or {}
    step_id = str(payload.get("step_id", "") or "").strip()
    result = str(payload.get("result", "") or "").strip()
    note = str(payload.get("note", "") or "")
    before = _test_plans.get(plan_id) or {}
    was_failing = bool(_test_plans.failed_steps(before))
    # A plan with no current run asks nothing yet (open_human_steps is [] for
    # it, as the UI shows) — but this very answer opens one, and when it is
    # also the last thing owed, the flight parked on the plan must hear it.
    was_open = bool(before) and (
        bool(_test_plans.open_human_steps(before))
        or _test_plans._current_run(before) is None
    )
    try:
        plan = _test_plans.record_result(plan_id, step_id, result, note, by="human")
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=400)
    if plan is None:
        # record_result returns None for both "no such plan" and "no such step"
        # — from the caller's side they are the same mistake: it named something
        # that isn't there.
        return JSONResponse(
            {"error": "behavior not found: %s / %s" % (plan_id, step_id)},
            status_code=404,
        )
    if result == "fail" and not was_failing:
        _announce_step_failed(plan, step_id)
        _rework.note_step_failed(plan, step_id, note)  # never raises
    if was_open and not _test_plans.open_human_steps(plan):
        _announce_settled(plan)
        _rework.note_verify_passed(plan)  # never raises; only a passed walk
    return JSONResponse({"ok": True, "plan": plan})


def _announce_settled(plan: dict) -> None:
    """``session.test_plan_settled``: a person just answered the last open
    human item of a checklist a flight's verify step is waiting on — the
    flight driver's cue to move on now (``session`` is that flight's
    session). Nothing waits on it otherwise, so nothing is said."""
    pid = str(plan.get("id") or "")

    def _waits(f: dict) -> bool:
        step = _flights.step_view(f)
        if f["state"] != "waiting_you" or step.get("kind") != "verify":
            return False
        return str(f["step_states"][step["id"]]["detail"].get("plan") or "") == pid

    try:
        flights = _flights.list_flights(include_finished=False)
        waiting = next((f for f in flights if _waits(f)), None)
        if waiting is None:
            return
        _events.BUS.emit(
            "session.test_plan_settled",
            session=waiting["session"],
            data={
                "plan": pid,
                "title": plan.get("title") or pid,
                "branch": plan.get("branch") or "",
                "flight": waiting["id"],
            },
        )
    except Exception:  # noqa: BLE001 — an announcement never fails the answer
        pass


def _announce_step_failed(plan: dict, step_id: str) -> None:
    """``session.test_plan_step_failed``: a person's Fail just turned this
    checklist from not-failed to failed. The agent's own runs announce through
    ``session.test_plan_checked``; a hand-recorded Fail was silent, so the bell
    said "No notifications yet." beside a red Verify badge. Once per
    transition — a second Fail on an already-failed checklist is not news."""
    steps = plan.get("steps") or []
    idx = next((i for i, st in enumerate(steps) if st.get("id") == step_id), -1)
    try:
        _events.BUS.emit(
            "session.test_plan_step_failed",
            session=str(plan.get("id") or ""),
            new="failed",
            data={
                "plan": str(plan.get("id") or ""),
                "title": plan.get("title") or plan.get("id") or "",
                "branch": plan.get("branch") or "",
                "step": idx + 1,
                "text": str(steps[idx].get("text") or "")[:200] if idx >= 0 else "",
            },
        )
    except Exception:  # noqa: BLE001 — an announcement never fails the answer
        pass


@app.post("/api/test-plans/{plan_id:path}/deployed")
def mark_test_plan_deployed(plan_id: str) -> JSONResponse:
    """ "It's out — check it now." Skip the rest of the deploy wait.

    The manual counterpart to the clock in :func:`_check_test_plans_for_liveness`.
    A per-repo delay is a good guess and never a fact: a pipeline that usually
    takes fifteen minutes sometimes takes three, and a person watching it land
    should not have to wait out a timer that has already been proved wrong. So
    the wait has a door, and it is the only thing on this surface that moves a
    plan to ``due`` by hand.

    Deliberately NOT the inverse ("it hasn't deployed, wait longer"): the clock
    already errs long, and a plan that goes due early is recoverable — the steps
    are answerable whenever you like — while one nobody can release is not.

    Refuses anything that is not still waiting, rather than being idempotent
    about it: pressed on a plan that is already ``due`` this would be a no-op the
    UI never offers, and pressed on a ``done`` one it would silently reopen a
    checklist somebody had finished.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    if plan["state"] != "generated" or not plan["merged_at"]:
        return JSONResponse(
            {"error": "these behaviors are not waiting on a deploy"}, status_code=409
        )
    updated = _test_plans.mark_due(plan_id)
    if updated is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    _events.BUS.emit(
        "session.test_plan_due",
        session=plan_id,
        data={
            "plan": plan_id,
            "title": updated["title"],
            "live_branch": updated["live_branch"],
        },
    )
    return JSONResponse({"ok": True, "plan": updated})


@app.post("/api/test-plans/{plan_id:path}/shipped")
def mark_test_plan_shipped(plan_id: str) -> JSONResponse:
    """ "It's merged." A person says this work has reached the live branch.

    For the merges the due loop cannot see: a squash through another branch's
    pull request (a scratch branch, two tickets bundled) leaves no ancestry and
    no merged PR on this branch, and the content check misses whatever the
    live branch has since rewritten. Goes through exactly what the loop does
    when it sees a merge itself (:func:`_ship_test_plan`): the deploy wait, then
    ``due``, the event and the phone push.

    Refuses anything not still waiting for its merge (409), like ``/deployed``:
    a merged plan is already past this, and a due or finished one would be
    reopened or re-announced by a button the UI never offers there.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    if plan["state"] != "generated" or plan["merged_at"]:
        return JSONResponse(
            {"error": "these behaviors are not waiting for a merge"}, status_code=409
        )
    updated = _ship_test_plan(plan_id)
    if updated is None:
        return JSONResponse(
            {"error": "behaviors not found: %s" % plan_id}, status_code=404
        )
    return JSONResponse({"ok": True, "plan": updated})


@app.post("/api/test-plans/{plan_id:path}/cancel")
async def cancel_test_plan_run(plan_id: str) -> JSONResponse:
    """Stop this Verify and put the plan back → ``{"ok", "verify_stopped":
    true, "session", "closed", "told", "plan"}``.

    STOPS THE CHECK, NOT THE SESSION. A check in the session that did the
    work leaves that session running: a check still waiting on its prompt
    queue is withdrawn (so it never runs), and one its agent already picked
    up gets "this check was closed" (``told``). Only a separate checker
    session is closed (``closed``). ``verify_stopped`` is what the client
    reads — ``session`` names where the check was, not something stopped.

    Without this, a run you started by mistake — on the wrong commit, or one
    that has wedged — could only be stopped by hunting down its session, and
    the plan itself stayed ``running`` until the due loop's give-up clock
    expired. Idempotent on purpose: a plan whose session has already gone
    still gets its bookkeeping cleared.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    session_title = plan["run_session"]
    told = False
    if _run_is_in_session(plan) and session_title:
        told = await asyncio.to_thread(_tell_walk_closed, session_title, "cancelled")
    closed = await _end_verify_session(session_title)
    updated = await asyncio.to_thread(_test_plans.cancel_run, plan_id)
    return JSONResponse(
        {
            "ok": True,
            "verify_stopped": True,
            "session": session_title,
            "closed": closed,
            "told": bool(told),
            "plan": updated,
        }
    )


@app.post("/api/test-plans/{plan_id:path}/dismiss")
async def dismiss_test_plan_verify(plan_id: str) -> JSONResponse:
    """Take a settled Verify off the session's row (``test_plans.dismiss_verify``)
    → ``{"ok": true}``; 404 for no such plan (or a store without dismiss)."""
    dismiss = getattr(_test_plans, "dismiss_verify", None)
    if dismiss is None:
        return JSONResponse({"error": "dismiss isn't available"}, status_code=404)
    try:
        out = await asyncio.to_thread(dismiss, plan_id)
    except ValueError as err:
        return JSONResponse({"error": str(err)}, status_code=409)
    if out is None or out is False:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    return JSONResponse({"ok": True})


@app.delete("/api/test-plans/{plan_id:path}")
async def delete_test_plan(plan_id: str) -> JSONResponse:
    """Forget one plan. The dismiss button — a plan the user has decided not to
    run is noise, and there is no other way to clear one (they deliberately
    outlive their sessions, so deleting the session does not take the plan with
    it).

    A plan being verified right now ends that check first: in the session
    that did the work, a check still queued is withdrawn and one already
    picked up is told it was closed (``told``) — the session itself stays; a
    separate checker session is closed. Nothing would be left to write the
    results into, so an agent left checking would be burning minutes on a
    plan that no longer exists.
    """
    plan = _test_plans.get(plan_id)
    if plan is None:
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    told = False
    in_session = _run_is_in_session(plan)
    if plan.get("state") == "running" and in_session and plan["run_session"]:
        told = await asyncio.to_thread(
            _tell_walk_closed, plan["run_session"], "it was deleted"
        )
    if not _test_plans.delete(plan_id):
        return JSONResponse({"error": "no Verify for %s" % plan_id}, status_code=404)
    # The person's own session is never closed with its plan.
    closed = False if in_session else await _end_verify_session(plan["run_session"])
    return JSONResponse({"ok": True, "closed": closed, "told": bool(told)})


# --- Workspace disk management ------------------------------------------------
def _active_worktree_titles() -> dict:
    """``realpath(worktree) -> session title`` for every live instance.

    The worktree-in-use map the workspace list + bulk-clear handlers both need
    to tell an idle workspace apart from one a running session owns."""
    active = {}
    for inst in list(ENGINE.instances.values()):
        try:
            wp = inst.GetWorktreePath()
        except Exception:  # noqa: BLE001
            wp = ""
        if wp:
            active[os.path.realpath(wp)] = inst.Title
    return active


def _prune_base_clone_worktrees(named=()) -> None:
    """Forget ``named`` (the folders just removed) in every base clone under
    the managed workspace dirs (:func:`removals.forget`, by name) — never a
    repo-wide ``git worktree prune``, which forgets a person's worktree on an
    unplugged drive too.

    A removed linked worktree leaves a stale registration in its base repo(s);
    base clones are per-repo (``_base_<slug>``) so every one under every
    managed workspace dir is asked. Idempotent — shared by the single-delete
    and bulk-clear workspace paths."""
    ws_dirs = []
    s = provisioning.load_provision_settings()
    if s is not None:
        ws_dirs.append(str(s.workspace_dir))
    try:
        ws_dirs.append(str(provisioning.default_workspace_dir()))
    except Exception:  # noqa: BLE001
        pass
    seen = set()
    for ws in ws_dirs:
        ws = os.path.realpath(ws)
        if ws in seen or not os.path.isdir(ws):
            continue
        seen.add(ws)
        for entry in os.listdir(ws):
            if not provisioning.is_base_repo_dirname(entry):
                continue
            base = os.path.join(ws, entry)
            if os.path.isdir(base):
                from backend.web.core import removals

                for path in named:
                    removals.forget(base, path, "its workspace folder was deleted")


@app.get("/api/workspaces")
async def list_workspaces(sizes: int = 0) -> JSONResponse:
    """List every workspace directory on disk under the managed roots.

    The raw disk listing (the merged Recently-closed page uses ``/api/recent``,
    which filters and annotates it). ``size_bytes`` is only computed when
    ``?sizes=1``: a ``du`` over a large workspace stats every file and can take
    seconds when the page cache is cold.
    """
    entries = await asyncio.to_thread(scan_workspaces, None, bool(sizes))
    return JSONResponse({"workspaces": entries, "roots": _workspace_roots()})


@app.post("/api/workspaces/delete")
async def delete_workspace(payload: dict) -> JSONResponse:
    """Delete a workspace directory (destructive). Path must be a *direct child*
    of a managed root — this is the guard against traversal / deleting the root
    or arbitrary paths. If an active session lives there, it is killed first."""
    path = (payload or {}).get("path", "") or ""
    real = os.path.realpath(path) if path else ""
    roots = _workspace_roots()
    # realpath has already collapsed any `..`, so the proper-ancestor check
    # (core.workspaces._strictly_under) can't be escaped via traversal.
    is_allowed = (
        bool(real)
        and os.path.isdir(real)
        and any(_strictly_under(real, root) for root in roots)
    )
    if not is_allowed:
        return JSONResponse(
            {"error": "path is not within a managed workspace root"}, status_code=400
        )
    # ...and it has to be a directory this server actually LISTS as a workspace:
    # a flat child of a provisioning root, or a worktree leaf. _strictly_under
    # alone accepts any descendant at any depth, so without this a path like
    # `<workspace_dir>/_base_repo/src` passed every guard below (the base-clone
    # protection tests only the basename) and deleted a subtree inside a
    # protected clone. This is the "direct child" rule the docstring above and
    # docs/web-api.md have always claimed.
    listed = {
        os.path.realpath(e["path"])
        for e in await asyncio.to_thread(scan_workspaces, {}, False)
    }
    if real not in listed:
        return JSONResponse(
            {
                "error": "path is not a workspace directory (only a listed workspace or worktree can be deleted)"
            },
            status_code=400,
        )
    # Protect shared infrastructure dirs — deleting them is expensive to rebuild.
    base = os.path.basename(real)
    if _is_refresher_dirname(base):
        return JSONResponse(
            {"error": "this workspace is protected and cannot be deleted"},
            status_code=400,
        )
    if provisioning.is_base_repo_dirname(base):
        # K4: a base clone is only *shared infrastructure* while something
        # still points at it. With no attached worktrees and no active session
        # based on it, it's just disk — deletable.
        holders, worktrees = _base_clone_references(real)
        if holders or worktrees:
            parts = []
            if holders:
                parts.append("sessions: %s" % ", ".join(sorted(holders)))
            if worktrees:
                parts.append("%d attached worktree(s)" % len(worktrees))
            return JSONResponse(
                {
                    "error": "this base clone is still in use by %s — close/delete "
                    "those first" % "; ".join(parts)
                },
                status_code=400,
            )

    # The live session working in this directory ends through the one
    # end-of-session path (wipe): recorded in Recently closed, its children
    # re-parented. Two or more sessions on the dir (a copy and its origin) is
    # the folder-in-use case — refused, nothing changes.
    holders = [
        t
        for t, inst in list(ENGINE.instances.items())
        if _realpath_or_empty(inst) == real
    ]
    if len(holders) > 1:
        return JSONResponse(
            {"error": "folder in use", "sessions": sorted(holders)}, status_code=409
        )
    killed = None
    children: list = []
    if holders:
        try:
            # Waits for the teardown (end_session's default): the directory
            # is removed below, after its session is fully gone.
            ended = await asyncio.to_thread(
                _session_end.end_session, ENGINE, holders[0], wipe=True, pressed=True
            )
        except _session_end.FolderInUse as err:
            return JSONResponse(err.to_json(), status_code=409)
        except _session_end.SessionNotFound:
            ended = None
        if ended is not None:
            killed = ended["title"]
            children = ended["children"]

    # Read before the directory goes: a linked worktree's `.git` FILE names the
    # repo that holds its registration, which is the only way to prune a NESTED
    # worktree (`worktrees/feature/sc-1/slug`) — the old "is my parent named
    # worktrees" test is false for every branch name with a slash in it, so those
    # registrations were never pruned and later made `git worktree add` for the
    # same branch fail.
    wt_repo = _worktree_repo_path(_worktree_gitdir(real))

    def _remove() -> str:
        # 1.0: moved whole into the holding folder (core.holding), never
        # deleted in place; Left over lists it, with Put back.
        from backend.web.core import holding as _holding

        if os.path.lexists(real):
            _rec, err = _holding.put(
                real,
                "the person deleted the workspace",
                repo=wt_repo or "",
                kind="deleted",
            )
            if err:
                return err
        _close_cursor_window(real)
        _remove_trust_entry(real)  # GC ~/.claude.json trust entry (G3)
        # Prune the stale registration so `git worktree` stays consistent: from
        # the repo the worktree itself pointed at when we know it, else the old
        # sweep over every base clone under every managed workspace dir.
        if wt_repo and os.path.isdir(wt_repo):
            from backend.web.core import removals

            removals.forget(wt_repo, real, "its workspace folder was deleted")
            _prune_empty_worktree_dirs()
        elif os.path.dirname(real).endswith("worktrees"):
            _prune_base_clone_worktrees([real])
        return ""

    err = await asyncio.to_thread(_remove)
    if err:
        return JSONResponse(
            {"error": "Its folder stays: %s" % err, "killed_session": killed},
            status_code=409,
        )
    return JSONResponse(
        {"ok": True, "killed_session": killed, "children": children, "held": True}
    )


def _realpath_or_empty(inst) -> str:
    """``realpath`` of the instance's worktree, or "" when it has none."""
    try:
        wp = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        return ""
    return os.path.realpath(wp) if wp else ""


@app.get("/api/recent")
async def recent_list(sizes: int = 0) -> JSONResponse:
    """The Recently-closed page: closed sessions AND what is left on disk, in
    one list.

    One page rather than two, because "can I have this work back" and "can I
    have this disk back" are the same question asked about the same directory.
    Rows carry both identities — the closed session's title/branch/closed_at and
    the directory's kind/size/age. Not shown, but counted in ``hidden``:
    protected base clones / cache refreshers, and any workspace a LIVE session
    is using (that one is in the sidebar).

    ``?sizes=1`` adds ``size_bytes`` (a ``du`` per row — seconds on a cold
    cache), which is why the page loads without it first. (Its old "Put away
    folders unused for a week" sweep went: one age rule, Settings › Disk
    cleanup's, judges what can go — the cleanup story, T2-2.)
    """
    data = await asyncio.to_thread(recent_rows, bool(sizes))
    return JSONResponse(data)


# --------------------------------------------------------------------------- #
# IDE session discovery: adopt folders currently open in the configured IDE
# (opened outside MindFlock) as in-place sessions.
# --------------------------------------------------------------------------- #
# Realpaths already auto-adopted from Cursor, so the poll doesn't re-adopt a
# folder whose session the user killed (it stays memoized until the folder
# leaves Cursor's open list, i.e. the window is closed).
_CURSOR_SEEN: set = set()


def _session_for_path(abs_path: str) -> Optional[str]:
    """Title of an existing instance whose worktree is ``abs_path``, else None."""
    for inst in list(ENGINE.instances.values()):
        try:
            wp = inst.GetWorktreePath()
        except Exception:  # noqa: BLE001
            wp = ""
        if wp and os.path.realpath(wp) == abs_path:
            return inst.Title
    return None


def _create_inplace_session(abs_path: str):
    """Register an in-place session for ``abs_path`` and start it in the
    background. Caller must have validated it's a git repo with commits that is
    not already a session. Returns the (loading) instance."""
    title = _unique_title(os.path.basename(os.path.normpath(abs_path)) or "session")
    program = ENGINE.default_program()
    inst = session.NewInstance(
        session.InstanceOptions(
            title=title,
            path=abs_path,
            program=program,
            in_place=True,
        )
    )
    inst.SetStatus(Loading)
    with ENGINE.lock:
        ENGINE.instances[title] = inst

    async def _bg_start() -> None:
        # The person's guard hooks (off the loop: the adopt loop calls this
        # on it). A deny drops the row and leaves the folder marked seen, so
        # it is not re-adopted (and the script re-run) every tick.
        guard = await asyncio.to_thread(
            lambda: _user_guards.check_start(
                title=title, repo=abs_path, agent=program, source="cursor"
            )
        )
        if not guard.allowed:
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("in-place %s: %s", title, guard.message())
            _drop_failed_start(title, inst)
            _events.BUS.emit(
                "session.create_failed", session=title, data={"error": guard.message()}
            )
            return
        try:
            await asyncio.to_thread(inst.Start, True)
            await asyncio.to_thread(ENGINE.save)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to start in-place %s: %v", title, err)
            _drop_failed_start(title, inst)
            # The auto-adopt loop memoizes this folder's realpath in
            # ``_CURSOR_SEEN`` right after we return, so a failed start would
            # otherwise wedge the folder forever (every tick skips it) until the
            # Cursor window is closed. Drop it from the memo so the next tick
            # re-adopts and retries.
            try:
                _CURSOR_SEEN.discard(os.path.realpath(abs_path))
            except OSError:
                pass

    _register_task(_bg_start())
    return inst


# Continuous auto-adopt: turn every folder open in Cursor into an in-place
# session, the whole time the server runs. Toggleable at runtime (Settings →
# IDE / the API below) and persisted as ``ui.cursor_autoadopt``, so switching it
# off survives a server restart — it used to be memory-only and every restart
# (self-update, Restart server) silently switched it back on.
# CS_CURSOR_AUTOADOPT=0 forces it OFF at boot regardless of the setting.
def _cursor_autoadopt_boot_value() -> bool:
    if os.environ.get("CS_CURSOR_AUTOADOPT", "1") == "0":
        return False
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().ui.cursor_autoadopt is not False
    except Exception:  # noqa: BLE001 — an unreadable store keeps the old default
        return True


_CURSOR_AUTOADOPT_ENABLED = _cursor_autoadopt_boot_value()


# The cursor auto-adopt loop is started by the lifespan handler (it checks the
# runtime flag each tick so the sidebar switch can flip it without a restart).


@app.get("/api/cursor/autoadopt")
def cursor_autoadopt_status() -> JSONResponse:
    """Whether folders opened in the IDE are auto-adopted as in-place sessions."""
    return JSONResponse({"enabled": _CURSOR_AUTOADOPT_ENABLED})


@app.post("/api/cursor/autoadopt")
def cursor_autoadopt_set(
    payload: dict, allowed: bool = Depends(_auth.configure_allowed)
) -> JSONResponse:
    """Toggle IDE-folder auto-adoption. Body: ``{"enabled": <bool>}``. Owner
    only (``auth.may_configure``): on, it launches an agent in every folder
    opened in the IDE."""
    if not allowed:
        return _auth.configure_refused()
    global _CURSOR_AUTOADOPT_ENABLED
    _CURSOR_AUTOADOPT_ENABLED = bool((payload or {}).get("enabled"))
    try:
        from backend.config import settings as _settings

        _settings.update_settings(ui={"cursor_autoadopt": _CURSOR_AUTOADOPT_ENABLED})
    except Exception as err:  # noqa: BLE001 — the live toggle still applies
        if log.ErrorLog is not None:
            log.ErrorLog.Printf("cursor auto-adopt: persisting failed: %v", err)
    return JSONResponse({"enabled": _CURSOR_AUTOADOPT_ENABLED})


@app.get("/api/ide/open-on-ticket")
def ide_open_on_ticket_status() -> JSONResponse:
    """Whether a newly provisioned ticket/issue workspace is opened in the IDE.

    The EFFECTIVE value (env → settings.json → config.toml ``open_cursor``), so
    the switch shows what will actually happen, not just what settings.json
    holds."""
    from backend.session import provisioned as _prov

    return JSONResponse({"enabled": _prov.open_ide_on_ticket()})


@app.post("/api/ide/open-on-ticket")
def ide_open_on_ticket_set(payload: dict) -> JSONResponse:
    """Persist ``engine.open_cursor``. Body: ``{"enabled": <bool>}``. Saved in
    settings.json, which outranks a ``config.toml`` ``open_cursor = true``."""
    from backend.config import settings as _settings
    from backend.session import provisioned as _prov

    want = bool((payload or {}).get("enabled"))
    try:
        _settings.update_settings(engine={"open_cursor": want})
    except _settings.SettingsUnreadable:
        # Saving defaults over a file that didn't parse would lose it (and
        # settings sync would spread "everything deleted").
        return JSONResponse({"error": _settings.UNREADABLE_HINT}, status_code=409)
    return JSONResponse({"enabled": _prov.open_ide_on_ticket()})


@app.get("/api/scroll-speed")
def scroll_speed_get() -> JSONResponse:
    """Current terminal mouse-wheel scroll speed (lines per notch)."""
    return JSONResponse({"speed": load_scroll_speed()})


@app.post("/api/scroll-speed")
def scroll_speed_set(payload: dict) -> JSONResponse:
    """Persist the wheel scroll speed and apply it live to running terminals.

    Tunes the tmux copy-mode wheel binding (server-wide), so the change takes
    effect immediately on already-open terminals — no restart needed. The value
    is clamped to a sane range. Also written to settings ``ui.scroll_speed``
    (and stamped) so settings sync carries it to the user's other devices —
    the file stays the live value; the setting is what travels."""
    speed = save_scroll_speed((payload or {}).get("speed"))
    try:
        apply_scroll_speed(speed)
    except (
        Exception
    ):  # noqa: BLE001 — best-effort; persisted value still applies on next session
        pass
    try:
        from backend.config import settings as _settings

        _settings.update_settings(ui={"scroll_speed": speed})
        _settings_sync.local_change()
    except Exception:  # noqa: BLE001 — the live speed is set; sync is a bonus
        pass
    return JSONResponse({"speed": speed})


def _mobile_scroll_speed_body() -> dict:
    """The phone's scroll speed plus what it needs to undo the desktop's:
    ``speed`` lines per row dragged (``ui.mobile_scroll_speed``, default
    when unset) and ``lines_per_tick``, the lines tmux scrolls per wheel tick
    at the desktop speed (``desktop``)."""
    from backend.config import settings as _settings

    speed = _settings.load_settings().ui.mobile_scroll_speed
    desktop = load_scroll_speed()
    return {
        "speed": _settings.MOBILE_SCROLL_SPEED_DEFAULT if speed is None else speed,
        "default": _settings.MOBILE_SCROLL_SPEED_DEFAULT,
        "min": _settings.MOBILE_SCROLL_SPEED_MIN,
        "max": _settings.MOBILE_SCROLL_SPEED_MAX,
        "desktop": desktop,
        "lines_per_tick": scroll_lines_per_tick(desktop),
    }


@app.get("/api/mobile-scroll-speed")
def mobile_scroll_speed_get() -> JSONResponse:
    """The phone's touch-scroll speed (/m ⋯ → Scroll speed), independent of
    the desktop wheel speed: see :func:`_mobile_scroll_speed_body`."""
    return JSONResponse(_mobile_scroll_speed_body())


@app.post("/api/mobile-scroll-speed")
def mobile_scroll_speed_set(payload: dict) -> JSONResponse:
    """Save the phone's scroll speed (``{"speed": n}``, whole lines per row
    dragged, clamped 1 … 8) as the synced setting ``ui.mobile_scroll_speed``;
    a server setting survives the phone clearing its site data."""
    from backend.config import settings as _settings

    speed = _settings._opt_mobile_scroll_speed((payload or {}).get("speed"))
    if speed is None:
        return JSONResponse({"error": "speed must be a number"}, status_code=400)
    try:
        _settings.update_settings(ui={"mobile_scroll_speed": speed})
    except _settings.SettingsUnreadable:
        return JSONResponse({"error": _settings.UNREADABLE_HINT}, status_code=409)
    try:
        _settings_sync.local_change()
    except Exception:  # noqa: BLE001 — saved here; sync is a bonus
        pass
    return JSONResponse(_mobile_scroll_speed_body())


@app.get("/api/providers")
def list_providers() -> JSONResponse:
    """The registered coding-CLI providers.

    Lets the UI offer a provider picker for new sessions (set as the session's
    ``program``). The catch-all ``generic`` provider is omitted — it's the
    fallback for an arbitrary typed-in program, not a choice.
    """
    from backend.providers import auth_profiles as _ap
    from backend.providers import capabilities as _provider_capabilities

    out = []
    for p in providers.all_providers():
        if p.name == "generic":
            continue
        out.append(
            {
                "name": p.name,
                "aliases": list(getattr(p, "program_aliases", ()) or ()),
                # How a person sees the agent: its display name and its
                # vendor's logo file in /agents/ ("" = the id, a monogram).
                **provider_config.provider_identity(p),
                # Usage-window knowledge (E): how this CLI's limits reset in time, so
                # the UI can explain it and the scheduled refresh can pick a cadence.
                "usage_window": p.usage_window(),
                # Which rungs of the neutral thinking-effort ladder this CLI can
                # actually distinguish, so a per-item Effort picker can say where
                # a given queue's CLI tops out instead of offering six rungs that
                # silently collapse into three (see providers/effort.py).
                "effort": _provider_effort.capability(p),
                # The phone's Model picker: the families this CLI can be
                # started on (``opus``), best first, sent as ``profile_model``.
                # ``[]`` = no picker — the CLI has none, or a session with no
                # account pick runs as a key/OpenRouter account that names its
                # own models. Unpicked, the CLI runs on its own default.
                "models": (
                    []
                    if _ap.default_account_names_model(p.name)
                    else list(p.model_choices())
                ),
                # The 1.0 features this CLI has, one row each in a fixed order
                # (backend/providers/capabilities.py). Where ``has`` is false,
                # show ``words`` (a plain sentence naming the CLI) instead of
                # the control.
                "capabilities": [
                    {k: row[k] for k in ("feature", "title", "has", "words")}
                    for row in _provider_capabilities.report(p)
                ],
                # Moving a session to another computer: whether the
                # conversation itself travels (the CLI's ``device_carry``,
                # core.session_handoff) or the agent carries on there from a
                # summary. The Move words say which before the move.
                "carry": p.device_carry() is not None,
            }
        )
    default = ENGINE.default_program()
    try:
        # The provider NAME behind the default (which may be an alias, a path
        # or a full command): the row whose ``models`` a create that sends no
        # ``program`` — the phone's — would launch with.
        default_name = providers.resolve(default).name if default else ""
    except Exception:  # noqa: BLE001
        default_name = ""
    return JSONResponse(
        {"providers": out, "default": default, "default_name": default_name}
    )


@app.get("/api/window-refresh")
def get_window_refresh() -> JSONResponse:
    """The scheduled window-refresh config + per-provider window knowledge and
    next-fire time (roadmap E)."""
    cfg = _window_refresh.get_config()
    opts = []
    for p in providers.all_providers():
        if p.name == "generic":
            continue
        opts.append(
            {
                "name": p.name,
                "window": p.usage_window(),
                "next_fire": _window_refresh.next_fire_at(p.name, cfg),
                "last_fired": cfg["last_fired"].get(p.name, 0.0),
            }
        )
    return JSONResponse(
        {
            "enabled": cfg["enabled"],
            "interval_hours": cfg["interval_hours"],
            "anchor_time": cfg["anchor_time"],
            "providers": cfg["providers"],
            "options": opts,
        }
    )


@app.post("/api/window-refresh")
def set_window_refresh(payload: dict) -> JSONResponse:
    """Enable/disable the schedule, set the interval OR a daily anchor time, and
    pick which providers to keep warm. Only the fields present in the body are
    changed. ``anchor_time`` ("HH:MM", or "" to clear) fires a fresh window
    daily at that time and takes precedence over the interval."""
    payload = payload or {}
    cfg = _window_refresh.set_config(
        enabled=payload.get("enabled"),
        interval_hours=payload.get("interval_hours"),
        anchor_time=payload.get("anchor_time"),
        providers=payload.get("providers"),
    )
    return JSONResponse(
        {
            "enabled": cfg["enabled"],
            "interval_hours": cfg["interval_hours"],
            "anchor_time": cfg["anchor_time"],
            "providers": cfg["providers"],
        }
    )


# --------------------------------------------------------------------------- #
# Terminal websocket: bridge xterm.js <-> a `tmux attach-session` PTY
# --------------------------------------------------------------------------- #
# The PTY<->websocket pump is core.terminal.pump_pty (shared with addons),
# under the name the call sites use.
_serve_pty = pump_pty


# --------------------------------------------------------------------------- #
# Peer links (docs/peer-link.md): routes/peer.py
# --------------------------------------------------------------------------- #
app.include_router(_peer_routes.router)
app.include_router(_peer_session_routes.router)
app.include_router(_chat_routes.router)
app.include_router(_guest_routes.router)
# Reach my devices from anywhere (docs/devices-anywhere.md)
app.include_router(_devices_anywhere_routes.router)


async def _attach_pty(ws: WebSocket, name: str, guest: bool, watch: bool = False):
    """A tmux client on ``name`` for a terminal websocket (a guest's
    READ-ONLY, see terminal_ws; an answer-only phone's also never sizes the
    window: ``watch``), or None once the socket is closed with why.

    Never on the event loop (incident 2026-11-10: a spawn that forked a
    1.7 GB server on the loop never returned and froze every request):
    core.terminal_ws.attach_off_loop spawns on a thread, two at a time
    server-wide, and gives up after ATTACH_TIMEOUT_S — the socket closes
    with 1013 and the reason, and the server keeps answering."""

    # At the page's own size when it says (core.terminal_ws.initial_dims): a
    # 24x80 start reflows the window and loses its copy-mode place.
    rows, cols = _terminal_ws.initial_dims(ws)

    def spawn():
        # A window a Ctrl+F index left 2048 rows tall would show as a few
        # flickering rows of it, under a "[0,2017]" offset in the status bar.
        try:
            _pane_scroll_find.heal(name)
        except Exception:  # noqa: BLE001 — never block an attach on it
            pass
        if watch:
            return _guest_terminal.spawn_readonly_attach(
                name, rows, cols, ignore_size=True
            )
        if guest:
            return _guest_terminal.spawn_readonly_attach(name, rows, cols)
        return mux.attach(name, dimensions=(rows, cols))

    try:
        # socket=ws: this handler owns the client; it is reaped when the
        # handler ends without detaching it, however it ends.
        return await _terminal_ws.attach_off_loop(spawn, socket=ws)
    except _terminal_ws.AttachTimeout as err:
        frame, code = {"type": "error", "message": str(err)}, _terminal_ws.TIMEOUT_CLOSE
    except Exception as err:  # noqa: BLE001
        frame, code = {"type": "error", "message": str(err)}, 4500
    try:
        await ws.send_text(json.dumps(frame))
        await ws.close(code=code)
    except Exception:  # noqa: BLE001 — the browser already left
        pass
    return None


@app.websocket("/api/instances/{title}/shell")
async def shell_ws(ws: WebSocket, title: str) -> None:
    """Interactive shell in the session's workspace dir (a separate tmux session
    from the agent, created on demand and persisted across reconnects)."""
    await ws.accept()
    inst = ENGINE.instances.get(title)
    if inst is None:
        await ws.close(code=4404)
        return
    wt = inst.GetWorktreePath()
    if not wt:
        await ws.send_text(
            json.dumps({"type": "error", "message": "workspace not ready yet"})
        )
        await ws.close(code=4409)
        return

    # Off the event loop (see terminal_ws): creating/attaching the shell tmux
    # session shells out, so running it inline serialized concurrent restores.
    name, err = await asyncio.to_thread(_ensure_shell_session, title, wt)
    if err is not None:
        await ws.send_text(
            json.dumps({"type": "error", "message": "failed to start shell: " + err})
        )
        await ws.close(code=4500)
        return

    # A guest link's browser never holds a writable tmux client (the prefix
    # key would hand them tmux itself): read-only attach for output, their
    # keystrokes by send-keys into the pane (core.guest_terminal).
    guest = _guests.scope_guest(ws) is not None
    proc = await _attach_pty(ws, name, guest)
    if proc is None:
        return
    # pump_pty detaches it with proc.terminate(): off the loop (core.terminal_ws).
    proc = _terminal_ws.detaching(proc)
    typist = (
        _guest_terminal.Typist(name, _guest_terminal.send_keys).start()
        if guest
        else None
    )
    # Typing in the session's shell is presence at the window too — a person
    # running git commands there does not need a push about this session. Same
    # post-attach grace as the agent terminal: tmux's client probes are
    # answered by the emulator, not the human.
    attached_at = time.time()
    # The shell is the session's keyboard too (core.ownership): read-only
    # unless this person drives, exactly like the agent terminal.
    person, device = _ownership.caller(ws)
    loop = asyncio.get_running_loop()
    out_q: "asyncio.Queue" = asyncio.Queue()

    def _tell(frame: dict) -> None:  # any thread
        try:
            loop.call_soon_threadsafe(out_q.put_nowait, json.dumps(frame))
        except RuntimeError:
            pass

    conn = _ownership.attach(title, person, device, notify=_tell)
    out_q.put_nowait(json.dumps(_ownership.mode(title, person)))

    def _presence() -> None:
        if time.time() - attached_at > _ATTACH_PROBE_GRACE_S:
            _note_human_input(title, person, device)

    def _gate(data):
        moving = _moving_notice(title)
        if moving:
            # Moving between devices (core.input_hold): its shell waits too —
            # whatever ran there now would be left behind by the move.
            return moving
        ok, notice = _ownership.may_type(conn)
        if not ok:
            return notice
        if typist is None:
            return None
        # A guest's: delivered by send-keys, never through the attach client
        # (so pump_pty drops it — and does not stamp presence: done here).
        _presence()
        typist.type(data if isinstance(data, bytes) else data.encode("utf-8"))
        return ""

    try:
        await _serve_pty(
            ws,
            proc,
            allow_input=True,
            on_input=_presence,
            gate=_gate,
            out_q=out_q,
        )
    finally:
        _ownership.detach(conn)
        if typist is not None:
            typist.close()


@app.get("/api/instances/{title}/prompt")
def pane_prompt(title: str, q: str = "") -> JSONResponse:
    """Full body of the newest USER prompt starting with ``q`` (the TUI's
    width-truncated pinned row) — the desktop prompt bar's expansion for
    prompts older than the latest. ``{"text": null}`` on no match."""
    inst = ENGINE.instances.get(title)
    if inst is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    return JSONResponse({"text": _session_find_prompt(inst, q)})


@app.get("/api/instances/{title}/history")
def pane_history(title: str, pane: str = "agent") -> PlainTextResponse:
    """Full tmux scrollback of the agent/shell pane as plain text.

    The web terminals attach to tmux, so xterm.js only ever holds one screen —
    the real history lives in tmux on the server. The pane-header "Copy all"
    button copies this to the clipboard, and the history overlay
    (frontend HistoryOverlay.tsx) renders it as a scrollable, selectable page
    (drag-selection can't scroll through tmux history in the live terminal).
    """
    inst = ENGINE.instances.get(title)
    if inst is None:
        return PlainTextResponse("instance not found", status_code=404)
    if pane != "shell":
        # The agent TUI redraws in place, so its tmux capture holds only
        # scroll-off fragments plus the current frame — incomplete, and laced
        # with the TUI's chrome (input box, status rows). The provider
        # transcript is the complete conversation; ALWAYS prefer it, falling
        # through to the capture only when none exists (non-Claude providers,
        # fresh sessions).
        # By tmux session name, not just the worktree: sibling windows on the
        # same directory share a transcript dir, and only the window's own
        # thread marker says which conversation is THIS pane's.
        text = _agent_transcript_text(
            inst.GetWorktreePath(), tmux.to_mindflock_tmux_name(title)
        )
        if text:
            return PlainTextResponse(text)
    base = (
        _shell_tmux_name(title)
        if pane == "shell"
        else tmux.to_mindflock_tmux_name(title)
    )
    name = _live_session_name(base)
    if name is None:
        return PlainTextResponse("no live session", status_code=404)
    try:
        out = mux.run(
            # -p print to stdout, -J join wrapped lines, -S - from the very
            # start of the scrollback. Targets the session's active pane.
            [
                "tmux",
                "capture-pane",
                "-p",
                "-J",
                "-t",
                _exact_pane_target(name),
                "-S",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        return PlainTextResponse("capture timed out", status_code=500)
    if out.returncode != 0:
        return PlainTextResponse(
            out.stderr.strip() or "capture failed", status_code=500
        )
    return PlainTextResponse(out.stdout.rstrip("\n") + "\n")


# --- Session search, hand-off and the structured transcript ----------------- #
# core.session_search (opt-in FTS5 index of past conversations),
# core.session_handoff (a prompt that continues an old session elsewhere) and
# core.transcript_blocks (the transcript as typed blocks). Reads run in a
# thread: they touch SQLite and transcript files.


@app.get("/api/session-search")
async def session_search_route(
    request: Request, q: str = "", limit: int = 20, sort: str = "relevance"
) -> JSONResponse:
    """Search past sessions' conversations (``{query, results, status}``).
    Empty results with ``status.enabled: false`` until a person turns it on.
    A request over the device link gets no paths or resume commands."""
    from backend.web.core import session_search as _ss

    _ss.ensure_running()
    return JSONResponse(
        await asyncio.to_thread(
            _ss.search,
            q,
            limit,
            "newest" if sort == "newest" else "relevance",
            _remote_origin.link_of(request) is None,
        )
    )


@app.get("/api/session-purposes/settings")
async def session_purposes_settings() -> JSONResponse:
    """Model-written session purposes: ``{"enabled", "setting",
    "available", "env"}`` (core.session_purpose.settings)."""
    return JSONResponse(await asyncio.to_thread(_session_purpose.settings))


@app.put("/api/session-purposes/settings")
async def session_purposes_set(payload: dict, request: Request) -> JSONResponse:
    """``{"enabled": true|false|null}`` — on, off, or back to the default
    (on when a model path exists). Off: rows show the rule headline
    (``purpose_source: "prompt"``) and no model is asked. Owner only."""
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    value = (payload or {}).get("enabled", "missing")
    if value is not None and not isinstance(value, bool):
        return JSONResponse(
            {"error": "enabled must be true, false or null"}, status_code=400
        )
    return JSONResponse(await asyncio.to_thread(_session_purpose.set_enabled, value))


@app.get("/api/session-search/settings")
async def session_search_settings() -> JSONResponse:
    """The index's switch and state (``session_search.status``)."""
    from backend.web.core import session_search as _ss

    _ss.ensure_running()
    return JSONResponse(await asyncio.to_thread(_ss.status))


@app.put("/api/session-search/settings")
async def session_search_set(payload: dict, request: Request) -> JSONResponse:
    """``{"enabled": true}`` starts indexing; ``false`` stops it and DELETES
    the index file. A settings change: owner only (``auth.may_configure``)."""
    from backend.config.settings import UNREADABLE_HINT, SettingsUnreadable
    from backend.web.core import session_search as _ss

    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    if not isinstance((payload or {}).get("enabled"), bool):
        return JSONResponse({"error": "enabled must be true or false"}, status_code=400)
    if payload["enabled"] and not _ss.fts5_available():
        return JSONResponse({"error": _ss.UNAVAILABLE}, status_code=409)
    try:
        await asyncio.to_thread(_ss.set_enabled, payload["enabled"])
    except SettingsUnreadable:
        return JSONResponse({"error": UNREADABLE_HINT}, status_code=409)
    return JSONResponse(await asyncio.to_thread(_ss.status))


@app.get("/api/session-handoff")
async def session_handoff_route(
    title: str = "",
    closed_id: str = "",
    key: int = 0,
    form: str = "focused",
    max_chars: int = 0,
) -> JSONResponse:
    """A prompt that continues a past conversation in a new session:
    ``{prompt, form, chars, source}``. Name the conversation by a live
    session ``title``, a Recently closed ``closed_id``, or a search result
    ``key``; ``form`` is ``focused`` (default) or ``full``."""
    from backend.web.core import session_handoff as _sh
    from backend.web.core import session_search as _ss

    if form not in _sh.FORMS:
        return JSONResponse({"error": "form must be focused or full"}, status_code=400)
    try:
        if key:
            row = await asyncio.to_thread(_ss.conversation, key)
            if row is None:
                return JSONResponse({"error": "no such search result"}, status_code=404)
            res = await asyncio.to_thread(_sh.for_indexed, row, form, max_chars or None)
        elif closed_id:
            entry = next(
                (e for e in _load_recently_closed() if e.get("id") == closed_id), None
            )
            if entry is None:
                return JSONResponse(
                    {"error": "no such closed session"}, status_code=404
                )
            res = await asyncio.to_thread(
                _sh.for_closed, entry, form, max_chars or None
            )
        elif title:
            inst = ENGINE.instances.get(title)
            if inst is None:
                return JSONResponse({"error": "instance not found"}, status_code=404)
            res = await asyncio.to_thread(
                _sh.for_session, inst, form, max_chars or None
            )
        else:
            return JSONResponse(
                {"error": "give title, closed_id or key"}, status_code=400
            )
    except _sh.HandoffError as err:
        return JSONResponse({"error": str(err)}, status_code=404)
    return JSONResponse(res)


@app.get("/api/instances/{title}/conversation")
async def pane_conversation(
    title: str, after: int = 0, conversation: str = "", max_bytes: int = 0
) -> JSONResponse:
    """THIS window's transcript as typed blocks from byte ``after`` on
    (``core.transcript_blocks``): ``{provider, conversation_id, blocks,
    offset, size, more, reset}``. Pass ``offset`` back as ``after`` (and
    ``conversation_id`` as ``conversation``) to fetch only what is new; a
    changed conversation restarts at 0 with ``reset: true``."""
    from backend.web.core import transcript_blocks as _tb

    inst = ENGINE.instances.get(title)
    if inst is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    program = getattr(inst, "Program", "") or ""
    kind = _tb.provider_kind(program)
    wt = inst.GetWorktreePath() or ""
    path = _tb.session_transcript(program, wt, tmux.to_mindflock_tmux_name(title))
    if not kind or not path:
        return JSONResponse(
            {
                "provider": kind,
                "conversation_id": "",
                "blocks": [],
                "offset": 0,
                "size": 0,
                "more": False,
                "reset": bool(after),
            }
        )
    base = os.path.basename(path)
    cid = base[: -len(".jsonl")] if base.endswith(".jsonl") else base
    if kind == "codex":
        cid = "-".join(cid.split("-")[-5:])
    reset = bool(conversation) and conversation != cid
    budget = max_bytes if 0 < max_bytes <= 8 * 1024 * 1024 else _tb.DEFAULT_MAX_BYTES
    try:
        got = await asyncio.to_thread(
            _tb.read_blocks, path, kind, 0 if reset else after, budget
        )
    except OSError as err:
        return JSONResponse({"error": str(err)}, status_code=500)
    got["reset"] = bool(got.get("reset")) or reset
    return JSONResponse({"provider": kind, "conversation_id": cid, **got})


def _agent_output(inst, title: str, view: str):
    """The text behind one ``/output`` view → ``(view, text, fallback, error,
    status)``. Blocking (transcript reads, tmux) — call via
    ``asyncio.to_thread``. See :mod:`backend.web.core.agent_io`."""
    wt = ""
    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        wt = ""
    tmux_name = tmux.to_mindflock_tmux_name(title)
    fallback = False
    if view == "last_reply":
        text = None
        try:
            prov = providers.resolve(getattr(inst, "Program", "") or "")
            text = prov.last_assistant_text(tmux_name, wt)
        except Exception:  # noqa: BLE001 — no reply reads as "use the screen"
            text = None
        if isinstance(text, str) and text.strip():
            return "last_reply", text, False, None, 200
        # No transcript for this provider (or no reply yet): the screen is the
        # closest thing to "what it said last" — and saying so is the contract.
        view, fallback = "screen", True
    if view == "transcript":
        # Exactly /history?pane=agent's source chain: the provider transcript,
        # else the pane's whole scrollback.
        text = _agent_transcript_text(wt, tmux_name) if wt else ""
        if text:
            return "transcript", text, False, None, 200
        name = _live_session_name(tmux_name)
        if name is None:
            return view, "", False, "no live session", 409
        text, cap_err = _agent_io.capture_scrollback(name)
        if cap_err is not None:
            return view, "", False, cap_err, 500
        return "transcript", text, False, None, 200
    name = _live_session_name(tmux_name)
    if name is None:
        return view, "", fallback, "no live session", 409
    text, cap_err = _agent_io.capture_screen(name)
    if cap_err is not None:
        return view, "", fallback, cap_err, 500
    return "screen", text, fallback, None, 200


@app.get("/api/instances/{title}/output")
async def instance_output(
    title: str, view: str = "last_reply", max_chars: Optional[str] = None
) -> JSONResponse:
    """What the session's agent produced, for another agent to read.

    ``view``: ``last_reply`` (default — the provider's newest assistant
    message; falls back to ``screen`` with ``"fallback": true`` when the
    provider has none), ``transcript`` (the text ``/history?pane=agent``
    serves) or ``screen`` (the visible pane only — what a dialog looks like).
    ``max_chars`` (default 6000, capped at 50000) keeps the TAIL.

    → ``{"view", "text", "truncated", "activity"}`` (+ ``"fallback": true``).
    404 unknown session, 400 bad view/max_chars, 409 ``no live session`` when
    the view needs the tmux pane and it is gone.
    """
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    if view not in _agent_io.OUTPUT_VIEWS:
        return JSONResponse(
            {"error": "view must be one of: %s" % ", ".join(_agent_io.OUTPUT_VIEWS)},
            status_code=400,
        )
    limit_chars, perr = _agent_io.parse_max_chars(max_chars)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    if view == "say":
        # The spoken line (core.spoken): ≤320 chars by construction, so never
        # truncated; ``source`` says where it came from ("hook" = the reply's
        # own Say: line, "digest" = made from the reply, "none" = nothing).
        sp = await asyncio.to_thread(_spoken.spoken_for, title, inst)
        try:
            activity = await _agent_activity_soon(inst, title)
        except Exception:  # noqa: BLE001 — enrichment only
            activity = ""
        return JSONResponse(
            {
                "view": "say",
                "text": sp.get("say") or "",
                "source": sp.get("source") or "none",
                "has_question": bool(sp.get("has_question")),
                "truncated": False,
                "activity": activity,
            }
        )
    got_view, text, fallback, oerr, status = await asyncio.to_thread(
        _agent_output, inst, title, view
    )
    if oerr is not None:
        return JSONResponse({"error": oerr}, status_code=status)
    text, truncated = _agent_io.tail(text, limit_chars)
    try:
        activity = await _agent_activity_soon(inst, title)
    except Exception:  # noqa: BLE001 — enrichment only
        activity = ""
    body = {
        "view": got_view,
        "text": text,
        "truncated": truncated,
        "activity": activity,
    }
    if fallback:
        body["fallback"] = True
    return JSONResponse(body)


@app.post("/api/instances/{title}/answer")
async def instance_answer(
    title: str, request: Request, payload: dict = None
) -> JSONResponse:
    """Answer a dialog the session's agent is blocked on.

    Body ``{"text"?: str, "keys"?: [..]}``: ``text`` (≤ 2000 chars, control
    characters stripped) is typed literally WITHOUT an Enter, then each key
    (allow-list: ``Enter Escape Up Down Left Right Tab BTab Space 1..9 y n``) is
    pressed in order. Allowed only while the agent's live (uncached) activity
    is ``clarify`` or ``limit``, or while its provider PARSES a dialog on the
    visible screen whatever the reading says (screen evidence beats the
    activity layer) — anything else is 409, because typing into a working or
    idle agent is a prompt, not an answer (that is ``/send``).

    ``dialog_id`` (optional, from ``GET /dialog``) pins the answer to the
    dialog it was meant for: when the dialog on screen now has another id —
    the prompt was answered meanwhile and the NEXT one is up — nothing is
    typed and the answer is 409 ``{"error": PROMPT_CHANGED_TEXT,
    "dialog_changed": true}``. One answer per dialog: a settling answer
    (a digit, Enter, Escape, y/n) to a ``dialog_id`` that got one less than
    a few seconds ago is 409 ``{"error": "that prompt was just answered",
    "dialog_answered": true}`` (a double click, or a person and an
    orchestrator answering the same prompt). ``by`` (``"agent"`` default, or
    ``"user"``): an agent's answer does not count as human presence, a
    person's click in the UI does (it is stamped like ``/send``).
    → ``{"ok": true, "activity_before"}``; 404 unknown, 400 bad body, 409 not
    waiting / over budget / dialog changed / just answered / driven by
    another person (``{"take": true}`` takes the keyboard first), 502 when
    tmux refused the keys. A ``dialog_id`` of a prose question (``q:…``, from
    ``/dialog``'s ``kind: "question"``) is 409 ``{"error": "not a dialog",
    "no_dialog": true}`` — answer it with ``/send``.
    """
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    moving = _moving_refusal(title)
    if moving is not None:
        return moving
    text, keys, perr = _agent_io.parse_answer(payload)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    dialog_id, by, perr = _agent_io.parse_answer_meta(payload)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    seq, perr = _agent_io.parse_answer_seq(payload)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    pasted = None
    if text:
        # A path typed into an answer (core.paste_paths): as for /send.
        try:
            text, pasted = await _paste_here(request, inst, text)
        except _paste_paths.Failed as perr:
            return JSONResponse(_paste_paths.failed_body(perr), status_code=perr.status)
    if dialog_id is not None and dialog_id.startswith("q:"):
        # A question asked in prose (GET /dialog's ``kind: "question"``):
        # nothing on screen to press — the answer is a prompt, via /send.
        return JSONResponse(
            {"error": "not a dialog", "no_dialog": True}, status_code=409
        )
    if by == "user" and dialog_id is None and _agent_io.settles(keys):
        # A person's answer that settles a prompt must say WHICH prompt:
        # every client reads the dialog before it shows a button, so it has
        # the id. Without it a click could land in a prompt nobody read.
        return JSONResponse(
            {
                "error": "dialog_id is required: say which prompt this answers",
                "pin_required": True,
            },
            status_code=400,
        )
    busy = _driven_elsewhere(request, title, payload)
    if busy is not None:
        return busy
    if await asyncio.to_thread(_budget_locked, title):
        return JSONResponse(
            {
                "error": "session is over budget — raise the budget to send",
                "budget_locked": True,
            },
            status_code=409,
        )
    body, status = await asyncio.to_thread(
        _answer_dialog, inst, title, text, keys, dialog_id, by, seq
    )
    if isinstance(body, dict) and status < 300:
        body = _paste_paths.flag(body, pasted)
    return JSONResponse(body, status_code=status)


#: title -> (hash of the probe's last screen, whether it shows a dialog):
#: one provider check per distinct screen, however many keys arrive.
_PANE_DIALOG_MEMO: Dict[str, tuple] = {}
_PANE_DIALOG_MEMO_MAX = 1024


def _pane_input_answers(inst, title: str) -> bool:
    """Whether a settling key reaching ``title``'s pane NOW answers a dialog,
    from what was known BEFORE the key (once it lands the dialog is gone):
    the session's last activity reading is ``clarify`` / ``limit``, or its
    probe's last screen (at most ``asking.SCREEN_MAX_AGE_S`` old) shows a
    dialog by the provider (a sub-agent's prompt while the row reads
    working). Cached reads only — no tmux, so the terminal socket's loop
    can ask on every frame. Never raises (unknown → False)."""
    try:
        rec = _agent_state._ACTIVITY_CACHE.get(title) or {}
        if rec.get("reported") in _agent_io.ANSWERABLE_ACTIVITIES:
            return True
        screen = _agent_state.last_screen(title, _asking.SCREEN_MAX_AGE_S)
        if not screen:
            return False
        key = hash(screen)
        hit = _PANE_DIALOG_MEMO.get(title)
        if hit is not None and hit[0] == key:
            return hit[1]
        up = bool(
            providers.resolve(getattr(inst, "Program", "") or "").dialog_on_screen(
                screen
            )
        )
        if len(_PANE_DIALOG_MEMO) >= _PANE_DIALOG_MEMO_MAX:
            _PANE_DIALOG_MEMO.clear()
        _PANE_DIALOG_MEMO[title] = (key, up)
        return up
    except Exception:  # noqa: BLE001 — unknown reads as "not a dialog"
        return False


#: title -> (hash of the probe's last screen, its parsed dialog or None).
_PANE_STEP_MEMO: Dict[str, tuple] = {}


def _pane_step(inst, title: str, data) -> Optional[dict]:
    """The dialog body when the keys in ``data`` answer one STEP of a question
    in steps and leave it up (``agent_io.step_goes_on``), judged on the
    probe's last screen, the one the key was pressed on; else None. Cached
    reads only, one parse per distinct screen. A screen read before an
    earlier step can make a last-tab pick look like a step: the card then
    stays until the row is read again (the answer's follow), never drops
    and comes back. Never raises."""
    try:
        screen = _agent_state.last_screen(title, _asking.SCREEN_MAX_AGE_S)
        if not screen:
            return None
        key = hash(screen)
        hit = _PANE_STEP_MEMO.get(title)
        if hit is not None and hit[0] == key:
            body = hit[1]
        else:
            body = _agent_io._parse_dialog(getattr(inst, "Program", "") or "", screen)
            if len(_PANE_STEP_MEMO) >= _PANE_DIALOG_MEMO_MAX:
                _PANE_STEP_MEMO.clear()
            _PANE_STEP_MEMO[title] = (key, body)
        if _agent_io.step_goes_on(body, _agent_io.pane_keys(data)):
            return body
        return None
    except Exception:  # noqa: BLE001 — unknown reads as "it ended"
        return None


#: The beat between the hand-edit line and its Enter: an agent TUI reads a
#: text+Enter burst as a paste and makes the Enter a newline (_send_to_agent).
_HAND_EDIT_ENTER_GAP_S = 0.15


async def _enter_with_hand_edits(inst, title: str, write, enter) -> None:
    """Enter pressed in ``title``'s terminal while hand edits wait to be told
    (core.hand_edits): when the agent is idle at its input, the one line is
    typed after what the person typed, then the Enter — so the agent reads it
    with this prompt, whatever the CLI. Otherwise (working, a dialog, a menu
    whose Enter picks an option, unknown) the Enter goes alone and the notes
    wait for the next prompt. Never loses the Enter."""
    line = ""
    try:
        activity = await asyncio.to_thread(_agent_activity_cached, inst, title)
        if activity == "idle":
            line, _rows = _hand_edits.ride_enter(title)
    except Exception:  # noqa: BLE001 — the Enter still goes
        line = ""
    try:
        if line:
            write(line.encode("utf-8") if isinstance(enter, bytes) else line)
            await asyncio.sleep(_HAND_EDIT_ENTER_GAP_S)
    finally:
        write(enter)


def _note_pane_input(inst, title: str, data) -> None:
    """Input typed straight into ``title``'s pane (its terminal socket, a
    ``/send``) that settles a dialog — Enter, a digit, y/n, Escape; never
    the wheel, a click, focus or arrow navigation
    (``agent_io.settling_input``) — while one is up answered it as surely
    as ``/answer`` does: stamp ``voice_actions.answered_at``, so the voice
    router never counts a phrase begun before it for the NEXT dialog (a
    same-id re-ask slipping between polls). Terminal replies to tmux's
    probes never stamp. Never raises."""
    try:
        if is_terminal_reply(data) or not _agent_io.settling_input(data):
            return
        _note_dialog_input(title)
        if _agent_io.is_stop_input(data):
            # Escape / Ctrl+C on a working agent: its turn, if it ends now,
            # was stopped by the person (core.agent_io "Honest end states").
            _agent_io.note_stop_key(title, data, _agent_activity_cached(inst, title))
        if _pane_input_answers(inst, title):
            _voice_actions.note_answered(title)
            _agent_io.note_ask_answered(title)
            # One step of a question in steps (a pick on a tab with another
            # after it) leaves the question up: session.step_answered.
            step = _pane_step(inst, title, data)
            _announce_answered(title, None, None, "pane", step=step)
    except Exception:  # noqa: BLE001 — a stamp must never cost a keystroke
        pass


def _answer_dialog(inst, title: str, text: str, keys, dialog_id, by: str, seq=None):
    """``/answer``'s check-and-type → ``(body, status)``. Blocking.

    ``seq`` (optional, the ask's number from ``/dialog`` or the row): the
    prompt on screen must be that very ask, not an identical one asked
    after it — else 409 ``dialog_changed`` and nothing is typed.

    Holds the session's answer lock from the activity probe through the
    keys, so two answers to one prompt can't both pass the dialog check
    before either has typed. A settling answer pinned to a ``dialog_id`` is
    remembered: the same id answered again within
    ``_agent_io.ANSWERED_HOLD_S`` is 409 ``dialog_answered`` — the CLI may
    not have redrawn yet, so the old dialog still being on screen proves
    nothing."""
    with _agent_io.answer_lock(title):
        try:
            activity = _agent_activity(inst, title)
        except Exception:  # noqa: BLE001 — unknown reads as "don't type blind"
            activity = "unknown"
        name = tmux.to_mindflock_tmux_name(title)
        program = getattr(inst, "Program", "") or ""

        def read_screen():
            live = _live_session_name(name)
            if live is None:
                return None, "no live session"
            return _agent_io.current_dialog(live, program)

        body = derr = None
        read = False
        if activity not in _agent_io.ANSWERABLE_ACTIVITIES:
            # Screen evidence beats the reading: a dialog the provider PARSES
            # on the visible screen is a prompt to answer, whatever the
            # activity says (a background sub-agent's tool events rewrite
            # the hook marker while its permission prompt is still up — a
            # click on a visible dialog was refused as "not waiting on a
            # prompt (activity: working)"). A paused/offline session is
            # never typed into.
            if activity != "offline":
                body, derr = read_screen()
                read = True
            if derr is not None or not (body or {}).get("parsed"):
                return {
                    "error": "session is not waiting on a prompt (activity: %s)"
                    % activity
                }, 409
            activity = "clarify"
        settles = dialog_id is not None and _agent_io.settles(keys)
        if dialog_id is not None:
            # The dialog the click was meant for must still be the one on
            # screen: a click on a strip a poll behind would otherwise answer
            # the NEXT prompt with a key chosen for the previous one. A screen
            # that can't be read can't be vouched for either.
            if not read:
                body, derr = read_screen()
            if derr is not None or body is None or body.get("id") != dialog_id:
                if derr is None and body is not None:
                    _agent_io.note_dialog_seen(title, body.get("id"))
                return {
                    "error": _agent_io.PROMPT_CHANGED_TEXT,
                    "dialog_changed": True,
                }, 409
            if seq is not None and _agent_io.ask_seq(title, body) != seq:
                # The same-looking prompt, asked again since the card was
                # drawn: the click was for the one before it.
                return {
                    "error": _agent_io.ASKED_AGAIN_TEXT,
                    "dialog_changed": True,
                    "asked_again": True,
                }, 409
            # Words typed into the field a key just opened (a select's "Type
            # something", then the text + Enter, both pinned to the step)
            # continue that answer: only a second answer WITHOUT words is a
            # double click.
            if settles and not text and _agent_io.answered_recently(title, dialog_id):
                return {
                    "error": "that prompt was just answered",
                    "dialog_answered": True,
                }, 409
        if by == "user":
            # A person clicked the dialog's button: presence, exactly like /send.
            _note_human_input(title)
        if not _agent_io.send_answer(name, text, keys):
            return {"error": _SEND_FAILED}, 502
        if settles:
            _agent_io.note_answered(title, dialog_id)
            # The push's Yes/No buttons were for THIS dialog: spent with it.
            _voice_actions.forget(title, dialog_id)
        elif dialog_id is None and _agent_io.settles(keys):
            # An unpinned settling answer (an agent's, without an id)
            # answered the dialog too: the voice router never counts a
            # phrase begun before it for the next one.
            _voice_actions.note_answered(title)
            _agent_io.note_ask_answered(title)
        if settles and _agent_io.step_goes_on(body, keys, text):
            # One step of a question in steps: the question is still up.
            _announce_answered(title, dialog_id, seq, by, step=body)
        elif settles or (dialog_id is None and _agent_io.settles(keys)):
            _announce_answered(title, dialog_id, seq, by)
        return {"ok": True, "activity_before": activity}, 200


#: After an answer the row is read again at these delays (seconds from the
#: answer), until it no longer shows the prompt that was answered: the CLI
#: takes a moment to redraw, and the tick would otherwise say "asking" for
#: up to its own interval.
_ANSWER_FOLLOW_DELAYS = (0.15, 0.5, 1.2)
#: None = on except under pytest (like the reply watch).
_ANSWER_FOLLOW_ENABLED: Optional[bool] = None


def _announce_answered(title: str, dialog_id, seq, by: str, step=None) -> None:
    """A prompt was answered: say so on the bus at once (``session.answered``
    — every window drops the card, the row's state and the count without
    waiting for a poll), then follow the row until the screen agrees.

    ``step`` (the dialog body) when the answer was one step of a question in
    steps that is still up (``agent_io.step_goes_on``): that is
    ``session.step_answered`` instead, so no window takes the card off; a
    client that doesn't know the event keeps the card, which is right.
    Never raises."""
    _note_dialog_input(title)
    if step is None:
        # The answer path marks the card answered itself: the list leaves
        # the ask out from now on, while the row still shows it.
        _agent_io.mark_ask_answered(title, dialog_id, seq)
    try:
        data = {"dialog_id": dialog_id, "seq": seq, "by": by}
        if step is not None:
            steps = step.get("steps") or []
            data["step"] = step.get("step") if isinstance(step.get("step"), int) else 0
            data["of"] = len(steps)
            data["goes_on"] = True
        _events.BUS.emit(
            "session.step_answered" if step is not None else "session.answered",
            session=title,
            data=data,
        )
    except Exception:  # noqa: BLE001 — an event never costs an answer
        pass
    try:
        on = _ANSWER_FOLLOW_ENABLED
        if on is None:
            on = not _restart._under_pytest()
        if on and step is None:
            # The list now, not after its 0.5 s debounce.
            threading.Thread(
                target=_decisions_now, name="answer-decisions", daemon=True
            ).start()
        if on:
            threading.Thread(
                target=_follow_answer,
                args=(title, dialog_id, seq),
                name="answer-follow",
                daemon=True,
            ).start()
    except Exception:  # noqa: BLE001
        pass


def _decisions_now() -> None:
    """Rebuild the Needs you list and say so (``decisions.changed``) right
    after an answer. Never raises."""
    try:
        from backend.web.core import decisions as _d

        _d.recheck()
    except Exception:  # noqa: BLE001
        pass


def _follow_answer(title: str, dialog_id, seq, sleep=time.sleep) -> int:
    """Re-read ``title``'s row after an answer (:data:`_ANSWER_FOLLOW_DELAYS`)
    and publish it, so ``session.activity_changed`` and the row follow the
    answer within a moment. Stops at the first read that no longer shows the
    answered prompt (another activity, another dialog, or the same prompt
    asked again under the next ``seq``). Returns the reads made."""
    reads = 0
    waited = 0.0
    for at in _ANSWER_FOLLOW_DELAYS:
        try:
            sleep(max(0.0, at - waited))
            waited = at
            reads += 1
            row = _republish_dialog(title)
            if not isinstance(row, dict) or row.get("activity") != "clarify":
                break
            asking = row.get("asking") or {}
            if dialog_id is not None and asking.get("dialog_id") not in (
                None,
                dialog_id,
            ):
                break
            if seq is not None and asking.get("seq") not in (None, seq):
                break
        except Exception:  # noqa: BLE001 — a freshness nicety must never raise
            break
    return reads


@app.get("/api/instances/{title}/dialog")
async def instance_dialog(title: str, quiet: Optional[str] = None):
    """The dialog the session's agent is blocked on, as data — for the UI's
    in-place answer buttons (rail strip, bell, Thread tab).

    → ``{"id", "kind": "dialog", "parsed", "question", "command",
    "options": [{"key", "label", "kind"}]}``. The session's provider parses
    its visible screen
    (``parse_dialog``; Claude Code and Codex so far): ``kind`` is ``yes`` /
    ``always`` / ``no`` / ``other``, ``key`` the digit that picks the option
    (post it to ``/answer`` with this ``id`` as ``dialog_id``). Unparsed →
    ``parsed: false``, the best-effort question line and no options. ``id``
    hashes the dialog's screen region (cursor-free), so it holds while the
    same dialog is up.

    Served while the agent's live (uncached) activity is ``clarify`` — or,
    whatever the reading, while its provider PARSES a dialog on the visible
    screen (screen evidence beats the activity layer: a background
    sub-agent's prompt can read ``working`` or ``idle`` for a poll or two).
    ``limit`` / ``offline``, or another reading with no parsed dialog on
    screen, is 409 ``session is not waiting on a prompt (activity: X)``. 404
    unknown; 409 ``no live session``; 500 when the capture fails. ``source``
    (only when set): who raised it, e.g. ``"general-purpose agent"`` for a
    Claude background sub-agent's prompt.

    ``?quiet=1`` (the UI's answer strips): "not waiting on a prompt" is
    **204** with no body instead of the 409 — an expected answer for a strip
    whose row reading is a poll behind, which a browser would otherwise log
    as a failed request every time.

    A question asked in PROSE (activity idle, the row's ``asking.kind`` is
    ``"question"`` — core.asking) is 200 ``{"id": "q:<ts>", "kind":
    "question", "parsed": false, "question", "options": [], "ts"}``, so one
    fetch covers both; it is answered with ``/send`` (``/answer`` on a
    ``q:`` id is 409 ``no_dialog``).
    """
    inst, err = _inst_or_404(title)
    if err is not None:
        return err

    def not_waiting(activity: str):
        if activity == "idle":
            got = _asking.current(title, inst, "idle")
            if got and got.get("kind") == "question":
                return JSONResponse(
                    {
                        "id": _asking.question_id(got["ts"]),
                        "kind": "question",
                        "parsed": False,
                        "question": got.get("text"),
                        "options": [],
                        "ts": got["ts"],
                    }
                )
        if quiet in ("1", "true"):
            return Response(status_code=204)
        return JSONResponse(
            {"error": "session is not waiting on a prompt (activity: %s)" % activity},
            status_code=409,
        )

    try:
        activity = await asyncio.to_thread(_agent_activity, inst, title)
    except Exception:  # noqa: BLE001 — unknown reads as "nothing to show"
        activity = "unknown"
    if activity in ("limit", "offline"):
        return not_waiting(activity)
    name = await asyncio.to_thread(
        _live_session_name, tmux.to_mindflock_tmux_name(title)
    )
    if name is None:
        if activity != "clarify":
            return not_waiting(activity)
        return JSONResponse({"error": "no live session"}, status_code=409)
    body, derr = await asyncio.to_thread(
        _agent_io.current_dialog, name, getattr(inst, "Program", "") or ""
    )
    if activity != "clarify" and (derr is not None or not body.get("parsed")):
        return not_waiting(activity)
    if derr is not None:
        return JSONResponse({"error": derr}, status_code=500)
    _agent_io.note_dialog_seen(title, body.get("id"))
    # A parser may name its own kind (``select`` for Claude's question prompt);
    # ``dialog`` is the default for a permission / choice prompt. ``seq``
    # numbers the ask (agent_io.ask_seq): post it back with the answer.
    out = {"kind": "dialog", **body}
    seq = _agent_io.ask_seq(title, out)
    if seq is not None:
        out["seq"] = seq
    out["answer"] = _dialog_answer(inst, out)
    return JSONResponse(out)


def _dialog_answer(inst, dialog: dict) -> dict:
    """The one answer block's model of ``dialog`` (core.answer_block): its
    grants matched to the session's own folder, its place the repo's name."""
    from backend.web.core import answer_block as _ab

    try:
        folder = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001 — no folder: the words stay as the prompt's
        folder = ""
    repo = ""
    try:
        repo = os.path.basename(str(getattr(inst, "Path", "") or "").rstrip("/"))
    except Exception:  # noqa: BLE001
        repo = ""
    return _ab.model(dialog, folder=folder, where=repo)


@app.get("/api/instances/{title}/pending-change")
async def instance_pending_change(title: str):
    """The edit the session's agent asks to make now, read from its own
    transcript (core.transcript_blocks → core.answer_block.pending_change):
    ``{path, created, hunks: [{old_start, old_lines, new_start, new_lines,
    lines}], more_lines}`` — the whole change, for the answer block's diff.
    204 when there is none (no transcript, or the newest edit has its result
    already); 404 unknown session."""
    from backend.web.core import answer_block as _ab
    from backend.web.core import transcript_blocks as _tb

    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    program = getattr(inst, "Program", "") or ""
    kind = _tb.provider_kind(program)
    wt = inst.GetWorktreePath() or ""
    path = _tb.session_transcript(program, wt, tmux.to_mindflock_tmux_name(title))
    if not kind or not path:
        return Response(status_code=204)

    def read() -> Optional[dict]:
        size = os.path.getsize(path)
        tail = 512 * 1024
        got = _tb.read_blocks(path, kind, max(0, size - tail), tail + 1024)
        return _ab.pending_change(got.get("blocks") or [])

    try:
        change = await asyncio.to_thread(read)
    except OSError:
        return Response(status_code=204)
    if not change:
        return Response(status_code=204)
    return JSONResponse(change)


@app.post("/api/instances/{title}/asking/dismiss")
async def instance_asking_dismiss(title: str, payload: Optional[dict] = None):
    """Dismiss the question ``title``'s newest reply asks (core.asking): the
    row's ``asking`` stops carrying it and no push repeats it; a NEWER reply
    that asks shows again. ``{}`` → 200 ``{"ok": true, "dismissed": bool}``
    (``dismissed`` false when nothing was asking); 404 unknown session. A
    dialog (``kind: "dialog"``) is not dismissed — it blocks the agent until
    it is answered."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    dismissed = await asyncio.to_thread(_asking.dismiss, title)
    with _PROBE_CACHE_LOCK:  # the next row read sees it, not a 2.5s-old memo
        _PROBE_CACHE.pop(("asking", title), None)
    return JSONResponse({"ok": True, "dismissed": dismissed})


@app.post("/api/instances/{title}/fence")
async def instance_fence(title: str, payload: Optional[dict] = None) -> JSONResponse:
    """Fence one session: ``{"only": [glob], "keep_out": [glob], "reason",
    "by", "clear"}``. A per-session fence (core.worker_order_driver) — "only
    here" and/or "keep out" for this session alone, enforced by the guard
    hook on every edit; never the folder's zones, so an orchestrator fencing
    an in-place worker does not fence itself. Replaces the session's fence;
    ``clear: true`` removes it. A held worker gets it in front of its task;
    a running one is told. → ``{ok, fence, applied, held, told?,
    shared_folder?, problems?, note?}``; 404 unknown session, 400 bad paths."""
    peer_err = _peer_guard.title_refusal(title, "fences")
    if peer_err is not None:
        return peer_err
    code, body = await asyncio.to_thread(
        _worker_order_driver.set_fence, title, payload or {}
    )
    return JSONResponse(body, status_code=code)


@app.get("/api/instances/{title}/order")
async def instance_order_get(title: str) -> JSONResponse:
    """The order ``title``'s workers run in (``{"order": view | null}``) —
    the Thread's diagram: ``{mode, max_parallel, cap, steps: [{n, workers:
    [{title, state, word, detail, after, why, fence, planned, …}]}]}``."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    view = await asyncio.to_thread(_worker_order_driver.order_view, title)
    return JSONResponse({"order": view})


@app.post("/api/instances/{title}/order")
async def instance_order_set(
    title: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Set how ``title``'s workers run: ``{"mode": "parallel"|"serial",
    "max_parallel": 0..16 (0 = no limit), "steps": [[titles], …], "after":
    {worker: [titles]}, "start_now": [titles]}`` — any subset. A cycle, an
    unknown worker or a started one in ``after`` refuses the whole change
    (400 with ``problems``). → ``{ok, order}``."""
    peer_err = _peer_guard.title_refusal(title, "worker order")
    if peer_err is not None:
        return peer_err
    code, body = await asyncio.to_thread(
        _worker_order_driver.set_order, title, payload or {}
    )
    return JSONResponse(body, status_code=code)


def _guest_thread(body: dict, guest: dict) -> dict:
    """A family thread as a guest link may see it: the members on the link,
    and what passed between those. A shared sub-session's PARENT is often not
    on the link — its status, branch, last report and the messages the two
    exchanged are the owner's."""
    ok = set(_guests.reach(guest))
    out = dict(body)
    if out.get("parent") not in ok:
        out["parent"] = None
    out["members"] = [m for m in body.get("members") or [] if m.get("title") in ok]
    out["items"] = [
        it
        for it in body.get("items") or []
        if all(not who or who in ok for who in (it.get("from"), it.get("to")))
    ]
    return out


@app.get("/api/instances/{title}/thread")
async def instance_thread(
    title: str,
    limit: Optional[str] = None,
    before: Optional[str] = None,
    request: Request = None,  # type: ignore[assignment]
) -> JSONResponse:
    """The session's family thread — read-only, never marks mail read.

    → ``{"title", "parent", "members": [{"title", "role": self|parent|child,
    "status", "activity", "activity_since", "branch", "diff_stat",
    "created_at", "last_report", "base_sha"}], "items": [{"type":
    spawn|message|result, "id", "ts", "from", "to", "text", "status",
    "state", "base_sha"}], "more"}``. Members: the session, its live parent,
    its live children. Items, oldest first: a spawn record per parent→child
    edge (``ts`` = the child's creation, ``text`` = the start of its seed
    prompt when known, ``base_sha`` = the commit its worktree was cut from)
    and every message between two members, both directions, consumed or
    not. ``limit`` (default 50, max 200) keeps the newest; ``before`` (an
    item id) pages back, ``more`` says older items exist.

    404 unknown session; 400 bad ``limit`` or an unknown ``before`` id.
    """
    if ENGINE.instances.get(title) is None:
        return JSONResponse(
            {"error": "instance not found: %s" % title}, status_code=404
        )
    n, perr = _thread.parse_limit(limit)
    if perr:
        return JSONResponse({"error": perr}, status_code=400)
    body, terr = await asyncio.to_thread(_thread.thread, title, n, before or None)
    if terr is not None:
        status = 404 if terr.startswith("instance not found") else 400
        return JSONResponse({"error": terr}, status_code=status)
    guest = _guests.scope_guest(request)
    if guest is not None:
        body = _guest_thread(body, guest)
    return JSONResponse(body)


# --------------------------------------------------------------------------- #
# Playbooks: named orchestration prompts the UI pastes (backend.mcp.playbooks)
# --------------------------------------------------------------------------- #
#: Why a playbook can't be pasted into a session right now.
_PB_NO_TOOLS = "This CLI doesn't get the MindFlock tools"
_PB_NOT_ATTACHED = "Restart this agent to give it the MindFlock tools"
_PB_IN_DIALOG = "Answer its prompt first — pasting now would answer the dialog"
#: Activities in which pasted text would land in a dialog, not the input box.
_PB_DIALOG_ACTIVITIES = ("clarify", "limit")


def _mcp_unattachable(program: str) -> Optional[str]:
    """Why ``program``'s agent gets no MindFlock tools (the feature is off, or
    its CLI has no auto-attach), or None when new launches attach it."""
    caps = _agent_mcp_caps()
    try:
        name = providers.resolve(program or "").name
    except Exception:  # noqa: BLE001 — an unresolvable CLI can't attach
        name = ""
    if not caps.get("enabled") or name not in (caps.get("providers") or ()):
        return _PB_NO_TOOLS
    return None


def _playbook_ctx(inst, title: str) -> dict:
    """``playbooks.render``'s context for ``title``: its provider (tool
    spelling), branch (what ``wrapup`` merges into) and live children with
    whether each has reported."""
    try:
        provider = providers.resolve(getattr(inst, "Program", "") or "").name
    except Exception:  # noqa: BLE001
        provider = ""
    with ENGINE.lock:
        instances = dict(ENGINE.instances)
    children = [
        {
            "title": c,
            "reported": _thread.last_report(instances, c) is not None,
        }
        for c in _lineage.children_of(instances, title)
    ]
    return {
        "provider": provider,
        "branch": getattr(inst, "Branch", "") or "",
        "children": children,
    }


def _playbook_blocked(inst, title: str, *, live: bool = False) -> Optional[str]:
    """Why a playbook can't be pasted into ``title``'s agent now, or None.

    The CLI gets no MindFlock tools, this launch of it didn't
    (``mcp_attached`` false), or it is on a prompt / the usage-limit menu
    (pasted text would answer the dialog). ``live``: probe the activity
    uncached (the render route, right before a paste) rather than the
    memoized read the menu uses. Blocking."""
    reason = _mcp_unattachable(getattr(inst, "Program", "") or "")
    if reason is None:
        attached = providers.mcp_attach.launch_attached(
            tmux.to_mindflock_tmux_name(title)
        )
        if attached is False:
            reason = _PB_NOT_ATTACHED
    if reason is None:
        probe = _agent_activity if live else _agent_activity_cached
        try:
            activity = probe(inst, title)
        except Exception:  # noqa: BLE001 — unknown never blocks the menu
            activity = ""
        if activity in _PB_DIALOG_ACTIVITIES:
            reason = _PB_IN_DIALOG
    if reason is None and live:
        # Right before a paste: the screen outranks the reading.
        name = _live_session_name(tmux.to_mindflock_tmux_name(title))
        if name is not None and _dialog_on_screen(inst, name):
            reason = _PB_IN_DIALOG
    return reason


def _playbook_menu(inst, title: str) -> list:
    """The playbook list for ``title``'s menu: ``has_children`` ones omitted
    without live children, each with ``available`` / ``disabled_reason``.
    Blocking (the activity probe is the memoized one)."""
    reason = _playbook_blocked(inst, title)
    with ENGINE.lock:
        instances = dict(ENGINE.instances)
    has_children = bool(_lineage.children_of(instances, title))
    out = []
    for pb in _playbooks.registry(title):
        if not _playbooks.visible(pb["id"], has_children):
            continue
        pb["available"] = reason is None
        pb["disabled_reason"] = reason
        out.append(pb)
    return out


@app.get("/api/playbooks")
async def list_playbooks(title: Optional[str] = None) -> JSONResponse:
    """The named orchestration prompts → ``{"playbooks": [{id, label, desc,
    letter, args: [{name, label, kind, required}], when, available,
    disabled_reason}]}``, in menu order.

    With ``title``: the menu for that session. A ``when: has_children``
    playbook is left out entirely while it has no live children; every item
    is ``available: false`` with the reason when the session's CLI doesn't
    get the MindFlock tools, when this launch of it didn't
    (``mcp_attached`` false — a restart fixes it), or while it is in
    ``clarify`` / ``limit`` (pasted text would answer the dialog). 404 for an
    unknown title. Without ``title``: the whole registry, all available (the
    New Session dialog's list)."""
    if title is None or title == "":
        items = []
        for pb in _playbooks.registry():
            pb["available"] = True
            pb["disabled_reason"] = None
            items.append(pb)
        return JSONResponse({"playbooks": items})
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    items = await asyncio.to_thread(_playbook_menu, inst, title)
    return JSONResponse({"playbooks": items})


@app.post("/api/playbooks/{playbook_id}/render")
async def render_playbook(playbook_id: str, payload: dict = None) -> JSONResponse:
    """One playbook as prompt text for ``title``'s agent → ``{"text"}``.

    Body ``{"title", "args": {}}``. The text is ONE paragraph that names the
    session's own spelling of the MindFlock tools; a text argument left
    empty ends it on its lead-in ("The task: ") so the user types straight
    on. The UI pastes it with ``/send {"submit": false}`` — nothing runs
    until the user presses Enter. A ``session`` argument must name a live
    session (``ask``: any other session; ``wrapup``'s ``only``: one of
    ``title``'s live children) — matched exactly, however long or oddly
    spaced the title.

    409 ``{"error", "disabled_reason"}`` when the paste can't go in now —
    the menu's reasons, with the activity probed LIVE: the agent is on a
    prompt or the usage-limit menu (the pasted text would answer it), this
    launch of it has no MindFlock tools (``mcp_attached`` false), or its CLI
    gets none. 400 unknown playbook / bad args (a text argument that would
    push the paste past 600 characters included), 404 unknown title.
    """
    payload = payload if isinstance(payload, dict) else {}
    if _playbooks.get(playbook_id) is None:
        return JSONResponse(
            {"error": "unknown playbook: %s" % playbook_id}, status_code=400
        )
    title = payload.get("title")
    if not isinstance(title, str) or not title:
        return JSONResponse({"error": "title is required"}, status_code=400)
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    try:
        args = _playbooks.validate_args(playbook_id, payload.get("args"))
    except _playbooks.PlaybookError as perr:
        return JSONResponse({"error": str(perr)}, status_code=400)
    ask = args.get("session") if playbook_id == "ask" else ""
    if ask and (ask == title or ask not in ENGINE.instances):
        return JSONResponse(
            {"error": "session must name another live session: %s" % ask},
            status_code=400,
        )
    only = args.get("only") if playbook_id == "wrapup" else ""
    if only and only not in _lineage.children_of(ENGINE.instances, title):
        return JSONResponse(
            {"error": "only must name one of %s's workers: %s" % (title, only)},
            status_code=400,
        )
    blocked = await asyncio.to_thread(_playbook_blocked, inst, title, live=True)
    if blocked is not None:
        return JSONResponse(
            {"error": blocked, "disabled_reason": blocked}, status_code=409
        )
    ctx = await asyncio.to_thread(_playbook_ctx, inst, title)
    try:
        text = _playbooks.render(playbook_id, args, ctx)
    except _playbooks.PlaybookError as perr:
        return JSONResponse({"error": str(perr)}, status_code=400)
    return JSONResponse({"text": text})


@app.get("/api/instances/{title}/find")
def pane_find_mode(title: str, pane: str = "agent") -> JSONResponse:
    """How Ctrl+F searches this pane: ``{"mode": "tmux" | "scroll" |
    "overlay"}`` — whichever scrollback its mouse wheel actually moves (see
    pane_find.find_mode). ``overlay`` also when there's no live session."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    name = _live_session_name(_find_base(title, pane))
    mode = (_pane_find.find_mode(name) if name else None) or "overlay"
    return JSONResponse({"mode": mode})


def _find_base(title: str, pane: Optional[str]) -> str:
    return (
        _shell_tmux_name(title)
        if pane == "shell"
        else tmux.to_mindflock_tmux_name(title)
    )


@app.post("/api/instances/{title}/find")
async def pane_find_step(title: str, payload: dict) -> JSONResponse:
    """One in-place find step in the live agent/shell pane, run the way the
    pane scrolls (tmux copy-mode search, or indexing the app's own scrollback
    and jumping to hits): ``op`` is ``prepare`` (build the index now — the
    bar just opened; a no-op in tmux mode), ``search`` (fresh query, lands on
    the newest hit), ``older`` / ``newer``, ``close`` (back to live) or
    ``cancel`` (stop a running step). Returns the engine's result plus
    ``mode``."""
    if ENGINE.instances.get(title) is None:
        return JSONResponse({"error": "instance not found"}, status_code=404)
    op = str(payload.get("op") or "search")
    if op not in ("prepare", "search", "older", "newer", "close", "cancel"):
        return JSONResponse({"error": "bad op"}, status_code=400)
    query = _find_query.Query.from_payload(payload)
    name = _live_session_name(_find_base(title, payload.get("pane")))
    if name is None:
        return JSONResponse({"error": "no live session"}, status_code=404)
    if op == "cancel":
        # Never queued behind the walk it cancels.
        return JSONResponse(_pane_scroll_find.find(name, "", "cancel"))
    mode = await asyncio.to_thread(_pane_find.find_mode, name)
    # Off the loop: a tmux step is several round trips; a scroll walk can
    # take seconds.
    if mode == "scroll":
        res = await asyncio.to_thread(_pane_scroll_find.find, name, query, op)
    elif op == "prepare":
        res = {"status": "ready", "mode": "tmux"}  # tmux search needs no index
    else:
        res = await asyncio.to_thread(_pane_find.find, name, query, op)
        if res is not None:
            res = {**res, "mode": "tmux"}
    if res is None:
        return JSONResponse({"error": "tmux unreachable"}, status_code=500)
    return JSONResponse(res)


def ensure_terminal_session(inst, title: str):
    """What opening a session's terminal does first (blocking — call it in a
    thread): wake a SLEEPING agent, then make sure its tmux session exists,
    relaunching a dead agent. → ``(tmux name, None)`` or ``(None, error)``
    (:data:`PAUSED_REFUSED` for a paused one). Shared with the peer-link
    terminal bridge (backend.peer.sessions_bridge), which attaches to the
    same tmux session for a peer."""
    # A person opened it (so a boot-sleeper wakes), but through the launch
    # gate like an automatic start: a grid of sleepers restoring at once must
    # not start every agent at once. A wait answers WAITING_FOR_MEMORY.
    _woke, err = _sleep.ensure_awake(
        inst, title, "terminal opened", auto=True, person=True
    )
    if err is not None:
        return None, err
    return _ensure_agent_session(inst, title)


@app.websocket("/api/instances/{title}/terminal")
async def terminal_ws(ws: WebSocket, title: str) -> None:
    """Live agent terminal: attach a per-connection PTY to the session's tmux
    agent pane, rebooting the agent session first if it died. Streams tmux
    output to the browser and browser keystrokes/resizes back into the pane."""
    await ws.accept()
    inst = ENGINE.instances.get(title)
    if inst is None:
        await ws.close(code=4404)
        return

    # Ensure the agent session exists, rebooting it if it died. It always
    # restarts; _ensure_agent_session decides whether to resume the prior
    # conversation (unnatural kill) or start fresh (clean Ctrl+C quit).
    # Off the event loop: this shells out to tmux (and, for a dead session,
    # relaunches the agent CLI). Run inline it serialized every pane's attach
    # and stalled polling/other sockets — on a multi-pane restore with dead
    # sessions that turned N reboots into one long blocking chain. In a thread
    # they proceed concurrently and the loop keeps serving. A SLEEPING agent
    # wakes here (core.sleep): opening its terminal is the wake. A PAUSED one
    # does not: both helpers refuse to relaunch it (PAUSED_REFUSED), and the
    # socket closes with 4423 so the pane shows its Paused placeholder and
    # does not reconnect. (Its agent still alive somehow → just attached.)
    # A session HELD OFFLINE after a crash (core.held) closes with 4424 the
    # same way: the pane shows its Start placeholder and never retries.
    # An ordered worker still WAITING ITS TURN closes with 4410 ("waiting its
    # turn"), which the pane reads as waiting rather than gone.
    # An answer-only phone watches: no wake, no relaunch, no keyboard, a
    # read-only attach that never sizes the window (core.phone_gate.watch_only).
    watch = _phone_gate.watch_only(ws)
    if watch:
        name, err = await asyncio.to_thread(_phone_gate.watch_terminal_name, title)
    else:
        name, err = await asyncio.to_thread(ensure_terminal_session, inst, title)
    if err is not None:
        paused = err == PAUSED_REFUSED
        held = err == HELD_REFUSED
        # Its wake waits in the launch gate (a sleeper opened while memory is
        # short, or right behind other starts): not final — the pane checks
        # again like a worker waiting its turn, and says "Waiting for memory".
        memory = err == _launch_gate.WAITING_FOR_MEMORY
        # Moving between devices (core.input_hold): not final either — the
        # pane checks again, and attaches once the move is over.
        moving = err == MOVING_REFUSED
        # Couldn't start, and retrying by itself (core.start_guard): not
        # final either — the pane checks again and attaches once it is up.
        retrying = err == START_RETRY_REFUSED
        waiting = err == WAITING_TURN_REFUSED or memory or moving or retrying
        frame = {"type": "error", "message": err}
        if memory:
            frame["waiting_for_memory"] = True
        if paused:
            frame["paused"] = True
        if held:
            frame["held"] = True
            frame.update(_held.row_fields(title))
        await ws.send_text(json.dumps(frame))
        if waiting:
            await ws.close(
                code=4410,
                reason=(
                    "waiting for memory"
                    if memory
                    else (
                        "being moved"
                        if moving
                        else "trying again" if retrying else "waiting its turn"
                    )
                ),
            )
        else:
            await ws.close(code=4423 if paused else 4424 if held else 4409)
        return
    # tmux mouse stays ON (wheel scroll / copy-mode). Browser selection is via
    # Shift+drag (xterm.js shouldForceSelection), copied by copy-on-select.
    # Each browser connection gets its own attach client (tmux multiplexes).
    # A guest link's is READ-ONLY and their keystrokes go into the pane by
    # send-keys (core.guest_terminal): on a writable client the tmux prefix
    # would hand them tmux itself — a new window with a plain shell, another
    # session, run-shell. The owner's own browsers keep the writable attach.
    guest = _guests.scope_guest(ws) is not None
    # A screen arriving stops a background Ctrl+F index of this pane (one
    # only starts with nobody attached): the sweep must never be watched.
    try:
        _pane_scroll_find.cancel_background(name)
    except Exception:  # noqa: BLE001 — an attach never fails on find
        pass
    proc = await _attach_pty(ws, name, guest or watch, watch=watch)
    if proc is None:
        return
    # Keystrokes reach the client on their own thread: a blocking PTY write
    # never holds the loop (core.terminal_ws).
    writer = _terminal_ws.PtyWriter(proc)
    typist = (
        _guest_terminal.Typist(name, _guest_terminal.send_keys).start()
        if guest
        else None
    )

    def into_pane(data: bytes) -> None:
        """Input for the pane: through the attach client (the owner, and
        every terminal's answers to tmux's probes), else send-keys. A key
        that settles a dialog stamps the session's last answer first. An
        Enter while hand edits wait to be told goes through
        :func:`_enter_with_hand_edits`."""
        _note_pane_input(inst, title, data)
        if typist is None and data in (b"\r", "\r") and _hand_edits.pending(title):
            asyncio.ensure_future(
                _enter_with_hand_edits(inst, title, writer.write, data)
            )
            return
        if typist is None or is_terminal_reply(data):
            writer.write(data)
        else:
            typist.type(data)

    loop = asyncio.get_event_loop()
    out_q: "asyncio.Queue[Optional[bytes | str]]" = asyncio.Queue()
    # PTY output -> out_q (None = EOF): the loop's add_reader on a POSIX fd,
    # a reader thread for a native-Windows Terminal (fd None).
    stop_reader = start_pty_reader(loop, proc, out_q)

    async def _pump_out() -> None:
        while True:
            data = await out_q.get()
            if data is None:
                break
            try:
                if isinstance(data, str):  # a control frame (core.ownership)
                    await ws.send_text(data)
                else:
                    await ws.send_bytes(data)
            except Exception:  # noqa: BLE001
                break
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass

    sender = asyncio.create_task(_pump_out())
    # Presence stamps get a short post-attach grace: attaching a tmux client
    # makes tmux probe the terminal's capabilities, and xterm.js auto-answers
    # (DA1/DSR/CPR replies) through the SAME data path as typing — so every
    # pane mount, wifi blip, or laptop wake would otherwise stamp "a human is
    # here" for every open pane with nobody at any keyboard, deferring
    # announcements it was supposed to speed up.
    attached_at = time.time()
    # One keyboard per session (core.ownership): this terminal is read-only
    # unless its person drives; the first to attach to a session nobody
    # drives takes it. Terminal replies to tmux's probes always pass.
    person, device = _ownership.caller(ws)

    def _tell(frame: dict) -> None:  # any thread
        try:
            loop.call_soon_threadsafe(out_q.put_nowait, json.dumps(frame))
        except RuntimeError:
            pass  # loop closing

    conn = None if watch else _ownership.attach(title, person, device, notify=_tell)
    out_q.put_nowait(
        json.dumps(
            {"type": "readonly", "message": _phone_gate.ANSWER_ONLY_REFUSAL}
            if watch
            else _ownership.mode(title, person)
        )
    )
    # Typed into an agent that memory pressure keeps from running: say so
    # over the pane instead of leaving a prompt that looks dead
    # (core.agent_cgroups.StallWatch).
    stall = _agent_cgroups.StallWatch(name, _tell)
    # Scrolled back in tmux (core.scroll_back): the pane is told, and typing
    # leaves the scroll-back before its keys land.
    scroll = _scroll_back.ScrollBack(name, _tell).start()

    async def deliver(data: bytes) -> None:
        if await scroll.before(data):
            into_pane(data)

    def note_presence(data=b"") -> None:
        if is_terminal_reply(data):
            return
        stall.note_input()
        if time.time() - attached_at > _ATTACH_PROBE_GRACE_S:
            _note_human_input(title, person, device)

    def driving(data) -> bool:
        if is_terminal_reply(data):
            return True
        moving = _moving_notice(title)
        if moving:
            # Moving between devices (core.input_hold): keystrokes are dropped,
            # and the person is told why.
            out_q.put_nowait(json.dumps({"type": "readonly", "message": moving}))
            return False
        if conn is None:
            return False  # watching only
        ok, notice = _ownership.may_type(conn)
        if not ok and notice:
            out_q.put_nowait(json.dumps({"type": "readonly", "message": notice}))
        return ok

    async def over_budget() -> bool:
        # Every input frame asks; with a budget set and the cost out of the
        # ~20 s token cache, the check prices the transcripts, so it runs in a
        # thread then and never stalls the event loop. Awaited in line, so the
        # keystrokes still land in order.
        if _budget_cost_stale(title):
            return await asyncio.to_thread(_budget_locked, title)
        return _budget_locked(title)

    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            b = msg.get("bytes")
            if b is not None:
                # A human is at this window (stamped even when the budget lock
                # drops the keystroke below — presence is about the person, not
                # about whether the bytes landed).
                note_presence(b)
                # Budget lock: drop keystrokes once the session is over its
                # ceiling (authoritative — the UI overlay is just the visible
                # half). Resize control frames (text/JSON) still pass below.
                if await over_budget() or not driving(b):
                    continue
                await deliver(b)
                continue
            t = msg.get("text")
            if t is not None:
                # Control frame (resize) or raw input typed as text.
                try:
                    j = json.loads(t)
                except (ValueError, TypeError):
                    note_presence(t)
                    if await over_budget() or not driving(t):
                        continue
                    await deliver(t.encode("utf-8"))
                    continue
                if isinstance(j, dict) and j.get("type") == "resize":
                    # NOT presence: resizes fire on layout changes with nobody
                    # at the keyboard. A watching phone never sizes the window.
                    if watch:
                        continue
                    try:
                        proc.setwinsize(*_terminal_ws.bounded_dims(j))
                    except Exception:  # noqa: BLE001
                        pass
                elif isinstance(j, dict) and j.get("type") == "live":
                    # The pane's Back to live: only the one who may type.
                    if not watch and driving(""):
                        await scroll.live()
                else:
                    # A keystroke that happens to parse as JSON ("1", "true",
                    # "{}"). Stamp before the budget gate, same as the other
                    # two input branches — presence is about the person.
                    note_presence(t)
                    if not await over_budget() and driving(t):
                        await deliver(t.encode("utf-8"))
    except WebSocketDisconnect:
        pass
    finally:
        # The tmux client FIRST: nothing below may raise or hang ahead of
        # it (a server was found holding 20 clients of one session whose
        # sockets had closed days before). Detach this client only
        # (terminate the attach process); the tmux session itself keeps
        # running so the agent isn't interrupted. Off the loop: ptyprocess's
        # terminate/close sleep (core.terminal_ws).
        try:
            stop_reader()
        except Exception:  # noqa: BLE001
            pass
        out_q.put_nowait(None)
        sender.cancel()
        _terminal_ws.reap(proc, writer)
        for step in (
            stall.close,
            scroll.close,
            (lambda: _ownership.detach(conn)) if conn is not None else None,
            typist.close if typist is not None else None,
        ):
            try:
                if step is not None:
                    step()
            except Exception:  # noqa: BLE001 — one failed step never skips the rest
                _terminal_ws._log.exception(
                    "terminal: a teardown step failed for %s", title
                )


# --------------------------------------------------------------------------- #
# Session event stream (roadmap B2): pushes the core.events bus over a
# websocket so the SPA and extensions can react instead of poll-diffing.
# Envelope: {"seq", "event", "session", "old", "new", "ts", "data"}.
# --------------------------------------------------------------------------- #
async def _events_ws_reader(ws: WebSocket) -> None:
    """Drain incoming frames until the client disconnects (clients only listen,
    but reading is the only way to notice a peer that vanished silently)."""
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                return
    except Exception:  # noqa: BLE001
        return


@app.websocket("/api/events")
async def events_ws(ws: WebSocket) -> None:
    """Live session-event stream. On connect the ring-buffer backlog is sent
    first (``?since=<seq>`` skips events the client already saw), then events
    stream as they are emitted. Any number of clients may connect; a slow
    client just loses events (bounded queue) and a dead one is dropped.

    While ≥1 client is connected a background tick recomputes session state
    every ~4s (F6), so *_changed events flow even with no /api/instances
    poller anywhere."""
    await ws.accept()
    global _EVENTS_WS_CLIENTS
    _EVENTS_WS_CLIENTS += 1
    _ensure_state_ticker()
    try:
        since = int(ws.query_params.get("since") or 0)
    except (TypeError, ValueError):
        since = 0
    loop = asyncio.get_running_loop()
    queue: "asyncio.Queue[dict]" = asyncio.Queue(maxsize=256)

    def _enqueue(env: dict) -> None:
        # Called on whatever thread emits; trampoline onto this socket's loop.
        # A full queue means a client too slow to matter — drop the event
        # rather than ever blocking emit().
        def _put() -> None:
            try:
                queue.put_nowait(env)
            except asyncio.QueueFull:
                pass

        try:
            loop.call_soon_threadsafe(_put)
        except RuntimeError:
            pass  # loop already closing

    unsubscribe = _events.BUS.subscribe(_enqueue)
    reader = asyncio.create_task(_events_ws_reader(ws))
    getter = None
    # A guest link hears its own sessions and the session-less frames only.
    guest = _guests.scope_guest(ws)
    try:
        # L4: hello frame FIRST (before the backlog) carrying the server's
        # clock, so clients can robustly tell replayed one-shot events (their
        # envelope ts predates server_time) from live ones — client clocks
        # can't be trusted for that comparison.
        now = time.time()
        await ws.send_json(
            {
                "seq": 0,
                "event": "hello",
                "session": "",
                "old": None,
                "new": None,
                "ts": now,
                "data": {},
                "server_time": now,
                "boot_id": _SERVER_BOOT_ID,
            }
        )
        # The live subscription starts BEFORE the backlog is fetched (so no
        # event can fall between them and be lost) — which means an event
        # emitted in that window sits in BOTH the backlog and the queue. Track
        # the highest seq already sent and skip queued frames at or below it,
        # so each event reaches the client exactly once.
        last_seq = since
        for env in _events.BUS.backlog(since):
            last_seq = max(last_seq, int(env.get("seq") or 0))
            if guest is not None:
                if not _guests.event_allowed(env, guest):
                    continue
                env = _guests.event_view(env)
            await ws.send_json(env)
        while True:
            getter = asyncio.create_task(queue.get())
            done, _pending = await asyncio.wait(
                {getter, reader}, return_when=asyncio.FIRST_COMPLETED
            )
            if reader in done:
                break  # client went away
            env = getter.result()
            getter = None
            seq = int(env.get("seq") or 0)
            if seq and seq <= last_seq:
                continue  # already delivered via the backlog replay
            last_seq = max(last_seq, seq)
            if guest is not None:
                if not _guests.event_allowed(env, guest):
                    continue
                env = _guests.event_view(env)
            await ws.send_json(env)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — dead client mid-send: drop quietly
        pass
    finally:
        _EVENTS_WS_CLIENTS -= 1  # ticker loop ends itself once this hits 0
        unsubscribe()
        if getter is not None:
            getter.cancel()
        reader.cancel()
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# Phone: smart keys and paired phones (core.mobile_keys, core.mobile_access)
# --------------------------------------------------------------------------- #
_PHONE_LINK_REFUSED = (
    "only you can do this, from MindFlock in your browser or on your phone; "
    "agents and the command line can't"
)


def _phone_link_person(scope) -> bool:
    """Whether a request is a person's browser: not relayed by another
    MindFlock, no bearer token (what the MCP tools, the CLI and anything an
    agent runs authenticate with — a browser signs in with a cookie), and a
    browser's own same-origin fetch. What minting a phone ticket and
    managing paired phones require, so an agent cannot pair a phone for
    itself through the API. (An agent with a shell on this machine can read
    the access token from disk; the gate cannot tell it from you.)"""
    headers = {k.lower(): v for k, v in (scope.get("headers") or [])}
    if b"authorization" in headers or b"x-mindflock-remote" in headers:
        return False
    site = headers.get(b"sec-fetch-site", b"").decode("latin-1").lower()
    return site in ("same-origin", "none")


@app.get("/api/instances/{title}/keys")
async def instance_keys(title: str, dialog: str = "1") -> JSONResponse:
    """The phone's smart keys for this session (core.mobile_keys): Stop and
    the key the session's CLI is interrupted with, or — while it shows a
    parsed dialog — that dialog's options with the keys that answer them.
    ``?dialog=0`` skips reading the screen (the row says nothing asks).
    → ``{provider, stop, dialog, keys}``; 404 unknown."""
    inst, err = _inst_or_404(title)
    if err is not None:
        return err
    from backend.web.core import mobile_keys as _mobile_keys

    shown = None
    if dialog not in ("0", "false"):
        try:
            got = await instance_dialog(title, quiet="1")
            if getattr(got, "status_code", 0) == 200:
                shown = json.loads(bytes(got.body).decode("utf-8"))
        except Exception:  # noqa: BLE001 — no dialog read: Stop alone
            shown = None
    return JSONResponse(_mobile_keys.key_map(getattr(inst, "Program", "") or "", shown))


def _phone_pairing_state() -> dict:
    """Settings → Your phone's "Each phone signs in on its own": the switch
    (``enabled``), whether it is in force (``live``: the switch AND the
    sign-in gate are on) and how many phones are paired."""
    return {
        "enabled": _auth.phone_pairing_on(),
        "live": _mobile_access.pairing_live(),
        "auth_enabled": _auth.auth_enabled(),
        "phones": len(_mobile_access.list_phones()),
        "ttl_s": _mobile_access.TICKET_TTL_S,
        **_mobile_pair.pairing_extras(),
    }


@app.get("/api/mobile/pairing")
def mobile_pairing() -> JSONResponse:
    """``{enabled, live, auth_enabled, phones, ttl_s}`` (see
    :func:`_phone_pairing_state`)."""
    return JSONResponse(_phone_pairing_state())


@app.put("/api/mobile/pairing")
async def mobile_pairing_set(request: Request, payload: dict = None) -> JSONResponse:
    """``{"enabled": true|false}`` turns phone pairing on or off for THIS
    device (``general.phone_pairing``; never synced). The person at a
    browser who may change settings only: a bearer call (an agent, the
    CLI) or a relayed one is 403. Off, paired phones' sign-ins stop working
    at once; their list is kept, and turning it on again signs them back
    in. → the state as GET; 400 a non-boolean, 409 settings.json unreadable."""
    from backend.config import settings as _settings_store
    from backend.config.settings import UNREADABLE_HINT, SettingsUnreadable

    if not _phone_link_person(request.scope):
        return JSONResponse({"error": _PHONE_LINK_REFUSED}, status_code=403)
    if not await _auth.may_configure(request.scope):
        return _auth.configure_refused()
    on = (payload or {}).get("enabled")
    if not isinstance(on, bool):
        return JSONResponse({"error": "enabled must be true or false"}, status_code=400)
    try:
        await asyncio.to_thread(
            _settings_store.update_settings, general={"phone_pairing": on}
        )
    except SettingsUnreadable:
        return JSONResponse({"error": UNREADABLE_HINT}, status_code=409)
    return JSONResponse(_phone_pairing_state())


@app.post("/api/mobile/ticket")
def mobile_ticket(request: Request) -> JSONResponse:
    """A phone link that signs in ONE phone, once, within 10 minutes:
    ``{url, qr_svg, expires_at, ttl_s}``. The person's only (a browser on
    this machine or signed in with this device's token); 409 while the gate
    doesn't take phone sign-ins (``pairing: false``) or no phone can reach
    this server."""
    if not (
        _phone_link_person(request.scope)
        and _auth.may_see_own_token(request.scope, open_gate=True)
    ):
        return JSONResponse({"error": _PHONE_LINK_REFUSED}, status_code=403)
    if not _mobile_access.pairing_live():
        return JSONResponse(
            {
                "error": "phone links carry the access token on this server "
                "(its sign-in gate is off, or doesn't take phone sign-ins yet)",
                "pairing": False,
            },
            status_code=409,
        )
    link = _mobile_access.phone_link(
        _mobile_access.mint_ticket(),
        push=_mobile_pair.at_this_computer(request.scope),
    )
    if link is None:
        return JSONResponse(
            {
                "error": "no phone can reach this server yet (local mode, or no Tailscale)"
            },
            status_code=409,
        )
    return JSONResponse(
        dict(link, ttl_s=_mobile_access.TICKET_TTL_S),
        headers={"Cache-Control": "no-store"},
    )


def _phone_old_link(request: Request) -> bool:
    """Whether this browser is signed in with the shared access token from
    off this machine: a phone that came in on an old ``?token=`` link."""
    try:
        cookies = _auth._cookies_from(request.scope.get("headers") or [])
        return any(_auth.own_token_valid(c) for c in cookies) and not (
            _auth._from_this_machine(request.scope)
        )
    except Exception:  # noqa: BLE001
        return False


@app.get("/api/mobile/phones")
def mobile_phones(request: Request) -> JSONResponse:
    """The paired phones: ``{pairing, phones: [{id, name, created,
    last_seen, via, this}], this, old_link}`` — ``this`` the id of the
    phone asking (None for a computer), ``old_link`` whether this browser
    still signs in with the shared token."""
    mine = _mobile_access.phones_from_cookies(request.scope.get("headers") or [])
    # The phone the gate let in (its cookie or its Bearer: the iPhone app).
    state = request.scope.get("state") or {}
    signed = state.get("phone") if isinstance(state, dict) else None
    if signed and signed not in mine:
        mine.insert(0, signed)
    rows = _mobile_access.list_phones()
    for r in rows:
        r["this"] = r["id"] in mine
    return JSONResponse(
        {
            "pairing": _mobile_access.pairing_live(),
            "phones": rows,
            "this": mine[0] if mine else None,
            "old_link": _phone_old_link(request),
        }
    )


def _phone_manager(request: Request, pid: str = "", revoke: bool = False) -> bool:
    """Who may rename or revoke a phone: a person's browser (never a bearer
    call or a relay) holding this computer's own sign-in. A paired phone may
    only sign ITSELF out (``revoke`` of its own ``pid``, by its cookie or its
    Bearer: core.mobile_pair.signs_itself_out), never rename or sign out
    another phone."""
    if revoke and _mobile_pair.signs_itself_out(request.scope, pid):
        return True
    if not _phone_link_person(request.scope):
        return False
    return _auth.may_see_own_token(request.scope, open_gate=True)


@app.post("/api/mobile/phones/{pid}/rename")
def mobile_phone_rename(
    pid: str, request: Request, payload: dict = None
) -> JSONResponse:
    """``{name}`` → ``{ok, phone}``; 403 not the person, 404 unknown."""
    if not _phone_manager(request, pid):
        return JSONResponse({"error": _PHONE_LINK_REFUSED}, status_code=403)
    name = str((payload or {}).get("name") or "")
    if not name.strip():
        return JSONResponse({"error": "a name is required"}, status_code=400)
    got = _mobile_access.rename_phone(pid, name)
    if got is None:
        return JSONResponse({"error": "no such phone"}, status_code=404)
    return JSONResponse({"ok": True, "phone": got})


@app.post("/api/mobile/phones/{pid}/revoke")
def mobile_phone_revoke(pid: str, request: Request) -> JSONResponse:
    """Sign one phone out: its credential stops working on its next request;
    every other phone and browser stays signed in. 403 not the person (a
    phone may sign only itself out), 404 unknown."""
    if not _phone_manager(request, pid, revoke=True):
        return JSONResponse({"error": _PHONE_LINK_REFUSED}, status_code=403)
    if not _mobile_access.revoke_phone(pid):
        return JSONResponse({"error": "no such phone"}, status_code=404)
    return JSONResponse({"ok": True})


@app.post("/api/mobile/phones/adopt")
def mobile_phone_adopt(request: Request) -> JSONResponse:
    """Move a phone that signs in with the shared access token (an old
    ``/m?token=`` link) onto a sign-in of its own: records it as a paired
    phone, sets its own cookie and clears this device's token cookies from
    it. Only while the gate takes phone sign-ins, and never on the shared
    link (another device may answer it). → ``{ok, phone}``; 409 when there
    is nothing to move."""
    if not _phone_link_person(request.scope):
        return JSONResponse({"error": _PHONE_LINK_REFUSED}, status_code=403)
    if not _mobile_access.pairing_live() or not _phone_old_link(request):
        return JSONResponse(
            {"error": "nothing to move", "moved": False}, status_code=409
        )
    from urllib.parse import urlparse

    shared = _shared_link.advertised_url() or ""
    if shared and urlparse(shared).hostname == (request.url.hostname or ""):
        return JSONResponse(
            {"error": "not on the shared link", "moved": False}, status_code=409
        )
    got = _mobile_access.adopt_old_link(request.headers.get("user-agent", ""))
    if got is None:
        return JSONResponse({"error": "couldn't save the phone"}, status_code=500)
    cred, phone = got
    resp = JSONResponse({"ok": True, "phone": phone})
    secure = request.url.scheme == "https"
    _auth.set_guest_cookie(resp, cred, secure=secure)
    own = _auth.get_token()
    gone = dict(path="/", secure=secure, httponly=True, samesite="lax")
    if own and _auth.own_token_valid(request.cookies.get(_auth.COOKIE_NAME)):
        resp.delete_cookie(_auth.COOKIE_NAME, **gone)
    if own:
        resp.delete_cookie(_auth.cookie_name_for(own), **gone)
    return resp


# --------------------------------------------------------------------------- #
# Mobile single-terminal view
#
# A stripped-down page (one full-screen xterm.js + a session picker + a
# soft-key bar) meant to be opened from a phone over Tailscale. It reuses the
# same ``/api/instances`` list and the same ``/terminal`` + ``/shell`` terminal
# websockets the desktop grid uses — just a different, touch-friendly head.
# Served on an explicit route so the URL stays a clean ``/m`` (the static mount
# below would otherwise only expose it as ``/mobile.html``).
# --------------------------------------------------------------------------- #
@app.get("/m")
def mobile_view(request: Request):
    """Serve the mobile (``/m``) single-page shell for phone access.

    A load from off this machine is a phone (or another device) that made it
    here, which is what the first-run checklist's "Your phone" step means.
    (Phones pair through ``/pair`` and ``POST /api/mobile/pair``,
    core.mobile_pair: no ticket is ever taken from this URL.)"""
    try:
        host = (request.client.host if request.client else "") or ""
        if host and host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            _setup_steps.mark("phone")
            # The setup step is forward-only (stamped once); Connections'
            # "Your phone" row wants the LAST load.
            from backend.web.addons import connections as _connections

            _connections.note_phone_load()
    except Exception:  # noqa: BLE001 — bookkeeping only
        pass
    return FileResponse(str(_STATIC / "mobile.html"))


# --------------------------------------------------------------------------- #
# Addons: self-register their routers (+ the /api/addons manifest) BEFORE the
# static mount so their /api/* and websocket routes win over the catch-all.
# --------------------------------------------------------------------------- #
_ADDON_CTX = _AddonContext(engine=ENGINE, register_task=_register_task, log=log)
ADDONS = register_addons(app, _ADDON_CTX)


# --------------------------------------------------------------------------- #
# Static frontend (mounted last so /api/* takes precedence)
# --------------------------------------------------------------------------- #
app.mount("/", StaticFiles(directory=str(_STATIC), html=True), name="static")
