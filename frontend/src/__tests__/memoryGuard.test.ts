/** The memory notice's detail line and the rail's "Start all" toast
 * (components/MemoryNotice.tsx, components/sidebar/OfflineBar.tsx). */

import { describe, expect, it } from "vitest";
import { memoryDetail, memoryReason, slotsLine } from "../components/MemoryNotice";
import { sweepToast } from "../components/sidebar/OfflineBar";

const GB = 1024 ** 3;

describe("memoryDetail", () => {
  it("leaves swap out on macOS, where swap files grow to what is swapped (#560)", () => {
    expect(
      memoryDetail({
        level: "critical",
        available: 9.8 * GB,
        total: 24 * GB,
        available_pct: 41,
        swap_total: 7 * GB,
        swap_free: 1 * GB,
        kernel_pressure: 4,
        available_source: "kernel",
      })
    ).toBe("9.8 GB free of 24.0 GB (41%)");
  });

  it("names free memory, swap in use and the stall share", () => {
    expect(
      memoryDetail({
        level: "low",
        available: 2.1 * GB,
        total: 23.5 * GB,
        available_pct: 8.9,
        swap_total: 16 * GB,
        swap_free: 2 * GB,
        psi: { some_avg60: 17.4 },
      })
    ).toBe("2.1 GB free of 23.5 GB (9%) · swap 88% used · waiting for memory 17% of the last minute");
  });

  it("says the stall once: not here when the reason under it already names it", () => {
    const m = {
      level: "critical" as const,
      available: 3 * GB,
      total: 25.4 * GB,
      available_pct: 12,
      psi: { some_avg60: 24 },
      why: ["processes stalled on memory 24% of the last minute"],
    };
    const both = memoryDetail(m) + " " + memoryReason(m);
    expect(both.match(/waiting for memory 24%/g)).toHaveLength(1);
  });

  it("leaves out a quiet swap and a calm PSI", () => {
    expect(
      memoryDetail({ level: "low", available: 3 * GB, total: 24 * GB, available_pct: 12.5, swap_total: 8 * GB, swap_free: 8 * GB, psi: { some_avg60: 1 } })
    ).toBe("3.0 GB free of 24.0 GB (13%)");
  });
});

describe("slotsLine", () => {
  const job = (o: object) => ({ pid: 1, cmd: "uv run pytest", cwd: "/w/repo", since: 0, ...o });

  it("is empty when nothing holds or waits for a slot", () => {
    expect(slotsLine(undefined)).toBe("");
    expect(slotsLine({ slots: 1, source: "default", pools: [], running: 0, waiting: 0 })).toBe("");
  });

  it("names the holders by session, else folder, and counts the queue", () => {
    expect(
      slotsLine({
        slots: 1,
        source: "default",
        pools: [{ name: "heavy", holders: [job({ session: "fix-auth" })], waiters: [job({}), job({})] }],
        running: 1,
        waiting: 2,
      })
    ).toBe("Heavy jobs: fix-auth running · 2 waiting for a slot");
    expect(
      slotsLine({
        slots: 2,
        source: "setting",
        pools: [{ name: "heavy", holders: [job({ cwd: "/w/sitecheck-bot7/" }), job({ session: "b" }), job({ session: "c" })], waiters: [] }],
        running: 3,
        waiting: 0,
      })
    ).toBe("Heavy jobs: sitecheck-bot7, b +1 running");
  });
});

describe("sweepToast", () => {
  it("counts restarts and the agents told to continue", () => {
    expect(sweepToast({ revived: ["a", "b", "c"], continued: ["b"], skipped: {} }, ["a", "b", "c"])).toBe(
      "Started 3 agents — 1 told to continue where it left off"
    );
  });

  it("says when memory held the rest back", () => {
    expect(
      sweepToast({ revived: ["a"], continued: [], skipped: { b: "low memory", c: "low memory" } }, ["a", "b", "c"])
    ).toBe("Started 1 agent; 2 not started: memory is low");
  });

  it("reports only the rows the bar offered, not every session the sweep passed over", () => {
    expect(
      sweepToast(
        { revived: [], skipped: { a: "workspace missing", paused1: "paused", other: "usage limit" } },
        ["a", "b"]
      )
    ).toBe("No agents started; 1 couldn't start (workspace missing)");
  });
});
