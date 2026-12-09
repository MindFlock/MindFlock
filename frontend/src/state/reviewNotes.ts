/** Review notes on the Diff tab — the server's side: one query per session's
 * notes (with each note's current/outdated status), one count query for
 * every pane's Diff-tab badge, and the calls that change them. An older
 * server without the routes reads as "no notes" (the badge and the tab's
 * note tools stay quiet). Routes: docs/web-api.md "Review notes". */

import { useQuery } from "@tanstack/react-query";
import { api, ApiError, instApi } from "../api/client";
import type { NoteSide, ReviewNote } from "../lib/reviewNotes";
import { queryClient } from "./queries";

const missing = (e: unknown) => e instanceof ApiError && (e.status === 404 || e.status === 405);

const COUNTS_KEY = ["review-notes-counts"] as const;
const notesKey = (title: string) => ["review-notes", title] as const;

/** `{title: unsent}`; null = this server has no review notes. */
async function fetchCounts(): Promise<Record<string, number> | null> {
  try {
    return (await api<{ counts?: Record<string, number> }>("/api/review-notes/counts")).counts || {};
  } catch (e) {
    if (missing(e)) return null;
    throw e;
  }
}

/** Unsent notes on `title` — the Diff tab's badge. One shared read for every
 * pane; refetched after each change made here and every 30 s (an agent that
 * pulled its notes clears the badge on the next read). */
export function useUnsentNoteCount(title: string): number {
  const q = useQuery({
    queryKey: COUNTS_KEY,
    queryFn: fetchCounts,
    refetchInterval: (q) => (q.state.data === null ? 10 * 60_000 : 30_000),
    placeholderData: (prev) => prev,
    retry: false,
  });
  return q.data?.[title] || 0;
}

/** `title`'s notes, sent ones included, each with its `status`. Fetched while
 * the Diff tab is open; `stamp` (the session's diff stats) refetches when the
 * code moves, so a note whose line changed reads as outdated. */
export function useReviewNotes(title: string, enabled: boolean, stamp = "") {
  return useQuery({
    queryKey: [...notesKey(title), stamp],
    queryFn: async () => {
      try {
        return (await instApi<{ notes?: ReviewNote[] }>(title, "/review-notes")).notes || [];
      } catch (e) {
        if (missing(e)) return null;
        throw e;
      }
    },
    enabled: enabled && !!title,
    placeholderData: (prev, prevQuery) => (prevQuery?.queryKey[1] === title ? prev : undefined),
    retry: false,
  });
}

export function refreshReviewNotes(title: string) {
  void queryClient.invalidateQueries({ queryKey: COUNTS_KEY });
  return queryClient.invalidateQueries({ queryKey: notesKey(title) });
}

export interface NewNote {
  file: string;
  side: NoteSide;
  start: number | null;
  end: number | null;
  quote: string[];
  text: string;
  image?: string;
  base: "fork" | "head";
}

export async function addReviewNote(title: string, note: NewNote): Promise<ReviewNote> {
  const r = await instApi<{ note: ReviewNote }>(title, "/review-notes", { json: note });
  void refreshReviewNotes(title);
  return r.note;
}

export async function updateReviewNote(
  title: string,
  id: string,
  change: { text?: string; image?: string }
): Promise<ReviewNote> {
  const r = await instApi<{ note: ReviewNote }>(title, "/review-notes/" + encodeURIComponent(id), {
    method: "PATCH",
    json: change,
  });
  void refreshReviewNotes(title);
  return r.note;
}

export async function deleteReviewNote(title: string, id: string): Promise<void> {
  await instApi(title, "/review-notes/" + encodeURIComponent(id), { method: "DELETE" });
  void refreshReviewNotes(title);
}

/** Every unsent note (or exactly `ids`, a re-send) as ONE prompt to the
 * agent; the server stamps the ones it carried sent. */
export async function sendReviewNotes(
  title: string,
  ids?: string[]
): Promise<{ told: string; sent: number; left: number }> {
  try {
    return await instApi(title, "/review-notes/send", { json: ids ? { ids } : {} });
  } finally {
    void refreshReviewNotes(title);
  }
}
