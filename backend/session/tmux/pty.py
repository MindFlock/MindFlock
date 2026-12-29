"""Port of the Go ``session/tmux/pty.go``.

Provides a factory-pattern abstraction for creating pseudo-terminals (PTYs),
mirroring the Go ``PtyFactory`` interface, the production ``Pty`` struct and
``MakePtyFactory()``.

Go source::

    type PtyFactory interface {
        Start(cmd *exec.Cmd) (*os.File, error)
        Close()
    }

    type Pty struct{}

    func (pt Pty) Start(cmd *exec.Cmd) (*os.File, error) {
        return pty.Start(cmd)
    }

    func (pt Pty) Close() {}

    func MakePtyFactory() PtyFactory { return Pty{} }

Python mapping:

- Go's ``github.com/creack/pty`` -> :mod:`ptyprocess` (``ptyprocess.PtyProcess``).
- Go's ``*os.File`` PTY master -> :class:`PtyFile`, a small file-like wrapper
  around the PTY master fd that exposes the subset of ``*os.File`` the tmux
  layer needs: ``write``, ``read``, ``close``, ``fileno`` and ``closed``. It is
  what ``Pty.start`` returns and what gets stored on ``TmuxSession.ptmx``.
- Go's ``error`` second return value -> the Python convention used throughout
  this port: methods *return* ``(handle, error_or_None)`` rather than raising
  (see :mod:`backend.cmd`). The caller checks ``err is not None``.

The ``cmd`` argument is a :class:`backend.cmd.Cmd` (the Python mirror of
``*exec.Cmd``); its ``args`` is the full argv (program name in slot 0) and
``dir`` is the optional working directory.
"""

from __future__ import annotations

import os
import struct
from abc import ABC, abstractmethod
from typing import Optional, Tuple

from backend import cmd as cmd_pkg
from backend import muxchoice

_IS_WINDOWS = os.name == "nt"


class PtyFile:
    """File-like wrapper around a PTY master file descriptor.

    Mirrors the subset of Go's ``*os.File`` that the tmux package relies on:
    ``Write``, ``Read``, ``Close`` and ``Fd``. Backed by a :mod:`ptyprocess`
    ``PtyProcess`` (which owns the spawned child) so that closing this handle
    both closes the master fd and reaps/terminates the child, matching the
    creack/pty semantics where closing the master tears down the PTY.
    """

    __slots__ = ("_proc", "_fd", "_closed")

    def __init__(self, proc) -> None:
        self._proc = proc
        # ptyprocess exposes the master fd as ``.fd``. A session-host client
        # (``mux.attach`` on native Windows) has none: ``fd`` is None and
        # reads/writes go through the client object itself.
        self._fd: Optional[int] = proc.fd
        self._closed = False

    # --- *os.File surface --------------------------------------------------
    def write(self, data: bytes) -> int:
        """Write bytes to the PTY master (mirrors ``(*os.File).Write``)."""
        if self._fd is None:
            return self._proc.write(data)
        import os

        return os.write(self._fd, data)

    def read(self, n: int = 4096) -> bytes:
        """Read up to ``n`` bytes from the PTY master (mirrors ``Read``)."""
        if self._fd is None:
            try:
                return self._proc.read(n)
            except EOFError:
                return b""
        import os

        return os.read(self._fd, n)

    def fileno(self) -> Optional[int]:
        """Return the underlying fd (mirrors ``(*os.File).Fd``); None for a
        session-host client, which has no selectable fd."""
        return self._fd

    # Go uses .Fd(); keep a Pythonic alias too.
    def fd(self) -> Optional[int]:
        return self._fd

    def setwinsize(self, rows: int, cols: int) -> None:
        """Resize through the client (the session host's path for
        :func:`set_size`)."""
        self._proc.setwinsize(rows, cols)

    def _wait_exit(self, limit: float, step: float = 0.005) -> None:
        """Wait up to ``limit`` seconds for the child to exit."""
        import time

        end = time.monotonic() + limit
        while time.monotonic() < end:
            try:
                if not self._proc.isalive():
                    return
            except Exception:  # noqa: BLE001 — close() decides what is left
                return
            time.sleep(step)

    def close(self) -> None:
        """Close the PTY master and tear down the child (mirrors ``Close``)."""
        if self._closed:
            return
        self._closed = True
        try:
            # Closing the ptyprocess closes the master fd and terminates the
            # child if still alive (best-effort, like creack/pty master close).
            if self._proc.isalive() and not hasattr(self._proc, "fileobj"):
                # Not a ptyprocess (the Windows session-host client): its own
                # close is the whole teardown.
                self._proc.close(force=True)
            elif self._proc.isalive():
                # ptyprocess sleeps a fixed ``delayafterclose`` (0.1s) after
                # closing the master before it looks at the child, and again
                # after each signal. The child here is a tmux client, which
                # exits on the hangup the close itself delivers: wait for
                # that in short steps instead (the same 0.1s at most), then
                # let ptyprocess escalate exactly as before if it is still
                # there.
                proc = self._proc
                proc.flush()
                proc.fileobj.close()  # the master fd: the child gets a hangup
                self._wait_exit(0.1)
                if proc.isalive() and not proc.terminate(True):
                    raise RuntimeError("Could not terminate the child.")
                proc.fd = -1
                proc.closed = True
            else:
                self._proc.close()
        except Exception:
            if self._fd is None:
                return
            # Match Go's master-close which, on a detach, may already be gone.
            import os

            try:
                os.close(self._fd)
            except OSError:
                pass
            # The ptyprocess close failed before it could reap the child —
            # reap defensively (non-blocking) so we don't leave a zombie.
            try:
                pid = getattr(self._proc, "pid", None)
                if pid:
                    os.waitpid(pid, os.WNOHANG)
            except (OSError, ChildProcessError):
                pass

    @property
    def closed(self) -> bool:
        return self._closed


class PtyFactory(ABC):
    """Interface for PTY factory implementations (Go ``PtyFactory``).

    Methods:
        start(cmd) -> (handle, error_or_None):
            Start ``cmd`` in a new PTY; return the master handle and an error
            (``None`` on success). Mirrors ``Start(cmd) (*os.File, error)``.
        close() -> None:
            Release any factory-level resources. Mirrors ``Close()``.
    """

    @abstractmethod
    def start(self, cmd: cmd_pkg.Cmd) -> Tuple[Optional[PtyFile], Optional[Exception]]:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError


class Pty(PtyFactory):
    """Production :class:`PtyFactory` backed by :mod:`ptyprocess`.

    Stateless, mirroring Go's zero-value ``Pty{}`` struct. ``start`` delegates
    to :func:`backend.session.mux.spawn_pty` (the analogue of
    ``pty.Start(cmd)``): it allocates a PTY pair, starts the command with the
    slave as stdio — ``posix_spawn`` on Linux, never a fork of the server
    (ptyprocess's spawn elsewhere) — and returns the master side, a
    ``ptyprocess.PtyProcess``, wrapped in :class:`PtyFile`.
    """

    def start(self, cmd: cmd_pkg.Cmd) -> Tuple[Optional[PtyFile], Optional[Exception]]:
        if _IS_WINDOWS or (muxchoice.herdr() and cmd.args[:1] == ["tmux"]):
            return _start_hosted(cmd)
        try:
            from backend.session import mux

            proc = mux.spawn_pty(list(cmd.args), cwd=cmd.dir)
        except Exception as e:  # noqa: BLE001 - mirror Go error return
            return None, e
        return PtyFile(proc), None

    def close(self) -> None:
        """No-op (Go ``(pt Pty) Close() {}``); safe to call repeatedly."""
        return None


class _Finished:
    """The PTY handle of a tmux command that already ran to completion (a
    detached ``new-session`` on the session host): nothing to read, write
    or reap."""

    fd = None
    pid = None

    def read(self, size: int = 1024) -> bytes:
        return b""

    def write(self, data: bytes) -> int:
        raise OSError("the command has finished; there is no terminal to write to")

    def setwinsize(self, rows: int, cols: int) -> None:
        return None

    def isalive(self) -> bool:
        return False

    def close(self, force: bool = True) -> None:
        return None


def _attach_target(args) -> Optional[str]:
    """The ``-t`` target of a ``tmux attach-session`` argv, else None."""
    if len(args) < 2 or args[1] not in ("attach-session", "attach", "a"):
        return None
    for i, a in enumerate(args):
        if a == "-t" and i + 1 < len(args):
            return args[i + 1]
        if a.startswith("-t") and len(a) > 2:
            return a[2:].lstrip("=")
    return None


def _start_hosted(
    cmd: cmd_pkg.Cmd,
) -> Tuple[Optional[PtyFile], Optional[Exception]]:
    """Native Windows has no POSIX PTY and no tmux, and herdr mode has no
    tmux: a ``tmux attach-session``
    becomes a session-host client (:func:`backend.session.mux.attach`), any
    other tmux command (``new-session -d …``) runs to completion through
    :func:`backend.session.mux.run`."""
    from backend.session import mux

    args = list(cmd.args)
    if not args or args[0] != "tmux":
        return None, OSError(
            "a PTY for %r is not available on Windows (only tmux commands are)"
            % (args[:1],)
        )
    try:
        target = _attach_target(args)
        if target is not None:
            kw = {"ignore_size": True} if "ignore-size" in args else {}
            return PtyFile(mux.attach(target, readonly="-r" in args, **kw)), None
        res = mux.run(args, cwd=cmd.dir, capture_output=True)
    except Exception as e:  # noqa: BLE001 - mirror Go error return
        return None, e
    if res.returncode != 0:
        err = (res.stderr or b"").decode("utf-8", "replace").strip()
        return None, cmd_pkg.ExitError(
            res.returncode, res.stderr or b"", err or cmd_pkg.to_string(cmd)
        )
    return PtyFile(_Finished()), None


def MakePtyFactory() -> PtyFactory:
    """Return a production :class:`Pty` (mirrors ``MakePtyFactory``)."""
    return Pty()


class Winsize:
    """Python mirror of creack/pty's ``Winsize`` struct.

    Field order matches Go exactly so the packed ``TIOCSWINSZ`` payload is
    byte-identical::

        type Winsize struct {
            Rows uint16
            Cols uint16
            X    uint16
            Y    uint16
        }
    """

    __slots__ = ("rows", "cols", "x", "y")

    def __init__(self, rows: int = 0, cols: int = 0, x: int = 0, y: int = 0) -> None:
        self.rows = rows
        self.cols = cols
        self.x = x
        self.y = y


def set_size(f, ws: Winsize) -> Optional[Exception]:
    """Resize a PTY (mirrors ``pty.Setsize(f, &pty.Winsize{...})``).

    Issues a ``TIOCSWINSZ`` ioctl on the file descriptor of ``f`` with the
    window size packed in creack/pty's field order ``(Rows, Cols, X, Y)``,
    each a ``uint16`` (little/native endian via ``struct`` 'H'). Returns
    ``None`` on success or the raised exception (Go's ``error``).
    """
    if getattr(f, "fileno", None) is not None and f.fileno() is None:
        # A session-host client (native Windows): no ioctl, the client
        # carries the resize to the host.
        try:
            f.setwinsize(ws.rows, ws.cols)
        except Exception as e:  # noqa: BLE001 - mirror Go error return
            return e
        return None
    import fcntl
    import termios

    try:
        fd = f.fileno()
        # struct winsize { ws_row; ws_col; ws_xpixel; ws_ypixel } — four
        # unsigned shorts, matching the Rows,Cols,X,Y field order.
        payload = struct.pack("HHHH", ws.rows, ws.cols, ws.x, ws.y)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, payload)
    except Exception as e:  # noqa: BLE001 - mirror Go error return
        return e
    return None


__all__ = [
    "PtyFile",
    "PtyFactory",
    "Pty",
    "MakePtyFactory",
    "Winsize",
    "set_size",
]
