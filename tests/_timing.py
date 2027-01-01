"""Time in tests, without races (docs/development.md "Tests and time").

A test that fails because the machine was busy teaches people to rerun; a
bound widened until it cannot fail guards nothing. These helpers keep the
guard and take the runner out of it:

* :func:`wait_until` — wait for a condition, with a generous cap, instead
  of sleeping a fixed time and hoping it was long enough. A pass returns as
  soon as the condition holds; the cap only bounds a failure.
* :func:`returns_within` — "this call does not wait on X": hold X for far
  longer than the cap, run the call on a thread, and see that it came back.
  A call that waits stays stuck until X lets go, long after the cap.
* :func:`cheapest` — a cost budget: the least time over a few runs, on this
  process's CPU clock. A pause from elsewhere (another process on the core,
  a GC) lands on one run; code that is really slow is slow every run.
* :func:`calibration_ms` — how fast this machine is at the typing path's
  kind of work, measured in the test that sets a CPU bar: the bar is a share
  of it, so a runner slower at everything is not read as slow code.
* :func:`fleet_work_ms` — the same idea for work over a whole fleet's
  records (the router's preview at scale): lookups in a few hundred word
  tables through small Python functions, run as long as one preview, so it
  is slowed as the preview is, by a slower CPU, a smaller cache or a
  neighbour on the core, where a short loop held in the fastest cache is
  not.
"""

from __future__ import annotations

import difflib
import re
import statistics
import threading
import time
from typing import Any, Callable


def wait_until(cond: Callable[[], Any], cap: float = 20.0, step: float = 0.02) -> Any:
    """Poll ``cond`` until it is truthy or ``cap`` seconds pass; its last value."""
    deadline = time.monotonic() + cap
    while True:
        got = cond()
        if got or time.monotonic() > deadline:
            return got
        time.sleep(step)


def returns_within(fn: Callable[[], Any], cap: float = 10.0) -> bool:
    """Whether ``fn()`` returned (or raised) within ``cap`` seconds, run on a
    daemon thread so a call that waits cannot hang the test."""
    done = threading.Event()

    def _run() -> None:
        try:
            fn()
        finally:
            done.set()

    threading.Thread(target=_run, daemon=True).start()
    return done.wait(cap)


def cheapest(
    fn: Callable[[], Any],
    tries: int = 3,
    clock: Callable[[], float] = time.process_time,
) -> float:
    """The least seconds ``fn()`` took over ``tries`` runs, by ``clock``.

    ``time.process_time`` (the default) is this process's CPU time: it does
    not count time the process sat waiting for a core, and it does count the
    threads ``fn`` hands work to (a TestClient request runs the app on
    another thread). It does NOT count sleeping or waiting on I/O, so "does
    not wait on X" belongs to :func:`returns_within`, not here. Pass
    ``time.perf_counter`` for a wall-clock reading when the wait is the
    point."""
    best = float("inf")
    for _ in range(max(1, tries)):
        t0 = clock()
        fn()
        best = min(best, clock() - t0)
    return best


#: Words for the calibration loop: names of sessions, as typed lines hold.
_CALIB_WORDS = (
    "worker api schema billing export flaky nightly deps search index "
    "invoice parser login fix release notes theme toggle dark mode"
).split()


def calibration_ms(runs: int = 5) -> float:
    """CPU ms (the clock of :func:`cheapest`) of a fixed loop of the work the
    typing path does, regexes over a line and words compared with difflib:
    the median of ``runs``. Pure CPU, no disk. About 31 ms on the machine
    the router's bars were set on (test_router_seamless, test_router_scale);
    a test measures it before and after its timed work and takes the slower,
    as a machine busy during the run is slower at both."""
    out = []
    for _ in range(runs):
        c0, n = time.process_time(), 0
        for i in range(60):
            line = " ".join(
                _CALIB_WORDS[(i + k) % len(_CALIB_WORDS)] for k in range(12)
            )
            for w in _CALIB_WORDS:
                n += len(re.findall(r"(?<![\w-])%s(?![\w-])" % re.escape(w), line))
                for v in _CALIB_WORDS[:8]:
                    n += difflib.SequenceMatcher(None, w, v).ratio() >= 0.8
            n += len(sorted(set(line.split())))
        out.append((time.process_time() - c0) * 1000)
    assert n > 0
    return statistics.median(out)


#: :func:`fleet_work_ms`'s invented fleet, made on its first call.
_FLEET: dict = {}


def _fleet_data() -> dict:
    if not _FLEET:
        import random

        rnd = random.Random(7)
        syl = "ka lo mi ne su ta vo ri pe da zu fa go hi ju be ci".split()
        vocab = sorted(
            {
                "".join(rnd.choice(syl) for _ in range(rnd.randint(2, 4)))
                for _ in range(30000)
            }
        )
        _FLEET["records"] = [
            {w: rnd.randint(1, 9) for w in rnd.sample(vocab, 220)} for _ in range(235)
        ]
        _FLEET["topics"] = [
            {
                "name": "".join(rnd.choice(syl) for _ in range(3)),
                "words": rnd.sample(vocab, 12),
            }
            for _ in range(235)
        ]
        _FLEET["lines"] = [
            " ".join(rnd.choice(vocab) for _ in range(rnd.randint(8, 60)))
            for _ in range(64)
        ]
    return _FLEET


_FLEET_WORD = re.compile(r"[a-z]{3,}")


def _fleet_score(rec: dict, toks: list, topic: dict) -> float:
    got = [rec.get(w, 0) for w in toks]
    hit = sum(1 for g in got if g)
    near = min((abs(len(w) - len(topic["name"])) for w in toks), default=0)
    return hit * 2 + sum(got) / (1 + near) + sum(1 for t in topic["words"] if t in rec)


def fleet_work_ms(lines: int = 12) -> float:
    """CPU ms of this thread (``time.thread_time``: no other thread of the
    process counts) of ``lines`` typed lines
    scored against an invented fleet of 235 records of 220 words each: a
    line's words looked up in every record through a small function, the
    hits sorted. About 9 ms on the machine the router's scale bars were set
    on, about as long as one of its previews: a run that long is preempted,
    and finds its cache cold, as often as a preview does (a 1 ms run almost
    never is). One run, not a median: time it beside the work it measures,
    and pair the two."""
    data = _fleet_data()
    recs, topics = data["records"], data["topics"]
    c0, n = time.thread_time(), 0.0
    for i in range(lines):
        line = data["lines"][i % len(data["lines"])]
        toks = _FLEET_WORD.findall(line.lower())
        best = []
        for rec, topic in zip(recs, topics):
            s = _fleet_score(rec, toks, topic)
            if s:
                best.append((s, topic["name"]))
        best.sort(reverse=True)
        n += len(best) + line.count(toks[0])
    took = (time.thread_time() - c0) * 1000
    assert n > 0
    return took
