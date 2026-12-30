/**
 * Projects: when it will be done (the estimate with its basis, on the list
 * row in place of "last touched") and how far it goes by itself (the limit
 * line, its locked "All the way", the stops it holds and what it did
 * without asking). Every word is the server's; the page only draws it.
 */
import { describe, expect, it, vi } from "vitest";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

const estimate = {
  kind: "days",
  short: "About 4 days after you answer",
  basis: "2 of 6 points met in 2 days of work; 4 points have waited on you for 2 days",
  text: "About 4 days after you answer: 2 of 6 points met in 2 days of work; 4 points have waited on you for 2 days.",
  left_s: 345600,
  yours_points: 4,
};

const limit = {
  to: "ask",
  effective: "ask",
  label: "Ask before each merge",
  says: "MindFlock asks you before each merge. Nothing reaches the main branch or production without your go.",
  check: "",
  rollback: "",
  track: { clean: 3, need: 5 },
  options: [
    { to: "ask", label: "Ask before each merge", locked: false },
    { to: "merge", label: "Merge, ask to deploy", locked: false },
    { to: "all", label: "All the way", locked: true, why: "Needs a production check, a way back (a rollback) and 2 more clean merges (3 of 5)." },
  ],
  held: [{ key: "f1:m1", title: "csv-worker", what: "before merging", why: "", at_words: "2 h ago" }],
  alone: [
    { key: "f0:m1", text: "Merging pdf-worker without asking, once it is green", at_words: "1 h ago", undo: true },
    { key: "f9:m1", text: "Merged api-worker without asking", at_words: "2 d ago", undo: false, link: "https://example.test/pull/12", cant_undo: "Merged already: to take it back, revert it on the main branch." },
  ],
};

describe("the estimate on the list row", () => {
  it("shows the answer with its basis, never the last-touched time", async () => {
    const { EstimateCell } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(createElement(EstimateCell, { row: { estimate, touched_words: "2 h ago", touched_age_s: 7200, touched_at: 1 } as never }));
    expect(html).toContain("About 4 days after you answer");
    expect(html).toContain("2 of 6 points met in 2 days of work; 4 points have waited on you for 2 days");
    expect(html).not.toContain("2 h ago");
  });
  it("keeps last touched for an older server that sends no estimate", async () => {
    const { EstimateCell } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(createElement(EstimateCell, { row: { touched_words: "2 h ago", touched_age_s: 7200, touched_at: 1 } as never }));
    expect(html).toContain("2 h ago");
  });
});

describe("how far it goes by itself", () => {
  it("is one line with what will and will not happen, and each held stop with Go ahead", async () => {
    const { LimitLine } = await import("../components/projects/Limit");
    const html = renderToStaticMarkup(createElement(LimitLine, { page: { id: "p-1", limit } as never }));
    expect(html).toContain("How far it goes by itself:");
    expect(html).toContain("Ask before each merge");
    expect(html).toContain("Nothing reaches the main branch or production without your go.");
    expect(html).toMatch(/<b>csv-worker<\/b> waits for your go before merging/);
    expect(html).toContain(">Go ahead</button>");
    // What it did alone is folded: a count, not a list.
    expect(html).toContain("Done without asking · 2");
    expect(html).not.toContain("Merged api-worker without asking");
  });
  it("starts at As each route says: no level, no hold, the words say so", async () => {
    const { LimitLine } = await import("../components/projects/Limit");
    const unset = {
      ...limit,
      to: "",
      effective: "",
      label: "As each route says",
      says: "Each route stops where its own steps say, as it always has. Choose a level to decide how far this project's routes go without asking.",
      options: [{ to: "", label: "As each route says", locked: false }, ...limit.options],
      held: [],
      alone: [],
    };
    const html = renderToStaticMarkup(createElement(LimitLine, { page: { id: "p-1", limit: unset } as never }));
    expect(html).toContain('data-limit=""');
    expect(html).toContain("As each route says");
    expect(html).toContain("Each route stops where its own steps say, as it always has.");
    expect(html).not.toContain("Go ahead");
  });
  it("draws nothing for an older server", async () => {
    const { LimitLine } = await import("../components/projects/Limit");
    expect(renderToStaticMarkup(createElement(LimitLine, { page: { id: "p-1" } as never }))).toBe("");
  });
});
