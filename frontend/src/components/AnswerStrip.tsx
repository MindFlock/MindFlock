/** The one-click answer to a blocked agent's prompt — shared by the bell's
 * attention item and the Thread tab's worker row. (The rail row's strip
 * retired with 1.0, T-038: the row's state icon and its tile's decision
 * card answer instead.)
 *
 * While the session sits in `clarify` it fetches the dialog the agent is
 * stuck on (GET /dialog, which the provider parses), shows the question and
 * the dialog's OWN options, and a click presses that key as you (POST /answer
 * with the dialog's id). Three rules keep a stray click from doing damage:
 *  - "Always" (yes-and-don't-ask-again) is never the primary button;
 *  - every answer carries `dialog_id`, so if the prompt changed between the
 *    fetch and the click the server refuses (409) and the new one is shown.
 *    The same prompt merely redrawn (a resize re-cuts its lines) is not a
 *    change: the strip re-reads the dialog when its row resizes and right
 *    before a click on a read older than DIALOG_FRESH_MS, and a 409 whose
 *    fresh read is the same prompt (same keys, labels and command) is
 *    retried once under the fresh id (`answerFresh`);
 *  - after a click the strip reads "answered" and stays disabled until the
 *    activity moves on, a NEW dialog id appears, or — the same prompt asked
 *    again (an identical command has an identical id) — the server's
 *    one-answer hold has passed (ANSWERED_HOLD_MS); a double-click cannot
 *    answer the next prompt, and the server refuses a second answer to the
 *    same one inside the hold (409 `dialog_answered`) too;
 *  - for half a second after a prompt appears or becomes ANOTHER prompt
 *    (lib/deckHold `nextShowing`: one only redrawn or read is the same), a
 *    press — key or click — is not taken: it was on its way to what was
 *    there before. The strip dims, and says "This just changed" when it had
 *    replaced a prompt this strip did not answer (`signChange`).
 * An unparsed dialog shows its question and ↗ only: there is nothing it can
 * safely press. Nothing is fetched while the row's activity isn't
 * "clarify", and "not waiting" reads as no dialog, quietly (`?quiet=1`). Keys 1–9 are the HOST's job (only while its row is focused),
 * through the `answerKey` handle on `ref`.
 *
 * Claude's question prompt (kind "select") with boxes to tick or on its
 * review step shows its question and Reply too: the pop-up walks it.
 * A question the agent asked in plain words (`question`, lib/ask.ts) has no
 * key to press: the strip shows it with Reply, which opens its card in Needs
 * you, where the answer block takes the words (w138). The fetching and the
 * answered latch live in `useAnswerStrip`. */

import { logAnswer } from "../lib/answerLog";
import { useEffect, useImperativeHandle, useReducer, useRef, type ReactNode, type Ref } from "react";
import type { Dialog, DialogOption } from "../api/types";
import { useInstances } from "../state/queries";
import { displayName } from "../state/store";
import { errMsg } from "../lib/format";
import { answerFresh, fetchDialog, sameKindOption, whatChanged } from "../lib/flockActions";
import { pushedDialog } from "../lib/askPush";
import { CARD_WORDS, PERMISSION_NO_DOES, cardWordSet, type WordSet } from "../lib/cardFace";
import { defaultPlanChoice, planChoiceWords } from "../lib/planPrompt";
import { isSessionGrant, isTrustPrompt, noQuits, quoteOption, trustWords } from "../lib/promptTruth";
import { instances } from "../lib/sessionActions";
import { askKindLabel, openAsk } from "../lib/ask";
import { normAnswer, type AnswerModel } from "../lib/answerBlock";
import { AnswerBlock } from "./decisions/AnswerBlock";
import { isSelect, selectStage } from "../lib/askSelect";
import { pollWhileVisible } from "./grid/visiblePoll";
import { dialogFace, nextShowing, NOTHING_SHOWN, pressVerdict, signChange, stepGoesOn, type Showing } from "../lib/deckHold";
import { noteStepGoesOn } from "../lib/oneList";
import { useFromPaint } from "../lib/fromPaint";
import { Icon } from "../icons";

/** Where a strip is drawn. "rail" is retired (the row's state icon and its
 * tile's decision card took its place): a strip given it draws nothing. */
export type AnswerVariant = "rail" | "bell" | "thread";
/** The variant that draws nothing any more (see AnswerStrip). */
export const RETIRED_VARIANT: AnswerVariant = "rail";

export interface AnswerStripProps {
  title: string;
  /** The session's live activity; the strip only exists while it is
   * "clarify" — or while `question` is set. */
  activity: string;
  variant: AnswerVariant;
  /** The question the agent asked in plain words (lib/ask.ts), when that is
   * what waits: the strip shows it with Reply (the ask pop-up), no buttons
   * to press. A dialog on screen (clarify) wins over it. */
  question?: string;
  /** Reply — default: open the ask pop-up on this session. */
  onReply?: () => void;
  /** ↗ — open the session's pane. */
  onOpen?: () => void;
  /** Called after a "No…" (kind "no") answer went through: the agent now
   * wants to hear what to do instead. */
  onRedirect?: () => void;
  /** Extra controls at the end of the button row (the Thread's "Let api
   * decide"). */
  children?: ReactNode;
  ref?: Ref<AnswerStripHandle>;
}

export interface AnswerStripHandle {
  /** Press option `key` ("1".."9") as if its button were clicked. false when
   * there is no such option or the strip can't answer right now. */
  answerKey(key: string): boolean;
}

/** While answered, how often to look for a NEW prompt: an agent can go
 * straight from one dialog to the next between two instance polls, and the
 * activity (still "clarify") would never tell us. */
export const ANSWER_RECHECK_MS = 3000;
/** The server's one-answer hold (agent_io.ANSWERED_HOLD_S): inside it a
 * second answer to the same dialog id is refused. Past it, a recheck that
 * still finds that id means the agent asked the SAME prompt again (or the
 * key was lost) — the strip offers its buttons again rather than sitting on
 * "answered" while the worker waits. Measured from when the answer came
 * back, so the server's hold has always run out first. */
export const ANSWERED_HOLD_MS = 4000;
/** After the row (or the window) resizes, how long to let the pane follow
 * and the CLI redraw before reading the dialog again. */
export const RESIZE_SETTLE_MS = 600;

// --- State ------------------------------------------------------------------

export interface StripState {
  dialog: Dialog | null;
  phase: "idle" | "loading" | "ready" | "sending" | "answered";
  /** The option key that was sent (shown while answered). */
  picked: string;
  /** One line under the buttons: the prompt changed, or the answer failed. */
  note: string;
  /** When the answer went through (ms; 0 = not answered). */
  answeredAt: number;
  /** When `dialog` was read (ms; 0 = never): a click on an older read
   * reads it again first. */
  loadedAt: number;
  /** After a stale answer: the answer of the prompt now on screen that
   * means the same ("Send Yes to this one"), when there is one. */
  retry?: { key: string; label: string };
}

export type StripAction =
  | { type: "reset" }
  | { type: "loading" }
  | { type: "loaded"; dialog: Dialog | null; note?: string; now?: number; retry?: StripState["retry"] }
  /** A re-read while the buttons are up (a resize): applied only while
   * "ready", so it never disturbs a click in flight or the answered latch. */
  | { type: "refreshed"; dialog: Dialog | null; now?: number }
  | { type: "sending"; key: string }
  /** `dialog`: the read the key went into, when a fresh one replaced the
   * shown one — the latch must compare rechecks against THAT id. */
  | { type: "answered"; now?: number; dialog?: Dialog }
  | { type: "failed"; note: string };

export const STRIP_INITIAL: StripState = {
  dialog: null,
  phase: "idle",
  picked: "",
  note: "",
  answeredAt: 0,
  loadedAt: 0,
};

export function stripReducer(s: StripState, a: StripAction): StripState {
  switch (a.type) {
    case "reset":
      return STRIP_INITIAL;
    case "loading":
      return { ...s, phase: s.dialog ? s.phase : "loading" };
    case "loaded":
      if (s.phase === "answered" && a.dialog && s.dialog && a.dialog.id === s.dialog.id) {
        // The SAME prompt while answered: inside the hold the keys already
        // went out and the screen just hasn't moved yet — change nothing.
        // Past it, the agent is asking that prompt again.
        const now = a.now ?? Date.now();
        if (!s.answeredAt || now - s.answeredAt < ANSWERED_HOLD_MS) return s;
        return { ...STRIP_INITIAL, dialog: a.dialog, phase: "ready", note: "It's asking again", loadedAt: now };
      }
      if (s.phase === "answered" && !a.dialog) return s;
      return {
        ...STRIP_INITIAL,
        dialog: a.dialog,
        phase: a.dialog ? "ready" : "idle",
        note: a.note || "",
        loadedAt: a.dialog ? (a.now ?? Date.now()) : 0,
        retry: a.dialog ? a.retry : undefined,
      };
    case "refreshed":
      if (s.phase !== "ready") return s;
      // Gone: the prompt was answered elsewhere (the pane, the agent).
      if (!a.dialog) return STRIP_INITIAL;
      // Another id is the same prompt redrawn as often as a new one: keep
      // the note only while the id holds.
      return {
        ...s,
        dialog: a.dialog,
        note: s.dialog && a.dialog.id === s.dialog.id ? s.note : "",
        retry: s.dialog && a.dialog.id === s.dialog.id ? s.retry : undefined,
        loadedAt: a.now ?? Date.now(),
      };
    case "sending":
      return s.phase === "ready" ? { ...s, phase: "sending", picked: a.key, note: "", retry: undefined } : s;
    case "answered":
      return s.phase === "sending"
        ? { ...s, dialog: a.dialog ?? s.dialog, phase: "answered", answeredAt: a.now ?? Date.now() }
        : s;
    case "failed":
      return { ...s, phase: s.dialog ? "ready" : "idle", picked: "", note: a.note };
    default:
      return s;
  }
}

// --- Wording ----------------------------------------------------------------

/** The primary option: the first, unless it is "always" — never primary, so
 * Enter-happy muscle memory can't grant a standing permission. -1 = none. */
export function primaryIndex(options: DialogOption[]): number {
  return options.length && options[0].kind !== "always" ? 0 : -1;
}

/** The CLI's own "don't ask again" option (Claude's "Yes, and don't ask
 * again for uv add commands in …", Codex's "…for these files"). A broader
 * standing option ("allow all edits during this session", "Allow always",
 * aider's "All") is not this. */
const DONT_ASK_AGAIN = /\b(don't|do not) ask again\b/i;
/** A "no" that hands the turn back for what to do instead ("No, and tell
 * Claude what to do differently", "No, suggest changes") — not one that
 * exits, cancels or just refuses. */
const NO_SAY_WHY = /\b(tell|differently|instead|suggest|feedback)\b/i;

/** A permission prompt whose standing option is the CLI's own "don't ask
 * again": the agent wants to run or edit something. Its buttons say what
 * each one grants, in every host. A trust, plan or other prompt — or one
 * whose standing option is broader — keeps the short words. */
export function grantsPair(d?: Pick<Dialog, "question" | "command" | "options" | "kind"> | null): boolean {
  if (!d) return false;
  return (
    askKindLabel("dialog", d) === "Permission" &&
    d.options.some((o) => o.kind === "yes") &&
    d.options.some((o) => o.kind === "always" && DONT_ASK_AGAIN.test(o.label.replace(/’/g, "'")))
  );
}

/** The plan's own reading of option `o` (core/plan_card.py), or null when
 * `d` is no plan prompt. */
function planChoiceOf(d: Partial<Pick<Dialog, "plan">> | null | undefined, o: DialogOption) {
  const choices = d?.plan?.choices;
  return Array.isArray(choices) ? choices.find((c) => c.key === o.key) || null : null;
}

/** A button's label. On a `grantsPair` prompt the buttons say what each
 * grants, each true to the CLI's own option: "Yes, once", "Yes, don't ask
 * again", and "No, say why…" when the CLI's no asks what to do instead
 * (else "No…") — in a simulated A/B (Orla A/B, 20 personas) that beat
 * "Yes / Always / No…" for every one of them. Elsewhere the rail and the
 * bell are narrow, so they say it in one word by kind; the Thread row has
 * room for the meaning of "always". The dialog's full wording always rides
 * in the tooltip. */
export function optionLabel(
  o: DialogOption,
  variant: AnswerVariant,
  d?: (Pick<Dialog, "question" | "command" | "options" | "kind"> & Partial<Pick<Dialog, "plan">>) | null
): string {
  // A plan waiting for a go: each answer by what it does, in every host
  // (the plan card's words; "Always" would not say which way it starts).
  const planned = planChoiceOf(d, o);
  if (planned) return planChoiceWords(planned)[0];
  const grants = grantsPair(d);
  if (o.kind === "yes") return grants ? "Yes, once" : "Yes";
  // One that lasts only this session says so ("Always" would not be true).
  if (o.kind === "always" && isSessionGrant(o)) return variant === "thread" ? "Yes, for this session" : "This session";
  if (o.kind === "always")
    return (grants && DONT_ASK_AGAIN.test(o.label.replace(/’/g, "'"))) || variant === "thread" ? "Yes, don't ask again" : "Always";
  if (o.kind === "no" && noQuits(o)) return "Quit";
  if (o.kind === "no") return grants && NO_SAY_WHY.test(o.label) ? "No, say why…" : "No…";
  const words = o.label.replace(/\s*\(esc\)\s*$/i, "").trim();
  const max = variant === "thread" ? 28 : 10;
  return words.length > max ? words.slice(0, max - 1).trimEnd() + "…" : words;
}

/** A prompt with a plain Yes and a plain No (a permission prompt): the
 * compact card shows exactly those two — No at the left, Yes at the right
 * and the only filled one, in the card word table's words (lib/cardFace) —
 * and every other answer of the prompt in its ⋯ menu. Null for anything
 * else (a choice, a trust prompt): its own answers stay as numbered rows. */
export function yesNoPair(d: Pick<Dialog, "options" | "kind" | "parsed"> & Partial<Pick<Dialog, "plan">>): { yes: DialogOption; no: DialogOption; rest: DialogOption[] } | null {
  if (!d.parsed || d.kind === "select") return null;
  if (d.plan && Array.isArray(d.plan.choices)) {
    // A plan: Yes is its careful start and No is Keep planning (the plan
    // card's pair); a plan that offers only standing starts keeps its rows.
    const first = defaultPlanChoice(d.plan.choices);
    const keep = d.plan.choices.find((c) => c.role === "keep");
    const yes = first && d.options.find((o) => o.key === first.key);
    const no = keep && d.options.find((o) => o.key === keep.key);
    if (!yes || !no) return null;
    return { yes, no, rest: d.options.filter((o) => o !== yes && o !== no) };
  }
  const yes = d.options.find((o) => o.kind === "yes");
  const no = d.options.find((o) => o.kind === "no");
  if (!yes || !no) return null;
  return { yes, no, rest: d.options.filter((o) => o !== yes && o !== no) };
}

/** What the compact card's two buttons say and do, in the chosen word set.
 * The effect lines are the card's own (lib/cardFace), word for word. */
export function pairWords(d: Pick<Dialog, "command"> & Partial<Pick<Dialog, "plan" | "options" | "question">>, set: WordSet = cardWordSet()): { yes: string; yesDoes: string; no: string; noDoes: string } {
  const pair = d.options ? yesNoPair({ parsed: true, options: d.options, plan: d.plan }) : null;
  if (pair && !d.plan && isTrustPrompt(d.question || "", pair.yes)) {
    // A folder-trust gate: its Yes lasts and its No may quit the agent.
    const t = trustWords(pair.yes, pair.no);
    // This pair presses the key alone: a No that stays takes no note here.
    const no = t.quits ? t.no : ["Don't trust it", "It does not work here. " + quoteOption(pair.no)];
    return { yes: t.yes[0], yesDoes: t.yes[1], no: no[0], noDoes: no[1] };
  }
  const py = pair && d.plan && planChoiceOf(d, pair.yes);
  if (pair && py) {
    const [yes, yesDoes] = planChoiceWords(py);
    // This pair presses the key alone (no note rides with it): the agent
    // keeps planning and reads what you type next.
    return { yes, yesDoes, no: "Keep planning", noDoes: "It keeps planning and waits for what you type next. " + quoteOption(pair.no) };
  }
  const [yes, no] = CARD_WORDS.permission[set];
  return {
    yes,
    yesDoes: d.command ? "Runs this one command" : "Answers Yes, this once",
    no,
    noDoes: PERMISSION_NO_DOES,
  };
}

/** The question line. The rail drops the "Do you want to" preamble every
 * permission dialog opens with — next to the command, "proceed?" is the
 * whole question, and the rail has a row's width to say it in. The bell and
 * the Thread have room for the dialog's own words. */
export function questionText(d: Pick<Dialog, "question">, variant: AnswerVariant): string {
  const q = d.question.trim();
  if (variant !== "rail") return q;
  return q.replace(/^(do you want to|would you like to)\s+/i, "") || q;
}

/** "Send “Yes” to this one" — the button after a stale answer. */
export function retryWords(label: string): string {
  return "Send “" + label.replace(/\s*\(esc\)\s*$/i, "").trim() + "” to this one";
}

// --- View -------------------------------------------------------------------

export interface AnswerStripViewProps {
  state: StripState;
  /** The strip's root element (the container watches its size). */
  rootRef?: Ref<HTMLDivElement>;
  variant: AnswerVariant;
  hint?: string;
  onPick(key: string): void;
  onOpen?: () => void;
  children?: ReactNode;
}

/** Pure render of a strip state (the container below owns the fetches). */
export function AnswerStripView({ state, rootRef, variant, hint, onPick, onOpen, children }: AnswerStripViewProps) {
  const d = state.dialog;
  if (!d) return null;
  const q = questionText(d, variant);
  // Nothing to say or press (a dialog not parsed yet, no text): no strip at
  // all, not an empty yellow box — the host row still opens the session.
  if (!q && !d.command && !(d.parsed && d.options.length) && !state.note && !hint && !children) return null;
  const busy = state.phase === "sending" || state.phase === "answered";
  const prim = primaryIndex(d.options);
  const pair = yesNoPair(d);
  const words = pair ? pairWords(d) : null;
  // The two buttons, No first (left) and Yes last (right); else its rows.
  const options = pair ? [pair.no, pair.yes] : d.options;
  const shown = state.phase === "answered" ? d.options.filter((o) => o.key === state.picked) : options;
  const label = (o: DialogOption) => (pair && words ? (o === pair.yes ? words.yes : o === pair.no ? words.no : optionLabel(o, variant, d)) : optionLabel(o, variant, d));
  return (
    <div
      ref={rootRef}
      className={"flock-answer fa-" + variant + (busy ? " is-busy" : "") + (d.parsed ? "" : " is-unparsed")}
      data-dialog={d.id}
      // The host row / bell item navigates on click; a strip click is an
      // answer, never also a "select this session".
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      {(q || d.command) && (
        <div
          className="fa-q"
          title={[d.command, d.question, d.source ? "Asked by the " + d.source : ""].filter(Boolean).join("\n")}
        >
          {d.command && <code>{d.command}</code>}
          {/* The rail is narrow: there the command says it all, and the
              question stays in the tooltip above (judge pass-2 m5). */}
          {d.command && q && variant !== "rail" ? " — " : ""}
          {d.command && variant === "rail" ? null : q}
        </div>
      )}
      <div className="fa-box">
        <div className="fa-btns">
          {d.parsed &&
            shown.map((o) => (
              <button
                key={o.key}
                type="button"
                className={
                  "fa-opt" +
                  (pair ? (o === pair.yes ? " is-default fa-yes" : o === pair.no ? " fa-no" : "") : d.options.indexOf(o) === prim ? " is-default" : "") +
                  (state.picked === o.key ? " picked" : "")
                }
                data-key={o.key}
                data-kind={o.kind}
                disabled={busy}
                title={pair && words ? (o === pair.yes ? words.yesDoes : o === pair.no ? words.noDoes : o.label) + " (the prompt's “" + o.label.replace(/\s*\(esc\)\s*$/i, "") + "”)" : "Press " + o.key + ": " + o.label}
                onClick={() => onPick(o.key)}
              >
                {pair ? o === pair.no && <span className="fa-pencil" aria-hidden="true">✎</span> : <span className="k">{o.key}</span>}
                {label(o)}
              </button>
            ))}
          {/* Every other answer the prompt offers, by its own words. */}
          {d.parsed && pair && pair.rest.length > 0 && state.phase !== "answered" && (
            <details className="fa-more">
              <summary className="fa-more-btn" title="More answers" aria-label="More answers">
                <Icon name="more" size={14} />
              </summary>
              <div className="fa-more-pop" role="group" aria-label="More answers">
                {pair.rest.map((o) => (
                  <button
                    key={o.key}
                    type="button"
                    className="fa-opt fa-more-opt"
                    data-key={o.key}
                    data-kind={o.kind}
                    disabled={busy}
                    title={o.kind === "always" ? "It won't ask for this again" : o.label}
                    onClick={() => onPick(o.key)}
                  >
                    {o.label.replace(/\s*\(esc\)\s*$/i, "")}
                  </button>
                ))}
              </div>
            </details>
          )}
          {state.phase === "answered" && <span className="fa-state">answered</span>}
          {state.phase === "sending" && <span className="fa-state">sending…</span>}
          {/* The Thread row right-aligns its extra controls with ↗. */}
          {variant === "thread" && <span className="fa-sp" />}
          {children}
          {onOpen && (
            <button
              type="button"
              className="fa-open"
              title="Open the prompt"
              aria-label="Open the prompt"
              onClick={() => onOpen()}
            >
              {variant === "thread" ? "Open " : null}
              <Icon name="external" size={12} />
            </button>
          )}
        </div>
        {hint && <div className="fa-hint">{hint}</div>}
        {state.note && (
          <div className="fa-note">
            {state.note}
            {state.retry && state.phase === "ready" && (
              <button type="button" className="linklike fa-retry" data-key={state.retry.key} onClick={() => onPick(state.retry!.key)}>
                {retryWords(state.retry.label)}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** The strip for a question asked in plain words: the question and Reply
 * (the ask pop-up, where it is answered by typing or by voice) — there is
 * no key to press. */
export function AskedInWordsView({
  question,
  variant,
  onReply,
  onOpen,
  asking = "question",
}: {
  question?: string;
  variant: AnswerVariant;
  onReply(): void;
  onOpen?: () => void;
  /** "select": Claude's question prompt, answered in the pop-up too. */
  asking?: "question" | "select";
}) {
  const q = (question || "").trim();
  return (
    <div
      className={"flock-answer fa-" + variant + " is-question"}
      data-asking={asking}
      onClick={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
    >
      <div className="fa-q" title={q || "It asked you a question in its reply"}>
        {q || "It asked you a question in its reply"}
      </div>
      <div className="fa-box">
        <div className="fa-btns">
          <button type="button" className="fa-opt fa-reply is-default" title="Answer it — type or say the reply" onClick={() => onReply()}>
            Reply
          </button>
          {variant === "thread" && <span className="fa-sp" />}
          {onOpen && (
            <button type="button" className="fa-open" title="Open the prompt" aria-label="Open the prompt" onClick={() => onOpen()}>
              {variant === "thread" ? "Open " : null}
              <Icon name="external" size={12} />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// --- Keys -------------------------------------------------------------------

/** Every mounted strip, by session: what `answerKey` presses through. */
const mounted = new Map<string, Set<AnswerStripHandle>>();

/** Press option `key` on a mounted strip showing `title`'s prompt, exactly as
 * a click on its button would (same dialog id, same "answered" latch). For a
 * host that handles 1–9 itself and has no ref to hand — deciding WHEN a key
 * counts (only while its row is focused) stays the host's job. false when no
 * strip for `title` can answer right now. */
export function answerKey(title: string, key: string): boolean {
  for (const h of mounted.get(title) ?? []) if (h.answerKey(key)) return true;
  return false;
}

// --- Container --------------------------------------------------------------

/** The strip's whole life — fetch while `waiting`, the answered latch and
 * the re-checks, the resize re-read, the click — for any host that draws the
 * dialog its own way (the strip below). `pick`
 * presses option `key`; false when it can't right now. */
export function useAnswerStrip(
  title: string,
  waiting: boolean,
  opts: {
    /** Re-run the load when this changes (the row's activity string). */
    activity?: string;
    /** After a "No…" answer went through. */
    onRedirect?: () => void;
    /** After any answer went through (or someone else's did): the key, the
     * option's kind, and the dialog the key went into (when it was this one). */
    onAnswered?: (key: string, kind: string, dialog?: Dialog) => void;
    /** Where this strip is, for the record of answers: the ask pop-up, or
     * a row (the default). */
    from?: "popup" | "row";
  } = {}
) {
  const { activity = "", onRedirect, onAnswered, from = "row" } = opts;
  const [state, dispatch] = useReducer(stripReducer, STRIP_INITIAL);
  const live = useRef(state);
  live.current = state;
  // The newest callbacks, read at answer time (the answer outlives renders).
  const redirect = useRef(onRedirect);
  redirect.current = onRedirect;
  const answeredCb = useRef(onAnswered);
  answeredCb.current = onAnswered;

  // (Re)load whenever the session or its activity changes; anything else
  // clears the strip — including the "answered" latch, which is exactly what
  // "disabled until the activity changes" means.
  useEffect(() => {
    dispatch({ type: "reset" });
    if (!waiting) return;
    const ctl = new AbortController();
    // The prompt the row itself carried (the push): shown at once, with its
    // buttons, while the read below confirms it.
    const pushed = pushedDialog(instances().find((i) => i.title === title)?.asking);
    if (pushed) dispatch({ type: "loaded", dialog: pushed });
    else dispatch({ type: "loading" });
    fetchDialog(title, ctl.signal).then(
      (dialog) => !ctl.signal.aborted && dispatch({ type: "loaded", dialog }),
      () => !ctl.signal.aborted && dispatch({ type: "loaded", dialog: null })
    );
    return () => ctl.abort();
  }, [title, waiting, activity]);

  // Answered but still in clarify: watch for the NEXT prompt — only while
  // the page shows (a hidden window skips its ticks and looks once on return).
  const answered = state.phase === "answered";
  useEffect(() => {
    if (!answered || !waiting) return;
    const ctl = new AbortController();
    const stop = pollWhileVisible(() => {
      fetchDialog(title, ctl.signal).then(
        (dialog) => !ctl.signal.aborted && dispatch({ type: "loaded", dialog }),
        () => {}
      );
    }, ANSWER_RECHECK_MS);
    return () => {
      ctl.abort();
      stop();
    };
  }, [answered, waiting, title]);

  // The row or the window resized: the pane most likely did too, and the
  // CLI re-cut the dialog's lines — read it again once things settle, so a
  // click goes out under the id the server will see.
  const root = useRef<HTMLDivElement>(null);
  const shown = !!state.dialog;
  useEffect(() => {
    if (!waiting || !shown) return;
    const ctl = new AbortController();
    let timer = 0;
    let first = true;
    const settle = () => {
      clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (live.current.phase !== "ready") return;
        fetchDialog(title, ctl.signal).then(
          (dialog) => !ctl.signal.aborted && dispatch({ type: "refreshed", dialog }),
          () => {}
        );
      }, RESIZE_SETTLE_MS);
    };
    window.addEventListener("resize", settle);
    const ro =
      typeof ResizeObserver !== "undefined" && root.current
        ? new ResizeObserver(() => {
            // Its first report is the size it mounted with, not a resize.
            if (first) first = false;
            else settle();
          })
        : null;
    if (ro && root.current) ro.observe(root.current);
    return () => {
      ctl.abort();
      clearTimeout(timer);
      window.removeEventListener("resize", settle);
      ro?.disconnect();
    };
  }, [waiting, shown, title]);

  // When the prompt shown appeared or became another one: one clock for
  // every press, key or click, here and in the pop-up that shares the strip.
  const showing = useRef<Showing>(NOTHING_SHOWN);
  const answeredHere = useRef<Set<string>>(new Set());
  showing.current = nextShowing(showing.current, dialogFace(title, state.dialog), { acted: (k) => answeredHere.current.has(k) });
  useFromPaint(showing);

  const pick = (key: string): boolean => {
    const s = live.current;
    const d = s.dialog;
    const opt = d?.parsed ? d.options.find((o) => o.key === key) : undefined;
    if (!d || !opt || s.phase !== "ready") return false;
    if (pressVerdict(showing.current) !== "take") {
      signChange(root.current, showing.current);
      return false;
    }
    const face = dialogFace(title, d);
    if (face) answeredHere.current.add(face.key);
    dispatch({ type: "sending", key });
    if (stepGoesOn(d, { op: "answer", key })) noteStepGoesOn(title);
    answerFresh(title, key, d, s.loadedAt).then((out) => {
      if (out.kind === "answered") {
        // Written down (lib/answerLog): a Yes already sent cannot be taken
        // back, so History says what was answered, to whom and when.
        // A step with another after it keeps the session listed.
        logAnswer({ title, want: d.command || d.question || "A prompt", answer: opt.label || key, key: "ask:" + title + ":" + d.id, from, goesOn: stepGoesOn(d, { op: "answer", key }) });
        dispatch({ type: "answered", dialog: out.dialog });
        if (opt.kind === "no") redirect.current?.();
        answeredCb.current?.(key, opt.kind, out.dialog);
      } else if (out.kind === "already") {
        // Someone got there first (the bell's strip, the orchestrator):
        // the prompt has its answer — this one is answered too.
        dispatch({ type: "answered" });
        answeredCb.current?.(key, "already");
      } else if (out.kind === "changed") {
        // Never re-send into a prompt nobody has read: show the new one,
        // say what changed, and offer the same answer to it when it has
        // one (a click, on the prompt now shown).
        const again = sameKindOption(d, key, out.dialog);
        dispatch({
          type: "loaded",
          dialog: out.dialog,
          note: out.dialog ? whatChanged(d, out.dialog) : "",
          retry: again ? { key: again.key, label: again.label } : undefined,
        });
      } else {
        dispatch({ type: "failed", note: "Couldn't answer: " + errMsg(out.error) });
      }
    });
    return true;
  };

  /** Read the dialog again now (a 409 elsewhere said it changed); `note`
   * goes under the new one. */
  const reload = (note?: string) => {
    fetchDialog(title).then(
      (dialog) => dispatch({ type: "loaded", dialog, note: dialog ? note : "" }),
      () => {}
    );
  };
  return { state, pick, root, reload, showing };
}

/** A question asked in plain words, as the answer block draws it: its words
 * and a box to answer in. Pure. */
export function wordsModel(question: string): AnswerModel {
  return normAnswer({ shape: "text", title: question, what: {}, why: "", where: "", risk: "", steps: null, multi: false, button: null, review: [], reply: true, answers: [] })!;
}

export function AnswerStrip({ title, activity, variant, question, onOpen, onReply, onRedirect, children, ref }: AnswerStripProps) {
  const { data: instances } = useInstances();
  // The rail's strip retired with 1.0 (SPEC §6.8, T-038): a row says it
  // asks with its state icon, and its tile's decision card (or the stack)
  // answers. Nothing is fetched, drawn or pressed for it.
  const retired = variant === RETIRED_VARIANT;
  // A question in plain words waits on a reply, not a key: nothing to fetch.
  const asksInWords = !retired && question !== undefined && activity !== "clarify";
  const waiting = !retired && activity === "clarify";
  const { state, pick, root } = useAnswerStrip(title, waiting, { activity, onRedirect });
  // A key or a click answers only past the guard (`pick`, lib/deckHold
  // `pressVerdict`): for half a second after the prompt appears or becomes
  // another one, nothing is taken — the press was on its way to something
  // else.
  const keyPick = (key: string) => {
    if (retired) return false;
    return pick(key);
  };
  useImperativeHandle(ref, () => ({ answerKey: keyPick }));
  // The registry holds one stable handle per mount; it reads the newest
  // `pick` (and through it the newest state) at press time.
  const pickNow = useRef(keyPick);
  pickNow.current = keyPick;
  useEffect(() => {
    if (retired) return;
    const h: AnswerStripHandle = { answerKey: (k) => pickNow.current(k) };
    let set = mounted.get(title);
    if (!set) mounted.set(title, (set = new Set()));
    set.add(h);
    return () => {
      set.delete(h);
      if (!set.size && mounted.get(title) === set) mounted.delete(title);
    };
  }, [title, retired]);

  // The one answer block (w138): answered here, never in a window.
  if (asksInWords && question) {
    return <AnswerBlock title={title} model={wordsModel(question)} size="full" />;
  }
  if (asksInWords) {
    return (
      <AskedInWordsView
        question={question}
        variant={variant}
        onReply={onReply ?? (() => openAsk(title))}
        onOpen={onOpen}
      />
    );
  }
  if (!waiting) return null;
  const sd = state.dialog;
  const block = sd?.answer && sd.answer.shape !== "unread" ? sd.answer : null;
  if (block) {
    // Steps or boxes take the whole block; a prompt one press answers is
    // the slim line of numbered answers, with what each allows on hover.
    const full = block.shape === "question" && (block.multi || !!(block.steps && block.steps.of > 1));
    return <AnswerBlock title={title} model={block} size={full ? "full" : "slim"} />;
  }
  // Claude's question prompt that takes more than one press (boxes to tick,
  // the review): the pop-up walks it, step by step.
  if (sd && isSelect(sd) && (sd.multi || selectStage(sd) === "review")) {
    return <AskedInWordsView question={sd.question} variant={variant} asking="select" onReply={onReply ?? (() => openAsk(title))} onOpen={onOpen} />;
  }
  let hint: string | undefined;
  if (variant === "bell") {
    const parent = instances?.find((i) => i.title === title)?.parent;
    if (parent) hint = displayName(parent) + " is waiting on this worker too";
  }
  return (
    <AnswerStripView state={state} rootRef={root} variant={variant} hint={hint} onPick={pick} onOpen={onOpen}>
      {children}
    </AnswerStripView>
  );
}
