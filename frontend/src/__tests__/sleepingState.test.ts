/** Sleeping agents on the rail (backend/web/core/sleep.py): a session whose
 * agent was stopped on purpose, idle, to give its memory back. Its activity
 * reads "offline", but it is not broken — the row says Sleeping (calm, muted,
 * a Wake action), it is outside the "N agents offline · Start all" bar,
 * and it never lands in the bell. Rendered like sidebarRowState.test.ts. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";

vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: vi.fn(() => Promise.resolve({})),
  instApi: vi.fn(() => Promise.resolve({})),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../lib/sessionActions", () => ({
  setAskDelete: vi.fn(),
  PR_FALLBACK_HINT: "",
  cleanupMissing: vi.fn(),
  commitSession: vi.fn(),
  copySession: vi.fn(),
  hasPrSupport: () => true,
  hideSession: vi.fn(),
  ideSession: vi.fn(),
  closeSession: vi.fn(),
  makePrSession: vi.fn(),
  mergeSession: vi.fn(),
  pauseSession: vi.fn(),
  pushSession: vi.fn(),
  resumeSession: vi.fn(),
  selectSession: vi.fn(),
}));
vi.mock("../lib/flockActions", () => ({ openTeamRun: vi.fn(), pasteWrapup: vi.fn() }));
vi.mock("../lib/keymap", () => ({ isEditingTarget: () => false }));
vi.mock("react", async (orig) => {
  const r = (await orig()) as typeof import("react");
  return {
    ...r,
    useSyncExternalStore: <T,>(sub: (cb: () => void) => () => void, get: () => T, getServer?: () => T) =>
      r.useSyncExternalStore(sub, get, getServer ?? get),
  };
});

const { queryClient } = await import("../state/queries");
const { SidebarRow } = await import("../components/sidebar/SidebarRow");
const { offlineRows } = await import("../components/sidebar/OfflineBar");
const { deriveSessionState, effectiveActivity, forceActivity, noteActivity, notifyRuleFor } = await import(
  "../lib/sessionState"
);
const { attentionItems } = await import("../components/sidebar/ordering");
const { chipState } = await import("../lib/stage");

const NOW = 1_800_000_000_000; // epoch ms
const asleep = { since: NOW / 1000 - 50 * 60, reason: "idle", freed_mb: 780 };

const row = (o: Partial<Instance>): Instance =>
  ({
    title: "s",
    branch: "feat/x",
    repo: "r",
    folder: "/tmp/r",
    program: "claude",
    status: "running",
    stage: "agent",
    activity: "idle",
    activity_since: 0,
    diff_stat: null,
    queue: null,
    setup: null,
    check: null,
    last_turn: null,
    ...o,
  }) as unknown as Instance;

function render(inst: Instance): string {
  return renderToStaticMarkup(
    createElement(
      QueryClientProvider,
      { client: queryClient },
      createElement(SidebarRow, {
        inst,
        idx: 0,
        onScreen: false,
        dropCue: null,
        onDragState: () => {},
        onDropCue: () => {},
        onDropRow: () => {},
      })
    )
  );
}

const chip = (html: string) => /<(span|button)[^>]*class="stagechip ([^"]*)"[^>]*>(.*?)<\/\1>/.exec(html);

describe("deriveSessionState — a sleeping agent", () => {
  it("is Sleeping: calm, not in the bell, no Restart — though its activity reads offline", () => {
    const ss = deriveSessionState(row({ activity: "offline", sleeping: asleep }), { now: NOW, activity: "offline" });
    expect(ss.label).toBe("Asleep");
    expect(ss.state).toBe("idle");
    expect(ss.tone).toBe("muted");
    expect(ss.inBell).toBe(false);
    expect(ss.restartable).toBe(false);
    expect(notifyRuleFor(ss)).toBe("");
  });

  it("says since when, why, and how much memory it gave back", () => {
    const hint = deriveSessionState(row({ activity: "offline", sleeping: asleep }), { now: NOW }).hint || "";
    expect(hint).toContain("50m");
    expect(hint).toContain("idle");
    expect(hint).toContain("780 MB");
    expect(hint).toContain("wakes it");
    const mem = deriveSessionState(
      row({ activity: "offline", sleeping: { since: NOW / 1000 - 300, reason: "memory", freed_mb: 2048 } }),
      { now: NOW }
    ).hint;
    expect(mem).toContain("memory was low");
    expect(mem).toContain("2.0 GB");
  });

  it("after a restart: says it stopped (it freed nothing), and whether it will be asked to continue", () => {
    const off = { since: NOW / 1000 - 120, reason: "shutdown", freed_mb: 0 };
    const ss = deriveSessionState(row({ activity: "offline", sleeping: off }), { now: NOW });
    expect(ss.label).toBe("Stopped at restart");
    expect(ss.inBell).toBe(false);
    expect(ss.restartable).toBe(false);
    expect(ss.hint).toMatch(/^Stopped when MindFlock restarted/);
    expect(ss.hint).not.toMatch(/Asleep|memory|freed|idle/);
    expect(ss.hint).not.toContain("continue");
    expect(ss.hint).toContain("wakes on your next message");
    const mid = deriveSessionState(row({ activity: "offline", sleeping: { ...off, mid_turn: true } }), { now: NOW }).hint;
    expect(mid).toContain("continue where it left off");
  });

  it("paused and missing still win (neither is a sleep)", () => {
    expect(deriveSessionState(row({ status: "paused", sleeping: asleep })).label).toBe("Paused");
    expect(deriveSessionState(row({ workspace_missing: true, sleeping: asleep })).label).toBe("Missing");
  });

  it("the chip keeps its own word, not the ship stage", () => {
    const c = chipState(row({ activity: "offline", stage: "committed", sleeping: asleep }));
    expect(c.label).toBe("Asleep");
    expect(c.cls).toContain("s-sleeping");
    expect(c.cls).toContain("tone-muted");
  });
});

describe("the rail row", () => {
  // The 1.0 row (SPEC §5.2): the muted waiting icon says Asleep in its
  // tooltip; the Wake remedy is the chip in the row's hover card.
  it("draws the muted Asleep icon, and a Sleeping chip whose action is Wake in its card", () => {
    const html = render(row({ title: "zz", activity: "offline", sleeping: asleep }));
    expect(html).toMatch(/class="row-status" aria-label="Asleep · wakes on your next message"[^>]*>\s*<svg[^>]*data-icon="st-waiting"/);
    expect(html).not.toContain('data-icon="st-offline"');
    const c = chip(html)!;
    expect(c[1]).toBe("button");
    expect(c[2]).toContain("chip-wake");
    expect(c[3]).toContain("Asleep");
    expect(c[3]).toContain("Wake");
    expect(c[3]).not.toContain("Restart");
  });

  // Judge 9, finding 3: asleep with work to check, the row says what Needs
  // you says ("Ready to review"), "asleep" second, and keeps its Wake.
  it("asleep with work to check: the review icon, 'Ready to review · asleep' on line 2, Wake kept", () => {
    const html = render(row({ title: "zz", activity: "offline", sleeping: asleep, ready_to_check: { card: "c1", since: 1 } } as Partial<Instance>));
    expect(html).toMatch(/class="row-status" aria-label="Review it · asleep"[^>]*>\s*<svg[^>]*data-icon="st-review"/);
    expect(html).toContain('<span class="lineage row-ask">Ready to review · asleep</span>');
    expect(chip(html)![2]).toContain("chip-wake");
    expect(chip(html)![3]).toContain("Wake");
  });

  it("asleep with a Needs you card: the card's word leads the row, 'asleep' second", async () => {
    const { rowStatus } = await import("../components/sidebar/rowStatus");
    const inst = row({ title: "zz", activity: "offline", sleeping: asleep });
    const ss = deriveSessionState(inst, { activity: "offline", focused: null, now: NOW });
    expect(rowStatus(inst, ss, null, { state: "review", word: "Ready to review" })).toMatchObject({
      state: "review",
      icon: "st-review",
      needsYou: true,
      line: "Ready to review · asleep",
    });
    expect(rowStatus(inst, ss, null, { state: "failed", word: "PR didn't open" }).line).toBe("PR didn't open · asleep");
    // a landed card is a receipt: the row stays Asleep
    expect(rowStatus(inst, ss, null, { state: "landed", word: "Landed" }).state).toBe("asleep");
    expect(rowStatus(inst, ss, null, null).state).toBe("asleep");
  });

  it("its pane: 'Ready to review · asleep' on the line, and the body keeps Wake it now", async () => {
    const { tileStatus } = await import("../lib/tileState");
    const { PaneStatusBody } = await import("../components/grid/PaneStatus");
    const inst = row({ title: "zz", activity: "offline", sleeping: asleep, ready_to_check: { card: "c1", since: 1 } } as Partial<Instance>);
    const ss = deriveSessionState(inst, { activity: "offline", focused: null, now: NOW });
    const t = tileStatus(inst, ss, { now: NOW });
    expect(t).toMatchObject({ icon: "st-review", sentence: "Ready to review · asleep. Wakes on your next message", body: "asleep" });
    const body = renderToStaticMarkup(createElement(PaneStatusBody, { title: "zz", status: t }));
    expect(body).toContain("Ready to review");
    // "asleep. Wakes on your next message" is the status line's (above), said once.
    expect(body).not.toContain("wakes on your next message");
    expect(body).toContain("Wake it now");
    // with nothing to check it is the plain Asleep body
    const plain = tileStatus(row({ title: "zz", activity: "offline", sleeping: asleep }), ss, { now: NOW });
    expect(plain.sentence).toBe("Asleep. Wakes on your next message");
    expect(renderToStaticMarkup(createElement(PaneStatusBody, { title: "zz", status: plain }))).toContain(">Asleep<");
  });

  it("a remote device's sleeping row is read-only here: no Wake button", () => {
    const html = render(row({ title: "rig::zz", device: "rig", activity: "offline", sleeping: asleep } as Partial<Instance>));
    expect(html).not.toContain("chip-wake");
    expect(html).toContain('aria-label="Asleep · wakes on your next message"');
  });
});

describe("offlineRows — the Start all bar", () => {
  it("counts crashed agents and never a sleeping one", () => {
    const rows = [
      row({ title: "dead1", activity: "offline" }),
      row({ title: "dead2", activity: "offline" }),
      row({ title: "zz1", activity: "offline", sleeping: asleep }),
      row({ title: "zz2", activity: "offline", sleeping: asleep }),
      row({ title: "ok", activity: "idle" }),
    ];
    expect(offlineRows(rows).map((i) => i.title)).toEqual(["dead1", "dead2"]);
  });

  it("never counts a session asleep since a shutdown", () => {
    const off = { since: NOW / 1000 - 120, reason: "shutdown", freed_mb: 0 };
    expect(offlineRows([row({ title: "a", activity: "offline", sleeping: off })])).toEqual([]);
  });

  it("an all-asleep flock shows no bar at all", () => {
    expect(offlineRows([row({ title: "a", activity: "offline", sleeping: asleep }), row({ title: "b", activity: "offline", sleeping: asleep })])).toEqual([]);
  });
});

describe("the bell", () => {
  it("lists a crashed agent but not a sleeping one", () => {
    const items = attentionItems([
      row({ title: "dead", activity: "offline" }),
      row({ title: "zz", activity: "offline", sleeping: asleep }),
    ]);
    expect(items.map((i) => i.title)).toEqual(["dead"]);
  });
});

describe("the activity debounce across a wake", () => {
  it("a sleeping row drops the debounced reading, so the wake shows at once", () => {
    forceActivity("wk", "offline");
    noteActivity(row({ title: "wk", activity: "offline", sleeping: asleep }));
    // Woken: the first row is shown as-is, not held on "offline" two polls.
    noteActivity(row({ title: "wk", activity: "idle" }));
    expect(effectiveActivity(row({ title: "wk", activity: "idle" }))).toBe("idle");
  });
});

describe("held offline AND asleep", () => {
  // A held session refuses the wake, so it must never read "opening it wakes it".
  it("reads Offline with Restart with its reason, not Sleeping", () => {
    const inst = row({ activity: "offline", sleeping: asleep, held_offline: true, held_reason: "the server restarted" });
    const ss = deriveSessionState(inst, { now: NOW });
    expect(ss.label).toBe("Agent closed");
    expect(ss.held).toBe(true);
    expect(ss.hint).toContain("the server restarted");
    expect(ss.hint).not.toContain("wakes it");
    const html = render(inst);
    expect(chip(html)?.[2]).toContain("chip-held");
    expect(html).toContain("Restart");
    expect(html).not.toContain("chip-wake");
  });
});

describe("an automatic start that waited and then failed", () => {
  const failed = { error: "the worktree could not be created", at: NOW / 1000 - 60, prompt_preview: "Fix the login bug" };

  it("says Couldn't start, red, out of the bell and out of Start all", () => {
    const inst = row({ activity: "offline", start_failed: failed });
    const ss = deriveSessionState(inst, { now: NOW });
    expect(ss.label).toBe("Couldn't start");
    expect(ss.tone).toBe("broken");
    expect(ss.startFailed).toBe(true);
    expect(ss.inBell).toBe(false);
    expect(ss.restartable).toBe(false);
    expect(ss.hint).toContain("the worktree could not be created");
    expect(ss.hint).toContain("Its prompt: Fix the login bug");
    expect(offlineRows([inst])).toEqual([]);
  });

  it("is never a calm Starting or Sleeping row", () => {
    expect(deriveSessionState(row({ status: "loading", pending: true, start_failed: failed })).label).toBe("Couldn't start");
    expect(deriveSessionState(row({ activity: "offline", sleeping: asleep, start_failed: failed })).label).toBe("Couldn't start");
  });

  it("renders its error on the row and a red chip that opens its menu", () => {
    const html = render(row({ activity: "offline", start_failed: failed }));
    expect(chip(html)?.[2]).toContain("chip-startfail");
    expect(chip(html)?.[3]).toBe("Couldn&#x27;t start");
    expect(html).toContain("startfail-line");
    expect(html).toContain("the worktree could not be created");
  });
});

describe("a waiting row", () => {
  const w = { id: "lq1", title: "s", kind: "revive", since: Math.floor(Date.now() / 1000) - 180, reason: "", position: 2, why: "cap" };

  it("says what it is, how long and where in line, with Stop waiting beside Start anyway", () => {
    const html = render(row({ waiting_for_memory: w }));
    expect(html).toContain("waitmem-line");
    expect(html).toContain("Restart · waiting 3m · 2nd in line");
    expect(html).toContain("Waits · free slot");
    expect(html).toContain("Start anyway");
    expect(html).toContain("Stop waiting");
    expect(html).not.toMatch(/Waits · memory/);
  });
});
