/** Judge 8 daily 5: a session's line in the sidebar must not be calmer than
 * its card. The card decides the line (backend core.decisions
 * `session_line`, pinned in tests/unit/test_card_line.py); the row reads it
 * from the served card (lib/oneList cardLineOf), never from a second rule.
 * Each pair: the card as served, and the row of the same session. */

import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { cardLineOf } = await import("../lib/oneList");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { deriveSessionState } = await import("../lib/sessionState");
import { code } from "./sourceText";

const NOW = 1_800_000_000;
const row = (title: string, over: Partial<Instance> = {}): Partial<Instance> => ({
  title,
  status: "running" as Instance["status"],
  activity: "idle",
  activity_since: NOW - 300,
  ...over,
});
type Card = { id: string; session: { title: string; device?: string } | null; headline: string; short: string; line?: { state: "failed" | "review" | "landed"; word: string } | null };
const list = (cards: Card[]) => ({ cards }) as unknown as Parameters<typeof cardLineOf>[0];
const railOf = (inst: Partial<Instance>, cards: Card[]) =>
  rowStatus(inst, deriveSessionState(inst, { activity: String(inst.activity || "idle"), focused: null, now: NOW * 1000 }), null, cardLineOf(list(cards), String(inst.title)));

// The cards as GET /api/decisions serves them (the shapes test_card_line.py pins).
const PR_FAILED: Card = { id: "c1", session: { title: "release-notes" }, headline: "Pushed, but couldn't open the PR: gh not available", short: "PR didn't open", line: { state: "failed", word: "PR didn't open" } };
const LANDED: Card = { id: "c2", session: { title: "theme-toggle" }, headline: "Already landed: PR #312 merged. Dark mode follows the system", short: "Landed", line: { state: "landed", word: "Landed" } };
const READY_PR: Card = { id: "c3", session: { title: "search-index" }, headline: "Pushed: faster search", short: "Ready for a PR", line: { state: "review", word: "Ready for a PR" } };

describe("the row says what its card decided", () => {
  it("the PR failed: Failed, 'PR didn't open' — not 'Ready to review'", () => {
    const inst = row("release-notes", { stage: "pushed" as Instance["stage"], ready_to_check: { card: "c_rn", since: NOW - 60 } } as Partial<Instance>);
    // Without the card the old rule said it calmly.
    expect(railOf(inst, []).line).toBe("Ready to review");
    const r = railOf(inst, [PR_FAILED]);
    expect(r.state).toBe("failed");
    expect(r.line).toBe(PR_FAILED.short);
    expect(r.needsYou).toBe(true);
  });

  it("the PR merged: Landed — not 'Ready to review'", () => {
    const inst = row("theme-toggle", { ready_to_check: { card: "c_tt", since: NOW - 60 } } as Partial<Instance>);
    const r = railOf(inst, [LANDED]);
    expect(r.state).toBe("landed");
    expect(r.line).toBe(LANDED.short);
    expect(r.needsYou).toBe(false);
  });

  it("pushed and ready: the card's own words", () => {
    const r = railOf(row("search-index", { stage: "pushed" as Instance["stage"] }), [READY_PR]);
    expect([r.state, r.line]).toEqual(["review", READY_PR.short]);
  });

  it("and the list row (short) says the same words as the line, for each pair", () => {
    for (const c of [PR_FAILED, LANDED, READY_PR]) expect(railOf(row(c.session!.title), [c]).line, c.id).toBe(c.short);
  });

  it("never over what the row itself must say: working, asking", () => {
    expect(railOf(row("release-notes", { activity: "working" }), [PR_FAILED]).state).toBe("working");
  });

  it("asleep, its card still leads, 'asleep' the second word (judge 9, finding 3: Needs you and the row agree)", () => {
    const r = railOf(row("release-notes", { sleeping: { since: NOW - 60 } } as Partial<Instance>), [PR_FAILED]);
    expect(r.state).toBe("failed");
    expect(r.line).toBe(PR_FAILED.line!.word + " · asleep");
  });

  it("only its own session's card, never another device's", () => {
    expect(cardLineOf(list([PR_FAILED]), "other")).toBeNull();
    expect(cardLineOf(list([{ ...PR_FAILED, session: { title: "release-notes", device: "mac-mini" } }]), "release-notes")).toBeNull();
    expect(cardLineOf(list([{ ...PR_FAILED, line: null }]), "release-notes")).toBeNull();
    expect(cardLineOf(null, "release-notes")).toBeNull();
  });

  it("the sidebar row passes its card in", () => {
    expect(code("components/sidebar/SidebarRow.tsx")).toContain("const status = rowStatus(inst, ss, noAgent, cardLineOf(oneList, title));");
  });
});
