/** Recently closed's "Hand off…" said nothing about what happens (workspace
 * sweep follow-up, 2026-12-15): it is "Continue in a new session…", with a
 * tooltip saying what carries over, and the Past session dialog it opens
 * uses the same words. The row keeps its class (recent-handoff). */

import { describe, expect, it } from "vitest";
import RECENT from "../components/dialogs/RecentDialog.tsx?raw";
import PAST from "../components/sessionSearch/PastSessionDialog.tsx?raw";
import SEARCH from "../lib/sessionSearch.ts?raw";

const constant = (name: string) => {
  const m = SEARCH.match(new RegExp("export const " + name + " =\\s*\"([^\"]+)\""));
  return m ? m[1] : "";
};

describe("Continue in a new session (was Hand off…)", () => {
  it("is named for what happens, and its tooltip says what carries over", () => {
    expect(constant("CONTINUE_LABEL")).toBe("Continue in a new session");
    const title = constant("CONTINUE_TITLE");
    for (const part of ["new session", "the task", "what was done", "what is still open", "the files it changed"])
      expect(title).toContain(part);
  });

  it("the Recently closed row wears it, keeping its class", () => {
    const at = RECENT.indexOf('className="recent-handoff"');
    expect(at).toBeGreaterThan(0);
    const btn = RECENT.slice(at, RECENT.indexOf("</button>", at));
    expect(btn).toContain("title={CONTINUE_TITLE}");
    expect(btn).toContain('{CONTINUE_LABEL + "…"}');
    expect(btn).not.toContain("Hand off");
  });

  it("the dialog it opens says the same, and no person-read string says hand-off", () => {
    expect(PAST).toContain("<strong title={CONTINUE_TITLE}>{CONTINUE_LABEL}</strong>");
    // Quoted strings and JSX text, less class names (past-handoff stays).
    const strings = (PAST.match(/"[^"\n]*"|>[^<>{}\n]+</g) || []).filter((x) => !/^"past-[\w-]*"$/.test(x)).join("\n");
    expect(strings).not.toMatch(/hand(-| )?off/i);
  });
});
