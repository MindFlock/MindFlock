/** Claude's question prompt, one step, drawn as the house's own controls:
 * its tabs, the review's answers, the options (a press, a box, a field),
 * then Back / Next / Submit. The fallback for a choice card whose answer
 * block the server did not send (QuestionBlock); it lived in the ask window
 * (AskDialog) until that window went (w138, round 2). Pure: the caller owns
 * the flow (lib/askSelect). */

import type { DialogOption } from "../../api/types";
import { isBox, selectStage, takesWords, type SelectAct, type SelectFlow } from "../../lib/askSelect";
import { Icon } from "../../icons";
import "./SelectView.css";

const cleanLabel = (label: string) => String(label || "").replace(/\s*\(esc\)\s*$/i, "").trim();

/** What an answer to Claude's question prompt said, for Your answers: the
 * option picked, the words typed, or the ticked options a Next commits ("" for
 * a step that answers nothing: back, cancel). Pure. */
export function selectSaid(f: Pick<SelectFlow, "dialog" | "checked">, a: SelectAct): string {
  const label = (key: string) => cleanLabel(f.dialog.options.find((o) => o.key === key)?.label || key);
  if (a.type === "pick") return label(a.key);
  if (a.type === "text" || a.type === "chat") return a.text.trim();
  if (a.type === "next")
    return Object.keys(f.checked || {})
      .filter((k) => f.checked[k])
      .map(label)
      .join(", ");
  return "";
}

export interface SelectViewProps {
  flow: Pick<SelectFlow, "dialog" | "checked" | "field" | "text" | "busy">;
  primaryRef?: { current: HTMLButtonElement | null };
  fieldRef?: { current: HTMLTextAreaElement | null };
  onAct(a: SelectAct): void;
  onToggle(key: string): void;
  onField(key: string): void;
  onText(text: string): void;
  onCloseField(): void;
  onSendField(): void;
}

/** The multi-select's primary, from the prompt's own button: "Next ›", or
 * "Submit" on the last question (no arrow: nothing comes after it). */
export function navLabel(button: string | null | undefined): string {
  const b = String(button || "").trim() || "Next";
  return /^submit$/i.test(b) ? b : b + " ›";
}

/** Claude's question prompt, one step: its tabs (done ✓, the shown one
 * lit, Submit last), the review's answers, the options with their
 * descriptions — a press (single), a box (multi), a field ("Type
 * something", "Chat about this") — then the nav row in the house
 * `.modal-actions` style: Back on the left, and the step's ONE primary on the
 * right — Next (or the prompt's own `button`, "Submit" on the last question)
 * for a multi-select, "Submit answers" beside a plain Cancel on the review
 * (a confirmation, not a list of options: no digit badges there, though 1 / 2
 * still press them) — with the small "Cancel the question" elsewhere. Pure:
 * the panel owns the flow. */
export function SelectView({ flow, primaryRef, fieldRef, onAct, onToggle, onField, onText, onCloseField, onSendField }: SelectViewProps) {
  const d = flow.dialog;
  const stage = selectStage(d);
  const steps = d.steps || [];
  const step = d.step ?? 0;
  const busy = flow.busy;
  const words = flow.field ? d.options.find((o) => o.key === flow.field) : undefined;
  // The review's two answers are its nav buttons; anything else it offers
  // stays an option.
  const submit = stage === "review" ? d.options.find((o) => o.kind === "yes") : undefined;
  const cancel = stage === "review" ? d.options.find((o) => o.kind === "no") : undefined;
  const opts = d.options.filter((o) => o !== submit && o !== cancel);
  // The one the keyboard lands on: Next (multi), Submit answers (review),
  // else the first option that is a press.
  const prim = stage === "single" ? opts.find((o) => !takesWords(o))?.key || "" : "";
  const label = (o: DialogOption) => (
    <span className="ask-opt-text">
      <span className="ask-opt-label">{o.label}</span>
      {o.desc && <span className="ask-opt-desc">{o.desc}</span>}
    </span>
  );
  return (
    <div className="ask-select" data-stage={stage} aria-busy={busy || undefined}>
      {steps.length > 1 && (
        <ol className="ask-tabs" aria-label="Questions">
          {steps.map((s, i) => (
            <li
              key={i}
              className={"ask-tab" + (i === step ? " active" : "") + (s.done ? " done" : "")}
              aria-current={i === step ? "step" : undefined}
            >
              {s.done && i !== step && <Icon name="check" size={12} />}
              {s.done && i !== step ? " " : ""}
              {s.label || (s.submit ? "Submit" : "Question " + (i + 1))}
            </li>
          ))}
        </ol>
      )}
      {stage === "review" && !!d.review?.length && (
        <dl className="ask-review">
          {d.review.map((r, i) => (
            <div key={i} style={{ display: "contents" }}>
              <dt>{r.question}</dt>
              <dd>{r.answer || "—"}</dd>
            </div>
          ))}
        </dl>
      )}
      {opts.length > 0 && (
        <div className="ask-opts" role="group" aria-label="Answers">
          {opts.map((o) => {
            const box = stage === "multi" && isBox(o) && !takesWords(o);
            const on = !!flow.checked[o.key];
            return (
              <button
                key={o.key}
                ref={o.key === prim ? primaryRef : undefined}
                type="button"
                role={box ? "checkbox" : undefined}
                aria-checked={box ? on : undefined}
                className={"ask-opt" + (o.key === prim ? " is-default" : "") + (flow.field === o.key ? " picked" : "")}
                data-key={o.key}
                data-kind={o.kind}
                disabled={busy}
                title={"Press " + o.key + ": " + o.label}
                onClick={() => (takesWords(o) ? onField(o.key) : box ? onToggle(o.key) : onAct({ type: "pick", key: o.key }))}
              >
                <span className="k">{o.key}</span>
                {box && <span className="ask-box" aria-hidden="true" />}
                {label(o)}
              </button>
            );
          })}
        </div>
      )}
      {words && (
        <div className="ask-sel-field">
          <textarea
            ref={fieldRef}
            id="ask-select-field"
            className="ask-answer"
            rows={2}
            placeholder={words.kind === "chat" ? "What to talk about — it goes to the session…" : "Your answer…"}
            aria-label={words.label}
            spellCheck
            disabled={busy}
            value={flow.text}
            onChange={(e) => onText(e.currentTarget.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape" && !flow.text) {
                e.preventDefault();
                e.stopPropagation();
                onCloseField();
                return;
              }
              if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
              e.preventDefault();
              onSendField();
            }}
          />
          <button className="btn btn-primary btn-sm" type="button" id="ask-select-send" disabled={busy || !flow.text.trim()} onClick={onSendField}>
            {words.kind === "chat" ? "Send" : "Answer"}
          </button>
        </div>
      )}
      <div className="ask-sel-nav modal-actions">
        {step > 0 && (
          <button className="btn btn-secondary" type="button" id="ask-select-back" disabled={busy} onClick={() => onAct({ type: "prev" })}>
            ‹ Back
          </button>
        )}
        {!cancel && (
          <button type="button" className="linklike ask-cancel-q" disabled={busy} onClick={() => onAct({ type: "cancel" })}>
            Cancel the question
          </button>
        )}
        <span className="ask-sel-sp" />
        {busy && <span className="ask-state">sending…</span>}
        {cancel && (
          <button className="btn btn-secondary" type="button" id="ask-select-cancel" disabled={busy} title={"Press " + cancel.key} onClick={() => onAct({ type: "pick", key: cancel.key })}>
            {cancel.label}
          </button>
        )}
        {submit && (
          <button
            className="btn btn-primary"
            type="submit"
            id="ask-select-submit"
            ref={primaryRef}
            disabled={busy}
            title={"Enter, or press " + submit.key}
            onClick={() => onAct({ type: "pick", key: submit.key })}
          >
            {submit.label}
          </button>
        )}
        {stage === "multi" && (
          <button className="btn btn-primary" type="submit" id="ask-select-next" ref={primaryRef} disabled={busy} onClick={() => onAct({ type: "next" })}>
            {navLabel(d.button)}
          </button>
        )}
      </div>
    </div>
  );
}

