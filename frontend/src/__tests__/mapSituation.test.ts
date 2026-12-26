/** When the Map shows up by itself (lib/mapSituation; the owner, 2026-12-15:
 * "make the map pop up in like a merge situation so it is more natural and
 * doesnt have to be selected"). The Map ARRIVES — it never takes over: one
 * pure rule picks the situation, the pane only adds the tab (a dot, a
 * tooltip saying why), and a click opens it framed on what matters. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
});

const { mapSituation, mapSituations, arrivedTitle, dismissMapSituation, dismissedFor } = await import("../lib/mapSituation");
const { headerItems } = await import("../lib/paneHeader");

const base = { git: true, seenAt: 1000 };

describe("mapSituation: arrives, framed on what matters, leaves when over", () => {
  it("nothing to show: no Map (plain changed files never bring it)", () => {
    expect(mapSituation(base)).toBeNull();
    expect(mapSituation({ ...base, redzone: { zones: 3, breaches: 0, last_block_ts: null } })).toBeNull();
    // Not a git session: never.
    expect(mapSituation({ ...base, git: false, merge_state: { number: 7, state: "dirty" } })).toBeNull();
  });

  it("1. merge trouble: a PR with conflicts, or a shared branch behind", () => {
    const s = mapSituation({ ...base, merge_state: { number: 7, state: "dirty" } });
    expect(s).toMatchObject({ kind: "merge", key: "merge:7", focus: { section: "changed" } });
    expect(s!.why).toContain("conflicts");
    // A clean PR: over.
    expect(mapSituation({ ...base, merge_state: { number: 7, state: "clean" } })).toBeNull();
    const b = mapSituation({ ...base, shared_branch: true, behind: 3 });
    expect(b).toMatchObject({ kind: "merge", key: "behind" });
    expect(b!.why).toContain("3 commits");
    expect(mapSituation({ ...base, shared_branch: false, behind: 3 })).toBeNull();
  });

  it("4. a rule was hit: framed on the breaches, the scope or the zones", () => {
    expect(mapSituation({ ...base, redzone: { breaches: 2 } })).toMatchObject({ kind: "rule", focus: { section: "breaches" } });
    expect(mapSituation({ ...base, redzone: { last_block_ts: 2000 } })).toMatchObject({
      kind: "rule",
      key: "block:2000",
      focus: { section: "zones" },
    });
    expect(mapSituation({ ...base, redzone: { last_block_ts: 2000, mode: "green" } })!.focus).toEqual({ section: "scope" });
    // Looked at since (the Map was seen after the block): over.
    expect(mapSituation({ ...base, seenAt: 3000, redzone: { last_block_ts: 2000 } })).toBeNull();
  });

  it("5. a plan to approve: framed on the plan; over once it is approved", () => {
    const p = mapSituation({ ...base, redzone: { plan_pending: 4 } });
    expect(p).toMatchObject({ kind: "plan", key: "plan", focus: { section: "plan" } });
    expect(p!.why).toContain("4 files");
    expect(mapSituation({ ...base, redzone: { plan_pending: 0 } })).toBeNull();
  });

  it("the most urgent first: merge, then a rule, then a plan", () => {
    const all = { ...base, merge_state: { number: 1, state: "dirty" }, redzone: { breaches: 1, plan_pending: 2 } };
    expect(mapSituations(all).map((s) => s.kind)).toEqual(["merge", "rule", "plan"]);
    expect(mapSituation(all)!.kind).toBe("merge");
  });

  it("dismissed stays dismissed for that situation; the next one still arrives", () => {
    const all = { ...base, merge_state: { number: 1, state: "dirty" }, redzone: { plan_pending: 2 } };
    expect(mapSituation({ ...all, dismissed: ["merge:1"] })!.kind).toBe("plan");
    expect(mapSituation({ ...all, dismissed: ["merge:1", "plan"] })).toBeNull();
    // A NEW block is a new situation.
    expect(mapSituation({ ...base, redzone: { last_block_ts: 5000 }, dismissed: ["block:2000"] })!.key).toBe("block:5000");
  });

  it("the dismissed set is per session and survives a reload", () => {
    dismissMapSituation("api", "merge:1");
    expect(dismissedFor("api")).toEqual(["merge:1"]);
    expect(dismissedFor("other")).toEqual([]);
    expect(JSON.parse(storage.get("mf_map_dismissed")!)).toEqual({ api: ["merge:1"] });
  });

  it("the tooltip says why it is there and that it leaves", () => {
    const s = mapSituation({ ...base, redzone: { plan_pending: 1 } })!;
    expect(arrivedTitle(s)).toBe("Map — the agent's plan names 1 file — see them before you say Go. It came by itself and leaves when this is over; × hides it.");
  });
});

describe("the header: an arrival adds the tab, a saved choice is untouched", () => {
  const ctx = { active: "agent", sharedFolder: false, git: true, thread: false, calm: false, queueBusy: false, ftBusy: false };
  it("arrived → the tab shows on a default header; gone → it leaves", () => {
    expect(headerItems(null, { ...ctx, mapArrived: true }).tabs).toContain("map");
    expect(headerItems(null, { ...ctx, mapArrived: false }).tabs).not.toContain("map");
  });
  it("a customized header with Map always on keeps it, arrival or not", () => {
    const on = { order: ["agent", "map"], hidden: [] };
    expect(headerItems(on, ctx).tabs).toContain("map");
    expect(headerItems(on, { ...ctx, mapArrived: true }).tabs.filter((t) => t === "map")).toHaveLength(1);
  });
});

describe("it never takes over", () => {
  const pane = code("components/grid/Pane.tsx");
  it("arriving never switches the tab or moves focus: only a click opens it", () => {
    const at = pane.indexOf("const arrived = mapSituation({");
    const decl = pane.slice(at, pane.indexOf("});", at));
    expect(decl).not.toMatch(/showTab|setTab|openMap|focus\(/);
    // openMap(arrived.focus) appears once, inside the tab's onClick.
    const uses = pane.split("openMap(title, arrived.focus)").length - 1;
    expect(uses).toBe(1);
    const click = pane.indexOf("onClick: () => {", pane.indexOf("situation: arrived ? arrived.kind : undefined,"));
    expect(pane.slice(click, click + 300)).toContain("useUi.getState().openMap(title, arrived.focus)");
    // No effect reacts to an arrival.
    expect(pane).not.toMatch(/useEffect\([^)]*\[[^\]]*arrived/);
  });
  it("its ✕ dismisses that situation only", () => {
    expect(pane).toContain("dismissMapSituation(title, arrived.key);");
    expect(pane).toContain('className="map-arrived-x"');
  });
  it("the Map tour runs only when asked for (its Guide button), and goes when the Map leaves the screen", () => {
    const tab = code("components/grid/CodeMapTab.tsx");
    expect(tab).not.toContain("tourSeen");
    expect(tab).toMatch(/if \(!active && tour\) \{\s*setTour\(false\);/);
    expect(tab).toContain("(tour ? closeTour() : openTour())");
  });
  it("still reachable without the tab: ⋯ → Map, the palette", () => {
    expect(code("lib/sessionMenu.ts")).toContain('!tabs.has("map") && fromTable("map")');
    expect(code("components/palette/CommandPalette.tsx")).toContain('if (id === "map")');
  });
});
