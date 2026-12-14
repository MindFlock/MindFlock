/** components/grid/tileState — the grid tile's chip, band tone and "!" marker.
 *
 * Pinned: a question/permission/your-step/paused stop is the attention
 * (amber) tone, a halted route is failed (red), Offline is red but NOT a
 * needs-you (no "!"), a working session has no band; and the chip is the
 * rail's own head word, so the tile and the rail never name a session two
 * ways. */

import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { tileState, tileTone } from "../components/grid/tileState";
import { deriveSessionState, type SessionState } from "../lib/sessionState";
import { chipState } from "../lib/stage";
import { railChipWords } from "../lib/railChip";

const inst = (o: Partial<Instance>): Partial<Instance> => ({ title: "t", status: "running", ...o });
const NOW = 1_800_000_000_000;
const derive = (i: Partial<Instance>) => deriveSessionState(i, { now: NOW, activity: i.activity as string | undefined });

describe("tileTone", () => {
  it.each([
    ["question", { state: "needs_you", tone: "attention" }, "attention"],
    ["halted route", { state: "needs_you", tone: "broken" }, "failed"],
    ["offline", { state: "offline", tone: "broken" }, "failed"],
    ["working", { state: "working", tone: "working" }, ""],
    ["idle", { state: "idle", tone: "neutral" }, ""],
    ["limit", { state: "limit", tone: "waiting" }, ""],
  ] as const)("%s → %s", (_name, ss, tone) => {
    expect(tileTone(ss as Pick<SessionState, "state" | "tone">)).toBe(tone);
  });
});

describe("tileState", () => {
  it("a question is amber and marked", () => {
    const i = inst({ activity: "clarify" });
    const t = tileState(i, derive(i));
    expect(t.tone).toBe("attention");
    expect(t.needsYou).toBe(true);
    expect(t.chip.label).toBe("Question");
  });

  it("Offline is red with no needs-you marker", () => {
    const i = inst({ activity: "offline" });
    const t = tileState(i, derive(i));
    expect(t.tone).toBe("failed");
    expect(t.needsYou).toBe(false);
    expect(t.chip.label).toBe("Offline");
  });

  it("a working session has no band and no marker", () => {
    const i = inst({ activity: "working" });
    const t = tileState(i, derive(i));
    expect(t.tone).toBe("");
    expect(t.needsYou).toBe(false);
  });

  it("the chip is the rail's head word, its class carries the tone", () => {
    for (const o of [{ activity: "clarify" }, { activity: "offline" }, { activity: "working" }, { activity: "limit" }]) {
      const i = inst(o);
      const ss = derive(i);
      const t = tileState(i, ss);
      expect(t.chip.label).toBe(railChipWords(chipState(i, ss).label).chip);
      expect(t.chip.cls).toContain("tone-" + ss.tone);
    }
  });
});
