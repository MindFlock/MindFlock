/** Manual must mean manual (the owner, 2026-12-15: "even with order set to
 * manual i still see the needs you entries moving to the top"). The mover
 * was the rail's needs-you PIN (components/sidebar/railPin pinNeedsYou),
 * which lifted every row that needs you to the top of its device section in
 * both modes — lib/railSort's step was already a no-op in Manual. Now Manual
 * pins only what a fold would hide (`pinsFor`), so a state change leaves the
 * rail's order, and the grid's tile order, exactly as they were. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { pinNeedsYou, pinsFor } from "../components/sidebar/railPin";
import { computeVisible } from "../components/grid/layout";
import { code } from "./sourceText";

const entry = (key: string, o: { parent?: string; run?: string } = {}) => ({
  key,
  inst: { title: key, parent: o.parent, run: o.run ? { id: o.run } : undefined },
});
const LIST = [entry("a"), entry("b"), entry("c"), entry("w", { parent: "c" }), entry("d", { run: "r1" })];

/** The section's drawn order, the way Sidebar's shapeSection builds it. */
function drawn(mode: "manual" | "needs_you", needs: string[], o: { folded?: boolean; foldedRuns?: string[] } = {}) {
  const runOf = new Map(LIST.map((e) => [e.key, e.inst.run?.id || ""]));
  const pins = pinsFor(mode, new Set(needs), {
    sectionFolded: !!o.folded,
    inFoldedGroup: (k) => !!runOf.get(k) && (o.foldedRuns || []).includes(runOf.get(k)!),
  });
  const { pinned, rest } = pinNeedsYou(LIST, pins);
  return [...pinned, ...rest].map((e) => e.key);
}

describe("Manual: a session's state never moves it", () => {
  it("a row that starts needing you keeps its place (a worker too)", () => {
    const calm = drawn("manual", []);
    expect(calm).toEqual(["a", "b", "c", "w", "d"]);
    expect(drawn("manual", ["c"])).toEqual(calm);
    expect(drawn("manual", ["w"])).toEqual(calm);
    expect(drawn("manual", ["d", "b"])).toEqual(calm);
  });

  it("Needs you first still lifts them (with a worker's family)", () => {
    expect(drawn("needs_you", ["c"])).toEqual(["c", "w", "a", "b", "d"]);
    expect(drawn("needs_you", ["d"])).toEqual(["d", "a", "b", "c", "w"]);
  });

  it("…but a fold never hides one: a folded section or run group still shows it at the top", () => {
    expect(pinsFor("manual", new Set(["b"]), { sectionFolded: true, inFoldedGroup: () => false })).toEqual(new Set(["b"]));
    expect(drawn("manual", ["d"], { foldedRuns: ["r1"] })).toEqual(["d", "a", "b", "c", "w"]);
    expect(drawn("manual", ["b"], { foldedRuns: ["r1"] })).toEqual(["a", "b", "c", "w", "d"]);
  });

  it("the Sidebar pins through pinsFor with the person's mode", () => {
    const sb = code("components/sidebar/Sidebar.tsx");
    expect(sb).toContain("const pins = pinsFor(ui.railSort, pinSet, {");
    expect(sb).toContain("const { pinned, rest } = pinNeedsYou(folded, pins);");
    expect(sb).not.toContain("pinNeedsYou(folded, pinSet)");
  });

  it("the grid's tiles keep their order when a session starts needing you", () => {
    const row = (title: string, o: Partial<Instance> = {}) => ({ title, status: "ready", activity: "working", ...o }) as Instance;
    const opts = { hidden: new Set<string>(), viewMode: "4", mru: ["c", "a"], order: ["a", "b", "c", "d"] } as never;
    const before = computeVisible([row("a"), row("b"), row("c"), row("d")], opts).map((i) => i.title);
    const after = computeVisible([row("a"), row("b"), row("c", { activity: "clarify" }), row("d")], opts).map((i) => i.title);
    expect(after).toEqual(before);
  });
});
