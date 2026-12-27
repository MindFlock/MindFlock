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

import { familyMarks, hideFoldedFamilies, isFamilyFolded, workerCounts, type FamilyMark, type FoldEntry } from "../../lib/familyFold";
import type { StateTone } from "../../lib/stateWords";
import type { RailSort } from "./order";

// What "needs you" means is lib/needsYou's (`countsAsNeedsYou`,
// `COUNTED_KINDS`): the Sidebar builds the `needs` sets below from it.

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
  needs: ReadonlySet<string>,
  /** The teams the person folded: given, a team of four or fewer starts
   * open (lib/familyFold OPEN_UP_TO). */
  folded?: ReadonlySet<string>
): E[] {
  const plain = list.map((e) => ({ key: e.key, inst: e.inst ? { title: e.inst.title, parent: e.inst.parent } : undefined, e }));
  const counts = folded ? workerCounts(plain) : null;
  const kept = hideFoldedFamilies(plain, (p) => isFamilyFolded(p, opened, counts ? counts.get(p) || 0 : undefined, folded), focused);
  const keep = new Set(kept.map((x) => x.key));
  // A worker that needs you stays on the rail under a folded parent.
  const out = list.filter((e) => keep.has(e.key) || (!!e.inst && needs.has(e.key)));
  return out.length === list.length ? list : out;
}

/** Each parent's family mark for one device's entries (see foldFamilies). */
export function familyMarksOf(
  list: readonly PinEntry[],
  opened: ReadonlySet<string>,
  needs: ReadonlySet<string>,
  folded?: ReadonlySet<string>
): Map<string, FamilyMark> {
  const plain: FoldEntry[] = list.map((e) => ({
    key: e.key,
    inst: e.inst ? { title: e.inst.title, parent: e.inst.parent } : undefined,
  }));
  return familyMarks(plain, opened, needs, folded);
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

/** Which rows that need you are pinned to the top of a section.
 *
 * Needs you first (lib/railSort) and the fleet order (./order, whose own
 * calm set the Sidebar passes): all of them — rising is the point.
 * Manual, By name and By project: only the ones a fold would otherwise HIDE — the whole section is
 * folded (a device header), or the row sits in a folded run group. Every
 * other row keeps its manual place, whatever its state: "Manual must mean
 * manual" (the owner, 2026-12-15: "even with order set to manual i still see
 * the needs you entries moving to the top" — this pin was the mover; it ran
 * in both modes). The never-hidden rule above still holds: the family and
 * quiet folds already keep a row that needs you on the rail in place. */
export function pinsFor(
  mode: RailSort,
  needs: ReadonlySet<string>,
  o: { sectionFolded: boolean; inFoldedGroup: (key: string) => boolean }
): ReadonlySet<string> {
  if (mode === "needs_you" || mode === "fleet" || o.sectionFolded) return needs;
  const out = new Set<string>();
  for (const k of needs) if (o.inFoldedGroup(k)) out.add(k);
  return out;
}

/** Split a section into the rows that need you (drawn first) and the rest
 * (in rail order).
 *
 * A WORKER that needs you rises with its family (pass-2 m4): its parent (and
 * the parent's parent, while they are in this section) is lifted with it and
 * drawn first, the worker nested right under it — so the worker is listed
 * ONCE, inside its family, never as a loose "↳ orchestrator" row at the top
 * while its parent's fold, further down, counts it again. A folded family
 * brings only the asking worker (its quiet siblings stay folded); an open
 * one comes whole — every row of it in `list` — so no sibling is left
 * behind, cut off from its parent. Families keep the rail order of their
 * first row; inside one, a parent precedes its workers. */
export function pinNeedsYou<E extends PinEntry>(list: E[], needs: ReadonlySet<string>): { pinned: E[]; rest: E[] } {
  const byKey = new Map(list.map((e) => [e.key, e] as const));
  const parentOf = (e: E): string => {
    const p = e.inst?.parent || "";
    return p && p !== e.key && byKey.has(p) ? p : "";
  };
  const lift = new Set<string>();
  for (const e of list) {
    if (!e.inst || !needs.has(e.key)) continue;
    lift.add(e.key);
    const seen = new Set<string>([e.key]);
    for (let p = parentOf(e); p && !seen.has(p); p = parentOf(byKey.get(p)!)) {
      seen.add(p);
      lift.add(p);
    }
  }
  if (!lift.size) return { pinned: [], rest: list };
  // The rest of an open family: whatever of a lifted row's descendants the
  // fold left in `list` comes along.
  for (let grew = true; grew; ) {
    grew = false;
    for (const e of list) {
      const p = parentOf(e);
      if (e.inst && p && lift.has(p) && !lift.has(e.key)) {
        lift.add(e.key);
        grew = true;
      }
    }
  }
  // Each lifted row's top lifted ancestor, and the lifted rows under each.
  const topOf = (e: E): string => {
    const seen = new Set<string>([e.key]);
    let at = e;
    for (let p = parentOf(at); p && lift.has(p) && !seen.has(p); p = parentOf(at)) {
      seen.add(p);
      at = byKey.get(p)!;
    }
    return at.key;
  };
  const kidsOf = new Map<string, E[]>();
  const roots: string[] = [];
  for (const e of list) {
    if (!lift.has(e.key)) continue;
    const top = topOf(e);
    if (!roots.includes(top)) roots.push(top);
    const p = parentOf(e);
    if (p && lift.has(p) && e.key !== top) {
      if (!kidsOf.has(p)) kidsOf.set(p, []);
      kidsOf.get(p)!.push(e);
    }
  }
  const pinned: E[] = [];
  const walk = (key: string, seen: Set<string>) => {
    if (seen.has(key)) return;
    seen.add(key);
    pinned.push(byKey.get(key)!);
    for (const k of kidsOf.get(key) || []) walk(k.key, seen);
  };
  const seen = new Set<string>();
  for (const r of roots) walk(r, seen);
  const rest = list.filter((e) => !seen.has(e.key));
  return { pinned, rest };
}

/** A section folds its quiet rows from this many rows on. */
export const QUIET_FOLD_MIN_ROWS = 8;
/** …and only when at least this many are quiet (folding one row saves
 * nothing and hides it). */
export const QUIET_FOLD_MIN_QUIET = 3;

/** A session started this recently is never folded as quiet: you just
 * started it, and "+3 quiet" swallowing the three rows you made is where
 * they went missing (judge 3, daily finding 9). */
export const RECENT_START_MS = 5 * 60_000;

/** Whether `inst` was started less than RECENT_START_MS before `now`
 * (`created_at` in epoch seconds; absent or 0: not known to be recent). */
export function startedRecently(inst: { created_at?: number | null } | undefined, now: number): boolean {
  const at = Number(inst?.created_at || 0);
  return at > 0 && now - at * 1000 < RECENT_START_MS;
}

/** The quiet fold of a long section: its idle sessions leave the list behind
 * a "+N quiet" line at the section's end. Never a row that needs you, the
 * focused one, a run group's member (its group header counts it), a family
 * (a parent or a worker: the family fold owns those), a session started in
 * the last few minutes (`recent`), or a window — and, when `tone` is given,
 * only a row whose chip is in the quiet tone (Idle): an Offline row
 * (failed, red, its action Restart) is never folded away.
 * `open`: the person opened the fold — the rows stay in place, and the line
 * offers to fold them again.
 * `held`: the list holds still (the pointer or the keyboard is in it, or was
 * a moment ago): exactly the rows folded before stay folded — none joins the
 * fold and none leaves it, but a row that now needs you or is focused.
 * `folded` is what folds now, for the next `held`. */
export function foldQuiet<E extends PinEntry>(
  list: E[],
  opts: {
    isQuiet(e: E): boolean;
    /** The row's chip tone (lib/stateWords chipOf): only "quiet" folds. */
    tone?(e: E): StateTone;
    needs: ReadonlySet<string>;
    focused?: string | null;
    open: boolean;
    /** Titles with workers on the rail. */
    parents: ReadonlySet<string>;
    /** Rows counted toward "long" (the section's whole length). */
    total?: number;
    /** Started a few minutes ago (startedRecently): never folds. */
    recent?(e: E): boolean;
    /** The rows folded before, while the list holds still. */
    held?: ReadonlySet<string> | null;
  }
): { list: E[]; quiet: number; folded: ReadonlySet<string> } {
  const total = opts.total ?? list.length;
  let quiet: E[];
  if (opts.held) {
    const held = opts.held;
    quiet = list.filter((e) => held.has(e.key) && !opts.needs.has(e.key) && e.key !== opts.focused);
  } else {
    if (total < QUIET_FOLD_MIN_ROWS) return { list, quiet: 0, folded: new Set() };
    const foldable = (e: E) =>
      !!e.inst &&
      !opts.needs.has(e.key) &&
      e.key !== opts.focused &&
      !e.inst.run &&
      !e.inst.parent &&
      !opts.parents.has(e.key) &&
      !(opts.recent && opts.recent(e)) &&
      (!opts.tone || opts.tone(e) === "quiet") &&
      opts.isQuiet(e);
    quiet = list.filter(foldable);
    if (quiet.length < QUIET_FOLD_MIN_QUIET) return { list, quiet: 0, folded: new Set() };
  }
  const gone = new Set(quiet.map((e) => e.key));
  if (!gone.size) return { list, quiet: 0, folded: gone };
  if (opts.open) return { list, quiet: quiet.length, folded: gone };
  return { list: list.filter((e) => !gone.has(e.key)), quiet: quiet.length, folded: gone };
}

/** A section that held nothing folded (it came in while the list held still). */
export const NONE_FOLDED: ReadonlySet<string> = new Set();

/** "+8 quiet" / "Fold 8 quiet". */
export function quietText(n: number, open: boolean): string {
  return open ? "Fold " + n + " quiet" : "+" + n + " quiet";
}

/** A device header's name: "This device (EthanLaptop2026)" for this one —
 * the headers only show with more than one device, and then "This device"
 * alone doesn't say which machine you are on (owner, 2026-12-14) — else its
 * host name exactly as the device reports it ("ethans-mac-mini"). A hostname
 * is an identifier, never re-cased (the phone draws it the same way), and
 * never the upper-cased, truncated "ETHANS-MAC-MI…" the header used to draw. */
export function deviceTitle(host: string, self: boolean): string {
  if (self) {
    const h = String(host || "").trim();
    return h ? "This computer (" + h + ")" : "This computer";
  }
  return String(host || "").trim() || "Another computer";
}

/** A device header's counts, labelled: "15" and, when any need you,
 * "6 need you" (the attention tone). */
export function deviceCounts(total: number, needs: number): { total: string; needs: string } {
  return { total: String(total), needs: needs > 0 ? needs + (needs === 1 ? " needs you" : " need you") : "" };
}

// --- Another device's needs-you rows, out of sight -------------------------

/** One device section whose needs-you rows the list has scrolled out of
 * sight (pass-2 M11): the line under the list that says so. */
export interface FarNeeds {
  /** The section's key (a device key, or "peer:<device>"). */
  dkey: string;
  /** Its header's name ("ethans-mac-mini"). */
  label: string;
  /** Its needs-you rows that are out of sight, in rail order. */
  titles: string[];
  /** Where they are: below the list's end (the usual case) or above it. */
  where: "above" | "below";
}

/** "1 needs you on ethans-mac-mini" — the line's words, the count first so
 * a narrow rail cuts the host, never the news; `farNeedsTip` names the
 * sessions. */
export function farNeedsText(f: Pick<FarNeeds, "label" | "titles">): string {
  const n = f.titles.length;
  return n + (n === 1 ? " needs you" : " need you") + " on " + f.label;
}

/** The line's tooltip: which sessions, and what a click does. */
export function farNeedsTip(f: Pick<FarNeeds, "label" | "titles">, nameOf: (t: string) => string): string {
  return f.titles.map(nameOf).join(", ") + " on " + f.label + " — out of sight in the list. Click to show.";
}

/** A row's name for that line: its alias, else the title without the
 * "<device>::" prefix another device's rows carry. */
export function farName(title: string, aliases: Readonly<Record<string, string>>): string {
  if (aliases[title]) return aliases[title];
  const at = title.lastIndexOf("::");
  return at >= 0 ? title.slice(at + 2) : title;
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

/** The empty rail's one quiet line (no sessions at all): words, not a second
 * New session button — the main area has that (workspace sweep, pass 2). */
export const RAIL_EMPTY_TEXT = "No sessions yet — New (Alt+N) starts one.";

/** The same line while Recently closed holds something: the way back
 * first ("1 closed: Reopen"), then New. `one` reopens the only closed
 * session; `many` opens Recently closed to pick from. */
export function railEmptyClosedWords(n: number): { lead: string; one: string; many: string; tail: string } {
  return { lead: n + " closed: ", one: "Reopen", many: "Reopen…", tail: "Or New (Alt+N) starts one." };
}
