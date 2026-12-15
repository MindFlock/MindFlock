/** When the Map shows up by itself (the owner, 2026-12-15: "make the map pop
 * up in like a merge situation so it is more natural and doesnt have to be
 * selected"). The Map is off the default pane header (lib/paneHeader); it
 * ARRIVES in a session's header when the situation calls for it, and leaves
 * again when the situation is over. It never takes over: arriving only adds
 * the tab (with a dot and a tooltip saying why) — it never switches the
 * pane's tab, never moves focus, never opens a dialog. A click on it opens
 * the Map already framed on what matters (`focus`, lib/mapEntry MapTarget).
 *
 * The situations, most urgent first. Only those whose signal is on the
 * session's row today are built:
 *  1. merge trouble — the branch's PR cannot merge cleanly (`merge_state`
 *     "dirty"), or a shared branch has commits this session lacks (`behind`);
 *     framed on the session's own changes (the row carries no conflicted
 *     file list);
 *  2. two agents on the same ground — NOT BUILT: the other sessions' edits
 *     (`others`) come only with the Map's own live poll, not on the row;
 *  3. about to ship — NOT BUILT: "could break" is worked out from the Map's
 *     snapshot graph, not on the row;
 *  4. a rule was hit — a Keep out / Only here rule refused an edit since you
 *     last looked at the Map, or files outside the rules changed; framed on
 *     the breaches, the scope or the zones;
 *  5. a plan to approve — the agent's plan names files and waits for Go;
 *     framed on the plan.
 * Plain "has changed files" never brings it: that is what made it a
 * permanent tab. A person who dismisses an arrival (its ✕) does not get it
 * again for that same situation in that session (`key`). Pure, apart from
 * the small dismissed-set store at the end. */

import type { MapTarget } from "./mapEntry";

export type MapSituationKind = "merge" | "rule" | "plan";

export interface MapSituation {
  kind: MapSituationKind;
  /** The same situation keeps the same key: a dismissal is per key. */
  key: string;
  /** The tooltip's reason, after "Map — ". */
  why: string;
  /** Where a click on the arrived tab lands. */
  focus: MapTarget;
}

export interface MapSituationCtx {
  /** A git session (no Map otherwise). */
  git: boolean;
  redzone?: {
    zones?: number;
    breaches?: number;
    last_block_ts?: number | null;
    mode?: string | null;
    plan_pending?: number;
  } | null;
  /** The branch's PR, at the "pr" stage (GitHub's mergeable_state). */
  merge_state?: { number?: number; state?: string } | null;
  shared_branch?: boolean;
  behind?: number;
  /** When this browser last looked at this session's Map (lib/codemapSeen). */
  seenAt: number;
  /** Keys dismissed for this session. */
  dismissed?: ReadonlySet<string> | readonly string[];
}

const plural = (n: number, one: string, many = one + "s") => n + " " + (n === 1 ? one : many);

/** Every situation that holds now, most urgent first (dismissed ones too). */
export function mapSituations(ctx: MapSituationCtx): MapSituation[] {
  if (!ctx.git) return [];
  const out: MapSituation[] = [];
  const ms = ctx.merge_state;
  if (ms && ms.state === "dirty")
    out.push({
      kind: "merge",
      key: "merge:" + (ms.number ?? ""),
      why: "the pull request has conflicts with its base: see what this session changed",
      focus: { section: "changed" },
    });
  else if (ctx.shared_branch && (ctx.behind || 0) > 0)
    out.push({
      kind: "merge",
      key: "behind",
      why: "the shared branch has " + plural(ctx.behind || 0, "commit") + " this session doesn't: see where the work overlaps",
      focus: { section: "changed" },
    });
  const rz = ctx.redzone;
  if (rz) {
    const breaches = rz.breaches || 0;
    const block = rz.last_block_ts || 0;
    if (breaches > 0)
      out.push({
        kind: "rule",
        key: "breach:" + breaches,
        why: plural(breaches, "file") + " outside the rules changed — pushing waits until they are put back",
        focus: { section: "breaches" },
      });
    else if (block > ctx.seenAt)
      out.push({
        kind: "rule",
        key: "block:" + block,
        why: "a rule refused an edit — see the rule and what was tried",
        focus: { section: rz.mode === "green" ? "scope" : "zones" },
      });
    const plan = rz.plan_pending || 0;
    if (plan > 0)
      out.push({
        kind: "plan",
        key: "plan",
        why: "the agent's plan names " + plural(plan, "file") + " — see them before you say Go",
        focus: { section: "plan" },
      });
  }
  return out;
}

/** THE answer every surface reads: the most urgent situation not dismissed,
 * or null (no Map arrives). */
export function mapSituation(ctx: MapSituationCtx): MapSituation | null {
  const gone = new Set(ctx.dismissed || []);
  return mapSituations(ctx).find((s) => !gone.has(s.key)) ?? null;
}

/** The arrived tab's tooltip. */
export function arrivedTitle(s: MapSituation): string {
  return "Map — " + s.why + ". It came by itself and leaves when this is over; × hides it.";
}

// --- Dismissed situations, per session (this browser) ----------------------

const KEY = "mf_map_dismissed";
type Store = Record<string, string[]>;
const listeners = new Set<() => void>();
let cache: Store | null = null;

function read(): Store {
  if (cache) return cache;
  try {
    const raw = typeof localStorage !== "undefined" ? localStorage.getItem(KEY) : null;
    const v = raw ? JSON.parse(raw) : {};
    cache = v && typeof v === "object" && !Array.isArray(v) ? (v as Store) : {};
  } catch {
    cache = {};
  }
  return cache;
}

const EMPTY: readonly string[] = [];

/** The keys dismissed for `title` (a stable array between changes). */
export function dismissedFor(title: string): readonly string[] {
  return read()[title] || EMPTY;
}

/** Hide an arrived Map for this situation in this session. Keeps the last 20
 * keys a session dismissed. */
export function dismissMapSituation(title: string, key: string): void {
  const s = { ...read() };
  const list = (s[title] || []).filter((k) => k !== key);
  list.push(key);
  s[title] = list.slice(-20);
  cache = s;
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* private mode: it still holds for this page */
  }
  listeners.forEach((f) => f());
}

export function subscribeMapDismissed(f: () => void): () => void {
  listeners.add(f);
  return () => listeners.delete(f);
}
