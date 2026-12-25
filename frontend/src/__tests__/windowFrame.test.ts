/** The window frame (SPEC §5.1.1, T-142): the upper bar is the window's title
 * bar. Windows/Linux: the app draws – □ ✕ at its right end; macOS: the
 * system's traffic lights in the first 76 px; a browser: no window buttons.
 * Key hints are written the platform's way (lib/platform) in every tooltip,
 * kbd chip and menu row. Rendered to markup under node (no DOM), plus the
 * CSS and wiring read as source. */

/// <reference types="vite/client" />
import { afterEach, describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { code, css } from "./sourceText";

const P = await import("../lib/platform");
const { WindowControls } = await import("../components/WindowControls");
const { TooltipBubble } = await import("../components/ui/Tooltip");
const { Kbd } = await import("../components/ui/Kbd");
const { MenuRowContent, menuItemName } = await import("../components/ui/Menu");

const g = globalThis as Record<string, unknown>;
const hadWindow = "window" in g;
const originalWindow = g.window;
afterEach(() => {
  if (hadWindow) g.window = originalWindow;
  else delete g.window;
});

const bridge = () => ({ minimize: () => {}, toggleMaximize: () => {}, close: () => {} });
function shell(platform?: string, winctl: unknown = bridge()) {
  g.window = platform === undefined ? {} : { mfshell: { platform }, winctl };
}

describe("lib/platform: the frame the platform gets", () => {
  it("Windows and Linux: the app draws the buttons", () => {
    for (const p of ["win32", "linux"]) {
      shell(p);
      expect(P.shellPlatform()).toBe(p);
      expect(P.drawsWindowButtons()).toBe(true);
    }
  });

  it("macOS: the system's traffic lights, no buttons of ours", () => {
    shell("darwin");
    expect(P.shellPlatform()).toBe("darwin");
    expect(P.drawsWindowButtons()).toBe(false);
    expect(P.onMac()).toBe(true);
  });

  it("a browser (no mfshell): no window buttons", () => {
    shell(undefined);
    expect(P.shellPlatform()).toBe(null);
    expect(P.drawsWindowButtons()).toBe(false);
    delete g.window;
    expect(P.shellPlatform()).toBe(null);
    expect(P.drawsWindowButtons()).toBe(false);
  });

  it("a shell without the window bridge draws none (they would press nothing)", () => {
    shell("win32", null);
    expect(P.drawsWindowButtons()).toBe(false);
    shell("haiku");
    expect(P.shellPlatform()).toBe(null);
  });
});

describe("lib/platform: keys written the platform's way", () => {
  it("on macOS: Ctrl → ⌘, Alt → ⌥, Shift → ⇧, the top box's Ctrl+Space → ⌘K", () => {
    expect(P.shownKey("Ctrl+B", true)).toBe("⌘B");
    expect(P.shownKey("Alt+N", true)).toBe("⌥N");
    expect(P.shownKey("Ctrl+Shift+L", true)).toBe("⌘⇧L");
    expect(P.shownKey("Ctrl+,", true)).toBe("⌘,");
    expect(P.shownKey("Ctrl Space", true)).toBe("⌘K");
    expect(P.shownKey("Ctrl P", true)).toBe("⌘P");
  });

  it("sequences keep their space; each key is converted", () => {
    expect(P.shownKey("Ctrl+K G", true)).toBe("⌘K G");
    expect(P.shownKey("Ctrl+P / Ctrl+Space", true)).toBe("⌘P / ⌘K");
  });

  it("keys with no modifier, and hints already written the Mac way, stay", () => {
    for (const k of ["Esc", "F1", "Enter", "?", "⌘K", "⌘⇧K", "↑ ↓"]) expect(P.shownKey(k, true)).toBe(k);
  });

  it("Windows, Linux and a browser elsewhere: as written", () => {
    for (const k of ["Ctrl+B", "Ctrl Space", "Alt+N", "Ctrl+K G"]) expect(P.shownKey(k, false)).toBe(k);
  });

  it("the platform is read from the shell when none is passed", () => {
    shell("darwin");
    expect(P.shownKey("Ctrl+B")).toBe("⌘B");
    shell("win32");
    expect(P.shownKey("Ctrl+B")).toBe("Ctrl+B");
  });
});

describe("every tooltip, kbd chip and menu row writes its key through lib/platform", () => {
  it("on a Mac", () => {
    shell("darwin");
    expect(renderToStaticMarkup(createElement(TooltipBubble, { label: "Sidebar", kbd: "Ctrl+B" }))).toContain(">⌘B</kbd>");
    expect(renderToStaticMarkup(createElement(Kbd, null, "Alt+N"))).toContain(">⌥N</kbd>");
    expect(renderToStaticMarkup(createElement(Kbd, { keys: ["Ctrl", "Shift", "P"] }))).toBe(
      renderToStaticMarkup(createElement(Kbd, { keys: ["⌘", "⇧", "P"] }))
    );
    const item = { id: "t", label: "Light theme", shortcut: "Ctrl+Shift+L" };
    expect(renderToStaticMarkup(createElement(MenuRowContent, { item }))).toContain(">⌘⇧L</kbd>");
    expect(menuItemName(item)).toBe("Light theme, ⌘⇧L");
  });

  it("on Windows", () => {
    shell("win32");
    expect(renderToStaticMarkup(createElement(TooltipBubble, { label: "Sidebar", kbd: "Ctrl+B" }))).toContain(">Ctrl+B</kbd>");
    expect(renderToStaticMarkup(createElement(Kbd, null, "Alt+N"))).toContain(">Alt+N</kbd>");
  });

  it("the shared components carry it, so no caller writes ⌘ by hand", () => {
    expect(code("components/ui/Tooltip.tsx")).toContain("{shownKey(kbd)}");
    expect(code("components/ui/Tooltip.tsx")).toContain("ariaKeyShortcuts(shownKey(kbd))");
    expect(code("components/ui/Kbd.tsx")).toContain("{shownKey(k)}");
    expect(code("components/ui/Menu.tsx")).toContain("{shownKey(item.shortcut)}");
    // T-020's interim helper moved here; nothing imports the old module.
    expect(() => code("components/omnibox/platformKeys.ts")).toThrow();
  });
});

describe("WindowControls: – □ ✕", () => {
  const draw = (show?: boolean) => renderToStaticMarkup(createElement(WindowControls, { show }));

  it("Windows/Linux: Minimize, Maximize, Close, in that order, as a group", () => {
    for (const p of ["win32", "linux"]) {
      shell(p);
      const html = draw();
      expect(html).toContain('class="mf-winctl-app" role="group" aria-label="Window"');
      const labels = [...html.matchAll(/<button[^>]*aria-label="([^"]+)"/g)].map((m) => m[1]);
      expect(labels).toEqual(["Minimize", "Maximize", "Close"]);
      expect(html).toContain('class="mf-wb mf-wb-close"');
      // 10 px glyphs.
      expect(html.match(/<svg class="mf-wb-glyph" viewBox="0 0 10 10" width="10" height="10"/g)).toHaveLength(3);
    }
  });

  it("macOS and a browser: nothing", () => {
    shell("darwin");
    expect(draw()).toBe("");
    shell(undefined);
    expect(draw()).toBe("");
  });

  it("a pop-out's bar can ask for them outright", () => {
    shell(undefined);
    expect(draw(true)).toContain("mf-winctl-app");
    shell("win32");
    expect(draw(false)).toBe("");
  });

  it("each button presses the shell's bridge; Maximize follows the window to Restore", () => {
    const src = code("components/WindowControls.tsx");
    expect(src).toContain('onClick={press("minimize")}');
    expect(src).toContain('onClick={press("toggleMaximize")}');
    expect(src).toContain('onClick={press("close")}');
    expect(src).toContain('const maxLabel = max ? "Restore" : "Maximize";');
    expect(src).toContain('<Glyph name={max ? "restore" : "max"} />');
    // Asked once (a window restored maximized sends no change), then followed,
    // and the listener let go on unmount.
    expect(src).toContain("w?.isMaximized?.()");
    expect(src).toContain("const off = w?.onMaximizedChanged?.(");
    expect(src).toContain('if (typeof off === "function") off();');
  });

  it("46 × 38 each, glyphs at 80%, Close hovers the system's red with a white glyph", () => {
    const sheet = css("components/WindowControls.css");
    expect(sheet).toMatch(/\.mf-winctl-app \.mf-wb \{[^}]*width: 46px;[^}]*height: 100%;/);
    expect(sheet).toMatch(/\.mf-winctl-app \.mf-wb \{[^}]*color: color-mix\(in srgb, var\(--text\) 80%, transparent\);/);
    expect(sheet).toMatch(/\.mf-winctl-app \.mf-wb:hover \{[^}]*background: var\(--hover\);/);
    expect(sheet).toMatch(/\.mf-winctl-app \.mf-wb-close:hover,\s*\.mf-winctl-app \.mf-wb-close:active \{\s*background: #c42b1c;\s*color: #fff;/);
    expect(sheet).toMatch(/\.mf-winctl-app \{[^}]*-webkit-app-region: no-drag;/);
    // An older shell's overlay never shows beside them.
    expect(sheet).toMatch(/body:has\(\.mf-winctl-app\) #mf-winctl \{\s*display: none !important;/);
  });
});

describe("the upper bar is the title bar", () => {
  it("the buttons end the right group, after the gear", () => {
    const bar = code("components/TopBar.tsx");
    const gear = bar.indexOf('id="settings-btn"');
    const wc = bar.indexOf("<WindowControls />");
    expect(gear).toBeGreaterThan(0);
    expect(wc).toBeGreaterThan(gear);
    expect(bar.indexOf("<FeatureTips />")).toBeGreaterThan(wc);
    // The shell's overlay is no longer measured.
    expect(bar).not.toContain("mf-winctl");
    expect(bar).not.toContain("--winctl-w");
  });

  it("the bar drags, every control opts out, the gutters keep 16 px", () => {
    const sheet = css("components/TopBar.css");
    expect(sheet).toMatch(/#topbar \{[^}]*-webkit-app-region: drag;/);
    expect(sheet).toMatch(/#topbar button,\s*#topbar input,\s*#topbar \[role="button"\],\s*#topbar \.tb-box-slot \{\s*-webkit-app-region: no-drag;/);
    expect(sheet).toMatch(/#topbar \.tb-drag \{[^}]*min-width: 16px;/);
    // 8 px to the edge in a browser and on macOS; the buttons take the edge
    // on Windows/Linux.
    expect(sheet).toMatch(/#topbar \.tb-side-r \{[^}]*padding-right: var\(--s2\);/);
    expect(sheet).toMatch(/#topbar \.tb-side-r:has\(> \.mf-winctl-app\) \{\s*padding-right: 0;/);
    // macOS: the first 76 px are the lights', and the slot closes in full screen.
    expect(sheet).toMatch(/#topbar\[data-mac-lights\] \.tb-side-l \{\s*padding-left: 76px;/);
    expect(sheet).not.toContain("#mf-winctl");
  });

  it("a pop-out gets the same frame, without the views", () => {
    const pop = code("popout/PopoutApp.tsx");
    expect(pop).toContain("{shellButtons && <WindowControls show />}");
    expect(pop).toContain("useState(drawsWindowButtons)");
    const sheet = css("popout/PopoutApp.css");
    expect(sheet).toMatch(/#popout-bar \{[^}]*height: var\(--upper-bar-h, 38px\);/);
    expect(sheet).toMatch(/#popout-bar\[data-mac-lights\] \{\s*padding-left: 76px;/);
  });
});

describe("the first-run card's layer never takes the frame away", () => {
  it("lifts the window buttons above the layer and leaves a strip that drags the window", () => {
    const wc = css("components/WindowControls.css");
    const fr = css("components/firstrun/firstRun.css");
    // The layer covers the whole window, above the upper bar.
    expect(fr).toMatch(/\.fr-layer \{\s*position: fixed;\s*inset: 0;\s*z-index: 790;/);
    const lift = wc.slice(wc.indexOf("body:has(.fr-layer) .mf-winctl-app {"));
    expect(lift).toMatch(/^body:has\(\.fr-layer\) \.mf-winctl-app \{\s*position: fixed;\s*top: 0;\s*right: 0;\s*height: 38px;\s*z-index: 800;/);
    const strip = wc.slice(wc.indexOf(".fr-layer::before {"));
    expect(strip).toMatch(/^\.fr-layer::before \{[^}]*height: 38px;\s*-webkit-app-region: drag;/);
  });
});
