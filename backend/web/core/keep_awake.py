"""Keep the machine awake while agents work: ``general.keep_awake`` off | auto | on.

A laptop that sleeps mid-run stops every agent on it. With ``auto`` the server
holds a sleep inhibitor while any local session is working and lets go
:data:`SETTLE_S` seconds after the last one stops; ``on`` holds it while the
server runs; ``off`` (the default) never does.

The lock dies with the server, with no cleanup code:

* **Linux** — ``systemd-inhibit --what=sleep:idle --mode=block … cat`` with
  ``cat`` reading a pipe only this process holds (close-on-exec, so neither
  agents nor a re-exec inherit it). When the server exits — cleanly, killed,
  or re-exec'd — the pipe closes, ``cat`` sees EOF and exits, and logind drops
  the inhibitor. Closing the lid still suspends (logind's
  ``LidSwitchIgnoreInhibited=yes`` default): that is the person's call.
* **macOS** — ``caffeinate -i -s -w <server pid>``: it exits by itself when
  the server's PID does.
* **WSL** — nothing: the Windows host decides when the machine sleeps, and a
  Linux inhibitor inside the VM can't stop it. The desktop app's own
  keep-awake (its tray menu) is the one that works there. :func:`status`
  says so.
* **Windows (native)** — not here either: the desktop app's keep-awake.

``MINDFLOCK_KEEP_AWAKE`` (off/auto/on) overrides the setting.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Iterable, List, Optional

from backend import log

MODES = ("off", "auto", "on")
ENV = "MINDFLOCK_KEEP_AWAKE"
#: How long the lock is kept after the last working turn (a turn boundary, a
#: tool call that paused output, should not drop it).
SETTLE_S = 90.0
#: How often the loop looks.
TICK_S = 5.0
#: How long a refused inhibitor (logind's "Access denied" for a session
#: that isn't the active one: SSH, a headless box) waits before another try.
RETRY_AFTER_S = 600.0
#: How long after the spawn an exit counts as a refusal.
REFUSAL_WINDOW_S = 0.5
#: The activities that count as "working".
WORKING = ("working",)

WHY = "MindFlock agents are working"


def _info(fmt: str, *args) -> None:
    if log.InfoLog is not None:
        try:
            log.InfoLog.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def mode() -> str:
    """The effective mode: the env var, else ``general.keep_awake``, else off."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in MODES:
        return raw
    try:
        from backend.config.settings import load_settings

        val = (
            str(getattr(load_settings().general, "keep_awake", "") or "")
            .strip()
            .lower()
        )
    except Exception:  # noqa: BLE001
        val = ""
    return val if val in MODES else "off"


def is_wsl() -> bool:
    try:
        with open("/proc/version", encoding="utf-8", errors="replace") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def platform_kind() -> str:
    """``linux`` | ``macos`` | ``wsl`` | ``windows``."""
    if sys.platform == "darwin":
        return "macos"
    if os.name == "nt":
        return "windows"
    return "wsl" if is_wsl() else "linux"


def inhibitor_argv(kind: str, pid: int) -> Optional[List[str]]:
    """The command that holds the lock on ``kind``, or None where the server
    can't hold one (WSL, Windows) or the tool is missing. Pure but for the
    ``which`` lookups."""
    if kind == "linux":
        exe = shutil.which("systemd-inhibit")
        if not exe:
            return None
        return [
            exe,
            "--what=sleep:idle",
            "--mode=block",
            "--who=MindFlock",
            "--why=" + WHY,
            shutil.which("cat") or "cat",
        ]
    if kind == "macos":
        exe = shutil.which("caffeinate") or "/usr/bin/caffeinate"
        return [exe, "-i", "-s", "-w", str(pid)]
    return None


def unsupported_reason(kind: str) -> str:
    if kind == "wsl":
        return (
            "This server runs inside WSL: the Windows host decides when the machine "
            "sleeps, so a lock held here does nothing. Use the desktop app's "
            "keep-awake (its tray menu) instead."
        )
    if kind == "windows":
        return "On Windows the desktop app's keep-awake (its tray menu) keeps the machine awake."
    if kind == "linux":
        return "systemd-inhibit isn't installed, so nothing can hold a sleep lock here."
    return ""


def any_working(rows: Iterable[dict]) -> bool:
    """Whether any LOCAL session in the published rows is working (a remote
    device's ``<device>::<title>`` row keeps that machine awake, not this one)."""
    for row in rows:
        title = str(row.get("title") or "")
        if "::" in title or row.get("remote"):
            continue
        if str(row.get("activity") or "") in WORKING and not row.get("sleeping"):
            return True
    return False


class KeepAwake:
    """Decides and holds. :meth:`update` is the whole state machine."""

    def __init__(
        self, kind: Optional[str] = None, spawn=None, settle_s: float = SETTLE_S
    ):
        self.kind = kind or platform_kind()
        self.spawn = spawn or self._spawn
        self.settle_s = settle_s
        self.proc = None
        self.last_working = 0.0
        self.since = 0.0
        self.error = ""
        self.retry_after = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _spawn(argv: List[str]):
        # stdin is a pipe whose write end only this process holds (Python
        # makes it close-on-exec): `cat` reads it until the server goes.
        return subprocess.Popen(  # noqa: S603 - fixed argv
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )

    def holding(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def want(self, mode_: str, working: bool, now: float) -> bool:
        if mode_ == "on":
            return True
        if mode_ != "auto":
            return False
        if working:
            self.last_working = now
            return True
        return bool(self.last_working) and now - self.last_working < self.settle_s

    def update(self, mode_: str, working: bool, now: Optional[float] = None) -> bool:
        """Acquire or release for this moment → whether the lock is held."""
        now = time.time() if now is None else now
        with self._lock:
            if self.want(mode_, working, now):
                if not self.holding() and now >= self.retry_after:
                    self._acquire(now)
            elif self.proc is not None:
                self._release()
            return self.holding()

    def _acquire(self, now: float) -> None:
        argv = inhibitor_argv(self.kind, os.getpid())
        if argv is None:
            self.error = unsupported_reason(self.kind)
            return
        try:
            proc = self.spawn(argv)
        except OSError as err:
            self.proc = None
            self.error = "couldn't start %s: %s" % (argv[0], err)
            self.retry_after = now + RETRY_AFTER_S
            return
        # A refusal is immediate (systemd-inhibit: "Failed to inhibit: Access
        # denied"): say why and wait before trying again, rather than respawn
        # a doomed inhibitor every tick.
        try:
            proc.wait(timeout=REFUSAL_WINDOW_S)
        except subprocess.TimeoutExpired:
            pass
        except Exception:  # noqa: BLE001 — a fake process without wait()
            pass
        if proc.poll() is not None:
            why = ""
            try:
                if getattr(proc, "stderr", None) is not None:
                    why = proc.stderr.read().decode("utf-8", "replace").strip()
            except Exception:  # noqa: BLE001
                pass
            self.proc = None
            self.error = "%s refused: %s" % (
                os.path.basename(argv[0]),
                why or "exit %s" % proc.poll(),
            )
            self.retry_after = now + RETRY_AFTER_S
            _info("keep-awake: %s", self.error)
            return
        self.proc = proc
        self.since = now
        self.error = ""
        _info("keep-awake: holding a sleep lock (%s)", argv[0])

    def _release(self) -> None:
        p, self.proc = self.proc, None
        self.since = 0.0
        if p is None:
            return
        try:
            if p.stdin is not None:
                p.stdin.close()  # cat sees EOF and exits
        except OSError:
            pass
        try:
            p.terminate()
            p.wait(timeout=2)
        except Exception:  # noqa: BLE001
            pass
        _info("keep-awake: released the sleep lock")

    def release(self) -> None:
        with self._lock:
            self._release()

    def status(self, mode_: Optional[str] = None) -> dict:
        mode_ = mode_ if mode_ is not None else mode()
        note = ""
        if self.kind in ("wsl", "windows"):
            note = unsupported_reason(self.kind)
        return {
            "mode": mode_,
            "platform": self.kind,
            "holding": self.holding(),
            "since": self.since or None,
            "last_working": self.last_working or None,
            "settle_s": self.settle_s,
            "supported": self.kind in ("linux", "macos")
            and inhibitor_argv(self.kind, os.getpid()) is not None,
            "note": note or self.error,
        }


KEEPER = KeepAwake()


def status() -> dict:
    return KEEPER.status()


async def run_loop() -> None:
    """Registered by the lifespan: look every :data:`TICK_S` seconds."""
    import asyncio

    from backend.web.core import events as _events

    said_unsupported = False
    try:
        while True:
            try:
                m = await asyncio.to_thread(mode)
                if m != "off" and KEEPER.kind in ("wsl", "windows"):
                    if not said_unsupported:
                        said_unsupported = True
                        _info("keep-awake: %s", unsupported_reason(KEEPER.kind))
                else:
                    working = any_working(_events.sessions_snapshot())
                    await asyncio.to_thread(KEEPER.update, m, working)
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001
                _info("keep-awake: pass failed: %s", err)
            await asyncio.sleep(TICK_S)
    finally:
        KEEPER.release()
