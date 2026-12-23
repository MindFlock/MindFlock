/** Pause, Resume and Rename show at the click, and go back when refused. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

const calls: { title: string; path: string; done: (v?: unknown) => void; fail: (e: unknown) => void }[] = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    api: vi.fn(async () => []),
    instApi: vi.fn(
      (title: string, path: string) =>
        new Promise((done, fail) => {
          calls.push({ title, path, done, fail });
        })
    ),
  };
});

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn() }));
vi.mock("../lib/renameFocus", () => ({ focusSpot: () => null, keepFocusAcrossRename: vi.fn(), PANE_TERMINAL: "terminal" }));

import { ApiError } from "../api/client";
import { queryClient, releaseStatus, STATUS_HOLD_MS, withHeldStatus } from "../state/queries";
import { useUi } from "../state/store";
import { pauseSession, resumeSession } from "../lib/sessionActions";
import { renameSession } from "../lib/renameSession";

const row = (title: string, status: string) => ({ title, status }) as Instance;
const cached = () => queryClient.getQueryData<Instance[]>(["instances"]) || [];
const tick = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  calls.length = 0;
  releaseStatus("a");
  queryClient.setQueryData<Instance[]>(["instances"], [row("a", "running"), row("b", "running")]);
  useUi.setState({ aliases: {} });
});

describe("withHeldStatus", () => {
  it("leaves the rows alone when nothing is held", () => {
    const rows = [row("a", "running")];
    expect(withHeldStatus(rows, 0, new Map())).toBe(rows);
  });

  it("keeps the clicked status over a read that has not caught up", () => {
    const held = new Map([["a", { status: "paused", settle: ["paused"], until: 100 }]]);
    const out = withHeldStatus([row("a", "running"), row("b", "running")], 1, held);
    expect(out.map((r) => r.status)).toEqual(["paused", "running"]);
    expect(held.has("a")).toBe(true);
  });

  it("ends the hold with the first read that agrees", () => {
    const held = new Map([["a", { status: "paused", settle: ["paused"], until: 100 }]]);
    const rows = [row("a", "paused")];
    expect(withHeldStatus(rows, 1, held)).toBe(rows);
    expect(held.size).toBe(0);
  });

  it("lapses, so a row is never held for good", () => {
    const held = new Map([["a", { status: "paused", settle: ["paused"], until: 100 }]]);
    const rows = [row("a", "running")];
    expect(withHeldStatus(rows, 101, held)).toBe(rows);
    expect(held.size).toBe(0);
  });

  it("holds for 20 seconds", () => {
    expect(STATUS_HOLD_MS).toBe(20_000);
  });
});

describe("Pause", () => {
  it("says paused before the server has answered", async () => {
    const done = pauseSession("a");
    expect(cached().find((r) => r.title === "a")?.status).toBe("paused");
    expect(calls.map((c) => c.path)).toEqual(["/pause"]);
    calls[0].done({});
    await done;
  });

  it("goes back when the server refuses", async () => {
    const done = pauseSession("a");
    calls[0].fail(new ApiError(409, "not now", null));
    await done;
    // No hold left: a read shows the server's row as it is.
    expect(withHeldStatus([row("a", "running")], Date.now())[0].status).toBe("running");
  });
});

describe("Resume", () => {
  it("leaves paused at the click and settles on the server's status", async () => {
    queryClient.setQueryData<Instance[]>(["instances"], [row("a", "paused")]);
    const done = resumeSession("a");
    await tick();
    expect(cached()[0].status).toBe("loading");
    // A read that still says paused does not put it back…
    expect(withHeldStatus([row("a", "paused")], Date.now())[0].status).toBe("loading");
    calls[0].done({});
    await done;
    // …and the first that says running ends the hold.
    expect(withHeldStatus([row("a", "running")], Date.now())[0].status).toBe("running");
    expect(withHeldStatus([row("a", "paused")], Date.now())[0].status).toBe("paused");
  });

  it("goes back to paused when it could not start", async () => {
    queryClient.setQueryData<Instance[]>(["instances"], [row("a", "paused")]);
    const done = resumeSession("a");
    await tick();
    calls[0].fail(new ApiError(400, "no agent", null));
    await done;
    expect(withHeldStatus([row("a", "paused")], Date.now())[0].status).toBe("paused");
  });
});

describe("Rename", () => {
  it("shows the new name at the click, in this window only", async () => {
    // A real storage to refuse: node 22 has no localStorage of its own (and
    // no Storage class), so without one "never saved" would hold by accident.
    const save = vi.fn();
    vi.stubGlobal("localStorage", { getItem: () => null, setItem: save, removeItem: vi.fn() });
    const done = renameSession("a", "better");
    expect(useUi.getState().aliases.a).toBe("better");
    expect(save.mock.calls.some(([k]) => k === "mf_aliases")).toBe(false);
    expect(calls.map((c) => c.path)).toEqual(["/rename"]); // never POST /api/aliases
    calls[0].done({ title: "better", from: "a" });
    expect(await done).toBe("better");
    // The title is the name now: no label left over either title.
    expect(useUi.getState().aliases).toEqual({});
    vi.unstubAllGlobals();
  });

  it("puts the old name back when the server refuses", async () => {
    const done = renameSession("a", "b");
    expect(useUi.getState().aliases.a).toBe("b");
    calls[0].fail(new ApiError(409, "another session is already named “b”", null));
    expect(await done).toBe("");
    expect(useUi.getState().aliases).toEqual({});
  });

  it("puts an older label back, not nothing", async () => {
    useUi.setState({ aliases: { a: "old label" } });
    const done = renameSession("a", "c");
    calls[0].fail(new ApiError(409, "taken", null));
    await done;
    expect(useUi.getState().aliases).toEqual({ a: "old label" });
  });
});
