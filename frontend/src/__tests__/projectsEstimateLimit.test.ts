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

describe("the list row (w200)", () => {
  // The estimate left the list: a row says how the project is doing in one
  // sentence with its steps to done (core.project_rows), not when it ends.
  const row = {
    id: "o-0123456789",
    name: "acme-web: Theme toggle",
    sessions: 2,
    status: "2 working, 1 waits for your answer, nothing merged yet",
    steps: [
      { key: "built", label: "built", state: "done" },
      { key: "checked", label: "checked", state: "now" },
      { key: "merged", label: "merged", state: "todo" },
      { key: "shipped", label: "shipped", state: "todo" },
    ],
    needs_you: 1,
    needs_you_hash: "#needs-you/theme-1",
    reports_to: ["Dana"],
    touched_words: "3 h ago",
    group: "you",
  };
  it("says its name, sessions, one status sentence, steps, needs you and reports to", async () => {
    const { ProjectRow } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(createElement(ProjectRow, { row: row as never }));
    expect(html).toContain("acme-web: Theme toggle");
    expect(html).toContain("2 sessions");
    expect(html).toContain("2 working, 1 waits for your answer, nothing merged yet");
    expect(html).toContain("needs you: 1");
    expect(html).toContain("reports to Dana");
    expect(html).toContain("3 h ago");
    expect(html).toContain('class="pj-step is-now"');
    expect(html).toContain('aria-label="Now: checked"');
    expect(html).not.toContain("…");
  });
  it("puts needs you right after the name and the time in its own column; a dot only when it needs you (the judge)", async () => {
    const { ProjectRow } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(createElement(ProjectRow, { row: row as never }));
    expect(html.indexOf("pj-needs")).toBeGreaterThan(html.indexOf("pj-name"));
    expect(html.indexOf("pj-needs")).toBeLessThan(html.indexOf("pj-when"));
    expect(html).toContain('class="pj-mark is-you"');
    const calm = renderToStaticMarkup(createElement(ProjectRow, { row: { ...row, needs_you: 0 } as never }));
    expect(calm).toContain('class="pj-mark"');
    expect(calm).not.toContain("is-you");
  });
  it("marks done, now and not yet apart without a legend: a tick, a filled dot and the -ing word, grey", async () => {
    const { Steps } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(
      createElement(Steps, {
        steps: [
          { key: "built", label: "built", state: "done" },
          { key: "checked", label: "checked", state: "done" },
          { key: "merged", label: "merging", state: "now" },
          { key: "shipped", label: "shipped", state: "todo" },
        ],
      })
    );
    expect(html).toContain('data-icon="check"');
    expect(html).toContain('<span class="pj-step-dot"></span>merging');
    expect(html).toContain('class="pj-step is-todo" aria-hidden="true">shipped');
    expect(html).not.toContain("·");
  });
  it("shows no needs-you and no reports-to when there are none", async () => {
    const { ProjectRow } = await import("../components/projects/ProjectsList");
    const html = renderToStaticMarkup(createElement(ProjectRow, { row: { ...row, needs_you: 0, reports_to: [] } as never }));
    expect(html).not.toContain("needs you");
    expect(html).not.toContain("reports to");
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
