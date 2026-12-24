"""Detected listening ports per session (PLAN #27, first part).

An agent starts a dev server (``npm run dev``, ``uvicorn``, ``python -m
http.server``) inside its session; this module tells the UI which TCP ports
the processes in that session's tmux pane trees are LISTENING on, so the row
can show a chip with a click-to-open link.

How (stdlib only; one reader per system, :func:`source`):

1. ``tmux list-panes -a`` gives each session's pane pids
   (:func:`backend.web.core.memory_watch.pane_pids`, shared with the memory
   sampler).
2. One ``/proc/<pid>/stat`` scan gives the process table; each pane's
   descendants are its tree (the sampler's ``_scan_proc`` / ``_children_map``).
3. Linux: ``/proc/net/tcp`` and ``/proc/net/tcp6`` list the sockets in
   state LISTEN (``0A``) with their inode; ``/proc/<pid>/fd/*`` links named
   ``socket:[<inode>]`` say which process holds which one.
   macOS (and a Linux without ``/proc/net/tcp``): ONE ``lsof -nP -iTCP
   -sTCP:LISTEN -F pn`` names each listening socket's pid and address; the
   process table comes from :func:`memory_watch.scan` (psutil, else ``ps``).
   Windows: ONE ``netstat -ano -p TCP`` (and ``-p TCPv6``) does the same; a
   listener is told by its ``0.0.0.0:0`` / ``[::]:0`` foreign address, so a
   localized state word never matters.

What is never listed:

* MindFlock's own server: any socket this process holds, and the server port
  (:func:`backend.providers.mcp_attach.server_port`), wherever it shows up;
* a socket held by processes of MORE than one session (an inherited listener
  shared across trees): it belongs to no single session, so neither shows it.

Cost: nothing runs on the instances tick. :func:`row` is a dict lookup. A
client says which sessions it is showing (:func:`watch`, ``POST
/api/session-ports/visible``, from the rows on screen); only those are
scanned, in ONE background thread (never two at once), at most every
:data:`TTL_SECONDS`, until no client has asked for them for
:data:`WANTED_SECONDS`. A session nobody looks at is never scanned.

The whole fleet at once (``GET /api/ports``, :func:`fleet`): every own
session is scanned in one pass, on demand, and the answer is kept for
:data:`FLEET_TTL_SECONDS`. Nothing scans unless a client asks, and the web
UI asks only while its window is visible, so with no window open there is no
scan (each scan logs one ``session-ports:`` line to the server log).

Elsewhere (no reader: no ``/proc/net/tcp``, ``lsof`` or ``netstat``):
:func:`supported` is False and every row is None — the UI shows nothing.
"""

from __future__ import annotations

import ipaddress
import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

#: Seconds a reading stays fresh before a row asks for a new one (``/proc``:
#: a few file reads). A reader that runs a tool (``lsof``, ``netstat``) keeps
#: a reading for :data:`FLEET_TTL_SECONDS` instead.
TTL_SECONDS = 5.0
#: A session whose row was asked for this recently is scanned on refresh.
WANTED_SECONDS = 30.0
#: At most this many ports per session reach the row (lowest first).
MAX_PORTS = 12
#: Seconds a whole-fleet reading (``GET /api/ports``) is served from cache.
FLEET_TTL_SECONDS = 30.0
#: Seconds one ``lsof`` / ``netstat`` run may take before it is given up.
TOOL_TIMEOUT = 10

#: The ``/proc`` this module reads (a test seam: point it at a fake tree).
PROC_ROOT = "/proc"

#: Test seam: None = on, except under pytest or ``MINDFLOCK_DETECT_PORTS=0``.
ENABLED: Optional[bool] = None

#: TCP state LISTEN in ``/proc/net/tcp*``.
_LISTEN = "0A"

_LOCK = threading.Lock()
#: title -> [{"port", "loopback", "proc"}]
_STATE: Dict[str, List[dict]] = {}
_AT = {"at": 0.0}
#: title -> last time its row was asked for
_WANTED: Dict[str, float] = {}
_REFRESHING = threading.Event()
#: Memo of :func:`_runs_a_tool` (row() is called per row on every tick).
_TOOL_READER: Dict[str, bool] = {}


def enabled() -> bool:
    """Whether rows carry detected ports at all."""
    if ENABLED is not None:
        return bool(ENABLED)
    if os.environ.get("MINDFLOCK_DETECT_PORTS", "1") == "0":
        return False
    return "pytest" not in sys.modules


def source(root: Optional[str] = None) -> str:
    """Which reader this system uses: ``"proc"`` (Linux ``/proc/net/tcp``),
    ``"lsof"`` (macOS, or a Linux without it), ``"netstat"`` (Windows), or
    ``""`` (none: nothing is detected). A ``root`` other than ``/proc`` is a
    test's fake tree: only ``"proc"`` or ``""``."""
    root = root or PROC_ROOT
    has_proc = os.path.exists(os.path.join(root, "net", "tcp"))
    if root != "/proc":
        return "proc" if has_proc else ""
    if sys.platform.startswith("linux") and has_proc:
        return "proc"
    if sys.platform == "win32":
        return "netstat" if shutil.which("netstat") else ""
    return "lsof" if shutil.which("lsof") else ""


def supported(root: Optional[str] = None) -> bool:
    """Whether this system has a reader (:func:`source`)."""
    return bool(source(root))


# --------------------------------------------------------------------------- #
# /proc readers
# --------------------------------------------------------------------------- #
def _hex_addr_is_loopback(addr: str) -> bool:
    """Whether a ``/proc/net/tcp*`` local address (hex, host byte order per
    32-bit word) is a loopback address: 127.0.0.0/8, ``::1`` or a v4-mapped
    ``::ffff:127.x.x.x``."""
    if len(addr) == 8:  # IPv4, little-endian on every Linux MindFlock runs on
        try:
            return bytes.fromhex(addr)[::-1][0] == 127
        except ValueError:
            return False
    if len(addr) == 32:
        words = [addr[i : i + 8] for i in range(0, 32, 8)]
        try:
            raw = b"".join(bytes.fromhex(w)[::-1] for w in words)
        except ValueError:
            return False
        if raw == b"\0" * 15 + b"\x01":
            return True
        if raw[:12] == b"\0" * 10 + b"\xff\xff":
            return raw[12] == 127
    return False


def listening_sockets(root: Optional[str] = None) -> Dict[int, Tuple[int, bool]]:
    """``{inode: (port, loopback_only)}`` of every TCP socket in LISTEN, v4
    and v6. ``{}`` when the tables can't be read."""
    root = root or PROC_ROOT
    out: Dict[int, Tuple[int, bool]] = {}
    for name in ("tcp", "tcp6"):
        try:
            with open(os.path.join(root, "net", name), encoding="ascii") as fh:
                lines = fh.read().splitlines()[1:]
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10 or parts[3] != _LISTEN:
                continue
            addr, _, port_hex = parts[1].rpartition(":")
            try:
                port, inode = int(port_hex, 16), int(parts[9])
            except ValueError:
                continue
            if inode and port:
                out[inode] = (port, _hex_addr_is_loopback(addr))
    return out


def socket_inodes(pid: int, root: Optional[str] = None) -> Set[int]:
    """Socket inodes ``pid`` holds open (``/proc/<pid>/fd/*`` →
    ``socket:[N]``). Empty when the fd table can't be read (gone, or another
    user's process)."""
    root = root or PROC_ROOT
    fd_dir = os.path.join(root, str(pid), "fd")
    try:
        names = os.listdir(fd_dir)
    except OSError:
        return set()
    found: Set[int] = set()
    for n in names:
        try:
            target = os.readlink(os.path.join(fd_dir, n))
        except OSError:
            continue
        if target.startswith("socket:[") and target.endswith("]"):
            try:
                found.add(int(target[8:-1]))
            except ValueError:
                continue
    return found


# --------------------------------------------------------------------------- #
# lsof (macOS) and netstat (Windows) readers: pid -> listening addresses
# --------------------------------------------------------------------------- #
def _split_addr(text: str) -> Optional[Tuple[str, int]]:
    """``"127.0.0.1:5173"``, ``"*:5173"``, ``"[::1]:5173"`` →
    ``(host, port)``; None when it doesn't parse or the port is 0."""
    host, sep, port_s = text.strip().rpartition(":")
    if not sep or not port_s.isdigit():
        return None
    port = int(port_s)
    if not 0 < port < 65536:
        return None
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    return host, port


def _text_addr_is_loopback(host: str) -> bool:
    """Whether a printed local address is loopback only: 127.0.0.0/8,
    ``::1``, a v4-mapped ``::ffff:127.x.x.x`` or ``localhost``. A wildcard
    (``*``, ``0.0.0.0``, ``::``) and any other address are not."""
    host = host.split("%", 1)[0]  # an IPv6 zone: fe80::1%en0
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.is_loopback:
        return True
    mapped = getattr(ip, "ipv4_mapped", None)
    return bool(mapped and mapped.is_loopback)


def parse_lsof(text: str) -> Dict[int, List[Tuple[str, int, bool]]]:
    """``lsof -nP -iTCP -sTCP:LISTEN -F pn`` output → ``{pid: [(host, port,
    loopback)]}``. Field lines: ``p<pid>`` starts a process, ``n<addr>``
    names one of its sockets (``f<fd>`` and anything else is skipped)."""
    out: Dict[int, List[Tuple[str, int, bool]]] = {}
    pid: Optional[int] = None
    for line in (text or "").splitlines():
        tag, val = line[:1], line[1:]
        if tag == "p":
            pid = int(val) if val.isdigit() else None
        elif tag == "n" and pid is not None:
            # A connected socket reads "a:1->b:2"; LISTEN never does.
            if "->" in val:
                continue
            got = _split_addr(val)
            if got:
                host, port = got
                out.setdefault(pid, []).append(
                    (host, port, _text_addr_is_loopback(host))
                )
    return out


_WILDCARD_FOREIGN = {"0.0.0.0:0", "[::]:0", "*:*", "[::0]:0"}


def parse_netstat(text: str) -> Dict[int, List[Tuple[str, int, bool]]]:
    """``netstat -ano`` output (Windows) → ``{pid: [(host, port,
    loopback)]}`` of TCP listeners. A row is ``Proto Local Foreign State
    PID``; a listener's foreign address is ``0.0.0.0:0`` / ``[::]:0`` (the
    state word is localized, so it is not read)."""
    out: Dict[int, List[Tuple[str, int, bool]]] = {}
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) != 5 or not parts[0].upper().startswith("TCP"):
            continue
        if parts[2] not in _WILDCARD_FOREIGN or not parts[4].isdigit():
            continue
        got = _split_addr(parts[1])
        pid = int(parts[4])
        if got and pid:
            host, port = got
            out.setdefault(pid, []).append((host, port, _text_addr_is_loopback(host)))
    return out


def _run_text(argv: List[str]) -> str:
    """stdout of ``argv`` (capped at :data:`TOOL_TIMEOUT`), ``""`` on any
    failure. lsof exits 1 when nothing matches: its output still counts."""
    try:
        from backend.web.core import proc as _proc

        res = _proc.run_capped(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=TOOL_TIMEOUT,
        )
    except Exception:  # noqa: BLE001
        return ""
    if res.returncode not in (0, 1):
        return ""
    return (res.stdout or b"").decode("utf-8", "replace")


def _lsof_text() -> str:
    """The lsof reading (a test seam)."""
    return _run_text(["lsof", "-w", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pn"])


def _netstat_text() -> str:
    """The netstat reading, v4 then v6 (a test seam)."""
    return "\n".join(
        _run_text(["netstat", "-ano", "-p", proto]) for proto in ("TCP", "TCPv6")
    )


def _pid_readings(
    by_pid: Dict[int, List[Tuple[str, int, bool]]],
) -> Tuple[Dict[str, Tuple[int, bool]], Callable[[int], Set[str]]]:
    """A pid-keyed reading as :func:`scan` wants it: ``({socket key: (port,
    loopback)}, pid -> its socket keys)``. A socket's key is its printed
    ``host:port`` (one listener per address and port)."""
    listeners: Dict[str, Tuple[int, bool]] = {}
    held: Dict[int, Set[str]] = {}
    for pid, socks in by_pid.items():
        for host, port, loopback in socks:
            key = "%s:%d" % (host, port)
            listeners[key] = (port, loopback)
            held.setdefault(pid, set()).add(key)
    return listeners, lambda pid: held.get(pid, set())


def _readings(root: str, how: str):
    """``(listeners, held_by, process table)`` for reader ``how``."""
    from backend.web.core import memory_watch as mw

    if how == "proc":
        listeners = listening_sockets(root)
        if not listeners:
            return {}, None, {}
        return (
            listeners,
            (lambda pid: socket_inodes(pid, root)),
            (mw._scan_proc(root) or {}),
        )
    if how == "lsof":
        by_pid = parse_lsof(_lsof_text())
    elif how == "netstat":
        by_pid = parse_netstat(_netstat_text())
    else:
        return {}, None, {}
    if not by_pid:
        return {}, None, {}
    listeners, held = _pid_readings(by_pid)
    return listeners, held, mw.scan()[0]


def _tree(
    roots: Iterable[int], kids: Dict[int, List[int]], table
) -> List[Tuple[int, str]]:
    """``[(pid, comm)]`` of ``roots`` and all their descendants."""
    out: List[Tuple[int, str]] = []
    seen: Set[int] = set()
    stack = [r for r in roots if r in table]
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        out.append((pid, table[pid].comm))
        stack.extend(k for k in kids.get(pid, ()) if k in table)
    return out


def scan(
    panes: Dict[str, List[int]],
    *,
    root: Optional[str] = None,
    exclude_ports: Iterable[int] = (),
    exclude_pids: Iterable[int] = (),
) -> Dict[str, List[dict]]:
    """``{title: [{"port", "loopback", "proc"}]}`` for ``panes`` (``{title:
    [pane pid, …]}``), lowest port first, at most :data:`MAX_PORTS` each.

    A socket held by ``exclude_pids`` (the server itself), a port in
    ``exclude_ports`` (the server's port) and a socket held in more than one
    session's tree are left out."""
    from backend.web.core import memory_watch as mw

    root = root or PROC_ROOT
    out: Dict[str, List[dict]] = {t: [] for t in panes}
    if not panes:
        return out
    how = source(root)
    listeners, held_by, table = _readings(root, how)
    if not listeners or held_by is None:
        return out
    kids = mw._children_map(table)
    skip_ports = {int(p) for p in exclude_ports if p}
    skip_inodes: Set = set()
    for pid in exclude_pids:
        skip_inodes |= held_by(int(pid))
    #: socket (inode, or host:port) -> {title: proc comm}
    owners: Dict[object, Dict[str, str]] = {}
    for title, pane_pids in panes.items():
        for pid, comm in _tree(pane_pids, kids, table):
            for ino in held_by(pid) & listeners.keys():
                owners.setdefault(ino, {}).setdefault(title, comm)
    per: Dict[str, Dict[int, dict]] = {t: {} for t in panes}
    for ino, by_title in owners.items():
        if len(by_title) != 1 or ino in skip_inodes:
            continue
        port, loopback = listeners[ino]
        if port in skip_ports:
            continue
        ((title, comm),) = by_title.items()
        have = per[title].get(port)
        if have is None:
            per[title][port] = {"port": port, "loopback": loopback, "proc": comm}
        elif not loopback:
            # Listening on v4 loopback AND a wildcard: reachable from afar.
            have["loopback"] = False
    for title, ports in per.items():
        out[title] = [ports[p] for p in sorted(ports)][:MAX_PORTS]
    return out


# --------------------------------------------------------------------------- #
# the cached reading the instances tick reads
# --------------------------------------------------------------------------- #
def _server_ports() -> List[int]:
    try:
        from backend.providers.mcp_attach import server_port

        return [int(server_port())]
    except Exception:  # noqa: BLE001
        return []


def refresh(titles: Iterable[str]) -> Dict[str, List[dict]]:
    """Scan ``titles`` now (blocking: run it off the event loop) and publish
    the result. Titles with no live panes read as ``[]``."""
    from backend.session import tmux
    from backend.web.core import memory_watch as mw

    titles = [t for t in titles if t]
    by_name = mw.pane_pids() if titles else {}
    panes = {t: by_name.get(tmux.to_mindflock_tmux_name(t), []) for t in titles}
    res = scan(panes, exclude_ports=_server_ports(), exclude_pids=[os.getpid()])
    with _LOCK:
        _STATE.update(res)
        _AT["at"] = time.time()
    return res


# --------------------------------------------------------------------------- #
# the whole fleet at once (GET /api/ports)
# --------------------------------------------------------------------------- #
#: One fleet scan at a time; a second caller waits for it and reads its answer.
_FLEET_LOCK = threading.Lock()
#: {"at": epoch of the last fleet scan (0 = never), "sessions": {title: [...]},
#:  "ms": how long it took}
_FLEET: Dict[str, object] = {"at": 0.0, "sessions": {}, "ms": None}


def _info(fmt: str, *args) -> None:
    try:
        from backend import log

        logger = log.InfoLog or log.ErrorLog
        if logger is not None:
            logger.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


def fleet(titles: Iterable[str], now: Optional[float] = None) -> dict:
    """Every listed session's listening ports: ``{"supported", "source",
    "at", "ttl", "sessions": {title: [{"port", "loopback", "proc"}]}}``
    (only sessions with at least one port).

    Blocking (run it off the event loop). The reading is reused for
    :data:`FLEET_TTL_SECONDS`; after that the next call scans every title it
    is given in one pass. A title the cached reading never saw reads as no
    ports until then. Off or unsupported: ``supported`` False, no scan."""
    titles = [str(t) for t in titles if t]
    how = source() if enabled() else ""
    if not how:
        return {
            "supported": False,
            "source": "",
            "at": None,
            "ttl": FLEET_TTL_SECONDS,
            "sessions": {},
        }
    with _FLEET_LOCK:
        now = time.time() if now is None else now
        at = float(_FLEET["at"] or 0.0)
        if not at or now - at >= FLEET_TTL_SECONDS or now < at:
            t0 = time.monotonic()
            res = refresh(titles)
            ms = int((time.monotonic() - t0) * 1000)
            found = sum(len(v) for v in res.values())
            _FLEET.update(at=now, sessions=res, ms=ms)
            _info(
                "session-ports: scanned %d sessions with %s in %d ms; listening ports: %d",
                len(titles),
                how,
                ms,
                found,
            )
        cached: Dict[str, List[dict]] = _FLEET["sessions"]  # type: ignore[assignment]
        at = float(_FLEET["at"] or 0.0)
    return {
        "supported": True,
        "source": how,
        "at": at,
        "ttl": FLEET_TTL_SECONDS,
        "sessions": {t: [dict(p) for p in cached[t]] for t in titles if cached.get(t)},
    }


def _refresh_wanted() -> None:
    try:
        now = time.time()
        with _LOCK:
            for t in [t for t, at in _WANTED.items() if now - at > WANTED_SECONDS]:
                _WANTED.pop(t, None)
                _STATE.pop(t, None)
            wanted = list(_WANTED)
        refresh(wanted)
    except Exception:  # noqa: BLE001 — a chip never breaks anything
        pass
    finally:
        _REFRESHING.clear()


def _runs_a_tool() -> bool:
    """Whether this system's reader spawns ``lsof`` / ``netstat`` (cached)."""
    got = _TOOL_READER.get("v")
    if got is None:
        got = _TOOL_READER["v"] = source() in ("lsof", "netstat")
    return got


def _kick(now: float) -> None:
    """Start one background refresh when the reading is stale (never two)."""
    with _LOCK:
        age = now - _AT["at"]
        stale = age > TTL_SECONDS and bool(_WANTED)
    if stale and age <= FLEET_TTL_SECONDS and _runs_a_tool():
        stale = False
    if not stale or _REFRESHING.is_set():
        return
    _REFRESHING.set()
    try:
        threading.Thread(
            target=_refresh_wanted, name="session-ports", daemon=True
        ).start()
    except Exception:  # noqa: BLE001
        _REFRESHING.clear()


def watch(titles: Iterable[str], now: Optional[float] = None) -> int:
    """A client is showing these sessions: keep their ports read for the
    next :data:`WANTED_SECONDS` (``POST /api/session-ports/visible``).
    Returns how many are watched. Never blocks: the scan runs in a thread."""
    if not enabled() or not supported():
        return 0
    now = time.time() if now is None else now
    with _LOCK:
        for t in titles:
            if t:
                _WANTED[str(t)] = now
        n = len(_WANTED)
    _kick(now)
    return n


def row(title: str, now: Optional[float] = None) -> Optional[List[dict]]:
    """The session row's ``listening`` field: ``[{"port", "loopback",
    "proc"}]`` (lowest port first), or None (off, unsupported, no client
    showing this session, not read yet, or nothing listening). A dict
    lookup: no I/O on the caller's thread — a stale reading of a watched
    session starts one background refresh."""
    if not enabled():
        return None
    now = time.time() if now is None else now
    with _LOCK:
        at = _WANTED.get(title)
        if at is None or now - at > WANTED_SECONDS:
            return None
        got = _STATE.get(title)
    _kick(now)
    return [dict(p) for p in got] if got else None


def _reset_for_tests() -> None:
    with _LOCK:
        _STATE.clear()
        _WANTED.clear()
        _AT["at"] = 0.0
    with _FLEET_LOCK:
        _FLEET.update(at=0.0, sessions={}, ms=None)
    _TOOL_READER.clear()
    _REFRESHING.clear()
