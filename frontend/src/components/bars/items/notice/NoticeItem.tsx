/** The bottom bar's notice line (judge 6 newcomer 3): a failure that went
 * to the bell without being seen — the corner card was up, or its place in
 * the corner waited — shows here as one line, "Couldn't push api-auth · in
 * the bell", so it is not missed while nothing more covers the panes. A
 * click opens the bell. It goes when the bell is opened, or after a while
 * (the bell keeps it). What you did yourself ("3 of 3 sessions got it")
 * shows here the same way, in the plain colour and for less long: it went to
 * the bell unseen, and a press must never look as if nothing happened. News
 * of other sessions stays in the bell only. Reads the one toast store (components/ui/Toast). */

import { useSyncExternalStore } from "react";
import { toastStore, type FoldWhy, type ToastItem, type ToastStore } from "../../../ui/Toast";
import { BarButton } from "../../BarItem";
import { registerBarItem } from "../../registry";
import "./noticeItem.css";

export const NOTICE_ITEM_ID = "bottom.notice";
/** How long the line stays when the bell is not opened. */
export const NOTICE_MS = 30_000;

/** How long your own action's line stays. */
export const NOTICE_SAID_MS = 6_000;

/** The folds that were never on screen. */
const UNSEEN: readonly FoldWhy[] = ["card", "wait", "full"];

/** The line's words for a failure, or the answer to your own action, that
 * went to the bell unseen; "" for any other fold. */
export function noticeWords(item: Pick<ToastItem, "title" | "stays" | "said">, why: FoldWhy): string {
  return (item.stays || item.said) && UNSEEN.includes(why) ? item.title : "";
}

/** The line's own store: set by the toast store's folds, cleared when the
 * bell is opened (the store's folded list empties) or after NOTICE_MS. */
export function createNoticeLine(store: ToastStore = toastStore, ms = NOTICE_MS) {
  let text = "";
  let failed = false;
  let timer: ReturnType<typeof setTimeout> | null = null;
  const listeners = new Set<() => void>();
  const set = (t: string) => {
    if (t === text) return;
    text = t;
    listeners.forEach((fn) => fn());
  };
  store.onFold((item, why) => {
    const words = noticeWords(item, why);
    // A failure's line is not pushed off by a report.
    if (!words || (text && failed && !item.stays)) return;
    if (text === words && failed !== !!item.stays) text = "";
    failed = !!item.stays;
    set(words);
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => set(""), failed ? ms : Math.min(ms, NOTICE_SAID_MS));
  });
  store.subscribe(() => {
    if (text && !store.folded().length) set("");
  });
  return {
    get: () => text,
    failed: () => failed,
    clear: () => set(""),
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

export const noticeLine = createNoticeLine();

export function NoticeItem() {
  const text = useSyncExternalStore(noticeLine.subscribe, noticeLine.get, noticeLine.get);
  if (!text) return null;
  const failed = noticeLine.failed();
  return (
    <BarButton
      label={text + " · in the bell"}
      icon={failed ? "st-failed" : "check"}
      className={"mf-notice-item" + (failed ? " is-failed" : "")}
      onClick={() => {
        noticeLine.clear();
        document.dispatchEvent(new CustomEvent("mf-open-bell"));
      }}
    >
      {text}
    </BarButton>
  );
}

registerBarItem({
  id: NOTICE_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 50,
  label: "What went to the bell unseen",
  render: NoticeItem,
});
