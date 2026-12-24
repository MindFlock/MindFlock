/** One route line, as every size of `components/routes/ProgressLine` draws it
 * (SPEC §7.4). Pure: it reads the saved route and the flight status and says
 * which stops there are, what colour each one is, which one is current and
 * the words around them. The three sizes (dots, strip, full) all draw THIS
 * list, so a route reads the same everywhere: same stops, same count.
 *
 * The stops come from `lib/flightDiagram` (`flightStops` for a route that
 * runs, `flywayDiagram` for a saved one), so the line and the canvas agree on
 * titles, states, loops and parallel stops; a Loop draws no stop of its own
 * (it is lifted off the line, as on the canvas) and puts "↺ ×3" on the stop
 * it repeats from. Where the route is, in words, is `lineWhere`'s.
 *
 * Colour (SPEC §4.3): done green · the current stop in its state colour
 * (amber when it needs you, red when it failed, the text colour while it
 * works) · to come in `--border` grey · skipped grey too, struck through.
 * Every stop is solid: there is no hollow, outlined or bold kind. */
import {
  flightStops,
  flywayDiagram,
  liftLoops,
  lineWhere,
  liveNote,
  loopPillTitle,
  receiptOf,
  type Diagram,
  type DiagramEdge,
  type DiagramNode,
  type DiagramNodeState,
  type LoopMark,
} from "./flightDiagram";
import type { Flight, FlightRow, FlightState, FlightStep, StepKindDef } from "./flights";
import { stopIconName, type IconName } from "../icons";

/** The three sizes (SPEC §7.4). */
export type LineSize = "dots" | "strip" | "full";

/** A stop's colour: `done` green, `working` the text colour, `attn` amber,
 * `danger` red, `skipped` and `future` grey (skipped the darker grey). */
export type StopTone = "done" | "working" | "attn" | "danger" | "skipped" | "future";

/** Fixed geometry (SPEC §7.2, §7.4), in px. */
export const PITCH = 96;
export const DISC = 28;
export const HALO = 4;
export const DOT = 5;
export const DOT_GAP = 3;
export const DOTS_MAX = 9;
export const SEGMENT_H = 6;
/** The widest a full line runs: the content column. */
export const COLUMN = 800;

export interface RouteStop {
  /** Unique on the line. */
  key: string;
  /** The step the stop acts on (a group's or a parallel column's first). */
  stepId: string;
  /** Its first and last step's index in the route's steps (a group or a
   * column of parallel stops covers several). */
  index: number;
  last: number;
  title: string;
  glyph: IconName;
  tone: StopTone;
  /** The stop the route is at (the soft ring at full size). */
  current: boolean;
  /** How it stands, in a word: "Done", "Working", "Needs you", "Paused",
   * "Failed", "Skipped", "To come". */
  word: string;
  /** One short status under the stop at full size: "needs you", "2 of 43
   * failed", "skipped"; "" for none. */
  status: string;
  /** What the stop does (its settings in one line, or its live note). */
  detail: string;
  /** Why it stopped (a failed or halted stop). */
  reason: string;
  /** A flown stop's receipt ("312 passed", "PR #291"). */
  receipt: string;
  /** The stop's own last words (the run record's note). */
  output: string;
  /** A halt point: the route pauses before this stop runs. */
  halt: boolean;
  /** A Loop that repeats back from this stop. */
  loop?: LoopMark;
  /** A group: how many stops it holds, and their titles. */
  count?: number;
  inner?: string[];
  /** Stops that run at once: one column, its members stacked. */
  members?: RouteStop[];
}

export interface RouteLine {
  /** The route's name ("Ship it"). */
  name: string;
  /** "flight" a route that runs (or ran), "row" a session row's brief (no
   * stop names but the current one), "saved" a saved route with no run. */
  source: "flight" | "row" | "saved";
  state: FlightState | "saved";
  stops: RouteStop[];
  /** Index into `stops` of the current stop, -1 when none. */
  current: number;
  /** Where the route is, in words (`lineWhere`): "needs you at Push · …". */
  where: string;
  /** Branches, a split or join, or more than one loop: the line draws what
   * it can and offers "Open on the canvas". */
  complex: boolean;
}

// --- Tone ------------------------------------------------------------------

const NODE_TONE: Record<DiagramNodeState, StopTone> = {
  done: "done",
  current: "working",
  perched: "attn",
  paused: "attn",
  halted: "danger",
  failed: "danger",
  skipped: "skipped",
  pending: "future",
  edit: "future",
  session: "future",
};
const CURRENT_STATES: ReadonlySet<DiagramNodeState> = new Set(["current", "perched", "paused", "halted"]);

const WORD: Record<StopTone, string> = {
  done: "Done",
  working: "Working",
  attn: "Needs you",
  danger: "Failed",
  skipped: "Skipped",
  future: "To come",
};

/** One tone for several stops (a group, a column of parallel stops): the
 * most pressing of them — failed, needs you, working — else done when every
 * one has flown, skipped when none was done, else to come. */
export function foldTone(tones: readonly StopTone[]): StopTone {
  for (const t of ["danger", "attn", "working"] as const) if (tones.includes(t)) return t;
  if (tones.length && tones.every((t) => t === "done" || t === "skipped")) return tones.includes("done") ? "done" : "skipped";
  return "future";
}

const clip = (s: string, n: number) => {
  const t = String(s ?? "")
    .replace(/\s+/g, " ")
    .trim();
  return t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t;
};

// --- From a route that runs --------------------------------------------------

function stopOf(n: DiagramNode, f: Pick<Flight, "step_states"> | null, loops: readonly DiagramEdge[]): RouteStop {
  const step = n.step;
  const rec = step && f ? f.step_states?.[step.id] : undefined;
  // A Loop at work (it is deciding, pacing or halted) is drawn on the stop
  // its wire leaves from: that stop is where the route is.
  const lp = loops.find((e) => e.from === n.id && e.via);
  const viaAtWork = lp?.via && CURRENT_STATES.has(lp.via.state);
  const state: DiagramNodeState = viaAtWork ? lp!.via!.state : n.state;
  const tone = NODE_TONE[state];
  const current = CURRENT_STATES.has(state);
  const paused = state === "paused";
  // A halted stop has not flown, so the line reads its receipt itself.
  const receipt = n.receipt || receiptOf(rec?.detail);
  const note = liveNote(rec?.note);
  const status =
    tone === "attn"
      ? paused
        ? "paused"
        : "needs you"
      : tone === "danger" && current
        ? clip(receipt || "failed", 24)
        : tone === "working"
          ? clip(note, 24)
          : tone === "skipped"
            ? "skipped"
            : "";
  const loop = lp?.loop || n.loop;
  return {
    key: n.id,
    stepId: step?.id || n.id,
    index: n.index ?? 0,
    last: n.index ?? 0,
    // The step's own name: under a 96 px stop "Wait for me: …" is too long,
    // and the stop's glyph already says it waits for you.
    title: step?.title?.trim() || n.title,
    glyph: stopIconName(n.icon),
    tone,
    current,
    word: paused ? "Paused" : WORD[tone],
    status,
    detail: n.sub || "",
    reason: n.reason || "",
    receipt,
    output: note,
    halt: !!step?.halt,
    ...(loop ? { loop } : {}),
  };
}

/** Consecutive stops of one group (`step.group.id`) fold into one stop with
 * a count; consecutive parallel stops (`step.parallel.id`) stand in one
 * column. Everything else is a stop of its own. */
function fold(stops: RouteStop[], nodes: readonly DiagramNode[]): RouteStop[] {
  const out: RouteStop[] = [];
  const keyOf = (n: DiagramNode, kind: "group" | "parallel") => (kind === "group" ? n.step?.group?.id : n.parallel?.id) || "";
  // Groups first: a group is one stop, whatever runs inside it.
  const grouped: { stop: RouteStop; node: DiagramNode }[] = [];
  for (let i = 0; i < stops.length; ) {
    const gid = keyOf(nodes[i], "group");
    let j = i + 1;
    while (gid && j < stops.length && keyOf(nodes[j], "group") === gid) j++;
    if (j - i > 1) {
      const part = stops.slice(i, j);
      const tone = foldTone(part.map((s) => s.tone));
      const at = part.find((s) => s.current);
      grouped.push({
        node: { ...nodes[i], parallel: undefined },
        stop: {
          ...part[0],
          key: "group:" + gid,
          last: part[part.length - 1].last,
          title: nodes[i].step?.group?.name || part[0].title,
          tone,
          current: !!at,
          word: at ? at.word : WORD[tone],
          status: at ? at.status : "",
          detail: at ? at.title : part.map((s) => s.title).join(" · "),
          reason: at?.reason || "",
          receipt: "",
          output: at?.output || "",
          halt: part[0].halt,
          count: part.length,
          inner: part.map((s) => s.title),
        },
      });
    } else grouped.push({ stop: stops[i], node: nodes[i] });
    i = j;
  }
  for (let i = 0; i < grouped.length; ) {
    const pid = keyOf(grouped[i].node, "parallel");
    let j = i + 1;
    while (pid && j < grouped.length && keyOf(grouped[j].node, "parallel") === pid) j++;
    if (j - i > 1) {
      const members = grouped.slice(i, j).map((g) => g.stop);
      const tone = foldTone(members.map((s) => s.tone));
      const at = members.find((s) => s.current);
      out.push({
        ...members[0],
        key: "parallel:" + pid,
        last: members[members.length - 1].last,
        title: members.length + " at once",
        tone,
        current: !!at,
        word: at ? at.word : WORD[tone],
        status: at ? at.status : "",
        detail: "",
        reason: members.find((s) => s.reason)?.reason || "",
        receipt: "",
        output: "",
        halt: members[0].halt,
        loop: undefined,
        members,
      });
    } else out.push(grouped[i].stop);
    i = j;
  }
  return out;
}

const COMPLEX_KINDS: ReadonlySet<string> = new Set(["split", "join"]);

function isComplex(steps: readonly Pick<FlightStep, "kind">[], loops: readonly DiagramEdge[]): boolean {
  return steps.some((s) => COMPLEX_KINDS.has(s.kind)) || loops.length > 1;
}

function lineOf(nodes: DiagramNode[], f: Flight | null, steps: readonly FlightStep[], name: string, state: RouteLine["state"], source: RouteLine["source"]): RouteLine {
  const { line, loops } = liftLoops(nodes.filter((n) => n.kind === "stop"));
  const stops = fold(
    line.map((n) => stopOf(n, f, loops)),
    line
  );
  const d: Diagram = { nodes: line, edges: loops, flightId: f?.id || "", mode: "flight", insertFrom: 0 };
  return {
    name,
    source,
    state,
    stops,
    current: stops.findIndex((s) => s.current),
    where: source === "flight" ? lineWhere(d) : "",
    complex: isComplex(steps, loops),
  };
}

/** The line of a route that runs (or ran): the flight record. */
export function routeLineOfFlight(f: Flight, kinds?: readonly StepKindDef[] | null): RouteLine {
  return lineOf(flightStops(f, kinds), f, f.steps, f.plan_name, f.state, "flight");
}

/** The line of a saved route with no run: every stop to come. */
export function routeLineOfPlan(plan: { name: string; steps: FlightStep[] }, kinds?: readonly StepKindDef[] | null): RouteLine {
  return lineOf(flywayDiagram(plan.steps, kinds).nodes, null, plan.steps, plan.name, "saved", "saved");
}

/** The line from a session row's brief (no full flight at hand): one stop
 * per step, only the current one named. Behind the cursor is done, after it
 * to come; the current stop takes its colour from the route's state. */
export function routeLineOfRow(row: FlightRow): RouteLine {
  const total = Math.max(0, Math.floor(Number(row.total) || 0));
  const cursor = Math.floor(Number(row.cursor) || 0);
  const live = row.state === "running" || row.state === "waiting_you" || row.state === "paused" || row.state === "halted";
  const curTone: StopTone =
    row.state === "halted" || row.step?.state === "failed" ? "danger" : row.state === "waiting_you" || row.state === "paused" ? "attn" : "working";
  const stops: RouteStop[] = [];
  for (let i = 0; i < total; i++) {
    const at = live && i === cursor;
    const tone: StopTone = row.state === "done" ? "done" : at ? curTone : i < cursor && row.state !== "ready" ? "done" : "future";
    const word = at && row.state === "paused" ? "Paused" : WORD[tone];
    stops.push({
      key: "row:" + i,
      stepId: at ? row.step?.id || "" : "",
      index: i,
      last: i,
      title: at ? row.step?.title || "" : "",
      glyph: at ? stopIconName(row.step?.kind || "") : "stop-other",
      tone,
      current: at,
      word,
      status: at ? (curTone === "attn" ? (row.state === "paused" ? "paused" : "needs you") : curTone === "danger" ? "failed" : clip(row.step?.note || "", 24)) : "",
      detail: at ? row.step?.note || "" : "",
      reason: at ? row.reason || "" : "",
      receipt: "",
      output: at ? row.step?.note || "" : "",
      halt: false,
    });
  }
  return {
    name: row.plan_name,
    source: "row",
    state: row.state,
    stops,
    current: stops.findIndex((s) => s.current),
    where: "",
    complex: false,
  };
}

/** What feeds a line: a flight (preferred), a session row's brief, or a
 * saved route with no run. */
export type RouteSource =
  | { flight: Flight; kinds?: readonly StepKindDef[] | null }
  | { row: FlightRow }
  | { plan: { name: string; steps: FlightStep[] }; kinds?: readonly StepKindDef[] | null };

export function routeLineOf(src: RouteSource): RouteLine {
  if ("flight" in src) return routeLineOfFlight(src.flight, src.kinds);
  if ("row" in src) return routeLineOfRow(src.row);
  return routeLineOfPlan(src.plan, src.kinds);
}

// --- Words -------------------------------------------------------------------

/** "Step 2 of 5" while it runs; "5 stops" before it starts or for a saved
 * route; "Finished" / "Stopped" once it is over. No running time, ever. */
export function stepWord(line: RouteLine): string {
  const n = line.stops.length;
  if (line.current >= 0) return "Step " + (line.current + 1) + " of " + n;
  if (line.state === "done") return "Finished";
  if (line.state === "cancelled") return "Stopped";
  return n + (n === 1 ? " stop" : " stops");
}

/** The strip's words: "Step 2 of 5 · Run the tests". */
export function stripText(line: RouteLine): string {
  const cur = line.stops[line.current];
  return [stepWord(line), cur?.title || ""].filter(Boolean).join(" · ");
}

/** The lower bar's route item: "Ship it 2/5". */
export function routeShort(line: RouteLine): string {
  const n = line.stops.length;
  const at = line.current >= 0 ? line.current + 1 : line.state === "done" ? n : 0;
  return line.name + " " + at + "/" + n;
}

/** The full line's sentence after the route chip: "Step 3 of 4 · Wait for
 * green CI" and, when a later stop waits on you, " — then it asks you". */
export function fullSentence(line: RouteLine, steps?: readonly Pick<FlightStep, "kind">[] | null): { lead: string; next: string } {
  const lead = stripText(line);
  const cur = line.stops[line.current];
  if (!cur || cur.tone === "attn" || cur.tone === "danger") return { lead, next: "" };
  const later = (steps || []).slice(cur.last + 1);
  return { lead, next: later.some((s) => s.kind === "you") ? "then it asks you" : "" };
}

/** A line's words for a screen reader and a tooltip: "Ship it · Step 2 of 5
 * · Run the tests", with where it is when that says more ("needs you at …"). */
export function lineLabel(line: RouteLine): string {
  const head = [line.name, stripText(line)].filter(Boolean).join(" · ");
  const cur = line.stops[line.current];
  const says = line.where && line.where !== "at " + (cur?.title || "");
  return says ? head + " (" + line.where + ")" : head;
}

/** A Loop's mark on its stop: "↺ ×3", "↺" when it loops until stopped. */
export function loopBadge(m: LoopMark): string {
  return m.times > 0 ? "↺ ×" + m.times : "↺";
}
export const loopBadgeTitle = loopPillTitle;

// --- Geometry ----------------------------------------------------------------

/** The full line's length: (stops − 1) × 96 px, whatever the column. */
export function railWidth(stops: number): number {
  return Math.max(0, stops - 1) * PITCH;
}

/** Which dots show when there are more than nine: a window of nine that
 * keeps the current stop in view, with how many are folded before and after
 * ("+n"). */
export function dotsWindow(line: Pick<RouteLine, "stops" | "current">, max = DOTS_MAX): { start: number; end: number; before: number; after: number } {
  const n = line.stops.length;
  if (n <= max) return { start: 0, end: n, before: 0, after: 0 };
  const start = Math.max(0, Math.min(line.current - (max - 1), n - max));
  return { start, end: start + max, before: start, after: n - start - max };
}

/** Where a too-wide full line scrolls so its current stop is in view:
 * unchanged when it already is, else the stop centred in the view. */
export function scrollLeftFor(current: number, viewWidth: number, scrollLeft: number, stops: number): number {
  if (current < 0 || viewWidth <= 0) return scrollLeft;
  const x = current * PITCH;
  const content = stops * PITCH;
  if (x >= scrollLeft && x + PITCH <= scrollLeft + viewWidth) return scrollLeft;
  return Math.max(0, Math.min(content - viewWidth, Math.round(x - (viewWidth - PITCH) / 2)));
}
