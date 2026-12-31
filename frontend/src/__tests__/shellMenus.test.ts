/** T-024: the shell's menus are ui/ menus. The session menu (row ⋯ and
 * right-click), Help, the overflow ⋯, the popped-out list, Prompts, the
 * account chip and Workers are ui/Menu; the bell is a ui/Popover. One
 * surface, one 28 px row with its 16 px icon column, one set of keys. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { MenuEntry, MenuItem } from "../components/ui/Menu";
import type { SessionMenuModel } from "../lib/sessionMenu";
import { code, css } from "./sourceText";

vi.mock("../api/client", () => ({
  api: vi.fn(() => new Promise(() => {})),
  instApi: vi.fn(() => new Promise(() => {})),
  ApiError: class extends Error {},
}));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));

const { sessionMenuEntries, SessionMenu } = await import("../components/sidebar/SessionMenu");
const { rowMenuAnchor } = await import("../components/sidebar/RowMenu");
const { helpEntries, whatsNewLabel } = await import("../components/help/HelpMenu");
const { promptsMenuEntries, promptsMenuHead } = await import("../components/sidebar/PromptsMenu");
const { workersMenuEntries } = await import("../components/grid/WorkersMenu");
const { poppedOutMenuEntries } = await import("../components/PoppedOutMenu");
const { overflowEntries } = await import("../components/OverflowMenu");
const { Menu, arrangeMenu } = await import("../components/ui/Menu");

const items = (es: MenuEntry[]) => es.filter((e): e is MenuItem => e.kind !== "group");
const noop = () => {};

const model = (): SessionMenuModel => ({
  groups: [
    { id: "work", label: "Work", items: [{ key: "msg", label: "Message…", keys: "Ctrl+K M", run: noop }] },
    {
      id: "ship",
      label: "Ship",
      items: [{ key: "push", label: "Push", disabled: true, note: "Nothing to push yet", title: "Nothing to push yet", run: noop }],
    },
    {
      id: "session",
      label: "Session",
      items: [
        { key: "keep", label: "Keep open", checked: true, note: "won't close by itself", run: noop },
        { key: "pause", label: "Pause", note: "stops the agent; keeps it in the sidebar to resume", run: noop },
      ],
    },
    {
      id: "danger",
      label: "",
      items: [
        { key: "close", label: "Close", icon: "x", keys: "Ctrl+W", run: noop },
        { key: "delete", label: "Delete…", danger: true, confirm: "Deletes the folder and branch.", run: noop },
      ],
    },
  ],
  more: [{ key: "copy", label: "Copy folder path", run: noop }],
});

describe("the session menu as ui/Menu entries", () => {
  const entries = sessionMenuEntries({ model: model() });
  const sections = arrangeMenu(entries);

  it("keeps the model's groups under their labels, More as a submenu, Delete last behind a hairline", () => {
    expect(sections.map((s) => s.label ?? (s.sep ? "—" : ""))).toEqual(["Work", "Ship", "Session", "—", "—", "—"]);
    expect(sections[3].items.map((i) => i.label)).toEqual(["More"]);
    // The rare ones of the groups (here Pause) fold first under More
    // (whole-day judge, fault 18).
    expect(sections[3].items[0].submenu?.map((e) => (e as MenuItem).label)).toEqual(["Pause", "Copy folder path"]);
    expect(sections[4].items.map((i) => i.label)).toEqual(["Close"]);
    expect(sections[5].items.map((i) => [i.label, i.danger])).toEqual([["Delete…", true]]);
  });

  it("maps keys, checks, icons, short notes and the reason a row is dimmed", () => {
    const more = items(entries).find((i) => i.id === "more")?.submenu || [];
    const byId = Object.fromEntries([...items(entries), ...items(more)].map((i) => [i.id, i]));
    expect(byId.msg.shortcut).toBe("Ctrl+K M");
    expect(byId.push.disabled).toBe("Nothing to push yet");
    expect(byId.keep.checked).toBe(true);
    expect(byId.keep.detail).toBe("won't close by itself");
    // A sentence is too long for a row's detail.
    expect(byId.pause.detail).toBeUndefined();
    expect(byId.close.icon).toBe("x");
  });

  it("greys both ends while a Close is in flight, saying so", () => {
    const off = items(sessionMenuEntries({ model: model(), ending: "closing" }));
    const ends = off.filter((i) => i.id === "close" || i.id === "delete");
    expect(ends.map((i) => i.disabled)).toEqual(["Closing…", "Closing…"]);
  });

  it("draws the pane's plain list with the ui row anatomy, Close and Delete pinned at its foot", () => {
    const html = renderToStaticMarkup(createElement(SessionMenu, { model: model() }));
    expect(html).toContain('class="sm-list"');
    expect(html).toContain('class="mf-mlabel"');
    expect(html).toContain('class="mf-mrow-ic"');
    expect(html.indexOf('class="sm-list-foot"')).toBeLessThan(html.indexOf('data-menu="delete"'));
    expect(html).toContain('class="mf-mrow is-danger"');
  });
});

describe("the row's menu", () => {
  it("hangs under the ⋯ (right edges lined up) or opens at the pointer", () => {
    const at = { x: 10, y: 20, flipY: 20, align: "start" as const, keyboard: false };
    expect(rowMenuAnchor(at, null)).toEqual({ anchor: { point: { x: 10, y: 20 } }, align: "start", gap: 0 });
    const btn = { x: 200, y: 54, flipY: 26, align: "end" as const, keyboard: true };
    expect(rowMenuAnchor(btn, null)).toEqual({ anchor: { rect: { x: 200, y: 26, width: 0, height: 28 } }, align: "end", gap: 0 });
  });

  it("is a ui/Menu for the session menu and the ui surface for a chip's menu", () => {
    const src = code("components/sidebar/RowMenu.tsx");
    expect(src).toContain("children.type === SessionMenu");
    expect(src).toContain('className="mf-float mf-menu"');
  });
});

describe("Help, Prompts, Workers, the popped-out list and the ⋯", () => {
  const helpActs = { ask: noop, stopAll: noop, shortcuts: noop, docs: noop, tour: noop, whatsNew: noop, report: noop, about: noop, drafts: noop, restart: noop, updates: noop };
  const helpState = { version: "1.0.0", update: { kind: "current" as const }, sheetKey: "Ctrl+/", page: "routes" as const, drafts: 0, guest: false };

  it("Help: SPEC §5.7's rows in order, the sheet's key in the key column, the version and its state in the footer", () => {
    const es = helpEntries(helpState, helpActs);
    expect(arrangeMenu(es).map((s) => s.items.map((i) => [i.label, i.shortcut ?? i.detail ?? i.disabled ?? ""]))).toEqual([
      [
        ["Ask how something works…", ""],
        ["Stop all…", ""],
        ["Keyboard shortcuts", "Ctrl+/"],
        ["Docs", ""],
        ["Show me around (1 min)", ""],
        ["What's new in 1.0", ""],
        ["Report a problem…", ""],
        ["About this page", "Routes"],
      ],
      [["MindFlock 1.0.0", "Up to date"]],
    ]);
    expect(whatsNewLabel("")).toBe("What's new");
  });

  it("Help's footer: an update ready restarts; a newer release opens Updates; a guest gets no Report a problem", () => {
    const ready = helpEntries({ ...helpState, update: { kind: "ready", version: "1.0.1" } }, helpActs).at(-1) as MenuItem;
    expect([ready.label, ready.detail, !!ready.disabled]).toEqual(["Update ready · Restart", "v1.0.1", false]);
    const out = helpEntries({ ...helpState, update: { kind: "available", version: "1.1.0" } }, helpActs).at(-1) as MenuItem;
    expect([out.label, out.detail]).toEqual(["MindFlock 1.0.0", "1.1.0 is out"]);
    const guest = helpEntries({ ...helpState, guest: true, drafts: 2 }, helpActs).map((e) => (e as MenuItem).id);
    expect(guest).not.toContain("report");
    expect(guest).not.toContain("ask");
    // Agents' drafts (SPEC §12.2 S53): Report a problem… says so and opens
    // them, with Send — no second row.
    const drafts = vi.fn();
    const report = vi.fn();
    const draftedEs = helpEntries({ ...helpState, drafts: 2, page: null }, { ...helpActs, drafts, report }) as MenuItem[];
    const drafted = draftedEs.map((e) => e.id);
    expect(drafted).not.toContain("about");
    expect(drafted.filter((id) => id === "report")).toHaveLength(1);
    const row = draftedEs.find((e) => e.id === "report")!;
    expect(row.sub).toBe("2 drafts from your agents");
    row.onSelect!();
    expect(drafts).toHaveBeenCalledTimes(1);
    expect(report).not.toHaveBeenCalled();
  });

  it("Prompts: a head saying where it pastes, yours, the built-ins, then Manage behind a hairline", () => {
    const p = (name: string) => ({ name, prompt: name + "!" });
    const es = promptsMenuEntries([p("mine")], [p("Fix the tests")], noop, noop);
    expect(arrangeMenu(es).map((s) => [s.label ?? "—", s.items.map((i) => i.label)])).toEqual([
      ["Yours", ["mine"]],
      ["Built-in", ["Fix the tests"]],
      ["—", ["Manage prompts…"]],
    ]);
    expect(promptsMenuHead("api-auth").sub).toBe("Into api-auth, not sent: press Enter to send");
    expect(promptsMenuHead("").sub).toBe("Select a session first");
  });

  it("Workers: the switch reads as a checkbox, a mode that can't run says why, settings last", () => {
    const es = items(
      workersMenuEntries([
        { key: "split", label: "Let the agent split this now", letter: "S", note: "", why: "Needs git", run: noop },
        { key: "ask", label: "Ask for workers once", letter: "A", keys: "Alt+G", note: "", why: "", run: noop },
        { key: "flock", label: "Workers on every prompt", letter: "E", keys: "Alt+Shift+G", note: "", why: "", checked: false, run: noop },
      ]),
    );
    expect(es.map((e) => [e.id, e.disabled, e.shortcut, e.checked])).toEqual([
      ["split", "Needs git", undefined, undefined],
      ["ask", undefined, "Alt+G", undefined],
      ["flock", undefined, "Alt+Shift+G", false],
      ["settings", undefined, undefined, undefined],
    ]);
  });

  it("popped out: each window shows or comes back from its submenu; Bring all back with more than one", () => {
    const e = (k: string, kind: "view" | "session") => ({ key: k, name: k, kind, show: noop, back: noop });
    const one = items(poppedOutMenuEntries([e("Routes", "view")]));
    expect(one.map((i) => i.label)).toEqual(["Routes"]);
    expect(one[0].submenu?.map((s) => (s as MenuItem).label)).toEqual(["Show its window", "Show it here"]);
    const two = items(poppedOutMenuEntries([e("Routes", "view"), e("api-auth", "session")]));
    expect(two.map((i) => i.label)).toEqual(["Routes", "api-auth", "Bring all back"]);
    expect(two[1].submenu?.map((s) => (s as MenuItem).label)).toEqual(["Show its window", "Back to Terminals"]);
  });

  it("the ⋯: a group starts at `group` (or the Canvas's skl-mi-group class); danger and checks carry over", () => {
    const es = overflowEntries([
      { key: "a", label: "Open", onSelect: noop },
      { key: "b", label: "Pin", checked: false, className: "skl-mi-group", onSelect: noop },
      { key: "c", label: "Close session", danger: true, group: true, onSelect: noop },
    ]);
    expect(es.map((e) => (e.kind === "group" ? "—" : e.label))).toEqual(["Open", "—", "Pin", "—", "Close session"]);
    expect((es[2] as MenuItem).checked).toBe(false);
    expect((es[4] as MenuItem).danger).toBe(true);
  });
});

const helpLook = { version: "1.0.0", update: { kind: "unknown" as const }, page: "terminals" as const, drafts: 0, guest: false };

describe("one look", () => {
  it("the row's menu, Help and the bell share the ui surface", () => {
    expect(code("components/sidebar/RowMenu.tsx")).toContain("<Menu");
    expect(code("components/help/HelpMenu.tsx")).toContain("<Menu");
    expect(code("components/NotificationsBell.tsx")).toContain("<Popover");
    // A ui/Menu renders the one surface and row (here in place: no DOM).
    const html = renderToStaticMarkup(
      createElement(Menu, {
        label: "Help",
        anchor: { point: { x: 0, y: 0 } },
        onClose: noop,
        entries: helpEntries(helpLook, { ask: noop, stopAll: noop, shortcuts: noop, docs: noop, tour: noop, whatsNew: noop, report: noop, about: noop, drafts: noop, restart: noop, updates: noop }),
      }),
    );
    expect(html).toContain('class="mf-float mf-menu"');
    expect(html).toContain('class="mf-mrow"');
    expect(html).toContain('data-icon="help"');
  });

  it("the old menu stylesheets are gone", () => {
    expect(css("components/sidebar/Sidebar.css")).not.toContain("#help-menu");
    expect(css("components/NotificationsBell.css")).not.toMatch(/\.notif-(head|settings|clear) \{/);
    expect(css("components/PoppedOutMenu.css")).not.toContain(".tb-popped-menu");
    expect(css("components/sidebar/SessionMenu.css")).not.toMatch(/\.(del-confirm|menu-sep|sm-group|sm-danger) /);
    expect(css("components/dialogs/VerifyDialog.css")).not.toContain(".vf-menu");
    expect(css("components/usage/usage.css")).not.toContain(".acct-pop-");
    expect(css("components/sidebar/toolbars.css")).not.toContain(".pm-menu");
  });

  it("every open ui/Menu holds the keyboard (Delete or Ctrl+W never reach the session behind)", () => {
    expect(code("lib/keymap.ts")).toMatch(/OVERLAY_SELECTOR = '[^']*\.mf-menu'/);
  });
});

describe("a dimmed row's reason fits beside its label", () => {
  it("keeps a short reason, the first clause of a sentence, else cuts at a word", async () => {
    const { shortReason } = await import("../components/sidebar/SessionMenu");
    expect(shortReason("Nothing to push yet")).toBe("Nothing to push yet");
    expect(shortReason("Not while it is on screen. Sleep is for a session you are not looking at")).toBe("Not while it is on screen");
    expect(shortReason("needs a running agent that has finished its turn first")).toBe("needs a running agent that has…");
    expect(shortReason("")).toBe("not now");
  });
  it("the tile's ⋯ menu shortens it too: the long one pushed the label out", () => {
    expect(code("lib/paneHeader.ts")).toContain("out.disabled = shortReason(");
  });
});
