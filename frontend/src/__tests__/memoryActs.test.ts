/** Tight memory, with the fix next to the words (first-time judge, finding
 * 6): the notice's own "Put idle agents to sleep" button says how many and
 * about how much it frees; "See what's using it" has Sleep beside each idle
 * session and "Move to <computer>" when one has room; the start dialog's
 * filled default is the safe choice; "Pressure: Low" says plainly that
 * memory is tight; the reason is printed once. */

import { describe, expect, it } from "vitest";
import { moveWords, roomyComputer, rowActs, sleepOffer, sleepOfferWords, type ActSession } from "../components/usage/memoryActs";
import { memoryDetail, memoryReason, noticeHead } from "../components/MemoryNotice";
import { levelWords, memoryPopModel } from "../components/usage/memoryModel";
import NOTICE_SRC from "../components/MemoryNotice.tsx?raw";
import POP_SRC from "../components/usage/OverallMemory.tsx?raw";

const GB = 1024 ** 3;
const S = (title: string, over: Partial<ActSession> = {}): ActSession => ({ title, sleepable: false, movable: true, mb: 0, ...over });

describe("the notice's button", () => {
  it("names how many idle agents and about how much they hold", () => {
    const o = sleepOffer([S("a", { sleepable: true, mb: 800 }), S("b", { sleepable: true, mb: 450 }), S("c", { mb: 3000 })]);
    expect(o.titles).toEqual(["a", "b"]);
    expect(sleepOfferWords(o)).toEqual({ label: "Put 2 idle agents to sleep", frees: "frees about 1.2 GB" });
    expect(sleepOfferWords(sleepOffer([S("a", { sleepable: true })]))).toEqual({ label: "Put 1 idle agent to sleep", frees: "" });
  });
  it("no idle agent: no button", () => {
    expect(sleepOfferWords(sleepOffer([S("a")]))).toBeNull();
  });
  it("is the notice's first button, and asks the server to sleep the idle ones", () => {
    const foot = NOTICE_SRC.slice(NOTICE_SRC.indexOf('<div className="mn-foot">'));
    expect(foot.indexOf("mn-sleep")).toBeGreaterThan(0);
    expect(foot.indexOf("mn-sleep")).toBeLessThan(foot.indexOf("mn-see"));
    expect(NOTICE_SRC).toContain("memoryConfirmDeps\n                .sleepIdle()");
  });
});

describe("See what's using it", () => {
  const target = roomyComputer([
    { key: "work-pc", name: "work-pc", room: "", why: "on battery" },
    { key: "mac-mini", name: "mac-mini", room: "9.8 GB free · always on", why: "" },
  ]);
  it("the first computer with room, never one that can't take it", () => {
    expect(target).toEqual({ key: "mac-mini", name: "mac-mini", room: "9.8 GB free · always on" });
    expect(roomyComputer([{ key: "w", name: "w", room: "", why: "not connected" }])).toBeNull();
    expect(moveWords(target!)).toBe("Move to mac-mini");
  });
  it("Sleep beside an idle session; Move to where a computer has room and the session may move", () => {
    expect(rowActs(S("idle", { sleepable: true }), target)).toEqual({ sleep: true, move: target });
    expect(rowActs(S("busy"), target)).toEqual({ sleep: false, move: target });
    expect(rowActs(S("pinned", { movable: false }), target)).toEqual({ sleep: false, move: null });
    expect(rowActs(S("idle", { sleepable: true }), null)).toEqual({ sleep: true, move: null });
    expect(rowActs(undefined, target)).toEqual({ sleep: false, move: null });
  });
  it("the popover draws them under each session row", () => {
    expect(POP_SRC).toContain("{acts && (acts.sleep || acts.move) && <RowActButtons title={r.title} acts={acts} />}");
    expect(POP_SRC).toContain("actsFor={(t) => rowActs(byTitle.get(t), target)}");
    expect(POP_SRC).toContain("void sleepSession(title);");
    expect(POP_SRC).toContain("requestMove(title, acts.move!.key, acts.move!.name);");
  });
});

describe("the words", () => {
  it("the level says plainly that memory is tight (the words table's name)", () => {
    expect(levelWords("low")).toBe("Tight — little is free, so new agents wait");
    expect(levelWords("critical")).toBe("Very tight — agents may be killed; sleep or close some");
    const m = memoryPopModel(null, { level: "low", usedMb: 20000, totalMb: 24000 } as never);
    expect(m.machine.find((r) => r[0] === "Pressure")).toBeUndefined();
    expect(m.machine.find((r) => r[0] === "Memory")?.[1]).toMatch(/^Tight/);
    expect(noticeHead(false, false)).toBe("Memory is tight");
    expect(noticeHead(true, false)).toBe("Memory is very tight");
    expect(noticeHead(false, true)).toBe("Windows memory is tight");
  });
  it("the reason is printed once: the stall leaves the numbers line when the server's sentence names it", () => {
    const m = { level: "low" as const, available: 2 * GB, total: 24 * GB, available_pct: 8, psi: { some_avg60: 24 }, why: ["processes stalled on memory 24% of the last minute"] };
    const reason = memoryReason(m as never);
    expect(reason).toBe("Processes stalled on memory 24% of the last minute");
    expect(memoryDetail(m as never, /stall/i.test(reason))).toBe("2.0 GB free of 24.0 GB (8%)");
    // No sentence from the server: the numbers line keeps it.
    expect(memoryDetail(m as never)).toContain("stalled on memory 24% of the last minute");
    expect(NOTICE_SRC).toContain("memoryDetail(data, /stall/i.test(reason))");
  });
});

describe("a saving too small to matter", () => {
  it("is not given as a number", async () => {
    const { sleepOfferWords } = await import("../components/usage/memoryActs");
    expect(sleepOfferWords({ titles: ["a"], mb: 14 })?.frees).toBe("");
    expect(sleepOfferWords({ titles: ["a"], mb: 1229 })?.frees).toMatch(/^frees about 1\.2/);
  });
});
