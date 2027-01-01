"""Config-driven provider definitions.

A :class:`ProviderConfig` is pure data describing how to launch + classify a
coding CLI. The bundled aider/codex providers are just configs; a user
can register a brand-new CLI with zero Python by dropping a TOML file in
``~/.mindflock-assistant/providers/`` (``<MINDFLOCK_ASSISTANT_DIR>/providers``,
or ``$MINDFLOCK_PROVIDERS_DIR`` outright — see :func:`_providers_dir`).

TOML shape::

    [provider]
    name = "mycli"
    program = "mycli"            # or a list of executable basenames it claims
    command = "mycli"           # base invocation (default: name)
    label = "My CLI"            # display name (default: the name, capitalised)
    logo = "mycli.svg"          # a file in frontend/public/agents/ (default: a grey monogram)

    [launch]
    args = ["--dangerously-skip-permissions"] # always appended when this provider starts
    resume_flag = "--continue"  # appended on resume ("" -> always relaunch fresh)
    skip_perms_flag = "--yolo"  # trust/skip-permissions bypass ("" -> omitted)
    resume_fallback = true      # emit `<resume> || <fresh>` like claude
    prompt_arg = "{prompt}"     # how to pass a start prompt ("" -> can't seed one)
    oneshot_args = ["-p", "{prompt}"]  # run one prompt headlessly and print it
    effort_args = ["--effort", "{level}"]   # reasoning-effort flag ("" -> no control)
    effort_levels = ["low", "medium", "high"]  # levels it accepts, cheapest first
    effort_ultra_level = "ultracode"  # flag value for the top "ultra" rung
    effort_keyword = "ultracode"  # ...or a prompt keyword, when it has no flag
    env = { MYCLI_TELEMETRY = "0" }       # set on every launch (NAME=value cmd …)
    skip_perms_env = { MYCLI_MODE = "auto" }  # env form of skip_perms_flag
    model_args = ["--model", "{model}"]   # when the session names a model
    prompt_separator = true     # `-- ` before the prompt_arg expansion
    no_update_args = ["--no-update-check"]     # keep the updater off the first Enter
    no_git_args = ["--no-git"]  # outside a git repo (a General session) only
    no_update_env = { MYCLI_NO_UPDATE = "1" }  # ...or its env form
    ready_pattern = "^> ?$"     # ERE: its input box is on screen (typed prompts)

    [exit]
    natural_codes = [0, 130]    # exit codes that mean a clean quit

    [classify]
    trust_patterns = ["Open documentation url for more info"]
    trust_keystroke = "d_enter" # enter | d_enter | y_enter
    idle_pattern = "(Y)es/(N)o"
    working_patterns = ["(?i)esc to interrupt"]   # status line of a LIVE turn
    waiting_patterns = ["Apply this change\\?"]   # paused-for-the-human prompts
    signed_out_patterns = ["Please run /login"]   # its "not signed in" screen
    dialog_layout = "aider"     # read its dialogs as one of the known CLIs'
    progress_pattern = "([\\d.,]+\\s*[kmKM]?)\\s*tokens"  # climbing turn counter
"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import start_failures as _start_failures
from .start_failures import StartFailurePattern

# Keystroke names -> raw bytes sent to the PTY to dismiss a prompt.
KEYSTROKES: Dict[str, bytes] = {
    "enter": b"\r",
    "d_enter": b"\x44\x0d",  # 'D' then Enter (claude's "Open documentation url" path)
    "y_enter": b"\x79\x0d",  # 'y' then Enter
    "esc": b"\x1b",  # Escape: closes a popup without typing anything into it
}

# Exit codes that mean a CLI quit cleanly (0 = normal exit, 130 = Ctrl-C / SIGINT).
DEFAULT_NATURAL_CODES: Tuple[int, ...] = (0, 130)


@dataclass
class ProviderConfig:
    name: str
    program_aliases: Tuple[str, ...]
    #: The agent's name as a person reads it ("Codex", "Gemini CLI"),
    #: ``[provider] label``. Empty = the UI shows the provider id, capitalised.
    #: One line of plain text, at most 40 characters (:data:`LABEL_MAX`).
    label: str = ""
    #: The vendor's own logo, used unmodified: a bare file name in
    #: ``frontend/public/agents/`` (served at ``/agents/<file>``),
    #: ``[provider] logo``. Empty, or a file that is not there = a grey
    #: monogram tile. Every file there has a row in that folder's
    #: ``PROVENANCE.md`` (where it came from, when).
    logo: str = ""
    command: str = ""
    resume_flag: str = ""
    skip_perms_flag: str = ""
    resume_fallback: bool = True
    natural_codes: Tuple[int, ...] = DEFAULT_NATURAL_CODES
    trust_patterns: Tuple[str, ...] = ("Open documentation url for more info",)
    trust_keystroke: str = "d_enter"
    #: Match ``trust_patterns`` only in the bottom N non-blank lines of the
    #: screen (0 = anywhere on it). A CLI that prints its gates INTO the
    #: scrollback (aider) leaves an answered gate's text on screen; matched
    #: anywhere, the dismiss keystroke kept being typed into every later
    #: prompt (aider got ``D`` as its task). A full-screen TUI gate keeps 0.
    trust_tail_lines: int = 0
    #: Paths this CLI writes into the work tree for itself (aider's
    #: ``.aider*`` chat history, tags cache), added to the repository's
    #: ``info/exclude`` before every launch: never committed by a ship
    #: step, never a first-run "add it to .gitignore?" question, and the
    #: project's own ``.gitignore`` is left alone.
    git_excludes: Tuple[str, ...] = ()
    #: The files this CLI loads from the folder it starts in that can make it
    #: run something by itself (hooks, MCP servers, plugins, settings that
    #: name a command), as git pathspecs: a file, or a folder and all under
    #: it. In a tree nobody here vouched for (someone else's pull request), a
    #: CLI starts as usual only when these are the base branch's; otherwise
    #: it waits for the person's approval (backend/providers/tree_guard.py).
    #: None = not known: such a tree always waits. Instruction text
    #: (AGENTS.md …) is not listed. Bundled CLIs only for now (no TOML key).
    tree_config: Optional[Tuple[str, ...]] = None
    idle_pattern: str = ""
    #: Regexes visible in the pane while the CLI is RUNNING a turn (its in-flight
    #: status line, e.g. an "esc to interrupt" hint). Feeds
    #: :meth:`BaseProvider.working_pane_patterns` so the activity poller can see
    #: work even at ~0 local CPU (generation runs server-side). Empty = no signal.
    working_patterns: Tuple[str, ...] = ()
    #: Regexes shown when the CLI has PAUSED to ask the human something
    #: (permission prompt / plan approval / clarifying question). Feeds
    #: :meth:`BaseProvider.waiting_prompt_patterns` -> the UI's 'clarify' state.
    waiting_patterns: Tuple[str, ...] = ()
    #: Regexes for the CLI's own signed-out screen (a login menu, "run
    #: /login"). Feeds :meth:`BaseProvider.signed_out_patterns`: an
    #: unattended run parked on one is told as "logged out" with the fix.
    signed_out_patterns: Tuple[str, ...] = ()
    #: Which known CLI's dialogs this one draws — a key of
    #: :data:`backend.providers.dialogs.LAYOUTS` ("aider", "opencode", "cline",
    #: "goose", "antigravity"). Set, :meth:`GenericProvider.parse_dialog` reads
    #: the dialog as data (the UI's answer buttons) and the activity layer
    #: captures the screen on every probe; empty = no parser (the waiting
    #: patterns alone flag ``clarify``).
    dialog_layout: str = ""
    #: Regex the line right under the CLI's input-box rule (a ``───`` or
    #: ``╌╌╌`` line) starts with: its input prompt (``> ``). Set, the box is
    #: read as data (:meth:`GenericProvider.input_draft`): text after the
    #: prompt that is not drawn dim is something a person typed and did not
    #: send (a dim placeholder is not). Moving a session between devices needs
    #: that answer to move it by itself; empty = the box can't be read, so the
    #: CLI is moved only by hand, after the person says move anyway
    #: (docs/placement.md). Verified against the real CLI's screen only.
    input_prompt: str = ""
    #: Regex with ONE capture group holding a climbing turn counter from the
    #: CLI's status line. Feeds :meth:`BaseProvider.progress_token_pattern`.
    progress_pattern: str = ""
    #: How the CLI says it could not START (``[[classify.start_failures]]``):
    #: :class:`backend.providers.start_failures.StartFailurePattern` each — a
    #: regex naming ``errno`` (and ``path``), optionally the cause and whether
    #: a retry can help. Empty = no start-failure detection.
    start_failures: Tuple[Any, ...] = ()
    #: Absolute paths the CLI reads before it starts (``[classify]
    #: start_paths``): doctor and the launch hold stat the ones on a Windows
    #: drive under WSL.
    start_paths: Tuple[str, ...] = ()
    #: Template appended to the base command to resume ONE specific
    #: conversation by id (``{id}`` placeholder), e.g. codex ``"resume {id}"``,
    #: antigravity ``"--conversation {id}"``. Used with a per-window recorded
    #: thread id so siblings sharing a workdir don't all resume the newest
    #: conversation. Empty = provider can't resume by id (bulk resume_flag only).
    resume_id_flag: str = ""
    #: For a CLI that lets the caller NAME its new session: the flag template
    #: (``{id}`` = a fresh UUID MindFlock picks) put on every fresh launch, so
    #: the id :attr:`resume_id_flag` resumes is known from the start instead
    #: of discovered (``[launch] session_id_flag = "--session-id {id}"``).
    #: The launch command records the id when the fresh launch runs
    #: (:func:`backend.providers.thread_markers.record_shell`). Plain
    #: sessions only: the provisioned launcher resumes with
    #: :attr:`resume_flag`. ``""`` = none.
    session_id_flag: str = ""
    #: For a CLI that names one file per session in a folder derived from the
    #: working directory: a glob for this session's files
    #: (``[launch] session_glob``). ``~`` is the home directory, ``{cwd}``
    #: the session's folder, ``{cwd_dashed}`` that folder with every ``/``,
    #: ``\\`` and ``:`` turned into ``-`` and ``{cwd_slug}`` the same without
    #: its leading dashes. The newest file written since the launch that no
    #: other window claimed is this window's (see :meth:`thread_id_from`).
    #: ``""`` = none.
    session_glob: str = ""
    #: A regex over a :attr:`session_glob` match's file name whose first
    #: group is the session id (``[launch] session_id_pattern``). ``""`` =
    #: the name up to its first ``.``.
    session_id_pattern: str = ""
    #: Template that passes a session's initial prompt to the CLI at launch
    #: (``{prompt}`` placeholder, substituted with a shell-safe expression that
    #: expands to the prompt text). E.g. codex accepts a bare positional prompt
    #: (``"{prompt}"`` -> ``codex "<prompt>"``); a CLI wanting a flag would use
    #: ``"--message {prompt}"``. Empty = this provider can't be seeded a start
    #: prompt, so a session created with one launches idle (the prior behaviour).
    prompt_arg: str = ""
    #: argv tokens that run ONE prompt non-interactively and print the answer to
    #: stdout, with ``{prompt}`` standing in for the prompt text. This is how
    #: MindFlock asks a CLI a *question* — no tmux, no session, no PTY — which is
    #: what writing a commit message needs (see
    #: :mod:`backend.web.core.commit_message`).
    #:
    #: Deliberately NOT derived from ``prompt_arg``: that one seeds an
    #: *interactive* session and its flag is often the opposite of this one
    #: (antigravity's ``--prompt-interactive`` vs ``--print``), and ``-p`` means
    #: print for claude but ``--plan`` for cline. Every value below was read off
    #: the CLI's own ``--help``.
    #:
    #: These are appended to the resolved *executable*, not to ``command`` —
    #: goose's base command is ``goose session`` while its one-shot is
    #: ``goose run``. Empty = this CLI has no text-only mode we trust (aider's
    #: ``--message`` edits files and can commit on its own), so callers fall back
    #: to whatever they do without a model.
    oneshot_args: Tuple[str, ...] = ()
    #: Extra argv tokens appended to the provider's base executable every time
    #: it starts. This is for provider-local saved launch flags such as
    #: ``--dangerously-skip-permissions``. Values are shell-quoted by
    #: :meth:`launch_args_shell`; invalid TOML/user config is rejected while
    #: loading so a bad persisted provider never reaches command construction.
    launch_args: Tuple[str, ...] = ()
    # --- launch env, model flag, prompt separator, updater (all optional) -- #
    #: ``((name, value), …)`` set for every launch of this CLI, start and
    #: resume (``[launch] env = {NAME = "value"}``). Emitted as shell prefix
    #: assignments (``NAME=value cmd …``, sorted, values quoted) on the launch
    #: command itself, so it reaches every launch path — the plain command,
    #: the provisioned launcher and the standalone ticket launcher. Empty =
    #: nothing prefixed (the command is byte-identical to before).
    launch_env: Tuple[Tuple[str, str], ...] = ()
    #: The env form of :attr:`skip_perms_flag`, for a CLI whose
    #: skip-all-prompts switch is an environment variable rather than a flag
    #: (goose's ``GOOSE_MODE=auto``): set only when the session skips
    #: permissions, after :attr:`launch_env` (it wins on a clash). Both forms
    #: may be declared; each applies on its own.
    skip_perms_env: Tuple[Tuple[str, str], ...] = ()
    #: argv template that starts a launch on a specific model, with
    #: ``{model}`` standing in for the model name (``["--model", "{model}"]``).
    #: Applied when the session names a model (``profile_model``: the New
    #: dialog's Model, an MCP ``spawn_session`` ``model``, a flight step's
    #: model) and no account route already carries it — see
    #: :func:`backend.providers.launch_script.profile_overlay`. Empty = this
    #: CLI is never told a model at launch (the previous behaviour).
    model_args: Tuple[str, ...] = ()
    #: Put ``--`` between the launch flags and the :attr:`prompt_arg`
    #: expansion, so a prompt that starts with ``-`` (``- [ ] fix …``) or
    #: equals a subcommand name (``help``) is read as the prompt, not as CLI
    #: syntax. Skipped when the launch args already hold a bare ``--`` (after
    #: one, a second ``--`` would itself become the prompt). False = the
    #: prompt follows the flags directly (the previous behaviour).
    prompt_separator: bool = False
    #: argv tokens that stop the CLI's startup update check / "Update now?"
    #: screen (``[launch] no_update_args``) — on a CLI where Enter on that
    #: screen installs and exits, an unattended session's first prompt would
    #: otherwise kill it. Appended to every launch right after the command.
    no_update_args: Tuple[str, ...] = ()
    #: argv tokens for a launch in a folder that is NOT a git repository (a
    #: General session, a plain folder): for a CLI that otherwise stops on
    #: "no git repo here, create one?" before the first prompt
    #: (``[launch] no_git_args``; aider: ``--no-git``). Appended after
    #: :attr:`no_update_args` only when the launch context says ``git_repo``
    #: is False, so a repo session's command is unchanged.
    no_git_args: Tuple[str, ...] = ()
    #: The same, as environment variables (``[launch] no_update_env``),
    #: merged into :attr:`launch_env` for every launch.
    no_update_env: Tuple[Tuple[str, str], ...] = ()
    #: For a CLI with no ``prompt_arg``, whose first prompt is TYPED into the
    #: pane: an extended regex (``grep -E``, one screen line at a time) that
    #: matches only once its input box is drawn and taking keys
    #: (``[launch] ready_pattern``). The seeder waits for it instead of the
    #: first quiet second — a CLI that pauses while loading had the prompt
    #: typed into the raw terminal, where every newline became its own turn.
    #: A pattern that never shows still types it after 15 quiet seconds (or
    #: the 60 s cap). ``""`` = the quiet-pane wait alone.
    ready_pattern: str = ""
    #: argv words put right after the executable — ahead of the command's own
    #: words and every flag — on a launch that carries the prompt as an
    #: argument (``[launch] prompt_subcommand``). hermes starts on a prompt
    #: as ``hermes chat --query=<p>``, while a resume or a launch without a
    #: prompt stays ``hermes --tui``. Needs :attr:`prompt_arg`. ``()`` = none.
    prompt_subcommand: Tuple[str, ...] = ()
    # --- reasoning effort (per-launch "think harder about this one") -------- #
    #: argv template tokens that ask this CLI for a specific reasoning effort,
    #: with ``{level}`` standing in for the level name — codex
    #: ``("-c", "model_reasoning_effort={level}")``, antigravity
    #: ``("--effort", "{level}")``. Appended to the launch command like
    #: :attr:`launch_args`. Empty = this CLI has no effort control, so a
    #: requested level adds nothing to its launch.
    effort_args: Tuple[str, ...] = ()
    #: The level names THIS CLI accepts, ordered cheapest-first. A neutral rung
    #: above the last entry clamps to it rather than being passed through — see
    #: :mod:`backend.providers.effort`.
    effort_levels: Tuple[str, ...] = ()
    #: The level name this CLI's effort flag takes for the top ``ultra`` rung
    #: when that is a mode of its own rather than a higher rung (Claude Code:
    #: ``ultracode``). Passed through :attr:`effort_args` like any other level,
    #: though it is deliberately absent from :attr:`effort_levels`.
    effort_ultra_level: str = ""
    #: A keyword this CLI recognises inside the PROMPT for the top ``ultra``
    #: rung. The fallback when there is no flag that names the mode; ignored when
    #: :attr:`effort_ultra_level` is set. Empty = no such keyword.
    effort_keyword: str = ""
    #: Optional absolute path / command override for the executable. When set it
    #: is the launched binary (settings/env overrides still win — see
    #: :func:`binary_override`). Empty = use ``command``/``name`` off PATH.
    binary_path: str = ""
    # --- usage-window knowledge (roadmap E) -------------------------------- #
    #: How this CLI's usage limits reset in time — the knowledge the scheduled
    #: window-refresh and the UI use. ``kind``: ``"rolling"`` (a sliding window
    #: that anchors on first use), ``"daily"`` (per-day quota), or ``""``
    #: (unknown / pay-per-token, no MindFlock-managed window). ``hours`` = the
    #: primary window length; ``weekly_hours`` = a secondary weekly cap when the
    #: plan has one (0 = none). ``note`` = a human sentence for the UI.
    usage_window_kind: str = ""
    usage_window_hours: float = 0.0
    usage_window_weekly_hours: float = 0.0
    usage_window_note: str = ""
    #: Regexes that identify this CLI's "usage limit reached" screen (roadmap D).
    #: Empty = use :data:`usage_limits.DEFAULT_LIMIT_PATTERNS`.
    usage_limit_patterns: Tuple[str, ...] = ()
    #: Regexes for this CLI's "now billing paid credits" notice — the plan
    #: window is spent but the agent can still work, so NOT a limit (the
    #: newest notice on the pane wins). Empty = use
    #: :data:`usage_limits.CREDITS_OPEN_PATTERNS`.
    usage_credits_patterns: Tuple[str, ...] = ()
    #: The CLI's models, best first, as its per-model limit notices name them
    #: (``[usage] model_ladder``): one spent while the plan has room, the
    #: session steps to the next (core.model_downshift). Empty = never.
    usage_model_ladder: Tuple[str, ...] = ()
    #: What to type to switch models in place, ``{model}`` replaced
    #: (``[usage] model_switch``, e.g. ``"/model {model}"``). Empty = can't.
    usage_model_switch: str = ""
    #: Whether this provider appears in the sidebar's overall cost/usage panel
    #: by default. Only the bundled default CLIs (codex/antigravity/aider —
    #: plus Claude, which opts in on its own provider class) set this; user
    #: TOML providers can opt in with ``[usage] visible = true``.
    usage_visible: bool = False
    # --- activity-hook integration ----------------------------------------- #
    #: Repo-local settings file for a CLI whose own lifecycle hooks can report
    #: activity (Codex's ``.codex/hooks.json``; Claude wires its own directly in
    #: ``claude.py``). When set, :class:`GenericProvider` installs per-session
    #: ``{state, ts}`` marker hooks into ``<workdir>/<activity_hooks_file>``
    #: right before launch and reads them for ``activity_state`` — the same
    #: authoritative signal Claude uses, superseding the version-fragile
    #: ``working_patterns``/``waiting_patterns`` pane regexes (which stay as a
    #: fallback for older CLI builds). Empty = no hooks engine, pane inspection
    #: only (unchanged). User TOML providers opt in with ``[activity] hooks_file``
    #: plus ``[[activity.events]]`` tables.
    activity_hooks_file: str = ""
    #: ``(event, state)`` pairs installed into :attr:`activity_hooks_file`: each
    #: hook event records ``state`` (``working``/``idle``/``clarify``) when it
    #: fires. Empty = install nothing even if a file is named.
    activity_hook_events: Tuple[Tuple[str, str], ...] = ()
    # --- red-zone guard integration ---------------------------------------- #
    #: Whether MindFlock manages a HARD red-zone guard for this CLI (PreToolUse
    #: deny it installs and heals). Only Claude sets it today; a config-driven CLI
    #: opts in with ``[activity] red_zone_guard = true`` — but note MindFlock does
    #: not manage Codex's repo-local hook trust, so Codex stays detect-only.
    red_zone_guard: bool = False
    #: ``(event, tool_hook_phase)`` pairs — which activity events also carry the
    #: red-zone guard + tool feed, and in which phase (``pre``/``post``/``fail``).
    #: These events must also appear in :attr:`activity_hook_events`. Set from
    #: ``[activity] tool_hook_events = {PreToolUse = "pre", PostToolUse = "post"}``.
    #: ``pre-gate`` is ``pre`` plus the heavy-job gate (agents' test runs and
    #: builds rewritten to go through ``mindflock slot``): only for a CLI
    #: whose PreToolUse hook takes a rewritten Bash command
    #: (``hookSpecificOutput.updatedInput``) — Claude Code does.
    tool_hook_events: Tuple[Tuple[str, str], ...] = ()
    # --- connection: install + login detection (Settings → Providers) ------ #
    #: Candidate credential file paths whose existence is evidence the CLI is
    #: logged in. ``~`` and ``$VAR`` are expanded; the first that exists wins.
    #: Best-effort and version-fragile by nature, so a miss is reported as
    #: "login status unknown", never as "not logged in".
    auth_files: Tuple[str, ...] = ()
    #: Environment variables whose presence indicates the CLI is authenticated
    #: (a bring-your-own API key, e.g. ``OPENAI_API_KEY``).
    auth_env: Tuple[str, ...] = ()
    #: The command to run in a terminal to log this CLI in (e.g.
    #: ``"codex login"``). Empty = the CLI has no dedicated login flow, so the
    #: one-click "Log in" terminal just runs the CLI itself (many prompt to
    #: authenticate on first launch).
    login_command: str = ""
    #: A copy-paste command that installs this CLI (e.g.
    #: ``"curl -fsSL https://chatgpt.com/codex/install.sh | sh"``). Empty = fall back to the platform
    #: package-manager hint (``brew``/``apt``) keyed on the program name.
    install_hint: str = ""
    #: Arguments that print the CLI's version and exit, shown by the doctor
    #: next to its path. Every built-in answers ``--version``; a custom TOML
    #: gets no probe unless it declares ``[connect] version_args``.
    version_args: Tuple[str, ...] = ("--version",)
    # --- peer shared sessions (backend/peer, docs/peer-link.md) ----------- #
    #: Hosts the CLI must reach on 443 inside the peer sandbox (its API, its
    #: auth refresh). Empty = this CLI can't run a peer shared session.
    sandbox_egress: Tuple[str, ...] = ()
    #: The CLI's config dir: the env var that relocates it (``CODEX_HOME``) and
    #: its default under ``~`` (``.codex``). See ``SandboxProfile``.
    sandbox_config_env: str = ""
    sandbox_config_dir: str = ""
    #: Login files under that dir copied into the sandbox's home.
    sandbox_seed_files: Tuple[str, ...] = ()
    #: Fixed env inside the sandbox, ``((name, value), …)``.
    sandbox_env: Tuple[Tuple[str, str], ...] = ()
    #: Env vars pointed at the sandbox's temp dir (``SandboxProfile.tmpdir_env``).
    sandbox_tmpdir_env: Tuple[str, ...] = ()
    #: ``((seed file, rule), …)``: the only parts of a login file the sandbox
    #: may hold — never a token that renews itself (``SandboxProfile.seed_keep``).
    sandbox_seed_keep: Tuple[Tuple[str, str], ...] = ()
    #: ``(seed file, key)``: refuse when that kept time is under 10 minutes away.
    sandbox_seed_expiry: Tuple[str, ...] = ()
    #: What the person can do when the sandbox has no login to give the CLI.
    sandbox_login_fix: str = ""
    #: How the peer-mode MCP attaches, as templates. ``peer_mcp_args`` are argv
    #: tokens, ``peer_mcp_env`` env vars, and ``peer_mcp_file`` an optional
    #: ``(name, content)`` written read-only into the share's run dir.
    #: Placeholders (plain substitution): ``{command}``, ``{command_json}``,
    #: ``{args_json}``,
    #: ``{argv_json}`` (command + args), ``{env_json}``, ``{argv_shell}``,
    #: ``{env_shell}`` (``K=V …``), ``{argv_env_shell}`` (``env K=V … cmd``),
    #: ``{server}``, ``{tools_csv}``,
    #: ``{config_file}`` (the written file's path).
    peer_mcp_args: Tuple[str, ...] = ()
    peer_mcp_env: Tuple[Tuple[str, str], ...] = ()
    #: The everyday MindFlock MCP auto-attach (``mcp_attach.attach_args``), as
    #: argv templates with the same placeholders as ``peer_mcp_args``, for a
    #: CLI that takes an extra MCP server on its command line for one launch
    #: (goose's ``--with-extension``). Empty = no auto-attach. Unlike the peer
    #: attach it ADDS the server: the user's own MCP servers stay loaded.
    mcp_args: Tuple[str, ...] = ()
    peer_mcp_file: Tuple[str, str] = ("", "")
    #: ``(path under the sandbox HOME, content)`` — for a CLI that reads its
    #: MCP config only from its own home; written at launch.
    peer_mcp_home_file: Tuple[str, str] = ("", "")
    # --- the 1.0 features, evenly (backend/providers/capabilities.py) ------ #
    #: The 1.0 features this CLI does NOT have (``[capabilities] lacks``),
    #: names from :data:`backend.providers.capabilities.CAPABILITIES`. Every
    #: feature is either had (the data above wires it) or listed here; the UI
    #: then shows the feature's plain sentence instead of a dead control, and
    #: tests/unit/test_all_agents_even.py fails a bundled CLI that does
    #: neither. Listing a feature the data does wire fails the same test.
    lacks: Tuple[str, ...] = ()
    #: ``((feature, sentence), …)``: this CLI's own words for a lack, in place
    #: of the feature's template (``[capabilities.words]``).
    lack_words: Tuple[Tuple[str, str], ...] = ()

    def usage_window(self) -> dict:
        return {
            "kind": self.usage_window_kind,
            "hours": self.usage_window_hours,
            "weekly_hours": self.usage_window_weekly_hours,
            "note": self.usage_window_note,
        }

    def base_command(self) -> str:
        return self.command or self.name

    def resolved_binary(self) -> str:
        """The executable to launch, honoring overrides.

        Precedence: settings/env override (:func:`binary_override`) → this
        config's ``binary_path`` → ``base_command()`` (``command``/``name`` off
        PATH).

        An override replaces the EXECUTABLE only: a base command that carries
        an interactive subcommand (``cline -i``, ``goose session``) keeps it, or
        a custom binary path would launch the CLI's one-shot mode instead."""
        override = binary_override(self.name) or self.binary_path
        if override:
            rest = self._command_rest()
            return "%s %s" % (override, rest) if rest else override
        return self.base_command()

    def resolved_executable(self) -> str:
        """The program itself — what ``PATH`` lookups, install checks and
        ``--version`` probes need: :meth:`resolved_binary` without the
        interactive subcommand (``goose session`` → ``goose``). An override is
        a path to the executable, returned as is."""
        override = binary_override(self.name) or self.binary_path
        if override:
            return override
        try:
            parts = shlex.split(self.base_command())
        except ValueError:
            parts = self.base_command().split()
        return parts[0] if parts else self.name

    def _command_rest(self) -> str:
        """``command`` after its first token (``-i`` of ``cline -i``), or ``""``."""
        cmd = (self.command or "").strip()
        if not cmd:
            return ""
        parts = cmd.split(None, 1)
        return parts[1] if len(parts) > 1 else ""

    def launch_args_shell(self) -> str:
        return " ".join(shlex.quote(a) for a in self.launch_args)

    def base_env(self) -> Tuple[Tuple[str, str], ...]:
        """:attr:`launch_env` with :attr:`no_update_env` merged in (the latter
        wins on a clash), sorted by name — the env every launch carries."""
        merged = dict(self.launch_env)
        merged.update(dict(self.no_update_env))
        return tuple(sorted(merged.items()))

    def env_for(
        self,
        skip_permissions: bool = False,
        session: Optional[str] = None,
        worktree: Optional[str] = None,
    ) -> Dict[str, str]:
        """The env one launch carries: :meth:`base_env`, plus
        :attr:`skip_perms_env` when the session skips permissions. With
        ``session`` / ``worktree`` given, the ``{session}`` / ``{worktree}``
        placeholders in the values are filled (:func:`fill_env`)."""
        env = dict(self.base_env())
        if skip_permissions:
            env.update(dict(self.skip_perms_env))
        if session is not None or worktree is not None:
            env = fill_env(env, session or "", worktree or "")
        return env

    def session_files(self, workdir: str) -> List[str]:
        """:attr:`session_glob` filled for ``workdir`` and expanded: the
        matching files (``[]`` without a glob or folder)."""
        import glob as _glob

        if not self.session_glob or not workdir:
            return []
        cwd = os.path.abspath(workdir)
        dashed = re.sub(r"[/\\:]", "-", cwd)
        pattern = (
            self.session_glob.replace("{cwd_dashed}", _glob.escape(dashed))
            .replace("{cwd_slug}", _glob.escape(dashed.lstrip("-")))
            .replace("{cwd}", _glob.escape(cwd))
        )
        return _glob.glob(os.path.expanduser(pattern))

    def thread_id_from(self, path: str) -> str:
        """The session id a :attr:`session_glob` file names, or ``""``."""
        name = os.path.basename(path)
        if not self.session_id_pattern:
            return name.split(".", 1)[0]
        m = re.search(self.session_id_pattern, name)
        return (m.group(1) or "") if m and m.groups() else ""

    def prompt_binary(self) -> str:
        """:meth:`resolved_binary` with :attr:`prompt_subcommand` put right
        after the executable (``hermes --tui`` → ``hermes chat --tui``): the
        command of a launch that carries its prompt as an argument. The same
        string as :meth:`resolved_binary` when there is no subcommand."""
        return insert_subcommand(self.resolved_binary(), self.prompt_subcommand)

    def prompt_template(self, args: Tuple[str, ...] = ()) -> str:
        """:attr:`prompt_arg`, behind ``-- `` when :attr:`prompt_separator` is
        on and ``args`` (the flags already on the command) hold no bare
        ``--``. ``""`` when the CLI takes no prompt argument."""
        if not self.prompt_arg:
            return ""
        if self.prompt_separator and "--" not in tuple(args or ()):
            return "-- " + self.prompt_arg
        return self.prompt_arg

    def model_launch_args(self, model: str) -> Tuple[str, ...]:
        """:attr:`model_args` with ``{model}`` filled in, or ``()`` when the
        CLI declares none or ``model`` is blank."""
        m = str(model or "").strip()
        if not m or not self.model_args:
            return ()
        return tuple(a.replace("{model}", m) for a in self.model_args)

    def keystroke_bytes(self) -> bytes:
        return KEYSTROKES.get(self.trust_keystroke, b"\r")


def _env_bin_var(name: str) -> str:
    """The env var that overrides a provider's binary: ``MINDFLOCK_PROVIDER_BIN_<NAME>``
    (uppercased, non-alphanumerics -> ``_``)."""
    import re

    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").upper()
    return f"MINDFLOCK_PROVIDER_BIN_{slug}"


def env_binary_override(name: str) -> Tuple[str, str]:
    """``(env var name, value)`` when ``MINDFLOCK_PROVIDER_BIN_<NAME>`` pins the
    provider's binary in this process's environment, else ``("", "")``. The
    Providers screen shows the variable next to a Binary path field it would
    otherwise appear to ignore."""
    var = _env_bin_var(name)
    val = os.environ.get(var) or ""
    return (var, val) if val else ("", "")


def settings_binary_path(name: str) -> str:
    """This device's saved binary path for provider ``name``
    (``coding_cli.binary_paths[name]``, device-local — never synced), or
    ``""``. The value the Binary path field edits, without the env override
    :func:`binary_override` folds in."""
    try:
        from backend.config.settings import load_settings

        return load_settings().coding_cli.binary_paths.get(name, "") or ""
    except Exception:  # noqa: BLE001 — settings are optional; never break launch
        return ""


def binary_override(name: str) -> str:
    """A user-supplied binary path override for provider ``name``, or ``""``.

    Order: ``env MINDFLOCK_PROVIDER_BIN_<NAME>`` → settings
    ``coding_cli.binary_paths[name]``. Returns ``""`` when the user has set no
    override, so callers can leave the built-in launch behaviour untouched.
    """
    ev = env_binary_override(name)[1]
    if ev:
        return ev
    return settings_binary_path(name)


def resolve_provider_binary(name: str, cfg: Optional["ProviderConfig"] = None) -> str:
    """Resolve the executable for a provider by name (+ optional config).

    Precedence: settings/env override → the config's ``binary_path`` /
    ``base_command`` (when a config is given) → the bare ``name``. Used by the
    install checks (Settings → Providers, the default-agent guard, the doctor),
    so it is the EXECUTABLE (:meth:`ProviderConfig.resolved_executable`), never
    a command line: ``which("goose session")`` finds nothing, and cline and
    goose read as not installed — refusing them as the default agent."""
    if cfg is not None:
        return cfg.resolved_executable()
    override = binary_override(name)
    return override or name


def detect_auth(files: Tuple[str, ...], envs: Tuple[str, ...]) -> str:
    """Best-effort login evidence: a human string when some credential source
    is found, else ``""``.

    Checks ``files`` (``~`` and ``$VAR`` expanded) first — the first that exists
    wins — then ``envs`` for a set API key. Never raises: a permission error or
    a weird path just counts as "no evidence". Callers treat ``""`` as "login
    status unknown", not "definitely logged out".
    """
    for raw in files or ():
        try:
            p = Path(os.path.expandvars(os.path.expanduser(str(raw))))
            if p.exists():
                return "credentials found at %s" % p
        except OSError:
            continue
    for var in envs or ():
        if os.environ.get(var):
            return "%s is set" % var
    return ""


#: ``[launch] env`` value placeholders, filled per session: the session's
#: tmux name and its working folder. jcode keeps one daemon per
#: ``JCODE_RUNTIME_DIR``, so ``JCODE_RUNTIME_DIR = "/tmp/x-{session}"`` gives
#: every session its own. Any other ``{…}`` text is left as written.
ENV_SESSION = "{session}"
ENV_WORKTREE = "{worktree}"


def fill_env(env, session: str, worktree: str) -> Dict[str, str]:
    """``env`` (a dict or pairs) with :data:`ENV_SESSION` /
    :data:`ENV_WORKTREE` replaced in every value. Plain ``str.replace``, not
    ``format``: a value's other braces stay as they are."""
    items = env.items() if hasattr(env, "items") else env
    return {
        str(k): str(v).replace(ENV_SESSION, session).replace(ENV_WORKTREE, worktree)
        for k, v in items
    }


def insert_subcommand(command: str, words) -> str:
    """``command`` with ``words`` put right after its executable
    (``hermes --tui`` + ``chat`` → ``hermes chat --tui``); unchanged without
    words. The executable is found the way every launch path finds it
    (:func:`~backend.providers.base.split_program`)."""
    words = tuple(words or ())
    if not words or not command:
        return command
    from .base import split_program

    exe, rest = split_program(command)
    if not exe:
        return command
    if command.lstrip()[:1] in "\"'":
        exe = shlex.quote(exe)  # a quoted Windows path stays one word
    sub = " ".join(shlex.quote(w) for w in words)
    return " ".join(x for x in (exe, sub, rest) if x)


def validate_launch_args(value) -> Tuple[str, ...]:
    """Return a normalized launch-args tuple or raise ``ValueError``.

    Provider configs are user-editable and are later interpolated into a shell
    command for tmux, so the persisted shape must be unambiguous: a list of
    non-empty argv tokens. Shell quoting happens at launch time; newlines/NULs
    are rejected because they make review/logging ambiguous and are never valid
    CLI flags.
    """
    if value in (None, ""):
        return ()
    if isinstance(value, str):
        raise ValueError("launch args must be a list of strings")
    if not isinstance(value, (list, tuple)):
        raise ValueError("launch args must be a list of strings")
    out: List[str] = []
    for i, raw in enumerate(value):
        if not isinstance(raw, str):
            raise ValueError(f"launch arg {i + 1} must be a string")
        arg = raw.strip()
        if not arg:
            raise ValueError(f"launch arg {i + 1} must not be empty")
        if "\x00" in arg or "\n" in arg or "\r" in arg:
            raise ValueError(f"launch arg {i + 1} contains an invalid character")
        if len(arg) > 512:
            raise ValueError(f"launch arg {i + 1} is too long")
        out.append(arg)
    return tuple(out)


_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_env_table(value, what: str = "env") -> Tuple[Tuple[str, str], ...]:
    """A TOML env table (``{NAME = "value"}``) → sorted ``((name, value), …)``,
    or raise ``ValueError``.

    The pairs become shell prefix assignments on the launch command, so the
    shape is strict: a POSIX variable name, a string/number/bool value (a bool
    is written ``true``/``false``), no NUL or newline, ≤ 512 chars."""
    if value in (None, "", {}):
        return ()
    if not isinstance(value, dict):
        raise ValueError(f'{what} must be a table of NAME = "value"')
    out: List[Tuple[str, str]] = []
    for name, raw in value.items():
        key = str(name)
        if not _ENV_NAME_RE.match(key):
            raise ValueError(f"{what}: {key!r} is not a valid variable name")
        if isinstance(raw, bool):
            val = "true" if raw else "false"
        elif isinstance(raw, (str, int, float)):
            val = str(raw)
        else:
            raise ValueError(f"{what}: {key} must be a string")
        if "\x00" in val or "\n" in val or "\r" in val:
            raise ValueError(f"{what}: {key} contains an invalid character")
        if len(val) > 512:
            raise ValueError(f"{what}: {key} is too long")
        out.append((key, val))
    return tuple(sorted(out))


_ID_FLAG_RE = re.compile(r"^[A-Za-z0-9_=.,:/{} -]+$")


def validate_session_id_flag(value) -> str:
    """``[launch] session_id_flag``: a flag template holding ``{id}`` once,
    made of flag characters only (it is put on a shell command line
    unquoted, like ``resume_id_flag``). ``""`` / absent = none."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise ValueError("session_id_flag must be a string")
    if value.count("{id}") != 1:
        raise ValueError("session_id_flag must contain {id} exactly once")
    if not _ID_FLAG_RE.match(value) or len(value) > 200:
        raise ValueError("session_id_flag may hold only flag characters")
    if value.replace("{id}", "").count("{") or value.replace("{id}", "").count("}"):
        raise ValueError("session_id_flag's only placeholder is {id}")
    return value.strip()


def validate_session_glob(value) -> str:
    """``[launch] session_glob``: an absolute or ``~/`` glob, one line, at
    most 300 characters, no ``..`` segment. ``""`` / absent = none."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or len(value) > 300:
        raise ValueError("session_glob must be a string of at most 300 characters")
    if any(ord(c) < 32 for c in value):
        raise ValueError("session_glob must not contain control characters")
    if not (
        value.startswith("~/") or value.startswith("/") or value.startswith("{cwd}")
    ):
        raise ValueError("session_glob must start with ~/, / or {cwd}")
    if ".." in value.replace("\\", "/").split("/"):
        raise ValueError("session_glob must not contain ..")
    return value


def validate_session_id_pattern(value) -> str:
    """``[launch] session_id_pattern``: a regex with at least one group."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError(
            "session_id_pattern must be a string of at most 200 characters"
        )
    try:
        rx = re.compile(value)
    except re.error as err:
        raise ValueError("session_id_pattern is not a valid regex: %s" % err)
    if rx.groups < 1:
        raise ValueError("session_id_pattern needs a group around the id")
    return value


def _validate_prompt_subcommand(value, prompt_arg) -> Tuple[str, ...]:
    """``[launch] prompt_subcommand``: a word (``"chat"``) or a list of them,
    launch-args rules; only meaningful with a ``prompt_arg`` (it is put on the
    launch that carries the prompt), so it is refused without one."""
    if isinstance(value, str):
        value = [value] if value.strip() else []
    words = validate_launch_args(value)
    if words and not prompt_arg:
        raise ValueError("prompt_subcommand needs a prompt_arg")
    for w in words:
        if w.startswith("-"):
            raise ValueError("prompt_subcommand %r is a flag, not a word" % w)
    return words


def _validate_model_args(value) -> Tuple[str, ...]:
    """``[launch] model_args``: launch-args rules, plus at least one token must
    carry ``{model}`` (a template that never names the model would start every
    session on the same fixed flag)."""
    args = validate_launch_args(value)
    if args and not any("{model}" in a for a in args):
        raise ValueError("model_args must contain {model}")
    return args


#: POSIX bracket classes ``grep -E`` knows, as Python ``re`` spells them
#: inside a bracket expression (``[[:alnum:]_-]`` → ``[a-zA-Z0-9_-]``).
_POSIX_CLASSES = {
    "alnum": "a-zA-Z0-9",
    "alpha": "a-zA-Z",
    "blank": " \\t",
    "digit": "0-9",
    "lower": "a-z",
    "upper": "A-Z",
    "space": "\\s",
    "xdigit": "0-9A-Fa-f",
    "punct": "!-/:-@\\[-`{-~",
    "graph": "!-~",
    "print": " -~",
}


def ready_regex(pattern: str):
    """``pattern`` (a ``[launch] ready_pattern``, an extended regex for
    ``grep -E``) compiled for Python, its POSIX classes translated; None when
    empty or unusable. Match it per screen line, as grep does."""
    if not pattern:
        return None
    src = re.sub(
        r"\[:([a-z]+):\]",
        lambda m: _POSIX_CLASSES.get(m.group(1), m.group(0)),
        pattern,
    )
    try:
        return re.compile(src)
    except re.error:
        return None


def ready_on_screen(pattern: str, screen: str) -> Optional[bool]:
    """Whether a line of ``screen`` matches ``ready_pattern`` (grep's
    per-line rule); None when there is no usable pattern."""
    rx = ready_regex(pattern)
    if rx is None:
        return None
    return any(rx.search(line) for line in (screen or "").splitlines())


def validate_ready_pattern(value) -> str:
    """``[launch] ready_pattern``: a string regex the generated shell seeder
    hands to ``grep -E`` inside double quotes, in a launcher that may itself
    sit in a single-quoted ``bash -c '…'``. So: at most 200 characters, no
    control characters, no single quote and no ``!`` (history expansion in an
    interactive shell); ``\\ " $ ` `` are escaped by the seeder. Must compile
    as a Python regex too (a cheap syntax check — POSIX classes like
    ``[[:space:]]`` pass). ``""`` / absent = none."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str):
        raise ValueError("ready_pattern must be a string")
    if len(value) > 200:
        raise ValueError("ready_pattern is longer than 200 characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("ready_pattern must not contain control characters")
    if "'" in value or "!" in value:
        raise ValueError("ready_pattern must not contain ' or !")
    # Compiled as the queue reads it: POSIX classes translated first.
    if ready_regex(value) is None:
        raise ValueError("ready_pattern is not a valid regex")
    return value


# --------------------------------------------------------------------------- #
# Start failures the bundled CLIs print when they cannot read their own files
# (backend.providers.start_failures). Each was SEEN, 2026-12-15, by running
# the real CLI with HOME on a scratch drive that answers every lookup with
# EIO (a FUSE mount inside a private user+mount namespace — no real file was
# touched): the text below is what it left on its screen.
# --------------------------------------------------------------------------- #
#: codex-cli 0.164.0 exits 1 with
#: "Error: exec-server protocol error: failed to read environment config
#: `~/.codex/environments.toml`: I/O error (os error 5)".
CODEX_START_FAILURES = (
    StartFailurePattern(
        name="config-read",
        pattern=r"^Error: [^\n]*`(?P<path>/[^`\n]+)`: [^\n]*\(os error (?P<errno>\d+)\)",
    ),
)
#: aider 0.86.2 prints its crash report ("# Uncaught OSError in pathlib.py
#: …", then "OSError: [Errno 5] Input/output error: '~/.aider/oauth-keys.env'")
#: and stays up on "Open a GitHub Issue …? (Y/n)".
AIDER_START_FAILURES = (
    StartFailurePattern(
        name="config-read",
        # It stays up on "Open a GitHub Issue …? (Y/n)": read on the live pane.
        on="dialog",
        pattern=(
            r"(?s)^# Uncaught OSError in .{0,3000}?"
            r"^OSError: \[Errno (?P<errno>\d+)\] [^\n]*?: '(?P<path>[^'\n]+)'"
        ),
    ),
)
#: opencode 1.17.15 (Bun) exits 1 with "EIO: i/o error, mkdir
#: '~/.local/share/opencode'" and the error's fields (path, syscall, errno,
#: code: "EIO") under it.
OPENCODE_START_FAILURES = (
    StartFailurePattern(
        name="data-dir",
        pattern=(
            r"^(?P<errno>E[A-Z]+): [^,\n]+, \w+ '(?P<path>[^'\n]+)'\n"
            r"(?:[^\n]*\n){0,8}?\s*code: \"(?P=errno)\""
        ),
    ),
)


# --------------------------------------------------------------------------- #
# Bundled providers. Flags are conservative defaults; some are marked TODO
# because the upstream CLIs change them — they are pure data and a user can
# override any of them with a TOML file (no code change).
# --------------------------------------------------------------------------- #
BUILTIN_CONFIGS: List[ProviderConfig] = [
    ProviderConfig(
        name="codex",
        tree_config=("config.toml", ".codex"),
        label="Codex",
        logo="codex.svg",
        start_failures=CODEX_START_FAILURES,
        program_aliases=("codex",),
        lacks=("question", "plan"),
        lack_words=(
            (
                "question",
                "MindFlock can't read Codex's questions as cards yet: they show "
                "as needs you, answer them in the session.",
            ),
            (
                "plan",
                "Plan first isn't available for Codex: its own plan mode shows "
                "as needs you, approve the plan in the session.",
            ),
        ),
        # Verified against codex-cli 0.142.5: `--full-auto` is gone; the
        # skip-all-prompts flag (parity with Claude's --dangerously-skip-
        # permissions) is --dangerously-bypass-approvals-and-sandbox, and it is
        # accepted as a global option BEFORE the `resume` subcommand.
        skip_perms_flag="--dangerously-bypass-approvals-and-sandbox",
        # Resume is a subcommand, not a flag: `codex [global] resume --last`.
        # GenericProvider appends this after the (skip-perms-decorated) binary,
        # yielding e.g. `codex --dangerously-... resume --last`, with a
        # relaunch-fresh fallback when there's no prior session to resume.
        resume_flag="resume --last",
        resume_fallback=True,
        # Verified: `codex resume <SESSION_ID>` resumes one specific session.
        resume_id_flag="resume {id}",
        # An npm/pnpm/bun-installed codex (0.164.0) opens "Update available"
        # with "1. Update now (runs `npm install -g @openai/codex`)"
        # preselected and "enter continue" — a typed Enter installs. This
        # config key turns the startup check off (verified live: the picker
        # shows without it, never with it). Any `-c` runs codex without its
        # shared background server; the MindFlock MCP attach is already a
        # `-c`, so attached sessions were already in that mode.
        no_update_args=("-c", "check_for_update_on_startup=false"),
        # Codex takes the initial prompt as a bare positional argument
        # (`codex "explain this repo"`), so a session created with a prompt
        # seeds it at launch instead of starting idle.
        prompt_arg="{prompt}",
        # `codex exec` — "Run Codex non-interactively" (from `codex --help`).
        # `--sandbox read-only` because this asks a QUESTION about the tree and
        # must not rewrite it, and `--skip-git-repo-check` because exec otherwise
        # refuses to run outside a git repo (a plain in-place session's dir).
        oneshot_args=(
            "exec",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "{prompt}",
        ),
        # Reasoning effort is a config key, not a flag: `-c
        # model_reasoning_effort=high` (verified against codex 0.146.0 — the
        # launch banner echoes "reasoning effort: <value>"). `minimal` is
        # deliberately absent from the ladder even though codex accepts it: the
        # API refuses it alongside the web_search tool codex enables by default
        # ("The following tools cannot be used with reasoning.effort 'minimal'"),
        # so offering it would be offering a start that 400s. `xhigh` is
        # accepted and was confirmed end-to-end against gpt-5.5.
        effort_args=("-c", "model_reasoning_effort={level}"),
        effort_levels=("low", "medium", "high", "xhigh"),
        idle_pattern="",  # unknown -> never auto-confirm spuriously
        # The folder-trust gate a fresh worktree opens on (every MindFlock
        # session is one). ≤ 0.146 asks "Do you trust the contents of this
        # directory?" over "› 1. Yes, continue"; 0.164 (verified live) asks
        # "Trust this folder? Codex can read, edit, and run files here, …" over
        # "› 1. Trust and continue" — the cursor line is matched too, since
        # the question can wrap at narrow widths. Without these a Codex session sat
        # on "Needs you" until a person pressed Enter. The accepting option is
        # preselected; CodexProvider.trust_prompt also names it (accept_words)
        # so a moved cursor is walked back before Enter.
        trust_patterns=(
            "Do you trust the contents of this directory?",
            "Trust this folder? Codex can",
            "› 1. Trust and continue",
        ),
        trust_keystroke="enter",
        # Activity classification, verified against the codex-cli 0.142.5 binary
        # (strings in the TUI): a live turn renders "Working (12s • Esc to
        # interrupt)" on the status header for its whole duration — the same
        # version-stable proof-of-work Claude's "esc to interrupt" hint gives.
        working_patterns=(r"(?i)esc to interrupt",),
        # Approval / question dialogs (exact strings from the 0.142.5 approval
        # widget and the request-user-input feature) — the agent has paused for
        # a human decision -> the UI's 'clarify' state.
        waiting_patterns=(
            r"Would you like to run the following command\?",
            r"Would you like to make the following edits\?",
            r"Would you like to grant these permissions\?",
            "Yes, just this once",
            "No, and tell Codex what to do differently",
            "Yes, provide the requested info",
            # codex 0.180 (strings in its package, 2026-12-30): the question
            # form's answer line, and the plan-mode approval "Implement this
            # plan?" — a typed Enter accepts the plan, so it is a human's
            # decision. Not yet read as a card (no golden screen).
            r"Type your answer \(optional\)",
            r"Implement this plan\?",
            "No, stay in Plan mode",
            # The self-update picker ("Update available · a → b" over
            # Update now / Skip / Skip until next version): a human decision
            # too, and one a typed Enter must never make (it did, once).
            r"Update available · ",
        ),
        # Codex ships a first-class hooks engine whose config shape and payload
        # field names (`session_id`, `hook_event_name`, `cwd`) match Claude
        # Code's settings hooks exactly, discoverable per-repo at
        # `<repo>/.codex/hooks.json`. MindFlock installs the same per-session
        # {state, ts} marker hooks it uses for Claude, giving Codex an
        # authoritative activity signal that supersedes the pane regexes above
        # (kept only as a fallback for older codex builds without hooks). The
        # dedicated PermissionRequest event -> clarify is cleaner than Claude's
        # Notification path (no idle-timeout notification to filter out); Codex
        # has no Notification/SessionEnd event, so Stop covers turn/session end.
        activity_hooks_file=".codex/hooks.json",
        activity_hook_events=(
            ("Stop", "idle"),
            ("UserPromptSubmit", "working"),
            ("PreToolUse", "working"),
            ("PostToolUse", "working"),
            ("PermissionRequest", "clarify"),
        ),
        # The tool-feed guard rides Codex's Pre/Post events so the map lights up
        # and breaches register, but red_zone_guard stays False: MindFlock does
        # not manage Codex's repo-local hook-trust hash, so the deny is not
        # guaranteed to fire — Codex is detect-only.
        red_zone_guard=False,
        tool_hook_events=(
            ("PreToolUse", "pre"),
            ("PostToolUse", "post"),
        ),
        # ChatGPT-plan Codex limits: a rolling window plus a weekly/monthly cap.
        # Live window %/reset is implemented in providers/codex_usage_api.py and
        # wired via CodexProvider.usage_live(): the CLI records `rate_limits`
        # snapshots (used_percent, resets_at per window) in its session rollout
        # files under ~/.codex/sessions/**/*.jsonl with every turn — we parse the
        # newest file's last snapshot (no network). Token telemetry comes from the
        # same files' `token_count` events. The hours below are the fallback
        # window shape used only when no live snapshot exists yet.
        usage_window_kind="rolling",
        usage_window_hours=5.0,
        usage_window_weekly_hours=168.0,
        usage_window_note="ChatGPT-plan limits: a rolling usage window plus a weekly cap.",
        usage_visible=True,
        # Codex stores its ChatGPT/API auth in ~/.codex/auth.json; `codex login`
        # opens the browser OAuth flow (an OPENAI_API_KEY also authenticates it).
        auth_files=("~/.codex/auth.json",),
        auth_env=("OPENAI_API_KEY",),
        login_command="codex login",
        # OpenAI's native installer (POSIX sh, no Node, lands in ~/.local/bin).
        # Non-interactive so it never asks "Start Codex now?" inside the
        # one-shot install script.
        install_hint=(
            "curl -fsSL https://chatgpt.com/codex/install.sh"
            " | CODEX_NON_INTERACTIVE=1 sh"
        ),
        # Peer shared sessions: the API + ChatGPT-login hosts, CODEX_HOME
        # pointed into the sandbox home. auth.json is never copied: its
        # ChatGPT tokens renew and the refresh token rotates, so a copy that
        # renewed would sign codex out here. Only a saved API key is written
        # into a fresh auth.json. The MCP attach is CodexProvider.peer_mcp_args
        # (a -c inline table).
        sandbox_egress=("api.openai.com", "chatgpt.com", "auth.openai.com"),
        sandbox_config_env="CODEX_HOME",
        sandbox_config_dir=".codex",
        sandbox_seed_files=("auth.json",),
        sandbox_seed_keep=(("auth.json", "OPENAI_API_KEY"),),
        sandbox_login_fix=(
            "Set OPENAI_API_KEY where MindFlock runs, then start the shared"
            " session again."
        ),
    ),
    ProviderConfig(
        name="antigravity",
        tree_config=(".agent", ".agents", ".gemini", ".antigravity"),
        label="Antigravity",
        logo="antigravity.png",
        program_aliases=("agy", "antigravity"),
        lacks=("plan", "mcp", "model"),
        command="agy",
        # Google's own bootstrapper (antigravity.google, verified 2026-11-03):
        # downloads, checksum-verifies and installs the native build into
        # ~/.local/bin/agy. Sign-in is agy's first interactive run.
        install_hint="curl -fsSL https://antigravity.google/cli/install.sh | bash",
        # Verified live against Antigravity CLI (agy) 1.0.16 — Google's
        # successor to Gemini CLI. Flags from `agy --help`: the skip-all-
        # permission-prompts flag matches Claude's spelling, and resume is
        # `--continue` (continue the most recent conversation).
        skip_perms_flag="--dangerously-skip-permissions",
        resume_flag="--continue",
        resume_fallback=True,
        # From `agy --help`: --conversation resumes a previous conversation by ID.
        resume_id_flag="--conversation {id}",
        # Seed a session's initial prompt: agy's --prompt-interactive runs the
        # prompt AND continues the interactive session (verified string-flag arity
        # against agy 1.1.3 — `flag needs an argument`). This is the interactive
        # counterpart to --print/--prompt, which are one-shot and would exit the
        # session. Parity with codex's positional {prompt} seeding.
        prompt_arg="--prompt-interactive {prompt}",
        # …and --print is that one-shot mode, which is what we want here (`agy
        # --help`: "Run a single prompt non-interactively and print the
        # response"). The two are easy to mix up — hence the separate field.
        oneshot_args=("--print", "{prompt}"),
        # From `agy --help`: "--effort  Reasoning effort for the current CLI
        # session (low|medium|high)". Three rungs, so a request for xhigh/max
        # clamps to high.
        effort_args=("--effort", "{level}"),
        effort_levels=("low", "medium", "high"),
        # The tool-permission dialog's question line ("Do you want to
        # proceed?" with a numbered Yes/always-allow/No list).
        idle_pattern="Do you want to proceed?",
        # Per-project trust gate; "Yes, I trust this folder" is preselected,
        # so a bare Enter accepts it.
        trust_patterns=("Do you trust the contents of this project?",),
        trust_keystroke="enter",
        # A live turn pins "esc to cancel" at the start of the footer line
        # (idle shows "? for shortcuts" there instead) — captured from a real
        # 1.0.16 session.
        working_patterns=(r"(?i)esc to cancel",),
        # Paused-for-the-human dialogs, captured live. Permission dialog:
        # header, question, and the always-allow option text. Clarifying
        # question: its "Question 1/1:" header and the option-menu hint line
        # ("↑/↓ Navigate · enter Select · esc Skip") — needed because the
        # footer keeps showing "esc to cancel" (a working pattern) while the
        # menu waits, which otherwise pins the pill on "running".
        waiting_patterns=(
            "Requesting permission for:",
            r"Do you want to proceed\?",
            "Yes, and always allow",
            r"Question \d+/\d+:",
            r"Navigate.+enter Select.+esc Skip",
            # Signed out (a first run, or an expired login): agy opens on its
            # login-method menu and holds the seeded task behind it — a
            # person's move (a Google sign-in in the browser), so Needs you,
            # not idle (captured live from agy 1.1.10 with no login).
            "You are currently not signed in",
            "Select login method:",
            # 1.4's file-access prompt ("File access" / "Read:" / the path /
            # "Allow access to this file?" over Yes/No), captured live — its
            # footer keeps "esc to cancel", so without this it read working.
            r"Allow access to .+\?",
        ),
        # Signed out: the login-method menu (captured live, agy 1.1.10).
        signed_out_patterns=(
            "You are currently not signed in",
            "Select login method:",
        ),
        # Its dialogs as data: the ">" numbered permission / question menus.
        dialog_layout="antigravity",
        # Plan-based Google quota: each model group (Gemini / Claude+GPT)
        # shares a WEEKLY limit. Real numbers come from a running agy's local
        # language server via AntigravityProvider.usage_live(); the rolling
        # shape below only marks the provider as windowed (plan) so that path
        # engages — the hours value is never shown.
        usage_window_kind="rolling",
        usage_window_hours=5.0,
        usage_window_note="Plan-based Google quota: Gemini and Claude+GPT model groups each share a weekly limit (read live from a running Antigravity session).",
        usage_visible=True,
        # agy authenticates through a Google sign-in on first run; there is no
        # separate login subcommand, so the one-click terminal just runs `agy`.
        login_command="agy",
        # agy is the Antigravity app's launcher; whether it answers --version
        # without opening a window is unverified, so it is never probed.
        version_args=(),
        # Peer shared sessions. agy has no MCP flag or env var: it reads
        # ~/.gemini/config/mcp_config.json, so ours is written into the
        # sandbox home at launch. Its login is a file once the keyring is
        # unreachable (as in the sandbox). Folder plugins (.agents/) can't be
        # switched off — the sandbox stays the boundary for those.
        sandbox_egress=(
            "cloudcode-pa.googleapis.com",
            "daily-cloudcode-pa.googleapis.com",
            "oauth2.googleapis.com",
            "antigravity-unleash.goog",
            "play.googleapis.com",
            "generativelanguage.googleapis.com",
        ),
        sandbox_config_dir=".gemini/antigravity-cli",
        sandbox_seed_files=("antigravity-oauth-token",),
        # A Google sign-in with no API-key mode: only the access token goes
        # in, never the refresh token, so the sandbox's login lasts until the
        # access token expires (about an hour) and a relaunch seeds a fresh one.
        sandbox_seed_keep=(
            ("antigravity-oauth-token", "access_token"),
            ("antigravity-oauth-token", "?token_type"),
            ("antigravity-oauth-token", "?expiry"),
        ),
        sandbox_seed_expiry=("antigravity-oauth-token", "expiry"),
        sandbox_login_fix=(
            "Run `agy` here once so its sign-in is fresh, then start the shared"
            " session again."
        ),
        sandbox_env=(("AGY_CLI_DISABLE_AUTO_UPDATE", "1"),),
        peer_mcp_home_file=(
            ".gemini/config/mcp_config.json",
            '{"mcpServers":{"{server}":{"command":{command_json},'
            '"args":{args_json},"env":{env_json}}}}',
        ),
    ),
    ProviderConfig(
        name="aider",
        tree_config=(
            ".aider.conf.yml",
            ".aider.model.settings.yml",
            ".aider.model.metadata.json",
            ".env",
        ),
        label="Aider",
        logo="aider.svg",
        start_failures=AIDER_START_FAILURES,
        program_aliases=("aider",),
        lacks=("question", "plan", "usage", "mcp"),
        skip_perms_flag="--yes-always",  # auto-confirm edits/commands
        # aider's chat-history restore is OPT-IN (--restore-chat-history default
        # off — verified against aider 0.86.2), so a bare resume would start with
        # NO prior context. Resume with the flag so an unnatural-death restart
        # replays the per-repo .aider.chat.history.md; harmless when there's no
        # history (just starts fresh), so no `|| fresh` fallback is needed.
        resume_flag="--restore-chat-history",
        resume_fallback=False,
        # Verified live against 0.86.2 and its source: on a version's first
        # run, --yes-always (the skip flag) answers "what's new?" with yes and
        # opens a BROWSER at the release notes; without it the question waits
        # for input, where the typed first prompt lands. --check-update would
        # answer "Run pip install?" the same way, upgrade aider and exit (not
        # provoked here: 0.86.2 was current). Both off on every launch.
        no_update_args=("--no-check-update", "--no-show-release-notes"),
        # Outside a git repo aider asks "No git repo found, create one to
        # track aider's changes (recommended)? (Y)es/(N)o" before its input
        # line, where the typed first prompt would land; a General session
        # wants no repo, so it starts with --no-git there.
        no_git_args=("--no-git",),
        # aider has no interactive prompt flag (--message / --message-file
        # answer once and exit), so its first prompt is typed in. Typed at the
        # first quiet second, aider 0.86.2 was still loading: the text landed
        # in the raw terminal and each line of a ticket went in as its own
        # turn (3 of 3 runs against a mock model). Waiting for its input line
        # — ">" alone, or "<mode>> " (ask>, architect>, multi>) — sent it as
        # one message (3 of 3).
        ready_pattern="^[[:alnum:]_-]*> ?$",
        idle_pattern="(Y)es/(N)o/(D)on't ask again",
        trust_patterns=("Open documentation url for more info",),
        trust_keystroke="d_enter",
        # aider prints the gate into its scrollback: once answered, the line
        # stays on screen above the banner. Only a gate on the live last lines
        # is answered (a wrapped question takes two).
        trust_tail_lines=3,
        # Its chat/input history and tags cache land in the work tree; ignored
        # through info/exclude, so aider's first-run "Add .aider* to
        # .gitignore?" question (which held every new session's task) is
        # never asked, and a Commit stop never commits them.
        git_excludes=(".aider*",),
        # aider 0.86.2 draws a WaitingSpinner for the whole model call:
        # base_coder.py names the MODEL ("Waiting for openai/gpt-4o"), not the
        # "Waiting for LLM" default in waiting.py, so the old literal never
        # matched a real turn — a quick one never read as working and an Agent
        # stop waited for it to start. The line is the 10-cell ░█ (or #=)
        # frame, then the text; the frame keeps prose saying "Waiting for…"
        # from reading as a live turn. Streaming after it keeps the pane
        # changing, which the hash layer already sees.
        working_patterns=(r"(?m)^[ ░█#=]{8,12} ?Waiting for \S",),
        # io.confirm_ask always renders " (Y)es/(N)o" (plus optional /(A)ll,
        # /(S)kip all, /(D)on't ask again suffixes) when paused on a question.
        # Anchored to the END of the screen: aider prints its questions into
        # the scrollback, so an ANSWERED one stays visible above the next ">"
        # prompt, and matched anywhere it read as Needs you for good. Every
        # confirm_ask ends "[Yes]: " / "[No]: " (aider 0.86.2 io.py); the
        # \s* inside covers a wrap through the default ("[Y\nes]:", w50).
        waiting_patterns=(r"\[\s*(?:Y\s*e\s*s|N\s*o)\s*\]:[ \t]*\S{0,6}\s*\Z",),
        # Its dialogs as data: the confirm_ask line, answered letter + Enter.
        dialog_layout="aider",
        # Its input box (tests/unit/data/input_box): aider 0.86: a ``────`` rule, then ``> `` (``ask> ``, ``architect> `` in
        # other chat modes) and what was typed; no placeholder.
        input_prompt=r"[\w-]*> ",
        # Uses YOUR provider API key — the upstream model API's rate limits
        # apply; MindFlock has no plan-level window to anchor.
        usage_window_kind="",
        usage_window_note="Runs on your own API key — the model API's rate limits apply; no MindFlock-managed window.",
        usage_visible=True,
        # aider has no login flow — it reads a provider API key from the
        # environment; any of these being set means it can talk to a model.
        auth_env=(
            "ANTHROPIC_API_KEY",
            "OPENAI_API_KEY",
            "GEMINI_API_KEY",
            "DEEPSEEK_API_KEY",
            "OPENROUTER_API_KEY",
        ),
        # ...or from its own config file: ~/.aider.conf.yml takes model,
        # api-key / openai-api-key and the API base (the keyless rig runs on
        # exactly that, and read as "not signed in").
        auth_files=("~/.aider.conf.yml",),
        # No oneshot_args on purpose: aider's non-interactive `--message` is an
        # EDITING run (it applies changes and auto-commits by default), so asking
        # it to write a commit message risks it writing the commit instead.
        # Aider's own installer (POSIX sh): it brings a private uv and installs
        # aider-chat as a uv tool, so neither PEP 668 nor a missing `python`
        # can stop it — where `python -m pip install` hit both.
        install_hint="curl -LsSf https://aider.chat/install.sh | sh",
    ),
    ProviderConfig(
        name="opencode",
        tree_config=("opencode.json", "opencode.jsonc", ".opencode"),
        label="OpenCode",
        logo="opencode.png",
        start_failures=OPENCODE_START_FAILURES,
        # opencode2 is the v2 build's second name for the same binary (npm
        # @opencode/cli maps both; the v2 installer adds an opencode2 wrapper).
        program_aliases=("opencode", "opencode2"),
        lacks=("plan", "usage", "mcp"),
        # Verified live against opencode 1.17.15: `--auto` auto-approves
        # permissions, `--continue` resumes the last session.
        skip_perms_flag="--auto",
        resume_flag="--continue",
        resume_fallback=True,
        # `-s, --session  session id to continue` (`opencode --help`,
        # 1.17.15). Used once a session id is recorded for the window; until
        # then the bulk --continue above.
        resume_id_flag="--session {id}",
        # The first prompt as an argument, not typed in (verified live against
        # 1.17.15 and a mock model: the TUI opens and sends it, multi-line, as
        # one message). `--prompt=` and not `--prompt <text>`: its argument
        # parser read a ticket starting "- [ ]" as an option and exited.
        prompt_arg="--prompt={prompt}",
        # Typed in, the first Enter landed on its "Update Available … update
        # now?" dialog — it CONFIRMED the update and the prompt was lost. This
        # env keeps that dialog away (verified: absent with it, same run).
        no_update_env=(("OPENCODE_DISABLE_AUTOUPDATE", "true"),),
        idle_pattern="",
        trust_patterns=(),  # opens straight into the TUI
        trust_keystroke="enter",
        # A live turn pins "esc interrupt" on the footer status line (absent
        # at an idle prompt) — captured from a real 1.17.15 session.
        working_patterns=(r"(?i)esc\s+interrupt",),
        # Permission dialog title + options, from the TUI source bundled in
        # the 1.17.15 binary; the "Always allow" step "Allow always" opens
        # (Confirm / Cancel), and the question tool's footer — both captured
        # live from 1.17.15.
        waiting_patterns=(
            "Permission required",
            "Allow once",
            "Allow always",
            "△ Always allow",
            r"↑↓ select\s+enter \w+\s+esc dismiss",
        ),
        # Its dialogs as data: the permission buttons and the question tool.
        dialog_layout="opencode",
        # The footer shows a climbing context tally during a turn, e.g.
        # "10.2K (5%)" — any increase is proof of work.
        progress_pattern=r"([\d.,]+\s*[kKmM]?)\s*\(\d+%\)",
        # `opencode run [message..]` — "run opencode with a message" (non-TUI).
        oneshot_args=("run", "{prompt}"),
        usage_window_kind="",
        usage_window_note="Bring-your-own provider keys/plans; no MindFlock-managed window.",
        # `opencode auth login` writes auth.json; a provider set up in its own
        # config (apiKey/baseURL, e.g. a local server) or a key in the env
        # works without it — both read as "not signed in" before.
        auth_files=(
            "~/.local/share/opencode/auth.json",
            "~/.config/opencode/opencode.json",
            "~/.config/opencode/opencode.jsonc",
        ),
        auth_env=(
            "ANTHROPIC_API_KEY",
            "OPENAI_API_KEY",
            "GEMINI_API_KEY",
            "OPENROUTER_API_KEY",
        ),
        login_command="opencode auth login",
        # The official installer is bash (arrays, [[ ]]), so `| bash`; it puts
        # the binary in ~/.opencode/bin, which pathenv knows about.
        install_hint="curl -fsSL https://opencode.ai/install | bash",
        # Peer shared sessions. The MCP goes in through OPENCODE_CONFIG_CONTENT
        # (schema key `environment`, not `env`), and DISABLE_PROJECT_CONFIG
        # keeps a planted opencode.json / .opencode/ plugin in the shared folder
        # from loading; Claude Code's own files are off too. Hosts: Zen + the
        # model catalogue + the common provider APIs its login may point at.
        sandbox_egress=(
            "opencode.ai",
            "api.opencode.ai",
            "models.dev",
            "api.anthropic.com",
            "api.openai.com",
            "generativelanguage.googleapis.com",
            "openrouter.ai",
        ),
        sandbox_config_dir=".local/share/opencode",
        sandbox_seed_files=("auth.json",),
        # Only the API-key entries of auth.json; an OAuth entry (a plan
        # sign-in) renews and is left out.
        sandbox_seed_keep=(("auth.json", "*[type=api]"),),
        sandbox_login_fix=(
            "Add an API key with `opencode auth login`, or set"
            " ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY or"
            " OPENROUTER_API_KEY where MindFlock runs, then start the shared"
            " session again."
        ),
        sandbox_env=(
            ("OPENCODE_DISABLE_PROJECT_CONFIG", "1"),
            ("OPENCODE_DISABLE_CLAUDE_CODE", "1"),
            ("OPENCODE_DISABLE_AUTOUPDATE", "1"),
        ),
        peer_mcp_env=(
            (
                "OPENCODE_CONFIG_CONTENT",
                '{"$schema":"https://opencode.ai/config.json","mcp":{"{server}":'
                '{"type":"local","command":{argv_json},"environment":{env_json},'
                '"enabled":true}}}',
            ),
        ),
    ),
    ProviderConfig(
        name="cline",
        tree_config=(".clinerules", ".cline"),
        label="Cline",
        logo="cline.png",
        program_aliases=("cline",),
        lacks=("resume", "plan", "wake", "usage", "mcp"),
        # `cline -i` opens the interactive TUI (cline 3.0.38); the bare CLI
        # defaults to one-shot act mode. Tool auto-approve defaults to ON
        # (`--auto-approve <boolean>`, default true, TUI included: cline
        # 3.0.77), so a session that should ask turns it off, and the
        # skip-permissions flag turns it back on after it (the later value
        # wins). Before, every cline session approved every tool by itself
        # and its permission card never showed.
        command="cline -i --auto-approve false",
        skip_perms_flag="--auto-approve true",
        # `-m, --model <model>` (cline 3.0.77 --help).
        model_args=("--model", "{model}"),
        # `cline -i -- <prompt>` opens the TUI and sends the prompt as one
        # message (verified live against 3.0.76 and a mock model), so the first
        # prompt is never typed into the ClinePass promo below. The `--` keeps
        # a ticket starting with "-" from being read as an option.
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="",  # resume needs --id <session-id>; relaunch fresh
        resume_fallback=False,
        idle_pattern="",
        # First launch (cline 3.0.74) opens a "Try ClinePass" promo over the
        # input: "Press Enter to open, any other key to close". The typed task
        # vanished into it (its first key closed the popup, the rest went
        # nowhere) and Enter opens a browser — so it is a gate, closed with
        # Escape. cline records it as shown and never asks again.
        trust_patterns=("Press Enter to open, any other key to close",),
        trust_keystroke="esc",
        # From the TUI source bundled in the 3.0.38 binary: the input hint
        # flips to "Esc cancels turn" while running, and the status line shows
        # "Thinking... (esc to cancel)".
        working_patterns=(
            "Esc cancels turn",
            r"Thinking\.\.\. \(esc to cancel\)",
        ),
        # Dialog titles from the same TUI source.
        waiting_patterns=(
            "Cline needs permission",
            "Cline is asking a question",
        ),
        # Its dialogs as data: tool approval (y/n) and ask_question choices.
        dialog_layout="cline",
        # The bare CLI (no -i) IS the one-shot mode — a positional prompt. Note
        # `-p` here is --plan, NOT print; auto-approve is on by default, so it is
        # turned OFF for a question that must not touch the tree.
        oneshot_args=("--auto-approve", "false", "{prompt}"),
        usage_window_kind="",
        usage_window_note="Cline account or bring-your-own key; no MindFlock-managed window.",
        # `cline auth` (3.0.74) opens its sign-in: a Cline account, ClinePass or
        # a provider key; it writes the provider login to providers.json.
        auth_files=("~/.cline/data/settings/providers.json",),
        login_command="cline auth",
        # npm is the only channel Cline publishes. A user prefix (no sudo, no
        # EACCES against a distro Node's root-owned one) whose bin dir is
        # ~/.local/bin; the doctor adds Node.js to the install plan first when
        # npm is missing (backend.doctor.check_node).
        install_hint="npm install -g --prefix ~/.local cline",
        # Peer shared sessions: CLINE_MCP_SETTINGS_PATH replaces its MCP
        # settings file with ours (read-only in the run dir); only the
        # providers in providers.json saved with an API key go in. An
        # allow-list on providers.json's schema (cline 3.0.76, read from its
        # package): each entry is {settings, updatedAt, tokenSource:
        # "manual" | "oauth" | "migration", default "manual"}, and the one
        # credential that renews itself is settings.auth (its refreshToken).
        # Kept: entries saved by hand or migrated (or with no tokenSource,
        # which cline reads as "manual") that have no settings.auth. A Cline
        # account or other OAuth sign-in, or any tokenSource added later, is
        # left out.
        sandbox_egress=(
            "api.cline.bot",
            "app.cline.bot",
            "api.anthropic.com",
            "api.openai.com",
            "generativelanguage.googleapis.com",
            "openrouter.ai",
        ),
        sandbox_config_env="CLINE_DIR",
        sandbox_config_dir=".cline",
        sandbox_seed_files=("data/settings/providers.json",),
        sandbox_seed_keep=(
            (
                "data/settings/providers.json",
                "providers.*[tokenSource=manual][!settings.auth]",
            ),
            (
                "data/settings/providers.json",
                "providers.*[tokenSource=migration][!settings.auth]",
            ),
            (
                "data/settings/providers.json",
                "providers.*[!tokenSource][!settings.auth]",
            ),
            ("data/settings/providers.json", "?version"),
        ),
        sandbox_login_fix=(
            "Save a provider API key with `cline auth`, then start the shared"
            " session again."
        ),
        peer_mcp_env=(("CLINE_MCP_SETTINGS_PATH", "{config_file}"),),
        peer_mcp_file=(
            "cline-mcp.json",
            '{"mcpServers":{"{server}":{"command":{command_json},'
            '"args":{args_json},"env":{env_json}}}}',
        ),
    ),
    ProviderConfig(
        name="goose",
        tree_config=(".goose",),
        label="Goose",
        logo="goose.png",
        program_aliases=("goose",),
        lacks=("question", "plan", "usage"),
        # Interactive chat is the `session` subcommand (goose 1.41.0);
        # `goose session -r` resumes the most recent session, with a fresh
        # relaunch fallback. Permission mode is configured via GOOSE_MODE, not
        # a CLI flag: GOOSE_MODE=auto is its skip-all-prompts switch (auto /
        # approve / smart_approve / chat, goose 1.64.0). Without it a session
        # started with "skip permissions" still asked before every tool.
        command="goose session",
        skip_perms_flag="",
        skip_perms_env=(("GOOSE_MODE", "auto"),),
        resume_flag="-r",
        resume_fallback=True,
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        # The 1.41.0 binary renders "(Ctrl+C to interrupt)" next to the
        # thinking spinner for the whole live turn.
        working_patterns=(r"\(Ctrl\+C to interrupt\)",),
        # Tool-confirmation prompt strings from the same binary: "... call the
        # above tool, do you allow?" with an "Allow the tool call once" option.
        waiting_patterns=(
            r"do you allow\?",
            "Allow the tool call once",
        ),
        # Its dialogs as data: the tool-confirmation radio list.
        dialog_layout="goose",
        # Its input box (tests/unit/data/input_box): goose 1.41: a dim ``╌╌╌`` rule, then ``> `` with the dim placeholder
        # "Enter to send · Ctrl+J newline" while empty.
        input_prompt=r"> ",
        # `goose run -t <text>` executes one instruction and exits. NOT `goose
        # session run` — one-shot args hang off the executable, which is why they
        # are kept separate from `command`. `-q` (quiet, goose 1.41.0: "printing
        # only the model response to stdout"): without it stdout opens with the
        # session banner ("__( O)> ● new session · …"), and a reply without the
        # <commit> tags became a commit subject made of that banner.
        oneshot_args=("run", "-q", "-t", "{prompt}"),
        usage_window_kind="",
        usage_window_note="Bring-your-own provider keys; no MindFlock-managed window.",
        # `goose configure` sets up the provider + key interactively; it writes
        # GOOSE_PROVIDER into config.yaml (the key goes to the keyring). Env
        # alone works too (GOOSE_PROVIDER + the provider's key).
        login_command="goose configure",
        auth_files=("~/.config/goose/config.yaml",),
        auth_env=("GOOSE_PROVIDER",),
        # Block's installer is bash; CONFIGURE=false skips its interactive
        # `goose configure` (that is the login step, offered on its own).
        install_hint=(
            "curl -fsSL https://github.com/block/goose/releases/download/stable/"
            "download_cli.sh | CONFIGURE=false bash"
        ),
        # Peer shared sessions: --no-profile drops every configured extension
        # (so only ours loads), --with-builtin developer puts its shell/edit
        # tools back. The extension's env goes through env(1): goose filters
        # PYTHONPATH out of an extension's own env (verified, goose 1.41). Its keyring can't be reached in the sandbox, so secrets
        # come from secrets.yaml (GOOSE_DISABLE_KEYRING) next to config.yaml.
        sandbox_egress=(
            "api.anthropic.com",
            "api.openai.com",
            "generativelanguage.googleapis.com",
            "openrouter.ai",
        ),
        sandbox_config_dir=".config/goose",
        sandbox_seed_files=("config.yaml", "secrets.yaml"),
        # config.yaml holds the provider and model, no login. From
        # secrets.yaml only the API keys go in; any other secret (an OAuth
        # provider's tokens) stays behind.
        sandbox_seed_keep=(("secrets.yaml", "*_API_KEY"),),
        sandbox_login_fix=(
            "Save your provider's API key in secrets.yaml with"
            " `GOOSE_DISABLE_KEYRING=1 goose configure`, then start the shared"
            " session again."
        ),
        sandbox_env=(("GOOSE_DISABLE_KEYRING", "1"), ("GOOSE_TELEMETRY_OFF", "1")),
        peer_mcp_args=(
            "--no-profile",
            "--with-builtin",
            "developer",
            "--with-extension",
            "{argv_env_shell}",
        ),
        # Every session: the MindFlock MCP as one more stdio extension for this
        # launch (goose 1.41: "--with-extension: Add stdio extensions from full
        # commands with environment variables"), next to the user's own
        # extensions; env(1) again, since goose filters PYTHONPATH.
        mcp_args=("--with-extension", "{argv_env_shell}"),
    ),
    ProviderConfig(
        name="copilot",
        # Its docs (read 2026-12-26): repository settings in
        # .github/copilot/settings.json AND .claude/settings.json, hooks in
        # .github/hooks, MCP in .mcp.json or .github/mcp.json, LSP servers
        # in .github/lsp.json, custom agents in .github/agents.
        tree_config=(
            ".github/copilot",
            ".github/hooks",
            ".github/mcp.json",
            ".github/lsp.json",
            ".github/agents",
            ".github/extensions",
            ".copilot",
            ".claude",
            ".mcp.json",
            ".vscode/mcp.json",
        ),
        label="GitHub Copilot",
        logo="copilot.png",
        program_aliases=("copilot",),
        lacks=("plan", "usage"),
        # GitHub Copilot CLI (npm @github/copilot). Every flag below was read
        # off `copilot --help` of 1.0.105 and the screens captured from a live
        # run in a scratch tmux (2026-11-02).
        # `--yolo` = --allow-all-tools --allow-all-paths --allow-all-urls: the
        # skip-all-prompts parity with Claude's --dangerously-skip-permissions.
        skip_perms_flag="--yolo",
        # `--continue` resumes the most recent session; `--resume <id>` one
        # specific session (id, task id, prefix or exact name).
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # `-i <prompt>`: "Start interactive mode and automatically execute this
        # prompt" — the interactive counterpart of -p (which exits).
        prompt_arg="-i {prompt}",
        # `--model <model>` (copilot 1.0.129 --help): before, a session's
        # chosen model was dropped without a word.
        model_args=("--model", "{model}"),
        # One question, no files touched: -p is non-interactive and needs
        # --allow-all-tools, so its shell and write tools are denied (verified:
        # answers, leaves the tree as it was). -s prints only the answer.
        oneshot_args=(
            "-p",
            "{prompt}",
            "-s",
            "--allow-all-tools",
            "--deny-tool",
            "shell",
            "--deny-tool",
            "write",
        ),
        # `--reasoning-effort <none|minimal|low|medium|high|xhigh|max>`.
        effort_args=("--reasoning-effort", "{level}"),
        effort_levels=("low", "medium", "high", "xhigh", "max"),
        # Never auto-confirm: a session launched without --yolo (the default)
        # asks before each command / file write, and those are the human's.
        idle_pattern="",
        # The per-folder trust gate: "Do you trust the files in this folder?"
        # with "1. Yes" preselected, so a bare Enter accepts it.
        trust_patterns=("Do you trust the files in this folder?",),
        trust_keystroke="enter",
        # A live turn shows "○ Working · esc esc edit prompt" on the footer
        # (idle shows "/ commands · ? help" there instead).
        working_patterns=(r"(?i)\bWorking\b.{0,6}\besc\b",),
        # Paused for the human, captured live from 1.0.105 (2026-11-03,
        # tests/unit/data/dialogs/copilot_*): the tool approval ("Do you want
        # to run this command?" / "Do you want to create <path>?", a ❯ 1. Yes
        # menu, its "No, and tell Copilot what to do differently" option and
        # navigate footer) and the ask-user form ("Copilot needs information.",
        # its select footer). Neither is left in the scrollback once answered.
        waiting_patterns=(
            r"↑/↓ to navigate · enter to select · esc to cancel",
            r"No, and tell Copilot what to do differently",
            r"Copilot needs information\.",
            r"↑/↓ select · enter accept",
        ),
        # Its dialogs as data (providers/dialogs.py parse_copilot): the
        # approval menu's options and the question form's choices.
        dialog_layout="copilot",
        usage_window_kind="",
        usage_window_note="Copilot plan premium requests (AIC); no MindFlock-managed window.",
        # Auth: `copilot login` (browser / device flow); a token in
        # COPILOT_GITHUB_TOKEN, GH_TOKEN or GITHUB_TOKEN takes precedence
        # (`copilot help environment`). No auth_files: ~/.copilot/config.json
        # exists after ANY first run, signed in or not — CopilotProvider.
        # auth_evidence reads the account `copilot login` records in it.
        auth_env=("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"),
        login_command="copilot login",
        install_hint="npm install -g --prefix ~/.local @github/copilot",
    ),
    # ----------------------------------------------------------------------- #
    # Agent CLIs added from data alone (2026-12). Each flag below says where it
    # was checked: `--help` of the binary on the dev machine (version given),
    # the vendor's official docs, or — where the vendor documents nothing — a
    # public agent catalog, which is named as the only source. None of these
    # has [classify] pane patterns yet: those need captures from a live
    # session, so activity falls back to pane movement and no trust gate is
    # answered by keystroke (trust_patterns=() on purpose; where the CLI has a
    # flag that skips its trust gate, the command carries it).
    # ----------------------------------------------------------------------- #
    ProviderConfig(
        name="gemini",
        tree_config=(".gemini", ".env"),
        label="Gemini CLI",
        logo="gemini.png",
        program_aliases=("gemini",),
        lacks=("permission", "question", "plan", "usage", "mcp"),
        # `--skip-trust`: "Trust the current workspace for this session" (gemini
        # 0.62.0 --help) — every MindFlock session starts in a fresh worktree,
        # and an unanswered trust screen would swallow the seeded task. It is
        # session-only (no global trust file is written).
        command="gemini --skip-trust",
        # All from `gemini --help`, 0.62.0: --approval-mode yolo "auto-approve
        # all tools" (the docs mark -y/--yolo deprecated in its favour);
        # -i/--prompt-interactive "Execute the provided prompt and continue in
        # interactive mode"; -r/--resume "latest" or an index — and a session
        # UUID (geminicli.com/docs/cli/session-management); -m/--model.
        skip_perms_flag="--approval-mode yolo",
        prompt_arg="--prompt-interactive {prompt}",
        resume_flag="--resume latest",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id "Start a new session with a manually provided UUID"
        # (0.62.0 --help; source: refused when the id already exists, and
        # never combined with --resume).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        # One question, nothing touched: -p is headless, and --approval-mode
        # plan is "read-only mode" (0.62.0 --help). Appended to the executable,
        # so the trust skip is repeated here.
        oneshot_args=("--skip-trust", "--approval-mode", "plan", "-p", "{prompt}"),
        idle_pattern="",
        # The strings in the @google/gemini-cli 0.74.1 package (2026-12-30):
        # a live turn's loading line "(esc to cancel, 4s)"; the tool
        # confirmation ("Allow execution of: '…'?", "Apply this change?" over
        # Allow once / Allow for this session / "No, suggest changes (esc)")
        # and the plan approval "Ready to start implementation?". Only their
        # own option words are matched, never a question an agent might write.
        working_patterns=(r"\(esc to cancel, \d",),
        waiting_patterns=(
            r"Allow execution of",
            r"No, suggest changes \(esc\)",
            r"Allow for this session",
            r"Ready to start implementation\?",
        ),
        trust_patterns=(),
        trust_keystroke="enter",
        # The docs (2026-12): personal Google tiers moved to Antigravity CLI on
        # 2026-06-18; Gemini CLI serves Code Assist Standard/Enterprise and
        # paid API / Vertex keys.
        usage_window_note="Code Assist plan or a Gemini API / Vertex key; no MindFlock-managed window.",
        # Sign-in is the CLI's first run ("Sign in with Google", or /auth).
        login_command="gemini",
        # oauth_creds.json is where a Google sign-in lands (not in the official
        # docs — a public agent catalog and the CLI's own files); the key is
        # documented.
        auth_files=("~/.gemini/oauth_creds.json",),
        auth_env=("GEMINI_API_KEY",),
        # npm is the documented channel (README: npm install -g
        # @google/gemini-cli), into a user prefix like cline/copilot.
        install_hint="npm install -g --prefix ~/.local @google/gemini-cli",
    ),
    ProviderConfig(
        name="cursor",
        tree_config=(".cursor",),
        label="Cursor CLI",
        logo="cursor.png",
        # Only the agent binary: a bare `cursor` on PATH is the Cursor EDITOR's
        # launcher, which this provider must never claim.
        program_aliases=("cursor-agent",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="cursor-agent",
        # From `cursor-agent --help` (2026.01.09): -f/--force "Force allow
        # commands unless explicitly denied"; a positional [prompt...] "Initial
        # prompt for the agent"; --resume [chatId]; `resume` "Resume the latest
        # chat session"; --model. A public agent catalog passes --yolo and
        # --disable-auto-update, which this build rejects, so the older
        # spellings are used. Cursor CLI became Grok Build (2026-12:
        # cursor.com/docs/cli redirects to docs.grok.com); its 2.0 installer
        # creates `cursor-agent` and keeps `-f` and `resume` as aliases
        # (grok.com/product/build/changelog), so these flags carry over. The
        # `grok` provider covers its own binary.
        skip_perms_flag="--force",
        prompt_arg="{prompt}",
        resume_flag="resume",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        # No oneshot: -p "Has access to all tools, including write and bash".
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Cursor plan usage; no MindFlock-managed window.",
        login_command="cursor-agent login",
        # The CLI keeps its login in the system keychain; cli-config.json exists
        # signed in or not, so it is no evidence. An API key in the env is.
        auth_env=("CURSOR_API_KEY",),
        # cursor.com/cli now shows the Grok Build installer (it creates the
        # `cursor-agent` command when that name is free).
        install_hint="curl -fsSL https://x.ai/cli/unified/install.sh | bash",
    ),
    ProviderConfig(
        name="kiro",
        tree_config=(".kiro",),
        label="Kiro CLI",
        logo="kiro.png",
        # `kiro-cli` only: a bare `kiro` may be the Kiro IDE's launcher.
        program_aliases=("kiro-cli",),
        lacks=("seed", "activity", "permission", "question", "plan", "usage", "mcp"),
        # From `kiro-cli chat --help` (2.4.2): --tui "Use the new terminal UI";
        # -a/--trust-all-tools; -r/--resume (newest in this directory);
        # --resume-id <SESSION_ID>; --model. All are `chat` options, so they
        # follow the subcommand — which they do, since it is part of `command`.
        command="kiro-cli chat --tui",
        skip_perms_flag="--trust-all-tools",
        resume_flag="--resume",
        resume_fallback=True,
        resume_id_flag="--resume-id {id}",
        model_args=("--model", "{model}"),
        # `chat [INPUT]` takes "The first question to ask", but whether the
        # --tui front end consumes it is unverified (a public agent catalog
        # pastes it after start), so the task is typed in once the pane
        # settles.
        prompt_arg="",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Kiro plan credits; no MindFlock-managed window.",
        # `kiro-cli login` (listed by `kiro-cli --help-all`, 2.4.2).
        login_command="kiro-cli login",
        # kiro.dev/docs/getting-started/installation.
        install_hint="curl -fsSL https://cli.kiro.dev/install | bash",
    ),
    ProviderConfig(
        name="grok",
        label="Grok Build",
        logo="grok.png",
        program_aliases=("grok",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        # docs.grok.com/build/cli/reference: --always-approve "Auto-approve all
        # tool executions (alias --yolo)"; -c/--continue; -r/--resume [<ID>];
        # -m/--model; --effort (levels none…max, the GitHub user guide).
        skip_perms_flag="--always-approve",
        # A positional prompt after `--` (so `help`/`--version` stay the
        # prompt): from a public agent catalog only — the docs show `-p`
        # (headless) and the bare TUI, not a seeded interactive start.
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # -s/--session-id <UUID> "Use a specific UUID for a new session"
        # (docs.grok.com/build/cli/reference; features/sessions: it never
        # resumes an existing one).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        effort_args=("--effort", "{level}"),
        effort_levels=("low", "medium", "high", "xhigh", "max"),
        # docs.grok.com/build/settings/reference: "suppress auto-updater for
        # this process".
        no_update_env=(("GROK_DISABLE_AUTOUPDATER", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Grok / X plan or an xAI API key; no MindFlock-managed window.",
        # docs.grok.com/build/overview: `grok login` (browser; --device-auth on
        # a remote machine), or XAI_API_KEY.
        login_command="grok login",
        auth_env=("XAI_API_KEY",),
        install_hint="curl -fsSL https://x.ai/cli/unified/install.sh | bash",
    ),
    ProviderConfig(
        name="devin",
        label="Devin",
        logo="devin.png",
        program_aliases=("devin",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        # All from docs.devin.ai/cli/reference/commands: a positional prompt
        # starts the session with it (`devin -- your prompt`; -p is headless);
        # --permission-mode bypass (= dangerous); --respect-workspace-trust
        # false (skips the folder-trust check, default true); -c/--continue;
        # -r/--resume <id>; --model.
        skip_perms_flag="--permission-mode bypass --respect-workspace-trust false",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Devin plan usage; no MindFlock-managed window.",
        login_command="devin auth login",
        install_hint="curl -fsSL https://cli.devin.ai/install.sh | bash",
    ),
    ProviderConfig(
        name="droid",
        tree_config=(".factory",),
        label="Factory Droid",
        logo="droid.png",
        program_aliases=("droid",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        # docs.factory.com/reference/cli-reference: `droid "query"` "Start REPL
        # with initial prompt"; --resume [sessionId] "defaults to last
        # modified"; -m/--model. `--auto high` is in its general flag table
        # (low|medium|high); its interactive use is from a public agent
        # catalog.
        skip_perms_flag="--auto high",
        prompt_arg="{prompt}",
        resume_flag="--resume",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        # The documented switch (a public agent catalog's
        # DROID_DISABLE_AUTO_UPDATE is not in the docs).
        no_update_env=(("FACTORY_DROID_AUTO_UPDATE_ENABLED", "false"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Factory plan usage; no MindFlock-managed window.",
        # Sign-in is /login inside the CLI, or FACTORY_API_KEY.
        login_command="droid",
        auth_env=("FACTORY_API_KEY",),
        # Documented as `| sh`; bash runs a POSIX script just the same, and
        # only installers checked to be POSIX sh may go to sh.
        install_hint="curl -fsSL https://app.factory.ai/cli | bash",
    ),
    ProviderConfig(
        name="qoder",
        label="Qoder",
        logo="qoder.svg",
        # The documented binary is `qoder`; `qodercli` is the npm package's
        # (and older installs') name.
        program_aliases=("qoder", "qodercli"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="qoder",
        # docs.qoder.com/cli/cli-reference: -i/--prompt-interactive "Execute the
        # given prompt first, then enter interactive mode" (a bare positional
        # prompt runs NON-interactively there); --dangerously-skip-permissions
        # (= --permission-mode bypass_permissions); -c/--continue; -r/--resume
        # <id>; -m (model).
        skip_perms_flag="--dangerously-skip-permissions",
        prompt_arg="--prompt-interactive {prompt}",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id <uuid>: the docs disagree (sessions page: "specify a
        # session ID"; cli-reference: "resume"); the published 1.1.109 bundle
        # starts a NEW session under it and refuses one already in use.
        session_id_flag="--session-id {id}",
        model_args=("-m", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Qoder plan credits; no MindFlock-managed window.",
        # docs.qoder.com/cli/authentication: /login, or a personal token.
        login_command="qoder",
        auth_env=("QODER_PERSONAL_ACCESS_TOKEN",),
        install_hint="curl -fsSL https://qoder.com/install | bash",
    ),
    ProviderConfig(
        name="codebuddy",
        label="CodeBuddy Code",
        logo="codebuddy.svg",
        program_aliases=("codebuddy",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        # CodeBuddy Code's CLI reference (workbuddy.ai/docs/cli/cli-reference,
        # Tencent Cloud): `codebuddy "query"` "Start REPL with initial prompt";
        # --dangerously-skip-permissions "Skip most permission prompts" (the
        # page says it is not a full pass); -c/--continue; --resume <id>;
        # --model. No --effort flag is documented, so none is offered.
        skip_perms_flag="--dangerously-skip-permissions",
        prompt_arg="{prompt}",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id "Uses a specific session ID (must be a valid UUID)"
        # (workbuddy.ai/docs/cli/reference); the 2.190.0 bundle opens it or
        # creates a session under it.
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="CodeBuddy account usage; no MindFlock-managed window.",
        # The first launch opens its login menu (Tencent Cloud docs).
        login_command="codebuddy",
        install_hint="npm install -g --prefix ~/.local @tencent-ai/codebuddy-code",
    ),
    ProviderConfig(
        name="qwen",
        tree_config=(".qwen", ".env"),
        label="Qwen Code",
        logo="qwen.png",
        program_aliases=("qwen",),
        lacks=("permission", "question", "plan", "usage", "mcp"),
        # Qwen Code docs (qwenlm.github.io/qwen-code-docs): -i/--prompt-
        # interactive "Starts an interactive session with the provided prompt";
        # --approval-mode yolo; --continue; --resume [sessionId]; -m/--model.
        skip_perms_flag="--approval-mode yolo",
        prompt_arg="--prompt-interactive {prompt}",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id "Specify a session ID for this run": a UUID, refused
        # when it exists, never with --continue/--resume (QwenLM/qwen-code
        # source, packages/cli/src/config; not on the docs site).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        # The strings in the @qwen-code/qwen-code 0.35.0 package (2026-12-30):
        # a live turn's "(5s · 1.2k tokens · esc to cancel)"; the tool
        # confirmation ("Allow execution of: '…'?" over Yes, allow once / Yes,
        # allow always / "No, suggest changes (esc)") and the plan approval
        # ending "No, keep planning (esc)".
        working_patterns=(r"esc to cancel\)",),
        waiting_patterns=(
            r"Allow execution of",
            r"No, suggest changes \(esc\)",
            r"Yes, allow always",
            r"No, keep planning \(esc\)",
        ),
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Qwen OAuth plan or your own API key; no MindFlock-managed window.",
        # Sign-in is the /auth menu inside the CLI.
        login_command="qwen",
        # README: npm install -g @qwen-code/qwen-code (Node 22+).
        install_hint="npm install -g --prefix ~/.local @qwen-code/qwen-code",
    ),
    ProviderConfig(
        name="kimi",
        label="Kimi Code",
        logo="kimi.png",
        program_aliases=("kimi", "kimi-code"),
        lacks=(
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "usage",
            "mcp",
            "model",
        ),
        # Kimi Code CLI reference (kimi.com/code/docs/en/kimi-code-cli): no
        # interactive-with-prompt start (-p/--prompt "does not open the TUI"),
        # so the task is typed in once the pane settles. --auto is its "Never
        # Ask" mode (--yolo still asks on risky actions); --continue; --session
        # <id>.
        skip_perms_flag="--auto",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--session {id}",
        # The documented switch off its update preflight (env-vars page); the
        # legacy name is honoured too.
        no_update_env=(("KIMI_CODE_NO_AUTO_UPDATE", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Kimi Code plan usage; no MindFlock-managed window.",
        login_command="kimi login",
        install_hint="curl -fsSL https://code.kimi.com/kimi-code/install.sh | bash",
    ),
    ProviderConfig(
        name="minimax-code",
        label="MiniMax Code",
        program_aliases=("mcode", "minimax-code"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp", "model"),
        command="mcode",
        # github.com/MiniMax-AI/minimax-code README: `mcode "…"` opens the TUI
        # on the prompt; --continue. The `--` (a one-word prompt equal to a
        # subcommand would dispatch) is from a public agent catalog. No
        # skip-permissions flag is documented (modes switch with /permission).
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="MiniMax account usage; no MindFlock-managed window.",
        login_command="mcode login",
        install_hint="curl -fsSL https://filecdn.minimax.chat/public/install.sh | bash",
    ),
    # --- More agent CLIs, from a public agent catalog (2026-12) ----------- #
    # Registered after every agent above, so the "first installed agent"
    # fallback never changes. Each comment names where its flags come from;
    # "from a public agent catalog only" marks a flag no vendor doc confirmed.
    # Where a flag could not be confirmed it is left out rather than guessed: a
    # wrong flag makes a CLI exit at launch, a missing one only costs a prompt.
    # The CLIs without an interactive start-prompt argument get the task typed
    # in once the pane settles (the provisioned launcher's seeder).
    ProviderConfig(
        name="openclaude",
        tree_config=(".claude", ".mcp.json", ".openclaude"),
        label="OpenClaude",
        logo="openclaude.svg",
        program_aliases=("openclaude",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="openclaude",
        # github.com/Twigpine/openclaude (README, src/main.tsx): a positional
        # prompt opens the interactive session (-p/--print is the one-shot);
        # --dangerously-skip-permissions; -c/--continue; -r/--resume <id>;
        # --model. A Claude Code fork, so the prompt goes after `--` as Claude
        # Code's parser takes it (the `--` is not in openclaude's own docs).
        skip_perms_flag="--dangerously-skip-permissions",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id <uuid> "Use a specific session ID for the conversation"
        # (src/main.tsx; refused when already in use, as in Claude Code).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        # Its source reads Claude Code's own updater switch.
        no_update_env=(("DISABLE_AUTOUPDATER", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        # /provider inside the TUI picks a model provider and its key.
        login_command="openclaude",
        # The package moved from @gitlawb to @twigpine (npm deprecation notice).
        install_hint="npm install -g --prefix ~/.local @twigpine/openclaude",
    ),
    ProviderConfig(
        name="autohand",
        label="Autohand Code",
        logo="autohand.svg",
        # Not its `ah` / `agent` aliases: names that generic claim other CLIs.
        program_aliases=("autohand",),
        lacks=("seed", "activity", "permission", "question", "plan", "usage", "mcp"),
        command="autohand",
        # docs.autohand.ai CLI reference: a positional prompt or -p runs its
        # headless "command mode", so the task is typed in after start.
        # --unrestricted; -c/--continue; -r/--resume <id>; --model;
        # AUTOHAND_SKIP_UPDATE_CHECK=1.
        skip_perms_flag="--unrestricted",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        no_update_env=(("AUTOHAND_SKIP_UPDATE_CHECK", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Autohand account usage; no MindFlock-managed window.",
        login_command="autohand login",
        install_hint="curl -fsSL https://autohand.ai/install.sh | bash",
    ),
    ProviderConfig(
        name="ante",
        label="Ante",
        logo="ante.png",
        program_aliases=("ante",),
        lacks=(
            "resume",
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "wake",
            "usage",
            "mcp",
        ),
        command="ante",
        # docs.antigma.ai CLI reference: -p/--prompt runs one headless task and
        # exits and there is no positional prompt, so the task is typed in
        # after start. --yolo; -r/--resume <id> (a bare --resume opens a
        # picker and there is no continue-latest flag, so no bulk resume);
        # -m/--model.
        skip_perms_flag="--yolo",
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        # /providers inside (or `ante auth login <provider>`).
        login_command="ante",
        install_hint="curl -fsSL https://ante.run/install.sh | bash",
    ),
    ProviderConfig(
        name="mimo-code",
        label="MiMo Code",
        program_aliases=("mimo", "mimo-code"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="mimo",
        # mimo.xiaomi.com/mimocode cli-options (an OpenCode fork): the TUI's
        # --prompt, joined like opencode's (its parser reads a value starting
        # with "-" as a flag); -c/--continue; -s/--session <id>; -m/--model.
        # Skip-permissions in its documented env form (the flag is documented
        # for `run` only). Update checks are already off by default
        # (MIMOCODE_DISABLE_AUTOUPDATE defaults to true).
        prompt_arg="--prompt={prompt}",
        skip_perms_env=(("MIMOCODE_DANGEROUSLY_SKIP_PERMISSIONS", "1"),),
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--session {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="MiMo account usage; no MindFlock-managed window.",
        login_command="mimo auth login",
        install_hint="curl -fsSL https://mimo.xiaomi.com/install | bash",
    ),
    ProviderConfig(
        name="pi",
        label="Pi",
        logo="pi.svg",
        program_aliases=("pi",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="pi",
        # docs.pi.dev CLI: `pi [options] [--] [@files...] [messages...]`, a
        # message is the initial prompt and the TUI stays open (-p/--print is
        # the one-shot). No approval prompts, so no skip flag; -c/--continue;
        # --session <path|id>; --model; PI_SKIP_VERSION_CHECK.
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--session {id}",
        # --session-id <id> "Use the current directory's existing session with
        # the ID, creating it otherwise" (packages/coding-agent src/cli/args.ts).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        no_update_env=(("PI_SKIP_VERSION_CHECK", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        login_command="pi",  # then /login
        install_hint="npm install -g --prefix ~/.local @earendil-works/pi-coding-agent",
    ),
    ProviderConfig(
        name="omp",
        label="Oh My Pi",
        logo="omp.svg",
        program_aliases=("omp",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="omp",
        # github.com/can1357/oh-my-pi docs/cli-reference (a pi fork): `omp
        # [command] [flags] [messages...]`, the first message is the initial
        # prompt (-p is the one-shot). The `--` that keeps a prompt from being
        # read as a command is pi's; omp's docs do not show it. --yolo;
        # -c/--continue; --resume <id|path>; --model.
        skip_perms_flag="--yolo",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # --session-id <uuid>: open that session, or "start a new session under
        # it when none exists, so a launcher can pass the same ID every time"
        # (docs/cli-reference; a lowercase UUID).
        session_id_flag="--session-id {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        login_command="omp login",
        install_hint="curl -fsSL https://omp.sh/install | bash",
    ),
    ProviderConfig(
        name="prime-agent",
        label="Prime Agent",
        logo="prime-agent.png",
        program_aliases=("prime-agent",),
        lacks=(
            "resume",
            "activity",
            "permission",
            "question",
            "plan",
            "wake",
            "usage",
            "mcp",
            "model",
        ),
        command="prime-agent",
        # github.com/PrimeIntellect-ai/prime-agent README: run from the
        # project; --resume <path|id>; /login on first launch. The prompt after
        # `--` is from a public agent catalog only (the docs show a positional
        # prompt only with --autonomous). No skip or model flag documented.
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_id_flag="--resume {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Prime Intellect account usage; no MindFlock-managed window.",
        login_command="prime-agent",
        install_hint="curl -fsSL https://app.primeintellect.ai/prime-agent/install.sh | bash",
    ),
    ProviderConfig(
        name="qoder-cn",
        label="Qoder CN",
        logo="qoder-cn.svg",
        # The China build of Qoder CLI: its own binary, installer, account and
        # token, so its own provider rather than an alias of `qoder`. `qodercn`
        # is from a public agent catalog only.
        program_aliases=("qoderclicn", "qodercn", "qoder-cn"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp", "model"),
        command="qoderclicn",
        # help.aliyun.com qodercli-cn docs: --dangerously-skip-permissions; -c
        # (continue); -r <id>; /login; QODERCN_PERSONAL_ACCESS_TOKEN.
        # -i/--prompt-interactive is in the global Qoder docs and in a public
        # agent catalog for this build, not in the China docs.
        skip_perms_flag="--dangerously-skip-permissions",
        prompt_arg="--prompt-interactive {prompt}",
        resume_flag="-c",
        resume_fallback=True,
        resume_id_flag="-r {id}",
        # --session-id (docs.qoder.cn/cli/sessions); the 1.1.109 bundle shares
        # qoder's logic: a new session under that UUID.
        session_id_flag="--session-id {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Qoder CN plan credits; no MindFlock-managed window.",
        login_command="qoderclicn",
        auth_env=("QODERCN_PERSONAL_ACCESS_TOKEN",),
        install_hint="curl -fsSL https://qoder.com.cn/install | bash",
    ),
    ProviderConfig(
        name="amp",
        tree_config=(".amp", ".vscode/settings.json"),
        label="Amp",
        logo="amp.png",
        program_aliases=("amp",),
        lacks=(
            "resume",
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "wake",
            "usage",
            "mcp",
            "model",
        ),
        command="amp",
        # ampcode.com/docs/cli: no interactive start-prompt argument
        # (-x/--execute runs once and exits; piped stdin would cost the pane
        # its terminal), so the task is typed in after start. No skip flag:
        # the docs call --dangerously-allow-all a former flag whose behaviour
        # is now the default. Threads resume with the `amp threads continue
        # <id>` subcommand and there is no continue-latest flag, so no resume.
        no_update_env=(("AMP_SKIP_UPDATE_CHECK", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Amp credits; no MindFlock-managed window.",
        login_command="amp login",
        auth_env=("AMP_API_KEY",),
        install_hint="curl -fsSL https://ampcode.com/install.sh | bash",
    ),
    ProviderConfig(
        name="auggie",
        tree_config=(".augment",),
        label="Auggie",
        logo="auggie.svg",
        program_aliases=("auggie",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="auggie",
        # docs.augmentcode.com/cli/reference: `auggie "<instruction>"` gives
        # an initial instruction in interactive mode (--print is the
        # one-shot); the `--` before it is the usual end-of-options mark, not
        # in its docs. No skip-all flag (permissions are per tool);
        # -c/--continue; --model; AUGMENT_DISABLE_AUTO_UPDATE.
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        # --session <path|id-prefix> resumes one (docs cli/reference). Its
        # files: ~/.augment/sessions-v2/--<cwd without its leading /, with
        # / \ : as ->--/<id>.jsonl — read in the published 1.2.3 bundle, not
        # in the docs.
        resume_id_flag="--session {id}",
        session_glob="~/.augment/sessions-v2/--{cwd_slug}--/*.jsonl",
        model_args=("--model", "{model}"),
        no_update_env=(("AUGMENT_DISABLE_AUTO_UPDATE", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Augment plan credits; no MindFlock-managed window.",
        login_command="auggie auth login",
        install_hint="npm install -g --prefix ~/.local @augmentcode/auggie",
    ),
    ProviderConfig(
        name="kilo",
        tree_config=(
            ".kilocode",
            ".kilo",
            "kilo.json",
            "kilo.jsonc",
            "opencode.json",
            "opencode.jsonc",
            ".opencode",
        ),
        label="Kilo Code",
        logo="kilo.svg",
        program_aliases=("kilo",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="kilo",
        # kilo.ai/docs CLI reference (an OpenCode fork): the TUI takes
        # --prompt, joined like opencode's; --auto approves what is not
        # explicitly denied; -c/--continue; -s/--session <id>; -m/--model.
        skip_perms_flag="--auto",
        prompt_arg="--prompt={prompt}",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--session {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Kilo credits or your own key; no MindFlock-managed window.",
        login_command="kilo auth login",
        install_hint="curl -fsSL https://kilo.ai/cli/install | bash",
    ),
    ProviderConfig(
        name="crush",
        tree_config=("crush.json", ".crush.json", ".crush"),
        label="Crush",
        logo="crush.png",
        program_aliases=("crush",),
        lacks=(
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "usage",
            "mcp",
            "model",
        ),
        command="crush",
        # github.com/charmbracelet/crush + crush.charm.land CLI reference: the
        # TUI has no start-prompt argument (`crush run` is the one-shot; the
        # root --prompt replaces a system prompt), so the task is typed in
        # after start. -y/--yolo; -C/--continue; -s/--session <id>.
        skip_perms_flag="--yolo",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--session {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        # Its model picker (ctrl+l) takes the provider key.
        login_command="crush",
        install_hint="npm install -g --prefix ~/.local @charmland/crush",
    ),
    ProviderConfig(
        name="freebuff",
        label="Freebuff",
        logo="freebuff.png",
        # Codebuff shut down on 2026-12-01 (the codebuff 1.0.689 npm README):
        # `codebuff` now only offers to start Freebuff, its free replacement,
        # so a session asking for codebuff runs freebuff.
        program_aliases=("freebuff", "codebuff"),
        lacks=(
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "usage",
            "mcp",
            "model",
        ),
        command="freebuff",
        # github.com/CodebuffAI/freebuff (cli-args): the only positional is a
        # command (login, doctor, /import), so the task is typed in after
        # start. --continue [id] continues the last conversation or the one
        # named. No skip-permissions or model flag (/model inside).
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--continue {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Freebuff is free (ad-supported); no MindFlock-managed window.",
        login_command="freebuff login",
        install_hint="npm install -g --prefix ~/.local freebuff",
    ),
    ProviderConfig(
        name="continue",
        tree_config=(".continue",),
        label="Continue CLI",
        logo="continue.png",
        program_aliases=("cn", "continue"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp", "model"),
        command="cn",
        # Continue CLI README (continuedev/continue extensions/cli) and
        # docs.continue.dev/cli: `cn [prompt]`, "Optional prompt to start with"
        # (-p is the headless one-shot); --auto allows all tools (a public
        # agent catalog's `--allow "*"` wildcard is not documented); --resume
        # continues the most recent session. --model adds a model to the config
        # rather than picking one, so no model_args.
        skip_perms_flag="--auto",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--resume",
        resume_fallback=True,
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Continue account or your own key; no MindFlock-managed window.",
        login_command="cn login",
        install_hint="npm install -g --prefix ~/.local @continuedev/cli",
    ),
    ProviderConfig(
        name="mistral-vibe",
        label="Mistral Vibe",
        logo="mistral-vibe.png",
        program_aliases=("vibe", "mistral-vibe"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="vibe",
        # docs.mistral.ai/vibe and the mistralai/mistral-vibe README: `vibe
        # "…"` opens the chat on that prompt (-p/--prompt is the one-shot);
        # --auto-approve (a public agent catalog's `--agent auto-approve` is
        # not documented); -c/--continue; --resume <id>; --model. The `--` is
        # the usual end-of-options mark, not in its docs.
        skip_perms_flag="--auto-approve",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Mistral plan or API usage; no MindFlock-managed window.",
        login_command="vibe --setup",
        auth_env=("MISTRAL_API_KEY",),
        install_hint="curl -LsSf https://mistral.ai/vibe/install.sh | bash",
    ),
    ProviderConfig(
        name="rovo",
        label="Rovo Dev",
        # `acli` is Atlassian's whole CLI; Rovo Dev is its `rovodev` command.
        program_aliases=("acli", "rovo"),
        lacks=(
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "usage",
            "mcp",
            "model",
        ),
        command="acli rovodev run",
        # support.atlassian.com Rovo Dev CLI commands: `acli rovodev run` is
        # interactive, an instruction after it runs once non-interactively,
        # so the task is typed in after start. --yolo; --restore (newest in
        # this workspace) / --restore <id>.
        skip_perms_flag="--yolo",
        resume_flag="--restore",
        resume_fallback=True,
        resume_id_flag="--restore {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Atlassian Rovo credits; no MindFlock-managed window.",
        login_command="acli rovodev auth login",
        # No install hint: acli ships through apt/yum repositories (sudo) or a
        # bare binary download (developer.atlassian.com/cloud/acli).
    ),
    ProviderConfig(
        name="hermes",
        label="Hermes Agent",
        logo="hermes.png",
        program_aliases=("hermes",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="hermes --tui",
        # hermesagent.com CLI reference: bare `hermes` is the classic REPL,
        # --tui the full-screen one; --yolo; -c/--continue; -r/--resume <id>;
        # -m/--model. A task starts it as `hermes chat --tui --query=<p>`
        # (NousResearch/hermes-agent source, hermes_cli/_parser.py: -q/--query
        # exists on `chat` only, and bare `hermes` runs the same cmd_chat;
        # the shared flags parse before or after `chat`). With --tui the
        # query is the first turn and the TUI stays open. Resumes stay
        # `hermes --tui …`.
        prompt_arg="--query={prompt}",
        prompt_subcommand=("chat",),
        skip_perms_flag="--yolo",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        # From a public agent catalog only: a bare --version checks for updates
        # online.
        version_args=(),
        # `hermes model` picks a provider and signs in to it.
        login_command="hermes model",
        install_hint="curl -fsSL https://hermes-agent.nousresearch.com/install.sh | bash",
    ),
    ProviderConfig(
        name="openclaw",
        label="OpenClaw",
        logo="openclaw.svg",
        program_aliases=("openclaw",),
        lacks=(
            "resume",
            "activity",
            "permission",
            "question",
            "plan",
            "wake",
            "usage",
            "mcp",
            "model",
        ),
        command="openclaw tui",
        # docs.openclaw.ai/cli/tui: a personal-assistant gateway whose `tui`
        # connects to the running Gateway; --message "sends an initial message
        # after connecting" and stays interactive (joined with `=` so a value
        # starting with "-" stays the value). No skip flag (its approval
        # gates always apply), no resume flag (`openclaw resume` is a picker
        # subcommand), no model flag.
        prompt_arg="--message={prompt}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        login_command="openclaw onboard --install-daemon",
        install_hint="curl -fsSL https://openclaw.ai/install.sh | bash",
    ),
    ProviderConfig(
        name="muse",
        label="Muse Code",
        program_aliases=("muse",),
        lacks=("seed", "activity", "permission", "question", "plan", "usage", "mcp"),
        command="muse --trust-workspace",
        # dev.meta.ai/docs/muse-code (configuration, permissions, changelog):
        # --trust-workspace skips the first-run trust question; the TUI has no
        # start-prompt argument (`muse exec` is the one-shot), so the task is
        # typed in after start. --yolo; --continue (changelog); --model.
        skip_perms_flag="--yolo",
        resume_flag="--continue",
        resume_fallback=True,
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Meta AI account usage; no MindFlock-managed window.",
        # Browser sign-in on first run (or /login inside).
        login_command="muse",
        auth_env=("META_API_KEY",),
        install_hint="curl -fsSL https://dev.meta.ai/install.sh | bash",
    ),
    ProviderConfig(
        name="dsh",
        label="DeepSeek Harness",
        logo="dsh.png",
        # DeepSeek Harness: `dsh` (@deepseek-ai/dsh) is the engine; its TUI
        # `dsh-tui` / `dst` is a community package (ccch1mneyyy/dsh-TUI) that
        # runs it, so a session runs the TUI and counts `dsh` as the agent.
        program_aliases=("dsh-tui", "dst", "dsh"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp", "model"),
        command="dsh-tui .",
        # dsh-TUI docs/cli: `[path|url]` opens a workspace (with none, a first
        # launch shows its session browser, from a public agent catalog); the
        # arguments after `--` are a startup prompt, submitted once the session
        # is ready; --continue / --resume <id>. Skip-permissions is the
        # engine's DSH_PERMISSION_MODE (deepseek-harness CLI reference).
        prompt_arg="{prompt}",
        prompt_separator=True,
        skip_perms_env=(("DSH_PERMISSION_MODE", "danger-full-access"),),
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="DeepSeek API usage; no MindFlock-managed window.",
        # The Web UI's Settings → Models takes the key (or DEEPSEEK_API_KEY).
        login_command="dsh web",
        auth_env=("DEEPSEEK_API_KEY",),
        install_hint="npm install -g --prefix ~/.local @deepseek-ai/dsh @deepseek-harness-tui/dsh-tui",
    ),
    ProviderConfig(
        name="zcode",
        label="ZCode",
        logo="zcode.png",
        # It sets its process title to zcode-cli.
        program_aliases=("zcode", "zcode-cli"),
        lacks=(
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "usage",
            "mcp",
            "model",
        ),
        command="zcode",
        # github.com/zai-org/ZCode apps/zcode-cli/docs/usage: -p/--prompt is
        # the headless one-shot and a bare positional is not a prompt, so the
        # task is typed in after start. --mode yolo; -c/--continue; --resume
        # <id>; no model flag (the docs say to use /model).
        skip_perms_flag="--mode yolo",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Z.ai plan usage; no MindFlock-managed window.",
        login_command="zcode login",
        # No install hint: Z.ai ships it with the desktop app (zcode.z.ai) or
        # a release package, not a one-line installer.
    ),
    ProviderConfig(
        name="jcode",
        label="jcode",
        logo="jcode.png",
        program_aliases=("jcode",),
        lacks=(
            "resume",
            "seed",
            "activity",
            "permission",
            "question",
            "plan",
            "wake",
            "usage",
            "mcp",
        ),
        command="jcode",
        # jcode.sh/docs and github.com/1jehuang/jcode (src/cli/args.rs): no
        # start-prompt argument (`jcode run` is the one-shot), so the task is
        # typed in after start. No skip-permissions flag; --resume <id> (no
        # continue-latest flag); -m/--model; --no-update skips its update check.
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        no_update_args=("--no-update",),
        # One daemon per JCODE_RUNTIME_DIR: its own per session (as other
        # multi-pane tools do per pane). jcode creates the dir before binding
        # (source: server_lifecycle.rs try_acquire_spawn_lock, server.rs
        # Server::run); its longest socket name is jcode-debug.sock, so the
        # short prefix keeps the path inside the OS's ~104-byte socket limit.
        launch_env=(("JCODE_RUNTIME_DIR", "/tmp/mf-jcode-{session}"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Your own model provider's usage; no MindFlock-managed window.",
        login_command="jcode login",
        install_hint="curl -fsSL https://jcode.sh/install | bash",
    ),
    ProviderConfig(
        name="reasonix",
        label="Reasonix",
        logo="reasonix.svg",
        program_aliases=("reasonix",),
        lacks=("seed", "activity", "permission", "question", "plan", "usage", "mcp"),
        command="reasonix",
        # github.com/esengine/DeepSeek-Reasonix docs/CLI (an independent
        # DeepSeek client, unmaintained since 2026-11-12 at v2.61.0): bare
        # opens the TUI, -p/--print and `run` are headless; the docs imply a
        # quoted prompt opens the TUI on it but not that it is sent, so the
        # task is typed in after start. --yolo; -c/--continue; -r/--resume
        # <id>; --model.
        skip_perms_flag="--yolo",
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        # One file per session, named by its id (esengine/DeepSeek-Reasonix
        # source, contract/config/paths.go: projects/<abs path with / \ :
        # as ->/sessions/<id>.jsonl; -r takes that id).
        session_glob="~/.reasonix/projects/{cwd_dashed}/sessions/*.jsonl",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="DeepSeek API usage; no MindFlock-managed window.",
        login_command="reasonix setup",
        auth_env=("DEEPSEEK_API_KEY",),
        install_hint="npm install -g --prefix ~/.local reasonix",
    ),
    ProviderConfig(
        name="command-code",
        label="Command Code",
        logo="command-code.png",
        # Not its `cmd` alias, which is Windows' cmd.exe.
        program_aliases=("command-code",),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="command-code --trust",
        # commandcode.ai/docs/reference/cli: `cmd "message"` starts an
        # interactive session on it (-p is the one-shot); --trust skips the
        # first trust question; --yolo; -c/--continue; -r/--resume <id>;
        # -m/--model; COMMANDCODE_SKIP_UPDATES. The `--` is the usual
        # end-of-options mark, not in its docs.
        skip_perms_flag="--yolo",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--continue",
        resume_fallback=True,
        resume_id_flag="--resume {id}",
        model_args=("--model", "{model}"),
        no_update_env=(("COMMANDCODE_SKIP_UPDATES", "1"),),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="Command Code plan usage; no MindFlock-managed window.",
        login_command="command-code login",
        auth_env=("COMMAND_CODE_API_KEY",),
        install_hint="npm install -g --prefix ~/.local command-code",
    ),
    ProviderConfig(
        name="trae",
        label="TRAE CLI",
        logo="trae.png",
        # TRAE CN's CLI; ByteDance's unrelated open-source trae-agent installs
        # `trae-cli`, which is not claimed.
        program_aliases=("traecli", "trae"),
        lacks=("activity", "permission", "question", "plan", "usage", "mcp"),
        command="traecli",
        # docs.trae.cn/cli_command-line-parameters: `traecli "<prompt>"` opens
        # the TUI on that first task (`exec` is the one-shot); the `--` before
        # it is from a public agent catalog. --yolo; --resume[=id] resumes the
        # newest without an id (-c is --config, not continue); -m/--model.
        skip_perms_flag="--yolo",
        prompt_arg="{prompt}",
        prompt_separator=True,
        resume_flag="--resume",
        resume_fallback=True,
        resume_id_flag="--resume={id}",
        model_args=("--model", "{model}"),
        idle_pattern="",
        trust_patterns=(),
        trust_keystroke="enter",
        usage_window_note="TRAE plan usage; no MindFlock-managed window.",
        login_command="traecli login",
        auth_env=("TRAECLI_PERSONAL_ACCESS_TOKEN",),
        # The vendor runs it as `sh -c "$(curl …)"`; piped to bash here.
        install_hint="curl -fsSL https://trae.cn/trae-cli/install_v2.sh | bash",
    ),
]


def _providers_dir() -> Path:
    """Directory scanned for user provider TOML files.

    ``MINDFLOCK_PROVIDERS_DIR`` overrides it outright; otherwise it is
    ``<assistant-dir>/providers`` (``MINDFLOCK_ASSISTANT_DIR`` or the default
    ``~/.mindflock-assistant``)."""
    env = os.environ.get("MINDFLOCK_PROVIDERS_DIR")
    if env:
        return Path(env)
    home = os.environ.get(
        "MINDFLOCK_ASSISTANT_DIR", str(Path.home() / ".mindflock-assistant")
    )
    return Path(home) / "providers"


def _valid_regex(value) -> str:
    """A TOML regex field: kept when it compiles, else "" (the feature stays
    off rather than the provider failing to load)."""
    import re

    if not isinstance(value, str) or not value:
        return ""
    try:
        re.compile(value)
    except re.error:
        return ""
    return value


def validate_dialog_layout(value) -> str:
    """A TOML ``[classify] dialog_layout`` → the layout name, ``""`` when
    unset. Raises ``ValueError`` for a name no parser has (the file is then
    listed as a red row, not silently left without its dialog buttons)."""
    from .dialogs import LAYOUTS

    name = str(value or "").strip().lower()
    if name and name not in LAYOUTS:
        raise ValueError(
            "dialog_layout %r is not one of: %s" % (name, ", ".join(sorted(LAYOUTS)))
        )
    return name


#: The longest ``[provider] label`` accepted (a name, not a sentence).
LABEL_MAX = 40

#: A ``[provider] logo``: a bare file name in ``frontend/public/agents/``
#: (no folder, no ``..``), an SVG or a PNG.
_LOGO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.(?:svg|png)$")


def validate_label(value) -> str:
    """A TOML ``[provider] label`` → the display name, ``""`` when unset.
    Raises ``ValueError`` for a non-string, a control character or a name
    longer than :data:`LABEL_MAX` (the file is listed as a red row)."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("label must be a string")
    label = value.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in label):
        raise ValueError("label must be one line of plain text")
    if len(label) > LABEL_MAX:
        raise ValueError("label is longer than %d characters" % LABEL_MAX)
    return label


def validate_logo(value) -> str:
    """A TOML ``[provider] logo`` → the file name, ``""`` when unset. Raises
    ``ValueError`` for anything but a bare ``.svg``/``.png`` file name (a
    path, ``..``, another type). A valid name whose file is not in
    ``frontend/public/agents/`` is kept: the UI then draws the monogram."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("logo must be a string")
    logo = value.strip()
    if logo and not _LOGO_RE.match(logo):
        raise ValueError(
            "logo %r must be a file name in frontend/public/agents/ ending in"
            " .svg or .png" % logo
        )
    return logo


#: Display name and logo of the built-ins that are a class of their own rather
#: than a :class:`ProviderConfig` (Claude). The rest carry ``label``/``logo``
#: on their config.
_CLASS_IDENTITY: Dict[str, Tuple[str, str]] = {
    "claude": ("Claude Code", "claude.svg"),
}


def provider_identity(provider) -> Dict[str, str]:
    """``{"label", "logo"}`` for a registered provider, as ``/api/providers``
    sends them: from its config when it has one (a bundled CLI or a user
    TOML, which may override a built-in), else from :data:`_CLASS_IDENTITY`;
    ``""`` for each when unknown (the UI shows the id and a monogram)."""
    cfg = getattr(provider, "cfg", None)
    if isinstance(cfg, ProviderConfig):
        return {"label": cfg.label, "logo": cfg.logo}
    label, logo = _CLASS_IDENTITY.get(getattr(provider, "name", ""), ("", ""))
    return {"label": label, "logo": logo}


def _config_from_toml(raw: dict) -> ProviderConfig:
    """Assemble a :class:`ProviderConfig` from a parsed provider TOML dict.

    Each TOML sub-table maps onto one facet of the config: ``[provider]``
    (identity + binary), ``[launch]`` (invocation / resume / seed flags),
    ``[exit]`` (clean-quit codes), ``[classify]`` (pane-matching regexes),
    ``[usage]`` (window knowledge + limit screens), ``[activity]`` (marker-hook
    integration), and ``[connect]`` (install + login-detection hints). Missing
    tables and keys fall back to the dataclass defaults. Raises ``KeyError``
    when ``[provider].name`` is absent and ``ValueError`` on invalid launch
    args or an unknown ``dialog_layout`` — both caught by
    :func:`load_user_configs` so one bad file never breaks startup.
    """
    prov = raw.get("provider", {}) or {}
    launch = raw.get("launch", {}) or {}
    exit_ = raw.get("exit", {}) or {}
    classify = raw.get("classify", {}) or {}
    usage = raw.get("usage", {}) or {}
    activity = raw.get("activity", {}) or {}
    connect = raw.get("connect", {}) or {}
    peer = raw.get("peer", {}) or {}
    caps = raw.get("capabilities", {}) or {}
    peer_file = peer.get("mcp_file", {}) or {}
    peer_home = peer.get("mcp_home_file", {}) or {}
    program = prov.get("program") or prov.get("name")
    aliases = tuple(program) if isinstance(program, (list, tuple)) else (program,)
    return ProviderConfig(
        name=prov["name"],
        program_aliases=aliases,
        label=validate_label(prov.get("label")),
        logo=validate_logo(prov.get("logo")),
        command=prov.get("command", ""),
        binary_path=prov.get("binary_path", ""),
        resume_flag=launch.get("resume_flag", ""),
        skip_perms_flag=launch.get("skip_perms_flag", ""),
        launch_args=validate_launch_args(launch.get("args", ())),
        resume_fallback=bool(launch.get("resume_fallback", True)),
        natural_codes=tuple(exit_.get("natural_codes", DEFAULT_NATURAL_CODES)),
        trust_patterns=tuple(classify.get("trust_patterns", ())),
        trust_keystroke=classify.get("trust_keystroke", "enter"),
        trust_tail_lines=max(0, int(classify.get("trust_tail_lines", 0) or 0)),
        git_excludes=tuple(str(x) for x in (launch.get("git_excludes", ()) or ()) if x),
        idle_pattern=classify.get("idle_pattern", ""),
        working_patterns=tuple(classify.get("working_patterns", ()) or ()),
        waiting_patterns=tuple(classify.get("waiting_patterns", ()) or ()),
        signed_out_patterns=tuple(
            p
            for p in (classify.get("signed_out_patterns", ()) or ())
            if _valid_regex(str(p))
        ),
        dialog_layout=validate_dialog_layout(classify.get("dialog_layout", "")),
        input_prompt=_valid_regex(classify.get("input_prompt", "")),
        progress_pattern=classify.get("progress_pattern", ""),
        start_failures=_start_failures.parse_patterns(
            classify.get("start_failures", ())
        ),
        start_paths=_start_failures.parse_paths(classify.get("start_paths", ())),
        resume_id_flag=launch.get("resume_id_flag", ""),
        session_id_flag=validate_session_id_flag(launch.get("session_id_flag", "")),
        session_glob=validate_session_glob(launch.get("session_glob", "")),
        session_id_pattern=validate_session_id_pattern(
            launch.get("session_id_pattern", "")
        ),
        prompt_arg=launch.get("prompt_arg", ""),
        # Validated like launch args (they end up in an argv list, not a shell),
        # so a user CLI can opt into model-written commit messages from TOML.
        oneshot_args=validate_launch_args(launch.get("oneshot_args", ())),
        # Launch env (+ its skip-permissions form), the model flag, the `--`
        # prompt separator and the updater switches — all optional; absent
        # keys leave the launch command exactly as before.
        launch_env=validate_env_table(launch.get("env"), "[launch] env"),
        skip_perms_env=validate_env_table(
            launch.get("skip_perms_env"), "[launch] skip_perms_env"
        ),
        model_args=_validate_model_args(launch.get("model_args", ())),
        prompt_separator=bool(launch.get("prompt_separator", False)),
        no_update_args=validate_launch_args(launch.get("no_update_args", ())),
        no_git_args=validate_launch_args(launch.get("no_git_args", ())),
        no_update_env=validate_env_table(
            launch.get("no_update_env"), "[launch] no_update_env"
        ),
        ready_pattern=validate_ready_pattern(launch.get("ready_pattern", "")),
        prompt_subcommand=_validate_prompt_subcommand(
            launch.get("prompt_subcommand", ()), launch.get("prompt_arg", "")
        ),
        # Reasoning effort, opt-in from TOML: the flag template, the level names
        # this CLI accepts, and — for the top rung — either a level name of its
        # own or a prompt keyword. Validated like the other arg lists, since they
        # end up on a launch command.
        effort_args=validate_launch_args(launch.get("effort_args", ())),
        effort_levels=tuple(
            str(x).strip().lower()
            for x in (launch.get("effort_levels", ()) or ())
            if str(x).strip()
        ),
        effort_ultra_level=str(launch.get("effort_ultra_level", "") or "").strip(),
        effort_keyword=str(launch.get("effort_keyword", "") or "").strip(),
        # [usage] window knowledge (optional): kind/hours/weekly_hours/note.
        usage_window_kind=usage.get("window_kind", ""),
        usage_window_hours=float(usage.get("window_hours", 0.0) or 0.0),
        usage_window_weekly_hours=float(usage.get("weekly_hours", 0.0) or 0.0),
        usage_window_note=usage.get("note", ""),
        usage_limit_patterns=tuple(usage.get("limit_patterns", ()) or ()),
        usage_credits_patterns=tuple(usage.get("credits_patterns", ()) or ()),
        usage_model_ladder=tuple(
            str(m) for m in (usage.get("model_ladder", ()) or ()) if str(m).strip()
        ),
        usage_model_switch=str(usage.get("model_switch", "") or ""),
        usage_visible=bool(usage.get("visible", False)),
        # [activity] hooks_file + [[activity.events]] (event, state) — opt-in
        # marker-hook integration for a user CLI that has its own hooks engine.
        activity_hooks_file=activity.get("hooks_file", "") or "",
        activity_hook_events=tuple(
            (str(e["event"]), str(e.get("state", "working")))
            for e in (activity.get("events", []) or [])
            if isinstance(e, dict) and e.get("event")
        ),
        # [activity] red_zone_guard = bool + tool_hook_events = {Event = "phase"}
        red_zone_guard=bool(activity.get("red_zone_guard", False)),
        tool_hook_events=tuple(
            (str(k), str(v))
            for k, v in (activity.get("tool_hook_events", {}) or {}).items()
            if str(v) in ("pre", "pre-gate", "post", "fail")
        ),
        # [connect] install + login-detection hints (all optional).
        auth_files=tuple(str(x) for x in (connect.get("auth_files", ()) or ())),
        auth_env=tuple(str(x) for x in (connect.get("auth_env", ()) or ())),
        login_command=str(connect.get("login_command", "") or ""),
        install_hint=str(connect.get("install_hint", "") or ""),
        version_args=tuple(str(x) for x in (connect.get("version_args", ()) or ())),
        # [peer] — opt-in peer shared sessions (see the field docs above; the
        # sandbox validates every value again before use).
        sandbox_egress=tuple(str(x) for x in (peer.get("egress", ()) or ())),
        sandbox_config_env=str(peer.get("config_env", "") or ""),
        sandbox_config_dir=str(peer.get("config_dir", "") or ""),
        sandbox_seed_files=tuple(str(x) for x in (peer.get("seed_files", ()) or ())),
        sandbox_env=tuple(
            (str(k), str(v)) for k, v in (peer.get("env", {}) or {}).items()
        ),
        sandbox_tmpdir_env=tuple(str(x) for x in (peer.get("tmpdir_env", ()) or ())),
        # seed_keep = { "auth.json" = ["OPENAI_API_KEY"] }
        sandbox_seed_keep=tuple(
            (str(f), str(r))
            for f, rules in (peer.get("seed_keep", {}) or {}).items()
            for r in (rules if isinstance(rules, (list, tuple)) else [rules])
        ),
        sandbox_seed_expiry=tuple(str(x) for x in (peer.get("seed_expiry", ()) or ())),
        sandbox_login_fix=str(peer.get("login_fix", "") or ""),
        peer_mcp_args=tuple(str(x) for x in (peer.get("mcp_args", ()) or ())),
        mcp_args=tuple(str(x) for x in (launch.get("mcp_args", ()) or ())),
        peer_mcp_env=tuple(
            (str(k), str(v)) for k, v in (peer.get("mcp_env", {}) or {}).items()
        ),
        peer_mcp_file=(
            (str(peer_file.get("name", "")), str(peer_file.get("content", "")))
            if isinstance(peer_file, dict)
            else ("", "")
        ),
        peer_mcp_home_file=(
            (str(peer_home.get("path", "")), str(peer_home.get("content", "")))
            if isinstance(peer_home, dict)
            else ("", "")
        ),
        # [capabilities] lacks = ["plan", …] + [capabilities.words] plan = "…"
        lacks=_validate_lacks(caps.get("lacks", ())),
        lack_words=_validate_lack_words(caps.get("words", {})),
    )


def _validate_lacks(value) -> Tuple[str, ...]:
    """``[capabilities] lacks``: a list of known feature names."""
    from .capabilities import CAPABILITIES

    if not isinstance(value, (list, tuple)):
        raise ValueError("[capabilities] lacks must be a list of feature names")
    out = []
    for v in value:
        name = str(v).strip()
        if name not in CAPABILITIES:
            raise ValueError(
                "[capabilities] lacks: unknown feature %r (known: %s)"
                % (name, ", ".join(CAPABILITIES))
            )
        if name not in out:
            out.append(name)
    return tuple(out)


def _validate_lack_words(value) -> Tuple[Tuple[str, str], ...]:
    """``[capabilities.words]``: ``feature = "one plain sentence"``."""
    from .capabilities import CAPABILITIES

    if not isinstance(value, dict):
        raise ValueError("[capabilities.words] must be a table")
    out = []
    for k, v in value.items():
        if k not in CAPABILITIES:
            raise ValueError("[capabilities.words]: unknown feature %r" % (k,))
        text = " ".join(str(v).split())
        if not text or len(text) > 240:
            raise ValueError("[capabilities.words] %s: one sentence, 1-240 chars" % k)
        out.append((str(k), text))
    return tuple(out)


_log = logging.getLogger(__name__)

#: ``[(file name, error)]`` for every TOML in the providers dir the last
#: :func:`load_user_configs` could not turn into a provider. A bad file must
#: not break startup, but it must not vanish either: the Providers screen
#: shows these as red rows (``GET /api/providers/status`` → ``errors``).
_LOAD_ERRORS: List[Tuple[str, str]] = []


def load_errors() -> List[dict]:
    """The custom provider TOMLs skipped at the last registry (re)build, as
    ``[{"file": name, "error": why}]`` in file-name order."""
    return [{"file": f, "error": e} for f, e in _LOAD_ERRORS]


def load_user_configs() -> List[ProviderConfig]:
    """Load user-supplied provider configs from the providers dir (best-effort).

    A file that fails to parse or validate is skipped — and recorded in
    :func:`load_errors` and the log, so the skip is visible somewhere other
    than a provider silently missing from every picker."""
    import tomllib

    out: List[ProviderConfig] = []
    _LOAD_ERRORS.clear()
    d = _providers_dir()
    try:
        files = sorted(d.glob("*.toml"))
    except OSError:
        return out
    for f in files:
        try:
            raw = tomllib.loads(f.read_text(encoding="utf-8"))
            out.append(_config_from_toml(raw))
        except KeyError as err:  # noqa: PERF203 — one bad TOML must not break startup
            why = f"missing required key {err}"
            _LOAD_ERRORS.append((f.name, why))
            _log.warning("provider TOML %s skipped: %s", f, why)
        except Exception as err:  # noqa: BLE001 — a bad TOML must not break startup
            why = f"{type(err).__name__}: {err}"
            _LOAD_ERRORS.append((f.name, why))
            _log.warning("provider TOML %s skipped: %s", f, why)
    return out


# --------------------------------------------------------------------------- #
# Editing a provider TOML in place
# --------------------------------------------------------------------------- #
#: ``[table]`` / ``[[array.of.tables]]`` header (TOML has no stdlib writer, so
#: edits are done on the text — see :func:`patch_toml_tables`).
_TOML_HEADER_RE = re.compile(r"^\s*\[\[?\s*([^\]]*?)\s*\]\]?\s*(#.*)?$")


def toml_value(value: object) -> str:
    """Render one TOML value: strings via :func:`json.dumps` (JSON's escapes are
    valid TOML basic-string escapes), lists inline, dicts as inline tables."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[%s]" % ", ".join(toml_value(v) for v in value)
    if isinstance(value, dict):
        return "{%s}" % ", ".join(
            "%s = %s" % (k, toml_value(v)) for k, v in value.items()
        )
    return json.dumps(str(value))


def _toml_parses(chunk: str) -> bool:
    import tomllib

    try:
        tomllib.loads("[x]\n" + chunk)
        return True
    except Exception:  # noqa: BLE001 — not a complete value yet
        return False


def _key_line_re(key: str) -> "re.Pattern[str]":
    return re.compile(r"^(\s*)%s\s*=" % re.escape(key))


def _value_extent(lines: List[str], start: int, end: int) -> int:
    """Index one past the last line of the key/value starting at ``start``
    (a multi-line array or inline table spans several lines): the shortest run
    of lines that parses as a complete TOML key/value, capped at ``end``."""
    for stop in range(start + 1, end + 1):
        if _toml_parses("".join(lines[start:stop])):
            return stop
    return start + 1


def _trailing_comment(line: str) -> str:
    """The ``# …`` comment after a single-line key/value, with its leading
    spaces, or ``""``: a ``#`` inside the value's string is not a comment, so
    only a split whose left side still parses counts."""
    body = line.rstrip("\r\n")
    for i in (m.start() for m in re.finditer("#", body)):
        if _toml_parses(body[:i] + "\n"):
            left = body[:i]
            return body[len(left.rstrip()) :]
    return ""


def patch_toml_tables(text: str, updates: Dict[str, Dict[str, object]]) -> str:
    """``text`` with only ``{table: {key: value}}`` changed, as a TOML document.

    A value of ``None`` removes the key. Everything the patch does not name —
    comments, blank lines, key order, every other key and table (``[usage]``,
    ``[activity]``, ``[connect]``, ``[peer]``, ``prompt_arg``…) — is kept
    byte-for-byte; a replaced key keeps its indentation and trailing comment, a
    new key lands at the end of its table, and a missing table is appended.
    The stdlib has ``tomllib`` but no writer, and re-rendering from the parsed
    dict is exactly what used to drop every key the Settings form didn't
    know (``PUT /api/providers/{name}``): a hand-written TOML is the user's
    file, so an edit touches the edited line and nothing else.
    """
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"

    def sections() -> List[Tuple[str, int, int]]:
        """``(table name, first body line, one past last body line)``."""
        heads = [
            (m.group(1), i)
            for i, ln in enumerate(lines)
            if (m := _TOML_HEADER_RE.match(ln)) and not ln.lstrip().startswith("#")
        ]
        out = []
        for n, (name, i) in enumerate(heads):
            end = heads[n + 1][1] if n + 1 < len(heads) else len(lines)
            out.append((name, i + 1, end))
        return out

    for table, keys in updates.items():
        if not keys:
            continue
        span = next((s for s in sections() if s[0] == table), None)
        if span is None:
            fresh = [
                "%s = %s\n" % (k, toml_value(v))
                for k, v in keys.items()
                if v is not None
            ]
            if not fresh:
                continue
            if lines and lines[-1].strip():
                lines.append("\n")
            lines.extend(["[%s]\n" % table] + fresh)
            continue
        _, start, end = span
        for key, value in keys.items():
            _, start, end = next(s for s in sections() if s[0] == table)
            pat = _key_line_re(key)
            hit = next((i for i in range(start, end) if pat.match(lines[i])), None)
            if hit is None:
                if value is None:
                    continue
                last = end
                while last > start and not lines[last - 1].strip():
                    last -= 1
                lines.insert(last, "%s = %s\n" % (key, toml_value(value)))
                continue
            stop = _value_extent(lines, hit, end)
            if value is None:
                del lines[hit:stop]
                continue
            indent = pat.match(lines[hit]).group(1)  # type: ignore[union-attr]
            comment = _trailing_comment(lines[hit]) if stop == hit + 1 else ""
            nl = "\r\n" if lines[hit].endswith("\r\n") else "\n"
            lines[hit:stop] = [
                "%s%s = %s%s%s" % (indent, key, toml_value(value), comment, nl)
            ]
    return "".join(lines)
