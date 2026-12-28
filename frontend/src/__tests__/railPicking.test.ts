/** Judge 5 daily 9: picking several sessions was shaky. A plain click on a
 * row then ⌘-click on another did not include the first; and the list
 * reordered under a ⌘-click when a session started. The plainly clicked row
 * counts as the first pick (⌘ and Shift alike), and the rail holds its order
 * while rows are picked, catching up when the picking ends. */

import { beforeEach, describe, expect, it } from "vitest";
import { useUi, firstPick } from "../state/store";
import { holdOrder } from "../components/sidebar/ordering";
import { code } from "./sourceText";

const picked = () => [...useUi.getState().bulkSelected].sort();

describe("a plain click, then ⌘- or Shift-click", () => {
  beforeEach(() => {
    useUi.getState().setBulkMode(false);
    useUi.setState({ railOrder: ["a", "\u0000verify:x", "b", "c", "d"], focused: null, railClicked: null });
  });

  it("⌘-click after a plain click on another row picks both", () => {
    useUi.setState({ focused: "a", railClicked: "a" });
    useUi.getState().pickRow("c", false);
    expect(picked()).toEqual(["a", "c"]);
    expect(useUi.getState().bulkMode).toBe(true);
    // The next ⌘-click adds as before; the plain row is not added twice.
    useUi.getState().pickRow("d", false);
    expect(picked()).toEqual(["a", "c", "d"]);
  });

  it("Shift-click after a plain click takes the range from that row", () => {
    useUi.setState({ focused: "b", railClicked: "b" });
    useUi.getState().pickRow("d", true);
    expect(picked()).toEqual(["b", "c", "d"]);
  });

  it("⌘-click on the plainly clicked row itself picks just it; with nothing focused, just the row", () => {
    useUi.setState({ focused: "b", railClicked: "b" });
    useUi.getState().pickRow("b", false);
    expect(picked()).toEqual(["b"]);
    useUi.getState().setBulkMode(false);
    useUi.setState({ focused: null });
    useUi.getState().pickRow("c", false);
    expect(picked()).toEqual(["c"]);
  });

  it("a session MindFlock focused by itself is not a pick: three ⌘-clicks pick three", () => {
    for (const railClicked of [null, "d"]) {
      useUi.getState().setBulkMode(false);
      useUi.setState({ focused: "a", railClicked });
      for (const t of ["b", "c"]) useUi.getState().pickRow(t, false);
      expect(picked()).toEqual(["b", "c"]);
    }
  });

  it("firstPick: only when nothing is picked yet, and only a session on the rail", () => {
    const rail = ["a", "b", "\u0000verify:x"];
    expect(firstPick(new Set(), "a", "b", rail)).toBe("a");
    expect(firstPick(new Set(["b"]), "a", "b", rail)).toBe("");
    expect(firstPick(new Set(), "b", "b", rail)).toBe("");
    expect(firstPick(new Set(), "gone", "b", rail)).toBe("");
    expect(firstPick(new Set(), "\u0000verify:x", "b", rail)).toBe("");
    expect(firstPick(new Set(), null, "b", rail)).toBe("");
  });
});

describe("the rail holds still while rows are picked", () => {
  it("holdOrder keeps the order from when picking began; a new session goes to the end, a closed one leaves", () => {
    const start = holdOrder(null, ["a", "b", "c"]);
    expect(start).toEqual(["a", "b", "c"]);
    // A session starts and the live order would put it first; flaky moves up.
    expect(holdOrder(start, ["new", "c", "a", "b"])).toEqual(["a", "b", "c", "new"]);
    expect(holdOrder(["a", "b", "c", "new"], ["new", "a", "c"])).toEqual(["a", "c", "new"]);
  });

  it("the sorts' freeze includes picking, and the rail's order is held until it ends", () => {
    const bar = code("components/sidebar/Sidebar.tsx");
    expect(bar).toContain("const selecting = useUi((s) => s.bulkSelected.size > 0);");
    expect(bar).toContain("const listHeld = useHeldFlag(overList || keysInList || !!dragging || selecting, LIST_HOLD_MS);");
    expect(bar).toContain("heldKeys.current = selecting ? holdOrder(heldKeys.current, liveKeys) : null;");
    expect(bar).toContain("const railKeys = heldKeys.current ?? liveKeys;");
  });
});
