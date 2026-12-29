/** Routes for a newcomer (judge 4, finding 10): the stop picker names a
 * stop as the stop will be called once added; the route's name shows a
 * pencil; New's route picker lists Your routes first, under headings; Just
 * the agent carries no lone "0"; a Start from New on the Routes page shows
 * the run (Running by itself, its row), not the editor.
 * The vitest environment is node: components render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("../lib/sessionActions", async (orig) => ({ ...((await orig()) as object), selectSession: () => {} }));

const { catalogCards, filterKinds, stopCardName } = await import("../lib/stopCatalog");
const { JUST_THE_AGENT, OTHER_ROUTES, RoutePickerView, YOUR_ROUTES, routePickerItems } = await import("../components/routes/RoutePicker");
const { PLANS, plan, step } = await import("../components/routes/routePickerFixtures");
const { showStartedRun, useRunningFocus } = await import("../lib/routesPick");
const { useRoutesTab, waitForRunRow } = await import("../components/routes/RoutesPage");
const { useUi } = await import("../state/store");
const { queryClient } = await import("../state/queries");
const { code } = await import("./sourceText");

const kind = (k: string, label: string, title: string, family = "work") => ({ kind: k, label, default_title: title, summary: label + " does it", actor: "mf", family, fields: [] });

describe("the stop picker says the name the stop gets", () => {
  const KINDS = [kind("test", "Test", "Run the tests"), kind("review", "Review", "Second opinion"), kind("ship", "Ship", "Push", "ship"), kind("you", "Wait for me", "Check it", "people")];

  it("each card is named by the stop's default title", () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const c = catalogCards(KINDS as any, [], "");
    expect(c.blocks.map((b) => b.name)).toEqual(expect.arrayContaining(["Run the tests", "Second opinion", "Push", "Check it"]));
    expect(c.blocks.map((b) => b.name)).not.toContain("Test");
  });

  it("a title that only repeats the label keeps the palette's word; the filter finds a stop by its title", () => {
    expect(stopCardName({ kind: "you", label: "You", default_title: "You" })).toBe("Wait for me");
    expect(stopCardName({ kind: "wait", label: "Wait" })).toBe("Wait");
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(filterKinds(KINDS as any, "second opinion").map((k) => k.kind)).toEqual(["review"]);
  });
});

describe("the route's name looks editable", () => {
  it("the name field sits in a label with a pencil after it", () => {
    const src = code("components/routes/RouteEditor.tsx");
    // A one-line textarea, so a long name wraps instead of being cut.
    expect(src).toMatch(/<label className="re-title-edit" title="Rename this route">[\s\S]{0,200}<textarea\s+className="re-title re-title-input"/);
    expect(src).toMatch(/<Icon name="edit" size=\{14\} className="re-title-pencil" \/>\s*<\/label>/);
  });
});

describe("New's route picker", () => {
  it("lists your routes first in More, under Your routes, then Ready-made", () => {
    const { more } = routePickerItems(PLANS);
    expect(more.map((m) => [m.label, m.group])).toEqual([
      ["Nightly chores", YOUR_ROUTES],
      ["Pull request", OTHER_ROUTES],
    ]);
  });

  it("heads nothing when every route in More is of one kind", () => {
    const mine = [plan("p_a", "Alpha", [step("s1", "agent", "A")]), plan("p_b", "Beta", [step("s1", "agent", "A")])];
    expect(routePickerItems(mine).more.map((m) => m.group)).toEqual([undefined, undefined]);
  });

  it("puts no lone 0 on Just the agent when there is no starred route", () => {
    const none = PLANS.map((p) => ({ ...p, starred: false }));
    const { chips } = routePickerItems(none);
    expect(chips).toHaveLength(1);
    expect(chips[0].id).toBe(JUST_THE_AGENT);
    expect(chips[0].digit).toBeUndefined();
    const out = renderToStaticMarkup(h(RoutePickerView, { value: JUST_THE_AGENT, onChange: () => {}, plans: none }));
    expect(out).not.toContain("ui-chip-n");
    expect(out).not.toContain('aria-keyshortcuts="0"');
  });

  it("keeps 0, 1, 2… when there are starred routes", () => {
    const out = renderToStaticMarkup(h(RoutePickerView, { value: JUST_THE_AGENT, onChange: () => {}, plans: PLANS }));
    expect(out).toContain('aria-keyshortcuts="0"');
    expect(out).toContain('aria-keyshortcuts="1"');
  });

  it("the list draws an item's group as a heading where the group changes", () => {
    const src = code("components/ui/Picker.tsx");
    expect(src).toMatch(/e\.item\.group && !q\.trim\(\) && \(before\?\.kind !== "item" \|\| before\.item\.group !== e\.item\.group\)/);
  });
});

describe("Start from New on the Routes page shows the run", () => {
  beforeEach(() => {
    useRoutesTab.setState({ tab: "saved", savedId: "p_mine" });
    useRunningFocus.setState({ title: "", n: 0 });
  });

  it("on Routes, a session started on a route opens Running by itself, and its row once the list has it", async () => {
    useUi.setState({ view: "routes" });
    let reads = 0;
    const spy = vi.spyOn(queryClient, "refetchQueries").mockImplementation(async () => {
      reads++;
      // The create answered 202: the row comes on the third read.
      queryClient.setQueryData(["unattended-running"], { rows: reads >= 3 ? [{ id: "r1", group: "route", title: "fix-clock", state: "running" }] : [] });
    });
    expect(showStartedRun("fix-clock", "p_mine")).toBe(true);
    expect(useRoutesTab.getState().tab).toBe("running");
    await vi.waitFor(() => expect(useRunningFocus.getState()).toMatchObject({ title: "fix-clock", n: 1 }), { timeout: 3000 });
    expect(reads).toBe(3);
    spy.mockRestore();
  });

  it("never asks for a row the list does not have (the page would go to the terminal)", async () => {
    useUi.setState({ view: "routes" });
    useRoutesTab.setState({ tab: "running" });
    const spy = vi.spyOn(queryClient, "refetchQueries").mockImplementation(async () => void queryClient.setQueryData(["unattended-running"], { rows: [] }));
    expect(await waitForRunRow("ghost", 1, 3)).toBe(false);
    expect(spy).toHaveBeenCalledTimes(3);
    expect(useRunningFocus.getState().n).toBe(0);
    spy.mockRestore();
  });

  it("Just the agent, or any other page, is left alone", () => {
    useUi.setState({ view: "routes" });
    expect(showStartedRun("plain", "none")).toBe(false);
    expect(showStartedRun("plain", "")).toBe(false);
    useUi.setState({ view: "grid" });
    expect(showStartedRun("fix-clock", "p_mine")).toBe(false);
    expect(useRoutesTab.getState().tab).toBe("saved");
    expect(useRunningFocus.getState().n).toBe(0);
  });

  it("New's create asks for it before it selects the session", () => {
    const src = code("lib/newSessionSubmit.ts");
    expect(src).toMatch(/else if \(!made\.route\?\.error && showStartedRun\(inst\.title, route\)\) selectSession\(inst\.title, \{ noKeyboard: true \}\);\s*else selectSession\(inst\.title\);/);
  });
});
