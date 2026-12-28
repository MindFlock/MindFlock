/** A toast that says something failed or was not done (newcomer judge 4,
 * finding 8): "Committed and pushed. Not done: op…" and "Shipping failed on
 * release-n…" were cut at one line and gone in about 5 s. Such a toast now
 * wraps over as many lines as its words need and stays longer — then, judge
 * 6 newcomer 3 (one stayed up for minutes over the panes), it goes to the
 * bell, where it stays; every other toast keeps its time. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { looksLikeError } from "../lib/toast";
import { ERROR_MAX_MS, ERROR_MS, shipFailedToast, showToast, toastInput } from "../lib/toastLook";
import { Toast, createToastStore, TOAST_MAX } from "../components/ui/Toast";
import { code } from "./sourceText";

const PARTIAL = "Committed and pushed. Not done: open the PR (gh not available in the MindFlock preview sandbox).";
const SHIP = "Shipping failed on release-notes — the agent was told what failed";

describe("a toast that says something failed or was not done", () => {
  it("is read as a failure from its words, a partial one included", () => {
    expect(looksLikeError(PARTIAL)).toBe(true);
    expect(looksLikeError(SHIP)).toBe(true);
    expect(looksLikeError("Committed and pushed")).toBe(false);
  });

  it("stays longer, then waits in the bell; others keep their time", () => {
    expect(toastInput(PARTIAL).stays).toBe(true);
    // 12 s at least, 20 s at most: long enough to read, never minutes.
    expect(toastInput(PARTIAL).duration).toBeGreaterThanOrEqual(ERROR_MS);
    expect(toastInput(PARTIAL).duration).toBeLessThanOrEqual(ERROR_MAX_MS);
    expect(toastInput("Couldn't copy").duration).toBe(ERROR_MS);
    expect(toastInput(SHIP, { onClick: () => {} }).stays).toBe(true);
    expect(toastInput("Copied", { error: true }).stays).toBe(true);
    const ok = toastInput("Started api-auth");
    expect(ok.stays).toBeUndefined();
    expect(ok.duration).toBeGreaterThan(0);
    // Its words wrap: the whole sentence, never cut to one line.
    const css = code("components/ui/dialog.css");
    expect(css).toMatch(/\.ui-toast\.is-stays \.ui-toast-title \{[^}]*white-space: normal;/);
    const html = renderToStaticMarkup(h(Toast, { item: { id: "t", ...toastInput(PARTIAL) }, onDismiss: () => {} }));
    expect(html).toContain("ui-toast is-stays");
    expect(html).toContain(">Committed and pushed. Not done: open the PR (gh not available in the MindFlock preview sandbox).<");
    expect(html).toContain('aria-label="Dismiss"');
    // No timer line: its time ends in the bell, not in nothing.
    const act = renderToStaticMarkup(h(Toast, { item: { id: "t", ...toastInput(SHIP, { onClick: () => {} }) }, onDismiss: () => {} }));
    expect(act).not.toContain("ui-toast-timer");
    expect(renderToStaticMarkup(h(Toast, { item: { id: "u", title: "Closed api-auth", action: { label: "Undo", onRun: () => {} } }, onDismiss: () => {} }))).toContain("ui-toast-timer");
  });

  it("its timer ends in the bell, and the pointer or focus holds it like any other", () => {
    const toast = code("components/ui/Toast.tsx");
    expect(toast).toContain('if (item.stays && fold.current) fold.current("expired");');
    expect(toast).toContain("timer.current = setTimeout(timeUp, Math.max(0, left.current));");
    expect(toast).not.toMatch(/if \(item\.stays\) return stop;/);
    expect(toast).toContain("onFold={(why) => store.fold(t.id, why)}");
    // Folded on its time: in the bell, off the screen.
    const store = createToastStore();
    const bell: string[] = [];
    store.onFold((t, why) => bell.push(t.title + " · " + why));
    const id = showToast(toastInput(PARTIAL), store);
    store.fold(id, "expired");
    expect(store.shown()).toEqual([]);
    expect(bell).toEqual([PARTIAL + " · expired"]);
  });

  it("one toast at a time: a newer failure or Undo takes the place and the older goes to the bell; a report never pushes either off", () => {
    expect(TOAST_MAX).toBe(1);
    // Only the newest failure shows (judge 5 daily 4): the older ones wait
    // in the bell, never dropped.
    const store = createToastStore();
    for (let i = 0; i < 3; i++) showToast(toastInput("Couldn't send it " + i), store);
    expect(store.shown().map((t) => t.title)).toEqual(["Couldn't send it 2"]);
    expect(store.folded().map((t) => t.title)).toEqual(["Couldn't send it 0", "Couldn't send it 1"]);
    // A report behind a failure goes to the bell itself.
    showToast(toastInput("Started api-auth"), store);
    expect(store.shown().map((t) => t.title)).toEqual(["Couldn't send it 2"]);
    expect(store.folded().map((t) => t.title)).toContain("Started api-auth");
    // A failure, then two Undos: the newest Undo shows, the others are in
    // the bell with their buttons; a report after them goes to the bell.
    const full = createToastStore();
    showToast(toastInput("Couldn't send it"), full);
    showToast(toastInput("Closed a", { action: { label: "Undo", onClick: () => {} } }), full);
    showToast(toastInput("Closed b", { action: { label: "Undo", onClick: () => {} } }), full);
    showToast(toastInput("Started api-auth"), full);
    expect(full.shown().map((t) => t.title)).toEqual(["Closed b"]);
    expect(full.folded().map((t) => t.title)).toEqual(["Couldn't send it", "Closed a", "Started api-auth"]);
    expect(full.folded().find((t) => t.title === "Closed a")?.action?.label).toBe("Undo");
    // A report steps aside for a newer one (it just leaves: nothing to press).
    const two = createToastStore();
    showToast(toastInput("Started a"), two);
    showToast(toastInput("Started b"), two);
    expect(two.shown().map((t) => t.title)).toEqual(["Started b"]);
    expect(two.folded()).toEqual([]);
  });
});

/** Judge 4 daily 5: "Shipping failed on release-n…" hid its reason, and its
 * Open went to Settings › Health, a page that said nothing about it. */
describe("a failure toast says why and opens the session", () => {
  it("the shipping toast carries the reason", () => {
    expect(shipFailedToast("release-notes", "failed to open a pull request: gh: not available", false)).toBe(
      "Shipping failed on release-notes: failed to open a pull request: gh: not available"
    );
    expect(shipFailedToast("release-notes", "", true)).toBe("Shipping failed on release-notes — the agent was told what failed");
    expect(code("components/EventToasts.tsx")).toContain('shipFailedToast(namedSlot(env.session), String(d.reason || ""), !!d.note)');
  });

  it("every failure toast's Open puts the session it is about in front, never its card", () => {
    const src = code("components/EventToasts.tsx");
    expect(src).toMatch(/export function openSession\(title: string\): void \{\s*selectSession\(title, \{ open: true \}\);/);
    for (const kind of ['"setupfail"', '"checkfail"']) {
      const at = src.indexOf(kind);
      expect(src.slice(at, at + 200), kind).toContain("onClick: () => openSession(env.session)");
    }
    expect(src).toContain('onClick: () => (n.setup ? useUi.getState().openDialogFor("setup") : openSession(env.session))');
    expect(src).toContain("{ onClick: () => openSession(env.session), error: true, id: answerToastId(env.session) }");
    expect(src).toContain("say(pushNoWord(namedSlot(t)), { duration: 10000, onClick: () => openSession(t) });");
  });
});
