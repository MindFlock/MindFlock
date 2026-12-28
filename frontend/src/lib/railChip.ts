/** The rail chip's SHORT words.
 *
 * At the rail's default width a chip has about 120 px, and some states' words
 * are sentences: "Your step: Look at the screenshots", "Paused before Open PR",
 * "Waits · account limit, resumes 14:05". Cut by an ellipsis they read "Your step:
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
 *   Waits · account limit, resumes 14:05    Waits · account limit  Resumes 14:05 (tooltip)
 *   Waits for your approval            Waits             Waits for your approval (yes)
 *   ◌ Can't confirm it finished        ◌ Can't confirm   the whole label (tooltip)
 *   Committed (a run piece merged      Idle              Committed (tooltip)
 *     on its lead's branch)
 *   anything else                      unchanged         ""
 *
 * Pure: the row (components/sidebar/SidebarRow) applies it to its chip. */

import { STATE_WORDS } from "./stateWords";
import { stateWord, waitWord } from "../words";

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
/** The rail's room for a chip word ("Pre-commit failed"). */
export const RAIL_CHIP_MAX = 17;
/** A session that waits: "Waits · account limit[, resumes 14:05]". */
const WAITS = stateWord("waiting") + " · ";
const RESUMES = ", resumes ";
/** Held back until you answer (words.json waits.approval). */
const APPROVAL = waitWord("approval");
/** The old words of the same state (a row cached before the rename). */
const OLD_LIMIT = "Waiting on limit, resumes ";

/** A wait's label without when it resumes: "Waits · account limit", or ""
 * for a label that is not a wait. The Canvas's lane head shows this whole
 * (skyChip headChip): the table's word first, then why. */
export function waitHead(label: string): string {
  const l = String(label || "");
  if (!l.startsWith(WAITS)) return "";
  const at = l.indexOf(RESUMES);
  return at > 0 ? l.slice(0, at) : l;
}
const CANT_CONFIRM = "Can't confirm it finished";
/** The git stage's old chip word, kept only as tooltip detail. */
const COMMITTED = "Committed";

export function railChipWords(label: string): RailChipWords {
  const l = String(label || "");
  for (const head of [YOUR_STEP, NEEDS_YOU])
    if (l.startsWith(head) && l.length > head.length)
      return { chip: STATE_WORDS.your_step.label, detail: STATE_WORDS.your_step.label + ": " + l.slice(head.length), line: true };
  if (l.startsWith(PAUSED_BEFORE)) return { chip: STATE_WORDS.paused.label, detail: l, line: true };
  if (l.startsWith(OLD_LIMIT)) return railChipWords(waitWord("limit") + RESUMES + l.slice(OLD_LIMIT.length));
  // Held back until you answer its card: the table's word on the chip, the
  // whole word on the line (it is yours to act on).
  if (l === APPROVAL) return { chip: stateWord("waiting"), detail: l, line: true };
  // A wait: "Waits · free slot" while it fits the rail, else the table's
  // word alone ("Waits"), with why and when in the tooltip.
  const wait = waitHead(l);
  if (wait) {
    const at = l.indexOf(RESUMES);
    const when = at > 0 ? "Resumes " + l.slice(at + RESUMES.length) : "";
    const chip = wait.length <= RAIL_CHIP_MAX ? wait : stateWord("waiting");
    return { chip, detail: chip === wait ? when : [wait, when].filter(Boolean).join(" · "), line: false };
  }
  // "Committed" retired as a chip word (lib/stage chipState): the rail row
  // still names a run piece MindFlock committed on its lead's branch that
  // way, so it reads as the table's Idle with the fact in the tooltip.
  if (l === COMMITTED) return { chip: STATE_WORDS.idle.label, detail: COMMITTED, line: false };
  const at = l.indexOf(CANT_CONFIRM);
  if (at >= 0) return { chip: l.slice(0, at) + "Can't confirm", detail: l, line: false };
  return { chip: l, detail: "", line: false };
}
