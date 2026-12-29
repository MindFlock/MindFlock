"""herdr's local socket: one newline-terminated JSON request per connection
(https://herdr.dev/docs/socket-api), and finding or starting the server.

Only the documented surfaces are used: the JSON socket for commands and
``herdr terminal session control|observe`` for live terminals. The binary
protocol on ``herdr-client.sock`` is herdr's own.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import time
from typing import Any, Dict, Optional, Tuple

from backend.session.winmux.proto import CmdError

__all__ = [
    "MIN_VERSION",
    "HerdrError",
    "binary",
    "call",
    "ensure_server",
    "parse_version",
    "socket_path",
    "version_text",
]

MIN_VERSION = (0, 9, 5)
#: Requests answer in milliseconds; one that does not must not hold the host.
TIMEOUT_S = 5.0
START_TIMEOUT_S = 8.0


class HerdrError(CmdError):
    """A refused request (``code`` is herdr's), or no server (``no_server``).
    A :class:`CmdError`, so a tmux command that hits one fails with its text."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def version_text(v: Tuple[int, ...]) -> str:
    return ".".join(map(str, v))


def parse_version(text: str) -> Tuple[int, ...]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(x) for x in m.groups()) if m else ()


def binary() -> str:
    path = shutil.which("herdr")
    if not path:
        raise HerdrError(
            "no_binary", "herdr is not installed (see https://herdr.dev/docs/install)"
        )
    return path


def socket_path() -> str:
    """The API socket, by herdr's own rules: ``HERDR_SOCKET_PATH``, else the
    named session ``HERDR_SESSION``, else the default session."""
    explicit = os.environ.get("HERDR_SOCKET_PATH")
    if explicit:
        return explicit
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    base = os.path.join(base, "herdr")
    name = os.environ.get("HERDR_SESSION") or "default"
    if name != "default":
        base = os.path.join(base, "sessions", name)
    return os.path.join(base, "herdr.sock")


def connect(timeout: Optional[float] = TIMEOUT_S) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect(socket_path())
    except OSError as e:
        sock.close()
        raise HerdrError("no_server", "herdr is not running (%s)" % e)
    return sock


def send(sock: socket.socket, method: str, params: Dict[str, Any]) -> None:
    line = json.dumps({"id": "mindflock", "method": method, "params": params})
    sock.sendall(line.encode("utf-8") + b"\n")


def call(method: str, **params: Any) -> dict:
    """One request; its ``result``, or :class:`HerdrError`."""
    with connect() as sock:
        try:
            send(sock, method, params)
            with sock.makefile("rb") as f:
                line = f.readline()
            resp = json.loads(line)
        except (OSError, ValueError) as e:
            raise HerdrError("no_answer", "herdr did not answer %s: %s" % (method, e))
    err = resp.get("error")
    if err:
        raise HerdrError(str(err.get("code")), str(err.get("message")))
    return resp.get("result") or {}


def _server_env() -> Dict[str, str]:
    """The environment for a herdr server we start. It is the person's own
    server afterwards, so nothing of MindFlock's (tokens, ports, the engine's
    interpreter) may leak into every pane they open in it."""
    drop = ("MINDFLOCK_", "HERDR_ENV", "HERDR_PANE", "HERDR_TAB", "HERDR_WORKSPACE")
    drop += ("TMUX", "PYTHON", "VIRTUAL_ENV", "UV_", "WINMUX_")
    return {k: v for k, v in os.environ.items() if not k.startswith(drop)}


def ensure_server() -> None:
    """A herdr server that is new enough, started if none is running."""
    try:
        pong = call("ping")
    except HerdrError as e:
        if e.code != "no_server":
            raise
        subprocess.Popen(
            [binary(), "server"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=_server_env(),
            cwd=os.path.expanduser("~"),
            start_new_session=True,
        )
        deadline = time.monotonic() + START_TIMEOUT_S
        while True:
            try:
                pong = call("ping")
                break
            except HerdrError:
                if time.monotonic() > deadline:
                    raise HerdrError(
                        "no_server",
                        "the herdr server did not start (try `herdr server`)",
                    )
                time.sleep(0.05)
    have = parse_version(str(pong.get("version")))
    if have < MIN_VERSION:
        raise HerdrError(
            "too_old",
            "the running herdr server is %s; MindFlock needs %s or newer "
            "(update herdr, then `herdr server stop`)"
            % (pong.get("version"), version_text(MIN_VERSION)),
        )
