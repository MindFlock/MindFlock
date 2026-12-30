/** T-080, now the Join card (components/firstrun/FirstRun): the three-step
 * setup card is gone (Home is the first screen and its start line says what
 * is missing). What is left is one full-window card that holds Join your
 * flock, opened only when Home's line asks for it, in the one lazy chunk, and
 * the Setup chip's model behind Home. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import GATE_SRC from "../components/firstrun/FirstRunGate.tsx?raw";
import ONBOARDING_SRC from "../lib/onboarding.ts?raw";
import APP_SRC from "../App.tsx?raw";
import LAZY_SRC from "../lazyPages.ts?raw";
import CSS_SRC from "../components/firstrun/firstRun.css?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { default: FirstRun } = await import("../components/firstrun/FirstRun");
const { clampStep, FIRST_RUN_WELCOME_LINE } = await import("../lib/onboarding");
const { chipLabel, setupLeft, showSetupCard, showSetupChip, STEP_ORDER, STEP_GROUP, REQUIRED_STEPS } = await import(
  "../components/setup/setupModel"
);
import type { SetupStatus } from "../api/types";

const noop = () => {};
const card = () => renderToStaticMarkup(createElement(FirstRun, { onClose: noop, inline: true }));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

describe("the Join card", () => {
  it("is one dialog holding Join your flock, and nothing else: no setup steps, no Skip setup", () => {
    const html = card();
    expect(html).toContain('role="dialog"');
    expect(html).toContain('aria-label="Join your flock"');
    expect(html).toContain("fr-flock");
    expect(html).toContain('aria-label="Step 1 of 2"'); // Join's own: the code, then sign in
    expect(html).not.toContain("of 3");
    expect(text(html)).not.toContain("Skip setup");
    expect(text(html)).not.toContain("Who does the work?");
    expect(FIRSTRUN_SRC).toContain("<JoinFlock onBack={() => onClose(\"skipped\")} onDone={() => onClose(\"done\")} />");
    expect(FIRSTRUN_SRC).not.toMatch(/StepAgent|StepProject|StepTask|STEP_BODIES/);
  });

  it("keeps Tab inside the card; JoinFlock keeps its own Enter and Esc", () => {
    expect(FIRSTRUN_SRC).toContain('if (e.key === "Tab" && card.current) trapTab(e, card.current);');
  });

  it("the first-run card's rules are gone from lib/onboarding; the desktop hand-off's step stays", () => {
    expect(ONBOARDING_SRC).not.toMatch(/firstRunDue|FIRST_RUN_QUESTIONS|FIRST_RUN_STEPS|FirstRunPlace/);
    expect(clampStep("2")).toBe(2);
    expect(clampStep(9)).toBe(3);
    expect(clampStep("x")).toBe(1);
    expect(FIRST_RUN_WELCOME_LINE).toContain("several at once");
  });
});

describe("when it opens", () => {
  it("the gate opens no card by itself: a newcomer is settled once, the desktop's Setup modal is closed", () => {
    // Home is the first screen; the card opens only for Join your flock.
    expect(GATE_SRC).toContain("const open = (asked || holding) && !config?.guest;");
    expect(GATE_SRC).not.toContain("firstRunDue(");
    expect(GATE_SRC).toContain("markWelcomeTourSeen()");
    expect(GATE_SRC).toContain("settleWhatsNewForNewcomer(version)");
    expect(GATE_SRC).toContain("birdsOnForNewInstall()");
    // The desktop app's `?setup=1` would open the Setup modal over Home.
    expect(GATE_SRC).toMatch(/if \(newcomer\) useUi\.getState\(\)\.closeDialog\(\)/);
  });
});

describe("on first open, in the one lazy chunk", () => {
  // The card loads with the other pages that load on first open (lazyPages.ts:
  // one lazy entry, so the bundler keeps what they share with the app in
  // app.js). An updater never sees the card, so it is never in app.js.
  it("App mounts the gate; the gate loads the card lazily, through lazyPages", () => {
    expect(APP_SRC).toContain('import { FirstRunGate } from "./components/firstrun/FirstRunGate";');
    expect(APP_SRC).toContain("<FirstRunGate />");
    expect(APP_SRC).not.toMatch(/from "\.\/components\/firstrun\/FirstRun"/);
    expect(GATE_SRC).toContain("const pages = usePagesChunk(open);");
    expect(GATE_SRC).not.toMatch(/import FirstRun from/);
    expect(GATE_SRC).toMatch(/const \{ FirstRun \} = pages;\s*return <FirstRun onClose=\{onClose\} \/>/);
    expect(LAZY_SRC).toContain('export { default as FirstRun } from "./components/firstrun/FirstRun";');
  });

  it("draws with tokens only: no colour literal, no accent of its own", () => {
    const css = CSS_SRC.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
    expect(css).not.toContain("--accent");
  });
});

describe("after Skip setup: the empty Terminals view and the Finish setting up chip", () => {
  function status(done: string[], first_run?: SetupStatus["first_run"]): SetupStatus {
    const steps = STEP_ORDER.map((id) => ({
      id,
      title: id,
      required: REQUIRED_STEPS.includes(id),
      group: STEP_GROUP[id],
      done: done.includes(id),
      at: null,
      skipped: false,
      status: done.includes(id) ? "done" : "todo",
    }));
    return {
      steps,
      summary: { done: done.length, total: 5, required_done: false, complete: false, next: "tools" },
      doctor: null,
      tailscale: null,
      logins: [],
      default_provider: "claude",
      report: "",
      first_run,
    } as SetupStatus;
  }

  it("the old checklist card never shows on a server with the first start; an older server keeps it", () => {
    const skipped = status(["tools"], { step: 2, done: true, skipped: true });
    expect(showSetupCard({ sessions: 0, status: skipped, onboarded: false })).toBe(false);
    expect(showSetupChip({ sessions: 0, status: skipped, onboarded: false })).toBe(true);
    expect(chipLabel(skipped)).toBe("Setup · 4: finish setting up");
    // A new install: Home's one line is the checklist (firstrun/StartLine).
    expect(showSetupCard({ sessions: 0, status: status([], { step: 1, done: false, skipped: false }), onboarded: false })).toBe(false);
    // Nothing until /api/setup answered: no empty grid flashes it.
    expect(showSetupCard({ sessions: 0, status: undefined, onboarded: false })).toBe(false);
    // A server from before the first start (no first_run) keeps its card.
    expect(showSetupCard({ sessions: 0, status: status([]), onboarded: false })).toBe(true);
  });

  it("counts what is left (SPEC §10.2): your agent while a required step is to do, then GitHub, your tracker, your phone", () => {
    expect(setupLeft(status([]))).toBe(4);
    expect(setupLeft(status(["tools", "agent_login", "repo"]))).toBe(3);
    expect(setupLeft(status(["tools"]), true)).toBe(3);
    // Finishing the first run with Start picked the agent and started it:
    // only Skip setup leaves the agent to the list.
    expect(setupLeft(status(["tools"], { step: 3, done: true, skipped: false }))).toBe(3);
    expect(setupLeft(status(["tools"], { step: 2, done: true, skipped: true }))).toBe(4);
    expect(chipLabel(undefined)).toBe("Setup: finish setting up");
  });
});
