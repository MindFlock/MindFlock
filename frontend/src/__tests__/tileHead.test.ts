/** T-022 · the tile head (SPEC §5.4): title · branch · chips only when not
 * default · [agent logo] Claude · Shell · Diff n · ⋯, and the ⋯ menu's shape
 * (Route ▸, Git ▸, Account ▸ … a red "Close session…" behind a hairline).
 *
 *  - lib/paneHeader: the agent tab's name, the Diff tab's words, when the
 *    account chip shows, `tileMenuEntries`' order;
 *  - grid/Pane rendered (SSR): a default session's head holds exactly those
 *    things; a moved one adds its device chip, a switched one its account. */

import { createElement, type ReactElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { MenuEntry, MenuItem as UiItem } from "../components/ui/Menu";
import type { SessionMenuModel } from "../lib/sessionMenu";
import { code } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { Pane } = await import("../components/grid/Pane");
const { accountSwitched, agentTabName, diffTab, tileMenuEntries } = await import("../lib/paneHeader");
const { arrangeMenu } = await import("../components/ui/Menu");

// The queries' poll intervals read `document.hidden`; a server render has no
// document, so a quiet one stands in.
(globalThis as Record<string, unknown>).document ??= {
  hidden: false,
  addEventListener: () => {},
  removeEventListener: () => {},
  getElementById: () => null,
  querySelector: () => null,
};

describe("the agent tab is named after its agent", () => {
  it("drops the product's trailing word, keeps a name that needs it", () => {
    expect(agentTabName("claude")).toBe("Claude");
    expect(agentTabName("codex")).toBe("Codex");
    expect(agentTabName("gemini")).toBe("Gemini");
    expect(agentTabName("copilot")).toBe("Copilot");
    expect(agentTabName("hermes")).toBe("Hermes");
    expect(agentTabName("mistral-vibe")).toBe("Mistral Vibe");
    // A custom agent reads as its id, capitalised.
    expect(agentTabName("mytool")).toBe("Mytool");
    expect(agentTabName("")).toBe("Agent");
  });
});

describe("the Diff tab", () => {
  it("counts the changed files, its tooltip says so", () => {
    expect(diffTab(3)).toEqual({ label: "Diff 3", tip: "3 files changed" });
    expect(diffTab(1)).toEqual({ label: "Diff 1", tip: "1 file changed" });
    expect(diffTab(0).label).toBe("Diff");
    expect(diffTab(undefined).label).toBe("Diff");
  });
});

describe("the account chip shows only when the account was switched", () => {
  it("reads the tri-state pin against the app default", () => {
    expect(accountSwitched("", "work")).toBe(false); // follows the default
    expect(accountSwitched("work", "work")).toBe(false);
    expect(accountSwitched("personal", "work")).toBe(true);
    expect(accountSwitched("default", "work")).toBe(true); // the CLI's own login, not the default
    expect(accountSwitched("default", "")).toBe(false); // no app default: the CLI's login is it
    expect(accountSwitched("work", "")).toBe(true);
    expect(accountSwitched(undefined, undefined)).toBe(false);
  });
});

const item = (key: string, label: string, o: Record<string, unknown> = {}) => ({ key, label, run: vi.fn(), ...o });
const model = (): SessionMenuModel => ({
  groups: [
    { id: "work", label: "Work", items: [item("message", "Message…"), item("queue", "Queue prompt…")] },
    {
      id: "ship",
      label: "Ship",
      items: [item("commit", "Commit…", { keys: "Ctrl+K C" }), item("push", "Push"), item("pr", "Open PR"), item("merge", "Merge PR")],
    },
    {
      id: "session",
      label: "Session",
      items: [
        item("rename", "Rename…"),
        item("move", "Move to a folder…"),
        item("moveToDevice", "Move to", { submenu: [{ id: "move-to:mac-mini", label: "mac-mini", detail: "9.8 GB free" }] }),
        item("popout", "Open in new window", { keys: "Alt+O" }),
        item("pause", "Pause session"),
        item("workers", "Workers…"),
        item("keep-open", "Keep open", { checked: false }),
      ],
    },
    { id: "danger", label: "", items: [item("close", "Close", { keys: "Ctrl+W" }), item("delete", "Delete…", { danger: true, confirm: "Removes the worktree" })] },
  ],
  more: [item("history", "Browse history"), item("copy-history", "Copy entire history"), item("hide", "Hide window"), item("flyway", "Add a stop…")],
});

const labels = (es: MenuEntry[]) => es.filter((e): e is UiItem => e.kind !== "group").map((e) => e.label);
const sub = (es: MenuEntry[], id: string) => (es.find((e) => e.kind !== "group" && e.id === id) as UiItem).submenu!;

describe("the tile ⋯ (tileMenuEntries)", () => {
  const base = {
    onClose: vi.fn(),
    onConfirm: vi.fn(),
    accounts: [
      { id: "", label: "App default (Personal)", current: true },
      { id: "work", label: "Work", current: false },
    ],
    onAccount: vi.fn(),
    workers: [{ key: "split", label: "Let the agent split this now", why: "", run: vi.fn() }],
  };

  it("lists Route ▸, Git, Account ▸ in SPEC §5.4's order and ends with Close session…", () => {
    const route = { name: "Ship it", paused: false, onSwitch: vi.fn(), onPause: vi.fn(), onResume: vi.fn(), onStop: vi.fn(), onEdit: vi.fn() };
    const es = tileMenuEntries(model(), { ...base, route, cost: { detail: "~$1.20" }, memory: "412 MB", reset: { run: vi.fn() }, behind: 2 });
    expect(labels(es)).toEqual([
      "Rename…",
      "Open in its own window",
      "Route",
      "Git",
      "History",
      "Copy history",
      "Cost",
      "Memory",
      "Account",
      "Move to",
      "Keep open",
      "Hide",
      "Reset",
      "Workers",
      "More",
      "Close session…",
    ]);
    expect(labels(sub(es, "route"))).toEqual(["Switch route…", "Pause the route", "Stop the route…", "Edit \u201cShip it\u201d…"]);
    const git = sub(es, "git") as UiItem[];
    expect(git.map((g) => g.label)).toEqual(["Commit…", "Push", "Open pull request…", "Merge PR"]);
    expect(git[0].shortcut).toBe("Ctrl+K C");
    expect(git[1].detail).toBe("2 behind");
    expect(labels(sub(es, "account"))).toEqual(["App default (Personal)", "Work"]);
    // Your computers first (devices/MoveToMenu, T-144), then the folder move.
    expect(labels(sub(es, "move-to"))).toEqual(["mac-mini", "A folder…"]);
    // What the tile does not place by name is in More ▸, nothing lost:
    // Delete is there, red and last.
    const more = sub(es, "more") as UiItem[];
    expect(more.map((m) => m.label)).toEqual(["Message…", "Queue prompt…", "Pause session", "Delete…"]);
    expect(more.at(-1)!.danger).toBe(true);
  });

  it("marks a Git row that opens the browser with the external icon", () => {
    const m = model();
    const ship = m.groups.find((g) => g.id === "ship")!;
    ship.items = ship.items.map((it) => (it.key === "merge" || it.key === "pr" ? { ...it, external: true } : it));
    const git = sub(tileMenuEntries(m, base), "git") as UiItem[];
    expect(git.map((g) => g.icon)).toEqual(["commit", "push", "external", "external"]);
    // With GitHub access they keep their own glyphs.
    const plain = sub(tileMenuEntries(model(), base), "git") as UiItem[];
    expect(plain.map((g) => g.icon)).toEqual(["commit", "push", "pr", "merge"]);
  });

  it("draws Close session… red, last, behind a hairline, and asks first", () => {
    const onClose = vi.fn();
    const es = tileMenuEntries(model(), { ...base, onClose });
    const sections = arrangeMenu(es);
    const last = sections.at(-1)!;
    expect(last.sep).toBe(true);
    expect(last.items.map((i) => [i.label, i.danger, i.shortcut])).toEqual([["Close session…", true, "Ctrl+W"]]);
    last.items[0].onSelect!();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("an item that asks first goes through the Confirm, never runs at once", () => {
    const onConfirm = vi.fn();
    const m = model();
    const del = m.groups[3].items[1];
    const es = tileMenuEntries(m, { ...base, onConfirm });
    (sub(es, "more") as UiItem[]).find((x) => x.label === "Delete…")!.onSelect!();
    expect(del.run).not.toHaveBeenCalled();
    expect(onConfirm).toHaveBeenCalledWith(expect.objectContaining({ label: "Delete…", question: "Removes the worktree" }));
  });

  it("no route: Route ▸ puts it on one; a lead gets Team · n workers ▸; a paused one starts with Resume", () => {
    const m = model();
    m.groups[2].items.unshift(item("resume", "Resume session"));
    const es = tileMenuEntries(m, { ...base, onPutOnRoute: vi.fn(), team: { count: 3, open: vi.fn() } });
    expect(labels(es)[0]).toBe("Resume");
    expect(labels(sub(es, "route"))).toEqual(["Put on a route…"]);
    expect(labels(es)).toContain("Team \u00b7 3 workers");
    expect(labels(es)).not.toContain("Workers");
    expect(labels(sub(es, "team"))).toEqual(["Open the Team tab", "Let the agent split this now"]);
  });

  it("a disabled row says why", () => {
    const m = model();
    m.groups[1].items[1] = item("push", "Push", { disabled: true, note: "nothing to push" });
    const git = sub(tileMenuEntries(m, base), "git") as UiItem[];
    expect(git[1].disabled).toBe("nothing to push");
    expect(git[1].onSelect).toBeUndefined();
  });
});

// --- The head, rendered ------------------------------------------------------------

const rowOf = (over: Record<string, unknown> = {}) =>
  ({
    title: "api-auth",
    status: "running",
    activity: "idle",
    stage: "agent",
    provider: "claude",
    program: "claude",
    branch: "feat/password-reset",
    task_headline: "Add password reset",
    parent: "",
    flight: null,
    autopilot: null,
    diff_stat: { files: 3, additions: 40, deletions: 2 },
    ...over,
  }) as never;

function render(el: ReactElement, profiles?: unknown) {
  const c = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  c.setQueryData(["flights"], []);
  c.setQueryData(["config"], { caps: { git: true, tailscale: false, ticketing: false, github: false } });
  if (profiles) c.setQueryData(["auth-profiles"], profiles);
  return renderToStaticMarkup(createElement(QueryClientProvider, { client: c }, el));
}
const drag = { dragTitle: null, start() {}, hover() {}, commit() {}, end() {} };
const headOf = (html: string) => html.slice(html.indexOf('<div class="pane-head tile-head'), html.indexOf('<div class="tile-status-block'));

describe("every tile head shows title, branch, the agent tab, Shell, Diff and ⋯ — nothing else", () => {
  it("a session on this computer, on its usual account", () => {
    const head = headOf(render(createElement(Pane, { inst: rowOf(), drag, dragging: false })));
    expect(head).toContain('<span class="title"');
    expect(head).toContain(">api-auth<");
    expect(head).toContain('<span class="branch tile-branch"');
    expect(head).toContain(">feat/password-reset<");
    // The agent tab: its real logo, named after its agent, the tab you're on.
    expect(head).toMatch(/data-tab="agent"[^>]*aria-selected="true"/);
    expect(head).toContain('src="/agents/claude.svg"');
    expect(head).toContain('<span class="tab-label">Claude</span>');
    expect(head).toContain('<span class="tab-label">Shell</span>');
    expect(head).toContain('<span class="tab-label">Diff 3</span>');
    expect(head).toContain(">3 files changed (Ctrl+K G)<");
    expect(head).toContain('aria-label="Session menu"');
    // Nothing else: no chips, no grip, no buttons, no state words.
    expect(head.match(/data-tab="/g)).toHaveLength(3);
    expect(head).not.toContain("ui-chip");
    expect(head).not.toContain("acct-chip");
    expect(head).not.toContain("grip");
    expect(head).not.toContain("tile-pinned");
    expect(head).not.toContain("nextstep");
    expect(head).not.toContain('class="state');
  });

  it("a session that moved shows its device chip; a switched account shows its chip", () => {
    const moved = headOf(render(createElement(Pane, { inst: rowOf({ device: "mac-mini" }), drag, dragging: false })));
    expect(moved).toContain("tile-device");
    expect(moved).toContain(">mac-mini<");
    const profiles = { profiles: [{ id: "work", label: "Work", kind: "account" }], default_profile: "" };
    const same = headOf(render(createElement(Pane, { inst: rowOf({ profile_id: "", profile_label: "default" }), drag, dragging: false }), profiles));
    expect(same).not.toContain("acct-chip");
    const switched = headOf(
      render(createElement(Pane, { inst: rowOf({ profile_id: "work", profile_effective: "work", profile_label: "Work" }), drag, dragging: false }), profiles),
    );
    expect(switched).toContain("acct-chip");
    expect(switched).toContain("@Work");
  });

  it("is 32 px on --panel with a hairline, the open tab underlined in --text", () => {
    const css = code("components/grid/PaneHead.css");
    expect(css).toMatch(/\.pane-head\.tile-head \{[^}]*height: var\(--tile-head-h\);[^}]*background: var\(--panel\);[^}]*border-bottom: 1px solid var\(--hair\);/);
    expect(css).toMatch(/\.tile-branch \{[^}]*font-family: var\(--mono\);[^}]*font-size: var\(--fs-micro\);[^}]*color: var\(--muted\);[^}]*text-overflow: ellipsis;/);
    expect(code("styles/index.css")).toContain('@import "../components/grid/PaneHead.css" layer(components);');
  });
});
