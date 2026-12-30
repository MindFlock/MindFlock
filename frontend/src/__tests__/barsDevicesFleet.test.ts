/**
 * The bottom bar's working counts beside its computer item (T-016; SPEC
 * §5.5, C13, C14, OD-45, OD-50; the computer item itself: barComputer.test),
 * which computers are linked; `⟨flock⟩ 5 working · 2 queued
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

import type { Device, DevicesResponse } from "../api/types";
import { isLinked, linkedDevices, selfName } from "../components/bars/items/devices/devicesItemModel";
import { fleetCounts, fleetItemText, fleetItemTitle, fleetStateRows, heldReason, type FleetRow } from "../components/bars/items/fleet/fleetItemModel";
import { FLEET_ITEM_ID, FleetPopoverBody } from "../components/bars/items/fleet/FleetItem";
import { COMPUTER_ITEM_ID } from "../components/bars/items/computer/ComputerItem";
import { FOLD, barItem, barItems, itemInContext, type BarContext } from "../components/bars/registry";
import { code, css } from "./sourceText";

function dev(device: string, over: Partial<Device> = {}): Device {
  return { device, host: device, connected: true, member: true, ...over };
}

function resp(devices: Device[], host = "preview-laptop"): DevicesResponse {
  return { self: { device: host, host }, devices };
}

describe("your linked computers", () => {
  it("a MindFlock merely seen on the tailnet is not one of yours yet", () => {
    const seen = dev("stranger", { member: false, connected: false, has_token: false, needs_token: true });
    expect(isLinked(seen)).toBe(false);
    expect(isLinked(dev("rig", { connected: false }))).toBe(true);
    expect(linkedDevices(resp([seen, dev("mac-mini")])).map((d) => d.device)).toEqual(["mac-mini"]);
  });

  it("never counts this computer among the others, and names it without a server answer", () => {
    expect(linkedDevices(resp([dev("preview-laptop"), dev("mac-mini")])).map((d) => d.device)).toEqual(["mac-mini"]);
    expect(selfName(undefined)).toBe("This computer");
    expect(selfName({ self: { device: "pl", host: "" }, devices: [] })).toBe("pl");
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
      ["f", "Waits · memory"],
      ["ticket-42", "Waits its turn · 1 ahead"],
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

  it("opens Your agents: the counts by state, then Waits to start with each reason", () => {
    const c = fleetCounts([working("a"), queued("search-index"), row("z", { activity: "offline", sleeping: { since: 0 } as never })]);
    expect(fleetStateRows(c).map((r) => r.text)).toEqual(["1 working", "1 queued", "1 asleep"]);
    const html = renderToStaticMarkup(createElement(FleetPopoverBody, { counts: c }));
    expect(html).toContain("Waits to start");
    expect(html).toContain("search-index");
    expect(html).toContain("Waits · memory");
    expect(html).toContain('data-icon="st-working"');
    // No "need you" count: it lives only on the Needs you tab.
    expect(html).not.toMatch(/need you/i);
  });

  it("has no Waits to start section when nothing waits", () => {
    const html = renderToStaticMarkup(createElement(FleetPopoverBody, { counts: fleetCounts([working("a")]) }));
    expect(html).not.toContain("Waits to start");
  });
});

describe("where the two items live", () => {
  const ctx = (view: BarContext["view"]): BarContext => ({ view, session: null });

  it("both sit at the bottom bar's right, working counts before the computer, before usage", async () => {
    await import("../components/bars/items/usage/UsageItem");
    expect(barItem(FLEET_ITEM_ID)).toMatchObject({ bar: "bottom", zone: "right", optional: true, label: "Working counts" });
    expect(barItem(COMPUTER_ITEM_ID)).toMatchObject({ bar: "bottom", zone: "right", optional: true, label: "Computers" });
    expect(barItem(COMPUTER_ITEM_ID)?.foldAs).toEqual({ step: FOLD.computerWords, to: "short" });
    expect(barItem(FLEET_ITEM_ID)?.popover?.title).toBe("Your agents");
    const order = barItems("bottom")
      .filter((it) => it.zone === "right")
      .map((it) => it.id);
    expect(order.indexOf(FLEET_ITEM_ID)).toBeLessThan(order.indexOf(COMPUTER_ITEM_ID));
    expect(order.indexOf(COMPUTER_ITEM_ID)).toBeLessThan(order.indexOf("bottom.usage"));
  });

  it("shows on every view (SPEC §5.5: the working count only at the bottom)", () => {
    for (const view of ["terminals", "routes", "needs-you", "incoming", "reports", "settings"] as const) {
      expect(itemInContext(barItem(FLEET_ITEM_ID)!, ctx(view))).toBe(true);
      expect(itemInContext(barItem(COMPUTER_ITEM_ID)!, ctx(view))).toBe(true);
    }
  });

  it("the bottom bar loads both, and they read existing stores only", () => {
    const bar = code("components/bars/BottomBar.tsx");
    expect(bar).toContain('import "./items/fleet/FleetItem";');
    expect(bar).toContain('import "./items/computer/ComputerItem";');
    const src = code("components/bars/items/computer/ComputerItem.tsx") + code("components/bars/items/fleet/FleetItem.tsx");
    expect(src).not.toMatch(/api\(\s*["'`]/);
    expect(src).toContain("useDevices");
    expect(src).toContain("placementApi.devices");
    expect(src).toContain("useInstances");
  });

  it("sizes and colours through tokens", () => {
    for (const f of ["components/bars/items/computer/computer.css", "components/bars/items/fleet/fleet.css"]) {
      const s = css(f);
      expect(s).not.toMatch(/font-size:\s*\d/);
      expect(s).not.toMatch(/#[0-9a-f]{3,6}\b/i);
    }
  });
});
