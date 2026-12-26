/**
 * The bottom bar's devices item and working counts (T-016; SPEC §5.5, C13,
 * C14, OD-45, OD-50): `▭ preview-laptop +2` with the red st-offline icon only
 * while a linked computer is not connected, the Devices popover's memory, CPU
 * and switch rows and its three footer rows; `⟨flock⟩ 5 working · 2 queued
 * (· 1 held)` with zero counts left out, the Your agents popover with its
 * "Waiting to start" reasons, and where both items live.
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
  TAKES_LABEL,
  computerRows,
  devicesItemView,
  isLinked,
  linkedDevices,
  otherComputerRow,
  selfName,
  thisComputerRow,
} from "../components/bars/items/devices/devicesItemModel";
import { fleetCounts, fleetItemText, fleetItemTitle, fleetStateRows, heldReason, type FleetRow } from "../components/bars/items/fleet/fleetItemModel";
import { DEVICES_ITEM_ID, DevicesPopoverBody, devicesFooter } from "../components/bars/items/devices/DevicesItem";
import { FLEET_ITEM_ID, FleetPopoverBody } from "../components/bars/items/fleet/FleetItem";
import { FOLD, barItem, barItems, itemInContext, type BarContext } from "../components/bars/registry";
import { code, css } from "./sourceText";

const GB = 1024 * 1024 * 1024;

function dev(device: string, over: Partial<Device> = {}): Device {
  return { device, host: device, connected: true, member: true, ...over };
}

function resp(devices: Device[], host = "preview-laptop"): DevicesResponse {
  return { self: { device: host, host }, devices };
}

function report(over: Omit<Partial<CapabilityReport>, "seat"> & { avail?: number; util?: number; level?: string; seat?: boolean } = {}): CapabilityReport {
  return {
    label: over.label ?? "",
    ram_mb: over.ram_mb ?? 16384,
    cpu: { cores: 10 },
    headroom: {
      cpu: { level: over.level ?? "ok", free_cores: 8, util_pct: over.util ?? 23 },
      memory: { free_mb: 8000, reserve_mb: 1024, available_mb: over.avail ?? 10035, level: "ok" },
      room_for: 3,
      heavy: [],
    },
    seat: { here: over.seat ?? true, why: over.seat === false ? "Taking sessions is off" : "Always on, room to spare" },
  } as unknown as CapabilityReport;
}

function peer(device: string, r: CapabilityReport | null, over: Partial<PeerEntry> = {}): PeerEntry {
  return { device, host: device, ok: true, stale: false, supported: true, rtt_ms: 4, error: "", report: r, ...over };
}

/** 11.8 of 25.4 GB in use (the memory reading is in bytes). */
const READING = {
  level: "ok",
  total: 25.4 * GB,
  available: (25.4 - 11.8) * GB,
  cpu: { level: "ok", util: 31 },
} as unknown as MemoryReading;

describe("the devices item", () => {
  it("is this computer's name, then how many others are linked", () => {
    const v = devicesItemView(resp([dev("mac-mini"), dev("work-pc")]));
    expect(v.text).toBe("preview-laptop +2");
    expect(v.offline).toBe(0);
    expect(v.title).toBe("Your computers: preview-laptop (this one). 2 other computers.");
  });

  it("is just the name with no other computer", () => {
    expect(devicesItemView(resp([])).text).toBe("preview-laptop");
    expect(devicesItemView(resp([])).title).toContain("No other computer is linked");
    // A MindFlock merely seen on the tailnet is not one of yours yet.
    const seen = dev("stranger", { member: false, connected: false, has_token: false, needs_token: true });
    expect(isLinked(seen)).toBe(false);
    expect(devicesItemView(resp([seen])).text).toBe("preview-laptop");
  });

  it("counts a linked computer that is not connected, for the red icon", () => {
    const v = devicesItemView(resp([dev("mac-mini"), dev("work-pc", { connected: false })]));
    expect(v.text).toBe("preview-laptop +2");
    expect(v.offline).toBe(1);
    expect(v.title).toContain("2 other computers, 1 not connected");
  });

  it("never counts this computer among the others, and names it without a server answer", () => {
    expect(linkedDevices(resp([dev("preview-laptop"), dev("mac-mini")])).map((d) => d.device)).toEqual(["mac-mini"]);
    expect(selfName(undefined)).toBe("This computer");
    expect(selfName({ self: { device: "pl", host: "" }, devices: [] })).toBe("pl");
  });
});

describe("the Devices popover", () => {
  it("reads this computer's memory as used / total and its CPU", () => {
    const row = thisComputerRow(resp([]), READING, null);
    expect(row.memory).toBe("Memory 11.8 / 25.4 GB");
    expect(row.cpu).toBe("CPU 31%");
    expect(row.here).toBe(true);
    expect(row.takes).toBeNull(); // no report yet: no switch
  });

  it("falls back to this computer's report when the reading has no numbers", () => {
    const p = { self: report({ ram_mb: 26010, avail: 13926, util: 12, seat: false }), peers: [] } as unknown as PlacementDevices;
    const row = thisComputerRow(resp([]), null, p);
    expect(row.memory).toBe("Memory 11.8 / 25.4 GB");
    expect(row.cpu).toBe("CPU 12%");
    expect(row.takes).toBe(false);
  });

  it("reads another computer from its fresh report, never stale numbers", () => {
    const all = [dev("mac-mini")];
    const fresh = otherComputerRow(all[0], all, peer("mac-mini", report({ label: "mac-mini" })));
    expect(fresh.memory).toBe("Memory 6.2 / 16 GB");
    expect(fresh.cpu).toBe("CPU 23%");
    expect(fresh.takes).toBe(true);
    expect(fresh.note).toBe("");
    const stale = otherComputerRow(all[0], all, peer("mac-mini", report(), { stale: true }));
    expect(stale.memory).toBeNull();
    expect(stale.note).toBe("Not reporting");
    const gone = otherComputerRow(dev("work-pc", { connected: false }), all, peer("work-pc", report()));
    expect(gone.note).toBe("Not connected");
    expect(gone.memory).toBeNull();
  });

  it("takes the person's switch over the report's seat, as Settings reads it", () => {
    const r = resp([dev("mac-mini"), dev("air")]);
    const p = { peers: [peer("mac-mini", report()), peer("air", report())] } as unknown as PlacementDevices;
    const rows = computerRows(r, READING, p, { "mac-mini": { takes: false }, air: { takes: true } });
    expect(rows.find((x) => x.key === "mac-mini")?.takes).toBe(false);
    expect(rows.find((x) => x.key === "air")?.takes).toBe(true);
  });

  it("lists this computer first, then the connected ones, then the rest", () => {
    const r = resp([dev("work-pc", { connected: false }), dev("mac-mini"), dev("air")]);
    const rows = computerRows(r, READING, { peers: [peer("mac-mini", report())] } as unknown as PlacementDevices);
    expect(rows.map((x) => x.name)).toEqual(["preview-laptop", "air", "mac-mini", "work-pc"]);
  });

  it("draws each computer with its Memory and CPU rows, and another computer's switch, live", () => {
    const rows = computerRows(resp([dev("mac-mini"), dev("work-pc", { connected: false })]), READING, {
      self: report({ seat: false }),
      peers: [peer("mac-mini", report())],
    } as unknown as PlacementDevices);
    const html = renderToStaticMarkup(createElement(DevicesPopoverBody, { rows, onTakes: () => {} }));
    expect(html).toContain("Memory 11.8 / 25.4 GB");
    expect(html).toContain("CPU 31%");
    expect(html).toContain("this one");
    expect(html).toContain(TAKES_LABEL);
    expect(TAKES_LABEL).toBe("Takes sessions when another runs short");
    // A control nobody can press never stays: the other computer's switch
    // works (the tick Settings › Your computers keeps), and this computer,
    // whose own is not a choice made here, has none.
    const switches = html.match(/role="switch"[^>]*/g) || [];
    expect(switches.length).toBe(1);
    for (const s of switches) expect(s).not.toContain("disabled");
    // The computer that is not connected says so with the red icon.
    expect(html).toContain('data-icon="st-offline"');
    expect(html).toContain("Not connected");
  });

  it("ends with This computer, Add a computer… and Your phone…", () => {
    const rows = devicesFooter(() => {});
    expect(rows.map((r) => r.label)).toEqual(["This computer", "Add a computer…", "Your phone…"]);
  });
});

function row(title: string, over: Partial<FleetRow> = {}): FleetRow {
  return { title, activity: "idle", ...over } as FleetRow;
}

const working = (t: string) => row(t, { activity: "working" });
const queued = (t: string, why = "memory", position = 1) =>
  row(t, { activity: "offline", waiting_for_memory: { id: t, title: t, kind: "spawn", since: 0, reason: "", position, why } as never });

describe("the working counts", () => {
  it("reads 5 working · 2 queued", () => {
    const c = fleetCounts([working("a"), working("b"), working("c"), working("d"), working("e"), queued("f"), queued("g", "cap", 2), row("h")]);
    expect(fleetItemText(c)).toBe("5 working · 2 queued");
    expect(fleetItemTitle(c)).toBe("Your agents: 5 agents working, 2 waiting to start");
  });

  it("leaves a count of 0 out, and draws nothing with nothing to count", () => {
    expect(fleetItemText(fleetCounts([working("a"), row("b")]))).toBe("1 working");
    expect(fleetItemText(fleetCounts([row("a"), row("b")]))).toBeNull();
    expect(fleetItemText(fleetCounts([]))).toBeNull();
    expect(fleetItemText(fleetCounts([queued("q")]))).toBe("0 working · 1 queued");
  });

  it("adds the held workers, and a gate start that has no row yet", () => {
    const held = row("worker-ui", { order: { state: "held", word: "Waits", detail: "", after: ["worker-api"], fence: null } });
    const c = fleetCounts([working("lead"), held, queued("f")], [
      { title: "f", why: "memory", position: 1 },
      { title: "ticket-42", why: "queue", position: 2 },
    ]);
    expect(fleetItemText(c)).toBe("1 working · 2 queued · 1 held");
    expect(c.waiting.map((w) => [w.name, w.reason])).toEqual([
      ["worker-ui", "Waits for worker-api"],
      ["f", "Waiting for memory"],
      ["ticket-42", "Queued — 1 ahead"],
    ]);
  });

  it("never counts a session shared from someone else's computer, or a placeholder", () => {
    expect(fleetItemText(fleetCounts([working("mine"), row("theirs", { activity: "working", peer_share: true }), row("p", { activity: "working", pending: true })]))).toBe(
      "1 working",
    );
  });

  it("says why a held worker waits in its lead's words first", () => {
    expect(heldReason({ state: "held", word: "Held", detail: "After worker-api finishes", after: ["worker-api"], fence: null })).toBe("After worker-api finishes");
    expect(heldReason({ state: "held", word: "", detail: "", after: [], fence: null })).toBe("Waits for its turn");
  });

  it("opens Your agents: the counts by state, then Waiting to start with each reason", () => {
    const c = fleetCounts([working("a"), queued("search-index"), row("z", { activity: "offline", sleeping: { since: 0 } as never })]);
    expect(fleetStateRows(c).map((r) => r.text)).toEqual(["1 working", "1 queued", "1 asleep"]);
    const html = renderToStaticMarkup(createElement(FleetPopoverBody, { counts: c }));
    expect(html).toContain("Waiting to start");
    expect(html).toContain("search-index");
    expect(html).toContain("Waiting for memory");
    expect(html).toContain('data-icon="st-working"');
    // No "need you" count: it lives only on the Needs you tab.
    expect(html).not.toMatch(/need you/i);
  });

  it("has no Waiting to start section when nothing waits", () => {
    const html = renderToStaticMarkup(createElement(FleetPopoverBody, { counts: fleetCounts([working("a")]) }));
    expect(html).not.toContain("Waiting to start");
  });
});

describe("where the two items live", () => {
  const ctx = (view: BarContext["view"]): BarContext => ({ view, session: null });

  it("both sit at the bottom bar's right, working counts before devices, before memory and usage", async () => {
    await import("../components/bars/items/memory/MemoryItem");
    await import("../components/bars/items/usage/UsageItem");
    expect(barItem(FLEET_ITEM_ID)).toMatchObject({ bar: "bottom", zone: "right", optional: true, label: "Working counts" });
    expect(barItem(DEVICES_ITEM_ID)).toMatchObject({ bar: "bottom", zone: "right", optional: true, label: "Computers" });
    expect(barItem(DEVICES_ITEM_ID)?.foldAs).toEqual({ step: FOLD.deviceName, to: "icon" });
    expect(barItem(FLEET_ITEM_ID)?.popover?.title).toBe("Your agents");
    const order = barItems("bottom")
      .filter((it) => it.zone === "right")
      .map((it) => it.id);
    expect(order.indexOf(FLEET_ITEM_ID)).toBeLessThan(order.indexOf(DEVICES_ITEM_ID));
    expect(order.indexOf(DEVICES_ITEM_ID)).toBeLessThan(order.indexOf("bottom.usage"));
  });

  it("shows on every view (SPEC §5.5: the working count only at the bottom)", () => {
    for (const view of ["terminals", "routes", "needs-you", "incoming", "reports", "settings"] as const) {
      expect(itemInContext(barItem(FLEET_ITEM_ID)!, ctx(view))).toBe(true);
      expect(itemInContext(barItem(DEVICES_ITEM_ID)!, ctx(view))).toBe(true);
    }
  });

  it("the bottom bar loads both, and they read existing stores only", () => {
    const bar = code("components/bars/BottomBar.tsx");
    expect(bar).toContain('import "./items/fleet/FleetItem";');
    expect(bar).toContain('import "./items/devices/DevicesItem";');
    const src = code("components/bars/items/devices/DevicesItem.tsx") + code("components/bars/items/fleet/FleetItem.tsx");
    expect(src).not.toMatch(/api\(\s*["'`]/);
    expect(src).toContain("useDevices");
    expect(src).toContain("placementApi.devices");
    expect(src).toContain("useInstances");
  });

  it("sizes and colours through tokens", () => {
    for (const f of ["components/bars/items/devices/devices.css", "components/bars/items/fleet/fleet.css"]) {
      const s = css(f);
      expect(s).not.toMatch(/font-size:\s*\d/);
      expect(s).not.toMatch(/#[0-9a-f]{3,6}\b/i);
    }
  });
});
