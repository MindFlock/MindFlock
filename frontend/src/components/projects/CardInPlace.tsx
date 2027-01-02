/** One Needs you card on a project's page, answered right there (the
 * judge: one press less per answer). A question or a permission is
 * answered with the one answer block Needs you, Home and the corner card
 * use (components/decisions/AnswerBlock), from the server's own card in
 * the one list. Finished work and a failure keep their words and a button
 * named for what they are, which opens that card in Needs you; only the
 * first card's button is filled. */

import { useMemo } from "react";
import { normAnswer } from "../../lib/answerBlock";
import { useServerCards } from "../../lib/outwardKeys";
import { AnswerBlock } from "../decisions/AnswerBlock";
import { btnClass } from "../ui/Button";
import { openHash } from "./address";
import type { RowCard } from "./projectsApi";

/** Card kinds that are finished work to look over, and kinds where
 * something failed (the server's kinds, core.project_rows `move_of`). */
const LOOK = new Set(["review", "ready_to_check", "ready_for_pr"]);
const FAILED = new Set(["failed_stop", "halted", "checks", "checks_failed", "verify", "scheduled_failure", "unattended", "agent_closed", "agent_stopped", "pr_checks"]);

/** The button for a card that can't be answered here: named for the item,
 * never "Answer" on a failure or on finished work. */
export function cardAct(kind: string): string {
  if (LOOK.has(kind)) return "Look it over";
  if (FAILED.has(kind)) return "See what failed";
  return "Answer";
}

function Who({ card }: { card: RowCard }) {
  return (
    <p className="pj-quiet">
      {card.title}
      {card.age_words && <> · {card.age_words}</>}
    </p>
  );
}

export function PlainCard({ card, first }: { card: RowCard; first: boolean }) {
  return (
    <div className="pj-card">
      <p className="pj-card-text">{card.text || "A question for you"}</p>
      <Who card={card} />
      <button type="button" className={btnClass(first ? "primary" : "secondary", "sm")} onClick={() => openHash(card.hash)}>
        {cardAct(card.kind)}
      </button>
    </div>
  );
}

export function CardInPlace({ card, first }: { card: RowCard; first: boolean }) {
  const cards = useServerCards();
  const served = useMemo(() => (cards || []).find((c) => c.id === card.id) || null, [cards, card.id]);
  const model = useMemo(() => (served?.answer ? normAnswer(served.answer) : null), [served]);
  const s = served?.session;
  if (!model || !s) return <PlainCard card={card} first={first} />;
  const title = s.device ? `${s.device}::${s.title}` : s.title;
  return (
    <div className="pj-card pj-card-live">
      <Who card={card} />
      <AnswerBlock title={title} model={model} cardKey={card.id} size="full" active={false} headline={card.text} />
    </div>
  );
}
