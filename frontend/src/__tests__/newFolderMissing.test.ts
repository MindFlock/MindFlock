/** Start with a folder that is not there (newcomer judge 10, finding 12):
 * the server answers 400 {error, detail, reason: "no_folder", path}. The
 * dialog comes back on the SHORT form with the line under the folder (No
 * folder at … · Create this folder), never the long form with "Name, model,
 * templates and more" open, and the toast is an error — no ✓ beside it. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});

const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
const { ApiError } = await import("../api/client");
// What the real server sends (backend core/session_create, NoFolderError).
const NO_FOLDER = { error: "No folder at /home/me/gone", detail: "No folder at /home/me/gone", reason: "no_folder", path: "/home/me/gone" };
let answer: () => Promise<unknown> = async () => {
  throw new ApiError(400, NO_FOLDER.error, NO_FOLDER);
};
vi.mock("../lib/devices", async (orig) => ({
  ...(await orig<typeof import("../lib/devices")>()),
  deviceApi: () => () => answer(),
}));
vi.mock("../lib/sessionActions", async (orig) => ({
  ...(await orig<typeof import("../lib/sessionActions")>()),
  startPendingCreate: () => "",
  failPendingSession: () => {},
}));

const { newSessionSubmit, noFolderPath } = await import("../lib/newSessionSubmit");
const { useUi } = await import("../state/store");

function make(onNoFolder?: (p: string) => boolean) {
  const calls = { error: [] as string[], page: [] as number[] };
  const failedReopen = { current: false };
  const s = newSessionSubmit({
    title: "",
    repoPath: "/home/me/gone",
    prompt: "fix the readme",
    program: "claude",
    laneAtPress: { current: { askFirst: false, route: "", routeName: "" } },
    deviceRef: { current: "" },
    failedReopen,
    submitArmAt: { current: 0 },
    setError: (v: string) => calls.error.push(v),
    setPlanError: () => {},
    setPromptOpen: () => {},
    setPage: (v: number) => calls.page.push(v),
    planFolderDo: () => {},
    closeDialog: () => useUi.getState().closeDialog?.(),
    onNoFolder,
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
  } as any);
  return { s, calls, failedReopen };
}

describe("Start finds no folder (newcomer judge 10, finding 12)", () => {
  beforeEach(() => {
    toast.mockClear();
    answer = async () => {
      throw new ApiError(400, NO_FOLDER.error, NO_FOLDER);
    };
  });

  it("reads the server's refusal as a missing folder, and nothing else as one", () => {
    expect(noFolderPath(new ApiError(400, NO_FOLDER.error, NO_FOLDER))).toBe("/home/me/gone");
    expect(noFolderPath(new ApiError(400, "a folder is required", { error: "a folder is required" }))).toBe("");
    expect(noFolderPath(new Error("boom"))).toBe("");
  });

  it("comes back on the form, the folder marked missing, the toast an error", async () => {
    const seen: string[] = [];
    const { s, calls, failedReopen } = make((p) => (seen.push(p), true));
    expect(await s.postCreate({ repo_path: "/home/me/gone", prompt: "fix the readme" })).toBe(false);
    expect(seen).toEqual(["/home/me/gone"]);
    expect(calls.page).toEqual([2]);
    expect(failedReopen.current).toBe(true);
    // The line under the folder says it: no second error line in the form.
    expect(calls.error[calls.error.length - 1]).toBe("");
    expect(toast).toHaveBeenCalledWith("No folder at /home/me/gone", { duration: 9000, error: true });
  });

  it("any other refusal is still an error, never the plain toast's tick", async () => {
    answer = async () => {
      throw new ApiError(400, "repo_path must be a git repository", { error: "repo_path must be a git repository" });
    };
    const { s, calls } = make(() => true);
    await s.postCreate({ repo_path: "/home/me/app" });
    expect(calls.page).toEqual([2]);
    expect(toast.mock.calls[0][1]).toEqual({ duration: 9000, error: true });
  });

  it("the dialog marks the folder missing and reopens on the form with the words as its task, without More options", () => {
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toContain("const gone = { asked: folderPath, plain: false, isGit: false, missing: true, resolved: path || folderPath };");
    expect(dlg).toContain("setFolderCheck(gone);");
    // The short reopen: the form (page 2), advanced left shut.
    const short = dlg.slice(dlg.indexOf("if (failedReopen.current && shortReopen.current) {"), dlg.indexOf("if (failedReopen.current) {\n"));
    expect(short).toContain("openedPage.current = 2;");
    expect(short).not.toContain("setAdvancedOpen(true)");
    // Words typed in the sentence's box become the form's task, on every
    // failed or short reopen: nothing the person typed is lost.
    expect(dlg).toContain("if (failedReopen.current && describe.trim() && !prompt.trim()) {\n      setPrompt(describe.trim());");
  });
});
