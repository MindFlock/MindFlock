/** Who Home's field talks to (the router's target, routes/dispatch.py):
 * attention first. Pressing a session's line in Home, opening it from Home,
 * pressing in its answer, or a send to it sets it; × is Best place; it
 * lapses after 20 quiet minutes. A line that names nothing goes there; only
 * a clear lead ("tell x …", "@x", "new session …") leaves it.
 *
 * GET /api/home/target reads it, POST sets it ({"title": ""} = Best
 * place): Dispatch's own target on this computer, which Home's lines go out
 * from. Home's send carries the one the field shows as `target`, so a line
 * never goes somewhere the person did not see. */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { queryClient } from "../../state/queries";
import { useHome } from "./useHome";
import { inOrder } from "./homeSay";

export const TARGET_KEY = ["dispatch", "target"] as const;

export interface Talking {
  title: string;
  how: string;
  since?: number;
  /** Seconds: 20 minutes after the last send to it or its agent's last
   * stir. */
  lapses_at?: number;
}

/** The name it shows ("ember::api-auth" → "api-auth"). */
export function talkingName(t: Pick<Talking, "title">): string {
  return t.title.split("::").pop() || t.title;
}

/** Lapsed by this page's clock as well as the server's: a field left open
 * for 20 quiet minutes shows Best place without waiting for the next read. */
export function stillTalking(t: Talking | null | undefined, nowMs: number): Talking | null {
  if (!t || !t.title) return null;
  if (typeof t.lapses_at === "number" && t.lapses_at > 0 && t.lapses_at * 1000 <= nowMs) return null;
  return t;
}

/** Read again as each line goes and each half minute; null is Best place. */
export function useTalking(on: boolean): Talking | null {
  const q = useQuery({
    queryKey: TARGET_KEY,
    queryFn: () => api<{ target: Talking | null }>("/api/home/target"),
    enabled: on,
    refetchInterval: 30_000,
  });
  // A send sets it when its line leaves (after its Undo grace), not when
  // Home takes it: read it again each time one of Home's lines goes.
  const home = useHome(false);
  // Which lines have gone (typed, or on a busy session's queue: the send
  // history counts both), by id.
  const gone = (home.data?.entries || [])
    .flatMap((e) => (e.legs || []).filter((l) => l.state === "sent" || l.state === "queued").map((l) => e.id + ":" + l.id + ":" + l.state))
    .join(" ");
  useEffect(() => {
    if (on) void queryClient.invalidateQueries({ queryKey: TARGET_KEY });
  }, [on, gone]);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!on) return;
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, [on]);
  return on ? stillTalking(q.data?.target, now) : null;
}

/** Talk to this session ("" = Best place), in one press. A session closed
 * in the meantime changes nothing. */
export async function talkTo(title: string): Promise<void> {
  try {
    // After any send pressed before it (homeSay's inOrder).
    const r = await inOrder(() => api<{ target: Talking | null }>("/api/home/target", { method: "POST", json: { title } }));
    queryClient.setQueryData(TARGET_KEY, r);
  } catch {
    /* no open session is called that any more */
  }
  void queryClient.invalidateQueries({ queryKey: TARGET_KEY });
}
