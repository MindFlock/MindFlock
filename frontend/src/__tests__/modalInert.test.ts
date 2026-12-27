/** With Settings, Incoming or any dialog open, the view underneath is out of
 * a screen reader's reach and out of Tab's (`inert`, SPEC §15.1), while the
 * dialog on top, a nested dialog, the notices, the corner card and the
 * menus and pickers opened from a dialog stay reachable; closing gives back
 * only what it took, and focus goes back where it was.
 *
 * ui/inert.ts's walk runs over a small stand-in tree here (the vitest
 * environment has no DOM); the wiring into Modal and ui/Dialog is read from
 * the source. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

const { inertAround, KEEP_REACHABLE, TOP_BARS } = await import("../components/ui/inert");

type N = { name: string; children: N[]; inert: boolean; tagName?: string; contains(o: N | null): boolean };
function el(name: string, children: N[] = [], tagName = "DIV"): N {
  const n: N = {
    name,
    children,
    inert: false,
    tagName,
    contains(o) {
      if (!o) return false;
      return o === n || n.children.some((c) => c.contains(o));
    },
  };
  return n;
}

/** <body>: #root (the app: bars, sidebar, the view, the notices, the corner
 * card, Settings' page), then what ui/ portals into <body>. */
function page() {
  const topbar = el("topbar");
  const lower = el("lower");
  const sidebar = el("sidebar");
  const view = el("view");
  const toasts = el("toasts");
  const corner = el("corner");
  const settings = el("settings");
  const root = el("root", [topbar, sidebar, view, lower, toasts, corner, settings]);
  const dialog = el("dialog");
  const nested = el("nested");
  const picker = el("picker");
  const script = el("script", [], "SCRIPT");
  const body = el("body", [root, dialog, nested, picker, script]);
  return { body, root, topbar, lower, sidebar, view, toasts, corner, settings, dialog, nested, picker, script };
}
const names = (ns: N[]) => ns.map((n) => n.name).sort();

describe("the page under a dialog is inert", () => {
  it("a dialog on top: the app goes inert around the notices and the corner card; a picker it opened stays", () => {
    const p = page();
    const made = inertAround(p.body, [p.dialog, p.toasts, p.corner, p.picker]) as N[];
    expect(names(made)).toEqual(["nested", "settings", "sidebar", "topbar", "lower", "view"].sort());
    for (const keep of [p.dialog, p.toasts, p.corner, p.picker, p.root, p.script]) expect(keep.inert, keep.name).toBe(false);
  });

  it("a nested dialog is the top: the one under it goes inert too", () => {
    const p = page();
    inertAround(p.body, [p.nested, p.toasts, p.corner]);
    expect(p.dialog.inert).toBe(true);
    expect(p.nested.inert).toBe(false);
  });

  it("Settings (a page under the two top bars) keeps the bars reachable, not the view", () => {
    const p = page();
    inertAround(p.body, [p.settings, p.topbar, p.lower, p.toasts, p.corner]);
    expect(p.view.inert).toBe(true);
    expect(p.sidebar.inert).toBe(true);
    expect([p.topbar.inert, p.lower.inert, p.settings.inert]).toEqual([false, false, false]);
  });

  it("gives back only what it made inert", () => {
    const p = page();
    p.view.inert = true; // someone else's
    const made = inertAround(p.body, [p.dialog, p.toasts, p.corner]) as N[];
    expect(made).not.toContain(p.view);
    for (const n of made) n.inert = false;
    expect(p.view.inert).toBe(true);
  });

  it("what stays reachable: menus, pickers and popovers, the notices, the corner card, anything marked", () => {
    for (const s of [".mf-float", ".ui-toasts", ".corner-card", "[data-keep-reachable]"]) expect(KEEP_REACHABLE).toContain(s);
    expect(TOP_BARS).toBe("#topbar, .mf-lower-bar");
  });
});

describe("every dialog holds it", () => {
  it("ui/Dialog (and so ui/Confirm and every dialog on it) holds the page while open, the whole layer kept", () => {
    const d = code("components/ui/Dialog.tsx");
    expect(d).toContain('const unhold = holdInert(el.closest(".ui-dlg-layer") ?? el);');
    // Released on close, before focus goes back to the opener.
    expect(d).toMatch(/document\.removeEventListener\("focusin", onFocusIn\);\s*unhold\(\);/);
    // Back to the opener, or the menu's trigger when a menu row opened it
    // (focusBack.ts; focusBack.test.ts checks the walk).
    expect(d).toMatch(/const back = orphaned \? focusBackTarget\(from, fromBehind\) : null;\s*if \(back\) back\.focus\(\{ preventScroll: true \}\);/);
    // A dialog that opened by itself (keepFocus) holds nothing.
    expect(d.indexOf("if (keepFocus) return;")).toBeLessThan(d.indexOf("holdInert("));
  });

  it("Modal (Settings, Incoming) holds it with the two top bars kept, and gives focus back on close", () => {
    const m = code("components/Modal.tsx");
    expect(m).toContain("const unhold = keepFocus ? () => {} : holdInert(node, TOP_BARS);");
    expect(m).toMatch(/pop\(\);\s*unhold\(\);/);
    expect(m).toMatch(/const back = orphaned \? focusBackTarget\(first\?\.el, null\) \?\? focusBackTarget\(prev, first\?\.behind\) : null;\s*if \(back\) back\.focus\(\{ preventScroll: true \}\);/);
  });

  it("what sits above dialogs by design stays reachable: the folder window and the coach tour", () => {
    expect(code("components/FolderPickerWindow.tsx")).toContain('data-keep-reachable=""');
    expect(code("components/onboarding/CoachTour.tsx")).toContain('data-keep-reachable=""');
  });

  it("the notices and the corner card carry the classes it keeps", () => {
    expect(code("components/ui/Toast.tsx")).toContain('className="ui-toasts"');
    expect(code("components/decisions/CornerCard.tsx")).toContain('className="corner-card"');
  });
});
