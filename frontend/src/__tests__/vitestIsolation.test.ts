/** vitest.isolation.ts: which page-test files share a worker. A file that
 * mocks, stubs, fakes the clock or touches a registry must get a fresh
 * worker, or the next file in that worker would see what it left. */
import { describe, expect, it } from "vitest";
import { ALSO_ISOLATED, isolationReason, splitByIsolation } from "../../vitest.isolation";

// Root-relative glob: keys come back as "/src/…", the paths the config uses.
const TESTS = import.meta.glob<string>("/src/**/*.test.ts", { query: "?raw", import: "default", eager: true });
const FILES: Record<string, string> = Object.fromEntries(
  Object.entries(TESTS).map(([p, text]) => [p.replace(/^\//, ""), text])
);

describe("which test files share a worker", () => {
  it("a file that leaves state behind runs alone", () => {
    expect(isolationReason("x.test.ts", 'vi.mock("../api/client", () => ({}));')).toBe("replaces modules");
    expect(isolationReason("x.test.ts", 'vi.stubGlobal("fetch", f);')).toBe("stubs a global");
    expect(isolationReason("x.test.ts", "vi.useFakeTimers();")).toBe("fakes the clock");
    expect(isolationReason("x.test.ts", "vi.spyOn(console, 'warn');")).toBe("spies on a shared object");
    expect(isolationReason("x.test.ts", "globalThis.fetch = f;")).toBe("touches a global");
    expect(isolationReason("x.test.ts", "useStore.setState({ a: 1 });")).toBe("changes shared state");
    expect(isolationReason("x.test.ts", "_resetBarItems(); registerBarItem(spec);")).toBe("uses a shared registry");
    expect(isolationReason("x.test.ts", 'barItems("lower")')).toBe("uses a shared registry");
  });

  it("a word in a string or a comment is not a use; code after either still is", () => {
    expect(isolationReason("x.test.ts", 'it("the window title", () => { expect(code("a.ts")).toContain("window.open"); });')).toBeNull();
    expect(isolationReason("x.test.ts", "// window is not touched here\nconst a = 1;")).toBeNull();
    expect(isolationReason("x.test.ts", 'const u = "http://x"; window.name = "a";')).toBe("touches a global");
    expect(isolationReason("x.test.ts", "const s = `${window.name}`;")).toBe("touches a global");
    expect(isolationReason("x.test.ts", 'const a = "it\'s"; vi.mock("../api/client");')).toBe("replaces modules");
  });

  it("a file that only reads may share", () => {
    expect(isolationReason("x.test.ts", 'import { code } from "./sourceText";\nexpect(code("a.ts")).toContain("b");')).toBeNull();
    expect(isolationReason("x.test.ts", "const f = vi.fn(); f(1); expect(f).toHaveBeenCalled();")).toBeNull();
  });

  it("the real files split both ways, every file in exactly one set", () => {
    const { shared, isolated } = splitByIsolation(FILES);
    expect(shared.length + isolated.length).toBe(Object.keys(FILES).length);
    expect(new Set([...shared, ...isolated]).size).toBe(Object.keys(FILES).length);
    expect(shared.length).toBeGreaterThan(100);
    for (const p of shared) expect(FILES[p]).not.toMatch(/\bvi\s*\.\s*(mock|doMock|stubGlobal|useFakeTimers|spyOn)\b/);
    // Reads the whole bar registry (failed in a shared worker before the rule).
    expect(isolated).toContain("src/__tests__/settingsBar.test.ts");
  });

  it("every hand-listed file still exists", () => {
    for (const p of Object.keys(ALSO_ISOLATED)) expect(FILES[p], p).toBeDefined();
  });
});
