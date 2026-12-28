"""One sealed "computer" that runs an INSTALLED MindFlock engine.

A preview sandbox (scripts/mfpreview: its own home, tmux socket, settings,
stub ``claude``, spare port) whose server is not this checkout but the
engine installed into the sandbox with uv, the way install.sh installs it
(``uv tool install`` into ``~/.local/share/uv/tools/mindflock``, with the
sandbox's own ``UV_TOOL_DIR``/``UV_TOOL_BIN_DIR``). It is started as a person
starts it, ``mindflock serve --port <p>``, and updated as a person updates it,
``mindflock update`` run by the installed engine itself
(:meth:`Computer.update`).

What is NOT the real thing: the newest-release lookup (GitHub's API) is
answered locally with ``v1.0.0`` (see :data:`UPDATE_DRIVER`), and the
install repository is the local stand-in (:mod:`update_rehearsal.release`).
Every other line of the update (resolve the commit with ``git ls-remote``,
``uv tool install --force``, ``install.json``, ``POST /api/server/restart``,
the wait for the new build) is the engine's own code.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from mfpreview.sandbox import (  # noqa: E402
    SYSTEM_PATH,
    PreviewError,
    Sandbox,
    _die_with_parent,
    _stop_group,
    assert_isolated,
    http_json,
)

from update_rehearsal import agent_log  # noqa: E402
from update_rehearsal.client import call  # noqa: E402

#: ``mindflock update`` as the installed engine runs it, with one thing
#: answered locally: the newest release (GitHub's API in the real thing).
UPDATE_DRIVER = r"""
import os, sys
from backend.web.core import self_update as su

async def _latest(force=False):
    return os.environ["MFUP_LATEST_TAG"]

su.latest_release_tag = _latest
from backend.cli import main
sys.exit(main(sys.argv[1:]))
"""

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

#: Passed through to uv: the real caches, read-mostly (as
#: tests/integration/test_engine_update_sim.py does). Everything installed
#: goes into the sandbox.
_UV_SHARED: Dict[str, str] = {}


def uv_shared() -> Dict[str, str]:
    if not _UV_SHARED:
        uv = shutil.which("uv") or "uv"
        for key, args in (
            ("UV_CACHE_DIR", ("cache", "dir")),
            ("UV_PYTHON_INSTALL_DIR", ("python", "dir")),
        ):
            _UV_SHARED[key] = subprocess.run(
                [uv, *args], capture_output=True, text=True, check=True
            ).stdout.strip()
    return dict(_UV_SHARED)


class Computer(Sandbox):
    """``name``: how the run calls it. ``release``: what
    :func:`update_rehearsal.release.build` returned. ``ip``: the loopback
    address it serves on (127.0.0.x)."""

    def __init__(
        self,
        name: str,
        release: Dict[str, str],
        run_dir: Path,
        ip: str = "127.0.0.1",
        keep: bool = False,
    ) -> None:
        super().__init__(
            scenario="update-rehearsal",
            scratch_parent=str(run_dir),
            run_dir=run_dir / ("lock-" + name),
            keep=keep,
        )
        self.name, self.rel, self.ip = name, release, ip
        self.tool_dir = Path()
        self.tool_bin = Path()
        #: This computer's access token (made up for the run): every API
        #: call sends it, and a paired computer pastes it.
        self.token = ""
        #: The other computers' names, for its tailnet view.
        self.peers: Dict[str, str] = {}

    # -- paths ----------------------------------------------------------------
    @property
    def base_url(self) -> str:
        return "http://%s:%d" % (self.ip, self.port)

    @property
    def agent_log(self) -> Path:
        return self.scratch / "agent-log.jsonl"

    @property
    def engine_python(self) -> Path:
        return self.tool_dir / "mindflock" / "bin" / "python"

    @property
    def mindflock(self) -> Path:
        return self.tool_bin / "mindflock"

    # -- layout ---------------------------------------------------------------
    def lay_out(self) -> None:
        super().lay_out()
        # A real 0.24 home has no carry.json: the preview writes one so a
        # preview reads as a NEW install, which would hide every rule that
        # 1.0 keeps for people who used 0.24 (core.carry).
        (self.mf_home / "carry.json").unlink()
        self.tool_dir = self.home / ".local" / "share" / "uv" / "tools"
        self.tool_bin = self.home / ".local" / "bin"
        self.tool_bin.mkdir(parents=True, exist_ok=True)
        uv = shutil.which("uv")
        if not uv:
            raise PreviewError("uv is not on PATH")
        os.symlink(os.path.realpath(uv), self.bin_dir / "uv")
        agent_log.install(self.bin_dir, self.agent_log, sys.executable)

    def build_env(self) -> Dict[str, str]:
        env = super().build_env()
        # The engine is the INSTALLED one: never this checkout on PYTHONPATH.
        env.pop("PYTHONPATH", None)
        # Revive-on-start runs as in a real server (the preview turns it off):
        # whether a restart starts an agent by itself is what is checked.
        env.pop("MINDFLOCK_REVIVE_ON_START", None)
        if getattr(self, "gate", False):
            env.pop("MINDFLOCK_AUTH", None)
        env["PATH"] = os.pathsep.join(
            [str(self.bin_dir), str(self.tool_bin), *SYSTEM_PATH]
        )
        env.update(uv_shared())
        env.update(
            {
                "UV_TOOL_DIR": str(self.tool_dir),
                "UV_TOOL_BIN_DIR": str(self.tool_bin),
                "UV_PYTHON_DOWNLOADS": "never",
                "UV_NO_PROGRESS": "1",
                "MINDFLOCK_INSTALL_REPO": self.rel["repo"],
                # Never GitHub: the release lookup is answered locally.
                "MINDFLOCK_UPDATE_REPO": "rehearsal.invalid/none",
                "MINDFLOCK_NONINTERACTIVE": "1",
            }
        )
        self.env = env
        return env

    def prepare(self, port: int, gate: bool = False) -> None:
        """Lock, lay out and check the sandbox (no engine, no server yet).

        Before its first boot, as the first-run setup leaves it: an access
        token, remote control on (a paired computer may pasted-token in),
        and with ``gate`` the access gate on (a phone then needs its
        sign-in; the preview turns the gate off)."""
        self.acquire()
        self.port = port
        self.lay_out()
        self.token = secrets.token_urlsafe(24)
        s = json.loads(self.settings_path.read_text())
        g = s.setdefault("general", {})
        g["remote_control"] = "on"
        g["auth_token"] = self.token
        if gate:
            g["auth_mode"] = "on"
        self.settings_path.write_text(json.dumps(s, indent=2))
        self.settings_path.chmod(0o600)
        (self.scratch / "no-tailnet.json").write_text(json.dumps(self.status_doc()))
        self.gate = gate
        self.build_env()
        assert_isolated(self.env, self.scratch, self.port)
        self.write_state("prepared")

    def status_doc(self) -> dict:
        """This computer's tailnet view: itself and its peers, online."""

        def node(name: str, ip: str) -> dict:
            return {
                "DNSName": "%s.rehearsal.ts.net." % name,
                "HostName": name,
                "TailscaleIPs": [ip],
                "Online": True,
                "OS": "linux",
            }

        return {
            "BackendState": "Running",
            "Self": node(self.name, self.ip),
            "Peer": {"nodekey:" + n: node(n, ip) for n, ip in self.peers.items()},
        }

    def serve_for_phone(self) -> None:
        """Stand in for the person having run ``tailscale serve`` for this
        server (Settings → Your phone's setup): the sandbox's ``tailscale``
        stub answers ``tailscale serve status`` with an entry that fronts
        this computer's port, and fails every other command as before. The
        server stays bound to 127.0.0.1 (local mode)."""
        stub = self.bin_dir / "tailscale"
        stub.write_text(
            "#!/bin/sh\n"
            'if [ "$1 $2" = "serve status" ]; then\n'
            "  echo 'https://%s.rehearsal.ts.net (tailnet only)'\n"
            "  echo '|-- / proxy http://127.0.0.1:%d'\n"
            "  exit 0\n"
            "fi\n"
            'echo "tailscale: not available in the update rehearsal" >&2\n'
            "exit 1\n" % (self.name, self.port)
        )
        stub.chmod(0o755)

    # -- the engine -----------------------------------------------------------
    def run(self, argv: List[str], timeout: float = 600, **extra: str):
        return subprocess.run(
            argv,
            env=dict(self.env, **extra),
            cwd=str(self.scratch / "cwd"),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def install_script(self, tag: str) -> subprocess.CompletedProcess:
        """A first install as a person makes it: ``install.sh`` of ``tag``
        itself, pinned to ``tag``, from the local stand-in repository."""
        script = Path(self.rel["src"]).parent / ("install-%s.sh" % tag)
        if not script.exists():
            from update_rehearsal.release import ROOT, git

            script.write_bytes(git(ROOT, "show", "%s:install.sh" % tag))
        return self.run(
            ["/bin/bash", str(script)],
            MINDFLOCK_INSTALL_REF=tag,
            MINDFLOCK_INSTALL_NO_RESTART="1",
            MINDFLOCK_PORT=str(self.port),
        )

    def update(self, *args: str, latest: str = "v1.0.0") -> subprocess.CompletedProcess:
        """``mindflock update <args>`` by the installed engine, against this
        computer's server (``--port``), with the newest release answered as
        ``latest``."""
        return self.run(
            [
                str(self.engine_python),
                "-c",
                UPDATE_DRIVER,
                "update",
                *args,
                "--port",
                str(self.port),
            ],
            MFUP_LATEST_TAG=latest,
            MINDFLOCK_HOST=self.ip,
        )

    def cli(self, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
        return self.run(
            [str(self.mindflock), *args],
            timeout=timeout,
            MINDFLOCK_HOST=self.ip,
            MINDFLOCK_PORT=str(self.port),
        )

    def install_record(self) -> Dict[str, Any]:
        try:
            return json.loads((self.mf_home / "install.json").read_text())
        except (OSError, ValueError):
            return {}

    # -- the server -----------------------------------------------------------
    def serve(self, timeout: float = 120.0, extra_env: Optional[dict] = None) -> None:
        """``mindflock serve --port <p>`` (must be called from the main
        thread: the server dies with the thread that started it)."""
        if self.proc is not None and self.proc.poll() is None:
            raise PreviewError("%s is already serving" % self.name)
        self._log = open(self.log_path, "a")  # noqa: SIM115
        env = dict(self.env)
        env.update(extra_env or {})
        argv = [str(self.mindflock), "serve", "--port", str(self.port)]
        if self.ip != "127.0.0.1":
            # `mindflock serve` binds 127.0.0.1 only (local mode), and its
            # double-launch guard asks 127.0.0.1:<port>, the other computer.
            # Serve the same app on this computer's own address, and make its
            # outgoing connections come from that address (OWN_ADDRESS), as
            # scripts/placement_pair.py does.
            argv = [
                str(self.engine_python),
                "-c",
                OWN_ADDRESS % (self.ip, self.port)
                + "import uvicorn\nfrom backend.web.server import app\n"
                "uvicorn.run(app, host=%r, port=%d, log_level='warning', loop='asyncio')"
                % (self.ip, self.port),
            ]
            env.update(
                UVICORN_PORT=str(self.port), MINDFLOCK_SERVER_PORT=str(self.port)
            )
        self.proc = subprocess.Popen(
            argv,
            cwd=str(self.scratch / "cwd"),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            preexec_fn=_die_with_parent,
        )
        self.wait_up(timeout)

    def wait_up(self, timeout: float = 120.0) -> Dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise PreviewError(
                    "%s's server exited (code %s):\n%s"
                    % (self.name, self.proc.returncode, self.log_tail())
                )
            try:
                hello = http_json(self.base_url + "/api/remote/hello", timeout=2)
                if isinstance(hello, dict) and hello.get("app") == "mindflock":
                    return hello
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.4)
        raise PreviewError(
            "%s did not answer within %ss:\n%s" % (self.name, timeout, self.log_tail())
        )

    def hello(self) -> Dict[str, Any]:
        try:
            doc = http_json(self.base_url + "/api/remote/hello", timeout=5)
            return doc if isinstance(doc, dict) else {}
        except Exception:  # noqa: BLE001
            return {}

    def stop_server(self) -> str:
        """Stop the server only: tmux (the agents) keeps running."""
        proc, self.proc = self.proc, None
        if proc is None:
            return "not running"
        return _stop_group(proc.pid, proc)

    def kill_server(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait(10)
        self.proc = None

    # -- API ------------------------------------------------------------------
    def api(self, method: str, path: str, body: Any = None, timeout: float = 60.0):
        return call(self.base_url, method, path, body, timeout, token=self.token)

    def get(self, path: str, timeout: float = 60.0) -> Any:
        st, body = self.api("GET", path, timeout=timeout)
        return body if st == 200 else {"_status": st, "_body": body}

    def tmux_sessions(self) -> List[str]:
        r = subprocess.run(
            [self.real_tmux, "-S", str(self.tmux_socket), "list-sessions", "-F", "#S"],
            capture_output=True,
            text=True,
            env={"PATH": os.pathsep.join(SYSTEM_PATH), "HOME": str(self.home)},
        )
        return sorted(r.stdout.split()) if r.returncode == 0 else []

    def agents(self, t0: float) -> Dict[str, List[Dict]]:
        return agent_log.since(self.agent_log, t0)
