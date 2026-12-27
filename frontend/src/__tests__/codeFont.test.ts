/**
 * One code font (judge finding 7): every rule that sets a monospace face uses
 * the app's token, `var(--mono)` (styles/base.css), never its own stack of
 * ui-monospace / Menlo / Courier: a file name under "What changed" and the
 * tile head's usage text were in a different face from the rest of the app.
 */
import { describe, expect, it } from "vitest";
import { CSS, SRC, cssRules, stripComments } from "./sourceText";

/** Where a literal stack is right: the token itself, and xterm (it draws on a
 * canvas and takes no CSS variables, lib/terminalFont.ts). `components/flights`
 * is another worker's for now: its four stacks are listed, not new ones. */
const ALLOWED = new Set(["styles/base.css", "lib/terminalFont.ts"]);
const FLIGHTS_KNOWN = 4;
const BARE = /(?<!var\(--mono,\s*)(?:"JetBrains Mono",\s*)?\b(?:ui-monospace|Menlo|Courier(?: New)?|SFMono-Regular|"SF Mono")\b/g;

function bareStacks(): { path: string; line: string }[] {
  const out: { path: string; line: string }[] = [];
  for (const [path, text] of Object.entries({ ...CSS, ...SRC })) {
    if (ALLOWED.has(path) || path.startsWith("__tests__/")) continue;
    for (const line of stripComments(text).split("\n")) {
      // A fallback inside var(--mono, …) is the token's own.
      const rest = line.replace(/var\(--mono,[^)]*\)/g, "");
      if (BARE.test(rest)) out.push({ path, line: line.trim() });
      BARE.lastIndex = 0;
    }
  }
  return out;
}

describe("one code font", () => {
  it("no rule names its own monospace stack: it is var(--mono)", () => {
    const bad = bareStacks();
    const flights = bad.filter((b) => b.path.startsWith("components/flights/"));
    const rest = bad.filter((b) => !b.path.startsWith("components/flights/"));
    expect(rest).toEqual([]);
    expect(flights.length).toBeLessThanOrEqual(FLIGHTS_KNOWN);
  });

  it("a file name under What changed and the tile head's usage text use it", () => {
    expect(cssRules(".dcr-path").join("\n")).toMatch(/font-family:\s*var\(--mono\)/);
    expect(cssRules(".pane-head .usage-head").join("\n")).toMatch(/font-family:\s*var\(--mono\)/);
  });

  it("code whose own sheet names no font gets it too, not the browser's", () => {
    expect(cssRules(":where(code, pre, kbd, samp)").join("\n")).toMatch(/font-family:\s*var\(--mono\)/);
  });
});
