/** Since when, at the right end of a row's line 2 (SPEC §5.2, T-182): how
 * long the row has waited on you, or been stopped, idle or finished ("12
 * min", "1 h", "now"), 11 px, tabular. A working row, or one waiting to
 * start, shows no time: nothing counts up while you watch.
 *
 * The Sidebar publishes every row's place in the fleet order (./order
 * `placeOf`: the one Needs you list's card for a session on it, else the
 * row's own `urgency` and `since`); a row reads its own here, so the time it
 * shows is the one its place in the order is made of. */

import { create } from "zustand";
import { fmtClock } from "../../lib/sessionState";
import { useNow } from "../../lib/useNow";
import { sinceSpoken, sinceWords } from "../../lib/format";
import { showsSince, URGENCY, type Place } from "./order";

/** Every row's place, by rail key. */
export const useRowPlaces = create<{ places: ReadonlyMap<string, Place>; set(places: ReadonlyMap<string, Place>): void }>(
  (set) => ({
    places: new Map(),
    set: (places) => set({ places }),
  })
);

/** One row's place (undefined until the Sidebar has published it). */
export function useRowPlace(key: string): Place | undefined {
  return useRowPlaces((s) => s.places.get(key));
}

/** Whether two place maps say the same (so publishing an equal one is a
 * no-op and no row redraws). */
export function samePlaces(a: ReadonlyMap<string, Place>, b: ReadonlyMap<string, Place>): boolean {
  if (a.size !== b.size) return false;
  for (const [k, p] of a) {
    const q = b.get(k);
    if (!q || q.rank !== p.rank || q.since !== p.since) return false;
  }
  return true;
}

/** The words a row's aria label adds: "waiting 12 minutes" for a row that
 * waits on you, "for 12 minutes" for one stopped, to check, idle or
 * finished; "" when the row shows no time. */
export function sinceAria(place: Place | undefined, now: number): string {
  if (!place || !showsSince(place.rank)) return "";
  const said = sinceSpoken(place.since, now);
  if (!said) return "";
  return (place.rank === URGENCY.waiting ? "waiting " : "for ") + said;
}

/** The time itself; nothing when the row shows none. Redraws once a
 * minute at most (every 30 s, so a minute never reads late). */
export function Since({ place }: { place: Place | undefined }) {
  const on = !!place && showsSince(place.rank) && !!place.since;
  const now = useNow(on ? 30_000 : false);
  if (!on) return null;
  const words = sinceWords(place!.since, now);
  if (!words) return null;
  return (
    <span className="row-since" title={"Since " + fmtClock(place!.since!)}>
      {words}
    </span>
  );
}
