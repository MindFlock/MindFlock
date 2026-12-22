/** A terminal attached afresh shows its session's last screen, not a blank. */
import { describe, expect, it } from "vitest";
import { KEEPSAKE_MAX, KEEPSAKE_MS, keepsakePlan, PARKED_MAX } from "../lib/terminals";
import terminals from "../lib/terminals.ts?raw";
import css from "../components/grid/paneOverlays.css?raw";

describe("keepsakePlan", () => {
  it("keeps the newest and drops the oldest past the limit", () => {
    let order: string[] = [];
    for (const k of ["a", "b", "c", "d"]) order = keepsakePlan(order, k, 3).order;
    expect(order).toEqual(["b", "c", "d"]);
    expect(keepsakePlan(["a", "b", "c"], "d", 3).drop).toEqual(["a"]);
  });

  it("moves a screen kept again to the newest end, once", () => {
    expect(keepsakePlan(["a", "b", "c"], "a", 3)).toEqual({ order: ["b", "c", "a"], drop: [] });
  });

  it("is a short list: a few screens, not every session's", () => {
    expect(KEEPSAKE_MAX).toBeGreaterThanOrEqual(PARKED_MAX);
    expect(KEEPSAKE_MAX).toBeLessThanOrEqual(8);
    expect(KEEPSAKE_MS).toBeLessThanOrEqual(5000);
  });
});

describe("the wiring", () => {
  it("keeps the screen of a terminal that drew, when it is disposed", () => {
    const dispose = terminals.slice(terminals.indexOf("    dispose(keep = false) {"));
    expect(dispose.slice(0, dispose.indexOf("term.dispose()"))).toContain("keepScreen(title, wsPath, term.element)");
  });

  it("drops the last screen only after the terminal's own bytes are painted", () => {
    const at = terminals.indexOf("if (keepsake && attached) {");
    expect(at).toBeGreaterThan(0);
    const body = terminals.slice(at, at + 400);
    expect(body).toContain('term.write("", () =>');
    expect(body).toContain("requestAnimationFrame");
  });

  it("keeps a screen only for a terminal let go to make room, and forgets it on any other release", () => {
    const park = terminals.slice(terminals.indexOf("export function parkTerms("));
    expect(park.slice(0, park.indexOf("\n}\n"))).toContain("releaseTerms(t, true)");
    const rel = terminals.slice(terminals.indexOf("export function releaseTerms("));
    const body = rel.slice(0, rel.indexOf("\n}\n"));
    expect(body).toContain("if (!keepScreens) forgetScreens(title);");
    expect(body).toContain("dispose(keepScreens)");
    expect(terminals).toContain("if (keep && booted && !hadKeepsake");
  });

  it("keeps the loading cover out of the way while a last screen shows, and takes no input", () => {
    expect(css).toContain(".pane-term:has(.term-keepsake) > .term-loading");
    const box = css.slice(css.indexOf(".term-container > .term-keepsake-box {"));
    expect(box.slice(0, box.indexOf("}"))).toContain("pointer-events: none");
    expect(box.slice(0, box.indexOf("}"))).toContain("height: 0");
  });
});
