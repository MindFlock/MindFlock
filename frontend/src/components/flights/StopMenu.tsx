/** A box's right-click menu on the Canvas (lib/stopEditing `menuItemsFor`
 * says what is in it): the one menu look (ui/Menu, SPEC §4.7), the same
 * surface and rows as a session's ⋯. It opens at the spot the host gives in
 * its own pixels (the line's stage, or a fixed layer at 0,0): an empty
 * point is put there and the menu hangs from it, portalled to <body> and
 * kept on screen. ↑ / ↓ move, Enter picks, Esc or a press anywhere else
 * closes it. Never a native menu: the desktop app has none worth showing
 * here.
 *
 * The rows: a `note` item is the label of the group of rows after it (a
 * muted head), or, with no row after it, the menu's head line,
 * a pressed toggle draws the check, an `external` one the external glyph, a
 * key in its title's brackets ("(Delete)", "(←)") is shown in the key
 * column, and a dimmed row says why ("already first"). Danger rows go last
 * behind a hairline, as every menu's do. */

import { useRef, type SyntheticEvent } from "react";
import type { StopMenuItem, StopMenuKey } from "../../lib/stopEditing";
import { Menu, type CloseReason, type MenuEntry, type MenuHead } from "../ui/Menu";
import "./StopMenu.css";

/** The menu's keys: lib/stopEditing's, plus the canvas's own `rewind` (round
 * 15: a flown checkpoint's "Rewind to here", confirmed inline on the stage). */
export type SkyMenuKey = StopMenuKey | "rewind";

/** One line of the menu: lib/stopEditing's item, or the canvas's own. */
export type SkyMenuItem = Omit<StopMenuItem, "key"> & { key: SkyMenuKey };

export interface StopMenuProps {
  /** Where it opens, in the host's own (unzoomed) pixels. */
  x: number;
  y: number;
  /** Its accessible name ("“Push” — what you can do"). */
  label: string;
  items: readonly SkyMenuItem[];
  onPick(key: SkyMenuKey): void;
  /** Esc (`returnFocus`: put the focus back on the box) or a press outside. */
  onClose(returnFocus: boolean): void;
}

/** A key named at the end of a title, "(Delete)", "(←)", "(Ctrl+D)": shown
 * in the row's key column. Only key-shaped words count, never a phrase. */
const KEY_IN_TITLE = /\(((?:(?:Ctrl|Shift|Alt|Cmd)\+)*(?:[A-Z0-9]|←|→|↑|↓|Delete|Enter|Space|Esc|F\d{1,2}))\)\s*$/;
export function titleKey(title: string | undefined): string | undefined {
  const m = KEY_IN_TITLE.exec(title || "");
  return m ? m[1] : undefined;
}

/** Why a row is dimmed: its own words where the menu knows them. */
const DIMMED_WHY: Partial<Record<SkyMenuKey, string>> = { earlier: "already first", later: "already last" };

/** The menu's head: the notes no row follows ("This stop has run", a lane
 * rung's "Route — this stop moves as the session ships"), so a menu of only
 * a sentence still says it. undefined when every note heads rows. */
export function stopMenuHead(items: readonly SkyMenuItem[]): MenuHead | undefined {
  const lone = items.filter((it, i) => it.note && !items.slice(i + 1).some((x) => !x.note));
  return lone.length ? { title: lone.map((it) => it.label).join(" · ") } : undefined;
}

/** The items as ui/Menu entries (pure: the tests read it). A note that rows
 * follow is their group's label; a note no row follows is the head's. */
export function stopMenuEntries(items: readonly SkyMenuItem[], onPick: (key: SkyMenuKey) => void): MenuEntry[] {
  const out: MenuEntry[] = [];
  items.forEach((it, i) => {
    if (it.note) {
      if (items.slice(i + 1).some((x) => !x.note)) out.push({ kind: "group", label: it.label });
      return;
    }
    out.push({
      id: it.key + ":" + i,
      label: it.label,
      icon: it.external ? "external" : undefined,
      checked: it.pressed ? true : undefined,
      shortcut: titleKey(it.title),
      disabled: it.disabled ? DIMMED_WHY[it.key] || "not here" : undefined,
      danger: it.danger,
      onSelect: () => onPick(it.key),
    });
  });
  return out;
}

export function StopMenu(p: StopMenuProps) {
  const at = useRef<HTMLSpanElement>(null);
  const close = (r: CloseReason) => {
    // A pick is the host's to close (some picks open a submenu in place).
    if (r !== "select") p.onClose(r === "escape" || r === "tab");
  };
  // The menu is portalled, but React still bubbles its events through this
  // spot: a press on a row must not reach the tile or the board under it
  // (a drag, a select, the board's own right-click).
  const stop = (e: SyntheticEvent) => e.stopPropagation();
  return (
    <span className="fl-stopmenu-host" data-no-drag onPointerDown={stop} onMouseDown={stop} onClick={stop} onDoubleClick={stop} onContextMenu={(e) => (e.preventDefault(), e.stopPropagation())}>
      <span ref={at} className="fl-stopmenu-at" style={{ left: p.x, top: p.y }} aria-hidden="true" />
      <Menu label={p.label} head={stopMenuHead(p.items)} entries={stopMenuEntries(p.items, p.onPick)} anchor={{ ref: at }} side="bottom" align="start" gap={0} onClose={close} className="fl-stopmenu" />
    </span>
  );
}
