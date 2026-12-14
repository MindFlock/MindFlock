/** Folding an orchestrator's workers away in the sidebar.
 *
 * Workers start FOLDED: a parent with workers shows one row — "3 workers",
 * a ▸ that opens them, and a needs-you mark with a count when any of them
 * needs you — and its workers (and theirs, …) leave the rail until you open
 * it. The rail remembers each parent you opened (`mf_familyopen`, this
 * browser's localStorage, like the rail's other folds), so a folded family is
 * simply one that is not in that set.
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

/** THE fold rule: a parent's workers are folded unless the person opened
 * them. */
export function isFamilyFolded(parent: string, opened: ReadonlySet<string>): boolean {
  return !opened.has(parent);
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
  needsYou: ReadonlySet<string>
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

interface FamilyOpenState {
  opened: Set<string>;
  /** Open a folded family, or fold an open one. */
  toggle(parent: string): void;
  /** A renamed session keeps its family open (lib/renameSession). */
  rename(from: string, to: string): void;
}

export const useFamilyOpen = create<FamilyOpenState>((set, get) => ({
  opened: loadOpened(),
  toggle: (parent) => {
    const next = new Set(get().opened);
    if (next.has(parent)) next.delete(parent);
    else next.add(parent);
    saveOpened(next);
    set({ opened: next });
  },
  rename: (from, to) => {
    const cur = get().opened;
    if (!cur.has(from)) return;
    const next = new Set(cur);
    next.delete(from);
    next.add(to);
    saveOpened(next);
    set({ opened: next });
  },
}));
