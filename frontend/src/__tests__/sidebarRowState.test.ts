/** The rail row paints its dot AND its chip from ONE session state
 * (lib/sessionState) — the drift this pins against is a green dot beside an
 * "offline" chip. The vitest environment is node, so the row is rendered
 * through react-dom/server with the browser-only seams mocked. */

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
// react-dom/server insists on a server snapshot for useSyncExternalStore; the
// row's terminal-socket and code-map subscriptions pass none (they only ever
// render in a browser). Reading the client snapshot is what a browser does.
vi.mock("react", async (orig) => {
  const r = (await orig()) as typeof import("react");
  return {
    ...r,
    useSyncExternalStore: <T,>(sub: (cb: () => void) => () => void, get: () => T, getServer?: () => T) =>
      r.useSyncExternalStore(sub, get, getServer ?? get),
  };
});

const { queryClient } = await import("../state/queries");
const { SidebarRow, UncommittedMenu } = await import("../components/sidebar/SidebarRow");
const { deriveSessionState } = await import("../lib/sessionState");
const { rowStatus } = await import("../components/sidebar/rowStatus");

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
        onScreen: true, // an off-screen asking row would mount its answer strip
        dropCue: null,
        onDragState: () => {},
        onDropCue: () => {},
        onDropRow: () => {},
      })
    )
  );
}

// The 1.0 row (SPEC §5.2): no state word, no dot, no chip on the row. The
// status icon on the left says the state; its tooltip (and the row's aria
// label) carry the word and one detail. A chip that carries a remedy
// (Restart, Wake, Commit…) is in the row's hover card, in the same markup.
const icon = (html: string) => /class="row-status[^"]*"[^>]*>\s*<svg[^>]*data-icon="([^"]+)"/.exec(html)?.[1] || "";
const tip = (html: string) => /class="row-status[^"]*" aria-label="([^"]*)"/.exec(html)?.[1] || "";
const line2 = (html: string) => /<div class="row-l2">([\s\S]*?)<\/div>/.exec(html)?.[1].replace(/<[^>]+>/g, "") || "";
const card = (html: string) => /<div class="row-card"[\s\S]*$/.exec(html)?.[0] || "";
const chip = (html: string) => /<(span|button)[^>]*class="stagechip ([^"]*)"[^>]*>(.*?)<\/\1>/.exec(card(html));

describe("SidebarRow — the status icon and its words come from the one state", () => {
  it.each(["working", "clarify", "limit", "offline", "idle"])("activity %s", (activity) => {
    const inst = row({ title: "same-" + activity, activity });
    const ss = deriveSessionState(inst);
    const want = rowStatus(inst, ss);
    const html = render(inst);
    expect(icon(html)).toBe(want.icon);
    expect(tip(html)).toBe(want.tip.replace(/&/g, "&amp;"));
    // The row's own markup before the card never prints the state word.
    const rowOnly = html.slice(0, html.indexOf('<div class="row-card"'));
    expect(rowOnly).not.toMatch(/class="stagechip/);
    expect(rowOnly).not.toMatch(/class="dot /);
    // The row's aria label carries the word.
    expect(html).toMatch(new RegExp('<li [^>]*aria-label="same-' + activity + ", " + want.word.toLowerCase()));
  });

  it("a crashed agent is the red icon, and its card keeps Restart", () => {
    const html = render(row({ title: "dead", status: "running", activity: "offline" }));
    expect(icon(html)).toBe("st-offline");
    expect(tip(html)).toBe("Agent closed");
    const c = chip(html)!;
    expect(c[1]).toBe("button"); // the chip IS the Restart action
    expect(c[2]).toContain("chip-restart");
    expect(c[3]).toContain("Agent closed");
    expect(c[3]).toContain("Restart");
  });

  it("a limited agent waits, muted, and offers no Restart", () => {
    const html = render(row({ title: "lim", activity: "limit" }));
    expect(icon(html)).toBe("st-waiting");
    expect(tip(html)).toMatch(/^Waits/);
    expect(html).not.toContain("chip-restart");
  });

  it("an idle committed branch is Idle, never \"Committed\"; with an open check card it is Review it", () => {
    const html = render(row({ title: "done", activity: "idle", stage: "committed" }));
    expect(icon(html)).toBe("st-idle");
    expect(tip(html)).toBe("Idle · ready for your next message");
    expect(html).not.toContain("Committed");
    const ready = render(row({ title: "ready", activity: "idle", stage: "committed", ready_to_check: { card: "rv_x", since: 1 } } as never));
    expect(icon(ready)).toBe("st-review");
    expect(line2(ready)).toBe("Ready to review");
  });

  it("a session that needs you: its icon is the door to Needs you, line 2 is the ask", () => {
    const pc = render(row({ title: "pc", activity: "idle", stage: "interrupt" }));
    expect(icon(pc)).toBe("st-failed");
    expect(tip(pc)).toBe("Failed · pre-commit");
    expect(line2(pc)).toBe("Pre-commit failed");
    expect(pc).toContain('class="inst-row needs-you"');
    const q = render(row({ title: "q", activity: "clarify" }));
    expect(icon(q)).toBe("st-asks");
    expect(q).toContain('class="inst-row needs-you"');
    // An idle row is calm: its icon opens nothing.
    expect(render(row({ title: "calm", activity: "idle" }))).toContain('class="inst-row"');
  });

  it("a row idle on uncommitted changes says so in its tooltip; its card offers Commit / Carry on", () => {
    const now = Date.now() / 1000;
    const dirty = {
      activity: "idle",
      activity_since: now - 25 * 60,
      diff_stat: { files: 3, additions: 120, deletions: 4, uncommitted: { files: 3, additions: 120, deletions: 4 } } as never,
    };
    const html = render(row({ title: "left", ...dirty }));
    expect(icon(html)).toBe("st-idle");
    expect(tip(html)).toBe("Idle · 3 uncommitted files");
    const c = chip(html)!;
    expect(c[1]).toBe("button");
    expect(c[3]).toBe("3 files uncommitted");
    expect(c[2]).toContain("chip-uncommitted");
    expect(c[2]).not.toContain("tone-attention");
    expect(c[2]).not.toContain("chip-needs");
    expect(html).toContain('aria-label="3 files uncommitted · idle 25m — Commit or tell the agent to carry on"');
    expect(html).toContain('aria-haspopup="menu"');
    expect(html).not.toMatch(/unfinished work|possibly stuck/);
    // Another device's row: the words only (its actions are on that device).
    const remote = chip(render(row({ title: "rig::left", device: "rig", ...dirty } as Partial<Instance>)))!;
    expect(remote[1]).toBe("span");
    expect(remote[3]).toBe("3 files uncommitted");
  });

  it("the uncommitted chip's menu is Commit… and Carry on", () => {
    const html = renderToStaticMarkup(createElement(UncommittedMenu, { title: "left", text: "3 files uncommitted · idle 25m", onDone: () => {} }));
    expect(html).toContain('<div class="sm-head">3 files uncommitted · idle 25m</div>');
    expect(html).toContain('data-menu="commit"');
    expect(html).toContain("Commit…");
    expect(html).toContain('data-menu="carry-on"');
    expect(html).toContain("Carry on");
  });

  it("a starting row waits, muted", () => {
    const html = render(row({ title: "new", status: "loading" }));
    expect(icon(html)).toBe("st-waiting");
    // The table's word (words/words.json "waiting"), starting as its detail.
    expect(tip(html)).toBe("Waits · starting");
  });
});

describe("SidebarRow — the card's lines don't repeat the state", () => {
  const now = Date.now() / 1000;
  const subLines = (html: string) => [...html.matchAll(/<span class="lineage[^"]*"[^>]*>(.*?)<\/span>/g)].map((m) => m[1]);
  const worker = (inst: Instance, nested: boolean) =>
    renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: queryClient },
        createElement(SidebarRow, {
          inst,
          idx: 0,
          onScreen: true,
          parentLive: true,
          nest: nested ? { depth: 1, more: false, guides: [], stem: false } : undefined,
          dropCue: null,
          onDragState: () => {},
          onDropCue: () => {},
          onDropRow: () => {},
        })
      )
    );

  it("same state → the age only: a Working lane reads → PR · 32m", () => {
    const html = render(row({ title: "lane-work", activity: "working", activity_since: now - 32 * 60, lane: { target: "pr", ask_first: false } } as never));
    expect(tip(html)).toBe("Working");
    expect(html).toContain('<span class="sl-lead">→ PR</span>');
    expect(html).toContain('<span class="sl-rest"> · 32m</span>');
    // The line's tooltip keeps the full words.
    expect(html).toMatch(/title="→ PR · working 32m/);
  });

  it("same state → the age only: a working worker reads 6m, not working · 6m", () => {
    const html = worker(row({ title: "w-nest", parent: "lead", activity: "working", activity_since: now - 6 * 60 } as never), true);
    expect(tip(html)).toBe("Working");
    expect(subLines(html)).toEqual(["6m"]);
    expect(html).toMatch(/title="working · 6m\n/);
  });

  it("a detail the chip doesn't say is kept: the parent's name stays", () => {
    const html = worker(row({ title: "w-flat", parent: "lead", activity: "working", activity_since: now - 6 * 60 } as never), false);
    expect(subLines(html)).toEqual(["from lead · 6m"]);
  });

  it("nothing left → no sub-line: a lane idle drops its · idle; a worker at the limit says only why it waits", () => {
    const idle = render(row({ title: "lane-idle", activity: "idle", lane: { target: "pr", ask_first: false } } as never));
    expect(idle).toContain('<span class="sl-lead">→ PR</span>');
    expect(idle).not.toContain("sl-rest");
    const lim = worker(row({ title: "w-lim", parent: "lead", activity: "limit" } as never), true);
    expect(tip(lim)).toMatch(/^Waits/);
    // Its worker line ("usage limit — waiting") only said the state, so it
    // is dropped; the one line left says why it waits. With no line at all
    // the row showed no words, and a session stuck at its limit read as one
    // at work (second desktop walk).
    expect(subLines(lim)).toEqual(["Waits for its usage limit to reset"]);
    expect(lim).not.toContain("usage limit — waiting");
    expect(lim).not.toContain("has-lineage");
  });
});
