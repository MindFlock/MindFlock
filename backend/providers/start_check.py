"""The resume chain's question before it starts a FRESH session: did the CLI
just fail to start for a reason outside the task?

A resume chain is ``<resume> || <resume again> || <fresh>``: the fresh launch
is for a resume with nothing to continue. It also ran when the resume failed
because the CLI could not read a file it needs (a drive not answering), and
there a fresh session helps nobody: it fails the same way or stops on the
same error dialog, and it replaces the conversation the window had with an
empty one (2026-12-22: a window's conversation pointer went through three
such sessions). The shell cannot tell the two apart; the provider's declared
start-failure patterns can (``BaseProvider.start_failure``, the same ones
``backend.web.core.start_guard`` reads).

So the chain asks first (:func:`backend.providers.launch_script
.unless_start_failed`): it runs the small script named by
``$MINDFLOCK_START_CHECK``, which the launch wrapper writes for each launch
(:func:`write`). The script hands the pane's screen to :func:`main`, which
exits 0 when the provider's patterns find a start failure on it. Then the
chain stops with the screen left as it is, the start guard reads that same
screen within a tick, retries by itself once the file can be read, and
raises the needs-you To-do when it cannot.

Anything that goes wrong here answers "no" (exit 1): the chain then does
what it always did. Nothing CLI-specific lives in this module.
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path
from typing import Optional

#: The environment variable naming the launch's check script.
ENV = "MINDFLOCK_START_CHECK"
#: The check script's suffix, beside the session's exit marker.
SUFFIX = ".startcheck"


def found(program: str, screen: str) -> bool:
    """Whether ``screen`` ends on a start failure ``program``'s provider
    declares: what a CLI printed as it exited, or the error dialog it was
    closed on. Never raises."""
    try:
        from backend import providers

        provider = providers.resolve(program or "")
        return bool(
            provider.start_failure(screen, live=False)
            or provider.start_failure(screen, live=True)
        )
    except Exception:  # noqa: BLE001 — unknown is "no"
        return False


def script(program: str) -> str:
    """The check script for a launch of ``program``: the pane's last screen,
    piped to :func:`main` under this server's interpreter. Exit 0 = a start
    failure is on the screen.

    ``-P``: the pane's cwd is the agent's tree, and ``-m`` would otherwise
    put it first on ``sys.path`` — a ``backend/`` package committed in
    someone else's pull request would run instead of MindFlock's."""
    root = str(Path(__file__).resolve().parent.parent.parent)
    return (
        "#!/bin/sh\n"
        "# Written by MindFlock for each agent launch (backend/providers/"
        "start_check.py).\n"
        '[ -n "$TMUX_PANE" ] || exit 1\n'
        'tmux capture-pane -p -J -S -200 -t "$TMUX_PANE" 2>/dev/null | '
        "PYTHONPATH=%s %s -P -m backend.providers.start_check %s\n"
        % (shlex.quote(root), shlex.quote(sys.executable), shlex.quote(program or ""))
    )


def write(path, program: str) -> Optional[str]:
    """Write the check script for a launch of ``program`` at ``path`` → the
    path, or None when the program's CLI declares no start failures (nothing
    to ask), on native Windows (no pane to read), or when it cannot be
    written. Never raises."""
    try:
        from backend import compat, providers

        if compat.IS_WINDOWS:
            return None
        if not providers.resolve(program or "").start_failure_patterns():
            return None
        from backend.config.home_guard import guard

        path = Path(guard(str(path), "start check"))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".%d.tmp" % os.getpid())
        tmp.write_text(script(program), encoding="utf-8")
        os.chmod(tmp, 0o700)
        os.replace(tmp, path)
        return str(path)
    except Exception:  # noqa: BLE001 — the chain then asks nothing
        return None


def main(argv=None) -> int:
    """``python -m backend.providers.start_check PROGRAM`` with the screen on
    stdin → 0 when it shows a start failure, else 1."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        screen = sys.stdin.read()
    except Exception:  # noqa: BLE001
        return 1
    return 0 if found(args[0] if args else "", screen) else 1


if __name__ == "__main__":
    sys.exit(main())
