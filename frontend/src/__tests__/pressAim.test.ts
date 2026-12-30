// A key answers only the card that was on the screen when it went down (the
// owner's live run: a "1" pressed for one session's question answered
// another session's permission, after the page swapped cards). The press
// carries the card painted at that moment and is refused, never redirected,
// when that card is no longer the one shown.
import { describe, expect, it, vi } from "vitest";
import { ANSWER_GUARD_MS, notYet } from "../lib/askGuard";
import { aimedAt, changedUnder, heldKey, nextShowing, NOTHING_SHOWN } from "../lib/deckHold";
import { SELECT_GRACE_MS } from "../lib/askSelect";
import VIEW from "../components/decisions/DecisionsView.tsx?raw";
import CORNER from "../components/decisions/CornerCard.tsx?raw";
import PAINT from "../lib/fromPaint.ts?raw";

describe("a press is aimed at the card painted when the key went down", () => {
  const b = { key: "card:ask-b", at: 1_000 };
  it("the card painted before the press, still shown: taken", () => {
    expect(aimedAt(b, "card:ask-b", 1_600)).toBe(true);
  });
  it("another card is shown now than the one painted: refused, not sent to it", () => {
    expect(aimedAt(b, "card:perm-a", 1_600)).toBe(false);
  });
  it("the shown card was painted after the key went down: refused", () => {
    expect(aimedAt({ key: "card:perm-a", at: 2_000 }, "card:perm-a", 1_990)).toBe(false);
  });
  it("nothing painted yet: refused", () => {
    expect(aimedAt({ key: "", at: 0 }, "card:ask-b", 5_000)).toBe(false);
  });
});

describe("the deck and the corner check the aim before any answer key", () => {
  it("the deck records the card it painted and refuses a key aimed elsewhere", () => {
    expect(VIEW).toMatch(/const paintedTop = usePaintedKey\(top\?\.key \|\| ""\)/);
    const at = VIEW.indexOf("onKeyNow.current = (e: KeyboardEvent) => {");
    const body = VIEW.slice(at, at + 4000);
    expect(body).toMatch(/!aimedAt\(paintedTop\.current, top\.key, pressedAt\(e\)\)/);
    // before the question's own keys and before Y / N / Enter
    expect(body.indexOf("aimedAt(")).toBeLessThan(body.indexOf("inlineQuestionKey("));
    expect(body.indexOf("aimedAt(")).toBeLessThan(body.indexOf("stackKey(e, document.activeElement);"));
  });
  it("the corner disarms when its card becomes another one, and checks the aim too", () => {
    expect(CORNER).toMatch(/useEffect\(\(\) => \{\s*setLine\(""\);\s*setArmed\(false\);\s*\}, \[id\]\);/);
    expect(CORNER).toMatch(/const painted = usePaintedKey\(id\)/);
    const at = CORNER.indexOf("const onKeyDown = ");
    const body = CORNER.slice(at, at + 900);
    expect(body).toMatch(/!aimedAt\(painted\.current, id, pressedAt\(e\.nativeEvent\)\)/);
    expect(body.indexOf("aimedAt(")).toBeLessThan(body.indexOf("inlineQuestionKey("));
  });
  it("the painted key is set only after the card is on the screen", () => {
    expect(PAINT).toMatch(/export function usePaintedKey\(key: string\)/);
    expect(PAINT).toMatch(/requestAnimationFrame\(\(\) => \{\s*b = requestAnimationFrame/);
  });
});

describe("a question in steps stays the card on the page, with two cards behind it", () => {
  // The server keeps one id for step 1, step 2 and the review
  // (core.decisions `_stepped_key`), and step 1's place in the list.
  const q = (want: string) => ({ key: "card:ask-b~steps", title: "ask-b", kind: "choice", want });
  const c = { key: "card:perm-c", title: "perm-c", kind: "permission", want: "Wants to run a command" };
  const a = { key: "card:perm-a", title: "perm-a", kind: "permission", want: "Wants to run a command" };
  const notStepping = () => false; // read longer than SELECT_GRACE_MS: no flow to lean on
  it("held through step 2 and the review, past the grace", () => {
    expect(SELECT_GRACE_MS).toBeGreaterThan(0);
    const held = { ...q("Which language?") };
    for (const step of [q("Which test runner?"), q("Ready to submit your answers?")]) {
      expect(heldKey([step, c, a], held, notStepping)).toBe(step.key);
      expect(changedUnder(q("Which language?"), [step, c, a], () => false, () => "", "", notStepping)).toBeNull();
    }
  });
  it("its guard clock is not restarted by the deck at each step (the block's own clock is, per step)", () => {
    const one = nextShowing(NOTHING_SHOWN, q("Which language?"), { now: 1_000 });
    const two = nextShowing(one, q("Which test runner?"), { now: 9_000 });
    expect(two.at).toBe(1_000);
    expect(two.changed).toBe(false);
  });
});

import { stepGoesOn } from "../lib/deckHold";

describe("live run 3: a step's answer on the page does not end the card", () => {
  // The two-step question as claude draws it: step 1 of Language, Test
  // runner, Submit.
  const steps = [{ label: "Language" }, { label: "Test runner" }, { label: "Submit", submit: true }];
  const opts = [
    { key: "1", label: "Python", kind: "pick" },
    { key: "2", label: "Go", kind: "pick" },
  ];
  const at = (step: number) => ({ kind: "select", parsed: true, id: "q" + step, question: "Q" + step, step, steps, options: opts }) as never;
  const review = { kind: "select", parsed: true, id: "qr", question: "Ready to submit your answers?", step: 2, steps, options: [
    { key: "1", label: "Submit answers", kind: "yes" },
    { key: "2", label: "Cancel", kind: "no" },
  ] } as never;
  it("a pick with another step after it goes on; the review's Submit or Cancel ends it", () => {
    expect(stepGoesOn(at(0), { op: "answer", key: "1" })).toBe(true);
    expect(stepGoesOn(at(1), { op: "answer", key: "2" })).toBe(true);
    expect(stepGoesOn(review, { op: "answer", key: "1" })).toBe(false);
    expect(stepGoesOn(review, { op: "answer", key: "2" })).toBe(false);
    // A one-question prompt and a permission end at once, as before.
    expect(stepGoesOn({ kind: "select", parsed: true, id: "x", question: "Q", options: opts } as never, { op: "answer", key: "1" })).toBe(false);
    expect(stepGoesOn(null, { op: "answer", key: "1" })).toBe(false);
    expect(stepGoesOn(at(0), { op: "select", act: "cancel" } as never)).toBe(false);
  });

  it("the deck sends a step's answer and keeps the card: no done, no next card, nothing struck", () => {
    const at0 = VIEW.indexOf("const decide = useCallback(");
    const body = VIEW.slice(at0, VIEW.indexOf("const putLater", at0));
    const goesOn = body.indexOf("if (stepGoesOn(dialogsRef.current[card.title]?.d, op))");
    expect(goesOn).toBeGreaterThan(0);
    const branch = body.slice(goesOn, body.indexOf("}", body.indexOf("return;", goesOn)) + 1);
    expect(branch).toMatch(/send\(card, op, text, revive, line, word\)/);
    expect(branch).not.toMatch(/setDone|noteAnswered|setStartKey|flyOff|setHeld\(null\)/);
    expect(goesOn).toBeLessThan(body.indexOf("noteAnswered(refsOf(card), card.key)"));
  });

  it("the hold follows the held card's server card through a step, with two cards behind", () => {
    const held = { key: "ask:ask-b#11", title: "ask-b", kind: "choice", want: "Asks you to choose: Which language?" };
    const step2 = { key: "ask:ask-b#12", title: "ask-b", kind: "choice", want: "Asks you to choose: Which test runner?" };
    const c = { key: "ask:perm-c#3", title: "perm-c", kind: "permission", want: "Wants to run a command" };
    const a = { key: "ask:perm-a#4", title: "perm-a", kind: "permission", want: "Wants to run a command" };
    const sid: Record<string, string> = { [held.key]: "choice-1", [step2.key]: "choice-1", [c.key]: "permission-3", [a.key]: "permission-4" };
    // Not stepping in the block (its flow is gone or never began): before,
    // the hold let go and the person's card went behind the others.
    expect(heldKey([c, a, step2], held)).toBe("");
    expect(heldKey([c, a, step2], held, () => false, (x) => sid[x.key] === "choice-1")).toBe(step2.key);
    // Live run 3: between steps the next one is first drawn while its
    // prompt is read ("Reading the prompt…", kind permission, loading).
    const reading = { key: "ask:ask-b#13", title: "ask-b", kind: "permission", want: "Wants your permission", loading: true };
    sid[reading.key] = "choice-1";
    expect(heldKey([c, a, reading], held, () => false, (x) => sid[x.key] === "choice-1")).toBe(reading.key);
    // A permission of its own that is read already, with another id, is not.
    const own = { key: "ask:ask-b#14", title: "ask-b", kind: "permission", want: "Wants to run a command" };
    expect(heldKey([c, a, own], held, () => false, (x) => sid[x.key] === "choice-1" && x.key !== own.key)).toBe("");
    // Another session's card with another id is never followed.
    expect(heldKey([c, a], held, () => false, (x) => sid[x.key] === "choice-1")).toBe("");
  });

  it("the deck gives the hold the held card's server id", () => {
    expect(VIEW).toMatch(/heldKey\(natural, held, stepping, \(c\) => !!heldSid\.current && sidOf\(c as DecisionCard\) === heldSid\.current\)/);
  });
});

import ANSWER_BLOCK from "../components/decisions/AnswerBlock.tsx?raw";
import QUESTION_BLOCK from "../components/decisions/QuestionBlock.tsx?raw";

describe("live run 3: a session's next question is not taken as answered", () => {
  // The flows are kept per session for the page's life: the question before
  // was sent, and the next question's card read that flow on its first
  // render and told the deck it was answered — the new card was hidden.
  for (const [name, src] of [["AnswerBlock", ANSWER_BLOCK], ["QuestionBlock", QUESTION_BLOCK]] as const) {
    it(name + " ignores a flow that was over before its card came", () => {
      expect(src).toMatch(/const over = useRef\(flow && \(flow\.sent \|\| flow\.ended\) \? flow : null\);/);
      expect(src).toMatch(/if \(told\.current \|\| !flow \|\| flow === over\.current \|\| !\(flow\.sent \|\| flow\.ended === "done"\)\) return;/);
    });
  }
});

describe("the dimming after a refused key lasts as long as the card refuses", () => {
  it("reads the card's clock again at the end: painted later than the press, it starts its half second later", () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(10_000);
      const at = new Set<string>();
      const el = { setAttribute: (k: string) => void at.add(k), removeAttribute: (k: string) => void at.delete(k) } as unknown as Element;
      let clock = 9_900; // drawn 100 ms before the press…
      notYet(el, () => clock);
      vi.advanceTimersByTime(100);
      clock = 10_100; // …and on the screen 100 ms after it
      vi.advanceTimersByTime(ANSWER_GUARD_MS - 10);
      expect(at.has("data-not-yet")).toBe(true);
      vi.advanceTimersByTime(20);
      expect(at.has("data-not-yet")).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });

  it("the deck and the corner hand it this card's clock, not that of the card painted before", () => {
    expect(VIEW).toContain("notYet(topCardEl(), () => topChange.current.at)");
    expect(CORNER).toContain("notYet(root.current, () => shown.current.at)");
  });
});
