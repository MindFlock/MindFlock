/** MindFlock's own memory (backend core/self_watch) in the web UI: the Mem
 * popover's "MindFlock itself" rows (lib/selfMemory) and the needs-you row
 * it raises (outbox `helper_memory`: the bell's buttons and the Decisions
 * card's Approve / Reject). */
import { describe, expect, it } from "vitest";
import { selfRows, selfTotalLine, type SelfMemory } from "../lib/selfMemory";
import { waitingActions, waitingChip } from "../components/outbox/outbox";
import { decisionCards } from "../lib/decisions";
import type { OutboxWaiting } from "../api/types";
import { SRC } from "./sourceText";

const DATA: SelfMemory = {
  on: true,
  own_mb: 17400,
  agents_mb: 5200,
  components: [
    { id: "shared:aws", kind: "shared", name: "aws", label: "Shared server aws", rss_mb: 16600, budget_mb: 1024, state: "over", why: "holding 16.2 GB, over its 1.0 GB budget", restartable: true, busy: true },
    { id: "server", kind: "server", label: "MindFlock server", rss_mb: 490, budget_mb: 1536, state: "ok", restartable: true, cpu_pct: 3.4 },
    { id: "pipeline", kind: "pipeline", label: "Ticket pipeline", rss_mb: 25, budget_mb: 512, state: "ok", restartable: false },
  ],
};

describe("the Mem popover's MindFlock itself rows", () => {
  it("biggest first, flagged ones say why, a bar relative to the biggest", () => {
    const rows = selfRows(DATA);
    expect(rows.map((r) => r.id)).toEqual(["shared:aws", "server", "pipeline"]);
    expect(rows[0]).toMatchObject({ value: "16 GB", tone: "crit", sub: "holding 16.2 GB, over its 1.0 GB budget", frac: 1 });
    expect(rows[1].sub).toBe("budget 1.5 GB · CPU 3%");
  });

  it("offers Restart on a shared server, and on MindFlock only when it is flagged", () => {
    const rows = selfRows(DATA);
    expect(rows[0].restart).toMatchObject({ label: "Restart", server: false });
    expect(rows[0].restart!.tip).toMatch(/A call is running on it/);
    expect(rows[1].restart).toBeNull();
    expect(rows[2].restart).toBeNull();
    const leaking = selfRows({ components: [{ ...DATA.components![1], state: "over", why: "holding 4 GB" }] });
    expect(leaking[0].restart).toMatchObject({ label: "Restart MindFlock", server: true });
  });

  it("a total against the agents, and says when restarting by itself is off", () => {
    expect(selfTotalLine(DATA)).toBe("MindFlock's own helpers hold 17 GB; agents and their jobs hold 5.1 GB.");
    expect(selfTotalLine({ ...DATA, on: false })).toMatch(/Restarting by itself is off/);
    expect(selfRows(null)).toEqual([]);
    expect(selfTotalLine({})).toBe("");
  });

  it("is mounted in the popover for this machine only", () => {
    expect(SRC["components/usage/OverallMemory.tsx"]).toContain("{!where && <SelfMemorySection open />}");
  });
});

const ASK: OutboxWaiting = {
  key: "helper::shared:aws",
  title: "",
  kind: "helper_memory",
  reason: "Shared server aws is holding 16.2 GB, over its 1.0 GB budget, and a call is still running, so MindFlock left it alone",
  since: 100,
  actions: ["restart_helper", "leave_helper"],
  helper: { id: "shared:aws", kind: "shared", label: "Shared server aws", mb: 16600, budget_mb: 1024, cause: true },
};

describe("the needs-you row it raises", () => {
  it("Restart it first, Leave it alone second, with no session or run needed", () => {
    const acts = waitingActions(ASK, { row: false, run: false, task: false });
    expect(acts.map((a) => [a.key, a.label, a.primary])).toEqual([
      ["restart_helper", "Restart it", true],
      ["leave_helper", "Leave it alone", false],
    ]);
    expect(waitingChip(ASK)).toEqual({ text: ASK.reason, cls: "bad" });
    const server = waitingActions({ ...ASK, actions: ["restart_server", "leave_helper"] }, { row: false, run: false, task: false });
    expect(server[0]).toMatchObject({ key: "restart_server", label: "Restart MindFlock", primary: true });
  });

  it("is a Decisions card whose Approve restarts and Reject leaves it", () => {
    const cards = decisionCards({ instances: [], waiting: [ASK], flights: [], testPlans: [] } as never);
    const card = cards.find((c) => c.key.startsWith("wait:helper::shared:aws@"));
    expect(card).toBeTruthy();
    expect(card!.chip.label).toBe("Memory");
    expect(card!.want).toBe("Shared server aws holds too much memory");
    expect(card!.reason).toBe(ASK.reason);
    expect(card!.approve.op).toEqual({ op: "wait", key: "restart_helper" });
    expect(card!.reject.op).toEqual({ op: "wait", key: "leave_helper" });
  });
});
