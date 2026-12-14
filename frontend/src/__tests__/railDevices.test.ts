/** Device headers on the rail (lib/railDevices): a header per device once the
 * rail's rows come from two or more; none for a rail all on this device. */

import { describe, expect, it } from "vitest";
import { needsCount, showDeviceHeaders } from "../lib/railDevices";
import sidebarSrc from "../components/sidebar/Sidebar.tsx?raw";

describe("showDeviceHeaders", () => {
  it("no headers when every row is on this device", () => {
    expect(showDeviceHeaders({ local: 5, others: [] })).toBe(false);
    // Another device that has no sessions here is not a second device's rows.
    expect(showDeviceHeaders({ local: 5, others: [0, 0] })).toBe(false);
  });

  it("headers once rows come from two or more devices", () => {
    expect(showDeviceHeaders({ local: 5, others: [2] })).toBe(true);
    expect(showDeviceHeaders({ local: 0, others: [2, 1] })).toBe(true);
  });

  it("a header when the only rows are on ONE other device (nothing else would say so)", () => {
    expect(showDeviceHeaders({ local: 0, others: [3] })).toBe(true);
  });

  it("an empty rail has no headers", () => {
    expect(showDeviceHeaders({ local: 0, others: [0] })).toBe(false);
  });
});

describe("needsCount", () => {
  it("counts the titles on the Needs you list", () => {
    expect(needsCount(["a", "laptop::b", "c"], new Set(["laptop::b", "c", "zz"]))).toBe(2);
    expect(needsCount([], new Set(["a"]))).toBe(0);
  });
});

describe("the rail uses it", () => {
  it("groups by the rule, this device first, each header with its needs-you count", () => {
    const src = sidebarSrc as string;
    expect(src).toContain("const grouped = showDeviceHeaders({");
    // This device's header: its sessions plus a route with no session
    // (lib/needsYou needsYouByDevice's ""), so the headers add up to the count.
    expect(src).toContain("needs={localNeeds}");
    expect(src).toContain("needsCount(localRows.map((i) => i.title), needsSet) + needsRows.filter((r) => !r.title).length");
    expect(src).toContain("needs={needsCount(devRows.map((i) => i.title), needsSet)}");
    expect(src).toContain("needs={needsCount(g.rows.map((i) => i.title), needsSet)}");
    // "This device", or another device's host exactly as it reports it (pass-2 m6).
    expect(src).toContain('label={deviceTitle(devices?.self?.host || "", true)}');
    expect(src).toContain("label={deviceTitle(host, false)}");
    // This device's header comes before the other devices' sections.
    expect(src.indexOf('label={deviceTitle(devices?.self?.host || "", true)}')).toBeLessThan(
      src.indexOf("remoteDevs.map((dev, di) =>")
    );
  });
});
