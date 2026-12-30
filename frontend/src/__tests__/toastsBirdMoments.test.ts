/// <reference types="vite/client" />
/** T-027 · Toasts, bell and bird moments (SPEC §3.1, §3.2, §1.3 principle 6):
 * one toast look (every toast drawn by ui/Toast, the event dedupe kept), no
 * toast for things MindFlock did by itself (a bell row instead), the landed
 * toast with its check-on-a-line icon, the circling loading bird, the resting
 * flock on the empty grid, and no bird on a route line. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi, beforeEach } from "vitest";
import EVENT_TOASTS_SRC from "../components/EventToasts.tsx?raw";
import BELL_SRC from "../components/NotificationsBell.tsx?raw";
import GRID_SRC from "../components/grid/TerminalGrid.tsx?raw";
import STRIP_SRC from "../components/flights/FlightStrip.tsx?raw";
import ROUTE_TAB_SRC from "../components/flights/SessionFlight.tsx?raw";
import TEMPLATES_SRC from "../components/dialogs/TemplatesDialog.tsx?raw";
import LOADING_CSS from "../components/ui/loading.css?raw";

vi.mock("../api/client", () => ({ api: vi.fn(async () => ({})) }));
// EventToasts reads `document` at import through lib/titleBadge.
vi.mock("../lib/titleBadge", () => ({ clearAttention: vi.fn(), updateTitleBadge: vi.fn(), useTitleBadge: vi.fn(), redrawFavicon: vi.fn() }));

const storage = new Map<string, string>();
(globalThis as Record<string, unknown>).localStorage = {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
};

const { createToastStore, TOAST_MS, TOAST_ACTION_MS } = await import("../components/ui/Toast");
const look = await import("../lib/toastLook");
const libToast = await import("../lib/toast");
const quiet = await import("../lib/quietNews");
const { landedToast } = await import("../components/EventToasts");
const { notifFromEvent } = await import("../components/NotificationsBell");
const { Loading } = await import("../components/ui/Loading");
const { GridEmpty } = await import("../components/onboarding/GridEmpty");

const env = (event: string, data: Record<string, unknown> = {}, extra: Record<string, unknown> = {}) =>
  ({ event, session: "", data, ts: 100, seq: 1, ...extra }) as never;

describe("one toast look: lib/toast calls become ui/Toast items", () => {
  it("splits 'Bold — muted' at the first spaced dash", () => {
    expect(look.splitLine("api: Question — “Which port?”")).toEqual({ title: "api: Question", message: "“Which port?”" });
    expect(look.splitLine("Sent to api-auth")).toEqual({ title: "Sent to api-auth" });
  });

  it("a whole-toast click becomes the one action, Open; an error gets the failed icon", () => {
    const run = vi.fn();
    const item = look.toastInput("Pushed api", { onClick: run });
    expect(item.action?.label).toBe("Open");
    item.action!.onRun();
    expect(run).toHaveBeenCalled();
    expect(item.icon).toBe("check");
    expect(look.toastInput("Couldn't push api").icon).toBe("st-failed");
    expect(look.toastInput("x", { action: { label: "Undo", onClick: run } }).action?.label).toBe("Undo");
  });

  it("times a report at ui/Toast's 4 s and one to press at 8 s, longer for a long line, the caller's when given", () => {
    expect(look.lookDuration("Saved")).toBe(TOAST_MS);
    expect(look.lookDuration("Saved", { action: { label: "Undo", onClick: () => {} } })).toBe(TOAST_ACTION_MS);
    expect(look.lookDuration("x".repeat(160))).toBe(7800);
    expect(look.lookDuration("x".repeat(400))).toBe(10000);
    expect(look.lookDuration("Saved", { duration: 1500 })).toBe(1500);
  });

  it("the same words again replace the toast in place; one shows: a report never pushes an Undo off, a newer Undo takes the place", () => {
    const store = createToastStore();
    const undo = { label: "Undo", onClick: () => {} };
    look.say("Saved", {}, store);
    look.say("Saved", {}, store);
    expect(store.shown().map((t) => t.title)).toEqual(["Saved"]);
    look.say("Closed a", { action: undo }, store);
    expect(store.shown().map((t) => t.title)).toEqual(["Closed a"]);
    expect(store.folded()).toEqual([]);
    look.say("Sent", {}, store);
    expect(store.shown().map((t) => t.title)).toEqual(["Closed a"]);
    expect(store.folded().map((t) => t.title)).toEqual(["Sent"]);
    look.say("Closed b", { action: undo }, store);
    expect(store.shown().map((t) => t.title)).toEqual(["Closed b"]);
    expect(store.folded().map((t) => t.title)).toEqual(["Sent", "Closed a"]);
  });

  it("while the corner card is up, a toast with no Undo goes straight to the bell; an Undo still shows (judge 6 newcomer 3)", () => {
    const store = createToastStore();
    const why: string[] = [];
    store.onFold((t, w) => why.push(t.title + " · " + w));
    look.showToast(look.toastInput("Scheduled: Update the dependencies"), store, true);
    look.showToast(look.toastInput("Couldn't open the PR"), store, true);
    expect(store.shown()).toEqual([]);
    expect(why).toEqual(["Scheduled: Update the dependencies · card", "Couldn't open the PR · card"]);
    look.showToast(look.toastInput("Closed api-auth", { action: { label: "Undo", onClick: () => {} } }), store, true);
    expect(store.shown().map((t) => t.title)).toEqual(["Closed api-auth"]);
    expect(look.cornerCardUp()).toBe(false);
  });

  it("installs as lib/toast's sink: toast() and retractToast() reach the stack, and uninstalling gives them back", () => {
    const store = createToastStore();
    const off = look.installToastLook(store);
    libToast.toast("Closed api — its branch stays");
    expect(store.shown()[0]).toMatchObject({ title: "Closed api", message: "its branch stays" });
    libToast.retractToast("Closed api — its branch stays");
    expect(store.shown()).toEqual([]);
    off();
    // Back on its own DOM slots (none in this test's world), not the stack.
    expect(() => libToast.toast("Not routed")).toThrow(/document/);
    expect(store.shown()).toEqual([]);
  });

  it("EventToasts installs the look and draws its toasts through the one stack (in the corner stack)", () => {
    expect(EVENT_TOASTS_SRC).toContain("useEffect(() => installToastLook(), []);");
    expect(EVENT_TOASTS_SRC).not.toContain("<ToastStack");
    // The dedupe is kept: 30 s per session+state, the same key replacing its toast.
    expect(EVENT_TOASTS_SRC).toContain("if (now - (notifyAt.get(key) || 0) < 30000) return;");
    expect(EVENT_TOASTS_SRC).toContain('say(msg, { ...opts, id: opts?.id || "ev:" + key });');
    expect(EVENT_TOASTS_SRC).not.toMatch(/\btoast\(/);
  });
});

describe("the landed toast: a check on a line, no bird", () => {
  it("says '<session> landed' over 'PR #312 merged into main'", () => {
    expect(landedToast("landing-fix", "https://github.com/acme/web/pull/312", "main")).toEqual({
      title: "landing-fix landed",
      message: "PR #312 merged into main",
    });
    expect(landedToast("x", "", "")).toEqual({ title: "x landed", message: "PR merged" });
  });

  it("is the merged PR's toast, with st-landed; a PR closed without merging says so", () => {
    expect(EVENT_TOASTS_SRC).toContain('env.old === "OPEN" && env.new === "MERGED"');
    expect(EVENT_TOASTS_SRC).toMatch(/notifyOnce\(title, "merged", said\.title, \{\s*icon: "st-landed",\s*message: said\.message,/);
    expect(EVENT_TOASTS_SRC).toContain('": PR closed without merging"');
  });
});

describe("automatic housekeeping is quiet: no toast, a bell row", () => {
  it("a move MindFlock made, and every memory step, keeps its toast down; yours still toast", () => {
    expect(quiet.quietToastFor("placement.moved", { auto: true })).toBe(true);
    expect(quiet.quietToastFor("placement.moved", { reason: "Free memory on studio-laptop" })).toBe(true);
    expect(quiet.quietToastFor("placement.moved", { reason: "moved by hand" })).toBe(false);
    expect(quiet.quietToastFor("placement.move_proposed", { reason: "memory is low" })).toBe(true);
    expect(quiet.quietToastFor("placement.move_proposed", { reason: "CPU is busy" })).toBe(false);
    expect(quiet.quietToastFor("placement.decision", { kind: "move.rolled_back", reason: "memory" })).toBe(true);
    expect(quiet.quietToastFor("placement.decision", { kind: "move.rolled_back", reason: "tree changed" })).toBe(false);
    for (const name of ["placement.moved", "placement.move_proposed", "placement.decision"])
      expect(EVENT_TOASTS_SRC).toMatch(new RegExp('ev\\.subscribe\\("' + name.replace(".", "\\.") + '"[\\s\\S]*?quietToastFor\\(env\\.event, d\\)'));
  });

  it("an idea that started by itself: 'Started from Ideas: …' in the bell; one you started is no news", () => {
    const row = notifFromEvent(env("ideas.changed", { what: "started", id: "i1", session: "csv-export", auto: true, text: "Add  CSV\nexport" }));
    expect(row).toMatchObject({ text: "Started from Ideas: Add CSV export", session: "csv-export", cls: "n-info" });
    expect(notifFromEvent(env("ideas.changed", { what: "started", id: "i1", session: "csv-export" }))).toBeNull();
    expect(EVENT_TOASTS_SRC).not.toContain("ideas.changed");
  });

  it("one row per memory episode, its words from the server, Bring it back per undo; nothing done, no row", () => {
    const d = { id: "ep1", bell: true, detail: "Memory was tight: moved search-index to mac-mini", undo: [{ title: "search-index", id: "mv1" }] };
    const row = notifFromEvent(env("system.memory_eased", d));
    expect(row).toMatchObject({ text: d.detail, name: "Memory", dedupe: "memory-eased:ep1" });
    expect(row?.action?.label).toBe("Bring it back");
    expect(notifFromEvent(env("system.memory_eased", { ...d, undo: [] }))?.action).toBeUndefined();
    expect(notifFromEvent(env("system.memory_eased", { ...d, bell: false }))).toBeNull();
    expect(EVENT_TOASTS_SRC).not.toContain("system.memory_eased");
  });

  it("an automatic move is a bell row with Move it back; a memory move is in its episode's row only", () => {
    const row = notifFromEvent(env("placement.moved", { id: "mv2", title: "api", device: "mac-mini", auto: true }));
    expect(row?.text).toMatch(/^Moved api to mac-mini/);
    expect(row?.session).toBe("api");
    expect(row?.action?.label).toBe("Move it back");
    expect(notifFromEvent(env("placement.moved", { id: "mv3", title: "api", auto: true, reason: "memory" }))).toBeNull();
    expect(notifFromEvent(env("placement.moved", { id: "mv4", title: "api", reason: "moved by hand" }))).toBeNull();
  });

  it("a model switched down and a helper restarted are bell rows, no longer toasts", () => {
    expect(notifFromEvent(env("session.model_downshifted", { from: "fable", to: "opus" }, { session: "api" }))?.text).toMatch(
      /switched from Fable to Opus/
    );
    expect(notifFromEvent(env("system.helper_restarted", { detail: "Restarted the shared browser helper", at: 5 }, { new: "mcp:browser" }))).toMatchObject({
      text: "Restarted the shared browser helper",
      name: "MindFlock",
    });
    expect(EVENT_TOASTS_SRC).not.toContain("modelDownshiftToast");
    expect(EVENT_TOASTS_SRC).not.toContain('ev.subscribe("system.helper_restarted"');
  });

  it("the bell draws the row's one button and names a row that is about no session", () => {
    expect(BELL_SRC).toContain("return quietRow(env);");
    // The name alone, no rail slot (judge 2 N9).
    // With its computer only when another computer has a session of that name.
    expect(BELL_SRC).toMatch(/n\.session\s*\?\s*nameWithComputer\(n\.session\)\s*:\s*n\.name \|\| "—";/);
    expect(BELL_SRC).toMatch(/\{n\.action && \([\s\S]*?act\.run\(\);[\s\S]*?\{n\.action\.label\}/);
  });
});

describe("bird moments", () => {
  beforeEach(() => storage.clear());

  it("loading is one bird circling, with the line under it", () => {
    const html = renderToStaticMarkup(createElement(Loading, { line: "Restoring sessions…" }));
    expect(html).toContain('data-icon="bird"');
    expect(html.match(/data-icon="bird"/g)?.length).toBe(1);
    expect(html).toContain('role="status"');
    expect(html).toContain('aria-label="Restoring sessions"');
    expect(html).toContain("Restoring sessions…");
    expect(LOADING_CSS).toMatch(/@keyframes ui-loading-circle \{[\s\S]*rotate\(360deg\)/);
    expect(LOADING_CSS).toContain("prefers-reduced-motion");
    expect(GRID_SRC).toContain('<Loading line="Restoring sessions…" />');
    expect(GRID_SRC).not.toContain('<div className="spinner" />');
  });

  it("the empty grid is the resting flock, one line, the loop's three cards and New session", () => {
    const html = renderToStaticMarkup(createElement(GridEmpty));
    expect(html).toContain("ui-empty-flock");
    expect(html).toContain('data-icon="flock"');
    expect(html.match(/<p[ >]/g)?.length).toBe(1);
    // One button per loop card (SPEC §3.1), then New session; no bird on them.
    expect(html.match(/<button/g)?.length).toBe(4);
    expect(html.match(/data-icon="flock"/g)?.length).toBe(1);
  });

  it("no bird on the route strip, the Route tab's head or a saved route's card", () => {
    for (const src of [STRIP_SRC, ROUTE_TAB_SRC, TEMPLATES_SRC]) {
      expect(src).not.toContain("<Bird");
      expect(src).not.toContain('from "./Bird"');
    }
  });
});
