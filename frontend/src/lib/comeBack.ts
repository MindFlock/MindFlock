/** Coming back (SPEC §13.1, T-110; backend core/move_wait): sessions the
 * ladder moved off this computer while it was short, and whether they come
 * back once it has been fine for 15 minutes — Automatically (the server
 * brings them back one at a time), Ask me (each row offers "↩ Bring back"),
 * or Never. A move a person made never comes back by itself. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";

export type ComeBack = "auto" | "ask" | "never";

/** GET /api/placement/come-back. */
export interface ComeBackState {
  mode: ComeBack;
  /** Fine for 15 minutes now. */
  ok: boolean;
  /** Seconds fine so far (0 while short; null: it never ran short). */
  ok_for: number | null;
  /** The ladder's finished moves whose session still runs there, while
   * `ok` (empty otherwise). */
  moves: Array<{ id: string; title: string; namespaced: string; device: string }>;
}

export const COME_BACK_KEY = ["placement-come-back"];

/** Coming back's state, shared by the settings card and every row. */
export function useComeBack(enabled = true) {
  return useQuery({
    queryKey: COME_BACK_KEY,
    queryFn: () => api<ComeBackState>("/api/placement/come-back"),
    enabled,
    staleTime: 30_000,
    refetchInterval: enabled ? 60_000 : false,
    retry: false,
  });
}

/** Whether the row `title` (as this computer lists it, `device::title`)
 * offers "↩ Bring back": Ask me, fine for 15 minutes, and the ladder moved
 * it from here. */
export function offersComeBack(state: ComeBackState | null | undefined, title: string): boolean {
  return !!state && state.mode === "ask" && state.ok && state.moves.some((m) => m.namespaced === title);
}
