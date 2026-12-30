/** The extension doors (SPEC §9.6, OD-78): where a new person finds every
 * extension without turning on a sidebar bar. One table, read by
 *
 *   ⋯ More          one row per ENABLED extension, Database first; Your
 *                   list's door is the lower bar's Your list page (Alt+T),
 *                   so it has none here (SPEC §5.1, components/TopBar)
 *   Settings ›      a card per extension: its name and one line, what it
 *   Extensions      adds, Open and its switch (settings/screens/Extensions)
 *
 * The top box lists every enabled extension's commands from the manifest
 * (components/palette/CommandPalette); the sidebar's Tools bars draw one bar
 * per enabled extension (extensions/ExtensionBar). An extension that is off
 * has no door anywhere: these functions skip it, and the manifest the palette
 * and the bars read marks it off.
 *
 * The bundled four (Database, Usage report, Workflow report, Your list) have
 * their 1.0 names and places here; an extension of
 * your own gets its manifest label and its first command. */

import type { IconName } from "../../icons";
import type { MenuItem } from "../../components/ui/Menu";
import { openReports, type ReportsTab } from "../../components/reports/address";
import { openTodo } from "../../lib/todoHub";
import { openExtPane, runCommand } from "../host";
import type { ExtensionInfo } from "../types";

/** How a bundled extension shows itself and where its door lands. */
type Bundled = {
  /** The name on screen (the manifest's label is the 0.24 one). */
  name: string;
  /** What it is, in one line. */
  line: string;
  icon: IconName;
  /** Where what it adds lives: "a window beside your sessions". */
  where: string;
  /** The keymap id of the key that opens it, if it has one. */
  keyId?: string;
  /** Its window is a tab of Reports (Open in Reports). */
  report?: ReportsTab;
  /** No ⋯ More row: its door is elsewhere on screen. */
  notInMore?: boolean;
};

export const BUNDLED: Record<string, Bundled> = {
  dbclient: {
    name: "Database",
    line: "Browse, edit and query SQLite, PostgreSQL and MySQL",
    icon: "terminal",
    where: "a window beside your sessions",
    keyId: "database",
  },
  optimizer: {
    // The 0.24 "Usage Optimizer"; on screen a report, since its place is
    // Reports › Usage (docs/vocabulary.md: no "Optimizer" as a place name).
    // The top box still finds it by "optimizer" (Reports: Usage's keywords).
    name: "Usage report",
    line: "How much of your plan you really use, your pace, and advice",
    icon: "memory",
    where: "the top of Projects › Numbers › Usage",
    report: "usage",
  },
  workflow: {
    name: "Workflow report",
    line: "Where the time goes between starting work and a commit",
    icon: "schedule",
    where: "Projects › Numbers › Work and Sent back",
    report: "work",
  },
  todo: {
    name: "Your list",
    line: "Chores only you can do, and work that is ready to check",
    icon: "check",
    where: "a list in Needs you",
    keyId: "todo",
    // A page of Needs you in the lower bar, so not in ⋯ (SPEC §5.1).
    notInMore: true,
  },
};

/** The order of the doors: Database first, the two reports, Your list;
 * your own extensions after, in the order the server lists them. */
export const DOOR_ORDER: readonly string[] = ["dbclient", "optimizer", "workflow", "todo"];

/** The extensions in door order. */
export function inDoorOrder<T extends { id: string }>(list: readonly T[]): T[] {
  const rank = (id: string) => {
    const i = DOOR_ORDER.indexOf(id);
    return i < 0 ? DOOR_ORDER.length : i;
  };
  return list
    .map((e, i) => ({ e, i }))
    .sort((a, b) => rank(a.e.id) - rank(b.e.id) || a.i - b.i)
    .map((x) => x.e);
}

/** The name on screen. */
export function doorName(ext: ExtensionInfo): string {
  return BUNDLED[ext.id]?.name || ext.label || ext.id;
}

/** What it is, in one line ("" for one of your own: its manifest says none). */
export function doorLine(ext: ExtensionInfo): string {
  return BUNDLED[ext.id]?.line || "";
}

export function doorIcon(ext: ExtensionInfo): IconName {
  return BUNDLED[ext.id]?.icon || "agent";
}

/** Whether its Open lands on a Reports tab. */
export function opensInReports(ext: ExtensionInfo): boolean {
  return !!BUNDLED[ext.id]?.report;
}

function plural(n: number, one: string): string {
  return n + " " + one + (n === 1 ? "" : "s");
}

/** What it adds, in a few words: "a window beside your sessions · 5
 * commands". One of your own says what its manifest declares. */
export function addsText(ext: ExtensionInfo): string {
  const spec = ext.extension;
  const parts: string[] = [];
  const b = BUNDLED[ext.id];
  if (b) parts.push(b.where);
  else {
    if (spec.surfaces.some((s) => s.kind === "pane")) parts.push("a window beside your sessions");
    else if (spec.surfaces.some((s) => s.kind === "dialog")) parts.push("a window");
    if (spec.buttons.length) parts.push("a bar in Tools");
  }
  if (spec.commands.length) parts.push(plural(spec.commands.length, "command"));
  return parts.join(" · ");
}

/** The command an extension of your own opens with: its bar's first button,
 * else its first command. */
export function firstCommand(ext: ExtensionInfo): string | undefined {
  return ext.extension.buttons[0]?.command || ext.extension.commands[0]?.id;
}

/** Open the Database: the Explorer as a pane beside the sessions. A server
 * older than the pane surface opens the Explorer dialog instead. */
export function openDatabase(ext?: ExtensionInfo): void {
  const hasPane = !ext || ext.extension.surfaces.some((s) => s.id === "browser" && s.kind === "pane");
  if (hasPane && openExtPane("dbclient", "browser")) return;
  void runCommand("dbclient", "dbclient.explorer");
}

/** Go through an extension's door. */
export function openDoor(ext: ExtensionInfo): void {
  if (!ext.enabled) return;
  if (ext.id === "dbclient") return openDatabase(ext);
  if (ext.id === "todo") return openTodo();
  const report = BUNDLED[ext.id]?.report;
  if (report) return openReports(report);
  const cmd = firstCommand(ext);
  if (cmd) void runCommand(ext.id, cmd);
}

/** Whether ⋯ More has a row for it: on, and something to open. */
function hasDoor(ext: ExtensionInfo): boolean {
  const b = BUNDLED[ext.id];
  return ext.enabled && (b ? !b.notInMore : !!firstCommand(ext));
}

/** ⋯ More's extension rows: one per enabled extension, Database first, with
 * the key that opens it and, for the reports, where it opens. Pure, for the
 * test (`key` reads the live keymap; `open` is the door). */
export function doorMenuItems(
  list: readonly ExtensionInfo[] | undefined,
  key: (id: string) => string | undefined,
  open: (ext: ExtensionInfo) => void = openDoor
): MenuItem[] {
  return inDoorOrder((list || []).filter(hasDoor)).map((ext) => {
    const b = BUNDLED[ext.id];
    return {
      id: "ext-" + ext.id,
      label: doorName(ext),
      icon: doorIcon(ext),
      detail: b?.report ? "Numbers" : undefined,
      shortcut: b?.keyId ? key(b.keyId) : undefined,
      onSelect: () => open(ext),
    };
  });
}
