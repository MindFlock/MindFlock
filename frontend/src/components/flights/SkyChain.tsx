/** Round 18 — one chain in the Sky, n8n-style (docs/flights.md "Round 18"):
 * its head tile, its stop tiles at their free positions, the wires between
 * their ports. Presentational plus node drags: the HOST (SkyView) runs every
 * wire drag (`onPortDown`) so a wire can reach another chain, and persists a
 * moved node (`onNodeMove`).
 *
 * The root is positioned by the host at the chain's origin; nodes sit at
 * their chain-local spots (lib/skyGraph), so a node dragged left of / above
 * the origin overflows the root (`overflow: visible`) — `graph.bbox` is the
 * true extent. Every tile is a `role=listitem` (focusable: Enter edits,
 * Delete removes, the context-menu key opens its menu); its ports carry
 * `data-port="in|out"` and `data-node` so the host can hit-test a drop.
 *
 * A node drag: pointer capture on the tile, moved 4 px (screen) before it
 * counts; the preview follows the pointer at chain-local delta = client
 * delta / zoom, snapped to `GRID_SNAP` (Alt: free); release calls
 * `onNodeMove`, Esc cancels. A press without movement is a click
 * (`onSelect`; a head / child / flown tile: `onOpen`).
 *
 * Round 20 (docs/flights.md "Round 20" A, docs/flights-r20-frames.md): a
 * session is a FRAME (SkyLine draws it round the chain), and the head tile is
 * the session's AGENT — the agent icon, its name ("Claude", "Codex", else
 * "Agent"), what it is doing now, its state chip, the bird. A sub-session
 * (a `child` / `branch` node) draws as a small frame of its own: its name on
 * the frame's bar, its agent tile inside (state, bird), and its own chain as
 * a strip of mini stops when it flies one (`subFrames`). The graph gives each
 * sub-frame its box (`subFrameSize` through `ChainGraphOpts.big`). */

import { useCallback, useEffect, useMemo, useRef, useState, type JSX, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import type { Instance, TestPlan } from "../../api/types";
import type { BehaviorsMark, BirdPerch, Diagram, DiagramEdge, DiagramNode } from "../../lib/flightDiagram";
import { atHaltPoint, leftWord, loopIdlePill, loopPill, loopPillTitle, reasonAfterTitle, sessionDiagram, withBehaviors } from "../../lib/flightDiagram";
import { isLive, youItems, type Flight, type StepKindDef } from "../../lib/flights";
import { SIGN_IN_LABEL, verifyOf, verifyWord, type SessionTone } from "../../lib/sessionState";
import { STATE_WORDS, toneOf } from "../../lib/stateWords";
import { railChipWords } from "../../lib/railChip";
import { waitChip, waitWhyOf } from "../../lib/waitWhy";
import { stateWord, waitWord } from "../../words";
import { stateChipClass } from "../ui/StateChip";
import { behaviorSummary, nextNeedingYou, planForSession } from "../../lib/behaviors";
import { findPlan, useBehaviorsFocus, type BehaviorsTarget } from "../../lib/behaviorsFocus";
import { removePlan } from "../../lib/verifyActions";
import { useTestPlans } from "../../state/queries";
import { BehaviorsCard } from "../behaviors/BehaviorsCard";
import { Confirm } from "../ui/Confirm";
import { DialogIsland } from "./DialogIsland";
import { StopMenu, type SkyMenuItem } from "./StopMenu";
import { agentName } from "../../lib/agentNames";
import { firstLine } from "../../lib/format";
import { taskLineOf } from "../sidebar/TaskLine";
import { windowName } from "../../lib/windowName";
import { BIRD_W, HEAD_ID, NODE_H, NODE_W, TILE, canFollow, chainColor, inPortOf, isBranchRow, moveNodes, snapPos, type ChainGraph, type GraphNode, type GraphWire } from "../../lib/skyGraph";
import { chainOrder, isStopNode, type ClickMods } from "../../lib/skySelect";
import type { Pos } from "../../lib/skyLayout";
import { haltMark } from "../../lib/stopEditing";
import { ASK_TILE_W, askRoom } from "../../lib/stopAsks";
import { riskTitle } from "../../lib/stopRisk";
import { BirdMarker } from "./Bird";
import { TileIcon, nodeFamily } from "./StopIcons";
import "./FlywayCanvas.css";
import "./SkyChain.css";
import { Icon } from "../../icons";

/** The keys that open a focused element's menu: ContextMenu, or Shift+F10. */
export function isMenuKey(e: { key: string; shiftKey: boolean; ctrlKey?: boolean; metaKey?: boolean; altKey?: boolean }): boolean {
  return e.key === "ContextMenu" || (e.key === "F10" && e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey);
}

export interface SkyChainProps {
  graph: ChainGraph;
  /** The sky's zoom (pills and handles stay screen-sized). */
  zoom: number;
  /** The selected node (a diagram node id) and the Sky's multi-selection. */
  selected?: string | null;
  highlighted?: ReadonlySet<string>;
  /** Nodes lit as a wire's possible drop (the host's drag under way), and
   * the one under the pointer. */
  targets?: ReadonlySet<string>;
  over?: string | null;
  bird?: BirdPerch | null;
  /** A tile pressed (select), double-clicked / Enter (edit), a head or a
   * child opened, a stop removed (Delete), a node's menu (right-click, at
   * the pointer in client px). */
  onSelect?(n: DiagramNode): void;
  onEdit?(n: DiagramNode): void;
  onOpen?(n: DiagramNode): void;
  onRemove?(n: DiagramNode): void;
  onMenu?(n: DiagramNode, at: { clientX: number; clientY: number }): void;
  /** A click on a stop or group tile, for the host's multi-selection
   * (lib/skySelect `clickSelect`): with Ctrl/⌘ or Shift it is only that —
   * the tile is not opened; a plain click is told too (it sets the anchor,
   * clears the selection), after its own `onSelect`. `order` is the chain's
   * boxes in flying order (`chainOrder`), what Shift ranges along. */
  onModSelect?(n: DiagramNode, mods: ClickMods, order: string[]): void;
  /** The selection (`highlighted`) dragged by one of its tiles and dropped
   * on another tile of this chain: they move right after `target`'s stop
   * (null: the head — to the front). Without it, or dropped elsewhere, the
   * tiles just keep their new spots (`onNodeMove`, each). */
  onSelectionDrop?(target: DiagramNode | null): void;
  /** A loop pill pressed (open the Loop) — `via` is the Loop node. */
  onLoopPill?(via: DiagramNode): void;
  /** A node dragged to a new spot (chain-local, snapped) — on release. */
  onNodeMove?(node: GraphNode, pos: Pos): void;
  /** A port (or the trailing +) pressed: the host takes the drag from here. */
  onPortDown?(node: GraphNode, side: "in" | "out", e: PointerEvent<HTMLElement>): void;
  /** The trailing + clicked without a drag: the palette after the last node. */
  onPlus?(after: GraphNode | null): void;
  /** A chain with no session (n8n's trigger button): ▶ on the left of its
   * first stop runs it; while it runs the same button stops it. `starting`:
   * pressed and not started yet — the ▶ waits, its title the `label`. */
  run?: { running: boolean; starting?: boolean; label: string; onRun(): void; onStop(): void } | null;
  /** Extra content in or under a tile (a perch's Done / Skip …). */
  renderInBox?(n: DiagramNode): ReactNode;
  /** A node drawn open instead of as a tile (an open sub-session's card):
   * its content, else null for the tile. The graph gives it the room
   * (`ChainGraphOpts.big`). */
  renderOpen?(n: DiagramNode): ReactNode;
  /** The head tile's own content (the session's chip, ⋯) — the host's. */
  renderHead?(): ReactNode;
  /** The agent's product name ("Claude"): the head tile's hover, now that
   * its label is the step (`agentStep`). */
  agentName?: string;
  className?: string;
  /** The kinds list (`GET /api/flights/kinds`): a tile's family colour
   * follows the server's `family`; without it, StopIcons' own map. */
  kinds?: readonly StepKindDef[] | null;
  /** A loop pill pressed down (before its click): the host may start a
   * re-aim drag from here (`onLoopTo` on the classic canvas). */
  onPillDown?(via: DiagramNode, e: PointerEvent<HTMLElement>): void;
  /** Round 20: each sub-session's frame (by its title): its agent's name and
   * its own chain's stops (`subFramesOf`). Without one, the frame still draws
   * ("Agent", no strip). */
  subFrames?: Readonly<Record<string, SubFrame>>;
}

// --- Round 20: agents and frames -------------------------------------------------

/** The agent's name on its tile: the provider's product name, short
 * ("Claude", "Codex"), else "Agent". */
export function agentTitle(provider?: string | null, program?: string | null): string {
  const p = String(provider || "").trim();
  // A session with no agent (a plain shell — the default session when no stop
  // needs one): it is a place, the tile says "Shell".
  const shell = (s: string) => /^(bash|zsh|sh|fish|dash|ksh)$/.test(s.trim().split(/\s+/)[0]?.split("/").pop() || "");
  if (shell(String(program || "")) || shell(p)) return "Shell";
  return p ? agentName(p).replace(/ Code$/, "") : "Agent";
}

/** A stop the AGENT works (an Agent stop, a route's first task), not the
 * route: its icon is the stop's kind (lib/flightDiagram `TASK_ICON`). */
const AGENT_STOP_ICONS: ReadonlySet<string> = new Set(["agent", "task"]);

/** The agent tile's label (UX unity pass 2, judge M8): the step the agent
 * is on, never the CLI's name on every tile ("Claude" told nothing; it
 * stays in the tile's hover and accessible name). While a route has the
 * agent work one of its stops (an Agent stop running, or a failed stop it
 * went back to fix), that stop's name; otherwise the agent's state in the
 * table's own words (lib/stateWords, judge pass 2 M3): Working, Permission
 * or Question, Offline, Idle — never a second vocabulary ("Working on it",
 * "Waiting for a prompt", "Not running"). A route parked at a Push or a
 * Wait for me is the route's step, not the agent's: its tile and the bird
 * say so, and the agent tile does not repeat it. `chip` is the session's
 * chip label (lib/sessionState): "Permission" asks for permission. */
export function agentStep(
  row: (Pick<Instance, "activity" | "status" | "sleeping"> & Partial<Pick<Instance, "waiting_for_memory">>) | null | undefined,
  nodes?: readonly Pick<DiagramNode, "kind" | "row" | "state" | "title" | "icon" | "ret">[] | null,
  chip?: string
): string {
  const main = (nodes || []).filter((n) => n.row === "main" && (n.kind === "stop" || n.kind === "group") && n.title);
  const fixing = main.find((n) => n.state === "current" && n.ret?.shown === "fixing");
  if (fixing) return "Fixing " + fixing.title;
  const working = main.find((n) => n.state === "current" && AGENT_STOP_ICONS.has(n.icon));
  if (working) return working.title;
  if (!row) return "Agent";
  // A start the launch gate holds has no agent yet ("Agent closed" read as
  // a crash) and outranks sleep (a held wake): the gate's own chip, the
  // words the rail and the tile say (judge D7).
  if (row.waiting_for_memory) return waitChip(waitWhyOf(row.waiting_for_memory), Number(row.waiting_for_memory.position) || 1);
  if (row.sleeping || row.status === "paused") return stateWord("asleep");
  switch (row.activity) {
    case "working":
      return STATE_WORDS.working.label;
    case "clarify":
      return chip === STATE_WORDS.permission.label ? STATE_WORDS.permission.label : STATE_WORDS.question.label;
    case "limit":
      return waitWord("limit");
    case "offline":
      return STATE_WORDS.offline.label;
    default:
      // "Idle" under a head that says it waits for sign-in (judge 8): the
      // agent can't work until you sign in.
      if (chip === SIGN_IN_LABEL) return chip;
      return agentPassed(main) ? AGENT_DONE : STATE_WORDS.idle.label;
  }
}

/** The agent tile's label once the route is past it: its part is done
 * (judge finding 5). "Idle" there read as the agent's live state on a stop
 * the route had finished with; the tile wears the done check with it. */
export const AGENT_DONE = "Done";

/** The route has gone past the agent: a stop of it is done, or the route
 * stands at a stop that is not the agent's own (a Push, a Wait for me, a
 * failed Command). A route not begun yet has neither. */
export function agentPassed(main: readonly Pick<DiagramNode, "state" | "icon">[]): boolean {
  return main.some((n) => n.state === "done" || (n.state !== "pending" && n.state !== "skipped" && !AGENT_STOP_ICONS.has(n.icon)));
}

/** What the agent is doing now (the agent tile's summary): the task
 * headline (read from its newest meaningful prompt), else the create task,
 * else the last prompt — one line. */
export function agentDoing(row: Pick<Instance, "task_headline" | "last_prompt" | "task"> | null | undefined): string {
  if (!row) return "";
  return firstLine(row.task_headline || row.task || "") || firstLine(row.last_prompt || "");
}

/** One stop of a sub-session's own chain, drawn small inside its frame. */
export interface MiniStop {
  id: string;
  title: string;
  state: string;
  icon: string;
}

export interface SubFrame {
  /** The agent's product name (`agentTitle`): the tile's hover. */
  agent: string;
  /** The tile's label: the worker's purpose (its subtitle everywhere a
   * session is listed), else the step it is on (`agentStep`). */
  label?: string;
  /** Its own chain's stops (empty: it flies none). */
  stops: MiniStop[];
}

/** A sub-frame's bar (its name), the gap under it, a mini stop's square and
 * the strip it sits in, and how many mini stops show before "+n". */
export const SUB_BAR = 22;
/** A sub-frame's bird: its centre this far in from the frame's right edge. */
export const SUB_BIRD_INSET = 18;
export const SUB_PAD = 8;
export const MINI = 18;
export const MINI_GAP = 6;
export const MINI_STRIP = 30;
export const MINI_MAX = 8;
/** A sub-frame without a chain: its bar, the agent tile, name, summary, chip. */
export const SUB_W = NODE_W + 24;
export const SUB_H = SUB_BAR + SUB_PAD + 152;

/** The box a sub-session's frame takes on its parent's chain (plane px): the
 * room for its agent tile, and for its own chain's strip when it flies one. */
export function subFrameSize(sf?: SubFrame | null): { w: number; h: number } {
  const n = Math.min(sf?.stops.length || 0, MINI_MAX + 1);
  if (!n) return { w: SUB_W, h: SUB_H };
  return { w: Math.max(SUB_W, 2 * SUB_PAD + n * MINI + (n - 1) * MINI_GAP), h: SUB_H + MINI_STRIP };
}

const MINI_KINDS: ReadonlySet<string> = new Set(["stop", "group", "rung", "flown"]);

/** Every sub-session's frame under `parent` (rows from /api/instances): its
 * agent's name and its own chain (lib/flightDiagram `sessionDiagram` of the
 * child alone: its flight's stops, or its fast-track's rungs). */
export function subFramesOf(rows: readonly Instance[], parent: string, flights?: readonly Flight[] | null, kinds?: readonly StepKindDef[] | null): Record<string, SubFrame> {
  const out: Record<string, SubFrame> = {};
  for (const k of rows) {
    if (k.parent !== parent || k.title === parent) continue;
    const d = sessionDiagram(rows, k.title, { family: false, flights: flights || undefined, kinds: kinds || undefined });
    const stops = d.mode === "none" ? [] : d.nodes.filter((n) => n.row === "main" && MINI_KINDS.has(n.kind)).map((n) => ({ id: n.id, title: n.title, state: n.state, icon: n.perch ? "perch" : n.icon }));
    const purpose = taskLineOf(k).text;
    out[k.title] = { agent: agentTitle(k.provider || k.program, k.program), label: purpose || agentStep(k, d.nodes), stops };
  }
  return out;
}

/** Every sub-session node's box for `ChainGraphOpts.big` (by node id): its
 * frame, or `open[title]` (an open card's box) when it is open. */
export function subFrameBoxes(nodes: readonly DiagramNode[], frames: Readonly<Record<string, SubFrame>>, open: Readonly<Record<string, { w: number; h: number }>> = {}): Record<string, { w: number; h: number }> {
  const out: Record<string, { w: number; h: number }> = {};
  for (const n of nodes) {
    if (!isSubSession(n)) continue;
    out[n.id] = open[n.session!] || subFrameSize(frames[n.session!]);
  }
  return out;
}

/** Round 20: a session's sub-sessions hang from its AGENT tile (the dashed
 * bus from the agent to each small frame), not from wherever its flight is:
 * every `below` child's split becomes the session node, and the line it was
 * hung across (the stop it hung at → the next) is drawn straight again. A
 * worker spawned at one of the flight's stops (`branch`) keeps its stop —
 * that is where it came from. A rendering view: lib/flightDiagram's own
 * diagram is untouched. */
export function hangFromAgent(d: Diagram): Diagram {
  const me = d.nodes.find((n) => n.kind === "session" && n.row === "main");
  const below = d.nodes.filter((n) => n.kind === "child" && n.row === "below" && n.branch && n.branch.from !== me?.id);
  if (!me || !below.length) return d;
  const moved = new Set(below.map((n) => n.id));
  const hang = below[0].branch!.from;
  const next = below[0].branch!.to;
  const nodes = d.nodes.map((n) => (moved.has(n.id) ? { ...n, branch: { ...n.branch!, from: me.id } } : n));
  const edges: DiagramEdge[] = d.edges.map((e) => (e.kind === "branch" && moved.has(e.to) ? { ...e, from: me.id } : e));
  const nextNode = d.nodes.find((n) => n.id === next);
  if (nextNode && !edges.some((e) => e.from === hang && e.to === next && (e.kind === "line" || e.kind === "add"))) edges.push({ from: hang, to: next, kind: nextNode.kind === "add" ? "add" : "line" });
  return { ...d, nodes, edges };
}

/** A sub-session (or a worker branched off a stop): a small frame. */
export const isSubSession = (n: Pick<DiagramNode, "kind" | "session">) => (n.kind === "child" || n.kind === "branch") && !!n.session;

const MINI_WORD: Record<string, string> = { done: "done", current: "running now", perched: "your step", halted: "halted", paused: "paused", failed: "failed", skipped: "skipped", pending: "to come" };

/** A sub-session's own chain, small: one square per stop, a line through them. */
/** One more item of a chain's list beside its tiles (▶, +, a Loop's pill, a
 * return wire's words, the bird): the chain is a `list`, so every child a
 * reader meets is a `listitem` (SPEC §15.1). `display: contents` keeps the
 * thing it holds placed against the chain, as before. */
function ChainItem({ children }: { children: ReactNode }): JSX.Element {
  return (
    <div role="listitem" className="sky-chain-item">
      {children}
    </div>
  );
}

function MiniChain({ stops }: { stops: readonly MiniStop[] }): JSX.Element {
  const shown = stops.length > MINI_MAX + 1 ? stops.slice(0, MINI_MAX) : stops;
  const more = stops.length - shown.length;
  const at = stops.findIndex((s) => s.state === "current" || s.state === "perched" || s.state === "halted" || s.state === "paused");
  const said = stops.length + (stops.length === 1 ? " stop" : " stops") + (at >= 0 ? ", at “" + stops[at].title + "”" : "");
  return (
    <div className="sky-mini-chain" role="img" aria-label={"Its own route: " + said} title={stops.map((s) => s.title + (MINI_WORD[s.state] ? " — " + MINI_WORD[s.state] : "")).join("\n")}>
      {shown.map((s) => (
        <span key={s.id} className={"sky-mini st-" + s.state} data-mini={s.id}>
          <TileIcon kind={s.icon} size={11} />
        </span>
      ))}
      {more > 0 && <span className="sky-mini sky-mini-more">+{more}</span>}
    </div>
  );
}

const DRAG_MIN = 4;

/** Where a node drag puts its tiles: the lead at its (snapped) spot, a
 * dragged selection's others by the same delta. */
function spotsOf(d: Drag): Map<string, Pos> {
  if (!d.group) return new Map([[d.id, d.pos]]);
  const dx = d.pos.x - d.x0;
  const dy = d.pos.y - d.y0;
  return new Map(d.group.map((m) => [m.id, { x: m.x0 + dx, y: m.y0 + dy }]));
}

const STATE_WORD: Record<string, string> = {
  done: "done",
  current: "running now",
  perched: "your step",
  halted: "halted",
  paused: "paused",
  pending: "to come",
  skipped: "skipped",
  failed: "failed",
  edit: "",
  session: "",
};

const isStopish = (n: DiagramNode) => n.kind === "stop" || n.kind === "group";

/** A tile's second line: a group's "k of n" (and the sub-step it is at), a
 * flown stop's receipt, else the node's summary. */
export function tileSub(n: DiagramNode): string {
  if (n.kind === "group" && n.group) return n.group.done + " of " + n.group.total + (n.group.current ? " · " + n.group.current.title : "");
  if (n.receipt) return n.receipt;
  return n.sub;
}

/** Round 21: why a stop that stops you stopped — the one line under its
 * name on the tile (its full text in the tile's tooltip). A halted stop:
 * the failure, without the stop's own name in front ("CI checks failed: 2
 * of 14 red" under "CI checks" says "Failed: 2 of 14 red"). A stop whose
 * failure was handed to you (`on_fail: you`, its `reason`): "Failed: …". A
 * Wait for me stop: what it asks of you (its text). A stop the route paused
 * at because it is a halt point (round 21b): says so, plainly — nothing
 * failed; one a person paused: "Paused by you". Else nothing. */
/** "Your halt point" read twice (judge 2 N9): say what it did and why. */
export const HALT_POINT_LINE = "Paused here, as you asked";
export const PAUSED_LINE = "Paused by you";
export function stopWhy(n: Pick<DiagramNode, "state" | "title" | "reason" | "step"> & Partial<Pick<DiagramNode, "ask" | "askNote">>): string {
  if (n.state === "halted") return reasonAfterTitle(n.title, n.reason || "", true);
  if (n.state === "perched") {
    const r = String(n.reason || "").trim();
    if (r) return /^failed\b/i.test(r) ? r[0].toUpperCase() + r.slice(1) : "Failed: " + r;
    // A Review out of fix rounds, the perch asking for owed checks: the
    // server's sentence ("2 findings still open after 3 rounds").
    if (n.ask && n.askNote) return n.askNote[0].toUpperCase() + n.askNote.slice(1);
    return String(n.step?.config?.text ?? "").trim();
  }
  if (n.state === "paused") return n.step?.halt ? HALT_POINT_LINE : PAUSED_LINE;
  return "";
}

/** Round 21: the room a stop that stops you takes on the Sky (by node id,
 * for `ChainGraphOpts.big`): its name, its reason line, and under them the
 * buttons (Retry · Skip, then Let the agent fix it; or a Wait for me's
 * ticks and Done · Skip) — the current stop of a live flight only (the one
 * that carries them, FlightStrip `liveBoxParts`). A Verify stop parked on
 * you is the Behaviors tile (its own card), so it stays a tile; halted, it
 * takes Retry / Let the agent fix it / Skip like any other. A reached halt
 * point (round 21b, `atHaltPoint`: the route paused there, nothing failed)
 * — and any stop a person paused the route at — takes the same room for its
 * line and Carry on · Skip. A failure handed to you (waiting with
 * `detail.failed_reason`, Verify stops too) takes a halted stop's room:
 * Retry · Let the agent fix it · Skip. */
export const STOP_TILE_W = 156;
export function stopTileBoxes(
  d: Pick<Diagram, "nodes">,
  flight: (Pick<Flight, "cursor" | "state"> & Partial<Pick<Flight, "steps" | "reason" | "step_states">>) | null | undefined
): Record<string, { w: number; h: number }> {
  const out: Record<string, { w: number; h: number }> = {};
  // Round 5: a stop held by its session wears its remedy (Restart / Start)
  // on its face: a halted stop's room for its line and the button.
  for (const n of d.nodes) if (n.kind === "stop" && n.held) out[n.id] = { w: STOP_TILE_W, h: NODE_H + (n.held.remedy ? 40 : 16) };
  const haltPoint = !!flight?.steps && atHaltPoint(flight as Pick<Flight, "steps" | "cursor" | "state" | "reason" | "step_states">);
  if (!flight || (flight.state !== "halted" && flight.state !== "waiting_you" && flight.state !== "paused" && !haltPoint)) return out;
  for (const n of d.nodes) {
    if (n.kind !== "stop" || n.index !== flight.cursor) continue;
    const handed = n.state === "perched" && !!(n.step && flight.step_states?.[n.step.id]?.detail?.failed_reason);
    if (n.state === "halted" || n.state === "paused" || handed) out[n.id] = { w: STOP_TILE_W, h: NODE_H + 40 };
    else if (n.state === "perched" && !n.behaviors && n.step?.kind !== "verify")
      out[n.id] = {
        w: n.ask ? ASK_TILE_W : STOP_TILE_W,
        h: NODE_H + 24 + 21 * youItems(n.step).length + askRoom(n.ask, n.step ? flight.step_states?.[n.step.id]?.detail : undefined),
      };
  }
  return out;
}

/** What a screen reader says for a tile. */
export function tileLabel(n: DiagramNode, head = false): string {
  if (head) return (n.title || "Agent") + (n.chip ? " — " + n.chip.label : "") + (n.sub ? ", " + n.sub : "");
  const word = STATE_WORD[n.state] ?? "";
  const sub = tileSub(n);
  return n.title + (word ? " — " + word : "") + (n.by === "agent" ? " by the agent" : "") + (sub ? ", " + sub : "") + (n.reason ? " (" + n.reason + ")" : "");
}

/** What a screen reader says for the derived Verify tile (or the Verify stop
 * standing in for it). */
export function behaviorsLabel(n: Pick<DiagramNode, "kind" | "title">, bh: BehaviorsMark): string {
  return (n.kind === "behaviors" ? "Verify" : n.title) + " — " + bh.status + (bh.short !== bh.status ? ", " + bh.short : "");
}

interface Drag {
  id: string;
  /** A selection dragged together: every tile's id and start (the lead's
   * too); its spots follow the lead's snapped delta. */
  group?: Array<{ id: string; x0: number; y0: number }>;
  /** The tile it would drop on (a selection's move), "" none. */
  over?: string;
  pointer: number;
  sx: number;
  sy: number;
  x0: number;
  y0: number;
  live: boolean;
  pos: Pos;
}

export function SkyChain(p: SkyChainProps): JSX.Element {
  const [drag, setDrag] = useState<Drag | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const justDragged = useRef(false);
  const plusPress = useRef<{ pointer: number; sx: number; sy: number; sent: boolean } | null>(null);

  const rootRef = useRef<HTMLDivElement | null>(null);
  const g = useMemo(() => (drag?.live ? moveNodes(p.graph, spotsOf(drag)) : p.graph), [p.graph, drag]);
  const head = g.head;
  const all = g.headNode ? [g.headNode, ...g.nodes] : g.nodes;
  const byId = new Map(all.map((n) => [n.id, n]));
  const zoom = p.zoom > 0 ? p.zoom : 1;
  const headNodeId = head.node?.id;
  const isSel = (n: GraphNode) => !!p.selected && (p.selected === n.id || (n.id === HEAD_ID && p.selected === headNodeId));
  const firstStop = g.nodes.find((n) => n.node.row === "main") || null;

  const activate = (n: GraphNode) => {
    if (justDragged.current) return;
    if (n.id !== HEAD_ID && n.node.behaviors) p.onOpen?.(n.node);
    // Round 21: a halted stop's click opens its Details (the right-click's
    // Details) — what happened, and what to do, in one press.
    else if (n.id !== HEAD_ID && n.node.state === "halted" && n.node.kind === "stop" && p.onEdit) p.onEdit(n.node);
    else if (n.id !== HEAD_ID && isStopish(n.node)) p.onSelect?.(n.node);
    else p.onOpen?.(n.node);
  };
  const edit = (n: GraphNode) => (p.onEdit ? p.onEdit(n.node) : p.onSelect?.(n.node));

  // --- Node drag ---------------------------------------------------------------
  // Every tile moves (the owner: "I should be able to drag every block
  // around") — stops, groups, and sub-sessions / workers hung under them.
  const draggable = (n: GraphNode) => !!p.onNodeMove && n.id !== HEAD_ID && (isStopish(n.node) || isBranchRow(n.node));
  const endDrag = (commit: boolean) => {
    const d = dragRef.current;
    dragRef.current = null;
    setDrag(null);
    if (!d) return;
    if (d.live) {
      justDragged.current = true;
      setTimeout(() => (justDragged.current = false), 0);
      if (!commit) return;
      // A selection dropped on another tile: it moves in the chain, not on the plane.
      if (d.group && d.over && p.onSelectionDrop) {
        const t = d.over === HEAD_ID ? null : p.graph.nodes.find((x) => x.id === d.over);
        if (t !== undefined) return p.onSelectionDrop(t ? t.node : null);
      }
      for (const [id, pos] of spotsOf(d)) {
        const n = p.graph.nodes.find((x) => x.id === id);
        if (n && (pos.x !== n.x || pos.y !== n.y)) p.onNodeMove?.(n, pos);
      }
    }
  };
  /** The tile of this chain under the pointer a dragged selection may drop
   * on: the head (to the front) or a stop / group after which a stop may go,
   * never one of the selection's own. "" none. */
  const dropAt = (x: number, y: number, mine: ReadonlySet<string>): string => {
    const root = rootRef.current;
    if (!root || typeof document === "undefined" || typeof document.elementsFromPoint !== "function") return "";
    for (const el of document.elementsFromPoint(x, y)) {
      const tile = el.closest("[data-node]");
      if (!tile || !root.contains(tile)) continue;
      const id = tile.getAttribute("data-node") || "";
      if (mine.has(id)) continue;
      if (id === HEAD_ID) return id;
      const n = p.graph.nodes.find((m) => m.id === id);
      return n && isStopNode(id) && canFollow(n.node, p.graph.insertFrom ?? 0) ? id : "";
    }
    return "";
  };
  const onDown = (e: PointerEvent<HTMLDivElement>, n: GraphNode) => {
    if (e.button !== 0 || !draggable(n)) return;
    if ((e.target as HTMLElement).closest("button, input, textarea, a, [data-port], [data-no-drag]")) return;
    e.stopPropagation();
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* a synthetic event has no pointer to capture */
    }
    // A tile of the selection drags the whole selection along.
    const group = p.highlighted?.has(n.id) ? p.graph.nodes.filter((m) => p.highlighted!.has(m.id) && draggable(m)).map((m) => ({ id: m.id, x0: m.x, y0: m.y })) : undefined;
    const d: Drag = { id: n.id, pointer: e.pointerId, sx: e.clientX, sy: e.clientY, x0: n.x, y0: n.y, live: false, pos: { x: n.x, y: n.y }, ...(group ? { group } : {}) };
    dragRef.current = d;
    setDrag(d);
  };
  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current;
    if (!d || d.pointer !== e.pointerId) return;
    const dx = e.clientX - d.sx;
    const dy = e.clientY - d.sy;
    if (!d.live && Math.hypot(dx, dy) < DRAG_MIN) return;
    const over = d.group && p.onSelectionDrop ? dropAt(e.clientX, e.clientY, new Set(d.group.map((m) => m.id))) : "";
    const next: Drag = { ...d, live: true, pos: snapPos({ x: d.x0 + dx / zoom, y: d.y0 + dy / zoom }, e.altKey), ...(d.group ? { over } : {}) };
    dragRef.current = next;
    setDrag(next);
  };
  const onUp = (e: PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current;
    if (!d || d.pointer !== e.pointerId) return;
    endDrag(e.type === "pointerup");
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>, n: GraphNode) => {
    if (e.key === "Escape" && dragRef.current) {
      e.preventDefault();
      endDrag(false);
      return;
    }
    if (e.target !== e.currentTarget) return;
    if (e.key === "Enter") {
      e.preventDefault();
      if (n.id !== HEAD_ID && isStopish(n.node)) edit(n);
      else p.onOpen?.(n.node);
    } else if (e.key === " ") {
      e.preventDefault();
      activate(n);
    } else if ((e.key === "Delete" || e.key === "Backspace") && n.id !== HEAD_ID && isStopish(n.node) && p.onRemove) {
      e.preventDefault();
      p.onRemove(n.node);
    } else if (isMenuKey(e) && p.onMenu) {
      // The ContextMenu key or Shift+F10: the tile's right-click menu, at the tile.
      e.preventDefault();
      e.stopPropagation();
      const r = e.currentTarget.getBoundingClientRect();
      p.onMenu(n.node, { clientX: r.left, clientY: r.bottom });
    }
  };

  const portDown = (e: PointerEvent<HTMLElement>, n: GraphNode, side: "in" | "out") => {
    if (e.button !== 0) return;
    e.stopPropagation();
    p.onPortDown?.(n, side, e);
  };

  // --- Pieces --------------------------------------------------------------------
  const port = (n: GraphNode, side: "in" | "out", wired: boolean) => {
    const live = side === "in" ? n.inPort : n.outPort;
    if (!live && !wired) return null;
    const cls = "sky-port sky-port-" + side + (live ? "" : " sky-port-off");
    const title =
      side === "in"
        ? "Drag from here to pull this stop and the ones after it off into a route of their own"
        : n.id === HEAD_ID
          ? "Drag from here to wire it to a stop, another route or empty space"
          : "Drag from here: drop on an earlier stop or the agent to loop, on empty space to add a stop";
    return live ? (
      <span className={cls} data-port={side} data-node={n.id} title={title} onPointerDown={(e) => portDown(e, n, side)} />
    ) : (
      <span className={cls} aria-hidden="true" />
    );
  };

  const wiredIn = new Set(g.wires.filter((w) => w.kind !== "add").map((w) => w.to));
  const wiredOut = new Set(g.wires.map((w) => w.from));

  const birdOn = (() => {
    const b = p.bird;
    if (!b) return null;
    const id = b.nodeId === headNodeId ? HEAD_ID : b.nodeId;
    return byId.get(id) || null;
  })();

  const tile = (n: GraphNode) => {
    const isHead = n.id === HEAD_ID;
    const dn = n.node;
    // The head of a session's chain is its AGENT (round 20); a sub-session is
    // a small frame round its own agent tile.
    const isAgent = isHead && head.kind === "session";
    const sub_ = !isHead && isSubSession(dn);
    const frame = sub_ ? p.subFrames?.[dn.session!] : undefined;
    const fam = nodeFamily(dn, p.kinds);
    const halt = isHead ? null : haltMark(dn);
    // The Behaviors tile, or the Verify stop standing in for it (docs/behaviors.md §1).
    const bh = isHead ? undefined : dn.behaviors;
    const bhTile = !isHead && dn.kind === "behaviors";
    // A stop that stops you says why under its name, in its sub's place.
    const why = isHead || bh || sub_ ? "" : stopWhy(dn);
    const sub = isHead ? head.sub : bh ? bh.short : why ? "" : tileSub(dn);
    // A route's stop (a folded group of them, a lane's rung) draws as a solid dot in
    // its state's colour (SPEC §4.3, §7.4): done green, the current one in
    // its state colour, to come grey. The agent, a handoff, a sub-session
    // and the Verify tile stay tiles.
    const dot = !isHead && !sub_ && !bh && (dn.kind === "stop" || dn.kind === "group" || dn.kind === "rung");
    // The session's agent tile once the route is past it (`agentStep` says
    // Done): the done check, as on a finished stop (judge finding 5).
    const headDone = isHead && head.kind === "session" && head.title === AGENT_DONE;
    const cls = [
      "sky-node",
      isHead ? "sky-head sky-head-" + head.kind : "sky-node-" + dn.kind,
      isAgent ? "sky-agent" : "",
      headDone ? "is-agent-done" : "",
      sub_ ? "sky-subframe" : "",
      bh ? "sky-behaviors is-" + bh.tone : "",
      "st-" + dn.state,
      "sky-fam-" + fam,
      dot ? "is-dot" : "",
      // A session-like tile (the head, a sub-session, a worker) wears its
      // session's state: working glows, asking is gold.
      dn.chip ? "tone-" + dn.chip.tone : "",
      dn.kind === "group" ? "is-group" : "",
      dn.perch ? "is-perch" : "",
      // Held by its session (agent offline / limited): no working glow.
      !isHead && dn.held ? "is-held" : "",
      // Its failure is with the agent (its return wire is lit).
      !isHead && dn.ret?.shown === "fixing" && dn.state === "current" ? "is-fixing" : "",
      n.inPort || n.outPort ? "" : "is-fixed",
      isSel(n) ? "is-selected" : "",
      p.highlighted?.has(n.id) || (isHead && headNodeId && p.highlighted?.has(headNodeId)) ? "is-highlighted" : "",
      p.targets?.has(n.id) ? "is-target" : "",
      // The agent tile as a wire's drop (a Loop back to the agent).
      isAgent && p.targets?.has(n.id) ? "is-agent-target" : "",
      p.over === n.id || (drag?.live && drag.over === n.id) ? "is-over" : "",
      drag?.live && (drag.id === n.id || drag.group?.some((m) => m.id === n.id)) ? "is-dragging" : "",
      draggable(n) ? "is-draggable" : "",
    ]
      .filter(Boolean)
      .join(" ");
    const said = sub_
      ? "Sub-session " + dn.title + " — its agent" + (frame ? " (" + frame.agent + ")" : "") + (dn.chip ? " " + dn.chip.label.toLowerCase() : "") + (sub ? ", " + sub : "")
      : bh
        ? behaviorsLabel(dn, bh)
        : (isAgent ? "Agent: " : "") + tileLabel(isHead ? { ...dn, title: head.title, sub: head.sub } : dn, isHead);
    const opened = !isHead && p.renderOpen ? p.renderOpen(dn) : null;
    if (opened)
      return (
        <div key={n.id} role="listitem" className="sky-node sky-node-open" data-node={n.id} data-diagram-node={dn.id} aria-label={said} style={{ transform: `translate(${n.x}px, ${n.y}px)`, width: n.w, height: n.h }}>
          {opened}
        </div>
      );
    return (
      <div
        key={n.id}
        role="listitem"
        tabIndex={0}
        className={cls}
        data-node={n.id}
        data-diagram-node={dn.id}
        aria-label={said}
        aria-current={isSel(n) ? "true" : undefined}
        title={isHead ? undefined : bh ? dn.title + " — " + bh.status + (bh.short !== bh.status ? " · " + bh.short : "") + " — click to open them here" : sub_ ? dn.title + " — click its agent to open it here" : dn.reason ? dn.title + " — " + dn.reason : why ? dn.title + " — " + why : sub || dn.summary ? dn.title + " — " + [sub, dn.summary !== sub ? dn.summary : ""].filter(Boolean).join(" · ") : dn.title}
        style={{
          transform: `translate(${n.x}px, ${n.y}px)`,
          width: n.w,
          height: n.h,
          ...(isHead ? { ["--sky-head-color" as string]: head.color } : {}),
          ...(sub_ ? { ["--sky-sub-color" as string]: chainColor(dn.session) } : {}),
        }}
        data-agent={isAgent || sub_ ? "" : undefined}
        onPointerDown={(e) => onDown(e, n)}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onClick={(e) => {
          if ((e.target as HTMLElement).closest("[data-port], [data-no-drag], button")) return;
          // Ctrl/⌘ or Shift on a stop: the selection's, nothing opens.
          const box = !isHead && isStopNode(n.id) && !!p.onModSelect;
          const mods = { ctrl: e.ctrlKey || e.metaKey, shift: e.shiftKey };
          if (box && (mods.ctrl || mods.shift)) {
            if (!justDragged.current) p.onModSelect!(dn, mods, chainOrder(p.graph.nodes.map((m) => ({ id: m.id, index: m.node.index }))));
            return;
          }
          activate(n);
          if (box && !justDragged.current) p.onModSelect!(dn, {}, []);
        }}
        onDoubleClick={(e) => {
          if (isHead || !isStopish(dn) || !p.onEdit) return;
          if ((e.target as HTMLElement).closest("button, input, textarea, a, [data-port]")) return;
          e.preventDefault();
          edit(n);
        }}
        onKeyDown={(e) => onKey(e, n)}
        onContextMenu={(e) => {
          if (!p.onMenu) return;
          e.preventDefault();
          e.stopPropagation();
          p.onMenu(dn, { clientX: e.clientX, clientY: e.clientY });
        }}
      >
        {sub_ && (
          <div className="sky-subframe-bar" title={dn.title}>
            {/* Round 21b: its identity colour, only as this dot. */}
            <span className="sky-sub-dot" aria-hidden="true" />
            {dn.title}
          </div>
        )}
        <div className="sky-tile" style={{ width: TILE, height: TILE }}>
          <span className="sky-tile-icon">
            {/* A finished stop is a solid green dot with a check (SPEC §7.4);
                every other stop keeps its kind's glyph on its state's dot. */}
            {dot && dn.state === "done" ? (
              <Icon name="check" size={16} />
            ) : (
              <TileIcon kind={isAgent || sub_ ? "agent" : isHead ? (head.kind === "trigger" ? "handoff" : "session") : bh ? "behaviors" : dn.perch ? "perch" : dn.icon} size={dot ? 16 : 18} />
            )}
          </span>
          {isHead && head.kind !== "none" && <span className="sky-head-dot" aria-hidden="true" />}
          {bhTile && bh && (bh.tone === "ok" || bh.tone === "bad") && (
            <span className={"sky-badge " + (bh.tone === "ok" ? "sky-badge-done" : "sky-badge-failed")} aria-hidden="true">
              {bh.tone === "ok" ? <Icon name="check" size={12} /> : "!"}
            </span>
          )}
          {((!isHead && !dot && dn.state === "done") || headDone) && (
            <span className="sky-badge sky-badge-done" aria-hidden="true">
              <Icon name="check" size={12} />
            </span>
          )}
          {!isHead && !dot && dn.state === "failed" && (
            <span className="sky-badge sky-badge-failed" aria-hidden="true">
              !
            </span>
          )}
          {halt && (
            <span className="sky-badge sky-badge-halt" title={halt.title} aria-label={halt.title} role="img">
              <Icon name={halt.glyph} size={12} />
            </span>
          )}
          {!isHead && dn.when && (
            <span className="sky-badge sky-badge-if" title={"Only when " + dn.when} aria-label={"Only when " + dn.when} role="img">
              if
            </span>
          )}
          {/* A sub-frame's bus lands on its frame, not on a port. */}
          {!sub_ && port(n, "in", wiredIn.has(n.id))}
          {!sub_ && port(n, "out", wiredOut.has(n.id))}
          {!isHead && dn.risk && dn.risk.length > 0 && (
            <span className="sky-risk" title={riskTitle(dn.risk)} role="img" aria-label={"Touches: " + riskTitle(dn.risk)} data-risk={dn.risk.join(" ")}>
              {dn.risk.map((t) => (
                <i key={t} className={"sky-risk-" + t} />
              ))}
            </span>
          )}
        </div>
        <div className="sky-node-title" title={isHead && p.agentName ? p.agentName + " — " + head.title : sub_ && frame ? frame.agent + (frame.label ? " — " + frame.label : "") : undefined}>
          {isHead ? head.title : sub_ ? frame?.label || frame?.agent || "Agent" : dn.title}
        </div>
        {sub && <div className="sky-node-sub">{sub}</div>}
        {why && (
          <div className="sky-node-reason" title={why}>
            {why}
          </div>
        )}
        {!isHead && dn.by === "agent" && (
          // A Ship stop the agent did itself: who did it, under the receipt.
          <div className="sky-node-by" title="The agent did this itself — the route found it already done">
            <TileIcon kind="agent" size={11} /> by the agent
          </div>
        )}
        {!isHead && dn.until && (dn.state === "current" || dn.state === "paused" || dn.state === "halted") ? <Countdown until={dn.until} /> : null}
        {isHead ? (
          <div className="sky-head-extra" data-no-drag>
            {p.renderHead ? p.renderHead() : dn.chip ? <span className={"sky-head-chip " + stateChipClass(toneOf(dn.chip.tone as SessionTone), "sm")} title={dn.chip.label}>{railChipWords(dn.chip.label).chip}</span> : null}
          </div>
        ) : bhTile ? (
          // Derived, not a stop: no Done / Skip, only its ⋯ (its right-click too).
          p.onMenu && (
            <div className="sky-node-extra" data-no-drag>
              <button
                type="button"
                className="fl-icon-btn sky-bh-more"
                aria-label="Actions for these behaviors"
                title="What you can do with these behaviors"
                onClick={(e) => {
                  e.stopPropagation();
                  const r = e.currentTarget.getBoundingClientRect();
                  p.onMenu?.(dn, { clientX: r.left, clientY: r.bottom });
                }}
              >
                <Icon name="more" size={14} />
              </button>
            </div>
          )
        ) : dn.chip && !isStopish(dn) ? (
          // A sub-session / worker: its state, always (the owner: "I should be
          // able to see the states of the sub-sessions, always").
          <div className="sky-node-extra">
            <span className={"sky-head-chip " + stateChipClass(toneOf(dn.chip.tone as SessionTone), "sm")} title={dn.chip.label}>
              {railChipWords(dn.chip.label).chip}
            </span>
          </div>
        ) : (
          p.renderInBox && <div className="sky-node-extra" data-no-drag>{p.renderInBox(dn)}</div>
        )}
        {sub_ && frame && frame.stops.length > 0 && <MiniChain stops={frame.stops} />}
        {!isHead && dn.chip && !isStopish(dn) && (dn.chip.tone === "working" || dn.chip.tone === "attention") && (
          // Its own lane (judge M8: it drew over the frame's name, "p̶ush-certs"):
          // a sub-frame's bird perches on the frame's top edge at its right
          // end, above the bar, whose name keeps clear of that corner.
          <BirdMarker tone={dn.chip.tone === "working" ? "working" : "you"} x={sub_ ? n.w - SUB_BIRD_INSET : n.w / 2} y={0} size={18} label={dn.title + " — " + dn.chip.label} className="sky-kid-bird" />
        )}
      </div>
    );
  };

  const wireClass = (w: GraphWire) => {
    const to = byId.get(w.to)?.node;
    const live = (w.kind === "line" || w.kind === "head" || w.kind === "fan") && to && (to.state === "current" || to.state === "perched");
    // The bus down to a sub-session's frame is dashed (round 20).
    const bus = w.kind === "fan" && !!to && isSubSession(to) && isBranchRow(to);
    return ["sky-wire", "sky-wire-" + w.kind, bus ? "sky-wire-bus" : "", w.done ? "is-done" : "", live ? "is-live" : "", w.loop ? "sky-loop-" + w.loop.state : "", w.ret ? "sky-ret-" + w.ret.shown : ""].filter(Boolean).join(" ");
  };

  const b = g.bbox;
  const plusAfter = g.plus ? byId.get(g.plus.after) || null : null;
  const socket = head.kind === "none" && firstStop && !p.run?.running ? inPortOf(firstStop) : null;

  return (
    <div
      ref={rootRef}
      className={"sky-chain" + (p.className ? " " + p.className : "") + (drag?.live ? " is-dragging-node" : "") + (p.run && socket ? " has-run" : "") + (p.targets && p.targets.size ? " is-wiring" : "")}
      style={{ position: "relative", width: Math.max(0, b.x + b.w), height: Math.max(0, b.y + b.h), ["--sky-chain-color" as string]: head.color }}
      data-chain={g.key}
      data-flight={g.flightId || undefined}
      data-head={head.kind}
      role="list"
      aria-label={(head.kind === "session" ? "Route in " + (head.session ? windowName(head.session) : head.title) : head.kind === "trigger" ? head.title : "Route with no session yet") + " — drag a stop to move it, drag a port to wire it"}
    >
      <svg className="sky-wires" aria-hidden="true" focusable="false" style={{ left: b.x, top: b.y }} width={Math.max(1, b.w)} height={Math.max(1, b.h)} viewBox={`${b.x} ${b.y} ${Math.max(1, b.w)} ${Math.max(1, b.h)}`}>
        {g.wires.map((w) => (
          <path key={w.id} className={wireClass(w)} d={w.d} data-wire={w.kind} data-from={w.from} data-to={w.to} />
        ))}
        {/* A return wire (a Loop, a stop going back to the agent) ends in an arrowhead. */}
        {g.wires.map((w) => (w.arrow ? <path key={"arrow:" + w.id} className={wireClass(w) + " sky-wire-arrow"} d={w.arrow} data-arrow={w.id} /> : null))}
        {socket && <path className="sky-wire sky-wire-socket" d={`M ${socket.x - 16} ${socket.y} H ${socket.x}`} />}
      </svg>
      {all.map(tile)}
      {socket && firstStop && (
        <span
          className={"sky-socket" + (p.targets?.has(firstStop.id) ? " is-target" : "") + (p.over === firstStop.id ? " is-over" : "")}
          style={{ left: socket.x - 24, top: socket.y }}
          data-port="in"
          data-node={firstStop.id}
          data-socket=""
          // A target for a dragged wire only (a pointer's; the keyboard runs
          // the route with ▶): not one of the list's items.
          aria-hidden="true"
          title="Wire a session's out port here to run it"
        />
      )}
      {p.run && firstStop && (() => {
        const at = inPortOf(firstStop);
        const r = p.run;
        return (
          <ChainItem>
          <button
            type="button"
            className={"sky-run fl-icon-btn" + (r.running ? " is-running" : "") + (r.starting ? " is-starting" : "")}
            // One affordance, not two circles: the ▶ sits where the empty
            // socket does (the socket shows again only while something is
            // dragged that could land there — SkyChain.css `.has-run`).
            style={{ left: at.x - 24, top: at.y }}
            data-no-drag
            disabled={!r.running && !!r.starting}
            aria-busy={r.starting || undefined}
            aria-label={r.label}
            title={r.label}
            onPointerDown={(e) => e.stopPropagation()}
            onClick={(e) => {
              e.stopPropagation();
              if (r.running) r.onStop();
              else r.onRun();
            }}
          >
            <Icon name={r.running ? "stop" : "play"} size={12} />
          </button>
          </ChainItem>
        );
      })()}
      {g.plus && (
        <ChainItem>
        <button
          type="button"
          className="sky-plus fl-icon-btn"
          style={{ left: g.plus.at.x, top: g.plus.at.y }}
          data-port="out"
          data-node={g.plus.after}
          data-plus=""
          aria-label="Add a stop after this one — or drag to wire it"
          title="Add a stop (drag to wire it somewhere)"
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            e.stopPropagation();
            plusPress.current = { pointer: e.pointerId, sx: e.clientX, sy: e.clientY, sent: false };
          }}
          onPointerMove={(e) => {
            const pr = plusPress.current;
            if (!pr || pr.sent || pr.pointer !== e.pointerId || !plusAfter) return;
            if (Math.hypot(e.clientX - pr.sx, e.clientY - pr.sy) < DRAG_MIN) return;
            pr.sent = true;
            p.onPortDown?.(plusAfter, "out", e as unknown as PointerEvent<HTMLElement>);
          }}
          onPointerUp={() => {
            const pr = plusPress.current;
            if (pr?.sent) {
              justDragged.current = true;
              setTimeout(() => (justDragged.current = false), 0);
            }
            plusPress.current = null;
          }}
          onPointerCancel={() => (plusPress.current = null)}
          onClick={(e) => {
            e.stopPropagation();
            if (justDragged.current) return;
            p.onPlus?.(plusAfter);
          }}
        >
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" focusable="false">
            <path d="M6 1.5v9M1.5 6h9" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
        </ChainItem>
      )}
      {g.wires.map((w) => {
        if (w.kind !== "loop" || !w.loop) return null;
        const m = w.loop;
        const v = w.via;
        const text = loopPill(m) || loopIdlePill(m, v);
        const idle = !loopPill(m);
        const title = (m.state === "pending" && m.runs === 0 ? "Loop: " + (v?.sub || text) : loopPillTitle(m)) + (v ? " — click to change it" : "");
        const cls = ["sky-loop-pill", "sky-loop-" + m.state, v ? "st-" + v.state : "", v && p.selected === v.id ? "is-selected" : ""].filter(Boolean).join(" ");
        const style = { left: w.mid.x, top: w.mid.y };
        return v ? (
          // A span with a button's role, as the classic canvas's pill is.
          <ChainItem key={"pill:" + w.id}>
          <span
            role="button"
            tabIndex={0}
            className={cls}
            style={style}
            data-node={v.id}
            data-pill=""
            title={title}
            aria-label={title}
            onPointerDown={(e) => {
              if (e.button !== 0) return;
              e.stopPropagation();
              p.onPillDown?.(v, e);
            }}
            onClick={(e) => {
              e.stopPropagation();
              p.onLoopPill?.(v);
            }}
            onContextMenu={(e) => {
              if (!p.onMenu) return;
              e.preventDefault();
              e.stopPropagation();
              p.onMenu(v, { clientX: e.clientX, clientY: e.clientY });
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                p.onLoopPill?.(v);
              } else if ((e.key === "Delete" || e.key === "Backspace") && p.onRemove) {
                e.preventDefault();
                p.onRemove(v);
              }
            }}
          >
            {idle && <><Icon name="stop-loop" size={12} />{" "}</>}{text}
          </span>
          </ChainItem>
        ) : (
          <ChainItem key={"pill:" + w.id}>
          <span className={cls} style={style} title={title} aria-label={title} role="img">
            {idle && <><Icon name="stop-loop" size={12} />{" "}</>}{text}
          </span>
          </ChainItem>
        );
      })}
      {g.wires.map((w) =>
        w.label ? (
          // The words on a return wire: why it goes back (quiet), or the real
          // reason and round while the agent fixes it. Plane-sized, inside its
          // own run (lib/skyGraph `wireLabel`).
          <ChainItem key={"label:" + w.id}>
          <span
            className={"sky-ret-label sky-ret-label-" + w.kind + (w.ret ? " sky-ret-" + w.ret.shown : w.loop ? " sky-loop-" + w.loop.state : "")}
            style={{ left: w.label.at.x, top: w.label.at.y, maxWidth: w.label.w }}
            data-label={w.id}
            title={w.label.title}
            aria-label={w.label.title}
            role="img"
          >
            {w.label.text}
          </span>
          </ChainItem>
        ) : null,
      )}
      {birdOn && p.bird && <ChainItem><BirdMarker tone={p.bird.tone} x={birdOn.x + birdOn.w / 2} y={birdOn.y} size={BIRD_W} label={"The route is at “" + (birdOn.id === HEAD_ID ? head.title : birdOn.node.title) + "”"} className="sky-chain-bird" /></ChainItem>}
    </div>
  );
}

/** A waiting stop's live countdown (a Wait's timer, a paced Loop's next run):
 * "12:34 left", ticking each second; "due" once it is up. */
function Countdown({ until }: { until: number }): JSX.Element {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, []);
  const at = new Date(until * 1000);
  return (
    <div className="sky-node-left" title={"Until " + at.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })} aria-live="off">
      ⏱ {leftWord(until - now)}
    </div>
  );
}

// --- The Behaviors tile (docs/behaviors.md §1) -------------------------------------

/** The open Behaviors card's box on the chain (plane px): its width, and a
 * height that grows with its rows up to a cap (the card scrolls past it). */
export const BH_CARD_W = 380;
export const BH_CARD_MIN_H = 220;
export const BH_CARD_MAX_H = 560;

/** The card's head + foot, and one row (its text, expect line, who checks it
 * and its answer buttons or the agent's note), as drawn at BH_CARD_W:
 * measured rows run 89–108 px, so a smaller guess hid all but the first. */
const BH_CARD_CHROME_H = 132;
const BH_ROW_H = 100;
export function behaviorsCardBox(plan: Pick<TestPlan, "steps"> | null | undefined): { w: number; h: number } {
  const rows = (plan?.steps || []).length;
  return { w: BH_CARD_W, h: Math.max(BH_CARD_MIN_H, Math.min(BH_CARD_MAX_H, BH_CARD_CHROME_H + rows * BH_ROW_H)) };
}

/** The tile's tone of each verify state (the session row's `verify`). */
const VERIFY_TONE: Record<string, BehaviorsMark["tone"]> = { verifying: "busy", needs_you: "you", failed: "bad", blocked: "bad", passed: "ok" };

/** A session's verify as its tile draws them, or null (none). The session
 * row's `verify` (its own agent checking its work) wins when present — the
 * tile then says what the row's pill says (Verifying / Confirm verified /
 * Verify failed / Verify blocked / Verified); else the plan's summary. */
export function behaviorsMarkOf(plan: TestPlan | null | undefined, verify?: { state?: string; plan?: string } | null): BehaviorsMark | null {
  if (!plan) return null;
  const word = verify ? verifyWord(String(verify.state || "")) : "";
  if (word && (!verify?.plan || verify.plan === plan.id)) return { planId: plan.id, short: word, status: word, tone: VERIFY_TONE[String(verify!.state)] || "quiet" };
  const s = behaviorSummary(plan);
  return { planId: plan.id, short: s.short, status: s.status, tone: s.tone };
}

/** The frame's tone class (docs/behaviors.md §1): a thin red top edge when a
 * behavior failed, the Needs-you mark when one waits on you. */
export function behaviorsFrameClass(mark: BehaviorsMark | null | undefined): string {
  return mark?.tone === "bad" ? "is-bh-bad" : mark?.tone === "you" ? "is-bh-you" : "";
}

/** Does a Behaviors focus request (`openBehaviors`) name this plan? Its plan
 * id / title / branch through `findPlan`, Alt+V's `next` through
 * `nextNeedingYou`, or the session's own title. */
export function requestNamesPlan(plans: readonly TestPlan[], req: BehaviorsTarget | null | undefined, plan: TestPlan, title: string): boolean {
  if (!req) return false;
  const t = findPlan(plans, req) || (req.next ? nextNeedingYou(plans) : null);
  return t?.id === plan.id || (!!req.title && req.title === title);
}

export interface BehaviorsTile {
  plan: TestPlan | null;
  mark: BehaviorsMark | null;
  /** The diagram with the tile on it (lib/flightDiagram `withBehaviors`). */
  apply(d: Diagram): Diagram;
  /** The open card's (or question's) box, by node id — merge into
   * `ChainGraphOpts.big` so the chain makes room. Round 21: also a halted /
   * waiting stop's room (`stopTileBoxes`). */
  big(d: Diagram): Record<string, { w: number; h: number }>;
  /** Handle a tile's click (the tile, or the Verify stop standing in for
   * it): true when it was the Behaviors tile's. */
  onOpen(n: DiagramNode): boolean;
  /** Its right-click / ⋯: true when it was the Behaviors tile's. */
  onMenu(n: DiagramNode, at: { clientX: number; clientY: number }): boolean;
  /** The open card in the tile's place (SkyChain `renderOpen`), else null. */
  renderOpen(n: DiagramNode): ReactNode;
  /** The ⋯ menu's portal (render it beside the chain). */
  menu: ReactNode;
  /** The frame's tone class (`behaviorsFrameClass`). */
  frameClass: string;
  open: boolean;
}

/** The Behaviors tile of one session's chain: its plan (`planForSession`
 * over `useTestPlans`), the tile on the diagram, the BehaviorsCard opened in
 * its place (Esc / × folds it back; recorded in `useBehaviorsFocus.openPlan`),
 * its ⋯ ("Delete these behaviors", asked in place). `listen`: open the card
 * when a focus request names this plan (the Sky; the request itself is
 * SkyView's to take). */
export function useBehaviorsTile(
  title: string,
  row: Pick<Instance, "title" | "branch" | "repo"> | null | undefined,
  opts: { flight?: Flight | null; listen?: boolean } = {}
): BehaviorsTile {
  const plans = useTestPlans().data?.plans;
  const plan = useMemo(() => (row ? planForSession(plans || [], row) : null), [plans, row]);
  // The row's verify (an older server sends none): what its pill says.
  const verify = row ? verifyOf(row as Partial<Instance>) : null;
  const mark = useMemo(() => behaviorsMarkOf(plan, verify), [plan, verify]);
  const [mode, setMode] = useState<null | "card" | "ask">(null);
  const [menuAt, setMenuAt] = useState<{ x: number; y: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const planId = plan?.id || "";

  // Behaviors gone (deleted, the session's branch moved on): the card goes too.
  useEffect(() => {
    if (!planId && mode) setMode(null);
  }, [planId, mode]);

  // The open card is the Sky's to know (the board, the shell read it).
  useEffect(() => {
    if (!planId) return;
    const st = useBehaviorsFocus.getState();
    if (mode === "card") st.setOpenPlan(planId);
    else if (st.openPlan === planId) st.setOpenPlan("");
  }, [mode, planId]);
  useEffect(
    () => () => {
      const st = useBehaviorsFocus.getState();
      if (planId && st.openPlan === planId) st.setOpenPlan("");
    },
    [planId]
  );

  // A request (openBehaviors) naming this plan opens its card. Each request
  // carries a fresh `n`; SkyView takes it once the camera has flown.
  const req = useBehaviorsFocus((st) => st.request);
  const seen = useRef(0);
  useEffect(() => {
    if (!opts.listen || !req || !plan || req.n === seen.current) return;
    seen.current = req.n;
    if (requestNamesPlan(plans || [], req, plan, title)) setMode("card");
  }, [opts.listen, req, plan, plans, title]);

  const close = () => setMode(null);
  const apply = useCallback((d: Diagram) => withBehaviors(d, mark), [mark]);
  const big = useCallback(
    (d: Diagram): Record<string, { w: number; h: number }> => {
      // Round 21: a halted / waiting stop's room rides along here, the box
      // map every host already merges into the graph (`stopTileBoxes`).
      const stops = stopTileBoxes(d, opts.flight);
      // The open card takes the tile's place; Delete's question is a dialog
      // over the Overview, so the tile keeps its size.
      const host = mode === "card" && plan ? d.nodes.find((n) => !!n.behaviors) : undefined;
      if (!host) return stops;
      return { ...stops, [host.id]: behaviorsCardBox(plan) };
    },
    [mode, plan, opts.flight]
  );
  const onOpen = (n: DiagramNode) => {
    if (!n.behaviors || !plan) return false;
    setMode((m) => (m ? null : "card"));
    return true;
  };
  const onMenu = (n: DiagramNode, at: { clientX: number; clientY: number }) => {
    // A Verify stop keeps its own stop menu; the tile's ⋯ is the tile's.
    if (n.kind !== "behaviors" || !plan) return false;
    setMenuAt({ x: at.clientX, y: at.clientY });
    return true;
  };
  const flightStep = (n: DiagramNode) => {
    const f = opts.flight;
    if (!f || !n.step || n.step.kind !== "verify" || !isLive(f) || f.steps[f.cursor]?.id !== n.step.id) return null;
    return { flightId: f.id, stepId: n.step.id };
  };
  const renderOpen = (n: DiagramNode): ReactNode => {
    if (mode !== "card" || !plan || !n.behaviors) return null;
    const esc = (e: KeyboardEvent<HTMLDivElement>) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      close();
    };
    return (
      <div className="sky-bh-open sky-own-scroll" data-no-drag data-plan={plan.id} onKeyDown={esc}>
        <BehaviorsCard plan={plan} onClose={close} flightStep={flightStep(n)} />
      </div>
    );
  };
  const items: SkyMenuItem[] = [
    { key: "open", label: mode === "card" ? "Fold the behaviors back" : "Open the behaviors", title: mode === "card" ? "Back to the stop" : "Read, answer and edit them here, in the tile's place" },
    { key: "delete" as SkyMenuItem["key"], label: "Delete these behaviors", title: "They go for good, with every answer to them", danger: true },
  ];
  const menu =
    menuAt && plan && typeof document !== "undefined"
      ? createPortal(
          <div className="sky-chain-menu" style={{ position: "fixed", left: 0, top: 0, width: 0, height: 0, zIndex: 80, ["--sky-z" as string]: 1 }}>
            <StopMenu
              x={menuAt.x}
              y={menuAt.y}
              label="Behaviors — what you can do"
              items={items}
              onPick={(key) => {
                setMenuAt(null);
                if (key === "open") setMode((m) => (m === "card" ? null : "card"));
                else if ((key as string) === "delete") setMode("ask");
              }}
              onClose={() => setMenuAt(null)}
            />
          </div>,
          document.body
        )
      : null;
  // The ⋯'s Delete asks first (a ui/Confirm; its island keeps its presses
  // off the chain it was opened from).
  const ask =
    mode === "ask" && plan ? (
      <DialogIsland>
        <Confirm
          title={"Delete the behaviors of “" + title + "”?"}
          body={"What “" + title + "” should do in real use, and every answer to it, go for good."}
          verb="Delete behaviors"
          keepLabel="Keep them"
          destructive
          busy={busy}
          onConfirm={() => {
            setBusy(true);
            void removePlan(plan, { onGone: close }).finally(() => setBusy(false));
          }}
          onCancel={close}
        />
      </DialogIsland>
    ) : null;
  return {
    plan,
    mark,
    apply,
    big,
    onOpen,
    onMenu,
    renderOpen,
    menu: menu || ask ? (
      <>
        {menu}
        {ask}
      </>
    ) : null,
    frameClass: behaviorsFrameClass(mark),
    open: mode === "card",
  };
}
