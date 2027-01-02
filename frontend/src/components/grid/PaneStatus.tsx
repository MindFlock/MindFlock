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
 * next message, with the box that takes that message and Wake it now). A session held after a crash keeps HeldBody (Agent closed
 * with Start or Install). */

import { useState, type ReactNode } from "react";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import { isShown, type FlightRow } from "../../lib/flights";
import type { TileStatus } from "../../lib/tileState";
import { RESTART_STOPPED_LABEL, RESTART_STOPPED_LINE } from "../../lib/sessionState";
import { sendPrompt } from "../../lib/sendPrompt";
import { wakeSession } from "../../lib/wake";
import { focusWhenAwake } from "../../lib/wakeFocus";
import { displayName } from "../../state/store";
import { useFlightKinds, useFlights } from "../../state/queries";
import { ProgressLine } from "../routes/ProgressLine";
import { Empty } from "../ui/Empty";
import { Button } from "../ui/Button";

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
  /** "This looks like billing-export's work, on rig" (dispatch/TileHint,
   * wave 1.36): while it shows it takes the row's place, the same 28 px, so
   * nothing under it moves. Never over a card. */
  hint?: ReactNode;
}

export function PaneStatus({ status, focused, decision, route, line, after, hint }: PaneStatusProps) {
  const card = status.needsYou && decision ? decision({ focused }) : null;
  const inline = !card && !line && route ? route("inline") : null;
  const strip = card && !line && route ? route("strip") : null;
  return (
    <div className="tile-status-block" data-no-drag>
      {card ? (
        <div className="tile-decision">{card}</div>
      ) : hint ? (
        hint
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

/** The asleep tile's message box: what is typed wakes the agent and is
 * queued for it (POST /send wakes a sleeper). It used to say "Wakes on your
 * next message" over a body that took no keys, so a message typed there was
 * lost without a word. `tile`: the pane it came from (lib/wakeFocus). True
 * when it went. */
export async function sendToSleeper(title: string, text: string, tile: Element | null = null): Promise<boolean> {
  const sent = await sendPrompt(title, text);
  if (sent) focusWhenAwake(title, tile);
  return sent;
}

/** Wake it now: and the keyboard goes to its terminal once it is back, not
 * to the first button left in the tile (Hide, which the next Enter
 * pressed). */
export async function wakeNow(title: string, tile: Element | null = null): Promise<boolean> {
  const woke = await wakeSession(title);
  if (woke) focusWhenAwake(title, tile);
  return woke;
}

/** What is typed in an asleep tile's box, by session: kept over a redraw
 * (the grid draws a tile anew at phone width) until it is sent. */
const wakeDrafts = new Map<string, string>();

/** The draft in `title`'s asleep box ("" when none). */
export function wakeDraft(title: string): string {
  return wakeDrafts.get(title) || "";
}

/** Keep (or, with "", drop) the draft in `title`'s asleep box. */
export function setWakeDraft(title: string, text: string): void {
  if (text) wakeDrafts.set(title, text);
  else wakeDrafts.delete(title);
}

function WakeBox({ title }: { title: string }) {
  const [text, setTextState] = useState(() => wakeDraft(title));
  const setText = (t: string) => {
    setWakeDraft(title, t);
    setTextState(t);
  };
  return (
    <label className="tile-wake-box">
      <Icon name="send" size={14} />
      {/* Wraps as it grows (a long message stays readable), Shift+Enter
          for a new line, Enter sends. */}
      <textarea
        className="ui-field-input tile-wake-input"
        rows={1}
        value={text}
        onChange={(e) => setText(e.target.value)}
        aria-label={"Message to " + displayName(title)}
        placeholder="Type a message: it wakes and reads it"
        data-focus-home=""
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
          e.preventDefault();
          const said = text;
          if (!said.trim()) return;
          setText("");
          void sendToSleeper(title, said, e.currentTarget.closest(".pane")).then((ok) => {
            if (!ok) setText(said); // not sent: the words stay in the box
          });
        }}
      />
    </label>
  );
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
  // leads; Wake it now stays (judge 9, finding 3). "Wakes on your next
  // message" is the status line's, right above (and on Shell and Diff,
  // where this body is hidden), so it is not said here again (whole-day
  // judge, fault 19).
  const review = status.icon === "st-review";
  if (status.body === "asleep")
    return (
      <div className={cls} role="status">
        <Empty
          icon={review ? "st-review" : "st-waiting"}
          title={review ? "Ready to review" : status.sentence === RESTART_STOPPED_LINE ? RESTART_STOPPED_LABEL : "Asleep"}
          action={
            <div className="tile-wake">
              <WakeBox title={title} />
              <Button variant="quiet" onClick={(e) => void wakeNow(title, e.currentTarget.closest(".pane"))}>
                Wake it now
              </Button>
            </div>
          }
        />
      </div>
    );
  return null;
}
