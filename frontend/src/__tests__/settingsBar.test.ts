/** Judge 7 newcomer 10: Settings kept the Routes tabs on screen, with
 * "Running by itself" underlined. Over Settings the lower bar's view is
 * Settings: the view under it shows none of its own controls. */
import { describe, expect, it } from "vitest";
import { code } from "./sourceText";

describe("Settings shows no view's sub-tabs", () => {
  it("the lower bar reads Settings as its view", () => {
    expect(code("components/LowerBar.tsx")).toContain('page === "settings" ? "settings" : barViewOf(view)');
  });
  it("over Settings no view's own tabs are in context, and About this page has no card", async () => {
    await import("../components/routes/RoutesPage");
    const reg = await import("../components/bars/registry");
    const about = await import("../components/help/AboutPage");
    const ctx = { view: "settings" as const, session: null, overlay: false };
    const tabs = reg.barItem("lower.routes.tabs");
    expect(tabs).not.toBeNull();
    expect(reg.itemInContext(tabs!, ctx)).toBe(false);
    expect(reg.itemInContext(tabs!, { ...ctx, view: "routes" })).toBe(true);
    const middle = reg.barItems("lower").filter((i) => i.zone === "middle" && reg.itemInContext(i, ctx));
    expect(middle.map((i) => i.id)).toEqual([]);
    expect(about.pageOf("settings", "stack")).toBeNull();
  });
});
