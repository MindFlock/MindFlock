/** The zoom readout as a menu (docs/flights.md "Round 17": task
 * `zoom-shortcuts`). The readout ("87%") is a button in the toolbar's zoom
 * group; a press opens the one menu look under it (ui/Menu, SPEC §4.7) —
 * never a native select: Fit all (Shift+1, also 0), Fit selection (Shift+2,
 * dimmed with nothing selected), Fit the focused route (1, dimmed with
 * none), a hairline, then 50% · 100% (Shift+0) · 150% · 200%, the current
 * one checked (the nearest preset within 2 points). Each row shows its key
 * in the key column. ↑ / ↓ / Home / End walk the rows, Enter or a click picks
 * one (and closes), Esc puts the focus back on the button, a press anywhere
 * else closes. ui/Menu portals it to <body> and keeps it on screen (the zoom
 * group clips).
 *
 * The pure parts (`zoomMenuItems`, `zoomMenuEntries`, `presetAt`) are
 * exported for the tests (the node test environment has no DOM). */

import type { ReactElement } from "react";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import "./ZoomMenu.css";
import { Icon } from "../../icons";

export interface ZoomMenuProps {
  zoom: number;
  min: number;
  max: number;
  onZoomTo(z: number): void;
  onFitAll(): void;
  onFitSelection(): void;
  onFitFocused(): void;
  canFitSelection: boolean;
  canFitFocused: boolean;
}

/** The menu's preset zooms, in order. */
export const ZOOM_PRESETS = [0.5, 1, 1.5, 2] as const;

/** One row of the menu. `keys` holds each way to press it (["Shift", "1"]
 * or ["0"]), drawn as caps on the right; `gapBefore` draws the divider. */
export interface ZoomMenuItem {
  id: string;
  label: string;
  keys: string[][];
  disabled: boolean;
  checked: boolean;
  gapBefore: boolean;
  run(): void;
}

/** "87%" — the readout (judge pass 2 m7: no space before the sign). */
export const zoomLabel = (z: number) => Math.round(z * 100) + "%";

/** The preset the zoom sits on: the nearest within 2 percentage points, or
 * null between them. */
export function presetAt(zoom: number): number | null {
  let best: number | null = null;
  for (const p of ZOOM_PRESETS) {
    const d = Math.abs(zoom - p) * 100;
    if (d <= 2 + 1e-9 && (best === null || d < Math.abs(zoom - best) * 100)) best = p;
  }
  return best;
}

/** The menu's rows for these props (the order, keys, greying and tick). */
export function zoomMenuItems(p: ZoomMenuProps): ZoomMenuItem[] {
  const on = presetAt(p.zoom);
  const items: ZoomMenuItem[] = [
    { id: "fit-all", label: "Fit all", keys: [["Shift", "1"], ["0"]], disabled: false, checked: false, gapBefore: false, run: () => p.onFitAll() },
    {
      id: "fit-selection",
      label: "Fit selection",
      keys: [["Shift", "2"]],
      disabled: !p.canFitSelection,
      checked: false,
      gapBefore: false,
      run: () => p.onFitSelection(),
    },
    {
      id: "fit-focused",
      label: "Fit the focused route",
      keys: [["1"]],
      disabled: !p.canFitFocused,
      checked: false,
      gapBefore: false,
      run: () => p.onFitFocused(),
    },
  ];
  ZOOM_PRESETS.forEach((z, i) =>
    items.push({
      id: "zoom-" + Math.round(z * 100),
      label: zoomLabel(z),
      keys: z === 1 ? [["Shift", "0"]] : [],
      disabled: z < p.min - 1e-9 || z > p.max + 1e-9,
      checked: on === z,
      gapBefore: i === 0,
      run: () => p.onZoomTo(z),
    })
  );
  return items;
}

/** The rows as ui/Menu entries: the fits, then a hairline and the presets;
 * the key column shows each row's first way to press it ("Shift+1"), the
 * screen reader hears them all. */
export function zoomMenuEntries(p: ZoomMenuProps, onPicked?: () => void): MenuEntry[] {
  const out: MenuEntry[] = [];
  for (const it of zoomMenuItems(p)) {
    if (it.gapBefore) out.push({ kind: "group" });
    out.push({
      id: it.id,
      label: it.label,
      shortcut: it.keys[0]?.join("+"),
      // Only the presets are a choice of one: they read as checkboxes.
      checked: it.id.startsWith("zoom-") ? it.checked : undefined,
      disabled: it.disabled ? (it.id === "fit-selection" ? "nothing selected" : it.id === "fit-focused" ? "no route focused" : "out of range") : undefined,
      onSelect: () => {
        it.run();
        onPicked?.();
      },
    });
  }
  return out;
}

export function ZoomMenu(p: ZoomMenuProps): ReactElement {
  const m = useMenuTrigger();
  const label = zoomLabel(p.zoom);
  return (
    <span className="sky-zoom-menu-wrap">
      <button
        type="button"
        {...m.triggerProps}
        className={"sky-zoom-btn sky-zoom-read sky-zoom-menu-btn" + (m.open ? " is-open" : "")}
        aria-label={"Zoom " + label + ": fit and presets"}
        title="Zoom: fit and presets"
      >
        {label}
        <span className="sky-zoom-menu-caret" aria-hidden="true">
          <Icon name="chev-d" size={12} />
        </span>
      </button>
      {m.open && <Menu {...m.menuProps} label="Zoom" align="end" className="sky-zoom-menu" entries={zoomMenuEntries(p)} />}
    </span>
  );
}
