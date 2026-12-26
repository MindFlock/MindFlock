/** Settings › Keyboard (SPEC §9.3, T-070): the shortcut editor. It used to
 * be the "?" sheet's "Change keys" mode; the sheet is read-only now and its
 * "Edit in Settings" opens this screen.
 *
 *   Your shortcuts   how many you changed, and Reset all (with Undo). The
 *                    row's id is the registry's `prefs.keymap`, so search and
 *                    Changed from default land on it.
 *   one card a group the "?" sheet's groups (Navigation · View · Focused
 *                    session · Dialogs), the same rows (buildSheet), six open
 *                    and the rest in More options (SPEC §9.1). A row's keys
 *                    are a button: click it, press the new keys. + adds
 *                    another key, ↺ puts its default back. Rows with no id
 *                    (zoom, Esc) are fixed and say so.
 *
 * Keys are written the platform's way (ui/Kbd → lib/platform shownKey: ⌘ ⌥ ⇧
 * on a Mac). Storage is the keymap's own and unchanged (`mf_keymap`, mirrored
 * to prefs.keymap), so a 0.24 rebind loads here with the same effect.
 *
 * The recorder listens on window in the capture phase: it runs before the
 * keymap's document listener and the Settings page's Escape (which leaves a
 * claimed key alone), and the dispatcher stands down while it records
 * (setRebindCapturing), so recording a combo never runs its action. Esc
 * cancels the recording. */

import { useEffect, useState } from "react";
import { toast } from "../../../lib/toast";
import { inShell } from "../../../lib/shell";
import {
  CHORDS,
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
  resetChordOverride,
  resetKeyOverride,
  restoreKeyOverrides,
  sameCombo,
  setChordKey,
  setKeyCombos,
  setRebindCapturing,
  subscribeKeymap,
  type Combo,
  type KeyOverrides,
} from "../../../lib/keymap";
import { browserOrder, buildSheet, type RowMeta, type SheetRow } from "../../palette/ShortcutsSheet";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Kbd } from "../../ui/Kbd";
import { Row } from "../../ui/Row";
import { Tooltip } from "../../ui/Tooltip";
import type { ScreenProps } from "../SettingsDialog";
import "./Keyboard.css";

/** Rows a card shows before its More options (SPEC §9.1). */
const OPEN_ROWS = 6;

/** What is being recorded: a new key for a row, or one more. */
export interface Capture {
  meta: RowMeta;
  mode: "set" | "add";
}

/** A row's words: the label before " — ", the help after it. */
export function rowWords(desc: string): { label: string; help?: string } {
  const i = desc.indexOf(" — ");
  return i < 0 ? { label: desc } : { label: desc.slice(0, i), help: desc.slice(i + 3) };
}

/** A row's deep-link id (search, `#<id>`), or undefined for a fixed row. */
export function keyRowId(meta: RowMeta | null): string | undefined {
  if (!meta) return undefined;
  return (meta.kind === "chord" ? "keyboard-chord-" : "keyboard-") + meta.id;
}

/** How many actions and chords you changed. */
export function changedCount(ov: KeyOverrides): number {
  return Object.keys(ov.keys).length + Object.keys(ov.chords).length;
}

/** What one pressed key does to a recording: an error to say (the recording
 * goes on), or done. Pure apart from the keymap writes it makes. */
export function recordKey(
  cap: Capture,
  e: { key: string; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean },
): { done: boolean; problem?: string } {
  const k = e.key || "";
  const norm = k.length === 1 ? k.toLowerCase() : k;
  const { meta, mode } = cap;
  if (meta.kind === "chord") {
    if (e.ctrlKey || e.metaKey || e.altKey || norm.length !== 1) {
      return { done: false, problem: "Chords take one plain second key — press a single letter or digit" };
    }
    const clash = Object.keys(CHORDS).find((c) => c !== meta.id && chordKeyFor(c) === norm && !chordShadowedBy(c));
    if (clash) return { done: false, problem: "Ctrl+K " + norm.toUpperCase() + " is already “" + CHORDS[clash].desc + "”" };
    if (norm === meta.id) resetChordOverride(meta.id);
    else setChordKey(meta.id, norm);
    return { done: true };
  }
  const combo: Combo = { key: norm, mod: e.ctrlKey || e.metaKey, shift: e.shiftKey, alt: e.altKey };
  const problem = comboProblem(combo, meta.id);
  if (problem) return { done: false, problem };
  if (mode === "add") {
    const cur = getKeyOverride(meta.id) || defaultCombosFor(meta.id);
    if (cur.some((c) => sameCombo(c, combo))) return { done: false, problem: comboLabel(combo) + " is already bound to this action" };
    setKeyCombos(meta.id, cur.concat([combo]));
  } else {
    setKeyCombos(meta.id, [combo]);
  }
  return { done: true };
}

export function Keyboard(_p: ScreenProps) {
  const [capturing, setCapturing] = useState<Capture | null>(null);
  const [, setVersion] = useState(keymapVersion());
  useEffect(() => subscribeKeymap(() => setVersion(keymapVersion())), []);

  // The recorder (see the head of this file).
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
      const r = recordKey(capturing, e);
      if (r.problem) toast(r.problem);
      if (!r.done) return; // stay in capture
      setCapturing(null);
      toast("Shortcut saved — ↺ puts its default back");
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      setRebindCapturing(false);
    };
  }, [capturing]);

  const sheet = buildSheet();
  const inBrowser = !inShell();
  const changed = changedCount(keyOverridesSnapshot());

  const resetAll = () => {
    setCapturing(null);
    // Kept so Undo can put every custom key back.
    const saved = keyOverridesSnapshot();
    resetAllOverrides();
    toast("Restored the default shortcuts", {
      action: { label: "Undo", onClick: () => restoreKeyOverrides(saved) },
    });
  };

  const row = ([keysLabel, desc, meta]: SheetRow, ri: number) => {
    const b = browserOrder(keysLabel, desc, inBrowser);
    const { label, help } = rowWords(desc);
    const isCapturing = !!capturing && !!meta && capturing.meta.kind === meta.kind && capturing.meta.id === meta.id;
    const chips: string[] = [];
    if (meta?.custom) chips.push("changed");
    if (b.desktopOnly) chips.push("Desktop app");
    // An action with no key yet (its default is none: Canvas) says so.
    const keys = !keysLabel ? (
      <span className="kb-combos kb-nokey">No key</span>
    ) : (
      <span className="kb-combos">
        {b.combos.map(({ combo, desktop }, ci) => (
          <span key={ci} className="kb-combo">
            {ci > 0 && <span className="kbd-sep">/</span>}
            <Kbd className={desktop ? "kbd-desktop" : undefined}>{combo}</Kbd>
          </span>
        ))}
      </span>
    );
    return (
      <Row
        key={ri}
        id={keyRowId(meta)}
        label={label}
        help={help}
        chips={chips.length ? chips : undefined}
        className={"kb-row" + (isCapturing ? " is-capturing" : "") + (meta ? "" : " is-fixed")}
      >
        {meta ? (
          <>
            <button
              type="button"
              className={"kb-keys" + (isCapturing ? " capturing" : "")}
              aria-label={"Change the keys for " + label}
              title={meta.kind === "chord" ? "Click, then press a new second key for this Ctrl+K chord" : "Click, then press the new keys"}
              onClick={() => setCapturing(isCapturing ? null : { meta, mode: "set" })}
            >
              {isCapturing ? (
                <span className="kb-press" role="status">
                  {meta.kind === "chord" ? "Press the new second key…" : capturing!.mode === "add" ? "Press the combo to add…" : "Press the new keys…"}
                </span>
              ) : (
                keys
              )}
            </button>
            {meta.kind === "key" ? (
              <Tooltip label="Add another key">
                <Button
                  size="sm"
                  variant="quiet"
                  icon="plus"
                  className="shortcut-add"
                  aria-label={"Add another key for " + label}
                  onClick={() => setCapturing({ meta, mode: "add" })}
                />
              </Tooltip>
            ) : null}
            {meta.custom ? (
              <Tooltip label="Put its default back">
                <Button
                  size="sm"
                  variant="quiet"
                  icon="undo"
                  className="shortcut-reset"
                  aria-label={"Put the default back for " + label}
                  onClick={() => {
                    setCapturing(null);
                    if (meta.kind === "chord") resetChordOverride(meta.id);
                    else resetKeyOverride(meta.id);
                    toast("Restored the default for " + (meta.kind === "chord" ? CHORDS[meta.id].desc : label));
                  }}
                />
              </Tooltip>
            ) : null}
          </>
        ) : (
          <span className="kb-keys is-fixed" title="This key can't be changed">
            {keys}
          </span>
        )}
      </Row>
    );
  };

  return (
    <>
      <Card title="Your shortcuts" sub={inBrowser ? "In a browser tab, keys marked Desktop app belong to the browser" : undefined}>
        <Row
          id="prefs.keymap"
          label="Shortcuts you changed"
          help={changed ? changed + " changed from the built-in ones" : "None yet: every key is the built-in one"}
        >
          <Button size="sm" variant="secondary" className="shortcuts-restore" disabled={!hasOverrides()} onClick={resetAll}>
            Reset all
          </Button>
        </Row>
      </Card>
      {sheet.map(([group, rows]) => {
        const open = rows.slice(0, OPEN_ROWS);
        const rest = rows.slice(OPEN_ROWS);
        return (
          <Card
            key={group}
            title={group}
            more={
              rest.length
                ? {
                    summary:
                      rest
                        .slice(0, 3)
                        .map((r) => rowWords(r[1]).label)
                        .join(", ") + (rest.length > 3 ? ", …" : ""),
                    count: rest.length,
                    children: rest.map((r, i) => row(r, OPEN_ROWS + i)),
                  }
                : undefined
            }
          >
            {open.map(row)}
          </Card>
        );
      })}
    </>
  );
}
