/** The top box loses nothing (judge 12): words typed and not sent, Undo after
 * Esc, a held message, and no key that reaches a terminal under it. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const toasts: { msg: string; opts?: { action?: { label: string; onClick: () => void }; duration?: number } }[] = [];
vi.mock("../lib/toast", async (orig) => ({ ...(await orig<object>()), toast: (msg: string, opts?: never) => void toasts.push({ msg, opts }) }));

import { boxAllows, topBoxDraft, topBoxText } from "../lib/topBoxOpen";
import { heldBatches, leaveTrail, resetDispatch, useDispatch, type DBatch, type DPiece } from "../components/dispatch/dispatchStore";
import { lookWords, oneSendWords, saysTime } from "../components/omnibox/TopBox";
import { pieceOf } from "../components/omnibox/serverPlaces";

const piece = (over: Partial<DPiece>): DPiece => ({ id: "p1", quote: "Fix the form", text: "Fix the form", to: null, state: "held", undo: { can: false, words: "" }, ...over });
const batch = (over: Partial<DBatch>): DBatch => ({ id: "b1", at: Date.now() / 1000, head: "", pieces: [piece({})], ...over });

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

describe("closing over the trail", () => {
  it("keeps Undo while a message has not gone, and gives the words back", () => {
    const undo = vi.fn(async () => {});
    const b = batch({ pieces: [piece({ state: "waiting", to: { kind: "session", title: "a" }, seconds_left: 4, undo: { can: true, words: "" } })] });
    useDispatch.setState({ batches: [b], shownId: "b1", undo });
    leaveTrail();
    expect(useDispatch.getState().shownId).toBeNull();
    expect(toasts[0].opts?.action?.label).toBe("Undo");
    toasts[0].opts!.action!.onClick();
    expect(undo).toHaveBeenCalledWith("b1", "p1");
    expect(topBoxText.text).toBe("Fix the form");
  });

  it("says a held message still needs a place, and shows it again", () => {
    useDispatch.setState({ batches: [batch({})], shownId: "b1" });
    leaveTrail();
    expect(toasts[0].msg).toContain("Not sent yet");
    toasts[0].opts!.action!.onClick();
    expect(useDispatch.getState().shownId).toBe("b1");
  });

  it("says nothing when everything went", () => {
    useDispatch.setState({ batches: [batch({ pieces: [piece({ state: "sent" })] })], shownId: "b1" });
    leaveTrail();
    expect(toasts).toEqual([]);
  });

  it("lists held messages for a day, newest first", () => {
    const now = Date.now();
    const old = batch({ id: "old", at: now / 1000 - 90_000 });
    const list = [old, batch({ id: "x" }), batch({ id: "y" }), batch({ id: "sent", pieces: [piece({ state: "sent" })] })];
    expect(heldBatches(list, now).map((b) => b.id)).toEqual(["y", "x"]);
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
