/** Word d (leftovers-simple's disk walk): a session found down when MindFlock
 * started freed no memory, so it says "Stopped when MindFlock restarted ·
 * wakes on your next message" on the web and the phone; "Asleep" stays for a
 * session put to sleep for room. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { railClassOf } from "../lib/railSort";
import { deriveSessionState, isSleepLabel, RESTART_STOPPED_LABEL, RESTART_STOPPED_LINE } from "../lib/sessionState";
import { tileStatus } from "../lib/tileState";
import MOBILE from "../../../backend/web/static/mobile.js?raw";

const row = (sleeping: unknown): Instance =>
  ({ title: "api-docs", status: "running", activity: "offline", sleeping }) as unknown as Instance;
const NOW = Date.parse("2027-01-02T06:00:00Z");
const restart = { since: NOW / 1000 - 600, reason: "shutdown", freed_mb: 0 };
const room = { since: NOW / 1000 - 600, reason: "memory", freed_mb: 900 };

describe("web", () => {
  it("the rail says Stopped at restart, and still rests with the sleepers", () => {
    const ss = deriveSessionState(row(restart), { now: NOW });
    expect(ss.label).toBe(RESTART_STOPPED_LABEL);
    expect(isSleepLabel(ss.label)).toBe(true);
    expect(railClassOf(row(restart))).toBe(railClassOf(row(room)));
  });

  it("the tile says the restart line; a session put to sleep for room still says Asleep", () => {
    const st = tileStatus(row(restart), deriveSessionState(row(restart), { now: NOW }), { now: NOW });
    expect(st.sentence).toBe(RESTART_STOPPED_LINE);
    expect(st.word).toBe(RESTART_STOPPED_LABEL);
    expect(st.body).toBe("asleep");
    const sl = tileStatus(row(room), deriveSessionState(row(room), { now: NOW }), { now: NOW });
    expect(sl.sentence).toBe("Asleep. Wakes on your next message");
    expect(deriveSessionState(row(room), { now: NOW }).hint).toContain("freed ~900 MB");
  });
});

describe("phone", () => {
  it("says the same line wherever it says the asleep line, and on the row and Shell", () => {
    expect(MOBILE).toContain('var RESTART_LINE = "' + RESTART_STOPPED_LINE + '";');
    expect(MOBILE).toContain("if (msg === ASLEEP_LINE && stoppedAtRestart(current)) msg = RESTART_LINE;");
    // Swapped before anything shows it: the v1 page's toast (Terminal,
    // Reader, Diff) said "Asleep" while Shell and the web were right.
    const set = MOBILE.slice(MOBILE.indexOf("  function setStatus(msg) {"));
    const body = set.slice(0, set.indexOf("\n  }\n"));
    expect(body.indexOf("msg = RESTART_LINE;")).toBeGreaterThan(0);
    expect(body.indexOf("msg = RESTART_LINE;")).toBeLessThan(body.indexOf("flockToast(msg)"));
    // Woken on a tab with no terminal: the restart wording goes as "Asleep" does.
    expect(MOBILE).toContain("(statusEl.textContent === ASLEEP_LINE || statusEl.textContent === RESTART_LINE)) setStatus(\"\");");
    expect(MOBILE).toContain('label: "Stopped at restart", tone: "muted", hint: RESTART_LINE');
    expect(MOBILE).toContain('"Stopped when MindFlock restarted" : ""');
    expect(MOBILE).toContain("stoppedAtRestart(title) ? RESTART_SHELL_LINE : ASLEEP_SHELL_LINE");
  });
});
