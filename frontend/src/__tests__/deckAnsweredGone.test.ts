// An answered prompt does not come back in the deck as its server card for
// half a second (use-it, measured with a real claude: the deck's own card
// flew off at 49 ms, `card:<id>` for the same prompt showed at 201 ms and
// went at 741 ms when /api/decisions dropped it).
import { describe, expect, it } from "vitest";
import { deckOrder, offDeck, type DecisionCard } from "../lib/decisions";
import VIEW from "../components/decisions/DecisionsView.tsx?raw";

const card = (key: string, title: string) => ({ key, title, kind: "permission", band: "blocked" }) as unknown as DecisionCard;

describe("an answered prompt stays off the deck", () => {
  const own = card("ask:s#1", "s");
  const server = card("card:p1", "s");
  const newer = card("card:p2", "s");

  it("its server card does not come up behind the own card", () => {
    const off = offDeck(new Set([own.key]), new Set(["p1"]));
    expect(deckOrder([own, server], [], off).map((c) => c.key)).toEqual([]);
  });

  it("a newer server card for the same session still shows", () => {
    const off = offDeck(new Set([own.key]), new Set(["p1"]));
    expect(deckOrder([own, server, newer], [], off)[0]?.key).toBe("card:p2");
  });

  it("nothing answered elsewhere: the deck's own done set, unchanged", () => {
    const done = new Set([own.key]);
    expect(offDeck(done, new Set())).toBe(done);
  });

  it("the deck orders and follows with it", () => {
    expect(VIEW).toMatch(/const answeredHere = useAnsweredCards\(\);\s*const offDeckSet = useMemo\(\(\) => offDeck\(doneSet, answeredHere\)/);
    expect(VIEW).toMatch(/deckOrder\(cards, later, offDeckSet, at\)/);
  });
});
