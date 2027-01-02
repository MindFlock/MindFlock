/** What the owner saw on the laptop (L2–L4): one number for one thing in
 * Recently closed, its Last used order matching the time each row shows, and
 * nothing cut off in the phone's Needs you. */

import { describe, expect, it } from "vitest";
import { listCountText, notListedText } from "../components/dialogs/RecentDialog";
import { rowSortValue, whenText, type RecentRow } from "../components/dialogs/recentRows";
import THREAD from "../../../backend/web/static/mobile-thread.js?raw";
import MCSS from "../../../backend/web/static/mobile.css?raw";

const closed = (id: string, closedAt: string, lastUsed: number): RecentRow =>
  ({ id, source: "closed", title: id, closed_at: closedAt, last_used: lastUsed }) as RecentRow;
const folder = (id: string, lastUsed: number): RecentRow =>
  ({ id, source: "disk", name: id, last_used: lastUsed }) as RecentRow;

describe("L2: the list's count agrees with the foot's Closed N", () => {
  it("counts closed sessions as the foot does and folders apart", () => {
    const rows = [closed("a", "2027-01-01T10:00:00Z", 1), closed("b", "2027-01-01T11:00:00Z", 1), folder("f", 1)];
    expect(listCountText(rows, 3, false)).toBe("2 closed · 1 folder");
    expect(listCountText(rows.slice(0, 2), 2, false)).toBe("2 closed");
    expect(listCountText([folder("f", 1), folder("g", 1)], 2, false)).toBe("2 folders");
    expect(listCountText(rows, 1, true)).toBe("1 of 3");
  });

  it("says the left-out ones are folders, so nothing reads as missing sessions", () => {
    expect(notListedText(2, 1)).toBe("not listed: 2 folders in use by running sessions, 1 folder the app keeps");
  });
});

describe("L3: Last used orders a closed session by the time its row shows", () => {
  it("a session closed days ago whose folder was touched tonight stays below tonight's", () => {
    const tonight = Date.parse("2027-01-02T03:00:00Z") / 1000;
    const old = closed("old", "2026-12-30T09:00:00Z", tonight + 60); // its folder was touched after
    const recent = closed("new", "2027-01-02T03:00:00Z", tonight);
    expect(whenText(old)).toMatch(/^closed /);
    expect(rowSortValue(recent, "last_used") as number).toBeGreaterThan(rowSortValue(old, "last_used") as number);
    expect(rowSortValue(old, "last_used")).toBe(Date.parse("2026-12-30T09:00:00Z") / 1000);
  });

  it("a folder no session names still sorts by when it was last touched", () => {
    expect(rowSortValue(folder("f", 123), "last_used")).toBe(123);
  });
});

describe("L4: nothing is cut off in the phone's Needs you", () => {
  it("Home's needs rows wrap the question and the name", () => {
    const rule = (cls: string) => (THREAD.match(new RegExp("\\." + cls + " \\{[^}]*\\}")) || [""])[0];
    for (const cls of ["hth-needs-what", "hth-needs-who"]) {
      expect(rule(cls)).toContain("overflow-wrap: anywhere");
      expect(rule(cls)).not.toMatch(/ellipsis|nowrap/);
    }
  });

  it("the Needs you card's session name wraps", () => {
    const rule = (MCSS.match(/html\.v1 \.v1s-who \{[^}]*\}/) || [""])[0];
    expect(rule).toContain("overflow-wrap: anywhere");
    expect(rule).not.toMatch(/ellipsis|nowrap/);
  });
});

describe("word b: a row with nothing left to reopen", () => {
  it("is known only from the server's reopenable:false (a missing field still reopens)", async () => {
    const { nothingToReopen } = await import("../components/dialogs/recentRows");
    expect(nothingToReopen({ source: "closed", reopenable: false })).toBe(true);
    expect(nothingToReopen({ source: "closed" })).toBe(false);
    expect(nothingToReopen({ source: "closed", reopenable: true })).toBe(false);
    expect(nothingToReopen({ source: "disk", reopenable: false })).toBe(false);
  });
});
