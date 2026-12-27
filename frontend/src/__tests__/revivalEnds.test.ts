/** "Restarting db-migration…" ends (judge 3, D6): the deck's line for a
 * session it brought back (Restart, Resume, Reopen, Wake) says it started,
 * or "Didn't start: <why> · Open" — it never spins after the agent stopped
 * coming back. The judge pressed Y (Restart it) on db-migration; two minutes
 * later the pill still said "Restarting db-migration…" while the list said
 * "Agent closed". */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { revivalState, revivalWords, REVIVAL_WAIT_MS } = await import("../lib/deckSend");
const { RevivingLines } = await import("../components/decisions/DecisionsView");

const AT = 1_800_000_000_000;
const rev = (how = "restarted") => ({ title: "db-migration", how, queued: false, at: AT });
const seen = (extra: Partial<Instance> = {}) => ({ activity: "offline", status: "running", ...extra }) as Instance;

describe("where a revival is", () => {
  it("coming back, right after the press (the list read before it still says offline)", () => {
    expect(revivalState(rev(), seen(), AT + 500).state).toBe("coming");
    expect(revivalState(rev(), seen({ activity: "idle" }), AT + 500).state).toBe("coming");
  });
  it("started, once it is up: idle, working, asking", () => {
    for (const activity of ["idle", "working", "clarify"] as const) expect(revivalState(rev(), seen({ activity }), AT + 4000).state).toBe("started");
  });
  it("didn't start, with the server's reason: closed again, its start failed, it gave up", () => {
    expect(revivalState(rev(), seen({ held_offline: true, held_since: AT / 1000 + 3, held_reason: "the agent crashed" }), AT + 4000)).toMatchObject({ state: "failed", why: "the agent crashed" });
    expect(revivalState(rev(), seen({ start_failed: { error: "claude exited 1", at: AT / 1000 + 2 } }), AT + 4000)).toMatchObject({ state: "failed", why: "claude exited 1" });
    expect(revivalState(rev(), seen({ agent_start: { state: "gave_up", text: "Couldn't start: the disk is full" } as Instance["agent_start"] }), AT + 4000)).toMatchObject({ state: "failed", why: "the disk is full" });
  });
  it("an old hold (from before the press) is not this revival's answer", () => {
    expect(revivalState(rev(), seen({ held_offline: true, held_since: AT / 1000 - 600, held_reason: "the server restarted" }), AT + 4000).state).toBe("coming");
  });
  it("didn't start, when nothing came of it for a while: the stub that closes again", () => {
    expect(revivalState(rev(), seen(), AT + REVIVAL_WAIT_MS - 1000).state).toBe("coming");
    expect(revivalState(rev(), seen(), AT + REVIVAL_WAIT_MS + 1000)).toMatchObject({ state: "failed", why: "its agent closed again" });
  });
  it("waiting for memory is a wait with its own row, not a failure", () => {
    expect(revivalState(rev(), seen({ waiting_for_memory: { title: "db-migration" } as Instance["waiting_for_memory"] }), AT + REVIVAL_WAIT_MS * 3).state).toBe("coming");
  });
  it("gone from the list: didn't start", () => {
    expect(revivalState(rev(), null, AT + 6000)).toMatchObject({ state: "failed" });
  });
});

describe("its line", () => {
  const html = (end?: ReturnType<typeof revivalState>, how = "restarted") => renderToStaticMarkup(createElement(RevivingLines, { items: [{ ...rev(how), end }] }));
  it("spins only while it is coming back, for Restart, Resume, Reopen and Wake", () => {
    for (const [how, ing] of [
      ["restarted", "Restarting"],
      ["resumed", "Resuming"],
      ["reopened", "Reopening"],
      ["woke", "Waking"],
    ]) {
      const h = html(undefined, how);
      expect(h).toContain(ing + " db-migration…");
      expect(h).toContain("dc-spin");
    }
  });
  it("started: says so, no spinner", () => {
    const h = html({ state: "started", since: AT });
    expect(h).toContain("db-migration started");
    expect(h).not.toContain("dc-spin");
    expect(h).not.toContain("Restarting");
  });
  it("didn't start: why, and Open; no spinner", () => {
    const h = html({ state: "failed", why: "its agent closed again", since: AT });
    expect(revivalWords("db-migration", { state: "failed", why: "its agent closed again", since: AT })).toBe("Didn't start: db-migration — its agent closed again");
    expect(h).toContain("Didn&#x27;t start: db-migration — its agent closed again");
    expect(h).toMatch(/<button[^>]*dc-rev-open[^>]*>Open<\/button>/);
    expect(h).not.toContain("dc-spin");
  });
});
