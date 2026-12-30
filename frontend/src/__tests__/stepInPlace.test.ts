// A two-step question moves to its next step in place (the owner's first
// update, item 6): after an answer the card shows step 2 where it was — no
// "This changed: see the new one", no highlight left over from step 1, no
// other card jumping on top before the review step is done.
import { describe, expect, it } from "vitest";
import { changedUnder, heldKey } from "../lib/deckHold";
import VIEW from "../components/decisions/DecisionsView.tsx?raw";
import BLOCK from "../components/decisions/AnswerBlock.tsx?raw";

const step1 = { key: "ask:release-notes#1", title: "release-notes", kind: "question", want: "Which sections?" };
const step2 = { key: "ask:release-notes#2", title: "release-notes", kind: "question", want: "Which tone?" };
const other = { key: "ask:worker-api#4", title: "worker-api", kind: "permission", want: "Wants to run a command" };
const none = () => false;

describe("a question's next step stays in place", () => {
  it("the held card follows its session's next step while it is being answered", () => {
    const held = { key: step1.key, title: step1.title, kind: step1.kind, want: step1.want };
    expect(heldKey([other, step2], held, (t) => t === "release-notes")).toBe(step2.key);
  });

  it("and its next step is no change under the hand", () => {
    expect(changedUnder(step1, [other, step2], none, () => "", "", (t) => t === "release-notes")).toBeNull();
  });

  it("another question nobody is stepping through is still a change", () => {
    const held = { key: step1.key, title: step1.title, kind: step1.kind, want: step1.want };
    expect(heldKey([other, step2], held)).toBe("");
    expect(changedUnder(step1, [other, step2], none)?.key).toBe(step2.key);
    expect(changedUnder(step1, [other, step2], none, () => "", "", () => false)?.key).toBe(step2.key);
  });

  it("a session stepping through a question still yields to a permission of its own", () => {
    const perm = { key: "ask:release-notes#3", title: "release-notes", kind: "permission", want: "Wants to run a command" };
    expect(changedUnder(step1, [perm], none, () => "", "", () => true)?.key).toBe(perm.key);
  });

  it("the deck asks the block's flow whether a session is between steps", () => {
    const view = VIEW;
    expect(view).toMatch(/const stepping = \(t: string\) => selectFlows\.active\(t\)/);
    expect(view).toMatch(/heldKey\(natural, held, stepping[,)]/);
    expect(view).toMatch(/changedUnder\([^)]*stepping\)/);
  });

  it("step 2's rows are new rows: no focus or highlight left over from step 1", () => {
    const block = BLOCK;
    expect(block).toMatch(/const stepKey = /);
    expect(block).toMatch(/key=\{stepKey \+ ":" \+ r\.key\}/);
    expect(block).not.toMatch(/<Row key=\{r\.key\}/);
  });
});

import CARD_CSS from "../components/decisions/DecisionCard.css?raw";

describe("a compact card's buttons stay whole in a narrow tile (item 7)", () => {
  const rule = (sel: string) => {
    const i = CARD_CSS.indexOf(sel + " {");
    return i < 0 ? "" : CARD_CSS.slice(i, CARD_CSS.indexOf("}", i));
  };
  it("the row wraps instead of running off the card", () => {
    expect(rule(".dcc-acts")).toMatch(/flex-wrap: wrap/);
  });
  it("a button never shrinks below its words or cuts them", () => {
    const btn = rule(".dcc-acts .btn");
    expect(btn).toMatch(/flex: 0 0 auto/);
    expect(btn).toMatch(/max-width: 100%/);
    expect(btn).not.toMatch(/text-overflow: ellipsis/);
    expect(btn).not.toMatch(/overflow-x: clip/);
    expect(CARD_CSS).not.toMatch(/\.dcc-acts \.btn \{\s*max-width: none;\s*flex: 0 1 auto;/);
  });
});
