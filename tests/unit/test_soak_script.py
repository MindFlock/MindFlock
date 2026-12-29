"""scripts/soak.py's trend maths and judge: it must say "GROWS" for a
growing series, not only "levels off" for a flat one."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def soak():
    spec = importlib.util.spec_from_file_location(
        "soak_script", ROOT / "scripts" / "soak.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["soak_script"] = mod
    spec.loader.exec_module(mod)
    return mod


WARMUP = 20 * 60
EVERY = 30


def series(fn, minutes=120, seed=7):
    rnd = random.Random(seed)
    return [(t, fn(t, rnd)) for t in range(0, minutes * 60 + 1, EVERY)]


def test_slopes_of_a_line(soak):
    pts = [(t, 3.0 + 2.0 * t) for t in range(0, 100, 10)]
    assert soak.ols_slope(pts) == pytest.approx(2.0)
    assert soak.theil_sen_slope(pts) == pytest.approx(2.0)


def test_theil_sen_shrugs_off_a_spike(soak):
    pts = [(t, 100.0) for t in range(0, 600, 30)]
    pts[-1] = (pts[-1][0], 400.0)  # one GC-time spike at the very end
    assert soak.theil_sen_slope(pts) == pytest.approx(0.0)
    assert soak.ols_slope(pts) > 0.1  # least squares is dragged up by it


def test_flat_noisy_memory_levels_off(soak):
    pts = series(lambda t, r: 180.0 + r.gauss(0, 2.0))
    row = soak.judge_series("server.rss_mb", pts, WARMUP)
    assert row["verdict"] == "levels off"
    assert abs(row["trend_per_h"]) < row["bound_per_h"]
    assert row["points"] >= 100


def test_growing_memory_fails(soak):
    # 20 MB/h: well past the 6 MB/h bound — the judge must not call it flat.
    pts = series(lambda t, r: 180.0 + 20.0 * t / 3600 + r.gauss(0, 2.0))
    row = soak.judge_series("server.rss_mb", pts, WARMUP)
    assert row["verdict"] == "GROWS"
    assert row["trend_per_h"] == pytest.approx(20.0, rel=0.15)


def test_slow_leak_just_over_the_bound_fails(soak):
    # 10 MB/h on a 180 MB process: bound max(6, 1.8) = 6 → GROWS.
    pts = series(lambda t, r: 180.0 + 10.0 * t / 3600 + r.gauss(0, 1.0))
    assert soak.judge_series("server.pss_mb", pts, WARMUP)["verdict"] == "GROWS"


def test_rise_during_warmup_then_flat_levels_off(soak):
    # Caches fill in the first 15 minutes, then nothing moves.
    pts = series(lambda t, r: 120.0 + 60.0 * min(t, 900) / 900 + r.gauss(0, 1.5))
    row = soak.judge_series("server.rss_mb", pts, WARMUP)
    assert row["verdict"] == "levels off"
    assert row["start"] < 125 < row["after_warmup"]


def test_sawtooth_levels_off(soak):
    # A buffer that fills and is trimmed every 10 minutes.
    pts = series(lambda t, r: 50.0 + (t % 600) / 60.0)
    assert soak.judge_series("home.logs_mb", pts, WARMUP)["verdict"] == "levels off"


def test_leaking_handle_count_fails(soak):
    # One socket every 20 minutes = 3/h: past the 1.5/h count bound.
    pts = series(lambda t, r: 30 + t // 1200 + (1 if r.random() < 0.2 else 0))
    row = soak.judge_series("fd.socket", pts, WARMUP)
    assert row["verdict"] == "GROWS"


def test_steady_count_with_churn_levels_off(soak):
    pts = series(lambda t, r: 70 + r.choice((-2, -1, 0, 0, 1, 2)))
    assert soak.judge_series("tasks.total", pts, WARMUP)["verdict"] == "levels off"


def test_latency_creep_fails(soak):
    pts = series(lambda t, r: 20.0 + 40.0 * t / 3600 + r.gauss(0, 3))
    assert soak.judge_series("lat.all.p95_ms", pts, WARMUP)["verdict"] == "GROWS"


def test_falling_series_is_falls(soak):
    pts = series(lambda t, r: 300.0 - 30.0 * t / 3600)
    assert soak.judge_series("server.rss_mb", pts, WARMUP)["verdict"] == "falls"


def test_short_run_is_too_short(soak):
    pts = series(lambda t, r: 100.0 + t, minutes=2)
    assert soak.judge_series("server.rss_mb", pts, 15)["verdict"] == "too short"
    assert soak.judge_series("server.rss_mb", [], WARMUP)["verdict"] == "too short"
    # Nothing after the warm-up at all.
    assert soak.judge_series("server.rss_mb", pts, WARMUP)["verdict"] == "too short"


def test_only_the_last_hour_is_judged(soak):
    # Grew for the first 60 min after the warm-up, then flat for an hour.
    def f(t, r):
        return 100.0 + 30.0 * min(max(t - WARMUP, 0), 3600) / 3600

    pts = series(f, minutes=WARMUP // 60 + 120)
    assert soak.judge_series("server.rss_mb", pts, WARMUP)["verdict"] == "levels off"
    # The same data judged over two hours does see the growth.
    assert (
        soak.judge_series("server.rss_mb", pts, WARMUP, window_s=7200)["verdict"]
        == "GROWS"
    )


def test_bounds_pick_by_unit(soak):
    assert soak.bound_for("server.rss_mb")[0] == 6.0
    assert soak.bound_for("lat.all.p95_ms")[0] == 15.0
    assert soak.bound_for("cpu.server_pct")[0] == 1.0
    assert soak.bound_for("gc.objects")[0] == 2000.0
    assert soak.bound_for("fd.pipe")[0] == 1.5
    for _pat, _a, _r, why in soak.BOUNDS:
        assert why  # every bound says why it is that size


def test_judge_all_puts_growth_first_and_fills_missing_counts(soak):
    samples = []
    for i, t in enumerate(range(0, 7200 + 1, EVERY)):
        vals = {"server.rss_mb": 150.0 + 30.0 * t / 3600, "fd.pipe": 4}
        if i % 2 == 0:
            vals["tasks.loop"] = 1  # absent half the time → read as 0
        samples.append({"t": t, "values": vals})
    rows = soak.judge_all(samples, WARMUP)
    assert rows[0]["series"] == "server.rss_mb" and rows[0]["verdict"] == "GROWS"
    loop = next(r for r in rows if r["series"] == "tasks.loop")
    assert loop["points"] > 100  # zeros were filled in, not dropped
    table = soak.format_table(rows)
    assert "| server.rss_mb |" in table and "GROWS" in table


def test_load_series_are_shown_not_judged(soak):
    pts = series(lambda t, r: 40 + t // 600)
    assert soak.judge_series("sessions.rows", pts, WARMUP)["verdict"] == "load"
    assert soak.judge_series("fd.total", pts, WARMUP)["verdict"] == "GROWS"


def test_a_traced_run_leaves_timing_unjudged_but_still_catches_memory(soak):
    """Under tracemalloc the server runs near one core, so latency climbs with
    the backlog; those rows read "traced". Memory growth still fails."""
    samples = [
        {
            "t": t,
            "values": {
                "lat.all.p95_ms": 50.0 + 400.0 * t / 3600,
                "server.rss_mb": 150.0 + 30.0 * t / 3600,
            },
        }
        for t in range(0, 7200 + 1, EVERY)
    ]
    plain = {r["series"]: r["verdict"] for r in soak.judge_all(samples, WARMUP)}
    traced = {
        r["series"]: r["verdict"] for r in soak.judge_all(samples, WARMUP, traced=True)
    }
    assert plain["lat.all.p95_ms"] == "GROWS"
    assert traced["lat.all.p95_ms"] == "traced"
    assert traced["server.rss_mb"] == "GROWS"


def test_quantile_and_names(soak):
    assert soak.pct([], 0.95) == 0.0
    assert soak.pct(list(range(1, 101)), 0.95) == 95
    assert soak.pct([5.0], 0.5) == 5.0
    assert soak.norm_name("ThreadPoolExecutor-0_12") == "ThreadPoolExecutor-#_#"
    assert not math.isnan(soak.ols_slope([(0, 1.0)]))


def test_the_stub_patch_still_applies(soak):
    """mfpreview's stub changing shape must fail here, not in a 2-hour run."""
    sys.path.insert(0, str(ROOT / "scripts"))
    src = soak.soak_stub("/usr/bin/python3", "/r.json", "/m", "/t", "/g")
    compile(src, "stub", "exec")
    assert "SAY_EVERY = 2.0" in src and "last_sig" in src
