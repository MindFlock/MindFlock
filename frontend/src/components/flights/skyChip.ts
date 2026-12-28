/** The Sky's (and the finder's) state chip in the table's words (UX unity
 * pass 2, judge M3).
 *
 * lib/sessionState gives some states a sentence for a label: "Paused before
 * Push", "Your step: Look over the new guide", "Waits · account limit,
 * resumes 14:05". The Sky drew that sentence inside its chip, so the Sky and the
 * finder spoke a second vocabulary next to the rail's. Here the chip says the
 * table's word (lib/stateWords `chipOf`: Paused, Your step, Halted, Offline,
 * Ready to check …) — or, for a rarer state with no word of its own, the
 * head word the rail shows (lib/railChip) — and the sentence moves to the
 * tooltip and, where the caller has one, the card's second line.
 *
 *   ss.label                          chip            tone
 *   Paused before Push                Paused          attention
 *   Your step: Look over the guide    Your step       attention
 *   Halted                            Halted          failed
 *   Offline                           Offline         failed   (Restart is a button)
 *   Ready to check                    Ready to check  quiet
 *   Waits · account limit, resumes 14:05   Waits · account limit
 *
 * Pure. */

import type { SessionState } from "../../lib/sessionState";
import { railChipWords, waitHead } from "../../lib/railChip";
import { STATE_WORDS, chipOf, type StateTone } from "../../lib/stateWords";
import { workSays, type WorkRef } from "../../lib/workOpen";

export interface HeadChip {
  /** The chip's word. */
  label: string;
  tone: StateTone;
  /** The tooltip: the whole sentence, then the hint. Always the words first:
   * a narrow frame ends the chip with an ellipsis (Sky.css), and the tooltip
   * is where its words are read in full. */
  title: string;
}

type ChipState = Pick<SessionState, "state" | "reason" | "label" | "tone" | "end"> & { hint?: string };

export function headChip(ss: ChipState, inst?: { asking?: { kind?: unknown } | null; work?: WorkRef | null; pr_merged?: boolean | null } | null): HeadChip {
  // Its work (lib/workOpen workSays, the one rule the rail, the tile and the
  // phone read): an idle session whose work is merged and not done says the
  // server's line ("Waiting for the deploy"), Failed's tone when the live
  // check found something wrong. A question, a stop or a running agent
  // still say themselves.
  const work = workSays(inst);
  if (work && work.line && ss.state !== "needs_you" && ss.state !== "working" && ss.state !== "offline" && ss.state !== "starting")
    return { label: work.line, tone: work.state === "failed" ? "failed" : "quiet", title: [work.line, ss.hint || ""].filter(Boolean).join("\n") };
  const c = chipOf(ss, inst);
  // A wait keeps its why in a lane head, which has the room the rail has
  // not: "Waits · account limit", never a bare "Waits" (judge finding 4).
  const label = c.key ? c.label : waitHead(ss.label) || railChipWords(ss.label).chip || ss.label;
  const full = String(ss.label || "");
  const title = [full || label, ss.hint || ""].filter(Boolean).join("\n");
  return { label, tone: c.tone, title };
}

/** The frame bar's where-line beside a head-word chip: the place, without
 * the chip's own word said again. Beside [Paused], "paused before Push ·
 * your halt point" reads "before Push · your halt point"; beside [Your
 * step], "needs you at Review" reads "at Review"; beside [Halted], "halted
 * at CI checks · failed: 2 of 14 red" reads "at CI checks · failed: 2 of 14
 * red"; beside the calm "Paused by you", "paused at Push" reads "at Push".
 * A verb the chip does not say stays ("halted at CI checks" beside a
 * [Question]: the route halted while the agent asks). */
export function whereBesideHeadChip(where: string, chip: string): string {
  const w = String(where || "");
  const verb = /^(paused|halted|needs you) (?=at |before )/i.exec(w)?.[1]?.toLowerCase();
  if (!verb) return w;
  const c = String(chip || "").toLowerCase();
  // The chip says the verb in the table's own word: Your turn for "needs
  // you", Step failed for "halted", Paused… for "paused".
  const says =
    verb === "needs you"
      ? c === STATE_WORDS.your_step.label.toLowerCase()
      : verb === "halted"
        ? c === STATE_WORDS.halted.label.toLowerCase()
        : c.startsWith(verb);
  return says ? w.slice(verb.length + 1) : w;
}

/** A sessionless (grounded) route's chip, from its flight's state: Your step
 * (parked on you), Paused, Halted; a route still flying is Working; one built
 * and not run yet has none. */
export function flightChip(f: { state?: string } | null | undefined): { label: string; tone: StateTone } | null {
  const key =
    f?.state === "waiting_you" ? "your_step" : f?.state === "paused" ? "paused" : f?.state === "halted" ? "halted" : f?.state === "running" ? "working" : null;
  return key ? { label: STATE_WORDS[key].label, tone: STATE_WORDS[key].tone } : null;
}

