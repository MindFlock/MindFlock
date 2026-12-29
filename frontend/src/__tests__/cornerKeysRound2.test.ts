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

const { cornerPair, cornerNoAtPrompt, cornerQuestion, cornerBlock, yesKey } = await import("../components/decisions/CornerCard");
const { digitOf, keyVerdict, KEY_CAREFUL_LINE, KEY_OUTWARD_LINE, normAnswer } = await import("../lib/answerBlock");
const { NO_KEY, SHIFT_Y } = await import("../lib/outwardKeys");

const cases = (JSON.parse(raw) as { cases: { card: ServerCard }[] }).cases.map((c) => c.card);
// The server's real permission card (built by decisions.build from a real
// prompt): "Wants to run a command: npm test …", Allow once / Don't allow….
const real = cases.find((c) => c.kind === "permission" && c.yes?.label === "Allow once" && /npm test/.test(c.headline))!;

describe("the corner answers a plain permission with Yes and No", () => {
  it("the server's real card is a pair, though its No takes an optional why", () => {
    expect(real).toBeTruthy();
    expect(real.no?.note_required).toBe(true);
    const q = cornerQuestion(real.headline);
    expect(cornerPair(real, q.fits)).toBe(true);
    expect(cornerNoAtPrompt(real)?.kind).toBe("no");
  });

  it("in every voice the server speaks: the default's 'Sure, just this once' and 'No thanks…' too", () => {
    const perms = cases.filter((c) => c.kind === "permission" && /npm test/.test(c.headline));
    expect(perms.length).toBeGreaterThan(2);
    for (const c of perms) expect(cornerPair(c, cornerQuestion(c.headline).fits)).toBe(true);
  });

  it("its No is answered at the prompt with no why, never sent to Needs you for one", () => {
    expect(CORNER).toMatch(/const atPrompt = op === "no" && no\?\.note_required \? cornerNoAtPrompt\(card\) : null;/);
    expect(CORNER).toMatch(/answerFresh\(title, atPrompt\.key, d, at\)/);
  });

  it("the pair comes first: the block is for what is not a plain pair", () => {
    expect(CORNER).toMatch(/const pair = cornerPair\(card, q\.fits\);\s*const block = pair \? null : cornerBlock\(card\);/);
    expect(cornerBlock(real)).not.toBeNull(); // it would be a block, but the pair wins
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
    expect(CORNER).toMatch(/size="slim"/);
    expect(BLOCK).toMatch(/if \(!active \|\| size === "slim"\) return;/);
  });

  it("a tile: its block takes no keys at all (the terminal is the agent's own)", () => {
    expect(TILE).toMatch(/<AnswerBlock title=\{title\} model=\{model\} active=\{false\} \/>/);
  });
});
