/** "What needs me?" — THE one rule for "needs you", and its one count.
 *
 * The rule (decided once for desktop and phone, .100x common.md): something
 * needs you when it is STOPPED until you act —
 *   - an open question or a permission prompt (a tool approval);
 *   - an approval or escalation the server holds for you (a group's plan, its
 *     one PR, a budget, a conflict…), or a plan of edits waiting for Go;
 *   - a route stop waiting on you (a Wait for me stop, or a Verify stop
 *     whose verify waits on you);
 *   - a route paused before a step at a halt point, or halted until you
 *     Retry or Skip it.
 * Each session (this device's, another device's `<device>::<title>`, a
 * worker of an orchestrator alike) or sessionless route is counted ONCE.
 * An offline or crashed session is NOT needs you: its chip says Offline (red)
 * and its action is Restart. Failing checks, a setup that failed, work ready
 * to check or for a PR are not either: they are on their session's chip.
 *
 * API — every number labelled "need you" is `needsYouCount`, nothing else:
 *
 *   useNeedsYou()              → NeedsYouRow[]  the rows that need you, in order
 *   useNeedsYouCount()         → number         how many (the badge number)
 *   needsYouRows(sources)      → NeedsYouRow[]  the same, pure (tests, voice)
 *   needsYouCount(rows)        → number         rows.length, named for intent
 *   needsYouBadge(rows)        → { count, failing }  failing = one is halted
 *   needsYouByDevice(rows)     → Map<device, n> "" = this device (rail and
 *                                               phone device headers)
 *   countsAsNeedsYou(kind)     → boolean        is this kind counted
 *   needsYouTitles(...)        → string[]       sessions to jump to (Ctrl+K N)
 *   attentionRows(sources)     → NeedsYouRow[]  the BROADER list: the rows
 *                                               above plus offline/broken,
 *                                               failing checks, behaviors,
 *                                               ready — never for a count
 *
 * Every badge uses the attention tone (lib/stateWords NEED_YOU_COUNT_CLASS,
 * styles/tones.css), red included when a route is halted: the count is one
 * idea. The chip words are lib/stateWords'.
 *
 * The phone page (static/mobile.js, which can't import TS) mirrors the same
 * rule — `NEEDS_YOU_KINDS` there is this file's list, kept in step by
 * tests/unit/test_mobile_needs_you.py; the counted kinds are
 * `COUNTED_KINDS` below.
 *
 * The broad list's kinds (`NEEDS_YOU_KINDS`; counted ones *). The list is in
 * urgency order (`urgencyRank`): asking, then your steps (approval,
 * wait_for_me, plan), then halted, then a route paused at a halt point; the
 * uncounted kinds after, in this order:
 *  * asking      a session whose agent asks you something (a dialog, or a
 *                question in plain words)
 *  * approval    the server's waiting rows: an approval you asked for, an
 *                escalation (a group's plan, its one PR, a budget, a conflict…)
 *  * wait_for_me a route waiting on you at a Wait for me stop (or a Verify
 *                stop whose verify waits on you), or one paused at a halt
 *                point ("Paused before <stop> — Carry on", its session's
 *                chip amber; a pause a person made stays out: whoever
 *                paused it carries it on)
 *  * halted      a route halted at a stop until you Retry or Skip it
 *  * plan        a plan waiting for Go (the Map's Plan section)
 *    broken      pre-commit / setup failed, offline
 *    checks      checks failing
 *    behaviors   a verify that failed or waits on you, unless the session's
 *                own row (its `verify`) or its route already says so — and
 *                not a check made BEFORE the merge whose session is gone
 *                (`behaviorsStillAsk`): nobody is left to carry it on
 *    ready       pushed — ready for PR
 * One row per session (its most pressing reason); a row about no session (a
 * group's budget, a route with no session, behaviors) keeps its own key. */

import { useMemo } from "react";
import type { Instance, OutboxResponse, OutboxWaiting, TestPlan, TestPlansResponse } from "../api/types";
import { queryClient, useFlights, useInstances, useTestPlans } from "../state/queries";
import { useOutbox } from "../state/runs";
import { attentionItems } from "../components/sidebar/ordering";
import { needsAttention, withPlanReady, type NeedsRow } from "../components/outbox/outbox";
import { isFailing, isWaitingOnYou, latestRun, planShipped } from "../components/dialogs/verify";
import { selectSession } from "./sessionActions";
import { nameWithComputer } from "./windowName";
import { toast } from "./toast";
import { perchedOnYou, rowWaitsOnYou, type Flight } from "./flights";
import { HALT_POINT_REASON } from "./flightDiagram";
import { planForSession } from "./behaviors";
import { useUi } from "../state/store";
import { inRailOrder } from "./railSort";
import { STATE_WORDS } from "./stateWords";

/** The kinds of the one list, in its order. mobile.js `NEEDS_YOU_KINDS`
 * names the same kinds in the same order. */
export const NEEDS_YOU_KINDS = [
  "asking",
  "approval",
  "wait_for_me",
  "halted",
  "plan",
  "broken",
  "checks",
  "behaviors",
  "ready",
] as const;
export type NeedsYouKind = (typeof NEEDS_YOU_KINDS)[number];

/** The kinds that NEED you — stopped until you act — and so are counted.
 * The rest of `NEEDS_YOU_KINDS` (broken, checks, behaviors, ready) are
 * `attentionRows` only. */
export const COUNTED_KINDS: readonly NeedsYouKind[] = ["asking", "approval", "wait_for_me", "halted", "plan"];

/** Does a row of this kind count as needing you? */
export function countsAsNeedsYou(kind: NeedsYouKind | { kind: NeedsYouKind }): boolean {
  return COUNTED_KINDS.includes(typeof kind === "string" ? kind : kind.kind);
}

/** A waiting row MindFlock makes itself for a route: which flight and which
 * stop, so its Done / Retry / Skip work without the session row (a route
 * with no session has none). The server's own `flight_you` row
 * (core/outbox.py) names the stop `step`, not `step_id`: read both
 * (`waitingStepId`). */
export type FlightWaiting = OutboxWaiting & { flight?: { id: string; step_id: string; step_title: string; step?: string; kind?: string } };

/** The stop a waiting route row is at: the rows made here say `step_id`,
 * the server's say `step`. */
export function waitingStepId(w: Pick<FlightWaiting, "flight"> | null | undefined): string {
  return w?.flight?.step_id || w?.flight?.step || "";
}

/** One row of the Needs-you list: the bell's row (`NeedsRow`) plus what it
 * is, the route behind it when the full flight is known (the Sky's panel
 * draws its stop block), and the behaviors it is about. */
export interface NeedsYouRow extends NeedsRow {
  kind: NeedsYouKind;
  flight?: Flight;
  behaviors?: TestPlan;
}

/** What the list is made from — the caches every surface already reads. */
export interface NeedsYouSources {
  instances: readonly Instance[];
  /** `GET /api/outbox` → `groups.waiting`. */
  waiting?: readonly OutboxWaiting[] | null;
  /** `GET /api/flights` (null: this server has no routes). */
  flights?: readonly Flight[] | null;
  /** `GET /api/test-plans` → `plans`. */
  testPlans?: readonly TestPlan[] | null;
}

/** The server's waiting rows plus a `flight_you` row for every session whose
 * flight is perched on you (a `you` stop) and that the outbox doesn't list yet (it
 * lists them once its notify hook has run; the session row says so first).
 * The bell draws these with Done / Skip (outbox/WaitingRow), so a you step can
 * be ticked off from wherever you are. */
export function withFlightYou(
  waiting: readonly OutboxWaiting[] | undefined | null,
  instances: readonly Instance[]
): OutboxWaiting[] {
  const out = (waiting || []).slice();
  const listed = new Set(out.filter((w) => w.kind === "flight_you").map((w) => w.title));
  for (const inst of instances) {
    const fl = inst.flight;
    if (!rowWaitsOnYou(fl) || listed.has(inst.title) || elsewhere(inst)) continue;
    out.push({
      key: "flight:" + fl!.id,
      title: inst.title,
      kind: "flight_you",
      reason: perchedOnYou(fl!.step.title),
      text: fl!.plan_name,
      actions: ["done", "skip", "open"],
    });
  }
  return out;
}

/** A row of the owner's other device (`<device>::<title>`) or a session a
 * peer shares: its route lives on that server, so Done / Skip / Retry /
 * Carry on posting its id here would 404. Such a session is in the list the
 * way its other rows are — by its own state (the row's chip: waiting on you,
 * halted) — with no route buttons. */
function elsewhere(inst: Pick<Instance, "title" | "device">): boolean {
  return !!inst.device || String(inst.title || "").includes("::");
}

/** The waiting kind of a route paused at a halt point: in the bell under
 * Wait for me ("Paused before <stop> — Carry on"). */
export const FLIGHT_PAUSED = "flight_paused";

/** "Paused before Push — Carry on": a route that reached its halt point —
 * it stops BEFORE that stop runs (the Sky's bar says "before Push"). */
export function pausedAtLine(stepTitle: string | null | undefined): string {
  const t = String(stepTitle || "").trim();
  return t ? "Paused before " + t + " — Carry on" : "Paused at its halt point — Carry on";
}

function pausedRow(title: string, f: { id: string; plan_name: string; step?: { id: string; title: string } | null }): FlightWaiting {
  const stepTitle = f.step?.title || "";
  return {
    key: "flight:" + f.id,
    title,
    kind: FLIGHT_PAUSED,
    reason: pausedAtLine(stepTitle),
    text: f.plan_name,
    actions: ["open"],
    flight: { id: f.id, step_id: f.step?.id || "", step_title: stepTitle },
  };
}

function flightRow(kind: "flight_you" | "flight_halted", title: string, f: {
  id: string;
  plan_name: string;
  reason?: string;
  step?: { id: string; title: string } | null;
}): FlightWaiting {
  const stepTitle = f.step?.title || "";
  return {
    key: "flight:" + f.id,
    title,
    kind,
    reason: kind === "flight_you" ? perchedOnYou(stepTitle) : f.reason || STATE_WORDS.halted.label + (stepTitle ? " at " + stepTitle : ""),
    text: f.plan_name,
    actions: kind === "flight_you" ? ["done", "skip", "open"] : ["retry", "skip", "open"],
    flight: { id: f.id, step_id: f.step?.id || "", step_title: stepTitle },
  };
}

/** `withFlightYou` plus every other route that waits on you: one at a Verify
 * stop whose behaviors wait on you, one halted until you Retry or Skip
 * (`flight_halted`), and — from the full flights — a route the session rows
 * don't show yet, or one with no session at all (keyed by the flight). */
export function withFlightRows(
  waiting: readonly OutboxWaiting[] | undefined | null,
  instances: readonly Instance[],
  flights?: readonly Flight[] | null
): FlightWaiting[] {
  const live = new Set(instances.map((i) => i.title));
  const known = new Set((flights || []).map((f) => f.id));
  // The server's row for a route whose session is no longer listed still
  // names that session: when the full flight is here, its own row (keyed by
  // the flight, below) stands in — one route, one row, no dead name on it.
  const out: FlightWaiting[] = withFlightYou(waiting, instances).filter(
    (w) => !(w.kind === "flight_you" && w.title && !live.has(w.title) && known.has((w as FlightWaiting).flight?.id || ""))
  );
  const hasFlight = new Set(out.filter((w) => w.kind === "flight_you" || w.kind === "flight_halted").map((w) => w.title));
  const keys = new Set(out.map((w) => w.key));
  const full = new Map((flights || []).map((f) => [f.id, f]));
  const add = (w: FlightWaiting) => {
    if (keys.has(w.key) || (w.title && hasFlight.has(w.title))) return;
    keys.add(w.key);
    if (w.title) hasFlight.add(w.title);
    out.push(w);
  };
  for (const inst of instances) {
    const fl = inst.flight;
    if (!fl || !fl.id || elsewhere(inst)) continue;
    const f = full.get(fl.id);
    if (fl.state === "waiting_you") add(flightRow("flight_you", inst.title, { ...fl, reason: f?.reason }));
    else if (fl.state === "halted") add(flightRow("flight_halted", inst.title, { ...fl, reason: f?.reason }));
    else if (fl.state === "paused" && (f ? f.reason : (fl as { reason?: string }).reason) === HALT_POINT_REASON) add(pausedRow(inst.title, fl));
  }
  for (const f of flights || []) {
    const atHalt = f.state === "paused" && f.reason === HALT_POINT_REASON;
    if (f.state !== "waiting_you" && f.state !== "halted" && !atHalt) continue;
    const step = f.steps[f.cursor];
    const title = f.session && live.has(f.session) ? f.session : "";
    const at = step ? { id: step.id, title: step.title } : null;
    add(
      atHalt
        ? pausedRow(title, { id: f.id, plan_name: f.plan_name, step: at })
        : flightRow(f.state === "halted" ? "flight_halted" : "flight_you", title, { id: f.id, plan_name: f.plan_name, reason: f.reason, step: at })
    );
  }
  return out;
}

/** Is a verify that failed or waits on you still asking anyone?
 *
 * Once the work has shipped it is: behaviors are meant to outlive their
 * session, and the check after the merge is the person's to make. Before
 * that, a check belongs to the session it was made for — the one whose work
 * it covers, or the one that walked it. With both closed the "needs you:" its
 * agent left can't be answered into anything (no agent to carry on, no route
 * parked on it), and it sat in the list for good: "3 need you" with every
 * session closed. Such a plan stays on the Behaviors board, where it can be
 * checked again or deleted; it is just not something waiting on you. */
export function behaviorsStillAsk(plan: TestPlan, instances: readonly Instance[]): boolean {
  if (planShipped(plan)) return true;
  const walker = latestRun(plan)?.session || "";
  return instances.some((i) => (!!walker && i.title === walker) || planForSession([plan], i)?.id === plan.id);
}

function kindOf(r: NeedsRow, byTitle: Map<string, Instance>): NeedsYouKind {
  if (r.plan) return "plan";
  if (r.waiting) {
    if (r.waiting.kind === "flight_you" || r.waiting.kind === FLIGHT_PAUSED) return "wait_for_me";
    if (r.waiting.kind === "flight_halted") return "halted";
    return "approval";
  }
  const p = r.attn?.p ?? 1;
  if (p === 0) return "asking";
  if (p === 2) return "checks";
  if (p >= 3) return "ready";
  const fl = byTitle.get(r.title)?.flight;
  // A route of another device's session has no route row here: its own row
  // still says halted (red), not just "broken".
  if (fl && fl.state === "halted") return "halted";
  // …and one at a halt point still waits on you (its chip is amber).
  if (fl && fl.state === "paused" && (fl as { reason?: string }).reason === HALT_POINT_REASON) return "wait_for_me";
  return rowWaitsOnYou(fl) ? "wait_for_me" : "broken";
}

const ORDER = new Map<string, number>(NEEDS_YOU_KINDS.map((k, i) => [k, i]));

/** THE urgency order of what needs you (one order for To-do's old list, the
 * Decisions deck and list, the bell, Ctrl+K N and the phone — lib/waiting):
 *   0  an agent asking (a permission, a question: one press frees it)
 *   1  a step that is yours (an approval or escalation, a Wait for me stop,
 *      a plan's Go — in that order)
 *   2  a route halted on a failure (it needs a decision)
 *   3  a route paused at its own halt point (it stopped on purpose)
 * Rows that don't count (offline/broken, checks, behaviors, ready) come after
 * every counted one, in `NEEDS_YOU_KINDS` order. static/mobile.js
 * `NEEDS_YOU_RANK` mirrors it (tests/unit/test_mobile_needs_you.py). */
export function urgencyRank(r: Pick<NeedsYouRow, "kind" | "waiting">): number {
  if (!countsAsNeedsYou(r.kind)) return 10 + (ORDER.get(r.kind) ?? 9);
  if (r.kind === "asking") return 0;
  if (r.kind === "halted") return 2;
  if (r.kind === "wait_for_me" && r.waiting?.kind === FLIGHT_PAUSED) return 3;
  return 1;
}

/** Rows by urgency; within a tier by kind (`NEEDS_YOU_KINDS`: an approval,
 * then a Wait for me stop, then a plan's Go); ties keep their order. */
export function byUrgency<T extends Pick<NeedsYouRow, "kind" | "waiting">>(rows: readonly T[]): T[] {
  return rows
    .map((r, i) => [r, i] as const)
    .sort(
      (a, b) =>
        urgencyRank(a[0]) - urgencyRank(b[0]) || (ORDER.get(a[0].kind) ?? 9) - (ORDER.get(b[0].kind) ?? 9) || a[1] - b[1]
    )
    .map(([r]) => r);
}

/** The BROAD attention list: what needs you plus offline/broken sessions,
 * failing checks, behaviors and work ready for a PR (see the file's comment
 * for the order). For a list that also shows those; never for a number
 * labelled "need you" — that is `needsYouRows` / `needsYouCount`. */
export function attentionRows(src: NeedsYouSources): NeedsYouRow[] {
  const instances = src.instances || [];
  const byTitle = new Map(instances.map((i) => [i.title, i]));
  const fullById = new Map((src.flights || []).map((f) => [f.id, f]));
  const merged = withPlanReady(
    needsAttention(attentionItems(instances as Instance[]), withFlightRows(src.waiting, instances, src.flights)),
    instances
  );
  const rows: NeedsYouRow[] = merged.map((r) => {
    const kind = kindOf(r, byTitle);
    // The route's id: on the rows made here, else (the server's own
    // flight_you row, withFlightYou's) the session row's flight.
    const fid =
      kind === "wait_for_me" || kind === "halted"
        ? (r.waiting as FlightWaiting | undefined)?.flight?.id || byTitle.get(r.title)?.flight?.id
        : undefined;
    const flight = fid ? fullById.get(fid) : undefined;
    return flight ? { ...r, kind, flight } : { ...r, kind };
  });
  // A verify the session's own row already says (its `verify` on this plan)
  // or that its route is parked on (a Verify stop): one row, not two.
  const spoken = new Set<string>();
  for (const inst of instances) {
    const v = (inst as { verify?: { plan?: string; state?: string } | null }).verify;
    if (v && v.plan && v.state) spoken.add(v.plan);
    const fl = inst.flight;
    if (fl && fl.id && (fl.state === "waiting_you" || fl.state === "halted") && fl.step?.kind === "verify") {
      const p = planForSession(src.testPlans, inst);
      if (p) spoken.add(p.id);
    }
  }
  for (const p of src.testPlans || []) {
    if (spoken.has(p.id)) continue;
    if (!isFailing(p) && !isWaitingOnYou(p)) continue;
    if (!behaviorsStillAsk(p, instances)) continue;
    rows.push({ key: "behaviors:" + p.id, title: "", rank: 3, kind: "behaviors", behaviors: p });
  }
  // THE one order (urgencyRank); stable: ties keep the order the parts came in.
  return byUrgency(rows);
}

/** THE Needs-you list: the rows that are stopped until you act (the file's
 * comment), in order. Pure, so every surface's count is unit-tested to be
 * the same. */
export function needsYouRows(src: NeedsYouSources): NeedsYouRow[] {
  return attentionRows(src).filter(countsAsNeedsYou);
}

/** THE count: how many rows need you. Rows from `needsYouRows` (or
 * `useNeedsYou`); a broader list passed in is filtered to the counted kinds,
 * so the number can't include an offline session by mistake. */
export function needsYouCount(rows: readonly Pick<NeedsYouRow, "kind">[]): number {
  let n = 0;
  for (const r of rows) if (countsAsNeedsYou(r)) n++;
  return n;
}

/** How many need you and whether one is halted — the count every badge shows.
 * `failing` is a hint for a tooltip ("1 halted"); the badge itself stays in
 * the attention tone. */
export function needsYouBadge(rows: readonly Pick<NeedsYouRow, "kind">[]): { count: number; failing: boolean } {
  return { count: needsYouCount(rows), failing: rows.some((r) => r.kind === "halted") };
}

/** The device a row belongs to: "" for this device, else the `<device>` of
 * a `<device>::<title>` row. */
export function deviceOfTitle(title: string | null | undefined): string {
  const t = String(title || "");
  const at = t.indexOf("::");
  return at > 0 ? t.slice(0, at) : "";
}

/** How many need you on each device ("" = this device) — the rail's and the
 * phone's device headers. A row about no session (a sessionless route, a
 * group's budget) is this device's: its server is this one. The counts add
 * up to `needsYouCount(rows)`. */
export function needsYouByDevice(rows: readonly Pick<NeedsYouRow, "kind" | "title">[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const r of rows) {
    if (!countsAsNeedsYou(r)) continue;
    const d = deviceOfTitle(r.title);
    out.set(d, (out.get(d) || 0) + 1);
  }
  return out;
}

/** The rows that need you, from the live caches, for a component. Every
 * surface calls this one hook, so they read the same four queries and show
 * the same rows. */
export function useNeedsYou(): NeedsYouRow[] {
  const rows = useAttentionRows();
  return useMemo(() => rows.filter(countsAsNeedsYou), [rows]);
}

/** THE number for a badge labelled "need you". */
export function useNeedsYouCount(): number {
  return useNeedsYou().length;
}

/** The broad attention list from the live caches (`attentionRows`). */
export function useAttentionRows(): NeedsYouRow[] {
  const { data: instances } = useInstances();
  const { data: outbox } = useOutbox();
  const { data: flights } = useFlights();
  const { data: plans } = useTestPlans();
  return useMemo(
    () =>
      attentionRows({
        instances: instances || [],
        waiting: outbox?.groups?.waiting,
        flights,
        testPlans: plans?.plans,
      }),
    [instances, outbox, flights, plans]
  );
}

/** The sessions that need you, list order, one title each. A row with no
 * session (a budget pause, a ticket line, behaviors) has nowhere to jump to
 * and is left out. */
export function needsYouTitles(
  instances: Instance[],
  waiting: readonly OutboxWaiting[] | undefined | null,
  flights?: readonly Flight[] | null,
  testPlans?: readonly TestPlan[] | null
): string[] {
  const live = new Set(instances.map((i) => i.title));
  const out: string[] = [];
  for (const r of needsYouRows({ instances, waiting, flights, testPlans })) {
    if (r.title && live.has(r.title) && !out.includes(r.title)) out.push(r.title);
  }
  return out;
}

/** The one after `current` in `order`, wrapping; the first when `current`
 * isn't in it; null when nothing needs you. */
export function nextNeedsYou(order: string[], current: string | null | undefined): string | null {
  if (!order.length) return null;
  const at = current ? order.indexOf(current) : -1;
  return order[(at + 1) % order.length];
}

/** The list's sessions right now, from the caches the bell itself reads —
 * in the bell's order, or under any rail order but the drag order (the
 * fleet order by default, components/sidebar/order) in the order the rail
 * shows them, so Ctrl+K N walks down the screen. */
export function needsYouNow(): string[] {
  const rows = queryClient.getQueryData<Instance[]>(["instances"]) || [];
  const outbox = queryClient.getQueryData<OutboxResponse | null>(["outbox"]);
  const flights = queryClient.getQueryData<Flight[] | null>(["flights"]);
  const plans = queryClient.getQueryData<TestPlansResponse>(["test-plans"]);
  const titles = needsYouTitles(rows, outbox?.groups?.waiting, flights, plans?.plans);
  const ui = useUi.getState();
  return ui.railSort !== "manual" ? inRailOrder(titles, ui.railOrder) : titles;
}

/** Ctrl+K N: select the next session that needs you, and say which of how
 * many it is. */
export function jumpToNeedsYou(current: string | null | undefined) {
  const order = needsYouNow();
  const next = nextNeedsYou(order, current);
  if (!next) {
    toast("Nothing needs you right now", { icon: "st-idle" });
    return;
  }
  selectSession(next);
  toast(nameWithComputer(next) + " — " + (order.indexOf(next) + 1) + " of " + order.length + " that need you");
}
