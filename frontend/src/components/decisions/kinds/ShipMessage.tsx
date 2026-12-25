/** The ship card's "The message" fold (T-165, Q11): the commit message it
 * will use, with a pencil to change it before Commit. What is typed is kept
 * per card (./extra `shipMessage`) and goes with the ship
 * (lib/decisionsRun `ship_now`) — the 0.24 approve-before-shipping row's
 * edit, on the card. Enter keeps a new line; Ctrl+Enter or a click away
 * keeps the message; Esc puts the original back. */

import { useState } from "react";
import type { DecisionCard } from "../../../lib/decisions";
import { btnClass } from "../../ui/Button";
import { Icon } from "../../../icons";
import { shipMessage } from "./extra";

export function ShipMessage({ card }: { card: Pick<DecisionCard, "key" | "prep"> }) {
  const original = card.prep.message || "";
  const [text, setText] = useState(() => shipMessage.get(card.key) ?? original);
  const [editing, setEditing] = useState(false);
  const keep = (t: string) => {
    shipMessage.set(card.key, t, original);
    setEditing(false);
  };
  if (editing)
    return (
      <textarea
        className="dc-msg-edit"
        value={text}
        autoFocus
        rows={Math.min(8, Math.max(2, text.split("\n").length))}
        spellCheck={false}
        aria-label="Commit message"
        title="Ctrl+Enter or a click away keeps it · Esc puts the original back"
        onChange={(e) => setText(e.target.value)}
        onBlur={() => keep(text)}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) (e.target as HTMLTextAreaElement).blur();
          if (e.key === "Escape") {
            setText(original);
            keep(original);
          }
        }}
      />
    );
  return (
    <div className="dc-msg">
      <pre className="dc-msg-text">{text || <span className="dc-muted">Written from the diff when it commits</span>}</pre>
      <button type="button" className={btnClass("ghost", "sm") + " dc-msg-pencil"} aria-label="Edit the message" title="Edit the message" onClick={() => setEditing(true)}>
        <Icon name="edit" size={14} />
      </button>
    </div>
  );
}
