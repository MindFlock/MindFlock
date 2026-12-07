import { describe, it, expect } from "vitest";
// The To-do window's chat ("Ask about a to-do") and the selection exception
// for it (plain ES modules under the Python package's static dir; see
// todoExtension.test.ts for why the ts-ignore).
// @ts-ignore -- untyped ES module outside src/
import * as chat from "../../../backend/web/static/extensions/todo/chat.js";
// @ts-ignore -- untyped ES module outside src/
import * as sel from "../../../backend/web/static/extensions/todo/select.js";

type Msg = { role: string; text: string; at?: number; from?: string; amended?: string[] };
type Item = { id: string; text: string; session?: string; thread?: Msg[] | unknown };

const item = (over: Partial<Item> = {}): Item => ({ id: "a1", text: "Log in to staging", session: "w1", ...over });

describe("threadOf / waiting", () => {
  it("keeps only real messages, in order", () => {
    const t = item({
      thread: [{ role: "you", text: "Which?", at: 1 }, { role: "robot", text: "x" }, { role: "agent", text: "  " }, null, { role: "agent", text: "Admin", at: 2 }],
    });
    expect(chat.threadOf(t).map((m: Msg) => m.text)).toEqual(["Which?", "Admin"]);
    expect(chat.threadOf(item({ thread: "junk" }))).toEqual([]);
    expect(chat.threadOf(null)).toEqual([]);
  });
  it("is waiting while the person's question is the last word", () => {
    expect(chat.waiting(item())).toBe(false);
    expect(chat.waiting(item({ thread: [{ role: "you", text: "?" }] }))).toBe(true);
    expect(chat.waiting(item({ thread: [{ role: "you", text: "?" }, { role: "agent", text: "!" }] }))).toBe(false);
  });
});

describe("askTarget / hasChat", () => {
  const known = new Set(["w1"]);
  it("asks a live session", () => {
    expect(chat.askTarget(item(), known)).toEqual({ state: "live", session: "w1" });
    // The host could not list sessions: assume live; the server decides.
    expect(chat.askTarget(item({ session: "w9" }), null).state).toBe("live");
  });
  it("offers a reopen for a session that is not open", () => {
    expect(chat.askTarget(item({ session: "gone-w" }), known)).toEqual({ state: "closed", session: "gone-w" });
  });
  it("never sends to another device's session", () => {
    expect(chat.askTarget(item({ session: "mac::w1" }), known).state).toBe("remote");
    expect(chat.isRemote("mac::w1")).toBe(true);
    expect(chat.isRemote("w1")).toBe(false);
  });
  it("has no chat for an item no session added, unless it already has one", () => {
    expect(chat.askTarget(item({ session: "" }), known).state).toBe("none");
    expect(chat.hasChat(item({ session: undefined }), known)).toBe(false);
    expect(chat.hasChat(item({ session: undefined, thread: [{ role: "you", text: "?" }] }), known)).toBe(true);
    expect(chat.hasChat(item(), known)).toBe(true);
  });
});

describe("seen answers", () => {
  const t = item({ thread: [{ role: "you", text: "?", at: 10 }, { role: "agent", text: "a", at: 20 }, { role: "agent", text: "b", at: 30 }] });
  it("counts the agent's answers after the last look", () => {
    expect(chat.unseenAnswers(t, 0)).toBe(2);
    expect(chat.unseenAnswers(t, 20)).toBe(1);
    expect(chat.unseenAnswers(t, 30)).toBe(0);
    expect(chat.unseenAnswers(t, undefined)).toBe(2);
  });
  it("records the newest message time", () => {
    expect(chat.lastAt(t)).toBe(30);
    expect(chat.lastAt(item())).toBe(0);
  });
  it("prunes the seen map to listed items", () => {
    expect(chat.pruneSeen({ a1: 5, gone: 9 }, ["a1", "b"])).toEqual({ a1: 5 });
    expect(chat.pruneSeen(null, ["a1"])).toEqual({});
  });
});

describe("askFailure / amendedLine", () => {
  it("offers Reopen only for a closed session", () => {
    const closed = chat.askFailure({ message: "x", body: { error: "w1 was closed. Reopen it to ask", code: "closed" } });
    expect(closed).toEqual({ line: "w1 was closed. Reopen it to ask", code: "closed", action: "reopen" });
    const gone = chat.askFailure({ message: "x", body: { error: "w1 is gone", code: "gone" } });
    expect(gone.action).toBe(null);
    expect(chat.askFailure(new Error("offline")).line).toBe("offline");
    expect(chat.askFailure(null).line).toBe("Couldn't send the question.");
  });
  it("says what an answer rewrote", () => {
    expect(chat.amendedLine({ role: "agent", text: "x", amended: ["details"] })).toBe("Updated the to-do's details");
    expect(chat.amendedLine({ role: "agent", text: "x", amended: ["text", "details"] })).toBe("Updated the to-do's text and details");
    expect(chat.amendedLine({ role: "agent", text: "x" })).toBe("");
  });
});

describe("inNoSelect (a click in the chat never selects)", () => {
  // Minimal stand-ins: closest() by attribute, contains() by ancestry.
  type N = { attrs: string[]; parent: N | null; closest?: (s: string) => N | null; contains?: (o: N) => boolean };
  const node = (attrs: string[], parent: N | null): N => {
    const n: N = { attrs, parent };
    n.closest = (s: string) => {
      const want = s.slice(1, -1);
      for (let c: N | null = n; c; c = c.parent) if (c.attrs.includes(want)) return c;
      return null;
    };
    n.contains = (o: N) => {
      for (let c: N | null = o; c; c = c.parent) if (c === n) return true;
      return false;
    };
    return n;
  };
  const list = node([], null);
  const row = node(["data-sel"], list);
  const line = node([], row);
  const chatZone = node(["data-nosel"], row);
  const bubble = node([], chatZone);
  it("is true inside a row's chat", () => {
    expect(sel.inNoSelect(chatZone)).toBe(true);
    expect(sel.inNoSelect(bubble)).toBe(true);
  });
  it("is false on the row itself and its line", () => {
    expect(sel.inNoSelect(row)).toBe(false);
    expect(sel.inNoSelect(line)).toBe(false);
    expect(sel.inNoSelect(null)).toBe(false);
  });
  it("ignores a zone wrapped AROUND the rows", () => {
    const outer = node(["data-nosel"], null);
    const r2 = node(["data-sel"], outer);
    expect(sel.inNoSelect(node([], r2))).toBe(false);
  });
});
