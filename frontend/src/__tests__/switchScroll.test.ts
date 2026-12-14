/** "Sometimes when I switch between sessions it weirdly scrolls up."
 *
 * Desktop: at view "1" / "2" / "4", picking another session took the old
 * one's slot and DISPOSED its terminals. Its tmux client detached, and the
 * session's window (`window-size latest`) fell back to the engine's own 24x80
 * client: tmux reflowed it to 80x23, the agent redrew at 80 columns, a
 * copy-mode scroll position was thrown away, and switching back attached a new
 * client that did it all again. Measured on the preview server (two sessions,
 * view "1"): the session left went 139x49 → 80x23 and its scroll position
 * 47 → 28 → 0. Now the grid PARKS a switched-out session's terminals (kept
 * attached off screen) — lib/terminals parkPlan / leaveGridAction.
 *
 * Phone: the Chat tab's reader is closed and reopened on every switch and
 * always opened at the newest line. mobile-reader.js keepPlace / openPlace
 * remember where a session was being read.
 *
 * vitest runs in node (no DOM), so the decisions are pinned as pure functions.
 */
import { describe, expect, it } from "vitest";
import { leaveGridAction, parkPlan, PARKED_MAX } from "../lib/terminals";

// The phone page's reader module: a plain browser script (no ES exports), read
// as text and run, the way the page itself loads it.
const READER_SRC = Object.values(
  import.meta.glob<string>("../../../backend/web/static/mobile-reader.js", {
    query: "?raw",
    import: "default",
    eager: true,
  })
)[0];
const RD = new Function(READER_SRC + "\nreturn MindFlockReader;")() as {
  placeKey(title: string, pane: string): string;
  keepPlace(
    places: Record<string, unknown>,
    key: string,
    p: { atBottom: boolean; from: number; back: number; top: number }
  ): Record<string, unknown>;
  openPlace(places: Record<string, unknown>, key: string): { from: number; back: number; top: number } | null;
};

describe("desktop: a session switched out of the grid keeps its terminal", () => {
  const live = new Set(["a", "b", "c"]);
  const none = new Set<string>();

  it("parks a live session that only lost its slot", () => {
    expect(leaveGridAction("a", { live, hidden: none, popped: none })).toBe("park");
  });

  it("releases a gone or hidden session, and hands a popped-out one off", () => {
    expect(leaveGridAction("z", { live, hidden: none, popped: none })).toBe("release");
    expect(leaveGridAction("a", { live, hidden: new Set(["a"]), popped: none })).toBe("release");
    expect(leaveGridAction("a", { live, hidden: none, popped: new Set(["a"]) })).toBe("handoff");
    // Gone or hidden wins over popped out: nothing to hand off.
    expect(leaveGridAction("z", { live, hidden: none, popped: new Set(["z"]) })).toBe("release");
  });

  it("keeps the most recently shown sessions and evicts the oldest", () => {
    let order: string[] = [];
    const evicted: string[] = [];
    for (let i = 0; i < PARKED_MAX + 2; i++) {
      const r = parkPlan(order, "s" + i);
      order = r.order;
      evicted.push(...r.evict);
    }
    expect(order).toHaveLength(PARKED_MAX);
    expect(order[order.length - 1]).toBe("s" + (PARKED_MAX + 1));
    expect(evicted).toEqual(["s0", "s1"]);
  });

  it("parking one again moves it to the newest end, evicting nothing", () => {
    const r = parkPlan(["a", "b", "c"], "a", 3);
    expect(r.order).toEqual(["b", "c", "a"]);
    expect(r.evict).toEqual([]);
  });
});

describe("phone: Chat opens each session where it was being read", () => {
  it("a session left scrolled up opens at the same rows and offset", () => {
    const places = {};
    const k = RD.placeKey("api-auth", "agent");
    RD.keepPlace(places, k, { atBottom: false, from: 12, back: 0, top: 840 });
    expect(RD.openPlace(places, k)).toEqual({ from: 12, back: 0, top: 840 });
  });

  it("a session left at the bottom opens at the newest line (no place)", () => {
    const places = {};
    const k = RD.placeKey("api-auth", "agent");
    RD.keepPlace(places, k, { atBottom: false, from: 12, back: 0, top: 840 });
    RD.keepPlace(places, k, { atBottom: true, from: 12, back: 0, top: 2000 });
    expect(RD.openPlace(places, k)).toBeNull();
    expect(RD.openPlace(places, RD.placeKey("never-read", "agent"))).toBeNull();
  });

  it("places are per session and per pane", () => {
    const places = {};
    RD.keepPlace(places, RD.placeKey("a", "agent"), { atBottom: false, from: 0, back: 0, top: 100 });
    RD.keepPlace(places, RD.placeKey("b", "agent"), { atBottom: false, from: 5, back: 0, top: 300 });
    expect(RD.openPlace(places, RD.placeKey("a", "agent"))?.top).toBe(100);
    expect(RD.openPlace(places, RD.placeKey("b", "agent"))?.top).toBe(300);
    expect(RD.openPlace(places, RD.placeKey("a", "shell"))).toBeNull();
  });

  it("keeps a bounded number of places, dropping the oldest", () => {
    const places: Record<string, unknown> = {};
    for (let i = 0; i < 60; i++)
      RD.keepPlace(places, RD.placeKey("s" + i, "agent"), { atBottom: false, from: 0, back: 0, top: 10 });
    expect(Object.keys(places).length).toBeLessThanOrEqual(40);
    expect(RD.openPlace(places, RD.placeKey("s59", "agent"))).not.toBeNull();
    expect(RD.openPlace(places, RD.placeKey("s0", "agent"))).toBeNull();
  });
});
