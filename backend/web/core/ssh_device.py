"""Add a device over SSH: ``user@host`` → an ordinary remote device.

Another way to add and reach a device (docs/devices.md "Add a device over
SSH"), beside Tailscale discovery and "Reach my devices from anywhere". The
person types an SSH target they can already log in to; MindFlock does the
rest with the SYSTEM ``ssh`` binary, in five visible, resumable steps:

1. **probe** — read-only: OS, arch, python/uv, tmux, git, curl/wget, an
   existing ``mindflock`` and its version, whether a server answers there.
2. **install** — only on a button press that shows the command: the
   documented one-liner (``curl -LsSf …/install.sh | sh``, the same
   ``install.sh`` :mod:`backend.web.core.bootstrap` hands a new computer,
   pinned to THIS device's version). It also updates an older MindFlock.
3. **start** — only on a button press: ``mindflock serve service install
   local --port P`` where the service command supports the platform (Linux
   with a systemd user manager, macOS), else ``mindflock serve local`` in
   the background. Local mode: the server listens on 127.0.0.1 there.
4. **forward** — ``ssh -N -L 127.0.0.1:<spare>:127.0.0.1:<P>``, supervised
   here: restarted with backoff, torn down on remove and on server stop, its
   pid recorded so the next boot adopts it (or cleans it up).
5. **pair** — the EXISTING "Pair by pasted token" path
   (:func:`backend.web.core.remote.connect_device`) over that forward. The
   token is read with ``mindflock token`` over the ssh channel's stdout —
   never an argument, never logged, never shown — and stored where every
   pasted token lives (``remote_devices.json``).

Security, stated plainly (and in the docs):

* Only the system ``ssh``: the person's own ``~/.ssh/config``, agent, keys,
  ``known_hosts`` and ProxyJump. MindFlock never asks for, reads, stores or
  logs a password or a private key. ``BatchMode=yes`` on every call, so ssh
  never prompts; host-key checking is never weakened (no
  ``StrictHostKeyChecking`` option is ever passed). An unknown host key
  fails the step with the exact command to run by hand once (``ssh
  user@host``), where ssh itself shows the key to accept.
* Every argument is an argv list, never a shell string; the target is
  validated first (:func:`parse_target`: no leading ``-``, no whitespace or
  control characters) and passed after ``--``. What runs THERE is a fixed
  script fed on stdin to ``sh -s`` — no value the person typed is in it
  (ports are integers this module formats itself).
* Nothing is installed or started there without the person pressing the
  button that names what will run (:func:`plan` is the dry run). Removing
  stops the forward and unpairs; stopping the server there is a separate
  opt-in; uninstalling there is never done.

The device this makes is an ordinary entry of ``remote._DEVICES`` (key from
its hello, ``via: "ssh"``) — the sidebar, ``<device>::<title>`` rows and the
``/api/devices/<device>/fwd/...`` route treat it like any other.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import time
from typing import Callable, Dict, List, Optional, Tuple

#: The steps, in order (the UI lists them; each is resumable on its own).
STEPS = ("probe", "install", "start", "forward", "pair")

#: The remote MindFlock port when the person doesn't name one (its default).
DEFAULT_REMOTE_PORT = 8765

#: One-shot calls (probe/install/start/token/stop): ssh never prompts, never
#: opens a forwarding from the person's config for a one-off command.
_ONESHOT_OPTS = (
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=10",
    "-o",
    "ClearAllForwardings=yes",
)
#: The forward: its own connection (never a shared ControlMaster, whose
#: forwards outlive the client and could not be torn down by killing it),
#: exits when the forward can't be set up, notices a dead link in ~45 s.
_FORWARD_OPTS = (
    "-N",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=10",
    "-o",
    "ExitOnForwardFailure=yes",
    "-o",
    "ServerAliveInterval=15",
    "-o",
    "ServerAliveCountMax=3",
    "-o",
    "ControlMaster=no",
    "-o",
    "ControlPath=none",
)

#: Restart delays for a forward that died (s); a forward up for
#: :data:`_STABLE_S` starts the ladder over.
BACKOFF_S = (1.0, 2.0, 5.0, 10.0, 30.0, 60.0)
_STABLE_S = 60.0
#: How often the supervisor asks the device's hello through the forward.
_HELLO_EVERY_S = 10.0
#: How long the forward step waits for the device to answer through it.
_FORWARD_WAIT_S = 15.0
#: Budgets for the one-shot calls (an install downloads uv, Python, the app).
_TIMEOUT_S = {
    "probe": 45.0,
    "install": 900.0,
    "start": 90.0,
    "token": 30.0,
    "stop": 45.0,
}
#: How much remote output a step keeps (its tail).
_OUTPUT_KEEP = 6000

_USER = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}"
#: An ssh config alias, a DNS name, an IPv4 or a bare IPv6 address.
_HOST = r"[A-Za-z0-9_][A-Za-z0-9._:-]{0,252}"
_TARGET = re.compile(r"^(?:%s@)?%s$" % (_USER, _HOST))
_TOKEN = re.compile(r"^[A-Za-z0-9._~+/=-]{8,512}$")
_REPO = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_REF = re.compile(r"^(?:v\d+\.\d+\.\d+|main)$")


class TargetError(ValueError):
    """The SSH target (or a port) is not one this module will hand to ssh."""


class Busy(RuntimeError):
    """A step already runs for this device."""


class NotFound(KeyError):
    """No device added over SSH under this id."""


# --------------------------------------------------------------------------- #
# Validation and argv
# --------------------------------------------------------------------------- #
def parse_target(raw: object) -> str:
    """The SSH target as ssh will get it, or :class:`TargetError`.

    ``[user@]host`` where host is an ssh config alias, a DNS name or an IP
    address. Surrounding whitespace is dropped (a paste); anything else that
    is not in the allowed characters — whitespace or control characters
    inside, a leading ``-`` (an option to ssh), ``/``, quotes, ``;`` — is
    refused before it gets anywhere near ssh."""
    if not isinstance(raw, str):
        raise TargetError("type an SSH target like user@host")
    s = raw.strip(" \t")
    if not s:
        raise TargetError("type an SSH target like user@host")
    if s.startswith("-"):
        raise TargetError("an SSH target can't start with '-'")
    if any(ord(c) < 0x20 or ord(c) == 0x7F or c.isspace() for c in s):
        raise TargetError("an SSH target can't contain spaces or control characters")
    if len(s) > 320 or not _TARGET.match(s):
        raise TargetError(
            "not an SSH target: use user@host, a host name, an IP address or a "
            "Host alias from your ~/.ssh/config"
        )
    return s


def parse_port(raw: object, default: Optional[int], what: str) -> Optional[int]:
    """An optional TCP port (int 1–65535), else :class:`TargetError`."""
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise TargetError("%s must be a port number" % what)
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        raise TargetError("%s must be a port number" % what) from None
    if not 1 <= n <= 65535:
        raise TargetError("%s must be between 1 and 65535" % what)
    return n


def ssh_binary() -> Optional[str]:
    """The system ``ssh`` on PATH (None: not installed)."""
    return shutil.which("ssh")


def _port_opts(ssh_port: Optional[int]) -> List[str]:
    return ["-p", str(int(ssh_port))] if ssh_port else []


def remote_argv(
    target: str, ssh_port: Optional[int] = None, ssh: Optional[str] = None
) -> List[str]:
    """``ssh <opts> -- <target> sh -s``: a one-shot call; its script is fed on
    stdin, so nothing the person typed is ever part of a remote command."""
    exe = ssh or ssh_binary() or "ssh"
    return [
        exe,
        *_ONESHOT_OPTS,
        *_port_opts(ssh_port),
        "--",
        parse_target(target),
        "sh",
        "-s",
    ]


def forward_argv(
    target: str,
    local_port: int,
    remote_port: int,
    ssh_port: Optional[int] = None,
    ssh: Optional[str] = None,
) -> List[str]:
    """The supervised forward: this computer's 127.0.0.1:``local_port`` to
    the device's own 127.0.0.1:``remote_port``."""
    exe = ssh or ssh_binary() or "ssh"
    spec = "127.0.0.1:%d:127.0.0.1:%d" % (int(local_port), int(remote_port))
    return [
        exe,
        *_FORWARD_OPTS,
        *_port_opts(ssh_port),
        "-L",
        spec,
        "--",
        parse_target(target),
    ]


def manual_command(target: str, ssh_port: Optional[int] = None) -> str:
    """What to run by hand once (accept a host key, see what ssh says)."""
    return shlex.join(["ssh", *_port_opts(ssh_port), target])


# --------------------------------------------------------------------------- #
# The scripts that run THERE (fixed text; only integers are formatted in)
# --------------------------------------------------------------------------- #
#: Every script starts with this: where install.sh and the usual package
#: managers put binaries, which a non-interactive ssh shell often lacks.
_PATH_LINE = (
    'PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/opt/homebrew/bin:$PATH"; '
    "export PATH"
)


def probe_script(remote_port: int) -> str:
    """Read-only facts, one ``key=value`` per line."""
    port = int(remote_port)
    return "\n".join(
        [
            "# mindflock-ssh: probe",
            _PATH_LINE,
            'echo "os=$(uname -s 2>/dev/null)"',
            'echo "arch=$(uname -m 2>/dev/null)"',
            "if command -v python3 >/dev/null 2>&1; then "
            'echo "python=$(python3 -c \'import sys; print("%d.%d.%d" % sys.version_info[:3])\' 2>/dev/null)"; fi',
            'if command -v uv >/dev/null 2>&1; then echo "uv=$(uv --version 2>/dev/null | head -n 1)"; fi',
            'if command -v tmux >/dev/null 2>&1; then echo "tmux=$(tmux -V 2>/dev/null)"; fi',
            'if command -v git >/dev/null 2>&1; then echo "git=$(git --version 2>/dev/null)"; fi',
            'if command -v curl >/dev/null 2>&1; then echo "curl=yes"; fi',
            'if command -v wget >/dev/null 2>&1; then echo "wget=yes"; fi',
            "if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment "
            '>/dev/null 2>&1; then echo "systemd_user=yes"; fi',
            'if command -v mindflock >/dev/null 2>&1; then echo "mindflock=$(mindflock --version 2>/dev/null | head -n 1)"; fi',
            "if command -v curl >/dev/null 2>&1; then "
            'echo "hello=$(curl -fsS -m 3 http://127.0.0.1:%d/api/remote/hello 2>/dev/null | head -c 4000)"; '
            "elif command -v wget >/dev/null 2>&1; then "
            'echo "hello=$(wget -qO- -T 3 http://127.0.0.1:%d/api/remote/hello 2>/dev/null | head -c 4000)"; fi'
            % (port, port),
            'echo "done=1"',
            "",
        ]
    )


def install_command(version: Optional[str] = None) -> Tuple[str, str]:
    """``(display_line, ref)``: the documented one-liner, pinned to this
    device's version (:func:`backend.web.core.bootstrap.install_ref`)."""
    from backend.web.core import bootstrap as _bootstrap
    from backend.web.core import self_update as _self_update

    ref = _bootstrap.install_ref(version)
    repo = str(_self_update.UPDATE_REPO or "")
    if not _REPO.match(repo) or not _REF.match(ref):
        raise TargetError("this build's install source is not one MindFlock can name")
    url = "https://raw.githubusercontent.com/%s/%s/install.sh" % (repo, ref)
    return url, ref


def install_script(remote_port: int, version: Optional[str] = None) -> str:
    """install.sh as the docs tell a person to run it, unattended."""
    url, ref = install_command(version)
    env = "MINDFLOCK_INSTALL_REF=%s MINDFLOCK_NONINTERACTIVE=1 MINDFLOCK_PORT=%d" % (
        ref,
        int(remote_port),
    )
    return "\n".join(
        [
            "# mindflock-ssh: install",
            _PATH_LINE,
            "if command -v curl >/dev/null 2>&1; then",
            "  curl -LsSf %s | %s sh" % (url, env),
            "elif command -v wget >/dev/null 2>&1; then",
            "  wget -qO- %s | %s sh" % (url, env),
            "else",
            '  echo "neither curl nor wget is installed there" >&2; exit 4',
            "fi",
            "",
        ]
    )


def start_script(remote_port: int, how: str) -> str:
    """Start the server bound to 127.0.0.1 there, then wait for its hello.
    ``how``: ``service`` (the login service; falls back to the background
    start when the service can't be installed) or ``background``."""
    port = int(remote_port)
    bg = (
        'mkdir -p "$HOME/.mindflock/logs"; '
        "if command -v setsid >/dev/null 2>&1; then S=setsid; else S=; fi; "
        "$S nohup mindflock serve local --port %d </dev/null >/dev/null "
        '2>>"$HOME/.mindflock/logs/serve.log" & echo "pid=$!"; echo "started=background"'
        % port
    )
    lines = ["# mindflock-ssh: start", _PATH_LINE]
    if how == "service":
        lines += [
            'if mindflock serve service install local --port %d; then echo "started=service"; else'
            % port,
            '  echo "the login service could not be installed; starting it in the background instead"',
            "  " + bg,
            "fi",
        ]
    else:
        lines.append(bg)
    lines += [
        "i=0",
        "while [ $i -lt 30 ]; do",
        "  if command -v curl >/dev/null 2>&1; then",
        '    curl -fsS -m 2 http://127.0.0.1:%d/api/remote/hello >/dev/null 2>&1 && { echo "up=1"; exit 0; }'
        % port,
        "  elif command -v wget >/dev/null 2>&1; then",
        '    wget -qO- -T 2 http://127.0.0.1:%d/api/remote/hello >/dev/null 2>&1 && { echo "up=1"; exit 0; }'
        % port,
        "  fi",
        "  i=$((i+1)); sleep 1",
        "done",
        'echo "MindFlock did not answer on port %d within 30 s (see ~/.mindflock/logs/serve.log there)" >&2'
        % port,
        "exit 3",
        "",
    ]
    return "\n".join(lines)


#: Reads this device's access token; its stdout is the token or nothing.
TOKEN_SCRIPT = "\n".join(
    ["# mindflock-ssh: token", _PATH_LINE, "mindflock token 2>/dev/null", ""]
)


def stop_script(how: str, pid: int = 0) -> str:
    """Stop the server THIS flow started there (never uninstall anything)."""
    lines = ["# mindflock-ssh: stop", _PATH_LINE]
    if how == "service":
        lines += [
            'if [ "$(uname -s)" = Darwin ]; then',
            '  launchctl bootout "gui/$(id -u)/ai.mindflock.server" && echo "stopped=1"',
            "else",
            '  systemctl --user stop mindflock.service && echo "stopped=1"',
            "fi",
        ]
    elif how == "background" and int(pid) > 0:
        p = int(pid)
        lines += [
            "if ps -p %d -o command= 2>/dev/null | grep -q mindflock; then" % p,
            '  kill %d && echo "stopped=1"' % p,
            "else",
            '  echo "that server (pid %d) is not running any more"; echo "stopped=1"'
            % p,
            "fi",
        ]
    else:
        lines.append('echo "nothing this flow started" >&2; exit 2')
    lines.append("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Running ssh and reading what it said
# --------------------------------------------------------------------------- #
def run_ssh(
    target: str, script: str, *, ssh_port: Optional[int] = None, timeout: float = 60.0
) -> Tuple[int, str, str]:
    """Run ``script`` there through ``sh -s``: ``(rc, stdout, stderr)``.
    rc 127 = no ssh here; 124 = timed out. Never raises on ssh's account."""
    exe = ssh_binary()
    if not exe:
        return 127, "", "ssh is not installed on this computer"
    argv = remote_argv(target, ssh_port, ssh=exe)
    try:
        proc = subprocess.run(
            argv,
            input=script,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=_ssh_env(),
        )
    except subprocess.TimeoutExpired as err:
        out = (
            err.stdout.decode("utf-8", "replace")
            if isinstance(err.stdout, bytes)
            else (err.stdout or "")
        )
        errs = (
            err.stderr.decode("utf-8", "replace")
            if isinstance(err.stderr, bytes)
            else (err.stderr or "")
        )
        return 124, out, errs + "\n(timed out after %d s)" % int(timeout)
    except OSError as err:
        return 127, "", "couldn't run ssh: %s" % err
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _ssh_env() -> Dict[str, str]:
    """ssh's environment: ours, minus anything that would make it prompt in a
    window (askpass) — BatchMode already refuses to prompt; this keeps a
    desktop askpass helper from popping up anyway."""
    env = dict(os.environ)
    for k in ("SSH_ASKPASS", "SSH_ASKPASS_REQUIRE", "DISPLAY_ASKPASS"):
        env.pop(k, None)
    return env


#: ssh's own words → a state, most specific first.
_FAILURES = (
    (
        "host_key_changed",
        (
            "REMOTE HOST IDENTIFICATION HAS CHANGED",
            "Host key for",
            "has changed and you have requested strict checking",
        ),
    ),
    (
        "host_key",
        (
            "Host key verification failed",
            "No ED25519 host key is known",
            "No RSA host key is known",
            "No ECDSA host key is known",
            "authenticity of host",
        ),
    ),
    (
        "auth_failed",
        (
            "Permission denied",
            "Too many authentication failures",
            "no matching host key type",
            "no mutual signature algorithm",
        ),
    ),
    (
        "unreachable",
        (
            "Could not resolve hostname",
            "Name or service not known",
            "Connection refused",
            "Connection timed out",
            "Operation timed out",
            "No route to host",
            "Network is unreachable",
            "Connection closed by",
            "Connection reset",
            "timed out after",
        ),
    ),
)


def classify_failure(
    rc: int, stderr: str, target: str, ssh_port: Optional[int] = None
) -> dict:
    """``{state, text, fix}`` for a failed ssh call — the honest line the UI
    and CLI show, and the exact command to run by hand when that is the fix."""
    err = stderr or ""
    by_hand = manual_command(target, ssh_port)
    if rc == 127 and "ssh is not installed" in err:
        return {
            "state": "no_ssh",
            "text": "ssh isn't installed on this computer — install OpenSSH's client first",
            "fix": "",
        }
    for state, needles in _FAILURES:
        if any(n.lower() in err.lower() for n in needles):
            break
    else:
        state = "unreachable" if rc == 255 or rc == 124 else "failed"
    if state == "host_key":
        return {
            "state": state,
            "text": "%s's host key isn't accepted yet. Run this once in a terminal, check the "
            "key ssh shows you and answer yes — then try again here." % target,
            "fix": by_hand,
        }
    if state == "host_key_changed":
        return {
            "state": state,
            "text": "%s's host key CHANGED since you last connected. That can be an attack; "
            "MindFlock won't connect. Check with whoever runs that computer, then fix "
            "~/.ssh/known_hosts yourself (ssh's message says which line)." % target,
            "fix": by_hand,
        }
    if state == "auth_failed":
        return {
            "state": state,
            "text": "ssh couldn't log in to %s without asking. MindFlock never asks for a "
            "password: load your key into ssh-agent, or set it up so this works in a "
            "terminal without a prompt." % target,
            "fix": by_hand,
        }
    if state == "unreachable":
        return {
            "state": state,
            "text": "can't reach %s over ssh: %s"
            % (target, _last_line(err) or "no answer"),
            "fix": by_hand,
        }
    return {
        "state": "failed",
        "text": _last_line(err) or "ssh exited with %d" % rc,
        "fix": by_hand,
    }


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1][:300] if lines else ""


def _tail(text: str) -> str:
    text = text or ""
    return text[-_OUTPUT_KEEP:]


def parse_facts(out: str) -> dict:
    """The probe's ``key=value`` lines → facts (unknown keys ignored)."""
    keys = {
        "os",
        "arch",
        "python",
        "uv",
        "tmux",
        "git",
        "curl",
        "wget",
        "systemd_user",
        "mindflock",
        "hello",
        "done",
    }
    facts: dict = {}
    for line in (out or "").splitlines():
        k, sep, v = line.partition("=")
        if sep and k in keys:
            facts[k] = v.strip()
    hello = facts.pop("hello", "")
    facts["hello"] = None
    if hello:
        try:
            h = json.loads(hello)
            if isinstance(h, dict) and h.get("app") == "mindflock":
                facts["hello"] = {
                    k: h.get(k)
                    for k in ("version", "device", "host", "remote_control", "auth")
                }
        except ValueError:
            pass
    m = re.search(r"(\d+\.\d+\.\d+)", facts.get("mindflock") or "")
    facts["mindflock_version"] = m.group(1) if m else ""
    return facts


def assess(facts: dict) -> dict:
    """What the probe means: ``{supported, why, installed, running,
    start_how, downloader, update}``."""
    os_name = (facts.get("os") or "").strip()
    supported = os_name in ("Linux", "Darwin")
    why = ""
    if not supported:
        why = (
            "%s isn't supported: adding a computer over SSH works for Linux and macOS "
            "computers (a Windows computer: install MindFlock there yourself)"
            % (os_name or "That system")
        )
    installed = bool(facts.get("mindflock"))
    running = bool(facts.get("hello"))
    if os_name == "Darwin" or facts.get("systemd_user") == "yes":
        how = "service"
    else:
        how = "background"
    from backend import __version__ as ours

    theirs = facts.get("mindflock_version") or ""
    if running and isinstance(facts.get("hello"), dict):
        theirs = str(facts["hello"].get("version") or theirs)
    return {
        "supported": supported,
        "why": why,
        "installed": installed,
        "running": running,
        "start_how": how,
        "downloader": bool(facts.get("curl") or facts.get("wget")),
        "update": bool(installed and theirs and ours and theirs != ours),
        "version": theirs,
    }


# --------------------------------------------------------------------------- #
# The dry run
# --------------------------------------------------------------------------- #
def plan(
    target: str,
    ssh_port: Optional[int] = None,
    remote_port: int = DEFAULT_REMOTE_PORT,
    local_port: int = 0,
    start_how: str = "service",
) -> dict:
    """Every command each step would run, nothing run. ``local_port`` 0 shows
    ``<spare>`` (chosen when the forward starts)."""
    t = parse_target(target)
    one = shlex.join(remote_argv(t, ssh_port, ssh="ssh"))
    url, ref = install_command()
    fwd = forward_argv(t, local_port or 1, remote_port, ssh_port, ssh="ssh")
    fwd_line = shlex.join(fwd)
    if not local_port:
        fwd_line = fwd_line.replace("127.0.0.1:1:", "127.0.0.1:<spare>:")
    return {
        "target": t,
        "ssh_port": ssh_port,
        "remote_port": remote_port,
        "ssh": bool(ssh_binary()),
        "steps": [
            {
                "name": "probe",
                "what": "look around there (read-only): system, tools, MindFlock and whether it runs",
                "changes_remote": False,
                "command": one,
                "script": probe_script(remote_port),
            },
            {
                "name": "install",
                "what": "install (or update) MindFlock there with the documented installer, "
                "pinned to %s" % ref,
                "changes_remote": True,
                "command": one,
                "script": install_script(remote_port),
                "url": url,
            },
            {
                "name": "start",
                "what": "start MindFlock there on 127.0.0.1:%d (%s)"
                % (
                    remote_port,
                    (
                        "as a login service"
                        if start_how == "service"
                        else "in the background"
                    ),
                ),
                "changes_remote": True,
                "command": one,
                "script": start_script(remote_port, start_how),
            },
            {
                "name": "forward",
                "what": "forward a spare port on this computer's 127.0.0.1 to it, kept up here",
                "changes_remote": False,
                "command": fwd_line,
                "script": "",
            },
            {
                "name": "pair",
                "what": "read its access token over ssh (never shown or logged) and pair "
                "through the forward, like a pasted token",
                "changes_remote": False,
                "command": one,
                "script": TOKEN_SCRIPT,
            },
        ],
    }


# --------------------------------------------------------------------------- #
# The store: ssh_devices.json (no secrets in it)
# --------------------------------------------------------------------------- #
def store_path() -> str:
    """``$MINDFLOCK_SSH_DEVICES_FILE`` or ``<config dir>/ssh_devices.json``."""
    override = os.environ.get("MINDFLOCK_SSH_DEVICES_FILE", "").strip()
    if override:
        return override
    from backend.config import config as _config

    return os.path.join(_config.GetConfigDir(), "ssh_devices.json")


def load() -> Dict[str, dict]:
    try:
        with open(store_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    rows = data.get("devices") if isinstance(data, dict) else None
    if not isinstance(rows, dict):
        return {}
    return {str(k): v for k, v in rows.items() if isinstance(v, dict)}


def save(rows: Dict[str, dict]) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "devices": rows}, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _id_for(target: str, ssh_port: Optional[int]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", target.lower()).strip("-") or "device"
    return base + ("-p%d" % ssh_port if ssh_port else "")


def _new_record(target: str, ssh_port: Optional[int], remote_port: int) -> dict:
    return {
        "id": _id_for(target, ssh_port),
        "target": target,
        "ssh_port": ssh_port,
        "remote_port": remote_port,
        "local_port": 0,
        "device": "",
        "added_at": time.time(),
        "facts": {},
        "assess": {},
        "state": "new",
        "text": "",
        "fix": "",
        "next": "probe",
        "steps": {
            s: {"state": "pending", "text": "", "output": "", "at": 0.0} for s in STEPS
        },
        # What THIS flow started there ("" = it was running already / not yet).
        "started": "",
        "remote_pid": 0,
        # The supervised forward: wanted on, and the last process it ran.
        "forward": {"wanted": False, "pid": 0, "argv": []},
    }


# --------------------------------------------------------------------------- #
# The forward supervisor
# --------------------------------------------------------------------------- #
def _cmdline(pid: int) -> Optional[List[str]]:
    """``pid``'s argv (None: can't tell — no /proc and no ps answer)."""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as fh:
            raw = fh.read()
        return [p.decode("utf-8", "replace") for p in raw.split(b"\0") if p]
    except FileNotFoundError:
        if os.path.isdir("/proc/self"):
            return []  # /proc exists and the pid doesn't: gone
    except OSError:
        return None
    try:
        out = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    line = (out.stdout or "").strip()
    return shlex.split(line) if line else []


def _alive(pid: int) -> Optional[bool]:
    """True / False, or None when it can't be told (EPERM)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return None
    return True


def ours(pid: int, argv: List[str]) -> Optional[bool]:
    """Is ``pid`` still the forward we started with ``argv``? True, False
    (gone, or a reused pid running something else), None (can't tell)."""
    if not pid or not argv:
        return False
    alive = _alive(pid)
    if alive is False:
        return False
    cmd = _cmdline(pid)
    if cmd is None or alive is None:
        return None
    if not cmd:
        return False
    if cmd == list(argv):
        return True
    # A script ssh wrapper: the kernel puts its interpreter (and at most one
    # shebang argument) in front of exactly our argv.
    n = len(argv)
    if len(cmd) - n in (1, 2) and cmd[-n:] == list(argv):
        return True
    # ps output loses argv boundaries only in exotic quoting: compare joined.
    return " ".join(cmd) == " ".join(argv)


def spare_port() -> int:
    """A free port on this computer's loopback."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class Forward:
    """One device's ``ssh -N -L`` and its restart ladder.

    ``state``: ``starting`` · ``up`` (the device answers through it) ·
    ``no_server`` (the forward is up, MindFlock doesn't answer there) ·
    ``retrying`` (ssh exited; next try at ``next_at``) · ``stopped``."""

    def __init__(self, dev_id: str):
        self.id = dev_id
        self.proc: Optional[subprocess.Popen] = None
        self.pid = 0
        self.argv: List[str] = []
        self.adopted = False
        self.state = "stopped"
        self.text = ""
        self.fails = 0
        self.next_at = 0.0
        self.up_since = 0.0
        self.last_hello = 0.0
        self.stderr_path = ""

    # -- process -----------------------------------------------------------
    def alive(self) -> bool:
        if self.proc is not None:
            return self.proc.poll() is None
        if self.adopted and self.pid:
            return _alive(self.pid) is not False
        return False

    def spawn(self, argv: List[str], stderr_path: str) -> int:
        self.argv = list(argv)
        self.stderr_path = stderr_path
        os.makedirs(os.path.dirname(stderr_path) or ".", exist_ok=True)
        with open(stderr_path, "ab") as err:
            self.proc = subprocess.Popen(
                self.argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=err,
                start_new_session=True,
                env=_ssh_env(),
            )
        self.pid = self.proc.pid
        self.adopted = False
        self.state = "starting"
        self.up_since = time.time()
        return self.pid

    def adopt(self, pid: int, argv: List[str]) -> None:
        self.proc = None
        self.pid = int(pid)
        self.argv = list(argv)
        self.adopted = True
        self.state = "starting"
        self.up_since = time.time()

    def kill(self, wait_s: float = 3.0) -> None:
        """SIGTERM, then SIGKILL; reaps our own child. Only ever a pid this
        object started or adopted after checking its argv."""
        pid = self.pid
        if not pid:
            return
        if self.adopted and ours(pid, self.argv) is not True:
            self.pid = 0
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                break
            except PermissionError:
                break
            deadline = time.time() + (wait_s if sig == signal.SIGTERM else 1.0)
            while time.time() < deadline:
                if self.proc is not None:
                    if self.proc.poll() is not None:
                        break
                elif _alive(pid) is False:
                    break
                time.sleep(0.05)
            else:
                continue
            break
        if self.proc is not None:
            try:
                self.proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
        self.proc = None
        self.pid = 0

    def stderr_tail(self) -> str:
        if not self.stderr_path:
            return ""
        try:
            with open(self.stderr_path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 2000))
                return fh.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def backoff(self) -> float:
        i = min(self.fails, len(BACKOFF_S)) - 1
        return BACKOFF_S[max(0, i)]


#: id -> Forward (single event loop; no lock).
_FORWARDS: Dict[str, Forward] = {}
#: id -> the running step task.
_TASKS: Dict[str, "asyncio.Task"] = {}
_LOOP: Dict[str, Optional["asyncio.Task"]] = {"task": None}
#: The clock and sleeper the supervisor uses (tests drive them).
_now: Callable[[], float] = time.time


def _log_dir() -> str:
    return os.path.join(os.path.dirname(store_path()) or ".", "logs")


def _stderr_path(dev_id: str) -> str:
    return os.path.join(_log_dir(), "ssh-forward-%s.log" % dev_id)


def _update(dev_id: str, fn: Callable[[dict], None]) -> Optional[dict]:
    rows = load()
    rec = rows.get(dev_id)
    if rec is None:
        return None
    fn(rec)
    rows[dev_id] = rec
    save(rows)
    return rec


def _start_forward(rec: dict, fresh_port: bool = False) -> Forward:
    """Spawn (or respawn) ``rec``'s forward and record its pid."""
    fw = _FORWARDS.get(rec["id"]) or Forward(rec["id"])
    _FORWARDS[rec["id"]] = fw
    port = int(rec.get("local_port") or 0)
    if fresh_port or not port:
        port = spare_port()
    argv = forward_argv(
        rec["target"], port, int(rec["remote_port"]), rec.get("ssh_port")
    )
    pid = fw.spawn(argv, _stderr_path(rec["id"]))

    def _rec(r: dict) -> None:
        r["local_port"] = port
        r["forward"] = {"wanted": True, "pid": pid, "argv": argv}

    _update(rec["id"], _rec)
    rec["local_port"] = port
    rec["forward"] = {"wanted": True, "pid": pid, "argv": argv}
    return fw


def stop_forward(dev_id: str, forget: bool = True) -> None:
    """Kill the forward; ``forget`` also records it as no longer wanted."""
    fw = _FORWARDS.pop(dev_id, None)
    if fw is not None:
        fw.kill()
        fw.state = "stopped"
    else:
        # Not supervised in this process (a crash left it): kill it only if
        # the recorded pid is still exactly that forward.
        rec = load().get(dev_id) or {}
        f = rec.get("forward") or {}
        pid, argv = int(f.get("pid") or 0), list(f.get("argv") or [])
        if pid and ours(pid, argv) is True:
            orphan = Forward(dev_id)
            orphan.adopt(pid, argv)
            orphan.kill()
    if forget:

        def _off(r: dict) -> None:
            r["forward"] = {"wanted": False, "pid": 0, "argv": []}

        _update(dev_id, _off)


def _base(rec: dict) -> str:
    return "http://127.0.0.1:%d" % int(rec.get("local_port") or 0)


async def _hello(base: str, timeout: float = 4.0) -> Optional[dict]:
    """The device's hello through the forward (None: no answer)."""
    from backend.web.core import remote as _remote

    hit = await _remote._probe_peer({"key": "", "base_url": base, "timeout": timeout})
    return hit[1] if hit else None


def _register(rec: dict, hello: dict) -> str:
    """Make (or refresh) ``rec``'s entry in ``remote._DEVICES`` — the same
    record discovery builds, reached ``via: "ssh"``. Returns its key."""
    from backend.web.core import remote as _remote

    key = rec.get("device") or ""
    if not key:
        key = _device_key(str(hello.get("device") or ""), rec)
    dev = _remote._device_state(key)
    host = str(hello.get("host") or "") or rec["target"].split("@")[-1]
    os_name = str((rec.get("facts") or {}).get("os") or "").lower()
    dev.update(
        host=host, os={"darwin": "macOS", "linux": "linux"}.get(os_name, os_name)
    )
    _remote._apply_probe(dev, (_base(rec), hello), _now(), grace=False)
    dev["via"] = "ssh"
    return key


def _device_key(theirs: str, rec: dict) -> str:
    """The device's own key, unless discovery already knows a device by that
    key (the same computer on the tailnet, or another one with that name):
    then ``<key>-ssh``, so the two entries never overwrite each other."""
    from backend.web.core import remote as _remote

    key = re.sub(r"[^a-z0-9-]+", "-", theirs.lower()).strip("-")
    if not key:
        key = (
            re.sub(r"[^a-z0-9-]+", "-", rec["target"].split("@")[-1].lower()).strip("-")
            or "ssh-device"
        )
    taken = set(_remote._DEVICES) | set(getattr(_remote, "_PROBES", {}) or {})
    # Route words under /api/devices/ are never a device key.
    taken |= {"ssh", "anywhere", "refresh"}
    mine = {r.get("device") for r in load().values() if r.get("id") != rec["id"]}
    cand = key
    n = 1
    while (
        (cand in taken and _remote._DEVICES.get(cand, {}).get("via") != "ssh")
        or cand in mine
        or cand in ("ssh", "anywhere", "refresh")
    ):
        cand = "%s-ssh" % key if n == 1 else "%s-ssh%d" % (key, n)
        n += 1
    return cand


async def _tick(fw: Forward, rec: dict) -> None:
    """One supervisor pass for one forward."""
    now = _now()
    if fw.state == "stopped":
        return
    if not fw.alive():
        if fw.state != "retrying":
            fw.fails += 1
            tail = _last_line(fw.stderr_tail())
            cls = classify_failure(
                255, fw.stderr_tail(), rec["target"], rec.get("ssh_port")
            )
            fw.text = (
                cls["text"] if cls["state"] != "failed" else (tail or "ssh exited")
            )
            fw.state = "retrying"
            fw.next_at = now + fw.backoff()
            fw.proc = None
            _mark_device_down(rec)
            return
        if now >= fw.next_at:
            fresh = "Address already in use" in fw.stderr_tail()
            _start_forward(rec, fresh_port=fresh)
        return
    if fw.up_since and now - fw.up_since >= _STABLE_S and fw.state == "up":
        fw.fails = 0
    if now - fw.last_hello >= _HELLO_EVERY_S or fw.state == "starting":
        fw.last_hello = now
        hello = await _hello(_base(rec))
        if hello:
            fw.state, fw.text = "up", ""
            if rec.get("device"):
                _register(rec, hello)
        elif fw.state != "starting" or now - fw.up_since > _FORWARD_WAIT_S:
            fw.state = "no_server"
            fw.text = (
                "the forward is up, but MindFlock doesn't answer on port %d there"
                % int(rec["remote_port"])
            )
            _mark_device_down(rec)


def _mark_device_down(rec: dict) -> None:
    from backend.web.core import remote as _remote

    dev = _remote._DEVICES.get(rec.get("device") or "")
    if dev is not None and dev.get("via") == "ssh":
        _remote._apply_probe(dev, None, _now())


async def supervise_once() -> None:
    """One pass over every supervised forward (the loop calls it each second)."""
    rows = load()
    for dev_id, fw in list(_FORWARDS.items()):
        rec = rows.get(dev_id)
        if rec is None:
            fw.kill()
            _FORWARDS.pop(dev_id, None)
            continue
        try:
            await _tick(fw, rec)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — one device never stops the loop
            pass


async def _loop() -> None:
    while True:
        await supervise_once()
        await asyncio.sleep(1.0)


def _ensure_loop() -> None:
    t = _LOOP.get("task")
    if t is None or t.done():
        try:
            _LOOP["task"] = asyncio.get_running_loop().create_task(_loop())
        except RuntimeError:
            _LOOP["task"] = None


def boot() -> dict:
    """At server start: adopt every wanted forward still running from before
    (its recorded pid is still exactly that ssh), start the ones that died,
    and kill a recorded forward nobody wants any more. ``{adopted, started,
    cleaned}``. "Can't tell" is never "dead": a pid we can't inspect is left
    alone and a fresh forward is not started on top of it."""
    out = {"adopted": [], "started": [], "cleaned": [], "unknown": []}
    for dev_id, rec in load().items():
        f = rec.get("forward") or {}
        pid, argv = int(f.get("pid") or 0), list(f.get("argv") or [])
        verdict = ours(pid, argv) if pid else False
        if not f.get("wanted"):
            if verdict is True:
                orphan = Forward(dev_id)
                orphan.adopt(pid, argv)
                orphan.kill()
                out["cleaned"].append(dev_id)
            continue
        if verdict is True:
            fw = Forward(dev_id)
            fw.adopt(pid, argv)
            fw.stderr_path = _stderr_path(dev_id)
            _FORWARDS[dev_id] = fw
            out["adopted"].append(dev_id)
        elif verdict is None:
            out["unknown"].append(dev_id)
        else:
            _start_forward(rec)
            out["started"].append(dev_id)
    if _FORWARDS:
        _ensure_loop()
    return out


async def shutdown() -> None:
    """At server stop: every forward goes with it (recorded as still wanted,
    so the next boot starts it again)."""
    t = _LOOP.get("task")
    if t is not None:
        t.cancel()
        _LOOP["task"] = None
    for dev_id in list(_FORWARDS):
        stop_forward(dev_id, forget=False)

        def _nopid(r: dict) -> None:
            r["forward"]["pid"] = 0

        _update(dev_id, _nopid)
    for t in list(_TASKS.values()):
        t.cancel()
    _TASKS.clear()


# --------------------------------------------------------------------------- #
# The steps
# --------------------------------------------------------------------------- #
def _step(rec: dict, name: str, state: str, text: str = "", output: str = "") -> None:
    rec["steps"][name] = {
        "state": state,
        "text": text,
        "output": _tail(output),
        "at": _now(),
    }


def _fail(rec: dict, name: str, cls: dict, output: str = "") -> None:
    _step(rec, name, "failed", cls["text"], output)
    rec.update(state=cls["state"], text=cls["text"], fix=cls.get("fix", ""), next=name)


def _advance(rec: dict) -> None:
    """Set ``state``/``text``/``next`` from the probe and the steps done."""
    a = rec.get("assess") or {}
    fw = _FORWARDS.get(rec["id"])
    if rec["steps"]["pair"]["state"] == "ok" and rec.get("device"):
        if fw is not None and fw.state in ("retrying", "no_server"):
            rec.update(
                state="forward_down",
                text=fw.text or "the forward is down — retrying",
                next="",
            )
            return
        rec.update(state="paired", text="connected as %s" % rec["device"], next="")
        return
    if not a:
        rec.update(state="new", text="not checked yet", next="probe")
        return
    if not a.get("supported"):
        rec.update(state="unsupported", text=a.get("why") or "not supported", next="")
        return
    if not a.get("installed"):
        if not a.get("downloader"):
            rec.update(
                state="unsupported",
                text="MindFlock isn't installed there, and neither curl nor wget is — "
                "install one of them there first",
                next="probe",
            )
            return
        rec.update(
            state="needs_install",
            text="MindFlock isn't installed there",
            next="install",
        )
        return
    if not a.get("running"):
        rec.update(
            state="needs_start",
            text="MindFlock %s is installed there but isn't running"
            % (a.get("version") or ""),
            next="start",
        )
        return
    rec.update(
        state="needs_pair", text="MindFlock runs there — connect to it", next="pair"
    )


async def step_probe(rec: dict) -> dict:
    _step(rec, "probe", "running")
    rc, out, err = await asyncio.to_thread(
        run_ssh,
        rec["target"],
        probe_script(rec["remote_port"]),
        ssh_port=rec.get("ssh_port"),
        timeout=_TIMEOUT_S["probe"],
    )
    if rc != 0 or "done=1" not in out:
        _fail(
            rec,
            "probe",
            classify_failure(rc, err, rec["target"], rec.get("ssh_port")),
            err,
        )
        return rec
    facts = parse_facts(out)
    rec["facts"] = facts
    rec["assess"] = assess(facts)
    a = rec["assess"]
    summary = "%s %s · python %s · tmux %s · git %s · MindFlock %s%s" % (
        facts.get("os") or "?",
        facts.get("arch") or "",
        facts.get("python") or "none (install.sh brings its own)",
        "yes" if facts.get("tmux") else "missing",
        "yes" if facts.get("git") else "missing",
        a.get("version") or ("installed" if a.get("installed") else "not installed"),
        " (running)" if a.get("running") else "",
    )
    _step(rec, "probe", "ok", summary, _facts_text(facts))
    rec["fix"] = ""
    _advance(rec)
    return rec


def _facts_text(facts: dict) -> str:
    keys = (
        "os",
        "arch",
        "python",
        "uv",
        "tmux",
        "git",
        "curl",
        "wget",
        "systemd_user",
        "mindflock",
    )
    lines = ["%s: %s" % (k, facts.get(k) or "—") for k in keys]
    h = facts.get("hello")
    lines.append(
        "server: %s"
        % (
            "answers (version %s)" % h.get("version")
            if isinstance(h, dict)
            else "not answering"
        )
    )
    return "\n".join(lines)


async def step_install(rec: dict) -> dict:
    _step(rec, "install", "running", "installing — this can take a few minutes")
    rc, out, err = await asyncio.to_thread(
        run_ssh,
        rec["target"],
        install_script(rec["remote_port"]),
        ssh_port=rec.get("ssh_port"),
        timeout=_TIMEOUT_S["install"],
    )
    both = (out or "") + ("\n" + err if err else "")
    if rc != 0:
        cls = classify_failure(rc, err, rec["target"], rec.get("ssh_port"))
        if cls["state"] == "failed":
            low = both.lower()
            if "python" in low and any(
                w in low
                for w in ("no interpreter", "not found", "unsupported", "no python")
            ):
                cls = {
                    "state": "no_python",
                    "text": "no supported Python there: install.sh couldn't get Python 3.12 — see the output",
                    "fix": cls["fix"],
                }
            else:
                cls = {
                    "state": "install_failed",
                    "text": "the install failed there — its output is below",
                    "fix": cls["fix"],
                }
        _fail(rec, "install", cls, both)
        return rec
    _step(rec, "install", "ok", "installed", both)
    await step_probe(rec)
    return rec


async def step_start(rec: dict) -> dict:
    how = (rec.get("assess") or {}).get("start_how") or "background"
    _step(rec, "start", "running", "starting MindFlock there")
    rc, out, err = await asyncio.to_thread(
        run_ssh,
        rec["target"],
        start_script(rec["remote_port"], how),
        ssh_port=rec.get("ssh_port"),
        timeout=_TIMEOUT_S["start"],
    )
    both = (out or "") + ("\n" + err if err else "")
    m = re.search(r"^started=(service|background)$", out or "", re.M)
    if m:
        rec["started"] = m.group(1)
    p = re.search(r"^pid=(\d+)$", out or "", re.M)
    if p:
        rec["remote_pid"] = int(p.group(1))
    if rc != 0:
        cls = classify_failure(rc, err, rec["target"], rec.get("ssh_port"))
        if cls["state"] == "failed":
            cls = {
                "state": "start_failed",
                "text": "MindFlock didn't start there — its output is below",
                "fix": cls["fix"],
            }
        _fail(rec, "start", cls, both)
        return rec
    _step(rec, "start", "ok", "running there (%s)" % (rec.get("started") or how), both)
    await step_probe(rec)
    return rec


async def step_forward(rec: dict) -> dict:
    _step(rec, "forward", "running", "opening the forward")
    fw = _start_forward(rec)
    _ensure_loop()
    deadline = _now() + _FORWARD_WAIT_S
    hello = None
    while _now() < deadline:
        if not fw.alive():
            break
        hello = await _hello(_base(rec), timeout=2.0)
        if hello:
            break
        await asyncio.sleep(0.5)
    if hello:
        fw.state, fw.text, fw.last_hello = "up", "", _now()
        _step(
            rec,
            "forward",
            "ok",
            "127.0.0.1:%d here → 127.0.0.1:%d there"
            % (rec["local_port"], rec["remote_port"]),
        )
        return rec
    tail = fw.stderr_tail()
    if not fw.alive():
        cls = classify_failure(255, tail, rec["target"], rec.get("ssh_port"))
        if cls["state"] == "failed":
            cls = {
                "state": "forward_down",
                "text": "the forward closed: %s" % (_last_line(tail) or "ssh exited"),
                "fix": cls["fix"],
            }
        stop_forward(rec["id"])
        _fail(rec, "forward", cls, tail)
        return rec
    stop_forward(rec["id"])
    _fail(
        rec,
        "forward",
        {
            "state": "needs_start",
            "text": "the forward works, but MindFlock doesn't answer on port %d there — start it"
            % rec["remote_port"],
            "fix": "",
        },
        tail,
    )
    rec["next"] = "start"
    return rec


async def step_pair(rec: dict) -> dict:
    from backend.web.core import remote as _remote

    fw = _FORWARDS.get(rec["id"])
    if fw is None or not fw.alive():
        await step_forward(rec)
        if rec["steps"]["forward"]["state"] != "ok":
            return rec
    _step(rec, "pair", "running", "pairing")
    hello = await _hello(_base(rec))
    if not hello:
        _fail(
            rec,
            "pair",
            {
                "state": "forward_down",
                "text": "no answer through the forward",
                "fix": "",
            },
        )
        return rec
    rc, out, err = await asyncio.to_thread(
        run_ssh,
        rec["target"],
        TOKEN_SCRIPT,
        ssh_port=rec.get("ssh_port"),
        timeout=_TIMEOUT_S["token"],
    )
    if rc == 255:
        _fail(
            rec, "pair", classify_failure(rc, err, rec["target"], rec.get("ssh_port"))
        )
        return rec
    token = (out or "").strip().splitlines()[0].strip() if (out or "").strip() else ""
    if token and not _TOKEN.match(token):
        token = ""  # not a token: never send something else as one
    out = ""  # the token never goes anywhere but connect_device
    key = _register(rec, hello)
    ok, why = await _remote.connect_device(key, token)
    token = ""
    if not ok:
        if "remote control is off" in why:
            cls = {
                "state": "remote_control_off",
                "text": "Remote control is off on %s. Turn it on THERE (Settings → Your computers "
                "→ Advanced → Allow remote control — you can open its MindFlock at %s from "
                "this computer), then press Connect again."
                % (rec["target"], _base(rec)),
                "fix": "",
            }
        elif "invalid token" in why:
            cls = {
                "state": "pair_failed",
                "text": "the computer refused its own access token (it may have just been "
                "replaced) — press Connect again",
                "fix": "",
            }
        else:
            cls = {
                "state": "pair_failed",
                "text": "pairing failed: %s" % why,
                "fix": "",
            }
        _remote._DEVICES.pop(key, None)
        _fail(rec, "pair", cls)
        return rec
    rec["device"] = key
    _register(rec, hello)
    _step(rec, "pair", "ok", "paired as %s" % key)
    rec.update(fix="")
    _advance(rec)
    return rec


_RUNNERS = {
    "probe": step_probe,
    "install": step_install,
    "start": step_start,
    "forward": step_forward,
    "pair": step_pair,
}


async def _run(dev_id: str, name: str) -> dict:
    rec = load().get(dev_id)
    if rec is None:
        raise NotFound(dev_id)
    try:
        rec = await _RUNNERS[name](rec)
    except asyncio.CancelledError:
        raise
    except Exception as err:  # noqa: BLE001 — a step never leaves "running" behind
        _step(rec, name, "failed", "unexpected error: %s" % err)
        rec.update(state="failed", text="unexpected error: %s" % err, next=name)
    rows = load()
    if dev_id in rows:
        # Keep what the supervisor recorded meanwhile (port, pid).
        rec["forward"] = rows[dev_id].get("forward", rec.get("forward"))
        rec["local_port"] = rows[dev_id].get("local_port", rec.get("local_port"))
        rows[dev_id] = rec
        save(rows)
    return rec


def start_step(dev_id: str, name: str) -> dict:
    """Run step ``name`` for ``dev_id`` in the background; the record (state
    ``running`` for that step) comes back at once. :class:`Busy` while a step
    runs, :class:`NotFound`, ``ValueError`` for an unknown step."""
    if name not in _RUNNERS:
        raise ValueError("unknown step %r (one of %s)" % (name, ", ".join(STEPS)))
    rows = load()
    rec = rows.get(dev_id)
    if rec is None:
        raise NotFound(dev_id)
    t = _TASKS.get(dev_id)
    if t is not None and not t.done():
        raise Busy(dev_id)
    _step(rec, name, "running")
    rows[dev_id] = rec
    save(rows)
    task = asyncio.get_running_loop().create_task(_run(dev_id, name))
    _TASKS[dev_id] = task
    task.add_done_callback(
        lambda _t, i=dev_id: _TASKS.pop(i, None) if _TASKS.get(i) is _t else None
    )
    return public(rec)


def add(target: object, ssh_port: object = None, remote_port: object = None) -> dict:
    """Record a new device (nothing runs there yet). Re-adding the same
    target returns the existing record."""
    t = parse_target(target)
    sp = parse_port(ssh_port, None, "the SSH port")
    rp = parse_port(remote_port, DEFAULT_REMOTE_PORT, "the MindFlock port")
    rows = load()
    rec = _new_record(t, sp, rp or DEFAULT_REMOTE_PORT)
    if rec["id"] in rows:
        return public(rows[rec["id"]])
    rows[rec["id"]] = rec
    save(rows)
    return public(rec)


async def remove(dev_id: str, stop_server: bool = False) -> dict:
    """Stop the forward and unpair (the token goes too). ``stop_server`` also
    stops the server THIS flow started there; nothing is ever uninstalled.
    ``{removed, stopped, text}``."""
    from backend.web.core import remote as _remote

    rec = load().get(dev_id)
    if rec is None:
        raise NotFound(dev_id)
    t = _TASKS.pop(dev_id, None)
    if t is not None:
        t.cancel()
    stopped, text = False, ""
    if stop_server:
        how = rec.get("started") or ""
        if not how:
            text = "MindFlock was already running there before; it was left running"
        else:
            rc, out, err = await asyncio.to_thread(
                run_ssh,
                rec["target"],
                stop_script(how, int(rec.get("remote_pid") or 0)),
                ssh_port=rec.get("ssh_port"),
                timeout=_TIMEOUT_S["stop"],
            )
            stopped = rc == 0 and "stopped=1" in out
            text = (
                "stopped MindFlock there"
                if stopped
                else (
                    "couldn't stop it there: %s"
                    % (_last_line(err) or _last_line(out) or "ssh exited %d" % rc)
                )
            )
    stop_forward(dev_id, forget=True)
    key = rec.get("device") or ""
    if key:
        dev = _remote._DEVICES.get(key)
        if dev is None or dev.get("via") == "ssh":
            _remote.forget_device(key)
            _remote._DEVICES.pop(key, None)
    rows = load()
    rows.pop(dev_id, None)
    save(rows)
    try:
        os.unlink(_stderr_path(dev_id))
    except OSError:
        pass
    return {"removed": True, "stopped": stopped, "text": text}


# --------------------------------------------------------------------------- #
# What the routes and the CLI read
# --------------------------------------------------------------------------- #
def public(rec: dict) -> dict:
    """A record as the API shows it: no pid/argv internals, the live forward
    state folded in. Never a token (none is ever in the record)."""
    fw = _FORWARDS.get(rec["id"])
    t = _TASKS.get(rec["id"])
    running = next(
        (s for s in STEPS if rec["steps"].get(s, {}).get("state") == "running"), ""
    )
    if running and (t is None or t.done()):
        running = ""  # a step from a server that stopped mid-way
    out = {
        k: rec.get(k)
        for k in (
            "id",
            "target",
            "ssh_port",
            "remote_port",
            "local_port",
            "device",
            "added_at",
            "facts",
            "assess",
            "state",
            "text",
            "fix",
            "next",
            "steps",
            "started",
        )
    }
    out["running"] = running
    out["forward"] = {
        "state": (
            fw.state
            if fw is not None
            else ("wanted" if (rec.get("forward") or {}).get("wanted") else "stopped")
        ),
        "text": fw.text if fw is not None else "",
        "retry_in": (
            max(0, int(fw.next_at - _now()))
            if fw is not None and fw.state == "retrying"
            else 0
        ),
        "adopted": bool(fw.adopted) if fw is not None else False,
        "local": "127.0.0.1:%d" % rec["local_port"] if rec.get("local_port") else "",
    }
    if (
        fw is not None
        and rec.get("state") == "paired"
        and fw.state in ("retrying", "no_server")
    ):
        out["state"] = "forward_down"
        out["text"] = (fw.text or "the forward is down") + (
            " — retrying in %d s" % out["forward"]["retry_in"]
            if fw.state == "retrying"
            else ""
        )
    return out


def status() -> dict:
    """``GET /api/devices/ssh``."""
    rows = load()
    return {
        "ssh": bool(ssh_binary()),
        "devices": [
            public(r)
            for r in sorted(rows.values(), key=lambda r: r.get("added_at") or 0)
        ],
    }


def get(dev_id: str) -> dict:
    rec = load().get(dev_id)
    if rec is None:
        raise NotFound(dev_id)
    return public(rec)
