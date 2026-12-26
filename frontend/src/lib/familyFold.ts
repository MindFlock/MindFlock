/** Folding an orchestrator's workers away in the sidebar.
 *
 * A team of four workers or fewer starts OPEN; past four it starts FOLDED
 * (SPEC §5.2.2): the parent shows one row — its team chips, "3 workers", a ▸
 * that opens them, and a needs-you mark with a count when any of them needs
 * you — and its workers (and theirs, …) leave the rail until you open it.
 * The choice is kept per team: the rail remembers each parent you opened
 * (`mf_familyopen`) and each you folded (`mf_familyfolded`), this browser's
 * localStorage like the rail's other folds. A caller that passes no worker
 * count gets the old rule (folded unless opened).
 *
 * The fold is applied to the rail entries BEFORE they are numbered and
 * published as railOrder, the way a folded run group or device is, so Alt+N /
 * Ctrl+Tab can never land on a row that is not drawn.
 *
 * What keeps the fold honest:
 *  - a worker that needs you is counted on its folded parent's row
 *    (`familyMarks`), from the same Needs you list the bell and To-do read —
 *    the fold hides the row, never the request: the bell and To-do still list
 *    the worker itself;
 *  - the focused session is never hidden: focusing a worker from its pane, the
 *    bell or the session finder draws it under its parent rather than leaving
 *    the rail with nothing selected. */

import { create } from "zustand";
import { isPopoutWindow } from "./popout";

export interface FoldEntry {
  key: string;
  inst?: { title: string; parent?: string; device?: string } | undefined;
}

/** `list` without the entries hidden under a folded ancestor. An ancestor
 * counts only while it is itself on this rail (a parent on another device
 * can't fold anything here); cycle-safe. `folded` is a set of parent titles,
 * or a test — `isFamilyFolded` bound to the opened set. */
export function hideFoldedFamilies<E extends FoldEntry>(
  list: E[],
  folded: ReadonlySet<string> | ((parent: string) => boolean),
  keep?: string | null
): E[] {
  const isFolded = typeof folded === "function" ? folded : (t: string) => folded.has(t);
  if (typeof folded !== "function" && !folded.size) return list;
  const parentOf = parentMap(list);
  const onRail = new Set(list.filter((e) => e.inst && !e.inst.device).map((e) => e.inst!.title));
  const hidden = (title: string): boolean => {
    const seen = new Set<string>([title]);
    let p = parentOf.get(title);
    while (p && onRail.has(p) && !seen.has(p)) {
      if (isFolded(p)) return true;
      seen.add(p);
      p = parentOf.get(p);
    }
    return false;
  };
  const out = list.filter((e) => !e.inst || e.inst.device || e.inst.title === keep || !hidden(e.inst.title));
  return out.length === list.length ? list : out;
}

function parentMap(list: readonly FoldEntry[]): Map<string, string> {
  const m = new Map<string, string>();
  for (const e of list) if (e.inst && !e.inst.device && e.inst.parent) m.set(e.inst.title, e.inst.parent);
  return m;
}

/** A team this size or smaller starts open on the rail (SPEC §5.2.2). */
export const OPEN_UP_TO = 4;

/** THE fold rule: the person's choice for this team when there is one
 * (opened, or folded), else open at OPEN_UP_TO workers or fewer and folded
 * past that. Without `workers` (an older caller): folded unless opened. */
export function isFamilyFolded(
  parent: string,
  opened: ReadonlySet<string>,
  workers?: number,
  folded?: ReadonlySet<string>
): boolean {
  if (opened.has(parent)) return false;
  if (workers === undefined) return true;
  if (folded?.has(parent)) return true;
  return workers > OPEN_UP_TO;
}

/** Each parent's direct worker count in `list` (this rail's rows). */
export function workerCounts(list: readonly FoldEntry[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const e of list) {
    const p = e.inst?.parent;
    if (e.inst && p && p !== e.inst.title) out.set(p, (out.get(p) || 0) + 1);
  }
  return out;
}

/** What a parent row says about its family. */
export interface FamilyMark {
  /** Its direct workers on this rail. */
  workers: number;
  /** The rows the fold takes off the rail: every descendant on this rail. */
  hidden: string[];
  /** Those of `hidden` that need you (the bell's list), in rail order. */
  needs: string[];
  folded: boolean;
}

/** Each parent on this rail with its family mark (a parent with no worker on
 * the rail has none). `needsYou` is the set of titles on the Needs you list
 * (lib/needsYou — the bell and To-do read the same rows). The needs-you count
 * covers every descendant, so a grand-worker asking under a folded worker
 * under a folded parent still marks the top row the person can see. Pure. */
export function familyMarks(
  list: readonly FoldEntry[],
  opened: ReadonlySet<string>,
  needsYou: ReadonlySet<string>,
  /** The teams the person folded: given, the size rule applies (open at
   * OPEN_UP_TO or fewer); left out, folded unless opened. */
  foldedSet?: ReadonlySet<string>
): Map<string, FamilyMark> {
  const parentOf = parentMap(list);
  const onRail = new Set(list.filter((e) => e.inst && !e.inst.device).map((e) => e.inst!.title));
  const out = new Map<string, FamilyMark>();
  const markOf = (p: string): FamilyMark => {
    let m = out.get(p);
    if (!m) out.set(p, (m = { workers: 0, hidden: [], needs: [], folded: isFamilyFolded(p, opened) }));
    return m;
  };
  for (const e of list) {
    const t = e.inst && !e.inst.device ? e.inst.title : "";
    const direct = t ? parentOf.get(t) : undefined;
    if (!t || !direct || !onRail.has(direct)) continue;
    markOf(direct).workers += 1;
    const seen = new Set<string>([t]);
    for (let p: string | undefined = direct; p && onRail.has(p) && !seen.has(p); p = parentOf.get(p)) {
      seen.add(p);
      const m = markOf(p);
      m.hidden.push(t);
      if (needsYou.has(t)) m.needs.push(t);
    }
  }
  if (foldedSet) for (const [p, m] of out) m.folded = isFamilyFolded(p, opened, m.workers, foldedSet);
  return out;
}

/** "3 workers" / "1 worker". */
export function workersText(n: number): string {
  return n + (n === 1 ? " worker" : " workers");
}

/** The needs-you mark's words: "1 needs you" / "2 need you". */
export function needsText(n: number): string {
  return n + (n === 1 ? " needs you" : " need you");
}

// --- The opened set (persisted) ---------------------------------------------

/** localStorage key: the parents whose workers are open on the rail. Title
 * keyed — lib/renameSession moves an entry when its session is renamed. */
export const FAMILY_OPEN_KEY = "mf_familyopen";

function loadOpened(): Set<string> {
  try {
    const raw = typeof localStorage === "undefined" ? null : localStorage.getItem(FAMILY_OPEN_KEY);
    const v: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function saveOpened(s: ReadonlySet<string>) {
  // A pop-out window shares this localStorage: it never writes the rail's.
  if (isPopoutWindow()) return;
  try {
    localStorage.setItem(FAMILY_OPEN_KEY, JSON.stringify([...s]));
  } catch {
    /* storage unavailable */
  }
}

/** localStorage key: the parents whose workers the person folded (a team of
 * OPEN_UP_TO or fewer starts open; folding it is kept here). */
export const FAMILY_FOLDED_KEY = "mf_familyfolded";

function loadSet(key: string): Set<string> {
  try {
    const raw = typeof localStorage === "undefined" ? null : localStorage.getItem(key);
    const v: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

function saveSet(key: string, s: ReadonlySet<string>) {
  if (isPopoutWindow()) return;
  try {
    localStorage.setItem(key, JSON.stringify([...s]));
  } catch {
    /* storage unavailable */
  }
}

interface FamilyOpenState {
  opened: Set<string>;
  /** The teams the person folded (see FAMILY_FOLDED_KEY). */
  folded: Set<string>;
  /** Open a folded family, or fold an open one. With `workers` (its direct
   * worker count) the size rule decides which it is now; without, the old
   * rule (folded unless opened). */
  toggle(parent: string, workers?: number): void;
  /** A renamed session keeps its family's fold (lib/renameSession). */
  rename(from: string, to: string): void;
}

export const useFamilyOpen = create<FamilyOpenState>((set, get) => ({
  opened: loadOpened(),
  folded: loadSet(FAMILY_FOLDED_KEY),
  toggle: (parent, workers) => {
    const { opened, folded } = get();
    const nowFolded = isFamilyFolded(parent, opened, workers, folded);
    const o = new Set(opened);
    const f = new Set(folded);
    if (nowFolded) {
      o.add(parent);
      f.delete(parent);
    } else {
      o.delete(parent);
      if (workers !== undefined) f.add(parent);
    }
    saveOpened(o);
    saveSet(FAMILY_FOLDED_KEY, f);
    set({ opened: o, folded: f });
  },
  rename: (from, to) => {
    const { opened, folded } = get();
    if (!opened.has(from) && !folded.has(from)) return;
    const move = (cur: Set<string>) => {
      if (!cur.has(from)) return cur;
      const next = new Set(cur);
      next.delete(from);
      next.add(to);
      return next;
    };
    const o = move(opened);
    const f = move(folded);
    saveOpened(o);
    if (f !== folded) saveSet(FAMILY_FOLDED_KEY, f);
    set({ opened: o, folded: f });
  },
}));
