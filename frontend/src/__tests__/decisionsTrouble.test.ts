/** The kinds that had no card: an agent that exited or crashed, a usage
 * limit, failing checks, a Verify that failed or waits on you. Each is built
 * from state the server already sends (the row's activity, `check`,
 * `verify`, `queue.limited_until`, the test plans) — no new detection. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code, squash } from "./sourceText";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { decisionCards, stackTally, tallyWords, TROUBLE_KINDS, FAMILY_OF, KIND_WORDS, typeWords } = await import("../lib/decisions");
const { cardFace, keyHints } = await import("../lib/cardFace");
const { needsYouCount, needsYouRows } = await import("../lib/needsYou");

const NOW = Math.floor(Date.now() / 1000);
const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 60, diff_stat: null, workspace_missing: false, last_turn: null, ...extra }) as Instance;
const asks = inst("asks", { asking: { kind: "question", text: "Should I push?", ts: NOW, dialog_id: null, parsed: false, source: null } });
const verify = (state: string, extra: object = {}) => ({ state, plan: "p1", steps: { total: 3, agent_done: 2, human: 1 }, human_steps: [], failed_steps: [], detail: "", at: NOW - 30, ...extra });

describe("an agent that exited or crashed", () => {
  const cards = decisionCards({ instances: [inst("api", { activity: "offline" })] });
  it("is a card: Restart it / Leave it, a note restarts it too", () => {
    expect(cards.map((c) => c.kind)).toEqual(["agent_stopped"]);
    const f = cardFace(cards[0]);
    expect(f.headline).toBe("Its agent stopped — nothing runs until it is restarted");
    expect(f.tone).toBe("failed");
    expect(f.yes).toMatchObject({ label: "Restart it", effect: "Starts the agent again, with its conversation", key: "Y", run: { do: "approve" } });
    expect(f.no).toMatchObject({ label: "Leave it", effect: "Takes it off this list. The agent stays stopped", run: { do: "reject" } });
    expect(f.no?.note).toBeUndefined();
    expect(f.extras.map((b) => b.label)).toEqual(["Restart it with a note…", "Open the diff", "Open the session"]);
    expect(cards[0].approve.op).toEqual({ op: "restart" });
    expect(cards[0].reject.op).toEqual({ op: "dismiss" });
    expect(cards[0].presence).toBe("down");
  });
  it("one that comes back by itself (killed for memory) is not", () => {
    const back = inst("api", { activity: "offline", auto_revive: { state: "pending", reason: "Coming back" } } as Partial<Instance>);
    expect(decisionCards({ instances: [back] })).toEqual([]);
  });
  it("held offline after a crash (out of the bell): still a card", () => {
    const held = inst("api", { activity: "offline", held: true, held_reason: "crash" } as Partial<Instance>);
    const c = decisionCards({ instances: [held] });
    expect(c.map((x) => x.kind)).toEqual(["agent_stopped"]);
    expect(cardFace(c[0]).lookAt?.text).toMatch(/Restart|Start/);
  });
  it("another device's session, and a paused one, are not", () => {
    expect(decisionCards({ instances: [inst("mini::api", { activity: "offline", device: "mini" } as Partial<Instance>)] })).toEqual([]);
    expect(decisionCards({ instances: [inst("api", { activity: "offline", status: "paused" })] })).toEqual([]);
  });
  it("a session whose own card already waits on you gets no second card", () => {
    const flight = { id: "f1", plan_name: "Ship it", cursor: 0, total: 2, state: "halted", step: { id: "s1", kind: "command", title: "Run the tests", state: "failed", actor: "agent" } } as unknown as Instance["flight"];
    const c = decisionCards({ instances: [inst("api", { activity: "offline", flight })] });
    expect(c.map((x) => x.kind)).toEqual(["halted"]);
    expect(c[0].presence).toBe("down");
  });
  it("a second stop is a new card (its key carries when)", () => {
    const again = decisionCards({ instances: [inst("api", { activity: "offline", activity_since: NOW })] })[0];
    expect(again.key).not.toBe(cards[0].key);
  });
});

describe("a usage limit", () => {
  const until = NOW + 3600;
  const card = decisionCards({ instances: [inst("api", { activity: "limit", queue: { limited_until: until } } as Partial<Instance>)] })[0];
  it("says when it carries on, and has one button: nothing to decide", () => {
    expect(card.kind).toBe("usage_limit");
    expect(card.want).toMatch(/^Hit its usage limit — it carries on at \d\d:\d\d$/);
    const f = cardFace(card);
    expect(f.yes).toMatchObject({ label: "OK, let it wait", effect: "Takes it off this list. It carries on when the limit resets" });
    expect(f.no).toBeNull();
    expect(f.lookAt?.text).toBe("Nothing is lost: what it was doing waits in its queue.");
    expect(keyHints(f).map((h) => h.key)).not.toContain("N");
  });
  it("with no reset time it says so in words", () => {
    const c = decisionCards({ instances: [inst("api", { activity: "limit" })] })[0];
    expect(c.want).toBe("Hit its usage limit — it carries on when the limit resets");
  });
});

describe("failing checks", () => {
  it("Please fix it tells the agent; Leave it takes the card away", () => {
    const c = decisionCards({ instances: [inst("api", { check: { state: "failed", failed_step: "lint" } } as Partial<Instance>)] })[0];
    expect(c.kind).toBe("checks_failed");
    expect(c.want).toBe("Its checks failed at “lint”");
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Please fix it", effect: "Tells the agent to find out why, fix it and run them again" });
    expect(c.approve.op).toEqual({ op: "revive_send", text: "The checks failed at “lint”. Find out why, fix it, and run the checks again." });
    expect(f.no?.label).toBe("Leave it");
    expect(f.lookAt?.text).toBe("Pushing waits until they pass.");
    expect(f.tone).toBe("failed");
  });
  it("a failed pre-commit says the commit did not happen", () => {
    const c = decisionCards({ instances: [inst("api", { stage: "interrupt", failed_step: "ruff" })] })[0];
    expect(c.kind).toBe("checks_failed");
    expect(c.want).toBe("Its pre-commit failed at “ruff”");
    expect(c.reason).toBe("The commit did not happen.");
  });
});

describe("a Verify", () => {
  it("that waits on you: Verified / Not verified…, its steps under How to check", () => {
    const v = verify("needs_you", { human_steps: [{ id: "h1", text: "Open the export page", expect: "A CSV downloads" }] });
    const c = decisionCards({ instances: [inst("api", { verify: v } as Partial<Instance>)] }).find((x) => x.kind === "verify")!;
    expect(c.want).toBe("Verify left 1 step for you to try");
    expect(c.prep.steps).toEqual([{ text: "Open the export page", expect: "A CSV downloads" }]);
    const f = cardFace(c);
    expect(f.yes).toMatchObject({ label: "Verified", effect: "Marks it verified: you tried the steps and they worked" });
    expect(f.no).toMatchObject({ label: "Not verified…", effect: "The agent gets what you saw and fixes it" });
    expect(f.no?.note?.ask).toBe("What did you see?");
    expect(c.steer.op).toEqual({ op: "verify", act: "not_verified", plan: "p1" });
    expect(f.extras.map((b) => b.label)).toContain("Open the checks");
    expect(f.tone).toBe("attention");
  });
  it("that failed: Please fix it hands what failed to its agent", () => {
    const v = verify("failed", { failed_steps: [{ id: "s2", text: "Export a CSV", note: "got a 500" }] });
    const c = decisionCards({ instances: [inst("api", { verify: v } as Partial<Instance>)] }).find((x) => x.kind === "verify")!;
    expect(c.want).toBe("Its Verify failed");
    const f = cardFace(c);
    expect(f.lookAt?.text).toBe("Export a CSV — got a 500");
    expect(f.yes).toMatchObject({ label: "Please fix it", effect: "Its agent gets what failed, fixes it, then Verify runs again" });
    expect(c.approve.op).toEqual({ op: "verify", act: "fix", plan: "p1" });
    expect(f.no?.label).toBe("Leave it");
    expect(c.reject.op).toEqual({ op: "verify", act: "dismiss", plan: "p1" });
    expect(f.tone).toBe("failed");
  });
});

describe("where they sit, and what is counted", () => {
  const all = [asks, inst("down", { activity: "offline" }), inst("lim", { activity: "limit" })];
  it("after what an agent asks; the need-you number does not count them", () => {
    const cards = decisionCards({ instances: all });
    expect(cards.map((c) => c.kind)).toEqual(["question", "agent_stopped", "usage_limit"]);
    expect(stackTally(cards)).toEqual({ needs: 1, check: 0, trouble: 2 });
    expect(tallyWords(stackTally(cards))).toBe("1 needs you · 2 stopped or failing");
    // The same number the rail, the bell and the phone say.
    expect(needsYouCount(needsYouRows({ instances: all }))).toBe(1);
  });
  it("every new kind has its words and its look", () => {
    expect([...TROUBLE_KINDS]).toEqual(["agent_stopped", "usage_limit", "checks_failed", "verify", "branch_moved", "pr_checks"]);
    for (const k of TROUBLE_KINDS) {
      expect(KIND_WORDS[k]).toBeTruthy();
      expect(FAMILY_OF[k]).toBeTruthy();
      expect(typeWords({ kind: k }, FAMILY_OF[k])).not.toBe("");
    }
    expect(typeWords({ kind: "agent_stopped" }, "halted")).toBe("Agent stopped");
  });
  it("the run: Restart brings it back with no words; Verify uses its own routes", () => {
    const run = squash(code("lib/decisionsRun.ts"));
    expect(run).toContain('case "restart": return await reviveSend(card, "", ctx);');
    expect(run).toContain('return await confirmVerified(op.plan, true, "", { session: name });');
    expect(run).toContain("return await confirmVerified(op.plan, false, text, { session: name });");
    expect(run).toContain("return await fixInSession(op.plan, title);");
    expect(run).toContain("return await dismissVerify(op.plan, name);");
  });
});
