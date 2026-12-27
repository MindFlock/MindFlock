/** Wave 1.20, N4: the Canvas has no new-session card of its own. + New, its
 * key, the palette, a double-click on empty space and the Session chip open
 * the one New dialog, and the session it starts still lands where the person
 * was looking (dialogs/newSession/landing). */

import { afterEach, describe, expect, it, vi } from "vitest";
import { SOURCES, code, codeFilesWith } from "./sourceText";
import {
  armLanding,
  dropLanding,
  landingCreated,
  landingFailed,
  landingPending,
  registerLandingHost,
  takeLanding,
  type LandingHost,
} from "../components/dialogs/newSession/landing";

const host = (here: { x: number; y: number } | null = { x: 10, y: 20 }) => {
  const h: LandingHost & { calls: unknown[][] } = {
    calls: [],
    here: () => here,
    pending: (l, g) => void h.calls.push(["pending", l, g]),
    created: (l, t, g) => void h.calls.push(["created", l, t, g]),
    failed: (l, g) => void h.calls.push(["failed", l, g]),
  };
  return h;
};

let off: (() => void) | null = null;
afterEach(() => {
  off?.();
  off = null;
  dropLanding();
});

describe("where a session started from New lands", () => {
  it("no Canvas on screen: nowhere in particular (null), even when a spot was armed", () => {
    armLanding({ x: 1, y: 2 });
    expect(takeLanding()).toBeNull();
  });

  it("the Canvas on screen: the middle of its view, or the spot that was armed (a double-click, a drop) — taken once", () => {
    const h = host();
    off = registerLandingHost(h);
    expect(takeLanding()).toEqual({ x: 10, y: 20 });
    armLanding({ x: 300, y: 400 });
    expect(takeLanding()).toEqual({ x: 300, y: 400 });
    // Taken: the next start lands in the middle again.
    expect(takeLanding()).toEqual({ x: 10, y: 20 });
    // The Canvas is mounted but not what the person looks at.
    off();
    off = registerLandingHost(host(null));
    expect(takeLanding()).toBeNull();
  });

  it("tells the Canvas the guessed row, the real title and a refusal; a refusal arms the spot again for the form that comes back", () => {
    const h = host();
    off = registerLandingHost(h);
    const l = takeLanding();
    landingPending(l, "fix-login");
    landingCreated(l, "fix-login-2", "fix-login");
    expect(h.calls).toEqual([
      ["pending", { x: 10, y: 20 }, "fix-login"],
      ["created", { x: 10, y: 20 }, "fix-login-2", "fix-login"],
    ]);
    armLanding({ x: 5, y: 6 });
    const again = takeLanding();
    landingFailed(again, "x");
    expect(h.calls.at(-1)).toEqual(["failed", { x: 5, y: 6 }, "x"]);
    expect(takeLanding()).toEqual({ x: 5, y: 6 });
    // Nothing to land: nothing said.
    landingPending(null, "y");
    landingCreated(null, "y", "y");
    expect(h.calls).toHaveLength(3);
  });

  it("closing New without a start forgets the armed spot", () => {
    off = registerLandingHost(host());
    armLanding({ x: 7, y: 8 });
    dropLanding();
    expect(takeLanding()).toEqual({ x: 10, y: 20 });
  });
});

describe("the Canvas opens the one New dialog", () => {
  const sky = code("components/flights/SkyView.tsx");

  it("the old card and its Then run are gone", () => {
    expect(SOURCES["components/flights/NewSessionBlock.tsx"]).toBeUndefined();
    expect(SOURCES["components/flights/newBlockOptions.tsx"]).toBeUndefined();
    expect(codeFilesWith("NewSessionBlock")).toEqual([]);
    expect(codeFilesWith("Then run")).toEqual([]);
    expect(sky).not.toContain("setNewAt");
  });

  it("New, its key and the palette (newHere), a double-click and a drop (newAtScreen) open New", () => {
    expect(sky).toMatch(/const openNew = \(at\?: LandingSpot\) => \{\s*if \(at\) armLanding\(at\);\s*useUi\.getState\(\)\.openDialogFor\("new-session"\);/);
    expect(sky).toContain("const newHere = () => openNew();");
    expect(sky).toMatch(/const newAtScreen = [\s\S]*?openNew\(\{ x: Math\.round\(at\.x\), y: Math\.round\(at\.y\) \}\);/);
    expect(code("lib/viewMode.ts")).toContain("if (s.view === \"sky\" && !s.narrow && _sky && !s.openDialog) _sky.newHere();");
  });

  it("the create path asks where to land at the press, and New forgets an unused spot when it closes", () => {
    const submit = code("lib/newSessionSubmit.ts");
    const press = submit.indexOf("const landing = takeLanding();");
    expect(press).toBeGreaterThan(submit.indexOf("const guess = startPendingCreate("));
    expect(press).toBeLessThan(submit.indexOf("closeDialog();", press));
    expect(code("components/dialogs/NewSessionDialog.tsx")).toMatch(/useEffect\(\(\) => \{\s*if \(!open\) dropLanding\(\);\s*\}, \[open\]\);/);
  });
});

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
