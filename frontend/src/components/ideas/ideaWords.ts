/** The Ideas window's pure half (components/ideas/IdeasDialog): the shapes
 * `GET /api/ideas` sends (backend core/idea_backlog.py, docs/web-api.md
 * "Ideas"), the paste splitting ("Add as N ideas?"), the status chip's words
 * and the reorder step. No React, no fetch: vitest covers it. */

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

/** The head line when there is nothing to say beyond the rule: the live
 * reason when it is waiting or off, the rule when it is ready or idle. */
export function headLine(l: Pick<IdeasListing, "status_line" | "rule" | "ready"> | null | undefined): string {
  if (!l) return "";
  const line = String(l.status_line || "");
  if (l.ready || !line || line.startsWith("Nothing waiting")) return String(l.rule || line);
  return line;
}

/** "3 waiting · 1 running · 4 done" (parts at zero left out). */
export function tally(ideas: Pick<Idea, "status">[]): string {
  const n = (s: IdeaStatus) => ideas.filter((i) => i.status === s).length;
  const parts: string[] = [];
  if (n("waiting")) parts.push(n("waiting") + " waiting");
  if (n("started")) parts.push(n("started") + " running");
  if (n("done")) parts.push(n("done") + " done");
  return parts.join(" · ") || "No ideas yet";
}

/** Does this bus event mean the list may have changed? */
export function ideasRefreshOn(eventName: string | null | undefined): boolean {
  return eventName === "ideas.changed";
}
