/** A card that refreshes never costs the person their answer or their
 * words (lib/flockActions whatChanged / sameKindOption, lib/deckHold
 * keepsNote, the answer strip's retry).
 *
 * In squeezed panes two testers saw permission cards reset every few
 * seconds: answers came back "Not sent. The prompt changed" for a question
 * that had not changed, and a typed "why" vanished. The server's side (the
 * ask's number no longer moves when one read fails to parse a wrapped
 * prompt) is pinned in tests/unit/test_asking.py; here: a really stale
 * answer says WHAT changed and offers the same answer to the prompt now on
 * screen; the note box keeps its text through a refresh; refused words come
 * back into the box. */

import { describe, expect, it, vi } from "vitest";
import type { Dialog } from "../api/types";
import { code } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { whatChanged, sameKindOption, sameDialogShape } = await import("../lib/flockActions");
const { keepsNote, NOTE_KEPT } = await import("../lib/deckHold");
const { stripReducer, STRIP_INITIAL, retryWords } = await import("../components/AnswerStrip");

const perm = (command: string, over: Partial<Dialog> = {}): Dialog => ({
  id: "d-" + command,
  parsed: true,
  question: "Do you want to proceed?",
  command,
  options: [
    { key: "1", label: "Yes", kind: "yes" },
    { key: "2", label: "Yes, and don't ask again for uv add commands in /home/dev/api", kind: "always" },
    { key: "3", label: "No, and tell Claude what to do differently (esc)", kind: "no" },
  ],
  ...over,
});

describe("the same prompt at another width is the same prompt", () => {
  it("a label the pane cut short, a command re-wrapped", () => {
    const wide = perm("uv add redis", { seq: 7 });
    const narrow = perm("uv add\n redis", { id: "other-id", seq: 7 });
    narrow.options[1] = { ...narrow.options[1], label: "Yes, and don't ask again for uv a…" };
    expect(sameDialogShape(wide, narrow)).toBe(true);
  });
});

describe("a stale answer says what changed", () => {
  it("another command", () => {
    expect(whatChanged(perm("uv add redis"), perm("git push --force origin main"))).toBe(
      "It now asks about another command: git push --force origin main (you answered uv add redis). Nothing was pressed."
    );
  });
  it("another question", () => {
    const now = perm("", { command: null, question: "Trust the files in this folder?" });
    expect(whatChanged(perm("", { command: null }), now)).toBe("It now asks something else: “Trust the files in this folder?” Nothing was pressed.");
  });
  it("the same thing asked again", () => {
    expect(whatChanged(perm("uv add redis", { seq: 4 }), perm("uv add redis", { seq: 5 }))).toBe("It asked the same thing again before your answer arrived. Nothing was pressed.");
  });
  it("no prompt any more", () => {
    expect(whatChanged(perm("uv add redis"), null)).toMatch(/^That prompt is no longer on screen/);
  });
  it("never just “the prompt changed”", () => {
    for (const f of ["components/AnswerStrip.tsx", "lib/decisionsRun.ts"]) expect(code(f)).not.toMatch(/The prompt changed — (this is|here's) the new one"\s*[:)]\s*""|toast\("The prompt changed/);
  });
});

describe("send it anyway, to the prompt on screen now", () => {
  it("offers the same kind of answer", () => {
    const now = perm("git status");
    expect(sameKindOption(perm("uv add redis"), "1", now)).toMatchObject({ key: "1", kind: "yes" });
    expect(sameKindOption(perm("uv add redis"), "3", now)).toMatchObject({ key: "3", kind: "no" });
  });
  it("never guesses across kinds of prompt, or for a numbered answer with other words", () => {
    const choice: Dialog = { id: "c", parsed: true, question: "Which one?", command: null, options: [{ key: "1", label: "Postgres", kind: "other" }, { key: "2", label: "SQLite", kind: "other" }] };
    const other: Dialog = { ...choice, id: "c2", options: [{ key: "1", label: "Redis", kind: "other" }, { key: "2", label: "SQLite", kind: "other" }] };
    expect(sameKindOption(choice, "1", other)).toBeNull();
    expect(sameKindOption(choice, "2", other)).toMatchObject({ key: "2" });
    expect(sameKindOption(perm("x"), "1", { ...choice, kind: "select" })).toBeNull();
    expect(sameKindOption(perm("x"), "1", null)).toBeNull();
  });
  it("the strip shows the offer under the note, and a new click clears it", () => {
    const d = perm("git status");
    let s = stripReducer(STRIP_INITIAL, { type: "loaded", dialog: d, note: "It now asks about another command", retry: { key: "1", label: "Yes" }, now: 1 });
    expect(s).toMatchObject({ phase: "ready", retry: { key: "1", label: "Yes" } });
    s = stripReducer(s, { type: "sending", key: "1" });
    expect(s.retry).toBeUndefined();
    expect(retryWords("No, and tell Claude what to do differently (esc)")).toBe("Send “No, and tell Claude what to do differently” to this one");
    expect(code("components/AnswerStrip.tsx")).toContain("retry: again ? { key: again.key, label: again.label } : undefined");
  });
});

describe("typed words are never dropped", () => {
  const api = { title: "api-auth", kind: "permission" };
  it("the note box stays open when the same card refreshes under another key", () => {
    expect(keepsNote(api, { ...api }, "because it is the wrong package")).toBe(true);
    expect(NOTE_KEPT).toMatch(/Your text is kept/);
  });
  it("another session's card, another kind, or an empty box starts closed", () => {
    expect(keepsNote(api, { title: "billing", kind: "permission" }, "x")).toBe(false);
    expect(keepsNote(api, { title: "api-auth", kind: "ready_to_check" }, "x")).toBe(false);
    expect(keepsNote(api, { ...api }, "   ")).toBe(false);
    expect(keepsNote(null, api, "x")).toBe(false);
  });
  it("the deck applies it, and puts refused words back in the box", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("if (steering && keepsNote(was, top, steerTextRef.current)) {");
    expect(view).toContain("sentNote.current = { title: top.title, kind: top.kind, text: steerText, btn: b };");
    expect(view).toContain("noteBack.current = n;");
  });
});
