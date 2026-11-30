/** The sidebar's Memory and Usage rows follow the device you are looking at
 * (lib/deviceGauges): the focused session's device when it is another of
 * YOURS, read through the relay; this machine otherwise. */
import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import {
  cantReadText,
  gaugeDeviceFor,
  namespaceDetail,
  rowsOnDevice,
} from "../lib/deviceGauges";
import { machineFromDetail, memoryRowText, type MemoryDetail } from "../components/usage/memoryModel";
import { memoryRowShown } from "../components/usage/OverallMemory";
import MEM from "../components/usage/OverallMemory.tsx?raw";
import USE from "../components/usage/OverallUsage.tsx?raw";
import LIB from "../lib/deviceGauges.ts?raw";

const row = (o: Partial<Instance> & Record<string, unknown> = {}) => ({ title: "s", status: "ready", ...o }) as Instance;

const ROWS = [
  row({ title: "here" }),
  row({ title: "rig::train", device: "rig", device_label: "ML-Rig" }),
  row({ title: "rig::eval", device: "rig", device_label: "ML-Rig", tokens_cost: 2 }),
  row({ title: "ana::fix", device: "ana", device_label: "Ana", remote_peer: true, peer_share: true }),
  row({ title: "mini::x", device: "mini" }),
];

describe("which device the gauges read", () => {
  it("the focused session's device when it is another of yours", () => {
    expect(gaugeDeviceFor(ROWS, "rig::train")).toEqual({ key: "rig", label: "ML-Rig" });
    // No host label: the device key names it.
    expect(gaugeDeviceFor(ROWS, "mini::x")).toEqual({ key: "mini", label: "mini" });
  });

  it("this machine for its own sessions, no focus, an unknown title, or a peer's session", () => {
    expect(gaugeDeviceFor(ROWS, "here")).toBeNull();
    expect(gaugeDeviceFor(ROWS, null)).toBeNull();
    expect(gaugeDeviceFor(ROWS, "gone")).toBeNull();
    expect(gaugeDeviceFor(undefined, "rig::train")).toBeNull();
    // Someone else's machine: its numbers are not ours to read.
    expect(gaugeDeviceFor(ROWS, "ana::fix")).toBeNull();
  });

  it("only that device's rows feed its Session totals", () => {
    expect(rowsOnDevice(ROWS, "rig").map((r) => r.title)).toEqual(["rig::train", "rig::eval"]);
    expect(rowsOnDevice(ROWS, "ana")).toEqual([]);
  });
});

describe("another device's memory", () => {
  const detail: MemoryDetail = {
    system: { total_mb: 32768, available_mb: 16384, level: "ok" },
    sessions: [
      { title: "train", mb: 4000 } as MemoryDetail["sessions"][number],
      { title: "rig::already", mb: 10 } as MemoryDetail["sessions"][number],
    ],
    others: [],
  } as MemoryDetail;

  it("lists its sessions under the titles this server knows them by", () => {
    const got = namespaceDetail(detail, "rig")!;
    expect(got.sessions.map((s) => s.title)).toEqual(["rig::train", "rig::already"]);
    expect(namespaceDetail(null, "rig")).toBeNull();
  });

  it("names the device in the row and its tooltip", () => {
    const m = machineFromDetail(detail.system);
    const t = memoryRowText(m, {}, "ML-Rig");
    expect(t.head).toBe("ML-Rig · Memory 16 / 32 GB");
    expect(t.title).toMatch(/^ML-Rig's memory: 16 \/ 32 GB in use \(50%\)/);
    // This machine: unchanged.
    expect(memoryRowText(m).head).toBe("Memory 16 / 32 GB");
    expect(memoryRowText(m).title).toMatch(/^This machine's memory/);
  });

  it("the low-memory notice opens its own popover while the row reads another device", () => {
    const el = (dev: string | null) =>
      ({ offsetParent: {}, getAttribute: (k: string) => (k === "data-device" ? dev : null) }) as unknown as HTMLElement;
    expect(memoryRowShown(false, el(null))).toBe(true);
    expect(memoryRowShown(false, el("rig"))).toBe(false);
  });
});

describe("a device that can't be read", () => {
  it("says so under its name, never this machine's numbers", () => {
    expect(cantReadText("ML-Rig", "usage").head).toBe("ML-Rig · can't read usage");
    expect(cantReadText("ML-Rig", "memory").head).toBe("ML-Rig · can't read memory");
    expect(cantReadText("ML-Rig", "usage").title).toMatch(/Claude usage/);
  });

  it("the rows show the failure state before any reading, and pause this machine's polls", () => {
    expect(MEM).toContain("if (device && failed)");
    expect(MEM).toContain("useMemoryDetail(detailOn && !dk)");
    expect(MEM).toContain("useMemoryHistory(open && !!detail && !dk)");
    expect(USE).toContain("useUsage(allRows.length > 0 && !dk)");
    expect(USE).toContain('cantReadText(device.label, "usage")');
  });

  it("reads through the relay, one device at a time", () => {
    for (const p of ['"/api/memory"', '"/api/system/memory"', '"/api/memory/history?minutes=60"', '"/api/usage"'])
      expect(LIB).toContain("devicePath(device || \"\", " + p + ")");
    // Keyed by the ONE device shown — never a poll per device.
    expect(LIB).toMatch(/queryKey: \["device-usage", device\]/);
  });
});
