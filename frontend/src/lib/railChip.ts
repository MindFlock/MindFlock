/** The rail chip's SHORT words.
 *
 * At the rail's default width a chip has about 120 px, and some states' words
 * are sentences: "Your step: Look at the screenshots", "Paused before Open PR",
 * "Waiting on limit, resumes 14:05". Cut by an ellipsis they read "Your step:
 * Loo…", which says neither what nor where. So the chip says the state's head
 * word — the same word the phone's row and the bell start with (lib/
 * stateWords, mirrored word for word in static/mobile.js) — and the
 * rest goes on the row's second line (`detail`, when `line` is set: it is
 * something you act on) or in the tooltip.
 *
 *   label                              chip              detail (line?)
 *   Your step: <stop>                  Your step         Your step: <stop> (yes)
 *   Paused before <stop>               Paused            Paused before <stop> (yes)
 *   Paused before its halt point       Paused            Paused before its halt point (yes)
 *   Waiting on limit, resumes 14:05    Waiting on limit  Resumes 14:05 (tooltip)
 *   ◌ Can't confirm it finished        ◌ Can't confirm   the whole label (tooltip)
 *   Committed (a run piece merged      Idle              Committed (tooltip)
 *     on its lead's branch)
 *   anything else                      unchanged         ""
 *
 * Pure: the row (components/sidebar/SidebarRow) applies it to its chip. */

import { STATE_WORDS } from "./stateWords";

export interface RailChipWords {
  /** What the chip says. */
  chip: string;
  /** The rest, in full ("" when the chip says it all). */
  detail: string;
  /** `detail` goes on the row's second line (it is something you act on);
   * otherwise it rides in the chip's tooltip only. */
  line: boolean;
}

const YOUR_STEP = STATE_WORDS.your_step.label + ": ";
/** The old words of the same state (a row cached before the rename). */
const NEEDS_YOU = "Needs you: ";
const PAUSED_BEFORE = "Paused before ";
const LIMIT = "Waiting on limit, resumes ";
const CANT_CONFIRM = "Can't confirm it finished";
/** The git stage's old chip word, kept only as tooltip detail. */
const COMMITTED = "Committed";

export function railChipWords(label: string): RailChipWords {
  const l = String(label || "");
  for (const head of [YOUR_STEP, NEEDS_YOU])
    if (l.startsWith(head) && l.length > head.length)
      return { chip: STATE_WORDS.your_step.label, detail: STATE_WORDS.your_step.label + ": " + l.slice(head.length), line: true };
  if (l.startsWith(PAUSED_BEFORE)) return { chip: STATE_WORDS.paused.label, detail: l, line: true };
  if (l.startsWith(LIMIT)) return { chip: "Waiting on limit", detail: "Resumes " + l.slice(LIMIT.length), line: false };
  // "Committed" retired as a chip word (lib/stage chipState): the rail row
  // still names a run piece MindFlock committed on its lead's branch that
  // way, so it reads as the table's Idle with the fact in the tooltip.
  if (l === COMMITTED) return { chip: STATE_WORDS.idle.label, detail: COMMITTED, line: false };
  const at = l.indexOf(CANT_CONFIRM);
  if (at >= 0) return { chip: l.slice(0, at) + "Can't confirm", detail: l, line: false };
  return { chip: l, detail: "", line: false };
}
