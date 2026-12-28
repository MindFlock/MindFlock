/** Judge 5 daily 8: in New, after a route was picked by keyboard (More →
 * "test" → Enter) the focus stayed on the route chip, and Enter opened the
 * picker again although the dialog says Enter starts. After a route, agent,
 * folder, account or computer is picked, the focus goes back to the text. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), instApi: vi.fn(), ApiError: class extends Error {} }));

const { backToText, entriesBackToText, PICK_ROWS } = await import("../components/work/NewWorkWindow");

/** A stand-in for an element: whether it sits in the chip or route row. */
const el = (inRows: boolean) => ({ closest: (sel: string) => (sel === PICK_ROWS && inRows ? {} : null) });
function fakeDoc(active: unknown) {
  const body = {};
  return { body, activeElement: active === "body" ? body : active } as unknown as Document;
}
function fakeBox() {
  return { isConnected: true, focus: vi.fn() } as unknown as HTMLTextAreaElement & { focus: ReturnType<typeof vi.fn> };
}

describe("a pick in New goes back to the text", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("from the chip that kept the focus, or from nowhere, the text takes it once the menu has closed", () => {
    for (const active of [el(true), "body", null]) {
      const box = fakeBox();
      backToText(box, fakeDoc(active));
      expect(box.focus).not.toHaveBeenCalled();
      vi.runAllTimers();
      expect(box.focus).toHaveBeenCalledWith({ preventScroll: true });
    }
  });

  it("a pick that opened something else (a dialog, the folder browser) keeps its focus", () => {
    const box = fakeBox();
    backToText(box, fakeDoc(el(false)));
    vi.runAllTimers();
    expect(box.focus).not.toHaveBeenCalled();
  });

  it("every menu row's pick goes back, a toggle that stays open and a group do not, a submenu's rows do", () => {
    const box = fakeBox();
    const picked: string[] = [];
    const entries = entriesBackToText(
      [
        { kind: "group", label: "Agents" },
        { label: "Codex", onSelect: () => picked.push("codex") },
        { label: "Ask each time", keepOpen: true, onSelect: () => picked.push("toggle") },
        { label: "More", submenu: [{ label: "Aider", onSelect: () => picked.push("aider") }] },
      ],
      () => box
    );
    const run = (i: number) => (entries[i] as { onSelect?: () => void }).onSelect?.();
    vi.stubGlobal("document", fakeDoc(el(true)));
    run(1);
    vi.runAllTimers();
    expect(picked).toEqual(["codex"]);
    expect(box.focus).toHaveBeenCalledTimes(1);
    run(2);
    vi.runAllTimers();
    expect(box.focus).toHaveBeenCalledTimes(1);
    ((entries[3] as { submenu: { onSelect(): void }[] }).submenu[0]).onSelect();
    vi.runAllTimers();
    expect(picked).toEqual(["codex", "toggle", "aider"]);
    expect(box.focus).toHaveBeenCalledTimes(2);
    expect(entries[0]).toEqual({ kind: "group", label: "Agents" });
    vi.unstubAllGlobals();
  });

  it("the route, agent, account, folder and computer chips all do it", () => {
    const w = code("components/work/NewWorkWindow.tsx");
    expect(w).toContain("<RoutePickerView value={p.route} onChange={(id) => (p.onRoute(id), backToText(boxRef.current))}");
    for (const k of ["agent", "account", "folder", "computer"]) expect(w).toContain(`entries={entriesBackToText(p.${k}.entries, box)}`);
    expect(w).toContain('<div className="nw-chips" id="new-chips">');
    expect(w).toContain('<div className="nw-route" id="new-route-row">');
  });
});
