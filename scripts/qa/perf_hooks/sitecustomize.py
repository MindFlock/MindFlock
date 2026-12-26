"""Counters the performance check (scripts/qa/perf.py) loads into a scratch
preview server through PYTHONPATH. Nothing here changes what the server does;
it only counts, and only when ``MFPERF_OUT`` names a file:

* every file the server opens (the ``open`` audit event), by path;
* every program it starts (``subprocess.Popen`` / ``os.posix_spawn``), by name;
* event-loop stalls: a thread asks each running asyncio loop to run a no-op
  every 100 ms and records how late it ran.

A snapshot is written to ``MFPERF_OUT`` every 2 s (atomic replace). Only the
server process counts (``python -m backend.web.run``): every other Python
program the sandbox starts (the stub agents, hooks) inherits PYTHONPATH too.
"""

import os
import sys

_OUT = os.environ.get("MFPERF_OUT")
_SERVER = "backend.web.run" in " ".join(getattr(sys, "orig_argv", None) or sys.argv)

if _OUT and _SERVER:
    import asyncio
    import collections
    import json
    import threading
    import time

    _opens = collections.Counter()
    _spawns = collections.Counter()
    _callers = collections.Counter()  # "program <- module:function" for spawns
    _lags = []  # (monotonic, seconds late) for lags >= 20 ms
    _ticks = [0]
    _lock = threading.Lock()
    _loops = []

    def _caller():
        """The three innermost MindFlock functions on the stack, innermost
        first (not subprocess's own frames): enough to tell which loop or
        request a git or tmux call comes from."""
        f = sys._getframe(2)
        out = []
        while f is not None and len(out) < 3:
            fn = f.f_code.co_filename
            if "/backend/" in fn:
                out.append(fn.rsplit("/backend/", 1)[1] + ":" + f.f_code.co_name)
            f = f.f_back
        return " <- ".join(out) or "?"

    def _audit(event, args):
        try:
            if event == "open":
                path = args[0]
                if isinstance(path, int):
                    return
                p = os.fsdecode(path) if isinstance(path, (bytes, str)) else str(path)
                if (
                    p.startswith(_OUT)
                    or p.endswith(".py")
                    or p.endswith(".pyc")
                    or "/site-packages/" in p
                ):
                    return
                _opens[p] += 1
            elif event in ("subprocess.Popen", "os.posix_spawn"):
                exe = args[0]
                name = os.path.basename(os.fsdecode(exe)) if exe else "?"
                _spawns[name] += 1
                if event == "subprocess.Popen":
                    _callers[name + " <- " + _caller()] += 1
        except Exception:  # noqa: BLE001 — never disturb the server
            pass

    sys.addaudithook(_audit)

    def _watch(cls):
        """Note every loop of ``cls`` that runs (uvicorn's is uvloop's)."""
        for name in ("run_forever", "run_until_complete"):
            orig = getattr(cls, name, None)
            if orig is None:
                continue

            def wrapped(self, *a, _orig=orig, **kw):
                if self not in _loops:
                    _loops.append(self)
                return _orig(self, *a, **kw)

            try:
                setattr(cls, name, wrapped)
            except (TypeError, AttributeError):
                pass

    _watch(asyncio.BaseEventLoop)
    try:
        import uvloop

        _watch(uvloop.Loop)
    except Exception:  # noqa: BLE001 — no uvloop: asyncio's own loop
        pass

    def _probe():
        while True:
            time.sleep(0.1)
            for loop in list(_loops):
                if loop.is_closed() or not loop.is_running():
                    continue
                done = threading.Event()
                t0 = time.monotonic()

                def _hit(done=done):
                    done.set()

                try:
                    loop.call_soon_threadsafe(_hit)
                except RuntimeError:
                    continue
                done.wait(10.0)
                late = time.monotonic() - t0
                with _lock:
                    _ticks[0] += 1
                    if late >= 0.02:
                        _lags.append((round(time.monotonic(), 3), round(late, 4)))
                        del _lags[:-5000]

    def _copy(counter):
        for _ in range(20):
            try:
                return dict(counter)
            except RuntimeError:  # it grew while we copied: try again
                continue
        return {}

    def _dump():
        while True:
            time.sleep(2.0)
            try:
                with _lock:
                    lags = list(_lags)
                    probes = _ticks[0]
                snap = {
                    "t": time.monotonic(),
                    "opens": _copy(_opens),
                    "spawns": _copy(_spawns),
                    "callers": _copy(_callers),
                    "lags": lags,
                    "probes": probes,
                }
                tmp = _OUT + ".tmp"
                with open(tmp, "w") as fh:
                    json.dump(snap, fh)
                os.replace(tmp, _OUT)
            except Exception:  # noqa: BLE001 — keep counting, never die
                pass

    threading.Thread(target=_probe, name="mfperf-lag", daemon=True).start()
    threading.Thread(target=_dump, name="mfperf-dump", daemon=True).start()
