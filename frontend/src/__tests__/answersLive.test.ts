/** Your answers takes new rows while it is open (newcomer judge 4, finding
 * 9): a No sent from Needs you did not show until the page was left and
 * opened again. Every answer given here reads the server's record again,
 * at once and a moment later (the server writes it down as it replies),
 * and the server writes it down before it looks at the list again. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const api = vi.fn(async () => ({ ok: true }));
vi.mock("../api/client", () => ({ api, instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));

const { queryClient } = await import("../state/queries");
const { ANSWERS_KEY, ANSWERS_AGAIN_MS, ONE_LIST_KEY, refreshAnswers } = await import("../lib/oneList");
const { logAnswer } = await import("../lib/answerLog");
const History = await import("../components/decisions/History");

describe("Your answers reads its record again after an answer", () => {
  let spy: ReturnType<typeof vi.spyOn>;
  const asked = () => spy.mock.calls.filter((c: unknown[]) => JSON.stringify((c[0] as { queryKey: unknown }).queryKey) === JSON.stringify(ANSWERS_KEY)).length;
  beforeEach(() => {
    vi.useFakeTimers();
    spy = vi.spyOn(queryClient, "invalidateQueries");
  });
  afterEach(() => {
    spy.mockRestore();
    vi.useRealTimers();
  });

  it("at once and once more a moment later", () => {
    refreshAnswers();
    expect(asked()).toBe(1);
    vi.advanceTimersByTime(ANSWERS_AGAIN_MS);
    expect(asked()).toBe(2);
    // The same key the page reads, under the one list's.
    expect(History.ANSWERS_KEY).toBe(ANSWERS_KEY);
    expect(ANSWERS_KEY.slice(0, 2)).toEqual([...ONE_LIST_KEY]);
  });

  it("for an answer given on a card, a tile or a prompt here (logAnswer), and once the server has it", async () => {
    // The browser's record is told to the server only in a page.
    const g = globalThis as Record<string, unknown>;
    const hadWindow = "window" in g;
    if (!hadWindow) g.window = globalThis;
    logAnswer({ title: "release-notes", want: "Ship it?", answer: "No thanks", key: "ask:release-notes:1", from: "deck" });
    expect(asked()).toBeGreaterThanOrEqual(1);
    const before = asked();
    // The browser tells the server; when it answers, the page reads again.
    await vi.runAllTimersAsync();
    expect(api).toHaveBeenCalledWith("/api/decisions/answers", expect.objectContaining({ method: "POST" }));
    expect(asked()).toBeGreaterThan(before);
    if (!hadWindow) delete g.window;
  });

  it("for a server card answered from Needs you or the corner card", () => {
    expect(code("components/decisions/kinds/extraRun.ts")).toMatch(/await api\("\/api\/decisions\/"[^;]*;\s*refreshAnswers\(\);\s*return true;/);
    expect(code("components/decisions/CornerCard.tsx")).toMatch(/toast\(btn\.label[^\n]*\n\s*refreshAnswers\(\);/);
  });
});
