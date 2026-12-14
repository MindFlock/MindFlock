/** How one device's section of the rail is shaped before it is numbered:
 * what needs you first, the quiet rows folded on a long list, and the same
 * worker fold on every device.
 *
 * The rule over all of it (the pass-1 "must not break"): a session that
 * needs the person is NEVER hidden by a fold — not a folded family, not a
 * folded run group, not a folded device, not the quiet fold. Those rows are
 * lifted out and drawn at the top of their device's section instead.
 *
 * Pure: the Sidebar hands in its entries, the Needs you titles and the
 * person's open/closed choices; numbering (railOrder) reads the result. */

import type { NeedsYouKind } from "../../lib/needsYou";
import { familyMarks, hideFoldedFamilies, isFamilyFolded, type FamilyMark, type FoldEntry } from "../../lib/familyFold";

/** The Needs you kinds that mean "stopped until the person acts" (pass-1
 * common.md): a question or a permission prompt, a route stop waiting on
 * you, a route paused or halted, a plan to approve. Not "ready" (finished
 * work is Ready to check), not "broken" (an offline session is Offline, red,
 * with Restart), not failing checks or behaviors (the bell lists them).
 * A stand-in until lib/needsYou exports the shared selector. */
export const RAIL_NEEDS_KINDS: ReadonlySet<NeedsYouKind> = new Set<NeedsYouKind>([
  "asking",
  "approval",
  "wait_for_me",
  "halted",
  "plan",
]);

export interface PinEntry {
  key: string;
  inst?: { title: string; parent?: string; device?: string; run?: unknown } | undefined;
}

/** The family fold for one device's entries, the same for this device and
 * another one. lib/familyFold folds only this device's rows (a remote row's
 * fold was never drawn); the device field is left out here so a remote
 * orchestrator's workers fold under it exactly like a local one's. */
export function foldFamilies<E extends PinEntry>(
  list: E[],
  opened: ReadonlySet<string>,
  focused: string | null | undefined,
  needs: ReadonlySet<string>
): E[] {
  const plain = list.map((e) => ({ key: e.key, inst: e.inst ? { title: e.inst.title, parent: e.inst.parent } : undefined, e }));
  const kept = hideFoldedFamilies(plain, (p) => isFamilyFolded(p, opened), focused);
  const keep = new Set(kept.map((x) => x.key));
  // A worker that needs you stays on the rail under a folded parent.
  const out = list.filter((e) => keep.has(e.key) || (!!e.inst && needs.has(e.key)));
  return out.length === list.length ? list : out;
}

/** Each parent's family mark for one device's entries (see foldFamilies). */
export function familyMarksOf(
  list: readonly PinEntry[],
  opened: ReadonlySet<string>,
  needs: ReadonlySet<string>
): Map<string, FamilyMark> {
  const plain: FoldEntry[] = list.map((e) => ({
    key: e.key,
    inst: e.inst ? { title: e.inst.title, parent: e.inst.parent } : undefined,
  }));
  return familyMarks(plain, opened, needs);
}

/** Another device's families: each parent's workers on that device, in rail
 * order (lib/agentMessages childrenByParent counts this device's only). */
export function remoteKids<T extends { title: string; parent?: string; device?: string }>(rows: readonly T[]): Map<string, T[]> {
  const byDevice = new Map<string, Set<string>>();
  for (const r of rows) {
    if (!r.device) continue;
    if (!byDevice.has(r.device)) byDevice.set(r.device, new Set());
    byDevice.get(r.device)!.add(r.title);
  }
  const out = new Map<string, T[]>();
  for (const r of rows) {
    const p = r.parent || "";
    if (!r.device || !p || p === r.title || !byDevice.get(r.device)?.has(p)) continue;
    if (!out.has(p)) out.set(p, []);
    out.get(p)!.push(r);
  }
  return out;
}

/** Split a section into the rows that need you (drawn first, in rail order)
 * and the rest (in rail order). */
export function pinNeedsYou<E extends PinEntry>(list: E[], needs: ReadonlySet<string>): { pinned: E[]; rest: E[] } {
  const pinned: E[] = [];
  const rest: E[] = [];
  for (const e of list) (e.inst && needs.has(e.key) ? pinned : rest).push(e);
  return { pinned, rest };
}

/** A section folds its quiet rows from this many rows on. */
export const QUIET_FOLD_MIN_ROWS = 8;
/** …and only when at least this many are quiet (folding one row saves
 * nothing and hides it). */
export const QUIET_FOLD_MIN_QUIET = 3;

/** The quiet fold of a long section: its idle sessions leave the list behind
 * a "+N quiet" line at the section's end. Never a row that needs you, the
 * focused one, a run group's member (its group header counts it), a family
 * (a parent or a worker: the family fold owns those), or a window.
 * `open`: the person opened the fold — the rows stay in place, and the line
 * offers to fold them again. */
export function foldQuiet<E extends PinEntry>(
  list: E[],
  opts: {
    isQuiet(e: E): boolean;
    needs: ReadonlySet<string>;
    focused?: string | null;
    open: boolean;
    /** Titles with workers on the rail. */
    parents: ReadonlySet<string>;
    /** Rows counted toward "long" (the section's whole length). */
    total?: number;
  }
): { list: E[]; quiet: number } {
  const total = opts.total ?? list.length;
  if (total < QUIET_FOLD_MIN_ROWS) return { list, quiet: 0 };
  const foldable = (e: E) =>
    !!e.inst &&
    !opts.needs.has(e.key) &&
    e.key !== opts.focused &&
    !e.inst.run &&
    !e.inst.parent &&
    !opts.parents.has(e.key) &&
    opts.isQuiet(e);
  const quiet = list.filter(foldable);
  if (quiet.length < QUIET_FOLD_MIN_QUIET) return { list, quiet: 0 };
  if (opts.open) return { list, quiet: quiet.length };
  const gone = new Set(quiet.map((e) => e.key));
  return { list: list.filter((e) => !gone.has(e.key)), quiet: quiet.length };
}

/** "+8 quiet" / "Fold 8 quiet". */
export function quietText(n: number, open: boolean): string {
  return open ? "Fold " + n + " quiet" : "+" + n + " quiet";
}

/** A device header's name: "This device" for this one, else its host name
 * with a capital first letter ("Ethans-mac-mini") — never the upper-cased,
 * truncated "ETHANS-MAC-MI…" the header used to draw. */
export function deviceTitle(host: string, self: boolean): string {
  if (self) return "This device";
  const h = String(host || "").trim();
  return h ? h.charAt(0).toUpperCase() + h.slice(1) : "Another device";
}

/** A device header's counts, labelled: "15" and, when any need you,
 * "6 need you" (the attention tone). */
export function deviceCounts(total: number, needs: number): { total: string; needs: string } {
  return { total: String(total), needs: needs > 0 ? needs + (needs === 1 ? " needs you" : " need you") : "" };
}

// --- The quiet fold's open set (this browser, per device section) -----------

export const QUIET_OPEN_KEY = "mf_quietopen";

export function loadQuietOpen(): Set<string> {
  try {
    const raw = typeof localStorage === "undefined" ? null : localStorage.getItem(QUIET_OPEN_KEY);
    const v: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

export function saveQuietOpen(s: ReadonlySet<string>) {
  try {
    localStorage.setItem(QUIET_OPEN_KEY, JSON.stringify([...s]));
  } catch {
    /* storage unavailable */
  }
}
