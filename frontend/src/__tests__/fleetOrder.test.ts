/** The sidebar is the fleet view (T-182, SPEC §5.2, OD-88): rows ordered by
 * what waits on you, the longest wait first; since when on line 2; the
 * calm rules; Sort ▾; and a saved 0.24 choice keeping its exact effect.
 *
 * Pinned: a session's group and since come from the server's one Needs you
 * list (never a second count: a row not on it ranks no higher than working);
 * with fifteen sessions the 12-minute ask is above the 2-minute one and both
 * are above every working row; a new ask moves up within a second but never
 * while the rail is frozen (pointer, drag, typing); no working row shows a
 * time; By name / By project; the 0.24 choices still run 0.24's code. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, beforeEach, vi } from "vitest";
import type { Instance } from "../api/types";
import {
  FLEET_SETTLE_MS,
  LIST_HOLD_MS,
  URGENCY,
  bandUrgency,
  cardsByRow,
  fleetOrder,
  fleetStep,
  namedOrder,
  normSort,
  placeOf,
  rowUrgency,
  showsSince,
  sortChoices,
  type FleetState,
  type Place,
} from "../components/sidebar/order";
import { sinceSpoken, sinceWords } from "../lib/format";
import { Since, sinceAria, useRowPlaces } from "../components/sidebar/Since";
import { sortEntries } from "../components/sidebar/RailFind";
import { pinsFor } from "../components/sidebar/railPin";
import { LEAVE_GRACE_MS, NEW_GRACE_MS } from "../lib/railSort";
import type { ServerCard } from "../lib/oneList";
import { ONE_LIST_KEY } from "../lib/oneList";
import { Sidebar } from "../components/sidebar/Sidebar";
import { queryClient } from "../state/queries";
import { useUi } from "../state/store";
import { has, normCode } from "./sourceText";
import FIXTURE from "../words/states.fixture.json";

// Server-rendering the real Sidebar (as flockRail.test does): every external
// store reads its client snapshot.
vi.mock("react", async (orig) => {
  const R = (await orig()) as typeof import("react");
  return {
    ...R,
    useSyncExternalStore: <T,>(sub: (cb: () => void) => () => void, get: () => T) =>
      R.useSyncExternalStore(sub, get, get),
  };
});
const g = globalThis as Record<string, unknown>;
if (typeof g.document === "undefined") g.document = { hidden: false };

const NOW_S = 1_800_000_000;
const NOW = NOW_S * 1000;
const minAgo = (m: number) => NOW_S - m * 60;

const card = (title: string, band: ServerCard["band"], since: number, device?: string): ServerCard =>
  ({
    id: "c-" + title,
    kind: "ask",
    glyph: "",
    band,
    session: { title, device },
    subject: title,
    since,
    headline: "",
    short: "",
    ref: "session:" + title,
  }) as ServerCard;

describe("the sort choice", () => {
  it("nothing saved is the fleet order; a saved 0.24 choice stays itself", () => {
    expect(normSort(null)).toBe("fleet");
    expect(normSort("smart")).toBe("fleet");
    expect(normSort("manual")).toBe("manual");
    expect(normSort("needs_you")).toBe("needs_you");
    expect(normSort("name")).toBe("name");
    expect(normSort("project")).toBe("project");
  });

  it("Sort ▾ offers the fleet order, By name and By project; a 0.24 choice only while it is in use", () => {
    expect(sortChoices("fleet")).toEqual(["fleet", "name", "project"]);
    expect(sortChoices("manual")).toEqual(["fleet", "name", "project", "manual"]);
    expect(sortChoices("needs_you")).toEqual(["fleet", "name", "project", "needs_you"]);
    const choose = vi.fn();
    const rows = sortEntries("name", choose);
    expect(rows.map((r) => ("label" in r ? r.label : ""))).toEqual(["What waits on you first", "By name", "By project"]);
    expect(rows.map((r) => ("checked" in r ? r.checked : undefined))).toEqual([false, true, false]);
    (rows[2] as { onSelect: () => void }).onSelect();
    expect(choose).toHaveBeenCalledWith("project");
  });

  it("the store reads it so (order.ts's normSort, written out to keep the import graph acyclic)", () => {
    const STORE = normCode("state/store.ts");
    expect(has(STORE, 'return v === "name" || v === "project" || v === "manual" || v === "needs_you" ? v : "fleet";')).toBe(true);
  });

  it("the fleet order pins every row it sorted as needing you; By name and By project pin like Manual", () => {
    const needs = new Set(["a"]);
    const o = { sectionFolded: false, inFoldedGroup: () => false };
    expect(pinsFor("fleet", needs, o)).toBe(needs);
    expect(pinsFor("needs_you", needs, o)).toBe(needs);
    expect([...pinsFor("name", needs, o)]).toEqual([]);
    expect([...pinsFor("project", needs, o)]).toEqual([]);
    expect([...pinsFor("manual", needs, o)]).toEqual([]);
  });
});

describe("a row's place: the one list for what waits on you, the row for the rest", () => {
  it("a card's band is its group", () => {
    expect(bandUrgency("blocked")).toBe(URGENCY.waiting);
    expect(bandUrgency("trouble")).toBe(URGENCY.stopped);
    expect(bandUrgency("to_check")).toBe(URGENCY.check);
    expect(bandUrgency("yours")).toBeNull();
  });

  it("a session on the list ranks by its card and waits since the card's since", () => {
    const p = placeOf({ title: "a", urgency: 5, since: minAgo(40) }, { band: "blocked", since: minAgo(12) }, true);
    expect(p).toEqual({ rank: URGENCY.waiting, since: minAgo(12) });
  });

  it("a row the list does not hold never ranks as needing you (no second count)", () => {
    // The row's own state says it asks (urgency 0), but the list has no card:
    // dismissed, or not yet listed. It ranks as idle.
    expect(placeOf({ title: "a", urgency: 0, since: minAgo(3) }, null, true)).toEqual({ rank: URGENCY.idle, since: minAgo(3) });
    expect(placeOf({ title: "w", urgency: 3, since: minAgo(1) }, null, true).rank).toBe(URGENCY.working);
  });

  it("from an older server with no list, the row's urgency stands, all seven ranks", () => {
    expect(placeOf({ title: "a", urgency: 0, since: minAgo(3) }, null, false).rank).toBe(URGENCY.waiting);
  });

  it("a row without urgency (an older server) is read with the same table here", () => {
    const base = { title: "x", status: "running", stage: "agent" } as Partial<Instance>;
    expect(rowUrgency({ ...base, activity: "working" })).toBe(URGENCY.working);
    expect(rowUrgency({ ...base, activity: "idle" })).toBe(URGENCY.idle);
    expect(rowUrgency({ ...base, activity: "idle", pr_merged: true })).toBe(URGENCY.finished);
    // since falls back to activity_since
    expect(placeOf({ ...base, activity: "idle", activity_since: minAgo(9) }, null, true).since).toBe(minAgo(9));
  });

  it("every state of the shared fixture has the server's urgency (tests/unit/test_session_view.py pins the same table)", () => {
    const table: Record<string, number> = {
      asks: 0, paused: 0, failed: 1, offline: 1, review: 2, working: 3, waiting: 4, moving: 4, idle: 5, landed: 6, asleep: 6,
    };
    for (const c of (FIXTURE as { rows: Array<{ expect: string; row: Partial<Instance> }> }).rows)
      expect([c.row.title, rowUrgency(c.row)]).toEqual([c.row.title, table[c.expect]]);
  });

  it("cards are keyed as the rail names rows: another device's as <device>::<title>", () => {
    const m = cardsByRow([card("a", "blocked", 1), card("b", "trouble", 2, "mini"), card("todo", "yours", 3)]);
    expect([...m.keys()]).toEqual(["a", "mini::b"]);
  });
});

describe("since when", () => {
  it("reads now / min / h / d", () => {
    expect(sinceWords(NOW_S - 20, NOW)).toBe("now");
    expect(sinceWords(minAgo(12), NOW)).toBe("12 min");
    expect(sinceWords(NOW_S - 3600, NOW)).toBe("1 h");
    expect(sinceWords(NOW_S - 3 * 86400, NOW)).toBe("3 d");
    expect(sinceWords(null, NOW)).toBe("");
    expect(sinceSpoken(minAgo(1), NOW)).toBe("1 minute");
    expect(sinceSpoken(minAgo(12), NOW)).toBe("12 minutes");
  });

  it("no working row, nor one waiting to start, shows a time; waiting, stopped, to check, idle and finished do", () => {
    expect(showsSince(URGENCY.working)).toBe(false);
    expect(showsSince(URGENCY.starting)).toBe(false);
    for (const r of [URGENCY.waiting, URGENCY.stopped, URGENCY.check, URGENCY.idle, URGENCY.finished]) expect(showsSince(r)).toBe(true);
  });

  it("<Since> draws nothing for a working row and the minutes for a waiting one", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    try {
      expect(renderToStaticMarkup(createElement(Since, { place: { rank: URGENCY.working, since: minAgo(30) } }))).toBe("");
      const html = renderToStaticMarkup(createElement(Since, { place: { rank: URGENCY.waiting, since: minAgo(12) } }));
      expect(html).toMatch(/^<span class="row-since" title="Since \d\d:\d\d">12 min<\/span>$/);
      expect(sinceAria({ rank: URGENCY.waiting, since: minAgo(12) }, NOW)).toBe("waiting 12 minutes");
      expect(sinceAria({ rank: URGENCY.idle, since: minAgo(12) }, NOW)).toBe("for 12 minutes");
      expect(sinceAria({ rank: URGENCY.working, since: minAgo(12) }, NOW)).toBe("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("line 2 carries it at the right end, 11 px tabular, and the row's aria label says it", () => {
    const ROW = normCode("components/sidebar/SidebarRow.tsx");
    expect(has(ROW, "{!editing && !moveLine && <Since place={place} />}")).toBe(true);
    expect(has(ROW, 'aria-label={(picked ? "Selected: " : "") + rowAria(shown, status, [sinceAria(place, Date.now()), agent].filter(Boolean).join(", "))}')).toBe(true);
  });
});

// --- The order ------------------------------------------------------------------------

const noParent = () => undefined;

describe("fleetOrder: what waits on you first, the longest wait first", () => {
  it("with fifteen sessions: the 12-minute ask above the 2-minute one, both above every working row", () => {
    const places: Record<string, Place> = {};
    const keys: string[] = [];
    for (let i = 0; i < 11; i++) {
      keys.push("work" + i);
      places["work" + i] = { rank: URGENCY.working, since: minAgo(i) };
    }
    keys.push("asked2", "idle", "asked12", "failed");
    places.asked2 = { rank: URGENCY.waiting, since: minAgo(2) };
    places.asked12 = { rank: URGENCY.waiting, since: minAgo(12) };
    places.idle = { rank: URGENCY.idle, since: minAgo(50) };
    places.failed = { rank: URGENCY.stopped, since: minAgo(90) };
    const out = fleetOrder(keys, noParent, (k) => places[k]);
    expect(out.slice(0, 3)).toEqual(["asked12", "asked2", "failed"]);
    expect(out.indexOf("asked2")).toBeLessThan(Math.min(...keys.filter((k) => k.startsWith("work")).map((k) => out.indexOf(k))));
    expect(out[out.length - 1]).toBe("idle");
  });

  it("orders the seven groups: waiting, stopped, to check, working, waiting to start, idle, finished", () => {
    const ranks = ["finished", "idle", "starting", "working", "check", "stopped", "waiting"] as const;
    const out = fleetOrder([...ranks], noParent, (k) => ({ rank: URGENCY[k as keyof typeof URGENCY], since: 1 }));
    expect(out).toEqual([...ranks].reverse());
  });

  it("a family is one block, ranked by its most urgent member (a stopped worker lifts its lead)", () => {
    const parent: Record<string, string> = { w1: "lead", w2: "lead" };
    const places: Record<string, Place> = {
      a: { rank: URGENCY.waiting, since: minAgo(5) },
      lead: { rank: URGENCY.working, since: minAgo(1) },
      w1: { rank: URGENCY.working, since: minAgo(1) },
      w2: { rank: URGENCY.stopped, since: minAgo(14) },
      b: { rank: URGENCY.working, since: minAgo(3) },
    };
    expect(fleetOrder(["b", "lead", "w1", "w2", "a"], (k) => parent[k], (k) => places[k])).toEqual(["a", "lead", "w1", "w2", "b"]);
  });

  it("an unknown since keeps its drag place after the known ones; a window ranks as idle", () => {
    const places: Record<string, Place> = { a: { rank: 5, since: null }, b: { rank: 5, since: minAgo(3) } };
    expect(fleetOrder(["\u0000chat", "a", "b"], noParent, (k) => places[k])).toEqual(["b", "\u0000chat", "a"]);
  });

  it("hands the same array back when nothing moves", () => {
    const keys = ["a", "b"];
    expect(fleetOrder(keys, noParent, () => ({ rank: 3, since: 1 }))).toBe(keys);
  });
});

describe("By name / By project", () => {
  const names: Record<string, string> = { a: "zeta", b: "Alpha", c: "beta-2", d: "beta-10", lead: "mid", w: "aaa" };
  const proj: Record<string, string> = { a: "api", b: "web", c: "api", d: "web", lead: "api", w: "api" };
  it("sorts by name, numbers as numbers, families filed under their lead", () => {
    expect(namedOrder(["a", "b", "c", "d", "lead", "w"], (k) => (k === "w" ? "lead" : undefined), (k) => names[k])).toEqual([
      "b",
      "c",
      "d",
      "lead",
      "w",
      "a",
    ]);
  });
  it("sorts by project, then by name", () => {
    expect(namedOrder(["a", "b", "c", "d"], noParent, (k) => names[k], (k) => proj[k])).toEqual(["c", "a", "b", "d"]);
  });
});

describe("fleetStep: calm", () => {
  function sim(keys: string[], places: Record<string, Place>) {
    let state: FleetState | null = null;
    let now = NOW;
    const frozen = { on: false };
    const step = () => {
      const r = fleetStep(state, { keys, parentOf: noParent, place: (k) => places[k], frozen: frozen.on, now });
      state = r.state;
      return r;
    };
    return { step, frozen, advance: (ms: number) => (now += ms) };
  }
  const work = (m = 1): Place => ({ rank: URGENCY.working, since: minAgo(m) });
  const ask = (m: number): Place => ({ rank: URGENCY.waiting, since: minAgo(m) });

  it("a session that starts asking moves up within a second", () => {
    const places = { a: work(), b: work(), c: work() };
    const s = sim(["a", "b", "c"], places);
    expect(s.step().keys).toEqual(["a", "b", "c"]);
    (places as Record<string, Place>).c = ask(0);
    const r = s.step();
    expect(r.keys).toEqual(["a", "b", "c"]); // the settle window opens
    expect(r.wakeAt! - NOW).toBe(FLEET_SETTLE_MS);
    expect(FLEET_SETTLE_MS).toBeLessThan(1000);
    s.advance(FLEET_SETTLE_MS);
    expect(s.step().keys).toEqual(["c", "a", "b"]);
  });

  it("but not while the pointer is over the list (or a drag, or typing): it lands when that ends", () => {
    const places: Record<string, Place> = { a: work(), b: work(), c: work() };
    const s = sim(["a", "b", "c"], places);
    s.step();
    s.frozen.on = true;
    places.c = ask(0);
    s.step();
    s.advance(5_000);
    const held = s.step();
    expect(held.keys).toEqual(["a", "b", "c"]);
    expect(held.wakeAt).toBeNull(); // nothing to wake for while frozen
    s.frozen.on = false;
    expect(s.step().keys).toEqual(["c", "a", "b"]);
  });

  it("a burst folds into one move; a flip back inside the window moves nothing", () => {
    const places: Record<string, Place> = { a: work(), b: work() };
    const s = sim(["a", "b"], places);
    s.step();
    places.b = ask(0);
    s.step();
    s.advance(100);
    places.b = work();
    s.step();
    s.advance(FLEET_SETTLE_MS);
    expect(s.step().keys).toEqual(["a", "b"]);
  });

  it("a row that stops needing you keeps its place for the leave grace", () => {
    const places: Record<string, Place> = { a: work(), b: ask(5) };
    const s = sim(["a", "b"], places);
    expect(s.step().keys).toEqual(["b", "a"]);
    places.b = work(0);
    s.step();
    s.advance(FLEET_SETTLE_MS + 10);
    expect(s.step().keys).toEqual(["b", "a"]);
    s.advance(LEAVE_GRACE_MS);
    s.step();
    s.advance(FLEET_SETTLE_MS);
    expect(s.step().keys).toEqual(["a", "b"]);
  });

  it("rows that arrive after an empty first render (the page loading) are sorted as they are, not as new", () => {
    const places: Record<string, Place> = {
      w: work(),
      idle: { rank: URGENCY.idle, since: minAgo(30) },
      lim: { rank: URGENCY.starting, since: minAgo(20) },
    };
    const keys: string[] = [];
    const s = sim(keys, places);
    expect(s.step().keys).toEqual([]);
    keys.push("idle", "lim", "w");
    // No new-row grace for a whole rail that just appeared: working, then
    // waiting to start, then idle, at once.
    expect(s.step().keys).toEqual(["w", "lim", "idle"]);
  });

  it("a new row is placed at once, no lower than working for the new-row grace", () => {
    const places: Record<string, Place> = { a: work(), b: { rank: URGENCY.idle, since: minAgo(9) } };
    const keys = ["a", "b"];
    const s = sim(keys, places);
    expect(s.step().keys).toEqual(["a", "b"]);
    keys.unshift("n");
    places.n = { rank: URGENCY.idle, since: minAgo(0) };
    expect(s.step().keys).toEqual(["a", "n", "b"]);
    s.advance(NEW_GRACE_MS);
    s.step();
    s.advance(FLEET_SETTLE_MS);
    expect(s.step().keys).toEqual(["a", "b", "n"]);
  });

  it("a row that arrives while the list holds still waits at the end, then takes its place", () => {
    const places: Record<string, Place> = { a: work(), b: { rank: URGENCY.idle, since: minAgo(9) } };
    const keys = ["a", "b"];
    const s = sim(keys, places);
    expect(s.step().keys).toEqual(["a", "b"]);
    s.frozen.on = true;
    keys.unshift("n");
    places.n = ask(0);
    // Under the pointer nothing is pushed down: the new row is last.
    expect(s.step().keys).toEqual(["a", "b", "n"]);
    s.advance(5_000);
    expect(s.step().keys).toEqual(["a", "b", "n"]);
    s.frozen.on = false;
    s.step();
    s.advance(FLEET_SETTLE_MS);
    expect(s.step().keys).toEqual(["n", "a", "b"]);
  });
});

// --- The real Sidebar -----------------------------------------------------------------

const inst = (title: string, extra: Partial<Instance> & { urgency?: number; since?: number } = {}) =>
  ({ title, status: "running", activity: "working", stage: "agent", branch: "", ...extra }) as Instance;

function renderRail(list: Instance[], cards: ServerCard[]) {
  Object.assign(useUi.getInitialState(), useUi.getState());
  queryClient.setQueryData<Instance[]>(["instances"], list);
  queryClient.setQueryData(["setup"], {
    steps: [{ id: "repo", done: true, at: null }],
    summary: { done: 3, total: 5, required_done: true, complete: true, next: "" },
  });
  queryClient.setQueryData(["devices"], { devices: [], self: null });
  queryClient.setQueryData(ONE_LIST_KEY, { count: cards.length, counts: {}, groups: [], head: "", parts: "", cards });
  // The places the Sidebar publishes in an effect (which a server render
  // never runs): the same placeOf over the same list.
  const byCard = cardsByRow(cards);
  useRowPlaces.setState({ places: new Map(list.map((i) => [i.title, placeOf(i, byCard.get(i.title), true)])) });
  Object.assign(useRowPlaces.getInitialState(), useRowPlaces.getState());
  const html = renderToStaticMarkup(
    createElement(QueryClientProvider, { client: queryClient }, createElement(Sidebar, { onOpenChat() {} }))
  );
  return html
    .split(/(?=<li class="inst)/)
    .slice(1)
    .map((h) => ({ title: h.match(/data-title="([^"]+)"/)![1], html: h }));
}

describe("the Sidebar, by default, is the fleet view", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    // Nothing saved: the default. A drag order that says the opposite.
    useUi.setState({ railSort: "fleet", order: [], filter: "", hidden: new Set() });
  });

  it("fifteen sessions: the 12-minute ask first, then the 2-minute one, then the working rows; times only where they belong", () => {
    try {
      const list: Instance[] = [];
      for (let i = 0; i < 12; i++) list.push(inst("work" + i, { urgency: 3, since: minAgo(i + 1) }));
      list.push(inst("asked2", { activity: "clarify", urgency: 0, since: minAgo(2) }));
      list.push(inst("idle1", { activity: "idle", urgency: 5, since: minAgo(40) }));
      list.push(inst("asked12", { activity: "clarify", urgency: 0, since: minAgo(12) }));
      useUi.setState({ order: list.map((i) => i.title) });
      const rows = renderRail(list, [card("asked2", "blocked", minAgo(2)), card("asked12", "blocked", minAgo(12))]);
      const titles = rows.map((r) => r.title);
      expect(titles.slice(0, 2)).toEqual(["asked12", "asked2"]);
      for (let i = 0; i < 12; i++) expect(titles.indexOf("work" + i)).toBeGreaterThan(1);
      const at = (t: string) => rows.find((r) => r.title === t)!.html;
      expect(at("asked12")).toContain('class="row-since"');
      expect(at("asked12")).toMatch(/>12 min<\/span>/);
      expect(at("asked2")).toMatch(/>2 min<\/span>/);
      expect(at("asked12")).toMatch(/aria-label="[^"]*waiting 12 minutes/);
      // No working row shows a time.
      for (let i = 0; i < 12; i++) expect(at("work" + i)).not.toContain("row-since");
    } finally {
      vi.useRealTimers();
    }
  });

  it("a saved 0.24 Manual keeps the drag order exactly", () => {
    try {
      const list = [inst("a"), inst("b", { activity: "clarify", urgency: 0, since: minAgo(9) }), inst("c")];
      useUi.setState({ railSort: "manual", order: ["a", "b", "c"] });
      const rows = renderRail(list, [card("b", "blocked", minAgo(9))]);
      expect(rows.map((r) => r.title)).toEqual(["a", "b", "c"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("By name orders by the name the row shows", () => {
    try {
      const list = [inst("zed"), inst("alpha", { activity: "clarify", urgency: 0, since: minAgo(9) }), inst("mid")];
      useUi.setState({ railSort: "name", order: ["zed", "alpha", "mid"] });
      const rows = renderRail(list, [card("alpha", "blocked", minAgo(9))]);
      expect(rows.map((r) => r.title)).toEqual(["alpha", "mid", "zed"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("freezes on hover, a drag, keyboard focus and typing; Auto's panes read the urgent order", () => {
    const SB = normCode("components/sidebar/Sidebar.tsx");
    // …and a moment after the pointer or the keyboard leaves (LIST_HOLD_MS);
    // while rows are picked too (judge 5 daily 9).
    expect(has(SB, "const listHeld = useHeldFlag(overList || keysInList || !!dragging || selecting, LIST_HOLD_MS);")).toBe(true);
    expect(has(SB, "frozen: listHeld || typing")).toBe(true);
    expect(LIST_HOLD_MS).toBeGreaterThanOrEqual(1000);
    expect(has(SB, "useUi.getState().setUrgentOrder(JSON.parse(urgentSig));")).toBe(true);
    // Auto's urgent order ranks each session by its own place, not its family's.
    expect(has(SB, "fleetOrder(\n      fleet.keys.filter((k) => !instByTitle.get(k)?.device),\n      () => undefined,")).toBe(true);
    const GRID = normCode("components/grid/TerminalGrid.tsx");
    expect(has(GRID, "urgent: ui.urgentOrder")).toBe(true);
  });
});
