/** Quiet sessions (backend/web/core/quiet_sessions.py).
 *
 * When an agent checks a to-do or a follow-up in a NEW session, that session
 * is quiet: its `/api/instances` row says `quiet: true`, and the grid (every
 * layout, Auto included), the Sky and the sidebar's session list leave it out
 * — the To-do window's chat shows the check instead. It stays in the instance
 * store, so lib/needsYou (the To-do dialog's "Blocking an agent" group) still
 * lists a quiet session that asks a question or waits for an approval.
 *
 * "Open as session" un-quiets it (`POST /api/instances/{title}/unquiet`):
 * from then on it is an ordinary session with a pane and a rail row, and it
 * no longer closes itself when its check is over. Every "open this session"
 * door that can reach a quiet one goes through {@link openSession}, which
 * un-quiets first — the Blocking row and detail, and extensions'
 * `api.ui.focusSession(title)` (extensions/host.ts). */

import { instApi } from "../api/client";
import type { Instance } from "../api/types";
import { patchInstance, refreshInstances } from "../state/queries";
import { instances, selectSession } from "./sessionActions";
import { errorPop } from "./errorPop";
import { errMsg } from "./format";

/** A quiet session's row: the grid and the rail leave it out. */
export const isQuiet = (r: Pick<Instance, "quiet"> | null | undefined): boolean => !!r?.quiet;

/** `POST /api/instances/{title}/unquiet`, and the cached row reads
 * `quiet: false` at once (the next poll confirms it), so the pane and the
 * rail row appear without waiting for it. Throws what the route threw. */
export async function unquietSession(title: string): Promise<void> {
  await instApi(title, "/unquiet", { method: "POST" });
  patchInstance(title, { quiet: false });
  void refreshInstances();
}

/** "Open as session" for a quiet session: un-quiet it, then select it the way
 * every other "Open session" button does (lib/sessionActions.selectSession —
 * unhide, MRU, focus, keyboard). → whether it opened; a refused un-quiet says
 * why in an error pop and opens nothing. */
export async function openQuietSession(title: string): Promise<boolean> {
  if (!title) return false;
  try {
    await unquietSession(title);
  } catch (err) {
    errorPop("Couldn't open the session", errMsg(err));
    return false;
  }
  selectSession(title);
  return true;
}

/** Open (select) a session, un-quieting it first when it is quiet. The one
 * door for "Open session" buttons that may point at an agent check. */
export function openSession(title: string): void {
  const row = instances().find((i) => i.title === title);
  if (isQuiet(row)) {
    void openQuietSession(title);
    return;
  }
  selectSession(title);
}
