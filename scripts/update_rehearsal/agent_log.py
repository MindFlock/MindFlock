"""The agent log: every start of the stub agent and every byte typed into it.

The preview's stub ``claude`` (scripts/mfpreview/stub_agent.py) is moved to
``claude-stub`` and this wrapper takes its name. A run that the server makes
out of band (``--version``, ``agents``, ``-p``, a subcommand) is logged as a
``probe`` and handed straight to the stub. An interactive run is logged as a
``start``, then the stub runs under a pseudo-terminal that this wrapper sits
in front of, so every chunk of input the agent receives is logged as
``input`` (its length and the first bytes). That is what "nothing started,
nothing sent" is counted from: lines in this file, not the server's word.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

WRAPPER = r"""#!{python}
# MindFlock update rehearsal: agent log wrapper (scripts/update_rehearsal/agent_log.py)
import fcntl, json, os, pty, select, signal, subprocess, sys, termios, time, tty

LOG = {log!r}
REAL = {real!r}
TMUX = {tmux!r}
SUBCOMMANDS = ("auth", "login", "logout", "doctor", "mcp", "update", "config",
               "install", "setup-token", "plugin", "migrate-installer")
args = sys.argv[1:]


def session():
    pane = os.environ.get("TMUX_PANE", "")
    if not pane:
        return ""
    try:
        return subprocess.run([TMUX, "display-message", "-p", "-t", pane, "#S"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def log(kind, **kw):
    rec = dict(t=time.time(), kind=kind, pid=os.getpid(), **kw)
    with open(LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")


probe = (("--version" in args or "-v" in args or "-p" in args or "--print" in args)
         or (args and args[0] in ("agents",) + SUBCOMMANDS))
if probe or not os.isatty(0):
    log("probe", argv=args, session=session())
    os.execv(REAL, [REAL] + args)

NAME = session()
log("start", argv=args, session=NAME)
pid, fd = pty.fork()
if pid == 0:
    os.execv(REAL, [REAL] + args)


def winsize(*_):
    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, fcntl.ioctl(0, termios.TIOCGWINSZ, b"\0" * 8))
        os.kill(pid, signal.SIGWINCH)
    except Exception:
        pass


winsize()
signal.signal(signal.SIGWINCH, winsize)
old = termios.tcgetattr(0)
tty.setraw(0)
try:
    while True:
        try:
            r, _, _ = select.select([0, fd], [], [], 1.0)
        except InterruptedError:
            continue
        if fd in r:
            try:
                data = os.read(fd, 65536)
            except OSError:
                break
            if not data:
                break
            os.write(1, data)
        if 0 in r:
            data = os.read(0, 65536)
            if not data:
                break
            log("input", session=NAME, n=len(data), head=data[:120].decode("utf-8", "replace"))
            os.write(fd, data)
finally:
    termios.tcsetattr(0, termios.TCSAFLUSH, old)
    try:
        _, status = os.waitpid(pid, 0)
        code = os.waitstatus_to_exitcode(status)
    except Exception:
        code = 0
    log("exit", session=NAME, code=code)
sys.exit(code)
"""


def install(bin_dir: Path, log_path: Path, python: str) -> None:
    """Put the wrapper in front of ``bin_dir/claude`` (the preview stub)."""
    stub = bin_dir / "claude"
    real = bin_dir / "claude-stub"
    stub.rename(real)
    stub.write_text(
        WRAPPER.replace("{python}", python)
        .replace("{log!r}", repr(str(log_path)))
        .replace("{real!r}", repr(str(real)))
        .replace("{tmux!r}", repr(str(bin_dir / "tmux")))
    )
    stub.chmod(0o755)
    log_path.touch()


def read(log_path: Path) -> List[Dict]:
    out = []
    try:
        for line in log_path.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def since(log_path: Path, t0: float) -> Dict[str, List[Dict]]:
    """Starts and input (not probes) logged after ``t0``, by kind."""
    got: Dict[str, List[Dict]] = {"start": [], "input": [], "exit": []}
    for rec in read(log_path):
        if rec.get("t", 0) >= t0 and rec.get("kind") in got:
            got[rec["kind"]].append(rec)
    return got
