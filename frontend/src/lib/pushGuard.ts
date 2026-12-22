/** Checks before Push and Open PR, and how their in-flight words end.
 *
 * - Push sends only what is committed. A session with uncommitted or
 *   untracked files pushed a branch without them and said nothing: the
 *   person believed the work had shipped. `pushWarning` is the question
 *   asked first ("Commit and push" / "Push what is committed").
 * - Open PR without a remote, or without a host MindFlock can open one on,
 *   failed only after the form was filled. `prBlock` is checked before the
 *   form opens.
 * - "pushing" / "opening PR" in the header always end: on the server's
 *   pushed / push-failed event, on the route's answer, or with a plain
 *   line after PUSH_WAIT_MS. Pure; the node tests read it. */

import type { Instance } from "../api/types";

/** What Push asks before it sends a branch that leaves work behind; null
 * when everything is committed (or the server has not said yet). */
export function pushWarning(inst: Partial<Instance> | undefined, name: string): { title: string; detail: string } | null {
  const u = inst?.diff_stat?.uncommitted;
  const files = Number(u?.files) || 0;
  const lines = (Number(u?.additions) || 0) + (Number(u?.deletions) || 0);
  if (!files && !lines) return null;
  const what = files ? files + (files === 1 ? " file isn't" : " files aren't") + " committed" : "Some changes aren't committed";
  return {
    title: what,
    detail: name + ": Push sends only what is committed. " + (files === 1 ? "That file" : "Those changes") + " would stay behind on this computer.",
  };
}

export const COMMIT_AND_PUSH = "Commit and push";
export const PUSH_COMMITTED_ONLY = "Push what is committed";

/** Why Open PR cannot work from here, known before its form; null when it
 * can (or it is not known yet). `noOrigin`: the session's repository has no
 * `origin` remote — there is nowhere to push, so no pull request either. */
export function prBlock(inst: Partial<Instance> | undefined, name: string): { title: string; detail: string } | null {
  if (inst && inst.has_origin === false)
    return {
      title: "No remote to open a pull request on",
      detail:
        name +
        "'s repository has no “origin” remote, so there is nowhere to push its branch or open a pull request. Add one in its Shell tab (git remote add origin <url>), then try again.",
    };
  return null;
}

/** After "Pushed <name>": what did NOT go, when work is still uncommitted. */
export function pushedTail(inst: Partial<Instance> | undefined): string {
  const files = Number(inst?.diff_stat?.uncommitted?.files) || 0;
  return files ? ". " + files + (files === 1 ? " uncommitted file" : " uncommitted files") + " stayed here" : "";
}

/** How long "pushing" may stand with no word from the server, in ms. The
 * server's own watcher gives up after 180 s and says so. */
export const PUSH_WAIT_MS = 200_000;

/** The line when a push never reported back. */
export function pushNoWord(name: string): string {
  return "No word on " + name + "'s push. Look at its Shell tab for what git said, then press Push again.";
}
