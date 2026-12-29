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

/** Runtime dynamic imports (`import("x")`, `.then` after it or not); a type
 * position (`import("./m").Type`) is not one. */
const DYNAMIC = /\bimport\(\s*"([^"]+)"\s*\)(?!\s*\.(?!then\b|catch\b|finally\b)[A-Za-z_$])/g;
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
    // One loader (lib/pagesChunk); the doors ask it.
    expect(doors.sort()).toEqual(["lib/pagesChunk.ts"]);
  });

  it("the doors draw their page the moment the chunk is in: no React.lazy, no Suspense", () => {
    // React holds a Suspense boundary's content back for up to 300 ms after
    // its fallback showed: every first open cost a third of a second.
    for (const [door, pin] of [
      ["components/settings/SettingsSlot.tsx", "usePagesChunk(open || ever)"],
      ["components/routes/RoutesPage.tsx", "usePagesChunk(true)"],
      ["components/grid/CodeMapSlot.tsx", "usePagesChunk(ever || active)"],
      ["components/reports/ReportsDoor.tsx", "usePagesChunk(true)"],
      ["components/firstrun/FirstRunGate.tsx", "usePagesChunk(showing)"],
    ]) {
      const c = code(door);
      expect(c, door).toContain(pin);
      expect(c, door).not.toMatch(/\blazy\(|<Suspense\b/);
    }
  });
});

describe("warming the chunk", () => {
  it("the app installs it once, and it fetches nothing before a door is near", () => {
    expect(code("App.tsx")).toContain("useEffect(installPageWarming, []);");
    const warm = code("lib/pagesChunk.ts");
    expect(warm).toMatch(/document\.addEventListener\("pointerover", near, \{ passive: true \}\)/);
    expect(warm).toMatch(/document\.addEventListener\("focusin", near\)/);
    // One fetch, in loadPages(), which only a door or `near` calls: none at load.
    expect(warm.match(/= import\("\.\.\/lazyPages"\)/g)).toHaveLength(1);
    expect(warm).toContain("if (t && typeof t.closest === \"function\" && t.closest(DOORS)) void loadPages().catch(() => {});");
  });
});

