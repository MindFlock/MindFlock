/** The extension doors (T-161, SPEC §9.6, OD-78): ⋯ More has one row per
 * enabled extension, Database first; Settings › Extensions has a card per
 * extension with what it adds, Open and its switch; Ctrl+Shift+D opens the
 * Database beside the sessions; an extension that is off has no door. */

/// <reference types="vite/client" />
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { code } from "./sourceText";

const storage = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (storage.has(k) ? storage.get(k)! : null),
  setItem: (k: string, v: string) => void storage.set(k, String(v)),
  removeItem: (k: string) => void storage.delete(k),
  clear: () => storage.clear(),
});
vi.mock("../api/client", () => ({ api: vi.fn(() => new Promise(() => {})), ApiError: class extends Error {} }));
vi.mock("../lib/toast", () => ({ toast: vi.fn() }));
vi.mock("../components/NotificationsBell", () => ({ NotificationsBell: () => null }));
vi.mock("../components/TopBarMic", () => ({ TopBarMic: () => null }));
vi.mock("../components/EventToasts", () => ({ redrawFavicon: vi.fn() }));

const doors = await import("../extensions/host/doors");
const { moreEntries } = await import("../components/TopBar");
const { KEYMAP } = await import("../lib/keymap");
const { useReportsTab } = await import("../components/reports/address");
const { useUi } = await import("../state/store");
const host = await import("../extensions/host");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { Extensions, addsLine } = await import("../components/settings/screens/Extensions");
const { SettingsCtx } = await import("../components/settings/useSettings");
import type { ExtensionInfo } from "../extensions/types";

/** The four bundled manifests, as GET /api/addons serves them (the shapes in
 * backend/web/addons/<id>/__init__.py). */
function ext(id: string, label: string, enabled: boolean, extra: Partial<ExtensionInfo["extension"]> = {}): ExtensionInfo {
  return {
    id,
    label,
    enabled,
    origin: "builtin",
    extension: {
      module: "/extensions/" + id + "/index.js",
      bar_label: label,
      buttons: [{ command: id + ".open", label: "Open" }],
      commands: [{ id: id + ".open", title: label + ": Open" }],
      surfaces: [],
      stylesheet: false,
      api_version: 1,
      ...extra,
    },
  };
}
const dbclient = ext("dbclient", "Database Client", true, {
  buttons: [{ command: "dbclient.explorer", label: "Browse" }],
  commands: [
    { id: "dbclient.open", title: "Database: Open beside your sessions", surface: "browser" },
    { id: "dbclient.explorer", title: "Database: Explorer", surface: "main" },
    { id: "dbclient.add-connection", title: "Database: Add connection", surface: "main", ref: "new" },
    { id: "dbclient.sql", title: "Database: SQL query pad" },
    { id: "dbclient.new-query", title: "Database: New query" },
  ],
  surfaces: [
    { id: "main", kind: "dialog", title: "Database Client" },
    { id: "browser", kind: "pane", title: "Database" },
    { id: "query", kind: "pane", title: "SQL", multi: true },
    { id: "table", kind: "pane", title: "Table", multi: true },
  ],
});
const optimizer = ext("optimizer", "Usage Optimizer", true, {
  commands: [
    { id: "optimizer.open", title: "Usage: Optimizer", surface: "main" },
    { id: "optimizer.window", title: "Usage: Optimizer as a window" },
    { id: "optimizer.sample", title: "Usage: Record a sample now" },
  ],
});
const workflow = ext("workflow", "Workflow Optimizer", true);
const todo = ext("todo", "To-do", true);
const mine = { ...ext("mine", "My tool", true), origin: "user" as const };
// The server's order is not the door order.
const all = [todo, workflow, mine, optimizer, dbclient];

describe("⋯ More: one row per enabled extension, Database first", () => {
  const keys: Record<string, string> = { database: "Ctrl+Shift+D" };
  const items = doors.doorMenuItems(all, (id) => keys[id]);

  it("Database, Usage report, Workflow report, then your own; Your list's door is the lower bar's", () => {
    expect(items.map((i) => i.label)).toEqual(["Database", "Usage report", "Workflow report", "My tool"]);
    expect(items[0]).toMatchObject({ id: "ext-dbclient", shortcut: "Ctrl+Shift+D", icon: "terminal" });
    // The two reports say where they open.
    expect(items.filter((i) => i.detail === "Numbers").map((i) => i.label)).toEqual(["Usage report", "Workflow report"]);
  });

  it("an extension that is off has no row", () => {
    const off = doors.doorMenuItems([{ ...dbclient, enabled: false }, optimizer, { ...workflow, enabled: false }], () => undefined);
    expect(off.map((i) => i.label)).toEqual(["Usage report"]);
    expect(doors.doorMenuItems(undefined, () => undefined)).toEqual([]);
  });

  it("the menu puts them under an Extensions label, above Shared files", () => {
    const noop = () => {};
    const e = moreEntries(
      { update: "", windows: [], windowCount: 0, light: false, key: () => undefined, extensions: items },
      { restartToUpdate: noop, sharedFiles: noop, prompts: noop, recent: noop, favorites: noop, theme: noop }
    );
    const labels = e.map((r) => ("label" in r ? r.label : "—"));
    expect(labels.slice(0, 7)).toEqual(["Extensions", "Database", "Usage report", "Workflow report", "My tool", undefined, "Shared files"].map((x) => (x === undefined ? "—" : x)));
    expect(e[0]).toEqual({ kind: "group", label: "Extensions" });
  });

  it("each row runs its own door", () => {
    const open = vi.fn();
    const rows = doors.doorMenuItems(all, () => undefined, open);
    rows[2].onSelect!();
    expect(open).toHaveBeenCalledWith(workflow);
  });

  it("the More menu reads the manifest and the live key", () => {
    const bar = code("components/TopBar.tsx");
    expect(bar).toContain("const { data: extensions } = useExtensions();");
    expect(bar).toContain("extensions: doorMenuItems(extensions, (id) => barKey(id)),");
  });
});

describe("where each door lands", () => {
  it("the reports open their Reports tab", () => {
    doors.openDoor(optimizer);
    expect(useReportsTab.getState().tab).toBe("usage");
    doors.openDoor(workflow);
    expect(useReportsTab.getState().tab).toBe("work");
  });

  it("Database opens the Explorer as a pane beside the sessions", () => {
    // The host builds the pane's keep-alive container; no DOM here, so a
    // bare element stands in (the module load it starts fails quietly).
    vi.stubGlobal("document", { createElement: () => ({ className: "", isConnected: false, remove() {} }), head: null });
    host.syncExtensions([dbclient]);
    doors.openDoor(dbclient);
    expect(useUi.getState().extPanes).toContainEqual({ key: "dbclient:browser", title: "Database" });
    vi.unstubAllGlobals();
  });

  it("a door that is off does nothing", () => {
    const spy = vi.spyOn(host, "runCommand");
    doors.openDoor({ ...mine, enabled: false });
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("Ctrl+Shift+D opens the Database, only while it is on", () => {
  const entry = KEYMAP.find((e) => e.id === "database")!;
  it("is in the keymap and the shortcut sheet", () => {
    expect(entry).toMatchObject({ key: "d", mod: true, shift: true });
    expect(entry.help).toEqual(["Navigation", "Ctrl+Shift+D", "Database, beside your sessions"]);
    expect(KEYMAP.filter((e) => e.key === "d" && e.mod && e.shift)).toHaveLength(1);
  });
  it("has no door while the extension is off", () => {
    host.syncExtensions([]);
    expect(entry.when!()).toBe(false);
    host.syncExtensions([dbclient]);
    expect(entry.when!()).toBe(true);
  });
});

describe("Settings › Extensions: a card per extension", () => {
  it("says what each adds, in the 1.0 names", () => {
    expect(addsLine(dbclient)).toBe("Adds a window beside your sessions · 5 commands");
    expect(addsLine(optimizer)).toBe("Adds the top of Projects › Numbers › Usage · 3 commands");
    expect(addsLine(workflow)).toBe("Adds Projects › Numbers › Work and Sent back · 1 command");
    expect(addsLine(todo)).toBe("Adds a list in Needs you · 1 command");
    expect(addsLine(dbclient, false)).toBe("Off. Its doors are hidden; nothing is deleted.");
    // One of your own says what its manifest declares.
    expect(addsLine({ ...mine, extension: { ...mine.extension, surfaces: [{ id: "p", kind: "pane", title: "P" }] } })).toBe(
      "Adds a window beside your sessions · a bar in Tools · 1 command"
    );
  });

  function render(list: ExtensionInfo[], disabled: string[]) {
    const qc = new QueryClient();
    qc.setQueryData(["addons"], { addons: list });
    const settings = {
      get: (g: string, k: string) => (g === "extensions" && k === "disabled" ? disabled : undefined),
    };
    return renderToStaticMarkup(
      createElement(
        QueryClientProvider,
        { client: qc },
        createElement(SettingsCtx.Provider, { value: settings as never }, createElement(Extensions, {} as never))
      )
    );
  }

  it("renders a card each, Database first, with Open and a switch; off dims Open", () => {
    const html = render(all, ["workflow"]);
    const order = ["ext-card-dbclient", "ext-card-optimizer", "ext-card-workflow", "ext-card-todo", "ext-card-mine"].map((id) =>
      html.indexOf('id="' + id + '"')
    );
    expect(order.every((i) => i >= 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(html).toContain("Browse, edit and query SQLite, PostgreSQL and MySQL");
    expect(html).toContain("Open in Numbers");
    const wf = html.slice(html.indexOf('id="ext-card-workflow"'), html.indexOf('id="ext-card-todo"'));
    expect(wf).toContain("Off. Its doors are hidden; nothing is deleted.");
    expect(wf).toMatch(/<button[^>]*disabled=""[^>]*>Open in Numbers<\/button>/);
  });
});

describe("the top box finds every enabled extension's commands", () => {
  it("'Database: SQL query pad' and the Database pane; nothing from one that is off", async () => {
    const { buildPaletteActions } = await import("../components/palette/CommandPalette");
    const { rankActions } = await import("../components/palette/paletteRank");
    const hostProxy = new Proxy({}, { get: () => () => undefined }) as never;
    const acts = buildPaletteActions({ config: undefined, host: hostProxy, extensions: [dbclient, optimizer] });
    expect(rankActions(acts, "sql query pad").map((a) => a.label)[0]).toBe("Database: SQL query pad");
    expect(rankActions(acts, "database").map((a) => a.label)).toContain("Database: Open beside your sessions");
    // The usage optimizer is found by its old name too.
    expect(rankActions(acts, "optimizer").map((a) => a.label)).toContain("Numbers: Usage");
    const off = buildPaletteActions({ config: undefined, host: hostProxy, extensions: [{ ...dbclient, enabled: false }] });
    expect(off.map((a) => a.label).filter((l) => l.startsWith("Database:"))).toEqual([]);
  });
});
