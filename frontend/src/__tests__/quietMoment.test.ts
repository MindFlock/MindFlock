/** Nothing pops up by itself while the person types, and news (What moved,
 * a feature tip) never in their first minutes (first-time judge, finding 7:
 * What moved came 30–60 s in, over the work). */

import { describe, expect, it } from "vitest";
import { FIRST_MINUTES_MS, TYPING_QUIET_MS, isTypingTarget, notQuietWhy } from "../lib/quietMoment";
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
    expect(MOVED_SRC).toContain("quiet: quietMoment(true),");
  });
  it("What's new never opens while the person types, and looks again at the next pause", () => {
    expect(NEWS_SRC).toContain("|| !quietMoment(false),");
    expect(NEWS_SRC).toContain("window.setTimeout(() => setTypingTick((n) => n + 1), 2000)");
  });
  it("the feature tips keep the same first minutes and typing pause", () => {
    expect(QUIET_AFTER_LOAD_MS).toBe(FIRST_MINUTES_MS);
    expect(TIP_TYPING).toBe(TYPING_QUIET_MS);
    expect(TIPS_SRC).toContain('import { PAGE_LOADED_AT, isTypingTarget } from "../../lib/quietMoment";');
  });
});
