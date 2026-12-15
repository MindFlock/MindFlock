"""MindFlock watches its own memory: what every process MindFlock started
holds, what is normal for each kind, and what to do when one clogs memory.

Incident 2026-12-15 (WSL2, 25 GB): a shared MCP server under the bridge
(:mod:`backend.mcp.bridge`), an AWS proxy, grew to 16.6 GB and 60% of a CPU
and left ~1 GB free. An agent had asked it for a 14 MB file in ranges, the
calls hung on an expired login, the agent timed them out and gave up, and
the proxy kept working and holding the data. Every session stalled and new
workers could not start; the memory gauge said the machine was short, and
nothing said the culprit was MindFlock's own child. A person found the pid
by hand.

**The inventory** (:func:`inventory`): one ``/proc`` scan
(:func:`backend.web.core.memory_watch.scan`) sorted into components, by kind:

* ``server`` — this web server process (its in-process voice models count
  here: whisper / Moonshine / Kokoro load into the server itself).
* ``bridge`` — the shared-MCP bridge daemon; ``shared`` — EACH shared server
  under it, by its configured name, with its whole process group (``npx`` →
  ``node``, ``uvx`` → ``python``) and, from the bridge's ``/health``, its
  calls in flight, recently abandoned calls and who made them.
* ``session_mcp`` — MindFlock's own per-session MCP server
  (``python -m backend.mcp``), one per agent window, summed.
* ``pipeline`` — the ticket pipeline child (``-m backend.ticket_ingestion``).
* ``voice`` — the voice assistant's long-lived chat process (an agent CLI
  the server starts outside tmux).
* ``tmux`` — the tmux server(s) holding MindFlock's sessions (the server
  process only; the agents under it are the agents' total).
* ``terminal`` — the ``tmux attach-session`` clients behind each open
  terminal view, summed.
* ``other`` — any other long-lived child of the server (keep-awake, the
  Windows memory reader, Tailscale login, SSH device tunnels, peer tunnels),
  named by its program. A child younger than :data:`MIN_AGE_S` (by its own
  start time; where that is unknown, since it was first seen) is a probe.

Agent CLIs and their jobs are not here (fair share and the launch gate own
them); their total (``agents_mb``, from the per-session sampler) is given
for comparison.

**What a component holds** (``mb``, :func:`_sizes`): what it would free if
it stopped. Swap counts (a capped or squeezed process is pushed to swap, so
RSS alone would read small while swap fills): RSS + ``VmSwap``, or PSS +
``VmSwap`` once RSS is near the budget (shared pages of a multi-process
server — Chromium, forked workers — count once; PSS is never above RSS, so
below :data:`PSS_NEAR` of the budget it cannot change a verdict and is not
read). A shared server in one of our scopes is judged on the scope's own
``memory.current`` + ``memory.swap.current``. PSS (``smaps_rollup``) is
cached per process for :data:`PSS_FRESH_S` and a tick reads it for at most
:data:`PSS_TIME_CAP_S`.

**Budgets** (:data:`KINDS`, :func:`budget_mb`): per kind, the larger of a
floor and a share of the machine's RAM — ``general.self_watch_budgets_mb``
overrides a kind, and a shared server the person allowed more has its own.
Measured idle sizes (2026-12-15, this WSL2 box, RSS): web server 109 MB 20 s
after boot with no sessions and 122 MB 90 s after boot with 13 (sealed
servers), the live dev server 490 MB at 44 min with voice models loaded;
bridge 23-40 MB; a session's ``backend.mcp`` 24-40 MB; ticket pipeline
25 MB; a tmux server 19 MB (13 stub sessions) to 48 MB (~20 real ones); a
terminal attach client 5 MB; shared servers: the AWS proxy 57 MB (``uvx``) +
199 MB (its python), gitnexus 110-316 MB, small ``npx`` servers 20-30 MB.
Every floor is several times its idle size, so a kind that is big by design
(a loaded voice model in the server) never alarms; the runaway that prompted
this was 16.6 GB.

**Clogging** (:func:`_verdict`): ``over`` (``mb`` above its budget),
``growing`` (RSS + swap rose at every one of the last
:data:`GROWTH_SAMPLES` samples, by at least :data:`GROWTH_MIN_MB` in all,
with no call in flight in any of them), ``holding`` (a shared server above
half its budget with no call for :data:`HELD_IDLE_S`). A scope being slowed
at its ceiling (``memory.events`` ``high`` rising) is said too.

**Acting, safest first** (:func:`tick` with ``act``, every
:data:`TICK_SECONDS` on the server's background pool). ``general.self_watch``
off means off: no items, no notices, no restarts, no new scopes, and the
ceilings already placed are lifted; the sizes are still measured and shown.
Nothing acts in the first :data:`BOOT_QUIET_S` after the server starts.

* A shared server ``over`` with no call in flight (an abandoned call stops
  counting once the bridge's grace passes) is restarted by itself
  (:func:`backend.providers.mcp_share.restart_server` with ``if_idle``: the
  bridge re-checks under the lock that starts calls), logged, and said
  afterwards in one quiet line (``system.helper_restarted``). Never in a
  server's first :data:`STARTUP_GRACE_S` (indexing, warm-up), and the wait
  between two doubles each time (:data:`AUTO_COOLDOWN_S`, 20, 40 … up to
  :data:`BACKOFF_MAX_S`).
* **It learns a size that is normal.** A server back above its budget within
  :data:`GROWBACK_WINDOW_S` of an automatic restart, at
  :data:`GROWBACK_SHARE` or more of the size it was restarted at, grew back:
  that size is what it needs. After the second grow-back it is never
  restarted by itself again; ONE item says "<name> settles at about 1.3 GB,
  above its 1.0 GB allowance" with **Allow it** (its own budget becomes that
  size plus :data:`ALLOW_HEADROOM`), **Keep restarting it** and **Change the
  allowance**, and the answer is kept. The first time this feature runs on
  a machine nothing is restarted: a shared server already over its budget
  gets that same item instead (MindFlock has never seen it small).
* ``over`` WITH a call in flight: never killed. A needs-you item
  (:func:`asks`, an outbox ``helper_memory`` row — the bell and Decisions)
  names it, its size, whose call is running, and offers "Restart it" /
  "Leave it alone". When the machine is in real memory distress
  (:func:`backend.memory_pressure.is_low`, the signal behind the gauge and
  the launch gate) and this is the biggest thing MindFlock owns, it says it
  is why new work is waiting.
* "Leave it alone" holds — no restart and no item — until it grows by half
  again (:data:`LEAVE_REGROW`).
* The web server is reported, never restarted by itself (a restart cuts
  every open view): over its budget AND growing, or over twice its budget,
  is a needs-you item offering "Restart MindFlock".
* A ceiling: on Linux with cgroup v2 and a systemd user manager, each
  shared server is moved into its own transient scope
  (``mindflock-helper-<name>-<pid>.scope`` in ``app-mindflock_helpers.slice``
  — NOT ``app-mindflock.slice``, whose every scope the agents' governor
  treats as an agent) with ``MemoryHigh`` at :data:`CEILING_FACTOR` times its
  budget: the watch acts at the budget; the ceiling is the backstop that
  slows a runaway the watch could not stop (a call in flight, a person who
  said leave it). Soft only, never ``MemoryMax``: a hard cap's OOM kill would
  land in the middle of a call with nobody told. Placed before acting (never
  on a process just stopped), retried with backoff when systemd refuses
  (silently), re-applied when the budget changes. The watch and the restart
  stay the protection where cgroups are not (macOS, Windows).

**One machine, one actor.** Two MindFlock servers can share
``~/.mindflock`` and the bridge. What a person decided (left it, allowed it,
keep restarting it), the restart history behind the backoff and the learning,
and the shared servers' items live in ONE file (``self_watch.json``, the
house atomic write under a cross-process ``flock``); a lease in it lets one
server act at a time, so restarts, scopes and items never double.

Reads (``GET /api/self/memory``, ``mindflock doctor``) measure and never act
(``act=False``). Ticks are serialised. Under pytest the default seams reach
no real bridge, systemd or settings file. Never raises out of :func:`tick` /
:func:`snapshot`.
"""

from __future__ import annotations

import collections
import contextlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import (
    Any,
    Callable,
    Deque,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Tuple,
)

from backend.web.core import memory_watch as _mw

__all__ = [
    "KINDS",
    "TICK_SECONDS",
    "budget_mb",
    "inventory",
    "evaluate",
    "tick",
    "snapshot",
    "asks",
    "restart",
    "leave",
    "allow",
    "keep_restarting",
    "set_budget",
    "setting_on",
    "run_loop",
]

#: How often the watch runs. Slow on purpose: a runaway that took the
#: machine grew over minutes, and a scan costs a few ms.
TICK_SECONDS = 60.0
#: Samples (one per tick) a component must have risen through to be growing.
GROWTH_SAMPLES = 6
#: …and the least it must have grown by across them, in MB (and at least
#: :data:`GROWTH_MIN_SHARE` of where it started).
GROWTH_MIN_MB = 200
GROWTH_MIN_SHARE = 0.25
#: The server warms its caches for a while after boot: its growth window is
#: longer (ten minutes of rising at every sample).
SERVER_GROWTH_SAMPLES = 10
#: A shared server with no call for this long, above half its budget, is
#: "holding" memory (shown; not acted on by itself).
HELD_IDLE_S = 600.0
#: Nothing acts (restart, scope, item) this soon after the server starts:
#: an upgrade must not greet the person with a restart.
BOOT_QUIET_S = 300.0
#: A shared server is never restarted by itself this soon after it started
#: (indexing, model or browser warm-up).
STARTUP_GRACE_S = 600.0
#: The wait after one automatic restart of a server; it doubles with each
#: further one within :data:`BACKOFF_WINDOW_S`, up to :data:`BACKOFF_MAX_S`.
AUTO_COOLDOWN_S = 600.0
BACKOFF_WINDOW_S = 6 * 3600.0
BACKOFF_MAX_S = 4 * 3600.0
#: Back above its budget this soon after an automatic restart, at this share
#: of the size it was restarted at or more: it "grew back".
GROWBACK_WINDOW_S = 2 * 3600.0
GROWBACK_SHARE = 0.8
#: Grow-backs after which that size is taken as the server's normal one.
GROWBACKS_TO_SETTLE = 2
#: "Allow it": the server's own budget is its settled size times this.
ALLOW_HEADROOM = 1.25
#: A child of the server younger than this is a probe (git, tmux), not a
#: component.
MIN_AGE_S = 30.0
#: "Leave it alone" holds until the component grows this much more.
LEAVE_REGROW = 1.5
#: Recent actions kept for the popover and the API.
EVENTS_KEPT = 20
#: The soft ceiling is this many times the budget: the watch acts first, at
#: the budget; the ceiling only slows what the watch left running.
CEILING_FACTOR = 2.0
#: PSS is read only for a component above this share of its budget (PSS is
#: never above RSS, so below it cannot change a verdict) …
PSS_NEAR = 0.8
#: … is reused per process for this long …
PSS_FRESH_S = 300.0
#: … and a tick spends at most this long reading it.
PSS_TIME_CAP_S = 0.25
#: One server acts for the machine; its lease lasts this long unrenewed.
LEASE_S = 3 * TICK_SECONDS
#: A scope systemd refused is tried again after this, doubling, up to an hour.
PLACE_RETRY_S = 60.0
#: ``MemoryHigh=infinity`` (UINT64_MAX): how a lifted ceiling is set.
MEMORY_HIGH_OFF = 2**64 - 1

#: Per kind: its label, its budget (``floor_mb`` or ``share`` of RAM, the
#: larger; ``per_process`` budgets multiply by the count), and whether the
#: popover may offer Restart (``"auto"``: MindFlock restarts it when idle;
#: ``"server"``: restarting MindFlock itself).
KINDS: Dict[str, Dict[str, Any]] = {
    "server": {
        "label": "MindFlock server",
        "floor_mb": 1536,
        "share": 0.06,
        "restart": "server",
    },
    "bridge": {
        "label": "Shared-server bridge",
        "floor_mb": 256,
        "share": 0.01,
        "restart": "",
    },
    "shared": {
        "label": "Shared server",
        "floor_mb": 1024,
        "share": 0.04,
        "restart": "auto",
    },
    "session_mcp": {
        "label": "MindFlock tools in sessions",
        "floor_mb": 200,
        "share": 0.0,
        "per_process": True,
        "restart": "",
    },
    "pipeline": {
        "label": "Ticket pipeline",
        "floor_mb": 512,
        "share": 0.02,
        "restart": "",
    },
    "voice": {
        "label": "Voice assistant",
        "floor_mb": 2048,
        "share": 0.08,
        "restart": "",
    },
    "tmux": {"label": "tmux server", "floor_mb": 512, "share": 0.02, "restart": ""},
    "terminal": {
        "label": "Terminal views",
        "floor_mb": 64,
        "share": 0.0,
        "per_process": True,
        "restart": "",
    },
    "other": {"label": "Helper", "floor_mb": 512, "share": 0.02, "restart": ""},
}

#: Agent CLIs a server child may be (the voice assistant's chat process).
_AGENT_CLIS = frozenset(
    {
        "claude",
        "codex",
        "gemini",
        "opencode",
        "goose",
        "aider",
        "cursor-agent",
        "copilot",
    }
)
_PY_RE = re.compile(r"^python[0-9.]*$")


def _under_pytest() -> bool:
    return "pytest" in sys.modules


# --------------------------------------------------------------------------- #
# settings
# --------------------------------------------------------------------------- #
def _general() -> Any:
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().general
    except Exception:  # noqa: BLE001
        return None


def setting_on() -> bool:
    """``general.self_watch`` ("Keep MindFlock's own helpers in check"):
    None = on."""
    g = _general()
    v = getattr(g, "self_watch", None) if g is not None else None
    return v is not False


def _overrides() -> Dict[str, int]:
    g = _general()
    v = getattr(g, "self_watch_budgets_mb", None) if g is not None else None
    return dict(v) if isinstance(v, dict) else {}


def budget_mb(
    kind: str, total_mb: int, overrides: Optional[Dict[str, int]] = None, count: int = 1
) -> int:
    """The budget of one component of ``kind`` on a machine of ``total_mb``."""
    spec = KINDS.get(kind) or KINDS["other"]
    o = (overrides or {}).get(kind)
    base = (
        int(o)
        if isinstance(o, int) and o > 0
        else max(int(spec["floor_mb"]), int(spec["share"] * max(0, total_mb)))
    )
    if spec.get("per_process"):
        base *= max(1, count)
    return base


# --------------------------------------------------------------------------- #
# the machine's one shared record (two servers may share ~/.mindflock)
# --------------------------------------------------------------------------- #
def _store_path() -> str:
    env = os.environ.get("MINDFLOCK_SELF_WATCH_FILE", "")
    if env:
        return env
    if _under_pytest():  # never the owner's real file from a test
        return os.path.join(tempfile.gettempdir(), "mindflock-self_watch.json")
    from backend import config

    return os.path.join(config.GetConfigDir(), "self_watch.json")


def _read_store(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_store() -> dict:
    """The record as it stands (read only)."""
    return _read_store(_store_path())


@contextlib.contextmanager
def _store() -> Iterator[dict]:
    """Read-modify-write the record under its cross-process lock; written
    back (atomically) only when it changed."""
    from backend.fsutil import atomic_write_json
    from backend.web.core import title_store

    path = _store_path()
    with title_store.file_lock(path):
        data = _read_store(path)
        before = json.dumps(data, sort_keys=True)
        yield data
        if json.dumps(data, sort_keys=True) != before:
            try:
                atomic_write_json(path, data, indent=None, sort_keys=True)
            except OSError:
                pass


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)  # signal 0: existence only, nothing is sent
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _take_lease(data: dict, now: float) -> bool:
    """Whether THIS server acts for the machine this tick (renewing it)."""
    me = os.getpid()
    lease = data.get("lease") if isinstance(data.get("lease"), dict) else {}
    holder = lease.get("pid")
    if holder != me and _pid_alive(holder) and now < float(lease.get("until") or 0):
        return False
    data["lease"] = {"pid": me, "until": now + LEASE_S}
    return True


def _rec(data: dict, cid: str) -> dict:
    servers = data.setdefault("servers", {})
    rec = servers.get(cid)
    if not isinstance(rec, dict):
        rec = servers[cid] = {}
    return rec


def _prune(data: dict, now: float) -> None:
    servers = data.get("servers")
    if not isinstance(servers, dict):
        return
    for cid in list(servers):
        rec = servers[cid]
        if not isinstance(rec, dict):
            servers.pop(cid)
            continue
        rec["restarts"] = [
            r
            for r in rec.get("restarts") or []
            if isinstance(r, dict) and now - float(r.get("at") or 0) < 24 * 3600.0
        ]
        if not rec["restarts"]:
            rec.pop("restarts")
        if not any(rec.get(k) for k in rec):
            servers.pop(cid)


def own_budgets(data: Optional[dict] = None) -> Dict[str, int]:
    """``{component id: MB}`` the person set for one server."""
    data = load_store() if data is None else data
    out: Dict[str, int] = {}
    for cid, rec in (data.get("servers") or {}).items():
        b = rec.get("budget_mb") if isinstance(rec, dict) else None
        if isinstance(b, int) and b > 0:
            out[cid] = b
    return out


# --------------------------------------------------------------------------- #
# the inventory
# --------------------------------------------------------------------------- #
def _clk() -> int:
    try:
        return int(os.sysconf("SC_CLK_TCK"))
    except (ValueError, OSError, AttributeError):
        return 100


_CLK = _clk()


def _cpu_ticks(root: str, pid: int) -> Optional[int]:
    raw = _mw._read(os.path.join(root, str(pid), "stat"))
    if not raw:
        return None
    try:
        text = raw.decode("ascii", "replace")
        rest = text[text.rindex(")") + 1 :].split()
        return int(rest[11]) + int(rest[12])
    except (ValueError, IndexError):
        return None


def _boot_time(root: str) -> Optional[float]:
    raw = _mw._read(os.path.join(root, "stat"))
    for line in (raw or b"").split(b"\n"):
        if line.startswith(b"btime"):
            try:
                return float(line.split()[1])
            except (IndexError, ValueError):
                return None
    return None


def _psutil_created(pid: int) -> Optional[float]:
    try:
        import psutil  # type: ignore[import-not-found]

        return float(psutil.Process(pid).create_time())
    except Exception:  # noqa: BLE001
        return None


def _creator(source: str, root: str) -> Callable[["_mw.Proc"], Optional[float]]:
    """When each process started (epoch seconds), from its own record:
    ``/proc`` start ticks, psutil's create time; None where neither is."""
    if source == "proc":
        boot = _boot_time(root)
        if boot is not None:
            return lambda p: (boot + p.start / _CLK) if p.start else None
    if source == "psutil":
        return lambda p: _psutil_created(p.pid)
    return lambda p: None


def _subtree(pid: int, kids: Dict[int, List[int]]) -> List[int]:
    out, stack, seen = [], [pid], set()
    while stack:
        p = stack.pop()
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
        stack.extend(kids.get(p, ()))
    return out


def _base(arg: str) -> str:
    return os.path.basename(arg or "")


def _module_of(argv: List[str]) -> str:
    """``-m <module>`` of a python argv, else ""."""
    for i, a in enumerate(argv[:-1]):
        if a == "-m":
            return argv[i + 1]
    return ""


def _classify_child(p: "_mw.Proc", argv: List[str]) -> Tuple[str, str]:
    """``(kind, name)`` of a long-lived child of the server."""
    prog = _base(argv[0]) if argv else p.comm
    mod = _module_of(argv)
    if mod == "backend.ticket_ingestion":
        return "pipeline", ""
    if mod == "backend.mcp.bridge":
        return "bridge", ""
    if mod == "backend.mcp":
        return "session_mcp", ""
    if prog == "tmux" and "attach-session" in argv:
        return "terminal", ""
    if prog in _AGENT_CLIS or p.comm in _AGENT_CLIS:
        return "voice", ""
    return "other", prog or p.comm or str(p.pid)


class _Comp:
    __slots__ = ("id", "kind", "name", "pids", "extra")

    def __init__(self, cid: str, kind: str, name: str = ""):
        self.id, self.kind, self.name = cid, kind, name
        self.pids: List[int] = []
        self.extra: Dict[str, Any] = {}


def _label(kind: str, name: str, count: int) -> str:
    base = KINDS.get(kind, KINDS["other"])["label"]
    if kind == "shared":
        return "Shared server %s" % name
    if kind == "other":
        return name or base
    if KINDS.get(kind, {}).get("per_process"):
        return "%s (%d)" % (base, count)
    return base


def _session_titles(srv) -> Dict[str, str]:
    """``{tmux name: title}`` of this server's sessions (who a call is from)."""
    try:
        return {tmux_name: title for title, tmux_name in _mw._sessions(srv)}
    except Exception:  # noqa: BLE001
        return {}


def inventory(
    *,
    server_pid: Optional[int] = None,
    root: Optional[str] = None,
    health: Optional[dict] = None,
    panes: Optional[Dict[str, List[int]]] = None,
    titles: Optional[Dict[str, str]] = None,
    now: Optional[float] = None,
    scan: Optional[Callable[[], Tuple[Dict[int, Any], str]]] = None,
    created: Optional[Callable[["_mw.Proc"], Optional[float]]] = None,
    first_seen: Optional[Dict[Tuple[int, int], float]] = None,
) -> Dict[str, Any]:
    """The raw inventory: ``{"components": [...], "source", "at"}`` with,
    per component, its pids, RSS, CPU ticks, age and children. Every outside
    reading can be passed in (``health``: the bridge's ``/health``;
    ``panes``: the tmux pane pids by session; ``scan``: the process table;
    ``created``: a process's start time; ``first_seen``: when each process
    was first seen, for where its start time is unknown)."""
    now = time.time() if now is None else now
    root = root or _mw.PROC_ROOT
    table, source = (scan or (lambda: _mw.scan(root)))()
    created = created or _creator(source, root)
    seen = _W.first_seen if first_seen is None else first_seen
    for gone in [k for k in seen if k[0] not in table]:
        seen.pop(gone, None)

    def age_of(p: "_mw.Proc") -> float:
        t = created(p)
        if t is None:
            t = seen.setdefault((p.pid, p.start), now)
        return max(0.0, now - t)

    kids = _mw._children_map(table)
    comps: Dict[str, _Comp] = {}
    claimed: set = set()

    def comp(cid: str, kind: str, name: str = "") -> _Comp:
        c = comps.get(cid)
        if c is None:
            c = comps[cid] = _Comp(cid, kind, name)
        return c

    def claim(c: _Comp, pids: Iterable[int]) -> None:
        for q in pids:
            if q in table and q not in claimed:
                claimed.add(q)
                c.pids.append(q)

    # The shared servers, then the bridge (minus its servers).
    features = (health or {}).get("features") or []
    bridge_pid = (health or {}).get("pid")
    for up in (health or {}).get("upstreams") or []:
        pid = up.get("pid")
        name = str(up.get("name") or "?")
        if not isinstance(pid, int) or pid not in table:
            continue
        c = comp("shared:" + name, "shared", name)
        claim(c, _subtree(pid, kids))
        c.extra = {
            "busy": bool(up.get("busy", up.get("in_flight"))),
            "in_flight": int(up.get("in_flight") or 0),
            "abandoned": int(up.get("abandoned") or 0),
            "calls": [dict(x) for x in up.get("calls") or [] if isinstance(x, dict)],
            "last_used": up.get("last_used"),
            "last_done": up.get("last_done"),
            "started_at": up.get("started_at"),
            "sessions": int(up.get("sessions") or 0),
            # A bridge that can restart it on MindFlock's own word (its
            # control token: an agent's token cannot).
            "can_restart": "restart" in features and "control" in features,
        }
        for call in c.extra["calls"]:
            if call.get("client"):
                call["title"] = (
                    (titles or {}).get(call["client"]) or call.get("title") or ""
                )
    if isinstance(bridge_pid, int) and bridge_pid in table:
        claim(comp("bridge", "bridge"), _subtree(bridge_pid, kids))

    # tmux servers (the parent of each pane) — the process only.
    agent_pids: set = set()
    for pane_pids in (panes or {}).values():
        for pp in pane_pids:
            agent_pids.update(_subtree(pp, kids))
            p = table.get(pp)
            if p is not None and p.ppid in table and p.ppid not in claimed:
                claim(comp("tmux", "tmux"), [p.ppid])

    # MindFlock's per-session MCP servers, wherever they run (agent trees).
    for p in table.values():
        if p.pid in claimed or not _PY_RE.match(p.comm or ""):
            continue
        if _module_of(_mw._argv(p, root)) == "backend.mcp":
            claim(comp("session_mcp", "session_mcp"), [p.pid])

    # The server and its long-lived children.
    if isinstance(server_pid, int) and server_pid in table:
        claim(comp("server", "server"), [server_pid])
        for child in kids.get(server_pid, ()):
            if child in claimed or child in agent_pids:
                continue
            p = table[child]
            if age_of(p) < MIN_AGE_S:
                continue  # a probe (git, tmux), gone in a moment
            kind, name = _classify_child(p, _mw._argv(p, root))
            cid = kind if kind != "other" else "other:" + name
            claim(
                comp(cid, kind, name),
                [q for q in _subtree(child, kids) if q not in agent_pids],
            )

    out = []
    for c in comps.values():
        if not c.pids:
            continue
        rss_kb = sum(table[q].rss_kb for q in c.pids)
        top = c.pids[0]
        p = table[top]
        ticks = None
        if source == "proc":
            got = [_cpu_ticks(root, q) for q in c.pids]
            ticks = sum(g for g in got if g is not None)
        count = len(c.pids) if KINDS.get(c.kind, {}).get("per_process") else 1
        out.append(
            dict(
                c.extra,
                id=c.id,
                kind=c.kind,
                name=c.name,
                label=_label(c.kind, c.name, count),
                pid=top,
                start=p.start,
                pids=list(c.pids),
                pid_starts=[int(table[q].start or 0) for q in c.pids],
                count=count,
                children=max(0, len(c.pids) - 1),
                rss_mb=round(rss_kb / 1024.0, 1),
                rss_by_pid={q: table[q].rss_kb for q in c.pids},
                age_s=round(age_of(p), 1),
                cpu_ticks=ticks,
            )
        )
    out.sort(key=lambda r: -r["rss_mb"])
    return {"components": out, "source": source, "root": root, "at": now}


# --------------------------------------------------------------------------- #
# what a component holds: swap, PSS near the budget, its scope's own count
# --------------------------------------------------------------------------- #
class _NullReader:
    """Where there is no ``/proc``: RSS is all there is."""

    def swap_kb(self, pid: int) -> int:
        return 0

    def pss_kb(self, pid: int) -> Optional[int]:
        return None

    def scope(self, pid: int) -> Optional[dict]:
        return None


class _ProcReader(_NullReader):
    def __init__(self, root: str):
        self.root = root

    def swap_kb(self, pid: int) -> int:
        raw = _mw._read(os.path.join(self.root, str(pid), "status")) or b""
        for line in raw.split(b"\n"):
            if line.startswith(b"VmSwap:"):
                try:
                    return int(line.split()[1])
                except (IndexError, ValueError):
                    return 0
        return 0

    def pss_kb(self, pid: int) -> Optional[int]:
        return _mw._pss_kb(self.root, pid)

    def scope(self, pid: int) -> Optional[dict]:
        """The helper scope ``pid`` sits in, with its own memory count:
        ``{"unit", "mb", "high_events"}``; None outside one of ours."""
        raw = _mw._read(os.path.join(self.root, str(pid), "cgroup")) or b""
        path = ""
        for line in raw.decode("utf-8", "replace").splitlines():
            if line.startswith("0::"):
                path = line[3:].strip()
        unit = path.rsplit("/", 1)[-1]
        if not (unit.startswith("mindflock-helper-") and unit.endswith(".scope")):
            return None
        d = "/sys/fs/cgroup" + path

        def num(name: str) -> int:
            raw = _mw._read(os.path.join(d, name))
            try:
                return int((raw or b"0").split()[0])
            except (ValueError, IndexError):
                return 0

        high = 0
        for line in (_mw._read(os.path.join(d, "memory.events")) or b"").split(b"\n"):
            if line.startswith(b"high "):
                try:
                    high = int(line.split()[1])
                except (IndexError, ValueError):
                    pass
        cur = num("memory.current") + num("memory.swap.current")
        return {"unit": unit, "mb": round(cur / 1048576.0, 1), "high_events": high}


def _reader_for(source: str, root: str) -> _NullReader:
    return _ProcReader(root) if source == "proc" else _NullReader()


def _sizes(c: dict, budget: int, reader: Any, deadline: float, now: float) -> None:
    """Fill ``c`` with ``swap_mb``, ``pss_mb`` (when read), ``mb`` (what it
    holds, judged on), ``scope`` and ``throttled``."""
    pids = c.get("pids") or []
    starts = c.get("pid_starts") or [0] * len(pids)
    rss = c.get("rss_by_pid") or {}
    swap_kb = sum(reader.swap_kb(q) for q in pids)
    c["swap_mb"] = round(swap_kb / 1024.0, 1)
    c["pss_mb"] = None
    c["throttled"] = False
    scope = reader.scope(c["pid"]) if c["kind"] == "shared" else None
    if scope is not None:
        c["scope"] = scope["unit"]
        c["mb"] = scope["mb"]
        with _W.lock:
            before = _W.high_events.get(c["id"])
            _W.high_events[c["id"]] = scope["high_events"]
        c["throttled"] = before is not None and scope["high_events"] > before
        return
    used_kb = sum(rss.values()) if rss else c["rss_mb"] * 1024.0
    if (used_kb + swap_kb) / 1024.0 > PSS_NEAR * budget and rss:
        total = 0.0
        for q, st in zip(pids, starts):
            key = (q, st)
            got = _W.pss.get(key)
            fresh = got is not None and now - got[1] < PSS_FRESH_S
            if not fresh and time.monotonic() < deadline:
                v = reader.pss_kb(q)
                if v is not None:
                    got = (min(1.0, v / float(rss[q])) if rss[q] else 1.0, now)
                    _W.pss[key] = got
            total += rss.get(q, 0) * (got[0] if got else 1.0)
        if any((q, st) in _W.pss for q, st in zip(pids, starts)):
            c["pss_mb"] = round(total / 1024.0, 1)
            used_kb = total
    c["mb"] = round((used_kb + swap_kb) / 1024.0, 1)


# --------------------------------------------------------------------------- #
# evaluating: CPU, growth, budgets, verdicts
# --------------------------------------------------------------------------- #
class _Watch:
    """What survives between ticks in this process."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.hist: Dict[str, Deque[Tuple[float, float, bool]]] = {}
        self.cpu: Dict[Tuple[str, int, int], Tuple[int, float]] = {}
        self.pss: Dict[Tuple[int, int], Tuple[float, float]] = {}
        self.high_events: Dict[str, int] = {}
        self.first_seen: Dict[Tuple[int, int], float] = {}
        self.left: Dict[str, float] = {}  # this server's own "Leave it alone"
        self.events: Deque[dict] = collections.deque(maxlen=EVENTS_KEPT)
        self.state: Dict[str, Any] = {
            "at": 0.0,
            "components": [],
            "asks": [],
            "total_mb": 0,
        }
        #: (pid, start) -> {"unit", "high" (bytes now set, None lifted),
        #: "fails", "next"}: the scopes this server placed.
        self.placed: Dict[Tuple[int, int], dict] = {}
        self.first_tick: Optional[float] = None


_W = _Watch()
_TICK_LOCK = threading.Lock()


def _growth(hist: Iterable[Tuple[float, float, bool]], samples: int) -> Optional[float]:
    """MB grown when the last ``samples`` readings rose at every step, with
    no call in flight in any of them and enough growth; else None."""
    h = list(hist)[-samples:]
    if len(h) < samples:
        return None
    if any(busy for _t, _mb, busy in h):
        return None
    for (_t0, a, _b0), (_t1, b, _b1) in zip(h, h[1:]):
        if b <= a:
            return None
    grown = h[-1][1] - h[0][1]
    if grown < max(GROWTH_MIN_MB, GROWTH_MIN_SHARE * h[0][1]):
        return None
    return grown


def _mb_words(mb: float) -> str:
    return "%.1f GB" % (mb / 1024.0) if mb >= 1024 else "%d MB" % round(mb)


def _verdict(
    c: dict, budget: int, grown: Optional[float], now: float
) -> Tuple[str, str]:
    """``(state, why)`` — ``ok`` / ``over`` / ``growing`` / ``holding``."""
    mb = c["mb"]
    slowed = " and is being slowed at its ceiling" if c.get("throttled") else ""
    if mb > budget:
        return "over", "holding %s, over its %s budget%s" % (
            _mb_words(mb),
            _mb_words(budget),
            slowed,
        )
    if grown is not None:
        return (
            "growing",
            "grew %s in the last few minutes with nothing running" % _mb_words(grown),
        )
    if c["kind"] == "shared" and not c.get("busy") and mb > budget / 2:
        last = c.get("last_done") or c.get("last_used")
        if isinstance(last, (int, float)) and now - last > HELD_IDLE_S:
            return "holding", "holding %s with no call for %d minutes" % (
                _mb_words(mb),
                int((now - last) // 60),
            )
    return "ok", ""


def evaluate(
    inv: dict,
    total_mb: int,
    overrides: Optional[Dict[str, int]] = None,
    now: Optional[float] = None,
    *,
    own: Optional[Dict[str, int]] = None,
    reader: Any = None,
) -> List[dict]:
    """The inventory's components with ``mb``, ``swap_mb``, ``pss_mb``,
    ``cpu_pct``, ``budget_mb``, ``state``, ``why`` and ``restartable``,
    updating the growth history. Biggest first (by what they hold)."""
    now = (inv.get("at") or time.time()) if now is None else now
    if reader is None:
        reader = _reader_for(inv.get("source") or "", inv.get("root") or _mw.PROC_ROOT)
    deadline = time.monotonic() + PSS_TIME_CAP_S
    out = []
    seen = set()
    live_pids = set()
    for c in inv.get("components") or []:
        c = dict(c)
        cid = c["id"]
        seen.add(cid)
        live_pids.update(zip(c.get("pids") or [], c.get("pid_starts") or []))
        budget = (own or {}).get(cid) or budget_mb(
            c["kind"], total_mb, overrides, c.get("count") or 1
        )
        _sizes(c, budget, reader, deadline, now)
        with _W.lock:
            # CPU since the last tick, over this incarnation only.
            key = (cid, int(c.get("pid") or 0), int(c.get("start") or 0))
            ticks = c.pop("cpu_ticks", None)
            prev = _W.cpu.get(key)
            c["cpu_pct"] = None
            if ticks is not None:
                if prev is not None and now > prev[1]:
                    c["cpu_pct"] = round(
                        max(0.0, (ticks - prev[0]) / _CLK / (now - prev[1]) * 100.0), 1
                    )
                _W.cpu = {k: v for k, v in _W.cpu.items() if k[0] != cid}
                _W.cpu[key] = (ticks, now)
            # Growth is followed on RSS + swap: one measure, every tick.
            raw_mb = float(c["rss_mb"]) + float(c.get("swap_mb") or 0)
            hist = _W.hist.get(cid)
            if hist is None or (hist and hist[-1][1] > raw_mb * 4 + 64):
                hist = _W.hist[cid] = collections.deque(maxlen=SERVER_GROWTH_SAMPLES)
            hist.append((now, raw_mb, bool(c.get("busy"))))
            samples = SERVER_GROWTH_SAMPLES if c["kind"] == "server" else GROWTH_SAMPLES
            grown = _growth(hist, samples)
        state, why = _verdict(c, budget, grown, now)
        restart_kind = KINDS.get(c["kind"], KINDS["other"])["restart"]
        c.pop("rss_by_pid", None)
        c.update(
            budget_mb=budget,
            state=state,
            why=why,
            growth_mb=round(grown, 1) if grown is not None else None,
            restartable=bool(
                restart_kind == "server"
                or (restart_kind == "auto" and c.get("can_restart", True))
            ),
        )
        out.append(c)
    with _W.lock:
        for gone in [k for k in _W.hist if k not in seen]:
            _W.hist.pop(gone, None)
        for gone in [k for k in _W.pss if k not in live_pids]:
            _W.pss.pop(gone, None)
    out.sort(key=lambda r: -r["mb"])
    return out


# --------------------------------------------------------------------------- #
# acting
# --------------------------------------------------------------------------- #
def _note(event: dict) -> None:
    with _W.lock:
        _W.events.appendleft(event)
    _mw._info("self-watch: %s", event.get("detail") or event)


def _announce(event: dict) -> None:
    """ONE quiet line, after the fact (the notify addon's
    ``helper_restarted`` rule; the web UI's toast)."""
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            "system.helper_restarted", new=event.get("id") or "", data=dict(event)
        )
    except Exception:  # noqa: BLE001 — a notice never breaks the watch
        pass


def _restart_shared(name: str, if_idle: bool) -> dict:
    if _under_pytest():  # a test passes its own; never the real bridge
        return {"ok": False, "status": 0, "error": "not under test"}
    from backend.providers import mcp_share

    return mcp_share.restart_server(name, if_idle=if_idle)


def _calls_words(c: dict) -> str:
    """Whose call is running. An abandoned call is never "running": its
    client gave up and the server may be finishing it."""
    calls = c.get("calls") or []
    running = [x for x in calls if x.get("state") == "running"]
    if running:
        x = running[0]
        who = x.get("title") or x.get("client") or "a session"
        what = x.get("tool") or x.get("method") or "a call"
        age = x.get("age_s")
        mins = (
            " for %d min" % int(age // 60)
            if isinstance(age, (int, float)) and age >= 60
            else ""
        )
        more = " (+%d more)" % (len(running) - 1) if len(running) > 1 else ""
        return "%s's %s has been running%s%s" % (who, what, mins, more)
    gone = [x for x in calls if x.get("state") == "abandoned"]
    if gone:
        x = gone[0]
        who = x.get("title") or x.get("client") or "a session"
        return "a call %s gave up on is still finishing" % who
    return ""


def _ask(c: dict, reason: str, actions: List[str], now: float, **extra) -> dict:
    return dict(
        {
            "key": "helper::" + c["id"],
            "id": c["id"],
            "kind": c["kind"],
            "label": c["label"],
            "mb": c["mb"],
            "budget_mb": c["budget_mb"],
            "reason": reason,
            "actions": actions,
            "cause": False,
            "since": now,
        },
        **extra,
    )


def _busy_ask(c: dict, now: float) -> dict:
    reason = "%s is %s; a call is running, so MindFlock left it alone" % (
        c["label"],
        c["why"],
    )
    who = _calls_words(c)
    if who:
        reason += ": " + who
    return _ask(c, reason, ["restart_helper", "leave_helper"], now)


def _settled_ask(c: dict, settled: float, now: float) -> dict:
    reason = (
        "%s settles at about %s, above its %s allowance, so MindFlock stopped "
        "restarting it by itself"
        % (c["label"], _mb_words(settled), _mb_words(c["budget_mb"]))
    )
    return _ask(
        c,
        reason,
        ["allow_helper", "keep_helper", "budget_helper"],
        now,
        settled_mb=round(settled),
        allow_mb=_allowance(settled),
    )


def _allowance(settled: float) -> int:
    """What "Allow it" sets: the settled size plus headroom, in 64 MB steps."""
    return int(math.ceil(settled * ALLOW_HEADROOM / 64.0) * 64)


def _cooldown(n: int) -> float:
    """The wait after the ``n``-th recent automatic restart."""
    return min(BACKOFF_MAX_S, AUTO_COOLDOWN_S * (2 ** max(0, n - 1)))


def _act_shared(
    comps: List[dict],
    data: dict,
    now: float,
    restart_shared: Callable[[str, bool], dict],
) -> Tuple[List[dict], List[dict]]:
    """The machine's actor deciding about the shared servers: restart what
    is safe to, learn, ask about the rest. ``(asks, events)``."""
    asks_out: List[dict] = []
    events: List[dict] = []
    shared = [c for c in comps if c["kind"] == "shared"]
    if not data.get("adopted"):
        # The first run on this machine: nothing has been seen small, so a
        # server already over its budget is taken as settled there and asked
        # about, never restarted.
        for c in shared:
            if c["state"] == "over" and c.get("restartable"):
                rec = _rec(data, c["id"])
                rec.setdefault("settled_mb", c["mb"])
                rec.setdefault("decision", None)
        data["adopted"] = now
    for c in shared:
        cid = c["id"]
        servers = data.get("servers") or {}
        rec = servers.get(cid) if isinstance(servers.get(cid), dict) else {}
        mb = float(c["mb"])
        left = rec.get("left_mb")
        if isinstance(left, (int, float)):
            if mb < left * LEAVE_REGROW:
                continue  # the person's "Leave it alone": no restart, no item
            _rec(data, cid).pop("left_mb", None)  # grown by half again: it lapses
        if c["state"] != "over":
            if c.get("throttled") and c.get("restartable"):
                asks_out.append(
                    _ask(
                        c,
                        "%s is held at its %s ceiling and slowed"
                        % (c["label"], _mb_words(c["budget_mb"] * CEILING_FACTOR)),
                        ["restart_helper", "leave_helper"],
                        now,
                    )
                )
            continue
        if not c.get("restartable"):
            asks_out.append(
                _ask(
                    c,
                    "%s is %s. The bridge running it was started by an older "
                    "MindFlock and can't restart it on MindFlock's word"
                    % (c["label"], c["why"]),
                    ["leave_helper"],
                    now,
                )
            )
            continue
        # Did it grow back after the last automatic restart?
        restarts = [r for r in rec.get("restarts") or [] if isinstance(r, dict)]
        last = restarts[-1] if restarts else None
        if (
            last is not None
            and not last.get("grew_back")
            and now - float(last.get("at") or 0) < GROWBACK_WINDOW_S
            and mb >= GROWBACK_SHARE * float(last.get("mb") or 0)
        ):
            last["grew_back"] = True
            r = _rec(data, cid)
            r["restarts"] = restarts
            r["growbacks"] = int(r.get("growbacks") or 0) + 1
            if r["growbacks"] >= GROWBACKS_TO_SETTLE and r.get("decision") != "keep":
                r["settled_mb"] = mb
                r["decision"] = None
            rec = r
        if rec.get("settled_mb") and rec.get("decision") is None and "decision" in rec:
            asks_out.append(_settled_ask(c, float(rec["settled_mb"]), now))
            continue
        if c.get("busy"):
            asks_out.append(_busy_ask(c, now))
            continue
        started = c.get("started_at")
        age = (now - started) if isinstance(started, (int, float)) else c.get("age_s")
        if isinstance(age, (int, float)) and age < STARTUP_GRACE_S:
            continue
        recent = [
            r for r in restarts if now - float(r.get("at") or 0) < BACKOFF_WINDOW_S
        ]
        if recent and now - float(recent[-1]["at"]) < _cooldown(len(recent)):
            continue
        res = restart_shared(c["name"], True)
        if res.get("ok"):
            r = _rec(data, cid)
            r["restarts"] = restarts + [{"at": now, "mb": mb}]
            events.append(
                {
                    "at": now,
                    "id": cid,
                    "action": "restarted",
                    "auto": True,
                    "mb": mb,
                    "detail": "Restarted the %s shared server: it was holding %s with nothing running."
                    % (c["name"], _mb_words(mb)),
                }
            )
            continue
        if res.get("status") == 409:  # a call came in meanwhile: the person decides
            asks_out.append(_busy_ask(dict(c, busy=True), now))
    return asks_out, events


def _server_ask(comps: List[dict], now: float) -> Optional[dict]:
    for c in comps:
        if c["kind"] != "server":
            continue
        if not (
            (
                c["state"] == "over"
                and _growth(_W.hist.get(c["id"], ()), SERVER_GROWTH_SAMPLES) is not None
            )
            or c["mb"] > 2 * c["budget_mb"]
        ):
            return None
        left = _W.left.get(c["id"])
        if left is not None and c["mb"] < left * LEAVE_REGROW:
            return None
        return _ask(
            c,
            "MindFlock's own server holds %s (its budget is %s) and keeps growing; "
            "restarting it frees that, and open views reconnect"
            % (_mb_words(c["mb"]), _mb_words(c["budget_mb"])),
            ["restart_server", "leave_helper"],
            now,
        )
    return None


def _mark_cause(asks_now: List[dict], comps: List[dict], distress: bool) -> None:
    """In real memory distress, the item about the biggest thing MindFlock
    runs says it is why new work waits."""
    if not (distress and comps):
        return
    biggest = comps[0]["id"]
    for a in asks_now:
        if a["id"] == biggest and not a.get("cause"):
            a["cause"] = True
            a["reason"] += (
                ". Memory is short and this is the biggest thing MindFlock runs: "
                "it is why new sessions are waiting"
            )


# --------------------------------------------------------------------------- #
# the ceiling: a soft MemoryHigh scope per shared server (Linux, systemd)
# --------------------------------------------------------------------------- #
#: The slice the helper scopes live in: a SIBLING of app-mindflock.slice,
#: whose every scope the agents' governor (core.agent_cgroups) caps.
HELPER_SLICE = "app-mindflock_helpers.slice"
_UNIT_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def ceiling_enabled() -> bool:
    if _under_pytest():
        return False
    if not sys.platform.startswith("linux") or not os.path.exists(
        "/sys/fs/cgroup/cgroup.controllers"
    ):
        return False
    if not shutil.which("busctl"):
        return False
    try:
        from backend.providers import agent_limits

        return bool(agent_limits.scope_available())
    except Exception:  # noqa: BLE001
        return False


_BUS = [
    "busctl",
    "--user",
    "call",
    "org.freedesktop.systemd1",
    "/org/freedesktop/systemd1",
    "org.freedesktop.systemd1.Manager",
]


def scope_argv(unit: str, pids: List[int], high_bytes: int) -> List[str]:
    """``busctl`` creating transient scope ``unit`` around the EXISTING
    ``pids`` with a soft ``MemoryHigh`` (what ``systemd-run --scope`` does
    for a new command; the D-Bus call is the only way to adopt running
    processes)."""
    return _BUS + [
        "StartTransientUnit",
        "ssa(sv)a(sa(sv))",
        unit,
        "fail",
        "4",
        "PIDs",
        "au",
        str(len(pids)),
        *[str(p) for p in pids],
        "Slice",
        "s",
        HELPER_SLICE,
        "MemoryHigh",
        "t",
        str(int(high_bytes)),
        "CollectMode",
        "s",
        "inactive-or-failed",
        "0",
    ]


def high_argv(unit: str, high_bytes: int) -> List[str]:
    """``busctl`` setting a placed scope's ``MemoryHigh`` (a new budget, or
    :data:`MEMORY_HIGH_OFF` to lift it)."""
    return _BUS + [
        "SetUnitProperties",
        "sba(sv)",
        unit,
        "true",
        "1",
        "MemoryHigh",
        "t",
        str(int(high_bytes)),
    ]


def _unit_for(c: dict) -> str:
    return "mindflock-helper-%s-%d.scope" % (
        _UNIT_SAFE.sub("_", c["name"])[:60],
        c["pid"],
    )


def _place(comps: List[dict], run: Callable[[List[str]], int], now: float) -> None:
    """Each shared server into its own soft-capped scope at
    :data:`CEILING_FACTOR` × its budget; a changed budget re-applied; a
    refusal retried later with backoff, silently."""
    live = set()
    for c in comps:
        if c["kind"] != "shared":
            continue
        key = (int(c["pid"]), int(c.get("start") or 0))
        live.add(key)
        want = int(c["budget_mb"] * CEILING_FACTOR) * 1024 * 1024
        rec = _W.placed.get(key)
        if rec is not None and rec.get("unit") and rec.get("high") == want:
            c["ceiling_mb"] = want // 1048576
            continue
        if rec is not None and now < rec.get("next", 0):
            continue
        if rec is not None and rec.get("unit"):
            argv = high_argv(rec["unit"], want)
            unit = rec["unit"]
        elif c.get("scope"):  # already in one of ours (an earlier server)
            unit = c["scope"]
            argv = high_argv(unit, want)
        else:
            unit = _unit_for(c)
            argv = scope_argv(unit, list(c["pids"]), want)
        try:
            rc = run(argv)
        except Exception:  # noqa: BLE001
            rc = 1
        if rc == 0:
            _W.placed[key] = {"unit": unit, "high": want, "fails": 0, "next": 0}
            c["ceiling_mb"] = want // 1048576
            _mw._info(
                "self-watch: %s capped softly at %d MB (%s)",
                c["label"],
                want // 1048576,
                unit,
            )
        else:
            fails = int((rec or {}).get("fails") or 0) + 1
            _W.placed[key] = {
                "unit": (rec or {}).get("unit") or "",
                "high": (rec or {}).get("high"),
                "fails": fails,
                "next": now + min(3600.0, PLACE_RETRY_S * 2 ** (fails - 1)),
            }
    for gone in [k for k in _W.placed if k not in live]:
        _W.placed.pop(gone, None)


def _scopes_on_disk() -> List[Tuple[str, str]]:
    """``[(unit, memory.high)]`` of every helper scope on this machine (an
    earlier server's too)."""
    uid = os.getuid() if hasattr(os, "getuid") else 0
    d = "/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service/app.slice/%s" % (
        uid,
        uid,
        HELPER_SLICE,
    )
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in names:
        if n.startswith("mindflock-helper-") and n.endswith(".scope"):
            raw = _mw._read(os.path.join(d, n, "memory.high")) or b""
            out.append((n, raw.decode("ascii", "replace").strip()))
    return out


def _lift(
    comps: List[dict],
    run: Callable[[List[str]], int],
    on_disk: Callable[[], List[Tuple[str, str]]],
) -> None:
    """The switch is off: every helper scope's ceiling back to none."""
    units = {u for u, high in on_disk() if high and high != "max"}
    for rec in _W.placed.values():
        if rec.get("unit") and rec.get("high"):
            units.add(rec["unit"])
    for unit in sorted(units):
        try:
            rc = run(high_argv(unit, MEMORY_HIGH_OFF))
        except Exception:  # noqa: BLE001
            rc = 1
        if rc == 0:
            for rec in _W.placed.values():
                if rec.get("unit") == unit:
                    rec["high"] = None
            _mw._info("self-watch: lifted the ceiling of %s (switched off)", unit)


def _busctl(argv: List[str]) -> int:
    if _under_pytest():
        return 1
    try:
        from backend.web.core import proc as _proc

        return _proc.run_capped(
            argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10
        ).returncode
    except Exception:  # noqa: BLE001
        return 1


# --------------------------------------------------------------------------- #
# the tick, the published state, the person's actions
# --------------------------------------------------------------------------- #
def _total_mb() -> int:
    try:
        return int(_mw._system().get("total_mb") or 0)
    except Exception:  # noqa: BLE001
        return 0


def _distress() -> bool:
    try:
        from backend import memory_pressure

        return bool(memory_pressure.is_low())
    except Exception:  # noqa: BLE001
        return False


def _health() -> Optional[dict]:
    if _under_pytest():  # a test passes its own; never the real bridge
        return None
    try:
        from backend.providers import mcp_share

        return mcp_share.bridge_health()
    except Exception:  # noqa: BLE001
        return None


def tick(
    srv=None,
    *,
    act: bool = True,
    server_pid: Optional[int] = None,
    health: Optional[dict] = None,
    panes: Optional[Dict[str, List[int]]] = None,
    total_mb: Optional[int] = None,
    distress: Optional[bool] = None,
    on: Optional[bool] = None,
    overrides: Optional[Dict[str, int]] = None,
    scan: Optional[Callable[[], Tuple[Dict[int, Any], str]]] = None,
    restart_shared: Optional[Callable[[str, bool], dict]] = None,
    place: Optional[Callable[[List[str]], int]] = None,
    reader: Any = None,
    scopes_on_disk: Optional[Callable[[], List[Tuple[str, str]]]] = None,
    boot_quiet_s: Optional[float] = None,
    created: Optional[Callable[["_mw.Proc"], Optional[float]]] = None,
    now: Optional[float] = None,
) -> dict:
    """Measure and evaluate; with ``act``, also act (restart, ceilings,
    items) — a read passes ``act=False`` and changes nothing. Publish and
    return the state. Every outside reading and effect can be passed in
    (tests); by default the real ones. Ticks never overlap."""
    with _TICK_LOCK:
        return _tick(
            srv,
            act=act,
            server_pid=server_pid,
            health=health,
            panes=panes,
            total_mb=total_mb,
            distress=distress,
            on=on,
            overrides=overrides,
            scan=scan,
            restart_shared=restart_shared,
            place=place,
            reader=reader,
            scopes_on_disk=scopes_on_disk,
            boot_quiet_s=boot_quiet_s,
            created=created,
            now=now,
        )


def _tick(
    srv,
    *,
    act,
    server_pid,
    health,
    panes,
    total_mb,
    distress,
    on,
    overrides,
    scan,
    restart_shared,
    place,
    reader,
    scopes_on_disk,
    boot_quiet_s,
    created,
    now,
) -> dict:
    t0 = time.monotonic()
    now = time.time() if now is None else now
    on = setting_on() if on is None else on
    if _W.first_tick is None:
        _W.first_tick = now
    inv = inventory(
        server_pid=os.getpid() if server_pid is None else server_pid,
        health=_health() if health is None else health,
        panes=_mw.pane_pids() if panes is None else panes,
        titles=_session_titles(srv) if srv is not None else {},
        now=now,
        scan=scan,
        created=created,
    )
    total = _total_mb() if total_mb is None else total_mb
    comps = evaluate(
        inv,
        total,
        _overrides() if overrides is None else overrides,
        now,
        own=own_budgets(),
        reader=reader,
    )
    low = _distress() if distress is None else distress
    with _W.lock:
        asks_now = [dict(a) for a in _W.state.get("asks") or []]
    events: List[dict] = []
    if act:
        quiet = now - _W.first_tick < (
            BOOT_QUIET_S if boot_quiet_s is None else boot_quiet_s
        )
        run = place or (_busctl if ceiling_enabled() else None)
        with _store() as data:
            if _take_lease(data, now):
                if on and run is not None and not quiet:
                    _place(comps, run, now)  # first: never on a pid just stopped
                elif not on and run is not None:
                    _lift(comps, run, scopes_on_disk or _scopes_on_disk)
                prev = [a for a in data.get("asks") or [] if isinstance(a, dict)]
                if not on:
                    shared_asks = []
                elif quiet:  # just started: nothing new, nothing dropped
                    shared_asks = [dict(a) for a in prev]
                else:
                    shared_asks, events = _act_shared(
                        comps, data, now, restart_shared or _restart_shared
                    )
                    since = {a.get("id"): a.get("since", now) for a in prev}
                    for a in shared_asks:
                        a["since"] = since.get(a["id"], now)
                data["asks"] = shared_asks
                _prune(data, now)
            else:  # another server acts for the machine: show what it asks
                shared_asks = [
                    dict(a) for a in data.get("asks") or [] if isinstance(a, dict)
                ]
        server = _server_ask(comps, now) if on and not quiet else None
        if server is not None:
            for a in asks_now:
                if a.get("id") == server["id"]:
                    server["since"] = a.get("since", now)
        asks_now = list(shared_asks) + ([server] if server else [])  # [] when off
        _mark_cause(asks_now, comps, low)
    for e in events:
        _note(e)
        _announce(e)
    try:
        agents = sum(_mw.session_mb().values())
    except Exception:  # noqa: BLE001
        agents = 0
    state = {
        "at": now,
        "on": on,
        "total_mb": total,
        "distress": low,
        "components": comps,
        "own_mb": round(sum(c["mb"] for c in comps), 1),
        "agents_mb": agents,
        "asks": asks_now,
        "source": inv.get("source"),
        "tick_ms": round((time.monotonic() - t0) * 1000.0, 1),
    }
    with _W.lock:
        _W.state = state
    return snapshot()


_HIDDEN = ("start", "pid_starts")


def snapshot() -> dict:
    """The last tick's state plus recent actions (``GET /api/self/memory``)."""
    with _W.lock:
        st = dict(_W.state)
        st["events"] = list(_W.events)
    st["components"] = [
        {k: v for k, v in c.items() if k not in _HIDDEN}
        for c in st.get("components") or []
    ]
    return st


def asks() -> List[dict]:
    """The needs-you items (outbox ``helper_memory`` rows)."""
    with _W.lock:
        return [dict(a) for a in _W.state.get("asks") or []]


def _component(cid: str) -> Optional[dict]:
    with _W.lock:
        for c in _W.state.get("components") or []:
            if c.get("id") == cid:
                return dict(c)
    return None


def _answered(cid: str, data: Optional[dict] = None) -> None:
    """The item about ``cid`` is answered: gone here and machine-wide."""
    with _W.lock:
        _W.state["asks"] = [a for a in _W.state.get("asks") or [] if a.get("id") != cid]
    if data is not None:
        data["asks"] = [
            a
            for a in data.get("asks") or []
            if isinstance(a, dict) and a.get("id") != cid
        ]


def restart(
    cid: str, restart_shared: Optional[Callable[[str, bool], dict]] = None
) -> Tuple[int, dict]:
    """The person's "Restart it": ``(http status, body)``. Shared servers
    only (the server is ``POST /api/server/restart``); with a call in
    flight too — the person chose it."""
    c = _component(cid)
    if c is None:
        return 404, {"error": "MindFlock is not running %s" % cid}
    if c["kind"] != "shared":
        return 409, {"error": "%s can't be restarted from here" % c["label"]}
    res = (restart_shared or _restart_shared)(c["name"], False)
    if not res.get("ok"):
        return 502, {
            "error": res.get("error") or "the bridge did not restart it",
            "status": res.get("status"),
        }
    now = time.time()
    event = {
        "at": now,
        "id": cid,
        "action": "restarted",
        "auto": False,
        "mb": c["mb"],
        "detail": "Restarted the %s shared server: it was holding %s."
        % (c["name"], _mb_words(c["mb"])),
    }
    _note(event)
    with _store() as data:
        _rec(data, cid).pop("left_mb", None)
        _answered(cid, data)
        _prune(data, now)
    return 200, {"ok": True, "restarted": res.get("restarted") or [], "event": event}


def leave(cid: str) -> Tuple[int, dict]:
    """The person's "Leave it alone": no restart and no item about it until
    it grows by half again (a shared server's choice is kept for the machine)."""
    c = _component(cid)
    if c is None:
        return 404, {"error": "MindFlock is not running %s" % cid}
    if c["kind"] == "shared":
        with _store() as data:
            _rec(data, cid)["left_mb"] = float(c["mb"])
            _answered(cid, data)
    else:
        with _W.lock:
            _W.left[cid] = float(c["mb"])
        _answered(cid)
    _note(
        {
            "at": time.time(),
            "id": cid,
            "action": "left",
            "mb": c["mb"],
            "detail": "Left %s alone at %s." % (c["label"], _mb_words(c["mb"])),
        }
    )
    return 200, {"ok": True}


def _settled_answer(cid: str, decide: Callable[[dict, dict], str]) -> Tuple[int, dict]:
    c = _component(cid)
    if c is None or c["kind"] != "shared":
        return 404, {"error": "MindFlock is not running a shared server %s" % cid}
    with _store() as data:
        rec = _rec(data, cid)
        detail = decide(rec, c)
        _answered(cid, data)
    _note(
        {
            "at": time.time(),
            "id": cid,
            "action": "decided",
            "mb": c["mb"],
            "detail": detail,
        }
    )
    return 200, {"ok": True, "budget_mb": rec.get("budget_mb")}


def allow(cid: str) -> Tuple[int, dict]:
    """ "Allow it": the size it settles at (plus headroom) is its own budget."""

    def decide(rec: dict, c: dict) -> str:
        settled = float(rec.get("settled_mb") or c["mb"])
        rec["budget_mb"] = _allowance(settled)
        rec["decision"] = "allow"
        rec["growbacks"] = 0
        return "Allowed %s up to %s." % (c["label"], _mb_words(rec["budget_mb"]))

    return _settled_answer(cid, decide)


def keep_restarting(cid: str) -> Tuple[int, dict]:
    """ "Keep restarting it": automatic restarts go on, with the backoff."""

    def decide(rec: dict, c: dict) -> str:
        rec["decision"] = "keep"
        rec["growbacks"] = 0
        return "MindFlock keeps restarting %s when it holds too much." % c["label"]

    return _settled_answer(cid, decide)


def set_budget(cid: str, mb: Any) -> Tuple[int, dict]:
    """ "Change the allowance": this server's own budget, in MB."""
    try:
        val = int(mb)
    except (TypeError, ValueError):
        return 400, {"error": "the allowance is a number of MB"}
    if not 64 <= val <= 1024 * 1024:
        return 400, {"error": "the allowance is between 64 MB and 1 TB"}

    def decide(rec: dict, c: dict) -> str:
        rec["budget_mb"] = val
        if rec.get("settled_mb"):
            rec["decision"] = "allow"
        rec["growbacks"] = 0
        return "%s may hold up to %s." % (c["label"], _mb_words(val))

    return _settled_answer(cid, decide)


def table_lines(state: dict) -> List[str]:
    """The inventory as plain text rows (``mindflock doctor``)."""
    comps = state.get("components") or []
    if not comps:
        return ["  (nothing measured yet)"]
    rows = []
    for c in comps:
        cpu = c.get("cpu_pct")
        mark = {"over": "!", "growing": "↑", "holding": "~"}.get(
            c.get("state") or "", " "
        )
        rows.append(
            "  %s %-36s %9s  budget %-8s cpu %5s  %s"
            % (
                mark,
                str(c.get("label") or c.get("id"))[:36],
                _mb_words(float(c.get("mb", c.get("rss_mb")) or 0)),
                _mb_words(float(c.get("budget_mb") or 0)),
                ("%.0f%%" % cpu) if isinstance(cpu, (int, float)) else "-",
                c.get("why") or "",
            )
        )
    agents = state.get("agents_mb")
    if agents:
        rows.append(
            "    %-36s %9s  (agents and their jobs, for comparison)"
            % ("Agent sessions", _mb_words(float(agents)))
        )
    return rows


# --------------------------------------------------------------------------- #
# the loop
# --------------------------------------------------------------------------- #
def enabled() -> bool:
    """Whether the server runs the watch loop (off under pytest: the bridge
    and the tmux server there are the developer's real ones)."""
    if os.environ.get("MINDFLOCK_SELF_WATCH", "1") == "0":
        return False
    return not _under_pytest()


async def run_loop(srv=None, interval: Optional[float] = None) -> None:
    """Drive :func:`tick` forever on the ticks' own pool."""
    import asyncio

    if srv is None:
        from backend.web import server as srv  # type: ignore[no-redef]
    runner = getattr(srv, "_in_bg_pool", None)
    while True:
        try:
            await (runner(tick, srv) if runner else asyncio.to_thread(tick, srv))
        except Exception:  # noqa: BLE001 — the watch must never die
            pass
        await asyncio.sleep(TICK_SECONDS if interval is None else interval)


def _reset_for_tests() -> None:
    global _W
    _W = _Watch()


if __name__ == "__main__":  # pragma: no cover — a quick look from a shell
    # Report only: a look from a shell never restarts or caps anything.
    print(json.dumps(tick(server_pid=-1, act=False), indent=2, default=str))
