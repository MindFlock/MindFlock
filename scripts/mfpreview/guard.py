"""A scratch MindFlock ends with the process that started it, however it ends.

A sandbox (:mod:`mfpreview.sandbox`, ``tests/e2e/_server.py``) tears down in
its own ``stop()``: its server's process group, its tmux server (by its own
socket) and its scratch folders. A process that is killed (SIGKILL, a job a
memory reaper stops) never gets there, and tmux, which detaches itself from
whoever started it, lives on with every stub agent in it: one e2e run killed
that way left a 23-process tmux server behind.

:class:`Guard` starts a small process that outlives such a kill: its parent
exits at once, so it belongs to no one's process tree. It holds the read end
of a pipe whose write end only the owner holds. When the owner ends, however
it ends, the pipe closes; if the owner said ``done`` first, its own ``stop()``
did the work and the guard just exits, else the guard does it:

* SIGTERM, then SIGKILL after 5 s, to each process group it was told of
  (:meth:`Guard.watch`: the server, started in a session of its own);
* ``tmux -S <socket> kill-server`` — that socket only, never the default;
* SIGKILL to every process of this user whose environment carries
  ``MFPREVIEW_ID=<id>`` (when given), as ``sandbox.sweep`` does (macOS
  shows ps no environment of its own binaries, /bin/sleep or bash: those
  are reached by their process group or their tmux server instead);
* the folders it was given, removed.

Stdlib only: it runs as a script (``python guard.py <fd> <spec>``).
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable, List, Optional

#: The guard's own PATH, for ps and tmux (the owner's may be gone with it).
SYSTEM_PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"


class Guard:
    """Arm it once the sandbox's socket and folders are known; :meth:`watch`
    each process group it starts; :meth:`done` at the end of its ``stop()``
    (safe twice)."""

    def __init__(
        self,
        socket: Path,
        dirs: Iterable[Path] = (),
        preview_id: str = "",
        tmux: str = "tmux",
    ) -> None:
        r, w = os.pipe()
        spec = json.dumps(
            {
                "socket": str(socket),
                "dirs": [str(d) for d in dirs],
                "id": preview_id,
                "tmux": tmux,
            }
        )
        starter = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), str(r), spec],
            pass_fds=(r,),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env={"PATH": SYSTEM_PATH},
        )
        os.close(r)
        # The starter forks the guard and exits at once; reap it.
        starter.wait(timeout=15)
        self._w: Optional[int] = w

    def watch(self, pgid: int) -> None:
        self._send("pgid %d\n" % int(pgid))

    def done(self) -> None:
        """The owner's own stop() ran: the guard has nothing to do."""
        self._send("done\n")
        w, self._w = self._w, None
        if w is not None:
            try:
                os.close(w)
            except OSError:
                pass

    def _send(self, line: str) -> None:
        if self._w is None:
            return
        try:
            os.write(self._w, line.encode())
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# The guard process
# --------------------------------------------------------------------------- #
def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _end_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.time() + 5
    while time.time() < deadline and _alive(pgid):
        time.sleep(0.1)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except OSError:
        pass


def _kill_tmux(tmux: str, socket: str) -> None:
    if not socket or not os.path.exists(socket):
        return
    subprocess.run(
        [tmux, "-S", socket, "kill-server"],
        env={"PATH": SYSTEM_PATH, "HOME": os.path.dirname(socket)},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=10,
    )


def tagged(preview_id: str, skip: Iterable[int] = ()) -> List[int]:
    """This user's live processes whose environment carries
    ``MFPREVIEW_ID=<preview_id>``."""
    want = "MFPREVIEW_ID=%s" % preview_id
    skip = {os.getpid(), *skip}
    out: List[int] = []
    if os.path.isdir("/proc"):
        for entry in os.listdir("/proc"):
            if not entry.isdigit() or int(entry) in skip:
                continue
            try:
                if os.stat("/proc/" + entry).st_uid != os.getuid():
                    continue
                with open("/proc/%s/environ" % entry, "rb") as f:
                    envs = f.read().split(b"\0")
            except OSError:
                continue
            if want.encode() in envs:
                out.append(int(entry))
        return out
    try:
        ps = subprocess.run(
            ["ps", "-E", "-ww", "-o", "pid=,command=", "-U", str(os.getuid())],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env={"PATH": SYSTEM_PATH},
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return out
    for line in ps.splitlines():
        pid, _, rest = line.strip().partition(" ")
        if pid.isdigit() and int(pid) not in skip and want in rest.split():
            out.append(int(pid))
    return out


def clean(spec: dict, pgids: Iterable[int]) -> None:
    """End what the owner started (the owner is gone)."""
    for pgid in pgids:
        _end_group(pgid)
    _kill_tmux(spec.get("tmux") or "tmux", spec.get("socket") or "")
    if spec.get("id"):
        for pid in tagged(spec["id"]):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    for d in spec.get("dirs") or ():
        shutil.rmtree(d, ignore_errors=True)


def _main(fd: int, spec: dict) -> None:  # pragma: no cover — its own process
    if os.fork() > 0:
        os._exit(0)  # the starter: the guard now belongs to no tree
    pgids: List[int] = []
    done = False
    buf = b""
    while True:
        try:
            chunk = os.read(fd, 4096)
        except InterruptedError:
            continue
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            word, _, arg = line.decode(errors="replace").partition(" ")
            if word == "pgid" and arg.strip().isdigit():
                pgids.append(int(arg))
            elif word == "done":
                done = True
    if not done:
        clean(spec, pgids)
    os._exit(0)


if __name__ == "__main__":  # pragma: no cover
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    _main(int(sys.argv[1]), json.loads(sys.argv[2]))
