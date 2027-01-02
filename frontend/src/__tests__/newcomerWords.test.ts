/** The newcomer walk's plain words and quiet asks (N8): no jargon on the
 * first-run line, and no /voice read for a session that is closed. */

import { describe, expect, it } from "vitest";
import MIC from "../components/TopBarMic.tsx?raw";
import START from "../components/firstrun/StartLine.tsx?raw";
import NEEDS_CSS from "../components/decisions/HomeNeeds.css?raw";
import HOME_CSS from "../components/home/home.css?raw";

describe("the newcomer's words", () => {
  it("the no-commits line says it plainly", () => {
    expect(START).not.toContain("own copy would be empty");
    expect(START).toContain("has no saved work yet (no commit), so the agent would start from an empty folder.");
  });
  it("a closed session (no row) is not asked for its Say line", () => {
    expect(MIC).toContain("if (!row || !hasLocalSayLine(title, row)) return;");
    expect(MIC).toContain('if (!instRow(title)) return speak(tracker.take(title, "", null));');
  });
  it("the Needs you band never covers the prompt line: it shrinks and scrolls, the field does not (N5)", () => {
    const band = NEEDS_CSS.slice(NEEDS_CSS.indexOf(".home-need {"), NEEDS_CSS.indexOf("}", NEEDS_CSS.indexOf(".home-need {")));
    expect(band).toContain("flex: 0 1 auto;");
    expect(band).toContain("max-height: 40%;");
    expect(band).toContain("overflow-y: auto;");
    const field = HOME_CSS.slice(HOME_CSS.indexOf(".home-field {"), HOME_CSS.indexOf("}", HOME_CSS.indexOf(".home-field {")));
    expect(field).toContain("flex: none;");
  });
});
