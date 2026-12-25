/** Ideas' pure half (components/work/IdeasTab, the Ideas section of Your
 * list; SPEC §8.4.3): the shapes `GET /api/ideas` sends (backend
 * core/idea_backlog.py, docs/web-api.md "Ideas"), the paste splitting ("Add
 * as N ideas?"), the head line for the switch off and on, a row's words
 * ("added 2 days ago · acme-api", its route, its place in line), Start ▾'s
 * menu, Schedule it…'s one-off, Running by itself's row and the reorder
 * step. No React, no fetch: vitest covers it. */

import { ROUTE_LABEL, ROUTE_OF_LANE, type Lane } from "../../lib/autopilot";
import type { MenuEntry, MenuItem } from "../ui/Menu";
import type { PickerItem } from "../ui/Picker";

export type IdeaStatus = "waiting" | "started" | "done" | "dropped";

export interface Idea {
  id: string;
  text: string;
  repo: string;
  created: number;
  order: number;
  status: IdeaStatus;
  session: string;
  started_at: number;
  ended_at: number;
  note: string;
  source: string;
  tried_at: number;
  /** Its session is open on this machine (the chip can open it). */
  session_open?: boolean;
  /** The route it starts on: a route id, "" = Just the agent. */
  route?: string;
}

export interface IdeaSettings {
  auto: boolean;
  session_limit: number;
  weekly_limit: number;
  max_running: number;
}

export interface IdeasListing {
  ideas: Idea[];
  settings: IdeaSettings;
  status_line: string;
  ready: boolean;
  rule: string;
  running: number;
  usage: { five_hour: number | null; weekly: number | null };
  /** The switch is on only because this backlog predates 1.0 (What moved). */
  auto_kept?: boolean;
}

export const IDEAS_PATH = "/api/ideas";
export const IDEAS_KEY = ["ideas"];

/** A list marker at the start of a pasted line: "- ", "* ", "• ", "1. ",
 * "2) ", "[ ] ". */
const MARKER = /^\s*(?:[-*•]\s+(?:\[[ xX]\]\s+)?|\d{1,3}[.)]\s+|\[[ xX]\]\s+)/;

/** The ideas a pasted text holds when taken one a line: each non-empty line,
 * its list marker dropped, trimmed. A single line (or none) is one idea. */
export function splitPaste(text: string): string[] {
  return String(text || "")
    .split(/\r?\n/)
    .map((ln) => ln.replace(MARKER, "").trim())
    .filter((ln) => ln.length > 0);
}

/** How many ideas to offer for a paste: 0 = don't ask (one line). */
export function pasteSplitCount(text: string): number {
  const n = splitPaste(text).length;
  return n >= 2 ? n : 0;
}

/** "Add as 3 ideas?" */
export function splitQuestion(n: number): string {
  return "Add as " + n + " ideas?";
}

export type ChipKind = "waiting" | "running" | "done" | "dropped" | "starting";

/** The status chip: its words and its tone. A started idea whose session is
 * not named yet is starting; one with a session reads "Running in <name>". */
export function statusChip(idea: Pick<Idea, "status" | "session">, displayName: (t: string) => string = (t) => t): {
  label: string;
  kind: ChipKind;
} {
  switch (idea.status) {
    case "started":
      return idea.session
        ? { label: "Running in " + displayName(idea.session), kind: "running" }
        : { label: "Starting…", kind: "starting" };
    case "done":
      return { label: "Done", kind: "done" };
    case "dropped":
      return { label: "Dropped", kind: "dropped" };
    default:
      return { label: "Waiting", kind: "waiting" };
  }
}

/** The waiting ideas' ids with `id` moved `delta` places (−1 up, +1 down),
 * clamped at the ends; unchanged when `id` is not among them. */
export function moveId(ids: string[], id: string, delta: number): string[] {
  const from = ids.indexOf(id);
  if (from < 0) return ids;
  const to = Math.max(0, Math.min(ids.length - 1, from + delta));
  if (to === from) return ids;
  const out = ids.slice();
  out.splice(from, 1);
  out.splice(to, 0, id);
  return out;
}

/** The waiting ids with `id` dropped onto `onto`'s place (a drag). */
export function dropId(ids: string[], id: string, onto: string): string[] {
  const from = ids.indexOf(id);
  const to = ids.indexOf(onto);
  if (from < 0 || to < 0 || from === to) return ids;
  return moveId(ids, id, to - from);
}

/** Does this bus event mean the list may have changed? */
export function ideasRefreshOn(eventName: string | null | undefined): boolean {
  return eventName === "ideas.changed";
}


// ---- 1.0: the switch, off by default (SPEC §8.4.3, OD-87) --------------------------

/** The switch's words, on the Ideas head and in Settings › New work › Ideas. */
export const AUTO_LABEL = "Start ideas by themselves when usage is low";

/** The head line while the switch is off: nothing here starts by itself. */
export const WAIT_LINE = "Ideas wait here until you start one.";
export const WAIT_TAIL = "Parking a thought costs nothing and makes no branch.";

/** Your list's head line (SPEC §8.4.3). */
export const YOUR_LIST_LINE = "Nothing on this page starts work by itself.";

/** What moved's line for an updating person whose ideas still start by
 * themselves (SPEC §14.4; `auto_kept` on GET /api/ideas). */
export const AUTO_KEPT_LINE = "Your ideas still start by themselves. Turn that off in Your list.";

/** What moved's extra line, or "" when it does not apply. */
export function movedLine(l: Pick<IdeasListing, "auto_kept" | "settings"> | null | undefined): string {
  return l?.auto_kept && l.settings?.auto ? AUTO_KEPT_LINE : "";
}

const pct = (v: number | null | undefined) => (typeof v === "number" && Number.isFinite(v) ? Math.round(v) + "%" : "");

/** How many start at once, in words: "one at a time", "up to 2 at a time". */
function atOnce(n: number | undefined): string {
  return !n || n <= 1 ? "one at a time" : "up to " + n + " at a time";
}

/** The head line while the switch is on: "Ideas start by themselves, one at
 * a time, while Claude is under 50% of its 5-hour window. Now 42%." */
export function autoLine(l: Pick<IdeasListing, "settings" | "usage"> | null | undefined): string {
  if (!l) return "";
  const s = l.settings;
  const now = pct(l.usage?.five_hour);
  return (
    "Ideas start by themselves, " +
    atOnce(s?.max_running) +
    ", while Claude is under " +
    (s?.session_limit ?? 50) +
    "% of its 5-hour window." +
    (now ? " Now " + now + "." : "")
  );
}

/** The live reason under the on line, when the picker is held by something
 * the line does not already say (a running idea, a limit, memory) — "" when
 * it is ready, off, idle, or only waiting on the 5-hour window it names. */
export function holdLine(l: Pick<IdeasListing, "status_line" | "ready" | "settings"> | null | undefined): string {
  if (!l || !l.settings?.auto || l.ready) return "";
  const line = String(l.status_line || "");
  if (!line.startsWith("Waiting:")) return "";
  return line;
}

/** A waiting row's place in line while the switch is on: "starts next" for
 * the first when the picker is ready, else "2 in line". "" while off. */
export function placeWords(index: number, l: Pick<IdeasListing, "settings" | "ready"> | null | undefined): string {
  if (!l?.settings?.auto || index < 0) return "";
  if (index === 0 && l.ready) return "starts next";
  return index + 1 + " in line";
}

/** "added 2 days ago", "added 3 h ago", "added just now" (epoch seconds). */
export function addedWords(created: number, now: number = Date.now() / 1000): string {
  if (!created) return "";
  const s = Math.max(0, now - created);
  if (s < 60) return "added just now";
  if (s < 3600) return "added " + Math.floor(s / 60) + " min ago";
  if (s < 86400) return "added " + Math.floor(s / 3600) + " h ago";
  const d = Math.floor(s / 86400);
  return d === 1 ? "added yesterday" : "added " + d + " days ago";
}

/** A folder's last part: "/Users/me/acme-api" → "acme-api". */
export function folderName(path: string): string {
  const parts = String(path || "").split(/[\\/]+/).filter(Boolean);
  return parts[parts.length - 1] || "";
}

/** A row's muted line: "added 2 days ago · acme-api". */
export function metaWords(idea: Pick<Idea, "created" | "repo">, now?: number): string {
  return [addedWords(idea.created, now), folderName(idea.repo)].filter(Boolean).join(" · ");
}

/** The route id that means Just the agent (routes/RoutePicker JUST_THE_AGENT). */
export const NO_ROUTE = "none";
const LANE_NAMES: Record<string, string> = Object.fromEntries(
  (Object.keys(ROUTE_OF_LANE) as Lane[]).map((l) => [ROUTE_OF_LANE[l], ROUTE_LABEL[l]])
);

/** A route's name for an idea's chip: the saved route's name, Just the
 * agent for none, else the id as it is (a route since deleted). */
export function routeWords(route: string | undefined, plans: readonly { id: string; name: string }[] | null | undefined): string {
  const r = (route || "").trim();
  if (!r || r === NO_ROUTE) return "Just the agent";
  const plan = (plans || []).find((p) => p.id === r);
  return plan?.name || LANE_NAMES[r] || r;
}

/** The route menu's rows (the route picker's chips, then More routes). */
export function routeRows(items: { chips: PickerItem[]; more: PickerItem[] }, current: string, pick: (id: string) => void): MenuEntry[] {
  const cur = (current || "").trim() || NO_ROUTE;
  const row = (it: PickerItem): MenuItem => ({
    id: "route." + it.id,
    label: it.label,
    detail: it.detail,
    disabled: it.disabled,
    checked: it.id === cur ? true : undefined,
    onSelect: () => pick(it.id),
  });
  const out: MenuEntry[] = items.chips.map(row);
  if (items.more.length) out.push({ id: "route.more", label: "More routes", submenu: items.more.map(row) });
  return out;
}

/** Start ▾ on a waiting idea (SPEC §8.4.3): another route (this start
 * only) · Schedule it… · Delete. */
export function startEntries(o: {
  items: { chips: PickerItem[]; more: PickerItem[] };
  /** The idea's own route (checked). */
  route: string;
  routeName: string;
  start(route: string): void;
  schedule(): void;
  remove(): void;
}): MenuEntry[] {
  return [
    { kind: "group", label: "Start on another route. It keeps " + o.routeName + " for next time." },
    ...routeRows(o.items, o.route, o.start),
    { kind: "group" },
    { id: "schedule", label: "Schedule it…", icon: "schedule", detail: "once, at a time you pick", onSelect: o.schedule },
    { id: "delete", label: "Delete", icon: "trash", danger: true, onSelect: o.remove },
  ];
}

// ---- Schedule it…: a one-off in Incoming › Scheduled ---------------------------------

const pad = (n: number) => String(n).padStart(2, "0");

/** Tomorrow at 9:00, local: the date and time fields' start. */
export function defaultWhen(now: Date = new Date()): { date: string; time: string } {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0);
  return { date: d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()), time: "09:00" };
}

/** The template's one-off ("2026-10-28T21:00", local), or "" when the
 * fields do not make a time. */
export function onceOf(date: string, time: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date || "") || !/^\d{2}:\d{2}$/.test(time || "")) return "";
  return date + "T" + time;
}

/** Why the one-off can't be saved ("" = it can): a time in the past. */
export function whenProblem(once: string, now: Date = new Date()): string {
  if (!once) return "Pick a date and a time";
  const at = new Date(once);
  if (Number.isNaN(at.getTime())) return "Pick a date and a time";
  return at.getTime() <= now.getTime() ? "That time has already passed" : "";
}

/** A schedule's name: the idea's first words, short enough for a row. */
export function scheduleName(text: string): string {
  const first = String(text || "").split(/\r?\n/).map((l) => l.trim()).find(Boolean) || "Scheduled idea";
  return first.length > 60 ? first.slice(0, 57).trimEnd() + "…" : first;
}

/** The lane routes a scheduled run carries as its autopilot (a template has
 * no route of its own yet: any other route starts as Just the agent). */
const AUTOPILOT_OF: Record<string, string> = { commit: "commit", push: "push", pr: "pr" };

/** POST /api/templates's body for an idea scheduled once. `lane` is the
 * idea's route as a lane (lib/autopilot laneOfRoute), "" for any other. */
export function scheduleBody(idea: Pick<Idea, "text">, folder: string, once: string, lane = ""): Record<string, unknown> {
  const body: Record<string, unknown> = { name: scheduleName(idea.text), prompt: idea.text, repo_path: folder, schedule: { once } };
  if (AUTOPILOT_OF[lane]) body.autopilot = AUTOPILOT_OF[lane];
  return body;
}

/** "Fri 9:00 am" for the toast. */
export function whenWords(once: string): string {
  const at = new Date(once);
  if (Number.isNaN(at.getTime())) return once;
  return at.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
}

// ---- Routes › Running by itself ---------------------------------------------------

/** Ideas' row in Running by itself › Starts by itself while the switch is on
 * ("Starts one at a time while Claude is under 50% · 3 waiting"); null while
 * it is off (no surface says an idea will start by itself then). */
export function runningRow(l: Pick<IdeasListing, "settings" | "ideas"> | null | undefined): { name: string; what: string } | null {
  if (!l?.settings?.auto) return null;
  const waiting = (l.ideas || []).filter((i) => i.status === "waiting").length;
  const s = l.settings;
  const rule = "Starts " + atOnce(s.max_running) + " while Claude is under " + s.session_limit + "%";
  return { name: "Ideas", what: rule + " · " + (waiting ? waiting + " waiting" : "nothing waiting") };
}

/** The section's count: the ideas still to do (waiting or running). */
export function openCount(ideas: Pick<Idea, "status">[]): number {
  return ideas.filter((i) => i.status === "waiting" || i.status === "started").length;
}
