/** The focused session's items at the bottom bar's left (SPEC §5.5), as
 * pure functions:
 *
 *   branch + PR   `⑂ feat/password-reset · PR #318 ✓` (mono): the branch,
 *                 then its PR and the PR's checks icon; opens the branch menu
 *   route         `⋯ Ship it 2/5`: opens the session's Route tab
 *   ports         `⌁ :5173 :8000` (mono): one port opens in the browser,
 *                 several open a menu of them
 *
 * Shown on Terminals and a session's page (registry `sessionInSight`). */

import type { Instance, ListeningPort } from "../../../../api/types";
import type { IconName } from "../../../../icons";
import { isShown, type FlightRow } from "../../../../lib/flights";
import { routeLineOfRow, routeShort } from "../../../../lib/routeLine";

// ---- branch and PR --------------------------------------------------------------

export interface PrFacts {
  number: number;
  url: string;
  /** The checks icon and its word, or null when there is nothing to say. */
  checks: { icon: IconName; word: string } | null;
}

/** The PR number from its URL (".../pull/318"), or null. */
export function prNumberOf(url: string | null | undefined): number | null {
  const m = /\/pull\/(\d+)(?:[/?#]|$)/.exec(url || "");
  return m ? Number(m[1]) : null;
}

/** The checks icon of a PR (`merge_state.checks`): passed, failed, running;
 * nothing for none or not known. */
export function checksIcon(checks: string | null | undefined): PrFacts["checks"] {
  switch (checks) {
    case "ok":
      return { icon: "check", word: "Checks passed" };
    case "failed":
      return { icon: "st-failed", word: "Checks failed" };
    case "pending":
      return { icon: "st-waiting", word: "Checks running" };
    default:
      return null;
  }
}

/** The session's open PR, or null (none, or merged). */
export function prFacts(inst: Pick<Instance, "pr_url" | "pr_merged" | "merge_state">): PrFacts | null {
  const ms = inst.merge_state || null;
  const url = ms?.url || inst.pr_url || "";
  const number = ms?.number || prNumberOf(url);
  if (!url || !number || inst.pr_merged) return null;
  return { number, url, checks: checksIcon(ms?.checks) };
}

/** The branch's page on GitHub, from its PR's URL (the only GitHub address
 * a session row carries), or "" when there is none. */
export function branchUrl(branch: string, prUrl: string | null | undefined): string {
  const m = /^(https:\/\/[^/]+\/[^/]+\/[^/]+)\/pull\/\d+/.exec(prUrl || "");
  if (!m || !branch) return "";
  return m[1] + "/tree/" + branch.split("/").map(encodeURIComponent).join("/");
}

/** The branch item's tooltip. */
export function branchTitle(branch: string, pr: PrFacts | null): string {
  const bits = ["Branch " + branch];
  if (pr) bits.push("PR #" + pr.number + (pr.checks ? ": " + pr.checks.word.toLowerCase() : ""));
  return bits.join(" · ") + ". Click to copy it, open it in your editor or on GitHub";
}

// ---- route ------------------------------------------------------------------------

/** "Ship it 2/5", or null when no route is on the session. */
export function routeItemText(row: FlightRow | null | undefined): string | null {
  if (!row || !isShown(row) || !(Number(row.total) > 0)) return null;
  return routeShort(routeLineOfRow(row));
}

// ---- ports ------------------------------------------------------------------------

/** `GET /api/ports`. */
export interface FleetPorts {
  supported?: boolean;
  sessions?: Record<string, ListeningPort[]>;
}

/** The ports the item shows for a session: the fleet reading's, else the
 * row's own (`Instance.listening`); never another device's row; port order,
 * each once. */
export function sessionPorts(
  inst: Pick<Instance, "title" | "listening" | "device">,
  fleet: FleetPorts | null | undefined,
): ListeningPort[] {
  if (inst.device) return [];
  const fromFleet = fleet?.sessions?.[inst.title];
  const list = Array.isArray(fromFleet) && fromFleet.length ? fromFleet : Array.isArray(inst.listening) ? inst.listening : [];
  const seen = new Set<number>();
  return list
    .filter((p) => p && Number.isInteger(p.port) && p.port > 0 && !seen.has(p.port) && (seen.add(p.port), true))
    .sort((a, b) => a.port - b.port);
}

/** ":5173 :8000" (at most three, then "+2"). */
export function portsText(ports: readonly ListeningPort[], max = 3): string {
  const shown = ports.slice(0, max).map((p) => ":" + p.port);
  if (ports.length > max) shown.push("+" + (ports.length - max));
  return shown.join(" ");
}

// ---- ticket -----------------------------------------------------------------------

/** How long a ticket that moved says so ("moved") on the bar. */
export const TICKET_MOVED_SHOWN_S = 30 * 60;

/** The ticket item's words: `sc-123 · In review`, with "moved" while the
 * state changed in the last half hour; null when there is no ticket. Pure. */
export function ticketItem(
  t: { key?: string; id?: string; name?: string; state?: string; url?: string; moved_at?: number } | null | undefined,
  nowS: number,
): { text: string; tip: string; moved: boolean; url: string } | null {
  if (!t || !(t.url || t.key || t.id)) return null;
  const id = t.key || t.id || "ticket";
  const moved = !!t.moved_at && nowS - t.moved_at < TICKET_MOVED_SHOWN_S;
  const text = id + (t.state ? " · " + (moved ? "moved to " : "") + t.state : "");
  const tip = (t.name ? id + ": " + t.name : id) + (t.state ? " · " + t.state : "") + (t.url ? ". Click to open it" : "");
  return { text, tip, moved, url: t.url || "" };
}
