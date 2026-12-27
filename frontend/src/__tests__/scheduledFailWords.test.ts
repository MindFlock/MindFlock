/** A failed scheduled run says it was a scheduled run, and which one, and
 * its "What to do" describes the buttons that are there (judge 3, D12: the
 * weekly-digest card said "A stop failed" and "Open the session… fix it,
 * then Run it again" over a "Please fix it"). */

import { describe, expect, it } from "vitest";
import type { Instance, OutboxWaiting } from "../api/types";
import { failureFacts, type RunFailure } from "../lib/unattended";
import { decisionCards } from "../lib/decisions";
import { cardFace, faceFailure, fixInWords, fixWhat } from "../lib/cardFace";
import { buttonWords, type WordSet } from "../lib/buttonWords";

const AT = 1_765_800_000;
const STEP_FAILED: RunFailure = {
  code: "step_failed",
  text: "Build the digest failed: 1 failed (exit 1)",
  fix: "Open the session to see what it said, fix it, then Run it again",
  retry: "Run it again runs “Build the digest” again",
  step: "Build the digest",
  at: AT,
  device: "",
};

const digest = {
  title: "weekly-digest",
  status: "Ready",
  flight: {
    id: "f1",
    plan_name: "weekly-digest",
    state: "halted",
    by: "schedule",
    step: { id: "s2", title: "Build the digest", state: "failed" },
    step_id: "s2",
    failure: STEP_FAILED,
  },
} as unknown as Instance;

const whatToDo = (f: RunFailure | undefined) => failureFacts(f, AT).find((x) => x.label === "What to do")?.text;

describe("a scheduled route that stopped on a failed stop", () => {
  for (const set of ["plain", "friendly", "casual"] as WordSet[]) {
    it(set + ": names the run, and What to do names the buttons drawn", () => {
      const [c] = decisionCards({ instances: [digest], waiting: [] });
      expect(c.want).toBe("Scheduled run of “weekly-digest” didn't succeed");
      const face = cardFace(c, set);
      const yes = face.yes!.label;
      expect(yes).toBe(buttonWords("failed_stop", set)[0]);
      const todo = whatToDo(faceFailure(c, face))!;
      expect(todo).toBe(fixWhat(yes, "“Build the digest”"));
      // Every button it names is drawn: the Yes and Run it again.
      expect(todo.startsWith(yes + ":")).toBe(true);
      const drawn = [face.yes, face.no, ...face.quiet, ...face.extras].filter(Boolean).map((b) => b!.label);
      expect(drawn).toContain("Run it again");
      expect(todo).toContain("Run it again");
      // Without the face it said "fix it, then Run it again" over a "Please fix it".
      expect(whatToDo(c.failure)).toBe(STEP_FAILED.fix);
    });
  }
});

describe("a scheduled run with no route", () => {
  const w = (action = true): OutboxWaiting =>
    ({
      key: "unattended::u1",
      kind: "unattended",
      title: "",
      text: "Scheduled run of “weekly-digest” didn't succeed",
      reason: "claude stopped on an error",
      since: AT,
      actions: action ? ["run_now", "dismiss"] : ["dismiss"],
      unattended: {
        key: "u1",
        name: "weekly-digest",
        by: "schedule",
        device: "",
        reason: { code: "agent_error", text: "claude stopped on an error", fix: "Open the session to see it, then Run it again", at: AT },
        action: action ? { kind: "run_template", template: "digest" } : {},
      },
    }) as unknown as OutboxWaiting;

  for (const set of ["plain", "friendly", "casual"] as WordSet[]) {
    it(set + ": names its run button, the one drawn", () => {
      const [c] = decisionCards({ instances: [], waiting: [w()] });
      const face = cardFace(c, set);
      expect(face.yes!.label).toBe(buttonWords("scheduled_failure", set)[0]);
      expect(whatToDo(faceFailure(c, face))).toBe("Open the session to see it, then " + face.yes!.label);
    });
  }
  it("with no button to run it, says where to run it from", () => {
    const [c] = decisionCards({ instances: [], waiting: [w(false)] });
    const face = cardFace(c);
    expect(whatToDo(faceFailure(c, face))).toBe("Open the session to see it, then run it again from Incoming › Scheduled");
    expect(fixInWords("x, then Run it again", "Try again")).toBe("x, then Try again");
  });
});
