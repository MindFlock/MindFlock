/** Work that is not done yet (wave 1.28 "really done"): merged is not done.
 * Work in a project that runs somewhere is done once it was checked there
 * and it works. The server keeps one piece of WORK per session's branch
 * (backend `work_open.json`) and serves it at `GET /api/work-open`; every
 * session row carries its `work` ({id, stage, line}).
 *
 * THE one rule of what a row says about its work is `workSays` here: the
 * sidebar row (components/sidebar/rowStatus), the grid tile (lib/tileState),
 * the Canvas (components/flights/useSessionLine) and the Needs you door all
 * read it; the phone's twin is backend/web/static/mobile-flock.js `workSays`
 * (src/__tests__/workOpen.test.ts feeds both the same rows). Green Landed
 * only when the stage is done; merged but not done is Waits with the
 * server's line; a live check that failed is Failed.
 *
 *   stage      group (Not done yet)        row state
 *   failed     Something's wrong           failed
 *   you        Waits for you               waiting (its card says the rest)
 *   checking   Checking it live            waiting
 *   deploy     Waiting for the deploy      waiting
 *   building   Being built                 the session's own state, never landed
 *   done       (While you were away)       landed
 *
 * Pure pieces first, then the query and the calls. */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { queryClient } from "../state/queries";
export { pastReview } from "./pastReview";

export type WorkStage = "building" | "you" | "deploy" | "checking" | "failed" | "done";
export type WorkAction = "check_now" | "works" | "wrong" | "send_back" | "keep_waiting" | "set_aside" | "open" | "reopen";

/** A session row's `work` (GET /api/instances). */
export interface WorkRef {
  id: string;
  stage: WorkStage | string;
  line: string;
  /** False before the merge: "you" is then its own question or review. */
  merged?: boolean;
}

/** One piece of work (GET /api/work-open `items`). */
export interface WorkItem {
  id: string;
  /** The session's title. */
  title: string;
  task: string;
  repo: string;
  project: string;
  branch: string;
  device: string;
  pr_url: string;
  stage: WorkStage | string;
  /** Epoch seconds: since when it is at this stage. */
  since: number;
  /** The plain sentence, said as it is. */
  line: string;
  why: string;
  /** A deploy's quiet second half, as the server says it ("4 more minutes"). */
  wait_text?: string;
  /** Not merged, closed and over a week old, among many such: folded into
   * one line, and in no count. */
  old?: boolean;
  session_open: boolean;
  evidence: string;
  check_id: string | null;
  /** Its own card in Needs you (the server's card id), "" when it has none
   * of its own (its session's card speaks): Open card opens THAT card,
   * also when its session is closed or gone. */
  card_id?: string;
  actions: WorkAction[];
}

export interface WorkCounts {
  building: number;
  you: number;
  deploy: number;
  checking: number;
  failed: number;
  /** The folded old items (not in building). */
  old: number;
}

export interface WorkOpenList {
  items: WorkItem[];
  counts: WorkCounts;
  /** Projects to ask "Where does it run once it's merged?" about. */
  ask_project: Array<{ slug: string; project: string }>;
  /** Set aside by the person (not deleted), newest first: the quiet
   * "Set aside (n)" fold at the end, with Reopen. Absent on an older server. */
  set_aside?: WorkItem[];
}

export const NOT_DONE = "Not done yet";
/** The page's words when nothing is open. */
export const ALL_DONE_WORDS = "Everything you started is done.";

/** The empty Not done list's line: "Everything you started is done." only
 * when that is true; with work set aside (by you, or its session deleted)
 * "Everything you started is done or set aside: 2 set aside.", the list one
 * click away in the fold under it (day-two audit, e). The phone says the
 * same (static/mobile-home.js allDone). */
export function allDoneWords(aside: number): string {
  return aside > 0 ? "Everything you started is done or set aside: " + aside + " set aside." : ALL_DONE_WORDS;
}

/** The groups of Not done yet, in this order. */
export const WORK_GROUPS: ReadonlyArray<{ stage: Exclude<WorkStage, "done">; title: string }> = [
  { stage: "failed", title: "Something's wrong" },
  { stage: "you", title: "Waits for you" },
  { stage: "checking", title: "Checking it live" },
  { stage: "deploy", title: "Waits for the deploy" },
  { stage: "building", title: "Being built" },
];

const OPEN_STAGES: ReadonlySet<string> = new Set(WORK_GROUPS.map((g) => g.stage));

/** Is this stage one Not done yet lists? An unknown stage from a newer
 * server is open work too (it is not done): it goes under Being built. */
export function isOpenStage(stage: string | null | undefined): boolean {
  return !!stage && stage !== "done";
}

/** The group a stage is listed under. */
export function groupOf(stage: string): Exclude<WorkStage, "done"> {
  return (OPEN_STAGES.has(stage) ? stage : "building") as Exclude<WorkStage, "done">;
}

/** The items grouped in WORK_GROUPS order, oldest first in each; empty
 * groups left out. Done items are not listed, and old ones are folded
 * (oldWork). Pure. */
export function groupWork(items: readonly WorkItem[]): Array<{ stage: Exclude<WorkStage, "done">; title: string; items: WorkItem[] }> {
  const out: Array<{ stage: Exclude<WorkStage, "done">; title: string; items: WorkItem[] }> = [];
  for (const g of WORK_GROUPS) {
    const rows = items.filter((i) => !i.old && isOpenStage(i.stage) && groupOf(String(i.stage)) === g.stage);
    if (rows.length) out.push({ ...g, items: rows.sort((a, b) => (a.since || 0) - (b.since || 0)) });
  }
  return out;
}

/** How many pieces of work are not done (the folded old ones aside: the
 * server leaves them out of its counts too). */
export function openCount(list: Pick<WorkOpenList, "items"> | null | undefined): number {
  return (list?.items || []).filter((i) => !i.old && isOpenStage(i.stage)).length;
}

/** The old items, oldest first: one folded line under the groups. Pure. */
export function oldWork(items: readonly WorkItem[]): WorkItem[] {
  return items.filter((i) => i.old && isOpenStage(i.stage)).sort((a, b) => (a.since || 0) - (b.since || 0));
}

/** The set-aside fold's words: "Set aside (3)". */
export function setAsideLine(n: number): string {
  return "Set aside (" + n + ")";
}

/** The folded line's words: "12 older, not merged". */
export function oldLine(n: number): string {
  return n + " older, not merged";
}

/** What a bulk Set aside answers: what was set aside, what was refused and
 * why, and the one call that takes it back. */
export interface SetAsideMany {
  done: string[];
  refused: Record<string, string>;
  undo: { method: string; path: string; json: unknown } | null;
}

/** Read the answer of POST /api/work-open/set_aside. The undo is kept only
 * when it is a POST to open work (never a call the page did not expect). Pure. */
export function parseSetAsideMany(body: unknown): SetAsideMany {
  const b = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
  const done = Array.isArray(b.done) ? b.done.map((x) => String(x)).filter(Boolean) : [];
  const refused: Record<string, string> = {};
  if (b.refused && typeof b.refused === "object")
    for (const [k, v] of Object.entries(b.refused as Record<string, unknown>)) refused[k] = clean(v);
  const u = b.undo && typeof b.undo === "object" ? (b.undo as Record<string, unknown>) : null;
  const path = u ? String(u.path || "") : "";
  const undo = u && String(u.method || "").toUpperCase() === "POST" && /^\/api\/work-open\/[a-z_]+$/.test(path) ? { method: "POST", path, json: u.json ?? {} } : null;
  return { done, refused, undo };
}

/** Set several aside at once (one call, one Undo). */
export async function setAsideMany(ids: readonly string[]): Promise<SetAsideMany> {
  try {
    return parseSetAsideMany(await api("/api/work-open/set_aside", { json: { ids: [...ids] } }));
  } finally {
    void refreshWorkOpen();
  }
}

/** Take a bulk Set aside back, by the call its answer named. */
export async function undoSetAsideMany(r: SetAsideMany): Promise<void> {
  if (!r.undo) throw new Error("Nothing to take back");
  try {
    await api(r.undo.path, { json: r.undo.json });
  } finally {
    void refreshWorkOpen();
  }
}

/** How many of them wait on the person (a card is open, or the check found
 * something wrong). Only these may ever colour a door; the rest is quiet. */
export function needsPersonCount(list: Pick<WorkOpenList, "items"> | null | undefined): number {
  return (list?.items || []).filter((i) => i.stage === "you" || i.stage === "failed").length;
}

const clean = (s: unknown) =>
  String(s ?? "")
    .replace(/\s+/g, " ")
    .trim();

/** The first words of the task, cut at a word: what a row is about. */
export function taskWords(task: string | null | undefined, max = 60): string {
  const first = clean(String(task || "").split("\n").find((l) => l.trim()) || "");
  if (first.length <= max) return first;
  const cut = first.slice(0, max);
  const sp = cut.lastIndexOf(" ");
  return (sp > max / 2 ? cut.slice(0, sp) : cut).replace(/[\s,.;:]+$/, "") + "…";
}

/** The session's short name for a row ("api-auth" of "mac::api-auth"). */
export function workName(item: Pick<WorkItem, "title" | "branch">): string {
  const t = clean(item.title);
  if (t) return t.includes("::") ? t.slice(t.indexOf("::") + 2) : t;
  return clean(item.branch) || "Work";
}

// --- The one rule --------------------------------------------------------------

/** What a row says about its work, or null when the work says nothing that
 * changes the row (no work; still being built and not merged).
 *
 *   state   "landed" only when the stage is done; "failed" when the live
 *           check failed; "waiting" for everything merged and not done.
 *   line    the server's sentence, as it is ("Waiting for the deploy").
 *   blocksLanded  the row must not read Landed whatever else it says (a
 *           merged PR, a card's "Landed" line): the work is not done.
 *
 * The caller keeps its own order: a question, a stop, a running agent still
 * come first; this decides what an idle, merged row says. Pure. */
export interface WorkSays {
  state: "landed" | "failed" | "waiting";
  line: string;
  blocksLanded: boolean;
}

export function workSays(inst: { work?: WorkRef | null; pr_merged?: boolean | null; ready_to_check?: unknown } | null | undefined): WorkSays | null {
  const w = inst?.work;
  if (!w || !w.id || !w.stage) return null;
  const line = clean(w.line);
  // Merged is the work's own fact when it says (judge 10, daily 7).
  const merged = typeof w.merged === "boolean" ? w.merged : !!inst?.pr_merged;
  // Done and merged has landed. Done and not merged (set aside, or said to
  // work before any merge) never reads Landed: the session says itself, as
  // the server's words.row_status does (day-two audit: green "Landed" on
  // unmerged work the person set aside).
  if (w.stage === "done") return merged ? { state: "landed", line, blocksLanded: false } : null;
  if (w.stage === "failed") return { state: "failed", line, blocksLanded: true };
  // Being built and not merged: the session's own state says it all; only
  // Landed is ruled out.
  if (w.stage === "building" && !merged) return null;
  // Ready for your review, not merged: the row says that itself.
  if (w.stage === "you" && w.merged === false && inst?.ready_to_check) return null;
  return { state: "waiting", line, blocksLanded: true };
}

/** Does the row's work allow the green Landed? True without work (projects
 * not set up behave as before: merged is done). Pure. */
export function mayLand(inst: { work?: WorkRef | null } | null | undefined): boolean {
  const w = inst?.work;
  return !w || !w.id || w.stage === "done";
}

// --- The query -----------------------------------------------------------------

export const WORK_OPEN_KEY = ["work-open"] as const;
const POLL_MS = 30_000;
export const EMPTY_WORK: WorkOpenList = { items: [], counts: { building: 0, you: 0, deploy: 0, checking: 0, failed: 0, old: 0 }, ask_project: [], set_aside: [] };

/** Read a body as the list, tolerating an older or partial server. Pure. */
export function parseWorkOpen(body: unknown): WorkOpenList {
  const b = (body && typeof body === "object" ? body : {}) as Partial<WorkOpenList>;
  const items = Array.isArray(b.items) ? b.items.filter((i) => i && typeof i === "object" && i.id) : [];
  const c = (b.counts || {}) as Partial<WorkCounts>;
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);
  const aside = Array.isArray(b.set_aside) ? b.set_aside.filter((i) => i && typeof i === "object" && i.id) : [];
  const one = (i: WorkItem): WorkItem => ({
    ...i,
    title: clean(i.title),
    task: String(i.task || ""),
    repo: clean(i.repo),
    project: clean(i.project),
    branch: clean(i.branch),
    device: clean(i.device),
    pr_url: clean(i.pr_url),
    line: clean(i.line),
    why: clean(i.why),
    evidence: String(i.evidence || ""),
    since: num(i.since),
    session_open: !!i.session_open,
    check_id: i.check_id || null,
    card_id: clean(i.card_id),
    actions: Array.isArray(i.actions) ? i.actions : [],
    old: i.old === true,
  });
  return {
    items: items.map(one),
    set_aside: aside.map(one),
    counts: { building: num(c.building), you: num(c.you), deploy: num(c.deploy), checking: num(c.checking), failed: num(c.failed), old: num(c.old) },
    ask_project: Array.isArray(b.ask_project) ? b.ask_project.filter((p) => p && p.slug) : [],
  };
}

async function fetchWork(): Promise<WorkOpenList> {
  try {
    return parseWorkOpen(await api("/api/work-open"));
  } catch (e) {
    // A server without the list (an older one): nothing open to show.
    if (e && typeof e === "object" && "status" in e && [404, 405].includes((e as { status: number }).status)) return EMPTY_WORK;
    throw e;
  }
}

let bridged = false;
/** The server's events that change open work refetch it. */
function bridgeEvents(): void {
  const ev = typeof window === "undefined" ? undefined : window.mindflock?.events;
  if (bridged || !ev) return;
  bridged = true;
  for (const name of ["work.changed", "decisions.changed"]) ev.subscribe(name, () => void refreshWorkOpen());
}

/** The open work (EMPTY_WORK until read). */
export function useWorkOpen(): { data: WorkOpenList; loaded: boolean; error: boolean } {
  useEffect(bridgeEvents, []);
  const q = useQuery({ queryKey: WORK_OPEN_KEY, queryFn: fetchWork, staleTime: 5_000, refetchInterval: POLL_MS });
  return { data: q.data || EMPTY_WORK, loaded: q.data !== undefined, error: !!q.error && q.data === undefined };
}

export function refreshWorkOpen() {
  return queryClient.invalidateQueries({ queryKey: WORK_OPEN_KEY });
}

/** Carry out a row's action → the item as the server lists it now (null when
 * its answer has none). `wrong` needs a note. */
export async function workAction(id: string, action: WorkAction, note = ""): Promise<WorkItem | null> {
  const n = note.trim();
  if (action === "wrong" && !n) throw new Error("Say what is wrong first");
  try {
    const out = await api<{ item?: unknown }>("/api/work-open/" + encodeURIComponent(id) + "/" + action, { json: n ? { note: n } : {} });
    return parseWorkOpen({ items: out && out.item ? [out.item] : [] }).items[0] || null;
  } finally {
    void refreshWorkOpen();
  }
}

/** What to say after Send it back. "Sent back" only when it went: work that
 * waits for the person again (its session couldn't take the note) says the
 * server's line instead. */
export function sentBackWords(name: string, note: string, after: WorkItem | null): { text: string; failed: boolean } {
  if (after && after.stage === "you") return { text: name + ": " + after.line, failed: true };
  const n = note.trim();
  return { text: n ? "Sent back to " + name + ": " + n : "Sent back to " + name + " with what the check saw", failed: false };
}

// --- Where a project runs --------------------------------------------------------

export type ProductionKind = "runs" | "nothing" | "later";
export type ReadyBy = "minutes" | "github" | "url";

/** A project's answer (PUT /api/projects/production). */
export interface ProductionAnswer {
  slug: string;
  kind: ProductionKind;
  where: string;
  ready: ReadyBy;
  minutes: number;
  version_url: string;
}

/** The sensible default: wait ten minutes after the merge. */
export const DEFAULT_MINUTES = 10;

/** What saving where a project runs did, with its name (judge 10, newcomer
 * 11): "acme-web: checks web.acme.test after each deploy". Pure. */
export function productionSaid(project: string, a: Pick<ProductionAnswer, "kind" | "where">): string {
  const name = project.trim() || "This project";
  if (a.kind === "nothing") return name + ": nothing to deploy, merged is done";
  if (a.kind === "later") return name + ": merged is done for now. Say where it runs from Settings";
  const where = a.where.trim().replace(/^https?:\/\//i, "").replace(/\/$/, "");
  return where ? name + ": checks " + where + " after each deploy" : name + ": checked live after each deploy";
}

export function defaultAnswer(slug: string, kind: ProductionKind = "runs"): ProductionAnswer {
  return { slug, kind, where: "", ready: "minutes", minutes: DEFAULT_MINUTES, version_url: "" };
}

/** The words of each way a deploy is seen. */
export const READY_WORDS: Readonly<Record<ReadyBy, { label: string; short: string; help: string }>> = {
  minutes: { label: "After some minutes", short: "After minutes", help: "Checks it this many minutes after the merge" },
  github: { label: "When GitHub says it deployed", short: "GitHub deploy", help: "Waits for GitHub's deployment or workflow for that commit to finish" },
  url: { label: "When a version address shows the commit", short: "Version address", help: "Fetches this address until it answers with the merged commit" },
};

/** How a deploy is seen, as one line ("10 minutes after the merge"). Pure. */
export function readyLine(a: Pick<ProductionAnswer, "ready" | "minutes" | "version_url">): string {
  if (a.ready === "github") return "When GitHub says it deployed";
  if (a.ready === "url") return a.version_url ? "When " + a.version_url + " shows the commit" : "When a version address shows the commit";
  const m = Number.isFinite(a.minutes) ? a.minutes : DEFAULT_MINUTES;
  return m + (m === 1 ? " minute" : " minutes") + " after the merge";
}

/** The three answers of the question, in its words. */
export const PRODUCTION_WORDS: Readonly<Record<ProductionKind, { label: string; effect: string }>> = {
  runs: { label: "It runs here...", effect: "Say where it runs and how to tell a deploy is finished" },
  nothing: { label: "Nothing to deploy", effect: "Merged is done for this project" },
  later: { label: "Not now", effect: "Merged is done for now; ask again from Settings" },
};

/** "Where does acme-api run once it's merged?" */
export function productionQuestion(project: string): string {
  return "Where does " + (clean(project) || "this project") + " run once it's merged?";
}

/** What is wrong with an answer before it is sent, or "" when it can go.
 * A version address is http(s); minutes are 1 to 1440 (a day). Pure. */
export function answerProblem(a: Pick<ProductionAnswer, "kind" | "where" | "ready" | "minutes" | "version_url">): string {
  if (a.kind !== "runs") return "";
  if (!clean(a.where)) return "Say where it runs, an address or a few words";
  if (a.ready === "minutes" && !(Number.isInteger(a.minutes) && a.minutes >= 1 && a.minutes <= 1440)) return "Minutes are a whole number from 1 to 1440";
  if (a.ready === "url" && !/^https?:\/\/\S+$/i.test(clean(a.version_url))) return "The version address starts with http:// or https://";
  return "";
}

/** The answer as the server takes it: only the fields that kind uses. Pure. */
export function answerBody(a: ProductionAnswer): Record<string, unknown> {
  if (a.kind !== "runs") return { slug: a.slug, kind: a.kind };
  const body: Record<string, unknown> = { slug: a.slug, kind: "runs", where: clean(a.where), ready: a.ready };
  if (a.ready === "minutes") body.minutes = a.minutes;
  if (a.ready === "url") body.version_url = clean(a.version_url);
  return body;
}

/** Save a project's answer; the question's card goes with it. `repo`: the
 * project's folder or repository, so the server keys it its own way. The
 * key the server stored it under comes back ("" from an older server). */
export async function saveProduction(a: ProductionAnswer, repo = ""): Promise<string> {
  const problem = answerProblem(a);
  if (problem) throw new Error(problem);
  try {
    const out = await api<{ slug?: unknown }>("/api/projects/production", { method: "PUT", json: repo ? { ...answerBody(a), repo } : answerBody(a) });
    return clean(out && (out as { slug?: unknown }).slug);
  } finally {
    void refreshWorkOpen();
    void queryClient.invalidateQueries({ queryKey: ["decisions"] });
    void queryClient.invalidateQueries({ queryKey: PROJECT_PRODUCTION_KEY });
  }
}

/** One project's answer as the server keys it (GET
 * /api/projects/production?repo=): the key it stores it under, the stored
 * block, and its prefill. Null from a server without the read. */
export interface ProjectProduction {
  slug: string;
  answer: ProductionAnswer | null;
  suggest: ProductionSuggest | null;
}

export const PROJECT_PRODUCTION_KEY = ["project-production"] as const;

/** Read the body: `{key, project, production: {kind, where, ready, minutes,
 * version_url} (kind "" when not set up), suggest: {where, from} | null}`
 * (an older body named the key `slug`). Pure. */
export function parseProjectProduction(body: unknown): ProjectProduction | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  const slug = clean(b.key) || clean(b.slug);
  if (!slug) return null;
  const p = b.production;
  const flat = p && typeof p === "object" && "kind" in (p as object) ? (p as Record<string, unknown>) : null;
  const answer = flat
    ? flat.kind === "runs" || flat.kind === "nothing" || flat.kind === "later"
      ? {
          slug,
          kind: flat.kind as ProductionKind,
          where: clean(flat.where),
          ready: (flat.ready === "github" || flat.ready === "url" ? flat.ready : "minutes") as ReadyBy,
          minutes: Number.isInteger(Number(flat.minutes)) && Number(flat.minutes) > 0 ? Number(flat.minutes) : DEFAULT_MINUTES,
          version_url: clean(flat.version_url),
        }
      : null
    : storedAnswer(slug, p);
  return { slug, answer, suggest: parseSuggest(b.suggest) };
}

/** The project's answer from the server; `data` null while unread, and
 * `missing` when the server has no such read (an older one). */
export function useProjectProduction(repo: string): { data: ProjectProduction | null; missing: boolean; loaded: boolean } {
  const q = useQuery({
    queryKey: [...PROJECT_PRODUCTION_KEY, repo],
    queryFn: async () => {
      try {
        return { got: parseProjectProduction(await api("/api/projects/production?repo=" + encodeURIComponent(repo))), missing: false };
      } catch {
        return { got: null, missing: true };
      }
    },
    enabled: !!repo,
    staleTime: 10_000,
  });
  return { data: q.data?.got || null, missing: !!q.data?.missing || (!!q.data && !q.data.got), loaded: !!q.data };
}

/** A stored answer read back from the project's Verify block (config
 * `repository.verify_repo_settings[slug]`): its environment `live` holds
 * `production` (the kind), `reach` (where), `ready`, `deploy_minutes` and
 * `version_url` (backend core.work_open). Null when the project was never
 * asked. Pure. */
export function storedAnswer(slug: string, block: unknown): ProductionAnswer | null {
  const envs = block && typeof block === "object" ? (block as { environments?: unknown }).environments : null;
  const live = Array.isArray(envs) ? (envs.find((e) => e && typeof e === "object" && (e as { name?: unknown }).name === "live") as Record<string, unknown> | undefined) : undefined;
  if (!live) return null;
  const k = live.production;
  if (k !== "runs" && k !== "nothing" && k !== "later") return null;
  const ready: ReadyBy = live.ready === "github" || live.ready === "url" ? live.ready : "minutes";
  const minutes = Number(live.deploy_minutes);
  return {
    slug,
    kind: k,
    where: clean(live.reach),
    ready,
    minutes: Number.isInteger(minutes) && minutes > 0 ? minutes : DEFAULT_MINUTES,
    version_url: clean(live.version_url),
  };
}

/** One line for a stored answer: "Runs at shop.example.com · seen after 10
 * minutes". Pure. */
export function answerLine(a: ProductionAnswer | null): string {
  if (!a) return "Not asked yet: merged is done";
  if (a.kind === "nothing") return "Nothing to deploy: merged is done";
  if (a.kind === "later") return "Not set: merged is done for now";
  const seen =
    a.ready === "minutes" ? "seen after " + a.minutes + (a.minutes === 1 ? " minute" : " minutes") : a.ready === "github" ? "seen when GitHub says it deployed" : "seen when " + a.version_url + " shows the commit";
  return "Runs at " + (a.where || "a place not named") + " · " + seen;
}

// --- The two Needs you cards -------------------------------------------------------

/** One step of a live check: what was checked, what the agent saw as its
 * evidence, whether it passed (null: not known), and whether only a person
 * can do it. */
export interface LiveCheckStep {
  text: string;
  evidence: string;
  passed: boolean | null;
  person: boolean;
}

/** A `live_check` card's facts (GET /api/decisions, the card's `live_check`). */
export interface LiveCheckFacts {
  work_id: string;
  project: string;
  /** Where it was checked: an address or a few words. */
  where: string;
  steps: LiveCheckStep[];
  /** What the agent saw, in its words. */
  saw: string;
}

/** A served card's `live_check`, read safely; null when it has none. Pure. */
export function parseLiveCheck(raw: unknown, card?: { look_at?: { text?: string } | null; folds?: unknown; work?: unknown } | null): LiveCheckFacts | null {
  // The server's card (backend core/work_open_cards): what was checked is
  // its look_at line (drawn as the card's Look at) and what the agent saw
  // its "evidence" fold; work {id, project}. A card with a live_check block
  // of steps is read as it is.
  if ((!raw || typeof raw !== "object") && card) {
    const folds = Array.isArray(card.folds) ? (card.folds as Array<Record<string, unknown>>) : [];
    const ev = folds.find((f) => f && f.id === "evidence");
    const work = card.work && typeof card.work === "object" ? (card.work as Record<string, unknown>) : {};
    const saw = String(ev?.body ?? "").trim();
    return saw ? { work_id: clean(work.id), project: clean(work.project), where: "", steps: [], saw } : null;
  }
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const steps = Array.isArray(r.steps)
    ? r.steps
        .filter((s) => s && typeof s === "object")
        .map((s) => {
          const o = s as Record<string, unknown>;
          return { text: clean(o.text), evidence: String(o.evidence ?? "").trim(), passed: o.passed === true ? true : o.passed === false ? false : null, person: !!o.person };
        })
        .filter((s) => s.text)
    : [];
  return { work_id: clean(r.work_id), project: clean(r.project), where: clean(r.where), steps, saw: String(r.saw ?? "").trim() };
}

/** A step's mark, in words for a screen reader. Pure. */
export function stepMark(s: Pick<LiveCheckStep, "passed" | "person">): { icon: "check" | "st-failed" | "st-asks" | "st-idle"; words: string } {
  if (s.person) return { icon: "st-asks", words: "Only you can check this" };
  if (s.passed === true) return { icon: "check", words: "Passed" };
  if (s.passed === false) return { icon: "st-failed", words: "Did not pass" };
  return { icon: "st-idle", words: "Not known" };
}

/** A `project_production` card's facts: the project it asks about. */
export interface ProductionFacts {
  /** The key the server stores the answer under: used as it is. */
  slug: string;
  project: string;
  /** Where it likely runs, when the server could tell, and where that came
   * from ("the repository's homepage"). */
  suggest?: ProductionSuggest | null;
}

export interface ProductionSuggest {
  where: string;
  from: string;
}

/** The server's prefill: `{production | where, from}`. Pure. */
export function parseSuggest(raw: unknown): ProductionSuggest | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const where = clean(r.production) || clean(r.where);
  return where ? { where, from: clean(r.from) } : null;
}

export function parseProduction(raw: unknown, subject = ""): ProductionFacts | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  const slug = clean(r.slug);
  return slug ? { slug, project: clean(r.project) || clean(subject) || slug, suggest: parseSuggest(r.suggest) } : null;
}

// The in-card form asked for from somewhere else (a compact card, the phone
// link): the full card opens with it shown.
const formWanted = new Set<string>();
const formListeners = new Set<(cardKey: string) => void>();
export function wantProductionForm(cardKey: string): void {
  if (!cardKey) return;
  formWanted.add(cardKey);
  // A card on screen opens it now (Y in the stack: the key goes through
  // the stack, not the card's own buttons).
  for (const l of [...formListeners]) l(cardKey);
}
/** Hear a form asked for while the card is on screen. */
export function onProductionForm(fn: (cardKey: string) => void): () => void {
  formListeners.add(fn);
  return () => formListeners.delete(fn);
}
/** Is this answer the production card's "It runs here..." (it opens the
 * form; it never goes as it is)? Pure. */
export function opensProductionForm(run: { do?: string; op?: unknown } | null | undefined, card?: { approve?: { op?: unknown } } | null): boolean {
  // The face's Yes is {do: "approve"}: the card's own approve op says.
  const raw = run && run.do === "approve" ? card?.approve?.op : run && run.do === "op" ? run.op : null;
  const op = raw as { act?: string; kind?: string; answer?: unknown } | null;
  return !!op && op.act === "production" && op.kind === "runs" && !op.answer;
}
/** Was the form asked for on this card? Asking takes the wish. */
export function takeProductionForm(cardKey: string): boolean {
  return formWanted.delete(cardKey);
}

// --- Done work, for While you were away ------------------------------------------

export const WORK_DONE_KEY = ["work-open", "done"] as const;

/** Was this piece of work checked live and found working (not set aside,
 * not merged in a project with nothing to deploy)? The server's line says
 * so: "Checked live, it works". Pure. */
export function checkedLive(item: Pick<WorkItem, "stage" | "line">): boolean {
  return item.stage === "done" && /^checked live\b/i.test(item.line);
}

/** Every piece of work, done ones too (GET /api/work-open?done=1). */
export function useWorkWithDone(enabled = true): WorkOpenList | null {
  const q = useQuery({
    queryKey: WORK_DONE_KEY,
    queryFn: async () => {
      try {
        return parseWorkOpen(await api("/api/work-open?done=1"));
      } catch {
        return EMPTY_WORK;
      }
    },
    staleTime: 10_000,
    refetchInterval: 60_000,
    enabled,
  });
  return q.data || null;
}
