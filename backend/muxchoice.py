"""Which multiplexer sessions run in: tmux or herdr (docs/herdr.md).

``MINDFLOCK_MULTIPLEXER`` wins, then Settings → Health → This computer →
Run sessions in (``general.multiplexer``); each is ``auto`` (the default),
``tmux`` or ``herdr``. Automatic: tmux if it is installed, otherwise herdr,
so a computer that has tmux keeps it whatever else is installed. Native
Windows always runs the session host (:mod:`backend.session.winmux`).

The answer is fixed for the life of a process, except while neither program
is installed. A running session stays in the multiplexer it was started in,
so changing the setting under a live server would make every running session
look dead: it takes effect when MindFlock restarts.

It is asked on every tmux command (:func:`backend.session.mux.run`), so once
fixed it is one module global read: no environment, file or ``PATH`` lookup
per call. The first question reads ``settings.json`` itself, with the
standard library only: :mod:`backend.osflags` (and so the MCP server, a hook,
``mindflock`` typed in a session) asks it too, and must not load the settings
and provider modules to learn one word. :func:`reset` forgets the answer
(tests that change the environment).
"""

from __future__ import annotations

import json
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
    "reset",
]

ENV = "MINDFLOCK_MULTIPLEXER"
CHOICES = ("auto", "tmux", "herdr")
#: The basename of ``$TMUX``'s socket in a session the host runs
#: (:func:`backend.session.winmux.proto.namespace_of` reads it too).
HERDR_SOCKET_NAME = "winmux"

#: The fixed answer, once there is one (see the module docstring).
_active: Optional[str] = None
_herdr: Optional[bool] = None


def reset() -> None:
    """Forget the fixed answer: the next question looks again."""
    global _active, _herdr
    _active = _herdr = None


def _settings_choice() -> str:
    """``general.multiplexer`` as ``settings.json`` holds it, else ``""``.
    The file's place is :func:`backend.config.config.GetConfigDir`'s rule
    (``$MINDFLOCK_HOME``, else ``~/.mindflock``), as the session host's
    :func:`backend.session.winmux.proto.home_dir` mirrors it."""
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        home = os.path.expanduser(home)
    else:
        base = os.environ.get("HOME") or os.path.expanduser("~")
        home = os.path.join(base, ".mindflock")
    try:
        with open(os.path.join(home, "settings.json"), encoding="utf-8") as f:
            raw = json.load(f).get("general", {}).get("multiplexer", "")
    except (OSError, ValueError, AttributeError):  # unreadable: the default
        return ""
    return str(raw or "").strip().lower()


def configured() -> str:
    """The person's choice: the environment, else the setting, else ``auto``."""
    raw = (os.environ.get(ENV) or "").strip().lower()
    if raw in CHOICES:
        return raw
    # A process inside a herdr session (a hook, the MCP server, `mindflock`
    # typed by an agent) belongs to the multiplexer it is running in.
    sock = (os.environ.get("TMUX") or "").split(",", 1)[0]
    if os.name != "nt" and os.path.basename(sock) == HERDR_SOCKET_NAME:
        return "herdr"
    raw = _settings_choice()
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


def _settle() -> str:
    global _active, _herdr
    choice = chosen()
    if (os.environ.get(ENV) or "").strip().lower() == choice or shutil.which(choice):
        _active, _herdr = choice, os.name != "nt" and choice == "herdr"
    return choice  # neither installed: asked again next time


def active() -> str:
    """``"tmux"`` or ``"herdr"``: what this process uses (POSIX)."""
    a = _active
    return a if a is not None else _settle()


def herdr() -> bool:
    """Whether sessions run in herdr in this process."""
    h = _herdr
    if h is not None:
        return h
    return os.name != "nt" and _settle() == "herdr"
