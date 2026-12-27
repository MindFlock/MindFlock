/** Judge 2 D6: the selection bar shows on every view while sessions are
 * selected. On Routes the view's own tabs filled the lower bar's middle and a
 * selection had no actions; now the selection takes the middle and the tabs
 * fold into the ▾ beside it until the selection ends. */
import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { _resetBarItems, foldedAs, itemInContext, middleHolder, registerBarItem, barItem, type BarItemSpec } from "../components/bars/registry";
import { Bar } from "../components/bars/BarItem";

let held = false;
const fns = new Set<() => void>();
const store = { get: () => held, subscribe: (fn: () => void) => (fns.add(fn), () => void fns.delete(fn)) };

const tabs: BarItemSpec = {
  id: "t.routes.tabs",
  bar: "lower",
  zone: "middle",
  order: 10,
  label: "Routes tabs",
  view: "routes",
  render: () => createElement("span", { id: "t-tabs" }, "Saved · Running by itself · Canvas"),
  menuEntry: () => ({ id: "t.tabs", label: "Routes" }),
};
const sel: BarItemSpec = {
  id: "t.selection",
  bar: "lower",
  zone: "middle",
  order: 5,
  label: "Selection",
  takesMiddle: store,
  render: () => (held ? createElement("div", { id: "t-sel" }, "3 selected") : null),
};

describe("the selection bar is on every view", () => {
  it("the real one names no view and takes the middle while it is up", async () => {
    await import("../components/sidebar/SelectionBar");
    const it0 = barItem("lower.selection");
    expect(it0).toBeTruthy();
    expect(it0 && "view" in it0 ? it0.view : undefined).toBeUndefined();
    for (const view of ["terminals", "routes", "incoming", "needs-you", "reports", "session"] as const)
      expect(itemInContext(it0!, { view, session: null })).toBe(true);
    expect(it0 && it0.bar === "lower" ? typeof it0.takesMiddle?.get : "").toBe("function");
  });

  it("while the selection is up, a view's tabs fold into the ▾ and come back after", () => {
    held = false;
    expect(middleHolder([tabs, sel])).toBeNull();
    expect(foldedAs(tabs, 0, middleHolder([tabs, sel]))).toBeNull();
    held = true;
    expect(middleHolder([tabs, sel])).toBe("t.selection");
    expect(foldedAs(tabs, 0, "t.selection")).toBe("menu");
    // The holder itself is drawn as it is.
    expect(foldedAs(sel, 0, "t.selection")).toBeNull();
  });

  it("the drawn bar on Routes shows the selection and folds the tabs", () => {
    _resetBarItems();
    registerBarItem(tabs);
    registerBarItem(sel);
    held = false;
    const off = renderToStaticMarkup(createElement(Bar, { name: "lower", ctx: { view: "routes", session: null } }));
    expect(off).toContain('id="t-tabs"');
    expect(off).not.toContain('id="t-sel"');
    held = true;
    const on = renderToStaticMarkup(createElement(Bar, { name: "lower", ctx: { view: "routes", session: null } }));
    expect(on).toContain('id="t-sel"');
    expect(on).not.toContain('id="t-tabs"');
    expect(on).toContain('data-held="t.selection"');
    expect(on).toContain('aria-label="This view&#x27;s controls"');
    _resetBarItems();
  });
});
