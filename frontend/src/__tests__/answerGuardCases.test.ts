import { describe, expect, it } from "vitest";
import { dialogFace, nextShowing, NOTHING_SHOWN, pressVerdict, sameAsk, type AskFace, type Showing } from "../lib/deckHold";
import { cornerFace } from "../components/decisions/CornerCard";
import type { Dialog } from "../api/types";
import type { ServerCard } from "../lib/oneList";

// The answer guard's case table, shared with the phone: tests/unit/
// test_phone_answer_guard.py runs the same file against every phone file's
// stamped copy (scripts/phone_shared.py), so the two can't drift.
const TABLE = Object.values(import.meta.glob("./answerGuardCases.json", { eager: true, import: "default" }))[0] as {
  sameAsk: Array<{ why: string; was: AskFace; now: AskFace; ids?: { was?: string; now?: string }; same: boolean }>;
  clock: Array<{ why: string; steps: Array<[AskFace | null, string, number, string[]]>; press: Array<[number, string]> }>;
  dialogFace: Array<{ title: string; d: Dialog | null; face: AskFace | null }>;
  cardFace: Array<{ card: ServerCard; face: AskFace }>;
};

describe("the answer guard's shared cases, on the desktop", () => {
  it("has its cases", () => {
    expect(TABLE.sameAsk.length).toBeGreaterThan(5);
    expect(TABLE.clock.length).toBeGreaterThan(3);
  });
  for (const c of TABLE.sameAsk) {
    it("sameAsk: " + c.why, () => {
      expect(sameAsk(c.was, c.now, c.ids || {})).toBe(c.same);
    });
  }
  for (const c of TABLE.clock) {
    it("clock: " + c.why, () => {
      let s: Showing = NOTHING_SHOWN;
      for (const [face, id, now, acted] of c.steps) s = nextShowing(s, face, { now, id, acted: (k) => acted.includes(k) });
      for (const [now, verdict] of c.press) expect([now, pressVerdict(s, now)]).toEqual([now, verdict]);
    });
  }
  for (const c of TABLE.dialogFace) {
    it("dialogFace: " + (c.d ? c.face?.key : "no dialog"), () => {
      expect(dialogFace(c.title, c.d)).toEqual(c.face);
    });
  }
  for (const c of TABLE.cardFace) {
    it("a server card (the corner card's face): " + c.card.id, () => {
      expect(cornerFace(c.card)).toEqual(c.face);
    });
  }
});
