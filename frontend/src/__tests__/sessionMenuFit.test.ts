/** The session menu fits the window (UX round 5, finding 9: with More ▸
 * unfolded, the pane ⋯ menu ran off the bottom of a 900 px screen and put
 * Delete… at y≈889). Both hosts — the pane header's ⋯ (PaneMoreMenu) and the
 * sidebar row's ⋮ (RowMenu) — are placed by lib/menuPlace after a hidden
 * measuring pass, re-fit as the menu grows, and on a window too short for it
 * scroll their items with Close / Delete… pinned at the foot. The numbers are
 * the real ones measured in the lab sandbox. */

import { describe, expect, it } from "vitest";
import { placeMenu, refitMenu, MENU_MARGIN } from "../lib/menuPlace";
import { code, css } from "./sourceText";

const m = MENU_MARGIN;
// The pane header's ⋯ at 1440 px wide: right edge 1417, 61–77 px from the top.
const paneBtn = { x: 1417, y: 77 + 4, flipY: 61 - 4, align: "end" as const };

describe("the pane ⋯ menu, More ▸ unfolded", () => {
  it("1440×900: hangs under the ⋯ folded, then nudges up so Delete… stays on screen", () => {
    const folded = placeMenu(paneBtn, 280, 470, 1440, 900);
    expect(folded).toEqual({ left: 1417 - 280, top: 81, maxHeight: 900 - 2 * m });
    const unfolded = refitMenu(folded, 280, 813, 1440, 900);
    expect(unfolded.top).toBe(900 - m - 813);
    expect(unfolded.top + 813).toBeLessThanOrEqual(900 - m);
  });

  it("1280×720: taller than the window, so it is capped at it and scrolls", () => {
    const folded = placeMenu({ ...paneBtn, x: 1257 }, 280, 470, 1280, 720);
    const unfolded = refitMenu(folded, 280, 813, 1280, 720);
    expect(unfolded).toEqual({ left: 1257 - 280, top: m, maxHeight: 720 - 2 * m });
  });

  it("opened with More ▸ already tall (a pane low in a 2×2): flips above the ⋯", () => {
    const low = { x: 1417, y: 500 + 4, flipY: 484 - 4, align: "end" as const };
    expect(placeMenu(low, 280, 420, 1440, 900).top).toBe(480 - 420);
  });
});

describe("both hosts measure first and keep the whole menu on screen", () => {
  it("the tile ⋯ is THE ui/Menu, placed and kept on screen by ui/placement (measured, collision-aware)", () => {
    const pane = code("components/grid/PaneMoreMenu.tsx");
    expect(pane).toContain('import { Menu, useMenuTrigger, type MenuEntry, type MenuHead } from "../ui/Menu";');
    expect(pane).toContain('{m.open && <Menu {...m.menuProps} label="Session" head={head} entries={build(ask)} align="end" pinFrom="close" />}');
    expect(code("components/ui/Menu.tsx")).toContain("useFloatPosition(anchor, surfaceRef, {");
    // Its old placement, pinned under the button with no measurement, is gone.
    expect(pane).not.toContain("window.innerWidth - r.right");
    expect(pane).not.toMatch(/right: pos\.right/);
  });

  it("the row ⋮ menu is a ui/Menu, placed by ui/placement (measured hidden, capped at the window)", () => {
    // T-024: the row's session menu mounts ui/Menu; ui/placement measures it
    // at its natural size before placing and caps it at the window.
    expect(code("components/sidebar/RowMenu.tsx")).toContain("<Menu");
    const place = code("components/ui/placement.ts");
    expect(place).toContain('el.style.maxHeight = "";');
    expect(place).toContain('visibility: "hidden"');
  });

  it("the pane menu's items scroll inside its placed height, not a guessed 100vh - 120px", () => {
    const sheet = css("components/sidebar/SessionMenu.css");
    const rule = /\.sm-list \{([^}]*)\}/.exec(sheet)?.[1] ?? "";
    expect(rule).toContain("min-height: 0");
    expect(rule).toContain("overflow-y: auto");
    expect(rule).not.toContain("100vh");
  });

  it("Close and Delete… are pinned at the foot of a menu that scrolls", () => {
    const rule = /\.sm-list-foot \{([^}]*)\}/.exec(css("components/sidebar/SessionMenu.css"))?.[1] ?? "";
    expect(rule).toContain("position: sticky");
    expect(rule).toContain("bottom: 0");
    expect(rule).toContain("background: var(--panel)");
  });

  it("More is a submenu in the row's ui/Menu, and unfolds in place in the pane's list", () => {
    const menu = code("components/sidebar/SessionMenu.tsx");
    // The groups' rare ones come first under it (whole-day judge, fault 18).
    expect(menu).toContain("const more = [...rare, ...model.more];");
    expect(menu).toContain('out.push({ id: "more", label: "More", submenu: more.map((it) => toEntry(it, run)) });');
    // One submenu unfolds at a time (More, or Move to's computers).
    expect(menu).toContain("if (e.submenu && openSub === (e.id ?? e.label))");
    expect(menu).toContain("for (const s of e.submenu) if (s.kind !== \"group\") body.push(row(s));");
  });
});
