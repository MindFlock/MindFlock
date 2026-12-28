/** Computers that refused or failed a move (judge 5 daily 3). After "mac-mini's
 * MindFlock cannot receive files yet", the memory banner offered "Move to
 * mac-mini…" again, which could only fail the same way. A computer that
 * refused is left out of the banner's and the Memory list's suggestions
 * until it changes: its MindFlock's version is another, or it went away and
 * came back. Then the next computer with room is offered, or none.
 *
 * Kept in this browser (localStorage), so a reload does not offer it again:
 * a refusal is a reason to stop suggesting, not a fact about the computer,
 * and it ends by itself when the computer changes. */

import { create } from "zustand";

/** What a computer was when it refused, and whether it has been away since. */
export interface Refusal {
  version: string;
  connected: boolean;
  away?: boolean;
}

/** What a computer is now, as the move lists read it. */
export interface ComputerMark {
  version: string;
  connected: boolean;
}

interface RefusalState {
  by: Record<string, Refusal>;
  put(key: string, r: Refusal): void;
  forget(key: string): void;
}

const STORE_KEY = "mf_move_refusals";

function load(): Record<string, Refusal> {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "{}");
    return raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  } catch {
    return {};
  }
}

function save(by: Record<string, Refusal>): Record<string, Refusal> {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(by));
  } catch {
    /* storage unavailable: this window still remembers */
  }
  return by;
}

export const useRefusals = create<RefusalState>((set) => ({
  by: load(),
  put: (key, r) => set((s) => ({ by: save({ ...s.by, [key]: r }) })),
  forget: (key) =>
    set((s) => {
      if (!s.by[key]) return s;
      const by = { ...s.by };
      delete by[key];
      return { by: save(by) };
    }),
}));

/** What becomes of a refusal now that the computer reads `now`: it holds
 * (perhaps marked away), or it is over (null). Unknown now: it holds. A new
 * version, or back after being away, ends it. Pure. */
export function refusalNow(r: Refusal, now: ComputerMark | undefined): Refusal | null {
  if (!now) return r;
  if (r.version && now.version && now.version !== r.version) return null;
  if (!now.connected) return r.away ? r : { ...r, away: true };
  if (r.away) return null;
  return r;
}

/** Note that `key` refused or failed a move, as it is now. */
export function noteRefusal(key: string, now: ComputerMark | undefined): void {
  if (!key) return;
  useRefusals.getState().put(key, { version: now?.version || "", connected: now ? now.connected : true });
}

/** The refusals that still hold, given each computer as it is now
 * (`markOf`): the keys left out of suggestions, and the changes to keep
 * (a refusal that ended → null, a computer seen away → marked so), which
 * the caller applies after render (applyRefusals). Pure. */
export function heldRefusals(
  by: Readonly<Record<string, Refusal>>,
  markOf: (key: string) => ComputerMark | undefined
): { keys: Set<string>; changes: [string, Refusal | null][] } {
  const keys = new Set<string>();
  const changes: [string, Refusal | null][] = [];
  for (const [key, r] of Object.entries(by)) {
    const next = refusalNow(r, markOf(key));
    if (next !== r) changes.push([key, next]);
    if (next) keys.add(key);
  }
  return { keys, changes };
}

/** Keep what heldRefusals found. */
export function applyRefusals(changes: readonly [string, Refusal | null][]): void {
  const st = useRefusals.getState();
  for (const [key, r] of changes) {
    if (r) st.put(key, r);
    else st.forget(key);
  }
}
