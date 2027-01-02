import { humanSize } from "../../lib/format";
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
  /** Closed sessions whose folder stays only for unfinished work
   * (backend core/kept_work.py). */
  kept_work?: KeptWork[];
  /** What a closed session left running that wasn't its own to end
   * (backend core/session_reap.py judge). */
  left_running?: LeftRunning[];
  /** Expired branch pins kept: the only copy of an agent's commits. */
  pins_kept?: PinKept[];
  /** Closed sessions' folders that can go, judged in the background and
   * never removed without a press (backend finished_tidy_driver.ready). */
  ready?: ReadyList;
  /** Folders in MindFlock's holding folder (backend core/holding.py):
   * moved whole by a Remove, Put it away, Clear or Delete, never deleted in
   * place. Put back brings one back; Move to Trash moves one into the
   * system's Trash (MindFlock deletes nothing). */
  held?: HeldList;
}

/** A folder in the holding folder, exactly as it was when it went. */
export interface HeldFolder {
  /** The holding folder's id (what Put back and Move to Trash send). */
  id: string;
  title: string;
  /** Where it was, and where Put back puts it. */
  path: string;
  branch: string;
  bytes: number;
  /** When it went (epoch s). */
  at: number;
  /** Who moved it, in a few words ("You pressed Remove"). */
  why: string;
  /** Where it is now, in the holding folder. */
  folder?: string;
  /** Move to Trash can be offered: a Trash is on its own disk. */
  trash?: boolean;
  /** Else why not, and where the folder is ("" when it can). */
  trash_words?: string;
  state?: string;
  /** Where its commits are, always said (judge 14): "A whole clone:
   * commits never pushed exist only in it", or "Its commits stay in the
   * <repo name> repository". */
  commits?: string;
  /** It is (or holds) a whole clone: its unpushed commits leave with it
   * when the Trash is emptied. */
  clone?: boolean;
  /** The Recently closed row that still names this folder, whose Reopen a
   * Move to Trash takes it from (null when there is none). */
  reopen?: { id: string; title: string } | null;
}

/** A folder MindFlock moved to the Trash and no longer sees where it put
 * it (backend holding.lost, judge 14): emptied, moved or unreadable — it
 * can't tell which, so the row stays until Forget it. */
export interface LostFolder {
  id: string;
  /** What the row and Forget it name (sent back as ``seen``). */
  name: string;
  title: string;
  path: string;
  /** "w1: no longer where MindFlock put it in the Trash (emptied, moved or
   * can't be read)". */
  words: string;
  /** The repository its commits and what was staged stay in (Forget's
   * dialog names it: judge 15, X2); "" when it names none. */
  repo?: string;
  /** What this computer calls its Trash ("Trash", "Recycle Bin"). */
  bin?: string;
}

/** A folder in the holding folder with no record (backend holding.strays,
 * judge 15): one put back there from the Trash after its row was
 * forgotten. Move to Trash is its only button. */
export interface StrayFolder {
  /** "<record id>/<name>". */
  id: string;
  /** What the row and the dialog name (sent back as ``seen``). */
  name: string;
  folder: string;
  bytes: number;
  /** "w1: a folder without its git record". */
  words: string;
}

/** A ref MindFlock keeps (backend holding.kept_pins): a pin of a folder
 * that went back or to the Trash while its commit was on no branch, or the
 * work a Rewind or a PR refresh kept before it overwrote a checkout. */
export interface KeptPin {
  ref: string;
  repo: string;
  sha: string;
  /** Where the folder went back to. */
  path: string;
  title?: string;
  /** Commits only this pin holds now (-1: MindFlock can't tell). */
  only: number;
  /** Why it is kept, in words ("w1 went to the Trash; its commit …"). */
  why?: string;
  /** That in words. */
  words: string;
  /** A group (judge 15, X4): every pin one held record left, one row and
   * one Drop; ``members`` are its single rows. */
  group?: string;
  members?: KeptPin[];
  count?: number;
  /** The subject of the group's newest commit (its Drop names it). */
  newest?: string;
}

/** git's note of a worktree that went to the Trash, kept because it holds
 * its submodules' repositories (backend holding.kept_notes, judge 13). */
export interface KeptNote {
  /** The note's folder (in the main repository's .git/worktrees). */
  admin: string;
  /** The worktree's name, as the Drop dialog names it. */
  name: string;
  path?: string;
  bytes: number;
  /** "History of w1's submodules, 12.0 MB". */
  words: string;
}

export interface HeldList {
  items: HeldFolder[];
  count: number;
  bytes: number;
  kept_pins?: KeptPin[];
  kept_notes?: KeptNote[];
  lost?: LostFolder[];
  strays?: StrayFolder[];
}

export interface ForgetResult {
  forgot: string[];
  kept: Record<string, string>;
}

/** What Forget it does, said on the row's title (judge 14). */
export const FORGET_TITLE =
  "Forget it: its commits are kept first, with what was staged (under Commits kept), then MindFlock stops looking for it";

/** Forget it's dialog: what it costs, in plain words, before the press
 * (judge 15, X2). git's note is left to git: the folder stops being a git
 * checkout at git's own next clean-up of its worktrees. */
export function forgetBody(f: Pick<LostFolder, "repo"> & Partial<Pick<LostFolder, "bin">>): string {
  return `If this folder still exists (in the ${f.bin || "Trash"}, or moved somewhere), it stops being a git checkout when git next cleans up its worktrees (git worktree prune, or a git gc after 3 months). Its files stay as they are. Its commits and what was staged stay in ${repoWords(f.repo)}, under Commits kept.`;
}

/** A repository as a line names it: "the acme-api repository", by its
 * folder's name (a bare one's ".git" left off), never its full path. */
export function repoWords(repo?: string): string {
  const parts = (repo || "").replace(/[\\/]+$/, "").split(/[\\/]/);
  let name = parts.pop() || "";
  if (name === ".git") name = parts.pop() || "";
  return name ? `the ${name} repository` : "its repository";
}

/** Forget it's question: the session's name, not the folder's. */
export function forgetTitle(f: Pick<LostFolder, "name"> & Partial<Pick<LostFolder, "title">>): string {
  return "Forget " + (f.title || f.name) + "?";
}

/** Forget all's dialog: the same, for every row. */
export function forgetAllBody(rows: (Pick<LostFolder, "repo"> & Partial<Pick<LostFolder, "bin">>)[]): string {
  const repos = Array.from(new Set(rows.map((r) => r.repo || "").filter(Boolean)));
  const where = repos.length === 1 ? repoWords(repos[0]) : "their repositories";
  const bin = rows.find((r) => r.bin)?.bin || "Trash";
  return `If these ${rows.length} folders still exist (in the ${bin}, or moved somewhere), they stop being git checkouts when git next cleans up its worktrees (git worktree prune, or a git gc after 3 months). Their files stay as they are. Their commits and what was staged stay in ${where}, under Commits kept.`;
}

/** A stray folder's Move to Trash dialog. */
export function strayBody(_f?: Pick<StrayFolder, "bytes">): string {
  return "Moves it to the Trash. MindFlock has no record of it, so it can't be put back from here. It leaves your disk when you empty the Trash.";
}

/** A Commits kept group's Drop dialog (judge 15, X4): the count and the
 * newest commit's subject. */
export function dropGroupBody(p: Pick<KeptPin, "only" | "newest" | "count">): string {
  const newest = p.newest ? `, the newest “${p.newest}”` : "";
  if (p.only > 0)
    return `Only the pins are deleted now. ${p.only === 1 ? "1 commit" : p.only + " commits"} only they hold${newest}, ${p.only === 1 ? "goes" : "go"} when git next cleans up (git gc). Nothing else is touched.`;
  const pins = p.count ? `${p.count} pins` : "pins";
  return `A local branch, a tag or another kept pin has these commits too${newest}: only the ${pins} are deleted.`;
}

export interface PutBackResult {
  /** `shown`: the path as every surface says it (the server's, "~/…");
   * `start`: its session was deleted; `reopen`: the Recently closed row that
   * names the folder (Reopen brings its agent back too), null when there is
   * none. All absent from a server that predates them. */
  back: {
    id: string;
    path: string;
    note: string;
    title: string;
    shown?: string;
    start?: boolean;
    reopen?: { id: string; title: string } | null;
  }[];
  kept: Record<string, string>;
}

/** The sentence about programs MindFlock didn't start in a folder that is
 * about to move (judge 17, Z2): they are named, never ended. */
export function othersText(names: string[]): string {
  return "Also in use by programs MindFlock didn't start: " + names.join(", ") + ". They keep running; the folder moves under them.";
}

/** The result line's one button after a deleted session's folder came
 * back: a new session in that folder, on its branch. */
export const START_HERE = "Start a session here";

/** The Recently closed row a Put back's one folder still has (one folder
 * only: several get no button), or null. The cleanup story: after Put back,
 * Reopen when the row exists, Start a session here only when it does not. */
export function reopenHere(r: PutBackResult): { id: string; title: string } | null {
  if (r.back.length !== 1) return null;
  const ro = r.back[0].reopen;
  return ro && ro.id ? { id: ro.id, title: ro.title } : null;
}

/** The folder Put back returned whose session was deleted and is no longer
 * in Recently closed (one folder only: several get no button), or null. */
export function startHere(r: PutBackResult): { path: string; title: string } | null {
  if (r.back.length !== 1 || !r.back[0].start || !r.back[0].path || reopenHere(r)) return null;
  return { path: r.back[0].path, title: r.back[0].title };
}

export interface EmptyResult {
  emptied: { id: string; bytes: number }[];
  kept: Record<string, string>;
  bytes: number;
}

/** The held group's one button: "Move all to Trash · 4.2 GB". */
export function emptyAllLabel(bytes: number): string {
  return "Move all to Trash" + (bytes ? " · " + humanSize(bytes) : "");
}

/** One held row's line: who moved it, and, when no Trash is on its disk,
 * why it can't go there and where it is. */
export function heldLine(h: Pick<HeldFolder, "why" | "trash" | "trash_words"> & Partial<Pick<HeldFolder, "commits">>): string {
  return h.why + "." + (h.commits ? " " + h.commits + "." : "") + (h.trash === false && h.trash_words ? " " + h.trash_words + "." : "");
}

/** A kept pin's row: whose folder, and what a Drop takes. */
export function keptPinLine(p: Pick<KeptPin, "title" | "path" | "words" | "why">): string {
  const name = p.title || p.path.split("/").filter(Boolean).pop() || p.path;
  const why = p.why || `${name} went back, but its commit was on no branch, so MindFlock still keeps it`;
  return `${why}. ${p.words}.`;
}

/** The Drop dialog of a kept pin: only the pin is deleted; git deletes a
 * commit nothing else holds at its own next clean-up (judge 12). */
export function dropPinBody(p: Pick<KeptPin, "only" | "sha">): string {
  const sha = p.sha.slice(0, 9);
  if (p.only > 0)
    return `Only the pin is deleted now. ${p.only === 1 ? "1 commit" : p.only + " commits"} only it holds (${sha}) ${p.only === 1 ? "goes" : "go"} when git next cleans up (git gc). Nothing else is touched.`;
  return `A local branch, a tag or another kept pin has its commit (${sha}) too: only the pin is deleted.`;
}

/** The Drop dialog of a kept worktree note: it names the worktree, and
 * says its submodules' history goes for good (judge 13). */
export function dropNoteBody(n: Pick<KeptNote, "name">): string {
  return `Deletes the history of ${n.name}'s submodules that git kept in the repository after ${n.name} went to the Trash: commits in them that were never pushed are lost. Nothing else is touched.`;
}

/** The Move to Trash dialog of one held folder (judge 12: MindFlock
 * never deletes it; the person's own Trash does, when they empty it). */
export function emptyBody(h?: Partial<Pick<HeldFolder, "bytes" | "clone" | "commits" | "reopen">>): string {
  return emptyBodyOf(h) + reopenLost(h?.reopen ? [h.reopen] : []);
}

/** What a Move to Trash ends: Reopen of a closed session whose folder this
 * is can no longer bring the folder back ("" when no such session). */
export function reopenLost(rows: { title: string }[]): string {
  if (!rows.length) return "";
  if (rows.length === 1)
    return ` Reopen of ${rows[0].title} can no longer bring its folder back unless you put it back from the Trash first.`;
  return ` Reopen can no longer bring the folders of ${rows.length} closed sessions back unless you put them back from the Trash first.`;
}

function emptyBodyOf(h?: Partial<Pick<HeldFolder, "bytes" | "clone" | "commits">>): string {
  if (h?.clone && h.commits?.startsWith("May hold"))
    // Judge 16: the search didn't see all of it, so it says no more than that.
    return "Moves it to the Trash. It may hold a whole clone (not all of it was searched): commits never pushed could exist only in it, and would leave with it when you empty the Trash.";
  if (h?.clone && h.commits?.startsWith("Holds"))
    return "Moves it to the Trash. It h" + h.commits.slice(1).replace(/: commits never pushed exist only in it$/, "") + ": commits in it that were never pushed exist only there, and leave with it when you empty the Trash.";
  if (h?.clone)
    return "Moves it to the Trash. It is a whole clone: commits in it that were never pushed exist only in it, and leave with it when you empty the Trash.";
  return "Moves it to the Trash. It leaves your disk when you empty the Trash.";
}

/** The Move all to Trash dialog: the folders that can go, and those that
 * stay because no Trash is on their disk. */
export function emptyAllBody(items: (Pick<HeldFolder, "trash" | "bytes"> & Partial<Pick<HeldFolder, "reopen">>)[], _bytes?: number): string {
  const go = items.filter((h) => h.trash !== false);
  const stay = items.length - go.length;
  const size = go.reduce((n, h) => n + (h.bytes || 0), 0);
  return (
    (go.length === 1 ? "Moves it" : "Moves them") +
    ` to the Trash${size ? " (" + humanSize(size) + ")" : ""}. ` +
    (go.length === 1 ? "It leaves" : "They leave") +
    " your disk when you empty the Trash." +
    reopenLost(go.flatMap((h) => (h.reopen ? [h.reopen] : []))) +
    (stay ? ` ${stay === 1 ? "1 folder stays" : stay + " folders stay"}: no Trash is on its disk.` : "")
  );
}

/** The rows the dialog listed, sent with Move to Trash: the server moves
 * only those (a row no dialog showed is never moved). */
export function seenOf(items: Pick<HeldFolder, "id" | "trash">[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const h of items) if (h.trash !== false) out[h.id] = 0;
  return out;
}

/** A folder's path as a line says it: the home folder as ~, and a long one
 * cut in the middle (the start says where, the end names it). Windows: any
 * drive's Users folder, either slash, any case ("c:/users/sam/w" is ~/w);
 * a folder on another drive keeps its letter ("D:\\work\\w"), and the shared
 * profiles (Public, Default) are nobody's home. */
export function shownPath(path: string, max = 56): string {
  const p = path.replace(/^(\/Users\/[^/]+|\/home\/[^/]+|[A-Za-z]:[\\/]Users[\\/](?!(?:Public|Default|Default User|All Users)(?:[\\/]|$))[^\\/]+)(?=[/\\]|$)/i, "~");
  if (p.length <= max) return p;
  const keep = max - 1;
  const head = Math.ceil(keep * 0.4);
  return p.slice(0, head) + "\u2026" + p.slice(p.length - (keep - head));
}

/** What a Put back did, in one line: one folder says where it is now (its
 * session may be gone, so "where it was" names no place to look). */
export function putBackLine(r: PutBackResult, name: (id: string) => string = (id) => id): string {
  const parts: string[] = [];
  if (r.back.length === 1) parts.push(r.back[0].path ? `${name(r.back[0].id)} is back in ${shownPath(r.back[0].shown || r.back[0].path)}.` : `${name(r.back[0].id)} is back where it was.`);
  else if (r.back.length) parts.push(`${r.back.length} folders are back where they were.`);
  for (const b of r.back) if (b.note) parts.push(b.note);
  if (startHere(r)) parts.push("Its session is no longer in Recently closed.");
  const kept = Object.entries(r.kept);
  if (kept.length) parts.push(`${name(kept[0][0])} stays put away: ${kept[0][1]}.`);
  return parts.join(" ");
}

/** What a Move to Trash did, in one line: one folder by its name, several
 * counted. */
export function emptiedLine(r: EmptyResult, name?: (id: string) => string): string {
  const n = r.emptied.length;
  const parts: string[] = [];
  if (n)
    parts.push(
      `Moved ${n === 1 ? (name ? name(r.emptied[0].id) : "1 folder") : n + " folders"} to the Trash` +
        (r.bytes ? ` (${humanSize(r.bytes)})` : "") +
        `. ${n === 1 ? "It leaves" : "They leave"} your disk when you empty the Trash.`,
    );
  const kept = Object.entries(r.kept);
  if (kept.length) parts.push(`${kept.length} not moved: ${kept[0][1]}.`);
  return parts.join(" ");
}

/** A closed session's folder that can lose nothing: its size and why. */
export interface ReadyFolder {
  /** The Recently closed entry's id (what Remove sends). */
  id: string;
  title: string;
  path: string;
  branch: string;
  bytes: number;
  /** Why it is safe, in one line. */
  why: string;
}

export interface ReadyList {
  /** Absent until the first judgement is in. */
  items?: ReadyFolder[];
  bytes?: number;
  count?: number;
  at?: number;
  /** A judgement is being made now. */
  judging?: boolean;
}

export interface RemoveResult {
  removed: { id: string; title: string; bytes: number }[];
  kept: Record<string, string>;
  bytes: number;
}

/** "3 closed sessions' folders can go, 4.2 GB in all" (the section head). */
export function readyHead(n: number, bytes: number): string {
  const what = n === 1 ? "1 closed session's folder can go" : `${n} closed sessions' folders can go`;
  return bytes ? `${what}, ${humanSize(bytes)} in all` : what;
}

/** The one button for every row: "Put away all that are safe · 4.2 GB". Not
 * "frees": they move to Put away on the same disk. */
export function removeAllLabel(bytes: number): string {
  return "Put away all that are safe" + (bytes ? " · " + humanSize(bytes) : "");
}

/** What a Remove did, in one line. */
export function removedLine(r: RemoveResult, name: (id: string) => string = (id) => id): string {
  const parts: string[] = [];
  if (r.removed.length)
    parts.push(
      `Moved ${r.removed.length === 1 ? "1 folder" : r.removed.length + " folders"}` +
        (r.bytes ? ` (${humanSize(r.bytes)})` : "") +
        " to Put away, as they were. Put back brings any of them back; Move to Trash sends them to your Trash.",
    );
  const kept = Object.entries(r.kept);
  if (kept.length === 1) parts.push(`${name(kept[0][0])} stays: ${kept[0][1]}.`);
  else if (kept.length) parts.push(`${kept.length} stay, each no longer safe: open the list again to see why.`);
  return parts.join(" ");
}

export interface LeftRunning {
  title: string;
  pid: number;
  /** Its start time (epoch s): End it ends only that very process. */
  start?: number;
  command: string;
  cwd: string;
  why: string;
  /** What it listens on ("port 8000"); absent or [] when nothing. */
  serves?: string[];
}

export interface PinKept {
  repo: string;
  ref: string;
  why: string;
}

/** "python3 from “x” is still running on port 8000. …" — or, serving
 * nothing, "node (pid 41) from “x” is still running: <why>. …". */
export function leftRunningLine(r: LeftRunning, name: string): string {
  const what = r.command || "A program";
  if (r.serves && r.serves.length > 0)
    return `${what} from “${name}” is still running on ${r.serves.join(", ")}. MindFlock never ends a program that serves a port by itself.`;
  return `${what} (pid ${r.pid}) from “${name}” is still running: ${r.why}. MindFlock left it for you.`;
}

/** The kept pin, by its repository's folder name and branch. */
export function pinKeptLine(p: PinKept): string {
  const repo = p.repo.split("/").filter(Boolean).pop() || p.repo;
  const branch = p.ref.split("/").slice(4).join("/") || p.ref;
  return `${branch} in ${repo}: kept, because ${p.why}. It stays until you delete it (git update-ref -d ${p.ref}).`;
}

/** A closed session whose folder stays because of changes nobody saved. */
export interface KeptWork {
  /** The Recently closed entry's id (Open reopens it). */
  id: string;
  title: string;
  folder: string;
  branch: string;
  changed: number;
  untracked: number;
  /** A few of the file names. */
  files: string[];
  closed_at: number;
  /** Its folder went with this work pinned (Reopen lays it back). */
  saved?: boolean;
  /** Kept only for large files git doesn't track, said with their size. */
  ignored?: string;
  /** The one reason the tidy kept its folder (backend finished_tidy). */
  why?: string;
  /** The folder's size as Disk cleanup last measured it. */
  bytes?: number | null;
  /** Kept copies a Reopen couldn't put back (only Delete removes them). */
  copy?: boolean;
}

/** "“x” was closed with work nobody saved". */
export function keptHead(name: string): string {
  return `“${name}” was closed with work nobody saved`;
}

/** What is there, the files, and that it stays until the person chooses. */
export function keptLeft(
  k: Pick<KeptWork, "changed" | "untracked" | "files" | "saved" | "ignored" | "bytes" | "why" | "copy">,
): string {
  const holds = k.bytes ? ` The folder holds ${humanSize(k.bytes)}.` : "";
  if (k.copy) return (k.why || "Kept copies") + ". They stay until you delete them." + holds;
  if (k.ignored) return k.ignored + ". Its folder stays until you choose." + holds;
  if (k.why && !k.changed && !k.untracked && !k.saved) return k.why + ". Its folder stays until you choose." + holds;
  const parts: string[] = [];
  if (k.changed) parts.push(k.changed === 1 ? "1 changed file" : k.changed + " changed files");
  if (k.untracked) parts.push(k.untracked === 1 ? "1 new file" : k.untracked + " new files");
  const more = k.changed + k.untracked - k.files.length;
  const names = k.files.length ? " (" + k.files.join(", ") + (more > 0 ? ", …" : "") + ")" : "";
  const what = (parts.join(" and ") || "Changes") + names;
  return k.saved
    ? what + ". Its folder went; MindFlock kept them, and Open puts them back as they were."
    : what + ". Its folder stays until you choose." + holds;
}

/** What the Left over tab counts: the finished sessions, the cleanups
 * that failed, the closed folders kept for unsaved work and the closed
 * folders that can go. One number for the tab, the top bar and the To-do window. */
export function leftoverCount(
  list: Pick<LeftoverList, "count" | "teardowns" | "kept_work" | "ready"> | null | undefined,
): number {
  return (
    (list?.count ?? 0) +
    (list?.teardowns?.length ?? 0) +
    (list?.kept_work?.length ?? 0) +
    (list?.ready?.items?.length ?? 0)
  );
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

/** The Leftovers view's one line of intro (also its tab's title, in the
 * to-do list: here, not in TidyView, which loads with the pages that load on
 * first open). */
/** Left over's first line (a new person reads it with no docs): what the
 * page is, that nothing goes by itself, what the two buttons do, and the
 * one thing MindFlock can't see. */
export const TIDY_INTRO =
  "What closed and deleted sessions left behind: their folders, and programs they left running. Nothing here goes by itself, and MindFlock deletes nothing. " +
  "Put back returns a folder to where it was; Move to Trash sends it to your Trash, where you can still get it back. " +
  "MindFlock can't see programs another user runs, so close those yourself first.";

/** Left over with nothing in it. */
/** The phone's Left over (folders put away only: no Disk cleanup there)
 * when none is. */
export const HELD_EMPTY = "Nothing put away. When you delete a session, its folder waits here until you put it back or move it to the Trash.";

export const TIDY_EMPTY =
  "Nothing left over. When a session closes, what it leaves behind shows up here: its folder, a program still running, a finished session still open. Each says why it is here.";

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
