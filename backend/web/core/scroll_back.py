"""A terminal scrolled back: tmux's scroll-back mode, said and left.

The wheel over a pane whose agent leaves the mouse to tmux puts the pane in
tmux's scroll-back mode (copy-mode; :mod:`backend.web.core.terminal` binds the
wheel to ``copy-mode -e``). In that mode every key is a scroll-back command:
a person who scrolled up, came back later and typed "hello" reached nothing,
and nothing on screen said why (judge 3, newcomer finding 7).

Each live terminal connection keeps one :class:`ScrollBack`:

* It reads ``#{pane_in_mode}`` on attach, a moment after the pane's mouse
  input (the wheel goes in, or back down to the bottom and out), and every
  :data:`POLL_S` while the pane is scrolled back (another window or Ctrl+F's
  close can leave it). On a change it tells the pane ``{"type": "scroll",
  "back": true|false}``; the pane shows "Scrolled back · Back to live".
* Typed input while scrolled back (:meth:`ScrollBack.before`): the pane
  leaves the mode first, then the keys land, so the first letter reaches the
  agent too. A lone Escape only leaves (Escape would also interrupt many
  agents). Keys that move through the scroll-back (the arrows, Page Up and
  Down, Home, End) stay in it. When nothing has been read for
  :data:`STALE_S`, the first key reads the pane again first, so a pane
  another window scrolled back is left too.
* The pane's Back to live button sends ``{"type": "live"}``: :meth:`leave`.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from typing import Callable, Optional

from backend.session import mux
from backend.session.tmux.tmux import exact_pane_target
from backend.web.core.terminal import is_terminal_reply

#: Seconds between reads while the pane is scrolled back.
POLL_S = 2.0
#: A read older than this is read again before a key decides anything.
STALE_S = 2.0
#: Seconds after the last mouse input before the pane is read (a wheel burst
#: is many frames; tmux has entered or left the mode by then).
AFTER_MOUSE_S = 0.15

#: One or more mouse reports (SGR ``ESC[<b;x;yM``/``m``, or X10 ``ESC[M``
#: and three bytes): the wheel and clicks, never typing.
_MOUSE = re.compile(rb"(?:\x1b\[<\d+;\d+;\d+[Mm]|\x1b\[M[\x00-\xff]{3})+")
#: Keys that move through the scroll-back, with or without a modifier.
_MOVES = re.compile(rb"\x1b(?:\[|O)(?:1;\d+)?[A-DHF]|\x1b\[[1456](?:;\d+)?~")


def _tmux(*args: str):
    return mux.run(["tmux", *args], capture_output=True, text=True, timeout=10)


def is_mouse(data: bytes) -> bool:
    """Whether an input frame is only mouse reports."""
    return bool(data) and _MOUSE.fullmatch(data) is not None


def moves(data: bytes) -> bool:
    """Whether an input frame is one key that moves through the scroll-back."""
    return bool(data) and _MOVES.fullmatch(data) is not None


class ScrollBack:
    """One terminal connection's view of whether its pane is scrolled back.

    ``tell(frame)`` sends a control frame to the pane from any thread."""

    def __init__(self, name: str, tell: Callable[[dict], None]) -> None:
        self.target = exact_pane_target(name)
        self.back = False
        self.checked = 0.0
        self._tell = tell
        self._lock = threading.Lock()
        self._soon: Optional[asyncio.TimerHandle] = None
        self._task: Optional[asyncio.Task] = None

    # -- tmux (blocking: call off the event loop) ---------------------------
    def read(self) -> bool:
        out = _tmux("display-message", "-p", "-t", self.target, "#{pane_in_mode}")
        return out.returncode == 0 and out.stdout.strip() == "1"

    def check(self) -> None:
        """Read the pane; tell the pane when that changed."""
        try:
            now = self.read()
        except Exception:  # noqa: BLE001 — a failed read changes nothing
            return
        self._set(now)

    def leave(self) -> None:
        """Take the pane out of scroll-back (a no-op when it is not in it)."""
        try:
            _tmux("send-keys", "-t", self.target, "-X", "cancel")
        except Exception:  # noqa: BLE001
            return
        self._set(False)

    def _set(self, now: bool) -> None:
        with self._lock:
            self.checked = time.monotonic()
            changed = now != self.back
            self.back = now
        if changed:
            self._tell({"type": "scroll", "back": now})

    # -- the connection (on the event loop) ---------------------------------
    def start(self) -> "ScrollBack":
        self._task = asyncio.ensure_future(self._watch())
        return self

    async def _watch(self) -> None:
        await asyncio.to_thread(self.check)
        while True:
            await asyncio.sleep(POLL_S)
            if self.back:
                await asyncio.to_thread(self.check)

    def _after_mouse(self) -> None:
        if self._soon is not None:
            self._soon.cancel()
        loop = asyncio.get_event_loop()
        self._soon = loop.call_later(
            AFTER_MOUSE_S, lambda: asyncio.ensure_future(asyncio.to_thread(self.check))
        )

    async def before(self, data: bytes) -> bool:
        """Called with each input frame the person may send: leaves the
        scroll-back first when this is typing; False when the frame only
        left it (a lone Escape) and must not reach the pane."""
        if not data or is_terminal_reply(data):
            return True
        if is_mouse(data):
            self._after_mouse()
            return True
        if not self.back and time.monotonic() - self.checked > STALE_S:
            await asyncio.to_thread(self.check)
        if not self.back or moves(data):
            return True
        await asyncio.to_thread(self.leave)
        return data != b"\x1b"

    async def live(self) -> None:
        """The pane's Back to live button."""
        await asyncio.to_thread(self.leave)

    def close(self) -> None:
        if self._soon is not None:
            self._soon.cancel()
        if self._task is not None:
            self._task.cancel()
