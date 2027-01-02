/** The row's Close question, in words (components/sidebar/SidebarRow's
 * close-confirm). What stays, and — as the Put away confirm does — the
 * commits that exist nowhere else (`/api/delete-check`'s count for the
 * session's branch): "1 commit is only on this branch: not in main yet."
 * (newcomer walk, N3). `onlyHere` null: not known (yet, or git couldn't
 * tell): nothing is claimed. */

export function onlyHereWords(onlyHere: number | null | undefined): string {
  if (!onlyHere || onlyHere < 1) return "";
  return onlyHere === 1
    ? "1 commit is only on this branch: not in main yet."
    : onlyHere + " commits are only on this branch: not in main yet.";
}

export function closeAskBody(uncommitted: number, onlyHere: number | null | undefined): string {
  const kept =
    "Its " +
    uncommitted +
    (uncommitted === 1 ? " uncommitted change stays" : " uncommitted changes stay") +
    " in its folder, with the branch and its commits.";
  const here = onlyHereWords(onlyHere);
  return kept + (here ? " " + here : "") + " Recently closed can reopen it.";
}
