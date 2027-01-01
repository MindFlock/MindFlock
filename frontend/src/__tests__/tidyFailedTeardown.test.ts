/** A cleanup that failed after Close or Delete is listed where a person
 * tidies up (Left over), with what is still there and Try again. */
import { describe, expect, it } from "vitest";
import { leftoverCount, teardownHead, teardownLeft } from "../components/tidy/tidyModel";
import TOPBAR from "../components/TopBar.tsx?raw";
import TODO from "../components/todo/TodoDialog.tsx?raw";
import VIEW from "../components/tidy/TidyView.tsx?raw";
import HOOK from "../components/tidy/useLeftovers.ts?raw";
import QUERIES from "../state/queries.ts?raw";

describe("the failed cleanup's words", () => {
  it("says what the person did and that it is not finished", () => {
    expect(teardownHead({ title: "api", wipe: true })).toBe("“api” was deleted, but not everything was removed");
    expect(teardownHead({ title: "api", wipe: false }, "API work")).toBe("“API work” was closed, but not everything was stopped");
  });

  it("names what is still there, then the reason", () => {
    expect(teardownLeft({ step: "agent", error: "tmux refused", folder: "" })).toBe("Its agent could not be stopped. Reason: tmux refused");
    expect(teardownLeft({ step: "shell", error: "", folder: "" })).toBe("Its terminal could not be stopped.");
    expect(teardownLeft({ step: "state", error: "disk full", folder: "" })).toBe("Some of its saved state could not be cleared. Reason: disk full");
    expect(teardownLeft({ step: "agent", error: "could not remove /w/api: busy", folder: "/w/api" })).toBe(
      "Its folder is still on disk: /w/api. Reason: could not remove /w/api: busy"
    );
  });
});

describe("one number for the tab and the To-do window", () => {
  it("counts the finished sessions and the failed cleanups together", () => {
    const t = { id: "1", title: "a", folder: "", wipe: false, step: "agent", error: "", at: 0 };
    expect(leftoverCount(null)).toBe(0);
    expect(leftoverCount({ count: 2 })).toBe(2);
    expect(leftoverCount({ count: 2, teardowns: [t] })).toBe(3);
    expect(leftoverCount({ count: 0, teardowns: [t, t] })).toBe(2);
  });

  it("is what the To-do window shows (the upper bar's ⋯ was only the narrow bar's fold of it; Needs you → Left over is its door since 1.0)", () => {
    expect(TOPBAR).not.toContain("leftoverCount");
    expect(TODO).toContain("leftoverCount");
  });
});

describe("the Left over view", () => {
  const view = VIEW;
  const hook = HOOK;

  it("lists them with the folders, above the sessions, each with Try again and Dismiss", () => {
    expect(view).toContain("<TeardownRow t={t} />");
    expect(view.indexOf('id="tidy-folders"')).toBeLessThan(view.indexOf("<TeardownRow t={t} />"));
    expect(view.indexOf("<TeardownRow t={t} />")).toBeLessThan(view.indexOf('id="tidy-sessions"'));
    expect(view).toContain("Try again");
    expect(view).toContain("Dismiss");
  });

  it("offers End it on a program a close left running, for that very process (its start time)", () => {
    expect(view).toContain("function LeftRow(");
    expect(view).toContain("End it");
    expect(view).toContain("endLeftRunning(r.pid, r.start)");
    expect(hook).toContain('"/api/left-running/"');
    expect(hook).toContain("json: { start }");
  });

  it("retries and dismisses through the teardown routes, then reads again", () => {
    expect(hook).toMatch(/\/api\/teardowns\/["`]? ?\+? ?encodeURIComponent\(id\) ?\+? ?["`]\/retry/);
    expect(hook).toContain("dismissTeardown");
  });

  it("is refreshed when a cleanup fails while the view is open", () => {
    const q = QUERIES;
    const at = q.indexOf("function onSessionTeardownFailed");
    expect(at).toBeGreaterThan(0);
    expect(q.slice(at, at + 1600)).toContain('["leftovers"]');
  });
});
