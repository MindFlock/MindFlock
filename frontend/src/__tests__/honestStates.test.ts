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
import { unconfirmedLine } from "../lib/sendOutcome";
import { PRESENCE_EVERY_MS, presenceChanged, presenceReport } from "../lib/lookingPresence";
import ROW from "../components/sidebar/SidebarRow.tsx?raw";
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
    expect(QUEUE).toContain("state.unconfirmed ?");
    expect(QUEUE).toContain("CHECK_SESSION_LABEL");
    expect(QUEUE.match(/toastUnconfirmed\(title\)/g)?.length).toBe(2);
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
