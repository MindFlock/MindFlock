/// <reference types="vite/client" />
/** "Moved" hints (lib/movedHints + components/tips/MovedHint): only real
 * moves, each bounded by a remove-after date this test enforces — a hint
 * past its date FAILS here, so a stale one can't outlive its welcome. */

import { describe, expect, it } from "vitest";
import BELL_SRC from "../components/NotificationsBell.tsx?raw";
import MOVED_SRC from "../components/tips/MovedHint.tsx?raw";
import CHANGELOG from "../../../CHANGELOG.md?raw";
import {
  MAX_HINT_DAYS,
  MOVED_HINTS,
  hintEndsAt,
  movedHintLive,
  parseSeen,
} from "../lib/movedHints";

/** Where each hint is drawn (its old place). */
const USED_IN: Record<string, string> = { "bell-needs-you": BELL_SRC };
const DAY = 86400_000;

describe("the moved-hints registry", () => {
  it("every hint is still before its remove-after date — delete the entry and its <MovedHint> once this fails", () => {
    for (const h of MOVED_HINTS) expect(Date.now() <= hintEndsAt(h), `${h.id} expired ${h.removeAfter}`).toBe(true);
  });

  it("each is bounded: a real date, after the move, at most MAX_HINT_DAYS later", () => {
    for (const h of MOVED_HINTS) {
      const since = Date.parse(h.since + "T00:00:00Z");
      const end = hintEndsAt(h);
      expect(isFinite(since) && isFinite(end), h.id).toBe(true);
      expect(end > since, h.id).toBe(true);
      expect((end - since) / DAY, h.id).toBeLessThanOrEqual(MAX_HINT_DAYS + 1);
    }
  });

  it("each names the CHANGELOG release that moved it, on that date", () => {
    for (const h of MOVED_HINTS) expect(CHANGELOG, h.id).toContain(`## [${h.release}] - ${h.since}`);
    // The one there is: the bell's Needs you became To-do's Blocking group.
    expect(CHANGELOG).toMatch(/The bell is a feed\.\*\* What waits on you moved to To-do's Blocking group/);
  });

  it("each is drawn at its old place, and unique", () => {
    const ids = MOVED_HINTS.map((h) => h.id);
    expect(new Set(ids).size).toBe(ids.length);
    for (const h of MOVED_HINTS) {
      expect(USED_IN[h.id], "where " + h.id + " is drawn").toBeDefined();
      expect(USED_IN[h.id]).toContain(`<MovedHint id="${h.id}"`);
    }
  });

  it("names the place by its 1.0 name, the right way round (judge 10, daily 12)", () => {
    const bell = MOVED_HINTS.find((h) => h.id === "bell-needs-you")!;
    expect(bell.text).toBe("What waits on you moved to Needs you.");
    expect(bell.link).toBe("Open Needs you");
    for (const h of MOVED_HINTS) expect(h.text + h.link).not.toMatch(/Decisions/);
  });

  it("copy is one quiet line: no exclamation mark", () => {
    for (const h of MOVED_HINTS) {
      expect(h.text + h.link).not.toMatch(/!/);
      expect(h.text).toMatch(/\.$/);
    }
  });
});

describe("movedHintLive", () => {
  const h = MOVED_HINTS[0];
  const end = hintEndsAt(h);
  it("shows through its last day, then never", () => {
    expect(movedHintLive(h.id, end - DAY)).toBe(h);
    expect(movedHintLive(h.id, end)).toBe(h);
    expect(movedHintLive(h.id, end + 1)).toBeNull();
  });
  it("is gone once its link was followed here, and for an unknown id", () => {
    expect(movedHintLive(h.id, end - DAY, [h.id])).toBeNull();
    expect(movedHintLive("nope", end - DAY)).toBeNull();
  });
  it("a malformed date never shows", () => {
    expect(hintEndsAt({ removeAfter: "soon" })).toBeNaN();
  });
  it("reads the seen list leniently", () => {
    expect(parseSeen(["a", 1, null])).toEqual(["a"]);
    expect(parseSeen("x")).toEqual([]);
  });
  it("the line's link is a real button that remembers it and opens the new place", () => {
    expect(MOVED_SRC).toContain('type="button"');
    expect(MOVED_SRC).toContain("saveMovedSeen(next)");
    expect(MOVED_SRC).toContain("onOpen()");
    // The bell shows it only while nothing waits (its own line points to To-do then).
    expect(BELL_SRC).toMatch(/needN === 0 &&[\s\S]{0,200}<MovedHint id="bell-needs-you"[^>]*onOpen=\{\(\) => toTodo\(\)\}/);
  });
});
