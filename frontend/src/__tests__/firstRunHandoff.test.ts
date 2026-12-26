/** T-081: the desktop app's first-run card hands over to the app's card.
 * On a computer without the engine the desktop app's page is step 1 (the
 * engine installs underneath); when the server answers, the app opens with
 * `fr_step` / `fr_agent` / `fr_skip` (electron/main.js cardQuery) and the
 * app's card carries on there. */

import { beforeEach, describe, expect, it } from "vitest";
import GATE_SRC from "../components/firstrun/FirstRunGate.tsx?raw";
import {
  handoffAgent,
  readFirstRunHandoff,
  resetFirstRunHandoff,
  takeFirstRunHandoff,
} from "../lib/firstRunHandoff";

beforeEach(() => resetFirstRunHandoff());

describe("reading the hand-off", () => {
  it("is empty without one", () => {
    expect(readFirstRunHandoff("")).toEqual({ step: null, agent: "", skipped: false });
    expect(readFirstRunHandoff("?setup=1")).toEqual({ step: null, agent: "", skipped: false });
  });

  it("carries the step and the agent", () => {
    expect(readFirstRunHandoff("?setup=1&fr_step=2&fr_agent=codex")).toEqual({
      step: 2,
      agent: "codex",
      skipped: false,
    });
    expect(readFirstRunHandoff("?fr_step=9").step).toBe(3);
  });

  it("drops an agent id that isn't one", () => {
    expect(readFirstRunHandoff("?fr_step=1&fr_agent=%3Cb%3E").agent).toBe("");
  });

  it("carries Skip setup", () => {
    expect(readFirstRunHandoff("?fr_skip=1").skipped).toBe(true);
  });
});

describe("taking it", () => {
  it("takes the parameters out of the address once, and keeps the hand-off for the page", () => {
    const urls: string[] = [];
    const hist = { replaceState: (_d: unknown, _u: string, url?: string) => void urls.push(url ?? "") };
    const loc = { search: "?setup=1&fr_step=2&fr_agent=gemini", pathname: "/", hash: "#x" };
    expect(takeFirstRunHandoff(loc, hist)).toEqual({ step: 2, agent: "gemini", skipped: false });
    expect(urls).toEqual(["/?setup=1#x"]);
    expect(handoffAgent()).toBe("gemini");
    // A second read (a re-render) gets the same, and rewrites nothing.
    expect(takeFirstRunHandoff({ search: "", pathname: "/", hash: "" }, hist).step).toBe(2);
    expect(urls).toHaveLength(1);
  });

  it("leaves an address without one alone", () => {
    const urls: string[] = [];
    takeFirstRunHandoff({ search: "?setup=1", pathname: "/", hash: "" }, { replaceState: () => void urls.push("x") });
    expect(urls).toEqual([]);
    expect(handoffAgent()).toBe("");
  });
});

describe("the gate", () => {
  it("opens on the desktop card's step, saved, or closes as skipped", () => {
    expect(GATE_SRC).toContain("const [handoff] = useState(() => takeFirstRunHandoff());");
    expect(GATE_SRC).toContain('if (handoff.skipped) onClose("skipped");');
    expect(GATE_SRC).toContain("else if (handoff.step && handoff.step > stored) void saveFirstRun({ step: handoff.step });");
    expect(GATE_SRC).toContain("initialStep={Math.max(status.first_run.step, handoff.step ?? 1)}");
    expect(GATE_SRC).toContain('const showing = open && !!status?.first_run && !handoff.skipped;');
    expect(GATE_SRC).toContain("if (!showing || !status?.first_run) return null;");
  });
});
