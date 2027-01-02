/** Routes › Running by itself (SPEC §7.2, §7.4; T-045): a calm list of every
 * session on a route, its decision inline and above the steps.
 *
 *   Needs you       a session on a route that waits on you: its compact card
 *                   (headline · Look at · [No] [Yes]) under its line
 *   Working         on a route and moving by itself
 *   Finished today  a route that reached its last stop today
 *
 * A row is ONE line (the owner, 29 Dec: "the routes page looks busy"):
 * agent logo · session · the route's chip (it opens the switch menu,
 * grid/PaneRouteStrip) · where it is now ("Step 2 of 5 · Run the tests") ·
 * what is next (Running by itself's "then push, by itself") · since when
 * ("for 12 min", lib/lineTime). No drawing of the stops on a shut row.
 * Clicking a row opens its full line (96 px pitch, left-aligned) with the
 * FULL card above it: a failed stop's four actions, Please fix it · Run
 * it again · Skip this stop · Stop here… (Friendly words) [OD-51]. Nothing
 * that needs you is drawn below the steps. A finished route's row has "Run
 * it again" (a menu: where it stopped, the beginning, a stop) and its stops
 * "Run again from here"; a live route's stops can change for this session
 * only (RouteActions, T-167).
 *
 * A session on one of the four built-in lane routes (Commit · Push · Open a
 * PR · Merge when green, T-042) has no flight: the lane is its route, and it
 * is listed like any other.
 *
 * The cards are the Needs you stack's own (lib/decisions `decisionCards`,
 * from the same caches) and a press goes the stack's way
 * (lib/decisionsRun `runDecision`): nothing here talks to the server a new
 * way. */

import { useMemo, useState, type MouseEvent, type ReactNode } from "react";
import type { Instance, OutboxWaiting } from "../../api/types";
import { Icon } from "../../icons";
import { askingOf } from "../../lib/ask";
import { pushedDialog } from "../../lib/askPush";
import { logAnswer } from "../../lib/answerLog";
import { ROUTE_LABEL, routeOfLane, type Lane } from "../../lib/autopilot";
import { openBehaviors } from "../../lib/behaviorsFocus";
import { openScheduledRun } from "../work/ScheduledTab";
import { cardFace, type FaceButton, type FaceRow } from "../../lib/cardFace";
import { serverKeysFor, useServerCards } from "../../lib/outwardKeys";
import { useCardWordSet } from "../../lib/cardWords";
import { bandOf, decisionCards, titlesToRead, type DecisionCard as Card, type DecisionOp } from "../../lib/decisions";
import { runDecision } from "../../lib/decisionsRun";
import { notSentToast } from "../../lib/deckSend";
import { isLive, skippedWords, stripDots, type Flight, type FlightPlan, type FlightRow } from "../../lib/flights";
import { jumpFlight, refreshFlights, stepRetry, stepSkip } from "../../lib/flightsApi";
import { routeLineOf } from "../../lib/routeLine";
import { routeClock } from "../../lib/lineTime";
import { STATE_WORDS } from "../../lib/stateWords";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { refreshInstances, useFlightKinds, useFlightPlans, useFlights, useInstances, useTestPlans } from "../../state/queries";
import { useOutbox } from "../../state/runs";
import { useUi } from "../../state/store";
import { DecisionCard } from "../decisions/DecisionCard";
import { RouteChip, laneRouteOf } from "../grid/PaneRouteStrip";
import { openSession } from "../outbox/WaitingRow";
import { useReviewQuery } from "../todo/review/data";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Empty } from "../ui/Empty";
import { ProgressLine } from "./ProgressLine";
import { RunAgainButton, runAgainFrom, sessionOnlyEdits } from "./RouteActions";
import { IdeasRunningRow } from "../work/IdeasTab";
import "./runningList.css";

// ---- the groups (pure, for tests) ----------------------------------------------

export type RunGroup = "needs" | "working" | "finished";

export const GROUP_LABEL: Record<RunGroup, string> = {
  needs: "Needs you",
  working: "Working",
  finished: "Finished today",
};

export const GROUPS: readonly RunGroup[] = ["needs", "working", "finished"];

/** One row of the list. */
export type RunItem = {
  title: string;
  group: RunGroup;
  /** The agent's provider id ("" unknown: the session is gone). */
  agent: string;
  /** The device it runs on ("" this one). */
  device: string;
  /** The route's name. */
  route: string;
  /** The session row's brief of its flight (live routes). */
  row: FlightRow | null;
  /** The flight itself, when the flights list has it. */
  flight: Flight | null;
  /** The lane route it is on, "" for a saved route. */
  lane: Lane | "";
  /** Its decision, the stack's own card ("Needs you" only). */
  card: Card | null;
  /** When its route finished (epoch s; "Finished today" only). */
  finished: number;
};

export type RunSources = {
  instances: readonly Instance[] | null | undefined;
  flights: readonly Flight[] | null | undefined;
  cards: readonly Card[] | null | undefined;
  /** The clock (ms). */
  now: number;
};

/** Midnight this morning, local time, in epoch seconds. */
export function startOfToday(nowMs: number): number {
  const d = new Date(nowMs);
  d.setHours(0, 0, 0, 0);
  return d.getTime() / 1000;
}

const WAITS_ON_YOU = new Set(["halted", "waiting_you", "paused"]);

/** Every session on a route, grouped: Needs you, Working, Finished today.
 * Each session is in one group, once. */
export function runningGroups(src: RunSources): Record<RunGroup, RunItem[]> {
  const out: Record<RunGroup, RunItem[]> = { needs: [], working: [], finished: [] };
  const flights = src.flights || [];
  const byId = new Map(flights.map((f) => [f.id, f]));
  const cardOf = new Map<string, Card>();
  // What waits on you: an ask, a route's stop, a stop or failure (the stack's
  // Needs you and Stopped bands). Finished work to check is not a route's
  // decision: that session's route is still at work.
  for (const c of src.cards || []) if (c.title && !c.group && bandOf(c) !== "check" && !cardOf.has(c.title)) cardOf.set(c.title, c);
  const seen = new Set<string>();
  const finished: RunItem[] = [];
  for (const inst of src.instances || []) {
    const row = inst.flight && inst.flight.id && isLive(inst.flight) ? inst.flight : null;
    const lane = row ? "" : laneRouteOf(inst);
    if (!row && !lane) continue;
    const card = cardOf.get(inst.title) || null;
    const run = inst.autopilot?.state || "";
    const item: RunItem = {
      title: inst.title,
      group: "working",
      agent: inst.program || "",
      device: inst.device || "",
      route: row ? row.plan_name : ROUTE_LABEL[lane as Lane],
      row,
      flight: row ? byId.get(row.id) || null : null,
      lane,
      card,
      finished: 0,
    };
    if (lane && run === "done" && !card) {
      // A lane route that reached its rung: finished (the run keeps no time).
      finished.push({ ...item, group: "finished" });
    } else if (card || (row && WAITS_ON_YOU.has(row.state)) || (lane && run === "halted")) {
      out.needs.push({ ...item, group: "needs" });
    } else out.working.push(item);
    seen.add(inst.title);
  }
  // Routes that reached their last stop today, newest first, one a session.
  const since = startOfToday(src.now);
  const byTitle = new Map((src.instances || []).map((i) => [i.title, i]));
  const done = flights.filter((f) => f.state === "done" && f.session && (f.finished || 0) >= since).sort((a, b) => (b.finished || 0) - (a.finished || 0));
  for (const f of done) {
    if (seen.has(f.session)) continue;
    seen.add(f.session);
    const inst = byTitle.get(f.session);
    finished.push({
      title: f.session,
      group: "finished",
      agent: inst?.program || "",
      device: inst?.device || "",
      route: f.plan_name,
      row: null,
      flight: f,
      lane: "",
      card: null,
      finished: f.finished || 0,
    });
  }
  out.finished = finished;
  // The longest wait first: the card that has waited longest is the oldest.
  out.needs.sort((a, b) => (a.card?.since || Infinity) - (b.card?.since || Infinity));
  return out;
}

/** The page's number: the sessions on a route now (Needs you + Working),
 * the same number the Running tab carries. */
export function runningCount(groups: Record<RunGroup, RunItem[]>): number {
  return groups.needs.length + groups.working.length;
}

/** "finished at 14:32". */
export function finishedWords(at: number): string {
  if (!at) return "finished";
  const d = new Date(at * 1000);
  return "finished at " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
}

const LANE_DOES: Record<Lane, string> = {
  leave: "",
  commit: "Commits when the agent is done",
  push: "Pushes when the agent is done",
  pr: "Opens a PR when the agent is done",
  merge: "Merges when the checks are green",
};

/** Where a route is now, in words: "Step 2 of 5 · Run the tests", led by
 * its state when it is parked ("Step 1 of 2 · Failed · Run the tests"). */
export function runWhere(f: Flight | FlightRow | null | undefined): string {
  if (!f) return "";
  const title = "steps" in f ? f.steps[f.cursor]?.title || "" : f.step?.title || "";
  const lead =
    f.state === "paused" ? STATE_WORDS.paused.label : f.state === "halted" ? STATE_WORDS.halted.label : f.state === "waiting_you" ? STATE_WORDS.your_step.label : "";
  return [stripDots(f), lead, title].filter((x) => x.trim()).join(" · ");
}

/** A lane route's one line when it has no flight to draw. */
export function laneWords(inst: Pick<Instance, "autopilot"> | undefined, lane: Lane): string {
  const run = inst?.autopilot;
  if (run?.state === "done") return "Done";
  if (run?.state === "halted") return run.reason ? "Stopped: " + run.reason : "Stopped";
  return LANE_DOES[lane] || ROUTE_LABEL[lane];
}

// ---- pressing a card -------------------------------------------------------------

/** What a press of the face does: the op to run, or a door to open. */
export type PressPlan =
  | { kind: "op"; op: DecisionOp; text: string; revive: boolean }
  | { kind: "open"; tab?: string }
  | { kind: "behaviors"; plan: string }
  | { kind: "canvas" }
  | { kind: "scheduled"; key: string }
  | { kind: "off"; why: string };

/** The plan for pressing `b` on `card` with the words `words` (a note form's,
 * "" none). Mirrors the stack's own `exec`, minus the deck's flight. */
export function pressPlan(card: Card, b: FaceButton | FaceRow, words = ""): PressPlan {
  const note = (b as FaceButton).note;
  const text = words ? (note?.prefix || "") + words : "";
  if (note?.then === "end_route" && text) return { kind: "op", op: { op: "flight", verb: "cancel" }, text, revive: false };
  const r = b.run;
  const act = (a: Card["approve"], op = a.op): PressPlan => (op ? { kind: "op", op, text, revive: !!a.revive } : { kind: "off", why: a.why || "Not something this card can do" });
  switch (r.do) {
    case "approve":
      if (!card.approve.op && card.approve.opens) return { kind: "open", tab: card.kind === "plan" ? "map" : undefined };
      if (card.approve.op?.op === "verify" && card.approve.op.act === "open") return { kind: "behaviors", plan: card.approve.op.plan };
      return act(card.approve);
    case "reject":
      return act(card.reject);
    case "say":
      return card.steer.op ? { kind: "op", op: card.steer.op, text: text || r.text, revive: false } : { kind: "off", why: card.steer.why || "Nothing to say here" };
    case "pick":
      return { kind: "op", op: { op: "answer", key: r.key }, text: "", revive: false };
    case "open":
    case "popup":
      return { kind: "open" };
    case "diff":
      return { kind: "open", tab: "diff" };
    case "stop":
      // A failed stop's own dialog: its Route tab (the card opens it itself).
      return { kind: "open", tab: "flight" };
    case "verify_open":
      return card.verifyOpen?.op?.op === "verify" ? { kind: "behaviors", plan: card.verifyOpen.op.plan } : { kind: "off", why: "No checks to open" };
    case "scheduled":
      return { kind: "scheduled", key: r.key };
    case "end_route":
      return { kind: "op", op: { op: "flight", verb: "cancel" }, text, revive: false };
    case "route":
      return { kind: "op", op: { op: "flight", verb: r.verb }, text, revive: false };
    case "op":
      return { kind: "op", op: r.op, text, revive: false };
    case "canvas":
      return { kind: "canvas" };
  }
}

function openIt(title: string, tab?: string) {
  openSession(title, tab);
  useUi.getState().setView("grid");
}

/** Carry out a press: the stack's run, a toast for what went and why not. */
function press(card: Card, b: FaceButton | FaceRow, words: string, inst: Instance | undefined) {
  const plan = pressPlan(card, b, words);
  if (plan.kind === "off") return void toast(plan.why);
  if (plan.kind === "open") return card.title ? openIt(card.title, plan.tab) : undefined;
  if (plan.kind === "behaviors") return openBehaviors({ planId: plan.plan });
  if (plan.kind === "canvas") return card.title ? useUi.getState().showSky(card.title) : undefined;
  if (plan.kind === "scheduled") return openScheduledRun(plan.key);
  const word = b.label.replace(/…$/, "");
  const name = card.title ? windowName(card.title) : "";
  toast(word + (name ? " — " + name : ""));
  let why = "";
  void runDecision(card, plan.op, {
    text: plan.text,
    revive: plan.revive,
    dialog: pushedDialog(askingOf(inst || {})),
    loadedAt: Date.now(),
    onFail: (w) => (why = w),
    onDone: (o) => o.line && toast(o.line),
  }).then((ok) => {
    if (ok) {
      logAnswer({ title: card.title, want: card.want, answer: word, key: card.key, from: "list" });
      // The row moves on at once, not at the next push.
      void refreshInstances();
      void refreshFlights();
    } else if (why) toast(notSentToast(name, why), { error: true });
  });
}

// ---- the data ----------------------------------------------------------------------

/** The cards the stack would show, from the same caches. A prompt is read
 * from what the session row carried (no second read here). */
function useCards(instances: readonly Instance[] | undefined, flights: Flight[] | null | undefined): Card[] {
  const { data: outbox } = useOutbox();
  const { data: plans } = useTestPlans();
  const { data: reviews } = useReviewQuery();
  return useMemo(() => {
    const insts = instances || [];
    const base = { instances: insts, waiting: outbox?.groups?.waiting as OutboxWaiting[] | undefined, flights, testPlans: plans?.plans };
    const byTitle = new Map(insts.map((i) => [i.title, i]));
    const dialogs: Record<string, ReturnType<typeof pushedDialog> | null> = {};
    for (const t of titlesToRead(base)) dialogs[t] = pushedDialog(askingOf(byTitle.get(t) || {}));
    return decisionCards({ ...base, dialogs, reviews, closed: null, gone: new Set() });
  }, [instances, outbox, flights, plans, reviews]);
}

/** The list's groups, live. */
export function useRunning(): Record<RunGroup, RunItem[]> {
  const { data: instances } = useInstances();
  const { data: flights } = useFlights();
  const cards = useCards(instances, flights);
  // The minute is enough for "today".
  const minute = Math.floor(Date.now() / 60_000);
  return useMemo(() => runningGroups({ instances, flights, cards, now: minute * 60_000 }), [instances, flights, cards, minute]);
}

// ---- the rows ------------------------------------------------------------------------

function stop(e: MouseEvent) {
  e.stopPropagation();
}

export type RowProps = {
  item: RunItem;
  inst: Instance | undefined;
  open: boolean;
  onToggle(): void;
  /** The first decision on screen keeps the filled Yes (SPEC §6.7). */
  primary: boolean;
  instances: readonly Instance[];
  plans: readonly FlightPlan[] | null | undefined;
  /** Running by itself (RunningByItself, T-184): its Stop button, at
   * the row's right end (inside the actions while the row is open). */
  extra?: ReactNode;
  /** …and what happens next, in the row's line after where it is. */
  note?: ReactNode;
};

export function RunRow({ item, inst, open, onToggle, primary, instances, plans, extra, note }: RowProps) {
  const kinds = useFlightKinds().data;
  const wordSet = useCardWordSet();
  const served = useServerCards();
  const face = useMemo(() => (item.card ? cardFace(item.card, wordSet, serverKeysFor(item.card, served)) : null), [item.card, wordSet, served]);
  const line = useMemo(() => (item.flight ? routeLineOf({ flight: item.flight, kinds }) : item.row ? routeLineOf({ row: item.row }) : null), [item.flight, item.row, kinds]);
  const lanePlan = item.lane ? (plans || []).find((p) => p.id === routeOfLane(item.lane)) || null : null;
  const chip =
    item.group === "finished" ? undefined : (
      <span onClick={stop}>
        <RouteChip
          title={item.title}
          current={{ id: item.lane ? routeOfLane(item.lane) : item.flight?.plan_id || "", name: item.route, line }}
        />
      </span>
    );
  const name = windowName(item.title);
  const fid = item.flight?.id || item.row?.id || "";

  const card = (size: "compact" | "full"): ReactNode =>
    item.card && face ? (
      <DecisionCard
        card={item.card}
        face={face}
        size={size}
        primary={primary}
        instances={instances}
        onPress={(b, words) => press(item.card as Card, b, words || "", inst)}
        onOpen={() => openIt(item.title)}
      />
    ) : null;

  // An open lane route with no saved route to draw: its one line.
  const laneStrip = item.lane ? (
    <div className="pl pl-strip rl-lane">
      <div className="pl-strip-row">
        <span className="pl-chip">{chip}</span>
        <span className="pl-words">{laneWords(inst, item.lane)}</span>
      </div>
    </div>
  ) : null;

  // Where it is, what is next, since when: words, never a drawing.
  const where = item.lane ? laneWords(inst, item.lane) : runWhere(item.flight || item.row);
  const clock = item.group === "finished" ? null : routeClock(item.flight);

  return (
    <li className={"rl-row rl-" + item.group + (open ? " rl-open" : "")} data-session={item.title} data-group={item.group}>
      <div className="rl-head" onClick={onToggle}>
        <AgentLogo agent={item.agent} size={16} />
        <button type="button" className="rl-name" aria-expanded={open} title={open ? "Close its line" : "Open its full line"} onClick={(e) => (stop(e), onToggle())}>
          {name}
          {item.device && <span className="rl-device"> · on {item.device}</span>}
        </button>
        <div className="rl-what">
          {item.group === "finished" ? <span className="rl-route">{item.route}</span> : chip}
          {item.group !== "finished" && where && <span className="rl-where">{where}</span>}
          {item.group !== "finished" && note}
          {clock && (
            <span className="rl-since" title={clock.title}>
              {clock.text}
            </span>
          )}
          {item.group === "finished" && <span className="rl-when">{finishedWords(item.finished)}</span>}
          {item.group === "finished" && item.flight && skippedWords(item.flight) ? (
            <span className="rl-skipped">{skippedWords(item.flight)}</span>
          ) : null}
        </div>
        <span className="rl-acts" onClick={stop}>
          {item.group === "finished" && <RunAgainButton flight={item.flight} />}
          {open && (
            <Button size="sm" variant="quiet" onClick={() => openIt(item.title)}>
              Open
            </Button>
          )}
          {extra}
        </span>
        <Icon name={open ? "chev-u" : "chev-d"} size={12} className="rl-chev" />
      </div>
      {!open && item.group === "needs" && item.card && (
        <div className="rl-body">
          <div className="rl-card" onClick={stop}>
            {card("compact")}
          </div>
        </div>
      )}
      {open && (
        <div className="rl-full" onClick={stop}>
          {item.lane ? (
            <>
              {item.card && <div className="pl-card">{card("full")}</div>}
              {lanePlan ? <ProgressLine size="full" plan={lanePlan} kinds={kinds || null} chip={chip} /> : laneStrip}
            </>
          ) : (
            <ProgressLine
              size="full"
              flight={item.flight}
              row={item.flight ? null : item.row}
              kinds={kinds || null}
              chip={chip}
              cardSlot={card("full")}
              onRunAgain={fid && item.group !== "finished" ? (stepId) => void stepRetry(fid, stepId) : undefined}
              onSkip={fid && item.group !== "finished" ? (stepId) => void stepSkip(fid, stepId) : undefined}
              onJump={fid && item.group !== "finished" ? (stepId) => void jumpFlight(fid, stepId, item.title) : undefined}
              onRunAgainFrom={item.group === "finished" ? runAgainFrom(item.flight) : undefined}
              sessionOnly={item.group !== "finished" ? sessionOnlyEdits(item.flight, kinds) : undefined}
            />
          )}
        </div>
      )}
    </li>
  );
}

// ---- the list ------------------------------------------------------------------------

export type RunningListProps = {
  /** The row open at first (tests, a link). */
  initialOpen?: string;
};

/** Routes › Running by itself: the head, then Needs you · Working · Finished
 * today. */
export function RunningList({ initialOpen = "" }: RunningListProps) {
  const groups = useRunning();
  const { data: instances } = useInstances();
  const plans = useFlightPlans().data;
  const [open, setOpen] = useState(initialOpen);
  const byTitle = useMemo(() => new Map((instances || []).map((i) => [i.title, i])), [instances]);
  const n = runningCount(groups);
  const any = GROUPS.some((g) => groups[g].length);
  const firstCard = groups.needs.find((x) => x.card)?.title || "";
  return (
    <section className="rp-col rp-running rl" aria-label="Running by itself">
      <h1 className="rp-title">
        Running by itself <span className="rp-count">{n}</span>
      </h1>
      <p className="rp-line">Every session on a route, on all your computers. Click a row for its whole route.</p>
      {!any ? (
        <Empty icon="route" title="No session is on a route" line="Pick a route where work starts, or on a pane." />
      ) : (
        GROUPS.filter((g) => groups[g].length).map((g) => (
          <div key={g} className="rl-group" data-group={g}>
            <h2 className="rp-group">
              {GROUP_LABEL[g]} <span className="rp-count">{groups[g].length}</span>
            </h2>
            <ul className="rl-rows">
              {groups[g].map((item) => (
                <RunRow
                  key={item.title}
                  item={item}
                  inst={byTitle.get(item.title)}
                  open={open === item.title}
                  onToggle={() => setOpen((t) => (t === item.title ? "" : item.title))}
                  primary={item.title === firstCard}
                  instances={instances || []}
                  plans={plans}
                />
              ))}
            </ul>
          </div>
        ))
      )}
      {/* Ideas, while "Start ideas by themselves" is on (T-054; T-184 folds
          it into its Starts by itself group). */}
      <IdeasRunningRow />
    </section>
  );
}
