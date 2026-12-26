/** The other half of lib/experiments.ts: it follows the settings document
 * (every write in the app lands in its query cache, and other tabs' copies
 * arrive through the storage event), saves a switch, and seeds "Views in
 * their own window" from the windows the desktop app brought back.
 *
 * Imported by the screens that change the switches (Settings › Experimental,
 * Appearance › Layout), which load with the app, so the readers in
 * lib/experiments are wired from the start. */

import { api } from "../api/client";
import type { Json } from "../api/types";
import { putSettingsDoc, queryClient } from "../state/queries";
import {
  experimentFlags,
  flagsDoc,
  flagsFromSettings,
  rowItemFlags,
  type ExperimentId,
  type FlagStore,
  type Flags,
  type RowItemId,
} from "./experiments";
import { usePopouts } from "./popout";
import { toast } from "./toast";

function wireStore(store: FlagStore, onAdopt?: (f: Flags) => void): void {
  const adopt = (f: Flags) => {
    store.adopt(f);
    onAdopt?.(store.peek());
  };
  store.setWire(() => {
    queryClient.getQueryCache().subscribe((ev) => {
      if (ev.type !== "updated" || ev.query.queryKey[0] !== "settings" || ev.query.queryKey.length !== 1) return;
      const doc = ev.query.state.data as Json | undefined;
      if (doc && ev.action.type === "success") adopt(flagsFromSettings(doc, store.field));
    });
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("storage", (e) => {
        if (e.key === store.storageKey) adopt(store.readStored());
      });
    }
    void queryClient
      .fetchQuery({
        queryKey: ["settings"],
        queryFn: async () => (await api<{ settings?: Json }>("/api/settings"))?.settings || {},
        staleTime: 30_000,
      })
      .then((doc) => adopt(flagsFromSettings(doc, store.field)))
      .catch(() => {
        /* offline: the stored copy stands */
      });
  });
}

/** Turn one switch on or off: drawn at once, saved to settings.json; a failed
 * save puts it back. A switch the person moves is theirs: it is no longer
 * "kept by the update". */
async function saveFlag(store: FlagStore, id: string, on: boolean): Promise<boolean> {
  const before = store.peek();
  const next: Flags = { set: true, items: { ...before.items, [id]: on }, kept: before.kept.filter((k) => k !== id) };
  store.adopt(next);
  try {
    const res = await api<{ settings?: Json }>("/api/settings", { json: { ui: { [store.field]: flagsDoc(next) } } });
    if (res?.settings) putSettingsDoc(res.settings);
    return true;
  } catch {
    store.adopt(before);
    toast("Couldn't save that switch. Try again.");
    return false;
  }
}

export function setExperiment(id: ExperimentId, on: boolean): Promise<boolean> {
  return saveFlag(experimentFlags, id, on);
}

export function setRowItem(id: RowItemId, on: boolean): Promise<boolean> {
  return saveFlag(rowItemFlags, id, on);
}

/** Views in their own window leave no record on the server: a view window
 * the desktop app brought back at start-up (it was open before the update)
 * is the record. Seen while the switch was never touched, it turns the
 * switch on, once. */
export function seedOwnWindow(f: Flags, viewsOut: number): boolean {
  if (!f.set || f.items["own-window"] !== undefined || viewsOut <= 0) return false;
  void setExperiment("own-window", true);
  return true;
}

const viewsOut = () => usePopouts?.getState?.().views?.size ?? 0;

wireStore(experimentFlags, (f) => seedOwnWindow(f, viewsOut()));
wireStore(rowItemFlags);
usePopouts?.subscribe?.(() => seedOwnWindow(experimentFlags.peek(), viewsOut()));
