/// <reference types="vite/client" />
/** The palette's "New session: <text>" row: built from any typed query,
 * first when nothing else matched (so Enter takes it), last otherwise, and it
 * opens the existing New dialog with the text as one sentence — never a
 * second create path, never a batch. */

import { describe, expect, it, vi } from "vitest";
import PALETTE_SRC from "../components/palette/CommandPalette.tsx?raw";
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

  it("leads when no command or session matched and Settings only matched loosely; else goes last", () => {
    expect(PALETTE_SRC).toContain("const commandHits = out.length;");
    expect(PALETTE_SRC).toMatch(/if \(!commandHits && !settingsMatchStrong\(query\)\) out\.unshift\(create\);\s*else out\.push\(create\);/);
  });
});

describe("the palette's wiring", () => {
  it("adds the row after every match and before the past sessions, through openNewWith(…, {batch: false})", () => {
    const create = PALETTE_SRC.indexOf("const create = newSessionRow(query");
    const past = PALETTE_SRC.indexOf("for (const row of searchRows(query, res, searching))");
    const settings = PALETTE_SRC.indexOf("out.splice(direct, 0, ...settingsActions(query))");
    expect(create).toBeGreaterThan(settings);
    expect(past).toBeGreaterThan(create);
    expect(PALETTE_SRC).toContain("useUi.getState().openNewWith(text, { batch: false })");
    // No second create path: the palette never posts a session itself.
    expect(PALETTE_SRC).not.toMatch(/api\/instances|createSession\(|submitNewSession/);
  });
});

describe("openNewWith", () => {
  it("a sentence opens New fresh with it, not as a batch; Intake's list stays a batch", () => {
    useUi.getState().openNewWith("fix the flaky test", { batch: false });
    let s = useUi.getState();
    expect(s.openDialog).toBe("new-session");
    expect(s.newPrefill).toBe("fix the flaky test");
    expect(s.newPrefillBatch).toBe(false);
    expect(s.takeNewPrefill()).toBe("fix the flaky test");
    s = useUi.getState();
    expect(s.newPrefill).toBe("");
    expect(s.newPrefillBatch).toBe(false);
    useUi.getState().openNewWith("SC-1\nSC-2");
    expect(useUi.getState().newPrefillBatch).toBe(true);
    useUi.getState().takeNewPrefill();
    // Intake's caller is unchanged (a batch by default).
    expect(TICKETS_SRC).toContain("useUi.getState().openNewWith(text);");
  });

  it("the dialog reads the flag before the take and starts a batch only for a batch prefill", () => {
    const flag = DIALOG_SRC.indexOf("prefillBatch.current = useUi.getState().newPrefillBatch;");
    const take = DIALOG_SRC.indexOf("const prefill = useUi.getState().takeNewPrefill();");
    expect(flag).toBeGreaterThan(0);
    expect(take).toBeGreaterThan(flag);
    expect(DIALOG_SRC).toContain("resetForm(prefill);");
    expect(DIALOG_SRC).toContain("setBatch(!!prefill && prefillBatch.current);");
  });
});
