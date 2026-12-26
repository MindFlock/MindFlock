"""A route exported from 0.24 imports into 1.0 and runs (T-167's acceptance).

``tests/fixtures/route-0.24.mindflock-route.json`` is a real export: it was
written by the v0.24.0 tag's own ``flight_share.export_file`` (two routes made
there: a manual "fix, test, loop, open a PR, check it" and a nightly schedule
on a clone URL). Routes › Saved's New route ▾ "Import…" (RouteFileIO.tsx) posts
the file as ``{"file": …}`` to ``POST /api/flights/plans/import``, the same
endpoint the Canvas catalog's Import uses, so the phone gate (``_import_safe``)
sits on its path. Temp stores and fakes only."""

from __future__ import annotations

import json
from pathlib import Path

from tests.unit.test_flights_resume_surface import api  # noqa: F401 — the fixture

from backend.web.core import flights as F

FILE = (
    Path(__file__).resolve().parents[1] / "fixtures" / "route-0.24.mindflock-route.json"
)


def _doc() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def test_the_fixture_is_a_0_24_export():
    doc = _doc()
    assert doc["mindflock_routes"] == 1 and doc["exported_by"] == "0.24.0"
    assert [r["name"] for r in doc["routes"]] == [
        "Fix, test and open a PR",
        "Nightly docs",
    ]


def test_a_0_24_route_file_imports_and_its_route_runs(api):  # noqa: F811
    r = api.post("/api/flights/plans/import", json={"file": _doc()})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["errors"] == []
    fix, nightly = out["plans"]
    # New saved routes of your own, with the stops 0.24 gave them.
    assert fix["name"] == "Fix, test and open a PR" and not fix.get("builtin")
    assert [s["kind"] for s in fix["steps"]] == ["agent", "test", "loop", "ship", "you"]
    assert fix["steps"][2]["config"]["back_to"] == "work"
    # A schedule never starts by itself on the way in.
    assert nightly["trigger"]["kind"] == "schedule" and nightly["trigger"]["paused"]
    assert any("paused" in n for n in nightly["notes"])
    assert {p["id"] for p in F.list_plans()} >= {fix["id"], nightly["id"]}

    # It runs: the pre-check passes and the start flies it on a session.
    check = api.post(
        "/api/flights/check", json={"plan_id": fix["id"], "title": "sess"}
    ).json()
    assert check["ok"] is True, check["problems"]
    r = api.post("/api/flights/start", json={"plan_id": fix["id"], "title": "sess"})
    assert r.status_code == 202, r.text
    flight = r.json()["flight"]
    assert (
        flight["plan_name"] == "Fix, test and open a PR" and flight["session"] == "sess"
    )
    assert [s["kind"] for s in flight["steps"]] == [
        "agent",
        "test",
        "loop",
        "ship",
        "you",
    ]


def test_importing_the_same_file_twice_keeps_both(api):  # noqa: F811
    first = api.post("/api/flights/plans/import", json={"file": _doc()}).json()["plans"]
    again = api.post("/api/flights/plans/import", json={"file": _doc()}).json()["plans"]
    assert again[0]["name"] != first[0]["name"]  # "(imported)": never overwrites
    assert again[0]["id"] != first[0]["id"]
