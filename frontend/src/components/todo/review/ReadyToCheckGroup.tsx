/** "Ready to check": the To-do dialog's list group of check cards, one row
 * per open card (docs/vision/todo.md "Check cards"). */

import { useReviewCards } from "./data";
import { cardStatus, filesLabel } from "./model";
import type { ReviewCard } from "./types";
import type { StateTone } from "../../../lib/stateWords";
import { stateChipClass } from "../../ui/StateChip";

/** A card's proof status as the system's chip: a failed claim red, claims
 * nobody proved yet yellow, all checked green, the rest quiet. */
const STATUS_TONE: Record<string, StateTone> = { failed: "failed", no_proof: "attention", unchecked: "attention", all_checked: "working" };

export interface ReadyToCheckGroupProps {
  selectedId: string | null;
  onSelect(id: string): void;
}

/** The group, fed by the live cards. Draws nothing when there are none. */
export function ReadyToCheckGroup(p: ReadyToCheckGroupProps) {
  const { cards } = useReviewCards();
  return <ReadyToCheckList cards={cards} selectedId={p.selectedId} onSelect={p.onSelect} />;
}

/** The session a card is about, as a small chip. */
export function SessChip({ session }: { session: string }) {
  return (
    <span className="rv-sess" title={"Session " + session}>
      <span className="rv-sess-dot" aria-hidden="true" />
      {session}
    </span>
  );
}

/** The status chip a row (and the card's header) carries. */
export function StatusChip({ card }: { card: ReviewCard }) {
  const s = cardStatus(card);
  return <span className={stateChipClass(STATUS_TONE[s.kind] || "quiet") + " rv-status rv-status-" + s.kind}>{s.label}</span>;
}

/** The list itself, given the cards — what the tests render. Calm: each row
 * its title and session on one line; the proof status, the diff and the PR
 * are on the card (CheckCardDetail). The dialog draws the group's heading. */
export function ReadyToCheckList({ cards, selectedId, onSelect }: { cards: ReviewCard[] } & ReadyToCheckGroupProps) {
  if (!cards.length) return null;
  return (
    <ul className="rv-rows" role="listbox" aria-label="Ready to check">
      {cards.map((c) => {
        const sel = c.id === selectedId;
        return (
          <li key={c.id} role="option" aria-selected={sel}>
            <button
              type="button"
              className={"rv-row" + (sel ? " selected" : "")}
              title={(c.title || c.session) + " — " + cardStatus(c).label + ", " + filesLabel(c.diff?.files || 0)}
              onClick={() => onSelect(c.id)}
            >
              <span className="rv-row-title">{c.title || c.session}</span>
              <span className="rv-dim rv-row-sess">{c.session}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
