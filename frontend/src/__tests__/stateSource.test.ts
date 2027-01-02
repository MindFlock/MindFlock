/** Where a session's state comes from (pass-2 judge M1, M2, M3).
 *
 * M1: an agent that died reads Offline — never Idle — and never folds as
 *     quiet. Its chip is the word "Agent closed"; Restart is the button.
 * M2: finished work with an open check card (the row's `ready_to_check`,
 *     the cards "N to check" counts) reads "Review it"; "Committed" is
 *     no chip word.
 * M3: the finder's chip is the table's word (lib/stateWords `chipOf`). */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import {
  READY_TO_CHECK_HINT,
  deriveSessionState,
  dropActivity,
  effectiveActivity,
  noteActivity,
  readyToCheckOf,
} from "../lib/sessionState";
import { STATE_WORDS, chipOf } from "../lib/stateWords";
import { HELD_CHIP } from "../lib/heldOffline";
import { chipState } from "../lib/stage";
import { railChipWords } from "../lib/railChip";
import { finderState } from "../lib/sessionFinder";
import { tileStatus } from "../lib/tileState";

const row = (o: Partial<Instance>): Instance => ({ title: "t", status: "running", ...o }) as unknown as Instance;

describe("M1: an agent that died reads Offline, at once", () => {
  it("a crashed row is Offline in the failed tone — never Idle, never quiet, not need-you", () => {
    for (const r of [
      row({ title: "db-migration", activity: "offline" }),
      row({ title: "db-migration", activity: "offline", held_offline: true, held_reason: "the agent crashed" } as Partial<Instance>),
    ]) {
      const ss = deriveSessionState(r, { activity: "offline" });
      const c = chipOf(ss, r);
      expect(ss.state).toBe("offline");
      expect(c.label).toBe("Agent closed");
      expect(c.tone).toBe("failed");
      expect(c.tone).not.toBe("quiet"); // the rail's quiet fold takes only "quiet" (railPin foldQuiet)
      expect(c.label).not.toBe(STATE_WORDS.idle.label);
      expect(ss.restartable).toBe(true);
      expect(chipState(r, ss).label).toBe("Agent closed");
      expect(tileStatus(r, ss).icon).toBe("st-offline"); // the tile's red icon, no band
      expect(STATE_WORDS[c.key!].needsYou).toBe(false); // red, but not "need you"
    }
  });

  it("the chip carries the state alone: Restart is the button, never the chip's words", () => {
    expect(HELD_CHIP).toBe("Agent closed");
    const r = row({ activity: "offline", held_offline: true } as Partial<Instance>);
    expect(chipState(r).label).toBe("Agent closed");
    expect(railChipWords(chipState(r).label).chip).toBe("Agent closed");
  });

  it("an offline poll is shown at once, not after a second poll that may never re-render", () => {
    // The 2-poll debounce stalled: an identical poll keeps the rows'
    // reference, App's effect never runs, and the crash kept saying Idle.
    noteActivity(row({ title: "crash", activity: "idle" }));
    noteActivity(row({ title: "crash", activity: "offline" }));
    expect(effectiveActivity(row({ title: "crash" }))).toBe("offline");
    // …and a relaunch is shown at once too.
    noteActivity(row({ title: "crash", activity: "idle" }));
    expect(effectiveActivity(row({ title: "crash" }))).toBe("idle");
    // working ↔ idle keeps its flicker guard.
    noteActivity(row({ title: "crash", activity: "working" }));
    expect(effectiveActivity(row({ title: "crash" }))).toBe("idle");
    dropActivity("crash");
  });
});

describe("a session listed before its agent was read reads Starting, never Idle", () => {
  // backend server.UNREAD_ACTIVITY: a row made a moment ago (or every row on
  // a cold start) says activity "starting" until the first probe. Idle would
  // read as free for work; Sleep would be offered on it.
  it("reads Starting, in the muted tone, with nothing to restart", () => {
    const s = deriveSessionState(row({ title: "fresh", activity: "starting" }));
    expect([s.state, s.label, s.tone, s.restartable, s.inBell]).toEqual(["starting", "Starting", "muted", false, false]);
    expect(s.hint).toBe("Starting its agent");
  });

  it("its first reading shows at once; going back into it keeps the 2-poll wait", () => {
    noteActivity(row({ title: "fresh", activity: "starting" }));
    expect(effectiveActivity(row({ title: "fresh" }))).toBe("starting");
    noteActivity(row({ title: "fresh", activity: "working" }));
    expect(effectiveActivity(row({ title: "fresh" }))).toBe("working");
    dropActivity("fresh");
    // A restarted server lists every session as starting for a few seconds:
    // one such poll does not flash Starting over a session seen idle.
    noteActivity(row({ title: "seen", activity: "idle" }));
    noteActivity(row({ title: "seen", activity: "starting" }));
    expect(effectiveActivity(row({ title: "seen" }))).toBe("idle");
    noteActivity(row({ title: "seen", activity: "idle" }));
    expect(effectiveActivity(row({ title: "seen" }))).toBe("idle");
    dropActivity("seen");
  });
});

describe("M2: finished work with an open check card reads Ready to check", () => {
  const ready = { card: "rv_release-notes-abc123", since: 1_800_000_000 };

  it("reads the row's ready_to_check", () => {
    expect(readyToCheckOf(row({ ready_to_check: ready } as Partial<Instance>))).toEqual(ready);
    expect(readyToCheckOf(row({}))).toBeNull();
    expect(readyToCheckOf(row({ ready_to_check: null } as Partial<Instance>))).toBeNull();
    expect(readyToCheckOf(row({ ready_to_check: { card: "" } } as Partial<Instance>))).toBeNull();
  });

  it("an idle session with an open card: the table's Ready to check, on every surface", () => {
    const r = row({ title: "release-notes", activity: "idle", stage: "committed", ready_to_check: ready } as Partial<Instance>);
    const ss = deriveSessionState(r, { activity: "idle" });
    expect(ss.label).toBe("Review it");
    expect(ss.inBell).toBe(false);
    expect(ss.hint).toBe(READY_TO_CHECK_HINT);
    expect(chipOf(ss, r)).toEqual({ key: "ready_to_check", label: "Review it", tone: STATE_WORDS.ready_to_check.tone });
    expect(chipState(r, ss).label).toBe("Review it"); // rail + grid: not "Committed"
    expect(tileStatus(r, ss)).toMatchObject({ icon: "st-review", word: "Review it" }); // the tile says it as its icon
    expect(finderState(ss, r).label).toBe("Review it"); // the finder said "Idle"
    expect(STATE_WORDS.ready_to_check.needsYou).toBe(false); // calm: it asks nothing
  });

  it("anything that waits on you, works, or died outranks it", () => {
    const base = { ready_to_check: ready } as Partial<Instance>;
    expect(deriveSessionState(row({ ...base, activity: "working" }), { activity: "working" }).label).toBe("Working");
    expect(deriveSessionState(row({ ...base, activity: "clarify" }), { activity: "clarify" }).label).toBe("Asks you");
    expect(deriveSessionState(row({ ...base, activity: "offline" }), { activity: "offline" }).label).toBe("Agent closed");
  });

  it('"Committed" is no chip word: an idle committed branch without a card reads Idle', () => {
    const r = row({ title: "c1", activity: "idle", stage: "committed" });
    const c = chipState(r, deriveSessionState(r, { activity: "idle" }));
    expect(c.label).toBe("Idle");
    expect(c.title).toContain("Committed");
    // The rail's run-piece override still says "Committed": the rail cuts
    // it to the table's word, the fact in the tooltip.
    expect(railChipWords("Committed")).toEqual({ chip: "Idle", detail: "Committed", line: false });
  });
});

describe("M3: the finder speaks the table", () => {
  it("cuts a sentence chip to the table's word, in the table's tone", () => {
    const paused = deriveSessionState(
      row({ activity: "idle", flight: { id: "f1", state: "paused", reason: "halt point", plan_name: "Reindex", step: { title: "Push" } } } as unknown as Partial<Instance>),
      { activity: "idle" }
    );
    expect(paused.label).toBe("Paused before Push");
    expect(finderState(paused)).toEqual({ label: "Paused", tone: "attention" });
    const step = deriveSessionState(
      row({ activity: "idle", flight: { id: "f2", state: "waiting_you", plan_name: "Docs", step: { title: "Look over the new guide", actor: "you" } } } as unknown as Partial<Instance>),
      { activity: "idle" }
    );
    expect(finderState(step)).toEqual({ label: "Asks you", tone: "attention" });
    const off = deriveSessionState(row({ activity: "offline" }), { activity: "offline" });
    expect(finderState(off)).toEqual({ label: "Agent closed", tone: "broken" });
    const idle = deriveSessionState(row({ activity: "idle" }), { activity: "idle" });
    expect(finderState(idle).label).toBe("Idle");
  });

  it("a rarer state keeps its own label and fine tone", () => {
    const lim = deriveSessionState(row({ activity: "limit" }), { activity: "limit" });
    expect(finderState(lim)).toEqual({ label: lim.label, tone: "waiting" });
  });
});
