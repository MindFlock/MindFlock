/** A session on a computer that does not answer is not shown as Working as
 * if that were known (judge 8 daily, finding 4). The server marks another
 * computer's rows `device_quiet` while that computer's last ask went
 * unanswered, with `device_heard`; the sidebar row says when it was last
 * heard from, the counts leave it out, and the phone says the same words
 * (mobile-flock.js, required as it ships). */

import { describe, expect, it } from "vitest";
import FLOCK_JS from "../../../backend/web/static/mobile-flock.js?raw";
import MOBILE_JS from "../../../backend/web/static/mobile.js?raw";
import type { Instance } from "../api/types";
import { agoWords, heardLine, quietRow } from "../lib/deviceHeard";
import { deriveSessionState } from "../lib/sessionState";
import { rowStatus } from "../components/sidebar/rowStatus";
import { fleetBucket, fleetCounts, type FleetRow } from "../components/bars/items/fleet/fleetItemModel";
import { runningRowsOf } from "../components/decisions/AwayStrip";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function phoneModule(src: string): any {
  const module = { exports: {} as unknown };
  new Function("module", src)(module);
  return module.exports;
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const FL: any = phoneModule(FLOCK_JS);

const NOW = 1_800_000_000;
const QUIET: Partial<Instance> = {
  title: "mac-mini::docs-search",
  status: "running",
  activity: "working",
  device: "mac-mini",
  device_label: "mac-mini",
  device_quiet: true,
  device_heard: NOW - 125,
};
const HEARD: Partial<Instance> = { ...QUIET, device_quiet: false };

describe("a session whose computer did not answer", () => {
  it("is quiet only on another computer, and only while its last ask missed", () => {
    expect(quietRow(QUIET)).toBe(true);
    expect(quietRow(HEARD)).toBe(false);
    expect(quietRow({ ...QUIET, device: "" })).toBe(false);
  });

  it("says when it was last heard from", () => {
    expect(heardLine(QUIET, NOW)).toBe("Last heard from mac-mini 2 min ago");
    expect(heardLine({ ...QUIET, device_heard: 0 }, NOW)).toBe("Not heard from mac-mini yet");
    expect([agoWords(40), agoWords(125), agoWords(7300), agoWords(3 * 86400)]).toEqual(["40 s", "2 min", "2 h", "3 d"]);
  });

  it("the sidebar row is not Working: its word and line 2 say when it was heard", () => {
    const ss = deriveSessionState(QUIET as Instance, { now: Date.now() / 1000, activity: "working" });
    const st = rowStatus(QUIET, ss);
    expect(st.state).not.toBe("working");
    expect(st.icon).not.toBe("st-working");
    expect(st.line).toMatch(/^Last heard from mac-mini \d+ (s|min|h|d) ago$/);
    expect(st.tip).toBe(st.line);
    // Heard from: it is Working as before.
    const ok = rowStatus(HEARD, deriveSessionState(HEARD as Instance, { now: Date.now() / 1000, activity: "working" }));
    expect(ok.state).toBe("working");
  });

  it("is in no count: not working on the bar, the strip or the phone", () => {
    const rows = [QUIET, HEARD, { title: "here", activity: "working" }] as FleetRow[];
    expect(fleetBucket(QUIET as FleetRow)).toBe("");
    expect(fleetCounts(rows).working).toBe(2);
    // Only the one heard from (the same title, answering) and this computer's.
    expect(runningRowsOf(rows).map((r) => r.session)).toEqual([HEARD.title, "here"]);
    expect(FL.bucket(QUIET)).toBe("");
    expect(FL.fleetCounts(rows).working).toBe(2);
  });

  it("the phone says the same words and draws no Working for it", () => {
    expect(FL.quietRow(QUIET)).toBe(true);
    expect(FL.heardLine(QUIET, NOW)).toBe(heardLine(QUIET, NOW));
    expect(FL.heardLine({ ...QUIET, device_heard: 0 }, NOW)).toBe(heardLine({ ...QUIET, device_heard: 0 }, NOW));
    expect(MOBILE_JS).toContain("var quiet = FL.quietRow(inst) && !r.needs;");
    expect(MOBILE_JS).toContain('if (quiet) state = "idle";');
    expect(MOBILE_JS).toContain("line: quiet ? FL.heardLine(inst) :");
  });
});
