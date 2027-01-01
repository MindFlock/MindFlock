/**
 * The bottom bar's computer item: the computer you are working on, with only
 * what is wrong there beside its name (amber or red, in words), a dot when
 * another computer needs a look, and one "Computers" menu: the working
 * computer open with memory, CPU and free disk as three rows of one shape,
 * every other computer as one line opening to the same rows, each other
 * computer's switch, then what the old disk, devices and memory menus
 * offered, each once. It replaced four items; a layout saved with their ids
 * still loads.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: apiMock,
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import type { Device, DevicesResponse, MemoryReading } from "../api/types";
import type { CapabilityReport, PeerEntry, PlacementDevices } from "../lib/placement";
import {
  allComputers,
  computerItemView,
  diskNotes,
  gaugeRows,
  needsLook,
  problemsOf,
  topUsers,
  workingComputer,
  worstWords,
  barProblems,
} from "../components/bars/items/computer/computerItemModel";
import { COMPUTER_ITEM_ID, ComputerWords, ComputersBody, computerFooter, menuOrder } from "../components/bars/items/computer/ComputerItem";
import { COMPACT_DOC, heldLine, reportDisk } from "../components/bars/items/disk/diskItemModel";
import { shortNow } from "../components/bars/items/memory/memoryItemModel";
import { FOLD, barItem, barItems, foldRules } from "../components/bars/registry";
import { EMPTY_BARS_PREF, RETIRED_BAR_ITEMS, isItemShown, normalizeBarsPref, withoutRetired } from "../state/bars";
import { code, css } from "./sourceText";
import "../components/bars/items/session/SessionItems";
import "../components/bars/items/fleet/FleetItem";
import "../components/bars/items/usage/UsageItem";

const GB = 1024;
const GiB = 1024 ** 3;

const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
const repoFile = (p: string) => fs.readFileSync(decodeURIComponent(new URL("../../../" + p, import.meta.url).pathname), "utf8");

type Disk = { free_mb: number | null; total_mb: number | null; level: string; where: string; held_mb?: number | null } | null;

function disk(freeGb: number, totalGb: number, level = "ok", where = "this disk"): Disk {
  return { free_mb: Math.round(freeGb * GB), total_mb: Math.round(totalGb * GB), level, where };
}

function rep(d: Disk | undefined, over: { mem?: string; cpu?: string; util?: number; heavy?: string[] } = {}): CapabilityReport {
  const headroom: Record<string, unknown> = {
    cpu: { level: over.cpu ?? "ok", free_cores: 8, util_pct: over.util ?? 20 },
    memory: { free_mb: 8000, reserve_mb: 1024, available_mb: 6 * GB, level: over.mem ?? "ok" },
    room_for: 3,
    heavy: (over.heavy ?? []).map((title) => ({ title })),
  };
  if (d !== undefined) headroom.disk = d;
  return { label: "", ram_mb: 16 * GB, cpu: { cores: 10 }, headroom, seat: { here: true, why: "" } } as unknown as CapabilityReport;
}

function peer(device: string, r: CapabilityReport, over: Partial<PeerEntry> = {}): PeerEntry {
  return { device, host: device, ok: true, stale: false, supported: true, rtt_ms: 3, error: "", report: r, ...over };
}

function dev(device: string, over: Partial<Device> = {}): Device {
  return { device, host: device, connected: true, member: true, ...over };
}

const calm: MemoryReading = { level: "ok", total: 16 * GiB, available: 7 * GiB, cpu: { level: "ok", util: 18 } } as MemoryReading;

function world(
  self: { disk?: Disk; reading?: MemoryReading | null },
  others: Array<[string, CapabilityReport, Partial<Device>?, Partial<PeerEntry>?]> = [],
) {
  const resp: DevicesResponse = { self: { device: "laptop", host: "laptop.local" }, devices: others.map(([k, , o]) => dev(k, o)) };
  const placement = {
    self: rep(self.disk === undefined ? disk(212, 460) : self.disk),
    peers: others.map(([k, r, , p]) => peer(k, r, p)),
    auto: "on",
    auto_move: "ask",
    active: true,
  } as unknown as PlacementDevices;
  return allComputers(resp, self.reading === undefined ? calm : self.reading, placement);
}

describe("your computers", () => {
  it("this computer first by its short name, then the connected ones by name, then the rest", () => {
    const list = world({}, [
      ["rig", rep(disk(500, 1000)), { connected: false }],
      ["mac-mini", rep(disk(35, 228))],
      ["air", rep(disk(80, 228))],
    ]);
    expect(list.map((c) => c.name)).toEqual(["laptop", "air", "mac-mini", "rig"]);
    expect(list[0]).toMatchObject({ here: true, connected: true, note: "" });
    expect(list[3]).toMatchObject({ connected: false, note: "Not connected" });
  });

  it("this computer reads memory and CPU live, the disk from its report", () => {
    const c = world({ disk: disk(48, 228) })[0];
    expect(c.memory).toMatchObject({ usedMb: 9 * GB, totalMb: 16 * GB, level: "ok" });
    expect(c.cpu).toMatchObject({ pct: 18, tone: "", known: true });
    expect(c.disk).toMatchObject({ freeMb: 48 * GB, level: "ok" });
  });

  it("another computer is never shown with stale numbers", () => {
    const [, stale] = world({}, [["mac-mini", rep(disk(35, 228)), {}, { stale: true }]]);
    expect(stale.note).toBe("Not reporting");
    expect(stale.disk.freeMb).toBeNull();
    expect(stale.memory.usedMb).toBeNull();
  });

  it("the working computer is the focused session's, else this one", () => {
    const list = world({}, [["mac-mini", rep(disk(35, 228))]]);
    expect(workingComputer(list, "mac-mini").name).toBe("mac-mini");
    expect(workingComputer(list, "").here).toBe(true);
    expect(workingComputer(list, null).here).toBe(true);
    expect(workingComputer(list, "not-mine").here).toBe(true);
  });

  it("a disk report that is missing or junk is not a number", () => {
    expect(reportDisk(rep(undefined)).freeMb).toBeNull();
    expect(reportDisk(rep({ free_mb: "lots", total_mb: -1, level: "full", where: "<b>" } as unknown as Disk))).toMatchObject({ freeMb: null, level: "unknown", where: "" });
  });
});

describe("only what is wrong, in words", () => {
  it("calm: no problem, and the bar's words are the name alone", () => {
    const list = world({});
    expect(problemsOf(list[0])).toEqual([]);
    const v = computerItemView(list[0], list);
    expect(v.text).toBe("laptop");
    expect(v.elsewhere).toEqual([]);
    expect(v.title).toBe("laptop: this computer, the one you are working on. Click for your computers.");
  });

  it("a low disk says its free space amber; almost full red", () => {
    expect(problemsOf(world({ disk: disk(6, 500, "low") })[0])).toEqual([{ what: "disk", words: "disk 6 GB", tone: "warn" }]);
    expect(problemsOf(world({ disk: disk(1.2, 500, "critical") })[0])).toEqual([{ what: "disk", words: "disk 1.2 GB", tone: "crit" }]);
  });

  it("memory tight, CPU busy: worst first, each in its own words", () => {
    const tight = { ...calm, level: "low" } as MemoryReading;
    const full = { ...calm, level: "critical", cpu: { level: "busy", util: 81 } } as MemoryReading;
    expect(problemsOf(world({ reading: tight })[0]).map((p) => p.words)).toEqual(["memory tight"]);
    const both = world({ reading: full, disk: disk(6, 500, "low") })[0];
    expect(problemsOf(both).map((p) => [p.words, p.tone])).toEqual([
      ["memory nearly full", "crit"],
      ["disk 6 GB", "warn"],
      ["CPU busy", "warn"],
    ]);
    // This computer's memory is the banner's to say (MemoryNotice): the bar
    // stays quiet on it, the menu's row still says it.
    expect(barProblems(both).map((p) => p.words)).toEqual(["disk 6 GB", "CPU busy"]);
    expect(computerItemView(both, [both]).text).toBe("laptop · disk 6 GB · CPU busy");
    expect(computerItemView(world({ reading: tight })[0], []).text).toBe("laptop");
    expect(gaugeRows(both)[0]).toMatchObject({ word: "Nearly full", tone: "crit" });
  });

  it("the CPU's worst level is red and still said in words", () => {
    const hot = { ...calm, cpu: { level: "overloaded", util: 99 } } as unknown as MemoryReading;
    expect(problemsOf(world({ reading: hot })[0])).toEqual([{ what: "cpu", words: "CPU very busy", tone: "crit" }]);
    expect(shortNow(hot)).toBe("cpu");
    expect(shortNow(calm)).toBeNull();
  });

  it("a dot when another computer needs a look, never its numbers", () => {
    const list = world({}, [
      ["mac-mini", rep(disk(6.1, 228, "low"))],
      ["rig", rep(disk(500, 1000)), { connected: false }],
      ["air", rep(disk(80, 228))],
      ["box", rep(disk(80, 228)), {}, { stale: true }],
    ]);
    expect(list.filter(needsLook).map((c) => c.name)).toEqual(["mac-mini", "rig"]);
    const v = computerItemView(list[0], list);
    expect(v.text).toBe("laptop");
    expect(v.elsewhere.map((e) => e.name)).toEqual(["mac-mini", "rig"]);
    expect(v.elsewhereTone).toBe("crit");
    const html = renderToStaticMarkup(createElement(ComputerWords, { view: v, folded: false }));
    expect(html).not.toMatch(/6\.1|GB/);
    expect(html).toContain('class="mf-cmp-elsewhere" data-tone="crit"');
    expect(v.title).toContain("mac-mini: disk 6.1 GB. rig: not connected.");
  });

  it("working on another computer: its name, its trouble (its memory too); this computer is then one to look at", () => {
    const list = world({ disk: disk(2, 500, "critical") }, [["mac-mini", rep(disk(35, 228), { mem: "low" })]]);
    const v = computerItemView(workingComputer(list, "mac-mini"), list);
    expect(v.text).toBe("mac-mini · memory tight");
    expect(v.title).toBe("mac-mini · memory tight: the computer you are working on. laptop: disk 2 GB. Click for your computers.");
    expect(v.elsewhere).toEqual([{ name: "laptop", words: "disk 2 GB" }]);
  });

  it("drawn: each wrong thing in its tone; folded it keeps the name (toned) and the dot", () => {
    const list = world({ disk: disk(6, 500, "low") }, [["rig", rep(disk(500, 1000)), { connected: false }]]);
    const v = computerItemView(list[0], list);
    const full = renderToStaticMarkup(createElement(ComputerWords, { view: v, folded: false }));
    expect(full).toContain('<span class="mf-cmp-name">laptop</span>');
    expect(full).toContain('data-tone="warn"><span class="mf-cmp-sep" aria-hidden="true">·</span>disk 6 GB</span>');
    const folded = renderToStaticMarkup(createElement(ComputerWords, { view: v, folded: true }));
    expect(folded).toContain('<span class="mf-cmp-name" data-tone="warn">laptop</span>');
    expect(folded).not.toContain("disk 6 GB");
    expect(folded).toContain("mf-cmp-elsewhere");
  });
});

describe("the Computers menu", () => {
  const list = world({ disk: disk(48, 228) }, [
    ["mac-mini", rep(disk(6.1, 228, "low"), { heavy: ["ios-push", "docs"] })],
    ["rig", rep(disk(500, 1000)), { connected: false }],
  ]);

  it("memory, CPU and free disk: three rows of one shape (words, number, meter)", () => {
    expect(gaugeRows(list[0])).toEqual([
      { what: "memory", label: "Memory", word: "", number: "9 of 16 GB", pct: 56, tone: "" },
      { what: "cpu", label: "CPU", word: "", number: "18% busy", pct: 18, tone: "" },
      { what: "disk", label: "Free disk", word: "", number: "48 GB of 228 GB", pct: 79, tone: "" },
    ]);
    expect(gaugeRows(list[1])[2]).toMatchObject({ word: "Low", number: "6.1 GB of 228 GB", tone: "warn" });
  });

  it("one line per other computer: only what is wrong, not connected said; calm, the name alone", () => {
    expect(worstWords(list[1])).toEqual({ words: "disk 6.1 GB", tone: "warn" });
    expect(worstWords(list[2])).toEqual({ words: "not connected", tone: "crit" });
    expect(worstWords(list[0])).toEqual({ words: "", tone: "" });
    const [, stale] = world({}, [["box", rep(disk(80, 228)), {}, { stale: true }]]);
    expect(worstWords(stale)).toEqual({ words: "not reporting", tone: "" });
  });

  it("what uses the most: one line per program here, a report's heavy titles there", () => {
    const detail = {
      system: {},
      sessions: [{ title: "api-auth", mb: 3.1 * GB }],
      others: [
        { pid: 1, name: "claude", cmd: "", mb: 600 },
        { pid: 2, name: "claude", cmd: "", mb: 700 },
        { pid: 3, name: "mindflock", cmd: "", mb: 900, server: true },
        { pid: 4, name: "Chrome", cmd: "", mb: 200 },
      ],
    } as never;
    expect(topUsers(list[0], detail)).toBe("api-auth 3.1 GB · claude 1.3 GB · Chrome 200 MB");
    expect(topUsers(list[1])).toBe("ios-push · docs");
    expect(topUsers(list[0], null)).toBe("");
  });

  it("the working computer first and open; others closed on one line; a switch inside each other computer", () => {
    expect(menuOrder(list, "mac-mini").map((c) => c.name)).toEqual(["mac-mini", "laptop", "rig"]);
    const html = renderToStaticMarkup(
      createElement(ComputersBody, { list, workingKey: "laptop", detail: null, targets: { "mac-mini": { takes: true } }, onTakes: () => {} }),
    );
    expect(html.match(/<details open="">/g)?.length).toBe(1);
    expect(html.match(/<details>/g)?.length).toBe(2);
    expect(html.match(/class="mf-cmp-gauge"/g)?.length).toBe(3);
    expect(html).toMatch(/data-device="laptop" data-here="true" data-working="true"/);
    expect(html).toContain('<span class="mf-cmp-worst" data-tone="warn">disk 6.1 GB</span>');
    expect(html).toContain('<span class="mf-cmp-worst" data-tone="crit">not connected</span>');
    // This computer has no switch; the closed ones show theirs once opened.
    expect(html).not.toContain("mf-cmp-take");
    const there = renderToStaticMarkup(
      createElement(ComputersBody, { list, workingKey: "mac-mini", detail: null, targets: { "mac-mini": { takes: true } }, onTakes: () => {} }),
    );
    expect(there.match(/class="mf-cmp-take"/g)?.length).toBe(1);
    expect(there).toContain('<span class="mf-cmp-take-name">Takes sessions when another runs short</span>');
    expect(there).toContain('aria-label="Takes sessions when another runs short: mac-mini"');
  });

  it("no other computer: no switches; switches not known yet: none drawn", () => {
    const one = world({});
    expect(renderToStaticMarkup(createElement(ComputersBody, { list: one, workingKey: "laptop", detail: null, targets: {}, onTakes: () => {} }))).not.toContain("mf-cmp-take");
    expect(renderToStaticMarkup(createElement(ComputersBody, { list, workingKey: "laptop", detail: null, targets: null, onTakes: () => {} }))).not.toContain("mf-cmp-take");
  });

  it("under them, what the old menus offered, each once, and Left over", () => {
    expect(computerFooter(() => {}).map((r) => [r.id, r.label])).toEqual([
      ["cleanup", "Clean up this computer"],
      // The desktop walk: without the Delete toast, Left over was three
      // presses down in Needs you.
      ["left-over", "Open Left over"],
      ["this-computer", "This computer's details"],
      ["add-computer", "Add a computer…"],
      ["phone", "Your phone…"],
    ]);
  });

  it("a low computer elsewhere: where to clean it up; WSL: which drive counts", () => {
    expect(diskNotes(list[1]).elsewhere).toBe("Clean up from its own Settings › Disk cleanup");
    expect(diskNotes(list[0]).elsewhere).toBe("");
    const wsl = world({ disk: disk(30, 476, "ok", "Windows drive C:") })[0];
    expect(diskNotes(wsl).where).toBe("Counted on Windows drive C:, which holds its Linux disk");
  });
});

describe("Linux's disk file only grows (WSL)", () => {
  it("says what it holds for nothing, with a link to how to compact it", () => {
    const here = world({ disk: { ...disk(40, 1007)!, held_mb: 140 * GB } })[0];
    expect(heldLine(here.disk)).toBe("Linux's disk file holds 140 GB it no longer uses. Windows gets it back only when the file is compacted.");
    const html = renderToStaticMarkup(createElement(ComputersBody, { list: [here], workingKey: "laptop", detail: null, targets: null, onTakes: () => {} }));
    expect(html).toContain("holds 140 GB it no longer uses");
    expect(html).toContain('class="linklike">How to compact it</button>');
    expect(COMPACT_DOC).toBe("web-ui.md#give-windows-back-the-space-of-the-linux-disk-file");
    expect(computerItemView(here, [here]).text).toBe("laptop");
  });

  it("the docs section the link opens exists", () => {
    expect(repoFile("docs/web-ui.md")).toContain("### Give Windows back the space of the Linux disk file");
  });
});

describe("one item where four were", () => {
  it("sits at the bottom bar's right, after working · queued, before usage; folds to its name", () => {
    const spec = barItem(COMPUTER_ITEM_ID)!;
    expect(spec).toMatchObject({ bar: "bottom", zone: "right", label: "Computers", optional: true });
    expect(foldRules(spec)).toEqual([{ step: FOLD.computerWords, to: "short" }]);
    const right = barItems("bottom").filter((it) => it.zone === "right").map((it) => it.id);
    expect(right.indexOf("bottom.fleet")).toBeLessThan(right.indexOf(COMPUTER_ITEM_ID));
    expect(right.indexOf(COMPUTER_ITEM_ID)).toBeLessThan(right.indexOf("bottom.usage"));
  });

  it("the disk, devices, memory and Memory and CPU items are gone from every bar", () => {
    for (const id of RETIRED_BAR_ITEMS.ids) expect(barItem(id)).toBeNull();
    expect(RETIRED_BAR_ITEMS.into).toBe(COMPUTER_ITEM_ID);
    const bottom = code("components/bars/BottomBar.tsx");
    expect(bottom).toContain('import "./items/computer/ComputerItem"');
    expect(bottom).not.toMatch(/items\/(disk|devices|memory|optional)\//);
  });

  it("colours with the existing tokens only", () => {
    const sheet = css("components/bars/items/computer/computer.css");
    expect(sheet).not.toMatch(/#[0-9a-f]{3,6}\b|rgb\(/i);
    expect(sheet).toContain("var(--attn-text)");
    expect(sheet).toContain("var(--danger-text)");
  });
});

describe("a layout saved on an older version still loads", () => {
  const computer = () => barItem(COMPUTER_ITEM_ID)!;

  it("the old ids are dropped quietly; nothing ticked: the computer item shows", () => {
    const p = normalizeBarsPref({ items: { "bottom.disk": true, "bottom.devices": true, "bottom.usage": false } });
    expect(Object.keys(p.items).sort()).toEqual(["bottom.computer", "bottom.usage"]);
    expect(isItemShown(computer(), p)).toBe(true);
    expect(isItemShown(computer(), EMPTY_BARS_PREF)).toBe(true);
  });

  it("the new item takes the place of the right-most of them", () => {
    // devices (right of disk) was off: the computer item is off.
    expect(normalizeBarsPref({ items: { "bottom.disk": true, "bottom.devices": false } }).items).toEqual({ "bottom.computer": false });
    // disk off, devices left alone: disk is the only one named.
    expect(normalizeBarsPref({ items: { "bottom.disk": false } }).items).toEqual({ "bottom.computer": false });
    // Memory and CPU turned on sits right of devices: on.
    expect(normalizeBarsPref({ items: { "bottom.devices": false, "bottom.memcpu": true } }).items).toEqual({ "bottom.computer": true });
  });

  it("Memory and CPU's off (its default) never hides the computer", () => {
    expect(withoutRetired({ "bottom.devices": true, "bottom.memcpu": false })).toEqual({ "bottom.computer": true });
    expect(withoutRetired({ "bottom.memcpu": false })).toEqual({});
  });

  it("a tick of the computer item's own wins; other ids are left alone", () => {
    expect(withoutRetired({ "bottom.devices": false, "bottom.computer": true, "upper.ideas": true, "ext.later": false })).toEqual({
      "bottom.computer": true,
      "upper.ideas": true,
      "ext.later": false,
    });
    const same = { "upper.version": true };
    expect(withoutRetired(same)).toBe(same);
  });
});
