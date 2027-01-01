/** One toast look (SPEC §4.7, T-027): every toast is drawn by ui/Toast —
 * bottom-right, a state icon, a bold line, a muted line, one action, ×.
 *
 * lib/toast keeps its call shape (`toast(msg, opts)`: the extension API and
 * every caller use it); once EventToasts mounts the stack it installs this
 * file's sink, and each of those calls becomes a ui/Toast item here. Before
 * that (a test, a page with no stack) lib/toast draws its own slots. */

import { TOAST_ACTION_MS, TOAST_MAX, TOAST_MS, isAnswerToast, toastStore, weighty, type ToastInput, type ToastStore } from "../components/ui/Toast";
import type { IconName } from "../icons";
import { looksLikeError, setToastSink, type ToastOpts } from "./toast";

/** A lib/toast call's options, plus what ui/Toast can say besides. */
export interface LookOpts extends ToastOpts {
  /** A state glyph (`st-landed`, `st-asks`…); a plain check, drawn neutral,
   * when left out — `st-failed` for an error. */
  icon?: IconName;
  /** The same id again replaces that toast in place. */
  id?: string;
  /** The muted line. Left out, a message "Bold — muted" is split at its
   * first spaced dash. */
  message?: string;
  /** A link under the muted line (ui/Toast `link`). */
  link?: { label: string; onClick(): void };
}

/** "api-auth: Question — “Which port?”" → bold "api-auth: Question", muted
 * "“Which port?”". A message with no spaced dash is all bold. */
export function splitLine(msg: string): { title: string; message?: string } {
  const text = String(msg || "");
  const i = text.indexOf(" — ");
  if (i <= 0) return { title: text };
  const title = text.slice(0, i).trim();
  const message = text.slice(i + 3).trim();
  return message ? { title, message } : { title: text };
}

/** How long a failure stays up at least, and at most, before it goes to
 * the bell (judge 6 newcomer 3: one stayed up for minutes). */
export const ERROR_MS = 12000;
export const ERROR_MAX_MS = 20000;

/** How long it stays: the caller's, else ui/Toast's (4 s, 8 s with
 * something to press), longer for a long line (~22 characters a second),
 * never over 10 s. A failure stays 12 s, longer for a long one (never over
 * 20 s), then goes to the bell. */
export function lookDuration(msg: string, o: Pick<LookOpts, "duration" | "action" | "onClick" | "error"> = {}): number {
  if (o.duration) return o.duration;
  const read = 600 + 45 * String(msg || "").length;
  if (o.error) return Math.min(ERROR_MAX_MS, Math.max(ERROR_MS, read * 1.5));
  const floor = o.action || o.onClick ? TOAST_ACTION_MS : TOAST_MS;
  return Math.min(10000, Math.max(floor, read));
}

/** A lib/toast call as a ui/Toast item. A whole-toast click (the older
 * shape) becomes the toast's one action, "Open". */
export function toastInput(msg: string, o: LookOpts = {}): ToastInput {
  const err = o.error ?? looksLikeError(msg);
  const parts = o.message !== undefined ? { title: String(msg || ""), message: o.message || undefined } : splitLine(msg);
  const action = o.action
    ? { label: o.action.label, onRun: o.action.onClick }
    : o.onClick
      ? { label: "Open", onRun: o.onClick }
      : undefined;
  return {
    ...(o.id ? { id: o.id } : {}),
    ...(o.press ? { press: true } : {}),
    // The answer to something done here: never lost in the bell unseen
    // (components/bars/items/notice).
    said: true,
    icon: o.icon ?? (err ? "st-failed" : "check"),
    ...parts,
    ...(action ? { action } : {}),
    ...(o.link ? { link: { label: o.link.label, onRun: o.link.onClick } } : {}),
    duration: lookDuration(msg, { ...o, error: err }),
    // Something failed or was not done: it wraps, stays longer, then waits
    // in the bell.
    ...(err ? { stays: true } : {}),
  };
}

/** The corner card (a question from a session you can't see) is up. */
export function cornerCardUp(): boolean {
  return typeof document !== "undefined" && !!document.querySelector?.(".corner-card");
}

/** Put a toast up. While the corner card is up, a toast with no Undo goes
 * straight to the bell (judge 6 newcomer 3: never more than one thing over
 * the panes; it also shows as one line in the bottom bar,
 * components/bars/items/notice). Otherwise the same words already on screen
 * are replaced in place (one copy, its timer restarted); with the stack
 * full, a toast with nothing to press steps aside so the newest is seen —
 * an Undo or a failure is never dropped (ui/Toast puts it in the bell). */
export function showToast(input: ToastInput, store: ToastStore = toastStore, card: boolean = cornerCardUp()): string {
  const shown = store.shown();
  // An answer's own toast shows whatever is up: the person just pressed it.
  if (card && !input.action && !isAnswerToast(input.id) && !(input.id && shown.some((t) => t.id === input.id))) return store.toBell(input, "card");
  if (input.id && shown.some((t) => t.id === input.id)) return store.show(input);
  const same = shown.find((t) => t.title === input.title && (t.message || "") === (input.message || ""));
  if (same) return store.show({ ...input, id: same.id });
  if (shown.length >= TOAST_MAX) {
    // Never a failure the person has not dismissed: with only those and
    // Undos up, the newest folds into the bell (ui/Toast).
    // nor an answer's own toast (ui/Toast weighty).
    const old = shown.find((t) => !weighty(t));
    if (old) store.dismiss(old.id);
  }
  return store.show(input);
}

/** Say it: `toast(msg, opts)`'s twin with an icon and an id. */
export function say(msg: string, o: LookOpts = {}, store: ToastStore = toastStore): string {
  return showToast(toastInput(msg, o), store);
}

/** Take down the toast saying exactly `msg` (lib/toast retractToast). */
export function retractSaid(msg: string, store: ToastStore = toastStore): void {
  for (const t of store.shown()) {
    if (t.title === msg || (t.message && t.title + " — " + t.message === msg)) store.dismiss(t.id);
  }
}

/** Route every lib/toast call to ui/Toast; returns the undo. */
export function installToastLook(store: ToastStore = toastStore): () => void {
  setToastSink({ show: (msg, o) => void say(msg, o, store), retract: (msg) => retractSaid(msg, store) });
  return () => setToastSink(null);
}

/** "Shipping failed on release-notes: failed to open a pull request: gh:
 * not available": the reason is in the toast, not only on Routes (judge 4
 * daily 5). */
export function shipFailedToast(name: string, reason: string, told: boolean): string {
  const why = String(reason || "").trim();
  return "Shipping failed on " + name + (why ? ": " + why : "") + (told ? " — the agent was told what failed" : "");
}
