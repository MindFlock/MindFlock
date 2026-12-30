/** The bars' state: which optional items the person shows, and the polling
 * every bar item uses (SPEC §5.1 "All three bars", T-009).
 *
 * Shown items. `ui.bars = {items: {id: bool}}` in settings.json, synced
 * like the other UI prefs (backend: UiSettings.bars). The right-click "Show
 * in the bar" checkboxes write it; an id the person never ticked takes its
 * item's default (shown, unless the item says otherwise). A copy is kept in
 * localStorage so the first paint after a reload already hides what was
 * turned off, before /api/settings answers. Round 1's `ui.statusbar` is
 * never created, and the bars as a whole cannot be hidden (no key for it).
 *
 * Polling. A bar item that polls goes through `useBarQuery` or
 * `usePollWhileVisible`: nothing is requested while the window is hidden
 * (minimized, another tab, the desktop app on another space), and the item
 * catches up once when it is seen again.
 */

import { useEffect, useRef, useSyncExternalStore } from "react";
import { keepPreviousData, useQuery, type QueryKey } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Json } from "../api/types";
import { toast } from "../lib/toast";
import { putSettingsDoc, queryClient } from "./queries";
import type { BarItemSpec } from "../components/bars/registry";

// ---- the pref ---------------------------------------------------------------

export type BarsPref = { items: Record<string, boolean> };

export const EMPTY_BARS_PREF: BarsPref = Object.freeze({ items: Object.freeze({}) as Record<string, boolean> });

/** Items that are gone, and the one that took their place: the bottom bar's
 * disk item (at the left), devices item, Memory and CPU item and memory item
 * are its computer item now (bars/items/computer). Listed left to right, as
 * they sat in the bar. */
export const RETIRED_BAR_ITEMS = {
  into: "bottom.computer",
  ids: ["bottom.disk", "bottom.devices", "bottom.memcpu", "bottom.memory"],
} as const;

/** A layout saved on an older version still loads: the retired ids are
 * dropped quietly, and the item that replaced them takes the tick of the
 * right-most of them the layout names (unless it has a tick of its own).
 * Memory and CPU's "off" is skipped: that was its default (numbers only
 * while calm), never "hide this computer". Any other id the registry does
 * not know is left alone: an item may register later, and isItemShown only
 * reads the ids it is asked about. */
export function withoutRetired(items: Record<string, boolean>): Record<string, boolean> {
  const { into, ids } = RETIRED_BAR_ITEMS;
  const named = ids.filter((id) => id in items && !(id === "bottom.memcpu" && items[id] === false));
  if (!ids.some((id) => id in items)) return items;
  const out: Record<string, boolean> = {};
  for (const [k, v] of Object.entries(items)) if (!(ids as readonly string[]).includes(k)) out[k] = v;
  if (!(into in out) && named.length) out[into] = items[named[named.length - 1]];
  return out;
}

/** The same cleaning the server does (settings.py `_opt_bars`): string ids
 * up to 64 characters, real booleans only; then the retired ids go
 * (withoutRetired). */
export function normalizeBarsPref(raw: unknown): BarsPref {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return EMPTY_BARS_PREF;
  const src = (raw as { items?: unknown }).items;
  if (!src || typeof src !== "object" || Array.isArray(src)) return EMPTY_BARS_PREF;
  const items: Record<string, boolean> = {};
  for (const [k, v] of Object.entries(src as Record<string, unknown>)) {
    const id = k.trim();
    if (id && id.length <= 64 && typeof v === "boolean") items[id] = v;
  }
  return { items: withoutRetired(items) };
}

/** `ui.bars` out of a whole settings document (GET /api/settings). */
export function barsPrefFromSettings(doc: Json | null | undefined): BarsPref {
  const ui = doc && typeof doc === "object" ? (doc as Json).ui : undefined;
  return normalizeBarsPref(ui && typeof ui === "object" ? (ui as Json).bars : undefined);
}

/** Whether an item is drawn as far as the person is concerned: a required
 * item always; an optional one by its tick, else its default. */
export function isItemShown(it: Pick<BarItemSpec, "id" | "optional" | "defaultShown">, pref: BarsPref): boolean {
  if (!it.optional) return true;
  const ticked = pref.items[it.id];
  return ticked ?? it.defaultShown ?? true;
}

/** The pref with one item ticked or unticked. */
export function withItemShown(pref: BarsPref, id: string, shown: boolean): BarsPref {
  return { items: { ...pref.items, [id]: shown } };
}

// ---- the live copy ------------------------------------------------------------

export const BARS_STORAGE_KEY = "mf_bars";

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readStored(): BarsPref {
  try {
    const raw = storage()?.getItem(BARS_STORAGE_KEY);
    return raw ? normalizeBarsPref(JSON.parse(raw)) : EMPTY_BARS_PREF;
  } catch {
    return EMPTY_BARS_PREF;
  }
}

let current: BarsPref = readStored();
const listeners = new Set<() => void>();

function samePref(a: BarsPref, b: BarsPref): boolean {
  const ak = Object.keys(a.items);
  return ak.length === Object.keys(b.items).length && ak.every((k) => b.items[k] === a.items[k]);
}

/** Make `pref` the live one: every bar re-draws, and the copy is kept. */
export function adoptBarsPref(pref: BarsPref): void {
  if (samePref(pref, current)) return;
  current = pref;
  try {
    storage()?.setItem(BARS_STORAGE_KEY, JSON.stringify(pref));
  } catch {
    /* private mode: the server copy still holds it */
  }
  for (const l of [...listeners]) l();
}

export function getBarsPref(): BarsPref {
  return current;
}

let wired = false;
/** Follow the settings document (every write in the app lands in its
 * cache) and other windows' copies; read the server's once. */
function wire() {
  if (wired) return;
  wired = true;
  queryClient.getQueryCache().subscribe((ev) => {
    if (ev.type !== "updated" || ev.query.queryKey[0] !== "settings" || ev.query.queryKey.length !== 1) return;
    const doc = ev.query.state.data as Json | undefined;
    if (doc && ev.action.type === "success") adoptBarsPref(barsPrefFromSettings(doc));
  });
  if (typeof window !== "undefined") {
    window.addEventListener("storage", (e) => {
      if (e.key === BARS_STORAGE_KEY) adoptBarsPref(readStored());
    });
  }
  void queryClient
    .fetchQuery({
      queryKey: ["settings"],
      queryFn: async () => (await api<{ settings?: Json }>("/api/settings"))?.settings || {},
      staleTime: 30_000,
    })
    .catch(() => {
      /* offline: the stored copy stands */
    });
}

function subscribe(fn: () => void): () => void {
  wire();
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** The person's ticks, live. */
export function useBarsPref(): BarsPref {
  return useSyncExternalStore(subscribe, getBarsPref, getBarsPref);
}

/** Tick or untick one optional item: drawn at once, saved to settings.json
 * (and so to the person's other devices). A failed save puts it back. */
export async function setBarItemShown(id: string, shown: boolean): Promise<void> {
  const before = current;
  const next = withItemShown(before, id, shown);
  adoptBarsPref(next);
  try {
    const res = await api<{ settings?: Json }>("/api/settings", { json: { ui: { bars: next } } });
    if (res?.settings) putSettingsDoc(res.settings);
  } catch {
    adoptBarsPref(before);
    toast("Couldn't save the bar's items. Try again.");
  }
}

// ---- polling that pauses while the window is hidden -----------------------

/** The page's visibility, as the bars read it. A seam so tests can hand in
 * a document of their own. */
export type VisibilitySource = Pick<Document, "hidden" | "addEventListener" | "removeEventListener">;

function doc(): VisibilitySource | null {
  return typeof document === "undefined" ? null : document;
}

/** True while the window is hidden. No document (a test, the server): seen. */
export function pageHidden(source: VisibilitySource | null = doc()): boolean {
  return !!source?.hidden;
}

function subscribeVisibility(fn: () => void): () => void {
  const d = doc();
  if (!d) return () => {};
  d.addEventListener("visibilitychange", fn);
  return () => d.removeEventListener("visibilitychange", fn);
}

const seenNow = () => !pageHidden();

/** Whether the window can be seen right now, live. */
export function usePageVisible(): boolean {
  return useSyncExternalStore(subscribeVisibility, seenNow, () => true);
}

/** Calls `fn` every `ms` while the window is seen; nothing at all while it
 * is hidden. Coming back after `ms` or more, it calls once at once and then
 * keeps its rhythm. Returns its stop. */
export function pollWhileVisible(
  fn: () => void,
  ms: number,
  source: VisibilitySource | null = doc(),
): () => void {
  let timer: ReturnType<typeof setInterval> | null = null;
  let last = Date.now();
  const tick = () => {
    if (pageHidden(source)) return;
    last = Date.now();
    fn();
  };
  const start = () => {
    if (timer === null) timer = setInterval(tick, ms);
  };
  const stop = () => {
    if (timer !== null) clearInterval(timer);
    timer = null;
  };
  const onVisibility = () => {
    if (pageHidden(source)) {
      stop();
      return;
    }
    if (Date.now() - last >= ms) tick();
    start();
  };
  if (!pageHidden(source)) start();
  source?.addEventListener("visibilitychange", onVisibility);
  return () => {
    stop();
    source?.removeEventListener("visibilitychange", onVisibility);
  };
}

/** `pollWhileVisible` for a component: `fn` may change between renders
 * without restarting the clock. */
export function usePollWhileVisible(fn: () => void, ms: number, enabled = true): void {
  const latest = useRef(fn);
  latest.current = fn;
  useEffect(() => {
    if (!enabled) return;
    return pollWhileVisible(() => latest.current(), ms);
  }, [ms, enabled]);
}

/** The query options a polling bar item uses: refetched every `every` ms
 * while the window is seen, never while it is hidden (not even the first
 * fetch: `enabled` waits for it to be seen), and caught up once on return
 * when the data has gone stale. */
export function barQueryOptions<T>(
  queryKey: QueryKey,
  queryFn: () => Promise<T>,
  every: number,
  opts: { enabled?: boolean; visible?: boolean } = {},
) {
  const visible = opts.visible ?? !pageHidden();
  return {
    queryKey,
    queryFn,
    enabled: (opts.enabled ?? true) && visible,
    staleTime: every,
    refetchInterval: () => (pageHidden() ? (false as const) : every),
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: false,
    placeholderData: keepPreviousData,
  };
}

/** useQuery for a bar item that polls (see barQueryOptions). */
export function useBarQuery<T>(queryKey: QueryKey, queryFn: () => Promise<T>, every: number, enabled = true) {
  const visible = usePageVisible();
  return useQuery(barQueryOptions(queryKey, queryFn, every, { enabled, visible }));
}
