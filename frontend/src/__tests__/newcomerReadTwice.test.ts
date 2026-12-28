/** Newcomer judge 5, "Words I had to read twice" (wave 1.23 point 11): the
 * ones made plainer without changing what they mean. Each pin here failed
 * on the old words. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { CORNER_FOOT } from "../components/decisions/CornerCard";
import { FAR_LEAD } from "../components/decisions/FarChip";
import { BOX_HINT } from "../components/dialogs/newSession/startWords";
import { whyLine } from "../components/omnibox/placer";
import { MOVE_MID_TURN } from "../lib/sessionActions";

describe("words a newcomer read twice", () => {
  it("the corner card says what is kept and how to answer", () => {
    expect(CORNER_FOOT).toBe("What you were typing is kept. Click this card, or press Alt+A, to answer from the keyboard.");
  });

  it("Yes says what else it does; one line per session", () => {
    expect(FAR_LEAD).toBe("Yes also does:");
    expect(BOX_HINT).toContain("each line starts its own session");
    expect(BOX_HINT).not.toContain("several lines several sessions");
  });

  it("a near name is not 'You named it'", () => {
    expect(whyLine({ how: "name", reason: "Closest to “add-dark-mod-tog”: add-dark-mode-toggle." })).toBe(
      "Closest to “add-dark-mod-tog”: add-dark-mode-toggle."
    );
    expect(whyLine({ how: "name", reason: "You named it." })).toBe("You named it");
  });

  it("the ask dialog's number says what it is, and moving says 'in the middle of a task'", () => {
    const ask = code("components/dialogs/AskDialog.tsx");
    // Judge 6: "Row 3" still meant nothing; the title names the session,
    // and its row is on hover.
    expect(ask).not.toContain('className="ask-slot"');
    expect(ask).not.toMatch(/>\s*Row \{slot\}/);
    expect(ask).toContain('title={slot ? name + " is row " + slot + " in the sidebar" : undefined}');
    expect(MOVE_MID_TURN).not.toContain("mid-turn");
    for (const f of ["components/dialogs/MoveSessionDialog.tsx", "components/dialogs/MoveToRepoDialog.tsx", "components/flights/DeviceBlocks.tsx"]) {
      expect(code(f)).toContain("Even if it is in the middle of a task");
      expect(code(f)).not.toContain("Even if it is mid-turn");
    }
  });
});
