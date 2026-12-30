/** A card says one thing about each of its buttons (judge 3, D1, the
 * blocker): the Yes button, Details, the ask pop-up, the corner card, the
 * tile and the phone all say the same effect for the same press.
 *
 * fixtures/oneEffect.json holds the server's cards, built by its real
 * builders (tests/unit/test_one_effect.py keeps it): a card to check at
 * every "how far it goes" setting, with its own check passed and failed, in
 * every word set; a permission with and without a command; a question; a
 * failed stop; a paused route; a scheduled run that failed. Here the
 * desktop builds its own card for each (lib/decisions), its face with the
 * server's card beside it (lib/cardFace), and draws it everywhere it is
 * drawn. Then, for the same card, every unserved face in every presence:
 * Details lists exactly the buttons drawn, under their own words, and no
 * button or line is called "Approve" or "Reject". */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Dialog, Instance, OutboxWaiting } from "../api/types";
import type { ReviewCard } from "../components/todo/review/types";
import type { ServerCard } from "../lib/oneList";
import raw from "./fixtures/oneEffect.json?raw";
import STACK_JS from "../../../backend/web/static/mobile-stack.js?raw";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
const LIST = { current: null as unknown };
vi.mock("../lib/oneList", async (orig) => ({ ...((await orig()) as object), useOneList: () => LIST.current, useOneCount: () => LIST.current }));
vi.mock("../lib/ask", async (orig) => ({ ...((await orig()) as object), useAskPopup: () => true }));

const { decisionCards, withPresence } = await import("../lib/decisions");
const { cardFace } = await import("../lib/cardFace");
const { serverKeysFor } = await import("../lib/outwardKeys");
const { DecisionCard, detailButtons, answerShown } = await import("../components/decisions/DecisionCard");
const { CornerCard, cornerPair, cornerBlock, cornerQuestion, CORNER_ANSWER } = await import("../components/decisions/CornerCard");
const { pairWords } = await import("../components/AnswerStrip");
/** The phone's stack (mobile-stack.js hands its module over). */
const phone = ((src: string) => {
  const module = { exports: {} as unknown };
  new Function("module", src)(module);
  return module.exports;
})(STACK_JS) as {
  face(c: unknown, answerOnly: boolean): { yes: { label: string; effect: string } | null; no: { label: string; effect: string } | null };
};

type WordSet = "plain" | "friendly" | "casual";
interface Case {
  case: "review" | "permission" | "question" | "failed_stop" | "paused" | "scheduled_failure";
  words: WordSet;
  far?: string;
  failed?: boolean;
  command?: string;
  dialog?: Dialog;
  question?: string;
  waiting?: OutboxWaiting;
  card: ServerCard;
}
const fixture = JSON.parse(raw) as { now: number; cases: Case[] };
const NOW = fixture.now;

const inst = (title: string, extra: Partial<Instance> = {}) =>
  ({ title, program: "claude", provider: "claude", status: "running", started: true, stage: "agent", activity: "idle", activity_since: NOW - 300, diff_stat: { files: 2, additions: 48, deletions: 3 }, workspace_missing: false, last_turn: null, branch: "feat/" + title, ...extra }) as Instance;
const step = (id: string, kind: string, title: string, state: string) => ({ id, kind, title, state, actor: "agent" });

/** The desktop's own card for the server's case, from the same facts. */
function webCard(c: Case) {
  let cards;
  switch (c.case) {
    case "review": {
      const rv = {
        id: "c_rn",
        session: "release-notes",
        title: "Draft 1.4 release notes",
        branch: "feat/release-notes",
        base: "main",
        finished_at: NOW - 120,
        claims: [{ text: "The notes build", evidence: { result: c.failed ? "fail" : "pass" } }],
        steps: [],
        diff: { files: 1, added: 2, removed: 1 },
        verdict: null,
      } as unknown as ReviewCard;
      cards = decisionCards({ instances: [inst("release-notes", c.far ? ({ autopilot: { depth: c.far } } as Partial<Instance>) : {})], reviews: [rv] });
      break;
    }
    case "permission":
      cards = decisionCards({
        instances: [inst("api-auth", { activity: "clarify", asking: { kind: "dialog", text: null, ts: NOW - 120, dialog_id: "d1", parsed: true, source: null } } as Partial<Instance>)],
        dialogs: { "api-auth": c.dialog! },
      });
      break;
    case "question":
      cards = decisionCards({ instances: [inst("search-index", { asking: { kind: "question", text: c.question!, ts: NOW - 600, dialog_id: null, parsed: false, source: null } } as Partial<Instance>)] });
      break;
    case "failed_stop":
      cards = decisionCards({
        instances: [inst("flaky-ci", { flight: { id: "f1", plan_name: "Fix and ship", cursor: 1, total: 3, state: "halted", reason: "the tests failed", step: step("s2", "check", "Run the tests", "failed") } } as unknown as Partial<Instance>)],
      });
      break;
    case "paused":
      cards = decisionCards({
        instances: [inst("flaky-ci", { flight: { id: "f1", plan_name: "Fix and ship", cursor: 2, total: 3, state: "paused", reason: "halt point", step: step("s3", "ship", "Push", "pending") } } as unknown as Partial<Instance>)],
      });
      break;
    case "scheduled_failure":
      cards = decisionCards({ instances: [], waiting: [c.waiting!] });
      break;
  }
  if (cards.length !== 1) throw new Error(c.case + ": " + cards.map((x) => x.kind).join(", "));
  return cards[0];
}

const unescape = (s: string) =>
  s
    .replace(/<!-- -->/g, "")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&amp;/g, "&");
const all = (html: string, re: RegExp) => [...html.matchAll(re)].map((m) => m.slice(1).map(unescape));

/** The big card's buttons and its Details, as drawn. */
function drawn(card: ReturnType<typeof webCard>, face: ReturnType<typeof cardFace>) {
  const html = renderToStaticMarkup(createElement(DecisionCard, { card, face, details: true, onPress: () => {} }));
  // The quiet buttons (a failed stop's Run it again) say theirs in a title.
  const quiet = all(html, /class="[^"]*dc-quiet"(?: disabled="")? title="([^"]*)"[^>]*>(.*?)(?:<kbd>.*?<\/kbd>)?<\/button>/g).map(([effect, label]) => [label, effect]);
  return {
    html,
    buttons: [...quiet, ...all(html, /<span class="dc-btn-label">(.*?)<\/span>.*?<span class="dc-btn-effect">(.*?)<\/span>/g)],
    details: all(html, /<div class="dc-fact-btn"><dt>(.*?)<\/dt><dd>(.*?)<\/dd><\/div>/g),
  };
}
function tile(card: ReturnType<typeof webCard>, face: ReturnType<typeof cardFace>): string {
  const html = renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "compact", onPress: () => {} }));
  return unescape(/<span class="dcc-eff" aria-hidden="true">(.*?)<\/span>/.exec(html)?.[1] || "");
}
function corner(c: ServerCard): string {
  LIST.current = { count: 1, counts: {}, groups: [], head: "", parts: "", cards: [c] };
  return renderToStaticMarkup(createElement(CornerCard));
}

const name = (c: Case) => [c.case, c.words, c.far ?? "", c.failed ? "failed" : "", c.command ?? ""].filter(Boolean).join(" · ");

describe("every surface says the server's effect for the same press", () => {
  it.each(fixture.cases.map((c) => [name(c), c] as const))("%s", (_n, c) => {
    const card = webCard(c);
    const served = c.card;
    const face = cardFace(card, c.words, serverKeysFor(card, [served]));
    const yes = served.yes!;
    const no = served.no;

    // The face the desktop draws from.
    expect(face.yes?.effect).toBe(yes.effect);
    if (no) expect(face.no?.effect).toBe(no.effect);

    const d = drawn(card, face);
    const block = answerShown(card, face);
    if (block) {
      // An ask draws the one answer block (w138), the server's model: every
      // answer the terminal offers with what it allows, the same in Details
      // and as the tile's slim line.
      const text = unescape(d.html);
      for (const a of (served as { answer: { answers: Array<{ label: string; says: string }> } }).answer.answers) {
        expect(text).toContain(a.label);
        if (a.says) expect(text).toContain(a.says);
      }
      expect(d.details).toEqual(block.answers.map((a) => [a.n + ". " + a.label, a.says || "—"]));
      // A tile draws the slim line, but not a question in words: its
      // terminal takes the typing.
      const t = renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "compact", onPress: () => {} }));
      if (answerShown(card, face, true)) expect(t).toContain("ab-slim");
      else expect(t).not.toContain("ab-slim");
    } else {
      // The big card's two buttons, and Details: the same words and lines.
      expect(d.buttons).toContainEqual([face.yes!.label, yes.effect]);
      if (no) expect(d.buttons).toContainEqual([face.no!.label, no.effect]);
      expect(d.details).toEqual(d.buttons);

      // The tile's line under its two buttons.
      expect(tile(card, face).split(" · ")[0]).toBe(face.yes!.label.replace(/…$/, "") + " → " + yes.effect);
    }

    // The phone draws the server's card itself.
    const f = phone.face(served, false);
    expect(f.yes?.effect).toBe(yes.effect);
    if (no) expect(f.no?.effect).toBe(no.effect);

    // The corner card: only asks that wait on you go there. It answers in
    // place only a plain, safe pair (cornerPair, 1.35) and then says the
    // server's effect on each; else it offers Answer (the card in Needs
    // you, where the effect is said) and never a Yes or No of its own.
    if (served.band === "blocked") {
      const h = unescape(corner(served));
      // A plain pair first (round 2: a plain permission is Yes and No in
      // the corner), else a short prompt's block, else Answer.
      const block = cornerPair(served, cornerQuestion(served.headline).fits) ? null : cornerBlock(served);
      if (!block && cornerPair(served, cornerQuestion(served.headline).fits)) {
        expect(h).toContain('title="' + yes.effect + '"');
        if (no) expect(h).toContain('title="' + no.effect + '"');
      } else if (block) {
        // A short prompt (w138): the answer block's slim line, the answers
        // that fit with what they allow on hover, the rest under More, and
        // no pair of its own.
        if (block.answers.length) expect(h).toContain(block.answers[0].label);
        expect(h).not.toContain(">" + CORNER_ANSWER + "</button>");
      } else {
        expect(h).toContain(">" + CORNER_ANSWER + "</button>");
        expect(h).not.toContain(">" + yes.label + "</button>");
        if (no) expect(h).not.toContain(">" + no.label + "</button>");
      }
      // A plain pair from the same server card says the same effects.
      const plain = { ...served, answer: undefined, kind: "device_takes", yes: { ...yes, outward: false, careful: false }, no: no ? { ...no, note_required: false } : null } as ServerCard;
      if (no && cornerPair(plain, true)) {
        const p = unescape(corner(plain));
        expect(p).toContain('title="' + yes.effect + '"');
        expect(p).toContain('title="' + no.effect + '"');
      }
    }

    // The ask pop-up of a prompt (the bell's and the Thread's two buttons).
    if (c.dialog) {
      const p = pairWords(c.dialog, c.words);
      expect([p.yes, p.yesDoes]).toEqual([face.yes!.label, yes.effect]);
      expect([p.no, p.noDoes]).toEqual([face.no!.label, no!.effect]);
    }

    // And the words on the buttons are the server's, in the same set.
    expect(face.yes!.label.startsWith(yes.label)).toBe(true);
    if (no) expect(face.no!.label).toBe(no.label);
  });
});

describe("the corner card's Yes and No say the server's effect", () => {
  it("at least one fixture ask is a plain pair the corner answers in place", () => {
    const plainPairs = fixture.cases.filter((c) => {
      const s = c.card;
      if (s.band !== "blocked" || !s.yes || !s.no) return false;
      const plain = { ...s, kind: "device_takes", yes: { ...s.yes, outward: false, careful: false }, no: { ...s.no, note_required: false } } as ServerCard;
      return cornerPair(plain, true);
    });
    expect(plainPairs.length).toBeGreaterThan(0);
  });
});

describe("Details lists the buttons drawn, never a second reading of the card", () => {
  const presences = ["up", "down", "closed", "gone"] as const;
  it.each(fixture.cases.flatMap((c) => presences.map((p) => [name(c) + " · " + p, c, p] as const)))("%s", (_n, c, presence) => {
    const own = webCard(c);
    const card = presence === "up" ? own : withPresence(own, presence, { repo: "acme-api", repoPath: "/src/acme-api", provider: "claude", branch: "feat/x", state: presence === "gone" ? "deleted" : "offline", revive: "Restart" });
    for (const server of [null, serverKeysFor(card, [c.card])]) {
      const face = cardFace(card, c.words, server);
      const d = drawn(card, face);
      const block = answerShown(card, face);
      expect(d.details).toEqual(detailButtons(face, block).map((b) => [b.label, b.effect || "—"]));
      if (!face.rows.length && !block) expect(d.details).toEqual(d.buttons);
      // "Approve" and "Reject" are no names a person sees (D1).
      const text = unescape(d.html.replace(/<[^>]+>/g, " "));
      expect(text).not.toMatch(/\b(Approve|Reject)\b/);
    }
  });
});

describe("no card has two buttons with the same words (judge 3, D5 and N6)", () => {
  /** The skip under every card (J on the desktop, the phone's own). */
  const SKIP = "Not now";
  const norm = (w: string) => w.trim().replace(/…$/, "").trim().toLowerCase();
  const wordsOf = (f: ReturnType<typeof cardFace>) =>
    [SKIP, ...[f.yes, f.no, ...f.quiet, ...f.extras].filter((b): b is NonNullable<typeof b> => !!b).map((b) => b.label), ...f.rows.map((r) => r.label)].map(norm);
  // The kinds of their own (T-165), as cardKindsExtra.test builds them.
  const extra = [
    inst("api", { budget: { cost: 5.2, base: 5, limit: 5, expires: null, locked: true } } as unknown as Partial<Instance>),
    inst("api", { redzone: { zones: 1, breaches: 0, last_block_ts: NOW, guard: "guarded", mode: "green", scope_requests: [{ path: "src/db.py", ts: NOW - 5, reason: "" }] } } as unknown as Partial<Instance>),
    inst("api", { behind: 2, shared_branch: true } as unknown as Partial<Instance>),
    inst("api", { merge_state: { number: 42, url: "https://github.com/acme/api/pull/42", state: "unstable", mergeable: true, checks: "failed", can_merge: false, blockers: [] } } as unknown as Partial<Instance>),
  ].map((i) => decisionCards({ instances: [i] })[0]);
  const cards = [...fixture.cases.map((c) => [name(c), webCard(c), c.card] as const), ...extra.map((c) => [c.kind, c, null] as const)];

  it.each(cards)("%s", (_n, card, served) => {
    expect(card).toBeTruthy();
    for (const set of ["plain", "friendly", "casual"] as const)
      for (const presence of ["up", "down", "gone"] as const) {
        const c = presence === "up" ? card : withPresence(card, presence, { repo: "acme-api", repoPath: "/src/acme-api", provider: "claude", branch: "feat/x", state: "offline", revive: "Restart" });
        for (const server of [null, served ? serverKeysFor(c, [served]) : null]) {
          const words = wordsOf(cardFace(c, set, server));
          expect(words.length, words.join(" · ")).toBe(new Set(words).size);
        }
      }
  });
});
