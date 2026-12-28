/** Incoming, a view of its own (SPEC §8.4.2, T-053): its tabs and place, a
 * source's route on its heading ("New stories take [Ticket to merge ▾]"),
 * Start ▾ on a ticket (a route for this ticket only · Save as an idea in
 * Your list · Skip), the row's split button, and the wiring (the page, the
 * lower bar's middle, `#new/incoming`, Alt+S). */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import type { FlightPlan } from "../lib/flights";
import type { MenuEntry, MenuItem } from "../components/ui/Menu";
import { dropComments, norm } from "./sourceText";
import PAGE_RAW from "../components/work/IncomingTab.tsx?raw";
import TICKETS_RAW from "../components/intake/TicketsTab.tsx?raw";
import KIT_RAW from "../components/intake/kit.tsx?raw";
import LOWER_RAW from "../components/LowerBar.tsx?raw";
import VIEWMODE_RAW from "../lib/viewMode.ts?raw";
import APP_RAW from "../App.tsx?raw";

const {
  INCOMING_TABS,
  NO_SOURCE_MERGE,
  SourceRouteChip,
  ideaTextOf,
  incomingTabOf,
  skipKey,
  sourcePatchOf,
  sourceRouteEntries,
  sourceRouteId,
  tabWords,
  ticketStartEntries,
} = await import("../components/work/IncomingTab");
const { WorkItemRow } = await import("../components/intake/kit");
const { parseHash, hashFor } = await import("../lib/surfaceHash");

const code = (raw: string) => norm(dropComments(raw));

const plan = (over: Partial<FlightPlan>): FlightPlan => ({ id: "x", name: "X", steps: [], ...over }) as unknown as FlightPlan;
/** The saved routes of the acceptance lines: Ticket to merge (the source's),
 * Docs review and Ship it starred, the four lane routes. */
const PLANS: FlightPlan[] = [
  plan({ id: "p_ship", name: "Ship it", starred: true, order: 1 }),
  plan({ id: "builtin:ticket", name: "Ticket to merge", starred: true, order: 2, builtin: true }),
  plan({ id: "p_docs", name: "Docs review", starred: true, order: 3 }),
  plan({ id: "builtin:lane-commit", name: "Commit", builtin: true, lane: "commit" } as Partial<FlightPlan>),
  plan({ id: "builtin:lane-pr", name: "Open a PR", builtin: true, lane: "pr" } as Partial<FlightPlan>),
  plan({ id: "builtin:lane-merge", name: "Merge when green", builtin: true, lane: "merge" } as Partial<FlightPlan>),
];

const items = (entries: MenuEntry[]): MenuItem[] =>
  entries.flatMap((e) => (e.kind === "group" ? [] : [e as MenuItem, ...items(((e as MenuItem).submenu || []) as MenuEntry[])]));
const byLabel = (entries: MenuEntry[], label: string) => items(entries).find((i) => i.label === label);

describe("where Incoming is", () => {
  it("has two tabs in the lower bar: Arrived and Scheduled (#incoming, #incoming/scheduled)", () => {
    expect(INCOMING_TABS.map((t) => [t.key, t.label, t.target])).toEqual([
      ["arrived", "Arrived", null],
      ["scheduled", "Scheduled", "scheduled"],
    ]);
    expect(incomingTabOf(null)).toBe("arrived");
    expect(incomingTabOf("tickets:jira")).toBe("arrived");
    expect(incomingTabOf("scheduled")).toBe("scheduled");
    expect(tabWords("Arrived", 4)).toBe("Arrived · 4");
    expect(tabWords("Arrived", 0)).toBe("Arrived");
  });

  it("says its place in the URL; #new/incoming lands on Incoming", () => {
    expect(hashFor("intake", null)).toBe("#incoming");
    expect(hashFor("intake", "scheduled")).toBe("#incoming/scheduled");
    expect(parseHash("#incoming/scheduled")).toEqual({ name: "intake", target: "scheduled" });
    expect(parseHash("#new/incoming")).toEqual({ name: "intake", target: null });
    expect(parseHash("#new")).toEqual({ name: "new-session", target: null });
  });

  it("is a page in App, and the lower bar reads it as the Incoming view", () => {
    expect(code(APP_RAW)).toContain("<IncomingPage />");
    const lower = code(LOWER_RAW);
    expect(lower).toContain('const ctx: BarContext = { view: page === "intake" ? "incoming" : page === "settings" ? "settings" : barViewOf(view), session, overlay };');
    // Another view's tab leaves it, as it leaves Settings (lib/viewMode's
    // leavePageOver closes either; every view door calls it).
    expect(lower).toContain("const leave = (go: () => void) => () => { leavePageOver(); go(); };");
    expect(code(VIEWMODE_RAW)).toContain('const PAGES_OVER = new Set(["intake", "settings"]);');
    const page = code(PAGE_RAW);
    expect(page).toContain('view: "incoming",');
    expect(page).toContain("render: IncomingTabsItem,");
    expect(page).toContain('{tab === "scheduled" ? <ScheduledTab target={target} /> : <IntakeDialog target={target} />}');
  });
});

describe("a source's route, on its heading", () => {
  it("saves what the source editor's Route row saves", () => {
    expect(sourcePatchOf("none")).toEqual({ depth: "", plan: "" });
    expect(sourcePatchOf("builtin:lane-pr")).toEqual({ depth: "pr", plan: "" });
    expect(sourcePatchOf("builtin:ticket")).toEqual({ plan: "builtin:ticket" });
  });

  it("checks the source's route and never lets a source merge by itself", () => {
    const current = sourceRouteId({ plan: "builtin:ticket", depth: "" }, PLANS);
    expect(current).toBe("builtin:ticket");
    expect(sourceRouteId({ plan: "", depth: "pr" }, PLANS)).toBe("builtin:lane-pr");
    expect(sourceRouteId({ plan: "", depth: "" }, PLANS)).toBe("none");
    const picked: string[] = [];
    const menu = sourceRouteEntries(PLANS, [], current, (id) => picked.push(id));
    expect(byLabel(menu, "Ticket to merge")?.checked).toBe(true);
    expect(byLabel(menu, "Docs review")?.checked).toBeUndefined();
    expect(byLabel(menu, "Merge when green")?.disabled).toBe(NO_SOURCE_MERGE);
    byLabel(menu, "Docs review")!.onSelect!();
    expect(picked).toEqual(["p_docs"]);
  });

  it("says the source's route on the chip: New stories take Ticket to merge", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
    client.setQueryData(["flight-plans"], PLANS);
    const html = renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client },
        createElement(SourceRouteChip, { name: "Shortcut", plan: "builtin:ticket", depth: "", onPick() {} })
      )
    );
    expect(html).toContain("New stories take");
    expect(html).toContain(">Ticket to merge<");
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).toContain("ui-chip");
  });
});

describe("Start ▾ on one ticket", () => {
  const run = () => {
    const starts: Array<{ plan?: string; depth?: string }> = [];
    const done: string[] = [];
    const menu = ticketStartEntries({
      plans: PLANS,
      kinds: [],
      sourceRoute: "builtin:ticket",
      sourceWords: "Ticket to merge",
      start: (c) => starts.push(c),
      onIdea: () => done.push("idea"),
      onSkip: () => done.push("skip"),
    });
    return { menu, starts, done };
  };

  it("is for this ticket only: the source keeps its route", () => {
    const { menu, starts } = run();
    expect(menu[0]).toEqual({ kind: "group", label: "This ticket only. New stories still take Ticket to merge." });
    // Acceptance: Start ▾ → Docs review starts it on Docs review…
    byLabel(menu, "Docs review")!.onSelect!();
    expect(starts).toEqual([{ plan: "p_docs" }]);
    // …and only starts it: nothing here writes the source.
    expect(code(TICKETS_RAW)).toContain("onPick={(patch) => onSetRoute(src, patch)}");
    expect(byLabel(menu, "Ticket to merge")?.checked).toBe(true);
    // Just the agent is the item's own "off"; a ticket may merge.
    byLabel(menu, "Just the agent")!.onSelect!();
    expect(starts[1]).toEqual({ depth: "off" });
    expect(byLabel(menu, "Merge when green")?.disabled).toBeUndefined();
  });

  it("ends with Save as an idea in Your list and Skip", () => {
    const { menu, done } = run();
    const tail = menu.slice(-3);
    expect(tail[0]).toEqual({ kind: "group" });
    expect((tail[1] as MenuItem).label).toBe("Save as an idea in Your list");
    expect((tail[2] as MenuItem).label).toBe("Skip");
    (tail[1] as MenuItem).onSelect!();
    (tail[2] as MenuItem).onSelect!();
    expect(done).toEqual(["idea", "skip"]);
  });

  it("saves the idea with a link back to the ticket, and hides the ticket here", () => {
    expect(ideaTextOf({ slug: "SC-1440", name: "Show the plan name on the billing page", url: "https://app.shortcut.com/acme/story/1440" })).toBe(
      "SC-1440 Show the plan name on the billing page · https://app.shortcut.com/acme/story/1440"
    );
    expect(ideaTextOf({ slug: "SC-1", name: "" })).toBe("SC-1");
    const page = code(PAGE_RAW);
    expect(page).toContain('await api("/api/ideas", { json: { text: ideaTextOf(t) } });');
    expect(page).toContain("skipItem(t.key);");
    expect(skipKey("tickets", "sc", 1440)).toBe("tickets:sc:1440");
  });

  it("starts through the one start path's record: from incoming, the route as plan", () => {
    const t = code(TICKETS_RAW);
    expect(t).toContain('from: "incoming",');
    expect(t).toContain("...(plan ? { plan } : {}),");
    expect(KIT_RAW).toContain('depth: choice.depth ?? (choice.plan ? "" : depth),');
    expect(KIT_RAW).toContain("...(choice.plan ? { plan: choice.plan } : {}),");
  });
});

describe("the row's split button", () => {
  const row = (extra: Record<string, unknown>) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
    return renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client },
        createElement(WorkItemRow, {
          reference: "SC-1440",
          title: "Show the plan name on the billing page",
          meta: "40 min ago",
          tooltip: "",
          eligibleLabel: "auto-start off",
          actionLabel: "Start",
          failPrefix: "Start failed",
          onStart: async () => "ok",
          ...extra,
        } as never)
      )
    );
  };

  it("is Start ▾ when the row has a menu, a plain Start without one", () => {
    const split = row({ startMenu: () => [] });
    expect(split).toContain('class="ik-split"');
    expect(split).toContain("ik-start-more");
    expect(split).toContain('aria-label="More ways to start SC-1440"');
    const plain = row({});
    expect(plain).not.toContain("ik-split");
    expect(plain).toContain(">Start</button>");
  });

  it("a started row says where it runs", () => {
    // The sessions query polls by the page's visibility.
    (globalThis as { document?: unknown }).document ??= { hidden: false };
    const html = row({ startMenu: () => [], hasSession: true, session: "csv-export" });
    expect(html).toContain("Running in csv-export");
    expect(html).toContain("ik-open-session");
  });
});
