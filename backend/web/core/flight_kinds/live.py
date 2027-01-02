"""The ``live`` stop: check merged work where it runs (wave 1.28).

The last stop of the built-in routes that merge ("Ticket to merge", "Bot
PR"). It starts nothing of its own: open work (``core.work_open``) already
follows every merge, waits for the deploy the project chose, and runs the
live check through the session's test plan. This stop only waits for that
work to be done and says where it stands:

* a project with nowhere set up (or "Nothing to deploy", "Not now"): the
  stop is skipped at once, so the route behaves exactly as before;
* done (checked live, the person said it works, or set it aside): done;
* the live check or the deploy failed: the stop fails with that sentence;
* otherwise it waits, with the work's own line as its note ("Waiting for the
  deploy", "Checking it live", "Does it work live? The check needs you").

It does not need its session: the session may close or sleep after its merge
and the check runs without it.
"""

from __future__ import annotations

from typing import Optional

from backend.web.core import flights as _flights
from backend.web.core.flight_kinds import Kind, register

KIND = "live"
NOWHERE_NOTE = "nowhere to check live in this project"


def _config(raw: dict, strict: bool, where: str) -> dict:
    return {}


def _item_for(flight: dict) -> Optional[dict]:
    """The open-work item of the flight's session: by its lineage id when the
    session is here, else the newest one with its title."""
    from backend.web.core import work_open as _wo

    title = str(flight.get("session") or "")
    lid = ""
    try:
        from backend.web import server as _srv

        inst = _srv.ENGINE.instances.get(title)
        lid = str(getattr(inst, "LineageId", "") or "") if inst is not None else ""
    except Exception:  # noqa: BLE001
        lid = ""
    items = [i for i in _wo.all_items() if not i.get("remote")]
    if lid:
        got = next((i for i in items if i["id"] == lid), None)
        if got is not None:
            return got
    same = [i for i in items if i.get("title") == title]
    return max(same, key=lambda i: _wo._f(i.get("seen_at"))) if same else None


def state_of(flight: dict) -> dict:
    """``{"id", "stage", "line", "kind"}`` for the flight's work, ``kind``
    being the project's production answer ("" when there is no work)."""
    from backend.web.core import work_open as _wo

    item = _item_for(flight)
    if item is None:
        return {"id": "", "stage": "", "line": "", "kind": ""}
    prod = _wo.production_with_usual(item.get("slug") or "", _wo.read())
    d = _wo.decide(item, prod)
    # Nowhere to check live yet: the route goes on, as for a project with
    # nothing to deploy (the work list keeps the question).
    stage = "done" if d.get("code") == "no_place" else d["stage"]
    return {
        "id": item["id"],
        "stage": stage,
        "line": d["line"],
        "kind": prod["kind"],
    }


async def _observe(flight, step, ss, sess, now):
    import asyncio

    return await asyncio.to_thread(state_of, flight)


def judge(flight, step, ss, obs, now) -> dict:
    got = obs.get(KIND) or {}
    stage = str(got.get("stage") or "")
    line = str(got.get("line") or "")
    if got.get("kind") and got["kind"] != "runs" and stage in ("done", ""):
        return {"action": "advance", "note": NOWHERE_NOTE}
    if stage == "done":
        return {
            "action": "done",
            "note": line or "done",
            "detail": {"receipt": (line or "done")[:80]},
        }
    if stage == "failed":
        return {"action": "fail", "reason": line or "the live check failed"}
    if not stage:
        return _flights._wait("waiting for the merge to be seen")
    return _flights._wait(line or "waiting for the live check")


async def _run(flight, step, action, now) -> dict:
    import asyncio

    got = await asyncio.to_thread(state_of, flight)
    if got.get("kind") != "runs" and got.get("stage") in ("done", ""):
        return {"action": "advance", "note": NOWHERE_NOTE}
    return dict(
        action,
        note=got.get("line") or "waiting for the live check",
        detail={"work": got.get("id") or ""},
    )


register(
    Kind(
        kind=KIND,
        spec={
            "label": "Check it live",
            "actor": "robot",
            "family": "ship",
            "summary": "Once merged and deployed, an agent looks at it where "
            "it runs (read only) and says whether it works. Skipped in a "
            "project with nowhere to check.",
            "default_title": "Check it live",
        },
        config=_config,
        judge=judge,
        run=_run,
        observe=_observe,
        needs_session=False,
    )
)
