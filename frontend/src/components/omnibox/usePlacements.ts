/** Where each thought will go, before it goes (SPEC §5.6 list 3): the cues
 * first (thoughts.ts `placeByCue`), then the router for the rest, one
 * `POST /api/router/route` per thought after typing settles. Answers are
 * kept by the thought's words, so editing one thought never asks again for
 * the others. */

import { useEffect, useMemo, useRef, useState } from "react";
import { routePrompt, type RoutePick } from "./placer";
import { heldForName, placeByCue, placeFromPick, splitThoughts, unknownAtName, waitingPiece, type Piece } from "./thoughts";

/** Milliseconds typing must pause before the router is asked. */
export const PLACE_DEBOUNCE_MS = 400;
/** Answers kept (a long session of writing in one box). */
const CACHE_MAX = 64;

/** The pieces for `thoughts` from what is known: a cue, a cached answer, or
 * "looking". An "@name" the router did not match to a session is held, as
 * Dispatch holds it ("No session called zebra"). Pure. */
export function piecesNow(thoughts: readonly string[], names: readonly string[], picks: ReadonlyMap<string, RoutePick>): Piece[] {
  return thoughts.map((t) => {
    const cue = placeByCue(t, names);
    if (cue) return cue;
    const pick = picks.get(t);
    if (!pick) return waitingPiece(t);
    const at = unknownAtName(t, names, pick.how);
    if (at) return heldForName(t, at, pick.choices[0] || names[0] || null);
    return placeFromPick(t, pick);
  });
}

export function usePlacements(text: string, enabled: boolean, names: readonly string[]) {
  const thoughts = useMemo(() => (enabled ? splitThoughts(text) : []), [text, enabled]);
  const cache = useRef(new Map<string, RoutePick>());
  const [tick, setTick] = useState(0);
  const [failed, setFailed] = useState(false);
  const namesKey = names.join("\n");

  useEffect(() => {
    if (!enabled) return;
    const ask = thoughts.filter((t) => !cache.current.has(t) && !placeByCue(t, names));
    if (!ask.length) return;
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      void Promise.all(
        ask.map((t) =>
          routePrompt(t, ctl.signal).then(
            (p) => {
              const c = cache.current;
              c.set(t, p);
              if (c.size > CACHE_MAX) c.delete(c.keys().next().value as string);
            },
            () => {
              if (ctl.signal.aborted) return;
              // No answer (offline, a guest link): held, never guessed.
              cache.current.set(t, { target: null, targets: [], new: false, confidence: "low", reason: "Couldn't ask where this goes", choices: [], how: "none", text: t, repo: null });
              setFailed(true);
            }
          )
        )
      ).then(() => {
        if (!ctl.signal.aborted) setTick((n) => n + 1);
      });
    }, PLACE_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [thoughts, enabled, namesKey]);

  const pieces = useMemo(
    () => piecesNow(thoughts, names, cache.current),
    // tick: an answer arrived.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [thoughts, namesKey, tick]
  );
  /** Every thought has its answer (or a cue): Enter may send. */
  const ready = pieces.every((p) => p.to || p.choices.length);
  return { pieces, ready, failed };
}
