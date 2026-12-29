/** While you were away (SPEC §6.4.1, T-183; OD-89).
 *
 * After an absence — no input from the person on any of their windows or
 * phones for 30 minutes or more, with something changed since — the server
 * (`GET /api/away`, backend core/away.py) says four numbers, the same to
 * every window and phone:
 *
 *   finished             cards to check that came in while away, and the
 *                        sessions that landed, as plain rows with Open
 *   stopped or failed    the stopped-or-failing cards that came in while away
 *   need you · oldest    the whole list: THE one count (lib/oneList)
 *   still running        the sessions working now, by the lower bar's own
 *                        rule over the same session list (fleetItemModel
 *                        fleetBucket): the strip, the Terminals line and
 *                        the bar's "N working" read one list at one moment,
 *                        so they never disagree (judge 8 daily, finding 1).
 *                        The server's rows (same rule) stand in only until
 *                        the window has the list
 *
 * Each number is a button that filters (`#needs-you/away/<filter>`): need you
 * is the list as it is (the default), the other three list their rows here
 * (`AwayList`), and each number is the length of the rows it lists. ✕, or
 * leaving Needs you after the strip showed there, puts it away until the
 * next absence (this device, by the absence's id). It never opens a view by
 * itself and moves no pane:
 *
 *   AwayStrip   above the Needs you head (DecisionsView)
 *   AwayLine    the same numbers as one line in the middle of the lower bar
 *               on Terminals (a bar item; the selection bar takes that place
 *               while rows are selected)
 *   AwayList    the rows of finished, stopped or failed, still running
 *
 * Input: `installAwayInput` tells the server of the person's own key
 * presses, clicks, taps and scrolls (trusted DOM events only, at most once a
 * minute), so an agent, a schedule or a poll never counts as being there.
 *
 * Pure helpers first, for vitest in node. */

import { useEffect, useMemo, useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon, isIconName } from "../../icons";
import { queryClient } from "../../state/queries";
import { useUi } from "../../state/store";
import { useInstances } from "../../state/queries";
import type { Instance } from "../../api/types";
import { stateWord } from "../../words";
import { workingRows, type FleetRow } from "../bars/items/fleet/fleetItemModel";
import { sinceWords } from "../../lib/format";
import { useOneCount } from "../../lib/oneList";
import { windowName } from "../../lib/windowName";
import { Button, btnClass } from "../ui/Button";
import { AgentLogo } from "../ui/AgentLogo";
import { Tooltip } from "../ui/Tooltip";
import { FOLD, registerBarItem, type BarItemProps } from "../bars/registry";
import { openSession } from "../outbox/WaitingRow";
import { checkedLive, mayLand, pastReview, useWorkWithDone, type WorkItem } from "../../lib/workOpen";
import "./AwayStrip.css";

// ---- the server's numbers ----------------------------------------------------

/** One row of a number's list. `card`: the Needs you card it is ("" for a
 * plain row: a landed or working session). */
export interface AwayRow {
  card: string;
  session: string;
  subject: string;
  short: string;
  glyph: string;
  at: number;
}

export interface AwayNumbers {
  id: string;
  start: number;
  end: number;
  /** The person came back (false: no input yet, still away). */
  back: boolean;
  finished: AwayRow[];
  stopped: AwayRow[];
  need: { count: number; oldest: number | null };
  running: AwayRow[];
}

/** The four filters, in the strip's order. */
export type AwayFilter = "finished" | "stopped" | "need" | "running";
export const AWAY_FILTERS: readonly AwayFilter[] = ["finished", "stopped", "need", "running"];

const rowsOf = (v: unknown): AwayRow[] => {
  const rows = v && typeof v === "object" ? (v as { rows?: unknown }).rows : null;
  return Array.isArray(rows)
    ? rows
        .filter((r): r is Record<string, unknown> => !!r && typeof r === "object")
        .map((r) => ({
          card: String(r.card || ""),
          session: String(r.session || ""),
          subject: String(r.subject || r.session || ""),
          short: String(r.short || ""),
          glyph: String(r.glyph || ""),
          at: Number(r.at) || 0,
        }))
    : [];
};

/** `GET /api/away`'s body, or null when there is nothing to tell. */
export function parseAway(body: unknown): AwayNumbers | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  if (b.away !== true || !b.id) return null;
  const need = (b.need && typeof b.need === "object" ? b.need : {}) as Record<string, unknown>;
  return {
    id: String(b.id),
    start: Number(b.start) || 0,
    end: Number(b.end) || 0,
    back: !!b.back,
    finished: rowsOf(b.finished),
    stopped: rowsOf(b.stopped),
    need: { count: Number(need.count) || 0, oldest: typeof need.oldest === "number" ? need.oldest : null },
    running: rowsOf(b.running),
  };
}

/** "still running"'s rows from the session list this window has: every row
 * the lower bar counts as working (sessions on your other computers and
 * sessions with no route included), in the list's order. */
export function runningRowsOf(rows: readonly (FleetRow & Partial<Pick<Instance, "title">>)[] | null | undefined): AwayRow[] {
  return workingRows(rows).map((r) => ({
    card: "",
    session: r.title,
    subject: r.title,
    short: stateWord("working"),
    glyph: "st-working",
    at: 0,
  }));
}

/** The rows a filter lists (need: none here, the list itself is its rows).
 * `running`: the live rows of still running (runningRowsOf), when the
 * window has the session list; else the server's. */
export function awayRows(a: AwayNumbers, f: AwayFilter, running?: AwayRow[] | null): AwayRow[] {
  return f === "finished" ? a.finished : f === "stopped" ? a.stopped : f === "running" ? running || a.running : [];
}

/** The number each button says: the length of the rows it lists; need you
 * is the one count (`need`, the list's own number when the page has it). */
export function awayCount(a: AwayNumbers, f: AwayFilter, need?: number | null, running?: AwayRow[] | null): number {
  return f === "need" ? (typeof need === "number" ? need : a.need.count) : awayRows(a, f, running).length;
}

/** The live rows of still running, or null until the list is in. */
function useRunningRows(): AwayRow[] | null {
  const { data } = useInstances();
  return data ? runningRowsOf(data) : null;
}

/** "18 h 20 min", "45 min", "2 d 3 h": how long the absence was. */
export function spanWords(seconds: number): string {
  const m = Math.max(0, Math.floor(seconds / 60));
  if (m < 60) return m + " min";
  const h = Math.floor(m / 60);
  if (h < 24) return h + " h" + (m % 60 ? " " + (m % 60) + " min" : "");
  const d = Math.floor(h / 24);
  return d + " d" + (h % 24 ? " " + (h % 24) + " h" : "");
}

const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

/** "6:10 pm", "6:10 pm yesterday", "6:10 pm Monday", "6:10 pm, Dec 3": when
 * the absence began (local time). */
export function sinceClock(ts: number, nowSec = Date.now() / 1000): string {
  const d = new Date(ts * 1000);
  const n = new Date(nowSec * 1000);
  const h = d.getHours() % 12 || 12;
  const hm = h + ":" + String(d.getMinutes()).padStart(2, "0") + (d.getHours() < 12 ? " am" : " pm");
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(n) - day(d)) / 86_400_000);
  if (days <= 0) return hm;
  if (days === 1) return hm + " yesterday";
  if (days < 7) return hm + " " + DAYS[d.getDay()];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return hm + ", " + MONTHS[d.getMonth()] + " " + d.getDate();
}

/** "18 h 20 min, since 6:10 pm yesterday". */
export function awayWhen(a: Pick<AwayNumbers, "start" | "end">, nowSec = Date.now() / 1000): string {
  return spanWords(a.end - a.start) + ", since " + sinceClock(a.start, nowSec);
}

/** A button's words, after its number: "finished", "stopped or failed",
 * "need you" (with " · oldest 9 h"), "still running". */
export function filterWords(f: AwayFilter, a: AwayNumbers, nowMs = Date.now()): string {
  if (f === "finished") return "finished";
  if (f === "stopped") return "stopped or failed";
  if (f === "running") return "still running";
  const oldest = sinceWords(a.need.oldest, nowMs);
  return "need you" + (oldest && oldest !== "now" ? " · oldest " + oldest : "");
}

/** The line over a filter's rows. */
export function listLead(f: AwayFilter, n: number): string {
  if (f === "running") return n ? (n === 1 ? "This one is still working." : "These " + n + " are still working.") + " Nothing to answer." : "Nothing is working now.";
  if (f === "finished") return n ? "What finished while you were away." : "Nothing finished while you were away.";
  if (f === "stopped") return n ? "What stopped or failed while you were away." : "Nothing stopped or failed while you were away.";
  return "";
}

// ---- the address: #needs-you/away/<filter> -------------------------------------

export const AWAY_HASH = "#needs-you/away";

/** `#needs-you/away` (need you, the whole list) or `#needs-you/away/<f>`. */
export function awayHash(f: AwayFilter): string {
  return f === "need" ? AWAY_HASH : AWAY_HASH + "/" + f;
}

/** The filter an away hash asks for, or null for any other hash. An old
 * "failed" reads as stopped. */
export function parseAwayHash(hash: string): AwayFilter | null {
  const m = /^#needs-you\/away(?:\/([a-z]+))?$/.exec(hash || "");
  if (!m) return null;
  const f = m[1] === "failed" ? "stopped" : m[1] || "need";
  return (AWAY_FILTERS as readonly string[]).includes(f) ? (f as AwayFilter) : "need";
}

// ---- this window's state: the filter, and what was put away ----------------------

let filter: AwayFilter | null = null;
const filterListeners = new Set<() => void>();

/** The filter Needs you shows (null: none, the list as it is). */
export function awayFilter(): AwayFilter | null {
  return filter;
}
export function setAwayFilter(f: AwayFilter | null): void {
  if (f === filter) return;
  filter = f;
  filterListeners.forEach((l) => l());
}
export function subscribeAwayFilter(l: () => void): () => void {
  filterListeners.add(l);
  return () => filterListeners.delete(l);
}
export function useAwayFilter(): AwayFilter | null {
  return useSyncExternalStore(subscribeAwayFilter, awayFilter, awayFilter);
}

/** The view's hash while Needs you shows (lib/surfaceHash viewHash). */
export function awayViewHash(): string | null {
  return filter ? awayHash(filter) : null;
}

const PUT_AWAY_KEY = "mf.away.putAway";
let putAway: string = (() => {
  try {
    return (typeof localStorage !== "undefined" && localStorage.getItem(PUT_AWAY_KEY)) || "";
  } catch {
    return "";
  }
})();
const putAwayListeners = new Set<() => void>();

/** Put the strip away until the next absence (`id`: this absence's). */
export function putAwayNow(id: string): void {
  if (!id || putAway === id) return;
  putAway = id;
  try {
    localStorage.setItem(PUT_AWAY_KEY, id);
  } catch {
    /* private mode: for this visit only */
  }
  putAwayListeners.forEach((l) => l());
}
const subscribePutAway = (l: () => void) => {
  putAwayListeners.add(l);
  return () => putAwayListeners.delete(l);
};
const putAwaySnap = () => putAway;

/** Open Needs you on a filter: the strip's buttons and the Terminals line. */
export function openAway(f: AwayFilter): void {
  setAwayFilter(f);
  const ui = useUi.getState();
  if (ui.view !== "decisions") ui.openDecisions({ target: "" });
  replaceHash(awayHash(f));
}

function replaceHash(hash: string): void {
  try {
    if (typeof window !== "undefined" && window.location.hash !== hash) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search + hash);
    }
  } catch {
    /* a sandboxed frame: the app still works */
  }
}

// Seen on Needs you this visit: leaving the view puts it away.
let shownOnNeedsYou = "";
function watchLeaving(): void {
  if (typeof window === "undefined") return;
  useUi.subscribe((s, prev) => {
    if (prev.view === "decisions" && s.view !== "decisions") {
      if (shownOnNeedsYou) putAwayNow(shownOnNeedsYou);
      shownOnNeedsYou = "";
      setAwayFilter(null);
    }
  });
}
watchLeaving();

// ---- the read ----------------------------------------------------------------------

export const AWAY_KEY = ["away"] as const;

let bridged = false;
function bridgeEvents(): void {
  const ev = typeof window === "undefined" ? undefined : window.mindflock?.events;
  if (bridged || !ev) return;
  bridged = true;
  // The list changed (an answer, a new card): the rows may have too.
  ev.subscribe("decisions.changed", () => void queryClient.invalidateQueries({ queryKey: AWAY_KEY }));
}

/** The numbers after an absence, or null (none, nothing changed, or put away
 * on this device). */
export function useAway(): AwayNumbers | null {
  useEffect(bridgeEvents, []);
  const q = useQuery({
    queryKey: AWAY_KEY,
    queryFn: async () => {
      try {
        return parseAway(await api("/api/away"));
      } catch {
        return null;
      }
    },
    staleTime: 10_000,
    refetchInterval: 60_000,
  });
  const gone = useSyncExternalStore(subscribePutAway, putAwaySnap, putAwaySnap);
  const a = q.data || null;
  // Merged is not done (wave 1.28): work checked live while away counts as
  // finished, work merged and not checked yet does not.
  const work = useWorkWithDone(!!a);
  const { data: rows } = useInstances();
  const counted = useMemo(() => (a && work ? withCheckedLive(a, work.items, rows) : a), [a, work, rows]);
  return counted && counted.id !== gone ? counted : null;
}

/** The numbers with "finished" as wave 1.28 counts it: a session the server
 * counted as landed whose work is not done (merged, waiting for the deploy
 * or its live check) is taken off, and so is a card to check about merged
 * work (past review); work checked live during the absence
 * (lib/workOpen checkedLive) is a finished row, once per session. Pure. */
export function withCheckedLive(
  a: AwayNumbers,
  items: readonly Pick<WorkItem, "title" | "stage" | "line" | "since">[],
  rows?: readonly Pick<Instance, "title" | "work" | "pr_merged">[] | null,
): AwayNumbers {
  const notDone = new Set((rows || []).filter((r) => !mayLand(r)).map((r) => r.title));
  // A card to check about merged work is no card to check: merged work is
  // past review (lib/pastReview).
  const past = new Set((rows || []).filter((r) => pastReview(r)).map((r) => r.title));
  const end = a.end || Number.POSITIVE_INFINITY;
  const finished = a.finished.filter((r) => (r.card ? !past.has(r.session) : !notDone.has(r.session)));
  const have = new Set(finished.map((r) => r.session));
  for (const i of items) {
    if (!checkedLive(i) || !i.title || have.has(i.title)) continue;
    if (!(i.since >= a.start && i.since <= end)) continue;
    have.add(i.title);
    finished.push({ card: "", session: i.title, subject: i.title, short: i.line, glyph: "st-landed", at: i.since });
  }
  return finished.length === a.finished.length && finished.every((r, k) => r === a.finished[k]) ? a : { ...a, finished };
}

// ---- the person's own input --------------------------------------------------------

/** At most one "here" a minute; the first input after a quiet spell goes at once. */
export const HERE_EVERY_MS = 60_000;
let lastHere = 0;

/** Whether this event is the person's own input to tell the server of. */
export function isPersonInput(ev: Pick<Event, "isTrusted">, nowMs: number, last: number): boolean {
  return ev.isTrusted === true && nowMs - last >= HERE_EVERY_MS;
}

function onInput(ev: Event): void {
  const now = Date.now();
  if (!isPersonInput(ev, now, lastHere)) return;
  lastHere = now;
  void api<{ ended?: unknown }>("/api/away/here", { method: "POST" })
    .then((r) => {
      // An absence just ended: read the numbers it left.
      if (r && r.ended) void queryClient.invalidateQueries({ queryKey: AWAY_KEY });
    })
    .catch(() => {});
}

let installed = false;
/** Listen for the person's own input on this window (keys, clicks, taps,
 * scrolls). Once per window. */
export function installAwayInput(doc: Document | undefined = typeof document === "undefined" ? undefined : document): void {
  if (installed || !doc) return;
  installed = true;
  for (const t of ["keydown", "pointerdown", "wheel", "touchstart"]) doc.addEventListener(t, onInput, { capture: true, passive: true });
}
installAwayInput();

// ---- the strip ------------------------------------------------------------------------

/** The numbers' words on a narrow lower bar: one or two each. */
const SHORT_WORDS: Record<AwayFilter, string> = { finished: "finished", stopped: "stopped", need: "need you", running: "running" };

function NumberButton({ f, a, need, running, on, line, short }: { f: AwayFilter; a: AwayNumbers; need: number | null; running: AwayRow[] | null; on: boolean; line?: boolean; short?: boolean }) {
  const n = awayCount(a, f, need, running);
  const words = short ? SHORT_WORDS[f] : filterWords(f, a);
  return (
    <button
      type="button"
      className={btnClass("secondary", line ? "sm" : "md") + " mf-away-n" + (on ? " is-on" : "")}
      data-away={f}
      id={(line ? "away-line-" : "away-") + f}
      aria-pressed={line ? undefined : on}
      title={line ? "Open Needs you on these" : "Show only these"}
      onClick={() => openAway(f)}
    >
      <b>{n}</b> {words}
    </button>
  );
}

/** The strip above the Needs you head. */
export function AwayStrip() {
  const a = useAway();
  const f = useAwayFilter();
  const one = useOneCount();
  const running = useRunningRows();
  useEffect(() => {
    if (a) shownOnNeedsYou = a.id;
  }, [a]);
  if (!a) return null;
  const need = one ? one.count : null;
  return (
    <section className="mf-away" id="away-strip" aria-label="While you were away">
      <span className="mf-away-t">
        <b>While you were away</b>
        <span className="mf-away-when">{awayWhen(a)}</span>
      </span>
      <span className="mf-away-nums">
        {AWAY_FILTERS.map((k) => (
          <NumberButton key={k} f={k} a={a} need={need} running={running} on={(f || "need") === k} />
        ))}
      </span>
      <Tooltip label="Hide this until you have been away again">
        <Button variant="quiet" size="sm" icon="x" id="away-x" className="mf-away-x" aria-label="Hide" onClick={() => {
          putAwayNow(a.id);
          setAwayFilter(null);
          replaceHash("#needs-you");
        }} />
      </Tooltip>
    </section>
  );
}

/** The rows a filter lists: plain rows with Open. A card's Open shows its
 * card in Needs you; a session's opens the session. */
export function AwayList({ filter: f }: { filter: AwayFilter }) {
  const a = useAway();
  const { data: instances } = useInstances();
  if (!a || f === "need") return null;
  const rows = awayRows(a, f, instances ? runningRowsOf(instances) : null);
  const agentOf = (t: string) => {
    const inst = (instances || []).find((i) => i.title === t);
    return inst?.provider || inst?.program || "";
  };
  const open = (r: AwayRow) => {
    if (r.card) {
      setAwayFilter(null);
      replaceHash("#needs-you");
      useUi.getState().openDecisions({ target: r.session });
    } else openSession(r.session);
  };
  const now = Date.now();
  return (
    <div className="mf-away-list" id="away-list" data-filter={f}>
      <p className="mf-away-lead">{listLead(f, rows.length)}</p>
      {rows.map((r) => {
        const agent = r.session ? agentOf(r.session) : "";
        const ago = r.at ? sinceWords(r.at, now) : "";
        return (
          <div className="mf-away-row" key={(r.card || "s:") + r.session} data-card={r.card || undefined} data-session={r.session}>
            <span className="mf-away-mark">
              {agent ? <AgentLogo agent={agent} size={16} decorative /> : <Icon name={isIconName(r.glyph) ? r.glyph : "st-idle"} size={16} />}
            </span>
            <span className="mf-away-name">{r.session ? windowName(r.session) : r.subject}</span>
            {ago && <span className="mf-away-ago">{ago}</span>}
            <span className="mf-away-short">{r.short}</span>
            <Button size="sm" className="mf-away-open" onClick={() => open(r)}>
              Open
            </Button>
          </div>
        );
      })}
    </div>
  );
}

// ---- the line on Terminals' lower bar ----------------------------------------------------

/** The same numbers as one line in the middle of the lower bar on Terminals:
 * the middle is empty there, so nothing moves. A bar too narrow for it gets
 * its short words, never no line at all. */
export function AwayLine({ folded }: BarItemProps) {
  const short = folded === "short";
  const a = useAway();
  const one = useOneCount();
  const running = useRunningRows();
  const selecting = useUi((s) => s.bulkSelected.size > 0);
  if (!a || selecting) return null;
  const need = one ? one.count : null;
  return (
    <span className="mf-away-line" id="away-line" role="group" aria-label="While you were away">
      <b>{short ? "Away" : "While you were away"}</b>
      <span className="mf-away-when">{spanWords(a.end - a.start)}</span>
      {AWAY_FILTERS.map((k) => (
        <NumberButton key={k} f={k} a={a} need={need} running={running} on={false} line short={short} />
      ))}
      <Tooltip label="Hide this until you have been away again">
        <Button variant="quiet" size="sm" icon="x" id="away-line-x" className="mf-away-x" aria-label="Hide" onClick={() => putAwayNow(a.id)} />
      </Tooltip>
    </span>
  );
}

registerBarItem({
  id: "lower.terminals.away",
  bar: "lower",
  zone: "middle",
  order: 30,
  label: "While you were away",
  view: "terminals",
  render: AwayLine,
  foldAs: { step: FOLD.lowerMiddle, to: "short" },
});
