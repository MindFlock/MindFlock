#!/usr/bin/env python3
"""Two MindFlock devices on this one machine, linked the way real devices
link, to exercise placement end to end (docs/placement.md).

    uv run --group dev --group web python scripts/placement_pair.py \\
        --run-dir /tmp/pair-run [--keep]

* **laptop** serves on 127.0.0.1:<port>; **mac-mini** on 127.0.0.2:<the
  same port> (discovery probes a device's tailnet address on this server's
  own port). Each is a sealed preview sandbox (scripts/mfpreview: its own
  home, tmux socket, settings, stub ``claude``), so the real ``~/.mindflock``,
  tmux server and ports 9000/8765 are never touched.
* Each sandbox's tailnet (``MINDFLOCK_TAILSCALE_STATUS_FILE``) names itself
  and the other as an online peer, Allow remote control is on in both, and
  each pairs with the other by pasted access token (Settings → Your devices
  → Advanced → Pair by pasted token; the tokens are made up for this run and
  live only in the scratch sandboxes): a real device link (``/api/remote/hello``, the remote marker, the forwarded
  create, file transfers, origin control) — no fakes inside the servers.
* Both have a checkout of the same repository, ``github.com/acme/demo``
  (a local bare repo behind ``url.insteadOf``, so nothing reaches GitHub).

The run, step by step (each prints PASS/FAIL and its evidence):

1. both reports exchanged; the laptop says you sit at it;
2. **Auto picks the other device**: a heavy task from the laptop starts on
   the mac-mini, in the mac-mini's own checkout, and is listed here as
   ``mac-mini::<title>``;
3. **steering a remote session**: a laptop session messages it and reads its
   status (the placement grant), and closing it from there is refused;
4. **live handoff there and back**: a laptop session with an uncommitted
   edit, an untracked file and a secret ``.env`` moves to the mac-mini (same
   tree there, ``.env`` stays), then "Move it back" brings it home intact;
   **4e** puts input in flight during a move (a prompt queued on the source
   and one on the target, keys typed into the source's terminal) and checks
   that neither agent starts, the move stays here, and both prompts wait in
   the source's queue; **4f**/**4g** restart the mac-mini mid-move (once
   the copy is saved there; right after the create) and check that exactly
   one agent runs afterwards, with the work intact; **4h** cancels the move
   on the mac-mini while its copy waits (Cancel move): the move rolls back,
   the copy closes, one agent runs here;
5. **the target dies mid-handoff**: the mac-mini is killed during a move;
   the laptop rolls back and the session is still here, its files intact.

Exit 0 when every step passed. ``--json`` writes the transcript.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from mfpreview.sandbox import (  # noqa: E402
    PreviewError,
    Sandbox,
    _die_with_parent,
    assert_isolated,
    call,
    http_json,
)

REPO_URL = "https://github.com/acme/demo.git"
REPO_KEY = "github.com/acme/demo"
LAPTOP, MINI = "laptop", "mac-mini"
#: placement.SLOW_MS: over this the link costs a device points for Auto.
SLOW_LINK_MS = 300
IPS = {LAPTOP: "127.0.0.1", MINI: "127.0.0.2"}


#: A real device's connections come from its own tailnet address, which is how
#: the other side knows it (core.remote_origin.caller). On loopback Linux
#: would send them all from 127.0.0.1: use the device's own address instead.
OWN_ADDRESS = """
import socket
_connect = socket.socket.connect
def connect(self, address, _ip=%r, _port=%d):
    if (self.family == socket.AF_INET and self.type & 0xF == socket.SOCK_STREAM
            and address[0].startswith("127.") and address[1] == _port
            and address[0] != _ip and self.getsockname()[1] == 0):
        self.bind((_ip, 0))
    return _connect(self, address)
socket.socket.connect = connect
"""


def status_doc(me: str, *peers: str) -> dict:
    def node(name):
        return {
            "DNSName": "%s.pair.ts.net." % name,
            "HostName": name,
            "TailscaleIPs": [IPS[name]],
            "Online": True,
            "OS": "linux",
        }

    return {
        "BackendState": "Running",
        "Self": node(me),
        "Peer": {"nodekey:" + p: node(p) for p in peers},
    }


class Device(Sandbox):
    """A preview sandbox playing one device: its address, its tailnet view,
    remote control on, a checkout of the shared repository. ``peers``: the
    other devices' names. ``listen``: the loopback address it serves on
    (default: the one its tailnet entry names; scripts/placement_carried.py
    puts a faulty network between the two)."""

    def __init__(self, name: str, *peers: str, bare: Path, listen="", **kw) -> None:
        super().__init__(scenario="pair", **kw)
        self.name, self.peers, self.bare = name, peers, bare
        self.listen = listen or IPS[name]
        # This scratch device's access token (made up here, never a real one).
        self.token = secrets.token_urlsafe(24)

    @property
    def base_url(self) -> str:
        return "http://%s:%d" % (self.listen, self.port)

    @property
    def checkout(self) -> Path:
        return self.home / "demo"

    def lay_out(self) -> None:
        super().lay_out()
        s = json.loads(self.settings_path.read_text())
        s.setdefault("general", {})["remote_control"] = "on"
        s["general"]["auth_token"] = self.token
        self.settings_path.write_text(json.dumps(s, indent=2))
        (self.scratch / "no-tailnet.json").write_text(
            json.dumps(status_doc(self.name, *self.peers))
        )
        gc = self.scratch / "gitconfig"
        gc.write_text(
            gc.read_text() + '[url "%s"]\n\tinsteadOf = %s\n' % (self.bare, REPO_URL)
        )
        env = dict(os.environ, GIT_CONFIG_GLOBAL=str(gc), GIT_CONFIG_NOSYSTEM="1")
        subprocess.run(
            ["git", "clone", "-q", REPO_URL, str(self.checkout)], check=True, env=env
        )

    def start_at(self, port: int, timeout: float = 120.0) -> None:
        self.acquire()
        try:
            self.port = port
            self.lay_out()
            self.build_env()
            # A verified move waits this long before its final check, so
            # step 4e can put input in flight (core.placement_handoff).
            self.env["MINDFLOCK_HANDOFF_SETTLE_S"] = "6"
            assert_isolated(self.env, self.scratch, self.port)
            self.write_state("starting")
            self._boot(timeout)
            self.write_state("booted")
        except BaseException:
            self.stop()
            raise

    def _boot(self, timeout: float) -> None:
        if self.name == LAPTOP:
            return super()._boot(timeout)
        # 127.0.0.2: run.py's double-launch guard looks at 127.0.0.1:<port>
        # (the laptop), so serve the app directly on this device's address.
        self._log = open(self.log_path, "w")  # noqa: SIM115
        code = OWN_ADDRESS % (
            IPS[self.name],
            self.port,
        ) + "import uvicorn\nfrom backend.web.server import app\n" "uvicorn.run(app, host=%r, port=%d, log_level='warning', loop='asyncio')" % (
            self.listen,
            self.port,
        )
        self.proc = subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=str(self.scratch / "cwd"),
            # run.py exports the port; served directly, say it here, or the
            # server tells its agents the DEFAULT port (a real server's).
            env=dict(
                self.env,
                UVICORN_PORT=str(self.port),
                MINDFLOCK_SERVER_PORT=str(self.port),
            ),
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=_die_with_parent,
        )
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise PreviewError(
                    "%s exited during boot:\n%s" % (self.name, self.log_tail())
                )
            try:
                if isinstance(
                    http_json(self.base_url + "/api/remote/hello", timeout=2), dict
                ):
                    return
            except Exception:  # noqa: BLE001
                time.sleep(0.3)
        raise PreviewError("%s did not answer:\n%s" % (self.name, self.log_tail()))

    def kill(self) -> None:
        """The device dies: SIGKILL, no goodbye."""
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(60)  # stuck in a slow disk's read, it goes late

    def restart(self, timeout: float = 120.0) -> None:
        """MindFlock restarts on this device: the server is killed and
        started again on the same home and port. Its tmux server (the agents)
        lives on, as it does across a real restart."""
        self.kill()
        self._boot(timeout)

    def saved(self, title: str) -> bool:
        """Whether ``title`` is in this device's state.json (what a restart
        brings back)."""
        try:
            data = json.loads((self.mf_home / "state.json").read_text())
            inst = data.get("instances") or []
            if isinstance(inst, str):
                inst = json.loads(inst)
            return any(i.get("title") == title for i in inst)
        except (OSError, ValueError, AttributeError):
            return False

    def agent_running(self, title: str) -> bool:
        """Whether ``title``'s agent tmux session exists on this device."""
        return (
            subprocess.run(
                [
                    "tmux",
                    "-S",
                    str(self.tmux_socket),
                    "has-session",
                    "-t=mindflock_" + title,
                ],
                capture_output=True,
                env={k: v for k, v in os.environ.items() if k != "TMUX"},
            ).returncode
            == 0
        )

    # -- API helpers ----------------------------------------------------------
    def api(self, method: str, path: str, body: Any = None, timeout: float = 60.0):
        return call(self.base_url, method, path, body, timeout)

    def rows(self) -> List[dict]:
        st, body = self.api("GET", "/api/instances")
        return body if isinstance(body, list) else (body or {}).get("instances") or []

    def row(self, title: str) -> Optional[dict]:
        return next((r for r in self.rows() if r.get("title") == title), None)


# --------------------------------------------------------------------------- #
def wait(what: str, fn: Callable[[], Any], timeout: float = 90.0, every: float = 0.5):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = fn()
        if last:
            return last
        time.sleep(every)
    raise TimeoutError("timed out waiting for %s (last: %r)" % (what, last))


def settled(dev: Device, title: str) -> Optional[dict]:
    r = dev.row(title)
    if not r or r.get("status") in ("loading", "starting") or not r.get("path"):
        return None
    if r.get("activity") not in (None, "", "idle", "done", "waiting"):
        return None
    return r


def screen(dev: Device, title: str) -> str:
    """What ``title``'s agent shows now (the stub echoes typed text)."""
    _st, body = dev.api(
        "GET",
        "/api/instances/%s/output?view=screen" % urllib.parse.quote(title, safe=""),
    )
    return json.dumps(body or {})


async def ws_type(url: str, text: str, listen: float = 3.0) -> List[str]:
    """Type ``text`` into a terminal websocket → the control frames back."""
    import websockets

    frames: List[str] = []
    async with websockets.connect(url, open_timeout=15) as ws:
        await ws.send(text.encode())
        end = time.time() + listen
        while time.time() < end:
            try:
                msg = await asyncio.wait_for(ws.recv(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if isinstance(msg, str):
                frames.append(msg)
    return frames


def make_session(dev: Device, title: str, prompt: str) -> dict:
    st, body = dev.api(
        "POST",
        "/api/instances",
        {
            "title": title,
            "repo_path": str(dev.checkout),
            "prompt": prompt,
            "program": "claude",
        },
    )
    if st not in (200, 201, 202):
        raise RuntimeError("create %s on %s: %s %s" % (title, dev.name, st, body))
    # Its first turn ends first, as a person is told to wait for idle: the
    # stub works on the prompt it is started with for a few seconds. Until
    # the tick has read a new session, GET /api/instances lists it with a
    # placeholder activity ("idle", never read), which reads as settled; a
    # move asked then met the real reading, mid-turn (working), and was
    # refused (409 not_at_turn_boundary, once on Linux CI).
    wait(
        "%s's first turn to start on %s" % (title, dev.name),
        lambda: (dev.row(title) or {}).get("activity") == "working",
        120,
        0.25,
    )
    return wait(
        "%s settled on %s" % (title, dev.name), lambda: settled(dev, title), 120
    )


def worktree(dev: Device, title: str, not_: str = "") -> Optional[str]:
    """``title``'s worktree on ``dev`` (``<title>_<hash>`` among the
    checkout's worktrees), skipping ``not_`` — a move keeps the old one."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=str(dev.scratch / "gitconfig"))
    out = subprocess.run(
        ["git", "-C", str(dev.checkout), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        env=env,
    ).stdout
    paths = [ln[9:] for ln in out.splitlines() if ln.startswith("worktree ")]
    hits = [
        p
        for p in paths
        if Path(p).name.startswith(title + "_") and p != not_ and Path(p).is_dir()
    ]
    if not hits:
        # A move by bundle lands in a repository unpacked from the device's
        # inbox, not in its checkout: find the session's folder by its work.
        hits = [
            str(f.parents[1])
            for f in dev.scratch.rglob("notes/todo.md")
            if str(f.parents[1]) != not_ and (f.parents[1] / ".git").exists()
        ]
    hits.sort(key=lambda p: Path(p).stat().st_mtime)
    return hits[-1] if hits else None


def dirty(path: str) -> Dict[str, str]:
    files = {
        "README.md": "# demo\n\nedited, NOT committed\n",
        "notes/todo.md": "- untracked, new\n",
        ".env": "SECRET_TOKEN=never-leaves-this-device\n",
    }
    for rel, text in files.items():
        p = Path(path) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return files


def cancel_on_target(laptop: "Device", mini: "Device", title: str):
    """Move ``title`` to the mac-mini and, while its copy there waits for the
    release, cancel the move on the mac-mini (the person there: Cancel
    move). → ``(ok, evidence)``: the move rolls back, the copy closes, one
    agent runs (here), nothing is lost."""
    make_session(laptop, title, "Rename the helpers")
    wt = worktree(laptop, title)
    files = dirty(wt)
    done: Dict[str, Any] = {}

    def go() -> None:
        st, mv = 0, {}
        for _try in range(10):
            st, mv = laptop.api(
                "POST",
                "/api/instances/%s/handoff" % title,
                {"device": MINI, "wait": True},
                timeout=400,
            )
            if (mv or {}).get("code") not in ("not_at_turn_boundary", "draft"):
                break
            time.sleep(3)
        done["r"] = (st, mv)

    mover = threading.Thread(target=go, daemon=True)
    mover.start()

    def arrived() -> Optional[str]:
        _st, body = laptop.api("GET", "/api/placement/moves")
        for m in (body or {}).get("moves") or []:
            if m.get("title") == title and m.get("state") == "running":
                there = str(m.get("remote_title") or "")
                row = mini.row(there) if there else None
                if row and (row.get("handoff") or {}).get("receiving"):
                    return there
        if "r" in done:
            raise RuntimeError("the move ended early: %r" % (done["r"],))
        return None

    there = wait("the copy arriving there", arrived, 240, every=0.2)
    cst, cbody = mini.api(
        "POST", "/api/instances/%s/handoff/cancel" % urllib.parse.quote(there, safe="")
    )
    mover.join(400)
    st, mv = done.get("r") or (0, {})

    def one_agent() -> Optional[bool]:
        here = laptop.agent_running(title) and laptop.row(title) is not None
        away = mini.agent_running(there) or mini.row(there) is not None
        return True if here and not away else None

    try:
        settled = wait("one agent, here", one_agent, 120)
    except TimeoutError:
        settled = None
    lost = [p for p in files if not Path(wt, p).exists()]
    ok = (
        cst == 200
        and bool((cbody or {}).get("from"))  # it names where the original is
        and (mv or {}).get("state") == "rolled_back"
        and settled is True
        and not lost
    )
    return ok, dict(
        cancel=[cst, cbody],
        move=[
            st,
            (mv or {}).get("state"),
            (mv or {}).get("code"),
            (mv or {}).get("error"),
        ],
        agents={
            "laptop": laptop.agent_running(title),
            "mac-mini": mini.agent_running(there),
        },
        lost=lost,
    )


def restart_mid_move(laptop: "Device", mini: "Device", title: str, early: bool):
    """Move ``title`` to the mac-mini and restart the mac-mini mid-move
    (``early``: as soon as the create answered; else once the copy is saved
    in its state.json). → ``(ok, evidence)`` for :meth:`Report.step`."""
    make_session(laptop, title, "Sort the imports")
    wt = worktree(laptop, title)
    files = dirty(wt)
    done: Dict[str, Any] = {}

    def go() -> None:
        st, mv = 0, {}
        for _try in range(10):
            st, mv = laptop.api(
                "POST",
                "/api/instances/%s/handoff" % title,
                {"device": MINI, "wait": True},
                timeout=400,
            )
            if (mv or {}).get("code") not in ("not_at_turn_boundary", "draft"):
                break
            time.sleep(3)
        done["r"] = (st, mv)

    mover = threading.Thread(target=go, daemon=True)
    mover.start()

    def in_flight() -> Optional[dict]:
        _st, body = laptop.api("GET", "/api/placement/moves")
        for m in (body or {}).get("moves") or []:
            if (
                m.get("title") == title
                and m.get("state") == "running"
                and m.get("remote_title")
            ):
                there = str(m["remote_title"])
                if early or mini.saved(there):
                    return m
        if "r" in done:
            raise RuntimeError("the move ended early: %r" % (done["r"],))
        return None

    there = str(wait("the move in flight", in_flight, 240, every=0.2)["remote_title"])
    t0 = time.time()
    mini.restart()
    back_after = round(time.time() - t0, 1)
    mover.join(400)
    st, mv = done.get("r") or (0, {})
    state = (mv or {}).get("state")

    def one_agent() -> Optional[dict]:
        here = laptop.agent_running(title) and laptop.row(title) is not None
        away = mini.agent_running(there) and mini.row(there) is not None
        if state == "done" and not here and away:
            _st, q = mini.api(
                "GET", "/api/instances/%s/queue" % urllib.parse.quote(there, safe="")
            )
            if not (q or {}).get("items"):  # the brief went to its agent
                return {"lives": "mac-mini"}
        if state == "rolled_back" and here and not away:
            return {"lives": "laptop"}
        return None

    try:
        where = wait("one agent, wherever it lives", one_agent, 120)
    except TimeoutError:
        where = None
    on_mini = (where or {}).get("lives") == "mac-mini"
    survivor = worktree(mini, there, not_=wt) if on_mini else wt
    lost = [
        p
        for p in files
        if not (on_mini and p == ".env")  # a secret never travels
        and (not survivor or not Path(survivor, p).exists())
    ]
    ok = (
        where is not None
        and laptop.agent_running(title) != mini.agent_running(there)
        and not lost
    )
    return ok, dict(
        move=[st, state, (mv or {}).get("code"), (mv or {}).get("error")],
        restarted_in_s=back_after,
        agents={
            "laptop": laptop.agent_running(title),
            "mac-mini": mini.agent_running(there),
        },
        lives=where,
        lost=lost,
    )


def same_files(path: str, files: Dict[str, str], *, secret_here: bool) -> List[str]:
    bad = []
    for rel, text in files.items():
        p = Path(path) / rel
        if rel == ".env":
            if p.exists() != secret_here:
                bad.append(".env %s" % ("missing" if secret_here else "travelled"))
            continue
        if not p.exists() or p.read_text() != text:
            bad.append(rel)
    return bad


# --------------------------------------------------------------------------- #
def shoot(dev: "Device", folder: Path) -> None:
    """Screenshots of ``dev``'s UI with a real second device answering:
    best effort (a missing browser never fails the run)."""
    try:
        from mfpreview import shots
    except Exception as e:  # noqa: BLE001
        print("      (no screenshots: %s)" % e)
        return
    folder.mkdir(parents=True, exist_ok=True)
    heavy = "run the full test suite in demo and fix the flaky ones"
    # What the New dialog asks as the prompt is typed (no folder picked yet).
    st, d = dev.api(
        "POST",
        "/api/placement/decide",
        {"prompt": heavy, "repo_path": "", "general": False, "program": "claude"},
    )
    print("      dialog decide: %s %s" % (st, (d or {}).get("reason")))
    for c in (d or {}).get("candidates") or []:
        print(
            "        %s score=%s blocked=%s %s"
            % (
                c.get("device"),
                c.get("score"),
                c.get("why") or c.get("blocked"),
                [w for _, w in c.get("factors") or []],
            )
        )
    for view, name, clicks, fills in (
        ("new", "new-session-auto.png", (), (("#new-describe-text", heavy),)),
        ("settings/devices", "devices-placement.png", ("#devices-placement h3",), ()),
        ("sky", "sessions-with-the-remote-one.png", (), ()),
    ):
        try:
            got = shots.take(
                dev.base_url,
                view,
                folder / name,
                settle=4.0,
                clicks=clicks,
                fills=fills,
            )
            print(
                "      shot %s -> %s%s"
                % (
                    view,
                    ", ".join(g.get("file", "") for g in got),
                    "".join(" [%s]" % e for g in got for e in g.get("errors") or []),
                )
            )
        except Exception as e:  # noqa: BLE001
            print("      (shot %s failed: %s)" % (view, e))


def _environments():
    """``(pid, [b"NAME=value", ...])`` of every process we may read: /proc,
    or ``ps`` where there is none (macOS)."""
    if os.path.isdir("/proc"):
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                yield pid, open("/proc/%s/environ" % pid, "rb").read().split(b"\0")
            except OSError:
                continue
        return
    out = subprocess.run(["ps", "axeww", "-o", "pid=,command="], capture_output=True)
    for line in out.stdout.splitlines():
        words = line.split()
        if words:
            yield words[0].decode(), words[1:]


def real_ports_seen(devs: List["Device"]) -> List[str]:
    """Processes of these sandboxes told to reach a REAL server's port."""
    homes = [str(d.home).encode() for d in devs]
    bad = []
    for pid, env in _environments():
        if not any(e.startswith(b"HOME=" + h) for e in env for h in homes):
            continue
        for e in env:
            k, _, v = e.partition(b"=")
            if k in (
                b"MINDFLOCK_AGENT_SERVER_PORT",
                b"MINDFLOCK_SERVER_PORT",
                b"UVICORN_PORT",
            ) and v in (b"8765", b"9000"):
                bad.append("%s %s=%s" % (pid, k.decode(), v.decode()))
    return bad


class Run:
    def __init__(self) -> None:
        self.steps: List[dict] = []

    def step(self, name: str, ok: bool, **evidence: Any) -> bool:
        self.steps.append(dict(step=name, ok=bool(ok), **evidence))
        print("%s  %s" % ("PASS" if ok else "FAIL", name))
        for k, v in evidence.items():
            print(
                "      %s: %s" % (k, v if isinstance(v, str) else json.dumps(v)[:400])
            )
        return ok


def seed_repo(shared: Path) -> Path:
    """The one repository every device has a checkout of (a bare repo)."""
    bare = shared / "demo.git"
    seed = shared / "seed"
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for cmd in (
        ["git", "init", "-q", "--bare", "-b", "main", str(bare)],
        ["git", "init", "-q", "-b", "main", str(seed)],
    ):
        subprocess.run(cmd, check=True, env=env)
    (seed / "README.md").write_text("# demo\n")
    (seed / "app.py").write_text("print('hello')\n")
    g = [
        "git",
        "-C",
        str(seed),
        "-c",
        "user.name=seed",
        "-c",
        "user.email=seed@example.invalid",
    ]
    subprocess.run(g + ["add", "-A"], check=True, env=env)
    subprocess.run(g + ["commit", "-q", "-m", "seed"], check=True, env=env)
    subprocess.run(g + ["push", "-q", str(bare), "main"], check=True, env=env)
    return bare


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--run-dir",
        required=True,
        help="where the runs' locks/state live (outside your home)",
    )
    ap.add_argument(
        "--keep", action="store_true", help="leave both servers running at the end"
    )
    ap.add_argument("--json", help="write the transcript here")
    ap.add_argument(
        "--shots",
        help="also screenshot the laptop's New dialog (Auto), its Devices "
        "screen and the session list into this folder (needs Playwright)",
    )
    a = ap.parse_args(argv)
    run_dir = Path(a.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    shared = run_dir / "shared"
    if shared.exists():
        subprocess.run(["rm", "-rf", str(shared)], check=True)
    shared.mkdir()
    bare = seed_repo(shared)

    laptop = Device(
        LAPTOP, MINI, bare=bare, run_dir=run_dir / "laptop", scratch_parent=str(shared)
    )
    mini = Device(
        MINI, LAPTOP, bare=bare, run_dir=run_dir / "mini", scratch_parent=str(shared)
    )
    r = Run()
    try:
        laptop.start()
        mini.start_at(laptop.port)
        print("laptop %s · mac-mini %s" % (laptop.base_url, mini.base_url))
        for d in (laptop, mini):
            d.api(
                "PUT",
                "/api/placement/settings",
                {"seat": "yes" if d is laptop else "no", "label": d.name},
            )

        # Pair them: each pastes the other's token (the real "Pair by pasted
        # token" flow — the server checks it against the device first).
        def paired():
            out = []
            for d, other in ((laptop, mini), (mini, laptop)):
                d.api("POST", "/api/devices/refresh", {})
                st_, body_ = d.api(
                    "POST",
                    "/api/devices/%s/connect" % other.name,
                    {"token": other.token},
                )
                out.append(st_ == 200)
            return all(out)

        wait("the two devices to pair", paired, 120, 2)

        # 1. the exchange ----------------------------------------------------
        def linked():
            for d in (laptop, mini):
                d.api("POST", "/api/devices/refresh", {})
            st, devs = laptop.api("POST", "/api/placement/refresh", {})
            peers = [
                p
                for p in (devs or {}).get("peers", [])
                if p.get("ok") and p.get("report")
            ]
            # The first answers of two servers still booting take a second or
            # more. Auto counts that as a slow link and (rightly) keeps a
            # session here, so wait until the link reads as what it is.
            fast = peers and (peers[0].get("rtt_ms") or 0) <= SLOW_LINK_MS
            return devs if fast and devs.get("active") else None

        devs = wait("the mac-mini's report over a settled link", linked, 120, 2)
        peer = devs["peers"][0]
        r.step(
            "1. reports exchanged over the device link",
            peer["device"] == MINI
            and REPO_KEY in [x["key"] for x in peer["report"].get("repos", [])],
            peer=peer["device"],
            rtt_ms=peer.get("rtt_ms"),
            peer_repos=[x["key"] for x in peer["report"].get("repos", [])],
            peer_agents=[
                x.get("name")
                for x in peer["report"].get("agents", [])
                if x.get("signed_in")
            ],
            laptop_seat=devs["self"].get("seat"),
        )

        # 2. Auto picks the other device -------------------------------------
        prompt = "Run the full test suite and fix what fails"
        st, d = laptop.api(
            "POST",
            "/api/placement/decide",
            {"prompt": prompt, "repo_path": str(laptop.checkout), "program": "claude"},
        )
        st, made = laptop.api(
            "POST",
            "/api/instances",
            {
                "title": "suite",
                "place": "auto",
                "prompt": prompt,
                "repo_path": str(laptop.checkout),
                "program": "claude",
            },
        )
        remote_title = str((made or {}).get("title") or "")
        there = (
            wait("suite on the mac-mini", lambda: settled(mini, "suite"), 120)
            if st == 202
            else None
        )
        r.step(
            "2. Auto placed a new session on the other device",
            d.get("device") == MINI
            and remote_title == MINI + "::suite"
            and there is not None
            and str(there.get("path", "")).startswith(str(mini.scratch)),
            decision=d.get("reason"),
            create_status=st,
            listed_here_as=remote_title,
            placement=(made or {}).get("placement", {}).get("reason"),
            path_there=(there or {}).get("path"),
        )
        listed = wait("the laptop lists it", lambda: laptop.row(MINI + "::suite"), 60)
        r.step(
            "2b. the laptop lists it like its own",
            bool(listed),
            row_status=(listed or {}).get("status"),
        )

        if a.shots:
            shoot(laptop, Path(a.shots))

        # 3. steering it --------------------------------------------------------
        make_session(laptop, "lead", "Coordinate the release")
        st_m, msg = laptop.api(
            "POST",
            "/api/instances/lead/remote-control",
            {
                "target": MINI + "::suite",
                "action": "message",
                "text": "Also run the linter, please.",
            },
        )
        st_s, stat = laptop.api(
            "POST",
            "/api/instances/lead/remote-control",
            {"target": MINI + "::suite", "action": "status"},
        )
        st_c, closed = laptop.api(
            "POST",
            "/api/instances/lead/remote-control",
            {"target": MINI + "::suite", "action": "close"},
        )
        # And the person's way: through the proxy, as the rail does.
        st_p, pane = laptop.api(
            "GET", "/api/instances/%s/output?view=screen" % (MINI + "%3A%3Asuite")
        )
        r.step(
            "3. a remote session is steerable: message + status yes, close no",
            st_m in (200, 201)
            and st_s == 200
            and st_c == 403
            and mini.row("suite") is not None,
            message=[st_m, (msg or {}).get("delivery") or msg],
            status=[st_s, (stat or {}).get("activity")],
            close=[st_c, (closed or {}).get("code")],
            proxy_screen=st_p,
        )

        # 4. live handoff there and back ---------------------------------------
        make_session(laptop, "work", "Write the release notes")
        wt1 = worktree(laptop, "work")
        files = dirty(wt1)
        head_before = subprocess.run(
            ["git", "-C", wt1, "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout.strip()
        for _try in range(10):
            st, mv = laptop.api(
                "POST",
                "/api/instances/work/handoff",
                {"device": MINI, "wait": True},
                timeout=300,
            )
            # Mid-turn, or the brief just typed and not yet taken: a person
            # would wait a moment too.
            if (mv or {}).get("code") not in ("not_at_turn_boundary", "draft"):
                break
            time.sleep(3)  # a person would wait for the turn to end too
        moved = (
            wait("work on the mac-mini", lambda: settled(mini, "work"), 120)
            if (mv or {}).get("state") == "done"
            else None
        )
        wt_there = worktree(mini, "work") if moved else None
        # The agent there was started with its brief held; the release after
        # the close turned its queue on (review #8).
        _qs, q_there = (
            mini.api("GET", "/api/instances/work/queue") if moved else (0, {})
        )
        released = bool((q_there or {}).get("enabled"))
        bad_there = (
            same_files(wt_there, files, secret_here=False)
            if wt_there
            else ["no session there"]
        )
        r.step(
            "4a. handoff to the mac-mini: uncommitted + untracked arrive, the secret stays",
            st == 200
            and moved is not None
            and not bad_there
            and released
            and laptop.row("work") is None,
            released_there=released,
            warning=(mv or {}).get("warning"),
            move=[
                st,
                (mv or {}).get("state"),
                (mv or {}).get("via"),
                (mv or {}).get("code"),
                (mv or {}).get("error"),
            ],
            changed=(mv or {}).get("changed"),
            left_out=(mv or {}).get("left_out"),
            tree=(mv or {}).get("tree"),
            differs_there=bad_there,
            worktree_there=wt_there,
            closed_here=laptop.row("work") is None,
        )
        mid = (mv or {}).get("id", "")
        # The brief there goes in through its queue once the agent is idle;
        # until it has, the session is not at a turn boundary — a person
        # would wait for that too.
        for _try in range(20):
            st, back = laptop.api(
                "POST", "/api/placement/moves/%s/undo" % mid, {}, timeout=300
            )
            if ((back or {}).get("move") or {}).get("code") not in (
                "not_at_turn_boundary",
                "draft",
            ):
                break
            time.sleep(3)
        home = (
            wait("work back on the laptop", lambda: settled(laptop, "work"), 180)
            if st == 200
            else None
        )
        wt_home = worktree(laptop, "work", not_=wt1) if home else None
        bad_home = (
            same_files(wt_home, files, secret_here=False) if wt_home else ["not back"]
        )
        r.step(
            "4b. Move it back: home again, work intact",
            home is not None and not bad_home and mini.row("work") is None,
            undo=[st, (back or {}).get("state") or back],
            differs_home=bad_home,
            branch_head_kept=head_before[:10],
        )
        # The secret never left: the ORIGINAL worktree on the laptop kept it.
        r.step(
            "4c. the .env never travelled (still only in the laptop's first worktree)",
            Path(wt1, ".env").exists()
            and not Path(wt_there or "/nonexistent", ".env").exists()
            and not Path(wt_home or "/nonexistent", ".env").exists(),
            first_worktree=wt1,
            worktree_home_again=wt_home,
        )

        bad = real_ports_seen([laptop, mini])
        r.step(
            "4d. no server, agent or session here was pointed at a real server's port",
            not bad,
            offenders=bad,
        )

        # 4e. input while a move is in flight ----------------------------------
        # A prompt queued on the SOURCE and one on the TARGET, and keys typed
        # into the source's terminal: neither agent may start, nothing is
        # lost, and the person's text is still there to send afterwards.
        make_session(laptop, "work3", "Tidy the docs")
        dirty(worktree(laptop, "work3"))
        done: Dict[str, Any] = {}

        def go() -> None:
            done["r"] = laptop.api(
                "POST",
                "/api/instances/work3/handoff",
                {"device": MINI, "wait": True},
                timeout=300,
            )

        mover = threading.Thread(target=go, daemon=True)
        mover.start()

        def in_flight() -> Optional[dict]:
            _st, body = laptop.api("GET", "/api/placement/moves")
            for m in (body or {}).get("moves") or []:
                if (
                    m.get("title") == "work3"
                    and m.get("state") == "running"
                    and m.get("remote_title")
                ):
                    return m
            if "r" in done:  # refused or over before it got there
                raise RuntimeError("the move ended early: %r" % (done["r"],))
            return None

        flight = wait("the move in flight", in_flight, 180, every=0.2)
        there = str(flight["remote_title"])
        st_src, q_src = laptop.api(
            "POST", "/api/instances/work3/send", {"text": "SOURCE-QUEUED"}
        )
        st_tgt, q_tgt = mini.api(
            "POST",
            "/api/instances/%s/send" % urllib.parse.quote(there, safe=""),
            {"text": "TARGET-QUEUED"},
        )
        frames = asyncio.run(
            ws_type(
                laptop.base_url.replace("http", "ws", 1)
                + "/api/instances/work3/terminal",
                "TYPED-IN-TERMINAL",
            )
        )
        during = screen(laptop, "work3") + screen(mini, there)
        mover.join(300)
        st_mv, mv = done.get("r") or (0, {})
        texts = ("SOURCE-QUEUED", "TARGET-QUEUED")

        def kept() -> Optional[dict]:
            _st, q = laptop.api("GET", "/api/instances/work3/queue")
            queued = " ".join(
                str(i.get("text") or "") for i in (q or {}).get("items") or []
            )
            scr = screen(laptop, "work3")
            if all(t in queued or t in scr for t in texts):
                return {"queued": queued, "sent_after": [t for t in texts if t in scr]}
            return None

        try:
            after = wait("the queued text kept here", kept, 60)
        except TimeoutError:
            after = None
        r.step(
            "4e. input during a move: neither agent starts, nothing is lost",
            st_src == 200
            and (q_src or {}).get("queued") is True
            and st_tgt == 200
            and (q_tgt or {}).get("queued") is True
            and any("being moved" in f for f in frames)
            and not any(t in during for t in texts + ("TYPED-IN-TERMINAL",))
            and (mv or {}).get("state") == "rolled_back"
            and (mv or {}).get("code") == "changed"
            and mini.row(there) is None
            and laptop.row("work3") is not None
            and after is not None
            and "TYPED-IN-TERMINAL" not in screen(laptop, "work3"),
            send_source=[st_src, q_src],
            send_target=[st_tgt, q_tgt],
            terminal=frames[:2],
            typed_during_move=[t for t in texts if t in during],
            move=[
                st_mv,
                (mv or {}).get("state"),
                (mv or {}).get("code"),
                (mv or {}).get("error"),
            ],
            copy_there_closed=mini.row(there) is None,
            kept_here=after,
        )

        # 4f / 4g. the target restarts mid-move ---------------------------
        # 4f: once the copy is saved there (its handoff record and the hold
        # on it are on disk): the restart holds it again, the sender's proof
        # waits for it, and the move goes on. 4g: right after the create,
        # before the copy was saved: the half-made copy is closed there and
        # the session stays here. Either way exactly ONE agent runs
        # afterwards, and the work is intact wherever it lives.
        for step, title4, early in (
            ("4f. the target restarts once the copy is saved", "work4", False),
            ("4g. the target restarts right after the create", "work5", True),
        ):
            ok4, ev4 = restart_mid_move(laptop, mini, title4, early)
            r.step(step + ": one agent afterwards, nothing lost", ok4, **ev4)

        # 4h. a person on the target cancels the move -----------------------
        ok4h, ev4h = cancel_on_target(laptop, mini, "work6")
        r.step(
            "4h. a person on the target cancels the move: it stays here, one agent",
            ok4h,
            **ev4h,
        )

        # 5. the target dies mid-handoff --------------------------------------
        make_session(laptop, "work2", "Refactor the parser")
        wt2 = worktree(laptop, "work2")
        files2 = dirty(wt2)
        st, started = laptop.api(
            "POST", "/api/instances/work2/handoff", {"device": MINI}
        )
        if st != 202:
            raise RuntimeError("the move did not start: %s %s" % (st, started))
        killed_at = ""

        def started_there():
            st_, ms = laptop.api("GET", "/api/placement/moves")
            for m in (ms or {}).get("moves", []):
                if m.get("title") == "work2":
                    steps = [s.get("step", "") for s in m.get("steps", [])]
                    if any(
                        s.startswith("started there") or s.startswith("patch sent")
                        for s in steps
                    ):
                        return steps
                    if m.get("state") in ("done", "rolled_back", "refused"):
                        return steps + [
                            "(finished before the kill: %s)" % m.get("state")
                        ]
            return None

        steps = wait("the move to reach the mac-mini", started_there, 120, 0.05)
        mini.kill()
        killed_at = steps[-1]

        def finished():
            st_, ms = laptop.api("GET", "/api/placement/moves")
            for m in (ms or {}).get("moves", []):
                if m.get("title") == "work2" and m.get("state") in (
                    "done",
                    "rolled_back",
                ):
                    return m
            return None

        fin = wait("the move to finish", finished, 240, 1)
        still = settled(laptop, "work2")
        bad2 = same_files(wt2, files2, secret_here=True)
        st_l, log = laptop.api("GET", "/api/placement/log?limit=5")
        r.step(
            "5. target killed mid-handoff: rolled back, nothing lost here",
            fin.get("state") == "rolled_back" and still is not None and not bad2,
            accepted=st,
            killed_after=killed_at,
            result=[fin.get("state"), fin.get("code"), fin.get("error")],
            cleanup=fin.get("cleanup"),
            still_here=bool(still),
            differs=bad2,
            audit=[x.get("reason") for x in (log or {}).get("rows", [])[:2]],
        )
    except Exception as err:  # noqa: BLE001
        r.step("run", False, error="%s: %s" % (type(err).__name__, err))
        for d in (laptop, mini):
            try:
                print("--- %s log tail ---\n%s" % (d.name, d.log_tail()))
            except Exception:  # noqa: BLE001
                pass
    finally:
        if a.json:
            Path(a.json).write_text(json.dumps(r.steps, indent=2))
        if not a.keep:
            for d in (mini, laptop):
                try:
                    d.stop()
                except Exception:  # noqa: BLE001
                    pass
    ok = bool(r.steps) and all(s["ok"] for s in r.steps)
    print("\n%d/%d steps passed" % (sum(s["ok"] for s in r.steps), len(r.steps)))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
