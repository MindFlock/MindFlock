/** A session that has done its work is never "Waits for sign-in" on the
 * Setup probe alone (judge 8 review, fix 0): the web's agentBlocked (a row
 * from an older server) reads the shared cases the backend's
 * core/agent_block row_block reads (tests/unit/test_agent_block_done.py). */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import fixture from "./fixtures/agentBlock.json";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { agentBlocked, deriveSessionState } = await import("../lib/sessionState");
const { rowStatus } = await import("../components/sidebar/rowStatus");

type Login = "out" | "in" | "unknown" | "missing";
const LOGINS: Record<Login, { installed: boolean; logged_in: boolean | null }> = {
  out: { installed: true, logged_in: false },
  in: { installed: true, logged_in: true },
  unknown: { installed: true, logged_in: null },
  missing: { installed: false, logged_in: null },
};
const NOW = 1_800_000_000;
const row = (over: Record<string, unknown>): Partial<Instance> =>
  ({ title: "csv-export", provider: "codex", program: "codex", status: "running", activity: "idle", activity_since: NOW - 300, ...over }) as Partial<Instance>;
const logins = (l: Login) => [{ name: "codex", ...LOGINS[l] }] as never;

describe("the shared cases", () => {
  for (const c of fixture.cases) {
    it(c.name, () => {
      const inst = row(c.row);
      const got = agentBlocked(inst, logins(c.login as Login), String(inst.activity), c.screen);
      expect(got).toEqual(c.expect === null ? null : { name: "codex", ...c.expect });
    });
  }
});

describe("a finished session whose probe says signed out", () => {
  const FINISHED = { last_turn: "Done: fixed it", tokens: 52000, diff_stat: { files: 3 }, ready_to_check: { card: "c_csv", since: NOW - 200 } };
  const ss = (inst: Partial<Instance>) => deriveSessionState(inst, { activity: "idle", focused: null, now: NOW * 1000 });

  it("stays Ready to review on the rail (the server's reading: null)", () => {
    const inst = row({ ...FINISHED, agent_block: null });
    expect(agentBlocked(inst, logins("out"))).toBeNull();
    const r = rowStatus(inst, ss(inst), agentBlocked(inst, logins("out")));
    expect(r.state).toBe("review");
    expect(r.line).toBe("Ready to review");
  });

  it("stays Ready to review from an older server's row too (read here)", () => {
    const inst = row(FINISHED);
    expect(agentBlocked(inst, logins("out"))).toBeNull();
    expect(rowStatus(inst, ss(inst), agentBlocked(inst, logins("out"))).state).toBe("review");
  });

  it("a fresh one still waits for sign-in", () => {
    const inst = row({ tokens: 0 });
    const b = agentBlocked(inst, logins("out"));
    expect(b).toEqual({ name: "codex", why: "signed_out", exited: false });
    expect(rowStatus(inst, ss(inst), b).line).toBe("Waits for sign-in");
  });
});
