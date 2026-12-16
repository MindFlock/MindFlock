"""The ``waits`` preview scenario (scripts/preview_scenarios/waits.py): it
registers, and its fourteen to-dos read back through the store as the
brief's mix — 2 waiting on a PR, 1 waiting for live, 1 met and awaiting
approval, 1 checked and closed with evidence, 4 the person's own — plus the
states the To-do window draws apart: a PR closed unmerged, a check that
couldn't start, a check running, one item the server suggests a wait for, and
a closed PR whose action still waits for the person's approval. Booting it is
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
    assert len(items) == 14
    on = lambda i: (i.get("wait") or {}).get("on")  # noqa: E731
    state = lambda i: (i.get("wait") or {}).get("state")  # noqa: E731
    waiting_pr = [
        i
        for i in items
        if state(i) == "waiting" and on(i) == "pr_merged" and not i["wait"].get("error")
    ]
    waiting_live = [i for i in items if state(i) == "waiting" and on(i) == "live"]
    asking = [
        i
        for i in items
        if state(i) == "met" and i.get("approval") and not i.get("done")
    ]
    closed = [i for i in items if i["done"] and i["check"]["state"] == "done"]
    person = [i for i in items if "wait" not in i and not i.get("pr_url")]
    assert (len(waiting_pr), len(waiting_live), len(asking)) == (2, 1, 1)
    assert len(closed) == 1 and closed[0]["thread"][-1]["role"] == "agent"
    assert len(person) == 4 and not any(suggest(i) for i in person)
    by_id = {i["id"]: i for i in items}
    assert by_id["wait10"]["wait"]["error"] == "closed without merging"
    assert by_id["wait10"]["wait"]["flagged_at"]
    assert by_id["wait11"]["check"] == {
        "session": "",
        "state": "stopped",
        "at": by_id["wait11"]["check"]["at"],
        "reported_at": by_id["wait11"]["check"]["reported_at"],
        "error": "no folder to start a session in",
    }
    assert (
        store.handled(by_id["wait12"])
        and by_id["wait12"]["check"]["state"] == "working"
    )
    hint = suggest(by_id["wait13"])
    assert hint and hint["on"] == "pr_merged" and hint["pr_url"].endswith("/433")
    assert not hint["approval"]
    c = store.counts(items)
    # waiting: every item MindFlock handles (two PR waits, the live one and
    # the running check); needs_you: asking + two asks + the closed PR + the
    # check that couldn't start
    # (+ wait14: a flagged wait with an unanswered approval is the person's)
    assert c["waiting"] == 4 and c["needs_you"] == 6
    w14 = by_id["wait14"]
    assert w14["wait"]["flagged_at"] and not store.handled(w14)
    assert w14["approval"]["what"] and not w14["approval"].get("approved_at")
