/** Write one registry entry where it lives (T-063): Reset puts back exactly
 * the default, Undo the value it had. The same writers the entry's own row
 * uses, by storage:
 *
 *   settings.json           POST /api/settings {group: {field: v}}; a reset
 *                           sends null, which the server reads as the default
 *                           and leaves out of settings.json
 *   notifications.rule.<id> POST /api/notify/rules/<id> {enabled}
 *   ideas.json              PUT /api/ideas/settings {field: v}
 *   router.json             POST /api/router/settings {ask_first: v}
 *   localStorage            this browser's key (a reset removes it, or its
 *                           field of a shared JSON key)
 *
 * A secret is never written from here: its value is not in the browser, so
 * nothing could undo it (Changed from default sends you to its row). */

import { api } from "../api/client";
import { queryClient } from "../state/queries";
import type { SettingDef } from "./settingsSchema";

/** A notification rule's registry ids: `notifications.rule.<rule id>`. */
export const RULE_PREFIX = "notifications.rule.";

/** Whether Reset (and Undo) can write `def` from the browser: not a secret,
 * not one an environment variable sets (a write would change nothing). */
export function canReset(def: SettingDef): boolean {
  return !def.secret && !def.set_by_env;
}

type KV = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function storage(): KV | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** Put a browser entry's value in `kv`; `undefined` = its default (the key,
 * or its field, removed). */
export function writeBrowser(def: SettingDef, value: unknown, kv: KV | null = storage()): void {
  if (!kv) return;
  const key = def.storage_key;
  if (def.storage_field) {
    let obj: Record<string, unknown> = {};
    try {
      const raw = kv.getItem(key);
      const parsed = raw ? JSON.parse(raw) : {};
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) obj = parsed;
    } catch {
      obj = {};
    }
    if (value === undefined) delete obj[def.storage_field];
    else obj[def.storage_field] = value;
    if (Object.keys(obj).length) kv.setItem(key, JSON.stringify(obj));
    else kv.removeItem(key);
  } else if (value === undefined) kv.removeItem(key);
  else if (def.storage_format === "text") kv.setItem(key, String(value));
  else if (def.storage_format === "flag") kv.setItem(key, value ? "1" : "0");
  else kv.setItem(key, JSON.stringify(value));
  // Same-tab listeners that follow the key (theme, density…) hear it too.
  try {
    window.dispatchEvent(new StorageEvent("storage", { key }));
  } catch {
    /* no window (tests) */
  }
}

/** Write `def`: `null` = its default, anything else that value. */
export async function writeSetting(def: SettingDef, value: unknown): Promise<void> {
  if (!canReset(def)) throw new Error(def.label + " can't be changed from here");
  const reset = value === null || value === undefined;
  const v = reset ? def.default : value;
  if (def.storage === "localStorage") {
    writeBrowser(def, reset ? undefined : v);
    return;
  }
  if (def.storage === "ideas.json") {
    await api("/api/ideas/settings", { method: "PUT", json: { [def.storage_field]: v } });
    void queryClient.invalidateQueries({ queryKey: ["ideas"] });
    return;
  }
  if (def.storage === "router.json") {
    await api("/api/router/settings", { method: "POST", json: { ask_first: v === true } });
    void queryClient.invalidateQueries({ queryKey: ["router-state"] });
    return;
  }
  if (def.id.startsWith(RULE_PREFIX)) {
    await api("/api/notify/rules/" + encodeURIComponent(def.id.slice(RULE_PREFIX.length)), {
      method: "POST",
      json: { enabled: v === true },
    });
    return;
  }
  const dot = def.id.indexOf(".");
  await api("/api/settings", { method: "POST", json: { [def.id.slice(0, dot)]: { [def.id.slice(dot + 1)]: reset ? null : v } } });
}
