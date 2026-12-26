/** Shared registry + ordering for the movable sidebar sections. The
 * customizable bars (Usage, Tickets, Pull requests, Issues, Assistant, Shared
 * files, Prompts)
 * are draggable; the session list is a fixed anchor (the SESSIONS_KEY
 * sentinel) that bars can be dropped above or below but which never itself
 * moves.
 *
 * Both the sidebar renderer and Customize → Sidebar read from here so the drag
 * order and the checklist order stay in lockstep.
 *
 * The three automation bars are named after the Intake tab each one opens
 * (Tickets, Pull requests, Issues): a bar is that tab's door and quick switch,
 * not a feature with a name of its own. */

export interface BarDef {
  key: string;
  label: string;
}

/** The draggable, hideable bars — also the fallback order for a fresh user. */
export const SIDEBAR_BARS: BarDef[] = [
  { key: "usage", label: "Usage" },
  // The machine's memory, Usage's twin (OverallMemory) — right under it.
  { key: "memory", label: "Memory" },
  { key: "ingestion", label: "Tickets" },
  { key: "pr-review", label: "GitHub PRs" },
  { key: "issue-handling", label: "GitHub issues" },
  // (The Verify bar is gone: Verify is a stop on the route now. A saved order
  // or hidden list that still names "verify" is fine — unknown keys drop.)
  { key: "assistant", label: "Assistant" },
  // Shared files (components/hub): Open and Add, with a calm count of what an
  // agent or the phone added since you last looked. Internal key "hub" — the
  // feature's internal name (/api/hub, hub.json, Alt+H's "hub" action).
  { key: "hub", label: "Shared files" },
  // Saved prompts, one click from any session. Last so a saved order from
  // before it existed meets it right where the defaults put it (see LATE_BARS).
  { key: "prompts", label: "Prompts" },
];

/** Built-in bars added after people already had saved section orders. A
 * saved order that never mentioned one gets it just above the session list
 * (where the defaults put it), not tail-appended below the sessions where
 * nothing suggests it exists — the rule extension bars already follow. */
export const LATE_BARS = new Set(["prompts"]);

/** Built-in bars added later that belong next to another one: an order that
 * never mentioned the key (a saved one, or none at all) gets it directly after
 * the first of its partners that is present (Memory under Usage, wherever the
 * person dragged Usage), not tail-appended. Shared files sits under the To-do
 * bar (an extension, so it may be off), else under the Assistant. */
export const FOLLOWS: Record<string, string[]> = {
  memory: ["usage"],
  hub: ["ext:todo", "assistant"],
};

/** Bars shown out of the box to a brand-new user: only the gauges (which
 * live in the top bar, not the rail). Every Tools bar — Tickets, PRs,
 * Issues, Assistant, Shared files, Prompts and each extension's — starts off
 * for a new install (SPEC §5.2, OD-22): they repeat Incoming, ⋯ More and the
 * top box, and the rail is for sessions. Each is one switch away in
 * Customize → Sidebar. Only applied when the person has never touched that
 * checklist (no persisted hiddenBars): someone updating who chose bars keeps
 * them. Membership only (see `defaultHiddenBars`). */
export const DEFAULT_VISIBLE_BARS = ["usage", "memory"];

/** What 0.24 showed someone who never opened Customize. A home used before
 * 1.0 keeps them (SPEC §5.2, §14.3): nothing of theirs goes away by itself. */
export const BEFORE_1_0_BARS = ["ingestion", "assistant", "hub"];

/** This MindFlock was used before 1.0 (`config.used_before_1_0`, set by the
 * sidebar). Module state for the same reason as the calm extras below. */
let keepsOldBars = false;

/** Set it (see above); returns whether it changed. */
export function setUpdaterBarDefaults(usedBefore: boolean): boolean {
  if (keepsOldBars === usedBefore) return false;
  keepsOldBars = usedBefore;
  return true;
}

/** Bars the calm first hour (lib/calm.ts) adds to the default hidden set —
 * set by the sidebar while the screen is calm, [] after. Module state rather
 * than an argument so every reader of the default (the store at boot, a prefs
 * pull that clears the field) agrees with what the sidebar shows. */
let calmExtra: string[] = [];

/** Set the calm extras (see above); returns whether they changed. */
export function setCalmBarDefaults(keys: string[]): boolean {
  const next = [...new Set(keys)].sort();
  if (next.join("\n") === calmExtra.join("\n")) return false;
  calmExtra = next;
  return true;
}

/** The extension bars installed now (set by the sidebar). A new install
 * starts with every one of them off, like the built-in Tools bars (SPEC
 * §5.2): they join the default hidden set. Module state for the same reason
 * as the calm extras above. */
let extDefaults: string[] = [];

/** Set the installed extension bars (see above); returns whether they changed. */
export function setExtBarDefaults(keys: string[]): boolean {
  const next = [...new Set(keys)].sort();
  if (next.join("\n") === extDefaults.join("\n")) return false;
  extDefaults = next;
  return true;
}

/** Extension bars a user who never chose starts without. The To-do bar's
 * home is the top bar's "To-do N" (the same list): a rail row beside it said
 * the same thing twice, with a different count. One switch away in
 * Customize → Sidebar. */
export const DEFAULT_HIDDEN_EXT_BARS = ["ext:todo"];

/** The gauges: bars that are not the rail's at all — Usage and Memory (with
 * the CPU) live in the TOP BAR's right end (usage/TopGauges), always in
 * sight, so the rail's whole height is sessions and tools. Still one switch
 * each in Customize → Sidebar; their drag order means nothing (the bar
 * shows Usage, then CPU and Mem). */
export const GAUGE_BARS = ["usage", "memory"];

/** The default hidden set for a user who never chose: every bar not in the
 * essentials, plus the calm first hour's extras while it lasts. */
export function defaultHiddenBars(): string[] {
  const visible = new Set([...DEFAULT_VISIBLE_BARS, ...(keepsOldBars ? BEFORE_1_0_BARS : [])]);
  const out = SIDEBAR_BARS.map((b) => b.key).filter((k) => !visible.has(k));
  for (const k of DEFAULT_HIDDEN_EXT_BARS) if (!out.includes(k)) out.push(k);
  for (const k of extDefaults) if (!out.includes(k)) out.push(k);
  for (const k of calmExtra) if (!out.includes(k)) out.push(k);
  return out;
}

/** Sentinel for the session-list block in the section order. Not a bar: it is
 * never draggable and never appears in Customize → Sidebar. */
export const SESSIONS_KEY = "sessions";

/** Full orderable section list, default order: the bars, then the session
 * list. Bars can be reordered among themselves and moved below the sessions. */
export const DEFAULT_SECTION_ORDER: string[] = [
  ...SIDEBAR_BARS.map((b) => b.key),
  SESSIONS_KEY,
];

/** Key prefix for extension-contributed bars ("ext:" + extension id) — the
 * extra keys the resolvers below accept alongside the built-ins. */
export const EXT_BAR_PREFIX = "ext:";

/** Resolve a persisted order into the concrete section sequence: honour the
 * saved order, drop keys we no longer know, and append any section added since
 * the order was saved (including the sessions anchor for older saves).
 *
 * `extraKeys` are the extension bars currently installed. They count as known
 * (a saved order that mentions one keeps its place), but ones the saved order
 * has never seen are inserted immediately BEFORE the sessions anchor rather
 * than appended at the tail: a user with a years-old saved order would
 * otherwise get a brand-new extension's bar below the session list, where
 * nothing suggests it exists. Missing BUILT-IN keys keep the existing
 * tail-append so older saves resolve exactly as they always have. */
export function orderedSections(order: string[], extraKeys: string[] = []): string[] {
  const known = new Set([...DEFAULT_SECTION_ORDER, ...extraKeys]);
  const seen = new Set<string>();
  const out: string[] = [];
  for (const key of order) {
    if (known.has(key) && !seen.has(key)) {
      out.push(key);
      seen.add(key);
    }
  }
  const lateMissing: string[] = [];
  for (const key of DEFAULT_SECTION_ORDER) {
    if (!seen.has(key)) {
      // An empty saved order is "all defaults": nothing is late there.
      if (order.length && LATE_BARS.has(key)) lateMissing.push(key);
      else out.push(key);
      seen.add(key);
    }
  }
  if (lateMissing.length) out.splice(out.indexOf(SESSIONS_KEY), 0, ...lateMissing);
  const missingExtras = extraKeys.filter((key) => {
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  if (missingExtras.length) {
    // The built-in pass above guarantees the anchor is present.
    out.splice(out.indexOf(SESSIONS_KEY), 0, ...missingExtras);
  }
  // Last, once every key has its place: a follower the order never mentioned
  // moves right after its first partner present (FOLLOWS).
  const said = new Set(order);
  for (const [key, partners] of Object.entries(FOLLOWS)) {
    if (said.has(key) || !out.includes(key)) continue;
    const partner = partners.find((p) => p !== key && out.includes(p));
    if (!partner) continue;
    out.splice(out.indexOf(key), 1);
    out.splice(out.indexOf(partner) + 1, 0, key);
  }
  return out;
}

/** The bar defs alone, in section order (drops the sessions anchor) — used by
 * Customize → Sidebar so it mirrors the sidebar's live order. `extraDefs` are
 * the extension bars (key + label), resolved by the same rules as above. */
export function orderedBars(order: string[], extraDefs: BarDef[] = []): BarDef[] {
  const byKey = new Map([...SIDEBAR_BARS, ...extraDefs].map((b) => [b.key, b]));
  return orderedSections(order, extraDefs.map((b) => b.key))
    .map((key) => byKey.get(key))
    .filter((b): b is BarDef => !!b);
}
