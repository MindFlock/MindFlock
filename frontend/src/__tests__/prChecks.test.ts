/** The pane's checks row: what it says and which buttons it offers
 * (lib/prChecks checksStripView), pure. The server side is
 * tests/unit/test_pr_checks.py. */

import { describe, expect, it } from "vitest";
import {
  checkGlyph,
  checksRefetchMs,
  checksRowShown,
  checksStripView,
  durationWord,
  type CheckRow,
  type PrChecksDoc,
} from "../lib/prChecks";

function row(name: string, state: string, extra: Partial<CheckRow> = {}): CheckRow {
  return {
    id: "c" + name,
    kind: "check",
    name,
    state,
    conclusion: state === "failed" ? "failure" : state === "passed" ? "success" : "",
    seconds: 12,
    url: "https://github.com/o/r/runs/1",
    app: "GitHub Actions",
    job_id: 1,
    summary: "",
    ...extra,
  };
}

function doc(checks: CheckRow[], extra: Partial<PrChecksDoc> = {}): PrChecksDoc {
  const count = (s: string) => checks.filter((c) => c.state === s).length;
  const failed = count("failed");
  const pending = count("pending");
  return {
    title: "s1",
    branch: "feat",
    pr: { number: 12, url: "u", state: "OPEN", head: "a".repeat(40), base: "main" },
    head_sha: "a".repeat(40),
    checks,
    summary: {
      verdict: failed ? "failed" : pending ? "pending" : checks.length ? "ok" : "none",
      total: checks.length,
      failed,
      pending,
      passed: count("passed"),
      skipped: count("skipped"),
    },
    comments: { unresolved: 0, error: "" },
    conflicts: [],
    next_step: { step: failed ? "fix_checks" : "merge", label: failed ? "Fix checks" : "Merge", why: "" },
    watch: { mode: "off" },
    why: "",
    rate_limited_until: 0,
    fetched_at: 1,
    ...extra,
  };
}

describe("checksStripView", () => {
  it("names the failing checks and offers Fix checks as the step", () => {
    const v = checksStripView(doc([row("test", "failed"), row("lint", "failed"), row("e2e", "failed"), row("build", "passed")]));
    expect(v.tone).toBe("failed");
    expect(v.line).toBe("3 checks failing: test, lint… · 1 of 4 passed");
    expect(v.actions.map((a) => a.key)).toEqual(["fix", "watch", "details"]);
    expect(v.actions[0].primary).toBe(true);
    // The step is the button itself, not a second "Next:" label.
    expect(v.next).toBe("");
  });

  it("offers Resolve comments only with unresolved threads", () => {
    const d = doc([row("build", "passed")], {
      comments: { unresolved: 2, error: "" },
      next_step: { step: "resolve_comments", label: "Resolve comments", why: "2 unresolved review threads" },
    });
    const v = checksStripView(d);
    expect(v.line).toBe("All 1 check passed · 2 review threads open");
    expect(v.actions.find((a) => a.key === "resolve")?.primary).toBe(true);
    expect(v.actions.some((a) => a.key === "fix")).toBe(false);
    const none = checksStripView(doc([row("build", "passed")], { comments: { unresolved: null, error: "no token" } }));
    expect(none.actions.some((a) => a.key === "resolve")).toBe(false);
  });

  it("shows any other next step as a calm label", () => {
    const v = checksStripView(doc([row("build", "passed")], { next_step: { step: "update_branch", label: "Update branch", why: "the base moved ahead" } }));
    expect(v.next).toBe("Next: Update branch");
    expect(v.nextTitle).toBe("the base moved ahead");
    expect(checksStripView(doc([row("b", "passed")], { next_step: { step: "none", label: "", why: "" } })).next).toBe("");
  });

  it("reads running checks and the watch switch", () => {
    const v = checksStripView(doc([row("a", "pending"), row("b", "passed")], { watch: { mode: "standing" } }));
    expect(v.tone).toBe("pending");
    expect(v.line).toBe("1 check running · 1 of 2 passed");
    const w = v.actions.find((a) => a.key === "watch")!;
    expect(w.label).toBe("Watching");
    expect(w.pressed).toBe(true);
  });

  it("says why when the checks can't be read, and falls back while loading", () => {
    expect(checksStripView(doc([], { why: "no GitHub token is set up", summary: { verdict: "unknown", total: 0, failed: 0, pending: 0, passed: 0, skipped: 0 } })).line).toBe(
      "Checks: no GitHub token is set up",
    );
    const loading = checksStripView(undefined, "failed");
    expect(loading.line).toBe("Checks failing");
    expect(loading.tone).toBe("failed");
    expect(loading.actions).toEqual([]);
  });

  it("toggles the details label", () => {
    const d = doc([row("b", "passed")]);
    expect(checksStripView(d, "", true).actions.find((a) => a.key === "details")?.label).toBe("Hide");
  });
});

describe("helpers", () => {
  it("durations, glyphs, refetch and when the row shows", () => {
    expect(durationWord(45)).toBe("45s");
    expect(durationWord(185)).toBe("3m 05s");
    expect(durationWord(3720)).toBe("1h 02m");
    expect(durationWord(null)).toBe("");
    expect(checkGlyph("failed")).toBe("st-failed");
    expect(checkGlyph("passed")).toBe("check");
    expect(checksRefetchMs(doc([row("a", "pending")]))).toBe(20_000);
    expect(checksRefetchMs(undefined)).toBe(120_000);
    expect(checksRowShown({ stage: "pr" })).toBe(true);
    expect(checksRowShown({ stage: "pushed" })).toBe(false);
  });
});
