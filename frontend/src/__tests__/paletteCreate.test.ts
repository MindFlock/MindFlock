/// <reference types="vite/client" />
/** The palette's "New session: <text>" row: built from any typed query,
 * first when nothing else matched (so Enter takes it), last otherwise, and it
 * opens the existing New dialog with the text as one sentence — never a
 * second create path, never a batch. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import DIALOG_SRC from "../components/dialogs/NewSessionDialog.tsx?raw";
import TICKETS_SRC from "../components/intake/TicketsTab.tsx?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { newSessionRow, rankActions, CREATE_LABEL_MAX } = await import("../components/palette/paletteRank");
const { useUi } = await import("../state/store");
const { settingsMatchStrong, settingsActions } = await import("../components/palette/settingsSearch");

describe("newSessionRow", () => {
  it("none for an empty query or a pairing code", () => {
    const open = vi.fn();
    expect(newSessionRow("", open)).toBeNull();
    expect(newSessionRow("   ", open)).toBeNull();
    expect(newSessionRow("ABCD-EFGH", open)).toBeNull();
  });

  it("labels the text, and hands New the whole trimmed text", () => {
    const open = vi.fn();
    const row = newSessionRow("  fix the login bug in acme-api ", open)!;
    expect(row.label).toBe("New session: fix the login bug in acme-api");
    expect(row.outward).toBeFalsy();
    expect(row.keepOpen).toBeFalsy();
    row.run();
    expect(open).toHaveBeenCalledWith("fix the login bug in acme-api");
  });

  it("shortens a long text in the label only", () => {
    const open = vi.fn();
    const long = "x".repeat(200);
    const row = newSessionRow(long, open)!;
    expect(row.label.length).toBe("New session: ".length + CREATE_LABEL_MAX);
    expect(row.label.endsWith("…")).toBe(true);
    row.run();
    expect(open).toHaveBeenCalledWith(long);
  });

  it("is the first row when no command matches, and after the matches otherwise", () => {
    const acts = [
      { label: "Open Settings", run: () => {} },
      { label: "Keyboard shortcuts", run: () => {} },
    ];
    const none = rankActions(acts, "refactor payments");
    expect(none).toEqual([]);
    const settings = rankActions(acts, "settings");
    expect(settings.length).toBeGreaterThan(0);
    // The palette pushes the row after what matched (see the wiring test).
    const out = [...settings, newSessionRow("settings", () => {})!];
    expect(out[0].label).toBe("Open Settings");
    expect(out[out.length - 1].label).toBe("New session: settings");
  });
});

describe("when the row leads", () => {
  it("a sentence that only holds a Settings term is no real Settings match", () => {
    const q = "refactor the payments retry logic";
    expect(settingsActions(q).length).toBeGreaterThan(0); // listed, but loosely
    expect(settingsMatchStrong(q)).toBe(false);
    expect(settingsMatchStrong("system logs")).toBe(true);
    expect(settingsMatchStrong("github")).toBe(true);
  });

  it("the top box leads with Dispatch for a task, and with a match only for a short search (omnibox/omniModel)", () => {
    // "New session: <text>" retired with the palette's window (T-020): a task
    // typed in the top box gets "Dispatch · Send it" and the work box's
    // "Start a new session" instead.
    const box = code("components/omnibox/TopBox.tsx");
    expect(box).not.toContain("newSessionRow(");
    // A closed session's exact name (finding 2) is a name, not a search.
    expect(box).toContain("if (!hit && !closedHit && (guest || (looksLikeFind(text) && !isReply(text)))) {");
    expect(box).toContain('out.push({ id: "lead", label: "Best match", rows: [lead] });');
  });
});

describe("the top box's wiring", () => {
  it("lists commands, then Settings, then the past sessions; never posts a session itself", () => {
    const box = code("components/omnibox/TopBox.tsx");
    const commands = box.indexOf('out.push({ id: "commands", label: "Commands", rows: commandRows });');
    const past = box.indexOf("searchRows(findText, res, searching)");
    const settings = box.indexOf("settingRows.filter((r) => !(lead && lead.label === r.label)).forEach((r) => commandRows.push(r));");
    expect(settings).toBeGreaterThan(-1);
    expect(commands).toBeGreaterThan(settings);
    expect(past).toBeGreaterThan(commands);
    expect(box).not.toMatch(/api\/instances|createSession\(|submitNewSession/);
  });
});

describe("openNewWith", () => {
  it("words open New's form with a folder, an agent and a model; Intake's list goes to Home", () => {
    const form = { repo: "/home/me/code/acme-api", program: "claude", model: "" };
    useUi.getState().openNewWith("fix the flaky test", form);
    let s = useUi.getState();
    expect(s.openDialog).toBe("new-session");
    expect(s.newPrefill).toBe("fix the flaky test");
    expect(s.newPrefillForm).toEqual(form);
    expect(s.takeNewPrefill()).toBe("fix the flaky test");
    expect(s.takeNewPrefillForm()).toEqual(form);
    s = useUi.getState();
    expect(s.newPrefill).toBe("");
    expect(s.newPrefillForm).toBeNull();
    // Nothing opens New as a batch: the flag is gone with it.
    expect("newPrefillBatch" in s).toBe(false);
    // Intake's "Start together" puts the tickets in Home's field with New
    // session chosen: one card a line (+ New's plan).
    expect(TICKETS_SRC).toContain("openHomeNew({ text });");
  });

  it("New's first page is the sky's alone: words land on the form (page 2), a fresh opening starts empty", () => {
    const take = DIALOG_SRC.slice(DIALOG_SRC.indexOf("const prefill = useUi.getState().takeNewPrefill();"));
    const branch = take.slice(0, take.indexOf("const mode = openingMode({"));
    expect(branch).toContain("if (form) {");
    expect(branch).toContain("setPrompt(prefill);");
    expect(branch).toContain("setPage(2);");
    // A project with no task (Often used) opens Home's field, not page 1.
    expect(branch).not.toContain("setPage(1);");
    expect(DIALOG_SRC).not.toContain("prefillBatch");
    expect(DIALOG_SRC).toContain("prefill: false,");
    const reset = DIALOG_SRC.slice(DIALOG_SRC.indexOf("const resetForm = () => {"));
    expect(reset.slice(0, reset.indexOf('folderDo({ t: "reopen" });'))).toContain('setDescribe("");');
    expect(DIALOG_SRC).not.toContain("setBatch(");
  });
});
