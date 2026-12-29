/** A session just woken says Starting until its agent is up. A read taken
 * while it starts put "Asleep, Wake it now" back, and it had to be woken a
 * second time. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

const instApi = vi.fn();
vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(() => Promise.resolve([])), instApi: (...a: unknown[]) => instApi(...a) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { WAKE_HOLD_MS, WAKE_SETTLE_MS, holdWake, queryClient, releaseWake, wakeAnswered, withWaking } = await import("../state/queries");
const { wakeSession } = await import("../lib/wake");

const NOW = 1_800_000_000_000;
const row = (o: Partial<Instance> = {}) =>
  ({ title: "a", status: "running", activity: "offline", sleeping: { since: 100, reason: "memory", freed_mb: 0 }, ...o }) as unknown as Instance;
const shown = (r: Instance, now = NOW) => withWaking([r], now)[0];

beforeEach(() => {
  releaseWake("a");
  instApi.mockReset();
  queryClient.setQueryData(["instances"], [row()]);
});

describe("a session being woken", () => {
  it("keeps saying Starting over a read that still has it asleep or offline", () => {
    holdWake("a", 100, NOW);
    expect(shown(row())).toMatchObject({ sleeping: null, status: "loading" });
    expect(shown(row({ sleeping: null }))).toMatchObject({ status: "loading" });
  });
  it("shows the real row once the agent is up, and from then on", () => {
    holdWake("a", 100, NOW);
    expect(shown(row({ sleeping: null, activity: "idle" }))).toMatchObject({ status: "running", activity: "idle" });
    expect(shown(row())).toMatchObject({ status: "running" });
  });
  it("shows it asleep when it really fell asleep again, or when the wake never took", () => {
    holdWake("a", 100, NOW);
    expect(shown(row({ sleeping: { since: 200, reason: "memory", freed_mb: 0 } })).sleeping).toBeTruthy();
    holdWake("a", 100, NOW);
    wakeAnswered("a", NOW);
    expect(shown(row(), NOW + WAKE_SETTLE_MS + 1).sleeping).toBeTruthy();
    holdWake("a", 100, NOW);
    expect(shown(row(), NOW + WAKE_HOLD_MS + 1).sleeping).toBeTruthy();
  });
  it("never hides an agent that could not start", () => {
    holdWake("a", 100, NOW);
    expect(shown(row({ sleeping: null, start_failed: { error: "x" } } as never)).status).toBe("running");
  });
  it("the click holds until the server answers; a refused wake puts Asleep back", async () => {
    let fail: (e: Error) => void = () => {};
    instApi.mockReturnValue(new Promise((_r, j) => (fail = j)));
    const p = wakeSession("a");
    await Promise.resolve();
    expect(withWaking([row()], Date.now())[0]).toMatchObject({ sleeping: null, status: "loading" });
    fail(new Error("no"));
    expect(await p).toBe(false);
    expect(withWaking([row()], Date.now())[0].sleeping).toBeTruthy();
    expect(queryClient.getQueryData<Instance[]>(["instances"])?.[0]).toMatchObject({ status: "running", sleeping: { since: 100 } });
  });
});
