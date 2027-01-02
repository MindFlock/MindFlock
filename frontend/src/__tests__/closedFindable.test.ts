/** Getting a closed session back (first-time judge, finding 2): the sidebar's
 * way to Recently closed has a word and a count, the empty rail offers
 * "1 closed: Recently closed" (it opens the list, never reopens at the
 * click), and the top box finds a closed session by its name,
 * leads with Reopen for a clear match, and never starts a second session
 * when Enter is pressed on a closed session's exact name. */

import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "../state/queries";
import { SidebarFooter, recentLabel } from "../components/sidebar/SidebarFooter";
import { RailEmpty } from "../components/sidebar/RailEmpty";
import { RAIL_EMPTY_TEXT } from "../components/sidebar/railPin";
import { boxMode, clearClosed, closedRows, findClosed, reopenRowWords } from "../components/omnibox/omniModel";
import TOPBOX_SRC from "../components/omnibox/TopBox.tsx?raw";
import RAIL_SRC from "../components/sidebar/RailEmpty.tsx?raw";

const wrap = (el: ReturnType<typeof createElement>) => renderToStaticMarkup(createElement(QueryClientProvider, { client: queryClient }, el));

const LIST = [
  { id: "a1", title: "api-auth", closed_at: 100, exists: true },
  { id: "a2", title: "api-auth", closed_at: 300, exists: true },
  { id: "c1", title: "csv-export", closed_at: 200, exists: true },
  { id: "g1", title: "gone-one", closed_at: 50, exists: false },
  { id: "o1", title: "flaky-ci", closed_at: 400, exists: true },
];
const OPEN = [{ name: "flaky-ci", title: "flaky-ci" }, { name: "docs-refresh", title: "docs-refresh" }];

describe("the sidebar's way back", () => {
  it("Recently closed shows a word and a count, not only an icon", () => {
    const h = wrap(createElement(SidebarFooter, { closedCount: 2, favCount: 0 }));
    expect(h).toContain('id="recent-btn"');
    expect(h).toMatch(/<span class="foot-closed-word">Closed<\/span><span class="foot-closed-n">2<\/span>/);
    expect(h).toContain('aria-label="Recently closed: 2 sessions"');
    expect(recentLabel(1)).toBe("Recently closed: 1 session");
  });
  it("the empty rail says \"1 closed: Recently closed\" while one is closed", () => {
    const h = wrap(createElement(RailEmpty, { closed: [LIST[2]] }));
    expect(h).toContain("1 closed: ");
    expect(h).toMatch(/<button[^>]*id="rail-empty-reopen"[^>]*>Recently closed<\/button>/);
    expect(h).not.toContain(RAIL_EMPTY_TEXT);
  });
  it("several closed: the same button opens Recently closed to pick", () => {
    const h = wrap(createElement(RailEmpty, { closed: LIST }));
    expect(h).toContain("4 closed: ");
    expect(h).toContain(">Recently closed</button>");
  });
  it("one closed session never reopens at the click: the list opens (N2)", () => {
    expect(RAIL_SRC).not.toContain("reopenFromList");
    expect(RAIL_SRC).toContain('onClick={() => openDialogFor("recent")}');
  });
  it("nothing closed: the one quiet line, no button", () => {
    const h = wrap(createElement(RailEmpty, { closed: [] }));
    expect(h).toContain(RAIL_EMPTY_TEXT);
    expect(h).not.toContain("<button");
  });
});

describe("the top box finds closed sessions", () => {
  const rows = closedRows(LIST, OPEN);
  it("Recently closed as rows: newest entry per name, open ones left out, newest first", () => {
    expect(rows.map((r) => r.id)).toEqual(["a2", "c1", "g1"]);
  });
  it("a closed session's exact name is its own list, never a task to send", () => {
    expect(boxMode("api-auth", OPEN, rows)).toBe("closed");
    expect(boxMode("  API-AUTH ", OPEN, rows)).toBe("closed");
    // An open session of that name wins.
    expect(boxMode("flaky-ci", OPEN, closedRows(LIST, []))).toBe("name");
    expect(boxMode("fix the csv export", OPEN, rows)).toBe("one");
  });
  it("finds by part of the name, the ones that start with it first", () => {
    expect(findClosed("export", rows).map((r) => r.title)).toEqual(["csv-export"]);
    const more = [...rows, { id: "e", title: "export-old", name: "export-old", exists: true, closedAt: 1 }];
    expect(findClosed("export", more).map((r) => r.title)).toEqual(["export-old", "csv-export"]);
    expect(findClosed("API", rows).map((r) => r.title)).toEqual(["api-auth"]);
  });
  it("Reopen leads for a clear match only", () => {
    expect(clearClosed("csv", rows, OPEN)?.title).toBe("csv-export");
    expect(clearClosed("api-auth", rows, OPEN)?.title).toBe("api-auth");
    // An open session's name starts the same way: no closed lead.
    expect(clearClosed("doc", [...rows, { id: "d", title: "docs-old", name: "docs-old", exists: true, closedAt: 1 }], OPEN)).toBeNull();
    // Two closed names start with it: not clear.
    expect(clearClosed("c", [...rows, { id: "x", title: "cache", name: "cache", exists: true, closedAt: 1 }], OPEN)).toBeNull();
  });
  it("the Reopen row says what Enter does; a folder that is gone opens Recently closed", () => {
    expect(reopenRowWords(rows[0])).toEqual({ label: "Reopen api-auth", sub: "Closed · Enter brings it back where it was" });
    expect(reopenRowWords(rows[2]).label).toBe("Reopen gone-one…");
  });
  it("the box wires it: Reopen first on a closed name, no Dispatch row there, closed matches listed", () => {
    expect(TOPBOX_SRC).toContain("boxMode(text, sessions, closed)");
    expect(TOPBOX_SRC).toContain('out.push({ id: "open", label: "Closed session", rows: [reopenRow(closedHit)] });');
    // Dispatch (Enter's send) is only for one or many thoughts, never
    // "closed" (and never a request to stop: topBox.test.ts).
    expect(TOPBOX_SRC).toContain('if (!guest && !stopAsk && (mode === "one" || mode === "many")) {');
    expect(TOPBOX_SRC).toContain('out.push({ id: "closed", label: "Recently closed", rows: closedFound });');
    // The clear closed match leads before a command or a setting.
    const lead = TOPBOX_SRC.indexOf("else if (closedLead) lead =");
    expect(lead).toBeGreaterThan(TOPBOX_SRC.indexOf("if (nameStarts) lead ="));
    expect(lead).toBeLessThan(TOPBOX_SRC.indexOf("commandHolds(q, ranked[0].label)"));
    expect(TOPBOX_SRC).toContain("reopenFromList({ id: r.id, title: r.title })");
  });
});
