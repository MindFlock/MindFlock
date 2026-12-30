/** Walk F14: two agents' messages waited behind words the person had left in
 * the box. Waiting was right (nothing was typed into the words; both arrived
 * after the person sent them), but nothing on the tile said two messages
 * waited. The row's queue summary now carries `mail_held` (backend
 * core/queue_driver.py) and the tile's idle line says it, with what lets
 * them in. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { tileStatus, heldLine, IDLE_LINE } = await import("../lib/tileState");
const { deriveSessionState } = await import("../lib/sessionState");

const AT = 1_800_000_000;
const row = (held: number | undefined, over: Partial<Instance> = {}): Partial<Instance> => ({
  title: "count-py",
  status: "running" as Instance["status"],
  activity: "idle",
  activity_since: AT - 60,
  queue: { pending: 0, enabled: true, loop: false, wait_for_limit: true, limited_until: 0, ...(held ? { mail_held: held } : {}) },
  ...over,
});
const pane = (inst: Partial<Instance>) =>
  tileStatus(inst, deriveSessionState(inst, { activity: String(inst.activity || "idle"), focused: null, now: AT * 1000 }), {
    now: AT * 1000,
  });

describe("messages held behind unsent words show on the tile", () => {
  it("says how many wait and what lets them in", () => {
    const t = pane(row(2));
    expect(t.sentence).toBe("Idle. 2 messages wait until you send what you typed");
    expect(t.icon).toBe("st-idle");
    expect(t.tip).toContain("after the words in its box are sent or cleared");
    expect(pane(row(1)).sentence).toBe("Idle. 1 message waits until you send what you typed");
    expect(heldLine(3)).toBe("3 messages wait until you send what you typed");
  });

  it("is the plain idle line when none wait", () => {
    expect(pane(row(undefined)).sentence).toBe(IDLE_LINE);
    expect(pane(row(0)).sentence).toBe(IDLE_LINE);
  });

  it("never outranks a working agent or a tile that needs you", () => {
    expect(pane(row(2, { activity: "working" })).sentence).not.toContain("wait until you send");
    const review = pane(row(2, { ready_to_check: { card: "chk_1", since: AT - 30 } } as Partial<Instance>));
    expect(review.sentence).toBe("Done. Look over its work");
    expect(review.needsYou).toBe(true);
  });
});
