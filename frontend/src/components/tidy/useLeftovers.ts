/** The Left over list (GET /api/leftovers) and its one write (POST
 * /api/leftovers/close). Polled once a minute while something shows it —
 * the To-do dialog's head and the top bar's ⋯ entry read the same query, so
 * their counts never disagree. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import type { CloseResult, LeftoverList } from "./tidyModel";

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

/** Try a failed cleanup again (POST /api/teardowns/{id}/retry). The server
 * answers at once and works behind the answer: the list is read again a
 * moment later, and again after its retries would have run out. */
export async function retryTeardown(id: string): Promise<void> {
  await api("/api/teardowns/" + encodeURIComponent(id) + "/retry", { method: "POST" });
  for (const ms of [800, 4000]) setTimeout(() => void queryClient.invalidateQueries({ queryKey: LEFTOVERS_KEY }), ms);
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
