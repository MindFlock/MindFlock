/** Wave 1.28 "really done": merged is not done.
 *
 * One rule (lib/workOpen workSays) for what a row says about its work, read
 * by the sidebar row, the grid tile and the Canvas chip, and its phone twin
 * (backend/web/static/mobile-flock.js workSays) fed the same rows; Not done
 * yet's groups in their order on both; the two Needs you cards
 * (live_check, project_production); the project's answer as Settings reads
 * it back; While you were away counting work checked live as finished. */

import { describe, expect, it, vi } from "vitest";
import FLOCK_JS from "../../../backend/web/static/mobile-flock.js?raw";
import STACK_JS from "../../../backend/web/static/mobile-stack.js?raw";
import type { Instance } from "../api/types";
import type { ServerCard } from "../lib/oneList";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const W = await import("../lib/workOpen");
const { deriveSessionState } = await import("../lib/sessionState");
const { rowStatus } = await import("../components/sidebar/rowStatus");
const { tileStatus } = await import("../lib/tileState");
const { headChip } = await import("../components/flights/skyChip");
const SERVED = await import("../components/decisions/kinds/served");
const DECISIONS = await import("../lib/decisions");
const { servedCard, answerable, reconcileDeck } = SERVED;
const { cardFace } = await import("../lib/cardFace");
const { rowPrimary, rowMenu, rowWait, rowOpens, sessionRef, NotDoneRow, NOT_DONE_LINE, OldFold } = await import("../components/decisions/NotDone");
const { withCheckedLive } = await import("../components/decisions/AwayStrip");
const { ProductionForm } = await import("../components/decisions/WorkCards");
const { projectSlug, productionEntry } = await import("../components/settings/screens/Project");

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

const NOW = 1_800_000_000;
const row = (over: Record<string, unknown> = {}): Partial<Instance> =>
  ({ title: "billing-export", provider: "claude", program: "claude", status: "running", activity: "idle", activity_since: NOW - 300, ...over }) as Partial<Instance>;
const ss = (inst: Partial<Instance>) => deriveSessionState(inst, { activity: String(inst.activity || "idle"), focused: null, now: NOW * 1000 });
const merged = (stage: string, line: string, over: Record<string, unknown> = {}) =>
  row({ pr_merged: true, pr_url: "https://github.com/acme/shop/pull/312", work: { id: "w1", stage, line }, ...over });

describe("the one rule: workSays", () => {
  const cases: Array<[string, Partial<Instance>, ReturnType<typeof W.workSays>]> = [
    ["no work: nothing changes (merged is done, as before)", row({ pr_merged: true }), null],
    ["building, not merged: the session says itself", row({ work: { id: "w1", stage: "building", line: "Being built" } }), null],
    ["merged, not checked yet: waits", merged("building", "Merged, not checked live yet"), { state: "waiting", line: "Merged, not checked live yet", blocksLanded: true }],
    ["waiting for the deploy", merged("deploy", "Waiting for the deploy"), { state: "waiting", line: "Waiting for the deploy", blocksLanded: true }],
    ["checking it live", merged("checking", "Checking it live"), { state: "waiting", line: "Checking it live", blocksLanded: true }],
    ["a card waits for you", merged("you", "Does it work live? The check needs you"), { state: "waiting", line: "Does it work live? The check needs you", blocksLanded: true }],
    ["the live check failed", merged("failed", "Live check failed: the page shows 500"), { state: "failed", line: "Live check failed: the page shows 500", blocksLanded: true }],
    ["done: landed", merged("done", "Checked live, it works"), { state: "landed", line: "Checked live, it works", blocksLanded: false }],
    // Day-two audit: set aside before any merge is done work, never Landed.
    ["set aside, not merged: the session says itself", row({ work: { id: "w1", stage: "done", line: "Set aside, not checked live", merged: false } }), null],
    ["set aside, no merged fact and no merged PR: the session says itself", row({ work: { id: "w1", stage: "done", line: "Set aside, not checked live" } }), null],
    ["set aside after the merge: landed", merged("done", "Set aside, not checked live"), { state: "landed", line: "Set aside, not checked live", blocksLanded: false }],
  ];
  for (const [name, inst, want] of cases) {
    it(name + " (desktop and phone agree)", () => {
      expect(W.workSays(inst)).toEqual(want);
      expect(FL.workSays(inst)).toEqual(want);
    });
  }
  it("mayLand: only done work, or none", () => {
    expect(W.mayLand(row())).toBe(true);
    expect(W.mayLand(merged("deploy", "x"))).toBe(false);
    expect(W.mayLand(merged("done", "x"))).toBe(true);
  });
});

describe("rows, tiles and the Canvas never say Landed over work that is not done", () => {
  it("merged and waiting for the deploy: Waits, with the server's line", () => {
    const inst = merged("deploy", "Waiting for the deploy");
    const r = rowStatus(inst, ss(inst));
    expect(r.state).toBe("waiting");
    expect(r.line).toBe("Waiting for the deploy");
    const t = tileStatus(inst, ss(inst), { now: NOW * 1000 });
    expect(t.icon).toBe("st-waiting");
    expect(t.sentence).toBe("Waiting for the deploy");
    expect(headChip(ss(inst), inst).label).toBe("Waiting for the deploy");
  });
  it("a card's Landed line does not win over open work", () => {
    const inst = merged("checking", "Checking it live");
    const r = rowStatus(inst, ss(inst), null, { state: "landed", word: "Landed" });
    expect(r.state).toBe("waiting");
    expect(r.line).toBe("Checking it live");
  });
  it("the live check failed: Failed, with its words", () => {
    const inst = merged("failed", "Live check failed: the page shows 500");
    expect(rowStatus(inst, ss(inst)).state).toBe("failed");
    expect(tileStatus(inst, ss(inst), { now: NOW * 1000 }).icon).toBe("st-failed");
    expect(headChip(ss(inst), inst).tone).toBe("failed");
  });
  it("done: green Landed, saying it was checked live", () => {
    const inst = merged("done", "Checked live, it works");
    const r = rowStatus(inst, ss(inst));
    expect(r.state).toBe("landed");
    expect(r.line).toBe("Checked live, it works");
    expect(tileStatus(inst, ss(inst), { now: NOW * 1000 }).icon).toBe("st-landed");
  });
  it("no work (a project not set up): merged is Landed, as before", () => {
    const inst = row({ pr_merged: true, pr_url: "https://github.com/acme/shop/pull/312" });
    expect(rowStatus(inst, ss(inst)).state).toBe("landed");
    expect(tileStatus(inst, ss(inst), { now: NOW * 1000 }).sentence).toBe("Landed: PR #312 merged");
  });
  it("asleep with open work: the line says what it waits for, asleep second", () => {
    const inst = merged("deploy", "Waiting for the deploy", { sleeping: { since: NOW - 60, reason: "idle" } });
    const r = rowStatus(inst, ss(inst));
    expect(r.state).toBe("waiting");
    expect(r.line).toBe("Waiting for the deploy · asleep");
  });
  it("the phone's stateOf: the same states for the same rows", () => {
    const phone = (inst: Partial<Instance>, card: unknown = null) =>
      FL.stateOf({ needs: "", reason: "", state: "idle", offline: false, asleep: false, landed: !!inst.pr_merged, checkable: false, card, work: FL.workSays(inst) });
    expect(phone(merged("deploy", "Waiting for the deploy"))).toBe("waiting");
    expect(phone(merged("failed", "Live check failed: x"))).toBe("failed");
    expect(phone(merged("done", "Checked live, it works"))).toBe("landed");
    expect(phone(merged("checking", "Checking it live"), { state: "landed", word: "Landed" })).toBe("waiting");
    expect(phone(row({ pr_merged: true }))).toBe("landed");
  });
});

const item = (over: Partial<import("../lib/workOpen").WorkItem>): import("../lib/workOpen").WorkItem => ({
  id: "w",
  title: "s",
  task: "Add the export button\nand more",
  repo: "/r",
  project: "shop",
  branch: "b",
  device: "",
  pr_url: "",
  stage: "building",
  since: NOW - 600,
  line: "Being built",
  why: "",
  session_open: true,
  evidence: "",
  check_id: null,
  actions: [],
  ...over,
});

describe("Not done yet", () => {
  const items = [
    item({ id: "a", stage: "building", since: 5 }),
    item({ id: "b", stage: "deploy" }),
    item({ id: "c", stage: "failed" }),
    item({ id: "d", stage: "checking" }),
    item({ id: "e", stage: "you" }),
    item({ id: "f", stage: "done" }),
    item({ id: "g", stage: "building", since: 1 }),
    item({ id: "h", stage: "later_kind" }),
  ];
  it("groups in this order, oldest first, done left out, an unknown stage under Being built (desktop and phone)", () => {
    const want = [
      ["Something's wrong", ["c"]],
      ["Waits for you", ["e"]],
      ["Checking it live", ["d"]],
      ["Waits for the deploy", ["b"]],
      ["Being built", ["g", "a", "h"]],
    ];
    const desk = W.groupWork(items).map((g) => [g.title, g.items.map((i) => i.id)]);
    expect(desk[0]).toEqual(want[0]);
    expect(desk.slice(0, 4)).toEqual(want.slice(0, 4));
    expect(desk[4][0]).toBe("Being built");
    expect(new Set(desk[4][1] as string[])).toEqual(new Set(["g", "a", "h"]));
    expect((desk[4][1] as string[]).slice(0, 2)).toEqual(["g", "a"]);
    const phone = FL.groupWork(items).map((g: { title: string; items: Array<{ id: string }> }) => [g.title, g.items.map((i) => i.id)]);
    expect(phone).toEqual(desk);
  });
  it("counts: open work, and how much of it waits on the person (only those may colour a door)", () => {
    expect(W.openCount({ items })).toBe(7);
    expect(W.needsPersonCount({ items })).toBe(2);
  });
  it("empty: the sentence", () => {
    expect(W.groupWork([item({ stage: "done" })])).toEqual([]);
    expect(W.ALL_DONE_WORDS).toBe("Everything you started is done.");
    // Done only when it is true: set-aside work is counted (e).
    expect(W.allDoneWords(0)).toBe("Everything you started is done.");
    expect(W.allDoneWords(2)).toBe("Everything you started is done or set aside: 2 set aside.");
  });
  it("a row: the task's first words, its buttons in order, what its click opens", () => {
    expect(W.taskWords("Add the export button\nand more")).toBe("Add the export button");
    const all = ["set_aside", "check_now", "works", "wrong", "open"] as const;
    const menu = (o: Partial<ReturnType<typeof item>>) => rowMenu(item({ actions: [...all], ...o })).map((b) => b.label);
    // One action per row, the one that fits.
    expect(rowPrimary(item({ stage: "failed", actions: [...all] }))?.label).toBe("Send it back");
    expect(rowPrimary(item({ stage: "you", actions: [...all] }))?.label).toBe("Open card");
    for (const stage of ["deploy", "checking", "building"]) expect(rowPrimary(item({ stage, actions: [...all] })), stage).toBeNull();
    // The rest in the ⋯ menu; It works never on work that isn't live yet.
    expect(menu({ stage: "failed" })).toEqual(["Check now", "It works", "Send it back with a note...", "Set aside", "Open session"]);
    expect(menu({ stage: "deploy" })).toEqual(["Check now", "Something's wrong...", "Set aside", "Open session"]);
    expect(menu({ stage: "building" })).not.toContain("It works");
    expect(menu({ stage: "checking" })).toEqual(["Check now", "It works", "Something's wrong...", "Set aside", "Open session"]);
    expect(menu({ stage: "you" })).not.toContain("Open session");
    expect(rowWait({ wait_text: "4 more minutes" })).toBe("4 more minutes");
    expect(rowWait({})).toBe("");
    expect(rowOpens(item({ stage: "you" }))).toBe("card");
    expect(rowOpens(item({ stage: "deploy", session_open: true }))).toBe("session");
    expect(rowOpens(item({ stage: "deploy", session_open: false, actions: ["open"] }))).toBe("reopen_session");
    expect(rowOpens(item({ stage: "deploy", session_open: false, actions: [] }))).toBe("none");
    expect(sessionRef(item({ title: "api", device: "mac-mini" }))).toBe("mac-mini::api");
    expect(sessionRef(item({ title: "api", device: "" }))).toBe("api");
  });

  it("Open card opens THAT work's card, also when its session is closed (judge 10, newcomer 4)", async () => {
    const { cardTarget } = await import("../components/decisions/NotDone");
    const { servedCard } = await import("../components/decisions/kinds/served");
    const { cardFor } = await import("../lib/decisions");
    // What GET /api/decisions sends for rate-limits, whose session is closed:
    // no `session`, its work's id; and another session's card beside it.
    const live = servedCard({
      id: "live_check-1a2b",
      kind: "live_check",
      glyph: "k-review",
      band: "to_check",
      session: null,
      subject: "rate-limits",
      since: 1,
      headline: "Does rate-limits work live?",
      short: "Does it work live?",
      ref: "card:live_check-1a2b",
      yes: { label: "It works", effect: "Marks it done: checked live, it works", op: "yes" },
      no: { label: "Something's wrong...", effect: "Gives your note to rate-limits, reopening it", op: "no", note_required: true },
      work: { id: "w-rl", project: "acme-api" },
    } as never);
    const other = servedCard({ id: "review-9", kind: "review", glyph: "k-review", band: "to_check", session: { title: "billing-export" }, subject: "billing-export", since: 0, headline: "Finished", short: "Ready to review", ref: "session:billing-export" } as never);
    const cards = [other, live];
    const row = item({ title: "rate-limits", stage: "you", session_open: false, card_id: "live_check-1a2b" });
    expect(cardTarget(row)).toBe("live_check-1a2b");
    expect(cardFor(cards, cardTarget(row))?.key).toBe("card:live_check-1a2b");
    // By name alone it was not found (the bug: another card, "no longer waiting").
    expect(cardFor(cards, "rate-limits")).toBeNull();
    // No card of its own: its session's card, by name.
    expect(cardTarget(item({ title: "api", stage: "you", card_id: "" }))).toBe("api");
  });
  it("the phone gives each row the same one action and the same menu; Home is one row with how many went wrong", () => {
    const all = ["set_aside", "check_now", "works", "wrong", "open"];
    for (const stage of ["failed", "you", "checking", "deploy", "building"]) {
      const it = item({ stage, actions: [...all] as never });
      expect(FL.workPrimary(it)?.label ?? null, stage).toBe(rowPrimary(it)?.label ?? null);
      expect(FL.workMenu(it).map((a: { label: string }) => a.label), stage).toEqual(rowMenu(it).map((a) => a.label));
    }
    expect(FL.notDoneSummary(items)).toEqual({ n: 7, wrong: 1, wrongText: "1 went wrong" });
    expect(FL.notDoneSummary([item({ stage: "deploy" })]).wrongText).toBe("");
  });
  it("a row draws fixed columns: name, status (no second line repeating it), task, age, one button, ⋯; why in its tooltip", () => {
    const html = renderToStaticMarkup(
      createElement(NotDoneRow, {
        item: item({ id: "w1", title: "webhook-retry", stage: "failed", line: "The live check found something wrong", why: "POST /hooks returned 500", actions: ["check_now", "works", "wrong", "set_aside", "open"] }),
        now: Date.now(),
      })
    );
    expect(html).toContain('title="POST /hooks returned 500"');
    expect((html.match(/The live check found something wrong/g) || []).length).toBe(1);
    expect(html).not.toContain("nd-why");
    const buttons = html.match(/<button[^>]*>/g) || [];
    // The name, the one action, the ⋯ menu.
    expect(buttons.length).toBe(3);
    expect(html).toMatch(/aria-label="Send it back: webhook-retry"/);
    expect(html).toMatch(/aria-haspopup="menu"[^>]*aria-label="More for webhook-retry"|aria-label="More for webhook-retry"[^>]*aria-haspopup="menu"/);
    const order = ["nd-name", "nd-said", "nd-task", "nd-age", "nd-act", "nd-more"].map((c) => html.indexOf(c));
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    const deploy = renderToStaticMarkup(createElement(NotDoneRow, { item: item({ id: "w2", title: "docs", stage: "deploy", line: "Waits for the deploy", wait_text: "4 more minutes", actions: ["works", "set_aside"] }), now: Date.now() }));
    expect(deploy).toContain("Waits for the deploy<span class=\"nd-wait\"> · 4 more minutes</span>");
    expect(deploy).not.toContain("It works");
    expect(NOT_DONE_LINE).toBe("Everything you started that isn't live and checked yet.");
  });
  it("reads an older or partial server's body without throwing", () => {
    expect(W.parseWorkOpen(null)).toEqual(W.EMPTY_WORK);
    const p = W.parseWorkOpen({ items: [{ id: "x", stage: "deploy" }, null, { stage: "x" }], counts: { deploy: 1 } });
    expect(p.items.map((i) => i.id)).toEqual(["x"]);
    expect(p.counts.deploy).toBe(1);
    expect(p.items[0].actions).toEqual([]);
  });
  it("the UI words carry no em dash", () => {
    const words = [W.NOT_DONE, W.ALL_DONE_WORDS, ...W.WORK_GROUPS.map((g) => g.title), ...Object.values(W.PRODUCTION_WORDS).flatMap((p) => [p.label, p.effect]), ...Object.values(W.READY_WORDS).flatMap((r) => [r.label, r.help])];
    for (const w of words) expect(w).not.toMatch(/\u2014/);
  });
});

const LIVE_CARD = {
  id: "lc1",
  kind: "live_check",
  glyph: "k-review",
  band: "to_check",
  session: { title: "rate-limits" },
  subject: "shop",
  since: NOW - 100,
  headline: "Does it work live?",
  short: "Live check",
  ref: "session:rate-limits",
  yes: { label: "It works", effect: "Marks it done: checked live, it works", op: "yes" },
  no: { label: "Something's wrong...", effect: "Gives your note to rate-limits", op: "no", note_required: true },
  look_at: { text: "The pricing page shows the new limit banner" },
  folds: [{ id: "evidence", title: "What the agent saw", body: "GET /pricing 200; the banner reads 100 requests a minute." }],
  work: { id: "w9", project: "shop" },
} as unknown as ServerCard;

/** A card with a block of steps (an older or richer server): read as it is. */
const LIVE_STEPS_CARD = {
  ...(LIVE_CARD as object),
  live_check: {
    work_id: "w9",
    project: "shop",
    where: "https://shop.example.com",
    steps: [
      { text: "The pricing page loads", evidence: "200 in 340 ms", passed: true, person: false },
      { text: "Checkout with a real card", evidence: "", passed: null, person: true },
    ],
    saw: "The new limit banner shows on /pricing.",
  },
} as unknown as ServerCard;

/** A failed live check (webhook-retry broken in production): it asks, in
 * the band of stopped or failed work. Yes sends it back, a note optional;
 * No says the check was wrong. */
const FAILED_LIVE_CARD = {
  ...(LIVE_CARD as object),
  id: "lc2",
  band: "trouble",
  session: { title: "webhook-retry" },
  ref: "session:webhook-retry",
  headline: "webhook-retry doesn't work live",
  look_at: { text: "A retried webhook is delivered once" },
  folds: [{ id: "evidence", title: "What the agent saw", body: "POST /hooks/retry returned 500 twice." }],
  yes: { label: "Send it back", effect: "Gives webhook-retry what the check saw", op: "send_back", note_optional: true },
  // It works overrides the check: an extra, never the No (drawn with a cross).
  no: null,
  extras: [
    { label: "It works", op: "works" },
    { label: "Check again", op: "check_now" },
    { label: "Set it aside", op: "set_aside" },
  ],
} as unknown as ServerCard;

const PROD_CARD = {
  id: "pp1",
  kind: "project_production",
  glyph: "k-question",
  band: "blocked",
  session: null,
  subject: "acme-web",
  since: NOW - 50,
  headline: "Where does acme-web run once it's merged?",
  short: "Where it runs",
  ref: "card:pp1",
  look_at: { text: "Say where it runs and MindFlock checks each merge there once it is deployed. Asked once for acme-web." },
  yes: { label: "It runs here...", effect: "Opens the form to say where it runs", op: "yes" },
  no: { label: "Nothing to deploy", effect: "Merged is done for acme-web", op: "no" },
  extras: [{ label: "Not now", op: "later" }],
  project: { slug: "acme/web", project: "acme-web" },
} as unknown as ServerCard;

describe("the live_check card", () => {
  it("the server's card: what was checked (its Look at) and what the agent saw (its evidence fold); Yes It works, No asks why", () => {
    const c = servedCard(LIVE_CARD);
    expect(c.reason).toBe("The pricing page shows the new limit banner");
    expect(c.served?.liveCheck).toEqual({ work_id: "w9", project: "shop", where: "", steps: [], saw: "GET /pricing 200; the banner reads 100 requests a minute." });
    expect(c.approve.label).toBe("It works");
    expect(c.approve.op).toMatchObject({ act: "card", id: "lc1", answer: "yes" });
    expect(c.reject.label).toBe("Something's wrong...");
    expect(c.served?.noteRequired).toBe(true);
  });
  it("a failed live check asks: the server's words, Send it back in one press (a note optional, never asked), It works; drawn as trouble", () => {
    const c = servedCard(FAILED_LIVE_CARD);
    const f = cardFace(c);
    expect(f.headline).toBe("webhook-retry doesn't work live");
    expect(f.tone).toBe("failed");
    expect(f.yes?.label).toBe("Send it back");
    expect(f.yes?.note).toBeUndefined();
    // "It works" in sight as a quiet answer (no glyph), not the No's ✕ nor ⋯
    // (judge 10, newcomer 9).
    expect(f.no).toBeNull();
    expect(f.quiet.map((b) => b.label)).toEqual(["It works"]);
    expect(f.quiet[0].run).toMatchObject({ do: "op", op: { act: "card", id: "lc2", answer: "works" } });
    expect(f.extras.map((b) => b.label)).not.toContain("It works");
    expect(f.extras.map((b) => b.label)).toContain("Set it aside");
    const withNote = f.extras.find((b) => b.label === "Send it back with a note...");
    expect(withNote?.note?.send).toBe("Send it back");
    expect(withNote?.note?.ask).toBe("Your note goes to webhook-retry with what the check saw.");
    expect(withNote?.run).toEqual(f.yes?.run);
    expect(c.served?.liveCheck?.saw).toBe("POST /hooks/retry returned 500 twice.");
    // The phone draws the same words.
    const pf = STACK.face(FAILED_LIVE_CARD);
    expect(pf.yes.label).toBe("Send it back");
    expect(pf.no).toBeNull();
    expect(pf.beside.map((x: { label: string }) => x.label)).toEqual(["It works"]);
    expect(pf.extras.map((x: { label: string }) => x.label)).not.toContain("It works");
  });
  it("a card with steps shows each step", () => {
    const c = servedCard(LIVE_STEPS_CARD as ServerCard);
    expect(c.served?.liveCheck?.steps.map((s) => s.text)).toEqual(["The pricing page loads", "Checkout with a real card"]);
    expect(c.served?.liveCheck?.saw).toContain("limit banner");
  });
  it("a step's mark says who can check it", () => {
    expect(W.stepMark({ passed: true, person: false }).words).toBe("Passed");
    expect(W.stepMark({ passed: null, person: true }).words).toBe("Only you can check this");
    expect(STACK.stepMark({ passed: false, person: false }).words).toBe("Did not pass");
  });
});

describe("the project_production card", () => {
  it("is drawn even with no buttons served, with its three answers", () => {
    expect(answerable(PROD_CARD as never)).toBe(true);
    expect(reconcileDeck([], [PROD_CARD]).map((c) => c.key)).toEqual(["card:pp1"]);
    const c = servedCard(PROD_CARD);
    expect(c.want).toBe("Where does acme-web run once it's merged?");
    expect(c.approve.label).toBe("It runs here...");
    expect(c.reject.label).toBe("Nothing to deploy");
    expect(c.extras?.map((x) => x.label)).toEqual(["Not now"]);
    expect(c.served?.production).toEqual({ slug: "acme/web", project: "acme-web", suggest: null });
    // Yes opens the form here; No and Not now are the server's own answers.
    expect(c.approve.op).toMatchObject({ op: "extra", act: "production", kind: "runs" });
    expect(c.reject.op).toMatchObject({ act: "card", id: "pp1", answer: "no" });
    expect(c.extras?.[0].op).toMatchObject({ act: "card", id: "pp1", answer: "later" });
  });
  it("keeps its keys: none of its answers sends work out (Nothing to deploy only names a deploy)", () => {
    const f = cardFace(servedCard(PROD_CARD));
    expect(f.yes?.key).toBe("Y");
    expect(f.yes?.outward).toBe(false);
    expect(f.no?.key).toBe("N");
    expect(f.no?.outward).toBe(false);
    expect(f.extras.find((b) => b.label === "Not now")?.key).toBe("L");
  });
  it("the phone draws it with its own answers, never a swipe that posts", () => {
    const f = STACK.face(PROD_CARD, false);
    expect(f.production).toEqual({ slug: "acme/web", project: "acme-web", no: "no", later: "later", suggest: null });
    expect(f.extras).toEqual([]);
    expect(f.yes).toBeNull();
    expect(f.no).toBeNull();
    expect(STACK.act(f, "right").act).toBe("none");
    expect(STACK.hint(f)).toBe("Tap an answer · Swipe ↑ next");
  });
});

describe("the production form", () => {
  const form = (o: Record<string, unknown> = {}) => renderToStaticMarkup(createElement(ProductionForm, { slug: "acme/web", project: "acme-web", onSave: () => undefined, ...o }));
  it("the app's own fields; the address first; the deploy rule one line with its default, so one field and Save is enough", () => {
    const html = form();
    expect(html).toContain("ui-field");
    expect(html).not.toMatch(/type="radio"/);
    expect(html.indexOf("Where it runs")).toBeLessThan(html.indexOf("How to tell a deploy is finished"));
    expect(html).toMatch(/10 minutes after the merge<\/span><span aria-hidden="true"> · <\/span><button[^>]*>Change<\/button>/);
    expect(html).not.toContain("ui-seg");
  });
  it("prefilled from what the server knows, and says where it came from", () => {
    const html = form({ suggest: { where: "https://acme.example.com", from: "the repository's homepage" } });
    expect(html).toContain('value="https://acme.example.com"');
    expect(html).toContain("From the repository&#x27;s homepage. Change it if it runs somewhere else.");
    expect(W.parseProduction({ slug: "acme/web", suggest: { production: "https://acme.example.com", from: "the repository's homepage" } })?.suggest).toEqual({ where: "https://acme.example.com", from: "the repository's homepage" });
    expect(W.parseProduction({ slug: "acme/web" })?.suggest).toBeNull();
  });
  it("the phone's form says the same: the rule's line, the prefill and where it came from", () => {
    expect(STACK.readyLine("minutes", 10, "")).toBe(W.readyLine({ ready: "minutes", minutes: 10, version_url: "" }));
    expect(STACK.readyLine("github", 10, "")).toBe(W.readyLine({ ready: "github", minutes: 10, version_url: "" }));
    const f = STACK.face({ ...(PROD_CARD as object), project: { slug: "acme/web", project: "acme-web", suggest: { production: "https://acme.example.com", from: "the repository's homepage" } } });
    expect(f.production.suggest).toEqual({ where: "https://acme.example.com", from: "the repository's homepage" });
    expect(STACK.face(PROD_CARD).production.suggest).toBeNull();
  });
  it("a stored answer that is not the default opens the rule", () => {
    const html = form({ initial: { slug: "acme/web", kind: "runs", where: "x", ready: "github", minutes: 10, version_url: "" } });
    expect(html).not.toContain(">Change<");
    expect(W.readyLine({ ready: "minutes", minutes: 1, version_url: "" })).toBe("1 minute after the merge");
    expect(W.readyLine({ ready: "url", minutes: 10, version_url: "https://a/v" })).toBe("When https://a/v shows the commit");
  });
});

describe("Y on the production card opens its form", () => {
  it("its Yes is the form's door, never an answer as it is; a card on screen hears the ask", () => {
    const c = servedCard(PROD_CARD);
    const yes = cardFace(c).yes!;
    expect(yes.key).toBe("Y");
    expect(W.opensProductionForm(yes.run, c)).toBe(true);
    expect(W.opensProductionForm({ do: "op", op: { op: "extra", act: "production", id: "pp1", slug: "acme/web", kind: "runs", answer: { where: "x" } } })).toBe(false);
    expect(W.opensProductionForm(cardFace(c).no!.run, c)).toBe(false);
    const heard: string[] = [];
    const off = W.onProductionForm((k) => heard.push(k));
    W.wantProductionForm(c.key);
    off();
    W.wantProductionForm("other");
    expect(heard).toEqual([c.key]);
    expect(W.takeProductionForm(c.key)).toBe(true);
  });
});

describe("one Not now on the production card", () => {
  it("the stack's own Not now is hidden on it, desktop and phone; shown on any other card", () => {
    const { hasOwnLater } = SERVED;
    expect(hasOwnLater(servedCard(PROD_CARD))).toBe(true);
    expect(cardFace(servedCard(PROD_CARD)).extras.filter((b) => /^Not now/.test(b.label)).length).toBe(1);
    expect(hasOwnLater(servedCard(LIVE_CARD))).toBe(false);
    expect(STACK.showsNotNow(STACK.face(PROD_CARD), 3)).toBe(false);
    expect(STACK.showsNotNow(STACK.face(LIVE_CARD), 3)).toBe(true);
    expect(STACK.showsNotNow(STACK.face(LIVE_CARD), 1)).toBe(false);
  });
});

describe("where a project runs: the answer", () => {
  it("the default is ten minutes after the merge", () => {
    expect(W.defaultAnswer("acme/web")).toEqual({ slug: "acme/web", kind: "runs", where: "", ready: "minutes", minutes: 10, version_url: "" });
  });
  it("says what is missing before it goes (desktop and phone alike)", () => {
    const a = W.defaultAnswer("s");
    const cases: Array<[Partial<import("../lib/workOpen").ProductionAnswer>, boolean]> = [
      [{}, true],
      [{ where: "shop.example.com" }, false],
      [{ where: "x", ready: "minutes", minutes: 0 }, true],
      [{ where: "x", ready: "url", version_url: "ftp://x" }, true],
      [{ where: "x", ready: "url", version_url: "https://shop.example.com/version" }, false],
      [{ kind: "nothing" }, false],
    ];
    for (const [over, bad] of cases) {
      const ans = { ...a, ...over };
      expect(!!W.answerProblem(ans)).toBe(bad);
      expect(!!STACK.productionProblem(ans)).toBe(bad);
    }
  });
  it("sends only the fields its kind uses", () => {
    expect(W.answerBody({ ...W.defaultAnswer("s", "nothing") })).toEqual({ slug: "s", kind: "nothing" });
    expect(W.answerBody({ ...W.defaultAnswer("s"), where: " shop ", ready: "github" })).toEqual({ slug: "s", kind: "runs", where: "shop", ready: "github" });
    expect(W.answerBody({ ...W.defaultAnswer("s"), where: "shop" })).toEqual({ slug: "s", kind: "runs", where: "shop", ready: "minutes", minutes: 10 });
  });
  it("Settings reads back what the server stored in the live environment", () => {
    expect(W.storedAnswer("acme/web", undefined)).toBeNull();
    expect(W.storedAnswer("acme/web", { environments: [{ name: "staging" }] })).toBeNull();
    const block = { environments: [{ name: "live", reach: "https://shop.example.com", deploy_minutes: 15, production: "runs", ready: "minutes", version_url: "" }] };
    const a = W.storedAnswer("acme/web", block);
    expect(a).toEqual({ slug: "acme/web", kind: "runs", where: "https://shop.example.com", ready: "minutes", minutes: 15, version_url: "" });
    expect(W.answerLine(a)).toBe("Runs at https://shop.example.com · seen after 15 minutes");
    expect(W.answerLine(W.storedAnswer("x", { environments: [{ name: "live", production: "nothing" }] }))).toBe("Nothing to deploy: merged is done");
    expect(W.answerLine(null)).toBe("Not asked yet: merged is done");
  });
  it("the project's key is the server's: owner/name, lowercased, else the folder's name", () => {
    expect(projectSlug("git@github.com:Acme/Web.git")).toBe("acme/web");
    expect(projectSlug("Acme/Web")).toBe("acme/web");
    expect(projectSlug("/private/var/folders/x/repos/Acme-API")).toBe("acme-api");
    expect(projectSlug("C:\\code\\acme-api\\")).toBe("acme-api");
  });
  it("finds a project's stored answer under its key, or a same-named owner/name entry for a local folder", () => {
    const live = { environments: [{ name: "live", production: "nothing" }] };
    expect(productionEntry({ "acme-api": live }, "/tmp/repos/acme-api")).toEqual({ key: "acme-api", block: live });
    expect(productionEntry({ "Acme/acme-api": live }, "/tmp/repos/acme-api")).toEqual({ key: "Acme/acme-api", block: live });
    expect(productionEntry({ "acme/acme-api": live }, "acme/web")).toBeNull();
    expect(productionEntry(undefined, "/tmp/repos/acme-api")).toBeNull();
  });
});

describe("old work is one folded line", () => {
  const items = [
    item({ id: "a", title: "api-auth", stage: "building", since: 10 }),
    item({ id: "o1", title: "old-one", stage: "building", since: 2, old: true }),
    item({ id: "o2", title: "old-two", stage: "building", since: 1, old: true }),
  ];
  it("is out of the groups and the counts, oldest first, desktop and phone alike", () => {
    expect(W.groupWork(items).flatMap((g) => g.items.map((i) => i.id))).toEqual(["a"]);
    expect(W.oldWork(items).map((i) => i.id)).toEqual(["o2", "o1"]);
    expect(W.openCount({ items })).toBe(1);
    expect(W.oldLine(12)).toBe("12 older, not merged");
    expect(FL.groupWork(items).flatMap((g: { items: Array<{ id: string }> }) => g.items.map((i) => i.id))).toEqual(["a"]);
    expect(FL.oldWork(items).map((i: { id: string }) => i.id)).toEqual(["o2", "o1"]);
    expect(FL.notDoneSummary(items).n).toBe(1);
    expect(FL.oldLine(12)).toBe(W.oldLine(12));
    expect(W.parseWorkOpen({ items: [{ id: "x", stage: "building", old: true }], counts: { old: 1 } })).toMatchObject({ items: [{ old: true }], counts: { old: 1 } });
  });
  it("draws one closed line with no rows until opened", () => {
    const html = renderToStaticMarkup(createElement(OldFold, { items: W.oldWork(items), now: Date.now() }));
    expect(html).toContain("2 older, not merged");
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("old-one");
    expect(html).not.toContain("Set them all aside");
    expect(renderToStaticMarkup(createElement(OldFold, { items: [], now: 0 }))).toBe("");
  });
  it("set-aside work comes back from a quiet fold, Set aside (n), with Reopen (judge 10, newcomer 5)", async () => {
    const { SetAsideFold } = await import("../components/decisions/NotDone");
    // What GET /api/work-open sends: set aside work in `set_aside`, not in items.
    const body = W.parseWorkOpen({
      items: [{ id: "a", title: "api-auth", stage: "building", actions: [] }],
      set_aside: [{ id: "s1", title: "billing-export", stage: "done", line: "Set aside", actions: ["reopen"], set_aside_at: 9 }],
    });
    expect(body.set_aside?.map((i) => i.id)).toEqual(["s1"]);
    expect(W.openCount(body)).toBe(1);
    const aside = body.set_aside![0];
    expect(rowPrimary(aside)).toMatchObject({ action: "reopen", label: "Reopen" });
    expect(rowMenu(aside).map((a) => a.label)).not.toContain("Reopen");
    expect(FL.workPrimary(aside)).toEqual({ action: "reopen", label: "Reopen" });
    expect(FL.workMenu(aside)).toEqual([]);
    expect(FL.setAsideLine(3)).toBe(W.setAsideLine(3));
    expect(W.setAsideLine(3)).toBe("Set aside (3)");
    const html = renderToStaticMarkup(createElement(SetAsideFold, { items: body.set_aside!, now: Date.now() }));
    expect(html).toContain("Set aside (1)");
    expect(html).toContain('aria-expanded="false"');
    expect(html).not.toContain("billing-export");
    expect(renderToStaticMarkup(createElement(SetAsideFold, { items: [], now: 0 }))).toBe("");
    // An older server without the list: none, and no fold.
    expect(W.parseWorkOpen({ items: [] }).set_aside).toEqual([]);
  });
  it("keeps the server's undo only when it is a POST to open work", () => {
    const ok = W.parseSetAsideMany({ ok: true, done: ["o1", "o2"], refused: { o3: "It is running" }, undo: { method: "POST", path: "/api/work-open/reopen", json: { ids: ["o1", "o2"] } } });
    expect(ok).toEqual({ done: ["o1", "o2"], refused: { o3: "It is running" }, undo: { method: "POST", path: "/api/work-open/reopen", json: { ids: ["o1", "o2"] } } });
    expect(W.parseSetAsideMany({ done: [], undo: { method: "POST", path: "/api/settings" } }).undo).toBeNull();
    expect(W.parseSetAsideMany({ done: [], undo: { method: "DELETE", path: "/api/work-open/reopen" } }).undo).toBeNull();
    expect(W.parseSetAsideMany(null)).toEqual({ done: [], refused: {}, undo: null });
  });
});

describe("Send it back only says it went when it went", () => {
  const after = (stage: string, line: string) => W.parseWorkOpen({ items: [{ id: "w1", title: "webhook-retry", stage, line, actions: [] }] }).items[0];
  it("a note its session couldn't take says the server's line, as an error", () => {
    expect(W.sentBackWords("webhook-retry", "", after("you", "Couldn't give your note to it"))).toEqual({ text: "webhook-retry: Couldn't give your note to it", failed: true });
  });
  it("one that went, or an older server without the item, says Sent back", () => {
    expect(W.sentBackWords("webhook-retry", " fix it ", after("building", "Sent back: fix it"))).toEqual({ text: "Sent back to webhook-retry: fix it", failed: false });
    expect(W.sentBackWords("webhook-retry", "", null).failed).toBe(false);
  });
});

describe("a late deploy offers Keep waiting", () => {
  it("is in the row's menu and the phone's sheet when the server offers it, and nowhere else", () => {
    const late = { id: "w9", title: "billing-export", stage: "deploy", actions: ["check_now", "wrong", "keep_waiting", "set_aside", "open"] } as unknown as import("../lib/workOpen").WorkItem;
    const desk = rowMenu(late).map((a) => a.label);
    expect(desk).toEqual(["Check now", "Something's wrong...", "Keep waiting", "Set aside", "Open session"]);
    expect(FL.workMenu(late).map((a: { label: string }) => a.label)).toEqual(desk);
    const plain = { ...late, actions: ["check_now", "wrong", "set_aside", "open"] } as unknown as import("../lib/workOpen").WorkItem;
    expect(rowMenu(plain).map((a) => a.label)).not.toContain("Keep waiting");
    expect(rowPrimary(late)).toBeNull();
  });
});

describe("an answer-only phone gets no work button the gate refuses", () => {
  it("offers only the gate's open-work answers, and sends failed work back through its card", async () => {
    const gate = (await import("../../../backend/web/core/phone_gate.py?raw")).default as string;
    const m = gate.match(/api\/work-open\/\[\^\/\]\+\/\(\?:([a-z_|]+)\)/);
    expect(m).toBeTruthy();
    expect([...FL.WORK_ANSWER_ONLY].sort()).toEqual(m![1].split("|").sort());
    const failed = { id: "w1", title: "webhook-retry", stage: "failed", actions: ["check_now", "works", "wrong", "set_aside", "open"] };
    expect(FL.workPrimary(failed, true)).toEqual({ action: "open_card", label: "Open card" });
    const labels = FL.workMenu(failed, true).map((a: { action: string }) => a.action);
    for (const a of labels) expect(FL.WORK_ANSWER_ONLY).toContain(a);
    expect(labels).toEqual(["works", "set_aside"]); // Open card is its button
    expect(FL.workPrimary(failed, false)).toEqual({ action: "send_back", label: "Send it back" });
  });
});

describe("the project's key is the server's", () => {
  it("Settings reads the key, the answer and the prefill the server returns, as they are", () => {
    const block = { environments: [{ name: "live", production: "runs", reach: "https://acme.example.com", ready: "minutes", deploy_minutes: 15 }] };
    const got = W.parseProjectProduction({ slug: "Acme/Web", production: block, suggest: { production: "https://acme.example.com", from: "its deployment address" } });
    expect(got?.slug).toBe("Acme/Web");
    expect(got?.answer).toMatchObject({ slug: "Acme/Web", kind: "runs", where: "https://acme.example.com", minutes: 15 });
    expect(got?.suggest).toEqual({ where: "https://acme.example.com", from: "its deployment address" });
    expect(W.parseProjectProduction({ slug: "acme-web", production: { kind: "nothing" } })?.answer?.kind).toBe("nothing");
    expect(W.parseProjectProduction({ slug: "acme-web" })?.answer).toBeNull();
    expect(W.parseProjectProduction({})).toBeNull();
  });
  it("reads the body the server sends: key, and production.kind \"\" when not set up", () => {
    const got = W.parseProjectProduction({ key: "acme/web", project: "web", production: { kind: "runs", where: "https://acme.example.com", ready: "github", minutes: 10, version_url: "" }, suggest: { where: "https://acme.example.com", from: "the repository's homepage" } });
    expect(got?.slug).toBe("acme/web");
    expect(got?.answer).toMatchObject({ slug: "acme/web", kind: "runs", ready: "github" });
    expect(got?.suggest).toEqual({ where: "https://acme.example.com", from: "the repository's homepage" });
    expect(W.parseProjectProduction({ key: "acme/web", production: { kind: "" }, suggest: null })?.answer).toBeNull();
  });
});

describe("While you were away counts work checked live as finished", () => {
  const away = {
    id: "a1",
    start: NOW - 3600,
    end: NOW,
    back: true,
    finished: [
      { card: "", session: "billing-export", subject: "billing-export", short: "Landed", glyph: "st-landed", at: NOW - 1000 },
      { card: "c9", session: "docs", subject: "docs", short: "Review it", glyph: "st-review", at: NOW - 900 },
    ],
    stopped: [],
    need: { count: 0, oldest: null },
    running: [],
  };
  it("adds checked-live work; drops a merged session whose work is not done", () => {
    const rows = [merged("deploy", "Waiting for the deploy") as Instance];
    const items = [
      item({ title: "invoice-pdf", stage: "done", line: "Checked live, it works", since: NOW - 500 }),
      item({ title: "old-one", stage: "done", line: "Checked live, it works", since: NOW - 99999 }),
      item({ title: "set-aside", stage: "done", line: "Set aside, not checked live", since: NOW - 400 }),
    ];
    const got = withCheckedLive(away, items, rows);
    expect(got.finished.map((r) => r.session)).toEqual(["docs", "invoice-pdf"]);
    expect(got.finished[1].short).toBe("Checked live, it works");
  });
  it("leaves the numbers alone when nothing changes", () => {
    expect(withCheckedLive(away, [], [])).toBe(away);
  });
  it("drops a card to check about merged work: merged work has no review", () => {
    const rows = [merged("done", "Checked live, it works", { title: "docs" }) as Instance];
    expect(withCheckedLive(away, [], rows).finished.map((r) => r.session)).toEqual(["billing-export"]);
  });
});

describe("no contradictions: merged work never has a review word or card", () => {
  const { decisionCards } = DECISIONS;
  const checkable = { ready_to_check: { card: "c1", since: NOW - 60 } };
  const review = (session: string) =>
    ({ id: "c-" + session, session, title: "Search index", branch: "f/" + session, finished_at: NOW - 120, claims: [], steps: [], diff: { files: 1, added: 2, removed: 1 }, verdict: null }) as never;
  for (const [name, inst] of [
    ["merged", row({ ...checkable, pr_merged: true })],
    ["checking it live", merged("checking", "Checking it live", checkable)],
    ["done", merged("done", "Checked live, it works", checkable)],
    // The server follows it past the merge though the row's pr_merged is
    // not set (the preview's search-index and docs-refresh).
    ["checking it live, pr_merged unset", row({ ...checkable, pr_merged: false, work: { id: "w2", stage: "checking", line: "Checking it live" } })],
    ["done, pr_merged unset", row({ ...checkable, pr_merged: false, work: { id: "w3", stage: "done", line: "Merged" } })],
  ] as Array<[string, Partial<Instance>]>) {
    it(name + ": the row, the tile, the pane state and Select by state never say Ready to review", () => {
      const st = ss(inst);
      expect(st.label).not.toMatch(/review/i);
      expect(st.readyToCheck).toBeFalsy();
      expect(rowStatus(inst, st).state).not.toBe("review");
      const asleep = { ...inst, sleeping: { since: NOW - 10, reason: "idle" } } as Partial<Instance>;
      expect(rowStatus(asleep, ss(asleep)).line || "").not.toMatch(/review/i);
      const t = tileStatus(asleep, ss(asleep), { now: NOW * 1000 });
      expect(t.word + " " + t.sentence + " " + t.tip).not.toMatch(/review/i);
      expect(t.icon).not.toBe("st-review");
      expect(W.pastReview(inst)).toBe(true);
      expect(FL.pastReview(inst)).toBe(true);
    });
  }
  it("one fact decides merged: the work's, not the row's pull request (judge 10, daily 7)", () => {
    // The row's gh says merged, the work says not: the work's word stands,
    // on the desktop and the phone alike.
    const notYet = row({ ...checkable, pr_merged: true, work: { id: "w1", stage: "building", line: "Not merged yet", merged: false } } as Record<string, unknown>);
    expect(W.pastReview(notYet)).toBe(false);
    expect(FL.pastReview(notYet)).toBe(false);
    expect(W.workSays(notYet)).toBeNull();
    expect(FL.workSays(notYet)).toBeNull();
    // Sent back after the merge (stage building): merged, past review, its line shown.
    const sentBack = row({ ...checkable, pr_merged: false, work: { id: "w1", stage: "building", line: "Sent back: 500", merged: true } } as Record<string, unknown>);
    expect(W.pastReview(sentBack)).toBe(true);
    expect(FL.pastReview(sentBack)).toBe(true);
    expect(W.workSays(sentBack)).toEqual({ state: "waiting", line: "Sent back: 500", blocksLanded: true });
    expect(FL.workSays(sentBack)).toEqual(W.workSays(sentBack));
  });
  it("before the merge it still does", () => {
    const inst = row({ ...checkable, work: { id: "w1", stage: "building", line: "Being built" } });
    expect(ss(inst).readyToCheck).toBe(true);
    expect(W.pastReview(inst)).toBe(false);
    expect(FL.pastReview(inst)).toBe(false);
  });
  it("ready for your review, not merged (the server says `you`): the review stays, on the row, the phone and the strip", () => {
    const inst = row({ ...checkable, work: { id: "w1", stage: "you", line: "Ready to review", merged: false } } as Record<string, unknown>);
    expect(W.pastReview(inst)).toBe(false);
    expect(FL.pastReview(inst)).toBe(false);
    expect(W.workSays(inst)).toBeNull();
    expect(FL.workSays(inst)).toBeNull();
    expect(ss(inst).readyToCheck).toBe(true);
    expect(rowStatus(inst, ss(inst)).state).toBe("review");
    const cards = decisionCards({ instances: [{ ...inst, title: "api-auth" } as Instance], reviews: [review("api-auth")] });
    expect(cards.map((c) => c.kind)).toContain("ready_to_check");
    const away = { start: NOW - 9, end: NOW, finished: [{ card: "review:1", session: inst.title, subject: "s", short: "", glyph: "st-review", at: NOW }] };
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    expect(withCheckedLive(away as any, [], [inst as any]).finished).toHaveLength(1);
  });
  it("Needs you's own cards: no review card and no ready for a PR card for merged work", () => {
    const m = { ...merged("deploy", "Waits for the deploy", { title: "search-index", stage: "pushed" }) } as Instance;
    const open = { ...row({ title: "api-auth", stage: "pushed" }) } as Instance;
    const cards = decisionCards({ instances: [m, open], reviews: [review("search-index"), review("api-auth")] });
    expect(cards.filter((c) => c.title === "search-index").map((c) => c.kind)).toEqual([]);
    expect(cards.filter((c) => c.title === "api-auth").map((c) => c.kind).sort()).toEqual(["ready_for_pr", "ready_to_check"]);
  });
});
