/** Two sets of named switches kept in settings.json, read live by the places
 * they gate (SPEC §9.7, §12.0; T-162):
 *
 *   ui.experimental  Settings › Experimental: each experiment is off until
 *                    the person turns it on. Per computer. The server seeds
 *                    it once on the first 1.0 start from what this computer
 *                    already used (backend/web/core/experimental.py), so an
 *                    updating user keeps what they had.
 *   ui.row_items     Appearance › Layout's optional row items: the state
 *                    word and the running time on sidebar rows. Off by
 *                    default, synced. (The optional BAR items, Version,
 *                    Memory and CPU, Scheduled and Ideas, are ordinary
 *                    optional bar items that start hidden: state/bars.ts.)
 *
 * Both are `{items: {id: bool}}`, like ui.bars, with a localStorage copy so
 * the first paint after a reload already has them. The Code tree keeps its
 * own per-browser switch (components/settings/experimental/CodeTree.tsx).
 *
 * This module only READS, and imports nothing of the app: lib/popout and
 * the store's neighbours read it, so it must not pull the settings query in
 * behind them (an import cycle). Following the settings document and saving
 * a switch is lib/experimentsSync.ts, which hands this module its wiring.
 *
 * In code:  if (experimentOn("loops")) …   or   const on = useExperiment("loops");
 */

import { useSyncExternalStore } from "react";

/** Every experiment, in the screen's order. The server keeps the same ids
 * (backend/web/core/experimental.py EXPERIMENT_IDS; a test pins them). */
export const EXPERIMENT_IDS = [
  "own-ext",
  "shell-hooks",
  "placement",
  "wait-run",
  "loops",
  "engine",
  "own-window",
  "logs-pane",
  "joint",
  "guest-chat",
  "people-canvas",
  "start-branch",
  "trust",
] as const;

export type ExperimentId = (typeof EXPERIMENT_IDS)[number];

/** Appearance › Layout's optional row items. */
export const ROW_ITEM_IDS = ["state-word", "running-time"] as const;
export type RowItemId = (typeof ROW_ITEM_IDS)[number];

/** A set of switches: `set` is false while the settings document has never
 * held the key (the server has not seeded it yet). `kept` (Experimental
 * only): the ids the 1.0 update kept on because this computer used them. */
export type Flags = { set: boolean; items: Record<string, boolean>; kept: readonly string[] };

const EMPTY: Flags = Object.freeze({ set: false, items: Object.freeze({}) as Record<string, boolean>, kept: Object.freeze([]) as readonly string[] });

/** The same cleaning the server does (settings.py `_opt_flags`). */
export function normalizeFlags(raw: unknown): Flags {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return EMPTY;
  const src = (raw as { items?: unknown }).items;
  const items: Record<string, boolean> = {};
  if (src && typeof src === "object" && !Array.isArray(src)) {
    for (const [k, v] of Object.entries(src as Record<string, unknown>)) {
      const id = k.trim();
      if (id && id.length <= 64 && typeof v === "boolean") items[id] = v;
    }
  }
  const k = (raw as { kept?: unknown }).kept;
  const kept = Array.isArray(k) ? k.filter((x): x is string => typeof x === "string" && !!x.trim()).map((x) => x.trim()) : [];
  return { set: true, items, kept };
}

/** One set out of a whole settings document (GET /api/settings). */
export function flagsFromSettings(doc: unknown, field: string): Flags {
  const ui = doc && typeof doc === "object" ? (doc as Record<string, unknown>).ui : undefined;
  return normalizeFlags(ui && typeof ui === "object" ? (ui as Record<string, unknown>)[field] : undefined);
}

/** What settings.json stores (`kept` only while it lists something). */
export function flagsDoc(f: Flags): { items: Record<string, boolean>; kept?: readonly string[] } {
  return f.kept.length ? { items: f.items, kept: f.kept } : { items: f.items };
}

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** A live set of switches at `ui.<field>`. Its wiring (following the
 * settings document) is handed in by lib/experimentsSync; until then the
 * localStorage copy stands. */
export type FlagStore = {
  field: string;
  storageKey: string;
  /** The live copy (a hook's snapshot: no side effects). */
  peek(): Flags;
  /** The live copy, asking for the wiring first. */
  get(): Flags;
  subscribe(fn: () => void): () => void;
  adopt(next: Flags): void;
  /** The localStorage copy (another tab wrote it). */
  readStored(): Flags;
  setWire(fn: () => void): void;
  reset(): void;
};

function flagStore(field: string, storageKey: string): FlagStore {
  const readStored = (): Flags => {
    try {
      const raw = storage()?.getItem(storageKey);
      return raw ? normalizeFlags(JSON.parse(raw)) : EMPTY;
    } catch {
      return EMPTY;
    }
  };
  let current: Flags = readStored();
  const listeners = new Set<() => void>();
  let wire: (() => void) | null = null;
  let wanted = false;
  let wired = false;
  const ensureWired = () => {
    wanted = true;
    if (wired || !wire) return;
    wired = true;
    wire();
  };
  const same = (a: Flags, b: Flags) => {
    const ak = Object.keys(a.items);
    return (
      a.set === b.set &&
      a.kept.join("\n") === b.kept.join("\n") &&
      ak.length === Object.keys(b.items).length &&
      ak.every((k) => b.items[k] === a.items[k])
    );
  };
  return {
    field,
    storageKey,
    peek: () => current,
    get: () => {
      ensureWired();
      return current;
    },
    subscribe: (fn) => {
      ensureWired();
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    adopt: (next) => {
      if (same(next, current)) return;
      current = next;
      try {
        if (next.set) storage()?.setItem(storageKey, JSON.stringify(flagsDoc(next)));
      } catch {
        /* private mode: the server copy holds it */
      }
      for (const l of [...listeners]) l();
    },
    readStored,
    setWire: (fn) => {
      wire = fn;
      wired = false;
      if (wanted) ensureWired();
    },
    reset: () => {
      current = readStored();
      wired = false;
      wanted = false;
    },
  };
}

/** Settings › Experimental's switches. */
export const experimentFlags = flagStore("experimental", "mf_experimental");
/** Appearance › Layout's optional row items. */
export const rowItemFlags = flagStore("row_items", "mf_row_items");

/** Whether experiment `id` is on, now. */
export function experimentOn(id: ExperimentId): boolean {
  return experimentFlags.get().items[id] === true;
}

/** Whether experiment `id` is on, live. */
export function useExperiment(id: ExperimentId): boolean {
  const on = () => experimentFlags.peek().items[id] === true;
  return useSyncExternalStore(experimentFlags.subscribe, on, on);
}

/** Every experiment's switch, live (the Experimental screen). */
export function useExperiments(): Flags {
  return useSyncExternalStore(experimentFlags.subscribe, experimentFlags.peek, experimentFlags.peek);
}

/** Whether a sidebar row shows `id` (off until turned on), live. */
export function useRowItem(id: RowItemId): boolean {
  const on = () => rowItemFlags.peek().items[id] === true;
  return useSyncExternalStore(rowItemFlags.subscribe, on, on);
}

/** Tests only: forget the live copies (after changing localStorage). */
export function _resetFlagsForTests(): void {
  experimentFlags.reset();
  rowItemFlags.reset();
}

/** Tests only: hand the stores a settings document, as a save would. */
export function _adoptForTests(doc: unknown): void {
  experimentFlags.adopt(flagsFromSettings(doc, "experimental"));
  rowItemFlags.adopt(flagsFromSettings(doc, "row_items"));
}
