/**
 * The This computer popover (T-109; SPEC §13.1 "What you see", §5.5): the
 * one sentence first (calm: "All fine. Nothing to do."; short: what slept
 * and which session moves next, with Don't move it), the two meters with
 * only the short one amber, the four steps with done / current marks (sleep
 * muted for CPU), Biggest sessions here with one action each, Your other
 * computers, and the bar item's "Eased · 1 moved".
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const apiMock = vi.hoisted(() => vi.fn());
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: apiMock,
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import type { MemoryReading } from "../api/types";
import type { PlacementDevices, PeerEntry } from "../lib/placement";
import {
  CALM_LEAD,
  biggestOf,
  idleAwake,
  leadOf,
  memoryParts,
  meters,
  nextMove,
  otherComputers,
  otherLead,
  otherLine,
  staysWanted,
  stepsOf,
  takers,
  type HereSession,
  type ThisComputerInput,
} from "../components/bars/items/memory/thisComputerModel";
import { EASED_MS, easedMoved, memoryItemState } from "../components/bars/items/memory/memoryItemModel";
import { ThisComputerBody, dontMove, moveTo, type ThisComputerView } from "../components/bars/items/memory/MemoryPopover";
import { devicesFooter } from "../components/bars/items/devices/DevicesItem";
import MEM_ITEM from "../components/bars/items/memory/MemoryItem.tsx?raw";
import DEV_ITEM from "../components/bars/items/devices/DevicesItem.tsx?raw";
import POPOVER from "../components/bars/items/memory/MemoryPopover.tsx?raw";

const GB = 1024 * 1024 * 1024;

function reading(over: Partial<MemoryReading> & { cpuLevel?: string; util?: number } = {}): MemoryReading {
  const { cpuLevel = "ok", util = 34, ...rest } = over;
  return {
    level: "ok",
    total: 25.4 * GB,
    available: 3 * GB,
    cpu: { level: cpuLevel, util } as MemoryReading["cpu"],
    ...rest,
  } as MemoryReading;
}

function peer(device: string, label: string, over: Partial<PeerEntry> = {}, mem = "ok", availMb = 9.8 * 1024): PeerEntry {
  return {
    device,
    host: device,
    ok: true,
    stale: false,
    supported: true,
    rtt_ms: 4,
    error: "",
    report: {
      label,
      ram_mb: 16 * 1024,
      headroom: { memory: { available_mb: availMb, level: mem, free_mb: availMb, reserve_mb: 0 }, cpu: { level: "ok", util_pct: 12, free_cores: 4 }, room_for: 3, heavy: [] },
      seat: { here: true, why: "" },
      tags: [],
    } as unknown as PeerEntry["report"],
    ...over,
  };
}

const PLACEMENT = {
  self: {} as PlacementDevices["self"],
  peers: [peer("mini", "mac-mini"), peer("wpc", "work-pc", {}, "low", 0.6 * 1024)],
  auto: "on",
  auto_move: "ask",
  active: true,
} as PlacementDevices;
const TARGETS = { mini: { takes: true, always_on: true }, wpc: { takes: true } };

const SESSIONS: HereSession[] = [
  { title: "api-auth", agent: "claude", state: "working" },
  { title: "billing-export", agent: "claude", state: "idle" },
  { title: "flaky-ci", agent: "codex", state: "working" },
  { title: "docs-refresh", agent: "claude", state: "working" },
  { title: "search-index", agent: "claude", state: "asleep", sleptForMemory: true },
  { title: "release-notes", agent: "claude", state: "asleep", sleptForMemory: true },
];

const DETAIL = {
  system: { total_mb: 25.4 * 1024, available_mb: 3 * 1024, level: "low" },
  sessions: [
    { title: "api-auth", mb: 3.1 * 1024 },
    { title: "billing-export", mb: 2.2 * 1024 },
    { title: "flaky-ci", mb: 2.0 * 1024 },
    { title: "docs-refresh", mb: 2.3 * 1024 },
  ],
  others: [],
};

function tight(over: Partial<ThisComputerInput> = {}): ThisComputerInput {
  return {
    reading: reading({ level: "low" }),
    detail: DETAIL,
    selfMb: 0.8 * 1024,
    placement: PLACEMENT,
    targets: TARGETS,
    proposals: [{ id: "p1", title: "docs-refresh", device: "mini", label: "mac-mini", reason: "memory is low", at: 10 }],
    moves: [],
    sessions: SESSIONS,
    stays: { "api-auth": "dev server on :5173", "flaky-ci": "", "docs-refresh": "" },
    ...over,
  };
}

beforeEach(() => apiMock.mockReset());

describe("the one sentence first", () => {
  it("calm: All fine. Nothing to do., and nothing to change", () => {
    const lead = leadOf({ reading: reading(), sessions: SESSIONS });
    expect(lead).toEqual({ text: CALM_LEAD, keep: null });
    expect(CALM_LEAD).toBe("All fine. Nothing to do.");
  });

  it("memory tight: names what slept and which session moves next, with Don't move it", () => {
    const lead = leadOf(tight());
    expect(lead.text).toBe("Memory is tight. MindFlock put 2 idle sessions to sleep. Next, docs-refresh can move to mac-mini.");
    expect(lead.keep).toMatchObject({ kind: "proposal", id: "p1", title: "docs-refresh" });
  });

  it("the sessions this episode put to sleep count once, with those still asleep for memory", () => {
    const lead = leadOf(tight({ episode: { open: { slept: ["search-index", "old-one"] } } }));
    expect(lead.text).toContain("MindFlock put 3 idle sessions to sleep.");
  });

  it("a move already on its way says it goes at its next pause, and has no button", () => {
    const lead = leadOf(tight({ proposals: [], moves: [{ id: "m1", title: "flaky-ci", device: "mini", state: "running", auto: true }] }));
    expect(lead.text).toBe("Memory is tight. MindFlock put 2 idle sessions to sleep. Next, flaky-ci moves to mac-mini at its next pause.");
    expect(lead.keep).toBeNull();
  });

  it("a proposal for a session on another computer is not this computer's next move", () => {
    expect(nextMove({ ...tight(), proposals: [{ id: "x", title: "elsewhere", device: "mini", label: "mac-mini", reason: "", at: 1 }] })).toBeNull();
  });

  it("CPU busy: names the waiting starts", () => {
    const r = reading({ cpuLevel: "busy", util: 97, gate: { queued: [{}, {}] } as unknown as MemoryReading["gate"] });
    const lead = leadOf(tight({ reading: r, proposals: [{ id: "p2", title: "flaky-ci", device: "mini", label: "mac-mini", reason: "cpu", at: 1 }] }));
    expect(lead.text).toBe("CPU is busy. New starts wait (2 queued). Next, flaky-ci can move to mac-mini.");
  });

  it("never offers Let it move", () => {
    expect(POPOVER).not.toMatch(/Let it move/);
    expect(POPOVER).toContain("Don't move it");
  });
});

describe("the two meters", () => {
  it("only the one that is short is amber", () => {
    const [mem, cpu] = meters(reading({ level: "low" }));
    expect(mem).toMatchObject({ label: "Memory", text: "22.4 of 25.4 GB", hot: true, pct: 88 });
    expect(cpu).toMatchObject({ label: "CPU", text: "34%", hot: false });
    const busy = meters(reading({ cpuLevel: "overloaded", util: 97 }));
    expect(busy.map((m) => m.hot)).toEqual([false, true]);
  });

  it("under Memory, what the memory is", () => {
    expect(memoryParts(reading({ level: "low" }), DETAIL, 0.8 * 1024)).toBe("Sessions 9.6 GB · MindFlock 0.8 GB · everything else 12.0 GB");
    expect(memoryParts(reading(), null)).toBe("");
  });
});

describe("What MindFlock does, gentlest first", () => {
  it("none while calm", () => {
    expect(stepsOf({ reading: reading(), sessions: SESSIONS })).toEqual([]);
  });

  it("memory: starts wait and sleep are done, the move is the step it is on", () => {
    const steps = stepsOf(tight());
    expect(steps.map((s) => s.text)).toEqual(["New starts wait", "Idle sessions sleep", "Sessions move to mac-mini", "New turns pause"]);
    expect(steps.map((s) => s.done)).toEqual([true, true, false, false]);
    expect(steps.map((s) => s.now)).toEqual([false, false, true, false]);
    expect(steps[1].note).toBe("2 asleep");
    expect(steps[2].note).toBe("docs-refresh next");
  });

  it("CPU: sleep is muted, never marked done", () => {
    const steps = stepsOf(tight({ reading: reading({ cpuLevel: "busy" }) }));
    expect(steps[1]).toMatchObject({ done: false, na: true, note: "frees memory, not CPU" });
  });

  it("names the computer that takes sessions, always on first; a tight one is never a target", () => {
    expect(takers(PLACEMENT, TARGETS).map((c) => c.name)).toEqual(["mac-mini"]);
    expect(stepsOf(tight({ placement: null }))[2].text).toBe("Sessions move to another computer");
  });
});

describe("Biggest sessions here", () => {
  it("memory: the biggest awake ones, each with its action, then the ones asleep with Wake", () => {
    const rows = biggestOf(tight());
    expect(rows.map((r) => [r.title, r.amount, r.action.kind])).toEqual([
      ["api-auth", "3.1 GB", "stays"],
      ["docs-refresh", "2.3 GB", "move"],
      ["billing-export", "2.2 GB", "sleep"],
      ["flaky-ci", "2.0 GB", "move"],
      ["search-index", "asleep", "wake"],
      ["release-notes", "asleep", "wake"],
    ]);
    expect(rows[0].action).toEqual({ kind: "stays", why: "dev server on :5173" });
    expect(rows[1].action).toEqual({ kind: "move", device: "mini", label: "mac-mini" });
  });

  it("CPU: ranked by CPU, never Sleep", () => {
    const r = reading({
      cpuLevel: "busy",
      long_commands: [
        { title: "flaky-ci", cpu_pct: 180 },
        { title: "api-auth", cpu_pct: 40 },
      ] as unknown as MemoryReading["long_commands"],
    });
    const rows = biggestOf(tight({ reading: r }));
    expect(rows.map((x) => [x.title, x.amount])).toEqual([
      ["flaky-ci", "180% CPU"],
      ["api-auth", "40% CPU"],
      ["docs-refresh", ""],
    ]);
    expect(rows.some((x) => x.action.kind === "sleep" || x.action.kind === "wake")).toBe(false);
  });

  it("mid-turn is only a matter of time: it still offers Move to", () => {
    const rows = biggestOf(tight({ stays: { "api-auth": "it is mid-turn", "flaky-ci": "", "docs-refresh": "" } }));
    expect(rows[0].action.kind).toBe("move");
  });

  it("no computer can take it: says so", () => {
    const rows = biggestOf(tight({ targets: {} }));
    expect(rows[1].action).toEqual({ kind: "stays", why: "no computer can take it" });
  });

  it("a session moving now says where to", () => {
    const rows = biggestOf(tight({ moves: [{ title: "docs-refresh", device: "mini", state: "running" }] }));
    expect(rows[1].action).toEqual({ kind: "moving", label: "mac-mini" });
  });

  it("asks why a session stays only for the ones that may get Move to", () => {
    const { stays: _s, ...rest } = tight();
    expect(staysWanted(rest).sort()).toEqual(["api-auth", "docs-refresh", "flaky-ci"]);
  });

  it("Sleep idle sessions only while memory is tight", () => {
    expect(idleAwake(tight())).toEqual(["billing-export"]);
    expect(idleAwake(tight({ reading: reading({ cpuLevel: "busy" }) }))).toEqual([]);
  });
});

describe("Your other computers", () => {
  it("each one's state in words, free memory and whether it takes sessions", () => {
    const rows = otherComputers(PLACEMENT, TARGETS);
    expect(rows.map(otherLine)).toEqual(["fine · 9.8 GB free · takes sessions", "memory tight · 0.6 GB free · takes sessions"]);
  });

  it("one that is not connected says so, with no old numbers", () => {
    const off = { ...PLACEMENT, peers: [peer("mini", "mac-mini", { ok: false, stale: true })] } as PlacementDevices;
    const [row] = otherComputers(off, TARGETS);
    expect(otherLine(row)).toBe("not connected");
    expect(otherLead(row)).toMatch(/^Not connected/);
  });
});

describe("the popover's inside", () => {
  const view = (input: ThisComputerInput): ThisComputerView => ({
    meters: meters(input.reading, input.detail),
    parts: memoryParts(input.reading, input.detail, input.selfMb),
    lead: leadOf(input),
    steps: stepsOf(input),
    biggest: biggestOf(input),
    sleepIdle: idleAwake(input),
    others: otherComputers(input.placement, input.targets),
  });

  it("calm is short: meters, the sentence, Your other computers; no steps, no list", () => {
    const html = renderToStaticMarkup(createElement(ThisComputerBody, { view: view({ ...tight(), reading: reading() }) }));
    expect(html).toContain("All fine. Nothing to do.");
    expect(html).toContain("Your other computers");
    expect(html).not.toContain("What MindFlock does");
    expect(html).not.toContain("Biggest sessions here");
    expect(html).not.toContain("Don&#x27;t move it");
  });

  it("short: the steps and the list, Don't move it, no other computers", () => {
    const html = renderToStaticMarkup(createElement(ThisComputerBody, { view: view(tight()) }));
    expect(html).toContain("What MindFlock does, gentlest first");
    expect(html).toContain("Biggest sessions here");
    expect(html).toContain("Sleep idle sessions");
    expect(html).toContain("Don&#x27;t move it");
    expect(html).toContain("Move to mac-mini");
    expect(html).toContain("stays: dev server on :5173");
    expect(html).not.toContain("Your other computers");
    expect(html).toMatch(/data-meter="Memory" data-hot="true"/);
  });
});

describe("what the buttons do", () => {
  it("Don't move it sets the ladder's offer aside", async () => {
    apiMock.mockResolvedValue({ ok: true });
    await dontMove("p1");
    expect(apiMock).toHaveBeenCalledWith("/api/placement/proposals/p1/dismiss", { method: "POST" });
  });

  it("Move to mac-mini starts the same move as the session menu (kept by the server until its pause)", async () => {
    apiMock.mockResolvedValue({ move: { pinned: false, wait: { device: "mini", label: "mac-mini", stage: "waiting", at: 1 } } });
    await moveTo("docs-refresh", "mini");
    expect(apiMock).toHaveBeenCalledWith("/api/instances/docs-refresh/move-to", { json: { device: "mini" } });
  });
});

describe("the bar item", () => {
  it("Eased · 1 moved for ten minutes after the episode that moved one", () => {
    const { track } = memoryItemState(reading({ level: "low" }), null, 1000);
    expect(memoryItemState(reading(), track, 2000, 1).view).toMatchObject({ kind: "eased", text: "Eased · 1 moved", dot: false });
    expect(memoryItemState(reading(), track, 2000, 0).view?.text).toBe("Eased");
    expect(memoryItemState(reading(), track, 1000 + EASED_MS, 1).view).toBeNull();
  });

  it("counts the moves of the episode that ended within the ten minutes", () => {
    const now = 1_000_000_000;
    const ep = (endedS: number) => ({ recent: [{ ended: endedS, moved: [{ title: "a" }] }] });
    expect(easedMoved(ep(now / 1000 - 60), now)).toBe(1);
    expect(easedMoved(ep((now - EASED_MS) / 1000 - 1), now)).toBe(0);
    expect(easedMoved(null, now)).toBe(0);
  });

  it("the memory item and the Devices popover's This computer row open the This computer popover", () => {
    expect(MEM_ITEM).toContain("<ThisComputerPopover anchor={anchor}");
    expect(DEV_ITEM).toContain('open?.what === "this" && <ThisComputerPopover');
    expect(MEM_ITEM).not.toContain("MemoryPopAt");
    expect(DEV_ITEM).not.toContain("MemoryPopAt");
    expect(devicesFooter(() => {})[0]).toMatchObject({ id: "this-computer", label: "This computer" });
  });

  it("no lazy chunk of its own", () => {
    for (const src of [MEM_ITEM, DEV_ITEM, POPOVER]) {
      expect(src).not.toMatch(/React\.lazy|\blazy\(|import\(/);
    }
  });
});

describe("Your other computers come from the linked devices", () => {
  const devices = {
    self: { device: "me", host: "ethan-laptop" },
    devices: [
      { device: "mini", host: "mac-mini", connected: true, member: true },
      { device: "box", host: "old-box", connected: false, member: true },
      { device: "stranger", host: "someone", connected: false },
    ],
  } as unknown as import("../api/types").DevicesResponse;

  it("lists a linked computer placement has no report for, and not one merely seen", () => {
    const none = { ...PLACEMENT, peers: [] } as PlacementDevices;
    const rows = otherComputers(none, TARGETS, devices);
    expect(rows.map((r) => [r.name, otherLine(r)])).toEqual([
      ["mac-mini", "not reporting · takes sessions"],
      ["old-box", "not connected"],
    ]);
  });

  it("with a report, its numbers", () => {
    const rows = otherComputers(PLACEMENT, TARGETS, devices);
    expect(otherLine(rows[0])).toBe("fine · 9.8 GB free · takes sessions");
  });
});
