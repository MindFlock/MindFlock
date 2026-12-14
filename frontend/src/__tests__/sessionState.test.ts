/** lib/sessionState — the ONE session state every channel reads.
 *
 * Pinned: every row of the table (state, tone, label, who is in the bell,
 * restartable), limit with and without a known resume time, idle that says
 * "N files uncommitted" (calmly, out of the bell) only after 20 minutes on
 * uncommitted changes, offline that is
 * restartable locally but not on a proxied device row, and the notify switch
 * each state answers to. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import {
  UNCOMMITTED_IDLE_S,
  attentionPriority,
  deriveSessionState,
  fmtClock,
  idleUncommittedText,
  notifyRuleFor,
  uncommittedWhat,
} from "../lib/sessionState";

const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });
const NOW = 1_800_000_000_000; // epoch ms, fixed

describe("deriveSessionState — the table", () => {
  it.each([
    ["starting (loading)", inst({ status: "loading" }), "starting", "muted", "Starting", false],
    ["starting (pending)", inst({ pending: true }), "starting", "muted", "Starting", false],
    ["starting (setup running)", inst({ setup: { state: "running" } as Instance["setup"] }), "starting", "muted", "Starting", false],
    ["working", inst({ activity: "working" }), "working", "working", "Working", false],
    ["needs you — question", inst({ activity: "clarify" }), "needs_you", "attention", "Question", true],
    ["needs you — pre-commit", inst({ activity: "idle", stage: "interrupt" }), "needs_you", "attention", "Pre-commit failed", true],
    [
      "needs you — checks",
      inst({ activity: "idle", stage: "committed", check: { state: "failed" } as Instance["check"] }),
      "needs_you",
      "attention",
      "Checks failing",
      true,
    ],
    ["needs you — setup", inst({ setup: { state: "failed" } as Instance["setup"] }), "needs_you", "attention", "Setup failed", true],
    ["idle", inst({ activity: "idle", stage: "agent" }), "idle", "neutral", "Awaiting task", false],
    ["limit", inst({ activity: "limit" }), "limit", "waiting", "Waiting on limit", false],
    ["offline", inst({ activity: "offline" }), "offline", "broken", "Agent closed", true],
  ] as const)("%s", (_name, row, state, tone, label, inBell) => {
    const ss = deriveSessionState(row, { now: NOW, activity: row.activity as string | undefined });
    expect(ss.state).toBe(state);
    expect(ss.tone).toBe(tone);
    expect(ss.label).toBe(label);
    expect(ss.inBell).toBe(inBell);
  });

  it("names the reason a session needs you", () => {
    const act = (a: string, o: Partial<Instance> = {}) =>
      deriveSessionState(inst({ activity: a, ...o }), { now: NOW, activity: a }).reason;
    expect(act("clarify")).toBe("question");
    expect(act("idle", { stage: "interrupt" })).toBe("precommit_failed");
    expect(act("idle", { check: { state: "failed" } as Instance["check"] })).toBe("checks_failing");
    expect(act("idle", { setup: { state: "failed" } as Instance["setup"] })).toBe("setup_failed");
    expect(act("working")).toBeUndefined();
  });

  it("nobody-acts states and the agent's own state never reach the bell", () => {
    for (const a of ["working", "limit"])
      expect(deriveSessionState(inst({ activity: a }), { now: NOW, activity: a }).inBell).toBe(false);
    expect(deriveSessionState(inst({ status: "loading" }), { now: NOW }).inBell).toBe(false);
  });

  it("a stale check result is not 'checks failing'", () => {
    const ss = deriveSessionState(
      inst({ activity: "idle", check: { state: "failed", stale: true } as unknown as Instance["check"] }),
      { now: NOW, activity: "idle" }
    );
    expect(ss.state).toBe("idle");
    expect(ss.reason).toBeUndefined();
  });

  it("setup failed outranks the agent's activity (prompts are held)", () => {
    const ss = deriveSessionState(inst({ activity: "working", setup: { state: "failed" } as Instance["setup"] }), {
      now: NOW,
      activity: "working",
    });
    expect(ss.reason).toBe("setup_failed");
  });

  it("a working agent with a failed pre-commit is Working — the agent acts, not you", () => {
    const ss = deriveSessionState(inst({ activity: "working", stage: "interrupt" }), { now: NOW, activity: "working" });
    expect(ss.state).toBe("working");
    expect(ss.inBell).toBe(false);
  });
});

describe("limit", () => {
  it("says when it resumes once the window is known", () => {
    const until = NOW / 1000 + 1800;
    const ss = deriveSessionState(
      inst({ activity: "limit", queue: { limited_until: until } as Instance["queue"] }),
      { now: NOW, activity: "limit" }
    );
    expect(ss.resumeAt).toBe(until);
    expect(ss.label).toBe("Waiting on limit, resumes " + fmtClock(until));
    expect(ss.label).toMatch(/resumes \d\d:\d\d$/);
    expect(ss.tone).toBe("waiting");
    expect(ss.inBell).toBe(false);
  });

  it("stays a plain 'Waiting on limit' without one, or with an expired one", () => {
    const none = deriveSessionState(inst({ activity: "limit" }), { now: NOW, activity: "limit" });
    expect(none.resumeAt).toBeUndefined();
    expect(none.label).toBe("Waiting on limit");
    const past = deriveSessionState(
      inst({ activity: "limit", queue: { limited_until: NOW / 1000 - 5 } as Instance["queue"] }),
      { now: NOW, activity: "limit" }
    );
    expect(past.resumeAt).toBeUndefined();
    expect(past.label).toBe("Waiting on limit");
  });
});

describe("idle on uncommitted changes", () => {
  const dirty = { files: 2, additions: 12, deletions: 3, uncommitted: { files: 2, additions: 12, deletions: 3 } };
  const at = (idleS: number, o: Partial<Instance> = {}, diff: unknown = dirty) =>
    deriveSessionState(
      inst({ activity: "idle", stage: "agent", diff_stat: diff as Instance["diff_stat"], activity_since: NOW / 1000 - idleS, ...o }),
      { now: NOW, activity: "idle" }
    );

  it("says what it is after 20 minutes idle — calm, out of the bell", () => {
    const fresh = at(UNCOMMITTED_IDLE_S - 60);
    expect(fresh.uncommitted).toBeUndefined();
    expect(fresh.label).toBe("Awaiting task");
    const left = at(UNCOMMITTED_IDLE_S + 60);
    expect(left.state).toBe("idle");
    expect(left.reason).toBeUndefined();
    expect(left.inBell).toBe(false);
    expect(left.tone).toBe("neutral");
    expect(left.label).toBe("Awaiting task");
    expect(notifyRuleFor(left)).toBe("");
    expect(left.uncommitted).toEqual({ files: 2, additions: 12, deletions: 3, idleS: UNCOMMITTED_IDLE_S + 60 });
    expect(idleUncommittedText(left.uncommitted!)).toBe("2 files uncommitted · idle 21m");
    // The hint: the words, the line counts, and what you can do — never
    // "unfinished work" or "possibly stuck".
    expect(left.hint).toMatch(/^2 files uncommitted · idle 21m \(\+12 \u22123\)\n/);
    expect(left.hint).toContain("Nothing is waiting on you");
    expect(left.hint).toContain("Commit…");
    expect(left.hint).toContain("Carry on");
    expect(left.hint).not.toMatch(/unfinished work|possibly stuck/);
  });

  it("names one file, and falls back to line counts from a server with no file count", () => {
    expect(uncommittedWhat({ files: 1, additions: 3, deletions: 0 })).toBe("1 file uncommitted");
    expect(uncommittedWhat({ files: 0, additions: 120, deletions: 4 })).toBe("+120 \u22124 uncommitted");
    const old = at(3 * 3600, {}, { files: 1, additions: 5, deletions: 1, uncommitted: { additions: 5, deletions: 1 } });
    expect(idleUncommittedText(old.uncommitted!)).toBe("+5 \u22121 uncommitted · idle 3h");
  });

  it("is left out where it says nothing about the session's own work", () => {
    const long = UNCOMMITTED_IDLE_S + 600;
    // In place on a person's own checkout: the changes may be theirs.
    expect(at(long, { in_place: true }).uncommitted).toBeUndefined();
    // A background job that will wake the agent: it is waiting, not left.
    const job = (state: string) => [{ pid: 1, id: "j", command: "sleep 9", state }] as unknown as Instance["background"];
    expect(at(long, { background: job("waiting") }).uncommitted).toBeUndefined();
    expect(at(long, { background: job("running") }).uncommitted).toBeUndefined();
    // …but a stuck job never wakes it: still said.
    expect(at(long, { background: job("stuck") }).uncommitted).toBeDefined();
    // A route in flight owns the next step (its own Commit stop included).
    const flight = (state: string) => ({ id: "f1", state, plan_name: "p", step: { title: "Checks" } }) as unknown as Instance["flight"];
    expect(at(long, { flight: flight("running") }).uncommitted).toBeUndefined();
    // A route a person paused says "Paused by you" instead (round 5).
    const paused = at(long, { flight: flight("paused") });
    expect(paused.uncommitted).toBeUndefined();
    expect(paused.label).toBe("Paused by you");
    // A finished route's leftovers are the session's own: still said.
    expect(at(long, { flight: flight("done") }).uncommitted).toBeDefined();
    // Paused and sleeping sessions have their own words.
    expect(at(long, { status: "paused" }).label).toBe("Paused");
    expect(at(long, { status: "paused" }).uncommitted).toBeUndefined();
    const asleep = at(long, { sleeping: { since: NOW / 1000 - 60, reason: "idle" } as Instance["sleeping"] });
    expect(asleep.label).toBe("Sleeping");
    expect(asleep.uncommitted).toBeUndefined();
  });

  it("a committed-and-left branch has nothing to say", () => {
    const ss = deriveSessionState(
      inst({ activity: "idle", stage: "committed", diff_stat: { files: 0, additions: 0, deletions: 0 } as unknown as Instance["diff_stat"], activity_since: NOW / 1000 - 36000 }),
      { now: NOW, activity: "idle" }
    );
    expect(ss.inBell).toBe(false);
    expect(ss.uncommitted).toBeUndefined();
  });

  it("an unknown activity_since never counts as idle time", () => {
    const ss = deriveSessionState(
      inst({ activity: "idle", stage: "agent", diff_stat: dirty as unknown as Instance["diff_stat"], activity_since: 0 }),
      { now: NOW, activity: "idle" }
    );
    expect(ss.uncommitted).toBeUndefined();
  });
});

describe("offline", () => {
  it("is restartable on a local row, and offers the chip's Restart", () => {
    const ss = deriveSessionState(inst({ activity: "offline" }), { now: NOW, activity: "offline" });
    expect(ss.restartable).toBe(true);
    expect(ss.tone).toBe("broken");
    expect(ss.inBell).toBe(true);
  });

  it("is not restartable on a row proxied from another device (read-only)", () => {
    const ss = deriveSessionState(inst({ title: "mini::t", device: "mini", activity: "offline" }), {
      now: NOW,
      activity: "offline",
    });
    expect(ss.state).toBe("offline");
    expect(ss.restartable).toBe(false);
  });

  it("killed and coming back by itself: out of the bell, says why, still restartable", () => {
    const reason = "The agent was killed (likely out of memory) — it restarts by itself once memory has recovered";
    const ss = deriveSessionState(inst({ activity: "offline", auto_revive: { state: "pending", reason } }), {
      now: NOW,
      activity: "offline",
    });
    expect(ss.state).toBe("offline");
    expect(ss.inBell).toBe(false);
    expect(ss.restartable).toBe(true);
    expect(ss.hint).toBe(reason);
  });

  it("left Offline after too many kills: back in the bell, with the reason", () => {
    const reason = "Killed 4 times in the last hour (likely out of memory) — left Offline";
    const ss = deriveSessionState(inst({ activity: "offline", auto_revive: { state: "gave_up", reason } }), {
      now: NOW,
      activity: "offline",
    });
    expect(ss.inBell).toBe(true);
    expect(ss.hint).toBe(reason);
  });
});

describe("outside the table", () => {
  it("paused is muted, 'Paused', not in the bell", () => {
    const ss = deriveSessionState(inst({ status: "paused", activity: "clarify" }), { now: NOW, activity: "clarify" });
    expect(ss.label).toBe("Paused");
    expect(ss.tone).toBe("muted");
    expect(ss.inBell).toBe(false);
  });

  it("a missing folder is broken, 'Missing', not restartable and not in the bell", () => {
    const ss = deriveSessionState(inst({ workspace_missing: true, activity: "offline" }), { now: NOW, activity: "offline" });
    expect(ss.label).toBe("Missing");
    expect(ss.tone).toBe("broken");
    expect(ss.restartable).toBe(false);
    expect(ss.inBell).toBe(false);
  });
});

describe("the bell's order and the notify switches", () => {
  const of = (o: Partial<Instance>, a: string) => deriveSessionState(inst({ activity: a, ...o }), { now: NOW, activity: a });

  it("ranks a question first, then broken, then checks", () => {
    expect(attentionPriority(of({}, "clarify"))).toBe(0);
    expect(attentionPriority(of({ stage: "interrupt" }, "idle"))).toBe(1);
    expect(attentionPriority(of({ setup: { state: "failed" } as Instance["setup"] }, "idle"))).toBe(1);
    expect(attentionPriority(of({}, "offline"))).toBe(1);
    expect(attentionPriority(of({ check: { state: "failed" } as Instance["check"] }, "idle"))).toBe(2);
  });

  it("names the Settings → Notifications switch that gates each toast and badge", () => {
    expect(notifyRuleFor(of({}, "clarify"))).toBe("needs_input");
    expect(notifyRuleFor(of({ stage: "interrupt" }, "idle"))).toBe("precommit_failed");
    expect(notifyRuleFor(of({ setup: { state: "failed" } as Instance["setup"] }, "idle"))).toBe("setup_failed");
    expect(notifyRuleFor(of({ check: { state: "failed" } as Instance["check"] }, "idle"))).toBe("checks_failing");
    expect(notifyRuleFor(of({}, "offline"))).toBe("session_offline");
    expect(notifyRuleFor(of({}, "working"))).toBe("");
  });
});
