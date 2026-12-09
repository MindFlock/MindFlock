/** Quiet sessions (lib/quietSession): an agent check of a to-do or a
 * follow-up runs in a session whose row says `quiet: true`. The grid (every
 * layout), the Sky and the rail leave it out; the instance store keeps it
 * (the To-do dialog's Blocking group still lists it when it asks something);
 * every "Open session" door that can reach one un-quiets it first. */

import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ api: vi.fn(), select: vi.fn(), pop: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: mocks.api,
  instApi: (title: string, suffix: string, opts?: unknown) => mocks.api("/api/instances/" + encodeURIComponent(title) + suffix, opts),
}));
vi.mock("../lib/sessionActions", async (orig) => ({
  ...(await orig<typeof import("../lib/sessionActions")>()),
  selectSession: mocks.select,
}));
vi.mock("../lib/errorPop", async (orig) => ({ ...(await orig<typeof import("../lib/errorPop")>()), errorPop: mocks.pop }));

import type { Instance } from "../api/types";
import { isQuiet, openQuietSession, openSession, unquietSession } from "../lib/quietSession";
import { inSky } from "../lib/skyLayout";
import { notePendingCreated, queryClient } from "../state/queries";
import { code } from "./sourceText";

const row = (title: string, extra: Partial<Instance> = {}) => ({ title, status: "running", ...extra }) as Instance;

beforeEach(() => {
  mocks.api.mockReset();
  mocks.select.mockReset();
  mocks.pop.mockReset();
  queryClient.setQueryData<Instance[]>(["instances"], [row("check-deploy", { quiet: true }), row("mine", { quiet: false })]);
});

const cached = (title: string) => (queryClient.getQueryData<Instance[]>(["instances"]) || []).find((r) => r.title === title);

describe("the flag", () => {
  it("isQuiet reads the row's quiet; an older server's row (no field) is loud", () => {
    expect(isQuiet(row("a", { quiet: true }))).toBe(true);
    expect(isQuiet(row("a", { quiet: false }))).toBe(false);
    expect(isQuiet(row("a"))).toBe(false);
    expect(isQuiet(undefined)).toBe(false);
  });

  it("the Sky leaves a quiet session out, like a hidden helper", () => {
    expect(inSky(row("a", { quiet: true }))).toBe(false);
    expect(inSky(row("a", { hidden_by: "verify" }))).toBe(false);
    expect(inSky(row("a", { quiet: false, hidden_by: "" }))).toBe(true);
  });

  it("a quiet create's optimistic row is quiet too (it never flashes into the grid or the rail)", () => {
    const rows = notePendingCreated([], "check-x", { program: "claude", quiet: true }, 1);
    expect(rows).toHaveLength(1);
    expect(rows[0].quiet).toBe(true);
    const loud = notePendingCreated([], "mine", { program: "claude" }, 1);
    expect(loud[0].quiet).toBeUndefined();
  });
});

describe("opening a quiet session", () => {
  it("openQuietSession un-quiets it on the server, then selects it", async () => {
    mocks.api.mockResolvedValue({ ok: true, title: "check-deploy", was_quiet: true });
    expect(await openQuietSession("check-deploy")).toBe(true);
    expect(mocks.api).toHaveBeenCalledWith("/api/instances/check-deploy/unquiet", { method: "POST" });
    expect(mocks.select).toHaveBeenCalledWith("check-deploy");
    // The cached row is loud at once: the pane and the rail row don't wait for a poll.
    expect(cached("check-deploy")?.quiet).toBe(false);
  });

  it("a refused un-quiet opens nothing and says why", async () => {
    mocks.api.mockRejectedValue(new Error("instance not found: check-deploy"));
    expect(await openQuietSession("check-deploy")).toBe(false);
    expect(mocks.select).not.toHaveBeenCalled();
    expect(mocks.pop).toHaveBeenCalledTimes(1);
    expect(cached("check-deploy")?.quiet).toBe(true);
  });

  it("openSession un-quiets a quiet one and just selects an ordinary one", async () => {
    mocks.api.mockResolvedValue({ ok: true });
    openSession("mine");
    expect(mocks.api).not.toHaveBeenCalled();
    expect(mocks.select).toHaveBeenCalledWith("mine");
    openSession("check-deploy");
    await vi.waitFor(() => expect(mocks.select).toHaveBeenCalledWith("check-deploy"));
    expect(mocks.api).toHaveBeenCalledWith("/api/instances/check-deploy/unquiet", { method: "POST" });
  });

  it("unquietSession throws what the route threw", async () => {
    mocks.api.mockRejectedValue(new Error("boom"));
    await expect(unquietSession("check-deploy")).rejects.toThrow("boom");
  });
});

describe("wiring (source pins)", () => {
  it("the grid and the rail leave quiet sessions out; the instance store does not", () => {
    expect(code("components/grid/TerminalGrid.tsx")).toContain("(instances || []).filter((i) => !isVerifySession(i) && !isQuiet(i))");
    expect(code("components/sidebar/Sidebar.tsx")).toContain("instances.filter((i) => !isVerifySession(i) && !isQuiet(i))");
    expect(code("lib/windowName.ts")).toContain("!isVerifySession(i) && !i.quiet");
    // needsYou reads every row: a quiet session asking a question is still Blocking.
    expect(code("lib/needsYou.ts")).not.toContain("quiet");
  });

  it("Blocking's Open session and extensions' focusSession un-quiet first", () => {
    expect(code("components/todo/BlockingRow.tsx")).toContain("openSession(title);");
    expect(code("components/todo/BlockingDetail.tsx")).toContain("openSession(it.title);");
    expect(code("extensions/host.ts")).toContain("select: (t) => openSession(t),");
  });

  it("an un-quiet in another window refreshes the list", () => {
    expect(code("state/queries.ts")).toContain('"session.quiet_changed"');
  });
});
