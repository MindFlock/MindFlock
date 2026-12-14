/** StateChip — THE chip that names a session's state, on every surface.
 *
 * One shape (styles/system.css `.mf-chip`): the control radius
 * (--radius-control, the same corner as every button), fixed height, 11px
 * semibold at `sm`, 12px at `md`. Its colour is its tone (styles/tones.css):
 * a tinted fill (--tone-<tone>-chip) with the tone's own ink
 * (--tone-<tone>-chip-ink), AA 4.5:1 or better in both themes. Word and tone
 * come from the one table, lib/stateWords (`chipOf` / `STATE_WORDS`) — never
 * write a state word or pick a colour at the call site.
 *
 *   size  where
 *   sm    list rows: the rail, To-do rows, the finder, Sky cards
 *   md    a heading: the grid tile's purpose band, a detail pane's top
 *
 * Three ways in, from most to least preferred:
 *
 *   1. From a session's state — the word and tone the table gives it:
 *        <StateChip state={deriveSessionState(inst)} inst={inst} />
 *   2. From a word you already have from the table:
 *        const c = chipOf(ss, inst);
 *        <StateChip label={c.label} tone={c.tone} size="md" />
 *   3. A host that draws its own element (a <button> chip that opens
 *      something, a chip built in a .ts helper) wears the classes:
 *        <button className={stateChipClass(c.tone, "sm")}>{c.label}</button>
 *      `tone: null` gives the shape alone, for a chip whose colour is its
 *      own (a ship stage: Committed, Pushed, PR open).
 *
 * Adopted so far: the rail row (sidebar/SidebarRow), the grid tile's chip
 * (grid/tileState feeds Pane), the To-do rows and detail (todo/). Next:
 * Sky's cards (flights/), the finder (sidebar/RailFind), the bell, and the
 * phone, which mirrors `.mf-chip` in static/mobile.css by value. */

import type { ReactNode } from "react";
import type { SessionState } from "../../lib/sessionState";
import { chipOf, toneClass, type StateTone } from "../../lib/stateWords";

export type StateChipSize = "sm" | "md";

/** The class list a StateChip wears: shape, size and (unless null) tone. */
export function stateChipClass(tone: StateTone | null, size: StateChipSize = "sm"): string {
  return "mf-chip mf-chip-" + size + (tone ? " " + toneClass(tone) : "");
}

type FromState = {
  state: Pick<SessionState, "state" | "reason" | "label" | "tone" | "end">;
  inst?: { asking?: { kind?: unknown } | null } | null;
  label?: undefined;
  tone?: undefined;
};
type FromWord = { label: ReactNode; tone: StateTone | null; state?: undefined; inst?: undefined };

export type StateChipProps = (FromState | FromWord) & {
  size?: StateChipSize;
  /** The tooltip: the full words when the chip is a head word. */
  title?: string;
  /** Extra classes (layout only — never a colour). */
  className?: string;
};

export function StateChip(props: StateChipProps) {
  const { size = "sm", title, className } = props;
  let label: ReactNode;
  let tone: StateTone | null;
  if (props.state) {
    const c = chipOf(props.state, props.inst);
    label = c.label;
    tone = c.tone;
  } else {
    label = props.label;
    tone = props.tone;
  }
  return (
    <span className={(className ? className + " " : "") + stateChipClass(tone, size)} title={title}>
      {label}
    </span>
  );
}
