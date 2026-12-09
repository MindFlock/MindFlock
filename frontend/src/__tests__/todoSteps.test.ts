import { describe, it, expect } from "vitest";
// The To-do extension's pure model (plain ES module outside the TS root, see
// todoExtension.test.ts): a to-do's steps checklist and the clickable
// `- [ ]` task boxes of its details.
// @ts-ignore -- untyped ES module outside src/
import * as model from "../../../backend/web/static/extensions/todo/model.js";

interface Step {
  text: string;
  expect: string;
  done: boolean;
}
type RawStep = string | { text?: unknown; expect?: unknown; done?: unknown; [k: string]: unknown };
interface Item {
  id: string;
  text: string;
  steps?: RawStep[];
  details?: string;
}
type MdItem = { task?: string; taskIndex?: number };
type MdBlock = { type: string; items?: MdItem[] };

const stepsOf = model.stepsOf as (t: Item) => Step[];
const stepCounts = model.stepCounts as (t: Item) => { done: number; total: number };
const stepProgress = model.stepProgress as (t: Item) => string;
const stepChip = model.stepChip as (t: Item) => string;
const withStep = model.withStep as (t: Item, i: number, done: boolean) => Item;
const toggleTaskBox = model.toggleTaskBox as (text: string, n: number, done?: boolean) => string | null;
const parseMarkdown = model.parseMarkdown as (t: string) => MdBlock[];

const item = (steps?: RawStep[]): Item => ({ id: "t1", text: "Try it", steps });

describe("steps", () => {
  it("stepsOf: bare strings, a missing done reads false, text-less steps skipped", () => {
    expect(stepsOf(item([{ text: "Open staging", expect: "login page", done: true }, "Click Reset", { expect: "no text" }, { text: "  " }, { text: "Old", expect: "x" }]))).toEqual([
      { text: "Open staging", expect: "login page", done: true },
      { text: "Click Reset", expect: "", done: false },
      { text: "Old", expect: "x", done: false },
    ]);
    expect(stepsOf(item())).toEqual([]);
    expect(stepsOf({ id: "x", text: "y", steps: "nope" as unknown as RawStep[] })).toEqual([]);
    // Only a real true counts.
    expect(stepsOf(item([{ text: "a", done: "yes" }]))[0].done).toBe(false);
  });

  it("counts, progress line and row chip", () => {
    const t = item([{ text: "a", done: true }, { text: "b" }, { text: "c", done: true }, "d"]);
    expect(stepCounts(t)).toEqual({ done: 2, total: 4 });
    expect(stepProgress(t)).toBe("2 of 4 done");
    expect(stepChip(t)).toBe("2/4 steps");
    expect(stepChip(item(["only"]))).toBe("0/1 step");
    expect(stepProgress(item())).toBe("");
    expect(stepChip(item([]))).toBe("");
  });

  it("withStep: a new item, one step changed, other fields kept", () => {
    const t = item([{ text: "a", expect: "A", note: "kept" }, "b"]);
    const next = withStep(t, 1, true);
    expect(next).not.toBe(t);
    expect(next.steps).toEqual([{ text: "a", expect: "A", note: "kept" }, { text: "b", expect: "", done: true }]);
    expect(t.steps?.[1]).toBe("b"); // the original is untouched
    expect(withStep(next, 0, true).steps?.[0]).toEqual({ text: "a", expect: "A", note: "kept", done: true });
    expect(stepCounts(withStep(withStep(t, 0, true), 1, true))).toEqual({ done: 2, total: 2 });
  });
});

describe("task boxes in details", () => {
  const details = ["## Check", "- [ ] open the page", "  * [x] it loads", "", "```md", "- [ ] not a box (code)", "```", "1. [ ] numbered", "> - [ ] quoted, not a box", "- plain item", "- [X] upper"].join("\n");

  it("parseMarkdown numbers the boxes in reading order, skipping code", () => {
    const boxes = parseMarkdown(details)
      .flatMap((b) => (b.type === "list" ? b.items || [] : []))
      .filter((i) => i.task);
    expect(boxes.map((i) => [i.taskIndex, i.task])).toEqual([
      [0, "open"],
      [1, "done"],
      [2, "open"],
      [3, "done"],
    ]);
  });

  it("toggleTaskBox flips (or sets) exactly the n-th box", () => {
    const lines = (s: string | null) => (s || "").split("\n");
    const a = toggleTaskBox(details, 0);
    expect(lines(a)[1]).toBe("- [x] open the page");
    expect(lines(a).filter((l, i) => l !== lines(details)[i])).toHaveLength(1);
    expect(lines(toggleTaskBox(details, 1))[2]).toBe("  * [ ] it loads");
    // Code and quotes are not counted: box 2 is the numbered one.
    expect(lines(toggleTaskBox(details, 2))[7]).toBe("1. [x] numbered");
    expect(lines(toggleTaskBox(details, 3))[10]).toBe("- [ ] upper");
    // An explicit state: already there = same text.
    expect(toggleTaskBox(details, 0, false)).toBe(details);
    expect(lines(toggleTaskBox(details, 2, true))[7]).toBe("1. [x] numbered");
    // No such box.
    expect(toggleTaskBox(details, 4)).toBeNull();
    expect(toggleTaskBox("", 0)).toBeNull();
    // The box parseMarkdown numbers n is the one toggleTaskBox changes.
    const after = parseMarkdown(toggleTaskBox(details, 2) as string)
      .flatMap((b) => b.items || [])
      .filter((i) => i.task);
    expect(after.map((i) => i.task)).toEqual(["open", "done", "done", "done"]);
  });

  it("CRLF details come back with \\n and the box ticked", () => {
    expect(toggleTaskBox("intro\r\n- [ ] a\r\n- [ ] b", 1)).toBe("intro\n- [ ] a\n- [x] b");
  });

  it("an unterminated fence swallows the rest (as the renderer shows it)", () => {
    const t = "- [ ] a\n```\n- [ ] in code";
    expect(toggleTaskBox(t, 1)).toBeNull();
    expect(parseMarkdown(t).flatMap((b) => b.items || []).filter((i) => i.task)).toHaveLength(1);
  });
});
