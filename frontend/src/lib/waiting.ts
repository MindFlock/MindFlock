/** What waits on you — THE one list, its one order and its one count
 * (docs/web-ui.md "Decisions: what waits on you, in one place").
 *
 * Every surface that shows what waits on you reads this list: the top bar's
 * Decisions count, the rail's chips (through lib/needsYou, whose rows these
 * are), the Decisions deck (lib/decisions `decisionCards`), its list mode,
 * the bell's "N need you → Decisions" line, Ctrl+K N and the phone (which
 * mirrors the order: static/mobile.js `NEEDS_YOU_RANK`). There is no second
 * ordering and no second count:
 *
 *   needs   the rows that need you (lib/needsYou `needsYouRows`), most
 *           urgent first (`urgencyRank`: an agent asking → a step that is
 *           yours → a halted route → a route paused at its halt point)
 *   check   finished work to check (GET /api/todo/review, `listedCards`:
 *           open, or sent back and finished again; newest finish first)
 *   pr      pushed work ready for a PR (an `attentionRows` "ready" row)
 *
 * `count` — the number on every badge labelled "need you" — is the needs
 * group's length (lib/needsYou `needsYouCount`), nothing else. Work to check
 * is said beside it in words ("3 to check"), never added to it.
 *
 * Where a door opens it: `startIndex(items, target)` finds the item for a
 * session title, a row or card key, or "run:<id>" (a team run's own rows);
 * the Decisions view starts there and carries on in this order. `inScope`
 * narrows the list to a device or a repo (the rail's device headers). */

import { useMemo } from "react";
import type { Instance } from "../api/types";
import { useInstances } from "../state/queries";
import { byUrgency, countsAsNeedsYou, deviceOfTitle, needsYouCount, useAttentionRows, type NeedsYouRow } from "./needsYou";
import { listedCards } from "../components/todo/review/model";
import { useReviewQuery } from "../components/todo/review/data";
import type { ReviewCard } from "../components/todo/review/types";

export { urgencyRank, byUrgency } from "./needsYou";

export type WaitingGroup = "needs" | "check" | "pr";

/** One thing waiting on you: a Needs-you row, a check card or a ready-for-PR
 * row. `key` is the row's key, or "check:<card id>" for a card. */
export interface WaitingItem {
  key: string;
  group: WaitingGroup;
  /** The session ("" for a row about none: a team run's budget, a route
   * with no session). */
  title: string;
  row?: NeedsYouRow;
  card?: ReviewCard;
}

export interface WaitingList {
  /** Everything, in THE order: needs (by urgency), then check, then pr. */
  items: WaitingItem[];
  needs: NeedsYouRow[];
  checks: ReviewCard[];
  ready: NeedsYouRow[];
  /** THE count: how many need you (= lib/needsYou `needsYouCount`). */
  count: number;
}

/** The key a check card goes by in the list (and its Decisions card's). */
export const checkKey = (id: string) => "check:" + id;

/** The one list, pure: `rows` from lib/needsYou `attentionRows` (any order:
 * it is put in THE order here), `cards` every card the server sent. */
export function waitingList(rows: readonly NeedsYouRow[], cards?: readonly ReviewCard[] | null): WaitingList {
  const needs = byUrgency(rows.filter((r) => countsAsNeedsYou(r)));
  const ready = rows.filter((r) => r.kind === "ready");
  // One card a session, its most urgent: a session that waits on you (a
  // prompt, a route stop, a pause, a halt) or is down says THAT, and its
  // "finished, does it look right?" card waits until it is settled. Two
  // cards that contradict each other (paused AND finished) made the deck
  // hold more than the count said.
  const busy = new Set(rows.filter((r) => r.title && (countsAsNeedsYou(r) || r.kind === "broken")).map((r) => r.title));
  const checks = listedCards(cards).filter((c) => !c.session || !busy.has(c.session));
  const items: WaitingItem[] = [
    ...needs.map((r) => ({ key: r.key, group: "needs" as const, title: r.title || "", row: r })),
    ...checks.map((c) => ({ key: checkKey(c.id), group: "check" as const, title: c.session || "", card: c })),
    ...ready.map((r) => ({ key: r.key, group: "pr" as const, title: r.title || "", row: r })),
  ];
  return { items, needs, checks, ready, count: needsYouCount(needs) };
}

/** The live list (the caches every surface reads). */
export function useWaiting(): WaitingList {
  const rows = useAttentionRows();
  const { data } = useReviewQuery();
  return useMemo(() => waitingList(rows, data), [rows, data]);
}

/** Does `target` name this item: its key, its session's title, or a team
 * run's rows ("run:<id>")? */
type Matchable = Pick<WaitingItem, "key" | "title"> & { row?: Pick<NeedsYouRow, "waiting">; run?: string };
export function itemMatches(it: Matchable, target: string | null | undefined): boolean {
  const t = String(target || "");
  if (!t) return false;
  if (it.key === t || (!!it.title && it.title === t)) return true;
  const run = it.run || it.row?.waiting?.run?.id || "";
  return t.startsWith("run:") && !!run && run === t.slice(4);
}

/** Where the list starts for `target`: the first item it names (a key wins
 * over a session's title, so a bell row opens on that very row), else -1. */
export function startIndex(items: readonly Matchable[], target: string | null | undefined): number {
  const t = String(target || "");
  if (!t) return -1;
  const byKey = items.findIndex((it) => it.key === t);
  return byKey >= 0 ? byKey : items.findIndex((it) => itemMatches(it, t));
}

/** The list started at `at`: that item first, then the rest in THE order
 * (not rotated: what comes after is still the most urgent of the rest). */
export function startAt<T>(items: readonly T[], at: number): T[] {
  if (at <= 0 || at >= items.length) return items.slice();
  return [items[at], ...items.slice(0, at), ...items.slice(at + 1)];
}

/** Narrowing the list: one device ("" = this one) or one repo (its name). */
export interface WaitScope {
  device?: string;
  repo?: string;
}

/** The repo a session works in, by name ("" for a General session) — the
 * name a Decisions card shows (lib/decisions `presenceOf`). */
export function repoName(inst: Pick<Instance, "repo" | "folder_label" | "general"> | undefined): string {
  if (!inst || inst.general) return "";
  return String(inst.repo || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || inst.folder_label || "";
}

/** Is a session (or a row about none) in the scope? No scope: everything. A
 * row about no session is this device's (its server is this one). */
export function inScope(title: string, scope: WaitScope | null | undefined, byTitle?: ReadonlyMap<string, Pick<Instance, "repo" | "folder_label" | "general">>): boolean {
  if (!scope || (scope.device === undefined && !scope.repo)) return true;
  if (scope.device !== undefined && deviceOfTitle(title) !== scope.device) return false;
  if (scope.repo) return !!title && repoName(byTitle?.get(title)) === scope.repo;
  return true;
}

/** "Only mac-mini" / "Only api" / "Only api on mac-mini" ("" = no scope). */
export function scopeWords(scope: WaitScope | null | undefined): string {
  if (!scope) return "";
  const dev = scope.device === undefined ? "" : scope.device || "this computer";
  if (scope.repo && dev) return "Only " + scope.repo + " on " + dev;
  if (scope.repo) return "Only " + scope.repo;
  return dev ? "Only " + dev : "";
}

/** The list narrowed to a scope (the count with it). */
export function scoped(list: WaitingList, scope: WaitScope | null | undefined, instances: readonly Instance[]): WaitingList {
  if (!scope || (scope.device === undefined && !scope.repo)) return list;
  const byTitle = new Map(instances.map((i) => [i.title, i]));
  const keep = (t: string) => inScope(t, scope, byTitle);
  const needs = list.needs.filter((r) => keep(r.title || ""));
  return {
    items: list.items.filter((it) => keep(it.title)),
    needs,
    checks: list.checks.filter((c) => keep(c.session || "")),
    ready: list.ready.filter((r) => keep(r.title || "")),
    count: needsYouCount(needs),
  };
}

/** The live list in the Decisions view's scope. */
export function useScopedWaiting(scope: WaitScope | null | undefined): WaitingList {
  const list = useWaiting();
  const { data: instances } = useInstances();
  return useMemo(() => scoped(list, scope, instances || []), [list, scope, instances]);
}

/** The line over the picked item: "Start here · 1 of 6 that need you" on the
 * first (the most urgent), "3 of 6 that need you" on another; one item alone
 * is just "Start here". */
export function focusLead(at: number, total: number): { label: string; of: string } {
  const of = total > 1 && at >= 0 ? at + 1 + " of " + total + " that need you" : "";
  return { label: at <= 0 ? "Start here" : "Needs you", of };
}

