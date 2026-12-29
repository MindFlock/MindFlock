/** Merged work is past review (wave 1.28 "no contradictions"): once a
 * session's work is merged, or the server follows it past the merge (its
 * `work` stage is the deploy, the live check, a card for you, failed or
 * done), no surface says "Ready to review", offers a review card or a
 * "ready for a PR" card for it. The sidebar row, the tile, the pane, Select
 * by state (all through sessionState), the Needs you cards the web builds
 * itself (lib/decisions) and While you were away read this; the phone's
 * twin is mobile-flock.js `pastReview`.
 *
 * "You" comes on both sides of the merge: work ready for your review waits
 * for you too, and only `work.merged` tells them apart.
 *
 * Pure, and free of imports so sessionState can read it. */
export function pastReview(inst: { pr_merged?: boolean | null; work?: { id?: string; stage?: string; merged?: boolean } | null } | null | undefined): boolean {
  if (!inst) return false;
  const w = inst.work;
  // One fact decides merged (judge 10, daily 7): the work's, when the row
  // has work; its pull request's only without it.
  if (w && w.id && w.stage && typeof w.merged === "boolean") return w.merged;
  if (inst.pr_merged) return true;
  if (!w || !w.id || !w.stage) return false;
  if (w.stage === "you" && w.merged === false) return false;
  return w.stage !== "building";
}
