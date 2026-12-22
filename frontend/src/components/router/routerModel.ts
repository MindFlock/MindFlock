/** The Router window's pure side (components/router/RouterWindow): the
 * server's answers made safe to show, what to do with a pick, and the words
 * on each bubble. The requests are here too, so the window holds no fetch
 * of its own. Backend: core/prompt_router.py, routes/router.py. */

import { api } from "../../api/client";

/** Seconds a sure pick waits, with Undo, before it is sent. */
export const UNDO_MS = 3000;
/** Longest prompt typed (the server cuts at 20000). */
export const TEXT_MAX = 20000;

export type How = "name" | "model" | "words" | "none" | "picked" | "corrected";

/** Where a new session would start (core/repo_guess). */
export interface RepoGuess {
  kind: string;
  path: string;
  name: string;
  why: string;
}

/** POST /api/router/route. */
export interface RoutePick {
  target: string | null;
  /** Every session the prompt named ("@a @b text"): two or more, each gets
   * it. Empty for the usual one target. */
  targets: string[];
  new: boolean;
  confidence: "high" | "low";
  reason: string;
  choices: string[];
  how: How;
  /** What gets sent: the addressing words ("tell x to") taken off. */
  text: string;
  repo: RepoGuess | null;
}

/** One history line (GET /api/router items). */
export interface RouterItem {
  id: string;
  text: string;
  target: string;
  new: boolean;
  how: string;
  reason: string;
  confidence: string;
  status: "sent" | "queued" | "started" | "failed" | string;
  error: string;
  corrects: string;
  wrong: boolean;
  at: number;
}

export interface RouterState {
  items: RouterItem[];
  ask_first: boolean;
}

const str = (v: unknown) => (typeof v === "string" ? v : "");
const obj = (v: unknown): Record<string, unknown> => (v && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {});
const strs = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string" && !!x) : []);

export function toPick(raw: unknown, typed: string): RoutePick {
  const r = obj(raw);
  const repo = obj(r.repo);
  const how = str(r.how);
  return {
    target: str(r.target) || null,
    targets: strs(r.targets).length > 1 ? strs(r.targets) : [],
    new: r.new === true,
    confidence: r.confidence === "high" ? "high" : "low",
    reason: str(r.reason),
    choices: strs(r.choices).slice(0, 3),
    how: (["name", "model", "words", "none"].includes(how) ? how : "none") as How,
    text: str(r.text) || typed,
    repo: str(repo.kind) ? { kind: str(repo.kind), path: str(repo.path), name: str(repo.name), why: str(repo.why) } : null,
  };
}

export function toItem(raw: unknown): RouterItem | null {
  const r = obj(raw);
  if (!str(r.id)) return null;
  return {
    id: str(r.id),
    text: str(r.text),
    target: str(r.target),
    new: r.new === true,
    how: str(r.how),
    reason: str(r.reason),
    confidence: str(r.confidence),
    status: str(r.status) || "sent",
    error: str(r.error),
    corrects: str(r.corrects),
    wrong: r.wrong === true,
    at: typeof r.at === "number" ? r.at : 0,
  };
}

export function toState(raw: unknown): RouterState {
  const r = obj(raw);
  const items = Array.isArray(r.items) ? r.items.map(toItem).filter((x): x is RouterItem => !!x) : [];
  return { items, ask_first: r.ask_first === true };
}

/** What the window does with a pick: send it after the Undo pause, or ask
 * which one. A new session always asks; "Always ask before sending" asks
 * every time. */
export function nextStep(pick: RoutePick, askFirst: boolean): "countdown" | "ask" {
  if (askFirst || pick.new || !pick.target || pick.confidence !== "high") return "ask";
  return "countdown";
}

/** The buttons a not-sure pick offers: up to three sessions, the likeliest
 * first, never `without` (the one a "Wrong one?" came from), then New. */
export function choiceButtons(pick: Pick<RoutePick, "target" | "choices" | "new">, without = ""): string[] {
  const out: string[] = [];
  for (const t of [...(pick.new ? [] : [pick.target || ""]), ...pick.choices]) {
    if (t && t !== without && !out.includes(t)) out.push(t);
  }
  return out.slice(0, 3);
}

/** The sessions a pick that needs no asking goes to: each one named, or
 * its one target. "@a @b text" used to go to a only. */
export function pickTargets(pick: Pick<RoutePick, "target" | "targets">): string[] {
  if (pick.targets.length > 1) return pick.targets;
  return pick.target ? [pick.target] : [];
}

/** "a and b", "a, b and c": who a prompt is going to, by name. */
export function namesLine(names: readonly string[]): string {
  if (names.length <= 1) return names[0] || "";
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

/** The small "why" line under a bubble. */
export function whyLine(item: Pick<RouterItem, "how" | "reason">): string {
  const by: Record<string, string> = {
    name: "You named it",
    model: "Picked by a small model",
    words: "Matched on its task's words",
    picked: "You picked it",
    corrected: "You picked it after a wrong one",
  };
  const lead = by[item.how] || "";
  const reason = item.reason && item.reason !== "You named it." && item.reason !== "You named them." ? item.reason : "";
  return [lead, reason].filter(Boolean).join(" — ");
}

/** The word after "→ session" on a bubble. */
export function statusWord(item: Pick<RouterItem, "status" | "error" | "new">): string {
  if (item.status === "queued") return "waiting its turn";
  if (item.status === "started") return "new session";
  if (item.status === "failed") return "didn't send: " + (item.error || "error");
  return "";
}

/** The New session button's words: where it would start. */
export function newLabel(repo: RepoGuess | null): string {
  if (!repo) return "New session";
  if (repo.kind === "general" || !repo.name) return "New session (General)";
  return "New session in " + repo.name;
}

// --- requests ----------------------------------------------------------------
export async function loadRouter(): Promise<RouterState> {
  return toState(await api("/api/router"));
}

export async function routePrompt(text: string, signal?: AbortSignal): Promise<RoutePick> {
  return toPick(await api("/api/router/route", { method: "POST", json: { text }, signal }), text);
}

export interface SendBody {
  text: string;
  target?: string;
  new?: boolean;
  repo_path?: string;
  how?: string;
  reason?: string;
  confidence?: string;
  corrects?: string;
  start_anyway?: boolean;
}

export async function sendRouted(body: SendBody): Promise<RouterItem | null> {
  const r = obj(await api("/api/router/send", { method: "POST", json: body }));
  return toItem(r.item);
}

export async function setAskFirst(on: boolean): Promise<RouterState> {
  return toState(await api("/api/router/settings", { method: "POST", json: { ask_first: on } }));
}

export async function clearRouter(): Promise<RouterState> {
  return toState(await api("/api/router", { method: "DELETE" }));
}

/** A 409 from a new session's start while memory is low: the server's
 * sentence, or "" when the error is something else. */
export function memoryConfirmText(body: unknown): string {
  const b = obj(body);
  const res = obj(b.result);
  if (res.memory_confirm === true) return str(res.message) || "Memory is low.";
  return "";
}

/** The item a failed send recorded (its body carries `item`), or null. */
export function failedItem(body: unknown): RouterItem | null {
  return toItem(obj(body).item);
}
