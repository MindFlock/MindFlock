/** The floating surfaces (T-005, SPEC §4.7): ui/Menu (and ContextMenu),
 * ui/Popover, ui/Tooltip, and the placement every one of them shares.
 *
 * What is pinned: where a surface goes (under its trigger, at the pointer,
 * beside a row for a submenu) and how it flips and shifts to stay on screen;
 * the menu's order (groups, hairlines, danger always last); type-ahead; a
 * row's spoken name ("Rename, F2") and aria-keyshortcuts; the SSR markup of
 * each component (roles, ARIA, the row anatomy) as snapshots; and the
 * stylesheet's contract with the tokens (no raw colours, the spec's sizes).
 * The vitest environment is node: components render through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  ContextMenu,
  Menu,
  ariaKeyShortcuts,
  arrangeMenu,
  menuItemName,
  typeAheadIndex,
  type MenuEntry,
} from "../components/ui/Menu";
import { Popover, PopoverFrame } from "../components/ui/Popover";
import { TOOLTIP_DELAY, Tooltip, TooltipBubble } from "../components/ui/Tooltip";
import { place } from "../components/ui/placement";
import FLOAT_CSS from "../components/ui/float.css?raw";

const VP = { width: 1280, height: 800 };
const MENU = { width: 240, height: 300 };

describe("place: where a float goes", () => {
  it("opens under its trigger, lined up with its start edge, 4 px below", () => {
    const p = place({ x: 100, y: 40, width: 80, height: 28 }, MENU, VP);
    expect(p).toEqual({ x: 100, y: 72, side: "bottom", align: "start" });
  });

  it("flips above the trigger near the window's bottom edge", () => {
    const p = place({ x: 100, y: 700, width: 80, height: 28 }, MENU, VP);
    expect(p.side).toBe("top");
    expect(p.y).toBe(700 - 4 - MENU.height);
  });

  it("lines up with the trigger's end edge near the window's right edge", () => {
    const p = place({ x: 1200, y: 40, width: 72, height: 28 }, MENU, VP);
    expect(p.align).toBe("end");
    expect(p.x).toBe(1200 + 72 - MENU.width);
    expect(p.x + MENU.width).toBeLessThanOrEqual(VP.width - 8);
  });

  it("a context menu opens down-right of the pointer, and up-left in the bottom-right corner", () => {
    expect(place({ x: 300, y: 200, width: 0, height: 0 }, MENU, VP, { gap: 0 })).toMatchObject({ x: 300, y: 200 });
    const p = place({ x: 1270, y: 790, width: 0, height: 0 }, MENU, VP, { gap: 0 });
    expect(p).toMatchObject({ x: 1270 - MENU.width, y: 790 - MENU.height, side: "top", align: "end" });
  });

  it("a submenu opens to the right of its row, and to the left near the right edge", () => {
    const row = { x: 400, y: 120, width: 232, height: 28 };
    const right = place(row, MENU, VP, { side: "right", offset: -5, gap: 2 });
    expect(right).toMatchObject({ x: 634, y: 115, side: "right" });
    const left = place({ ...row, x: 1000 }, MENU, VP, { side: "right", offset: -5, gap: 2 });
    expect(left).toMatchObject({ x: 1000 - 2 - MENU.width, side: "left" });
  });

  it("a submenu near the bottom slides up to stay on screen", () => {
    const p = place({ x: 400, y: 760, width: 232, height: 28 }, MENU, VP, { side: "right", offset: -5 });
    expect(p.y + MENU.height).toBeLessThanOrEqual(VP.height - 8);
  });

  it("too tall for either side: the roomier side, and it scrolls", () => {
    const p = place({ x: 100, y: 500, width: 80, height: 28 }, { width: 240, height: 900 }, VP);
    expect(p.side).toBe("top");
    expect(p.maxHeight).toBe(500 - 4 - 8);
    expect(p.y).toBe(8);
  });

  it("never leaves the window's margins", () => {
    const p = place({ x: -50, y: 40, width: 20, height: 20 }, MENU, { width: 300, height: 800 });
    expect(p.x).toBe(8);
    const q = place({ x: 250, y: 40, width: 20, height: 20 }, MENU, { width: 300, height: 800 });
    expect(q.x).toBeGreaterThanOrEqual(8);
    expect(q.x + MENU.width).toBeLessThanOrEqual(300 - 8 + 0.5);
  });

  it("a tooltip is centred under its button", () => {
    const p = place({ x: 100, y: 40, width: 28, height: 28 }, { width: 60, height: 24 }, VP, { align: "center", gap: 6 });
    expect(p).toMatchObject({ x: 84, y: 74, align: "center" });
  });
});

const noop = () => {};
const ENTRIES: MenuEntry[] = [
  { label: "Open terminal", icon: "terminal", shortcut: "Enter" },
  { label: "Close session", icon: "trash", danger: true },
  { label: "Rename", icon: "edit", shortcut: "F2" },
  { label: "Copy branch name", detail: "feat/password-reset" },
  { kind: "group", label: "Ship" },
  { label: "Push", icon: "push" },
  { label: "Open the PR", icon: "pr", disabled: "no PR yet" },
  { label: "Move to", icon: "k-move", submenu: [{ label: "This Mac", checked: true }, { label: "Studio" }] },
  { kind: "group" },
  { kind: "group" },
  { label: "Pin to Favorites", icon: "pin", checked: true },
  { label: "Show hidden", checked: false },
];

describe("arrangeMenu: the order a menu draws", () => {
  it("keeps groups in order, turns an unlabelled group into a hairline and drops empty ones", () => {
    const s = arrangeMenu(ENTRIES);
    expect(s.map((x) => [x.label ?? null, x.sep, x.items.map((i) => i.label)])).toEqual([
      [null, false, ["Open terminal", "Rename", "Copy branch name"]],
      ["Ship", false, ["Push", "Open the PR", "Move to"]],
      [null, true, ["Pin to Favorites", "Show hidden"]],
      [null, true, ["Close session"]],
    ]);
  });

  it("a danger row is always last, behind a hairline, wherever it was written", () => {
    const s = arrangeMenu(ENTRIES);
    const last = s[s.length - 1];
    expect(last.sep).toBe(true);
    expect(last.items.every((i) => i.danger)).toBe(true);
    expect(s.slice(0, -1).flatMap((x) => x.items).some((i) => i.danger)).toBe(false);
  });

  it("a menu of only a danger row has no hairline above it; a leading group label stays", () => {
    expect(arrangeMenu([{ label: "Delete", danger: true }])).toEqual([{ sep: false, items: [{ label: "Delete", danger: true }] }]);
    expect(arrangeMenu([{ kind: "group", label: "Recent" }, { label: "a" }])[0]).toMatchObject({ label: "Recent", sep: false });
  });
});

describe("typeAheadIndex", () => {
  const L = ["Open terminal", "Rename", "Restart", "Copy branch name", "Move to"];
  it("jumps to the next row starting with the letters, wrapping", () => {
    expect(typeAheadIndex(L, 0, "r")).toBe(1);
    expect(typeAheadIndex(L, 4, "o")).toBe(0);
    expect(typeAheadIndex(L, -1, "m")).toBe(4);
  });
  it("the same letter again steps through the rows that start with it", () => {
    expect(typeAheadIndex(L, 1, "rr")).toBe(2);
    expect(typeAheadIndex(L, 2, "rrr")).toBe(1);
  });
  it("more letters narrow it, keeping the current row while it still matches", () => {
    expect(typeAheadIndex(L, 1, "res")).toBe(2);
    expect(typeAheadIndex(L, 1, "ren")).toBe(1);
  });
  it("no match, no move", () => {
    expect(typeAheadIndex(L, 0, "z")).toBe(-1);
    expect(typeAheadIndex([], 0, "a")).toBe(-1);
  });
});

describe("a row's name and keys", () => {
  it("reads 'Rename, F2'", () => {
    expect(menuItemName({ label: "Rename", shortcut: "F2" })).toBe("Rename, F2");
  });
  it("a dimmed row says why; a detail is read too", () => {
    expect(menuItemName({ label: "Open the PR", disabled: "no PR yet", detail: "ignored" })).toBe("Open the PR, no PR yet");
    expect(menuItemName({ label: "Copy branch name", detail: "main" })).toBe("Copy branch name, main");
  });
  it("shown shortcuts become aria-keyshortcuts", () => {
    expect(ariaKeyShortcuts("F2")).toBe("F2");
    expect(ariaKeyShortcuts("⌘K")).toBe("Meta+K");
    expect(ariaKeyShortcuts("⌘⇧P")).toBe("Meta+Shift+P");
    expect(ariaKeyShortcuts("Ctrl+Shift+P")).toBe("Control+Shift+P");
    expect(ariaKeyShortcuts("Alt+r")).toBe("Alt+R");
    expect(ariaKeyShortcuts("Esc")).toBe("Escape");
    expect(ariaKeyShortcuts("Enter")).toBe("Enter");
  });
});

/** Pretty-print one element per line so a snapshot diff reads; an icon is
 * kept as its name (its drawing is the icon set's business, not this). */
function lines(html: string): string {
  return html.replace(/<svg class="([^"]*)" data-icon="([^"]+)"[^]*?<\/svg>/g, '<svg class="$1" data-icon="$2"/>').replace(/></g, ">\n<");
}

describe("Menu (SSR)", () => {
  const html = renderToStaticMarkup(
    createElement(Menu, {
      label: "Session",
      anchor: { point: { x: 10, y: 10 } },
      onClose: noop,
      head: { title: "api-auth", sub: "api-auth · feat/password-reset · Claude Code", icon: "agent" },
      entries: ENTRIES,
    }),
  );

  it("is a named menu of menuitems", () => {
    expect(html).toContain('role="menu" aria-label="Session"');
    expect(html.match(/role="menuitem(checkbox)?"/g)).toHaveLength(9);
  });

  it("a row reads with its shortcut and carries aria-keyshortcuts", () => {
    expect(html).toContain('aria-label="Rename, F2" aria-keyshortcuts="F2"');
    expect(html).toContain('<kbd class="mf-mrow-key" aria-hidden="true">F2</kbd>');
  });

  it("the head has the title and the muted sub-line", () => {
    expect(html).toContain('<span class="mf-mhead-title">api-auth</span>');
    expect(html).toContain('<span class="mf-mhead-sub">api-auth · feat/password-reset · Claude Code</span>');
  });

  it("a dimmed row is aria-disabled and shows its reason as the detail", () => {
    expect(html).toMatch(/class="mf-mrow is-disabled"[^>]*aria-label="Open the PR, no PR yet"[^>]*aria-disabled="true"/);
    expect(html).toContain('<span class="mf-mrow-detail">no PR yet</span>');
  });

  it("a submenu row says it opens a menu and shows a chevron", () => {
    expect(html).toMatch(/aria-label="Move to" aria-haspopup="menu" aria-expanded="false"[^]*?data-icon="chev-r"/);
  });

  it("toggles are menuitemcheckbox with aria-checked; on shows the check in the icon column", () => {
    expect(html).toMatch(/role="menuitemcheckbox"[^>]*class="mf-mrow is-checked"[^>]*aria-checked="true"/);
    expect(html).toMatch(/role="menuitemcheckbox"[^>]*aria-label="Show hidden"[^>]*aria-checked="false"/);
  });

  it("the danger row is the last row, red, behind a hairline", () => {
    const rows = [...html.matchAll(/role="menuitem(?:checkbox)?"[^>]*aria-label="([^"]+)"/g)].map((m) => m[1]);
    expect(rows[rows.length - 1]).toBe("Close session");
    expect(html).toMatch(/<div role="separator" class="mf-msep"><\/div><div role="menuitem"[^>]*class="mf-mrow is-danger"/);
  });

  it("a labelled group is a role=group named by its label", () => {
    expect(html).toMatch(/<div class="mf-mlabel" id="([^"]+)" aria-hidden="true">Ship<\/div><div role="group" aria-labelledby="\1">/);
  });

  it("a row with no icon keeps the empty icon column so labels line up", () => {
    expect(html).toContain('<span class="mf-mrow-ic" aria-hidden="true"></span><span class="mf-mrow-label">Copy branch name</span>');
  });

  it("is drawn hidden until it is measured and placed", () => {
    expect(html).toMatch(/class="mf-float mf-menu"[^>]*style="left:0;top:0;visibility:hidden"/);
  });

  it("matches its snapshot", () => {
    expect(lines(html)).toMatchSnapshot();
  });

  it("ContextMenu is the same menu", () => {
    const c = renderToStaticMarkup(
      createElement(ContextMenu, { label: "Session", at: { x: 5, y: 5 }, onClose: noop, entries: ENTRIES }),
    );
    expect(c).toContain('role="menu" aria-label="Session"');
    expect(c.match(/role="menuitem(checkbox)?"/g)).toHaveLength(9);
  });
});

describe("Popover (SSR)", () => {
  const html = renderToStaticMarkup(
    createElement(
      Popover,
      {
        title: "Usage",
        status: "updated 2 min ago",
        anchor: { rect: { x: 0, y: 0, width: 40, height: 24 } },
        onClose: noop,
        id: "usage",
        action: { icon: "restart", label: "Refresh", onClick: noop },
        footer: [
          { label: "Accounts & limits", icon: "account" },
          { label: "Open Settings", icon: "gear", shortcut: "⌘," },
        ],
      },
      createElement("p", null, "42% of 5 hours"),
    ),
  );

  it("is a non-modal dialog named by its head's title", () => {
    expect(html).toContain('role="dialog" aria-modal="false" aria-labelledby="usage-title"');
    expect(html).toContain('<span class="mf-pophead-title" id="usage-title">Usage</span>');
    expect(html).toContain('<span class="mf-pophead-status">updated 2 min ago</span>');
  });

  it("the head's one icon action is a labelled button", () => {
    expect(html).toMatch(/<button type="button" class="btn btn-ghost btn-sm mf-pophead-action" aria-label="Refresh">/);
  });

  it("the body holds anything; footer rows are menu rows with a chevron", () => {
    expect(html).toContain('<div class="mf-popbody"><p>42% of 5 hours</p></div>');
    const foot = html.slice(html.indexOf('class="mf-popfoot"'));
    expect(foot.match(/class="mf-mrow"/g)).toHaveLength(2);
    expect(foot.match(/data-icon="chev-r"/g)).toHaveLength(2);
    expect(foot).toContain('aria-label="Open Settings, ⌘,"');
  });

  it("the footer is a small menu: one Tab stop, its rows menuitems", () => {
    expect(html).toContain('<div class="mf-popfoot" role="menu" aria-label="More about Usage">');
    const tabs = [...html.matchAll(/role="menuitem" tabindex="(-?\d)"/g)].map((m) => m[1]);
    expect(tabs).toEqual(["0", "-1"]);
  });

  it("is 340 wide by default", () => {
    expect(html).toMatch(/style="left:0;top:0;visibility:hidden;width:340px"/);
  });

  it("matches its snapshot", () => {
    expect(lines(html)).toMatchSnapshot();
  });

  it("a frame with no body and no footer is just the head", () => {
    const f = renderToStaticMarkup(createElement(PopoverFrame, { title: "Memory" }));
    expect(f).toBe('<div class="mf-pophead"><span class="mf-pophead-title">Memory</span></div>');
  });
});

describe("Tooltip (SSR)", () => {
  const btn = (label: string) => createElement("button", { "aria-label": label }, "x");

  it("waits 400 ms", () => {
    expect(TOOLTIP_DELAY).toBe(400);
  });

  it("closed, it is just the button: words that are its name are not said twice; the key goes on as aria-keyshortcuts", () => {
    const html = renderToStaticMarkup(createElement(Tooltip, { label: "Close", kbd: "Esc", children: btn("Close") }));
    expect(html).toBe('<span class="mf-tip-host"><button aria-label="Close" aria-keyshortcuts="Escape">x</button></span>');
  });

  it("other words describe the button", () => {
    const html = renderToStaticMarkup(createElement(Tooltip, { label: "Close this pane", children: btn("Close") }));
    const id = html.match(/aria-describedby="([^"]+)"/)![1];
    expect(html).toContain(`<span id="${id}" hidden="">Close this pane</span>`);
  });

  it("open, it is a role=tooltip float with the key chip", () => {
    const html = renderToStaticMarkup(createElement(Tooltip, { label: "Find", kbd: "⌘K", open: true, children: btn("Find") }));
    expect(html).toContain('role="tooltip" class="mf-float mf-tip"');
    expect(html).toContain('<kbd class="mf-tip-kbd" aria-hidden="true">⌘K</kbd>');
    expect(lines(html)).toMatchSnapshot();
  });

  it("the bubble alone", () => {
    expect(renderToStaticMarkup(createElement(TooltipBubble, { label: "More actions" }))).toBe(
      '<span class="mf-tip-text">More actions</span>',
    );
  });
});

describe("float.css: the tokens, the spec's sizes, no raw colour", () => {
  const rule = (sel: string) => {
    const m = FLOAT_CSS.match(new RegExp(sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s*\\{([^}]*)\\}"));
    return m ? m[1] : "";
  };

  it("one surface: --float, a 1 px --hair edge, radius 10, --shadow-float", () => {
    const s = rule(".mf-float");
    expect(s).toContain("background: var(--float)");
    expect(s).toContain("border: 1px solid var(--hair)");
    expect(s).toContain("border-radius: var(--r10)");
    expect(s).toContain("box-shadow: var(--shadow-float)");
  });

  it("a menu is 220–340 wide with a 4 px inset; a row is 28 px with a 16 px icon column", () => {
    const m = rule(".mf-menu");
    expect(m).toContain("padding: var(--s1)");
    expect(m).toContain("min-width: 220px");
    expect(m).toContain("max-width: 340px");
    expect(rule(".mf-mrow")).toContain("height: var(--menu-item-h)");
    expect(rule(".mf-mrow-ic")).toContain("width: var(--s4)");
  });

  it("dimmed rows are 45%; the danger row is red; a group label is 11 px muted", () => {
    expect(rule(".mf-mrow.is-disabled")).toContain("opacity: 0.45");
    expect(FLOAT_CSS).toMatch(/\.mf-mrow\.is-danger,\s*\.mf-mrow\.is-danger \.mf-mrow-ic\s*\{\s*color: var\(--danger-text\)/);
    expect(rule(".mf-mlabel")).toContain("font-size: var(--fs-micro)");
    expect(rule(".mf-mlabel")).toContain("color: var(--muted)");
  });

  it("a tooltip is radius 6 and 12 px", () => {
    const t = rule(".mf-tip");
    expect(t).toContain("border-radius: var(--r6)");
    expect(t).toContain("font-size: var(--fs-sm)");
  });

  it("floats come in over 120 ms, and not at all with reduce motion", () => {
    expect(rule(".mf-float")).toContain("animation: mf-float-in 120ms");
    expect(FLOAT_CSS).toMatch(/@media \(prefers-reduced-motion: reduce\)\s*\{\s*\.mf-float\s*\{\s*animation: none/);
  });

  it("no raw colours and no raw font sizes: tokens only", () => {
    const body = FLOAT_CSS.replace(/\/\*[^]*?\*\//g, "");
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(body).not.toMatch(/rgba?\(/);
    expect(body).not.toMatch(/font-size:\s*\d/);
  });
});
