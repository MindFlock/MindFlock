"""One-click provider login.

A throwaway tmux session that runs a coding-CLI's *own* login flow (``codex
login``, ``opencode auth login``, or just the CLI itself for the ones that
prompt on first launch) so the user can authenticate the provider straight from
the browser — the same PTY<->websocket bridge every other MindFlock terminal
uses (:func:`backend.web.core.terminal.pump_pty`).

Deliberately minimal: the session runs in the user's HOME (login is never
repo-specific) and holds the pane open after the command returns so the result
stays on screen. It is not tracked as an instance — it's a disposable helper that Setup, the
doctor's agent-auth row and Settings open and close. It does carry the launch
record agents carry (which account its CLI runs as), and an open sign-in of a
pooled CLI counts as a holder of that account for the shared-history merge
(:func:`live_logins`, ``profile_home._busy_reason``).

A host without tmux runs the login under a plain PTY instead
(:mod:`backend.web.core.pty_run`), so signing in never waits on installing tmux
first.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple

from backend import log, providers
from backend.session import mux
from backend.session.tmux.tmux import exact_pane_target
from backend.web.core import proc as _proc

# tmux session name prefix — kept distinct from instance/shell/assistant names.
_LOGIN_PREFIX = "mindflock_login_"
_DN = subprocess.DEVNULL

#: ``{session: profile id}`` of the sign-ins started here under a plain PTY
#: (no tmux, so no session option to hold the launch record).
_PTY_LOGINS: Dict[str, str] = {}


def login_session_name(name: str, profile_id: str = "") -> str:
    """Deterministic tmux session name for provider ``name``'s login pane
    (suffixed per auth profile, so logging into a work account never reuses
    the personal login's pane)."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", (name or "").strip().lower())
    session = _LOGIN_PREFIX + (safe or "cli")
    if profile_id:
        session += "_" + re.sub(r"[^A-Za-z0-9_.-]", "_", profile_id.strip().lower())
    return session


def _have_tmux() -> bool:
    return mux.available()


def _login_command_for(name: str) -> Optional[str]:
    """The provider's login command, or None when ``name`` isn't a real
    provider (the catch-all ``generic`` fallback doesn't count — it's not a
    selectable CLI, so there's nothing to log into)."""
    p = providers.get(name)
    if p is None or p.name == "generic":
        return None
    try:
        return p.login_command()
    except Exception:  # noqa: BLE001 — a provider quirk must not 500 the route
        return None


def ensure_login_session(
    name: str, profile_id: str = "", then_shell: bool = True
) -> Tuple[str, Optional[str]]:
    """Ensure a tmux session running ``name``'s login command exists in HOME.

    Returns ``(session_name, error_or_None)``. An unknown provider (or one with
    no login command) is an error, not a spawned empty shell. Idempotent: an
    already-running login session is reused.

    With ``profile_id``, the login runs under that auth profile's isolation env
    (e.g. ``CLAUDE_CONFIG_DIR`` pointed at the profile's account dir, created
    here if needed) so the credential lands in the profile's own store instead
    of the ambient login's.

    ``then_shell=False``: the window ends with the command instead of
    dropping into a shell (a sign-in driven from another computer,
    :mod:`backend.web.core.remote_login`, must never leave one open).
    """
    session = login_session_name(name, profile_id)
    cmd, err = login_command_line(name, profile_id)
    if err is not None:
        return session, err
    if then_shell:
        err = ensure_command_session(session, cmd)
    else:
        err = ensure_command_session(session, cmd, then_shell=False)
    if err is None:
        _note_login(session, profile_id)
    return session, err


def login_command_line(name: str, profile_id: str = "") -> Tuple[str, Optional[str]]:
    """The shell line that runs ``name``'s login command, for ``profile_id``'s
    account when given (its isolation env exported first, its folder made),
    built here from the provider and the stored account — never from what a
    client sent. ``(line, None)``, or ``("", error)``."""
    cmd = _login_command_for(name)
    if not cmd:
        return "", "no login flow for provider '%s'" % name
    if profile_id:
        try:
            from backend.providers import auth_profiles

            profile = auth_profiles.get_profile(profile_id)
            if profile is None:
                return "", "unknown account '%s'" % profile_id
            env = auth_profiles.login_env(profile)
            if not env:
                return "", (
                    "account '%s' has nothing to log into — only 'account'-kind "
                    "profiles carry their own CLI login" % profile_id
                )
            staged = ""
            if profile.kind == "account":
                os.makedirs(
                    auth_profiles.account_dir(profile), mode=0o700, exist_ok=True
                )
                from backend.providers import profile_home

                # The account's surroundings (skills, settings, …) are in place
                # before its first run; the login itself stays the CLI's.
                profile_home.ensure(profile)
                # A CLI whose login wipes the current one first (codex) signs in
                # in a staging dir and is swapped in only on success.
                staged = profile_home.staged_login_command(profile, cmd)
            if staged:
                cmd = staged
            else:
                import shlex

                exports = "; ".join(
                    "export %s=%s" % (k, shlex.quote(v)) for k, v in sorted(env.items())
                )
                # Exported (not a K=V prefix) so the shell the pane drops into
                # after login keeps the profile env — running the CLI right
                # there to verify the login talks to the same account that just
                # logged in.
                cmd = "%s; %s" % (exports, cmd)
        except Exception as err:  # noqa: BLE001 — a profile quirk must not 500
            return "", str(err)
    return cmd, None


def _note_login(session: str, profile_id: str) -> None:
    """Note on the sign-in's session which account its CLI runs as (the
    launch record agents carry, ``auth_profiles.LAUNCH_RECORD_OPTION``:
    ``id:<profile>``, ``id:`` for the CLI's own login), so the shared-history
    merge counts an open sign-in as a holder of that account
    (``profile_home._busy_reason``). Best effort: a sign-in without the
    record counts as using every account."""
    from backend.providers import auth_profiles as ap

    opt, val = ap.launch_record({ap.PROFILE_ID_ENV: profile_id})
    if not _have_tmux():
        _PTY_LOGINS[session] = profile_id
        return
    try:
        mux.run(
            ["tmux", "set-option", "-t", exact_pane_target(session), opt, val],
            stdout=_DN,
            stderr=_DN,
            timeout=10,
        )
    except Exception:  # noqa: BLE001 — no record: counted as every account
        pass


def _login_titles() -> Dict[str, str]:
    """``{session name: title}`` of the sign-ins that write under a CLI home
    an account pool shares (``profile_home.SPECS``): each CLI account's, and
    each such CLI's own login's."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    out: Dict[str, str] = {}
    for prov in ph.SPECS:
        word = ph._AGENT_WORD.get(prov, prov)
        out[login_session_name(prov)] = "the %s sign-in" % word
    for p in ap.load_profiles():
        if p.kind == "account" and ph.spec_for(p.resolved_provider()) is not None:
            out[login_session_name(p.resolved_provider(), p.id)] = (
                "the sign-in for %s" % p.display_label()
            )
    return out


def _runs_a_program(fg: str, pid) -> bool:
    """Whether a sign-in window still runs something besides its shell: the
    sign-in CLI (or the CLI the person started again after it to check the
    login). ``fg`` is tmux's ``pane_current_command`` (``""`` for a plain
    PTY), ``pid`` the pane's (or the run's) process. The pane ends in a
    shell after the login returns (:func:`ensure_command_session`): with only
    shells left in it, it writes nothing under the account. The same probe
    the session state uses (``agent_state._pane_has_agent_process``). Unsure
    (no pid, no answer) counts as running."""
    from backend.web.core import agent_state

    exe = os.path.basename((fg or "").strip()).lower()
    if exe and exe not in agent_state._BARE_SHELLS:
        return True
    if not pid:
        return True
    try:
        return agent_state._pane_has_agent_process(pid)
    except Exception:  # noqa: BLE001
        return True


def live_logins() -> List[dict]:
    """The sign-in windows of pooled CLIs that still run their CLI, as agents
    for the history merge's busy check: ``{"title", "tmux"}`` for a tmux
    session (its record says which account it runs as), ``{"title", "tmux":
    "", "ran_as"}`` for a plain-PTY one. One ``tmux list-sessions`` (plus
    one process-table read when a sign-in pane sits on its shell). A window
    left on its shell after the login holds nothing: it stays open, with the
    result on screen, until it is closed. When tmux does not answer an entry
    with no tmux name stands for "unknown": it holds every account."""
    from backend.web.core import pty_run

    titles = _login_titles()
    out: List[dict] = []
    for name, pid in list(_PTY_LOGINS.items()):
        run = pty_run.get(name)
        if run is not None and run.alive():
            proc = getattr(run, "proc", None)
            if not _runs_a_program("", getattr(proc, "pid", None)):
                continue
            out.append(
                {
                    "title": titles.get(name, "a sign-in window"),
                    "tmux": "",
                    "ran_as": pid,
                }
            )
        else:
            _PTY_LOGINS.pop(name, None)
    if not _have_tmux():
        return out
    unknown = {"title": "a sign-in window", "tmux": ""}
    try:
        cp = mux.run(
            [
                "tmux",
                "list-sessions",
                "-F",
                "#{session_name}\t#{pane_current_command}\t#{pane_pid}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except Exception:  # noqa: BLE001 — cannot tell: holds every account
        return out + [unknown]
    text = cp.stdout or b""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    if cp.returncode != 0:
        err = cp.stderr or b""
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        err = str(err).lower()
        if any(w in err for w in ("no server running", "error connecting")):
            return out  # no tmux server: no sign-in window either
        return out + [unknown]
    for line in str(text).splitlines():
        name, _, rest = line.strip().partition("\t")
        if name not in titles:
            continue
        fg, _, pane_pid = rest.partition("\t")
        if _runs_a_program(fg, pane_pid.strip()):
            out.append({"title": titles[name], "tmux": name})
    return out


def ensure_command_session(
    session: str, cmd: str, then_shell: bool = True
) -> Optional[str]:
    """Run ``cmd`` (built server-side, never from a client) in a login-style
    terminal named ``session`` in HOME — tmux, or a plain PTY without it —
    reusing one already running. The agent sign-in above and Setup's GitHub
    sign-in (``gh auth login --web``) both open one. Returns an error or
    ``None``. ``then_shell=False``: no shell after the command — the window
    (and its tmux session) ends when the command does."""
    home = os.path.expanduser("~")
    if not _have_tmux():
        return _ensure_direct(session, cmd, home)
    try:
        if (
            mux.run(
                ["tmux", "has-session", "-t=" + session],
                stdout=_DN,
                stderr=_DN,
                timeout=10,
            ).returncode
            == 0
        ):
            # Never hand a window with a shell in it to a caller who may not
            # have one.
            return None if then_shell else "a sign-in is already open there"
    except subprocess.TimeoutExpired:
        return "tmux timed out after 10s"
    # Keep the pane alive after login returns so the user sees success/failure
    # instead of the session vanishing the instant the command exits.
    wrapped = (
        "%s; echo; echo '[mindflock] login command finished — "
        "you can close this terminal'; exec ${SHELL:-/bin/sh}" % cmd
    )
    if not then_shell:
        wrapped = cmd
    try:
        created = mux.run(
            [
                "tmux",
                "new-session",
                "-d",
                "-s",
                session,
                "-c",
                home,
                _proc.shell(),
                "-c",
                wrapped,
            ],
            stdout=_DN,
            stderr=subprocess.PIPE,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return "tmux new-session timed out after 10s"
    if created.returncode != 0:
        # Race: two clients opened the login terminal at once; the loser gets
        # "duplicate session". If it exists now, that's success.
        try:
            if (
                mux.run(
                    ["tmux", "has-session", "-t=" + session],
                    stdout=_DN,
                    stderr=_DN,
                    timeout=10,
                ).returncode
                == 0
            ):
                return None if then_shell else "a sign-in is already open there"
        except subprocess.TimeoutExpired:
            pass
        return created.stderr.decode("utf-8", "replace").strip() or "tmux failed"
    for opt, val in (
        ("mouse", "on"),
        ("history-limit", "10000"),
        ("window-size", "latest"),
        # No status line: the window around the terminal already says what
        # it is, and tmux's bar (host name, clock) read as part of the login.
        ("status", "off"),
    ):
        try:
            mux.run(
                ["tmux", "set-option", "-t", exact_pane_target(session), opt, val],
                stdout=_DN,
                stderr=_DN,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            pass  # cosmetic; never block on a wedged tmux
    if not then_shell and not _lock_window(session):
        kill_session(session)
        return "the sign-in window could not be closed off"
    return None


#: A key table no tmux has: every key then goes to the command, none to tmux.
_NO_KEYS = "mindflock-no-keys"


def _lock_window(session: str) -> bool:
    """Take tmux's own keys and mouse menus away from ``session``: its prefix
    (Ctrl+B, then ``c`` or ``:``), its right-click menu and any key the
    person's tmux.conf binds would each open a shell beside a sign-in that
    must run one command only. False when any of it did not take."""
    for opt, val in (
        ("prefix", "None"),
        ("prefix2", "None"),
        ("key-table", _NO_KEYS),
        ("mouse", "off"),
    ):
        try:
            done = mux.run(
                ["tmux", "set-option", "-t", exact_pane_target(session), opt, val],
                stdout=_DN,
                stderr=_DN,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            return False
        if done.returncode != 0:
            return False
    return True


def _ensure_direct(session: str, cmd: str, home: str) -> Optional[str]:
    """The no-tmux login: ``cmd`` under a plain PTY (reused while it runs).
    No shell after it — nothing would close one — the transcript stays on
    screen until the window closes. Returns an error or ``None``."""
    from backend.web.core import pty_run

    run = pty_run.get(session)
    if run is not None and run.alive():
        return None
    wrapped = (
        "%s; echo; echo '[mindflock] login command finished — "
        "you can close this terminal'" % cmd
    )
    try:
        pty_run.start(session, [_proc.shell(), "-c", wrapped], home)
    except Exception as err:  # noqa: BLE001 — surfaced in the terminal
        return "could not start the login terminal: %s" % err
    return None


def kill_login_session(name: str, profile_id: str = "") -> None:
    """Tear down provider ``name``'s login session (best-effort)."""
    kill_session(login_session_name(name, profile_id))


def login_session_live(name: str, profile_id: str = "") -> bool:
    """Whether provider ``name``'s login terminal (for ``profile_id``) is
    open: a tmux session, or a plain PTY that still runs. Never raises."""
    session = login_session_name(name, profile_id)
    try:
        from backend.web.core import pty_run

        run = pty_run.get(session)
        if run is not None and run.alive():
            return True
    except Exception:  # noqa: BLE001
        pass
    if not _have_tmux():
        return False
    try:
        return (
            mux.run(
                ["tmux", "has-session", "-t=" + session],
                stdout=_DN,
                stderr=_DN,
                timeout=5,
            ).returncode
            == 0
        )
    except Exception:  # noqa: BLE001
        return False


#: A web link in a terminal line.
_LINK_RE = re.compile(r"https://[^\s\"'<>\x1b\x07]+")
#: Terminal escapes (OSC sequences such as hyperlinks, then CSI and the rest).
_ANSI_RE = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]"
)


def login_link(name: str, profile_id: str = "") -> str:
    """The last sign-in link the login terminal printed, joined across the
    lines the terminal wrapped it onto (``capture-pane -J``), or ``""``. For
    "Copy sign-in link": open it in a private window to sign in another
    account. Read from the screen only, never logged."""
    session = login_session_name(name, profile_id)
    text = ""
    try:
        from backend.web.core import pty_run

        run = pty_run.get(session)
        if run is not None:
            # A plain PTY keeps what the CLI wrote, escapes and all: the CLI
            # printed the link on one line (only a screen wraps it).
            raw = bytes(getattr(run, "_backlog", b"") or b"")
            text = _ANSI_RE.sub("", raw.decode("utf-8", "replace"))
    except Exception:  # noqa: BLE001
        text = ""
    if not text and _have_tmux():
        try:
            cp = mux.run(
                ["tmux", "capture-pane", "-p", "-J", "-S", "-200", "-t"]
                + [exact_pane_target(session)],
                stdout=subprocess.PIPE,
                stderr=_DN,
                timeout=5,
            )
            if cp.returncode == 0:
                out = cp.stdout or b""
                text = out.decode("utf-8", "replace") if isinstance(out, bytes) else out
        except Exception:  # noqa: BLE001
            text = ""
    links = _LINK_RE.findall(text or "")
    return links[-1] if links else ""


def kill_session(session: str) -> None:
    """Tear down a terminal :func:`ensure_command_session` made (best-effort).

    Never raises: the sign-in window calls this as it closes, and whatever a
    teardown trips over is not the person's problem. A friend's Windows
    install answered 500 here five times in a row, with nothing in the log:
    a failed engine update had deleted the tool venv's ``Lib`` under the
    running server, so the lazy ``pty_run`` import below raised ImportError.
    That import is inside the guarded step for that reason. A failure is
    logged instead."""

    def _pty_kill() -> None:
        from backend.web.core import pty_run

        pty_run.kill(session)

    for what, step in (
        ("pty", _pty_kill),
        ("kill-session", lambda: _kill_mux_session(session)),
    ):
        try:
            step()
        except Exception as err:  # noqa: BLE001 — best-effort, see above
            try:
                if log.WarningLog is not None:
                    log.WarningLog.Printf(
                        "closing terminal %s (%s) failed: %s: %s",
                        session,
                        what,
                        type(err).__name__,
                        err,
                    )
            except Exception:  # noqa: BLE001
                pass


def _kill_mux_session(session: str) -> None:
    if not _have_tmux():
        return
    try:
        mux.run(
            ["tmux", "kill-session", "-t=" + session],
            stdout=_DN,
            stderr=_DN,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        pass
