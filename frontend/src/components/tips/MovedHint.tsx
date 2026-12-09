/** One quiet line where something used to be — "Needs you moved to To-do.
 * Open To-do" — while its entry in lib/movedHints.ts is live (before its
 * remove-after date, and until its link has been followed on this browser).
 * Renders nothing otherwise, so the old place needs no date logic of its
 * own. */

import { useState } from "react";
import { loadMovedSeen, movedHintLive, saveMovedSeen } from "../../lib/movedHints";
import "./FeatureTips.css";

export function MovedHint({ id, onOpen, className }: { id: string; onOpen(): void; className?: string }) {
  const [seen, setSeen] = useState(loadMovedSeen);
  const hint = movedHintLive(id, Date.now(), seen);
  if (!hint) return null;
  return (
    <p className={"moved-hint" + (className ? " " + className : "")} data-moved-hint={id}>
      {hint.text}
      <button
        type="button"
        className="moved-hint-link"
        onClick={() => {
          const next = [...seen, id];
          saveMovedSeen(next);
          setSeen(next);
          onOpen();
        }}
      >
        {hint.link}
      </button>
    </p>
  );
}
