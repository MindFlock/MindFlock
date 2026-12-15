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
  calls in flight, abandoned calls and who made them.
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
  named by its program.

Agent CLIs and their jobs are not here (fair share and the launch gate own
them); their total (``agents_mb``, from the per-session sampler) is given
for comparison.

**Budgets** (:data:`KINDS`, :func:`budget_mb`): per kind, the larger of a
floor and a share of the machine's RAM — ``general.self_watch_budgets_mb``
overrides a kind. Measured idle sizes (2026-12-15, this WSL2 box, RSS):
web server 122 MB 90 s after boot with 13 sessions (a sealed preview), the
live dev server 490 MB at 44 min with voice models loaded; bridge 23-40 MB;
a session's ``backend.mcp`` 24-40 MB; ticket pipeline 25 MB; a tmux server
19 MB (13 stub sessions) to 48 MB (~20 real ones); a terminal attach client
5 MB; shared servers: the AWS proxy 57 MB (``uvx``) + 199 MB (its python),
gitnexus 110-316 MB, small ``npx`` servers 20-30 MB. Every floor is several
times its idle size, so a kind that is big by design (a loaded voice model
in the server) never alarms; the runaway that prompted this was 16.6 GB.

**Clogging** (:func:`_verdict`): ``over`` (RSS above its budget), ``growing``
(RSS rose at every one of the last :data:`GROWTH_SAMPLES` samples, by at
least :data:`GROWTH_MIN_MB` in all, with no call in flight in any of them),
``holding`` (a shared server above half its budget with no call for
:data:`HELD_IDLE_S`).

**Acting, safest first** (:func:`tick`, every :data:`TICK_SECONDS`, on the
server's background pool; ``general.self_watch`` turns it off):

* A shared server ``over`` with no call in flight (an abandoned call past
  the bridge's grace counts as none) is restarted by itself
  (:func:`backend.providers.mcp_share.restart_server` with ``if_idle``: the
  bridge refuses if a call arrived meanwhile), logged, and said afterwards
  in one quiet line (``system.helper_restarted``). At most once per
  :data:`AUTO_COOLDOWN_S`; a server that needed it :data:`AUTO_MAX_PER_HOUR`
  times in an hour is left to the person instead (it keeps growing back).
* ``over`` WITH a call in flight: never killed. A needs-you item
  (:func:`asks`, served as an outbox ``helper_memory`` row — the bell and
  Decisions) names it, its size, whose call is running, and offers
  "Restart it" / "Leave it alone". When the machine is in real memory distress
  (:func:`backend.memory_pressure.is_low`, the signal behind the gauge and
  the launch gate) and this is the biggest thing MindFlock owns, it says it
  is why new work is waiting.
* The web server is reported, never restarted by itself (a restart cuts
  every open view): over its budget AND growing, or over twice its budget,
  is a needs-you item offering "Restart MindFlock".
* A ceiling: on Linux with cgroup v2 and a systemd user manager, each
  shared server is moved into its own transient scope
  (``mindflock-helper-<name>-<pid>.scope`` in ``app-mindflock_helpers.slice``
  — NOT ``app-mindflock.slice``, whose every scope the agents' governor
  treats as an agent) with ``MemoryHigh`` at its budget: a runaway is slowed
  and its memory reclaimed rather than taking the machine. Soft only, never
  ``MemoryMax``: a hard cap's OOM kill would land in the middle of a call
  with nobody told; the bridge does restart a server that died on the next
  call, but a person would see a failed call and nothing else. The watch and
  the restart stay the protection where cgroups are not (macOS, Windows).

Never raises out of :func:`tick` / :func:`snapshot`; everything here reads
``/proc`` and the bridge's ``/health`` and is cheap (one scan a minute).
"""

from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Deque, Dict, Iterable, List, Optional, Tuple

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
#: Between two automatic restarts of one component.
AUTO_COOLDOWN_S = 600.0
#: Automatic restarts of one component in an hour before it is left to you.
AUTO_MAX_PER_HOUR = 3
#: A child of the server younger than this is a probe (git, tmux), not a
#: component.
MIN_AGE_S = 30.0
#: "Leave it alone" holds until the component grows this much more.
LEAVE_REGROW = 1.5
#: Recent actions kept for the popover and the API.
EVENTS_KEPT = 20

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
) -> Dict[str, Any]:
    """The raw inventory: ``{"components": [...], "source", "at"}`` with,
    per component, its pids, RSS (PSS where cheap), CPU ticks, age and
    children. Pure enough to test: every outside reading can be passed in
    (``health``: the bridge's ``/health``; ``panes``: the tmux pane pids by
    session; ``scan``: the process table)."""
    now = time.time() if now is None else now
    root = root or _mw.PROC_ROOT
    table, source = (scan or (lambda: _mw.scan(root)))()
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
            "calls": list(up.get("calls") or []),
            "last_used": up.get("last_used"),
            "last_done": up.get("last_done"),
            "sessions": int(up.get("sessions") or 0),
            "can_restart": "restart" in ((health or {}).get("features") or []),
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
        boot = _boot_time(root) if source == "proc" else None
        for child in kids.get(server_pid, ()):
            if child in claimed or child in agent_pids:
                continue
            p = table[child]
            if (
                boot is not None
                and p.start
                and now - (boot + p.start / _CLK) < MIN_AGE_S
            ):
                continue  # a probe (git, tmux), gone in a moment
            kind, name = _classify_child(p, _mw._argv(p, root))
            cid = kind if kind != "other" else "other:" + name
            claim(
                comp(cid, kind, name),
                [q for q in _subtree(child, kids) if q not in agent_pids],
            )

    boot = _boot_time(root) if source == "proc" else None
    out = []
    for c in comps.values():
        if not c.pids:
            continue
        rss_kb = sum(table[q].rss_kb for q in c.pids)
        pss_kb = None
        if source == "proc" and rss_kb < 2 * 1024 * 1024:  # PSS costs ~1 ms / 100 MB
            vals = [_mw._pss_kb(root, q) for q in c.pids]
            if all(v is not None for v in vals):
                pss_kb = sum(vals)  # type: ignore[arg-type]
        top = c.pids[0]
        p = table[top]
        age = None
        if boot is not None and p.start:
            age = max(0.0, now - (boot + p.start / _CLK))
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
                count=count,
                children=max(0, len(c.pids) - 1),
                rss_mb=round(rss_kb / 1024.0, 1),
                pss_mb=round(pss_kb / 1024.0, 1) if pss_kb is not None else None,
                age_s=round(age, 1) if age is not None else None,
                cpu_ticks=ticks,
            )
        )
    out.sort(key=lambda r: -r["rss_mb"])
    return {"components": out, "source": source, "at": now}


# --------------------------------------------------------------------------- #
# evaluating: CPU, growth, budgets, verdicts
# --------------------------------------------------------------------------- #
class _Watch:
    """What survives between ticks."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.hist: Dict[str, Deque[Tuple[float, float, bool]]] = {}
        self.cpu: Dict[Tuple[str, int, int], Tuple[int, float]] = {}
        self.auto: Dict[str, List[float]] = {}
        self.left: Dict[str, float] = {}  # id -> rss_mb when the person left it
        self.events: Deque[dict] = collections.deque(maxlen=EVENTS_KEPT)
        self.state: Dict[str, Any] = {
            "at": 0.0,
            "components": [],
            "asks": [],
            "total_mb": 0,
        }
        self.placed: Dict[Tuple[int, int], str] = {}  # (pid, start) -> scope unit


_W = _Watch()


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
    mb = c["rss_mb"]
    if mb > budget:
        return "over", "holding %s, over its %s budget" % (
            _mb_words(mb),
            _mb_words(budget),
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
) -> List[dict]:
    """The inventory's components with ``cpu_pct``, ``budget_mb``,
    ``state``, ``why`` and ``restartable``, updating the growth history.
    Biggest first."""
    now = inv.get("at") or time.time() if now is None else now
    out = []
    seen = set()
    with _W.lock:
        for c in inv.get("components") or []:
            c = dict(c)
            cid = c["id"]
            seen.add(cid)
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
            hist = _W.hist.get(cid)
            if hist is None or (hist and hist[-1][1] > c["rss_mb"] * 4 + 64):
                hist = _W.hist[cid] = collections.deque(maxlen=SERVER_GROWTH_SAMPLES)
            hist.append((now, float(c["rss_mb"]), bool(c.get("busy"))))
            budget = budget_mb(c["kind"], total_mb, overrides, c.get("count") or 1)
            samples = SERVER_GROWTH_SAMPLES if c["kind"] == "server" else GROWTH_SAMPLES
            grown = _growth(hist, samples)
            state, why = _verdict(c, budget, grown, now)
            restart_kind = KINDS.get(c["kind"], KINDS["other"])["restart"]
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
        for gone in [k for k in _W.hist if k not in seen]:
            _W.hist.pop(gone, None)
    out.sort(key=lambda r: -r["rss_mb"])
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
    from backend.providers import mcp_share

    return mcp_share.restart_server(name, if_idle=if_idle)


def _calls_words(c: dict) -> str:
    calls = [x for x in c.get("calls") or [] if x.get("state") == "running"] or list(
        c.get("calls") or []
    )
    if not calls:
        return ""
    x = calls[0]
    who = x.get("title") or x.get("client") or "a session"
    what = x.get("tool") or x.get("method") or "a call"
    age = x.get("age_s")
    mins = (
        " for %d min" % int(age // 60)
        if isinstance(age, (int, float)) and age >= 60
        else ""
    )
    more = " (+%d more)" % (len(calls) - 1) if len(calls) > 1 else ""
    return "%s's %s has been running%s%s" % (who, what, mins, more)


def _ask_for(c: dict, biggest: bool, distress: bool, now: float) -> Optional[dict]:
    """The needs-you item for a component that needs the person, or None."""
    if c["kind"] == "shared" and c["state"] == "over":
        reason = "%s is %s, and a call is still running, so MindFlock left it alone" % (
            c["label"],
            c["why"],
        )
        who = _calls_words(c)
        if who:
            reason += ": " + who
        actions = (
            ["restart_helper", "leave_helper"]
            if c.get("restartable")
            else ["leave_helper"]
        )
    elif c["kind"] == "server" and (
        (
            c["state"] == "over"
            and _growth(_W.hist.get(c["id"], ()), SERVER_GROWTH_SAMPLES) is not None
        )
        or c["rss_mb"] > 2 * c["budget_mb"]
    ):
        reason = (
            "MindFlock's own server holds %s (its budget is %s) and keeps growing; restarting it frees that, and open views reconnect"
            % (
                _mb_words(c["rss_mb"]),
                _mb_words(c["budget_mb"]),
            )
        )
        actions = ["restart_server", "leave_helper"]
    else:
        return None
    if distress and biggest:
        reason += ". Memory is short and this is the biggest thing MindFlock runs: it is why new sessions are waiting"
    left = _W.left.get(c["id"])
    if left is not None and c["rss_mb"] < left * LEAVE_REGROW:
        return None
    return {
        "key": "helper::" + c["id"],
        "id": c["id"],
        "kind": c["kind"],
        "label": c["label"],
        "mb": c["rss_mb"],
        "budget_mb": c["budget_mb"],
        "reason": reason,
        "actions": actions,
        "cause": bool(distress and biggest),
        "since": now,
    }


def _act(
    comps: List[dict],
    distress: bool,
    on: bool,
    now: float,
    restart_shared: Callable[[str, bool], dict],
) -> List[dict]:
    """Restart what is safe to; return the needs-you items for the rest."""
    biggest = comps[0]["id"] if comps else ""
    out = []
    prev = {a["id"]: a for a in _W.state.get("asks") or []}
    for c in comps:
        if (
            c["kind"] == "shared"
            and c["state"] == "over"
            and not c.get("busy")
            and on
            and c.get("restartable")
        ):
            with _W.lock:
                recent = [t for t in _W.auto.get(c["id"], []) if now - t < 3600.0]
                _W.auto[c["id"]] = recent
            if recent and now - recent[-1] < AUTO_COOLDOWN_S:
                continue
            if len(recent) >= AUTO_MAX_PER_HOUR:
                c = dict(
                    c,
                    why=c["why"]
                    + "; it has grown back %d times this hour" % len(recent),
                )
                ask = _ask_for(dict(c, busy=True), c["id"] == biggest, distress, now)
                if ask is not None:
                    ask["reason"] = (
                        "%s keeps growing back after MindFlock restarts it (%d times this hour): %s"
                        % (
                            c["label"],
                            len(recent),
                            c["why"],
                        )
                    )
                    out.append(ask)
                continue
            res = restart_shared(c["name"], True)
            if res.get("ok"):
                with _W.lock:
                    _W.auto.setdefault(c["id"], []).append(now)
                    _W.left.pop(c["id"], None)
                event = {
                    "at": now,
                    "id": c["id"],
                    "action": "restarted",
                    "auto": True,
                    "mb": c["rss_mb"],
                    "detail": "Restarted the %s shared server: it was holding %s with nothing running."
                    % (c["name"], _mb_words(c["rss_mb"])),
                }
                _note(event)
                _announce(event)
                continue
            if res.get("status") == 409:
                c = dict(c, busy=True)  # a call came in meanwhile: the person decides
            else:
                continue  # the bridge is gone or old: nothing to do this tick
        ask = _ask_for(c, c["id"] == biggest, distress, now)
        if ask is not None:
            if ask["id"] in prev:
                ask["since"] = prev[ask["id"]].get("since", now)
            out.append(ask)
    return out


# --------------------------------------------------------------------------- #
# the ceiling: a soft MemoryHigh scope per shared server (Linux, systemd)
# --------------------------------------------------------------------------- #
#: The slice the helper scopes live in: a SIBLING of app-mindflock.slice,
#: whose every scope the agents' governor (core.agent_cgroups) caps.
HELPER_SLICE = "app-mindflock_helpers.slice"
_UNIT_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def ceiling_enabled() -> bool:
    if not sys.platform.startswith("linux") or not os.path.exists(
        "/sys/fs/cgroup/cgroup.controllers"
    ):
        return False
    try:
        from backend.web.core import restart as _restart

        if _restart._under_pytest():
            return False
    except Exception:  # noqa: BLE001
        pass
    if not shutil.which("busctl"):
        return False
    try:
        from backend.providers import agent_limits

        return bool(agent_limits.scope_available())
    except Exception:  # noqa: BLE001
        return False


def scope_argv(unit: str, pids: List[int], high_bytes: int) -> List[str]:
    """``busctl`` creating transient scope ``unit`` around the EXISTING
    ``pids`` with a soft ``MemoryHigh`` (what ``systemd-run --scope`` does
    for a new command; the D-Bus call is the only way to adopt running
    processes)."""
    return [
        "busctl",
        "--user",
        "call",
        "org.freedesktop.systemd1",
        "/org/freedesktop/systemd1",
        "org.freedesktop.systemd1.Manager",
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


def _place(comps: List[dict], run: Callable[[List[str]], int]) -> None:
    """Put each shared server not yet placed into its own soft-capped scope."""
    live = set()
    for c in comps:
        if c["kind"] != "shared":
            continue
        key = (int(c["pid"]), int(c.get("start") or 0))
        live.add(key)
        if key in _W.placed:
            c["ceiling_mb"] = c["budget_mb"]
            continue
        unit = "mindflock-helper-%s-%d.scope" % (
            _UNIT_SAFE.sub("_", c["name"])[:60],
            c["pid"],
        )
        try:
            rc = run(
                scope_argv(unit, list(c["pids"]), int(c["budget_mb"]) * 1024 * 1024)
            )
        except Exception:  # noqa: BLE001
            rc = 1
        _W.placed[key] = unit if rc == 0 else ""
        if rc == 0:
            c["ceiling_mb"] = c["budget_mb"]
            _mw._info(
                "self-watch: %s capped softly at %d MB (%s)",
                c["label"],
                c["budget_mb"],
                unit,
            )
    for gone in [k for k in _W.placed if k not in live]:
        _W.placed.pop(gone, None)


def _busctl(argv: List[str]) -> int:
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
    try:
        from backend.providers import mcp_share

        return mcp_share.bridge_health()
    except Exception:  # noqa: BLE001
        return None


def tick(
    srv=None,
    *,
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
    now: Optional[float] = None,
) -> dict:
    """Measure, evaluate, act; publish and return the state. Every outside
    reading and effect can be passed in (tests); by default the real ones."""
    now = time.time() if now is None else now
    on = setting_on() if on is None else on
    inv = inventory(
        server_pid=os.getpid() if server_pid is None else server_pid,
        health=_health() if health is None else health,
        panes=_mw.pane_pids() if panes is None else panes,
        titles=_session_titles(srv) if srv is not None else {},
        now=now,
        scan=scan,
    )
    total = _total_mb() if total_mb is None else total_mb
    comps = evaluate(inv, total, _overrides() if overrides is None else overrides, now)
    low = _distress() if distress is None else distress
    asks_now = _act(comps, low, on, now, restart_shared or _restart_shared)
    if on and (place is not None or ceiling_enabled()):
        _place(comps, place or _busctl)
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
        "own_mb": round(sum(c["rss_mb"] for c in comps), 1),
        "agents_mb": agents,
        "asks": asks_now,
        "source": inv.get("source"),
    }
    with _W.lock:
        _W.state = state
    return snapshot()


def snapshot() -> dict:
    """The last tick's state plus recent actions (``GET /api/self/memory``)."""
    with _W.lock:
        st = dict(_W.state)
        st["events"] = list(_W.events)
    st["components"] = [
        {k: v for k, v in c.items() if k != "start"} for c in st.get("components") or []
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
        "mb": c["rss_mb"],
        "detail": "Restarted the %s shared server: it was holding %s."
        % (c["name"], _mb_words(c["rss_mb"])),
    }
    _note(event)
    with _W.lock:
        _W.state["asks"] = [a for a in _W.state.get("asks") or [] if a.get("id") != cid]
        _W.left.pop(cid, None)
    return 200, {"ok": True, "restarted": res.get("restarted") or [], "event": event}


def leave(cid: str) -> Tuple[int, dict]:
    """The person's "Leave it alone": no item about it until it grows by half again."""
    c = _component(cid)
    if c is None:
        return 404, {"error": "MindFlock is not running %s" % cid}
    with _W.lock:
        _W.left[cid] = float(c["rss_mb"])
        _W.state["asks"] = [a for a in _W.state.get("asks") or [] if a.get("id") != cid]
    _note(
        {
            "at": time.time(),
            "id": cid,
            "action": "left",
            "mb": c["rss_mb"],
            "detail": "Left %s alone at %s." % (c["label"], _mb_words(c["rss_mb"])),
        }
    )
    return 200, {"ok": True}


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
                _mb_words(float(c.get("rss_mb") or 0)),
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
    try:
        from backend.web.core import restart as _restart

        return not _restart._under_pytest()
    except Exception:  # noqa: BLE001
        return True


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
    print(json.dumps(tick(server_pid=-1), indent=2, default=str))
