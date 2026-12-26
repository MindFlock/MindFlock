/** The empty Overview: no sessions, no routes on their own, nothing arriving
 * from Incoming work — instead of a blank canvas, a calm centred card that
 * says what the Overview is FOR in plain words, then the precise model in one
 * sentence (two layers, lib/onboarding OVERVIEW_EMPTY_*), the three-part picture
 * (session → route → Needs you), and the two ways work gets here: New session
 * and Add a ticket source (Intake on its Tickets tab — the setup checklist's
 * own words and door for the same step; a bare Intake open would land on
 * whichever tab was used last).
 *
 * SkyView mounts it where its plain "nothing here" line used to draw, passing
 * that line as `children`: when the sky is only filtered or folded (a search,
 * Needs you, This session), or something is waiting in the Intake lane, the
 * plain line still shows instead. `blank` is SkyView's own reading (no
 * sessions, no route on its own, every chain shown); what is arriving is read
 * here, from the same cached Intake panels the lane lists (useWaiting).
 *
 * Its root carries `data-no-drag`, so the sky's pointer handlers (marquee,
 * pan, double-click for a new session) leave its buttons alone. */

import type { ReactNode } from "react";
import { useUi } from "../../state/store";
import { useWaiting } from "../flights/useWaiting";
import { OVERVIEW_EMPTY_ACTION, OVERVIEW_EMPTY_DETAIL, OVERVIEW_EMPTY_LEAD } from "../../lib/onboarding";
import { VisionPicture } from "./VisionPicture";

/** Whether the calm card shows (pure, for the test): an empty, unfiltered
 * sky with nothing waiting in Intake. */
export function skyEmptyShows(o: { blank: boolean; waiting: number }): boolean {
  return o.blank && o.waiting === 0;
}

export const SKY_EMPTY_TITLE = "Nothing on the Canvas yet";

/** The ticket-source button: the setup checklist's ⑤ says the same. */
export const ADD_TICKET_SOURCE = "Add a ticket source";

/** `newSession`: there is no session at all (round 21) — when the plain line
 * shows instead of the card (something is waiting in Intake), it still
 * carries the New session button, so no empty view is a dead end. */
export function SkyEmpty({ blank, className, children, newSession = false }: { blank: boolean; className: string; children?: ReactNode; newSession?: boolean }) {
  // fetch=false: the Intake lane (or App's warm-up) already reads the panels.
  const { waiting } = useWaiting(false);
  const open = (d: "new-session" | "intake", target?: string) => useUi.getState().openDialogFor(d, target);
  if (!skyEmptyShows({ blank, waiting: waiting.length })) {
    if (!children) return null;
    return newSession ? (
      <div className={className + " sky-empty-plain"} role="status" data-no-drag="">
        <p>{children}</p>
        <button type="button" className="btn-primary sky-empty-new" onClick={() => open("new-session")}>
          New session
        </button>
      </div>
    ) : (
      <p className={className} role="status">
        {children}
      </p>
    );
  }
  return (
    <div className="sky-empty-card" data-no-drag="" role="status" data-tour="sky-empty">
      <h2>{SKY_EMPTY_TITLE}</h2>
      {/* Two layers: the plain line and the way in, then the precise model
          (lib/onboarding OVERVIEW_EMPTY_*, the usability study's E09). */}
      <p className="sky-empty-lead">{OVERVIEW_EMPTY_LEAD}</p>
      <VisionPicture compact />
      <p>{OVERVIEW_EMPTY_ACTION}</p>
      <p className="sky-empty-detail">{OVERVIEW_EMPTY_DETAIL}</p>
      <div className="empty-actions">
        <button type="button" className="btn-primary sky-empty-new" onClick={() => open("new-session")}>
          New session
        </button>
        <button type="button" className="btn btn-secondary sky-empty-intake" onClick={() => open("intake", "tickets")}>
          {ADD_TICKET_SOURCE}
        </button>
      </div>
    </div>
  );
}
