/** One default agent (judge 3, daily finding 11): Default agent: Codex,
 * saved — Installed agents still tagged Claude Code "Default" and "Start in
 * plan mode" still said "Claude Code writes a plan". Every line now reads the
 * settings document, which the save updates at once. */

import { describe, expect, it } from "vitest";
import { defaultAgentName, initialDefault, matchProvider, planModeHelp } from "../components/settings/screens/defaultAgent";
import CODING from "../components/settings/screens/CodingCli.tsx?raw";
import PROVIDERS from "../components/settings/screens/Providers.tsx?raw";

const provs = [
  { name: "claude", aliases: ["claude-code"], command: "claude", is_default: true },
  { name: "codex", command: "codex" },
];

describe("the default is the saved setting", () => {
  it("a saved name, alias or command names its agent", () => {
    expect(matchProvider("codex", provs)).toBe("codex");
    expect(matchProvider("Claude-Code", provs)).toBe("claude");
    expect(matchProvider("nope", provs)).toBe("");
    expect(matchProvider("", provs)).toBe("");
  });
  it("the saved setting wins over the status read when the screen opened", () => {
    // The status list still says claude is the default (read before the save).
    expect(defaultAgentName("codex", provs)).toBe("codex");
  });
  it("nothing saved: the server's default, else the setup's", () => {
    expect(defaultAgentName(undefined, provs)).toBe("claude");
    expect(defaultAgentName("", [{ name: "codex" }], "codex")).toBe("codex");
  });
});

describe("Start in plan mode says what the default agent does", () => {
  it("an agent with a plan mode: that agent writes the plan", () => {
    expect(planModeHelp("claude", ["claude"])).toBe("Claude Code writes a plan and waits for your go");
  });
  it("an agent without one: it says so, and which agents do", () => {
    const line = planModeHelp("codex", ["claude"]);
    expect(line).toContain("Codex has no plan mode");
    expect(line).toContain("Claude Code");
    expect(line).not.toMatch(/^Claude Code writes/);
  });
});

describe("the screens read the live setting", () => {
  it("Installed agents tags the default from the settings document", () => {
    expect(PROVIDERS).toContain('defaultAgentName(settings?.get("coding_cli", "default_provider"), statuses)');
    expect(PROVIDERS).toContain("isDefault: r.name === defaultName");
  });
  it("the plan line and the tiles follow it", () => {
    expect(CODING).toContain("help={planModeHelp(defaultName, Object.keys(PLAN_FLAGS))}");
    expect(CODING).toContain('const savedDefault = String(s.get("coding_cli", "default_provider") ?? "");');
  });
});

/** Judge 4, daily finding 10: on a new install no Default agent tile was
 * marked until one was clicked, although the list below said "Default". */
describe("the Default agent tiles mark the default from the start", () => {
  const status = [
    { name: "claude", command: "claude", installed: true, is_default: true },
    { name: "codex", command: "codex", installed: true },
    { name: "aider", command: "aider", installed: false },
  ];
  it("with nothing saved, the agent the server starts sessions with", () => {
    expect(initialDefault("", status)).toBe("claude");
    // Before the status rows answer: the setup status's default.
    expect(initialDefault("", [], "claude")).toBe("");
    expect(initialDefault("", status.map((p) => ({ ...p, is_default: false })), "codex")).toBe("codex");
  });
  it("a saved, installed agent wins; a saved one that isn't installed falls to the first installed", () => {
    expect(initialDefault("codex", status)).toBe("codex");
    expect(initialDefault("aider", status)).toBe("claude");
  });
  it("never marks an agent that isn't installed", () => {
    expect(initialDefault("", [{ name: "aider", installed: false, is_default: true }], "aider")).toBe("");
  });
  it("the tiles read it, not only a click", () => {
    expect(CODING).toMatch(/const current = selected \|\| initialDefault\(""/);
    expect(CODING).toMatch(/on=\{t\.name === current\}/);
    expect(CODING).toMatch(/const value = initialDefault\(saved, provs\)/);
  });
});
