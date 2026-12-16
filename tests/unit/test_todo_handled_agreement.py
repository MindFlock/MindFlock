"""Your list and the server agree on what is handled for the person.

The server's ``store.handled(item, now)`` decides what the badge leaves out
of needs-you; the To-do window's ``waits.js`` ``handledKind`` (and the phone's
copy) draws "Handled for you" from the same item. This file pins the
server's answers for every combination of wait state, check state, approval
and flag — and a ``starting`` check fresh, stale (older than
``store.STARTING_TTL_S`` by ``check.at``) and with no ``at`` — to
``frontend/src/__tests__/fixtures/todoHandledCases.json``, which
``todoWaits.test.ts`` holds the JavaScript to. When the server's rule
changes this test fails; regenerate the table with

    uv run python tests/unit/test_todo_handled_agreement.py

and the vitest then says whether the UI follows.
"""

from __future__ import annotations

import itertools
import json
from pathlib import Path

from backend.web.addons.todo import store

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "frontend/src/__tests__/fixtures/todoHandledCases.json"
)

AT = 1_000_000.0  # check.at and the wait's since


def cases() -> list[dict]:
    rows = []
    product = itertools.product(
        ["none", "waiting", "met", "cancelled"],
        ["none", "starting", "working", "done", "needs_you", "stopped"],
        ["none", "pending", "approved", "declined"],
        [False, True],
    )
    for ws, cs, ap, flagged in product:
        if ws == "none" and flagged:
            continue
        # A starting claim fresh (a minute old), stale (past the TTL) and
        # with no `at` at all; every other check once.
        ages = ["fresh", "stale", "no_at"] if cs == "starting" else ["fresh"]
        for age in ages:
            item: dict = {"id": "x", "text": "t", "done": False}
            if ws != "none":
                item["wait"] = {
                    "on": "pr_merged",
                    "state": ws,
                    "since": AT,
                    "pr_url": "https://github.com/a/b/pull/1",
                }
                if flagged:
                    item["wait"].update(
                        flagged_at=AT + 5, error="closed without merging"
                    )
            if cs != "none":
                check = {"session": "" if cs == "starting" else "s", "state": cs}
                if cs == "starting":
                    check["claim"] = "c1"
                if age != "no_at":
                    check["at"] = AT
                item["check"] = check
            if ap != "none":
                item["approval"] = {"what": "deploy"}
                if ap == "approved":
                    item["approval"]["approved_at"] = AT + 2
                if ap == "declined":
                    item["approval"]["declined_at"] = AT + 2
            now = AT + (store.STARTING_TTL_S + 100 if age == "stale" else 60)
            rows.append(
                {
                    "case": [ws, cs, ap, flagged, age],
                    "now": now,
                    "item": item,
                    "handled": store.handled(item, now),
                }
            )
    return rows


def test_the_ui_table_is_the_servers():
    rows = cases()
    assert len(rows) == 168 + 2 * 28  # 168 combinations, starting twice more
    on_disk = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert (
        on_disk == rows
    ), "store.handled changed: regenerate the table (see the docstring)"


def test_a_stale_starting_claim_is_never_handled():
    for row in cases():
        if row["case"][1] == "starting" and row["case"][4] != "fresh":
            assert row["handled"] is False, row["case"]


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(cases(), indent=1) + "\n", encoding="utf-8")
    print("wrote", FIXTURE)
