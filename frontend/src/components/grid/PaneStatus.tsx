/** The tile's status line (SPEC §5.3, §5.4), its two slots, and the special
 * bodies drawn in place of the terminal.
 *
 * The line is 28 px, one row: the state icon (the only colour on it; its
 * word is the tooltip and the screen-reader label) and one plain sentence
 * (lib/tileState). Never tinted, no age or running time.
 *
 * The slots, filled by the tickets that own what goes in them:
 *
 *   decision  the compact decision card (PaneDecision, T-038). While the
 *             session needs you it takes the sentence's place; it gets the
 *             tile's focus so only the focused tile fills its Yes and shows
 *             "Yes → what it does".
 *   route     the route chip and strip-size progress line (PaneRouteStrip,
 *             T-041). With no card it folds into the status row's right end
 *             ("inline": one 28 px row); under a card it is its own row
 *             ("strip"), so the card is always above the steps.
 *   line      a tile alone on screen: the full progress line, in place of
 *             the strip, with the card (or the sentence) above it.
 *
 * Bodies (ui/Empty): Moving… (dimmed, no buttons) and Asleep (Wakes on your
 * next message). A session held after a crash keeps HeldBody (Agent closed
 * with Start or Install). */

import type { ReactNode } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { isShown, type FlightRow } from "../../lib/flights";
import type { TileStatus } from "../../lib/tileState";
import { wakeSession } from "../../lib/wake";
import { useFlightKinds, useFlights } from "../../state/queries";
import { ProgressLine } from "../routes/ProgressLine";
import { Empty } from "../ui/Empty";

export type RouteSize = "inline" | "strip";

export interface PaneStatusProps {
  status: TileStatus;
  /** This tile has the keyboard: its card's Yes is the filled one. */
  focused: boolean;
  /** The compact card, while the session needs you (T-038). Returning null
   * keeps the sentence. */
  decision?: ((at: { focused: boolean }) => ReactNode) | null;
  /** The route chip + strip line (T-041), drawn at `size`. */
  route?: ((size: RouteSize) => ReactNode) | null;
  /** The full progress line, when the tile is alone on screen. */
  line?: ReactNode;
  /** After the sentence: Move it… while it says "You sent: …" (wave 1.28). */
  after?: ReactNode;
}

export function PaneStatus({ status, focused, decision, route, line, after }: PaneStatusProps) {
  const card = status.needsYou && decision ? decision({ focused }) : null;
  const inline = !card && !line && route ? route("inline") : null;
  const strip = card && !line && route ? route("strip") : null;
  return (
    <div className="tile-status-block" data-no-drag>
      {card ? (
        <div className="tile-decision">{card}</div>
      ) : (
        <div className="tile-status" data-state={status.icon}>
          <span className="tile-status-icon" title={status.word}>
            <Icon name={status.icon} size={16} label={status.word} />
          </span>
          <span className="tile-status-text" title={status.tip ? status.sentence + "\n\n" + status.tip : status.sentence}>
            {status.sentence}
          </span>
          {after ? <span className="tile-status-after">{after}</span> : null}
          {inline ? <span className="tile-status-route">{inline}</span> : null}
        </div>
      )}
      {strip ? <div className="tile-route-strip">{strip}</div> : null}
      {line ? <div className="tile-full-line">{line}</div> : null}
    </div>
  );
}

/** The full progress line of a tile alone on screen (SPEC §5.4, §7.4): the
 * session's route, read from the flight when it is loaded (names and glyphs
 * for every stop), else from the row's brief. Nothing off a route. */
export function PaneFullLine({ inst, chip }: { inst: Pick<Instance, "flight">; chip?: ReactNode }) {
  const row = (inst.flight as FlightRow | null | undefined) || null;
  const shown = !!row && isShown(row);
  const flights = useFlights(shown).data;
  const kinds = useFlightKinds(shown).data;
  if (!row || !shown) return null;
  const flight = flights?.find((f) => f.id === row.id) || null;
  return <ProgressLine size="full" flight={flight} row={flight ? null : row} kinds={kinds || null} chip={chip} />;
}

/** What a tile shows in place of its terminal while it moves or sleeps. */
export function PaneStatusBody({ title, status, hidden }: { title: string; status: TileStatus; hidden?: boolean }) {
  const cls = "pane-term agent-term tile-body tile-body-" + (status.body || "none") + (hidden ? " hidden" : "");
  if (status.body === "moving")
    return (
      <div className={cls} role="status">
        <Empty icon="st-waiting" title={status.sentence} />
      </div>
    );
  // Asleep with work to check (tileStatus: the review icon): the review
  // leads, "asleep" second; Wake it now stays (judge 9, finding 3).
  const review = status.icon === "st-review";
  if (status.body === "asleep")
    return (
      <div className={cls} role="status">
        <Empty
          icon={review ? "st-review" : "st-waiting"}
          title={review ? "Ready to review" : "Asleep"}
          line={review ? "Asleep: wakes on your next message" : "Wakes on your next message"}
          action={{ label: "Wake it now", variant: "quiet", onClick: () => void wakeSession(title) }}
        />
      </div>
    );
  return null;
}
