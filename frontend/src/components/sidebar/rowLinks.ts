/** The row's line-2 links (SPEC §12.2 S36): the action a 0.24 row chip
 * carried, as a quiet link after line 2's words, the way "Closes in 5 min ·
 * Keep" and "Cancel move" already are. The hover card keeps the same action
 * on its chip; this puts it where the eye already is, with no wait.
 *
 * Pure over the row's facts, in the chip's own order (SidebarRow `chipEl`),
 * so the link and the card's chip always offer the same thing. Sign in /
 * Install is not here: SidebarRow draws the AgentBlockedChip itself as a
 * link, since it owns the sign-in window. */

export type RowLinkId = "start-anyway" | "stop-waiting" | "wrap-up" | "start-failed" | "restart" | "wake" | "commit" | "carry-on";

export interface RowLink {
  id: RowLinkId;
  label: string;
  title: string;
}

export interface RowLinkFacts {
  /** Close or Delete in flight: no links. */
  ending?: boolean;
  /** Waiting in the launch gate, on this computer. */
  waiting?: boolean;
  /** A lead's chip (Team run): its one click is the row itself. */
  lead?: boolean;
  /** A parent's chip; `wrap` when its click pastes the wrap-up. */
  parentChip?: { kind?: string; label: string } | null;
  /** The agent is not installed or not signed in (drawn by the row). */
  agentBlocked?: boolean;
  startFailed?: boolean;
  /** Held offline after a crash. */
  held?: boolean;
  /** Offline and restartable. */
  restartable?: boolean;
  restartLabel?: string;
  sleeping?: boolean;
  /** Idle on uncommitted files, on this computer. */
  uncommitted?: boolean;
  paused?: boolean;
  pending?: boolean;
  missing?: boolean;
  /** Another computer's row: its actions are on that computer. */
  remote?: boolean;
}

export function rowLinks(f: RowLinkFacts): RowLink[] {
  if (f.ending) return [];
  if (f.waiting && !f.remote)
    return [
      { id: "start-anyway", label: "Start anyway", title: "Start it now, without waiting its turn" },
      { id: "stop-waiting", label: "Stop waiting", title: "It won't start by itself" },
    ];
  if (f.lead) return [];
  if (f.parentChip) return f.parentChip.kind === "wrap" ? [{ id: "wrap-up", label: f.parentChip.label, title: "Ask it to wrap up its workers" }] : [];
  if (f.agentBlocked) return [];
  if (f.startFailed && !f.pending) return [{ id: "start-failed", label: "Its actions…", title: "Couldn't start: Start, Close and the rest of its menu" }];
  if (f.held && !f.paused) return [{ id: "restart", label: "Restart", title: "Closed after a crash; nothing starts it by itself" }];
  if (f.restartable && !f.paused) return [{ id: "restart", label: f.restartLabel || "Restart", title: "Start its agent again" }];
  if (f.sleeping && !f.remote && !f.paused) return [{ id: "wake", label: "Wake", title: "Wake the agent" }];
  if (f.uncommitted && !f.remote && !f.pending && !f.paused && !f.missing)
    return [
      { id: "commit", label: "Commit…", title: "Keep the changes in a commit" },
      { id: "carry-on", label: "Carry on", title: "Tell the agent to finish, or say what blocks it" },
    ];
  return [];
}
