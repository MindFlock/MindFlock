/** Judge 5 daily 6: the failed-stop and scheduled-run-failed cards said the
 * error twice (in the title and again under it) and laid No and Yes out
 * differently from every other card. The title says the error once; the
 * layout half is in decisionCard.test.ts. */

import { describe, expect, it } from "vitest";
import { code, css } from "./sourceText";

const { errorOnce } = await import("../lib/cardFace");

describe("a failed stop's title says the error once", () => {
  it("keeps up to the stop, drops the error that the card shows below", () => {
    expect(errorOnce("“Run the tests” failed: exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed")).toBe("“Run the tests” failed");
    expect(errorOnce("Scheduled run of “Weekly digest” failed at “Check the links”: exited 1: 3 links are broken")).toBe(
      "Scheduled run of “Weekly digest” failed at “Check the links”"
    );
    expect(errorOnce("Webhook run failed at “Push”: rejected")).toBe("Webhook run failed at “Push”");
  });

  it("a title with no error after it is kept", () => {
    expect(errorOnce("“Run the tests” failed")).toBe("“Run the tests” failed");
    expect(errorOnce("Scheduled run of “Weekly digest” failed at “Check the links”")).toBe("Scheduled run of “Weekly digest” failed at “Check the links”");
    expect(errorOnce("Couldn't read the stop")).toBe("Couldn't read the stop");
  });

  it("is applied after the server's title, only to a failed stop that shows its error", () => {
    const face = code("lib/cardFace.ts");
    expect(face).toContain("failedOnce(servedHeadline(");
    expect(face).toContain('if (card.kind === "halted" && (card.reason || card.failure)) face.headline = errorOnce(face.headline);');
  });

  it("the small row sits above the pair, which keeps the size of every other card's", () => {
    expect(css("components/decisions/Decisions.css")).toMatch(/\.dc-card \.dc-quiet-row \{[^}]*display: flex;/);
    expect(code("components/decisions/DecisionCard.tsx")).toMatch(/<div className="dc-quiet-row">[\s\S]*?<\/div>\s*\)\}\s*<div className="dc-actions">\s*\{face\.no && button\(face\.no, false\)\}\s*\{face\.yes && button\(face\.yes, true\)\}/);
  });
});
