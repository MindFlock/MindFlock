/** Settings › Agents (T-066, SPEC §9.3): the Default agent tiles, "Ask
 * before it acts" and "Start in plan mode" over each agent's saved flags,
 * and the Installed agents rows. */

import { describe, expect, it } from "vitest";
import {
  ASK_LABEL,
  FEATURED_AGENTS,
  agentsThatSkip,
  asksBeforeActing,
  featuredTiles,
  hasFlag,
  launchArgsOf,
  setAskBeforeActing,
  setPlanMode,
  showAllLabel,
  skipsPermissions,
  startsInPlanMode,
  withFlag,
  type FlagAgent,
} from "../components/settings/screens/CodingCli";
import { agentKey, agentStateWords } from "../components/settings/screens/Providers";
import { providerRow } from "../lib/providerRows";
import type { AgentTile } from "../components/firstrun/StepAgent";
import { src } from "./sourceText";

const AGENTS: FlagAgent[] = [
  { name: "claude", installed: true, skip: "--dangerously-skip-permissions" },
  { name: "codex", installed: true, skip: "--dangerously-bypass-approvals-and-sandbox" },
  { name: "mycli", installed: true, skip: "--yolo" },
  { name: "aider", installed: false, skip: "--yes-always" },
  { name: "goose", installed: true, skip: "" },
];

describe("launch flags as token runs", () => {
  it("adds a flag once, at the end, and takes every copy out", () => {
    expect(withFlag("--model opus", "--permission-mode plan", true)).toBe("--model opus --permission-mode plan");
    expect(withFlag("--model opus --permission-mode plan", "--permission-mode plan", true)).toBe("--model opus --permission-mode plan");
    expect(withFlag("--yolo --model x --yolo", "--yolo", false)).toBe("--model x");
    // A partial run is not the flag.
    expect(hasFlag("--permission-mode auto", "--permission-mode plan")).toBe(false);
    expect(hasFlag("--verbose --permission-mode plan", "--permission-mode plan")).toBe(true);
  });

  it("counts an agent's own registry skip flag as skipping", () => {
    expect(skipsPermissions("--yolo")).toBe(false);
    expect(skipsPermissions("--yolo", ["--yolo"])).toBe(true);
  });

  it("reads the saved map, dropping anything that isn't flags", () => {
    expect(launchArgsOf({ claude: "--verbose", codex: "", x: 3 })).toEqual({ claude: "--verbose" });
    expect(launchArgsOf(null)).toEqual({});
    expect(launchArgsOf(["--x"])).toEqual({});
  });
});

describe("Ask before it acts (OD-10: on, Recommended)", () => {
  it("is on when nothing is saved, the default for a new install", () => {
    expect(asksBeforeActing({}, AGENTS)).toBe(true);
    expect(asksBeforeActing({ claude: "--model opus" }, AGENTS)).toBe(true);
  });

  it("is off once any agent's flags skip asking, and names them", () => {
    const map = { claude: "--model opus", mycli: "--yolo" };
    expect(asksBeforeActing(map, AGENTS)).toBe(false);
    expect(agentsThatSkip(map, AGENTS)).toEqual(["mycli"]);
  });

  it("off adds each installed agent's own skip flag, keeping its other flags", () => {
    const off = setAskBeforeActing({ claude: "--model opus" }, AGENTS, false);
    expect(off).toEqual({
      claude: "--model opus --dangerously-skip-permissions",
      codex: "--dangerously-bypass-approvals-and-sandbox",
      mycli: "--yolo",
    });
    // aider isn't installed; goose has no skip flag.
    expect(off.aider).toBeUndefined();
    expect(off.goose).toBeUndefined();
    expect(asksBeforeActing(off, AGENTS)).toBe(false);
  });

  it("on takes every skip flag out, and an agent left with none drops out", () => {
    const on = setAskBeforeActing(
      { claude: "--model opus --dangerously-skip-permissions", codex: "--dangerously-bypass-approvals-and-sandbox", aider: "--yes-always" },
      AGENTS,
      true
    );
    expect(on).toEqual({ claude: "--model opus" });
    expect(asksBeforeActing(on, AGENTS)).toBe(true);
  });
});

describe("Start in plan mode", () => {
  it("follows the plan flag of the agents that have one", () => {
    expect(startsInPlanMode({}, AGENTS)).toBe(false);
    const on = setPlanMode({ claude: "--verbose" }, true);
    expect(on).toEqual({ claude: "--verbose --permission-mode plan" });
    expect(startsInPlanMode(on, AGENTS)).toBe(true);
    expect(setPlanMode(on, false)).toEqual({ claude: "--verbose" });
    expect(setPlanMode({ claude: "--permission-mode plan" }, false)).toEqual({});
  });
});

describe("the Default agent tiles", () => {
  const tile = (name: string, state: AgentTile["state"] = "missing"): AgentTile => ({ name, label: name, state });
  const all = ["aider", "claude", "gemini", "codex", "goose", "opencode", "pi"].map((n) => tile(n));

  it("show Claude Code, Codex, Gemini CLI and opencode, in that order", () => {
    expect(FEATURED_AGENTS).toEqual(["claude", "codex", "gemini", "opencode"]);
    expect(featuredTiles(all, "").map((t) => t.name)).toEqual(["claude", "codex", "gemini", "opencode"]);
  });

  it("add the default and the agent in focus when they are others", () => {
    expect(featuredTiles(all, "aider", "pi").map((t) => t.name)).toEqual(["claude", "codex", "gemini", "opencode", "aider", "pi"]);
    expect(featuredTiles(all, "codex").map((t) => t.name)).toEqual(["claude", "codex", "gemini", "opencode"]);
  });

  it("say how many Show all lists", () => {
    expect(showAllLabel(44)).toBe("Show all 44");
  });

  it("draw every logo with AgentLogo at the Settings size, and the default as the checked one", () => {
    const coding = src("components/settings/screens/CodingCli.tsx");
    expect(coding).toContain("<AgentLogo agent={tile.name} name={tile.label} size={22} decorative />");
    expect(coding).toContain('role="radio"');
    expect(coding).toContain("aria-checked={on}");
    expect(ASK_LABEL).toBe("Ask before it acts");
  });
});

describe("the Installed agents rows", () => {
  const status = (over: Record<string, unknown>) =>
    providerRow({ name: "claude", installed: true, authenticated: false, auth_known: true, ...over });

  it("say the state in words, with a status icon only where it matters", () => {
    expect(agentStateWords(status({ authenticated: true }))).toEqual({ text: "Signed in", icon: "st-landed" });
    expect(agentStateWords(status({ auth_probe: true }))).toEqual({ text: "Sign in", icon: "st-asks" });
    expect(agentStateWords(status({ has_login: false }))).toEqual({ text: "No sign-in needed" });
    expect(agentStateWords(status({ installed: false }))).toEqual({ text: "Not installed" });
  });

  it("copy the settings key of the agent's own flags", () => {
    expect(agentKey("codex")).toBe("coding_cli.default_launch_args.codex");
  });

  it("hold the agent's flags, program path and resume flag in its fold", () => {
    const p = src("components/settings/screens/Providers.tsx");
    expect(p).toContain('<AgentFlagsField provider={row.name} skip={mgr?.skip_perms_flag || ""} />');
    expect(p).toContain("<BinaryPathField row={row} onSaved={replaceStatus} />");
    expect(p).toContain('label="Resume flag"');
    expect(p).toContain('label: "Copy key"');
  });
});
