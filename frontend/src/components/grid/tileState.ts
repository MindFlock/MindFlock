/** What a grid tile says about its session's state: the rail's chip, word for
 * word, and the tone of the tile's attention band.
 *
 * The chip is the rail row's (components/sidebar/SidebarRow): `chipState`
 * over the same `SessionState`, cut to its head word by `railChipWords`, so
 * the tile and the rail can never name one session two ways.
 *
 * The tone follows the shared rules (UX unity, pass 1):
 *   needs you, amber kinds (Question, Permission, Your step, Paused)  attention
 *   needs you, red kinds (Halted, a verify that failed)               failed
 *   Offline (crashed or not running)                                  failed
 *   anything else                                                     none
 * An Offline session is red but does NOT need you: it gets the red band and
 * no "!" marker. `needsYou` is the marker.
 *
 * Pure. Kept here, not in lib/, until the shared state-words table lands; the
 * integrator points `tileState` at it then. */

import type { Instance } from "../../api/types";
import { chipState } from "../../lib/stage";
import { railChipWords } from "../../lib/railChip";
import type { SessionState } from "../../lib/sessionState";

export type TileTone = "attention" | "failed" | "";

export interface TileState {
  /** The rail's chip: its head word, its class (state + tone) and tooltip. */
  chip: { label: string; cls: string; title: string };
  /** The band and border colour. */
  tone: TileTone;
  /** The session is stopped until the person acts (the "!" marker). */
  needsYou: boolean;
}

export function tileTone(ss: Pick<SessionState, "state" | "tone">): TileTone {
  if (ss.state === "needs_you") return ss.tone === "broken" ? "failed" : "attention";
  if (ss.state === "offline" && ss.tone === "broken") return "failed";
  return "";
}

export function tileState(inst: Partial<Instance>, ss: SessionState): TileState {
  const full = chipState(inst, ss);
  const words = railChipWords(full.label);
  const chip =
    words.chip === full.label
      ? full
      : {
          ...full,
          label: words.chip,
          title: full.title.includes(words.detail) ? full.title : words.detail + "\n" + full.title,
        };
  return { chip, tone: tileTone(ss), needsYou: ss.state === "needs_you" };
}
