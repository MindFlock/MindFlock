/** The faults the round-8 timed walk found (docs/qa/1.0-round-8.md), held
 * by tests: each fails without its fix. */

import { describe, expect, it } from "vitest";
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
    const press = src.indexOf("const queue = keep ? [] : sameGroupQueue(cardsRef.current");
    expect(press).toBeGreaterThan(0);
    expect(press).toBeLessThan(src.indexOf("const { state } = send(card, op, text, revive, line, word);"));
    expect(src).toContain("nextAfterAnswer(queue, cardsRef.current");
  });
});
