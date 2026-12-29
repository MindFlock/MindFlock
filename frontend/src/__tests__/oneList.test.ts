/** Needs you is one list (T-173): the server's count, its four groups, the
 * list column drawn from the server's cards, the next card in the same
 * group, and Your answers from the server. */

import { describe, expect, it, vi } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), apiText: vi.fn(), instApi: vi.fn() }));

import {
  answeredCards,
  answeredCardsNow,
  countOf,
  groupOfBand,
  groupsOf,
  headOf,
  nextInGroup,
  noteAnswered,
  noteSessionAnswered,
  ONE_LIST_KEY,
  ownCardFor,
  parseList,
  partsOf,
  refsOf,
  serverCardFor,
  serverOrder,
  unnoteAnswered,
  withEventCounts,
  type OneList,
  type ServerCard,
} from "../lib/oneList";
import { queryClient } from "../state/queries";
import { GroupedList, listGroups, rowGlyph, rowName, rowTone } from "../components/decisions/GroupedList";
import { cameOf, fromWords, parseAnswers } from "../components/decisions/History";

const NOW = 1_000_000;

function sc(i: number, band: ServerCard["band"], kind = "question", title: string | null = "s" + i, extra: Partial<ServerCard> = {}): ServerCard {
  return {
    id: "c" + i,
    kind,
    glyph: kind === "agent_closed" ? "st-offline" : "k-question",
    band,
    session: title === null ? null : { title },
    subject: title || "Your list",
    since: NOW - 1000 + i,
    headline: "Card " + i + " waits on you",
    short: "Card " + i,
    ref: title === null ? "todo:t" + i : "session:" + title,
    ...extra,
  };
}

/** The acceptance's fixture mix: 5 waiting, 3 stopped, 3 to check, 1 from
 * your list. */
function twelve(): OneList {
  const cards = [
    ...[0, 1, 2, 3, 4].map((i) => sc(i, "blocked")),
    ...[5, 6, 7].map((i) => sc(i, "trouble", "agent_closed")),
    ...[8, 9, 10].map((i) => sc(i, "to_check", "review")),
    sc(11, "yours", "approval", null),
  ];
  const list = parseList({
    count: 12,
    counts: { blocked: 5, trouble: 3, to_check: 3, yours: 1 },
    groups: [],
    head: "Needs you 12 · 5 waiting · 3 stopped · 3 to check · 1 from your list",
    parts: "5 waiting · 3 stopped · 3 to check · 1 from your list",
    cards,
  });
  if (!list) throw new Error("not a list");
  return list;
}

describe("the one count and its four groups", () => {
  it("twelve cards: one count, four groups that add up, the head's words", () => {
    const l = twelve();
    expect(l.count).toBe(12);
    expect(l.groups.map((g) => [g.heading, g.count])).toEqual([
      ["Waiting on you", 5],
      ["Stopped or failing", 3],
      ["To check", 3],
      ["From your list", 1],
    ]);
    expect(l.groups.reduce((a, g) => a + g.count, 0)).toBe(l.count);
    expect(headOf(l.counts)).toBe(l.head);
    expect(partsOf(l.counts)).toBe(l.parts);
  });

  it("the stopped or failing cards are counted (the pill said 3 while 5 waited)", () => {
    const c = countOf(parseList({ count: 5, counts: { blocked: 3, trouble: 2 }, groups: [], cards: [] })!, new Set());
    expect(c.count).toBe(5);
    expect(c.head).toBe("Needs you 5 · 3 waiting · 2 stopped");
  });

  it("an older server (no groups) is not read as a list", () => {
    expect(parseList({ count: 3, counts: {}, cards: [] })).toBeNull();
    expect(parseList(null)).toBeNull();
  });

  it("an answer given here drops the count, its group and the words by one", () => {
    const l = twelve();
    const c = countOf(l, new Set(["session:s0"]));
    expect(c.count).toBe(11);
    expect(c.groups[0].count).toBe(4);
    expect(c.head).toBe("Needs you 11 · 4 waiting · 3 stopped · 3 to check · 1 from your list");
    expect(countOf(l, new Set()).count).toBe(12);
  });

  it("an answer takes off its card, not the session's next one", () => {
    const card = (id: string) => ({ id, kind: "you", glyph: "", band: "blocked", session: { title: "a" }, subject: "a", since: 1, headline: "", short: "", ref: "session:a" });
    const list = (id: string) => parseList({ count: 1, counts: { blocked: 1 }, groups: [], cards: [card(id)] })!;
    queryClient.setQueryData(ONE_LIST_KEY, list("you-1"));
    const ids = answeredCards(["session:a"], list("you-1"));
    expect(ids).toEqual(["you-1"]);
    expect(countOf(list("you-1"), new Set(ids)).count).toBe(0);
    // The route's next stop: the same session, a card of its own.
    expect(countOf(list("you-2"), new Set(ids)).count).toBe(1);
    // Noted at the press and again as it is written down: the second one,
    // with the next card already listed, takes nothing off.
    noteAnswered(["session:a"], "flight:1");
    queryClient.setQueryData(ONE_LIST_KEY, list("you-2"));
    noteAnswered(["session:a"], "flight:1");
    expect([...answeredCardsNow()]).toEqual(["you-1"]);
    unnoteAnswered(["session:a"], "flight:1");
    expect(answeredCardsNow().size).toBe(0);
    queryClient.removeQueries({ queryKey: ONE_LIST_KEY });
  });

  it("an answer given anywhere takes the session's waiting card off at once, never a newer one", () => {
    // Measured with a real agent: a permission answered in the terminal, in
    // another browser or on the phone left Needs you at 1 for ~0.6 s in every
    // window (the refetch after decisions.changed). session.answered reaches
    // them all first.
    const card = (id: string, band = "blocked", title = "a") => ({ id, kind: "permission", glyph: "", band, session: { title }, subject: title, since: 1, headline: "", short: "", ref: "session:" + title });
    const body = (...cards: ReturnType<typeof card>[]) =>
      parseList({ count: cards.length, counts: { blocked: cards.filter((c) => c.band === "blocked").length, to_check: cards.filter((c) => c.band === "to_check").length }, groups: [], cards })!;
    queryClient.setQueryData(ONE_LIST_KEY, body(card("perm-1"), card("chk-b", "to_check", "b")));
    noteSessionAnswered("a");
    expect([...answeredCardsNow()]).toEqual(["perm-1"]);
    expect(countOf(body(card("perm-1"), card("chk-b", "to_check", "b")), answeredCardsNow()).count).toBe(1);
    // The next prompt of the same session is a card of its own: it counts.
    expect(countOf(body(card("perm-2"), card("chk-b", "to_check", "b")), answeredCardsNow()).count).toBe(2);
    // Only its waiting card: a card to check about the same session stays.
    queryClient.setQueryData(ONE_LIST_KEY, body(card("chk-a", "to_check")));
    noteSessionAnswered("a");
    expect(answeredCardsNow().has("chk-a")).toBe(false);
    unnoteAnswered(["session:a"]);
    queryClient.removeQueries({ queryKey: ONE_LIST_KEY });
  });

  it("the list's bridge takes session.answered, replays aside", () => {
    const src = code("lib/oneList.ts");
    expect(src).toMatch(/ev\.subscribe\("session\.answered"[\s\S]{0,300}isReplay[\s\S]{0,120}noteSessionAnswered\(title\)/);
  });

  it("the event's count moves the numbers before the refetch", () => {
    const l = withEventCounts(twelve(), { count: 11, counts: { blocked: 5, trouble: 2, to_check: 3, yours: 1 } });
    expect(l.count).toBe(11);
    expect(l.head).toBe("Needs you 11 · 5 waiting · 2 stopped · 3 to check · 1 from your list");
    expect(withEventCounts(twelve(), {}).count).toBe(12);
  });

  it("groups follow the words table, by band", () => {
    expect(groupsOf({}).map((g) => g.band)).toEqual(["blocked", "trouble", "to_check", "yours"]);
    expect(groupOfBand("trouble")).toBe("stopped");
    expect(groupOfBand("nope")).toBeNull();
  });
});

describe("the view's cards and the server's", () => {
  const own = (key: string, title: string, extra: object = {}) => ({ key, title, ...extra });

  it("a card is found by its session, its to-do, its scheduled run or a group's sessions", () => {
    expect(refsOf(own("stopped-all:a|b", "", { group: { titles: ["a", "b"] } }))).toEqual(["session:a", "session:b"]);
    expect(refsOf(own("wait:x@1", "", { todo: { id: "t11" } }))).toEqual(["todo:t11"]);
    expect(refsOf(own("unattended:u1@5", ""))).toEqual(["unattended:u1"]);
    const l = twelve();
    expect(serverCardFor(own("k", "s6"), l.cards)?.band).toBe("trouble");
    expect(ownCardFor(l.cards[11], [own("wait:x@1", "", { todo: { id: "t11" } })])?.key).toBe("wait:x@1");
  });

  it("the deck takes the server's order and groups; a card it does not list comes after its own group", () => {
    const l = twelve();
    const cards = [own("r", "s8"), own("x", "nobody"), own("p2", "s2"), own("p0", "s0"), own("w", "s5")];
    const out = serverOrder(cards, l.cards, () => "waiting");
    expect(out.map((x) => x.card.key)).toEqual(["p0", "p2", "x", "w", "r"]);
    expect(out.map((x) => x.group)).toEqual(["waiting", "waiting", "waiting", "stopped", "check"]);
  });

  it("an agent that waits comes first, even before the server lists its ask (walk F10)", () => {
    // The server's card for s1 is still its check card (the question is not
    // on the list yet), and an older "two sessions, one file" card is there.
    const server = [
      sc(9, "to_check", "overlap", null, { ref: "card:c9", since: NOW - 5000 }),
      sc(1, "to_check", "review", "s1"),
    ];
    const cards = [own("card:c9", ""), own("ask:s1#3", "s1", { kind: "question" })];
    const out = serverOrder(cards, server, () => "check");
    expect(out.map((x) => x.card.key)).toEqual(["ask:s1#3", "card:c9"]);
    expect(out[0].group).toBe("waiting");
    // A card that does not wait keeps the server's group and place.
    const calm = serverOrder([own("card:c9", ""), own("rv:s1", "s1", { kind: "ready_to_check" })], server, () => "check");
    expect(calm.map((x) => x.card.key)).toEqual(["card:c9", "rv:s1"]);
  });

  it("after an answer the next card is the next in the same group", () => {
    const deck = [
      { key: "p1", g: "waiting" },
      { key: "p2", g: "waiting" },
      { key: "p3", g: "waiting" },
      { key: "r1", g: "check" },
    ];
    const g = (c: { g: string }) => c.g;
    // Y, Y, Y on three permissions: no review comes between them.
    expect(nextInGroup(deck, "p1", g)).toBe("p2");
    expect(nextInGroup(deck, "p2", g, (k) => k === "p1")).toBe("p3");
    expect(nextInGroup(deck, "p3", g, (k) => k === "p1" || k === "p2")).toBe("");
    // A door opened on the middle one: the next in its group, then back.
    expect(nextInGroup(deck, "p3", g)).toBe("p1");
    expect(nextInGroup(deck, "r1", g)).toBe("");
    expect(nextInGroup(deck, "zz", g)).toBe("");
  });
});

describe("the list column (GroupedList)", () => {
  const l = twelve();
  const count = countOf(l, new Set());

  it("draws the server's rows in four groups under the one count", () => {
    const groups = listGroups(l, count, []);
    expect(groups.map((g) => [g.id, g.count, g.rows.length])).toEqual([
      ["waiting", 5, 5],
      ["stopped", 3, 3],
      ["check", 3, 3],
      ["yours", 1, 1],
    ]);
    const html = renderToStaticMarkup(
      createElement(GroupedList, { list: l, count, current: ["session:s1"], decided: [], now: NOW * 1000, onPick: () => {} })
    );
    expect(html).toContain("Everything that waits on you");
    expect(html).toMatch(/id="dc-queue-count"> ?12</);
    for (const h of ["Waiting on you", "Stopped or failing", "To check", "From your list"]) expect(html).toContain(h);
    expect((html.match(/class="dc-q-btn"/g) || []).length).toBe(12);
    expect(html).toContain('data-ref="session:s1"');
    expect(html).toMatch(/class="dc-q dc-q-now"[^>]*data-ref="session:s1"/);
    // No foot: Your list and Your answers are the lower bar's alone.
    expect(html).not.toContain("Your answers");
    expect(html).not.toContain("dc-queue-foot");
  });

  it("one current row: the keyboard outline follows the open card (judge 11, finding 10)", () => {
    const src = code("components/decisions/GroupedList.tsx");
    // A row left focused after J or an answer hands its focus to the current
    // row (or lets go): never two rows that look current.
    expect(src).toMatch(/useEffect\(\(\) => \{[\s\S]{0,500}classList\?\.contains\("dc-q-btn"\)[\s\S]{0,300}\.dc-q-btn\[aria-current="true"\][\s\S]{0,200}now\.focus\(\{ preventScroll: true \}\);\s*else \(active as HTMLElement\)\.blur\(\);\s*\}, \[curKey\]\);/);
  });

  it("a card answered here is struck through where it was, and its group says one fewer", () => {
    const answered = new Set(["session:s0"]);
    const c = countOf(l, answered);
    const groups = listGroups(l, c, [], answered);
    expect(groups[0].count).toBe(4);
    expect(groups[0].rows.filter((r) => !r.live).length).toBe(1);
    const decided = [{ key: "gone", title: "old", words: "All good", want: "x", family: "route" as const, group: "check" as const, since: NOW - 5000 }];
    const g2 = listGroups(l, c, decided, answered);
    expect(g2[2].rows[0]).toMatchObject({ live: false, done: { key: "gone" } });
  });

  it("one session, one row: when it waits again, its new card replaces the struck one", () => {
    // s9 was checked here (struck under To check), then failed: a new card
    // for the same session under Stopped or failing.
    const checked = l.cards.find((c) => c.band === "to_check")!;
    const t = checked.session!.title;
    const again = { ...l.cards.find((c) => c.band === "trouble")!, id: "again", ref: "session:" + t, session: { ...checked.session!, title: t } };
    const l2 = { ...l, cards: [...l.cards, again] };
    const answered = new Set([checked.id]);
    const groups = listGroups(l2, countOf(l2, answered), [], answered);
    const rowsFor = groups.flatMap((g) => g.rows).filter((r) => (r.live ? r.card.session?.title : r.done.title || r.card?.session?.title) === t);
    expect(rowsFor).toHaveLength(1);
    expect(rowsFor[0]).toMatchObject({ live: true, card: { id: "again" } });
    // A decided row kept here for that session goes the same way.
    const decided = [{ key: "d", title: t, words: "All good", want: "x", family: "route" as const, group: "check" as const, since: NOW - 5000 }];
    const g3 = listGroups(l2, countOf(l2, answered), decided, answered);
    expect(g3.flatMap((g) => g.rows).filter((r) => !r.live && r.done.title === t)).toHaveLength(0);
  });

  it("a row's glyph, tone and name", () => {
    expect(rowGlyph("st-offline")).toBe("st-offline");
    expect(rowGlyph("not-an-icon")).toBe("k-question");
    expect(rowTone("trouble")).toBe("failed");
    expect(rowTone("to_check")).toBe("done");
    expect(rowTone("blocked")).toBe("attention");
    expect(rowName({ session: null, subject: "Your list" })).toBe("Your list");
    expect(rowName({ session: { title: "a" }, subject: "a" }, (t) => t.toUpperCase())).toBe("A");
  });
});

describe("Your answers (History)", () => {
  it("reads the server's record; an older server keeps none", () => {
    expect(parseAnswers({ answers: [{ id: "a", said: "All good" }, { id: "b" }] })?.map((a) => a.id)).toEqual(["a"]);
    expect(parseAnswers({})).toBeNull();
  });

  it("says what came of an answer and where it was given", () => {
    expect(cameOf({ outcome: "PR #412 opened", note: "", undone: false })).toBe("PR #412 opened");
    expect(cameOf({ outcome: "x", note: "step 3 is wrong", undone: false })).toBe("“step 3 is wrong”");
    expect(cameOf({ outcome: "x", note: "", undone: true })).toBe("Undone");
    expect(fromWords("phone")).toBe("on your phone");
    expect(fromWords("web")).toBe("");
  });
});

describe("every number reads the one count", () => {
  it("the tab, its tooltip, the bell, the page head and the list column", () => {
    const bar = code("components/LowerBar.tsx");
    expect(bar).toContain("const oneCount = useOneCount();");
    expect(bar).toContain("needsHead: oneCount?.head,");
    const bell = code("components/NotificationsBell.tsx");
    expect(bell).toContain("const needN = oneCount ? oneCount.count : attn.length;");
    expect(bell).toContain("label: needYouWords(needN)");
    const view = code("components/decisions/DecisionsView.tsx");
    expect(view).toContain("const parts = oneCount ? oneCount.parts : ownParts;");
    expect(view).toContain("head({ pill: headPill, parts,");
    expect(view).toContain("<GroupedList");
    expect(view).toContain("sameGroupQueue(cardsRef.current, card.key, groupForRef.current");
    expect(view).toContain("<YourAnswers");
  });
});
