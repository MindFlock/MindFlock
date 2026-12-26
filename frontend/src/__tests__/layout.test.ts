import { describe, it, expect } from "vitest";
import type { Instance } from "../api/types";
import {
  AUTO_MAX,
  MAX_VISIBLE,
  autoTitles,
  DROP_PH,
  viewCap,
  computeVisible,
  computeVisibleSlots,
  balancedRows,
  reconcileGridRows,
  placeInGrid,
  previewRowsFor,
  dropSideFor,
  type VisibleOpts,
} from "../components/grid/layout";

/** computeVisible/orderedInstances only read `.title`. */
const insts = (...titles: string[]): Instance[] =>
  titles.map((title) => ({ title }) as unknown as Instance);

const opts = (o: Partial<VisibleOpts>): VisibleOpts => ({
  hidden: new Set(),
  viewMode: "auto",
  mru: [],
  order: [],
  ...o,
});

const rect = (w: number, h: number): DOMRect =>
  ({ left: 0, top: 0, width: w, height: h }) as DOMRect;

describe("viewCap", () => {
  it("auto draws four at most (OD-88), numeric views parse", () => {
    expect(viewCap("auto")).toBe(AUTO_MAX);
    expect(AUTO_MAX).toBe(4);
    expect(viewCap("6")).toBe(6);
    expect(viewCap("2")).toBe(2);
    expect(viewCap("9")).toBe(9);
  });
});

describe("computeVisible", () => {
  it("returns every non-hidden instance under a fixed cap", () => {
    const out = computeVisible(insts("a", "b", "c"), opts({ hidden: new Set(["b"]) }));
    expect(out.map((i) => i.title)).toEqual(["a", "c"]);
  });

  it("caps to N by MRU, but renders survivors in stable order", () => {
    // 4 shown, cap 2, MRU prefers c then a -> {a,c}; displayed a before c.
    const out = computeVisible(
      insts("a", "b", "c", "d"),
      opts({ viewMode: "2", mru: ["c", "a"] })
    );
    expect(out.map((i) => i.title)).toEqual(["a", "c"]);
  });

  it("fills the cap from stable order when MRU is short", () => {
    const out = computeVisible(insts("a", "b", "c", "d"), opts({ viewMode: "2", mru: ["d"] }));
    // MRU=[d], rest fills [a,b,c] -> chosen first 2 of [d,a,b,c] = {d,a}; stable order a,d.
    expect(out.map((i) => i.title)).toEqual(["a", "d"]);
  });

  it("auto never exceeds AUTO_MAX; 9 draws MAX_VISIBLE", () => {
    const many = insts(...Array.from({ length: 12 }, (_, i) => `w${i}`));
    expect(computeVisible(many, opts({ viewMode: "auto" }))).toHaveLength(AUTO_MAX);
    expect(computeVisible(many, opts({ viewMode: "9" }))).toHaveLength(MAX_VISIBLE);
  });
});

describe("Auto with more than four: the focused one and the three most urgent (T-182)", () => {
  const fifteen = insts(...Array.from({ length: 15 }, (_, i) => "s" + i));
  // The sidebar's fleet order: s12 has waited longest, then s3, s7; s0 is working.
  const urgent = ["s12", "s3", "s7", "s0", "s1", "s2"];

  it("draws four panes: the focused one plus the three most urgent, in the stable order", () => {
    const out = computeVisible(fifteen, opts({ viewMode: "auto", focused: "s9", urgent, mru: ["s1", "s2"] }));
    expect(out.map((i) => i.title)).toEqual(["s3", "s7", "s9", "s12"]);
  });

  it("the focused one already urgent takes no second slot: the next most urgent fills it", () => {
    const out = computeVisible(fifteen, opts({ viewMode: "auto", focused: "s3", urgent }));
    expect(out.map((i) => i.title)).toEqual(["s0", "s3", "s7", "s12"]);
  });

  it("hidden and popped-out sessions are passed over", () => {
    const out = computeVisibleSlots(fifteen, [], opts({ viewMode: "auto", focused: "s9", urgent, hidden: new Set(["s12"]), poppedOut: new Set(["s3"]) }));
    expect(out).toEqual(["s0", "s1", "s7", "s9"]);
  });

  it("choosing 9 draws 9, whatever the urgency", () => {
    expect(computeVisible(fifteen, opts({ viewMode: "9", focused: "s9", urgent }))).toHaveLength(9);
  });

  it("without an urgent order (not published yet) Auto keeps the most recently used", () => {
    const out = computeVisible(fifteen, opts({ viewMode: "auto", mru: ["s5", "s4", "s14", "s13", "s1"] }));
    expect(out.map((i) => i.title)).toEqual(["s4", "s5", "s13", "s14"]);
  });

  it("autoTitles fills from the MRU, then the given order, when the urgent few are not enough", () => {
    expect(autoTitles(["a", "b", "c", "d", "e"], 4, "e", ["b"], ["d"])).toEqual(["a", "b", "d", "e"]);
    expect(autoTitles(["a", "b"], 4, "a", [], [])).toEqual(["a", "b"]);
  });

  it("a window just opened (Database, a log) is on screen however many sessions need you", () => {
    const db = "\u0000ext:dbclient";
    const o = (mru: string[]) => opts({ viewMode: "auto", focused: "s9", urgent, mru });
    expect(computeVisibleSlots(fifteen, [db], o([db, "s1", "s2"]))).toEqual(["s3", "s9", "s12", db]);
    // One such window at most, and only while it is among the four last used.
    expect(computeVisibleSlots(fifteen, [db, "\u0000log"], o([db, "\u0000log"]))).toHaveLength(4);
    expect(computeVisibleSlots(fifteen, [db, "\u0000log"], o([db, "\u0000log"]))).not.toContain("\u0000log");
    expect(computeVisibleSlots(fifteen, [db], o(["s1", "s2", "s4", "s5", db]))).toEqual(["s3", "s7", "s9", "s12"]);
  });
});

describe("computeVisibleSlots", () => {
  // The sentinels the grid uses for non-session windows (assistant, logs, an
  // extension's table). Their shape does not matter here — only that they
  // compete for the same slots.
  const CHAT = "\u0000chat";
  const DB = "\u0000ext:dbclient:table";

  it("counts a window against the cap, like a session", () => {
    // Before, specials were appended AFTER the cap: "view: 1" meant one session
    // PLUS every open window.
    expect(computeVisibleSlots(insts("a", "b"), [CHAT], opts({ viewMode: "1" }))).toEqual(["a"]);
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT, DB], opts({ viewMode: "2" }))
    ).toEqual(["a", "b"]);
  });

  it("gives a window the slot when it is the one most recently picked", () => {
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT], opts({ viewMode: "1", mru: [CHAT] }))
    ).toEqual([CHAT]);
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT, DB], opts({ viewMode: "2", mru: [DB, "b"] }))
    ).toEqual(["b", DB]);
  });

  it("keeps the display order whatever the MRU says", () => {
    // The MRU decides WHO is on screen, never WHERE — a window must not hop
    // around the grid because you clicked it.
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT], opts({ viewMode: "auto", mru: [CHAT, "b"] }))
    ).toEqual(["a", "b", CHAT]);
  });

  it("auto shows everything up to AUTO_MAX; 9 never more than MAX_VISIBLE", () => {
    const many = insts(...Array.from({ length: MAX_VISIBLE + 4 }, (_, i) => "s" + i));
    expect(computeVisibleSlots(many, [CHAT], opts({ viewMode: "auto" })).length).toBe(AUTO_MAX);
    expect(computeVisibleSlots(many, [CHAT], opts({ viewMode: "9" })).length).toBe(MAX_VISIBLE);
    expect(computeVisibleSlots(insts("a", "b", "c"), [CHAT], opts({ viewMode: "auto" }))).toEqual(["a", "b", "c", CHAT]);
    expect(computeVisibleSlots(insts("a"), [CHAT], opts({ viewMode: "auto" }))).toEqual(["a", CHAT]);
  });

  it("leaves hidden windows out", () => {
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT], opts({ hidden: new Set(["b", CHAT]) }))
    ).toEqual(["a"]);
  });

  it("drag order decides who fills the cap when the MRU is short", () => {
    // The window sits first in the saved order and the MRU says nothing: it
    // fills the cap ahead of session b — where a window sits is now
    // something a drag can change.
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT], opts({ viewMode: "2", order: [CHAT, "a"] }))
    ).toEqual([CHAT, "a"]);
  });

  it("interleaves windows by the saved drag order, like the rail", () => {
    // A window dragged between two sessions keeps that slot here too; one the
    // order has never seen still lands after the sessions (the old append).
    expect(
      computeVisibleSlots(insts("a", "b"), [CHAT, DB], opts({ order: ["a", CHAT, "b"] }))
    ).toEqual(["a", CHAT, "b", DB]);
  });
});

describe("balancedRows", () => {
  it("lays out squarish grids", () => {
    expect(balancedRows([])).toEqual([]);
    expect(balancedRows(["a", "b"])).toEqual([["a", "b"]]);
    expect(balancedRows(["a", "b", "c", "d"])).toEqual([
      ["a", "b"],
      ["c", "d"],
    ]);
  });
});

describe("reconcileGridRows", () => {
  it("swaps a replacement into the exact cell it vacated", () => {
    const out = reconcileGridRows(
      [
        ["a", "b"],
        ["c", "d"],
      ],
      ["a", "x", "c", "d"]
    );
    expect(out).toEqual([
      ["a", "x"],
      ["c", "d"],
    ]);
  });

  it("appends a genuinely new window without moving the rest", () => {
    expect(reconcileGridRows([["a"]], ["a", "b"])).toEqual([["a", "b"]]);
  });

  it("falls back to a balanced grid when nothing carries over", () => {
    expect(reconcileGridRows([], ["a", "b"])).toEqual([["a", "b"]]);
  });
});

describe("placeInGrid", () => {
  it("is a no-op when dropped on itself or with no drag", () => {
    const prev = [["a", "b"]];
    expect(placeInGrid(prev, "a", "a", "left")).toBe(prev);
    expect(placeInGrid(prev, "", "a", "left")).toBe(prev);
  });

  it("inserts left/right in the target's row", () => {
    expect(placeInGrid([["a", "b", "c"]], "c", "a", "left")).toEqual([["c", "a", "b"]]);
    expect(placeInGrid([["a", "b", "c"]], "a", "c", "right")).toEqual([["b", "c", "a"]]);
  });

  it("inserts top/bottom as a new stacked row", () => {
    expect(placeInGrid([["a", "b"]], "b", "a", "top")).toEqual([["b"], ["a"]]);
    expect(placeInGrid([["a", "b"]], "b", "a", "bottom")).toEqual([["a"], ["b"]]);
  });

  it("appends a new row when the target is gone", () => {
    expect(placeInGrid([["a"]], "x", "missing", "left")).toEqual([["a"], ["x"]]);
  });
});

describe("previewRowsFor", () => {
  it("inserts the DROP_PH placeholder beside the target", () => {
    expect(previewRowsFor([["a", "b"]], "a", "b", "right")).toEqual([["b", DROP_PH]]);
    expect(previewRowsFor([["a", "b"]], "a", "b", "top")).toEqual([[DROP_PH], ["b"]]);
  });

  it("has no self-drop guard (unlike placeInGrid)", () => {
    expect(previewRowsFor([["a"]], "a", "a", "left")).toEqual([[DROP_PH]]);
  });
});

describe("dropSideFor", () => {
  it("picks the nearest of the four sides", () => {
    expect(dropSideFor(rect(100, 100), 10, 50)).toBe("left");
    expect(dropSideFor(rect(100, 100), 90, 50)).toBe("right");
    expect(dropSideFor(rect(100, 100), 50, 10)).toBe("top");
    expect(dropSideFor(rect(100, 100), 50, 90)).toBe("bottom");
  });
});
