/** Light / dark as one value: the top bar's moon and Settings → Appearance →
 * Mode both call lib/theme.ts `setTheme`, which the store mirrors. Until
 * somebody chooses, a new install opens dark (T-001, OD-49) and a browser that
 * used MindFlock before keeps following the OS. */

/// <reference types="vite/client" />
import { describe, expect, it, vi } from "vitest";
import INDEX_HTML from "../../index.html?raw";
import TOPBAR from "../components/TopBar.tsx?raw";
import APPEARANCE from "../components/settings/screens/Appearance.tsx?raw";
import PREFS_SYNC from "../lib/prefsSync.ts?raw";

const notePrefWrite = vi.fn();
vi.mock("../lib/prefs", async (orig) => ({
  ...((await orig()) as object),
  notePrefWrite: (k: string) => notePrefWrite(k),
}));

const { setTheme } = await import("../lib/theme");
const { useUi } = await import("../state/store");
const { THEME_CHANGED } = await import("../lib/prefs");

/** Runs index.html's pre-paint script against a fake browser whose
 * localStorage holds `stored`; returns whether it painted light. */
function prePaint(stored: Record<string, string>, osLight: boolean): boolean {
  const script = INDEX_HTML.match(/<script>(try\{var _t=[\s\S]*?)<\/script>/)?.[1];
  expect(script, "pre-paint script").toBeTruthy();
  const classes = new Set<string>();
  const document = {
    documentElement: { classList: { add: (c: string) => classes.add(c) }, setAttribute() {} },
  };
  const localStorage = {
    getItem: (k: string) => (k in stored ? stored[k] : null),
    setItem: (k: string, v: string) => (stored[k] = v),
    key: (i: number) => Object.keys(stored)[i] ?? null,
    get length() {
      return Object.keys(stored).length;
    },
  };
  const window = { matchMedia: (q: string) => ({ matches: osLight && q.includes("light") }) };
  new Function("document", "localStorage", "window", script!)(document, localStorage, window);
  return classes.has("light");
}

describe("first paint", () => {
  it("a saved choice wins over the OS", () => {
    expect(prePaint({ cs_theme: "light" }, false)).toBe(true);
    expect(prePaint({ cs_theme: "dark" }, true)).toBe(false);
  });

  it("a new install opens dark whatever the OS, and stays dark on the next load", () => {
    const stored: Record<string, string> = {};
    expect(prePaint(stored, true)).toBe(false);
    expect(stored.cs_theme_default).toBe("dark");
    stored.cs_sidebar_w = "300"; // the app has written its own keys since
    expect(prePaint(stored, true)).toBe(false);
  });

  it("a browser that used MindFlock before 1.0 keeps following the OS until somebody chooses", () => {
    const light: Record<string, string> = { cs_accent: "violetear" };
    expect(prePaint(light, true)).toBe(true);
    expect(light.cs_theme_default).toBe("os");
    expect(prePaint({ mf_prefs_seeded: "1" }, false)).toBe(false);
    expect(prePaint({ cs_theme_default: "os" }, true)).toBe(true);
  });
});

describe("setTheme", () => {
  it("paints, caches, syncs and tells the store and the top bar", () => {
    const toggled: Array<[string, boolean]> = [];
    const events: string[] = [];
    const stored: Record<string, string> = {};
    vi.stubGlobal("document", {
      documentElement: {
        classList: { toggle: (c: string, on: boolean) => toggled.push([c, on]), contains: () => false },
      },
      dispatchEvent: (e: Event) => events.push(e.type),
    });
    vi.stubGlobal("localStorage", { setItem: (k: string, v: string) => (stored[k] = v) });
    notePrefWrite.mockReset();

    setTheme(true);
    expect(toggled).toEqual([["light", true]]);
    expect(stored.cs_theme).toBe("light");
    expect(notePrefWrite).toHaveBeenCalledWith("cs_theme");
    expect(useUi.getState().themeLight).toBe(true);
    expect(events).toEqual([THEME_CHANGED]);

    setTheme(false);
    expect(stored.cs_theme).toBe("dark");
    expect(useUi.getState().themeLight).toBe(false);
    vi.unstubAllGlobals();
  });
});

describe("both controls drive the one value", () => {
  it("⋯ More's Light / Dark theme row reads the store and calls setTheme", () => {
    expect(TOPBAR).toContain("const light = useUi((s) => s.themeLight);");
    expect(TOPBAR).toContain("theme: () => setTheme(!light),");
    expect(TOPBAR).not.toContain('localStorage.setItem("cs_theme"');
  });

  it("Settings → Appearance has a Dark / Light Mode control", () => {
    expect(APPEARANCE).toContain('<h3 className="set-section-title">Mode</h3>');
    expect(APPEARANCE).toContain('id="mode-swatches"');
    expect(APPEARANCE).toContain("onClick={() => setTheme(isLight)}");
    expect(APPEARANCE).not.toContain("Light or dark is the moon button in the top bar.");
  });

  it("a theme adopted from another device updates the store too", () => {
    expect(PREFS_SYNC).toContain('st.themeLight = v === "light";');
  });
});

describe("a popped-out window agrees with the first paint", () => {
  it("an unset cs_theme is dark unless the default says to follow the OS", async () => {
    const { themeIsLight } = await import("../popout/boot");
    const stored: Record<string, string> = {};
    vi.stubGlobal("localStorage", { getItem: (k: string) => stored[k] ?? null });
    vi.stubGlobal("window", { matchMedia: () => ({ matches: true }) });
    expect(themeIsLight(null)).toBe(false);
    stored.cs_theme_default = "dark";
    expect(themeIsLight(null)).toBe(false);
    stored.cs_theme_default = "os";
    expect(themeIsLight(null)).toBe(true);
    expect(themeIsLight("dark")).toBe(false);
    vi.unstubAllGlobals();
  });
});
