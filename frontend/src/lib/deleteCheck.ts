/** What a Delete would lose with its branch (judge 10 daily 5).
 *
 * SPEC's command table: Delete "removes the session and its copy of the
 * project. The branch stays unless you tick it". The server keeps a branch
 * whose commits are nowhere else (not merged, not pushed) unless the Delete
 * says `delete_branch` (backend core/branch_keep); `GET /api/delete-check`
 * says the number before the press, so the question can say it and offer
 * the tick: "Also delete its branch (2 commits are nowhere else)". */

import { api } from "../api/client";

/** One session whose branch holds commits that are nowhere else. */
export interface BranchRisk {
  /** Commits on the branch itself, when some were made off it (`loose`). */
  branch_commits?: number;
  loose?: number;
  title: string;
  branch: string;
  /** null: git could not tell (the branch is kept all the same). */
  commits: number | null;
  unsure?: boolean;
}

/** `GET /api/delete-check?titles=…`. */
export interface DeleteCheck {
  sessions: BranchRisk[];
  commits: number;
}

/** The check for `titles`; null when it could not be read (the server keeps
 * such branches anyway, so the question only loses its number). */
export async function fetchDeleteCheck(titles: readonly string[]): Promise<DeleteCheck | null> {
  const local = titles.filter((t) => t && !t.includes("::"));
  if (!local.length) return { sessions: [], commits: 0 };
  try {
    const r = await api<DeleteCheck>("/api/delete-check?titles=" + encodeURIComponent(local.join(",")));
    return r && Array.isArray(r.sessions) ? r : null;
  } catch {
    return null;
  }
}

/** Only commits made off the branch are at stake: Delete gives each a branch
 * of its own, with the tick or without. */
export function onlyLoose(r: BranchRisk): boolean {
  return !!r.loose && r.branch_commits === 0;
}

/** "1 commit" · "2 commits". */
export function commitsWord(n: number): string {
  return n + (n === 1 ? " commit" : " commits");
}

/** "2 commits are nowhere else" · "its commits may be nowhere else". */
export function nowhereElse(n: number | null): string {
  if (n === null || !(n > 0)) return "its commits may be nowhere else";
  return commitsWord(n) + (n === 1 ? " is" : " are") + " nowhere else";
}

/** The sum of the commits the check names (unknown counts as none). */
function total(risks: readonly BranchRisk[]): number {
  return risks.reduce((s, r) => s + (r.commits || 0), 0);
}

/** The line the question adds when a branch holds such commits, or "".
 * One: "Its branch “me/x” has 2 commits that are not merged or pushed, so
 * it stays unless you tick the box." Several: "2 of their branches have 5
 * commits that are not merged or pushed, so they stay unless you tick the
 * box." */
export function riskLine(risks: readonly BranchRisk[], many = false): string {
  if (!risks.length) return "";
  if (!many && risks.length === 1) {
    const r = risks[0];
    if (onlyLoose(r)) return commitsWord(r.commits || 0) + " made off its branch " + (r.commits === 1 ? "is" : "are") + " kept on a branch of " + (r.commits === 1 ? "its" : "their") + " own.";
    const has = r.commits ? "has " + commitsWord(r.commits) + " that " + (r.commits === 1 ? "is" : "are") + " not merged or pushed" : "may have commits that are not merged or pushed";
    return "Its branch “" + r.branch + "” " + has + ", so it stays unless you tick the box.";
  }
  const n = total(risks);
  const which = risks.length === 1 ? "1 of their branches has " : risks.length + " of their branches have ";
  return which + (n ? commitsWord(n) : "commits") + " that " + (n === 1 ? "is" : "are") + " not merged or pushed, so " + (risks.length === 1 ? "it stays" : "they stay") + " unless you tick the box.";
}

/** The tick's words: "Also delete its branch (2 commits are nowhere else)". */
export function boxLabel(risks: readonly BranchRisk[], many = false): string {
  if (!many && risks.length === 1 && onlyLoose(risks[0])) return "Also delete its branch";
  if (!many && risks.length === 1) return "Also delete its branch (" + nowhereElse(risks[0].commits) + ")";
  const n = total(risks);
  const what = risks.length === 1 ? "that branch" : "those " + risks.length + " branches";
  return "Also delete " + what + " (" + (n ? nowhereElse(n) : "their commits may be nowhere else") + ")";
}

/** After the Delete, what stayed (short: a toast's line; the question named
 * the branch): "its branch stays (2 commits are nowhere else)" · "2 branches stay (5 commits are nowhere else)"; "" when
 * none did. */
export function keptBranchText(risks: readonly BranchRisk[], deleted: boolean): string {
  if (risks.length === 1 && onlyLoose(risks[0])) return commitsWord(risks[0].commits || 0) + " kept on a branch of " + (risks[0].commits === 1 ? "its" : "their") + " own";
  if (deleted || !risks.length) return "";
  if (risks.length === 1) return "its branch stays (" + nowhereElse(risks[0].commits) + ")";
  const n = total(risks);
  return risks.length + " branches stay (" + (n ? nowhereElse(n) : "their commits may be nowhere else") + ")";
}

// ---- the one question for several (the selection bar's Delete…) ---------------

/** One session's answer to `GET /api/instances/<title>/delete-check`: the
 * same check, asked of the computer it runs on (a session on another
 * computer goes through that computer's own route, by the proxy). */
async function remoteCheck(title: string): Promise<DeleteCheck | null> {
  try {
    const r = await api<DeleteCheck>("/api/instances/" + encodeURIComponent(title) + "/delete-check");
    return r && Array.isArray(r.sessions) ? r : null;
  } catch {
    return null;
  }
}

/** The check for every one of `titles`, this computer's and other
 * computers' alike. `unchecked`: the sessions on another computer that
 * could not say (not answering, or a MindFlock from before the check, such
 * as 0.24.2): their branch may go with them, so the question names them. A
 * failed check here only loses its number (this server keeps such a branch
 * without the tick anyway). */
export async function fetchDeleteCheckAll(titles: readonly string[]): Promise<{ check: DeleteCheck; unchecked: string[] }> {
  const remote = titles.filter((t) => t.includes("::"));
  const [here, there] = await Promise.all([fetchDeleteCheck(titles), Promise.all(remote.map((t) => remoteCheck(t).then((c) => ({ t, c }))))]);
  const sessions: BranchRisk[] = [...(here?.sessions || [])];
  const unchecked: string[] = [];
  for (const { t, c } of there) {
    if (!c) {
      unchecked.push(t);
      continue;
    }
    // The other computer names its session by its own title: put ours back.
    for (const s of c.sessions) sessions.push({ ...s, title: t });
  }
  return { check: { sessions, commits: total(sessions) }, unchecked };
}

/** What the question needs of one selected session. */
export interface DeleteRow {
  title: string;
  in_place?: boolean;
  stage?: string | null;
  pr_merged?: boolean | null;
  diff_stat?: { uncommitted?: { files?: number } | null } | null;
}

/** What deleting one session would lose, in a few words each; empty when
 * nothing (it is safe). The checks of a single Delete, none dropped: changes
 * nobody committed, commits never pushed, pushed work not merged, a branch
 * whose commits are nowhere else, an agent mid-turn or asking, and, on
 * another computer, a branch that computer could not check. A session
 * working in place keeps its folder and branch, so only its agent can lose
 * anything. Pure. */
export function deleteLoses(
  row: DeleteRow,
  o: { state: string; risk?: BranchRisk | null; unchecked?: boolean },
): string[] {
  const out: string[] = [];
  if (o.state === "working") out.push("its agent is mid-turn");
  else if (o.state === "asks") out.push("its agent is asking you something");
  if (row.in_place) return out;
  const files = Number(row.diff_stat?.uncommitted?.files) || 0;
  if (files > 0) out.push(files + (files === 1 ? " file" : " files") + " nobody committed");
  // One fact once: the branch check's count ("1 commit is nowhere else",
  // "1 commit made off its branch") says what "commits never pushed" says,
  // more exactly.
  if (row.stage === "committed") {
    if (!o.risk) out.push("commits never pushed");
  } else if ((row.stage === "pushed" || row.stage === "pr") && !row.pr_merged) out.push("pushed work not merged yet");
  if (o.risk) out.push(onlyLoose(o.risk) ? commitsWord(o.risk.commits || 0) + " made off its branch" : nowhereElse(o.risk.commits));
  else if (o.unchecked) out.push("its computer can't check its branch");
  return out;
}

/** The selection split for the question: `risky` (each with what it would
 * lose) and `safe`, in the order given. Pure. */
export function splitForDelete(
  rows: readonly DeleteRow[],
  stateOf: (title: string) => string,
  risks: readonly BranchRisk[],
  unchecked: readonly string[] = [],
): { safe: string[]; risky: Array<{ title: string; loses: string[] }> } {
  const byTitle = new Map(risks.map((r) => [r.title, r]));
  const notChecked = new Set(unchecked);
  const safe: string[] = [];
  const risky: Array<{ title: string; loses: string[] }> = [];
  for (const r of rows) {
    const loses = deleteLoses(r, { state: stateOf(r.title), risk: byTitle.get(r.title) || null, unchecked: notChecked.has(r.title) });
    if (loses.length) risky.push({ title: r.title, loses });
    else safe.push(r.title);
  }
  return { safe, risky };
}

/** The question's buttons: the verb (the safe ones when some would lose
 * something and some would not, else all), the quiet "Delete all N" beside
 * Keep when the verb is the safe ones, and Keep. Pure. */
export function deleteAskButtons(n: number, safe: number): { verb: string; all: string | null; keep: string; safeOnly: boolean } {
  const keep = n === 1 ? "Keep it" : "Keep them";
  const allWord = n === 1 ? "Delete it" : "Delete all " + n;
  if (safe > 0 && safe < n) return { verb: "Delete the " + safe + " safe " + (safe === 1 ? "one" : "ones"), all: allWord, keep, safeOnly: true };
  return { verb: allWord, all: null, keep, safeOnly: false };
}
