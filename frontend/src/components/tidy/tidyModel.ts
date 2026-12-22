/** Tidy up — the words and the pure logic of the "Left over" view (the
 * server decides what is left over and what is safe: backend
 * core/leftovers.py; this module only groups, selects and says it). Pure,
 * so the vitest suite pins it (src/__tests__/tidy.test.ts). */

import { relTime } from "../../lib/format";

export type LeftoverKind = "finished" | "ticket_done" | "unmerged" | "pushed_orphan" | "dirty" | "job";
export type LeftoverAction = "close" | "close_keep_branch" | "open";

export interface LeftoverJob {
  id: string;
  command: string;
  state: string;
  reason: string;
  age_s: number | null;
}

export interface Leftover {
  title: string;
  parent: string;
  parent_gone: boolean;
  kind: LeftoverKind;
  action: LeftoverAction;
  safe: boolean;
  intake: boolean;
  reason: string;
  branch: string;
  repo: string;
  folder: string;
  since: number;
  age_s: number;
  asleep: boolean;
  report: { status: string; summary: string } | null;
  held_by: string;
  commits: number;
  jobs: LeftoverJob[];
}

/** A closed or deleted session whose cleaning up failed after its retries
 * (backend core/session_teardown.py): the session is off the list, and
 * something of it is still there. */
export interface FailedTeardown {
  id: string;
  title: string;
  folder: string;
  wipe: boolean;
  /** The step that failed: "agent", "shell", "window" or "state". */
  step: string;
  error: string;
  at: number;
}

export interface LeftoverList {
  items: Leftover[];
  count: number;
  safe: number;
  /** Absent from a server that predates it. */
  teardowns?: FailedTeardown[];
}

/** What the Left over tab counts: the finished sessions and the cleanups
 * that failed. One number for the tab, the top bar and the To-do window. */
export function leftoverCount(list: Pick<LeftoverList, "count" | "teardowns"> | null | undefined): number {
  return (list?.count ?? 0) + (list?.teardowns?.length ?? 0);
}

/** "“name” was deleted" / "was closed": what the person did. */
export function teardownHead(t: Pick<FailedTeardown, "title" | "wipe">, name: string = t.title): string {
  return t.wipe ? `“${name}” was deleted, but not everything was removed` : `“${name}” was closed, but not everything was stopped`;
}

/** What is still there, in plain words, then the reason. */
export function teardownLeft(t: Pick<FailedTeardown, "step" | "error" | "folder">): string {
  const error = String(t.error || "");
  const what =
    t.step === "agent" && t.folder && error.includes(t.folder)
      ? "Its folder is still on disk: " + t.folder + "."
      : t.step === "agent"
        ? "Its agent could not be stopped."
        : t.step === "shell"
          ? "Its terminal could not be stopped."
          : "Some of its saved state could not be cleared.";
  return what + (error ? " Reason: " + error : "");
}

export interface CloseResult {
  closed: { title: string; id: string; kind: LeftoverKind }[];
  refused: Record<string, string>;
  left: Leftover[];
}

/** The To-do dialog target that opens it on the Left over view. */
export const TIDY_TODO_TARGET = "leftovers";

export const KIND_LABEL: Record<LeftoverKind, string> = {
  finished: "finished",
  ticket_done: "ticket done",
  unmerged: "unmerged commits",
  pushed_orphan: "pushed, parent gone",
  dirty: "uncommitted changes",
  job: "background job",
};

export const ACTION_LABEL: Record<LeftoverAction, string> = {
  close: "Safe to close",
  close_keep_branch: "Close, keep branch",
  open: "Needs a look",
};

/** One parent's leftovers. `gone`: the parent session is closed. */
export interface LeftoverGroup {
  parent: string;
  gone: boolean;
  items: Leftover[];
}

/** Grouped by parent, the groups in the order their oldest leftover went
 * quiet (the longest-forgotten pile first); "parent gone" groups after the
 * live ones; inside a group, oldest first. */
export function groupByParent(items: readonly Leftover[]): LeftoverGroup[] {
  const by = new Map<string, LeftoverGroup>();
  for (const it of items) {
    const key = (it.parent_gone ? "gone:" : "live:") + (it.parent || "");
    let g = by.get(key);
    if (!g) {
      g = { parent: it.parent || "", gone: !!it.parent_gone, items: [] };
      by.set(key, g);
    }
    g.items.push(it);
  }
  const groups = Array.from(by.values());
  for (const g of groups) g.items.sort((a, b) => a.since - b.since || a.title.localeCompare(b.title));
  const oldest = (g: LeftoverGroup) => Math.min(...g.items.map((i) => i.since));
  groups.sort((a, b) => Number(a.gone) - Number(b.gone) || oldest(a) - oldest(b) || a.parent.localeCompare(b.parent));
  return groups;
}

export function groupLabel(g: Pick<LeftoverGroup, "parent" | "gone">): string {
  if (!g.parent) return "No parent";
  return g.gone ? `${g.parent} (parent gone)` : `Under ${g.parent}`;
}

/** Can the row be ticked at all? `open` rows (uncommitted changes, a live
 * job) never: nothing with work in its folder closes from here. */
export function tickable(it: Pick<Leftover, "action">): boolean {
  return it.action === "close" || it.action === "close_keep_branch";
}

/** What starts ticked: the rows with nothing to lose, plus the
 * keep-branch ones when `keepBranch` is on. */
export function selectAllSafe(items: readonly Leftover[], keepBranch: boolean): Set<string> {
  return new Set(
    items.filter((i) => i.action === "close" || (keepBranch && i.action === "close_keep_branch")).map((i) => i.title)
  );
}

/** Tick/untick one row (an untickable row never enters the set). */
export function toggle(sel: ReadonlySet<string>, it: Pick<Leftover, "title" | "action">): Set<string> {
  const next = new Set(sel);
  if (next.has(it.title)) next.delete(it.title);
  else if (tickable(it)) next.add(it.title);
  return next;
}

/** The ticked titles still listed and still closable — what the button
 * sends. A row that left the list (closed by itself, or no longer left
 * over) drops out, and so does one that turned into "needs a look". */
export function toClose(items: readonly Leftover[], sel: ReadonlySet<string>): string[] {
  return items.filter((i) => sel.has(i.title) && tickable(i)).map((i) => i.title);
}

/** "Close 3 finished sessions" (the one button). */
export function closeLabel(n: number): string {
  if (n <= 0) return "Close finished sessions";
  return `Close ${n} finished session${n === 1 ? "" : "s"}`;
}

/** The Close button's tooltip: why it is off, or what it does. */
export function closeTitle(n: number, busy = false): string {
  if (busy) return "Closing…";
  if (n <= 0) return "Tick the sessions to close";
  return "Closes the ticked sessions — their folder and branch stay; reopen any from Recently closed";
}

/** "3 can close safely · 2 hold unmerged work · 1 needs a look". */
export function tallyLine(items: readonly Leftover[]): string {
  const safe = items.filter((i) => i.action === "close").length;
  const keep = items.filter((i) => i.action === "close_keep_branch").length;
  const look = items.filter((i) => i.action === "open").length;
  return [
    safe ? `${safe} can close safely` : "",
    keep ? `${keep} hold${keep === 1 ? "s" : ""} unmerged work` : "",
    look ? `${look} need${look === 1 ? "s" : ""} a look` : "",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** "2h" / "3d" / "40m" — how long it has been quiet (lib/format's relTime,
 * the one ladder, bare). */
export function ageText(s: number): string {
  return relTime(0, { suffix: "", now: Math.max(0, s || 0) });
}

/** The line after a close: "Closed 3. Not closed: a (why)". */
export function resultLine(r: CloseResult): string {
  const parts: string[] = [];
  if (r.closed.length) parts.push(`Closed ${r.closed.length} — reopen any from Recently closed.`);
  const refused = Object.entries(r.refused || {});
  if (refused.length) parts.push("Not closed: " + refused.map(([t, why]) => `${t} (${why})`).join("; "));
  if (!parts.length) parts.push("Nothing was closed.");
  return parts.join(" ");
}
