/** The pane's checks row rendered (server-side, the vitest env has no DOM):
 * nothing without an open PR; with one, the row from cached data —
 * the line, the actions, and the rows once opened are pinned in
 * prChecks.test.ts. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { PaneChecksStrip } = await import("../components/checks/PaneChecksStrip");

function render(inst: Parameters<typeof PaneChecksStrip>[0]["inst"], data?: unknown): string {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  if (data) c.setQueryData(["pr-checks", inst.title, String(inst.merge_state?.checks || "")], data);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, createElement(PaneChecksStrip, { inst })));
}

describe("PaneChecksStrip", () => {
  it("draws nothing without an open PR", () => {
    expect(render({ title: "s1", stage: "pushed" })).toBe("");
  });

  it("falls back to the row's verdict while loading", () => {
    const html = render({ title: "s1", stage: "pr", merge_state: null });
    expect(html).toContain('aria-label="Pull request checks"');
    expect(html).toContain("Checks");
  });

  it("shows the failing line and Fix checks from the server's document", () => {
    const html = render(
      { title: "s1", stage: "pr" },
      {
        title: "s1",
        branch: "feat",
        pr: { number: 3, url: "u", state: "OPEN", head: "", base: "main" },
        head_sha: "",
        checks: [
          { id: "c1", kind: "check", name: "unit <tests>", state: "failed", conclusion: "failure", seconds: 61, url: "u", app: "", job_id: 1, summary: "" },
        ],
        summary: { verdict: "failed", total: 1, failed: 1, pending: 0, passed: 0, skipped: 0 },
        comments: { unresolved: 1, error: "" },
        conflicts: [],
        next_step: { step: "fix_checks", label: "Fix checks", why: "1 check failing" },
        watch: { mode: "off" },
        why: "",
        rate_limited_until: 0,
        fetched_at: 1,
      },
    );
    expect(html).toContain("pc-strip is-failed");
    // A check's name is the CI config's text: escaped like any other.
    expect(html).toContain("1 check failing: unit &lt;tests&gt;");
    expect(html).toContain(">Fix checks<");
    expect(html).toContain(">Resolve comments<");
    expect(html).toContain('aria-pressed="false"');
  });
});
