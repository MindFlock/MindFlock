/** The keyboard-shortcut sheet: read-only (SPEC §5.7, §9.3; T-070, T-143).
 * Ctrl+/ (⌘/) opens it from anywhere, "?" only when no terminal has the
 * keyboard, and Help › Keyboard shortcuts. Three columns: Anywhere · A card
 * in Needs you · A session (`sheetColumns`). Rows come from the live keymap
 * (lib/keymap KEYMAP help entries + CHORDS, your rebinds included) and the
 * card keys from lib/cardFace's DECK_KEYS_HELP, so the sheet can never drift
 * from the real bindings. Changing a key is Settings › Keyboard's
 * (settings/screens/Keyboard.tsx): "Change shortcuts…" opens it, and it
 * edits these same rows (buildSheet). */

import { useEffect, useMemo, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { inShell } from "../../lib/shell";
import { openSettings } from "../../lib/openSettings";
import {
  CHORDS,
  KEYMAP,
  chordKeyFor,
  chordShadowedBy,
  comboLabel,
  getKeyOverride,
  keymapVersion,
  shortcutLabels,
  subscribeKeymap,
} from "../../lib/keymap";
import { shownKey } from "../../lib/platform";
import { DECK_KEYS_HELP } from "../../lib/cardFace";
import { Icon } from "../../icons";
import { ModalFocus, trapTab } from "../ui/Dialog";

export const SHORTCUT_EXTRAS: Array<[string, string, string]> = [
  ["View", "F11 / ⌃⌘F", "Toggle fullscreen (desktop app)"],
  ["View", "Ctrl++ / Ctrl+=", "Zoom in (desktop app)"],
  ["View", "Ctrl+-", "Zoom out (desktop app)"],
  ["View", "Ctrl+0", "Reset zoom (desktop app)"],
  ["View", "Ctrl+Shift+R", "Reload this window (desktop app)"],
  ["View", "Ctrl+Shift+O", "Open the app's log folder (desktop app)"],
  // The sidebar row's own clicks (SPEC §5.2; §12.2 S31): not keys, but
  // nowhere else says them.
  ["Navigation", "Double-click a row", "Open the session in your editor"],
  ["Navigation", "Double-click its name", "Rename the session"],
  ["Navigation", "Ctrl+click / Shift+click", "Select several rows; the selection bar acts on them"],
  ["Dialogs", "Ctrl+Enter", "Submit the commit dialog / launch a new session"],
  ["Dialogs", "Esc", "Close palette / dialogs / this sheet; cancel a Ctrl+K chord"],
];

/** Keys a browser tab never hands to the page — Chrome keeps them for its own
 * tabs and windows (new window, close tab, next tab, tab N…). In the desktop
 * app they are ours; in a tab, pressing one does the BROWSER's thing. */
export function browserReserved(combo: string): boolean {
  const c = combo.trim().replace(/^⌘/, "Ctrl+").replace(/\s+/g, " ");
  return /^Ctrl\+(N|W|T|Shift\+N|Shift\+W|Shift\+T|Tab|Shift\+Tab|PgDn|PgUp|1 … 9|[1-9])$/i.test(c);
}

/** An action's combos that work HERE (rebinds included): in a browser tab
 * the ones the browser keeps for itself are left out — Ctrl+N opens a browser
 * window there, so the tab says Alt+N. The top bar's tooltips and the empty
 * grid's hint both read this. `inBrowser` defaults to "not the desktop app". */
export function usableShortcuts(id: string, inBrowser: boolean = !inShell()): string[] {
  return shortcutLabels(id, (l) => !inBrowser || !browserReserved(l));
}

/** A sheet row's combos, browser-usable ones first in a tab, and whether the
 * row has nothing that works there (a desktop-app-only row). */
export function browserOrder(
  keysLabel: string,
  desc: string,
  inBrowser: boolean
): { combos: Array<{ combo: string; desktop: boolean }>; desktopOnly: boolean } {
  const all = keysLabel.split(" / ").map((combo) => ({ combo, desktop: inBrowser && browserReserved(combo) }));
  const combos = inBrowser ? all.filter((x) => !x.desktop).concat(all.filter((x) => x.desktop)) : all;
  const desktopOnly =
    inBrowser && (combos.every((x) => x.desktop) || /\(desktop app\)|desktop shell/.test(desc));
  return { combos, desktopOnly };
}

/** A row the person may change: a keymap action, or a Ctrl+K chord. */
export interface RowMeta {
  kind: "key" | "chord";
  id: string;
  custom: boolean;
}

/** One row: its keys in words, what it does, and what changes it (null:
 * fixed). */
export type SheetRow = [string, string, RowMeta | null];

/** The rows by group, from the live keymap (rebinds included): what this
 * sheet lists and what Settings › Keyboard edits. */
export const SHEET_GROUPS = ["Navigation", "View", "Focused session", "Dialogs"] as const;

export function buildSheet(): Array<[string, SheetRow[]]> {
  const order: readonly string[] = SHEET_GROUPS;
  const rows: Record<string, SheetRow[]> = {};
  for (const g of order) rows[g] = [];
  for (const b of KEYMAP) {
    if (!b.help) continue;
    let label = b.help[1];
    let meta: RowMeta | null = null;
    if (b.id) {
      const ov = getKeyOverride(b.id);
      if (ov) {
        label = ov.map(comboLabel).join(" / ");
        // A customized pair keeps its Shift-inverse partners visible.
        if (KEYMAP.some((x) => x.pairOf === b.id))
          label +=
            " / " +
            ov
              .map((o) => comboLabel({ key: o.key, mod: o.mod, shift: true, alt: o.alt }))
              .join(" / ");
      }
      meta = { kind: "key", id: b.id, custom: !!ov };
    }
    rows[b.help[0]].push([label, b.help[2], meta]);
  }
  for (const k of Object.keys(CHORDS)) {
    const suf = chordKeyFor(k);
    // A newer chord whose default letter an older rebinding already took:
    // say so, and the row's click gives it a free key.
    const by = chordShadowedBy(k);
    rows[CHORDS[k].group || "Focused session"].push([
      by ? "Ctrl+K " + suf.toUpperCase() + " (taken)" : "Ctrl+K " + suf.toUpperCase(),
      by
        ? CHORDS[k].desc + " — your Ctrl+K " + suf.toUpperCase() + " runs “" + CHORDS[by].desc + "”; click to pick a key"
        : CHORDS[k].desc,
      { kind: "chord", id: k, custom: suf !== k || !!by },
    ]);
  }
  for (const x of SHORTCUT_EXTRAS) rows[x[0]].push([x[1], x[2], null]);
  return order.map((g) => [g, rows[g]]);
}

/** The sheet's three columns (SPEC §5.7). */
export const SHEET_COLUMNS = ["Anywhere", "A card in Needs you", "A session"] as const;

/** The keys a Needs you card answers to, as rows, from the one sentence the
 * card view's own help says (lib/cardFace DECK_KEYS_HELP), and its note
 * (a Yes that sends work out of this computer is never plain Y). */
export function cardRows(help: string = DECK_KEYS_HELP): { rows: SheetRow[]; note: string } {
  const text = help.replace(/^Keys:\s*/, "");
  const cut = text.indexOf(". ");
  const list = cut < 0 ? text.replace(/\.$/, "") : text.slice(0, cut);
  const note = cut < 0 ? "" : text.slice(cut + 2).trim();
  const rows: SheetRow[] = list.split(" · ").map((part) => {
    const p = part.trim();
    const sp = p.indexOf(" ");
    const key = sp < 0 ? p : p.slice(0, sp);
    const desc = sp < 0 ? "" : p.slice(sp + 1);
    return [key, desc.charAt(0).toUpperCase() + desc.slice(1), null];
  });
  return { rows, note };
}

/** The live sheet as the three columns: Navigation, View and Dialogs are
 * Anywhere; the card keys; Focused session is A session. */
export function sheetColumns(sheet: Array<[string, SheetRow[]]>, help: string = DECK_KEYS_HELP): Array<{ title: string; rows: SheetRow[]; note?: string }> {
  // An action with no key yet (Canvas) has nothing to press: Settings ›
  // Keyboard lists it, the read-only sheet does not.
  const by = Object.fromEntries(sheet.map(([g, rows]) => [g, rows.filter((r) => r[0] !== "")]));
  const card = cardRows(help);
  return [
    { title: SHEET_COLUMNS[0], rows: [...(by["Navigation"] || []), ...(by["View"] || []), ...(by["Dialogs"] || [])] },
    { title: SHEET_COLUMNS[1], rows: card.rows, note: card.note },
    { title: SHEET_COLUMNS[2], rows: by["Focused session"] || [] },
  ];
}

export function ShortcutsSheet() {
  const open = useUi((s) => s.openDialog === "shortcuts");
  const closeDialog = useUi((s) => s.closeDialog);
  const [, setVersion] = useState(keymapVersion());
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => subscribeKeymap(() => setVersion(keymapVersion())), []);
  // The sheet takes focus when it opens, like every other dialog, so Tab
  // walks its buttons rather than the page behind it.
  useEffect(() => {
    if (open) cardRef.current?.focus();
  }, [open]);

  // Esc closes the sheet (its own Dialogs row says so). Window capture, so a
  // focused terminal can't swallow it.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      closeDialog();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, closeDialog]);

  const sheet = useMemo(() => (open ? sheetColumns(buildSheet()) : []), [open, keymapVersion()]);
  // In a browser tab the browser keeps some keys: lead with what works here,
  // and mark the rest as the desktop app's.
  const inBrowser = !inShell();

  if (!open) return null;

  return (
    <div
      className="shortcuts-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) closeDialog();
      }}
    >
      <div
        className="shortcuts-card"
        ref={cardRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label="Keyboard shortcuts"
        // Tab stays inside, and closing hands focus back to what had it
        // (ui/Dialog's rules, SPEC §15.1).
        onKeyDown={(e) => {
          if (e.key === "Tab" && cardRef.current) trapTab(e, cardRef.current);
        }}
      >
        <ModalFocus panel={cardRef} />
        <div className="shortcuts-head">
          <span>Keyboard shortcuts</span>
          <button
            className="shortcuts-edit btn btn-secondary btn-sm"
            type="button"
            title="Change a shortcut in Settings › Keyboard"
            onClick={() => {
              closeDialog();
              openSettings("keyboard");
            }}
          >
            Change shortcuts…
          </button>
          <button
            className="btn btn-ghost btn-sm shortcuts-tour"
            type="button"
            title="Show the welcome again"
            onClick={() => {
              closeDialog();
              useUi.getState().openTour();
            }}
          >
            Welcome
          </button>
          <button className="ui-dlg-x shortcuts-close" type="button" aria-label="Close" title="Close · Esc" onClick={closeDialog}>
            <Icon name="x" size={16} />
          </button>
        </div>
        {inBrowser && (
          <p className="shortcuts-hint">
            In a browser tab, keys marked <span className="kbd-desktop-tag">desktop app</span> belong to the browser.
          </p>
        )}
        <div className="shortcuts-body">
          {sheet.map(({ title: group, rows, note }) => (
            <div className="shortcuts-group" key={group}>
              <h4>{group}</h4>
              {rows
                .map((r, ri) => ({ r, ri, b: browserOrder(r[0], r[1], inBrowser) }))
                // Rows that work in this tab first; the desktop app's after.
                .sort((x, y) => Number(x.b.desktopOnly) - Number(y.b.desktopOnly) || x.ri - y.ri)
                .map(({ r: [keysLabel, desc, rowMeta], ri, b }) => (
                  <div
                    key={ri}
                    data-keys={keysLabel}
                    className={
                      "shortcut-row" + (rowMeta?.custom ? " customized" : "") + (b.desktopOnly ? " desktop-only" : "")
                    }
                  >
                    <span className="shortcut-keys">
                      {b.combos.map(({ combo, desktop }, ci) => (
                        <span key={ci}>
                          {ci > 0 && <span className="kbd-sep">/</span>}
                          <kbd
                            className={desktop ? "kbd-desktop" : undefined}
                            title={desktop ? "Desktop app only — in a browser tab your browser keeps this key" : undefined}
                          >
                            {shownKey(combo)}
                          </kbd>
                        </span>
                      ))}
                    </span>
                    <span className="shortcut-desc">
                      {desc}
                      {b.desktopOnly && <span className="kbd-desktop-tag">desktop app</span>}
                    </span>
                  </div>
                ))}
              {note && <p className="shortcuts-note">{note}</p>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
