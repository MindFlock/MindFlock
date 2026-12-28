import { afterEach, describe, expect, it, vi } from "vitest";
import { askRow, clearRowHandoff, noteRowHandoff, rowHandedTo, rowHandoffKey, useRowHandoffAsk } from "../lib/rowHandoff";

// The node environment has no DOM: a document that keeps the one listener
// the module adds (a pointer press, in the capture phase).
let onPointer: ((e: Event) => void) | null = null;
vi.stubGlobal("document", {
  addEventListener: (type: string, fn: (e: Event) => void, capture: boolean) => {
    if (type === "pointerdown" && capture) onPointer = fn;
  },
  removeEventListener: () => {},
});
const pressOn = (inRow: boolean) =>
  onPointer!({ target: { closest: (sel: string) => (inRow && sel.startsWith("li.inst") ? {} : null) } } as unknown as Event);

afterEach(() => clearRowHandoff());

describe("rowHandoff: a row's keys after a click on it", () => {
  it("gives F2 and the Menu key back to the row the click came from", () => {
    noteRowHandoff("api-auth");
    expect(rowHandoffKey({ key: "F2" }, "api-auth")).toBe("rename");
    expect(rowHandoffKey({ key: "ContextMenu" }, "api-auth")).toBe("menu");
    expect(rowHandoffKey({ key: "F10", shiftKey: true }, "api-auth")).toBe("menu");
  });

  it("leaves every typing key, and every other function key, to the terminal", () => {
    noteRowHandoff("api-auth");
    for (const key of ["a", "Enter", " ", "Delete", "Backspace", "F1", "F3", "F10", "Escape"])
      expect(rowHandoffKey({ key }, "api-auth")).toBe(null);
    expect(rowHandoffKey({ key: "F2", ctrlKey: true }, "api-auth")).toBe(null);
    expect(rowHandoffKey({ key: "F2", shiftKey: true }, "api-auth")).toBe(null);
  });

  it("is nothing in another session's terminal, or with no row clicked", () => {
    expect(rowHandoffKey({ key: "F2" }, "api-auth")).toBe(null);
    noteRowHandoff("api-auth");
    expect(rowHandoffKey({ key: "F2" }, "db-migration")).toBe(null);
  });

  it("ends at a click anywhere that is not a row (into the terminal)", () => {
    noteRowHandoff("api-auth");
    pressOn(true);
    expect(rowHandedTo()).toBe("api-auth");
    pressOn(false);
    expect(rowHandedTo()).toBe("");
    expect(rowHandoffKey({ key: "F2" }, "api-auth")).toBe(null);
  });

  it("asks the row by name, once per key", () => {
    noteRowHandoff("api-auth");
    const n = useRowHandoffAsk.getState().n;
    askRow("rename");
    expect(useRowHandoffAsk.getState()).toMatchObject({ title: "api-auth", what: "rename", n: n + 1 });
    askRow("menu");
    expect(useRowHandoffAsk.getState()).toMatchObject({ what: "menu", n: n + 2 });
  });
});
