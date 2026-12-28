/** The session menu fits where there is room, says when rows are hidden,
 * and keeps Close session in view (judge 7 newcomer 4: the menu opened
 * upward, stopped at Workers at 1440×900 or Account at 1024×768, and Close,
 * Move to and Hide were below the fold with no cue). */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Menu, menuHidesBelow, type MenuEntry } from "../components/ui/Menu";
import { place } from "../components/ui/placement";
import { code, css } from "./sourceText";

describe("a menu opens where there is room", () => {
  // A pane's ⋯ in the lower row at 1024×768; the menu is 600 tall.
  const anchor = { x: 600, y: 414, width: 24, height: 24 };
  const menu = { width: 340, height: 600 };
  const vp = { width: 1024, height: 768 };
  it("a menu slides along the window to fit whole, over its trigger, rather than scroll", () => {
    const p = place(anchor, menu, vp, { side: "bottom", align: "end", slide: true });
    expect(p.maxHeight).toBeUndefined();
    expect(p.y).toBeGreaterThanOrEqual(8);
    expect(p.y + menu.height).toBeLessThanOrEqual(vp.height - 8);
  });
  it("without slide (a tooltip, a popover) it keeps clear of what it points at, and scrolls", () => {
    const p = place(anchor, menu, vp, { side: "bottom", align: "end" });
    expect(p.maxHeight).toBe(anchor.y - 4 - 8);
  });
  it("taller than the window, it scrolls in the bigger side as before", () => {
    const p = place(anchor, { width: 340, height: 900 }, vp, { side: "bottom", slide: true });
    expect(p.maxHeight).toBeDefined();
  });
  it("every first-level menu slides; a submenu keeps its own rule", () => {
    expect(code("components/ui/Menu.tsx")).toContain("...(level ? {} : { slide: true }),");
  });
});

describe("when it still must scroll", () => {
  const entries: MenuEntry[] = [
    { id: "rename", label: "Rename…" },
    { kind: "group" },
    { id: "hide", label: "Hide" },
    { id: "close", label: "Close session…", danger: true },
  ];
  it("Close session's group stays at the foot in the pane's menu and the sidebar's", () => {
    const html = renderToStaticMarkup(h(Menu, { label: "Session", entries, anchor: { point: { x: 0, y: 0 } }, onClose: () => {}, pinFrom: "close" }));
    const foot = html.indexOf('class="mf-mfoot is-pinned"');
    expect(foot).toBeGreaterThan(-1);
    expect(html.indexOf("Close session…")).toBeGreaterThan(foot);
    expect(html.indexOf("Hide")).toBeLessThan(foot);
    expect(code("components/grid/PaneMoreMenu.tsx")).toContain('pinFrom="close"');
    expect(code("components/sidebar/RowMenu.tsx")).toContain('pinFrom="close"');
    // The one order stays: Close is still the last row.
    expect(html.slice(html.lastIndexOf('role="menuitem"'))).toContain("Close session…");
  });
  it("a menu with no pinFrom has no foot until it scrolls", () => {
    const html = renderToStaticMarkup(h(Menu, { label: "Session", entries, anchor: { point: { x: 0, y: 0 } }, onClose: () => {} }));
    expect(html).not.toContain("mf-mfoot");
  });
  it("rows hidden below the ones in view show the cue", () => {
    expect(menuHidesBelow({ scrollTop: 0, clientHeight: 400, scrollHeight: 600 })).toBe(true);
    expect(menuHidesBelow({ scrollTop: 200, clientHeight: 400, scrollHeight: 600 })).toBe(false);
    expect(menuHidesBelow({ scrollTop: 0, clientHeight: 600, scrollHeight: 600 })).toBe(false);
    const sheet = css("components/ui/float.css");
    expect(sheet).toMatch(/\.mf-mfoot \{[^}]*position: sticky;/);
    expect(sheet).toMatch(/\.mf-mmore \{[^}]*linear-gradient/);
    expect(code("components/ui/Menu.tsx")).toContain('<Icon name="chev-d" size={14} />');
  });
});
