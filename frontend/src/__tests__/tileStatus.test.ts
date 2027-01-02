/** lib/tileState — the tile's status line (SPEC §5.3, §5.4): one state icon
 * and one plain sentence per state, never a time after it; "You sent: …"
 * until the agent replies; the special bodies; and what the card replaces. */

import { afterEach, describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { STATE_TONE } from "../icons/names";
import { deriveSessionState, type SessionState } from "../lib/sessionState";
import { clearStep, markStep } from "../lib/stage";
import {
  SENT_GRACE_MS,
  clockWords,
  dropSent,
  firstWords,
  noteSent,
  routeParked,
  sentLine,
  tileStatus,
} from "../lib/tileState";

const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });
const NOW = 1_800_000_000_000;
const derive = (i: Partial<Instance>) => deriveSessionState(i, { now: NOW, activity: i.activity as string | undefined });
const status = (o: Partial<Instance>) => {
  const i = inst(o);
  return tileStatus(i, derive(i), { now: NOW });
};
const ss = (o: Partial<SessionState>) => ({ inBell: false, restartable: false, tone: "attention", label: "", ...o }) as SessionState;
const fl = (o: Record<string, unknown>) =>
  ({ id: "f1", plan_name: "Ship it", cursor: 1, total: 5, state: "running", step: { id: "s", kind: "agent", title: "Push", state: "running", actor: "agent" }, ...o }) as never;

/** Nothing on the line says how long: no "3m", "12 min", "since", "ago". */
const NO_TIME = /\b\d+\s?(s|m|h|d|min|mins|minutes|hours)\b|\bago\b|\bsince\b/i;

afterEach(() => dropSent());

describe("the SPEC §5.3 sentences, one per state", () => {
  it("working: what it is doing, in the text colour", () => {
    const s = status({ activity: "working", purpose: "Writing tests for the reset token" });
    expect(s).toMatchObject({ icon: "st-working", word: "Working", sentence: "Writing tests for the reset token", needsYou: false });
    expect(STATE_TONE[s.icon]).toBe("text");
  });

  it("asks you (permission): what it wants to run", () => {
    const s = status({
      activity: "clarify",
      asking: { kind: "dialog", text: "Do you want to proceed?", ts: 1, dialog_id: "d", parsed: true, source: null, dialog: { question: "Bash command", command: "uv add redis", options: [] } },
    });
    expect(s).toMatchObject({ icon: "st-asks", word: "Asks you", sentence: "Wants to run: uv add redis", needsYou: true });
    expect(STATE_TONE[s.icon]).toBe("attn");
  });

  it("asks you (a choice): the question and how many options", () => {
    const s = status({
      activity: "clarify",
      asking: {
        kind: "dialog",
        select: true,
        text: null,
        ts: 1,
        dialog_id: "d",
        parsed: true,
        source: null,
        dialog: { question: "Which database should the dashboard stats use?", options: [{}, {}, {}] },
      },
    });
    expect(s).toMatchObject({ icon: "st-asks", sentence: "Which database should the dashboard stats use? (3 options)", needsYou: true });
  });

  it("a scrap of a screen read is never the sentence", () => {
    const s = status({ activity: "clarify", asking: { kind: "dialog", select: true, text: "ancel", ts: 1, dialog_id: "d", parsed: true, source: null } });
    expect(s.sentence).toBe("Asks you a question");    const p = status({ activity: "clarify", asking: { kind: "dialog", text: "ancel", ts: 1, dialog_id: "d", parsed: true, source: null } });
    expect(p.sentence).toBe("Wants your permission");
  });

  it("waits for you at a stop / paused at your stop / failed", () => {
    const at = tileStatus(inst({}), ss({ state: "needs_you", reason: "flight_you" }), { now: NOW });
    expect(at.icon).toBe("st-asks");
    const atStop = tileStatus(inst({ flight: fl({ state: "waiting_you", step: { title: "Look over the guide", actor: "you" } }) }), ss({ state: "needs_you", reason: "flight_you" }));
    expect(atStop.sentence).toBe("Waiting for you at Look over the guide");
    const paused = tileStatus(inst({ flight: fl({ state: "paused" }) }), ss({ state: "needs_you", reason: "flight_paused" }));
    expect(paused).toMatchObject({ icon: "st-paused", word: "Paused", sentence: "Paused before Push, as you asked", needsYou: true });
    const failed = tileStatus(
      inst({ flight: fl({ state: "halted", step: { title: "Run the tests" }, reason: "npm test, 2 of 43 tests" }) }),
      ss({ state: "needs_you", reason: "flight_halted", tone: "broken" }),
    );
    expect(failed).toMatchObject({ icon: "st-failed", word: "Failed", sentence: "Failed: npm test, 2 of 43 tests", needsYou: true });
    expect(STATE_TONE[failed.icon]).toBe("danger");
  });

  it("agent closed: red, the work is kept, not a needs-you", () => {
    const s = status({ activity: "offline" });
    expect(s).toMatchObject({ icon: "st-offline", word: "Agent closed", sentence: "The agent closed after a crash. Your work is kept.", needsYou: false });
  });

  it("at its limit: the account and the clock it resets at", () => {
    const until = Math.floor(NOW / 1000) + 3600;
    const s = status({ activity: "limit", profile_label: "Personal", queue: { limited_until: until } as never });
    expect(s.icon).toBe("st-waiting");
    expect(s.sentence).toBe("Waits for Personal to reset at " + clockWords(until));
    expect(s.word).toBe("Waits · " + clockWords(until));
    expect(STATE_TONE[s.icon]).toBe("muted");
  });

  it("at its limit, the rail row's line says why it waits, as the pane does", async () => {
    // Second desktop walk: the row said only its task, so a session stuck
    // at its limit read as one still at work.
    const { rowStatus } = await import("../components/sidebar/rowStatus");
    const row = (o: Partial<Instance>) => rowStatus(inst(o), derive(inst(o)), null, null, []);
    const until = Math.floor(NOW / 1000) + 3600;
    const at = row({ activity: "limit", profile_label: "Personal", queue: { limited_until: until } as never });
    expect(at.line).toBe("Waits for Personal to reset at " + clockWords(until));
    expect(at.line).toBe(status({ activity: "limit", profile_label: "Personal", queue: { limited_until: until } as never }).sentence);
    const open = row({ activity: "limit", profile_label: "Personal" });
    expect(open.line).toBe("Waits for Personal to reset");
    expect(row({ activity: "limit", profile_label: "default" }).line).toBe("Waits for its usage limit to reset");
    expect(row({ activity: "limit" }).needsYou).toBe(false);
  });

  it("queued for memory, asleep, moving", () => {
    const q = status({ waiting_for_memory: { position: 1, why: "memory", since: NOW / 1000 } as never });
    expect(q).toMatchObject({ icon: "st-waiting", word: "Waits · memory", sentence: "Waits · memory" });
    // Waiting its turn: the tile says what the rail, the Canvas node and the
    // phone say, one rule (judge D7), never "Waits for memory to start".
    const t = status({ waiting_for_memory: { position: 3, why: "queue", since: NOW / 1000 } as never });
    expect(t).toMatchObject({ icon: "st-waiting", word: "Waits its turn · 2 ahead", sentence: "Waits its turn · 2 ahead" });
    const a = status({ activity: "offline", sleeping: { since: NOW / 1000 - 600, reason: "idle" } as never });
    expect(a).toMatchObject({ icon: "st-waiting", word: "Asleep", sentence: "Asleep. Wakes on your next message", body: "asleep" });
    const m = status({ moving: true } as Partial<Instance>);
    expect(m).toMatchObject({ body: "moving", word: "Moving" });
    const r = status({ handoff: { receiving: true, from: "mac-mini", since: 1 } });
    expect(r).toMatchObject({ body: "moving", sentence: "Moving here from mac-mini…" });
  });

  it("idle; ready to review; landed", () => {
    // Idle leads with its word, as the Canvas and the legend say it (judge
    // N9); "Your turn" is retired (SPEC §17.4).
    expect(status({ activity: "idle" })).toMatchObject({ icon: "st-idle", word: "Idle", sentence: "Idle. Ready for your next message" });
    expect(status({ activity: "idle", stopped_by_you: 5 } as Partial<Instance>).sentence).toMatch(/^Idle\. /);
    const review = status({ activity: "idle", ready_to_check: { card: "rv_1", since: 1 } } as Partial<Instance>);
    // Its compact card has the two answers (SPEC §6.7, judge 7 daily 3).
    expect(review).toMatchObject({ icon: "st-review", word: "Review it", needsYou: true });
    const landed = status({ activity: "idle", pr_merged: true, pr_url: "https://github.com/acme/acme-web/pull/312" });
    expect(landed).toMatchObject({ icon: "st-landed", word: "Landed", sentence: "Landed: PR #312 merged" });
    expect(STATE_TONE[landed.icon]).toBe("done");
  });

  it("no sentence carries an age or a running time", () => {
    for (const o of [
      { activity: "working", purpose: "Fix the flaky test" },
      { activity: "idle" },
      { activity: "offline" },
      { activity: "offline", sleeping: { since: NOW / 1000 - 7200, reason: "idle" } },
      { activity: "limit", queue: { limited_until: NOW / 1000 + 600 } },
    ] as Partial<Instance>[])
      expect(status(o).sentence).not.toMatch(NO_TIME);
  });
});

describe("MindFlock's own step is the sentence while it lasts", () => {
  it("pushing, opening the PR: said, with the step's tooltip", () => {
    markStep("p", "push");
    const i = inst({ title: "p", activity: "idle", stage: "committed" });
    const s = tileStatus(i, derive(i), { now: NOW });
    expect(s.sentence).toBe("Pushing…");
    expect(s.tip).toBe("Pushing the branch to origin.");
    clearStep("p");
    markStep("p", "pr");
    expect(tileStatus(i, derive(i), { now: NOW }).sentence).toBe("Opening PR…");
    clearStep("p");
  });

  it("the repository's setup commands waiting for approval", () => {
    const s = status({ activity: "idle", setup: { state: "approval", approval: { repo: "acme" } } as never });
    expect(s.sentence).toBe("Waits for your approval to run its project's setup commands");
    expect(s.word).toBe("Waits for your approval");
  });
});

describe("You sent: <first words>", () => {
  it("shows right after a send, then while the agent works, and goes once it replies", () => {
    noteSent("t", "Add a test for the token expiry and run the suite", NOW);
    const idle = ss({ state: "idle" });
    expect(sentLine("t", idle, NOW + 1000)).toBe("Add a test for the token expiry and run the…");
    expect(sentLine("t", ss({ state: "working" }), NOW + SENT_GRACE_MS + 5000)).not.toBeNull();
    // The turn ended: the reply is in.
    expect(sentLine("t", idle, NOW + SENT_GRACE_MS + 9000)).toBeNull();
    expect(sentLine("t", ss({ state: "working" }), NOW + SENT_GRACE_MS + 9500)).toBeNull();
  });

  it("is the working tile's sentence", () => {
    const i = inst({ title: "w", activity: "working", purpose: "Fix the flaky test" });
    noteSent("w", "also check the date picker", NOW);
    expect(tileStatus(i, derive(i), { now: NOW + 100 }).sentence).toBe("You sent: also check the date picker");
  });

  it("first words, cut at a word", () => {
    expect(firstWords("short")).toBe("short");
    const long = firstWords("please rewrite the onboarding copy so that it reads plainly to people who never used a terminal");
    expect(long.endsWith("…")).toBe(true);
    expect(long.length).toBeLessThanOrEqual(49);
  });
});

describe("what the card replaces, and the parked route", () => {
  it("only states that stop until you act are needsYou", () => {
    expect(status({ activity: "clarify" }).needsYou).toBe(true);
    for (const a of ["working", "idle", "offline", "limit"]) expect(status({ activity: a }).needsYou).toBe(false);
  });

  it("routeParked: waiting for you, halted or paused", () => {
    expect(routeParked({ state: "waiting_you" })).toBe(true);
    expect(routeParked({ state: "halted" })).toBe(true);
    expect(routeParked({ state: "paused" })).toBe(true);
    expect(routeParked({ state: "running" })).toBe(false);
    expect(routeParked(null)).toBe(false);
  });

  it("clockWords says 3:40 pm", () => {
    const d = new Date(2026, 11, 24, 15, 40).getTime() / 1000;
    expect(clockWords(d)).toBe("3:40 pm");
    expect(clockWords(new Date(2026, 11, 24, 0, 5).getTime() / 1000)).toBe("12:05 am");
  });
});
