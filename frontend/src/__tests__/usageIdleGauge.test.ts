// The top bar's agent gauge with no plan window open said "Claude —", which
// read as broken. Nothing used yet is a number: "Claude 0%", and the tooltip
// says why (workspace sweep, pass 2).
import { describe, expect, it } from "vitest";
import { pillText } from "../components/usage/OverallUsage";

const ZERO = { cost: 0, input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } as never;
const prov = { name: "claude", label: "Claude", mode: "windowed", window: null } as never;

describe("the usage gauge with no window open", () => {
  it("reads 0%, with an empty meter, and says why", () => {
    const p = pillText({ default: "claude", providers: [prov] } as never, [prov], [], null, ZERO, {});
    expect(p.gauge).toEqual({ label: "Claude", share: 0, value: "0%", tone: "" });
    expect(p.title).toContain("Claude: nothing used yet");
    expect(p.head).toBe("Claude usage: none yet this window");
  });
});
