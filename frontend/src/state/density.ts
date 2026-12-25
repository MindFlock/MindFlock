/** Density (SPEC §4.2, OD-14): Comfortable (the default) or Compact.
 *
 * Compact is 30 px sidebar rows, a 12 px body and a 24 px tile head, for
 * people who want more on screen. The sizes live in styles/density.css; this
 * module only decides which one is on and marks it as `data-density="compact"`
 * on <html> (Comfortable is no attribute at all, so every sheet's plain rule
 * is the Comfortable one).
 *
 * The setting is `ui.density` in settings.json (backend: UiSettings.density),
 * synced like the other UI prefs. A copy is kept in localStorage so the first
 * paint after a reload is already in the right density, before /api/settings
 * answers. Settings › Appearance › Density and `mindflock settings set
 * ui.density compact` both land here: the first through `setDensity`, the
 * second through the settings document the app re-reads.
 */

import { useSyncExternalStore } from "react";
import { api } from "../api/client";
import type { Json } from "../api/types";
import { toast } from "../lib/toast";
import { putSettingsDoc, queryClient } from "./queries";

export type Density = "comfortable" | "compact";

/** The two densities, in the order the Density row shows them. The server
 * keeps the same words (settings.py DENSITIES). */
export const DENSITIES: readonly Density[] = Object.freeze(["comfortable", "compact"] as Density[]);

export const DEFAULT_DENSITY: Density = "comfortable";

/** The words the Density row shows for each. */
export const DENSITY_LABELS: Readonly<Record<Density, string>> = Object.freeze({
  comfortable: "Comfortable",
  compact: "Compact",
});

/** The attribute on <html> that switches the sizes (styles/density.css). */
export const DENSITY_ATTR = "data-density";

/** The same cleaning the server does (settings.py `_opt_density`): case and
 * spaces ignored; anything else is the default. */
export function normalizeDensity(raw: unknown): Density {
  const w = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  return (DENSITIES as readonly string[]).includes(w) ? (w as Density) : DEFAULT_DENSITY;
}

/** `ui.density` out of a whole settings document (GET /api/settings). No
 * `ui` group, or no field, is the default: the server leaves unset fields
 * and empty groups out. */
export function densityFromSettings(doc: Json | null | undefined): Density {
  const ui = doc && typeof doc === "object" ? (doc as Json).ui : undefined;
  return normalizeDensity(ui && typeof ui === "object" ? (ui as Json).density : undefined);
}

/** Mark `root` with the density: Compact sets the attribute, Comfortable
 * takes it away. */
export function applyDensity(d: Density, root: HTMLElement | null = defaultRoot()): void {
  if (!root) return;
  if (d === "compact") root.setAttribute(DENSITY_ATTR, "compact");
  else root.removeAttribute(DENSITY_ATTR);
}

function defaultRoot(): HTMLElement | null {
  return typeof document === "undefined" ? null : document.documentElement;
}

// ---- the live copy ------------------------------------------------------------

export const DENSITY_STORAGE_KEY = "mf_density";

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readStored(): Density {
  try {
    return normalizeDensity(storage()?.getItem(DENSITY_STORAGE_KEY));
  } catch {
    return DEFAULT_DENSITY;
  }
}

let current: Density = readStored();
const listeners = new Set<() => void>();

/** Make `d` the live density: <html> is marked, the copy is kept and every
 * reader re-draws. */
export function adoptDensity(d: Density): void {
  applyDensity(d);
  if (d === current) return;
  current = d;
  try {
    storage()?.setItem(DENSITY_STORAGE_KEY, d);
  } catch {
    /* private mode: the server copy still holds it */
  }
  for (const l of [...listeners]) l();
}

export function getDensity(): Density {
  return current;
}

let installed = false;
/** Paint the stored density now, then follow the settings document (every
 * write in the app lands in its cache, including a re-read after the CLI
 * changed it) and other windows' copies; read the server's once. Called
 * once at boot (main.tsx); safe to call again. */
export function installDensity(): void {
  applyDensity(current);
  if (installed) return;
  installed = true;
  queryClient.getQueryCache().subscribe((ev) => {
    if (ev.type !== "updated" || ev.query.queryKey[0] !== "settings" || ev.query.queryKey.length !== 1) return;
    const doc = ev.query.state.data as Json | undefined;
    if (doc && ev.action.type === "success") adoptDensity(densityFromSettings(doc));
  });
  if (typeof window !== "undefined") {
    window.addEventListener("storage", (e) => {
      if (e.key === DENSITY_STORAGE_KEY) adoptDensity(readStored());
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

/** Called on every real change of the live density; returns its stop. */
export function subscribeDensity(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** The live density, for the Density row and anything that measures rows. */
export function useDensity(): Density {
  return useSyncExternalStore(subscribeDensity, getDensity, getDensity);
}

/** Switch density: drawn at once, saved to settings.json (and so to the
 * person's other devices). A failed save puts it back. */
export async function setDensity(d: Density): Promise<void> {
  const before = current;
  const next = normalizeDensity(d);
  adoptDensity(next);
  try {
    const res = await api<{ settings?: Json }>("/api/settings", { json: { ui: { density: next } } });
    if (res?.settings) putSettingsDoc(res.settings);
  } catch {
    adoptDensity(before);
    toast("Couldn't save the density. Try again.");
  }
}

/** For tests: forget the live copy and the wiring. */
export function _resetDensityForTests(): void {
  current = readStored();
  listeners.clear();
  installed = false;
}
