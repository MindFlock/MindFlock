/** A person's start while this computer is short on memory (SPEC §13.1
 * step 1, round 5 OD-64, T-110): the New session dialog comes back with its
 * Where chip on a computer of theirs with room, "on mac-mini · this computer
 * is short on memory"; one click on the chip starts it here instead; no
 * extra question appears. Without a computer with room it asks as before. */

import { beforeEach, describe, expect, it, vi } from "vitest";

const sent: Array<{ device: string; path: string; json: Record<string, unknown> }> = [];
let answer: (json: Record<string, unknown>) => unknown = () => ({});

vi.mock("../lib/devices", () => ({
  deviceApi:
    (device: string) =>
    async (path: string, init: { json: Record<string, unknown> }) => {
      sent.push({ device, path, json: init.json });
      return answer(init.json);
    },
  deviceTitle: (device: string, t: string) => (device ? device + "::" + t : t),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/sessionActions", () => ({
  clearStaleAlias: vi.fn(),
  failPendingSession: vi.fn(),
  landPendingSession: vi.fn(),
  selectSession: vi.fn(),
  startPendingCreate: vi.fn(() => "pending"),
}));
vi.mock("../state/queries", () => ({ refreshInstances: vi.fn(async () => {}) }));

import { memoryConfirmDeps, memoryConfirmOf } from "../lib/memoryConfirm";
import { newSessionSubmit, type NewSessionSubmitCtx } from "../lib/newSessionSubmit";
import { useUi } from "../state/store";
import { code } from "./sourceText";

const SHORT = {
  status: 409,
  body: { memory_confirm: true, level: "low", message: "Memory is low: 1.1 GB free.", elsewhere: { device: "mini", label: "mac-mini" } },
};

function ctx(over: Partial<NewSessionSubmitCtx> = {}) {
  const noop = () => {};
  return {
    title: "t",
    repoPath: "/home/me/app",
    prompt: "fix it",
    program: "claude",
    planFirst: false,
    planOk: false,
    launchArgs: "",
    profileId: "",
    profileModel: "",
    strategy: "",
    inPlace: false,
    initRepo: false,
    provision: false,
    baseBranch: "",
    baseIsRemote: false,
    continueOn: "",
    activeTemplate: "",
    maxPieces: 1,
    splitLimit: 1,
    runMode: false,
    splitOn: false,
    laneNeedsWorktree: false,
    newFolderBlocked: "",
    provisionBlocked: "",
    draft: {},
    laneAtPress: { current: { lane: "", askFirst: false, route: "", routeName: "" } },
    deviceRef: { current: "" },
    failedReopen: { current: false },
    submitArmAt: { current: 0 },
    setError: noop,
    setPlanError: noop,
    setPromptOpen: noop,
    setPage: vi.fn(),
    planFolderDo: noop,
    closeDialog: noop,
    ...over,
  } as unknown as NewSessionSubmitCtx;
}

beforeEach(() => {
  sent.length = 0;
  memoryConfirmDeps.ask = vi.fn(async () => "cancel" as const);
});

describe("the 409 names a computer with room", () => {
  it("is read off the memory question's body", () => {
    expect(memoryConfirmOf(SHORT)?.elsewhere).toEqual({ device: "mini", label: "mac-mini" });
    expect(memoryConfirmOf({ ...SHORT, body: { ...SHORT.body, elsewhere: { device: "" } } })?.elsewhere).toBeUndefined();
    expect(memoryConfirmOf({ ...SHORT, body: { ...SHORT.body, elsewhere: undefined } })?.elsewhere).toBeUndefined();
  });
});

describe("a start this computer is short for", () => {
  it("comes back on the form with Runs on on the computer with room, and no question", async () => {
    answer = () => {
      throw SHORT;
    };
    const onShort = vi.fn(() => true);
    const setPage = vi.fn();
    const failedReopen = { current: false };
    const open = vi.spyOn(useUi.getState(), "openDialogFor");
    const c = ctx({ onShort, setPage, failedReopen });
    const ok = await newSessionSubmit(c).postCreate({ repo_path: "/home/me/app", prompt: "fix it" });
    expect(ok).toBe(false);
    expect(onShort).toHaveBeenCalledWith({ device: "mini", label: "mac-mini" });
    expect(memoryConfirmDeps.ask).not.toHaveBeenCalled();
    expect(setPage).toHaveBeenCalledWith(2);
    expect(failedReopen.current).toBe(true);
    expect(open).toHaveBeenCalledWith("new-session");
    // Runs on says why it moved, with Start here anyway.
    const dlg = code("components/dialogs/NewSessionDialog.tsx");
    expect(dlg).toContain('<span id="new-short-line" className="nf-auto-line nf-auto-away">');
    expect(dlg).toContain('{"on " + short.label} · {SHORT_HERE}');
    expect(dlg).toContain("onClick={startHereAnyway}>\n                      Start here anyway");
    expect(sent).toHaveLength(1);
  });

  it("asks as before when the chip can't point there (or nothing has room)", async () => {
    answer = () => {
      throw SHORT;
    };
    await newSessionSubmit(ctx({ onShort: () => false })).postCreate({ prompt: "x" });
    expect(memoryConfirmDeps.ask).toHaveBeenCalledTimes(1);
    answer = () => {
      throw { ...SHORT, body: { ...SHORT.body, elsewhere: undefined } };
    };
    await newSessionSubmit(ctx({ onShort: vi.fn(() => true) })).postCreate({ prompt: "x" });
    expect(memoryConfirmDeps.ask).toHaveBeenCalledTimes(2);
  });

  it("one click on the chip: started here past the question, once", async () => {
    answer = (json) => {
      if (json.start_anyway !== true) throw SHORT;
      return { title: "fix-it" };
    };
    const startAnywayRef = { current: true };
    const onShort = vi.fn(() => true);
    const ok = await newSessionSubmit(ctx({ startAnywayRef, onShort })).postCreate({ prompt: "fix it" });
    expect(ok).toBe(true);
    expect(sent).toHaveLength(1);
    expect(sent[0].json.start_anyway).toBe(true);
    expect(sent[0].device).toBe("");
    expect(onShort).not.toHaveBeenCalled();
    expect(memoryConfirmDeps.ask).not.toHaveBeenCalled();
    expect(startAnywayRef.current).toBe(false);
  });
});

describe("the dialog and the chip", () => {
  const dialog = code("components/dialogs/NewSessionDialog.tsx");
  const win = code("components/work/NewWorkWindow.tsx");

  it("reads 'on mac-mini · memory tight here' and its click starts here", () => {
    // The words table's "Memory: tight" (words.json bans "short on memory").
    expect(win).toContain('export const SHORT_HERE = "memory tight here";');
    expect(win).toMatch(/p\.computer\?\.short \? \(\s*<Button id="new-computer-chip"[^>]*onClick=\{p\.computer\.short\.onHere\}/);
    expect(dialog).toContain('(short ? "on " : "") + deviceLabel(');
    expect(dialog).toContain("short: short ? { why: SHORT_HERE, onHere: startHereAnyway } : undefined,");
    expect(dialog).toMatch(/const startHereAnyway = \(\) => \{\s*setShortThere\(null\);\s*startAnyway\.current = true;/);
  });

  it("presets Where only to a computer it can start on, and reopens on the form", () => {
    expect(dialog).toMatch(/onShort: \(there\) => \{\s*if \(!startable\.some\(\(d\) => d\.device === there\.device\)\) return false;/);
    const short = dialog.slice(dialog.indexOf("if (failedReopen.current && shortReopen.current) {"), dialog.indexOf("if (failedReopen.current) {\n"));
    expect(short).toContain("openedPage.current = 2;");
    expect(short).not.toContain("openedPage.current = 1;");
  });
});
