/** The To-do dialog's check cards (components/todo/review, docs/vision/todo.md
 * "Check cards"): which cards "Ready to check" lists, the row's status chip,
 * the proof count, the Looks good note, the actions' wire shapes and their
 * optimistic edits, and the markup of the list and the card. The vitest
 * environment is node, so views are checked through react-dom/server. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/sessionActions", () => ({ selectSession: vi.fn() }));

import type { ReviewCard } from "../components/todo/review/types";
import {
  cardStatus,
  isListed,
  listedCards,
  proofCount,
  looksGoodNote,
  looksLikeCommand,
  verdictToast,
  laneEffect,
  outcomeOf,
  NOTHING_SHIPS,
  OUTCOME_HOLD_MS,
  sendBackDefault,
  byLabel,
} from "../components/todo/review/model";
import { REVIEW_KEY, followOutcome, postCheck, postStep, postVerdict } from "../components/todo/review/data";
import { toast } from "../lib/toast";
import { ReadyToCheckList, CheckCardView } from "../components/todo/review";
import { queryClient } from "../state/queries";

function card(over: Partial<ReviewCard> = {}): ReviewCard {
  return {
    id: "rv_alpha",
    session: "alpha",
    title: "Add the export button",
    branch: "emandel2630/alpha",
    base: "main",
    ahead: 2,
    diff: { files: 3, added: 42, removed: 7 },
    pr: null,
    finished_at: 1_000,
    claims: [
      { text: "Export writes a CSV", evidence: { result: "pass", how: "npm test -- export", by: "agent" } },
      { text: "Button shows in the toolbar", evidence: { result: "none" } },
    ],
    steps: [{ text: "Click Export", expect: "a CSV downloads", result: null }],
    verdict: { state: "open" },
    check: null,
    ...over,
  };
}

const NONE = { result: "none" as const };

describe("the status chip", () => {
  it("reads 'Agent checking…' while a check is in flight", () => {
    expect(cardStatus(card({ check: { session: "chk", state: "working" } }))).toEqual({ kind: "checking", label: "Agent checking…" });
    // A finished check does not hold the chip.
    expect(cardStatus(card({ check: { session: "chk", state: "done" } })).kind).not.toBe("checking");
  });

  it("reads 'sent back' for a card sent back before", () => {
    expect(cardStatus(card({ verdict: { state: "sent_back", at: 500 } })).label).toBe("sent back");
  });

  it("counts failed claims and Doesn't steps", () => {
    const c = card({
      claims: [{ text: "a", evidence: { result: "fail" } }],
      steps: [{ text: "s", expect: "e", result: "doesnt" }],
    });
    expect(cardStatus(c)).toEqual({ kind: "failed", label: "2 failed" });
  });

  it("reads 'claims, no proof' when no claim has evidence", () => {
    const c = card({ claims: [{ text: "a", evidence: NONE }, { text: "b", evidence: NONE }] });
    expect(cardStatus(c)).toEqual({ kind: "no_proof", label: "claims, no proof" });
  });

  it("reads 'all checked' when every claim passed and no step doesn't", () => {
    const c = card({
      claims: [{ text: "a", evidence: { result: "pass" } }],
      steps: [{ text: "s", expect: "e", result: "works" }],
    });
    expect(cardStatus(c)).toEqual({ kind: "all_checked", label: "all checked" });
  });

  it("else counts the claims still without proof", () => {
    expect(cardStatus(card())).toEqual({ kind: "unchecked", label: "1 of 2 unchecked" });
  });

  it("an empty claim list is never 'all checked'", () => {
    expect(cardStatus(card({ claims: [], steps: [] })).kind).toBe("no_proof");
  });
});

describe("which cards are listed", () => {
  it("lists open cards, newest finish first, and drops decided ones", () => {
    const cards = [
      card({ id: "a", finished_at: 10 }),
      card({ id: "b", finished_at: 30 }),
      card({ id: "c", verdict: { state: "looks_good", at: 40 } }),
      card({ id: "d", verdict: { state: "dismissed", at: 40 } }),
    ];
    expect(listedCards(cards).map((c) => c.id)).toEqual(["b", "a"]);
  });

  it("a sent-back card comes back only once its agent finished again", () => {
    expect(isListed(card({ verdict: { state: "sent_back", at: 2_000 }, finished_at: 1_000 }))).toBe(false);
    expect(isListed(card({ verdict: { state: "sent_back", at: 2_000 }, finished_at: 3_000 }))).toBe(true);
  });
});

describe("proof and words", () => {
  it("counts claims with proof either way", () => {
    expect(proofCount([{ text: "a", evidence: { result: "fail" } }, { text: "b", evidence: { result: "pass" } }, { text: "c", evidence: NONE }])).toEqual({
      proved: 2,
      total: 3,
    });
  });

  it("says what Looks good does by the session's Fast-track", () => {
    // The server's words (decisions.py _lane_effect), the same on every surface.
    expect(looksGoodNote(null)).toBe("Marks it reviewed — nothing ships");
    expect(looksGoodNote("leave")).toBe("Marks it reviewed — nothing ships");
    expect(looksGoodNote("commit", card())).toBe("Commits the work on emandel2630/alpha");
    expect(looksGoodNote("push")).toBe("Commits and pushes it to origin");
    expect(looksGoodNote("pr", card())).toBe("Commits, pushes and opens a PR into main");
    expect(laneEffect("pr")).toBe("Commits, pushes and opens a PR into its base branch");
    // Never merges unless the rung is merge.
    expect(looksGoodNote("pr")).not.toMatch(/merges/);
    expect(looksGoodNote("merge", card())).toBe("Commits, pushes, opens a PR into main and merges it when checks pass");
  });

  it("the server's effect line wins over the session's lane", () => {
    // A route's ship stop armed a rung the row's lane does not show yet.
    const c = card({ ship: { far: "pr", effect: "Commits, pushes and opens a PR into develop" } });
    expect(looksGoodNote(null, c)).toBe("Commits, pushes and opens a PR into develop");
    expect(looksGoodNote("pr", card({ ship: { far: "", effect: "Marks it reviewed — nothing ships" } }))).toBe("Marks it reviewed — nothing ships");
  });

  it("tells a command from prose", () => {
    expect(looksLikeCommand("npm test -- export")).toBe(true);
    expect(looksLikeCommand("uv run pytest tests/unit")).toBe(true);
    expect(looksLikeCommand("Opened the page and looked")).toBe(false);
  });

  it("names who checked", () => {
    expect(byLabel("independent")).toBe("independent check");
    expect(byLabel("you")).toBe("you");
    expect(byLabel(undefined)).toBe("");
  });

  it("the toast prefers the server's sentence", () => {
    expect(verdictToast("looks_good", card(), { message: "Pushed alpha" })).toBe("Pushed alpha");
    expect(verdictToast("send_back", card(), {})).toBe("Sent back to alpha with your note");
  });

  it("the toast says the server's detail: it reads `detail`, which it used to drop", () => {
    // The reply POST /verdict really sends ({card, shipping, detail}).
    const shipping = { shipping: "pr", detail: "Marked reviewed. Committing, pushing and opening a PR into main" };
    expect(verdictToast("looks_good", card(), shipping)).toBe(shipping.detail);
    expect(verdictToast("looks_good", card(), { shipping: null, detail: NOTHING_SHIPS })).toBe("Marked reviewed — nothing ships");
    // No word from the server: what the reply shows, never "on its way".
    expect(verdictToast("looks_good", card(), { shipping: null })).toBe(NOTHING_SHIPS);
    expect(verdictToast("looks_good", card(), { shipping: "push" })).toBe("Marked reviewed. Fast-track carries “Add the export button” on");
    expect(verdictToast("looks_good", card())).not.toMatch(/on its way/);
  });

  it("reads a ship's outcome off the todo.review event for its card only", () => {
    expect(outcomeOf("rv_alpha", { reason: "outcome", id: "rv_alpha", outcome: "PR #412 opened into main", final: true })).toEqual({ line: "PR #412 opened into main", final: true });
    expect(outcomeOf("rv_alpha", { reason: "outcome", id: "rv_beta", outcome: "Pushed", final: false })).toBeNull();
    expect(outcomeOf("rv_alpha", { reason: "verdict", id: "rv_alpha" })).toBeNull();
    expect(outcomeOf("rv_alpha", { reason: "outcome", id: "rv_alpha", outcome: " " })).toBeNull();
    expect(outcomeOf("rv_alpha", null)).toBeNull();
  });

  it("a bare Send back still carries what failed", () => {
    const c = card({ claims: [{ text: "x works", evidence: { result: "fail" } }], steps: [{ text: "click y", expect: "", result: "doesnt" }] });
    expect(sendBackDefault(c)).toBe("Claim failed: x works\nDoesn't work: click y");
  });
});

describe("the actions", () => {
  beforeEach(() => {
    api.mockReset();
    queryClient.setQueryData(REVIEW_KEY, [card()]);
  });

  const cached = () => queryClient.getQueryData<ReviewCard[]>(REVIEW_KEY)![0];

  it("posts a step result and shows it at once", async () => {
    let resolve!: (v: unknown) => void;
    api.mockReturnValueOnce(new Promise((r) => (resolve = r)));
    const p = postStep("rv_alpha", 0, "works");
    expect(cached().steps[0].result).toBe("works");
    resolve({});
    await p;
    expect(api).toHaveBeenCalledWith("/api/todo/review/rv_alpha/step", { method: "POST", json: { index: 0, result: "works" } });
  });

  it("undoes the step when the server says no", async () => {
    api.mockRejectedValueOnce(new Error("nope"));
    await expect(postStep("rv_alpha", 0, "doesnt")).rejects.toThrow("nope");
    expect(cached().steps[0].result).toBeNull();
  });

  it("a verdict takes the card off the list and sends the note", async () => {
    api.mockResolvedValueOnce({ ok: true });
    const p = postVerdict("rv_alpha", "send_back", "fix the button");
    expect(isListed(cached())).toBe(false);
    await p;
    expect(api).toHaveBeenCalledWith("/api/todo/review/rv_alpha/verdict", {
      method: "POST",
      json: { verdict: "send_back", note: "fix the button" },
      keepalive: true,
    });
  });

  it("Undo (reopen) puts a card back on the list", async () => {
    api.mockResolvedValue({ ok: true });
    await postVerdict("rv_alpha", "looks_good");
    expect(isListed(cached())).toBe(false);
    const p = postVerdict("rv_alpha", "reopen");
    expect(isListed(cached())).toBe(true);
    await p;
    expect(api).toHaveBeenLastCalledWith("/api/todo/review/rv_alpha/verdict", {
      method: "POST",
      json: { verdict: "reopen" },
      keepalive: true,
    });
  });

  it("a Looks good that ships follows its outcome into the toast, after the hold", async () => {
    vi.useFakeTimers();
    const subs: Array<(env: unknown) => void> = [];
    const off = vi.fn();
    vi.stubGlobal("window", { mindflock: { events: { subscribe: (_n: string, cb: (env: unknown) => void) => (subs.push(cb), off) } } });
    try {
      vi.mocked(toast).mockClear();
      api.mockResolvedValueOnce({ shipping: "pr", detail: "Marked reviewed. Committing, pushing and opening a PR into main" });
      await postVerdict("rv_alpha", "looks_good");
      expect(subs).toHaveLength(1);
      const say = (outcome: string, final = false, id = "rv_alpha") => subs[0]({ data: { reason: "outcome", id, outcome, final } });
      // Inside the 4 s the answer's own toast stays; only the newest line waits.
      say("Pushed emandel2630/alpha to origin");
      say("Pushed emandel2630/alpha to origin");
      say("Other card", false, "rv_beta");
      expect(toast).not.toHaveBeenCalled();
      vi.advanceTimersByTime(OUTCOME_HOLD_MS);
      expect(vi.mocked(toast).mock.calls).toEqual([["Pushed emandel2630/alpha to origin"]]);
      say("PR #412 opened into main", true);
      expect(vi.mocked(toast).mock.calls.at(-1)).toEqual(["PR #412 opened into main"]);
      expect(off).toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it("a Looks good that ships nothing follows nothing", async () => {
    const subscribe = vi.fn(() => () => undefined);
    vi.stubGlobal("window", { mindflock: { events: { subscribe } } });
    try {
      api.mockResolvedValueOnce({ shipping: null, detail: NOTHING_SHIPS });
      await postVerdict("rv_alpha", "looks_good");
      expect(subscribe).not.toHaveBeenCalled();
      // And with no event stream there is nothing to follow.
      vi.unstubAllGlobals();
      expect(followOutcome("rv_alpha", () => undefined)).toBeTypeOf("function");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a failed verdict puts the card back", async () => {
    api.mockRejectedValueOnce(new Error("offline"));
    await expect(postVerdict("rv_alpha", "looks_good")).rejects.toThrow("offline");
    expect(isListed(cached())).toBe(true);
  });

  it("Have an agent check reads 'Agent checking…' at once", async () => {
    let resolve!: (v: unknown) => void;
    api.mockReturnValueOnce(new Promise((r) => (resolve = r)));
    const p = postCheck("rv_alpha");
    expect(cardStatus(cached()).kind).toBe("checking");
    resolve({});
    await p;
    expect(api).toHaveBeenCalledWith("/api/todo/review/rv_alpha/check", { method: "POST", json: {} });
  });
});

describe("the list group", () => {
  const html = (cards: ReviewCard[], selectedId: string | null = null) =>
    renderToStaticMarkup(createElement(ReadyToCheckList, { cards, selectedId, onSelect: () => {} }));

  it("draws nothing with no cards", () => {
    expect(html([])).toBe("");
  });

  it("draws one calm row per card: its title and session; the rest is on the card", () => {
    const out = html([card(), card({ id: "rv_beta", session: "beta", pr: { number: 12, url: "https://x/pr/12", state: "open" } })], "rv_beta");
    expect(out).toContain('aria-label="Ready to check"');
    expect(out.match(/class="rv-row( selected)?"/g)).toHaveLength(2);
    expect(out).toContain('class="rv-row selected"');
    expect(out).toContain('<span class="rv-dim rv-row-sess">beta</span>');
    // The group's heading is the dialog's; the proof status, diff and PR are
    // the card's (its tooltip names the status and the files).
    expect(out).not.toContain("rv-count");
    expect(out).not.toContain("PR #12");
    expect(out).not.toContain("+42");
    expect(out).toContain("3 files");
  });
});

describe("the card", () => {
  const html = (c: ReviewCard, extra: Record<string, unknown> = {}) =>
    renderToStaticMarkup(
      createElement(CheckCardView, { card: c, lane: "push", sessionLive: true, onOpenDiff: () => {}, onOpenSession: () => {}, ...extra })
    );

  it("draws the sections and the verdict bar", () => {
    const out = html(card());
    expect(out).toContain("What the agent says it did");
    expect(out).toContain("Checked");
    expect(out).toContain("1 of 2 claims have proof");
    expect(out).toContain("Check it yourself");
    expect(out).toContain("Expect: a CSV downloads");
    expect(out).toContain("Open diff");
    expect(out).toContain("Open session");
    expect(out).toContain("Have an agent check all");
    expect(out).toContain("Send back…");
    expect(out).toMatch(/data-icon="check"[^>]*>[\s\S]*?<\/svg> Looks good/);
    expect(out).toContain("Commits and pushes it to origin");
  });

  it("shows a command's how in mono, who checked, and a claim with no proof said plainly", () => {
    const out = html(card());
    expect(out).toContain('<code class="rv-how">npm test -- export</code>');
    expect(out).toContain('<span class="rv-who">agent</span>');
    expect(out).toContain("Not checked: only the agent says so");
    expect(out).not.toContain("claim only");
    expect(out).toContain(">Have an agent check<");
  });

  it("links a picture and the PR", () => {
    const c = card({
      pr: { number: 7, url: "https://github.com/o/r/pull/7", state: "open" },
      claims: [{ text: "Looks right", evidence: { result: "pass", by: "independent", link: "/api/hub/shot.png" } }],
    });
    const out = html(c);
    expect(out).toContain('href="https://github.com/o/r/pull/7"');
    expect(out).toContain(">picture</a>");
    expect(out).toContain("independent check");
  });

  it("turns the check buttons off while an agent is checking", () => {
    const out = html(card({ check: { session: "chk", state: "working" } }));
    expect(out).toMatch(/<button type="button" class="btn btn-secondary" disabled="">Agent checking…<\/button>/);
  });

  it("opens the Send back box with what failed as its hint", () => {
    const out = html(card({ steps: [{ text: "Click Export", expect: "", result: "doesnt" }] }), { initialSendBack: true });
    expect(out).toContain("<textarea");
    expect(out).toContain("Doesn&#x27;t work: Click Export");
    expect(out).not.toContain("✓ Looks good");
  });

  it("turns Open diff / Open session off for a closed session", () => {
    const out = html(card(), { sessionLive: false });
    expect(out.match(/disabled="" title="The session is closed"/g)).toHaveLength(2);
  });
});
