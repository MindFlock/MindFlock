import { describe, it, expect } from "vitest";
// The To-do window's multi-select and the follow-ups it holds (plain ES
// modules under the Python package's static dir, imported by relative path;
// see todoExtension.test.ts for why the ts-ignore).
// @ts-ignore -- untyped ES module outside src/
import * as sel from "../../../backend/web/static/extensions/todo/select.js";
// @ts-ignore -- untyped ES module outside src/
import * as view from "../../../backend/web/static/extensions/todo/view.js";
// @ts-ignore -- untyped ES module outside src/
import * as fuView from "../../../backend/web/static/extensions/followup/view.js";

type Pick = { selected: Set<string>; anchor: string | null };
const next = sel.nextSelection as (order: string[], selected: Set<string>, anchor: string | null, target: string, how: string) => Pick;
const range = sel.rangeKeys as (order: string[], anchor: string | null, target: string) => string[];
const order = ["todo:a", "todo:b", "fu:c", "todo:d", "fu:e"];

describe("rangeKeys", () => {
  it("runs from the anchor to the target either way, both included", () => {
    expect(range(order, "todo:b", "todo:d")).toEqual(["todo:b", "fu:c", "todo:d"]);
    expect(range(order, "todo:d", "todo:b")).toEqual(["todo:b", "fu:c", "todo:d"]);
  });
  it("is just the target with no anchor, or an anchor no longer on screen", () => {
    expect(range(order, null, "fu:c")).toEqual(["fu:c"]);
    expect(range(order, "todo:gone", "fu:c")).toEqual(["fu:c"]);
  });
  it("is empty for a target not on screen", () => {
    expect(range(order, "todo:a", "todo:gone")).toEqual([]);
  });
});

describe("nextSelection", () => {
  it("Ctrl/Cmd+click adds or removes one row and moves the anchor", () => {
    let r = next(order, new Set(), null, "todo:b", "toggle");
    expect([...r.selected]).toEqual(["todo:b"]);
    expect(r.anchor).toBe("todo:b");
    r = next(order, r.selected, r.anchor, "fu:e", "toggle");
    expect([...r.selected].sort()).toEqual(["fu:e", "todo:b"]);
    r = next(order, r.selected, r.anchor, "todo:b", "toggle");
    expect([...r.selected]).toEqual(["fu:e"]);
  });
  it("Shift+click replaces the selection with the range and keeps the anchor", () => {
    const start = new Set(["todo:a"]);
    let r = next(order, start, "todo:b", "todo:d", "range");
    expect([...r.selected]).toEqual(["todo:b", "fu:c", "todo:d"]);
    expect(r.anchor).toBe("todo:b");
    // A second Shift+click re-draws from the same anchor (file-manager rule).
    r = next(order, r.selected, r.anchor, "todo:a", "range");
    expect([...r.selected]).toEqual(["todo:a", "todo:b"]);
  });
  it("Ctrl+Shift+click adds the range to what is selected", () => {
    const r = next(order, new Set(["fu:e"]), "todo:a", "todo:b", "add-range");
    expect([...r.selected].sort()).toEqual(["fu:e", "todo:a", "todo:b"]);
  });
  it("never selects a row that is not on screen", () => {
    const r = next(order, new Set(), "todo:gone", "fu:c", "range");
    expect([...r.selected]).toEqual(["fu:c"]);
    expect(r.anchor).toBe("fu:c");
  });
  it("does not change the set it was given", () => {
    const start = new Set(["todo:a"]);
    next(order, start, "todo:a", "fu:c", "add-range");
    next(order, start, "todo:a", "todo:a", "toggle");
    expect([...start]).toEqual(["todo:a"]);
  });
});

describe("bulk delete words", () => {
  const words = sel.deleteWords as (keys: string[]) => { button: string; done: string };
  it("names what goes", () => {
    expect(words(["todo:a"])).toEqual({ button: "Delete", done: "Deleted 1 item" });
    expect(words(["todo:a", "fu:c"])).toEqual({ button: "Delete", done: "Deleted 2 items" });
    expect(words(["fu:c", "fu:e"])).toEqual({ button: "Delete", done: "Deleted 2 follow-ups" });
    expect(words(["hist:x", "hist:y"])).toEqual({ button: "Forget", done: "Forgot 2 entries" });
  });
  it("splits a key at its first colon only", () => {
    expect(sel.splitKey("todo:a:b")).toEqual({ kind: "todo", id: "a:b" });
    expect(sel.splitKey("plain")).toEqual({ kind: "", id: "plain" });
  });
});

describe("one window for to-dos and follow-ups", () => {
  it("knows a follow-up's needs-you To-do item (its card shows instead)", () => {
    expect(view.isFollowupMirror({ id: "1", text: "x", key: "followup:ab12cd34" })).toBe(true);
    expect(view.isFollowupMirror({ id: "1", text: "x", key: "route:p_1" })).toBe(false);
    expect(view.isFollowupMirror({ id: "1", text: "x" })).toBe(false);
  });
  it("sends the follow-up code's Add dialog to this extension's followup-add", () => {
    const opened: unknown[][] = [];
    const api = { id: "todo", ui: { openDialog: (...a: unknown[]) => opened.push(a), toast() {} } };
    const fu = view.followupApi(api);
    fu.ui.openDialog("add", undefined, { session: "s" });
    fu.ui.openDialog();
    expect(opened).toEqual([
      ["followup-add", undefined, { session: "s" }],
      ["followup-add", undefined, undefined],
    ]);
    expect(fu.ui.toast).toBe(api.ui.toast);
  });
  it("filters follow-ups by every word, across title, question, session and the last check", () => {
    const f = { title: "Decodo rate", question: "Did errors stay flat?", session: "api-auth", checks: [{ summary: "p95 down 30%" }] };
    expect(fuView.matches(f, "")).toBe(true);
    expect(fuView.matches(f, "decodo FLAT")).toBe(true);
    expect(fuView.matches(f, "api-auth p95")).toBe(true);
    expect(fuView.matches(f, "decodo billing")).toBe(false);
  });
});
