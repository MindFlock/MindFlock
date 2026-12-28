/** Judge 8's "Words I had to read twice" and Settings, made plain: the old
 * words are gone from the screens that said them, and Access & security says
 * what a gate change and a new token do to your phone and open pages. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { AUTO_CLOSE_LABEL } from "../components/settings/screens/AgentOrchestration";
import { REVIVE_LABEL } from "../components/settings/screens/General";
import { PLAN_FROM_SCREEN } from "../lib/planPrompt";
import { perRunWords } from "../components/work/ScheduledTab";

const GONE: [string, string][] = [
  ["lib/tours/welcome.ts", "until the count says otherwise"],
  ["components/work/SavedSetups.tsx", ">\n        Saved text\n"],
  ["components/dialogs/TemplateEditor.tsx", "Skipped while the last run"],
  ["components/work/ScheduledTab.tsx", '" on a timer"'],
  ["components/palette/CommandPalette.tsx", "next Verify that needs you"],
  ["components/settings/screens/Security.tsx", "Regenerate"],
  ["components/settings/screens/Spending.tsx", "Plan-window budget"],
  ["components/settings/screens/AgentOrchestration.tsx", '"Workers per lead"'],
  ["components/settings/screens/AgentOrchestration.tsx", 'label="In total"'],
];

describe("judge 8's words, plain", () => {
  it.each(GONE)("%s no longer says %j", (file, old) => {
    expect(code(file)).not.toContain(old);
  });

  it("the new words", () => {
    expect(AUTO_CLOSE_LABEL).toBe("Close workers when they're done");
    expect(REVIVE_LABEL).toBe("Restart agents when MindFlock starts again");
    expect(PLAN_FROM_SCREEN).toBe("MindFlock copied this plan from the agent's terminal.");
    expect(perRunWords(null)).toBe("Its cost shows here once it has run");
  });

  it("Access & security says what happens to the phone and open pages", () => {
    const sec = code("components/settings/screens/Security.tsx");
    expect(sec).toContain("Always asks every browser for it, this one too; a scanned phone stays signed in");
    expect(sec).toContain("so copy it first");
    expect(sec).toContain("After a new one, scan the QR on your phone");
    expect(sec).toContain("Make a new token…");
    expect(sec).toContain("This browser \" +\n                \"stays signed in.");
  });
});
