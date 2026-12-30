/** T-082, now the agent pieces the first start shares (components/firstrun/
 * StepAgent): the agent tiles and their state words (Settings › Coding CLI
 * and Join your flock draw them), the install MindFlock runs (started only by
 * a click, on Home's start line or in Join your flock), what one look at a
 * running install says, and the agent's own sign-in in a terminal. The
 * first-run card's agent step is gone. Pure, plus the source. */

import { describe, expect, it, vi } from "vitest";
import STEP_SRC from "../components/firstrun/StepAgent.tsx?raw";
import STEP_CSS from "../components/firstrun/stepAgent.css?raw";
import JOIN_SRC from "../components/firstrun/JoinFlock.tsx?raw";
import LINE_SRC from "../components/firstrun/StartLine.tsx?raw";
import type { SetupStatus } from "../api/types";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { agentTiles, stateWords, runVerdict, START_WAIT_MS } = await import("../components/firstrun/StepAgent");

type Agent = { name: string; label: string; installed: boolean; logged_in?: boolean | null };
function setup(agents: Agent[], extra: Partial<SetupStatus> = {}): SetupStatus {
  return {
    steps: [],
    summary: { done: 0, total: 0, required_done: false, complete: false, next: "" },
    doctor: null,
    tailscale: null,
    logins: agents.map((a) => ({
      name: a.name,
      installed: a.installed,
      logged_in: a.installed ? (a.logged_in ?? null) : null,
      login_cmd: "",
      default: a.name === "claude",
    })),
    agents: agents.map((a) => ({ name: a.name, label: a.label, installed: a.installed, installable: true })),
    default_provider: "claude",
    report: "",
    first_run: { step: 1, done: false, skipped: false },
    ...extra,
  };
}

const CATALOGUE: Agent[] = [
  { name: "claude", label: "Claude Code", installed: false },
  { name: "codex", label: "Codex", installed: false },
  { name: "gemini", label: "Gemini CLI", installed: false },
  { name: "opencode", label: "OpenCode", installed: false },
  { name: "aider", label: "Aider", installed: false },
  { name: "goose", label: "Goose", installed: false },
];
const noAgent = () => setup(CATALOGUE);
const signedOut = () => setup(CATALOGUE.map((a) => (a.name === "claude" ? { ...a, installed: true, logged_in: false } : a)));
const signedIn = () =>
  setup(
    CATALOGUE.map((a) =>
      a.name === "codex" ? { ...a, installed: true, logged_in: true } : a.name === "claude" ? { ...a, installed: true, logged_in: false } : a
    )
  );

describe("the tiles", () => {
  it("say each agent's state in plain words, with colour only in the status icon", () => {
    const tiles = agentTiles(signedIn());
    const by = (n: string) => tiles.find((t) => t.name === n)!;
    expect(by("codex").state).toBe("signed-in");
    expect(by("claude").state).toBe("sign-in");
    expect(by("gemini").state).toBe("missing");
    expect(stateWords(by("codex"))).toEqual({ text: "Signed in", icon: "st-landed" });
    expect(stateWords(by("claude"))).toEqual({ text: "Installed · sign in", icon: "st-asks" });
    expect(stateWords(by("gemini"))).toEqual({ text: "Not installed — we'll install it" });
    // An installed CLI whose login can't be known says only "Installed".
    const unknown = agentTiles(setup([{ name: "aider", label: "Aider", installed: true, logged_in: null }]))[0];
    expect(stateWords(unknown)).toEqual({ text: "Installed" });
  });

  it("follow an install: Installing… with its time, then a failure says so", () => {
    const s = noAgent();
    const going = agentTiles(s, { installing: "claude" }).find((t) => t.name === "claude")!;
    expect(going.state).toBe("installing");
    expect(stateWords(going, 72)).toEqual({ text: "Installing… 1:12", icon: "st-working" });
    const bad = agentTiles(s, { failed: "claude" }).find((t) => t.name === "claude")!;
    expect(stateWords(bad)).toEqual({ text: "The install didn't finish", icon: "st-failed" });
    // Once installed, the install's marks no longer apply.
    expect(agentTiles(signedOut(), { installing: "claude" })[0].state).toBe("sign-in");
  });

  it("an API key counts for its agent", () => {
    const t = agentTiles(signedOut(), { keyFor: "claude" })[0];
    expect(t.state).toBe("api-key");
    expect(stateWords(t).text).toBe("Uses your API key");
  });
});

describe("the install and the sign-in", () => {
  it("a run counts only once it was seen: an older run's exit status never ends this one", () => {
    expect(runVerdict({ running: true, exit_code: null }, false, 0)).toBe("running");
    expect(runVerdict({ running: false, exit_code: 0 }, false, 1000)).toBe("wait");
    expect(runVerdict({ running: false, exit_code: null }, false, START_WAIT_MS + 1)).toBe("failed");
    expect(runVerdict({ running: false, exit_code: 0 }, true, 5000)).toBe("done");
    expect(runVerdict({ running: false, exit_code: 1 }, true, 5000)).toBe("failed");
  });

  it("starts the install only from a click, through the install terminal", () => {
    expect(STEP_SRC).toContain('const INSTALL_WS = "/api/doctor/install-terminal";');
    // The definition and installAgent()'s call: nothing else starts it.
    expect(STEP_SRC.match(/startInstallSocket\(\)/g)).toHaveLength(2);
    expect(STEP_SRC).toMatch(/export async function installAgent\(name: string\): Promise<void> \{\s+await chooseSetupAgent\(name\)[\s\S]{0,160}startInstallSocket\(\);\s+\}/);
    // Join your flock's Sign in and Home's start line call it from a click.
    expect(JOIN_SRC.match(/installAgent\(/g)).toHaveLength(1);
    expect(JOIN_SRC).toMatch(/const signIn = \(\) => \{[\s\S]{0,300}void installAgent\(agent\);/);
    expect(LINE_SRC).toMatch(/void installAgent\(agent\.name\);/);
  });

  it("signs in in a terminal: the agent's own login, its keys kept from the page", () => {
    expect(STEP_SRC).toContain("useWsTerm(host, loginTerminalPath(provider), true)");
    expect(STEP_SRC).toContain("onKeyDown={stop}");
    expect(STEP_SRC).not.toContain("<AgentSignIn");
    expect(STEP_SRC).not.toContain("<SignInWindow");
  });

  it("the first-run card's agent step is gone", () => {
    expect(STEP_SRC).not.toMatch(/export default function|StepAgentBody|FirstRunStepProps|shownTiles|defaultPick|apiKeyProfile/);
  });

  it("tokens only in its stylesheet", () => {
    expect(STEP_CSS).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(STEP_CSS).not.toMatch(/rgba?\(/);
  });
});
