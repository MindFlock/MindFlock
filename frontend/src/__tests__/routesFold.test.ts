// Routes › Saved's list, calm (the owner, 29 Dec: "the routes page looks
// busy"): each route once, your own first, the built-in ones under a shut
// "Ready-made (N)" fold that opens when you search, when you have none of
// your own, or when the picked route is in it. A newcomer (judge 6
// newcomer 6) sees the few they use first at the top of Ready-made.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { FlightPlan } from "../lib/flights";
import { FIRST_ROUTES, READY_MADE, RouteListView, firstShownRoute, hasOwnRoute, readyOpen, routeListGroups } from "../components/routes/RouteList";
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
// Your own route with the same name as a built-in one, shown in New.
const MY_TICKET = plan("p_2", "Ticket to merge", { builtin: false, starred: true, order: 1 } as Partial<FlightPlan>);

const view = (plans: FlightPlan[], extra: Record<string, unknown> = {}) =>
  renderToStaticMarkup(createElement(RouteListView, { plans, picked: "", onPick() {}, onBlank() {}, onDescribe() {}, onDuplicate() {}, ...extra }));

describe("each route once: yours first, ready-made folded", () => {
  it("your routes and the ready-made ones never share a route", () => {
    const g = routeListGroups([...BUILT, MINE, MY_TICKET], "");
    expect(g.yours.map((p) => p.id)).toEqual(["p_2", "p_1"]);
    expect(g.ready.map((p) => p.id)).not.toContain("p_2");
    expect(g.ready.length).toBe(BUILT.length);
  });

  it("with a route of your own the fold is shut: Ready-made (N), no built-in row", () => {
    const html = view([...BUILT, MINE]);
    expect(html).toContain('data-route="p_1"');
    expect(html).not.toContain('data-route="builtin:ticket"');
    expect(html).toContain('class="re-list-more" aria-expanded="false"');
    expect(html).toContain(READY_MADE + " (9)");
    expect(html.indexOf('data-route="p_1"')).toBeLessThan(html.indexOf(READY_MADE));
    // Opened: every one.
    const open = view([...BUILT, MINE], { initialReadyOpen: true });
    expect(open).toContain('data-route="builtin:ticket"');
    expect(open).toContain('aria-expanded="true"');
  });

  it("a starred route has a small star, not a heading of its own", () => {
    const html = view([...BUILT, MY_TICKET]);
    expect(html).not.toContain("Shown in New</h2>");
    expect(html).toMatch(/data-route="p_2"[\s\S]*?aria-label="Shown in New"/);
    // The built-in "Ticket to merge" is folded: the name is on screen once.
    expect(html.match(/>Ticket to merge</g)?.length).toBe(1);
  });

  it("a search opens the fold and lists every match", () => {
    const html = view([...BUILT, MINE], { initialQuery: "ticket" });
    expect(html).toContain('data-route="builtin:ticket"');
    expect(html).toContain('aria-expanded="true"');
  });

  it("the picked route is never hidden in the fold", () => {
    expect(view([...BUILT, MINE], { picked: "builtin:ticket" })).toContain('data-route="builtin:ticket"');
    expect(readyOpen({ asked: false, own: true, query: "", pickedInside: true })).toBe(true);
  });

  it("with none of your own the fold is open, the first few on top", () => {
    expect(hasOwnRoute(BUILT)).toBe(false);
    expect(FIRST_ROUTES).toEqual(["builtin:lane-commit", "builtin:lane-push", "builtin:lane-pr", "builtin:schedule"]);
    expect(routeListGroups(BUILT, "").ready.slice(0, 4).map((p) => p.name)).toEqual(["Commit", "Push", "Open a PR", "Work, then open a PR"]);
    const html = view(BUILT);
    expect(html).toContain('aria-expanded="true"');
    expect(html).toContain('data-route="builtin:ticket"');
  });

  it("the first row shown: your first route, else Commit; with none picked the page opens on the list alone", () => {
    expect(firstShownRoute(BUILT)?.id).toBe("builtin:lane-commit");
    expect(firstShownRoute([...BUILT, MINE])?.id).toBe("p_1");
    expect(firstShownRoute([...BUILT, MINE, MY_TICKET])?.id).toBe("p_2");
    // The owner, 29 Dec: "the 3 columns on the routes page looks bad".
    expect(code("components/routes/RouteEditor.tsx")).toContain("const plan = list.find((p) => p.id === picked) || null;");
  });

  it("wide (nothing picked): Running now on top with each session and where it is, then all routes, each once", () => {
    const sessions = new Map([["My route", [{ title: "api-auth", where: "Step 2 of 2 · Let CI settle", waits: false }]]]);
    const html = view([...BUILT, MINE, MY_TICKET], { wide: true, running: new Map([["My route", 1]]), sessions });
    const at = (s: string) => html.indexOf(s);
    expect(at(">Running now</h2>")).toBeLessThan(at('data-route="p_1"'));
    expect(at('data-route="p_1"')).toBeLessThan(at(">All routes</h2>"));
    expect(at(">All routes</h2>")).toBeLessThan(at('data-route="p_2"'));
    expect(html.match(/data-route="p_1"/g)?.length).toBe(1);
    expect(html).toContain('<span class="re-item-run-name">api-auth</span> · Step 2 of 2 · Let CI settle');
    // A phone shows one part at a time: a picked route hides the list.
    const side = code("components/routes/routeSide.css");
    expect(side).toMatch(/@media \(max-width: 720px\)[\s\S]*\.re-saved:not\(\.re-saved-wide\) > \.re-list \{\s*display: none;/);
    // Narrow (a route picked): no Running now, no session lines.
    const narrow = view([...BUILT, MINE], { running: new Map([["My route", 1]]), sessions });
    expect(narrow).not.toContain("Running now");
    expect(narrow).not.toContain("re-item-run");
  });

  it("the pickers still list every route", () => {
    const items = routePickerItems(BUILT);
    expect(items.chips.length + items.more.length).toBeGreaterThanOrEqual(BUILT.length);
  });
});
