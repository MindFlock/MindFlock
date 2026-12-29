/** A rename shows at once, and the same name lives on two computers.
 *
 *  - renameSession: the new name is on screen before the server answers; a
 *    second rename while the first is on its way (a → b → c) waits for it
 *    and goes next, showing its name all along; a session on another
 *    computer is renamed through the link and keeps its `<device>::` prefix;
 *    a refusal puts the old name back and says why;
 *  - lib/renameHold: a listing taken before the rename keeps the new name,
 *    never a new session that took the freed old name;
 *  - lib/windowName: names are unique per computer (nameTakenBy,
 *    renameRefusal), the browser's copy of the server's name rules, and the
 *    computer beside a name only when two computers share it;
 *  - the top box's exact name, the move's receipt and its "before" line. */

/// <reference types="vite/client" />
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const toast = vi.fn();
const errorPop = vi.fn();
const instApi = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({ errorPop: (...a: unknown[]) => errorPop(...a), confirmPop: vi.fn() }));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  instApi: (...a: unknown[]) => instApi(...a),
  api: vi.fn(() => Promise.resolve({})),
}));

const { ApiError } = await import("../api/client");
const { useUi } = await import("../state/store");
const { queryClient } = await import("../state/queries");
const { renameSession, renamePending, moveSessionTitle } = await import("../lib/renameSession");
const { withRenames, holdRename, renamedTo, _resetRenameHold } = await import("../lib/renameHold");
const { nameTakenBy, renameRefusal, titleError, nameWithComputer, nameIsShared, windowName } = await import("../lib/windowName");
const { exactNames } = await import("../components/omnibox/omniModel");
const { movedToast, nameThere, nameThereLine, comeBackLine } = await import("../lib/placement");

type Row = Partial<Instance> & { title: string; display_title?: string; device_label?: string; lineage_id?: string };

function listed(rows: Row[]) {
  queryClient.setQueryData<Instance[]>(["instances"], rows as Instance[]);
  (globalThis as unknown as { mindflock?: Record<string, unknown> }).mindflock = { sessions: () => rows };
}

const HERE: Row = { title: "acme-api", branch: "u/acme-api", lineage_id: "L1" };
const THERE: Row = { title: "mac-mini::acme-api", display_title: "acme-api", device: "mac-mini", device_label: "mac-mini", lineage_id: "L2" };
const OTHER: Row = { title: "docs-site", branch: "u/docs-site", lineage_id: "L3" };

/** A promise and the hands to settle it. */
function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const p = new Promise<T>((a, b) => ((resolve = a), (reject = b)));
  return { p, resolve, reject };
}

beforeEach(() => {
  storage.clear();
  toast.mockClear();
  errorPop.mockClear();
  instApi.mockReset();
  _resetRenameHold();
  useUi.setState({ aliases: {}, focused: "", order: [], mru: [], gridRows: [], railOrder: [], hidden: new Set(), lastTab: {} } as never);
  listed([HERE, OTHER, THERE]);
});

afterEach(() => {
  delete (globalThis as unknown as { mindflock?: unknown }).mindflock;
});

describe("a rename shows at once", () => {
  it("the new name is on screen before the server answers; the answer moves everything to it", async () => {
    const answer = deferred<unknown>();
    instApi.mockReturnValueOnce(answer.p);
    const done = renameSession("docs-site", "docs-web");
    // Same tick as Enter: every surface reading the name shows the new one.
    expect(useUi.getState().aliases["docs-site"]).toBe("docs-web");
    expect(windowName("docs-site")).toBe("docs-web");
    expect(renamePending("docs-site")).toBe("docs-web");
    // Everything sent meanwhile still goes to the title the server knows.
    expect(instApi).toHaveBeenCalledWith("docs-site", "/rename", { json: { to: "docs-web" } });
    answer.resolve({ title: "docs-web", from: "docs-site" });
    expect(await done).toBe("docs-web");
    expect(useUi.getState().aliases["docs-site"]).toBeUndefined();
    expect(useUi.getState().aliases["docs-web"]).toBeUndefined();
    expect(queryClient.getQueryData<Instance[]>(["instances"])!.some((r) => r.title === "docs-web")).toBe(true);
    expect(renamePending("docs-site")).toBe("");
    expect(toast).toHaveBeenLastCalledWith("Renamed to “docs-web”");
  });

  it("a → b → c: the second rename shows at once and goes to the server after the first, from b", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    instApi.mockReturnValueOnce(first.p).mockReturnValueOnce(second.p);
    const one = renameSession("docs-site", "docs-b");
    const two = renameSession("docs-site", "docs-c");
    expect(useUi.getState().aliases["docs-site"]).toBe("docs-c");
    expect(instApi).toHaveBeenCalledTimes(1);
    first.resolve({ title: "docs-b", from: "docs-site" });
    // Between the two answers the row is docs-b, still showing docs-c.
    await vi.waitFor(() => expect(instApi).toHaveBeenCalledTimes(2));
    expect(useUi.getState().aliases["docs-b"]).toBe("docs-c");
    expect(windowName("docs-b")).toBe("docs-c");
    second.resolve({ title: "docs-c", from: "docs-b" });
    expect(await one).toBe("docs-c");
    expect(await two).toBe("docs-c");
    expect(instApi).toHaveBeenNthCalledWith(2, "docs-b", "/rename", { json: { to: "docs-c" } });
    expect(useUi.getState().aliases["docs-b"]).toBeUndefined();
    expect(queryClient.getQueryData<Instance[]>(["instances"])!.map((r) => r.title)).toContain("docs-c");
  });

  it("the session.renamed event landing before the answer keeps the newest name showing", async () => {
    const first = deferred<unknown>();
    instApi.mockReturnValueOnce(first.p).mockResolvedValueOnce({ title: "docs-c", from: "docs-b" });
    const one = renameSession("docs-site", "docs-b");
    void renameSession("docs-site", "docs-c");
    moveSessionTitle("docs-site", "docs-b"); // the event
    expect(useUi.getState().aliases["docs-b"]).toBe("docs-c");
    first.resolve({ title: "docs-b", from: "docs-site" });
    expect(await one).toBe("docs-c");
  });

  it("a refusal puts the old name back and says why in plain words", async () => {
    instApi.mockRejectedValueOnce(new ApiError(409, "another session is already named “x”", { session: "x" }));
    expect(await renameSession("docs-site", "x")).toBe("");
    expect(useUi.getState().aliases["docs-site"]).toBeUndefined();
    expect(windowName("docs-site")).toBe("docs-site");
    expect(toast).toHaveBeenLastCalledWith("Another session is already named “x”.", { error: true });
  });

  it("what the browser can judge is refused before anything is sent", async () => {
    expect(await renameSession("docs-site", "a::b")).toBe("");
    expect(await renameSession("acme-api", "docs-site")).toBe("");
    expect(instApi).not.toHaveBeenCalled();
    expect(toast).toHaveBeenCalledWith("A session name cannot contain ::.", { error: true });
    expect(toast).toHaveBeenLastCalledWith("Another session is already named “docs-site”.", { error: true });
  });

  it("a session on another computer is renamed there, through the link, and keeps its computer", async () => {
    instApi.mockResolvedValueOnce({ title: "acme-web", from: "acme-api" });
    expect(await renameSession("mac-mini::acme-api", "acme-web")).toBe("mac-mini::acme-web");
    expect(instApi).toHaveBeenCalledWith("mac-mini::acme-api", "/rename", { json: { to: "acme-web" } });
    const titles = queryClient.getQueryData<Instance[]>(["instances"])!.map((r) => r.title);
    expect(titles).toContain("mac-mini::acme-web");
    expect(titles).toContain("acme-api"); // this computer's own is untouched
    expect(toast).toHaveBeenLastCalledWith("Renamed to “acme-web”");
  });

  it("another computer that is not connected: says where to rename it", async () => {
    instApi.mockRejectedValueOnce(new ApiError(502, "computer 'mac-mini' is not connected", null));
    expect(await renameSession("mac-mini::acme-api", "acme-web")).toBe("");
    expect(toast).toHaveBeenLastCalledWith(
      "mac-mini is not connected, so its session can't be renamed from here. Rename it on mac-mini.",
      { error: true }
    );
  });

  it("renaming a session here to a name only another computer has is fine", async () => {
    instApi.mockResolvedValueOnce({ title: "acme-api", from: "docs-site" });
    listed([OTHER, THERE]);
    expect(renameRefusal("docs-site", "acme-api")).toBe("");
    expect(await renameSession("docs-site", "acme-api")).toBe("acme-api");
  });
});

describe("a listing from before the rename keeps the new name", () => {
  it("rewrites the old row, drops it when the new one is listed too, and lets go once a listing agrees", () => {
    holdRename("docs-site", "docs-web", OTHER as Instance, 1000);
    const late = withRenames([HERE, OTHER] as Instance[], 2000);
    expect(late.map((r) => r.title)).toEqual(["acme-api", "docs-web"]);
    const both = withRenames([HERE, OTHER, { ...OTHER, title: "docs-web" }] as Instance[], 2000);
    expect(both.map((r) => r.title)).toEqual(["acme-api", "docs-web"]);
    expect(renamedTo("docs-site", 2000)).toBe("docs-web");
    // A listing with the new title and not the old ends the hold.
    expect(renamedTo("docs-site", 2500)).toBe("docs-web");
    const kids = withRenames([{ title: "kid", parent: "docs-site" } as Instance], 2600);
    expect(kids[0].parent).toBe("docs-web");
  });

  it("never takes a new session that took the freed old name for the renamed one", () => {
    holdRename("docs-site", "docs-web", OTHER as Instance, 1000);
    const fresh = { title: "docs-site", branch: "u/docs-site-2", lineage_id: "L9" } as unknown as Instance;
    expect(withRenames([fresh, { ...OTHER, title: "docs-web" }] as Instance[], 2000).map((r) => r.title)).toEqual(["docs-site", "docs-web"]);
  });

  it("runs out after a while", () => {
    holdRename("docs-site", "docs-web", OTHER as Instance, 1000);
    expect(withRenames([OTHER] as Instance[], 1000 + 60_000).map((r) => r.title)).toEqual(["docs-site"]);
  });
});

describe("the same name on two computers", () => {
  it("names are unique per computer only", () => {
    expect(nameTakenBy("", "acme-api")).toBe("acme-api"); // a new session here
    expect(nameTakenBy("docs-site", "acme-api")).toBe("acme-api");
    expect(nameTakenBy("mac-mini::other", "acme-api")).toBe("mac-mini::acme-api");
    expect(nameTakenBy("mac-mini::other", "docs-site")).toBe("");
    expect(renameRefusal("mac-mini::other", "acme-api")).toBe("mac-mini already has a session named “acme-api”.");
  });

  it("the browser's copy of the server's name rules", () => {
    for (const bad of ["", "a/b", "a\\b", "dev::x", "a\u0007b", "..", "x".repeat(121)]) expect(titleError(bad)).not.toBe("");
    for (const ok of ["fix-login", "Fix Login 2", "sc-123.v2", "a:b"]) expect(titleError(ok)).toBe("");
  });

  it("says the computer beside a name only when two computers share it", () => {
    expect(nameIsShared("acme-api")).toBe(true);
    expect(nameWithComputer("acme-api")).toBe("acme-api on this computer");
    expect(nameWithComputer("mac-mini::acme-api")).toBe("acme-api on mac-mini");
    expect(nameWithComputer("docs-site")).toBe("docs-site");
    listed([HERE, OTHER]);
    expect(nameWithComputer("acme-api")).toBe("acme-api");
  });

  it("a plain title is this computer's own, even when the other computer's row is listed first", () => {
    listed([THERE, { ...HERE, branch: "" }]);
    expect(windowName("acme-api")).toBe("acme-api");
    useUi.setState({ aliases: { "mac-mini::acme-api": "renamed there" } });
    expect(windowName("acme-api")).toBe("acme-api");
  });

  it("the top box's exact name offers both, a full title only its own", () => {
    const rows = [
      { title: "acme-api", name: "acme-api" },
      { title: "mac-mini::acme-api", name: "acme-api" },
      { title: "docs-site", name: "docs-site" },
    ];
    expect(exactNames("acme-api", rows).map((r) => r.title)).toEqual(["acme-api", "mac-mini::acme-api"]);
    expect(exactNames("mac-mini::acme-api", rows).map((r) => r.title)).toEqual(["mac-mini::acme-api"]);
    expect(exactNames("docs-site", rows).map((r) => r.title)).toEqual(["docs-site"]);
  });

  it("a move to a computer that has the name: said before, and the receipt names what it took", () => {
    expect(nameThere("acme-api", ["acme-api", "acme-api-2"])).toBe("acme-api-3");
    expect(nameThere("acme-api", ["docs"])).toBe("acme-api");
    expect(nameThereLine("acme-api", "mac-mini", ["acme-api"])).toBe("mac-mini already has a session named acme-api: this one will be acme-api-2 there.");
    expect(nameThereLine("acme-api", "mac-mini", [])).toBe("");
    expect(comeBackLine("acme-api", ["acme-api"])).toBe("This computer already has a session named acme-api: it comes back as acme-api-2.");
    expect(movedToast({ title: "acme-api", label: "mac-mini", remote_title: "acme-api-2", reason: "moved by hand" })).toBe(
      "Moved acme-api to mac-mini as acme-api-2 (mac-mini already has a session named acme-api)"
    );
    expect(movedToast({ title: "acme-api", label: "mac-mini", remote_title: "acme-api" })).toBe("Moved acme-api to mac-mini");
  });
});
