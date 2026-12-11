/** `GET /api/todo/badge` — the to-do half of the top bar To-do item's
 * count and of the dialog head's breakdown (`needs_you`, `ready`, `open`;
 * lib/todoHub todoTally reads it, defensively). The same query (key and poll) the
 * sidebar To-do bar's pill reads (extensions/ExtensionBar ExtBadge), so the
 * two share one fetch; refetched on the To-do extension's own events and on
 * `todo.review` (a check card added or changed). Silent on failure: null,
 * the to-do counts are 0. */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import { BADGE_POLL_MS, badgeRefreshOn } from "../../extensions/badge";
import { TODO_EXT_ID } from "../../lib/todoExt";

export const TODO_BADGE_PATH = "/api/todo/badge";
const KEY = ["ext-badge", TODO_EXT_ID, TODO_BADGE_PATH];

/** Does this bus event mean the To-do counts may have changed? */
export function todoBadgeRefreshOn(eventName: string | null | undefined): boolean {
  return badgeRefreshOn(TODO_EXT_ID, eventName) || eventName === "todo.review";
}

/** The badge answer as sent (null while loading or on failure: no count). */
export function useTodoBadge(): unknown {
  const q = useQuery({
    queryKey: KEY,
    queryFn: () => api<unknown>(TODO_BADGE_PATH),
    refetchInterval: BADGE_POLL_MS,
    retry: false,
  });
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    return ev.subscribe("*", (env) => {
      if (todoBadgeRefreshOn(env?.event)) void queryClient.invalidateQueries({ queryKey: KEY });
    });
  }, []);
  return q.isError ? null : (q.data ?? null);
}
