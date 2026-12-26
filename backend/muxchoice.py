"""Which multiplexer sessions run in: tmux or herdr (docs/herdr.md).

``MINDFLOCK_MULTIPLEXER`` wins, then Settings → General
(``general.multiplexer``); each is ``auto`` (the default), ``tmux`` or
``herdr``. Automatic: tmux if it is installed, otherwise herdr. Native
Windows always runs the session host (:mod:`backend.session.winmux`).

The answer is fixed for the life of a process, except while neither program
is installed. A running session stays in the multiplexer it was started in,
so changing the setting under a live server would make every running session
look dead: it takes effect when MindFlock restarts.

Standard library only at import: :mod:`backend.osflags` (and so the MCP
server) asks it too.
"""

from __future__ import annotations

import os
import shutil
from typing import Optional

__all__ = [
    "CHOICES",
    "ENV",
    "HERDR_SOCKET_NAME",
    "active",
    "chosen",
    "configured",
    "herdr",
]

ENV = "MINDFLOCK_MULTIPLEXER"
CHOICES = ("auto", "tmux", "herdr")
#: The basename of ``$TMUX``'s socket in a session the host runs
#: (:func:`backend.session.winmux.proto.namespace_of` reads it too).
HERDR_SOCKET_NAME = "winmux"

_active: Optional[str] = None


def configured() -> str:
    """The person's choice: the environment, else the setting, else ``auto``."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in CHOICES:
        return raw
    # A process inside a herdr session (a hook, the MCP server, `mindflock`
    # typed by an agent) belongs to the multiplexer it is running in.
    sock = (os.environ.get("TMUX") or "").split(",", 1)[0]
    if os.path.basename(sock) == HERDR_SOCKET_NAME:
        return "herdr"
    try:
        from backend.config.settings import load_settings

        raw = load_settings().general.multiplexer
    except Exception:  # noqa: BLE001 - an unreadable store keeps the default
        raw = ""
    return raw if raw in CHOICES else "auto"


def chosen() -> str:
    """``"tmux"`` or ``"herdr"`` as the settings and the programs installed
    are now: what a MindFlock started now would use, and so what the doctor
    checks for."""
    choice = configured()
    if choice != "auto":
        return choice
    if not shutil.which("tmux") and shutil.which("herdr"):
        return "herdr"
    return "tmux"


def active() -> str:
    """``"tmux"`` or ``"herdr"``: what this process uses (POSIX)."""
    global _active
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in ("tmux", "herdr"):  # not cached: cheap, and a test may change it
        return raw
    if _active is not None:
        return _active
    choice = chosen()
    if shutil.which(choice):  # not installed yet: ask again
        _active = choice
    return choice


def herdr() -> bool:
    """Whether sessions run in herdr in this process."""
    return os.name != "nt" and active() == "herdr"
