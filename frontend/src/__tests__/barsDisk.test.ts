/**
 * The bottom bar's disk item: each computer's free disk space at the bottom
 * left, before the session's facts ("This computer 212 GB · mac-mini 35 GB"),
 * low ones amber and in words, a computer that doesn't report left out of
 * the words, the two narrow-window folds, the "Disk space" popover and the
 * same number beside memory in the Devices popover.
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

import type { Device, DevicesResponse } from "../api/types";
import type { CapabilityReport, PeerEntry, PlacementDevices } from "../lib/placement";
import { fmtMb } from "../lib/sessionMemory";
import {
  NOT_CONNECTED,
  NOT_REPORTING,
  OLDER,
  UNREADABLE,
  diskItemView,
  diskLine,
  diskRows,
  usedPct,
  whereLine,
  cleanupElsewhere,
  heldLine,
  COMPACT_DOC,
} from "../components/bars/items/disk/diskItemModel";
import { DISK_ITEM_ID, DiskPopoverBody, DiskWords, diskFoldOf, diskFooter } from "../components/bars/items/disk/DiskItem";
import { computerRows } from "../components/bars/items/devices/devicesItemModel";
import { DevicesPopoverBody } from "../components/bars/items/devices/DevicesItem";
import { FOLD, barItem, barItems, foldRules, foldedAs } from "../components/bars/registry";
import { BRANCH_ITEM_ID } from "../components/bars/items/session/SessionItems";
import { css } from "./sourceText";

const GB = 1024;

const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
const repoFile = (p: string) => fs.readFileSync(decodeURIComponent(new URL("../../../" + p, import.meta.url).pathname), "utf8");

type Disk = { free_mb: number | null; total_mb: number | null; level: string; where: string; held_mb?: number | null } | null;

function disk(freeGb: number, totalGb: number, level = "ok", where = "this disk"): Disk {
  return { free_mb: Math.round(freeGb * GB), total_mb: Math.round(totalGb * GB), level, where };
}

function rep(d: Disk | undefined, label = ""): CapabilityReport {
  const headroom: Record<string, unknown> = {
    cpu: { level: "ok", free_cores: 8, util_pct: 20 },
    memory: { free_mb: 8000, reserve_mb: 1024, available_mb: 10035, level: "ok" },
    room_for: 3,
    heavy: [],
  };
  if (d !== undefined) headroom.disk = d;
  return { label, ram_mb: 16384, cpu: { cores: 10 }, headroom, seat: { here: true, why: "" } } as unknown as CapabilityReport;
}

function peer(device: string, d: Disk | undefined, over: Partial<PeerEntry> = {}): PeerEntry {
  return { device, host: device, ok: true, stale: false, supported: true, rtt_ms: 3, error: "", report: rep(d), ...over };
}

function dev(device: string, over: Partial<Device> = {}): Device {
  return { device, host: device, connected: true, member: true, ...over };
}

function world(selfDisk: Disk | undefined, others: Array<[string, Disk | undefined, Partial<Device>?, Partial<PeerEntry>?]> = []) {
  const resp: DevicesResponse = { self: { device: "laptop", host: "laptop" }, devices: others.map(([k, , o]) => dev(k, o)) };
  const placement = {
    self: rep(selfDisk),
    peers: others.map(([k, d, , p]) => peer(k, d, p)),
    auto: "on",
    auto_move: "ask",
    active: true,
  } as unknown as PlacementDevices;
  return { resp, placement, rows: diskRows(resp, placement) };
}

describe("one formatter for sizes", () => {
  it("says MB under 1 GB, one decimal under 10 GB, whole GB, then TB", () => {
    expect(fmtMb(215)).toBe("215 MB");
    expect(fmtMb(1.4 * GB)).toBe("1.4 GB");
    expect(fmtMb(6.1 * GB)).toBe("6.1 GB");
    expect(fmtMb(35 * GB)).toBe("35 GB");
    expect(fmtMb(212 * GB)).toBe("212 GB");
    expect(fmtMb(1900 * GB)).toBe("1.9 TB");
    expect(fmtMb(12 * 1024 * GB)).toBe("12 TB");
  });
});

describe("the bar's words", () => {
  it("one computer: only the number and free", () => {
    const { rows } = world(disk(212, 460));
    const v = diskItemView(rows)!;
    expect(v.text).toBe("212 GB free");
    expect(v.label).toBe("Free disk space: 212 GB free.");
  });

  it("one computer low or almost full says so in words and tone", () => {
    const low = diskItemView(world(disk(6.1, 256, "low")).rows)!;
    expect(low.text).toBe("6.1 GB free, low");
    expect(low.parts[0].tone).toBe("warn");
    const crit = diskItemView(world({ free_mb: 900, total_mb: 256 * GB, level: "critical", where: "this disk" }).rows)!;
    expect(crit.text).toBe("900 MB free, almost full");
    expect(crit.parts[0].tone).toBe("crit");
  });

  it("two computers: this computer, then the other by its short name", () => {
    const { rows } = world(disk(212, 460), [["mac-mini", disk(35, 228)]]);
    const v = diskItemView(rows)!;
    expect(v.text).toBe("This computer 212 GB · mac-mini 35 GB");
    expect(v.label).toBe("Free disk space: this computer 212 GB free, mac-mini 35 GB free.");
    expect(v.parts.map((p) => p.tone)).toEqual(["", ""]);
  });

  it("a low computer is amber on its own part only, and says low", () => {
    const { rows } = world(disk(212, 460), [["mac-mini", disk(6.1, 228, "low")]]);
    const v = diskItemView(rows)!;
    expect(v.text).toBe("This computer 212 GB · mac-mini 6.1 GB low");
    expect(v.parts.map((p) => p.tone)).toEqual(["", "warn"]);
    expect(v.label).toContain("mac-mini 6.1 GB free (low)");
  });

  it("five computers: this one plus those low, then +N", () => {
    const { rows } = world(disk(212, 460), [
      ["mac-mini", disk(35, 228)],
      ["rig", disk(1.2, 476, "critical", "Windows drive C:")],
      ["build-box", disk(80, 500)],
      ["spare", disk(400, 1000)],
    ]);
    const v = diskItemView(rows)!;
    expect(v.text).toBe("This computer 212 GB · rig 1.2 GB almost full +3");
    expect(v.more).toBe(3);
    expect(v.parts.map((p) => p.tone)).toEqual(["", "crit"]);
  });

  it("three computers are all shown", () => {
    const { rows } = world(disk(212, 460), [
      ["mac-mini", disk(35, 228)],
      ["rig", disk(90, 476)],
    ]);
    expect(diskItemView(rows)!.text).toBe("This computer 212 GB · mac-mini 35 GB · rig 90 GB");
  });

  it("a computer that doesn't report is left out of the words, named in the label", () => {
    const { rows } = world(disk(212, 460), [
      ["mac-mini", disk(35, 228)],
      ["rig", undefined],
      ["old-box", disk(10, 20), { connected: false }],
    ]);
    const v = diskItemView(rows)!;
    expect(v.text).toBe("This computer 212 GB · mac-mini 35 GB");
    expect(v.label).toBe("Free disk space: this computer 212 GB free, mac-mini 35 GB free. rig, old-box don't report.");
  });

  it("nothing reports: the item is not drawn", () => {
    expect(diskItemView(world(undefined).rows)).toBeNull();
    expect(diskItemView(world(null, [["rig", undefined]]).rows)).toBeNull();
  });

  it("folded: first this computer plus any low one, then the lowest number alone", () => {
    const { rows } = world(disk(212, 460), [
      ["mac-mini", disk(35, 228)],
      ["rig", disk(6.1, 476, "low")],
    ]);
    expect(diskItemView(rows, null)!.text).toBe("This computer 212 GB · mac-mini 35 GB · rig 6.1 GB low");
    expect(diskItemView(rows, "some")!.text).toBe("This computer 212 GB · rig 6.1 GB low +1");
    const least = diskItemView(rows, "least")!;
    expect(least.text).toBe("6.1 GB low");
    expect(least.parts[0].tone).toBe("warn");
    // The label still names every computer.
    expect(least.label).toContain("mac-mini 35 GB free");
  });

  it("draws each part in its own tone", () => {
    const { rows } = world(disk(212, 460), [["mac-mini", disk(1.5, 228, "critical")]]);
    const html = renderToStaticMarkup(createElement(DiskWords, { view: diskItemView(rows)! }));
    expect(html).toContain('<span class="mf-disk-part">This computer 212 GB</span>');
    expect(html).toContain('<span class="mf-disk-part" data-tone="crit">mac-mini 1.5 GB almost full</span>');
  });
});

describe("a report with no disk reads as not known", () => {
  it("an older MindFlock (no disk) and an unreadable one", () => {
    const { rows } = world(disk(100, 200), [
      ["old", undefined],
      ["blind", { free_mb: null, total_mb: null, level: "unknown", where: "" }],
      ["gone", disk(5, 10), { connected: false }],
      ["quiet", disk(5, 10), {}, { stale: true }],
    ]);
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(by.old.note).toBe(OLDER);
    expect(by.old.freeMb).toBeNull();
    expect(by.blind.note).toBe(UNREADABLE);
    expect(by.gone.note).toBe(NOT_CONNECTED);
    expect(by.quiet.note).toBe(NOT_REPORTING);
    for (const k of ["old", "blind", "gone", "quiet"]) expect(diskLine(by[k])).not.toMatch(/\d/);
  });

  it("junk from a peer is not shown as a number", () => {
    const { rows } = world(disk(100, 200), [["odd", { free_mb: "lots", total_mb: -1, level: "full", where: "<b>" } as unknown as Disk]]);
    expect(rows[1].freeMb).toBeNull();
  });
});

describe("the Disk space popover", () => {
  const { rows } = world(disk(212, 460), [
    ["mac-mini", disk(6.1, 228, "low")],
    ["rig", disk(1.4, 476, "critical", "Windows drive C:")],
    ["old", undefined],
    ["gone", undefined, { connected: false }],
  ]);
  const html = renderToStaticMarkup(createElement(DiskPopoverBody, { rows }));

  it("each computer: free of total, a meter, the drive that limits it", () => {
    expect(html).toContain("212 GB free of 460 GB");
    expect(html).toContain("Low: 6.1 GB free of 228 GB");
    expect(html).toContain("Almost full: 1.4 GB free of 476 GB");
    expect(html).toContain("Counted on Windows drive C:, which holds its Linux disk");
    expect(html).toContain("This MindFlock is older and doesn&#x27;t say");
    expect(html).toContain("Not connected");
    expect(html.match(/class="mf-disk-meter"/g)?.length).toBe(3);
    expect(usedPct(rows[0])).toBe(54);
  });

  it("another low computer gets words, not a made-up door", () => {
    expect(html).toContain("Clean up from its own Settings › Disk cleanup");
    expect(cleanupElsewhere(rows[1])).toBe("Clean up from its own Settings › Disk cleanup");
    expect(cleanupElsewhere(rows[0])).toBe("");
    expect(whereLine(rows[0])).toBe("");
  });

  it("tones the row of a low computer", () => {
    expect(html).toMatch(/data-device="mac-mini"[^>]*data-tone="warn"/);
    expect(html).toMatch(/data-device="rig"[^>]*data-tone="crit"/);
  });

  it("its footer opens Settings › Disk cleanup", () => {
    const f = diskFooter();
    expect(f.map((r) => r.label)).toEqual(["Clean up this computer"]);
  });
});

describe("Linux's disk file only grows (WSL)", () => {
  it("says what it holds for nothing, with a link to how to compact it", () => {
    const d = { ...disk(40, 1007)!, held_mb: 140 * GB };
    const { rows } = world(d, [["mac-mini", disk(35, 228)]]);
    expect(heldLine(rows[0])).toBe("Linux's disk file holds 140 GB it no longer uses. Windows gets it back only when the file is compacted.");
    const html = renderToStaticMarkup(createElement(DiskPopoverBody, { rows }));
    expect(html).toContain("holds 140 GB it no longer uses");
    expect(html).toContain('class="linklike">How to compact it</button>');
    expect(html.match(/data-held/g)?.length).toBe(1);
    expect(COMPACT_DOC).toBe("web-ui.md#give-windows-back-the-space-of-the-linux-disk-file");
  });

  it("says nothing without a number, and never in the bar", () => {
    const { rows } = world({ ...disk(40, 1007)!, held_mb: null });
    expect(heldLine(rows[0])).toBe("");
    const held = world({ ...disk(40, 1007)!, held_mb: 140 * GB }).rows;
    expect(diskItemView(held)!.text).toBe("40 GB free");
    expect(diskItemView(held)!.label).not.toContain("disk file");
  });

  it("the docs section the link opens exists", () => {
    const doc = repoFile("docs/web-ui.md");
    expect(doc).toContain("### Give Windows back the space of the Linux disk file");
  });
});

describe("where the item lives", () => {
  it("first in the bottom bar's left zone, before the session's facts", () => {
    const spec = barItem(DISK_ITEM_ID)!;
    expect(spec.bar).toBe("bottom");
    expect(spec.zone).toBe("left");
    expect(spec.popover?.title).toBe("Disk space");
    const left = barItems("bottom").filter((it) => it.zone === "left").map((it) => it.id);
    expect(left.indexOf(DISK_ITEM_ID)).toBeLessThan(left.indexOf(BRANCH_ITEM_ID));
    expect(left[0]).toBe(DISK_ITEM_ID);
  });

  it("folds twice, both before the session's facts", () => {
    const spec = barItem(DISK_ITEM_ID)!;
    expect(foldRules(spec).map((r) => r.step)).toEqual([FOLD.diskSome, FOLD.diskLeast]);
    expect(FOLD.diskLeast).toBeLessThan(FOLD.sessionFacts);
    expect(foldedAs(spec, 0)).toBeNull();
    expect(foldedAs(spec, FOLD.diskSome)).toBe("short");
    expect(diskFoldOf(FOLD.diskSome)).toBe("some");
    expect(diskFoldOf(FOLD.diskLeast)).toBe("least");
    expect(diskFoldOf(FOLD.sessionFacts)).toBe("least");
    expect(diskFoldOf(null)).toBeNull();
  });

  it("colours with the existing tokens only", () => {
    const sheet = css("components/bars/items/disk/disk.css");
    expect(sheet).toContain("var(--attn-text)");
    expect(sheet).toContain("var(--danger-text)");
    expect(sheet).not.toMatch(/#[0-9a-f]{3,6}\b/i);
  });
});

describe("the Devices popover says the disk beside memory", () => {
  it("Disk 35 GB free, amber when low", () => {
    const { resp, placement } = world(disk(212, 460), [
      ["mac-mini", disk(35, 228)],
      ["rig", disk(6.1, 476, "low")],
      ["old", undefined],
    ]);
    const rows = computerRows(resp, null, placement);
    const by = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(by.laptop.disk).toBe("Disk 212 GB free");
    expect(by["mac-mini"].disk).toBe("Disk 35 GB free");
    expect(by.rig.disk).toBe("Disk 6.1 GB free, low");
    expect(by.rig.diskTone).toBe("warn");
    expect(by.old.disk).toBeNull();
    const html = renderToStaticMarkup(createElement(DevicesPopoverBody, { rows, onTakes: () => {} }));
    expect(html).toContain('<span class="mf-devices-disk" data-tone="warn">Disk 6.1 GB free, low</span>');
    expect(html).toMatch(/Memory [^<]+<span class="mf-devices-sep"> · <\/span><span class="mf-devices-disk">Disk 35 GB free<\/span>/);
  });
});
