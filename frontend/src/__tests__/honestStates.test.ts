/** Honest sends and end states (backend core/send_outcome.py, core/agent_io
 * "Honest end states", addons/notify.py "Quiet when you are looking").
 *
 * Pinned: "Stopped by you" (neutral, ■) and "Can't confirm it finished"
 * (muted, ◌, never "Idle"/done) with their own glyph shape on the chip and
 * rail dot; a question still outranks both; the unconfirmed-send line; and
 * the presence report the phone push reads. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import {
  CANT_CONFIRM_GLYPH,
  CANT_CONFIRM_LABEL,
  STOPPED_BY_YOU_LABEL,
  STOPPED_GLYPH,
  deriveSessionState,
} from "../lib/sessionState";
import { chipState } from "../lib/stage";
import { rowStatus } from "../components/sidebar/rowStatus";
import { KEPT_LINE, keptOnError, plainUnconfirmed, sendFailedLine, unconfirmedLine, unsureLines } from "../lib/sendOutcome";
import { ApiError } from "../api/client";
import SEND_PROMPT from "../lib/sendPrompt.ts?raw";
import MOBILE from "../../../backend/web/static/mobile.js?raw";
import { PRESENCE_EVERY_MS, presenceChanged, presenceReport } from "../lib/lookingPresence";
import ROW from "../components/sidebar/SidebarRow.tsx?raw";
import QUERIES from "../state/queries.ts?raw";
import QUEUE from "../components/grid/QueueTab.tsx?raw";
import TOASTS from "../components/EventToasts.tsx?raw";
import NOTIF from "../components/settings/screens/Notifications.tsx?raw";

const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });
const NOW = 1_800_000_000_000;
const ss = (o: Partial<Instance>) => deriveSessionState(inst(o), { now: NOW, activity: o.activity as string });

describe("honest end states", () => {
  it("stopped by you is neutral, out of the bell, with a square", () => {
    const s = ss({ activity: "idle", stopped_by_you: 1_799_999_990 });
    expect(s.label).toBe(STOPPED_BY_YOU_LABEL);
    expect(s.tone).toBe("neutral");
    expect(s.inBell).toBe(false);
    expect(s.end).toBe("stopped");
    expect(s.glyph).toBe(STOPPED_GLYPH);
    expect(s.hint).toMatch(/nothing went wrong/);
  });

  it("can't confirm it finished never reads as idle/done", () => {
    for (const why of ["no_report", "probe"] as const) {
      const s = ss({ activity: "idle", end_unconfirmed: why });
      expect(s.label).toBe(CANT_CONFIRM_LABEL);
      expect(s.label).not.toBe("Idle");
      expect(s.end).toBe("unconfirmed");
      expect(s.glyph).toBe(CANT_CONFIRM_GLYPH);
      expect(s.inBell).toBe(false);
    }
    expect(ss({ activity: "idle", end_unconfirmed: "probe" }).hint).toMatch(/couldn't read/);
  });

  it("a stop outranks can't-confirm, and a question outranks both", () => {
    expect(ss({ activity: "idle", stopped_by_you: 1, end_unconfirmed: "no_report" }).end).toBe("stopped");
    expect(ss({ activity: "clarify", stopped_by_you: 1 }).label).toBe("Asks you");
    expect(ss({ activity: "working", stopped_by_you: 1 }).label).toBe("Working");
  });

  it("plain idle is unchanged (older servers send neither field)", () => {
    const s = ss({ activity: "idle", stage: "agent" });
    expect(s.label).toBe("Idle");
    expect(s.end).toBeUndefined();
    expect(s.glyph).toBeUndefined();
  });

  it("the chip leads with the shape (grid header and rail share chipState)", () => {
    const stopped = chipState(inst({ activity: "idle", stopped_by_you: 5 }), ss({ activity: "idle", stopped_by_you: 5 }));
    expect(stopped.label.startsWith(STOPPED_GLYPH + " ")).toBe(true);
    expect(stopped.cls).toContain("chip-end-stopped");
    const unc = chipState(inst({ activity: "idle", end_unconfirmed: "no_report" }), ss({ activity: "idle", end_unconfirmed: "no_report" }));
    expect(unc.label.startsWith(CANT_CONFIRM_GLYPH + " ")).toBe(true);
    expect(unc.cls).toContain("chip-end-unconfirmed");
  });

  // The 1.0 row has no dot (SPEC §5.2): the status icon's words say which
  // end it was — never a bare "your turn" for an end nobody confirmed.
  it("the row's status words say which end it was", () => {
    const st = (o: Partial<Instance>) => rowStatus(inst(o) as Instance, ss(o));
    expect(st({ activity: "idle", stopped_by_you: 5 }).tip).toBe("Idle · stopped by you");
    expect(st({ activity: "idle", end_unconfirmed: "no_report" }).tip).toBe("Idle · can't confirm it finished");
    expect(ROW).toContain("rowStatus(inst, ss, noAgent, cardLineOf(oneList, title))");
  });
});

describe("unconfirmed sends", () => {
  it("says who sent it, that it can't be seen, and that it won't be resent", () => {
    const line = unconfirmedLine({ via: "queue", text: "run the tests" });
    expect(line).toContain("Sent by the queue");
    expect(line).toContain("couldn't see it arrive");
    expect(line).toContain("run the tests");
    expect(line).toContain("won't be resent");
    expect(unconfirmedLine({ via: "you", text: "x".repeat(80) })).toContain("…");
  });

  it("the queue tab shows it with one action, and both send paths toast it", () => {
    // Only a send no person can answer here (no queue item, nothing kept):
    // the rest have Send again / It arrived (never-lose-a-sentence).
    expect(QUEUE).toContain("{plainUnconfirmed(state) ? (");
    expect(QUEUE).toContain("CHECK_SESSION_LABEL");
    expect(QUEUE.match(/toastUnconfirmed\(title\)/g)?.length).toBe(2);
  });
});

describe("a sentence that may not have reached the agent (never-lose-a-sentence)", () => {
  it("a queue change anywhere refetches the rows, so the row's line goes with the answer", () => {
    expect(QUERIES).toContain('"session.paused", "session.resumed", "session.queue_changed"])\n    ev.subscribe(name, refreshInstancesSoon);');
  });

  const acts = [
    { op: "again" as const, label: "Send again" },
    { op: "arrived" as const, label: "It arrived" },
  ];
  const unsure = { item_id: "q7", text: "run the tests", chars: 13, why: "sending", via: "queue", at: 1, words: "MindFlock stopped while it was typing this message.", actions: acts };
  const kept = { id: "k1", text: "split the export", chars: 16, why: "not_queued", via: "you", at: 2, words: "Your message didn't reach the agent, and nothing was typed.", actions: [acts[0], { op: "arrived" as const, label: "Leave it" }] };

  it("the queue's held item first, then each kept sentence, with the server's words and answers", () => {
    const lines = unsureLines({ unsure, kept: [kept] });
    expect(lines.map((l) => l.ref)).toEqual([{ item_id: "q7" }, { kept_id: "k1" }]);
    expect(lines[0].words).toBe(unsure.words);
    expect(lines[1].actions.map((a) => a.label)).toEqual(["Send again", "Leave it"]);
    expect(unsureLines(null)).toEqual([]);
  });

  it("the old banner only for an unconfirmed send with no queue item and nothing kept", () => {
    const unc = { outcome: "unconfirmed" as const, via: "message", at: 1, text: "hi" };
    expect(plainUnconfirmed({ unconfirmed: unc })).toBe(unc);
    expect(plainUnconfirmed({ unconfirmed: { ...unc, item_id: "q7" }, unsure })).toBeNull();
    expect(plainUnconfirmed({ unconfirmed: unc, kept: [kept] })).toBeNull();
  });

  it("the queue tab answers each with its own buttons, and takes the queue state back", () => {
    expect(QUEUE).toContain("{unsureLines(state).map((u) => (");
    expect(QUEUE).toContain("onClick={() => answer(u, a.op)}");
    expect(QUEUE).toContain("await answerUnsure(title, u, op)");
  });

  it("a send that did not go but was kept says so, on the desk and on the phone", () => {
    const keptErr = new ApiError(409, "the queue is full", { error: "the queue is full", kept: true });
    expect(keptOnError(keptErr)).toBe(true);
    expect(keptOnError(new ApiError(409, "no", { error: "no" }))).toBe(false);
    expect(sendFailedLine(keptErr)).toBe("Send failed: the queue is full. " + KEPT_LINE);
    expect(KEPT_LINE).toBe("Kept on the session: Send again from Needs you");
    expect(QUEUE).toContain("toast(sendFailedLine(err));");
    expect(SEND_PROMPT).toContain('(keptOnError(err) ? ". " + KEPT_LINE : "")');
    expect(MOBILE).toContain('var KEPT_LINE = "Kept on the session: Send again from Needs you";');
    expect(MOBILE.match(/keptTail\((?:x\.)?j\)/g)?.length).toBeGreaterThanOrEqual(4);
  });

  it("the row says the first one in the server's words and opens Needs you", () => {
    const st = (o: Partial<Instance>) => rowStatus(inst(o) as Instance, ss(o));
    const r = st({ activity: "idle", queue: { pending: 1, enabled: true, loop: false, wait_for_limit: false, limited_until: 0, unsure } as Instance["queue"] });
    expect(r.line).toBe(unsure.words);
    expect(r.needsYou).toBe(true);
    const k = st({ activity: "idle", queue: { pending: 0, enabled: true, loop: false, wait_for_limit: false, limited_until: 0, kept: [kept] } as Instance["queue"] });
    expect(k.line).toBe(kept.words);
    expect(st({ activity: "idle" }).line).toBe("");
  });
});

describe("presence report (phone push stays quiet while you look)", () => {
  const base = {
    client: "c1",
    desktop: true,
    hidden: false,
    hasFocus: true,
    session: "s1",
    lastInputMs: 1_000,
    nowMs: 31_000,
  };

  it("reports kind, visibility, focus, session and idle seconds", () => {
    expect(presenceReport(base)).toEqual({
      client: "c1",
      kind: "desktop",
      visible: true,
      focused: true,
      session: "s1",
      idle_s: 30,
    });
    expect(presenceReport({ ...base, desktop: false, hidden: true, session: null }).kind).toBe("browser");
    expect(presenceReport({ ...base, hidden: true }).visible).toBe(false);
  });

  it("re-sends on a change of focus, visibility or session, not idle time", () => {
    const a = presenceReport(base);
    expect(presenceChanged(null, a)).toBe(true);
    expect(presenceChanged(a, presenceReport({ ...base, nowMs: 90_000 }))).toBe(false);
    expect(presenceChanged(a, presenceReport({ ...base, hasFocus: false }))).toBe(true);
    expect(presenceChanged(a, presenceReport({ ...base, session: "s2" }))).toBe(true);
  });

  it("beats well inside the server's 45 s freshness", () => {
    expect(PRESENCE_EVERY_MS).toBeLessThan(45_000 / 2 + 1);
  });

  it("is installed app-wide and the switches are on the Notifications screen", () => {
    expect(TOASTS).toContain("unsubs.push(installPresenceReporter());");
    expect(NOTIF).toContain("/api/notify/policies/");
    // In What sends one's More options, marked as the phone's.
    expect(NOTIF).toMatch(/more=\{\{[\s\S]*policies\.map\(\(p\) => \(\s*<PolicyRow key=\{p\.id\} policy=\{p\} \/>/);
    expect(NOTIF).toContain('<Row id={rowId} label={policy.label} help={policy.description} chips={["Phone"]}>');
  });
});
