/** ui/Toast — THE toast (SPEC §4.7): bottom-right, 340 px wide.
 *
 *   [icon]  Bold line                      [Action]  [×]
 *           muted line
 *   ───────────────────────────── (the time left to press the action)
 *
 *  - The icon is a state glyph (colour only where the state has one: a
 *    toast that only reports — Sent, Started, Saved — stays neutral).
 *  - One action at most ("Undo", "Open"). A toast with one shows a thin
 *    timer line along its foot: the time left to press it. Pointer or focus
 *    on the toast holds the timer. A `link` is a quiet second way on, under
 *    the words ("mac-mini in Settings").
 *  - Its words wrap to three lines at most (judge 7 newcomer 3: one line
 *    cut "Nothing to take back. Z takes back N…"); words that still do not
 *    fit show whole on hover (the toast's title) and the toast goes to the
 *    bell when its time is up, where every word is.
 *  - A toast that says something failed or was not done (`stays`) stays
 *    longer than the others; when its time is up it goes to the bell, where
 *    it stays (judge 6 newcomer 3: it stayed up for minutes over the
 *    panes).
 *  - One on screen at a time (judge 6 newcomer 3: never more than one
 *    thing over the panes). A newer Undo or failure takes the place, and
 *    the one it replaces goes to the bell with its button; a newer report
 *    replaces an older report; a report never pushes an Undo or a failure
 *    off: it goes to the bell itself. The bell listens with `store.onFold`.
 *  - While a toast shows and others wait in the bell, it ends in one line,
 *    "2 more · see them", which opens the bell. With no toast up the line
 *    goes too (the bell's badge says it).
 *  - A toast whose place in the corner stack waits (the corner card is up,
 *    or a warning has the one place) goes to the bell after a moment rather
 *    than wait unseen — an Undo excepted: the corner always makes room for
 *    it (lib/cornerStack).
 *
 * The store is plain (no React, no Zustand) so code outside components can
 * call it; `ToastStack` draws it. This is the look; deduping which events
 * deserve a toast stays with whoever calls `show`.
 *
 *   toastStore.show({ title: "Closed api-auth", message: "Its branch stays.",
 *                     action: { label: "Undo", onRun: reopen } });
 *   …
 *   <ToastStack />   // once, at the app root
 */

import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Icon, type IconName } from "../../icons";
import { Button } from "./Button";
import { ANSWER_BUTTONS, toastRoom } from "./toastRoom";
import { useCornerShown } from "../corner/CornerStack";
import "./dialog.css";
import "./toast.css";

/** How many toasts show at once; the rest fold into the bell. */
export const TOAST_MAX = 1;
/** How long a toast with no Undo may wait for its place in the corner
 * before it goes to the bell instead. */
export const TOAST_WAIT_MS = 1200;
/** How long a toast stays: a report, and one you can still act on. */
export const TOAST_MS = 4000;
export const TOAST_ACTION_MS = 8000;

export interface ToastAction {
  /** "Undo", "Open". */
  label: string;
  onRun(): void;
}

export interface ToastItem {
  /** Set by the store when left out. */
  id: string;
  /** A state glyph; defaults to `check`, drawn neutral. */
  icon?: IconName;
  /** The bold line. */
  title: string;
  /** The muted line. */
  message?: string;
  action?: ToastAction;
  /** A link under the muted line: where to look next. */
  link?: ToastAction;
  /** Milliseconds on screen; defaults to TOAST_MS, or TOAST_ACTION_MS with an action. */
  duration?: number;
  /** It says something failed or was not done: its words wrap, it stays
   * longer (its `duration`), and when its time is up it goes to the bell
   * rather than away. */
  stays?: boolean;
  /** It answers something the person just did here (lib/toastLook): sent to
   * the bell unseen, it shows as the bottom bar's one line. */
  said?: boolean;
  /** An answer's own toast at the press itself (lib/answerToast): it takes
   * the place from another answer's toast. A later step of an answer
   * (pushed, the PR opened) does not: see placeToast. */
  press?: boolean;
}

export type ToastInput = Omit<ToastItem, "id"> & { id?: string };

/** It matters after it leaves the screen: an Undo (or another action) or a
 * failure. A plain report ("Started api-auth") does not. */
export function weighty(t: Pick<ToastItem, "action" | "stays"> & { id?: string }): boolean {
  return !!t.action || !!t.stays || isAnswerToast(t.id);
}

/** An answer's one toast (lib/answerToast `answerToastId`: "answer:" and
 * the session): the press, the reply and each step of what it did update it
 * in place. It keeps its place like an Undo: never folded into the bell
 * because the corner card is up, its place waits or the stack is full, so
 * it never hides under "N more" (owner's walk, update 5). */
export const ANSWER_TOAST_PREFIX = "answer:";
export function isAnswerToast(id: string | undefined): boolean {
  return !!id && id.startsWith(ANSWER_TOAST_PREFIX);
}

/** Where a new toast goes: onto the stack while it has room. Full, an Undo
 * or a failure takes the oldest one's place (`out`: to the bell when it
 * matters, else it just leaves); a report goes into the bell itself
 * (`folded`), so it never pushes an Undo off. */
export function placeToast(
  shown: readonly ToastItem[],
  item: ToastItem,
  max = TOAST_MAX
): { shown: ToastItem[]; folded: ToastItem | null; out: ToastItem | null } {
  if (shown.length < max) return { shown: [...shown, item], folded: null, out: null };
  const plainOut = shown.find((t) => !weighty(t));
  if (!weighty(item) && !plainOut) return { shown: [...shown], folded: item, out: null };
  const out = plainOut ?? shown[0];
  // A later step of an answer whose toast is no longer up never takes the
  // place of another answer's toast: the person may have just pressed that
  // one, and it would leave and come back as a second toast (the walk: the
  // first ship's "Pushed" took the third ship's place, whose reply then
  // took it back). That step waits in the bell. A press takes the place.
  if (!plainOut && isAnswerToast(item.id) && !item.press && isAnswerToast(out.id)) {
    return { shown: [...shown], folded: item, out: null };
  }
  return { shown: [...shown.filter((t) => t !== out), item], folded: null, out };
}

/** Why a toast went to the bell: there was no room (`full`), a newer
 * failure or Undo took its place (`older`), the corner card was up
 * (`card`), its place in the corner waited (`wait`), or its time was up
 * (`expired`). Only the first four were never seen. */
export type FoldWhy = "full" | "older" | "card" | "wait" | "expired";

/** The line under the stack while toasts wait in the bell: "2 more · see
 * them" ("" with none). */
export function moreLine(folded: number): string {
  return folded > 0 ? folded + " more · see them" : "";
}

/** How long a toast stays up. */
export function toastDuration(item: Pick<ToastItem, "duration" | "action">): number {
  return item.duration ?? (item.action ? TOAST_ACTION_MS : TOAST_MS);
}

export interface ToastStore {
  show(item: ToastInput): string;
  dismiss(id: string): void;
  /** The toasts on screen, oldest first. */
  shown(): readonly ToastItem[];
  /** The toasts that went to the bell, oldest first. */
  folded(): readonly ToastItem[];
  /** A toast on screen goes to the bell (its time is up, or its place in
   * the corner waited). */
  fold(id: string, why: FoldWhy): void;
  /** A new toast goes straight to the bell (the corner card is up). */
  toBell(item: ToastInput, why: FoldWhy): string;
  /** The bell takes these; it gets every toast that did not fit. */
  onFold(fn: (item: ToastItem, why: FoldWhy) => void): () => void;
  /** The bell read them: empties `folded()`. */
  clearFolded(): void;
  subscribe(fn: () => void): () => void;
}

export function createToastStore(max = TOAST_MAX): ToastStore {
  let shown: readonly ToastItem[] = [];
  let folded: readonly ToastItem[] = [];
  let seq = 0;
  const listeners = new Set<() => void>();
  const foldListeners = new Set<(item: ToastItem, why: FoldWhy) => void>();
  const emit = () => listeners.forEach((fn) => fn());
  const toFolded = (t: ToastItem, why: FoldWhy) => {
    folded = [...folded, t];
    foldListeners.forEach((fn) => fn(t, why));
  };
  return {
    show(input) {
      const item: ToastItem = { ...input, id: input.id ?? "toast-" + ++seq };
      // The same id again replaces that toast in place (no second copy).
      if (shown.some((t) => t.id === item.id)) {
        shown = shown.map((t) => (t.id === item.id ? item : t));
        emit();
        return item.id;
      }
      // One that went to the bell comes back on screen as itself: its older
      // words leave "N more", so one answer is never two notices (an answer's
      // next step after its first words' time was up).
      if (input.id && folded.some((t) => t.id === item.id)) folded = folded.filter((t) => t.id !== item.id);
      // A new failure folds the older ones into the bell: only the newest
      // is full size (foldOlderFailures).
      const older = item.stays ? shown.filter((t) => t.stays) : [];
      if (older.length) shown = shown.filter((t) => !t.stays);
      const next = placeToast(shown, item, max);
      shown = next.shown;
      for (const t of older) toFolded(t, "older");
      if (next.out && weighty(next.out)) toFolded(next.out, "older");
      if (next.folded) toFolded(next.folded, "full");
      emit();
      return item.id;
    },
    fold(id, why) {
      const t = shown.find((x) => x.id === id);
      if (!t) return;
      shown = shown.filter((x) => x.id !== id);
      toFolded(t, why);
      emit();
    },
    toBell(input, why) {
      const item: ToastItem = { ...input, id: input.id ?? "toast-" + ++seq };
      shown = shown.filter((t) => t.id !== item.id);
      toFolded(item, why);
      emit();
      return item.id;
    },
    dismiss(id) {
      if (!shown.some((t) => t.id === id)) return;
      shown = shown.filter((t) => t.id !== id);
      emit();
    },
    shown: () => shown,
    folded: () => folded,
    onFold(fn) {
      foldListeners.add(fn);
      return () => foldListeners.delete(fn);
    },
    clearFolded() {
      if (!folded.length) return;
      folded = [];
      emit();
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

/** The app's one toast store. */
export const toastStore = createToastStore();

/** Read a store's toasts in a component. */
export function useToasts(store: ToastStore = toastStore) {
  const shown = useSyncExternalStore(store.subscribe, store.shown, store.shown);
  const folded = useSyncExternalStore(store.subscribe, store.folded, store.folded);
  return { shown, folded };
}

/** The toast's words in full: the bold line, then the muted one. */
export function toastText(item: Pick<ToastItem, "title" | "message">): string {
  return item.title + (item.message ? " — " + item.message : "");
}

/** Whether a line-clamped block hides words (its text runs past its box). */
function wordsCut(el: HTMLElement): boolean {
  return el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
}

const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** One toast. Its timer runs while nothing holds it (pointer, focus). A
 * failure's time ends in the bell (`onFold`, else it is dismissed), and a
 * toast with no Undo whose place in the corner waits goes there too. */
export function Toast({ item, onDismiss, onFold }: { item: ToastItem; onDismiss(): void; onFold?(why: FoldWhy): void }) {
  // While its place in the corner stack waits, it is unseen: its timer holds
  // (an Undo stays up its full time once it shows; first-time judge, finding 7).
  const onScreen = useCornerShown();
  const ms = toastDuration(item);
  const left = useRef(ms);
  const since = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const held = useRef({ pointer: false, focus: false, wait: !onScreen });
  const dismiss = useRef(onDismiss);
  dismiss.current = onDismiss;
  const fold = useRef(onFold);
  fold.current = onFold;
  // Words past the third line: the whole text is the toast's title, and
  // the bell keeps it once its time is up.
  const words = useRef<HTMLDivElement | null>(null);
  const [cut, setCut] = useState(false);
  const cutNow = useRef(false);
  cutNow.current = cut;
  const timeUp = () => {
    if (item.stays && fold.current) fold.current("expired");
    else if (cutNow.current && fold.current) fold.current("expired");
    else dismiss.current();
  };

  const stop = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };
  const start = () => {
    stop();
    since.current = Date.now();
    timer.current = setTimeout(timeUp, Math.max(0, left.current));
  };
  const hold = (what: "pointer" | "focus" | "wait", on: boolean) => {
    const was = held.current.pointer || held.current.focus || held.current.wait;
    held.current[what] = on;
    const now = held.current.pointer || held.current.focus || held.current.wait;
    if (now && !was) {
      left.current -= Date.now() - since.current;
      stop();
    } else if (!now && was) start();
  };

  useBeforePaint(() => {
    const el = words.current;
    setCut(!!el && Array.from(el.querySelectorAll<HTMLElement>(".ui-toast-title, .ui-toast-msg")).some(wordsCut));
  }, [item.title, item.message]);

  useEffect(() => {
    left.current = ms;
    if (!held.current.wait) start();
    return stop;
    // Restart only when the toast itself changes (same id shown again).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [item]);

  useEffect(() => {
    hold("wait", !onScreen);
    // Its place waits (the corner card is up, a warning has the place):
    // after a moment it goes to the bell rather than wait unseen. An Undo
    // waits for its place (the corner makes room for one).
    if (onScreen || item.action || isAnswerToast(item.id) || !fold.current) return;
    const t = setTimeout(() => fold.current?.("wait"), TOAST_WAIT_MS);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onScreen]);

  const alert = item.icon === "st-failed" || item.icon === "st-offline";
  return (
    <div
      ref={words}
      className={"ui-toast" + (item.action ? " has-action" : "") + (item.stays ? " is-stays" : "") + (cut ? " is-cut" : "")}
      data-toast-id={item.id}
      role={alert ? "alert" : "status"}
      title={cut ? toastText(item) : undefined}
      onPointerEnter={() => hold("pointer", true)}
      onPointerLeave={() => hold("pointer", false)}
      onFocus={() => hold("focus", true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) hold("focus", false);
      }}
    >
      <Icon name={item.icon ?? "check"} size={16} className="ui-toast-icon" />
      <b className="ui-toast-title">{item.title}</b>
      {item.action ? (
        <Button
          variant="ghost"
          size="sm"
          className="ui-toast-action"
          aria-label={item.action.label + ": " + item.title}
          onClick={() => {
            item.action!.onRun();
            onDismiss();
          }}
        >
          {item.action.label}
        </Button>
      ) : (
        <span />
      )}
      <button type="button" className="ui-toast-x" aria-label="Dismiss" title="Dismiss" onClick={onDismiss}>
        <Icon name="x" size={12} />
      </button>
      {item.message ? <span className="ui-toast-msg">{item.message}</span> : null}
      {item.link ? (
        <button
          type="button"
          className="ui-toast-link linklike"
          onClick={() => {
            item.link!.onRun();
            onDismiss();
          }}
        >
          {item.link.label}
        </button>
      ) : null}
      {item.action && !item.stays ? (
        <span className="ui-toast-timer" aria-hidden="true" style={{ animationDuration: ms + "ms" }} />
      ) : null}
    </div>
  );
}

/** How often the stack looks again for a card's Yes or No under it, for a
 * move no DOM change shows (a transition, a scroll). */
const ROOM_LOOK_MS = 100;

/** Keeps the stack off every card's Yes and No (ui/toastRoom): measured in
 * its own corner, then moved, in one step before the frame is painted —
 * as a toast comes, and as a card comes up or changes (a DOM change is
 * seen before anything else runs). */
function useToastRoom(ref: { current: HTMLDivElement | null }, count: number, off = false): void {
  useBeforePaint(() => {
    const el = ref.current;
    if (!el || off) return;
    const place = () => {
      const answers = document.querySelectorAll<HTMLElement>(ANSWER_BUTTONS);
      if (el.style.top || el.style.bottom) {
        el.style.top = "";
        el.style.bottom = "";
      }
      if (!el.childElementCount || !answers.length) return;
      const toasts = Array.from(el.children).map((c) => c.getBoundingClientRect());
      const at = toastRoom(toasts, Array.from(answers).map((b) => b.getBoundingClientRect()), window.innerHeight);
      if (at === "top") {
        el.style.top = "var(--s3)";
        el.style.bottom = "auto";
      } else if (at !== null) el.style.bottom = at + "px";
    };
    place();
    if (!count) return;
    const iv = window.setInterval(place, ROOM_LOOK_MS);
    // Not "style": the stack's own move must not wake it again.
    const seen = new MutationObserver(place);
    seen.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "hidden", "data-size", "data-place"] });
    window.addEventListener("resize", place);
    return () => {
      window.clearInterval(iv);
      seen.disconnect();
      window.removeEventListener("resize", place);
    };
  });
}

/** The stack, bottom-right, and never over a card's Yes or No. Mount once.
 * `inCorner`: drawn in the one corner stack (components/corner), which
 * places it; otherwise it keeps itself off the cards' answers. */
export function ToastStack({ store = toastStore, inCorner = false }: { store?: ToastStore; inCorner?: boolean }) {
  const { shown, folded } = useToasts(store);
  const ref = useRef<HTMLDivElement | null>(null);
  useToastRoom(ref, inCorner ? 0 : shown.length + (folded.length ? 1 : 0), inCorner);
  const more = moreLine(folded.length);
  return (
    <div ref={ref} className="ui-toasts" role="region" aria-label="Notices">
      {shown.map((t) => (
        <Toast key={t.id} item={t} onDismiss={() => store.dismiss(t.id)} onFold={(why) => store.fold(t.id, why)} />
      ))}
      {more && shown.length ? (
        <button
          type="button"
          className="ui-toast-more"
          title="The other notices are in the bell, with their buttons"
          onClick={() => {
            store.clearFolded();
            document.dispatchEvent(new CustomEvent("mf-open-bell"));
          }}
        >
          {more}
        </button>
      ) : null}
    </div>
  );
}
