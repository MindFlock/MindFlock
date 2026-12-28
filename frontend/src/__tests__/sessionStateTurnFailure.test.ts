/** lib/sessionState — the row's `turn_failure` (the CLI's own report that
 * its last turn ended on an error: Claude's StopFailure hook).
 *
 * Pinned: a login failure ("auth") is the existing signed-out block
 * (`agentBlocked` → "Waits for sign-in", the Sign in chip), with no Setup login
 * probe needed and on an account profile too, only while the activity is
 * idle; the hint names the error and /login. A limit, a billing stop or a
 * plain error is no block (the activity says limit; the others change no
 * state). */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { agentBlocked, agentBlockedState, deriveSessionState, turnFailureOf } from "../lib/sessionState";

const NOW = 1_800_000_000_000;
const row = (activity: string, turn_failure: unknown, more: Partial<Instance> = {}): Partial<Instance> =>
  ({ title: "t", status: "running", program: "claude", activity, turn_failure, ...more }) as Partial<Instance>;
const AUTH = { kind: "auth", error: "authentication_failed", message: "API Error: 401" };

describe("turn_failure → the signed-out block", () => {
  it("a login failure waits for sign-in, with no login probe at all", () => {
    const b = agentBlocked(row("idle", AUTH), null, "idle");
    expect(b).toEqual({ name: "claude", why: "signed_out", exited: false, reported: "authentication_failed" });
    const ss = agentBlockedState(b!);
    expect(ss.state).toBe("needs_you");
    expect(ss.label).toBe("Waits for sign-in");
    expect(ss.inBell).toBe(true);
    expect(ss.hint).toContain("authentication_failed");
    expect(ss.hint).toContain("/login");
  });

  it("holds for a session on an account profile too", () => {
    const b = agentBlocked(row("idle", AUTH, { profile_effective: "work" } as Partial<Instance>), [], "idle");
    expect(b?.why).toBe("signed_out");
  });

  it("only while idle, and never for a device row", () => {
    expect(agentBlocked(row("working", AUTH), null, "working")).toBeNull();
    expect(agentBlocked(row("limit", AUTH), null, "limit")).toBeNull();
    expect(agentBlocked(row("idle", AUTH, { device: "mac" } as Partial<Instance>), null, "idle")).toBeNull();
  });

  it("a limit, billing or plain error is no block and no new state", () => {
    for (const kind of ["limit", "billing", "error"]) {
      expect(agentBlocked(row("idle", { kind, error: "x" }), null, "idle")).toBeNull();
    }
    expect(deriveSessionState(row("idle", { kind: "billing", error: "billing_error" }), { now: NOW }).state).toBe("idle");
    expect(deriveSessionState(row("limit", { kind: "limit", error: "rate_limit" }), { now: NOW }).state).toBe("limit");
  });

  it("the probe's own signed-out reading is unchanged (no `reported`)", () => {
    const logins = [{ name: "claude", installed: true, logged_in: false }] as never;
    expect(agentBlocked(row("idle", null), logins, "idle")).toEqual({ name: "claude", why: "signed_out", exited: false });
  });

  it("no field, or junk, is no failure", () => {
    expect(turnFailureOf(row("idle", undefined))).toBeNull();
    expect(turnFailureOf(row("idle", "auth"))).toBeNull();
  });
});
