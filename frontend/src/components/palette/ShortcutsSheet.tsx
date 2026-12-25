/** The "?" keyboard-shortcut cheat-sheet with click-to-rebind (port of app.js
 * section 22's sheet + rebinding editor). Rows come from the live keymap
 * (lib/keymap KEYMAP help entries + CHORDS) so the sheet can never drift
 * from the real bindings. */

import { useEffect, useMemo, useRef, useState } from "react";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { inShell } from "../../lib/shell";
import {
  CHORDS,
  KEYMAP,
  chordKeyFor,
  chordShadowedBy,
  comboLabel,
  comboProblem,
  defaultCombosFor,
  getKeyOverride,
  hasOverrides,
  keyOverridesSnapshot,
  keymapVersion,
  resetAllOverrides,
  restoreKeyOverrides,
  resetChordOverride,
  resetKeyOverride,
  sameCombo,
  setChordKey,
  setKeyCombos,
  setRebindCapturing,
  shortcutLabels,
  subscribeKeymap,
  type Combo,
} from "../../lib/keymap";
import { Icon } from "../../icons";

const SHORTCUT_EXTRAS: Array<[string, string, string]> = [
  ["View", "F11 / ⌃⌘F", "Toggle fullscreen (desktop app)"],
  ["View", "Ctrl++ / Ctrl+=", "Zoom in (desktop app)"],
  ["View", "Ctrl+-", "Zoom out (desktop app)"],
  ["View", "Ctrl+0", "Reset zoom (desktop app)"],
  ["View", "Ctrl+Shift+R", "Reload the desktop shell"],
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

interface RowMeta {
  kind: "key" | "chord";
  id: string;
  custom: boolean;
}

type SheetRow = [string, string, RowMeta | null];

function buildSheet(): Array<[string, SheetRow[]]> {
  const order = ["Navigation", "View", "Focused session", "Dialogs"];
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

interface Capture {
  meta: RowMeta;
  mode: "set" | "add";
}

export function ShortcutsSheet() {
  const open = useUi((s) => s.openDialog === "shortcuts");
  const closeDialog = useUi((s) => s.closeDialog);
  const [capturing, setCapturing] = useState<Capture | null>(null);
  // Changing keys is a mode you ask for: a newcomer opens this sheet to READ
  // it, and a click on a row shouldn't start recording keystrokes.
  const [editing, setEditing] = useState(false);
  const [, setVersion] = useState(keymapVersion());
  const cardRef = useRef<HTMLDivElement>(null);

  useEffect(() => subscribeKeymap(() => setVersion(keymapVersion())), []);
  useEffect(() => {
    if (!open) {
      setCapturing(null);
      setEditing(false);
    }
  }, [open]);
  // The sheet takes focus when it opens, like every other dialog, so Tab
  // walks its buttons and rows rather than the page behind it.
  useEffect(() => {
    if (open) cardRef.current?.focus();
  }, [open]);

  // Esc closes the sheet (its own Dialogs row says so). Window capture, so a
  // focused terminal can't swallow it; while a combo is being recorded the
  // recorder below owns Esc (it cancels the recording) and stops it first.
  useEffect(() => {
    if (!open || capturing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      closeDialog();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, capturing, closeDialog]);

  // The recorder listens on window in the capture phase — it runs BEFORE the
  // keymap's document-level listener, and the dispatcher bails while the
  // capture flag is set, so recording a combo never triggers its action.
  useEffect(() => {
    setRebindCapturing(!!capturing);
    if (!capturing) return;
    const onKey = (e: KeyboardEvent) => {
      const k = e.key || "";
      if (k === "Control" || k === "Meta" || k === "Shift" || k === "Alt") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (k === "Escape") {
        setCapturing(null);
        return;
      }
      const norm = k.length === 1 ? k.toLowerCase() : k;
      const { meta, mode } = capturing;
      if (meta.kind === "chord") {
        if (e.ctrlKey || e.metaKey || e.altKey || norm.length !== 1) {
          toast("Chords take one plain second key — press a single letter or digit");
          return; // stay in capture
        }
        const clash = Object.keys(CHORDS).find(
          (c) => c !== meta.id && chordKeyFor(c) === norm && !chordShadowedBy(c)
        );
        if (clash) {
          toast("Ctrl+K " + norm.toUpperCase() + " is already “" + CHORDS[clash].desc + "”");
          return;
        }
        if (norm === meta.id) resetChordOverride(meta.id);
        else setChordKey(meta.id, norm);
      } else {
        const combo: Combo = { key: norm, mod: e.ctrlKey || e.metaKey, shift: e.shiftKey, alt: e.altKey };
        const problem = comboProblem(combo, meta.id);
        if (problem) {
          toast(problem);
          return; // stay in capture
        }
        if (mode === "add") {
          const cur = getKeyOverride(meta.id) || defaultCombosFor(meta.id);
          if (cur.some((c) => sameCombo(c, combo))) {
            toast(comboLabel(combo) + " is already bound to this action");
            return;
          }
          setKeyCombos(meta.id, cur.concat([combo]));
        } else {
          setKeyCombos(meta.id, [combo]);
        }
      }
      setCapturing(null);
      setVersion(keymapVersion());
      toast("Shortcut saved — ↺ or Restore defaults undoes it");
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [capturing]);

  const sheet = useMemo(() => (open ? buildSheet() : []), [open, capturing, keymapVersion()]);
  // In a browser tab the browser keeps some keys: lead with what works here,
  // and mark the rest as the desktop app's.
  const inBrowser = !inShell();

  if (!open) return null;

  const anyCustom = hasOverrides();

  return (
    <div
      className="shortcuts-overlay"
      onClick={(e) => {
        if (e.target === e.currentTarget) closeDialog();
      }}
    >
      <div className="shortcuts-card" ref={cardRef} tabIndex={-1} role="dialog" aria-label="Keyboard shortcuts">
        <div className="shortcuts-head">
          <span>Keyboard shortcuts</span>
          <button
            className={"shortcuts-edit btn btn-sm " + (editing ? "btn-primary on" : "btn-secondary")}
            type="button"
            aria-pressed={editing}
            title="Click a shortcut, then press the new keys to replace it"
            onClick={() => {
              setCapturing(null);
              setEditing((v) => !v);
            }}
          >
            {editing ? "Done" : "Change keys"}
          </button>
          {anyCustom && editing && (
            <button
              className="btn btn-ghost btn-sm shortcuts-restore"
              type="button"
              title="Forget every custom binding and go back to the defaults"
              onClick={() => {
                setCapturing(null);
                // Kept so Undo can put every custom key back.
                const saved = keyOverridesSnapshot();
                resetAllOverrides();
                setVersion(keymapVersion());
                toast("Restored the default shortcuts", {
                  action: { label: "Undo", onClick: () => restoreKeyOverrides(saved) },
                });
              }}
            >
              Restore defaults
            </button>
          )}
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
          <button className="shortcuts-close" type="button" aria-label="Close" title="Close" onClick={closeDialog}>
            <Icon name="x" size={14} />
          </button>
        </div>
        {(editing || inBrowser) && (
          <p className="shortcuts-hint">
            {editing && (
              <>
                Click a highlighted shortcut and press the new keys to replace it · <b>+</b> adds an
                extra combo · <b>↺</b> restores its default · Esc cancels.{" "}
              </>
            )}
            {inBrowser && (
              <>
                In a browser tab, keys marked <span className="kbd-desktop-tag">desktop app</span> belong to the
                browser.
              </>
            )}
          </p>
        )}
        <div className="shortcuts-body">
          {sheet.map(([group, rows]) => (
            <div className="shortcuts-group" key={group}>
              <h4>{group}</h4>
              {rows
                .map((r, ri) => ({ r, ri, b: browserOrder(r[0], r[1], inBrowser) }))
                // Rows that work in this tab first; the desktop app's after.
                .sort((x, y) => Number(x.b.desktopOnly) - Number(y.b.desktopOnly) || x.ri - y.ri)
                .map(({ r: [keysLabel, desc, rowMeta], ri, b }) => {
                const meta = editing ? rowMeta : null;
                const isCapturing =
                  capturing && meta && capturing.meta.kind === meta.kind && capturing.meta.id === meta.id;
                return (
                  <div
                    key={ri}
                    className={
                      "shortcut-row" +
                      (meta ? " rebindable" : "") +
                      (rowMeta?.custom ? " customized" : "") +
                      (b.desktopOnly ? " desktop-only" : "") +
                      (isCapturing ? " capturing" : "")
                    }
                    title={
                      meta
                        ? meta.kind === "chord"
                          ? "Click, then press a new second key for this Ctrl+K chord"
                          : "Click, then press the new key combo (+ adds another combo)"
                        : undefined
                    }
                    onClick={meta ? () => setCapturing({ meta, mode: "set" }) : undefined}
                    // A rebindable row is a button to the keyboard too: Tab
                    // reaches it, Enter or Space starts the recording.
                    role={meta ? "button" : undefined}
                    tabIndex={meta ? 0 : undefined}
                    onKeyDown={
                      meta
                        ? (e) => {
                            if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
                            e.preventDefault();
                            setCapturing({ meta, mode: "set" });
                          }
                        : undefined
                    }
                  >
                    <span className="shortcut-keys">
                      {isCapturing
                        ? meta!.kind === "chord"
                          ? "Press the new second key…"
                          : capturing!.mode === "add"
                            ? "Press the combo to add…"
                            : "Press the new keys…"
                        : b.combos.map(({ combo, desktop }, ci) => (
                            <span key={ci}>
                              {ci > 0 && <span className="kbd-sep">/</span>}
                              <kbd
                                className={desktop ? "kbd-desktop" : undefined}
                                title={desktop ? "Desktop app only — in a browser tab your browser keeps this key" : undefined}
                              >
                                {combo}
                              </kbd>
                            </span>
                          ))}
                    </span>
                    <span className="shortcut-desc">
                      {desc}
                      {b.desktopOnly && <span className="kbd-desktop-tag">desktop app</span>}
                    </span>
                    <span className="shortcut-controls">
                      {meta?.kind === "key" && (
                        <button
                          type="button"
                          className="shortcut-add"
                          title="Add another key combo for this action"
                          onClick={(e) => {
                            e.stopPropagation();
                            setCapturing({ meta, mode: "add" });
                          }}
                        >
                          +
                        </button>
                      )}
                      {meta?.custom && (
                        <button
                          type="button"
                          className="shortcut-reset"
                          title="Restore this shortcut’s default"
                          onClick={(e) => {
                            e.stopPropagation();
                            setCapturing(null);
                            if (meta.kind === "chord") resetChordOverride(meta.id);
                            else resetKeyOverride(meta.id);
                            setVersion(keymapVersion());
                            toast(
                              "Restored the default for " +
                                (meta.kind === "chord" ? CHORDS[meta.id].desc : desc)
                            );
                          }}
                        >
                          ↺
                        </button>
                      )}
                    </span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
