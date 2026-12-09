/** lib/sessionState — the row's `turn_failure` (the CLI's own report that
 * its last turn ended on an error: Claude's StopFailure hook).
 *
 * Pinned: a login failure reads "Signed out" and a billing one "Account
 * problem", both red, in the bell, under the needs_input switch, and only
 * while the activity is idle; a limit or a plain error changes nothing here
 * (the activity says limit; an error is a turn that ended). */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { deriveSessionState, notifyRuleFor, turnFailureOf } from "../lib/sessionState";

const NOW = 1_800_000_000_000;
const row = (activity: string, turn_failure: unknown): Partial<Instance> =>
  ({ title: "t", status: "running", activity, turn_failure }) as Partial<Instance>;

describe("turn_failure", () => {
  it("signed out", () => {
    const ss = deriveSessionState(
      row("idle", { kind: "auth", error: "authentication_failed", message: "API Error: 401" }),
      { now: NOW }
    );
    expect(ss.state).toBe("needs_you");
    expect(ss.reason).toBe("signed_out");
    expect(ss.label).toBe("Signed out");
    expect(ss.tone).toBe("broken");
    expect(ss.inBell).toBe(true);
    expect(ss.hint).toContain("authentication_failed");
    expect(ss.hint).toContain("/login");
    expect(notifyRuleFor(ss)).toBe("needs_input");
  });

  it("account problem", () => {
    const ss = deriveSessionState(row("idle", { kind: "billing", error: "billing_error" }), { now: NOW });
    expect(ss.reason).toBe("account_blocked");
    expect(ss.label).toBe("Account problem");
    expect(ss.tone).toBe("broken");
  });

  it("only while idle: working or a question wins", () => {
    const f = { kind: "auth", error: "authentication_failed" };
    expect(deriveSessionState(row("working", f), { now: NOW }).state).toBe("working");
    expect(deriveSessionState(row("clarify", f), { now: NOW }).reason).toBe("question");
  });

  it("a limit or a plain error changes nothing", () => {
    expect(deriveSessionState(row("limit", { kind: "limit", error: "rate_limit" }), { now: NOW }).state).toBe("limit");
    const ss = deriveSessionState(row("idle", { kind: "error", error: "server_error" }), { now: NOW });
    expect(ss.state).toBe("idle");
    expect(ss.inBell).toBe(false);
  });

  it("no field, or junk, is no failure", () => {
    expect(turnFailureOf(row("idle", undefined))).toBeNull();
    expect(turnFailureOf(row("idle", "auth"))).toBeNull();
    expect(deriveSessionState(row("idle", null), { now: NOW }).state).toBe("idle");
  });
});
