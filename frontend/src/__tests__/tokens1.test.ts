/** Design tokens 1.0 (T-001, SPEC §4.1–4.4): one type scale, one 4px grid,
 * fixed heights, five radii, the calm Swallow palette with one accent and
 * three state colours, the derived surfaces every theme inherits, and the
 * aliases that keep today's names rendering. */

/// <reference types="vite/client" />
import { describe, expect, it } from "vitest";
import TOKENS_CSS from "../styles/tokens.css?raw";
import STYLELINT from "../../.stylelintrc.json";
import { ACCENT_KEYS, blocks, isHex, oklch, resolveLook, SURFACE_KEYS } from "./themePalette";

const ROOT = Object.assign({}, ...blocks(TOKENS_CSS).filter((b) => b.selectors.includes(":root")).map((b) => b.vars));
const LIGHT = Object.assign({}, ...blocks(TOKENS_CSS).filter((b) => b.selectors.includes(".light")).map((b) => b.vars));
const DARK_LOOK = resolveLook("dark", "");
const LIGHT_LOOK = resolveLook("light", "");

describe("the 1.0 scales", () => {
  it("type: 11 / 12 / 13 / 15 / 20", () => {
    expect(["--fs-micro", "--fs-sm", "--fs-md", "--fs-lg", "--fs-xl"].map((n) => ROOT[n])).toEqual([
      "11px",
      "12px",
      "13px",
      "15px",
      "20px",
    ]);
  });

  it("space: --s1…--s6 is 4, 8, 12, 16, 24, 32", () => {
    expect([1, 2, 3, 4, 5, 6].map((i) => ROOT["--s" + i])).toEqual(["4px", "8px", "12px", "16px", "24px", "32px"]);
  });

  it("fixed heights: upper bar 38, lower bar 34, and no status-bar height", () => {
    expect(ROOT["--upper-bar-h"]).toBe("38px");
    expect(ROOT["--lower-bar-h"]).toBe("34px");
    expect(Object.keys(ROOT).filter((n) => /status-?bar/.test(n))).toEqual([]);
    expect([ROOT["--tile-head-h"], ROOT["--row-h"], ROOT["--button-h"], ROOT["--field-h"]]).toEqual([
      "32px",
      "44px",
      "28px",
      "32px",
    ]);
  });

  it("radii: 4 / 6 / 8 / 10 / 12", () => {
    expect(["--r4", "--r6", "--r8", "--r10", "--r12"].map((n) => ROOT[n])).toEqual(["4px", "6px", "8px", "10px", "12px"]);
  });
});

describe("the calm palette (Swallow)", () => {
  it("dark neutrals", () => {
    const want = { "--bg": "#111214", "--panel": "#17181b", "--panel-2": "#1d1f23", "--border": "#2b2d32", "--text": "#e4e5e9", "--muted": "#8d9099" };
    for (const [n, v] of Object.entries(want)) expect(DARK_LOOK[n], n).toBe(v);
  });

  it("light neutrals", () => {
    const want = { "--bg": "#f4f4f5", "--panel": "#ffffff", "--panel-2": "#f0f0f2", "--border": "#dcdde1", "--text": "#1c1d21", "--muted": "#61646d" };
    for (const [n, v] of Object.entries(want)) expect(LIGHT_LOOK[n], n).toBe(v);
  });

  it("one accent: the brand violet, deeper by day", () => {
    expect(DARK_LOOK["--accent"]).toBe("#7d56f4");
    expect(LIGHT_LOOK["--accent"]).toBe("#6a46e0");
  });

  it("exactly three state colours, in both themes", () => {
    expect([DARK_LOOK["--attn"], DARK_LOOK["--danger"], DARK_LOOK["--done"]]).toEqual(["#d4a64a", "#d9644f", "#5ea97a"]);
    expect([LIGHT_LOOK["--attn"], LIGHT_LOOK["--danger"], LIGHT_LOOK["--done"]]).toEqual(["#a87410", "#c0432a", "#2f7d4f"]);
  });

  it("no fourth colour: every saturated hex in tokens.css is the accent or a state colour", () => {
    const allowed = new Set(
      [ROOT, LIGHT].flatMap((b) => ["--accent", "--accent-deep", "--attn", "--danger", "--done"].map((n) => b[n])).filter(Boolean)
    );
    const stray: string[] = [];
    const css = TOKENS_CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    for (const m of css.matchAll(/#[0-9a-f]{6}\b/gi)) {
      if (oklch(m[0]).C > 0.05 && !allowed.has(m[0].toLowerCase())) stray.push(m[0]);
    }
    expect(stray).toEqual([]);
  });

  it("working is the text colour; waiting, idle and starting are muted", () => {
    expect(ROOT["--tone-working"]).toBe("var(--text)");
    for (const t of ["waiting", "neutral", "muted"]) expect(ROOT[`--tone-${t}`]).toBe("var(--muted)");
    expect(ROOT["--tone-attention"]).toBe("var(--attn)");
    expect(ROOT["--tone-broken"]).toBe("var(--danger)");
  });
});

describe("derived from the theme, so every surface and accent works unchanged", () => {
  it("each is a mix of the theme's own variables", () => {
    expect(ROOT["--float"]).toBe("color-mix(in srgb, var(--panel-2) 94%, var(--text))");
    expect(ROOT["--dialog"]).toBe("var(--float)");
    expect(ROOT["--hair"]).toBe("color-mix(in srgb, var(--border) 75%, transparent)");
    expect(ROOT["--hover"]).toBe("color-mix(in srgb, var(--text) 6%, transparent)");
    expect(ROOT["--press"]).toBe("color-mix(in srgb, var(--text) 10%, transparent)");
    expect(ROOT["--sel"]).toBe("color-mix(in srgb, var(--accent) 16%, transparent)");
    expect(ROOT["--scrim"]).toContain("45%");
    expect(ROOT["--shadow-float"]).toMatch(/^0 8px 24px /);
  });

  it("theme.css sets none of them: the bird blocks only set the base values", async () => {
    const { THEME_CSS } = await import("./themePalette");
    for (const n of ["--float", "--dialog", "--hair", "--hover", "--press", "--sel", "--scrim", "--shadow-float", "--attn", "--danger", "--done"]) {
      expect(THEME_CSS.includes(n + ":"), n).toBe(false);
    }
  });

  it("--float resolves to its own colour on every surface, dark and light", () => {
    const seen = new Set<string>();
    for (const mode of ["dark", "light"] as const) {
      for (const s of SURFACE_KEYS) {
        const v = resolveLook(mode, s);
        expect(isHex(v["--float"]), `${s || "swallow"}/${mode}: ${v["--float"]}`).toBe(true);
        seen.add(v["--float"]);
      }
    }
    expect(seen.size).toBeGreaterThan(SURFACE_KEYS.length);
  });

  it("the accent follows the Accent setting (10 accents)", () => {
    expect(ACCENT_KEYS.length).toBeGreaterThanOrEqual(10);
    expect(resolveLook("dark", "", "cardinal")["--accent"]).not.toBe(DARK_LOOK["--accent"]);
  });
});

describe("today's names alias the 1.0 tokens", () => {
  it("old state names", () => {
    expect(["--ok", "--warn", "--bad", "--info", "--wait"].map((n) => ROOT[n])).toEqual([
      "var(--done)",
      "var(--attn)",
      "var(--danger)",
      "var(--attn)",
      "var(--muted)",
    ]);
  });

  it("type, radius and space keep their sizes", () => {
    expect(ROOT["--fs-xs"]).toBe("var(--fs-micro)");
    expect([ROOT["--radius-sm"], ROOT["--radius"], ROOT["--radius-md"], ROOT["--radius-lg"]]).toEqual(["4px", "6px", "8px", "12px"]);
    expect([2, 4, 5, 6, 7].map((i) => ROOT["--sp-" + i])).toEqual(["4px", "8px", "12px", "16px", "24px"]);
  });

  it("the acceptance grep: --info, --wait and 'hue' appear only as aliases", () => {
    const hits = TOKENS_CSS.split("\n").filter((l) => /--info|--wait|hue/.test(l));
    expect(hits.map((l) => l.trim())).toEqual(["--info: var(--attn);", "--wait: var(--muted);"]);
  });
});

describe("the lint rule", () => {
  it("raw px font-size, padding and margin in components/**/*.css is a warning", () => {
    const o = STYLELINT.overrides.find((x: { files: string[] }) => x.files.includes("src/components/**/*.css"));
    const [props, opts] = o!.rules["declaration-property-unit-disallowed-list"] as unknown as [Record<string, string[]>, { severity: string }];
    expect(props).toEqual({ "font-size": ["px"], "/^padding/": ["px"], "/^margin/": ["px"] });
    expect(opts.severity).toBe("warning");
  });
});
