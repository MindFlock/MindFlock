/** The first start (w164): Home's one line on a new install. It says the
 * one thing in the way, worst first, with its one fix beside it; when all is
 * there it says where the agent works and with what, and the box below takes
 * the first sentence. */

import { describe, expect, it } from "vitest";
import HOME_SRC from "../components/home/HomePane.tsx?raw";
import LINE_SRC from "../components/firstrun/StartLine.tsx?raw";
import {
  HOLD_NEEDS,
  commitWords,
  heldWords,
  installedNow,
  sendsHome,
  startNeed,
  startWords,
  type FirstStart,
} from "../components/firstrun/StartLine";

const ready: FirstStart = {
  due: true,
  agent: { name: "claude", label: "Claude Code", state: "ready", install: "" },
  project: { path: "/home/stranger/code/demo-app", name: "demo-app", kept: true, commits: true, files: 0 },
  git: true,
};
const missing = { ...ready, agent: { ...ready.agent!, state: "missing" as const, install: "curl -fsSL https://claude.ai/install.sh | bash" } };

describe("what the line is about", () => {
  it("one thing at a time, worst first: agent, sign-in, git, project, commits", () => {
    expect(startNeed(missing)).toBe("agent");
    expect(startNeed({ ...missing, git: false, project: null })).toBe("agent");
    expect(startNeed({ ...ready, agent: { ...ready.agent!, state: "sign_in" }, project: null })).toBe("sign_in");
    expect(startNeed({ ...ready, git: false, project: null })).toBe("git");
    expect(startNeed({ ...ready, project: null })).toBe("project");
    expect(startNeed({ ...ready, project: { ...ready.project!, commits: false, files: 3 } })).toBe("commits");
    expect(startNeed(ready)).toBe("ready");
  });

  it("says nothing to a returning person (or before the facts are in)", () => {
    expect(startNeed(undefined)).toBeNull();
    expect(startNeed({ due: false })).toBeNull();
  });
});

describe("its words", () => {
  it("are one plain sentence each", () => {
    expect(startWords(missing)).toBe("No coding agent on this computer yet.");
    expect(startWords({ ...ready, agent: { ...ready.agent!, state: "sign_in" } })).toBe(
      "Claude Code is installed. Sign in once and you're set.",
    );
    expect(startWords({ ...ready, project: null })).toBe("No git project found on this computer.");
    expect(startWords({ ...ready, project: { ...ready.project!, commits: false, files: 3 } })).toBe(
      "demo-app has no saved work yet (no commit), so the agent would start from an empty folder.",
    );
    expect(startWords(ready)).toBe("Works in demo-app with Claude Code.");
    // Where it is, when the server says (the desktop walk: "which my-project?").
    expect(startWords({ ...ready, project: { ...ready.project!, shown: "~/my-project" } })).toBe(
      "Works in demo-app (~/my-project) with Claude Code.",
    );
    const deep = "~/work/clients/northwind/2026/quarterly-reports/the-new-dashboard/demo-app";
    const cut = startWords({ ...ready, project: { ...ready.project!, shown: deep } });
    expect(cut).toBe("Works in demo-app (~/work/clients/nort\u2026s/the-new-dashboard/demo-app) with Claude Code.");
    expect(commitWords(1)).toBe("Save its 1 file as the first commit");
    expect(commitWords(3)).toBe("Save its 3 files as the first commit");
    expect(commitWords(0)).toBe("Make a first commit");
  });
});

describe("an install", () => {
  it("worked only when the agent is there afterwards (offline, the installer can exit 0 having done nothing)", () => {
    expect(installedNow(missing)).toBe(false);
    expect(installedNow(ready)).toBe(true);
    expect(installedNow({ due: false })).toBe(true);
    expect(LINE_SRC).toContain('setPhase(installedNow(f) ? "idle" : "failed")');
  });
});

describe("where it lives", () => {
  it("under Home's first-day heading, shown only on a new install", () => {
    expect(HOME_SRC).toContain("<StartLine />");
    expect(LINE_SRC).toContain("config?.onboarded === false");
  });

  it("gives the box the keyboard once all is there, never on a touch screen or from another field", () => {
    expect(LINE_SRC).toContain('if (need !== "ready" || focused.current) return;');
    expect(LINE_SRC).toContain('matchMedia?.("(pointer: coarse)")');
    expect(LINE_SRC).toContain("if (at && at !== document.body) return;");
  });
});

/** A stand-in for the page: Home's field, its box and one button. */
function fakeHome(value: string) {
  const field: Record<string, unknown> = {};
  const box: Record<string, unknown> = { value };
  const send: Record<string, unknown> = {};
  const other: Record<string, unknown> = {};
  field.querySelector = () => box;
  box.closest = (sel: string) => (sel === ".home-field" ? field : null);
  send.closest = (sel: string) => (sel === ".home-field" ? field : sel.includes("btn-primary") ? send : null);
  other.closest = (sel: string) => (sel === ".home-field" ? field : null);
  return { box, send, other };
}

describe("Enter waits while a session could only fail", () => {
  it("holds for no agent, not signed in and no git, never for a project to pick", () => {
    expect([...HOLD_NEEDS].sort()).toEqual(["agent", "git", "sign_in"]);
  });

  it("says the words are kept and the one fix", () => {
    expect(heldWords("agent", "Claude Code")).toBe("Your words are kept. Install Claude Code first, then press Enter again.");
    expect(heldWords("sign_in", "Claude Code")).toBe("Your words are kept. Sign in to Claude Code first, then press Enter again.");
    expect(heldWords("git", "Claude Code")).toBe("Your words are kept. Install Git first, then press Enter again.");
  });

  it("catches Enter in Home's box and its send button, only with words in it", () => {
    const h = fakeHome("add a /health endpoint");
    expect(sendsHome({ type: "keydown", target: h.box as never, key: "Enter" })).toBe(true);
    expect(sendsHome({ type: "keydown", target: h.box as never, key: "Enter", shiftKey: true })).toBe(false);
    expect(sendsHome({ type: "keydown", target: h.box as never, key: "Enter", isComposing: true })).toBe(false);
    expect(sendsHome({ type: "keydown", target: h.box as never, key: "a" })).toBe(false);
    expect(sendsHome({ type: "click", target: h.send as never })).toBe(true);
    expect(sendsHome({ type: "click", target: h.other as never })).toBe(false);
    const empty = fakeHome("   ");
    expect(sendsHome({ type: "keydown", target: empty.box as never, key: "Enter" })).toBe(false);
    expect(sendsHome({ type: "keydown", target: null, key: "Enter" })).toBe(false);
  });

  it("is caught before the page's own handlers, on the line's own listener", () => {
    expect(LINE_SRC).toMatch(/addEventListener\("keydown", stop, true\)/);
    expect(LINE_SRC).toMatch(/data-held=/);
  });
});
