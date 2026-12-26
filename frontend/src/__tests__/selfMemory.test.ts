/** MindFlock's own memory (backend core/self_watch) in the web UI: the Mem
 * popover's "MindFlock itself" rows (lib/selfMemory) and the needs-you row
 * it raises (outbox `helper_memory`: the bell's buttons and the Decisions
 * card's Approve / Reject). */
import { describe, expect, it } from "vitest";
import { allowanceMb, selfNotes, selfRows, selfTotalLine, type SelfMemory } from "../lib/selfMemory";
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

  it("is mounted in the popover for this machine only, and in This computer's Details fold", () => {
    expect(SRC["components/usage/OverallMemory.tsx"]).toContain("{!where && <SelfMemorySection open />}");
    expect(SRC["components/usage/OverallMemory.tsx"]).toMatch(/export function MemoryDetails\(\)[\s\S]*<SelfMemorySection open \/>/);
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

describe("what a helper holds, and the answers to one that settles high", () => {
  it("shows what it holds (swap included), not its RSS alone", () => {
    const rows = selfRows({
      components: [
        { id: "shared:aws", kind: "shared", label: "Shared server aws", mb: 1630, rss_mb: 130, swap_mb: 1500, budget_mb: 1024, state: "over", why: "holding 1.6 GB, over its 1.0 GB budget" },
        { id: "bridge", kind: "bridge", label: "Shared-server bridge", mb: 40, rss_mb: 30, swap_mb: 10, budget_mb: 256, state: "ok" },
      ],
    });
    expect(rows[0].value).toBe("1.6 GB");
    expect(rows[1].sub).toBe("budget 256 MB · 10 MB in swap");
  });

  it("offers Allow it, Keep restarting it, Change the allowance", () => {
    const settled: OutboxWaiting = {
      ...ASK,
      reason: "Shared server aws settles at about 1.3 GB, above its 1.0 GB allowance, so MindFlock stopped restarting it by itself",
      actions: ["allow_helper", "keep_helper", "budget_helper"],
      helper: { ...ASK.helper!, settled_mb: 1300, allow_mb: 1664, cause: false },
    };
    const acts = waitingActions(settled, { row: false, run: false, task: false });
    expect(acts.map((a) => [a.key, a.label, a.primary])).toEqual([
      ["allow_helper", "Allow it", true],
      ["keep_helper", "Keep restarting it", false],
      ["budget_helper", "Change the allowance", false],
    ]);
    expect(acts[0].title).toBe("Let it hold up to 1.6 GB; MindFlock stops asking");
    const card = decisionCards({ instances: [], waiting: [settled], flights: [], testPlans: [] } as never).find((c) =>
      c.key.startsWith("wait:helper::shared:aws@"),
    )!;
    expect(card.approve.op).toEqual({ op: "wait", key: "allow_helper" });
    expect(card.reject.op).toEqual({ op: "wait", key: "keep_helper" });
  });

  it("takes an allowance the server takes, nothing else", () => {
    expect(allowanceMb("2048")).toBe(2048);
    expect(allowanceMb("10")).toBeNull();
    expect(allowanceMb("lots")).toBeNull();
    expect(allowanceMb("")).toBeNull();
  });

  it("Change the allowance is an inline field, never a prompt", () => {
    const all = SRC["components/outbox/WaitingRow.tsx"];
    const src = all.slice(all.indexOf("function HelperRow("), all.indexOf("function BudgetRow("));
    expect(src).toContain('aria-label={"How much " + h.label + " may hold, in MB"}');
    expect(src).not.toMatch(/prompt\(|confirm\(/);
  });
});

describe("why the watch isn't acting, said under the rows", () => {
  it("says it stopped, then each restart that keeps failing; nothing when all is well", () => {
    expect(selfNotes(null)).toEqual([]);
    expect(selfNotes({ stopped: "", notes: [] })).toEqual([]);
    expect(
      selfNotes({
        stopped: "The memory watch stopped: RuntimeError: the scan broke",
        notes: ["Couldn't restart aws: the bridge did not answer"],
      }),
    ).toEqual(["The memory watch stopped: RuntimeError: the scan broke", "Couldn't restart aws: the bridge did not answer"]);
  });

  it("the popover shows them", () => {
    const src = SRC["components/usage/SelfMemory.tsx"];
    expect(src).toContain("selfNotes(q.data)");
    expect(src).toContain('className="mem-self-note"');
  });
});
