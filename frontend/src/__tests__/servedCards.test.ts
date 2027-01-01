/** Needs you holds the same cards everywhere (SPEC §6.4, OD-84): the count,
 * the list column and the stack, for every card kind the server can send.
 *
 * fixtures/serverCardKinds.json is one card of each kind as GET
 * /api/decisions serves it; tests/unit/test_needs_you_same_cards.py writes
 * and pins it to the server's kinds (and checks the phone answers each), so
 * a new kind lands here too. The judge's blocker: "Can mac-mini take
 * sessions…?" was counted, listed and answered on the phone, but the desktop
 * drew no card for it and its row opened an empty Your list. */

import { describe, expect, it, vi } from "vitest";
import raw from "./fixtures/serverCardKinds.json?raw";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const calls: Array<{ path: string; json?: unknown }> = [];
vi.mock("../api/client", async (orig) => {
  const real = await orig<typeof import("../api/client")>();
  return { ...real, api: vi.fn(async (path: string, opts?: { json?: unknown }) => (calls.push({ path, json: opts?.json }), { ok: true })) };
});

const { drawsServed, reconcileDeck, servedCard, stillFresh, FRESH_MS, WEB_DRAWN, projectOf } = await import("../components/decisions/kinds/served");
const { overlapCards } = await import("../components/decisions/kinds/extra");
const { runExtraOp } = await import("../components/decisions/kinds/extraRun");
const { ownCardFor, serverCardFor, countOf, parseList } = await import("../lib/oneList");
const { SERVER_KINDS } = await import("../lib/outwardKeys");
const { cardFace } = await import("../lib/cardFace");
const { listGroups } = await import("../components/decisions/GroupedList");
const { DecisionCard: DecisionCardFace } = await import("../components/decisions/DecisionCard");
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { DecisionCard, DecisionKind } from "../lib/decisions";
import type { ServerCard } from "../lib/oneList";

const fixture = JSON.parse(raw) as { kinds: string[]; cards: ServerCard[] };
const list = parseList({ count: fixture.cards.length, counts: count(fixture.cards), groups: [], cards: fixture.cards })!;

function count(cards: readonly ServerCard[]) {
  const out: Record<string, number> = { blocked: 0, trouble: 0, to_check: 0, yours: 0 };
  for (const c of cards) out[c.band] += 1;
  return out;
}

/** The web kind that draws a server kind (lib/outwardKeys SERVER_KINDS). Not
 * `plan_prompt`: its face is built from the plan itself, which this fixture
 * has none of (tests of its own: planPrompt.test, and below). */
function webKindOf(kind: string): DecisionKind | null {
  return (Object.keys(SERVER_KINDS).find((k) => k !== "plan_prompt" && SERVER_KINDS[k].includes(kind)) as DecisionKind) || null;
}

/** A stand-in for the card the web builds itself from the session rows. */
function webCard(s: ServerCard, kind: DecisionKind): DecisionCard {
  const todo = s.ref.startsWith("todo:") ? { id: s.ref.slice(5) } : undefined;
  const key = s.ref.startsWith("unattended:") ? s.ref + "@1" : "web:" + s.id;
  return {
    key,
    kind,
    title: s.session?.title || "",
    device: "",
    chip: { label: "", tone: "attention" },
    want: s.headline,
    reason: "",
    prep: {},
    approve: { label: "Yes", op: { op: "dismiss" } },
    reject: { label: "No", op: { op: "dismiss" } },
    steer: { label: "", op: null, placeholder: "" },
    hasDiff: false,
    since: s.since,
    todo,
  } as DecisionCard;
}

/** The web's own cards for the served list: one for each kind it draws. */
const web = fixture.cards.flatMap((s) => {
  const k = webKindOf(s.kind);
  return k ? [webCard(s, k)] : [];
});

/** The stack's cards, as DecisionsView's useDeckSources builds them. */
const deck = reconcileDeck([...web, ...overlapCards(fixture.cards)], fixture.cards);

describe("every server kind is a card in the stack", () => {
  it("the fixture is every kind, MindFlock's own questions among them", () => {
    expect(fixture.cards.map((c) => c.kind).sort()).toEqual(fixture.kinds);
    expect(fixture.kinds).toEqual(expect.arrayContaining(["device_takes", "memory_move", "account_switch", "share_history", "followup"]));
  });

  it("the count, the list column and the stack hold the same cards", () => {
    const n = countOf(list, new Set()).count;
    expect(n).toBe(fixture.kinds.length);
    // The list column: one row per card, each opening a card of the stack.
    const rows = listGroups(list, countOf(list, new Set()), []).flatMap((g) => g.rows);
    expect(rows.length).toBe(n);
    for (const r of rows) expect(r.live && ownCardFor(r.card, deck), r.card?.kind).toBeTruthy();
    // The stack: one card per server card, none it does not count.
    expect(deck.length).toBe(n);
    for (const c of deck) expect(serverCardFor(c, fixture.cards), c.key).not.toBeNull();
    expect(new Set(fixture.cards.map((s) => ownCardFor(s, deck)!.key)).size).toBe(n);
  });

  it("every card the web does not draw itself is drawn from its copy, and can be answered", () => {
    const copied = fixture.cards.filter((s) => !WEB_DRAWN.has(s.kind) && s.kind !== "overlap");
    expect(copied.map((s) => s.kind).sort()).toEqual(["account_switch", "couldnt_start", "device_takes", "finish_line", "finished", "followup", "home_confirm", "home_held", "home_interview", "live_check", "memory_move", "project_production", "setup", "share_history", "sign_in", "unsent"]);
    for (const s of copied) {
      const c = ownCardFor(s, deck)!;
      expect(c.key).toBe("card:" + s.id);
      const face = cardFace(c);
      expect(face.headline).toBe(s.headline);
      expect(!!(face.yes || face.rows.length), s.kind).toBe(true);
    }
  });

  it("the card for approving a plan is in the stack and can be answered, whoever draws it", () => {
    // Another worker builds this card's face; whichever draws it (the web's
    // own kind or the server's copy), it is one card of the stack, counted
    // once, with a way to answer.
    const s = fixture.cards.find((c) => c.kind === "plan")!;
    expect(s.band).toBe("blocked");
    const c = ownCardFor(s, deck);
    expect(c, "plan").toBeTruthy();
    expect(serverCardFor(c!, fixture.cards)?.id).toBe(s.id);
    const face = cardFace(c!);
    expect(!!(face.yes || face.no || face.rows.length)).toBe(true);
  });

  it("a new kind the web has never heard of is drawn too", () => {
    const novel = { ...fixture.cards.find((c) => c.kind === "device_takes")!, id: "brand_new-1", kind: "brand_new", ref: "card:brand_new-1" };
    const got = reconcileDeck([], [novel]);
    expect(got.map((c) => c.key)).toEqual(["card:brand_new-1"]);
    expect(cardFace(got[0]).yes?.label).toBe("Yes, it can");
  });
});

describe("the device_takes card on the desktop", () => {
  const s = fixture.cards.find((c) => c.kind === "device_takes")!;
  const card = servedCard(s);
  const face = cardFace(card);

  it("is MindFlock's own question, in Waiting on you, with the move glyph", () => {
    expect(s.band).toBe("blocked");
    expect(s.glyph).toBe("k-move");
    expect(card.served?.glyph).toBe("k-move");
    expect(face.headline).toBe("Can mac-mini take sessions when this computer runs short?");
    expect(face.lookAt?.text).toMatch(/one session at a time/);
  });

  it("is drawn as a real card: the computer's name and the move glyph in its head, its question once, no Details fold", () => {
    const html = renderToStaticMarkup(createElement(DecisionCardFace, { card, face, instances: [], now: Date.now(), onPress: () => {}, onOpen: () => {} }));
    expect(html).toMatch(/class="dc-session"[^>]*>mac-mini</);
    expect(html).toMatch(/class="mf-icon dc-head-mark" data-icon="k-move"/);
    const shown = html.replace(/aria-label="[^"]*"/g, "");
    expect(shown.split("Can mac-mini take sessions when this computer runs short?").length - 1).toBe(1);
    expect(html).toContain("Yes, it can");
    expect(html).toContain("No, keep them here");
    expect(html).not.toContain(">Details<");
  });

  it("has the server's Yes and No, with Y and N, and no note", () => {
    expect([face.yes?.label, face.yes?.key, face.no?.label, face.no?.key]).toEqual(["Yes, it can", "Y", "No, keep them here", "N"]);
    expect(face.no?.note).toBeUndefined();
  });

  it("Yes and No post the answer to the server's card", async () => {
    calls.length = 0;
    expect(face.yes?.run).toEqual({ do: "approve" });
    await runExtraOp(card, card.approve.op as never, "");
    await runExtraOp(card, card.reject.op as never, "");
    expect(calls).toEqual([
      { path: "/api/decisions/" + s.id + "/yes", json: {} },
      { path: "/api/decisions/" + s.id + "/no", json: {} },
    ]);
  });

  it("an outward or careful Yes keeps no plain key; a No that asks why opens the note form and sends it", async () => {
    const out = servedCard({ ...s, yes: { ...s.yes!, outward: true } });
    expect(cardFace(out).yes).toMatchObject({ key: "", outward: true });
    const careful = servedCard({ ...s, yes: { ...s.yes!, careful: true } });
    expect(cardFace(careful).yes).toMatchObject({ key: "", careful: true });
    const why = servedCard({ ...s, no: { ...s.no!, label: "Not quite…", note_required: true } });
    expect(cardFace(why).no?.note?.send).toBe("Not quite");
    calls.length = 0;
    await runExtraOp(why, why.reject.op as never, "too big");
    expect(calls).toEqual([{ path: "/api/decisions/" + s.id + "/no", json: { note: "too big" } }]);
  });
});

describe("one card per session: the server's is the one shown", () => {
  it("a web card about the same session but another ask gives way to the server's copy", () => {
    const s = { ...fixture.cards.find((c) => c.kind === "followup")! };
    const other = webCard({ ...s, id: "x" }, "ready_to_check");
    const got = reconcileDeck([other], [s]);
    expect(got.map((c) => c.key)).toEqual(["card:" + s.id]);
  });

  it("a web card the server's list has not caught up with yet stays, only while it is fresh", () => {
    const fresh = webCard({ ...fixture.cards[0], id: "new", ref: "session:brand-new", session: { title: "brand-new" } } as ServerCard, "permission");
    expect(reconcileDeck([fresh], fixture.cards.slice(0, 0), null, () => true).map((c) => c.key)).toEqual([fresh.key]);
    // The list came after it and does not hold it: not in the stack.
    expect(reconcileDeck([fresh], fixture.cards.slice(0, 0), null, () => false)).toEqual([]);
    expect(reconcileDeck([fresh], fixture.cards.slice(0, 0))).toEqual([]);
  });

  it("fresh: it appeared after the list came, and not long ago", () => {
    expect(stillFresh(1_000, 500, 2_000)).toBe(true);
    expect(stillFresh(400, 500, 2_000)).toBe(false); // the list came after it
    expect(stillFresh(1_000, 500, 1_000 + FRESH_MS)).toBe(false); // too long
  });

  it("the stack holds only cards that are in the list beside it", () => {
    // Every key of the stack maps to a server card of the list.
    const stray = webCard({ ...fixture.cards[0], id: "stray", ref: "session:usage-report", session: { title: "usage-report" } } as ServerCard, "permission");
    const got = reconcileDeck([...web, stray], fixture.cards);
    expect(got.some((c) => c.key === stray.key)).toBe(false);
    for (const c of got) expect(serverCardFor(c, fixture.cards)).toBeTruthy();
  });

  it("a web card of a kind the server never counts (a usage limit: nothing to decide) is not in the stack", () => {
    const limit = { ...webCard(fixture.cards[0], "permission"), key: "limit:usage-report@1", kind: "usage_limit" as DecisionKind, title: "usage-report" };
    expect(reconcileDeck([limit], fixture.cards).some((c) => c.key === limit.key)).toBe(false);
    // Without the server's list (an older server) it stays, as before.
    expect(reconcileDeck([limit], null).map((c) => c.key)).toEqual([limit.key]);
  });

  it("with no list from the server the web's cards are left as they are", () => {
    expect(reconcileDeck(web, null)).toEqual(web);
  });
});

describe("a prompt not read yet is still its session's card", () => {
  it("the web's permission card stays for the server's question, choice or plan, so a link finds it", () => {
    // tests/e2e/round8 test_a_link_opens_its_card_at_once is the behaviour.
    for (const kind of ["question", "choice", "plan", "permission"]) {
      const s = { ...fixture.cards.find((c) => c.kind === "permission")!, kind, ref: "session:worker-schema", id: kind + "-1" } as ServerCard;
      const unread = { ...webCard(s, "permission"), key: "ask:worker-schema@1", title: "worker-schema" };
      expect(drawsServed(unread, s), kind).toBe(true);
      expect(reconcileDeck([unread], [s]).map((c) => c.key), kind).toEqual([unread.key]);
    }
  });
  it("an agent's plan keeps the web's own card, the one with the plan on it", () => {
    const s = { ...fixture.cards.find((c) => c.kind === "plan")!, ref: "session:rate-limit-plan" } as ServerCard;
    const own = { ...webCard(s, "plan_prompt"), key: "ask:rate-limit-plan@1", title: "rate-limit-plan" };
    // It keeps its own face; it only takes the server's project line and
    // what happens if nobody answers.
    expect(reconcileDeck([own], [s])).toEqual([{ ...own, ...projectOf(s) }]);
    expect(reconcileDeck([own], [s])[0].ifNoAnswer).toBe("Nothing happens, it waits.");
  });
  it("a prompt never stands for a card that is no prompt", () => {
    const s = { ...fixture.cards.find((c) => c.kind === "review")!, ref: "session:worker-schema" } as ServerCard;
    expect(drawsServed({ ...webCard(s, "permission"), key: "ask:worker-schema@1", title: "worker-schema" }, s)).toBe(false);
  });
});
