/** Round 18 — free-floating chains (docs/flights.md "Round 18"): the Sky draws
 * each flight as a CHAIN of free-floating tiles (n8n-style) instead of a row.
 * This module is the pure model: a chain's head + nodes with chain-local
 * positions (a step's saved `pos`, else `autoPlace`), its ports and wires, and
 * `wireIntent` — what dropping a wire somewhere means. SkyChain draws it; the
 * Sky (SkyView) places chain origins and runs the wire drags.
 *
 * Round 20 (parallel stops, docs/flights-r20-parallel.md): a parallel group's
 * members (`node.parallel`) stand in one column — the first where the group's
 * place is, the rest `PITCH_Y` below (unless pinned) — the line forks into
 * them and joins out of them (béziers out→in, `fan` / `join`), the + trails
 * the last member's row, and `wireIntent` knows `parallel`.
 *
 * Coordinates are chain-local plane px: (0, 0) is the head's top-left (with
 * no head, the slot's origin). A node's box is `NODE_W × NODE_H`; its tile
 * (`TILE` square) sits centred at the box's top, the label area under it.
 */

import { firstStepOf, fixingWord, loopCaption, loopIdlePill, loopPill, loopSlotAfter, returnLabel, returnTitle, type Diagram, type DiagramEdge, type DiagramNode, type LoopMark, type ReturnMark } from "./flightDiagram";
import { isParallelSafe, type StepKindDef } from "./flights";
import type { Pos, Rect } from "./skyLayout";
import { PITCH } from "./routeLine";

/** Tile metrics (plane px). The tile is the square (a stop draws it as a
 * solid dot, SkyChain.css); the node's box adds the label area under it. */
export const TILE = 40;
export const NODE_W = 96;
export const NODE_H = 116;
/** Left→right pitch of auto-placed nodes: the Routes page's 96 px line pitch
 * (lib/routeLine `PITCH`, SPEC §7.2), so a 2-stop route draws short and a
 * 5-stop one long, the same on the Canvas as on the Routes page. A node is
 * as wide as the pitch: its name wraps inside it. PITCH_Y is the row gap for
 * branches. */
export const PITCH_X = PITCH;
export const PITCH_Y = 150;
export const GRID_SNAP = 8;
/** The trailing "+" stub: its button's centre this far right of the last
 * node's out port, and the button's size. */
export const PLUS_REACH = 52;
export const PLUS_SIZE = 24;
/** The Behaviors tile (docs/behaviors.md §1, always the chain's last) sits
 * this much further right than a stop would, clear of the trailing +. */
export const BEHAVIORS_GAP = 40;
/** A loop wire's run: this far under the lowest box it passes, each further
 * loop (`lane`) another `LOOP_LANE` lower; its hooks bulge this far out. */
export const LOOP_CLEAR = 16;
export const LOOP_LANE = 20;
/** 36: a hook bulges ¾ of it (27 px) beside a port, inside the 28 px a 96 px
 * pitch leaves between a stop's in port and the box before it (T-046). */
export const LOOP_HOOK = 36;
/** A return wire's label: font px (plane), the width per character it is
 * measured by, and its side padding. */
export const LABEL_PX = 10;
export const LABEL_CHAR = 5.8;
export const LABEL_PAD = 8;
/** A Loop pill's width estimate (11px text + its padding), for the caption
 * beside it. */
const PILL_CHAR = 6.4;
const PILL_PAD = 20;
/** The bird over a session's current stop (SkyChain `sky-chain-bird`): its
 * drawn width, how high its sprite is at that width (Bird `spriteBox`,
 * 216×160, then SkyLine.css's `zoom: 1.35`), the gap it keeps over the
 * stop's top, its hover, and how much the far level of detail grows it
 * (SkyLine.css `--sky-far-ui`, at most 1.4, with the gap). */
export const BIRD_W = 22;
const BIRD_H = Math.round(((BIRD_W * 160) / 216) * 1.35);
const BIRD_GAP = 6;
const BIRD_HOVER = 3;
const BIRD_FAR = 1.4;
/** The bird's own lane between a lane's task sentence (`.skl-purpose`) and
 * its stops, plane px, the same at every zoom: the bird at its biggest
 * (far out), its gap and its hover, and 3 px clear of the sentence. The
 * bird never covers a letter and never stands on a stop. SkyLine sets it
 * as `--sky-bird-lane`. */
export const BIRD_LANE = Math.ceil((BIRD_H + BIRD_GAP + BIRD_HOVER) * BIRD_FAR) + 3;
/** The same room on a lane no bird is over (idle, waiting its turn, done:
 * lib/flightDiagram `birdPerch` is null): only a breath between the words
 * and the stops — a box is as tall as its route needs (judge 2 D11). It
 * grows to `BIRD_LANE` when its agent starts working. */
export const BIRD_LANE_EMPTY = 10;

/** The id every chain's head node goes by. */
export const HEAD_ID = "head";

/** What starts a chain. `session`: the session tile (its title in `session`);
 * `trigger`: another chain hands off to this one (`from`); `none`: nothing
 * yet — the first node's in port shows an empty socket. */
export type ChainHeadKind = "session" | "trigger" | "none";

export interface ChainHead {
  kind: ChainHeadKind;
  title: string;
  sub: string;
  /** The session it runs in (session head), or will run in (trigger head:
   * the handoff's `session`, "new" for a new one). */
  session?: string;
  /** `chainColor(session)`; neutral for none. */
  color: string;
  /** trigger head: the chain and stop that start this one. */
  from?: { flight: string; step: string; title: string };
  /** session head: the diagram's session node (its chip, state, bird). */
  node?: DiagramNode;
}

export interface GraphNode {
  /** The diagram node's id ("stop:s3", "group:g1", "child:x", or "head"). */
  id: string;
  /** The diagram node it draws (state, step, icon, sub, …); the head's is
   * `head.node` or a synthetic one. */
  node: DiagramNode;
  /** Chain-local top-left of the node's box (tile centred at the top). */
  x: number;
  y: number;
  w: number;
  h: number;
  /** It has a saved `pos` (else auto-placed). */
  pinned: boolean;
  /** Can be a wire's target / source (a stop that can still change, a
   * stops-only chain's first node, a head). */
  inPort: boolean;
  outPort: boolean;
}

export type GraphWireKind = "line" | "loop" | "fan" | "join" | "add" | "head" | "fix";

export interface GraphWire {
  id: string;
  from: string;
  to: string;
  kind: GraphWireKind;
  /** SVG path, chain-local. */
  d: string;
  /** Where a pill sits (a loop's count). */
  mid: Pos;
  loop?: LoopMark;
  via?: DiagramNode;
  done?: boolean;
  /** A loop wire's lane (0 = nearest the tiles; nested loops go lower). */
  lane?: number;
  /** A `fix` wire (a stop's return wire back to the agent): its mark. */
  ret?: ReturnMark;
  /** A return wire's (loop / fix) arrowhead at the stop it goes back to: a
   * closed SVG path, chain-local. */
  arrow?: string;
  /** The words on a return wire (`wireLabel`): a fix wire's case / reason,
   * a running Loop's caption beside its pill. None when they do not fit. */
  label?: WireLabel;
}

/** Text sitting on a return wire's run, chain-local (its centre), at the
 * label's plane size (`LABEL_PX`): never wider than the run, so wires that
 * share a span — a lane apart — never overlap their words. */
export interface WireLabel {
  text: string;
  title: string;
  at: Pos;
  w: number;
}

export interface ChainGraph {
  /** The sky's line key (a session title, or the grounded key). */
  key: string;
  flightId: string;
  head: ChainHead;
  /** The head's own node (kind session/trigger), null for a none head. */
  headNode: GraphNode | null;
  nodes: GraphNode[];
  wires: GraphWire[];
  /** Every node's box (and the loop wires' reach), chain-local. */
  bbox: Rect;
  /** The diagram's `insertFrom`: a stop may go after a node whose next slot
   * is at or past it (a live flight: after its current stop). */
  insertFrom?: number;
  /** The trailing "+": the node it hangs off (`HEAD_ID` for a head with no
   * stops) and the button's centre; null when the diagram has no +. */
  plus?: { after: string; at: Pos } | null;
}

export interface ChainGraphOpts {
  head: ChainHead;
  /** The line key and its flight. */
  key: string;
  flightId: string;
  /** Nodes drawn bigger than a tile (an open sub-session's card, by node
   * id): their box, so the branches around them make room. */
  big?: Readonly<Record<string, { w: number; h: number }>>;
}

// --- Building a chain ---------------------------------------------------------------

const isStopish = (n: DiagramNode) => n.kind === "stop" || n.kind === "group";
export const isBranchRow = (n: DiagramNode) => n.row === "branch" || n.row === "below";
const savedPos = (n: DiagramNode): Pos | null => {
  // A stop's own `pos` (a group's: its first sub-step's); a sub-session's,
  // kept per device (`node.pos`).
  const p = firstStepOf(n)?.pos ?? n.pos;
  return p && Number.isFinite(p.x) && Number.isFinite(p.y) ? { x: Math.round(p.x), y: Math.round(p.y) } : null;
};

/** A stop may go right after `n` (its next slot is open): a Loop drawn out
 * of it, a stop moved / spliced / picked after it. */
export function canFollow(n: Pick<DiagramNode, "index" | "kind" | "group">, insertFrom: number): boolean {
  if (n.kind !== "stop" && n.kind !== "group") return false;
  const slot = loopSlotAfter(n);
  return slot !== undefined && slot >= insertFrom;
}

/** A node a Loop can leave from / come back to: a stop (not a Loop) or a
 * group, with an index (FlywayCanvas's `loopable`). */
export function loopable(n: Pick<DiagramNode, "kind" | "step" | "index">): boolean {
  return (n.kind === "stop" ? !!n.step && n.step.kind !== "loop" : n.kind === "group") && n.index !== undefined;
}

function headDiagramNode(head: ChainHead): DiagramNode {
  if (head.node) return head.node;
  return {
    id: HEAD_ID,
    kind: "session",
    row: "main",
    title: head.title,
    sub: head.sub,
    state: head.kind === "session" ? "session" : "pending",
    icon: head.kind === "trigger" ? "handoff" : "session",
    ...(head.session ? { session: head.session } : {}),
  };
}

/** The chain of a diagram (sessionDiagram / groundedDiagram output, loops
 * lifted): the head, every main-row stop/group/branch node placed (saved
 * `step.pos` else `autoPlace`), the wires routed between ports. */
export function chainGraph(d: Diagram, opts: ChainGraphOpts): ChainGraph {
  const head = opts.head;
  const headNode: GraphNode | null =
    head.kind === "none" ? null : { id: HEAD_ID, node: headDiagramNode(head), x: 0, y: 0, w: NODE_W, h: NODE_H, pinned: true, inPort: false, outPort: true };
  const sessionIds = new Set(d.nodes.filter((n) => n.kind === "session").map((n) => n.id));
  const idOf = (id: string) => (sessionIds.has(id) ? HEAD_ID : id);
  const main = d.nodes.filter((n) => n.row === "main" && n.kind !== "session" && n.kind !== "add" && n.kind !== "parent");
  const branches = d.nodes.filter((n) => isBranchRow(n) && n.kind !== "parent");
  const firstId = main[0]?.id;
  const stopsOnly = head.kind !== "session";
  const insertFrom = d.insertFrom || 0;
  const toNode = (n: DiagramNode): GraphNode => {
    const pos = savedPos(n);
    const editable = isStopish(n) && !!n.editable;
    const first = stopsOnly && n.id === firstId;
    return {
      id: n.id,
      node: n.branch ? { ...n, branch: { ...n.branch, from: idOf(n.branch.from), to: idOf(n.branch.to) } } : n,
      x: pos ? pos.x : 0,
      y: pos ? pos.y : 0,
      w: Math.max(NODE_W, opts.big?.[n.id]?.w ?? 0),
      h: Math.max(NODE_H, opts.big?.[n.id]?.h ?? 0),
      pinned: !!pos,
      inPort: editable || first,
      outPort: canFollow(n, insertFrom),
    };
  };
  const placed = autoPlace([...(headNode ? [headNode] : []), ...main.map(toNode), ...branches.map(toNode)]);
  const hn = headNode ? placed[0] : null;
  const nodes = hn ? placed.slice(1) : placed;

  // The wires: the diagram's edges between drawn nodes (the session node is
  // the head), the head into the first stop when the diagram has none, the
  // + stub off the last node.
  const ids = new Set(placed.map((n) => n.id));
  const specs: WireSpec[] = [];
  const seen = new Set<string>();
  const push = (s: WireSpec) => {
    const k = s.from + ">" + s.to + ">" + s.kind + ">" + (s.via?.id || "");
    if (seen.has(k)) return;
    seen.add(k);
    specs.push(s);
  };
  let addFrom: string | null = null;
  for (const e of d.edges) {
    const from = idOf(e.from);
    const to = idOf(e.to);
    if (e.kind === "add") {
      if (ids.has(from)) addFrom = from;
      continue;
    }
    if (!ids.has(from) || !ids.has(to)) continue;
    const kind = wireKindOf(e, from);
    if (!kind) continue;
    push({ from, to, kind, ...marksOf(e) });
  }
  if (hn && main.length && !specs.some((s) => s.from === HEAD_ID)) {
    // Round 20: a first parallel group forks out of the head, one per member.
    const pid = main[0].parallel?.id;
    let end = 1;
    while (pid && end < main.length && main[end].parallel?.id === pid) end++;
    const first = main.slice(0, end);
    if (first.length > 1) for (const n of first) push({ from: HEAD_ID, to: n.id, kind: "fan" });
    else push({ from: HEAD_ID, to: main[0].id, kind: "head" });
  }
  const hasAdd = d.nodes.some((n) => n.kind === "add");
  // The + never hangs off the Behaviors tile: a stop goes before it.
  const stops = main.filter((n) => n.kind !== "behaviors");
  if (hasAdd && !addFrom) addFrom = stops.length ? stops[stops.length - 1].id : hn ? HEAD_ID : null;
  if (addFrom) push({ from: addFrom, to: "add", kind: "add" });
  return assemble({ key: opts.key, flightId: opts.flightId, head, insertFrom }, hn, nodes, specs);
}

interface WireSpec {
  from: string;
  to: string;
  kind: GraphWireKind;
  loop?: LoopMark;
  via?: DiagramNode;
  done?: boolean;
  ret?: ReturnMark;
}

/** A spec's optional marks, as carried onto its wire (and back). */
const marksOf = (s: Pick<WireSpec, "loop" | "via" | "done" | "ret">) => ({
  ...(s.loop ? { loop: s.loop } : {}),
  ...(s.via ? { via: s.via } : {}),
  ...(s.done ? { done: true } : {}),
  ...(s.ret ? { ret: s.ret } : {}),
});

function wireKindOf(e: DiagramEdge, from: string): GraphWireKind | null {
  switch (e.kind) {
    case "line":
      return from === HEAD_ID ? "head" : "line";
    case "fan":
    case "branch":
      return "fan";
    case "join":
      return "join";
    case "loop":
      return "loop";
    case "fix":
      return "fix";
    default:
      return null;
  }
}

/** Route the wires between placed nodes and measure the chain. */
function assemble(base: Pick<ChainGraph, "key" | "flightId" | "head" | "insertFrom">, headNode: GraphNode | null, nodes: GraphNode[], specs: readonly WireSpec[]): ChainGraph {
  const all = headNode ? [headNode, ...nodes] : nodes;
  const byId = new Map(all.map((n) => [n.id, n]));
  const order = new Map(all.map((n, i) => [n.id, i]));
  const wires: GraphWire[] = [];
  let plus: ChainGraph["plus"] = null;
  // Loops nest: a loop whose span holds another runs a lane lower. A stop's
  // return wire back to the agent (`fix`) stacks with them the same way.
  const loops = specs.filter((s) => s.kind === "loop" || s.kind === "fix");
  const spanOf = (s: WireSpec) => {
    const a = order.get(s.from) ?? 0;
    const b = order.get(s.to) ?? 0;
    return [Math.min(a, b), Math.max(a, b)] as const;
  };
  const laneOf = new Map<WireSpec, number>();
  [...loops]
    .sort((p, q) => spanOf(p)[1] - spanOf(p)[0] - (spanOf(q)[1] - spanOf(q)[0]))
    .forEach((s, k, sorted) => {
      const [lo, hi] = spanOf(s);
      let lane = 0;
      for (const t of sorted.slice(0, k)) {
        const [l2, h2] = spanOf(t);
        if (l2 <= hi && h2 >= lo) lane = Math.max(lane, (laneOf.get(t) ?? 0) + 1);
      }
      laneOf.set(s, lane);
    });
  for (const s of specs) {
    const a = byId.get(s.from);
    if (!a) continue;
    if (s.kind === "add") {
      const o = outPortOf(a);
      const at = { x: o.x + PLUS_REACH, y: o.y };
      plus = { after: a.id, at };
      wires.push({ id: a.id + ">add", from: a.id, to: "add", kind: "add", d: `M ${o.x} ${o.y} H ${at.x - PLUS_SIZE / 2}`, mid: { x: (o.x + at.x) / 2, y: o.y } });
      continue;
    }
    const b = byId.get(s.to);
    if (!b) continue;
    const extra = marksOf(s);
    if (s.kind === "loop" || s.kind === "fix") {
      const [lo, hi] = spanOf(s);
      const between = all.filter((n) => {
        const i = order.get(n.id)!;
        return i > lo && i < hi && !isBranchRow(n.node);
      });
      const lane = laneOf.get(s) ?? 0;
      const r = loopWirePathG(a, b, between, lane, all);
      const id = s.kind === "fix" ? "fix:" + s.from + ">" + s.to : "loop:" + (s.via?.id || s.from + ">" + s.to);
      const w: GraphWire = { id, from: a.id, to: b.id, kind: s.kind, d: r.d, mid: r.mid, lane, arrow: arrowAt(inPortOf(b)), ...extra };
      const label = wireLabel(w, outPortOf(a).x, inPortOf(b).x, b.id === HEAD_ID ? "the agent" : b.node.title);
      wires.push(label ? { ...w, label } : w);
      continue;
    }
    // Sub-sessions hang under their parent the n8n way: a dashed bus down from
    // the parent's tile and a short drop into each one's top — no curve out of
    // the parent's port, and no curve back into the stop after (the Join's
    // "waiting for k of n" says what it waits for). The owner: "too much
    // weird verticality".
    if (s.kind === "join" && isBranchRow(a.node)) continue;
    if (s.kind === "fan" && isBranchRow(b.node)) {
      const ax = a.x + a.w / 2;
      const ay = a.y + TILE;
      const bx = b.x + b.w / 2;
      const bus = b.y - 18;
      const d = ax === bx ? `M ${ax} ${ay} V ${b.y - 2}` : `M ${ax} ${ay} V ${bus} H ${bx} V ${b.y - 2}`;
      wires.push({ id: a.id + ">" + b.id + ":fan", from: a.id, to: b.id, kind: "fan", d, mid: { x: (ax + bx) / 2, y: bus }, ...extra });
      continue;
    }
    const o = outPortOf(a);
    const i = inPortOf(b);
    wires.push({ id: a.id + ">" + b.id + (s.kind === "fan" || s.kind === "join" ? ":" + s.kind : ""), from: a.id, to: b.id, kind: s.kind, d: wirePath(o, i), mid: { x: (o.x + i.x) / 2, y: (o.y + i.y) / 2 }, ...extra });
  }
  const g: ChainGraph = { ...base, headNode, nodes, wires, plus, bbox: { x: 0, y: 0, w: 0, h: 0 } };
  g.bbox = chainBBox(g);
  return g;
}

/** Spots for the nodes that have no saved `pos` (contract: left→right after
 * the previous node at `PITCH_X`, branches `PITCH_Y` below their split).
 * `nodes` in line order (the head first, then the main row, then branches —
 * a branch's split is `node.branch.from`); pinned nodes keep their spot, the
 * rest follow the node before them, so a tail with no `pos` trails a moved
 * node. Each branch off the same split stacks one more row down, half a
 * pitch right of the split (between it and the node it joins). */
/** How many branches sit side by side under their parent before a new row
 * starts (the owner: a session's sub-sessions were "too much weird
 * verticality" one under another). */
export const BRANCH_COLS = 4;
/** How far below its parent a row of branches starts: a pitch, plus room for
 * a loop's wire that runs under the main row. */
export const BRANCH_Y = PITCH_Y + 50;

export function autoPlace(nodes: readonly GraphNode[]): GraphNode[] {
  const out: GraphNode[] = [];
  const byId = new Map<string, GraphNode>();
  // Branches spread in rows of BRANCH_COLS under their parent, instead of
  // one tall column — each place as wide / tall as its node (an open card
  // pushes its neighbours along), a tile's place a pitch.
  const rows = new Map<string, { col: number; x0: number; x: number; y: number; rowH: number }>();
  let prev: GraphNode | null = null;
  // Round 20: the column of the parallel group being placed — its first
  // member (where the line goes on from) and its lowest member so far.
  let col: { id: string; head: GraphNode; last: GraphNode } | null = null;
  // The lowest auto-placed member: branch rows start under it.
  let colLow = -Infinity;
  for (const n of nodes) {
    let next: GraphNode;
    const split = n.node.branch ? byId.get(n.node.branch.from) : undefined;
    if (isBranchRow(n.node)) {
      const from = n.node.branch?.from || "";
      const at = split || prev;
      // Left-aligned under the parent (centring would push a head's first
      // children left of the chain's origin, outside its slot).
      let st = rows.get(from);
      if (!st) {
        const x0 = (at ? at.x : 0) + PITCH_X / 2;
        st = { col: 0, x0, x: x0, y: Math.max((at ? at.y : 0) + BRANCH_Y, colLow + BRANCH_Y), rowH: 0 };
        rows.set(from, st);
      }
      if (st.col >= BRANCH_COLS) {
        st.col = 0;
        st.x = st.x0;
        st.y += st.rowH;
        st.rowH = 0;
      }
      next = n.pinned ? { ...n } : { ...n, x: st.x, y: st.y };
      st.x += Math.max(PITCH_X, n.w + (PITCH_X - NODE_W));
      st.rowH = Math.max(st.rowH, PITCH_Y, n.h + (PITCH_Y - NODE_H));
      st.col++;
    } else if (n.node.parallel && col && col.id === n.node.parallel.id && n.node.parallel.index > 0) {
      // A later member: under the one before it, in the group's column.
      next = n.pinned ? { ...n } : { ...n, x: col.head.x, y: col.last.y + Math.max(PITCH_Y, col.last.h + (PITCH_Y - NODE_H)) };
      col.last = next;
      if (!n.pinned) colLow = Math.max(colLow, next.y);
    } else {
      // The Behaviors tile stands a little further off, so the trailing +
      // (a stop after the last one, before the tile) has its own room.
      const gap = n.node.kind === "behaviors" ? BEHAVIORS_GAP : 0;
      // A main-row node drawn open (the Behaviors card, docs/behaviors.md
      // §1) pushes the next one along, and the rows of branches under it.
      const step = prev ? Math.max(PITCH_X, prev.w + (PITCH_X - NODE_W)) : 0;
      next = n.pinned ? { ...n } : { ...n, x: prev ? prev.x + step + gap : 0, y: prev ? prev.y : 0 };
      if (next.h > NODE_H) colLow = Math.max(colLow, next.y + next.h - NODE_H);
      prev = next;
      col = n.node.parallel && n.node.parallel.size > 1 ? { id: n.node.parallel.id, head: next, last: next } : null;
    }
    byId.set(next.id, next);
    out.push(next);
  }
  return out;
}

/** The graph with node `id` at `pos` (pinned there): the nodes after it that
 * have no `pos` follow, the wires re-route, the bbox follows — the drag's
 * preview, and what the chain looks like once the host saves the spot. */
export function moveNode(g: ChainGraph, id: string, pos: Pos): ChainGraph {
  return moveNodes(g, new Map([[id, pos]]));
}

/** `moveNode` for several nodes at once (a selection dragged together): each
 * at its spot, pinned; the head never moves. */
export function moveNodes(g: ChainGraph, spots: ReadonlyMap<string, Pos>): ChainGraph {
  const all = g.headNode ? [g.headNode, ...g.nodes] : g.nodes;
  if (!all.some((n) => n.id !== HEAD_ID && spots.has(n.id))) return g;
  const placed = autoPlace(all.map((n) => {
    const pos = n.id === HEAD_ID ? undefined : spots.get(n.id);
    return pos ? { ...n, x: Math.round(pos.x), y: Math.round(pos.y), pinned: true } : n;
  }));
  const hn = g.headNode ? placed[0] : null;
  const specs: WireSpec[] = g.wires.map((w) => ({ from: w.from, to: w.to, kind: w.kind, ...marksOf(w) }));
  return assemble({ key: g.key, flightId: g.flightId, head: g.head, insertFrom: g.insertFrom }, hn, hn ? placed.slice(1) : placed, specs);
}

/** A drag's spot snapped to the grid (`GRID_SNAP`), or free (Alt held). */
export function snapPos(p: Pos, free = false): Pos {
  if (free) return { x: Math.round(p.x), y: Math.round(p.y) };
  return { x: Math.round(p.x / GRID_SNAP) * GRID_SNAP, y: Math.round(p.y / GRID_SNAP) * GRID_SNAP };
}

/** Every node's box, the + button and the loop wires' reach (their run under
 * the boxes, the pill, the hooks' bulge), chain-local. */
export function chainBBox(g: Pick<ChainGraph, "nodes" | "headNode" | "wires" | "plus">): Rect {
  const all = g.headNode ? [g.headNode, ...g.nodes] : g.nodes;
  if (!all.length) return { x: 0, y: 0, w: 0, h: 0 };
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  const take = (x: number, y: number, x2: number, y2: number) => {
    x0 = Math.min(x0, x);
    y0 = Math.min(y0, y);
    x1 = Math.max(x1, x2);
    y1 = Math.max(y1, y2);
  };
  for (const n of all) take(n.x, n.y, n.x + n.w, n.y + n.h);
  if (g.plus) take(g.plus.at.x - PLUS_SIZE / 2, g.plus.at.y - PLUS_SIZE / 2, g.plus.at.x + PLUS_SIZE / 2, g.plus.at.y + PLUS_SIZE / 2);
  const byId = new Map(all.map((n) => [n.id, n]));
  for (const w of g.wires) {
    if (w.kind !== "loop" && w.kind !== "fix") continue;
    const a = byId.get(w.from);
    const b = byId.get(w.to);
    if (!a || !b) continue;
    const o = outPortOf(a);
    const i = inPortOf(b);
    // The pill (~12 px half height) and the hooks (a cubic bulges ¾ of its handle).
    take(Math.min(i.x - LOOP_HOOK * 0.75, w.mid.x - 40), w.mid.y - 12, Math.max(o.x + LOOP_HOOK * 0.75, w.mid.x + 40), w.mid.y + 12);
  }
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

// --- Ports and wires ------------------------------------------------------------------

/** A node's out port (right middle of its tile) and in port (left middle). */
export function outPortOf(n: Pick<GraphNode, "x" | "y" | "w">): Pos {
  return { x: n.x + (n.w + TILE) / 2, y: n.y + TILE / 2 };
}
export function inPortOf(n: Pick<GraphNode, "x" | "y" | "w">): Pos {
  return { x: n.x + (n.w - TILE) / 2, y: n.y + TILE / 2 };
}
/** A port's spot by side (the host's rubber band starts there). */
export function portPos(n: Pick<GraphNode, "x" | "y" | "w">, side: "in" | "out"): Pos {
  return side === "in" ? inPortOf(n) : outPortOf(n);
}

/** A wire out→in: a cubic with horizontal tangents. */
export function wirePath(a: Pos, b: Pos): string {
  const dx = Math.max(40, Math.abs(b.x - a.x) / 2);
  return `M ${a.x} ${a.y} C ${a.x + dx} ${a.y}, ${b.x - dx} ${b.y}, ${b.x} ${b.y}`;
}

/** A loop's wire from `a`'s out port back to `b`'s in port, under both
 * tiles (and everything between, `others`): it leaves the out port to the
 * right, hooks down and back under the lowest of those boxes (labels
 * included), runs to under `b` and hooks up into its in port. `lane` drops
 * a nested loop's run `LOOP_LANE` px lower per level. The pill sits in the
 * middle of the run (`mid`). */
export function loopWirePathG(a: GraphNode, b: GraphNode, others: readonly GraphNode[], lane = 0, obstacles: readonly GraphNode[] = []): { d: string; mid: Pos } {
  const o = outPortOf(a);
  const i = inPortOf(b);
  // The session tile's text runs taller than its box (its chip, the Ready
  // controls): a loop round it (a Loop first on the chain, a Loop back to
  // the agent) clears that too.
  const headRoom = a.id === HEAD_ID || b.id === HEAD_ID ? 60 : 0;
  const low = Math.max(a.y + a.h, b.y + b.h, ...others.map((n) => n.y + n.h)) + headRoom;
  const k = LOOP_HOOK;
  const path = (y: number) => ({
    d: `M ${o.x} ${o.y} C ${o.x + k} ${o.y}, ${o.x + k} ${y}, ${o.x} ${y} L ${i.x} ${y} C ${i.x - k} ${y}, ${i.x - k} ${i.y}, ${i.x} ${i.y}`,
    mid: { x: (o.x + i.x) / 2, y },
  });
  const under = low + LOOP_CLEAR + lane * LOOP_LANE;
  // Never through a tile: when something sits where the run under the line
  // would go (sub-sessions hung under the agent, a tile dragged below the
  // line), the wire goes OVER the tiles instead — over the top of every box
  // in its reach. Same hooks, same pill.
  // (When both ways cross something — a tile dragged into every lane — the
  // one that crosses fewer.)
  const rest = obstacles.filter((n) => n.id !== a.id && n.id !== b.id);
  const hitsUnder = rest.length ? loopHits(o, i, under, rest) : 0;
  if (!hitsUnder) return path(under);
  const x0 = Math.min(i.x, o.x) - k;
  const x1 = Math.max(i.x, o.x) + k;
  const reach = rest.filter((n) => n.x < x1 && n.x + n.w > x0 && !isBranchRow(n.node));
  const top = Math.min(a.y, b.y, ...others.map((n) => n.y), ...reach.map((n) => n.y));
  const over = top - LOOP_CLEAR - lane * LOOP_LANE;
  return loopHits(o, i, over, rest) < hitsUnder ? path(over) : path(under);
}

/** A return wire's arrowhead into the in port `i` (the wire arrives there
 * heading right): a small closed triangle. */
export function arrowAt(i: Pos): string {
  return `M ${i.x - 7} ${i.y - 4} L ${i.x} ${i.y} L ${i.x - 7} ${i.y + 4} Z`;
}

/** A label's width at `LABEL_PX`. */
export const labelWidth = (text: string) => Math.ceil(text.length * LABEL_CHAR + LABEL_PAD * 2);

/** `text` cut (with "…") to at most `w` px of label, "" when not even a
 * few characters fit. */
export function fitLabel(text: string, w: number): string {
  if (labelWidth(text) <= w) return text;
  const n = Math.floor((w - LABEL_PAD * 2) / LABEL_CHAR) - 1;
  return n >= 6 ? text.slice(0, n).trimEnd() + "…" : "";
}

/** The words on a return wire whose run goes from `ox` (the stop it leaves,
 * right) back to `ix` (where it lands, left), or null:
 * - a fix wire: its case / reason (`returnLabel`) centred on the run;
 * - a Loop: its caption (`loopCaption`, only while it runs) right of its pill.
 * Always inside the run (cut with "…", dropped when even that does not fit),
 * so labels of wires stacked a lane apart never overlap. */
export function wireLabel(w: Pick<GraphWire, "kind" | "mid" | "ret" | "loop" | "via">, ox: number, ix: number, toTitle = "the agent"): WireLabel | null {
  const x0 = Math.min(ix, ox) + 6;
  const x1 = Math.max(ix, ox) - 6;
  if (w.kind === "fix" && w.ret) {
    const room = x1 - x0;
    const f = w.ret.fix;
    let text = fitLabel(returnLabel(w.ret), room);
    if (w.ret.shown === "fixing" && f && labelWidth(returnLabel(w.ret)) > room) {
      // Short of room the round stays whole; the reason gives way.
      const tail = fixingWord(w.ret, f);
      const why = f.reason ? fitLabel(f.reason, room - tail.length * LABEL_CHAR - 3 * LABEL_CHAR) : "";
      text = why ? why + " · " + tail : fitLabel(tail, room);
    }
    if (!text) return null;
    return { text, title: returnTitle(w.ret, toTitle === "the agent" ? toTitle : "“" + toTitle + "”"), at: { x: (x0 + x1) / 2, y: w.mid.y }, w: labelWidth(text) };
  }
  if (w.kind === "loop" && w.loop) {
    const cap = loopCaption(w.loop, w.via);
    if (!cap) return null;
    const pill = (loopPill(w.loop) || loopIdlePill(w.loop, w.via)).length * PILL_CHAR + PILL_PAD;
    const from = w.mid.x + pill / 2 + 4;
    const text = fitLabel(cap, x1 - from);
    if (!text) return null;
    const lw = labelWidth(text);
    return { text, title: "Loop: " + cap, at: { x: from + lw / 2, y: w.mid.y }, w: lw };
  }
  return null;
}

/** How many boxes of `boxes` a loop wire out of `o`, along `y`, back into
 * `i` crosses. Its three legs as boxes: the hook down (or up) beside each
 * port (the cubic bulges ¾ of its handle) and the run between them, as tall
 * as the pill that sits on it (~12 px half height): at the 96 px pitch
 * (T-046) a run can pass a few px over a row hung below, and its pill must
 * not sit on those tiles. */
export function loopHits(o: Pos, i: Pos, y: number, boxes: readonly Pick<GraphNode, "x" | "y" | "w" | "h">[]): number {
  const k = LOOP_HOOK * 0.75;
  const legs = [
    { x0: o.x, x1: o.x + k, y0: Math.min(o.y, y), y1: Math.max(o.y, y) },
    { x0: i.x - k, x1: i.x, y0: Math.min(i.y, y), y1: Math.max(i.y, y) },
    { x0: Math.min(i.x, o.x), x1: Math.max(i.x, o.x), y0: y - 12, y1: y + 12 },
  ];
  return boxes.filter((n) => legs.some((l) => n.x < l.x1 && n.x + n.w > l.x0 && n.y < l.y1 && n.y + n.h > l.y0)).length;
}

/** A session's colour: one of 6 hues, stable per title; neutral for "".
 * No red or amber: on the Sky those mean a state (halted, Needs you), and an
 * identity dot must never read as one (round 21). */
export const CHAIN_HUES: readonly number[] = [265, 200, 150, 310, 95, 180];
export function chainColor(session: string | null | undefined): string {
  if (!session || session === "new") return "var(--muted)";
  let h = 0;
  for (const c of session) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `hsl(${CHAIN_HUES[h % CHAIN_HUES.length]} 70% 60%)`;
}

const allOf = (g: Pick<ChainGraph, "nodes" | "headNode">) => (g.headNode ? [g.headNode, ...g.nodes] : g.nodes);

/** The node whose box holds `p` (chain-local), else null — the topmost
 * (last drawn) when boxes overlap. */
export function nodeAt(g: Pick<ChainGraph, "nodes" | "headNode">, p: Pos): GraphNode | null {
  const all = allOf(g);
  for (let k = all.length - 1; k >= 0; k--) {
    const n = all[k];
    if (p.x >= n.x && p.x <= n.x + n.w && p.y >= n.y && p.y <= n.y + n.h) return n;
  }
  return null;
}

/** The port within `slop` px of `p` (chain-local), else null; the nearest
 * when two are in reach. Only live ports (`inPort` / `outPort`). */
export function portAt(g: Pick<ChainGraph, "nodes" | "headNode">, p: Pos, slop = 10): { node: GraphNode; side: "in" | "out" } | null {
  let best: { node: GraphNode; side: "in" | "out" } | null = null;
  let bestD = Infinity;
  for (const n of allOf(g)) {
    for (const side of ["out", "in"] as const) {
      if (side === "out" ? !n.outPort : !n.inPort) continue;
      const q = portPos(n, side);
      const dd = Math.hypot(p.x - q.x, p.y - q.y);
      if (dd <= slop && dd < bestD) {
        best = { node: n, side };
        bestD = dd;
      }
    }
  }
  return best;
}

// --- Wiring ------------------------------------------------------------------------------

/** One end of a wire drag: a node of a chain, or a spot on the sky. */
export type WireEnd =
  | { chain: ChainGraph; node: GraphNode; side: "in" | "out" }
  | { sky: Pos };

/** What a dropped wire does (docs/flights.md "Round 18" → "Wiring"). Steps
 * are named by the diagram node (flight indexes: `node.node.index`). */
export type WireIntent =
  | { op: "move"; chain: string; step: DiagramNode; after: DiagramNode | null }
  /** A Loop after `from` back to `to`; `agent`: `to` is the session's agent
   * tile (the Loop's `back_to: "agent"`). */
  | { op: "loop"; chain: string; from: DiagramNode; to: DiagramNode; agent?: boolean }
  | { op: "merge"; chain: string; after: DiagramNode | null; from: string }
  | { op: "handoff"; chain: string; from: DiagramNode; target: string }
  | { op: "attach"; session: string; chain: string }
  | { op: "palette"; chain: string; after: DiagramNode | null; at: Pos }
  | { op: "split"; chain: string; step: DiagramNode; at: Pos }
  /** Round 20: a stop side by side with `with` (X's next): dropped on empty
   * sky, a NEW one (`at`: where, plane px — the palette, then
   * `parallel_with: with`); Shift-dropped on a stop `step` of the same chain,
   * that stop joins `with`'s group (`PATCH {parallel_with}`). `after` is X. */
  | { op: "parallel"; chain: string; after: DiagramNode; with: DiagramNode; at?: Pos; step?: DiagramNode }
  | { op: "none" };

export interface WireIntentCtx {
  /** Shift held: a drop on another chain's head asks for a handoff; on a
   * stop of the same chain, that stop runs in parallel with X's next. */
  shift?: boolean;
  /** The kinds list (its `parallel_safe`); without it the client's own
   * `PARALLEL_UNSAFE` decides. */
  kinds?: readonly Pick<StepKindDef, "kind" | "parallel_safe">[] | null;
}

const NONE: WireIntent = { op: "none" };
const isHead = (n: GraphNode) => n.id === HEAD_ID;
const firstNodeOf = (c: ChainGraph) => c.nodes.find((n) => !isBranchRow(n.node)) || null;
const stopsOnlyChain = (c: ChainGraph) => c.head.kind !== "session";
/** The node / socket that starts a stops-only chain (its first node, or its
 * trigger tile) — where another chain's wire lands to take it over. */
const isChainStart = (c: ChainGraph, n: GraphNode) => isHead(n) || n.id === firstNodeOf(c)?.id;
const insertFromOf = (c: ChainGraph) => c.insertFrom ?? 0;

/** The line's nodes in order (no branches, no head). */
const lineOf = (c: Pick<ChainGraph, "nodes">) => c.nodes.filter((n) => !isBranchRow(n.node));

/** Round 20: `n` itself, or the last member of the parallel group it is in
 * — what "after n" means for a member (after the whole group). */
export function groupLast(c: Pick<ChainGraph, "nodes">, n: GraphNode): GraphNode {
  const pid = n.node.parallel?.id;
  if (!pid) return n;
  const line = lineOf(c);
  let k = line.findIndex((m) => m.id === n.id);
  if (k < 0) return n;
  while (k + 1 < line.length && line[k + 1].node.parallel?.id === pid) k++;
  return line[k];
}

/** Round 20: the node after `n` on its chain's line (past `n`'s parallel
 * group), or null when it is the last. */
export function nextOf(c: Pick<ChainGraph, "nodes">, n: GraphNode): GraphNode | null {
  const line = lineOf(c);
  if (n.id === HEAD_ID) return line[0] || null;
  const k = line.findIndex((m) => m.id === groupLast(c, n).id);
  return k >= 0 ? line[k + 1] || null : null;
}

/** Round 20: may a stop join `next`'s parallel group (making one with it)?
 * A stop of a parallel-safe kind, and one that can still change — or one
 * already in a group still ahead of the flight. */
export function parallelOk(c: Pick<ChainGraph, "nodes" | "insertFrom">, next: GraphNode | null, kinds?: WireIntentCtx["kinds"]): next is GraphNode {
  if (!next || next.node.kind !== "stop" || !next.node.step) return false;
  if (!isParallelSafe(next.node.step.kind, kinds)) return false;
  if (next.node.editable) return true;
  if (!next.node.parallel) return false;
  const last = groupLast(c, next).node;
  return last.index !== undefined && last.index + 1 >= (c.insertFrom ?? 0);
}
/** What dropping a wire from `src` on `dst` does. Every intent names chains
 * by their KEY (`ChainGraph.key`: a session title or `"flight:<id>"`); a
 * handoff's `target` is `"flight:<id>"` (the API's own form). Only targets
 * that can still change light: a moved stop must be `editable`, a slot after
 * a node must be open (`canFollow`), a split's stops must all be pending. */
export function wireIntent(src: WireEnd, dst: WireEnd, ctx: WireIntentCtx = {}): WireIntent {
  if ("sky" in src) return NONE;
  const A = src.chain;
  const X = src.node;

  // An in port's wire end pulled off into empty sky: split there.
  if (src.side === "in") {
    if (!("sky" in dst) || isHead(X) || !isStopish(X.node) || !X.node.editable) return NONE;
    if (stopsOnlyChain(A) && X.id === firstNodeOf(A)?.id) return NONE; // the whole chain: nothing to split
    return { op: "split", chain: A.key, step: X.node, at: dst.sky };
  }

  // From an out port.
  if (!X.outPort) return NONE;
  if (isHead(X)) {
    if (A.head.kind !== "session") return NONE;
    if ("sky" in dst) return { op: "palette", chain: A.key, after: null, at: dst.sky };
    const B = dst.chain;
    if (B.key === A.key || !stopsOnlyChain(B) || !isChainStart(B, dst.node) || !A.head.session) return NONE;
    return { op: "attach", session: A.head.session, chain: B.key };
  }
  if (!canFollow(X.node, insertFromOf(A))) return NONE;
  // Round 20: X's next — when X already has one, a wire to empty sky adds
  // a stop in parallel with it.
  const N = nextOf(A, X);
  const Xa = groupLast(A, X).node; // "after X" = after X's whole group
  if ("sky" in dst) {
    if (parallelOk(A, N, ctx.kinds)) return { op: "parallel", chain: A.key, after: Xa, with: N.node, at: dst.sky };
    return { op: "palette", chain: A.key, after: Xa, at: dst.sky };
  }

  const B = dst.chain;
  const Y = dst.node;
  if (B.key === A.key && ctx.shift) {
    // Shift-drop on a stop of the same chain: it runs beside X's next.
    if (isHead(Y) || isBranchRow(Y.node) || Y.node.kind !== "stop" || !Y.node.step || !Y.node.editable) return NONE;
    if (!parallelOk(A, N, ctx.kinds) || Y.id === N.id || Y.id === X.id) return NONE;
    if (Y.node.parallel && Y.node.parallel.id === N.node.parallel?.id) return NONE;
    if (!isParallelSafe(Y.node.step.kind, ctx.kinds)) return NONE;
    return { op: "parallel", chain: A.key, after: Xa, with: N.node, step: Y.node };
  }
  if (B.key === A.key && isHead(Y)) {
    // Its own AGENT tile: a Loop after X back to the agent — it is prompted
    // again, then the chain runs again (only a session's chain has one).
    if (A.head.kind !== "session" || !A.headNode || !loopable(X.node)) return NONE;
    return { op: "loop", chain: A.key, from: Xa, to: A.headNode.node, agent: true };
  }
  if (B.key === A.key) {
    if (isHead(Y) || Y.node.index === undefined || X.node.index === undefined || isBranchRow(Y.node)) return NONE;
    if (Y.node.index > X.node.index) {
      // Y right after X: a stop that can change, not already there.
      if (Y.node.kind !== "stop" || !Y.node.editable) return NONE;
      if (Y.node.parallel && Y.node.parallel.id === X.node.parallel?.id) return NONE; // X's own group
      if (Y.node.index === loopSlotAfter(Xa)) return NONE;
      return { op: "move", chain: A.key, step: Y.node, after: Xa };
    }
    // At or before X (X itself too): a Loop after X back to Y.
    if (!loopable(X.node) || !loopable(Y.node)) return NONE;
    return { op: "loop", chain: A.key, from: Xa, to: Y.node };
  }

  // Another chain: only a stops-only chain, by where it starts.
  if (!stopsOnlyChain(B) || !isChainStart(B, Y)) return NONE;
  const asks = !!ctx.shift || B.head.kind === "trigger";
  if (asks) {
    if (A.head.kind !== "session" || !B.flightId) return NONE;
    return { op: "handoff", chain: A.key, from: Xa, target: "flight:" + B.flightId };
  }
  if (isHead(Y)) return NONE;
  return { op: "merge", chain: A.key, after: Xa, from: B.key };
}

/** Every node of `chains` a wire from `src` could land on (`wireIntent` not
 * `none`), by chain key — the host lights them (each chain's set is its
 * `SkyChainProps.targets`) while it drags. Chains with none are left out. */
export function wireTargets(src: WireEnd, chains: readonly ChainGraph[], ctx: WireIntentCtx = {}): Map<string, Set<string>> {
  const out = new Map<string, Set<string>>();
  for (const c of chains)
    for (const n of allOf(c)) {
      if (wireIntent(src, { chain: c, node: n, side: "in" }, ctx).op === "none") continue;
      if (!out.has(c.key)) out.set(c.key, new Set());
      out.get(c.key)!.add(n.id);
    }
  return out;
}
