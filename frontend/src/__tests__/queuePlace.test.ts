/** Needs you keeps its place (judge 10 daily, finding 10): "Next:" names the
 * card that comes next, and the Needs you tab comes back to the card you
 * were on. Fed the order the server sent in the scratch app (v1-fleet: four
 * cards waiting on you, then the stopped ones, then the ones to check). */

import { describe, expect, it, vi } from "vitest";

vi.mock("../api/client", async (orig) => ({ ...((await orig()) as object), api: vi.fn(async () => ({})) }));

import { deckOrder } from "../lib/decisions";
import { doorStart } from "../lib/decisionsPick";
import { groupNext, nextAfterAnswer, sameGroupQueue } from "../lib/oneList";
import { code } from "./sourceText";
import type { DecisionCard } from "../lib/decisions";

const { useUi } = await import("../state/store");

// GET /api/decisions in the scratch app: band per card, in its order.
const SERVER = [
  ["billing-export", "blocked", "permission"],
  ["worker-schema", "blocked", "choice"],
  ["docs-refresh", "blocked", "stop"],
  ["search-index", "blocked", "paused"],
  ["db-migration", "trouble", "agent_closed"],
  ["flaky-ci", "trouble", "failed_stop"],
  ["release-notes", "to_check", "review"],
  ["api-docs", "to_check", "review"],
] as const;
const cards = SERVER.map(([title, band, kind]) => ({ key: "card:" + title, title, kind, band, want: "" }) as unknown as DecisionCard & { band: string });
const band = new Map(cards.map((c) => [c.key, (c as unknown as { band: string }).band]));
const groupOf = (k: string) => band.get(k) || "";
const keys = (l: readonly { key: string }[]) => l.map((c) => c.key.slice(5));

describe('"Next:" names the card that comes next', () => {
  it("a door's card mid-group: the deck goes on in its group, where an answer goes", () => {
    // Opened on docs-refresh (#needs-you/<its id>): the deck put it first,
    // then the list from its top, so "Next:" said billing-export while Y
    // went to search-index (the next of its group, SPEC §6.3).
    const before = deckOrder(cards, [], new Set(), "card:docs-refresh");
    expect(keys(before).slice(0, 2)).toEqual(["docs-refresh", "billing-export"]);
    const yesGoes = sameGroupQueue(cards, "card:docs-refresh", (c) => groupOf(c.key))[0];
    expect(yesGoes.title).toBe("search-index");

    const deck = groupNext(before, cards, groupOf);
    expect(keys(deck)).toEqual(["docs-refresh", "search-index", "billing-export", "worker-schema", "db-migration", "flaky-ci", "release-notes", "api-docs"]);
    expect(deck[1].key).toBe(yesGoes.key);
  });

  it("a card put off with Not now is not next, for the line or for an answer", () => {
    const later = ["card:search-index"];
    const deck = groupNext(deckOrder(cards, later, new Set(), "card:docs-refresh"), cards, groupOf, new Set(later));
    expect(keys(deck).slice(0, 2)).toEqual(["docs-refresh", "billing-export"]);
    expect(keys(deck).at(-1)).toBe("search-index");
  });

  it("the last of its group: the answer goes to the card the line named", () => {
    // db-migration answered, flaky-ci is the last stopped card: the line
    // names billing-export, and the answer's queue ends with it.
    const done = new Set(["card:db-migration"]);
    const deck = groupNext(deckOrder(cards, [], done, "card:flaky-ci"), cards, groupOf);
    expect(keys(deck).slice(0, 2)).toEqual(["flaky-ci", "billing-export"]);
    const queue = [...sameGroupQueue(cards, "card:flaky-ci", (c) => groupOf(c.key), (k) => done.has(k)), deck[1]];
    expect(nextAfterAnswer(queue, cards.filter((c) => !done.has(c.key) && c.key !== "card:flaky-ci"))?.key).toBe("card:billing-export");
  });

  it("the view draws the line from that deck, and an answer follows it", () => {
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("return groupNext(d, cards, g, new Set(later));");
    expect(view).toContain("doneSetRef.current.has(k) || laterRef.current.includes(k)");
    expect(view).toContain("...(deckRef.current[0]?.key === card.key && deckRef.current[1] ? [deckRef.current[1]] : []),");
  });
});

describe("the Needs you tab comes back to the card you were on", () => {
  it("doorStart: the tab's door goes back to the card left on top", () => {
    const back = { tab: "waiting" as const, target: "", card: "card:release-notes" };
    expect(doorStart({ target: "", back, resume: true }, () => false)).toEqual({ tab: "waiting", target: "card:release-notes" });
    // A door that names something still wins; without a card, as before.
    expect(doorStart({ target: "api-docs", back, resume: true, tab: "history" }, () => true)).toEqual({ tab: "history", target: "" });
    expect(doorStart({ target: "", back: { tab: "waiting", target: "" }, resume: true }, () => false)).toEqual({ tab: "waiting", target: "" });
  });

  it("the store hands the tab its way back, from another view only", () => {
    useUi.setState({ view: "routes", deckReturn: { tab: "waiting", target: "", card: "card:release-notes" }, deckStart: null });
    useUi.getState().openDecisions({ target: "", resume: true });
    expect(useUi.getState().deckStart).toMatchObject({ target: "", resume: true, back: { card: "card:release-notes" } });
    // On Needs you already, the tab is a door to the deck's first card.
    useUi.setState({ view: "decisions", deckStart: null });
    useUi.getState().openDecisions({ target: "", resume: true });
    expect(useUi.getState().deckStart?.resume).toBeUndefined();
  });

  it("the tab and Alt+J ask for it, and leaving writes the card down", () => {
    expect(code("lib/todoHub.ts")).toContain('openDecisions(target ? { target } : { target: "", resume: true });');
    expect(code("lib/viewMode.ts")).toContain('openDecisions({ target: "", resume: true })');
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("card: topCard.current || undefined");
    expect(view).toContain('top?.title || "", top?.key || ""');
  });
});
