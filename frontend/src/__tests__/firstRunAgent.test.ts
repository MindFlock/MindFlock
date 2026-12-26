/** T-082: first run, step 1 — "Who does the work?" (components/firstrun/
 * StepAgent, SPEC §10.1 rows 1 and 1b). The agent tiles (the real logo at
 * 40 px, the state), the prefilled pick, the install started by a click with
 * its progress on the tile, the sign-in panel in place (enabled once the
 * agent is installed), the API key path, Continue never held back, the
 * consent line right above Continue, and no theme, bird or mode choice.
 *
 * The vitest environment is node: the step through react-dom/server with
 * GET /api/setup seeded in the shared query client, the rest pure. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import STEP_SRC from "../components/firstrun/StepAgent.tsx?raw";
import STEP_CSS from "../components/firstrun/stepAgent.css?raw";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import JOIN_SRC from "../components/firstrun/JoinFlock.tsx?raw";
import type { SetupStatus } from "../api/types";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const step = await import("../components/firstrun/StepAgent");
const {
  default: StepAgent,
  StepAgentBody,
  agentTiles,
  shownTiles,
  defaultPick,
  stateWords,
  needsSignIn,
  apiKeyProfile,
  runVerdict,
  START_WAIT_MS,
  CONSENT_LINE,
  GO_ON_LINE,
  SIGN_IN_LINE,
} = step;
const { default: FirstRun, STEP_BODIES } = await import("../components/firstrun/FirstRun");
const { queryClient } = await import("../state/queries");
const { SETUP_KEY } = await import("../components/setup/useSetup");

const text = (html: string) =>
  html
    .replace(/<[^>]+>/g, " ")
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
const noop = () => {};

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

function renderStep(status: SetupStatus | undefined): string {
  queryClient.clear();
  if (status) queryClient.setQueryData(SETUP_KEY, status);
  queryClient.setQueryData(["auth-profiles"], { profiles: [], default_profile: "" });
  return renderToStaticMarkup(createElement(StepAgent, { step: 1, setReady: noop, setOnNext: noop }));
}

function renderBody(status: SetupStatus, run: { installing?: string; failed?: string } = {}, elapsed: number | null = null): string {
  const tiles = agentTiles(status, run);
  return renderToStaticMarkup(
    createElement(StepAgentBody, {
      status,
      loadFailed: false,
      onRetry: noop,
      tiles,
      chosen: "claude",
      showAll: false,
      onShowAll: noop,
      onChoose: noop,
      elapsed,
      installing: run.installing || "",
      onRetryInstall: noop,
    })
  );
}

/** The Sign in button's tag (not "Sign in to …" headings). */
const signInButton = (html: string) => /<button[^>]*>(?:<[^>]+>)*Sign in<\/button>/.exec(html)?.[0] || "";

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

  it("an API key added here counts for its agent", () => {
    const t = agentTiles(signedOut(), { keyFor: "claude" })[0];
    expect(t.state).toBe("api-key");
    expect(stateWords(t).text).toBe("Uses your API key");
    expect(needsSignIn(t)).toBe(false);
  });

  it("prefill: first signed in, else first installed, else Claude Code", () => {
    expect(defaultPick(agentTiles(signedIn()))).toBe("codex");
    expect(defaultPick(agentTiles(signedOut()))).toBe("claude");
    expect(defaultPick(agentTiles(noAgent()))).toBe("claude");
    const noClaude = setup(CATALOGUE.filter((a) => a.name !== "claude"));
    expect(defaultPick(agentTiles(noClaude))).toBe("codex");
    expect(defaultPick([])).toBe("");
    // The desktop app's install card already asked: its pick wins when offered.
    expect(defaultPick(agentTiles(signedIn()), "claude")).toBe("claude");
    expect(defaultPick(agentTiles(signedIn()), "no-such-agent")).toBe("codex");
  });

  it("show the installed agents, then the featured ones, four at first; the rest behind Show all", () => {
    expect(shownTiles(agentTiles(noAgent())).map((t) => t.name)).toEqual(["claude", "codex", "gemini", "opencode"]);
    const goose = setup(CATALOGUE.map((a) => (a.name === "goose" ? { ...a, installed: true, logged_in: true } : a)));
    expect(shownTiles(agentTiles(goose)).map((t) => t.name)).toEqual(["goose", "claude", "codex", "gemini"]);
    // A pick from the full list stays in view.
    expect(shownTiles(agentTiles(noAgent()), "aider").map((t) => t.name)).toContain("aider");
  });
});

describe("the step on screen", () => {
  it("is step 1's body in the card", () => {
    expect(STEP_BODIES[1]).toBe(StepAgent);
    expect(FIRSTRUN_SRC).toContain('import StepAgent from "./StepAgent";');
  });

  it("first-run-no-agent: Claude Code prefilled, not installed yet, sign-in waits for the install", () => {
    const html = renderStep(noAgent());
    const t = text(html);
    expect(t).toContain("None found on this computer yet. Pick one and MindFlock installs it.");
    for (const n of ["Claude Code", "Codex", "Gemini CLI", "OpenCode"]) expect(t).toContain(n);
    expect(t).toContain("Another agent · Show all 6");
    // The chosen tile is Claude Code, as a radio in one group.
    expect(html).toMatch(/role="radio" aria-checked="true"[^>]*data-agent="claude"/);
    expect(html.match(/aria-checked="true"/g)).toHaveLength(1);
    expect(t).toContain("Not installed — we'll install it");
    // The sign-in panel explains what will happen, its button waits.
    expect(t).toContain("Sign in to Claude Code");
    expect(t).toContain("After the install, you sign in. Here's what happens:");
    expect(t).toContain("Pick a text style (any is fine) and press Enter.");
    expect(signInButton(html)).toContain('disabled=""');
    expect(t).toContain("Using an API key instead? Add a key");
    expect(t).toContain(GO_ON_LINE);
  });

  it("picking Claude Code shows Installing…, then Sign in to Claude Code, enabled", () => {
    const during = renderBody(noAgent(), { installing: "claude" }, 5);
    expect(text(during)).toContain("Installing… 0:05");
    expect(during).toMatch(/data-state="installing"/);
    expect(text(during)).toContain("Once it's installed, sign in. Here's what happens:");
    expect(signInButton(during)).toContain('disabled=""');
    // The install landed: GET /api/setup now says installed, no login yet.
    const after = renderBody(signedOut());
    expect(text(after)).toContain("Installed · sign in");
    expect(text(after)).toContain("Sign in to Claude Code");
    expect(text(after)).toContain(SIGN_IN_LINE);
    expect(signInButton(after)).not.toBe("");
    expect(signInButton(after)).not.toContain("disabled");
  });

  it("a slow install offers the commands to run by hand; a failed one offers Try again", () => {
    const s = noAgent();
    s.doctor = { ok: false, checks: [], install: { steps: [{ id: "agent-cli", label: "agent CLI (claude)", cmd: "npm i -g x" }] } };
    expect(text(renderBody(s, { installing: "claude" }, 30))).not.toContain("Taking a while");
    const slow = text(renderBody(s, { installing: "claude" }, 95));
    expect(slow).toContain("Taking a while — it may be stuck on the network. Run it yourself");
    const failed = text(renderBody(s, { failed: "claude" }));
    expect(failed).toContain("The install of Claude Code didn't finish.");
    expect(failed).toContain("Try again");
    expect(failed).toContain("Try again Run it yourself");
  });

  it("first-run-signed-out: the tile expands in place with Sign in", () => {
    const html = renderStep(signedOut());
    const t = text(html);
    expect(t).toContain("Found on this computer");
    expect(t).toContain("Installed · sign in");
    expect(t).toContain("Sign in to Claude Code " + SIGN_IN_LINE);
    expect(signInButton(html)).not.toContain("disabled");
  });

  it("a signed-in agent is prefilled and needs nothing more", () => {
    const html = renderStep(signedIn());
    expect(html).toMatch(/aria-checked="true"[^>]*data-agent="codex"/);
    expect(text(html)).not.toContain("Sign in to");
    expect(text(html)).toContain("Signed in");
  });

  it("while GET /api/setup loads: one quiet line, never an empty card", () => {
    expect(text(renderStep(undefined))).toContain("Looking for coding agents…");
  });

  it("the consent line is the body's last line, right above Continue, only while the pick is to be installed", () => {
    const t = text(renderStep(noAgent()));
    expect(t.endsWith(CONSENT_LINE)).toBe(true);
    // Under an agent already installed (signed in or not) it reads as a step
    // still to come (first-time judge, finding 9): not shown.
    for (const s of [signedOut(), signedIn()]) expect(text(renderStep(s))).not.toContain(CONSENT_LINE);
    expect(CONSENT_LINE).toBe("It installs into your home folder and may ask for your password once.");
    queryClient.clear();
    queryClient.setQueryData(SETUP_KEY, noAgent());
    const card = text(renderToStaticMarkup(createElement(FirstRun, { initialStep: 1, onStep: noop, onClose: noop, inline: true })));
    expect(card).toContain(CONSENT_LINE + " Skip setup Already use MindFlock on another computer? Join your flock… Continue Enter");
  });

  it("has no theme, bird or mode choice, and step 1 asks one thing", () => {
    for (const s of [noAgent(), signedOut(), signedIn()]) {
      const t = text(renderStep(s)).toLowerCase();
      for (const w of ["theme", "swallow", "dark", "light", "match system", "bird", "how much should it ask"]) expect(t).not.toContain(w);
    }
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

  it("starts the install only from a click (a tile or Continue), through the install terminal", () => {
    expect(STEP_SRC).toContain('const INSTALL_WS = "/api/doctor/install-terminal";');
    // The pick becomes the default first, so the install plan installs it.
    expect(STEP_SRC).toMatch(/await makeDefault\(name\);\s+startInstallSocket\(\);/);
    // Only `install()` starts it; `install()` is called from the tile, Continue and Try again.
    // The definition, install()'s call, and installAgent()'s: Join your
    // flock's Sign in (T-145), which also runs only from a click there.
    expect(STEP_SRC.match(/startInstallSocket\(\)/g)).toHaveLength(3);
    expect(STEP_SRC).toMatch(/export async function installAgent\(name: string\): Promise<void> \{\s+await chooseSetupAgent\(name\)[\s\S]{0,160}startInstallSocket\(\);\s+\}/);
    expect(JOIN_SRC.match(/installAgent\(/g)).toHaveLength(1);
    expect(JOIN_SRC).toMatch(/const signIn = \(\) => \{[\s\S]{0,300}void installAgent\(agent\);/);
    expect(STEP_SRC).toContain("setOnNext(async () => {");
    expect(STEP_SRC).toContain("return true;");
  });

  it("Continue is never held back by the agent", () => {
    expect(STEP_SRC).toContain("useEffect(() => setReady(true), [setReady]);");
    expect(STEP_SRC).not.toContain("setReady(false)");
  });

  it("signs in inside the card: the agent's own login terminal, its keys kept from the card", () => {
    expect(STEP_SRC).toContain("useWsTerm(host, loginTerminalPath(provider), true)");
    expect(STEP_SRC).toContain("onKeyDown={stop}");
    // Never the older sign-in window: it sits under the card.
    expect(STEP_SRC).not.toContain("<AgentSignIn");
    expect(STEP_SRC).not.toContain("<SignInWindow");
  });

  it("Add a key makes an API key account the default for new sessions", () => {
    expect(apiKeyProfile("claude", "  sk-test ")).toEqual({
      id: "claude-api-key",
      label: "Claude Code API key",
      kind: "api_key",
      provider: "claude",
      api_key: "sk-test",
    });
    expect(STEP_SRC).toContain('json: { profiles: [...others, mine], default_profile: mine.id }');
  });

  it("tokens only in its stylesheet", () => {
    expect(STEP_CSS).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(STEP_CSS).not.toMatch(/rgba?\(/);
  });
});
