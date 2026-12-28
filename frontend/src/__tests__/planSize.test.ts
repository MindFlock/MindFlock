/** The line above a long plan: how big it is, from its own text (judge 6
 * daily, finding 3). Counts only what it can read; nothing when it can't. */

import { describe, expect, it } from "vitest";
import { filesNamed, planSizeLine } from "../lib/planSize";
import { planBlocks } from "../lib/planPrompt";
import { code, css, cssRule } from "./sourceText";

const PLAN = [
  "# Rewrite billing",
  "",
  "## Read",
  "1. Read `src/billing/export_csv.py` and its tests",
  "2. Note how amounts round",
  "   - check the `Decimal` use",
  "## Change",
  "1. Move rounding into src/billing/money.py",
  "2. Update tests/test_export_csv.py",
  "3. Run the tests",
  "## Done when",
  "- the export keeps two decimals (see https://example.com/docs/a.md)",
  "- version 1.4.0 ships",
].join("\n");

describe("planSizeLine", () => {
  it("counts the numbered steps (not the Done when bullets), the main-level parts and the files named", () => {
    expect(planSizeLine(PLAN)).toBe("5 steps in 3 parts · names 3 files");
  });
  it("leaves out what it can't count, and says nothing with nothing to count", () => {
    expect(planSizeLine("Just do the thing.\nThen another thing.")).toBe("");
    expect(planSizeLine("- one\n- two")).toBe("2 steps");
    expect(planSizeLine("- one\n  - nested")).toBe("1 step");
    // A lone title heading is not a part.
    expect(planSizeLine("# Title\n- a\n- b")).toBe("2 steps");
    expect(planSizeLine("## A\ntext\n## B\nmore in README.md")).toBe("2 parts · names 1 file");
  });
  it("names a file once, never a URL or a version", () => {
    const f = filesNamed(planBlocks(PLAN));
    expect(f.sort()).toEqual(["src/billing/export_csv.py", "src/billing/money.py", "tests/test_export_csv.py"]);
  });
});

describe("the plan card shows it above a long plan only", () => {
  it("is drawn from planSizeLine when the plan is long", () => {
    const src = code("components/decisions/PlanCard.tsx");
    expect(src).toContain('const sizeLine = long ? planSizeLine(plan.text) : "";');
    expect(src).toContain('{sizeLine && <p className="plan-size">{sizeLine}</p>}');
    expect(cssRule(css("components/decisions/PlanCard.css"), ".plan-size")).toContain("color: var(--muted)");
  });
});
