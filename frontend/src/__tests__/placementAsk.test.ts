import { beforeEach, describe, expect, it, vi } from "vitest";

const toasts: { msg: string; opts?: { action?: { label: string; onClick(): void } } }[] = [];
vi.mock("../lib/toast", () => ({
  toast: (msg: string, opts?: { action?: { label: string; onClick(): void } }) => {
    toasts.push({ msg, opts });
  },
}));

import { ApiError } from "../api/client";
import type { Instance } from "../api/types";
import { arrivingLine, cancelArrival, movableLine, moveWithAsk, placementApi } from "../lib/placement";
import { code } from "./sourceText";

const ASK = "Couldn't check whether its prompt box holds text you typed and did not send for build. Move it anyway?";

beforeEach(() => {
  toasts.length = 0;
});

describe("Accept a proposal / Move it back: what couldn't be checked is asked", () => {
  it("puts the server's question up with Move anyway, which runs it again with uncheckedOk", async () => {
    const calls: boolean[] = [];
    const run = (ok: boolean) => {
      calls.push(ok);
      return ok ? Promise.resolve({}) : Promise.reject(new ApiError(409, ASK, { code: "unchecked", ask: true, error: ASK }));
    };
    await moveWithAsk(run, "Moving build…", "Couldn't move it: ");
    expect(calls).toEqual([false]);
    expect(toasts[0].msg).toBe(ASK);
    expect(toasts[0].opts?.action?.label).toBe("Move anyway");
    toasts[0].opts?.action?.onClick();
    await Promise.resolve();
    await Promise.resolve();
    expect(calls).toEqual([false, true]);
    expect(toasts[toasts.length - 1].msg).toBe("Moving build…");
  });

  it("any other failure is said, with no Move anyway", async () => {
    await moveWithAsk(() => Promise.reject(new ApiError(409, "fenced", { code: "fenced", error: "fenced" })), "ok", "Couldn't move it: ");
    expect(toasts).toHaveLength(1);
    expect(toasts[0].msg.startsWith("Couldn't move it: ")).toBe(true);
    expect(toasts[0].opts?.action).toBeUndefined();
  });
});

describe("Cancel move: a session arriving here", () => {
  it("says where it comes from while it is held, and nothing otherwise", () => {
    const a = arrivingLine({ handoff: { receiving: true, from: "mac-mini", since: 1 } } as Partial<Instance>);
    expect(a?.text).toBe("arriving from mac-mini");
    expect(a?.title).toContain("the original may still be running on mac-mini");
    expect(arrivingLine({ handoff: null } as Partial<Instance>)).toBeNull();
    expect(arrivingLine(undefined)).toBeNull();
    expect(arrivingLine({ handoff: { receiving: true, from: "mac-mini", since: 1 } } as Partial<Instance>)?.closing).toBe(false);
  });

  it("while the sender closes the original: no Cancel move, \"closing…\" instead", () => {
    const a = arrivingLine({ handoff: { receiving: true, from: "mac-mini", since: 1, closing: true } } as Partial<Instance>);
    expect(a?.closing).toBe(true);
    expect(a?.title).toContain("Too late to cancel");
    // Both surfaces swap the button for the word.
    for (const f of ["components/sidebar/SidebarRow.tsx", "components/grid/Pane.tsx"]) {
      const src = code(f);
      const at = src.indexOf(".closing ? (");
      expect(at, f).toBeGreaterThan(0);
      const after = src.slice(at, at + 200);
      expect(after, f).toContain("closing…");
      expect(after.indexOf("closing…"), f).toBeLessThan(after.indexOf("<button"));
    }
  });

  it("a cancel refused because it is closing says the server's words", async () => {
    const spy = vi
      .spyOn(placementApi, "cancelArrival")
      .mockRejectedValueOnce(new ApiError(409, "conflict", { code: "closing", error: "mac-mini is already closing the original." }));
    await cancelArrival("build");
    expect(toasts.at(-1)?.msg).toBe("mac-mini is already closing the original.");
    spy.mockRejectedValueOnce(new ApiError(500, "boom", null));
    await cancelArrival("build");
    expect(toasts.at(-1)?.msg.startsWith("Couldn't cancel the move: ")).toBe(true);
    spy.mockRestore();
  });
});

describe("Settings → Placement: which agents move by themselves", () => {
  it("names the ones whose box can be read, and says every other moves only by hand", () => {
    const m = movableLine({ by_itself: ["aider", "claude", "goose"], by_hand: ["codex", "cline"] }, (n) => n.toUpperCase());
    expect(m?.text).toBe(
      "Sessions of AIDER, CLAUDE and GOOSE can move by themselves. Every other agent moves only by hand: MindFlock can't read its prompt box, so a move asks you first (Move anyway)."
    );
    expect(m?.title).toBe("Only by hand: CODEX and CLINE");
    expect(movableLine(null)).toBeNull();
  });
});
