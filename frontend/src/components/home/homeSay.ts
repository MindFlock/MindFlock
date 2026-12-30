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
}

export async function homeSay(b: SayBody): Promise<HomeEntry> {
  const res = await api<{ entry: HomeEntry }>("/api/home/say", {
    method: "POST",
    json: { text: b.text, mode: b.mode, here: b.here || "", files: [], via: b.via, request_id: b.request_id, pieces: b.pieces?.length ? b.pieces : null, ...(b.computer ? { computer: b.computer } : {}) },
  });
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
