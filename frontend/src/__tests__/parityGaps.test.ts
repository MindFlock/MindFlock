/** The gaps the "nothing missing from 0.24" check found (docs/qa/1.0-parity.md,
 * tests/parity/ledger.toml), each closed where SPEC puts it:
 *
 *  U5  This computer › Details: the last-hour graph, Outside MindFlock and
 *      MindFlock itself, read only while the fold is open.
 *  U2  Usage history: each span with its cost and the four kinds of tokens.
 *  T18 Under 600 px the bell, ⋯ More, Help and Settings stay in the window.
 *  Q15 A card to check offers "Have an agent review it" on the desktop.
 *  K9  A bindable "Canvas" action with no default key.
 *  S19 A computer's needs-you count in its group label's tooltip, one click
 *      from Needs you for that computer. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code, css } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})) }));

const { historyRows, openNowAgg, HISTORY_COLUMNS } = await import("../components/usage/usageModel");
const { HistoryTable } = await import("../components/usage/UsagePopover");
const { reviewCard } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { keepsCard } = await import("../components/decisions/kinds/extra");
const K = await import("../lib/keymap");
const { buildSheet, sheetColumns } = await import("../components/palette/ShortcutsSheet");

describe("U2: Usage history says the four kinds of tokens per span", () => {
  const span = (cost: number, n: number) => ({ cost, in: n, out: n / 10, cache_read: n * 4, cache_write: n / 2 });

  it("one row per span, Open now first, each with its cost and sent · written · re-read · saved to cache", () => {
    expect(HISTORY_COLUMNS).toEqual(["Cost", "Sent", "Written", "Re-read", "Saved to cache"]);
    const open = openNowAgg([
      { tokens_cost: 1, tokens_in: 1000, tokens: 100, tokens_cache_read: 4000, tokens_cache_write: 500 },
      { tokens_cost: 0.5, tokens_in: 1000, tokens: 100, tokens_cache_read: 4000, tokens_cache_write: 500 },
    ]);
    expect(open).toEqual({ cost: 1.5, in: 2000, out: 200, cache_read: 8000, cache_write: 1000 });
    const rows = historyRows(open, { day: span(3, 10000), week: span(9, 50000) } as never);
    expect(rows.map((r) => r.span)).toEqual(["Open now", "24 hours", "7 days", "30 days", "12 months"]);
    expect(rows[0].cells).toHaveLength(5);
    expect(rows[0].cells![0]).toMatch(/^~\$1\.5/);
    expect(rows[1].cells![0]).toMatch(/^~\$3/);
    expect(rows[3].cells).toBeNull();
    expect(historyRows(openNowAgg([]), null)[0].cells).toBeNull();
  });

  it("draws a head of the five columns and says nothing yet for an empty span", () => {
    const html = renderToStaticMarkup(createElement(HistoryTable, { rows: historyRows(null, { day: span(3, 10000) } as never), plan: true }));
    for (const c of ["Cost", "Sent", "Written", "Re-read", "Saved to cache"]) expect(html).toContain(">" + c + "</th>");
    expect(html).toContain('title="Cost at API prices"');
    expect(html).toContain('title="Re-read from cache"');
    expect(html).toContain(">nothing yet</td>");
  });

  it("the gauges nothing mounted are gone: their contents live in the bottom bar", () => {
    for (const f of ["components/usage/TopGauges.tsx", "components/usage/Gauge.tsx", "components/usage/OverallUsage.tsx"]) expect(() => code(f)).toThrow();
    expect(code("components/usage/UsagePopover.tsx")).toContain("<UsageHistoryBody usage={usage} open={openNowAgg(rows || [])} />");
  });
});

describe("U5: This computer has a Details fold", () => {
  it("in the popover's body, calm or short, with the three parts, mounted only while open", () => {
    const pop = code("components/bars/items/memory/MemoryPopover.tsx");
    expect(pop).toMatch(/<OtherComputersSection rows=\{view\.others\} onOpen=\{onOpen\} \/>\}\s*<DetailsFold \/>/);
    expect(pop).toContain("{open ? <MemoryDetails /> : null}");
    expect(pop).toContain("<span>Details</span>");
    const mem = code("components/usage/OverallMemory.tsx");
    const details = mem.slice(mem.indexOf("export function MemoryDetails()"));
    expect(details).toContain("<MemorySpark spark={spark} />");
    expect(details).toContain("Outside MindFlock");
    expect(details).toContain("<SelfMemorySection open />");
  });
});

describe("T18: under 600 px the right-hand buttons stay in the window", () => {
  it("the rest shrinks: no hairline, + New keeps its +, the box gives way to 36 px", () => {
    const c = css("components/TopBar.css");
    const narrow = c.slice(c.indexOf("@media (max-width: 599px)"));
    expect(narrow).toContain("minmax(36px, 540px)");
    expect(narrow).toMatch(/\.tb-hair \{\s*display: none;/);
    expect(narrow).toMatch(/\.tb-new-word \{\s*display: none;/);
    const bar = code("components/TopBar.tsx");
    expect(bar).toContain('aria-label="New session"');
    expect(bar).toContain('<span className="tb-new-word">New</span>');
  });
});

describe("Q15: a card to check offers an agent's review on the desktop", () => {
  const c = { id: "c1", session: "csv-export", title: "CSV export", claims: [{ text: "Exports a CSV" }], steps: [], finished_at: 1 } as never;

  it("in ⋯, with SPEC §6.2's words, sending the card's check", () => {
    const face = cardFace(reviewCard(c, { title: "csv-export" } as never));
    const b = face.extras.find((x) => x.label === "Have an agent review it");
    expect(b).toBeTruthy();
    expect(b!.run).toEqual({ do: "op", op: { op: "extra", act: "agent_check", id: "c1" } });
    // It keeps the card: it waits for the agent's verdict.
    expect(keepsCard(b!.run.do === "op" ? b!.run.op : null)).toBe(true);
    expect(keepsCard({ op: "verdict", verdict: "looks_good" })).toBe(false);
  });

  it("not on a card from another computer, and the run posts the check", () => {
    const remote = { ...(c as object), session: "mini::csv-export" } as never;
    expect(cardFace(reviewCard(remote, undefined)).extras.some((x) => x.label === "Have an agent review it")).toBe(false);
    expect(code("components/decisions/kinds/extraRun.ts")).toMatch(/case "agent_check":\s*await postCheck\(op\.id\);/);
    expect(code("components/decisions/DecisionsView.tsx")).toContain('decide(card, "approve", text, "right", r.op, word, keepsCard(r.op))');
    expect(code("components/grid/PaneDecision.tsx")).toContain('decide(card, "approve", text, x, r.op, word, keepsCard(r.op))');
  });
});

describe("K9: a bindable Canvas action, no default key", () => {
  it("is in the keymap with no key, so nothing clashes and nothing is advertised", () => {
    const e = K.KEYMAP.find((b) => b.id === "canvas")!;
    expect(e.key).toBe("");
    expect(e.help?.[0]).toBe("Navigation");
    expect(e.help?.[2]).toMatch(/^Canvas — /);
    expect(K.defaultCombosFor("canvas")).toEqual([]);
    expect(K.shortcutLabels("canvas")).toEqual([]);
    expect(K.comboProblem({ key: "y", mod: true, shift: true }, "canvas")).toBeNull();
  });

  it("Settings › Keyboard lists it (No key); the read-only sheet leaves it out", () => {
    const rows = buildSheet().flatMap(([, r]) => r);
    const row = rows.find((r) => r[2]?.id === "canvas")!;
    expect(row[0]).toBe("");
    expect(sheetColumns(buildSheet()).flatMap((col) => col.rows).some((r) => r[2]?.id === "canvas")).toBe(false);
    expect(code("components/settings/screens/Keyboard.tsx")).toContain('<span className="kb-combos kb-nokey">No key</span>');
  });

  it("a key given to it goes to the Canvas and back", () => {
    K.setKeyCombos("canvas", [{ key: "m", mod: true, shift: true }]);
    try {
      expect(K.shortcutLabels("canvas")).toEqual(["Ctrl+Shift+M"]);
      expect(K.comboProblem({ key: "m", mod: true, shift: true }, "view")).toMatch(/already Canvas/);
    } finally {
      K.resetKeyOverride("canvas");
    }
    expect(code("lib/keymap.ts")).toContain('run: () => setView(useUi.getState().view === "sky" ? "grid" : "sky"),');
  });
});

describe("S19: a computer's needs-you count", () => {
  it("is in its group label's tooltip, and its count opens Needs you for that computer", () => {
    const g = code("components/sidebar/DeviceGroups.tsx");
    expect(g).toContain('props.title + (counts.needs ? "  ·  " + counts.needs : "")');
    expect(g).toContain('title={counts.needs + " — open Needs you for " + props.label}');
    expect(g).toContain("useUi.getState().openDecisions({ scope: { device: props.needsScope } })");
    const s = code("components/sidebar/Sidebar.tsx");
    expect(s).toContain('needsScope=""');
    expect(s).toContain("needsScope={dkey}");
  });
});
