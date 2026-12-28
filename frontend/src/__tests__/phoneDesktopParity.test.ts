/** The phone and the desktop say the same thing about the same session
 * (judge finding 3, docs/qa/1.0-judge-owner-view.md): the same headline on
 * every card, the same group, the same working · queued · held counts and
 * the same usage figure.
 *
 * One fixture (words/parity.fixture.json, plus every row of
 * words/states.fixture.json) goes to the desktop's own functions and to the
 * phone's own files (backend/web/static/mobile-*.js, required as they ship:
 * the phone has no build step). Before this, the phone said "3 working ·
 * Claude 12%" with a queued session among the three and "Drafted the 1.4.0
 * release notes…" over a card the desktop headed "Finished: … — does it
 * look right?", while the desktop said "2 working · 1 queued" and 100%. */

import { describe, expect, it } from "vitest";
import FLOCK_JS from "../../../backend/web/static/mobile-flock.js?raw";
import STACK_JS from "../../../backend/web/static/mobile-stack.js?raw";
import FIXTURE from "../words/parity.fixture.json";
import STATES_FIXTURE from "../words/states.fixture.json";
import { GROUPS } from "../words";
import { fleetCounts, fleetItemText, type FleetRow } from "../components/bars/items/fleet/fleetItemModel";
import { usageItemModel, type UsageAnswer, type UsageRow } from "../components/bars/items/usage/usageItemModel";
import { cardFace } from "../lib/cardFace";
import { SERVER_KINDS, serverKeysFor } from "../lib/outwardKeys";
import { groupOfBand, type ServerCard } from "../lib/oneList";
import type { DecisionCard, DecisionKind } from "../lib/decisions";

/** A phone file as the page runs it: its own text, whose last line hands
 * its module over (`module.exports = …`). */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function phoneModule(src: string): any {
  const module = { exports: {} as unknown };
  new Function("module", src)(module);
  return module.exports;
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const FL: any = phoneModule(FLOCK_JS);
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const STACK: any = phoneModule(STACK_JS);

const CARDS = FIXTURE.cards as unknown as ServerCard[];
const NOW = FIXTURE.now;

/** The desktop's own card of a server card's kind: the first web kind the
 * server kind can be (lib/outwardKeys SERVER_KINDS), about the same thing. */
function webCardOf(c: ServerCard): DecisionCard | null {
  const kind = Object.keys(SERVER_KINDS).find((k) => SERVER_KINDS[k].includes(c.kind)) as DecisionKind | undefined;
  if (!kind) return null;
  const todo = c.ref.startsWith("todo:") ? { id: c.ref.slice("todo:".length) } : undefined;
  // A card about no session is matched by its own ref (lib/oneList refsOf).
  const key = c.ref.startsWith("unattended:") ? c.ref + "@1" : c.ref.startsWith("card:") ? c.ref : kind + ":" + c.id;
  return {
    key,
    kind,
    title: c.session?.title || "",
    device: "",
    chip: { label: "", tone: "quiet" },
    want: "The web's own words for a " + kind + " card",
    reason: "",
    prep: {},
    approve: { label: "Yes", op: null },
    reject: { label: "No", op: null },
    steer: { label: "Tell it", op: null, placeholder: "" },
    hasDiff: false,
    since: c.since,
    todo,
  } as DecisionCard;
}

describe("one headline per card", () => {
  it("covers every kind the server makes (tests/unit/test_words_table.py checks the list)", () => {
    expect(new Set(CARDS.map((c) => c.kind)).size).toBe(CARDS.length);
    expect(CARDS.length).toBeGreaterThanOrEqual(29);
  });

  for (const c of CARDS) {
    it(c.kind + ": the desktop's card and the phone's card print the same headline", () => {
      const phone: string = STACK.headline(c);
      expect(phone).toBe(c.headline);
      const web = webCardOf(c);
      if (web) {
        // The big card (DecisionsView, a pane's card, Running by itself):
        // its face, with the server's flags for it as the views pass them.
        const face = cardFace(web, "friendly", serverKeysFor(web, CARDS));
        expect(face.headline).toBe(phone);
      }
      // The list row's tooltip, the corner card and the toasts print the
      // served card's headline as is (components/decisions): the same text.
      expect(c.headline.trim()).toBe(phone);
    });
  }

  it("a server card with no Yes still gives its headline, and leaves the web card's Yes alone", () => {
    const choice = CARDS.find((c) => c.kind === "choice")!;
    const web = webCardOf(choice)!;
    const keys = serverKeysFor(web, CARDS);
    expect(keys?.headlineOnly).toBe(true);
    expect(cardFace(web, "friendly", keys).headline).toBe("Which database should the queue use?");
  });

  it("before the server's list has loaded, the web card keeps its own words", () => {
    const web = webCardOf(CARDS.find((c) => c.kind === "review")!)!;
    expect(cardFace(web, "friendly", null).headline).toBe(web.want);
  });
});

describe("one group per card", () => {
  for (const c of CARDS) {
    it(c.kind + ": the same group, in the same words", () => {
      const g = groupOfBand(c.band);
      expect(g).not.toBeNull();
      // The phone's Needs you block line, for this one card.
      expect(FL.groupsLine({ [c.band]: 1 })).toBe("1 " + GROUPS[g!].short);
    });
  }

  it("the whole list: the same line", () => {
    const n: Record<string, number> = {};
    for (const c of CARDS) n[c.band] = (n[c.band] || 0) + 1;
    const web = (["waiting", "stopped", "check", "yours"] as const)
      .filter((g) => n[GROUPS[g].band])
      .map((g) => n[GROUPS[g].band] + " " + GROUPS[g].short)
      .join(" · ");
    expect(FL.groupsLine(n)).toBe(web);
  });
});

describe("one count of working, queued and held", () => {
  const all = [...(FIXTURE.sessions as FleetRow[]), ...STATES_FIXTURE.rows.map((r) => r.row as unknown as FleetRow)];

  it("the fixture's sessions: the bottom bar's numbers and the phone's are the same", () => {
    const web = fleetCounts(FIXTURE.sessions as FleetRow[]);
    const phone = FL.fleetCounts(FIXTURE.sessions);
    expect({ working: web.working, queued: web.queued, held: web.held, asleep: web.asleep }).toEqual(FIXTURE.counts);
    expect(phone).toEqual(FIXTURE.counts);
    expect(fleetItemText(web)).toBe("3 working · 1 queued · 1 held");
    // The phone's head line starts with the bottom bar's words.
    expect(FL.statusLine({ counts: phone, usage: null })).toBe(fleetItemText(web));
  });

  it("a queued session is never counted as working on the phone (nightly-deps)", () => {
    const q = (FIXTURE.sessions as FleetRow[]).filter((r) => r.title === "nightly-deps");
    expect(FL.fleetCounts(q)).toMatchObject({ working: 0, queued: 1 });
    expect(FL.homeGroup({ needs: "", state: "starting", inst: q[0] })).toBe("waiting");
  });

  for (const r of all) {
    it("one rule for " + r.title, () => {
      const web = fleetCounts([r]);
      const phone = FL.fleetCounts([r]);
      expect(phone).toEqual({ working: web.working, queued: web.queued, held: web.held, asleep: web.asleep });
      // Home's Working group is what the bar counts as working, and nothing else.
      const group = FL.homeGroup({ needs: "", state: "", inst: r });
      expect(group === "working").toBe(web.working === 1);
      if (web.queued || web.held) expect(group).toBe("waiting");
    });
  }
});

describe("the queued count is the gate's, everywhere (judge 6 daily 6)", () => {
  // The day's moment: two at work, one waiting relaunch, two waiting new
  // sessions (rows still being made), one gate item with no row yet. The
  // phone said "2 working · 1 queued", the bar "2 working · 3 queued".
  const wait = (title: string, position: number) => ({ title, position, why: "cap", reason: "1 at a time is the limit" });
  const rows = [
    { title: "api-auth", activity: "working" },
    { title: "flaky-ci", activity: "working" },
    { title: "billing-export", activity: "idle", waiting_for_memory: wait("billing-export", 1) },
    { title: "nightly-deps", pending: true, waiting_for_memory: wait("nightly-deps", 2) },
    { title: "add-health", pending: true, waiting_for_memory: wait("add-health", 3) },
    { title: "starting-now", pending: true },
    { title: "theirs", peer_share: "p1", waiting_for_memory: wait("theirs", 9) },
  ] as unknown as FleetRow[];
  const gate = [wait("billing-export", 1), wait("nightly-deps", 2), wait("add-health", 3), wait("worker-7", 4)];

  it("the bar, the phone and the API's queue say the same number", () => {
    const web = fleetCounts(rows, gate);
    const phone = FL.fleetCounts(rows, gate);
    expect({ working: web.working, queued: web.queued, held: web.held, asleep: web.asleep }).toEqual({ working: 2, queued: 4, held: 0, asleep: 0 });
    expect(phone).toEqual({ working: 2, queued: 4, held: 0, asleep: 0 });
    expect(web.queued).toBe(gate.length);
    expect(fleetItemText(web)).toBe("2 working · 4 queued");
    expect(FL.statusLine({ counts: phone, usage: null })).toBe(fleetItemText(web));
  });

  it("without the gate read yet, the rows alone still agree", () => {
    const web = fleetCounts(rows);
    expect(FL.fleetCounts(rows)).toEqual({ working: web.working, queued: web.queued, held: web.held, asleep: web.asleep });
    expect(web.queued).toBe(3);
  });
});

describe("one usage figure", () => {
  for (const u of FIXTURE.usage) {
    it(u.name, () => {
      const rows = (u.rows === "sessions" ? FIXTURE.sessions : u.rows) as UsageRow[];
      const web = usageItemModel(u.body as unknown as UsageAnswer, { rows, nowSec: NOW });
      const first = web.agents[0];
      const phone = FL.usageTop(u.body, NOW, rows);
      expect(phone).toEqual(u.expect);
      expect(phone).toEqual(first ? { name: first.name, pct: first.pct } : null);
    });
  }

  it("the phone's line prints the pill's figure, and says it is what is used", () => {
    expect(FL.statusLine({ counts: { working: 2, queued: 1, held: 0 }, usage: { name: "Claude", pct: 100 } })).toBe("2 working · 1 queued · Claude 100% used");
    expect(FL.statusLine({ counts: { working: 0, queued: 0, held: 0 }, usage: { name: "Claude", pct: null } })).toBe("0 working · Claude usage unknown");
  });
});
