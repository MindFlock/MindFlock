/** One toast look (SPEC §4.7, T-027): every toast is drawn by ui/Toast —
 * bottom-right, a state icon, a bold line, a muted line, one action, ×.
 *
 * lib/toast keeps its call shape (`toast(msg, opts)`: the extension API and
 * every caller use it); once EventToasts mounts the stack it installs this
 * file's sink, and each of those calls becomes a ui/Toast item here. Before
 * that (a test, a page with no stack) lib/toast draws its own slots. */

import { TOAST_ACTION_MS, TOAST_MAX, TOAST_MS, toastStore, type ToastInput, type ToastStore } from "../components/ui/Toast";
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

/** How long it stays: the caller's, else ui/Toast's (4 s, 8 s with
 * something to press), longer for a long line (~22 characters a second),
 * never over 10 s. */
export function lookDuration(msg: string, o: Pick<LookOpts, "duration" | "action" | "onClick"> = {}): number {
  if (o.duration) return o.duration;
  const floor = o.action || o.onClick ? TOAST_ACTION_MS : TOAST_MS;
  return Math.min(10000, Math.max(floor, 600 + 45 * String(msg || "").length));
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
    icon: o.icon ?? (err ? "st-failed" : "check"),
    ...parts,
    ...(action ? { action } : {}),
    ...(o.link ? { link: { label: o.link.label, onRun: o.link.onClick } } : {}),
    duration: lookDuration(msg, o),
    // Something failed or was not done: it wraps and stays until dismissed.
    ...(err ? { stays: true } : {}),
  };
}

/** Put a toast up. The same words already on screen are replaced in place
 * (one copy, its timer restarted); with the stack full, the oldest toast
 * with nothing to press steps aside so the newest is seen — an Undo or a
 * failure is never pushed off (ui/Toast folds a fourth one into the bell
 * instead). */
export function showToast(input: ToastInput, store: ToastStore = toastStore): string {
  const shown = store.shown();
  if (input.id && shown.some((t) => t.id === input.id)) return store.show(input);
  const same = shown.find((t) => t.title === input.title && (t.message || "") === (input.message || ""));
  if (same) return store.show({ ...input, id: same.id });
  if (shown.length >= TOAST_MAX) {
    // Never a failure the person has not dismissed: with only those and
    // Undos up, the newest folds into the bell (ui/Toast).
    const old = shown.find((t) => !t.action && !t.stays);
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
