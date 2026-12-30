/** Needs you, tune-up 1.35: every card tells you enough to decide, and
 * questions are answered there.
 *
 *  - the server's paragraph (`story`, backend core.decisions_story) is the
 *    card's body on every reader: the served copy's, or the web card the
 *    stack matched to it;
 *  - a card to check tucks what changed and its checks under Details, shut,
 *    with one line;
 *  - a question is answered in its card (QuestionBlock); a dialog MindFlock
 *    could not read shows the session's own terminal there (LiveTerm). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";
import type { DecisionCard } from "../lib/decisions";
import type { Dialog } from "../api/types";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { reconcileDeck, servedCard } = await import("../components/decisions/kinds/served");
const { cardFace, servedStory } = await import("../lib/cardFace");
const { DecisionCard: DecisionCardFace, reviewLine } = await import("../components/decisions/DecisionCard");
const { enterAct, UNREAD_LINE } = await import("../components/decisions/QuestionBlock");

const STORY =
  "It is exporting invoices as CSV with a background job, and wants to add redis as a dependency for it. Before asking, it said: I need redis for the job queue. That adds a new package to the project.";

function server(over: Partial<ServerCard> = {}): ServerCard {
  return {
    id: "c1",
    kind: "permission",
    glyph: "k-permission",
    band: "blocked",
    session: { title: "billing-export", agent: "claude" },
    subject: "billing-export",
    since: 1,
    headline: "Wants to run a command: uv add redis",
    short: "Wants to run a command",
    ref: "session:billing-export",
    yes: { label: "Sure, just once", effect: "Runs this one command", op: "yes" },
    no: { label: "No thanks…", effect: "Answers No and tells it why", op: "no", note_required: true },
    story: STORY,
    story_from: "reply",
    ...over,
  };
}

function webCard(over: Partial<DecisionCard> = {}): DecisionCard {
  return {
    key: "ask:billing-export#1",
    kind: "permission",
    title: "billing-export",
    device: "",
    chip: { label: "Asks", tone: "attention" },
    want: "Wants to run a command",
    reason: "",
    prep: { command: "uv add redis", question: "Bash command — Add redis as a dependency. Do you want to proceed?" },
    approve: { label: "Yes", op: { op: "answer", key: "1" }, why: "Press 1" },
    reject: { label: "No", op: { op: "answer", key: "3" }, why: "Press 3" },
    steer: { label: "Tell it", op: null, why: "", placeholder: "" },
    hasDiff: false,
    since: 1,
    ...over,
  } as DecisionCard;
}

describe("the paragraph is the card's body", () => {
  it("the stack's web card takes the server's paragraph", () => {
    const [w] = reconcileDeck([webCard()], [server()]);
    expect(w.story).toBe(STORY);
    expect(w.storyFrom).toBe("reply");
  });
  it("a served copy carries it too", () => {
    const c = servedCard(server({ kind: "device_takes", session: null, ref: "card:c1" }));
    expect(c.story).toBe(STORY);
  });
  it("the face takes the served card's paragraph first, else the card's", () => {
    const face = cardFace(webCard({ story: "old" }), "friendly", { outward: false, careful: false, outwardOps: [], served: server() });
    expect(face.story).toBe(STORY);
    expect(servedStory({ ...face, story: undefined }, { story: "own" }, null).story).toBe("own");
    expect(servedStory({ ...face, story: undefined }, {}, null).story).toBeUndefined();
  });
  it("drawn whole under the headline; the prompt's own words are not said twice", () => {
    const card = reconcileDeck([webCard()], [server()])[0];
    const face = cardFace(card, "friendly", { outward: false, careful: false, outwardOps: [], served: server() });
    const html = renderToStaticMarkup(createElement(DecisionCardFace, { card, face, size: "full", onPress: () => {} }));
    expect(html).toContain('class="dc-story" data-from="reply"');
    expect(html).toContain("Before asking, it said: I need redis for the job queue.");
    expect(html).not.toContain('class="dc-question"');
    // The command itself stays on the card, whole.
    expect(html).toContain("dc-command");
  });
  it("an older server (no paragraph): the card reads as before", () => {
    const card = webCard();
    const face = cardFace(card, "friendly");
    const html = renderToStaticMarkup(createElement(DecisionCardFace, { card, face, size: "full", onPress: () => {} }));
    expect(html).not.toContain("dc-story");
    expect(html).toContain('class="dc-question"');
  });
  it("text a person decides on is never clamped", () => {
    const css = code("components/decisions/Decisions.css");
    const want = /\.dc-card \.dc-want \{([^}]*)\}/.exec(css)?.[1] || "";
    expect(want).not.toMatch(/line-clamp/);
    expect(css).toMatch(/\.dc-card \.dc-story \{[^}]*font-size: var\(--fs-md\);/);
    const reason = /\.dc-reason \{([^}]*)\}/.exec(css)?.[1] || "";
    expect(reason).not.toMatch(/line-clamp/);
  });
});

describe("a card to check: what changed under Details, shut, with one line", () => {
  it("says how many files changed and how its checks went", () => {
    const rv = { files: [{ path: "a" }], diff: { files: 6, added: 1, removed: 0 }, checks: [{ name: "tests", passed: true }, { name: "lint", passed: true }] } as never;
    expect(reviewLine(rv)).toBe("6 files changed, checks: all 2 passed");
    expect(reviewLine({ files: [], checks: [] } as never)).toBe("");
    expect(reviewLine({ files: [{ path: "a" }], checks: [] } as never)).toBe("1 file changed");
    // Claims nobody checked are said in plain view, by name (uncheckedLine),
    // never as a count in the shut line (w152).
    expect(reviewLine({ files: [{ path: "a" }], checks: [{ name: "x" }, { name: "y" }] } as never)).toBe("1 file changed");
  });
  it("the review block opens only from Details (or D on its first file)", () => {
    const src = code("components/decisions/DecisionCard.tsx");
    expect(src).toContain("const tucked = !!face.review && !face.review.checks?.some((c) => c.passed === false);");
    expect(src).toContain("const moreOpen = more || f.details || !!file;");
    expect(src).toMatch(/\{moreOpen && \(\s*<div className="dc-more-body">\s*<ReviewBlock/);
  });
});

describe("questions are answered in Needs you, whole", () => {
  const sel = (over: Partial<Dialog> = {}): Dialog =>
    ({ kind: "select", parsed: true, id: "d", question: "Which?", options: [{ key: "1", label: "A", kind: "option" }], ...over }) as Dialog;
  it("Enter is Next on a multiple choice, Submit on the review, nothing on a single choice", () => {
    expect(enterAct(sel({ multi: true }))).toEqual({ type: "next" });
    expect(enterAct(sel({ review: [{ question: "Which?", answer: "A" }], options: [{ key: "1", label: "Submit answers", kind: "yes" }, { key: "2", label: "Cancel", kind: "no" }] } as never))).toEqual({ type: "pick", key: "1" });
    expect(enterAct(sel())).toBeNull();
  });
  it("a choice card draws the question in place; a dialog it could not read, the terminal", () => {
    const src = code("components/decisions/DecisionCard.tsx");
    expect(src).toContain("const inlineQ = here && card.kind === \"choice\" && !gaveUp;");
    expect(src).toContain("<QuestionBlock title={card.title} cardKey={card.key}");
    expect(src).toContain("<LiveTerm title={card.title} />");
    expect(UNREAD_LINE).toBe("MindFlock could not turn this one into buttons; answer it here.");
    // The live terminal is the session's own, usable.
    const q = code("components/decisions/QuestionBlock.tsx");
    expect(q).toContain('useWsTerm(host, "/api/instances/" + encodeURIComponent(title) + "/terminal", true, true)');
  });
  it("the stack hands a choice's keys to it first, past the same guard", () => {
    const src = code("components/decisions/DecisionsView.tsx");
    expect(src).toMatch(/inlineQuestionLive\(top\.title\)[\s\S]{0,200}pressVerdict\(topChange\.current\) !== "take"[\s\S]{0,200}inlineQuestionKey\(top\.title, e\)/);
  });
  it("a prompt it could not read is marked so on the web card and the served copy", () => {
    expect(servedCard(server({ unreadable: true, yes: null, no: null, kind: "choice", choice: { options: [{ key: "1", label: "A", op: "pick_1" }] } } as never)).unread).toBe(true);
    expect(code("lib/decisions.ts")).toMatch(/steer: \{ label: TELL, op: null, why, placeholder: "" \},\s*unread: true,/);
  });
});

describe("finished work nobody committed has a card (walk F7)", () => {
  it("the server's card is drawn from its copy, with Commit it and what it does", () => {
    const fin = server({
      id: "f1",
      kind: "finished",
      glyph: "k-review",
      band: "to_check",
      headline: "Export invoices as CSV: 3 files changed, not committed yet",
      short: "Finished, not committed",
      yes: { label: "Commit it", effect: "Commits its 3 files on feat/billing-export; nothing is pushed", op: "yes" },
      no: { label: "Not yet…", effect: "The agent gets your why", op: "no", note_required: true },
      story: "",
    });
    const deck = reconcileDeck([], [fin]);
    expect(deck).toHaveLength(1);
    const face = cardFace(deck[0], "friendly", { outward: false, careful: false, outwardOps: [], served: fin });
    expect(face.yes?.label).toBe("Commit it");
    expect(face.yes?.effect).toBe("Commits its 3 files on feat/billing-export; nothing is pushed");
    const html = renderToStaticMarkup(createElement(DecisionCardFace, { card: deck[0], face, size: "full", onPress: () => {} }));
    expect(html).toContain("3 files changed, not committed yet");
  });
  it("a commit on this computer is a plain Y: the copy takes its own server card's flags, not its label", async () => {
    const { serverKeysFor } = await import("../lib/outwardKeys");
    const fin = server({ id: "f2", kind: "finished", band: "to_check", ref: "session:worker-api", session: { title: "worker-api", agent: "claude" },
      yes: { label: "Commit it", effect: "Commits its 3 files; nothing is pushed", op: "yes", outward: false, careful: false },
      no: { label: "Not yet…", effect: "The agent gets your why", op: "no", note_required: true } });
    const [copy] = reconcileDeck([], [fin]);
    const keys = serverKeysFor(copy, [fin]);
    expect(keys?.outward).toBe(false);
    const face = cardFace(copy, "friendly", keys);
    expect(face.yes?.outward).toBe(false);
    expect(face.yes?.key).toBe("Y");
  });
});

describe("a check's line is never cut (walk F12)", () => {
  it("the card's check lines wrap; no ellipsis on what a person decides from", () => {
    const css = code("components/decisions/DecisionCard.css");
    const detail = /\.dcr-check-detail \{([^}]*)\}/.exec(css)?.[1] || "";
    expect(detail).not.toMatch(/text-overflow|white-space: nowrap/);
    const row = /\.dcr-check \{([^}]*)\}/.exec(css)?.[1] || "";
    // The proof sits under its check, beside the mark, both wrapping.
    expect(row).toMatch(/display: grid;/);
    expect(detail).toMatch(/grid-column: 2;/);
  });
  it("the Next line under the card says the next card whole (\"does it look right?\" was cut)", () => {
    const css = code("components/decisions/Decisions.css");
    for (const sel of ["\\.dc-next", "\\.dc-next-text"])
      for (const m of css.matchAll(new RegExp("(?:^|\\n)" + sel + " \\{([^}]*)\\}", "g"))) expect(m[1]).not.toMatch(/text-overflow|white-space: nowrap/);
  });
  it("the tile's card says its headline and its line whole (\"does it loo…\" in a tile)", () => {
    const css = code("components/decisions/DecisionCard.css");
    for (const sel of ["\\.dcc-hl", "\\.dcc-look", "\\.dcc-look-exact \\.dcc-look-text"]) {
      const rules = [...css.matchAll(new RegExp("(?:^|\\n)" + sel + " \\{([^}]*)\\}", "g"))];
      expect(rules.length).toBeGreaterThan(0);
      for (const m of rules) expect(m[1]).not.toMatch(/text-overflow|white-space: nowrap/);
    }
  });
});
