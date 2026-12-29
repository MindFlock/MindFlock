/** Routes › Running by itself (`#routes/running`; SPEC §7.2, OD-90, OD-100;
 * T-184): one page that answers "what is working or starting without me,
 * and how do I stop it", on all your computers.
 *
 *   On a route                     every session on a route: where it is and
 *                                  what happens next ("then push, by itself"
 *                                  in amber when the next stop sends work
 *                                  out without asking). Stop.
 *   Agents working with no route   every working agent that is on no route.
 *                                  Pause: it stops at the end of its turn.
 *   Starts by itself               every schedule that is on, every saved
 *                                  route a webhook or a watched branch
 *                                  starts, the ticket pipeline's Auto-start,
 *                                  Ideas while it starts them, each with
 *                                  what a run costs when runs were measured
 *                                  (nothing when not). Stop.
 *   Helpers still running          reviewers and verifiers MindFlock started
 *                                  for a stop, with why. Close.
 *
 * The rows are the server's (GET /api/unattended/running, core.unattended
 * "Running by itself"): the same list the phone and the CLI get, and the one
 * Stop all stops (POST …/stop-all), so the numbers in its confirm are the
 * ones it acts on. A live route row is drawn by RunningList's row (the card
 * inline, the strip, the full line on a click) with this page's next line
 * and Stop; every other row is one line here. A stopped row stays on
 * the page, muted, with Start again; a route's Stop also offers Undo for 10 s.
 * The count in the head and on the tab is the rows still going by
 * themselves. A row on another computer names it ("· on mac-mini"). */

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, api } from "../../api/client";
import type { Instance } from "../../api/types";
import { Icon, type IconName } from "../../icons";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { stateWord } from "../../words";
import { queryClient, refreshInstances, useFlightPlans, useInstances } from "../../state/queries";
import { refreshFlights } from "../../lib/flightsApi";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { Empty } from "../ui/Empty";
import { RunRow, useRunning, type RunItem } from "./RunningList";
import { useRunningFocus, useStopAllAsk } from "../../lib/routesPick";
import { openFlightTab } from "../flights/FlightStrip";
import { useUi } from "../../state/store";
import "./runningList.css";
import "./runningByItself.css";

// ---- the server's rows (pure, for tests) ---------------------------------------

export type RunGroupId = "route" | "working" | "starts" | "helpers";

export const RUN_GROUPS: readonly RunGroupId[] = ["route", "working", "starts", "helpers"];

export const RUN_GROUP_LABEL: Record<RunGroupId, string> = {
  route: "On a route",
  working: "Agents working with no route",
  starts: "Starts by itself",
  helpers: "Helpers still running",
};

/** One row (core.unattended `_row`). */
export type UnattendedRow = {
  id: string;
  group: RunGroupId;
  name: string;
  title: string;
  agent: string;
  device: string;
  device_name: string;
  state: "running" | "stopped";
  what: string;
  next: string;
  sends_out: boolean;
  /** What one run costs, on a schedule or a self-starting route: "about 3%
   * of a 5-hour window per run", only from runs the server measured
   * (core.job_usage); "" (older servers: absent) when nothing was measured,
   * and then nothing is shown. */
  cost?: string;
  /** The button's word: End route · Pause · Stop · Close. */
  stop: string;
  can_start: boolean;
  why?: string;
  task?: string;
  flight?: string;
  /** An agent told to stop whose turn has not ended yet: still going, with
   * Stop it now (newcomer judge 10, finding 3). Older servers: absent. */
  finishing?: boolean;
};

export type StopAllParts = { route: number; working: number; schedules: number; sources: number; helpers: number; total: number };

/** One of your computers whose rows are not on the page (core.unattended
 * `running_answer`): offline, remote control off there, or no answer. */
export type UnheardComputer = {
  key: string;
  name: string;
  why: "offline" | "no_control" | "no_answer";
  last_seen?: number;
  /** The sessions last seen working there. */
  working?: string[];
  /** The page's sentence for it. */
  line: string;
};

export type RunningAnswer = {
  rows: UnattendedRow[];
  count: number;
  parts: StopAllParts;
  line: string;
  device: string;
  /** Older servers: absent. */
  computers?: UnheardComputer[];
  /** Stop all's counts, one short line each. */
  lines?: string[];
  /** One line for every computer it can't reach. */
  not_reached?: string;
};

/** What Stop all's confirm adds for the computers it can't reach: their own
 * lines, so "after Stop all, nothing works" is never said of them. */
export function unheardText(computers: readonly UnheardComputer[] | null | undefined): string {
  return (computers || []).map((c) => c.line).filter(Boolean).join(" ");
}

/** Stop all's question as short lines: what stops, what it can't reach, and
 * that nothing is lost (judge 4: it was one 90-word paragraph). Pure. */
export function stopAllLines(data: Pick<RunningAnswer, "line" | "lines" | "not_reached" | "computers"> | null | undefined): string[] {
  const counts = data?.lines?.length ? data.lines : [data?.line || ""];
  return [...counts, data?.not_reached || unheardText(data?.computers), "Every row stays here with Start again."].filter(Boolean);
}

/** The head's line (SPEC §7.2). */
export const HEAD_LINE =
  "Everything that works or starts without you, on all your computers. End route, Pause or Stop ends one thing; the work, the branches and the schedules are kept.";

/** The rows in their groups, the server's order kept. */
export function groupRows(rows: readonly UnattendedRow[]): Record<RunGroupId, UnattendedRow[]> {
  const out: Record<RunGroupId, UnattendedRow[]> = { route: [], working: [], starts: [], helpers: [] };
  for (const r of rows) if (out[r.group]) out[r.group].push(r);
  return out;
}

/** The page's number: the rows still going by themselves — an agent told
 * to stop counts until its turn ends, so a 0 never heads a working row
 * (newcomer judge 10, findings 3 and 10). */
export function liveCount(rows: readonly UnattendedRow[] | null | undefined): number {
  return (rows || []).filter((r) => r.state === "running" || r.finishing).length;
}

/** The button on a row told to stop that still works: pauses it at once. */
export const STOP_NOW = "Stop it now";

/** What Stop all could not stop at once, from its answer's `finishing`:
 * "api-auth stops when its turn ends (it is still working)". Pure. */
export function finishingLine(titles: readonly string[]): string {
  const names = titles.map((t) => windowName(t)).filter(Boolean);
  if (!names.length) return "";
  if (names.length === 1) return names[0] + " stops when its turn ends (it is still working)";
  const who = names.length <= 3 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names.length + " agents";
  return who + " stop when their turns end (they are still working)";
}

/** Stop all's toast, as it is: what stopped, and who is still in a turn.
 * `working`: how many of the `n` were agents with no route — each one still
 * in its turn is not counted as stopped (a route's agent is: its route
 * ended). Pure. */
export function stopAllToast(n: number, finishing: readonly string[], working = n): string {
  const still = finishingLine(finishing);
  if (!still) return "Stopped all " + n + ". Each one is kept with Start again";
  const stopped = n - Math.min(finishing.length, working);
  return (stopped === n ? "Stopped all " + n + ". " : stopped > 0 ? "Stopped " + stopped + " of " + n + ". " : "") + still;
}

/** What a stopped row says before Start again: the server's words, else
 * "Stopped" / the paused state's word / "Closed". */
export function stoppedWord(r: Pick<UnattendedRow, "group" | "what">): string {
  if (r.group === "working") return r.what || stateWord("paused");
  if (r.group === "helpers") return "Closed";
  if (r.group === "route") return r.what || "Taken off its route";
  // When and what it would run stay as they were: say so beside "Stopped".
  return r.what ? "Stopped · " + r.what : "Stopped";
}

/** The toast after a stop. */
export function stoppedToast(r: Pick<UnattendedRow, "group" | "name" | "title">): string {
  const who = r.title ? windowName(r.title) : r.name;
  switch (r.group) {
    case "route":
      return "Took " + who + " off " + r.name + ". Its work and branch stay";
    case "working":
      return who + " stops when its turn ends (it is still working)";
    case "helpers":
      return "Closed " + who + ". Recently closed can bring it back";
    default:
      return r.name + " stops starting work. It is kept as it is";
  }
}

/** The confirm's title: "Stop all 10?". */
export function stopAllTitle(n: number): string {
  return "Stop all " + n + "?";
}

/** The server row a RunningList item stands for (same session, same computer). */
/** The row a session picked in the sidebar opens: its route's row (a
 * session on another computer is listed as "<device>::<title>"). */
export function pickedRow(rows: readonly UnattendedRow[], title: string): UnattendedRow | null {
  const mine = rows.filter((r) => r.title === title || r.title.split("::").pop() === title);
  return mine.find((r) => r.group === "route") || mine[0] || null;
}

export function itemFor(row: UnattendedRow, items: readonly RunItem[]): RunItem | null {
  const same = items.filter((i) => i.title === row.title || i.title === row.title.split("::").pop());
  if (same.length <= 1) return same[0] || null;
  return same.find((i) => (i.device || "") === (row.device || "")) || same[0];
}

// ---- the data ------------------------------------------------------------------

const KEY = ["unattended-running"] as const;
const LIVE_MS = 5_000;
/** How long a route's Stop can be undone. */
export const UNDO_MS = 10_000;

/** The list, live (every 5 s; at once after a press). */
export function useUnattended() {
  // The app's own client, named: the page and the tab count share one read.
  return useQuery(
    {
    queryKey: KEY,
    queryFn: async (): Promise<RunningAnswer | null> => {
      try {
        return await api<RunningAnswer>("/api/unattended/running");
      } catch {
        return null;
      }
    },
      refetchInterval: () => (typeof document !== "undefined" && document.hidden ? 30_000 : LIVE_MS),
    },
    queryClient
  );
}

function refresh() {
  void queryClient.invalidateQueries({ queryKey: KEY });
  void refreshInstances();
  void refreshFlights();
}

function refusal(err: unknown): string {
  if (err instanceof ApiError) {
    const b = (err as ApiError & { body?: { detail?: string; error?: string } }).body;
    if (b && typeof b === "object") return String(b.detail || b.error || err.message);
  }
  return err instanceof Error ? err.message : String(err);
}

async function act(row: Pick<UnattendedRow, "id" | "title" | "name">, verb: "stop" | "start" | "now"): Promise<UnattendedRow | false> {
  try {
    const out = await api<{ row?: UnattendedRow }>("/api/unattended/running/" + encodeURIComponent(row.id) + "/" + verb, { method: "POST" });
    return out?.row || (row as UnattendedRow);
  } catch (err) {
    toast((verb === "start" ? "Couldn't start " : "Couldn't stop ") + (row.title ? windowName(row.title) : row.name) + ": " + refusal(err), { error: true });
    return false;
  } finally {
    refresh();
  }
}

/** Stop it now: the agent pauses at once, mid-turn; its work stays. */
async function stopNow(rows: ReadonlyArray<Pick<UnattendedRow, "id" | "title" | "name">>) {
  const done = await Promise.all(rows.map((r) => act(r, "now")));
  const names = rows.filter((_, i) => done[i]).map((r) => windowName(r.title) || r.name);
  if (names.length) toast((names.length === 1 ? names[0] + " is" : names.join(", ") + " are") + " paused now. Its work stays, with Start again");
}

/** The "Stop it now" button a toast carries for agents still in a turn. */
function stopNowAction(rows: ReadonlyArray<Pick<UnattendedRow, "id" | "title" | "name">>) {
  return { label: STOP_NOW, ariaLabel: "Stop it now: pause " + rows.map((r) => windowName(r.title) || r.name).join(", ") + " at once; the work stays", onClick: () => void stopNow(rows) };
}

async function stopOne(row: UnattendedRow) {
  const after = await act(row, "stop");
  if (!after) return;
  if (row.group === "working") {
    // Stopped already (it was between turns), or still in its turn: said as it is.
    if (after.finishing) toast(stoppedToast(row), { duration: UNDO_MS, action: stopNowAction([row]) });
    else toast(windowName(row.title) + " is paused. Its work stays, with Start again");
    return;
  }
  toast(stoppedToast(row), {
    duration: row.group === "route" ? UNDO_MS : undefined,
    action:
      row.group === "route"
        ? {
            label: "Undo",
            ariaLabel: "Undo: put " + windowName(row.title) + " back on " + row.name + " at the same stop",
            onClick: () => void act(row, "start").then((ok) => ok && toast(windowName(row.title) + " is back on " + row.name)),
          }
        : undefined,
  });
}

async function startAgain(row: UnattendedRow) {
  if (await act(row, "start")) toast((row.title ? windowName(row.title) : row.name) + " started again");
}

async function stopAll(n: number, working = n) {
  try {
    const out = await api<{ failed?: Array<{ id: string; detail: string }>; computers?: UnheardComputer[]; not_reached?: string; finishing?: Array<{ id: string; title: string }> }>("/api/unattended/running/stop-all", { method: "POST" });
    const failed = out?.failed || [];
    const unheard = out?.not_reached || unheardText(out?.computers);
    // An agent in a turn stops when the turn ends: said, with Stop it now,
    // never "Stopped all" over a working agent (newcomer judge 10, finding 3).
    const still = (out?.finishing || []).map((f) => ({ id: f.id, title: f.title, name: f.title }));
    const nowAct = still.length ? { duration: UNDO_MS * 3, action: stopNowAction(still) } : {};
    // Whatever else went wrong, the agents still in a turn are said too.
    const tail = still.length ? ". " + finishingLine(still.map((f) => f.title)) : "";
    if (failed.length) toast("Stopped all but " + failed.length + ": " + failed.map((f) => f.detail).join("; ") + tail, { error: true, ...nowAct });
    else if (unheard) toast("Stopped all " + n + " on the computers it could reach. " + unheard + (tail ? " " + tail.slice(2) : ""), { error: true, ...nowAct });
    else toast(stopAllToast(n, still.map((f) => f.title), working), nowAct);
  } catch (err) {
    toast("Stop all didn't go through: " + refusal(err), { error: true });
  } finally {
    refresh();
  }
}

// ---- the rows -------------------------------------------------------------------

const GROUP_ICON: Record<RunGroupId, IconName> = {
  route: "route",
  working: "st-working",
  starts: "schedule",
  helpers: "stop-review",
};

function startIcon(r: UnattendedRow): IconName {
  if (r.id === "intake") return "incoming";
  if (r.id === "ideas") return "idea";
  return "schedule";
}

function Where({ row }: { row: UnattendedRow }) {
  return row.device ? <span className="rl-device"> · on {row.device_name || row.device}</span> : null;
}

/** A route row's button (SPEC §7.2): never "Stop", which a card's "Stop
 * here…" on the same row would be confused with (judge 8, a working day,
 * finding 2). */
export const END_ROUTE = "End route";

/** A row's button word: End route on a route, else the server's. */
export function rowStopWord(row: Pick<UnattendedRow, "group" | "stop">): string {
  return row.group === "route" ? END_ROUTE : row.stop;
}

/** End route · Pause · Stop · Close, or Start again on a stopped row. */
function RowButton({ row }: { row: UnattendedRow }) {
  if (row.finishing) {
    return (
      <Button size="sm" variant="quiet" title="Pauses it at once, mid-turn. Its work stays" onClick={() => void stopNow([row])}>
        {STOP_NOW}
      </Button>
    );
  }
  if (row.state === "stopped") {
    return row.can_start ? (
      <Button size="sm" variant="quiet" onClick={() => void startAgain(row)}>
        Start again
      </Button>
    ) : null;
  }
  return (
    <Button size="sm" variant="quiet" onClick={() => void stopOne(row)}>
      {rowStopWord(row)}
    </Button>
  );
}

/** "then push, by itself" — amber when the next stop sends work out. */
function NextLine({ row }: { row: UnattendedRow }) {
  if (!row.next) return null;
  return <span className={"rbi-next" + (row.sends_out ? " rbi-out" : "")}>{row.next}</span>;
}

/** Every row that is not a live route drawn by RunningList: one line. */
function PlainRow({ row }: { row: UnattendedRow }) {
  // Told to stop but still in its turn: drawn working, its line says so.
  const stopped = row.state === "stopped" && !row.finishing;
  const who = row.title ? windowName(row.title) : row.name;
  const line = stopped ? stoppedWord(row) : row.group === "helpers" ? row.why || row.what : row.what;
  const sub = row.group === "route" ? row.name : row.group === "helpers" ? row.what : row.group === "working" ? row.task || "" : "";
  return (
    <li className={"rl-row rbi-row" + (stopped ? " rbi-stopped" : "")} data-row={row.id} data-group={row.group} data-state={row.state}>
      <div className="rbi-head">
        {row.agent ? <AgentLogo agent={row.agent} size={16} /> : <Icon name={row.group === "starts" ? startIcon(row) : GROUP_ICON[row.group]} size={16} />}
        <span className="rbi-name" title={row.title || row.name}>
          {who}
          <Where row={row} />
        </span>
        <span className="rbi-what">
          {sub && <span className="rbi-sub">{sub}</span>}
          <span className="rbi-line">{line}</span>
          {row.group === "starts" && row.cost ? <span className="rbi-cost">{row.cost}</span> : null}
          {!stopped && <NextLine row={row} />}
        </span>
        {stopped ? (
          <Icon name="st-paused" size={16} label="Stopped" />
        ) : row.group === "working" || row.group === "helpers" ? (
          <Icon name="st-working" size={16} label={stateWord("working")} />
        ) : (
          <span />
        )}
        <span className="rbi-act">
          <RowButton row={row} />
        </span>
      </div>
    </li>
  );
}

// ---- the page ------------------------------------------------------------------------

export type RunningByItselfProps = {
  /** The answer to draw (tests, the dev sheet); else the live one. */
  data?: RunningAnswer | null;
  /** The route row open at first (tests, a link). */
  initialOpen?: string;
};

/** Routes › Running by itself: the head with Stop all, then the four groups. */
export function RunningByItself({ data: given, initialOpen = "" }: RunningByItselfProps) {
  const live = useUnattended();
  const data = given !== undefined ? given : live.data;
  const groups = useRunning();
  const { data: instances } = useInstances();
  const plans = useFlightPlans().data;
  const [open, setOpen] = useState(initialOpen);
  const [asking, setAsking] = useState(false);
  const rows = data?.rows || [];
  const byGroup = useMemo(() => groupRows(rows), [rows]);
  const items = useMemo(() => [...groups.needs, ...groups.working], [groups]);
  const byTitle = useMemo(() => new Map((instances || []).map((i: Instance) => [i.title, i])), [instances]);
  const n = liveCount(rows);
  const firstCard = groups.needs.find((x) => x.card)?.title || "";
  const parts = data?.parts;
  // A session picked in the sidebar (lib/routesPick): its row opens and
  // comes into view; with no row here, its Route tab shows its route.
  const focus = useRunningFocus();
  useEffect(() => {
    if (!focus.title || data === undefined) return;
    const title = focus.title;
    useRunningFocus.setState({ title: "" });
    const row = pickedRow(rows, title);
    if (!row) {
      if (given === undefined) {
        useUi.getState().setView("grid");
        openFlightTab(title);
      }
      return;
    }
    if (row.group === "route" && row.state === "running" && itemFor(row, items)) setOpen(row.id);
    setTimeout(() => document.querySelector(`[data-row="${CSS.escape(row.id)}"], li[data-session="${CSS.escape(title)}"]`)?.scrollIntoView?.({ block: "nearest" }), 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus.n, data === undefined]);

  // "Stop all…" asked for from the top box: this page's own confirm, once
  // the list is read (the numbers in it are the ones Stop all acts on).
  const stopAsked = useStopAllAsk((s) => s.asked > s.done);
  useEffect(() => {
    if (!stopAsked || data === undefined) return;
    useStopAllAsk.setState((s) => ({ done: s.asked }));
    if (parts && parts.total > 0) setAsking(true);
    else if (data !== null) toast("Nothing is running by itself, so there is nothing to stop.", { icon: "st-idle" });
  }, [stopAsked, data, n, parts]);

  return (
    <section className="rp-col rp-running rl rbi" aria-label="Running by itself">
      <div className="rbi-top">
        <h1 className="rp-title">
          Running by itself <span className="rp-count">{n}</span>
        </h1>
        {(parts?.total || 0) > 0 && (
          <Button size="sm" variant="secondary" onClick={() => setAsking(true)}>
            {"Stop all " + parts!.total + "…"}
          </Button>
        )}
      </div>
      <p className="rp-line">{HEAD_LINE}</p>
      {data === null && <p className="rp-line rbi-off">The list couldn't be read. It tries again every few seconds.</p>}
      {/* A computer of yours whose rows can't be read is said, never passed
          over: the list is everything only when this says nothing. */}
      {(data?.computers || []).map((c) => (
        <p key={c.key} className="rp-line rbi-off rbi-computer" data-computer={c.key}>
          <Icon name="device" size={12} /> {c.line}
        </p>
      ))}
      {data === undefined ? null : !rows.length ? (
        data === null ? null : <Empty icon="route" title="Nothing is running by itself" line="Routes, schedules and agents that work without you show up here, each with its Stop." />
      ) : (
        RUN_GROUPS.filter((g) => byGroup[g].length).map((g) => (
          <div key={g} className="rl-group" data-group={g}>
            <h2 className="rp-group">
              {RUN_GROUP_LABEL[g]} <span className="rp-count">{liveCount(byGroup[g])}</span>
            </h2>
            <ul className="rl-rows">
              {byGroup[g].map((row) => {
                const item = g === "route" && row.state === "running" ? itemFor(row, items) : null;
                if (!item) return <PlainRow key={row.id} row={row} />;
                return (
                  <RunRow
                    key={row.id}
                    item={item}
                    inst={byTitle.get(item.title)}
                    open={open === row.id}
                    onToggle={() => setOpen((t) => (t === row.id ? "" : row.id))}
                    primary={item.title === firstCard}
                    instances={instances || []}
                    plans={plans}
                    extra={<RowButton row={row} />}
                    note={row.next ? <div className="rbi-note"><NextLine row={row} /></div> : undefined}
                  />
                );
              })}
            </ul>
          </div>
        ))
      )}
      {asking && parts && (
        <Confirm
          title={stopAllTitle(parts.total)}
          body={stopAllLines(data).map((l) => (
            <span key={l} className="rbi-stop-line">
              {l}
            </span>
          ))}
          verb={"Stop all " + parts.total}
          // "Cancel", not "Keep it": it keeps several things running, and
          // "it" read as one (judge 6 newcomer, words read twice).
          keepLabel="Cancel"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            void stopAll(parts.total, parts.working);
          }}
        />
      )}
    </section>
  );
}
