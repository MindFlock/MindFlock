/** A question in steps answered from its card's block (owner's try of
 * update 2b, 3 of 3): step 1 went, and 0.1 s later another session's card
 * was on top. The block wrote each step down with logAnswer, which took the
 * session off the numbers (noteAnswered) as if the question were over: its
 * card left the deck and the hold had nothing to follow. A step with
 * another after it is written down and leaves the session listed; the last
 * step (Submit) takes it off. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({ ok: true })), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));

const { queryClient } = await import("../state/queries");
const { ONE_LIST_KEY, answeredCardsNow, noteSessionAnswered, noteStepGoesOn, STEP_GOES_ON_MS } = await import("../lib/oneList");
const { logAnswer, answerLog } = await import("../lib/answerLog");

describe("a step of a question that goes on", () => {
  it("is written down, and its session's card stays on the numbers", () => {
    queryClient.setQueryData(ONE_LIST_KEY, { cards: [{ id: "choice-1", ref: "session:worker-schema", band: "blocked" }] });
    logAnswer({ title: "worker-schema", want: "Which colour?", answer: "Blue", key: "ask:worker-schema:d1:0", from: "deck", goesOn: true });
    expect(answerLog().some((a) => a.key === "ask:worker-schema:d1:0")).toBe(true);
    expect(answeredCardsNow().has("choice-1")).toBe(false);
    // The last step: off the numbers.
    logAnswer({ title: "worker-schema", want: "Which colour?", answer: "Submit answers", key: "ask:worker-schema:d1:2", from: "deck" });
    expect(answeredCardsNow().has("choice-1")).toBe(true);
  });
  it("the card's block says which steps go on", () => {
    const src = code("components/decisions/QuestionBlock.tsx");
    expect(src).toMatch(/goesOn:\s*!\(after\?\.sent \|\| after\?\.ended\)/);
  });
});

describe("the server's word that a step was answered (session.answered)", () => {
  it("leaves the session listed while its question goes on here, and not after", () => {
    queryClient.setQueryData(ONE_LIST_KEY, { cards: [{ id: "choice-2", ref: "session:api-docs", band: "blocked" }] });
    const t = 1_000_000;
    // Marked at the press, before the answer goes: the event can come first.
    noteStepGoesOn("api-docs", t);
    noteSessionAnswered("api-docs", t + 100);
    expect(answeredCardsNow().has("choice-2")).toBe(false);
    noteSessionAnswered("api-docs", t + STEP_GOES_ON_MS + 1);
    expect(answeredCardsNow().has("choice-2")).toBe(true);
  });
  it("is marked at the press, before the answer goes, on the card, its block and a tile", () => {
    const deck = code("components/decisions/DecisionsView.tsx");
    expect(deck).toMatch(/if \(stepGoesOn\(dialogsRef\.current\[card\.title\]\?\.d, op\)\) \{\s*noteStepGoesOn\(card\.title\);\s*hold\(card\);/);
    const block = code("components/decisions/QuestionBlock.tsx");
    expect(block.indexOf("noteStepGoesOn(title)")).toBeGreaterThan(-1);
    expect(block.indexOf("noteStepGoesOn(title)")).toBeLessThan(block.indexOf("await selectFlows.act("));
    // The card's answer block (QuestionAnswers): a click and a number key.
    const answers = code("components/decisions/AnswerBlock.tsx");
    const at = answers.indexOf("const act = useCallback(");
    expect(answers.indexOf("noteStepGoesOn(title)", at)).toBeGreaterThan(at);
    expect(answers.indexOf("noteStepGoesOn(title)", at)).toBeLessThan(answers.indexOf("await selectFlows.act(", at));
    const strip = code("components/AnswerStrip.tsx");
    expect(strip.indexOf("noteStepGoesOn(title)")).toBeGreaterThan(-1);
    expect(strip.indexOf("noteStepGoesOn(title)")).toBeLessThan(strip.indexOf("answerFresh(title, key, d, s.loadedAt)"));
  });
});
