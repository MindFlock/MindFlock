/** The top bar To-do item's purple count: ready-to-check cards + the
 * person's own to-dos that need them (`GET /api/todo/badge` → `ready +
 * needs_you`, lib/todoHub purpleCount). The same query (key and poll) the
 * sidebar To-do bar's pill reads (extensions/ExtensionBar ExtBadge), so the
 * two share one fetch; refetched on the To-do extension's own events and on
 * `todo.review` (a check card added or changed). Silent on failure: 0. */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import { BADGE_POLL_MS, badgeRefreshOn } from "../../extensions/badge";
import { purpleCount } from "../../lib/todoHub";
import { TODO_EXT_ID } from "../../lib/todoExt";

export const TODO_BADGE_PATH = "/api/todo/badge";
const KEY = ["ext-badge", TODO_EXT_ID, TODO_BADGE_PATH];

/** Does this bus event mean the To-do counts may have changed? */
export function todoBadgeRefreshOn(eventName: string | null | undefined): boolean {
  return badgeRefreshOn(TODO_EXT_ID, eventName) || eventName === "todo.review";
}

export function useTodoBadge(): number {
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
  return q.isError ? 0 : purpleCount(q.data);
}
