/** Dispatch's placer, the client side (SPEC §8.3): where one piece of text
 * goes (`POST /api/router/route`, backend core/prompt_router.py `route()`),
 * sending it there (`POST /api/router/send`), and what was sent before
 * (`GET /api/router`, the last 200; "Recently sent" shows the newest 20).
 * The top box, the work box and Recently sent use it; it holds no view.
 * (The `/api/router` paths keep their 0.x names: the CLI, the phone and
 * saved links call them.)
 *
 * `sendLater` is the work box's "Send to <session>": the toast "Sent to
 * api-auth" with Undo for 4 s, and nothing reaches the agent until the 4 s
 * are up, so Undo truly pulls it back unread (SPEC §8.2 "After sending"). */

import { create } from "zustand";
import { api } from "../../api/client";
import { noteSent } from "../../lib/tileState";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { holdWorking, releaseWorking } from "../../state/queries";
import { useUi } from "../../state/store";

/** Longest prompt typed (the server cuts at 20000). */
export const TEXT_MAX = 20000;
/** How long the work box's Send waits, with Undo in its toast, before the
 * text reaches the session (SPEC §8.2: 4 s). */
export const SEND_UNDO_MS = 4000;
/** How many sends "Recently sent" lists (SPEC §8.4.1). */
export const RECENT_MAX = 20;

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
  /** Every session the text named ("@a @b text"): two or more, each gets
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

/** One send (GET /api/router items). */
export interface SentItem {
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
  /** Epoch seconds. */
  at: number;
}

export interface SentState {
  /** Oldest first, as the server keeps them. */
  items: SentItem[];
  /** "Always ask before sending": the work box never pre-selects Send. */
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

export function toItem(raw: unknown): SentItem | null {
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

export function toState(raw: unknown): SentState {
  const r = obj(raw);
  const items = Array.isArray(r.items) ? r.items.map(toItem).filter((x): x is SentItem => !!x) : [];
  return { items, ask_first: r.ask_first === true };
}

/** The newest `max` sends, newest first: what Recently sent lists. */
export function recentFirst(items: readonly SentItem[], max: number = RECENT_MAX): SentItem[] {
  return items.slice(-max).reverse();
}

/** The sessions a pick goes to: each one named, or its one target. */
export function pickTargets(pick: Pick<RoutePick, "target" | "targets">): string[] {
  if (pick.targets.length > 1) return pick.targets;
  return pick.target ? [pick.target] : [];
}

/** "a and b", "a, b and c": who a text is going to, by name. */
export function namesLine(names: readonly string[]): string {
  if (names.length <= 1) return names[0] || "";
  return names.slice(0, -1).join(", ") + " and " + names[names.length - 1];
}

/** How a place was chosen, then why: "Picked by a small model — about
 * speech". */
export function whyLine(item: Pick<SentItem, "how" | "reason">): string {
  const by: Record<string, string> = {
    name: "You named it",
    model: "Picked by a small model",
    words: "Matched on its task's words",
    picked: "You picked it",
    corrected: "You picked it after a wrong one",
  };
  const reason = item.reason && item.reason !== "You named it." && item.reason !== "You named them." ? item.reason : "";
  // A near match ("Closest to “add-dark-mod-tog”: …") is not "You named it".
  const lead = item.how === "name" && /^Closest to /.test(reason) ? "" : by[item.how] || "";
  return [lead, reason].filter(Boolean).join(" — ");
}

/** What happened to a send, after "to <session>"; "" for a plain send. */
export function statusWord(item: Pick<SentItem, "status" | "error" | "wrong">): string {
  if (item.wrong) return "wrong one";
  if (item.status === "queued") return "waiting its turn";
  if (item.status === "started") return "new session";
  if (item.status === "failed") return "didn't send: " + (item.error || "error");
  return "";
}

/** "just now", "4 min ago", "2 h ago", "3 days ago": when, from epoch
 * seconds. */
export function agoWords(atSec: number, nowMs: number = Date.now()): string {
  if (!atSec) return "";
  const s = Math.max(0, Math.round(nowMs / 1000 - atSec));
  if (s < 60) return "just now";
  if (s < 3600) return Math.floor(s / 60) + " min ago";
  if (s < 86400) return Math.floor(s / 3600) + " h ago";
  const d = Math.floor(s / 86400);
  return d === 1 ? "yesterday" : d + " days ago";
}

/** Whether a send can still be called the wrong one and sent elsewhere: a
 * delivered (or queued) send to a running session, not already corrected. */
export function canCorrect(item: Pick<SentItem, "new" | "status" | "wrong" | "target">): boolean {
  return !!item.target && !item.new && !item.wrong && item.status !== "failed";
}

/** The first words of a sent text, for a toast's muted line. */
export function firstWords(text: string, n = 60): string {
  const t = String(text || "").replace(/\s+/g, " ").trim();
  return t.length > n ? t.slice(0, n - 1) + "…" : t;
}

// --- requests ----------------------------------------------------------------
export async function loadSent(): Promise<SentState> {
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

export async function sendRouted(body: SendBody): Promise<SentItem | null> {
  const r = obj(await api("/api/router/send", { method: "POST", json: body }));
  return toItem(r.item);
}

export async function setAskFirst(on: boolean): Promise<SentState> {
  return toState(await api("/api/router/settings", { method: "POST", json: { ask_first: on } }));
}

export async function clearSent(): Promise<SentState> {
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

// --- Send to a session, with Undo --------------------------------------------
type Sender = (body: SendBody) => Promise<SentItem | null>;
let sender: Sender = sendRouted;

/** Tests: send through `fn` instead of the server. */
export function setSender(fn: Sender | null): void {
  sender = fn ?? sendRouted;
}

const waiting = new Map<number, ReturnType<typeof setTimeout>>();
let nextSend = 1;

export interface SendLaterOpts {
  /** Undo was pressed: nothing was sent. Gets the text back (the top box
   * puts it back in the box, to send elsewhere). */
  onUndo?(text: string): void;
  /** It went (or failed). */
  onSent?(item: SentItem | null): void;
}

/** Send `body` (a target, never `new`) after SEND_UNDO_MS, with a toast
 * "Sent to api-auth — <first words>" whose Undo stops it before anything
 * reaches the session. Its tile says "You sent: …" once it goes. Returns
 * the id `undoSend` takes. */
export function sendLater(body: SendBody & { target: string }, opts: SendLaterOpts = {}): number {
  const id = nextSend++;
  const name = windowName(body.target);
  const go = async () => {
    waiting.delete(id);
    holdWorking(body.target); // its row says Working at once
    try {
      const item = await sender(body);
      if (item?.status === "queued") releaseWorking(body.target);
      noteSent(body.target, body.text);
      opts.onSent?.(item);
    } catch (err) {
      releaseWorking(body.target);
      const why = err instanceof Error ? err.message : String(err);
      toast(`Couldn't send to ${name}: ${why}`, { error: true });
      opts.onSent?.(null);
    }
  };
  waiting.set(
    id,
    setTimeout(() => void go(), SEND_UNDO_MS)
  );
  toast(`Sent to ${name} — “${firstWords(body.text)}”`, {
    duration: SEND_UNDO_MS,
    action: {
      label: "Undo",
      ariaLabel: `Undo: don't send it to ${name}`,
      onClick: () => {
        if (undoSend(id)) opts.onUndo?.(body.text);
      },
    },
  });
  return id;
}

/** Stop a send still in its 4 s. False when it already went. */
export function undoSend(id: number): boolean {
  const t = waiting.get(id);
  if (t === undefined) return false;
  clearTimeout(t);
  waiting.delete(id);
  return true;
}

// --- Recently sent in the top box ----------------------------------------------
interface SentView {
  /** The top box shows Recently sent in place of its list. */
  on: boolean;
  set(on: boolean): void;
}

export const useSentView = create<SentView>((set) => ({
  on: false,
  set: (on) => set({ on }),
}));

/** Open the top box on Recently sent ("Everything you have sent…", the
 * palette's Recently sent…, What's new). */
export function openRecentlySent(): void {
  useSentView.getState().set(true);
  const ui = useUi.getState();
  if (ui.openDialog !== "palette") ui.openDialogFor("palette");
}
