/** The gauge's CPU line (components/usage/cpuModel) and the long-command
 * words (lib/longCommandWords). The incident numbers (2026-12-14): 8 cores,
 * load average 34, processes waiting for a CPU 79% of the last minute — while
 * the Memory row read a calm "8.1 / 25.4 GB". */

import { describe, expect, it } from "vitest";
import { cpuLine, fmtJobs } from "../components/usage/cpuModel";
import { chipSpan, longChip, longCommandNote, longLine, longSpan, longUse } from "../lib/longCommandWords";
import { longHead } from "../components/LongCommandNotice";
import type { CpuReading, LongCommand } from "../api/types";

const incident: CpuReading = {
  level: "overloaded",
  source: "psi",
  psi: { some_avg10: 81.2, some_avg60: 79.04 },
  load: [34.21, 30.02, 22.8],
  cores: 8,
};

describe("cpuLine", () => {
  it("says the incident in plain words, red", () => {
    const l = cpuLine(incident)!;
    expect(l.text).toBe("CPU overloaded: 34 jobs on 8 cores");
    expect(l.tone).toBe("crit");
    expect(l.title).toContain("processes waited for a CPU 79% of the last minute");
    expect(l.title).toContain("load 34.2 / 30.0 / 22.8");
  });

  it("is amber when busy", () => {
    const l = cpuLine({ ...incident, level: "busy", load: [12.4, 10, 9] })!;
    expect(l.text).toBe("CPU busy: 12 jobs on 8 cores");
    expect(l.tone).toBe("warn");
  });

  it("is quiet when normal", () => {
    const l = cpuLine({ level: "ok", load: [2.1, 2, 1.9], cores: 8, psi: { some_avg60: 8.6 } })!;
    expect(l.text).toBe("CPU 2.1 jobs on 8 cores");
    expect(l.tone).toBe("");
  });

  it("shows nothing where nothing is measured", () => {
    expect(cpuLine({ level: "unknown" })).toBeNull();
    expect(cpuLine(undefined)).toBeNull();
    expect(cpuLine(null)).toBeNull();
  });

  it("works from the load alone (macOS: no PSI) and names another device", () => {
    const l = cpuLine({ level: "busy", source: "load", load: [17, 15, 10], cores: 8 }, "Mac mini")!;
    expect(l.text).toBe("Mac mini · CPU busy: 17 jobs on 8 cores");
    expect(l.title.startsWith("Mac mini's CPU")).toBe(true);
  });

  it("formats the load as a count", () => {
    expect(fmtJobs(34.21)).toBe("34");
    expect(fmtJobs(9.4)).toBe("9.4");
    expect(fmtJobs(2.0)).toBe("2");
    expect(fmtJobs(0.04)).toBe("0.0");
    expect(cpuLine({ level: "ok", load: [1, 1, 1], cores: 1 })!.text).toBe("CPU 1 job on 1 core");
  });
});

const grep: LongCommand = {
  key: "200:4625496",
  pid: 200,
  title: "fix-auth",
  command: "grep -rIoh foo /home/u",
  elapsed_s: 1260,
  cpu_pct: 98,
  io_mb_s: 40,
  blocked: false,
};

describe("long-command words", () => {
  it("spans", () => {
    expect(longSpan(45)).toBe("45s");
    expect(longSpan(1260)).toBe("21 min");
    expect(longSpan(3900 + 1800)).toBe("1h 35m");
  });

  it("says what it uses", () => {
    expect(longUse(grep)).toBe("98% CPU");
    expect(longUse({ cpu_pct: 12, io_mb_s: 40.4, blocked: false })).toBe("12% CPU, reading 40 MB/s");
    expect(longUse({ cpu_pct: 2, io_mb_s: null, blocked: true })).toBe("waiting on disk");
  });

  it("lines, toasts and the row chip", () => {
    expect(longLine(grep)).toBe("grep -rIoh foo /home/u — 21 min, 98% CPU");
    expect(longCommandNote("fix-auth", grep)).toBe("fix-auth: grep -rIoh foo /home/u has run 21 min at 98% CPU");
    expect(longChip({ long_commands: [] })).toBeNull();
    expect(longChip({})).toBeNull();
    const chip = longChip({ long_commands: [grep] })!;
    expect(chip.label).toBe("21m");
    expect(chip.title).toContain("has run 21 min and still uses 98% CPU");
    expect(longChip({ long_commands: [grep, { ...grep, key: "x", pid: 201 }] })!.label).toBe("2");
    expect(chipSpan(30)).toBe("1m");
    expect(chipSpan(5400)).toBe("1h");
    expect(longHead(1)).toBe("A command has run long");
    expect(longHead(3)).toBe("3 commands have run long");
  });
});

describe("CPU use beside Memory (owner, 2026-12-14: 'I want to see cpu utilization next to memory')", () => {
  it("reads like the Memory row: a percent, the level only when not ok, and a meter share", async () => {
    const { cpuLine } = await import("../components/usage/cpuModel");
    const ok = cpuLine({ level: "ok", load: [1.2, 1, 1], cores: 8, util: 12.4 });
    expect(ok?.text).toBe("CPU 12%");
    expect(ok?.share).toBeCloseTo(0.12);
    const hot = cpuLine({ level: "overloaded", load: [34, 30, 25], cores: 8, util: 99 });
    expect(hot?.text).toBe("CPU 99% · overloaded");
    expect(hot?.title).toContain("34 jobs on 8 cores");
    expect(hot?.tone).toBe("crit");
  });
  it("without a percentage (macOS) keeps the load sentence and no meter", async () => {
    const { cpuLine } = await import("../components/usage/cpuModel");
    const mac = cpuLine({ level: "busy", load: [12, 10, 8], cores: 8 });
    expect(mac?.text).toBe("CPU busy: 12 jobs on 8 cores");
    expect(mac?.share).toBeNull();
  });
});

describe("the long-command card speaks only under strain (owner, 2026-12-14)", () => {
  it("shows while busy or overloaded, never on a calm machine", async () => {
    const { cardShows } = await import("../components/LongCommandNotice");
    expect(cardShows("busy")).toBe(true);
    expect(cardShows("overloaded")).toBe(true);
    expect(cardShows("ok")).toBe(false);
    expect(cardShows("unknown")).toBe(false);
    expect(cardShows(undefined)).toBe(false);
  });
});

describe("the long-command card names only commands worth stopping (owner, 2026-12-15)", () => {
  it("drops a command the server says is not worth a card; an older server's rows all count", async () => {
    const { cardCommands } = await import("../components/LongCommandNotice");
    const row = (key: string, card?: boolean) => ({ key, pid: 1, title: "s", command: "find", elapsed_s: 960, cpu_pct: 12, card });
    expect(cardCommands([row("a", false), row("b", true), row("c")]).map((c) => c.key)).toEqual(["b", "c"]);
    expect(cardCommands([row("a", false)])).toEqual([]);
    expect(cardCommands(null)).toEqual([]);
  });
});
