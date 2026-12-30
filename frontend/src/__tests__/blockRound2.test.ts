// The answer block, round 2 (the lead's judgment of the early pictures):
// each fact once, one text field, the question as the title, a tick you can
// see, answers in body size and a slim bar that stays one line.
import { describe, expect, it } from "vitest";
import { headWords, metaShown, normAnswer, slimFit, stepTitle } from "../lib/answerBlock";
import BLOCK from "../components/decisions/AnswerBlock.tsx?raw";
import BLOCK_CSS from "../components/decisions/AnswerBlock.css?raw";
import CARD from "../components/decisions/DecisionCard.tsx?raw";
import PHONE from "../../../backend/web/static/mobile-stack.js?raw";

const perm = normAnswer({
  shape: "permission",
  title: "Allow this?",
  what: { command: "uv add redis" },
  why: "Add redis as a dependency",
  where: "acme-api",
  risk: "That adds a new package to the project.",
  answers: [
    { n: 1, key: "1", label: "Yes", says: "Runs this one command.", kind: "yes" },
    { n: 2, key: "2", label: "Yes, and don't ask again for uv add commands in acme-api", says: "", kind: "always" },
    { n: 3, key: "3", label: "No, and tell Claude what to do differently", says: "", kind: "no", field: "why" },
  ],
})!;

const rule = (sel: string) => {
  const i = BLOCK_CSS.indexOf(sel + " {");
  return i < 0 ? "" : BLOCK_CSS.slice(i, BLOCK_CSS.indexOf("}", i));
};

describe("1. each fact once", () => {
  it("the card's headline drops the command the block shows", () => {
    expect(headWords("Wants to run a command: uv add redis", perm)).toBe("Wants to run a command");
    expect(headWords("Wants to run a command: uv add re…", perm)).toBe("Wants to run a command");
    expect(headWords("Wants to run a command: npm test", perm)).toBe("Wants to run a command: npm test");
    expect(headWords("Wants to run a command: uv add redis", null)).toBe("Wants to run a command: uv add redis");
  });

  it("the block's why and risk stand only when the paragraph does not say them", () => {
    const said = "You asked it to add caching. It wants to install redis as a dependency. That adds a new package to the project.";
    expect(metaShown(perm, said)).toEqual({ why: "", risk: "" });
    expect(metaShown(perm, "You asked it to speed up search.")).toEqual({ why: "Add redis as a dependency", risk: "That adds a new package to the project." });
    expect(metaShown(perm, "")).toEqual({ why: "Add redis as a dependency", risk: "That adds a new package to the project." });
    // The card's own wording of the command says the same as the why.
    expect(metaShown(perm, "It wants to install redis. That adds a new package to the project.")).toEqual({ why: "", risk: "" });
    // A why with a fact the paragraph lacks still stands.
    expect(metaShown({ why: "Check that the CSV export keeps quotes", risk: "" }, "It wants to run the tests.").why).toBe("Check that the CSV export keeps quotes");
  });

  it("the card hands the block its paragraph and draws the shorter headline", () => {
    expect(CARD).toMatch(/<h2 className="dc-want">\{block \? headWords\(face\.headline, block\) : face\.headline\}<\/h2>/);
    expect(CARD).toMatch(/said=\{face\.story\}/);
    expect(BLOCK).toMatch(/metaShown\(model, said\)/);
  });

  it("the phone says each fact once too", () => {
    expect(PHONE).toMatch(/function abMetaShown\(/);
    expect(PHONE).toMatch(/abHeadWords\(/);
  });
});

describe("2. a question has one text field", () => {
  it("no second 'tell it instead' field: Chat about this is a row that opens the one field", () => {
    expect(BLOCK).not.toMatch(/Not this — tell it instead/);
    expect(BLOCK).not.toMatch(/ab-instead/);
    expect(BLOCK).toMatch(/placeholder=\{fieldWords\(/);
  });
  it("Chat about this opens the same field: its words go with it, never a bare press", () => {
    expect(BLOCK).toMatch(/return r\.field === "text" \|\| r\.kind === "chat";/);
    expect(BLOCK).toMatch(/if \(opensField\(row\)\) \{/);
  });
  it("the field says what it does; the agent's own label stays as it wrote it", () => {
    expect(BLOCK).toMatch(/"Type your own answer"/);
    expect(BLOCK).toMatch(/" ab-label-field"\)\}>\{r\.label\}/);
  });
});

describe("3. the question is the block's title", () => {
  const two = normAnswer({
    shape: "question",
    title: "Which tone?",
    steps: { at: 2, of: 2, labels: ["Sections", "Tone"], review: false },
    answers: [{ n: 1, key: "1", label: "Plain", says: "", kind: "choice" }],
  })!;
  it("a question in steps: the card's headline says how many, each step's question is the block's; a question alone is the headline (w152)", () => {
    expect(headWords("Which sections?", two)).toBe("Has 2 questions for you");
    const one = normAnswer({ shape: "question", title: "Which database?", answers: [{ n: 1, key: "1", label: "Postgres", says: "", kind: "choice" }] })!;
    expect(headWords("Which database?", one)).toBe("Which database?");
    expect(headWords("Pick one", one)).toBe("Pick one");
  });
  it("a step's question shows even when the card's headline is the first step's", () => {
    expect(stepTitle(two, "Which sections?")).toBe("Which tone?");
    expect(stepTitle(two, "Which tone?")).toBe("Which tone?");
  });
  it("no lone question mark: a question has no mark, the step sits quiet beside it", () => {
    expect(BLOCK).not.toMatch(/isAsk\(model\) \? "!" : "\?"/);
    expect(rule(".ab-step")).toMatch(/color: var\(--muted\)/);
  });
  it("the steps already answered stay readable, with a way back", () => {
    expect(BLOCK).toMatch(/className="ab-past"/);
    expect(BLOCK).toMatch(/act\(\{ type: "prev" \}\)/);
  });
});

describe("4. a ticked box has a tick, and the boxes line up", () => {
  it("a tick, not only a colour", () => {
    expect(rule(".ab-box.is-on::after")).toMatch(/border-width: 0 2px 2px 0/);
  });
  it("every number takes the same width, so the boxes stand in one column", () => {
    expect(rule(".ab-n")).toMatch(/width: 22px/);
    expect(rule(".ab-n")).toMatch(/box-sizing: border-box/);
  });
});

describe("5. answers in body size; the slim bar stays one line", () => {
  it("the block's text is the card's body size", () => {
    expect(rule(".ab")).toMatch(/font-size: var\(--fs-md\)/);
  });
  it("rows that don't fit on the line go under More; none is cut", () => {
    expect(slimFit([60, 200, 220], 300, 50)).toBe(1);
    expect(slimFit([60, 80, 90], 300, 50)).toBe(3);
    expect(slimFit([400], 300, 50)).toBe(1);
    expect(BLOCK).toMatch(/ab-more/);
    expect(rule(".ab-slim .ab-rows")).toMatch(/flex-wrap: nowrap/);
    expect(rule(".ab-slim .ab-label")).toMatch(/white-space: nowrap/);
  });
  it("our own words go first: the slim bar of a permission shows only its mark", () => {
    expect(BLOCK).toMatch(/const shown = slim \? "" : stepTitle\(model, headline\)/);
  });
});
