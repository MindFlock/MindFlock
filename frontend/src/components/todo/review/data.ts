/** Check cards, the data half: `GET /api/todo/review` through the shared
 * query client, refetched on the `todo.review` event, and the three actions
 * (step / verdict / check). A server without the route answers 404, read as
 * "no cards". */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { queryClient } from "../../../state/queries";
import { listedCards } from "./model";
import type { ReviewCard, ReviewStep, ReviewVerdict } from "./types";

export const REVIEW_KEY = ["todo-review"] as const;

/** Fallback cadence: the event is the real signal. */
const REVIEW_POLL_MS = 60_000;

const missing = (e: unknown) =>
  !!e && typeof e === "object" && "status" in e && [404, 405].includes((e as { status: number }).status);

async function fetchCards(): Promise<ReviewCard[]> {
  try {
    const r = await api<{ cards?: ReviewCard[] }>("/api/todo/review");
    return Array.isArray(r?.cards) ? r.cards : [];
  } catch (e) {
    if (missing(e)) return [];
    throw e;
  }
}

export function refreshReviewCards() {
  return queryClient.invalidateQueries({ queryKey: REVIEW_KEY });
}

let bridged = false;
/** `todo.review` (a card added or changed) refetches the list, and so does a
 * reconnect. Replays only refetch: one cheap read. Installed once per page. */
function bridgeReviewEvents() {
  const ev = window.mindflock?.events;
  if (bridged || !ev) return; // events.js may not have loaded yet
  bridged = true;
  ev.subscribe("todo.review", () => void refreshReviewCards());
  ev.onStatus?.((s) => {
    if (s === "connected") void refreshReviewCards();
  });
}

/** Every card the server sent (any verdict) — the detail reads from this. */
export function useReviewQuery() {
  useEffect(bridgeReviewEvents, []);
  return useQuery({
    queryKey: REVIEW_KEY,
    queryFn: fetchCards,
    refetchInterval: REVIEW_POLL_MS,
  });
}

/** GET /api/todo/review, kept current (refreshes on the todo.review event).
 * `cards` is what "Ready to check" lists: open (or sent back and finished
 * again), newest first. */
export function useReviewCards(): { cards: ReviewCard[]; loading: boolean; error: string } {
  const q = useReviewQuery();
  return {
    cards: listedCards(q.data),
    loading: q.isLoading,
    error: q.error ? (q.error as Error).message || "Couldn't load the cards" : "",
  };
}

/** Change one card in the cache (an optimistic edit); returns the undo. */
function patchCard(id: string, fn: (c: ReviewCard) => ReviewCard): () => void {
  const prev = queryClient.getQueryData<ReviewCard[]>(REVIEW_KEY);
  if (prev) queryClient.setQueryData<ReviewCard[]>(REVIEW_KEY, prev.map((c) => (c.id === id ? fn(c) : c)));
  return () => {
    if (prev) queryClient.setQueryData(REVIEW_KEY, prev);
  };
}

const cardPath = (id: string, what: string) => "/api/todo/review/" + encodeURIComponent(id) + "/" + what;

/** Works / Doesn't on a step — shown at once, undone if the server says no. */
export async function postStep(id: string, index: number, result: ReviewStep["result"]): Promise<void> {
  const undo = patchCard(id, (c) => ({
    ...c,
    steps: c.steps.map((s, i) => (i === index ? { ...s, result } : s)),
  }));
  try {
    await api(cardPath(id, "step"), { method: "POST", json: { index, result } });
  } catch (e) {
    undo();
    throw e;
  } finally {
    void refreshReviewCards();
  }
}

/** A verdict. The card leaves the list at once (undone on an error);
 * resolves to the server's reply for the toast. */
export async function postVerdict(id: string, verdict: ReviewVerdict, note?: string): Promise<unknown> {
  const state = verdict === "looks_good" ? "looks_good" : verdict === "send_back" ? "sent_back" : verdict === "reopen" ? "open" : "dismissed";
  const at = Date.now() / 1000;
  const undo = patchCard(id, (c) => ({ ...c, verdict: { state, at, note } }));
  try {
    const json: Record<string, unknown> = { verdict };
    if (note) json.note = note;
    return await api(cardPath(id, "verdict"), { method: "POST", json, keepalive: true });
  } catch (e) {
    undo();
    throw e;
  } finally {
    void refreshReviewCards();
  }
}

/** Have an agent check every claim on a clean checkout of the branch. The
 * card reads "Agent checking…" at once. */
export async function postCheck(id: string): Promise<unknown> {
  const undo = patchCard(id, (c) => ({ ...c, check: { session: c.check?.session || "", state: "starting" } }));
  try {
    return await api(cardPath(id, "check"), { method: "POST", json: {} });
  } catch (e) {
    undo();
    throw e;
  } finally {
    void refreshReviewCards();
  }
}
