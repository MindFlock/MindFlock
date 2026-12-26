/** The machine and usage readings once drawn as top-bar gauges. The gauges
 * themselves (TopGauges, Gauge, OverallUsage) are gone: SPEC §5.1 puts usage
 * and memory in the bottom bar, and their contents live in its Usage and
 * This computer popovers (U2, U5).
 *
 * Pinned here: each reading's label / share / number / tone from the
 * existing models; that neither the upper bar nor the rail draws a gauge;
 * and that a usage popover drops DOWN from its anchor (and scrolls when it is
 * taller than the room). */

import { describe, expect, it } from "vitest";
import { windowGauge } from "../components/usage/usageModel";
import { memoryGauge, type MachineMemory } from "../components/usage/memoryModel";
import { cpuGauge, cpuLine } from "../components/usage/cpuModel";
import { placePop } from "../components/usage/UsagePopover";
import { code, css } from "./sourceText";

const machine = (usedMb: number, totalMb: number, level: MachineMemory["level"] = "ok"): MachineMemory => ({
  totalMb,
  usedMb,
  swapTotalMb: null,
  swapUsedMb: null,
  level,
});

describe("each gauge's reading", () => {
  it("usage: the share of the window used, amber from 80%, red from 95%", () => {
    const end = Date.now() / 1000 + 7200;
    expect(windowGauge({ percent_used: 42, end } as never)).toEqual({ share: 0.42, value: "42%", tone: "" });
    expect(windowGauge({ percent_used: 85, end } as never).tone).toBe("warn");
    expect(windowGauge({ percent_used: 97, end } as never).tone).toBe("crit");
    expect(windowGauge({ end } as never)).toEqual({ share: null, value: "—", tone: "" });
    expect(windowGauge(null)).toEqual({ share: null, value: "—", tone: "" });
    // Exhausted, on extra-usage credits: the one red state that says so.
    expect(windowGauge({ percent_used: 100, end, extra: { used: 4, limit: 50 } } as never)).toEqual({
      share: 1,
      value: "credits",
      tone: "crit",
    });
  });

  it("memory: Mem, the used / total pair without spaces, the level's tone", () => {
    const g = memoryGauge(machine(3379, 25600));
    expect(g.label).toBe("Mem");
    expect(g.value).toBe("3.3/25 GB");
    expect(g.share).toBeCloseTo(3379 / 25600);
    expect(g.tone).toBe("");
    expect(g.title).toMatch(/^This machine's memory: 3\.3 \/ 25 GB in use/);
    expect(memoryGauge(machine(20000, 25600, "low")).tone).toBe("warn");
    expect(memoryGauge(machine(25000, 25600, "critical")).tone).toBe("crit");
    expect(memoryGauge({ ...machine(0, 0), totalMb: null, usedMb: null }).value).toBe("—");
  });

  it("cpu: CPU and its use, or the level's word where there is no percentage", () => {
    const busy = cpuLine({ level: "busy", util: 31, load: [9, 8, 7], cores: 8 } as never)!;
    expect(cpuGauge(busy)).toMatchObject({ label: "CPU", share: 0.31, value: "31%", tone: "warn" });
    const mac = cpuLine({ level: "overloaded", load: [34, 30, 22], cores: 8 } as never)!;
    expect(cpuGauge(mac)).toMatchObject({ label: "CPU", share: null, value: "overloaded", tone: "crit" });
    const calm = cpuLine({ level: "ok", load: [0.4, 0.3, 0.2], cores: 8 } as never)!;
    expect(cpuGauge(calm).value).toBe("ok");
  });
});

describe("not in the upper bar, nor the rail (SPEC §5.1: no gauges up there)", () => {
  const bar = code("components/TopBar.tsx");
  const sheet = css("components/TopBar.css");

  it("the upper bar draws no gauge: usage and memory are the bottom bar's (T-018)", () => {
    // SPEC §5.5: nothing lives in two bars. The drag gutters are empty.
    expect(bar).not.toMatch(/<TopGauges\b/);
    expect(bar).not.toContain("gaugesRef");
    expect(sheet).not.toContain("tb-gauge");
    expect(sheet).toMatch(/#topbar \.tb-drag \{[^}]*min-width: 16px;/);
  });

  it("the rail's footer draws no gauge, and no bar slot does", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb).not.toContain("foot-gauge");
    expect(code("components/sidebar/SidebarBars.tsx")).not.toContain("<OverallUsage");
    expect(code("components/sidebar/SidebarBars.tsx")).not.toContain("<OverallMemory");
    expect(css("components/sidebar/Sidebar.css")).not.toContain("foot-gauge");
  });
});

describe("the popover drops down from the bar", () => {
  // A gauge's box in the 40 px bar.
  const r = { top: 8, bottom: 32 };

  it("opens below it whole when it fits", () => {
    expect(placePop(r, 400, 900)).toEqual({ top: 36, maxHeight: 0 });
  });

  it("taller than the room below: still below, capped, so it scrolls", () => {
    expect(placePop(r, 1200, 900)).toEqual({ top: 36, maxHeight: 900 - 8 - 36 });
    expect(css("components/usage/usage.css")).toMatch(/\.usage-pop \{[^}]*overflow-y: auto;/);
  });
});

describe("the feedback dialog's buttons are the app's own (owner, 2026-12-15)", () => {
  it("its footer is ui/Dialog's (Cancel, Send the one primary, more drafts the quiet link); its own buttons carry a .btn tier", () => {
    // T-025: the footer moved onto ui/Dialog — Cancel, the verb (the one
    // primary) and "N more drafts" as the quiet link; Discard draft sits by
    // the draft's note as a small destructive button.
    const src = code("components/feedback/FeedbackDialog.tsx");
    expect(src).toContain("<Dialog");
    expect(src).not.toContain("<Modal");
    expect(src).toMatch(/quiet=\{\s+others\.length > 0\s+\? \{ label: others\.length === 1 \? "1 more draft" : others\.length \+ " more drafts", onClick: \(\) => take\(others\[0\]\) \}/);
    expect(src).toMatch(/verb=\{\{[\s\S]*label: busy \? "Sending…" : info && !info\.signed_in \? "Open on GitHub" : "Send",\s+onRun: \(\) => void send\(\),\s+disabled: !canSend,\s+busy,/);
    expect(src).not.toMatch(/cancelLabel=/);
    const buttons = src.match(/<button[^>]*>/g) || [];
    expect(buttons.length).toBe(1);
    for (const b of buttons) expect(b).toMatch(/className="btn btn-(secondary|ghost)[ "]/);
    expect(buttons[0]).toContain("btn-broken feedback-discard");
    expect(src).not.toContain("btn-primary");
  });
});
