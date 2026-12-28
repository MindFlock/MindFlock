/** The bottom bar's notice line (judge 6 newcomer 3): a failure that went
 * to the bell without being seen — the corner card was up, or its place in
 * the corner waited — shows here as one line, "Couldn't push api-auth · in
 * the bell", so it is not missed while nothing more covers the panes. A
 * click opens the bell. It goes when the bell is opened, or after a while
 * (the bell keeps it). Reads the one toast store (components/ui/Toast). */

import { useSyncExternalStore } from "react";
import { toastStore, type FoldWhy, type ToastItem, type ToastStore } from "../../../ui/Toast";
import { BarButton } from "../../BarItem";
import { registerBarItem } from "../../registry";
import "./noticeItem.css";

export const NOTICE_ITEM_ID = "bottom.notice";
/** How long the line stays when the bell is not opened. */
export const NOTICE_MS = 30_000;

/** The folds that were never on screen. */
const UNSEEN: readonly FoldWhy[] = ["card", "wait", "full"];

/** The line's words for a failure that went to the bell unseen; "" for any
 * other fold (a report, or one already seen). */
export function noticeWords(item: Pick<ToastItem, "title" | "stays">, why: FoldWhy): string {
  return item.stays && UNSEEN.includes(why) ? item.title : "";
}

/** The line's own store: set by the toast store's folds, cleared when the
 * bell is opened (the store's folded list empties) or after NOTICE_MS. */
export function createNoticeLine(store: ToastStore = toastStore, ms = NOTICE_MS) {
  let text = "";
  let timer: ReturnType<typeof setTimeout> | null = null;
  const listeners = new Set<() => void>();
  const set = (t: string) => {
    if (t === text) return;
    text = t;
    listeners.forEach((fn) => fn());
  };
  store.onFold((item, why) => {
    const words = noticeWords(item, why);
    if (!words) return;
    set(words);
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => set(""), ms);
  });
  store.subscribe(() => {
    if (text && !store.folded().length) set("");
  });
  return {
    get: () => text,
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
  return (
    <BarButton
      label={text + " · in the bell"}
      icon="st-failed"
      className="mf-notice-item"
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
  label: "A failure in the bell",
  render: NoticeItem,
});
