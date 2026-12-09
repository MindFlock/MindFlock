"""Detected listening ports per session (PLAN #27, first part).

An agent starts a dev server (``npm run dev``, ``uvicorn``, ``python -m
http.server``) inside its session; this module tells the UI which TCP ports
the processes in that session's tmux pane trees are LISTENING on, so the row
can show a chip with a click-to-open link.

How (Linux only, stdlib only):

1. ``tmux list-panes -a`` gives each session's pane pids
   (:func:`backend.web.core.memory_watch.pane_pids`, shared with the memory
   sampler).
2. One ``/proc/<pid>/stat`` scan gives the process table; each pane's
   descendants are its tree (the sampler's ``_scan_proc`` / ``_children_map``).
3. ``/proc/net/tcp`` and ``/proc/net/tcp6`` list the sockets in state LISTEN
   (``0A``) with their inode; ``/proc/<pid>/fd/*`` links named
   ``socket:[<inode>]`` say which process holds which one.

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

Elsewhere (macOS, Windows, a Linux without ``/proc/net/tcp``):
:func:`supported` is False and every row is None — the UI shows nothing.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple

#: Seconds a reading stays fresh before a row asks for a new one.
TTL_SECONDS = 5.0
#: A session whose row was asked for this recently is scanned on refresh.
WANTED_SECONDS = 30.0
#: At most this many ports per session reach the row (lowest first).
MAX_PORTS = 12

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


def enabled() -> bool:
    """Whether rows carry detected ports at all."""
    if ENABLED is not None:
        return bool(ENABLED)
    if os.environ.get("MINDFLOCK_DETECT_PORTS", "1") == "0":
        return False
    return "pytest" not in sys.modules


def supported(root: Optional[str] = None) -> bool:
    """Linux with a readable ``/proc/net/tcp``: the only system this reads."""
    root = root or PROC_ROOT
    if not sys.platform.startswith("linux") and root == "/proc":
        return False
    return os.path.exists(os.path.join(root, "net", "tcp"))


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
    listeners = listening_sockets(root)
    if not listeners or not panes:
        return out
    table = mw._scan_proc(root) or {}
    kids = mw._children_map(table)
    skip_ports = {int(p) for p in exclude_ports if p}
    skip_inodes: Set[int] = set()
    for pid in exclude_pids:
        skip_inodes |= socket_inodes(int(pid), root)
    #: inode -> {title: proc comm}
    owners: Dict[int, Dict[str, str]] = {}
    for title, pane_pids in panes.items():
        for pid, comm in _tree(pane_pids, kids, table):
            for ino in socket_inodes(pid, root) & listeners.keys():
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


def _kick(now: float) -> None:
    """Start one background refresh when the reading is stale (never two)."""
    with _LOCK:
        stale = now - _AT["at"] > TTL_SECONDS and bool(_WANTED)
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
    _REFRESHING.clear()
