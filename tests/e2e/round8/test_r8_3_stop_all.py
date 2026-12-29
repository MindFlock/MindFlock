"""Running by itself's Stop and Stop all (P19g, SPEC §7.2), last: they stop
the fleet's routes, schedules and agents, so nothing may run after them."""

from __future__ import annotations

import re

import pytest

from tests.e2e.round8._fleet import wait_for

expect = pytest.importorskip("playwright.sync_api").expect


def test_g_stop_takes_one_off_and_stop_all_leaves_no_agent_working(fleet, surface):
    """Stop on a schedule takes it off the count and offers Start again; Stop
    all's confirm says parts that add up to its number; afterwards nothing
    runs by itself, every row stays with Start again, and once each agent's
    turn ends no agent is working."""
    page = surface("desk", "#routes/running")
    sec = page.locator("section.rbi")
    head = sec.locator(".rp-count").first

    def agrees():
        # Agents go working and idle on their own: compare the page's number
        # with the server's at the same moment.
        return head.is_visible() and head.inner_text().strip() == str(
            fleet.get("/api/unattended/running")["count"]
        )

    wait_for(agrees, 15, what="the page's count to match the server's")
    api = fleet.get("/api/unattended/running")
    starts = [
        r
        for r in api["rows"]
        if r.get("group") == "starts" and r.get("state") == "running"
    ]
    sched = starts[0]
    row = sec.locator("li[data-row='%s']" % sched["id"])
    stop = row.get_by_role("button", name="Stop", exact=True)
    stop.scroll_into_view_if_needed()
    under = page.evaluate(
        """(el) => { const r = el.getBoundingClientRect();
        const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return top && !el.contains(top) ? (top.closest("aside, [class]") || top).className : ""; }""",
        stop.element_handle(),
    )
    if under:
        # A person moves the thing out of the way first; say so in the record.
        print("\nR8-NOTE Stop on %s was under %s" % (sched["id"], under))
        page.locator(
            "aside.corner-card :is(button.corner-later, button.corner-later-text)"
        ).first.click()
    stop.click()
    expect(row.get_by_role("button", name="Start again")).to_be_visible(timeout=10_000)

    def one_less():
        rows = fleet.get("/api/unattended/running")["rows"]
        return (
            len(
                [
                    r
                    for r in rows
                    if r.get("group") == "starts" and r.get("state") == "running"
                ]
            )
            == len(starts) - 1
        )

    wait_for(one_less, 10, what="the schedules' count to drop by one")
    wait_for(agrees, 10, what="the page's count to follow")

    api = fleet.get("/api/unattended/running")
    n = api["count"]
    assert n >= 3, api
    expect(head).to_have_text(str(n), timeout=5_000)
    said = sum(
        int(x)
        for x in re.findall(
            r"\b(\d+) (?:routes?|agents?|schedules?|sources?|helpers?)\b", api["line"]
        )
    )
    assert said == n, (
        "the confirm's parts add up to %d, the button says %d" % (said, n),
        api["line"],
    )
    page.get_by_role("button", name="Stop all %d…" % n).click()
    dlg = page.locator(".ui-confirm")
    expect(dlg).to_be_visible()
    for line in api["lines"]:  # one short line each, not one long one
        expect(dlg).to_contain_text(line)
    dlg.get_by_role("button", name="Stop all %d" % n, exact=True).click()
    wait_for(
        lambda: fleet.get("/api/unattended/running")["parts"]["total"] == 0,
        20,
        what="nothing left for Stop all",
    )
    answer = fleet.get("/api/unattended/running")
    rows = answer["rows"]
    assert rows and all(r.get("state") != "running" for r in rows), rows
    # An agent still in its turn is counted until it pauses: never 0 above a
    # working row (newcomer judge 10, findings 3 and 10).
    still_in_turn = [r for r in rows if r.get("finishing")]
    assert answer["count"] == len(still_in_turn), answer["count"]
    expect(sec.locator(".rp-count").first).to_have_text(
        str(len(still_in_turn)), timeout=10_000
    )
    # Every row stays on the page; a stopped schedule or agent says Start again.
    assert sec.locator("li[data-state=stopped]").count() >= 1

    # The stub agents never end a turn by themselves: end each working one's
    # turn, as a real agent does, and nothing may be working after it.
    working = [r["title"] for r in fleet.rows() if r.get("urgency") == 3]
    agents = {r["id"]: r for r in rows if r["id"].startswith("agent:")}
    assert {"agent:" + t for t in working} <= set(agents), (working, list(agents))
    assert all(
        r.get("what") == "Stops when its turn ends (it is still working)"
        and r.get("finishing")
        for r in agents.values()
    ), agents
    for t in working:
        fleet.set_screen(t, "idle")

    def paused():
        now = {
            r["id"]: r
            for r in fleet.get("/api/unattended/running")["rows"]
            if r["id"].startswith("agent:")
        }
        still = [r["title"] for r in fleet.rows() if r.get("urgency") == 3]
        return (
            not still
            and now
            and all(r.get("what") == "Paused: its work stays" for r in now.values())
        )

    wait_for(
        paused,
        30,
        what="every agent paused at the end of its turn (was working: %s)" % working,
    )
    assert fleet.get("/api/unattended/running")["count"] == 0
