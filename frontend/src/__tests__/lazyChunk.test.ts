/** The pages that load on first open (SPEC §16 "Lazy chunks"): one lazy
 * entry, lazyPages.ts. Every runtime `import()` in the app loads it and
 * nothing else: a second lazy entry makes the bundler (Rolldown) move every
 * module the two share with the app into extra common chunks that every
 * start loads anyway (T-122, docs/qa/1.0-performance.md).
 *
 * A failure here is the size of app.js at stake, not a style point: the
 * main bundle must not grow past 0.24 (tests/unit/test_bundle_budget.py). */

import { describe, expect, it } from "vitest";
import { code, codeFilesWith } from "./sourceText";

const FILES = codeFilesWith("").filter((p) => !p.startsWith("__tests__/"));
const HAVE = new Set(FILES);

/** Runtime dynamic imports: `() => import("x")` / `await import("x")`; a
 * type position (`import("./m").Type`) is not one. */
const DYNAMIC = /(?:=>\s*|await\s+)import\(\s*"([^"]+)"\s*\)/g;
function resolve(from: string, spec: string): string | null {
  const parts = from.split("/").slice(0, -1);
  for (const seg of spec.split("/")) {
    if (seg === "..") parts.pop();
    else if (seg !== ".") parts.push(seg);
  }
  const base = parts.join("/");
  for (const ext of ["", ".ts", ".tsx", "/index.ts", "/index.tsx"]) {
    if (HAVE.has(base + ext)) return base + ext;
  }
  return null;
}

describe("the one lazy chunk", () => {
  const doors = FILES.filter((f) => [...code(f).matchAll(DYNAMIC)].length > 0);

  it("every runtime import() loads lazyPages", () => {
    const strays: string[] = [];
    for (const f of doors) {
      for (const m of code(f).matchAll(DYNAMIC)) {
        if (resolve(f, m[1]) !== "lazyPages.ts") strays.push(f + " → " + m[1]);
      }
    }
    expect(strays).toEqual([]);
    // The doors this build has: Settings, the Canvas, the Code map, the first run.
    expect(doors.sort()).toEqual([
      "components/firstrun/FirstRunGate.tsx",
      "components/grid/CodeMapSlot.tsx",
      "components/routes/RoutesPage.tsx",
      "components/settings/SettingsSlot.tsx",
    ]);
  });
});
