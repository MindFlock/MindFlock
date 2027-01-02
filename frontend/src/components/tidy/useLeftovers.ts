/** The Left over list (GET /api/leftovers) and its one write (POST
 * /api/leftovers/close). Polled once a minute while something shows it —
 * the To-do dialog's head and the top bar's ⋯ entry read the same query, so
 * their counts never disagree. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import type { CloseResult, EmptyResult, ForgetResult, LeftoverList, PutBackResult, RemoveResult } from "./tidyModel";

export const LEFTOVERS_KEY = ["leftovers"] as const;
const POLL_MS = 60_000;
const EMPTY: LeftoverList = { items: [], count: 0, safe: 0 };

async function fetchList(): Promise<LeftoverList> {
  try {
    const r = await api<LeftoverList>("/api/leftovers");
    return r && Array.isArray(r.items) ? r : EMPTY;
  } catch (e) {
    // A server without the route (an older one): nothing to show.
    if (e && typeof e === "object" && "status" in e && [404, 405].includes((e as { status: number }).status))
      return EMPTY;
    throw e;
  }
}

export function useLeftovers() {
  return useQuery({ queryKey: LEFTOVERS_KEY, queryFn: fetchList, refetchInterval: POLL_MS });
}

/** Ask for a fresh scan (the server caches one for ~20 s). */
export async function refreshLeftovers(): Promise<void> {
  const fresh = await fetchFresh();
  queryClient.setQueryData(LEFTOVERS_KEY, fresh);
}

async function fetchFresh(): Promise<LeftoverList> {
  const r = await api<LeftoverList>("/api/leftovers?fresh=true");
  return r && Array.isArray(r.items) ? r : EMPTY;
}

/** A folder was just put away here (a Delete: lib/sessionActions): read the
 * list now and again as the move behind the server's answer lands, so Left
 * over shows it at once, not at the next minute's poll (the Delete toast
 * says it is there and opens the tab). */
export function leftoversChanged(): void {
  void refreshLeftovers().catch(() => undefined);
  for (const ms of [800, 4000]) setTimeout(() => void queryClient.invalidateQueries({ queryKey: LEFTOVERS_KEY }), ms);
}

/** Try a failed cleanup again (POST /api/teardowns/{id}/retry). The server
 * answers at once and works behind the answer: the list is read again a
 * moment later, and again after its retries would have run out. */
export async function retryTeardown(id: string): Promise<void> {
  await api("/api/teardowns/" + encodeURIComponent(id) + "/retry", { method: "POST" });
  for (const ms of [800, 4000]) setTimeout(() => void queryClient.invalidateQueries({ queryKey: LEFTOVERS_KEY }), ms);
}

/** End a program a closed session left running (POST
 * /api/left-running/{pid}/end): only while it is still that very process
 * (its start time). Throws what the server said. */
export async function endLeftRunning(pid: number, start: number): Promise<void> {
  await api("/api/left-running/" + encodeURIComponent(String(pid)) + "/end", { json: { start } });
  await queryClient.invalidateQueries({ queryKey: LEFTOVERS_KEY });
}

/** Stop listing a failed cleanup: what was left was dealt with by hand. */
export async function dismissTeardown(id: string): Promise<void> {
  await api("/api/teardowns/" + encodeURIComponent(id) + "/dismiss", { method: "POST" });
  await queryClient.invalidateQueries({ queryKey: LEFTOVERS_KEY });
}

/** Close these leftovers; the server re-judges each and refuses what is no
 * longer safe. */
export async function closeLeftovers(titles: string[]): Promise<CloseResult> {
  const r = await api<CloseResult>("/api/leftovers/close", { json: { titles } });
  void refreshLeftovers().catch(() => undefined);
  return { closed: r?.closed ?? [], refused: r?.refused ?? {}, left: r?.left ?? [] };
}

/** Save a closed session's unsaved work to its own branch (one commit,
 * never pushed): POST /api/kept-work/{id}/save. Throws what the server said. */
export async function saveKeptWork(id: string): Promise<void> {
  await api("/api/kept-work/" + encodeURIComponent(id) + "/save", { method: "POST" });
  void refreshLeftovers().catch(() => undefined);
}

/** Put the folder away, its work kept by MindFlock (Open brings it back as
 * it was): POST /api/kept-work/{id}/put-away. Throws what the server said. */
export async function putAwayKeptWork(id: string): Promise<void> {
  await api("/api/kept-work/" + encodeURIComponent(id) + "/put-away", { method: "POST" });
  void refreshLeftovers().catch(() => undefined);
}

/** Throw it away: the folder moves whole to Put away (POST
 * /api/kept-work/{id}/discard), where Move to Trash sends it to the Trash. */
export async function discardKeptWork(id: string): Promise<string> {
  const r = await api<{ saved?: string }>("/api/kept-work/" + encodeURIComponent(id) + "/discard", {
    json: { confirm: true },
  });
  void refreshLeftovers().catch(() => undefined);
  return r?.saved ?? "";
}

/** Put held folders back where they were (POST /api/leftovers/put-back). */
export async function putBackHeld(ids: string[]): Promise<PutBackResult> {
  const r = await api<PutBackResult>("/api/leftovers/put-back", { json: { ids } });
  void refreshLeftovers().catch(() => undefined);
  return { back: r?.back ?? [], kept: r?.kept ?? {} };
}

/** Empty held folders: the one real delete (POST /api/leftovers/empty),
 * only of what sits in the holding folder. "all" empties every one the
 * person saw. ``seen``: the commits on no branch each dialog named; one
 * that has more now is not emptied. */
export async function emptyHeld(ids: string[] | "all", seen: Record<string, number> = {}, anyway = false): Promise<EmptyResult> {
  // ``anyway``: the person's "Move anyway" over programs working in one of
  // them (a 409 "in use" until then, judge 17): never ended.
  const r = await api<EmptyResult>("/api/leftovers/empty", {
    json: { ...(ids === "all" ? { all: true, seen } : { ids, seen }), ...(anyway ? { anyway: true } : {}) },
  });
  void refreshLeftovers().catch(() => undefined);
  return { emptied: r?.emptied ?? [], kept: r?.kept ?? {}, bytes: r?.bytes ?? 0 };
}

/** Drop a pin a Put back kept (POST /api/leftovers/drop-pin). ``seen``:
 * the commits only it holds, as the dialog named them; the server refuses
 * when there are more now. Throws what the server said. */
export async function dropKeptPin(ref: string, seen: number): Promise<void> {
  await api("/api/leftovers/drop-pin", { json: { ref, seen: Math.max(0, seen) } });
  void refreshLeftovers().catch(() => undefined);
}

/** Drop every pin one held record left, one Drop (POST
 * /api/leftovers/drop-pin with ``group``; judge 15, X4). ``seen``: the
 * commits only they hold, as the dialog named them. */
export async function dropKeptGroup(group: string, seen: number): Promise<void> {
  await api("/api/leftovers/drop-pin", { json: { group, seen: Math.max(0, seen) } });
  void refreshLeftovers().catch(() => undefined);
}

/** Move to Trash of a folder in the holding folder with no record (POST
 * /api/leftovers/stray-trash; judge 15, X2). ``seen``: the name its row
 * showed. Throws what the server said. */
export async function trashStray(id: string, seen: string, anyway = false): Promise<void> {
  await api("/api/leftovers/stray-trash", { json: { id, seen, ...(anyway ? { anyway: true } : {}) } });
  void refreshLeftovers().catch(() => undefined);
}

/** Drop a worktree note kept for its submodules' history (POST
 * /api/leftovers/drop-note). ``seen``: the name the dialog named. Throws
 * what the server said. */
export async function dropKeptNote(note: string, seen: string): Promise<void> {
  await api("/api/leftovers/drop-note", { json: { note, seen } });
  void refreshLeftovers().catch(() => undefined);
}

/** Forget it / Forget all on "No longer in the Trash" (POST
 * /api/leftovers/forget): its commits and what was staged are pinned
 * first, then git's note is left to git. ``seen``: the name each row
 * showed. */
export async function forgetLost(ids: string[] | "all", seen: Record<string, string>): Promise<ForgetResult> {
  const r = await api<ForgetResult>("/api/leftovers/forget", {
    json: ids === "all" ? { all: true, seen } : { ids, seen },
  });
  void refreshLeftovers().catch(() => undefined);
  return { forgot: r?.forgot ?? [], kept: r?.kept ?? {} };
}

/** Put away closed sessions' folders that can lose nothing: one row, or
 * every row for "Put away all that are safe" (POST /api/leftovers/remove).
 * The server judges each again now; one no longer safe stays, with why. */
export async function removeReady(ids: string[]): Promise<RemoveResult> {
  const r = await api<RemoveResult>("/api/leftovers/remove", { json: { ids } });
  void refreshLeftovers().catch(() => undefined);
  return { removed: r?.removed ?? [], kept: r?.kept ?? {}, bytes: r?.bytes ?? 0 };
}
