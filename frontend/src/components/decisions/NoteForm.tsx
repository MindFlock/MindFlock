/** The note form (SPEC §6.3): what a No that sends work back to an agent
 * opens, in place of the card's two buttons, on the full card and the
 * compact one alike.
 *
 *   What's wrong? csv-export reads this, fixes it, and the card comes back.
 *   ┌──────────────────────────────────────────────────────────────┐
 *   │ e.g. “I don't like it, try again” is enough                  │  focused
 *   └──────────────────────────────────────────────────────────────┘
 *   Also sent: [✕ Amounts keep two decimals]                           what goes along by itself
 *   Enter sends · Shift+Enter new line · Esc cancels   [Cancel] [Send back]
 *
 * - The box takes focus when the form opens.
 * - The send button stays greyed until there are words: a few are enough
 *   ("I don't like it, try again"). The server refuses an agent-bound No
 *   without a note too (HTTP 400 `note_required`, routes/decisions.py and the
 *   review store's Send back), so the phone, the CLI and voice follow the
 *   same rule.
 * - Enter sends, Shift+Enter is a new line, Esc cancels (`noteKeyAct`).
 * - "Also sent:" names what goes to the agent with the words without being
 *   typed: on a card to check, the claims whose own check failed and the
 *   steps the person marked as not working (`alsoSentOf`; the review store's
 *   `send_back_text` puts both in the note it leaves).
 *
 * MindFlock's own questions (switch account, move a session, bring it back,
 * leave a failed scheduled run) never open this form: their No is one click
 * [OD-5]. */

import { useEffect, useRef } from "react";
import type { DecisionCard } from "../../lib/decisions";
import { btnClass } from "../ui/Button";
import { Chip } from "../ui/Chip";
import { Icon } from "../../icons";

/** What the box says while it is empty. */
export const NOTE_PLACEHOLDER = "e.g. “I don't like it, try again” is enough";
/** The send button's tooltip while there are no words yet. */
export const NOTE_EMPTY_TIP = "Say why first: a few words are enough";
/** The line over the box when the button names none. */
export const NOTE_ASK_FALLBACK = "Tell it what to do";

/** What a key in the box does: send the words, cancel the form, or nothing
 * of the form's (a new line, a letter). Pure. */
export function noteKeyAct(e: { key: string; shiftKey?: boolean; isComposing?: boolean }): "send" | "cancel" | null {
  if (e.key === "Escape") return "cancel";
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) return "send";
  return null;
}

/** What goes to the agent along with the typed words, as the chips under
 * "Also sent:". Only a card whose words go through the review store's Send
 * back carries any: the claims whose own check failed and the steps the
 * person marked as not working, which the store adds to its note by itself.
 * Every other No sends the typed words alone, so it shows none. Pure. */
export function alsoSentOf(card: Pick<DecisionCard, "steer" | "prep">): string[] {
  const op = card.steer.op;
  if (!op || op.op !== "verdict" || op.verdict !== "send_back") return [];
  const claims = (card.prep.checks || []).filter((c) => c.result === "fail").map((c) => c.text);
  const steps = (card.prep.steps || []).filter((s) => s.result === "doesnt").map((s) => s.text);
  return [...claims, ...steps].map((t) => t.trim()).filter(Boolean);
}

export interface NoteFormProps {
  /** The textarea's id (unique on the page). */
  id: string;
  /** The line over the box ("What's wrong? csv-export reads this…"). */
  ask: string;
  /** The send button's words ("Send back"). */
  send: string;
  text: string;
  onText(t: string): void;
  /** Called only when there are words. */
  onSend(): void;
  onCancel(): void;
  /** On the compact card: two rows, the short key line. */
  compact?: boolean;
  /** What goes along by itself (`alsoSentOf`). */
  alsoSent?: readonly string[];
  /** A muted line under the form ("Restarting api…, your note goes in when
   * it's ready"). */
  hint?: string;
  /** Suggested replies: a tap puts the words in the box, to send as they
   * are or to add to (lib/cardFace `FaceNote.fills`). */
  fills?: readonly string[];
}

/** The note form, in place of a card's buttons (see the header). */
export function NoteForm(p: NoteFormProps) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  const ready = !!p.text.trim();
  const send = () => {
    if (ready) p.onSend();
  };
  const size = p.compact ? "sm" : "md";
  const also = p.alsoSent || [];
  const fills = p.fills || [];
  return (
    <form
      className={"dc-note" + (p.compact ? " dcc-note" : "")}
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <label className="dc-note-ask" htmlFor={p.id}>
        {p.ask || NOTE_ASK_FALLBACK}
      </label>
      <textarea
        id={p.id}
        ref={ref}
        rows={p.compact ? 2 : 3}
        value={p.text}
        placeholder={NOTE_PLACEHOLDER}
        onChange={(e) => p.onText(e.target.value)}
        onKeyDown={(e) => {
          const act = noteKeyAct({ key: e.key, shiftKey: e.shiftKey, isComposing: e.nativeEvent.isComposing });
          if (!act) return;
          e.preventDefault();
          e.stopPropagation();
          if (act === "cancel") p.onCancel();
          else send();
        }}
      />
      {fills.length > 0 && (
        <div className="dc-note-fills" role="group" aria-label="Suggested replies">
          {fills.map((t) => (
            <Chip
              key={t}
              outline
              title={"Use: " + t}
              onClick={() => {
                p.onText(t);
                ref.current?.focus();
              }}
            >
              {t}
            </Chip>
          ))}
        </div>
      )}
      {also.length > 0 && (
        <div className="dc-note-also">
          <span className="dc-note-also-label">Also sent:</span>
          {also.map((t, i) => (
            <Chip key={i} outline icon="x" title={t}>
              {t}
            </Chip>
          ))}
        </div>
      )}
      <div className="dc-note-row">
        <span className="dc-note-keys">{p.compact ? "Enter sends · Esc cancels" : "Enter sends · Shift+Enter new line · Esc cancels"}</span>
        <span className="dc-sp" />
        <button type="button" className={btnClass("ghost", size)} onClick={p.onCancel}>
          Cancel
        </button>
        <button type="submit" className={btnClass("primary", size)} disabled={!ready} title={ready ? "" : NOTE_EMPTY_TIP}>
          <Icon name="send-back" size={14} />
          {p.send}
        </button>
      </div>
      {p.hint && <p className="dc-steer-hint">{p.hint}</p>}
    </form>
  );
}
