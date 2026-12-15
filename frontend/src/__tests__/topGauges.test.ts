/** The gauges in the top bar (usage/TopGauges, usage/Gauge): the agent's
 * usage, the CPU and the memory moved out of the rail's footer to the top
 * bar's right end (the owner, 2026-12-14: "things we always want to see").
 *
 * Pinned here: each gauge's label / meter / number / tone from the existing
 * models; the markup and its narrow steps; that they sit in the bar's drag
 * tail, counted by its fit and clear of the desktop window buttons; that the
 * popover drops DOWN from them (and scrolls when it is taller than the room);
 * and that the rail's footer no longer draws them. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Gauge, meterWidth } from "../components/usage/Gauge";
import { gaugeOn } from "../components/usage/TopGauges";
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

describe("the gauge's markup", () => {
  const view = { label: "Claude", share: 0.42, value: "42%", tone: "warn" as const, title: "Claude usage: 58% left" };

  it("a label, a meter and the number; its whole reading in the tooltip", () => {
    const html = renderToStaticMarkup(createElement(Gauge, { id: "overall-usage", view, onClick: () => {} }));
    expect(html).toMatch(/^<button id="overall-usage" type="button" class="tb-gauge tg-warn" title="Claude usage: 58% left" aria-label="Claude usage: 58% left">/);
    expect(html).toContain('<span class="tg-dot" aria-hidden="true"></span><span class="tg-label">Claude</span>');
    expect(html).toContain('<span class="tg-meter" aria-hidden="true"><span style="width:42%"></span></span>');
    expect(html).toContain('<span class="tg-num">42%</span>');
    expect(meterWidth(1.4)).toBe("100%");
    expect(meterWidth(-1)).toBe("0%");
  });

  it("without a click it is a status, and no meter without a share", () => {
    const html = renderToStaticMarkup(createElement(Gauge, { id: "overall-cpu", view: { ...view, share: null, tone: "" } }));
    expect(html).toMatch(/^<span id="overall-cpu" class="tb-gauge" title="[^"]*" role="status"/);
    expect(html).not.toContain("tg-meter");
  });

  it("is on unless Customize hid it, or the calm first hour does", () => {
    const hidden = new Set<string>(["memory"]);
    expect(gaugeOn("usage", { hidden, calm: false, explicit: false })).toBe(true);
    expect(gaugeOn("memory", { hidden, calm: false, explicit: false })).toBe(false);
    expect(gaugeOn("usage", { hidden: new Set(), calm: true, explicit: false })).toBe(false);
    expect(gaugeOn("usage", { hidden: new Set(), calm: true, explicit: true })).toBe(true);
  });
});

describe("in the top bar, not the rail", () => {
  const bar = code("components/TopBar.tsx");
  const sheet = css("components/TopBar.css");

  it("sits at the drag tail's right end, so the wordmark stays centred", () => {
    expect(bar).toContain('<div className="tb-drag">\n        <TopGauges ref={gaugesRef} />\n      </div>');
    expect(sheet).toMatch(/#topbar \.tb-drag \{[^}]*display: flex;[^}]*justify-content: flex-end;/);
  });

  it("is counted by the bar's fit at each of its steps (the word MindFlock now outlasts them)", () => {
    expect(bar).toContain("const gauges = !gEl || !nGauges");
    expect(bar).toContain("      gauges,\n");
    expect(bar).toContain("data-gauges={GAUGE_STEPS[fit.gauges] || undefined}");
    expect(bar).toContain("if (gaugesRef.current) ro.observe(gaugesRef.current);");
  });

  it("ends where the desktop window buttons begin, and never drags the window", () => {
    expect(bar).toContain('bar.style.setProperty("--winctl-w", winctlVar)');
    expect(sheet).toMatch(/#topbar \.tb-gauges \{[^}]*margin-right: var\(--winctl-w, 0px\);/);
    expect(sheet).toMatch(/#topbar \.tb-gauge \{[^}]*-webkit-app-region: no-drag;/);
  });

  it("narrows in two steps the bar's fit picks (no breakpoints): no labels, then a coloured dot each", () => {
    expect(sheet).not.toMatch(/@media \(max-width: (1180|900)px\)/);
    expect(sheet).toMatch(/#topbar\[data-gauges\] \.tb-gauge \.tg-label \{\s*display: none;/);
    expect(sheet).toMatch(/#topbar\[data-gauges="dots"\] \.tb-gauge \.tg-meter,\s*#topbar\[data-gauges="dots"\] \.tb-gauge \.tg-num \{\s*display: none;/);
    expect(sheet).toMatch(/#topbar\[data-gauges="dots"\] \.tb-gauge \.tg-dot \{\s*display: block;/);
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

describe("a strained gauge stays readable on any top bar colour (owner, 2026-12-15)", () => {
  const sheet = css("components/TopBar.css");
  const rule = (sel: string) => {
    const m = sheet.match(new RegExp(sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*\\{([^}]*)\\}"));
    return m ? m[1] : "";
  };

  it("the words keep the bar's own text colour: never gold or red on the bar", () => {
    for (const tone of ["tg-warn", "tg-crit"]) {
      const body = rule(`#topbar .tb-gauge.${tone} .tg-label,\n#topbar .tb-gauge.${tone} .tg-num`);
      expect(body).toMatch(/color: var\(--text\);/);
      expect(body).not.toMatch(/--gold|--red/);
      expect(body).toMatch(/font-weight: [67]00;/);
    }
  });

  it("the hue is in the meter and the dot, mixed toward the bar's text colour", () => {
    expect(rule("#topbar .tb-gauge.tg-warn .tg-meter > span,\n#topbar .tb-gauge.tg-warn .tg-dot")).toMatch(
      /background: color-mix\(in srgb, var\(--gold\) 55%, var\(--text\)\);/,
    );
    expect(rule("#topbar .tb-gauge.tg-crit .tg-meter > span,\n#topbar .tb-gauge.tg-crit .tg-dot")).toMatch(
      /background: color-mix\(in srgb, var\(--red\) 55%, var\(--text\)\);/,
    );
  });

  it("critical is said by more than a hue: a ring round the gauge", () => {
    expect(rule("#topbar .tb-gauge.tg-crit")).toMatch(/box-shadow: inset 0 0 0 1px/);
  });
});

describe("the feedback dialog's buttons are the app's own (owner, 2026-12-15)", () => {
  it("every button in its footer carries a .btn tier, one of them primary", () => {
    const src = code("components/feedback/FeedbackDialog.tsx");
    const footer = src.slice(src.indexOf('className="feedback-actions"'));
    const buttons = footer.match(/<button[^>]*>/g) || [];
    expect(buttons.length).toBeGreaterThanOrEqual(4);
    for (const b of buttons) expect(b).toMatch(/className="btn btn-(primary|secondary|ghost)[ "]/);
    expect(buttons.filter((b) => b.includes("btn-primary"))).toHaveLength(1);
  });
});
