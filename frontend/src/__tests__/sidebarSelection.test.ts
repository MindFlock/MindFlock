/** Selecting rows in the sidebar (components/sidebar/Selection, SPEC §5.2.1,
 * ledger S13, friction F12):
 *
 *  - a Ctrl, ⌘ or Shift click on ANY part of a row (a chip, a hover link such
 *    as Restart, the status icon) selects the row and nothing under the
 *    pointer sees the click: the list catches it on the way down;
 *  - a plain or Alt click, a click in a text field, a click in a menu the
 *    row portalled out of the list, a window row, a pending row and a gone
 *    peer's row are left alone;
 *  - Ctrl+A with the list focused selects every session row (windows out);
 *  - the list wires the three handlers.
 *
 * The suite runs under node (no DOM): small stand-ins carry what the
 * handlers read (closest / contains / matches / getAttribute). */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { useUi } from "../state/store";
import {
  isSelectClick,
  selectAllRows,
  selectTarget,
  selectableKeys,
  selectionClickCapture,
  selectionKeyDown,
  selectionMouseDownCapture,
} from "../components/sidebar/Selection";
import { code } from "./sourceText";

type Fake = {
  tagName: string;
  classes: string[];
  title?: string;
  parent: Fake | null;
  closest(sel: string): Fake | null;
  contains(o: unknown): boolean;
  matches(sel: string): boolean;
  getAttribute(n: string): string | null;
};

/** A fake element. `matches` honours the selector's `:not(.class)` parts,
 * which is all Selection asks of a row; `closest` finds the nearest li.inst
 * with a title. */
function el(tagName: string, classes: string[] = [], parent: Fake | null = null, title?: string): Fake {
  const self: Fake = {
    tagName,
    classes,
    title,
    parent,
    closest(sel) {
      for (let n: Fake | null = self; n; n = n.parent) {
        if (sel.startsWith("li.inst[data-title]") && n.tagName === "LI" && n.classes.includes("inst") && n.title)
          return n;
      }
      return null;
    },
    contains(o) {
      for (let n = o as Fake | null; n; n = n.parent) if (n === self) return true;
      return false;
    },
    matches(sel) {
      return !self.classes.some((c) => sel.includes(":not(." + c + ")"));
    },
    getAttribute(n) {
      return n === "data-title" ? self.title ?? null : null;
    },
  };
  return self;
}

const keys = (o: Partial<{ ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean }> = {}) => ({
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  altKey: false,
  ...o,
});

/** A list with one row: the row, its chip, its status icon, its Restart. */
function list(rowClasses: string[] = ["inst"]) {
  const ul = el("UL");
  const li = el("LI", rowClasses, ul, "api-auth");
  const row = el("DIV", ["inst-row"], li);
  return {
    ul,
    li,
    chip: el("BUTTON", ["lineage", "workers"], row),
    status: el("BUTTON", ["row-status"], row),
    restart: el("BUTTON", ["restart-link"], row),
    input: el("INPUT", ["title-edit"], row),
  };
}

function click(target: Fake, currentTarget: Fake, mods = keys()) {
  const e = {
    ...mods,
    target,
    currentTarget,
    preventDefault: vi.fn(),
    stopPropagation: vi.fn(),
  };
  return e;
}

beforeEach(() => {
  useUi.setState({ bulkSelected: new Set(), bulkAnchor: null, bulkMode: false, railOrder: [] });
});

describe("which clicks select", () => {
  it("Ctrl, ⌘ or Shift; never Alt, never a plain click", () => {
    expect(isSelectClick(keys({ ctrlKey: true }))).toBe(true);
    expect(isSelectClick(keys({ metaKey: true }))).toBe(true);
    expect(isSelectClick(keys({ shiftKey: true }))).toBe(true);
    expect(isSelectClick(keys())).toBe(false);
    expect(isSelectClick(keys({ ctrlKey: true, altKey: true }))).toBe(false);
  });

  it("a modifier-click on a chip, the status icon or a hover link lands on the row (F12)", () => {
    const l = list();
    for (const t of [l.chip, l.status, l.restart, l.li]) {
      expect(selectTarget(l.ul as unknown as Element, t as unknown as Element, keys({ metaKey: true }))).toBe("api-auth");
    }
  });

  it("leaves a plain click, a text field, a portalled menu and the non-session rows alone", () => {
    const l = list();
    const u = l.ul as unknown as Element;
    expect(selectTarget(u, l.chip as unknown as Element, keys())).toBe(null);
    expect(selectTarget(u, l.input as unknown as Element, keys({ ctrlKey: true }))).toBe(null);
    // A row's menu is portalled to <body>: React bubbles it through the row,
    // but it is not in the list.
    const menuRow = el("DIV", ["mf-menu-row"], el("BODY"));
    expect(selectTarget(u, menuRow as unknown as Element, keys({ ctrlKey: true }))).toBe(null);
    expect(selectTarget(u, null, keys({ ctrlKey: true }))).toBe(null);
    for (const cls of ["window-row", "is-pending", "peer-gone"]) {
      const w = list(["inst", cls]);
      expect(selectTarget(w.ul as unknown as Element, w.chip as unknown as Element, keys({ ctrlKey: true }))).toBe(null);
    }
  });
});

describe("the list's capture handler", () => {
  it("selects the row and stops the click before the chip under it", () => {
    const l = list();
    const e = click(l.chip, l.ul, keys({ ctrlKey: true }));
    selectionClickCapture(e as never);
    expect(e.preventDefault).toHaveBeenCalled();
    expect(e.stopPropagation).toHaveBeenCalled();
    expect([...useUi.getState().bulkSelected]).toEqual(["api-auth"]);
    expect(useUi.getState().bulkMode).toBe(true);
    // A second Ctrl+click on the status icon takes it out again.
    selectionClickCapture(click(l.status, l.ul, keys({ ctrlKey: true })) as never);
    expect(useUi.getState().bulkSelected.size).toBe(0);
  });

  it("Shift+click selects the run from the last pick", () => {
    useUi.setState({ railOrder: ["a", "\u0000logs", "b", "api-auth", "c"], bulkAnchor: "a", bulkSelected: new Set(["a"]) });
    const l = list();
    selectionClickCapture(click(l.restart, l.ul, keys({ shiftKey: true })) as never);
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "api-auth", "b"]);
  });

  it("lets a plain click through untouched", () => {
    const l = list();
    const e = click(l.chip, l.ul);
    selectionClickCapture(e as never);
    expect(e.stopPropagation).not.toHaveBeenCalled();
    expect(e.preventDefault).not.toHaveBeenCalled();
    expect(useUi.getState().bulkSelected.size).toBe(0);
  });

  it("a Shift press selects no text on its way to the click", () => {
    const l = list();
    const e = click(l.chip, l.ul, keys({ shiftKey: true }));
    selectionMouseDownCapture(e as never);
    expect(e.preventDefault).toHaveBeenCalled();
    const plain = click(l.chip, l.ul);
    selectionMouseDownCapture(plain as never);
    expect(plain.preventDefault).not.toHaveBeenCalled();
  });
});

describe("Ctrl+A", () => {
  it("selects every session on the list, windows left out", () => {
    expect(selectableKeys(["a", "\u0000logs", "b"])).toEqual(["a", "b"]);
    // A queued start (pending) or a gone peer's row: drawn, not selected.
    expect(selectableKeys(["a", "queued", "b"], new Set(["queued"]))).toEqual(["a", "b"]);
    useUi.setState({ railOrder: ["a", "\u0000logs", "b"] });
    expect(selectAllRows()).toBe(2);
    expect([...useUi.getState().bulkSelected].sort()).toEqual(["a", "b"]);
    expect(useUi.getState().bulkMode).toBe(true);
  });

  it("is the list's key, not a text field's, and not Ctrl+Shift+A", () => {
    useUi.setState({ railOrder: ["a", "b"] });
    const ev = (o: object) => ({ key: "a", ctrlKey: true, metaKey: false, altKey: false, shiftKey: false, target: { tagName: "LI" }, preventDefault: vi.fn(), stopPropagation: vi.fn(), ...o });
    const inInput = ev({ target: { tagName: "INPUT" } });
    selectionKeyDown(inInput as never);
    expect(inInput.preventDefault).not.toHaveBeenCalled();
    selectionKeyDown(ev({ shiftKey: true }) as never);
    expect(useUi.getState().bulkSelected.size).toBe(0);
    const onList = ev({ ctrlKey: false, metaKey: true });
    selectionKeyDown(onList as never);
    expect(onList.preventDefault).toHaveBeenCalled();
    expect(useUi.getState().bulkSelected.size).toBe(2);
  });
});

describe("wiring", () => {
  it("the session list spreads the selection handlers", () => {
    const SIDEBAR = code("components/sidebar/Sidebar.tsx");
    expect(SIDEBAR).toContain('import { selectionListProps } from "./Selection";');
    expect(SIDEBAR).toMatch(/<ul\s+id="instance-list"\s+\{\.\.\.selectionListProps\}/);
  });
});
