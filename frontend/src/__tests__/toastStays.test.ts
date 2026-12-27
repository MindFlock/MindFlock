/** A toast that says something failed or was not done (newcomer judge 4,
 * finding 8): "Committed and pushed. Not done: op…" and "Shipping failed on
 * release-n…" were cut at one line and gone in about 5 s. Such a toast now
 * wraps over as many lines as its words need and stays until it is
 * dismissed; every other toast keeps its time. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { looksLikeError } from "../lib/toast";
import { showToast, toastInput } from "../lib/toastLook";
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

  it("stays until it is dismissed; others keep their time", () => {
    expect(toastInput(PARTIAL).stays).toBe(true);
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
    // No timer line: nothing runs out.
    const act = renderToStaticMarkup(h(Toast, { item: { id: "t", ...toastInput(SHIP, { onClick: () => {} }) }, onDismiss: () => {} }));
    expect(act).not.toContain("ui-toast-timer");
    expect(renderToStaticMarkup(h(Toast, { item: { id: "u", title: "Closed api-auth", action: { label: "Undo", onRun: () => {} } }, onDismiss: () => {} }))).toContain("ui-toast-timer");
  });

  it("starts no timer and holds none", () => {
    const toast = code("components/ui/Toast.tsx");
    expect(toast).toMatch(/left\.current = ms;\s*if \(item\.stays\) return stop;/);
    expect(toast).toMatch(/const hold = [^{]*\{\s*if \(item\.stays\) \{/);
  });

  it("a newer toast never pushes it off: the newest folds into the bell instead", () => {
    const store = createToastStore();
    for (let i = 0; i < TOAST_MAX; i++) showToast(toastInput("Couldn't send it " + i), store);
    showToast(toastInput("Started api-auth"), store);
    expect(store.shown().map((t) => t.title)).toEqual(["Couldn't send it 0", "Couldn't send it 1", "Couldn't send it 2"]);
    expect(store.folded().map((t) => t.title)).toEqual(["Started api-auth"]);
    // A plain toast still steps aside for a newer one.
    const two = createToastStore();
    showToast(toastInput("Couldn't send it"), two);
    showToast(toastInput("Started a"), two);
    showToast(toastInput("Started b"), two);
    showToast(toastInput("Started c"), two);
    expect(two.shown().map((t) => t.title)).toEqual(["Couldn't send it", "Started b", "Started c"]);
  });
});
