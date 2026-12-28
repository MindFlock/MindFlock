/** The one corner stack (first-time judge, finding 7): one column at the
 * bottom right in a fixed order (what waits for you, then warnings, then
 * undo and news), one showing (an Undo gets one more; judge 6 newcomer 3), never over a card, its Not now line,
 * a list row's buttons or a dialog; an Undo stays up its full time. */

import { describe, expect, it } from "vitest";
import { CORNER_KEEP_CLEAR, CORNER_MAX, CORNER_ORDER, TOP_ROOM, cornerFoot, cornerPlan, type CornerWant } from "../lib/cornerStack";
import STACK_CSS from "../components/corner/CornerStack.css?raw";
import STACK from "../components/corner/CornerStack.tsx?raw";
import APP from "../App.tsx?raw";
import TOAST from "../components/ui/Toast.tsx?raw";

// A 1440 × 900 window; the stack's foot rests 48 px up, 12 px from the right.
const v = { vw: 1440, vh: 900, right: 12, base: 48, gap: 8, taken: 0 };
const want = (id: CornerWant["id"], h: number, w = 340): CornerWant => ({ id, h, w });
const box = (left: number, top: number, right: number, bottom: number) => ({ left, top, right, bottom });

describe("the order and the one place (an Undo gets one more)", () => {
  it("nearest the corner first: the connection, memory, a long command, the toasts, the welcome card; one shows", () => {
    expect(CORNER_ORDER).toEqual(["connection", "memory", "long-command", "toasts", "welcome"]);
    // Judge 6 newcomer 3: never more than one thing over the panes.
    expect(CORNER_MAX).toBe(1);
    const p = cornerPlan([want("welcome", 120), want("toasts", 56), want("memory", 200)], [], v);
    expect(p.shown).toEqual(["memory"]);
    expect(p.bottom).toBe(48);
    // With nothing ahead of them, the toasts take the place before the welcome card.
    expect(cornerPlan([want("welcome", 120), want("toasts", 56)], [], v).shown).toEqual(["toasts"]);
  });
  it("an Undo always gets a place, beside a warning", () => {
    const p = cornerPlan([want("welcome", 120), { ...want("toasts", 56), undo: true }, want("memory", 200)], [], v);
    expect(p.shown).toEqual(["memory", "toasts"]);
  });
  it("the corner card takes the one place: only an Undo joins it, above it", () => {
    const corner = box(1048, 640, 1428, 852); // the corner card, bottom right
    expect(cornerPlan([want("memory", 200), want("toasts", 56)], [corner], { ...v, taken: 1 }).shown).toEqual([]);
    const p = cornerPlan([want("memory", 200), { ...want("toasts", 56), undo: true }], [corner], { ...v, taken: 1 });
    expect(p.shown).toEqual(["toasts"]);
    expect(p.bottom).toBe(900 - 640 + 8);
  });
  it("a panel with nothing to say wants no room", () => {
    expect(cornerPlan([want("memory", 0), want("toasts", 56)], [], v).shown).toEqual(["toasts"]);
  });
});

describe("never over what you act on", () => {
  it("over a card's Not now line at 1024 × 768: the warning waits, a toast that fits below goes", () => {
    const small = { ...v, vw: 1024, vh: 768 };
    const card = box(557, 170, 990, 535);
    const notNow = box(557, 545, 650, 570);
    // 225 px of memory warning fits neither under Not now nor above the card.
    expect(cornerFoot(225, 330, [card, notNow], small)).toBeNull();
    const p = cornerPlan([want("memory", 225, 330), want("toasts", 56)], [card, notNow], small);
    expect(p.shown).toEqual(["toasts"]);
    expect(p.bottom).toBe(48);
  });
  it("a row's buttons in the corner: the column rises clear of them", () => {
    const rowButtons = box(1300, 800, 1420, 830);
    const p = cornerPlan([want("toasts", 56)], [rowButtons], v);
    expect(p.bottom).toBe(900 - 800 + 8);
  });
  it("never under the two top bars", () => {
    const tall = box(1000, TOP_ROOM + 10, 1430, 860);
    expect(cornerFoot(100, 340, [tall], v)).toBeNull();
  });
  it("keeps clear of every card, the Not now line and Routes' row buttons", () => {
    for (const s of [".corner-card", ".dc-card", ".dcc", "#dc-later", ".rl-acts", ".re-row-more", "[data-corner-clear]"]) expect(CORNER_KEEP_CLEAR).toContain(s);
  });
  it("an error that stays: the confirmations sit above it with a gap, never under it (judge 3, D8)", () => {
    // "Open PR failed" at the stack's foot, 340 px wide, 70 px tall.
    expect(CORNER_KEEP_CLEAR).toContain("#cs-errors .cs-error");
    const error = box(1440 - 12 - 320, 900 - 48 - 70, 1440 - 12, 900 - 48);
    const p = cornerPlan([want("toasts", 120)], [error], v);
    expect(p.shown).toEqual(["toasts"]);
    expect(p.bottom).toBe(48 + 70 + 8);
    // The column's foot is over the error's top: no overlap.
    expect(900 - p.bottom).toBeLessThanOrEqual(error.top);
  });
  it("sits under the dialog layer (800), so a dialog is never covered", () => {
    const z = Number(/\.corner-stack \{[^}]*z-index: (\d+);/.exec(STACK_CSS)![1]);
    expect(z).toBeLessThan(800);
  });
});

describe("one stack in the app", () => {
  it("App draws the connection, memory, long command, toasts and welcome card in it, nowhere else", () => {
    expect(APP).toMatch(/<CornerStack\s+slots=\{\{\s+connection: <ConnBanner \/>,\s+memory: <MemoryNotice \/>,\s+"long-command": <LongCommandNotice \/>,\s+toasts: <ToastStack inCorner \/>,\s+welcome: <WelcomeTour \/>,/);
    expect(APP).not.toContain('<div id="machine-notices">');
    expect(APP.split("<WelcomeTour />").length - 1).toBe(1);
  });
  it("a waiting toast holds its timer, so an Undo stays up its full time once it shows", () => {
    expect(TOAST).toContain("const onScreen = useCornerShown();");
    expect(TOAST).toContain("const held = useRef({ pointer: false, focus: false, wait: !onScreen });");
    expect(TOAST).toContain('hold("wait", !onScreen);');
    expect(TOAST).toContain("if (!held.current.wait) start();");
  });
});

describe("the stack keeps up with a card that changes", () => {
  it("is placed at once when a card is replaced, and on every frame while one moves", () => {
    // tests/e2e/round8 test_the_nudge_never_covers_a_cards_yes_or_no_on_needs_you
    // is the behaviour: J brought a taller card under a standing toast.
    expect(STACK).toContain("if (now) flushSync(place);");
    expect(STACK).toContain("flushSync(place);\n      if (performance.now() < movingUntil) soon();");
    expect(STACK).toContain('document.addEventListener("animationstart", moves, true);');
  });
  it("a change inside a card counts, and a waiting panel is measured as wide as it shows", () => {
    // The nudge came and went four times a second over docs-refresh's Yes: it
    // waited in a column of no width, measured 0 px wide and "fitted".
    expect(STACK).toContain("inCard(m.target) ||");
    const waiting = STACK_CSS.match(/\.corner-slot\[data-waiting\] \{([^}]*)\}/)![1];
    expect(waiting).toContain("width: max-content;");
    expect(waiting).toContain("max-width: calc(100vw - 2 * var(--s3));");
  });
});
