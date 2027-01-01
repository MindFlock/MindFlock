// Judge 6 newcomer 3: an error toast, a "Scheduled" toast and the corner
// card covered two panes; a tip opened over the route title being renamed;
// the error stayed up for minutes. Never more than one thing over the panes.
import { describe, expect, it, vi } from "vitest";
import { createToastStore, TOAST_WAIT_MS } from "../components/ui/Toast";
import { showToast, toastInput } from "../lib/toastLook";
import { createNoticeLine, noticeWords, NOTICE_ITEM_ID } from "../components/bars/items/notice/NoticeItem";
import { barItem } from "../components/bars/registry";
import { boxesTouch, nextTip, type TipContext, type TipsProgress } from "../lib/featureTips";
import { code } from "./sourceText";

describe("a failure that goes to the bell unseen shows as one line in the bottom bar", () => {
  it("only a failure, and only one never seen", () => {
    expect(noticeWords({ title: "Couldn't push api-auth", stays: true }, "card")).toBe("Couldn't push api-auth");
    expect(noticeWords({ title: "Couldn't push api-auth", stays: true }, "wait")).toBe("Couldn't push api-auth");
    expect(noticeWords({ title: "Couldn't push api-auth", stays: true }, "expired")).toBe("");
    expect(noticeWords({ title: "Couldn't push api-auth", stays: true }, "older")).toBe("");
    expect(noticeWords({ title: "Scheduled" }, "card")).toBe("");
  });

  it("what you did yourself shows too, for less long, and never over a failure", () => {
    vi.useFakeTimers();
    try {
      const store = createToastStore();
      const line = createNoticeLine(store);
      showToast(toastInput("3 of 3 sessions got it"), store, true);
      expect([line.get(), line.failed()]).toEqual(["3 of 3 sessions got it", false]);
      vi.advanceTimersByTime(6001);
      expect(line.get()).toBe("");
      showToast(toastInput("Couldn't push"), store, true);
      showToast(toastInput("Saved"), store, true);
      expect([line.get(), line.failed()]).toEqual(["Couldn't push", true]);
      // News of another session is the bell's only.
      expect(noticeWords({ title: "api-auth finished" }, "card")).toBe("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("set by the fold, gone when the bell is opened or after its time", () => {
    vi.useFakeTimers();
    try {
      const store = createToastStore();
      const line = createNoticeLine(store, 1000);
      showToast(toastInput("Couldn't open the PR"), store, true);
      expect(line.get()).toBe("Couldn't open the PR");
      store.clearFolded(); // the bell opened
      expect(line.get()).toBe("");
      showToast(toastInput("Couldn't push"), store, true);
      expect(line.get()).toBe("Couldn't push");
      vi.advanceTimersByTime(1001);
      expect(line.get()).toBe("");
    } finally {
      vi.useRealTimers();
    }
  });

  it("is a bottom bar item that opens the bell", () => {
    expect(barItem(NOTICE_ITEM_ID)).toMatchObject({ bar: "bottom", zone: "right" });
    const src = code("components/bars/items/notice/NoticeItem.tsx");
    expect(src).toContain('document.dispatchEvent(new CustomEvent("mf-open-bell"));');
    expect(src).toContain('label={text + " · in the bell"}');
    expect(code("components/bars/BottomBar.tsx")).toContain('import "./items/notice/NoticeItem";');
  });
});

describe("a toast whose place waits goes to the bell; an Undo waits for its place", () => {
  it("after a moment, never an Undo", () => {
    const src = code("components/ui/Toast.tsx");
    expect(TOAST_WAIT_MS).toBeLessThanOrEqual(2000);
    // Nor an answer's own toast (update 5: never under "N more").
    expect(src).toContain("if (onScreen || item.action || isAnswerToast(item.id) || !fold.current) return;");
    expect(src).toContain('const t = setTimeout(() => fold.current?.("wait"), TOAST_WAIT_MS);');
    // The corner stack tells an Undo apart.
    expect(code("components/corner/CornerStack.tsx")).toContain(`const undo = !!panel?.querySelector('.ui-toast.has-action, .ui-toast[data-toast-id^="answer:"]');`);
  });
});

describe("no tip opens over the control in use", () => {
  const ctx = (over: Partial<TipContext> = {}): TipContext => ({
    now: 10 * 60_000,
    loadedAt: 0,
    enabled: true,
    sessions: 3,
    overlay: false,
    lastTypedAt: 0,
    anchorShown: () => true,
    ...over,
  });
  const progress: TipsProgress = { used: [], dismissed: [], shown: {}, last: 0 };

  it("boxes that touch, with room around them", () => {
    expect(boxesTouch({ left: 0, top: 0, right: 10, bottom: 10 }, { left: 15, top: 0, right: 20, bottom: 10 })).toBe(true);
    expect(boxesTouch({ left: 0, top: 0, right: 10, bottom: 10 }, { left: 30, top: 0, right: 40, bottom: 10 })).toBe(false);
  });

  it("a tip that would cover the control in use waits; the next one may show", () => {
    const first = nextTip(progress, ctx());
    expect(first).not.toBeNull();
    const other = nextTip(progress, ctx({ coversInUse: (sel) => sel === first!.anchor }));
    expect(other?.id).not.toBe(first!.id);
    expect(nextTip(progress, ctx({ coversInUse: () => true }))).toBeNull();
  });

  it("the card reads the pointer, the last press and the focus; a field with the keyboard holds every tip", () => {
    const src = code("components/tips/FeatureTips.tsx");
    expect(src).toContain("coversInUse: (sel: string) => tipCoversInUse(sel, now),");
    expect(src).toContain('window.addEventListener("pointerdown", onDown, true);');
    expect(src).toContain("editing: fieldFocused(),");
  });
});
