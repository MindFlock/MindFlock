/** One truth for "what needs me" (the whole-day judge's faults 1 and 12).
 *
 * fixtures/needsOneTruth.json is a mixed fleet as GET /api/decisions serves
 * it — a permission, a question, a plan, a stop, a held Home send and an
 * interview — written by tests/unit/test_needs_one_truth.py from the
 * server's real builders (MF_UPDATE_FIXTURE=1). Given that one body, the
 * lower bar's Needs you tab, Home's first screen, the sidebar's "All that
 * need you", the corner card and Home's row in the sidebar all say 6, and
 * each reads that number from lib/oneList (the phone's two readers are run
 * under node by the same pytest). No card asks "New project: …? Make it /
 * No": that question lives on Projects only. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import raw from "./fixtures/needsOneTruth.json?raw";
import { ALL_CODE, code } from "./sourceText";
import type { Instance } from "../api/types";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(async () => ({})) }));

const { QueryClientProvider } = await import("@tanstack/react-query");
const { queryClient } = await import("../state/queries");
const { ONE_LIST_KEY, countOf, liveCards, parseList } = await import("../lib/oneList");
const { HomeNeeds, HOME_NEEDS_ROWS, moreWords, needsTarget } = await import("../components/decisions/HomeNeeds");
const SS = await import("../components/sidebar/SelectByState");
const { needWordsCorner } = await import("../components/decisions/CornerCard");
const { homeRowLine } = await import("../components/home/homeApi");

const BODY = JSON.parse(raw);
const LIST = parseList(BODY)!;

describe("the mixed fleet says one number everywhere", () => {
  it("is the server's six: four sessions and Home's two questions", () => {
    expect(LIST.count).toBe(6);
    expect(LIST.cards.map((c) => c.kind).sort()).toEqual(["home_held", "home_interview", "permission", "plan", "question", "stop"]);
    expect(countOf(LIST, new Set()).count).toBe(6);
  });

  it("Home's first screen lists them under the same count", () => {
    queryClient.setQueryData(ONE_LIST_KEY, LIST);
    const html = renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, createElement(HomeNeeds)));
    expect(html).toContain('data-count="6"');
    expect(html).toContain("Needs you");
    expect((html.match(/class="home-need-btn"/g) || []).length).toBe(HOME_NEEDS_ROWS);
    expect(html).toContain(moreWords(6, HOME_NEEDS_ROWS));
    expect(html).toContain("Not sure where this goes");
    // Folded for New session: the head line only, the same number.
    const folded = renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, createElement(HomeNeeds, { compact: true })));
    expect(folded).toContain('data-count="6"');
    expect(folded).not.toContain("home-need-btn");
    queryClient.removeQueries({ queryKey: ONE_LIST_KEY });
  });

  it("a row opens its card: the session's, else the served card itself", () => {
    const home = LIST.cards.find((c) => c.kind === "home_held")!;
    const stop = LIST.cards.find((c) => c.kind === "stop")!;
    expect(needsTarget(home)).toBe("card:" + home.id);
    expect(needsTarget(stop)).toBe("docs-refresh");
  });

  it("the sidebar's All that need you says six and picks the four sessions", () => {
    const rows = ["api-auth", "search-index", "rate-limit-plan", "docs-refresh", "quiet-one"].map((t) => ({ title: t, status: "running" }) as Instance);
    const bands = SS.bandsBySession(LIST.cards);
    const g = SS.groupSessions(rows, bands, true, () => "idle");
    const picked: string[][] = [];
    const items = SS.selectEntries(g, (t) => picked.push(t), countOf(LIST, new Set()).count).filter((e) => e.kind !== "group") as Array<{ id: string; label: string; detail: string; onSelect(): void }>;
    const need = items.find((i) => i.id === "select.waiting")!;
    expect(need.label).toBe("All that need you");
    expect(need.detail).toBe("6");
    need.onSelect();
    expect(picked[0].sort()).toEqual(["api-auth", "docs-refresh", "rate-limit-plan", "search-index"]);
  });

  it("the corner card and Home's row say the same six", () => {
    expect(needWordsCorner(6)).toBe("6 need you");
    expect(homeRowLine([], 6)).toBe("6 need you");
  });

  it("an answer here takes one off every number at once", () => {
    const answered = new Set([LIST.cards[0].ref]);
    expect(countOf(LIST, answered).count).toBe(5);
    expect(liveCards(LIST, answered).length).toBe(5);
  });

  it("each surface reads the count from lib/oneList, never one of its own", () => {
    expect(code("components/LowerBar.tsx")).toContain("const oneCount = useOneCount();");
    expect(code("components/decisions/HomeNeeds.tsx")).toContain("const count = useOneCount();");
    expect(code("components/home/HomePane.tsx")).toContain("<HomeNeeds compact={folded} />");
    expect(code("components/home/HomeRow.tsx")).toContain("const needs = useOneCount()?.count || 0;");
    expect(code("components/sidebar/SelectByState.tsx")).toContain("const need = useOneCount()?.count ?? null;");
    expect(code("components/decisions/CornerCard.tsx")).toContain("const need = useOneCount()?.count || 0;");
    // Home's own count ("2 of yours here need you") is gone.
    expect(ALL_CODE).not.toMatch(/of yours( here)? needs? you/);
  });
});

describe("the project question lives on Projects only (judge fault 12)", () => {
  it("no served card carries it and no card draws it", () => {
    for (const c of LIST.cards) expect((c as unknown as Record<string, unknown>).project_offer).toBeUndefined();
    expect(ALL_CODE).not.toContain("project_offer");
    expect(ALL_CODE).not.toContain("OfferLine");
  });
});
