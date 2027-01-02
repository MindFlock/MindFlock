/** Flights — one route from waiting to landed (docs/flights.md).
 *
 * The words are birds', never planes': a FLYWAY is the route a flock follows
 * (the wire calls it a plan: `plans`, `plan_id`, `FlightPlan`); a FLIGHT is one
 * run of a flyway bound to one session; a STOP is one box on the flyway (the
 * wire's step) — a robot stop the server carries out, or a PERCH (a `you`
 * step) where the flight waits until somebody presses Done. The types below mirror
 * the contract's data model field for field (the backend serves exactly these
 * shapes) and the helpers are pure, so the Board, the pane strip, the rail and
 * the top-bar badge read one rule each and are pinned by tests without a DOM. */

import type { RunFailure } from "./unattended";
import type { Instance } from "../api/types";
import { relTime } from "./format";
import { STATE_WORDS } from "./stateWords";
import { capSourceDepth, sourceRungLabel, type Lane } from "./autopilot";
// Type only: lib/behaviorsFocus reads the store, which reads this module.
import type { BehaviorsTarget } from "./behaviorsFocus";
import type { OwedEntry, OwedGroup } from "./stopAsks";
import type { IconName } from "../icons";

// --- The contract's shapes ---------------------------------------------------

export type StepActor = "robot" | "you";
export type FlightState = "grounded" | "ready" | "running" | "waiting_you" | "paused" | "halted" | "done" | "cancelled";

/** Round 19: how a chain built on a session takes off — on ▶ Run or the
 * session's next prompt, only on ▶ Run, or at once (never stored as ready). */
export type FlightStartOn = "prompt" | "run" | "now";
/** A start body's `start_on` for a route a person picked for a session (the
 * Canvas, a tile's switch popover, the selection bar; SPEC §7.2): the server
 * starts it at once, or builds it ready for ▶ Run while Settings ›
 * Experimental "Picked routes wait for Run" is on (backend flights.PICKED).
 * Never stored: a flight's own `start_on` is one of FlightStartOn. */
export type FlightStartAs = FlightStartOn | "picked";
export const PICKED_STARTS_ON: FlightStartAs = "picked";
export type StepState = "pending" | "running" | "waiting_you" | "done" | "skipped" | "failed";
export type OnFail = "halt" | "agent" | "skip" | "you";
export type TriggerKind = "manual" | "ticket" | "pr" | "issue" | "schedule" | "main_push" | "main_red" | "hook";
/** The triggers that watch a repository's default branch (`trigger.repo`). */
export const MAIN_TRIGGERS: readonly TriggerKind[] = ["main_push", "main_red"];
export type SubjectKind = "ticket" | "pr" | "issue" | "schedule" | "manual";

/** `template_schedule.normalize_schedule`'s shape. */
/** The person's own switches on any schedule (core/schedules.py): a
 * `precheck` command run before each SCHEDULED run (exit 0 runs it, anything
 * else skips it, in the history; Run now never runs it), and `spread` — start
 * up to 5 minutes after the slot, by a stable offset. Agents can't set a
 * precheck (the MCP refuses); only this editor writes one. */
export interface ScheduleExtras {
  precheck?: { command: string; timeout_s?: number };
  spread?: boolean;
  /** "Skip when usage is over" (Run now ▾): a scheduled run whose account is
   * at this percent of its 5-hour window, or at its limit, is skipped. Absent
   * = off (a 0.24 schedule). */
  usage_skip?: number;
}

export type FlightSchedule = (
  | { at: string; days: "daily" | "weekdays" }
  | { cron: string }
  | { once: string }
) &
  ScheduleExtras;

export interface FlightStep {
  id: string;
  kind: string;
  title: string;
  config: Record<string, unknown>;
  on_fail: OnFail;
  /** A halt point: the flight stops when it reaches this stop, before doing
   * it (docs/flights.md "Halt points"). The server leaves it out when false. */
  halt?: boolean;
  /** Round 11: consecutive steps sharing `group.id` are ONE stop on the board
   * (a compound box named `group.name`); the driver still flies them one by
   * one. `plan_id` is the saved stop they came from, "" for a group made by
   * hand. Omitted when the step is on its own. */
  group?: StepGroup;
  /** Round 15: a condition (`diff touches frontend/**`, `weekday and files
   * > 3` — docs/flights.md "`when`: a condition on every stop"); a pending
   * stop whose `when` is false is skipped, never run. Omitted when it has
   * none. */
  when?: string;
  /** Round 18: where the Sky draws this stop, chain-local plane px (relative
   * to the chain's origin); omitted = auto-placed. Layout only. */
  pos?: { x: number; y: number };
  /** Round 20: consecutive steps sharing `parallel.id` (`p_<hex>`) are ONE
   * parallel group — they fly side by side and the flight goes on once every
   * one is through (docs/flights-r20-parallel.md). Omitted on a step of its
   * own; only `parallel_safe` kinds carry it. */
  parallel?: StepParallel;
}

export interface StepParallel {
  id: string;
}

/** Round 20: the parallel group of step `i` as `[lo, hi)` (hi exclusive);
 * `[i, i + 1]` for a step of its own. Groups are RUNS of consecutive steps
 * sharing `parallel.id` — the server's rule (a run of one is no group). */
export function parallelSpan(steps: readonly Pick<FlightStep, "parallel">[], i: number): [number, number] {
  const pid = steps[i]?.parallel?.id || "";
  if (!pid) return [i, i + 1];
  let lo = i;
  let hi = i + 1;
  while (lo > 0 && steps[lo - 1]?.parallel?.id === pid) lo--;
  while (hi < steps.length && steps[hi]?.parallel?.id === pid) hi++;
  return [lo, hi];
}

/** Kinds the server never lets run side by side (backend `NOT_PARALLEL`,
 * plus Judge, which types to the agent) — the fallback when the kinds list
 * (its `parallel_safe`) is not at hand. */
export const PARALLEL_UNSAFE: ReadonlySet<string> = new Set(["agent", "ship", "reviews", "verify", "split", "join", "land", "sync", "loop", "judge"]);

/** May a step of `kind` sit in a parallel group? The kinds list's
 * `parallel_safe` when it says, else `PARALLEL_UNSAFE`. */
export function isParallelSafe(kind: string, kinds?: readonly Pick<StepKindDef, "kind" | "parallel_safe">[] | null): boolean {
  const def = kinds?.find((k) => k.kind === kind);
  if (def && typeof def.parallel_safe === "boolean") return def.parallel_safe;
  return !PARALLEL_UNSAFE.has(kind);
}

/** Every parallel group of `steps` (two members or more), in order. */
export function parallelGroups(steps: readonly Pick<FlightStep, "parallel">[]): { id: string; lo: number; hi: number }[] {
  const out: { id: string; lo: number; hi: number }[] = [];
  for (let i = 0; i < steps.length; ) {
    const [lo, hi] = parallelSpan(steps, i);
    if (hi - lo > 1) out.push({ id: steps[i].parallel!.id, lo, hi });
    i = hi;
  }
  return out;
}

export interface StepGroup {
  id: string;
  name: string;
  plan_id: string;
}

export interface FlightTrigger {
  kind: TriggerKind;
  schedule: FlightSchedule | null;
  paused: boolean;
  /** Round 15: the repository a `main_push` / `main_red` trigger watches
   * (an absolute path; the server refuses a main_* trigger without one). */
  repo?: string;
  /** No re-fire inside this many minutes (server default 60). */
  quiet_minutes?: number;
  /** A `hook` trigger's token (32 hex), minted by the server on save: the
   * URL is `<origin>/api/hooks/flyway/<token>` (`hookUrl`). */
  token?: string;
}

export interface FlightPlan {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  trigger: FlightTrigger;
  session: { repo_path: string; program: string; model: string; in_place: boolean };
  steps: FlightStep[];
  /** In the route picker (SPEC §7.3), at its place `order` (1–9) among the
   * starred routes. Absent from an older server. */
  starred?: boolean;
  order?: number;
  /** GET /api/flights/plans: when it will need you, one sentence ("asks you
   * once, at green CI"; backend flights.needs_you_sentence). */
  needs_you?: string;
  /** One of the four built-in routes a lane carries out (Commit · Push ·
   * Open a PR · Merge when green, backend lanes.ROUTE_OF_LANE): its lane.
   * Starting it on a session arms that lane (SPEC §7.3, OD-24). */
  lane?: "commit" | "push" | "pr" | "merge";
  updated: number;
}

export interface StepRunState {
  state: StepState;
  since: number;
  note: string;
  detail: Record<string, unknown>;
  rounds: number;
  /** Every start of the stop this visit, and why each one after the first
   * happened, oldest first (backend flights.py `note_repeat`). Absent from
   * an older server. */
  starts?: number;
  repeats?: StepRepeat[];
}

/** Why a stop was started again: its start number, when, the reason. */
export interface StepRepeat {
  run: number;
  at: number;
  why: string;
}

/** A stop's `repeats`, read defensively (an older server sends none). */
export function repeatsOf(rec: Pick<StepRunState, "repeats"> | null | undefined): StepRepeat[] {
  const raw = rec?.repeats;
  if (!Array.isArray(raw)) return [];
  return raw.filter((r) => r && typeof r === "object" && String(r.why ?? "").trim()).map((r) => ({ run: Number(r.run) || 2, at: Number(r.at) || 0, why: String(r.why).trim() }));
}

/** "Run 2: after the agent's fix (round 1): the security review has 1
 * finding" — one line per repeat, for a stop's status. */
export function repeatLines(rec: Pick<StepRunState, "repeats"> | null | undefined): string[] {
  return repeatsOf(rec).map((r) => "Run " + r.run + ": " + r.why);
}

export interface FlightSubject {
  kind: SubjectKind;
  source: string;
  id: string;
  title: string;
  url: string;
}

export interface FlightHistoryEntry {
  at: number;
  step: string;
  event:
    | "started" | "done" | "failed" | "skipped" | "you" | "halted" | "paused" | "resumed" | "jumped"
    | "added" | "edited" | "removed" | "moved" | "halted_at" | "attached" | "looped" | "took_off"
    /** Informational, its words in `note` ("posted the results to PR #12"). */
    | "noted";
  note: string;
  /** Round 19: on `took_off` — what took a ready chain off. */
  by?: "run" | "prompt";
}

export interface Flight {
  /** Round 18: started by another chain's Handoff stop. */
  triggered_by?: { flight: string; step: string; session: string };
  /** A FREE chain (2026-11-02): run with no session, in the folder
   * `repo_root` — like an n8n workflow, nothing is started for it. When a run
   * ends it goes back on the ground (`last_run` says how it went). */
  free?: boolean;
  last_run?: { state: "done" | "cancelled"; reason: string; at: number };
  /** A grounded chain that EDITS an intake source's default stops (the Sky's
   * intake lane, 2026-11-02): never run; Save as default writes its steps as
   * that source's own saved stop (`PUT /api/flights/intake-default`). */
  edits_default?: IntakeSourceRef;
  id: string;
  plan_id: string;
  plan_name: string;
  steps: FlightStep[];
  subject: FlightSubject;
  session: string;
  repo_root: string;
  branch: string;
  state: FlightState;
  cursor: number;
  step_states: Record<string, StepRunState>;
  reason: string;
  history: FlightHistoryEntry[];
  started: number;
  updated: number;
  finished: number;
  by: string;
  boot?: string;
  owner?: string;
  owner_at?: number;
  /** Round 19: how it takes off ("now" for everything started at once). */
  start_on?: FlightStartOn;
  /** Round 19: when it became `ready` (0 when it never was). */
  ready_since?: number;
  /** The stops that may send work back to the agent, by step id — the
   * server's `returns_of` (docs/vision/fixwire.md): each draws a return wire
   * with its case on it. Only on flights the API sends. */
  returns?: Record<string, FlightReturn>;
  /** Checks Verify stops with "Carry on, ask me at the end" left for the
   * person (lib/stopAsks), only while something is owed. */
  owed?: OwedEntry[];
  /** The stop the route added at its end to ask for them ("" = none). */
  owed_perch?: string;
  /** Every "Your checks" stop the route added itself (not one of its own
   * stops: Fly again leaves them out). */
  owed_added?: string[];
  /** "2 checks owed to you at the end", while the route is in the air. */
  owed_note?: string;
}

/** Where a stop's failure goes back to and why (the server's `returns_of`):
 * `to` an Agent stop's id or `"agent"` (the session's agent tile), `case`
 * the words on its wire ("if pre-commit fails"), `of` the most rounds
 * (null: no cap), `kinds` the lane fix kinds a Ship stop covers. */
export interface FlightReturn {
  to: string;
  case: string;
  of: number | null;
  kinds?: string[];
}

/** A stop's fix (`step_states[id].detail.fix`): the agent is fixing what the
 * stop found (`active`), round `round` of `of`; once over it stays with
 * `outcome` "fixed" / "halted". */
export interface StepFix {
  active: boolean;
  round: number;
  rounds?: number;
  of: number | null;
  reason: string;
  since: number;
  to: string;
  kind?: string;
  outcome?: "fixed" | "halted";
}

export type FieldType = "text" | "textarea" | "int" | "bool" | "select" | "duration";

export interface StepKindField {
  name: string;
  type: FieldType;
  label: string;
  /** select only. The contract leaves the item shape open: a plain value, or
   * a value with its own label — `fieldOptions` reads both. */
  options?: Array<string | { value: string; label?: string }>;
  /** select only: the server's words for each value (value → label); a
   * label here wins over `options`' own. */
  option_labels?: Record<string, string>;
  default?: unknown;
  placeholder?: string;
  /** Round 16: a select whose options the UI fills from the line —
   * `"stops_before"`: every stop before this one (`stopsBefore`); the
   * server's `options` stay empty. */
  dynamic?: "stops_before" | "chains" | "sessions";
}

/** One entry of `GET /api/flights/kinds` — what the stop palette and the stop
 * forms are generated from. */
export interface StepKindDef {
  kind: string;
  label: string;
  actor: StepActor;
  summary: string;
  fields: StepKindField[];
  default_title: string;
  /** What the stop touches outside the worktree (docs/flights.md "Round 15"):
   * `remote` (the shared remote), `irreversible` (Ctrl+Z cannot undo it),
   * `spends` (money outside the agent's own usage). Older servers omit it. */
  risk?: string[];
  /** The palette's grouping: work | ship | outside | people. Older servers omit it. */
  family?: string;
  /** What a new step of this kind does on failure when the plan says nothing. */
  default_on_fail?: string;
  /** Round 20: may a step of this kind sit in a parallel group (it neither
   * types to the agent nor uses the worktree's lanes)? Older servers omit it
   * — treat that as false. */
  parallel_safe?: boolean;
  /** Whether a step of this kind can fail (so whether its "If it fails"
   * means anything): false for a Wait for me and a Wait. Older servers and
   * peers omit it — lib/stopEditing `canFail` falls back to its own list. */
  can_fail?: boolean;
  /** Whether a step of this kind waits for the route's session (the agent,
   * Ship, CI checks…): with that session closed, Retry only waits for it —
   * Run again reopens it. Older servers omit it: read as true (`retryWorksGone`). */
  needs_session?: boolean;
}

/** The session row's `flight` field (`/api/instances`): all the pane strip
 * and the rail read. */
export interface FlightRow {
  id: string;
  plan_name: string;
  cursor: number;
  total: number;
  state: FlightState;
  /** `ask` "unread" with `said`: the stop finished but its result could not
   * be read (lib/stopAsks); `note` the stop's sentence. Optional: an older
   * server sends none of the three. */
  step: { id: string; kind: string; title: string; state: StepState; actor: StepActor; note?: string; ask?: string; said?: string; gap?: StepGap };
  /** Checks owed to the person at the end, grouped by Verify stop, and
   * their line — only while something is owed (lib/stopAsks). */
  owed?: OwedGroup[];
  owed_note?: string;
  /** Why it halted, in the server's words ("" none). */
  reason?: string;
  /** Who started it: user, schedule, main_push, main_red, hook, intake,
   * agent:<x> (docs/flights.md). Optional: an older server doesn't send it. */
  by?: string;
  /** A run that started by itself and didn't succeed: the reason, the fix
   * and what Retry does (lib/unattended), else null. */
  failure?: RunFailure | null;
}

// --- Reading a flight --------------------------------------------------------

/** The flight is still in the air (the Board's *In flight* / *Needs you*). */
export function isLive(f: Pick<Flight, "state">): boolean {
  return f.state === "running" || f.state === "waiting_you" || f.state === "paused" || f.state === "halted";
}

/** Round 19: a flight a session's line draws — one in the air (`isLive`), or
 * one built and waiting for ▶ Run or the session's next prompt (`ready`). */
export function isShown(f: Pick<Flight, "state">): boolean {
  return isLive(f) || f.state === "ready";
}

/** The flight drives its session's ship ladder right now: running, parked on
 * you, or paused. The pane hides its guided next-step button and its ⏩
 * fast-track toggle meanwhile (a toggle mid-flight would fight the flight);
 * once it is halted, done or cancelled both come back. */
export function flightDrives(f: Pick<Flight, "state"> | null | undefined): boolean {
  return !!f && (f.state === "running" || f.state === "waiting_you" || f.state === "paused");
}

/** "Perch: <stop>" — once: a title that already says "Perch:" (or the old
 * "You:") is read without it, so it never doubles. */
export function perchLabel(title: string | null | undefined): string {
  const t = String(title || "")
    .trim()
    .replace(/^(you|perch|wait for me):\s*/i, "");
  return t ? "Wait for me: " + t : "Wait for me";
}

/** A flight perched on you, as every surface says it: "Your step: <stop>"
 * (lib/stateWords — the phone says the same). */
export function perchedOnYou(stepTitle: string | null | undefined): string {
  const t = String(stepTitle || "")
    .trim()
    .replace(/^(you|perch|wait for me|your step|your turn|asks you|needs you):\s*/i, "");
  return STATE_WORDS.your_step.label + (t ? ": " + t : "");
}

/** A step's chip glyph, a name of the icon set: done the check · current
 * the dot · pending the open ring · failed the failed triangle · skipped the
 * chevron past it. */
export function stepGlyph(state: StepState): IconName {
  switch (state) {
    case "done":
      return "check";
    case "running":
    case "waiting_you":
      return "dot";
    case "failed":
      return "st-failed";
    case "skipped":
      return "chev-r";
    default:
      return "st-idle";
  }
}

/** A step's state in a flight. A step the driver has no record of reads from
 * the cursor: behind it is done, at it is running, after it pending. */
export function stepStateOf(f: Pick<Flight, "cursor" | "step_states" | "state">, step: FlightStep, index: number): StepState {
  const rec = f.step_states?.[step.id]?.state;
  if (rec) return rec;
  if (index < f.cursor) return "done";
  if (index === f.cursor && isLive(f)) return f.state === "waiting_you" ? "waiting_you" : f.state === "paused" ? "pending" : "running";
  return "pending";
}

export interface FlightProgress {
  /** Steps finished (done or skipped). */
  done: number;
  total: number;
  /** The step at the cursor, null once the flight has run past its end. */
  current: FlightStep | null;
  /** Its run record (null when the driver has none yet). */
  currentState: StepRunState | null;
  /** Each step's state, in plan order. */
  states: StepState[];
}

export function flightProgress(f: Flight): FlightProgress {
  const states = f.steps.map((s, i) => stepStateOf(f, s, i));
  const current = f.steps[f.cursor] || null;
  return {
    done: states.filter((s) => s === "done" || s === "skipped").length,
    total: f.steps.length,
    current,
    currentState: current ? f.step_states?.[current.id] || null : null,
    states,
  };
}

/** Who acts on a step: the registry's word when we have it, else the kind's
 * own (a `you` stop — a perch — is the only *you* kind; `verify` is a robot that can
 * park on you, which its state says). */
export function stepActor(step: Pick<FlightStep, "kind">, kinds?: readonly StepKindDef[] | null): StepActor {
  const def = kinds?.find((k) => k.kind === step.kind);
  if (def) return def.actor;
  return step.kind === "you" ? "you" : "robot";
}

/** How long the current step has been current — "4m", "2h" (the app's one
 * relative-time formatter, bare) — or "" when unknown. */
export function currentElapsed(f: Flight, now = Date.now()): string {
  const cur = f.steps[f.cursor];
  const since = cur ? Number(f.step_states?.[cur.id]?.since) || 0 : 0;
  return since > 0 ? relTime(since, { now: now / 1000, suffix: "" }) : "";
}

/** Where a strip is, in words: "Step 3 of 6" (the strip's state says when
 * the stop it is on failed); a one-stop route has no position. The row of dots it once
 * drew read as a cipher (tileStripParts says the same). From a row (no
 * per-step records) the cursor decides. */
export function stripDots(f: Flight | FlightRow): string {
  const total = "steps" in f ? f.steps.length : Math.max(0, Number(f.total) || 0);
  if (total <= 1) return "";
  const n = Math.min(Math.max(1, (Number(f.cursor) || 0) + 1), total);
  return "Step " + n + " of " + total;
}

/** Why a route halted, without the stop's own name in front — the words
 * the Sky's halted stop shows under its name (flights/SkyChain `stopWhy`):
 * "CI checks failed: 2 of 14 red" at "CI checks" says "Failed: 2 of 14 red".
 * The rail chip's tooltip, the Sky's Needs you card and the pane strip's
 * line (`stripLabel`) read it too. */
export function haltedWhy(stopTitle: string | null | undefined, reason: string | null | undefined): string {
  const r = String(reason || "").trim();
  const t = String(stopTitle || "").trim();
  if (t && r.toLowerCase().startsWith(t.toLowerCase() + " ")) {
    const rest = r.slice(t.length).trim();
    return rest ? rest[0].toUpperCase() + rest.slice(1) : r;
  }
  return r;
}

const short = (s: string, n = 48) => {
  const t = s.replace(/\s+/g, " ").trim();
  return t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t;
};

/** What a route parked on you waits for, in a few words: a failure handed
 * to you ("Failed: …"), else what its stop asks (its text, or the server's
 * note); "" when that only repeats the stop's name. */
function waitsFor(f: Flight | FlightRow, title: string, max = 48): string {
  let what = "";
  if ("steps" in f) {
    const cur = f.steps[f.cursor];
    const ss = cur ? f.step_states?.[cur.id] : undefined;
    const failed = String(ss?.detail?.failed_reason ?? "").trim();
    what = failed ? "Failed: " + failed : youText(f);
  } else what = String((f as { reason?: unknown }).reason ?? "");
  what = max > 0 ? short(haltedWhy(title, what), max) : haltedWhy(title, what).replace(/\s+/g, " ").trim();
  return what.toLowerCase() === title.trim().toLowerCase() ? "" : what;
}

/** The pane strip's line in parts, so a narrow pane cuts the right things:
 * `plan` (shrinks first, down to nothing), `dots` (never cut mid-way: the
 * strip drops them whole), `state` ("Your step" / "Halted", lib/stateWords —
 * never cut),
 * `what` — why it is parked, in full (it shrinks next; the tooltip has it
 * whole) — and `stop` ("Approve the merge (5m)" — never cut). A route not
 * parked: everything in `plan`, the other parts "". `whole` is the line
 * joined. `stripLabel` is the same line in one string, `what` shortened. */
export interface StripParts {
  plan: string;
  dots: string;
  state: string;
  what: string;
  stop: string;
  whole: string;
}
export function stripParts(f: Flight | FlightRow, now = Date.now()): StripParts {
  const title = "steps" in f ? f.steps[f.cursor]?.title || "" : f.step?.title || "";
  const parked = f.state === "halted" || f.state === "waiting_you";
  if (!parked) {
    const line = stripLabel(f, now);
    return { plan: line, dots: "", state: "", what: "", stop: "", whole: line };
  }
  const elapsed = "steps" in f ? currentElapsed(f, now) : "";
  const what =
    f.state === "halted"
      ? haltedWhy(title, String((f as { reason?: unknown }).reason ?? "")).replace(/\s+/g, " ").trim()
      : waitsFor(f, title, 0);
  const out = {
    plan: f.plan_name || "",
    dots: stripDots(f),
    state: f.state === "halted" ? STATE_WORDS.halted.label : STATE_WORDS.your_step.label,
    what,
    stop: title + (elapsed ? " (" + elapsed + ")" : ""),
  };
  return { ...out, whole: [out.plan, out.dots, out.state, out.what, out.stop].filter((x) => x.trim()).join(" · ") };
}

/** The pane strip's line: `Ticket to merge · ●●●○○○ · Reviews settle (4m)`
 * (the strip draws the bird glyph before it), led by why it is parked:
 * `Halted · <what failed> · CI checks`, `Your step · <what> · Approve`,
 * `Paused · Push`. A full flight carries the step's `since`; a session row
 * does not, so its line has no elapsed. */
export function stripLabel(f: Flight | FlightRow, now = Date.now()): string {
  const title = "steps" in f ? f.steps[f.cursor]?.title || "" : f.step?.title || "";
  const elapsed = "steps" in f ? currentElapsed(f, now) : "";
  let lead = "";
  if (f.state === "paused") lead = STATE_WORDS.paused.label + " · ";
  else if (f.state === "halted") {
    const why = short(haltedWhy(title, String((f as { reason?: unknown }).reason ?? "")));
    lead = STATE_WORDS.halted.label + " · " + (why ? why + " · " : "");
  } else if (f.state === "waiting_you") {
    const what = waitsFor(f, title);
    lead = STATE_WORDS.your_step.label + " · " + (what ? what + " · " : "");
  }
  const tail = f.state === "done" ? "Finished" : f.state === "cancelled" ? "Cancelled" : lead + title + (elapsed ? " (" + elapsed + ")" : "");
  return [f.plan_name, stripDots(f), tail].filter((x) => x.trim()).join(" · ");
}

/** The row's flight is parked on you — a Wait for me stop, or any other
 * stop waiting on the person (a Review out of fix rounds, a Verify sign-off,
 * a failure handed to you): what the rail, the Route tab's badge, the bell
 * and the pane strip key off. Whatever the stop's kind or actor. */
export function rowWaitsOnYou(row: FlightRow | null | undefined): boolean {
  return !!row && row.state === "waiting_you";
}

/** The checklist items of a perch (`config.items`): a list, or the editor's
 * text with one item per line (the server stores a list either way). */
export function youItems(step: Pick<FlightStep, "config"> | null | undefined): string[] {
  const raw = step?.config?.items;
  const list = Array.isArray(raw) ? raw : typeof raw === "string" ? raw.split("\n") : [];
  return list.map((x) => String(x).trim()).filter(Boolean);
}

/** What a *you* step asks (`config.text`), or the parked step's note. */
export function youText(f: Flight): string {
  const cur = f.steps[f.cursor];
  const text = String(cur?.config?.text ?? "").trim();
  return text || (cur ? f.step_states?.[cur.id]?.note || "" : "") || f.reason || "";
}

// --- Waiting to fly ----------------------------------------------------------

export type WaitingKind = "tickets" | "prs" | "issues";

/** The Board's sub-heading and every row's badge for each kind — a row always
 * says whether it is a ticket, a pull request or an issue. */
export const WAITING_KIND_HEAD: Record<WaitingKind, string> = { tickets: "Tickets", prs: "Pull requests", issues: "Issues" };
export const WAITING_KIND_BADGE: Record<WaitingKind, string> = { tickets: "Ticket", prs: "PR", issues: "Issue" };

/** Whether an item of this kind starts by itself (the Board's chip and the
 * badge). Read from the one status call the Auto-start tab reads: tickets go
 * when the engine runs, PR comments and issues on their own switches (a switch
 * that runs on another of your devices still starts them). */
export function waitingAuto(
  kind: WaitingKind,
  status: { available?: boolean; running?: boolean; desired?: boolean; pr_enabled?: boolean; issues_enabled?: boolean } | null | undefined
): boolean {
  if (!status) return false;
  if (kind === "tickets") return !!status.available && !!(status.desired ?? status.running);
  if (kind === "prs") return status.pr_enabled === true;
  return status.issues_enabled === true;
}

/** A built-in route seeded on a timer as an example (Nightly chores): still
 * switched off and with no folder, so the person never made it theirs.
 * It is offered as an example, never counted or warned about as something
 * on a timer (judge 9, finding 2: a fresh install showed "Scheduled 1" and
 * an orange "needs a folder" for a schedule nobody made). Once it has a
 * folder or is switched on it is the person's, like any route; a route of
 * their own without a folder keeps its warning. */
export function isExampleRoute(f: Pick<FlightPlan, "builtin" | "trigger" | "session"> | null | undefined): boolean {
  if (!f || !f.builtin || f.trigger?.kind !== "schedule" || !f.trigger.paused) return false;
  return !(f.session?.repo_path || "").trim();
}

/** The built-in saved stop a kind's flights use when its source names none. The
 * contract has no issue built-in: an issue is worked like a ticket. */
export function builtinPlanFor(kind: WaitingKind | TriggerKind, plans?: readonly Pick<FlightPlan, "id">[] | null): string {
  const own =
    kind === "prs" || kind === "pr"
      ? "builtin:pr"
      : kind === "issues" || kind === "issue"
        ? "builtin:issue"
        : kind === "tickets" || kind === "ticket"
          ? "builtin:ticket"
          : "builtin:" + kind;
  // A kind's own built-in when the server has one (it may ship builtin:issue),
  // else the ticket plan; with no list at hand, the contract's four.
  if (plans) return plans.some((p) => p.id === own) ? own : "builtin:ticket";
  return own === "builtin:issue" ? "builtin:ticket" : own;
}

// --- The editor --------------------------------------------------------------

/** A select field's options as value/label pairs. */
export function fieldOptions(f: StepKindField): Array<{ value: string; label: string }> {
  return (f.options || []).map((o) => {
    const value = typeof o === "string" ? o : String(o.value);
    const own = typeof o === "string" ? o : String(o.label || o.value);
    return { value, label: optionLabel(f, value, own) };
  });
}

/** A select value's label: the server's `option_labels` when it names it,
 * else `fallback`. */
export function optionLabel(f: Pick<StepKindField, "option_labels"> | undefined, value: string, fallback: string): string {
  const l = f?.option_labels?.[value];
  return typeof l === "string" && l.trim() ? l : fallback;
}

/** One choice of a `dynamic: "stops_before"` select: a stop's id and title,
 * `group` the name of the group it is a sub-step of (the select lists a
 * group's sub-steps under its name). */
export interface StopChoice {
  value: string;
  label: string;
  group?: string;
}

/** A Loop's "Repeat from" choices (docs/flights.md "Round 16"): `""` first —
 * "the first stop", or "the first stop of <group>" when `step` is a sub-step
 * of a group — then every stop of `steps` before `step`, in flight order,
 * by title. A step not on the line yet (a new one) sees the whole line. */
export function stopsBefore(steps: readonly FlightStep[] | null | undefined, step: Pick<FlightStep, "id" | "group">): StopChoice[] {
  const list = steps || [];
  const at = list.findIndex((s) => s.id === step.id);
  const before = at >= 0 ? list.slice(0, at) : list.slice();
  const g = step.group?.name;
  const out: StopChoice[] = [{ value: "", label: g ? "the first stop of " + g : "the first stop" }];
  for (const s of before) {
    const c: StopChoice = { value: s.id, label: (s.title || "").trim() || s.kind };
    if (s.group?.name) c.group = s.group.name;
    out.push(c);
  }
  return out;
}

/** A new stop of a kind: its default title and every field's default. The id
 * is local until saved (the server keeps or reassigns it). */
/** What a stop chip on the sky's shelf carries while dragged (its
 * `dataTransfer`, the stop kind, e.g. "ship"): dropped on a line it is tacked
 * on there — at the gap it lands in, else at the end. */
export const STOP_MIME = "application/x-mindflock-stop";

export function newStep(def: StepKindDef, taken: readonly string[], set?: Record<string, unknown>): FlightStep {
  const config: Record<string, unknown> = {};
  for (const f of def.fields) if (f.default !== undefined) config[f.name] = f.default;
  if (set) Object.assign(config, set);
  let n = taken.length + 1;
  while (taken.includes("s" + n)) n++;
  const title = def.default_title || def.label;
  return { id: "s" + n, kind: def.kind, title: def.kind === "ship" && set?.lane ? shipTitle(set.lane, title) : title, config, on_fail: defaultOnFail(def) };
}

/** A Push stop's name for each place it carries the work to (the server's
 * `_LANE_LABEL`, backend/web/core/flights.py). */
export const SHIP_LANE_TITLES: Readonly<Record<string, string>> = { commit: "Commit", push: "Push", pr: "Open PR", merge: "Merge when green" };

/** The name a Push stop gets for its lane ("pr" → "Open PR"); `fallback`
 * for a lane it doesn't know. */
export function shipTitle(lane: unknown, fallback = "Push"): string {
  return SHIP_LANE_TITLES[String(lane || "push")] || fallback;
}

/** A change to a stop's settings, with its name following what a Push stop
 * carries the work to: while the name is still one of the four lane names
 * (it was never renamed), "Carries the work to: Open PR" names it Open PR.
 * A name the person gave stays (judge 7 newcomer 8). The server keeps the
 * same rule for every other client (flights.py `_step`). */
export function withConfig(step: Pick<FlightStep, "kind" | "title">, config: Record<string, unknown>): Partial<FlightStep> {
  if (step.kind !== "ship") return { config };
  const named = (step.title || "").trim();
  const auto = !named || Object.values(SHIP_LANE_TITLES).includes(named);
  const title = shipTitle(config.lane, named || "Push");
  return auto && title !== named ? { config, title } : { config };
}

/** What a stop of this kind does on failure when it says nothing: the kind's
 * `default_on_fail` (round 15), "halt" from an older server or an unknown word. */
export function defaultOnFail(def: Pick<StepKindDef, "default_on_fail"> | null | undefined): OnFail {
  const v = def?.default_on_fail;
  return v && Object.prototype.hasOwnProperty.call(ON_FAIL_LABEL, v) ? (v as OnFail) : "halt";
}

/** Move a stop from one index to another (drag and ← →). */
export function moveStep<T>(steps: readonly T[], from: number, to: number): T[] {
  if (from === to || from < 0 || from >= steps.length) return steps.slice();
  const out = steps.slice();
  const [it] = out.splice(from, 1);
  out.splice(Math.max(0, Math.min(out.length, to)), 0, it);
  return out;
}

/** The stop at `index` made a halt point, or no longer one (the flyway
 * editor's ⏸ Halt here / Carry on past here; saved with the flyway). */
export function toggleHalt(steps: readonly FlightStep[], index: number): FlightStep[] {
  const src = steps[index];
  if (!src) return steps.slice();
  const out = steps.slice();
  const { halt, ...rest } = src;
  out[index] = halt ? rest : { ...rest, halt: true };
  return out;
}

/** A copy of a stop, placed right after it, under a fresh id. */
export function duplicateStep(steps: readonly FlightStep[], index: number): FlightStep[] {
  const src = steps[index];
  if (!src) return steps.slice();
  const taken = steps.map((s) => s.id);
  let n = steps.length + 1;
  while (taken.includes("s" + n)) n++;
  const copy: FlightStep = { ...src, id: "s" + n, config: { ...src.config } };
  const out = steps.slice();
  out.splice(index + 1, 0, copy);
  return out;
}

/** Flyways compare by what Save would send (the server's `updated` aside). */
export function planDirty(a: FlightPlan | null, b: FlightPlan | null): boolean {
  if (!a || !b) return a !== b;
  const strip = (p: FlightPlan) => JSON.stringify({ ...p, updated: 0 });
  return strip(a) !== strip(b);
}

/** A blank manual saved stop (the shelf's "New stops"). */
export function blankPlan(): FlightPlan {
  return {
    id: "",
    name: "New route",
    description: "",
    builtin: false,
    trigger: { kind: "manual", schedule: null, paused: false },
    session: { repo_path: "", program: "", model: "", in_place: false },
    steps: [],
    updated: 0,
  };
}

/** A flyway from a line's stops ("Save as flyway" on a live line, a card
 * seeded from one): only what a stop IS — kind, title, config, on_fail, when —
 * never what a run did to it (step_states live beside the steps; a config key
 * with a leading `_` is the driver's, not the stop's), and re-numbered s1..sN
 * so the server sees a fresh flyway. A manual trigger unless one is given. */
export function planFromSteps(
  name: string,
  steps: readonly FlightStep[],
  trigger?: FlightPlan["trigger"]
): Omit<FlightPlan, "id" | "updated"> {
  return {
    name: name.trim() || "New route",
    description: "",
    builtin: false,
    trigger: trigger ? { ...trigger } : { kind: "manual", schedule: null, paused: false },
    session: { repo_path: "", program: "", model: "", in_place: false },
    steps: steps.map((s, i) => {
      const config: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(s.config || {})) {
        if (k.startsWith("_") || v === undefined) continue;
        config[k] = Array.isArray(v) ? v.slice() : v && typeof v === "object" ? JSON.parse(JSON.stringify(v)) : v;
      }
      const out: FlightStep = { id: "s" + (i + 1), kind: s.kind, title: s.title, config, on_fail: s.on_fail || "halt" };
      if (s.when?.trim()) out.when = s.when.trim();
      return out;
    }),
  };
}

/** The trigger chips' words. */
export const TRIGGER_LABEL: Record<TriggerKind, string> = {
  manual: "By hand",
  ticket: "Ticket",
  pr: "Pull request",
  issue: "Issue",
  schedule: "Schedule",
  main_push: "When main moves",
  main_red: "When main is red",
  hook: "When a hook fires",
};

/** The "When … starts" dialog asks one question first — by hand, on a
 * schedule, or when something happens — and only the third has a second one
 * (which thing). Eight kinds on one segmented control wrapped onto two ragged
 * rows and read as a wall (the owner: "looks bad"). */
export type TriggerGroup = "manual" | "schedule" | "event";

export const TRIGGER_GROUPS: ReadonlyArray<{ v: TriggerGroup; label: string }> = [
  { v: "manual", label: "By hand" },
  { v: "schedule", label: "On a schedule" },
  { v: "event", label: "When something happens" },
];

/** The kinds under "When something happens", in the order they are offered. */
export const EVENT_TRIGGERS: readonly TriggerKind[] = ["ticket", "pr", "issue", "main_push", "main_red", "hook"];

/** Their chips under "When something happens" (TRIGGER_LABEL stays the word a
 * card's "Starts:" says). */
export const EVENT_LABEL: Record<Exclude<TriggerKind, "manual" | "schedule">, string> = {
  ticket: "A ticket",
  pr: "A pull request",
  issue: "An issue",
  main_push: "Main moves",
  main_red: "Main is red",
  hook: "A hook fires",
};

/** Under Starts until "When something happens" is picked (its chips then
 * take the line's place): what that option holds, so nobody has to open it
 * to find a ticket or a red CI run (routes sweep: the muted line beat the
 * bare label in every group; renaming it "On an event" lost with
 * non-programmers). */
// Judge 2 (words read twice): shown under By hand, the bare list read as
// By hand's own; it says which option it describes.
export const EVENT_GROUP_HINT = "When something happens: a new ticket, pull request or issue, main changing or going red, or a hook.";

/** One line under the chosen kind: what actually starts it. */
export const TRIGGER_HINT: Record<TriggerKind, string> = {
  manual: "Nothing starts it by itself: you run it from Stops, or on a session's route.",
  schedule: "",
  ticket: "Incoming starts it for a new ticket, when that ticket's source takes this route.",
  pr: "Incoming starts it for a pull request, when that repository's PR source takes this route.",
  issue: "Incoming starts it for a new issue, when that repository's issue source takes this route.",
  main_push: "Its default branch (origin/HEAD, else main) is fetched every minute; a new tip starts it.",
  main_red: "The CI checks of its default branch's tip, once per commit; red starts it.",
  hook: "POST anything here — Grafana, Slack, CI; a JSON title or text (else the first 80 characters) names the run.",
};

export function triggerGroup(kind: TriggerKind): TriggerGroup {
  return kind === "manual" ? "manual" : kind === "schedule" ? "schedule" : "event";
}

/** The kind a group pick lands on: the kind itself for By hand / On a
 * schedule; under "When something happens" the event already chosen, else
 * the first one (a ticket). */
export function kindOfGroup(group: TriggerGroup, current: TriggerKind): TriggerKind {
  if (group === "manual") return "manual";
  if (group === "schedule") return "schedule";
  return EVENT_TRIGGERS.includes(current) ? current : EVENT_TRIGGERS[0];
}

/** Whether a kind has an on/off of its own (a schedule or a watcher can be
 * paused; By hand and the Incoming-work kinds can't). */
export function triggerPausable(kind: TriggerKind): boolean {
  return kind === "schedule" || kind === "hook" || MAIN_TRIGGERS.includes(kind);
}

/** The triggers that start their own session (the rest attach to an intake's). */
export function triggerMakesSession(kind: TriggerKind): boolean {
  return kind === "manual" || kind === "schedule" || kind === "hook" || MAIN_TRIGGERS.includes(kind);
}

/** The address an outside system POSTs to fire a `hook` trigger: "" until
 * the plan is saved (the server mints the token then). `origin` defaults to
 * this page's. */
export function hookUrl(trigger: Pick<FlightTrigger, "token">, origin?: string): string {
  const token = trigger.token || "";
  if (!token) return "";
  const base = origin ?? (typeof window !== "undefined" && window.location ? window.location.origin : "");
  return base + "/api/hooks/flyway/" + token;
}

/** The `on_fail` chips' words. */
export const ON_FAIL_LABEL: Record<OnFail, string> = {
  halt: "Halt",
  agent: "Let the agent fix it",
  skip: "Skip",
  you: "Ask me",
};

// --- The old Flights addresses ---------------------------------------------

/** Where an old Flights address lands now that the dialog is retired: the
 * Sky (on a session: `focus`), the Sky with the flyway shelf open (and one
 * flyway's card: `plan`), or one of the flat dialogs with its own deep link. */
export type LegacyFlightsRoute =
  | { to: "sky"; focus: string; behaviors?: BehaviorsTarget }
  | { to: "flyways"; plan: string }
  | { to: "intake" | "verify" | "schedule"; target: string | null };

/** A `#flights[/<tab>[/<rest>]]` target (or an `openDialogFor("flights", …)`
 * from an old caller), routed:
 *
 *   ""  sky[/<title>]  board        → the Sky (on that session)
 *   flyways[/<id>]  plans[/<id>]    → the Sky, shelf open (that flyway's card)
 *   sources[/<x>]                   → Intake (x = its tab / source)
 *   checklists[/<branch>]           → the Sky's behaviors (`behaviors`: that
 *                                     branch's, else the Behaviors board) —
 *                                     `#behaviors`, through openBehaviors
 *   schedule[/<x>]                  → Schedule (x = its own deep link)
 *
 * Anything else is the Sky. */
export function legacyFlightsRoute(target: string | null | undefined): LegacyFlightsRoute {
  const raw = String(target || "").trim();
  const cut = raw.indexOf("/");
  const word = cut < 0 ? raw : raw.slice(0, cut);
  const rest = cut < 0 ? "" : raw.slice(cut + 1);
  if (word === "flyways" || word === "plans") return { to: "flyways", plan: rest };
  if (word === "sources") return { to: "intake", target: rest || null };
  if (word === "checklists") return { to: "sky", focus: "", behaviors: rest ? { branch: rest } : { board: true } };
  if (word === "schedule") return { to: "schedule", target: rest || null };
  return { to: "sky", focus: word === "sky" ? rest : "" };
}

// --- The trigger's schedule, as Schedule's own editor reads it ----------------

/** The days / time / date / cron fields `ScheduleWhen` edits. */
export interface WhenForm {
  days: "daily" | "weekdays" | "once" | "cron";
  at: string;
  date: string;
  cron: string;
  seeded: string;
  /** The precheck command ("" = none) and its stored timeout (0 = default). */
  precheck: string;
  precheckTimeout: number;
  spread: boolean;
  /** "Skip when usage is over", in percent; absent or 0 = off. No field edits
   * it (Run now ▾ does): it rides along so a save keeps it. */
  usageSkip?: number;
}

/** A form's precheck / spread fields, seeded from a stored schedule. */
export function extrasFormOf(s: ScheduleExtras | null | undefined): Pick<WhenForm, "precheck" | "precheckTimeout" | "spread" | "usageSkip"> {
  const usageSkip = Number(s?.usage_skip) || 0;
  return {
    precheck: s?.precheck?.command || "",
    precheckTimeout: Number(s?.precheck?.timeout_s) || 0,
    spread: s?.spread === true,
    ...(usageSkip > 0 ? { usageSkip } : {}),
  };
}

/** The extras a form saves (only what is set: an unset one stays absent). */
export function extrasOf(f: Pick<WhenForm, "days" | "precheck" | "precheckTimeout" | "spread" | "usageSkip">): ScheduleExtras {
  const out: ScheduleExtras = {};
  const command = f.precheck.trim();
  if (command) out.precheck = f.precheckTimeout ? { command, timeout_s: f.precheckTimeout } : { command };
  if (f.spread && f.days !== "once") out.spread = true;
  if (f.usageSkip && f.usageSkip > 0) out.usage_skip = f.usageSkip;
  return out;
}

/** The form for a stored schedule. None stored: an EMPTY form — no time, no
 * cron. A form never fills in a default time (it saved at once and read as
 * set: "Every day at 21:00 · next today 21:00" on a route with no schedule,
 * judge 8 finding 2). */
export function whenFormOf(s: FlightSchedule | null | undefined): WhenForm {
  const base: WhenForm = { days: "daily", at: "", date: "", cron: "", seeded: "", ...extrasFormOf(s) };
  if (!s) return base;
  if ("once" in s && s.once) return { ...base, days: "once", at: s.once.slice(11, 16), date: s.once.slice(0, 10) };
  if ("cron" in s && s.cron) return { ...base, days: "cron", cron: s.cron };
  if ("at" in s && s.at) return { ...base, days: s.days === "weekdays" ? "weekdays" : "daily", at: s.at };
  return base;
}

/** The schedule a form means (null when it doesn't name one yet). */
export function scheduleOfWhen(f: WhenForm): FlightSchedule | null {
  const extra = extrasOf(f);
  if (f.days === "cron") return f.cron.trim() ? { cron: f.cron.trim(), ...extra } : null;
  if (f.days === "once") return f.date && f.at ? { once: f.date + "T" + f.at, ...extra } : null;
  return f.at ? { at: f.at, days: f.days, ...extra } : null;
}

// --- A source's flyway chips ---------------------------------------------------

/** The chips of a source's flyway choice (and a waiting item's): the empty
 * choice first — "Default · <the kind's built-in>", which the server cuts at
 * the source's Fast-track depth — then every flyway, built-ins first. A stored
 * flyway the list no longer has is kept as its own chip, so a save never drops
 * it silently. */
export function planChoices(
  plans: readonly Pick<FlightPlan, "id" | "name" | "builtin">[],
  kind: WaitingKind,
  value = ""
): Array<{ value: string; label: string; builtin?: boolean }> {
  const builtin = plans.find((p) => p.id === builtinPlanFor(kind, plans));
  const ordered = [...plans.filter((p) => p.builtin), ...plans.filter((p) => !p.builtin)];
  const out: Array<{ value: string; label: string; builtin?: boolean }> = [
    { value: "", label: "Default · " + (builtin?.name || "built-in stops") },
  ];
  for (const p of ordered) out.push({ value: p.id, label: p.name, builtin: p.builtin });
  if (value && !plans.some((p) => p.id === value)) out.push({ value, label: value + " (not found)" });
  return out;
}

// --- A source's "Goes as far as" ---------------------------------------------
// ONE control per Intake source (components/flights/PlanSelect.tsx): the rungs
// (Stop after the agent · Commit · Push · Open PR) or one of its saved stops.
// The server's chain (server._intake_plan) is unchanged: a source's own saved
// stop, when it still exists, wins; else the built-in ship ladder cut at its
// depth (flights._ladder_plan: the agent, then commit → push → pr). A rung
// pick writes the depth AND clears the plan, so a depth can no longer sit
// ignored beside a plan.

/** The ship ladder a depth means, in the words a ship step's title uses. */
const SHIP_WORD: Record<string, string> = { commit: "Commit", push: "Push", pr: "Open PR", merge: "Merge when green" };

/** A ship lane in the words a ship step's title uses ("Open PR", "Merge"). */
export function shipWord(lane: string): string {
  return SHIP_WORD[lane] || lane;
}
const LADDER: readonly Lane[] = ["commit", "push", "pr", "merge"];

/** A row of steps in words, for one line: "Agent → Commit → Push → Open PR".
 * The agent step reads "Agent"; every other step by its title. */
export function stopsSummaryWords(steps: readonly Pick<FlightStep, "kind" | "title" | "config">[] | null | undefined): string[] {
  return (steps || []).map((s) =>
    s.kind === "agent" ? "Agent" : String(s.title || "").trim() || (s.kind === "ship" ? SHIP_WORD[String(s.config?.lane || "")] || "" : "") || s.kind
  );
}

/** Where a source's items go, as every surface names it (the Intake card,
 * the Sky lane's chip). */
export interface SourceReach {
  /** The control's chip that is on: a rung ("leave", "commit", "push", "pr")
   * or "plan:<id>" for a saved stop. */
  choice: string;
  /** THE words: "Open PR", "Payments stops", "Stop after the agent". */
  words: string;
  /** A saved stop decides (not the rungs). */
  own: boolean;
  /** The depth as the server reads it (lib/autopilot capSourceDepth). */
  rung: Lane;
  /** A saved stop the source names that no longer exists: the server goes by
   * the rung instead. "" when none. */
  missing: string;
  /** The stops it resolves to, in words (`stopsSummaryWords`); [] when the
   * saved stop's steps aren't known here. */
  steps: string[];
  /** The plan id a new item flies (what GET /api/flights/intake-default
   * answers as `plan_id`): the saved stop, `builtin:<kind>@<depth>`, or "". */
  planId: string;
}

/** The built-in a source's ladder is cut from (flights._BUILTIN_FOR_KIND). */
const LADDER_BASE: Record<WaitingKind, string> = { tickets: "builtin:ticket", issues: "builtin:ticket", prs: "builtin:pr" };

/** Where a source with this `plan` and `depth` sends its items (the server's
 * chain, minus a per-start pick). `plans` undefined/null = not known here:
 * a named plan is then trusted to exist. */
export function sourceReach(
  kind: WaitingKind,
  src: { plan?: string | null; depth?: string | null },
  plans: ReadonlyArray<Pick<FlightPlan, "id" | "name"> & { steps?: FlightStep[] }> | null | undefined
): SourceReach {
  const rung = capSourceDepth(src.depth);
  const plan = String(src.plan || "").trim();
  const found = plan && plans ? plans.find((p) => p.id === plan) : undefined;
  if (plan && (found || !plans))
    return { choice: "plan:" + plan, words: found?.name || plan, own: true, rung, missing: "", steps: found ? stopsSummaryWords(found.steps) : [], planId: plan };
  const ship = rung === "leave" ? [] : LADDER.slice(0, LADDER.indexOf(rung) + 1);
  return {
    choice: rung,
    words: sourceRungLabel(rung),
    own: false,
    rung,
    missing: plan,
    steps: ["Agent", ...ship.map((l) => SHIP_WORD[l])],
    planId: rung === "leave" ? "" : LADDER_BASE[kind] + "@" + rung,
  };
}

/** The saved stops a source can pick, after the rungs: your own saved stops
 * (by name), then our built-ins made for this kind of item ("Ticket to merge"
 * — the full built-in, with its reviews, checks and your OK before merging). */
export function sourcePlanOptions(
  plans: readonly Pick<FlightPlan, "id" | "name" | "builtin" | "trigger">[] | null | undefined,
  kind: WaitingKind
): Array<{ value: string; label: string; builtin: boolean }> {
  const triggers: Record<WaitingKind, string[]> = { tickets: ["ticket"], prs: ["pr"], issues: ["issue", "ticket"] };
  const mine = (plans || []).filter((p) => !p.builtin);
  const ours = (plans || []).filter((p) => p.builtin && triggers[kind].includes(String(p.trigger?.kind || "")));
  return [...mine, ...ours].map((p) => ({ value: p.id, label: p.name, builtin: !!p.builtin }));
}

/** The per-source setting's key: `TicketingSource.plan`,
 * `github.repo_settings[repo].plan`, `github.issue_repo_settings[repo].plan`. */
export const PLAN_FIELD = "plan";

/** The server gives a worker with no flight of its own a branch-only `flight`
 * dto (`id` "", `step` null, only `branch` set) so the diagram can find where
 * it fans out from. Everything else in the app keys on "has a flight", so the
 * rows are normalised once, where they enter: such a dto becomes
 * `flight: null` + `flight_branch`. Real flights pass through untouched. */
export function normalizeFlightRows<T extends { flight?: (FlightRow & { branch?: { parent: string; step: string } | null }) | null; flight_branch?: { parent: string; step: string } | null }>(rows: T[]): T[] {
  return rows.map((r) => {
    const f = r.flight;
    if (!f || f.id) return r;
    return { ...r, flight: null, flight_branch: f.branch && f.branch.step ? { parent: f.branch.parent, step: f.branch.step } : null };
  });
}

/** An intake source a default belongs to: a ticketing source (its id), or a
 * GitHub repo's PRs / issues (the repo). The intake lane's block `kind`/`id`. */
export interface IntakeSourceRef {
  kind: "tickets" | "prs" | "issues";
  target: string;
}

/** A source's default stops as the server resolves them
 * (`GET /api/flights/intake-default`): its own saved stop (`own`) or the
 * built-in, cut at its Fast-track depth — the steps new items really fly. */
export interface IntakeDefault extends IntakeSourceRef {
  /** What the lane calls the source ("Tickets · Shortcut", "PRs · o/r"). */
  label: string;
  plan_id: string;
  name: string;
  own: boolean;
  steps: FlightStep[];
}

// --- Rules the Sky's strip and the bell's rows share -------------------------

/** Whether the stop the route moves to after its current one (passing the
 * ones already done or skipped) is a halt point not yet let through. */
export function nextIsHaltPoint(flight: Pick<Flight, "steps" | "cursor" | "step_states">): boolean {
  for (let k = flight.cursor + 1; k < flight.steps.length; k++) {
    const s = flight.steps[k];
    const ss = flight.step_states?.[s.id];
    if (ss && (ss.state === "done" || ss.state === "skipped")) continue;
    return !!s.halt && !ss?.detail?.halt_hit;
  }
  return false;
}

/** Whether Skip on this route should also Carry on: the server keeps a
 * paused route paused after a skip (`_advance_keeping_pause`), so Skip
 * carries on too, as it says — unless the next stop is a halt point itself
 * (it halts there) or there is no stop left (the skip finished the route;
 * Carry on would be refused). */
export function skipCarriesOn(flight: Pick<Flight, "state" | "steps" | "cursor" | "step_states">): boolean {
  if (flight.state !== "paused") return false;
  const ahead = flight.steps.slice(flight.cursor + 1).some((s) => {
    const st = flight.step_states?.[s.id]?.state;
    return st !== "done" && st !== "skipped";
  });
  return ahead && !nextIsHaltPoint(flight);
}

/** Whether the flight's session is gone (not among the rows; unknown while
 * they load = not gone). */
export function sessionGone(flight: Pick<Flight, "session">, rows: readonly Pick<Instance, "title">[] | null | undefined): boolean {
  return !!rows && !!flight.session && !rows.some((r) => r.title === flight.session);
}

// --- Which remedy leads (round 5) --------------------------------------------

/** Whether "Let the agent fix it" applies to the flight's current stop — the
 * server's `op_fix` rule (backend/web/core/flights.py): the stop FAILED (and
 * the route did not already move on past it), or its failure was handed to
 * you (`on_fail: you` — waiting on you with `detail.failed_reason`). Any
 * kind: the agent gets the failure, then the stop runs again. A halt point
 * (paused, nothing failed) has nothing to fix. */
export function canFixStep(flight: Pick<Flight, "steps" | "cursor" | "state" | "step_states" | "session"> | null | undefined): boolean {
  // No session (a free run): no agent to hand it to — the server refuses
  // it (409 `no_session`).
  if (!flight || !flight.session || (flight.state !== "halted" && flight.state !== "waiting_you")) return false;
  const step = flight.steps[flight.cursor];
  const ss = step ? flight.step_states?.[step.id] : undefined;
  if (!ss) return false;
  // A push that failed for want of a remote or a sign-in: no agent can fix
  // that (`stepGap`).
  if (stepGap(flight)) return false;
  if (ss.state === "failed") return !ss.detail?.moved_on;
  return ss.state === "waiting_you" && !!ss.detail?.failed_reason;
}


/** Why a push or PR stop can't run here (backend core.remote_gap, judge 7
 * daily 2): the repository has no remote, or nobody is signed in to push. */
export interface StepGap {
  kind: "no_remote" | "no_sign_in" | string;
  why: string;
  how: string;
}

/** The current stop's gap (its `detail.gap`, written when it failed), or
 * null. Then the agent fix is never offered, and Skip leads when there is
 * no remote. */
export function stepGap(flight: Pick<Flight, "steps" | "cursor" | "step_states"> | null | undefined): StepGap | null {
  const step = flight?.steps[flight.cursor];
  const g = step ? (flight?.step_states?.[step.id]?.detail as { gap?: unknown } | undefined)?.gap : undefined;
  return g && typeof g === "object" && typeof (g as StepGap).kind === "string" ? (g as StepGap) : null;
}

/** Kinds whose failure re-running alone rarely mends — a test, CI checks, a
 * Verify: "Let the agent fix it" is the leading remedy on them (when the
 * agent can take it), Retry beside it. Every other kind leads with Retry. */
export const FIX_LEADS: ReadonlySet<string> = new Set(["test", "checks", "verify"]);

/** Whether Retry can run a stop of `kind` with its route's session closed:
 * only a kind the server says needs no session (`needs_session: false`).
 * A kind with no flag (an older server, a peer) counts as needing one — so
 * a Retry that would only wait is never offered. */
export function retryWorksGone(kind: string, kinds?: readonly (Pick<StepKindDef, "kind" | "needs_session"> | null | undefined)[] | null): boolean {
  const def = kinds?.find((k) => k?.kind === kind);
  return !!def && def.needs_session === false;
}

/** One remedy on a stopped stop: Run again (an ended route whose session is
 * closed: it reopens that session), Retry, Let the agent fix it, Skip, Stop
 * the route. */
export type Remedy = "again" | "retry" | "fix" | "skip" | "stop";

/** The remedies a failed stop offers, the leading (primary) one first:
 *  - its session closed (`gone`): **Run again** leads where the route has
 *    ended (halted: the server's `/again` reopens the session), Retry beside
 *    it only where it works without the session (`retryWorks`), then Skip
 *    and Stop the route — never an action that would fail or only wait;
 *  - a test, CI or Verify failure the agent can take (`canFix`): **Let the
 *    agent fix it**, then Retry, then Skip;
 *  - any other: Retry, then Let the agent fix it (when it can), then Skip;
 *  - a push that can't run here (`gap`, lib/flights stepGap): Skip first
 *    with no remote, Run it again first with no sign-in; never the fix. */
export function haltedRemedies(o: { kind: string; state: string; canFix: boolean; gone: boolean; retryWorks: boolean; gap?: string }): Remedy[] {
  // A push with nowhere to push: Skip leads, and the agent fix is not one
  // (`stepGap`). Without a sign-in: Run it again, once signed in.
  if (!o.gone && o.gap === "no_remote") return ["skip", "retry"];
  if (!o.gone && o.gap) return ["retry", "skip"];
  if (o.gone) {
    const out: Remedy[] = [];
    if (o.state === "halted") out.push("again");
    if (o.retryWorks) out.push("retry");
    return [...out, "skip", "stop"];
  }
  if (o.canFix && FIX_LEADS.has(o.kind)) return ["fix", "retry", "skip"];
  return o.canFix ? ["retry", "fix", "skip"] : ["retry", "skip"];
}

/** The stops a finished route passed by skipping their failure (`on_fail:
 * skip`: state failed, `detail.moved_on`), in route order: the server's
 * `flights.skipped_failures`. */
export function skippedFailures(f: Pick<Flight, "steps" | "step_states">): string[] {
  const out: string[] = [];
  for (const s of f.steps || []) {
    const ss = f.step_states?.[s.id];
    if (ss?.state === "failed" && ss.detail?.moved_on) out.push(s.title || s.kind || "a stop");
  }
  return out;
}

/** "CI failed and was skipped" for a finished route that skipped a failure,
 * else "": a route like that never reads a plain "finished" (day-two audit,
 * f; the server's `finish_title` says the same words). */
export function skippedWords(f: Pick<Flight, "steps" | "step_states">): string {
  const s = skippedFailures(f);
  if (!s.length) return "";
  const names = s.slice(0, 3).join(", ") + (s.length > 3 ? " and more" : "");
  return names + (s.length === 1 ? " failed and was skipped" : " failed and were skipped");
}
