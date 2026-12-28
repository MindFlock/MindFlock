/** The bottom bar's working counts (SPEC §5.5 "Working · queued"; §3.1 the
 * flock count), as pure functions:
 *
 *   `⟨flock⟩ 5 working · 1 queued · 1 held`
 *
 *   working  a session whose agent is at work (`activity === "working"`)
 *   queued   an automatic start waiting in the launch gate (a row's
 *            `waiting_for_memory`, a row still being made included, or a
 *            gate item with no row yet): GET /api/launch-gate's `queued`, once
 *            per title. The phone counts by the same rule (mobile-flock.js
 *            fleetCounts; judge 6 daily 6: "1 queued" there, "3 queued" here)
 *   held     a worker its lead holds until its turn (`order.state` "held")
 *
 * A count of 0 is left out ("5 working", never "5 working · 0 queued"); with
 * nothing working, queued or held the item draws nothing. Sessions shared to
 * you from someone else's computer are theirs and are not counted; sessions
 * on your other computers are (workers count too, §5.2.2).
 *
 * The popover, "Your agents": the counts by state, then "Waiting to start",
 * one row per queued or held session with its reason in the launch gate's
 * own words (lib/waitWhy) or its lead's. Reads GET /api/instances and the
 * gate of GET /api/system/memory: no endpoint of its own. */

import type { Instance, LaunchWait } from "../../../../api/types";
import { waitChip, waitWhyOf } from "../../../../lib/waitWhy";

/** The fields of a row these counts read. */
export type FleetRow = Pick<Instance, "title"> &
  Partial<Pick<Instance, "activity" | "waiting_for_memory" | "order" | "sleeping" | "peer_share" | "pending" | "device" | "device_quiet">>;

/** The launch gate's queue (GET /api/system/memory `gate.queued`). */
export type GateQueue = readonly Partial<LaunchWait>[] | null | undefined;

export interface WaitingRow {
  /** The session's title as the list knows it ("" for a start with no row). */
  title: string;
  /** What to call it. */
  name: string;
  kind: "queued" | "held";
  /** Why it waits: "Waiting for memory", "Waits for worker-api". */
  reason: string;
}

export interface FleetCounts {
  working: number;
  queued: number;
  held: number;
  asleep: number;
  waiting: WaitingRow[];
}

export type FleetStateIcon = "st-working" | "st-waiting";

/** Why a held worker waits: its lead's words for it, else a plain line. */
export function heldReason(order: FleetRow["order"]): string {
  const detail = String(order?.detail || "").trim();
  if (detail) return detail;
  const after = (order?.after || []).filter(Boolean);
  if (after.length) return "Waits for " + after.join(", ");
  return "Waits for its turn";
}

/** Which count one row is in ("" none): THE rule for "working", shared by
 * this bar, While you were away's "still running" (decisions/AwayStrip),
 * the phone (mobile-flock.js bucket) and the server (core/away.py
 * fleet_bucket), so the same rows give the same number everywhere (judge 8
 * daily, finding 1: the strip said 0 still running beside "2 working"). */
export type FleetBucket = "working" | "queued" | "held" | "asleep" | "";
export function fleetBucket(r: FleetRow | null | undefined): FleetBucket {
  if (!r || r.peer_share) return "";
  // Another computer's session whose computer did not answer its last ask:
  // what it does now is not known (lib/deviceHeard), so it is in no count.
  if (r.device && r.device_quiet) return "";
  if (r.waiting_for_memory) return "queued";
  // A start still being made counts only while it waits in the gate (a
  // queued create's row carries the gate's record): queued, like the API.
  if (r.pending) return "";
  if (r.order?.state === "held") return "held";
  if (r.activity === "working") return "working";
  if (r.sleeping) return "asleep";
  return "";
}

/** The rows the bar counts as working, in the list's order. */
export function workingRows<R extends FleetRow>(rows: readonly R[] | null | undefined): R[] {
  return (rows || []).filter((r) => fleetBucket(r) === "working");
}

/** The counts and the waiting list, from the session list and the gate. */
export function fleetCounts(rows: readonly FleetRow[] | null | undefined, gate?: GateQueue): FleetCounts {
  const out: FleetCounts = { working: 0, queued: 0, held: 0, asleep: 0, waiting: [] };
  const seen = new Set<string>();
  for (const r of rows || []) {
    if (!r || r.peer_share) continue;
    if (r.pending && !r.waiting_for_memory) continue;
    seen.add(r.title);
    const b = fleetBucket(r);
    const w = r.waiting_for_memory;
    if (b === "queued" && w) {
      out.queued += 1;
      out.waiting.push({ title: r.title, name: r.title, kind: "queued", reason: waitChip(waitWhyOf(w), Number(w.position) || 1) });
    } else if (b === "held") {
      out.held += 1;
      out.waiting.push({ title: r.title, name: r.title, kind: "held", reason: heldReason(r.order) });
    } else if (b === "working") {
      out.working += 1;
    } else if (b === "asleep") {
      out.asleep += 1;
    }
  }
  // A gate item with no row yet: a session still to be made.
  for (const w of gate || []) {
    const title = String(w?.title || "");
    if (!title || seen.has(title)) continue;
    seen.add(title);
    out.queued += 1;
    out.waiting.push({ title: "", name: title, kind: "queued", reason: waitChip(waitWhyOf(w), Number(w.position) || 1) });
  }
  return out;
}

/** The item's words, or null when there is nothing to count. */
export function fleetItemText(c: Pick<FleetCounts, "working" | "queued" | "held">): string | null {
  if (!c.working && !c.queued && !c.held) return null;
  const parts = [c.working + " working"];
  if (c.queued) parts.push(c.queued + " queued");
  if (c.held) parts.push(c.held + " held");
  return parts.join(" · ");
}

/** The item's tooltip: the same counts in a sentence. */
export function fleetItemTitle(c: Pick<FleetCounts, "working" | "queued" | "held">): string {
  const bits = [
    c.working === 1 ? "1 agent working" : c.working + " agents working",
    c.queued ? c.queued + " waiting to start" : "",
    c.held ? c.held + " held until their turn" : "",
  ].filter(Boolean);
  return "Your agents: " + bits.join(", ");
}

/** The popover's count rows by state: working first, then what waits. A
 * state with none is left out, except working. */
export function fleetStateRows(c: FleetCounts): { key: string; icon: FleetStateIcon; text: string }[] {
  const rows: { key: string; icon: FleetStateIcon; text: string }[] = [{ key: "working", icon: "st-working", text: c.working + " working" }];
  if (c.queued) rows.push({ key: "queued", icon: "st-waiting", text: c.queued + " queued" });
  if (c.held) rows.push({ key: "held", icon: "st-waiting", text: c.held + " held" });
  if (c.asleep) rows.push({ key: "asleep", icon: "st-waiting", text: c.asleep + " asleep" });
  return rows;
}
