/** Z and Undo promise only what they can do (judge 3, N5).
 *
 * The judge sent "Not quite…" with a note by mistake, read "Z undo" in the
 * Needs you help, pressed Z, and nothing changed: the note was already with
 * the agent. An answer is sent at the click (lib/deckSend), so only a few
 * can be taken back. Here: the one list of those (undoKind), the help and
 * the keys sheet say exactly that list and how to take back the rest, a
 * Leave it that only took the card off this browser's list now has a real
 * Undo, and a Z with nothing to take back says so instead of nothing. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { undoKind, NOTHING_TO_UNDO, tellItOpts } = await import("../lib/deckSend");
const { DECK_KEYS_HELP } = await import("../lib/cardFace");
const { cardRows } = await import("../components/palette/ShortcutsSheet");
const { KEYMAP } = await import("../lib/keymap");

describe("what can be taken back", () => {
  it("a check card's Looks good or Leave it (the server reopens it)", () => {
    expect(undoKind({ review: "c1" }, { op: "verdict", verdict: "looks_good" } as never)).toBe("server");
    expect(undoKind({ review: "c1" }, { op: "dismiss" })).toBe("server");
  });
  it("a Leave it with no words: it only left this browser's list", () => {
    expect(undoKind({ review: undefined }, { op: "dismiss" })).toBe("local");
  });
  it("never words that reached an agent, a key pressed in a prompt, a stop moved on", () => {
    expect(undoKind({ review: undefined }, { op: "dismiss" }, "Leave src/db.py alone")).toBe("none");
    expect(undoKind({ review: "c1" }, { op: "verdict", verdict: "send_back" } as never)).toBe("none");
    expect(undoKind({ review: undefined }, { op: "send" })).toBe("none");
    expect(undoKind({ review: undefined }, { op: "answer", key: "1" } as never)).toBe("none");
    expect(undoKind({ review: undefined }, { op: "flight", verb: "done" } as never)).toBe("none");
  });
});

describe("the help says that list, and how to take back the rest", () => {
  it("Needs you's help and the keys sheet: Z takes back Not now, Leave it, a Looks good that shipped nothing", () => {
    expect(DECK_KEYS_HELP).not.toMatch(/Z undo\b/);
    const z = cardRows().rows.find((r) => r[0] === "Z");
    expect(z?.[1]).toBe("Take back Not now, Leave it, or a Looks good that shipped nothing");
    expect(cardRows().note).toContain("An answer an agent already has can't be taken back: tell it something (S).");
  });
  it("Alt+J's line in the keys sheet says the same", () => {
    const altJ = KEYMAP.find((a) => a.help?.[1] === "Alt+J");
    expect(altJ?.help?.[2]).toContain("Z takes back Not now or Leave it");
    expect(altJ?.help?.[2]).not.toContain("Z undo");
  });
  it("Z with nothing to take back says so, and what it does take back; Ctrl+Z stays the keymap's", () => {
    // Two short sentences at most (judge 7 newcomer 2b); what Z does take
    // back is the keys sheet's row above.
    expect(NOTHING_TO_UNDO).toBe("Nothing to take back. To change an answer, tell the agent something (S).");
    expect(NOTHING_TO_UNDO.split(/(?<=\.) /).length).toBeLessThanOrEqual(2);
    const view = code("components/decisions/DecisionsView.tsx");
    // After a question no agent asked, it says where to change it instead
    // (newcomer judge 10, finding 7; changeAnswer.test.ts).
    expect(view).toMatch(/c\.cmd === "undo" && !undoStack\.current\.length\) \{\s*if \(e\.ctrlKey \|\| e\.metaKey\) return;[\s\S]{0,120}const p = changeAt\(lastAnswered\.current\);[\s\S]{0,300}toast\(NOTHING_TO_UNDO\)/);
  });
  it("Z speaks to the LAST thing done: an answer that can't be taken back goes on the stack too (judge 11, finding 9)", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    // J, then N, then Z: the N is on top, and Z says where to change it
    // rather than bringing the J's card back.
    expect(view).toMatch(/undoStack\.current\.push\(\{ kind: "said", key: card\.key, served: card\.served\?\.kind \|\| card\.kind \}\)/);
    expect(view).toMatch(/if \(last\.kind === "said"\) \{[\s\S]{0,120}const p = changeAt\(last\.served\);[\s\S]{0,300}toast\(NOTHING_TO_UNDO\)/);
    // Ctrl+Z over such an answer stays the keymap's (reopen the last closed).
    expect(view).toMatch(/lastDone\?\.kind === "said" && \(e\.ctrlKey \|\| e\.metaKey\)\) return;/);
  });
  it("a local Leave it gets the toast's Undo, which puts the card back on the list", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toMatch(/undoKind\(card, op, text\) === "local"[\s\S]{0,400}filter\(\(k\) => k !== card\.key\)[\s\S]{0,300}action: \{ label: "Undo"/);
  });
});

describe("an answer's toast never pretends (judge 7 newcomer 2b)", () => {
  it("an answer that can't be taken back offers Tell it something…, never Undo", () => {
    for (const [op, text] of [
      [{ op: "answer", key: "1" }, ""],
      [{ op: "send" }, "use port 8080"],
      [{ op: "flight", verb: "done" }, ""],
      [{ op: "dismiss" }, "Leave src/db.py alone"],
    ] as const) {
      const o = tellItOpts({ review: undefined, title: "api-auth" }, op as never, text);
      expect(o.action?.label).toBe("Tell it something…");
      expect(o.action?.ariaLabel).toBe("Tell api-auth something");
    }
  });
  it("one that can be taken back gets no Tell it something… (its Undo comes with the server's reply)", () => {
    expect(tellItOpts({ review: "c1", title: "api-auth" }, { op: "verdict", verdict: "looks_good" } as never)).toEqual({});
    expect(tellItOpts({ review: undefined, title: "api-auth" }, { op: "dismiss" })).toEqual({});
  });
  it("no session to tell: a team run's card, a new session started with the words", () => {
    expect(tellItOpts({ review: undefined, title: "" }, { op: "send" }, "hi")).toEqual({});
    expect(tellItOpts({ review: undefined, title: "api-auth" }, { op: "fresh" })).toEqual({});
  });
  it("the press toast and the outcome toast both carry it, in the deck and in a pane", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("toast(line, { id: answerToastId(card.title || card.key), press: true, ...tellItOpts(card, op, text) });");
    expect(view).toContain("toast(o.line, { id: tid, ...tellItOpts(card, op, text), ...named(card.title) });");
    const pane = code("components/grid/PaneDecision.tsx");
    expect(pane).toContain("const tellIt = tellItOpts(card, op, text);\n  toast(line, tellIt);");
    expect(pane).toContain("} else if (o?.line) toast(o.line, { ...tellIt, ...named(card.title) });");
    // It opens the top box addressed to that session.
    expect(code("lib/answerToast.ts")).toContain('onClick: () => openTopBox("@" + session + " "),');
  });
});
