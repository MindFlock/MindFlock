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

const { undoKind, NOTHING_TO_UNDO } = await import("../lib/deckSend");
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
    expect(NOTHING_TO_UNDO).toMatch(/^Nothing to take back\. Z takes back Not now, Leave it, or a Looks good that shipped nothing\./);
    expect(NOTHING_TO_UNDO).toContain("tell it something (S)");
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toMatch(/c\.cmd === "undo" && !undoStack\.current\.length\) \{\s*if \(e\.ctrlKey \|\| e\.metaKey\) return;[\s\S]{0,120}toast\(NOTHING_TO_UNDO\)/);
  });
  it("a local Leave it gets the toast's Undo, which puts the card back on the list", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toMatch(/undoKind\(card, op, text\) === "local"[\s\S]{0,400}filter\(\(k\) => k !== card\.key\)[\s\S]{0,300}action: \{ label: "Undo"/);
  });
});
