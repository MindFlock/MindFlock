/** The design system (pass-2 craft: M6 one chip, M7 one button family, M10
 * light attention, m3 the rail's ✕, m8 one section label, m9/m10 type and
 * spacing scales): components/ui + styles/system.css + the tokens. */

import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import type { Instance } from "../api/types";
import { StateChip, stateChipClass } from "../components/ui/StateChip";
import { Button, btnClass } from "../components/ui/Button";
import { tileStatus } from "../lib/tileState";
import { rollChipWords } from "../components/sidebar/SidebarRow";
import { deriveSessionState } from "../lib/sessionState";
import { contrast, resolveLook } from "./themePalette";
import SYSTEM_CSS from "../styles/system.css?raw";
import TOKENS_CSS from "../styles/tokens.css?raw";
import TONES_CSS from "../styles/tones.css?raw";
import INDEX_CSS from "../styles/index.css?raw";
import ROW_CSS from "../components/sidebar/SidebarRow.css?raw";
import STATUS_CSS from "../components/grid/PaneStatus.css?raw";
import TODO_CSS from "../components/todo/TodoDialog.css?raw";
import TODO_ROW from "../components/todo/TodoRow.tsx?raw";
import BLOCKING_ROW from "../components/todo/BlockingRow.tsx?raw";

/** The body of the first rule whose selector list is exactly `sel`. */
function rule(css: string, sel: string): string {
  const i = css.indexOf("\n" + sel + " {");
  if (i < 0) throw new Error("no rule " + sel);
  return css.slice(i, css.indexOf("}", i));
}

/** A token's value in a block (the first declaration after `from`). */
function token(css: string, name: string, from = ""): string {
  const start = from ? css.indexOf(from) : 0;
  const m = new RegExp("\\s" + name + ":\\s*([^;]+);").exec(css.slice(start));
  if (!m) throw new Error("no token " + name);
  return m[1].trim();
}

const LIGHT = ".light,\n.theme-preview[data-mode=\"light\"] {";
const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });

describe("StateChip (M6: one chip)", () => {
  it("one shape, a size and a tone, as classes", () => {
    expect(stateChipClass("attention")).toBe("mf-chip mf-chip-sm mf-tone-attention");
    expect(stateChipClass("failed", "md")).toBe("mf-chip mf-chip-md mf-tone-failed");
    // A ship stage keeps its own colour: the shape alone.
    expect(stateChipClass(null)).toBe("mf-chip mf-chip-sm");
  });

  it("takes its word and tone from the table (lib/stateWords chipOf)", () => {
    const html = renderToStaticMarkup(
      createElement(StateChip, { state: { state: "needs_you", reason: "flight_halted", label: "Halted", tone: "attention" } })
    );
    expect(html).toBe('<span class="mf-chip mf-chip-sm mf-tone-failed">Step failed</span>');
  });

  it("a host's classes go FIRST, so `stagechip …` still leads the class list", () => {
    const html = renderToStaticMarkup(createElement(StateChip, { label: "Idle", tone: "quiet", className: "stagechip s-idle" }));
    expect(html).toContain('class="stagechip s-idle mf-chip mf-chip-sm mf-tone-quiet"');
  });

  it("the grid tile wears no chip: its status line is the state icon (SPEC §5.4)", () => {
    const i = inst({ activity: "clarify" });
    const t = tileStatus(i, deriveSessionState(i));
    expect(t.icon).toBe("st-asks");
    expect(t.word).toBe("Asks you");
  });

  it("the shape: one radius with the buttons, 11px semibold, fixed height", () => {
    const chip = rule(SYSTEM_CSS, ".mf-chip");
    expect(chip).toContain("border-radius: var(--radius-control)");
    expect(chip).toContain("font-size: var(--fs-xs)");
    expect(chip).toContain("font-weight: var(--fw-semibold)");
    expect(chip).toContain("height: 18px");
    // Tone = tinted fill + the tone's own ink.
    expect(SYSTEM_CSS).toMatch(/\.mf-chip\.mf-tone-quiet \{\s*background: var\(--mf-tone-chip\);\s*color: var\(--mf-tone-chip-ink\);/);
    for (const t of ["attention", "failed", "working", "quiet"])
      expect(rule(TONES_CSS, ".mf-tone-" + t)).toContain(`--mf-tone-chip: var(--tone-${t}-chip)`);
  });

  it("the roll-up's failed workers read failed, the table's Step failed as a count", () => {
    expect(rollChipWords("1 failed")).toBe("1 failed");
    expect(rollChipWords("2 halted")).toBe("2 failed");
    expect(rollChipWords("2 needs you")).toBe("2 needs you");
  });

  it("the sheet loads last in the components layer, after the tones", () => {
    const tones = INDEX_CSS.indexOf('@import "./tones.css" layer(components)');
    const sys = INDEX_CSS.indexOf('@import "./system.css" layer(components)');
    expect(tones).toBeGreaterThan(0);
    expect(sys).toBeGreaterThan(tones);
    expect(INDEX_CSS.indexOf("layer(components)", sys + 40)).toBe(-1);
  });
});

describe("Button (M7: one family)", () => {
  it("variants and the small size, as classes", () => {
    expect(btnClass("primary", "sm")).toBe("btn btn-primary btn-sm");
    expect(btnClass("secondary")).toBe("btn btn-secondary");
    expect(btnClass("ghost")).toBe("btn btn-ghost");
    expect(btnClass("danger")).toBe("btn btn-danger");
    const html = renderToStaticMarkup(createElement(Button, { variant: "primary", size: "sm" }, "Done"));
    expect(html).toBe('<button type="button" class="btn btn-primary btn-sm">Done</button>');
  });

  it("one radius token across buttons and chips", () => {
    expect(token(TOKENS_CSS, "--radius-control")).toBe("var(--radius)");
    expect(rule(SYSTEM_CSS, ".btn")).toContain("border-radius: var(--radius-control)");
    expect(rule(SYSTEM_CSS, ".btn-primary")).toContain("border-radius: var(--radius-control)");
  });

  it("the To-do rows use the family, and a needs-you row leads with a primary", () => {
    expect(TODO_ROW).not.toContain("test-btn");
    expect(TODO_ROW).not.toContain('className="btn-primary"');
    // Open alone is the row's first action: primary.
    expect(TODO_ROW).toContain("return openBtn(true);");
    expect(TODO_ROW).toContain("if (askOffers(ask)) return <>{openLead}</>;");
    // The plan-ready row's one action.
    expect(BLOCKING_ROW).toContain('className={btnClass("primary", "sm") + " todo-row-act"}');
    // The row sheet no longer sizes its buttons.
    expect(TODO_CSS).not.toContain(".todo-row-acts button {");
  });
});

describe("light attention (M10) and the tone surfaces", () => {
  // The tones are aliases onto the 1.0 state colours (SPEC §4.3), so they are
  // judged as they render in the default theme, not read raw.
  const LOOK = { light: resolveLook("light", ""), dark: resolveLook("dark", "") };
  const L = (n: string) => LOOK.light[n];
  const D = (n: string) => LOOK.dark[n];

  it("by day the tint and chip are opaque mixes of the one amber, the edge is the amber itself", () => {
    expect(token(TOKENS_CSS, "--tone-attention-tint", LIGHT)).toBe("color-mix(in srgb, var(--attn) 10%, var(--panel))");
    expect(token(TOKENS_CSS, "--tone-attention-chip", LIGHT)).toBe("color-mix(in srgb, var(--attn) 22%, var(--panel))");
    expect(token(TOKENS_CSS, "--tone-attention-edge")).toBe("var(--attn)");
    expect(L("--tone-attention-edge")).toBe("#a87410");
  });

  it.each(["attention", "failed", "working", "quiet"])("light %s: AA text on white and on its tint, AA chip ink", (t) => {
    expect(contrast(L(`--tone-${t}-text`), "#ffffff")).toBeGreaterThanOrEqual(4.5);
    expect(contrast(L(`--tone-${t}-text`), L(`--tone-${t}-tint`))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(L(`--tone-${t}-chip-ink`), L(`--tone-${t}-chip`))).toBeGreaterThanOrEqual(4.5);
  });

  it("a need-you count is the amber with AA ink in both themes", () => {
    expect(contrast(L("--tone-attention-count-ink"), L("--tone-attention-count"))).toBeGreaterThanOrEqual(4.5);
    expect(contrast(D("--tone-attention-count-ink"), D("--tone-attention-count"))).toBeGreaterThanOrEqual(4.5);
    expect(rule(TONES_CSS, ".mf-count-need-you")).toContain("background: var(--tone-attention-count)");
  });

  it("the tile's status line is never tinted and has no coloured edge (SPEC §4.3, §5.4)", () => {
    const css = STATUS_CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).not.toMatch(/--(attn|danger|done|tone-|warn|bad|ok)\b/);
    expect(css).not.toMatch(/inset \d+px 0 0/);
    expect(rule(css, ".tile-status")).toContain("background: var(--panel)");
  });
});

describe("the rail's ✕ (m3)", () => {
  it("hidden at rest, kept in its slot and in the Tab order", () => {
    const kill = rule(ROW_CSS, ".inst .kill");
    expect(kill).toContain("opacity: 0;");
    expect(kill).not.toContain("display: none");
    expect(kill).not.toContain("visibility");
  });

  it("drawn on hover, keyboard focus in the row, the selected row; on touch, the selected row (rowMenu.test.ts)", () => {
    for (const sel of [".inst-row:hover .kill", ".inst-row:has(:focus-visible) .kill", ".inst.active .kill", ".inst .kill:focus-visible", ".inst .kill.cleanup"])
      expect(ROW_CSS).toContain(sel);
    expect(ROW_CSS).toMatch(/@media \(hover: none\) \{\s*\.inst \.row-kebab,\s*\.inst \.kill \{\s*opacity: 1;/);
  });
});

describe("type and spacing scales (m9, m10) and the section label (m8)", () => {
  it("five sizes, three weights, seven spacing steps", () => {
    // SPEC §4.1: 11 / 12 / 13 / 15 / 20; the old 11px name aliases the new.
    const sizes = ["--fs-micro", "--fs-sm", "--fs-md", "--fs-lg", "--fs-xl"].map((n) => token(TOKENS_CSS, n));
    expect(sizes).toEqual(["11px", "12px", "13px", "15px", "20px"]);
    expect(token(TOKENS_CSS, "--fs-xs")).toBe("var(--fs-micro)");
    expect(["--fw-regular", "--fw-medium", "--fw-semibold"].map((n) => token(TOKENS_CSS, n))).toEqual(["400", "500", "600"]);
    expect([1, 2, 3, 4, 5, 6, 7].map((i) => token(TOKENS_CSS, "--sp-" + i))).toEqual(["2px", "4px", "6px", "8px", "12px", "16px", "24px"]);
  });

  it("the rail row and the To-do sheet carry no off-scale text size on what they own", () => {
    for (const sel of [".inst .title", ".inst .branch", ".inst .lineage", ".inst .idx"])
      expect(rule(ROW_CSS, sel)).toMatch(/font-size: var\(--fs-/);
    expect(TODO_CSS).not.toMatch(/font-size: (9\.5|10\.5|12\.5|16)px/);
  });

  it("section labels are sentence case, semibold, muted — never caps", () => {
    const label = rule(SYSTEM_CSS, ".mf-section-label");
    expect(label).toContain("text-transform: none");
    expect(label).toContain("font-weight: var(--fw-semibold)");
    expect(label).toContain("color: var(--muted)");
    expect(rule(TODO_CSS, ".todo-group-head")).not.toContain("uppercase");
    expect(TODO_CSS).not.toContain("text-transform: uppercase");
  });
});
