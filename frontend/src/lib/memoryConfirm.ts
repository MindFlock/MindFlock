/** "Memory is low": the confirm a person's own start gets while the machine
 * is short of memory (backend core/launch_gate.py).
 *
 * A person's New session, Duplicate, Start, Start all, Resume and Wake are
 * never queued like an agent's starts, but while memory reads low or
 * critical NOW (never over a projection: those pace automatic starts only)
 * the server answers 409 `{memory_confirm: true, level, reason, message}`
 * instead of starting; `message` leads with the signals behind the level,
 * so the dialog never says "critically low" over 13 GB free without the
 * stall that set it. The app
 * asks (components/MemoryConfirm.tsx):
 *  - "Start anyway" resends the request with `start_anyway: true`;
 *  - "Put idle agents to sleep first" asks the server to sleep the idle,
 *    unwatched agents (`POST /api/server/sleep-idle`), then resends the
 *    plain request (which may ask again if that freed too little);
 *  - "Cancel" starts nothing.
 * Critical memory is the same dialog with stronger words.
 *
 * Electron has no window.confirm, so this is a promise the dialog settles:
 * `withMemoryConfirm(send)` wraps any start. */

import { api, type ApiError } from "../api/client";
import { toast } from "./toast";

/** The 409 body (core/launch_gate.person_refusal). */
export interface MemoryConfirmBody {
  memory_confirm: true;
  level: "low" | "critical";
  /** The dialog's own line, leading with the reason: "Memory is critical:
   * processes stalled on memory 34% of the last minute. Starting another
   * agent will likely freeze the machine." (an older snapshot without `why`:
   * "Memory is low: 3.1 GB free. …"). */
  message: string;
  /** The verdict's reason alone (memory_pressure.describe), "" if none. */
  reason?: string;
  error?: string;
  free?: number;
  total?: number;
  warming?: number;
  live?: number | null;
  /** A computer of yours with room for it (core/launch_gate.elsewhere): a
   * new session's 409 only. New presets its Where chip there instead of
   * asking (SPEC §13.1 step 1, OD-64). */
  elsewhere?: Elsewhere;
}

/** Where a person's start could go while this computer is short. */
export interface Elsewhere {
  device: string;
  label: string;
}

export type MemoryChoice = "start" | "sleep" | "cancel";

/** The memory-confirm body of a failed request, or null for any other
 * failure. */
export function memoryConfirmOf(e: unknown): MemoryConfirmBody | null {
  // Read by shape (an ApiError's status + body), not instanceof: a caller's
  // module may hold a different copy of the class (a test's client mock).
  const err = e as Partial<ApiError> | null;
  if (!err || typeof err !== "object" || err.status !== 409) return null;
  const b = err.body as Partial<MemoryConfirmBody> | null;
  if (!b || typeof b !== "object" || b.memory_confirm !== true) return null;
  return {
    memory_confirm: true,
    level: b.level === "critical" ? "critical" : "low",
    message: typeof b.message === "string" && b.message ? b.message : "Memory is low.",
    error: b.error,
    reason: typeof b.reason === "string" ? b.reason : undefined,
    free: b.free,
    total: b.total,
    warming: b.warming,
    live: b.live,
    elsewhere: elsewhereOf(b.elsewhere),
  };
}

function elsewhereOf(v: unknown): Elsewhere | undefined {
  const e = v as Partial<Elsewhere> | null;
  if (!e || typeof e !== "object" || typeof e.device !== "string" || !e.device) return undefined;
  return { device: e.device, label: typeof e.label === "string" && e.label ? e.label : e.device };
}

/** What the dialog is showing: the body, what is being started, and the
 * promise's resolver. */
export interface PendingConfirm {
  body: MemoryConfirmBody;
  what: string;
  /** False once the idle agents were already put to sleep for this start:
   * the dialog then offers only Start anyway / Cancel. */
  canSleep: boolean;
  resolve(choice: MemoryChoice): void;
}

let pending: PendingConfirm | null = null;
const listeners = new Set<() => void>();

function emit() {
  for (const l of listeners) l();
}

export function subscribeMemoryConfirm(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function currentMemoryConfirm(): PendingConfirm | null {
  return pending;
}

/** Show the dialog and wait for the person's choice. A second ask while one
 * is open answers "cancel" for the older one (one dialog at a time). */
export function askMemoryConfirm(
  body: MemoryConfirmBody,
  what: string,
  canSleep = true
): Promise<MemoryChoice> {
  return new Promise((resolve) => {
    if (pending) pending.resolve("cancel");
    const me: PendingConfirm = {
      body,
      what,
      canSleep,
      resolve(choice) {
        if (pending === me) {
          pending = null;
          emit();
        }
        resolve(choice);
      },
    };
    pending = me;
    emit();
  });
}

/** The sleep-idle answer. */
export interface SleepIdleAnswer {
  slept: string[];
  freed_mb: number;
  /** The idle, awake sessions that were not put to sleep, with the rule that
   * kept each (backend core/sleep: "open in a terminal"…). Absent on an
   * older server. */
  stays?: Record<string, string>;
}

/** The event that says which sessions were just put to sleep (detail: their
 * titles). */
export const SLEPT_EVENT = "mindflock:slept";

/** Hooks the wrapper uses, swappable in tests. */
export const memoryConfirmDeps = {
  ask: askMemoryConfirm,
  sleepIdle: () => api<SleepIdleAnswer>("/api/server/sleep-idle", { json: {} }),
  /** Where the slept line goes when the caller passes no `onSlept`. */
  say: (line: string) => toast(line),
  /** The rows the server put to sleep say Sleeping at once: an event that
   * state/queries hears (`markSlept`); this module can't import it, as
   * state/queries already reaches this one. */
  marked: (a: SleepIdleAnswer) => {
    if (typeof document !== "undefined") document.dispatchEvent(new CustomEvent(SLEPT_EVENT, { detail: a.slept || [] }));
  },
};

/** Thrown by `withMemoryConfirm` when the person chose Cancel. Callers that
 * show their own failure toast skip it (`isMemoryCancel`). */
export class MemoryCancelled extends Error {
  constructor() {
    super("Not started: memory is low");
  }
}

export function isMemoryCancel(e: unknown): boolean {
  return e instanceof MemoryCancelled;
}

/** Run a person's start `send(startAnyway)`. On a memory-confirm 409 ask, then
 * resend as the person chose. Rethrows every other failure, and
 * MemoryCancelled on Cancel. `onSlept` hears what the sleep choice freed;
 * without one the slept line is toasted — "Put idle agents to sleep first"
 * never passes in silence, whichever start it was chosen from. */
export async function withMemoryConfirm<T>(
  what: string,
  send: (startAnyway: boolean) => Promise<T>,
  onSlept?: (a: SleepIdleAnswer) => void
): Promise<T> {
  let slept = false;
  for (;;) {
    try {
      return await send(false);
    } catch (e) {
      const body = memoryConfirmOf(e);
      if (!body) throw e;
      const choice = await memoryConfirmDeps.ask(body, what, !slept);
      if (choice === "start") return await send(true);
      if (choice === "cancel" || slept) throw new MemoryCancelled();
      slept = true;
      const a = await memoryConfirmDeps.sleepIdle();
      try {
        memoryConfirmDeps.marked(a);
        if (onSlept) onSlept(a);
        else memoryConfirmDeps.say(sleptLine(a));
      } catch {
        // Only the feedback failed: the sleep happened, so try the start.
      }
    }
  }
}

/** What keeps an idle agent awake, as the end of "<name> …" (backend
 * core/sleep's vetoes, the ones an idle, awake session can have). */
const STAY_WORDS: Record<string, string> = {
  "open in a terminal": "is open in a terminal",
  "dialog on screen": "is asking something",
  "not idle": "is still working",
  "turn not ended": "is still working",
  "prompts queued": "has prompts waiting for it",
  "messages waiting": "has messages waiting for it",
  "setup running": "is still being set up",
  "in a team run": "is in a team run",
  "shipping by itself": "is shipping by itself",
  "its workers are running": "has workers still running",
  "its CLI can't resume": "uses an agent that can't pick up its conversation again",
  "in place": "works in your own folder",
  "peer-shared": "is shared with a peer",
  "agent not running": "has no agent running",
  "workspace missing": "has lost its folder",
  "its conversation id is unknown and its folder is shared": "shares its folder and could not wake as itself",
};

/** "flaky-ci is open in a terminal" — why one idle agent stays awake. */
export function stayWords(name: string, veto: string): string {
  // The server's veto for commands its agent left running ("background …").
  if (/^background\b/.test(veto)) return name + " has a command still running";
  return name + " " + (STAY_WORDS[veto] || "stays awake (" + (veto || "the server said no") + ")");
}

/** "flaky-ci is open in a terminal" / "… , and 2 more stay awake" — the
 * first of `stays` in words, "" when none. `name` shows a title. */
export function staysLine(stays: Record<string, string> | undefined, name: (t: string) => string = (t) => t): string {
  const all = Object.entries(stays || {});
  if (!all.length) return "";
  const [title, veto] = all[0];
  const more = all.length - 1;
  return stayWords(name(title), veto) + (more ? ", and " + more + " more " + (more === 1 ? "stays" : "stay") + " awake" : "");
}

/** A title as a toast names it when the caller gives no name: without its
 * computer's prefix. */
const plainName = (t: string) => t.split("::").pop() || t;

/** "Put flaky-ci to sleep (freed ~400 MB)." / "Put 3 idle agents to sleep:
 * a, b, c." (judge 6 daily 11: "Put 1 idle agent to sleep." named none) /
 * "Couldn't put an agent to sleep: flaky-ci is open in a terminal." The last
 * is a failure in words (lib/toast looksLikeError), so whoever toasts it
 * shows it as one, never with a success tick (judge 2, D3). */
export function sleptLine(a: SleepIdleAnswer, name: (t: string) => string = plainName): string {
  const n = a.slept.length;
  if (!n) return "Couldn't put an agent to sleep: " + (staysLine(a.stays, name) || "none is idle") + ".";
  const freed = a.freed_mb >= 1024 ? (a.freed_mb / 1024).toFixed(1) + " GB" : a.freed_mb + " MB";
  const names = a.slept.slice(0, 3).map(name);
  const who = n === 1 ? names[0] : n + " idle agents";
  const list = n === 1 ? "" : ": " + names.join(", ") + (n > 3 ? " and " + (n - 3) + " more" : "");
  return "Put " + who + " to sleep" + list + (a.freed_mb > 0 ? " (freed ~" + freed + ")" : "") + ".";
}
