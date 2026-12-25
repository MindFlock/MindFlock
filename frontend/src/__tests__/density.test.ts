/** Density (state/density.ts, styles/density.css; SPEC §4.2, OD-14):
 * Comfortable is the default and no attribute; Compact marks <html> with
 * data-density="compact", follows the settings document, and is saved to
 * `ui.density` (put back when the save fails). */
import { afterAll, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn<(path: string, opts?: unknown) => Promise<unknown>>(async () => ({}));
const toast = vi.fn();
vi.mock("../api/client", () => ({ api: (p: string, o?: unknown) => api(p, o) }));
vi.mock("../lib/toast", () => ({ toast: (m: string) => toast(m) }));

/** A stand-in for <html>: just the attribute calls density.ts makes. */
function fakeRoot() {
  const attrs = new Map<string, string>();
  return {
    attrs,
    setAttribute: (k: string, v: string) => void attrs.set(k, v),
    removeAttribute: (k: string) => void attrs.delete(k),
    getAttribute: (k: string) => attrs.get(k) ?? null,
  };
}

const D = await import("../state/density");
const { queryClient } = await import("../state/queries");

// After the imports (other modules wire listeners on a real document when
// they see one): density.ts reads document.documentElement at each call.
const root = fakeRoot();
(globalThis as Record<string, unknown>).document = { documentElement: root };
afterAll(() => {
  delete (globalThis as Record<string, unknown>).document;
});

async function source(rel: string): Promise<string> {
  const fs = (await import(/* @vite-ignore */ "node:" + "fs")) as { readFileSync(p: string, enc: string): string };
  return fs.readFileSync(new URL(rel, import.meta.url).pathname, "utf8");
}

beforeEach(() => {
  api.mockReset();
  api.mockImplementation(async () => ({}));
  toast.mockReset();
  D.adoptDensity("comfortable");
});

describe("normalizeDensity", () => {
  it("keeps the two words, case and spaces ignored", () => {
    expect(D.normalizeDensity("compact")).toBe("compact");
    expect(D.normalizeDensity(" Compact ")).toBe("compact");
    expect(D.normalizeDensity("COMFORTABLE")).toBe("comfortable");
  });

  it("is Comfortable for anything else", () => {
    expect(D.DEFAULT_DENSITY).toBe("comfortable");
    for (const v of [undefined, null, "", "cozy", 30, {}]) expect(D.normalizeDensity(v)).toBe("comfortable");
  });
});

describe("densityFromSettings", () => {
  it("reads ui.density, and a missing group or field is Comfortable", () => {
    expect(D.densityFromSettings({ ui: { density: "compact" } })).toBe("compact");
    expect(D.densityFromSettings({ ui: { accent: "x" } })).toBe("comfortable");
    expect(D.densityFromSettings({})).toBe("comfortable");
    expect(D.densityFromSettings(null)).toBe("comfortable");
  });
});

describe("applyDensity", () => {
  it("sets data-density for Compact and takes it away for Comfortable", () => {
    const el = fakeRoot();
    D.applyDensity("compact", el as unknown as HTMLElement);
    expect(el.getAttribute("data-density")).toBe("compact");
    D.applyDensity("comfortable", el as unknown as HTMLElement);
    expect(el.getAttribute("data-density")).toBeNull();
  });
});

describe("the live density", () => {
  it("marks <html> and tells its readers once per real change", () => {
    const seen: string[] = [];
    const stop = D.subscribeDensity(() => seen.push(D.getDensity()));
    D.adoptDensity("compact");
    expect(root.getAttribute("data-density")).toBe("compact");
    D.adoptDensity("compact");
    D.adoptDensity("comfortable");
    expect(root.getAttribute("data-density")).toBeNull();
    stop();
    D.adoptDensity("compact");
    expect(seen).toEqual(["compact", "comfortable"]);
  });

  it("follows the settings document (the CLI or another device changed it)", () => {
    D.installDensity();
    queryClient.setQueryData(["settings"], { ui: { density: "compact" } });
    expect(D.getDensity()).toBe("compact");
    expect(root.getAttribute("data-density")).toBe("compact");
    queryClient.setQueryData(["settings"], { ui: {} });
    expect(D.getDensity()).toBe("comfortable");
    expect(root.getAttribute("data-density")).toBeNull();
  });
});

describe("setDensity", () => {
  it("draws at once and saves ui.density", async () => {
    api.mockImplementation(async () => ({ settings: { ui: { density: "compact" } } }));
    const p = D.setDensity("compact");
    expect(root.getAttribute("data-density")).toBe("compact");
    await p;
    expect(api).toHaveBeenCalledWith("/api/settings", { json: { ui: { density: "compact" } } });
    expect(D.getDensity()).toBe("compact");
    expect(toast).not.toHaveBeenCalled();
  });

  it("puts it back and says so when the save fails", async () => {
    api.mockImplementation(async () => {
      throw new Error("offline");
    });
    await D.setDensity("compact");
    expect(D.getDensity()).toBe("comfortable");
    expect(root.getAttribute("data-density")).toBeNull();
    expect(toast).toHaveBeenCalledWith("Couldn't save the density. Try again.");
  });
});

describe("density.css", () => {
  it("holds the Compact sizes of SPEC §4.2 as tokens on data-density", async () => {
    const css = await source("../styles/density.css");
    const block = css.slice(css.indexOf('[data-density="compact"] {'), css.indexOf("}", css.indexOf('[data-density="compact"] {')));
    expect(block).toContain("--row-h: 30px;");
    expect(block).toContain("--fs-md: 12px;");
    expect(block).toContain("--tile-head-h: 24px;");
  });

  it("changes no colour", async () => {
    const css = (await source("../styles/density.css")).replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|hsl|color|background/i);
  });

  it("loads after every component sheet (just before system.css), and Comfortable stays the plain tokens", async () => {
    const index = await source("../styles/index.css");
    const at = index.indexOf('@import "./density.css" layer(components);');
    expect(at).toBeGreaterThan(index.indexOf('@import "./tones.css" layer(components);'));
    const between = index.slice(at + 40, index.indexOf('@import "./system.css" layer(components);'));
    expect(between).not.toContain("@import");
    const tokens = await source("../styles/tokens.css");
    expect(tokens).toContain("--row-h: 44px;");
    expect(tokens).toContain("--tile-head-h: 32px;");
    expect(tokens).toContain("--fs-md: 13px;");
  });
});
