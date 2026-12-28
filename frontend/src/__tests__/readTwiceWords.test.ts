/** Words a newcomer read twice (judge 4, "Words I had to read twice"),
 * said plainly in few words: New's Task hint, the session menu's Queue
 * prompt…, Workers… and Couldn't do this… notes, Sleep's reason on screen,
 * the built-in routes' heading. (Needs you's empty line is in
 * needsYouStack.test.ts; Dispatch's head and Undo line are the SPEC's
 * words, §8.2, and stay.) */

import { describe, expect, it } from "vitest";
import { actionNote, type ActionCtx } from "../lib/sessionActionTable";
import { SLEEP_ON_SCREEN } from "../lib/wake";
import { OTHER_ROUTES } from "../components/routes/RoutePicker";
import { code } from "./sourceText";

const ctx = (inst: object) => ({ title: "s", inst, shared: false }) as unknown as ActionCtx;

describe("the words a newcomer read twice", () => {
  it("New's Task hint says what an empty task does", () => {
    const src = code("components/dialogs/newSession/PromptFold.tsx");
    expect(src).toContain('hint = "what the agent works on; leave it empty to start with no task"');
    expect(src).not.toContain("blank starts it idle");
  });

  it("the session menu says when a queued prompt goes, what workers are, and where Couldn't do puts it", () => {
    expect(actionNote("queue", ctx({}))).toBe("sent when the agent is free");
    expect(actionNote("workers", ctx({ flock: false }))).toBe("helper sessions it starts");
    expect(actionNote("workers", ctx({ flock: true }))).toBe("on every prompt");
    expect(actionNote("couldntDo", ctx({}))).toBe("put it on the Couldn’t do list, to try later");
  });

  it("Sleep greyed on screen says why in its first words", () => {
    expect(SLEEP_ON_SCREEN.split(". ")[0]).toBe("Not while it is on screen");
  });

  it("the built-in routes are headed as such, on Routes and in New", () => {
    expect(OTHER_ROUTES).toBe("Built-in routes");
    expect(code("components/routes/RouteList.tsx")).toContain('<h2 className="re-group">Built-in routes</h2>');
  });
});
