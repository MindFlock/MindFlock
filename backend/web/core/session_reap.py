"""What a closed session left running ends with it — only what its AGENT
started, and never a program that serves a port.

Measured on 2026-12-29: a worker closed long before had left a process
running in its folder, which kept that folder from every cleanup for ever.

**Whose** (:func:`panes`, read BEFORE the tmux session is killed): the
process tree of each of the session's panes — the pane's own process and
every descendant, as ``ppid`` links them at that moment — each recorded
with its start time and its executable's full path, together with the boot
it was read in (``/proc/sys/kernel/random/boot_id``, ``kern.boottime``),
and apart (``left``) what had left the tree already (``nohup`` and a double
fork, ``setsid``) while its own environment still names the pane. Only what
is still in the AGENT's pane's tree is the session's to end (``own``): what
left the tree was detached on purpose (a long job asked to outlive the
session) and is only listed, like what was started in the Shell tab, which
is the person's. Nothing is ever found by a name or a pattern; a name
only ever spares (an editor, a pager, a multiplexer: :func:`kept_program`).

**When** (:func:`find`): a capture made in another boot (or with no boot)
ends nothing, and is dropped — pids and clocks start again after a reboot.
A recorded process still counts only while its start time is the recorded
one (a recycled pid never does), it started after the session was made, it
is this user's, and it is no MindFlock server, no parent of one and nothing
one started (:func:`_spared`).

**Never a server** (:func:`judge`): a program that listens — on a TCP port,
or on a socket with a name (a database, a dev server, tmux, an editor's
server) — is left running, whoever started it, and so is one MindFlock
can't tell about (:func:`listening`) or whose program can't be read; so
is an editor, a pager or a multiplexer (it may hold unsaved text, or other
sessions), even in the pane's tree (:func:`kept_program`). What
is left is listed (:func:`left_running`) for Tidy up, with its port and
an End it (:func:`end_left`, the person's press).

**How** (:func:`end`): SIGTERM, a grace, SIGKILL — each signal only while
the start time still matches, through ``core.removals``. Never raises.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

#: Between SIGTERM and SIGKILL: time to save and exit cleanly.
GRACE_S = 10.0
#: A process this much older than the session's creation still counts
#: (clocks of ``ps`` and of the record differ by rounding).
SLACK_S = 5.0

Proc = Tuple[int, float]  # (pid, start time, epoch seconds)


def _run(argv: List[str], timeout: float = 10.0) -> Optional[str]:
    try:
        r = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def boot_id() -> str:
    """This boot's identity, "" when it can't be read."""
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as fh:
            return fh.read().strip()
    except OSError:
        pass
    if sys.platform == "darwin":
        out = _run(["sysctl", "-n", "kern.boottime"])
        if out and "sec" in out:
            return out.split("}")[0].strip()
    return ""


def _norm(path: str) -> str:
    path = (path or "").strip()
    if not path:
        return ""
    try:
        return os.path.realpath(path)
    except (OSError, ValueError):
        return os.path.normpath(path)


def _socket_of(tmux_env: str) -> str:
    return _norm(tmux_env.rsplit(",", 2)[0]) if tmux_env else ""


def _exe(pid: int) -> str:
    """The full path of the process's executable, "" when it can't be read."""
    try:
        return os.readlink("/proc/%d/exe" % pid)
    except OSError:
        pass
    if sys.platform == "darwin":
        try:
            import ctypes

            buf = ctypes.create_string_buffer(4096)
            lib = ctypes.CDLL("/usr/lib/libproc.dylib")
            if lib.proc_pidpath(pid, buf, 4096) > 0:
                return buf.value.decode("utf-8", "replace")
        except (OSError, AttributeError):
            pass
    return ""


def command(pid: int) -> str:
    """The basename of the process's executable, "" when it can't be read."""
    return os.path.basename(_exe(pid))


def shown_name(exe: str, cmd: str = "") -> str:
    """The name a person knows a program by: the first word of its command
    line (``vim``, ``python3``, ``editor``) when that word leads to the
    program file only through links (Debian's vim is vim.basic, python3 is
    python3.13), else the program file's own name. The file, never this
    name, decides what a program is (:func:`kept_program`): a command line
    that merely says ``vim`` names nothing it doesn't lead to."""
    real = os.path.basename(exe or "")
    words = str(cmd or "").split()
    first = words[0].lstrip("-") if words else ""  # "-zsh": a login shell
    typed = os.path.basename(first)
    if not real or not typed or typed == real:
        return real
    import shutil

    where = first if os.sep in first else shutil.which(typed)
    try:
        if where and os.path.realpath(where) == os.path.realpath(exe):
            return typed
    except (OSError, ValueError):
        pass
    return real


# --------------------------------------------------------------------------- #
# Reading processes
# --------------------------------------------------------------------------- #
def _linux_rows() -> Optional[List[dict]]:
    """``[{"pid", "ppid", "start", "cmd", "pane", "tmux"}]`` of this user's
    processes from ``/proc``; None without it."""
    if not os.path.isdir("/proc/self"):
        return None
    try:
        with open("/proc/uptime") as fh:
            uptime = float(fh.read().split()[0])
        hz = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    except (OSError, ValueError):
        return None
    boot = time.time() - uptime
    me = os.getuid()
    out = []
    for n in os.listdir("/proc"):
        if not n.isdigit():
            continue
        base = "/proc/" + n
        try:
            if os.stat(base).st_uid != me:
                continue
            with open(base + "/stat", "rb") as fh:
                raw = fh.read().decode("ascii", "replace")
            fields = raw[raw.rindex(")") + 2 :].split()
            row = {"pid": int(n), "ppid": int(fields[1])}
            row["start"] = boot + int(fields[19]) / float(hz)
        except (OSError, ValueError, IndexError):
            continue
        try:
            with open(base + "/cmdline", "rb") as fh:
                row["cmd"] = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
            with open(base + "/environ", "rb") as fh:
                for item in fh.read().split(b"\0"):
                    k, _, v = item.partition(b"=")
                    if k == b"TMUX_PANE":
                        row["pane"] = v.decode("utf-8", "replace")
                    elif k == b"TMUX":
                        row["tmux"] = v.decode("utf-8", "replace")
        except OSError:
            pass
        out.append(row)
    return out


def _lstart(text: str) -> Optional[float]:
    try:
        return time.mktime(
            time.strptime(" ".join(text.split()), "%a %b %d %H:%M:%S %Y")
        )
    except (ValueError, OverflowError):
        return None


def _ps_rows() -> Optional[List[dict]]:
    """The same from ``ps`` (macOS, BSD). The environment (``ps -E``, which
    a Mac prints only for programs outside /bin and /usr) is read apart
    from the command line, which is read alone: every process a session
    starts carries MindFlock's environment, and read together each would
    pass for a MindFlock server."""
    if sys.platform == "win32" or not hasattr(os, "getuid"):
        return None
    uid = str(os.getuid())
    table = _run(["ps", "-ww", "-U", uid, "-o", "pid=,ppid=,lstart=,command="], 20)
    if table is None:
        return None
    out: Dict[int, dict] = {}
    for line in table.splitlines():
        parts = line.split(None, 7)
        if len(parts) < 7 or not parts[0].isdigit() or not parts[1].isdigit():
            continue
        start = _lstart(" ".join(parts[2:7]))
        if start is not None:
            row = {"pid": int(parts[0]), "ppid": int(parts[1]), "start": start}
            row["cmd"] = parts[7] if len(parts) > 7 else ""
            out[row["pid"]] = row
    for line in (
        _run(["ps", "-E", "-ww", "-U", uid, "-o", "pid=,command="], 20) or ""
    ).splitlines():
        pid, _, rest = line.strip().partition(" ")
        row = out.get(int(pid)) if pid.isdigit() else None
        for tok in rest.split() if row else ():
            if tok.startswith("TMUX_PANE="):
                row["pane"] = tok[len("TMUX_PANE=") :]
            elif tok.startswith("TMUX="):
                row["tmux"] = tok[len("TMUX=") :]
    return list(out.values())


def rows() -> Optional[List[dict]]:
    """This user's processes, or None when they can't be read."""
    got = _linux_rows()
    return got if got is not None else _ps_rows()


def _server_cmd():
    from backend.client import SERVER_CMD

    return SERVER_CMD


def _protected() -> set:
    """This process and its parents: never signalled."""
    out = {os.getpid(), 0, 1}
    pid = os.getppid()
    for _ in range(64):
        if not pid or pid in out:
            break
        out.add(pid)
        got = _run(["ps", "-o", "ppid=", "-p", str(pid)]) or ""
        pid = int(got.strip()) if got.strip().isdigit() else 0
    return out


def _spared(table: List[dict]) -> set:
    """Never signalled: this process and its parents, every MindFlock server
    in ``table`` (by its command line), each one's parents, and everything
    this process or a server started (its children, theirs, …)."""
    try:
        pat = _server_cmd()
    except Exception:  # noqa: BLE001 — unsure: spare only ourselves
        pat = None
    parent: Dict[int, int] = {}
    kids: Dict[int, List[int]] = {}
    roots = {os.getpid()}
    for r in table:
        pid, pp = int(r.get("pid") or 0), int(r.get("ppid") or 0)
        parent[pid] = pp
        kids.setdefault(pp, []).append(pid)
        if pat is not None and pat.search(str(r.get("cmd") or "")):
            roots.add(pid)
    out = {os.getpid(), 0, 1}
    up = os.getppid()
    for root in roots:
        out.add(root)
        up = parent.get(root, up if root == os.getpid() else 0)
        for _ in range(64):
            if up <= 1 or up in out:
                break
            out.add(up)
            up = parent.get(up, 0)
        todo = list(kids.get(root, ()))
        while todo:
            k = todo.pop()
            if k in out or k <= 1:
                continue
            out.add(k)
            todo.extend(kids.get(k, ()))
    return out


def _default_socket(env) -> str:
    """The socket a bare ``tmux`` uses when ``$TMUX`` is unset."""
    base = env.get("TMUX_TMPDIR") or "/tmp"
    uid = os.getuid() if hasattr(os, "getuid") else 0
    return _norm(os.path.join(base, "tmux-%d" % uid, "default"))


def leave_pane_env(env=None) -> str:
    """At a MindFlock server's start: its own environment names no tmux pane,
    so nothing it starts later is listed as a session's. ``TMUX_PANE`` goes;
    ``TMUX`` goes when it names the default socket, or whenever
    ``TMUX_TMPDIR`` is set (a scratch copy's own socket folder: an
    inherited ``$TMUX`` wins over it, and every kill-session would reach
    the real server), else it keeps only that socket (``<socket>,0,0``) →
    what was done: "", "dropped" or "socket kept"."""
    env = os.environ if env is None else env
    had_pane = env.pop("TMUX_PANE", None) is not None
    tmux = env.get("TMUX") or ""
    if not tmux:
        return "dropped" if had_pane else ""
    sock = tmux.rsplit(",", 2)[0] if tmux.count(",") >= 2 else tmux
    if not sock or env.get("TMUX_TMPDIR") or _norm(sock) == _default_socket(env):
        env.pop("TMUX", None)
        return "dropped"
    env["TMUX"] = sock + ",0,0"
    return "socket kept"


# --------------------------------------------------------------------------- #
# The capture, before the kill
# --------------------------------------------------------------------------- #
def capture(
    pane_pids: Iterable[int],
    pane_ids: Iterable[str] = (),
    socket: str = "",
    table: Optional[List[dict]] = None,
    ttys: Optional[Dict[int, str]] = None,
    known: Optional[Dict[int, float]] = None,
) -> Dict[str, object]:
    """``{"boot", "at", "tree": [{pid, start, exe}], "left": [...]}`` for
    the panes whose processes are ``pane_pids``: their process trees now,
    and (``left``) the processes whose own environment names one of
    ``pane_ids`` on ``socket`` but that left the tree already. Empty when
    the boot or the processes can't be read: nothing will be ended."""
    boot = boot_id()
    table = rows() if table is None else table
    if not boot or not table:
        return {}
    kids: Dict[int, List[int]] = {}
    by_pid = {}
    for r in table:
        kids.setdefault(int(r.get("ppid") or 0), []).append(int(r["pid"]))
        by_pid[int(r["pid"])] = r
    tree, todo = set(), [p for p in pane_pids if p in by_pid]
    # The agent pane (judge 15, X5): what :func:`remember` saw in its tree
    # earlier and has since been reparented (its parent ended) is still the
    # agent's, when it is the same process (its start time).
    for pid, start in (known or {}).items():
        r = by_pid.get(int(pid))
        if r is not None and abs(float(r["start"]) - float(start)) < 2.0:
            todo.append(int(pid))
    while todo:
        p = todo.pop()
        if p not in tree and p > 1:
            tree.add(p)
            todo.extend(kids.get(p, ()))
    ids, sock = set(pane_ids), _norm(socket)
    left = {
        int(r["pid"])
        for r in table
        if int(r["pid"]) not in tree
        and r.get("pane") in ids
        and _socket_of(str(r.get("tmux") or "")) == sock
    }

    def rec(pids):
        out = []
        for p in sorted(pids):
            exe = _exe(p)
            r = {"pid": p, "start": float(by_pid[p]["start"]), "exe": exe}
            name = shown_name(exe, str(by_pid[p].get("cmd") or ""))
            if name and name != os.path.basename(exe):
                r["name"] = name  # what the person typed (vim, not vim.basic)
            out.append(r)
        return out

    roots = sorted(p for p in pane_pids if p in by_pid)
    out = {
        "boot": boot,
        "at": time.time(),
        "tree": rec(tree),
        "left": rec(left),
        "roots": roots,
        # The agent pane: only what ignores the hangup (nohup) was detached
        # on purpose — Claude Code runs every tool command in a session of
        # its own, so "another session" proves nothing there (judge 15,
        # X5). The Shell tab: also another session (setsid).
        "detached": sorted(detached_in(tree, roots, table, sessions=ttys is not None)),
    }
    if ttys is not None:  # the Shell tab: which are the person's (jobs_of)
        jobs, leaders = jobs_of({r: ttys.get(r, "") for r in roots}, kids)
        out["jobs"], out["leaders"] = jobs, leaders
    return out


#: The agent pane's descendants seen so far, per tmux session: ``{name:
#: {pid: start}}`` (judge 15, X5). :func:`remember` keeps it fresh while
#: the session lives, so a process whose parent ended (reparented) is still
#: known to be the agent's; :func:`capture` takes those still running as
#: the same process (start time) into the tree.
_SEEN: Dict[str, Dict[int, float]] = {}
_SEEN_LOCK = threading.Lock()


def remember(tmux_name: str) -> int:
    """Add what the agent pane ``tmux_name`` runs now to what was seen in
    it (dropping what ended or is another process now) → how many are
    known. Call it often while the session lives."""
    got = panes(tmux_name)
    tree = {int(r["pid"]): float(r["start"]) for r in got.get("tree") or ()}
    roots = set(int(p) for p in got.get("roots") or ())
    table = rows() or []
    now = {int(r["pid"]): float(r["start"]) for r in table}
    with _SEEN_LOCK:
        seen = dict(_SEEN.get(tmux_name) or {})
        seen = {p: t for p, t in seen.items() if abs(now.get(p, -9) - t) < 2.0}
        seen.update({p: t for p, t in tree.items() if p not in roots})
        if seen:
            _SEEN[tmux_name] = seen
        else:
            _SEEN.pop(tmux_name, None)
        return len(seen)


def remember_all(names: Iterable[str]) -> None:
    """:func:`remember` each live agent pane in ``names``; what is known of
    a session no longer among them is let go."""
    names = [n for n in names if n]
    with _SEEN_LOCK:
        for gone in set(_SEEN) - set(names):
            _SEEN.pop(gone, None)
    for n in names:
        try:
            remember(n)
        except Exception:  # noqa: BLE001 — one pane never stops the others
            continue


def seen(tmux_name: str) -> Dict[int, float]:
    with _SEEN_LOCK:
        return dict(_SEEN.get(tmux_name) or {})


def forget_seen(tmux_name: str) -> None:
    with _SEEN_LOCK:
        _SEEN.pop(tmux_name, None)


def panes(tmux_name: str, jobs: bool = False) -> Dict[str, object]:
    """:func:`capture` of tmux session ``tmux_name`` while it is live (``{}``
    when it isn't there, or not on tmux). Take it BEFORE the kill. ``jobs``
    (the Shell tab): also which processes are the person's (``jobs``,
    ``leaders``: :func:`jobs_of`)."""
    if not tmux_name:
        return {}
    try:
        from backend.session import mux

        if mux.uses_host():
            return {}
        r = mux.run(
            [
                "tmux",
                "list-panes",
                "-s",
                "-t",
                "=" + tmux_name,
                "-F",
                "#{socket_path}\t#{pane_id}\t#{pane_pid}\t#{pane_tty}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except Exception:  # noqa: BLE001
        return {}
    if r.returncode != 0 or not r.stdout:
        return {}
    socket, ids, pids, ttys = "", [], [], {}
    for line in r.stdout.splitlines():
        parts = line.strip().split("\t")
        if len(parts) >= 3 and parts[1].startswith("%") and parts[2].isdigit():
            socket = socket or parts[0]
            ids.append(parts[1])
            pids.append(int(parts[2]))
            ttys[int(parts[2])] = parts[3] if len(parts) > 3 else ""
    if not pids:
        return {}
    return capture(
        pids,
        ids,
        socket,
        ttys=ttys if jobs else None,
        known=None if jobs else seen(tmux_name),
    )


# --------------------------------------------------------------------------- #
# Detached on purpose (judge 14): never signalled
# --------------------------------------------------------------------------- #
#: The SIGHUP bit of a signal mask (signal 1).
_HUP_BIT = 1 << 0


def _sigign_linux(pid: int, proc: str = "/proc") -> Optional[int]:
    try:
        with open(
            "%s/%d/status" % (proc, pid), encoding="ascii", errors="replace"
        ) as fh:
            for line in fh:
                if line.startswith("SigIgn:"):
                    return int(line.split()[1], 16)
    except (OSError, ValueError, IndexError):
        return None
    return None


def _sigign_darwin(pid: int) -> Optional[int]:
    """``kinfo_proc.kp_proc.p_sigignore`` (``sysctl kern.proc.pid``): macOS
    shows no ignored-signal mask anywhere else (``ps`` has no keyword)."""
    import ctypes
    import ctypes.util

    v, i, u32, u64 = ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32, ctypes.c_uint64

    class TV(ctypes.Structure):
        _fields_ = [("s", ctypes.c_long), ("u", ctypes.c_int32)]

    class Un(ctypes.Union):
        _fields_ = [("pp", v * 2), ("start", TV)]

    class ExternProc(ctypes.Structure):  # <sys/proc.h>, up to p_sigcatch
        _fields_ = [
            ("p_un", Un),
            ("p_vmspace", v),
            ("p_sigacts", v),
            ("p_flag", i),
            ("p_stat", ctypes.c_char),
            ("p_pid", i),
            ("p_oppid", i),
            ("p_dupfd", i),
            ("user_stack", v),
            ("exit_thread", v),
            ("p_debugger", i),
            ("sigwait", i),
            ("p_estcpu", ctypes.c_uint),
            ("p_cpticks", i),
            ("p_pctcpu", u32),
            ("p_wchan", v),
            ("p_wmesg", v),
            ("p_swtime", ctypes.c_uint),
            ("p_slptime", ctypes.c_uint),
            ("p_realtimer", TV * 2),
            ("p_rtime", TV),
            ("p_uticks", u64),
            ("p_sticks", u64),
            ("p_iticks", u64),
            ("p_traceflag", i),
            ("p_tracep", v),
            ("p_siglist", i),
            ("p_textvp", v),
            ("p_holdcnt", i),
            ("p_sigmask", u32),
            ("p_sigignore", u32),
            ("p_sigcatch", u32),
        ]

    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        mib = (ctypes.c_int * 4)(1, 14, 1, int(pid))  # CTL_KERN KERN_PROC _PID
        buf = ctypes.create_string_buffer(2048)
        size = ctypes.c_size_t(len(buf))
        if libc.sysctl(mib, 4, buf, ctypes.byref(size), None, 0) != 0:
            return None
        if size.value < ctypes.sizeof(ExternProc):
            return None
        e = ExternProc.from_buffer_copy(buf.raw[: ctypes.sizeof(ExternProc)])
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return int(e.p_sigignore) if e.p_pid == pid else None


def hup_ignored(pid: int) -> Optional[bool]:
    """True when ``pid`` ignores the hangup (``nohup``), None when that
    can't be read."""
    if os.path.isdir("/proc/self"):
        mask = _sigign_linux(pid)
    elif sys.platform == "darwin":
        mask = _sigign_darwin(pid)
    else:
        return None
    return None if mask is None else bool(mask & _HUP_BIT)


def detached_in(
    pids: Iterable[int],
    roots: Iterable[int],
    table: Optional[List[dict]] = None,
    sessions: bool = True,
) -> set:
    """Which of ``pids`` (a pane tree) were detached on purpose: ignoring
    the hangup (``nohup``), with ``sessions`` (the Shell tab) also in
    another session than every pane's own (``setsid``), or started by one
    that is. Those are never signalled by a close or a Move (judge 14),
    only listed as left running."""
    pids = [int(p) for p in pids]
    sids = set()
    for r in roots:
        try:
            sids.add(os.getsid(int(r)))
        except OSError:
            continue
    out = set()
    for p in pids:
        if p in set(int(r) for r in roots):
            continue
        try:
            other = sessions and bool(sids) and os.getsid(p) not in sids
        except OSError:
            other = False
        if other or hup_ignored(p):
            out.add(p)
    if out:
        table = rows() if table is None else table
        kids: Dict[int, List[int]] = {}
        for r in table or ():
            kids.setdefault(int(r.get("ppid") or 0), []).append(int(r["pid"]))
        todo, inside = list(out), set(pids)
        while todo:
            for c in kids.get(todo.pop(), ()):
                if c in inside and c not in out:
                    out.add(c)
                    todo.append(c)
    return out


# --------------------------------------------------------------------------- #
# The person's programs in the Shell tab, never the shell's own (judge 15)
# --------------------------------------------------------------------------- #
def _groups(pids: Iterable[int]) -> Dict[int, Tuple[int, int]]:
    """``{pid: (pgid, tpgid)}``: each process's group and its terminal's
    foreground group (``ps``, the same keywords on Linux and macOS)."""
    pids = sorted({int(p) for p in pids})
    if not pids:
        return {}
    try:
        r = subprocess.run(
            ["ps", "-o", "pid=,pgid=,tpgid=", "-p", ",".join(map(str, pids))],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for line in (r.stdout or "").splitlines():
        parts = line.split()
        if len(parts) == 3 and all(x.lstrip("-").isdigit() for x in parts):
            out[int(parts[0])] = (int(parts[1]), int(parts[2]))
    return out


def _on_tty(pids: Iterable[int], ttys: Iterable[str]) -> set:
    """Which of ``pids`` hold one of ``ttys`` as stdin, stdout or stderr
    (Linux: ``/proc/<pid>/fd``; elsewhere ``lsof``)."""
    pids, ttys = sorted({int(p) for p in pids}), {t for t in ttys if t}
    if not pids or not ttys:
        return set()
    real = {os.path.realpath(t) for t in ttys} | ttys
    hit = set()
    if os.path.isdir("/proc/self/fd"):
        for p in pids:
            for fd in (0, 1, 2):
                try:
                    if os.readlink("/proc/%d/fd/%d" % (p, fd)) in real:
                        hit.add(p)
                        break
                except OSError:
                    continue
        return hit
    try:
        r = subprocess.run(
            ["lsof", "-w", "-a", "-d", "0,1,2", "-Fpn", "-p", ",".join(map(str, pids))],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    cur = 0
    for line in (r.stdout or "").splitlines():
        if line.startswith("p") and line[1:].isdigit():
            cur = int(line[1:])
        elif line.startswith("n") and cur and line[1:] in real:
            hit.add(cur)
    return hit


def jobs_of(
    roots: Dict[int, str], kids: Dict[int, List[int]]
) -> Tuple[List[int], List[int]]:
    """The person's programs under each pane's shell (``roots``: the pane
    pid → its terminal) → ``(pids, leaders)``: every process of a job the
    person started, and each job's own first process (what a card names).
    No list of names: an interactive shell gives every job it runs its own
    process group, and a job the person typed is the terminal's foreground
    group or holds the terminal (stdin, stdout or stderr). What the shell
    starts by itself — a prompt helper (gitstatusd, async workers, a
    daemon from an rc file) — stays in the shell's own group, or holds no
    end of the terminal so it can't garble the prompt: it is the shell's,
    ends with it, and is never listed."""
    members: Dict[int, List[int]] = {}
    for root in roots:
        todo, seen = list(kids.get(root, ())), set()
        while todo:
            p = todo.pop()
            if p in seen or p == root:
                continue
            seen.add(p)
            todo.extend(kids.get(p, ()))
        members[root] = sorted(seen)
    inside = [p for ps in members.values() for p in ps]
    grp = _groups(inside + list(roots))
    on = _on_tty(inside, roots.values())
    pids: List[int] = []
    leaders: List[int] = []
    for root, ps in members.items():
        own, fg = grp.get(root, (root, 0))
        by: Dict[int, List[int]] = {}
        for p in ps:
            g = grp.get(p, (own, 0))[0]
            if g != own:
                by.setdefault(g, []).append(p)
        for g, group in by.items():
            if g == fg or any(p in on for p in group):
                pids.extend(group)
                leaders.append(g if g in group else min(group))
    return sorted(set(pids)), sorted(set(leaders))


def cwds(pids: Iterable[int]) -> Dict[int, str]:
    """Each of ``pids``' working folder (Linux ``/proc/<pid>/cwd``,
    elsewhere ``lsof``); one that can't be read is left out."""
    pids = sorted({int(p) for p in pids if int(p) > 1})
    out: Dict[int, str] = {}
    if not pids:
        return out
    if os.path.isdir("/proc/self"):
        for p in pids:
            try:
                out[p] = os.readlink("/proc/%d/cwd" % p)
            except OSError:
                continue
        return out
    text = _run(
        ["lsof", "-w", "-a", "-d", "cwd", "-Fpn", "-p", ",".join(map(str, pids))]
    )
    cur = 0
    for line in (text or "").splitlines():
        if line.startswith("p") and line[1:].isdigit():
            cur = int(line[1:])
        elif line.startswith("n") and cur:
            out[cur] = line[1:]
    return out


def _inside(path: str, folder: str) -> bool:
    try:
        p, f = os.path.realpath(path), os.path.realpath(folder)
    except (OSError, ValueError):
        return False
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


def still_in(folder: str, captured: Iterable[Dict[str, object]]) -> List[dict]:
    """Of the captured trees, what still runs with its working folder inside
    ``folder`` → ``[{pid, start, command}]``, never a pane's own process."""
    caps = [c for c in captured if c]
    if not folder or not caps:
        return []
    roots = {int(p) for c in caps for p in c.get("roots") or ()}
    procs = [(p, s) for p, s in find(caps) if p not in roots]
    where = cwds([p for p, _s in procs])
    names = {
        int(r["pid"]): str(r.get("exe") or "")
        for c in caps
        for r in list(c.get("tree") or ()) + list(c.get("left") or ())
    }
    return [
        {
            "pid": p,
            "start": s,
            "command": os.path.basename(names.get(p) or _exe(p)) or "process",
        }
        for p, s in procs
        if p in where and _inside(where[p], folder)
    ]


#: The most the one look at who works inside a folder may take (judge 17,
#: Z2). Past it nothing is said either way.
CWD_LOOK_S = 1.0


def cwd_users(
    folders: Iterable[str], timeout: float = CWD_LOOK_S
) -> Tuple[Dict[str, List[dict]], bool]:
    """Every process of this user whose working folder is inside one of
    ``folders``, in ONE pass (Linux: ``/proc``; elsewhere one ``lsof -a -d
    cwd -u <uid>``) → ``({folder: [{pid, command}]}, looked)``. ``looked``
    is False when the look couldn't run (no ``lsof``, past ``timeout``,
    Windows): then nothing may be promised about what runs there. Never
    this server itself. Never raises."""
    want: List[Tuple[str, str]] = []
    for f in folders:
        if not f:
            continue
        try:
            real = os.path.realpath(f)
        except (OSError, ValueError):
            real = f
        for v in {f.rstrip(os.sep), real.rstrip(os.sep)}:
            if v:
                want.append((v, f))
    out: Dict[str, List[dict]] = {}
    if not want:
        return out, True
    found: List[Tuple[int, str, str]] = []  # (pid, command, cwd)
    me = os.getpid()
    if sys.platform == "win32":
        return out, False
    if os.path.isdir("/proc/self"):
        end = time.monotonic() + timeout
        uid = os.getuid()
        try:
            names = os.listdir("/proc")
        except OSError:
            return out, False
        for name in names:
            if not name.isdigit():
                continue
            if time.monotonic() > end:
                return {}, False
            d = "/proc/" + name
            try:
                if os.stat(d).st_uid != uid:
                    continue
                cwd = os.readlink(d + "/cwd")
                with open(d + "/comm", encoding="utf-8", errors="replace") as fh:
                    comm = fh.read().strip()
            except OSError:
                continue
            found.append((int(name), comm, cwd))
    else:
        import shutil

        if not shutil.which("lsof"):
            return out, False
        try:
            r = subprocess.run(
                [
                    "lsof",
                    "-w",
                    "-n",
                    "-P",
                    "-a",
                    "-d",
                    "cwd",
                    "-u",
                    str(os.getuid()),
                    "-Fpcn",
                ],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return out, False
        if r.returncode != 0 and not r.stdout:
            return out, False
        pid, comm = 0, ""
        for line in r.stdout.splitlines():
            tag, val = line[:1], line[1:]
            if tag == "p":
                pid, comm = (int(val) if val.isdigit() else 0), ""
            elif tag == "c":
                comm = val
            elif tag == "n" and pid:
                found.append((pid, comm, val))
    for pid, comm, cwd in found:
        if pid == me or pid <= 1:
            continue
        for prefix, f in want:
            if cwd == prefix or cwd.startswith(prefix + os.sep):
                rows = out.setdefault(f, [])
                if all(x["pid"] != pid for x in rows):
                    rows.append({"pid": pid, "command": comm or str(pid)})
                break
    return out, True


def session_pids(agent: str, shell: str) -> set:
    """Every process of the session's two panes (their trees, and what left
    the agent's tree but is still its own): what is not "another program"
    in its folder."""
    out: set = set()
    for name, jobs in ((agent, False), (shell, True)):
        cap = panes(name, jobs=jobs) if name else {}
        for key in ("tree", "left"):
            for r in cap.get(key) or ():
                try:
                    out.add(int(r["pid"] if isinstance(r, dict) else r))
                except (KeyError, TypeError, ValueError):
                    continue
        for p in cap.get("roots") or ():
            try:
                out.add(int(p))
            except (TypeError, ValueError):
                continue
    return out


def hung_up(captured: Dict[str, object]) -> set:
    """The processes of a captured AGENT pane that its kill ends by itself:
    the pane's own process and every one in its process group (the agent
    CLI the launcher started: Claude Code's ``2.1.358``, named by its
    version), which the hangup reaches — never one that ignores it
    (``detached``: ``nohup``). Serving a port changes nothing for them: the
    session's own agent is never "a program still running" in its folder.
    What the agent started in a session or group of its own (Claude Code
    runs each tool command so) is not here."""
    roots = {int(p) for p in captured.get("roots") or ()}
    if not roots:
        return set()
    tree = {int(r["pid"]) for r in captured.get("tree") or ()}
    off = {int(p) for p in captured.get("detached") or ()}
    groups = _groups(tree | roots)
    pgids = {groups[r][0] for r in roots if r in groups}
    out = {p for p in roots if p not in off}
    out |= {p for p in tree if p not in off and p in groups and groups[p][0] in pgids}
    return out


def survivors_in(agent: str, shell: str, folder: str) -> List[dict]:
    """What a Delete would leave running inside ``folder`` (the session's
    folder, about to move), from either pane, detached or not (judge 15,
    X5): of the agent pane, what its reap spares (:func:`judge`: nohup,
    what left the tree, a server, an editor); of the Shell tab, what was
    detached (its running jobs ask on their own) → ``[{pid, start,
    command}]``."""
    if not folder:
        return []
    out: List[dict] = []
    a = panes(agent) if agent else {}
    if a:
        _ok, left = judge(find([a]), a)
        spared = {int(r["pid"]) for r in left} - hung_up(a)
        out += [r for r in still_in(folder, [a]) if r["pid"] in spared]
    sh = panes(shell, jobs=True) if shell else {}
    if sh:
        off = {int(p) for p in sh.get("detached") or ()}
        out += [r for r in still_in(folder, [sh]) if r["pid"] in off]
    seen_: set = set()
    return [r for r in out if not (r["pid"] in seen_ or seen_.add(r["pid"]))]


def shell_programs(tmux_name: str) -> Dict[str, List[dict]]:
    """What the person runs in the Shell tab (tmux session ``tmux_name``):
    the jobs of :func:`jobs_of`, never a shell nor what it started by
    itself: ``{"running": [{pid, start, command, leader}], "detached":
    [...]}`` (``leader``: the job's own first process).
    ``running`` is what a Delete would end, and only on the person's
    "End them and delete"; ``detached`` (``nohup``, ``setsid``) is never
    signalled. Both empty when the tab isn't open or can't be read."""
    got = panes(tmux_name, jobs=True)
    tree = list(got.get("tree") or ())
    if not tree:
        return {"running": [], "detached": []}
    mine = set(int(p) for p in got.get("jobs") or ())
    leaders = set(int(p) for p in got.get("leaders") or ())
    off = set(int(p) for p in got.get("detached") or ())
    running, detached = [], []
    for r in tree:
        pid = int(r["pid"])
        if pid not in mine:
            continue  # a shell, or what a shell started by itself
        row = {
            "pid": pid,
            "start": float(r.get("start") or 0),
            "command": str(r.get("name") or "")
            or os.path.basename(str(r.get("exe") or ""))
            or "process",
            "leader": pid in leaders,
        }
        (detached if pid in off else running).append(row)
    return {"running": running, "detached": detached}


# --------------------------------------------------------------------------- #
# After the kill
# --------------------------------------------------------------------------- #
def _start_now(pid: int, table: Optional[List[dict]] = None) -> Optional[float]:
    if table is not None:
        for r in table:
            if int(r["pid"]) == pid:
                return float(r["start"])
        return None
    if os.path.isdir("/proc/self"):
        for r in _linux_rows() or ():
            if r["pid"] == pid:
                return r["start"]
        return None
    out = _run(["ps", "-o", "lstart=", "-p", str(pid)])
    return _lstart(out) if out else None


def _same(pid: int, start: float, table: Optional[List[dict]] = None) -> bool:
    now = _start_now(pid, table)
    return now is not None and abs(now - start) < 2.0


def _ended(pid: int, start: float) -> bool:
    """``pid`` is no longer the process found at ``start``: gone, another
    process now, or a zombie (it exited; only its parent's wait is left).
    Such a one serves nothing and runs nothing."""
    if not _same(pid, start):
        return True
    if os.path.isdir("/proc/self"):
        try:
            with open("/proc/%d/stat" % pid, encoding="ascii", errors="replace") as fh:
                return fh.read().rsplit(")", 1)[1].split()[0] in ("Z", "X")
        except FileNotFoundError:
            return True
        except (OSError, IndexError):
            return False
    st = _run(["ps", "-o", "stat=", "-p", str(pid)])
    return st is not None and st.strip().startswith("Z")


def _still(
    recs: Iterable[dict], since: float, table: Optional[List[dict]]
) -> List[dict]:
    out = []
    for r in recs or ():
        try:
            pid, start = int(r["pid"]), float(r["start"])
        except (KeyError, TypeError, ValueError):
            continue
        if since and start + SLACK_S < since:
            continue
        if _same(pid, start, table):
            out.append(r)
    return out


def find(
    captured: Iterable[Dict[str, object]],
    *,
    since: float = 0.0,
    table: Optional[List[dict]] = None,
) -> List[Proc]:
    """Of the captured trees, the processes still running as recorded, in
    this boot, started after ``since`` (epoch; 0 = no age rule), and none a
    MindFlock server's (module docstring)."""
    boot = boot_id()
    table = rows() if table is None else table
    if not table:
        return []
    keep = _spared(table)
    out: List[Proc] = []
    for c in captured:
        if not c or not boot or c.get("boot") != boot:
            continue  # another boot, or an older capture: nothing, dropped
        recs = list(c.get("tree") or ()) + list(c.get("left") or ())
        for r in _still(recs, since, table):
            pid = int(r["pid"])
            if pid not in keep and pid not in {p for p, _s in out}:
                out.append((pid, float(r["start"])))
    return out


#: Why a process was left running.
W_SHELL = "it was started in the Shell tab, which is yours"
W_DETACHED = "it was detached from the session to keep running"
W_UNREAD = "its program couldn't be read"
W_UNSURE = "MindFlock couldn't tell whether it serves a port"
W_KEPT = "it is %s (%s), which may hold your unsaved work: yours to close"

#: Programs no reap ends, by the first word of their program's name: an
#: editor may hold unsaved text, a pager is someone reading, a multiplexer
#: holds other sessions. Only ever spares; never finds what to end.
_EDITORS = frozenset(
    "vi vim nvim gvim mvim view vimdiff ex nano pico emacs emacsclient micro hx "
    "helix kak kakoune joe jed jmacs jstar ne mg ed vis amp lite zed code "
    "cursor subl mate nedit kate gedit".split()
)
_PAGERS = frozenset("less more most pg man w3m lynx bat delta".split())
_MULTIPLEXERS = frozenset(
    "tmux tmate screen byobu zellij abduco dtach dvtm herdr".split()
)


def is_editor(name: str) -> bool:
    """``name`` (a program's file name, or the kernel's short command name)
    is an editor, by its first word as :func:`kept_program` reads it."""
    import re

    m = re.match(r"[a-z]+", os.path.basename(str(name or "")).lower())
    return bool(m) and m.group(0) in _EDITORS


def kept_program(name: str) -> str:
    """``name`` (a program's file name) is an editor, a pager or a
    multiplexer → ``W_KEPT`` for it, else "". ``vim.basic``, ``Emacs-arm64``
    and ``nvim-qt`` count by their first word."""
    import re

    m = re.match(r"[a-z]+", os.path.basename(str(name or "")).lower())
    word = m.group(0) if m else ""
    for kind, names in (
        ("an editor", _EDITORS),
        ("a pager", _PAGERS),
        ("a multiplexer", _MULTIPLEXERS),
    ):
        if word in names:
            return W_KEPT % (kind, os.path.basename(str(name)))
    return ""


def judge(
    procs: List[Proc], captured: Optional[Dict[str, object]] = None, *, own: bool = True
) -> Tuple[List[Proc], List[dict]]:
    """Split ``procs`` (:func:`find`) into those that may end and those left
    running, each ``{"pid", "start", "command", "why", "serves"}``. ``own``
    False (the Shell tab's): nothing ends. Otherwise a process ends only
    when it is still in the pane's tree, is proved to serve nothing
    (:func:`listening`), its program can be read and is no editor, pager or
    multiplexer (:func:`kept_program`): what left the tree (``left``) was
    detached on purpose and is only listed."""
    tree = list((captured or {}).get("tree") or ())
    recs = tree + list((captured or {}).get("left") or ())
    recorded = {int(r["pid"]): str(r.get("exe") or "") for r in recs}
    shown = {int(r["pid"]): str(r.get("name") or "") for r in recs}
    in_tree = {int(r["pid"]) for r in tree}
    off = {int(p) for p in (captured or {}).get("detached") or ()}
    serves = listening([p for p, _s in procs]) if own and procs else {}
    ok: List[Proc] = []
    left: List[dict] = []
    for pid, start in procs:
        name = os.path.basename(recorded.get(pid) or _exe(pid))
        on = serves.get(pid)
        why = ""
        if pid in off:
            # Never signalled; a port it serves says more than "detached".
            why = "it serves " + ", ".join(on) if on else W_DETACHED
        elif not own:
            why = W_SHELL
        elif pid not in in_tree:
            why = W_DETACHED
        elif not name:
            why = W_UNREAD
        elif kept_program(name):
            why = kept_program(name)
            if shown.get(pid):
                why = why.replace("(%s)" % name, "(%s)" % shown[pid])
        elif on is None:
            # Linux reads a process's sockets from /proc/<pid>/fd: one that
            # ended meanwhile (a pane's shell on its SIGHUP) can't be read,
            # and is not "left running" either (a CI run listed it so).
            if _ended(pid, start):
                continue
            why = W_UNSURE
        elif on:
            why = "it serves " + ", ".join(on)
        if why:
            row = {"pid": pid, "start": start, "command": shown.get(pid) or name}
            row["why"] = why
            row["serves"] = list(on or ())
            left.append(row)
        else:
            ok.append((pid, start))
    return ok, left


def listening(pids: Iterable[int]) -> Dict[int, Optional[List[str]]]:
    """What each of ``pids`` listens on (``["port 8000", "a socket at
    /tmp/x"]``; [] = nothing), None for one MindFlock can't tell about:
    then it counts as a server. Linux reads ``/proc``; elsewhere ``lsof``."""
    pids = sorted({int(p) for p in pids if int(p) > 1})
    if not pids:
        return {}
    if os.path.isdir("/proc/self/fd"):
        return _listening_proc(pids)
    return _listening_lsof(pids)


def _listening_proc(pids: List[int]) -> Dict[int, Optional[List[str]]]:
    socks: Dict[str, str] = {}
    for name in ("tcp", "tcp6"):
        try:
            with open("/proc/net/" + name, encoding="ascii") as fh:
                for line in list(fh)[1:]:
                    f = line.split()
                    if len(f) > 9 and f[3] == "0A":  # LISTEN
                        socks[f[9]] = "port %d" % int(f[1].rsplit(":", 1)[1], 16)
        except (OSError, ValueError, IndexError):
            return {p: None for p in pids}
    try:
        with open("/proc/net/unix", encoding="utf-8", errors="replace") as fh:
            for line in list(fh)[1:]:
                f = line.split()
                # Flags __SO_ACCEPTCON: a listening socket; with a name.
                if len(f) > 7 and int(f[3], 16) & 0x10000:
                    socks[f[6]] = "a socket at " + f[7].lstrip("@")
    except (OSError, ValueError, IndexError):
        return {p: None for p in pids}
    out: Dict[int, Optional[List[str]]] = {}
    for pid in pids:
        try:
            fds = os.listdir("/proc/%d/fd" % pid)
            got = []
            for fd in fds:
                try:
                    link = os.readlink("/proc/%d/fd/%s" % (pid, fd))
                except OSError:
                    continue
                if link.startswith("socket:["):
                    what = socks.get(link[8:-1])
                    if what and what not in got:
                        got.append(what)
            out[pid] = got
        except OSError:
            out[pid] = None
    return out


def _listening_lsof(pids: List[int]) -> Dict[int, Optional[List[str]]]:
    unsure: Dict[int, Optional[List[str]]] = {p: None for p in pids}
    out: Dict[int, Optional[List[str]]] = {p: [] for p in pids}
    which = ",".join(str(p) for p in pids)
    for kind in (["-iTCP", "-sTCP:LISTEN"], ["-U"]):
        try:
            r = subprocess.run(
                ["lsof", "-nP", "-a", "-p", which, *kind, "-F", "pn"],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=20,
            )
        except (OSError, subprocess.SubprocessError):
            return unsure
        if r.returncode not in (0, 1):  # 1: nothing of the kind
            return unsure
        pid = 0
        for line in r.stdout.splitlines():
            if line.startswith("p") and line[1:].isdigit():
                pid = int(line[1:])
            elif line.startswith("n") and pid in out:
                name = line[1:]
                if kind[0] == "-U":
                    # A bound name and no peer: listening (accepted ones of
                    # a server say so too: it is a server either way).
                    if not name.startswith("/") or "->" in name:
                        continue
                    what = "a socket at " + name
                else:
                    what = "port " + name.rsplit(":", 1)[-1]
                if what not in out[pid]:
                    out[pid].append(what)
    return out


def never_ended(
    pids: Iterable[int], table: Optional[List[dict]] = None
) -> Dict[int, str]:
    """Of ``pids``, those no reap may end, with why: a MindFlock server or
    what one started (:func:`_spared`), one whose program can't be read,
    or one that serves a port or socket, or may (:func:`listening`). For
    every reaper (a close's, a sleep's)."""
    pids = [int(p) for p in pids]
    out: Dict[int, str] = {}
    if not pids:
        return out
    table = (rows() if table is None else table) or []
    spared = _spared(table)
    cmds = {int(r["pid"]): str(r.get("cmd") or "") for r in table}
    serves = listening([p for p in pids if p not in spared])
    for pid in pids:
        on = serves.get(pid)
        name = command(pid)
        if pid in spared:
            out[pid] = "a MindFlock server or what it started"
        elif not name:
            out[pid] = W_UNREAD
        elif kept_program(name):
            # Judged by its program file, shown by what the person typed.
            shown = shown_name(_exe(pid), cmds.get(pid, ""))
            out[pid] = kept_program(name).replace("(%s)" % name, "(%s)" % shown)
        elif on is None:
            out[pid] = W_UNSURE
        elif on:
            out[pid] = "it serves " + ", ".join(on)
    return out


def end(procs: List[Proc], grace: float = GRACE_S) -> List[int]:
    """SIGTERM ``procs``, SIGKILL what is left after ``grace``; each signal
    only while the process is still the one found → the pids signalled."""
    from backend.web.core import removals

    hit: List[int] = []
    keep = _protected()
    left = [(p, s) for p, s in procs if p not in keep]
    for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        still = [(p, s) for p, s in left if _same(p, s)]
        if not still:
            break
        for pid, _s in still:
            if (
                removals.end(pid, sig, "left running by a closed session's pane")
                and pid not in hit
            ):
                hit.append(pid)
        left = still
        if sig == signal.SIGTERM:
            deadline = time.monotonic() + grace
            while time.monotonic() < deadline:
                if not any(_same(p, s) for p, s in left):
                    return hit
                time.sleep(0.2)
    return hit


#: Processes a closed session left running that were not ended, for Tidy up.
LEFT_FILE = "left_running.json"
LEFT_MAX = 200


def _left_path() -> str:
    from backend.config import config

    return os.path.join(config.GetConfigDir(), LEFT_FILE)


def _load_left() -> List[dict]:
    import json

    try:
        with open(_left_path(), encoding="utf-8") as fh:
            got = json.load(fh)
    except (OSError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict)] if isinstance(got, list) else []


def note_left(title: str, folder: str, left: List[dict]) -> None:
    """Add ``left`` (from :func:`judge`) to the list Tidy up shows."""
    if not left:
        return
    from backend import fsutil

    rows_ = [
        r
        for r in _load_left()
        if _same(int(r.get("pid") or 0), float(r.get("start") or 0))
    ]
    seen = {(r.get("pid"), r.get("start")) for r in rows_}
    for r in left:
        if (r["pid"], r["start"]) not in seen:
            rows_.append(dict(r, title=title, folder=folder, at=time.time()))
    try:
        fsutil.atomic_write_json(_left_path(), rows_[-LEFT_MAX:], prefix=".left.")
    except OSError:
        pass


def left_running() -> List[dict]:
    """What closed sessions left running and MindFlock did not end, still
    running now (a row whose process ended, or whose pid was reused, is
    dropped from the file)."""
    got = _load_left()
    live = [r for r in got if _same(int(r.get("pid") or 0), float(r.get("start") or 0))]
    if len(live) != len(got):
        from backend import fsutil

        try:
            fsutil.atomic_write_json(_left_path(), live, prefix=".left.")
        except OSError:
            pass
    return live


def end_left(pid: int, start: float) -> str:
    """The person pressed End it on a program a closed session left running
    → "" when it is ended (or already gone), else why not. Only a row of
    :func:`left_running` — the same pid and start time — and never a
    MindFlock server or what one started."""
    row = next(
        (
            r
            for r in left_running()
            if int(r.get("pid") or 0) == int(pid)
            and abs(float(r.get("start") or 0) - float(start)) < 0.5
        ),
        None,
    )
    if row is None:
        return "it is no longer running, or not one MindFlock left"
    if int(pid) in _spared(rows() or []):
        return "a MindFlock server or what it started"
    end([(int(pid), float(row["start"]))])
    return "" if not _same(int(pid), float(row["start"])) else "it is still running"


def reap(
    captured: Iterable[Dict[str, object]], *, since: float = 0.0, grace: float = GRACE_S
) -> List[int]:
    """:func:`find` then :func:`end` → the pids signalled. Never raises."""
    try:
        return end(find(captured, since=since), grace=grace)
    except Exception:  # noqa: BLE001
        return []
