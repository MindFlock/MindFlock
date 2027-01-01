/** Tight memory, with the fix next to the words (first-time judge, finding
 * 6): the notice's own "Put idle agents to sleep" button says how many and
 * about how much it frees; "See what's using it" has Sleep beside each idle
 * session and "Move to <computer>" when one has room; the start dialog's
 * filled default is the safe choice; "Pressure: Low" says plainly that
 * memory is tight; the reason is printed once. */

import { describe, expect, it } from "vitest";
import { moveWords, nothingToSleepWhy, pressTitles, roomyComputer, rowActs, sleepOffer, sleepOfferWords, type ActSession } from "../components/usage/memoryActs";
import { memoryDetail, memoryHead, memoryReason, pressSleep, pressureLine } from "../components/MemoryNotice";
import { levelWords, memoryPopModel, noticeNumbers } from "../components/usage/memoryModel";
import type { SleepNow } from "../api/types";
import type { SleepIdleAnswer } from "../lib/memoryConfirm";
import NOTICE_SRC from "../components/MemoryNotice.tsx?raw";
import NOTICE_CSS from "../components/MemoryNotice.css?raw";
import ROOM_CSS from "../components/MemoryNoticeRoom.css?raw";
import STACK_CSS from "../components/corner/CornerStack.css?raw";
import PRESS_SRC from "../components/usage/sleepPress.ts?raw";
import ACTS_HOOK_SRC from "../components/usage/useMemoryActs.ts?raw";
import QUERIES_SRC from "../state/queries.ts?raw";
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
    const foot = NOTICE_SRC.slice(NOTICE_SRC.indexOf('<span className="mn-foot">'));
    expect(foot.indexOf("mn-sleep")).toBeGreaterThan(0);
    expect(foot.indexOf("mn-sleep")).toBeLessThan(foot.indexOf("mn-see"));
    expect(PRESS_SRC).toContain("sleepIdle: () => memoryConfirmDeps.sleepIdle(),");
    expect(NOTICE_SRC).toContain("void pressSleepAndSay(offer.release)");
  });
  it("is the press the sidebar's Sleep idle sessions makes, counted by the same answer", () => {
    expect(ACTS_HOOK_SRC).toContain("const { titles, release } = pressTitles(now, parked);");
    expect(ACTS_HOOK_SRC).toContain("press: () => void pressSleepAndSay(release)");
    expect(QUERIES_SRC).toContain('api<MemoryReading>("/api/system/memory?sleep_now=1")');
  });
});

describe("the count is the server's own answer (judge 2, D3 and N11)", () => {
  const now = (o: Partial<SleepNow> = {}): SleepNow => ({ titles: [], held: [], stays: {}, ...o });
  it("offers what the server would sleep, never every idle agent", () => {
    // flaky-ci and docs are idle and awake, but the server would sleep only docs.
    const sessions = [S("flaky-ci", { sleepable: true, mb: 300 }), S("docs", { sleepable: true, mb: 500 })];
    const o = sleepOffer(sessions, now({ titles: ["docs"], stays: { "flaky-ci": "dialog on screen" } }));
    expect(o).toEqual({ titles: ["docs"], mb: 500, release: [] });
    expect(sleepOfferWords(o)!.label).toBe("Put 1 idle agent to sleep");
  });
  it("one held only by a terminal this window keeps off screen is offered, and let go first", () => {
    const o = sleepOffer([S("flaky-ci", { mb: 300 })], now({ held: ["flaky-ci"] }), ["flaky-ci"]);
    expect(o).toEqual({ titles: ["flaky-ci"], mb: 300, release: ["flaky-ci"] });
    expect(pressTitles(now({ titles: ["a"], held: ["b"] }), ["b"])).toEqual({ titles: ["a", "b"], release: ["b"] });
  });
  it("one on screen is not offered: nothing to sleep, and it says why", () => {
    const n = now({ held: ["flaky-ci"] });
    expect(sleepOfferWords(sleepOffer([S("flaky-ci", { sleepable: true })], n, []))).toBeNull();
    expect(nothingToSleepWhy(n, [])).toBe("flaky-ci is on screen");
    expect(nothingToSleepWhy(now({ held: ["a"], stays: { b: "dialog on screen" } }), [])).toBe("a is on screen, and 1 more stays awake");
    expect(nothingToSleepWhy(now({ stays: { b: "dialog on screen" } }), [])).toBe("b is asking something");
    expect(nothingToSleepWhy(now(), [])).toBe("");
    expect(nothingToSleepWhy(null, [])).toBe("");
  });
  it("an older server without the count: the idle, awake sessions here", () => {
    expect(sleepOffer([S("a", { sleepable: true }), S("b")], null).titles).toEqual(["a"]);
  });
  it("with nothing to sleep the notice leads with what helps: See what's using it, then Move to", () => {
    expect(NOTICE_SRC).toContain('className={"btn btn-sm mn-see " + (words ? "btn-secondary" : "btn-primary")}');
    expect(NOTICE_SRC).toContain("{!words && target && (");
    expect(NOTICE_SRC).toContain("Move to {target.name}…");
    expect(NOTICE_SRC).toContain("Nothing to put to sleep: {why}.");
  });
});

describe("the press", () => {
  const deps = (answers: SleepIdleAnswer[]) => {
    const log: string[] = [];
    return {
      log,
      d: {
        let: (t: string) => void log.push("let " + t),
        wait: async (ms: number) => void log.push("wait " + ms),
        sleepIdle: async () => (log.push("sleep"), answers.shift()!),
      },
    };
  };
  it("lets go of the terminals it keeps off screen, then asks the server", async () => {
    const { log, d } = deps([{ slept: ["flaky-ci"], freed_mb: 300 }]);
    expect(await pressSleep(["flaky-ci"], d)).toEqual({ slept: ["flaky-ci"], freed_mb: 300 });
    expect(log).toEqual(["let flaky-ci", "wait 300", "sleep"]);
  });
  it("asks once more when a terminal let go had not gone at the server yet", async () => {
    const { log, d } = deps([
      { slept: ["docs"], freed_mb: 100, stays: { "flaky-ci": "open in a terminal" } },
      { slept: ["flaky-ci"], freed_mb: 300, stays: {} },
    ]);
    expect(await pressSleep(["flaky-ci"], d)).toEqual({ slept: ["docs", "flaky-ci"], freed_mb: 400, stays: {} });
    expect(log).toEqual(["let flaky-ci", "wait 300", "sleep", "wait 300", "sleep"]);
  });
  it("nothing to let go: straight to the server, once", async () => {
    const { log, d } = deps([{ slept: [], freed_mb: 0, stays: { a: "dialog on screen" } }]);
    await pressSleep([], d);
    expect(log).toEqual(["sleep"]);
  });
});

describe("the notice says the pressure once, in words, and covers nothing (judge 2, N11)", () => {
  it("one sentence a person knows; the numbers are under See what's using it", () => {
    expect(pressureLine(false, false)).toBe("Memory is nearly full; things will be slow.");
    expect(pressureLine(true, false)).toBe("Memory is full; things will be slow and agents may be stopped.");
    expect(pressureLine(false, true)).toBe("Windows memory is nearly full; things will be slow.");
    // The notice no longer prints the GB, swap or stall lines…
    expect(NOTICE_SRC).not.toContain("mn-detail");
    expect(NOTICE_SRC).not.toContain("SLOW_SESSIONS_LINE");
    // …its popover does: Windows' own numbers and heavy jobs under the table.
    expect(POP_SRC).toContain("numbers={noticeNumbers(reading, slots)}");
    const m = { level: "low" as const, available: 2 * GB, total: 24 * GB, guest_level: "ok" as const, host: { level: "low", available: GB, total: 32 * GB, available_pct: 3 } };
    expect(noticeNumbers(m as never)).toEqual(["Windows: 1.0 GB free of 32.0 GB (3%) · WSL holds 2.0 GB it isn't using"]);
    expect(noticeNumbers({ level: "low" } as never, { running: 1, waiting: 2, pools: [{ holders: [{ session: "fix-auth" }] }] } as never)).toEqual([
      "Heavy jobs: fix-auth running · 2 waiting for a slot",
    ]);
  });
  it("is a strip above the bottom bar that the page makes room for, out of the corner", () => {
    expect(NOTICE_SRC).toContain("createPortal(");
    expect(NOTICE_SRC).toContain('root.style.setProperty("--memory-strip-h"');
    expect(ROOM_CSS).toMatch(/:root:has\(#memory-notice\) \{\s*--bottom-bar-h: calc\(var\(--bottom-bar-own-h\) \+ var\(--memory-strip-h, 36px\)\);/);
    expect(ROOM_CSS).toMatch(/:root:has\(#memory-notice\) \.mf-bar--bottom \{\s*height: var\(--bottom-bar-own-h\);/);
    expect(ROOM_CSS).toMatch(/:root:has\(#memory-notice\) \.corner-stack \{\s*--corner-base: calc\(var\(--bottom-bar-h\) \+ var\(--s3\)\);/);
    // The stack reads its base resolved (a registered length): as calc()
    // text it read as nothing and the toasts stood on the notice's top edge.
    expect(STACK_CSS).toMatch(/@property --corner-base \{\s*syntax: "<length>";\s*inherits: true;\s*initial-value: 46px;\s*\}/);
    expect(NOTICE_CSS).toMatch(/#memory-notice \{[^}]*position: fixed;[^}]*bottom: var\(--bottom-bar-own-h, 30px\);/);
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
  it("a move asked for answers in the row's place at once: its line, Cancel, and Try again after a refusal (judge 2, D5)", () => {
    expect(POP_SRC).toContain("const line = useMoveLine(inst ?? { title });");
    expect(POP_SRC).toContain("const said = moveLineWords(line, inst?.provider);");
    expect(POP_SRC).toContain("{said.cancel && (");
    expect(POP_SRC).toContain("cancelMove(title);");
    expect(POP_SRC).toContain('{line.stage === "failed" && !line.back && (');
    expect(POP_SRC).toContain("requestMove(title, line.device, line.label || line.device);");
  });
});

describe("the words", () => {
  it("the level says plainly that memory is tight (the words table's name)", () => {
    expect(levelWords("low")).toBe("Tight — little is free, so new agents wait");
    expect(levelWords("critical")).toBe("Very tight — agents may be killed; sleep or close some");
    const m = memoryPopModel(null, { level: "low", usedMb: 20000, totalMb: 24000 } as never);
    expect(m.machine.find((r) => r[0] === "Pressure")).toBeUndefined();
    expect(m.machine.find((r) => r[0] === "Memory")?.[1]).toMatch(/^Tight/);
    expect(memoryHead(false)).toBe("Memory tight");
    expect(memoryHead(true)).toBe("Memory tight on Windows");
  });
  it("the reason is printed once: the stall leaves the numbers line when the server's sentence names it", () => {
    const m = { level: "low" as const, available: 2 * GB, total: 24 * GB, available_pct: 8, psi: { some_avg60: 24 }, why: ["processes stalled on memory 24% of the last minute"] };
    const reason = memoryReason(m as never);
    expect(reason).toBe("Programs were waiting for memory 24% of the last minute");
    expect(memoryDetail(m as never)).toBe("2.0 GB free of 24.0 GB (8%)");
    // No sentence from the server: the numbers line keeps it.
    expect(memoryDetail({ ...m, why: [] } as never)).toContain("waiting for memory 24% of the last minute");
  });
});

describe("a saving too small to matter", () => {
  it("is not given as a number", async () => {
    const { sleepOfferWords } = await import("../components/usage/memoryActs");
    expect(sleepOfferWords({ titles: ["a"], mb: 14, release: [] })?.frees).toBe("");
    expect(sleepOfferWords({ titles: ["a"], mb: 1229, release: [] })?.frees).toMatch(/^frees about 1\.2/);
  });
});
