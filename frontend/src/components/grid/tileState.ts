/** What a grid tile says about its session's state: the rail's chip, word for
 * word, and the tone of the tile's attention band.
 *
 * The chip is the rail row's (components/sidebar/SidebarRow): `chipState`
 * over the same `SessionState`, cut to its head word by `railChipWords`, so
 * the tile and the rail can never name one session two ways.
 *
 * The band's tone is the shared table's (lib/stateWords `chipOf`):
 *   Permission, Question, Your step, Paused   attention (amber)
 *   Halted, Offline                           failed (red)
 *   Working, Idle, Ready to check, the rest   no band
 * A rarer needs-you state without a word of its own (Setup failed, Not
 * signed in, a failed verify) takes its folded tone. An Offline session is
 * red but does NOT need you: it gets the red band and no "!" marker.
 * `needsYou` is the marker: the table's own flag, else the state.
 *
 * Pure. */

import type { Instance } from "../../api/types";
import { chipState } from "../../lib/stage";
import { railChipWords } from "../../lib/railChip";
import type { SessionState } from "../../lib/sessionState";
import { STATE_WORDS, chipOf } from "../../lib/stateWords";

export type TileTone = "attention" | "failed" | "";

export interface TileState {
  /** The rail's chip: its head word, its class (state + tone) and tooltip. */
  chip: { label: string; cls: string; title: string };
  /** The band and border colour. */
  tone: TileTone;
  /** The session is stopped until the person acts (the "!" marker). */
  needsYou: boolean;
}

export function tileTone(
  ss: Pick<SessionState, "state" | "reason" | "label" | "tone" | "end">,
  inst?: Partial<Instance> | null,
): TileTone {
  const t = chipOf(ss, inst).tone;
  return t === "attention" || t === "failed" ? t : "";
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
  const key = chipOf(ss, inst).key;
  const needsYou = key ? STATE_WORDS[key].needsYou : ss.state === "needs_you";
  return { chip, tone: tileTone(ss, inst), needsYou };
}
