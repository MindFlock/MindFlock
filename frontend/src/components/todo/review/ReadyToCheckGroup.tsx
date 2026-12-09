/** "Ready to check": the To-do dialog's list group of check cards, one row
 * per open card (docs/vision/todo.md "Check cards"). */

import { useReviewCards } from "./data";
import { cardStatus, filesLabel } from "./model";
import type { ReviewCard } from "./types";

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
  return <span className={"rv-status rv-status-" + s.kind}>{s.label}</span>;
}

/** The list itself, given the cards — what the tests render. */
export function ReadyToCheckList({ cards, selectedId, onSelect }: { cards: ReviewCard[] } & ReadyToCheckGroupProps) {
  if (!cards.length) return null;
  return (
    <section className="rv-group" aria-label="Ready to check">
      <div className="rv-group-head">
        <span className="rv-group-title">Ready to check</span>
        <span className="rv-count">{cards.length}</span>
        <span className="rv-group-sub">· the agent says it's finished</span>
      </div>
      <ul className="rv-rows" role="listbox" aria-label="Ready to check">
        {cards.map((c) => {
          const sel = c.id === selectedId;
          return (
            <li key={c.id} role="option" aria-selected={sel}>
              <button type="button" className={"rv-row" + (sel ? " selected" : "")} onClick={() => onSelect(c.id)}>
                <span className="rv-row-top">
                  <span className="rv-row-title">{c.title || c.session}</span>
                  <StatusChip card={c} />
                </span>
                <span className="rv-row-meta">
                  <SessChip session={c.session} />
                  <span className="rv-stat">
                    <span className="rv-add">+{c.diff?.added || 0}</span> <span className="rv-del">{"−" + (c.diff?.removed || 0)}</span>
                  </span>
                  <span className="rv-dim">{filesLabel(c.diff?.files || 0)}</span>
                  {c.pr ? <span className="rv-dim">PR #{c.pr.number}</span> : null}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
