/**
 * One frame for every dialog (T-025, SPEC §4.7): each dialog is a ui/Dialog
 * and each "are you sure" a ui/Confirm. The old frames (components/Modal's
 * <Modal>, InlineConfirm, MemoryConfirm) are gone or kept out, so a new
 * dialog cannot come back on them. And the rules the move kept: Escape closes
 * only the dialog on top, a stray press beside a dialog with typed text keeps
 * it, Enter never confirms something that deletes, and a dialog that is
 * saving cannot be sent twice.
 */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Confirm } from "../components/ui/Confirm";
import { Dialog, DialogTitleRow, dialogKeyAction, scrimCancels, verbLive, type DialogKey } from "../components/ui/Dialog";
import { code, SOURCES, SRC } from "./sourceText";

const files = Object.keys(SRC).sort();

/** The two screens still drawn on <Modal>: Settings and Incoming are rebuilt
 * in Phase 2 (T-025's scope leaves them out). Shrinks, never grows. */
const STILL_MODAL = ["components/settings/SettingsPage.tsx", "components/work/IncomingTab.tsx"];

describe("the old frames are kept out", () => {
  it("no file but Settings and Incoming opens a <Modal> or imports components/Modal", () => {
    const users = files.filter((p) => p !== "components/Modal.tsx" && (/<Modal\b/.test(code(p)) || /from "(\.\.?\/)+Modal"/.test(code(p))));
    expect(users).toEqual(STILL_MODAL);
  });

  it("InlineConfirm and MemoryConfirm are gone, and nothing draws them", () => {
    for (const p of ["components/InlineConfirm.tsx", "components/MemoryConfirm.tsx", "components/MemoryConfirm.css"]) {
      expect(SOURCES[p], p).toBeUndefined();
    }
    const users = files.filter((p) => /\b(InlineConfirm|MemoryConfirm)\b/.test(code(p)));
    expect(users).toEqual([]);
  });

  it("DialogHead (the head with a \"Close\" word) is gone; the head is ui/Dialog's", () => {
    expect(files.filter((p) => /\bDialogHead\b/.test(code(p)))).toEqual([]);
  });

  it("no dialog has a \"Close\" text button or an \"OK\" button", () => {
    // A dialog closes with its × (or Cancel / Later); an answer is a verb.
    const ok = files.filter((p) => />\s*OK\s*</.test(code(p)) || /\b(ok|verb|confirm)Label:\s*"OK"/.test(code(p)) || /verb="OK"/.test(code(p)));
    expect(ok).toEqual([]);
    const dialogs = files.filter((p) => /<(Dialog|UiDialog|Confirm)\b/.test(code(p)));
    const closeWord = dialogs.filter((p) => /<button\b[^>]*>\s*Close\s*<\/button>/.test(code(p)));
    expect(closeWord).toEqual([]);
  });
});

describe("the head every dialog shares", () => {
  it("reads title, one line saying what it does, then the × — an icon, never the word", () => {
    const html = renderToStaticMarkup(
      createElement(DialogTitleRow, { title: "Rename the session", purpose: "The branch keeps its own name.", onClose: () => {}, closeId: "x" })
    );
    const order = ['class="ui-dlg-title"', 'class="ui-dlg-purpose"', 'class="ui-dlg-x"'].map((s) => html.indexOf(s));
    for (const at of order) expect(at).toBeGreaterThan(-1);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(html).toContain('aria-label="Close"');
    expect(html).not.toMatch(/>\s*Close\s*</);
  });

  it("a dialog that must be answered draws no ×", () => {
    expect(renderToStaticMarkup(createElement(DialogTitleRow, { title: "Join" }))).not.toContain("ui-dlg-x");
  });

  it("ui/Dialog draws that head, its footer (Cancel, then the verb with its Enter key) and the scrim", () => {
    const html = renderToStaticMarkup(
      createElement(Dialog, { title: "T", purpose: "P", inline: true, onCancel: () => {}, verb: { label: "Save", onRun: () => {} } }, "body")
    );
    expect(html).toContain('class="ui-dlg-scrim"');
    expect(html).toContain('class="ui-dlg-head"');
    expect(html).toMatch(/class="ui-dlg-foot"[\s\S]*>Cancel<[\s\S]*ui-dlg-verb[\s\S]*Save[\s\S]*<kbd/);
  });

  it("the Shared files drawer wears the same head", () => {
    const hub = code("components/hub/HubPanel.tsx");
    expect(hub).toContain("<DialogTitleRow");
    expect(hub).toContain('closeId="hub-close"');
  });
});

describe("ui/Confirm", () => {
  const html = (destructive: boolean) =>
    renderToStaticMarkup(
      createElement(Confirm, {
        title: "Close api-auth?",
        body: "The branch and its commits stay on disk. Recently closed can reopen it.",
        verb: "Close session",
        destructive,
        inline: true,
        onConfirm: () => {},
        onCancel: () => {},
      })
    );

  it("asks with the name, says what is kept, answers Keep it / the verb", () => {
    const h = html(true);
    expect(h).toContain(">Close api-auth?<");
    expect(h).toContain("stay on disk");
    expect(h).toContain(">Keep it<");
    expect(h).toMatch(/btn-danger ui-dlg-verb"[^>]*>Close session<\/button>/);
  });

  it("a destructive verb shows no Enter key (Enter never confirms a delete); a plain one does", () => {
    expect(html(true)).not.toContain("<kbd");
    expect(html(false)).toContain("<kbd");
  });

  it("closing a session asks with its name and says what is kept, from the row's ✕ and from the pane's ⋯", () => {
    const row = code("components/sidebar/SidebarRow.tsx");
    expect(row).toContain('title={"Close " + shown + "?"}');
    // The body is lib/closeAsk's, which also names what is only here (N3).
    expect(row).toContain("body={closeAskBody(");
    expect(code("lib/closeAsk.ts")).toContain("Recently closed can reopen it.");
    const pane = code("components/grid/PaneMoreMenu.tsx");
    expect(pane).toContain('title={"Close " + name + "?"}');
    expect(code("components/grid/Pane.tsx")).toContain("Recently closed can reopen it.");
  });
});

describe("the keys and the scrim (ui/Dialog)", () => {
  const verb = { label: "Delete", onRun: () => {} };
  const key = (k: Partial<DialogKey>): DialogKey => ({ key: "Enter", ...k });
  const field = { tagName: "INPUT", type: "text" };

  it("Escape cancels, unless something inside took it first (a menu, the mic)", () => {
    expect(dialogKeyAction(key({ key: "Escape" }), { verb })).toBe("cancel");
    expect(dialogKeyAction(key({ key: "Escape", defaultPrevented: true }), { verb })).toBe("pass");
  });

  it("Enter in a field runs the verb; never one that refuses Enter, is busy or is greyed", () => {
    expect(dialogKeyAction(key({ target: field }), { verb })).toBe("run");
    expect(dialogKeyAction(key({ target: field }), { verb: { ...verb, noEnter: true } })).toBe("keep");
    expect(dialogKeyAction(key({ target: field, mod: true }), { verb: { ...verb, noEnter: true } })).toBe("keep");
    expect(dialogKeyAction(key({ target: field }), { verb: { ...verb, busy: true } })).toBe("keep");
    expect(dialogKeyAction(key({ target: field }), { verb: { ...verb, disabled: true } })).toBe("keep");
    // Enter on a button presses that button, not the verb.
    expect(dialogKeyAction(key({ target: { tagName: "BUTTON" } }), { verb })).toBe("keep");
    // A field that took Enter itself (a combobox picking a row) keeps it.
    expect(dialogKeyAction(key({ target: field, defaultPrevented: true }), { verb })).toBe("keep");
  });

  it("a saving verb is not live: the button is disabled and marked busy, so it cannot be sent twice", () => {
    expect(verbLive({ ...verb, busy: true })).toBe(false);
    const html = renderToStaticMarkup(
      createElement(Dialog, { title: "T", inline: true, onCancel: () => {}, verb: { label: "Saving…", onRun: () => {}, busy: true } })
    );
    expect(html).toMatch(/<button[^>]*aria-busy="true"[^>]*disabled=""|<button[^>]*disabled=""[^>]*aria-busy="true"/);
  });

  it("a press on the scrim closes only a dialog with nothing typed and not locked", () => {
    expect(scrimCancels({})).toBe(true);
    expect(scrimCancels({ dirty: true })).toBe(false);
    expect(scrimCancels({ locked: true })).toBe(false);
    // The scrim closes on mousedown only: a drag that starts in a field and
    // ends outside it does not close the dialog.
    expect(code("components/ui/Dialog.tsx")).toContain('onMouseDown={scrimCancels({ dirty, locked }) ? onCancel : undefined}');
  });
});

describe("a press inside a dialog stays there", () => {
  it("the layer ends presses, so a portal's click never reaches the row or canvas that opened it", () => {
    const dlg = code("components/ui/Dialog.tsx");
    const layer = dlg.slice(dlg.indexOf('className="ui-dlg-layer"'), dlg.indexOf('<div className="ui-dlg-scrim"'));
    for (const ev of ["onPointerDown", "onMouseDown", "onClick", "onDoubleClick", "onContextMenu"]) expect(layer, ev).toContain(ev + "={stopPress}");
    // Keys still bubble (an inline confirm's did), and so does a drag's end.
    expect(layer).not.toContain("onKeyDown");
    expect(layer).not.toContain("onPointerUp");
  });
});
