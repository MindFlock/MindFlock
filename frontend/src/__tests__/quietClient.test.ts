/** The client's share of the background load (v1 perf audit, H6 / H8 / M8):
 *
 * - session.activity_changed / session.question / session.presence_changed
 *   each started a full GET /api/instances at once; with 30 sessions changing
 *   state, or ~100 envelopes replayed after a reconnect, that was a fetch and
 *   a re-render per event. They now share one coalesced refetch.
 * - every sidebar row selected the focused title, so every row re-rendered
 *   on any focus change. A row now selects only whether IT is focused.
 * - three parked sessions keep their terminals attached, not six. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import eventToasts from "../components/EventToasts.tsx?raw";
import sidebarRow from "../components/sidebar/SidebarRow.tsx?raw";

describe("event-driven list refetches are coalesced", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("20 events in 100 ms produce one fetch", async () => {
    const q = await import("../state/queries");
    const spy = vi.spyOn(q.queryClient, "invalidateQueries").mockResolvedValue(undefined);
    for (let i = 0; i < 20; i++) {
      q.refreshInstancesSoon();
      vi.advanceTimersByTime(5);
    }
    expect(spy).toHaveBeenCalledTimes(0); // still gathering
    vi.advanceTimersByTime(q.INSTANCES_COALESCE_MS);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["instances"] });
    vi.advanceTimersByTime(1000);
    expect(spy).toHaveBeenCalledTimes(1); // and nothing trails after it
  });

  it("a steady stream of events cannot hold the refetch off", async () => {
    const q = await import("../state/queries");
    const spy = vi.spyOn(q.queryClient, "invalidateQueries").mockResolvedValue(undefined);
    // One event every 50 ms for 3 s: a trailing debounce would never fire.
    for (let t = 0; t < 3000; t += 50) {
      q.refreshInstancesSoon();
      vi.advanceTimersByTime(50);
    }
    const n = spy.mock.calls.length;
    expect(n).toBeGreaterThanOrEqual(3000 / (q.INSTANCES_COALESCE_MS + 50) - 1);
    expect(n).toBeLessThanOrEqual(3000 / q.INSTANCES_COALESCE_MS + 1);
    vi.advanceTimersByTime(q.INSTANCES_COALESCE_MS);
  });

  it("the three chatty events use it", () => {
    const handler = (event: string) => {
      const at = eventToasts.indexOf(`ev.subscribe("${event}"`);
      expect(at, event).toBeGreaterThan(-1);
      return eventToasts.slice(at, at + 420);
    };
    for (const event of ["session.activity_changed", "session.question", "session.presence_changed"]) {
      const body = handler(event).split("ev.subscribe(")[1];
      expect(body, event).toContain("refreshInstancesSoon()");
      expect(body, event).not.toMatch(/[^.\w]refreshInstances\(\)/);
    }
    // The row itself is still patched at once, before the gathered refetch.
    expect(handler("session.activity_changed")).toMatch(
      /forceActivity\(env\.session[^)]*\);\s*refreshInstancesSoon\(\);/
    );
  });
});

describe("a focus change re-renders two rows, not the rail", () => {
  it("only the row left and the row entered see a different value", async () => {
    const { selectRowFocused, selectFirstTabStop } = await import("../components/sidebar/SidebarRow");
    const titles = Array.from({ length: 30 }, (_, i) => "s" + i);
    const changed = (a: string | null, b: string | null) =>
      titles.filter((t, idx) => {
        const before = { focused: a };
        const after = { focused: b };
        return (
          selectRowFocused(t)(before) !== selectRowFocused(t)(after) ||
          selectFirstTabStop(idx)(before) !== selectFirstTabStop(idx)(after)
        );
      });
    expect(changed("s3", "s17")).toEqual(["s3", "s17"]);
    expect(changed("s17", "s17")).toEqual([]);
    // From nothing focused: the row entered, and row 0 gives up the tab stop.
    expect(changed(null, "s9")).toEqual(["s0", "s9"]);
    expect(changed(null, "s0")).toEqual(["s0"]);
  });

  it("the row subscribes through those selectors, never to the focused title", () => {
    expect(sidebarRow).toContain("useUi(selectRowFocused(inst.title))");
    expect(sidebarRow).toContain("useUi(selectFirstTabStop(idx))");
    expect(sidebarRow).not.toMatch(/useUi\(\(s\)\s*=>\s*s\.focused\)/);
    expect(sidebarRow).not.toMatch(/[^.\w]focused === title\b/);
  });
});

describe("parked terminals", () => {
  it("three sessions stay attached off screen", async () => {
    const { PARKED_MAX, parkPlan } = await import("../lib/terminals");
    expect(PARKED_MAX).toBe(3);
    let order: string[] = [];
    const evicted: string[] = [];
    for (const t of ["a", "b", "c", "d", "e"]) {
      const plan = parkPlan(order, t);
      order = plan.order;
      evicted.push(...plan.evict);
    }
    expect(order).toEqual(["c", "d", "e"]);
    expect(evicted).toEqual(["a", "b"]); // oldest first, released
    // Coming back to one re-parks it as the newest; nothing else goes.
    expect(parkPlan(order, "c")).toEqual({ order: ["d", "e", "c"], evict: [] });
  });
});
