#!/usr/bin/env python3
"""MindFlock performance check: the same scripted run on any checkout.

It boots the sealed scratch preview (``scripts/mfpreview``) of the checkout
you name, seeds the same stub sessions, and measures, five times each:

* ``bytes``   what the first screen (``/``) and the phone page (``/m``) load,
  file by file, and the sizes on disk of the bundle, CSS, fonts and chunks;
* ``browser`` JS heap after load, long tasks, and the time from a click to
  the change you can see, for eight everyday clicks;
* ``soak``    ten minutes of use (switch sessions and views, open and close
  dialogs, type, close a session and start another), heap before and after;
* ``polls``   requests per minute from one idle window, one hidden window and
  the phone page;
* ``server``  the server's memory and CPU at rest with 0, 14 and 40 sessions,
  event-loop stalls, files opened and programs started per minute, and the
  memory MindFlock adds for each session.

Run it with the checkout's own Python (the preview starts the server with the
interpreter that runs this script)::

    uv run --group dev --group web python scripts/qa/perf.py \\
        --checkout . --label 1.0 --out /tmp/perf-1.0

To measure another version, check it out in a scratch worktree
(``git worktree add --detach /tmp/v024 v0.24.0``) and pass ``--checkout
/tmp/v024``; that checkout's own ``scripts/mfpreview`` serves its own
committed bundle. A 1.0 checkout serves ``backend/web/static`` as it is:
build the frontend there first (``npm run build`` in ``frontend/``).

The Mac this runs on may be shared: before every measure it waits until the
1-minute load is under ``--max-load`` (default 8) and writes the load beside
the number. Results go to ``<out>/results.json``; ``scripts/qa/perf_report.py``
turns two of them into the tables in ``docs/qa/1.0-performance.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

HERE = Path(__file__).resolve().parent

# --------------------------------------------------------------------------- #
# The shared machine
# --------------------------------------------------------------------------- #
MAX_LOAD = 8.0


def load1() -> float:
    return round(os.getloadavg()[0], 2)


def calm(max_wait: float = 3600.0) -> float:
    """Wait until the 1-minute load is under MAX_LOAD; return it."""
    deadline = time.time() + max_wait
    while True:
        now = load1()
        if now < MAX_LOAD or time.time() > deadline:
            return now
        log("load %.2f ≥ %.1f: waiting" % (now, MAX_LOAD))
        time.sleep(20)


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def summary(values: List[float], worst: str = "max") -> Dict[str, Any]:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0}
    return {
        "n": len(vals),
        "median": round(statistics.median(vals), 3),
        "worst": round(max(vals) if worst == "max" else min(vals), 3),
        "all": [round(v, 3) for v in vals],
    }


# --------------------------------------------------------------------------- #
# The preview of the checkout under test
# --------------------------------------------------------------------------- #
class Preview:
    """Imports ``<checkout>/scripts/mfpreview`` and drives one sandbox."""

    def __init__(self, checkout: Path) -> None:
        self.checkout = checkout.resolve()
        sys.path.insert(0, str(self.checkout / "scripts"))
        import mfpreview.sandbox as sbm  # noqa: E402
        import mfpreview.scenarios as scm  # noqa: E402
        import mfpreview.shots as shm  # noqa: E402

        self.sbm, self.scm, self.shm = sbm, scm, shm
        assert Path(sbm.__file__).resolve().is_relative_to(self.checkout), sbm.__file__
        hooks_src = HERE / "perf_hooks" / "sitecustomize.py"

        class PerfSandbox(sbm.Sandbox):
            def build_env(inner):  # noqa: N805
                env = super().build_env()
                hooks = inner.scratch / "perfhooks"
                hooks.mkdir(exist_ok=True)
                shutil.copy(hooks_src, hooks / "sitecustomize.py")
                env["PYTHONPATH"] = str(hooks) + os.pathsep + env.get("PYTHONPATH", "")
                env["MFPERF_OUT"] = str(hooks / "counters.json")
                inner.env = env
                return env

        self.Sandbox = PerfSandbox
        self.sb = None
        self.repos: Dict[str, str] = {}
        self.titles: List[str] = []
        self.serial = 0

    # -- life ---------------------------------------------------------------
    def start(self, run_dir: Path) -> None:
        self.sb = self.Sandbox(scenario="empty", run_dir=run_dir, onboarded=True)
        self.sb.start()
        self.repos = self.scm.make_repos(self.sb)
        self.base = self.sb.base_url
        log("preview of %s at %s" % (self.checkout, self.base))

    def stop(self) -> None:
        if self.sb is not None:
            self.sb.stop()
            self.sb = None

    def call(self, method: str, path: str, body: Any = None):
        return self.sbm.call(self.base, method, path, body)

    def counters_path(self) -> Path:
        return self.sb.scratch / "perfhooks" / "counters.json"

    # -- sessions -----------------------------------------------------------
    @staticmethod
    def role(i: int) -> Dict[str, Any]:
        """Session i's stub screen: 1 in 7 asks a permission, 2 in 7 work."""
        k = i % 7
        if k == 0:
            return {
                "screen": "ask",
                "lines": ["I need a dependency for this."],
                "ask": {
                    "tool": "Bash command",
                    "command": "uv add httpx",
                    "why": "Add httpx as a dependency",
                },
            }
        if k in (1, 4):
            return {
                "screen": "working",
                "lines": ["Reading the code and writing the change."],
            }
        return {"screen": "idle", "lines": ["Done. Anything else?"]}

    def add_sessions(self, upto: int) -> List[str]:
        """Start sessions until there are ``upto`` of ours; returns new titles."""
        made = []
        while len(self.titles) < upto:
            self.serial += 1
            i = self.serial
            title = "perf-%02d" % i
            role = self.role(i)
            spec = {
                "repo": "acme-api" if i % 2 else "acme-web",
                "prompt": "Performance check session %d" % i,
                "role": role,
            }
            self.scm.SESSIONS[title] = spec
            self.sb.set_roles({title: dict(role, prompt=spec["prompt"])})
            problems: List[str] = []
            if self.scm.create_session(self.sb, title, self.repos, problems):
                self.titles.append(title)
                made.append(title)
            else:
                log("could not start %s: %s" % (title, problems))
                if self.serial > upto * 3:
                    break
        return made

    def kill_session_api(self, title: str) -> None:
        self.call("DELETE", "/api/instances/" + title)
        if title in self.titles:
            self.titles.remove(title)

    def rows(self) -> List[dict]:
        return self.scm._rows(self.sb)

    # -- processes ----------------------------------------------------------
    def processes(self) -> Dict[str, Any]:
        """RSS (MB) and CPU seconds of the server and of everything the
        scratch tmux server runs, by kind."""
        import psutil

        out: Dict[str, Any] = {}
        srv = psutil.Process(self.sb.proc.pid)
        sock = str(self.sb.tmux_socket)
        scratch = str(self.sb.scratch)
        groups: Dict[str, List[Any]] = {"server": [srv]}

        def kids(p) -> List[Any]:
            # A child may end while the tree is walked (a git or tmux call):
            # that is the server at work, not a fault.
            try:
                return p.children(recursive=True)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                return []

        for child in kids(srv):
            groups.setdefault("server-children", []).append(child)
        seen = {p.pid for ps in groups.values() for p in ps}
        for p in psutil.process_iter(["pid", "name", "cmdline", "ppid"]):
            if p.pid in seen:
                continue
            try:
                cmd = " ".join(p.info["cmdline"] or [])
            except Exception:  # noqa: BLE001
                continue
            if sock in cmd and "tmux" in (p.info["name"] or ""):
                groups.setdefault("tmux", []).append(p)
                seen.add(p.pid)
                for c in kids(p):
                    if c.pid in seen:
                        continue
                    seen.add(c.pid)
                    try:
                        ccmd = " ".join(c.cmdline())
                    except Exception:  # noqa: BLE001
                        continue
                    kind = "agent" if "/bin/claude" in ccmd else "tmux-children"
                    groups.setdefault(kind, []).append(c)
            elif scratch in cmd:
                groups.setdefault("other-in-scratch", []).append(p)
                seen.add(p.pid)
        for kind, procs in groups.items():
            rss = 0
            cpu = 0.0
            n = 0
            names: Dict[str, int] = {}
            for p in procs:
                try:
                    rss += p.memory_info().rss
                    t = p.cpu_times()
                    cpu += t.user + t.system
                    n += 1
                    names[p.name()] = names.get(p.name(), 0) + 1
                except Exception:  # noqa: BLE001
                    pass
            out[kind] = {
                "footprint_mb": (
                    round(sum(footprint_mb(p.pid) or 0 for p in procs), 1)
                    if kind in ("server", "tmux")
                    else None
                ),
                "n": n,
                "rss_mb": round(rss / 2**20, 1),
                "cpu_s": round(cpu, 3),
                "names": names,
            }
        return out

    def counters(self) -> Dict[str, Any]:
        try:
            return json.loads(self.counters_path().read_text())
        except (OSError, ValueError):
            return {}


def footprint_mb(pid: int) -> Optional[float]:
    """macOS's own count of a process's memory (dirty + compressed + swapped),
    steadier than RSS, which the system's compressor shrinks under pressure.
    None where ``footprint`` is missing (Linux: use RSS)."""
    import re
    import subprocess

    try:
        out = subprocess.run(
            ["footprint", "-p", str(pid)], capture_output=True, text=True, timeout=30
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"Footprint:\s*([\d.]+)\s*(KB|MB|GB)", out)
    if not m:
        return None
    return round(
        float(m.group(1)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m.group(2)], 1
    )


def counter_delta(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """What the server's counters did between two snapshots."""

    def diff(key):
        x, y = a.get(key) or {}, b.get(key) or {}
        d = {k: y.get(k, 0) - x.get(k, 0) for k in y}
        return {k: v for k, v in sorted(d.items(), key=lambda kv: -kv[1]) if v}

    t0, t1 = a.get("t", 0), b.get("t", 0)
    lags = [lag for (t, lag) in (b.get("lags") or []) if t > t0]
    opens = diff("opens")
    spawns = diff("spawns")
    callers = diff("callers")
    return {
        "seconds": round(t1 - t0, 1),
        "opens": sum(opens.values()),
        "top_opens": dict(list(opens.items())[:12]),
        "spawns": sum(spawns.values()),
        "top_spawns": dict(list(spawns.items())[:8]),
        "top_spawn_callers": dict(list(callers.items())[:15]),
        "stalls_over_50ms": sum(1 for x in lags if x >= 0.05),
        "stalls_over_250ms": sum(1 for x in lags if x >= 0.25),
        "worst_stall_ms": round(max(lags) * 1000, 1) if lags else 0.0,
    }


# --------------------------------------------------------------------------- #
# Server at rest
# --------------------------------------------------------------------------- #
def measure_rest(pv: Preview, label: str, runs: int, window: float) -> Dict[str, Any]:
    """``runs`` windows of ``window`` seconds with no browser open."""
    samples = []
    for r in range(runs):
        load = calm()
        p0, c0 = pv.processes(), pv.counters()
        t0 = time.time()
        time.sleep(window)
        p1, c1 = pv.processes(), pv.counters()
        dt = time.time() - t0
        cd = counter_delta(c0, c1)
        per_min = 60.0 / max(cd["seconds"], 1e-6)
        samples.append(
            {
                "load": load,
                "load_after": load1(),
                "server_rss_mb": p1["server"]["rss_mb"],
                "server_footprint_mb": p1["server"]["footprint_mb"],
                "server_cpu_pct": round(
                    100 * (p1["server"]["cpu_s"] - p0["server"]["cpu_s"]) / dt, 2
                ),
                "tmux_rss_mb": p1.get("tmux", {}).get("rss_mb", 0),
                "processes": p1,
                "opens_per_min": round(cd["opens"] * per_min, 1),
                "spawns_per_min": round(cd["spawns"] * per_min, 1),
                "stalls_over_50ms": cd["stalls_over_50ms"],
                "worst_stall_ms": cd["worst_stall_ms"],
                "counters": cd,
            }
        )
        log(
            "rest %s #%d: server %.0f MB (footprint %s) %.2f%% CPU, %d opens/min, %d spawns/min, "
            "worst stall %.0f ms (load %.1f)"
            % (
                label,
                r + 1,
                samples[-1]["server_rss_mb"],
                samples[-1]["server_footprint_mb"],
                samples[-1]["server_cpu_pct"],
                samples[-1]["opens_per_min"],
                samples[-1]["spawns_per_min"],
                samples[-1]["worst_stall_ms"],
                load,
            )
        )
    return {
        "samples": samples,
        "server_rss_mb": summary([s["server_rss_mb"] for s in samples]),
        "server_footprint_mb": summary([s["server_footprint_mb"] for s in samples]),
        "server_cpu_pct": summary([s["server_cpu_pct"] for s in samples]),
        "opens_per_min": summary([s["opens_per_min"] for s in samples]),
        "spawns_per_min": summary([s["spawns_per_min"] for s in samples]),
        "worst_stall_ms": summary([s["worst_stall_ms"] for s in samples]),
        "loads": [s["load"] for s in samples],
    }


# --------------------------------------------------------------------------- #
# The browser
# --------------------------------------------------------------------------- #
INIT_JS = r"""
(() => {
  window.__mfLong = [];
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) window.__mfLong.push([e.startTime, e.duration]);
    }).observe({ type: 'longtask', buffered: true });
  } catch (e) {}
  // One timed interaction at a time: the first pointerdown/keydown after
  // arming starts the clock; the first frame after `done()` holds stops it.
  window.__mfArm = (doneSrc, kind, thenSrc) => {
    window.__mfResult = undefined;
    window.__mfResult2 = undefined;
    const done = new Function('return (' + doneSrc + ')');
    // Optional: a later state of the same interaction (the card gone after
    // its flight), timed from the same press.
    const later = thenSrc ? new Function('return (' + thenSrc + ')') : null;
    const tick2 = () => {
      let ok = false;
      try { ok = !!later(); } catch (e) {}
      if (ok) { window.__mfResult2 = performance.now() - t0; return; }
      if (performance.now() - t0 < 15000) requestAnimationFrame(tick2);
    };
    let t0 = null;
    const start = (e) => { if (t0 === null) t0 = e.timeStamp; };
    const evs = kind === 'key' ? ['keydown'] : ['pointerdown', 'mousedown'];
    for (const ev of evs) window.addEventListener(ev, start, { capture: true, once: true });
    const tick = () => {
      let ok = false;
      try { ok = t0 !== null && !!done(); } catch (e) {}
      if (ok) {
        requestAnimationFrame(() => setTimeout(() => {
          window.__mfResult = performance.now() - t0;
        }, 0));
        if (later) tick2();
        return;
      }
      if (window.__mfResult === undefined) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  window.__mfVisible = (sel) => {
    const el = typeof sel === 'string' ? document.querySelector(sel) : sel;
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return false;
    const s = getComputedStyle(el);
    return s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0.05;
  };
})();
"""

#: Makes the page believe its window is hidden (document.hidden, the
#: visibilitychange event): what the app's own code reads to stop polling.
#: Headless Chrome reports every page visible, so this is how a hidden window
#: is made; a real hidden tab is throttled further by Chrome, never less.
HIDE_JS = r"""
(() => {
  Object.defineProperty(Document.prototype, 'hidden', { configurable: true, get() { return true; } });
  Object.defineProperty(Document.prototype, 'visibilityState', { configurable: true, get() { return 'hidden'; } });
  Document.prototype.hasFocus = function () { return false; };
  const fire = () => { document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('blur')); };
  document.addEventListener('DOMContentLoaded', () => setTimeout(fire, 0));
  setTimeout(fire, 3000);
})();
"""


def chrome() -> Optional[str]:
    for c in (
        os.environ.get("MINDFLOCK_CHROME"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ):
        if c and os.path.exists(c):
            return c
    return None


class Browser:
    def __init__(self, pv: Preview) -> None:
        from playwright.sync_api import sync_playwright

        self.pv = pv
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.launch(
            executable_path=chrome(),
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        try:
            version = str(pv.call("GET", "/api/remote/hello")[1].get("version") or "")
        except Exception:  # noqa: BLE001
            version = ""
        prefs: Dict[str, Any] = {"theme": "dark", "welcome_tour": True, "hints": False}
        if version:
            prefs["whats_new_seen"] = (
                pv.shm.seen_floor(version) if hasattr(pv.shm, "seen_floor") else version
            )
        pv.call("POST", "/api/prefs", prefs)

    def close(self) -> None:
        try:
            self.browser.close()
        finally:
            self._pw.stop()

    def context(self, phone: bool = False, hidden: bool = False, tiles: str = ""):
        local = {
            "cs_theme": "dark",
            "mf_welcome_tour": "true",
            "mf_hints": "false",
            "mf_view": "grid",
        }
        if tiles:
            # The Terminals layout (both versions default to Auto, which
            # shows 9 tiles in 0.24 and the focused + most urgent in 1.0).
            local["cs_viewmode"] = tiles
        ctx = self.browser.new_context(
            viewport=(
                {"width": 390, "height": 844}
                if phone
                else {"width": 1440, "height": 900}
            ),
            is_mobile=phone,
            has_touch=phone,
            color_scheme="dark",
        )
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try {"
            " if (!sessionStorage.getItem('mfpv:' + k)) { localStorage.setItem(k, kv[k]);"
            " sessionStorage.setItem('mfpv:' + k, '1'); } } catch (e) {} } })();"
            % json.dumps(local)
        )
        ctx.add_init_script(INIT_JS)
        if hidden:
            ctx.add_init_script(HIDE_JS)
        return ctx

    def open(self, ctx, path: str = "/", wait_boot: bool = True):
        page = ctx.new_page()
        net = NetLog(page)
        page.goto(self.pv.base + path, wait_until="load")
        if wait_boot and path == "/":
            try:
                page.locator("#boot-loading").wait_for(state="detached", timeout=30_000)
            except Exception:  # noqa: BLE001
                log("boot screen still up after 30 s")
        return page, net


class NetLog:
    """Every request a page makes, with its transferred and decoded size."""

    def __init__(self, page) -> None:
        self.page = page
        self.cdp = page.context.new_cdp_session(page)
        # Room for every body (the default buffer drops older ones, and a
        # dropped body would count as 0 bytes).
        self.cdp.send(
            "Network.enable",
            {"maxTotalBufferSize": 200 * 2**20, "maxResourceBufferSize": 50 * 2**20},
        )
        self.reqs: Dict[str, Dict[str, Any]] = {}
        self.ws_sent = 0
        self.ws_recv = 0
        self.cdp.on("Network.requestWillBeSent", self._sent)
        self.cdp.on("Network.responseReceived", self._resp)
        self.cdp.on("Network.loadingFinished", self._done)
        self.cdp.on("Network.webSocketFrameSent", self._wss)
        self.cdp.on("Network.webSocketFrameReceived", self._wsr)

    def _sent(self, e):
        self.reqs[e["requestId"]] = {
            "url": e["request"]["url"],
            "method": e["request"]["method"],
            "t": time.time(),
            "bytes": 0,
            "body": 0,
            "type": e.get("type", ""),
        }

    def _resp(self, e):
        r = self.reqs.get(e["requestId"])
        if r is not None:
            r["status"] = e["response"].get("status")
            r["mime"] = e["response"].get("mimeType")

    def _done(self, e):
        r = self.reqs.get(e["requestId"])
        if r is not None:
            r["bytes"] = int(e.get("encodedDataLength") or 0)

    def _wss(self, e):
        self.ws_sent += 1

    def _wsr(self, e):
        self.ws_recv += 1

    def since(self, t0: float) -> List[Dict[str, Any]]:
        return [r for r in list(self.reqs.values()) if r["t"] >= t0]

    def body_sizes(self) -> None:
        for rid, r in list(self.reqs.items()):
            if r.get("body") or r.get("type") in ("WebSocket", "EventSource"):
                continue
            try:
                got = self.cdp.send("Network.getResponseBody", {"requestId": rid})
                body = got.get("body") or ""
                r["body"] = (
                    (len(body) * 3 // 4)
                    if got.get("base64Encoded")
                    else len(body.encode())
                )
            except Exception:  # noqa: BLE001
                pass


def kind_of(url: str) -> str:
    from urllib.parse import urlparse

    path = urlparse(url).path
    if path.startswith("/api/") or path.startswith("/ws"):
        return "api"
    if path in ("/app.js",) or path.endswith("/app.js"):
        return "app.js"
    if "/js/chunks/" in path:
        return "lazy chunk"
    if path.endswith(".css"):
        return "css"
    if path.endswith((".woff2", ".woff", ".ttf")):
        return "font"
    if path.endswith((".svg", ".png", ".ico", ".webp", ".jpg")):
        return "icon/image"
    if path.endswith(".js") or path.endswith(".mjs"):
        return "other js"
    if path in ("/", "/m") or path.endswith(".html"):
        return "html"
    return "other"


def heap(page) -> Dict[str, float]:
    cdp = page.context.new_cdp_session(page)
    cdp.send("HeapProfiler.enable")
    for _ in range(2):
        cdp.send("HeapProfiler.collectGarbage")
    used = cdp.send("Runtime.getHeapUsage")
    cdp.send("Performance.enable")
    metrics = {
        m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]
    }
    cdp.detach()
    return {
        "heap_mb": round(used["usedSize"] / 2**20, 2),
        "dom_nodes": int(metrics.get("Nodes", 0)),
        "listeners": int(metrics.get("JSEventListeners", 0)),
    }


def long_tasks(page, since_ms: float = 0.0) -> List[List[float]]:
    try:
        return [x for x in page.evaluate("window.__mfLong || []") if x[0] >= since_ms]
    except Exception:  # noqa: BLE001
        return []


def dismiss(page) -> None:
    for _ in range(4):
        later = page.get_by_role("button", name="Later", exact=True)
        try:
            vis = [b for b in later.all() if b.is_visible()]
            if not vis:
                return
            vis[0].click(timeout=3_000)
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.5)


# --------------------------------------------------------------------------- #
# Clicks: what to press and what change to wait for, per UI generation
# --------------------------------------------------------------------------- #
class Clicks:
    """The eight timed interactions. ``gen`` is "1.0" or "0.24" (the two UIs
    name the same places differently); each returns milliseconds or None."""

    def __init__(self, page, pv: Preview, gen: str) -> None:
        self.page, self.pv, self.gen = page, pv, gen

    def timed(
        self,
        done_js: str,
        act: Callable[[], None],
        kind: str = "click",
        timeout: float = 15.0,
        then_js: str = "",
    ) -> Optional[float]:
        # A pop-up that came up since (0.24's "needs you" card when a stub
        # asks again) would take the click: put it off first, as a person
        # would, and outside the timing.
        dismiss(self.page)
        self.page.evaluate(
            "([d, k, t]) => window.__mfArm(d, k, t)", [done_js, kind, then_js or ""]
        )
        try:
            act()
            self.page.wait_for_function(
                "window.__mfResult !== undefined", timeout=timeout * 1000
            )
            return round(float(self.page.evaluate("window.__mfResult")), 1)
        except Exception as err:  # noqa: BLE001
            log(
                "timed action failed (%s): %s"
                % (done_js[:60], str(err).splitlines()[0][:200])
            )
            return None

    def escape(self) -> None:
        self.page.keyboard.press("Escape")
        time.sleep(0.4)

    # -- the places ----------------------------------------------------------
    def home(self) -> None:
        """Back to the sessions (grid) view with nothing open over it."""
        for _ in range(2):
            self.escape()
        try:
            self.page.locator(SEL[self.gen]["terminals_btn"]).first.click(timeout=3000)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
        fold = self.page.locator("button.quiet-fold-btn")
        try:
            if fold.count() and fold.first.is_visible():
                fold.first.click(timeout=3000)
                time.sleep(0.4)
        except Exception:  # noqa: BLE001
            pass

    def row(self, title: str):
        """The sidebar row of ``title``, unfolding the quiet ones if needed."""
        loc = self.page.locator("li.inst[data-title='%s']" % title)
        if not loc.count():
            fold = self.page.locator("button.quiet-fold-btn")
            if fold.count() and fold.first.is_visible():
                fold.first.click(timeout=3000)
                time.sleep(0.5)
        return loc.first

    def switch_session(self, title: str) -> Optional[float]:
        row = self.row(title)
        row.scroll_into_view_if_needed(timeout=5000)
        target = (
            ".inst-row"
            if self.page.locator("li.inst[data-title='%s'] .inst-row" % title).count()
            else "span.title"
        )
        done = (
            "(() => { const p = document.querySelector(\"section.pane[data-title='%s']\");"
            " return p && window.__mfVisible(p) && p.classList.contains('focused'); })()"
            % title
        )
        return self.timed(done, lambda: row.locator(target).first.click(timeout=5000))

    def close_session(self, title: str) -> Optional[float]:
        row = self.row(title)
        row.scroll_into_view_if_needed(timeout=5000)
        row.hover(timeout=5000)
        btn = row.locator("button.kill").first
        done = "!document.querySelector(\"li.inst[data-title='%s']\")" % title
        ms = self.timed(done, lambda: btn.click(timeout=5000, force=True))
        # Some builds ask first: confirm with the dialog's own button.
        if ms is None:
            for name in ("Close", "Close session", "Yes, close", "Kill"):
                b = self.page.get_by_role("button", name=name, exact=True)
                if b.count() and b.first.is_visible():
                    ms = self.timed(done, lambda: b.first.click(timeout=5000))
                    break
        return ms

    def server_gone(
        self, title: str, t0: float, timeout: float = 30.0
    ) -> Optional[float]:
        """Seconds from ``t0`` until the server no longer lists ``title`` and
        its tmux session has ended."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not any(r.get("title") == title for r in self.pv.rows()):
                return round(time.time() - t0, 2)
            time.sleep(0.05)
        return None

    def open_new(self) -> Optional[float]:
        btn = self.page.locator("#new-btn").first
        ms = self.timed(
            "window.__mfVisible('#new-dialog')", lambda: btn.click(timeout=5000)
        )
        self.escape()
        return ms

    def open_settings(self, hover_s: float = 0.0) -> Optional[float]:
        btn = self.page.locator("#settings-btn").first
        sel = SEL[self.gen]["settings_view"]
        if hover_s:
            btn.hover(timeout=5000)
            time.sleep(hover_s)
        ms = self.timed(
            "window.__mfVisible('%s') && !!document.querySelector('%s button')"
            % (sel, sel),
            lambda: btn.click(timeout=5000),
        )
        self.escape()
        self.home()
        return ms

    def open_needs_you(self) -> Optional[float]:
        btn = self.page.locator(SEL[self.gen]["needs_you_btn"]).first
        ms = self.timed(
            "window.__mfVisible('%s')" % SEL[self.gen]["needs_you_view"],
            lambda: btn.click(timeout=5000),
        )
        return ms

    def answer_card(self) -> Optional[float]:
        """Approve the first permission card in Needs you / Decisions: done
        when that card has gone (its button left, or the next card shows)."""
        allow = self.page.locator(SEL[self.gen]["allow_btn"]).first
        try:
            allow.wait_for(state="visible", timeout=8000)
        except Exception:  # noqa: BLE001
            log("no card to answer")
            return None
        self.page.evaluate(
            "(sel) => { window.__mfCard = document.querySelector(sel);"
            " const s = document.querySelector('#decisions-view .dc-session');"
            " window.__mfWho = s ? s.textContent : ''; }",
            SEL[self.gen]["allow_btn"],
        )
        # Gone: the card's button left the screen, or the next card is up.
        gone = (
            "(() => { const b = window.__mfCard; if (!b || !b.isConnected || !window.__mfVisible(b)) return true;"
            " const s = document.querySelector('#decisions-view .dc-session');"
            " return !s || s.textContent !== window.__mfWho; })()"
        )
        # The first visible change: the card starts its flight off the deck
        # (both versions draw it with a dc-exit-* class), or is already gone.
        moved = (
            "(() => { const b = window.__mfCard; const a = b && b.closest('article, .dc-card');"
            " if (a && /\\bdc-exit-/.test(a.className)) return true; return %s; })()"
            % gone
        )
        self.card_gone_s = None
        ms = self.timed(moved, lambda: allow.click(timeout=5000), then_js=gone)
        try:
            self.page.wait_for_function(
                "window.__mfResult2 !== undefined", timeout=15000
            )
            self.card_gone_s = round(
                float(self.page.evaluate("window.__mfResult2")) / 1000, 3
            )
        except Exception:  # noqa: BLE001
            pass
        return ms

    def open_canvas(self, hover_s: float = 0.0) -> Optional[float]:
        pre = SEL[self.gen]["canvas_pre"]
        if pre:
            self.page.locator(pre).first.click(timeout=5000)
            time.sleep(0.8)
        btn = self.page.locator(SEL[self.gen]["canvas_btn"]).first
        if hover_s:
            btn.hover(timeout=5000)
            time.sleep(hover_s)
        return self.timed(
            "window.__mfVisible('%s')" % SEL[self.gen]["canvas_view"],
            lambda: btn.click(timeout=5000),
        )

    def type_in_terminal(self, title: str, text: str) -> List[Optional[float]]:
        pane = "section.pane[data-title='%s']" % title
        self.page.locator(pane + " .xterm").first.click(timeout=5000)
        time.sleep(0.3)
        out: List[Optional[float]] = []
        typed = ""
        for ch in text:
            typed += ch
            done = (
                '(() => { const r = document.querySelector("%s .xterm-rows");'
                " return r && r.textContent.includes(%s); })()"
                % (pane, json.dumps(typed))
            )
            out.append(
                self.timed(done, lambda ch=ch: self.page.keyboard.press(ch), kind="key")
            )
        self.page.keyboard.press("Control+U")
        return out


#: Selectors that differ between the two UIs.
SEL: Dict[str, Dict[str, str]] = {
    "1.0": {
        "terminals_btn": "#view-terminals-btn",
        "needs_you_btn": "#todo-btn",
        "needs_you_view": "#decisions-view",
        "allow_btn": "#decisions-view button.dc-approve",
        "canvas_pre": "#view-routes-btn",
        "canvas_btn": "button.rp-tab:has-text('Canvas')",
        "canvas_view": "#sky-view",
        "settings_view": "#settings-page",
    },
    "0.24": {
        "terminals_btn": "button.vt[aria-label='Terminals']",
        "needs_you_btn": "button.vt[aria-label^='Decisions']",
        "needs_you_view": "#decisions-view",
        "allow_btn": "#decisions-view button.dc-approve",
        "canvas_pre": "",
        "canvas_btn": "button.vt[aria-label^='Overview']",
        "canvas_view": "#sky-view",
        "settings_view": "#settings-dialog",
    },
}


# --------------------------------------------------------------------------- #
# Parts
# --------------------------------------------------------------------------- #
def part_probe(pv: Preview, br: Browser, out: Path) -> Dict[str, Any]:
    """Dump the buttons a person can press (to write SEL) and a screenshot."""
    ctx = br.context()
    page, _ = br.open(ctx)
    time.sleep(6)
    dismiss(page)
    page.screenshot(path=str(out / "probe.png"))
    found = page.evaluate(
        """() => [...document.querySelectorAll('button, a, [role=button], [role=tab]')]
          .filter(e => window.__mfVisible(e))
          .map(e => ({id: e.id, cls: e.className && String(e.className).slice(0, 80),
                      label: e.getAttribute('aria-label') || e.title || '',
                      text: (e.innerText || '').trim().slice(0, 40)}))"""
    )
    (out / "probe.json").write_text(json.dumps(found, indent=1))
    ctx.close()
    return {"buttons": len(found)}


def disk_sizes(checkout: Path) -> Dict[str, Any]:
    st = checkout / "backend" / "web" / "static"

    def size(p: Path) -> int:
        return p.stat().st_size if p.exists() else 0

    chunks = (
        sorted((st / "js" / "chunks").glob("*.js"))
        if (st / "js" / "chunks").exists()
        else []
    )
    fonts = sorted((st / "fonts").glob("*.woff2")) if (st / "fonts").exists() else []
    phone = (
        sorted(st.glob("mobile*.js"))
        + sorted(st.glob("mobile*.css"))
        + [st / "mobile.html"]
    )
    return {
        "app.js": size(st / "app.js"),
        "style.css": size(st / "style.css"),
        "theme.css": size(st / "theme.css"),
        "fonts_woff2": sum(size(f) for f in fonts),
        "fonts": {f.name: size(f) for f in fonts},
        "chunks": {c.name: size(c) for c in chunks},
        "chunks_total": sum(size(c) for c in chunks),
        "phone_files": {p.name: size(p) for p in phone if p.exists()},
        "phone_total": sum(size(p) for p in phone if p.exists()),
    }


def part_bytes(pv: Preview, br: Browser, runs: int) -> Dict[str, Any]:
    res: Dict[str, Any] = {"disk": disk_sizes(pv.checkout), "desktop": [], "phone": []}
    for which, path, phone in (("desktop", "/", False), ("phone", "/m", True)):
        for r in range(runs):
            load = calm()
            ctx = br.context(phone=phone)
            page, net = br.open(ctx, path)
            time.sleep(8)
            net.body_sizes()
            by: Dict[str, Dict[str, int]] = {}
            files = []
            for q in list(net.reqs.values()):
                k = kind_of(q["url"])
                d = by.setdefault(k, {"n": 0, "wire": 0, "body": 0})
                d["n"] += 1
                d["wire"] += q["bytes"]
                d["body"] += q.get("body") or 0
                if k != "api":
                    files.append(
                        [q["url"].replace(pv.base, ""), q["bytes"], q.get("body") or 0]
                    )
            res[which].append({"load": load, "by_kind": by, "files": sorted(files)})
            log(
                "bytes %s #%d: %s (load %.1f)"
                % (
                    which,
                    r + 1,
                    ", ".join(
                        "%s %d KB" % (k, v["body"] // 1024)
                        for k, v in sorted(by.items())
                    ),
                    load,
                )
            )
            ctx.close()
    return res


ACTIONS = (
    "close a session",
    "switch session",
    "open Needs you",
    "answer a card",
    "open New",
    "open Settings",
    "open the Canvas",
    "type in a terminal",
)


def safe(fn: Callable[[], Any], fallback: Any = None, what: str = "") -> Any:
    try:
        return fn()
    except Exception as err:  # noqa: BLE001 — one stubborn click never ends the run
        log(
            "action failed (%s): %s"
            % (what or getattr(fn, "__name__", "?"), str(err).splitlines()[0][:200])
        )
        return fallback


def one_cycle(
    page,
    pv: Preview,
    ck: Clicks,
    times: Dict[str, List],
    extra: Dict[str, List],
    rng: random.Random,
    n_sessions: int,
) -> None:
    """One round of everyday use; appends to ``times``."""
    titles = list(pv.titles)
    safe(ck.home)
    dismiss(page)
    # switch session (twice, to two different ones, neither the focused one)
    focused = safe(
        lambda: page.evaluate(
            "(document.querySelector('section.pane.focused') || {dataset: {}}).dataset.title"
        )
    )
    for t in rng.sample([x for x in titles if x != focused], 2):
        if t != focused:
            times["switch session"].append(safe(lambda: ck.switch_session(t)))
        focused = t
        time.sleep(0.4)
    # type in a terminal: an idle session's prompt echoes what you type
    idle = [t for t in titles if pv.scm.SESSIONS[t]["role"]["screen"] == "idle"]
    last = focused
    idle = [x for x in idle if x != last]
    if idle:
        t = rng.choice(idle)
        times["switch session"].append(safe(lambda: ck.switch_session(t)))
        time.sleep(0.6)
        times["type in a terminal"].extend(
            safe(lambda: ck.type_in_terminal(t, "perf"), [None])
        )
    # open New, Settings
    safe(ck.home)
    times["open New"].append(safe(ck.open_new))
    safe(ck.home)
    times["open Settings"].append(safe(ck.open_settings))
    # Needs you, answer a card there
    safe(ck.home)
    times["open Needs you"].append(safe(ck.open_needs_you))
    time.sleep(0.8)
    answered = safe(ck.answer_card)
    times["answer a card"].append(answered)
    extra.setdefault("card off the deck after a Yes (s)", []).append(
        getattr(ck, "card_gone_s", None)
    )
    # the Canvas
    safe(ck.home)
    times["open the Canvas"].append(safe(ck.open_canvas))
    time.sleep(0.8)
    # close a session, then start a new one (same role mix) in its place
    safe(ck.home)
    victim = rng.choice(
        [t for t in titles if pv.scm.SESSIONS[t]["role"]["screen"] != "ask"] or titles
    )
    t0 = time.time()
    times["close a session"].append(safe(lambda: ck.close_session(victim)))
    gone = ck.server_gone(victim, t0)
    extra["session gone on the server (s)"].append(gone)
    if victim in pv.titles:
        pv.titles.remove(victim)
    pv.add_sessions(n_sessions)
    # An answered stub asks again by itself a few seconds later.


def part_firstopen(pv: Preview, br: Browser, runs: int, gen: str) -> Dict[str, Any]:
    """The first open of Settings and of the Canvas in a fresh window (1.0
    loads both from the chunk of pages that load on first open), with no
    pause on the button and with a person's short hover (300 ms) first."""
    got: Dict[str, List] = {}
    for r in range(runs):
        for what in ("Settings", "the Canvas"):
            for hover in (0.0, 0.3):
                load = calm()
                ctx = br.context()
                try:
                    page, _net = br.open(ctx)
                    time.sleep(8)
                    dismiss(page)
                    ck = Clicks(page, pv, gen)
                    ck.home()
                    fn = ck.open_settings if what == "Settings" else ck.open_canvas
                    ms = safe(lambda: fn(hover_s=hover))
                    key = "first open of %s, %s" % (
                        what,
                        "after a 300 ms hover" if hover else "no hover",
                    )
                    got.setdefault(key, []).append(ms)
                    log("%s: %s ms (load %.1f)" % (key, ms, load))
                finally:
                    ctx.close()
    return {k: summary(v) for k, v in got.items()}


def part_shell(pv: Preview, br: Browser, runs: int) -> Dict[str, Any]:
    """SPEC §16's frontend memory line: the shell with 13 sessions and 9
    tiles, JS heap after load, ``runs`` fresh windows."""
    pv.add_sessions(13)
    time.sleep(20)
    out = []
    for r in range(runs):
        load = calm()
        ctx = br.context(tiles="9")
        try:
            page, _net = br.open(ctx)
            time.sleep(15)
            dismiss(page)
            h = heap(page)
            tiles = page.evaluate(
                "[...document.querySelectorAll('section.pane')]"
                ".filter((e) => window.__mfVisible(e)).length"
            )
            out.append({"load": load, "heap": h, "tiles": tiles})
            log(
                "shell #%d: heap %.1f MB, %d tiles, %d DOM nodes (load %.1f)"
                % (r + 1, h["heap_mb"], tiles, h["dom_nodes"], load)
            )
        finally:
            ctx.close()
    return {
        "runs": out,
        "heap_mb": summary([x["heap"]["heap_mb"] for x in out]),
        "dom_nodes": summary([x["heap"]["dom_nodes"] for x in out]),
        "tiles": summary([x["tiles"] for x in out]),
    }


def part_browser(
    pv: Preview, br: Browser, runs: int, gen: str, n_sessions: int, soak_s: float
) -> Dict[str, Any]:
    """``runs`` fresh windows: heap after load, then ``soak_s`` seconds of
    use (at least one full cycle), heap after; click times throughout."""
    rng = random.Random(122)
    runs_out = []
    times: Dict[str, List] = {a: [] for a in ACTIONS}
    extra: Dict[str, List] = {"session gone on the server (s)": []}
    for r in range(runs):
        try:
            one = _browser_run(pv, br, gen, n_sessions, soak_s, rng, times, extra, r)
            runs_out.append(one)
        except Exception as err:  # noqa: BLE001 — one bad run never loses the others
            log("browser run #%d failed: %s" % (r + 1, str(err).splitlines()[0][:200]))
    return _browser_summary(runs_out, times, extra)


def _browser_run(
    pv: Preview,
    br: Browser,
    gen: str,
    n_sessions: int,
    soak_s: float,
    rng: random.Random,
    times: Dict[str, List],
    extra: Dict[str, List],
    r: int,
) -> Dict[str, Any]:
    load = calm()
    pv.add_sessions(n_sessions)
    ctx = br.context()
    try:
        page, net = br.open(ctx)
        time.sleep(10)
        dismiss(page)
        lt_load = long_tasks(page)
        h0 = heap(page)
        c0 = pv.counters()
        p0 = pv.processes()
        ck = Clicks(page, pv, gen)
        t_start = time.time()
        mark = page.evaluate("performance.now()")
        cycles = 0
        loads = [load]
        while True:
            one_cycle(page, pv, ck, times, extra, rng, n_sessions)
            cycles += 1
            loads.append(load1())
            if time.time() - t_start >= soak_s:
                break
        ck.home()
        time.sleep(5)
        h1 = heap(page)
        lt_use = long_tasks(page, mark)
        cd = counter_delta(c0, pv.counters())
        p1 = pv.processes()
        one = {
            "load": load,
            "load_max": max(loads),
            "cycles": cycles,
            "seconds": round(time.time() - t_start, 1),
            "heap_after_load": h0,
            "heap_after_use": h1,
            "long_tasks_load": {
                "n": len(lt_load),
                "max_ms": max([d for _, d in lt_load] or [0]),
                "total_ms": round(sum(d for _, d in lt_load)),
            },
            "long_tasks_use": {
                "n": len(lt_use),
                "max_ms": max([d for _, d in lt_use] or [0]),
                "total_ms": round(sum(d for _, d in lt_use)),
            },
            "server_during_use": cd,
            "server_rss_mb_after_use": p1["server"]["rss_mb"],
            "server_cpu_pct_use": round(
                100
                * (p1["server"]["cpu_s"] - p0["server"]["cpu_s"])
                / (time.time() - t_start),
                2,
            ),
            "requests_during_use": len(net.since(t_start)),
        }
        log(
            "browser #%d: heap %.1f → %.1f MB, %d cycles, long tasks %d (load %.1f)"
            % (r + 1, h0["heap_mb"], h1["heap_mb"], cycles, len(lt_use), load)
        )
        return one
    finally:
        ctx.close()


def _browser_summary(
    runs_out: List[Dict[str, Any]], times: Dict[str, List], extra: Dict[str, List]
) -> Dict[str, Any]:
    return {
        "runs": runs_out,
        "heap_after_load_mb": summary(
            [x["heap_after_load"]["heap_mb"] for x in runs_out]
        ),
        "heap_after_use_mb": summary(
            [x["heap_after_use"]["heap_mb"] for x in runs_out]
        ),
        "long_tasks_load": summary([x["long_tasks_load"]["n"] for x in runs_out]),
        "long_tasks_use_per_min": summary(
            [60 * x["long_tasks_use"]["n"] / max(x["seconds"], 1) for x in runs_out]
        ),
        "longest_task_ms": summary(
            [
                max(x["long_tasks_load"]["max_ms"], x["long_tasks_use"]["max_ms"])
                for x in runs_out
            ]
        ),
        "clicks_ms": {a: summary(v) for a, v in times.items()},
        "extra": {k: summary(v) for k, v in extra.items()},
        "failed_clicks": {a: sum(1 for x in v if x is None) for a, v in times.items()},
    }


def part_polls(pv: Preview, br: Browser, runs: int, window: float) -> Dict[str, Any]:
    """Requests per minute from one idle visible window, one hidden window and
    the phone page, each in its own context, all three at once."""
    out: Dict[str, List[Dict[str, Any]]] = {"visible": [], "hidden": [], "phone": []}
    for r in range(runs):
        load = calm()
        pages = {}
        ctxs = []
        for mode in out:
            ctx = br.context(phone=mode == "phone", hidden=mode == "hidden")
            ctxs.append(ctx)
            page, net = br.open(ctx, "/m" if mode == "phone" else "/")
            pages[mode] = (page, net)
        time.sleep(15)  # boot fetches are not polling
        for _, (page, _n) in pages.items():
            dismiss(page)
        t0 = time.time()
        w0 = {m: (n.ws_sent, n.ws_recv) for m, (_p, n) in pages.items()}
        time.sleep(window)
        dt = time.time() - t0
        for mode, (page, net) in pages.items():
            reqs = net.since(t0)
            urls: Dict[str, int] = {}
            for q in reqs:
                from urllib.parse import urlparse

                u = urlparse(q["url"]).path
                urls[u] = urls.get(u, 0) + 1
            vis = page.evaluate("document.visibilityState")
            out[mode].append(
                {
                    "load": load,
                    "visibility": vis,
                    "per_min": round(len(reqs) * 60 / dt, 1),
                    "ws_sent_per_min": round((net.ws_sent - w0[mode][0]) * 60 / dt, 1),
                    "ws_recv_per_min": round((net.ws_recv - w0[mode][1]) * 60 / dt, 1),
                    "urls": dict(sorted(urls.items(), key=lambda kv: -kv[1])),
                }
            )
        log(
            "polls #%d: %s (load %.1f)"
            % (
                r + 1,
                ", ".join(
                    "%s %.0f/min" % (m, v[-1]["per_min"]) for m, v in out.items()
                ),
                load,
            )
        )
        for ctx in ctxs:
            ctx.close()
    return {
        mode: {
            "samples": v,
            "per_min": summary([s["per_min"] for s in v]),
            "ws_recv_per_min": summary([s["ws_recv_per_min"] for s in v]),
        }
        for mode, v in out.items()
    }


# --------------------------------------------------------------------------- #
def main(argv: Optional[List[str]] = None) -> int:
    global MAX_LOAD
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--checkout", default=str(HERE.parents[1]))
    ap.add_argument("--label", required=True, help="e.g. 1.0 or 0.24")
    ap.add_argument(
        "--gen", choices=sorted(SEL), help="UI generation (default from label)"
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--sessions", type=int, default=14)
    ap.add_argument("--many", type=int, default=40)
    ap.add_argument(
        "--soak", type=float, default=600.0, help="seconds of use per browser run"
    )
    ap.add_argument(
        "--window", type=float, default=60.0, help="seconds per rest/poll window"
    )
    ap.add_argument("--max-load", type=float, default=MAX_LOAD)
    ap.add_argument(
        "parts",
        nargs="*",
        default=["shell", "bytes", "server", "polls", "firstopen", "browser"],
        help="probe | shell | bytes | server | polls | firstopen | browser"
        " (default: all but probe)",
    )
    a = ap.parse_args(argv)
    MAX_LOAD = a.max_load
    gen = a.gen or ("1.0" if a.label.startswith("1") else "0.24")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    res_path = out / "results.json"
    res: Dict[str, Any] = json.loads(res_path.read_text()) if res_path.exists() else {}
    res.update(
        {
            "label": a.label,
            "gen": gen,
            "checkout": str(Path(a.checkout).resolve()),
            "runs": a.runs,
            "sessions": a.sessions,
            "many": a.many,
        }
    )

    def save():
        res_path.write_text(json.dumps(res, indent=1))

    pv = Preview(Path(a.checkout))
    pv.start(out / "run")
    br = None
    srv = res.setdefault("server", {})

    def part(
        name: str,
        fn: Callable[[], Any],
        key: Optional[str] = None,
        into: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Run one measure; a failure is written down, the rest still runs."""
        if name not in a.parts:
            return
        target = res if into is None else into
        try:
            target[key or name] = fn()
        except Exception as err:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            target[(key or name) + "_error"] = repr(err)
        save()

    try:
        part(
            "server",
            lambda: measure_rest(pv, "0 sessions", a.runs, a.window),
            "rest_0",
            srv,
        )
        if "shell" in a.parts:
            br = Browser(pv)
            part("shell", lambda: part_shell(pv, br, a.runs))
            br.close()
            br = None
        pv.add_sessions(a.sessions)
        time.sleep(20)
        br = Browser(pv)
        part("probe", lambda: part_probe(pv, br, out))
        part("bytes", lambda: part_bytes(pv, br, a.runs))
        part(
            "server",
            lambda: measure_rest(pv, "%d sessions" % a.sessions, a.runs, a.window),
            "rest_%d" % a.sessions,
            srv,
        )
        part("polls", lambda: part_polls(pv, br, a.runs, a.window))
        part("firstopen", lambda: part_firstopen(pv, br, a.runs, gen))
        part("browser", lambda: part_browser(pv, br, a.runs, gen, a.sessions, a.soak))
        if "server" in a.parts:
            br.close()
            br = None
            pv.add_sessions(a.many)
            time.sleep(30)
            part(
                "server",
                lambda: measure_rest(pv, "%d sessions" % a.many, a.runs, a.window),
                "rest_%d" % a.many,
                srv,
            )
            part(
                "server",
                lambda: per_session(
                    srv["rest_0"]["samples"],
                    srv["rest_%d" % a.many]["samples"],
                    len(pv.titles),
                ),
                "per_session",
                srv,
            )
    finally:
        if br is not None:
            br.close()
        pv.stop()
        save()
    log("results: %s" % res_path)
    return 0


def per_session(r0: List[dict], rn: List[dict], n: int) -> Dict[str, Any]:
    """What MindFlock itself adds per session: the server's and the tmux
    server's growth plus any helper process per session (not the agent)."""

    def mb(s, kinds):
        return sum(s["processes"].get(k, {}).get("rss_mb", 0) for k in kinds)

    kinds = ("server", "server-children", "tmux", "tmux-children", "other-in-scratch")
    base = statistics.median(mb(s, kinds) for s in r0)
    vals = [(mb(s, kinds) - base) / max(n, 1) for s in rn]
    server_only = [
        (s["server_rss_mb"] - statistics.median(x["server_rss_mb"] for x in r0))
        / max(n, 1)
        for s in rn
    ]
    fp0 = statistics.median(
        (x["processes"]["server"].get("footprint_mb") or 0)
        + (x["processes"].get("tmux", {}).get("footprint_mb") or 0)
        for x in r0
    )
    fp = [
        (
            (x["processes"]["server"].get("footprint_mb") or 0)
            + (x["processes"].get("tmux", {}).get("footprint_mb") or 0)
            - fp0
        )
        / max(n, 1)
        for x in rn
    ]
    helpers = rn[-1]["processes"]
    return {
        "sessions": n,
        "mindflock_mb_per_session": summary(vals),
        "server_mb_per_session": summary(server_only),
        "footprint_mb_per_session": summary(fp),
        "processes_at_many": {
            k: {"n": v["n"], "rss_mb": v["rss_mb"], "names": v["names"]}
            for k, v in helpers.items()
        },
    }


if __name__ == "__main__":
    sys.exit(main())
