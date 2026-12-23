"""Shared terminal plumbing: the ONE PTY<->websocket pump.

Every websocket terminal — the per-instance agent/shell terminals, and addon
panes like the MindFlock log tail and the Assistant chat — bridges a spawned
``ptyprocess.PtyProcess`` (:func:`backend.session.mux.spawn_pty`) to a
websocket the same way. This module owns that single implementation so
nobody re-implements the ~70-line bridge (and its resize / read-only /
teardown semantics) again.

Note: the websocket *route* layer still owns connection validation and the
close-code protocol (4404 instance-gone / 4409 workspace-gone / 4500 spawn
failure) — the pump only runs once a socket is accepted and a PTY is spawned.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

from fastapi import WebSocket, WebSocketDisconnect

from backend.session import mux

# --------------------------------------------------------------------------- #
# Terminal scroll speed (UI setting)
#
# The web terminals run tmux with ``mouse on``, so the mouse wheel scrolls
# through tmux's copy-mode. The number of lines per wheel notch is the
# copy-mode WheelUp/DownPane binding's ``-N`` count — that's what this setting
# tunes (server-wide, since tmux key bindings are global). Persisted to a small
# file so it survives restarts; applied when sessions are created and live when
# the setting changes.
# --------------------------------------------------------------------------- #
_MINDFLOCK_HOME = Path(
    os.environ.get("MINDFLOCK_ASSISTANT_DIR", str(Path.home() / ".mindflock-assistant"))
)
SCROLL_SPEED_PATH = Path(
    os.environ.get("MINDFLOCK_SCROLL_SPEED_FILE", str(_MINDFLOCK_HOME / "scroll-speed"))
)
_SCROLL_SPEED_DEFAULT = 1
_SCROLL_SPEED_MIN = 1 / 3
_SCROLL_SPEED_MAX = 3


def _clamp_scroll_speed(n):
    """Clamp to [MIN, MAX] and snap to thirds of a line (0.33 … 3). tmux ``-N``
    counts are whole lines, so the browser enforces the fractional part by
    scaling (eating or adding) wheel ticks — see attachWheelScroll in app.js."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return _SCROLL_SPEED_DEFAULT
    if n != n:  # NaN
        return _SCROLL_SPEED_DEFAULT
    n = max(_SCROLL_SPEED_MIN, min(_SCROLL_SPEED_MAX, n))
    thirds = round(n * 3)
    return thirds // 3 if thirds % 3 == 0 else round(thirds / 3, 4)


def _settings_scroll_speed():
    """``ui.scroll_speed`` from the settings store (the value settings sync
    carries between devices), or ``None`` when unset or unreadable. A lazy
    import: this module is imported by the server before the store is."""
    try:
        from backend.config import settings as _settings

        raw = _settings.load_settings().ui.scroll_speed
    except Exception:  # noqa: BLE001 — no store (tests, a broken file): fall back
        return None
    return None if raw is None else _clamp_scroll_speed(raw)


def load_scroll_speed():
    """Persisted wheel scroll speed (lines per notch, fractional below 1);
    default 1 if unset. The settings value wins — it is what sync carries and
    what the Settings screen writes; the ``scroll-speed`` file is the older
    store and the fallback (it used to be the only one, so a restart reset
    the speed to 1 whenever the file was missing while the setting was not)."""
    speed = _settings_scroll_speed()
    if speed is not None:
        return speed
    try:
        raw = SCROLL_SPEED_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return _SCROLL_SPEED_DEFAULT
    return _clamp_scroll_speed(raw)


def save_scroll_speed(n):
    """Persist the scroll speed (clamped); return the value written."""
    speed = _clamp_scroll_speed(n)
    try:
        SCROLL_SPEED_PATH.parent.mkdir(parents=True, exist_ok=True)
        SCROLL_SPEED_PATH.write_text(str(speed), encoding="utf-8")
    except OSError:
        pass
    return speed


def _tmux_server_running() -> bool:
    """True if a tmux server is up (``tmux list-sessions`` exits 0). False on a
    non-zero exit or if the probe times out — callers treat that as "no server
    yet" and re-apply their tuning when the next session starts."""
    try:
        return (
            mux.run(
                ["tmux", "list-sessions"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        )
    except subprocess.TimeoutExpired:
        return False


def scroll_lines_per_tick(speed=None) -> int:
    """Lines tmux scrolls for ONE wheel tick at desktop ``speed``: the whole-
    line part apply_scroll_speed binds (never below one — the sub-line part is
    the desktop browser eating ticks, which a phone's ticks never go through).
    The phone's touch scrollback divides this back out (mobile.js
    touchScrollTicks) so its own speed doesn't move with the desktop's."""
    speed = load_scroll_speed() if speed is None else _clamp_scroll_speed(speed)
    return max(1, int(round(speed)))


def apply_scroll_speed(speed: Optional[int] = None) -> None:
    """Tune the tmux mouse-wheel scroll amount to ``speed`` per notch, server-wide.

    Two cases, because a wheel notch is handled differently depending on whether
    the pane's app has grabbed the mouse:

    * **Shell / copy-mode panes** (no app mouse mode): the wheel enters tmux
      copy-mode, so we bind copy-mode WheelUp/DownPane to scroll ``speed`` lines.
    * **Agent panes** running a full-screen app that enables its own mouse mode
      (e.g. Claude Code): tmux forwards the wheel to the app instead of entering
      copy-mode, so the copy-mode binding never fires there. We rebind the *root*
      wheel keys to forward the event ``speed`` times per notch when the app has
      the mouse, so the app scrolls proportionally (falling back to the normal
      copy-mode entry otherwise). ``speed == 1`` reproduces tmux's default.

    No-op if no tmux server is running yet — re-applied when the next session
    starts (server calls this on startup and per session creation).
    """
    speed = load_scroll_speed() if speed is None else _clamp_scroll_speed(speed)
    if not _tmux_server_running():
        return
    # Sub-line speeds (< 1) are enforced browser-side by eating wheel events;
    # tmux can only scroll whole lines, so it runs at the one-line floor here.
    lines = scroll_lines_per_tick(speed)
    for table in ("copy-mode", "copy-mode-vi"):
        for key, direction in (
            ("WheelUpPane", "scroll-up"),
            ("WheelDownPane", "scroll-down"),
        ):
            try:
                mux.run(
                    [
                        "tmux",
                        "bind-key",
                        "-T",
                        table,
                        key,
                        "send-keys",
                        "-X",
                        "-N",
                        str(lines),
                        direction,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
            except subprocess.TimeoutExpired:
                pass  # best-effort tuning; a wedged tmux must not block startup
    # Root wheel bindings: when the pane's app grabs the mouse, forward the wheel
    # `lines` times; otherwise keep tmux's default (enter copy-mode on scroll-up).
    forward = " ; ".join(["send-keys -M"] * lines)
    grabbed = "#{||:#{pane_in_mode},#{mouse_any_flag}}"
    for key, otherwise in (
        ("WheelUpPane", "copy-mode -e"),
        ("WheelDownPane", "send-keys -M"),
    ):
        try:
            mux.run(
                [
                    "tmux",
                    "bind-key",
                    "-T",
                    "root",
                    key,
                    "if-shell",
                    "-F",
                    grabbed,
                    forward,
                    otherwise,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            pass  # best-effort tuning; a wedged tmux must not block startup


# --------------------------------------------------------------------------- #
# Exit markers: a launched agent session is wrapped so it records its exit code
# when it ends; if the tmux session is gone and the marker says it quit normally
# we don't relaunch it (we restart fresh instead of --continue resume). Shared by
# the per-instance agent sessions and addon-owned sessions (e.g. the Assistant).
# --------------------------------------------------------------------------- #
_EXIT_MARKER_DIR = Path(
    os.environ.get(
        "MINDFLOCK_EXIT_MARKER_DIR",
        str(Path.home() / ".mindflock-assistant" / ".exit-markers"),
    )
)


def _exit_marker_path(session_name: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", session_name)
    return _EXIT_MARKER_DIR / (safe + ".code")


def _read_exit_marker(session_name: str):
    """Recorded exit code of a finished session as an int, or None if there's no
    marker (killed outright / crashed / never wrote one)."""
    try:
        raw = _exit_marker_path(session_name).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    try:
        return int(raw)
    except (ValueError, TypeError):
        return None


def _clear_exit_marker(session_name: str) -> None:
    for path in (_exit_marker_path(session_name), _exit_screen_path(session_name)):
        try:
            path.unlink()
        except OSError:
            pass


def _exit_screen_path(session_name: str) -> Path:
    """Where the launch wrapper saves the screen an agent left when it exited
    non-zero (beside its exit marker): what it printed as it died, for
    :mod:`backend.web.core.start_guard` to read once its tmux is gone."""
    marker = _exit_marker_path(session_name)
    return marker.with_name(marker.stem + ".screen")


def _read_exit_screen(session_name: str, max_bytes: int = 64 * 1024):
    """The saved exit screen of ``session_name``'s last launch, or None."""
    try:
        with open(_exit_screen_path(session_name), "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return None


def _is_natural_exit(code) -> bool:
    """True when the agent ended the way the user asked: a clean quit (0) or an
    interrupt (130 = SIGINT/Ctrl+C). Anything else (137 SIGKILL, 143 SIGTERM,
    nonzero crash) or a missing marker counts as unnatural -> safe to resume.

    Note: providers own the authoritative exit-code policy
    (``CodingProvider.is_natural_exit``); this is the shared default (0/130).
    """
    return code in (0, 130)


def _start_check_path(session_name: str) -> Path:
    """Where the launch wrapper writes the launch's start-check script
    (:mod:`backend.providers.start_check`), beside its exit marker."""
    from backend.providers import start_check

    marker = _exit_marker_path(session_name)
    return marker.with_name(marker.stem + start_check.SUFFIX)


def _start_check_export(session_name: str, program: str) -> str:
    """``export MINDFLOCK_START_CHECK=<script>; `` to put in front of the
    launch command of ``program``, when its CLI declares start failures (its
    resume chain asks the script before starting fresh), else ``""``. An
    ``export`` and not a ``K=V cmd`` prefix: the command is a ``||`` chain.
    Never raises."""
    if not program:
        return ""
    try:
        from backend.providers import launch_script, start_check

        path = start_check.write(_start_check_path(session_name), program)
        if not path:
            return ""
        return "export %s=%s; " % (
            start_check.ENV,
            shlex.quote(launch_script.shell_path(path)),
        )
    except Exception:  # noqa: BLE001 — bookkeeping never blocks a launch
        return ""


def _wrap_launch_cmd(cmd: str, session_name: str) -> str:
    """Wrap a shell launch command so the session records its exit code when the
    agent ends. Clears any stale marker first, so an old 'natural' marker can't
    make a later kill look natural. ``cmd`` is already a shell string (program
    name, launcher path, or launch command); tmux runs the result via ``sh -c``.

    The wrapper shell also raises its own ``oom_score_adj`` first
    (:data:`backend.providers.launch_script.OOM_SCORE_ADJ`), so the agent and
    everything it runs are the OOM killer's pick before the server. A CLI that
    dies to it records 137, which the server's auto-revive keys on.

    The command itself runs inside the agent guards of
    :mod:`backend.providers.agent_limits` — its own memory-limited systemd
    user scope and the ``gitnexus analyze`` gate on ``PATH`` — wherever they
    apply; elsewhere it is ``cmd`` unchanged.

    On a non-zero exit the wrapper then saves the pane's last screen beside
    the marker (:func:`_exit_screen_path`): with the tmux session gone, that
    is the only record of what the CLI printed as it died (a start failure,
    core.start_guard). Only inside tmux (``$TMUX_PANE``), addressed to this
    pane of this server — never a bare ``tmux`` that would pick the focused
    window. Every launch is noted (``start_guard.note_launch``) and its old
    screen dropped first; under WSL the Windows drives are checked first and
    one that has gone bad is remounted (``start_guard.before_launch``).

    Native Windows: the shell is Git Bash (docs/windows.md), so the marker is
    spelled ``C:/…`` and a launcher script named by its native path (the
    relaunch of a provisioned session passes ``C:\\…\\.mindflock_launch.sh``,
    which bash would unescape into a name that does not exist) is quoted
    and spelled the same way (:func:`_shell_launcher`).

    A caller that knows the session's program puts
    :func:`_start_check_export` in front of ``cmd`` first: the script a
    resume chain asks before it starts a fresh session."""
    from backend.providers import agent_limits, launch_script

    marker = _exit_marker_path(session_name)
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    if mux.IS_WINDOWS:
        cmd = _shell_launcher(cmd)
    screen = _exit_screen_path(session_name)
    try:
        screen.unlink()
    except OSError:
        pass
    try:
        from backend.web.core import start_guard

        # WSL: a Windows drive mount that has gone bad is remounted before
        # the agent reads it (backend.wsl_drvfs); a no-op elsewhere.
        start_guard.before_launch()
        start_guard.note_launch(session_name)
    except Exception:  # noqa: BLE001 — bookkeeping never blocks a launch
        pass
    q = shlex.quote(launch_script.shell_path(marker))
    return "rm -f %s; %s%s%s; echo $? > %s%s" % (
        q,
        _scrollback_replay(session_name),
        launch_script.oom_score_prefix(),
        agent_limits.wrap_launch(cmd, session_name),
        q,
        _exit_screen_tail(q, screen),
    )


def _exit_screen_tail(q_marker: str, screen: Path) -> str:
    """``; <save the pane's screen when the exit code is not 0>`` — after the
    marker is written, so nothing that reads the code waits on it. ``""`` on
    native Windows (no tmux pane to read)."""
    if mux.IS_WINDOWS:
        return ""
    from backend.providers import launch_script

    qs = shlex.quote(launch_script.shell_path(screen))
    return (
        '; [ -z "$TMUX_PANE" ] || grep -qx 0 %s 2>/dev/null || '
        'tmux capture-pane -p -J -S -200 -t "$TMUX_PANE" > %s 2>/dev/null'
        % (q_marker, qs)
    )


def _scrollback_replay(session_name: str) -> str:
    """``cat <replay>; rm -f <replay>; `` when the session's previous pane left
    saved scrollback (:mod:`backend.web.core.scrollback_store`), else "". A
    launch always makes a new pane, so the old one's tmux history is gone by
    now: the saved text is printed into the new pane, dimmed under a divider,
    before the agent starts — the pane's output, never the agent's input."""
    try:
        from backend.providers import launch_script
        from backend.web.core import scrollback_store

        return scrollback_store.replay_prefix(
            session_name,
            quote=lambda p: shlex.quote(launch_script.shell_path(p)),
        )
    except Exception:  # noqa: BLE001 — decoration never blocks a launch
        return ""


def _shell_launcher(cmd: str) -> str:
    """``cmd`` with a trailing native path to a script file (its last line,
    after any ``export …`` / secret-sourcing lines a relaunch puts in front)
    rewritten as Git Bash can run it: quoted, forward slashes. Anything else
    — a program name, a provider-built command — is returned unchanged."""
    from backend.providers import launch_script

    head, sep, tail = cmd.rpartition("\n")
    path = tail.strip()
    if "\\" not in path or path[:1] in ("'", '"'):
        return cmd
    try:
        if not os.path.isfile(path):
            return cmd
    except (OSError, ValueError):
        return cmd
    return head + sep + shlex.quote(launch_script.shell_path(path))


def spawn_tmux_attach(session_name: str, dimensions=(24, 80)):
    """Spawn a PTY attached to a tmux session (interactive) —
    :func:`backend.session.mux.attach`."""
    return mux.attach(session_name, dimensions=dimensions)


def spawn_tail(path, lines: int = 500, dimensions=(24, 80)):
    """Spawn a PTY following a log file (read-only consumers) — by
    :func:`backend.session.mux.spawn_pty` (``posix_spawn`` on Linux, never a
    fork of the server). Native Windows has no ``tail`` and no POSIX PTY: a
    :class:`FileFollower` does the same (``fd`` is ``None``, so
    :func:`pump_pty` reads it from a thread)."""
    if mux.IS_WINDOWS:
        return FileFollower(path, lines=lines)
    return mux.spawn_pty(
        ["tail", "-F", "-n", str(lines), str(path)],
        dimensions=dimensions,
        env={**os.environ, "TERM": "xterm-256color"},
    )


class FileFollower:
    """``tail -F -n <lines> <path>`` as a :class:`backend.session.mux.Terminal`
    (``fd`` is ``None``): the last ``lines`` lines, then whatever is appended,
    starting over when the file is replaced or truncated (``-F``). The file is
    opened only for each read — a handle held open on Windows would stop its
    writer from rotating it. Newlines go out as CRLF, as a PTY's ``onlcr``
    sends them to the browser's terminal. Input is ignored (read-only)."""

    fd = None
    pid = None
    POLL_S = 0.25

    def __init__(self, path, lines: int = 500):
        self.path = str(path)
        self._stop = threading.Event()
        self._pos = 0
        self._ident = None
        self._pending = b""
        data = self._chunk(None)
        n = max(0, int(lines))
        if data and n:
            self._pending = self._crlf(b"".join(data.splitlines(keepends=True)[-n:]))

    def _chunk(self, size: Optional[int]) -> bytes:
        """What was appended since the last read (at most ``size`` bytes;
        everything for ``None``), from the start again for a new or shrunk
        file."""
        try:
            st = os.stat(self.path)
        except OSError:
            return b""
        ident = (st.st_dev, st.st_ino)
        if ident != self._ident or st.st_size < self._pos:
            self._ident, self._pos = ident, 0
        if st.st_size <= self._pos:
            return b""
        try:
            with open(self.path, "rb") as fh:
                fh.seek(self._pos)
                data = fh.read() if size is None else fh.read(size)
        except OSError:
            return b""
        self._pos += len(data)
        return data

    @staticmethod
    def _crlf(data: bytes) -> bytes:
        return data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")

    def read(self, size: int = 1024) -> bytes:
        while not self._stop.is_set():
            if self._pending:
                out, self._pending = self._pending[:size], self._pending[size:]
                return out
            data = self._chunk(size)
            if data:
                self._pending = self._crlf(data)
                continue
            self._stop.wait(self.POLL_S)
        return b""

    def write(self, data: bytes) -> int:
        return len(data)

    def setwinsize(self, rows: int, cols: int) -> None:
        pass

    def getwinsize(self):
        return (24, 80)

    def isalive(self) -> bool:
        return not self._stop.is_set()

    def terminate(self, force: bool = False) -> bool:
        self._stop.set()
        return True

    def close(self, force: bool = True) -> None:
        self.terminate(force)


#: Backpressure on a terminal's output queue. A client that reads slower than
#: its pane prints (a phone on a weak link, a throttled hidden window) used to
#: let the queue between the PTY and its websocket grow without limit: up to
#: 64 KB per read, for as long as the agent streamed. Past
#: :data:`OUT_Q_HIGH` waiting chunks the PTY is simply not read any more
#: until the socket has drained the queue to :data:`OUT_Q_LOW`: the output
#: stays in the kernel's PTY buffer, the tmux client blocks on its write and
#: tmux handles a slow client the way it always does. Nothing is dropped and
#: nothing is reordered; the server holds at most ``OUT_Q_HIGH`` × 64 KB per
#: socket (4 MB), a few KB in practice.
OUT_Q_HIGH = 64
OUT_Q_LOW = 16
#: How often a paused reader looks whether the queue has drained.
OUT_Q_RECHECK_S = 0.05


def start_pty_reader(loop, proc, out_q: "asyncio.Queue") -> Callable[[], None]:
    """Feed ``proc``'s output into ``out_q`` (``None`` once it ends) and return
    the function that stops it. A selectable ``proc.fd`` (POSIX) is watched by
    the event loop's ``add_reader``; a :class:`backend.session.mux.Terminal`
    whose ``fd`` is ``None`` (native Windows, whose Proactor loop has no
    ``add_reader``) is read by a daemon thread calling ``proc.read``.

    The reader pauses while ``out_q`` holds :data:`OUT_Q_HIGH` items or more
    and resumes at :data:`OUT_Q_LOW` (see the block comment above): whoever
    drains the queue needs to do nothing for it."""
    fd = proc.fd
    if fd is not None:
        state = {"stopped": False, "paused": False, "timer": None}

        def _resume() -> None:
            state["timer"] = None
            if state["stopped"] or not state["paused"]:
                return
            if out_q.qsize() > OUT_Q_LOW:
                state["timer"] = loop.call_later(OUT_Q_RECHECK_S, _resume)
                return
            state["paused"] = False
            try:
                loop.add_reader(fd, _on_readable)
            except Exception:  # noqa: BLE001 — the fd closed under us
                out_q.put_nowait(None)

        def _on_readable() -> None:
            try:
                data = os.read(fd, 65536)
            except OSError:
                data = b""
            if not data:
                loop.remove_reader(fd)
                out_q.put_nowait(None)
                return
            out_q.put_nowait(data)
            if out_q.qsize() >= OUT_Q_HIGH:
                loop.remove_reader(fd)
                state["paused"] = True
                state["timer"] = loop.call_later(OUT_Q_RECHECK_S, _resume)

        def _stop() -> None:
            state["stopped"] = True
            timer = state["timer"]
            if timer is not None:
                timer.cancel()
            loop.remove_reader(fd)

        loop.add_reader(fd, _on_readable)
        return _stop

    stopped = threading.Event()

    def _put(item) -> bool:
        try:
            loop.call_soon_threadsafe(out_q.put_nowait, item)
            return True
        except RuntimeError:  # the loop closed under us
            return False

    def _reader() -> None:
        while not stopped.is_set():
            # A full queue: leave the output in the terminal until the
            # socket has caught up (same rule as the fd path).
            if out_q.qsize() >= OUT_Q_HIGH:
                while not stopped.is_set() and out_q.qsize() > OUT_Q_LOW:
                    stopped.wait(OUT_Q_RECHECK_S)
                continue
            try:
                data = proc.read(65536)
            except Exception:  # noqa: BLE001 — EOFError / OSError: the client is gone
                data = b""
            if isinstance(data, str):
                data = data.encode("utf-8")
            if not data:
                break
            if stopped.is_set() or not _put(data):
                return
        if not stopped.is_set():
            _put(None)

    threading.Thread(target=_reader, name="pty-reader", daemon=True).start()
    return stopped.set


def pty_write(proc, data: bytes) -> None:
    """Write ``data`` to ``proc``: straight to its fd on POSIX, through
    ``proc.write`` for a :class:`backend.session.mux.Terminal` without one."""
    if proc.fd is not None:
        os.write(proc.fd, data)
    else:
        proc.write(data)


# What a terminal emulator sends back on its own — answers to the device
# probes tmux makes of a client (DA1/DA2, cursor position, DSR, mode reports,
# OSC colour queries, DCS version strings) and focus reports. They are the
# CLIENT talking to tmux, not a person typing into the pane, so a read-only
# terminal still lets them through (a client that never answers is one tmux
# keeps waiting on) and they never count as input.
_TERMINAL_REPLY = re.compile(
    rb"(?:"
    rb"\x1b\[\??[0-9;]*R"  # cursor position report
    rb"|\x1b\[[?>][0-9;]*c"  # primary / secondary device attributes
    rb"|\x1b\[[0-9]n"  # device status
    rb"|\x1b\[\??[0-9;]*\$y"  # mode report
    rb"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC reply
    rb"|\x1bP[^\x1b]*\x1b\\"  # DCS reply (XTVERSION, …)
    rb"|\x1b\[[IO]"  # focus in / out
    rb")+"
)


def is_terminal_reply(data) -> bool:
    """Whether a websocket input frame is only the terminal emulator answering
    tmux (see :data:`_TERMINAL_REPLY`) — never a person's keystroke."""
    if isinstance(data, str):
        data = data.encode("utf-8", "replace")
    return bool(data) and _TERMINAL_REPLY.fullmatch(data) is not None


async def pump_pty(
    ws: WebSocket,
    proc,
    allow_input: bool = True,
    on_input=None,
    gate=None,
    out_q: "Optional[asyncio.Queue]" = None,
) -> None:
    """Bridge a PtyProcess to a websocket: PTY output -> ws, ws input -> PTY,
    resize control frames -> ioctl. ``allow_input=False`` makes it read-only
    (used for the log stream).

    ``on_input`` (optional, no-arg) is called for every HUMAN input frame —
    keystrokes and synthesized scroll alike, but never resize control frames,
    which fire on layout changes with nobody at the keyboard. The server's
    session terminals pass a presence stamp through it (a person typing in a
    window is a person who does not need a push about that window); callers
    with no interest in presence (the assistant pane, the log stream) pass
    nothing. Best-effort: a failing callback must not break the pump.

    ``gate`` (optional, ``data -> None | str``) is asked about every input
    frame that is not a terminal reply (:func:`is_terminal_reply`): ``None``
    lets it through; a string drops it, and a non-empty string is sent back
    as a ``{"type": "readonly", "message": …}`` text frame — the session
    terminals' driver lock (core.ownership). ``out_q`` lets the caller push
    its own frames (``str`` = a text frame, ``bytes`` = output) into the
    socket from any thread via ``loop.call_soon_threadsafe``.

    Nothing that can block on the client runs on the loop: input goes out
    through a :class:`backend.web.core.terminal_ws.PtyWriter` (in order, on
    one thread — a PTY write blocks while its client is not reading), and the
    teardown (:func:`_detach`: ptyprocess's ``terminate`` sleeps 0.1 s per
    signal, ``close`` another 0.1 s) runs on a thread the pump awaits, so the
    client is gone, its input flushed or dropped, by the time it returns.
    Reads stay on the loop (``add_reader`` fires only on a readable fd)."""
    from backend.web.core.terminal_ws import PtyWriter

    loop = asyncio.get_running_loop()
    if out_q is None:
        out_q = asyncio.Queue()
    writer = PtyWriter(proc)

    def _admit(data) -> bool:
        if gate is None or is_terminal_reply(data):
            return True
        try:
            verdict = gate(data)
        except Exception:  # noqa: BLE001 — a broken gate never blocks typing
            return True
        if verdict is None:
            return True
        if verdict:
            out_q.put_nowait(json.dumps({"type": "readonly", "message": verdict}))
        return False

    # The event loop watches a POSIX fd; a Terminal without one (native
    # Windows) is read from a thread.
    stop_reader = start_pty_reader(loop, proc, out_q)

    async def _pump_out() -> None:
        while True:
            data = await out_q.get()
            if data is None:
                break
            try:
                if isinstance(data, str):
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
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            b = msg.get("bytes")
            if b is not None:
                if allow_input and _admit(b):
                    if on_input is not None and not is_terminal_reply(b):
                        try:
                            on_input()
                        except Exception:  # noqa: BLE001
                            pass
                    writer.write(b)
                continue
            t = msg.get("text")
            if t is not None:
                try:
                    j = json.loads(t)
                except (ValueError, TypeError):
                    j = None
                if isinstance(j, dict) and j.get("type") == "resize":
                    try:
                        proc.setwinsize(int(j["rows"]), int(j["cols"]))
                    except Exception:  # noqa: BLE001
                        pass
                elif allow_input and _admit(t):
                    if on_input is not None and not is_terminal_reply(t):
                        try:
                            on_input()
                        except Exception:  # noqa: BLE001
                            pass
                    writer.write(t.encode("utf-8"))
    except WebSocketDisconnect:
        pass
    finally:
        try:
            stop_reader()
        except Exception:  # noqa: BLE001
            pass
        out_q.put_nowait(None)
        sender.cancel()
        await _off_loop(_detach, proc, writer, name="pty-detach")


#: How long a teardown waits for the PTY writer once the client is gone.
_WRITER_JOIN_S = 2.0


def _detach(proc, writer) -> None:
    """:func:`pump_pty`'s teardown (blocking — run off the loop): terminate
    the client, let ``writer`` finish (a write blocked on a client that is
    gone ends with it), then close the PTY so ``PtyProcess.__del__`` has no
    sleeping ``close`` left to run on whichever thread drops the last
    reference (often the loop). The fd is closed only once the writer is
    done with it — a closed fd number is reused, and a late write would land
    in someone else's file. A :class:`backend.web.core.terminal_ws.detaching`
    client is one whose owner reaps it on a thread of its own: it goes to
    :func:`~backend.web.core.terminal_ws.reap` (the same steps) together with
    this pump's writer, so that fd too closes only after the writer."""
    from backend.web.core import terminal_ws

    if isinstance(proc, terminal_ws.detaching):
        terminal_ws.reap(proc._proc, writer)
        return
    terminal_ws._untrack(proc)  # detached here: no longer a socket's client
    try:
        proc.terminate(force=True)
    except Exception:  # noqa: BLE001
        pass
    writer.close()
    if not writer.join(_WRITER_JOIN_S):
        return
    close = getattr(proc, "close", None)
    if close is not None:
        try:
            close(force=True)
        except Exception:  # noqa: BLE001
            pass


async def _off_loop(fn, *args, name: str) -> None:
    """``fn(*args)`` on its own daemon thread, awaited without holding the
    loop (and without a slot in the loop's default executor, which a wedged
    call would keep). Exceptions are swallowed: this is teardown. Cancelling
    the await leaves ``fn`` running to completion."""
    loop = asyncio.get_running_loop()
    done: "asyncio.Future[None]" = loop.create_future()

    def _settle() -> None:
        if not done.done():
            done.set_result(None)

    def _run() -> None:
        try:
            fn(*args)
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                loop.call_soon_threadsafe(_settle)
            except RuntimeError:  # the loop closed under us
                pass

    threading.Thread(target=_run, name=name, daemon=True).start()
    await done
