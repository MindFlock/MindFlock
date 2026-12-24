// The ⋯ menu's head: labelled rows, not "Claude · ~$0 · 0/200k +4 −0 · 2
// files" (workspace sweep, pass 2). Each row keeps its long form as a tooltip.
import { describe, expect, it } from "vitest";
import { paneMenuReadout } from "../lib/paneMenuReadout";
import PANE from "../components/grid/Pane.tsx?raw";
import HEADER from "../lib/paneHeader.ts?raw";

const inst = {
  provider: "claude",
  tokens_cost: 0.62,
  tokens_ctx: 50_000,
  tokens_ctx_window: 200_000,
  diff_stat: { additions: 4, deletions: 0, files: 2 },
} as never;
const mem = { mb: 700, peak_mb: 900, agent_mb: 500, mcp_mb: 100, other_mb: 100, procs: 4 } as never;

describe("the ⋯ menu's read-outs", () => {
  it("label each number in words", () => {
    const rows = paneMenuReadout(inst, { cost: true, diff: true, mem });
    expect(rows.map((r) => [r.label, r.value])).toEqual([
      ["Cost", "~$0.62 · Claude"],
      ["Context", "50k of 200k (25%)"],
      ["Changes", "+4 −0 in 2 files"],
      ["Memory", "700 MB (peak 900 MB)"],
    ]);
    for (const r of rows) expect(r.tip.length).toBeGreaterThan(20);
  });
  it("show only what the header leaves out", () => {
    expect(paneMenuReadout(inst, { cost: false, diff: true, mem: null }).map((r) => r.label)).toEqual(["Changes"]);
    expect(paneMenuReadout(inst, { cost: false, diff: false, mem: null })).toEqual([]);
  });
  it("are ⋯'s Cost and Memory rows, the number as the row's detail (SPEC §5.4)", () => {
    expect(PANE).toContain('const readouts = paneMenuReadout(inst, { cost: !shows("cost"), diff: false, mem: !shows("memory") ? mem : null });');
    expect(PANE).toContain('cost: readout("Cost") ? { detail: readout("Cost")! } : null,');
    expect(PANE).toContain('memory: readout("Memory") ?? null,');
    expect(HEADER).toContain('if (x.cost) push({ id: "cost", label: "Cost", detail: x.cost.detail, onSelect: x.cost.run });');
    expect(HEADER).toContain('if (x.memory) push({ id: "memory", label: "Memory", icon: "memory", detail: x.memory });');
  });
});
