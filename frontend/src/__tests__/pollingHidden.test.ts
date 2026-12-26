/** Requests while the window is hidden, and polling from closed panels
 * (SPEC §16; T-122, docs/qa/1.0-performance.md).
 *
 * The measured run counts what a hidden window asks the server for; 1.0
 * asked for two things nobody could see: the port chips' heartbeat (every
 * 10 s) and the Setup chip's re-read (every 30 s). These pins keep the
 * whole-page pollers quiet while hidden and keep the list of queries that
 * do poll in the background short and deliberate. They read the source:
 * cheap, and no timing. */

import { describe, expect, it } from "vitest";
import { code, codeFilesWith } from "./sourceText";

const FILES = codeFilesWith("").filter((p) => !p.startsWith("__tests__/"));

describe("a hidden window asks only for what it needs", () => {
  it("only the reads behind the tab's count, the reminders and the notices poll in the background", () => {
    // Each of these slows to its hidden interval (30 s or more) and serves
    // something a hidden window still shows: the tab title's count, desktop
    // notices, a todo's reminder. A new one needs a reason here.
    const where: Record<string, number> = {};
    for (const f of FILES) {
      const n = (code(f).match(/refetchIntervalInBackground:\s*true/g) || []).length;
      if (n) where[f] = n;
    }
    expect(where).toEqual({ "state/queries.ts": 2, "state/runs.ts": 3 });
  });

  it("each of them polls slower while hidden", () => {
    const runs = code("state/runs.ts");
    for (const m of runs.matchAll(/refetchInterval:([\s\S]*?)refetchIntervalInBackground:\s*true/g)) {
      expect(m[1]).toMatch(/document\.hidden/);
    }
    const q = code("state/queries.ts");
    expect(q).toMatch(/function pollInterval\(\) \{\s*return document\.hidden \? POLL_HIDDEN_MS : POLL_VISIBLE_MS;/);
    for (const m of q.matchAll(/refetchInterval:([\s\S]*?)refetchIntervalInBackground:\s*true/g)) {
      expect(m[1]).toMatch(/document\.hidden|pollInterval/);
    }
  });

  it("the port chips' heartbeat stops while hidden and speaks up on return", () => {
    const s = code("lib/sessionPorts.ts");
    expect(s).toMatch(/if \(!titles\.length \|\| unsupported \|\| hidden\(\)\) return;/);
    expect(s).toMatch(/document\.addEventListener\("visibilitychange", onVisibility\)/);
  });

  it("the Setup chip re-reads only while the window is seen", () => {
    const s = code("components/setup/SetupChip.tsx");
    expect(s).toContain("usePollWhileVisible(() => void refreshSetup(), FINISH_REREAD_MS, shown);");
    expect(s).not.toMatch(/setInterval\(/);
  });

  it("the bar items poll through the visible-only helpers", () => {
    const b = code("state/bars.ts");
    expect(b).toMatch(/refetchInterval: \(\) => \(pageHidden\(\) \? \(false as const\) : every\)/);
    expect(b).toMatch(/refetchIntervalInBackground: false/);
  });
});

describe("a closed panel does not poll", () => {
  it("Settings stays loaded after its first open but renders no screen while closed", () => {
    // Its screens (Devices, Advanced, System logs …) poll while shown; they
    // unmount with the page, so a closed Settings asks for nothing.
    expect(code("components/settings/SettingsPage.tsx")).toMatch(/if \(!open\) return null;/);
    expect(code("components/settings/SettingsSlot.tsx")).toMatch(/if \(!open && !ever\) return null;/);
  });

  it("the Code map's lazy slot mounts the map only once its tab was opened", () => {
    expect(code("components/grid/CodeMapSlot.tsx")).toMatch(/if \(!ever\) return null;/);
  });
});
