/** No accidental approval (lib/askGuard and the three places a key answers).
 *
 * Two testers typed a sentence to one session and approved a command in
 * another (`uv add redis`, `git push --force`): the ask pop-up opened by
 * itself, took focus, and their next Space / "y" answered it. Pinned here:
 * a pop-up that opened by itself is not armed, takes no focus and no key;
 * a click, Tab into it or Alt+A arms it; and for ANSWER_GUARD_MS after a
 * card appears or changes nothing answers — in the pop-up, the Decisions
 * deck and the sidebar row's answer strip. */

import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { ANSWER_GUARD_MS, guarded, keysLive, isGoToAsk, askArm, ARM_HINT } = await import("../lib/askGuard");
const { TOP_SETTLE_MS, tooSoon } = await import("../lib/deckHold");
const { openAsk } = await import("../lib/ask");

const T = 1_800_000_000_000;

describe("the guard", () => {
  it("is about half a second, and one number for every card", () => {
    expect(ANSWER_GUARD_MS).toBe(500);
    expect(TOP_SETTLE_MS).toBe(ANSWER_GUARD_MS);
  });
  it("ignores an answer right after the card appeared or changed", () => {
    expect(guarded(T, T)).toBe(true);
    expect(guarded(T, T + ANSWER_GUARD_MS - 1)).toBe(true);
    expect(guarded(T, T + ANSWER_GUARD_MS)).toBe(false);
    expect(tooSoon(T, T + 450)).toBe(true);
  });
  it("a card not shown yet takes nothing", () => {
    expect(guarded(0, T)).toBe(true);
  });
});

describe("armed", () => {
  it("a key answers only an armed card past its guard", () => {
    expect(keysLive(false, T, T + 60_000)).toBe(false); // by itself: never, however long
    expect(keysLive(true, T, T + 100)).toBe(false);
    expect(keysLive(true, T, T + ANSWER_GUARD_MS)).toBe(true);
  });
  it("Alt+A goes to the ask, by the physical key (Option+A types å on a Mac)", () => {
    const k = (o: object) => ({ key: "a", code: "KeyA", altKey: true, ctrlKey: false, metaKey: false, ...o });
    expect(isGoToAsk(k({}))).toBe(true);
    expect(isGoToAsk(k({ key: "å" }))).toBe(true);
    expect(isGoToAsk(k({ altKey: false }))).toBe(false);
    expect(isGoToAsk(k({ ctrlKey: true }))).toBe(false);
    expect(isGoToAsk(k({ code: "KeyY", key: "y" }))).toBe(false);
  });
  it("opened by hand (Reply, the bell, a toast) is armed", () => {
    askArm.set(false);
    openAsk("api-auth");
    expect(askArm.get()).toBe(true);
  });
  it("the hint says how", () => {
    expect(ARM_HINT).toMatch(/Click here or press Alt\+A/);
  });
});

describe("the pop-up (AskDialog)", () => {
  const ask = code("components/dialogs/AskDialog.tsx");
  it("never opens by itself: an ask you can't see is the corner card (SPEC §6.6.1, T-179)", () => {
    expect(ask).not.toContain("askArm.set(false)");
    expect(ask).not.toContain('openDialogFor("ask", item.title)');
    expect(ask).not.toContain("askSuppressed(");
    expect(code("App.tsx")).toContain("<CornerCard />");
  });
  it("takes no focus while not armed", () => {
    expect(ask).toContain("keepFocus={!armed}");
    expect(ask).toContain("if (armed && d?.parsed) primaryBtn.current?.focus(");
    expect(ask).toContain("if (armed && !isDialog) setTimeout(() => field.current?.focus(");
    // No focus call that does not ask `armed` first, the select field aside
    // (it opens on a click or a key of an armed card).
    expect(ask).not.toMatch(/if \(d\?\.parsed\) primaryBtn\.current\?\.focus/);
  });
  it("takes no key while not armed, and none inside the guard", () => {
    expect(ask).toContain("if (!armedRef.current) return;");
    // Inside the guard (lib/deckHold `pressVerdict`): not taken, never held;
    // the card's buttons dim, and say so when it had just changed.
    expect(ask.match(/if \(!pastGuard\(\)\) return;/g)?.length).toBe(2);
    expect(ask).toContain('signChange(document.getElementById("ask-dialog"), showing.current);');
  });
  it("a click inside the guard is refused too; a click on the card arms it", () => {
    expect(ask).toMatch(/const mayAnswer = \(e\?: \{ detail\?: number \}\): boolean => \{\s*if \(!\(armedRef\.current \|\| !e \|\| e\.detail !== 0\)\) return false;\s*return pastGuard\(\);/);
    expect(ask).toMatch(/onPointerDownCapture=\{\(e\) => \{\s*askArm\.set\(true\);/);
    expect(ask).toContain("onFocusCapture={() => askArm.set(true)}");
  });
  it("says how to answer by key while not armed", () => {
    expect(ask).toMatch(/\{!armed && \(\s*<div className="ask-arm"/);
  });
});

describe("the sidebar row's digits", () => {
  it("go through the guard, and so does a click (one clock in `pick`)", () => {
    const strip = code("components/AnswerStrip.tsx");
    expect(strip).toMatch(/const keyPick = \(key: string\) => \{\s*if \(retired\) return false;\s*return pick\(key\);/);
    expect(strip).toMatch(/if \(pressVerdict\(showing\.current\) !== "take"\) \{\s*signChange\(root\.current, showing\.current\);\s*return false;/);
    expect(strip).toContain("useImperativeHandle(ref, () => ({ answerKey: keyPick }));");
    expect(strip).toContain("onPick={pick}");
  });
});

describe("Alt+A goes to the corner card, and opens no pop-up (SPEC §14.2, round 8)", () => {
  it("with no corner card it puts no Yes under the keyboard: it only arms a pop-up already up", async () => {
    const { code } = await import("./sourceText");
    const dlg = code("components/dialogs/AskDialog.tsx");
    expect(dlg).toContain('if (!isGoToAsk(e) || useUi.getState().openDialog !== "ask" || askArm.get()) return;');
    expect(dlg).not.toContain("openAsk(");
    expect(dlg).not.toContain("firstAsk");
    // The corner card keeps the key.
    expect(code("components/decisions/CornerCard.tsx")).toContain("if (!isGoToAsk(e) || useUi.getState().openDialog || off) return;");
  });
});
