/** What a stop parked on the person asks, beyond a plain Wait for me — the
 * ONE place every surface (a stop's tile and dialog, the pane strip, the
 * Sky's Needs you panel, the bell, the stop menu) reads it from, so their
 * buttons and words can't drift apart:
 *
 *  - `unresolved` — a Review stop out of fix rounds with findings still open
 *    (backend flight_kinds/review.py, `detail.ask` "unresolved",
 *    `detail.findings` the text). Primary "Give it another round" (the step
 *    retry: the agent gets another set of rounds, a follow-up review first);
 *    secondary "Carry on" (Done: the route goes on with the findings kept on
 *    record).
 *  - `unread` — a stop that finished but whose result could not be read
 *    (backend flights.py `unread_ask`, `detail.ask` "unread", `detail.said`
 *    what it said): it is never counted as a failure and run again by
 *    itself, and never as a pass. Primary "Run it again" (the step retry);
 *    then "Count it as passed" (Done); "Send it to the agent" (the step
 *    fix: what it said goes to the agent as findings and a round is counted
 *    — for a reviewer that wrote real findings as prose; only with a
 *    session and something said); and Stop the route.
 *  - `owed` — the one perch that asks for every check a Verify stop with
 *    "Carry on, ask me at the end" left for the end (backend flights.py
 *    `_owed_perch`; `detail.ask` "owed", `detail.owed` the groups). One
 *    primary "Done — they all work" (Done confirms them all); per group "This
 *    one didn't work" (POST /api/test-plans/{plan}/confirm, verified false —
 *    the route goes back to that Verify stop).
 *
 * And, while a route still flies with checks owed (`flight.owed`,
 * `owed_note`; the session row's `flight.owed`, `owed_note`): the quiet
 * "2 checks owed to you at the end" line and the items grouped by stop for
 * its tooltip — never worded as if the route waits on the person yet. */

import type { Flight, FlightRow, FlightStep, StepRunState } from "./flights";

/** One Verify stop's checks owed to the person: its stop id and title, the
 * verify plan, and what to check. */
export interface OwedGroup {
  step: string;
  title: string;
  plan: string;
  items: string[];
}

/** A flight's `owed` entry: a group plus when it was owed, the run it was
 * owed for, and the stop asking for it now ("" = none yet). */
export interface OwedEntry extends OwedGroup {
  since?: number;
  run_at?: number;
  perch?: string;
}

/** The ask of a stop parked on the person that this module words ("" = a
 * plain perch, or one another surface words — a Verify's blocked / memory /
 * confirm). */
export type StopAsk = "" | "unresolved" | "unread" | "owed";

/** `detail.ask` of a stop parked on the person: "unresolved" only on a Review
 * stop, "owed" only on a Wait for me stop; anything else is "". */
export function stopAskOf(step: Pick<FlightStep, "kind"> | null | undefined, rec: Pick<StepRunState, "state" | "detail"> | null | undefined): StopAsk {
  if (!step || !rec || rec.state !== "waiting_you") return "";
  const d = rec.detail || {};
  if (d.failed_reason) return "";
  const ask = String(d.ask ?? "");
  if (ask === "unresolved" && step.kind === "review") return "unresolved";
  if (ask === "unread") return "unread";
  if (ask === "owed" && step.kind === "you") return "owed";
  return "";
}

/** The ask of the stop a flight is parked at ("" when it isn't parked on the
 * person, or the stop's ask is a plain one). */
export function flightAsk(flight: Pick<Flight, "steps" | "cursor" | "state" | "step_states"> | null | undefined): StopAsk {
  if (!flight || flight.state !== "waiting_you") return "";
  const step = flight.steps[flight.cursor];
  return step ? stopAskOf(step, flight.step_states?.[step.id]) : "";
}

/** A Review stop's open findings (`detail.findings`), trimmed; "" for none. */
export function findingsOf(detail: Record<string, unknown> | null | undefined): string {
  return String(detail?.findings ?? "").trim();
}

/** What a stop that finished unread said (`detail.said`), trimmed. */
export function saidOf(detail: Record<string, unknown> | null | undefined): string {
  return String(detail?.said ?? "").trim();
}

/** Whether an unread stop's words can go to the agent as findings: the
 * route is parked on that ask, it said something, and there is a session
 * whose agent can take it (the server's op_fix refuses otherwise). */
export function canSendSaid(flight: Pick<Flight, "steps" | "cursor" | "state" | "step_states" | "session"> | null | undefined): boolean {
  if (!flight || !flight.session || flightAsk(flight) !== "unread") return false;
  return !!saidOf(flight.step_states?.[flight.steps[flight.cursor].id]?.detail);
}

/** The text a parked stop shows under its sentence: a Review's open
 * findings, or what a stop whose result could not be read said. */
export function askTextOf(ask: StopAsk | undefined, detail: Record<string, unknown> | null | undefined): string {
  return ask === "unresolved" ? findingsOf(detail) : ask === "unread" ? saidOf(detail) : "";
}

/** Whether the ask's first answer is the step retry (Give it another
 * round, Run it again). */
export function askRetries(ask: StopAsk | undefined): boolean {
  return ask === "unresolved" || ask === "unread";
}

/** Owed groups, read defensively: an entry needs a stop id; a missing title
 * reads "Verify"; items are non-empty strings. */
export function owedGroups(raw: unknown): OwedGroup[] {
  if (!Array.isArray(raw)) return [];
  const out: OwedGroup[] = [];
  for (const e of raw) {
    if (!e || typeof e !== "object") continue;
    const o = e as Record<string, unknown>;
    const step = String(o.step ?? "").trim();
    if (!step) continue;
    const items = Array.isArray(o.items) ? o.items.map((i) => String(i ?? "").trim()).filter(Boolean) : [];
    out.push({ step, title: String(o.title ?? "").trim() || "Verify", plan: String(o.plan ?? ""), items });
  }
  return out;
}

/** How many checks the groups hold: every item, a group with none counts one
 * (the server's `owed_count`). */
export function owedCount(groups: readonly OwedGroup[]): number {
  return groups.reduce((n, g) => n + (g.items.length || 1), 0);
}

const checks = (n: number) => n + (n === 1 ? " check" : " checks");

/** "2 checks owed to you at the end" — the server's `owed_line`, for a dto
 * from an older server that sent `owed` without `owed_note`. */
export function owedLine(n: number): string {
  return n > 0 ? checks(n) + " owed to you at the end" : "";
}

const FINAL = new Set(["done", "cancelled"]);

/** The quiet line next to a route still flying with checks owed: the
 * server's `owed_note`, else worked out from `owed`; "" when nothing is
 * owed, when the route has finished, or once the perch asking for them is
 * up (it says so itself — the line would only repeat it). */
export function owedNoteOf(f: (Pick<Flight, "state"> & { owed?: unknown; owed_note?: string }) | Pick<FlightRow, "state" | "owed" | "owed_note"> | null | undefined): string {
  if (!f || FINAL.has(f.state) || f.state === "waiting_you") return "";
  const groups = owedGroups(f.owed);
  if (!groups.length) return "";
  return String(f.owed_note || "").trim() || owedLine(owedCount(groups));
}

/** The tooltip under the quiet line: the items grouped by their Verify
 * stop's title, then when they are asked for. */
export function owedTip(groups: readonly OwedGroup[]): string {
  if (!groups.length) return "";
  return owedItemsText(groups) + "\n" + OWED_FLYING;
}

/** The route still flies: what the quiet line's tooltip ends with. */
export const OWED_FLYING = "The route carries on; it asks you once, before it finishes.";

/** The owed items grouped by their Verify stop's title, one per line — the
 * list alone, for the perch's own buttons (whose words say what they do). */
export function owedItemsText(groups: readonly OwedGroup[]): string {
  const lines: string[] = [];
  for (const g of groups) {
    lines.push(g.title + ":");
    for (const i of g.items.length ? g.items : ["Confirm it works"]) lines.push("  • " + i);
  }
  return lines.join("\n");
}

/** A perch's words for its two answers. */
export const UNRESOLVED_RETRY = "Give it another round";
export const UNRESOLVED_RETRY_TITLE = "The agent gets another set of fix rounds — the reviewer checks these findings first";
export const UNRESOLVED_DONE = "Carry on";
export const UNRESOLVED_DONE_TITLE = "The route goes on — the open findings stay on record";
export const UNREAD_RETRY = "Run it again";
export const UNREAD_RETRY_TITLE = "The stop runs again from the start";
export const UNREAD_FIX = "Send it to the agent";
export const UNREAD_FIX_TITLE = "The agent gets what it said as findings to fix — that counts as a round, and the stop runs again after";
export const UNREAD_DONE = "Count it as passed";
export const UNREAD_DONE_TITLE = "The route goes on — the stop is recorded as counted as passed by you";
/** What the box under an unread stop's sentence is called. */
export const UNREAD_SAID = "What it said";
export const OWED_DONE = "Done — they all work";
export const OWED_DONE_TITLE = "Confirms every check listed here as working — the route moves on";
export const OWED_FAILED = "This one didn't work";
export const OWED_FAILED_TITLE = "Say what you saw — the route goes back to this Verify stop";
/** The pane strip's way to the list (each check's "This one didn't work"). */
export const OWED_OPEN = "One didn't work…";
export const OWED_OPEN_TITLE = "Open the Route tab — the stop lists each check with “This one didn't work”";

/** The answers a parked stop offers, in order, the first primary. `retry` is
 * the step retry, `done` the step done, `fix` the step fix (an unread
 * stop's "Send it to the agent", only with `opts.send`: `canSendSaid`);
 * Skip stays the caller's (every perch has it). Null for an ask this module
 * doesn't word. */
export interface AskOffer {
  key: "retry" | "done" | "fix";
  label: string;
  title: string;
  primary: boolean;
}
export function askOffers(ask: StopAsk, opts: { send?: boolean } = {}): AskOffer[] | null {
  if (ask === "unresolved")
    return [
      { key: "retry", label: UNRESOLVED_RETRY, title: UNRESOLVED_RETRY_TITLE, primary: true },
      { key: "done", label: UNRESOLVED_DONE, title: UNRESOLVED_DONE_TITLE, primary: false },
    ];
  if (ask === "unread")
    return [
      { key: "retry", label: UNREAD_RETRY, title: UNREAD_RETRY_TITLE, primary: true },
      { key: "done", label: UNREAD_DONE, title: UNREAD_DONE_TITLE, primary: false },
      ...(opts.send ? [{ key: "fix" as const, label: UNREAD_FIX, title: UNREAD_FIX_TITLE, primary: false }] : []),
    ];
  if (ask === "owed") return [{ key: "done", label: OWED_DONE, title: OWED_DONE_TITLE, primary: true }];
  return null;
}

/** The sentence a parked stop leads with: the server's note ("2 findings
 * still open after 3 rounds", "Before this route finishes: 3 checks for
 * you"), capitalised; `fallback` when it has none. */
export function askSentence(rec: Pick<StepRunState, "note"> | null | undefined, fallback = ""): string {
  const n = String(rec?.note ?? "").trim();
  return n ? n.charAt(0).toUpperCase() + n.slice(1) : fallback;
}

/** The room (px) a parked stop's ask takes under its buttons, on a tile or
 * a box: a Review's findings (their box scrolls past 160px), or the owed
 * checks by stop (a heading, the items, "This one didn't work"). */
export function askRoom(ask: StopAsk | undefined, detail: Record<string, unknown> | null | undefined): number {
  if (askRetries(ask)) {
    const text = askTextOf(ask, detail);
    if (!text) return 0;
    // Findings keep their lines (the box scrolls sideways); what a stop
    // said is prose and wraps, about SAID_COLS characters to a line.
    const lines = text.split("\n");
    const rows = ask === "unread" ? lines.reduce((n, l) => n + Math.max(1, Math.ceil(l.length / SAID_COLS)), 0) : lines.length;
    return Math.min(160, rows * 16 + 12) + 6;
  }
  if (ask === "owed") return owedGroups(detail?.owed).reduce((h, g) => h + 46 + Math.max(1, g.items.length) * 22, 0);
  return 0;
}

/** How many characters of wrapped prose fit a line of an ask tile's box. */
const SAID_COLS = 38;

/** A tile with an ask is this much wider, so findings and items read. */
export const ASK_TILE_W = 300;
