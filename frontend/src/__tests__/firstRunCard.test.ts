/** T-080: the first-run card (components/firstrun). One full-window card,
 * three steps (Agent · Project · First task), the welcome line above the
 * agent step, Enter / Back / Esc, the step kept on the server so quitting on
 * step 2 opens step 2 again, Skip setup on every step, in the main bundle, and no
 * theme or bird step. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import GATE_SRC from "../components/firstrun/FirstRunGate.tsx?raw";
import APP_SRC from "../App.tsx?raw";
import LAZY_SRC from "../lazyPages.ts?raw";
import CSS_SRC from "../components/firstrun/firstRun.css?raw";

const posted: Array<{ path: string; json: unknown }> = [];
vi.mock("../api/client", () => ({
  api: vi.fn(async (path: string, o?: { json?: unknown }) => {
    posted.push({ path, json: o?.json });
    const j = (o?.json || {}) as { step?: number; done?: boolean; skipped?: boolean };
    return { first_run: { step: j.step ?? 2, done: !!(j.done || j.skipped), skipped: !!j.skipped } };
  }),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { default: FirstRun, cardKey, readyByDefault, STEP_BODIES } = await import("../components/firstrun/FirstRun");
const { saveFirstRun } = await import("../components/firstrun/FirstRunGate");
const { clampStep, firstRunDue, FIRST_RUN_STEPS, FIRST_RUN_WELCOME_LINE } = await import("../lib/onboarding");
const { chipLabel, setupLeft, showSetupCard, showSetupChip, STEP_ORDER, STEP_GROUP, REQUIRED_STEPS } = await import(
  "../components/setup/setupModel"
);
const { queryClient } = await import("../state/queries");
const { SETUP_KEY } = await import("../components/setup/useSetup");
import type { SetupStatus } from "../api/types";

const noop = () => {};
const card = (initialStep: number) =>
  renderToStaticMarkup(createElement(FirstRun, { initialStep, onStep: noop, onClose: noop, inline: true }));
const text = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

describe("the card", () => {
  it("step 1: the stepper reads Agent · Project · First task, the welcome line above the agent question", () => {
    const html = card(1);
    expect(FIRST_RUN_STEPS).toEqual(["Agent", "Project", "First task"]);
    const t = text(html);
    expect(t).toMatch(/^1 Agent 2 Project 3 First task Welcome to your flock/);
    expect(t).toContain(
      "Welcome to your flock MindFlock runs coding agents for you, several at once, each on its own branch. Who does the work?"
    );
    expect(FIRST_RUN_WELCOME_LINE).toBe("MindFlock runs coding agents for you, several at once, each on its own branch.");
    expect(html).toContain('aria-current="step"');
    expect(html).toContain('role="dialog"');
    // Skip setup and Continue (with its Enter); no Back on the first step.
    expect(t).toContain("Skip setup");
    expect(t).toMatch(/Continue Enter$/);
    expect(t).not.toContain("Back");
  });

  it("steps 2 and 3: Back and Skip setup on each, the welcome only on step 1", () => {
    const two = text(card(2));
    expect(two).toContain("Which project?");
    expect(two).toContain("The agent works on its own branch, in its own copy. Your folder stays as it is.");
    expect(two).not.toContain("Welcome to your flock");
    expect(two).toMatch(/Back Skip setup Continue Enter$/);
    const three = card(3);
    expect(text(three)).toContain("What should it do first?");
    expect(text(three)).toMatch(/Back Skip setup Start Enter$/);
  });

  it("step 3 waits for a task: Start is disabled until its body says ready", () => {
    expect(readyByDefault(1)).toBe(true);
    expect(readyByDefault(2)).toBe(true);
    expect(readyByDefault(3)).toBe(false);
    expect(card(3)).toMatch(/<button[^>]*disabled=""[^>]*class="[^"]*fr-next|<button[^>]*class="[^"]*fr-next[^"]*"[^>]*disabled=""/);
    expect(card(1)).not.toMatch(/fr-next[^"]*"[^>]*disabled/);
  });

  it("opens on the stored step, whatever was stored", () => {
    expect(clampStep(2)).toBe(2);
    expect(clampStep("3")).toBe(3);
    expect(clampStep(9)).toBe(3);
    expect(clampStep(0)).toBe(1);
    expect(clampStep(undefined)).toBe(1);
    expect(card(2)).toContain('data-step="2"');
    expect(card(7)).toContain('data-step="3"');
  });

  it("has no theme, bird or mode step anywhere", () => {
    for (const n of [1, 2, 3]) {
      const t = text(card(n)).toLowerCase();
      for (const w of ["theme", "swallow", "dark", "light", "match system", "bird"]) expect(t).not.toContain(w);
    }
  });

  it("step bodies plug in per step; the shell ships none of its own", () => {
    expect(Object.keys(STEP_BODIES)).toEqual(["1", "2", "3"]);
  });
});

describe("the keys", () => {
  const btn = { tagName: "BUTTON" };
  it("Esc skips setup; Enter continues except where Enter means something already", () => {
    expect(cardKey({ key: "Escape" })).toBe("skip");
    expect(cardKey({ key: "Enter", target: { tagName: "DIV" } })).toBe("next");
    expect(cardKey({ key: "Enter", target: { tagName: "INPUT", type: "text" } })).toBe("next");
    expect(cardKey({ key: "Enter", target: btn })).toBeNull();
    expect(cardKey({ key: "Enter", target: { tagName: "TEXTAREA" } })).toBeNull();
    expect(cardKey({ key: "Enter", ctrlKey: true, target: { tagName: "TEXTAREA" } })).toBe("next");
    expect(cardKey({ key: "Enter", metaKey: true, target: btn })).toBe("next");
    expect(cardKey({ key: "Enter", shiftKey: true })).toBeNull();
    expect(cardKey({ key: "Enter", isComposing: true })).toBeNull();
    expect(cardKey({ key: "a" })).toBeNull();
  });
  it("Enter on the agent card just clicked continues (judge 11, finding 11); on one not picked it does not", () => {
    const tile = (checked: string) => ({ tagName: "BUTTON", getAttribute: (n: string) => (n === "role" ? "radio" : n === "aria-checked" ? checked : null) });
    expect(cardKey({ key: "Enter", target: tile("true") })).toBe("next");
    expect(cardKey({ key: "Enter", target: tile("false") })).toBeNull();
  });
});

describe("when it opens", () => {
  const base = {
    welcomeSeen: false,
    sessions: 0,
    place: { step: 1, done: false, skipped: false },
    statusLoaded: true,
    onboarded: false,
    guest: false,
  };
  it("on a real first run only", () => {
    expect(firstRunDue(base)).toBe(true);
    // An updater (0.x showed them the welcome; or something ever started) never sees it.
    expect(firstRunDue({ ...base, welcomeSeen: true })).toBe(false);
    expect(firstRunDue({ ...base, onboarded: true })).toBe(false);
    expect(firstRunDue({ ...base, sessions: 2 })).toBe(false);
    expect(firstRunDue({ ...base, guest: true })).toBe(false);
    // Finished or skipped: never again.
    expect(firstRunDue({ ...base, place: { step: 2, done: true, skipped: true } })).toBe(false);
    // A server from before the card keeps its old checklist.
    expect(firstRunDue({ ...base, place: undefined })).toBe(false);
  });
  it("waits (null) while anything it needs is loading, so a skipped card never flashes", () => {
    expect(firstRunDue({ ...base, welcomeSeen: null })).toBeNull();
    expect(firstRunDue({ ...base, sessions: -1 })).toBeNull();
    expect(firstRunDue({ ...base, statusLoaded: false, place: undefined })).toBeNull();
    expect(firstRunDue({ ...base, onboarded: undefined })).toBeNull();
  });
});

describe("where the person is, on the server", () => {
  it("each move is saved, and the cached checklist follows", async () => {
    queryClient.setQueryData(SETUP_KEY, { first_run: { step: 1, done: false, skipped: false } } as unknown as SetupStatus);
    posted.length = 0;
    await saveFirstRun({ step: 2 });
    expect(posted).toEqual([{ path: "/api/setup/first-run", json: { step: 2 } }]);
    expect(queryClient.getQueryData<SetupStatus>(SETUP_KEY)?.first_run).toEqual({ step: 2, done: false, skipped: false });
    await saveFirstRun({ skipped: true });
    expect(queryClient.getQueryData<SetupStatus>(SETUP_KEY)?.first_run?.done).toBe(true);
  });

  it("the gate reports steps and closes for good on Start, Skip setup and Esc", () => {
    expect(GATE_SRC).toContain("saveFirstRun({ step })");
    expect(GATE_SRC).toContain('how === "done" ? { done: true } : { skipped: true }');
    expect(GATE_SRC).toContain("markWelcomeTourSeen()");
    expect(GATE_SRC).toContain("settleWhatsNewForNewcomer(version)");
    // It replaces the Setup modal on a first run.
    expect(GATE_SRC).toMatch(/if \(open && setupOpen\) useUi\.getState\(\)\.closeDialog\(\)/);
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
    expect(GATE_SRC).toContain("const pages = usePagesChunk(showing);");
    expect(GATE_SRC).not.toMatch(/import FirstRun from/);
    expect(GATE_SRC).toMatch(/const \{ FirstRun \} = pages;\s*return <FirstRun /);
    expect(LAZY_SRC).toContain('export { default as FirstRun } from "./components/firstrun/FirstRun";');
  });

  it("draws with tokens only: no colour literal, the accent only on Continue", () => {
    const css = CSS_SRC.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(css).not.toMatch(/#[0-9a-f]{3,8}\b|rgba?\(/i);
    expect(css).not.toContain("--accent");
    expect(FIRSTRUN_SRC).toContain('variant="primary"');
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

  it("the old checklist card yields to the plain empty grid, and the chip shows", () => {
    const skipped = status(["tools"], { step: 2, done: true, skipped: true });
    expect(showSetupCard({ sessions: 0, status: skipped, onboarded: false })).toBe(false);
    expect(showSetupChip({ sessions: 0, status: skipped, onboarded: false })).toBe(true);
    expect(chipLabel(skipped)).toBe("Setup · 4: finish setting up");
    // While the card is still open (or on an older server) nothing changes.
    expect(showSetupCard({ sessions: 0, status: status([], { step: 1, done: false, skipped: false }), onboarded: false })).toBe(true);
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
