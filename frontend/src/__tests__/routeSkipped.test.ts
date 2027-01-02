/** A finished route that skipped a failed stop names it (day-two audit, f):
 * the same words as the server's finish_title / event detail. */

import { describe, expect, it } from "vitest";
import { skippedFailures, skippedWords, type Flight } from "../lib/flights";
import LIST from "../components/routes/RunningList.tsx?raw";

const step = (id: string, title: string) => ({ id, kind: "command", title, config: {}, on_fail: "skip" });
const f = (states: Record<string, unknown>) =>
  ({ steps: [step("s1", "Build"), step("s2", "CI"), step("s3", "Docs")], step_states: states }) as unknown as Pick<Flight, "steps" | "step_states">;

describe("a route finished with a skipped failure", () => {
  it("names the stops that failed and were moved past, in route order", () => {
    const one = f({ s2: { state: "failed", detail: { moved_on: true } }, s1: { state: "done", detail: {} } });
    expect(skippedFailures(one)).toEqual(["CI"]);
    expect(skippedWords(one)).toBe("CI failed and was skipped");
    const two = f({ s3: { state: "failed", detail: { moved_on: true } }, s1: { state: "failed", detail: { moved_on: true } } });
    expect(skippedWords(two)).toBe("Build, Docs failed and were skipped");
  });
  it("a failure that halted, or none, says nothing", () => {
    expect(skippedWords(f({ s2: { state: "failed", detail: {} } }))).toBe("");
    expect(skippedWords(f({}))).toBe("");
  });
  it("Finished today's row says it beside the time", () => {
    expect(LIST).toContain('<span className="rl-skipped">{skippedWords(item.flight)}</span>');
  });
});
