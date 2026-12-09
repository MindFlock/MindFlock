/** Guard hooks (backend core.user_guards): Settings → Agent orchestration →
 * Guard hooks (components/settings/screens/GuardHooks.tsx) and the notice a
 * rewritten / failed-open request raises (api/guardNotice.ts).
 *
 * Pinned: a 403 shows the server's refusal instead of any list; an empty list
 * says nothing runs; each row carries its fields, last run, Test and Remove;
 * Save is enabled only with changes; a test result says what the script
 * answered; recent denials are listed; the section is mounted on the
 * orchestration screen; the client toasts a rewrite with both texts. The
 * vitest environment is node: views render through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { src } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { GuardHooksView, runLine } = await import("../components/settings/screens/GuardHooks");
const { guardNoticeText, mayCarryGuard } = await import("../api/guardNotice");
type Listing = import("../components/settings/screens/GuardHooks").GuardListing;
type Hook = import("../components/settings/screens/GuardHooks").GuardHook;

const NOW = 1_800_000_000;
const hook = (extra: Partial<Hook> = {}): Hook => ({
  id: "g1",
  name: "no secrets",
  event: "prompt.send",
  command: "~/bin/check-prompt",
  timeout: 5,
  fail: "open",
  enabled: true,
  ...extra,
});
const listing = (hooks: Hook[], extra: Partial<Listing> = {}): Listing => ({
  hooks,
  events: ["session.create", "agent.launch", "prompt.send"],
  recent: [],
  defaults: { timeout: 5, fail: "open" },
  ...extra,
});
const noop = () => {};
const render = (o: Partial<Parameters<typeof GuardHooksView>[0]> = {}) => {
  const l = o.listing === undefined ? listing([hook()]) : o.listing;
  return renderToStaticMarkup(
    createElement(GuardHooksView, {
      listing: l,
      rows: o.rows ?? l?.hooks ?? [],
      refused: "",
      failed: false,
      dirty: false,
      saving: false,
      tests: {},
      now: NOW,
      onEdit: noop,
      onAdd: noop,
      onRemove: noop,
      onSave: noop,
      onRevert: noop,
      onTest: noop,
      ...o,
    })
  );
};

describe("GuardHooksView", () => {
  it("shows the refusal instead of the hooks to a non-owner", () => {
    const html = render({ listing: null, refused: "this changes how your devices run agents" });
    expect(html).toContain("this changes how your devices run agents");
    expect(html).not.toContain("data-guard-hook");
    expect(html).not.toContain("Add a hook");
  });

  it("says nothing runs when there are no hooks", () => {
    expect(render({ listing: listing([]) })).toContain("No guard hooks: nothing runs");
  });

  it("one row per hook with its fields, Test and Remove", () => {
    const html = render();
    expect(html).toContain('data-guard-hook="g1"');
    expect(html).toContain('value="~/bin/check-prompt"');
    expect(html).toContain("Before a prompt is sent (may rewrite it)");
    expect(html).toContain("If it fails: let through");
    expect(html).toContain(">Test<");
    expect(html).toContain(">Remove<");
  });

  it("Save only with changes; Undo only then", () => {
    expect(render()).toMatch(/guard-save" disabled=""/);
    const dirty = render({ dirty: true });
    expect(dirty).not.toMatch(/guard-save" disabled=""/);
    expect(dirty).toContain("Undo changes");
  });

  it("the last run and a test result", () => {
    const last = { at: NOW - 120, event: "prompt.send", result: "deny" as const, effect: "denied" as const, reason: "has a token", ms: 12, code: 2 };
    const html = render({
      listing: listing([hook({ last })]),
      tests: { 0: { result: "allow", effect: "rewritten", reason: "", code: 0, ms: 9, stdout: "", stderr: "", prompt: "REDACTED" } },
    });
    expect(html).toContain("Last run: denied: has a token · 12 ms · 2m ago");
    expect(html).toContain("Test: rewrote the prompt · 9 ms · exit 0");
    expect(html).toContain("would send “REDACTED”");
  });

  it("lists recent denials and failures", () => {
    const recent = [{ at: NOW - 30, event: "session.create", title: "w1", result: "failed" as const, effect: "failed-open" as const, reason: "timed out after 5s", ms: 5000, code: null, hook: "policy" }];
    const html = render({ listing: listing([], { recent }) });
    expect(html).toContain("Recent denials and failures");
    expect(html).toContain("policy — session.create on w1: failed — let through: timed out after 5s · 5000 ms · 30s ago");
  });

  it("runLine marks a test run", () => {
    expect(runLine({ effect: "allowed", reason: "", ms: 3, test: true })).toBe("allowed · 3 ms · test");
  });
});

describe("guardNotice", () => {
  it("says a rewrite with both texts, and fail-open warnings", () => {
    const body = { sent: true, guard: { allowed: true, rewritten: true, original: "key=abc", sent_text: "key=***", warnings: ["guard hook “x” failed (exited 1); let through"] } };
    const text = guardNoticeText(body);
    expect(text).toContain("rewrote this prompt");
    expect(text).toContain("“key=***”");
    expect(text).toContain("“key=abc”");
    expect(text).toContain("failed (exited 1); let through");
  });
  it("is silent without a guard object", () => {
    expect(guardNoticeText({ sent: true })).toBe("");
    expect(guardNoticeText(null)).toBe("");
    expect(mayCarryGuard('{"sent":true}')).toBe(false);
    expect(mayCarryGuard('{"guard":{}}')).toBe(true);
  });
});

describe("wiring", () => {
  it("the section is on the orchestration screen and the client raises the notice", () => {
    expect(src("components/settings/screens/AgentOrchestration.tsx")).toContain("<GuardHooks />");
    const client = src("api/client.ts");
    expect(client).toContain("guardNoticeText(parse(text))");
  });
});
