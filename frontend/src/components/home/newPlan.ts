/** + New's plan (HOME-API.md v1): what the server reads in the field's lines
 * with "New session" chosen (POST /api/home/plan: project, computer, name,
 * agent, route, and the sessions that already do this work, from the
 * router), and the start (POST /api/home/start: one entry, one leg a line).
 * The page never scores: a card is "Continue there" only when the server's
 * first fit is sure. What the person changes on a card is kept by its line,
 * so typing more doesn't undo a chip. Pure but for the two requests. */

import { api, ApiError } from "../../api/client";
import { queryClient } from "../../state/queries";
import { LATELY_KEY } from "./homeSay";
import { newRequestId, type HomeEntry } from "./homeApi";

export interface PlanFit {
  title: string;
  name: string;
  computer: string;
  state: string;
  sure: "yes" | "likely" | string;
  why: string;
  score?: number;
}

export interface PlanRepo {
  path: string;
  name: string;
  why?: string;
}

export interface PlanStop {
  kind: "plain_folder" | "name_clash" | "no_agent" | string;
  words: string;
}

export interface PlanItem {
  line: string;
  repo: PlanRepo | null;
  computer: { name: string; this_computer: boolean; why?: string };
  name: string;
  agent: string;
  route: { id: string; label: string };
  fits: PlanFit[];
  action: "continue" | "new";
  stops: PlanStop[];
  /** The person chose this card's project (No project included); set by
   * withChanges, never by the server. */
  repo_picked?: boolean;
}

export interface NewPlan {
  items: PlanItem[];
  button: string;
}

/** What the person changed on one card. */
export interface PlanChange {
  action?: "continue" | "new";
  repo?: PlanRepo | null;
  computer?: { name: string; this_computer: boolean };
  name?: string;
  agent?: string;
  route?: { id: string; label: string };
}

export type PlanChanges = Record<string, PlanChange>;

export function fetchPlan(text: string, here: string | null, signal?: AbortSignal): Promise<NewPlan> {
  return api<NewPlan>("/api/home/plan", { method: "POST", json: here ? { text, here } : { text }, signal }).then((p) => ({
    items: Array.isArray(p?.items) ? p.items : [],
    button: String(p?.button || ""),
  }));
}

/** The plan with the person's changes on it. A card can continue only in a
 * session the server named. */
export function withChanges(items: readonly PlanItem[], changes: PlanChanges, firstRepo?: PlanRepo | null): PlanItem[] {
  return items.map((it) => {
    // A project + New came with (Often used): every card's, until changed.
    const c = firstRepo && changes[it.line]?.repo === undefined && it.repo?.path !== firstRepo.path ? { ...changes[it.line], repo: firstRepo } : changes[it.line];
    if (!c) return it;
    const out: PlanItem = { ...it, ...c } as PlanItem;
    if (out.action === "continue" && !it.fits.length) out.action = "new";
    // A project changed by hand: the server's plain-folder stop was about the
    // old one (Options says it again for the new one).
    if (c.repo !== undefined) {
      out.stops = it.stops.filter((s) => s.kind !== "plain_folder");
      out.repo_picked = true;
    }
    if (c.agent !== undefined && c.agent !== it.agent) out.stops = out.stops.filter((s) => s.kind !== "no_agent");
    return out;
  });
}

/** The one button's words, as the server says them for its own plan
 * (routes/home.py `_button`): "Start", "Start 2", "Continue there",
 * "Start 2, send 1 to a session that fits". Counting, not scoring. */
export function planButton(items: readonly Pick<PlanItem, "action">[]): string {
  const fresh = items.filter((i) => i.action === "new").length;
  const cont = items.length - fresh;
  if (!items.length) return "Start";
  if (!cont) return fresh === 1 ? "Start" : "Start " + fresh;
  const there = cont === 1 ? "send 1 to a session that fits" : "send " + cont + " to sessions that fit";
  if (!fresh) return cont === 1 ? "Continue there" : "Send " + cont + " to sessions that fit";
  return "Start " + fresh + ", " + there;
}

/** The new cards the server found no project for and the person hasn't
 * picked one (or No project) on: their chip says "Pick a project" and Start
 * waits, so one press never starts work in the wrong place. */
export function projectWaits(items: readonly PlanItem[]): PlanItem[] {
  return items.filter((i) => i.action === "new" && !i.repo && !i.repo_picked);
}

/** What stops Start: a card starting new with a stop on it. */
export function planStops(items: readonly PlanItem[]): PlanStop[] {
  return items.filter((i) => i.action === "new").flatMap((i) => i.stops);
}

/** "invoice-pdf", or "invoice-pdf on mac-mini" when it lives elsewhere. */
export function fitPlace(fit: Pick<PlanFit, "name" | "title" | "computer">, thisComputer: string): string {
  const name = fit.name || fit.title;
  return fit.computer && fit.computer !== thisComputer ? name + " on " + fit.computer : name;
}

export interface StartItem {
  line: string;
  action: "new" | "continue";
  to?: string;
  computer?: string;
  repo?: string;
  name?: string;
  agent?: string;
  route?: string;
  options?: Record<string, unknown>;
}

/** The start's items: a continue names its session, a new one carries its
 * chips. Pure. */
export function startItems(items: readonly PlanItem[]): StartItem[] {
  return items.map((it) => {
    const fit = it.fits[0];
    if (it.action === "continue" && fit) return { line: it.line, action: "continue", to: fit.title, computer: fit.computer };
    return {
      line: it.line,
      action: "new",
      repo: it.repo?.path || "",
      computer: it.computer.this_computer ? "" : it.computer.name,
      name: it.name,
      agent: it.agent,
      route: it.route.id,
      options: {},
    };
  });
}

/** POST /api/home/start. A 409 for low memory comes back as an ApiError
 * (memoryLow says so), to be sent again with start anyway. */
export async function startPlan(
  text: string,
  items: readonly PlanItem[],
  opts: { start_anyway?: boolean; request_id?: string; run?: { grouping: "each" | "together"; concurrency: number } } = {}
): Promise<HomeEntry> {
  const res = await api<{ entry: HomeEntry }>("/api/home/start", {
    method: "POST",
    json: {
      text,
      via: "new",
      request_id: opts.request_id || newRequestId(),
      items: startItems(items),
      ...(opts.start_anyway ? { start_anyway: true } : {}),
      // One team run (one PR for all, N at a time, ticket IDs): HOME-API's
      // run. Absent, the start is exactly as before.
      ...(opts.run ? { run: opts.run } : {}),
    },
  });
  void queryClient.invalidateQueries({ queryKey: LATELY_KEY });
  return res.entry;
}

/** The server's sentence when a start was refused for low memory, else "". */
export function memoryLow(err: unknown): string {
  if (!(err instanceof ApiError) || err.status !== 409) return "";
  const b = (err.body || {}) as { memory_confirm?: unknown; message?: unknown; error?: unknown };
  if (!b.memory_confirm) return "";
  return String(b.message || b.error || "Memory is low on this computer.");
}

/** The last part of a path, for a project chosen with Another folder…. */
export function baseName(path: string): string {
  const parts = String(path || "").replace(/[\\/]+$/, "").split(/[\\/]/);
  return parts[parts.length - 1] || path;
}

/** Options › Save as an idea: one idea a line, in Your list; nothing
 * starts. Returns how many were saved. */
export async function saveIdeas(text: string): Promise<number> {
  const lines = text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  for (const t of lines) await api("/api/ideas", { json: { text: t } });
  return lines.length;
}
