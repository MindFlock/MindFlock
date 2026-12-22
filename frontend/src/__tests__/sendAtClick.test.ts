/** A sent prompt's row says "Working" at the click, and never past the truth. */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

const calls: { path: string; done: (v?: unknown) => void; fail: (e: unknown) => void }[] = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return {
    ...real,
    api: vi.fn(
      (path: string) =>
        new Promise((done, fail) => {
          calls.push({ path, done, fail });
        })
    ),
  };
});
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { holdWorking, queryClient, releaseWorking, SEND_HOLD_MS, withHeldWorking } from "../state/queries";
import { sendPrompt } from "../lib/sendPrompt";

const row = (title: string, activity: string, since = 10, status = "running") => ({ title, activity, activity_since: since, status }) as unknown as Instance;
const cached = () => queryClient.getQueryData<Instance[]>(["instances"]) || [];
const of = (t: string) => cached().find((r) => r.title === t)!;
const tick = () => new Promise((r) => setTimeout(r, 0));

beforeEach(() => {
  calls.length = 0;
  releaseWorking("a");
  queryClient.setQueryData<Instance[]>(["instances"], [row("a", "idle"), row("b", "working"), row("p", "idle", 10, "paused")]);
});

describe("withHeldWorking", () => {
  it("returns the rows as they are when nothing is held", () => {
    const rows = [row("a", "idle")];
    expect(withHeldWorking(rows, 0, new Map())).toBe(rows);
  });

  it("holds working over a read that still shows the reading the click saw", () => {
    const held = new Map([["a", { since: 10, until: 100 }]]);
    const out = withHeldWorking([row("a", "idle"), row("b", "idle")], 1, held);
    expect(out.map((r) => r.activity)).toEqual(["working", "idle"]);
    expect(held.has("a")).toBe(true);
  });

  it("lets go at the first read that differs: working, asking, or a turn that already ended", () => {
    for (const fresh of [row("a", "working"), row("a", "clarify"), row("a", "idle", 11), row("a", "idle", 10, "paused")]) {
      const held = new Map([["a", { since: 10, until: 100 }]]);
      const rows = [fresh];
      expect(withHeldWorking(rows, 1, held)).toBe(rows);
      expect(held.size).toBe(0);
    }
  });

  it("lapses, so a send the agent never took does not read working for long", () => {
    const held = new Map([["a", { since: 10, until: 100 }]]);
    const rows = [row("a", "idle")];
    expect(withHeldWorking(rows, 101, held)).toBe(rows);
    expect(held.size).toBe(0);
    expect(SEND_HOLD_MS).toBeLessThanOrEqual(5000);
  });
});

describe("holdWorking", () => {
  it("patches an idle, running row and leaves every other row alone", () => {
    holdWorking("a");
    holdWorking("b");
    holdWorking("p");
    holdWorking("nobody");
    expect(of("a").activity).toBe("working");
    expect(of("b").activity).toBe("working");
    expect(of("p").activity).toBe("idle"); // paused: the send is refused
  });
});

describe("sendPrompt", () => {
  it("says working before the server answers", async () => {
    const sent = sendPrompt("a", "go");
    expect(of("a").activity).toBe("working");
    calls[0].done({ sent: true, submitted: true });
    expect(await sent).toBe(true);
    expect(of("a").activity).toBe("working");
  });

  it("stops holding when the send is refused", async () => {
    const sent = sendPrompt("a", "go");
    calls[0].fail(new Error("no"));
    await sent;
    await tick();
    // The next read is the server's row, not the click's.
    expect(withHeldWorking([row("a", "idle")], Date.now())[0].activity).toBe("idle");
  });

  it("stops holding when the prompt was queued instead", async () => {
    const sent = sendPrompt("a", "go");
    calls[0].done({ sent: false, queued: true });
    await sent;
    expect(withHeldWorking([row("a", "idle")], Date.now())[0].activity).toBe("idle");
  });
});

describe("the chip follows the hold", () => {
  it("shows working at the click, not a read later", async () => {
    const { effectiveActivity, forceActivity } = await import("../lib/sessionState");
    forceActivity("a", "idle");
    holdWorking("a");
    expect(effectiveActivity(of("a"))).toBe("working");
    releaseWorking("a");
  });

  it("a hold that ends hands the chip back to the row's own reading at once", () => {
    const shown: Array<[string, string]> = [];
    const show = (t: string, a: string) => shown.push([t, a]);
    // lapsed with the row still idle: the agent never took it
    let held = new Map([["a", { since: 10, until: 100 }]]);
    withHeldWorking([row("a", "idle")], 101, held, show);
    // the row moved on: a turn that began and ended between two reads
    held = new Map([["a", { since: 10, until: 100 }]]);
    withHeldWorking([row("a", "idle", 11)], 1, held, show);
    held = new Map([["a", { since: 10, until: 100 }]]);
    withHeldWorking([row("a", "clarify")], 1, held, show);
    expect(shown).toEqual([["a", "idle"], ["a", "idle"], ["a", "clarify"]]);
    // still held: nothing is handed back
    shown.length = 0;
    held = new Map([["a", { since: 10, until: 100 }]]);
    withHeldWorking([row("a", "idle")], 1, held, show);
    expect(shown).toEqual([]);
  });

  it("a failed send puts the chip back", async () => {
    const { effectiveActivity } = await import("../lib/sessionState");
    holdWorking("a");
    queryClient.setQueryData<Instance[]>(["instances"], [row("a", "idle")]);
    releaseWorking("a");
    expect(effectiveActivity(of("a"))).toBe("idle");
  });
});
