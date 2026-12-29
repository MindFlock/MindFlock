/** Judge 2 D7 and N9: a session that waits its turn reads "Waits its turn ·
 * 2 ahead" on every surface (rail, tile, Canvas node, Select ▾), and an idle
 * one reads "Idle" first everywhere. One rule, in the words table. */
import { describe, expect, it } from "vitest";
import type { Instance } from "../api/types";
import { deriveSessionState } from "../lib/sessionState";
import { tileStatus } from "../lib/tileState";
import { gateCover, waitChip } from "../lib/waitWhy";
import { rowStatus } from "../components/sidebar/rowStatus";
import { agentStep } from "../components/flights/SkyChain";
import { groupSessions, STATE_GROUPS } from "../components/sidebar/SelectByState";
import { stateWord, waitTurnWord, waitWord, WAITS } from "../words";
import { code, css } from "./sourceText";

const queued = (position: number, over: Partial<Instance> = {}) =>
  ({
    title: "nightly-deps",
    status: "loading",
    activity: "offline",
    waiting_for_memory: { why: "queue", position, since: 1, reason: "", kind: "spawn", creates: true },
    ...over,
  }) as unknown as Instance;

describe("one word for a session that waits its turn", () => {
  it("the table says it once: Waits its turn, with how many ahead", () => {
    expect(WAITS.queue.word).toBe("Waits its turn");
    expect(waitWord("queue")).toBe("Waits its turn");
    expect(waitWord("turn")).toBe("Waits its turn");
    expect(waitTurnWord(2)).toBe("Waits its turn · 2 ahead");
    expect(waitTurnWord(0)).toBe("Waits its turn");
    // It still says the state's word first.
    expect(waitTurnWord(2).startsWith(stateWord("waiting") + " ")).toBe(true);
  });

  it("the rail, the tile, the tile's cover and the Canvas node say the same words", () => {
    const inst = queued(3);
    const ss = deriveSessionState(inst);
    const want = "Waits its turn · 2 ahead";
    expect(waitChip("queue", 3)).toBe(want);
    const row = rowStatus(inst, ss);
    expect(row.state).toBe("waiting");
    expect(row.word).toBe(want);
    // Line 2 of the rail row says it (the row never prints the word on line 1).
    expect(row.line).toBe(want);
    const tile = tileStatus(inst, ss);
    expect(tile.word).toBe(want);
    expect(tile.sentence).toBe(want);
    expect(gateCover(inst.waiting_for_memory).head).toBe(want);
    // The Canvas node said "Agent closed" (no agent yet) before.
    expect(agentStep(inst)).toBe(want);
  });

  it("a held wake of a sleeping session waits, it does not read Asleep on the Canvas", () => {
    const inst = queued(2, { sleeping: { since: 1, reason: "idle" } as Instance["sleeping"] });
    expect(agentStep(inst)).toBe("Waits its turn · 1 ahead");
    expect(rowStatus(inst, deriveSessionState(inst)).word).toBe("Waits its turn · 1 ahead");
  });

  it("Select ▾ names where a waiting session is", () => {
    const g = groupSessions([queued(3)], new Map(), true);
    expect(g.idle).toEqual(["nightly-deps"]);
    expect(STATE_GROUPS.find((x) => x.id === "idle")?.label).toBe("All idle or waiting their turn");
  });

  it("the rail's waiting line keeps its words: its links are always drawn, never only on hover", () => {
    // Shown only on hover they cut line 2's words under the pointer; on a
    // narrow line 2 only the first is drawn (the menu and card keep both).
    expect(code("components/sidebar/SidebarRow.tsx")).not.toContain("links-on-hover");
    const rowCss = css("components/sidebar/SidebarRow.css");
    expect(rowCss).not.toContain("links-on-hover");
    expect(rowCss).toContain(".inst .row-l2 > .row-l2-links > .row-l2-link-wrap:nth-child(n + 2)");
  });

  it("the Terminals tile of a start not made yet says the wait, never Provisioning", () => {
    const pane = code("components/grid/Pane.tsx");
    const at = pane.indexOf('<div className="provisioning">');
    const body = pane.slice(at, pane.indexOf("Provisioning workspace…", at));
    expect(body).toContain("inst.waiting_for_memory ?");
    expect(body).toContain("gateCover(inst.waiting_for_memory).head");
  });
});

describe("one word for an idle session", () => {
  it("the tile leads with Idle, the word of the Canvas, the rail and the legend", () => {
    const inst = { title: "a", status: "running", activity: "idle" } as unknown as Instance;
    const ss = deriveSessionState(inst);
    expect(tileStatus(inst, ss).sentence).toBe("Idle. Ready for your next message");
    expect(rowStatus(inst, ss).tip).toBe("Idle · ready for your next message");
    expect(agentStep(inst)).toBe("Idle");
    // "Your turn" is a retired word (SPEC §17.4).
    expect(code("lib/tileState.ts")).not.toMatch(/"[^"]*Your turn"/);
  });
});
