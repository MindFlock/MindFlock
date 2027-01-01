/** Each agent says which 1.0 features it lacks (docs/qa/all-agents-words.md,
 * GET /api/providers `capabilities`), and the UI shows that sentence instead
 * of a control that does nothing or a state it can't know. */
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { hasFeature, lacks, lacksWords } = await import("../lib/capabilities");
const { queryClient } = await import("../state/queries");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { deriveSessionState } = await import("../lib/sessionState");
const { paneMenuReadout } = await import("../lib/paneMenuReadout");
const { SESSION_ACTIONS } = await import("../lib/sessionActionTable");
import PROMPT_FOLD from "../components/dialogs/newSession/PromptFold.tsx?raw";
import DIALOG from "../components/dialogs/NewSessionDialog.tsx?raw";
import MENU from "../lib/sessionMenu.ts?raw";
import PANE from "../components/grid/Pane.tsx?raw";

const row = (feature: string, words: string | null) => ({ feature, title: feature, has: words === null, words });
const PROVIDERS = [
  { name: "claude", label: "Claude Code", capabilities: [row("activity", null), row("wake", null), row("mcp", null), row("usage", null), row("plan", null), row("resume", null)] },
  {
    name: "cline",
    label: "Cline",
    capabilities: [
      row("activity", null),
      row("wake", "Cline doesn't sleep: it can't resume its conversation, so it stays running."),
      row("resume", "Restarts Cline fresh: it can't pick up its last conversation."),
      row("usage", "MindFlock can't read Cline's token use: its cost is unknown, not $0."),
      row("mcp", null),
      row("plan", "Plan first isn't available for Cline: it starts working right away."),
    ],
  },
  {
    name: "amp",
    label: "Amp",
    capabilities: [
      row("activity", "MindFlock can't see when Amp is waiting for you: open it to check."),
      row("mcp", "Amp doesn't get MindFlock's tools: it can't see or message other sessions."),
    ],
  },
];

describe("the words for what an agent lacks", () => {
  it("are the server's sentence where has is false, and nothing where it has it or nothing is known", () => {
    expect(lacksWords(PROVIDERS, "cline", "wake")).toMatch(/^Cline doesn't sleep/);
    expect(lacksWords(PROVIDERS, "claude", "wake")).toBe("");
    expect(lacksWords(PROVIDERS, "nobody", "wake")).toBe("");
    expect(lacksWords(null, "cline", "wake")).toBe("");
    expect(hasFeature(PROVIDERS, "amp", "mcp")).toBe(false);
    expect(hasFeature([], "amp", "mcp")).toBe(true);
  });

  it("are read from the providers cache outside React", () => {
    queryClient.setQueryData(["providers"], { providers: PROVIDERS });
    expect(lacks("amp", "activity")).toMatch(/can't see when Amp is waiting/);
    queryClient.removeQueries({ queryKey: ["providers"] });
    expect(lacks("amp", "activity")).toBe("");
  });
});

describe("where the UI shows them", () => {
  const inst = (o: Partial<Instance>) => ({ title: "t", status: "running", activity: "idle", ...o }) as Instance;
  const st = (o: Partial<Instance>) => {
    const i = inst(o);
    return rowStatus(i, deriveSessionState(i, { now: 1_800_000_000_000, activity: "idle" }), null, null, PROVIDERS);
  };

  it("an idle row of an agent whose screen isn't read says so, never 'ready for your next message'", () => {
    const r = st({ provider: "amp" });
    expect(r.line).toBe("MindFlock can't see when Amp is waiting for you: open it to check.");
    expect(r.detail).not.toBe("ready for your next message");
    expect(st({ provider: "claude" }).detail).toBe("ready for your next message");
  });

  it("the cost readout is unknown, not ~$0, when tokens can't be read", () => {
    const i = inst({ provider: "cline", tokens_cost: 0 });
    const [cost] = paneMenuReadout(i, { cost: true, diff: false, mem: null }, lacksWords(PROVIDERS, "cline", "usage"));
    expect(cost.value.startsWith("Unknown")).toBe(true);
    expect(cost.tip).toMatch(/unknown, not \$0/);
    const [known] = paneMenuReadout(inst({ provider: "claude", tokens_cost: 0 }), { cost: true, diff: false, mem: null }, "");
    expect(known.value.startsWith("~")).toBe(true);
  });

  it("Sleep is greyed with the agent's words, Wake says it restarts fresh, the Workers entries say why", () => {
    queryClient.setQueryData(["providers"], { providers: PROVIDERS });
    const ctx = (provider: string) =>
      ({ title: "t", inst: inst({ provider }), caps: { git: true, tailscale: true, ticketing: true, github: true }, shared: false, prSupport: true, ideName: "VS Code", herdr: false, hidden: false, popped: false }) as Parameters<typeof SESSION_ACTIONS.sleep.enabled>[0];
    expect(SESSION_ACTIONS.sleep.enabled(ctx("cline"))).toBe(false);
    expect(SESSION_ACTIONS.sleep.why!(ctx("cline"))).toMatch(/^Cline doesn't sleep/);
    const note = SESSION_ACTIONS.wake.note as (c: ReturnType<typeof ctx>) => string;
    expect(note(ctx("cline"))).toMatch(/^Restarts Cline fresh/);
    expect(note(ctx("claude"))).toBe("starts the agent again, with its conversation");
    expect(SESSION_ACTIONS.askWorkers.enabled(ctx("amp"))).toBe(false);
    queryClient.removeQueries({ queryKey: ["providers"] });
    expect(MENU).toContain('const noTools = lacks(inst.provider, "mcp");');
    expect(MENU).toContain("why: noTools || splitWhy,");
  });

  it("Plan first names the agent's own reason, never 'pick Claude'", () => {
    expect(PROMPT_FOLD).not.toMatch(/pick Claude|— Claude\)/);
    expect(PROMPT_FOLD).toContain('"(" + (planWhy || "needs an agent with plan support") + ")"');
    expect(DIALOG).toContain('lacksWords(caps, canonAgent(program), "plan")');
  });

  it("waking an agent that can't resume says it restarts fresh", () => {
    expect(PANE).toContain('{lacks(inst.provider, "resume") || "It carries on with the same conversation."}');
  });
});
