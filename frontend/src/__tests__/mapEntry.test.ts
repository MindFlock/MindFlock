/** Into the Map from the normal flow (0.10 "The map in the flow"): a hands-on
 * walk found nobody reached the Map (⋯ → More → Code map), and every way in
 * that did exist dropped you at the top of it.
 *
 *  - the Map tab left the default header on 2026-12-15: it arrives by itself
 *    when a situation calls for it (lib/mapSituation, mapSituation.test.ts);
 *    a saved header that lists it keeps it;
 *  - its badge is the rail's zone chip, else a quiet changed-files count;
 *  - every "Open map" goes through store.openMap with the file and the part
 *    of the Map it is about (lib/mapEntry); a green-scope block's toast can
 *    Allow its one file;
 *  - Diff ⇄ Map per file, and the Diff tab follows the session's changes,
 *    reads Unified in a narrow pane and has readable file headers. */

import { describe, expect, it, vi } from "vitest";
import { code, css, cssRule } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const { allowableBlock, baseName, breachFocus, mapTabBadge, redZoneEventFocus, zoneChipFocus } = await import(
  "../lib/mapEntry"
);
const { headerItems, resolvePaneHeader, togglePaneItem } = await import("../lib/paneHeader");
const { diffModeFor, pickedDiffMode, SPLIT_MIN_PX } = await import("../lib/diffFit");
const { redZoneChip } = await import("../lib/codemapSeen");

const ctx = (o: Partial<Parameters<typeof headerItems>[1]> = {}) => ({
  active: "agent",
  sharedFolder: false,
  git: true,
  thread: false,
  calm: false,
  queueBusy: false,
  ftBusy: false,
  ...o,
});

describe("the Map tab is off the default header (the owner, 2026-12-15), one switch or one situation away", () => {
  it("is not in the default; never without git", () => {
    expect(resolvePaneHeader(null).shown.has("map")).toBe(false);
    expect(headerItems(null, ctx()).tabs).not.toContain("map");
    expect(headerItems(null, ctx({ git: false, mapArrived: true })).tabs).not.toContain("map");
    // The default is Agent · Terminal · Diff · Queue.
    expect(headerItems(null, ctx({ queueBusy: true })).tabs).toEqual(["agent", "shell", "diff", "queue"]);
  });

  it("a saved header that lists Map keeps it, calm or not", () => {
    const on = togglePaneItem(null, "map");
    expect(on.order).toContain("map");
    expect(on.hidden).not.toContain("map");
    expect(headerItems(on, ctx()).tabs).toContain("map");
    expect(headerItems(on, ctx({ calm: true })).tabs).toContain("map");
    // A stored list from before (Map on, in the order, not hidden) too.
    expect(headerItems({ order: ["agent", "shell", "diff", "queue", "map"], hidden: [] }, ctx()).tabs).toContain("map");
  });

  it("arrives by itself, whatever the choice; and the tab you are on stays", () => {
    expect(headerItems(null, ctx({ mapArrived: true })).tabs).toContain("map");
    const hidden = { order: ["map"], hidden: ["map"] };
    expect(headerItems(hidden, ctx({ mapArrived: true })).tabs).toContain("map");
    expect(headerItems(null, ctx({ active: "map" })).tabs).toContain("map");
  });

  it("Customize says what it is for", () => {
    const def = resolvePaneHeader(null);
    expect(def.tabs).toContain("map");
    expect(code("lib/paneHeader.ts")).toContain(
      "A picture of the code: where each agent is working, what could break, and which folders an agent may touch."
    );
  });

  it("the pane passes it the Map's state and draws a tablist", () => {
    const pane = code("components/grid/Pane.tsx");
    // It arrives only with Settings › Experimental › Code tree on (OD-82).
    expect(pane).toContain("const arrived = codeTree && mapSituation({");
    expect(pane).toMatch(/headerItems\(paneHeader, \{[\s\S]{0,600}\bmapArrived: !!arrived \|\| \(codeTree && paneHeader === null\),/);
    expect(pane).not.toContain("mapBusy");
    // The tile head draws the tablist: each tab a role="tab" button that
    // says whether it is the one you are on.
    const head = code("components/grid/PaneHead.tsx");
    expect(head).toContain('role="tablist"');
    expect(head).toContain('data-tab={t.id}\n                  role="tab"\n                  aria-selected={on}');
    expect(head).toContain("const on = t.id === p.active;");
    expect(pane).toContain("active={tab}");
    for (const t of ["agent", "shell", "diff", "queue", "map", "flight", "thread"])
      expect(pane, t).toMatch(new RegExp(`${t}: \\{\\s*id: "${t}",`));
  });
});

describe("the Map tab's badge", () => {
  const base = { zones: 1, breaches: 0, last_block_ts: null, guard: "guarded" };

  it("is the zone chip when it needs you", () => {
    expect(mapTabBadge(redZoneChip({ ...base, breaches: 2 }, 0), 5)?.label).toBe("⛔2");
    expect(mapTabBadge(redZoneChip({ ...base, last_block_ts: 10 }, 5), 5)?.label).toBe("⛔");
    expect(mapTabBadge(redZoneChip({ ...base, guard: "off" }, 0), 5)?.label).toBe("!");
  });

  it("else a quiet changed-files count, else the calm chip, else nothing", () => {
    const shield = redZoneChip(base, 0);
    expect(mapTabBadge(shield, 3)).toEqual({ cls: "map-changed", label: "3", title: "3 changed files" });
    expect(mapTabBadge(null, 1)?.title).toBe("1 changed file");
    expect(mapTabBadge(null, 250)?.label).toBe("99+");
    expect(mapTabBadge(shield, 0)?.label).toBe("🛡");
    expect(mapTabBadge(null, 0)).toBeNull();
  });

  it("is drawn with an accessible name", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("const rzChip = redZoneChip(inst.redzone, mapSeen);");
    expect(pane).toContain('ariaLabel: arrived ? "Map, " + arrived.why : mapBadge ? "Map, " + mapBadge.title : undefined,');
    expect(code("components/grid/PaneHead.tsx")).toContain("aria-label={t.ariaLabel ?? t.label}");
    expect(pane).toContain('className={"queue-tab-badge map-badge " + mapBadge.cls} aria-hidden="true"');
  });
});

describe("every Open map lands on the spot", () => {
  it("a breach list lands on Breaches and its first file", () => {
    expect(breachFocus([{ path: "a/x.ts" }, { path: "b" }])).toEqual({ section: "breaches", path: "a/x.ts" });
    expect(breachFocus([])).toEqual({ section: "breaches", path: undefined });
  });

  it("a red-zone event: breach → Breaches, green block → Scope, keep-out block → Zones", () => {
    expect(redZoneEventFocus("session.red_zone_breached", { paths: ["s/k"], kind: "red" })).toEqual({ section: "breaches", path: "s/k" });
    expect(redZoneEventFocus("session.red_zone_blocked", { paths: ["d/x.md"], kind: "green" })).toEqual({ section: "scope", path: "d/x.md" });
    expect(redZoneEventFocus("session.red_zone_blocked", { paths: ["s/k"], kind: "red" })).toEqual({ section: "zones", path: "s/k" });
    expect(redZoneEventFocus("session.red_zone_blocked", { paths: ["s/k"], kind: "red", push: true })).toEqual({ section: "breaches", path: "s/k" });
    expect(redZoneEventFocus("session.red_zone_tampered", {})).toEqual({ section: "zones" });
    expect(redZoneEventFocus("session.red_zone_blocked", null)).toEqual({ section: "zones", path: undefined });
  });

  it("only a one-file green block offers Allow", () => {
    expect(allowableBlock("session.red_zone_blocked", { paths: ["docs/x.md"], kind: "green" })).toBe("docs/x.md");
    expect(allowableBlock("session.red_zone_blocked", { paths: ["a", "b"], kind: "green" })).toBeNull();
    expect(allowableBlock("session.red_zone_blocked", { paths: ["a"], kind: "red" })).toBeNull();
    expect(allowableBlock("session.red_zone_blocked", { paths: ["a"], kind: "green", push: true })).toBeNull();
    expect(allowableBlock("session.red_zone_breached", { paths: ["a"], kind: "green" })).toBeNull();
    expect(baseName("docs/guide/x.md")).toBe("x.md");
    expect(baseName("x")).toBe("x");
  });

  it("the zone chip lands where it points", () => {
    expect(zoneChipFocus({ breaches: 2 }, { cls: "rz-breach" })).toEqual({ section: "breaches" });
    expect(zoneChipFocus({ breaches: 0, mode: "green" }, { cls: "rz-ok" })).toEqual({ section: "scope" });
    expect(zoneChipFocus({ breaches: 0 }, { cls: "rz-plan" })).toEqual({ section: "plan" });
    expect(zoneChipFocus({ breaches: 0 }, { cls: "rz-warn" })).toEqual({ section: "zones" });
  });

  it("no caller switches to the Map or Diff tab by hand any more", () => {
    for (const f of [
      "components/EventToasts.tsx",
      "components/dialogs/CommitDialog.tsx",
      "lib/sessionActions.ts",
      "lib/sessionActionTable.ts",
      "lib/sessionMenu.ts",
      "components/sidebar/SidebarRow.tsx",
      "components/grid/ThreadTab.tsx",
      "components/grid/CodeMapTab.tsx",
    ]) {
      expect(code(f), f).not.toMatch(/setLastTab\([^,]+, "map"\)/);
      expect(code(f), f).not.toMatch(/setLastTab\([^,]+, "diff"\)/);
    }
    expect(code("components/dialogs/CommitDialog.tsx")).toContain("useUi.getState().openMap(title, breachFocus(breaches))");
    expect(code("lib/sessionActions.ts")).toContain('useUi.getState().openMap(title, { section: "breaches", path: breaches[0]?.path })');
  });

  it("the green-block toast carries Allow <file>, and its body opens the Map", () => {
    const t = code("components/EventToasts.tsx");
    expect(t).toContain("onClick: () => openMap(env),");
    expect(t).toContain('label: "Allow " + baseName(allow),');
    expect(t).toContain("onClick: () => void allowFromToast(env.session, allow),");
    expect(t).toContain("await allowPath(session, path);");
    expect(t).toContain('say("Allowed " + path + " for " + displayName(session), {');
  });
});

describe("Diff ⇄ Map per file", () => {
  const diff = code("components/grid/DiffTab.tsx");

  it("each file header has a Map button that lands the Map on that file (with the Code tree on)", () => {
    expect(diff).toContain("{codeTree && <MapButton path={seg.file} onClick={() => showOnMap(seg.file)} />}");
    expect(diff).toContain("const showOnMap = (path: string) => useUi.getState().openMap(title, { path });");
    expect(diff).toContain("aria-label={`Show ${path} on the map`}");
    // Its click never collapses the file.
    expect(diff).toContain('closest(".sd-file, .diff-file-map, .diff-facts, .diff-file-editor")');
  });

  it("follows store.openDiff to a file, and the Map's file card passes its file", () => {
    expect(diff).toContain("s.diffFocus?.title === title ? s.diffFocus : null");
    expect(diff).toContain("setFile(focus.path || null);");
    expect(code("components/grid/CodeMapTab.tsx")).toContain(
      'const openDiff = (path?: unknown) => useUi.getState().openDiff(title, typeof path === "string" ? path : undefined);'
    );
    expect(code("components/grid/codemap/CodeTree.tsx")).toContain("onDiff={() => p.onOpenDiff(f.path)}");
  });

  it("reloads when the session's diff stats move, and on ↻", () => {
    expect(diff).toContain("}, [active, load, stamp, live]);");
    expect(code("components/grid/Pane.tsx")).toContain("<DiffTab title={title} active={tab === \"diff\"} stamp={diffStamp} />");
    expect(diff).toContain('aria-label="Reload the diff"');
  });

  it("reads Unified in a narrow pane unless Split was picked", () => {
    expect(diffModeFor(null, 0)).toBe("split");
    expect(diffModeFor(null, SPLIT_MIN_PX - 1)).toBe("unified");
    expect(diffModeFor(null, SPLIT_MIN_PX)).toBe("split");
    expect(diffModeFor("split", 300)).toBe("split");
    expect(diffModeFor("unified", 1600)).toBe("unified");
    storage.clear();
    expect(pickedDiffMode()).toBeNull();
    storage.set("cs_diffmode", "split");
    expect(pickedDiffMode()).toBe("split");
    storage.set("cs_diffmode", "sideways");
    expect(pickedDiffMode()).toBeNull();
  });

  it("file headers read in body text, not the faint purple", () => {
    const c = css("components/grid/DiffTab.css");
    expect(cssRule(c, ".diff-file-head .sd-file")).toContain("color: var(--text)");
    expect(cssRule(c, ".diff-file-head .sd-file")).not.toContain("#c4b3ff");
    expect(cssRule(c, ".diff-file-head .diff-file-caret")).not.toContain("#fff");
  });

  it("a worker row in the Thread opens its Map on what it changed", () => {
    expect(code("components/grid/ThreadTab.tsx")).toContain('useUi.getState().openMap(row.title, { section: "changed" })');
  });
});
