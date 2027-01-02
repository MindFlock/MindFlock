/** N1: a project with no remote has nowhere to push and no pull request to
 * open, so its committed work goes into main here: the Git menu's "Merge into
 * <base> here…" (POST /api/instances/<t>/merge-here, core/merge_here.py).
 *
 *  - offered only for a committed session whose project has no remote
 *    (the row's has_origin false), named by the row's base_branch
 *  - asks first; the press posts once and says the server's words, a
 *    refusal is an error card with the server's words */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Caps, Instance } from "../api/types";

const toast = vi.fn();
const errorPop = vi.fn();
const confirmPop = vi.fn();
const instApi = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({
  errorPop: (...a: unknown[]) => errorPop(...a),
  confirmPop: (...a: unknown[]) => confirmPop(...a),
}));
vi.mock("../lib/terminals", () => ({ focusTerm: vi.fn(), focusTermAfterJump: vi.fn(), releaseTerms: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  instApi: (...a: unknown[]) => instApi(...a),
}));

const { actionCtx } = await import("../lib/sessionActionTable");
const { sessionMenu } = await import("../lib/sessionMenu");
const { mergeHereSession, mergeHereBase } = await import("../lib/sessionActions");
const { queryClient } = await import("../state/queries");

const CAPS: Caps = { git: true, tailscale: true, ticketing: true, github: true };
const row = (o: Partial<Instance> = {}) =>
  ({
    title: "s",
    status: "ready",
    branch: "me/s",
    folder: "/w/s",
    git_repo: true,
    stage: "committed",
    has_origin: false,
    base_branch: "trunk",
    ...o,
  }) as Instance;
const item = (o: Partial<Instance> = {}) => {
  const inst = row(o);
  const m = sessionMenu(inst, actionCtx(inst.title, { inst, caps: CAPS }));
  return [...m.groups.flatMap((g) => g.items), ...m.more].find((i) => i.key === "mergeHere");
};

beforeEach(() => {
  // Any other read (the stage after a merge): an empty answer.
  instApi.mockImplementation(() => Promise.resolve({}));
});

afterEach(() => {
  vi.clearAllMocks();
  queryClient.clear();
});

describe("Merge into <base> here", () => {
  it("is offered for committed work on a project with no remote, named by its base", () => {
    expect(item()?.label).toBe("Merge into trunk here…");
    expect(item({ base_branch: "" })?.label).toBe("Merge into main here…");
    expect(mergeHereBase(undefined)).toBe("main");
  });

  it("is left out where a remote ships it, or nothing is committed to merge", () => {
    expect(item({ has_origin: true })).toBeUndefined();
    expect(item({ stage: "agent" })).toBeUndefined();
    expect(item({ stage: "pr" })).toBeUndefined();
  });

  it("asks first, then posts once and says what the server said", async () => {
    queryClient.setQueryData(["instances"], [row()]);
    await mergeHereSession("s");
    expect(instApi.mock.calls.filter((c) => c[1] === "/merge-here")).toEqual([]);
    expect(confirmPop).toHaveBeenCalledTimes(1);
    const [head, , buttons] = confirmPop.mock.calls[0];
    expect(head).toBe("Merge into trunk here?");
    expect(buttons[0].label).toBe("Merge into trunk");
    instApi.mockResolvedValueOnce({ ok: true, result: "merged", says: "Merged into trunk on this computer" });
    await mergeHereSession("s", true);
    expect(instApi.mock.calls.filter((c) => c[1] === "/merge-here")).toEqual([["s", "/merge-here", { method: "POST" }]]);
    expect(toast).toHaveBeenCalledWith("Merged into trunk on this computer");
  });

  it("a refusal is an error card with the server's words", async () => {
    instApi.mockRejectedValueOnce(new Error("Uncommitted changes in trunk touch the same files: a.txt"));
    await mergeHereSession("s", true);
    expect(errorPop).toHaveBeenCalledWith(
      "Couldn't merge it here",
      expect.stringContaining("Uncommitted changes in trunk touch the same files: a.txt")
    );
    expect(toast).not.toHaveBeenCalled();
  });
});
