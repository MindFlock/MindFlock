"""Coding-provider abstraction.

A :class:`CodingProvider` encapsulates everything that is specific to *which*
coding-agent CLI a session runs: how to build its launch command, how to write
a worktree launcher script, how it selects a backend/profile, what exit codes
mean a clean quit, how its terminal prompts are classified, and how to read its
token telemetry.

Both launch call-sites — the engine's :meth:`Instance.Start` and the web UI's
``_ensure_agent_session`` — resolve a provider from ``Instance.Program`` and
drive it through this one interface, so the two can never drift apart again.

The default :class:`BaseProvider` implements provider-agnostic behaviour (run a
custom program, resume it with ``--continue``, treat 0/130 as a clean quit, no
profiles, no telemetry). The bundled Claude provider (:mod:`claude`)
overrides the pieces that are specific to Claude Code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Mapping, Optional, Sequence, Tuple


@dataclass(frozen=True)
class LaunchContext:
    """Everything a provider needs to build a launch command for one session.

    This is the union of the inputs the engine and web launch paths pass today.
    """

    program: str = ""  # the raw Instance.Program string (provider may re-parse)
    workdir: str = ""  # absolute worktree / clone / in-place path
    prompt: str = ""  # ticket seed; "" = warm / no-seed
    resume: bool = (
        False  # True = continue the prior conversation (unnatural death/reboot)
    )
    skip_permissions: bool = False
    in_place: bool = False  # borrowing a worktree; never owns a launcher
    session_name: str = ""  # sanitized tmux name — the marker key
    # Per-session argv tokens appended after the provider's saved defaults.
    launch_args: Sequence[str] = ()
    # Cache env vars the workspace's warm caches need exported in the launcher
    # (e.g. {"TESTMON_ENV": "shared"}). None = "not provided" -> the launcher
    # writer falls back to its built-in default; {} = provisioned with no caches.
    cache_env: Optional[Mapping[str, str]] = None
    extra: Mapping[str, str] = field(default_factory=dict)
    # Whether ``workdir`` is inside a git repository. False for a General
    # session (backend.session.general) and a plain-folder in-place one: a CLI
    # that would stop to offer "create a git repo here?" gets its
    # ``no_git_args`` instead. True (the default) changes nothing.
    git_repo: bool = True


@dataclass(frozen=True)
class TrustSpec:
    """How a provider's CLI asks for trust/confirmation and how to dismiss it.

    ``patterns`` are substrings to look for in the pane; ``keystroke`` is the raw
    bytes to send to accept (Claude: Enter).

    ``accept_words`` names the menu option that ACCEPTS the gate (lower-case
    words; ``"yes"`` for Claude). A gate is a select menu, and which option its
    cursor rests on is the CLI's choice, not ours: Claude Code ≤ 2.1.1xx drew
    the folder gate as ``❯ 1. Yes, I trust this folder / 2. No, exit`` and
    2.1.3xx draws ``❯ No, exit / Yes, I trust this folder`` — the same
    ``patterns`` match both, and a bare Enter on the second EXITS the agent
    (a live incident: every sandboxed session died at its trust gate). With
    ``accept_words`` set, :meth:`nav_keys_for` reads the screen and says which
    arrow keys move the cursor onto the accepting option first; empty means
    "press ``keystroke`` as is" (the pre-existing behaviour)."""

    patterns: Sequence[str] = ()
    keystroke: bytes = b"\r"
    accept_words: Sequence[str] = ()
    #: Look for ``patterns`` only in the bottom N non-blank lines (0 = the
    #: whole screen). For a CLI that prints its gates into the scrollback, where
    #: an answered gate's text stays on screen (aider) — see :meth:`on_screen`.
    tail_lines: int = 0

    def on_screen(self, content: str) -> bool:
        """Whether the gate is showing on the pane text ``content`` — what
        every dismisser checks before it types :attr:`keystroke`. With
        :attr:`tail_lines`, only the live bottom of the screen counts: an
        answered gate still visible above it must not be answered again (the
        keystroke would land in whatever prompt is live now)."""
        if not content or not self.patterns:
            return False
        text = str(content)
        if self.tail_lines > 0:
            lines = [ln for ln in text.replace("\r\n", "\n").split("\n") if ln.strip()]
            text = "\n".join(lines[-self.tail_lines :])
            # A gate wrapped at a narrow width: its phrase may straddle lines.
            joined = " ".join(ln.strip() for ln in lines[-self.tail_lines :])
            return any(p and (p in text or p in joined) for p in self.patterns)
        return any(p and p in text for p in self.patterns)

    def nav_keys_for(self, content: str) -> Sequence[str]:
        """The tmux key names (``"Down"`` / ``"Up"``, repeated) that move the
        gate's cursor onto the first option naming one of ``accept_words``,
        given the pane text ``content``; ``()`` when the cursor is already
        there, when no option or cursor is visible, or when ``accept_words``
        is empty. Send these BEFORE ``keystroke`` (named keys, so tmux emits
        the pane's own arrow sequences — raw ``ESC [ B`` bytes would read as
        a lone Escape, which cancels the gate, on a split write)."""
        words = tuple(w.lower() for w in self.accept_words if w)
        if not words or not content:
            return ()
        lines = str(content).replace("\r\n", "\n").split("\n")
        cursor_idx = None
        for i, raw in enumerate(lines):
            if _TRUST_CURSOR_RE.match(raw):
                cursor_idx = i
                break
        if cursor_idx is None:
            return ()
        # The option block: the run of non-blank lines around the cursor line
        # (the gate's hint/footer sits below a blank line).
        lo = cursor_idx
        while lo > 0 and lines[lo - 1].strip(" │"):
            lo -= 1
        hi = cursor_idx
        while hi + 1 < len(lines) and lines[hi + 1].strip(" │"):
            hi += 1
        options = lines[lo : hi + 1]
        accept_idx = None
        for j, raw in enumerate(options):
            label = _TRUST_OPTION_LABEL_RE.sub("", raw.strip(" │")).lower()
            if any(re.search(r"\b%s\b" % re.escape(w), label) for w in words):
                accept_idx = j
                break
        if accept_idx is None:
            return ()
        delta = accept_idx - (cursor_idx - lo)
        if delta > 0:
            return ("Down",) * delta
        if delta < 0:
            return ("Up",) * (-delta)
        return ()


#: A select-menu cursor line: optional box border, the cursor glyph (``❯`` as
#: Claude Code draws it, ``›`` as Codex does, ``>`` as plain terminals and
#: test fixtures do), then the option text.
_TRUST_CURSOR_RE = re.compile(r"^\s*(?:│\s*)?[❯›>]\s+\S")
#: What precedes an option's words: the cursor glyph and/or a ``1.`` number.
_TRUST_OPTION_LABEL_RE = re.compile(r"^(?:[❯›>]\s*)?(?:\d+[.)]\s*)?")


_NATURAL_EXIT_CODES = (0, 130)


@dataclass(frozen=True)
class LauncherSpec:
    """The CLI-specific vocabulary the provisioned-workspace launcher needs.

    :func:`backend.session.provisioned.write_launcher` generates ONE shell
    script — the thing tmux runs for a provisioned session (a ticket ingested by
    the pipeline, a PR workspace, a warm workspace). It used to hardcode Claude
    Code's spelling of all four knobs below, which meant a provisioned session
    running any other CLI was launched with Claude's flags: an ingested ticket
    on ``aider`` got ``aider --dangerously-skip-permissions "<prompt>"`` and
    resumed with ``aider --continue``, neither of which aider accepts. This spec
    is that vocabulary, per provider, so the launcher is provider-neutral.

    * ``skip_perms_flag`` — the CLI's "don't ask me to approve each action" flag,
      appended when the workspace was provisioned with skip-permissions on.
      ``""`` = the CLI has no such flag (goose configures it via ``GOOSE_MODE``,
      cline auto-approves by default), so nothing is appended.
    * ``prompt_arg`` — template that passes the seed prompt at launch, with a
      ``{prompt}`` placeholder (Claude/codex take it positionally, so
      ``"{prompt}"``; antigravity wants ``"--prompt-interactive {prompt}"``).
      ``""`` = this CLI takes no prompt argument, and the launcher falls back to
      typing the prompt into the pane once the TUI has drawn.
    * ``resume_flag`` — how to continue the workspace's prior conversation on a
      relaunch (``"--continue"``, ``"resume --last"``, ``"-r"``). ``""`` = the
      CLI cannot resume, so a relaunch starts a fresh conversation.
    * ``resume_fallback`` — whether a failed resume should be retried once and
      then fall back to a plain launch. False for a CLI whose resume flag is
      harmless with nothing to resume (aider's ``--restore-chat-history``).
    * ``natural_codes`` — exit codes that mean the human quit deliberately, so
      the launcher's in-session loop drops to a shell instead of relaunching.
    * ``command`` — the provider's own resolved base command, for CLIs whose
      interactive entry point is a SUBCOMMAND rather than the bare binary
      (``goose session``, ``cline -i``) or whose binary differs from its name
      (``antigravity`` -> ``agy``). It replaces the executable token of the
      session's program string, keeping any trailing args the caller added.
      ``""`` = launch the program string verbatim (Claude, and any custom
      program), which is what keeps the generated script byte-stable.
    * ``env`` — ``((name, value), …)`` every launch carries (a provider's
      ``[launch] env`` + ``no_update_env``), emitted as shell prefix
      assignments in front of the command by
      :func:`backend.providers.launch_script.launch_program`. ``()`` = none.
    * ``skip_perms_env`` — the env form of ``skip_perms_flag`` (goose's
      ``GOOSE_MODE=auto``), added when the launch skips permissions.
    * ``fixed_args`` — argv tokens right after the command on every launch
      (a provider's ``no_update_args``). ``()`` = none.
    * ``ready_pattern`` — for a CLI with no ``prompt_arg``: the ``grep -E``
      regex that says its input box is drawn, so the keystroke seeder types
      the first prompt then (``""`` = wait for a quiet pane, as before).
    * ``prompt_subcommand`` — argv words put right after the executable on a
      launch that carries the prompt as an argument (hermes: ``chat``, so its
      first launch is ``hermes chat --tui … --query=<p>``). ``()`` = none.
    * ``env`` values may hold ``{session}`` / ``{worktree}``: the launcher
      fills them at run time (the pane's tmux session, the launch folder).
    * ``start_check`` — the CLI declares start failures
      (``start_failure_patterns``), so the resume chain asks before its fresh
      fallback whether the resume failed for a reason outside the task
      (``launch_script.unless_start_failed``) and starts nothing when it did.
    Empty ``env``/``skip_perms_env``/``fixed_args``/``ready_pattern``/
    ``prompt_subcommand`` and a false ``start_check`` leave every generated
    script byte-identical to before they existed.
    """

    skip_perms_flag: str = ""
    prompt_arg: str = ""
    resume_flag: str = "--continue"
    resume_fallback: bool = True
    natural_codes: Sequence[int] = _NATURAL_EXIT_CODES
    command: str = ""
    env: Sequence[Tuple[str, str]] = ()
    skip_perms_env: Sequence[Tuple[str, str]] = ()
    fixed_args: Sequence[str] = ()
    ready_pattern: str = ""
    prompt_subcommand: Sequence[str] = ()
    start_check: bool = False


@dataclass(frozen=True)
class EffortSpec:
    """How ONE CLI spells "think harder about this".

    Every coding CLI that exposes reasoning effort spells it differently — and
    names the rungs differently too — so MindFlock keeps a single neutral ladder
    (:mod:`backend.providers.effort`) and asks each provider to translate:

    * ``args`` — argv template tokens with a ``{level}`` placeholder, appended to
      the launch command. Claude: ``("--effort", "{level}")``; codex:
      ``("-c", "model_reasoning_effort={level}")``; antigravity's ``agy``:
      ``("--effort", "{level}")``. Empty = this CLI has no effort flag, so a
      requested level adds nothing (the launch is exactly what it is today).
    * ``levels`` — the level names THIS CLI accepts, ordered cheapest-first. Only
      these are ever passed to it: a request above the CLI's ceiling clamps down
      to its top rung rather than handing it a value it would reject (claude
      warns and silently uses its default; codex forwards the string to the API,
      which 400s).
    * ``ultra_level`` — a level name of its own for the top ``ultra`` rung, passed
      through ``args`` like any other level even though it is NOT in ``levels``
      (Claude Code: ``--effort ultracode``, which is xhigh effort plus standing
      multi-agent orchestration, i.e. a different mode rather than a higher rung).
      Empty = ``ultra`` clamps to the CLI's highest ordinary level.
    * ``prompt_keyword`` — a keyword the CLI recognises IN THE PROMPT ITSELF for
      the top ``ultra`` rung, appended to the seed prompt. The fallback for a CLI
      that has such a keyword but no flag to carry it; when ``ultra_level`` is set
      the flag says it once, for the whole session, and the keyword is not added.
      Empty = the top rung is just the CLI's highest level.
    """

    args: Sequence[str] = ()
    levels: Sequence[str] = ()
    ultra_level: str = ""
    prompt_keyword: str = ""


#: What Windows runs a bare name as (``claude`` → ``claude.exe``): stripped
#: from an executable's basename when matching a provider there.
_WIN_EXE_SUFFIXES = (".exe", ".cmd", ".bat", ".com")


def _windows() -> bool:
    from backend import compat

    return compat.IS_WINDOWS


def split_program(program: str) -> tuple:
    """``(executable, rest)`` of a program string: the executable and the
    rest of the string verbatim (``""`` when there are no arguments).

    Linux/macOS: the first whitespace-separated word, exactly the
    ``program.split()[0]`` every caller used. Native Windows: an executable
    path may hold spaces (``C:\\Users\\John Smith\\.local\\bin\\claude.exe`` —
    what ``shutil.which`` reports under such a profile), so a leading quoted
    word is unquoted, and otherwise the longest leading run of words that
    names an existing file is the executable."""
    import os

    s = (program or "").strip()
    if not s:
        return "", ""
    if _windows():
        if s[0] in "\"'":
            end = s.find(s[0], 1)
            if end > 0:
                return s[1:end], s[end + 1 :].strip()
        words = s.split(" ")
        for i in range(len(words), 1, -1):
            cand = " ".join(words[:i])
            if cand.strip() and os.path.isfile(cand):
                return cand, " ".join(words[i:]).strip()
    parts = s.split(None, 1)
    return parts[0], (parts[1].strip() if len(parts) > 1 else "")


def program_args(program: str) -> list:
    """The arguments after :func:`split_program`'s executable, as words
    (``program.split()[1:]`` on Linux/macOS)."""
    return split_program(program)[1].split()


def program_basename(program: str) -> str:
    """The basename of a program string's executable, which provider
    matching compares with ``program_aliases``: ``os.path.basename(
    program.split()[0])`` on Linux/macOS; on Windows (either slash) without
    its ``.exe`` / ``.cmd`` / ``.bat`` / ``.com`` suffix (``claude.EXE`` is
    ``claude``)."""
    import os

    exe = split_program(program)[0]
    if not _windows():
        return os.path.basename(exe)
    import ntpath

    base = ntpath.basename(exe)
    low = base.lower()
    for suf in _WIN_EXE_SUFFIXES:
        if low.endswith(suf) and len(base) > len(suf):
            return base[: -len(suf)]
    return base


def seed_prompt_expr(session_name: str, prompt: str) -> str:
    """A shell expression that expands to ``prompt`` as ONE argument, or ``""``.

    Writes ``prompt`` to a MindFlock-owned file (outside any repo, so an
    in-place session never shows a dirty prompt file in the user's checkout) and
    returns ``"$(cat <path>)"``. The non-provisioned launch paths (plain /
    in-place sessions, generic providers) append this so a session created with
    an initial prompt seeds it into the agent at launch — the same delivery the
    provisioned worktree launcher already does (it writes ``.mindflock_prompt.md``
    into the worktree). Passing the prompt as a launch argument means there is no
    keystroke race and no readiness wait: the CLI receives it as its own argv the
    moment it starts.

    Best-effort: returns ``""`` when the prompt is empty or the file can't be
    written (the launch then just proceeds with no seed, the prior behaviour).
    ``MINDFLOCK_SEED_PROMPT_DIR`` overrides the directory (tests point it at a
    tmp dir).
    """
    if not prompt:
        return ""
    import os
    import re
    import shlex
    from pathlib import Path

    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_name or "session")
    base_dir = os.environ.get("MINDFLOCK_SEED_PROMPT_DIR") or os.path.join(
        os.path.expanduser("~"), ".mindflock-assistant", ".seed-prompts"
    )
    try:
        d = Path(base_dir)
        d.mkdir(parents=True, exist_ok=True)
        path = d / (safe + ".md")
        # LF only (newline=""): text mode on Windows would write CRLF, and
        # the CLI would receive every line with a trailing \r.
        path.write_text(prompt, encoding="utf-8", newline="")
    except OSError:
        return ""
    from .launch_script import shell_path

    # shell_path: C:/… on Windows, where Git Bash would eat a bare C:\…
    return '"$(cat %s)"' % shlex.quote(shell_path(path))


#: The token an ``oneshot_args`` template uses for the prompt text.
ONESHOT_PROMPT_TOKEN = "{prompt}"


def oneshot_command(
    binary: str, args: Sequence[str], prompt: str
) -> Optional[list[str]]:
    """Splice ``prompt`` into a one-shot argv template, or ``None``.

    ``None`` for a CLI with no template (``args`` empty) or an empty prompt —
    "this provider can't answer a question headlessly", which callers treat as
    "do it without a model" rather than as an error.

    Only the FIRST token of ``binary`` is used: a provider's base command can
    carry an interactive subcommand (``goose session``, ``cline -i``) that the
    one-shot must not inherit — its own subcommand is in ``args`` (``run -t``).
    No shell is involved anywhere; this is an argv list for
    :func:`subprocess.run`, which is why a prompt holding a whole diff is safe.
    """
    import shlex

    if not args or not prompt:
        return None
    exe = (shlex.split(binary or "") or [""])[0]
    if not exe:
        return None
    return [exe] + [
        prompt if a == ONESHOT_PROMPT_TOKEN else a.replace(ONESHOT_PROMPT_TOKEN, prompt)
        for a in args
    ]


@dataclass(frozen=True)
class SandboxProfile:
    """What a CLI needs to run inside a peer shared session's bubblewrap
    sandbox (:mod:`backend.peer.sandbox`). A provider that returns one from
    :meth:`BaseProvider.sandbox_profile` — and can attach the peer MCP
    (:meth:`BaseProvider.peer_mcp_args`) — can run a shared session; nothing
    else about the sandbox is per-CLI.

    Every field is DATA the sandbox validates before use (hosts through its
    egress-entry check, env names through its deny lists, seed paths through
    ``safe_write``), so a profile can widen what the agent may reach only as
    far as these fields say.

    * ``bin`` — the program on ``PATH``; its install dir and interpreter are
      bound read-only.
    * ``egress`` — the hosts the agent may reach on 443 (its API, its auth
      refresh). The user's ``peer.egress_allow`` is added on top.
    * ``passthrough_env`` — env vars copied in when set on the host (API keys).
    * ``config_env`` / ``config_dir`` — the CLI's config directory: on the host
      ``$config_env`` when set, else ``~/config_dir``; in the sandbox
      ``config_env`` points at ``<home>/config_dir``. Either may be empty.
    * ``seed_files`` — files under that directory copied into the sandbox's
      home (login state only — never history, settings or projects). A file
      named in ``seed_keep`` is filtered instead of copied whole.
    * ``seed_keep`` — ``((file, rule), …)``: the only parts of a seed file the
      sandbox may hold, for a login file that mixes a key that never changes
      with tokens that renew. A sign-in that renews rotates its refresh
      token, so a copy that renewed would sign the CLI out on the host; a rule
      names what survives (an API key, a bare access token). Rules are paths
      of key globs with optional ``[key=value]`` / ``[key!=value]`` /
      ``[!key]`` tests (see :func:`backend.peer.sandbox.keep_parts`); a
      leading ``?`` marks a part carried along that is not a login by itself.
      When none of these files keeps a login and no ``passthrough_env`` is
      set, the launch is refused with ``login_fix`` in the message.
    * ``seed_expiry`` — ``(file, key)``: when the kept file's ``key`` (an
      RFC 3339 time or epoch seconds/ms) is under 10 minutes away, refuse:
      an access token whose refresh token stayed behind can't be renewed.
    * ``login_fix`` — what the person can do when the launch is refused for
      want of a login (one sentence, shown as written).
    * ``env`` — fixed extra env (e.g. turning a self-updater off).
    * ``tmpdir_env`` — env vars to point at the sandbox's temp dir, for a CLI
      that keeps scratch files under a fixed ``/tmp`` path unless told
      otherwise (claude's ``CLAUDE_CODE_TMPDIR``): on macOS the sandbox shares
      the host's ``/tmp`` and may not write it.
    """

    bin: str
    egress: tuple = ()
    passthrough_env: tuple = ()
    config_env: str = ""
    config_dir: str = ""
    seed_files: tuple = ()
    env: tuple = ()  # ((name, value), ...)
    tmpdir_env: tuple = ()
    seed_keep: tuple = ()  # ((file, rule), ...)
    seed_expiry: tuple = ()  # (file, key) or ()
    login_fix: str = ""


class BaseProvider:
    """Default, provider-agnostic implementation. Subclass and override only
    what differs for a specific CLI."""

    #: Registry key (e.g. "claude", "aider").
    name: str = "base"
    #: Executable basenames this provider claims.
    program_aliases: Sequence[str] = ()

    # --- identity --------------------------------------------------------- #
    def matches(self, program: str) -> bool:
        if not program:
            return False
        return program_basename(program) in self.program_aliases

    # --- launch ----------------------------------------------------------- #
    def build_launch_command(self, ctx: LaunchContext) -> Optional[str]:
        """The shell string tmux runs (before the exit-marker wrapper), or None
        to launch the bare program. Default: run the program, resuming it with
        ``--continue`` (falling back to a fresh run, except after a SIGKILL)
        when ``ctx.resume``."""
        prog = ctx.program
        if not prog:
            return None
        if ctx.resume:
            # Not after a SIGKILL (an OOM-killed CLI is not a failed resume).
            from .launch_script import unless_killed

            return "%s --continue || %s" % (prog, unless_killed(prog))
        return prog

    def mcp_launch_args(self, spec) -> tuple:
        """argv tokens that attach the MindFlock MCP server described by
        ``spec`` (a :class:`backend.providers.mcp_attach.McpSpec`) to this
        launch, or ``()`` when the CLI can't be auto-attached.

        The launch sites prepend these to the session's effective launch args
        (see :func:`backend.providers.mcp_attach.attach_args`); they are raw
        argv elements — every launch path shell-quotes launch args itself.
        Implementations may write per-session files (Claude's run file).
        Default: no auto-attach — the agent can still be pointed at
        ``mindflock mcp`` by hand.
        """
        return ()

    def mcp_servers(self) -> list:
        """This CLI's user-configured MCP servers, for Settings → Shared MCP
        servers: ``[{name, transport, command, shareable, caution, reason}]``
        (:func:`backend.providers.claude_mcp.list_servers`). Default: ``[]`` —
        the CLI's servers cannot be shared through the bridge (yet)."""
        return []

    # --- peer shared sessions (backend/peer) ------------------------------ #
    def sandbox_profile(self) -> Optional[SandboxProfile]:
        """How this CLI runs inside the peer sandbox, or ``None`` when it
        can't (see :class:`SandboxProfile`). Default: ``None``."""
        return None

    def sandbox_extra_seed(self, work_dir: str) -> dict:
        """Extra files for the sandbox home beyond ``seed_files``:
        ``{relative path: bytes}``. ``work_dir`` is the shared folder as the
        agent sees it. For CLIs whose login lives inside a larger state file
        that must NOT be copied whole (claude's ``.claude.json``). Default:
        none."""
        return {}

    def peer_mcp_args(self, spec) -> tuple:
        """argv tokens attaching ONLY the peer-mode MindFlock MCP described by
        ``spec`` (:class:`backend.providers.mcp_attach.PeerMcpSpec`) to a
        shared session's launch. NOT best-effort: raise ``ValueError`` when it
        can't be done — the launch is refused, because the peer tools are how a
        shared session works at all. Implementations should keep any OTHER MCP
        server (the user's, or one planted in the shared folder) from loading.
        Default: unsupported."""
        raise ValueError("provider %s has no peer-mode MCP attach" % (self.name or "?"))

    def peer_mcp_env(self, spec) -> dict:
        """Env vars the launch needs for :meth:`peer_mcp_args` (a CLI that
        reads its MCP config from an env var instead of a flag). Default:
        none."""
        return {}

    # --- worktree launcher script ----------------------------------------- #
    def owns_launcher(self, ctx: LaunchContext) -> bool:
        """Whether this provider generates a launcher script. Only providers that
        actually implement ``write_launcher`` (Claude) return True."""
        return False

    def write_launcher(self, ctx: LaunchContext) -> str:
        """Write a launcher script into ``ctx.workdir`` and return its path.

        Uses ``ctx.program``/``ctx.prompt``/``ctx.skip_permissions``. Base has no
        launcher concept; providers that own one override this.
        """
        raise NotImplementedError("%s has no launcher script" % self.name)

    def launcher_spec(self) -> LauncherSpec:
        """This CLI's flag vocabulary for the provisioned-workspace launcher.

        :func:`backend.session.provisioned.write_launcher` asks the provider that
        claims a session's program for this, so one generated script serves every
        CLI instead of hardcoding Claude Code's spelling. Base default mirrors
        :meth:`build_launch_command`: run the program bare, resume it with
        ``--continue`` (retried, then a plain launch), no skip-permissions flag
        and no prompt argument — the safe reading of an unknown program, since
        appending a flag it doesn't accept makes it refuse to start at all.
        """
        return LauncherSpec(natural_codes=_NATURAL_EXIT_CODES)

    # --- exit / resume policy --------------------------------------------- #
    def effort_spec(self) -> EffortSpec:
        """How this CLI spells reasoning effort. Default: it doesn't.

        An empty spec means a requested effort adds nothing to the launch — the
        honest answer for a CLI with no such setting (aider, goose, cline,
        opencode and any custom program), and the reason the neutral ladder in
        :mod:`backend.providers.effort` reports what it actually applied."""
        return EffortSpec()

    def is_natural_exit(self, code) -> bool:
        """True when the agent ended the way the user asked (clean quit / Ctrl-C)
        — i.e. restart fresh rather than ``--continue`` resume."""
        return code in _NATURAL_EXIT_CODES

    # --- start failures ---------------------------------------------------- #
    def start_failure_patterns(self) -> tuple:
        """How this CLI says it could not START for a reason outside the task
        (it could not read a file it needs: an I/O error on a stalled drive,
        a full disk, too many open files) — a tuple of
        :class:`backend.providers.start_failures.StartFailurePattern`. Read
        from the screen a young launch left (backend.web.core.start_guard).
        Default: none."""
        return ()

    def start_paths(self) -> tuple:
        """Absolute paths this CLI reads before it will start (a policy file,
        its config): ``mindflock doctor`` and the launch hold stat the ones on
        a Windows drive under WSL. Default: none."""
        return ()

    def start_failure(self, screen_text: str, live: bool = False):
        """The start failure on ``screen_text`` (a
        :class:`backend.providers.start_failures.StartFailure`), or None.
        ``live`` False: what the CLI left once its process was gone (exit
        patterns); True: its live pane (dialog patterns). See
        :func:`backend.providers.start_failures.match`."""
        from .start_failures import match

        patterns = self.start_failure_patterns()
        if not patterns:
            return None
        return match(patterns, screen_text, live=live)

    # --- terminal classification ------------------------------------------ #
    def trust_prompt(self) -> Optional[TrustSpec]:
        """The CLI's trust/confirmation prompt + the keystroke to dismiss it.

        Default mirrors the generic non-Claude handling: dismiss an "Open
        documentation url for more info" gate with 'D' then Enter. Claude
        overrides with its own per-folder trust + MCP patterns (Enter)."""
        return TrustSpec(
            patterns=("Open documentation url for more info",),
            keystroke=b"\x44\x0d",  # 'D' then Enter
        )

    def idle_prompt_pattern(self) -> Optional[str]:
        """A substring that signals the CLI is idle/waiting at a prompt (used to
        distinguish 'working' from 'waiting'), or None."""
        return None

    def waiting_prompt_patterns(self) -> tuple:
        """Substrings shown when the agent has PAUSED to ask the user something
        (tool-permission prompt, plan approval, clarifying question) and is
        blocked on an answer — distinct from merely idle after finishing. Lets
        the UI surface a 'clarify' state. Default: none (no such detection)."""
        return ()

    def working_pane_patterns(self) -> tuple:
        """Regexes shown while the CLI is running a turn (thinking / generating /
        awaiting a tool) — its in-flight status line, e.g. the spinner and an
        ``esc to interrupt`` hint. A match means the agent is WORKING even at ~0
        local CPU: during extended thinking the work runs server-side and the
        local process blocks on a network read, so it's indistinguishable from
        an idle prompt by CPU alone (the root cause of thinking reading as idle).
        These markers live on the very bottom pane lines that the activity change
        hash strips as per-frame noise, so the web layer scans the RAW pane for
        them, separately from that hash. Default: none (no such detection)."""
        return ()

    def parse_dialog(self, screen_text: str) -> Optional[dict]:
        """The dialog this CLI is blocked on, read from its VISIBLE screen
        (``tmux capture-pane`` without scrollback), or None.

        Called on every activity probe's screen (a parse reads as
        ``clarify`` whatever the hooks last said), by ``GET /dialog`` and by
        the typing guards, so the web UI can answer a permission / trust /
        question dialog in place with
        the dialog's own option buttons. A parse is the dict documented in
        :mod:`backend.providers.dialogs` (heading, question, command, detail,
        numbered ``options`` with a ``kind`` each, the cursor-free ``region``
        its id is hashed from). Must be conservative: None whenever the
        screen is not unmistakably a live selection menu — a wrong button is
        worse than none. Default: no parser (the UI shows the question line
        and a button that opens the pane)."""
        return None

    def parses_dialogs(self) -> bool:
        """Whether :meth:`parse_dialog` is implemented for this CLI — i.e.
        whether a capture of its screen can PROVE a dialog is up. The web
        layer then reads every activity probe's screen for one (a dialog on
        screen outranks whatever the CLI's hooks last said — see
        ``agent_state._agent_activity``). Default: True exactly when a
        subclass overrides :meth:`parse_dialog`."""
        return type(self).parse_dialog is not BaseProvider.parse_dialog

    def dialog_kinds(self) -> Tuple[str, ...]:
        """Which kinds of Needs-you card :meth:`parse_dialog` reads into
        answer buttons — ``permission`` / ``question`` / ``plan``
        (:data:`backend.providers.dialogs.LAYOUT_KINDS`). Default: none."""
        return ()

    # --- the 1.0 features, evenly ----------------------------------------- #
    #: The 1.0 features this CLI does not have (names from
    #: :data:`backend.providers.capabilities.CAPABILITIES`): a provider either
    #: has a feature or says here that it does not, so the UI shows plain
    #: words instead of a dead control (tests/unit/test_all_agents_even.py).
    LACKS: Tuple[str, ...] = ()
    #: ``{feature: sentence}``: this CLI's own words for a lack, in place of
    #: the template in :data:`backend.providers.capabilities.CAPABILITIES`.
    LACK_WORDS: Dict[str, str] = {}

    def lacks(self) -> Tuple[str, ...]:
        """The 1.0 features this CLI declares it does not have."""
        return tuple(self.LACKS)

    def lack_words(self) -> Dict[str, str]:
        """This CLI's own sentences for its lacks (may be empty)."""
        return dict(self.LACK_WORDS)

    def dialog_on_screen(self, screen_text: str) -> bool:
        """Screen evidence that the CLI is showing a live dialog RIGHT NOW —
        what every automated typer (the prompt-queue drain, the mailbox lane,
        ``delivery: "now"``, ``/send`` with ``dialog_safe``, a playbook
        paste) checks on a fresh capture just before it types, whatever the
        activity reading says: text plus Enter typed into a permission
        prompt approves it.

        A parse (:meth:`parse_dialog`) with options, else this CLI's
        waiting-prompt patterns or trust-gate phrases in the bottom lines of
        the screen (:func:`backend.providers.dialogs.dialog_on_screen`).
        Looser than the parse on purpose: a false positive only holds a
        message for a later pass. Never raises."""
        from . import dialogs

        try:
            parsed = self.parse_dialog(screen_text)
        except Exception:  # noqa: BLE001 — a parser bug falls back to patterns
            parsed = None
        try:
            waiting = tuple(self.waiting_prompt_patterns() or ())
        except Exception:  # noqa: BLE001
            waiting = ()
        try:
            spec = self.trust_prompt()
            # A gate scoped to the live bottom lines (aider) counts only while
            # it is there — an answered one still on screen holds nothing.
            trust = (
                tuple(spec.patterns)
                if spec and (not spec.tail_lines or spec.on_screen(screen_text))
                else ()
            )
        except Exception:  # noqa: BLE001
            trust = ()
        try:
            return dialogs.dialog_on_screen(
                screen_text,
                parsed if isinstance(parsed, dict) else None,
                waiting,
                trust,
            )
        except Exception:  # noqa: BLE001 — evidence we can't read is no evidence
            return False

    def input_holds(self, screen_text: str, sent: str) -> Optional[bool]:
        """Whether the CLI's input box on ``screen_text`` still holds ``sent``,
        the text an automated typer submitted: True (it is still sitting
        there, unsubmitted), False (the box is EMPTY — the CLI took it), or
        None (no box found, or it holds something else: can't tell).

        The prompt-queue drain asks this after a send with the session idle
        and settled, to learn that a send the CLI handled locally (a slash
        command fires no hook and starts no turn) was consumed. Only False
        acts, so a CLI that does not implement it keeps the drain's slow
        fallback. Default: None."""
        return None

    def input_draft(self, screen_ansi: str) -> Optional[bool]:
        """Whether the CLI's input box on ``screen_ansi`` (``capture-pane -e``:
        colours kept) holds text a person typed and did not submit: True, False
        (empty, or only the CLI's own placeholder/suggestion), or None (no box
        found: can't tell). The rows' ``draft`` (core/draft.py) reads it to say
        "Writing…" for a half-written prompt. Default: None — a CLI that does
        not implement it never shows Writing… and costs no capture."""
        return None

    def reads_input_box(self) -> bool:
        """Whether :meth:`input_draft` can answer at all for this CLI: what
        decides if a capture is worth taking (core/draft.py) and if a session
        can move between devices by itself (core/placement_handoff.py: one
        whose box can't be read moves only by hand)."""
        return type(self).input_draft is not BaseProvider.input_draft

    def progress_token_pattern(self) -> Optional[str]:
        """A regex with ONE capture group holding a monotonically climbing turn
        counter from the CLI's status line (e.g. the ``12.3k tokens`` figure Claude
        Code shows while working). The captured value may carry a ``k``/``m``
        suffix; the web layer normalizes it and treats any INCREASE since the last
        poll as positive proof of work — robust where CPU is ~0 (thinking) and the
        spinner glyph is too volatile to match. Default: no such counter."""
        return None

    # --- activity signal ---------------------------------------------------- #
    def activity_state(self, session_name: str) -> Optional[str]:
        """The CLI's own report of what it is doing right now, or None.

        Providers whose CLI can announce its state (Claude Code via hooks —
        see :meth:`install_activity_hooks`) return ``"working"`` / ``"idle"`` /
        ``"clarify"`` read from a per-session marker file; the web layer treats
        that as authoritative over pane-hash guessing. Default: no such signal.
        """
        return None

    def background_jobs(self, session_name: str) -> Optional[list]:
        """Background jobs the CLI left running after its turn, as last
        classified by :meth:`activity_state` (see ``claude_background`` for the
        shape), or None when the CLI has no such notion or it is unknown.
        Default: None."""
        return None

    def pending_timers(self, session_name: str, workdir: str) -> Optional[list]:
        """Timers the CLI armed inside itself that will wake the agent with no
        process alive meanwhile (Claude Code's ``/loop`` wakeup, a cron job):
        ``[{"kind", "at", ...}]``, empty when none, or None when this CLI has
        no such notion or it can't be told. An idle session with one is not
        finished (``web.core.auto_close``). Default: None."""
        return None

    def reports_activity(self) -> bool:
        """Whether this CLI announces its own state at all (hooks installed by
        :meth:`install_activity_hooks`, or a live query).

        NOT the same question as ``activity_state(...) is None``, which is also
        what a CLI that DOES report says while its marker is merely stale. The
        web layer needs the CAPABILITY: a session whose CLI can speak for itself
        must never have a turn-end ANNOUNCEMENT built out of pane guesswork —
        see ``agent_state._verdict``'s ``arms`` argument. Default: no.
        """
        return False

    def activity_state_age(self, session_name: str) -> Optional[float]:
        """Seconds since :meth:`activity_state` was last refreshed, or None.

        A marker-based signal only updates when the CLI fires a hook (tool call,
        prompt submit, stop, notification); between those it goes stale. The web
        layer uses this age to stop trusting a stale ``working`` / ``clarify``
        marker and fall back to live pane inspection. Default: no signal (None),
        which the web layer reads as "trust the state" (unchanged behaviour).
        """
        return None

    def install_activity_hooks(self, workdir: str, session_name: str) -> None:
        """Arrange for the CLI launched in ``workdir`` to report its activity
        for ``session_name`` (feeding :meth:`activity_state`). Called
        best-effort right before a session launches. Default: no-op."""
        return None

    def carries_conversation(self) -> bool:
        """Whether this CLI's conversation survives a move to ANOTHER folder:
        after :meth:`carry_workdir` (old, new), a resume launch in ``new``
        continues the same chat. "Move to repo…" (``Instance.MoveToRepo``)
        resumes when True and otherwise starts the agent fresh on a summary
        of the earlier chat. Default False: a CLI that keys its history by
        folder and declares no carry would resume nothing."""
        return False

    def device_carry(self):
        """The module that carries this CLI's conversation to another of the
        person's devices (its ``conversation_*`` functions, used by
        ``core.session_handoff``), or None: a move continues from a summary."""
        return None

    def carry_workdir(self, old: str, new: str) -> None:
        """Carry the CLI's per-DIRECTORY state from ``old`` to ``new`` after
        the engine moved a session's workspace there (``MoveWorkspace``), so
        the resume launch in ``new`` still finds the conversation. Called
        best-effort between the move and the relaunch. Default: no-op — a CLI
        that keys its state by session id, not by folder, has nothing to
        carry."""
        return None

    # --- red-zone guard (roadmap: Code Map + red zones) -------------------- #
    def red_zone_guard(self) -> bool:
        """Whether this CLI's tool hooks can HARD-BLOCK a red-zone edit (a
        PreToolUse deny that MindFlock installs and manages).

        Only Claude Code returns True today: its hooks hot-reload and MindFlock
        controls the settings file. Every other provider is *detect-only* — its
        feed records still light up the map and register breaches, but nothing is
        blocked. Default: False."""
        return False

    def hooks_hot_reload(self) -> bool:
        """Whether the CLI re-reads its hooks config mid-session, so re-pinning
        the settings file arms a running session with no relaunch. Claude Code
        does (verified against 2.1.284). Default: False."""
        return False

    def plan_supported(self) -> bool:
        """Whether the plan loop (declared ``mindflock-plan`` block or ExitPlanMode
        capture) works for this CLI. Requires a readable transcript, so only
        Claude returns True. The Map hides the plan UI when this is False.
        Default: False."""
        return False

    def clear_context_command(self) -> Optional[str]:
        """What to type into the agent to clear its conversation (a fresh
        context in the same session), or None when the CLI has no such
        command. A flight's Loop stop with ``fresh`` delivers it into the
        session's queue before each repeat (docs/flights.md "Round 16").
        Default: None (nothing to send)."""
        return None

    def voice_prompt_hook(self) -> bool:
        """Whether this CLI's prompt-submit hook injects MindFlock's voice
        instruction itself (``activity_markers.VOICE_INSTRUCTION``, printed by
        the installed ``UserPromptSubmit`` hook when it consumes the
        session's one-shot ``<voice dir>/<session>.next`` request, which the
        /send delivery arms right before typing a ``say: true`` prompt). Only
        Claude Code documents a prompt hook's stdout as injected context. For
        every other CLI the delivery types the instruction after a ``say:
        true`` prompt instead — so a provider must answer True only when the
        hook really does it, or the agent never hears the request (an armed
        file nobody consumes) or reads the sentence twice. The same hook prints
        Flock mode's workers request (the session's ``.flock`` file) on every
        prompt, so a True here also means /send never types that request.
        Default: False."""
        return False

    def last_assistant_text(
        self,
        session_name: str,
        workdir: str,
        contains: Optional[str] = None,
        transcript_path: Optional[str] = None,
    ) -> Optional[str]:
        """The newest assistant text block for this window, optionally filtered to
        blocks containing ``contains`` (e.g. ``"mindflock-plan"``). Used by the
        Map's plan capture. ``transcript_path`` (from a feed record) is preferred
        when given and readable. Default: provider has no transcript (None)."""
        return None

    def last_turn_snippet(self, session_name: str, workdir: str) -> Optional[str]:
        """A one-line snippet of the session's latest conversational turn
        (newest assistant/user message, first meaningful line, ≤120 chars) for
        N-session triage, or None. Default: provider has no transcript to read.
        Implementations must be cheap — this is called from the UI poll."""
        return None

    def last_prompt_snippet(self, session_name: str, workdir: str) -> Optional[str]:
        """A one-line snippet of the newest USER prompt (first meaningful
        line, ≤120 chars) — what the human last asked this session to do; the
        panes pin it above the terminal. Same cheapness contract as
        :meth:`last_turn_snippet`. Default: no transcript to read."""
        return None

    def last_prompt_full(self, session_name: str, workdir: str) -> Optional[str]:
        """The newest USER prompt's whole body (capped ~4000 chars) — the
        pinned line's hover/click expansion. Must come from the same entry
        :meth:`last_prompt_snippet` reported. Default: no transcript."""
        return None

    def find_prompt_full(
        self, session_name: str, workdir: str, prefix: str
    ) -> Optional[str]:
        """Full body of the newest USER prompt starting with ``prefix`` (a
        width-truncated line from the terminal), for expanding OLDER prompts
        than the latest. Default: no transcript to search."""
        return None

    # --- per-session resume thread ----------------------------------------- #
    def resume_thread_id(self, session_name: str) -> str:
        """The conversation/session id recorded for THIS window, or ``""``.

        Several windows can share one working directory; the CLIs' bulk resume
        flags (``--continue`` / ``resume --last``) pick the newest conversation
        for the directory, so siblings all resumed the same thread. Providers
        that can resume by id use this in their resume launch command instead.
        """
        from . import thread_markers

        return thread_markers.read(session_name)

    def repair_resume_thread(self, session_name: str, workdir: str) -> str:
        """Before a resume: when the conversation recorded for this window
        cannot be resumed (it never came to exist) and an earlier one of the
        window's own can, make that one current again → the id restored, or
        ``""``. Default: nothing (the provider cannot tell). Claude checks
        the transcript files. Must be cheap and never raise."""
        return ""

    def record_thread(
        self,
        session_name: str,
        workdir: str,
        since_ts: Optional[float] = None,
        profile_id: str = "",
    ) -> None:
        """Discover and persist the conversation id this window is running
        (feeding :meth:`resume_thread_id`). ``since_ts`` is the current tmux
        pane's creation time — only conversations started after it belong to
        this run. ``profile_id`` is the auth profile the session runs as, so
        the id is also remembered per account and survives a swap away and
        back (:mod:`backend.providers.thread_markers`). Called best-effort from
        the UI poll; must be cheap. Default: provider has no discoverable
        thread (Claude records via its hooks instead)."""
        return None

    # --- usage-limit detection (roadmap D) -------------------------------- #
    def usage_limit_patterns(self) -> Sequence[str]:
        """Regexes that identify this CLI's 'usage limit reached' screen.
        Default: the shared :data:`usage_limits.DEFAULT_LIMIT_PATTERNS`."""
        from .usage_limits import DEFAULT_LIMIT_PATTERNS

        return DEFAULT_LIMIT_PATTERNS

    def usage_credits_patterns(self) -> Sequence[str]:
        """Regexes for this CLI's "the plan window is spent, now billing paid
        credits" notice (Claude Code: "Now using usage credits") — the window
        is OPEN, not a limit. Default: the shared
        :data:`usage_limits.CREDITS_OPEN_PATTERNS`."""
        from .usage_limits import CREDITS_OPEN_PATTERNS

        return CREDITS_OPEN_PATTERNS

    def usage_limit_state(
        self, pane_text: str, now: Optional[float] = None, session_name: str = ""
    ) -> dict:
        """``{"limited": bool, "reset_at": float|None, "credits": bool}`` from
        the agent pane — whether the CLI is currently usage-limited and when
        it resets, so the queue can wait out the limit and resume when it
        reopens. ``credits``: the newest notice says it runs on paid credits
        (not limited, whatever the plan meter reads). ``session_name`` (the
        tmux session) lets a CLI that reports its own failures answer first
        (Claude: :meth:`turn_failure`); the default reads the pane alone."""
        from .usage_limits import detect_limit

        return detect_limit(
            pane_text,
            self.usage_limit_patterns(),
            now,
            credits_patterns=self.usage_credits_patterns(),
        )

    def signed_out_patterns(self) -> Sequence[str]:
        """Regexes for this CLI's own "you are not signed in" screen (a
        login-method menu, "Please run /login") — matched against a prompt on
        its screen. An unattended run parked on one is said as "<agent> is
        logged out on <device>" with the fix (core.unattended). Default: none
        (the CLI's signed-out screen is not known)."""
        return ()

    def turn_failure(
        self, session_name: str, since: Optional[float] = None
    ) -> Optional[dict]:
        """How the session's last turn ended on an error, in the CLI's own
        words, while that is still the newest thing it did: ``{"kind":
        "limit" | "auth" | "billing" | "error", "error", "ts", "message",
        "details", "profile", "cause"}``; ``cause`` is ``refused`` when the
        turn's own words show the vendor refused the conversation itself (a
        conversation continued from another account), ``transient`` for a
        passing fault (overloaded, the network), else "" (the provider owns
        these patterns). ``since``: the tmux incarnation's start.
        Default None: the CLI reports no such thing (Claude does, through its
        ``StopFailure`` hook — :mod:`claude_signals`)."""
        return None

    def turn_fault_patterns(self) -> tuple:
        """How this CLI's failed TURN says the cause is outside the task (it
        could not read a file it needs: a drive that stopped answering while
        it ran) — a tuple of
        :class:`backend.providers.start_failures.StartFailurePattern`,
        matched against what :meth:`turn_failure` reports the turn said
        (``on`` is not used: the text is the CLI's own, not a screen).
        Default: none."""
        return ()

    def turn_fault(self, session_name: str, since: Optional[float] = None):
        """The session's current turn failure when its cause is outside the
        task: ``(StartFailure, ts)``, else None. A failure the CLI filed as a
        limit, a sign-in or an account problem is never one. Read by
        :mod:`backend.web.core.turn_guard`. Never raises."""
        try:
            patterns = self.turn_fault_patterns()
            if not patterns:
                return None
            f = self.turn_failure(session_name, since=since)
            if not isinstance(f, dict) or f.get("kind") != "error":
                return None
            from .start_failures import find

            text = "%s\n%s" % (f.get("details") or "", f.get("message") or "")
            hit = find(patterns, text)
            if hit is None:
                return None
            return hit, float(f.get("ts") or 0)
        except Exception:  # noqa: BLE001 — a signal never breaks a poll
            return None

    # --- one model spent: step down (core.model_downshift) --------------- #
    def model_ladder(self) -> Sequence[str]:
        """This CLI's models, best first, by the names its limit notices use
        ("fable", "opus", "sonnet"…): when one is spent while the plan still
        has room, the session steps to the next. Empty (the default) = the CLI
        has no per-model limits MindFlock can step around."""
        return ()

    def model_choices(self) -> Sequence[str]:
        """The models a person can pick when starting a session on this CLI
        (the New dialog's and the phone's Model picker), best first. Each is
        sent as the session's ``profile_model``. ``()`` = no picker, the CLI
        runs on its own default.

        :meth:`model_ladder`, but only for a CLI a bare model can actually
        reach (``auth_profiles.model_route``): offering a pick the launch
        would quietly drop is worse than offering none."""
        from .auth_profiles import model_route

        try:
            ladder = tuple(str(m) for m in self.model_ladder() if str(m).strip())
        except Exception:  # noqa: BLE001 — a broken provider just has no picker
            return ()
        if not ladder:
            return ()
        # Reachable through an account route, or through the CLI's own
        # declared launch flag ([launch] model_args).
        try:
            own_flag = bool(self.session_model_args(ladder[0]))
        except Exception:  # noqa: BLE001
            own_flag = False
        return ladder if (model_route(self.name) or own_flag) else ()

    def model_switch_command(self, model: str) -> Optional[str]:
        """What to type to switch the running CLI to ``model`` (Claude Code:
        ``/model opus``), or None when it can't be switched in place."""
        return None

    def model_default_file(self, inst=None) -> Optional[str]:
        """A JSON file whose ``"model"`` key the switch command also rewrites
        as the CLI's default for new sessions (Claude Code's settings.json),
        so the downshift can put the person's own default back. None = the
        switch leaves no default behind."""
        return None

    def model_launch_args(self, model: str) -> tuple:
        """The flags that start a launch on ``model`` of :meth:`model_ladder`
        (``--model opus``), used while a model above it is used up
        (:mod:`backend.providers.model_spent`). ``()`` = this CLI can't be
        told at launch."""
        return ()

    def session_model_args(self, model: str) -> tuple:
        """The flags that start a launch on a session's own model pick
        (``profile_model``) when no account route carries it — a config
        provider's ``[launch] model_args``. Unlike :meth:`model_launch_args`
        it takes any model name, not only a :meth:`model_ladder` rung.
        ``()`` = this CLI has no launch-time model flag declared (the
        built-in CLIs route theirs through :mod:`.auth_profiles`)."""
        return ()

    def model_limit_patterns(self) -> Sequence[str]:
        """Regexes for a limit notice that names its model (a ``model``
        group). Default: :data:`usage_limits.MODEL_LIMIT_PATTERNS`."""
        from .usage_limits import MODEL_LIMIT_PATTERNS

        return MODEL_LIMIT_PATTERNS

    def model_limit(
        self, pane_text: str, now: Optional[float] = None
    ) -> Optional[dict]:
        """``{"model", "next", "reset_at"}`` when the newest notice on the
        pane is a limit on one model of :meth:`model_ladder`, else None."""
        ladder = self.model_ladder()
        if not ladder:
            return None
        from .usage_limits import detect_model_limit

        return detect_model_limit(
            pane_text, ladder, self.model_limit_patterns(), now=now
        )

    # --- minimal / connection-free launch (roadmap E) -------------------- #
    def minimal_launch_command(
        self, workdir: str = "", session_name: str = ""
    ) -> Optional[str]:
        """A launch command with NO MCP servers / connections attached, for the
        scheduled window-refresh: a throwaway session that only needs to accept a
        1-token ping to anchor the usage window. Default: run the program bare."""
        prog = self.program_aliases[0] if self.program_aliases else self.name
        return prog or None

    # --- a tree nobody here vouched for (providers/tree_guard) ------------ #
    def tree_config(self) -> Optional[Tuple[str, ...]]:
        """The files this CLI loads from the folder it starts in that can make
        it run something by itself (hooks, MCP servers, plugins, settings that
        name commands), as git pathspecs (a file, or a folder and everything
        under it). ``()``: it loads none. None (the default): MindFlock doesn't
        know, so in a tree nobody here vouched for it never starts without the
        person's approval (:mod:`backend.providers.tree_guard`). Instruction
        files (``AGENTS.md`` and the like) are text, not listed."""
        return None

    def tree_config_off_args(self, session_name: str = "") -> Optional[Tuple[str, ...]]:
        """argv tokens that make this CLI ignore :meth:`tree_config` (the
        person's own and MindFlock's settings still load), with no question
        asked, for the session ``session_name`` (its tmux name); None (the
        default): it has no such switch. A launch line without every one of
        these tokens is refused (:func:`backend.providers.tree_guard.refusal`)."""
        return None

    def prepare_tree_off(self, workdir: str, session_name: str) -> None:
        """Before a launch with :meth:`tree_config_off_args` in a tree nobody
        vouched for: put MindFlock's own settings where the switch still
        reads them (outside the tree). Raises when it can't: the launch is
        then held. Default: nothing."""
        return None

    def tree_own_files(self) -> Tuple[str, ...]:
        """Files among :meth:`tree_config` MindFlock itself writes into the
        tree (its hooks file): compared without MindFlock's own entries."""
        return ()

    # --- headless one-shot ------------------------------------------------ #
    def oneshot_argv(self, prompt: str) -> Optional[list[str]]:
        """argv that asks this CLI ONE question and prints the answer, or None.

        The way MindFlock uses a model for its own purposes — no tmux, no PTY, no
        session — currently just writing commit messages
        (:mod:`backend.web.core.commit_message`). None means "this CLI has no
        text-only mode we trust", and every caller must have a no-model fallback
        for that: a provider that can't answer must never block the work.

        The default is None rather than a guess. Print-mode spellings genuinely
        conflict between CLIs (``-p`` prints for claude and plans for cline), and
        a wrong flag would launch an editing agent on the user's worktree.
        """
        return None

    def stream_chat_argv(
        self, system_prompt: str, model: str = ""
    ) -> Optional[list[str]]:
        """argv for a LONG-LIVED text-only chat process, or None.

        The voice assistant (:mod:`backend.web.core.voice_assistant`) keeps
        one such process warm and writes each user turn to its stdin as one
        ``{"type": "user", "message": …}`` JSON line; the process answers on
        stdout as JSON lines (Claude Code's ``stream-json``: ``stream_event``
        text deltas, then a ``result`` line per turn) and stays up for the
        next turn. No tools, no MCP servers, no settings files: it only
        talks. ``system_prompt`` replaces the CLI's own; ``model`` "" = the
        CLI's default.

        None (the default): this CLI has no such mode we trust — the
        assistant then asks :meth:`oneshot_argv` once per turn instead.
        """
        return None

    # --- usage-window knowledge (roadmap E) ------------------------------- #
    def usage_window(self) -> dict:
        """How this CLI's usage limits reset in time — the knowledge the
        scheduled window-refresh and the UI use.

        Returns ``{kind, hours, weekly_hours, note}``. ``kind``: ``"rolling"``
        (a sliding window that anchors on first use), ``"daily"`` (per-day
        quota), or ``""`` (unknown / pay-per-token — no MindFlock-managed
        window). Default: unknown."""
        return {"kind": "", "hours": 0.0, "weekly_hours": 0.0, "note": ""}

    def usage_mode(self) -> str:
        """How this CLI's usage is PAID for — drives whether the UI leads with
        dollars or with window/reset info.

        ``"metered"``: pay-per-token (own API key) — dollar estimates are real
        marginal spend, so show them. ``"windowed"``: a subscription plan — the
        marginal cost of a turn is $0 and dollar figures are only API-equivalent
        estimates, so lead with percent-used / reset time instead. Default
        derives from :meth:`usage_window`: a declared window kind means a plan;
        no window means metered."""
        return "windowed" if (self.usage_window() or {}).get("kind") else "metered"

    def usage_live(self) -> Optional[dict]:
        """Authoritative live usage from the provider's own service, if it has
        one — ``{"percent_used", "end", "weekly", "extra"}`` (all optional) or
        None. When present it overrides MindFlock's transcript-derived window
        estimate (which can drift). Default: no live source.

        ``percent_used``/``end`` are the HEADLINE window; ``window_kind``
        (``"session"`` | ``"weekly"``) says which one it is — a plan with only
        a weekly limit reports ``"weekly"`` and ``session: None``. Absent =
        ``"session"``."""
        return None

    def usage_live_display(self) -> Optional[dict]:
        """The live reading for DISPLAY (the cost panel). May be older than
        :meth:`usage_live`'s — then it carries ``stale: True`` and
        ``fetched_at`` so the UI can say "as of …". Default: the same."""
        return self.usage_live()

    def usage_plan_shape(self) -> Optional[dict]:
        """What the provider's last good live reading said about the plan's
        windows — ``{"session": bool, "weekly_end": epoch | None}`` — so a
        FALLBACK estimate (live reading unavailable) models the windows the
        plan really has: ``session`` False = weekly-only, never estimate a
        5-hour window. None = unknown (no live source or no reading yet)."""
        return None

    def usage_periods(self) -> Optional[dict]:
        """Rolling-window token+cost totals for THIS provider, keyed
        ``{day, week, month, year}`` with each value
        ``{in, out, cache_read, cache_write, cost}`` — the per-provider
        equivalent of the combined breakdown, read from the provider's own
        on-disk history. Default: no history available (None)."""
        return None

    def usage_estimated_before(self) -> Optional[str]:
        """``"YYYY-MM-DD"`` when :meth:`usage_periods`' year total includes
        approximate days before that date (history kept from an older, less
        exact ledger whose transcripts are gone); ``None`` when it is exact."""
        return None

    def usage_panel_visible(self) -> bool:
        """Whether this provider appears in the sidebar's overall cost/usage
        panel by DEFAULT (tabs + combined totals). Only the bundled default
        CLIs (claude/codex/antigravity/aider) opt in, so the panel isn't
        cluttered by every provider that happens to run a session. Default:
        hidden."""
        return False

    # --- connection: install + login (Settings → Providers) --------------- #
    def install_hint(self) -> str:
        """A copy-paste command that installs this CLI, or ``""`` when there is
        no provider-specific one (the UI then falls back to a platform
        package-manager hint keyed on the program name). Default: none."""
        return ""

    def version_args(self) -> tuple:
        """Arguments that make this CLI print its version and exit (the doctor
        shows it next to the path), or ``()`` for no probe. Default: none — a
        CLI is never run with a guessed flag."""
        return ()

    def login_command(self) -> Optional[str]:
        """The command the one-click "Log in" terminal runs so the user can
        authenticate the CLI *through the CLI itself*. Default: run the program
        bare (many CLIs prompt to log in on first launch)."""
        prog = self.program_aliases[0] if self.program_aliases else self.name
        return prog or None

    def auth_evidence(self) -> str:
        """Best-effort human string when the CLI looks logged in, else ``""``
        (reported as "login status unknown", never "logged out"). Default: no
        probe — providers that know where their credentials live override this."""
        return ""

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
        """Tokens used since ``since_ts``. Default: provider has no telemetry.

        ``since_ts``/``until_ts`` bound the session's lifetime in the shared
        workspace: when several sessions share one ``workdir`` (a window and its
        copies — ``shared_cwd=True``), ``until_ts`` is the next sibling session's
        start, so each session's telemetry is attributed to only its own
        conversation(s) instead of summing every run in the folder. When
        ``shared_cwd`` is False (the only session on the cwd) the provider keeps
        simple ``since_ts`` filtering so a resumed/continued conversation still
        counts. ``None`` = open-ended.

        ``threads`` / ``other_threads`` are the conversation ids this window /
        its cwd siblings recorded (``thread_markers.history``): a provider that
        can map ids to its files attributes those exactly and keeps the time
        heuristic for unrecorded ones. Optional ``cost`` is the provider's own
        per-turn-priced USD total; without it the web layer prices the sums
        with ``model``.

        ``ctx`` is the newest turn's context-window fill; ``model`` is that turn's
        model id (used to price the raw sums). Providers without telemetry return
        zeros — the web layer then reports no cost/context for them.
        """
        return {
            "in": 0,
            "out": 0,
            "cache_read": 0,
            "cache_write": 0,
            "ctx": 0,
            "model": "",
        }


# A structural alias — callers type against "CodingProvider"; BaseProvider (and
# its subclasses) satisfy it. Kept simple (no typing.Protocol) to avoid runtime
# import cost; BaseProvider IS the canonical shape.
CodingProvider = BaseProvider
