/** Fair share (backend core/fair_share.py; lib/fairShare): a slowed session
 * shows a "slowed" marker on its rail row with the server's reason as the
 * tooltip, its long-command chip says so too, and the menus offer Give it full
 * speed / Never slow this session down. Rendered through react-dom/server
 * (the vitest environment is node) with the browser-only seams mocked, as
 * sidebarRowState.test.ts does. */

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
const { SidebarRow, SlowedMenu, LongCommandMenu } = await import("../components/sidebar/SidebarRow");
const { fairShareOf, isSlowed, slowedNote, slowedTitle, SLOWED_LABEL } = await import("../lib/fairShare");

const WHY =
  "Slowed to make room: its commands kept 3.9 CPU cores busy for 4 min while the machine was overloaded. Other sessions get the CPU first; this one still uses every cycle they leave idle. Nothing was stopped.";
const slowed = { slowed: true, weight: 50, why: WHY, since: 1, pinned: false, full_speed: false };

const row = (o: Partial<Instance>): Instance =>
  ({
    title: "s",
    branch: "feat/x",
    repo: "r",
    folder: "/tmp/r",
    program: "claude",
    status: "running",
    stage: "agent",
    activity: "working",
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
        onScreen: true,
        dropCue: null,
        onDragState: () => {},
        onDropCue: () => {},
        onDropRow: () => {},
      })
    )
  );
}

describe("fair share words", () => {
  it("reads the row's word, absent on an older server", () => {
    expect(fairShareOf(row({}))).toBeNull();
    expect(isSlowed(row({}))).toBe(false);
    expect(isSlowed(row({ fair_share: slowed }))).toBe(true);
    expect(isSlowed(row({ fair_share: { ...slowed, slowed: false, pinned: true } }))).toBe(false);
  });
  it("the tooltip is the server's reason, then what a click offers", () => {
    expect(slowedTitle(slowed)).toBe(WHY + " — click to give it full speed or never slow it down");
    expect(slowedNote(row({ fair_share: slowed }))).toContain("nothing was stopped");
    expect(slowedNote(row({}))).toBe("");
  });
});

describe("the rail row", () => {
  it("a slowed session shows the marker with the reason as its tooltip", () => {
    const html = render(row({ title: "heavy", fair_share: slowed }));
    const m = /<button[^>]*class="stagechip bgchip bg-slowed"[^>]*title="([^"]*)"[^>]*>([^<]*)<\/button>/.exec(html);
    expect(m, html).toBeTruthy();
    expect(m![2]).toBe(SLOWED_LABEL);
    expect(m![1]).toContain("Slowed to make room");
    expect(m![1]).toContain("Nothing was stopped");
  });
  it("no marker when not slowed (pinned, or nothing to say)", () => {
    expect(render(row({ title: "calm" }))).not.toContain("bg-slowed");
    expect(render(row({ title: "pin", fair_share: { ...slowed, slowed: false, pinned: true, why: "" } }))).not.toContain("bg-slowed");
  });
  it("the long-command chip says it is slowed too", () => {
    const html = render(
      row({
        title: "both",
        fair_share: slowed,
        long_commands: [{ key: "1:1", pid: 1, title: "both", command: "pytest -n 8", elapsed_s: 600, cpu_pct: 380 }],
      })
    );
    const m = /<button[^>]*class="stagechip bgchip bg-long"[^>]*title="([^"]*)"/.exec(html);
    expect(m, html).toBeTruthy();
    expect(m![1]).toContain("Slowed to make room for other work");
  });
});

describe("the menus", () => {
  it("the marker's menu: why, Give it full speed, Never slow this session down", () => {
    const html = renderToStaticMarkup(createElement(SlowedMenu, { title: "heavy", fair: slowed, onDone: () => {} }));
    expect(html).toContain(WHY);
    expect(html).toContain('data-menu="full-speed"');
    expect(html).toContain("Give it full speed");
    expect(html).toContain('data-menu="never-slow"');
  });
  it("the long-command menu offers full speed only while slowed", () => {
    const cmds = [{ key: "1:1", pid: 1, title: "x", command: "make", elapsed_s: 600, cpu_pct: 99 }];
    const on = renderToStaticMarkup(createElement(LongCommandMenu, { title: "x", cmds, fair: slowed, onDone: () => {} }));
    const off = renderToStaticMarkup(createElement(LongCommandMenu, { title: "x", cmds, onDone: () => {} }));
    expect(on).toContain('data-menu="full-speed"');
    expect(off).not.toContain('data-menu="full-speed"');
  });
});
