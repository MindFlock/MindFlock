/** T-171: the one table of words (words/words.json), read by the web.
 *
 * The sidebar's state for every row of words/states.fixture.json is the id
 * the fixture names, and its word is the table's: the Python side
 * (tests/unit/test_words_table.py) checks `mindflock ls` against the same
 * file, so the sidebar and the CLI say the same state for every session. */

import { describe, expect, it } from "vitest";
import TABLE from "../words/words.json";
import FIXTURE from "../words/states.fixture.json";
import { ACTIONS, ACTION_IDS, GROUPS, STATES, STATE_IDS, actionConsequence, actionWord, stateCli, stateWord, type StateId } from "../words";
import { rowStatus } from "../components/sidebar/rowStatus";
import { deriveSessionState, STATE_LABEL } from "../lib/sessionState";
import { STATE_WORDS } from "../lib/stateWords";
import { STATE_WORD } from "../icons/names";
import type { Instance } from "../api/types";

describe("the table", () => {
  it("has the states of SPEC §17.1 and the actions of §17.2, each once", () => {
    expect([...STATE_IDS]).toEqual(["working", "asks", "paused", "review", "failed", "offline", "waiting", "idle", "asleep", "landed", "moving"]);
    expect(new Set(ACTION_IDS).size).toBe(ACTION_IDS.length);
    for (const id of ["new", "message", "answer", "sleep", "wake", "pause", "resume", "move", "bring-back", "route", "stop-route", "run-again", "skip", "restart", "close", "delete", "carry", "undo", "select"])
      expect(ACTIONS[id as keyof typeof ACTIONS], id).toBeTruthy();
    expect(Object.keys(GROUPS)).toEqual(["waiting", "stopped", "check", "yours"]);
  });

  it("gives each state a word, a CLI word and an icon; the CLI never says running", () => {
    for (const id of STATE_IDS) {
      expect(stateWord(id)).toBe(STATES[id].word);
      expect(stateCli(id)).not.toBe("running");
      expect(STATES[id].icon).toMatch(/^st-/);
    }
    expect(stateWord("offline")).toBe("Agent closed");
    expect(stateCli("offline")).toBe("closed");
    expect(actionWord("run-again")).toBe("Run it again");
    expect(actionConsequence("close")).toBe("Closes the session. Its branch stays; Recently closed brings it back");
    expect(actionConsequence("answer")).toBe("");
  });

  it("bans no word it uses", () => {
    const said = new Set([...TABLE.states.map((s) => s.word), ...TABLE.actions.map((a) => a.word)]);
    for (const b of TABLE.banned) expect(said.has(b.not), b.not).toBe(false);
  });
});

describe("the web reads the table", () => {
  it("the row tooltip, the chip and the icon word for Agent closed are the table's", () => {
    const word = stateWord("offline");
    expect(STATE_WORD["st-offline"]).toBe(word);
    expect(STATE_WORDS.offline.label).toBe(word);
    // Stamped by scripts/check_words.py (the phone's parity test reads it as text).
    expect(STATE_LABEL.offline).toBe(word);
    const s = rowStatus({ title: "a", activity: "offline" } as Instance, deriveSessionState({ title: "a", activity: "offline" } as Instance, { activity: "offline", focused: null }));
    expect(s.tip).toBe(word);
    expect(s.word).toBe(word);
  });
});

describe("the sidebar's state for every row of the fixture (the CLI's too)", () => {
  type Row = { expect: string; line?: string; row: Record<string, unknown> };
  const rows = FIXTURE.rows as Row[];

  it("covers every state with at least 15 sessions", () => {
    expect(rows.length).toBeGreaterThanOrEqual(15);
    expect(new Set(rows.map((r) => r.expect))).toEqual(new Set(STATE_IDS));
  });

  for (const r of rows) {
    it(`${r.row.title} → ${r.expect}`, () => {
      const inst = r.row as unknown as Instance;
      const ss = deriveSessionState(inst, { activity: String(inst.activity || "idle"), focused: null, now: 1798163000 * 1000 });
      const s = rowStatus(inst, ss);
      expect(s.state).toBe(r.expect);
      expect(s.icon).toBe(STATES[r.expect as StateId].icon);
      // The word is the table's; a wait may add when ("Waits · 3:40 pm").
      expect(s.word.startsWith(stateWord(r.expect as StateId))).toBe(true);
      if (r.line) expect(s.line).toBe(r.line);
    });
  }
});
