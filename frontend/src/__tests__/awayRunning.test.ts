/** While you were away's "still running" is the lower bar's "N working"
 * (judge 8 daily, finding 1; SPEC §6.4.1: still running lists the sessions
 * that are working). The judge saw "0 still running · Nothing is working
 * now" beside "2 working · 2 queued": the strip left out a session on
 * another computer and read the server's rows from another moment.
 *
 * Now the strip, the Terminals line and the bar read one session list by
 * one rule (fleetItemModel fleetBucket), the phone by the same rule
 * (mobile-flock.js bucket, required as it ships), and the server by the
 * same rule again (core/away.py fleet_bucket, tests/unit/test_away.py on
 * the same fixture). */

import { describe, expect, it, vi } from "vitest";
import FLOCK_JS from "../../../backend/web/static/mobile-flock.js?raw";
import FIXTURE from "../words/parity.fixture.json";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), apiText: vi.fn(), instApi: vi.fn() }));

import { awayCount, awayRows, parseAway, runningRowsOf } from "../components/decisions/AwayStrip";
import { fleetBucket, fleetCounts, workingRows, type FleetRow } from "../components/bars/items/fleet/fleetItemModel";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function phoneModule(src: string): any {
  const module = { exports: {} as unknown };
  new Function("module", src)(module);
  return module.exports;
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const FL: any = phoneModule(FLOCK_JS);

const ROWS = FIXTURE.sessions as unknown as FleetRow[];
const T0 = 1_800_000_000;
/** The server's numbers from a moment when nothing was working. */
const STALE_BODY = {
  away: true,
  id: String(T0),
  start: T0,
  end: T0 + 6 * 3600,
  back: true,
  finished: { count: 0, rows: [] },
  stopped: { count: 0, rows: [] },
  need: { count: 11, oldest: T0 },
  running: { count: 0, rows: [] as { session: string }[] },
};
const STALE = parseAway(STALE_BODY)!;

describe("still running and N working", () => {
  it("the same sessions give the same number in the strip, the lower bar and the phone", () => {
    const bar = fleetCounts(ROWS).working;
    const live = runningRowsOf(ROWS);
    const strip = awayCount(STALE, "running", null, live);
    const phone = FL.fleetCounts(FIXTURE.sessions).working;
    expect(bar).toBe(FIXTURE.counts.working);
    expect(strip).toBe(bar);
    expect(phone).toBe(bar);
    // The list under the number holds exactly those rows.
    expect(awayRows(STALE, "running", live).map((r) => r.session)).toEqual(workingRows(ROWS).map((r) => r.title));
  });

  it("a session on another computer and one with no route count; theirs and a start being made do not", () => {
    const names = runningRowsOf(ROWS).map((r) => r.session);
    expect(names).toContain("mac-mini::docs-search");
    expect(names).toContain("orchestrator");
    expect(names).not.toContain("theirs");
    expect(names).not.toContain("being-made");
  });

  it("the web's bucket and the phone's are one rule, row by row", () => {
    for (const r of FIXTURE.sessions) expect(FL.bucket(r)).toBe(fleetBucket(r as unknown as FleetRow));
  });

  it("the server's rows stand in only until the window has the list", () => {
    const withRows = parseAway({ ...STALE_BODY, running: { count: 1, rows: [{ session: "busy-1" }] } })!;
    expect(awayCount(withRows, "running")).toBe(1);
    expect(awayCount(withRows, "running", null, null)).toBe(1);
    expect(awayCount(withRows, "running", null, [])).toBe(0);
  });

  it("the strip, the Terminals line and the list read the live rows", () => {
    const src = code("components/decisions/AwayStrip.tsx");
    expect(src.match(/running=\{running\}/g)?.length).toBe(2);
    expect(src).toContain("awayRows(a, f, instances ? runningRowsOf(instances) : null)");
  });
});
