/** Every door to a page leaves Incoming and Settings (judge 3, daily
 * finding 3: Reports' tab did nothing from Incoming).
 *
 * Incoming and Settings are pages drawn OVER the view (the store's
 * `openDialog`), so a door that only changed the view left them on top:
 * Reports' tab, Alt+R onto Routes already under Incoming, and every page key
 * (they counted the page as a dialog and did nothing). The browser test that
 * walks all six pages by every door is tests/e2e/round8/test_r8_0_keys_and_places.py. */
import { beforeEach, describe, expect, it, vi } from "vitest";

// The keymap's guards read document.activeElement; the node environment has
// no DOM, so a body that holds nothing.
// The elements drawn: the pages' own roots carry `.modal` for their look.
let drawn: Array<{ id: string }> = [];
const el = (id: string) => ({
  id,
  hidden: false,
  hasAttribute: () => false,
  classList: { contains: () => false },
  closest: () => null,
  matches: (sel: string) => sel.split(",").some((s) => s.trim() === "#" + id),
});
vi.stubGlobal("document", {
  activeElement: null,
  body: null,
  querySelectorAll: () => drawn.map((d) => el(d.id)),
  getElementById: () => null,
  addEventListener: () => {},
});

import { useUi } from "../state/store";
import { KEYMAP, overlayOpen, overlayOverPages } from "../lib/keymap";
import { leavePageOver, openRoutesView, setView, shownPage, toggleView } from "../lib/viewMode";
import { openReports } from "../components/reports/address";

const row = (id: string) => KEYMAP.find((k) => k.id === id)!;

beforeEach(() => {
  drawn = [];
  useUi.getState().closeDialog();
  useUi.getState().setView("grid");
});

describe("a page over the view", () => {
  it("is the page shown, not the view under it", () => {
    useUi.getState().openDialogFor("intake");
    expect(shownPage()).toBe("incoming");
    useUi.getState().openDialogFor("settings");
    expect(shownPage()).toBe("settings");
    leavePageOver();
    expect(shownPage()).toBe("grid");
  });

  it("is left by Reports, from Incoming and from Settings", () => {
    for (const over of ["intake", "settings"] as const) {
      useUi.getState().openDialogFor(over);
      openReports();
      expect([useUi.getState().openDialog, useUi.getState().view], over).toEqual([null, "reports"]);
      useUi.getState().setView("grid");
    }
  });

  it("is left by Routes even when Routes is the view under it", () => {
    useUi.getState().setView("routes");
    useUi.getState().openDialogFor("intake");
    openRoutesView();
    expect([useUi.getState().openDialog, useUi.getState().view]).toEqual([null, "routes"]);
  });

  it("is left by every view door, and by Ctrl+Y (from Incoming, the loop's next is Routes)", () => {
    useUi.getState().openDialogFor("settings");
    setView("grid");
    expect(useUi.getState().openDialog).toBe(null);
    useUi.getState().openDialogFor("intake");
    toggleView();
    expect([useUi.getState().openDialog, useUi.getState().view]).toEqual([null, "routes"]);
  });

  it("is not a dialog to the page keys; a real dialog still is", () => {
    useUi.getState().openDialogFor("intake");
    expect(overlayOpen()).toBe(true);
    expect(overlayOverPages()).toBe(false);
    for (const id of ["routes", "decisions", "view"]) expect(row(id).when!(), id).toBe(true);
    // Its root is drawn with `.modal`: still a page.
    drawn = [{ id: "incoming-page" }];
    expect(overlayOverPages()).toBe(false);
    for (const id of ["routes", "decisions", "view"]) expect(row(id).when!(), id).toBe(true);
    // A menu open on top of it is not.
    drawn = [{ id: "incoming-page" }, { id: "a-menu" }];
    expect(overlayOverPages()).toBe(true);
    drawn = [];
    useUi.getState().openDialogFor("new-session");
    expect(overlayOverPages()).toBe(true);
    for (const id of ["routes", "decisions", "view"]) expect(row(id).when!(), id).toBe(false);
  });

  it("Alt+J goes to Needs you from Incoming, even over Needs you", () => {
    useUi.getState().openDecisions({ target: "" });
    useUi.getState().openDialogFor("intake");
    row("decisions").run({} as KeyboardEvent);
    expect([useUi.getState().openDialog, useUi.getState().view]).toEqual([null, "decisions"]);
    // On Needs you itself it is still the way back to Terminals.
    row("decisions").run({} as KeyboardEvent);
    expect(useUi.getState().view).toBe("grid");
  });
});
