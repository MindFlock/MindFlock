"""The ``waits`` preview scenario (scripts/preview_scenarios/waits.py): it
registers, and its nine to-dos read back through the store as the brief's
mix — 2 waiting on a PR, 1 waiting for live, 1 met and awaiting approval,
1 checked and closed with evidence, 4 the person's own. Booting it is
``scripts/preview.py up --scenario waits`` (a real sandbox: not run here)."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

from backend.web.addons.todo import store
from backend.web.addons.todo.suggest import suggest

ROOT = Path(__file__).resolve().parents[2]


def _modules():
    for p in (str(ROOT / "scripts"), str(ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    scenarios = importlib.import_module("mfpreview.scenarios")
    waits = importlib.import_module("preview_scenarios.waits")
    return scenarios, waits


def test_waits_registers_and_holds_the_mix():
    scenarios, waits = _modules()
    base_seed = scenarios.seed
    try:
        waits.register(scenarios)
        sc = scenarios.get("waits")
        assert sc["waits"] is True and sc["sessions"] == []
    finally:
        scenarios.seed = base_seed
        scenarios.SCENARIOS.pop("waits", None)
    items = [store.norm_item(r, i) for i, r in enumerate(waits._items(1.8e9))]
    assert len(items) == 9
    on = lambda i: (i.get("wait") or {}).get("on")  # noqa: E731
    state = lambda i: (i.get("wait") or {}).get("state")  # noqa: E731
    waiting_pr = [i for i in items if state(i) == "waiting" and on(i) == "pr_merged"]
    waiting_live = [i for i in items if state(i) == "waiting" and on(i) == "live"]
    asking = [
        i
        for i in items
        if state(i) == "met" and i.get("approval") and not i.get("done")
    ]
    closed = [i for i in items if i["done"] and i["check"]["state"] == "done"]
    person = [i for i in items if "wait" not in i]
    assert (len(waiting_pr), len(waiting_live), len(asking)) == (2, 1, 1)
    assert len(closed) == 1 and closed[0]["thread"][-1]["role"] == "agent"
    assert len(person) == 4 and not any(suggest(i) for i in person)
    c = store.counts(items)
    assert c["waiting"] == 3 and c["needs_you"] == 3  # asking + two asks
