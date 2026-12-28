/** T-163: every 0.24 session action is still one menu away (SPEC §12.2;
 * research/round-5-parity.md rows M6–M31, P3–P42, S31–S53, DV17).
 *
 * Each test is a click path from a fresh window: it builds the menu the way
 * the app does (lib/sessionMenu's model for a real session row, composed as
 * grid/Pane composes it, then lib/paneHeader tileMenuEntries), walks the
 * labels a person reads, presses the row and checks what it did (the server
 * call, the dialog asked for, the view shown). Rows that already worked in
 * 1.0 are pinned where they live (listed in the T-163 report); this file
 * pins what T-163 placed or restored. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Caps, Instance } from "../api/types";
import type { MenuEntry, MenuItem } from "../components/ui/Menu";
import { code, css } from "./sourceText";

const apiMock = vi.fn();
const instApiMock = vi.fn();
vi.mock("../api/client", async (orig) => ({
  ...((await orig()) as object),
  api: (...a: unknown[]) => apiMock(...a),
  instApi: (...a: unknown[]) => instApiMock(...a),
}));
const toast = vi.fn();
vi.mock("../lib/toast", () => ({ toast: (...a: unknown[]) => toast(...a) }));
vi.mock("../lib/errorPop", () => ({ errorPop: vi.fn(), confirmPop: vi.fn() }));
vi.mock("../lib/terminals", () => ({ focusTerm: vi.fn(), releaseTerms: vi.fn() }));
const openVerifyForm = vi.fn();
vi.mock("../components/behaviors/VerifyStartForm", () => ({ openVerifyForm: (...a: unknown[]) => openVerifyForm(...a) }));
const stopVerifying = vi.fn(async () => true);
vi.mock("../lib/verifyActions", async (orig) => ({ ...((await orig()) as object), stopVerifying: (...a: unknown[]) => stopVerifying(...(a as [])) }));
const startPrReview = vi.fn();
vi.mock("../lib/prReview", async (orig) => ({
  ...((await orig()) as object),
  prReviewSupported: () => true,
  startPrReview: (...a: unknown[]) => startPrReview(...a),
}));
const openSettings = vi.fn();
vi.mock("../lib/openSettings", async (orig) => ({ ...((await orig()) as object), openSettings: (...a: unknown[]) => openSettings(...a) }));
const plan = { current: null as unknown };
vi.mock("../lib/stage", async (orig) => ({ ...((await orig()) as object), cachedPlanFor: () => plan.current }));
const rebaseRemoteAndPush = vi.fn(async () => true);
vi.mock("../lib/sessionActions", async (orig) => ({
  ...((await orig()) as object),
  rebaseRemoteAndPush: (...a: unknown[]) => rebaseRemoteAndPush(...(a as [])),
}));
const fixChecks = vi.fn(async () => ({ queued: true, checks: 2 }));
const resolveComments = vi.fn(async () => ({ queued: true, threads: 3 }));
const setPrWatch = vi.fn(async () => ({ mode: "standing" }));
vi.mock("../lib/prChecks", async (orig) => ({
  ...((await orig()) as object),
  fixChecks: (...a: unknown[]) => fixChecks(...(a as [])),
  resolveComments: (...a: unknown[]) => resolveComments(...(a as [])),
  setPrWatch: (...a: unknown[]) => setPrWatch(...(a as [])),
}));
const stopLongCommand = vi.fn(async () => true);
const leaveLongCommand = vi.fn(async () => true);
vi.mock("../lib/longCommands", async (orig) => ({
  ...((await orig()) as object),
  stopLongCommand: (...a: unknown[]) => stopLongCommand(...(a as [])),
  leaveLongCommand: (...a: unknown[]) => leaveLongCommand(...(a as [])),
}));
const giveFullSpeed = vi.fn(async () => true);
vi.mock("../lib/fairShare", async (orig) => ({ ...((await orig()) as object), giveFullSpeed: (...a: unknown[]) => giveFullSpeed(...(a as [])) }));

const { actionCtx } = await import("../lib/sessionActionTable");
const { sessionMenu } = await import("../lib/sessionMenu");
const { withVerifyVerdict } = await import("../lib/stage");
const { withPrReviewItem } = await import("../components/sidebar/prReviewMenu");
const { tileMenuEntries, promptLineShown, togglePaneItem, resolvePaneHeader, PANE_LINES } = await import("../lib/paneHeader");
const { withTileVerify, workerBody, canStartWorker, watchingChip, WatchingChip } = await import("../components/grid/TileMenuExtras");
const { useUi } = await import("../state/store");
const { rowLinks } = await import("../components/sidebar/rowLinks");
const { branchMenu, behindText } = await import("../components/bars/items/session/SessionItems");
const { helpEntries } = await import("../components/help/HelpMenu");
const { longCommandActions, notifFromEvent } = await import("../components/NotificationsBell");
const { buildSheet } = await import("../components/palette/ShortcutsSheet");
const { KEYMAP, listenForTalk, talkHeard } = await import("../lib/keymap");

const CAPS: Caps = { git: true, tailscale: true, ticketing: true, github: true };
const row = (o: Partial<Instance> = {}) =>
  ({ title: "api-auth", status: "ready", branch: "feat/reset", path: "/w/api/api-auth", repo: "/w/api", git_repo: true, provider: "claude", ...o }) as Instance;

const noop = () => {};
/** The tile's ⋯ for `inst`, composed as grid/Pane composes it. */
function tile(inst: Instance, extra: Record<string, unknown> = {}): MenuEntry[] {
  const model = withPrReviewItem(withTileVerify(withVerifyVerdict(sessionMenu(inst, actionCtx(inst.title, { inst, caps: CAPS }), { visibleTabs: [] }), inst), inst), inst);
  return tileMenuEntries(model, { onClose: noop, onConfirm: noop, ...extra } as never);
}
const items = (es: MenuEntry[]) => es.filter((e): e is MenuItem => e.kind !== "group");
const labels = (es: MenuEntry[]) => items(es).map((e) => e.label);
/** Walk a label path ("Git", "Run the check") and return the last row. */
function path(es: MenuEntry[], ...steps: string[]): MenuItem {
  let at = es;
  let hit: MenuItem | undefined;
  for (const s of steps) {
    hit = items(at).find((e) => e.label === s);
    if (!hit) throw new Error("no row \u201c" + s + "\u201d in [" + labels(at).join(", ") + "]");
    at = hit.submenu || [];
  }
  return hit!;
}
const press = (r: MenuItem) => {
  expect(r.disabled, r.label + " is greyed: " + r.disabled).toBeFalsy();
  r.onSelect!();
};

beforeEach(() => {
  apiMock.mockReset();
  apiMock.mockImplementation(() => new Promise(() => {}));
  instApiMock.mockReset();
  instApiMock.mockImplementation(() => new Promise(() => {}));
  plan.current = null;
});
afterEach(() => vi.clearAllMocks());

describe("the tile ⋯, row by row", () => {
  it("M6: a Verify row sits between Git and History; never verified, it is the row itself and starts it", () => {
    const es = tile(row());
    const ls = labels(es);
    expect(ls.indexOf("Verify")).toBe(ls.indexOf("Git") + 1);
    // History (when the head shows it) and Move to come after.
    expect(ls.indexOf("Move to")).toBeGreaterThan(ls.indexOf("Verify"));
    expect(path(es, "Verify").submenu).toBeUndefined();
    press(path(es, "Verify"));
    expect(openVerifyForm).toHaveBeenCalledWith("api-auth");
  });

  it("M6: once it has been verified, Verify again and the steps both stay (0.24's pane lost Verify again)", () => {
    const es = tile(row({ verify: { state: "passed", plan: "p1" } as never }));
    expect(labels(path(es, "Verify").submenu!)).toEqual(["Verify again", "Verify steps…"]);
    press(path(es, "Verify", "Verify again"));
    expect(openVerifyForm).toHaveBeenCalledWith("api-auth");
  });

  it("M6: while its agent works the steps, Stop verifying stops it", () => {
    const es = tile(row({ verify: { state: "verifying", plan: "p9" } as never }));
    press(path(es, "Verify", "Stop verifying"));
    expect(stopVerifying).toHaveBeenCalledWith("p9", "api-auth");
  });

  it("M7: Verify steps… is under the same row's ›", () => {
    const es = tile(row({ verify: { state: "failed", plan: "p1" } as never }));
    expect(labels(path(es, "Verify").submenu!)).toContain("Verify steps…");
    // Never also in Git.
    expect(labels(path(es, "Git").submenu!)).not.toContain("Verify steps…");
  });

  it("P42: Open the agent verifying, when another session works the steps", () => {
    plan.current = { id: "p1", run_session: "api-auth-verify", branch: "feat/reset", runs: [] };
    const es = tile(row({ verify: { state: "verifying", plan: "p1" } as never }));
    press(path(es, "Verify", "Open the agent verifying"));
    expect(useUi.getState().view).toBe("grid");
  });

  it("M8: Git › Run the check runs the project's check command", () => {
    const es = tile(row({ check: { state: "failed" } as never }));
    press(path(es, "Git", "Run the check"));
    expect(instApiMock).toHaveBeenCalledWith("api-auth", "/check", { method: "POST" });
  });

  it("M9: Git › Have an agent review the PR runs the PR review route on its PR", () => {
    const es = tile(row({ pr_url: "https://github.com/o/r/pull/7" }));
    press(path(es, "Git", "Have an agent review the PR"));
    expect(startPrReview).toHaveBeenCalledWith({ session: "api-auth" });
  });

  it("M10: Bring work home… is a row of its own on a peer's shared folder", () => {
    const es = tile(row({ peer_share: true }));
    press(path(es, "Bring work home…"));
    expect(openSettings).toHaveBeenCalled();
    expect(labels(tile(row()))).not.toContain("Bring work home…");
  });

  it("M13: Move to › Another project… opens the move to a project", () => {
    const es = tile(row());
    press(path(es, "Move to", "Another project…"));
    expect(useUi.getState().openDialog).toBe("move-repo");
    useUi.getState().closeDialog();
  });

  it("M18: Keep open is a switch on a worker that closes by itself", () => {
    const es = tile(row({ auto_close: { keep_open: false, orphan_of: "", closes_at: null, why: "" } as never }));
    const keep = path(es, "Keep open");
    expect(keep.checked).toBe(false);
    press(keep);
    expect(instApiMock).toHaveBeenCalledWith("api-auth", "/keep-open", { method: "POST", json: { keep: true } });
  });

  it("M19: Add to Favorites is on the tile ⋯ itself, not in More", () => {
    const es = tile(row());
    expect(labels(path(es, "More").submenu!)).not.toContain("Add to Favorites");
    press(path(es, "Add to Favorites"));
    expect(apiMock).toHaveBeenCalledWith("/api/favorites", { method: "POST", json: { title: "api-auth", on: true } });
    const on = path(tile(row({ favorite: true })), "In Favorites");
    expect(on.checked).toBe(true);
  });

  it("M25: Move out of <group> stays in More on a grouped session", () => {
    // Its own test pins the group lookup (laneActions); here, the label's home.
    expect(code("lib/paneHeader.ts")).not.toContain('"detach",');
    expect(code("lib/sessionMenu.ts")).toContain('label: "Move out of " + group.name');
  });

  it("M31: Project setup › Setup log and Run the setup again", () => {
    const es = tile(row({ setup: { state: "failed" } as never }));
    expect(labels(path(es, "Project setup").submenu!)).toEqual(["Setup log", "Run the setup again"]);
    press(path(es, "Project setup", "Setup log"));
    expect(instApiMock).toHaveBeenCalledWith("api-auth", "/setup?lines=40");
    press(path(es, "Project setup", "Run the setup again"));
    expect(instApiMock).toHaveBeenCalledWith("api-auth", "/setup/rerun", { method: "POST" });
    expect(labels(path(es, "More").submenu!)).not.toContain("Setup log");
  });

  it("M23: More › Open on the canvas (never the old Overview word)", () => {
    const es = tile(row());
    press(path(es, "More", "Open on the canvas"));
    expect(labels(path(es, "More").submenu!)).not.toContain("Show in the Overview");
  });

  it("W14: Workers › Start a worker from here… (and on a lead, in Team ›)", () => {
    const start = vi.fn();
    const workers = [{ key: "split", label: "Let the agent split this now", why: "", run: noop }];
    const es = tile(row(), { workers, onStartWorker: start });
    press(path(es, "Workers", "Start a worker from here…"));
    expect(start).toHaveBeenCalledOnce();
    const lead = tile(row(), { workers, onStartWorker: start, team: { count: 2, open: noop } });
    press(path(lead, "Team \u00b7 2 workers", "Start a worker from here…"));
    expect(start).toHaveBeenCalledTimes(2);
  });

  it("W14: the worker it starts forks from this session: its project, its branch, a worker's name, its agent", () => {
    const body = workerBody(row(), "write the tests", ["api-auth-w1"]);
    expect(body).toMatchObject({ parent: "api-auth", spawned: true, program: "claude", title: "api-auth-w2" });
    expect(String(body.repo_path)).toBe("/w/api/api-auth");
    expect(canStartWorker(row())).toBe(true);
    expect(canStartWorker(row({ peer_share: true }))).toBe(false);
    expect(canStartWorker(row({ device: "mac-mini" }))).toBe(false);
  });

  it("P5: Account › Model on a session that runs on a key", () => {
    const pick = vi.fn();
    const es = tile(row(), {
      accounts: [{ id: "", label: "App default (OpenRouter)", current: true }],
      onAccount: noop,
      models: { current: "", choices: ["anthropic/claude-x", "openai/o-y"], pick },
    });
    expect(path(es, "Account", "Account default").checked).toBe(true);
    press(path(es, "Account", "openai/o-y"));
    expect(pick).toHaveBeenCalledWith("openai/o-y");
  });

  it("Pane wires the tile's rows (withTileVerify, Start a worker, Model) and the Watching chip", () => {
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("withTileVerify(");
    expect(pane).toContain("onStartWorker: flockShown && canStartWorker(inst) ? () => openStartWorker(inst) : null");
    expect(pane).toContain("models: modelChoices");
    expect(code("components/grid/PaneHead.tsx")).toContain("<WatchingChip inst={inst} me={me} />");
  });
});

describe("the tile head", () => {
  const ME = "me";
  const viewers = { me: { name: "Ada", device: "l", since: 1 }, bob: { name: "Bob", device: "d", since: 2 } } as never;

  it("DV17: Watching ▾ · Take control on a shared session; Take control posts the driver route", () => {
    const onDrive = vi.fn();
    const chip = watchingChip({ title: "api-auth", viewers, driver: "bob", driver_name: "Bob" }, ME, { guests: [], onDrive, onFollow: noop, onChat: noop })!;
    expect(chip.label).toBe("Watching");
    expect(chip.take).toBe(true);
    press(path(chip.entries, "Take control"));
    expect(onDrive).toHaveBeenCalledWith("take");
    const html = renderToStaticMarkup(createElement(WatchingChip, { inst: { title: "api-auth", viewers, driver: "bob", driver_name: "Bob" }, me: ME }));
    expect(html).toContain(">Watching<");
    expect(html).toContain(">Take control</button>");
  });

  it("DV17: Driving ▾ lets go; a guest on it can be followed; the chat opens", () => {
    const onDrive = vi.fn();
    const onFollow = vi.fn();
    const onChat = vi.fn();
    const chip = watchingChip({ title: "api-auth", viewers, driver: "me" }, ME, {
      guests: [{ link: "g1", label: "Pat", following: false }],
      onDrive,
      onFollow,
      onChat,
    })!;
    expect(chip.label).toBe("Driving");
    press(path(chip.entries, "Let go"));
    expect(onDrive).toHaveBeenCalledWith("release");
    press(path(chip.entries, "Follow Pat"));
    expect(onFollow).toHaveBeenCalledWith("g1");
    press(path(chip.entries, "Open the chat"));
    expect(onChat).toHaveBeenCalled();
  });

  it("DV17: nothing while you are alone on it", () => {
    expect(watchingChip({ title: "a", viewers: { me: { name: "Ada", device: "l", since: 1 } } as never, driver: "me" }, ME, { guests: [], onDrive: noop, onFollow: noop, onChat: noop })).toBeNull();
  });

  it("P15: Your last prompt is a Tile head line, on by default, and switches off", () => {
    expect(PANE_LINES.map((d) => d.label)).toEqual(["Your last prompt"]);
    expect(promptLineShown(null)).toBe(true);
    const off = togglePaneItem(null, "prompt");
    expect(promptLineShown(off)).toBe(false);
    expect(off.hidden).toContain("prompt");
    expect(resolvePaneHeader(off).lines).toEqual(["prompt"]);
    // The pane pins the latest prompt at live when it is on; the mask over
    // the TUI's own row only while scrolled back.
    const pane = code("components/grid/Pane.tsx");
    expect(pane).toContain("const livePin = !ghost && !!task && promptLineOn;");
    expect(pane).toContain("{hasPin ? (");
    expect(pane).toContain('{ghost ? <div className="ghost-row-mask" aria-hidden="true" /> : null}');
    expect(code("components/customize/PaneHeaderPicker.tsx")).toContain('{rows(r.lines, "lines")}');
  });
});

describe("the bottom bar's branch item", () => {
  const b = (o: Partial<Instance> = {}) => row({ pr_url: "https://github.com/o/r/pull/318", ...o });

  it("P3: says · 3 behind, and Sync in its menu rebases and pushes", () => {
    expect(behindText(3)).toBe("3 behind");
    expect(behindText(0)).toBe("");
    const sync = path(branchMenu(b({ behind: 3 })), "Sync");
    expect(sync.detail).toBe("3 behind");
    press(sync);
    expect(rebaseRemoteAndPush).toHaveBeenCalledWith("api-auth", "origin");
    expect(labels(branchMenu(b()))).not.toContain("Sync");
    expect(code("components/bars/items/session/SessionItems.tsx")).toContain('{behind && " \\u00b7 " + behind}');
  });

  it("P19: Fix checks, Resolve comments and Watch the PR, each when it applies", async () => {
    const doc = { checks: [{ state: "failed" }], comments: { unresolved: 3, error: "" }, watch: { mode: "off" } } as never;
    const es = branchMenu(b({ merge_state: { checks: "failed" } as never }), { doc });
    press(path(es, "Fix checks"));
    expect(fixChecks).toHaveBeenCalledWith("api-auth");
    press(path(es, "Resolve comments"));
    expect(resolveComments).toHaveBeenCalledWith("api-auth");
    const watch = path(es, "Watch the PR");
    expect(watch.checked).toBe(false);
    press(watch);
    expect(setPrWatch).toHaveBeenCalledWith("api-auth", "standing");
    // No failing checks, no open threads: neither is offered; no PR, no Watch.
    const calm = labels(branchMenu(b()));
    expect(calm).not.toContain("Fix checks");
    expect(calm).not.toContain("Resolve comments");
    expect(labels(branchMenu(row()))).not.toContain("Watch the PR");
  });
});

describe("the sidebar row", () => {
  it("S36: line 2 carries the chip's action as a link: Start anyway · Stop waiting", () => {
    expect(rowLinks({ waiting: true }).map((l) => l.label)).toEqual(["Start anyway", "Stop waiting"]);
    expect(rowLinks({ parentChip: { kind: "wrap", label: "Wrap up workers" } }).map((l) => l.label)).toEqual(["Wrap up workers"]);
    expect(rowLinks({ startFailed: true }).map((l) => l.id)).toEqual(["start-failed"]);
    expect(rowLinks({ held: true }).map((l) => l.label)).toEqual(["Restart"]);
    expect(rowLinks({ restartable: true, restartLabel: "Start" }).map((l) => l.label)).toEqual(["Start"]);
    expect(rowLinks({ sleeping: true }).map((l) => l.label)).toEqual(["Wake"]);
    expect(rowLinks({ uncommitted: true }).map((l) => l.label)).toEqual(["Commit…", "Carry on"]);
    // Another computer's row, one being closed, a paused one: no links.
    expect(rowLinks({ uncommitted: true, remote: true })).toEqual([]);
    expect(rowLinks({ waiting: true, ending: true })).toEqual([]);
    expect(rowLinks({ sleeping: true, paused: true })).toEqual([]);
  });

  it("S36: the row draws them on line 2 and runs each one's action", () => {
    const r = code("components/sidebar/SidebarRow.tsx");
    expect(r).toContain("{!editing && !moveLine && !closing && !arriving && l2LinkEls}");
    for (const call of ["startWaiting(title)", "cancelWaiting(title, !!wait?.creates)", "pasteWrapup(title)", "wakeSession(title)", "commitSession(title)", "carryOn(title)"])
      expect(r).toContain(call);
    // Sign in / Install: the AgentBlockedChip itself, as a link.
    expect(r).toContain('<AgentBlockedChip block={noAgent} title={title} className="row-l2-link" hint={ss.hint} />');
    expect(css("components/sidebar/SidebarRow.css")).toContain(".inst .row-l2 > .row-l2-links");
  });

  it("S31: the shortcut sheet says Double-click a row opens it in your editor", () => {
    const nav = buildSheet().find(([g]) => g === "Navigation")![1];
    expect(nav.map((r) => r[0] + " = " + r[1])).toContain("Double-click a row = Open the session in your editor");
  });
});

describe("Help and the bell", () => {
  const acts = { ask: vi.fn(), stopAll: noop, shortcuts: noop, docs: noop, tour: noop, whatsNew: noop, report: vi.fn(), about: noop, drafts: vi.fn(), restart: noop, updates: noop };
  const state = { version: "1.0.0", update: { kind: "current" as const }, page: null, drafts: 0, guest: false };

  it("S52: Ask how something works… is Help's first row", () => {
    const es = helpEntries(state, acts);
    expect(labels(es)[0]).toBe("Ask how something works…");
    press(path(es, "Ask how something works…"));
    expect(acts.ask).toHaveBeenCalled();
  });

  it("S53: Report a problem… lists agents' drafts and opens them with Send", () => {
    const r = path(helpEntries({ ...state, drafts: 2 }, acts), "Report a problem…");
    expect(r.sub).toBe("2 drafts from your agents");
    press(r);
    expect(acts.drafts).toHaveBeenCalled();
    press(path(helpEntries(state, acts), "Report a problem…"));
    expect(acts.report).toHaveBeenCalled();
    expect(code("components/feedback/FeedbackDialog.tsx")).toContain('"Send"');
  });

  it("S39: a long command's bell row has Stop it, Let it run, Full speed", () => {
    const as = longCommandActions("api-auth", 42, true);
    expect(as.map((a) => a.label)).toEqual(["Stop it", "Let it run", "Full speed"]);
    void as[0].run();
    expect(stopLongCommand).toHaveBeenCalledWith("api-auth", 42);
    void as[1].run();
    expect(leaveLongCommand).toHaveBeenCalledWith("api-auth", 42);
    void as[2].run();
    expect(giveFullSpeed).toHaveBeenCalledWith("api-auth");
    expect(longCommandActions("api-auth", 42, false).map((a) => a.label)).toEqual(["Stop it", "Let it run"]);
    const n = notifFromEvent({ event: "session.long_command", session: "api-auth", data: { pid: 42, command: "npm test", elapsed_s: 900 } } as never)!;
    expect(n.actions!.map((a) => a.label)).toEqual(["Stop it", "Let it run"]);
  });
});

describe("keys a terminal needs", () => {
  it("T6: Ctrl+T / Alt+Space dictate only while a mic listens; otherwise the terminal keeps them", () => {
    const talk = KEYMAP.filter((b) => b.id === "talk" || b.aliasOf === "talk");
    expect(talk).toHaveLength(2);
    expect(talkHeard()).toBe(false);
    for (const b of talk) expect(b.when!()).toBe(false);
    const off = listenForTalk();
    for (const b of talk) expect(b.when!()).toBe(true);
    off();
    off(); // twice is once
    expect(talkHeard()).toBe(false);
    expect(code("components/TopBarMic.tsx")).toContain("const unlisten = listenForTalk();");
  });
});
