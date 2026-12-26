/** Words a newcomer can read (first-time judge, finding 9): the version is
 * the running one's, never "1.0" by hand; Join your flock… says who it is
 * for; the install sentence shows only under an agent MindFlock would
 * install; the saved prompts say what they ask; the long New form has no
 * second "More options" and its Route row sits above the fold; a claim with
 * no proof says so plainly. */

import { describe, expect, it } from "vitest";
import { whatsNewLabel } from "../components/help/HelpMenu";
import { consentShown } from "../components/firstrun/StepAgent";
import { JOIN_ASK } from "../components/firstrun/FirstRun";
import { BUILTIN_PRESETS } from "../lib/presets";
import { FOLD_WORDS } from "../components/dialogs/NewSessionDialog";
import { NO_PROOF } from "../components/todo/review/CheckCardDetail";
import TOPBAR from "../components/TopBar.tsx?raw";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import FIRSTRUN from "../components/firstrun/FirstRun.tsx?raw";

describe("the version", () => {
  it("the logo's tooltip says the running version, as Help does", () => {
    expect(TOPBAR).not.toMatch(/label="What's new in 1\.0"/);
    expect(TOPBAR).toContain("whatsNewLabel(engineVersion(useDoctor().data?.version))");
    expect(whatsNewLabel("0.24.0")).toBe("What's new in 0.24");
    expect(whatsNewLabel("")).toBe("What's new");
  });
});

describe("the first screen", () => {
  it("Join your flock… is said for whom, first", () => {
    expect(JOIN_ASK).toBe("Already use MindFlock on another computer?");
    expect(FIRSTRUN.indexOf("{JOIN_ASK}")).toBeLessThan(FIRSTRUN.indexOf("Join your flock…\n"));
  });
  it("the install sentence only under an agent MindFlock would install", () => {
    for (const state of ["missing", "installing", "failed"] as const) expect(consentShown({ name: "a", label: "A", state })).toBe(true);
    for (const state of ["signed-in", "sign-in", "installed", "api-key"] as const) expect(consentShown({ name: "a", label: "A", state })).toBe(false);
    expect(consentShown(undefined)).toBe(false);
  });
});

describe("the New form", () => {
  it("the saved prompts say what they ask for", () => {
    const names = BUILTIN_PRESETS.map((p) => p.name);
    expect(names).not.toContain("Push the plan: a thirtieth of the time");
    expect(names).not.toContain("What would a new team build?");
    expect(names).toContain("Find what blocks a much faster plan");
    expect(names).toContain("Ask how a new team would build this");
  });
  it("no second More options inside More options; the Route row is above the fold", () => {
    expect(FOLD_WORDS).not.toMatch(/more options/i);
    const fold = DIALOG.slice(DIALOG.indexOf('id="new-advanced"'));
    expect(fold.slice(0, fold.indexOf("</summary>"))).not.toContain("More options");
    expect(DIALOG.indexOf('id="new-ft-row"')).toBeLessThan(DIALOG.indexOf('id="new-advanced"'));
  });
});

describe("a check card", () => {
  it("a claim with no proof says so plainly", () => {
    expect(NO_PROOF).toBe("Not checked: only the agent says so");
    expect(NO_PROOF).not.toContain("claim only");
  });
});
