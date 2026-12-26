/**
 * "Open Schedule" on the one quiet item for schedules missed while this
 * device was away (backend core/unattended `_report_away`): pressing it opens
 * the Schedule dialog, where each schedule's own Run now is.
 */
import { describe, expect, it, vi } from "vitest";
import type { OutboxWaiting } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
const unattendedAct = vi.fn();
vi.mock("../api/client", () => ({ api: vi.fn(), instApi: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/unattended", async (orig) => ({ ...(await orig<typeof import("../lib/unattended")>()), unattendedAct }));

const { useUi } = await import("../state/store");
const { doWaitAction } = await import("../components/outbox/WaitingRow");

describe("Open Schedule", () => {
  it("opens Incoming › Scheduled and touches no run", async () => {
    const w = { key: "unattended::missed:away:1", kind: "unattended", actions: ["schedule", "dismiss"], unattended: { key: "missed:away:1" } } as unknown as OutboxWaiting;
    expect(useUi.getState().openDialog).not.toBe("intake");
    expect(await doWaitAction("schedule", w, "", "")).toBe(true);
    // The Schedule window retired into the Incoming page's Scheduled tab (T-055).
    expect([useUi.getState().openDialog, useUi.getState().dialogTarget]).toEqual(["intake", "scheduled"]);
    expect(unattendedAct).not.toHaveBeenCalled();
  });
});
