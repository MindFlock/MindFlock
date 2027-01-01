"""The default Claude (Claude Code) provider.

The launch command builder lives here; the worktree launcher script generator
lives in :mod:`backend.session.provisioned`. This provider delegates to the
latter so the produced command strings and launcher scripts stay a single
source of truth. New, genuinely different CLIs (aider/codex/…) get their own
providers.
"""

from __future__ import annotations

import os
import re
import shlex
import threading

from typing import Optional

from .base import (
    BaseProvider,
    EffortSpec,
    LauncherSpec,
    LaunchContext,
    ONESHOT_PROMPT_TOKEN,
    SandboxProfile,
    TrustSpec,
    oneshot_command,
    program_basename,
    seed_prompt_expr,
)
from . import claude_background
from . import claude_timers
from ._timeparse import ts_epoch
from .launch_script import program_word, unless_killed, unless_start_failed
from .start_failures import StartFailurePattern

# Activity markers live in the shared, provider-agnostic module (Codex reuses
# the same {state, ts} marker + hook-command machinery).
from .activity_markers import ensure_git_excluded as _ensure_git_excluded
from .activity_markers import (
    merge_activity_hooks,
    read_activity_marker,
    read_activity_marker_age,
)


def claude_launch_command(
    program: str,
    *,
    resume: bool,
    skip_permissions: bool = False,
    seed: str = "",
    thread_id: str = "",
    launch_args=(),
) -> str:
    """Build the shell command for a Claude Code launch.

    With ``resume`` the prior conversation is continued; a failed resume is
    retried once after a short pause (transient failures — network not up yet
    right after boot — exit non-zero exactly like "nothing to continue"), then
    falls back to a PLAIN unseeded launch — unless the screen shows that it
    could not start for a reason outside the task, when nothing more is
    started. The seed is never re-sent on a
    resume: a non-zero exit can't distinguish "no conversation" from a hiccup,
    and re-seeding while the conversation still exists silently restarts the
    whole task in a fresh thread. When ``thread_id`` names THIS window's
    recorded conversation, resume targets it (``--resume <id>``) instead of
    ``--continue`` — with several windows on one directory, ``--continue``
    grabs whichever sibling spoke last. Returned as a single shell string
    (tmux runs it via the shell).
    """
    import shlex

    base = program_word(program or "claude")
    if launch_args:
        base = "%s %s" % (base, " ".join(shlex.quote(a) for a in launch_args))
    if skip_permissions:
        base += " --dangerously-skip-permissions"
    fresh = f"{base}{seed}"
    if resume:
        if thread_id:
            # Resume THIS window's conversation (NOT --continue, which would
            # steal a sibling's newest thread).
            rcmd = f"{base} --resume {shlex.quote(thread_id)}"
        else:
            rcmd = f"{base} --continue"
        plain = (
            "echo '[mindflock] resume failed twice; starting a fresh session"
            " WITHOUT re-sending the task prompt'; " + base
        )
        # Neither fallback runs after a SIGKILL: a CLI the OOM killer took is
        # not a resume that failed (see launch_script.unless_killed). And the
        # fresh one does not run when the resume failed for a reason outside
        # the task — a settings file it could not read on a drive that is
        # not answering: a fresh session fails the same way and would take
        # the conversation's place (launch_script.unless_start_failed).
        return (
            f"{rcmd} || {unless_killed(f'sleep 3; {rcmd}')} || "
            f"{unless_killed(unless_start_failed(plain))}"
        )
    return fresh


#: How Claude Code says it could not START for a reason outside the task
#: (backend.providers.start_failures). Each wording was SEEN on 2026-12-15
#: from the real 2.1.347 binary, HOME on a scratch folder and the failing
#: path on a FUSE drive inside a private user+mount namespace that answers
#: every lookup with the chosen errno (no real file was touched):
#:
#: - "managed-policy": under WSL it reads the administrator's policy from
#:   ``/mnt/c/Program Files/ClaudeCode/managed-settings.json``. When that
#:   ``stat`` fails with anything but ENOENT/EACCES (EIO, ETIMEDOUT,
#:   ENOTCONN, ESTALE, EAGAIN, EBUSY, ELOOP, ENOSPC, EMFILE all seen) it
#:   prints "Unable to read managed policy settings. … Contact your
#:   administrator. Detail: <path>: Settings file could not be read: EIO:
#:   i/o error, stat '<path>'" and exits 1, interactive and ``-p`` alike.
#:   The owner's screen (2026-12-15) drew the same lines in another order
#:   ("Unable to read…" last), so it is matched in either order: two
#:   patterns, each starting at a literal, with bounded gaps (a lookahead
#:   over the whole screen was quadratic: 0.2-0.3 s on a full pane).
#:   (EACCES is only a warning — "Managed settings failed to load; policies
#:   from the failed source are NOT in effect" — and it carries on; ENOENT is
#:   silence: there is no policy.)
#: - "settings-dialog": its own user settings file unreadable (EIO) → it
#:   stays UP on a "Settings Error" dialog (Fix with Claude / Exit and fix
#:   manually / Continue without these settings): a DIALOG pattern, read on
#:   the live pane only while that dialog is the bottom of the screen.
#: - "could-not-start": its home unreadable → "Claude Code could not start:
#:   EIO: i/o error, open '<path>'", exit 1.
#: Exit patterns are read only once the process is gone, and only as the end
#: of what it left (start_failures.match): the same words quoted in a prompt
#: never stop a working agent.
CLAUDE_START_FAILURES = (
    StartFailurePattern(
        name="managed-policy",
        pattern=(
            r"(?s)Unable to read managed policy settings.{0,800}?"
            r"Settings file could not be read: (?P<errno>E[A-Z0-9]+)\b[^']{0,200}?"
            r"'(?P<path>[^']{1,600})'"
        ),
    ),
    StartFailurePattern(
        name="managed-policy",
        pattern=(
            r"(?s)Settings file could not be read: (?P<errno>E[A-Z0-9]+)\b[^']{0,200}?"
            r"'(?P<path>[^']{1,600})'.{0,400}?Unable to read managed policy settings"
        ),
    ),
    StartFailurePattern(
        name="settings-dialog",
        on="dialog",
        pattern=(
            r"(?s)Settings Error.{0,800}?"
            r"Settings file could not be read: (?P<errno>E[A-Z0-9]+)\b[^']{0,200}?"
            r"'(?P<path>[^']{1,600})'.{0,800}?Continue without these settings"
        ),
    ),
    StartFailurePattern(
        name="could-not-start",
        pattern=(
            r"Claude Code could not start: (?P<errno>E[A-Z0-9]+)\b[^'\n]*?"
            r"'(?P<path>[^'\n]+)'"
        ),
    ),
)

#: How a TURN of a running Claude Code says its cause is outside the task
#: (``BaseProvider.turn_fault_patterns``; matched against what its
#: ``StopFailure`` hook recorded the turn said). SEEN on 2026-12-22, WSL: the
#: Windows drive mount went dead under a session that had run for days, and
#: every turn from then on ended at once with "API Error: Unable to read
#: managed policy settings …" — the same sentence it prints when it cannot
#: START, said this time as the turn's error. The first pattern reads the
#: error code and the file from the full sentence; the second is the same
#: sentence cut short (the hook keeps 500 characters), where the file is not
#: named: an unreadable policy file, worth another try once it can be read.
CLAUDE_TURN_FAULTS = (
    StartFailurePattern(
        name="managed-policy",
        pattern=(
            r"(?s)Unable to read managed policy settings.{0,800}?"
            r"Settings file could not be read: (?P<errno>E[A-Z0-9]+)\b[^']{0,200}?"
            r"'(?P<path>[^']{1,600})'"
        ),
    ),
    StartFailurePattern(
        name="managed-policy",
        pattern=r"Unable to read managed policy settings",
        cause="io_error",
        retry=True,
    ),
)

#: What Claude Code reads before it starts, on a Windows drive under WSL: its
#: administrator policy file.
CLAUDE_START_PATHS = ("/mnt/c/Program Files/ClaudeCode/managed-settings.json",)


class ClaudeProvider(BaseProvider):
    name = "claude"
    program_aliases = ("claude",)

    # ``claude`` — and an empty program, which defaults to claude.
    def matches(self, program: str) -> bool:
        if not program:
            return True
        return program_basename(program) in self.program_aliases

    # --- minimal / connection-free launch (roadmap E) -------------------- #
    def minimal_launch_command(self, workdir: str = "", session_name: str = "") -> str:
        """A connection-free Claude launch for the window-refresh ping: no MCP
        servers (``--strict-mcp-config`` with an empty ``--mcp-config``) and the
        permission gate skipped, so a 1-token ping just anchors the usage window
        with nothing attached. Best-effort flags — tune if the CLI changes."""
        return (
            "claude --strict-mcp-config --mcp-config '{\"mcpServers\":{}}' "
            "--dangerously-skip-permissions"
        )

    # --- a tree nobody here vouched for (providers/tree_guard) ------------ #
    def tree_config(self):
        # Project settings (hooks, statusLine, apiKeyHelper, env, plugins),
        # the committed local settings file and the project MCP servers.
        return (".claude", ".mcp.json")

    def tree_config_off_args(self, session_name: str = ""):
        """``--setting-sources=user`` and ``--settings=<file outside the
        tree>``: the project AND local sources left out — ``.claude/settings.json``,
        ``.claude/settings.local.json`` (committed, or arriving later by a
        pull), their hooks, status line, env, plugins, and every ``.mcp.json``
        server — no question asked. The person's user-level settings and MCP
        servers, MindFlock's ``--mcp-config``, and MindFlock's own hooks and
        status line (in that outside file, :func:`install_activity_hooks`)
        still load. SEEN on 2.1.358 with a scratch home and a hostile tree
        (tests/integration/test_agent_tree_trust.py): without the switch the
        project hook, prompt hook, local hook, status line and ``.mcp.json``
        server all ran, even in ``-p`` where nothing is asked, and project
        commands and skills ran their ``!`` lines; with it none did, while
        the outside file's hooks and status line ran. ``=`` tokens, so neither
        can take the seed prompt after it as a value."""
        from . import tree_guard as _tg

        path = _tg.own_settings_path(session_name)
        if not path:
            return ("--setting-sources=user",)
        return ("--setting-sources=user", "--settings=" + path)

    def prepare_tree_off(self, workdir: str, session_name: str) -> None:
        """Write MindFlock's hooks and status line to the outside settings
        file the switch names; raises when it isn't there afterwards."""
        import os

        from . import tree_guard as _tg

        install_activity_hooks(workdir, session_name)
        path = _tg.own_settings_path(session_name)
        if path and not os.path.isfile(path):
            raise RuntimeError("MindFlock's own settings file couldn't be written")

    def hooks_settings_path(self, workdir: str):
        """The hooks file this CLI reads in ``workdir``: the outside file of a
        session of an untrusted tree (:meth:`tree_config_off_args`), else
        None (the tree's local settings file, the default)."""
        from . import tree_guard as _tg

        return _tg.own_settings_for(workdir) or None

    # --- headless one-shot ------------------------------------------------ #
    def oneshot_argv(self, prompt: str) -> Optional[list[str]]:
        """``claude -p <prompt>`` — "Print response and exit (useful for pipes)".

        No ``--dangerously-skip-permissions``: in print mode there is nobody to
        answer a permission prompt, so tool calls are refused rather than
        silently approved. That is exactly the property a question about the
        user's worktree should have. ``--tools ""`` makes it hold also where the
        user's own settings allow tools without asking.

        MCP servers are stripped (the same empty ``--mcp-config`` +
        ``--strict-mcp-config`` pair :meth:`minimal_launch_command` uses). Not an
        optimisation — CAUGHT IN THE WILD: a one-shot run in a worktree started
        the user's configured MCP servers, one of which wrote its logfile into the
        working directory, and the commit that followed staged everything. A
        question about the tree must not add a file to it.

        ``--setting-sources user``: no project or local settings file. In
        print mode Claude Code asks nothing and ran a tree's project hooks
        and ``.mcp.json`` servers (SEEN on 2.1.358) — and the Verify plan
        writer asks its question with the cwd in the session's tree, which
        may be someone else's pull request. A question needs none of them;
        the person's user settings still load.
        """
        from .config import resolve_provider_binary

        return oneshot_command(
            resolve_provider_binary(self.name),
            (
                "--setting-sources",
                "user",
                "--strict-mcp-config",
                "--mcp-config",
                '{"mcpServers":{}}',
                # No tools: the person's own settings may allow some without
                # asking, and the prompt often quotes someone else's text.
                "--tools",
                "",
                "-p",
                ONESHOT_PROMPT_TOKEN,
            ),
            prompt,
        )

    def stream_chat_argv(
        self, system_prompt: str, model: str = ""
    ) -> Optional[list[str]]:
        """``claude -p --input-format stream-json --output-format stream-json``
        — one warm process, a user turn per stdin line, partial text deltas
        on stdout (``--include-partial-messages``, which stream-json output
        needs ``--verbose`` for) and a ``result`` line per turn.

        ``--tools ""`` gives it no tools at all and ``--setting-sources ""``
        reads no settings file (no hooks, no CLAUDE.md-driven permissions):
        it maps words to MindFlock actions and acts through nothing but its
        text. MCP servers are stripped exactly as :meth:`oneshot_argv` does.
        Flags confirmed against ``claude --help`` (2.1.3xx)."""
        from .config import resolve_provider_binary

        exe = (shlex.split(resolve_provider_binary(self.name) or "") or [""])[0]
        if not exe or not system_prompt:
            return None
        argv = [
            exe,
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-partial-messages",
        ]
        if model:
            argv += ["--model", model]
        return argv + [
            "--system-prompt",
            system_prompt,
            "--tools",
            "",
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
        ]

    # --- reasoning effort -------------------------------------------------- #
    def effort_spec(self) -> EffortSpec:
        """``claude --effort <level>``, where the top rung is ``ultracode``.

        Read off the CLI itself (2.1.233): passing an unknown level prints
        "Valid values: low, medium, high, xhigh, max" and falls back to the
        default, which is exactly why the ladder clamps instead of forwarding.
        ``ultracode`` is accepted by that same flag without the warning even
        though the help text omits it — it is not a sixth rung but a mode ("xhigh
        effort plus standing dynamic-workflow orchestration"), which is why it
        lives in ``ultra_level`` rather than at the end of ``levels``.

        Claude Code also honours ``ultracode`` as a prompt keyword, but that opts
        in only the ONE turn it appears in; the flag opts in the session, so the
        top rung asks for it there instead.
        """
        return EffortSpec(
            args=("--effort", "{level}"),
            levels=("low", "medium", "high", "xhigh", "max"),
            ultra_level="ultracode",
        )

    # --- usage-window knowledge (roadmap E) ------------------------------- #
    def usage_window(self) -> dict:
        """Anthropic plans reset on a rolling 5-hour window that anchors on your
        first message of the window, plus a weekly cap on paid plans. This is
        what the scheduled window-refresh anchors and the UI explains."""
        return {
            "kind": "rolling",
            "hours": 5.0,
            "weekly_hours": 168.0,
            "note": "Anthropic plans: a rolling 5-hour window that anchors on your "
            "first message, plus a weekly cap on paid plans.",
        }

    def usage_mode(self) -> str:
        """Claude runs on a subscription plan (windowed) UNLESS an API key is
        driving billing: with ``ANTHROPIC_API_KEY`` in the serving environment
        Claude Code bills that key per-token even for plan holders — real
        marginal spend, so the UI should lead with dollars ("metered")."""
        import os

        if os.environ.get("ANTHROPIC_API_KEY"):
            return "metered"
        return "windowed"

    def usage_live(self) -> Optional[dict]:
        """Real window utilization + reset from Anthropic's OAuth usage
        endpoint (the same source as Claude Code's ``/usage`` screen), or None
        — callers then fall back to the transcript estimate.

        This is the reading code DECIDES on (the queue's usage-limit hold), so
        it is never older than :data:`claude_usage_api.DECISION_MAX_AGE`; the
        sidebar's :meth:`usage_live_display` shows older ones, marked stale."""
        from . import claude_usage_api

        return claude_usage_api.live_usage(claude_usage_api.DECISION_MAX_AGE)

    def usage_live_display(self) -> Optional[dict]:
        """The machine's shared reading for DISPLAY: through a 429 backoff the
        last good one keeps being served (``stale``, ``fetched_at``) for up to
        six hours instead of dropping to the transcript estimate."""
        from . import claude_usage_api

        return claude_usage_api.live_usage()

    def usage_plan_shape(self) -> Optional[dict]:
        """Whether this plan has a 5-hour session window, remembered from the
        last good live reading on this machine (a weekly-only plan reports
        none) — see :func:`claude_usage_api.plan_shape`."""
        from . import claude_usage_api

        return claude_usage_api.plan_shape()

    def usage_periods(self) -> Optional[dict]:
        """Rolling day/week/month/year token+cost totals from the Claude Code
        transcript scan."""
        from . import usage_history

        return usage_history.windows()

    def usage_estimated_before(self) -> Optional[str]:
        from . import usage_history

        return usage_history.estimated_before()

    def usage_panel_visible(self) -> bool:
        # Claude is one of the default CLIs the cost panel always shows.
        return True

    # --- Claude's own reports (claude_signals) ----------------------------- #
    def usage_limit_state(
        self, pane_text: str, now: Optional[float] = None, session_name: str = ""
    ) -> dict:
        """The base screen reading, with Claude's own word first: given the
        session, a current ``StopFailure`` with ``error: rate_limit`` is the
        limit (``source: "stopfailure"``), reset from the error text or the
        session's statusline windows. No such failure (or no session named):
        the banner match, exactly as before."""
        if session_name:
            from . import claude_signals

            sig = claude_signals.limit_state(session_name, now)
            if sig is not None:
                return sig
        return super().usage_limit_state(pane_text, now)

    def turn_failure(
        self, session_name: str, since: Optional[float] = None
    ) -> Optional[dict]:
        """How the session's last turn ended on an API error, while that is
        still the latest thing it did: ``{"kind": "limit" | "auth" |
        "billing" | "error", "error", "ts", "message", "details",
        "profile"}``, else None. ``auth`` is the signed-out state (Claude's
        ``authentication_failed`` / ``oauth_org_not_allowed`` /
        ``cloud_credential_error``). ``since``: the tmux incarnation's start;
        an older failure belongs to a previous run."""
        from . import claude_signals

        return claude_signals.turn_failure(session_name, since=since)

    def account_usage(self, profile_id: str = "") -> Optional[dict]:
        """The newest plan-usage reading Claude itself reported through a
        session's statusline, for one account (``""`` = the ambient login),
        in :meth:`usage_live`'s shape plus ``fetched_at`` and ``source:
        "statusline"``; None when no session on it has reported."""
        from . import claude_signals

        return claude_signals.account_usage(profile_id)

    #: Claude's model families, best first, as its per-model limit notices
    #: name them ("your Fable limit resets …").
    MODEL_LADDER = ("fable", "opus", "sonnet", "haiku")

    def model_ladder(self):
        """One family spent while the plan has room ("You've hit your
        individual spend limit · … · your Fable limit resets Nov 30"): the
        session steps down this ladder (core.model_downshift)."""
        return self.MODEL_LADDER

    def model_switch_command(self, model: str) -> Optional[str]:
        """``/model opus``: Claude Code switches in place, keeping the
        conversation; the alias picks that family's newest model."""
        m = str(model or "").strip().lower()
        return "/model " + m if m in self.MODEL_LADDER else None

    def model_launch_args(self, model: str) -> tuple:
        """``--model opus``: the alias starts that family's newest model."""
        m = str(model or "").strip().lower()
        return ("--model", m) if m in self.MODEL_LADDER else ()

    def model_default_file(self, inst=None) -> Optional[str]:
        """``<config dir>/settings.json``: Claude Code's ``/model opus`` also
        SAVES the model there as the default for every new session ("Set
        model to Opus 5.5 and saved as your default for new sessions"). The
        downshift puts the person's own default back. The config dir is the
        session's account profile's, else the own login's
        (``profile_home.own_home``)."""
        root = ""
        try:
            from . import auth_profiles as _ap

            pid = _ap.effective_profile_id(getattr(inst, "ProfileId", "") or "")
            prof = _ap.get_profile(pid) if pid else None
            if prof is not None and prof.kind == "account":
                root = _ap.account_dir(prof)
        except Exception:  # noqa: BLE001
            root = ""
        if not root:
            from . import profile_home

            root = profile_home.own_home("claude")
        return os.path.join(root, "settings.json")

    # --- connection: install + login -------------------------------------- #
    def install_hint(self) -> str:
        """Anthropic's native installer, always — never npm.

        Piped to ``bash``, not ``sh``: the script is bash-only (``[[ =~ ]]``),
        so under dash — ``/bin/sh`` on Debian, Ubuntu and every WSL distro —
        ``| sh`` died with a parse error and the default agent could not be
        installed on the most common engine host. npm was preferred when it
        was on PATH, which with a distro Node means ``npm install -g`` into a
        root-owned prefix (EACCES), and gives up the native build's
        auto-update either way."""
        return "curl -fsSL https://claude.ai/install.sh | bash"

    def version_args(self) -> tuple:
        return ("--version",)  # "2.1.295 (Claude Code)"

    def login_command(self) -> Optional[str]:
        # `claude` prompts to sign in on first run — no separate login command.
        return "claude"

    def auth_evidence(self) -> str:
        """Probe the known Claude Code credential locations (honoring
        ``CLAUDE_CONFIG_DIR``) for a stored login / API key. Never raises.

        The macOS login Keychain is one of those locations: there Claude Code
        keeps its OAuth credentials in the Keychain instead of
        ``~/.claude/.credentials.json`` (see
        :func:`backend.providers.claude_usage_api._keychain_doc`), so the file
        scan below finds nothing and a fully logged-in Mac was told "no sign of a
        login was found" by the doctor on every single run. It is consulted only
        after the files come up empty, because that lookup shells out to
        ``security`` and may raise a one-time keychain prompt — nobody should pay
        for either when a file already answered the question.
        """
        import os
        from pathlib import Path

        from . import profile_home

        candidates = []
        # The own login's home: an inherited variable that names an
        # account's folder is that account's login, not this one.
        cfg = profile_home.own_home_env("claude")
        if cfg:
            candidates += [Path(cfg) / ".claude.json", Path(cfg) / ".credentials.json"]
        home = Path.home()
        candidates += [home / ".claude.json", home / ".claude" / ".credentials.json"]
        for path in candidates:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for marker in ("oauthAccount", "primaryApiKey", "claudeAiOauth"):
                if marker in text:
                    return "login state found in %s" % path
        if _keychain_login_evidence():
            return "login state found in the macOS Keychain"
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "ANTHROPIC_API_KEY is set"
        return ""

    # --- launch ----------------------------------------------------------- #
    def build_launch_command(self, ctx: LaunchContext) -> Optional[str]:
        # Launcher-less launches (plain / in-place sessions) still get the
        # activity-reporting hooks when the workdir is known — the engine's
        # Instance.Start passes it; the web relaunch path installs explicitly.
        if ctx.workdir and ctx.session_name:
            install_activity_hooks(ctx.workdir, ctx.session_name)
            pre_trust_workdir(ctx.workdir)
        if self.matches(ctx.program):
            # Seed the initial prompt as a launch argument (plain / in-place
            # sessions — the provisioned worktree launcher seeds it separately).
            # claude_launch_command only uses the seed on a fresh launch, so an
            # existing conversation is never re-seeded.
            seed = seed_prompt_expr(ctx.session_name, ctx.prompt)
            resume = ctx.resume
            thread_id = ""
            moved_in = moved_conversation(ctx.session_name) if ctx.session_name else ""
            if moved_in:
                # A session moved here from another device whose transcript
                # was placed for this folder (T-103): its FIRST launch here
                # already continues that conversation (and says so, for the
                # receiving side: core.session_handoff.continued_text).
                resume, thread_id = True, moved_in
                from . import carried

                carried.mark_launched(ctx.session_name, _MOVED_SUFFIX)
            elif resume and ctx.session_name:
                # Resume THIS window's own conversation (recorded by the
                # activity hooks) — --continue alone grabs the directory's
                # newest thread, wrong when siblings share the workdir.
                if ctx.workdir:
                    self.repair_resume_thread(ctx.session_name, ctx.workdir)
                thread_id = self.resume_thread_id(ctx.session_name)
                if not thread_id:
                    # A window with no conversation of its own has nothing to
                    # resume, and ``--continue`` would not fail there: it
                    # opens the FOLDER's newest conversation — an older,
                    # unrelated one, when the window's first launch died
                    # before its first turn (2026-12-22: a session started in
                    # a repo came up inside a weeks-old conversation of that
                    # folder). It starts fresh instead. The hooks record the
                    # id on the first turn, so only a window that never had
                    # one, or was started fresh since, gets here.
                    resume = False
            return claude_launch_command(
                ctx.program or "claude",
                resume=resume,
                skip_permissions=ctx.skip_permissions,
                seed=(" " + seed) if seed else "",
                launch_args=ctx.launch_args,
                thread_id=thread_id,
            )
        # A genuinely custom program slipped through to this provider — run it
        # as the generic base does (bare, resume with --continue).
        return super().build_launch_command(ctx)

    def repair_resume_thread(self, session_name: str, workdir: str) -> str:
        return repair_thread_marker(session_name, workdir)

    # --- peer shared sessions (backend/peer) ------------------------------ #
    def sandbox_profile(self) -> Optional[SandboxProfile]:
        return SandboxProfile(
            bin="claude",
            egress=(
                "api.anthropic.com",
                "console.anthropic.com",
                "platform.claude.com",
                "claude.ai",
                "statsig.anthropic.com",
            ),
            # A long-lived `claude setup-token` token rides in when the
            # server has one; the login itself is seeded by sandbox_extra_seed.
            passthrough_env=("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"),
            config_env="CLAUDE_CONFIG_DIR",
            config_dir=".claude",
            env=(("DISABLE_AUTOUPDATER", "1"),),
            tmpdir_env=("CLAUDE_CODE_TMPDIR",),
        )

    def sandbox_extra_seed(self, work_dir: str) -> dict:
        """A MINIMAL ``.claude.json``: the account identity and our own trust
        record for the shared folder — never the real file's projects map,
        history or settings. ``CLAUDE_CONFIG_DIR`` moves claude's global config
        to ``<dir>/.claude.json``, so both locations are seeded."""
        body = _claude_minimal_json(work_dir)
        out = {".claude.json": body, ".claude/.claude.json": body}
        creds = _claude_sandbox_credentials()
        if creds is not None:
            out[".claude/.credentials.json"] = creds
        return out

    def peer_mcp_args(self, spec) -> tuple:
        """``--mcp-config=<run>/mcp.json --strict-mcp-config
        --allowedTools=<peer tools>`` — strict so no other server (a project
        ``.mcp.json`` the peer planted in the folder, the user's own) loads."""
        from . import mcp_attach

        path = spec.write_run_file(
            mcp_attach.PEER_MCP_FILE,
            mcp_attach.peer_claude_config(spec.share_id, spec.token),
        )
        return (
            "--mcp-config=" + path,
            "--strict-mcp-config",
            "--allowedTools=" + ",".join(mcp_attach.peer_claude_tool_names()),
        )

    # --- MindFlock MCP auto-attach ----------------------------------------- #
    def mcp_launch_args(self, spec) -> tuple:
        """``--mcp-config=<run file>`` + ``--allowedTools=<read/message tools>``.

        Both in the single-token ``--opt=value`` form, and that is load-bearing:
        both options are variadic, and the seed prompt follows the launch args
        directly (:func:`claude_launch_command`), so the spaced form would
        swallow the prompt as a second config path ("MCP config file not
        found: <prompt text>" — reproduced against 2.1.289). Servers from
        ``--mcp-config`` start without an approval dialog, and the allow list
        is additive to the user's own permission rules (both verified there).
        No ``--strict-mcp-config``: the user's own servers keep loading.

        The run file also carries the user's SHARED servers
        (:meth:`shared_mcp_entries`): same-named http entries pointing at the
        one-per-machine bridge, which replace the stdio entries for this launch.
        """
        from . import mcp_attach

        path = mcp_attach.write_claude_config(
            spec,
            self.shared_mcp_entries(
                spec.workdir, client=getattr(spec, "tmux_name", "") or ""
            ),
        )
        return (
            "--mcp-config=" + path,
            "--allowedTools=" + ",".join(mcp_attach.claude_tool_names()),
        )

    def shared_mcp_entries(self, workdir: str, client: str = "") -> dict:
        """``{name: http entry}`` for the user's shared MCP servers
        (:func:`backend.providers.claude_mcp.shared_mcp_entries`); ``{}`` when
        none are shared or anything fails — the session then runs its own.
        ``client`` (the session's tmux name) names its calls at the bridge."""
        try:
            from . import claude_mcp

            return claude_mcp.shared_mcp_entries(workdir, client=client)
        except Exception:  # noqa: BLE001 — sharing is best-effort
            return {}

    def mcp_servers(self) -> list:
        """The user's MCP servers for Settings → Shared MCP servers."""
        from . import claude_mcp

        return claude_mcp.list_servers()

    # --- worktree launcher ------------------------------------------------ #
    def owns_launcher(self, ctx: LaunchContext) -> bool:
        # Claude generates the workspace launcher; in-place sessions borrow a
        # worktree and never do.
        return not ctx.in_place

    def launcher_spec(self) -> LauncherSpec:
        # The provisioned launcher's original, hardcoded vocabulary — now stated
        # as data so the generated script is byte-identical for Claude while
        # every other CLI gets its own flags instead of these.
        return LauncherSpec(
            skip_perms_flag="--dangerously-skip-permissions",
            prompt_arg="{prompt}",  # claude accepts the prompt positionally
            resume_flag="--continue",
            resume_fallback=True,
            start_check=True,
        )

    def write_launcher(self, ctx: LaunchContext) -> str:
        # Install the activity-reporting hooks alongside the launcher so the
        # very first Claude run in this worktree already announces its state and
        # arrives with the red-zone guard armed (Claude Code hot-reloads its hook
        # config mid-session, so a later re-pin also arms a running run). Pre-trusting the
        # worktree in the same breath means that first run never stalls on the
        # invisible "do you trust this folder?" gate (F2) — MindFlock created
        # the folder, so it is trusted by construction.
        if ctx.workdir and ctx.session_name:
            install_activity_hooks(ctx.workdir, ctx.session_name)
            pre_trust_workdir(ctx.workdir)
        from backend.session import provisioned

        # ``program`` is threaded through unchanged so a custom-program
        # provisioned session still launches that program. ``cache_env``
        # carries the workspace's cache env exports (None -> the built-in
        # TESTMON_ENV default).
        return provisioned.write_launcher(
            ctx.workdir,
            ctx.prompt,
            program=ctx.program or "claude",
            skip_permissions=ctx.skip_permissions,
            cache_env=ctx.cache_env,
            launch_args=ctx.launch_args,
        )

    # --- start failures ---------------------------------------------------- #
    def start_failure_patterns(self) -> tuple:
        return CLAUDE_START_FAILURES

    def turn_fault_patterns(self) -> tuple:
        return CLAUDE_TURN_FAULTS

    def start_paths(self) -> tuple:
        return CLAUDE_START_PATHS

    # --- terminal classification ------------------------------------------ #
    def trust_prompt(self) -> Optional[TrustSpec]:
        # Claude's per-folder trust gate + MCP-server confirmation. Newer Claude
        # Code phrases the folder gate as "Is this a project you created or one
        # you trust?", and 2.1.358 as "Trust this folder?" — match every
        # wording so sessions never hang at trust.
        # accept_words: 2.1.3xx rests the cursor on "No, exit" (older builds
        # on "1. Yes, I trust this folder"), so the dismisser steers onto the
        # "Yes…" option before Enter — a bare Enter would exit the agent.
        return TrustSpec(
            patterns=(
                "Do you trust the files in this folder?",
                "Is this a project you created or one you trust?",
                "Trust this repository?",
                "Trust this folder?",
                "new MCP server",
            ),
            keystroke=b"\r",
            accept_words=("yes",),
        )

    def idle_prompt_pattern(self) -> Optional[str]:
        return "No, and tell Claude what to do differently"

    def signed_out_patterns(self) -> tuple:
        # Claude Code with no login opens on its login-method menu ("Select
        # login method:" over "Claude account with subscription" / "Anthropic
        # Console account"); an expired or revoked one answers its prompt with
        # "Invalid API key · Please run /login" or "OAuth token has expired"
        # (the StopFailure hook says ``auth`` for those too).
        return (
            r"Select login method:",
            r"Please run /login",
            r"OAuth token has (?:expired|been revoked)",
        )

    def waiting_prompt_patterns(self) -> tuple:
        # Regexes (matched in the visible pane) that mean Claude Code has stopped
        # to ask you to choose — a permission prompt, plan approval, or an
        # AskUserQuestion box — as opposed to merely idle. The numbered selection
        # cursor "❯ 1." is the version-stable signal common to all of them
        # (present whichever option is highlighted), but it is only trusted when
        # ANCHORED the way Claude Code renders it: at the start of a line,
        # optionally inside the dialog's box-drawing border. A numbered list the
        # agent happens to be *printing* mid-generation ("see ❯ 1. below") never
        # sits at line start behind the cursor glyph, so it no longer matches.
        # The phrases are exact strings from the permission / AskUserQuestion UI.
        from . import dialogs

        return (
            # select-menu cursor at line start — unless the screen is one of
            # Claude Code's own menus (/model draws the same cursor list).
            r"(?m)^\s*(?:│\s*)?❯\s+\d+\." + dialogs.CLAUDE_MENU_VETO,
            "Yes, and don't ask again",  # permission box option
            "No, and tell Claude what to do differently",  # tool-permission box
            r"Type something\b",  # AskUserQuestion free-text option ("Type something." single-select, "[ ] Type something" multi-select)
            "Chat about this",  # AskUserQuestion footer
        )

    def parse_dialog(self, screen_text: str) -> Optional[dict]:
        # Permission (Bash / Edit / Tool use — an MCP tool), folder-trust, plan
        # approval and AskUserQuestion dialogs: a top rule, the heading, the
        # body, the question and "❯ 1." options (see dialogs.parse_claude,
        # pinned against golden screens).
        from . import dialogs

        return dialogs.parse_claude(screen_text)

    def dialog_kinds(self) -> tuple:
        from . import dialogs

        return tuple(dialogs.LAYOUT_KINDS["claude"])

    def input_holds(self, screen_text: str, sent: str) -> Optional[bool]:
        # The input box is the last pair of full-width rules on the screen,
        # with the prompt glyph opening its first row:
        #     ────────────
        #     ❯ text the user is composing
        #       (continuation rows indented)
        #     ────────────
        #       ⏵⏵ bypass permissions on …
        # A long paste shows as "[Pasted text #1 +40 lines]", not its text.
        lines = (screen_text or "").splitlines()
        rules = [i for i, ln in enumerate(lines) if ln.strip().startswith("──")]
        if len(rules) < 2 or rules[-1] - rules[-2] < 2:
            return None
        box = lines[rules[-2] + 1 : rules[-1]]
        first = box[0].strip()
        if not first.startswith(("❯", ">")):
            return None
        held = " ".join([first[1:]] + box[1:]).replace("\xa0", " ")
        held = " ".join(held.split())
        if not held:
            return False
        want = " ".join(str(sent or "").replace("\xa0", " ").split())
        if "[Pasted text" in held or (want and want[:40] in held):
            return True
        return None

    def input_draft(self, screen_ansi: str) -> Optional[bool]:
        # The same box as input_holds, read with its colours: the dim text
        # Claude Code puts in an empty box (`Try "fix lint errors"`, a
        # suggested next prompt) is SGR 2; what a person typed is drawn in
        # the normal colour. Only undimmed text counts. 2.1.358 draws the
        # suggestion in a middle grey instead of dim: that is no draft either.
        from . import dialogs

        raw = (screen_ansi or "").replace("\r", "").split("\n")
        plain = [dialogs.strip_ansi(ln) for ln in raw]
        rules = [i for i, ln in enumerate(plain) if ln.strip().startswith("──")]
        if len(rules) < 2 or rules[-1] - rules[-2] < 2:
            return None
        lo, hi = rules[-2] + 1, rules[-1]
        if not plain[lo].strip().startswith(("❯", ">", "!")):
            return None
        glyph = plain[lo].strip()[0]
        typed = " ".join(dialogs.undimmed_text(ln, grey=True) for ln in raw[lo:hi])
        typed = typed.replace("\xa0", " ").strip()
        if typed.startswith(glyph):
            typed = typed[1:]
        return bool(typed.strip())

    def working_pane_patterns(self) -> tuple:
        # Claude Code renders an interrupt hint on its status line for the whole
        # duration of a live turn — thinking, generating, or running a tool —
        # and it is GONE at an idle prompt. That makes "esc to interrupt" the
        # version-stable proof that the agent is working even while it burns ~0
        # local CPU (extended thinking runs server-side). Matched
        # case-insensitively against the raw bottom pane lines. The bracketed
        # "(esc to interrupt)" form and the older bare phrasing both match.
        return (r"esc to interrupt",)

    def progress_token_pattern(self) -> Optional[str]:
        # The status line shows a climbing token tally while a turn runs, e.g.
        # "· 1.2k tokens" / "↑ 15.3k tokens". Capture the number (with optional
        # k/m suffix); the web layer treats any increase as proof of work. The
        # trailing "tokens" word anchors it so an unrelated figure can't match.
        return r"([\d.,]+\s*[kmKM]?)\s*tokens"

    # --- activity signal ---------------------------------------------------- #
    def reports_activity(self) -> bool:
        # Every launch path re-pins the hooks (see install_activity_hooks), and
        # `claude agents --json` answers live where the binary supports it.
        return True

    def activity_state(self, session_name: str) -> Optional[str]:
        # Prefer Claude Code's own real-time report from `claude agents --json`
        # (never stale — it reflects the live session, including a long think
        # between tool calls that leaves the hook marker aging). Fall back to the
        # per-session hook marker when the live signal is unavailable (binary too
        # old, no conversation id recorded yet, or this session not listed).
        #
        # One exception: Claude reports ``busy`` while ANY background job it
        # started is alive, turn or no turn. When the Stop hook says the turn
        # ended and every surviving job is merely waiting (or stuck — a loop
        # that can never finish), the session is idle, not working; a job that
        # is still burning CPU or writing output keeps it working.
        live = _live_agent_state(session_name)
        if live is not None:
            if live == "working" and read_activity_marker(session_name) == "idle":
                jobs = claude_background.scan(session_name)
                if jobs and not any(j["state"] == "running" for j in jobs):
                    return "idle"
            else:
                claude_background.forget(session_name)
            return live
        claude_background.forget(session_name)
        return read_activity_marker(session_name)

    def background_jobs(self, session_name: str) -> Optional[list]:
        # The scan activity_state ran on this poll, never a fresh /proc walk.
        return claude_background.recent(session_name)

    def pending_timers(self, session_name: str, workdir: str) -> Optional[list]:
        # A /loop wakeup or a cron job reads idle with no job alive (measured,
        # see claude_timers): this window's transcript says what is armed.
        if not workdir:
            return None
        found = _session_transcript(workdir, session_name)
        return claude_timers.pending(found[2] if found else None)

    def activity_state_age(self, session_name: str) -> Optional[float]:
        # The live signal is real-time, so report a fresh age (0) — the web layer
        # then trusts a working/clarify report without re-verifying it against the
        # pane. Only when we're on the marker fallback does its real age matter,
        # so a stale working/clarify marker still triggers pane re-verification.
        if _live_agent_state(session_name) is not None:
            return 0.0
        return read_activity_marker_age(session_name)

    def install_activity_hooks(self, workdir: str, session_name: str) -> None:
        install_activity_hooks(workdir, session_name)
        # Same lifecycle spot (every launch path re-pins hooks right before
        # starting the CLI), so every launch is also pre-trusted (F2).
        pre_trust_workdir(workdir)

    def carries_conversation(self) -> bool:
        # carry_workdir copies the transcripts into the new folder's project
        # dir, where `--resume <id>` / `--continue` look.
        return True

    def device_carry(self):
        # This module's conversation_* functions (core.session_handoff).
        import sys

        return sys.modules[__name__]

    def carry_workdir(self, old: str, new: str) -> None:
        # Transcripts live per folder (projects/<slug of cwd>/<id>.jsonl).
        # Claude Code 2.1.357 finds `--resume <id>` under another folder's
        # slug too (docs/notes/spike-resume.md, A0a), but it appends to the
        # file it found, and MindFlock's own readers look the transcript up
        # by the CURRENT folder's slug: copy them over. Trust and hooks need
        # no carrying — the relaunch re-pins both.
        carry_project_dirs(old, new)

    # --- red-zone guard --------------------------------------------------- #
    def red_zone_guard(self) -> bool:
        # Claude Code's PreToolUse deny hard-blocks a zoned edit (verified under
        # --dangerously-skip-permissions and inside subagents), and MindFlock
        # owns its settings.local.json — so the guard is real, not detect-only.
        # One hook enforces both zone kinds: red (keep out) and green (only
        # here — anything outside the worktree's green zones is refused).
        return True

    def hooks_hot_reload(self) -> bool:
        # Claude Code 2.1.284 re-reads .claude/settings*.json mid-session, so a
        # running pre-feature session is armed by re-pinning, with no relaunch.
        # It is also how a STALE guard heals: the tool-hook tag carries a hash
        # of the embedded source, a hooks file with another hash reads as not
        # armed, and the reconcile loop re-pins the current one.
        return True

    def plan_supported(self) -> bool:
        return True

    def clear_context_command(self) -> Optional[str]:
        # Claude Code's built-in: clears the conversation history, same session.
        return "/clear"

    def voice_prompt_hook(self) -> bool:
        # The UserPromptSubmit hook that install_activity_hooks writes
        # consumes the session's one-shot `.next` file (armed by /send for a
        # `say: true` prompt) and prints the voice instruction, and Claude
        # Code injects that stdout as context (verified in the hooks docs
        # 2026-10-22). The /send delivery therefore never appends it here.
        return True

    def last_assistant_text(
        self,
        session_name: str,
        workdir: str,
        contains=None,
        transcript_path=None,
    ):
        return _claude_last_assistant_text(
            workdir, session_name, contains, transcript_path
        )

    # --- telemetry -------------------------------------------------------- #
    def session_tokens(
        self,
        workdir: str,
        since_ts: Optional[float],
        until_ts: Optional[float] = None,
        shared_cwd: bool = False,
        threads=None,
        other_threads=None,
    ) -> dict:
        return _claude_transcript_tokens(
            workdir, since_ts, until_ts, shared_cwd, threads, other_threads
        )

    def last_turn_snippet(self, session_name: str, workdir: str) -> Optional[str]:
        return _claude_last_turn_snippet(workdir, session_name)

    def last_prompt_snippet(self, session_name: str, workdir: str) -> Optional[str]:
        return _claude_last_prompt_snippet(workdir, session_name)

    def last_prompt_full(self, session_name: str, workdir: str) -> Optional[str]:
        return _claude_last_prompt_full(workdir, session_name)

    def find_prompt_full(
        self, session_name: str, workdir: str, prefix: str
    ) -> Optional[str]:
        return _claude_find_prompt_full(workdir, prefix, session_name)


def _keychain_login_evidence() -> bool:
    """Whether the macOS login Keychain holds Claude Code's credentials.

    Delegates to the lookup :mod:`claude_usage_api` already needs for the live
    usage token — it is darwin-only and timeout-bounded, so this costs nothing on
    Linux/WSL — and is imported lazily so an auth probe never drags the usage/HTTP
    module in just to answer "is this CLI logged in?". Any failure (no
    ``security`` binary, a denied keychain prompt, a headless session where no
    prompt can be answered) counts as no evidence: this is a hint for the doctor,
    never a gate on anything.
    """
    try:
        from . import claude_usage_api

        return bool(claude_usage_api._keychain_doc())
    except Exception:  # noqa: BLE001 — no evidence is the whole failure mode here
        return False


# --------------------------------------------------------------------------- #
# Activity markers: Claude Code hooks -> a per-session {state, ts} JSON file.
#
# install_activity_hooks() merges the hook commands below into the worktree's
# .claude/settings.local.json; each writes the shared per-session marker at
# ~/.mindflock-assistant/.activity-markers/<session>.json (the read/write and
# hook-command machinery live in the provider-agnostic activity_markers module,
# shared with Codex). The session name is resolved at FIRE time
# ($MINDFLOCK_SESSION_NAME, else tmux #{session_name}), not baked in, so copies
# sharing a worktree each attribute their own events. Claude Code 2.1.284 HOT-
# RELOADS this config mid-session (mid-turn), so a re-pin arms a running session
# with no relaunch — which is what lets the red-zone guard's tool hooks take
# effect on the very next tool call.
# --------------------------------------------------------------------------- #

# Which hook event maps to which reported state. PreToolUse keeps "working"
# fresh on every tool call; PostToolUse fires when a tool CALL RETURNS,
# refreshing "working" at the start of the think-before-the-next-tool stretch —
# the gap that previously left the marker to age out mid-turn (the classic
# "thinking reads as idle"). It buys a fresh marker-trust window into that
# stretch; the pane/status-line layer covers the rest of a long think.
#
# PermissionRequest (added; Claude Code >= 2.x) fires the instant Claude blocks
# on a tool-permission dialog -> clarify, an explicit signal that no longer
# depends on the Notification timing. Notification still maps to clarify for
# plan/question prompts, but NOT every Notification means "needs input": Claude
# Code also fires one ~60s after the session goes idle ("Claude is waiting for
# your input"), so the Notification hook inspects its stdin payload and skips
# idle-timeout notifications (G1); see activity_markers.notification_hook_command().
#
# SessionEnd (added) fires when the CLI process exits (logout / prompt_input_exit
# / clear / …) -> idle, an explicit "turn/session is over" signal to complement
# the exit-marker + stale-marker death inference.
_HOOK_EVENT_STATES = (
    ("Stop", "idle"),
    ("SessionEnd", "idle"),
    ("UserPromptSubmit", "working"),
    ("PreToolUse", "working"),
    ("PostToolUse", "working"),
    # A failed tool fires PostToolUseFailure (payload: error, is_interrupt; no
    # tool_response). It refreshes "working" like PostToolUse AND is where the
    # tool-feed records a fail, so the stat-diff backstop can catch a breach a
    # crashing command still made.
    ("PostToolUseFailure", "working"),
    ("PermissionRequest", "clarify"),
    ("Notification", "clarify"),
)

# Which hook events run the red-zone guard + tool feed, and in which phase.
# PreToolUse denies zoned edits; PostToolUse/PostToolUseFailure run the Bash
# stat-diff backstop. These are the events that carry the guard code.
# "pre-gate": Claude Code's PreToolUse takes a rewritten command
# (`updatedInput`), so it also runs the heavy-job gate (agents' test runs and
# builds through `mindflock slot`, pytest -n capped — _tool_hook_src).
_TOOL_HOOK_EVENTS = (
    ("PreToolUse", "pre-gate"),
    ("PostToolUse", "post"),
    ("PostToolUseFailure", "fail"),
)


# --------------------------------------------------------------------------- #
# Live activity signal: `claude agents --json` (Claude Code >= 2.x).
#
# Claude Code reports the real-time state of every live session (interactive and
# background) via `claude agents --json`. Unlike the hook marker — which only
# refreshes when an event fires and goes stale during a long think between tool
# calls — this reflects the session as it is *now*, so it is the preferred
# signal, with the hook marker (then pane/CPU inspection) as the fallback the
# web layer already applies. We correlate a JSON entry to a MindFlock tmux
# session by the conversation id its hooks recorded (thread_markers) — the one
# field that uniquely identifies a session (cwd is shared by sibling windows).
# Best-effort and TTL-cached so a whole poll cycle spawns the binary at most
# once; any failure (binary missing/old, session not listed, no id yet) returns
# nothing and the caller falls back. MINDFLOCK_DISABLE_AGENTS_JSON=1 turns it off.
# --------------------------------------------------------------------------- #
_AGENTS_JSON_TTL = 2.0
# While memory reads low or critical (backend.memory_pressure), the map is
# served for this long instead. Each probe starts a node process: 0.2 s, 220 ms
# of CPU and 167 MB peak RSS measured on the owner's box (2026-11-19), paged
# back in from swap every time when memory is short. The instances tick asks
# every 4 s, so the probe runs every other tick (8 s, not 4 s): the live state,
# its "blocked on you" included, can read up to ~4 s later than at normal
# memory. The Notification hook's marker and the web layer's dialog watch
# still see a prompt on their own cadence.
_AGENTS_JSON_TTL_LOW = 6.0
_AGENTS_JSON_TIMEOUT = 8.0


def _agents_json_ttl() -> float:
    """:data:`_AGENTS_JSON_TTL`, or :data:`_AGENTS_JSON_TTL_LOW` while memory
    reads low (the level is cached ~2 s; unknown is not low). Never raises."""
    try:
        from backend import memory_pressure

        if memory_pressure.is_low():
            return _AGENTS_JSON_TTL_LOW
    except Exception:  # noqa: BLE001
        pass
    return _AGENTS_JSON_TTL


# Keep serving the last SUCCESSFUL live map through a transient probe failure
# (slow/timing-out binary, a single non-zero exit) rather than blanking every
# session's live signal to marker-fallback on one hiccup — mirrors the
# last-good grace in claude_usage_api.live_usage.
_AGENTS_JSON_GRACE = 30.0
_agents_lock = threading.Lock()
_agents_cache = {
    "at": float("-inf"),
    "map": {},
    "good": {},
    "good_at": float("-inf"),
    # True while a probe subprocess is outstanding. The TTL (2s) is shorter than
    # the probe timeout (8s), so without this flag every poll during one slow
    # probe would re-claim the expired cache and spawn ANOTHER concurrent
    # `claude agents --json` — a thundering herd of subprocesses.
    "inflight": False,
}


def _map_agents_entry(e: dict) -> Optional[str]:
    """Normalize one ``claude agents --json`` entry to working/idle/clarify/None.

    Background sessions carry ``state`` (observed: working/blocked/done/failed/
    stopped); interactive sessions carry ``status`` (observed: busy/idle). A
    ``waitingFor`` reason (permission prompt / input needed / dialog open) means
    the session is blocked on the human -> clarify. Anything unrecognized -> None
    (fall back to the marker rather than guess a state)."""
    state = str(e.get("state") or "").strip().lower()
    if state:
        if state in ("working", "running", "busy"):
            return "working"
        if state == "blocked":
            return "clarify"
        if state in ("done", "completed", "idle", "stopped", "failed", "cancelled"):
            return "idle"
    if e.get("waitingFor"):
        return "clarify"
    status = str(e.get("status") or "").strip().lower()
    if status:
        if status in (
            "busy",
            "working",
            "running",
            "generating",
            "thinking",
            "tool_execution",
            "compacting",
        ):
            return "working"
        if status in ("waiting", "blocked", "needs-input", "needs_input"):
            return "clarify"
        if status in ("idle", "ready", "done", "completed"):
            return "idle"
    return None


#: The same cache per config dir other than the ambient login's (a probe
#: asked with ``CLAUDE_CONFIG_DIR``: Claude Code lists only the sessions of
#: its own config dir). The ambient one stays :data:`_agents_cache`.
_agents_caches_by_dir: dict = {}


def _agents_cache_for(config_dir: str) -> dict:
    """(with ``_agents_lock`` held) The cache of ``config_dir``'s list:
    :data:`_agents_cache` for ``""`` (the ambient login), else its own."""
    if not config_dir:
        return _agents_cache
    cache = _agents_caches_by_dir.get(config_dir)
    if cache is None:
        cache = {
            "at": float("-inf"),
            "map": {},
            "good": {},
            "good_at": float("-inf"),
            "inflight": False,
        }
        _agents_caches_by_dir[config_dir] = cache
    return cache


def _agents_state_map(config_dir: str = "") -> dict:
    """``{claude_session_uuid: state}`` from ``claude agents --json``, TTL-cached.

    ``config_dir``: ask the list of the sessions launched with that
    ``CLAUDE_CONFIG_DIR`` (Claude Code lists only its own config dir's),
    cached apart; ``""`` = the ambient login, run with the server's own
    environment exactly as before.

    Never raises; returns ``{}`` when disabled, when the binary is missing/old,
    or on any error — the caller then uses the hook marker. The subprocess runs
    OUTSIDE the lock so a slow/timing-out binary never serializes the web poll;
    the lock only guards the tiny check-and-claim + store."""
    if os.environ.get("MINDFLOCK_DISABLE_AGENTS_JSON"):
        return {}
    import time

    config_dir = str(config_dir or "")
    now = time.time()
    with _agents_lock:
        cache = _agents_cache_for(config_dir)
        if now - cache["at"] <= _agents_json_ttl():
            return cache["map"]
        # A probe is already outstanding (it may run up to the 8s timeout, well
        # past the 2s TTL): serve the stale cached map rather than spawning
        # another concurrent subprocess. ``.get`` tolerates a partial cache dict.
        if cache.get("inflight"):
            return cache["map"]
        # Claim this refresh; concurrent pollers use the (slightly stale) cached
        # map until it lands, rather than each spawning the binary.
        cache["at"] = now
        cache["inflight"] = True
    m: dict = {}
    ok = False
    try:
        import json
        import subprocess

        argv = ["claude", "agents", "--json"]
        extra: dict = {}
        if config_dir:
            extra["env"] = dict(os.environ, CLAUDE_CONFIG_DIR=config_dir)
        if helper_skip_reason(argv, env=extra.get("env")):
            # The login is about to expire: a failed probe (the last good map
            # for its grace, then the hook marker) rather than a renewal.
            raise RuntimeError("helper run skipped")
        cp = subprocess.run(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_AGENTS_JSON_TIMEOUT,
            **extra,
        )
        if cp.returncode == 0:
            arr = json.loads(cp.stdout.decode("utf-8", "replace") or "[]")
            if isinstance(arr, list):
                ok = True  # a clean probe (even an empty list = genuinely idle)
                for e in arr:
                    if not isinstance(e, dict):
                        continue
                    sid = str(e.get("sessionId") or "")
                    st = _map_agents_entry(e)
                    if sid and st:
                        m[sid] = st
    except Exception:  # noqa: BLE001 — any failure -> grace/marker fallback
        ok = False
        m = {}
    now2 = time.time()
    with _agents_lock:
        cache = _agents_cache_for(config_dir)
        # The probe is done (success, failure, or timeout — the except above is
        # total) — release the in-flight claim so the NEXT expiry can re-probe.
        cache["inflight"] = False
        # Re-stamp the attempt time to when the (possibly slow) probe FINISHED so
        # a binary that runs near its timeout isn't re-spawned on the very next
        # poll — one probe per TTL, measured from completion, not claim.
        cache["at"] = now2
        if ok:
            cache["map"] = m
            cache["good"] = m
            cache["good_at"] = now2
            return m
        # Probe failed: reuse the last good live map for a grace window instead
        # of wiping it (which would flip every live session to marker-fallback).
        # ``.get`` defaults keep a hand-constructed/partial cache dict from
        # raising here (the module global always carries these keys).
        good = cache.get("good") or {}
        good_at = cache.get("good_at", float("-inf"))
        if good and (now2 - good_at) < _AGENTS_JSON_GRACE:
            cache["map"] = good
            return good
        cache["map"] = {}
        return {}


def _live_agent_state(session_name: str) -> Optional[str]:
    """Claude Code's real-time state for this tmux session via
    ``claude agents --json``, correlated by the conversation id recorded for the
    session, or None when unavailable (no id yet, binary too old, not listed)."""
    try:
        from . import thread_markers

        sid = thread_markers.read(session_name)
        if not sid:
            return None
        return _agents_state_map().get(sid)
    except Exception:  # noqa: BLE001
        return None


def install_activity_hooks(workdir: str, session_name: str) -> None:
    """Merge MindFlock's activity-reporting hooks into the worktree's
    ``.claude/settings.local.json`` (creating it if needed).

    Delegates the JSON merge to the shared
    :func:`activity_markers.merge_activity_hooks` (Codex installs the same way
    into ``.codex/hooks.json``); the Claude-specific parts are the file path,
    routing ``Notification`` through the payload-inspecting hook, and adding the
    settings file to ``.git/info/exclude`` so a plain/in-place session never
    shows it as a dirty file. Merge, never clobber: only prior MindFlock entries
    are replaced, so re-installing with a new session name is idempotent.
    Best-effort: any failure is swallowed — activity detection just falls back
    to pane hashing.
    """
    import os
    from pathlib import Path

    try:
        if not workdir or not session_name or not os.path.isdir(workdir):
            return
        settings_path = Path(workdir) / ".claude" / "settings.local.json"
        # A tree nobody here vouched for (someone else's pull request): its
        # launch reads no settings file of the tree at all
        # (ClaudeProvider.tree_config_off_args), so MindFlock's hooks and
        # status line go to a file OUTSIDE it, the tree's .claude is never
        # read or written, and the status line never chains to a project
        # command (providers/tree_guard).
        from . import tree_guard as _tg

        tree_untrusted = bool(_tg.untrusted(tmux_name=session_name, workdir=workdir))
        if tree_untrusted:
            outside = _tg.own_settings_path(session_name)
            if not outside:
                return
            settings_path = Path(outside)
        # record_thread defaults True: the Claude hook also persists the
        # payload's session_id as this window's resume-thread marker (the id
        # `claude --resume <id>` targets after a crash). tool_hook_events carries
        # the red-zone guard on the Pre/Post events; resist_disable_all has the
        # merge write disableAllHooks:false so a project-level `true` can't
        # silently disarm the guard.
        merge_activity_hooks(
            settings_path,
            _HOOK_EVENT_STATES,
            session_name,
            notification_event="Notification",
            tool_hook_events=dict(_TOOL_HOOK_EVENTS),
            resist_disable_all=True,
        )
        if not tree_untrusted:
            _ensure_git_excluded(workdir, ".claude/settings.local.json")
        # Claude's own state reports (claude_signals): the StopFailure hook
        # and the chaining statusLine feed, same file, same re-pin. After the
        # activity merge, which never touches either (StopFailure is not in
        # _HOOK_EVENT_STATES), so a steady-state re-pin writes nothing.
        try:
            from . import claude_signals

            claude_signals.merge_signals(
                settings_path, workdir, project=not tree_untrusted
            )
        except Exception:  # noqa: BLE001 — a signal feed never breaks a launch
            pass
    except Exception:  # noqa: BLE001 — never break a launch over hook install
        pass
    # Best-effort: write this worktree's guard file so a zone already set on the
    # repo is enforced from the very first tool call (lazy import; never raises).
    try:
        from backend.config import red_zones as _red_zones

        _red_zones.sync_for_workdir(workdir)
    except Exception:  # noqa: BLE001 — guard sync is enrichment only
        pass


# --------------------------------------------------------------------------- #
# Pre-trust (roadmap F2): Claude Code gates every new folder behind a
# "Do you trust the files in this folder?" dialog, recorded per project in the
# user config as ``projects.<abs-path>.hasTrustDialogAccepted``. MindFlock
# *creates* the worktree, so it is trusted by construction — seed that flag
# before launch and the first run never stalls invisibly at the gate.
#
# Claude Code 2.1.3xx asks "Trust this repository?" for the repo a worktree
# belongs to, and keeps the Yes under the MAIN checkout's path. The owner's
# call (2026-12-25): starting a session in a repo trusts that repo, so its
# entry is seeded too. It outlives the session, and plain ``claude`` in the
# repo no longer asks either.
# --------------------------------------------------------------------------- #
def _claude_user_config_paths():
    """The ``.claude.json`` user-config file(s) to seed, most specific first.

    ``MINDFLOCK_CLAUDE_JSON`` overrides everything (tests point it at a tmp
    file so the real user config is never touched); otherwise an explicit
    ``CLAUDE_CONFIG_DIR`` is seeded alongside the default ``~/.claude.json``.
    """
    import os

    override = os.environ.get("MINDFLOCK_CLAUDE_JSON")
    if override:
        return [override]
    from . import profile_home

    paths = []
    cfg = profile_home.own_home_env("claude")
    if cfg:
        paths.append(os.path.join(os.path.expanduser(cfg), ".claude.json"))
    home = os.path.join(os.path.expanduser("~"), ".claude.json")
    if home not in paths:
        paths.append(home)
    # Every claude auth-profile account dir too. Trust is a property of the
    # FOLDER, not of an identity — MindFlock created the worktree, so it is
    # trusted no matter which login opens it — and a session pinned to an
    # account reads that account's config, where an unseeded entry means the
    # run stalls at an invisible "do you trust this folder?" gate. Seeding all
    # of them is idempotent and needs no knowledge of which one will run.
    try:
        from . import auth_profiles

        for d in auth_profiles.claude_account_root_map():
            p = os.path.join(d, ".claude.json")
            if p not in paths:
                paths.append(p)
    except Exception:  # noqa: BLE001 — pre-trust is best-effort
        pass
    return paths


def pre_trust_workdir(workdir: str) -> None:
    """Mark ``workdir``, and the repository it is a worktree of, as trusted in
    Claude Code's user config (F2).

    Merge, never clobber: only ``projects.<path>.hasTrustDialogAccepted``
    is added/updated; every other key (and every other project entry) is
    preserved byte-for-byte in JSON terms. An unparseable config is left
    untouched (better a trust prompt than a destroyed user config), and an
    already-trusted entry means no write at all. Best-effort: never raises.
    """
    import os

    try:
        if not workdir or not os.path.isdir(workdir):
            return
        folders = [os.path.realpath(workdir)]
        repo = _main_checkout(folders[0])
        if repo:
            folders.append(repo)
        for path in _claude_user_config_paths():
            _merge_claude_trust(path, *folders)
    except Exception:  # noqa: BLE001 — never break a launch over pre-trust
        pass


def _main_checkout(workdir: str) -> str:
    """The main checkout of the linked git worktree ``workdir``, or ``""``.

    Read from git's own files, without running git. ``""`` for a main
    checkout, a submodule, a bare repo, and a ``.git`` file git itself did not
    write: the repo has to name this worktree back, so a crafted folder cannot
    have some other repo trusted. Never the home folder or a folder above it,
    which would cover far more than one repo."""
    import os

    def line(*parts: str) -> str:
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.readline().strip()

    try:
        dotgit = os.path.join(workdir, ".git")
        head = line(dotgit)
        if not head.startswith("gitdir:"):
            return ""
        gdir = os.path.realpath(os.path.join(workdir, head[len("gitdir:") :].strip()))
        common = os.path.realpath(os.path.join(gdir, line(gdir, "commondir")))
        back = os.path.realpath(os.path.join(gdir, line(gdir, "gitdir")))
    except (OSError, ValueError):
        return ""
    if back != os.path.realpath(dotgit) or os.path.basename(common) != ".git":
        return ""
    if os.path.dirname(gdir) != os.path.join(common, "worktrees"):
        return ""
    repo = os.path.dirname(common)
    home = os.path.realpath(os.path.expanduser("~"))
    if home == repo or home.startswith(repo.rstrip(os.sep) + os.sep):
        return ""
    return repo


def _merge_claude_trust(path: str, *folders: str) -> None:
    """Set ``projects[folder].hasTrustDialogAccepted = true`` for each of
    ``folders`` in one config file, writing atomically (tmp + rename) so a concurrent Claude never sees
    a half-written file. Skips silently when the existing JSON won't parse."""
    import json
    import os

    try:
        raw = open(path, encoding="utf-8").read()
    except OSError:
        raw = ""
    data = {}
    if raw.strip():
        try:
            data = json.loads(raw)
        except ValueError:
            return  # user config we can't parse — never clobber it
        if not isinstance(data, dict):
            return
    projects = data.get("projects")
    if not isinstance(projects, dict):
        projects = {}
        data["projects"] = projects
    changed = False
    for folder in folders:
        entry = projects.get(folder)
        if not isinstance(entry, dict):
            entry = {}
            projects[folder] = entry
        if entry.get("hasTrustDialogAccepted") is not True:
            entry["hasTrustDialogAccepted"] = True
            changed = True
    if not changed:
        return  # already trusted — leave the file alone
    tmp = path + ".mindflock-tmp"
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def remove_trust_entry(workdir: str) -> None:
    """Garbage-collect the trust entry ``pre_trust_workdir`` added (G3).

    Called from the session delete/cleanup paths, so ``~/.claude.json`` doesn't
    accumulate one dead ``projects`` entry per worktree forever. Deliberately
    conservative: only the exact realpath key is ever removed, and only when
    MindFlock plausibly owns it — the path sits under the managed
    ``~/.mindflock/worktrees`` tree, or the directory no longer exists (it was
    just deleted). Every other key and project entry is preserved verbatim in
    JSON terms; an unparseable config is a no-op. Best-effort: never raises.
    """
    import os

    try:
        if not workdir:
            return
        real = os.path.realpath(workdir)
        under_managed = False
        try:
            from backend.session.git.worktree import get_worktree_directory

            root = os.path.realpath(get_worktree_directory())
            under_managed = bool(root) and real.startswith(root.rstrip(os.sep) + os.sep)
        except Exception:  # noqa: BLE001 — no config dir -> rely on existence
            under_managed = False
        if not under_managed and os.path.isdir(real):
            return  # a live dir outside our worktrees tree is not ours to touch
        for path in _claude_user_config_paths():
            _remove_claude_trust(path, real)
    except Exception:  # noqa: BLE001 — GC is best-effort, never break cleanup
        pass


def _remove_claude_trust(path: str, workdir: str) -> None:
    """Delete ``projects[workdir]`` from one config file, writing atomically
    (tmp + rename) like :func:`_merge_claude_trust`. Missing file, missing
    entry, or unparseable JSON = no-op; nothing else is modified."""
    import json
    import os

    try:
        raw = open(path, encoding="utf-8").read()
    except OSError:
        return
    if not raw.strip():
        return
    try:
        data = json.loads(raw)
    except ValueError:
        return  # user config we can't parse — never clobber it
    if not isinstance(data, dict):
        return
    projects = data.get("projects")
    if not isinstance(projects, dict) or workdir not in projects:
        return
    del projects[workdir]
    tmp = path + ".mindflock-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def _ts_epoch(s) -> Optional[float]:
    """Parse a transcript entry's ISO ``timestamp`` to epoch seconds (or None)."""
    return ts_epoch(s)


def _project_slug(workdir: str) -> str:
    """The ``projects/<slug>`` dir name Claude Code keeps ``workdir``'s
    transcripts under: every non-alphanumeric character becomes ``-``."""
    import re

    return re.sub(r"[^a-zA-Z0-9]", "-", workdir)


def carry_project_dirs(old: str, new: str) -> None:
    """COPY ``old``'s transcript dirs (every config root that has one) to
    ``new``'s slug beside them, so ``--resume <id>`` launched in ``new`` finds
    the thread. A copy, not a move: the old folder's history survives a move
    undone by hand. Merges into an existing target; best-effort per root."""
    import os
    import shutil

    if not old or not new or _project_slug(old) == _project_slug(new):
        return
    for proj in _claude_project_dirs(old):
        dst = os.path.join(os.path.dirname(proj), _project_slug(new))
        try:
            shutil.copytree(proj, dst, dirs_exist_ok=True)
        except Exception as err:  # noqa: BLE001 — never fail a move over history
            from backend import log

            if log.ErrorLog is not None:
                log.ErrorLog.Printf("carry %s -> %s failed: %v", proj, dst, err)


# --------------------------------------------------------------------------- #
# Carrying a conversation to another device (T-103, docs/placement.md)
# --------------------------------------------------------------------------- #
# Where one conversation's files live under a config dir, and where they go
# under the target's: the CLI-specific half of a move. The engine and the web
# core (``core.session_handoff``) only move the files these name.
#
# - ``transcript/<id>.jsonl``  ↔  ``projects/<slug of the workdir>/<id>.jsonl``
#   (the spike, A0: place it under the NEW folder's slug, then
#   ``--resume <id>`` continues it there);
# - ``todos/<id>-<…>.json``    ↔  ``todos/<id>-<…>.json``;
# - ``file-history/<id>/<…>``  ↔  ``file-history/<id>/<…>`` (the rewind
#   history; the conversation resumes without it, so it is optional).
#
# A login file is never one of them, whatever its folder: the names below
# are refused on both sides.

#: Login and account files of Claude Code: never part of a moved conversation.
CONVERSATION_NEVER = frozenset(
    {".credentials.json", ".claude.json", "claude.json", "auth.json"}
)
#: How deep the file-history folder of one conversation is walked.
_FILE_HISTORY_DEPTH = 4
#: A plain file or folder name inside the carried folders (a full match,
#: and :func:`carried.portable`: see :func:`_name_ok`).
_CONVERSATION_NAME = re.compile(r"[A-Za-z0-9_@+=-][A-Za-z0-9._@+=-]{0,199}")


def valid_conversation_id(session_id: str) -> bool:
    """A conversation id as Claude Code writes it (a UUID); anything else is
    refused, so an id can never be a path (:func:`carried.valid_id`)."""
    from . import carried

    return carried.valid_id(session_id)


def _name_ok(name) -> bool:
    """One file or folder name of a carried conversation: the name shape in
    full, writable on any of the person's computers (no Windows device
    name, no trailing dot or space), never a login file."""
    from . import carried

    return (
        isinstance(name, str)
        and _CONVERSATION_NAME.fullmatch(name) is not None
        and carried.portable(name)
        and name.lower() not in CONVERSATION_NEVER
    )


def conversation_matches(program: str) -> bool:
    """Whether ``program`` runs Claude Code (not a wrapper)."""
    return ClaudeProvider().matches(program)


def conversation_config_dir(profile_id: str = "") -> str:
    """The config dir a Claude launch of a session with ``profile_id`` reads
    (its account's dir, else the own login's home, ``profile_home.own_home``):
    the same answer the launch's auth overlay gives, read without provisioning
    anything. ``""`` when it can't be told."""
    env: dict = {}
    try:
        from . import auth_profiles

        prof = auth_profiles.get_profile(
            auth_profiles.effective_profile_id(profile_id or "")
        )
        env, _args = auth_profiles.overlay_for("claude", prof)
    except Exception:  # noqa: BLE001 — no profile layer: the ambient home
        env = {}
    if env.get("CLAUDE_CONFIG_DIR"):
        return os.path.expanduser(env["CLAUDE_CONFIG_DIR"])
    from . import profile_home

    return profile_home.own_home("claude")


def _plain_file(path: str) -> bool:
    import stat as _stat

    try:
        return _stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def conversation_files(config_dir: str, workdir: str, session_id: str) -> list:
    """``[(kind, wire path, absolute path)]`` of conversation ``session_id``
    under ``config_dir``: its transcript first (``workdir``'s slug, else any
    folder's), then its todos and file history. Regular files only (a link
    is never followed), never a login file. ``[]`` without a transcript."""
    if not config_dir or not valid_conversation_id(session_id):
        return []
    want = session_id + ".jsonl"
    projects = os.path.join(config_dir, "projects")
    transcript = ""
    if workdir:
        p = os.path.join(projects, _project_slug(workdir), want)
        if _plain_file(p) and not os.path.islink(os.path.dirname(p)):
            transcript = p
    if not transcript:
        try:
            slugs = sorted(os.listdir(projects))
        except OSError:
            slugs = []
        for s in slugs:
            p = os.path.join(projects, s, want)
            if _plain_file(p) and not os.path.islink(os.path.dirname(p)):
                transcript = p
                break
    if not transcript:
        return []
    out = [("transcript", "transcript/" + want, transcript)]
    todos = os.path.join(config_dir, "todos")
    try:
        names = sorted(os.listdir(todos)) if not os.path.islink(todos) else []
    except OSError:
        names = []
    for n in names:
        if (
            n.startswith(session_id + "-")
            and n.endswith(".json")
            and _name_ok(n)
            and _plain_file(os.path.join(todos, n))
        ):
            out.append(("todos", "todos/" + n, os.path.join(todos, n)))
    hist = os.path.join(config_dir, "file-history", session_id)
    if os.path.isdir(hist) and not os.path.islink(hist):
        for d, dirs, files in os.walk(hist, followlinks=False):
            rel_dir = os.path.relpath(d, hist)
            depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1
            dirs[:] = sorted(
                x
                for x in dirs
                if depth < _FILE_HISTORY_DEPTH
                and _name_ok(x)
                and not os.path.islink(os.path.join(d, x))
            )
            for f in sorted(files):
                full = os.path.join(d, f)
                if not _name_ok(f) or not _plain_file(full):
                    continue
                rel = os.path.relpath(full, hist).replace(os.sep, "/")
                out.append(
                    ("file-history", "file-history/%s/%s" % (session_id, rel), full)
                )
    return out


def conversation_dest(config_dir: str, workdir: str, session_id: str, wire: str):
    """``(history folder, destination)`` for a carried file's wire path
    under the TARGET's ``config_dir``, the transcript at ``workdir``'s slug —
    or None when the name is not one :func:`conversation_files` makes (a
    ``..``, an absolute path, another conversation's file, a login file,
    an odd character): names come from another device."""
    if (
        not config_dir
        or not workdir
        or not valid_conversation_id(session_id)
        or not isinstance(wire, str)
        or "\\" in wire
        or wire.startswith("/")
    ):
        return None
    parts = wire.split("/")
    if any(not p or p in (".", "..") for p in parts):
        return None
    if any(p.lower() in CONVERSATION_NEVER for p in parts):
        return None
    if parts[0] == "transcript":
        if parts[1:] != [session_id + ".jsonl"]:
            return None
        root = os.path.join(config_dir, "projects")
        return root, os.path.join(root, _project_slug(workdir), parts[1])
    if parts[0] == "todos":
        if (
            len(parts) != 2
            or not _name_ok(parts[1])
            or not parts[1].startswith(session_id + "-")
            or not parts[1].endswith(".json")
        ):
            return None
        root = os.path.join(config_dir, "todos")
        return root, os.path.join(root, parts[1])
    if parts[0] == "file-history":
        rest = parts[2:]
        if (
            len(parts) < 3
            or parts[1] != session_id
            or len(rest) > _FILE_HISTORY_DEPTH + 1
            or not all(_name_ok(p) for p in rest)
        ):
            return None
        root = os.path.join(config_dir, "file-history")
        return root, os.path.join(root, session_id, *rest)
    return None


#: The suffix of the per-session file beside the thread markers that names
#: the conversation a session MOVED here continues
#: (``core.session_handoff.receive_conversation`` placed its transcript;
#: :mod:`backend.providers.carried`). On disk, so a restart between the
#: placement and the first launch still resumes it.
_MOVED_SUFFIX = ".claude-moved"


def expect_moved_conversation(session_name: str, thread_id: str) -> None:
    """The launches of ``session_name`` here resume ``thread_id`` while it
    is the session's current thread, until the move is released (Claude
    Code tells the model about the new folder itself, spike A0)."""
    from . import carried

    carried.expect(session_name, thread_id, _MOVED_SUFFIX)


def forget_moved_conversation(session_name: str) -> None:
    from . import carried

    carried.forget(session_name, _MOVED_SUFFIX)


def moved_conversation(session_name: str) -> str:
    from . import carried

    return carried.current(session_name, _MOVED_SUFFIX)


def moved_resumed(session_name: str) -> str:
    """The carried conversation's id once a launch command that resumes it
    was built (:func:`carried.mark_launched`), else ``""``. Not proof that
    the agent resumed it: :func:`moved_resume_seen` is."""
    from . import carried

    return carried.launched(session_name, _MOVED_SUFFIX)


def launched_config_dir(session_name: str, profile_id: Optional[str] = None) -> str:
    """The ``CLAUDE_CONFIG_DIR`` the agent in tmux session ``session_name``
    was launched with: the account its launch record names
    (``auth_profiles.LAUNCH_RECORD_OPTION``, read by
    ``profile_home._launch_profile``), or, with no record, the stored
    profile ``profile_id`` of the session (None: unknown). Its dir is what
    the launch's own overlay sets (``auth_profiles.overlay_for``); ``""``
    for the ambient login, which launches with the server's own
    environment. Never raises."""
    try:
        from . import auth_profiles as ap
        from . import profile_home

        launched = profile_home._launch_profile(session_name)
        if launched is None:
            if profile_id is None:
                return ""
            launched = ap.effective_profile_id(profile_id)
        if not launched or launched == ap.AMBIENT_ID:
            return ""
        prof = ap.get_profile(launched)
        if prof is None:
            return ""
        env, _args = ap.overlay_for("claude", prof)
        cfg = str(env.get("CLAUDE_CONFIG_DIR") or "").strip()
        return os.path.expanduser(cfg) if cfg else ""
    except Exception:  # noqa: BLE001
        return ""


def moved_resume_seen(
    session_name: str, thread_id: str, profile_id: Optional[str] = None
) -> bool:
    """The runtime proof that the agent launched for a moved session is IN
    the carried conversation: Claude Code's own list of its live sessions
    (``claude agents --json``, :func:`_agents_state_map`) names that
    conversation id. ``--resume <id>`` keeps the id (spike A0), and a resume
    that finds no transcript exits ("No conversation found", spike A0), so a
    live session with that id is the resumed one. The list is asked with
    the config dir the agent was launched with
    (:func:`launched_config_dir`; ``profile_id``: the copy's stored
    profile, used when its tmux session has no launch record): Claude Code
    lists only its own config dir's sessions. False while it is not listed
    (not yet, not at all, the list unavailable). Never raises."""
    try:
        if not thread_id:
            return False
        cfg = launched_config_dir(session_name, profile_id)
        return thread_id in (_agents_state_map(cfg) if cfg else _agents_state_map())
    except Exception:  # noqa: BLE001
        return False


def _claude_project_dirs(workdir: str):
    """Claude Code transcript project dirs for ``workdir``, across every
    ``~/.claude*`` config root (plus ``$CLAUDE_CONFIG_DIR`` and each claude
    auth-profile account dir) — wrappers, alternate installs, and per-account
    profiles all keep separate config dirs. Existing dirs only."""
    import os

    if not workdir:
        return []
    encoded = _project_slug(workdir)
    home = os.environ.get("HOME", "") or (
        os.path.expanduser("~") if os.name == "nt" else ""
    )
    roots = set()
    cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    if cfg:
        roots.add(cfg)
    if home and os.path.isdir(home):
        for name in os.listdir(home):
            if name.startswith(".claude"):
                d = os.path.join(home, name)
                if os.path.isdir(d):
                    roots.add(d)
    # Account-profile dirs live under ~/.mindflock/accounts — outside the
    # ~/.claude* sweep — so without this a work-account session would report
    # zero tokens.
    try:
        from backend.providers import auth_profiles

        roots.update(auth_profiles.claude_account_roots())
    except Exception:  # noqa: BLE001 — profiles are enrichment only
        pass
    out = []
    for root in roots:
        proj = os.path.join(root, "projects", encoded)
        if os.path.isdir(proj):
            out.append(proj)
    return out


# --------------------------------------------------------------------------- #
# Latest-turn snippet (L3 / J3 second half): the newest assistant/user message
# from the same transcript JSONL the token telemetry reads, reduced to one
# ≤120-char line for the N-parallel-sessions triage view. Mtime-guarded cache
# (~10s) so the 4s UI poll costs one stat pass, not a parse.
# --------------------------------------------------------------------------- #
_LAST_TURN_TTL = 10.0
_LAST_TURN_TAIL_BYTES = 128 * 1024  # newest entries live at the file's end
# Deeper window for user-prompt scans: the prompt sits BEFORE the whole
# turn's tool output, which can run to megabytes (see _snippet_from_transcript).
_LAST_PROMPT_TAIL_BYTES = 8 * 1024 * 1024
_LAST_TURN_CACHE = (
    {}
)  # workdir -> {"checked": epoch, "sig": (path, mtime, size), "snippet": str|None}
_LAST_TURN_CACHE_MAX = 512  # one entry per workdir


#: Block size of :func:`_tail_lines`' backward read.
_TAIL_CHUNK = 64 * 1024


def _tail_lines(path: str, size: int, max_bytes: int):
    """The lines of the last ``max_bytes`` of ``path`` (as of ``size``),
    NEWEST FIRST, each decoded (utf-8, errors replaced). When the window starts
    mid-file its first line is cut mid-entry and is dropped. Raises OSError.

    Reads backward in :data:`_TAIL_CHUNK` blocks, so a caller that stops at the
    first match (the usual case: the newest prompt sits near the end) holds
    one block plus one line — not the whole window. The old shape (read the
    window, decode it, ``splitlines()``) held ~3x the window at once: 40-56 MB
    per call on real transcripts, every snapshot poll of every working
    session, and those transient peaks in worker threads are what grew the
    server's malloc arenas to ~1 GB RSS."""
    with open(path, "rb") as f:
        start = max(0, size - max_bytes)
        pos = size
        carry: list = []  # pieces of the line being assembled, newest first
        while pos > start:
            n = min(_TAIL_CHUNK, pos - start)
            pos -= n
            f.seek(pos)
            buf = f.read(n)
            parts = buf.split(b"\n")
            if len(parts) == 1:
                carry.append(buf)
                continue
            carry.append(parts[-1])
            yield b"".join(reversed(carry)).decode("utf-8", "replace")
            for part in reversed(parts[1:-1]):
                yield part.decode("utf-8", "replace")
            carry = [parts[0]]
        if start == 0 and carry:
            yield b"".join(reversed(carry)).decode("utf-8", "replace")


def _last_turn_cache_put(workdir: str, entry: dict) -> None:
    """Store a snippet-cache entry, evicting the oldest half when full so a
    long-running server with high session/workdir churn doesn't leak one entry
    per distinct workdir forever."""
    if (
        workdir not in _LAST_TURN_CACHE
        and len(_LAST_TURN_CACHE) >= _LAST_TURN_CACHE_MAX
    ):
        for k in list(_LAST_TURN_CACHE)[: _LAST_TURN_CACHE_MAX // 2]:
            _LAST_TURN_CACHE.pop(k, None)
    _LAST_TURN_CACHE[workdir] = entry


def _snippet_from_text(text: str, limit: int = 120) -> Optional[str]:
    """First meaningful line of a message body, markdown/tool noise stripped,
    truncated to ``limit`` chars. None when nothing readable remains."""
    import re

    if not text:
        return None
    for line in str(text).splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            continue
        if s.startswith("<"):  # <system-reminder>/<command-…> tag noise
            continue
        if s.startswith("[Request interrupted"):
            continue
        # Strip markdown heading/list/quote prefixes + emphasis/backticks.
        s = re.sub(r"^[#>*\-\s]+", "", s)
        s = s.replace("**", "").replace("`", "").strip()
        if not s:
            continue
        if len(s) > limit:
            s = s[: limit - 1].rstrip() + "…"
        return s
    return None


#: Transcript entry types that carry something the HUMAN said. A prompt typed
#: while a turn is still running is filed as ``{"type": "queue-operation",
#: "operation": "enqueue", "content": "..."}`` and NEVER becomes a "user"
#: entry — not even once it is consumed. Readers that only knew about "user"
#: therefore lost every queued prompt: the pinned line went stale, expanding
#: it found nothing to expand, and the history page skipped the message
#: entirely.
_USER_ENTRY_TYPES = ("user", "queue-operation")


def _is_role(obj, role: str) -> bool:
    """Whether a transcript entry belongs to ``role``, counting a queued
    prompt as the human speaking (see :data:`_USER_ENTRY_TYPES`)."""
    if not isinstance(obj, dict):
        return False
    t = obj.get("type")
    return t == role or (role == "user" and t in _USER_ENTRY_TYPES)


_PASTED_RE = None


def unwrap_pasted(text):
    """``text`` with Claude Code's paste wrappers taken off, their content
    kept: newer CLIs file a pasted prompt (and MindFlock types every
    multi-line prompt as a paste: a route's stop, a judge's question, a
    worker's brief) as ``<pasted_content id="…">…</pasted_content id="…">``.
    Read as is, the entry starts with ``<`` and every reader that skips tag
    noise (slash-command echoes) dropped the prompt itself. Anything that is
    not a str comes back unchanged."""
    global _PASTED_RE
    if not isinstance(text, str) or "<pasted_content" not in text:
        return text
    if _PASTED_RE is None:
        import re

        _PASTED_RE = re.compile(
            r"<pasted_content\b[^>]*>\n?(.*?)\n?</pasted_content\b[^>]*>", re.S
        )
    out = _PASTED_RE.sub(lambda m: m.group(1), text)
    # A prompt that is nothing but the paste: no blank lines left around it.
    whole = text.strip()
    if whole.startswith("<pasted_content") and whole.endswith(">"):
        return out.strip()
    return out


def _entry_text(obj) -> Optional[str]:
    """The human-readable body of one transcript entry, or None to skip it
    (meta entries, tool_use/tool_result-only turns, non-conversation lines).
    A pasted prompt's ``<pasted_content>`` wrapper is taken off."""
    return unwrap_pasted(_entry_text_raw(obj))


def _entry_text_raw(obj) -> Optional[str]:
    if not isinstance(obj, dict):
        return None
    if obj.get("type") == "queue-operation":
        # "enqueue" is the prompt being typed; "remove" is the same text
        # coming back off the queue, which would double every queued message.
        if obj.get("operation") != "enqueue":
            return None
        content = obj.get("content")
        return content if isinstance(content, str) and content.strip() else None
    if obj.get("type") not in ("user", "assistant"):
        return None
    if obj.get("isMeta"):
        return None
    msg = obj.get("message") or {}
    if not isinstance(msg, dict):
        return None
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                t = block.get("text") or ""
                if t.strip():
                    return t
    return None


def _newest_transcript(workdir: str) -> Optional[tuple]:
    """The most-recently-modified transcript ``.jsonl`` across ``workdir``'s
    project dirs, as ``(mtime, size, path)``, or None when there are none."""
    import os

    newest = None  # (mtime, size, path)
    for proj in _claude_project_dirs(workdir):
        for fn in os.listdir(proj):
            if not fn.endswith(".jsonl"):
                continue
            p = os.path.join(proj, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if newest is None or st.st_mtime > newest[0]:
                newest = (st.st_mtime, st.st_size, p)
    return newest


def _session_transcript(workdir: str, session_name: str = "") -> Optional[tuple]:
    """THIS WINDOW's transcript for ``workdir``, as ``(mtime, size, path)``.

    Several windows can run in one directory (in-place sessions and window
    copies on the same repo), and every one of them writes into the same
    ``projects/<cwd-slug>/`` dir — so "newest .jsonl by mtime" is whichever
    sibling typed last, not this window's conversation. The activity hooks
    record each window's Claude session id under its tmux session name
    (thread_markers), and Claude names the transcript after that id, so the
    marker points straight at the right file.

    A NAMED window with no usable marker gets None, never the newest file: a
    fresh launch clears the marker and the hooks only write one once the human
    submits a prompt, so "newest .jsonl in this dir" there is always someone
    else's conversation — a sibling window's, or this window's own abandoned
    previous run. Guessing pinned a prompt nobody had typed into the session on
    top of an empty splash screen. No marker means the window's conversation is
    unknown, and unknown must read as empty.

    Only a caller that names no window (no window identity to respect) falls
    back to :func:`_newest_transcript`."""
    import os

    if session_name:
        try:
            from . import thread_markers

            tid = thread_markers.read(session_name)  # validated token, path-safe
        except Exception:  # noqa: BLE001 — markers are enrichment only
            tid = ""
        if tid:
            for proj in _claude_project_dirs(workdir):
                p = os.path.join(proj, tid + ".jsonl")
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                return (st.st_mtime, st.st_size, p)
        return None
    return _newest_transcript(workdir)


def _thread_transcript(workdir: str, tid: str) -> Optional[str]:
    """The transcript file of conversation ``tid`` for ``workdir``, or None."""
    import os

    for proj in _claude_project_dirs(workdir):
        p = os.path.join(proj, tid + ".jsonl")
        if os.path.isfile(p):
            return p
    return None


def repair_thread_marker(session_name: str, workdir: str) -> str:
    """Point ``session_name``'s thread marker back at a conversation that
    exists, when the one it names does not → the id restored, or ``""`` when
    nothing was changed.

    Claude Code names a conversation's transcript after its session id. A
    marker whose id has no transcript names a conversation that never came to
    exist (a CLI that only reached an error screen still reports its id as it
    exits; markers written before the hooks refused those ids can hold one),
    and ``--resume <id>`` on it fails. The window's own earlier ids are tried
    newest first (``thread_markers.ordered_history``) and the first one with
    a transcript becomes current again.

    Careful by design: nothing changes when the marker is empty (a fresh
    start cleared it on purpose), when its transcript is there, when no
    transcript folder for ``workdir`` can be seen at all (a drive not
    answering proves nothing), or when none of the earlier ids has a
    transcript either. Never raises."""
    try:
        from . import thread_markers

        cur = thread_markers.read(session_name) if session_name else ""
        if not cur or not workdir:
            return ""
        if not _claude_project_dirs(workdir) or _thread_transcript(workdir, cur):
            return ""
        for tid in thread_markers.ordered_history(session_name):
            if _thread_transcript(workdir, tid) and thread_markers.restore(
                session_name, tid
            ):
                return tid
    except Exception:  # noqa: BLE001 — markers are enrichment only
        pass
    return ""


def _snippet_from_transcript(
    path: str, size: int, role: Optional[str] = None, full: bool = False
) -> Optional[str]:
    """One-line snippet of the newest conversational turn in one transcript
    ``.jsonl``, scanned tail-first (reading only the last
    ``_LAST_TURN_TAIL_BYTES`` of a large file). ``role`` restricts the scan to
    that entry type ("user" → the newest human prompt); ``full`` returns the
    accepted entry's whole body (capped) instead of its first line — the same
    entry either way, so the pin's one-liner and its expansion always agree.
    None when the file is unreadable or holds no matching turn."""
    import json

    # A role-filtered scan (the pinned prompt) needs a much deeper window
    # than the any-role snippet: one busy agent turn writes megabytes of
    # tool_result entries after the human's message, and a 128K tail then
    # holds no user prompt at all. Still tail-first — the newest matching
    # entry is usually found long before the window is exhausted.
    tail_bytes = _LAST_TURN_TAIL_BYTES if role is None else _LAST_PROMPT_TAIL_BYTES
    snippet = None
    try:
        for line in _tail_lines(path, size, tail_bytes):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if role is not None and not _is_role(obj, role):
                continue
            if role is not None and obj.get("toolUseResult") is not None:
                continue  # tool output the transcript files under "user"
            text = _entry_text(obj)
            if text is None:
                continue
            if role == "user":
                # Newer transcripts label real prompts promptSource:"typed";
                # slash-command echoes carry null. Only a PRESENT non-typed
                # value skips — older formats lack the field entirely.
                ps = obj.get("promptSource")
                if ps is not None and ps != "typed":
                    continue
                head = text.lstrip()
                # Skip the ENTRY (not just the line): command/stdout echoes
                # ("<local-command-stdout>remote: …") and interruption stubs
                # are user-typed only in the transcript's eyes — the lines
                # after their marker are output, never a prompt.
                if head.startswith("<") or head.startswith("[Request interrupted"):
                    continue
            s = _snippet_from_text(text)
            if s:
                snippet = str(text).strip()[:4000] if full else s
                break
    except OSError:
        snippet = None
    return snippet


_LAST_ASSISTANT_TTL = 3.0
_LAST_ASSISTANT_CACHE: dict = {}  # (path,mtime,size,contains) -> text|None


def _claude_last_assistant_text(
    workdir: str,
    session_name: str,
    contains: Optional[str] = None,
    transcript_path: Optional[str] = None,
) -> Optional[str]:
    """Newest assistant text block for THIS window, optionally containing
    ``contains`` (the Map's plan capture reads ``contains="mindflock-plan"``).

    Prefers ``transcript_path`` (from a feed record — the exact file Claude
    wrote) when it exists; else THIS window's transcript via
    :func:`_session_transcript`; NEVER :func:`_newest_transcript` (a sibling's
    conversation). Caches on ``(path, mtime, size, contains)`` so the UI poll
    costs one stat, not a parse. Never raises.
    """
    import json
    import os

    path = None
    if transcript_path and os.path.isfile(transcript_path):
        path = transcript_path
    else:
        tr = _session_transcript(workdir, session_name)
        if tr:
            path = tr[2]
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (path, st.st_mtime, st.st_size, contains or "")
    cached = _LAST_ASSISTANT_CACHE.get(key)
    if cached is not None or key in _LAST_ASSISTANT_CACHE:
        return cached

    result = None
    try:
        for line in _tail_lines(path, st.st_size, 8 * 1024 * 1024):
            if '"assistant"' not in line:
                continue
            if contains and contains not in line:
                continue
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not _is_role(obj, "assistant"):
                continue
            text = _entry_text(obj)
            if text is None:
                continue
            if contains and contains not in text:
                continue
            result = text
            break
    except OSError:
        result = None
    if len(_LAST_ASSISTANT_CACHE) > 256:
        _LAST_ASSISTANT_CACHE.clear()
    _LAST_ASSISTANT_CACHE[key] = result
    return result


def _claude_last_turn_snippet(workdir: str, session_name: str = "") -> Optional[str]:
    """One-line snippet of the newest conversational turn in THIS window's
    transcript (see :func:`_session_transcript`), scanned tail-first. Never
    raises."""
    return _cached_transcript_snippet(workdir, None, session_name=session_name)


def _claude_last_prompt_snippet(workdir: str, session_name: str = "") -> Optional[str]:
    """One-line snippet of the newest USER prompt in THIS window's transcript
    — what the human last asked for, for the panes' pinned-prompt line. Never
    raises."""
    return _cached_transcript_snippet(workdir, "user", session_name=session_name)


def _claude_last_prompt_full(workdir: str, session_name: str = "") -> Optional[str]:
    """The newest USER prompt's whole body (capped at 4000 chars) — the
    pinned-prompt line's hover/click expansion. Never raises."""
    return _cached_transcript_snippet(
        workdir, "user", full=True, session_name=session_name
    )


def _claude_find_prompt_full(
    workdir: str, prefix: str, session_name: str = ""
) -> Optional[str]:
    """Full body of the newest USER prompt whose text starts with ``prefix``
    (whitespace-normalized; a trailing … from the TUI's width truncation is
    stripped). Backs the desktop prompt bar's expansion for OLDER prompts —
    the snapshot only carries the latest one. Never raises."""
    import json
    import re

    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip()

    want = norm(prefix).rstrip("…").rstrip()
    if len(want) < 8:  # too short to identify a specific prompt
        return None
    try:
        newest = _session_transcript(workdir, session_name)
        if newest is None:
            return None
        path, size = newest[2], newest[1]
        for line in _tail_lines(path, size, _LAST_PROMPT_TAIL_BYTES):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if not _is_role(obj, "user"):
                continue
            if obj.get("toolUseResult") is not None:
                continue
            ps = obj.get("promptSource")
            if ps is not None and ps != "typed":
                continue
            text = _entry_text(obj)
            if text is None:
                continue
            head = text.lstrip()
            if head.startswith("<") or head.startswith("[Request interrupted"):
                continue
            if norm(text).startswith(want):
                return str(text).strip()[:4000]
    except Exception:  # noqa: BLE001 — a lookup miss, never an error
        pass
    return None


def _cached_transcript_snippet(
    workdir: str, role: Optional[str], full: bool = False, session_name: str = ""
) -> Optional[str]:
    """Shared mtime-guarded cache for the last-turn / last-prompt snippets.
    The any-role slot keeps the bare-workdir key (the cache's original,
    externally observed shape); role-filtered slots get a suffixed key, and
    the window's session name is part of the key too — siblings sharing a
    workdir read different transcripts and must not share a cache slot."""
    import time

    key = workdir if role is None else workdir + "\n" + role + (":full" if full else "")
    if session_name:
        key += "\x00" + session_name
    try:
        now = time.time()
        cached = _LAST_TURN_CACHE.get(key)
        if cached and now - cached["checked"] < _LAST_TURN_TTL:
            return cached["snippet"]

        newest = _session_transcript(workdir, session_name)
        if newest is None:
            _last_turn_cache_put(key, {"checked": now, "sig": None, "snippet": None})
            return None

        sig = (newest[2], newest[0], newest[1])
        if cached and cached.get("sig") == sig:
            cached["checked"] = now  # unchanged file — just re-arm the TTL
            return cached["snippet"]

        snippet = _snippet_from_transcript(newest[2], newest[1], role, full)
        _last_turn_cache_put(key, {"checked": now, "sig": sig, "snippet": snippet})
        return snippet
    except Exception:  # noqa: BLE001 — triage hint only; never break the poll
        return None


def _file_in_window(
    first_ts: Optional[float], since_ts: Optional[float], until_ts: Optional[float]
) -> bool:
    """Whether a transcript file (its conversation) belongs to this session.

    Attribution is by the file's FIRST turn: a Claude conversation is born once
    and belongs wholly to the session that was active when it started. This is
    what separates concurrent copies sharing one cwd — each copy starts its own
    ``.jsonl``, so summing whole files by birth time keeps a copy's later turns
    with the copy and the original's later turns with the original (pure time
    windowing per-turn cannot, since after a copy both sessions write turns in
    the same time range but to different files).

    A file with no parseable timestamps is counted only in the open-ended window
    (``until_ts is None`` — the latest/only session), never assigned to a bounded
    one where it can't be placed.
    """
    if first_ts is None:
        return until_ts is None
    if since_ts is not None and first_ts < since_ts:
        return False
    if until_ts is not None and first_ts >= until_ts:
        return False
    return True


def _conversation_files(proj: str) -> dict:
    """A transcript project dir's files grouped by conversation id:
    ``{conversation_id: {"root": path-or-None, "subs": [paths]}}``.

    ``<proj>/<id>.jsonl`` is the conversation itself; its Agent-tool subagents
    write ``<proj>/<id>/subagents/**/agent-*.jsonl``, which belong to the same
    conversation (and session). Never raises."""
    from . import usage_history

    convs: dict = {}
    try:
        entries = list(os.scandir(proj))
    except OSError:
        return convs
    for e in entries:
        try:
            if e.is_dir(follow_symlinks=False):
                subs = list(usage_history.iter_jsonl(e.path))
                if subs:
                    convs.setdefault(e.name, {"root": None, "subs": []})["subs"] = subs
            elif e.name.endswith(".jsonl"):
                cid = e.name[: -len(".jsonl")]
                convs.setdefault(cid, {"root": None, "subs": []})["root"] = e.path
        except OSError:
            continue
    return convs


def _claude_transcript_tokens(
    workdir: str,
    since_ts: Optional[float],
    until_ts: Optional[float] = None,
    shared_cwd: bool = False,
    threads=None,
    other_threads=None,
) -> dict:
    """Sum the four /usage figures (+ their cost) from Claude Code's
    transcripts for ``workdir``.

    Claude Code stores per-session transcripts under
    ``<config-dir>/projects/<cwd-with-non-alnum->-dashes>/<conversation>.jsonl``
    (Agent-tool subagents under ``<conversation>/subagents/``); each assistant
    API response carries a ``usage`` block, repeated on every content-block
    line — turns are deduplicated by ``(message.id, requestId)`` across all the
    session's files (:func:`usage_history.read_turns`). We scan every
    ``~/.claude*`` config root (plus ``$CLAUDE_CONFIG_DIR``) because wrappers
    and alternate installs may keep separate config dirs.

    Which conversations are this session's (a conversation's subagents always
    go with it):

    * ``threads`` — the conversation ids this window recorded
      (:func:`thread_markers.history`): always its own; turns at/after
      ``since_ts`` count.
    * ``other_threads`` — ids recorded by sibling windows on this cwd: never
      this session's.
    * any other (unrecorded) conversation falls back to the time heuristic:
      ``shared_cwd=False`` (the only session on this cwd) sums its turns
      at/after ``since_ts``; ``shared_cwd=True`` attributes the whole
      conversation by its first turn's time (:func:`_file_in_window`).

    ``cost`` prices each turn with its OWN model (subagents often run another
    one); ``ctx``/``model`` come from the newest main-conversation turn.
    Never raises.
    """
    zero = {
        "in": 0,
        "out": 0,
        "cache_read": 0,
        "cache_write": 0,
        "ctx": 0,
        "model": "",
        "cost": 0.0,
    }
    if not workdir:
        return dict(zero)
    try:
        from . import pricing, usage_history

        own = set(threads or ())
        others = set(other_threads or ()) - own
        counted: dict = {}  # turn key -> (turn, is_main_conversation)

        def _take(path, per_turn_since, is_main):
            parsed = usage_history.read_turns(path)
            if parsed is None:
                return
            for t in parsed[0]:
                ts = t[1]
                if (
                    per_turn_since is not None
                    and ts is not None
                    and ts < per_turn_since
                ):
                    continue
                prev = counted.get(t[0])
                if prev is None:
                    counted[t[0]] = (t, is_main)
                else:
                    counted[t[0]] = (
                        usage_history.merge_turn(prev[0], t),
                        prev[1] or is_main,
                    )

        for proj in _claude_project_dirs(workdir):
            for cid, conv in _conversation_files(proj).items():
                files = ([conv["root"]] if conv["root"] else []) + conv["subs"]
                if cid in own:
                    since = since_ts
                elif cid in others:
                    continue
                elif shared_cwd:
                    # Whole conversation -> the one session whose window it
                    # was born in. All of its turns count (or none).
                    born = None
                    for path in [conv["root"]] if conv["root"] else conv["subs"]:
                        parsed = usage_history.read_turns(path)
                        if parsed and parsed[1] is not None:
                            born = parsed[1] if born is None else min(born, parsed[1])
                    if not _file_in_window(born, since_ts, until_ts):
                        continue
                    since = None
                else:
                    # Lone session: per-turn since_ts filtering, so a continued
                    # conversation still counts its post-start turns.
                    since = since_ts
                for path in files:
                    _take(path, since, path == conv["root"])

        out = dict(zero)
        price_memo: dict = {}
        latest_ts = None
        seen_main = any(m for _t, m in counted.values())
        for t, is_main in counted.values():
            _key, ts, t_in, t_out, t_cr, t_cw, model = t
            out["in"] += t_in
            out["out"] += t_out
            out["cache_read"] += t_cr
            out["cache_write"] += t_cw
            p = price_memo.get(model)
            if p is None:
                p = price_memo[model] = pricing.price_per_token(model)
            out["cost"] += pricing.cost_from_price(
                {"in": t_in, "out": t_out, "cache_read": t_cr, "cache_write": t_cw}, p
            )
            # The newest turn's full prompt (real input + both cache legs) is
            # how full the context window is right now. Only the main
            # conversation's turns speak for that (a subagent has its own
            # context); a timestamped turn wins on >=, ts-less turns only fill
            # in while nothing timestamped has been seen.
            if seen_main and not is_main:
                continue
            turn_ctx = t_in + t_cr + t_cw
            if ts is not None:
                if latest_ts is None or ts >= latest_ts:
                    latest_ts, out["ctx"] = ts, turn_ctx
                    out["model"] = model or out["model"]
            elif latest_ts is None:
                out["ctx"] = turn_ctx
                out["model"] = model or out["model"]
        return out
    except Exception:  # noqa: BLE001
        return dict(zero)


#: Caps for reading the real ``.claude.json`` (it can be huge: projects map).
_MAX_SOURCE_JSON = 64 * 1024 * 1024


#: Claude Code on macOS keeps its login in the login keychain under this
#: service, not in ``~/.claude/.credentials.json``.
_KEYCHAIN_SERVICE = "Claude Code-credentials"
_MAX_CREDENTIAL = 1024 * 1024
#: A seeded access token must outlive the launch by at least this long.
_MIN_TOKEN_LIFE_S = 10 * 60


def _claude_host_credentials() -> Optional[bytes]:
    """The host's claude login as ``.credentials.json`` bytes: the file
    (the own login's home, ``profile_home.own_home``), else — on macOS — the login
    keychain entry, read with ``/usr/bin/security`` (which the entry's ACL
    trusts, so it never prompts). None when neither has one."""
    import subprocess
    import sys

    from . import profile_home

    cfg = profile_home.own_home("claude")
    try:
        with open(os.path.join(cfg, ".credentials.json"), "rb") as fh:
            raw = fh.read(_MAX_CREDENTIAL + 1)
        return raw if len(raw) <= _MAX_CREDENTIAL else None
    except OSError:
        pass
    if sys.platform != "darwin":
        return None
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    raw = proc.stdout.strip()
    if proc.returncode != 0 or not raw or len(raw) > _MAX_CREDENTIAL:
        return None
    return raw


# --------------------------------------------------------------------------- #
# Helper runs never renew a login (SPEC §13.2)
# --------------------------------------------------------------------------- #
#: MindFlock's own helper runs (``claude -p`` for titles, commit messages and
#: the work box; ``claude agents --json``) are skipped while the login's access
#: token expires within ``claude_usage_api.LOGIN_RENEW_MARGIN_S`` — the same
#: margin the usage reader keeps, one constant so the two cannot drift. A
#: claude that starts on a token about to expire renews it, and the refresh
#: token rotates: a renewal by a helper can log out another copy of that login
#: (docs/accounts.md "A login is never copied"). The interactive sessions
#: renew it soon enough on their own. The skip applies only while a second
#: copy can exist (:func:`claude_login_may_be_copied`): with one copy a
#: renewal signs nothing out, and helpers must not go dark after an idle night.
#: ``security`` exits with this when the keychain has no such item.
_KEYCHAIN_NOT_FOUND = 44
#: Seconds a keychain read is reused: ``claude agents --json`` is polled every
#: few seconds and each read would start ``/usr/bin/security``. A login read
#: with a known expiry is reused longer, until that expiry is within the
#: renew margin (``until``, wall clock): until then the answer cannot change
#: from "run" to "skip" (a renewal only moves the expiry later; a sign-out
#: means nothing to renew, which also runs).
_KEYCHAIN_TTL_S = 30.0
_keychain_cache: dict = {"at": float("-inf"), "doc": None, "until": 0.0}
#: At most one "skipped" log line per kind of helper run per this many seconds
#: (the agents poll would otherwise log one every couple of seconds).
_SKIP_LOG_EVERY_S = 60.0
_skip_logged: dict = {}
_UNKNOWN = object()


def _keychain_credentials_doc():
    """The macOS keychain login as a dict, None when there is none, or
    :data:`_UNKNOWN` when it could not be read. Read only; cached briefly."""
    import json
    import subprocess
    import time

    now = time.monotonic()
    if now - _keychain_cache["at"] < _KEYCHAIN_TTL_S:
        return _keychain_cache["doc"]
    if time.time() < _keychain_cache.get("until", 0.0):
        return _keychain_cache["doc"]
    doc = _UNKNOWN
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode == _KEYCHAIN_NOT_FOUND:
            doc = None
        elif proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            doc = parsed if isinstance(parsed, dict) else _UNKNOWN
    except (OSError, subprocess.SubprocessError, ValueError):
        doc = _UNKNOWN
    until = 0.0
    oauth = doc.get("claudeAiOauth") if isinstance(doc, dict) else None
    if isinstance(oauth, dict) and oauth.get("refreshToken"):
        at = oauth.get("expiresAt")
        if isinstance(at, (int, float)) and not isinstance(at, bool):
            until = at / 1000.0 - _renew_margin_s()
    _keychain_cache.update(at=now, doc=doc, until=until)
    return doc


def claude_login_expiry(env=None) -> tuple:
    """``(renewable, expires_at)`` of the Claude login a claude started with
    ``env`` (default ``os.environ``) would use, read only: never written,
    never refreshed, no network.

    ``renewable`` is False when no stored login carries a refresh token
    (signed out, an API key, a ``CLAUDE_CODE_OAUTH_TOKEN``, an access-token
    only copy): such a claude has nothing it could renew. ``expires_at`` is
    the access token's expiry in epoch seconds, or None when a renewable
    login is stored but its expiry cannot be read (a file that will not open
    or parse, no ``expiresAt``, a keychain that would not answer).

    The file is ``$CLAUDE_CONFIG_DIR/.credentials.json`` (``~/.claude``
    without it); on macOS, when there is no file, the login keychain."""
    import json
    import sys

    env = os.environ if env is None else env
    cfg = (env.get("CLAUDE_CONFIG_DIR") or "").strip() or os.path.join(
        env.get("HOME") or os.path.expanduser("~"), ".claude"
    )
    doc = _UNKNOWN
    try:
        with open(os.path.join(cfg, ".credentials.json"), "rb") as fh:
            raw = fh.read(_MAX_CREDENTIAL + 1)
        if len(raw) <= _MAX_CREDENTIAL:
            parsed = json.loads(raw)
            doc = parsed if isinstance(parsed, dict) else _UNKNOWN
    except FileNotFoundError:
        doc = _keychain_credentials_doc() if sys.platform == "darwin" else None
    except (OSError, ValueError):
        doc = _UNKNOWN
    if doc is None:
        return False, None
    if doc is _UNKNOWN:
        return True, None
    oauth = doc.get("claudeAiOauth")
    if not isinstance(oauth, dict) or not oauth.get("refreshToken"):
        return False, None
    at = oauth.get("expiresAt")
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return True, None
    return True, at / 1000.0


def _renew_margin_s() -> float:
    """The one "leave a login alone" margin
    (``claude_usage_api.LOGIN_RENEW_MARGIN_S``), read at call time."""
    from . import claude_usage_api

    return claude_usage_api.LOGIN_RENEW_MARGIN_S


def claude_login_expires_within(
    seconds: Optional[float] = None, env=None, now: Optional[float] = None
) -> bool:
    """True when a claude started now could renew the login: its access token
    expires within ``seconds`` (default: the shared margin,
    ``claude_usage_api.LOGIN_RENEW_MARGIN_S``), or a renewable login is
    stored whose expiry cannot be read. An unknown expiry counts as "soon"
    because that is the side that cannot renew a login: a skipped helper
    costs a title, a renewed login can sign another copy of it out. No
    stored renewable login is never "soon". The one expiry check for helper
    runs; the usage reader keeps its own (it takes one account's access
    token, ``claude_usage_api._oauth_token``) with the same margin."""
    import time

    renewable, at = claude_login_expiry(env)
    if not renewable:
        return False
    if at is None:
        return True
    if seconds is None:
        seconds = _renew_margin_s()
    return at - (time.time() if now is None else now) < seconds


def claude_login_may_be_copied() -> bool:
    """Whether a second copy of a Claude login can exist on this computer, so
    a renewal by a helper could sign that copy out: a Claude account's login
    shares its refresh token with another login
    (:func:`backend.providers.profile_home.copied_logins`), or a peer sandbox
    holds an unexpired login seeded from this computer
    (:func:`backend.peer.sandbox.claude_login_seeded`). With one copy, a
    helper that renews it leaves nothing behind to sign out. Zero network;
    a check that fails counts as "may be copied", so the guard stays on."""
    try:
        from backend.peer import sandbox

        if sandbox.claude_login_seeded():
            return True
    except Exception:  # noqa: BLE001 — unknown: keep the guard
        return True
    try:
        from . import auth_profiles as ap
        from . import profile_home as ph

        claude_accounts = [
            p
            for p in ap.load_profiles()
            if getattr(p, "kind", "") == "account" and p.resolved_provider() == "claude"
        ]
        return bool(ph.copied_logins(claude_accounts))
    except Exception:  # noqa: BLE001 — unknown: keep the guard
        return True


def helper_skip_reason(argv, env=None) -> str:
    """Why MindFlock should not run the helper ``argv`` now, or "" to run it.
    Only a claude argv is ever skipped: when a claude started now could renew
    the login (:func:`claude_login_expires_within`) AND a second copy of a
    login exists that the renewal could sign out
    (:func:`claude_login_may_be_copied`, read only after the first check
    says "soon"). A skip is logged, at most once a minute per kind of run.
    Never raises."""
    try:
        if (
            not argv
            or program_basename(str(argv[0])) not in ClaudeProvider.program_aliases
        ):
            return ""
        if not claude_login_expires_within(env=env):
            return ""
        if not claude_login_may_be_copied():
            return ""
    except Exception:  # noqa: BLE001 — the guard never breaks a caller
        return ""
    import logging
    import time

    kind = "claude " + (str(argv[1]) if len(argv) > 1 else "")
    if "-p" in argv or "--print" in argv:
        kind = "claude -p"
    reason = (
        "skipped a helper run (%s): the Claude login expires within %d min or "
        "its expiry can't be read, and a run now could renew it and sign out "
        "another copy of that login" % (kind, _renew_margin_s() // 60)
    )
    now = time.monotonic()
    if now - _skip_logged.get(kind, float("-inf")) >= _SKIP_LOG_EVERY_S:
        _skip_logged[kind] = now
        logging.getLogger(__name__).warning("%s", reason)
    return reason


def _claude_sandbox_credentials() -> Optional[bytes]:
    """The login a peer sandbox gets: the host's ACCESS token only.

    Never the refresh token. Refreshing rotates it, so a sandboxed claude that
    refreshed would leave the host's stored copy dead — every other claude on
    this computer logged out. Without it the sandbox's login lasts as long as
    the access token (hours); a relaunch seeds the host's current one, and a
    ``claude setup-token`` token (``CLAUDE_CODE_OAUTH_TOKEN``) avoids the limit.

    Raises ``ValueError`` (the launch fails closed, with this message) when
    there is no usable login and no token/key in the environment, or the
    host's access token is about to expire.
    """
    import json
    import time

    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY"):
        return None
    raw = _claude_host_credentials()
    try:
        data = json.loads(raw) if raw else None
    except ValueError:
        data = None
    oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
    if not isinstance(oauth, dict) or not isinstance(oauth.get("accessToken"), str):
        raise ValueError(
            "Claude Code isn't logged in on this computer — run `claude` here "
            "and log in, then start the shared session again"
        )
    expires = oauth.get("expiresAt")
    if isinstance(expires, (int, float)) and expires / 1000 - time.time() < (
        _MIN_TOKEN_LIFE_S
    ):
        raise ValueError(
            "Claude Code's login on this computer needs refreshing — run "
            "`claude` here once (or set CLAUDE_CODE_OAUTH_TOKEN from "
            "`claude setup-token`), then start the shared session again"
        )
    keep = ("accessToken", "expiresAt", "scopes", "subscriptionType", "rateLimitTier")
    out = {"claudeAiOauth": {k: oauth[k] for k in keep if k in oauth}}
    return json.dumps(out).encode()


def _claude_minimal_json(work: str) -> bytes:
    """The peer sandbox's ``.claude.json``: onboarding done, the account's
    ``oauthAccount`` / ``userID`` lifted from the real file (that is what keeps
    the copied credentials usable), and a trust record for ``work`` alone — as
    MindFlock pre-trusts every workdir it launches claude in."""
    import json

    src = os.environ.get("MINDFLOCK_CLAUDE_JSON", "").strip()
    if not src:
        from . import profile_home

        cfg = os.path.expanduser(profile_home.own_home_env("claude"))
        src = (
            os.path.join(cfg, ".claude.json")
            if cfg
            else os.path.expanduser("~/.claude.json")
        )
    out: dict = {"hasCompletedOnboarding": True}
    raw = None
    try:
        with open(src, "rb") as fh:
            raw = fh.read(_MAX_SOURCE_JSON + 1)
    except OSError:
        raw = None
    if raw and len(raw) <= _MAX_SOURCE_JSON:
        try:
            real = json.loads(raw)
        except ValueError:
            real = None
        if isinstance(real, dict):
            if isinstance(real.get("oauthAccount"), dict):
                out["oauthAccount"] = real["oauthAccount"]
            if isinstance(real.get("userID"), str):
                out["userID"] = real["userID"]
    out["projects"] = {work: {"hasTrustDialogAccepted": True}}
    return json.dumps(out, indent=2).encode()
