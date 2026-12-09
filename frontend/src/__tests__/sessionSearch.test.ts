/** Session search + hand-off, the pure half (lib/sessionSearch.ts): which
 * palette rows a search produces, what a hand-off start sends, and the
 * dialog store. The server side is tests/unit/test_session_search.py and
 * test_session_handoff.py. */

import { describe, it, expect } from "vitest";
import {
  ageText,
  closePastSession,
  handoffCreateBody,
  handoffQuery,
  hitHint,
  openPastSession,
  pastSessionNow,
  searchRows,
  type HandoffSource,
  type SearchHit,
  type SearchResponse,
  type SearchStatus,
} from "../lib/sessionSearch";

const NOW = Date.parse("2026-12-09T12:00:00Z");

function status(over: Partial<SearchStatus> = {}): SearchStatus {
  return {
    available: true,
    enabled: true,
    indexing: false,
    sessions: 3,
    messages: 40,
    bytes: 1000,
    last_pass: null,
    full: false,
    error: "",
    ...over,
  };
}

function hit(over: Partial<SearchHit> = {}): SearchHit {
  return {
    key: 4,
    title: "pay-fix",
    repo: "shop",
    branch: "fix/pay",
    provider: "claude",
    conversation_id: "abc",
    started_at: null,
    updated_at: "2026-12-06T12:00:00Z",
    role: "assistant",
    snippet: "retry\n  runs twice",
    marks: [[0, 5]],
    hits: 2,
    first_prompt: "fix payments",
    state: "closed",
    open: { kind: "reopen", closed_id: "pay-fix-1", title: "pay-fix" },
    ...over,
  };
}

function res(results: SearchHit[], st: Partial<SearchStatus> = {}): SearchResponse {
  return { query: "q", results, status: status(st) };
}

describe("searchRows", () => {
  it("is silent for short queries, no answer yet, or no FTS5", () => {
    expect(searchRows("ab", res([hit()]), false)).toEqual([]);
    expect(searchRows("abc", null, true)).toEqual([]);
    expect(searchRows("abc", res([hit()], { available: false }), false)).toEqual([]);
  });

  it("offers one Turn on row when the index is off, kept open", () => {
    const rows = searchRows("  retry ", res([], { enabled: false }), false);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ kind: "enable", hint: "turn on here", keepOpen: true });
    expect(rows[0].label).toBe("Search past sessions for “retry”");
    // The person is told it copies text before they turn it on.
    expect(rows[0].sub).toContain("copy of their text");
  });

  it("lists hits with a one-line snippet and repo · age · state", () => {
    const rows = searchRows("retry", res([hit()]), false);
    expect(rows).toEqual([
      expect.objectContaining({ kind: "hit", label: "Past session: pay-fix", sub: "retry runs twice" }),
    ]);
    expect(hitHint(hit(), NOW)).toBe("shop · 3 days ago · closed");
  });

  it("shows a quiet row while the first index runs, nothing when done and empty", () => {
    expect(searchRows("retry", res([], { indexing: true }), false)[0].label).toBe("Searching past sessions…");
    expect(searchRows("retry", res([]), false)).toEqual([]);
  });
});

describe("hand-off", () => {
  const src: HandoffSource = {
    title: "pay-fix",
    repo: "/repos/shop",
    folder: "/wt/pay-fix",
    branch: "fix/pay",
    provider: "claude",
    program: "claude",
    conversation_id: "abc",
    transcript: "/t.jsonl",
    folder_exists: true,
  };

  it("starts in the old folder while it exists, else a fresh worktree from the repo", () => {
    expect(handoffCreateBody(src, "codex", "P")).toEqual({ title: "", repo_path: "/wt/pay-fix", program: "codex", prompt: "P" });
    expect(handoffCreateBody({ ...src, folder_exists: false }, "claude", "P")).toEqual({
      title: "",
      repo_path: "/repos/shop",
      program: "claude",
      prompt: "P",
      provisioned: true,
    });
  });

  it("names the conversation by title, closed id or search key", () => {
    expect(handoffQuery({ title: "a b" }, "focused")).toBe("/api/session-handoff?form=focused&title=a+b");
    expect(handoffQuery({ closed_id: "x-1" }, "full")).toBe("/api/session-handoff?form=full&closed_id=x-1");
    expect(handoffQuery({ key: 9 }, "focused")).toBe("/api/session-handoff?form=focused&key=9");
  });

  it("the dialog store opens and closes", () => {
    openPastSession({ target: { closed_id: "x" }, title: "x" });
    expect(pastSessionNow()).toEqual({ target: { closed_id: "x" }, title: "x" });
    closePastSession();
    expect(pastSessionNow()).toBeNull();
  });
});

describe("ageText", () => {
  it("reads like a person", () => {
    expect(ageText(null, NOW)).toBe("");
    expect(ageText("2026-12-09T11:59:30Z", NOW)).toBe("just now");
    expect(ageText("2026-12-09T11:00:00Z", NOW)).toBe("1 h ago");
    expect(ageText("2026-12-08T12:00:00Z", NOW)).toBe("1 day ago");
    expect(ageText("2026-01-01T00:00:00Z", NOW)).toBe("2026-01-01");
  });
});
