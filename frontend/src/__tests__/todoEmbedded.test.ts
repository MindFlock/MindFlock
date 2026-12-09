import { describe, it, expect } from "vitest";
// The To-do extension's list mounted inside the To-do dialog (ctx.embedded):
// the pure parts of its contract (docs/vision/todo.md "Dedupe"). See
// todoExtension.test.ts for why the ts-ignore.
// @ts-ignore -- untyped ES module outside src/
import * as view from "../../../backend/web/static/extensions/todo/view.js";
// @ts-ignore -- untyped ES module outside src/
import * as model from "../../../backend/web/static/extensions/todo/model.js";

type Todo = { id: string; text: string; kind?: string; source?: string; key?: string; done?: boolean; session?: string };

describe("embedded mode", () => {
  it("is on only for ctx.embedded === true", () => {
    expect(view.isEmbedded({ embedded: true })).toBe(true);
    expect(view.isEmbedded({ embedded: "yes" })).toBe(false);
    expect(view.isEmbedded({ tab: "history" })).toBe(false);
    expect(view.isEmbedded(undefined)).toBe(false);
    expect(view.isEmbedded(null)).toBe(false);
  });

  it("knows the old auto copies (the Blocking group shows those asks live)", () => {
    for (const source of ["verify", "flight", "run"]) expect(view.isAutoCopy({ id: "1", text: "x", source })).toBe(true);
    for (const source of ["agent", "you", "assistant", undefined]) expect(view.isAutoCopy({ id: "1", text: "x", source })).toBe(false);
  });

  it("draws only what an agent or a person added: no auto copy, no follow-up mirror", () => {
    const todos: Todo[] = [
      { id: "a", text: "Try it on a phone", kind: "manual_test", source: "agent", session: "s1" },
      { id: "b", text: "Decide the name", kind: "needs_you" },
      { id: "c", text: "Click Save", kind: "manual_test", source: "verify", key: "verify:s1:s1" },
      { id: "d", text: "Pick a branch", kind: "needs_you", source: "flight", key: "flight:f1:s2:100" },
      { id: "e", text: "alice: stuck", kind: "needs_you", source: "run", key: "run:r:t:stuck" },
      { id: "f", text: "Follow-up: deploy — failed", kind: "needs_you", source: "agent", key: "followup:ab12cd34" },
      { id: "g", text: "Plain task" },
    ];
    const own = view.ownItems(todos) as Todo[];
    expect(own.map((t) => t.id)).toEqual(["a", "b", "g"]);
    // Its "Needs you" part: the agent's and the person's asks only.
    const s = model.buildSections(own, "", new Set());
    const needs = s.needsYou.flatMap((g: { items: Todo[] }) => g.items.map((t) => t.id)).sort();
    expect(needs).toEqual(["a", "b"]);
    expect(view.ownItems(null)).toEqual([]);
  });

  it("draws picked rows in the dialog's pane only when embedded with one", () => {
    const host = { appendChild() {} };
    expect(view.detailHostOf({ embedded: true, detailHost: host })).toBe(host);
    expect(view.detailHostOf({ embedded: true })).toBeNull();
    expect(view.detailHostOf({ embedded: true, detailHost: {} })).toBeNull();
    expect(view.detailHostOf({ detailHost: host })).toBeNull();
  });

  it("requestTab reports no embedded window when none is on screen", () => {
    // The todo.history command then opens the pane as before.
    expect(view.requestTab("history")).toBe(false);
  });
});
