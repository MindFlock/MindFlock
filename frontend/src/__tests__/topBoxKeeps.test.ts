/** The top box loses nothing (judge 12): words typed and not sent, Undo after
 * Esc, a held message, and no key that reaches a terminal under it. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toasts: { msg: string; opts?: { action?: { label: string; onClick: () => void }; duration?: number } }[] = [];
vi.mock("../lib/toast", async (orig) => ({ ...(await orig<object>()), toast: (msg: string, opts?: never) => void toasts.push({ msg, opts }) }));

import { boxAllows, giveBack, openTopBox, topBoxDraft, topBoxTake, topBoxText } from "../lib/topBoxOpen";
import { resetDispatch } from "../components/dispatch/dispatchStore";
import { code } from "./sourceText";
import { enterLine, keepsWords, lookWords, oneSendWords, saysTime } from "../components/omnibox/TopBox";
import { useUi } from "../state/store";
import { pieceOf } from "../components/omnibox/serverPlaces";


beforeEach(() => {
  toasts.length = 0;
  resetDispatch();
  topBoxDraft.save("");
  topBoxText.text = null;
});
afterEach(() => vi.restoreAllMocks());

describe("words typed and not sent", () => {
  it("are kept until they are sent, and blank text is nothing", () => {
    topBoxDraft.save("a long thought");
    expect(topBoxDraft.read()).toBe("a long thought");
    topBoxDraft.save("  \n");
    expect(topBoxDraft.read()).toBe("");
  });
});

describe("words are never overwritten", () => {
  it("Undo puts the old words above newer ones", () => {
    topBoxDraft.save("a newer thought");
    giveBack("the old one");
    expect(topBoxDraft.read()).toBe("the old one\na newer thought");
  });
  it("Undo with nothing newer gives just the words", () => {
    giveBack("the old one");
    expect(topBoxDraft.read()).toBe("the old one");
  });
  it("text handed to the box sets the words there aside, and they come back", () => {
    topBoxDraft.save("half a thought");
    openTopBox("@api-auth ");
    topBoxDraft.save("@api-auth use the cache");
    topBoxDraft.save("");
    expect(topBoxDraft.read()).toBe("half a thought");
  });
  it("an open box takes the text at once", () => {
    const got: string[] = [];
    useUi.setState({ openDialog: "palette" });
    topBoxTake.now = (t) => void got.push(t);
    giveBack("back again");
    topBoxTake.now = null;
    useUi.setState({ openDialog: null });
    expect(got).toEqual(["back again"]);
  });
  it("a sentence that only opened a session is kept; a name or a command is not", () => {
    expect(keepsWords("look:billing-export", "how is billing-export doing, also export refunds")).toBe(true);
    expect(keepsWords("look:billing-export", "hows billing-export")).toBe(false);
    expect(keepsWords("verb:close", "please close the billing export session")).toBe(false);
  });
  it("a held thought with no place says why, never Looking", () => {
    expect(enterLine("one", pieceOf({ quote: "x", to: null, why: "Not at a set time yet" }), true)).toBe("Not at a set time yet");
  });
});

// Closing over the trail, Undo after Esc, a message that did not go, Choose:
// now one notice after a quick send (dispatch.test "one notice while Home is
// not on screen"), and Home's thread keeps every held part with its words.
describe("Lately in Home, where Not sent yet was", () => {
  it("the empty box reads the three newest entries, each to Home, and Open in Home", () => {
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).toContain('label: "Lately in Home"');
    // Newest first: what was just sent heads the list, with where it went.
    expect(box).toContain("...[...lately].sort((a, b) => b.at - a.at).map((e): Row => {");
    expect(box).toContain('label: "Open in Home"');
    expect(box).toContain('sub: held ? "Not sent yet: choose where it goes"');
    expect(box).not.toContain("Not sent yet\"");
    expect(code("components/home/homeSay.ts")).toContain('api<HomePage>("/api/home?limit=3")');
    expect(code("components/home/homeSay.ts")).toContain("enabled: on,");
    expect(box).toContain("const lately = useHomeLately(open && !guest);");
  });
});

describe("the keyboard is the box's while it is open", () => {
  // The node environment has no DOM: an element is what `closest` answers.
  const el = (...hits: string[]) => ({ closest: (sel: string) => (hits.some((h) => sel.includes(h)) ? {} : null) }) as unknown as EventTarget;
  it("never lets a terminal have a key, a menu or a window over it may", () => {
    expect(boxAllows(el(".xterm"), null)).toBe(false);
    expect(boxAllows(el(".xterm", "[role='dialog']"), null)).toBe(false);
    expect(boxAllows(el(), null)).toBe(false);
    expect(boxAllows(null, null)).toBe(false);
    expect(boxAllows(el("[role='menu']"), null)).toBe(true);
    const inside = el();
    expect(boxAllows(inside, { contains: () => true })).toBe(true);
  });
});

describe("the Enter row", () => {
  it("asks for a place when the message is held", () => {
    const held = pieceOf({ quote: "x", to: null, why: "Which one?", choices: [{ kind: "idea" }] });
    expect(oneSendWords(held)).toBe("Choose where it goes");
    expect(oneSendWords(pieceOf({ quote: "x", to: { kind: "idea" } }))).toBe("Send it");
  });
  it("reads Needs you and the diff from the server", () => {
    expect(pieceOf({ quote: "x", to: null, ask: "needs_you" }).ask).toBe("needs_you");
    expect(pieceOf({ quote: "x", to: null, ask: "status", look: "a", look_tab: "diff" }).lookTab).toBe("diff");
    expect(pieceOf({ quote: "x", to: null, ask: "status", look: "a", look_tab: "question" }).lookTab).toBe("question");
  });
  it("ship opens the session, and says nothing ships from the box", () => {
    const p = pieceOf({ quote: "ship a", to: null, ask: "command", command: { verb: "ship", title: "a" } });
    expect([p.look, p.lookTab, p.command]).toEqual(["a", "ship", undefined]);
    expect(lookWords("ship", "a").sub).toContain("nothing ships from here");
  });
  it("a command with a time is not done now", () => {
    expect(["pause a at 6pm", "at 6 tonight stop b", "close a tomorrow", "wake a at noon"].every(saysTime)).toBe(true);
    expect(["pause a", "open look-at-3-tests", "rename a to b2"].some(saysTime)).toBe(false);
    expect(pieceOf({ quote: "x", to: null, ask: "command", at: "Once tonight at 18:00", command: { verb: "pause", title: "a" } }).timed).toBe(true);
  });
});
