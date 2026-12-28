/** lib/railSort — the rail's "Needs you first" order.
 *
 * Pinned: the class of each derived state (needs you, done/checking, working,
 * idle, resting), stability inside a class (the manual order decides), the
 * settle window (one move per burst; a flip-back moves nothing), the leave
 * grace (a row that stops needing you holds its place) and the new-row grace,
 * the freeze (pointer over the list / drag / keyboard focus holds every move
 * and lands it when lifted), families moving as one block ranked by their most
 * urgent member, Manual passing the order straight through, and the filter
 * row's control rendering from the store's initial state (Manual). */

import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";
import { createElement } from "react";
import type { Instance } from "../api/types";
import {
  CLASS_DONE,
  CLASS_IDLE,
  CLASS_NEEDS_YOU,
  CLASS_RESTING,
  CLASS_WORKING,
  LEAVE_GRACE_MS,
  NEW_GRACE_MS,
  SETTLE_MS,
  inRailOrder,
  normRailSort,
  railClassOf,
  railSortStep,
  sortRailBlocks,
  type RailClass,
  type RailSortState,
} from "../lib/railSort";
import { RailSortToggle } from "../components/sidebar/RailFind";
import { has, normCode } from "./sourceText";

const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });

describe("railClassOf — MindFlock's derived state, five classes", () => {
  it.each([
    ["a question (on the Needs-you list)", inst({ activity: "clarify" }), "asking", CLASS_NEEDS_YOU],
    ["a route waiting on you", inst({ activity: "working" }), "wait_for_me", CLASS_NEEDS_YOU],
    ["checks failing", inst({ activity: "idle", check: { state: "failed" } as Instance["check"] }), "checks", CLASS_NEEDS_YOU],
    ["in the bell, not on the list passed in", inst({ activity: "idle", stage: "interrupt" }), null, CLASS_NEEDS_YOU],
    ["pushed — ready for PR", inst({ activity: "idle", stage: "pushed" }), "ready", CLASS_DONE],
    ["its verify running", inst({ activity: "idle", verify: { state: "verifying" } as Instance["verify"] }), null, CLASS_DONE],
    ["its verify just passed", inst({ activity: "idle", verify: { state: "passed" } as Instance["verify"] }), null, CLASS_DONE],
    ["finished, waiting in Ready to check", inst({ activity: "idle", ready_to_check: { card: "rv_1", since: 1 } } as Partial<Instance>), null, CLASS_DONE],
    ["the verification check running", inst({ activity: "idle", check: { state: "running" } as Instance["check"] }), null, CLASS_DONE],
    ["working", inst({ activity: "working" }), null, CLASS_WORKING],
    ["starting", inst({ status: "loading" }), null, CLASS_WORKING],
    ["waiting on a usage limit", inst({ activity: "limit" }), null, CLASS_WORKING],
    ["idle", inst({ activity: "idle" }), null, CLASS_IDLE],
    ["sleeping", inst({ activity: "idle", sleeping: { reason: "idle", since: 1 } as Instance["sleeping"] }), null, CLASS_RESTING],
    ["paused", inst({ status: "paused" }), null, CLASS_RESTING],
    ["offline, coming back by itself", inst({ activity: "offline", auto_revive: { state: "pending", reason: "x" } }), null, CLASS_RESTING],
  ] as const)("%s", (_name, i, kind, want) => {
    expect(railClassOf(i, kind)).toBe(want);
  });

  it("the classes are ordered needs you → done → working → idle → resting", () => {
    expect([CLASS_NEEDS_YOU, CLASS_DONE, CLASS_WORKING, CLASS_IDLE, CLASS_RESTING]).toEqual([0, 1, 2, 3, 4]);
  });

  it("an unknown stored mode is Manual (the default)", () => {
    expect(normRailSort("needs_you")).toBe("needs_you");
    expect(normRailSort("manual")).toBe("manual");
    expect(normRailSort(null)).toBe("manual");
    expect(normRailSort("smart")).toBe("manual");
  });
});

const noParents = () => undefined;

describe("sortRailBlocks — class order, stable inside a class, families as one block", () => {
  it("sorts by class and keeps the manual order inside each class", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 0, c: 2, d: 0, e: 3, f: 2 };
    expect(sortRailBlocks(["a", "b", "c", "d", "e", "f"], noParents, (k) => cls[k])).toEqual([
      "b", "d", "c", "f", "a", "e",
    ]);
  });

  it("returns the same array when nothing moves", () => {
    const keys = ["a", "b"];
    expect(sortRailBlocks(keys, noParents, () => CLASS_IDLE)).toBe(keys);
  });

  it("an unranked key (a window) counts as idle", () => {
    const cls: Record<string, RailClass> = { a: 4, b: 3 };
    expect(sortRailBlocks(["a", "\u0000logs", "b"], noParents, (k) => cls[k])).toEqual(["\u0000logs", "b", "a"]);
  });

  it("a family rides as one block ranked by its most urgent member, its own order kept", () => {
    // p's worker w2 needs you: the whole family rises; p stays first, then
    // its workers in their order (nesting needs the parent right above).
    const parent: Record<string, string> = { w1: "p", w2: "p", g: "w2" };
    const cls: Record<string, RailClass> = { x: 2, p: 3, w1: 3, w2: 3, g: 0, y: 1 };
    expect(sortRailBlocks(["x", "p", "w1", "w2", "g", "y"], (k) => parent[k], (k) => cls[k])).toEqual([
      "p", "w1", "w2", "g", "y", "x",
    ]);
  });

  it("a worker whose parent is not on the rail is its own block; a parent cycle loses nothing", () => {
    const parent: Record<string, string> = { w: "gone", a: "b", b: "a" };
    const cls: Record<string, RailClass> = { w: 0, a: 3, b: 3, z: 2 };
    const out = sortRailBlocks(["a", "b", "z", "w"], (k) => parent[k], (k) => cls[k]);
    expect(out[0]).toBe("w");
    expect([...out].sort()).toEqual(["a", "b", "w", "z"]);
  });
});

/** A little harness: live classes in a mutable table, one step at a time. */
function rail(keys: string[], cls: Record<string, RailClass>, parent: Record<string, string> = {}) {
  let state: RailSortState | null = null;
  let t = 1_000_000;
  let last: readonly string[] = [];
  let wakeAt: number | null = null;
  const step = (o: { frozen?: boolean; mode?: "manual" | "needs_you"; keys?: string[] } = {}) => {
    const r = railSortStep(state, {
      mode: o.mode ?? "needs_you",
      keys: o.keys ?? keys,
      parentOf: (k) => parent[k],
      classOf: (k) => cls[k] ?? CLASS_IDLE,
      frozen: !!o.frozen,
      now: t,
    });
    state = r.state;
    last = r.keys;
    wakeAt = r.wakeAt;
    return [...r.keys];
  };
  return {
    step,
    advance: (ms: number) => {
      t += ms;
    },
    get now() {
      return t;
    },
    get wakeAt() {
      return wakeAt;
    },
    get shown() {
      return [...last];
    },
  };
}

describe("railSortStep — the calm rules", () => {
  it("Manual passes the order straight through", () => {
    const r = rail(["a", "b"], { a: 3, b: 0 });
    expect(r.step({ mode: "manual" })).toEqual(["a", "b"]);
    expect(r.wakeAt).toBeNull();
  });

  it("switching to Needs you first sorts at once (no settle wait), and back to Manual at once", () => {
    const r = rail(["a", "b", "c"], { a: 3, b: 0, c: 2 });
    r.step({ mode: "manual" });
    expect(r.step()).toEqual(["b", "c", "a"]);
    expect(r.step({ mode: "manual" })).toEqual(["a", "b", "c"]);
  });

  it("settle batching: a change waits out the window, a burst lands as ONE move", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3, c: 3 };
    const r = rail(["a", "b", "c"], cls);
    expect(r.step()).toEqual(["a", "b", "c"]);
    cls.c = 0; // c needs you
    expect(r.step()).toEqual(["a", "b", "c"]); // not yet
    expect(r.wakeAt).toBe(r.now + SETTLE_MS);
    r.advance(1_000);
    cls.b = 2; // another change inside the same window
    expect(r.step()).toEqual(["a", "b", "c"]);
    r.advance(SETTLE_MS - 1_000);
    expect(r.step()).toEqual(["c", "b", "a"]); // both, in one move
    expect(r.wakeAt).toBeNull();
  });

  it("a change that flips back inside the window moves nothing", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3 };
    const r = rail(["a", "b"], cls);
    r.step();
    cls.b = 2;
    r.step();
    r.advance(1_000);
    cls.b = 3;
    expect(r.step()).toEqual(["a", "b"]);
    r.advance(SETTLE_MS);
    expect(r.step()).toEqual(["a", "b"]);
    expect(r.wakeAt).toBeNull();
  });

  it("the window opens at the first change and is not pushed back by later ones", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3, c: 3 };
    const r = rail(["a", "b", "c"], cls);
    r.step();
    cls.c = 2;
    r.step();
    const due = r.wakeAt;
    r.advance(2_000);
    cls.b = 0;
    r.step();
    expect(r.wakeAt).toBe(due);
  });

  it("hover freeze: nothing moves while frozen; the move lands as the freeze lifts", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3 };
    const r = rail(["a", "b"], cls);
    r.step();
    cls.b = 0;
    r.step({ frozen: true });
    r.advance(SETTLE_MS * 5);
    expect(r.step({ frozen: true })).toEqual(["a", "b"]);
    expect(r.wakeAt).toBeNull(); // no timer while frozen: the unfreeze re-renders
    expect(r.step({ frozen: false })).toEqual(["b", "a"]);
  });

  it("a drag (a manual order change) applies at once, even while frozen", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3, c: 0 };
    const r = rail(["a", "b", "c"], cls);
    expect(r.step()).toEqual(["c", "a", "b"]);
    expect(r.step({ frozen: true, keys: ["b", "a", "c"] })).toEqual(["c", "b", "a"]);
  });

  it("entering needs you moves up; leaving it keeps the row in place for the grace", () => {
    const cls: Record<string, RailClass> = { a: 2, b: 2, c: 2 };
    const r = rail(["a", "b", "c"], cls);
    r.step();
    cls.c = 0;
    r.step();
    r.advance(SETTLE_MS);
    expect(r.step()).toEqual(["c", "a", "b"]); // up it goes
    cls.c = 2; // answered: working again
    expect(r.step()).toEqual(["c", "a", "b"]);
    expect(r.wakeAt).toBe(r.now + LEAVE_GRACE_MS);
    r.advance(LEAVE_GRACE_MS - 1);
    expect(r.step()).toEqual(["c", "a", "b"]); // still in place
    r.advance(1);
    expect(r.step()).toEqual(["c", "a", "b"]); // grace over: now it settles
    r.advance(SETTLE_MS);
    expect(r.step()).toEqual(["a", "b", "c"]); // back to its manual place
  });

  it("a row that needs you again during its grace simply stays", () => {
    const cls: Record<string, RailClass> = { a: 2, b: 0 };
    const r = rail(["a", "b"], cls);
    expect(r.step()).toEqual(["b", "a"]);
    cls.b = 3;
    r.step();
    r.advance(10_000);
    cls.b = 0;
    r.step();
    r.advance(LEAVE_GRACE_MS + SETTLE_MS);
    expect(r.step()).toEqual(["b", "a"]);
    expect(r.wakeAt).toBeNull();
  });

  it("a new row is placed at once and ranks no lower than Working for its grace", () => {
    const cls: Record<string, RailClass> = { a: 2, b: 3, n: 3 };
    const r = rail(["a", "b"], cls);
    expect(r.step()).toEqual(["a", "b"]);
    // n is new and idle: placed now, with the working rows, not below b.
    expect(r.step({ keys: ["a", "b", "n"] })).toEqual(["a", "n", "b"]);
    r.advance(NEW_GRACE_MS);
    r.step({ keys: ["a", "b", "n"] });
    r.advance(SETTLE_MS);
    expect(r.step({ keys: ["a", "b", "n"] })).toEqual(["a", "b", "n"]);
  });

  it("the rows of the first sort are not 'new'", () => {
    const r = rail(["a", "b"], { a: 3, b: 4 });
    expect(r.step()).toEqual(["a", "b"]);
    expect(r.wakeAt).toBeNull();
  });

  it("a transient empty list forgets nothing", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 0 };
    const r = rail(["a", "b"], cls);
    expect(r.step()).toEqual(["b", "a"]);
    expect(r.step({ keys: [] })).toEqual([]);
    expect(r.step()).toEqual(["b", "a"]);
    expect(r.wakeAt).toBeNull(); // not treated as two new rows
  });

  it("a removed row leaves at once; the rest keep their places", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 0, c: 2 };
    const r = rail(["a", "b", "c"], cls);
    expect(r.step()).toEqual(["b", "c", "a"]);
    expect(r.step({ keys: ["a", "c"] })).toEqual(["c", "a"]);
  });

  it("groups: a worker that starts needing you lifts its whole family at the settle", () => {
    const cls: Record<string, RailClass> = { x: 2, p: 3, w: 3 };
    const r = rail(["x", "p", "w"], cls, { w: "p" });
    expect(r.step()).toEqual(["x", "p", "w"]);
    cls.w = 0;
    r.step();
    r.advance(SETTLE_MS);
    expect(r.step()).toEqual(["p", "w", "x"]);
  });

  it("is idempotent for one moment (a render React repeats moves nothing twice)", () => {
    const cls: Record<string, RailClass> = { a: 3, b: 3 };
    const r = rail(["a", "b"], cls);
    r.step();
    cls.b = 0;
    r.step();
    r.advance(SETTLE_MS);
    const once = r.step();
    expect(r.step()).toEqual(once);
  });
});

describe("inRailOrder — Ctrl+K N walks down the rail as shown", () => {
  it("orders titles by the rail, the rest after in their own order", () => {
    expect(inRailOrder(["c", "x", "a", "y"], ["a", "b", "c"])).toEqual(["a", "c", "x", "y"]);
  });
});

describe("RailSortToggle — Sort ▾, the head's order control (T-182)", () => {
  it("renders the fleet order from the store's initial state (no stored choice), as a menu button", () => {
    const html = renderToString(createElement(RailSortToggle));
    expect(html).toContain('id="rail-sort-toggle"');
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).toContain("Order: What waits on you first");
    expect(html).not.toContain(" on\"");
    expect(html).toContain('data-icon="sort"');
  });
});

describe("the wiring", () => {
  const SIDEBAR = normCode("components/sidebar/Sidebar.tsx");
  const STORE = normCode("state/store.ts");
  const NEEDS = normCode("lib/needsYou.ts");
  it("freezes on hover, a drag and keyboard focus; everything shown reads the sorted keys", () => {
    // …and LIST_HOLD_MS after the pointer or the keyboard leaves; while rows
    // are picked too (judge 5 daily 9).
    expect(has(SIDEBAR, "const listHeld = useHeldFlag(overList || keysInList || !!dragging || selecting, LIST_HOLD_MS);")).toBe(true);
    expect(has(SIDEBAR, "frozen: listHeld })")).toBe(true);
    expect(has(SIDEBAR, "onPointerEnter={() => setOverList(true)}")).toBe(true);
    expect(has(SIDEBAR, "onPointerLeave={() => setOverList(false)}")).toBe(true);
    expect(has(SIDEBAR, "return railKeys.filter((k) => byKey.has(k)).map((k) => byKey.get(k)!);")).toBe(true);
  });
  it("the fleet order is the default; a saved 0.24 choice (manual, needs_you) stays itself, in this browser", () => {
    expect(has(STORE, "railSort: loadRailSort(),")).toBe(true);
    expect(has(STORE, 'const v = load<string | null>("mf_rail_sort", null, false);')).toBe(true);
    expect(has(STORE, 'return v === "name" || v === "project" || v === "manual" || v === "needs_you" ? v : "fleet";')).toBe(true);
  });
  it("Needs you first still runs 0.24's step, frozen as it was", () => {
    expect(has(SIDEBAR, 'mode: ui.railSort === "needs_you" ? "needs_you" : "manual",')).toBe(true);
  });
  it("Ctrl+K N walks the rail as shown under any order but the drag order", () => {
    expect(has(NEEDS, 'return ui.railSort !== "manual" ? inRailOrder(titles, ui.railOrder) : titles;')).toBe(true);
  });
});
