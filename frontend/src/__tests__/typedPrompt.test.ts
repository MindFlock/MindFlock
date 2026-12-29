/** A prompt typed into the agent's terminal marks the row Working at the
 * Enter (it took 3.2 s at the median for the server to say so, n=10). */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const holdWorking = vi.fn();
vi.mock("../state/queries", () => ({ holdWorking: (t: string) => holdWorking(t) }));

const { typedStep, noteTyped, EMPTY_LINE } = await import("../lib/typedPrompt");

function type(keys: string[]) {
  let line = EMPTY_LINE;
  const sent: boolean[] = [];
  for (const k of keys) {
    const r = typedStep(line, k);
    line = r.line;
    sent.push(r.sent);
  }
  return { line, sent };
}

describe("typedStep", () => {
  it("text then Enter sends", () => {
    expect(type(["f", "i", "x", "\r"]).sent).toEqual([false, false, false, true]);
  });
  it("Enter on an empty line says nothing", () => {
    expect(type(["\r"]).sent).toEqual([false]);
    expect(type(["a", "\r", "\r"]).sent).toEqual([false, true, false]);
  });
  it("a command of the CLI's own is not a turn", () => {
    expect(type(["/", "h", "e", "l", "p", "\r"]).sent.at(-1)).toBe(false);
    expect(type(["a", "/", "b", "\r"]).sent.at(-1)).toBe(true);
  });
  it("Ctrl+C, Ctrl+U and Escape clear the line", () => {
    for (const k of ["\x03", "\x15", "\x1b"]) expect(type(["a", "b", k, "\r"]).sent.at(-1)).toBe(false);
  });
  it("arrow keys and other escape sequences are not text", () => {
    expect(type(["\x1b[A", "\x1b[B", "\r"]).sent.at(-1)).toBe(false);
    expect(type(["\x1bOA", "\r"]).sent.at(-1)).toBe(false);
  });
  it("a paste is text, and its own newlines do not send", () => {
    const r = type(["\x1b[200~line one\nline two\x1b[201~"]);
    expect(r.sent).toEqual([false]);
    expect(r.line.text).toBe(true);
    expect(type(["\x1b[200~line one\nline two\x1b[201~", "\r"]).sent.at(-1)).toBe(true);
  });
  it("Backspace is not text", () => {
    expect(type(["\x7f", "\r"]).sent.at(-1)).toBe(false);
  });
});

describe("noteTyped", () => {
  beforeEach(() => holdWorking.mockClear());
  it("holds the row working at the Enter, once, per session", () => {
    noteTyped("a", "h");
    noteTyped("b", "\r");
    expect(holdWorking).not.toHaveBeenCalled();
    noteTyped("a", "\r");
    expect(holdWorking.mock.calls).toEqual([["a"]]);
    noteTyped("a", "\r");
    expect(holdWorking).toHaveBeenCalledTimes(1);
  });
});

describe("wiring", () => {
  it("only the agent's terminal reports, and only keys that were sent", () => {
    const src = code("lib/terminals.ts");
    expect(src).toMatch(/if \(canSend\(\)\) ws!\.send\(data\);\s*else return;\s*if \(wsPath === "\/terminal"\) \{\s*noteTyped\(title, data\);/);
  });
});
