"""A config-driven provider: any coding CLI described by a :class:`ProviderConfig`.

Used for the bundled aider/codex providers and any user-defined CLI. It
launches the program directly (no workspace launcher script — that is
Claude/MindFlock-specific), resuming with the configured flag.
"""

from __future__ import annotations

import os
import shlex
import uuid
from typing import Optional

from .base import (
    BaseProvider,
    EffortSpec,
    LauncherSpec,
    LaunchContext,
    TrustSpec,
    oneshot_command,
    seed_prompt_expr,
)
from .config import ProviderConfig
from . import thread_markers
from .launch_script import (
    program_word,
    runtime_env_assignments,
    unless_killed,
    unless_start_failed,
)


class GenericProvider(BaseProvider):
    def __init__(self, cfg: ProviderConfig) -> None:
        self.cfg = cfg
        self.name = cfg.name
        self.program_aliases = tuple(cfg.program_aliases)

    # --- launch ----------------------------------------------------------- #
    def build_launch_command(self, ctx: LaunchContext) -> Optional[str]:
        cfg = self.cfg
        # A CLI with its own hooks engine (declared in its config) gets the
        # activity-reporting marker hooks installed right before launch. The
        # engine's plain/in-place launch path drives every provider through
        # build_launch_command, so this is where Codex (and any hook-capable
        # user CLI) picks them up — the same lifecycle spot Claude installs its
        # own. No-op for CLIs without a hooks file. Best-effort: the web launch
        # path also calls install_activity_hooks() (idempotent merge).
        if ctx.workdir and ctx.session_name:
            self.install_activity_hooks(ctx.workdir, ctx.session_name)
        # ``resolved_binary`` honors a user binary-path override (settings/env),
        # falling back to ``command``/``name`` — so with no override this is
        # byte-identical to the pre-override behaviour.
        # Launch env (+ the env form of skip-permissions) as prefix
        # assignments, so every command of a resume chain carries it. None
        # declared -> nothing prefixed, the command is unchanged. A value's
        # {session} / {worktree} is this session's tmux name / folder, filled
        # here when known and by the shell at launch otherwise (a relaunch's
        # context names no folder; the pane starts in it).
        env = cfg.env_for(ctx.skip_permissions)
        if ctx.session_name:
            env = {k: v.replace("{session}", ctx.session_name) for k, v in env.items()}
        if ctx.workdir:
            env = {k: v.replace("{worktree}", ctx.workdir) for k, v in env.items()}
        env_prefix = runtime_env_assignments(env)

        def _line(binary: str) -> str:
            line = program_word(binary)
            # Updater switches first, right after the command — the same spot
            # the provisioned launcher puts them (launch_script.launch_program).
            if cfg.no_update_args:
                line = "%s %s" % (
                    line,
                    " ".join(shlex.quote(a) for a in cfg.no_update_args),
                )
            if cfg.no_git_args and not ctx.git_repo:
                line = "%s %s" % (
                    line,
                    " ".join(shlex.quote(a) for a in cfg.no_git_args),
                )
            launch_args = cfg.launch_args_shell()
            if launch_args:
                line = "%s %s" % (line, launch_args)
            if ctx.launch_args:
                line = "%s %s" % (
                    line,
                    " ".join(shlex.quote(a) for a in ctx.launch_args),
                )
            if ctx.skip_permissions and cfg.skip_perms_flag:
                line = "%s %s" % (line, cfg.skip_perms_flag)
            return "%s %s" % (env_prefix, line) if env_prefix else line

        base = _line(cfg.resolved_binary())
        # Seed an initial prompt as a launch argument when the provider declares
        # how to pass one (``prompt_arg`` template). ``fresh`` is the base with
        # that seed appended, so a first launch — and a resume that has nothing
        # to continue (the ``|| fresh`` fallbacks below) — starts the agent on
        # the prompt instead of idle. Without ``prompt_arg`` this is exactly the
        # base command, so providers that can't be seeded are unchanged.
        fresh = base
        template = cfg.prompt_template(
            tuple(cfg.launch_args) + tuple(ctx.launch_args or ())
        )
        expr = seed_prompt_expr(ctx.session_name, ctx.prompt) if template else ""
        if expr and cfg.prompt_subcommand:
            # A launch that carries the prompt may need a subcommand ahead of
            # every flag (hermes `chat`); `base` (resume, no prompt) never has it.
            fresh = _line(cfg.prompt_binary())
        # A CLI that lets MindFlock name its new session gets a fresh id on
        # every fresh launch, recorded by the launch itself as it runs (so a
        # resume-chain fallback that never runs records nothing).
        if cfg.session_id_flag and ctx.session_name:
            tid = str(uuid.uuid4())
            rec = thread_markers.record_shell(ctx.session_name, tid)
            if rec:
                fresh = "%s; %s %s" % (rec, fresh, cfg.session_id_flag.format(id=tid))
        if expr:
            fresh = "%s %s" % (fresh, template.format(prompt=expr))
        if ctx.resume:
            # The fresh fallback of a CLI that declares start failures asks
            # first whether the resume failed for a reason outside the task,
            # and starts nothing when it did (unless_start_failed).
            last = unless_start_failed(fresh) if cfg.start_failures else fresh
            # Resume THIS window's own conversation when one was recorded —
            # the bulk resume flag (`resume --last` / `--continue`) picks the
            # directory's newest thread, wrong when several windows share the
            # workdir. A vanished id falls back to a FRESH launch (not the bulk
            # flag, which would steal a sibling's conversation).
            if cfg.resume_id_flag:
                tid = (
                    self.resume_thread_id(ctx.session_name) if ctx.session_name else ""
                )
                if tid:
                    by_id = "%s %s" % (
                        base,
                        cfg.resume_id_flag.format(id=shlex.quote(tid)),
                    )
                    return "%s || %s" % (by_id, unless_killed(last))
            if ctx.session_name and thread_markers.starts_fresh(ctx.session_name):
                # The window was told to start a NEW conversation (a switch
                # to another account from a summary): the bulk flag would
                # open the folder's newest one instead (with the pool's
                # history shared, the other account's own).
                return fresh
            if cfg.resume_flag:
                resume_cmd = "%s %s" % (base, cfg.resume_flag)
                if cfg.resume_fallback:
                    # Not after a SIGKILL: an OOM-killed CLI is not a resume
                    # that failed, and ``fresh`` may re-seed the whole task
                    # (see launch_script.unless_killed).
                    return "%s || %s" % (resume_cmd, unless_killed(last))
                return resume_cmd
            # No resume flag -> relaunch fresh.
            return fresh
        return fresh

    # Generic providers don't GENERATE the workspace launcher script (that stays
    # a MindFlock-owned artifact written by the provisioning path), but they do
    # supply the flag vocabulary it launches them with — see launcher_spec.
    def owns_launcher(self, ctx: LaunchContext) -> bool:
        return False

    def launcher_spec(self) -> LauncherSpec:
        """This CLI's provisioned-launcher vocabulary, straight from its config.

        The same four knobs ``build_launch_command`` uses for a plain session, so
        a provisioned session (an ingested ticket, a PR workspace) launches the
        CLI exactly the way a hand-started one does — codex resumes with
        ``resume --last``, goose with ``-r``, aider with
        ``--restore-chat-history`` and no ``|| fresh`` fallback, and none of them
        is handed Claude's ``--dangerously-skip-permissions``.
        """
        cfg = self.cfg
        return LauncherSpec(
            skip_perms_flag=cfg.skip_perms_flag,
            # With prompt_separator, the template already carries its `-- `
            # (the launcher has no view of the session's own args, so the
            # "already ended options" check is the plain path's alone).
            prompt_arg=cfg.prompt_template(tuple(cfg.launch_args)),
            resume_flag=cfg.resume_flag,
            resume_fallback=cfg.resume_fallback,
            natural_codes=tuple(cfg.natural_codes),
            # resolved_binary() already folds in the user's binary-path override,
            # so the launcher must not apply one a second time.
            command=cfg.resolved_binary(),
            env=cfg.base_env(),
            skip_perms_env=tuple(cfg.skip_perms_env),
            # The updater switches, then the provider's own `[launch] args`
            # — the order build_launch_command puts them in.
            fixed_args=tuple(cfg.no_update_args) + tuple(cfg.launch_args),
            ready_pattern=cfg.ready_pattern,
            prompt_subcommand=tuple(cfg.prompt_subcommand),
            start_check=bool(cfg.start_failures),
        )

    def record_thread(
        self,
        session_name: str,
        workdir: str,
        since_ts=None,
        profile_id: str = "",
    ) -> None:
        """Bind this window to its own session id from the CLI's session
        files (``[launch] session_glob``), so a crash-resume runs
        ``resume_id_flag`` on it instead of the folder's newest conversation.

        The file is the newest one written since this launch (5 s of slack,
        like codex: the CLI may write it a moment before tmux reports the
        pane) whose id no other window has claimed. Bound ONCE per launch: a
        recorded id stays put, since a sibling in the same folder whose file
        is newer may not have claimed it yet (a fresh launch clears the
        marker; a resume keeps the id it resumed). A CLI MindFlock names at
        launch (``session_id_flag``) records itself. Never raises."""
        cfg = self.cfg
        if not cfg.session_glob or not session_name or not workdir:
            return
        try:
            if thread_markers.read(session_name):
                return
            taken = thread_markers.claimed(exclude_session=session_name)
            best, best_t = "", None
            for path in cfg.session_files(workdir):
                try:
                    t = os.path.getmtime(path)
                except OSError:
                    continue
                if since_ts is not None and t < float(since_ts) - 5.0:
                    continue
                tid = cfg.thread_id_from(path)
                if not tid or tid in taken:
                    continue
                if best_t is None or t > best_t:
                    best, best_t = tid, t
            if best:
                thread_markers.record(session_name, best, profile_id)
        except Exception:  # noqa: BLE001 — thread binding is enrichment only
            pass

    def session_model_args(self, model: str) -> tuple:
        """``[launch] model_args`` filled with ``model`` (``()`` without)."""
        return self.cfg.model_launch_args(model)

    def model_launch_args(self, model: str) -> tuple:
        """A model-downshift launch (:mod:`.model_spent`) uses the same
        declared flag; a CLI without one keeps the base ``()``."""
        return self.cfg.model_launch_args(model) or super().model_launch_args(model)

    def effort_spec(self) -> EffortSpec:
        """This CLI's reasoning-effort vocabulary, straight from its config —
        so codex/antigravity and any user TOML provider that declares
        ``[launch] effort_args`` get per-launch effort with no code."""
        cfg = self.cfg
        return EffortSpec(
            args=tuple(cfg.effort_args),
            levels=tuple(cfg.effort_levels),
            ultra_level=cfg.effort_ultra_level,
            prompt_keyword=cfg.effort_keyword,
        )

    # --- exit / resume policy --------------------------------------------- #
    def is_natural_exit(self, code) -> bool:
        return code in self.cfg.natural_codes

    def start_failure_patterns(self) -> tuple:
        return tuple(self.cfg.start_failures)

    def start_paths(self) -> tuple:
        return tuple(self.cfg.start_paths)

    # --- terminal classification ------------------------------------------ #
    def trust_prompt(self) -> Optional[TrustSpec]:
        if not self.cfg.trust_patterns:
            return None
        return TrustSpec(
            patterns=tuple(self.cfg.trust_patterns),
            keystroke=self.cfg.keystroke_bytes(),
            tail_lines=int(self.cfg.trust_tail_lines or 0),
        )

    def idle_prompt_pattern(self) -> Optional[str]:
        return self.cfg.idle_pattern or None

    def waiting_prompt_patterns(self) -> tuple:
        return tuple(self.cfg.waiting_patterns)

    def signed_out_patterns(self) -> tuple:
        return tuple(self.cfg.signed_out_patterns)

    # --- the input box ----------------------------------------------------- #
    def input_draft(self, screen_ansi: str) -> Optional[bool]:
        """Read by the config's ``input_prompt`` (:func:`dialogs.box_draft`);
        None without one."""
        if not self.cfg.input_prompt:
            return None
        from . import dialogs

        return dialogs.box_draft(screen_ansi, self.cfg.input_prompt)

    def reads_input_box(self) -> bool:
        return bool(self.cfg.input_prompt)

    # --- dialogs ----------------------------------------------------------- #
    def parse_dialog(self, screen_text: str) -> Optional[dict]:
        """The dialog on screen, read by the parser the config's
        ``dialog_layout`` names (:data:`backend.providers.dialogs.LAYOUTS`);
        None without one."""
        from . import dialogs

        parse = dialogs.LAYOUTS.get(self.cfg.dialog_layout or "")
        return parse(screen_text) if parse else None

    def parses_dialogs(self) -> bool:
        """True with a ``dialog_layout``, or a subclass that reads its own
        dialogs (Codex); a plain config provider keeps the waiting patterns
        alone, and no per-probe screen capture."""
        from . import dialogs

        if type(self).parse_dialog is not GenericProvider.parse_dialog:
            return True
        return (self.cfg.dialog_layout or "") in dialogs.LAYOUTS

    def dialog_kinds(self) -> tuple:
        from . import dialogs

        return tuple(dialogs.LAYOUT_KINDS.get(self.cfg.dialog_layout or "", ()))

    def lacks(self) -> tuple:
        return tuple(self.cfg.lacks)

    def lack_words(self) -> dict:
        return dict(self.cfg.lack_words)

    def working_pane_patterns(self) -> tuple:
        return tuple(self.cfg.working_patterns)

    def progress_token_pattern(self) -> Optional[str]:
        return self.cfg.progress_pattern or None

    # --- activity signal --------------------------------------------------- #
    def install_activity_hooks(self, workdir: str, session_name: str) -> None:
        """Install per-session ``{state, ts}`` marker hooks into the CLI's own
        hooks config, when this provider's config declares one
        (:attr:`ProviderConfig.activity_hooks_file`).

        Data-driven mirror of :meth:`ClaudeProvider.install_activity_hooks`: the
        file path and event→state map come from the config, so Codex (and any
        hook-capable user CLI) reports ``working``/``idle``/``clarify`` the same
        authoritative way Claude does — superseding the pane regexes. No-op for
        providers whose config names no hooks file. Best-effort: a launch must
        never break over hook install.

        ``record_thread=False``: a config-driven provider records its own
        resume-thread id its way (Codex reads it from its rollout files for the
        ``resume {id}`` flag), so the hook must not also write a thread marker
        from the payload's ``session_id`` and clobber it.
        """
        cfg = self.cfg
        import os
        from pathlib import Path

        from . import activity_markers

        # The CLI's own work-tree files (``git_excludes``: aider's .aider*),
        # ignored before it starts — whether or not it has hooks.
        if cfg.git_excludes and workdir and os.path.isdir(workdir):
            for rel in cfg.git_excludes:
                activity_markers.ensure_git_excluded(workdir, rel)
        if not cfg.activity_hooks_file or not cfg.activity_hook_events:
            return

        try:
            if not workdir or not session_name or not os.path.isdir(workdir):
                return
            from . import tree_guard

            if not tree_guard.may_write_hooks(
                workdir, session_name, cfg.activity_hooks_file
            ):
                # A held launch in a tree nobody vouched for (installed on
                # approval), or a linked folder on the way to the file.
                return
            settings_path = Path(workdir) / cfg.activity_hooks_file
            # tool_hook_events carries the red-zone guard + tool feed on this
            # CLI's Pre/Post events when its config opts in (Codex, or a user
            # TOML with [activity] tool_hook_events); None-valued for a CLI that
            # only reports activity, keeping its hook bytes unchanged.
            activity_markers.merge_activity_hooks(
                settings_path,
                cfg.activity_hook_events,
                session_name,
                record_thread=False,
                tool_hook_events=dict(cfg.tool_hook_events) or None,
                # Only a CLI whose hard guard reads this file gets the
                # disableAllHooks:false pin — Codex's hooks.json rejects the key.
                resist_disable_all=bool(cfg.red_zone_guard),
            )
            activity_markers.ensure_git_excluded(workdir, cfg.activity_hooks_file)
        except Exception:  # noqa: BLE001 — never break a launch over hook install
            return
        # Best-effort: write this worktree's guard file so an already-set repo
        # zone is enforced/detected from the first tool call (never raises).
        try:
            from backend.config import red_zones as _red_zones

            _red_zones.sync_for_workdir(workdir)
        except Exception:  # noqa: BLE001 — guard sync is enrichment only
            pass

    # --- red-zone guard --------------------------------------------------- #
    def red_zone_guard(self) -> bool:
        # Hard block for BOTH zone kinds (red keep-out, green only-here) when
        # the TOML opts in; otherwise zone violations are detect-only (the
        # agent is told they are "flagged and block pushes", not "blocked").
        return bool(self.cfg.red_zone_guard)

    def reports_activity(self) -> bool:
        # Configured hooks are the whole capability here: without them this CLI
        # never writes a marker and pane inspection is all there is.
        return bool(self.cfg.activity_hooks_file)

    def activity_state(self, session_name: str) -> Optional[str]:
        # Only trust a marker when this CLI actually writes one (hooks declared);
        # otherwise no signal, so the web layer uses pane inspection unchanged.
        if not self.cfg.activity_hooks_file:
            return None
        from . import activity_markers

        return activity_markers.read_activity_marker(session_name)

    def activity_state_age(self, session_name: str) -> Optional[float]:
        if not self.cfg.activity_hooks_file:
            return None
        from . import activity_markers

        return activity_markers.read_activity_marker_age(session_name)

    # --- headless one-shot ------------------------------------------------ #
    def tree_config(self):
        """The config's ``tree_config`` (None: not known)."""
        return self.cfg.tree_config

    def tree_own_files(self):
        # The hooks file install_activity_hooks merges MindFlock's hooks into.
        f = self.cfg.activity_hooks_file
        return (f,) if f else ()

    def oneshot_argv(self, prompt: str) -> Optional[list[str]]:
        """From the config's ``oneshot_args`` template — None when it has none
        (aider) so the caller falls back to its no-model path."""
        return oneshot_command(
            self.cfg.resolved_binary(), self.cfg.oneshot_args, prompt
        )

    # --- usage-limit detection (roadmap D) -------------------------------- #
    def usage_limit_patterns(self):
        if self.cfg.usage_limit_patterns:
            return self.cfg.usage_limit_patterns
        return super().usage_limit_patterns()

    def usage_credits_patterns(self):
        if self.cfg.usage_credits_patterns:
            return self.cfg.usage_credits_patterns
        return super().usage_credits_patterns()

    def model_ladder(self):
        return self.cfg.usage_model_ladder or super().model_ladder()

    def model_switch_command(self, model):
        tpl = self.cfg.usage_model_switch
        if not tpl or not model:
            return super().model_switch_command(model)
        return tpl.replace("{model}", str(model))

    # --- usage-window knowledge (roadmap E) ------------------------------- #
    def usage_window(self) -> dict:
        return self.cfg.usage_window()

    def usage_panel_visible(self) -> bool:
        return self.cfg.usage_visible

    # --- connection: install + login -------------------------------------- #
    def install_hint(self) -> str:
        return self.cfg.install_hint

    def version_args(self) -> tuple:
        return tuple(self.cfg.version_args)

    # --- peer shared sessions ------------------------------------------- #
    def sandbox_profile(self):
        """From the config's ``sandbox_*`` fields; ``None`` unless it names the
        hosts the CLI needs AND a way to attach the peer MCP (a CLI that can't
        be given the peer tools can't run a shared session)."""
        from .base import SandboxProfile

        cfg = self.cfg
        attaches = bool(
            cfg.peer_mcp_args or cfg.peer_mcp_env or cfg.peer_mcp_home_file[0]
        ) or (type(self).peer_mcp_args is not GenericProvider.peer_mcp_args)
        if not cfg.sandbox_egress or not attaches:
            return None
        return SandboxProfile(
            bin=(cfg.base_command().split() or [self.name])[0],
            egress=tuple(cfg.sandbox_egress),
            passthrough_env=tuple(cfg.auth_env),
            config_env=cfg.sandbox_config_env,
            config_dir=cfg.sandbox_config_dir,
            seed_files=tuple(cfg.sandbox_seed_files),
            env=tuple(cfg.sandbox_env),
            tmpdir_env=tuple(cfg.sandbox_tmpdir_env),
            seed_keep=tuple(cfg.sandbox_seed_keep),
            seed_expiry=tuple(cfg.sandbox_seed_expiry),
            login_fix=cfg.sandbox_login_fix,
        )

    def _peer_render(self, template: str, spec, config_file: str = "") -> str:
        """Fill a ``peer_mcp_*`` template (plain substitution — the values are
        JSON or shell-quoted, so braces in them can't be re-expanded)."""
        import json
        import shlex

        argv = [spec.command, *spec.args]
        env = spec.env
        values = {
            "{command}": spec.command,
            "{command_json}": json.dumps(spec.command),
            "{args_json}": json.dumps(list(spec.args)),
            "{argv_json}": json.dumps(argv),
            "{env_json}": json.dumps(env, sort_keys=True),
            "{argv_shell}": " ".join(shlex.quote(a) for a in argv),
            "{env_shell}": " ".join(
                "%s=%s" % (k, shlex.quote(v)) for k, v in sorted(env.items())
            ),
            # ``env K=V … command args`` — the env travels on the command line
            # itself, for CLIs that filter what env an extension may be given
            # (goose drops PYTHONPATH, without which the server can't import).
            "{argv_env_shell}": " ".join(
                ["env"]
                + ["%s=%s" % (k, shlex.quote(v)) for k, v in sorted(env.items())]
                + [shlex.quote(a) for a in argv]
            ),
            "{server}": spec.server_name,
            "{tools_csv}": ",".join(spec.tool_names),
            "{config_file}": config_file,
        }
        out = []
        i = 0
        while i < len(template):
            for key, val in values.items():
                if template.startswith(key, i):
                    out.append(val)
                    i += len(key)
                    break
            else:
                out.append(template[i])
                i += 1
        return "".join(out)

    # --- MindFlock MCP auto-attach ----------------------------------------- #
    def mcp_launch_args(self, spec) -> tuple:
        """The config's ``mcp_args`` filled in for ``spec`` (a
        :class:`backend.providers.mcp_attach.McpSpec`), or ``()`` when it has
        none — the base "can't be auto-attached"."""
        if not self.cfg.mcp_args:
            return ()
        from types import SimpleNamespace

        from . import mcp_attach

        view = SimpleNamespace(
            command=spec.command(),
            args=tuple(spec.args()),
            env={k: str(v) for k, v in spec.env().items()},
            server_name=mcp_attach.SERVER_NAME,
            tool_names=(),
        )
        return tuple(self._peer_render(a, view) for a in self.cfg.mcp_args)

    def _peer_config_file(self, spec) -> str:
        name, content = self.cfg.peer_mcp_file
        if not name:
            return ""
        return spec.write_run_file(name, self._peer_render(content, spec))

    def peer_mcp_args(self, spec) -> tuple:
        cfg = self.cfg
        if not (cfg.peer_mcp_args or cfg.peer_mcp_env or cfg.peer_mcp_home_file[0]):
            return super().peer_mcp_args(spec)
        home_rel, home_content = cfg.peer_mcp_home_file
        if home_rel:
            spec.write_home_file(home_rel, self._peer_render(home_content, spec))
        config_file = self._peer_config_file(spec)
        return tuple(
            self._peer_render(a, spec, config_file) for a in self.cfg.peer_mcp_args
        )

    def peer_mcp_env(self, spec) -> dict:
        if not self.cfg.peer_mcp_env:
            return {}
        config_file = self._peer_config_file(spec)
        return {
            k: self._peer_render(v, spec, config_file) for k, v in self.cfg.peer_mcp_env
        }

    def login_command(self) -> Optional[str]:
        # A configured login command wins; otherwise fall back to running the
        # CLI itself (base default) so there is always something to open.
        return self.cfg.login_command or super().login_command()

    def auth_evidence(self) -> str:
        from .config import detect_auth

        return detect_auth(self.cfg.auth_files, self.cfg.auth_env)
