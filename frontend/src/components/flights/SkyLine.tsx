/** One session's line in the Sky (docs/flights-sky-line.md): its title bar,
 * then its session diagram — the session box, its workers, the fast-track's
 * rungs or the flight's stops, the trailing + — with the bird on the box the
 * flight is at.
 *
 * Round 18 (docs/flights.md "Round 18", docs/flights-r18/sky.md): the line
 * draws as a CHAIN (SkyChain over lib/skyGraph `chainGraph`): a small label
 * (its handle and ⋯), then the session tile heading free-floating stop tiles
 * joined by wires, in the session's colour (`chainColor`). The session
 * tile's press opens its card (PaneCard, under the chain); a tile dragged
 * keeps its spot (`useNodeMoves` → `queueStopPos`); a port pressed hands the
 * wire drag to the host (`onPortDown`); the palette and a stop's dialog float
 * beside their tile (`ChainPanels`); the host reads the chain's graph from
 * `registerChain`. No ◧, no corner: a chain's tiles have one size. The
 * older notes below describe the row this replaced where they differ.
 *
 * The line is an isomorphism of the normal flow: press the session box (or a
 * worker's) and it opens in place into a card holding the SAME Pane the grid
 * draws for that title (`embedded`: no grip, no hide −) — Agent · Terminal ·
 * Diff · Queue · Map · Flight, the registry's terminals, the per-title tab —
 * resizable from its corner, ▣ folds it back into a box. A worker spawned
 * at one of the flight's stops is a BRANCH between that stop and the next
 * (docs/flights-branches.md) — it opens the same way, and is drawn only
 * there, never also below.
 *
 * The line's corner resizes its boxes (`boxW` × `boxH`, plane px of one stop
 * box): the canvas draws the ◧ tier nearest that width (compact → normal →
 * wide, what a box shows) and the line scales it uniformly to the width asked
 * for (`boxScale`) — a transform inside a sizer, so the line still measures
 * its drawn size, and `--sky-z` inside carries the scale so what counter-
 * scales (a box's toolbar, a menu) stays screen-sized. ◧ and the ⋯'s sizes
 * are presets of the same two numbers.
 *
 * The sky draws the roomy tier of boxes (`roomy`: bigger boxes, bigger type,
 * docs/flights-visibility.md). Flown stops stay boxes; the ⋯'s "Fold flown
 * stops" folds them into one `flown` pill on this line, and pressing the pill
 * unfolds them.
 *
 * The host (Sky.tsx) places the line at `layout.x/y`, drags it by the title
 * bar (`onDragStart`), persists `layout` (`onLayout`) and gives it room from
 * `onMeasure` — the line's size in plane px, read by a ResizeObserver. A
 * worker's open card is this line's own state (the host keeps one layout per
 * line); it reaches the host only as the line growing.
 *
 * Round 12 (docs/flights.md "As built: round 12 sky"): `draggable` false (the
 * sky's click mode) and the bar never starts a move. `registerDelete` hands
 * the host this line's Delete: a stop or group box leaves the line through
 * the canvas's own Remove (the undoable toast), a session's box or the line
 * itself asks inline to close that session. A press on the bar focuses the
 * line, so Delete has somewhere to land.
 *
 * Round 20 (docs/flights.md "Round 20" A, docs/flights-r20-frames.md): the
 * session is a FRAME round its chain — a soft rounded box in the session's
 * colour (`.skl-frame-box`, grown to every tile's box when one is dragged
 * left of / above the origin), its title bar the session's name · branch ·
 * state chip · where it is · ⋯ (the drag handle; a double-click renames).
 * The chain's first tile is the AGENT (SkyChain `sky-agent`): its name, what
 * it is doing now, its chip (or round 19's Ready + ▶ Run), the bird; a click
 * opens the terminal in its place, a right-click its menu (Open terminal,
 * Send a prompt…, Stop, then the session's own ⋯ items). Sub-sessions are
 * small frames under it (`subFramesOf` / `subFrameBoxes`). */

import { useEffect, useMemo, useRef, useState, type JSX, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import { setView, showInSky } from "../../lib/viewMode";
import { BOX_PRESETS, boxScale, clampBox, lodFor, nearLines } from "../../lib/skyLayout";
import { nameTakenBy, windowName } from "../../lib/windowName";
import { toast } from "../../lib/toast";
import { renameSession } from "../../lib/renameSession";
import { useUi } from "../../state/store";
import type { Instance } from "../../api/types";
import { useFlightKinds, useFlights } from "../../state/queries";
import { closeSession, liveWorkersOf, commitSession, selectSession } from "../../lib/sessionActions";
import { reopenClosed, runningWord, sessionOpen } from "../../lib/skyClose";
import { nodeById, nodeSession, removableBox, removalNeedsAsk, type ClickMods } from "../../lib/skySelect";
import { pushUndo } from "../../lib/skyUndo";
import { deriveSessionState, idleUncommittedHint, idleUncommittedText, type IdleUncommitted, type SessionState, type SessionTone } from "../../lib/sessionState";
import { carryOn } from "../../lib/sendPrompt";
import { reviveSession, startSession } from "../../lib/revive";
import { ACTION_WORDS, STATE_WORDS } from "../../lib/stateWords";
import { stateChipClass } from "../ui/StateChip";
import { headChip, whereBesideHeadChip } from "./skyChip";
import { atHaltPoint, birdPerch, collapseFlown, drawnIndexes, flownCount, lineWhere, type Diagram, type DiagramNode } from "../../lib/flightDiagram";
import { BIRD_LANE, BIRD_LANE_EMPTY, NODE_W, TILE, chainColor, chainGraph, type ChainHead, type GraphNode } from "../../lib/skyGraph";
import { ageOf, ageWord, fmtDuration, routeClock, segmentTitle, segmentsFor, totalSeconds, type LineSegment } from "../../lib/lineTime";
import type { Flight, FlightPlan, FlightRow, FlightState, StepKindDef } from "../../lib/flights";
import { sessionGone } from "../../lib/flights";
import { routeMenuItems } from "./FlightStrip";
import { Confirm } from "../ui/Confirm";
import { DialogIsland } from "./DialogIsland";
import { planToSave, savedWords } from "../../lib/groundedLines";
import { savePlan } from "../../lib/flightsApi";
import { errMsg } from "../../lib/format";
import { SaveRouteAsk } from "./StopShelf";
import { OverflowMenu, type MenuItem } from "../OverflowMenu";
import { Pane } from "../grid/Pane";
import { focusMainWindow, focusPopout, isViewWindow, usePopouts } from "../../lib/popout";
import { postLink, useHeldByMain } from "../../lib/windowLink";
import { leaseTerms, releaseTerms } from "../../lib/terminals";
import type { BoxSizeName } from "./FlywayCanvas";
import { agentMenuItems, pillAimer, useAgentMenu, useChainMenu, type AgentMenuItem } from "./useChainMenu";
import { ReadyHead } from "./ReadyHead";
import { SkyChain, agentStep, agentTitle, hangFromAgent, subFrameBoxes, subFramesOf } from "./SkyChain";
import { taskLineOf } from "../sidebar/TaskLine";
import { MidName } from "../sidebar/MidName";
import { widestBar } from "./barRoom";
import { deviceTagOf } from "./skyDevices";
import { ChainPanels } from "./SkyWires";
import { HEAD, useChainEntry, useNodeMoves, useTourHooks, type ChainEntry } from "./useSkyWiring";
import { nodeIndexes, usePromoteStops, useSessionLine, type LineSource } from "./useSessionLine";
import { OwedNote } from "./PerchAsks";
import { owedGroups, owedNoteOf } from "../../lib/stopAsks";
import { atGlance } from "./glance";
import "./SkyLine.css";
import "./SkyVisibility.css";
import { Icon } from "../../icons";

export interface SkyLineLayout {
  x: number;
  y: number;
  size: "compact" | "normal" | "wide";
  open: boolean;
  paneW?: number;
  paneH?: number;
  pinned?: boolean;
  /** The boxes' size (plane px of one stop box), from the corner or a ◧
   * preset; unset, the `size` preset's numbers. */
  boxW?: number;
  boxH?: number;
}

export interface SkyLineProps {
  title: string;
  rows: Instance[];
  plans: FlightPlan[];
  layout: SkyLineLayout;
  onLayout(patch: Partial<SkyLineLayout>): void;
  focused: boolean;
  onFocus(): void;
  zoom: number;
  onDragStart?(e: React.PointerEvent): void;
  onMeasure?(w: number, h: number): void;
  dropFlyway?: FlightPlan | null;
  /** In the Sky's selection, as a whole line. */
  selected?: boolean;
  /** Its stop boxes in the Sky's selection (node ids). */
  highlighted?: ReadonlySet<string>;
  /** A click on a stop box — Ctrl/⌘ toggles it, Shift ranges from the
   * anchor, a plain one sets the anchor — for the host's multi-selection
   * (lib/skySelect `clickSelect`; SkyChain `onModSelect`). */
  onModSelect?(n: DiagramNode, mods: ClickMods, order: string[]): void;
  /** The selected boxes dragged onto another box of this line: they move
   * right after it (null: to the front). */
  onSelectionDrop?(target: DiagramNode | null): void;
  /** False in the sky's click mode: the bar never starts a move. */
  draggable?: boolean;
  /** The host's handle on this line's Delete (null when the line goes): given
   * a box's node id ("" = the line itself), it acts and says whether it did. */
  registerDelete?(fn: ((node: string) => boolean) | null): void;
  /** A grounded line dragged by its bar is over this one: the drop puts its
   * stops on this session (docs/flights.md "As built: round 13 sky"). */
  mergeTarget?: boolean;
  /** Round 18: the host's handle on this chain (its graph, where it sits, its
   * palette) — the wiring and the cross-chain wires read it. */
  registerChain?(e: ChainEntry | null): void;
  /** A port (or the +) pressed: the host runs the wire drag. */
  onPortDown?(node: GraphNode, side: "in" | "out", e: React.PointerEvent<HTMLElement>): void;
  /** The tiles a wire being drawn could land on, and the one under it. */
  targets?: ReadonlySet<string>;
  over?: string | null;
}

/** The kinds before their query has loaded (one object: the chain's graph
 * is memoized on it). */
const NO_KINDS: StepKindDef[] = [];

/** The sky's handle on a line's Delete: a box's node id ("" = the line). */
export type LineDelete = (node: string) => boolean;

/** The undo entry for sessions the sky closed (lib/skyUndo): Ctrl+Z reopens
 * them from Recently closed, newest first (`undoLastClose`, the Ctrl+Shift+T
 * road). closeSession's own toast keeps its own Undo; once every one of them
 * is open again (that toast pressed, Ctrl+Shift+T) the entry lapses. */
/** Whether a branch only says the session's name again ("you/write-tests-list"
 * on write-tests-list): the bar leaves it off, so a narrow box keeps the
 * name and the state instead of a stub ("write-tests-list c", judge 8
 * finding 10). Pure. */
export function branchSaysName(branch: string, name: string): boolean {
  const last = branch.split("/").pop() || "";
  const norm = (s: string) => s.trim().toLowerCase().replace(/[\s_]+/g, "-");
  return !!last && norm(last) === norm(name);
}

export function pushCloseUndo(titles: readonly string[]) {
  if (!titles.length) return;
  pushUndo({
    label: titles.length === 1 ? "Close “" + windowName(titles[0]) + "”" : "Close " + titles.length + " sessions",
    undo: () => reopenClosed(titles),
    valid: () => titles.some((t) => !sessionOpen(t)),
  });
}

/** Close a session from the sky, undoably (Ctrl+Z, or the toast's Undo). */
export async function closeLine(title: string): Promise<void> {
  await closeSession(title);
  if (!sessionOpen(title)) pushCloseUndo([title]);
}

/** Round 21 (JUDGE-R21-1 #5): what a session's FRAME says at a glance. The
 * frame box is neutral (theme surfaces); this state drives its border
 * (SkyLine.css `.skl-frame[data-frame=…]`): `you` amber + a soft glow,
 * `halted` / `broken` red, `working` the accent with a slow breathing cue,
 * `done` the whole route at reduced emphasis (full on hover / focus),
 * `ready` and `idle` the plain neutral frame. The session's identity colour
 * is only the small dot by its name.
 *
 * Read from what the line already knows, first match wins: the route halted
 * → `halted`; the session broken (offline, setup failed) → `broken`; a route
 * parked on you, the session's Needs-you state (a question, failing checks)
 * or a behavior waiting on you → `you`; the route
 * running or the agent working → `working`; the route finished (still drawn,
 * or `landed`) → `done`; built and waiting for ▶ Run → `ready`; else `idle`.
 *
 * A running route whose current stop is HELD by its session (the agent at
 * its usage limit — an offline one is `broken` already) is `held`: a still
 * dashed frame in the waiting tone, no breathing.
 *
 * A PAUSED route (a person paused it) is `paused`: a calm dashed frame — no
 * red, no amber, no breathing — so it never reads as one still running.
 * Paused at a halt point (`haltPoint`: it waits on the person to Carry on)
 * is `you`. A halt point reached on an old server (state `halted`, nothing
 * failed) is `you` too, never red.
 *
 * Idle on uncommitted changes (lib/sessionState `uncommitted`) is NOT `you`:
 * its tone is neutral, so the frame stays as calm as any idle one, and the
 * bar carries a quiet note instead (`UncommittedNote`). */
export type FrameState = "you" | "halted" | "broken" | "working" | "held" | "paused" | "done" | "ready" | "idle";
export function frameState(s: { flight?: FlightState | null; landed?: boolean; tone?: SessionTone | null; behaviorsYou?: boolean; haltPoint?: boolean; held?: boolean }): FrameState {
  const f = s.flight || null;
  if (f === "halted" && !s.haltPoint) return "halted";
  if (s.tone === "broken") return "broken";
  if (f === "waiting_you" || s.tone === "attention" || s.behaviorsYou || ((f === "paused" || f === "halted") && s.haltPoint)) return "you";
  if (f === "paused") return "paused";
  // Round 5: the route runs but its stop is held by the session (agent
  // offline / limited — lib/flightDiagram `heldMark`): never "working".
  if (s.held) return "held";
  if (f === "running" || s.tone === "working" || s.tone === "verifying") return "working";
  if (f === "done" || s.landed) return "done";
  if (f === "ready") return "ready";
  return "idle";
}

/** An open card's pane, in plane px: its default and its floor. */
export const PANE_W = 720;
export const PANE_H = 460;
export const PANE_MIN_W = 360;
export const PANE_MIN_H = 240;
/** The card's own head (the name and ▣) above the pane. */
export const CARD_HEAD_H = 30;

const SIZES: readonly BoxSizeName[] = ["compact", "normal", "wide"];

/** Round 15: the time under the line — a 4px ruler, one segment per flown
 * stop proportional to how long it took (lib/lineTime `segmentsFor`), its
 * hover title "Checks · 12 min", the total at the right end. Nothing to show
 * (no stop has flown, or none took any time) draws nothing. */
export function LineRuler({ segments }: { segments: readonly LineSegment[] }) {
  const total = totalSeconds(segments);
  if (!segments.length || total <= 0) return null;
  return (
    <div className="skl-ruler" role="img" aria-label={"Time so far: " + fmtDuration(total) + " over " + segments.length + (segments.length === 1 ? " stop" : " stops")} data-no-drag>
      <div className="skl-ruler-bar">
        {segments.map((s) => (
          <span key={s.step} className={"skl-ruler-seg skl-ruler-" + s.state} style={{ flexGrow: Math.max(s.seconds, total / 200) }} title={segmentTitle(s)} data-step={s.step} />
        ))}
      </div>
      <span className="skl-ruler-total" title={"Time spent so far"}>
        {fmtDuration(total)}
      </span>
    </div>
  );
}

/** ◧: compact → normal → wide → compact. */
export const nextSize = (s: BoxSizeName): BoxSizeName => SIZES[(SIZES.indexOf(s) + 1) % SIZES.length];

/** A ◧ preset as a layout patch: its name and its two numbers. */
export const presetPatch = (s: BoxSizeName): Partial<SkyLineLayout> => ({ size: s, boxW: BOX_PRESETS[s].w, boxH: BOX_PRESETS[s].h });

/** The corner handle's drag, in plane px: the line's drawn canvas (`cw` ×
 * `ch`, at box width `bw`) follows the pointer's travel (`dx`, `dy`) along the
 * axis it moved most, and the box size follows the canvas. The height is the
 * tier's, scaled the same (the scale is uniform). */
export function dragBox(start: { cw: number; ch: number; bw: number }, dx: number, dy: number): { w: number; h: number } {
  const rw = start.cw > 0 ? (start.cw + dx) / start.cw : 1;
  const rh = start.ch > 0 ? (start.ch + dy) / start.ch : 1;
  const r = Math.abs(rw - 1) >= Math.abs(rh - 1) ? rw : rh;
  const w = clampBox(start.bw * r, 0).w;
  const { size, k } = boxScale(w);
  return clampBox(w, BOX_PRESETS[size].h * k);
}

/** A card's pane size, never under the floor. */
export function clampPane(w: number, h: number): { w: number; h: number } {
  return { w: Math.max(PANE_MIN_W, Math.round(w)), h: Math.max(PANE_MIN_H, Math.round(h)) };
}

type LineCanvas = ReturnType<typeof useSessionLine>["canvas"];

/** A line's canvas props for a diagram with a `flown` pill. The canvas counts
 * a stop by its place among the DRAWN stops (`drawnIndexes`), the flight by
 * its index: every index (a move, an insert, a drop) and every node handed
 * back (a pick, a remove, a box's own parts) returns to the flight's own on
 * the way out. Without a pill: unchanged. */
export function flownCanvas(d: Diagram, canvas: LineCanvas): { diagram: Diagram; canvas: LineCanvas } {
  const off = flownCount(d);
  if (!off) return { diagram: d, canvas };
  const byId = new Map(d.nodes.map((n) => [n.id, n]));
  const orig = (n: DiagramNode) => byId.get(n.id) || n;
  const c = canvas;
  return {
    diagram: drawnIndexes(d),
    canvas: {
      ...c,
      onSelect: c.onSelect && ((n) => c.onSelect!(orig(n))),
      onOpen: c.onOpen && ((n) => c.onOpen!(orig(n))),
      onInsert: c.onInsert && ((at) => c.onInsert!(at + off)),
      onRemove: c.onRemove && ((n) => c.onRemove!(orig(n))),
      onMove: c.onMove && ((from, to) => c.onMove!(from + off, to + off)),
      onDuplicate: c.onDuplicate && ((n) => c.onDuplicate!(orig(n))),
      onDropStop: c.onDropStop && ((kind, at) => c.onDropStop!(kind, at === null ? null : at + off)),
      renderInBox: c.renderInBox && ((n) => c.renderInBox!(orig(n))),
      sizeOf: c.sizeOf && ((n, b) => c.sizeOf!(orig(n), b)),
    },
  };
}

interface CardProps {
  inst: Instance;
  w: number;
  h: number;
  zoom: number;
  onSize(w: number, h: number): void;
  onClose(): void;
}

/** A box opened into its session: the head (the name, ▣), the real pane, and
 * the corner that resizes it (plane px — the pointer's travel over the zoom). */
function PaneCard({ inst, w, h, zoom, onSize, onClose }: CardProps) {
  const grab = useRef<{ id: number; sx: number; sy: number; w: number; h: number } | null>(null);
  const [live, setLive] = useState<{ w: number; h: number } | null>(null);
  const cur = live || clampPane(w, h);
  // In a window of its own (lib/popout): its terminals are THERE — a second
  // attach here would fight it over the size. A row that goes to it instead.
  const popped = usePopouts((s) => s.titles.has(inst.title));
  // The Sky in a window of its own (lib/popout): a session the main window's
  // grid has on screen is THERE (lib/windowLink "held") — the same rule.
  const viewWin = isViewWindow();
  const heldByMain = useHeldByMain(inst.title) && viewWin && !popped;
  const elsewhere = popped || heldByMain;
  // ... and this window's terminal for it goes at once, before the two fight.
  useEffect(() => {
    if (heldByMain) releaseTerms(inst.title);
  }, [heldByMain, inst.title]);
  // That window has no grid to release a card's terminals: the card holds
  // them while it shows the pane (lib/terminals leaseTerms).
  useEffect(() => {
    if (!viewWin || elsewhere) return;
    return leaseTerms(inst.title);
  }, [viewWin, elsewhere, inst.title]);
  const z = zoom || 1;

  const down = (e: ReactPointerEvent<HTMLSpanElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    grab.current = { id: e.pointerId, sx: e.clientX, sy: e.clientY, w: cur.w, h: cur.h };
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* a synthetic event has no capture */
    }
  };
  const move = (e: ReactPointerEvent<HTMLSpanElement>) => {
    const g = grab.current;
    if (!g || g.id !== e.pointerId) return;
    setLive(clampPane(g.w + (e.clientX - g.sx) / z, g.h + (e.clientY - g.sy) / z));
  };
  const up = (e: ReactPointerEvent<HTMLSpanElement>) => {
    const g = grab.current;
    if (!g || g.id !== e.pointerId) return;
    grab.current = null;
    // Persisted once, on release; the drag itself only redraws.
    if (live) onSize(live.w, live.h);
    setLive(null);
  };

  return (
    <div
      className="skl-card sky-own-scroll"
      data-no-drag
      style={{ width: cur.w, height: elsewhere ? undefined : cur.h + CARD_HEAD_H }}
      // A double-click on the card's top — its own head, or the pane's head
      // under it (not its buttons, tabs or fields) — folds it back into a box.
      onDoubleClick={(e) => {
        const t = e.target as HTMLElement;
        if (!t.closest(".skl-card-head, .pane-head") || t.closest("button, input, textarea, select, a, [role='tab'], [contenteditable='true']")) return;
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }}
    >
      <div className="skl-card-head" title="Double-click to fold it back into the route">
        <span className="skl-card-name">{windowName(inst.title)}</span>
        <button type="button" className="skl-card-fold" aria-label={"Fold " + windowName(inst.title) + " back into the route"} title="Back to the route" onClick={onClose}>
          ▣
        </button>
      </div>
      {elsewhere ? (
        <div className="skl-card-popped">
          <Icon name="popout" size={14} />
          <span className="skl-card-popped-words">{popped ? "In its own window" : "On the main window"}</span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              if (popped) {
                focusPopout(inst.title);
                return;
              }
              postLink({ t: "select", title: inst.title });
              focusMainWindow();
            }}
            title={popped ? "Bring its window to the front" : "Bring the main window to the front, on this session"}
          >
            Show
          </button>
        </div>
      ) : (
        <div className="skl-card-pane" style={{ height: cur.h }}>
          {/* Keyed by title: a pane open in the grid too keeps its terminal. */}
          <Pane key={inst.title} inst={inst} embedded />
        </div>
      )}
      {!elsewhere && <span
        className="skl-resize"
        role="separator"
        tabIndex={0}
        aria-label={"Resize " + windowName(inst.title) + "'s card"}
        title="Drag to resize"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
      />}
    </div>
  );
}

/** The Sky's state chip: the design system's StateChip (components/ui) in
 * the table's word (`headChip`, UX unity pass 2, judge M3) — "Paused", not
 * "Paused before Push"; "Offline", not "Offline · Restart". The sentence a
 * state carries goes in the tooltip (and the bar's where-line). `className`
 * is layout only; the chip's look is the system's.
 *
 * An Offline agent's remedy is its own button beside the chip, never in it
 * (common.md: Offline's action is Restart): Restart relaunches the agent,
 * resuming its conversation (lib/revive reviveSession); one held offline
 * after a crash (lib/heldOffline) is started by the same button
 * (startSession, which releases the hold). An Offline agent on another
 * device (not restartable here) gets the chip alone. */
export function SkyStateChip({ ss, inst, title, className }: { ss: SessionState; inst?: { asking?: { kind?: unknown } | null } | null; title: string; className: string }) {
  const [busy, setBusy] = useState(false);
  const c = headChip(ss, inst);
  const chip = (
    <span className={className + " " + stateChipClass(c.tone, "sm")} title={c.title || undefined}>
      {c.label}
    </span>
  );
  const held = !!ss.held;
  if (!held && !(ss.state === "offline" && ss.restartable)) return chip;
  return (
    <>
      {chip}
      <button
        type="button"
        className="btn btn-primary btn-sm sky-restart"
        title={ss.hint}
        aria-label={held ? "Restart the agent (offline since a crash)" : "Restart the agent"}
        disabled={busy}
        // The tile drags and opens on the pointer: the button is its own.
        onPointerDown={(e) => e.stopPropagation()}
        onDoubleClick={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          setBusy(true);
          void (held ? startSession(title) : reviveSession(title)).finally(() => setBusy(false));
        }}
      >
        {busy ? "Restarting…" : ACTION_WORDS.restart}
      </button>
    </>
  );
}

/** The frame bar's quiet note for a session idle on uncommitted changes
 * (lib/sessionState `uncommitted`): "3 files uncommitted · idle 25m", then
 * what you can do — Commit… (the Commit dialog) and Carry on (tells the agent
 * to finish). Neutral surfaces, no glow, no breathing: a fact, not a request.
 * A row from another device says the words only (its actions are there). */
export function UncommittedNote({ title, u, local }: { title: string; u: IdleUncommitted; local: boolean }) {
  const [busy, setBusy] = useState(false);
  // The bar drags on the pointer: the note's buttons are their own.
  const own = {
    onPointerDown: (e: ReactPointerEvent) => e.stopPropagation(),
    onDoubleClick: (e: React.MouseEvent) => e.stopPropagation(),
  };
  return (
    <span className="skl-uncommitted" title={idleUncommittedHint(u)} data-no-drag>
      <span className="skl-uncommitted-text">{idleUncommittedText(u)}</span>
      {local && (
        <>
          <button
            type="button"
            className="linklike skl-uncommitted-act"
            title="Commit these changes (opens the Commit dialog)"
            {...own}
            onClick={(e) => {
              e.stopPropagation();
              commitSession(title);
            }}
          >
            Commit…
          </button>
          <button
            type="button"
            className="linklike skl-uncommitted-act"
            title="Tell the agent to carry on: finish the work, or say what is blocking it"
            disabled={busy}
            {...own}
            onClick={(e) => {
              e.stopPropagation();
              setBusy(true);
              void carryOn(title).finally(() => setBusy(false));
            }}
          >
            {busy ? "Sending…" : "Carry on"}
          </button>
        </>
      )}
    </span>
  );
}

/** Whether a line has finished stops to fold into one pill (the ⋯'s "Fold
 * finished stops" / "Show finished stops"), read off the diagram the line
 * already drew: folded, it holds the pill; unfolded, the fold is tried on
 * it. No second diagram is built for this. */
export function hasFlownToFold(d: Diagram, folded: boolean): boolean {
  return flownCount(folded ? d : collapseFlown(d)) > 0;
}

/** A Sky line's ⋯ items for its route: Pause / Carry on, Stop the route
 * (asks first) and Fly again, the same items as the pane strip's ⋯
 * (FlightStrip `routeMenuItems`), drawn as a group of their own. None when
 * the line has no route. */
export function lineRouteItems(flight: Flight | null | undefined, onCancelAsk: () => void, rows: readonly Instance[]): MenuItem[] {
  if (!flight) return [];
  const items = routeMenuItems(flight, onCancelAsk, sessionGone(flight, rows));
  return items.map((it, i) => (i === 0 ? { ...it, className: [it.className, "skl-mi-group"].filter(Boolean).join(" ") } : it));
}

export function SkyLine(p: SkyLineProps): JSX.Element {
  const flights = useFlights().data;
  const kinds = useFlightKinds().data;
  const src: LineSource = useMemo(() => ({ rows: p.rows, flights, kinds: kinds || NO_KINDS, plans: p.plans }), [p.rows, flights, kinds, p.plans]);
  const line = useSessionLine(p.title, src, { family: true, askRunning: true, listenBehaviors: true, onSession: (t) => selectSession(t) });
  // A rename redraws the line (its name is read through windowName).
  useUi((s) => s.aliases[p.title]);
  const name = windowName(p.title);
  // What has flown stays as tiles until this line folds it into one pill
  // (`line.foldFlown`): the hook draws the diagram with the fold and the
  // open groups.
  const { foldFlown, setFoldFlown } = line;
  const folds = useMemo(() => hasFlownToFold(line.diagram, foldFlown), [line.diagram, foldFlown]);
  // Workers' open cards, by the worker's title (their pane sizes with them).
  const [kids, setKids] = useState<Record<string, { w: number; h: number }>>({});
  const rootRef = useRef<HTMLDivElement>(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const measureRef = useRef(p.onMeasure);
  measureRef.current = p.onMeasure;
  // What the tiles show at this zoom (far / mid / near).
  const lod = lodFor(p.zoom || 1);
  const glance = atGlance(p.zoom);

  // The host lays the lines out from what each one measures (plane px: the
  // zoom is a transform, offset sizes don't see it) — the chain's graph box,
  // its label and any open card — at its widest: the bar as drawn at the
  // smallest zoom (`widestBar`), so the spots hold at every zoom.
  useEffect(() => {
    const el = rootRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let last = "";
    const read = () => {
      const w = Math.max(el.offsetWidth, widestBar(el));
      const h = el.offsetHeight;
      const k = w + "x" + h;
      if (!w || !h || k === last) return;
      last = k;
      measureRef.current?.(w, h);
    };
    const ro = new ResizeObserver(read);
    ro.observe(el);
    // The bar's text can change with no change to its width at this zoom
    // (a longer state at 100 %): read again, once a frame at most.
    const bar = el.querySelector(":scope > .skl-frame-bar");
    let frame = 0;
    const mo =
      bar && typeof MutationObserver !== "undefined"
        ? new MutationObserver(() => {
            if (!frame) frame = requestAnimationFrame(() => ((frame = 0), read()));
          })
        : null;
    if (bar) mo?.observe(bar, { childList: true, subtree: true, characterData: true });
    read();
    return () => {
      ro.disconnect();
      mo?.disconnect();
      cancelAnimationFrame(frame);
    };
  }, []);

  // A worker that left (closed, re-parented) takes its card with it.
  useEffect(() => {
    const gone = Object.keys(kids).filter((t) => !p.rows.some((r) => r.title === t && r.parent === p.title));
    if (gone.length) setKids((k) => Object.fromEntries(Object.entries(k).filter(([t]) => !gone.includes(t))));
  }, [p.rows, p.title, kids]);

  const row = line.row;
  const ss = deriveSessionState(row || {});
  // The agent tile's chip: what the AGENT is doing (Working, Idle, Question…).
  // Where the route waits is the bar's and the stop's to say, not the agent's
  // (lib/flightDiagram `sessionBox` reads the head the same way).
  const agentSs = row ? deriveSessionState({ ...row, flight: null }) : ss;
  // Round 21: the frame's state (its border), from the route and the session.
  const frame = row
    ? frameState({
        flight: line.flight?.state || (row.flight as FlightRow | null | undefined)?.state,
        landed: !!line.landedId,
        tone: ss.tone,
        behaviorsYou: line.behaviors.mark?.tone === "you",
        haltPoint: atHaltPoint(line.flight),
        held: line.diagram.nodes.some((n) => !!n.held),
      })
    : "idle";
  const rowOf = (t: string | undefined) => (t ? p.rows.find((r) => r.title === t) : undefined);

  // Round 18: the line is a CHAIN (lib/skyGraph): the session tile heads it
  // (its name, state chip and bird, in the session's colour), its stops are
  // free-floating tiles at their saved spots, wires join their ports.
  const where = row ? lineWhere(line.diagram) : "";
  const moves = useNodeMoves(line.flight?.id, line.graphDiagram, p.title);
  // The bird over the current stop, if any: its lane is room only it uses.
  const bird = birdPerch(moves.diagram);
  const sessionNode = useMemo(() => moves.diagram.nodes.find((n) => n.kind === "session" && n.row === "main"), [moves.diagram]);
  // The head is the session's AGENT (round 20). UX unity pass 2 (judge M8):
  // its label is the step it is on (`agentStep`: the stop the route is at,
  // else what the agent is doing), not the CLI's name on every card — that
  // stays in its hover. What the session is FOR is the card's subtitle
  // (`purpose`, under the bar), so the tile no longer repeats the task.
  const agent = agentTitle(row?.provider || row?.program, row?.program);
  const step = agentStep(row, moves.diagram.nodes, agentSs.label);
  // Started from another of your devices: where from
  // ("from tripwire-send on EthanLaptop2026").
  const headSub = row?.origin?.label || "";
  const head: ChainHead = useMemo(
    () => ({ kind: "session", title: step, sub: headSub, session: p.title, color: chainColor(p.title), node: sessionNode }),
    [step, headSub, p.title, sessionNode]
  );
  // The card's subtitle: the session's purpose (common.md "Purpose"), else
  // its task line — the rail row's words, from the one helper.
  const purpose = row ? taskLineOf(row) : { text: "", title: "" };
  // A route from another of your devices wears its device's name (M7).
  const deviceTag = deviceTagOf(row);
  // Each sub-session's frame: its agent and its own chain, if it flies one.
  const subFrames = useMemo(() => subFramesOf(p.rows, p.title, flights, kinds), [p.rows, p.title, flights, kinds]);
  // An open sub-session's card takes its tile's place: the graph gives it a
  // card-sized box and the other branches make room (the owner: sub-sessions
  // should open like the session does, not below).
  // Every other sub-session takes its small frame's box.
  // The session's behaviors (docs/behaviors.md §1): the LAST tile of the
  // chain (or its Verify stop) — already on `line.graphDiagram` — whose card
  // opens in the tile's place.
  const behaviors = line.behaviors;
  const big = useMemo(() => {
    const open: Record<string, { w: number; h: number }> = {};
    for (const [t, ks] of Object.entries(kids)) {
      const c = clampPane(ks.w, ks.h);
      open[t] = { w: c.w, h: c.h + CARD_HEAD_H };
    }
    return { ...subFrameBoxes(moves.diagram.nodes, subFrames, open), ...behaviors.big(moves.diagram) };
  }, [kids, moves.diagram, subFrames, behaviors.big]);
  const graph = useMemo(() => chainGraph(hangFromAgent(moves.diagram), { head, key: p.title, flightId: line.flight?.id || "", big }), [moves.diagram, head, p.title, line.flight?.id, big]);
  useChainEntry(p.registerChain, graph, wrapRef, line.paletteAfter, line.paletteParallel);
  // The frame grows to a tile dragged left of / above the chain's origin.
  const frameX = Math.min(0, Math.floor(graph.bbox.x));
  const frameY = Math.min(0, Math.floor(graph.bbox.y));
  useTourHooks(wrapRef, { ".sky-head": "sky-session-box", ".sky-node:not(.sky-head):not(.sky-subframe)": "sky-stop" });
  const gc = line.graphCanvas;
  // Round 18: a tile's right-click menu; a Loop's pill dragged onto a stop re-aims it.
  const chainMenu = useChainMenu(gc, line.flight?.id || line.landedId, { steps: line.flight?.steps, kinds, ended: line.landed });
  const agentMenu = useAgentMenu();
  const onPillDown = pillAimer(graph, gc.onLoopTo);

  const foldKid = (t: string) => setKids((k) => Object.fromEntries(Object.entries(k).filter(([x]) => x !== t)));
  // A press on the head that moved was the line's drag, not a click on it.
  const press = useRef<{ x: number; y: number; moved: boolean }>({ x: 0, y: 0, moved: false });
  const toggleKid = (t: string) => {
    if (kids[t]) foldKid(t);
    else setKids((k) => ({ ...k, [t]: { w: PANE_W, h: PANE_H } }));
  };
  const onOpen = (n: DiagramNode) => {
    if (n.kind === "session" && press.current.moved) return;
    if (behaviors.onOpen(n)) return;
    if (n.kind === "flown") setFoldFlown((x) => !x);
    else if (n.kind === "session") p.onLayout({ open: !p.layout.open });
    else if ((n.kind === "child" || n.kind === "branch") && n.session) toggleKid(n.session);
    else gc.onOpen?.(n);
  };

  // Round 20: the frame's bar renames on a double-click (as the rail's row
  // does: the session itself, refused when another session already has
  // that name).
  const [naming, setNaming] = useState<string | null>(null);
  const named = useRef(false);
  const startRename = () => {
    named.current = false;
    setNaming(name);
  };
  const endRename = (save: boolean) => {
    if (named.current) return;
    named.current = true;
    const next = (naming ?? "").trim();
    setNaming(null);
    rootRef.current?.focus({ preventScroll: true });
    if (!save || !next || next === name) return;
    const taken = nameTakenBy(p.title, next);
    if (taken) {
      toast("Another session is already named “" + next + "”", { error: true });
      return;
    }
    void renameSession(p.title, next);
  };

  const onBarDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    if ((e.target as Element).closest("button, summary, a, input, textarea, [data-no-drag]")) return;
    // Delete next lands on the line (its close question), not on the page.
    rootRef.current?.focus({ preventScroll: true });
    if (p.draggable === false) return;
    p.onDragStart?.(e);
  };
  // The head tile is the chain's handle too (SkyChain lets its press bubble).
  const onChainDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    press.current = { x: e.clientX, y: e.clientY, moved: false };
    const t = e.target as Element;
    if (t.closest(".sky-head") && !t.closest("[data-port], [data-no-drag], button")) onBarDown(e);
  };

  // Delete from the sky: a stop or group tile through the line's own Remove
  // (the undoable toast; the stop a running flight is at asks first); a
  // session's tile, or the line itself, closes it — at once with Undo when
  // its agent is idle, asked first while it works or asks (round 14).
  const [closing, setClosing] = useState("");
  const [closeBusy, setCloseBusy] = useState(false);
  const askClose = (t: string) => {
    // A lead with workers has the team's one question (closeSession asks it).
    if (liveWorkersOf(t).length) void closeLine(t);
    else if (removalNeedsAsk({ kind: "session", row: p.rows.find((r) => r.title === t) })) setClosing(t);
    else void closeLine(t);
  };
  const deleteBox: LineDelete = (node) => {
    const t = node && node !== HEAD ? nodeSession(node) : p.title;
    if (t) {
      askClose(t);
      return true;
    }
    const n = nodeById(line.graphDiagram.nodes, node);
    // The stop the flight is at can't change, but it can come off (it asks
    // first while the flight runs: useSessionLine's `removeAsk`).
    const here = !!n && !!line.flight && (n.kind === "stop" || n.kind === "group") && nodeIndexes(n).includes(line.flight.cursor);
    if (!(removableBox(n) || here) || !gc.onRemove) return false;
    gc.onRemove(n!);
    return true;
  };
  const deleteRef = useRef(deleteBox);
  deleteRef.current = deleteBox;
  const register = p.registerDelete;
  useEffect(() => {
    if (!register) return;
    register((node) => deleteRef.current(node));
    return () => register(null);
  }, [register]);
  const closeNow = async () => {
    setCloseBusy(true);
    try {
      await closeLine(closing);
    } finally {
      setCloseBusy(false);
      setClosing("");
    }
  };

  const promote = usePromoteStops(line.flight);
  // "Save as a route…": the name asked inline (null: not asking).
  const [savingAs, setSavingAs] = useState<string | null>(null);
  const [saveBusy, setSaveBusy] = useState(false);
  const routeSteps = line.flight?.steps || [];
  const saveRoute = async (asked: string) => {
    setSaveBusy(true);
    try {
      const saved = await savePlan(planToSave(asked, routeSteps, p.plans, { fresh: true }));
      setSavingAs(null);
      toast(savedWords(saved?.name || asked, false));
    } catch (err) {
      toast("Saving the route failed: " + errMsg(err), { error: true });
    } finally {
      setSaveBusy(false);
    }
  };
  // The ⋯, in groups (a group's first item draws the rule above it): the
  // session · how the line looks · what flies on it · closing it.
  const items: MenuItem[] = [
    p.layout.open
      ? { key: "open", label: "Fold the session back", title: "Back to its agent's stop on the route", onSelect: () => p.onLayout({ open: false }) }
      : { key: "open", label: "Open session", title: "Its agent's terminal, here in place of the agent's stop", onSelect: () => p.onLayout({ open: true }) },
    {
      key: "grid",
      label: "Open in Terminals",
      title: "Switch to Terminals with this session selected",
      onSelect: () => {
        selectSession(p.title);
        setView("grid");
      },
    },
    { key: "only", label: "Show only this route", title: "This session: one route, filling the Canvas", onSelect: () => showInSky(p.title) },
    ...(folds
      ? [{ key: "flown", label: foldFlown ? "Show finished stops" : "Fold finished stops", title: "The stops this route has already run: each on its own, or one pill", className: "skl-mi-group", onSelect: () => setFoldFlown((x) => !x) }]
      : []),
    p.layout.pinned
      ? { key: "tidy", label: "Tidy this route", title: "Forget where you put it: back to its place in the rows", onSelect: () => p.onLayout({ pinned: false }) }
      : { key: "pin", label: "Pin here", title: "Keep this route where it is when the others move", onSelect: () => p.onLayout({ x: p.layout.x, y: p.layout.y, pinned: true }) },
    { key: "flyway", label: "Add a stop…", title: "A stop or a saved route, at the end of the route", className: "skl-mi-group", onSelect: () => line.togglePalette(true) },
    // A ticket's line: its stops for every NEW item from its source (this one
    // keeps flying as it is) — the only way a line changes a source's default.
    ...(promote ? [{ key: "promote", label: promote.label, title: promote.title, className: "skl-mi-promote", onSelect: () => void promote.run() }] : []),
    // Its stops as a saved route on the shelf (this route keeps flying as it is).
    ...(routeSteps.length
      ? [{ key: "save-route", label: "Save as a route…", title: "Keep this route's stops on the shelf as a saved route — you name it", onSelect: () => setSavingAs(line.flight?.plan_name && line.flight.plan_name !== "Stops" ? line.flight.plan_name : name) }]
      : []),
    // The route's own controls, as the pane strip's ⋯ has them.
    ...lineRouteItems(line.flight || line.landed, line.cancel.ask, p.rows),
    { key: "close", label: "Close session", danger: true, className: "skl-mi-group", title: "Stops the agent and moves it to Recently closed", onSelect: () => askClose(p.title) },
  ];
  // Round 20: the agent tile's right-click menu — the agent's own items, then
  // the session's ⋯ (under a label line). A sub-session's agent: its own.
  const agentItems = (t: string, at: { clientX: number; clientY: number }): AgentMenuItem[] => {
    const own = t === p.title;
    const r = own ? row : rowOf(t);
    const mine = agentMenuItems(r, {
      opened: own ? p.layout.open : !!kids[t],
      openTerminal: () => (own ? p.onLayout({ open: !p.layout.open }) : toggleKid(t)),
      compose: () => agentMenu.compose(t, at),
    });
    if (!own) return [...mine, { key: "agent-go", label: "Open in Terminals", title: "Switch to Terminals with " + windowName(t) + " selected", onSelect: () => (selectSession(t), setView("grid")) }];
    const session = items.filter((i) => i.key !== "open").map((i): AgentMenuItem => ({ key: "s-" + i.key, label: i.label, title: i.title || "", danger: i.danger, onSelect: i.onSelect }));
    return [...mine, { key: "s-note", label: "Session “" + name + "”", title: "The session round this agent", note: true }, ...session];
  };
  const onMenu = (n: DiagramNode, at: { clientX: number; clientY: number }) => {
    if (behaviors.onMenu(n, at)) return;
    const t = n.kind === "session" ? p.title : (n.kind === "child" || n.kind === "branch") && n.session ? n.session : "";
    if (t) agentMenu.open(t, at, agentItems(t, at));
    else chainMenu.onMenu(n, at);
  };
  // Round 15: the time under the chain, and how long the row has been quiet.
  const segments = useMemo(() => segmentsFor(line.flight), [line.flight]);
  const age = ageOf(row?.activity_since);
  const still = ageWord(row?.activity_since);
  // Where the route is, beside the chip, and for how long (lib/lineTime).
  const clock = row ? routeClock(line.flight || line.landed) : null;
  // The chip says the table's word ("Paused"); the place is said here, once
  // ("before Push · your halt point").
  const barWhere = whereBesideHeadChip(where, headChip(ss, row).label);

  // The session's card opens IN its tile's place (the owner: "open up like in
  // its box, so it is clear where the session is"): the card sits where the
  // tile was, the chain moves right of it, and the head's wire leaves the
  // card's right edge. Each opened worker's card goes in a row under it.
  const cards: ReactNode[] = [];
  const own = p.layout.open && row ? clampPane(p.layout.paneW ?? PANE_W, p.layout.paneH ?? PANE_H) : null;
  const ownCard =
    own && row ? (
      <div className="skl-own-card">
        <PaneCard key={row.title} inst={row} w={own.w} h={own.h} zoom={p.zoom} onSize={(w, h) => p.onLayout({ paneW: w, paneH: h })} onClose={() => p.onLayout({ open: false })} />
      </div>
    ) : null;
  // The head's out port (chain-local) lands on the card's right edge.
  const cardShift = own ? Math.max(0, own.w - (NODE_W + TILE) / 2) : 0;
  // A worker that is not drawn on the chain (no tile to open in) keeps the
  // row under it; the ones on the chain open in their tile's place.
  const onChain = new Set(graph.nodes.map((n) => n.node.session).filter(Boolean));
  for (const [t, ks] of Object.entries(kids)) {
    const kid = rowOf(t);
    if (kid && !onChain.has(t)) cards.push(<PaneCard key={t} inst={kid} w={ks.w} h={ks.h} zoom={p.zoom} onSize={(w, h) => setKids((k) => ({ ...k, [t]: { w, h } }))} onClose={() => foldKid(t)} />);
  }
  const renderOpen = (n: DiagramNode): ReactNode => {
    const bh = behaviors.renderOpen(n);
    if (bh) return bh;
    const t = n.session;
    const ks = t ? kids[t] : undefined;
    const kid = t && ks ? rowOf(t) : undefined;
    if (!t || !ks || !kid) return null;
    return <PaneCard key={t} inst={kid} w={ks.w} h={ks.h} zoom={p.zoom} onSize={(w, h) => setKids((k) => ({ ...k, [t]: { w, h } }))} onClose={() => foldKid(t)} />;
  };

  // The bar's state chip — one element, drawn on the bar and, at a glance,
  // again on the glance line over the bar's room.
  const stateChip = row ? <SkyStateChip ss={ss} inst={row} title={row.title} className="skl-state-chip" /> : null;

  return (
    <div
      ref={rootRef}
      className={
        "skl skl-chainline skl-frame" +
        (p.focused ? " is-focused" : "") +
        (p.selected ? " is-selected" : "") +
        (p.layout.open ? " is-open" : "") +
        (p.dropFlyway ? " is-drop" : "") +
        (p.mergeTarget ? " is-merge-target" : "") +
        (line.editing ? " is-editing" : "") +
        (behaviors.frameClass ? " " + behaviors.frameClass : "")
      }
      data-line={p.title}
      data-frame={frame}
      data-lod={lod}
      // At a glance (under 90 %): detail drops, what stays reads ≥ ~10px.
      data-glance={glance ? "" : undefined}
      data-age={age || undefined}
      // The sky's zoom, for CSS that counter-scales (a pill, the level of
      // detail a tile shows): `--sky-z` on every line. `--sky-bird-lane`: the
      // bird's room over the stops, under the task sentence (lib/skyGraph),
      // a breath when no bird is over them.
      style={{ "--sky-z": p.zoom || 1, "--sky-lines": nearLines(p.zoom || 1), "--sky-chain-color": head.color, "--sky-bird-lane": (bird ? BIRD_LANE : BIRD_LANE_EMPTY) + "px" } as React.CSSProperties}
      role="group"
      tabIndex={-1}
      data-sky-box
      aria-label={name + "'s route"}
      onPointerDownCapture={() => {
        if (!p.focused) p.onFocus();
      }}
    >
      {/* Round 20: the session's frame — a soft box round the chain (grown to
          a tile dragged left of / above the origin) — and its title bar: the
          handle (drag), the name (double-click renames), the branch, the
          session's state, where the flight is, the ⋯. */}
      <div className="skl-frame-box" aria-hidden="true" style={{ left: frameX, top: frameY }} />
      <div
        className="skl-bar skl-label skl-frame-bar"
        data-tour="sky-line-bar"
        style={frameX || frameY ? { marginLeft: frameX, transform: frameY ? `translateY(${frameY}px)` : undefined } : undefined}
        title={(p.draggable === false ? "Click to focus this session (Select (V) moves it)" : "Drag to move this session") + " · double-click to rename"}
        onPointerDown={onBarDown}
        onDoubleClick={(e) => {
          if ((e.target as Element).closest("button, summary, a, input, [data-no-drag]")) return;
          e.preventDefault();
          e.stopPropagation();
          startRename();
        }}
      >
        {naming === null ? (
          // A long name gives way in the middle (its end tells two sessions
          // apart), capped so a name never sets the box's width alone.
          <span className="skl-name" title={name}>
            <MidName text={name} />
          </span>
        ) : (
          <input
            className="fl-input skl-name-input"
            aria-label={"Rename “" + name + "”"}
            value={naming}
            maxLength={120}
            autoFocus
            data-no-drag
            onChange={(e) => setNaming(e.target.value)}
            onFocus={(e) => e.target.select()}
            onBlur={() => endRename(true)}
            onKeyDown={(e) => {
              e.stopPropagation();
              if (e.key === "Enter") {
                e.preventDefault();
                endRename(true);
              } else if (e.key === "Escape") {
                e.preventDefault();
                endRename(false);
              }
            }}
          />
        )}
        {deviceTag && (
          // Another of your devices runs it (M7): its name on the bar, at
          // every zoom (outside the bar's middle, which a glance redraws).
          <span className="skl-device" title={"Runs on " + deviceTag.label + ", another of your computers"} data-device={deviceTag.key}>
            <span className="skl-device-icon" aria-hidden="true">
              ⌂
            </span>
            {deviceTag.label}
          </span>
        )}
        {/* The bar's middle: as is (display: contents) — but at a glance its
            parts keep their room, unseen, and `.skl-glance-line` draws the
            state chip and where over that room at a size that reads. The
            card's size never changes with the zoom (SkyChain.css "Glance"). */}
        <span className="skl-bar-mid">
        {row?.branch && !branchSaysName(row.branch, name) && (
          <span className="skl-branch" title={"Branch " + row.branch}>
            {row.branch}
          </span>
        )}
        {stateChip}
        {behaviors.mark?.tone === "you" && ss.tone !== "attention" && (
          // The Needs-you mark: a behavior waits on you (docs/behaviors.md §1).
          <span className={"skl-state-chip skl-bh-needs " + stateChipClass("attention", "sm")} title="A behavior waits on you — open the Behaviors stop to answer it">
            {STATE_WORDS.your_step.label}
          </span>
        )}
        {row && ss.uncommitted && <UncommittedNote title={row.title} u={ss.uncommitted} local={!row.device} />}
        {barWhere && (
          // The chip already says "Needs you: Review": no "needs you at Review" too.
          <span className="skl-where" title={where}>
            {barWhere}
          </span>
        )}
        {clock && (
          // How long it has been so ("for 12 min"): never cut off by a long where.
          <span className="skl-where skl-clock" title={clock.title}>
            {barWhere ? "· " + clock.text : clock.text}
          </span>
        )}
        {glance && (
          <span className="skl-glance-line">
            {stateChip}
            {behaviors.mark?.tone === "you" && ss.tone !== "attention" && <span className={"skl-state-chip skl-bh-needs " + stateChipClass("attention", "sm")}>{STATE_WORDS.your_step.label}</span>}
            {barWhere && (
              <span className="skl-where" title={where}>
                {barWhere}
              </span>
            )}
          </span>
        )}
        </span>
        {line.flight && <OwedNote note={owedNoteOf(line.flight)} groups={owedGroups(line.flight.owed)} place="above" />}
        {still && (
          <span className="skl-age" title={"Nothing has happened on this session for " + still.replace(/ still$/, "")}>
            {still}
          </span>
        )}
        {p.layout.pinned && (
          <span className="skl-pin" title="Pinned: the Canvas's layout leaves this route where you put it" aria-label="Pinned">
            📌
          </span>
        )}
        {/* Round 21 (JUDGE-R21-2 #8): a ready route's ONE ▶ Run lives here,
            on the bar, visible wherever the camera is — not on the agent tile. */}
        {line.flight?.state === "ready" && <ReadyHead flight={line.flight} />}
        <span className="skl-menu" data-no-drag>
          <OverflowMenu label={"Actions for " + name} items={items} />
        </span>
      </div>
      {purpose.text && (
        // The card's subtitle: what the session is for, one line.
        <div className="skl-purpose" title={purpose.title} style={frameX ? { marginLeft: frameX } : undefined}>
          {purpose.text}
        </div>
      )}
      {line.cancel.node}
      {line.removeAsk}
      {savingAs !== null && <SaveRouteAsk initial={savingAs} plans={p.plans} busy={saveBusy} onSave={(n) => void saveRoute(n)} onCancel={() => setSavingAs(null)} />}
      {closing && (
        <DialogIsland>
          <Confirm
            title={"Close “" + windowName(closing) + "”?"}
            body={"Its agent " + runningWord(p.rows.find((r) => r.title === closing)) + " right now: it stops, and the session moves to Recently closed (Ctrl+Z or Ctrl+Shift+T brings it back)."}
            verb="Close session"
            destructive
            busy={closeBusy}
            onConfirm={() => void closeNow()}
            onCancel={() => {
              setClosing("");
              // Once the question is gone (it hands focus back as it goes): the line.
              setTimeout(() => rootRef.current?.focus({ preventScroll: true }), 0);
            }}
          />
        </DialogIsland>
      )}
      {row ? (
        <div
          ref={wrapRef}
          className={"skl-chain-wrap" + (ownCard ? " has-card" : "")}
          style={own ? { paddingLeft: cardShift, minHeight: own.h + CARD_HEAD_H } : undefined}
          onPointerDownCapture={onChainDown}
          onPointerMoveCapture={(e) => {
            if (!press.current.moved && Math.hypot(e.clientX - press.current.x, e.clientY - press.current.y) >= 4) press.current.moved = e.buttons !== 0;
          }}
        >
          {ownCard}
          <SkyChain
            graph={graph}
            zoom={p.zoom}
            selected={gc.selected}
            highlighted={p.highlighted}
            targets={p.targets}
            over={p.over}
            bird={bird}
            onSelect={gc.onSelect}
            onModSelect={p.onModSelect}
            onSelectionDrop={p.onSelectionDrop}
            onEdit={gc.onEdit}
            onOpen={onOpen}
            onRemove={gc.onRemove}
            onLoopPill={(via) => gc.onEdit?.(via)}
            onPillDown={onPillDown}
            onMenu={onMenu}
            kinds={kinds}
            subFrames={subFrames}
            agentName={agent}
            onNodeMove={moves.move}
            onPortDown={p.onPortDown}
            onPlus={(after) => (after && after.id !== HEAD ? line.paletteAfter(after.node, null) : line.togglePalette(true))}
            renderOpen={renderOpen}
            renderInBox={gc.renderInBox ? (n) => gc.renderInBox!(n) as ReactNode : undefined}
            renderHead={() => (
              row ? (
                <SkyStateChip ss={agentSs} inst={row} title={row.title} className="sky-head-chip" />
              ) : (
                <SkyStateChip ss={ss} title={p.title} className="sky-head-chip" />
              )
            )}
          />
          {chainMenu.menu}
          {agentMenu.menu}
          {behaviors.menu}
          <ChainPanels graph={graph} anchor={line.anchor} anchorPos={line.anchorPos}>
            {line.palette}
            {line.inspector}
          </ChainPanels>
        </div>
      ) : (
        <p className="skl-gone muted">This session isn't running any more.</p>
      )}
      {row && lod !== "far" && <LineRuler segments={segments} />}
      {cards.length > 0 && <div className="skl-cards">{cards}</div>}
    </div>
  );
}
