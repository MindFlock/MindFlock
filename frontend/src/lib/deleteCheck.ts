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
