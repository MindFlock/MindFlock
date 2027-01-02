/** UI sweep, package P2 (sidebar, dialogs, palette, confirmations):
 *
 *  - Delete of an in-place session says its folder and branch were KEPT, in
 *    the toast and in the row menu's tooltip;
 *  - one Escape in the bell closes the bell only (the bulk bar's Escape sees
 *    it handled), focus goes into the panel on open and back to the bell;
 *  - Rename: the dialog stops at MAX_TITLE_LEN like the inline box, and the
 *    inline box stays open on a taken name, with the text and the reason;
 *  - bulk Close is on the Ctrl+Shift+T stack and its toast's Undo reopens
 *    every one of them;
 *  - the palette has View PR, Reopen last closed, Copy folder path;
 *  - Undo is a button on both Hide toasts and on a deleted saved prompt;
 *    Recently closed's Reopen says "Reopened X"; the template delete question
 *    says Cancel and focuses it. */

/// <reference types="vite/client" />
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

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
const api = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({
  errorPop: (...a: unknown[]) => errorPop(...a),
  confirmPop: vi.fn(),
}));
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  instApi: (...a: unknown[]) => instApi(...a),
  api: (...a: unknown[]) => api(...a),
}));

const { useUi } = await import("../state/store");
const { queryClient } = await import("../state/queries");
const SA = await import("../lib/sessionActions");
const { inlineRenameVerdict, renameTakenText } = await import("../components/sidebar/SidebarRow");
const { bulkEndText } = await import("../components/sidebar/SelectionBar");
const { restorePreset } = await import("../components/dialogs/PromptsDialog");
const { reopenedText } = await import("../components/dialogs/RecentDialog");
const { buildPaletteActions, copyPathOf } = await import("../components/palette/CommandPalette");

const rows = (list: Array<Partial<Instance>>) =>
  queryClient.setQueryData<Instance[]>(["instances"], list as Instance[]);

beforeEach(() => {
  toast.mockReset();
  errorPop.mockReset();
  instApi.mockReset();
  api.mockReset();
  useUi.setState({ aliases: {}, focused: null, hidden: new Set(), ending: {} } as never);
});

describe("#11 deleting an in-place session keeps its folder and branch", () => {
  it("says so in the toast", async () => {
    rows([{ title: "here", in_place: true }]);
    instApi.mockResolvedValue({});
    api.mockResolvedValue([]);
    await SA.deleteSession("here", true);
    expect(toast.mock.calls[0][0]).toBe("Deleted here — its folder and branch were kept");
  });

  it("a worktree session says where its folder went", async () => {
    // Said at the click: the server moves it to Left over behind its answer.
    rows([{ title: "wt" }]);
    instApi.mockResolvedValue({});
    api.mockResolvedValue([]);
    await SA.deleteSession("wt", true);
    expect(toast.mock.calls[0][0]).toBe("Deleted wt: its folder is in Left over");
  });

  it("the toast words and the menu tooltip pick by in_place", () => {
    expect(SA.deletedToastText("a", true, "1 worker session kept running")).toBe(
      "Deleted a — its folder and branch were kept · 1 worker session kept running"
    );
    expect(SA.deleteMenuTitle({ in_place: true })).toBe("Removes it from MindFlock; its folder and branch stay (asks first)");
    expect(SA.deleteMenuTitle({})).toBe("Puts its folder in Left over, uncommitted changes included, and Reopen brings it all back; a branch with unmerged commits stays unless you tick it (asks first)");
    // Another computer's session: its folder is in that computer's Left over.
    expect(SA.deletedToastText("b", false, null, "", "mac-mini")).toBe("Deleted b: its folder is in Left over on mac-mini");
    expect(code("lib/sessionMenu.ts")).toContain("title: deleteMenuTitle(inst),");
  });
});

describe("#15 the bell's Escape", () => {
  // The panel is a ui/Popover (T-024): its Escape, its focus on open and the
  // focus it gives back are ui/placement's, the same for every float.
  it("is handled (preventDefault) so the bulk bar keeps select mode, and gives focus back", () => {
    const bell = code("components/NotificationsBell.tsx");
    expect(bell).toContain("<Popover");
    expect(bell).toContain("anchor={{ ref: btnRef }}");
    const place = code("components/ui/placement.ts");
    const esc = place.slice(place.indexOf("const onKey = (e: KeyboardEvent) =>"));
    const body = esc.slice(0, esc.indexOf("document.addEventListener"));
    expect(body).toContain('if (e.key !== "Escape" || e.defaultPrevented) return;');
    expect(body).toContain("e.preventDefault();");
    // Focus goes back where it was when the panel opened (the bell).
    expect(code("components/ui/Popover.tsx")).toContain("useReturnFocus((el) => inTree(el, tree));");
    // The selection's Escape stands down for a handled key.
    expect(code("components/sidebar/SelectByState.tsx")).toContain('e.key !== "Escape" || e.defaultPrevented');
  });

  it("takes the keyboard when it opens", () => {
    expect(code("components/ui/Popover.tsx")).toContain("surface.current?.focus({ preventScroll: true });");
  });
});

describe("#21 rename: one length, one rule", () => {
  it("the Rename dialog stops at MAX_TITLE_LEN", () => {
    const dlg = code("components/dialogs/RenameDialog.tsx");
    const input = dlg.slice(dlg.indexOf('id="rename-input"'));
    expect(input.slice(0, input.indexOf("/>"))).toContain("maxLength={MAX_TITLE_LEN}");
  });

  it("the inline box refuses a taken name and stays open with it", () => {
    const taken = (n: string) => (n === "b" ? "b" : "");
    expect(inlineRenameVerdict("  b ", "a", taken)).toEqual({ kind: "taken", name: "b" });
    expect(inlineRenameVerdict("c", "a", taken)).toEqual({ kind: "rename", name: "c" });
    expect(inlineRenameVerdict("  ", "a", taken)).toEqual({ kind: "keep" });
    expect(inlineRenameVerdict("a", "a", taken)).toEqual({ kind: "keep" });
    expect(renameTakenText("b")).toBe("Another session is already named “b”.");
    const row = code("components/sidebar/SidebarRow.tsx");
    const commit = row.slice(row.indexOf("const commitRename"), row.indexOf("const rowCls"));
    // A taken name sets the reason and returns BEFORE the edit closes.
    const takenAt = commit.indexOf('if (verdict.kind === "taken")');
    expect(takenAt).toBeGreaterThan(0);
    expect(commit.indexOf("setEditing(false)", takenAt)).toBeGreaterThan(commit.indexOf("return;", takenAt));
    expect(row).toContain('className="lineage rename-taken"');
    expect(row).not.toContain("toast(`Another session is already named");
  });
});

describe("#25 bulk Close can be undone", () => {
  it("records each closed title for Ctrl+Shift+T", async () => {
    SA.rememberClosed("one");
    api.mockResolvedValueOnce([
      { id: "1", title: "one", closed_at: 5, exists: true },
      { id: "0", title: "older", closed_at: 9, exists: true },
    ]);
    api.mockResolvedValueOnce({ title: "one" });
    api.mockResolvedValue([]);
    await SA.undoLastClose();
    // The remembered one, though "older" closed later.
    expect(api.mock.calls[1][0]).toBe("/api/recently-closed/1/reopen");
  });

  it("the Undo reopens every one of them, newest entry each", async () => {
    api.mockImplementation(async (path: string) => {
      if (path === "/api/recently-closed")
        return [
          { id: "a1", title: "a", closed_at: 1, exists: true },
          { id: "a2", title: "a", closed_at: 2, exists: true },
          { id: "b1", title: "b", closed_at: 1, exists: true },
          { id: "c1", title: "c", closed_at: 1, exists: false },
        ];
      if (path.endsWith("/reopen")) return { title: path.split("/")[3] };
      return [];
    });
    await SA.reopenClosed(["a", "b", "c"]);
    const reopened = api.mock.calls.map((c) => c[0]).filter((p: string) => p.endsWith("/reopen"));
    expect(reopened.sort()).toEqual(["/api/recently-closed/a2/reopen", "/api/recently-closed/b1/reopen"]);
    expect(toast).toHaveBeenCalledWith("Reopened 2 sessions · 1 could not be reopened", { duration: 5000 });
    expect(errorPop.mock.calls[0][1]).toContain("c — its worktree is gone");
  });

  it("the bulk toast carries the Undo, and bulk Close records what it closed", () => {
    expect(bulkEndText("Closed", 2, 3, null)).toBe("Closed 2 of 3 sessions");
    expect(bulkEndText("Closed", 3, 3, null)).toBe("Closed 3 sessions");
    expect(bulkEndText("Deleted", 1, 1, "2 workers kept running")).toBe("Deleted 1 session · 2 workers kept running");
    expect(SA.reopenedManyText(1, 0)).toBe("Reopened 1 session");
    const bar = code("components/sidebar/SelectionBar.tsx");
    expect(bar).toContain("for (const t of list) rememberClosed(t);");
    // Chained on the request, so an Undo pressed at once waits for the close.
    expect(bar).toContain("onClick: () =>\n          void request.then(() => {");
    expect(bar).toContain("reopenClosed(closed.filter((t) => !waited.has(t)));");
    // The question says what is kept and how it comes back.
    expect(bar).toContain('" on disk. One Undo brings "');
    expect(bar).not.toContain("session(s)");
  });
});

describe("#27 the palette has the row menu's missing verbs", () => {
  it("View PR, Reopen last closed and Copy folder path", () => {
    rows([{ title: "s", folder: "/w/s", pr_url: "https://example.test/pr/1", status: "running" } as Partial<Instance>]);
    useUi.setState({ focused: "s", order: ["s"] } as never);
    const acts = buildPaletteActions({
      config: { caps: { git: true, tailscale: true, ticketing: true, github: true } } as never,
      host: {} as never,
      extensions: [],
    });
    const labels = acts.map((a) => a.label);
    expect(labels).toContain("View PR — s");
    expect(labels).toContain("Reopen last closed session");
    expect(labels).toContain("Copy folder path — s");
    expect(acts.find((a) => a.label === "Reopen last closed session")?.hint).toBe("Ctrl+Shift+T");
    expect(copyPathOf({ path: "/p" })).toBe("/p");
    expect(copyPathOf(undefined)).toBe("");
  });
});

describe("#33 undo and confirm wording", () => {
  it("Hide's toast has an Undo button that unhides", () => {
    SA.hideSession("h");
    expect(useUi.getState().hidden.has("h")).toBe(true);
    const [msg, opts] = toast.mock.calls[0];
    expect(msg).toBe("Hid h");
    expect(opts.action.label).toBe("Undo");
    expect(opts.onClick).toBeUndefined();
    opts.action.onClick();
    expect(useUi.getState().hidden.has("h")).toBe(false);
    // The selection bar's ⋯ › Hide for several: the same real Undo button.
    const bar = code("components/sidebar/SelectionBar.tsx");
    expect(bar).toContain('toast("Hid " + sessionsWord(hid.length), {');
    expect(bar).not.toContain("click to undo");
  });

  it("a deleted saved prompt can be undone, back where it was", () => {
    const a = { name: "a", prompt: "1" };
    const b = { name: "b", prompt: "2" };
    const c = { name: "c", prompt: "3" };
    expect(restorePreset([a, c], b, 1)).toEqual([a, b, c]);
    expect(restorePreset([a, c], b, 9)).toEqual([a, c, b]);
    // Saved again since: left as it is.
    expect(restorePreset([a, b], { name: "b", prompt: "new" }, 0)).toEqual([a, b]);
    const dlg = code("components/dialogs/PromptsDialog.tsx");
    expect(dlg).toContain('toast("Deleted “" + p.name + "”", {');
    expect(dlg).toContain("const back = restorePreset(loadUserPresets(), gone, at);");
  });

  it("Recently closed's Reopen says what it reopened", () => {
    useUi.setState({ aliases: { x: "Login fix" } } as never);
    expect(reopenedText("x")).toBe("Reopened Login fix");
    expect(reopenedText("")).toBe("Reopened session");
    // The row shows at the click (lib/sessionActions reopenFromList), and says so.
    expect(code("components/dialogs/RecentDialog.tsx")).toContain('void reopenFromList({ id: e.id, title: e.title || "" });');
    // A folder Reopen rebuilt says so instead (reopenRebuilt.test.ts).
    expect(code("lib/sessionActions.ts")).toContain('toast(inst?.rebuilt?.words || reopenedText(inst?.title || ent.title || ""));');
  });

  it("the delete question on Incoming › Scheduled is the shared ui/Confirm: Keep it / Delete, Keep it focused", () => {
    // Since T-055 the Schedule window's own inline question is gone: the tab
    // asks in ui/Confirm (T-006), whose way out is "Keep it" (KEEP_IT), as
    // every other delete question in 1.0 does (endSession.test.ts).
    const tab = code("components/work/ScheduledTab.tsx");
    const q = tab.slice(tab.indexOf('title={"Delete “" + askTpl.name + "”?"}'));
    expect(tab).toContain('import { Confirm } from "../ui/Confirm";');
    expect(q.slice(0, q.indexOf("</Confirm>"))).toMatch(/verb=\{busy \? "Deleting…" : "Delete"\}\s*destructive/);
    expect(q.slice(0, q.indexOf("</Confirm>"))).not.toContain("keepLabel");
    // Keep it has the first focus, never the dialog (where Enter deletes):
    // ui/Confirm's own initialFocus, on its Keep it button.
    expect(q.slice(0, q.indexOf("</Confirm>"))).toContain("initialFocus={KEEP_FOCUS}");
    expect(tab.split("initialFocus={KEEP_FOCUS}").length - 1).toBe(2);
    expect(tab).toContain('document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel")');
    expect(code("components/ui/Dialog.tsx")).toContain('className="ui-dlg-cancel"');
    expect(code("components/dialogs/TemplatesDialog.tsx")).not.toContain("tpl-confirm-no");
  });
});
