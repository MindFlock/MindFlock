/** Sending to Home, from the quick form (Ctrl+P, in app.js) and from Home's
 * field (the lazy chunk): one call, POST /api/home/say (HOME-API.md v1).
 * Sent again with the same request id, the server answers the first entry
 * and nothing goes twice. Also the quick form's "Lately in Home": the three
 * newest entries, read when the box opens empty. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import type { HomeEntry, HomeMode, HomePage } from "./homeApi";

export interface SayBody {
  text: string;
  mode: HomeMode;
  here: string | null;
  via: "home" | "quick";
  request_id: string;
  /** The lines the person placed by hand before sending (Dispatch's shape). */
  pieces?: { quote: string; to?: Record<string, unknown>; picked?: boolean }[] | null;
  /** The quick form's computer picker (omnibox/placeChoice), as Dispatch
   * takes it. */
  computer?: string;
  /** Who the field talks to, as it shows it ("" = Best place); left out by
   * the quick form, which shows none. */
  target?: string;
}

/** Home's sends and who its field talks to (× included) reach the server in
 * the order they were pressed: the server orders attention by when each
 * arrives, and two presses a few milliseconds apart could otherwise land the
 * other way round (a line sent before × winning over it). One at a time; a
 * failed one does not hold the next. */
let order: Promise<unknown> = Promise.resolve();
let going = 0;
export function inOrder<T>(f: () => Promise<T>): Promise<T> {
  // Nothing on its way: it goes at once (the press is the request).
  const next = going ? order.then(f, f) : f();
  going += 1;
  const done = () => {
    going -= 1;
  };
  order = next.then(done, done);
  return next;
}

export async function homeSay(b: SayBody): Promise<HomeEntry> {
  const res = await inOrder(() => api<{ entry: HomeEntry }>("/api/home/say", {
    method: "POST",
    json: { text: b.text, mode: b.mode, here: b.here || "", files: [], via: b.via, request_id: b.request_id, pieces: b.pieces?.length ? b.pieces : null, ...(b.computer ? { computer: b.computer } : {}), ...(b.target !== undefined ? { target: b.target } : {}) },
  }));
  // The quick form's Lately and Home's thread read it again (Home's thread
  // also gets it over its live socket).
  void queryClient.invalidateQueries({ queryKey: LATELY_KEY });
  return res.entry;
}

export const LATELY_KEY = ["home", "lately"] as const;

/** The three newest entries, or null on a server without Home. */
export function useHomeLately(on: boolean): HomeEntry[] | null {
  const q = useQuery({
    queryKey: LATELY_KEY,
    enabled: on,
    staleTime: 5_000,
    queryFn: () =>
      api<HomePage>("/api/home?limit=3").then(
        (p) => p.entries,
        () => null
      ),
  });
  return q.data ?? null;
}
