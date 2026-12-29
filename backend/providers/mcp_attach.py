"""Attach the MindFlock MCP server to every session's agent CLI, per launch.

An agent that can see the rest of the flock — list sessions, read another
window's output, message a peer, spawn and steer workers — talks to the
MindFlock web server through the stdio MCP server in :mod:`backend.mcp`. This
module is the launch-side half: for each (re)launch it builds a
:class:`McpSpec` (which interpreter, which server, which session the agent IS)
and asks the session's provider for the CLI flags that attach it
(:meth:`~backend.providers.base.BaseProvider.mcp_launch_args`).

Per-launch FLAGS, never a merge into a CLI's own config file:

* Claude Code keys ``~/.claude.json`` project entries by the CANONICAL git root
  (verified live against 2.1.289), so a local-scope server written under a
  worktree's key never loads — and writing it under the repo key would leak the
  server into the user's own ``claude`` runs and make per-session cleanup
  impossible. Claude instead gets ``--mcp-config=<run file>``: a 0600 JSON file
  under :func:`run_dir`, rewritten on every launch, deleted by :func:`forget`.
* Codex gets ONE ``-c mcp_servers.mindflock={...}`` inline table, so an auth
  profile's ``CODEX_HOME`` (a per-account dir) is covered without touching any
  ``config.toml``.

The flags are prepended to the effective launch args at the launch sites
(:meth:`Instance._configure_launch_command`, the web relaunch in
``agent_sessions._ensure_agent_session``, the Assistant addon) — never inside
``build_launch_command`` / ``write_launcher`` themselves, so the golden launcher
scripts and exact-string launch tests are unaffected — and never persisted into
``Instance.LaunchArgs`` (they would show in the UI and go stale with the port).

Everything here is best-effort: :func:`attach_args` returns ``()`` on any
failure, and a session then simply launches without the MCP, exactly as before.

Every launch site also records whether THIS launch got the flags
(:func:`note_launch`), in memory, keyed by tmux session name: the session row's
``mcp_attached`` is what tells the UI that an agent started before the toggle
went on (or resumed by a path that bypasses the flags) has no MindFlock tools —
pasting a prompt that names them would only confuse it. Never persisted: after
a server restart a still-running agent was launched by another process, and
the honest answer is "unknown" (None).

Off switches: ``general.agent_mcp = false`` in settings, or
``MINDFLOCK_AGENT_MCP=0`` in the server's environment (wins over settings).
Live sessions pick a change up on their next (re)launch only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sys
import threading
from dataclasses import dataclass
from typing import Optional, Tuple

from backend import muxchoice
from backend import osflags
from backend.fsutil import atomic_write_json

__all__ = [
    "SERVER_NAME",
    "MODULE",
    "AUTO_APPROVED_TOOLS",
    "SCOPES",
    "DEFAULT_SCOPE",
    "McpSpec",
    "enabled",
    "configured_scope",
    "server_port",
    "mcp_python",
    "mcp_pythonpath",
    "build_spec",
    "attach_args",
    "script_attached",
    "refresh_launcher_config",
    "note_launch",
    "last_launch",
    "launch_attached",
    "supported_providers",
    "run_dir",
    "run_file_path",
    "run_files",
    "claude_config",
    "write_claude_config",
    "claude_tool_names",
    "codex_server_table",
    "forget",
    "peer_tool_names",
    "peer_env",
    "peer_attach_args",
    "write_peer_claude_config",
]

#: The server's name in every CLI's config. Claude Code names its tools
#: ``mcp__mindflock__<tool>`` from it — the spelling the MCP's own delivery and
#: report-back texts tell agents to call.
SERVER_NAME = "mindflock"

#: ``python -P -m backend.mcp``. ``-P`` (3.11+) keeps the agent's cwd off
#: ``sys.path``: an agent working ON MindFlock (a MindFlock worktree) would
#: otherwise import that branch's half-edited ``backend/`` package — or fail on
#: a branch that has no ``backend/mcp`` at all.
MODULE = "backend.mcp"
_PYTHON_ARGS = ("-P", "-m", MODULE)

#: Tools an agent may call without a permission prompt: reading the flock, its
#: own inbox, waiting, and reporting back to its OWN parent. A worker launched
#: without skip-permissions would otherwise block on its very first
#: report-back, which its parent can only observe as ``clarify``.
#:
#: ``send_message`` is deliberately NOT here: it can push text into ANY local
#: session, including one running with skip-permissions. Pre-approving it would
#: let a session whose every Bash/network call needs a human (say, one reading
#: a prompt-injected issue) steer a session that needs none — so in a gated
#: session it asks, like any other way of reaching outside the session.
#: Spawning, killing, re-parenting and answering another session's dialog keep
#: prompting too — and so do ``spawn_ticket_session`` (it provisions a session
#: and may move the ticket on its board), ``ship_session`` and
#: ``set_autopilot`` (they push code, open PRs and can merge them).
#: ``list_tickets`` only reads the Intake panel's cached ticket list. Of the
#: team-run tools the reads (``get_run``, ``list_runs``, ``wait_for_run``) are
#: here, and a split LEAD's two reports, which are report-only like
#: ``report_result``: ``propose_run_plan`` only stores a plan for the USER to
#: approve, and ``report_integrated`` only claims a merge the server re-verifies
#: by ancestry (lead-only, a waiting member with commits) — without them a lead
#: in a permission-gated session parks on a dialog in planning. ``start_team_run``
#: starts sessions that push and open PRs, and ``control_run`` cancels / retries
#: / releases a group: those keep asking.
AUTO_APPROVED_TOOLS = (
    "whoami",
    "list_sessions",
    "get_session",
    "read_output",
    "get_diff",
    # Flights (round 16): the two reads — a description turned into steps,
    # and a flight's state. Starting or steering one still asks.
    "describe_flight",
    "flight_status",
    "check_inbox",
    "wait_for_message",
    "wait_for_session",
    "report_result",
    "list_tickets",
    "get_run",
    "list_runs",
    "wait_for_run",
    "propose_run_plan",
    "report_integrated",
    # The person's To-do list: adding to it is telling the person something,
    # and an ask before each manual step would be the very interruption the
    # list exists to spare them. Changing an item still asks.
    "add_todo",
    "list_todos",
    # Follow-ups: registering one is telling the person "check this later"
    # (an ask each time would discourage the very habit), reading is a read,
    # and report_check is a report like report_result — a fresh read-only
    # check session parked on a dialog would leave its check stalled.
    # Changing or removing one still asks.
    "add_followup",
    "list_followups",
    "report_check",
    # PR watch: mode "status" is a read (the PR's checks and log ends), and
    # arming it on your own session only asks MindFlock to tell you, between
    # turns, when your PR changes; the notes are MindFlock's own words (check
    # names quoted). Arming it on another session needs that session to be
    # one you manage. An ask each time would park a gated worker that just
    # pushed on a dialog, the moment it hands its PR to CI.
    "watch_pr",
    # The person's own notes on a session's diff, left FOR its agent: reading
    # them is the point of "I left notes on the diff", and take=true only
    # marks them taken. An ask first would park a gated agent on a dialog.
    "list_review_notes",
    # A report about MindFlock itself: the tool only stores a draft that the
    # person reads and sends from the app, so asking first would be a second
    # confirmation of the same thing.
    "report_issue",
)

#: Management scopes the MCP server understands, narrowest first; the attach
#: config hands the configured one to every session (``MINDFLOCK_MCP_SCOPE``).
SCOPES = ("readonly", "children", "all")
DEFAULT_SCOPE = "children"

#: The bind used when nothing else names the server's port (``run.py``'s own
#: default).
DEFAULT_PORT = 8765
_HOST = "127.0.0.1"

#: Client-side ceilings, a little above the MCP's longest wait (1500 s), so a
#: long ``wait_for_session`` returns its own timeout instead of being cut off.
#: Claude takes milliseconds in its per-server ``timeout`` (accepted in
#: ``--mcp-config`` files — verified against 2.1.289, which drops a server whose
#: ``timeout`` is not a number, so the key is schema-checked, not ignored);
#: Codex takes seconds.
TOOL_TIMEOUT_S = 1620
STARTUP_TIMEOUT_S = 30

#: Codex starts stdio servers with a CLEARED environment (only HOME, PATH, USER,
#: LANG, TERM, TMPDIR, … plus ``env``/``env_vars``), so the tmux identity
#: fallback and the auth token have to be forwarded by name.
_CODEX_ENV_VARS = ("TMUX", "TMUX_PANE", "TMUX_TMPDIR", "MINDFLOCK_AUTH_TOKEN")

#: What else a cleared environment must carry on native Windows. A Windows
#: process breaks without ``SystemRoot`` (Python cannot seed its RNG, sockets
#: fail); identity reaches the session host through ``MINDFLOCK_HOME`` /
#: ``USERPROFILE`` (its rendezvous file, ``backend.session.winmux.proto``),
#: and ``PATH``/``PATHEXT``/``COMSPEC`` let it run ``git`` and the ``tmux``
#: shim. (Claude Code hands its stdio servers its whole environment — verified
#: on Windows, 2.1.232 — so only Codex's attach needs the list.)
_CODEX_WINDOWS_ENV_VARS = (
    "SystemRoot",
    "USERPROFILE",
    "HOME",
    "MINDFLOCK_HOME",
    "APPDATA",
    "LOCALAPPDATA",
    "PATH",
    "PATHEXT",
    "COMSPEC",
    "TEMP",
    "TMP",
)


#: With herdr: where the session host's rendezvous file and herdr's socket are,
#: when they are not in their usual places.
_CODEX_HERDR_ENV_VARS = ("MINDFLOCK_HOME", "XDG_CONFIG_HOME", "HERDR_SOCKET_PATH")


def codex_env_vars() -> tuple:
    """The names Codex forwards to the MCP server (``env_vars``): the identity
    and token vars, plus :data:`_CODEX_WINDOWS_ENV_VARS` on native Windows and
    :data:`_CODEX_HERDR_ENV_VARS` with herdr."""
    if osflags.IS_WINDOWS:
        return _CODEX_ENV_VARS + _CODEX_WINDOWS_ENV_VARS
    if muxchoice.herdr():
        return _CODEX_ENV_VARS + _CODEX_HERDR_ENV_VARS
    return _CODEX_ENV_VARS


_RUN_FILE_PREFIX = "mcp-"
_RUN_FILE_SUFFIX = ".json"
_FALSY = ("0", "false", "no", "off")


@dataclass(frozen=True)
class McpSpec:
    """Everything one launch needs to attach the MCP server.

    ``managed`` marks a session MindFlock launched for a known ``title``: the
    MCP then acts as that session and, if it cannot confirm who it is, fails
    CLOSED to read-only rather than becoming an external client with the run of
    the flock. The Assistant (not a session) is attached with ``managed=False``
    and no title, which the MCP treats as an external client. No auth token is
    ever baked in — the MCP reads it from the environment or the settings file.
    """

    title: str
    tmux_name: str
    workdir: str = ""
    python: str = ""
    pythonpath: str = ""
    host: str = _HOST
    port: int = DEFAULT_PORT
    scope: str = DEFAULT_SCOPE
    settings_file: str = ""
    managed: bool = True
    #: ``"home"`` for Home's agent (the Assistant): its MCP serves
    #: ``home_reply`` and marks its requests so the server asks the person
    #: before a close, delete, merge or push. "" for everyone else.
    role: str = ""

    def command(self) -> str:
        """The interpreter that runs the MCP server (absolute path)."""
        return self.python or sys.executable

    def args(self) -> tuple:
        """argv after :meth:`command`."""
        return _PYTHON_ARGS

    def env(self) -> dict:
        """The env vars the MCP server process is given (all strings)."""
        env = {
            "MINDFLOCK_HOST": self.host,
            "MINDFLOCK_PORT": str(int(self.port)),
            "MINDFLOCK_MCP_SCOPE": self.scope,
        }
        if self.managed:
            env["MINDFLOCK_MCP_MANAGED"] = "1"
            if self.title:
                env["MINDFLOCK_SESSION_TITLE"] = self.title
                # The session routes that act FOR this session (the hub's
                # put/take/remove) answer only this key (backend.session_key).
                try:
                    from backend import session_key

                    env[session_key.ENV] = session_key.key_for(self.title)
                except Exception:  # noqa: BLE001 — a launch never fails over it
                    pass
        if self.role:
            env["MINDFLOCK_MCP_ROLE"] = self.role
        if self.pythonpath:
            env["PYTHONPATH"] = self.pythonpath
        if self.settings_file:
            env["MINDFLOCK_SETTINGS_FILE"] = self.settings_file
        return env


# --------------------------------------------------------------------------- #
# Settings / environment resolution
# --------------------------------------------------------------------------- #
def _general_settings():
    """``general`` read FRESH from the settings file, or None when unreadable.

    Not through ``load_settings()``: its cache is per-process, and the ticket
    pipeline child (which launches sessions through the engine too) would
    otherwise keep launching with whatever the toggle was when it booted.
    Reading the file directly also leaves the server's own cache untouched.
    """
    try:
        from backend.config import settings as _s

        try:
            raw = json.loads(_s.settings_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        general = raw.get("general") if isinstance(raw, dict) else None
        return _s.GeneralSettings.from_dict(
            general if isinstance(general, dict) else {}
        )
    except Exception:  # noqa: BLE001 — a settings read must never block a launch
        return None


def enabled() -> bool:
    """Whether new launches attach the MCP server.

    ``MINDFLOCK_AGENT_MCP=0`` (or false/no/off) is a kill switch that wins over
    settings; otherwise ``general.agent_mcp`` decides, unset meaning ON.
    """
    if os.environ.get("MINDFLOCK_AGENT_MCP", "").strip().lower() in _FALSY:
        return False
    general = _general_settings()
    if general is None:
        return True
    return getattr(general, "agent_mcp", None) is not False


def configured_scope() -> str:
    """``general.agent_mcp_scope`` when it names a known scope, else
    :data:`DEFAULT_SCOPE`."""
    general = _general_settings()
    scope = str(getattr(general, "agent_mcp_scope", "") or "").strip().lower()
    return scope if scope in SCOPES else DEFAULT_SCOPE


def _valid_port(value: str) -> Optional[int]:
    value = (value or "").strip()
    if value.isdigit() and 0 < int(value) < 65536:
        return int(value)
    return None


def server_port() -> int:
    """The port the MindFlock web server listens on.

    ``MINDFLOCK_SERVER_PORT`` (what the server hands the ticket pipeline child),
    then ``UVICORN_PORT`` (``run.py`` always exports it), then a ``--port``
    argument, then :data:`DEFAULT_PORT`. Deliberately NEVER ``PORT``: inside an
    agent session that is the session's dev-port block
    (:mod:`backend.web.core.ports`), so a pipeline started from an agent shell
    would point every MCP at the session's own dev server.
    """
    for var in ("MINDFLOCK_SERVER_PORT", "UVICORN_PORT"):
        port = _valid_port(os.environ.get(var, ""))
        if port is not None:
            return port
    argv = sys.argv
    for i, arg in enumerate(argv):
        if arg == "--port" and i + 1 < len(argv):
            port = _valid_port(argv[i + 1])
        elif arg.startswith("--port="):
            port = _valid_port(arg.split("=", 1)[1])
        else:
            continue
        if port is not None:
            return port
    return DEFAULT_PORT


def mcp_python() -> str:
    """The interpreter for the MCP server: ``MINDFLOCK_MCP_PYTHON`` when set (the
    server passes its own to the pipeline child, which may run a different
    venv), else this process's."""
    return (os.environ.get("MINDFLOCK_MCP_PYTHON") or "").strip() or sys.executable


def mcp_pythonpath() -> str:
    """The directory holding the ``backend`` package the MCP should import.

    ``MINDFLOCK_MCP_PYTHONPATH`` when set (travels with ``MINDFLOCK_MCP_PYTHON``,
    so the pipeline child pairs the server's interpreter with the server's
    package), else the parent of this process's own ``backend/``. Pinned on
    PYTHONPATH because ``-P`` drops the cwd and a source checkout run without
    an install has no other way onto ``sys.path``.
    """
    env = (os.environ.get("MINDFLOCK_MCP_PYTHONPATH") or "").strip()
    if env:
        return env
    import backend

    return os.path.dirname(os.path.dirname(os.path.abspath(backend.__file__)))


def build_spec(
    title: str,
    tmux_name: str,
    workdir: str = "",
    managed: bool = True,
    role: str = "",
) -> McpSpec:
    """The :class:`McpSpec` for one launch, resolved from this process's env and
    the settings file."""
    return McpSpec(
        title=title or "",
        tmux_name=tmux_name,
        workdir=workdir or "",
        python=mcp_python(),
        pythonpath=mcp_pythonpath(),
        host=_HOST,
        port=server_port(),
        scope=configured_scope(),
        settings_file=(os.environ.get("MINDFLOCK_SETTINGS_FILE") or "").strip(),
        managed=managed,
        role=role,
    )


# --------------------------------------------------------------------------- #
# Launch-site entry points
# --------------------------------------------------------------------------- #
def attach_args(
    provider,
    *,
    title: str,
    tmux_name: str,
    workdir: str = "",
    managed: bool = True,
    base_branch: str = "",
    role: str = "",
) -> tuple:
    """argv tokens MindFlock adds to this launch: first the tree guard's (a
    tree nobody here vouched for runs with its own configuration switched off,
    :func:`backend.providers.tree_guard.guard_args`; ``()`` for the person's
    own work), then the ones that attach the MCP.

    The MCP part is ``()`` when the feature is off, the provider has no attach
    support, there is no tmux name to key the run file on, or anything at all
    goes wrong — a launch must never fail over its MCP attachment. Every
    launch path (the engine's start, the web relaunch, a rewritten
    provisioned launcher) calls this, which is why the guard rides here. The
    tokens are raw argv elements: every launch path shell-quotes launch args
    itself.
    """
    guard, mcp = attach_parts(
        provider,
        title=title,
        tmux_name=tmux_name,
        workdir=workdir,
        managed=managed,
        base_branch=base_branch,
        role=role,
    )
    return guard + mcp


def attach_parts(
    provider,
    *,
    title: str,
    tmux_name: str,
    workdir: str = "",
    managed: bool = True,
    base_branch: str = "",
    role: str = "",
) -> Tuple[tuple, tuple]:
    """``(tree guard tokens, MCP tokens)`` — :func:`attach_args` in its two
    halves, for a caller that records whether the MCP itself is attached."""
    if not tmux_name:
        return (), ()
    from . import tree_guard

    guard = tree_guard.guard_args(
        provider,
        title=title,
        tmux_name=tmux_name,
        workdir=workdir,
        base_branch=base_branch,
    )
    return guard, _mcp_args(
        provider,
        title=title,
        tmux_name=tmux_name,
        workdir=workdir,
        managed=managed,
        role=role,
    )


def _mcp_args(
    provider, *, title: str, tmux_name: str, workdir: str, managed: bool, role: str = ""
):
    try:
        if not enabled():
            return ()
        spec = build_spec(title, tmux_name, workdir, managed=managed, role=role)
        return tuple(str(a) for a in (provider.mcp_launch_args(spec) or ()))
    except Exception:  # noqa: BLE001 — attachment is best-effort
        return ()


#: ``--mcp-config=<path>`` as a launcher bakes it in: bare, or — a path
#: with a space, ``C:\\Users\\John Smith\\…`` on Windows — inside the
#: single quotes ``shlex.quote`` put around the whole word.
_MCP_CONFIG_IN_SCRIPT = re.compile(r"'--mcp-config=([^']+)'|--mcp-config=([^'\"\s]+)")


def _script_run_files(script: str) -> list:
    """Run-file paths a launcher script names in ``--mcp-config=``, limited to
    our own run directory (nothing else is ever written to)."""
    root = os.path.abspath(run_dir())
    out = []
    for quoted, bare in _MCP_CONFIG_IN_SCRIPT.findall(script or ""):
        full = os.path.abspath(quoted or bare)
        if os.path.dirname(full) == root and full not in out:
            out.append(full)
    return out


def script_attached(script: str, want) -> bool:
    """Whether a launcher ``script`` carries every attach token in ``want``
    (each shell-quoted, the way the launcher writer bakes launch args in).
    False for an empty ``want``: nothing to attach is not attached."""
    want = tuple(want or ())
    return bool(want) and all(shlex.quote(str(a)) in (script or "") for a in want)


def launcher_attach_stale(
    provider, *, title: str, tmux_name: str, workdir: str, script: str
) -> bool:
    """Whether a provisioned launcher's baked attach args differ from what a
    launch would get NOW — so the launcher must be rewritten before it runs.

    The launcher bakes the args in when written: a reopen under a renamed title
    (Codex's ``MINDFLOCK_SESSION_TITLE`` / Claude's run-file path name the OLD
    session), a toggle turned off (the kill switch), or a changed scope all
    leave it attaching the wrong thing. Also (re)writes the current run file,
    as :func:`attach_args` does."""
    guard, mcp = attach_parts(
        provider, title=title, tmux_name=tmux_name, workdir=workdir
    )
    if not mcp:
        if "--mcp-config=" in script or ("mcp_servers.%s=" % SERVER_NAME) in script:
            return True
        return bool(guard) and not script_attached(script, guard)
    return not script_attached(script, guard + mcp)


def refresh_launcher_config(
    provider, *, title: str, tmux_name: str, workdir: str, launcher: str
) -> bool:
    """Keep a provisioned launcher's ``--mcp-config`` file valid on a relaunch.

    The provisioned launcher script bakes the attach args in when it is first
    written, and the web relaunch re-runs that script rather than rebuilding
    the command (:func:`launcher_attach_stale` decides when it must be
    rewritten first). So: rewrite the run file (current port / interpreter /
    scope). When attaching is now OFF, every run file the script names is
    overwritten with an empty server list — the kill switch must hold for a
    relaunch too, not just new launches. A named file that is MISSING (a
    launcher that could not be rewritten) gets the same empty list: Claude
    refuses to start at all on a missing ``--mcp-config`` file, which inside
    the launcher's restart loop reads as an agent dying every three seconds.

    Returns whether the relaunch WILL attach: the script carries exactly
    what a launch would get now (:func:`script_attached`) and the feature is
    on. False on any doubt — the launch-record reading of "no tools".
    """
    try:
        guard, mcp = attach_parts(
            provider, title=title, tmux_name=tmux_name, workdir=workdir
        )
        try:
            with open(launcher, encoding="utf-8", errors="replace") as fh:
                script = fh.read()
        except OSError:
            return False
        off = not enabled()
        for path in _script_run_files(script):
            if off or not os.path.exists(path):
                _write_json_0600(path, {"mcpServers": {}})
        return not off and bool(mcp) and script_attached(script, guard + mcp)
    except Exception:  # noqa: BLE001 — a relaunch must never fail over this
        return False


def supported_providers() -> list:
    """Names of registered providers that can be auto-attached (they override
    :meth:`~backend.providers.base.BaseProvider.mcp_launch_args`)."""
    from backend import providers as _providers
    from .base import BaseProvider
    from .generic import GenericProvider

    names: list = []
    for prov in _providers.all_providers():
        impl = getattr(type(prov), "mcp_launch_args", None)
        # A config-driven CLI attaches through its ``mcp_args`` templates; the
        # GenericProvider method alone (no templates) attaches nothing.
        if impl is GenericProvider.mcp_launch_args:
            if not getattr(getattr(prov, "cfg", None), "mcp_args", ()):
                continue
        elif impl is None or impl is BaseProvider.mcp_launch_args:
            continue
        if prov.name not in names:
            names.append(prov.name)
    return names


# --------------------------------------------------------------------------- #
# Which launch got the tools (the row's ``mcp_attached``)
# --------------------------------------------------------------------------- #
_LAUNCHED: dict = {}
_LAUNCHED_LOCK = threading.Lock()


def note_launch(tmux_name: str, attached: bool) -> None:
    """Record that ``tmux_name``'s agent was just (re)launched, with
    (``attached=True``) or without the attach flags. Every launch site calls
    it — the engine's first Start and Resume, the web relaunch, the
    Assistant — whatever the reason the flags were missing (feature off, a
    CLI with no attach support, a path that bypasses them)."""
    if not tmux_name:
        return
    import time

    with _LAUNCHED_LOCK:
        _LAUNCHED[tmux_name] = bool(attached)
        _LAST_LAUNCH.clear()
        _LAST_LAUNCH.update(
            {"session": tmux_name, "attached": bool(attached), "at": time.time()}
        )


#: The most recent :func:`note_launch`, whatever session it was for.
_LAST_LAUNCH: dict = {}


def last_launch() -> dict:
    """``{session, attached, at}`` of the most recent launch this process
    recorded (``session`` is the tmux name), ``{}`` before the first. Settings
    → Connections reads it: "auto-attach is on, but the last launch had no
    tools" is the row that says so."""
    with _LAUNCHED_LOCK:
        return dict(_LAST_LAUNCH)


def launch_attached(tmux_name: str) -> Optional[bool]:
    """Whether ``tmux_name``'s current agent launch got the MindFlock tools:
    True / False as recorded by :func:`note_launch`, None when no launch was
    recorded by this process (adopted from another server, or not launched
    since this one started)."""
    with _LAUNCHED_LOCK:
        return _LAUNCHED.get(tmux_name or "")


# --------------------------------------------------------------------------- #
# Run files (Claude --mcp-config)
# --------------------------------------------------------------------------- #
def run_dir() -> str:
    """Where per-session run files live: ``$MINDFLOCK_RUN_DIR``, else
    ``~/.mindflock/run``."""
    env = (os.environ.get("MINDFLOCK_RUN_DIR") or "").strip()
    if env:
        from backend.config.home_guard import guard

        return guard(env, "MCP run dir")
    from backend.config.config import GetConfigDir

    return os.path.join(GetConfigDir(), "run")


def run_file_path(tmux_name: str) -> str:
    """``<run dir>/mcp-<tmux_name>.json``. The name is re-sanitized so no tmux
    name can escape the directory — and when that sanitizing is LOSSY (any
    non-ASCII or punctuation: "修复登录" and "添加测试", "a+b" and "a_b") a
    digest of the real name is appended, so two live sessions can never share
    one file (one's launch would hand the other its identity; one's removal
    would delete the other's config)."""
    raw = tmux_name or ""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", raw) or "session"
    safe = safe.lstrip(".") or "session"
    if raw and safe != raw:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]
        safe = "%s-%s" % (safe[:64], digest)
    return os.path.join(run_dir(), _RUN_FILE_PREFIX + safe + _RUN_FILE_SUFFIX)


def run_files() -> list:
    """Every MCP run file currently on disk (sorted), for uninstall."""
    root = run_dir()
    try:
        names = os.listdir(root)
    except OSError:
        return []
    return sorted(
        os.path.join(root, n)
        for n in names
        if n.startswith(_RUN_FILE_PREFIX) and n.endswith(_RUN_FILE_SUFFIX)
    )


def claude_tool_names() -> tuple:
    """:data:`AUTO_APPROVED_TOOLS` as Claude Code permission-rule names."""
    return tuple("mcp__%s__%s" % (SERVER_NAME, t) for t in AUTO_APPROVED_TOOLS)


def claude_config(spec: McpSpec, shared: Optional[dict] = None) -> dict:
    """The ``--mcp-config`` document for one session.

    ``shared`` adds ``{name: http entry}`` for the user's servers that run once
    per machine in the shared-MCP bridge (:mod:`backend.providers.mcp_share`):
    a same-named ``--mcp-config`` entry replaces the user's own stdio entry for
    this launch. It can never displace MindFlock's own server."""
    servers = {
        name: dict(entry)
        for name, entry in (shared or {}).items()
        if name != SERVER_NAME and isinstance(entry, dict)
    }
    servers[SERVER_NAME] = {
        "type": "stdio",
        "command": spec.command(),
        "args": list(spec.args()),
        "env": spec.env(),
        "timeout": TOOL_TIMEOUT_S * 1000,
    }
    return {"mcpServers": servers}


def _write_json_0600(path: str, data: dict) -> None:
    """Write ``data`` to ``path`` atomically, owner-only (dir 0700, file 0600).

    Same-directory temp file + ``os.replace``, so a CLI starting concurrently
    never reads a truncated file. Raises on failure."""
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass  # best-effort (a dir we don't own)
    atomic_write_json(
        path, data, sort_keys=True, ensure_ascii=True, mode=0o600, prefix=".mcp."
    )


def write_claude_config(spec: McpSpec, shared: Optional[dict] = None) -> str:
    """(Re)write the session's Claude run file and return its path. Rewritten on
    every launch so a changed port, interpreter, scope or set of shared servers
    is picked up."""
    path = run_file_path(spec.tmux_name)
    _write_json_0600(path, claude_config(spec, shared))
    return path


def forget(tmux_name: str) -> bool:
    """Delete a session's run file (session deleted / closed) and its launch
    record. True when a file was removed; never raises."""
    if not tmux_name:
        return False
    with _LAUNCHED_LOCK:
        _LAUNCHED.pop(tmux_name, None)
    try:
        os.remove(run_file_path(tmux_name))
        return True
    except OSError:
        return False
    except Exception:  # noqa: BLE001 — e.g. no resolvable home directory
        return False


# --------------------------------------------------------------------------- #
# Codex inline table
# --------------------------------------------------------------------------- #
_TOML_ESCAPES = {
    '"': '\\"',
    "\\": "\\\\",
    "\b": "\\b",
    "\t": "\\t",
    "\n": "\\n",
    "\f": "\\f",
    "\r": "\\r",
}


def _toml_str(value: str) -> str:
    """``value`` as a TOML basic string.

    ``json.dumps`` almost works and is what this mirrors, but not quite: with
    ``ensure_ascii`` it escapes astral characters as UTF-16 surrogate pairs
    (``\\ud83d\\ude00``), which TOML rejects, and without it it leaves DEL raw,
    which TOML also rejects. Codex silently treats an unparseable ``-c`` value
    as a plain STRING, so a bad escape would not error — it would make the whole
    server entry fail to deserialize and Codex refuse to start.
    """
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch in _TOML_ESCAPES:
            out.append(_TOML_ESCAPES[ch])
        elif 0xD800 <= code <= 0xDFFF:
            out.append("�")  # a lone surrogate is not a Unicode scalar
        elif code < 0x20 or code == 0x7F:
            out.append("\\u%04x" % code)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _toml_array(items) -> str:
    return "[" + ",".join(_toml_str(str(i)) for i in items) + "]"


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else _toml_str(key)


def codex_server_table(spec: McpSpec) -> str:
    """The ``mcp_servers.mindflock`` value for Codex's ``-c``, as a one-line TOML
    inline table (round-trips through ``tomllib``).

    ``env`` values are strings (Codex deserializes it as a string map, so a bare
    port number would fail). The listed tools are pre-approved
    (``approval_mode = "approve"``) — the Codex twin of Claude's
    ``--allowedTools``.
    """
    env = ",".join(
        "%s=%s" % (_toml_key(k), _toml_str(v)) for k, v in sorted(spec.env().items())
    )
    tools = ",".join(
        '%s={approval_mode="approve"}' % _toml_key(t) for t in AUTO_APPROVED_TOOLS
    )
    return (
        "{command=%s,args=%s,env={%s},env_vars=%s,"
        "startup_timeout_sec=%d,tool_timeout_sec=%d,tools={%s}}"
        % (
            _toml_str(spec.command()),
            _toml_array(spec.args()),
            env,
            _toml_array(codex_env_vars()),
            STARTUP_TIMEOUT_S,
            TOOL_TIMEOUT_S,
            tools,
        )
    )


# --------------------------------------------------------------------------- #
# Peer mode (shared-folder sessions, docs/peer-link.md)
# --------------------------------------------------------------------------- #
#: The peer-mode toolset (``backend.mcp.peer_tools.PEER_TOOL_NAMES``); the
#: literal list is the spec's, used only if that module cannot be imported.
_PEER_TOOLS_FALLBACK = (
    "whoami",
    "peer_send",
    "peer_inbox",
    "peer_get_diff",
    "peer_read_file",
    "peer_list_files",
    "checkpoint",
    "peer_contract",
    "peer_joint",
    "peer_check",
)

#: The run-dir file name of a share's Claude MCP config.
PEER_MCP_FILE = "mcp.json"


def peer_tool_names() -> tuple:
    """The peer-mode MCP tool names (bare)."""
    try:
        from backend.mcp.peer_tools import PEER_TOOL_NAMES

        names = tuple(str(n) for n in PEER_TOOL_NAMES)
        if names:
            return names
    except Exception:  # noqa: BLE001 — fall back to the spec's list
        pass
    return _PEER_TOOLS_FALLBACK


def peer_claude_tool_names() -> tuple:
    return tuple("mcp__%s__%s" % (SERVER_NAME, t) for t in peer_tool_names())


def peer_env(share_id: str, token: str) -> dict:
    """The ONLY env a sandboxed peer-mode MCP server gets: its mode, its share's
    agent socket and token, and where ``backend`` lives. Deliberately no host,
    port, auth token, session title or settings file — the sandboxed agent must
    not be able to find (let alone drive) the MindFlock HTTP API."""
    from backend.peer import paths as _peer_paths

    run = _peer_paths.share_paths(share_id)["run"]
    if not token:
        raise ValueError("no agent-socket token")
    return {
        "MINDFLOCK_MCP_MODE": "peer",
        "MINDFLOCK_PEER_SOCKET": os.path.join(run, "agent.sock"),
        "MINDFLOCK_PEER_TOKEN": token,
        "PYTHONPATH": mcp_pythonpath(),
    }


def peer_claude_config(share_id: str, token: str) -> dict:
    return {
        "mcpServers": {
            SERVER_NAME: {
                "type": "stdio",
                "command": mcp_python(),
                "args": list(_PYTHON_ARGS),
                "env": peer_env(share_id, token),
                "timeout": TOOL_TIMEOUT_S * 1000,
            }
        }
    }


def write_peer_claude_config(share_id: str, token: str) -> str:
    """(Re)write ``<share>/run/mcp.json`` (0600) and return its path. The run
    dir is read-only inside the sandbox, so the agent cannot rewrite it."""
    from backend.peer import paths as _peer_paths

    run = _peer_paths.ensure_dir(_peer_paths.share_paths(share_id)["run"])
    path = os.path.join(run, PEER_MCP_FILE)
    _write_json_0600(path, peer_claude_config(share_id, token))
    return path


def peer_codex_server_table(share_id: str, token: str) -> str:
    """The Codex ``mcp_servers.mindflock`` inline table for peer mode: the peer
    env only, NO ``env_vars`` forwarding (nothing of the host env reaches it),
    every peer tool pre-approved — the sandbox is the boundary."""
    env = ",".join(
        "%s=%s" % (_toml_key(k), _toml_str(v))
        for k, v in sorted(peer_env(share_id, token).items())
    )
    tools = ",".join(
        '%s={approval_mode="approve"}' % _toml_key(t) for t in peer_tool_names()
    )
    return (
        "{command=%s,args=%s,env={%s},"
        "startup_timeout_sec=%d,tool_timeout_sec=%d,tools={%s}}"
        % (
            _toml_str(mcp_python()),
            _toml_array(_PYTHON_ARGS),
            env,
            STARTUP_TIMEOUT_S,
            TOOL_TIMEOUT_S,
            tools,
        )
    )


@dataclass(frozen=True)
class PeerMcpSpec:
    """Everything a provider needs to attach the PEER-mode MCP to a shared
    session (:meth:`~backend.providers.base.BaseProvider.peer_mcp_args`):
    the command, its args, the only env it may get, the tool names, and a
    place to write a config file the sandboxed agent can read but not change.
    """

    share_id: str
    token: str

    @property
    def command(self) -> str:
        return mcp_python()

    @property
    def args(self) -> tuple:
        return tuple(_PYTHON_ARGS)

    @property
    def env(self) -> dict:
        return peer_env(self.share_id, self.token)

    @property
    def tool_names(self) -> tuple:
        return peer_tool_names()

    @property
    def server_name(self) -> str:
        return SERVER_NAME

    def write_run_file(self, name: str, data) -> str:
        """(Re)write ``<share>/run/<name>`` (0600; a dict is written as JSON)
        and return its path. The run dir is mounted read-only inside the
        sandbox, so the agent cannot rewrite it."""
        from backend.peer import paths as _peer_paths

        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}", name or ""):
            raise ValueError("bad run file name")
        run = _peer_paths.ensure_dir(_peer_paths.share_paths(self.share_id)["run"])
        path = os.path.join(run, name)
        if isinstance(data, dict):
            _write_json_0600(path, data)
        else:
            body = data if isinstance(data, bytes) else str(data).encode()
            fd = os.open(
                path,
                os.O_WRONLY
                | os.O_CREAT
                | os.O_TRUNC
                | osflags.O_NOFOLLOW
                | osflags.O_BINARY,
                0o600,
            )
            with os.fdopen(fd, "wb") as fh:
                fh.write(body)
        return path

    def write_home_file(self, rel: str, data) -> str:
        """Write ``rel`` under the share's sandbox HOME (0600) — for a CLI
        that reads its MCP config only from its own home (agy). Home is
        writable inside the sandbox, so this suits only CLIs that offer nothing
        better: the agent rewriting it can only point at things inside the
        sandbox. ``safe_write`` follows no symlink the agent planted."""
        from backend.peer import paths as _peer_paths
        from backend.peer import sandbox as _sandbox

        home = _peer_paths.ensure_dir(_peer_paths.share_paths(self.share_id)["home"])
        if isinstance(data, dict):
            body = json.dumps(data, indent=2).encode()
        else:
            body = data if isinstance(data, bytes) else str(data).encode()
        return _sandbox.safe_write(home, rel, body, 0o600)


def peer_attach_args(provider, *, share_id: str, token: str) -> tuple:
    """argv tokens attaching the PEER-mode MCP to a shared-folder session,
    asked of the provider (:meth:`peer_mcp_args`).

    Unlike :func:`attach_args` this is NOT best-effort: it raises on anything
    it cannot do (the caller refuses the launch). It ignores the
    ``general.agent_mcp`` toggle — the peer tools are how the shared session
    works at all."""
    return tuple(
        str(a) for a in provider.peer_mcp_args(PeerMcpSpec(share_id, token)) or ()
    )


def peer_attach_env(provider, *, share_id: str, token: str) -> dict:
    """Env the launch needs for :func:`peer_attach_args` (CLIs that take their
    MCP config from an env var), asked of the provider."""
    env = provider.peer_mcp_env(PeerMcpSpec(share_id, token)) or {}
    return {str(k): str(v) for k, v in env.items()}
