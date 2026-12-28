/** Judge 5 daily 3: after a refused move, the memory banner offered the same
 * move again, and "See what's using it" opened at the far top-left. A
 * computer that refused or failed a move is left out until it changes (its
 * version, or it went away and came back), and the banner offers the next
 * one; the list rises from its button. */

import { beforeEach, describe, expect, it, vi } from "vitest";
import { applyRefusals, heldRefusals, noteRefusal, refusalNow, useRefusals } from "../lib/moveRefusals";
import { roomyComputer } from "../components/usage/memoryActs";
import { RISE_MAX, risePop } from "../components/usage/UsagePopover";
import NOTICE_SRC from "../components/MemoryNotice.tsx?raw";
import MOVE_SRC from "../components/devices/MoveToMenu.tsx?raw";
import HOOK_SRC from "../components/usage/useMemoryActs.ts?raw";
import POPOVER_SRC from "../components/bars/items/memory/MemoryPopover.tsx?raw";

const MINI = { key: "mac-mini", name: "mac-mini", room: "9.8 GB free", why: "" };
const PC = { key: "work-pc", name: "work-pc", room: "12 GB free", why: "" };

describe("a computer that refused a move", () => {
  beforeEach(() => useRefusals.setState({ by: {} }));

  it("is left out of the suggestions, and the next one is offered", () => {
    expect(roomyComputer([MINI, PC])?.name).toBe("mac-mini");
    noteRefusal("mac-mini", { version: "1.0.0", connected: true });
    const { keys } = heldRefusals(useRefusals.getState().by, () => ({ version: "1.0.0", connected: true }));
    expect([...keys]).toEqual(["mac-mini"]);
    expect(roomyComputer([MINI, PC], keys)?.name).toBe("work-pc");
    // None left: nothing is offered (never the one that refused).
    expect(roomyComputer([MINI], keys)).toBeNull();
  });

  it("comes back once its version changes", () => {
    const r = { version: "1.0.0", connected: true };
    expect(refusalNow(r, { version: "1.0.0", connected: true })).toBe(r);
    expect(refusalNow(r, { version: "1.0.1", connected: true })).toBeNull();
    // An unknown version never ends it on its own.
    expect(refusalNow(r, { version: "", connected: true })).toBe(r);
    expect(refusalNow(r, undefined)).toBe(r);
  });

  it("comes back once it went away and came back", () => {
    noteRefusal("mac-mini", { version: "1.0.0", connected: true });
    const away = heldRefusals(useRefusals.getState().by, () => ({ version: "1.0.0", connected: false }));
    expect(away.keys.has("mac-mini")).toBe(true);
    applyRefusals(away.changes);
    expect(useRefusals.getState().by["mac-mini"].away).toBe(true);
    const back = heldRefusals(useRefusals.getState().by, () => ({ version: "1.0.0", connected: true }));
    expect(back.keys.has("mac-mini")).toBe(false);
    applyRefusals(back.changes);
    expect(useRefusals.getState().by).toEqual({});
  });

  it("is kept in this browser, so a reload does not offer it again", () => {
    const kv = new Map<string, string>();
    vi.stubGlobal("localStorage", { getItem: (k: string) => kv.get(k) ?? null, setItem: (k: string, v: string) => void kv.set(k, v) });
    noteRefusal("mac-mini", { version: "1.0.0", connected: true });
    expect(JSON.parse(localStorage.getItem("mf_move_refusals") || "{}")).toEqual({ "mac-mini": { version: "1.0.0", connected: true } });
    useRefusals.getState().forget("mac-mini");
    expect(JSON.parse(localStorage.getItem("mf_move_refusals") || "{}")).toEqual({});
    vi.unstubAllGlobals();
  });

  it("every failed move notes it, and the banner's computer skips it", () => {
    expect(MOVE_SRC).toMatch(/export function sayMoveFailed[\s\S]{0,200}noteRefusal\(d\.device, computerMark\(d\.device\)\);/);
    expect(POPOVER_SRC).toContain("noteRefusal(device, computerMark(device));");
    expect(HOOK_SRC).toContain("return roomyComputer(moveTargets({ computers: cachedComputers() }), held.keys);");
  });
});

describe("See what's using it opens beside its button", () => {
  it("rises from the button: its foot on the button, its left edge at the button's", () => {
    // The banner's button near the window's foot, left of centre.
    const at = risePop({ top: 840, left: 452 }, 300, 360, 900, 1440);
    expect(at).toEqual({ top: 840 - 4 - 300, left: 452, maxHeight: 0 });
  });

  it("a tall list is capped and scrolls, still sitting on the button", () => {
    const at = risePop({ top: 840, left: 452 }, 2000, 360, 900, 1440);
    expect(at.maxHeight).toBe(Math.round(900 * RISE_MAX));
    expect(at.top + at.maxHeight).toBe(840 - 4);
    expect(at.top).toBeGreaterThan(8);
  });

  it("stays on screen at the right edge", () => {
    expect(risePop({ top: 840, left: 1300 }, 300, 360, 900, 1440).left).toBe(1440 - 360 - 8);
  });

  it("the banner asks for it", () => {
    expect(NOTICE_SRC).toContain('className="mem-pop-over-notice" rise onClose');
  });
});
