/** T-167: routes keep their 0.24 powers (SPEC §12.2 R18, R20, R28, R32, M22,
 * P36). Export and Import on Routes › Saved (RouteFileIO), Run again from a
 * stop and "Run it again" on an ended route, "This session only" edits from
 * the full line's stop popover, ⋯ › Route › "Add a stop for this session…",
 * and a source's "Duplicate and edit for this source…" (RouteActions). The
 * server half is pinned in tests/unit/test_route_import_024.py (a real 0.24
 * export imports and runs). */
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Flight, FlightStep, StepKindDef } from "../lib/flights";
import type { MenuEntry, MenuItem } from "../components/ui/Menu";
import { code } from "./sourceText";

const api = vi.fn();
vi.mock("../api/client", () => ({ api, instApi: vi.fn(), ApiError: class extends Error {} }));
const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast }));
const showInSky = vi.fn();
vi.mock("../lib/viewMode", async (orig) => ({ ...(await orig<typeof import("../lib/viewMode")>()), showInSky }));
const flyAgain = vi.fn(async () => null);
const dropStop = vi.fn(async () => true);
const tackOn = vi.fn(async () => true);
const savePlanResult = vi.fn();
vi.mock("../lib/flightsApi", async (orig) => ({
  ...(await orig<typeof import("../lib/flightsApi")>()),
  flyAgain,
  dropStop,
  tackOn,
  savePlanResult,
  refreshFlights: vi.fn(),
}));

const { ImportRoutesDialog, RouteMoreButton, importEntry, importOutcome, routeMoreEntries } = await import("../components/routes/RouteFileIO");
const { newRouteEntries } = await import("../components/routes/RouteList");
const A = await import("../components/routes/RouteActions");
const { StopPopover } = await import("../components/routes/ProgressLine");
const { sampleFlight, FAILED } = await import("../components/routes/progressLineFixtures");
const { routeLineOfFlight } = await import("../lib/routeLine");
const { tileMenuEntries } = await import("../lib/paneHeader");

beforeEach(() => {
  for (const f of [api, toast, showInSky, flyAgain, dropStop, tackOn, savePlanResult]) f.mockClear();
});

const items = (es: MenuEntry[]) => es.filter((e): e is MenuItem => e.kind !== "group");
const labels = (es: MenuEntry[]) => items(es).map((e) => e.label);
const words = (m: string) => [...m.matchAll(/<button[^>]*>([\s\S]*?)<\/button>/g)].map((x) => x[1].replace(/<[^>]+>/g, "").trim()).filter(Boolean);
const noop = () => {};

const STEPS = [
  { kind: "agent", title: "Agent works" },
  { kind: "command", title: "Run the tests", config: { command: "true" } },
  { kind: "you", title: "Check it", config: { text: "ok?" } },
];
/** Stopped at its second stop. */
const STOPPED = sampleFlight("Ship it", STEPS, 1, "cancelled", { 0: { state: "done" } as never });
/** Got past every stop. */
const DONE = sampleFlight("Ship it", STEPS, 3, "done", { 0: { state: "done" } as never, 1: { state: "done" } as never, 2: { state: "done" } as never });
/** On its way, at the first stop. */
const LIVE = sampleFlight("Ship it", STEPS, 0, "running");

const KINDS: StepKindDef[] = [
  { kind: "agent", label: "Agent works", actor: "agent", summary: "", fields: [], default_title: "Agent works", family: "work" } as unknown as StepKindDef,
  { kind: "test", label: "Run the tests", actor: "machine", summary: "", fields: [], default_title: "Run the tests", family: "work" } as unknown as StepKindDef,
  { kind: "ship", label: "Ship", actor: "machine", summary: "", fields: [], default_title: "Open PR", family: "ship" } as unknown as StepKindDef,
];

describe("Routes › Saved: Export to a file, Import…", () => {
  it("a route's ⋯ has Export to a file, which exports that route", () => {
    const run = vi.fn();
    const es = routeMoreEntries({ id: "p1", name: "Ship it" }, run);
    expect(labels(es)).toEqual(["Export to a file"]);
    items(es)[0].onSelect!();
    expect(run).toHaveBeenCalledWith(["p1"]);
  });

  it("New route ▾ ends with Import… when the page can import, and not otherwise", () => {
    const on = { onBlank: noop, onDescribe: noop, onDuplicate: noop };
    expect(labels(newRouteEntries([], on))).toEqual(["Blank", "Describe it in a sentence", "Duplicate…"]);
    const onImport = vi.fn();
    const es = newRouteEntries([], { ...on, onImport });
    expect(labels(es)).toEqual(["Blank", "Describe it in a sentence", "Duplicate…", "Import…"]);
    items(es)[3].onSelect!();
    expect(onImport).toHaveBeenCalledOnce();
    expect(importEntry(noop).label).toBe("Import…");
  });

  it("the Import dialog: a file or a link, nothing starts by itself", () => {
    const m = renderToStaticMarkup(createElement(ImportRoutesDialog, { onCancel: noop, onOpen: noop }));
    expect(m).toContain("Import routes");
    expect(m).toContain("Nothing starts by itself.");
    expect(m).toContain('type="file"');
    expect(m).toContain(".mindflock-route.json");
    expect(m).toContain('aria-label="A link to a route file"');
    expect(words(m)).toContain("Choose a file…");
    expect(words(m)).toContain("Cancel");
    expect(m).toMatch(/<button[^>]*>Import<kbd/);
  });

  it("after an import it says what it added and skipped, and offers Open it", () => {
    const out = importOutcome({
      plans: [{ id: "p9", name: "Nightly docs", notes: ["Its schedule is paused until you turn it on."] } as never],
      errors: [{ name: "Newer", error: "unknown kind", field: "steps[0].kind" }],
    });
    expect(out.first).toBe("p9");
    const m = renderToStaticMarkup(createElement(ImportRoutesDialog, { onCancel: noop, onOpen: noop, initialLines: out.lines, initialFirst: out.first }));
    expect(m).toContain("Added “Nightly docs”. Its schedule is paused until you turn it on.");
    expect(m).toContain('class="re-import-error">Skipped “Newer”: unknown kind');
    expect(m).toMatch(/<button[^>]*>Open it<kbd/);
    expect(words(m)).toContain("Done");
  });

  it("Import goes through the server's import endpoint (the phone gate sits there), never a save of its own", () => {
    const src = code("components/routes/RouteFileIO.tsx");
    expect(src).toContain("importRouteFile(f)");
    expect(src).toContain("importRouteLink(link)");
    expect(src).not.toMatch(/savePlan|\/api\/flights\/plans"/);
    expect(code("lib/routeFiles.ts")).toContain('api<ImportResult>("/api/flights/plans/import", { json: body })');
  });

  it("the editor's head carries the ⋯; the Saved tab opens the dialog and picks what it added", () => {
    const ed = code("components/routes/RouteEditor.tsx");
    expect(ed).toContain("<RouteMoreButton plan={plan} />");
    const m = renderToStaticMarkup(createElement(RouteMoreButton, { plan: { id: "p1", name: "Ship it" } }));
    expect(m).toContain('aria-label="More about the route “Ship it”"');
    expect(ed).toContain("onImport={() => setImporting(true)}");
    expect(ed).toMatch(/<ImportRoutesDialog[\s\S]*onOpen=\{\(id\) => \{\s*setImporting\(false\);\s*onPick\(id\);/);
  });
});

describe("Run again (R18)", () => {
  it("only an ended route runs again from a stop", () => {
    expect(A.runAgainFrom(LIVE)).toBeUndefined();
    expect(A.runAgainFrom(null)).toBeUndefined();
    const go = A.runAgainFrom(STOPPED)!;
    go("s3");
    expect(flyAgain).toHaveBeenCalledWith(STOPPED.id, "s3");
  });

  it("Run it again ▾ on a route that stopped short: where it stopped, the beginning, then the other stops", () => {
    const run = vi.fn();
    const es = A.runAgainEntries(STOPPED, run);
    expect(labels(es)).toEqual(["From where it stopped", "From the beginning", "Check it"]);
    expect(items(es)[0].detail).toBe("Run the tests");
    items(es)[0].onSelect!();
    items(es)[1].onSelect!();
    items(es)[2].onSelect!();
    expect(run.mock.calls).toEqual([[""], ["s1"], ["s3"]]);
  });

  it("a route that got past every stop: the beginning, then each other stop", () => {
    expect(labels(A.runAgainEntries(DONE, vi.fn()))).toEqual(["From the beginning", "Run the tests", "Check it"]);
  });

  it("the stop popover of an ended route: Run again from here, on any stop", () => {
    const stop = routeLineOfFlight(DONE).stops[1];
    const onRunAgainFrom = vi.fn();
    const m = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop, at: { x: 0, y: 0 }, onClose: noop, onRunAgainFrom }));
    expect(words(m)).toEqual(["Run again from here"]);
  });

  it("the button draws nothing for a live route, and a menu trigger for an ended one", () => {
    expect(renderToStaticMarkup(createElement(A.RunAgainButton, { flight: LIVE }))).toBe("");
    const m = renderToStaticMarkup(createElement(A.RunAgainButton, { flight: STOPPED }));
    expect(m).toContain('aria-haspopup="menu"');
    expect(words(m)).toEqual(["Run it again"]);
  });

  it("Routes › Running › Finished today wires both", () => {
    const src = code("components/routes/RunningList.tsx");
    expect(src).toContain("<RunAgainButton flight={item.flight} />");
    expect(src).toContain('onRunAgainFrom={item.group === "finished" ? runAgainFrom(item.flight) : undefined}');
  });
});

describe("This session only (P36, R20)", () => {
  const line = routeLineOfFlight(LIVE);
  const [current, next] = line.stops;
  const flown = routeLineOfFlight(STOPPED).stops[0];

  it("a stop to come: Edit, Add after, Remove; the stop it is at: Add after; a flown stop: nothing", () => {
    expect(A.sessionOnlyCan(next)).toEqual({ edit: true, add: true, remove: true });
    expect(A.sessionOnlyCan(current)).toEqual({ edit: false, add: true, remove: false });
    expect(A.sessionOnlyCan(flown)).toEqual({ edit: false, add: false, remove: false });
  });

  it("the row's menu, with Add a stop after › every kind by family", () => {
    const e = A.sessionOnlyEdits(LIVE, KINDS)!;
    const es = A.sessionOnlyEntries(next, e);
    expect(labels(es)).toEqual(["Edit…", "Add a stop after", "Remove"]);
    const sub = items(es)[1].submenu!;
    expect(sub.filter((x) => x.kind === "group").map((g) => (g as { label?: string }).label)).toEqual(["Work", "Ship"]);
    expect(labels(sub)).toEqual(["Agent works", "Run the tests", "Ship"]);
    expect(items(es)[2].danger).toBe(true);
  });

  it("Add a stop after tacks a new stop on right after it", async () => {
    const e = A.sessionOnlyEdits(LIVE, KINDS)!;
    e.onAddAfter!(next, KINDS[2]);
    await Promise.resolve();
    const [fid, step, at] = tackOn.mock.calls[0] as unknown as [string, FlightStep, number];
    expect(fid).toBe(LIVE.id);
    expect(step.kind).toBe("ship");
    expect(LIVE.steps.map((s) => s.id)).not.toContain(step.id);
    expect(at).toBe(next.last + 1);
  });

  it("Remove takes it off, and Undo puts the same stop back where it was", async () => {
    const e = A.sessionOnlyEdits(LIVE, KINDS)!;
    e.onRemove!(next);
    await Promise.resolve();
    await Promise.resolve();
    expect(dropStop).toHaveBeenCalledWith(LIVE.id, next.stepId);
    const [msg, opts] = toast.mock.calls[0] as [string, { action: { label: string; onClick(): void } }];
    expect(msg).toBe("Removed “Run the tests” for this session only.");
    expect(opts.action.label).toBe("Undo");
    opts.action.onClick();
    expect(tackOn).toHaveBeenCalledWith(LIVE.id, LIVE.steps[1], next.index);
  });

  it("Edit opens the Canvas at the session", () => {
    A.sessionOnlyEdits(LIVE, KINDS)!.onEdit!(next);
    expect(showInSky).toHaveBeenCalledWith(LIVE.session);
  });

  it("the stop popover shows the row on a live route's stop to come, and the menu sits outside its box", () => {
    const m = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop: next, at: { x: 0, y: 0 }, onClose: noop, sessionOnly: A.sessionOnlyEdits(LIVE, KINDS) }));
    expect(m).toContain('<span class="pl-pop-only-label">This session only</span>');
    expect(m).toContain('aria-label="Change “Run the tests” for this session only"');
    const done = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop: flown, at: { x: 0, y: 0 }, onClose: noop, sessionOnly: A.sessionOnlyEdits(LIVE, KINDS) }));
    expect(done).not.toContain("This session only");
    expect(code("components/routes/ProgressLine.tsx")).toContain('t.closest(".pl-hit, .mf-menu")');
    expect(code("components/routes/RunningList.tsx")).toContain('sessionOnly={item.group !== "finished" ? sessionOnlyEdits(item.flight, kinds) : undefined}');
  });

  it("a failed stop keeps its own actions", () => {
    const failed = routeLineOfFlight(FAILED).stops[0];
    const m = renderToStaticMarkup(createElement(StopPopover, { size: "full", stop: failed, at: { x: 0, y: 0 }, onClose: noop, onRunAgain: noop, onSkip: noop }));
    expect(words(m)).toEqual(["Run it again", "Skip this stop"]);
  });
});

describe("⋯ › Route › Add a stop for this session… (M22)", () => {
  const route = { name: "Ship it", paused: false, onSwitch: noop, onPause: noop, onResume: noop, onStop: noop, onEdit: noop };
  const extras = { onClose: noop, onConfirm: noop };
  const routeSub = (es: MenuEntry[]) => items(items(es).find((e) => e.id === "route")!.submenu!);

  it("is the last row of the Route submenu when the tile wires it", () => {
    const onAddStop = vi.fn();
    const sub = routeSub(tileMenuEntries({ groups: [], more: [] } as never, { ...extras, route: { ...route, onAddStop } } as never));
    expect(sub.map((e) => e.label)).toEqual(["Switch route…", "Pause the route", "Stop the route…", "Edit “Ship it”…", "Add a stop for this session…"]);
    sub[4].onSelect!();
    expect(onAddStop).toHaveBeenCalledOnce();
    expect(routeSub(tileMenuEntries({ groups: [], more: [] } as never, { ...extras, route } as never)).map((e) => e.label)).not.toContain("Add a stop for this session…");
  });

  it("opens the Canvas at the session", () => {
    A.addStopForSession("api-auth", "Ship it");
    expect(showInSky).toHaveBeenCalledWith("api-auth");
    expect(code("components/grid/Pane.tsx")).toContain("onAddStop: () => addStopForSession(title, routeRow.plan_name),");
  });
});

describe("a source's Duplicate and edit for this source… (R32)", () => {
  const steps = LIVE.steps;

  it("names the copy after the source, free of the names taken", () => {
    expect(A.freeRouteName("Tickets · Shortcut", [{ name: "Ship it" }])).toBe("Tickets · Shortcut");
    expect(A.freeRouteName("Tickets · Shortcut", [{ name: "Tickets · Shortcut" }, { name: "Tickets · Shortcut 2" }])).toBe("Tickets · Shortcut 3");
    const p = A.sourceRouteOf("PRs · acme/site", steps, []);
    expect(p).toMatchObject({ id: "", name: "PRs · acme/site", builtin: false, trigger: { kind: "manual" } });
    expect(p.steps.map((s) => s.title)).toEqual(steps.map((s) => s.title));
    expect(p.steps[0]).not.toBe(steps[0]);
  });

  it("saves it, picks it for the source and opens it in the editor", async () => {
    savePlanResult.mockResolvedValueOnce({ ok: true, plan: { id: "p7", name: "PRs · acme/site" } });
    const pick = vi.fn();
    const open = vi.fn();
    expect(await A.duplicateForSource("PRs · acme/site", steps, [], pick, open)).toBe("p7");
    expect(pick).toHaveBeenCalledWith("p7");
    expect(open).toHaveBeenCalledWith("p7");
  });

  it("a refused save (a phone and a saved secret) picks nothing and says why", async () => {
    savePlanResult.mockResolvedValueOnce({ ok: false, plan: null, detail: "a paired phone may not copy a saved secret" });
    const pick = vi.fn();
    expect(await A.duplicateForSource("X", steps, [], pick, vi.fn())).toBe("");
    expect(pick).not.toHaveBeenCalled();
    expect(toast).toHaveBeenCalledWith("a paired phone may not copy a saved secret", { error: true });
  });

  it("the source's Route row offers it beside Edit in the Overview…", () => {
    const src = code("components/flights/PlanSelect.tsx");
    expect(src).toContain("Duplicate and edit for this source…");
    expect(src).toContain('(id) => onChange({ plan: id }), (id) => openRoutes("saved", { id }))');
  });
});

describe("the Canvas keeps the Finished strip and the Incoming lane (R12, R13)", () => {
  it("both are still drawn by the Canvas", () => {
    const sky = code("components/flights/SkyView.tsx");
    expect(sky).toContain("<IntakeLane");
    expect(sky).toContain('o.def.kind === "landing"');
  });
});

// The fixture's shape, for the type checker.
void (STOPPED satisfies Flight);
