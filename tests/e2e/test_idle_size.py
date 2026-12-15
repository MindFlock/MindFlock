"""MindFlock's own idle size: the web server must not quietly start to clog
memory (core.self_watch watches it in production; this guards it in
development).

Boots the journey harness's sealed server (scratch home, own tmux, stub
agent), lets it settle, and reads its resident memory twice: from ``/proc``
directly and from its own ``GET /api/self/memory``, which must list it as the
``server`` component with the same pid. Fails when the idle size exceeds the
recorded number by a wide margin — generous on purpose, so a slow machine or
a library update does not make it flaky; a real leak or a model loaded at
boot is several times over.

Recorded 2026-12-15 on the owner's WSL2 box: 122 MB 90 s after boot (a
sealed preview with 13 sample sessions), ~110 MB with none.
"""

from __future__ import annotations

import os
import time

import pytest

#: What the server held idle when this guard was written (MB of RSS).
IDLE_RSS_RECORDED_MB = 125
#: Fail above this many times the recorded number.
MARGIN = 3.0
#: How long the server is left alone before reading.
SETTLE_S = 20


def _rss_mb(pid: int) -> float:
    with open("/proc/%d/status" % pid, encoding="ascii") as fh:
        for line in fh:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024.0
    raise AssertionError("no VmRSS for %d" % pid)


@pytest.mark.skipif(not os.path.isdir("/proc"), reason="reads /proc")
def test_the_idle_server_stays_near_its_recorded_size(mf_server):
    time.sleep(SETTLE_S)
    pid = mf_server.proc.pid
    rss = _rss_mb(pid)
    ceiling = IDLE_RSS_RECORDED_MB * MARGIN
    print(
        "idle server: %.0f MB (recorded %d, ceiling %.0f)"
        % (rss, IDLE_RSS_RECORDED_MB, ceiling)
    )
    assert rss < ceiling, (
        "the idle server holds %.0f MB, more than %.0fx the %d MB recorded "
        "(tests/e2e/test_idle_size.py): something now clogs memory at boot"
        % (rss, MARGIN, IDLE_RSS_RECORDED_MB)
    )
    # Its own watch sees itself, by the same pid.
    body = mf_server.api("/api/self/memory")
    server = [c for c in body["components"] if c["kind"] == "server"]
    assert server and server[0]["pid"] == pid
    assert server[0]["state"] == "ok"
    assert abs(server[0]["rss_mb"] - rss) < max(64, rss * 0.5)
