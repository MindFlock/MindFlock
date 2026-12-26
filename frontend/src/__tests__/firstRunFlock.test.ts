/// <reference types="vite/client" />
/** T-085: birds in flight from the first second (SPEC §10.1, decisions 15
 * and 48). The real flock (lib/flock.ts) flies behind the first-run card —
 * a still frame under Reduce motion — and Birds on the Canvas start on for a
 * new install, while an updater (who never sees the first run) keeps theirs. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import FIRSTRUN_SRC from "../components/firstrun/FirstRun.tsx?raw";
import GATE_SRC from "../components/firstrun/FirstRunGate.tsx?raw";
import CSS_SRC from "../components/firstrun/firstRun.css?raw";
import FLOCK_SRC from "../lib/flock.ts?raw";
import MOTION_SRC from "../lib/motion.ts?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({ first_run: { step: 1, done: false, skipped: false } })) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { default: FirstRun, FIRST_RUN_FLOCK } = await import("../components/firstrun/FirstRun");
const { birdsOnForNewInstall } = await import("../components/firstrun/FirstRunGate");
const { useUi } = await import("../state/store");

const noop = () => {};

describe("the flock behind the first-run card", () => {
  it("is the real flock's canvas, behind the card, decorative", () => {
    const html = renderToStaticMarkup(createElement(FirstRun, { initialStep: 1, onStep: noop, onClose: noop, inline: true }));
    const canvas = html.indexOf('<canvas class="fr-flock" aria-hidden="true">');
    expect(canvas).toBeGreaterThan(html.indexOf('class="fr-layer"'));
    // painted first, so the card sits over it
    expect(canvas).toBeLessThan(html.indexOf('class="fr-card"'));
    expect(FIRSTRUN_SRC).toContain('import { Flock } from "../breaks/Flock";');
    expect(FIRSTRUN_SRC).toContain('<Flock className="fr-flock" options={FIRST_RUN_FLOCK} />');
    // a light flock: a few dozen at most, at least the eleven of the V
    expect(FIRST_RUN_FLOCK.min).toBe(11);
    expect(FIRST_RUN_FLOCK.max).toBeLessThanOrEqual(40);
    expect(FIRST_RUN_FLOCK.alpha).toBeLessThan(1);
  });

  it("covers the window under the card and never takes the pointer", () => {
    expect(CSS_SRC).toMatch(/\.fr-flock \{[^}]*position: fixed;[^}]*inset: 0;[^}]*pointer-events: none;/);
  });

  it("is still under Reduce motion: lib/flock paints one settled frame and runs no loop", () => {
    // The app's own switch or the system setting (lib/motion.ts).
    expect(FLOCK_SRC).toContain("const reduced = motionReduced();");
    expect(MOTION_SRC).toContain('const QUERY = "(prefers-reduced-motion: reduce)";');
    expect(MOTION_SRC).toContain("document.documentElement?.classList?.contains(REDUCE_MOTION_CLASS)");
    expect(FLOCK_SRC).toMatch(/No rAF loop runs in this mode/);
  });

  it("is in the main bundle: no lazy import", () => {
    expect(FIRSTRUN_SRC).not.toMatch(/React\.lazy|\blazy\(|import\(/);
  });
});

describe("Birds on the Canvas, on for a new install", () => {
  it("the first run's close turns them on when this browser never chose", () => {
    storage.clear();
    useUi.setState({ skyBirds: false });
    birdsOnForNewInstall();
    expect(useUi.getState().skyBirds).toBe(true);
    expect(storage.get("mf_sky_flock")).toBe("true");
  });

  it("a choice already made wins: off stays off", () => {
    storage.clear();
    storage.set("mf_sky_flock", "false");
    useUi.setState({ skyBirds: false });
    birdsOnForNewInstall();
    expect(useUi.getState().skyBirds).toBe(false);
  });

  it("runs on every close of the card (Start, Skip setup, Esc), next to the welcome's seen mark", () => {
    expect(GATE_SRC).toMatch(/useUi\.getState\(\)\.markWelcomeTourSeen\(\);\s*birdsOnForNewInstall\(\);/);
  });
});
