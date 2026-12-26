/** The Sky's zoom readout as a menu (docs/flights.md "Round 17": task
 * `zoom-shortcuts`): a button reading "87%" (judge pass 2 m7: no space) with aria-haspopup="menu"; the
 * open menu lists Fit all (Shift+1 / 0), Fit selection (Shift+2), Fit the
 * focused line (1), a divider, then 50% · 100% (Shift+0) · 150% · 200%,
 * the current preset ticked (nearest within 2 points), the fits greyed
 * without a selection / a focused line, presets outside min..max greyed.
 * Each row calls its prop. The open menu is the one menu look (ui/Menu,
 * SPEC §4.7), whose keys ui/Menu owns (uiFloat.test). Rendered on the
 * server (no DOM here): the open list as a Menu of `zoomMenuEntries`, the
 * behaviour through the exported pure helpers. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { css as cssOf } from "./sourceText";
import { ZOOM_PRESETS, ZoomMenu, presetAt, zoomLabel, zoomMenuEntries, zoomMenuItems, type ZoomMenuProps } from "../components/flights/ZoomMenu";
import { Menu } from "../components/ui/Menu";

const props = (o: Partial<ZoomMenuProps> = {}): ZoomMenuProps => ({
  zoom: 0.87,
  min: 0.1,
  max: 3,
  onZoomTo: vi.fn(),
  onFitAll: vi.fn(),
  onFitSelection: vi.fn(),
  onFitFocused: vi.fn(),
  canFitSelection: true,
  canFitFocused: true,
  ...o,
});

const list = (o: Partial<ZoomMenuProps> = {}) =>
  renderToStaticMarkup(createElement(Menu, { label: "Zoom", anchor: { point: { x: 0, y: 0 } }, onClose() {}, className: "sky-zoom-menu", entries: zoomMenuEntries(props(o)) }));
/** Each row's tag, by its label (the first part of its accessible name). */
const LABEL_ID: Record<string, string> = { "Fit all": "fit-all", "Fit selection": "fit-selection", "Fit the focused route": "fit-focused", "50%": "zoom-50", "100%": "zoom-100", "150%": "zoom-150", "200%": "zoom-200" };
const rows = (html: string) =>
  [...html.matchAll(/<div role="menuitem(?:checkbox)?"[^>]*aria-label="([^",]+)[^"]*"[^>]*>/g)].map((m) => ({ id: LABEL_ID[m[1]], tag: m[0] }));
const at = (html: string, label: string) => html.indexOf('aria-label="' + label);

describe("the readout button", () => {
  it("reads the zoom as '87%' and says it opens a menu, closed", () => {
    const html = renderToStaticMarkup(createElement(ZoomMenu, props()));
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain(">87%<");
    expect(html).toContain('class="sky-zoom-btn sky-zoom-read sky-zoom-menu-btn"');
    expect(html).not.toContain('role="menu"');
    expect(html).not.toContain("<select");
  });

  it("rounds the label", () => {
    expect(zoomLabel(1)).toBe("100%");
    expect(zoomLabel(0.4449)).toBe("44%");
    expect(zoomLabel(2.996)).toBe("300%");
  });
});

describe("the open menu", () => {
  it("lists the fits, a divider, then the four presets, in order, as menuitems", () => {
    const html = list();
    expect(html).toContain('role="menu" aria-label="Zoom"');
    expect(html).toContain("mf-float mf-menu sky-zoom-menu");
    expect(rows(html).map((r) => r.id)).toEqual(["fit-all", "fit-selection", "fit-focused", "zoom-50", "zoom-100", "zoom-150", "zoom-200"]);
    // The fits are actions, the presets a choice of one (checkboxes).
    expect(html.match(/role="menuitem"/g)).toHaveLength(3);
    expect(html.match(/role="menuitemcheckbox"/g)).toHaveLength(4);
    expect(html.match(/role="separator"/g)).toHaveLength(1);
    // The divider sits between the fits and the presets.
    expect(html.indexOf('role="separator"')).toBeGreaterThan(at(html, "Fit the focused route"));
    expect(html.indexOf('role="separator"')).toBeLessThan(at(html, "50%"));
    expect(ZOOM_PRESETS).toEqual([0.5, 1, 1.5, 2]);
    for (const label of ["Fit all", "Fit selection", "Fit the focused route", "50%", "100%", "150%", "200%"]) expect(html).toContain(">" + label + "<");
  });

  it("shows each row's key in the key column; the screen reader hears it", () => {
    const keys = Object.fromEntries(zoomMenuItems(props()).map((i) => [i.id, i.keys]));
    expect(keys).toEqual({
      "fit-all": [["Shift", "1"], ["0"]],
      "fit-selection": [["Shift", "2"]],
      "fit-focused": [["1"]],
      "zoom-50": [],
      "zoom-100": [["Shift", "0"]],
      "zoom-150": [],
      "zoom-200": [],
    });
    const sc = Object.fromEntries(zoomMenuEntries(props()).flatMap((e) => (e.kind === "group" ? [] : [[e.label, e.shortcut]])));
    expect(sc).toEqual({ "Fit all": "Shift+1", "Fit selection": "Shift+2", "Fit the focused route": "1", "50%": undefined, "100%": "Shift+0", "150%": undefined, "200%": undefined });
    const html = list();
    const fitAll = html.slice(at(html, "Fit all"), at(html, "Fit selection"));
    expect(fitAll).toContain('aria-keyshortcuts="Shift+1"');
    expect(fitAll).toContain('class="mf-mrow-key"');
    const hundred = html.slice(at(html, "100%"), at(html, "150%"));
    expect(hundred).toContain('aria-keyshortcuts="Shift+0"');
  });

  it("dims Fit selection without a selection and Fit the focused line without one, saying why", () => {
    const by = (o: Partial<ZoomMenuProps>) => Object.fromEntries(rows(list(o)).map((r) => [r.id, / aria-disabled="true"/.test(r.tag)]));
    expect(by({})).toMatchObject({ "fit-all": false, "fit-selection": false, "fit-focused": false });
    expect(by({ canFitSelection: false })).toMatchObject({ "fit-all": false, "fit-selection": true, "fit-focused": false });
    expect(by({ canFitFocused: false })).toMatchObject({ "fit-selection": false, "fit-focused": true });
    expect(list({ canFitSelection: false })).toContain('aria-label="Fit selection, nothing selected, Shift+2"');
    expect(list({ canFitFocused: false })).toContain('<span class="mf-mrow-detail">no route focused</span>');
  });

  it("greys a preset outside the zoom's range", () => {
    const d = Object.fromEntries(zoomMenuItems(props({ min: 0.6, max: 1.5 })).map((i) => [i.id, i.disabled]));
    expect(d).toMatchObject({ "zoom-50": true, "zoom-100": false, "zoom-150": false, "zoom-200": true });
  });

  it("ticks the preset the zoom sits on (nearest within 2 points), none between", () => {
    expect(presetAt(1)).toBe(1);
    expect(presetAt(0.985)).toBe(1);
    expect(presetAt(1.02)).toBe(1);
    expect(presetAt(1.03)).toBeNull();
    expect(presetAt(0.87)).toBeNull();
    expect(presetAt(1.49)).toBe(1.5);
    expect(presetAt(2.01)).toBe(2);
    const ticked = (z: number) => zoomMenuItems(props({ zoom: z })).filter((i) => i.checked).map((i) => i.id);
    expect(ticked(0.87)).toEqual([]);
    expect(ticked(0.5)).toEqual(["zoom-50"]);
    expect(ticked(1.51)).toEqual(["zoom-150"]);
    const html = list({ zoom: 1 });
    const hundred = html.slice(at(html, "100%"), at(html, "150%"));
    expect(html).toMatch(/class="mf-mrow is-checked"[^>]*aria-label="100%[^"]*"[^>]*aria-checked="true"/);
    expect(html.match(/aria-checked="true"/g)).toHaveLength(1);
    expect(hundred).toContain('data-icon="check"');
    expect(html.match(/data-icon="check"/g)).toHaveLength(1);
  });

  it("each row calls its own prop", () => {
    const p = props();
    const run = (id: string) => zoomMenuItems(p).find((i) => i.id === id)!.run();
    run("fit-all");
    expect(p.onFitAll).toHaveBeenCalledTimes(1);
    run("fit-selection");
    expect(p.onFitSelection).toHaveBeenCalledTimes(1);
    run("fit-focused");
    expect(p.onFitFocused).toHaveBeenCalledTimes(1);
    run("zoom-50");
    run("zoom-100");
    run("zoom-150");
    run("zoom-200");
    expect((p.onZoomTo as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[0])).toEqual([0.5, 1, 1.5, 2]);
  });
});

describe("the stylesheet", () => {
  it("keeps only the readout's own look; the menu is ui/Menu's", () => {
    const c = cssOf("components/flights/ZoomMenu.css");
    expect(c).toMatch(/\.sky-zoom-btn\.sky-zoom-menu-btn\s*\{/);
    // No second menu box: no fixed pop-up, no own rows, caps or divider.
    for (const gone of [".sky-zoom-menu-pop", ".sky-zoom-menu-item", ".sky-zoom-menu-keys", ".sky-zoom-menu-sep"]) expect(c).not.toContain(gone);
    expect(list()).not.toContain("fl-stopmenu-item");
  });
});
