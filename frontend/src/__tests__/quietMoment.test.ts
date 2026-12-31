/** Nothing pops up by itself while the person types, and news (What moved,
 * a feature tip) never in their first minutes (first-time judge, finding 7:
 * What moved came 30–60 s in, over the work). */

import { describe, expect, it } from "vitest";
import { ACT_QUIET_MS, AT_LOAD_MS, FIRST_MINUTES_MS, TYPING_QUIET_MS, isTypingTarget, movedMomentWhy, notQuietWhy, toastUp } from "../lib/quietMoment";
import { movedMayOpen } from "../lib/whatMoved";
import { QUIET_AFTER_LOAD_MS, TYPING_QUIET_MS as TIP_TYPING } from "../lib/featureTips";
import MOVED_SRC from "../components/onboarding/WhatMoved.tsx?raw";
import NEWS_SRC from "../components/whatsNew/WhatsNew.tsx?raw";
import TIPS_SRC from "../components/tips/FeatureTips.tsx?raw";

const t0 = 1_000_000;

describe("the one rule", () => {
  it("typing (a key in the last 8 s) holds everything", () => {
    expect(TYPING_QUIET_MS).toBe(8_000);
    expect(notQuietWhy({ now: t0 + 10 * 60_000, loadedAt: t0, lastTypedAt: t0 + 10 * 60_000 - 2_000 }, false)).toBe("typing");
    expect(notQuietWhy({ now: t0 + 10 * 60_000, loadedAt: t0, lastTypedAt: t0 + 10 * 60_000 - 9_000 }, false)).toBe("");
  });
  it("news also waits out the first three minutes; other pop-ups do not", () => {
    expect(FIRST_MINUTES_MS).toBe(180_000);
    expect(notQuietWhy({ now: t0 + 60_000, loadedAt: t0, lastTypedAt: 0 }, true)).toBe("first minutes");
    expect(notQuietWhy({ now: t0 + 60_000, loadedAt: t0, lastTypedAt: 0 }, false)).toBe("");
    expect(notQuietWhy({ now: t0 + 181_000, loadedAt: t0, lastTypedAt: 0 }, true)).toBe("");
  });
  it("a terminal or a text box is typing; a button is not", () => {
    const el = (tag: string, inXterm = false) => ({ tagName: tag, isContentEditable: false, closest: (s: string) => (s === ".xterm" && inXterm ? {} : null) });
    expect(isTypingTarget(el("TEXTAREA", true) as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget(el("INPUT") as unknown as EventTarget)).toBe(true);
    expect(isTypingTarget(el("BUTTON") as unknown as EventTarget)).toBe(false);
  });
});

describe("who reads it", () => {
  it("What moved waits for a quiet moment", () => {
    const free = { otherOpen: false, whatsNewOpen: false, deciding: false, listLoaded: true, questionUp: false };
    expect(movedMayOpen({ ...free, quiet: false })).toBe(false);
    expect(movedMayOpen({ ...free, quiet: true })).toBe(true);
    // Asked once the screen is free; its first such look is the load's moment.
    expect(MOVED_SRC).toContain("if (movedMoment(Date.now(), first)) useWhatsNew.setState({ moved: \"shown\" });");
    // The load's own moment is the first look within AT_LOAD_MS of the app's
    // first screen being drawn, not any first look (it popped seconds later
    // over Home: test_leaving_and_returning).
    expect(MOVED_SRC).toContain("const first = !looked.current && Date.now() - drawnAt.current <= AT_LOAD_MS;");
  });
  it("What moved opens at load, or later only in a pause with no toast up (daily judge D7)", () => {
    const now = t0 + 5 * 60_000;
    // At load, nothing touched yet: in the first screen's own moment...
    expect(movedMomentWhy({ now: t0 + 1_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: false })).toBe("");
    // ...never a few seconds in, over what the person is reading (the
    // whole-day judge): a pause from the load instead.
    expect(AT_LOAD_MS).toBe(1_500);
    expect(movedMomentWhy({ now: t0 + 4_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: false })).toBe("busy");
    expect(movedMomentWhy({ now: t0 + 31_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: false })).toBe("");
    // The first look with the screen free is the load's own moment, however
    // late a slow computer gets there; a later look waits for the pause.
    expect(movedMomentWhy({ now: t0 + 9_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: false, firstFree: true })).toBe("");
    expect(movedMomentWhy({ now: t0 + 9_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: false, firstFree: false })).toBe("busy");
    // ...but not once the person has pressed something, nor over a toast or typing.
    expect(movedMomentWhy({ now: t0 + 9_000, loadedAt: t0, lastActedAt: t0 + 8_000, lastTypedAt: 0, toastUp: false, firstFree: true })).toBe("busy");
    expect(movedMomentWhy({ now: t0 + 9_000, loadedAt: t0, lastActedAt: t0 + 8_000, lastTypedAt: t0 + 8_000, toastUp: false, firstFree: true })).toBe("typing");
    expect(movedMomentWhy({ now: t0 + 9_000, loadedAt: t0, lastActedAt: 0, lastTypedAt: 0, toastUp: true, firstFree: true })).toBe("toast");
    // Right after Start (a click 5 s ago): not over the work.
    expect(movedMomentWhy({ now, loadedAt: t0, lastActedAt: now - 5_000, lastTypedAt: 0, toastUp: false })).toBe("busy");
    expect(ACT_QUIET_MS).toBe(30_000);
    expect(movedMomentWhy({ now, loadedAt: t0, lastActedAt: now - 31_000, lastTypedAt: 0, toastUp: false })).toBe("");
    // An error toast on screen: never covered, however long the pause.
    expect(movedMomentWhy({ now, loadedAt: t0, lastActedAt: now - 120_000, lastTypedAt: 0, toastUp: true })).toBe("toast");
    expect(movedMomentWhy({ now, loadedAt: t0, lastActedAt: now - 2_000, lastTypedAt: now - 2_000, toastUp: false })).toBe("typing");
    const doc = (hit: string | null) => ({ querySelector: (s: string) => (hit && s.includes(hit) ? {} : null) }) as unknown as Document;
    expect(toastUp(doc(".ui-toast"))).toBe(true);
    expect(toastUp(doc("#cs-toast.show"))).toBe(true);
    expect(toastUp(doc(null))).toBe(false);
    // The three-minute hold is the tips' alone now.
    expect(MOVED_SRC).not.toContain("quietMoment(true)");
  });
  it("What's new never opens while the person types, and looks again at the next pause", () => {
    expect(NEWS_SRC).toContain("|| !quietMoment(false),");
    expect(NEWS_SRC).toContain("window.setTimeout(() => setTypingTick((n) => n + 1), 2000)");
  });
  it("the feature tips keep the same first minutes and typing pause", () => {
    expect(QUIET_AFTER_LOAD_MS).toBe(FIRST_MINUTES_MS);
    expect(TIP_TYPING).toBe(TYPING_QUIET_MS);
    expect(TIPS_SRC).toContain('import { PAGE_LOADED_AT, isTypingTarget, lastActed, listenForTyping } from "../../lib/quietMoment";');
    // …and the same pause after a click or key as What moved (ACT_QUIET_MS).
    expect(TIPS_SRC).toContain("lastActedAt: lastActed(),");
  });
});
