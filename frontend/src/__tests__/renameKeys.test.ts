/** F2 to rename while a terminal has the keyboard (judge 8 daily, finding
 * 7): after F2 the judge's new name and Enter went to the agent as a
 * message. SPEC §15.2 takes no F2 from a terminal, so F2 stays the
 * terminal's there, and the row's hint no longer says plain "(F2)". Right
 * after a click on a row the row takes F2 back (lib/rowHandoff); then every
 * key typed after it is the name box's, even when it comes before the box
 * is drawn (keys pressed at once, or while the page is busy): none reaches
 * the terminal. */

import { afterEach, describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

type Listener = (e: KeyboardEvent) => void;
const keydown = new Set<Listener>();
vi.stubGlobal("document", {
  addEventListener: (type: string, fn: Listener, capture: boolean) => {
    if (type === "keydown" && capture) keydown.add(fn);
  },
  removeEventListener: (type: string, fn: Listener, capture: boolean) => {
    if (type === "keydown" && capture) keydown.delete(fn);
  },
});

import {
  CATCH_MS,
  askRow,
  catchingFor,
  clearRowHandoff,
  noteRowHandoff,
  replayRenameKeys,
  rowHandoffKey,
  takeRenameKeys,
} from "../lib/rowHandoff";
import { RENAME_HINT } from "../components/sidebar/SidebarRow";

/** One key pressed with the terminal's textarea focused: the document's
 * capture listeners first, then the terminal unless a listener stopped it.
 * Returns what the terminal (the agent) got. */
const toAgent: string[] = [];
function press(key: string, target: { classList: { contains: (c: string) => boolean } } | null = null): void {
  let stopped = false;
  const e = {
    key,
    target,
    preventDefault: () => {},
    stopPropagation: () => {
      stopped = true;
    },
    stopImmediatePropagation: () => {
      stopped = true;
    },
  } as unknown as KeyboardEvent;
  for (const l of [...keydown]) l(e);
  if (!stopped) toAgent.push(key);
}
/** The terminal's key handler for F2 (lib/terminals): the row's, so it asks. */
function f2(session: string): void {
  if (rowHandoffKey({ key: "F2", type: "keydown" }, session) === "rename") askRow("rename");
  else toAgent.push("F2");
}

afterEach(() => {
  clearRowHandoff();
  toAgent.length = 0;
  vi.useRealTimers();
});

describe("after F2 the next keys are the name box's, never the agent's", () => {
  it("keys pressed at once after F2, before the name box is drawn, all go to it", () => {
    noteRowHandoff("api-docs");
    f2("api-docs");
    // The page is busy: the box is not drawn until every key has arrived.
    for (const k of ["s", "t", "a", "t", "s", "Enter"]) press(k);
    expect(toAgent).toEqual([]);
    // The box appears and takes them, in order: the name, then Enter saves.
    const keys = takeRenameKeys("api-docs");
    expect(keys).toEqual(["s", "t", "a", "t", "s", "Enter"]);
    expect(replayRenameKeys("api-docs", keys)).toEqual({ value: "stats", end: "save" });
    // Once taken, keys are the terminal's again.
    press("x");
    expect(toAgent).toEqual(["x"]);
  });

  it("once the box has the keyboard it types for itself, and the catch ends", () => {
    noteRowHandoff("api-docs");
    f2("api-docs");
    press("a");
    press("b", { classList: { contains: (c) => c === "title-edit" } });
    expect(catchingFor()).toBe("");
    // "b" was pressed in the box itself: not kept, it reached its target.
    expect(toAgent).toEqual(["b"]);
    expect(takeRenameKeys("api-docs")).toEqual([]);
  });

  it("a name box that never comes lets the keyboard go back after a while; nothing kept reaches the agent", () => {
    vi.useFakeTimers();
    vi.setSystemTime(1_000_000);
    noteRowHandoff("api-docs");
    f2("api-docs");
    press("q");
    vi.setSystemTime(1_000_000 + CATCH_MS + 1);
    press("w");
    expect(toAgent).toEqual(["w"]);
    expect(takeRenameKeys("api-docs")).toEqual([]);
  });

  it("the menu key keeps nothing; F2 with no row clicked is the terminal's, and nothing looks like a rename", () => {
    noteRowHandoff("api-docs");
    askRow("menu");
    press("a");
    expect(toAgent).toEqual(["a"]);
    clearRowHandoff();
    toAgent.length = 0;
    f2("api-docs");
    press("n");
    expect(toAgent).toEqual(["F2", "n"]);
    expect(catchingFor()).toBe("");
  });
});

describe("the kept keys, typed into the name box as it opens", () => {
  it("the first letter replaces the selected name; Backspace and Esc work as in the box", () => {
    expect(replayRenameKeys("api-docs", ["n", "e", "w"])).toEqual({ value: "new", end: null });
    expect(replayRenameKeys("api-docs", ["n", "e", "x", "Backspace", "w"])).toEqual({ value: "new", end: null });
    expect(replayRenameKeys("api-docs", ["Backspace"])).toEqual({ value: "", end: null });
    expect(replayRenameKeys("api-docs", ["n", "Escape", "x"])).toEqual({ value: "n", end: "cancel" });
    expect(replayRenameKeys("api-docs", ["Enter"])).toEqual({ value: "api-docs", end: "save" });
  });
});

describe("the wiring", () => {
  it("the row takes the kept keys as its name box appears, before any other key", () => {
    const row = code("components/sidebar/SidebarRow.tsx");
    expect(row).toContain("useLayoutEffect(() => {\n    if (!editing) return;\n    const keys = takeRenameKeys(title);");
    expect(row).toContain("ref={editBox}");
    expect(row).toContain("else if (!startRename(true)) takeRenameKeys(title);");
  });

  it("a terminal gives F2 to a row only when the row is drawn", () => {
    const term = code("lib/terminals.ts");
    expect(term).toContain('const forRow = handed === "rename" && !rowOnScreen(session || rowHandedTo()) ? null : handed;');
  });

  it("the row's hint says how F2 renames it", () => {
    expect(RENAME_HINT).toBe("Double-click to rename, or click the row and press F2");
    expect(code("components/sidebar/SidebarRow.tsx")).not.toContain('"Double-click to rename (F2)"');
  });
});
