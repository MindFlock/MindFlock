"""``mindflock serve service install | status | uninstall``: the server as a login service.

Linux: a systemd **user** unit, ``~/.config/systemd/user/mindflock.service``
(the name the desktop launcher already recognises: its bootstrap starts no
server of its own while ``default.target.wants/mindflock.service`` exists).
macOS: a launchd agent, ``~/Library/LaunchAgents/ai.mindflock.server.plist``.
Windows: not built — see :func:`_windows_note`.

What the unit carries, and why:

* ``KillMode=process`` (launchd: ``AbandonProcessGroup``): stopping or
  restarting the service stops the server process only. The agents live in
  tmux, which the server started; with the default ``control-group`` kill mode
  a ``systemctl --user restart`` would take every session down with it.
* A crash-loop brake: ``Restart=on-failure`` after ``RestartSec=10``, at most
  ``StartLimitBurst=5`` starts per ``StartLimitIntervalSec=900`` — then systemd
  gives up and ``status`` says so. A clean exit (``run.py`` finds a server
  already answering on the port and exits 0) is not a failure, so the unit
  never fights another server for the port. launchd has no give-up brake;
  ``ThrottleInterval`` spaces its restarts instead.
* ``MINDFLOCK_SERVICE=1``: the server prints the redacted phone banner to
  stdout (the journal) instead of the one with the access token and its QR —
  no pairing link or token lands in the unit or its logs.

Everything that touches the system goes through one injectable runner, so the
tests drive install/status/uninstall without calling ``systemctl`` or
``launchctl`` for real; the unit text, the plist and the ownership verdict are
pure functions of their inputs.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

#: The systemd unit's name (without ``.service``). The desktop launcher's
#: ``serverGuard`` (electron/launch.js) checks for exactly this one.
UNIT_NAME = "mindflock"
#: The launchd job's label.
LAUNCHD_LABEL = "ai.mindflock.server"
#: Set in the service's environment; the server reads it (``under_service``).
SERVICE_ENV = "MINDFLOCK_SERVICE"
#: The first line of every file this module writes: how ``install`` tells its
#: own unit (safe to rewrite) from a hand-made one (refused without --force).
MARKER = "Written by `mindflock serve service install`"

DEFAULT_PORT = 8765
RESTART_SEC = 10
START_LIMIT_BURST = 5
START_LIMIT_INTERVAL_SEC = 900

#: Where the desktop app's bootstrap sends a server's stdout (electron/main.js
#: WSL_SERVER_LOG): a server writing there was started by the desktop app.
DESKTOP_SERVER_LOG = "desktop-server.log"

Runner = Callable[[Sequence[str]], Tuple[int, str]]


def under_service() -> bool:
    """Whether this process runs as the login service (the unit sets it)."""
    return (os.environ.get(SERVICE_ENV) or "").strip() == "1"


# --------------------------------------------------------------------------- #
# What runs
# --------------------------------------------------------------------------- #
def serve_argv(
    mode: Optional[str] = None,
    port: Optional[int] = None,
    here: bool = False,
    exe: Optional[str] = None,
    python: Optional[str] = None,
) -> List[str]:
    """The command the service runs: the installed ``mindflock serve`` (found
    on PATH, else ``~/.local/bin/mindflock`` where install.sh puts it), or,
    with ``here`` (or no installed CLI), this interpreter's ``-m backend.cli
    serve`` — a developer checkout. ``mode`` / ``port`` are passed through;
    none means the persisted Settings → Your phone mode and the default port."""
    head: List[str]
    if not here:
        found = exe if exe is not None else _installed_cli()
        if found:
            head = [found, "serve"]
        else:
            here = True
    if here:
        head = [python or sys.executable, "-m", "backend.cli", "serve"]
    tail: List[str] = []
    if mode:
        tail.append(mode)
    if port:
        tail += ["--port", str(int(port))]
    return head + tail


def _installed_cli() -> Optional[str]:
    found = shutil.which("mindflock")
    if found:
        return os.path.abspath(found)
    local = Path.home() / ".local" / "bin" / "mindflock"
    return str(local) if local.is_file() and os.access(local, os.X_OK) else None


def checkout_root() -> str:
    """The source tree this module runs from (``backend/``'s parent)."""
    return str(Path(__file__).resolve().parent.parent)


def service_env(base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment written into the unit: the service marker, unbuffered
    output (so the journal is current), and ``MINDFLOCK_HOME`` when this shell
    has one — the service must use the same config dir as the person who
    installed it."""
    env = {SERVICE_ENV: "1", "PYTHONUNBUFFERED": "1"}
    src = os.environ if base is None else base
    home = (src.get("MINDFLOCK_HOME") or "").strip()
    if home:
        env["MINDFLOCK_HOME"] = home
    return env


# --------------------------------------------------------------------------- #
# Pure generators
# --------------------------------------------------------------------------- #
def _systemd_quote(arg: str) -> str:
    """One ExecStart word in systemd's syntax: ``%`` and ``$`` escaped (they
    are specifiers / variables there), quoted when it holds whitespace or a
    quote."""
    s = str(arg).replace("%", "%%").replace("$", "$$")
    if s and not re.search(r"[\s\"'\\]", s):
        return s
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def systemd_unit(
    argv: Sequence[str],
    workdir: str,
    env: Dict[str, str],
    port: Optional[int] = None,
) -> str:
    """The systemd user unit's text. Pure."""
    shown = port or DEFAULT_PORT
    lines = [
        "# " + MARKER + ".",
        "# Remove with `mindflock serve service uninstall`. Logs: journalctl --user -u "
        + UNIT_NAME,
        "[Unit]",
        "Description=MindFlock server (port %d)" % shown,
        # The crash-loop brake: five failed starts in 15 minutes and systemd
        # stops trying (`service status` reports it; `systemctl --user
        # reset-failed mindflock` clears it).
        "StartLimitIntervalSec=%d" % START_LIMIT_INTERVAL_SEC,
        "StartLimitBurst=%d" % START_LIMIT_BURST,
        "",
        "[Service]",
        "Type=simple",
        "WorkingDirectory=" + _systemd_quote(workdir),
        "ExecStart=" + " ".join(_systemd_quote(a) for a in argv),
    ]
    for key in sorted(env):
        lines.append("Environment=" + _systemd_quote("%s=%s" % (key, env[key])))
    lines += [
        "Restart=on-failure",
        "RestartSec=%d" % RESTART_SEC,
        # Stop/restart the server process only: the agents' tmux sessions
        # (started by the server, so in this unit's cgroup) keep running.
        "KillMode=process",
        "TasksMax=infinity",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def launchd_plist(
    argv: Sequence[str],
    workdir: str,
    env: Dict[str, str],
    log_path: str,
) -> bytes:
    """The launchd agent's plist. Pure (plistlib does the XML quoting)."""
    doc = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": list(argv),
        "WorkingDirectory": workdir,
        "EnvironmentVariables": dict(env),
        "RunAtLoad": True,
        # Restart after a crash, not after a clean exit (another server
        # already had the port: run.py exits 0 and launchd leaves it there).
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": RESTART_SEC,
        # launchd's KillMode=process: unloading the job kills the server, not
        # the tmux server it started.
        "AbandonProcessGroup": True,
        "StandardOutPath": log_path,
        "StandardErrorPath": log_path,
    }
    body = plistlib.dumps(doc, sort_keys=False)
    # A comment after the XML declaration names who wrote the file.
    head, sep, rest = body.partition(b"\n")
    return head + sep + ("<!-- " + MARKER + " -->\n").encode() + rest


def linger_report(linger: Optional[bool], user: str) -> str:
    """One paragraph: does the service survive logout? Never runs anything."""
    if linger is True:
        return (
            "Lingering is on for %s: the service starts at boot and keeps running "
            "after you log out." % user
        )
    if linger is False:
        return (
            "Lingering is off for %s: the service starts when you log in and stops "
            "when your last session ends. To keep it running after logout and "
            "start it at boot, run:\n    sudo loginctl enable-linger %s" % (user, user)
        )
    return (
        "Couldn't read whether lingering is on (loginctl show-user %s -p Linger). "
        "Without it the service stops when you log out; turn it on with:\n"
        "    sudo loginctl enable-linger %s" % (user, user)
    )


def classify_owner(facts: dict) -> Tuple[str, str]:
    """Who owns the server answering on the port → ``(owner, detail)``.

    ``owner`` is ``none`` | ``service`` (this unit / launchd agent) |
    ``other-unit`` (another systemd user unit, e.g. a hand-made
    ``mindflock-dev.service``) | ``desktop`` | ``terminal`` | ``other`` |
    ``unknown``. Pure: ``facts`` holds what :func:`gather_facts`
    read — ``pid`` (the listener; None = nobody listens), ``answering`` (a
    TCP connect succeeded), ``main_pid`` (the service's MainPID, 0 = none),
    ``cgroup`` (the listener's /proc cgroup text), ``env_service`` (its
    environment has MINDFLOCK_SERVICE=1), ``stdout`` (where its fd 1 points),
    ``tty`` (it has a terminal), ``cmdline``, ``unit``.

    "Can't tell" is never turned into a guess: a listener whose process this
    user can't inspect is ``unknown``.
    """
    pid = facts.get("pid")
    unit = facts.get("unit") or UNIT_NAME
    if not pid:
        if facts.get("answering"):
            return (
                "unknown",
                "something answers on the port, but its process can't be read "
                "(another user's, or a container's)",
            )
        return ("none", "no server is listening on the port")
    main_pid = int(facts.get("main_pid") or 0)
    cgroup = facts.get("cgroup") or ""
    if main_pid and main_pid == pid:
        return ("service", "the service %s.service (PID %d)" % (unit, pid))
    if "/%s.service" % unit in cgroup:
        return (
            "service",
            "the service %s.service (PID %d, in its cgroup)" % (unit, pid),
        )
    other_unit = cgroup_unit(cgroup)
    if other_unit:
        return (
            "other-unit",
            "the systemd user unit %s (PID %d) — not the one `serve service` "
            "manages" % (other_unit, pid),
        )
    if facts.get("launchd_pid") and int(facts["launchd_pid"]) == pid:
        return ("service", "the launchd agent %s (PID %d)" % (LAUNCHD_LABEL, pid))
    if facts.get("env_service"):
        return (
            "service",
            "a service-started server (PID %d; MINDFLOCK_SERVICE=1 in its "
            "environment, but not this unit's main process)" % pid,
        )
    out = facts.get("stdout") or ""
    if out.endswith("/" + DESKTOP_SERVER_LOG):
        return (
            "desktop",
            "the desktop app's launcher (PID %d; its output goes to %s)" % (pid, out),
        )
    if facts.get("tty"):
        return ("terminal", "a terminal (PID %d on %s)" % (pid, facts["tty"]))
    if facts.get("readable") is False:
        return ("unknown", "PID %d (its details can't be read)" % pid)
    cmd = facts.get("cmdline") or ""
    return ("other", "PID %d, no terminal and not the service: %s" % (pid, cmd or "?"))


def cgroup_unit(cgroup: str) -> str:
    """The systemd service a /proc cgroup line places a process in (the user
    manager's own ``user@N.service`` doesn't count), else "". Pure."""
    for line in (cgroup or "").splitlines():
        path = line.split(":", 2)[-1]
        for part in reversed(path.split("/")):
            if part.endswith(".service") and not part.startswith("user@"):
                return part
    return ""


# --------------------------------------------------------------------------- #
# Facts (read-only probes)
# --------------------------------------------------------------------------- #
def _run(argv: Sequence[str]) -> Tuple[int, str]:
    try:
        cp = subprocess.run(  # noqa: S603 - fixed argv
            list(argv),
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as err:
        return 127, str(err)
    return cp.returncode, (cp.stdout or "") + (cp.stderr or "")


def port_answers(port: int, host: str = "127.0.0.1") -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def _proc_listen_inodes(port: int, root: str = "/proc") -> List[str]:
    """Socket inodes LISTENing on ``port`` (any address) from /proc/net/tcp{,6}."""
    want = "%04X" % port
    out: List[str] = []
    for name in ("tcp", "tcp6"):
        try:
            with open(os.path.join(root, "net", name), encoding="ascii") as f:
                next(f, None)
                for line in f:
                    parts = line.split()
                    if len(parts) < 10:
                        continue
                    local, state, inode = parts[1], parts[3], parts[9]
                    if state == "0A" and local.rsplit(":", 1)[-1] == want:
                        out.append(inode)
        except OSError:
            continue
    return out


def listener_pid(port: int, root: str = "/proc") -> Optional[int]:
    """The PID listening on ``port`` that this user can see, else None."""
    if not os.path.isdir(os.path.join(root, "net")):
        return _lsof_pid(port)
    inodes = {"socket:[%s]" % i for i in _proc_listen_inodes(port, root)}
    if not inodes:
        return None
    for entry in os.listdir(root):
        if not entry.isdigit():
            continue
        fd_dir = os.path.join(root, entry, "fd")
        try:
            for fd in os.listdir(fd_dir):
                try:
                    if os.readlink(os.path.join(fd_dir, fd)) in inodes:
                        return int(entry)
                except OSError:
                    continue
        except OSError:
            continue
    return None


def _lsof_pid(port: int) -> Optional[int]:
    if not shutil.which("lsof"):
        return None
    rc, out = _run(["lsof", "-nP", "-iTCP:%d" % port, "-sTCP:LISTEN", "-t"])
    for line in out.split():
        if line.strip().isdigit():
            return int(line.strip())
    return None


def _process_facts(pid: int, root: str = "/proc") -> dict:
    facts: dict = {"readable": False}
    base = os.path.join(root, str(pid))
    try:
        with open(os.path.join(base, "cmdline"), "rb") as f:
            facts["cmdline"] = " ".join(
                p.decode("utf-8", "replace") for p in f.read().split(b"\0") if p
            )
        facts["readable"] = True
    except OSError:
        if not os.path.isdir(os.path.join(root, "1")):
            facts.update(_ps_facts(pid))
        return facts
    try:
        with open(os.path.join(base, "cgroup"), encoding="utf-8") as f:
            facts["cgroup"] = f.read()
    except OSError:
        pass
    try:
        with open(os.path.join(base, "environ"), "rb") as f:
            facts["env_service"] = (SERVICE_ENV + "=1").encode() in f.read().split(
                b"\0"
            )
    except OSError:
        pass
    try:
        facts["stdout"] = os.readlink(os.path.join(base, "fd", "1"))
    except OSError:
        pass
    try:
        with open(os.path.join(base, "stat"), encoding="utf-8") as f:
            stat = f.read()
        tty_nr = int(stat.rsplit(")", 1)[1].split()[4])
        if tty_nr:
            facts["tty"] = _tty_name(base) or "tty %d" % tty_nr
    except (OSError, ValueError, IndexError):
        pass
    return facts


def _tty_name(base: str) -> str:
    for fd in ("0", "1", "2"):
        try:
            target = os.readlink(os.path.join(base, "fd", fd))
        except OSError:
            continue
        if target.startswith(("/dev/pts/", "/dev/tty")):
            return target
    return ""


def _ps_facts(pid: int) -> dict:
    """macOS: no /proc — ``ps`` gives the terminal and the command line."""
    rc, out = _run(["ps", "-o", "tty=,command=", "-p", str(pid)])
    if rc != 0 or not out.strip():
        return {}
    tty, _, cmd = out.strip().partition(" ")
    facts = {"readable": True, "cmdline": cmd.strip()}
    if tty and tty not in ("??", "-"):
        facts["tty"] = "/dev/" + tty
    return facts


# --------------------------------------------------------------------------- #
# Platform
# --------------------------------------------------------------------------- #
def platform_kind() -> str:
    if sys.platform == "darwin":
        return "macos"
    if os.name == "nt":
        return "windows"
    return "linux"


def is_wsl() -> bool:
    try:
        with open("/proc/version", encoding="utf-8", errors="replace") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def unit_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user" / (UNIT_NAME + ".service")


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / (LAUNCHD_LABEL + ".plist")


def _user() -> str:
    try:
        import getpass

        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return os.environ.get("USER") or "$USER"


def _windows_note() -> str:
    return (
        "Not built on Windows. The desktop app already starts the server when it "
        "opens, which covers most people. The right mechanism for a login service "
        "is a Task Scheduler task that runs `mindflock serve` at logon "
        '(schtasks /Create /SC ONLOGON /TN MindFlock /TR "<path to mindflock.exe> '
        'serve"); a Windows service (SCM) is wrong here, because it runs outside '
        "your session, where your agent logins and the session host don't live."
    )


def systemd_user_available(run: Runner) -> Tuple[bool, str]:
    """Whether a systemd user manager answers. → (ok, why-not)."""
    if not shutil.which("systemctl") and run is _run:
        return False, "systemctl isn't installed"
    rc, out = run(["systemctl", "--user", "show-environment"])
    if rc == 0:
        return True, ""
    why = "the systemd user manager isn't reachable (%s)" % (
        out.strip() or "rc %d" % rc
    )
    if is_wsl():
        why += (
            ". On WSL, turn systemd on: add\n    [boot]\n    systemd=true\n"
            "to /etc/wsl.conf, then run `wsl --shutdown` from Windows and reopen "
            "the distro"
        )
    return False, why


def linger_state(run: Runner, user: str) -> Optional[bool]:
    rc, out = run(["loginctl", "show-user", user, "-p", "Linger"])
    if rc != 0:
        return None
    val = out.strip().partition("=")[2].strip().lower()
    if val in ("yes", "no"):
        return val == "yes"
    return None


def _systemctl_show(run: Runner, prop: str) -> str:
    rc, out = run(["systemctl", "--user", "show", UNIT_NAME + ".service", "-p", prop])
    if rc != 0:
        return ""
    return out.strip().partition("=")[2].strip()


def _launchd_pid(run: Runner) -> int:
    rc, out = run(["launchctl", "print", "gui/%d/%s" % (os.getuid(), LAUNCHD_LABEL)])
    if rc != 0:
        return 0
    m = re.search(r"^\s*pid = (\d+)", out, re.M)
    return int(m.group(1)) if m else 0


def gather_facts(port: int, run: Runner = _run, kind: Optional[str] = None) -> dict:
    """Everything :func:`classify_owner` needs, read from this machine."""
    kind = kind or platform_kind()
    facts: dict = {"unit": UNIT_NAME, "answering": port_answers(port)}
    pid = listener_pid(port)
    facts["pid"] = pid
    if kind == "linux":
        try:
            facts["main_pid"] = int(_systemctl_show(run, "MainPID") or 0)
        except ValueError:
            facts["main_pid"] = 0
    elif kind == "macos":
        facts["launchd_pid"] = _launchd_pid(run)
    if pid:
        facts.update(_process_facts(pid))
    return facts


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def _write_if_changed(path: Path, data: bytes, force: bool) -> Tuple[str, str]:
    """→ (``written`` | ``unchanged`` | ``refused``, message)."""
    try:
        old = path.read_bytes()
    except FileNotFoundError:
        old = None
    except OSError as err:
        return "refused", "can't read %s: %s" % (path, err)
    if old == data:
        return "unchanged", "%s is already up to date." % path
    if old is not None and MARKER.encode() not in old and not force:
        return "refused", (
            "%s exists and wasn't written by MindFlock (a hand-made unit?). "
            "Leaving it alone; rerun with --force to replace it." % path
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return "written", "Wrote %s." % path


def install(
    mode: Optional[str] = None,
    port: Optional[int] = None,
    here: bool = False,
    force: bool = False,
    run: Runner = _run,
    kind: Optional[str] = None,
    out: Callable[[str], None] = print,
) -> int:
    """Write, enable and (when the port is free) start the service. Idempotent:
    an identical unit is left as is, and nothing is started while any server
    already answers on the port — that one keeps serving, and the service
    takes over at the next login/boot."""
    kind = kind or platform_kind()
    if kind == "windows":
        out(_windows_note())
        return 1
    the_port = port or DEFAULT_PORT
    argv = serve_argv(mode=mode, port=port, here=here)
    workdir = (
        checkout_root() if argv[1:3] == ["-m", "backend.cli"] else str(Path.home())
    )
    env = service_env()
    if kind == "macos":
        return _install_launchd(argv, workdir, env, the_port, force, run, out)
    ok, why = systemd_user_available(run)
    if not ok:
        out("Can't install the service: " + why + ".")
        return 1
    text = systemd_unit(argv, workdir, env, port=port)
    path = unit_path()
    state, msg = _write_if_changed(path, text.encode("utf-8"), force)
    out(msg)
    if state == "refused":
        return 1
    if state == "written":
        out("")
        out(text.rstrip("\n"))
        out("")
    for cmd in (
        ["systemctl", "--user", "daemon-reload"],
        ["systemctl", "--user", "enable", UNIT_NAME + ".service"],
    ):
        rc, text_out = run(cmd)
        out(
            "$ "
            + " ".join(cmd)
            + ("" if rc == 0 else "   (failed: %s)" % text_out.strip())
        )
        if rc != 0:
            return 1
    facts = gather_facts(the_port, run=run, kind=kind)
    owner, detail = classify_owner(facts)
    if owner == "none":
        cmd = ["systemctl", "--user", "start", UNIT_NAME + ".service"]
        rc, text_out = run(cmd)
        out(
            "$ "
            + " ".join(cmd)
            + ("" if rc == 0 else "   (failed: %s)" % text_out.strip())
        )
        if rc != 0:
            return 1
    elif owner == "service":
        out("The service is already serving port %d." % the_port)
    else:
        out(
            "Not starting it now: port %d is already served by %s. That server keeps "
            "running; the service takes over at your next login (or boot, with "
            "lingering). To hand over now: stop that server, then run "
            "`systemctl --user start %s` — your sessions keep running either way."
            % (the_port, detail, UNIT_NAME)
        )
    out("")
    out(linger_report(linger_state(run, _user()), _user()))
    return 0


def _install_launchd(argv, workdir, env, port, force, run: Runner, out) -> int:
    log_dir = _config_dir() / "logs"
    log_path = str(log_dir / "service.log")
    data = launchd_plist(argv, workdir, env, log_path)
    path = plist_path()
    state, msg = _write_if_changed(path, data, force)
    out(msg)
    if state == "refused":
        return 1
    if state == "written":
        out("")
        out(data.decode("utf-8").rstrip("\n"))
        out("")
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    facts = gather_facts(port, run=run, kind="macos")
    owner, detail = classify_owner(facts)
    domain = "gui/%d" % os.getuid()
    if owner == "service":
        out("The service is already serving port %d." % port)
    elif owner != "none":
        out(
            "Not loading it now: port %d is already served by %s. It loads at your "
            "next login; to hand over now, stop that server and run:\n"
            "    launchctl bootstrap %s %s" % (port, detail, domain, path)
        )
    else:
        cmd = ["launchctl", "bootstrap", domain, str(path)]
        rc, text_out = run(cmd)
        out(
            "$ "
            + " ".join(cmd)
            + ("" if rc == 0 else "   (failed: %s)" % text_out.strip())
        )
        if rc != 0 and "already" not in text_out.lower():
            return 1
    out("")
    out(
        "A launchd agent runs while you are logged in (macOS has no lingering); "
        "it starts again at your next login. Log: %s" % log_path
    )
    return 0


def _config_dir() -> Path:
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir())
    except Exception:  # noqa: BLE001
        return Path.home() / ".mindflock"


def status(
    port: Optional[int] = None,
    run: Runner = _run,
    kind: Optional[str] = None,
    out: Callable[[str], None] = print,
) -> int:
    """Say whether the service is installed, enabled and running, and who
    really owns the server on the port — the service, the desktop app's
    launcher, a terminal, or something else. Exit 0 when the service owns the
    running server, 3 otherwise (like ``systemctl is-active``)."""
    kind = kind or platform_kind()
    if kind == "windows":
        out(_windows_note())
        return 3
    the_port = port or DEFAULT_PORT
    if kind == "macos":
        path = plist_path()
        out("Service file: %s" % (path if path.exists() else "not installed"))
    else:
        path = unit_path()
        out("Service file: %s" % (path if path.exists() else "not installed"))
        ok, why = systemd_user_available(run)
        if ok:
            enabled = run(
                ["systemctl", "--user", "is-enabled", UNIT_NAME + ".service"]
            )[1].strip()
            active = _systemctl_show(run, "ActiveState") or "unknown"
            sub = _systemctl_show(run, "SubState")
            result = _systemctl_show(run, "Result")
            out(
                "Enabled: %s   State: %s%s"
                % (enabled or "no", active, " (%s)" % sub if sub else "")
            )
            if result == "start-limit-hit":
                out(
                    "The crash-loop brake tripped: it failed %d times in %d minutes, so "
                    "systemd stopped restarting it. See `journalctl --user -u %s`, fix "
                    "the cause, then `systemctl --user reset-failed %s && systemctl "
                    "--user start %s`."
                    % (
                        START_LIMIT_BURST,
                        START_LIMIT_INTERVAL_SEC // 60,
                        UNIT_NAME,
                        UNIT_NAME,
                        UNIT_NAME,
                    )
                )
        else:
            out("systemd: " + why)
    facts = gather_facts(the_port, run=run, kind=kind)
    owner, detail = classify_owner(facts)
    out("Port %d: %s" % (the_port, detail))
    if owner == "other-unit":
        unit = cgroup_unit(facts.get("cgroup") or "")
        out("Restart that one with `systemctl --user restart %s`." % unit)
    elif owner not in ("service", "none") and path.exists():
        out(
            "So `systemctl --user restart %s` would NOT restart this server (the "
            "unit's own start exits: the port is taken). Restart it in place with "
            "`mindflock restart --port %d`." % (UNIT_NAME, the_port)
            if kind == "linux"
            else "Restart it in place with `mindflock restart --port %d`." % the_port
        )
    if kind == "linux":
        out(linger_report(linger_state(run, _user()), _user()))
    return 0 if owner == "service" else 3


def uninstall(
    stop: bool = False,
    run: Runner = _run,
    kind: Optional[str] = None,
    out: Callable[[str], None] = print,
) -> int:
    """Disable and remove the service. The running server keeps running unless
    ``stop`` — and even then only the server stops: sessions live in tmux."""
    kind = kind or platform_kind()
    if kind == "windows":
        out(_windows_note())
        return 1
    if kind == "macos":
        path = plist_path()
        if not path.exists():
            out("No launchd agent installed (%s)." % path)
            return 0
        if MARKER.encode() not in path.read_bytes():
            out("%s wasn't written by MindFlock; leaving it alone." % path)
            return 1
        if stop:
            cmd = ["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), LAUNCHD_LABEL)]
            rc, text_out = run(cmd)
            out(
                "$ " + " ".join(cmd) + ("" if rc == 0 else "   (%s)" % text_out.strip())
            )
        path.unlink()
        out("Removed %s." % path)
        if not stop:
            out(
                "A server it started keeps running until it stops (or the next logout)."
            )
        return 0
    path = unit_path()
    if not path.exists():
        out("No service installed (%s)." % path)
        return 0
    if MARKER.encode() not in path.read_bytes():
        out("%s wasn't written by MindFlock; leaving it alone." % path)
        return 1
    cmds = [["systemctl", "--user", "disable", UNIT_NAME + ".service"]]
    if stop:
        cmds.append(["systemctl", "--user", "stop", UNIT_NAME + ".service"])
    for cmd in cmds:
        rc, text_out = run(cmd)
        out("$ " + " ".join(cmd) + ("" if rc == 0 else "   (%s)" % text_out.strip()))
    path.unlink()
    out("Removed %s." % path)
    rc, _ = run(["systemctl", "--user", "daemon-reload"])
    out("$ systemctl --user daemon-reload")
    if not stop:
        out(
            "A server the service started keeps running (sessions too); stop it "
            "with `systemctl --user stop %s` or rerun with --stop." % UNIT_NAME
        )
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mindflock serve service",
        description=(
            "Run the MindFlock server as a login service: a systemd user unit on "
            "Linux, a launchd agent on macOS. Sessions survive a service restart "
            "(the unit stops the server process only)."
        ),
    )
    sub = p.add_subparsers(dest="action", metavar="ACTION")
    sub.required = True
    inst = sub.add_parser(
        "install", help="write, enable and start the service (idempotent)"
    )
    inst.add_argument(
        "mode",
        nargs="?",
        default=None,
        choices=("local", "tailscale"),
        help="serve mode (default: the saved Settings → Your phone mode)",
    )
    inst.add_argument("--port", type=int, default=None, help="port (default 8765)")
    inst.add_argument(
        "--here",
        action="store_true",
        help="run this checkout (`python -m backend.cli serve` from it) instead of the installed mindflock",
    )
    inst.add_argument(
        "--force", action="store_true", help="replace a unit MindFlock didn't write"
    )
    st = sub.add_parser(
        "status",
        help="is it installed and running, and who owns the server on the port",
    )
    st.add_argument("--port", type=int, default=None, help="port (default 8765)")
    un = sub.add_parser("uninstall", help="disable and remove the service")
    un.add_argument(
        "--stop",
        action="store_true",
        help="also stop the server it runs (sessions survive)",
    )
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parser().parse_args(list(argv or []))
    if args.action == "install":
        return install(mode=args.mode, port=args.port, here=args.here, force=args.force)
    if args.action == "status":
        return status(port=args.port)
    return uninstall(stop=args.stop)


__all__ = [
    "LAUNCHD_LABEL",
    "SERVICE_ENV",
    "UNIT_NAME",
    "classify_owner",
    "install",
    "launchd_plist",
    "linger_report",
    "main",
    "serve_argv",
    "status",
    "systemd_unit",
    "under_service",
    "uninstall",
]
