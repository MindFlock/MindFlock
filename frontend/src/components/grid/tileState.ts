/** What a grid tile says about its session's state: the rail's chip, word for
 * word, and the tone of the tile's attention band.
 *
 * The chip is the rail row's (components/sidebar/SidebarRow): `chipState`
 * over the same `SessionState`, cut to its head word by `railChipWords`, so
 * the tile and the rail can never name one session two ways. It wears the
 * StateChip's classes (components/ui/StateChip, size md), so it is the same
 * chip as the rail's and the To-do's, one size up.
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
import { stateChipClass } from "../ui/StateChip";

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
  const c = chipOf(ss, inst);
  const needsYou = c.key ? STATE_WORDS[c.key].needsYou : ss.state === "needs_you";
  // The design system's StateChip (components/ui/StateChip), at md: its
  // shape, and the table's tone when the chip names the session's state; a
  // ship stage (Committed, Pushed) has no tone-* class and keeps its colour.
  const sys = stateChipClass(/\btone-/.test(chip.cls) ? c.tone : null, "md");
  return { chip: { ...chip, cls: chip.cls + " " + sys }, tone: tileTone(ss, inst), needsYou };
}
