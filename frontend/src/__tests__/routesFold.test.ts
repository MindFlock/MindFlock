// Judge 6 newcomer 6: Routes showed 18 built-in routes to someone with none
// of their own, "Ticket to merge" open with 10 stops. While the person has no
// route of their own, the few they use first show and the rest fold under
// "More built-in routes (N)"; opening it is remembered; a search and the
// pickers still find every one.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { FlightPlan } from "../lib/flights";
import { FIRST_ROUTES, MORE_KEY, RouteListView, firstShownRoute, foldBuiltIns, hasOwnRoute, routeListGroups } from "../components/routes/RouteList";
import { routePickerItems } from "../components/routes/RoutePicker";
import { code } from "./sourceText";

const plan = (id: string, name: string, over: Partial<FlightPlan> = {}): FlightPlan =>
  ({ id, name, description: "", builtin: true, trigger: { kind: "manual", schedule: null, paused: false }, session: {}, steps: [{ id: "a", title: "Agent works" }], updated: 0, ...over }) as unknown as FlightPlan;

const BUILT = [
  plan("builtin:ticket", "Ticket to merge"),
  plan("builtin:pr", "Pull request"),
  plan("builtin:schedule", "Work, then open a PR"),
  plan("builtin:verify", "Verify on live"),
  plan("builtin:nightly", "Nightly chores"),
  plan("builtin:lane-commit", "Commit", { lane: "commit" } as Partial<FlightPlan>),
  plan("builtin:lane-push", "Push", { lane: "push" } as Partial<FlightPlan>),
  plan("builtin:lane-pr", "Open a PR", { lane: "pr" } as Partial<FlightPlan>),
  plan("builtin:lane-merge", "Merge when green", { lane: "merge" } as Partial<FlightPlan>),
];
const MINE = plan("p_1", "My route", { builtin: false });

const view = (plans: FlightPlan[], extra: Record<string, unknown> = {}) =>
  renderToStaticMarkup(
    createElement(RouteListView, { plans, picked: "", onPick() {}, onBlank() {}, onDescribe() {}, onDuplicate() {}, initialMoreOpen: false, ...extra })
  );

describe("a newcomer's built-in routes", () => {
  it("the first few, in order: Commit, Push, Open a PR, Work then open a PR; the rest folded", () => {
    expect(FIRST_ROUTES).toEqual(["builtin:lane-commit", "builtin:lane-push", "builtin:lane-pr", "builtin:schedule"]);
    expect(hasOwnRoute(BUILT)).toBe(false);
    const f = foldBuiltIns(routeListGroups(BUILT, "").more, { own: false, query: "" });
    expect(f.first.map((p) => p.name)).toEqual(["Commit", "Push", "Open a PR", "Work, then open a PR"]);
    expect(f.folded.map((p) => p.name)).toEqual(["Ticket to merge", "Pull request", "Verify on live", "Nightly chores", "Merge when green"]);
  });

  it("the list draws them and one fold line with the count", () => {
    const html = view(BUILT);
    expect(html).toContain('data-route="builtin:lane-commit"');
    expect(html).not.toContain('data-route="builtin:ticket"');
    expect(html).toContain('class="re-list-more" aria-expanded="false"');
    expect(html).toContain("More built-in routes (5)");
    // Opened: every one.
    const open = view(BUILT, { initialMoreOpen: true });
    expect(open).toContain('data-route="builtin:ticket"');
    expect(open).toContain('aria-expanded="true"');
  });

  it("a search lists every match, folded or not", () => {
    const html = view(BUILT, { initialQuery: "ticket" });
    expect(html).toContain('data-route="builtin:ticket"');
    expect(html).not.toContain("More built-in routes");
  });

  it("the picked route is never hidden in the fold", () => {
    expect(view(BUILT, { picked: "builtin:ticket" })).toContain('data-route="builtin:ticket"');
  });

  it("with a route of their own nothing folds", () => {
    const html = view([...BUILT, MINE]);
    expect(html).toContain('data-route="builtin:ticket"');
    expect(html).not.toContain("More built-in routes");
  });

  it("opens on Commit, not a folded 10-stop route; with a route of their own, as before", () => {
    expect(firstShownRoute(BUILT)?.id).toBe("builtin:lane-commit");
    expect(firstShownRoute([...BUILT, MINE])?.id).toBe("builtin:ticket");
    expect(code("components/routes/RouteEditor.tsx")).toContain("const plan = list.find((p) => p.id === picked) || firstShownRoute(list);");
  });

  it("opening the fold is remembered in this browser", () => {
    const src = code("components/routes/RouteList.tsx");
    expect(MORE_KEY).toBe("mf.routes.more-open");
    expect(src).toContain("storeMoreOpen(!showFolded);");
    expect(src).toContain("useState(() => props.initialMoreOpen ?? moreOpenStored())");
  });

  it("the pickers still list every route", () => {
    expect(code("components/routes/RoutePicker.tsx")).not.toContain("foldBuiltIns");
    const items = routePickerItems(BUILT);
    expect(items.chips.length + items.more.length).toBeGreaterThanOrEqual(BUILT.length);
  });
});
