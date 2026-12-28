/** Judge 8, finding 4: after "Looks great: commit, push, open PR" the
 * session said nothing of what happened. The pane went back to "Done. Look
 * over its work", the rail still said "Ready to review", and the bell row was
 * headed "Didn't work" with no session name.
 *
 * Now the session says it (lib/shipOutcome, read by the rail's rowStatus and
 * the pane's tileStatus) until its next change of state, and a failure in the
 * bell is headed by the session's name. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { shipOutcomeOf, shortReason, prWords } = await import("../lib/shipOutcome");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { tileStatus } = await import("../lib/tileState");
const { deriveSessionState } = await import("../lib/sessionState");
const { foldedHeading } = await import("../components/NotificationsBell");

const AT = 1_800_000_000;
const row = (autopilot: Partial<NonNullable<Instance["autopilot"]>> | null, over: Partial<Instance> = {}): Partial<Instance> => ({
  title: "release-notes",
  status: "running" as Instance["status"],
  activity: "idle",
  activity_since: AT - 60,
  stage: "pushed" as Instance["stage"],
  autopilot: autopilot
    ? ({ depth: "pr", state: "halted", step: "push", reason: "gh isn't installed on this computer. Install it or connect GitHub.", source: "session", item: "", at: AT, ...autopilot } as Instance["autopilot"])
    : null,
  ...over,
});

const both = (inst: Partial<Instance>) => {
  const ss = deriveSessionState(inst, { activity: String(inst.activity || "idle"), focused: null, now: AT * 1000 });
  return { rail: rowStatus(inst, ss), pane: tileStatus(inst, ss, { now: AT * 1000 }) };
};

describe("the session says what came of shipping it", () => {
  it("pushed, PR not opened: the short reason, in the pane and on the rail, waiting on you", () => {
    const inst = row({});
    expect(shipOutcomeOf(inst)).toEqual({
      ok: false,
      line: "Pushed · PR not opened: gh isn't installed on this computer",
      tip: expect.stringContaining("Try again"),
    });
    const { rail, pane } = both(inst);
    expect(rail.line).toBe("Pushed · PR not opened: gh isn't installed on this computer");
    expect(rail.needsYou).toBe(true); // the icon opens its card: Try again
    expect(rail.line).not.toBe("Ready to review");
    expect(pane.sentence).toBe("Pushed · PR not opened: gh isn't installed on this computer");
    expect(pane.needsYou).toBe(true); // the pane shows its card, with Try again
    expect(pane.sentence).not.toMatch(/Look over its work/);
  });

  it("success says what was done", () => {
    const inst = row({ state: "done", step: "pr", reason: "", url: "https://github.com/acme/api/pull/12" }, { stage: "pr" as Instance["stage"], pr_url: "https://github.com/acme/api/pull/12" });
    expect(shipOutcomeOf(inst)?.line).toBe("PR #12 opened");
    const { rail, pane } = both(inst);
    expect(rail.line).toBe("PR #12 opened");
    expect(rail.needsYou).toBe(false);
    expect(pane.sentence).toBe("PR #12 opened");
    expect(shipOutcomeOf(row({ depth: "push", state: "done", step: "push", reason: "" }))?.line).toBe("Pushed");
  });

  it("until the next change of state", () => {
    // The agent worked after the run stopped: the session reads as itself.
    expect(shipOutcomeOf(row({}, { activity_since: AT + 30 }))).toBeNull();
    expect(shipOutcomeOf(row({}, { activity: "working" }))).toBeNull();
    // Still running, or a route's own run: nothing here.
    expect(shipOutcomeOf(row({ state: "running" }))).toBeNull();
    expect(shipOutcomeOf(row({ source: "flight" }))).toBeNull();
    // An older server (no time on the record) changes nothing.
    expect(shipOutcomeOf(row({ at: undefined }))).toBeNull();
    expect(shipOutcomeOf(row(null))).toBeNull();
  });

  it("a stop before the push says what was done", () => {
    const inst = row({ step: "commit", reason: "rejected: the remote has newer work" }, { stage: "committed" as Instance["stage"] });
    expect(shipOutcomeOf(inst)?.line).toBe("Committed · not pushed: rejected: the remote has newer work");
  });

  it("a reason is cut to its first sentence and a word", () => {
    expect(shortReason("No remote. Add one first.")).toBe("No remote");
    expect(shortReason("x ".repeat(80)).length).toBeLessThanOrEqual(60);
    expect(prWords("https://github.com/a/b/pull/318")).toBe("PR #318");
  });
});

describe("the bell row is headed by the session's name, never only Didn't work", () => {
  const sessions = ["release-notes", "search-index"];
  it("the answer's own toast carries its session", () => {
    const h = foldedHeading({ title: "Committed and pushed. Not done: open the PR (gh isn't installed).", message: "release-notes", icon: "st-failed", stays: true }, sessions);
    expect(h.name).toBe("release-notes");
  });
  it("a failure that names its session in the words", () => {
    const h = foldedHeading({ title: "Shipping failed on release-notes: gh isn't installed", icon: "st-failed", stays: true }, sessions);
    expect(h).toEqual({ name: "release-notes", text: "Shipping failed on release-notes: gh isn't installed" });
    // Part of a longer word is not a name.
    expect(foldedHeading({ title: "Shipping failed on release-notes-2: x", icon: "st-failed", stays: true }, sessions).name).toBe("Didn't work");
  });
});
