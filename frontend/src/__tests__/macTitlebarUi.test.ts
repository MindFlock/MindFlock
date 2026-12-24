/** The macOS title bar, frontend half: TopBar's two attributes and mirrored
 * cluster, and the stylesheet rules that make room for the traffic lights.
 *
 * Moved from tests/unit/test_mac_titlebar.py's bundle checks. The electron
 * side (main.js / preload.js) and the source-structure checks of TopBar.tsx /
 * shell.ts stay there, as does the served-vs-source gap comparison (a
 * freshness contract); lib/shell's strict `=== true` gate is driven in
 * shell.test.ts. */

import { describe, expect, it } from "vitest";
import { ALL_CODE, cssRule, src } from "./sourceText";

const TOPBAR = src("components/TopBar.tsx");
const CSS = src("components/TopBar.css");

describe("TopBar.css: room for the lights (SPEC §5.1.1)", () => {
  it("keeps the first 76 px free, keyed on data-mac-lights, never on data-mac", () => {
    // Keyed on data-mac it would leave a hole in fullscreen, where macOS hides
    // the lights and no button occupies it.
    expect(cssRule(CSS, "#topbar[data-mac-lights] .tb-side-l")).toContain("padding-left: 76px");
    expect(cssRule(CSS, "#topbar[data-mac]")).toBe("");
    expect(cssRule(CSS, "#topbar[data-mac] .tb-side-l")).toBe("");
  });
});

describe("TopBar.tsx and lib/shell.ts carry the mac title bar", () => {
  it("marks the layout with both attributes; nothing mirrors to the right any more", () => {
    expect(TOPBAR).toContain("data-mac={");
    expect(TOPBAR).toContain("data-mac-lights={");
    // 1.0: the logo starts at 76 px, the right group ends at the gear (no
    // mirrored cluster, no tb-end).
    expect(TOPBAR).not.toContain("tb-end");
    expect(TOPBAR).not.toContain("{!mac &&");
  });

  it("reads the bridge's capability strictly, and subscribes to fullscreen", () => {
    const shell = src("lib/shell.ts");
    expect(shell).toMatch(/nativeTitleBar\)? === true/);
    expect(shell).toContain("onFullScreenChanged");
    expect(TOPBAR).toContain("onFullScreenChanged(setFullScreen)");
  });

  it("draws each piece once: the logo, the mic, the bell; a drag gutter on each side of the box", () => {
    expect(ALL_CODE.split('id="theme-btn"').length - 1).toBe(0);
    expect(ALL_CODE.split('id="brand-logo"').length - 1).toBe(1);
    expect(TOPBAR.split("<NotificationsBell />").length - 1).toBe(1);
    expect(TOPBAR.split("<TopBarMic />").length - 1).toBe(1);
    expect(ALL_CODE.split('id="mic-btn"').length - 1).toBe(1);
    expect(TOPBAR.split('<span className="tb-drag" aria-hidden="true" />').length - 1).toBe(2);
    const box = TOPBAR.indexOf("<TopBoxSlot showMic={showMic} />");
    const drags = [...TOPBAR.matchAll(/<span className="tb-drag"/g)].map((m) => m.index!);
    expect(drags[0]).toBeLessThan(box);
    expect(drags[1]).toBeGreaterThan(box);
  });
});
