/** The settings registry, as the browser uses it (SPEC §9.1–9.5).
 *
 * `GET /api/settings/schema` serves one typed list of every setting
 * (backend/config/settings_schema.py): its 1.0 section and card, label, one
 * line of help, search aliases, control, default, scope, fold and where it is
 * edited, with the current value and whether it differs from the default.
 * Settings search, the scope chips and "Changed from default" all read it, so
 * this module is the one place that knows its shape.
 *
 * The server never sees settings kept in this browser (`scope: "browser"`):
 * their `value` and `changed` arrive as null and {@link withBrowserValues}
 * fills them in from localStorage, using the entry's own `storage_key`,
 * `storage_field` and `storage_format`.
 *
 * Pure apart from {@link fetchSettingsSchema}; storage is passed in so tests
 * need no DOM. */

import { api } from "../api/client";

/** Where a setting is kept: this machine, this browser, or every device. */
export type SettingScope = "computer" | "browser" | "synced";

export type SettingControl = "switch" | "number" | "text" | "secret" | "select" | "list" | "path" | "editor";

/** Where a setting is edited: a Settings row, or a surface search still
 * lands on (SPEC §9.2). */
export type EditorSurface = "settings" | "incoming" | "layout" | "keyboard" | "accounts" | "project" | "routes";

export interface SettingSection {
  id: string;
  group: string;
  label: string;
  /** The scope the section states once in its lede. */
  norm: SettingScope;
  lede: string;
}

export interface SettingDef {
  /** The settings.json key (`group.field`), `notifications.rule.<id>`, or
   * `browser.<name>`: what Copy key copies and the CLI takes. */
  id: string;
  section: string;
  card: string;
  label: string;
  help: string;
  aliases: string[];
  control: SettingControl;
  default: unknown;
  scope: SettingScope;
  /** In its card's More options fold. */
  fold: boolean;
  editor_surface: EditorSurface;
  /** The environment variable that overrides it, if any. */
  env_override: string | null;
  options: string[] | null;
  min: number | null;
  max: number | null;
  unit: string;
  secret: boolean;
  /** No control in the 0.24 UI: settings.json by hand only. */
  file_only: boolean;
  /** settings.json, this browser, or a store of its own that 0.24 kept it
   * in (Ideas' rule in ideas.json, "Always ask before sending" in
   * router.json). */
  storage: "settings.json" | "localStorage" | "ideas.json" | "router.json";
  storage_key: string;
  storage_field: string;
  storage_format: "" | "text" | "flag" | "json";
  /** Current value (a secret reads "•••set" or ""); null for a browser
   * entry until {@link withBrowserValues}. */
  value: unknown;
  changed: boolean | null;
  set_by_env: boolean;
}

export interface SettingsSchema {
  version: number;
  groups: Array<{ id: string; label: string }>;
  sections: SettingSection[];
  settings: SettingDef[];
  /** settings.json entries that differ from their default. */
  changed: number;
}

/** The three scope chip words (SPEC §9.1). */
export const SCOPE_WORDS: Readonly<Record<SettingScope, string>> = {
  computer: "This computer",
  browser: "This browser",
  synced: "All computers",
};

/** The words of a fold, in the "Section · Card · More options" line. */
export const FOLD_WORDS = "More options";

/** Search shows at most this many hits, then "keep typing" (SPEC §9.2). */
export const SEARCH_LIMIT = 50;

/** The one query the registry is read through (Settings, its search, the
 * top box's settings rows). */
export const SCHEMA_KEY = ["settings-schema"] as const;

/** GET /api/settings/schema; `changed` keeps only changed entries, `section`
 * one section. */
export function fetchSettingsSchema(opts: { changed?: boolean; section?: string } = {}): Promise<SettingsSchema> {
  const q = new URLSearchParams();
  if (opts.changed) q.set("changed", "1");
  if (opts.section) q.set("section", opts.section);
  const qs = q.toString();
  return api<SettingsSchema>("/api/settings/schema" + (qs ? "?" + qs : ""));
}

type KV = Pick<Storage, "getItem">;

function defaultStorage(): KV | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** What a browser entry holds in `kv` (its default when absent or
 * unreadable). */
export function readBrowserValue(def: SettingDef, kv: KV | null = defaultStorage()): unknown {
  let raw: string | null = null;
  try {
    raw = kv?.getItem(def.storage_key) ?? null;
  } catch {
    raw = null;
  }
  if (raw === null) return def.default;
  if (def.storage_format === "text") return raw;
  if (def.storage_format === "flag") return raw === "1";
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return def.default;
  }
  if (def.storage_field) {
    if (!parsed || typeof parsed !== "object") return def.default;
    const v = (parsed as Record<string, unknown>)[def.storage_field];
    return v === undefined ? def.default : v;
  }
  return parsed;
}

function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** The schema with every browser entry's `value` and `changed` filled in
 * from `kv`, and `changed` counting them too. Leaves `schema` untouched. */
export function withBrowserValues(schema: SettingsSchema, kv: KV | null = defaultStorage()): SettingsSchema {
  let extra = 0;
  const settings = schema.settings.map((d) => {
    if (d.storage !== "localStorage") return d;
    const value = readBrowserValue(d, kv);
    const changed = !same(value, d.default);
    if (changed) extra++;
    return { ...d, value, changed };
  });
  return { ...schema, settings, changed: schema.changed + extra };
}

export function sectionOf(schema: SettingsSchema, def: SettingDef): SettingSection | undefined {
  return schema.sections.find((s) => s.id === def.section);
}

/** The scope chip a row carries: only when it differs from its section's
 * norm, unless `always` (lists that mix sections — search results, Changed
 * from default — put one on every row). Null for no chip. */
export function scopeChip(schema: SettingsSchema, def: SettingDef, always = false): string | null {
  const norm = sectionOf(schema, def)?.norm;
  if (!always && norm === def.scope) return null;
  return SCOPE_WORDS[def.scope];
}

/** "Section · Card [· More options]": the second line of a search hit. */
export function whereLine(schema: SettingsSchema, def: SettingDef): string {
  const parts = [sectionOf(schema, def)?.label ?? def.section];
  if (def.card && def.card !== parts[0]) parts.push(def.card);
  if (def.fold) parts.push(FOLD_WORDS);
  return parts.join(" · ");
}

/** Where a query matched, best first. */
export type MatchField = "label" | "alias" | "help";

export interface SettingsHit {
  def: SettingDef;
  where: string;
  field: MatchField;
  /** [start, end) of the match in the label, for the highlight; null when
   * the label itself did not match. */
  labelMatch: [number, number] | null;
}

function norm(s: string): string {
  return s.toLowerCase().replace(/\s+/g, " ").trim();
}

/** Settings whose label, aliases or help contain `query` (case and spacing
 * ignored; plain substring, no fuzz). Label prefix first, then label, alias,
 * help; registry order within each. At most `limit`; `total` says how many
 * matched in all ("12 settings match"). */
export function searchSchema(
  schema: SettingsSchema,
  query: string,
  limit = SEARCH_LIMIT
): { hits: SettingsHit[]; total: number } {
  const q = norm(query);
  if (!q) return { hits: [], total: 0 };
  const ranked: Array<{ rank: number; i: number; hit: SettingsHit }> = [];
  schema.settings.forEach((def, i) => {
    const label = def.label.toLowerCase();
    const at = label.indexOf(q);
    let rank = -1;
    let field: MatchField = "label";
    if (at === 0) rank = 0;
    else if (at > 0) rank = 1;
    else if (def.aliases.some((a) => norm(a).includes(q)) || def.id.toLowerCase().includes(q)) {
      rank = 2;
      field = "alias";
    } else if (def.help.toLowerCase().includes(q)) {
      rank = 3;
      field = "help";
    }
    if (rank < 0) return;
    ranked.push({
      rank,
      i,
      hit: { def, where: whereLine(schema, def), field, labelMatch: at >= 0 ? [at, at + q.length] : null },
    });
  });
  ranked.sort((a, b) => a.rank - b.rank || a.i - b.i);
  return { hits: ranked.slice(0, limit).map((r) => r.hit), total: ranked.length };
}

/** "Changed from default": every entry whose value differs, in registry
 * order. Run {@link withBrowserValues} first to include this browser's. */
export function changedSettings(schema: SettingsSchema): SettingDef[] {
  return schema.settings.filter((d) => d.changed === true);
}

/** "· Default: 15" for a number's help line, "" when the help already says
 * it or there is nothing to show. */
export function defaultNote(def: SettingDef): string {
  if (def.control !== "number" || typeof def.default !== "number") return "";
  if (/Default:/.test(def.help)) return "";
  return " · Default: " + def.default;
}
