/** Judge 8, finding 5: "How do I stop everything?" was hard to answer. Help's
 * answer pointed at the concurrency limits, and Stop all… was found only by
 * typing "stop" in the top box.
 *
 * Now a stop question leads with Stop all (Routes › Running by itself) and
 * goes there at once, and Help's menu has a "Stop all…" row that opens the
 * page's own confirm (which still asks first). */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), ApiError: Error }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { asksToStopAll, leadsWithPlace, pointersFor, placeById, isWhereQuestion } = await import("../lib/helpPlaces");
const { helpEntries } = await import("../components/help/HelpMenu");
const { reachPlace } = await import("../components/helpAsk/askApi");
const { openStopAll } = await import("../lib/stopAllOpen");
const { useStopAllAsk } = await import("../lib/routesPick");
const { useRoutesTab } = await import("../components/routes/RoutesPage");
const { useUi } = await import("../state/store");
import type { MenuItem } from "../components/ui/Menu";

const STOPS = ["How do I stop all agents at once?", "How do I stop everything?", "stop all", "stop every agent", "how to halt every session", "Can I pause all routes?"];

describe("a help answer about stopping everything", () => {
  it("knows a stop question from a question about limits", () => {
    for (const q of STOPS) expect(asksToStopAll(q), q).toBe(true);
    for (const q of ["How many sessions run at once?", "What are the usage limits?", "Where is the bell?", "how do I add a stop to a route", ""]) expect(asksToStopAll(q), q).toBe(false);
  });

  it("leads with Stop all, even when the model named the limits", () => {
    for (const q of STOPS) expect(pointersFor(q, [])[0]?.id, q).toBe("routes.stopall");
    // The judge's case: the model (or the docs) pointed at the limits.
    const limits = pointersFor("How do I stop all agents at once?", ["orchestration"]);
    expect(limits[0].id).toBe("routes.stopall");
    // A question that isn't about stopping is left as it was.
    expect(pointersFor("Where is the bell?", []).map((p) => p.id)).not.toContain("routes.stopall");
  });

  it("is shown at once, as a where-question is", () => {
    for (const q of STOPS) expect(leadsWithPlace(q), q).toBe(true);
    expect(isWhereQuestion("Where is the bell?") && leadsWithPlace("Where is the bell?")).toBe(true);
    expect(leadsWithPlace("What does a route do?")).toBe(false);
    expect(code("components/helpAsk/AskHelp.tsx")).toContain("if (leadsWithPlace(text) && answer.places.length) void showPlace(answer.places[0]);");
  });

  it("opens Routes › Running by itself, where Stop all is", () => {
    useUi.setState({ view: "grid" } as never);
    useRoutesTab.setState({ tab: "saved" });
    const place = placeById("routes.stopall")!;
    expect(place.label).toBe("Stop all (Routes › Running by itself)");
    reachPlace(place);
    expect(useUi.getState().view).toBe("routes");
    expect(useRoutesTab.getState().tab).toBe("running");
    // Its spotlight is the page's head, where the Stop all button is.
    expect(code("components/routes/RunningByItself.tsx")).toContain('<div className="rbi-top">');
  });
});

describe("Help › Stop all…", () => {
  const noop = () => {};
  const state = { version: "1.0.0", update: { kind: "current" as const }, page: null, drafts: 0, guest: false };
  const acts = { ask: noop, stopAll: vi.fn(), shortcuts: noop, docs: noop, tour: noop, whatsNew: noop, report: noop, about: noop, drafts: noop, restart: noop, updates: noop };

  it("is a row right after Ask how something works…, and runs Stop all", () => {
    const es = helpEntries(state, acts) as MenuItem[];
    const ids = es.map((e) => e.id);
    expect(ids.indexOf("stop-all")).toBe(ids.indexOf("ask") + 1);
    const row = es.find((e) => e.id === "stop-all")!;
    expect(row.label).toBe("Stop all…");
    expect(row.sub).toMatch(/asks first/);
    row.onSelect!();
    expect(acts.stopAll).toHaveBeenCalledTimes(1);
    expect(code("components/help/HelpMenu.tsx")).toContain("stopAll: () => openStopAll(),");
  });

  it("a guest link has none", () => {
    expect((helpEntries({ ...state, guest: true }, acts) as MenuItem[]).map((e) => e.id)).not.toContain("stop-all");
  });

  it("opens the page's own confirm, which still asks before anything stops", () => {
    useUi.setState({ view: "grid" } as never);
    const before = useStopAllAsk.getState().asked;
    openStopAll();
    expect(useStopAllAsk.getState().asked).toBe(before + 1);
    expect(useRoutesTab.getState().tab).toBe("running");
    expect(useUi.getState().view).toBe("routes");
    const page = code("components/routes/RunningByItself.tsx");
    expect(page).toContain("const stopAsked = useStopAllAsk((s) => s.asked > s.done);");
    expect(page).toContain("if (parts && parts.total > 0) setAsking(true);");
    // The top box's stop row opens it the same way.
    expect(code("components/omnibox/TopBox.tsx")).toContain("run: openStopAll,");
  });
});
