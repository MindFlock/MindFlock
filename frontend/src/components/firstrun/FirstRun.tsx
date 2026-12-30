/** The Join card: Join your flock (./JoinFlock) in one full-window card, for
 * a new install that already uses MindFlock on another computer. Opened from
 * Home's first-start line (*MindFlock is already on mac-mini. Join it*,
 * ./FoundLine); ./FirstRunGate decides whether it is on screen.
 *
 * There is no three-step setup card any more: Home is the first screen, and
 * its one line (./StartLine) says what is missing, one thing at a time.
 *
 * Behind the card the real flock flies (lib/flock.ts through breaks/Flock,
 * decorative and aria-hidden, never under the pointer); with Reduce motion it
 * is one still frame (lib/flock's own rule). Tab stays inside the card;
 * JoinFlock has its own keys (Enter joins, Esc goes back). */

import { useRef, type KeyboardEvent } from "react";
import { Flock } from "../breaks/Flock";
import { ModalPortal, trapTab, useModalFocus } from "../ui/Dialog";
import type { FirstRunExit } from "./FirstRunGate";
import JoinFlock from "./JoinFlock";
import "./firstRun.css";

/** The flock behind the card: a loose few dozen, light enough that the card
 * stays the thing to read. */
export const FIRST_RUN_FLOCK = { areaPerBird: 36000, min: 11, max: 40, alpha: 0.55 } as const;

export interface FirstRunProps {
  onClose(how: FirstRunExit): void;
  /** Draw in place instead of in a portal on <body> (tests). */
  inline?: boolean;
}

export default function FirstRun({ onClose, inline }: FirstRunProps) {
  const card = useRef<HTMLDivElement>(null);
  useModalFocus(card);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Tab" && card.current) trapTab(e, card.current);
  };
  return (
    <ModalPortal inline={inline}>
      <div className="fr-layer">
        <Flock className="fr-flock" options={FIRST_RUN_FLOCK} />
        <div ref={card} className="fr-card" role="dialog" aria-modal="true" aria-label="Join your flock" tabIndex={-1} onKeyDown={onKeyDown}>
          <JoinFlock onBack={() => onClose("skipped")} onDone={() => onClose("done")} />
        </div>
      </div>
    </ModalPortal>
  );
}
