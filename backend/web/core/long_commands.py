"""Long commands: a command an agent started that has run past a threshold
and is still using real CPU or I/O — found, named, and stoppable.

Incident 2026-12-14 (8 cores, WSL): a session's Bash tool ran ``grep -rIoh …
~`` over the whole home folder (~450 GB of worktrees) and another ran ``find
/ -type d -name …``, which also walked the Windows drive over 9p. Both ran for
~20 minutes; load average read 34, processes waited for a CPU 79% of the
time, and the agent shells that started them had exited, so the two were
reparented to ``systemd --user`` — nothing on screen tied them to a session.
:mod:`backend.cpu_pressure` now shows the distress on the gauge; this module
finds what causes it.

**Who started it** (:meth:`Watch.owner`), strongest first:

* **The session's scope.** Every agent launch runs in its own systemd scope,
  ``mindflock-<tmux name>-<ms>.scope`` (``providers.agent_limits.unit_name``),
  and a process keeps its cgroup when its parent dies: the incident's
  reparented ``grep`` still read ``…/mindflock-<session>-….scope/jobs`` in
  ``/proc/<pid>/cgroup``. (``how``: ``"scope"``.)
* **The pane's process tree**: under the session's agent pane, below the
  agent CLI. (``"pane"``.)
* **Environment markers**, for a process with neither (a launch without
  systemd, a command that detached and left its scope): its own
  ``/proc/<pid>/environ`` still names the session — ``TMUX_PANE`` (the agent
  pane's id), ``MINDFLOCK_SESSION_TITLE``, or ``MINDFLOCK_PORT_BASE`` (the
  session's port block, ``ports.json``). (``"env"``.) None of the three is
  unique on the machine, so each counts only for a process that can be the
  session's (:meth:`Watch._env_session`): a pane id like ``%3`` is unique
  only within ONE tmux server, so ``TMUX_PANE`` counts only when the
  process's own ``$TMUX`` names this server's tmux socket; a process whose
  ``$TMUX`` names ANOTHER tmux server (a person's own tmux, another
  MindFlock on the machine — a preview sandbox's panes start at ``%0`` too)
  is never matched by any marker; and a process that started before the
  session was created is not its (a closed session's orphan keeps its title
  and port block, which a later session may reuse).

**Which process is "the command".** A *root*: a process of a session that
is not its agent CLI, an MCP server, or anything above the agent in the pane
(the launcher shells), and whose parent is not another such command. The
Bash tool's shell under the agent is one; so is a reparented ``grep`` whose
shell is gone. Everything below a root is part of it: its CPU and I/O are
the tree's, and Stop ends the tree.

**Long, and busy.** A root counts once it has run :func:`threshold_s`
(``general.long_command_minutes``, default 10; 0 turns this off) AND, over
the last tick (:data:`TICK_SECONDS`), its tree used :data:`ACTIVE_CPU` of a
core, or read/wrote :data:`ACTIVE_IO_BYTES_S`, or sat blocked on I/O
(state ``D``) on two ticks running — the ``find`` over 9p spends its life
there and burns little CPU of its own. A quiet one (a ``sleep`` loop, a
blocked read) is the background-job chip's business, not this one's.

**Expected to run long — never counted:**

* the agent CLI, its MCP servers (``memory_watch.is_mcp_argv``), and the
  launcher above them;
* a command declared long: ``MINDFLOCK_EXPECT=<duration>`` in its command
  line or environment, or a Claude Code background job with an expectation
  on file (``expect_background_job``, the row's "Expected to take…";
  :mod:`backend.providers.claude_background`);
* servers and watchers: anything in the tree listening on a TCP port (a dev
  server, a preview), and the known watch-mode and server programs
  (:func:`is_long_running`: ``--watch``, ``vite``, ``next dev``, ``npm run
  dev``, ``uvicorn``, ``jupyter``, ``tail -f``, ``ssh`` …);
* anything in the MindFlock server's own process tree;
* a command the owner chose to leave (:func:`leave`).

**Telling the owner.** The server emits ``session.long_command`` once per
process (keyed ``pid:start``, recorded in ``long_commands.json`` so a
restart does not say it again; nothing is said inside the post-launch quiet
window). The session's row carries ``long_commands``, the gauge's poll
carries every one.

**Stop** (:func:`stop`) re-checks the process from scratch first — the same
start time, this user's, this session's (by the rules above), not the agent
or an MCP server, not the server's own — then sends SIGTERM to it and each of
its descendants (each checked the same way: this user's, not the server's),
waits :data:`STOP_GRACE_S`, and SIGKILLs whatever of THOSE processes (same
pid AND start time) is still there. Nothing outside that tree is signalled.
**Leave** (:func:`leave`) silences one process for good.

Linux only (``/proc``). Off under pytest (a test drives :func:`Watch.tick`
itself) and with ``MINDFLOCK_LONG_COMMANDS=0``.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from backend.providers import claude_background as _bg
from backend.web.core import memory_watch as _mw

__all__ = [
    "TICK_SECONDS",
    "DEFAULT_MINUTES",
    "ACTIVE_CPU",
    "ACTIVE_IO_BYTES_S",
    "STOP_GRACE_S",
    "Sessions",
    "Watch",
    "WATCH",
    "enabled",
    "threshold_s",
    "worth_a_card",
    "is_long_running",
    "scope_session",
    "current",
    "for_session",
    "leave",
    "stop",
    "store_path",
]

#: How often the watch looks (and the window "busy" is measured over).
TICK_SECONDS = 30.0
#: ``general.long_command_minutes`` when unset. 10, not 5: agents' real work
#: (an eval loop, an experiment run) passes 5 minutes all the time.
DEFAULT_MINUTES = 10
#: A tree using this share of one core over the last tick is busy.
ACTIVE_CPU = 0.10
#: …or reading/writing this many bytes a second (``rchar + wchar``).
ACTIVE_IO_BYTES_S = 1024 * 1024
#: Stop's wait between SIGTERM and SIGKILL.
STOP_GRACE_S = 5.0
#: Where a command line is cut for the notification and the row.
COMMAND_MAX = 160

PROC_ROOT = "/proc"

#: Test seam: None = on except under pytest / MINDFLOCK_LONG_COMMANDS=0.
ENABLED: Optional[bool] = None

_SCOPE_RE = re.compile(r"/mindflock-(.+)-(\d+)\.scope(?:/|$)")
#: The environment a session's processes carry (only these are read).
_ENV_KEYS = (
    "TMUX",
    "TMUX_PANE",
    "MINDFLOCK_SESSION_TITLE",
    "MINDFLOCK_PORT_BASE",
    "MINDFLOCK_EXPECT",
)

#: Programs that are servers or watchers by nature: never "long" (their
#: basename, or for an interpreter the script it runs — memory_watch's rule).
_LONG_RUNNING_PROGRAMS = frozenset(
    {
        "nodemon",
        "uvicorn",
        "gunicorn",
        "hypercorn",
        "daphne",
        "jupyter",
        "jupyter-lab",
        "jupyter-notebook",
        "http-server",
        "live-server",
        "webpack-dev-server",
        "watchman",
        "watchexec",
        "entr",
        "air",
        "ssh",
        "mosh",
        "autossh",
        "tmux",
        "screen",
        "caffeinate",
        "ngrok",
        "cloudflared",
        "tailscale",
        "mindflock",
    }
)
#: Front-end tools whose plain run is a dev server (``vite``, ``next dev``):
#: name → subcommands that are NOT one (a build finishes).
_DEV_TOOLS = {
    "vite": {"build", "optimize"},
    "next": {"build", "lint", "export", "info", "telemetry"},
    "nuxt": {"build", "generate", "prepare", "typecheck"},
    "nuxi": {"build", "generate", "prepare", "typecheck"},
    "astro": {"build", "check", "sync"},
    "remix": {"build"},
    "storybook": {"build"},
}
#: ``npm run <script>`` scripts that serve or watch.
_SERVE_SCRIPTS = frozenset({"dev", "start", "serve", "watch", "preview", "storybook"})
_RUNNERS = frozenset({"npm", "pnpm", "yarn", "bun"})


def _info(fmt: str, *args) -> None:
    from backend import log

    logger = log.InfoLog or log.ErrorLog
    if logger is not None:
        try:
            logger.Printf(fmt, *args)
        except Exception:  # noqa: BLE001
            pass


def enabled() -> bool:
    """Whether the server runs the watch loop."""
    if ENABLED is not None:
        return bool(ENABLED)
    if os.environ.get("MINDFLOCK_LONG_COMMANDS", "1") == "0":
        return False
    if not sys.platform.startswith("linux") or not os.path.isdir(PROC_ROOT):
        return False
    try:
        from backend.web.core import restart as _restart

        return not _restart._under_pytest()
    except Exception:  # noqa: BLE001
        return True


_SETTING = {"at": -1e18, "val": DEFAULT_MINUTES}


def threshold_s() -> float:
    """``general.long_command_minutes`` in seconds (unset: 10 min); 0 = off.
    Read at most every 30 s; never raises."""
    now = time.monotonic()
    if now - float(_SETTING["at"]) >= 30.0:
        val = DEFAULT_MINUTES
        try:
            from backend.config import settings as _settings

            got = getattr(
                _settings.load_settings().general, "long_command_minutes", None
            )
            if got is not None:
                val = max(0, int(got))
        except Exception:  # noqa: BLE001
            pass
        _SETTING.update(at=now, val=val)
    return float(_SETTING["val"]) * 60.0


# --------------------------------------------------------------------------- #
# reading /proc
# --------------------------------------------------------------------------- #
@dataclass
class P(_mw.Proc):
    """One process: memory_watch's row (so its attribution reads it) plus
    the CPU ticks (self + reaped children), the state letter and the owner."""

    cpu: int = 0
    state: str = ""
    uid: int = -1
    tty: int = 0


def _read(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _hz() -> int:
    try:
        return int(os.sysconf("SC_CLK_TCK")) or 100
    except (ValueError, OSError, AttributeError):
        return 100


def scan(root: str = PROC_ROOT) -> Dict[int, P]:
    """Every process: ``<root>/<pid>/stat`` and the directory's owner."""
    try:
        names = os.listdir(root)
    except OSError:
        return {}
    page_kb = getattr(_mw, "_PAGE_KB", 4)
    table: Dict[int, P] = {}
    for name in names:
        if not name.isdigit():
            continue
        base = os.path.join(root, name)
        raw = _read(os.path.join(base, "stat"))
        if not raw:
            continue
        try:
            text = raw.decode("ascii", "replace")
            lp, rp = text.index("("), text.rindex(")")
            rest = text[rp + 1 :].split()
            uid = os.stat(base).st_uid
            pid = int(name)
            table[pid] = P(
                pid=pid,
                ppid=int(rest[1]),
                start=int(rest[19]),
                comm=text[lp + 1 : rp],
                rss_kb=max(0, int(rest[21])) * page_kb,
                cpu=sum(int(x) for x in rest[11:15]),
                state=rest[0],
                uid=uid,
                tty=int(rest[4]),
            )
        except (ValueError, IndexError, OSError):
            continue
    return table


def _uptime(root: str) -> Optional[float]:
    raw = _read(os.path.join(root, "uptime"))
    try:
        return float(raw.split()[0]) if raw else None
    except (ValueError, IndexError):
        return None


def _cgroup(pid: int, root: str) -> str:
    """The process's cgroup v2 path (``0::/…``), "" when unknown."""
    raw = _read(os.path.join(root, str(pid), "cgroup")) or b""
    for line in raw.decode("utf-8", "replace").splitlines():
        if line.startswith("0::"):
            return line[3:]
    return ""


def scope_session(cgroup_path: str) -> str:
    """The sanitized tmux name a ``mindflock-<name>-<ms>.scope`` cgroup
    names, "" when it is not an agent scope."""
    m = _SCOPE_RE.search(cgroup_path or "")
    return m.group(1) if m else ""


def _environ(pid: int, root: str) -> Dict[str, str]:
    raw = _read(os.path.join(root, str(pid), "environ")) or b""
    out: Dict[str, str] = {}
    for part in raw.split(b"\0"):
        k, eq, v = part.partition(b"=")
        if eq:
            key = k.decode("utf-8", "replace")
            if key in _ENV_KEYS:
                out[key] = v.decode("utf-8", "replace")
    return out


def _io_bytes(pid: int, root: str) -> Optional[int]:
    raw = _read(os.path.join(root, str(pid), "io"))
    if not raw:
        return None
    total = 0
    for line in raw.decode("ascii", "replace").splitlines():
        k, _, v = line.partition(":")
        if k in ("rchar", "wchar"):
            try:
                total += int(v.strip())
            except ValueError:
                pass
    return total


def _argv(p: P, root: str) -> List[str]:
    return _mw._argv(p, root)


def _children(table: Dict[int, P]) -> Dict[int, List[int]]:
    return _mw._children_map(table)


def _descendants(pid: int, kids: Dict[int, List[int]]) -> List[int]:
    out: List[int] = []
    seen: Set[int] = {pid}
    stack = list(kids.get(pid, ()))
    while stack:
        c = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        out.append(c)
        stack.extend(kids.get(c, ()))
    return out


def _ancestors(pid: int, table: Dict[int, P]) -> List[int]:
    out: List[int] = []
    cur = table[pid].ppid if pid in table else 0
    while cur and cur in table and cur not in out and len(out) < 256:
        out.append(cur)
        cur = table[cur].ppid
    return out


# --------------------------------------------------------------------------- #
# what never counts
# --------------------------------------------------------------------------- #
def _prog(p: P, root: str) -> str:
    return _mw._cli_name(p, root)


def is_long_running(argv: List[str], prog: str = "") -> bool:
    """Whether a command line is a server or a watcher by nature: a
    ``--watch`` flag, a known server/watch program, a front-end dev server,
    ``npm run dev``-style scripts, ``python -m http.server``, ``tail -f``,
    ``docker compose up``. Read from the program and its own flags — never
    from the rest of the line, so ``grep -r vite ~`` is still a grep."""
    if not argv:
        return False
    head = os.path.basename(argv[0])
    prog = prog or head
    args = argv[1:]
    if any(
        a == "--watch" or a.startswith("--watch=") or a == "--watchAll" for a in args
    ):
        return True
    if prog in _LONG_RUNNING_PROGRAMS or head in _LONG_RUNNING_PROGRAMS:
        return True
    for name in (prog, head):
        if name in _DEV_TOOLS:
            sub = next((a for a in args if not a.startswith("-")), "")
            # ``node …/vite.js`` puts the script first: skip it.
            if sub.endswith((".js", ".mjs", ".cjs")):
                rest = [a for a in args[1:] if not a.startswith("-")]
                sub = rest[0] if rest else ""
            if sub not in _DEV_TOOLS[name]:
                return True
    if head in _RUNNERS or prog in _RUNNERS:
        words = [a for a in args if not a.startswith("-")]
        if words[:1] == ["run"]:
            words = words[1:]
        if words and words[0] in _SERVE_SCRIPTS:
            return True
    if prog == "tsc" and ("-w" in args or "--watch" in args):
        return True
    if head == "tail" and any(
        a in ("-f", "-F", "--follow") or a.startswith("--follow=") for a in args
    ):
        return True
    if head.startswith("python") or prog.startswith("python"):
        if "-m" in args:
            i = args.index("-m")
            mod = args[i + 1] if i + 1 < len(args) else ""
            if mod in (
                "http.server",
                "uvicorn",
                "gunicorn",
                "jupyter",
                "backend.web.run",
                "backend.mcp",
            ):
                return True
        if "runserver" in args or ("flask" in args and "run" in args):
            return True
    if prog == "manage" and "runserver" in args:
        return True
    if head in ("flask",) and "run" in args:
        return True
    if head in ("docker", "docker-compose", "podman"):
        words = [a for a in args if not a.startswith("-")]
        if "up" in words or ("logs" in words and ("-f" in args or "--follow" in args)):
            return True
    if head == "cargo" and args[:1] == ["watch"]:
        return True
    if head == "kubectl" and args[:1] in (["port-forward"], ["proxy"]):
        return True
    return False


def _persistent_shell(p: P, argv: List[str]) -> bool:
    """A shell that runs what it is told rather than one command: ``bash``,
    ``zsh -l``, ``sh -i`` — no ``-c`` and no script. ``sh -c '…'`` and
    ``bash build.sh`` are commands."""
    head = os.path.basename(argv[0]).lstrip("-") if argv else p.comm
    if head not in _mw._SHELLS or head in ("env", "login"):
        return False
    return not any(not a.startswith("-") for a in argv[1:]) and "-c" not in argv[1:]


#: A process that started this long before its session was created is not
#: that session's (clock ticks vs. the session's stamp, rounding).
CREATED_SLACK_S = 5.0


def _norm_socket(path: str) -> str:
    """A tmux socket path, comparable ("" when unknown)."""
    path = (path or "").strip()
    if not path:
        return ""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return os.path.normpath(path)


def _socket_of(tmux_env: str) -> str:
    """The socket path in a ``$TMUX`` value (``<socket>,<server pid>,<session
    index>``), comparable; "" when unset."""
    return _norm_socket((tmux_env or "").rsplit(",", 2)[0] if tmux_env else "")


# --------------------------------------------------------------------------- #
# the sessions, for one look
# --------------------------------------------------------------------------- #
@dataclass
class Sessions:
    """What the watch knows of the server's sessions for one tick.

    ``titles``: ``{tmux name: title}`` of the AGENT sessions (never the
    ``_sh`` shell panes: what a person types there is theirs).
    ``panes``: ``{tmux name: [pane pid]}``; ``pane_ids``: ``{"%54": tmux
    name}``; ``ports``: ``{"5470": title}`` (``MINDFLOCK_PORT_BASE``);
    ``socket``: the tmux server's socket path those pane ids belong to;
    ``created``: ``{title: creation time (epoch)}``."""

    titles: Dict[str, str] = field(default_factory=dict)
    panes: Dict[str, List[int]] = field(default_factory=dict)
    pane_ids: Dict[str, str] = field(default_factory=dict)
    ports: Dict[str, str] = field(default_factory=dict)
    socket: str = ""
    created: Dict[str, float] = field(default_factory=dict)

    def safe_names(self) -> Dict[str, str]:
        """``{scope-safe name: title}``: the name as the launch wrote it
        into its scope unit (agent_limits.unit_name)."""
        try:
            from backend.providers import agent_limits as _al

            sub = _al._UNIT_SAFE.sub
        except Exception:  # noqa: BLE001
            return {}
        out = {}
        for tmux_name, title in self.titles.items():
            out[(sub("_", tmux_name or "agent")[:80] or "agent")] = title
        return out


def sessions_from_server(srv) -> Sessions:
    """The live server's sessions: titles from its engine, panes (and their
    tmux server's socket) from one ``tmux list-panes -a``, port blocks from
    ``ports.json``. Never raises."""
    out = Sessions()
    try:
        for title, tmux_name in _mw._sessions(srv):
            out.titles[tmux_name] = title
    except Exception:  # noqa: BLE001
        return out
    try:
        for inst in list(srv.ENGINE.instances.values()):
            title = getattr(inst, "Title", "") or ""
            try:
                out.created[title] = float(inst.CreatedAt.timestamp())
            except Exception:  # noqa: BLE001 — unknown: no start-time check
                pass
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import proc as _proc

        cp = _proc.run_capped(
            [
                "tmux",
                "list-panes",
                "-a",
                "-F",
                "#{session_name}\t#{pane_id}\t#{pane_pid}\t#{socket_path}",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        if cp.returncode == 0:
            for line in (cp.stdout or b"").decode("utf-8", "replace").splitlines():
                parts = line.rsplit("\t", 3)
                if len(parts) != 4:
                    continue
                if parts[3] and not out.socket:
                    out.socket = parts[3]
                if parts[0] not in out.titles:
                    continue
                name, pane_id, pid = parts[:3]
                out.pane_ids[pane_id] = name
                if pid.strip().isdigit():
                    out.panes.setdefault(name, []).append(int(pid))
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import ports as _ports

        live = set(out.titles.values())
        out.ports = {str(v): k for k, v in _ports._load().items() if k in live}
    except Exception:  # noqa: BLE001
        pass
    return out


# --------------------------------------------------------------------------- #
# the store: announced / left, by pid:start
# --------------------------------------------------------------------------- #
def store_path() -> str:
    """``$MINDFLOCK_LONG_COMMANDS_FILE``, else ``<config dir>/long_commands.json``."""
    from backend.config import home_guard

    env = os.environ.get("MINDFLOCK_LONG_COMMANDS_FILE", "").strip()
    if env:
        path = os.path.expanduser(env)
    else:
        from backend.config.config import GetConfigDir

        path = os.path.join(GetConfigDir(), "long_commands.json")
    return home_guard.guard(path, "long commands")


_STORE_LOCK = threading.Lock()


def _load_store() -> dict:
    try:
        with open(store_path(), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict):
        data = {}
    for k in ("announced", "left"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    return data


def _save_store(data: dict) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(
            {"version": 1, "announced": data["announced"], "left": data["left"]},
            fh,
            indent=1,
            sort_keys=True,
        )
    os.replace(tmp, path)


# --------------------------------------------------------------------------- #
# the watch
# --------------------------------------------------------------------------- #
def _key(pid: int, start: int) -> str:
    return "%d:%d" % (pid, start)


def _short(command: str, limit: int = COMMAND_MAX) -> str:
    one = " ".join((command or "").split())
    return one if len(one) <= limit else one[: limit - 1].rstrip() + "…"


def _span(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 90:
        return "%ds" % s
    m = s // 60
    if m < 90:
        return "%d min" % m
    return "%dh %02dm" % (m // 60, m % 60)


class Watch:
    """The long-command watch. One per server (:data:`WATCH`); a test makes
    its own with a fake ``/proc`` root."""

    def __init__(
        self,
        root: str = PROC_ROOT,
        *,
        me: Optional[int] = None,
        server_pid: Optional[int] = None,
    ):
        self.root = root
        # Native Windows has no getuid (and no /proc: nothing is ever found
        # there); -1 matches no process.
        self.me = (getattr(os, "getuid", lambda: -1)()) if me is None else me
        self.server_pid = os.getpid() if server_pid is None else server_pid
        self._lock = threading.Lock()
        #: (pid, start) → cpu ticks at the previous tick
        self._cpu: Dict[Tuple[int, int], int] = {}
        #: (pid, start) → rchar+wchar at the previous tick
        self._io: Dict[Tuple[int, int], int] = {}
        #: root key → it was blocked on I/O at the previous tick
        self._blocked: Dict[str, bool] = {}
        self._prev_up: Optional[float] = None
        #: (pid, start) → its markers (_ENV_KEYS): a process's environment
        #: never changes; which session they name is resolved on every look.
        self._env_owner: Dict[Tuple[int, int], Dict[str, str]] = {}
        self.found: List[dict] = []
        self.at = 0.0
        self._ticks = 0

    # -- attribution ------------------------------------------------------- #
    def _pane_view(self, table: Dict[int, P], kids, sessions: Sessions):
        """``(under, infra)``: ``{pid: title}`` of every COMMAND process
        below each session's agent CLI, and the pids that are the session's
        own machinery (the agent, its MCP servers, the pane's launcher)."""
        under: Dict[int, str] = {}
        infra: Set[int] = set()
        sigs: Tuple[str, ...] = ()
        try:
            sigs = _mw.configured_mcp_signatures()
        except Exception:  # noqa: BLE001
            sigs = ()
        for name, pids in sessions.panes.items():
            title = sessions.titles.get(name)
            if not title:
                continue
            roots = [p for p in pids if p in table]
            agent = _mw._find_agent(table, kids, roots, self.root)
            classes = _mw.attribute(table, kids, roots, self.root, sigs)
            below = set(_descendants(agent, kids)) if agent is not None else set()
            for pid, cls in classes.items():
                if cls in ("agent", "mcp") or pid not in below:
                    infra.add(pid)  # the agent, its MCP servers, the launcher
                else:
                    under[pid] = title
        return under, infra

    def owner(
        self,
        p: P,
        table: Dict[int, P],
        sessions: Sessions,
        under: Dict[int, str],
        safe: Dict[str, str],
        started: Optional[float] = None,
    ) -> Optional[Tuple[str, str]]:
        """``(title, how)`` of the session that started ``p``, or None.
        ``started``: when ``p`` started (epoch; read from ``/proc`` when
        None)."""
        name = scope_session(_cgroup(p.pid, self.root))
        if name and name in safe:
            return safe[name], "scope"
        if p.pid in under:
            return under[p.pid], "pane"
        key = (p.pid, p.start)
        env = self._env_owner.get(key)
        if env is None:
            env = self._env_owner[key] = _environ(p.pid, self.root)
        if not env:
            return None
        if started is None:
            up = _uptime(self.root)
            started = time.time() - (up - p.start / float(_hz())) if up else None
        live = set(sessions.titles.values())
        pane = env.get("TMUX_PANE", "")
        title = ""
        if pane and _socket_of(env.get("TMUX", "")) == _norm_socket(sessions.socket):
            title = sessions.titles.get(sessions.pane_ids.get(pane, ""), "")
        if not title and env.get("MINDFLOCK_SESSION_TITLE", "") in live:
            title = env["MINDFLOCK_SESSION_TITLE"]
        if not title and env.get("MINDFLOCK_PORT_BASE", "") in sessions.ports:
            title = sessions.ports[env["MINDFLOCK_PORT_BASE"]]
        if title and self._env_session(env, title, sessions, started):
            return title, "env"
        return None

    def _env_session(
        self,
        env: Dict[str, str],
        title: str,
        sessions: Sessions,
        started: Optional[float],
    ) -> bool:
        """Whether a process whose environment markers name ``title`` can be
        that session's at all: not one living in ANOTHER tmux server (its
        ``$TMUX`` socket is not this server's — the markers then name a
        session of that other server: a person's own tmux, a preview sandbox
        or another MindFlock on the machine), and not one that started
        before the session was created (a closed session's orphan, whose
        title or port block a later session reuses)."""
        theirs = _socket_of(env.get("TMUX", ""))
        ours = _norm_socket(sessions.socket)
        if theirs and ours and theirs != ours:
            return False
        made = sessions.created.get(title)
        if made is not None and started is not None:
            if started < made - CREATED_SLACK_S:
                return False
        return True

    def _server_tree(self, table: Dict[int, P], kids) -> Set[int]:
        """The server, everything above it, and everything below it."""
        out = {self.server_pid}
        out.update(_ancestors(self.server_pid, table))
        out.update(_descendants(self.server_pid, kids))
        return out

    def _is_machinery(
        self, p: P, title: str, sessions: Sessions, infra: Set[int]
    ) -> bool:
        """The session's agent, an MCP server, the pane's own launcher, or a
        persistent shell (one with no ``-c``: what it runs are the commands).
        A session whose panes this look could not read: anything holding a
        terminal (the agent CLI and its stdio servers keep the pane's; the
        commands an agent runs are started without one)."""
        if p.pid in infra:
            return True
        argv = _argv(p, self.root)
        if _persistent_shell(p, argv):
            return True
        if p.tty != 0 and not any(
            sessions.titles.get(n) == title for n in sessions.panes
        ):
            return True
        try:
            if _mw.is_mcp_argv(argv):
                return True
        except Exception:  # noqa: BLE001
            pass
        for pids in sessions.panes.values():
            if p.pid in pids:
                return True
        return False

    def _expected(self, pid: int, p: P, command: str) -> bool:
        """Declared long: ``MINDFLOCK_EXPECT`` in its line or environment, or
        a Claude Code background job with an expectation on file."""
        if _bg.command_expectation(command) is not None:
            return True
        if (
            _bg.parse_duration(_environ(pid, self.root).get("MINDFLOCK_EXPECT"))
            is not None
        ):
            return True
        try:
            target = os.readlink(os.path.join(self.root, str(pid), "fd", "1"))
        except OSError:
            target = ""
        m = _bg._TASK_OUT_RE.search(target)
        if m:
            secs, _by = _bg._effective_expectation(m.group(1), command)
            if secs:
                return True
        return False

    def _listens(self, pids: Iterable[int], listening: Set[int]) -> bool:
        if not listening:
            return False
        from backend.web.core import session_ports as _sp

        for pid in pids:
            if _sp.socket_inodes(pid, self.root) & listening:
                return True
        return False

    # -- one look ---------------------------------------------------------- #
    def tick(
        self,
        sessions: Sessions,
        *,
        threshold: Optional[float] = None,
        table: Optional[Dict[int, P]] = None,
        uptime: Optional[float] = None,
    ) -> List[dict]:
        """Look once → the long commands now (also kept on :attr:`found`)."""
        threshold = threshold_s() if threshold is None else float(threshold)
        table = scan(self.root) if table is None else table
        up = _uptime(self.root) if uptime is None else uptime
        now = time.time()
        if not table or up is None:
            return []
        hz = _hz()
        kids = _children(table)
        prev_up = self._prev_up
        dt = (up - prev_up) if prev_up is not None else 0.0
        # CPU deltas for every process of this user since the last look.
        cpu_now: Dict[Tuple[int, int], int] = {}
        for p in table.values():
            if p.uid == self.me:
                cpu_now[(p.pid, p.start)] = p.cpu
        found: List[dict] = []
        if threshold > 0 and prev_up is not None and dt > 0:
            found = self._look(
                table, kids, sessions, threshold, up, prev_up, dt, hz, now
            )
        with self._lock:
            self._cpu = cpu_now
            self._prev_up = up
            live = set(cpu_now)
            self._env_owner = {k: v for k, v in self._env_owner.items() if k in live}
            self._io = {k: v for k, v in self._io.items() if k in live}
            self.found = found
            self.at = now
            self._ticks += 1
            prune = self._ticks % 10 == 0
        if prune:
            self.forget_gone(table)
        return found

    def _look(
        self, table, kids, sessions, threshold, up, prev_up, dt, hz, now
    ) -> List[dict]:
        under, infra = self._pane_view(table, kids, sessions)
        safe = sessions.safe_names()
        server = self._server_tree(table, kids)
        prev_cpu = self._cpu

        def age(p: P) -> float:
            return max(0.0, up - p.start / float(hz))

        # 1. The old processes of this user, each with its session.
        owners: Dict[int, Tuple[str, str]] = {}
        for p in table.values():
            if p.uid != self.me or p.pid in server or p.pid <= 1:
                continue
            if age(p) < threshold:
                continue
            got = self.owner(p, table, sessions, under, safe, now - age(p))
            if got and not self._is_machinery(p, got[0], sessions, infra):
                owners[p.pid] = got
        # 2. Roots: a command whose parent is not a command of the same session.
        roots = [
            pid
            for pid, (title, _how) in owners.items()
            if owners.get(table[pid].ppid, ("",))[0] != title
        ]
        listening: Optional[Set[int]] = None
        out: List[dict] = []
        blocked_now: Dict[str, bool] = {}
        for pid in roots:
            p = table[pid]
            title, how = owners[pid]
            key = _key(pid, p.start)
            tree = [pid] + _descendants(pid, kids)
            procs = [table[t] for t in tree if t in table]
            # Busy over the last tick?
            ticks = 0
            for q in procs:
                k = (q.pid, q.start)
                if k in prev_cpu:
                    ticks += max(0, q.cpu - prev_cpu[k])
                elif q.start / float(hz) > prev_up:
                    ticks += q.cpu  # born since the last look
            cpu_cores = ticks / float(hz) / dt
            io_rate = 0.0
            io_known = False
            for q in procs:
                if q.uid != self.me:
                    continue
                b = _io_bytes(q.pid, self.root)
                if b is None:
                    continue
                k = (q.pid, q.start)
                before = self._io.get(k)
                self._io[k] = b
                if before is not None:
                    io_known = True
                    io_rate += max(0, b - before) / dt
            blocked = any(q.state == "D" for q in procs)
            blocked_now[key] = blocked
            busy = (
                cpu_cores >= ACTIVE_CPU
                or (io_known and io_rate >= ACTIVE_IO_BYTES_S)
                or (blocked and self._blocked.get(key, False))
            )
            if not busy:
                continue
            argv = _argv(p, self.root)
            command = _bg.command_of(" ".join(argv)) or p.comm
            # Expected to run long?
            if any(
                is_long_running(_argv(q, self.root), _prog(q, self.root)) for q in procs
            ):
                continue
            if self._expected(pid, p, command):
                continue
            if listening is None:
                try:
                    from backend.web.core import session_ports as _sp

                    listening = set(_sp.listening_sockets(self.root))
                except Exception:  # noqa: BLE001
                    listening = set()
            if self._listens(tree, listening):
                continue
            started = now - age(p)
            out.append(
                {
                    "key": key,
                    "pid": pid,
                    "start": p.start,
                    "title": title,
                    "how": how,
                    "command": _short(command),
                    "started": round(started, 1),
                    "elapsed_s": round(age(p), 1),
                    "cpu_pct": int(round(cpu_cores * 100)),
                    "io_mb_s": round(io_rate / 1e6, 1) if io_known else None,
                    "blocked": blocked,
                    "procs": len(procs),
                }
            )
        self._blocked = blocked_now
        out.sort(key=lambda r: -r["elapsed_s"])
        return out

    # -- the owner's answers ----------------------------------------------- #
    def visible(self, found: Optional[List[dict]] = None) -> List[dict]:
        """``found`` (default the last look) minus what the owner left."""
        rows = self.found if found is None else found
        if not rows:
            return []
        with _STORE_LOCK:
            left = _load_store()["left"]
        return [r for r in rows if r["key"] not in left]

    def to_announce(
        self, found: List[dict], worth: Optional[Callable[[dict], bool]] = None
    ) -> List[dict]:
        """The long commands not yet announced (and not left); marks them
        announced in the store, pruning entries whose process is gone.

        ``worth`` narrows what is announced NOW (a command not worth a card
        yet is left unmarked, so it is announced if it becomes worth one);
        pruning still goes by every live command in ``found``, so a command
        announced once is never announced again for dipping below ``worth``
        and coming back."""
        live = {r["key"] for r in found}
        with _STORE_LOCK:
            data = _load_store()
            fresh = [
                r
                for r in found
                if r["key"] not in data["announced"]
                and r["key"] not in data["left"]
                and (worth is None or worth(r))
            ]
            changed = bool(fresh)
            for k in [k for k in list(data["announced"]) if k not in live]:
                data["announced"].pop(k, None)
                changed = True
            for r in fresh:
                data["announced"][r["key"]] = round(time.time(), 1)
            if changed:
                try:
                    _save_store(data)
                except OSError:
                    pass
        return fresh

    def forget_gone(self, table: Dict[int, P]) -> None:
        """Drop "left" entries whose process is gone."""
        live = {_key(p.pid, p.start) for p in table.values()}
        with _STORE_LOCK:
            data = _load_store()
            gone = [k for k in data["left"] if k not in live]
            if not gone:
                return
            for k in gone:
                data["left"].pop(k, None)
            try:
                _save_store(data)
            except OSError:
                pass

    def leave(self, title: str, pid: int) -> Optional[dict]:
        """Silence one long command of ``title`` → its row, or None (not
        one of that session's long commands now)."""
        row = next(
            (r for r in self.found if r["title"] == title and r["pid"] == pid), None
        )
        if row is None:
            return None
        with _STORE_LOCK:
            data = _load_store()
            data["left"][row["key"]] = round(time.time(), 1)
            _save_store(data)
        return row

    def stop(
        self,
        title: str,
        pid: int,
        sessions: Sessions,
        *,
        grace_s: float = STOP_GRACE_S,
        kill: Callable[[int, int], None] = os.kill,
        sleep: Callable[[float], None] = time.sleep,
    ) -> dict:
        """Stop one long command of ``title`` and its children → ``{"ok",
        "error"?, "row"?, "signalled": [pids], "killed": [pids]}``.

        Refused unless ``pid`` is a long command of ``title`` from the last
        look AND, read again now: the same process (start time), this
        user's, not the server's, not the session's machinery, and still
        ``title``'s by the attribution rules. Each descendant is checked the
        same way before it is signalled; SIGKILL goes only to those same
        processes (pid and start) still alive after ``grace_s``."""
        row = next(
            (r for r in self.found if r["title"] == title and r["pid"] == pid), None
        )
        if row is None:
            return {"ok": False, "error": "not a long command of this session"}
        table = scan(self.root)
        p = table.get(pid)
        if p is None or p.start != row["start"]:
            return {"ok": False, "error": "that command has already ended"}
        if p.uid != self.me:
            return {"ok": False, "error": "that process belongs to another user"}
        kids = _children(table)
        server = self._server_tree(table, kids)
        if pid in server or pid <= 1:
            return {"ok": False, "error": "refusing to stop MindFlock itself"}
        under, infra = self._pane_view(table, kids, sessions)
        got = self.owner(p, table, sessions, under, sessions.safe_names())
        if not got or got[0] != title:
            return {"ok": False, "error": "that process is not this session's"}
        if self._is_machinery(p, title, sessions, infra):
            return {
                "ok": False,
                "error": "that is the session's agent or an MCP server",
            }
        targets: List[Tuple[int, int]] = []
        for t in [pid] + _descendants(pid, kids):
            q = table.get(t)
            if q is None or q.uid != self.me or t in server or t <= 1:
                continue
            if t != pid and (
                t in infra or any(t in v for v in sessions.panes.values())
            ):
                continue
            targets.append((t, q.start))
        signalled: List[int] = []
        for t, _s in targets:
            try:
                kill(t, signal.SIGTERM)
                signalled.append(t)
            except OSError:
                pass
        killed: List[int] = []
        if signalled and grace_s > 0:
            deadline = time.monotonic() + grace_s
            while time.monotonic() < deadline:
                if not any(self._same(t, s) for t, s in targets):
                    break
                sleep(0.2)
        for t, s in targets:
            if self._same(t, s):
                try:
                    kill(t, getattr(signal, "SIGKILL", signal.SIGTERM))
                    killed.append(t)
                except OSError:
                    pass
        with self._lock:
            self.found = [r for r in self.found if r["key"] != row["key"]]
        _info(
            "long command stopped: %s pid %d (%s) — TERM %s, KILL %s",
            title,
            pid,
            row["command"],
            signalled,
            killed,
        )
        return {"ok": True, "row": row, "signalled": signalled, "killed": killed}

    def _same(self, pid: int, start: int) -> bool:
        """Whether ``pid`` is still the process that started at ``start``
        (and not a zombie waiting to be reaped)."""
        raw = _read(os.path.join(self.root, str(pid), "stat"))
        if not raw:
            return False
        try:
            text = raw.decode("ascii", "replace")
            rest = text[text.rindex(")") + 1 :].split()
            return int(rest[19]) == start and rest[0] not in ("Z", "X")
        except (ValueError, IndexError):
            return False


WATCH = Watch()


def current() -> List[dict]:
    """Every long command now (not the ones left), newest look. Each row
    carries ``card``: whether it is worth the bottom-right card while the
    machine is strained (:func:`worth_a_card`); the rest keep their row's
    chip only."""
    return [dict(r, card=worth_a_card(r)) for r in WATCH.visible()]


def for_session(title: str) -> List[dict]:
    """The session's long commands (a dict read: the row builder calls it)."""
    rows = WATCH.found
    if not rows:
        return []
    mine = [r for r in rows if r["title"] == title]
    return WATCH.visible(mine) if mine else []


def leave(title: str, pid: int) -> Optional[dict]:
    return WATCH.leave(title, pid)


def stop(title: str, pid: int, sessions: Sessions, **kw) -> dict:
    return WATCH.stop(title, pid, sessions, **kw)


def detail(row: dict) -> str:
    """The notification's sentence: ``"grep -rIoh … ~ has run 21 min at 98%
    CPU"``."""
    use = "%d%% CPU" % int(row.get("cpu_pct") or 0)
    if int(row.get("cpu_pct") or 0) < int(ACTIVE_CPU * 100) and row.get("blocked"):
        use = "waiting on disk"
    elif row.get("io_mb_s") and int(row.get("cpu_pct") or 0) < 50:
        use += ", reading %.0f MB/s" % float(row["io_mb_s"])
    return "%s has run %s at %s" % (
        _short(row.get("command") or "", 80),
        _span(float(row.get("elapsed_s") or 0)),
        use,
    )


def stopped_note(row: dict) -> str:
    """What the agent is told when its command was stopped (mailbox)."""
    return (
        "MindFlock stopped a command of yours: `%s` (pid %d) had run %s using "
        "%d%% CPU, and the owner chose Stop. If you still need its result, run "
        "a narrower version — search one folder instead of ~ or /, skip /mnt "
        "and other drives, and add a time limit that also kills a command that "
        "ignores the stop signal (e.g. `timeout -k 30 120`)."
        % (
            _short(row.get("command") or "", 120),
            int(row.get("pid") or 0),
            _span(float(row.get("elapsed_s") or 0)),
            int(row.get("cpu_pct") or 0),
        )
    )


def machine_strained() -> bool:
    """Whether the CPU reads busy or overloaded now (backend.cpu_pressure).
    Where there is no reading (native Windows) nothing is announced: the
    rows still carry their chip."""
    try:
        from backend import cpu_pressure

        return cpu_pressure.level() in ("busy", "overloaded")
    except Exception:  # noqa: BLE001
        return False


#: A long command is worth a card only when its own tree is using at least
#: this much of one core. Below it the command is not what is making the
#: machine slow, and stopping it would free almost nothing.
CARD_CPU = 1.0


def worth_a_card(row: dict) -> bool:
    """Whether a long command is worth interrupting the person for, given
    that the machine is strained.

    Only when stopping it would actually help: its tree uses a whole core or
    more, AND fair share has not already slowed its session to make room (then
    the machine is already dealing with it, and a card would ask the person to
    do by hand what was just done for them). Anything else keeps the quiet
    chip on its row. Owner, 2026-12-15, of a card for a ``find`` at 12% CPU
    that fair share had already slowed: "these appear too much"."""
    if int(row.get("cpu_pct") or 0) < int(CARD_CPU * 100):
        return False
    try:
        from backend.web.core import fair_share

        fair = fair_share.for_session(str(row.get("title") or ""))
    except Exception:  # noqa: BLE001 — no reading: judge by the CPU alone
        fair = None
    return not (fair and fair.get("slowed"))


async def run_loop(
    srv, emit: Callable[[dict], None], quiet: Callable[[], bool]
) -> None:
    """Every :data:`TICK_SECONDS`: look (on a thread), and for each long
    command not yet announced call ``emit(row)`` — unless ``quiet()`` (the
    post-launch quiet window), when announcing waits for a later look."""
    import asyncio

    while True:
        try:
            sessions = await asyncio.to_thread(sessions_from_server, srv)
            found = await asyncio.to_thread(WATCH.tick, sessions)
            # Speak up only while the machine is struggling: a long command
            # on a calm machine is just work (its row keeps the quiet ⏱
            # chip). Not marked announced, so it is still announced if the
            # machine gets busy later (owner, 2026-12-14: "popping up too
            # much").
            # And only for a command that is itself heavy and not already
            # slowed (worth_a_card): a lighter one is not marked announced, so
            # it still gets its card if it turns heavy later.
            if found and not quiet() and machine_strained():
                for row in await asyncio.to_thread(
                    WATCH.to_announce, found, worth_a_card
                ):
                    try:
                        emit(row)
                    except Exception:  # noqa: BLE001
                        pass
        except Exception as e:  # noqa: BLE001 — a watch must never die
            _info("long commands: tick failed: %s", e)
        await asyncio.sleep(TICK_SECONDS)
