"""A scratch tmux folder for a test that starts agents in tmux, ended with it.

A test that runs sessions through the engine points ``TMUX_TMPDIR`` at a
folder of its own, so every tmux server it starts (the engine's, at
``<folder>/tmux-<uid>/default``, and any it starts by ``-S``) has its socket
in there. :func:`end` kills each server found there, by its full socket
path (never a bare ``tmux`` that would reach the person's own server), and
removes the folder. A fixture calls it at teardown, which also runs when a
test fails, is interrupted (Ctrl-C) or times out.

A process that is killed outright (SIGKILL, a memory reaper) never reaches its
teardown. One real ``claude`` outlived its test that way for 21 hours. For
that case :class:`ScratchTmux` arms the preview's guard
(``scripts/mfpreview/guard.py``): a small process that outlives its owner and,
when the owner ends without saying ``done``, kills the engine's server, every
process whose environment carries this folder's tag (``MFPREVIEW_ID``), and
removes the folder.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import uuid
from pathlib import Path
from typing import List

from tests import short_tmp

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def sockets(folder) -> List[str]:
    """Every socket under ``folder`` (a tmux server's, each), sorted."""
    out = []
    for dirpath, _dirs, files in os.walk(str(folder)):
        for name in files:
            path = os.path.join(dirpath, name)
            try:
                if stat.S_ISSOCK(os.lstat(path).st_mode):
                    out.append(path)
            except OSError:
                pass
    return sorted(out)


def end(folder) -> List[str]:
    """Kill every tmux server whose socket is under ``folder``, each by its
    full path, then remove the folder → the sockets it found."""
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    found = sockets(folder)
    for sock in found:
        try:
            subprocess.run(
                ["tmux", "-S", sock, "kill-server"],
                env=env,
                capture_output=True,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    shutil.rmtree(str(folder), ignore_errors=True)
    return found


class ScratchTmux:
    """A short folder for ``TMUX_TMPDIR`` (a socket's path must be short),
    a tag for the processes started in it (:meth:`env`), and a guard for a
    run killed outright. :meth:`close` ends it (safe twice)."""

    def __init__(self, prefix: str) -> None:
        self.dir = Path(short_tmp.mkdtemp(prefix))
        self.default_socket = self.dir / ("tmux-%d" % os.getuid()) / "default"
        self.tag = "mftest-" + uuid.uuid4().hex[:12]
        self._guard = None
        try:
            if str(_SCRIPTS) not in sys.path:
                sys.path.insert(0, str(_SCRIPTS))
            from mfpreview.guard import Guard

            self._guard = Guard(
                self.default_socket, dirs=(self.dir,), preview_id=self.tag
            )
        except Exception:  # noqa: BLE001 — the teardown still ends it
            self._guard = None

    def env(self) -> dict:
        """What the test's sessions need: the folder and the tag."""
        return {"TMUX_TMPDIR": str(self.dir), "MFPREVIEW_ID": self.tag}

    def close(self) -> List[str]:
        """End every server in the folder and remove it → the sockets found."""
        found = end(self.dir)
        guard, self._guard = self._guard, None
        if guard is not None:
            guard.done()
        return found
