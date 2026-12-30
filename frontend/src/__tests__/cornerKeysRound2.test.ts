// The corner and the keys, round 2 (item 6, and the corner's pair):
// - a plain permission is answered in the corner with Yes and No; its No's
//   why is optional (answered at the prompt with none);
// - a push, an rm or a deploy still opens the card;
// - number keys follow the same rule as Y, in the corner, a tile and the
//   stack: a push takes Shift, an rm or a deploy no key at all;
// - Later sits on the head's line.
import { describe, expect, it, vi } from "vitest";
import raw from "./fixtures/oneEffect.json?raw";
import CORNER from "../components/decisions/CornerCard.tsx?raw";
import VIEW from "../components/decisions/DecisionsView.tsx?raw";
import BLOCK from "../components/decisions/AnswerBlock.tsx?raw";
import TILE from "../components/decisions/TileAnswer.tsx?raw";
import type { ServerCard } from "../lib/oneList";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {} });
vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})), instApi: vi.fn(async () => ({})), ApiError: class extends Error {} }));

const { cornerPair, plainPair, cornerNoAtPrompt, cornerQuestion, cornerBlock, yesKey } = await import("../components/decisions/CornerCard");
const { digitOf, keyVerdict, KEY_CAREFUL_LINE, KEY_OUTWARD_LINE, normAnswer } = await import("../lib/answerBlock");
const { NO_KEY, SHIFT_Y } = await import("../lib/outwardKeys");

const cases = (JSON.parse(raw) as { cases: { card: ServerCard }[] }).cases.map((c) => c.card);
// The server's real permission card (built by decisions.build from a real
// prompt): "Wants to run a command: npm test …", Allow once / Don't allow….
const real = cases.find((c) => c.kind === "permission" && c.yes?.label === "Allow once" && /npm test/.test(c.headline))!;

// Owner's laptop, update 2: the corner's buttons said "No thanks…" and
// "Sure, just this once" where the card on Needs you shows the prompt's own
// answers ("1. Yes", "3. No, and tell Claude what to do differently"): one
// wording for the same answer in both places. A card with the prompt's own
// answers shows them in the corner too, numbered as on Needs you.
describe("the corner answers a permission in the words Needs you shows", () => {
  it("the server's real card shows the prompt's answers, not the pair", () => {
    expect(real).toBeTruthy();
    expect(cornerPair(real, cornerQuestion(real.headline).fits)).toBe(false);
    const block = cornerBlock(real)!;
    expect(block.answers.map((a) => a.label)).toEqual(normAnswer(real.answer)!.answers.map((a) => a.label));
    expect(cornerNoAtPrompt(real)?.kind).toBe("no");
  });

  it("in every voice the server speaks: never 'Sure, just this once' or 'No thanks…' over the prompt's own answers", () => {
    const perms = cases.filter((c) => c.kind === "permission" && /npm test/.test(c.headline));
    expect(perms.length).toBeGreaterThan(2);
    for (const c of perms) {
      expect(cornerPair(c, cornerQuestion(c.headline).fits)).toBe(false);
      expect(cornerBlock(c)).not.toBeNull();
    }
  });

  it("Y and N still answer it from the corner, as the pair did: Y its Yes, N the prompt's No with no why", () => {
    expect(plainPair(real, cornerQuestion(real.headline).fits)).toBe(true);
    expect(CORNER).toMatch(/const keysPair = !!block && plainPair\(card, q\.fits\);/);
    expect(CORNER).toMatch(/if \(block && e\.key !== "Escape" && !\(keysPair && \/\^\[yn\]\$\/i\.test\(e\.key\)\)\) return;/);
    expect(CORNER).toMatch(/cornerKey\(e, pair \|\| keysPair \? card : /);
  });

  it("a card without the prompt's answers keeps its own pair", () => {
    const bare = { ...real, answer: undefined } as ServerCard;
    expect(cornerPair(bare, true)).toBe(false); // its No needs a why, asked on Needs you
    const plain = { ...bare, no: { ...real.no!, note_required: false } } as ServerCard;
    expect(cornerPair(plain, true)).toBe(true);
  });

  it("its No is answered at the prompt with no why, never sent to Needs you for one", () => {
    expect(CORNER).toMatch(/const atPrompt = op === "no" && no\?\.note_required \? cornerNoAtPrompt\(card\) : null;/);
    expect(CORNER).toMatch(/answerFresh\(title, atPrompt\.key, d, at\)/);
  });

  it("the prompt's own answers come first: the pair is for a card without them", () => {
    expect(CORNER).toMatch(/const pair = cornerPair\(card, q\.fits\);\s*const block = pair \? null : cornerBlock\(card\);/);
    expect(CORNER).toMatch(/return !ownAnswers\(card\) && plainPair\(card, fits\);/);
  });

  it("a push, an rm, a deploy or an edit still opens the card", () => {
    const push = { ...real, yes: { ...real.yes!, outward: true } } as ServerCard;
    const rm = { ...real, yes: { ...real.yes!, careful: true } } as ServerCard;
    const edit = { ...real, answer: { ...(real.answer as object), shape: "edit" } } as ServerCard;
    for (const c of [push, rm, edit]) expect(cornerPair(c, true)).toBe(false);
    expect(cornerNoAtPrompt(edit)).toBeNull();
  });

  it("another kind's No that needs its why still goes to Needs you", () => {
    const plan = cases.find((c) => c.no?.note_required && c.kind !== "permission" && c.yes && !c.yes.outward && !c.yes.careful && c.kind !== "plan" && c.kind !== "choice");
    if (plan) expect(cornerPair(plan, true)).toBe(false);
  });

  it("Later sits on the head's line", () => {
    const head = CORNER.slice(CORNER.indexOf('<div className="corner-head">'), CORNER.indexOf("</div>", CORNER.indexOf('<div className="corner-head">')));
    expect(head).toContain("corner-later-text");
    const buttons = CORNER.slice(CORNER.indexOf('<div className="corner-buttons">'));
    expect(buttons.slice(0, buttons.indexOf("</div>"))).not.toContain("corner-later-text");
  });
});

describe("number keys follow the rule of Y: corner, tile and stack", () => {
  const m = (care: "" | "outward" | "careful") => normAnswer({ shape: "permission", title: "Allow this?", what: { command: "x" }, care, answers: [] })!;
  const yes = { kind: "yes" };
  const always = { kind: "always" };
  const no = { kind: "no" };

  it("the block: a plain Yes takes its number; a push takes Shift; an rm or a deploy no key", () => {
    expect(keyVerdict(m(""), yes, false)).toBe("press");
    expect(keyVerdict(m("outward"), yes, false)).toEqual({ line: KEY_OUTWARD_LINE });
    expect(keyVerdict(m("outward"), yes, true)).toBe("press");
    expect(keyVerdict(m("outward"), always, false)).toEqual({ line: KEY_OUTWARD_LINE });
    expect(keyVerdict(m("careful"), yes, true)).toEqual({ line: KEY_CAREFUL_LINE });
    expect(keyVerdict(m("careful"), always, true)).toEqual({ line: KEY_CAREFUL_LINE });
    // No is never held: refusing is always one key.
    expect(keyVerdict(m("careful"), no, false)).toBe("press");
    expect(normAnswer({ shape: "permission", title: "t", care: "nonsense", answers: [] })!.care).toBe("");
  });

  it("Shift with a number still names the number", () => {
    expect(digitOf({ key: "!", code: "Digit1", shiftKey: true })).toBe("1");
    expect(digitOf({ key: "2", code: "Digit2", shiftKey: false })).toBe("2");
    expect(digitOf({ key: "y", code: "KeyY", shiftKey: false })).toBe("y");
  });

  it("the stack: the block hears Shift+number, and its keys ask the verdict", () => {
    expect(VIEW).toMatch(/inlineQuestionLive\(top\.title\) && \(\/\^\[1-9\]\$\/\.test\(digitOf\(e\)\)/);
    expect(BLOCK).toMatch(/const row = rowOfKey\(modelRef\.current, digitOf\(e\)\);/);
    expect(BLOCK).toMatch(/const v = keyVerdict\(modelRef\.current, row, e\.shiftKey\);/);
  });

  it("the corner: Y follows the server's flags (a push Shift+Y, an rm or a deploy no key); its slim block takes no number keys", () => {
    expect(yesKey({ ...real, yes: { ...real.yes!, outward: true } } as ServerCard)).toBe(SHIFT_Y);
    expect(yesKey({ ...real, yes: { ...real.yes!, careful: true } } as ServerCard)).toBe(NO_KEY);
    expect(yesKey(real)).toBe("Y");
    expect(CORNER).toMatch(/\? "stack" : "slim"/);
    expect(BLOCK).toMatch(/if \(!active \|\| size !== "full"\) return;/);
  });

  it("a tile: its block takes no keys at all (the terminal is the agent's own)", () => {
    expect(TILE).toMatch(/<AnswerBlock title=\{title\} model=\{model\} active=\{false\} \/>/);
  });
});
