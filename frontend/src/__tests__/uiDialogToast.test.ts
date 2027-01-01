/**
 * ui/Dialog, ui/Confirm, ui/Toast, ui/Sheet (T-006, SPEC §4.7): the frame's
 * markup (SSR snapshots: vitest runs in node), the pure key and focus rules
 * the frame acts on, the toast store's "three show, the rest go to the bell",
 * and the sheet's drag rule.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import { bannedButtonLabel, Dialog, enterRunsVerb, trapTarget } from "../components/ui/Dialog";
import { Confirm, KEEP_IT } from "../components/ui/Confirm";
import {
  createToastStore,
  placeToast,
  Toast,
  TOAST_ACTION_MS,
  TOAST_MAX,
  TOAST_MS,
  toastDuration,
  ToastStack,
  type ToastItem,
} from "../components/ui/Toast";
import { dragCloses, dragOffset, Sheet, SHEET_CLOSE_DRAG } from "../components/ui/Sheet";
import { css } from "./sourceText";

const noop = () => {};
const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);

/** Every text button in the markup, as its visible words. */
function buttonWords(markup: string): string[] {
  return [...markup.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((m) =>
    m[1]
      .replace(/<kbd[\s\S]*?<\/kbd>/g, "")
      .replace(/<svg[\s\S]*?<\/svg>/g, "")
      .replace(/<[^>]+>/g, "")
      .trim()
  );
}

afterEach(() => vi.restoreAllMocks());

describe("ui/Dialog", () => {
  const m = () =>
    html(
      createElement(Dialog, {
        size: "M",
        title: "Rename the session",
        purpose: "The branch keeps its name.",
        onCancel: noop,
        verb: { label: "Rename", onRun: noop },
        quiet: { label: "More options", onClick: noop },
        children: createElement("input", { id: "f" }),
      })
    );

  it("is a modal dialog named by its title and described by its one line", () => {
    const out = m();
    expect(out).toMatch(/role="dialog"/);
    expect(out).toMatch(/aria-modal="true"/);
    const labelled = out.match(/aria-labelledby="([^"]+)"/)![1];
    const described = out.match(/aria-describedby="([^"]+)"/)![1];
    expect(out).toContain(`<h2 id="${labelled}" class="ui-dlg-title">Rename the session</h2>`);
    expect(out).toContain(`<p id="${described}" class="ui-dlg-purpose">The branch keeps its name.</p>`);
    expect(out).toContain('class="ui-dlg-scrim"');
  });

  it("S, M and L are three widths of one frame", () => {
    for (const size of ["S", "M", "L"] as const) {
      const out = html(createElement(Dialog, { size, title: "t", onCancel: noop }));
      expect(out).toContain(`class="ui-dlg ui-dlg-${size.toLowerCase()}"`);
    }
    // M is the default.
    expect(html(createElement(Dialog, { title: "t", onCancel: noop }))).toContain("ui-dlg-m");
    const sheet = css("components/ui/dialog.css");
    expect(sheet).toMatch(/\.ui-dlg-s \{\s*width: 400px;/);
    expect(sheet).toMatch(/\.ui-dlg-m \{\s*width: 560px;/);
    expect(sheet).toMatch(/\.ui-dlg-l \{\s*width: 800px;/);
  });

  it("closes with the × icon, never a Close text button", () => {
    const out = m();
    expect(out).toMatch(/<button type="button" class="ui-dlg-x" aria-label="Close" title="Close · Esc">\s*<svg[^>]*data-icon="x"/);
    expect(buttonWords(out)).not.toContain("Close");
  });

  it("footer: the quiet link left, then Cancel and the verb with its Enter", () => {
    const out = m();
    const at = ["ui-dlg-quiet", "ui-dlg-spacer", "ui-dlg-cancel", "ui-dlg-verb"].map((c) => out.indexOf(c));
    for (const i of at) expect(i).toBeGreaterThan(-1);
    expect([...at].sort((a, b) => a - b)).toEqual(at);
    // The × has no words; the rest read left to right.
    expect(buttonWords(out)).toEqual(["", "More options", "Cancel", "Rename"]);
    // The verb is the filled primary and says its key.
    expect(out).toMatch(/class="btn btn-primary ui-dlg-verb" aria-keyshortcuts="Enter">Rename<kbd class="ui-dlg-kbd" aria-hidden="true">Enter<\/kbd>/);
    expect(out).toMatch(/class="btn btn-secondary ui-dlg-cancel"/);
  });

  it("a destructive verb is the danger button; a disabled one is disabled", () => {
    const out = html(
      createElement(Dialog, { title: "t", onCancel: noop, verb: { label: "Delete route", onRun: noop, danger: true, disabled: true } })
    );
    expect(out).toMatch(/class="btn btn-danger ui-dlg-verb" disabled=""/);
  });

  it("no verb and no quiet link: no footer (the × is the way out)", () => {
    const out = html(createElement(Dialog, { title: "Keyboard shortcuts", onCancel: noop, children: "…" }));
    expect(out).not.toContain("ui-dlg-foot");
    expect(out).not.toContain("Cancel");
  });

  it("no OK and no Close text button: the dev warning names them", () => {
    expect(bannedButtonLabel("OK")).toMatch(/OK/);
    expect(bannedButtonLabel(" okay ")).toMatch(/OK/);
    expect(bannedButtonLabel("Close")).toMatch(/×/);
    expect(bannedButtonLabel("Close session")).toBeNull();
    expect(bannedButtonLabel("Keep it")).toBeNull();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    html(createElement(Dialog, { title: "t", onCancel: noop, verb: { label: "OK", onRun: noop } }));
    expect(warn).toHaveBeenCalledWith(expect.stringContaining('"OK"'));
  });

  it("Enter runs the verb from a one-line field or the dialog, not from a button, link or text area", () => {
    for (const el of [null, { tagName: "DIV" }, { tagName: "INPUT" }, { tagName: "input", type: "search" }, { tagName: "INPUT", type: "email" }])
      expect(enterRunsVerb(el), JSON.stringify(el)).toBe(true);
    for (const el of [
      { tagName: "BUTTON" },
      { tagName: "A" },
      { tagName: "TEXTAREA" },
      { tagName: "SELECT" },
      { tagName: "SUMMARY" },
      { tagName: "INPUT", type: "checkbox" },
      { tagName: "INPUT", type: "radio" },
      { tagName: "INPUT", type: "submit" },
      { tagName: "DIV", isContentEditable: true },
    ])
      expect(enterRunsVerb(el), JSON.stringify(el)).toBe(false);
  });

  it("Tab wraps at both ends and stays on the dialog when there is nothing to land on", () => {
    expect(trapTarget(3, 2, false)).toBe(0); // last → first
    expect(trapTarget(3, 0, true)).toBe(2); // first → last
    expect(trapTarget(3, -1, false)).toBe(0); // from the dialog itself
    expect(trapTarget(3, -1, true)).toBe(2);
    expect(trapTarget(3, 1, false)).toBeNull(); // the browser moves inside
    expect(trapTarget(3, 1, true)).toBeNull();
    expect(trapTarget(0, -1, false)).toBe(-1);
  });

  it("goes full screen on a narrow window", () => {
    const sheet = css("components/ui/dialog.css");
    const narrow = sheet.slice(sheet.indexOf("@media (max-width: 600px)"));
    expect(narrow).toMatch(/\.ui-dlg-l \{\s*width: 100%;\s*height: 100%;/);
  });
});

describe("ui/Confirm", () => {
  const out = (destructive?: boolean) =>
    html(
      createElement(Confirm, {
        title: "Close api-auth?",
        body: "The branch and its 3 commits stay on disk. Recently closed can reopen it.",
        verb: "Close session",
        destructive,
        onConfirm: noop,
        onCancel: noop,
      })
    );

  it("is an S dialog that asks with the name and says what is kept", () => {
    const o = out(true);
    expect(o).toContain("ui-dlg ui-dlg-s ui-confirm");
    expect(o).toContain(">Close api-auth?</h2>");
    expect(o).toContain("Recently closed can reopen it.</p>");
  });

  it("answers 'Keep it' or the verb, red when destructive, never OK", () => {
    expect(KEEP_IT).toBe("Keep it");
    const words = buttonWords(out(true)).filter(Boolean);
    expect(words).toEqual(["Keep it", "Close session"]);
    expect(words).not.toContain("OK");
    expect(out(true)).toMatch(/btn-danger ui-dlg-verb/);
    expect(out(false)).toMatch(/btn-primary ui-dlg-verb/);
  });
});

describe("ui/Toast", () => {
  const item = (n: number, extra: Partial<ToastItem> = {}): ToastItem => ({ id: "t" + n, title: "Toast " + n, ...extra });

  it("one at a time (judge 6 newcomer 3): an Undo shows, the reports after it go to the bell", () => {
    expect(TOAST_MAX).toBe(1);
    const store = createToastStore();
    const bell: ToastItem[] = [];
    store.onFold((t) => bell.push(t));
    store.show({ title: "Toast 1", action: { label: "Undo", onRun: noop } });
    for (let i = 2; i <= 4; i++) store.show({ title: "Toast " + i });
    expect(store.shown().map((t) => t.title)).toEqual(["Toast 1"]);
    expect(store.folded().map((t) => t.title)).toEqual(["Toast 2", "Toast 3", "Toast 4"]);
    expect(bell.map((t) => t.title)).toEqual(["Toast 2", "Toast 3", "Toast 4"]);
    store.clearFolded();
    expect(store.folded()).toEqual([]);
  });

  it("a full stack never lets a report push an Undo off; a newer Undo takes the place of the oldest", () => {
    const shown = [item(1, { action: { label: "Undo", onRun: noop } }), item(2, { stays: true }), item(3, { action: { label: "Undo", onRun: noop } })];
    const r = placeToast(shown, item(4), 3);
    expect(r.shown).toEqual(shown);
    expect(r.folded?.id).toBe("t4");
    expect(r.out).toBeNull();
    // A report on screen gives way to a newer anything, and just leaves.
    expect(placeToast([item(1)], item(2))).toEqual({ shown: [item(2)], folded: null, out: item(1) });
    expect(placeToast([], item(2))).toEqual({ shown: [item(2)], folded: null, out: null });
    // A newer Undo takes an older Undo's place (the store puts that one in the bell).
    const u = placeToast([item(1, { action: { label: "Undo", onRun: noop } })], item(5, { action: { label: "Undo", onRun: noop } }));
    expect(u.shown.map((t) => t.id)).toEqual(["t5"]);
    expect(u.out?.id).toBe("t1");
  });

  it("an answer's later step never takes the place of another answer's toast; a press does", () => {
    const pressed = item(9, { id: "answer:docs-refresh", title: "Looks great: commit, push, open PR", press: true });
    const step = item(8, { id: "answer:csv-polish", title: "Pushed crustacean/csv-polish to origin" });
    expect(placeToast([pressed], step)).toEqual({ shown: [pressed], folded: step, out: null });
    // A press takes an older answer's place (the store puts that one in the bell).
    const next = item(7, { id: "answer:release-notes", title: "Looks great", press: true });
    expect(placeToast([pressed], next)).toEqual({ shown: [next], folded: null, out: pressed });
    // A later step still takes a plain report's place, and an Undo's rule stands.
    expect(placeToast([item(1)], step)).toEqual({ shown: [step], folded: null, out: item(1) });
  });

  it("the deck's press is the toast that says press; its outcome and later steps are not", () => {
    const deck = code("components/decisions/DecisionsView.tsx");
    expect(deck).toContain("toast(line, { id: answerToastId(card.title || card.key), press: true, ...tellItOpts(card, op, text) });");
    expect(deck.match(/press: true/g)?.length).toBe(1);
    expect(code("lib/toastLook.ts")).toContain("...(o.press ? { press: true } : {}),");
  });

  it("the walk's three ships: the third answer's toast is one toast, from its press to its reply", () => {
    const store = createToastStore();
    const answer = (s: string, title: string, press = false) => store.show({ id: "answer:" + s, title, ...(press ? { press } : {}) });
    answer("csv-polish", "Looks great: commit, push, open PR", true);
    answer("csv-polish", "Marked reviewed. Already committed; pushing it");
    answer("release-notes", "Looks great: commit, push, open PR", true);
    answer("docs-refresh", "Looks great: commit, push, open PR", true);
    const up = store.shown()[0];
    answer("csv-polish", "Pushed crustacean/csv-polish to origin");
    expect(store.shown()).toEqual([up]); // the same toast, still up
    answer("docs-refresh", "Marked reviewed. Already committed; pushing it");
    answer("csv-polish", "PR opened for csv-polish");
    expect(store.shown().map((t) => [t.id, t.title])).toEqual([["answer:docs-refresh", "Marked reviewed. Already committed; pushing it"]]);
    // The bell: each other answer once, by its newest words.
    expect(store.folded().map((t) => [t.id, t.title])).toEqual([
      ["answer:release-notes", "Looks great: commit, push, open PR"],
      ["answer:csv-polish", "PR opened for csv-polish"],
    ]);
  });

  it("dismiss frees a place; the same id again replaces that toast", () => {
    const store = createToastStore();
    let calls = 0;
    store.subscribe(() => calls++);
    store.show({ id: "a", title: "Sending" });
    store.show({ id: "a", title: "Sent" });
    expect(store.shown().map((t) => t.title)).toEqual(["Sent"]);
    store.dismiss("a");
    store.dismiss("a"); // already gone: no change, no emit
    expect(store.shown()).toEqual([]);
    expect(calls).toBe(3);
  });

  it("stays 4 s, or 8 s when it has an action to press", () => {
    expect(toastDuration({})).toBe(TOAST_MS);
    expect(toastDuration({ action: { label: "Undo", onRun: noop } })).toBe(TOAST_ACTION_MS);
    expect(toastDuration({ duration: 1500 })).toBe(1500);
  });

  it("draws icon · bold line · action · ×, the muted line, and a timer only with an action", () => {
    const withUndo = html(
      createElement(Toast, {
        item: item(1, { title: "Closed api-auth", message: "Its branch stays.", action: { label: "Undo", onRun: noop } }),
        onDismiss: noop,
      })
    );
    const order = ['data-icon="check"', 'class="ui-toast-title">Closed api-auth</b>', ">Undo</button>", 'aria-label="Dismiss"', 'class="ui-toast-msg">Its branch stays.</span>', "ui-toast-timer"].map(
      (s) => withUndo.indexOf(s)
    );
    for (const i of order) expect(i).toBeGreaterThan(-1);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(withUndo).toContain(`animation-duration:${TOAST_ACTION_MS}ms`);
    expect(withUndo).toContain('aria-label="Undo: Closed api-auth"');
    expect(withUndo).toContain('role="status"');

    const plain = html(createElement(Toast, { item: item(2, { title: "Sent" }), onDismiss: noop }));
    expect(plain).not.toContain("ui-toast-timer");
    expect(buttonWords(plain).filter(Boolean)).toEqual([]);

    const failed = html(createElement(Toast, { item: item(3, { title: "Push failed", icon: "st-failed" }), onDismiss: noop }));
    expect(failed).toContain('role="alert"');
    expect(failed).toContain("mf-icon-danger");
  });

  it("the stack draws what the store shows, at 340 px bottom-right", () => {
    const store = createToastStore();
    store.show({ title: "Toast 1", action: { label: "Undo", onRun: noop } });
    for (let i = 2; i <= 4; i++) store.show({ title: "Toast " + i });
    const out = html(createElement(ToastStack, { store }));
    // One toast, and the line that says the rest are in the bell.
    expect(out.match(/class="ui-toast has-action"/g)?.length).toBe(1);
    expect(out).not.toContain("Toast 4");
    expect(out).toContain(">3 more · see them</button>");
    // With no toast up the line goes too: the bell's badge says it.
    const none = createToastStore();
    none.toBell({ title: "Scheduled" }, "card");
    expect(html(createElement(ToastStack, { store: none }))).not.toContain("see them");
    const sheet = css("components/ui/dialog.css");
    expect(sheet).toMatch(/\.ui-toast \{[^}]*width: 340px;/);
    expect(sheet).toMatch(/\.ui-toasts \{[^}]*right: var\(--s3\);[^}]*bottom:/);
  });
});

describe("ui/Sheet", () => {
  it("has a grab handle that is a button, and its title names it", () => {
    const out = html(createElement(Sheet, { title: "api-auth", onClose: noop, children: "rows" }));
    expect(out).toMatch(/role="dialog"/);
    expect(out).toMatch(/<button type="button" class="ui-sheet-grab" aria-label="Close"><span class="ui-sheet-bar"/);
    const labelled = out.match(/aria-labelledby="([^"]+)"/)![1];
    expect(out).toContain(`<h2 id="${labelled}" class="ui-sheet-title">api-auth</h2>`);
    expect(buttonWords(out).filter(Boolean)).toEqual([]);
    // No title: named by the label.
    expect(html(createElement(Sheet, { label: "Note for No", onClose: noop }))).toContain('aria-label="Note for No"');
  });

  it("dragging down past 80 px closes it; up barely moves", () => {
    expect(SHEET_CLOSE_DRAG).toBe(80);
    expect(dragCloses(79)).toBe(false);
    expect(dragCloses(80)).toBe(true);
    expect(dragCloses(-200)).toBe(false);
    expect(dragOffset(50)).toBe(50);
    expect(dragOffset(-600)).toBe(-12);
  });
});

describe("dialog.css", () => {
  it("uses tokens only: no raw colours", () => {
    const sheet = css("components/ui/dialog.css");
    expect(sheet).not.toMatch(/#[0-9a-f]{3,8}\b/i);
    expect(sheet).not.toMatch(/rgba?\(/);
    for (const t of ["var(--dialog)", "var(--scrim)", "var(--hair)", "var(--shadow-float)", "var(--float)", "var(--r12)", "var(--r10)"])
      expect(sheet).toContain(t);
  });

  it("drops every movement under reduced motion", () => {
    const sheet = css("components/ui/dialog.css");
    const reduced = sheet.slice(sheet.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduced).toMatch(/animation: none;/);
    expect(reduced).toMatch(/\.ui-toast-timer \{\s*display: none;/);
  });
});
