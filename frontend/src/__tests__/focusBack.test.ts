/** A dialog opened from a menu row hands focus back to the button that
 * opened the menu, not to the grid (SPEC §15.1; docs/qa/1.0-ux-sweep.md).
 *
 * The row that had focus when the dialog opened leaves the page with its
 * menu, so the dialog's own opener is gone by the time it closes. The open
 * floats register what had focus when they opened (focusBack.ts), and both
 * ui/Dialog and components/Modal fall back to that trigger. The walk runs
 * over stand-ins here (no DOM in vitest); the wiring is read from the
 * source. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";
import { focusBackTarget, openerBehind, trackFloat } from "../components/ui/focusBack";

type El = { name: string; isConnected: boolean; tagName: string; focus: () => void; parent?: El };
const el = (name: string, parent?: El): El => ({ name, isConnected: true, tagName: "DIV", focus: () => {}, parent });
const within = (root: El) => (x: El) => {
  for (let c: El | undefined = x; c; c = c.parent) if (c === root) return true;
  return false;
};

describe("focus after a dialog opened from a menu", () => {
  it("a menu row leads back to the menu's trigger", () => {
    const trigger = el("More");
    const menu = el("menu");
    const row = el("Prompts…", menu);
    const untrack = trackFloat<El>({ inside: within(menu), opener: () => trigger });
    const behind = openerBehind(row);
    untrack();
    expect(behind?.name).toBe("More");
    // The menu closed and took its row away: the dialog goes to the trigger.
    row.isConnected = false;
    expect(focusBackTarget(row, behind)?.name).toBe("More");
  });

  it("a submenu's row walks out to the first trigger", () => {
    const trigger = el("⋯");
    const menu = el("menu");
    const subRow = el("Move to", menu);
    const sub = el("submenu");
    const row = el("Other computer…", sub);
    const a = trackFloat<El>({ inside: within(menu), opener: () => trigger });
    const b = trackFloat<El>({ inside: within(sub), opener: () => subRow });
    expect(openerBehind(row)?.name).toBe("⋯");
    a();
    b();
  });

  it("an opener outside every float keeps its own way back", () => {
    const button = el("Rename");
    expect(openerBehind(button)).toBeNull();
    expect(focusBackTarget(button, null)?.name).toBe("Rename");
  });

  it("an opener still in the page wins (a popover that stays open)", () => {
    const row = el("row");
    const trigger = el("trigger");
    expect(focusBackTarget(row, trigger)?.name).toBe("row");
  });

  it("nothing usable: the body, or both gone", () => {
    const body = { ...el("body"), tagName: "BODY" };
    const gone = { ...el("gone"), isConnected: false };
    expect(focusBackTarget(body, null)).toBeNull();
    expect(focusBackTarget(gone, gone)).toBeNull();
  });

  it("a closed float is forgotten", () => {
    const menu = el("menu");
    const row = el("row", menu);
    trackFloat<El>({ inside: within(menu), opener: () => el("t") })();
    expect(openerBehind(row)).toBeNull();
  });

  it("ui/Dialog, components/Modal and every float use it", () => {
    const dialog = code("components/ui/Dialog.tsx");
    expect(dialog).toMatch(/behind\.current = openerBehind\(opener\.current\)/);
    expect(dialog).toMatch(/focusBackTarget\(from, fromBehind\)/);
    const modal = code("components/Modal.tsx");
    expect(modal).toMatch(/openerBehind\(el\)/);
    expect(modal).toMatch(/focusBackTarget\(prev, first\?\.behind\)/);
    expect(code("components/ui/placement.ts")).toMatch(/trackFloat<Element>\(/);
  });
});
