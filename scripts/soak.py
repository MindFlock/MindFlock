#!/usr/bin/env python3
"""Soak test: does one MindFlock server with many sessions level off, or leak?

Boots ONE sealed scratch server (the preview's isolation, scripts/mfpreview/:
its own home, tmux socket, spare port, stub agents, no real login), fills it
with ``--sessions`` stub sessions that behave like a working day, puts two
browser-like clients and one phone-like client on it, samples the server
every 30 s and judges every series once the run is over::

    uv run --group dev --group web python scripts/soak.py --quick          # ~1 min: the script works
    uv run --group dev --group web python scripts/soak.py --minutes 120 --json /tmp/soak.json
    uv run --group dev --group web python scripts/soak.py --minutes 25 --tracemalloc --json /tmp/tm.json

What runs (docs/development.md "Soak test" says the same in prose):

* **Sessions** — a third working (printing a line every 2 s), a sixth asking
  (a permission menu), a third idle, a sixth put to sleep and woken again.
  Roles rotate every 2 min; a prompt is sent every ~40 s; a worktree file
  changes every ~15 s; a session is closed and another made every ~5 min.
* **Routes** — a two-stop route (agent, command) is flown on an idle session
  every ~8 min (at most 3 at once); a scheduled route (``*/15 * * * *``,
  the shortest a schedule may be) starts a fresh session by itself.
* **Clients** — two browsers polling what the page polls (frontend/src, at
  its pace) with the events and terminal websockets open, reconnecting now
  and then and reloading the page; one phone polling what ``/m`` polls and
  answering asks.

What is sampled: server RSS / PSS / private memory, its child processes, the
tmux server and the agents under it, open files by kind, sockets by TCP
state, threads by name, asyncio tasks by coroutine, the event loop's delay,
CPU, the scratch home by folder, log sizes, and p50/p95 of every call the
clients make. Tasks, threads and loop delay come from a probe in the
LAUNCHER this script writes (``uvicorn.Server.serve`` wrapped before
``backend.web.run`` starts; no product code changes). ``--tracemalloc`` is a
separate run: the probe starts tracemalloc and diffs a snapshot at the end of
the warm-up against one at the end (it slows the server, so its timings and
memory are not the soak's).

Judge: after ``--warmup`` (20 min by default) the last hour (or what is left
after the warm-up, if less) of each series is fitted (Theil–Sen slope, robust
to a GC spike); a series "levels off" when that slope is within its bound —
:data:`BOUNDS`, with the reason for each. ``--quick`` is too short to judge
and says so.

Safety: everything lives in ``/tmp/mfsoak-XXXX``; HOME, MINDFLOCK_HOME,
MINDFLOCK_SETTINGS_FILE and TMUX_TMPDIR point inside it; ports 9000/8765
are never taken; tmux is only ever called with ``-S <scratch socket>``; the
agents are stubs (no model, no network). The run re-executes itself inside
``systemd-run --user --scope -p MemoryMax=6G`` (when available) at nice 10,
stops by itself when the machine's available memory falls under 2 GB, and
removes everything it started at the end, also on Ctrl-C.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import re
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

# --------------------------------------------------------------------------- #
# Trend maths and the judge (pure; tests/unit/test_soak_script.py)
# --------------------------------------------------------------------------- #

#: Per-series bounds on the last hour's slope: ``(name regex, absolute per
#: hour, relative per hour, why)``. A series levels off when
#: ``|slope| <= max(absolute, relative * level)``; the first match wins.
BOUNDS: List[Tuple[str, float, float, str]] = [
    (
        r"_mb$",
        6.0,
        0.01,
        "memory: 6 MB/h (or 1 %/h of the level) is below what a 1-hour fit "
        "can tell from allocator noise on a ~200 MB Python process, and at "
        "that rate a day adds under 150 MB, a quarter of one agent session",
    ),
    (
        r"_ms$",
        15.0,
        0.10,
        "latency / loop delay: 15 ms/h or 10 %/h of the level; below that a "
        "person cannot feel the change within a day of uptime",
    ),
    (
        r"_pct$",
        1.0,
        0.10,
        "CPU: 1 point/h or 10 %/h of the level — work that grows with uptime "
        "rather than with load",
    ),
    (
        r"^gc\.",
        2000.0,
        0.01,
        "Python objects: 2000/h or 1 %/h; a leak of one small object per "
        "request passes this within minutes",
    ),
    (
        r".",
        1.5,
        0.02,
        "counts (files, sockets, threads, tasks, processes): 1.5/h or 2 %/h "
        "of the level; one leaked handle every 30 min fails it",
    ),
]

#: Series that describe the load itself (how many sessions, calls, routes),
#: not the server: shown with the verdict "load", never judged.
LOAD_SERIES = ("sessions.", "routes.", "calls.", "agents.stubs", "agents.processes")

#: Fewer points than this in the judged window: "too short".
MIN_POINTS = 8
#: A judged window shorter than this (seconds): "too short".
MIN_WINDOW_S = 300.0


def bound_for(name: str) -> Tuple[float, float, str]:
    for pat, absolute, rel, why in BOUNDS:
        if re.search(pat, name):
            return absolute, rel, why
    return BOUNDS[-1][1], BOUNDS[-1][2], BOUNDS[-1][3]


def ols_slope(points: Sequence[Tuple[float, float]]) -> float:
    """Least-squares slope (value per second) of ``(t, value)`` points."""
    n = len(points)
    if n < 2:
        return 0.0
    mt = sum(p[0] for p in points) / n
    mv = sum(p[1] for p in points) / n
    den = sum((p[0] - mt) ** 2 for p in points)
    if den == 0:
        return 0.0
    return sum((p[0] - mt) * (p[1] - mv) for p in points) / den


def theil_sen_slope(points: Sequence[Tuple[float, float]]) -> float:
    """Median of all pairwise slopes (value per second): one GC spike or a
    session closing moves it far less than it moves a least-squares fit."""
    slopes = []
    pts = list(points)
    for i in range(len(pts)):
        ti, vi = pts[i]
        for j in range(i + 1, len(pts)):
            tj, vj = pts[j]
            if tj != ti:
                slopes.append((vj - vi) / (tj - ti))
    return statistics.median(slopes) if slopes else 0.0


def judge_series(
    name: str,
    points: Sequence[Tuple[float, float]],
    warmup_s: float,
    window_s: float = 3600.0,
) -> Dict[str, Any]:
    """One series' row: start, after warm-up, end, the slope per hour over
    the last ``window_s`` after ``warmup_s`` and the verdict: ``levels off``,
    ``GROWS``, ``falls`` or ``too short``. ``points``: ``(t seconds from the
    start, value)``, in time order."""
    pts = [(float(t), float(v)) for t, v in points if v is not None]
    row: Dict[str, Any] = {"series": name}
    absolute, rel, why = bound_for(name)
    if not pts:
        row.update(verdict="too short", points=0)
        return row
    after = [p for p in pts if p[0] >= warmup_s]
    row["start"] = pts[0][1]
    row["after_warmup"] = after[0][1] if after else None
    row["end"] = pts[-1][1]
    row["max"] = max(p[1] for p in pts)
    if not after:
        row.update(verdict="too short", points=0)
        return row
    end_t = after[-1][0]
    win = [p for p in after if p[0] >= end_t - window_s]
    span = win[-1][0] - win[0][0]
    row["points"] = len(win)
    row["window_min"] = round(span / 60.0, 1)
    if len(win) < MIN_POINTS or span < MIN_WINDOW_S:
        row["verdict"] = "too short"
        return row
    slope_h = theil_sen_slope(win) * 3600.0
    level = statistics.median(p[1] for p in win)
    limit = max(absolute, rel * abs(level))
    row["trend_per_h"] = slope_h
    row["ols_per_h"] = ols_slope(win) * 3600.0
    row["bound_per_h"] = limit
    row["level"] = level
    row["why_bound"] = why
    if name.startswith(LOAD_SERIES):
        row["verdict"] = "load"
    elif slope_h > limit:
        row["verdict"] = "GROWS"
    elif slope_h < -limit:
        row["verdict"] = "falls"
    else:
        row["verdict"] = "levels off"
    return row


def series_from_samples(
    samples: Sequence[Dict[str, Any]],
) -> Dict[str, List[Tuple[float, float]]]:
    """``[{t, values: {name: number}}]`` → ``{name: [(t, value)]}``. A count
    absent from a sample (no task of that kind then) reads as 0; memory,
    latency and size series are left out where absent."""
    names = set()
    for s in samples:
        names.update(k for k, v in s["values"].items() if _num(v))
    out: Dict[str, List[Tuple[float, float]]] = {n: [] for n in names}
    for s in samples:
        vals = s["values"]
        for n in names:
            v = vals.get(n)
            if _num(v):
                out[n].append((s["t"], float(v)))
            elif re.match(r"^(tasks|threads|fd|sock|children)\.", n):
                out[n].append((s["t"], 0.0))
    return out


def _num(v: Any) -> bool:
    return (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and not (isinstance(v, float) and math.isnan(v))
    )


#: Timing series: under tracemalloc every allocation is traced, the server
#: runs near one full core and these climb with the backlog, not with a leak.
TIMING_SERIES = ("lat.", "loop.", "cpu.")


def judge_all(
    samples: Sequence[Dict[str, Any]],
    warmup_s: float,
    window_s: float = 3600.0,
    traced: bool = False,
) -> List[Dict[str, Any]]:
    """Judge every series. ``traced`` (a tracemalloc run) leaves the timing
    series unjudged: tracing itself makes them grow."""
    rows = [
        judge_series(n, pts, warmup_s, window_s)
        for n, pts in sorted(series_from_samples(samples).items())
    ]
    if traced:
        for r in rows:
            if r["series"].startswith(TIMING_SERIES):
                r["verdict"] = "traced"
    order = {
        "GROWS": 0,
        "falls": 1,
        "levels off": 2,
        "load": 3,
        "traced": 4,
        "too short": 5,
    }
    rows.sort(key=lambda r: (order.get(r["verdict"], 9), r["series"]))
    return rows


def _fmt(v: Any) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        if abs(v) >= 100:
            return "%.0f" % v
        if abs(v) >= 10:
            return "%.1f" % v
        return "%.2f" % v
    return str(v)


def format_table(rows: Sequence[Dict[str, Any]]) -> str:
    head = "| series | start | after warm-up | end | trend /h | bound /h | verdict |"
    lines = [head, "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(
            "| %s | %s | %s | %s | %s | %s | %s |"
            % (
                r["series"],
                _fmt(r.get("start")),
                _fmt(r.get("after_warmup")),
                _fmt(r.get("end")),
                _fmt(r.get("trend_per_h")),
                _fmt(r.get("bound_per_h")),
                r["verdict"],
            )
        )
    return "\n".join(lines)


def pct(values: Sequence[float], q: float) -> float:
    """The ``q`` quantile (0..1) by nearest rank; 0 for none."""
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, max(0, int(math.ceil(q * len(s))) - 1))]


def norm_name(name: str) -> str:
    """A thread / task name with its counters folded: ``Thread-12 (run)`` →
    ``Thread-# (run)``, so one kind is one series."""
    return re.sub(r"\d+", "#", name or "?")


# --------------------------------------------------------------------------- #
# /proc readers (Linux)
# --------------------------------------------------------------------------- #
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def mem_available_mb() -> float:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return float("inf")


def smaps(pid: int) -> Dict[str, float]:
    """RSS / PSS / private (MB) from ``smaps_rollup``; {} when gone."""
    out: Dict[str, float] = {}
    try:
        for line in open("/proc/%d/smaps_rollup" % pid):
            parts = line.split()
            if len(parts) >= 3 and parts[2] == "kB":
                out[parts[0].rstrip(":")] = int(parts[1]) / 1024.0
    except OSError:
        return {}
    return {
        "rss": out.get("Rss", 0.0),
        "pss": out.get("Pss", 0.0),
        "private": out.get("Private_Clean", 0.0) + out.get("Private_Dirty", 0.0),
        "swap": out.get("Swap", 0.0),
    }


def proc_table() -> Dict[int, Tuple[int, str]]:
    """pid → (ppid, comm) for every process we can read."""
    table: Dict[int, Tuple[int, str]] = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            raw = open("/proc/%s/stat" % d).read()
        except OSError:
            continue
        lp, rp = raw.find("("), raw.rfind(")")
        comm = raw[lp + 1 : rp]
        rest = raw[rp + 2 :].split()
        table[int(d)] = (int(rest[1]), comm)
    return table


def descendants(root: int, table: Dict[int, Tuple[int, str]]) -> List[int]:
    kids: Dict[int, List[int]] = defaultdict(list)
    for pid, (ppid, _c) in table.items():
        kids[ppid].append(pid)
    out, todo = [], list(kids.get(root, ()))
    while todo:
        p = todo.pop()
        out.append(p)
        todo.extend(kids.get(p, ()))
    return out


def cpu_seconds(pid: int) -> float:
    try:
        raw = open("/proc/%d/stat" % pid).read()
    except OSError:
        return 0.0
    rest = raw[raw.rfind(")") + 2 :].split()
    return (int(rest[11]) + int(rest[12])) / float(TICKS)


def threads_of(pid: int) -> int:
    try:
        for line in open("/proc/%d/status" % pid):
            if line.startswith("Threads:"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


def fd_kinds(pid: int, scratch: str) -> Tuple[Counter, List[str]]:
    """Open files by kind (socket, pipe, eventfd, epoll, pty, file:<where>…)
    and the socket inodes."""
    kinds: Counter = Counter()
    inodes: List[str] = []
    base = "/proc/%d/fd" % pid
    try:
        fds = os.listdir(base)
    except OSError:
        return kinds, inodes
    for fd in fds:
        try:
            target = os.readlink(os.path.join(base, fd))
        except OSError:
            continue
        if target.startswith("socket:["):
            kinds["socket"] += 1
            inodes.append(target[8:-1])
        elif target.startswith("pipe:"):
            kinds["pipe"] += 1
        elif target.startswith("anon_inode:"):
            kinds[norm_name(target[11:].strip("[]"))] += 1
        elif target.startswith("/dev/pts") or target == "/dev/ptmx":
            kinds["pty"] += 1
        elif target.startswith("/dev/"):
            kinds["dev"] += 1
        elif scratch and target.startswith(scratch):
            rel = target[len(scratch) :].lstrip("/").split("/")
            # file:<top two folders under the scratch dir>, e.g. home/.mindflock
            kinds["file:" + "/".join(rel[:3] if rel[:1] == ["home"] else rel[:1])] += 1
        else:
            kinds["file:other"] += 1
    return kinds, inodes


_TCP_STATES = {
    "01": "established",
    "02": "syn_sent",
    "03": "syn_recv",
    "04": "fin_wait1",
    "05": "fin_wait2",
    "06": "time_wait",
    "07": "close",
    "08": "close_wait",
    "09": "last_ack",
    "0A": "listen",
    "0B": "closing",
}


def socket_states(inodes: Iterable[str]) -> Counter:
    """The server's sockets by kind: tcp states, unix, other."""
    want = set(inodes)
    seen: Counter = Counter()
    found = set()
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = open(path).read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) > 9 and parts[9] in want:
                seen["tcp_" + _TCP_STATES.get(parts[3], parts[3])] += 1
                found.add(parts[9])
    try:
        for line in open("/proc/net/unix").read().splitlines()[1:]:
            parts = line.split()
            if len(parts) > 6 and parts[6] in want:
                seen["unix"] += 1
                found.add(parts[6])
    except OSError:
        pass
    other = len(want - found)
    if other:
        seen["other"] += other
    return seen


def tree_size(root: Path) -> Tuple[int, int]:
    """(bytes, files) under ``root``, not following links."""
    total = files = 0
    for dirpath, dirnames, filenames in os.walk(root):
        for f in filenames:
            try:
                total += os.lstat(os.path.join(dirpath, f)).st_size
                files += 1
            except OSError:
                pass
    return total, files


def file_sizes(root: Path, skip: Iterable[str] = ()) -> Dict[str, int]:
    """Every file under ``root`` (relative path → bytes), minus ``skip``
    top-level folders."""
    out: Dict[str, int] = {}
    skip = set(skip)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath == str(root):
            dirnames[:] = [d for d in dirnames if d not in skip]
        for f in filenames:
            p = os.path.join(dirpath, f)
            try:
                out[os.path.relpath(p, root)] = os.lstat(p).st_size
            except OSError:
                pass
    return out


# --------------------------------------------------------------------------- #
# The launcher with the probe (written into the scratch dir)
# --------------------------------------------------------------------------- #
LAUNCHER = r"""# MindFlock soak launcher (scripts/soak.py): the server, plus a probe.
import os, sys
TM = os.environ.get("MFSOAK_TRACEMALLOC") == "1"
if TM:
    import tracemalloc
    tracemalloc.start(int(os.environ.get("MFSOAK_TM_FRAMES", "12")))
import asyncio, collections, gc, json, re, socket, threading, time

PROBE_SOCK = os.environ["MFSOAK_PROBE"]
LOOP = []
LAG = collections.deque(maxlen=20000)
TM_BASE = []


def _norm(s):
    return re.sub(r"\d+", "#", s or "?")


async def _lag_monitor():
    while True:
        t = time.perf_counter()
        await asyncio.sleep(0.1)
        LAG.append(time.perf_counter() - t - 0.1)


import uvicorn.server

_serve = uvicorn.server.Server.serve


async def _serve_probed(self, *a, **kw):
    LOOP.append(asyncio.get_running_loop())
    asyncio.get_running_loop().create_task(_lag_monitor(), name="mfsoak-lag")
    return await _serve(self, *a, **kw)


uvicorn.server.Server.serve = _serve_probed


async def _in_loop():
    t0 = time.perf_counter()
    lag = list(LAG)
    LAG.clear()
    tasks = collections.Counter()
    for t in asyncio.all_tasks():
        c = t.get_coro()
        q = getattr(c, "__qualname__", None) or type(c).__name__
        tasks[q] += 1
    return {"tasks": dict(tasks), "lag": lag, "in_loop_ms": (time.perf_counter() - t0) * 1000}


def _sample():
    loop = LOOP[0] if LOOP else None
    out = {"threads": dict(collections.Counter(_norm(t.name) for t in threading.enumerate()))}
    if loop is None:
        out["error"] = "no loop yet"
        return out
    t0 = time.perf_counter()
    fut = asyncio.run_coroutine_threadsafe(_in_loop(), loop)
    try:
        got = fut.result(timeout=20)
    except Exception as e:
        out["error"] = "loop did not answer: %r" % (e,)
        return out
    out["roundtrip_ms"] = (time.perf_counter() - t0) * 1000
    lag = sorted(got.pop("lag"))
    out.update(got)
    if lag:
        out["lag_max_ms"] = lag[-1] * 1000
        out["lag_p99_ms"] = lag[min(len(lag) - 1, int(len(lag) * 0.99))] * 1000
        out["lag_mean_ms"] = sum(lag) / len(lag) * 1000
    out["gc_count"] = list(gc.get_count())
    return out


def _census():
    t0 = time.perf_counter()
    objs = gc.get_objects()
    c = collections.Counter()
    for o in objs:
        t = type(o)
        c["%s.%s" % (getattr(t, "__module__", "?"), getattr(t, "__qualname__", "?"))] += 1
    n = len(objs)
    del objs
    return {"objects": n, "top": c.most_common(60), "ms": (time.perf_counter() - t0) * 1000}


def _tm(cmd):
    if not TM:
        return {"error": "tracemalloc is off"}
    snap = tracemalloc.take_snapshot().filter_traces([
        tracemalloc.Filter(False, tracemalloc.__file__),
        tracemalloc.Filter(False, "<frozen importlib._bootstrap>"),
        tracemalloc.Filter(False, "<frozen importlib._bootstrap_external>"),
    ])
    if cmd == "tm_base":
        TM_BASE[:] = [snap]
        cur, peak = tracemalloc.get_traced_memory()
        return {"ok": True, "traced_mb": cur / 1e6}
    if not TM_BASE:
        return {"error": "no base snapshot"}
    out = {"traced_mb": tracemalloc.get_traced_memory()[0] / 1e6, "lines": [], "tracebacks": []}
    for st in snap.compare_to(TM_BASE[0], "lineno")[:40]:
        f = st.traceback[0]
        out["lines"].append({"where": "%s:%d" % (f.filename, f.lineno),
                             "diff_kb": st.size_diff / 1024, "size_kb": st.size / 1024,
                             "count_diff": st.count_diff})
    for st in snap.compare_to(TM_BASE[0], "traceback")[:12]:
        out["tracebacks"].append({"diff_kb": st.size_diff / 1024, "count_diff": st.count_diff,
                                  "stack": ["%s:%d" % (f.filename, f.lineno) for f in st.traceback]})
    return out


def _serve_probe():
    try:
        os.unlink(PROBE_SOCK)
    except OSError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(PROBE_SOCK)
    srv.listen(4)
    while True:
        conn, _ = srv.accept()
        try:
            cmd = conn.makefile().readline().strip()
            if cmd == "sample":
                res = _sample()
            elif cmd == "census":
                res = _census()
            elif cmd in ("tm_base", "tm_diff"):
                res = _tm(cmd)
            else:
                res = {"error": "unknown " + cmd}
            conn.sendall((json.dumps(res) + "\n").encode())
        except Exception as e:
            try:
                conn.sendall((json.dumps({"error": repr(e)}) + "\n").encode())
            except OSError:
                pass
        finally:
            conn.close()


threading.Thread(target=_serve_probe, name="mfsoak-probe", daemon=True).start()

import runpy

sys.argv = ["backend.web.run", "local"]
runpy.run_module("backend.web.run", run_name="__main__", alter_sys=True)
"""


def probe(sock: Path, cmd: str, timeout: float = 30.0) -> Dict[str, Any]:
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(timeout)
        s.connect(str(sock))
        s.sendall((cmd + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
        s.close()
        return json.loads(buf or b"{}")
    except (OSError, ValueError) as err:
        return {"error": "probe: %r" % (err,)}


# --------------------------------------------------------------------------- #
# The stub agent: the preview's, made cheaper and chattier
# --------------------------------------------------------------------------- #
SAY_EVERY_S = 2.0


def soak_stub(python: str, roles: str, markers: str, tmux: str, gitconfig: str) -> str:
    """The preview stub (mfpreview.stub_agent) with two changes: an idle or
    asking screen is painted only when it changes (a real CLI prints nothing
    while it waits; the preview's repaints every second), and a working one
    prints a new line every :data:`SAY_EVERY_S` (its transcript scrolls, as a
    real agent's does). Its own list of lines is capped at 200."""
    from mfpreview import stub_agent

    src = stub_agent.render(python, roles, markers, tmux, gitconfig)
    # The start of main()'s loop state (the stub sets more lines above it).
    init_old = "    last_marker = 0.0\n"
    paint_old = (
        "            screen(mode, title, role, extra, t0, tokens, typed, step)\n"
    )
    if src.count(init_old) != 1 or src.count(paint_old) != 1:
        raise RuntimeError(
            "mfpreview/stub_agent.py changed shape: update soak_stub() to match"
        )
    src = src.replace(
        init_old, init_old + "    last_say, said, last_sig = 0.0, 0, None\n"
    )
    block = (
        "            if mode == 'working' and now - last_say > SAY_EVERY:\n"
        "                last_say, said = now, said + 1\n"
        "                extra.append('Step %d: edited src/mod_%d.py, ran 12 tests, all pass'"
        " % (said, said % 7))\n"
        "                del extra[:-200]\n"
        "            sig = (mode, len(extra), said, typed, step)\n"
        "            if mode == 'working' or sig != last_sig:\n"
        "                last_sig = sig\n"
        "    " + paint_old
    )
    src = src.replace(paint_old, block)
    src = src.replace("\nmain()\n", "\nSAY_EVERY = %r\nmain()\n" % SAY_EVERY_S)
    return src


# --------------------------------------------------------------------------- #
# The sandbox
# --------------------------------------------------------------------------- #
def _sandbox_base():
    sys.path.insert(0, str(REPO))
    sys.path.insert(0, str(HERE))
    from mfpreview import sandbox

    return sandbox


def make_box(scratch_parent: str, tracemalloc_on: bool):
    sandbox = _sandbox_base()

    class SoakBox(sandbox.Sandbox):
        """The preview sandbox with the soak's launcher and stub."""

        def __init__(self) -> None:
            super().__init__(
                scenario="soak",
                scratch_parent=scratch_parent,
                run_dir=Path(scratch_parent) / "run",
            )
            self.tracemalloc_on = tracemalloc_on

        @property
        def probe_sock(self) -> Path:
            return self.scratch / "probe.sock"

        @property
        def launcher(self) -> Path:
            return self.scratch / "launch.py"

        def lay_out(self) -> None:
            super().lay_out()
            sandbox._write_exec(
                self.bin_dir / "claude",
                soak_stub(
                    python=sys.executable,
                    roles=str(self.roles_path),
                    markers=str(self.marker_dir),
                    tmux=str(self.bin_dir / "tmux"),
                    gitconfig=str(self.scratch / "gitconfig"),
                ),
            )
            self.launcher.write_text(LAUNCHER)

        def build_env(self) -> Dict[str, str]:
            env = super().build_env()
            env["MFSOAK_PROBE"] = str(self.probe_sock)
            # The memory guard's loop runs as it does for a person (it reads
            # the machine's memory; it writes nothing outside the scratch).
            env["MINDFLOCK_MEMORY_GUARD"] = "1"
            if self.tracemalloc_on:
                env["MFSOAK_TRACEMALLOC"] = "1"
            self.env = env
            return env

        def _boot(self, timeout: float) -> None:
            self._log = open(self.log_path, "w")  # noqa: SIM115
            self.proc = subprocess.Popen(
                [sys.executable, str(self.launcher)],
                cwd=str(self.scratch / "cwd"),
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=self._log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                preexec_fn=sandbox._die_with_parent,
            )
            deadline = time.time() + timeout
            while time.time() < deadline:
                if self.proc.poll() is not None:
                    raise sandbox.PreviewError(
                        "the soak server exited during boot (code %s):\n%s"
                        % (self.proc.returncode, self.log_tail())
                    )
                try:
                    hello = sandbox.http_json(
                        self.base_url + "/api/remote/hello", timeout=2
                    )
                except Exception:  # noqa: BLE001
                    time.sleep(0.3)
                    continue
                if isinstance(hello, dict):
                    break
            else:
                raise sandbox.PreviewError(
                    "the soak server did not answer within %ss:\n%s"
                    % (timeout, self.log_tail())
                )
            time.sleep(0.5)
            if self.proc.poll() is not None:
                raise sandbox.PreviewError(
                    "another server answered on port %d" % self.port
                )

        def api(self, method: str, path: str, body: Any = None, timeout=60.0):
            return sandbox.call(self.base_url, method, path, body, timeout)

        def tmux(self, *args: str) -> str:
            env = {"PATH": "/usr/bin:/bin", "HOME": str(self.home)}
            out = subprocess.run(
                [self.real_tmux, "-S", str(self.tmux_socket), *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return out.stdout

    return SoakBox()


# --------------------------------------------------------------------------- #
# Scratch repos and the session fleet
# --------------------------------------------------------------------------- #
REPOS = {
    "shop-api": {
        "app/orders.py": "def total(order):\n    return sum(i.price for i in order.items)\n",
        "tests/test_orders.py": "def test_total():\n    assert True\n",
        "README.md": "# shop-api\n",
    },
    "shop-web": {
        "src/cart.ts": "export const items: string[] = [];\n",
        "README.md": "# shop-web\n",
    },
    "shop-docs": {"docs/index.md": "# Docs\n", "README.md": "# shop-docs\n"},
}

#: Slot → screen, by ``index % 6``: two working, one asking, two idle, one
#: that is put to sleep (and woken again).
SLOT_ROLE = ["working", "working", "ask", "idle", "idle", "sleeper"]

PROMPTS = [
    "Add input validation to the order endpoint",
    "Write a test for the empty cart",
    "Tidy the README and fix the broken link",
    "Rename total() to order_total() everywhere",
    "Look at why the docs build warns about headings",
]


def make_repos(box) -> Dict[str, str]:
    paths = {}
    for name, files in REPOS.items():
        repo = box.repos_dir / name
        repo.mkdir(parents=True, exist_ok=True)
        box.git(repo, "init", "-q", "-b", "main")
        for rel, text in files.items():
            p = repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        box.git(repo, "add", "-A")
        box.git(repo, "commit", "-qm", "Start")
        paths[name] = str(repo)
    return paths


def role_doc(slot_role: str, title: str) -> Dict[str, Any]:
    screen = "idle" if slot_role == "sleeper" else slot_role
    doc: Dict[str, Any] = {
        "screen": screen,
        "lines": ["Working on %s." % title],
    }
    if screen == "ask":
        doc["ask"] = {
            "tool": "Bash command",
            "command": "npm install left-pad",
            "why": "Add a dependency",
        }
    return doc


def rows_of(body: Any) -> List[dict]:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        return list(body.get("instances") or [])
    return []


# --------------------------------------------------------------------------- #
# Latency recorder (shared by the load thread and the sampler)
# --------------------------------------------------------------------------- #
class Latency:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.win: Dict[str, List[float]] = defaultdict(list)
        self.errors: Counter = Counter()
        self.total: Counter = Counter()
        self.errors_total: Counter = Counter()
        #: The 30 slowest calls of the run: (ms, key, when).
        self.slowest: List[Tuple[float, str, str]] = []

    def add(self, key: str, ms: float, ok: bool) -> None:
        with self.lock:
            if len(self.slowest) < 30 or ms > self.slowest[0][0]:
                import heapq

                item = (ms, key, time.strftime("%H:%M:%S"))
                if len(self.slowest) < 30:
                    heapq.heappush(self.slowest, item)
                else:
                    heapq.heapreplace(self.slowest, item)
            self.win[key].append(ms)
            self.total[key] += 1
            if not ok:
                self.errors[key] += 1
                self.errors_total[key] += 1

    def take(self) -> Tuple[Dict[str, List[float]], Counter]:
        with self.lock:
            win, err = self.win, self.errors
            self.win, self.errors = defaultdict(list), Counter()
        return win, err


# --------------------------------------------------------------------------- #
# The load: world (sessions doing things) + clients, on one asyncio loop
# --------------------------------------------------------------------------- #
# What the page polls while it is open and visible, at its pace (path,
# seconds), read from frontend/src (state/queries.ts, state/runs.ts, the
# sidebar, the lower bar). Not here: calls that need a PR, ticketing, an
# extension or a settings screen open.
BROWSER_POLLS: List[Tuple[str, float]] = [
    ("/api/instances", 4),  # state/queries.ts (4 s visible)
    ("/api/assistant/state", 4),
    ("/api/mindflock/status", 4),
    ("/api/outbox?group=all", 5),  # state/runs.ts
    ("/api/flights", 5),  # 5 s while a route flies (one always does here)
    ("/api/peer", 10),
    ("/api/test-plans", 10),
    ("/api/guests", 10),  # sidebar PeopleGroups
    ("/api/system/memory", 15),
    ("/api/devices", 30),
    ("/api/usage", 30),
    ("/api/runs", 30),
    ("/api/review-notes/counts", 30),
    ("/api/settings", 30),  # sidebar useGithubToggleBar
    ("/api/placement/unsettled", 30),
    ("/api/todo/badge", 60),
    ("/api/recently-closed", 60),
    ("/api/favorites", 60),
    ("/api/notify/config", 120),
]
#: Fetched once per page load.
BROWSER_ONCE: List[str] = [
    "/api/config",
    "/api/settings",
    "/api/prefs",
    "/api/aliases",
    "/api/scroll-speed",
    "/api/addons",
    "/api/providers",
    "/api/doctor",
    "/api/flights/kinds",
    "/api/flights/plans",
    "/api/settings/auth-profiles",
]
#: The phone page (backend/web/static/mobile*.js): Home polls, and
#: /api/decisions while a session is open.
PHONE_POLLS: List[Tuple[str, float]] = [
    ("/api/instances", 4),
    ("/api/fleet", 4),
    ("/api/decisions", 5),
    ("/api/placement/moves", 20),
    ("/api/placement/unsettled", 30),
]


class Load:
    """Everything that talks to the server, on its own thread and loop."""

    def __init__(self, box, repos: Dict[str, str], n: int, quick: bool) -> None:
        self.box = box
        self.repos = repos
        self.n = n
        self.quick = quick
        self.lat = Latency()
        self.stop = threading.Event()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.thread: Optional[threading.Thread] = None
        self.counts: Counter = Counter()
        self.notes: List[str] = []
        self.made = 0
        self.slot_of: Dict[str, int] = {}
        self.asleep: Dict[str, float] = {}
        self.flying: Dict[str, str] = {}
        self.plan_id: Optional[str] = None
        self.rows: List[dict] = []
        self.rnd = random.Random(1234)
        self.scale = 0.1 if quick else 1.0

    # -- plumbing --------------------------------------------------------------
    def note(self, text: str) -> None:
        if len(self.notes) < 400:
            self.notes.append("%s %s" % (time.strftime("%H:%M:%S"), text))

    async def req(self, client, method: str, path: str, key: str = "", **kw):
        key = key or path.split("?")[0]
        t0 = time.perf_counter()
        try:
            r = await client.request(method, path, **kw)
            ok = r.status_code < 500
            self.lat.add(key, (time.perf_counter() - t0) * 1000, ok)
            return r
        except Exception as err:  # noqa: BLE001
            self.lat.add(key, (time.perf_counter() - t0) * 1000, False)
            self.counts["http_error"] += 1
            if self.counts["http_error"] < 20:
                self.note("http %s %s: %r" % (method, path, err))
            return None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="soak-load", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        self.loop = asyncio.new_event_loop()
        try:
            self.loop.run_until_complete(self._main())
        except Exception as err:  # noqa: BLE001
            self.note("load loop died: %r" % (err,))
        finally:
            self.loop.close()

    def halt(self) -> None:
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=20)

    async def _sleep(self, seconds: float) -> bool:
        """Sleep, waking early on stop → False when stopping."""
        end = time.monotonic() + seconds
        while not self.stop.is_set():
            left = end - time.monotonic()
            if left <= 0:
                return True
            await asyncio.sleep(min(left, 0.5))
        return False

    async def _main(self) -> None:
        import httpx

        limits = httpx.Limits(max_connections=40, max_keepalive_connections=20)
        async with httpx.AsyncClient(
            base_url=self.box.base_url, timeout=60.0, limits=limits
        ) as world:
            self.world_client = world
            jobs = [
                self.refresh_rows(world),
                self.rotate_roles(),
                self.send_prompts(world),
                self.change_diffs(),
                self.sleep_wake(world),
                self.churn(world),
                self.fly_routes(world),
                self.browser("browser-1"),
                self.browser("browser-2"),
                self.phone(),
            ]
            tasks = [asyncio.ensure_future(j) for j in jobs]
            while not self.stop.is_set():
                await asyncio.sleep(0.5)
                for t in tasks:
                    if t.done() and not t.cancelled() and t.exception():
                        self.note("load task died: %r" % (t.exception(),))
                        self.counts["task_died"] += 1
                        tasks.remove(t)
                        break
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # -- the world ---------------------------------------------------------------
    def live_titles(self, activity: Optional[str] = None) -> List[str]:
        out = []
        for r in self.rows:
            t = r.get("title")
            if t not in self.slot_of or t in self.asleep:
                continue
            if activity and r.get("activity") != activity:
                continue
            out.append(t)
        return out

    async def refresh_rows(self, client) -> None:
        while await self._sleep(5):
            r = await self.req(
                client, "GET", "/api/instances", key="world:/api/instances"
            )
            if r is not None and r.status_code == 200:
                self.rows = rows_of(r.json())

    def set_role(self, title: str, screen: str) -> None:
        roles = {}
        try:
            roles = json.loads(self.box.roles_path.read_text())
        except (OSError, ValueError):
            pass
        cur = roles.get(title) or role_doc("idle", title)
        cur["screen"] = screen
        if screen == "ask":
            cur.setdefault(
                "ask",
                {
                    "tool": "Bash command",
                    "command": "npm install left-pad",
                    "why": "Add a dependency",
                },
            )
        roles[title] = cur
        tmp = self.box.roles_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(roles))
        os.replace(tmp, self.box.roles_path)

    async def rotate_roles(self) -> None:
        """Every 2 min two working sessions go idle and two idle ones start
        working; asking ones keep asking (until answered, then ask again)."""
        while await self._sleep(120 * self.scale):
            roles = json.loads(self.box.roles_path.read_text() or "{}")
            working = [
                t
                for t, r in roles.items()
                if r.get("screen") == "working" and t in self.slot_of
            ]
            idle = [
                t
                for t, r in roles.items()
                if r.get("screen") == "idle"
                and t in self.slot_of
                and SLOT_ROLE[self.slot_of[t] % 6] != "sleeper"
            ]
            for t in self.rnd.sample(working, min(2, len(working))):
                self.set_role(t, "idle")
            for t in self.rnd.sample(idle, min(2, len(idle))):
                self.set_role(t, "working")
            self.counts["role_rotations"] += 1

    async def send_prompts(self, client) -> None:
        while await self._sleep(40 * self.scale):
            idle = self.live_titles("idle")
            if not idle:
                continue
            t = self.rnd.choice(idle)
            r = await self.req(
                client,
                "POST",
                "/api/instances/%s/send" % t,
                key="world:send",
                json={"text": self.rnd.choice(PROMPTS), "dialog_safe": True},
            )
            self.counts[
                (
                    "prompts_sent"
                    if r is not None and r.status_code < 300
                    else "prompts_refused"
                )
            ] += 1

    async def change_diffs(self) -> None:
        """A file in some worktree changes every ~15 s: the diff the page
        shows moves. A bounded set of files, so worktrees do not grow."""
        while await self._sleep(15 * self.scale):
            cand = [
                r for r in self.rows if r.get("title") in self.slot_of and r.get("path")
            ]
            if not cand:
                continue
            row = self.rnd.choice(cand)
            wt = Path(row["path"])
            if not wt.is_dir():
                continue
            k = self.rnd.randrange(4)
            p = wt / "soak" / ("notes_%d.md" % k)
            try:
                if self.rnd.random() < 0.2 and p.exists():
                    p.unlink()
                else:
                    p.parent.mkdir(exist_ok=True)
                    lines = self.rnd.randrange(20, 120)
                    p.write_text(
                        "".join(
                            "line %d %08x\n" % (i, self.rnd.getrandbits(32))
                            for i in range(lines)
                        )
                    )
                self.counts["diff_changes"] += 1
            except OSError:
                pass

    async def sleep_wake(self, client) -> None:
        """Every 3 min one idle 'sleeper' goes to sleep; one asleep for more
        than 6 min is woken."""
        while await self._sleep(180 * self.scale):
            for t, since in list(self.asleep.items()):
                if time.time() - since > 360 * self.scale:
                    r = await self.req(
                        client, "POST", "/api/instances/%s/wake" % t, key="world:wake"
                    )
                    self.asleep.pop(t, None)
                    self.counts[
                        (
                            "woken"
                            if r is not None and r.status_code < 300
                            else "wake_refused"
                        )
                    ] += 1
                    break
            cands = [
                t
                for t in self.live_titles("idle")
                if SLOT_ROLE[self.slot_of[t] % 6] == "sleeper" and t not in self.flying
            ]
            if cands:
                t = self.rnd.choice(cands)
                r = await self.req(
                    client, "POST", "/api/instances/%s/sleep" % t, key="world:sleep"
                )
                if r is not None and r.status_code < 300:
                    self.asleep[t] = time.time()
                    self.counts["slept"] += 1
                else:
                    self.counts["sleep_refused"] += 1
                    if r is not None and self.counts["sleep_refused"] < 10:
                        self.note(
                            "sleep %s refused: %s %s" % (t, r.status_code, r.text[:160])
                        )

    async def create(self, client, slot: int) -> Optional[str]:
        self.made += 1
        title = "soak-%03d" % self.made
        repo = list(self.repos.values())[slot % len(self.repos)]
        self.set_role(title, role_doc(SLOT_ROLE[slot % 6], title)["screen"])
        r = await self.req(
            client,
            "POST",
            "/api/instances",
            key="world:create",
            json={
                "title": title,
                "repo_path": repo,
                "prompt": self.rnd.choice(PROMPTS),
                "program": "claude",
            },
        )
        if r is None or r.status_code >= 300:
            self.counts["create_refused"] += 1
            self.note(
                "create %s refused: %s"
                % (title, None if r is None else (r.status_code, r.text[:200]))
            )
            return None
        self.slot_of[title] = slot
        self.counts["created"] += 1
        return title

    async def close(self, client, title: str) -> bool:
        r = await self.req(
            client, "DELETE", "/api/instances/%s" % title, key="world:delete"
        )
        ok = r is not None and r.status_code < 300
        self.counts["closed" if ok else "close_refused"] += 1
        if ok:
            self.slot_of.pop(title, None)
            self.asleep.pop(title, None)
            self.flying.pop(title, None)
        elif r is not None and self.counts["close_refused"] < 10:
            self.note("close %s refused: %s %s" % (title, r.status_code, r.text[:160]))
        return ok

    async def churn(self, client) -> None:
        """Every ~5 min one session is closed and another made in its slot;
        sessions a schedule started are closed when the fleet is over size."""
        while await self._sleep(300 * self.scale):
            extra = [
                r.get("title")
                for r in self.rows
                if r.get("title") not in self.slot_of and r.get("title")
            ]
            for t in extra[: max(0, len(self.rows) - self.n)]:
                r = await self.req(
                    client, "DELETE", "/api/instances/%s" % t, key="world:delete"
                )
                self.counts["closed_scheduled"] += 1
            cands = [
                t for t in self.slot_of if t not in self.flying and t not in self.asleep
            ]
            if not cands:
                continue
            t = self.rnd.choice(cands)
            slot = self.slot_of[t]
            if await self.close(client, t):
                await self.create(client, slot)

    async def fly_routes(self, client) -> None:
        """A two-stop route on an idle session every ~8 min, ≤ 3 at once."""
        while await self._sleep(480 * self.scale):
            if self.plan_id is None:
                continue
            for t, fid in list(self.flying.items()):
                r = await self.req(
                    client, "GET", "/api/flights/%s" % fid, key="world:flight"
                )
                if r is not None and r.status_code == 200:
                    f = r.json().get("flight") or r.json()
                    if f.get("state") not in ("flying", "running", "waiting", None):
                        self.flying.pop(t, None)
                        self.counts["route_" + str(f.get("state"))] += 1
                else:
                    self.flying.pop(t, None)
            if len(self.flying) >= 3:
                continue
            cands = [t for t in self.live_titles("idle") if t not in self.flying]
            if not cands:
                continue
            t = self.rnd.choice(cands)
            r = await self.req(
                client,
                "POST",
                "/api/flights/start",
                key="world:flight-start",
                json={"plan_id": self.plan_id, "title": t},
            )
            if r is not None and r.status_code < 300:
                fid = (r.json().get("flight") or {}).get("id")
                if fid:
                    self.flying[t] = fid
                self.counts["routes_started"] += 1
            else:
                self.counts["route_refused"] += 1
                if r is not None and self.counts["route_refused"] < 10:
                    self.note(
                        "route on %s refused: %s %s" % (t, r.status_code, r.text[:160])
                    )

    # -- clients --------------------------------------------------------------
    async def events_ws(self, who: str, stop_at: float) -> None:
        """The events websocket until ``stop_at`` (then it drops, as a
        reconnect does)."""
        import websockets

        url = self.box.base_url.replace("http", "ws", 1) + "/api/events"
        since = getattr(self, "_since_" + who, 0)
        if since:
            url += "?since=%d" % since
        try:
            async with websockets.connect(url, open_timeout=20, max_size=None) as ws:
                self.counts["events_ws_open"] += 1
                while time.monotonic() < stop_at and not self.stop.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    self.counts["events_frames"] += 1
                    try:
                        seq = json.loads(msg).get("seq")
                        if isinstance(seq, int):
                            setattr(self, "_since_" + who, seq)
                    except (ValueError, AttributeError):
                        pass
        except Exception as err:  # noqa: BLE001
            self.counts["events_ws_error"] += 1
            if self.counts["events_ws_error"] < 10:
                self.note("%s events ws: %r" % (who, err))

    async def terminal_ws(
        self,
        who: str,
        title: str,
        stop_at: float,
        answer: bool,
        size: str = "?rows=36&cols=120",
    ) -> None:
        """The selected session's terminal: the page sends its size on open
        (lib/terminals.ts), then only keystrokes; ``answer`` types "1" into
        an asking agent after 2 s, as a person answering in the terminal."""
        import websockets

        url = self.box.base_url.replace(
            "http", "ws", 1
        ) + "/api/instances/%s/terminal%s" % (title, size)
        try:
            async with websockets.connect(url, open_timeout=30, max_size=None) as ws:
                self.counts["terminal_ws_open"] += 1
                await ws.send(
                    json.dumps(
                        {
                            "type": "resize",
                            "cols": 120 if size else 44,
                            "rows": 36 if size else 30,
                        }
                    )
                )
                sent = False
                opened = time.monotonic()
                while time.monotonic() < stop_at and not self.stop.is_set():
                    if answer and not sent and time.monotonic() - opened > 2:
                        await ws.send("1")
                        sent = True
                        self.counts["answered_in_terminal"] += 1
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    self.counts["terminal_bytes"] += len(msg)
        except Exception as err:  # noqa: BLE001
            self.counts["terminal_ws_error"] += 1
            if self.counts["terminal_ws_error"] < 10:
                self.note("%s terminal ws %s: %r" % (who, title, err))

    async def poll_loop(self, client, path_t: str, every: float, who: str, sel) -> None:
        jitter = self.rnd.random() * every
        if not await self._sleep(jitter):
            return
        while not self.stop.is_set():
            title = sel()
            if "{t}" in path_t and not title:
                if not await self._sleep(every):
                    return
                continue
            path = path_t.replace("{t}", title or "")
            await self.req(client, "GET", path, key=path_t.split("?")[0])
            if not await self._sleep(every):
                return

    async def browser(self, who: str) -> None:
        """One open page: its polls, the events socket and the selected
        session's terminal; it picks another session every ~3 min (answering
        it from the terminal when it asks), drops both sockets every ~6 min,
        and reloads the page every ~25 min."""
        import httpx

        state = {"title": ""}

        def sel() -> str:
            return state["title"]

        while not self.stop.is_set():
            async with httpx.AsyncClient(
                base_url=self.box.base_url, timeout=60.0
            ) as client:
                for path in BROWSER_ONCE:
                    await self.req(client, "GET", path, key=path.split("?")[0])
                self.counts["page_loads"] += 1
                polls = [
                    asyncio.ensure_future(
                        self.poll_loop(
                            client, p, e * (0.2 if self.quick else 1.0), who, sel
                        )
                    )
                    for p, e in BROWSER_POLLS
                ]
                reload_at = time.monotonic() + (25 * 60 * self.scale) * (
                    0.8 + 0.4 * self.rnd.random()
                )
                try:
                    while time.monotonic() < reload_at and not self.stop.is_set():
                        awake = self.live_titles()
                        if awake:
                            state["title"] = self.rnd.choice(awake)
                        row = next(
                            (r for r in self.rows if r.get("title") == state["title"]),
                            {},
                        )
                        stay = (180 * self.scale) * (0.5 + self.rnd.random())
                        drop = min(reload_at, time.monotonic() + stay)
                        jobs = [self.events_ws(who, drop)]
                        if state["title"]:
                            await self.req(
                                client,
                                "GET",
                                "/api/instances/%s/history?pane=agent" % state["title"],
                                key="/api/instances/{t}/history",
                            )
                            jobs.append(
                                self.terminal_ws(
                                    who,
                                    state["title"],
                                    drop,
                                    answer=row.get("activity") == "clarify",
                                )
                            )
                        await asyncio.gather(*jobs)
                        self.counts["reconnects"] += 1
                finally:
                    for p in polls:
                        p.cancel()
                    await asyncio.gather(*polls, return_exceptions=True)

    async def phone(self) -> None:
        """The phone page: its polls and events socket; it answers an asking
        session now and then (the answer buttons)."""
        import httpx

        state = {"title": ""}
        async with httpx.AsyncClient(
            base_url=self.box.base_url, timeout=60.0
        ) as client:
            polls = [
                asyncio.ensure_future(
                    self.poll_loop(client, p, e, "phone", lambda: state["title"])
                )
                for p, e in PHONE_POLLS
            ]
            try:
                while not self.stop.is_set():
                    asking = self.live_titles("clarify")
                    awake = self.live_titles()
                    if awake:
                        state["title"] = self.rnd.choice(asking or awake)
                    stay = (240 * self.scale) * (0.5 + self.rnd.random())
                    if asking and self.rnd.random() < 0.5:
                        r = await self.req(
                            client,
                            "POST",
                            "/api/instances/%s/answer" % state["title"],
                            key="phone:answer",
                            json={"keys": ["1"], "by": "user"},
                        )
                        self.counts[
                            (
                                "phone_answers"
                                if r is not None and r.status_code < 300
                                else "phone_answer_refused"
                            )
                        ] += 1
                    until = time.monotonic() + stay
                    jobs = [self.events_ws("phone", until)]
                    if state["title"] and self.rnd.random() < 0.5:
                        # A session open on the phone: its terminal too.
                        jobs.append(
                            self.terminal_ws(
                                "phone", state["title"], until, False, size=""
                            )
                        )
                    await asyncio.gather(*jobs)
            finally:
                for p in polls:
                    p.cancel()
                await asyncio.gather(*polls, return_exceptions=True)


# --------------------------------------------------------------------------- #
# Seeding (main thread, before the load starts)
# --------------------------------------------------------------------------- #
def seed(box, load: Load, n: int) -> None:
    sandbox = _sandbox_base()
    roles: Dict[str, Any] = {}
    for i in range(n):
        title = "soak-%03d" % (i + 1)
        roles[title] = role_doc(SLOT_ROLE[i % 6], title)
    box.set_roles(roles)
    load.made = n
    repos = list(load.repos.values())
    t0 = time.time()
    for i in range(n):
        title = "soak-%03d" % (i + 1)
        st, body = box.api(
            "POST",
            "/api/instances",
            {
                "title": title,
                "repo_path": repos[i % len(repos)],
                "prompt": PROMPTS[i % len(PROMPTS)],
                "program": "claude",
            },
        )
        if st >= 300:
            raise sandbox.PreviewError("create %s: %s %s" % (title, st, body))
        load.slot_of[title] = i
        # One start at a time, as a person clicking New session would.
        deadline = time.time() + 90
        while time.time() < deadline:
            _st, rows = box.api("GET", "/api/instances")
            row = next((r for r in rows_of(rows) if r.get("title") == title), None)
            if (
                row
                and row.get("status") not in (None, "", "loading", "starting")
                and row.get("path")
            ):
                break
            time.sleep(0.5)
        else:
            load.note("%s did not come up in 90 s" % title)
    load.note("%d sessions created in %.0f s" % (n, time.time() - t0))
    # The route flown on idle sessions, and the scheduled route.
    st, body = box.api(
        "POST",
        "/api/flights/plans",
        {
            "name": "Soak check",
            "steps": [
                {
                    "kind": "agent",
                    "title": "Agent works",
                    "config": {"prompt": "Tidy the notes"},
                },
                {
                    "kind": "command",
                    "title": "Run the tests",
                    "config": {"command": "echo '12 passed'"},
                },
            ],
        },
    )
    load.plan_id = (
        ((body or {}).get("plan") or {}).get("id") if isinstance(body, dict) else None
    )
    if not load.plan_id:
        load.note("route plan refused: %s %s" % (st, body))
    st, body = box.api(
        "POST",
        "/api/flights/plans",
        {
            "name": "Soak schedule",
            "steps": [
                {"kind": "command", "title": "Check", "config": {"command": "echo ok"}}
            ],
            "trigger": {"kind": "schedule", "schedule": {"cron": "*/15 * * * *"}},
            "session": {"repo_path": repos[0], "program": "claude", "model": ""},
        },
    )
    if st >= 300:
        load.note("scheduled route refused: %s %s" % (st, body))


# --------------------------------------------------------------------------- #
# The sampler (main thread)
# --------------------------------------------------------------------------- #
class Sampler:
    def __init__(self, box, load: Load) -> None:
        self.box = box
        self.load = load
        self.prev_cpu: Optional[Tuple[float, float, float]] = None
        self.n = 0
        self.census: List[Dict[str, Any]] = []
        self.files_at: Dict[str, Dict[str, int]] = {}

    def tmux_pid(self) -> Optional[int]:
        out = self.box.tmux("display-message", "-p", "#{pid}").strip()
        return int(out) if out.isdigit() else None

    def sample(self, t: float) -> Dict[str, Any]:
        box = self.box
        v: Dict[str, Any] = {}
        pid = box.proc.pid if box.proc else 0
        m = smaps(pid)
        v["server.rss_mb"] = m.get("rss")
        v["server.pss_mb"] = m.get("pss")
        v["server.private_mb"] = m.get("private")
        v["server.swap_mb"] = m.get("swap")
        v["threads.os_total"] = threads_of(pid)
        now, cpu = time.monotonic(), cpu_seconds(pid)
        table = proc_table()
        kids = descendants(pid, table)
        tm = self.tmux_pid()
        agents = descendants(tm, table) if tm else []
        agent_cpu = sum(cpu_seconds(p) for p in agents)
        if self.prev_cpu:
            dt = now - self.prev_cpu[0]
            if dt > 0:
                v["cpu.server_pct"] = (cpu - self.prev_cpu[1]) / dt * 100
                v["cpu.agents_pct"] = max(
                    0.0, (agent_cpu - self.prev_cpu[2]) / dt * 100
                )
        self.prev_cpu = (now, cpu, agent_cpu)
        v["children.count"] = len(kids)
        by_comm: Counter = Counter(table[p][1] for p in kids if p in table)
        for comm, c in by_comm.items():
            v["children.%s" % norm_name(comm)] = c
        v["children.rss_mb"] = sum(smaps(p).get("rss", 0.0) for p in kids)
        if tm:
            tmm = smaps(tm)
            v["tmux.server_rss_mb"] = tmm.get("rss")
            v["tmux.server_pss_mb"] = tmm.get("pss")
            v["tmux.fds"] = sum(fd_kinds(tm, "")[0].values())
        stubs = [p for p in agents if table.get(p, (0, ""))[1] == "claude"]
        v["agents.processes"] = len(agents)
        v["agents.stubs"] = len(stubs)
        apss = sum(smaps(p).get("pss", 0.0) for p in agents)
        v["agents.total_pss_mb"] = apss
        if stubs:
            v["agents.pss_per_stub_mb"] = apss / len(stubs)
        kinds, inodes = fd_kinds(pid, str(box.scratch))
        v["fd.total"] = sum(kinds.values())
        for k, c in kinds.items():
            v["fd.%s" % k] = c
        for k, c in socket_states(inodes).items():
            v["sock.%s" % k] = c
        # The probe: tasks, threads by name, loop delay.
        pr = probe(box.probe_sock, "sample")
        if "error" in pr:
            v["probe.errors"] = 1
            self.load.note("probe: %s" % pr["error"])
        for name, c in (pr.get("threads") or {}).items():
            v["threads.%s" % name] = c
        tasks = pr.get("tasks") or {}
        if tasks:
            v["tasks.total"] = sum(tasks.values())
        for name, c in tasks.items():
            v["tasks.%s" % name] = c
        for k in ("lag_max_ms", "lag_p99_ms", "lag_mean_ms", "roundtrip_ms"):
            if k in pr:
                v["loop.%s" % k] = pr[k]
        # Every 10th sample: Python objects by type (it stops the server for
        # ~0.1-0.5 s, so not every time).
        if self.n % 10 == 0:
            c = probe(box.probe_sock, "census", timeout=60)
            if "objects" in c:
                v["gc.objects"] = c["objects"]
                self.census.append({"t": t, **c})
            else:
                self.load.note("census: %s" % c.get("error"))
        self.n += 1
        # The scratch home, by folder; logs by file.
        mf = box.mf_home
        try:
            for entry in os.scandir(mf):
                if entry.is_dir(follow_symlinks=False):
                    size, files = tree_size(Path(entry.path))
                    v["home.%s_mb" % entry.name] = size / 1e6
                    v["files.%s" % entry.name] = files
                elif entry.is_file(follow_symlinks=False):
                    v["home.%s_mb" % entry.name] = entry.stat().st_size / 1e6
        except OSError:
            pass
        for sub in (".mindflock-assistant", ".claude", ".cache", ".config", ".local"):
            p = box.home / sub
            if p.exists():
                v["home.~%s_mb" % sub] = tree_size(p)[0] / 1e6
        v["home.total_mb"] = tree_size(box.home)[0] / 1e6
        try:
            v["log.server_stdout_mb"] = box.log_path.stat().st_size / 1e6
        except OSError:
            pass
        # Calls the clients made in this window.
        win, errs = self.load.lat.take()
        for key, ms in win.items():
            if len(ms) >= 3:
                v["lat.%s.p95_ms" % key] = pct(ms, 0.95)
                v["lat.%s.p50_ms" % key] = pct(ms, 0.5)
        allms = [x for ms in win.values() for x in ms]
        if allms:
            v["lat.all.p95_ms"] = pct(allms, 0.95)
            v["lat.all.max_ms"] = max(allms)
            v["calls.per_window"] = len(allms)
        v["calls.errors"] = sum(errs.values())
        rows = self.load.rows
        v["sessions.rows"] = len(rows)
        v["sessions.asleep"] = len(self.load.asleep)
        v["routes.flying"] = len(self.load.flying)
        return v

    def snapshot_files(self, label: str) -> None:
        self.files_at[label] = file_sizes(self.box.home, skip=())


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def _in_scope_or_reexec(args: argparse.Namespace, argv: List[str]) -> str:
    """Re-run this script inside a memory-limited systemd scope at nice 10;
    returns how the run is contained."""
    if os.environ.get("MFSOAK_SCOPED") == "1":
        return os.environ.get("MFSOAK_SCOPE_NOTE", "scope")
    if args.no_scope or not shutil.which("systemd-run"):
        try:
            os.nice(10)
        except OSError:
            pass
        return "nice 10 only (no systemd scope)"
    probe_ok = subprocess.run(
        ["systemd-run", "--user", "--scope", "-q", "true"],
        capture_output=True,
        timeout=30,
    )
    if probe_ok.returncode != 0:
        os.nice(10)
        return "nice 10 only (systemd-run --user failed)"
    env = dict(
        os.environ,
        MFSOAK_SCOPED="1",
        MFSOAK_SCOPE_NOTE="systemd scope MemoryMax=%s, nice 10" % args.memory_max,
    )
    cmd = [
        "systemd-run",
        "--user",
        "--scope",
        "-q",
        "-p",
        "MemoryMax=%s" % args.memory_max,
        "--",
        "nice",
        "-n",
        "10",
        sys.executable,
        str(Path(__file__).resolve()),
        *argv,
    ]
    os.execvpe(cmd[0], cmd, env)
    return ""  # not reached


def parse(argv: Optional[List[str]]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--minutes", type=float, default=120.0, help="how long to run (default 120)"
    )
    ap.add_argument(
        "--sessions", type=int, default=40, help="stub sessions (default 40)"
    )
    ap.add_argument(
        "--warmup", type=float, default=20.0, help="minutes not judged (default 20)"
    )
    ap.add_argument("--json", default="", help="write samples, judge and notes here")
    ap.add_argument(
        "--quick", action="store_true", help="~1 minute, 6 sessions: the script works"
    )
    ap.add_argument(
        "--tracemalloc",
        action="store_true",
        help="growth by allocation site (slow; separate run)",
    )
    ap.add_argument(
        "--interval",
        type=float,
        default=30.0,
        help="seconds between samples (default 30)",
    )
    ap.add_argument(
        "--min-free-mb",
        type=float,
        default=2048.0,
        help="stop when the machine has less available",
    )
    ap.add_argument(
        "--memory-max", default="6G", help="the systemd scope's MemoryMax (default 6G)"
    )
    ap.add_argument(
        "--no-scope", action="store_true", help="do not re-run inside a systemd scope"
    )
    ap.add_argument(
        "--keep",
        action="store_true",
        help="keep the scratch dir (for a look afterwards)",
    )
    args = ap.parse_args(argv)
    if args.quick:
        args.minutes = min(args.minutes, 1.2)
        args.sessions = min(args.sessions, 6)
        args.warmup = 0.25
        args.interval = min(args.interval, 10.0)
    return args


def main(argv: Optional[List[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    args = parse(raw)
    if sys.platform != "linux":
        print("soak.py reads /proc: Linux only", file=sys.stderr)
        return 2
    contained = _in_scope_or_reexec(args, raw)
    for k in ("TMUX", "TMUX_PANE"):
        os.environ.pop(k, None)
    if mem_available_mb() < args.min_free_mb:
        print(
            "only %.0f MB available (< %.0f): not starting"
            % (mem_available_mb(), args.min_free_mb)
        )
        return 3
    scratch_parent = tempfile.mkdtemp(prefix="mfsoak-", dir="/tmp")
    stopping = {"why": ""}

    def on_term(signum, _frame):
        stopping["why"] = "signal %d" % signum
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGHUP, on_term)
    box = load = sampler = None
    samples: List[Dict[str, Any]] = []
    out: Dict[str, Any] = {
        "args": vars(args),
        "contained": contained,
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    t_start = time.monotonic()
    try:
        box = make_box(scratch_parent, args.tracemalloc)
        print("soak: scratch %s (%s)" % (scratch_parent, contained), flush=True)
        box.start(timeout=120)  # main thread: the server dies with it
        print("soak: server %s pid %d" % (box.base_url, box.proc.pid), flush=True)
        repos = make_repos(box)
        load = Load(box, repos, args.sessions, args.quick)
        seed(box, load, args.sessions)
        print("soak: %d sessions up; load starting" % args.sessions, flush=True)
        load.start()
        sampler = Sampler(box, load)
        t0 = time.monotonic()
        end = t0 + args.minutes * 60
        warm_end = t0 + args.warmup * 60
        tm_based = False
        next_at = t0
        while time.monotonic() < end:
            if box.proc is None or box.proc.poll() is not None:
                stopping["why"] = "the server exited (code %s)" % (
                    box.proc.returncode if box.proc else "?"
                )
                break
            free = mem_available_mb()
            if free < args.min_free_mb:
                stopping["why"] = "machine memory low: %.0f MB available" % free
                break
            if time.monotonic() >= next_at:
                t = time.monotonic() - t0
                vals = sampler.sample(t)
                samples.append({"t": round(t, 1), "values": vals})
                next_at += args.interval
                print(
                    "soak: t=%5.1f min rss=%.0f MB pss=%.0f fds=%s tasks=%s lag_max=%.0f ms rows=%s calls=%s"
                    % (
                        t / 60,
                        vals.get("server.rss_mb") or 0,
                        vals.get("server.pss_mb") or 0,
                        vals.get("fd.total"),
                        vals.get("tasks.total"),
                        vals.get("loop.lag_max_ms") or 0,
                        vals.get("sessions.rows"),
                        vals.get("calls.per_window"),
                    ),
                    flush=True,
                )
            if not tm_based and time.monotonic() >= warm_end:
                tm_based = True
                sampler.snapshot_files("after_warmup")
                if args.tracemalloc:
                    out["tracemalloc_base"] = probe(
                        box.probe_sock, "tm_base", timeout=120
                    )
            time.sleep(1.0)
        else:
            stopping["why"] = stopping["why"] or "time is up"
    except KeyboardInterrupt:
        stopping["why"] = stopping["why"] or "Ctrl-C"
    except Exception as err:  # noqa: BLE001
        stopping["why"] = "error: %r" % (err,)
        import traceback

        traceback.print_exc()
    finally:
        print("soak: stopping (%s)" % stopping["why"], flush=True)
        try:
            if box is not None and box.proc is not None and box.proc.poll() is None:
                if sampler is not None:
                    sampler.snapshot_files("end")
                    out["census"] = sampler.census
                    out["files"] = _file_growth(sampler.files_at)
                if args.tracemalloc:
                    out["tracemalloc"] = probe(box.probe_sock, "tm_diff", timeout=300)
                out["server_log_tail"] = box.log_tail(3000)
        except Exception as err:  # noqa: BLE001
            out["final_error"] = repr(err)
        if load is not None:
            load.halt()
            out["load"] = {
                "counts": dict(load.counts),
                "calls": dict(load.lat.total),
                "errors": dict(load.lat.errors_total),
                "slowest": sorted(load.lat.slowest, reverse=True),
                "notes": load.notes,
            }
        if box is not None:
            box.keep = args.keep
            out["teardown"] = box.stop()
        if not args.keep:
            shutil.rmtree(scratch_parent, ignore_errors=True)
        out["teardown_scratch_left"] = os.path.exists(scratch_parent)
    out["stopped"] = stopping["why"]
    out["ran_minutes"] = round((time.monotonic() - t_start) / 60, 1)
    out["samples"] = samples
    rows = judge_all(samples, args.warmup * 60, traced=args.tracemalloc)
    out["judge"] = rows
    out["bounds"] = [
        {"pattern": p, "abs_per_h": a, "rel_per_h": r, "why": w}
        for p, a, r, w in BOUNDS
    ]
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1, default=str))
        print("soak: wrote %s" % args.json)
    print(format_table([r for r in rows if r["verdict"] != "too short"] or rows))
    if "load" in out:
        print("load:", json.dumps(out["load"]["counts"], sort_keys=True))
    grows = [r["series"] for r in rows if r["verdict"] == "GROWS"]
    print("soak: %s; GROWS: %s" % (stopping["why"], ", ".join(grows) or "none"))
    ok = stopping["why"] == "time is up" and len(samples) >= 2
    return 0 if ok else 1


def _file_growth(files_at: Dict[str, Dict[str, int]]) -> List[Dict[str, Any]]:
    """Files that grew between the end of the warm-up and the end, largest
    growth first (the ones a cap must hold)."""
    a, b = files_at.get("after_warmup") or {}, files_at.get("end") or {}
    if not b:
        return []
    out = []
    for path, size in b.items():
        before = a.get(path, 0) if a else 0
        if size - before > 4096:
            out.append(
                {
                    "path": path,
                    "after_warmup": before,
                    "end": size,
                    "grew": size - before,
                }
            )
    out.sort(key=lambda r: -r["grew"])
    return out[:60]


if __name__ == "__main__":
    sys.exit(main())
