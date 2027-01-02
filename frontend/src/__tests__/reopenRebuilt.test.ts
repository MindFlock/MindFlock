/** Reopen of a folder that was gone rebuilds it from its branch, and the
 * answer of POST /api/recently-closed/<id>/reopen says so in `rebuilt.words`:
 * that sentence is the toast. An answer without it (the folder was there, or
 * an older server) says "Reopened <name>" as before. */

import { afterEach, describe, expect, it, vi } from "vitest";

const toast = vi.fn();
const api = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn(), confirmPop: vi.fn() }));
vi.mock("../lib/terminals", () => ({ focusTerm: vi.fn(), focusTermAfterJump: vi.fn(), releaseTerms: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
}));

const { reopenFromList } = await import("../lib/sessionActions");

const WORDS = "Rebuilt its folder from branch me/fix-login; the conversation is back";

afterEach(() => {
  toast.mockReset();
  api.mockReset();
});

function answer(reopen: object) {
  api.mockImplementation((url: string) =>
    Promise.resolve(String(url).endsWith("/reopen") ? reopen : String(url).includes("recently-closed") ? [] : {}),
  );
}

describe("Reopen says when it rebuilt the folder", () => {
  it("the server's sentence is the toast", async () => {
    answer({ title: "fix-login", rebuilt: { path: "/w/fix-login", from: "me/fix-login", conversation: "kept", words: WORDS } });
    await reopenFromList({ id: "c1", title: "fix-login" });
    expect(toast).toHaveBeenCalledWith(WORDS);
  });

  it("no rebuilt, or no words in it: Reopened <name>", async () => {
    answer({ title: "fix-login" });
    await reopenFromList({ id: "c1", title: "fix-login" });
    answer({ title: "fix-login", rebuilt: { path: "/w/fix-login" } });
    await reopenFromList({ id: "c1", title: "fix-login" });
    expect(toast.mock.calls.map((c) => c[0])).toEqual(["Reopened fix-login", "Reopened fix-login"]);
  });
});
