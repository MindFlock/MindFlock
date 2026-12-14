"""The ``fleet`` preview scenario (scripts/preview_scenarios/fleet.py): it
registers next to the built-in scenarios, and the second device's rows nest
its workers and carry ``purpose``. Booting it is ``scripts/preview.py up
--scenario fleet`` (a real sandbox: not run here)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _modules():
    for p in (str(ROOT / "scripts"), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    scenarios = importlib.import_module("mfpreview.scenarios")
    fleet = importlib.import_module("preview_scenarios.fleet")
    return scenarios, fleet


def test_fleet_registers_with_a_lead_of_three_workers_one_asking():
    scenarios, fleet = _modules()
    base_seed = scenarios.seed
    try:
        fleet.register(scenarios)
        sc = scenarios.get("fleet")
        assert sc["fleet"] is True
        assert set(scenarios.SCENARIOS["sky"]["sessions"]) <= set(sc["sessions"])
        workers = [
            t
            for t in sc["sessions"]
            if scenarios.SESSIONS[t].get("parent") == "orchestrator"
        ]
        assert sorted(workers) == ["worker-api", "worker-charts", "worker-ui"]
        asking = [
            t for t in workers if scenarios.SESSIONS[t]["role"]["screen"] == "ask"
        ]
        assert asking == ["worker-charts"]
        # sky itself is unchanged.
        assert "worker-charts" not in scenarios.SCENARIOS["sky"]["sessions"]
    finally:
        scenarios.seed = base_seed
        scenarios.SCENARIOS.pop("fleet", None)


def test_the_second_devices_rows_nest_and_say_what_they_are_for():
    _, fleet = _modules()
    templates = [
        {
            "title": t,
            "status": "running",
            "parent": "",
            "asking": None,
            "path": "/x/" + t,
        }
        for t in ("orchestrator", "worker-ui", "worker-api")
    ] + [
        {
            "title": "billing-export",
            "status": "running",
            "parent": "",
            "asking": {"kind": "dialog", "text": "Bash command — uv add redis"},
            "path": "/x/billing-export",
        }
    ]
    rows = fleet._remote_rows(templates)
    by = {r["title"]: r for r in rows}
    assert set(by) == {t[0] for t in fleet.REMOTE}
    assert by["push-certs"]["parent"] == "ios-push"
    assert by["push-settings"]["parent"] == "ios-push"
    assert by["ios-push"]["parent"] == ""
    assert all(r["purpose"] and r["purpose_source"] == "model" for r in rows)
    assert "Gradle" in by["android-release"]["asking"]["text"]
    # The templates are copied, never changed.
    assert templates[3]["asking"]["text"] == "Bash command — uv add redis"
    assert by["ios-push"]["path"].startswith("/Users/ethan/")
