#!/usr/bin/env python3
"""Real-machine smoke test of the fair-share scheduler (core.fair_share),
before and after, on scratch scopes only.

Run: ``uv run python scripts/fair_share_smoke.py [--cpus 6,7] [--seconds 30]``

What it does (Linux with cgroup v2 and a systemd user manager):

* Every process runs in a systemd ``--user`` scope of its OWN slice,
  ``mfscratch-fairshare.slice`` — never MindFlock's ``app-mindflock.slice``,
  never another session's scope — pinned to two CPUs (``--cpus``) so the
  rest of the machine keeps the other cores. Each scope is delegated and
  split ``agent/`` + ``jobs/`` exactly as a real agent launch splits.
* Two "sessions": HEAVY (four CPU burners in ``jobs/``, plus a small
  interactive probe in ``agent/`` standing in for its CLI) and NEW (started
  a few seconds later: a small interactive probe in ``agent/``). The probe
  wakes every 100 ms and does a ~5 ms piece of work; its latency is the time
  from when it asked to wake to when the piece was done.
* BEFORE: no scheduler. AFTER: the real :class:`Scheduler`, pointed at the
  scratch slice and ticking every second, with the CPU level given as busy
  (the contention is confined to the two CPUs, which the machine-wide PSI
  does not reflect) and its timings shortened for a short run
  (HEAVY_AFTER_S 5 s, EWMA 3 s).
* MEMORY: an idle scope holding 700 MB; the scheduler is told memory is
  low and puts a soft ``MemoryHigh`` on it (reclaim, never kill), then told
  it is ok and lifts it.
* CLEANUP: a fresh scheduler's ``reset_all`` (what server start does after
  a crash) must put every weight and cap back.

Prints one JSON report. Every scope and the slice are stopped at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from backend.web.core import fair_share as fs  # noqa: E402

SLICE = "mfscratch-fairshare.slice"
PY = sys.executable
TAG = str(os.getpid())

BURN = (
    "import sys,time\n"
    "end=time.monotonic()+float(sys.argv[1]);n=0\n"
    "while time.monotonic()<end:\n"
    "  for _ in range(10000): pass\n"
    "  n+=1\n"
    "sys.stdout.write('W %d\\n'%n);sys.stdout.flush()\n"
)
PROBE = (
    "import sys,time,json\n"
    "dur=float(sys.argv[1]);k=int(sys.argv[2]);lat=[]\n"
    "end=time.monotonic()+dur\n"
    "while time.monotonic()<end:\n"
    "  t=time.perf_counter()+0.1;time.sleep(0.1);x=0\n"
    "  for i in range(k): x+=i\n"
    "  lat.append((time.perf_counter()-t)*1000)\n"
    "lat.sort();q=lambda p:lat[min(len(lat)-1,int(p*len(lat)))]\n"
    "sys.stdout.write('P '+json.dumps({'n':len(lat),'p50':round(q(.5),1),'p95':round(q(.95),1),'max':round(lat[-1],1)})+'\\n')\n"
)
HOG = (
    "import time,sys\n"
    "b=bytearray(700<<20)\n"
    "for i in range(0,len(b),4096): b[i]=1\n"
    "end=time.time()+float(sys.argv[1])\n"
    "while time.time()<end: time.sleep(0.5)\n"
    "sys.stdout.write('ALIVE\\n')\n"
)
SPLIT = (
    'cg=/sys/fs/cgroup$(sed -n "s/^0:://p" /proc/self/cgroup); '
    'mkdir "$cg/agent" "$cg/jobs"; echo $$ > "$cg/agent/cgroup.procs"; '
    'echo +memory > "$cg/cgroup.subtree_control"; '
)


def sh(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(a, capture_output=True, text=True)


def write_scripts(d: str) -> dict:
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, body in (("burn", BURN), ("probe", PROBE), ("hog", HOG)):
        p = os.path.join(d, name + ".py")
        with open(p, "w") as fh:
            fh.write(body)
        out[name] = p
    return out


class Session:
    """One scratch "session": a delegated, split scope."""

    def __init__(self, safe: str, cpus: str, body: str):
        self.unit = "mindflock-%s-%d.scope" % (safe, int(time.time() * 1000))
        argv = [
            "systemd-run",
            "--user",
            "--scope",
            "--quiet",
            "--collect",
            "--slice=" + SLICE,
            "--unit=" + self.unit,
            "-p",
            "Delegate=yes",
            "--",
            "taskset",
            "-c",
            cpus,
            "sh",
            "-c",
            SPLIT + body,
        ]
        self.proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        self.path = ""
        for _ in range(100):
            cg = sh(
                "systemctl",
                "--user",
                "show",
                "-p",
                "ControlGroup",
                "--value",
                self.unit,
            ).stdout.strip()
            if cg and os.path.isdir("/sys/fs/cgroup" + cg + "/jobs"):
                self.path = "/sys/fs/cgroup" + cg
                break
            time.sleep(0.05)

    def result(self) -> dict:
        out, _ = self.proc.communicate()
        work = sum(int(l.split()[1]) for l in out.splitlines() if l.startswith("W "))
        probe = [json.loads(l[2:]) for l in out.splitlines() if l.startswith("P ")]
        return {
            "work": work,
            "probe_ms": probe[0] if probe else None,
            "alive": "ALIVE" in out,
        }


def calibrate(cpus: str) -> int:
    code = (
        "import time\nb=1e9\nfor _ in range(15):\n t=time.perf_counter();x=0\n"
        " for i in range(200000): x+=i\n b=min(b,time.perf_counter()-t)\n"
        "print(int(200000*0.005/b))"
    )
    return int(sh("taskset", "-c", cpus, PY, "-c", code).stdout.strip())


def slice_dir() -> str:
    cg = sh(
        "systemctl", "--user", "show", "-p", "ControlGroup", "--value", SLICE
    ).stdout.strip()
    return "/sys/fs/cgroup" + cg if cg else ""


def read(path: str) -> str:
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def pressure_total(path: str) -> int:
    for line in read(os.path.join(path, "cpu.pressure")).splitlines():
        if line.startswith("some "):
            return int(line.split("total=")[1])
    return 0


def run_phase(
    label: str, files: dict, k: int, cpus: str, secs: int, scheduler: bool
) -> dict:
    heavy_body = (
        'for i in 1 2 3 4; do sh -c "echo \\$\\$ > $cg/jobs/cgroup.procs; exec %s %s %d" & done; '
        "%s %s %d %d; wait" % (PY, files["burn"], secs, PY, files["probe"], secs - 1, k)
    )
    heavy = Session("smoke_heavy_" + label, cpus, heavy_body)
    stop = threading.Event()
    weights = []
    if scheduler:
        titles = {
            "smoke_heavy_" + label: "smoke-heavy",
            "smoke_new_" + label: "smoke-new",
        }
        sched = fs.Scheduler(
            slice_dir=slice_dir,
            logger=lambda *a, **kw: weights.append(a[1:3] + (kw.get("weight"),)),
        )

        def loop():
            while not stop.is_set():
                sched.tick(titles, level="busy")
                stop.wait(1.0)

        # the scheduler runs all along, as in the server
        threading.Thread(target=loop, daemon=True).start()
    time.sleep(8)  # the heavy one came first
    sdir = slice_dir()
    p0, t0 = pressure_total(sdir), time.monotonic()
    new = Session(
        "smoke_new_" + label, cpus, "%s %s %d %d" % (PY, files["probe"], secs - 10, k)
    )
    time.sleep(6)  # read the weights while both run
    snap = {
        "heavy_weight": read(os.path.join(heavy.path, "cpu.weight")),
        "new_weight": read(os.path.join(new.path, "cpu.weight")),
        "heavy_subtree": read(os.path.join(heavy.path, "cgroup.subtree_control")),
        "heavy_agent_weight": read(os.path.join(heavy.path, "agent", "cpu.weight")),
    }
    n_res = new.result()
    p1, t1 = pressure_total(sdir), time.monotonic()
    h_res = heavy.result()
    stop.set()
    peak = read(os.path.join(sdir, "memory.peak"))
    return {
        "heavy_total_work": h_res["work"],
        "heavy_own_agent_probe_ms": h_res["probe_ms"],
        "new_session_probe_ms": n_res["probe_ms"],
        "slice_cpu_pressure_some_pct": round(
            100.0 * (p1 - p0) / 1e6 / max(1e-3, t1 - t0), 1
        ),
        "slice_memory_peak_mb": (int(peak) >> 20) if peak.isdigit() else None,
        "weights_seen": snap,
        "decisions": [list(w) for w in weights],
    }


def memory_phase(files: dict, cpus: str) -> dict:
    hog = Session("smoke_hog", cpus, "%s %s %d" % (PY, files["hog"], 25))
    time.sleep(5)
    before = int(read(os.path.join(hog.path, "memory.current")) or 0) >> 20
    sched = fs.Scheduler(slice_dir=slice_dir, logger=lambda *a, **kw: None)
    titles = {"smoke_hog": "smoke-hog"}
    sched.tick(titles, level="ok", mem_level="low", idle=lambda t: True)
    cap = read(os.path.join(hog.path, "memory.high"))
    time.sleep(6)
    after = int(read(os.path.join(hog.path, "memory.current")) or 0) >> 20
    swap = int(read(os.path.join(hog.path, "memory.swap.current")) or 0) >> 20
    events = read(os.path.join(hog.path, "memory.events")).replace("\n", " ")
    # memory recovers: lifted after MEM_RESTORE_AFTER_S of ok
    fs.MEM_RESTORE_AFTER_S = 0.0
    sched.tick(titles, level="ok", mem_level="ok", idle=lambda t: True)
    sched.tick(titles, level="ok", mem_level="ok", idle=lambda t: True)
    lifted = read(os.path.join(hog.path, "memory.high"))
    # crash cleanup: cap it again, then a FRESH scheduler resets everything
    sched.tick(titles, level="ok", mem_level="critical", idle=lambda t: True)
    capped_again = read(os.path.join(hog.path, "memory.high"))
    n = fs.Scheduler(slice_dir=slice_dir, logger=lambda *a, **kw: None).reset_all()
    after_reset = read(os.path.join(hog.path, "memory.high"))
    res = hog.result()
    return {
        "mb_before": before,
        "memory.high_set": cap,
        "mb_after_6s": after,
        "swap_mb": swap,
        "events": events,
        "lifted_to": lifted,
        "capped_again": capped_again,
        "reset_all_changed": n,
        "memory.high_after_reset": after_reset,
        "process_survived": res["alive"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpus", default="6,7")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument(
        "--dir",
        default=os.path.join(
            os.environ.get("TMPDIR", "/tmp"), "mf-fair-share-smoke-" + TAG
        ),
    )
    args = ap.parse_args()
    if not sys.platform.startswith("linux") or not os.path.exists(
        "/sys/fs/cgroup/cgroup.controllers"
    ):
        print(json.dumps({"skipped": "needs Linux with cgroup v2"}))
        return 0
    # a short run: the same logic, shorter clocks
    fs.HEAVY_AFTER_S, fs.EWMA_S, fs.CALM_AFTER_S = 5.0, 3.0, 10.0
    files = write_scripts(args.dir)
    report: dict = {
        "cpus": args.cpus,
        "seconds": args.seconds,
        "load_before": os.getloadavg(),
    }
    try:
        report["k"] = k = calibrate(args.cpus)
        report["before"] = run_phase(
            "b", files, k, args.cpus, args.seconds, scheduler=False
        )
        report["after"] = run_phase(
            "a", files, k, args.cpus, args.seconds, scheduler=True
        )
        report["memory"] = memory_phase(files, args.cpus)
    finally:
        for u in sh(
            "systemctl",
            "--user",
            "list-units",
            "--all",
            "--plain",
            "--no-legend",
            "mindflock-smoke_*",
        ).stdout.splitlines():
            if u.split():
                sh("systemctl", "--user", "stop", u.split()[0])
        sh("systemctl", "--user", "stop", SLICE, "mfscratch.slice")
        report["leftover_units"] = sh(
            "sh",
            "-c",
            "systemctl --user list-units --all --no-legend 'mfscratch*' 'mindflock-smoke_*' | wc -l",
        ).stdout.strip()
        report["load_after"] = os.getloadavg()
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
