/** Closing a session feels instant.
 *
 *  - Close: the row leaves the list, its terminal pane is released and the
 *    Undo toast is up at the click — before the request has been answered
 *  - a poll that lands during the request does not bring the row back
 *  - a close that fails puts the row back (and the focus it had), takes the
 *    toast down again and says so in plain words
 *  - Undo (the toast's button, Ctrl+Shift+T) waits for the close to land
 *  - Delete, once confirmed, takes the row out at the click too, but says
 *    "Deleted" only once the server took it: a 409 (a folder in use, programs
 *    still running) puts the row back and asks or hands it to the menu that
 *    asked, with no toast before it
 *  - the bulk bar ends everything with ONE request (`POST /api/instances/end`)
 *  - keyboard close (Ctrl+W) and "delete missing" go through the same code
 *  - `session.teardown_failed` raises a card that can try again */

/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import BAR from "../components/sidebar/SelectionBar.tsx?raw";
import KEYMAP from "../lib/keymap.ts?raw";
import TABLE from "../lib/sessionActionTable.ts?raw";
import MOBILE from "../../../backend/web/static/mobile.js?raw";
/** The selection bar's Close (closeMany), alone. */
const BULK = BAR.slice(BAR.indexOf("export async function closeMany("), BAR.indexOf("// ---- the bar ----"));

const toast = vi.fn();
const retractToast = vi.fn();
const errorPop = vi.fn();
const confirmPop = vi.fn();
const releaseTerms = vi.fn();
const instApi = vi.fn();
const api = vi.fn();
vi.mock("../lib/toast", () => ({
  toast: (...a: unknown[]) => toast(...a),
  retractToast: (...a: unknown[]) => retractToast(...a),
}));
vi.mock("../lib/errorPop", () => ({
  errorPop: (...a: unknown[]) => errorPop(...a),
  confirmPop: (...a: unknown[]) => confirmPop(...a),
}));
vi.mock("../lib/terminals", () => ({ focusTerm: vi.fn(), releaseTerms: (...a: unknown[]) => releaseTerms(...a) }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  instApi: (...a: unknown[]) => instApi(...a),
  api: (...a: unknown[]) => api(...a),
}));

const { QueryObserver } = await import("@tanstack/react-query");
const { ApiError } = await import("../api/client");
const { closeSession, deleteSession, cleanupMissing, endMany, undoLastClose, closeFailedText, deletedToastText } =
  await import("../lib/sessionActions");
const {
  ENDING_TTL_MS,
  clearEnding,
  isEnding,
  markEnding,
  onSessionTeardownFailed,
  queryClient,
  teardownFailedText,
  teardownFailedTitle,
  withoutEnding,
} = await import("../state/queries");
const { useUi } = await import("../state/store");

(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

const row = (title: string, o: Partial<Instance> = {}) =>
  ({ title, status: "ready", branch: "me/" + title, path: "/w/" + title, folder: "/w/" + title, ...o }) as Instance;
const titles = () => (queryClient.getQueryData<Instance[]>(["instances"]) || []).map((r) => r.title);

/** A promise the test settles by hand: the request that is "on its way". */
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => ((resolve = res), (reject = rej)));
  return { promise, resolve, reject };
}
const tick = () => new Promise((r) => setTimeout(r, 0));

/** What the server lists. The observer below is the page's poll: its reads go
 * through the same filter the real `useInstances` applies. */
let server: Instance[] = [];
let stopPolling = () => {};
let poll: () => Promise<unknown> = async () => undefined;

beforeEach(() => {
  server = [row("a"), row("b"), row("c")];
  queryClient.setQueryData(["instances"], server.slice());
  const obs = new QueryObserver<Instance[]>(queryClient, {
    queryKey: ["instances"],
    queryFn: async () => withoutEnding(server.slice(), Date.now()),
    staleTime: Infinity,
  });
  stopPolling = obs.subscribe(() => {});
  poll = () => obs.refetch();
  useUi.setState({ focused: null, hidden: new Set(), ending: {} });
});
afterEach(() => {
  stopPolling();
  for (const t of ["a", "b", "c"]) clearEnding(t);
  queryClient.clear();
  vi.clearAllMocks();
});

describe("Delete keeps a branch whose commits are nowhere else (judge 10 daily 5)", () => {
  // What GET /api/delete-check answers for a branch with 2 unmerged commits.
  const check = { sessions: [{ title: "a", branch: "me/a", commits: 2 }], commits: 2 };

  it("the question says the number, and the box says what ticking it loses", async () => {
    const { deleteConfirmText, deleteManyConfirmText } = await import("../lib/sessionActions");
    const { boxLabel, keptBranchText } = await import("../lib/deleteCheck");
    expect(deleteConfirmText({ branch: "me/a" }, check.sessions[0])).toBe(
      "Ends the session and puts its folder in Left over, uncommitted changes and all; Reopen brings it all back. Its branch “me/a” has 2 commits that are not merged or pushed, so it stays unless you tick the box."
    );
    expect(boxLabel(check.sessions)).toBe("Also delete its branch (2 commits are nowhere else)");
    expect(keptBranchText(check.sessions, false)).toBe("its branch stays (2 commits are nowhere else)");
    expect(keptBranchText(check.sessions, true)).toBe("");
    // Not known yet: it never promises the branch goes.
    expect(deleteConfirmText({ branch: "me/a" }, "checking")).toBe(
      "Ends the session and puts its folder in Left over, uncommitted changes and all; Reopen brings it all back. Its branch “me/a” goes too, unless it has commits that are not merged or pushed; its commits stay in the repository either way."
    );
    const two = [check.sessions[0], { title: "b", branch: "me/b", commits: 3 }];
    expect(deleteManyConfirmText([{}, {}], two)).toBe(
      "Ends these sessions and puts their folders in Left over, uncommitted changes and all; Reopen brings each back. 2 of their branches have 5 commits that are not merged or pushed, so they stay unless you tick the box."
    );
    expect(boxLabel(two, true)).toBe("Also delete those 2 branches (5 commits are nowhere else)");
    expect(boxLabel([{ title: "a", branch: "me/a", commits: 1 }])).toBe("Also delete its branch (1 commit is nowhere else)");
  });

  it("the check is read from the server for local sessions only", async () => {
    const { fetchDeleteCheck } = await import("../lib/deleteCheck");
    api.mockResolvedValueOnce(check);
    expect(await fetchDeleteCheck(["a", "mini::x"])).toEqual(check);
    expect(api).toHaveBeenCalledWith("/api/delete-check?titles=a");
    api.mockRejectedValueOnce(new ApiError(500, "boom", null));
    expect(await fetchDeleteCheck(["a"])).toBeNull();
  });

  it("without the tick the Delete says the branch stays and sends no word; with it, delete_branch", async () => {
    instApi.mockResolvedValue({ ok: true, wiped: true });
    await deleteSession("a", true, { deleteBranch: false, risks: check.sessions });
    expect(instApi).toHaveBeenLastCalledWith("a", "/cleanup", { method: "POST" });
    expect(toast).toHaveBeenCalledWith("Deleted a: its folder is in Left over; its branch stays (2 commits are nowhere else)", expect.objectContaining({ action: expect.objectContaining({ label: "Open Left over" }) }));
    server = [row("b"), row("c")];
    await deleteSession("b", true, { deleteBranch: true, risks: [{ title: "b", branch: "me/b", commits: 1 }] });
    expect(instApi).toHaveBeenLastCalledWith("b", "/cleanup", { method: "POST", json: { delete_branch: true } });
    expect(toast).toHaveBeenCalledWith("Deleted b: its folder is in Left over", expect.objectContaining({ action: expect.objectContaining({ label: "Open Left over" }) }));
  });

  it("the bulk Delete carries the word only when it was ticked", async () => {
    api.mockResolvedValue({ ended: [{ title: "a" }, { title: "b" }], in_use: {}, failed: {} });
    await endMany("delete", ["a", "b"]);
    expect(api).toHaveBeenLastCalledWith("/api/instances/end", { json: { titles: ["a", "b"], wipe: true, scrub: true } });
    await endMany("delete", ["a", "b"], true);
    expect(api).toHaveBeenLastCalledWith("/api/instances/end", { json: { titles: ["a", "b"], wipe: true, scrub: true, delete_branch: true } });
  });

  it("the phone asks the same check and sends the word only with the tick", () => {
    expect(MOBILE).toContain('fetch("/api/delete-check?titles=" + encodeURIComponent(title))');
    expect(MOBILE).toContain('" Also delete its branch (" + nowhereElse(risk.commits) + ")"');
    expect(MOBILE).toContain('postFor(title, "cleanup", dropBranch ? { delete_branch: true } : {})');
  });
});

describe("Close", () => {
  it("takes the row out, releases its pane and shows Undo before the server answers", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    useUi.setState({ focused: "a" });
    const closing = closeSession("a");
    // Nothing has been answered yet.
    expect(instApi).toHaveBeenCalledWith("a", "/close", { method: "POST" });
    expect(titles()).toEqual(["b", "c"]);
    expect(releaseTerms).toHaveBeenCalledWith("a");
    expect(useUi.getState().focused).toBeNull();
    expect(toast).toHaveBeenCalledTimes(1);
    expect(toast.mock.calls[0][0]).toBe("Closed “a”");
    expect(toast.mock.calls[0][1].action.label).toBe("Undo");
    req.resolve({ ok: true, title: "a", wiped: false, children: [] });
    server = [row("b"), row("c")];
    await closing;
    expect(titles()).toEqual(["b", "c"]);
    expect(isEnding("a")).toBe(false);
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("a poll that lands during the request does not bring the row back", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    const closing = closeSession("a");
    // The server has not heard of the close yet: it still lists the session.
    await poll();
    expect(titles()).toEqual(["b", "c"]);
    await poll();
    expect(titles()).toEqual(["b", "c"]);
    req.resolve({ ok: true });
    server = [row("b"), row("c")];
    await closing;
    expect(titles()).toEqual(["b", "c"]);
  });

  it("says how many workers kept running, once the server has said so", async () => {
    instApi.mockResolvedValueOnce({ ok: true, children: ["w1", "w2"] });
    server = [row("b"), row("c")];
    await closeSession("a");
    expect(toast.mock.calls.map((c) => c[0])).toEqual(["Closed “a”", "2 worker sessions kept running"]);
  });

  it("a failed close puts the row and its focus back, and says so plainly", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    useUi.setState({ focused: "a", hidden: new Set(["a"]) });
    const closing = closeSession("a");
    expect(titles()).toEqual(["b", "c"]);
    req.reject(new ApiError(500, "The server could not save.", null));
    await closing;
    expect(titles()).toEqual(["a", "b", "c"]);
    expect(isEnding("a")).toBe(false);
    expect(useUi.getState().focused).toBe("a");
    expect(useUi.getState().hidden.has("a")).toBe(true);
    // The "Closed" toast is taken back; a card says what happened.
    expect(retractToast).toHaveBeenCalledWith("Closed “a”");
    expect(errorPop).toHaveBeenCalledWith("Close failed", "“a” is still open: The server could not save.");
    // And it is not on the Ctrl+Shift+T stack: Undo falls through to the
    // newest entry, never to "a".
    api.mockResolvedValueOnce([]);
    await undoLastClose();
    expect(toast).toHaveBeenLastCalledWith("Nothing to reopen", { icon: "st-idle" });
  });

  it("does not hand the focus back when something else took it meanwhile", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    useUi.setState({ focused: "a" });
    const closing = closeSession("a");
    useUi.getState().setFocused("b");
    req.reject(new ApiError(500, "no", null));
    await closing;
    expect(useUi.getState().focused).toBe("b");
  });

  it("a session that was already gone is not said to be still open", () => {
    expect(closeFailedText(new ApiError(404, "That session is already gone.", null), "a")).toBe(
      "That session is already gone."
    );
  });

  it("a second click while the first is on its way sends nothing", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    const first = closeSession("a");
    await closeSession("a");
    expect(instApi).toHaveBeenCalledTimes(1);
    req.resolve({ ok: true });
    await first;
  });

  it("Undo waits for the close to land, then reopens that session", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    const closing = closeSession("a");
    api.mockImplementation(async (path: string) => {
      if (path === "/api/recently-closed") return [{ id: "a-1", title: "a", closed_at: 5, exists: true }];
      server = [row("a"), row("b"), row("c")]; // the reopen: it is listed again
      return row("a", { status: "loading" });
    });
    // Pressed at once, while the close is still on its way.
    toast.mock.calls[0][1].action.onClick();
    await tick();
    expect(api).not.toHaveBeenCalled();
    req.resolve({ ok: true });
    server = [row("b"), row("c")];
    await closing;
    await vi.waitFor(() => expect(api).toHaveBeenCalledWith("/api/recently-closed/a-1/reopen", { method: "POST" }));
    expect(api.mock.calls[0][0]).toBe("/api/recently-closed");
    // The reopened row is not filtered out as "ending".
    await vi.waitFor(() => expect(titles()).toContain("a"));
    expect(isEnding("a")).toBe(false);
    api.mockReset();
  });
});

describe("Close on a session that waits for a slot (judge 6 daily 5)", () => {
  it("removes it, says it never started, and its Undo puts it back in the queue", async () => {
    instApi.mockResolvedValueOnce({ ok: true, title: "a", wiped: false, children: [], waiting: true });
    server = [row("b"), row("c")];
    await closeSession("a");
    expect(titles()).toEqual(["b", "c"]);
    expect(retractToast).toHaveBeenCalledWith("Closed “a”");
    expect(errorPop).not.toHaveBeenCalled();
    const last = toast.mock.calls[toast.mock.calls.length - 1];
    expect(last[0]).toBe("Closed a before it started");
    expect(last[1].action.label).toBe("Undo");
    api.mockResolvedValueOnce({ title: "a", position: 1 });
    last[1].action.onClick();
    await tick();
    expect(api).toHaveBeenCalledWith("/api/launch-gate/a/put-back", { method: "POST" });
    // Not on the Ctrl+Shift+T stack: nothing of it is in Recently closed.
    api.mockResolvedValueOnce([]);
    await undoLastClose();
    expect(toast).toHaveBeenLastCalledWith("Nothing to reopen", { icon: "st-idle" });
  });

  it("the bulk end says which ones were waiting", async () => {
    api.mockResolvedValueOnce({ ok: true, ended: [{ title: "a", wiped: false, children: [], waiting: true }, { title: "b", wiped: false, children: [] }], in_use: {}, failed: {} });
    const res = await endMany("close", ["a", "b"]);
    expect(res).toEqual({ done: ["a", "b"], kept: 0, inUse: [], failed: [], waited: ["a"] });
  });

  it("the selection bar's Undo puts a waiting one back and reopens the rest", () => {
    expect(BULK).toContain("waited = new Set(res.waited || []);");
    expect(BULK).toContain("reopenClosed(closed.filter((t) => !waited.has(t)));");
    expect(BULK).toContain("for (const t of closed) if (waited.has(t)) void putBackWaiting(t);");
  });
});

describe("the ending filter", () => {
  it("keeps a row being made under an ended name (a reopen)", () => {
    const since = new Map([["a", 1000]]);
    const pending = { ...row("a"), pending_create: true } as unknown as Instance;
    expect(withoutEnding([row("a"), row("b")], 1001, since).map((r) => r.title)).toEqual(["b"]);
    expect(withoutEnding([pending, row("b")], 1001, since)).toEqual([pending, row("b")]);
  });

  it("returns the same array when nothing is ending", () => {
    const rows = [row("a")];
    expect(withoutEnding(rows, 5, new Map())).toBe(rows);
    expect(withoutEnding(rows, 5, new Map([["zzz", 1]]))).toBe(rows);
  });

  it("lapses: a row is never hidden for good by a request that never came back", () => {
    const since = new Map([["a", 1000]]);
    expect(withoutEnding([row("a")], 1000 + ENDING_TTL_MS + 1, since).map((r) => r.title)).toEqual(["a"]);
    expect(since.size).toBe(0);
  });

  it("markEnding drops the rows from the cache at once", () => {
    markEnding(["a", "c"]);
    expect(titles()).toEqual(["b"]);
    expect(isEnding("a") && isEnding("c")).toBe(true);
  });
});

describe("Delete, once confirmed", () => {
  it("takes the row out at the click and says Deleted once the server took it", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    const deleting = deleteSession("a", true);
    expect(instApi).toHaveBeenCalledWith("a", "/cleanup", { method: "POST" });
    expect(titles()).toEqual(["b", "c"]);
    expect(releaseTerms).toHaveBeenCalledWith("a");
    // Not yet: the server may still ask once more (the owner's laptop saw
    // "Deleted …" and THEN "2.1.358 is still running in this folder").
    expect(toast).not.toHaveBeenCalled();
    req.resolve({ ok: true, wiped: true });
    server = [row("b"), row("c")];
    expect(await deleting).toBe("done");
    // Where the folder went, and a button that opens Left over.
    expect(toast).toHaveBeenCalledWith("Deleted a: its folder is in Left over", expect.objectContaining({ action: expect.objectContaining({ label: "Open Left over" }) }));
    const opened = vi.spyOn(useUi.getState(), "openDecisions");
    (toast.mock.calls.at(-1)![1] as { action: { onClick(): void } }).action.onClick();
    expect(opened).toHaveBeenCalledWith({ tab: "leftovers" });
    opened.mockRestore();
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("programs still running ask first, with no Deleted toast before or with the question", async () => {
    instApi.mockRejectedValueOnce(new ApiError(409, "shell busy", { error: "shell busy", programs: [], detached: [], here: ["node"] }));
    expect(await deleteSession("a", true)).toBeNull();
    expect(titles()).toEqual(["a", "b", "c"]);
    expect(confirmPop).toHaveBeenCalledTimes(1);
    expect(toast).not.toHaveBeenCalled();
    expect(retractToast).not.toHaveBeenCalled();
    // "End them and delete": taken, and only now "Deleted".
    instApi.mockResolvedValueOnce({ ok: true, wiped: true });
    const press = (confirmPop.mock.calls[0][2] as Array<{ label: string; run(): void }>)[0];
    expect(press.label).toBe("End them and delete");
    press.run();
    await vi.waitFor(() => expect(toast).toHaveBeenCalledWith("Deleted a: its folder is in Left over", expect.anything()));
    expect(instApi).toHaveBeenLastCalledWith("a", "/cleanup", { method: "POST", json: { end_shell: true } });
  });

  it("still asks first when it has not been confirmed", async () => {
    expect(await deleteSession("a")).toBeNull();
    expect(instApi).not.toHaveBeenCalled();
    expect(titles()).toEqual(["a", "b", "c"]);
  });

  it("a folder in use puts the row back and names who holds it", async () => {
    instApi.mockRejectedValueOnce(new ApiError(409, "folder in use", { error: "folder in use", sessions: ["b"] }));
    expect(await deleteSession("a", true)).toEqual({ inUse: ["b"] });
    expect(titles()).toEqual(["a", "b", "c"]);
    expect(toast).not.toHaveBeenCalled();
    expect(retractToast).not.toHaveBeenCalled();
    expect(errorPop).not.toHaveBeenCalled(); // the menu that asked shows it
  });

  it("any other failure puts the row back with a plain message", async () => {
    instApi.mockRejectedValueOnce(new ApiError(500, "Disk error.", null));
    expect(await deleteSession("a", true)).toBeNull();
    expect(titles()).toEqual(["a", "b", "c"]);
    expect(errorPop).toHaveBeenCalledWith("Delete failed", "“a” is still open: Disk error.");
  });

  it("an in-place session is not said to lose its folder", () => {
    expect(deletedToastText("a", true)).toBe("Deleted a — its folder and branch were kept");
  });

  it("delete missing: a poll during the DELETE does not bring the row back", async () => {
    const req = deferred<unknown>();
    instApi.mockReturnValueOnce(req.promise);
    const cleaning = cleanupMissing("a", true);
    expect(titles()).toEqual(["b", "c"]);
    await poll();
    expect(titles()).toEqual(["b", "c"]);
    req.reject(new ApiError(500, "no", null));
    await cleaning;
    expect(titles()).toEqual(["a", "b", "c"]);
  });
});

describe("the bulk end", () => {
  it("is one request for every local session", async () => {
    api.mockResolvedValueOnce({
      ok: true,
      ended: [
        { title: "a", wiped: false, children: ["w"] },
        { title: "b", wiped: false, children: [] },
      ],
      in_use: {},
      failed: { c: "That session is already gone." },
    });
    const res = await endMany("close", ["a", "b", "c"]);
    expect(api).toHaveBeenCalledTimes(1);
    expect(api).toHaveBeenCalledWith("/api/instances/end", {
      json: { titles: ["a", "b", "c"], wipe: false, scrub: false },
    });
    expect(instApi).not.toHaveBeenCalled();
    expect(res).toEqual({
      done: ["a", "b"],
      kept: 1,
      inUse: [],
      failed: [{ title: "c", why: "That session is already gone." }],
    });
  });

  it("Delete asks for the worktrees to go; Delete missing for the plain delete", async () => {
    api.mockResolvedValue({ ended: [], in_use: {}, failed: {} });
    await endMany("delete", ["a"]);
    await endMany("cleanmissing", ["a"]);
    expect(api.mock.calls.map((c) => c[1].json)).toEqual([
      { titles: ["a"], wipe: true, scrub: true },
      { titles: ["a"], wipe: true, scrub: false },
    ]);
    api.mockReset();
  });

  it("reports the folders in use", async () => {
    api.mockResolvedValueOnce({ ended: [], in_use: { a: ["copy"] }, failed: {} });
    const res = await endMany("delete", ["a"]);
    expect(res.inUse).toEqual(["copy"]);
    expect(res.failed).toEqual([{ title: "a", why: "Folder in use by copy. Close those first." }]);
  });

  it("a title the answer leaves out was not ended", async () => {
    api.mockResolvedValueOnce({ ended: [{ title: "a" }] });
    const res = await endMany("close", ["a", "b"]);
    expect(res.done).toEqual(["a"]);
    expect(res.failed).toEqual([{ title: "b", why: "no answer" }]);
  });

  it("sessions on another device go through their own route", async () => {
    api.mockResolvedValueOnce({ ended: [{ title: "a" }], in_use: {}, failed: {} });
    instApi.mockResolvedValueOnce({ ok: true, children: [] });
    const res = await endMany("close", ["a", "laptop::x"]);
    expect(api.mock.calls[0][1].json.titles).toEqual(["a"]);
    expect(instApi).toHaveBeenCalledWith("laptop::x", "/close", { method: "POST" });
    expect(res.done.sort()).toEqual(["a", "laptop::x"]);
  });

  it("falls back to one request each on a server without the route", async () => {
    api.mockRejectedValueOnce(new ApiError(405, "Method Not Allowed", null));
    instApi.mockResolvedValue({ ok: true, children: [] });
    const res = await endMany("delete", ["a", "b"]);
    expect(instApi.mock.calls.map((c) => [c[0], c[1]])).toEqual([
      ["a", "/cleanup"],
      ["b", "/cleanup"],
    ]);
    expect(res.done).toEqual(["a", "b"]);
    instApi.mockReset();
  });

  it("a request that fails outright ends nothing and never throws", async () => {
    api.mockRejectedValueOnce(new ApiError(500, "Server error.", null));
    const res = await endMany("close", ["a", "b"]);
    expect(res.done).toEqual([]);
    expect(res.failed.map((f) => f.title)).toEqual(["a", "b"]);
  });

  it("the bar removes the rows at the click and chains Undo on the request", () => {
    expect(BULK).toContain("const before = beginEnd(list);");
    // The bulk end is the default sender; closing a team passes its own.
    expect(BULK).toContain('send: (list: string[]) => Promise<EndManyResult> = (list) => endMany("close", list),');
    expect(BULK).toContain("const request = send(list);");
    // beginEnd comes before the request is awaited.
    expect(BULK.indexOf("beginEnd(list)")).toBeLessThan(BULK.indexOf("await request"));
    expect(BULK).toContain("void request.then(() => {\n            // One that was waiting for a slot goes back in the queue.\n            reopenClosed(closed.filter((t) => !waited.has(t)));");
    // …and the rows the server refused come back.
    expect(BULK).toContain("endRefused(refused)");
    // One request, not one per session.
    expect(BULK.length).toBeGreaterThan(500);
    expect(BULK).not.toContain(".map(async");
    expect(BULK).not.toContain("instApi");
  });
});

describe("the other ways to close", () => {
  it("Ctrl+W runs the same Close as the row's button", () => {
    expect(KEYMAP).toContain('sessionAction("close").run(f)');
    expect(TABLE).toContain("run: (t) => void closeSession(t),");
  });

  it("the mobile page removes the row at the tap and puts it back on a failure", () => {
    for (const fn of ["function closeSession(title)", "function askDelete(title, btn)"]) expect(MOBILE).toContain(fn);
    expect(MOBILE).toContain("function beginEnd(title)");
    expect(MOBILE).toContain("function endRefused(title)");
    // The poll cannot bring an ending row back.
    expect(MOBILE).toContain("function withoutEnding(list)");
    const close = MOBILE.slice(MOBILE.indexOf("function closeSession(title)"), MOBILE.indexOf("function askDelete(title, btn)"));
    expect(close.indexOf("beginEnd(title)")).toBeLessThan(close.indexOf('postFor(title, "close"'));
    expect(close).toContain("endRefused(title)");
    expect(close).toContain("Couldn't close ");
  });
});

describe("session.teardown_failed", () => {
  const env = (data: Record<string, unknown>) =>
    ({ seq: 1, event: "session.teardown_failed", session: "a", old: null, new: null, ts: 0, data }) as Parameters<
      typeof onSessionTeardownFailed
    >[0];

  it("raises a card that says what is left and can try again", async () => {
    onSessionTeardownFailed(
      env({ id: "a-1-1", title: "a", step: "agent", error: "the agent's tmux session is still running", wipe: false })
    );
    expect(errorPop).toHaveBeenCalledTimes(1);
    const [title, body, actions] = errorPop.mock.calls[0];
    expect(title).toBe("“a” was closed, but not everything was stopped");
    expect(body).toBe("Its agent could not be stopped. Reason: the agent's tmux session is still running");
    expect(actions[0].label).toBe("Try again");
    api.mockResolvedValueOnce({ ok: true });
    actions[0].run();
    await tick();
    expect(api).toHaveBeenCalledWith("/api/teardowns/a-1-1/retry", { method: "POST" });
  });

  it("a replayed event raises nothing", () => {
    onSessionTeardownFailed(env({ id: "x", step: "agent", error: "e" }), true);
    expect(errorPop).not.toHaveBeenCalled();
  });

  it("names the folder that is still on disk after a Delete", () => {
    expect(teardownFailedTitle("a", true)).toBe("“a” was deleted, but not everything was removed");
    expect(teardownFailedText("agent", "the folder could not be removed: /w/a", "/w/a")).toBe(
      "Its folder is still on disk: /w/a. Reason: the folder could not be removed: /w/a"
    );
    expect(teardownFailedText("shell", "", "")).toBe("Its terminal could not be stopped.");
    expect(teardownFailedText("state", "x", "")).toBe("Some of its saved state could not be cleared. Reason: x");
  });
});
