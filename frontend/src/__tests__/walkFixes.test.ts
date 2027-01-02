/** The faults the round-8 timed walk found (docs/qa/1.0-round-8.md), held
 * by tests: each fails without its fix. */

import { describe, expect, it, vi } from "vitest";

const api = vi.fn();
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => api(...a),
}));

import { nextAfterAnswer, nextInGroup, sameGroupQueue } from "../lib/oneList";
import { code } from "./sourceText";

type C = { key: string; title: string; kind: string; g: string };
const card = (key: string, g: string, kind = g === "check" ? "review" : "permission"): C => ({ key, title: key, kind, g });
const g = (c: C) => c.g;

describe("after Yes, the next card is the next of the same group (SPEC §6.3, walk item 1)", () => {
  // Three finished sessions to check and a worker that waits on you: the
  // deck as the person sees it when they press Yes on csv-polish.
  const atPress = [card("pdf-receipts", "waiting"), card("csv-polish", "check"), card("release-notes", "check"), card("docs-refresh", "check")];
  // By the end of the card's flight its session's list has dropped it.
  const afterFlight = atPress.filter((c) => c.key !== "csv-polish");

  it("is found from the deck at the press, so a card that left during its flight still has a next", () => {
    // Read from the deck after the flight (what the view did), the answered
    // card is not there and nothing says where it was: the deck's first
    // card, pdf-receipts, came up — another group.
    expect(nextInGroup(afterFlight, "csv-polish", g)).toBe("");
    const queue = sameGroupQueue(atPress, "csv-polish", g);
    expect(nextAfterAnswer(queue, afterFlight)).toEqual({ key: "release-notes", title: "release-notes" });
  });

  it("Yes, Yes, Yes: each next is to check until the group is done, then the next group", () => {
    let deck = atPress.slice();
    const seen: string[] = [];
    let answered = "csv-polish";
    for (let i = 0; i < 3; i++) {
      const queue = sameGroupQueue(deck, answered, g);
      deck = deck.filter((c) => c.key !== answered);
      const nxt = nextAfterAnswer(queue, deck);
      seen.push(nxt ? nxt.key : "(the deck's first: " + deck[0]?.key + ")");
      if (nxt) answered = nxt.key;
    }
    expect(seen).toEqual(["release-notes", "docs-refresh", "(the deck's first: pdf-receipts)"]);
  });

  it("follows a card whose key changed by its session and kind, never another kind", () => {
    const queue = sameGroupQueue(atPress, "csv-polish", g);
    const now = [card("pdf-receipts", "waiting"), { ...card("release-notes", "check"), key: "release-notes@2" }];
    expect(nextAfterAnswer(queue, now)?.key).toBe("release-notes@2");
    const other = [card("pdf-receipts", "waiting"), { ...card("release-notes", "check", "ready_for_pr"), key: "pr:release-notes" }];
    expect(nextAfterAnswer(queue, other)).toBeNull();
  });

  it("the deck takes the queue at the press, before the answer goes out", () => {
    const src = code("components/decisions/DecisionsView.tsx");
    const press = src.indexOf("...sameGroupQueue(cardsRef.current, card.key, groupForRef.current");
    expect(press).toBeGreaterThan(0);
    expect(press).toBeLessThan(src.indexOf("const { state } = send(card, op, text, revive, line, word);"));
    expect(src).toContain("nextAfterAnswer(queue, cardsRef.current");
  });

  it("the next card is chosen at the press, and the card in flight stays on top until it has gone (u10)", () => {
    // The flash: the answered card's session dropped it mid-flight and the
    // deck's own first card, another group's, showed for a moment.
    const src = code("components/decisions/DecisionsView.tsx");
    const chosen = src.indexOf("const atPress = keep ? null : nextAfterAnswer(queue, cardsRef.current");
    expect(chosen).toBeGreaterThan(0);
    expect(chosen).toBeLessThan(src.indexOf('flyOff(card, dir || (cmd === "approve"'));
    expect(src).toContain("startCard.current = atPress;\n        setStartKey(atPress.key);");
    expect(src).toContain("flying ? [flying, ...natural.filter((c) => c.key !== flying.key)]");
    const fly = src.slice(src.indexOf("const flyOff = "), src.indexOf("const decide = useCallback("));
    expect(fly).toContain("setFlying(card);");
    expect(fly).toContain("setFlying(null);");
  });
});

describe("one toast per answer, updated to the real outcome (SPEC §6.3, walk item 5)", () => {
  it("the press, the reply, each step and the PR are one toast for the session", async () => {
    const { createToastStore } = await import("../components/ui/Toast");
    const { installToastLook } = await import("../lib/toastLook");
    const { toast } = await import("../lib/toast");
    const { answerToastId } = await import("../lib/answerToast");
    const { postVerdict } = await import("../components/todo/review/data");
    const { OUTCOME_HOLD_MS } = await import("../components/todo/review/model");
    const { offerUrl } = await import("../lib/sessionActions");
    const store = createToastStore();
    const undo = installToastLook(store);
    const subs: Array<(env: unknown) => void> = [];
    vi.useFakeTimers();
    vi.stubGlobal("window", { open: () => ({}), mindflock: { events: { subscribe: (_n: string, cb: (env: unknown) => void) => (subs.push(cb), () => undefined) } } });
    try {
      const id = answerToastId("csv-polish");
      // The deck's press, then the server's reply (DecisionsView).
      toast("Looks great: commit, push, open PR — csv-polish", { id });
      api.mockResolvedValueOnce({ shipping: "pr", detail: "Marked reviewed. Committing, pushing and opening a PR into main" });
      await postVerdict("rv1", "looks_good", undefined, undefined, id);
      toast("Marked reviewed. Committing, pushing and opening a PR into main", { id });
      expect(store.shown()).toHaveLength(1);
      // The steps as they land, and the stage's own "PR opened".
      vi.advanceTimersByTime(OUTCOME_HOLD_MS);
      subs[0]({ data: { reason: "outcome", id: "rv1", outcome: "Pushed crustacean/csv-polish to origin" } });
      subs[0]({ data: { reason: "outcome", id: "rv1", outcome: "PR #401 opened into main", final: true } });
      offerUrl("https://example.test/pr/401", "PR opened for csv-polish", id);
      expect(store.shown().map((t) => t.title)).toEqual(["PR opened for csv-polish"]);
    } finally {
      undo();
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it("each place that speaks for the answer uses its one id", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("toast(line, { id: answerToastId(card.title || card.key), press: true, ...tellItOpts(card, op, text) });");
    expect(view).toContain("toast(o.line || line, { id: tid, duration: UNDO_MS,");
    expect(view).toContain("toast(o.line, { id: tid, ...tellItOpts(card, op, text), ...named(card.title) });");
    expect(view).toContain("{ id: tid, error: true }");
    expect(code("lib/decisionsRun.ts")).toContain("seen, answerToastId(title || card.key))");
    expect(code("lib/stage.ts")).toContain('offerUrl(url, "PR opened for " + title, answerToastId(title));');
  });
});

describe("a key in a card's first half second is not taken, and the card shows it (walk item 6)", () => {
  it("the sign lasts the rest of the guard, and long enough to be seen", async () => {
    const { ANSWER_GUARD_MS, NOT_YET_MIN_MS, notYetFor } = await import("../lib/askGuard");
    expect(notYetFor(1_000, 1_100)).toBe(ANSWER_GUARD_MS - 100);
    expect(notYetFor(1_000, 1_450)).toBe(NOT_YET_MIN_MS);
    expect(notYetFor(0, 5)).toBe(ANSWER_GUARD_MS);
  });

  it("dims the card's buttons, and takes the mark off when the card takes answers", async () => {
    vi.useFakeTimers();
    try {
      const { notYet } = await import("../lib/askGuard");
      const attrs = new Set<string>();
      const el = { setAttribute: (k: string) => attrs.add(k), removeAttribute: (k: string) => attrs.delete(k) } as unknown as Element;
      notYet(el, 1_000, 1_100);
      expect(attrs.has("data-not-yet")).toBe(true);
      vi.advanceTimersByTime(399);
      expect(attrs.has("data-not-yet")).toBe(true);
      vi.advanceTimersByTime(1);
      expect(attrs.has("data-not-yet")).toBe(false);
      notYet(null, 1_000);
    } finally {
      vi.useRealTimers();
    }
    expect(code("styles/system.css")).toMatch(/\[data-not-yet\] button \{\s*opacity: 0\.45;/);
  });

  it("every place a key can answer shows it, and none holds the key for later", () => {
    // One sign for all of them (lib/deckHold `signChange`, which dims through
    // lib/askGuard `notYet`).
    expect(code("components/decisions/DecisionsView.tsx")).toContain('if (decides(c.cmd) && pressVerdict(topChange.current) !== "take") return void signChange(topCardEl(), topChange.current);');
    expect(code("components/decisions/CornerCard.tsx")).toContain('if (pressVerdict(shown.current) !== "take") return void signChange(root.current, shown.current);');
    expect(code("components/AnswerStrip.tsx")).toMatch(/if \(pressVerdict\(showing\.current\) !== "take"\) \{\s*signChange\(root\.current, showing\.current\);\s*return false;/);
    // The answer block, the stack's and the corner's: the same guard.
    expect(code("components/decisions/AnswerBlock.tsx")).toContain("if (guarded(shownAt.current)) return notYet(root.current, shownAt.current);");
    expect(code("lib/deckHold.ts")).toContain("notYet(el, s.at, now);");
    expect(code("lib/askGuard.ts")).not.toMatch(/setTimeout\([^)]*pick/);
  });
});
