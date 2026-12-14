/** The rail chip's SHORT words.
 *
 * At the rail's default width a chip has about 120 px, and some states' words
 * are sentences: "Needs you: Look at the screenshots", "Paused before Open PR",
 * "Waiting on limit, resumes 14:05". Cut by an ellipsis they read "Needs you:
 * Loo…", which says neither what nor where. So the chip says the state's head
 * word — the same word the phone's row and the bell start with (lib/
 * sessionState's labels, mirrored word for word in static/mobile.js) — and the
 * rest goes on the row's second line (`detail`, when `line` is set: it is
 * something you act on) or in the tooltip.
 *
 *   label                              chip              detail (line?)
 *   Needs you: <stop>                  Needs you         Needs you: <stop> (yes)
 *   Paused before <stop>               Paused            Paused before <stop> (yes)
 *   Paused before its halt point       Paused            Paused before its halt point (yes)
 *   Waiting on limit, resumes 14:05    Waiting on limit  Resumes 14:05 (tooltip)
 *   ◌ Can't confirm it finished        ◌ Can't confirm   the whole label (tooltip)
 *   anything else                      unchanged         ""
 *
 * Pure: the row (components/sidebar/SidebarRow) applies it to its chip. */

export interface RailChipWords {
  /** What the chip says. */
  chip: string;
  /** The rest, in full ("" when the chip says it all). */
  detail: string;
  /** `detail` goes on the row's second line (it is something you act on);
   * otherwise it rides in the chip's tooltip only. */
  line: boolean;
}

const NEEDS_YOU = "Needs you: ";
const PAUSED_BEFORE = "Paused before ";
const LIMIT = "Waiting on limit, resumes ";
const CANT_CONFIRM = "Can't confirm it finished";

export function railChipWords(label: string): RailChipWords {
  const l = String(label || "");
  if (l.startsWith(NEEDS_YOU) && l.length > NEEDS_YOU.length)
    return { chip: "Needs you", detail: l, line: true };
  if (l.startsWith(PAUSED_BEFORE)) return { chip: "Paused", detail: l, line: true };
  if (l.startsWith(LIMIT)) return { chip: "Waiting on limit", detail: "Resumes " + l.slice(LIMIT.length), line: false };
  const at = l.indexOf(CANT_CONFIRM);
  if (at >= 0) return { chip: l.slice(0, at) + "Can't confirm", detail: l, line: false };
  return { chip: l, detail: "", line: false };
}
