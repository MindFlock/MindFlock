/** The rail's section shaping (components/sidebar/railPin) — pass-1 B3, M6,
 * M7: what needs you first, quiet rows folded on a long list, the same
 * worker fold on every device — and the rule over all of it: no fold ever
 * hides a session that needs the person. Plus the Tools fold's helpers and
 * the Sidebar wiring that uses both. */

import { describe, expect, it } from "vitest";
import {
  NONE_FOLDED,
  QUIET_FOLD_MIN_QUIET,
  QUIET_FOLD_MIN_ROWS,
  RECENT_START_MS,
  deviceCounts,
  deviceTitle,
  familyMarksOf,
  foldFamilies,
  foldQuiet,
  pinNeedsYou,
  quietText,
  remoteKids,
  startedRecently,
  type PinEntry,
} from "../components/sidebar/railPin";
import { drawnBars, toolsNames } from "../components/sidebar/ToolsFold";
import { GAUGE_BARS, defaultHiddenBars } from "../components/sidebar/barDefs";
import { code } from "./sourceText";
import { COUNTED_KINDS, countsAsNeedsYou } from "../lib/needsYou";

type E = PinEntry & { quiet?: boolean };
const row = (key: string, extra: Partial<NonNullable<PinEntry["inst"]>> = {}, quiet = false): E => ({
  key,
  inst: { title: key, ...extra },
  quiet,
});
const NONE = new Set<string>();
const keys = (l: readonly PinEntry[]) => l.map((e) => e.key);

describe("pinNeedsYou", () => {
  it("lifts the rows that need you to the top, each part in rail order", () => {
    const list = [row("a"), row("b"), row("c"), row("d")];
    const { pinned, rest } = pinNeedsYou(list, new Set(["d", "b"]));
    expect(keys(pinned)).toEqual(["b", "d"]);
    expect(keys(rest)).toEqual(["a", "c"]);
  });

  it("never pins a window (no inst)", () => {
    const { pinned } = pinNeedsYou([{ key: "win" }], new Set(["win"]));
    expect(pinned).toEqual([]);
  });

  // pass-2 m4: worker-charts was listed twice — a loose "↳ orchestrator" row
  // at the top AND counted in orchestrator's fold further down.
  it("lifts a worker that needs you WITH its parent, the worker right under it", () => {
    // A folded family: the fold left only the asking worker in the list,
    // before its parent in rail order.
    const list = [row("billing"), row("charts", { parent: "orch" }), row("api"), row("orch"), row("i18n")];
    const { pinned, rest } = pinNeedsYou(list, new Set(["billing", "charts"]));
    expect(keys(pinned)).toEqual(["billing", "orch", "charts"]);
    expect(keys(rest)).toEqual(["api", "i18n"]);
  });

  it("an open family comes whole, so no sibling is left cut off from its parent", () => {
    const list = [row("orch"), row("ui", { parent: "orch" }), row("a"), row("charts", { parent: "orch" }), row("api", { parent: "orch" })];
    const { pinned, rest } = pinNeedsYou(list, new Set(["charts"]));
    expect(keys(pinned)).toEqual(["orch", "ui", "charts", "api"]);
    expect(keys(rest)).toEqual(["a"]);
  });

  it("lifts every ancestor in the section, and keeps families in the rail order of their first row", () => {
    const list = [
      row("x"),
      row("gw", { parent: "w" }),
      row("w", { parent: "top" }),
      row("top"),
      row("solo"),
    ];
    const { pinned, rest } = pinNeedsYou(list, new Set(["solo", "gw"]));
    expect(keys(pinned)).toEqual(["top", "w", "gw", "solo"]);
    expect(keys(rest)).toEqual(["x"]);
  });

  it("a parent on another section (not in the list) lifts nothing more; a cycle can't loop", () => {
    expect(keys(pinNeedsYou([row("a"), row("w", { parent: "elsewhere" })], new Set(["w"])).pinned)).toEqual(["w"]);
    const cyc = [row("p", { parent: "q" }), row("q", { parent: "p" }), row("z")];
    const r = pinNeedsYou(cyc, new Set(["p"]));
    expect(keys(r.pinned).sort()).toEqual(["p", "q"]);
    expect(keys(r.rest)).toEqual(["z"]);
  });

  it("a needs-you row is always pinned (must not break)", () => {
    const list = [row("orch"), row("charts", { parent: "orch" }), row("ui", { parent: "charts" })];
    for (const k of ["orch", "charts", "ui"]) expect(keys(pinNeedsYou(list, new Set([k])).pinned)).toContain(k);
  });
});

describe("foldQuiet", () => {
  const long = (n: number, quiet: number) =>
    Array.from({ length: n }, (_, i) => row("r" + i, {}, i >= n - quiet));
  const opts = (extra: Partial<Parameters<typeof foldQuiet<E>>[1]> = {}) => ({
    isQuiet: (e: E) => !!e.quiet,
    needs: NONE,
    open: false,
    parents: NONE,
    ...extra,
  });

  it("leaves a short list alone", () => {
    const list = long(QUIET_FOLD_MIN_ROWS - 1, 5);
    expect(foldQuiet(list, opts())).toEqual({ list, quiet: 0, folded: new Set() });
  });

  it("does not fold fewer than the minimum quiet rows", () => {
    const list = long(12, QUIET_FOLD_MIN_QUIET - 1);
    expect(foldQuiet(list, opts()).quiet).toBe(0);
  });

  it("folds the quiet rows of a long list and counts them", () => {
    const list = long(12, 4);
    const r = foldQuiet(list, opts());
    expect(r.quiet).toBe(4);
    expect(keys(r.list)).toEqual(keys(list.slice(0, 8)));
  });

  it("keeps the rows in place when the person opened the fold", () => {
    const list = long(12, 4);
    const r = foldQuiet(list, opts({ open: true }));
    expect(r.quiet).toBe(4);
    expect(r.list).toBe(list);
  });

  it("MUST NOT BREAK: never folds a row that needs you, the focused row, a run member or a family", () => {
    const list = [
      ...long(8, 0),
      row("lit", {}, true),
      row("here", {}, true),
      row("member", { run: "r1" }, true),
      row("worker", { parent: "orch" }, true),
      row("orch", {}, true),
      row("q1", {}, true),
      row("q2", {}, true),
      row("q3", {}, true),
    ];
    const r = foldQuiet(list, opts({ needs: new Set(["lit"]), focused: "here", parents: new Set(["orch"]) }));
    expect(r.quiet).toBe(3);
    for (const k of ["lit", "here", "member", "worker", "orch"]) expect(keys(r.list), k).toContain(k);
    for (const k of ["q1", "q2", "q3"]) expect(keys(r.list), k).not.toContain(k);
  });

  it("MUST NOT BREAK: never folds an Offline row, even one the quiet test lets through — only a quiet chip folds", () => {
    const list = [...long(8, 0), row("down", {}, true), row("q1", {}, true), row("q2", {}, true), row("q3", {}, true)];
    const tone = (e: E) => (e.key === "down" ? ("failed" as const) : e.quiet ? ("quiet" as const) : ("working" as const));
    const r = foldQuiet(list, opts({ tone }));
    expect(r.quiet).toBe(3);
    expect(keys(r.list)).toContain("down");
    for (const k of ["q1", "q2", "q3"]) expect(keys(r.list), k).not.toContain(k);
    // The Sidebar passes the chip's tone.
    expect(code("components/sidebar/Sidebar.tsx")).toContain("tone: toneOfEntry");
  });

  it("never folds a session started in the last few minutes (judge 3: three new rows went into +3 quiet)", () => {
    const now = 1_800_000_000_000;
    const list = long(12, 4);
    const created = new Map(list.map((e, i) => [e.key, i >= 10 ? now / 1000 - 60 : now / 1000 - 3600]));
    const r = foldQuiet(list, opts({ recent: (e: E) => startedRecently({ created_at: created.get(e.key) }, now) }));
    // r10 and r11 started a minute ago: on the list; two quiet left is below
    // the minimum, so nothing folds.
    expect(r.quiet).toBe(0);
    expect(startedRecently({ created_at: now / 1000 - RECENT_START_MS / 1000 + 5 }, now)).toBe(true);
    expect(startedRecently({ created_at: now / 1000 - RECENT_START_MS / 1000 - 5 }, now)).toBe(false);
    expect(startedRecently({ created_at: 0 }, now)).toBe(false);
    expect(startedRecently(undefined, now)).toBe(false);
  });

  it("holds still with the list: what was folded stays folded, nothing new folds", () => {
    const list = long(12, 4);
    const before = foldQuiet(list, opts());
    expect([...before.folded]).toEqual(["r8", "r9", "r10", "r11"]);
    // While held, r7 turns quiet too: it does not fold under the pointer.
    const more = list.map((e) => (e.key === "r7" ? { ...e, quiet: true } : e));
    const held = foldQuiet(more, opts({ held: before.folded }));
    expect(held.quiet).toBe(4);
    expect(keys(held.list)).toContain("r7");
    // A held row that starts needing you comes out; the rest stay folded.
    const lit = foldQuiet(list, opts({ held: before.folded, needs: new Set(["r9"]) }));
    expect(keys(lit.list)).toContain("r9");
    expect(lit.quiet).toBe(3);
    // A section that held nothing folds nothing while held.
    expect(foldQuiet(more, opts({ held: NONE_FOLDED })).quiet).toBe(0);
    // The Sidebar holds the fold with the list.
    expect(code("components/sidebar/Sidebar.tsx")).toContain("held: listHeld ? (quietHeld.current.get(dkey) ?? NONE_FOLDED) : null");
  });

  it("words the line", () => {
    expect(quietText(8, false)).toBe("+8 quiet");
    expect(quietText(8, true)).toBe("Fold 8 quiet");
  });
});

describe("foldFamilies: one fold for every device (M6)", () => {
  const local = [row("orch"), row("w1", { parent: "orch" }), row("w2", { parent: "orch" }), row("solo")];
  const remote = [
    row("mac::orch", { device: "mac" }),
    row("mac::w1", { device: "mac", parent: "mac::orch" }),
    row("mac::solo", { device: "mac" }),
  ];

  it("folds this device's workers by default", () => {
    expect(keys(foldFamilies(local, NONE, null, NONE))).toEqual(["orch", "solo"]);
  });

  it("folds another device's workers the same way (lib/familyFold alone left them out)", () => {
    expect(keys(foldFamilies(remote, NONE, null, NONE))).toEqual(["mac::orch", "mac::solo"]);
    expect(keys(foldFamilies(remote, new Set(["mac::orch"]), null, NONE))).toEqual(keys(remote));
  });

  it("MUST NOT BREAK: a worker that needs you stays on the rail under a folded parent", () => {
    expect(keys(foldFamilies(local, NONE, null, new Set(["w2"])))).toEqual(["orch", "w2", "solo"]);
    expect(keys(foldFamilies(remote, NONE, null, new Set(["mac::w1"])))).toEqual(keys(remote));
  });

  it("keeps the focused worker", () => {
    expect(keys(foldFamilies(local, NONE, "w1", NONE))).toEqual(["orch", "w1", "solo"]);
  });

  it("marks a folded parent with its count and who needs you, on either device", () => {
    const m = familyMarksOf(remote, NONE, new Set(["mac::w1"])).get("mac::orch")!;
    expect(m.folded).toBe(true);
    expect(m.needs).toEqual(["mac::w1"]);
  });

  it("groups another device's workers under their parent on that device", () => {
    const kids = remoteKids([
      { title: "mac::orch", device: "mac" },
      { title: "mac::w1", device: "mac", parent: "mac::orch" },
      { title: "pc::w9", device: "pc", parent: "mac::orch" },
      { title: "local", parent: "mac::orch" },
    ]);
    expect([...kids.keys()]).toEqual(["mac::orch"]);
    expect(kids.get("mac::orch")!.map((r) => r.title)).toEqual(["mac::w1"]);
  });
});

describe("device headers (M7)", () => {
  it('says "This device", or the host exactly as written — never re-cased (pass-2 m6)', () => {
    expect(deviceTitle("rig", true)).toBe("This computer (rig)");
    expect(deviceTitle("", true)).toBe("This computer");
    expect(deviceTitle("ethans-mac-mini", false)).toBe("ethans-mac-mini");
    expect(deviceTitle("MacBook-Pro", false)).toBe("MacBook-Pro");
    expect(deviceTitle("", false)).toBe("Another computer");
  });

  it("labels the counts: N, then M need(s) you only when some do", () => {
    expect(deviceCounts(15, 5)).toEqual({ total: "15", needs: "5 need you" });
    expect(deviceCounts(6, 1)).toEqual({ total: "6", needs: "1 needs you" });
    expect(deviceCounts(3, 0)).toEqual({ total: "3", needs: "" });
  });
});

describe("the rail's need-you kinds follow common.md", () => {
  it("counts questions, permissions, route stops, paused/halted routes and plans — not offline or finished work", () => {
    expect([...COUNTED_KINDS].sort()).toEqual(["approval", "asking", "halted", "plan", "wait_for_me"]);
    expect(countsAsNeedsYou("broken")).toBe(false);
    expect(countsAsNeedsYou("ready")).toBe(false);
  });

  it("the Sidebar builds its needs set from the selector, not a list of its own", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb).toContain("countsAsNeedsYou(k)");
    expect(sb).not.toContain("RAIL_NEEDS_KINDS");
    expect(code("components/sidebar/railPin.ts")).not.toContain("RAIL_NEEDS_KINDS");
    // The team-run headers count from the same set.
    expect(sb).toMatch(/splitRail\(local\.rest, runs, \{[^}]*needs: needsSet/);
    // Never red; the View row and its count are gone (the lower bar's Needs
    // you tab holds the one count, T-019).
    expect(sb).not.toContain("vt-count");
    expect(sb).not.toContain("is-failing");
    // SPEC §5.2: a device group's label is its name and count, no needs-you pill.
    expect(sb).not.toContain('"dev-needs " + NEED_YOU_COUNT_CLASS');
  });
});

describe("the Tools fold (B3: sessions first)", () => {
  it("counts only the bars that drew something", () => {
    const slot = (bar: string, children: number) => ({ dataset: { bar }, childElementCount: children });
    const root = {
      querySelectorAll: () => [slot("assistant", 2), slot("pr-review", 1), slot("hub", 3)],
    } as unknown as ParentNode;
    expect(drawnBars(root)).toEqual(["assistant", "hub"]);
    expect(drawnBars(null)).toEqual([]);
  });

  it("names them on the folded row", () => {
    const label = (k: string) => ({ assistant: "Assistant", hub: "Shared files" })[k] || "";
    expect(toolsNames(["assistant", "hub", "gone"], label)).toBe("Assistant · Shared files");
  });

  it("the Sidebar folds the tool bars above the list, the gauges are the top bar's, To-do is off by default", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb).toContain("<ToolsFold labelOf={barLabel}");
    // Usage and Memory left the rail's foot for the top bar (usage/TopGauges).
    expect(sb).not.toContain("foot-gauges");
    expect(sb).toContain("!GAUGE_BARS.includes(key)");
    expect(GAUGE_BARS).toEqual(["usage", "memory"]);
    expect(defaultHiddenBars()).toContain("ext:todo");
    // The order and the person's switches still decide (Customize → Sidebar).
    expect(sb).toContain("hiddenBars");
  });

  it("the setup pill draws itself until done or hidden, and keeps Recently closed under the list (m8)", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    // The footer's Finish setting up slot (SPEC §5.3) holds the chip; the chip
    // decides (setupModel showFinish: something counted left, not hidden).
    expect(sb).toContain("setupChip={<SetupChip />}");
    expect(code("components/setup/SetupChip.tsx")).toContain("showFinish({ status, dismissed: f.hidden");
    const css = code("components/sidebar/Sidebar.css");
    expect(css).toMatch(/#sidebar #instance-list\s*\{\s*flex: 0 1 auto;/);
  });
});
