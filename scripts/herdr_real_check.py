#!/usr/bin/env python3
"""What only a real herdr can show (docs/herdr.md). Needs herdr 0.9.5 or newer
on ``PATH``; nothing else is installed or signed in to.

    uv run --group dev --group web python scripts/herdr_real_check.py [--keep]

Everything runs in a scratch folder: its own MindFlock home, its own herdr
server (``HOME``, ``XDG_*`` and ``HERDR_SOCKET_PATH`` point there), its own
session host. The real ``~/.mindflock``, your own herdr server and its saved
layout, your tmux server and ports 9000/8765 are never touched. No agent CLI
runs: the "agents" are ``sh``.

Each step prints PASS / FAIL and its evidence:

1. the herdr on PATH is new enough;
2. ``tests/unit/test_herdr_host.py`` against it (``MINDFLOCK_TEST_HERDR``):
   spaces and tabs, the screen, typing and pastes, sizes, the wheel, another
   controller taking the pane, a pane ending with its program, the host
   outliving itself and being replaced, uninstall, the copy-mode guard;
3. an agent's program gets none of herdr's per-pane variables, its shell
   tab does (so herdr's agent integrations cannot resume a MindFlock agent);
4. ``kill-session`` (sleep's, close's and a move's stop) really ends the
   program in the pane;
5. the pane focused in an open herdr window reads as an outside client
   (``list-clients``, ``session_attached``) and stops reading so; with no
   window open it never does;
6. herdr unresponsive (its server stopped with SIGSTOP): ``kill-session``
   fails with "herdr did not close", the session still reads as running,
   and once herdr answers again (SIGCONT) the host closes it by itself;
7. herdr restarted: the session reads as gone, its place comes back as a
   shell, and starting it again reuses that place;
8. herdr saved no session environment to disk (a canary passed with ``-e``
   is nowhere in herdr's files).

Left to a person (needs a real agent CLI with herdr's integration): see the
end of the output.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import pty
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import uuid
from pathlib import Path
from typing import Callable, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RESULTS: List[bool] = []


def report(step: str, ok: bool, evidence: str) -> None:
    RESULTS.append(ok)
    print("%s  %s\n      %s" % ("PASS" if ok else "FAIL", step, evidence), flush=True)


def until(fn: Callable[[], object], timeout: float = 15.0) -> object:
    end = time.monotonic() + timeout
    while True:
        got = fn()
        if got or time.monotonic() > end:
            return got
        time.sleep(0.1)


def open_window(herdr: str):
    """A real herdr window on a terminal of its own → ``(process, tty)``."""
    ours, theirs = pty.openpty()
    fcntl.ioctl(ours, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
    env = dict(os.environ, TERM="xterm-256color")
    proc = subprocess.Popen(
        [herdr],
        env=env,
        stdin=theirs,
        stdout=theirs,
        stderr=theirs,
        start_new_session=True,
    )
    os.close(theirs)

    def drain():
        try:
            while os.read(ours, 65536):
                pass
        except OSError:
            pass

    threading.Thread(target=drain, daemon=True).start()
    return proc, ours


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--keep", action="store_true", help="keep the scratch folder")
    args = ap.parse_args()
    herdr = shutil.which("herdr")
    if not herdr:
        print("herdr is not on PATH (https://herdr.dev/docs/install)")
        return 2
    # Short: a Unix socket's path is limited.
    root = Path(tempfile.mkdtemp(prefix="mfhr", dir="/tmp"))
    home, cfg = root / "home", root / "cfg"
    for d in (home, cfg / "herdr", root / "state", root / "data", root / "work"):
        d.mkdir(parents=True, exist_ok=True)
    (cfg / "herdr" / "config.toml").write_text(
        "[session]\nresume_agents_on_restore = false\n"
    )
    sock = str(cfg / "herdr" / "herdr.sock")
    for k in [k for k in os.environ if k.startswith(("HERDR_", "TMUX"))]:
        del os.environ[k]
    os.environ.update(
        MINDFLOCK_MULTIPLEXER="herdr",
        MINDFLOCK_HOME=str(root / "mf"),
        XDG_CONFIG_HOME=str(cfg),
        XDG_STATE_HOME=str(root / "state"),
        XDG_DATA_HOME=str(root / "data"),
        HERDR_SOCKET_PATH=sock,
        MINDFLOCK_AUTH="0",
    )
    server_env = {**os.environ, "HOME": str(home)}
    server: Optional[subprocess.Popen] = None

    def start_server() -> subprocess.Popen:
        p = subprocess.Popen(
            [herdr, "server"],
            env=server_env,
            cwd=str(home),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        until(lambda: os.path.exists(sock))
        return p

    try:
        from backend.session import mux
        from backend.session.herdr import api
        from backend.session.winmux import client
        from backend.web.core import sleep as _sleep

        def tmux(*a: str) -> subprocess.CompletedProcess:
            return mux.run(["tmux", *a], capture_output=True, text=True, timeout=30)

        def screen(name: str) -> str:
            return tmux("capture-pane", "-p", "-t", "=%s:" % name).stdout

        def new(command: str, name: str = "", *extra: str) -> str:
            name = name or "mindflock_r" + uuid.uuid4().hex[:6]
            r = tmux(
                "new-session",
                "-d",
                "-s",
                name,
                "-c",
                str(root / "work"),
                *extra,
                command,
            )
            if r.returncode != 0:
                raise RuntimeError("new-session %s: %s" % (name, r.stderr.strip()))
            return name

        def saved(name: str) -> dict:
            path = Path(os.environ["MINDFLOCK_HOME"]) / "run" / "herdr.json"
            doc = json.loads(path.read_text())
            return next(d for d in doc["sessions"] if d["name"] == name)

        def restart_server(p: subprocess.Popen) -> subprocess.Popen:
            subprocess.run(
                [herdr, "server", "stop"],
                env=server_env,
                capture_output=True,
                timeout=30,
            )
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.terminate()
                p.wait(10)
            return start_server()

        # 1
        out = subprocess.run([herdr, "--version"], capture_output=True, text=True)
        ver = api.parse_version(out.stdout)
        report(
            "1. herdr is 0.9.5 or newer",
            ver >= api.MIN_VERSION,
            out.stdout.strip(),
        )

        # 2
        t = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "tests/unit/test_herdr_host.py",
            ],
            cwd=str(ROOT),
            env={
                **os.environ,
                "MINDFLOCK_TEST_HERDR": herdr,
                "MINDFLOCK_AUTH": "0",
            },
            capture_output=True,
            text=True,
        )
        tail = (t.stdout.strip().splitlines() or [""])[-1]
        report("2. the herdr host tests on the real herdr", t.returncode == 0, tail)
        if t.returncode != 0:
            print(t.stdout[-4000:])

        server = start_server()
        api.ensure_server()

        # 3
        probe = (
            "echo vars: $(env | cut -d= -f1 | grep '^HERDR_' | sort | tr '\\n' ' ')"
            " :end; exec sh"
        )
        agent = new(probe)
        shell = new(probe, agent + "_sh")
        until(lambda: ":end" in screen(agent) and ":end" in screen(shell))
        a_vars = [ln for ln in screen(agent).splitlines() if ln.startswith("vars:")]
        s_vars = [ln for ln in screen(shell).splitlines() if ln.startswith("vars:")]
        pane_vars = ("HERDR_ENV", "HERDR_PANE", "HERDR_TAB", "HERDR_WORKSPACE")
        a_clean = bool(a_vars) and not any(v in a_vars[0] for v in pane_vars)
        s_has = bool(s_vars) and any(v in s_vars[0] for v in pane_vars)
        report(
            "3. the agent gets no herdr pane identity; its shell tab does",
            a_clean and s_has,
            "agent %s | shell %s" % (a_vars[:1], s_vars[:1]),
        )

        # 4
        pidfile = root / "work" / "pid"
        victim = new("echo $$ > %s; exec sleep 600" % pidfile)
        until(lambda: pidfile.exists() and pidfile.read_text().strip())
        pid = int(pidfile.read_text())
        r = tmux("kill-session", "-t=" + victim)

        def dead() -> bool:
            try:
                os.kill(pid, 0)
                return False
            except ProcessLookupError:
                return True

        report(
            "4. kill-session ends the program in the pane",
            r.returncode == 0 and bool(until(dead, 5.0)),
            "kill-session rc=%d, pid %d gone=%s" % (r.returncode, pid, dead()),
        )

        # 5
        assert tmux("select-window", "-t", "=%s:" % agent).returncode == 0
        time.sleep(3.2)
        out_none = _sleep._outside_clients(agent)  # no window is open yet
        window, tty = open_window(herdr)
        time.sleep(3.2)
        seen_a = tmux("list-clients", "-t=" + agent, "-F", "#{client_pid}").stdout
        att_s = tmux(
            "display-message", "-p", "-t", "=%s:" % shell, "#{session_attached}"
        )
        out_a = _sleep._outside_clients(agent)
        assert tmux("select-window", "-t", "=%s:" % shell).returncode == 0
        time.sleep(1.2)
        out_a2 = _sleep._outside_clients(agent)
        window.terminate()
        window.wait(10)
        os.close(tty)
        report(
            "5. the pane focused in an open herdr window counts as watched",
            out_none == 0 and seen_a.strip() == "0" and out_a == 1 and out_a2 == 0,
            "no window=%d; window open: list-clients=%r attached(shell, "
            "unfocused)=%r outside: focused=%d then=%d"
            % (out_none, seen_a, att_s.stdout.strip(), out_a, out_a2),
        )

        # 6
        stuck = new("exec sleep 600")
        os.kill(server.pid, signal.SIGSTOP)
        try:
            r = tmux("kill-session", "-t=" + stuck)
            still = tmux("has-session", "-t=" + stuck).returncode == 0
        finally:
            os.kill(server.pid, signal.SIGCONT)
        gone = until(lambda: tmux("has-session", "-t=" + stuck).returncode != 0, 20)
        report(
            "6. a close herdr did not confirm keeps the session, then finishes",
            r.returncode != 0
            and "herdr did not close" in r.stderr
            and still
            and bool(gone),
            "kill rc=%d %r; still listed=%s; closed by itself after SIGCONT=%s"
            % (r.returncode, r.stderr.strip()[:120], still, bool(gone)),
        )

        # 7 (+ the canary for 8)
        canary = "mfcanary" + uuid.uuid4().hex
        keep = new("exec sh", "", "-e", "MF_CANARY=" + canary)
        space = saved(keep)["workspace_id"]
        time.sleep(3)  # herdr saves its layout from time to time
        server = restart_server(server)
        lost = until(lambda: tmux("has-session", "-t=" + keep).returncode != 0, 30)
        again = tmux("new-session", "-d", "-s", keep, "exec sh")
        spaces = [
            p["workspace_id"]
            for p in api.call("pane.list")["panes"]
            if p["workspace_id"] == space
        ]
        report(
            "7. after a herdr restart the session is gone and comes back in its place",
            bool(lost) and again.returncode == 0 and len(spaces) == 1,
            "gone=%s restart rc=%d %r panes in its old space=%d"
            % (bool(lost), again.returncode, again.stderr.strip(), len(spaces)),
        )

        # 8
        hits = []
        for base in (home, cfg / "herdr", root / "state", root / "data"):
            for p in base.rglob("*"):
                try:
                    if p.is_file() and canary.encode() in p.read_bytes():
                        hits.append(str(p))
                except OSError:
                    pass
        report(
            "8. herdr saved no session environment",
            not hits,
            "canary found in: %s" % (hits or "nothing"),
        )
    finally:
        try:
            client.stop_host()
        except Exception:  # noqa: BLE001
            pass
        if server is not None and server.poll() is None:
            subprocess.run(
                [herdr, "server", "stop"], env=server_env, capture_output=True
            )
            try:
                server.wait(10)
            except subprocess.TimeoutExpired:
                server.kill()
        if args.keep:
            print("scratch kept: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)

    print(
        "\nLeft to a person (a real agent CLI with herdr's integration installed):\n"
        "  a. With resume_agents_on_restore = true, start a Claude Code session in\n"
        "     MindFlock (sessions in herdr), restart herdr: herdr must not resume it\n"
        "     (its agent tab comes back as a plain shell, or MindFlock refuses with\n"
        "     'resume_agents_on_restore'); exactly one claude runs afterwards.\n"
        "  b. Move such a session to another computer while herdr updates itself\n"
        "     (or is stopped with SIGSTOP): no claude stays running here once herdr\n"
        "     answers again.\n"
        "  c. Ctrl+F in a full-screen agent with the pane open in your herdr window:\n"
        "     the pane grows tall for a moment and comes back to its size.\n"
        "  d. Show in herdr from a session's menu: your herdr window shows its pane."
    )
    print("\n%d of %d steps passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if RESULTS and all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
