/** The terminal grid (ports app.js renderGrid + the section-3 drag layout).
 * Rows of panes; drag a pane's header onto a side of another to rearrange,
 * with a live drop-preview slot. Terminals live in lib/terminals' registry,
 * so React unmount/remount just re-adopts the same xterm DOM. */

import { HomeOver } from "../home/HomeOver";
import { useHomeOver } from "../home/homeOpen";
import { newSession } from "../../lib/viewMode";
import { AllOutBanner } from "../banners/AllOutBanner";
import { useEffect, useMemo, useRef, useState } from "react";
import { useConfig, useInstances } from "../../state/queries";
import { useShallow } from "zustand/react/shallow";
import { effectiveViewMode, windowKey, useUi } from "../../state/store";
import { handOffTerms, leaveGridAction, onAgentKeys, parkedTitles, parkTerms, releaseTerms } from "../../lib/terminals";
import { noteAgentKeys, setHintRows } from "../dispatch/tileHint";
import { publishHeld } from "../../lib/windowLink";
import { dropActivity } from "../../lib/stage";
import { SESSION_DRAG_MIME, isPoppedOut, usePoppedOut } from "../../lib/popout";
import { dockSession } from "../../lib/sessionActions";
import {
  computeVisibleSlots,
  DROP_PH,
  placeInGrid,
  previewRowsFor,
  reconcileGridRows,
  withoutParked,
  withParked,
  type DropSide,
} from "./layout";
import { Pane } from "./Pane";
import { SpecialPane } from "./SpecialPane";
import { SetupChecklist } from "../setup/SetupChecklist";
import { showSetupCard } from "../setup/setupModel";
import { useSetup } from "../setup/useSetup";
import { isVerifySession } from "../dialogs/verifySession";
import { isQuiet } from "../../lib/quietSession";
import { GridEmpty } from "../onboarding/GridEmpty";
import { Loading } from "../ui/Loading";

export interface SpecialPaneDesc {
  key: string;
  kind: "logs" | "syslogs" | "chat" | "home" | "verify" | "ext";
  title: string;
  /** `verify` only: the session whose terminal this pane watches. */
  session?: string;
  /** `ext` only: the extension pane key ("<ext>:<surface>[:<ref>]"). */
  extKey?: string;
  // No close callback: the pane head's ✕ (SpecialPane's CloseBtn) and the
  // sidebar's Windows rows both derive the close action from kind+ref, so the
  // two controls can never disagree.
}

/** The per-instance token a desc's sentinel is built from (verify: the watched
 * session; ext: the pane key — both kinds allow several panes at once). */
function sentinelRef(p: SpecialPaneDesc): string {
  return (p.kind === "ext" ? p.extKey : p.session) || "";
}

/** The drag state's title while a session is dragged in from ANOTHER window
 * (a pop-out's header, carrying {@link SESSION_DRAG_MIME}): which session is
 * only readable at the drop, so the panes see this token — they show the drop
 * slot for it exactly as for a pane of this grid. */
export const FOREIGN_DRAG = "\u0000foreign";

export interface DragCtx {
  dragTitle: string | null;
  start(title: string): void;
  hover(targetTitle: string, side: DropSide): void;
  commit(): void;
  end(): void;
}

/** No urgent order (a fixed layout does not read it): one array, so the
 * shallow selector sees no change. */
const NO_URGENT: string[] = [];

/** Whether the grid has its sessions: the first /api/instances snapshot
 * came. Not the query's `isSuccess`: a read that fails while the server
 * restarts turns the query to "error" and keeps its rows, and the grid then
 * drew "Restoring sessions…" over the live tiles, pushing them down. */
export function gridReady(instances: readonly unknown[] | undefined): boolean {
  return instances !== undefined;
}

export function TerminalGrid({ specialPanes }: { specialPanes: SpecialPaneDesc[] }) {
  const { data: instances } = useInstances();
  // The tiles' "This looks like …" hint hears the keys typed into their
  // agent terminals (dispatch/tileHint); the list names who is where.
  const rowsRef = useRef(instances);
  rowsRef.current = instances;
  useEffect(() => {
    setHintRows(() => rowsRef.current || []);
    return onAgentKeys(noteAgentKeys);
  }, []);
  const ready = gridReady(instances);
  const { data: config } = useConfig();
  // Only the layout fields the grid reads: a bare useUi() re-rendered the grid
  // (and so every pane) on every store write — a filter keystroke, a tab switch.
  const ui = useUi(
    useShallow((s) => ({
      hidden: s.hidden,
      viewMode: s.viewMode,
      narrow: s.narrow,
      mru: s.mru,
      order: s.order,
      gridRows: s.gridRows,
      setGridRows: s.setGridRows,
      // Auto's choice (grid/layout autoTitles): the focused one and the most
      // urgent. Read only under Auto, so a focus change under a fixed
      // layout still leaves the grid alone.
      focused: s.viewMode === "auto" ? s.focused : null,
      urgentOrder: s.viewMode === "auto" ? s.urgentOrder : NO_URGENT,
    }))
  );
  const [drag, setDrag] = useState<{ dragTitle: string; targetTitle?: string; side?: DropSide } | null>(null);
  // Sessions in windows of their own (lib/popout) take no slot here.
  const popped = usePoppedOut();

  // A verify run never gets an ordinary pane. It is a real session (it needs a
  // worktree and an agent that can run commands) but it is not one you work in:
  // it gets the read-only SpecialPane below instead, opened and closed from the
  // Verify dialog. Without this filter it would appear twice — once as a
  // terminal you could type into, which is exactly what it must not be.
  // Nor does a quiet session (an agent checking a to-do or a follow-up:
  // lib/quietSession) — in any layout, Auto included — until "Open as
  // session" un-quiets it.
  const workable = useMemo(
    () => (instances || []).filter((i) => !isVerifySession(i) && !isQuiet(i)),
    [instances]
  );
  const specialByKey = useMemo(
    () => new Map(specialPanes.map((p) => [sentinel(p.kind, sentinelRef(p)), p])),
    [specialPanes]
  );

  // ONE capped list for every window, sessions and specials alike — the
  // assistant and a database table take a slot exactly like a session does, so
  // at "view: 1" the one you last picked is the one on screen.
  const slotTitles = useMemo(
    () =>
      computeVisibleSlots(workable, [...specialByKey.keys()], {
        hidden: ui.hidden,
        viewMode: effectiveViewMode(ui),
        mru: ui.mru,
        order: ui.order,
        poppedOut: popped,
        focused: ui.focused,
        urgent: ui.urgentOrder,
      }),
    [workable, specialByKey, ui.hidden, ui.viewMode, ui.narrow, ui.mru, ui.order, popped, ui.focused, ui.urgentOrder]
  );
  const byTitle = useMemo(() => {
    const all = new Map(workable.map((i) => [i.title, i]));
    return new Map(
      slotTitles.filter((t) => all.has(t)).map((t) => [t, all.get(t)!])
    );
  }, [workable, slotTitles]);
  /** The SESSIONS on screen — terminal teardown and keyboard focus are about
   * those, never about a log tail or an extension pane. */
  const visible = useMemo(() => [...byTitle.values()], [byTitle]);

  // Reconcile the persisted row layout against that set.
  // (Skipped before the first snapshot: painting a stale [] would wipe the
  // persisted layout — the "windows reorder after reload" bug.)
  // A popped-out session keeps its place in them, parked (layout.withParked):
  // undrawn while it is out, and back in the same spot when it returns.
  const rows = useMemo(() => {
    if (!ready) return ui.gridRows;
    const live = new Set(workable.map((i) => i.title));
    return reconcileGridRows(ui.gridRows, withParked(slotTitles, ui.gridRows, popped, live, ui.hidden));
  }, [ready, ui.gridRows, slotTitles, popped, workable, ui.hidden]);
  useEffect(() => {
    if (!ready) return;
    if (JSON.stringify(rows) !== JSON.stringify(ui.gridRows)) ui.setGridRows(rows);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, ready]);

  // Terminals + activity state for sessions that left the visible set: one
  // hidden, gone or popped out is disposed (vanilla removePane semantics); one
  // only switched out of a capped view is PARKED — kept attached off screen
  // (lib/terminals parkTerms), so its tmux window keeps its size and scroll
  // place instead of reflowing to the engine's 80x24 client ("switching
  // sessions scrolls up").
  const prevVisible = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!ready) return;
    const now = new Set(visible.map((i) => i.title));
    const live = new Set((instances || []).map((i) => i.title));
    const why = { live, hidden: ui.hidden, popped };
    // Moved to a window of its own: held a little longer, until that window's
    // terminal has attached (lib/terminals handOffTerms — it keeps its scroll).
    const leave = (t: string, a: ReturnType<typeof leaveGridAction>) => {
      if (a === "park") parkTerms(t);
      else if (a === "handoff") handOffTerms(t, () => isPoppedOut(t));
      else releaseTerms(t);
    };
    for (const t of prevVisible.current) {
      if (now.has(t)) continue;
      leave(t, leaveGridAction(t, why));
    }
    for (const t of parkedTitles()) {
      const a = leaveGridAction(t, why);
      if (!now.has(t) && a !== "park") leave(t, a);
    }
    for (const t of prevVisible.current) {
      if (!live.has(t)) dropActivity(t);
    }
    prevVisible.current = now;
    // The pop-outs (the Sky in a window of its own) show these as "On the
    // main window": one window holds a session's terminal (lib/windowLink).
    publishHeld([...now]);
  }, [visible, instances, ready, ui.hidden, popped]);

  // Focus fell out of the capped view -> focus the first visible pane
  // (logical focus only; never steal the keyboard from an input).
  useEffect(() => {
    if (!ready) return;
    const titles = new Set(visible.map((i) => i.title));
    const focused = useUi.getState().focused;
    if (focused && !titles.has(focused)) useUi.getState().setFocused(null);
    if (!useUi.getState().focused && visible.length)
      useUi.getState().setFocused(visible[0].title);
  }, [visible, ready]);

  const dragCtx: DragCtx = useMemo(
    () => ({
      dragTitle: drag?.dragTitle ?? null,
      start: (title) => setDrag({ dragTitle: title }),
      hover: (targetTitle, side) =>
        setDrag((d) =>
          d && d.dragTitle !== targetTitle ? { ...d, targetTitle, side } : d
        ),
      commit: () => {
        setDrag((d) => {
          // A session from another window is placed by the grid's own drop
          // (it reads the title there); nothing to move in these rows.
          if (d?.targetTitle && d.side && d.dragTitle !== FOREIGN_DRAG)
            useUi
              .getState()
              .setGridRows(
                placeInGrid(useUi.getState().gridRows, d.dragTitle, d.targetTitle, d.side)
              );
          return null;
        });
      },
      end: () => setDrag(null),
    }),
    [drag?.dragTitle]
  );

  // Mid-drag: show the prospective layout with an empty slot. Parked
  // (popped-out) sessions are never drawn.
  const shownRows = useMemo(() => {
    const r =
      drag?.targetTitle && drag.side
        ? previewRowsFor(rows, drag.dragTitle, drag.targetTitle, drag.side)
        : rows;
    return withoutParked(r, popped);
  }, [rows, drag, popped]);

  const booting = !ready;
  const noneAtAll = (instances || []).length === 0;
  // Never under Home open large: it is the first screen, and the empty state
  // must not show for the moment before Home is drawn over it.
  const homeUp = useHomeOver();
  const showEmpty = !booting && !homeUp && visible.length === 0 && specialPanes.length === 0;
  // Nothing here because they are all in windows of their own (lib/popout),
  // not because they were hidden: say so.
  const allOut =
    showEmpty &&
    workable.some((i) => popped.has(i.title)) &&
    workable.every((i) => popped.has(i.title) || ui.hidden.has(i.title));
  // The first-run card: while a required checklist step is still to do (the
  // server's GET /api/setup; its onboarded flag stands in until that lands).
  const { data: setup } = useSetup(!booting && noneAtAll);
  const firstRun = showSetupCard({
    sessions: instances ? instances.length : -1,
    status: setup,
    onboarded: config?.onboarded,
  });

  return (
    <main
      id="grid"
      onDragOver={(ev) => {
        if (drag) {
          ev.preventDefault();
          return;
        }
        // A session dragged in from its own window (a pop-out's header): dock
        // it here. The panes show where it would land, as for an inner drag.
        if (ev.dataTransfer.types.includes(SESSION_DRAG_MIME)) {
          ev.preventDefault();
          ev.dataTransfer.dropEffect = "move";
          setDrag({ dragTitle: FOREIGN_DRAG });
        }
      }}
      onDragLeave={(ev) => {
        // Left the grid without dropping: no slot is left open behind it.
        if (drag?.dragTitle !== FOREIGN_DRAG) return;
        const to = ev.relatedTarget as Node | null;
        if (!to || !ev.currentTarget.contains(to)) setDrag(null);
      }}
      onDrop={(ev) => {
        if (drag?.dragTitle === FOREIGN_DRAG) {
          ev.preventDefault();
          const title = ev.dataTransfer.getData(SESSION_DRAG_MIME);
          const place = drag.targetTitle && drag.side ? { target: drag.targetTitle, side: drag.side } : undefined;
          setDrag(null);
          if (title && workable.some((i) => i.title === title)) dockSession(title, place);
          return;
        }
        if (drag) {
          ev.preventDefault();
          dragCtx.commit();
        }
      }}
    >
      {/* The view's one h1 (SPEC §15.1): no title is drawn, the tab says it. */}
      <h1 className="mf-sr-only">Terminals</h1>
      {/* Every account of an agent at its limit: one calm line (T-119). */}
      <AllOutBanner />
      {booting && (
        <div id="boot-loading">
          <Loading line="Restoring sessions…" />
        </div>
      )}
      {shownRows.map((row, ri) => (
        <div className="grid-row" key={ri}>
          {row.map((t) => {
            if (t === DROP_PH) return <div key="drop" className="pane grid-drop-preview" />;
            const special = specialByKey.get(t);
            if (special) return <SpecialPane key={t} desc={special} drag={dragCtx} />;
            const inst = byTitle.get(t);
            if (!inst) return null;
            return (
              <Pane
                key={t}
                inst={inst}
                drag={dragCtx}
                dragging={drag?.dragTitle === t}
              />
            );
          })}
        </div>
      ))}
      {showEmpty &&
        (firstRun ? (
          <div id="empty" data-mode="setup">
            <div className="setup-card">
              <h2>Get set up</h2>
              <p className="muted">Three steps to your first agent. The rest can wait.</p>
              <div className="setup-body">
                <SetupChecklist />
              </div>
            </div>
          </div>
        ) : (
          <div
            id="empty"
            data-mode="plain"
            className={noneAtAll ? "clickable" : ""}
            onClick={noneAtAll ? () => newSession() : undefined}
          >
            {/* What the Grid is for + New session (onboarding/GridEmpty). */}
            {noneAtAll ? <GridEmpty firstDay={config?.onboarded === false} /> : allOut ? ALL_OUT : "All sessions hidden. Click a session's row in the sidebar to show it."}
          </div>
        ))}
      {/* Home open large, over the grid (components/home/HomeOver). */}
      <HomeOver />
    </main>
  );
}

const ALL_OUT =
  "Your sessions are in windows of their own. Drag one back here, or click its row in the sidebar to show it.";

/** The grid token for a special pane. Defined in the store (windowKey), which
 * is what lets OPENING a window select it; re-exported here because the panes
 * and the sidebar have always asked the grid for it. */
export function sentinel(kind: SpecialPaneDesc["kind"], ref = ""): string {
  return windowKey(kind, ref);
}
