/** MindFlock MCP families on the rail (SPEC "Rail"): the visual nesting, the
 * placement of a freshly spawned worker under its parent, and the wording of
 * the worker status line, the orchestrator's roll-up and its waiting / wrap-up
 * chip.
 *
 * The invariant that matters most is the one nesting must NOT touch: rail
 * order. Alt+N, Ctrl+Tab, the notification "[N]" and drag-and-drop all run
 * off the order the Sidebar renders and publishes as railOrder — nesting is
 * paint on top of it. The Sidebar block below renders the real component and
 * pins that the numbers and the row sequence are identical with and without
 * a family. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClientProvider } from "@tanstack/react-query";
import { describe, it, expect, beforeEach, vi } from "vitest";
import type { Instance } from "../api/types";
import {
  NEST_MAX,
  keepFamiliesTogether,
  movedRailOrder,
  orderWithAfter,
  orderedKeys,
  placeNewWorkers,
  railNesting,
} from "../components/sidebar/ordering";
import {
  childrenByParent,
  currentReport,
  inFamily,
  parentChip,
  rollup,
  workerLine,
  workerOf,
  workerState,
  type FamilyRow,
} from "../lib/agentMessages";
import { Sidebar } from "../components/sidebar/Sidebar";
import { queryClient } from "../state/queries";
import { useUi } from "../state/store";
import { useFamilyOpen } from "../lib/familyFold";

// Server-rendering the real Sidebar in the node environment: every external
// store reads its CLIENT snapshot — the rows' terminal / Map-seen stores have
// no server one (the mock), and zustand's would be its initial state rather
// than the order a test sets (zustand is a prebuilt dependency the mock can't
// reach, so renderRail copies the live state over the initial one). The
// instances poll also asks whether the page is hidden.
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

const rows = (spec: Array<[string, string?]>) => spec.map(([key, parent]) => ({ key, parent }));

describe("railNesting: visual only, adjacency only", () => {
  it("nests a parent's workers that directly follow it", () => {
    const n = railNesting(rows([["api"], ["b", "api"], ["s", "api"], ["u", "api"], ["web"]]));
    expect(n.map((x) => x.depth)).toEqual([0, 1, 1, 1, 0]);
    // The parent drops a connector into its first worker; each worker but the
    // last continues it (├), the last closes it (└).
    expect(n[0].stem).toBe(true);
    expect(n.map((x) => x.more)).toEqual([false, true, true, false, false]);
    expect(n[4]).toEqual({ depth: 0, more: false, guides: [], stem: false });
  });

  it("leaves a worker flat when something else sits between it and its family", () => {
    // A worker dragged below an unrelated session — or a window row, which
    // has no parent — is not drawn under its orchestrator.
    const n = railNesting(rows([["api"], ["b", "api"], ["web"], ["u", "api"]]));
    expect(n.map((x) => x.depth)).toEqual([0, 1, 0, 0]);
    expect(n[1].more).toBe(false);
    const w = railNesting(rows([["api"], ["\u0000assistant"], ["b", "api"]]));
    expect(w.map((x) => x.depth)).toEqual([0, 0, 0]);
    expect(w[0].stem).toBe(false);
  });

  it("never nests a worker that sits ABOVE its parent", () => {
    const n = railNesting(rows([["b", "api"], ["api"]]));
    expect(n.map((x) => x.depth)).toEqual([0, 0]);
  });

  it("keeps an ancestor's guide running past a nested subtree", () => {
    // api ─┬ w1 ── g1 (w1's own worker)
    //      └ w2
    const n = railNesting(rows([["api"], ["w1", "api"], ["g1", "w1"], ["w2", "api"]]));
    expect(n.map((x) => x.depth)).toEqual([0, 1, 2, 1]);
    expect(n[1]).toMatchObject({ more: true, stem: true });
    // g1 is the last at its level, but w1's line (level 1) passes through it
    // on the way down to w2.
    expect(n[2].more).toBe(false);
    expect(n[2].guides[1]).toBe(true);
    expect(n[3].more).toBe(false);
  });

  it("stops indenting past NEST_MAX", () => {
    const chain = rows([["a"], ["b", "a"], ["c", "b"], ["d", "c"], ["e", "d"]]);
    const n = railNesting(chain);
    expect(n.map((x) => x.depth)).toEqual([0, 1, 2, 3, 0]);
    expect(Math.max(...n.map((x) => x.depth))).toBe(NEST_MAX);
  });

  it("is a pure read: one entry per row, input untouched", () => {
    const input = rows([["api"], ["b", "api"], ["web"]]);
    const before = JSON.stringify(input);
    expect(railNesting(input)).toHaveLength(input.length);
    expect(JSON.stringify(input)).toBe(before);
    expect(railNesting([])).toEqual([]);
  });
});

describe("keepFamiliesTogether: a worker is never separated from its parent", () => {
  const parents = (spec: Record<string, string>) => (k: string) => spec[k];

  it("pulls a stranded worker up under its family, siblings in saved order", () => {
    const keys = ["web", "api", "w1", "copy", "copy2", "w2", "w3"];
    const out = keepFamiliesTogether(keys, parents({ w1: "api", w2: "api", w3: "api" }));
    expect(out).toEqual(["web", "api", "w1", "w2", "w3", "copy", "copy2"]);
  });

  it("carries a whole subtree, grandchildren included, and windows stay put", () => {
    const keys = ["api", "\u0000assistant", "g1", "w1", "web"];
    const out = keepFamiliesTogether(keys, parents({ w1: "api", g1: "w1" }));
    expect(out).toEqual(["api", "w1", "g1", "\u0000assistant", "web"]);
  });

  it("moves a family with its parent, even when a worker sits above it", () => {
    const out = keepFamiliesTogether(["w1", "web", "api"], parents({ w1: "api" }));
    expect(out).toEqual(["web", "api", "w1"]);
  });

  it("leaves a worker whose parent is absent where it is", () => {
    const keys = ["web", "w1", "other"];
    expect(keepFamiliesTogether(keys, parents({ w1: "gone" }))).toBe(keys);
  });

  it("returns the same array when every family is already together", () => {
    const keys = ["api", "w1", "w2", "web"];
    expect(keepFamiliesTogether(keys, parents({ w1: "api", w2: "api" }))).toBe(keys);
  });

  it("survives a parent cycle without dropping or duplicating a row", () => {
    const out = keepFamiliesTogether(["a", "x", "b", "c"], parents({ a: "b", b: "a", c: "a" }));
    expect([...out].sort()).toEqual(["a", "b", "c", "x"]);
    expect(out.indexOf("c")).toBe(out.indexOf("a") + 1);
  });
});

describe("placeNewWorkers: a spawned worker files under its parent", () => {
  const live = (spec: Array<[string, string?]>) => spec.map(([title, parent]) => ({ title, parent }));

  it("slots a never-seen worker after its parent's family, not at the bottom", () => {
    const saved = ["web", "api", "w1", "other"];
    const next = placeNewWorkers(saved, live([["web"], ["api"], ["w1", "api"], ["other"], ["w2", "api"]]));
    expect(next).toEqual(["web", "api", "w1", "w2", "other"]);
    // Without placement the rail would have filed it last.
    expect(orderedKeys(["web", "api", "w1", "other", "w2"], saved)).toEqual(["web", "api", "w1", "other", "w2"]);
  });

  it("keeps workers created together in the order the server lists them", () => {
    const next = placeNewWorkers(["api", "web"], live([["api"], ["web"], ["a", "api"], ["b", "api"], ["c", "api"]]));
    expect(next).toEqual(["api", "a", "b", "c", "web"]);
  });

  it("places a grandchild under a parent that is itself new", () => {
    const next = placeNewWorkers(["api", "web"], live([["api"], ["web"], ["g", "w"], ["w", "api"]]));
    expect(next).toEqual(["api", "w", "g", "web"]);
  });

  it("never moves a worker the order already holds — a drag owns it", () => {
    // w1 was dragged below web on purpose.
    const dragged = movedRailOrder({
      saved: ["api", "w1", "web"],
      live: ["api", "w1", "web"],
      drag: "w1",
      target: "web",
      before: false,
    });
    expect(dragged).toEqual(["api", "web", "w1"]);
    const again = placeNewWorkers(dragged, live([["api"], ["w1", "api"], ["web"]]));
    expect(again).toBe(dragged);
  });

  it("returns the saved order itself when there is nothing to place", () => {
    const saved = ["api", "web"];
    expect(placeNewWorkers(saved, live([["api"], ["web"], ["solo"]]))).toBe(saved);
    // An orphan (its parent isn't live) has nowhere to go.
    expect(placeNewWorkers(saved, live([["api"], ["web"], ["o", "gone"]]))).toBe(saved);
  });

  it("merges rather than replaces: a sleeping row's slot survives", () => {
    const saved = ["api", "laptop::x", "web"];
    const next = placeNewWorkers(saved, live([["api"], ["web"], ["w", "api"]]));
    expect(next).toEqual(["api", "w", "laptop::x", "web"]);
  });

  it("is orderWithAfter underneath (the duplicate-window placement)", () => {
    expect(orderWithAfter(["api", "web", "w"], "w", "api")).toEqual(["api", "w", "web"]);
  });
});

// --- Wording -------------------------------------------------------------------

const NOW = 1_800_000_000;
const row = (title: string, extra: Partial<FamilyRow> = {}): FamilyRow => ({ title, parent: "api", ...extra });
const report = (status: string, ts = NOW - 240, summary = "14 tests pass") => ({ id: "m", status, summary, ts });
const id = (t: string) => t;

describe("workerLine (the worker's rail status line)", () => {
  it("maps activity + last_report to the five phrases", () => {
    const line = (r: FamilyRow) => workerLine(r, { nested: true, parentName: "api", now: NOW });
    expect(line(row("w", { activity: "idle", last_report: report("done") }))).toMatchObject({
      text: "reported",
      cls: "rep-done",
      state: "done",
    });
    expect(line(row("w", { activity: "idle", last_report: report("blocked") })).text).toBe("blocked");
    expect(line(row("w", { activity: "idle", last_report: report("failed") })).cls).toBe("rep-blocked");
    expect(line(row("w", { activity: "clarify" }))).toMatchObject({ text: "? needs you · question", cls: "rep-ask" });
    expect(line(row("w", { activity: "working", activity_since: NOW - 360 })).text).toBe("working · 6m");
    expect(line(row("w", { activity: "idle" }))).toMatchObject({ text: "idle — no report", cls: "rep-idle" });
  });

  it("names the parent when the row isn't drawn under it", () => {
    const r = row("w", { activity: "idle", last_report: report("done") });
    expect(workerLine(r, { nested: false, parentName: "api", now: NOW }).text).toBe("from api · reported");
    expect(workerLine(r, { nested: true, parentName: "api", now: NOW }).text).toBe("reported");
  });

  it("puts the report summary in the tooltip", () => {
    const t = workerLine(row("w", { activity: "idle", last_report: report("done") }), {
      nested: true,
      parentName: "api",
      now: NOW,
    }).title;
    expect(t).toContain("Worker of “api”");
    expect(t).toContain("reported done 4m ago: 14 tests pass");
  });

  it("a prompt outranks a report; going back to work retires the report", () => {
    expect(workerState(row("w", { activity: "clarify", last_report: report("done") }), "clarify")).toBe("ask");
    // Its parent replied with more to do: busy SINCE the report → working.
    const back = row("w", { activity: "working", activity_since: NOW - 10, last_report: report("done", NOW - 60) });
    expect(currentReport(back, "working")).toBeNull();
    expect(workerState(back, "working")).toBe("working");
    // Working since BEFORE the report (the report came mid-turn) still counts.
    const mid = row("w", { activity: "working", activity_since: NOW - 120, last_report: report("done", NOW - 60) });
    expect(workerState(mid, "working")).toBe("done");
  });
});

describe("rollup (the orchestrator's sub-line), most urgent first", () => {
  const kids = (...acts: Array<[string, string?]>) =>
    acts.map(([activity, st], i) =>
      row("w" + i, { activity, activity_since: NOW - 60, last_report: st ? report(st, NOW - 30) : null })
    );
  const text = (k: FamilyRow[]) => rollup(k, id, undefined, NOW)!.parts.map((p) => p.text).join(" · ");

  it("reads the spec's four shapes", () => {
    expect(text(kids(["clarify"], ["idle", "done"], ["working"]))).toBe("1 needs you · 3 workers");
    expect(text(kids(["idle", "done"], ["idle", "done"], ["working"]))).toBe("2 of 3 reported");
    expect(text(kids(["idle", "done"], ["idle", "done"], ["idle", "done"]))).toBe("all 3 reported");
    expect(text(kids(["working"], ["working"], ["working"]))).toBe("3 working");
  });

  it("colours the urgent part gold and a full house green", () => {
    expect(rollup(kids(["clarify"], ["working"]), id, undefined, NOW)!.parts[0]).toEqual({
      text: "1 needs you",
      cls: "needs",
      open: "w0",
    });
    expect(rollup(kids(["idle", "done"]), id, undefined, NOW)!.parts.at(-1)!.cls).toBe("ok");
    expect(text(kids(["idle", "failed"], ["working"]))).toBe("1 failed · 1 of 2 reported");
  });

  it("names every worker in the tooltip and is null without workers", () => {
    const r = rollup(kids(["clarify"], ["idle", "done"]), id, undefined, NOW)!;
    expect(r.title).toContain("w0 — ? needs you · question");
    expect(r.title).toContain("w1 — reported");
    // A click opens the worker that needs you first (the Thread is gone).
    expect(r.title).toContain("Click to open w0");
    expect(r.first).toBe("w0");
    expect(rollup(kids(["idle", "done"], ["working"]), id, undefined, NOW)!.first).toBe("w0");
    expect(rollup([], id)).toBeNull();
  });
});

describe("parentChip: waiting / wrap up / normal", () => {
  const parent = (activity: string, status = "running") => ({ title: "api", activity, status });
  const done = row("a", { activity: "idle", last_report: report("done") });
  const busy = row("b", { activity: "working", activity_since: NOW - 60 });

  it("wrap up once every worker reported, while the parent is idle", () => {
    const c = parentChip(parent("idle"), [done, { ...done, title: "c" }], id)!;
    expect(c).toMatchObject({ kind: "wrap", label: "wrap up", cls: "wrapchip" });
    expect(c.title).toContain("you press Enter");
  });

  it("waiting while idle with a worker still out", () => {
    expect(parentChip(parent("idle"), [done, busy], id)).toMatchObject({
      kind: "waiting",
      label: "waiting",
      cls: "s-waiting",
    });
  });

  it("stays out of the way when the parent is busy, prompted or paused", () => {
    expect(parentChip(parent("working"), [done], id)).toBeNull();
    expect(parentChip(parent("clarify"), [done], id)).toBeNull();
    expect(parentChip(parent("idle", "paused"), [done], id)).toBeNull();
    expect(parentChip(parent("idle"), [], id)).toBeNull();
  });

  it("counts a blocked / failed report as reported (the wrap-up stops on it)", () => {
    const blocked = row("x", { activity: "idle", last_report: report("blocked") });
    expect(parentChip(parent("idle"), [done, blocked], id)!.kind).toBe("wrap");
  });
});

describe("childrenByParent / workerOf", () => {
  it("groups live local children under live parents only", () => {
    const m = childrenByParent([
      { title: "api" },
      { title: "w1", parent: "api" },
      { title: "w2", parent: "api" },
      { title: "orphan", parent: "gone" },
      { title: "self", parent: "self" },
      { title: "dev::r", parent: "api", device: "dev" },
    ]);
    expect([...m.keys()]).toEqual(["api"]);
    expect(m.get("api")!.map((r) => r.title)).toEqual(["w1", "w2"]);
  });

  it("phrases the bell's lineage suffix", () => {
    expect(workerOf("api", (t) => t.toUpperCase())).toBe("· worker of API");
    expect(workerOf(undefined, id)).toBe("");
  });
});

// --- The real Sidebar: nesting never renumbers -------------------------------------

const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, status: "running", activity: "idle", stage: "agent", branch: "", ...extra }) as Instance;

function renderRail(list: Instance[], devices: unknown[] = []) {
  Object.assign(useUi.getInitialState(), useUi.getState());
  Object.assign(useFamilyOpen.getInitialState(), useFamilyOpen.getState());
  queryClient.setQueryData<Instance[]>(["instances"], list);
  queryClient.setQueryData(["devices"], { devices, self: devices.length ? { device: "me", host: "me", os: "" } : null });
  const html = renderToStaticMarkup(
    createElement(QueryClientProvider, { client: queryClient }, createElement(Sidebar, { onOpenChat() {} }))
  );
  // One entry per rail row, with that row's own markup (up to the next row).
  const parts = html.split(/(?=<li class="inst)/).slice(1);
  return parts.map((h) => {
    const m = h.match(/^<li class="(inst[^"]*)" data-title="([^"]+)"/)!;
    return { cls: m[1], title: m[2], idx: h.match(/<span class="idx"[^>]*>(\d*)<\/span>/)![1], html: h };
  });
}

describe("inFamily: who gets the one-click answer strip", () => {
  it("is a worker, a parent, or a session created with a playbook", () => {
    expect(inFamily({}, true, 0)).toBe(true);
    expect(inFamily({}, false, 2)).toBe(true);
    expect(inFamily({ playbook: "split" }, false, 0)).toBe(true);
    expect(inFamily({ playbook: "" }, false, 0)).toBe(false);
    expect(inFamily({}, false, 0)).toBe(false);
  });
});

describe("Sidebar: families stay together and numbering follows the rendered order", () => {
  beforeEach(() => {
    // The drag order (a saved 0.24 "manual"): these pin families and
    // numbering, not the fleet order (the default since T-182: fleetOrder.test).
    useUi.setState({ railSort: "manual", order: ["web", "api", "w1", "other", "w2"], filter: "", hidden: new Set() });
    // Workers fold by default (lib/familyFold): these tests look at an OPEN family.
    useFamilyOpen.setState({ opened: new Set(["api"]), folded: new Set() });
  });

  it("folds a family the person folded: one parent row, its workers off the rail and its numbers", () => {
    // A team of four or fewer starts OPEN (SPEC §5.2.2, T-180); folding it is
    // the person's choice, kept per team.
    useFamilyOpen.setState({ opened: new Set(), folded: new Set(["api"]) });
    useUi.setState({ order: [] });
    const list = [
      inst("api", { activity: "working" }),
      inst("w1", { parent: "api", spawned: true, activity: "working" }),
      inst("w2", { parent: "api", spawned: true, activity: "clarify" }),
      inst("other"),
    ];
    const r = renderRail(list);
    // w2 is asking: no fold hides a row that needs you (pass-1 B3) — it is
    // pinned to the top WITH its family (pass-2 m4): its parent first, w2
    // nested under it, listed once — and the folded parent still counts it.
    expect(r.map((x) => [x.title, x.idx])).toEqual([
      ["api", "1"],
      ["w2", "2"],
      ["other", "3"],
    ]);
    expect(r[1].cls).toContain("nest-1");
    const api = r[0].html;
    expect(api).toMatch(/<button type="button" class="fold-kids" aria-expanded="false"[^>]*>.*data-icon="chev-r".*2 workers<\/button>/);
    // The parent carries the needs-you mark for its folded family.
    expect(api).toMatch(/<button type="button" class="fold-needs mf-chip mf-chip-sm mf-tone-attention"[^>]*>1 needs you<\/button>/);
    // Nobody asking: no mark.
    const calm = renderRail(list.map((i) => (i.title === "w2" ? { ...i, activity: "working" } : i)));
    expect(calm.map((x) => x.title)).toEqual(["api", "other"]);
    expect(calm[0].html).not.toContain("fold-needs");
    expect(calm[0].html).toContain("2 workers");
    // With no choice made, a team of two is open: its workers are on the rail.
    useFamilyOpen.setState({ opened: new Set(), folded: new Set() });
    const open = renderRail(list.map((i) => (i.title === "w2" ? { ...i, activity: "working" } : i)));
    expect(open.map((x) => x.title)).toEqual(["api", "w1", "w2", "other"]);
    // …and five or more start folded.
    const big = [inst("api", { activity: "working" }), ...[1, 2, 3, 4, 5].map((n) => inst("w" + n, { parent: "api", spawned: true, activity: "working" })), inst("other")];
    expect(renderRail(big).map((x) => x.title)).toEqual(["api", "other"]);
  });

  it("numbers the same rows in the same sequence with and without a family", () => {
    const family = [
      inst("web"),
      inst("api", { activity: "working" }),
      inst("w1", { parent: "api", spawned: true, last_report: { id: "m", status: "done", summary: "", ts: 1 } }),
      inst("w2", { parent: "api", spawned: true, activity: "working" }),
      inst("other"),
    ];
    useUi.setState({ order: ["web", "api", "w1", "w2", "other"] });
    const flat = family.map((i) => ({ ...i, parent: "", spawned: false }));
    const nested = renderRail(family);
    const plain = renderRail(flat);
    expect(nested.map((r) => [r.title, r.idx])).toEqual(plain.map((r) => [r.title, r.idx]));
    expect(nested.map((r) => r.idx)).toEqual(["1", "2", "3", "4", "5"]);
    expect(nested.find((r) => r.title === "w1")!.cls).toContain("nest-1");
    expect(nested.find((r) => r.title === "w2")!.cls).toContain("nest-1");
    expect(plain.some((r) => r.cls.includes("nest-"))).toBe(false);
  });

  it("never separates a worker from its parent, whatever the saved order says", () => {
    // w2 was dragged below "other" (or a duplicate was slotted in between):
    // it still draws, and numbers, directly under its family.
    const family = [
      inst("web"),
      inst("api", { activity: "working" }),
      inst("w1", { parent: "api", spawned: true }),
      inst("other"),
      inst("w2", { parent: "api", spawned: true, activity: "working" }),
    ];
    const nested = renderRail(family);
    expect(nested.map((r) => r.title)).toEqual(["web", "api", "w1", "w2", "other"]);
    expect(nested.map((r) => r.idx)).toEqual(["1", "2", "3", "4", "5"]);
    expect(nested.find((r) => r.title === "w2")!.cls).toContain("nest-1");
    expect(nested.find((r) => r.title === "other")!.cls).not.toContain("nest-");
  });

  it("makes only a blocked FAMILY row focusable (keys 1–9) and swaps the parent's chip", () => {
    useUi.setState({ order: [] });
    const rep = { id: "m", status: "done", summary: "ok", ts: 1 };
    const list = [
      inst("api", { activity: "idle" }),
      inst("w1", { parent: "api", spawned: true, last_report: rep }),
      inst("w2", { parent: "api", spawned: true, activity: "clarify" }),
      inst("loner", { activity: "clarify" }),
    ];
    const r = renderRail(list);
    const by = (t: string) => r.find((x) => x.title === t)!.html;
    expect(by("w2")).toContain('tabindex="0"');
    // A session outside any family whose pane is on screen: no strip, so no
    // Tab stop of its own (↑/↓ still reach it — tabindex -1).
    expect(by("loner")).toContain('tabindex="-1"');
    // A nested worker waiting on you: its chip and its answer strip say it,
    // so no "? needs you · question" third line (workspace sweep); the
    // name's tooltip keeps the words.
    expect(by("w2")).not.toContain("? needs you · question");
    expect(by("w2")).toContain("it is waiting on a prompt");
    expect(by("w1")).toContain("reported");
    // api idle with a worker out → the dashed "waiting" chip, and the roll-up.
    expect(by("api")).toContain('class="stagechip s-waiting"');
    expect(by("api")).toContain("1 needs you");
    const all = renderRail(list.map((i) => (i.title === "w2" ? { ...i, activity: "idle", last_report: rep } : i)));
    const api = all.find((x) => x.title === "api")!.html;
    expect(api).toMatch(/<button type="button" class="stagechip wrapchip"[^>]*>wrap up<\/button>/);
    expect(api).toContain("all 2 reported");
  });

  // The 1.0 row (SPEC §5.2): a worker's purpose is its line 2, under its
  // name, like every row's; the row moves one nest step right per level.
  it("draws a nested worker's purpose on its own line, under its name", () => {
    const list = [
      inst("api", { activity: "idle", purpose: "Split the dashboard" }),
      inst("w1", { parent: "api", spawned: true, purpose: "Draw the dashboard's usage charts" }),
    ];
    const r = renderRail(list);
    const w1 = r.find((x) => x.title === "w1")!;
    expect(w1.cls).toContain("nest-1");
    expect(w1.html).toMatch(/<div class="row-l2"><span class="lineage task-line"[^>]*>Draw the dashboard&#x27;s usage charts</);
  });

  it("gives a split orchestrator its answer strip before its first worker exists", () => {
    // E2E defect B: the first spawn_session prompt (and a whoami before it)
    // comes before any child — the strip was gated on "has children".
    useUi.setState({ order: [] });
    const list = [
      inst("orch", { activity: "clarify", playbook: "split" }),
      inst("plain", { activity: "clarify" }),
    ];
    const r = renderRail(list);
    const by = (t: string) => r.find((x) => x.title === t)!.html;
    expect(by("orch")).toContain('tabindex="0"');
    expect(by("plain")).toContain('tabindex="-1"');
  });

  it("gives any asking session whose pane is off screen its answer strip", () => {
    // View "1": only the most recent pane is drawn — the other's question is
    // nowhere on screen, so its row carries the buttons.
    useUi.setState({ order: [], viewMode: "1" as never, mru: ["shown"] });
    const list = [inst("shown", { activity: "clarify" }), inst("offscreen", { activity: "clarify" })];
    const r = renderRail(list);
    const by = (t: string) => r.find((x) => x.title === t)!.html;
    expect(by("offscreen")).toContain('tabindex="0"');
    useUi.setState({ viewMode: "auto" as never, mru: [] });
  });

  // Regression: the Mac showed the WSL box's workers as top-level rows. Its
  // rail reads that box's sessions through remote control, titled
  // "<device>::<title>", and a worker's parent arrived bare ("orch"), so no
  // row matched it — and placement only ever ran over local rows.
  it("nests another device's worker under its parent", () => {
    useUi.setState({ order: [] });
    const dev = { device: "wsl", host: "wsl", os: "linux", reachable: true, remote_control: true, connected: true };
    const remoteRow = (title: string, extra: Partial<Instance> = {}) =>
      inst("wsl::" + title, { device: "wsl", device_label: "wsl", display_title: title, ...extra } as Partial<Instance>);
    for (const parent of ["wsl::orch", "orch"]) {
      // Namespaced by the server, or bare from an older one: same rail.
      const list = [
        inst("orch"), // a LOCAL session of the same name must not adopt it
        remoteRow("orch"),
        remoteRow("other"),
        remoteRow("w1", { parent, spawned: true }),
      ];
      // Another device's family folds the same way as this one's (pass-1 M6).
      useFamilyOpen.setState({ opened: new Set(), folded: new Set(["wsl::orch"]) });
      const folded = renderRail(list, [dev]);
      expect(folded.filter((x) => x.title.startsWith("wsl::")).map((x) => x.title)).toEqual(["wsl::orch", "wsl::other"]);
      expect(folded.find((x) => x.title === "wsl::orch")!.html).toContain("1 worker");
      useFamilyOpen.setState({ opened: new Set(["wsl::orch"]), folded: new Set() });
      const r = renderRail(list, [dev]);
      const remote = r.filter((x) => x.title.startsWith("wsl::"));
      expect(remote.map((x) => x.title)).toEqual(["wsl::orch", "wsl::w1", "wsl::other"]);
      const w1 = remote[1];
      expect(w1.cls).toContain("nest-1");
      // The indent says whose worker it is: the subtitle stays its purpose
      // (pass-1 M5), not a "↳ orch" line.
      expect(w1.html).not.toContain("from orch");
      expect(r.find((x) => x.title === "orch")!.cls).not.toContain("nest-");
    }
  });

  it("groups by device only when rows come from two devices, each header a muted name and its count", () => {
    useUi.setState({ order: [], collapsedDevices: new Set() });
    const dev = { device: "laptop", host: "laptop", os: "linux", reachable: true, remote_control: true, connected: true };
    const remote = (title: string, extra: Partial<Instance> = {}) =>
      inst("laptop::" + title, { device: "laptop", device_label: "laptop", display_title: title, ...extra } as Partial<Instance>);
    const html = (list: Instance[]) => {
      Object.assign(useUi.getInitialState(), useUi.getState());
      queryClient.setQueryData<Instance[]>(["instances"], list);
      queryClient.setQueryData(["devices"], { devices: [dev], self: { device: "me", host: "rig", os: "" } });
      return renderToStaticMarkup(
        createElement(QueryClientProvider, { client: queryClient }, createElement(Sidebar, { onOpenChat() {} }))
      );
    };
    // Only this device has sessions: no headers, though another device exists.
    expect(html([inst("api"), inst("web")])).not.toContain('class="device-group');
    // Two devices: this one first, then the laptop with its gold needs-you count.
    const two = html([inst("api"), remote("docs"), remote("ask", { activity: "clarify" })]);
    // "This device", then the other's host exactly as it reports it (never
    // re-cased, pass-2 m6); each with "N · M need you" in words (pass-1 M7).
    const self = two.indexOf('<span class="dev-name">This computer (rig)</span>');
    const lap = two.indexOf('<span class="dev-name">laptop</span>');
    expect(self).toBeGreaterThan(-1);
    expect(lap).toBeGreaterThan(self);
    // Its count is the way to Needs you for that computer while one waits (S19).
    expect(two.slice(lap)).toMatch(/class="dev-counts dev-count-jump" title="1 needs you[^"]*"[^>]*><span class="dev-count">2<\/span><\/button>/);
    expect(two).toContain('aria-label="laptop, 2 sessions"');
    // SPEC §5.2: a group label is a muted name and its session count — no
    // needs-you pill (the rows' icons say it; Needs you holds the list).
    expect(two).not.toContain("dev-needs");
  });

  it("renders a never-seen worker under its parent on first paint", () => {
    useUi.setState({ order: ["web", "api", "other"] });
    const list = [inst("web"), inst("api"), inst("other"), inst("w9", { parent: "api", spawned: true })];
    const r = renderRail(list);
    expect(r.map((x) => x.title)).toEqual(["web", "api", "w9", "other"]);
    expect(r.map((x) => x.idx)).toEqual(["1", "2", "3", "4"]);
    expect(r[2].cls).toContain("nest-1");
  });
});

describe("each count on a lead's row opens its own worker", () => {
  // "1 failed" opened the worker that was asking permission (the line's
  // first), not the failed one; and it was clipped to "1 fai".
  it("the failed count names the failed worker", () => {
    const k = [
      row("worker-ui", { activity: "working", activity_since: NOW - 60 }),
      row("worker-api", { activity: "idle", activity_since: NOW - 60, last_report: report("failed", NOW - 30) }),
      row("worker-charts", { activity: "clarify", activity_since: NOW - 60 }),
    ];
    const r = rollup(k, id, undefined, NOW)!;
    expect(r.first).toBe("worker-charts");
    expect(r.parts.find((p) => p.text === "1 needs you")!.open).toBe("worker-charts");
    expect(r.parts.find((p) => p.text === "1 failed")!.open).toBe("worker-api");
  });
  it("the row gives that count its own click, and the counts wrap", async () => {
    const { code, SOURCES } = await import("./sourceText");
    const rowSrc = code("components/sidebar/SidebarRow.tsx");
    expect(rowSrc).toContain('const own = tone && p.open && p.open !== roll.first ? p.open : "";');
    expect(rowSrc).toContain('"aria-label": p.text + " — open " + nameOf(own),');
    expect(rowSrc).toContain("onClick: (e: React.MouseEvent) => act(() => selectSession(own), e),");
    const css = SOURCES["components/sidebar/SidebarRow.css"];
    const rule = css.slice(css.indexOf("\n.inst .lineage.workers {\n  display: flex;"));
    expect(rule.slice(0, 200)).toContain("flex-wrap: wrap;");
    expect(rule.slice(0, 200)).toContain("overflow: visible;");
  });
});
