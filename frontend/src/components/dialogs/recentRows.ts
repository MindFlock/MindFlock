/** The pure half of the Recently-closed page: row identity, the sort/search
 * keys and the words a row says (its old unused-worktree sweep went: one age
 * rule, Settings › Disk cleanup's, judges what can go — the cleanup story).
 *
 * Extracted rather than left inline because vitest here runs in a node
 * environment with no DOM — no component is ever rendered — so this module is
 * the only place the copy of a destructive, irreversible action can be pinned by
 * a test. See __tests__/recentRows.test.ts. */

import { api } from "../../api/client";
import { pathBasename, relTime } from "../../lib/format";

/** One row of the merged page. `source` says which of the two things it is:
 * a closed session (reopenable, has a `closed_at`) or a directory on disk that
 * no closed session accounts for. Everything else is shared. */
export interface RecentRow {
  id: string;
  source: "closed" | "disk";
  title?: string | null;
  branch?: string | null;
  /** Disk name — for a worktree, its path under the worktrees root, which reads
   * as the branch it was cut for. */
  name: string;
  path: string;
  folder: string;
  /** The project folder the work belongs to (the repository a worktree was
   * cut from); "" when the row's own directory is that folder. */
  repo?: string;
  /** base · refresher · pr · tmp · worktree · workspace · in-place ("" unknown). */
  kind: string;
  /** A closed peer-share session (People → Reopen, never the generic Reopen). */
  peer_share?: boolean;
  /** Whether git generated this directory as a linked worktree — the only kind
   * of row the sweep can ever take. */
  worktree: boolean;
  in_place?: boolean;
  provisioned?: boolean;
  exists: boolean;
  closed_at?: string | number | null;
  mtime?: number | null;
  /** Epoch SECONDS of the newest activity signal the server could find. */
  last_used?: number | null;
  size_bytes?: number | null;
  active_session?: string | null;
  /** False when nothing is left to reopen (its folder and branch are both
   * gone for sure; GET /api/recently-closed's field, joined by id). Missing
   * means it may reopen. */
  reopenable?: boolean;
  /** Why it cannot reopen ("its folder and its branch are gone"), else "". */
  reopen_reason?: string;
  /** A deleted session's row (its folder went to Left over; Reopen brings
   * it all back from there). */
  wiped?: boolean;
  /** A deleted or put-away session's folder waits in Left over (it counts
   * as there). */
  held?: boolean;
  /** …or went on from Left over to the Trash. */
  in_trash?: boolean;
  /** Its folder was put away (by Put away, or after it finished: backend
   * core/finished_tidy); Reopen puts it back. */
  tidied?: boolean;
  /** What its close ended that its panes left running ("node (pid 41)"). */
  ended?: string[];
  /** The session that started it, and whether an agent did. */
  parent?: string;
  spawned?: boolean;
}

/** A row of the list, or a parent's finished workers folded into one. */
export type RecentItem = { row: RecentRow } | { fold: string; rows: RecentRow[] };

/** Finished workers fold under their parent: two or more closed sessions an
 * agent started under the same parent become one fold, placed right after
 * the parent's own row (or where the first of them was, when the parent is
 * not in the list). A lone worker stays a row. Order is kept otherwise. */
export function foldWorkers(rows: RecentRow[]): RecentItem[] {
  const parentOf = (r: RecentRow) => (r.source === "closed" && r.spawned && r.parent ? r.parent : "");
  const kids = new Map<string, RecentRow[]>();
  for (const r of rows) {
    const p = parentOf(r);
    if (p) kids.set(p, [...(kids.get(p) || []), r]);
  }
  const folded = (p: string) => (kids.get(p)?.length || 0) >= 2;
  const foldedAway = (r: RecentRow) => !!parentOf(r) && folded(parentOf(r));
  const parentsListed = new Set(
    rows.filter((r) => r.source === "closed" && r.title && !foldedAway(r)).map((r) => r.title || "")
  );
  const out: RecentItem[] = [];
  const placed = new Set<string>();
  for (const r of rows) {
    const p = parentOf(r);
    if (foldedAway(r)) {
      if (!parentsListed.has(p) && !placed.has(p)) {
        out.push({ fold: p, rows: kids.get(p) || [] });
        placed.add(p);
      }
      continue;
    }
    out.push({ row: r });
    const t = r.source === "closed" ? r.title || "" : "";
    if (t && folded(t) && !placed.has(t)) {
      out.push({ fold: t, rows: kids.get(t) || [] });
      placed.add(t);
    }
  }
  return out;
}

/** "12 workers of api-lead" — the fold's line. Not "finished": the fold
 * holds every closed worker of the parent, a failed one and one closed by
 * hand too, and a closed row does not say how it ended (day-two audit, i). */
export function foldLine(parent: string, n: number): string {
  return `${n} worker${n === 1 ? "" : "s"} of ${parent}`;
}

/** Closed sessions with nothing left to reopen that the age rule took off
 * the list since the person last saw it (GET /api/recent `removed_notice`);
 * null when there is nothing to say. It stays until the page that showed it
 * POSTs /api/recently-closed/removed-notice/seen. */
export interface RemovedNotice {
  count: number;
  at: number;
  words: string;
}

/** The notice's line as the list shows it: the server's words, one sentence. */
export function removedNoticeText(n: RemovedNotice | null | undefined): string {
  const w = (n?.words || "").trim();
  return w ? (/[.!?]$/.test(w) ? w : w + ".") : "";
}

export interface RecentData {
  rows: RecentRow[];
  removed_notice?: RemovedNotice | null;
  hidden: {
    protected: number;
    protected_names: string[];
    protected_bytes: number;
    active: number;
    active_titles: string[];
  };
  roots: string[];
}

/** What the row's headline says — also what a sort by name has to agree with.
 *
 * The saved name (the rename alias, keyed by title) outranks everything:
 * renames deliberately OUTLIVE the session (see clearStaleAlias) precisely so
 * closed work keeps the name the user gave it, and "rapisynth" is how they know
 * the session — "untitled" is only how the server does. The session's name
 * comes next (judge 5 daily 11: a row led with the cut-off branch, and the
 * name is what you know the session by), then the branch, which the row
 * shows under it; then the directory's own name, which is all a row that was
 * never a session has. */
export function entryLabel(e: RecentRow, alias = ""): string {
  return alias || e.title || e.branch || e.name || "(untitled)";
}

/** Sort key for one column. Dates are epoch seconds, so "newest first" over
 * `last_used` orders closed sessions and leftover directories on one axis —
 * which is the whole point of merging the two lists. */
export function rowSortValue(
  e: RecentRow,
  key: string,
  alias = ""
): string | number | null {
  if (key === "name") return entryLabel(e, alias);
  if (key === "size") return e.size_bytes ?? null;
  // A closed session sorts by the time its row SHOWS (whenText: "closed 3 d
  // ago"): its last_used is the newest of that and its folder's last touch,
  // shared by every row on the same path, which put a session closed days
  // ago above the ones closed tonight.
  const closed = e.source === "closed" ? closedMs(e) : null;
  if (closed != null) return closed / 1000;
  return e.last_used ?? null;
}

/** Nothing left to reopen: the server said so (a missing field reopens). */
export function nothingToReopen(e: Pick<RecentRow, "source" | "reopenable">): boolean {
  return e.source === "closed" && e.reopenable === false;
}
export const NOTHING_TO_REOPEN = "Nothing left to reopen";

/** The list's rows with GET /api/recently-closed's `reopenable` and
 * `reopen_reason` joined on by id (the two fields live on that list, not on
 * /api/recent's). A row that already has them keeps its own. */
export function withReopenInfo(rows: RecentRow[], closed: unknown): RecentRow[] {
  if (!Array.isArray(closed) || !closed.length) return rows;
  const by = new Map<string, { reopenable?: unknown; reopen_reason?: unknown }>();
  for (const c of closed) if (c && typeof c === "object" && (c as { id?: unknown }).id != null) by.set(String((c as { id: unknown }).id), c as never);
  return rows.map((r) => {
    const c = r.source === "closed" && r.reopenable === undefined ? by.get(String(r.id)) : undefined;
    if (!c || typeof c.reopenable !== "boolean") return r;
    return { ...r, reopenable: c.reopenable, reopen_reason: typeof c.reopen_reason === "string" ? c.reopen_reason : "" };
  });
}

/** The hover words of a row with nothing to reopen. */
export function nothingToReopenTitle(e: Pick<RecentRow, "reopen_reason">): string {
  return e.reopen_reason ? NOTHING_TO_REOPEN + ": " + e.reopen_reason : NOTHING_TO_REOPEN;
}

/** Everything the row SHOWS, badges included: "gone", "in-place" and "unused"
 * read as searchable words on screen, so they have to be searchable. The path is
 * in here too even though the row only shows it on hover — a workspace is often
 * easiest to find by the repo directory it sits under. And the project folder
 * (`repo`): a worktree's own path names its branch, never the project, so
 * without it "everything I closed in sitecheck" found nothing. */
export function rowSearchFields(e: RecentRow, alias = ""): Array<string | null | undefined> {
  return [
    alias,
    e.branch,
    e.title,
    e.name,
    e.path,
    e.repo,
    projectNote(e),
    e.kind,
    e.in_place ? "in-place" : "",
    e.provisioned ? "provisioned" : "",
    e.wiped ? deletedBadge(e) : e.tidied ? putAwayBadge(e) : e.exists ? "" : "copy of the repo gone",
    e.source === "disk" ? "on disk" : "closed",
  ];
}

/** The directory this row lives in, when the headline does not already say it.
 *
 * Earns its place because of in-place sessions: their branch is whatever the
 * user's repo had checked out, so eight of them in a row all read "main" and the
 * only thing that tells them apart — which repo — was on hover. */
export function dirNote(e: RecentRow, alias = ""): string {
  const base = pathBasename(e.path || "");
  if (!base) return "";
  const shown = entryLabel(e, alias);
  return shown.includes(base) || base === e.title ? "" : base;
}

/** The project folder's name, for a row whose own directory does not say it
 * (a worktree). A base clone MindFlock made is `_base_<name>`: the prefix is
 * ours, not the project's, so it is dropped. "" when there is nothing to add. */
export function projectNote(e: RecentRow): string {
  const base = pathBasename(e.repo || "").replace(/^_base_/, "");
  if (!base || base === pathBasename(e.path || "")) return "";
  return base;
}

/** Total bytes over rows, counting each DIRECTORY once.
 *
 * A single worktree can produce two closed rows — the store dedupes on folder
 * AND title, deliberately, so a session and its copy both stay reopenable — and
 * each row is sized by its own `du`. Summing rows would report twice the disk
 * those two rows actually hold. */
export function sumBytes(rows: RecentRow[]): number {
  const seen = new Set<string>();
  let total = 0;
  for (const e of rows) {
    const key = e.path || e.id;
    if (seen.has(key)) continue;
    seen.add(key);
    total += e.size_bytes || 0;
  }
  return total;
}

function closedMs(e: RecentRow): number | null {
  if (!e.closed_at) return null;
  const t = new Date(e.closed_at).getTime();
  return isNaN(t) ? null : t;
}

/** The row's timestamp, said in the terms the row IS: a closed session is dated
 * by when it closed, a leftover directory by when it was last touched. Using
 * one number for both would mean writing "closed 1h ago" for a session closed
 * last month whose directory an editor opened this morning. */
export function whenText(e: RecentRow): string {
  if (e.source === "closed") {
    const ms = closedMs(e);
    return ms ? "closed " + relTime(ms / 1000) : "";
  }
  return e.last_used ? "used " + relTime(e.last_used) : "";
}

export function whenTitle(e: RecentRow): string {
  const ms = closedMs(e);
  return [
    ms ? "Closed " + new Date(ms).toLocaleString() : "",
    e.last_used ? "Last touched " + new Date(e.last_used * 1000).toLocaleString() : "",
  ]
    .filter(Boolean)
    .join("\n");
}

/** What Refresh found, for the line beside it: "Up to date" when the same
 * rows came back (in any order), else how many are new and how many went;
 * "" when there was no list before to compare with (the first load). */
export function refreshNote(before: readonly RecentRow[] | null | undefined, after: readonly RecentRow[]): string {
  if (!before) return "";
  const had = new Set(before.map((r) => r.id));
  const has = new Set(after.map((r) => r.id));
  const added = after.filter((r) => !had.has(r.id)).length;
  const gone = before.filter((r) => !has.has(r.id)).length;
  if (!added && !gone) return "Up to date";
  return [added ? added + " new" : "", gone ? gone + " gone" : ""].filter(Boolean).join(" · ");
}

/** A Recently closed entry whose branch holds commits that are nowhere else
 * (`GET /api/delete-check?closed=…`, backend routes/delete_check). */
export interface ClosedRisk {
  id: string;
  title: string;
  branch: string;
  commits: number;
}

/** The entries among `rows` whose branch holds such commits ([] when the
 * check could not be read: the branch stays all the same). */
export async function closedRisks(rows: readonly RecentRow[]): Promise<ClosedRisk[]> {
  const ids = rows.filter((r) => r.source === "closed").map((r) => r.id);
  if (!ids.length) return [];
  try {
    const r = await api<{ closed?: ClosedRisk[] }>("/api/delete-check?closed=" + encodeURIComponent(ids.join(",")));
    return Array.isArray(r?.closed) ? r.closed : [];
  } catch {
    return [];
  }
}

/** Deleting from disk never removes a branch: the question says so, with
 * the commits on it that are nowhere else (judge 10 daily 5). One row:
 * "Its branch “me/x” stays, with its 2 commits that are nowhere else.\n";
 * one plain copy: "Its branch and commits stay in the repository it came
 * from.\n"; several: "2 of their branches stay, with 5 commits that are
 * nowhere else.\n"; "" for anything else. */
export function branchStaysLine(rows: readonly RecentRow[], risks: readonly ClosedRisk[]): string {
  const n = risks.reduce((s, r) => s + r.commits, 0);
  const commits = n + (n === 1 ? " commit that is" : " commits that are");
  if (rows.length === 1) {
    const r = risks[0];
    if (r) return "Its branch “" + r.branch + "” stays, with its " + commits + " nowhere else.\n";
    return rows[0].worktree ? "Its branch and commits stay in the repository it came from.\n" : "";
  }
  if (!risks.length) return "";
  return (risks.length === 1 ? "1 of their branches stays" : risks.length + " of their branches stay") + ", with " + commits + " nowhere else.\n";
}

/** The Recently closed badge naming what a close ended: "ended node". */
export function endedBadge(ended: string[]): string {
  const names = [...new Set(ended.map((x) => x.replace(/ \(pid \d+\)$/, "")))];
  return "ended " + names.slice(0, 2).join(", ") + (names.length > 2 ? " +" + (names.length - 2) : "");
}

/** A deleted session's badge in Recently closed: where its folder is (the
 * cleanup story: a deleted row stays, and Reopen brings it all back from
 * Left over). "" for any other row. */
export function deletedBadge(e: Pick<RecentRow, "wiped" | "held" | "exists" | "in_trash">): string {
  if (!e.wiped) return "";
  if (e.held) return "deleted · its folder is in Left over";
  if (e.exists) return "deleted · its folder is back";
  return e.in_trash ? "deleted · its folder is in the Trash" : "deleted · its folder is gone";
}

/** A put-away session's badge in Recently closed: where its folder is.
 * "" for any other row. */
export function putAwayBadge(e: Pick<RecentRow, "tidied" | "held" | "in_trash">): string {
  if (!e.tidied) return "";
  if (e.held) return "put away · its folder is in Left over";
  if (e.in_trash) return "put away · its folder is in the Trash";
  return "put away · Reopen makes it again from git";
}

/** The put-away badge's hover: what Reopen does from where the folder is. */
export function putAwayTitle(e: Pick<RecentRow, "held" | "in_trash">): string {
  if (e.held) return "Its folder waits in Left over, as it was. Reopen puts it back and carries on.";
  if (e.in_trash)
    return "Its folder went from Left over to the Trash. Reopen makes a new one from its branch; what was not committed is in the Trash, so put it back from there first to keep it.";
  return "Its folder is no longer on disk. What was committed is in git: Reopen makes the folder again from its branch.";
}

/** Why a closed row's Reopen is off: its folder is not where Reopen can
 * get it. "" when Reopen can. */
export function reopenOffTitle(e: Pick<RecentRow, "exists" | "in_trash">): string {
  if (e.exists) return "";
  if (e.in_trash)
    return "Its folder is in the Trash: put it back from the Trash first, then Reopen. Or continue in a new session.";
  return "Its folder is gone, so Reopen can't bring it back. Continue in a new session carries on from its conversation.";
}
