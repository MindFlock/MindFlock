/** Judge 5 daily 5: "Open" on a failed-stop card landed on Terminals with
 * the stop's dialog, and Esc left you there: the place in Needs you was
 * lost. Asked from a Needs you card, closing the stop's dialog brings you
 * back to the same card; "Open" on a failed stop opens that dialog. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), instApi: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/sessionActions", () => ({ selectSession: vi.fn() }));

const { useUi } = await import("../state/store");
const { backToCard, openStop, takeStopAsk } = await import("../lib/stopOpen");

describe("a stop opened from a Needs you card", () => {
  beforeEach(() => {
    useUi.setState({ view: "decisions" } as never);
  });

  it("remembers the card, and closing goes back to it", () => {
    const opened = vi.spyOn(useUi.getState(), "openDecisions").mockImplementation(() => {});
    openStop("flaky-ci", "s3", true);
    const ask = takeStopAsk("flaky-ci");
    expect(ask).toMatchObject({ title: "flaky-ci", step: "s3", edit: true, back: "flaky-ci" });
    backToCard(ask!.back);
    expect(opened).toHaveBeenCalledWith({ target: "flaky-ci" });
    opened.mockRestore();
  });

  it("from anywhere else, closing stays where you are", () => {
    useUi.setState({ view: "grid" } as never);
    openStop("flaky-ci", "s3", false);
    expect(takeStopAsk("flaky-ci")?.back).toBeUndefined();
    const opened = vi.spyOn(useUi.getState(), "openDecisions").mockImplementation(() => {});
    backToCard(undefined);
    expect(opened).not.toHaveBeenCalled();
    opened.mockRestore();
  });

  it("from Routes, Terminals comes up for the dialog and Routes comes back after it", () => {
    for (const view of ["routes", "sky"] as const) {
      useUi.setState({ view } as never);
      openStop("flaky-ci", "s3", true);
      expect(useUi.getState().view).toBe("grid");
      const ask = takeStopAsk("flaky-ci");
      expect(ask).toMatchObject({ step: "s3", edit: true });
      backToCard(ask!.back);
      expect(useUi.getState().view).toBe(view);
    }
  });

  it("the line goes back once its dialog closes, and Open on a failed stop opens the stop", () => {
    const line = code("components/flights/useSessionLine.tsx");
    expect(line).toContain("cardBack.current = ask.back ? { id: box.id, back: ask.back } : null;");
    // Only once the dialog it opened has been open: on the render that takes
    // the ask, the dialog is not open yet, and that is no close.
    expect(line).toMatch(/if \(dialog\?\.id === b\.id\) return void \(b\.open = true\);\s*if \(!b\.open\) return;\s*cardBack\.current = null;\s*backToCard\(b\.back\);/);
    expect(code("components/decisions/DecisionsView.tsx")).toContain(
      'if (card.kind === "halted" && !card.device && card.flight?.step_id) return openStop(card.title, card.flight.step_id, false);'
    );
  });
});
