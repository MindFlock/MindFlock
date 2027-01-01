/** Projects' data (PROJECTS-API.md; the server is routes/project_board.py and
 * core/projects.py). The page shows what the server says: every state word,
 * count, reason and proof comes from it, and nothing is computed here.
 *
 *   GET  /api/projects                    the list, slipping first, and offers
 *   GET  /api/project/{id}                one project's page
 *   GET  /api/project/{id}/tell?person=   what changed since that person was told
 *   POST /api/projects/make · not-one     a group kept as a project, or not
 *   POST /api/project/{id}/move · statements · rename · delete · told
 *
 * Live: the server's `projects.changed` event refetches what it names; a
 * window that gains focus refetches too (the event may have been missed).
 * Fast: the list's last answer is kept in localStorage, so the page draws it
 * in its first frame and the fresh answer replaces it in place. */

import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "../../api/client";
import { queryClient } from "../../state/queries";

// ---- shapes ---------------------------------------------------------------------

/** What a click on a sentence or a chip opens. */
export type FactOpen = { hash?: string; url?: string; session?: string } | null;

export interface Fact {
  id: string;
  kind: string;
  text: string;
  at: number;
  age_s: number;
  device: string | null;
  open?: FactOpen;
}

export type StateWord = "done" | "you" | "other" | "track" | "no_finish" | "stuck";

export interface WhoseMove {
  who: string | null;
  card?: string;
  asked_at?: number;
  since?: number;
  last_asked_at?: number;
  reminder?: string;
}

export interface ProjectState {
  word: StateWord;
  label: string;
  reason: string;
  since: number;
  age_s: number;
  whose_move: WhoseMove;
  fact?: Fact | null;
}

export interface Count {
  true: number;
  of: number;
  proposed: boolean;
}

export type StatementState = "true" | "open" | "false" | "unchecked_since_deploy" | "not_provable";

export type ProofKind = "merged" | "deployed" | "checked_live" | "you_said" | "test";
export const PROOF_KINDS: readonly ProofKind[] = ["merged", "deployed", "checked_live", "you_said", "test"];

export interface Proof {
  kind: ProofKind;
  text: string;
  result?: { value: number; unit: string; of?: string };
  at?: number;
  by?: string;
  stop?: { plan: string; n: number };
  fact?: Fact;
}

export interface Statement {
  id: string;
  n: number;
  text: string;
  state: StatementState;
  proof: Proof[];
  missing: string[];
  proof_kinds: ProofKind[];
  sessions: string[];
  agreed: boolean;
  notes?: string[];
  failed?: Fact;
  unchecked_since?: number;
  /** Day words for unchecked_since, when the server gives them. */
  unchecked_words?: string;
}

/** When it will be done: the server's words, always with their basis
 * ("About 3 days" · "2 of 6 points met in 4 days"), never a bare date. */
export interface Estimate {
  kind: "days" | "done" | "no_point" | "no_finish" | "stalled";
  short: string;
  basis: string;
  text: string;
  left_s: number;
  yours_points: number;
}

/** How far the project goes by itself (the server words all of it). */
/** "" = no level chosen: each route stops where its own steps say (every project's start). */
export type LimitTo = "" | "ask" | "merge" | "all";
export interface Limit {
  to: LimitTo;
  effective: LimitTo;
  label: string;
  says: string;
  check: string;
  rollback: string;
  track: { clean: number; need: number };
  options: { to: LimitTo; label: string; locked: boolean; why?: string }[];
  held: { key: string; title: string; what: string; why: string; at_words: string }[];
  alone: { key: string; text: string; at_words: string; undo: boolean; link?: string; cant_undo?: string }[];
}

export interface ListRow {
  id: string;
  name: string;
  state: ProjectState;
  count: Count;
  statements_dots: StatementState[];
  who_waits: string[];
  owed: null | string;
  touched_at: number;
  touched_age_s: number;
  /** "2 h ago", from the server once it sends it. */
  touched_words?: string;
  /** Absent from an older server. */
  estimate?: Estimate;
}

export interface OfferSession {
  lineage_id: string;
  title: string;
  device: string | null;
}

export interface Offer {
  offer_id: string;
  name: string;
  sessions: OfferSession[];
  why: string;
  proposed_statement?: string | null;
}

export interface Summary {
  stuck: number;
  you: number;
  no_finish?: number;
  other?: number;
  track: number;
  done_week: number;
}

export interface ProjectsList {
  projects: ListRow[];
  summary: Summary;
  offers: Offer[];
  done_earlier: number;
  as_of: number;
  oldest_fact_age_s: number;
  devices_quiet: string[];
  knows?: { waiting_on_people?: boolean };
}

export interface Sentence {
  text: string;
  opens?: Fact | null;
}

export interface Person {
  name: string;
  role?: string;
  from?: string;
  cares?: string[];
  told_at?: number;
  told_words?: string;
}

export interface WorkRow {
  lineage_id: string;
  title: string | null;
  device: string | null;
  state_icon: string;
  line: string;
  joined: "certain" | "prompt" | "topic";
  why?: string;
  also_in?: { id: string; name: string }[];
}

/** One answer given about this project (the server's `decisions`, newest
 *  first): what was asked, what was said, why, and what else was possible. */
export interface Decision {
  id?: string;
  at?: number;
  at_words?: string;
  by?: "you" | "default" | string;
  kind?: string;
  asked?: string;
  said?: string;
  /** An older draft's single line. */
  text?: string;
  why?: string;
  others?: string[];
  statement?: { id: string; n: number; text: string } | null;
  session?: string | null;
}

export interface ProjectPage {
  id: string;
  name: string;
  state: ProjectState;
  count: Count;
  touched_at: number;
  touched_age_s: number;
  touched_words?: string;
  lede: {
    sentences: Sentence[];
    written_from: number;
    at: number;
    oldest_age_s: number;
    by: "template" | "model";
    foot?: string;
  };
  estimate?: Estimate;
  limit?: Limit;
  in_the_way: {
    text: string;
    whose_move: WhoseMove;
    card?: { id: string; hash: string; if_no_answer?: string | { text: string } | null };
    /** What the owner can do when it is nobody's move ("Ask partner-keys to
     *  deploy PR #312"): the server's words and where it goes. Absent: no button. */
    /** `ship`: the session whose work waits to ship; the button opens its
     * diff, where it ships (`hash` for a page that does not know it). */
    act?: { label: string; hash: string; ship?: string } | null;
  };
  now: { text: string; sessions: string[] };
  next: { text: string };
  statements: Statement[];
  finish_line: {
    agreed: boolean;
    agreed_at?: number | null;
    agreed_words?: string;
    proposed_by: { session: string | null; from: string[] };
    edits: { at: number; text: string }[];
    ask?: { question: string; start: string };
  };
  people: Person[];
  decisions: Decision[];
  work: WorkRow[];
  unknown: string[];
}

export interface TellItem {
  text: string;
  /** The fact behind it (a point that became true); a plain string from an
   *  older server. */
  proof?: Fact | string | null;
  statement?: { id: string; n: number; text: string } | null;
  new: boolean;
  on: boolean;
  /** Whose item it is ("Sam: big exports"), when the server says. */
  why?: string;
}

export interface TellAnswer {
  person: string;
  told_at: number | null;
  told_words?: string;
  items: TellItem[];
  draft: string;
}

// ---- reading ----------------------------------------------------------------------

export const LIST_KEY = ["projects", "list"] as const;
export const pageKey = (id: string) => ["projects", "page", id] as const;
export const tellKey = (id: string, person: string) => ["projects", "tell", id, person] as const;

const CACHE = "mf_projects_list";

/** The list as last seen on this computer (the first frame's), or undefined. */
export function cachedList(): ProjectsList | undefined {
  try {
    const raw = localStorage.getItem(CACHE);
    if (!raw) return undefined;
    const v = JSON.parse(raw);
    return v && Array.isArray(v.projects) ? (v as ProjectsList) : undefined;
  } catch {
    return undefined;
  }
}

function keep(list: ProjectsList) {
  try {
    localStorage.setItem(CACHE, JSON.stringify(list));
  } catch {
    /* a full or blocked storage: the next start just waits for the server */
  }
}

/** The server's answer made safe to draw: missing arrays become empty. */
export function asList(b: unknown): ProjectsList {
  const o = (b && typeof b === "object" ? b : {}) as Partial<ProjectsList>;
  return {
    projects: Array.isArray(o.projects) ? o.projects : [],
    summary: o.summary || { stuck: 0, you: 0, track: 0, done_week: 0 },
    offers: Array.isArray(o.offers) ? o.offers : [],
    done_earlier: Number(o.done_earlier) || 0,
    as_of: Number(o.as_of) || 0,
    oldest_fact_age_s: Number(o.oldest_fact_age_s) || 0,
    devices_quiet: Array.isArray(o.devices_quiet) ? o.devices_quiet : [],
    knows: o.knows,
  };
}

async function fetchList(): Promise<ProjectsList> {
  const list = asList(await api("/api/projects"));
  keep(list);
  return list;
}

let bridged = false;
/** The server's `projects.changed` refetches the list and the pages it names. */
function bridgeEvents(): void {
  const ev = typeof window === "undefined" ? undefined : window.mindflock?.events;
  if (bridged || !ev) return;
  bridged = true;
  ev.subscribe("projects.changed", (env) => {
    const data = (env && (env as { data?: { changed?: unknown } }).data) || {};
    const ids = Array.isArray(data.changed) ? (data.changed as string[]) : [];
    void queryClient.invalidateQueries({ queryKey: LIST_KEY });
    if (!ids.length) void queryClient.invalidateQueries({ queryKey: ["projects", "page"] });
    for (const id of ids) void queryClient.invalidateQueries({ queryKey: pageKey(id) });
  });
}

/** Whether a call failed because the server has no such route yet (an older
 * computer): the page then says so instead of an error. */
export function notThere(e: unknown): boolean {
  return e instanceof ApiError && (e.status === 404 || e.status === 405);
}

/** The list: the cached one at once, the server's when it answers. */
export function useProjectsList() {
  useEffect(bridgeEvents, []);
  const q = useQuery({
    queryKey: LIST_KEY,
    queryFn: fetchList,
    initialData: cachedList,
    initialDataUpdatedAt: 0,
    staleTime: 2_000,
    refetchOnWindowFocus: true,
    refetchOnMount: true,
  });
  return { data: q.data, fresh: q.isFetchedAfterMount, error: q.error, refetch: q.refetch };
}

/** One project's page. A deleted or unknown id answers 404 `no_project`. */
export function useProjectPage(id: string) {
  useEffect(bridgeEvents, []);
  const q = useQuery({
    queryKey: pageKey(id),
    queryFn: () => api<ProjectPage>("/api/project/" + encodeURIComponent(id)),
    enabled: !!id,
    staleTime: 2_000,
    refetchOnWindowFocus: true,
    retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
  });
  const gone = q.error instanceof ApiError && q.error.status === 404;
  return { data: q.data, error: q.error, gone, loading: q.isLoading };
}

/** What changed since `person` was last told. */
export function useTell(id: string, person: string) {
  const q = useQuery({
    queryKey: tellKey(id, person),
    queryFn: () => api<TellAnswer>("/api/project/" + encodeURIComponent(id) + "/tell?person=" + encodeURIComponent(person)),
    enabled: !!id && !!person.trim(),
    staleTime: 0,
    retry: false,
  });
  return { data: q.data, error: q.error, loading: q.isLoading && !!person.trim() };
}

// ---- acting -----------------------------------------------------------------------

function post<T>(path: string, json: unknown): Promise<T> {
  return api<T>(path, { method: "POST", json });
}

const P = (id: string) => "/api/project/" + encodeURIComponent(id);

/** The page an action answered with, put in the cache; the list refetches. */
function landed(page: ProjectPage | null | undefined) {
  if (page && page.id) queryClient.setQueryData(pageKey(page.id), page);
  void queryClient.invalidateQueries({ queryKey: LIST_KEY });
  return page;
}

function listLanded(list: unknown) {
  if (list && typeof list === "object" && Array.isArray((list as ProjectsList).projects)) {
    const l = asList(list);
    queryClient.setQueryData(LIST_KEY, l);
    keep(l);
  } else void queryClient.invalidateQueries({ queryKey: LIST_KEY });
}

export async function makeFromOffer(offer_id: string): Promise<ProjectPage> {
  return landed(await post<ProjectPage>("/api/projects/make", { offer_id })) as ProjectPage;
}

export async function makeProject(name: string, sessions: string[]): Promise<ProjectPage> {
  return landed(await post<ProjectPage>("/api/projects/make", { name, sessions })) as ProjectPage;
}

export async function notOne(offer_id: string): Promise<void> {
  listLanded(await post("/api/projects/not-one", { offer_id }));
}

/** Move one session to another project (`to` null: out of every project). */
export async function moveSession(from: string, lineage_id: string, to: string | null): Promise<void> {
  landed(await post<ProjectPage>(P(from) + "/move", { lineage_id, to }));
  if (to) void queryClient.invalidateQueries({ queryKey: pageKey(to) });
}

export async function agreeFinish(id: string): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/statements", { agree: true })) as ProjectPage;
}

export type StatementEdit = { id?: string; text: string; proof_kinds: ProofKind[] };

export async function editFinish(id: string, edit: StatementEdit[], remove: string[]): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/statements", { edit, remove })) as ProjectPage;
}

export async function setLimit(id: string, body: { to: LimitTo; check?: string; rollback?: string; track?: number }): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/limit", body)) as ProjectPage;
}

export async function goAhead(id: string, key: string): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/go", { key })) as ProjectPage;
}

export async function undoAlone(id: string, key: string): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/undo", { key })) as ProjectPage;
}

export async function renameProject(id: string, name: string): Promise<ProjectPage> {
  return landed(await post<ProjectPage>(P(id) + "/rename", { name })) as ProjectPage;
}

export async function deleteProject(id: string): Promise<void> {
  listLanded(await post(P(id) + "/delete", {}));
  queryClient.removeQueries({ queryKey: pageKey(id) });
}

/** Copying counts as told: the server keeps when, and answers how to undo it. */
/** The proof's words: a Fact's text, or an older server's plain string. */
export function proofText(p: TellItem["proof"]): string {
  if (!p) return "";
  return typeof p === "string" ? p : p.text || "";
}

/** `undo` is the server's object, sent back unchanged. */
export async function markTold(id: string, person: string): Promise<{ told_at: number; undo?: unknown }> {
  const r = await post<{ told_at: number; undo?: unknown }>(P(id) + "/told", { person });
  void queryClient.invalidateQueries({ queryKey: pageKey(id) });
  return r;
}

export async function undoTold(id: string, person: string, undo: unknown): Promise<void> {
  await post(P(id) + "/told", { person, undo });
  void queryClient.invalidateQueries({ queryKey: pageKey(id) });
  void queryClient.invalidateQueries({ queryKey: ["projects", "tell", id] });
}

/** The server's error words, or a plain sentence. */
export function errorWords(e: unknown, fallback: string): string {
  if (e instanceof ApiError) {
    const b = e.body as { code?: string; error?: string } | null;
    if (b?.code === "answer_only") return "This phone can answer cards but not change projects.";
    if (b?.code === "guest") return "A guest link can't change projects.";
    if (b?.code === "no_proof_kind") return "Say how we would know each point is true.";
    if (b?.code === "moved_on") return "They were told again since, so there is nothing to undo.";
    if (b?.code === "no_person") return "Nobody by that name is on this project.";
    if (b?.error) return b.error;
  }
  return fallback;
}
