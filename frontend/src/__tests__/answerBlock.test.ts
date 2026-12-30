/** The one answer block (w138, components/decisions/AnswerBlock): the
 * terminal's own answers, every one, with what each allows; a permission and
 * a question told apart at a glance; in place in Needs you and as a slim
 * line in a tile; the phone draws the same model. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { headWords } from "../lib/answerBlock";
import { describe, expect, it, vi } from "vitest";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });

const { AnswerBlock } = await import("../components/decisions/AnswerBlock");
const { normAnswer, stepWords, sentWords, rowOfKey, diffTone, isAsk, normChange, whereWords, titleShown, alsoWords } = await import("../lib/answerBlock");
const { reconcileDeck } = await import("../components/decisions/kinds/served");
const { cardFace } = await import("../lib/cardFace");
const { DecisionCard } = await import("../components/decisions/DecisionCard");

/** The server's model of claude2_bash (tests/unit/test_answer_block.py). */
const PERMISSION = {
  shape: "permission",
  title: "Allow this?",
  what: { command: "uv add redis" },
  why: "Add redis as a dependency",
  where: "acme-api",
  risk: "That adds a new package to the project.",
  steps: null,
  multi: false,
  button: null,
  review: [],
  reply: false,
  answers: [
    { n: "1", key: "1", keys: ["1"], label: "Yes", says: "Runs this one command.", kind: "yes", field: null, checked: null },
    {
      n: "2",
      key: "2",
      keys: ["2"],
      label: "Yes, and don't ask again for uv add commands in /home/dev/acme-api",
      says: "From now on, it runs “uv add” commands in acme-api without asking.",
      kind: "always",
      field: null,
      checked: null,
    },
    { n: "3", key: "3", keys: ["3"], label: "No, and tell Claude what to do differently", says: "It does not run it. Say what to do instead, or leave the box empty.", kind: "no", field: "why", checked: null },
  ],
};

const TWO_STEPS = {
  shape: "question",
  title: "Which toppings do you want?",
  what: {},
  why: "",
  where: "acme-web",
  risk: "",
  steps: { at: 2, of: 2, labels: ["Color", "Toppings"], review: false },
  multi: true,
  button: "Submit",
  review: [],
  reply: false,
  answers: [
    { n: "1", key: "1", keys: ["1"], label: "Cheese", says: "", kind: "choice", field: null, checked: true },
    { n: "2", key: "2", keys: ["2"], label: "Olives", says: "", kind: "choice", field: null, checked: false },
    { n: "4", key: "4", keys: ["4"], label: "Type something else", says: "", kind: "text", field: "text", checked: false },
    { n: "5", key: "5", keys: ["5"], label: "Chat about this", says: "It stops asking and talks it over with you.", kind: "chat", field: null, checked: null },
  ],
};

const html = (model: unknown, size: "full" | "slim" = "full") => renderToStaticMarkup(createElement(AnswerBlock, { title: "billing-export", model: normAnswer(model)!, size }));

describe("the model, read from the server", () => {
  it("keeps every answer, its number, its full words and what it allows", () => {
    const m = normAnswer(PERMISSION)!;
    expect(m.answers.map((a) => [a.n, a.label, a.kind, a.field])).toEqual([
      ["1", "Yes", "yes", null],
      ["2", "Yes, and don't ask again for uv add commands in /home/dev/acme-api", "always", null],
      ["3", "No, and tell Claude what to do differently", "no", "why"],
    ]);
    expect(rowOfKey(m, "2")?.says).toBe("From now on, it runs “uv add” commands in acme-api without asking.");
    expect(isAsk(m)).toBe(true);
  });
  it("is null for anything that is not one", () => {
    expect(normAnswer(null)).toBeNull();
    expect(normAnswer({ shape: "menu" })).toBeNull();
  });
  it("says 1 of 2 on a question's steps, nothing on one step or the review", () => {
    expect(stepWords(normAnswer({ ...TWO_STEPS, steps: { at: 1, of: 2, labels: [], review: false } })!)).toBe("1 of 2");
    expect(stepWords(normAnswer({ ...TWO_STEPS, steps: null })!)).toBe("");
    expect(stepWords(normAnswer({ ...TWO_STEPS, steps: { at: 2, of: 2, labels: [], review: true } })!)).toBe("");
  });
  it("says where it runs for a command, where it works for an edit or a plan, nothing for a question", () => {
    const at = (shape: string) => whereWords(normAnswer({ ...PERMISSION, shape })!);
    expect(at("permission")).toBe("Runs in acme-api");
    expect(at("edit")).toBe("In acme-api");
    expect(at("plan")).toBe("In acme-api");
    expect(at("question")).toBe("");
    expect(at("trust")).toBe("");
  });
  it("never says its title twice: a card whose headline is the question shows it once", () => {
    const q = normAnswer(TWO_STEPS)!;
    expect(titleShown(q, "Which toppings do you want?")).toBe("");
    expect(titleShown(q, "which toppings do you want")).toBe("");
    expect(titleShown(q, "Wants to run a command: uv add redis")).toBe("Which toppings do you want?");
    expect(titleShown(normAnswer(PERMISSION)!, "Wants to run a command: uv add redis")).toBe("Allow this?");
  });
  it("shows an answer as sent at once, with the words that went with it", () => {
    expect(sentWords({ n: "3", label: "No" }, "use the existing queue")).toBe("Sent: 3. No — “use the existing queue”");
    expect(sentWords({ n: "1", label: "Yes" })).toBe("Sent: 1. Yes");
  });
  it("reads a pending change and colours its lines", () => {
    const ch = normChange({ path: "a.py", created: false, hunks: [{ old_start: 1, old_lines: 1, new_start: 1, new_lines: 1, lines: ["-a", "+b", " c"] }], more_lines: 0 })!;
    expect(ch.hunks[0].lines.map(diffTone)).toEqual(["del", "add", "same"]);
    expect(normChange(null)).toBeNull();
  });
});

describe("a permission: Allow this?, the command, all three answers", () => {
  const h = html(PERMISSION);
  it("asks to do something, in amber, with the exact command, where it runs and the risk", () => {
    expect(h).toContain('class="ab ab-ask ab-permission"');
    expect(h).toContain("Allow this?");
    expect(h).toContain("uv add redis</pre>");
    expect(h).toContain("It says why: Add redis as a dependency.");
    expect(h).toContain("Runs in acme-api");
    expect(h).toContain("That adds a new package to the project.");
  });
  it("lists every answer with its number, its full words and what it allows; nothing behind ⋯", () => {
    for (const a of PERMISSION.answers) {
      expect(h).toContain('data-key="' + a.n + '"');
      expect(h).toContain(a.label.replace(/'/g, "&#x27;"));
      expect(h).toContain(a.says.replace(/'/g, "&#x27;"));
    }
    expect(h).not.toContain("dc-more-btn");
    expect(h).not.toContain("Choose…");
  });
  it("has the box to say why right under No", () => {
    expect(h).toMatch(/ab-row-no[\s\S]*<textarea[^>]*placeholder="What it should do instead \(optional\)"/);
  });
  it("has what it said before one press away", () => {
    expect(h).toContain("What it said before it asked");
  });
  it("in a tile: one slim line of numbered answers, no second copy of the text", () => {
    const s = html(PERMISSION, "slim");
    expect(s).toContain("ab-slim");
    for (const a of PERMISSION.answers) expect(s).toContain('data-key="' + a.n + '"');
    expect(s).not.toContain("<pre");
    expect(s).not.toContain("<textarea");
    expect(s.replace(/<[^>]+>/g, " ")).not.toContain("Runs this one command.");
    expect(s).not.toContain("What it said before it asked");
  });
  it("in a tile, a question's slim line does not say the question again (its terminal does)", () => {
    const s = html({ ...TWO_STEPS, steps: null, multi: false }, "slim");
    expect(s).toContain('data-key="1"');
    expect(s).not.toContain("Which toppings do you want?</span>");
    expect(s).not.toContain('class="ab-head"');
  });
});

describe("a question: its words, 1 of 2, boxes, a field in place", () => {
  const h = html(TWO_STEPS);
  it("looks like a question, not a permission", () => {
    expect(h).toContain('class="ab ab-q ab-question"');
    expect(h).toContain("Which toppings do you want?");
    expect(h).not.toContain("Allow this?");
  });
  it("says its step, ticks its boxes and offers Type something else and the way back", () => {
    expect(h).toContain("2 of 2");
    expect(h).toMatch(/aria-pressed="true"[^>]*>[\s\S]*?Cheese/);
    expect(h).toMatch(/aria-pressed="false"[^>]*>[\s\S]*?Olives/);
    expect(h).toContain("Type something else");
    expect(h).toContain("Submit");
    // One text field: "Chat about this" is a row that opens it, no second box.
    expect(h).not.toContain("Not this — tell it instead");
    expect(h).toContain("Chat about this");
  });
  it("never says a chip that says nothing", () => {
    for (const filler of [">Question<", "Hotkey", "Answer here, or put it off"]) expect(h).not.toContain(filler);
  });
});

describe("a plan: the whole plan in its own box, the frame not cut", () => {
  it("the plan text has a class of its own, never the frame's", () => {
    const h = html({ ...PERMISSION, shape: "plan", title: "Start on this plan?", what: { plan: "# Limits\n\n1. Add it" }, why: "", risk: "" });
    expect(h).toContain('class="ab ab-ask ab-plan"');
    expect(h).toContain('<div class="ab-plan-text"><div class="plan-body">');
    // The plan's Markdown is drawn, never printed (the live run, w152).
    expect(h).toMatch(/class="plan-h plan-h1"[^>]*>(<span>)?Limits/);
    expect(h).not.toContain("# Limits");
    expect(h).toMatch(/class="plan-li"/);
    expect(h.match(/class="ab-plan"/g) || []).toHaveLength(0);
  });
});

describe("a question in words and an unread prompt", () => {
  it("a question in words: its question and a box to answer", () => {
    const h = html({ ...PERMISSION, shape: "text", title: "Which port?", what: {}, why: "", risk: "", answers: [], reply: true });
    expect(h).toContain("Which port?");
    expect(h).toContain('placeholder="Your answer"');
    expect(h).toContain(">Send</button>");
  });
  it("an unread prompt: the live terminal, never go to the session", () => {
    const h = html({ ...PERMISSION, shape: "unread", answers: [] });
    expect(h).toContain("dc-live");
    expect(h).not.toMatch(/go to the session/i);
  });
});

describe("Needs you and the tile draw the block for an ask card", () => {
  const sc = {
    id: "c-perm",
    kind: "permission",
    glyph: "k-permission",
    band: "blocked",
    ref: "session:billing-export",
    session: { title: "billing-export", agent: "claude" },
    subject: "billing-export",
    since: 100,
    headline: "Wants to run a command: uv add redis",
    short: "Wants to run a command",
    look_at: { text: "uv add redis", kind: "command" },
    folds: [],
    yes: { label: "Sure, just once", effect: "Runs this one command", op: "yes", outward: false, careful: false },
    no: { label: "No thanks…", effect: "Answers No and tells it why", op: "no", note_required: true },
    extras: [],
    answer: PERMISSION,
  } as unknown as ServerCard;
  const [card] = reconcileDeck([], [sc]);
  const face = cardFace(card, "friendly", null);
  it("the face carries the server's model", () => {
    expect(face.answer?.shape).toBe("permission");
  });
  it("the question is said once: the block's title, its step beside it; the card's headline leaves it to the block", () => {
    const m = normAnswer(TWO_STEPS)!;
    const h = renderToStaticMarkup(createElement(AnswerBlock, { title: "w", model: m, headline: "Which toppings do you want?" }));
    expect(h.replace(/<[^>]+>/g, " ").split("Which toppings do you want?").length - 1).toBe(1);
    expect(h).toContain("2 of 2");
    expect(headWords("Which toppings do you want?", m)).toBe("Has 2 questions for you");
  });
  it("the full card shows the block in place of the pair and the look-at box", () => {
    const h = renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "full", onPress: () => {} }));
    expect(h).toContain("ab ab-ask ab-permission");
    expect(h).not.toContain("dc-actions");
    expect(h).not.toContain("dc-look-label");
  });
  it("the tile's card is the slim line", () => {
    const h = renderToStaticMarkup(createElement(DecisionCard, { card, face, size: "compact", onPress: () => {} }));
    expect(h).toContain("dcc-box-answer");
    expect(h).toContain("ab-slim");
  });
});

describe("the corner pop-up: a short prompt is answered there, a long one opens Needs you", () => {
  it("answers a short permission or a one-step question in place", async () => {
    const { cornerBlock } = await import("../components/decisions/CornerCard");
    expect(cornerBlock({ answer: PERMISSION })?.shape).toBe("permission");
    const q = { ...TWO_STEPS, steps: null, multi: false };
    expect(cornerBlock({ answer: q })?.shape).toBe("question");
    const words = { ...PERMISSION, shape: "text", title: "Which port?", what: {}, answers: [], reply: true };
    expect(cornerBlock({ answer: words })?.shape).toBe("text");
    expect(cornerBlock({ answer: { ...words, title: "w ".repeat(200) } })).toBeNull();
  });
  it("sends an edit, a plan, steps, boxes, a long command or long answers to Needs you", async () => {
    const { cornerBlock } = await import("../components/decisions/CornerCard");
    expect(cornerBlock({ answer: { ...PERMISSION, shape: "edit", what: { file: "a.py" } } })).toBeNull();
    expect(cornerBlock({ answer: { ...PERMISSION, shape: "plan", what: { plan: "x" } } })).toBeNull();
    expect(cornerBlock({ answer: TWO_STEPS })).toBeNull();
    expect(cornerBlock({ answer: { ...PERMISSION, what: { command: "x".repeat(200) } } })).toBeNull();
    const long = { ...PERMISSION, answers: [...PERMISSION.answers, { ...PERMISSION.answers[0], n: "4", key: "4", label: "y".repeat(120) }] };
    expect(cornerBlock({ answer: long })).toBeNull();
    expect(cornerBlock({ answer: { ...PERMISSION, shape: "unread", answers: [] } })).toBeNull();
    expect(cornerBlock({ answer: null })).toBeNull();
  });
  it("a slim answer says what it allows on hover", () => {
    expect(html(PERMISSION, "slim")).toContain('title="Runs this one command."');
  });
});

describe("the bell's and the to-do rows' strip answer with the block, never a window", () => {
  it("a question in words gets its words and a box to answer, in place", async () => {
    const { wordsModel } = await import("../components/AnswerStrip");
    const m = wordsModel("Which port should the preview use?");
    expect([m.shape, m.title, m.reply]).toEqual(["text", "Which port should the preview use?", true]);
    const h = renderToStaticMarkup(createElement(AnswerBlock, { title: "w", model: m }));
    expect(h).toContain("Which port should the preview use?");
    expect(h).toContain('placeholder="Your answer"');
  });
  it("a parsed prompt is the block (slim when one press answers it, whole for steps or boxes)", async () => {
    const src = (await import("./sourceText")).code("components/AnswerStrip.tsx");
    expect(src).toContain('<AnswerBlock title={title} model={block} size={full ? "full" : "slim"} />');
    expect(src).toContain('<AnswerBlock title={title} model={wordsModel(question)} size="full" />');
  });
});

describe("the same permission from several sessions: answered once for all, naming them", () => {
  const ALSO = { ...PERMISSION, also: [{ title: "worker-api", id: "c2" }, { title: "worker-ui", id: "c3" }] };
  it("the model keeps the others, and the button names them", () => {
    const m = normAnswer(ALSO)!;
    expect(m.also).toEqual([{ title: "worker-api", id: "c2" }, { title: "worker-ui", id: "c3" }]);
    expect(alsoWords(m, "billing-export")).toEqual({ label: "Yes in all 3", says: "Runs it once in each: billing-export, worker-api and worker-ui." });
    expect(alsoWords(normAnswer(PERMISSION)!, "billing-export")).toBeNull();
  });
  it("the block shows it under the answers; the slim line does not", () => {
    expect(html(ALSO)).toContain("Yes in all 3");
    expect(html(ALSO)).toContain("Runs it once in each: billing-export, worker-api and worker-ui.");
    expect(html(ALSO, "slim")).not.toContain("Yes in all 3");
  });
});

describe("the ask window is gone: every Reply opens the card in Needs you, where the block answers", () => {
  it("openAsk opens Needs you on the session's card, never a window", async () => {
    const { useUi } = await import("../state/store");
    const { openAsk } = await import("../lib/ask");
    const seen: unknown[] = [];
    const real = useUi.getState().openDecisions;
    useUi.setState({ openDecisions: ((o?: unknown) => void seen.push(o)) as typeof real });
    try {
      openAsk("theme-toggle");
    } finally {
      useUi.setState({ openDecisions: real });
    }
    expect(seen).toEqual([{ target: "theme-toggle" }]);
    expect(useUi.getState().openDialog).not.toBe("ask");
  });
});
