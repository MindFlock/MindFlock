/** The pane's Queue tab calls every hook before its first return: it shows
 *  "Loading…" until the queue arrives, and a hook called only after that
 *  return made React throw #310 ("rendered more hooks than during the
 *  previous render") the moment the queue loaded. The press-everything
 *  sweep (T-124) caught it by pressing the Queue tab. */

import { describe, expect, it } from "vitest";
import { src } from "./sourceText";

const SRC = src("components/grid/QueueTab.tsx");

/** The body of `export function QueueTab(...)`, up to the next top-level function. */
function body(): string {
  const at = SRC.indexOf("export function QueueTab(");
  const next = SRC.indexOf("\nfunction ", at + 1);
  const nextExport = SRC.indexOf("\nexport function ", at + 1);
  const end = [next, nextExport].filter((i) => i > 0).sort((a, b) => a - b)[0] ?? SRC.length;
  return SRC.slice(at, end);
}

describe("grid QueueTab: hooks before the first return", () => {
  it("no hook is called after the Loading… return", () => {
    const b = body();
    const firstReturn = b.indexOf("\n  if (!state) {");
    expect(firstReturn).toBeGreaterThan(0);
    const after = b.slice(firstReturn);
    // Top-level statements (two-space indent) only: callbacks inside JSX may
    // call what they like.
    const lateHooks = after.split("\n").filter((l) => /^ {2}(const|let)?[^=]*=?\s*use[A-Z]\w*\(/.test(l) || /^ {2}use[A-Z]\w*\(/.test(l));
    expect(lateHooks).toEqual([]);
  });
});
