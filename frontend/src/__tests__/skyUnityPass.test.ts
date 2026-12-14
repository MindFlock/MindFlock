/** UX unity pass (2026-12): the Sky at a glance, one state per card, one
 * attention colour, the off-screen gutter without a band, narrow pane heads.
 * docs/flights.md "Reading the Sky at a glance". */

import { describe, expect, it } from "vitest";
import { GLANCE_BELOW, atGlance } from "../components/flights/glance";
import { code, css, cssRule } from "./sourceText";

const chain = () => css("components/flights/SkyChain.css");

describe("the glance level", () => {
  it("starts under 90 %: the All view's first fit (62 %) and far are at a glance, 100 % is not", () => {
    expect(GLANCE_BELOW).toBe(0.9);
    expect(atGlance(0.62)).toBe(true);
    expect(atGlance(0.4)).toBe(true);
    expect(atGlance(0.9)).toBe(false);
    expect(atGlance(1)).toBe(false);
    expect(atGlance(undefined)).toBe(false);
  });

  it("SkyLine and GroundedLine mark it on the line, SkyLine draws the glance line only then", () => {
    for (const f of ["components/flights/SkyLine.tsx", "components/flights/GroundedLine.tsx"]) {
      expect(code(f)).toContain('import { atGlance } from "./glance";');
    }
    const line = code("components/flights/SkyLine.tsx");
    expect(line).toContain('data-glance={glance ? "" : undefined}');
    expect(line).toContain('<span className="skl-bar-mid">');
    expect(line).toMatch(/\{glance && \(\s*<span className="skl-glance-line">\s*\{stateChip\}/);
    expect(code("components/flights/GroundedLine.tsx")).toContain('data-glance={atGlance(p.zoom) ? "" : undefined}');
  });

  it("drops detail, and counter-scales what stays by --sky-g (0.9 / zoom, 1–1.6×)", () => {
    const sheet = chain();
    expect(cssRule(sheet, ".skl[data-glance]")).toContain("--sky-g: clamp(1, calc(0.9 / var(--sky-z, 1)), 1.6);");
    expect(sheet).toMatch(/\.skl\[data-glance\] :is\([^)]*\.sky-node-sub,[^)]*\.sky-node-reason,[^)]*\.sky-ret-label,[^{]*\{\s*display: none;/);
    expect(cssRule(sheet, ".skl[data-glance] .sky-node-title")).toContain("font-size: calc(12.5px * var(--sky-g));");
    expect(cssRule(sheet, ".skl[data-glance] .sky-node .fl-you-tile .fl-you-acts")).toContain("zoom: var(--sky-g);");
  });

  it("keeps the card's size: the bar's middle keeps its room unseen, the glance line draws over it, the ruler keeps its height", () => {
    const sheet = chain();
    expect(cssRule(sheet, ".skl-bar-mid")).toContain("display: contents;");
    expect(cssRule(sheet, ".skl-chainline.skl-frame[data-glance] > .skl-bar.skl-frame-bar > .skl-bar-mid > :not(.skl-glance-line)")).toContain("visibility: hidden;");
    const over = cssRule(sheet, ".skl-glance-line");
    expect(over).toContain("position: absolute;");
    expect(over).toContain("inset: 0;");
    expect(over).toContain("overflow: hidden;");
    expect(cssRule(sheet, ".skl[data-glance] .skl-ruler-total")).toContain("visibility: hidden;");
    // The branch and the clock are never display:none at a glance (that
    // narrowed the card under its placed spot).
    expect(sheet).not.toMatch(/data-glance\][^{]*\.skl-branch[^{]*\{\s*display: none/);
  });
});

describe("one state, one attention colour", () => {
  it("the agent tile doesn't repeat the bar's chip; a worker's sub-frame keeps its own", () => {
    expect(chain()).toMatch(/\.skl-frame:has\(> \.skl-frame-bar \.skl-state-chip\) > \.skl-chain-wrap > \.sky-chain > \.sky-head > \.sky-head-extra > :is\(\.sky-head-chip, \.sky-restart\) \{\s*display: none;/);
  });

  it("a Wait for me stop is amber only while it waits", () => {
    const sheet = chain();
    expect(sheet).toContain("--sky-fam-people: var(--sky-head-ink);");
    expect(cssRule(sheet, ".sky-node.st-perched.sky-fam-people .sky-tile-icon")).toContain("color: var(--gold, var(--tone-attention));");
    const shelf = css("components/flights/StopShelf.css");
    expect(cssRule(shelf, ".sky-stop-chip.perch .sky-stop-icon")).not.toContain("tone-attention");
    expect(shelf).not.toMatch(/\.sky-stop-chip\.perch \{/);
  });

  it("the shelf's chips are the quiet tier: no border or fill at rest", () => {
    const chip = cssRule(css("components/flights/StopShelf.css"), ".sky-stop-chip");
    expect(chip).toContain("border: 1px solid transparent;");
    expect(chip).toContain("background: transparent;");
    expect(cssRule(css("components/flights/StopShelf.css"), ".sky-stop-chip:hover")).toContain("background: var(--panel-2);");
  });

  it("Offline is the table's chip; Restart is a primary button beside it, never inside the chip (judge pass 2 M3)", () => {
    const sheet = css("components/flights/SkyLine.css");
    expect(sheet).not.toContain("sky-held-start");
    expect(cssRule(sheet, ".sky-head-extra .sky-restart")).toContain("flex: none;");
  });
});

describe("room on the screen", () => {
  it("the off-screen chips paint nothing over the routes: they ride the band under the sky (M9)", () => {
    const g = cssRule(css("components/flights/Minimap.css"), ".sky-offscreen");
    expect(g).not.toContain("position: absolute");
    expect(g).not.toContain("--sky-bg");
    expect(cssRule(css("components/flights/Sky.css"), ".sky-band")).toContain("background: var(--sky-bg);");
  });

  it("the route strip's ⋯ holds the top-right corner when its row wraps", () => {
    const flights = css("components/flights/Flights.css");
    expect(cssRule(flights, ".fl-strip-row > .fl-menu")).toContain("position: absolute;");
    expect(cssRule(flights, ".fl-strip:has(> .fl-strip-row > .fl-menu)")).toContain("padding-right: 34px;");
  });
});
