/** Caches kept by session title are bounded: closed sessions left their
 * entries behind for as long as the page stayed open. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { setCapped } from "../lib/capMap";

describe("setCapped", () => {
  it("drops the oldest past the cap", () => {
    const m = new Map<string, number>();
    for (let i = 0; i < 10; i++) setCapped(m, "s" + i, i, 4);
    expect([...m.keys()]).toEqual(["s6", "s7", "s8", "s9"]);
  });
  it("writing a key again renews it", () => {
    const m = new Map<string, number>();
    for (const k of ["a", "b", "c"]) setCapped(m, k, 1, 3);
    setCapped(m, "a", 2, 3);
    setCapped(m, "d", 1, 3);
    expect([...m.keys()]).toEqual(["c", "a", "d"]);
    expect(m.get("a")).toBe(2);
  });
});

describe("the per-session caches go through it", () => {
  const cases: Array<[string, string, string]> = [
    ["components/grid/ThreadTab.tsx", "threadCache", "THREAD_CACHE_MAX"],
    ["components/grid/QueueTab.tsx", "queueCache", "QUEUE_CACHE_MAX"],
    ["components/grid/CodeMapTab.tsx", "MODEL_OF", "ENTRY_MAX"],
    ["components/decisions/DecisionsView.tsx", "FILES_CACHE", "FILES_CACHE_MAX"],
  ];
  for (const [file, name, max] of cases) {
    it(name + " has no unbounded write", () => {
      const src = code(file);
      expect(src).not.toContain(name + ".set(");
      expect(src).toMatch(new RegExp("setCapped\\(" + name + ", \\w+, \\w+, " + max + "\\)"));
    });
  }
});
