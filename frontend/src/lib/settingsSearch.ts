/** Settings search and landing on one setting (SPEC §9.1, §9.2, T-062).
 *
 * THE INDEX ({@link searchIndex}) is every place a person can look for:
 *   - the sections (their nav names);
 *   - every registry entry (GET /api/settings/schema): its label, help and
 *     aliases — the aliases hold its old 0.24 names, and its settings.json
 *     key is searched too ("ntfy_topic" finds "ntfy topic") — Incoming's
 *     sources, New's defaults, Layout and Keyboard included;
 *   - the palette's curated entries (palette/settingsSearch.ts): controls
 *     people look for by a job's words ("yolo" → Ask before it acts).
 * It never holds a value: a secret is found by its name, never by what it
 * is set to, and nothing here reads one.
 *
 * RANKING: section > label > help > aliases (then, for a curated entry, one
 * of its words inside a longer query). Within each, a whole match
 * before a word that starts with it before one that holds it; then the
 * palette's curated entry before a registry row, then list order. One hit
 * per place (a curated entry that lands on a registry row is that row).
 * Settings' own box and the top box (omnibox) both read it.
 *
 * LANDING ({@link landOnHit}, {@link openSettingRow}): open Settings where
 * the row is — the section, and the drill-in its card sits in (Notifications
 * › Your phone) — then bring the row forward: its More options fold opened,
 * a 3 s tint, its control focused (ui/Card `revealRow`). A row's id is its
 * registry id (`group.field`), dotted, so rows are found by id or
 * `data-setting`, never by a CSS selector. The row is drawn after the
 * section mounts (and after its data arrives), so landing looks for it a few
 * times before giving up quietly. */

import { useQuery } from "@tanstack/react-query";
import { revealInSettings, SETTINGS_SEARCH, type SettingsSearchEntry } from "../components/palette/settingsSearch";
import { revealRow } from "../components/ui/Card";
import { openSettings, type SettingsScreen } from "./openSettings";
import { queryClient } from "../state/queries";
import type { DevicesResponse } from "../api/types";
import { fetchSettingsSchema, SCHEMA_KEY, scopeChip, whereLine, withBrowserValues, type SettingDef, type SettingsSchema } from "./settingsSchema";

/** How long landing waits for a row to be drawn: tries × gap ≈ 2 s. */
const TRIES = 50;
const GAP_MS = 40;

/** A screen's own drill-in opens on this event (`detail.drill`, or
 * `detail.row` for the one that holds that row): a row whose card sits in
 * one is drawn only once it is open. */
export const DRILL_EVENT = "mf-settings-drill";

/** Registry cards drawn inside a drill-in, `section|card` → the drill. */
export const CARD_DRILLS: Readonly<Record<string, string>> = {
  "notifications|Your phone": "phone",
};

/** A registry section with no page of its own → where its rows are
 * reached (a project's values live on its page, listed in Projects & git). */
const SECTION_HOME: Readonly<Record<string, string>> = { projects: "projects-git" };

/** Where Settings opens for a hit's `open`: a section with no page of its
 * own goes to where its rows are reached. */
export function openTarget(open: string): string {
  return SECTION_HOME[open] || open;
}

/** Bring the row `id` forward once it is on the page. `prepare` runs before
 * each look (to open the drill-in the row is in). Gives up quietly after
 * ~2 s. */
export function landOnRow(id: string, opts: { focus?: boolean; prepare?: () => void } = {}): void {
  if (typeof document === "undefined" || !id) return;
  let tries = 0;
  const look = () => {
    opts.prepare?.();
    if (revealRow(id, opts)) return;
    if (++tries < TRIES) setTimeout(look, GAP_MS);
  };
  setTimeout(look, 0);
}

/** The drill-in a registry row's card sits in, if any. */
export function drillOf(section: string, card?: string): string {
  return card ? CARD_DRILLS[section + "|" + card] || "" : "";
}

/** Ask the screen to open the drill-in `drill`, or the one that holds row
 * `row` (a notification rule's group, known only to its screen). */
function openDrill(drill: string, row?: string): void {
  if (drill || row) document.dispatchEvent(new CustomEvent(DRILL_EVENT, { detail: { drill: drill || undefined, row } }));
}

/** Open Settings on `section` and land on its row `id` (in the drill-in
 * `card` sits in, if any). */
export function openSettingRow(section: SettingsScreen, id: string, opts: { focus?: boolean; card?: string } = {}): void {
  openSettings(openTarget(section) as SettingsScreen);
  const drill = drillOf(section, opts.card);
  // A row not on the section's page may be in a drill-in its screen knows.
  landOnRow(id, { focus: opts.focus, prepare: () => openDrill(drill, id) });
}

// --------------------------------------------------------------------------- //
// The index
// --------------------------------------------------------------------------- //

export type HitKind = "section" | "setting" | "place";

export interface SearchHit {
  /** One per place: `section:<id>`, `setting:<registry id>`, `place:<label>`. */
  key: string;
  kind: HitKind;
  /** What the hit is called (the part after "Screen → " for a curated one). */
  title: string;
  /** "Section → Title" (a section's own name alone): how the top box says it. */
  path: string;
  /** The second line: "Section · Card", or the curated entry's own line. */
  sub: string;
  /** What Settings opens: a section id or a screen key. */
  open: string;
  /** The row to land on: a registry id or a row's own id. */
  row?: string;
  /** A curated entry's selector, when it is not a row id. */
  anchor?: string;
  /** The registry card (for its drill-in). */
  card?: string;
  /** Where the value lives ("All computers"), and "Set by environment". */
  chips: string[];
  /** 0 section, 1 label, 2 help, 3 alias, 4 loose (×10), plus how well.
   * Lower wins. */
  score: number;
  /** [start, end) of the match in `title`, for the highlight. */
  mark: [number, number] | null;
}

const TIER = { section: 0, label: 10, help: 20, alias: 30, loose: 40 } as const;

const ARROW = " → ";

const norm = (s: string) => s.toLowerCase().replace(/\s+/g, " ").trim();

/** How `text` holds `q` (both lower-cased): 0 is all of it, 1 a word starts
 * with it, 2 it is inside (3 letters or more); -1 not at all. */
export function matchQuality(text: string, q: string): number {
  const t = norm(text);
  if (!q || !t) return -1;
  if (t === q) return 0;
  if ((" " + t.replace(/[^a-z0-9%]+/g, " ")).includes(" " + q.replace(/[^a-z0-9%]+/g, " ").trim())) return 1;
  if (q.length >= 3 && t.includes(q)) return 2;
  return -1;
}

function best(texts: readonly string[], q: string): number {
  let b = -1;
  for (const t of texts) {
    const m = matchQuality(t, q);
    if (m >= 0 && (b < 0 || m < b)) b = m;
  }
  return b;
}

function markOf(title: string, q: string): [number, number] | null {
  const at = title.toLowerCase().indexOf(q);
  return at >= 0 ? [at, at + q.length] : null;
}

/** A registry entry's words beyond its label: its aliases, and its
 * settings.json key said both ways ("notifications.ntfy_topic", "ntfy topic"). */
function aliasWords(d: SettingDef): string[] {
  const field = d.id.slice(d.id.lastIndexOf(".") + 1);
  return [...d.aliases, d.id, field.replace(/_/g, " ")];
}

function settingHit(schema: SettingsSchema, d: SettingDef, q: string): SearchHit | null {
  const label = matchQuality(d.label, q);
  const help = q.length >= 3 ? matchQuality(d.help, q) : -1;
  const alias = best(aliasWords(d), q);
  const score = label >= 0 ? TIER.label + label : help >= 0 ? TIER.help + help : alias >= 0 ? TIER.alias + alias : -1;
  if (score < 0) return null;
  const chips: string[] = [];
  const scope = scopeChip(schema, d, true);
  if (scope) chips.push(scope);
  if (d.set_by_env) chips.push("Set by environment");
  return {
    key: "setting:" + d.id,
    kind: "setting",
    title: d.label,
    path: (schema.sections.find((x) => x.id === d.section)?.label || d.section) + ARROW + d.label,
    sub: whereLine(schema, d),
    open: d.section,
    row: d.id,
    card: d.card,
    chips,
    score,
    mark: markOf(d.label, q),
  };
}

/** A curated entry that names a whole screen ("Agents") rather than a
 * control ("Agents → Ask before it acts"). */
const isScreenEntry = (e: SettingsSearchEntry) => !e.label.includes(ARROW);

function placeHit(e: SettingsSearchEntry, q: string): SearchHit | null {
  const title = isScreenEntry(e) ? e.label : e.label.slice(e.label.indexOf(ARROW) + ARROW.length);
  const label = matchQuality(title, q);
  const help = q.length >= 3 ? matchQuality(e.sub, q) : -1;
  const alias = best(e.terms, q);
  // Last: one of its words inside a longer query ("how many sessions"); a
  // whole screen before one control on another ("how do I use this from my
  // phone": Your phone before Notifications › Phone alerts).
  const loose = e.terms.some((t) => t.length >= 3 && q.includes(t.toLowerCase())) ? TIER.loose + (isScreenEntry(e) ? 0 : 1) : -1;
  const tierOfLabel = isScreenEntry(e) ? TIER.section : TIER.label;
  const score = label >= 0 ? tierOfLabel + label : help >= 0 ? TIER.help + help : alias >= 0 ? TIER.alias + alias : loose;
  if (score < 0) return null;
  // A curated entry that lands on a registry row is that row.
  const reg = e.anchor ? /^\[id="([\w.-]+)"\]$/.exec(e.anchor)?.[1] : undefined;
  const rowId = reg || (e.anchor && /^#[\w-]+$/.test(e.anchor) ? e.anchor.slice(1) : undefined);
  return {
    key: reg ? "setting:" + reg : "place:" + e.label,
    kind: "place",
    title,
    path: e.label,
    sub: e.sub,
    open: e.key,
    row: rowId,
    anchor: rowId ? undefined : e.anchor,
    chips: [],
    score,
    mark: markOf(title, q),
  };
}

/** Where a computer's name lands: the row that says which computers take
 * sessions when this one runs short (judge 6 daily 4: "mac-mini" found
 * nothing). */
export const COMPUTER_ROW_LABEL = "Your computers → Move them to";

/** Your other computers' names as people say them (the devices list as last
 * read): each one's key, and its host without ".local". */
export function computerNamesNow(): string[] {
  const d = queryClient.getQueryData<DevicesResponse>(["devices"]);
  const self = d?.self?.device || "";
  const out = new Set<string>();
  for (const c of d?.devices || []) {
    if (!c?.device || c.device === self) continue;
    out.add(c.device);
    const host = String((c as { host?: string }).host || "").replace(/\.local$/i, "");
    if (host) out.add(host);
  }
  return [...out];
}

/** The hits for `query`, best first, at most `limit`; `total` is how many in
 * all. `schema` null: the sections and curated entries only (the registry
 * not read yet). `sections` names the sections a hit may open (default:
 * the registry's, without the ones that have no page). */
export function searchIndex(
  query: string,
  schema: SettingsSchema | null | undefined,
  opts: { limit?: number; sections?: readonly { id: string; label: string }[]; computers?: readonly string[] } = {},
): { hits: SearchHit[]; total: number } {
  const q = norm(query);
  if (q.length < 2) return { hits: [], total: 0 };
  const sections = opts.sections ?? (schema?.sections || []).filter((s) => !SECTION_HOME[s.id]);
  const order: Array<{ hit: SearchHit; rank: number; i: number }> = [];
  let i = 0;
  const sectionHit = new Set<string>();
  for (const s of sections) {
    const m = matchQuality(s.label, q);
    if (m >= 0) sectionHit.add(norm(s.label));
    if (m >= 0)
      order.push({
        hit: { key: "section:" + s.id, kind: "section", title: s.label, path: s.label, sub: "Section", open: s.id, chips: [], score: TIER.section + m, mark: markOf(s.label, q) },
        rank: 0,
        i: i++,
      });
  }
  for (const e of SETTINGS_SEARCH) {
    const h = placeHit(e, q);
    // A screen entry named as a section is that section: left out when the
    // section itself was found, kept when only its words were ("phone" in a
    // longer question finds Your phone).
    if (h && !(isScreenEntry(e) && sectionHit.has(norm(e.label)))) order.push({ hit: h, rank: 1, i: i++ });
  }
  // A computer's name ("mac-mini") finds the row that says whether it takes
  // sessions, as well as its label would.
  const takes = SETTINGS_SEARCH.find((e) => e.label === COMPUTER_ROW_LABEL);
  if (takes)
    for (const name of opts.computers ?? computerNamesNow()) {
      const m = matchQuality(name, q);
      const h = m >= 0 ? placeHit(takes, takes.terms[0]) : null;
      if (h) order.push({ hit: { ...h, sub: name + " · " + takes.sub, score: TIER.label + m, mark: null }, rank: 1, i: i++ });
    }
  if (schema)
    for (const d of schema.settings) {
      const h = settingHit(schema, d, q);
      if (h) order.push({ hit: h, rank: 2, i: i++ });
    }
  order.sort((a, b) => a.hit.score - b.hit.score || a.rank - b.rank || a.i - b.i);
  // One hit per place, the best-ranked; a registry row lends a curated
  // entry for it its chips and where-line.
  const byKey = new Map<string, SearchHit>();
  const bySetting = new Map(order.filter((o) => o.hit.kind === "setting").map((o) => [o.hit.key, o.hit]));
  const hits: SearchHit[] = [];
  for (const { hit } of order) {
    if (byKey.has(hit.key)) continue;
    const reg = hit.kind === "place" ? bySetting.get(hit.key) : undefined;
    const merged = reg ? { ...hit, chips: reg.chips, card: reg.card, open: hit.open } : hit;
    byKey.set(hit.key, merged);
    hits.push(merged);
  }
  return { hits: hits.slice(0, opts.limit ?? 50), total: hits.length };
}

/** Land on a hit: its section (or screen), its drill-in, its row. */
export function landOnHit(hit: SearchHit): void {
  if (hit.kind === "setting" && hit.row) return openSettingRow(hit.open as SettingsScreen, hit.row, { card: hit.card });
  openSettings(openTarget(hit.open) as SettingsScreen);
  if (hit.row) landOnRow(hit.row, { prepare: hit.card ? () => openDrill(drillOf(hit.open, hit.card)) : undefined });
  else if (hit.anchor) revealInSettings(hit.anchor);
  else if (typeof document !== "undefined") document.getElementById("settings-screens")?.scrollTo?.({ top: 0 });
}

/** The registry for the index, from the one schema query Settings uses
 * (read once someone types, kept a minute). */
export function useSettingsIndexSchema(enabled: boolean): SettingsSchema | undefined {
  return useQuery({
    queryKey: SCHEMA_KEY,
    queryFn: async (): Promise<SettingsSchema> => withBrowserValues(await fetchSettingsSchema()),
    staleTime: 60_000,
    enabled,
    retry: false,
  }).data;
}

/** Top box rows for `query`: "Settings → …", each landing on its place. */
export function settingsIndexActions(
  query: string,
  schema: SettingsSchema | null | undefined,
): Array<{ label: string; sub: string; hint?: string; strong: boolean; run(): void }> {
  return searchIndex(query, schema, { limit: 5 }).hits.map((h) => ({
    label: "Settings → " + h.path,
    sub: h.kind === "section" ? "Section" : [h.sub, ...h.chips].filter(Boolean).join(" · "),
    hint: "settings",
    // A section's or a setting's own name, not merely its help or aliases.
    strong: h.score < TIER.help,
    run: () => landOnHit(h),
  }));
}
