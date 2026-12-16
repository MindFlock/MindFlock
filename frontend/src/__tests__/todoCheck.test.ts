import { describe, it, expect } from "vitest";
// "Have an agent check" in the To-do window: the pure helpers of chat.js
// (plain ES module under the Python package's static dir; see
// todoExtension.test.ts for why the ts-ignore).
// @ts-ignore -- untyped ES module outside src/
import * as chat from "../../../backend/web/static/extensions/todo/chat.js";

type Check = { session?: string; state?: string; at?: number; how?: string };
type Item = { id: string; text: string; done?: boolean; session?: string; check?: Check | unknown; thread?: unknown };

const item = (over: Partial<Item> = {}): Item => ({ id: "c1", text: "Check the deploy is green", session: "w1", ...over });
const working = { session: "w1", state: "working", at: 1, how: "sent" };

describe("checkOf / checking / canCheck", () => {
  it("reads only a well-formed check", () => {
    expect(chat.checkOf(item())).toBe(null);
    expect(chat.checkOf(item({ check: { session: "", state: "working" } }))).toBe(null);
    expect(chat.checkOf(item({ check: { session: "w1", state: "maybe" } }))).toBe(null);
    expect(chat.checkOf(item({ check: "junk" }))).toBe(null);
    expect(chat.checkOf(item({ check: working }))).toEqual(working);
  });
  it("can hand off an open to-do nobody is on", () => {
    expect(chat.canCheck(item())).toBe(true);
    expect(chat.canCheck(item({ done: true }))).toBe(false);
    expect(chat.canCheck(item({ id: "tmp-1" }))).toBe(false);
    expect(chat.canCheck(item({ check: working }))).toBe(false);
    expect(chat.checking(item({ check: working }))).toBe(true);
    expect(chat.canCheck(item({ check: { ...working, state: "needs_you" } }))).toBe(true);
    expect(chat.canCheck(null)).toBe(false);
  });
});

describe("checkChip", () => {
  it("says where the check stands", () => {
    expect(chat.checkChip(item())).toBe(null);
    const states: Record<string, string> = { working: "Agent checking", done: "Agent checked", needs_you: "Agent: needs you", stopped: "Agent stopped" };
    for (const [state, label] of Object.entries(states)) {
      const c = chat.checkChip(item({ check: { session: "check-deploy", state } }));
      expect(c.state).toBe(state);
      expect(c.label).toBe(label);
      expect(c.title).toContain("check-deploy");
    }
  });

  it("does not name a quiet check's session: it has no window to look for", () => {
    const c = chat.checkChip(item({ check: { session: "check-deploy", state: "working", quiet: true } }));
    expect(c.label).toBe("Agent checking");
    expect(c.title).toContain("in the background");
    expect(c.title).not.toContain("check-deploy");
  });
});

describe("checkWords", () => {
  it("names the session that added it when it is open here", () => {
    const w = chat.checkWords(item(), new Set(["w1"]));
    expect(w.button).toBe("Have an agent check");
    expect(w.hint).toContain("Sends it to w1");
  });
  it("starts a new session otherwise, and says again after a check", () => {
    expect(chat.checkWords(item(), new Set(["other"])).hint).toContain("Starts a new session");
    expect(chat.checkWords(item({ session: "" }), null).hint).toContain("Starts a new session");
    expect(chat.checkWords(item({ session: "mac::w1" }), null).hint).toContain("Starts a new session");
    expect(chat.checkWords(item({ check: { session: "w1", state: "needs_you" } }), null).button).toBe("Have an agent check again");
  });
});

describe("checkOutcome", () => {
  it("counts the started ones, collects the folder asks and the errors", () => {
    const out = chat.checkOutcome([
      { id: "a", ok: true, session: "w1" },
      { id: "b", ok: false, code: "need_folder", error: "Pick a folder" },
      { id: "c", ok: false, code: "busy", error: "w2 is already checking this one." },
      null,
    ]);
    expect(out).toEqual({ started: 1, needFolder: ["b"], needsApproval: [], errors: ["w2 is already checking this one."] });
    expect(chat.checkOutcome(undefined)).toEqual({ started: 0, needFolder: [], needsApproval: [], errors: [] });
  });
});

describe("waiting", () => {
  it("is not waiting on a question when the last message hands it to an agent", () => {
    const thread = [{ role: "you", text: "Have an agent check this: sent to w1.", at: 1, kind: "check" }];
    expect(chat.waiting(item({ thread }))).toBe(false);
    expect(chat.threadOf(item({ thread }))[0].kind).toBe("check");
  });
});
