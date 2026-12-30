/** A dialog never changes the page behind it (judge 7 newcomer 6):
 * Incoming › Scheduled › Schedule a task opened New over Routes › Running
 * by itself, and closed with no word, leaving you there. Now the page a
 * dialog opens over stays drawn behind it and is back when it closes, and
 * the schedule says "Scheduled: tonight at 9:00 PM" with Undo and Open. */

import { beforeEach, describe, expect, it, vi } from "vitest";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
const said: string[] = [];
vi.mock("../lib/toast", () => ({ toast: (m: string) => said.push(m), retractToast: () => {}, looksLikeError: () => false }));

const { useUi, pageShown, pageUnderFor } = await import("../state/store");
const { scheduledLine } = await import("../components/work/quickSchedule");
const { scheduledActions } = await import("../components/work/scheduledToast");
const { code } = await import("./sourceText");

describe("the page under a dialog", () => {
  beforeEach(() => useUi.setState({ openDialog: null, dialogTarget: null, pageUnder: null }));

  it("New over Incoming › Scheduled keeps Incoming drawn, and closing it lands back there", () => {
    const ui = useUi.getState();
    ui.openDialogFor("intake", "scheduled");
    ui.openDialogFor("new-session", "schedule");
    let s = useUi.getState();
    expect(s.openDialog).toBe("new-session");
    expect(pageShown(s)).toEqual({ name: "intake", target: "scheduled" });
    s.closeDialog();
    s = useUi.getState();
    expect(s.openDialog).toBe("intake");
    expect(s.dialogTarget).toBe("scheduled");
    expect(s.pageUnder).toBeNull();
  });

  it("the same over Settings; a dialog over a dialog keeps the page under it", () => {
    const s = { openDialog: "new-session" as const, dialogTarget: null, pageUnder: { name: "settings" as const, target: "general" } };
    expect(pageUnderFor({ openDialog: "settings", dialogTarget: "general", pageUnder: null }, "new-session")).toEqual({ name: "settings", target: "general" });
    expect(pageUnderFor(s, "templates")).toEqual({ name: "settings", target: "general" });
  });

  it("a page opening, the top box (its rows go places) and a dialog over a view keep none", () => {
    expect(pageUnderFor({ openDialog: "new-session", dialogTarget: null, pageUnder: { name: "intake", target: null } }, "settings")).toBeNull();
    expect(pageUnderFor({ openDialog: "intake", dialogTarget: null, pageUnder: null }, "palette")).toBeNull();
    expect(pageUnderFor({ openDialog: null, dialogTarget: null, pageUnder: null }, "new-session")).toBeNull();
    useUi.getState().openDialogFor("new-session");
    useUi.getState().closeDialog();
    expect(useUi.getState().openDialog).toBeNull();
  });

  it("New opened with words (openNewWith) over Incoming keeps it too; a door to a view leaves it", () => {
    useUi.getState().openDialogFor("intake", "scheduled");
    useUi.getState().openNewWith("Update the dependencies", { repo: "/home/me/code/acme-api", program: "claude", model: "" });
    expect(pageShown(useUi.getState())?.name).toBe("intake");
    useUi.getState().showSky();
    expect(pageShown(useUi.getState())).toBeNull();
  });

  it("Incoming, Settings and the lower bar draw from the page shown, not only the open dialog", () => {
    expect(code("components/work/IncomingTab.tsx")).toContain('const open = useUi((s) => pageShown(s)?.name === "intake");');
    expect(code("components/settings/SettingsSlot.tsx")).toContain('const open = useUi((s) => pageShown(s)?.name === "settings");');
    expect(code("components/settings/SettingsPage.tsx")).toContain('const open = useUi((s) => pageShown(s)?.name === "settings");');
    expect(code("components/LowerBar.tsx")).toContain('const incomingOpen = useUi((s) => pageShown(s)?.name === "intake");');
    // A session started from New goes to its work, as before.
    expect(code("components/dialogs/NewSessionDialog.tsx")).toMatch(/draftSpent\.current = true;\s*closeDialog\(\);\s*leavePageOver\(\);/);
  });
});

describe("the scheduled toast", () => {
  const now = new Date(2026, 11, 28, 15, 0);
  it("says when, in the person's clock", () => {
    expect(scheduledLine({ days: "once", at: "21:00", date: "2026-12-28" }, { now, h12: false })).toBe("Scheduled: tonight at 21:00");
    expect(scheduledLine({ days: "once", at: "21:00", date: "2026-12-28" }, { now, h12: true })).toBe("Scheduled: tonight at 9:00 PM");
    expect(scheduledLine({ days: "weekdays", at: "09:00" }, { now, h12: false })).toBe("Scheduled: every weekday at 09:00");
  });
  it("Undo takes back exactly the templates the server saved; Open shows Incoming › Scheduled", async () => {
    const calls: Array<[string, unknown]> = [];
    const dapi = (async (path: string, opts?: unknown) => (calls.push([path, opts]), {})) as never;
    const a = scheduledActions(["Update the dependencies 2"], dapi, false);
    expect(a.action?.label).toBe("Undo");
    expect(a.link.label).toBe("Open");
    a.action!.onClick();
    await new Promise((r) => setTimeout(r, 0));
    expect(calls).toEqual([["/api/templates/Update%20the%20dependencies%202", { method: "DELETE" }]]);
    expect(said).toContain("Not scheduled. It is off Scheduled");
    useUi.setState({ openDialog: null, dialogTarget: null, pageUnder: null });
    a.link.onClick();
    expect(useUi.getState().openDialog).toBe("intake");
    expect(useUi.getState().dialogTarget).toBe("scheduled");
  });
  it("New and the top box both say it that way", () => {
    expect(code("components/dialogs/NewSessionDialog.tsx")).toContain("toast(scheduledLine(sched), { message: name, ...scheduledActions(saved, dapi, !device) });");
    expect(code("components/work/WorkBox.tsx")).toContain('toast(scheduledLine(schedule), { message: name + " · in " + folderNow.name, ...scheduledActions([name], api, true) });');
  });
});
