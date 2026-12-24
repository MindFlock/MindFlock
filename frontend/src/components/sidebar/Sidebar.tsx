/** The sidebar (ports app.js section 9's renderSidebar + the partial
 * 040-sidebar.html): doctor-warn chip, the movable bars (Usage, Tickets, Pull
 * requests, Issues, Verify, Assistant — each hideable in Customize → Sidebar),
 * the addon-bars mount, the Find a session row, bulk bar, device-grouped
 * session list (workers folded under their parents) with its
 * "Recently closed" link, and the footer (view picker + count + Customize
 * + ? Help — feedback, keyboard shortcuts, what's new). */

import { MemoryWaitBar } from "./MemoryWaitBar";
import { Fragment, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { VIEWS, VIEW_BLURB, setView, viewLabel, viewTitleName } from "../../lib/viewMode";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useShallow } from "zustand/react/shallow";
import type { Instance, RunTask } from "../../api/types";
import { api } from "../../api/client";
import { FAVORITES_KEY } from "../../lib/favorites";
import { refreshInstances, useConfig, useDevices, useInstances } from "../../state/queries";
import { countsAsNeedsYou, needsYouBadge, useNeedsYou } from "../../lib/needsYou";
import { chipOf, NEED_YOU_COUNT_CLASS, type StateTone } from "../../lib/stateWords";
import { deriveSessionState } from "../../lib/sessionState";
import { keymapVersion, subscribeKeymap } from "../../lib/keymap";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { Bird } from "../flights/Bird";
import { Icon } from "../../icons";
import { effectiveViewMode, useUi, windowKey, type ViewMode } from "../../state/store";
import { toast } from "../../lib/toast";
import { canDisconnect } from "../../lib/devices";
import { viewCap } from "../grid/layout";
import { SidebarRow } from "./SidebarRow";
import { windowRows, WindowRowItem, type WindowRow } from "./WindowList";
import { guestNote } from "../../lib/guest";
import { GuestBar } from "./GuestBar";
import { RailFind } from "./RailFind";
import { useRailSort } from "./useRailSort";
import { CLASS_IDLE, railClassOf, type RailClass } from "../../lib/railSort";
import type { NeedsYouKind } from "../../lib/needsYou";
import { SidebarResizer } from "./SidebarResizer";
import { BulkBar } from "./BulkBar";
import { OfflineBar } from "./OfflineBar";
import { PeerSharedRows } from "./PeerSharedRows";
import { installPeerFocus, isPeerRow, peerGroups, peerGroupWords } from "../../lib/peerSessions";
import { useExtensionBarDefs } from "../../extensions/ExtensionBar";
import { BarSlot, barContent, SECTION_MIME } from "./SidebarBars";
import { GAUGE_BARS, orderedSections, SESSIONS_KEY, SIDEBAR_BARS } from "./barDefs";
import { ToolsFold } from "./ToolsFold";
import {
  deviceCounts,
  deviceTitle,
  farName,
  farNeedsText,
  farNeedsTip,
  familyMarksOf,
  foldFamilies,
  foldQuiet,
  loadQuietOpen,
  pinNeedsYou,
  pinsFor,
  quietText,
  RAIL_EMPTY_TEXT,
  remoteKids,
  saveQuietOpen,
  type FarNeeds,
} from "./railPin";
import { FooterCustomize } from "./FooterCustomize";
import { HelpMenu } from "./HelpMenu";
import {
  movedRailOrder,
  orderedInstances,
  orderedKeys,
  deviceLineage,
  keepFamiliesTogether,
  placeNewRunMembers,
  placeNewWorkers,
  railNesting,
  sameNest,
  type NestInfo,
} from "./ordering";
import { childrenByParent, type ShipTask } from "../../lib/agentMessages";
import { effectiveActivity } from "../../lib/stage";
import { splitKeys, splitRail } from "../../lib/runs";
import { useFamilyOpen } from "../../lib/familyFold";
import { needsCount, showDeviceHeaders } from "../../lib/railDevices";
import { useRuns } from "../../state/runs";
import { OwnHeader, QueuedRow, RunGroupHeader } from "./RunGroupHeader";
import { computeVisible } from "../grid/layout";
import { usePoppedOut, usePoppedViews } from "../../lib/popout";
import { viewTearProps } from "../grid/viewTear";
import { useDoctorWarn } from "../dialogs/SetupDialog";
import { isVerifySession } from "../dialogs/verify";
import { isQuiet } from "../../lib/quietSession";
import { Hint } from "../onboarding/Hint";
import { sidebarDeviceNote } from "../../lib/fleet";
import { openDevicesFor } from "../../lib/deviceActions";
import { SetupChip } from "../setup/SetupChip";
import { MODAL_OPEN_EVENT } from "../Modal";
import { setupCount, showSetupCard, showSetupChip } from "../setup/setupModel";
import { useSetup } from "../setup/useSetup";
import { useCalm } from "../../lib/useCalm";
import { CALM_HIDDEN_BARS, calmHidesBar } from "../../lib/calm";
import { setCalmBarDefaults } from "./barDefs";
import { useRailFollow, type RailFold } from "./railFollow";

interface Props {
  onOpenChat(): void;
}

/** The grid's pane counts on the footer's View row. */
const VIEW_MODES: ViewMode[] = ["auto", "1" as ViewMode, "2", "4", "9"];

/** The footer's View row, calm: the three views as ONE segmented control of
 * icons at the row's end — ⊞ Terminals, the bird the Overview, the card
 * stack Decisions — each named in its tooltip and aria-label, so the row
 * holds one line at the default rail width with no words on the buttons.
 * The bird wears the count of what needs you (nothing at zero, the attention
 * tone, as the top bar's counts).
 *
 * The pane counts (Auto 1 2 4 9) are Terminals' own layout, so they show
 * only while Terminals is the view, at the row's start right beside ⊞ (the
 * owner: "next to 9"); in the other views the start of the row just says
 * "View". The calm first hour hides the numbers too — a set-once preference
 * that means nothing with one or two panes — unless one was already picked.
 * The segmented control always shows, so every view is one click away.
 *
 * Before the usability round (2026-12) the row read "View Auto 1 2 4 9 │
 * [⊞ Grid] [Sky] [Decisions]", a word on each view button, and at the
 * default rail width the 9 fell off the end. */
export function ViewRow({ calm }: { calm: boolean }) {
  // Only the fields it reads: a bare useUi() re-rendered on every store write.
  const ui = useUi(
    useShallow((s) => ({ view: s.view, viewMode: s.viewMode, setViewMode: s.setViewMode }))
  );
  // The one Needs you list (lib/needsYou): the bell, the Overview strip and
  // the top bar count the same rows.
  const perch = needsYouBadge(useNeedsYou());
  // The Overview in a window of its own (lib/popout): its button raises that window.
  const skyOut = usePoppedViews().has("sky");
  // The tooltip's shortcut off the live keymap, rebinds included.
  useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
  const k = usableShortcuts("view");
  const keys = k.length ? " (" + k.join(" / ") + ")" : "";
  const dk = usableShortcuts("decisions");
  const keysOf = (v: string) => (v === "decisions" ? (dk.length ? " (" + dk.join(" / ") + ")" : "") : keys);
  const perchLine =
    perch.count > 0 ? "\n" + perch.count + " need you" + (perch.failing ? " — a route is halted" : "") : "";
  const showNums = ui.view === "grid" && (!calm || ui.viewMode !== "auto");
  return (
    <>
    {/* What the numbers count, in words over them (workspace sweep, pass
        2): "Auto 1 2 4 9" alone read as page numbers. A simulated preference
        test chose this caption 20–0 over the bare row, and the bare row 19–0
        over mini grid glyphs. The group keeps its aria-label. */}
    {showNums && (
      <div className="vm-caption" id="vm-caption" aria-hidden="true">
        Panes on screen
      </div>
    )}
    <div id="view-modes">
      {showNums ? (
        <span className="vm-nums" role="group" aria-label="Terminals layout" title={LAYOUT_TITLE}>
          {VIEW_MODES.map((v) => (
            <button
              key={v}
              type="button"
              className={"vm" + (ui.viewMode === v ? " active" : "")}
              aria-pressed={ui.viewMode === v}
              data-view={v}
              onClick={() => ui.setViewMode(v)}
            >
              {v === "auto" ? "Auto" : v}
            </button>
          ))}
        </span>
      ) : (
        <span className="vm-label">View</span>
      )}
      <span className="vt-seg" role="group" aria-label="View">
        {VIEWS.map((v) => (
          <button
            key={v}
            type="button"
            className={"vt" + (ui.view === v ? " active" : "")}
            aria-pressed={ui.view === v}
            // Icons only: the name is the aria-label and the tooltip's head,
            // and carries the count the badge shows.
            aria-label={viewLabel(v) + (v === "sky" && perch.count > 0 ? ", " + perch.count + " need you" : "")}
            data-view={v}
            data-tour={v === "sky" ? "view-sky" : undefined}
            title={
              viewTitleName(v) +
              (v === "sky" && skyOut
                ? " — in its own window: click to show it"
                : " — " + VIEW_BLURB[v] + (v === "sky" ? " (drag it out for a window of its own)" : "")) +
              keysOf(v) +
              (v === "sky" || v === "decisions" ? perchLine : "")
            }
            onClick={() => setView(v)}
            {...(v === "sky" ? viewTearProps("sky") : {})}
          >
            {v === "sky" ? (
              <Bird size={12} className="vt-icon" />
            ) : v === "decisions" ? (
              <Icon name="st-asks" size={12} className="vt-icon" />
            ) : (
              <Icon name="v-terminals" size={12} className="vt-icon" />
            )}
            {v === "sky" && skyOut && (
              <span className="vt-out" aria-label="in its own window">
                <Icon name="popout" size={12} />
              </span>
            )}
            {v === "sky" && perch.count > 0 && (
              <span className={"vt-count " + NEED_YOU_COUNT_CLASS}>{perch.count}</span>
            )}
          </button>
        ))}
      </span>
    </div>
    </>
  );
}

/** The pane counts' tooltip: what each choice does to Terminals. */
export const LAYOUT_TITLE =
  "Terminals layout — Auto grows with sessions; 1/2/4/9 show only the top N panes, the rest stay running but hidden until reordered into the top slots.";

/** A dialog opened while the sidebar is a narrow window's drawer closes the
 * drawer: the drawer is drawn over the page (Sidebar.css, z-index 60), so a
 * dialog opened from it — the Setup chip, Shortcuts — sat under it and could
 * not be clicked. Returns whether it closed it. */
export function closeDrawerForModal(): boolean {
  const ui = useUi.getState();
  if (!ui.narrow || ui.sidebarHidden) return false;
  ui.toggleSidebar();
  return true;
}

/** The element took focus from the keyboard (Tab, arrows), not a click. */
function focusVisible(el: EventTarget | null): boolean {
  try {
    return el instanceof Element && el.matches(":focus-visible");
  } catch {
    return false;
  }
}

/** Which of `titles` (rail rows, `li[data-title]`) are out of sight in the
 * rail's scrolling list, and on which side. Watched with an
 * IntersectionObserver against the viewport — it clips by every scrolling
 * ancestor, so it is right whichever box scrolls. A row counts as in sight
 * when most of it shows. */
function useOutOfSight(titles: readonly string[]): Map<string, "above" | "below"> {
  const [off, setOff] = useState<Map<string, "above" | "below">>(() => new Map());
  const sig = titles.join("\n");
  useEffect(() => {
    if (!titles.length || typeof IntersectionObserver === "undefined") {
      setOff((m) => (m.size ? new Map() : m));
      return;
    }
    const state = new Map<string, "above" | "below" | "in">();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const t = (e.target as HTMLElement).dataset.title || "";
          const box = e.rootBounds;
          state.set(
            t,
            e.intersectionRatio >= 0.6 ? "in" : box && e.boundingClientRect.top < box.top + box.height / 2 ? "above" : "below"
          );
        }
        setOff((prev) => {
          const next = new Map<string, "above" | "below">();
          for (const [t, w] of state) if (w !== "in") next.set(t, w);
          const same = next.size === prev.size && [...next].every(([t, w]) => prev.get(t) === w);
          return same ? prev : next;
        });
      },
      { threshold: [0, 0.6, 1] }
    );
    const list = document.getElementById("instance-list");
    for (const t of titles) {
      const el = list?.querySelector<HTMLElement>('li[data-title="' + CSS.escape(t) + '"]');
      if (el) io.observe(el);
    }
    return () => io.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig]);
  return off;
}

export function Sidebar({ onOpenChat }: Props) {
  useEffect(() => {
    const on = () => void closeDrawerForModal();
    window.addEventListener(MODAL_OPEN_EVENT, on);
    return () => window.removeEventListener(MODAL_OPEN_EVENT, on);
  }, []);
  const { data: instances = [], isSuccess: instancesRead } = useInstances();
  // Selecting a peer's row tells that peer (their rail shows our name on it).
  const instancesRef = useRef(instances);
  instancesRef.current = instances;
  useEffect(() => installPeerFocus(() => instancesRef.current), []);
  const { data: devices } = useDevices();
  // Only the fields the rail reads (a bare useUi() also re-rendered it on
  // tab switches, Thread "seen" marks and every other unrelated store write).
  // Keep this list in step with the `ui.` reads below.
  const ui = useUi(
    useShallow((s) => ({
      aliases: s.aliases,
      barOrder: s.barOrder,
      barsExplicit: s.barsExplicit,
      collapsedDevices: s.collapsedDevices,
      collapsedRuns: s.collapsedRuns,
      extPanes: s.extPanes,
      focused: s.focused,
      gridRows: s.gridRows,
      hidden: s.hidden,
      hiddenBars: s.hiddenBars,
      mru: s.mru,
      narrow: s.narrow,
      openDialogFor: s.openDialogFor,
      order: s.order,
      railPulse: s.railPulse,
      railSort: s.railSort,
      setBarOrder: s.setBarOrder,
      setOrder: s.setOrder,
      showFilter: s.showFilter,
      specialOpen: s.specialOpen,
      toggleDeviceCollapsed: s.toggleDeviceCollapsed,
      toggleRunCollapsed: s.toggleRunCollapsed,
      verifyPanes: s.verifyPanes,
      viewMode: s.viewMode,
    }))
  );
  const doctorWarn = useDoctorWarn();
  const { data: config } = useConfig();
  const { data: setup } = useSetup();
  const qc = useQueryClient();
  // "Recently closed" under the list: the same key and endpoint the Verify
  // dialog reads, so a reopen/forget that invalidates one refreshes both.
  const { data: closed } = useQuery({
    queryKey: ["recently-closed"],
    queryFn: () => api<unknown[]>("/api/recently-closed"),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });
  const closedCount = Array.isArray(closed) ? closed.length : 0;
  // "★ Favorites" beside it (lib/favorites): every starred session, open or
  // closed — a closed one is not in the rail, so the rows can't count it.
  const { data: favs } = useQuery({
    queryKey: FAVORITES_KEY,
    queryFn: () => api<unknown[]>("/api/favorites"),
    staleTime: 30_000,
    refetchInterval: 60_000,
    retry: false,
  });
  const favCount = Array.isArray(favs) ? favs.length : 0;
  // Closing a session is what adds an entry — don't make the link wait a
  // minute to appear. No bus (SSR, a test) just means the poll does it.
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    return ev.subscribe("session.deleted", () => {
      void qc.invalidateQueries({ queryKey: ["recently-closed"] });
      void qc.invalidateQueries({ queryKey: FAVORITES_KEY });
    });
  }, [qc]);
  const [dragging, setDragging] = useState<string | null>(null);
  const [dropCue, setDropCue] = useState<{ title: string; cue: "above" | "below" } | null>(null);
  // Section (bar) drag — independent of the row drag above; a bar can land
  // above or below the fixed session-list anchor.
  const [secDrag, setSecDrag] = useState<string | null>(null);
  const [secCue, setSecCue] = useState<{ key: string; cue: "above" | "below" } | null>(null);
  // The addon-bars mount is created once and never re-rendered: core/slots.js
  // owns its children.
  const addonBarsRef = useRef<HTMLDivElement | null>(null);
  // Extension bars (Addon API v3): extra section keys threaded through every
  // orderedSections call so they order and drag like the built-ins.
  const extBars = useExtensionBarDefs();
  const extKeys = useMemo(() => extBars.map((b) => b.key), [extBars]);
  // The calm first hour (lib/calm.ts): a newcomer with under three sessions
  // gets sessions, + New and Setup — the Assistant, the usage strip and the
  // extensions' bars join the DEFAULT hidden set (never a set the person chose
  // in Customize, where each one is a checkbox away), and the View presets,
  // the "more bars" hint and the row numbers wait too.
  const calm = useCalm();
  const extSig = extKeys.join("\n");
  useEffect(() => {
    setCalmBarDefaults(calm ? [...CALM_HIDDEN_BARS, ...extKeys] : []);
    useUi.getState().applyDefaultBars();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calm, extSig, ui.barsExplicit]);

  // Sessions the rail is FOR: the user's work. A verify run is a real session
  // (it needs a worktree and an agent that can run commands) but it is not work
  // — it is a window you open to watch for two minutes and close again, like
  // the assistant. Listed here it sat among the branches someone is actually
  // building, accumulated, and made a flock of four look like a flock of eight.
  //
  // Only the RAIL filters. `computeVisible` below still gets the full list,
  // which is what gives a verify run its pane in the grid; the Verify dialog
  // offers to open or end it, so an unlisted session is never stranded.
  // The ROW goes in, not the title: the server's `hidden_by` flag decides, so
  // a session someone named `verify-foo` is listed like any other.
  // A quiet session (an agent checking a to-do or a follow-up:
  // lib/quietSession) is left out too: the To-do window's chat shows it.
  const listed = useMemo(
    () => deviceLineage(instances.filter((i) => !isVerifySession(i) && !isQuiet(i))),
    [instances]
  );
  // MindFlock MCP families: each session's live workers, and the saved order
  // with every worker it has never seen slotted under its parent. An agent
  // spawns server-side, so without this a new worker files at the very bottom
  // of the rail, nowhere near the orchestrator it nests under. Rendered from
  // at once (no bottom-then-jump), persisted by the effect below; workers
  // the order already holds are never moved again — a drag owns them. Remote
  // rows too: a device section draws its rows in the same saved order, and a
  // worker another device spawned would otherwise sit at its section's end.
  const families = useMemo(() => childrenByParent(listed), [listed]);
  // …and the same for a group's members (ship lanes), which the server starts
  // over minutes as slots free up: each lands after the last of its group.
  const order = useMemo(
    () =>
      placeNewRunMembers(
        placeNewWorkers(ui.order, listed),
        listed.filter((i) => !i.device)
      ),
    [ui.order, listed]
  );
  // Sessions started together (ship lanes): their runs, for the group headers
  // and the lines still queued. Empty on a server without runs — the rail is
  // then exactly what it was.
  const { data: runsData } = useRuns();
  const runs = runsData || [];
  const runById = useMemo(() => new Map((runsData || []).map((r) => [r.id, r])), [runsData]);
  // A split / one-for-all group draws as a family (no header), so its members'
  // run view ("✓ merged back", "! conflict") comes from here instead.
  const familyTaskOf = useMemo(() => {
    const m = new Map<string, RunTask & { sameFolder?: boolean }>();
    for (const r of runsData || [])
      if (r.policy?.grouping === "together" || r.split)
        for (const t of r.tasks || [])
          if (t.title) m.set(t.title, r.mode === "same_folder" ? { ...t, sameFolder: true } : t);
    return m;
  }, [runsData]);
  useEffect(() => {
    if (order !== ui.order) ui.setOrder(order);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [order]);
  const { rows: allRows } = useMemo(
    () => orderedInstances(listed, order),
    [listed, order]
  );
  // Open windows (logs / chat / verify watchers / extension panes) as rail
  // rows, interleaved with the sessions by the ONE saved order — a window's
  // order key is its grid sentinel, the key it already answers to in the MRU
  // and the grid rows. (The rail never narrows: finding a session is the
  // finder's job — "/", lib/sessionFinder.)
  const windows = useMemo(
    () =>
      windowRows({
        specialOpen: ui.specialOpen,
        verifyPanes: ui.verifyPanes,
        extPanes: ui.extPanes,
      }),
    [ui.specialOpen, ui.verifyPanes, ui.extPanes]
  );
  // The full rail in display order — what a drag reorders. A worker
  // always rides directly under its parent's family, whatever the saved order
  // says: a duplicate slotted under its source or a drag can never strand it.
  const parentOf = useMemo(() => new Map(allRows.map((i) => [i.title, i.parent || ""])), [allRows]);
  const manualKeys = useMemo(
    () =>
      keepFamiliesTogether(
        orderedKeys([...allRows.map((i) => i.title), ...windows.map((w) => w.key)], order),
        (k) => parentOf.get(k)
      ),
    [allRows, windows, order, parentOf]
  );
  // Customize's / the head row's "Needs you first" (lib/railSort): the same
  // rows re-sequenced by class — each family one block, the manual order
  // inside each class — and calm about it: one move per settle window, none
  // while the pointer is over the list, a row is dragged or keyboard-focused.
  // Everything below (device sections, run groups, numbering, the published
  // railOrder) reads THIS order, so Alt+N and the badges match the screen; a
  // drag still writes the manual order (manualKeys).
  const needsRows = useNeedsYou();
  const needsKind = useMemo(() => {
    const m = new Map<string, NeedsYouKind>();
    for (const r of needsRows) if (r.title && !m.has(r.title)) m.set(r.title, r.kind);
    return m;
  }, [needsRows]);
  const instByTitle = useMemo(() => new Map(allRows.map((i) => [i.title, i])), [allRows]);
  const [overList, setOverList] = useState(false);
  const [keysInList, setKeysInList] = useState(false);
  const railKeys = useRailSort({
    mode: ui.railSort,
    keys: manualKeys,
    parentOf: (k) => parentOf.get(k),
    classOf: (k): RailClass => {
      const inst = instByTitle.get(k);
      return inst ? railClassOf(inst, needsKind.get(k)) : CLASS_IDLE;
    },
    frozen: overList || keysInList || !!dragging,
  });
  // A session in a window of its own is not on screen HERE (its row says
  // where it is instead — SidebarRow's ⧉).
  const popped = usePoppedOut();
  const onScreen = useMemo(
    () =>
      new Set(
        // A quiet session never has a pane (lib/quietSession): it takes no slot.
        computeVisible(instances.filter((i) => !isQuiet(i)), {
          hidden: ui.hidden,
          viewMode: effectiveViewMode(ui),
          mru: ui.mru,
          order: ui.order,
          poppedOut: popped,
        }).map((i) => i.title)
      ),
    [instances, ui.hidden, ui.viewMode, ui.narrow, ui.mru, ui.order, popped]
  );

  // Device grouping (lib/railDevices): a header per device — this one first,
  // then your other devices, then one group per peer link that shares
  // sessions with us (lib/peerSessions) — once the rail's rows come from two
  // or more of them. All on this device: no headers.
  const remoteDevs = devices?.devices || [];
  const peers = useMemo(() => peerGroups(allRows), [allRows]);
  const localRows = useMemo(() => allRows.filter((i) => !i.device), [allRows]);
  const byDev = useMemo(() => {
    const m = new Map<string, Instance[]>();
    for (const i of allRows) {
      if (!i.device || isPeerRow(i)) continue;
      if (!m.has(i.device)) m.set(i.device, []);
      m.get(i.device)!.push(i);
    }
    return m;
  }, [allRows]);
  const grouped = showDeviceHeaders({
    local: localRows.length + windows.length,
    others: [...remoteDevs.map((d) => byDev.get(d.device)?.length || 0), ...peers.map((g) => g.rows.length)],
  });
  // The sessions that need you (lib/needsYou countsAsNeedsYou: stopped until
  // the person acts — not a finished one, not an offline one): the device
  // and run-group headers count them, the folded parents count them, and no
  // fold ever hides one.
  const needsSet = useMemo(() => {
    const out = new Set<string>();
    for (const [t, k] of needsKind) if (countsAsNeedsYou(k)) out.add(t);
    return out;
  }, [needsKind]);
  // This device's header counts what lib/needsYou puts on this device: its
  // sessions that need you plus a route with no session (needsYouByDevice's
  // "" — its server is this one), so the headers add up to the Sky's count.
  const localNeeds = useMemo(
    () => needsCount(localRows.map((i) => i.title), needsSet) + needsRows.filter((r) => !r.title).length,
    [localRows, needsSet, needsRows]
  );
  // The rows pinned to the top of their device's section: the same set, but
  // calm about it — held while the pointer is over the list, a row is dragged
  // or the keyboard is in it (railSort's freeze), so answering a question
  // never slides the row away under the cursor. A row that needs you is on
  // the rail either way (the folds read `needsSet`, not this).
  const pinHeld = useRef<Set<string>>(needsSet);
  if (!(overList || keysInList || dragging)) pinHeld.current = needsSet;
  const pinSet = pinHeld.current;
  // The quiet fold never takes a row that needs you or is still pinned.
  const unquiet = useMemo(() => new Set([...needsSet, ...pinSet]), [needsSet, pinSet]);
  // Workers fold under their parent by default (lib/familyFold), on this
  // device and on another one alike; the parents the person opened are
  // remembered. Each parent's mark ("3 workers", "1 needs you") is computed
  // over the UNFOLDED rail, so a worker the fold hides is still counted on
  // its parent's row.
  const opened = useFamilyOpen((s) => s.opened);
  const marks = useMemo(
    () => familyMarksOf(allRows.map((i) => ({ key: i.title, inst: i })), opened, needsSet),
    [allRows, opened, needsSet]
  );
  // Another device's families (childrenByParent counts this device's only).
  const remoteFamilies = useMemo(() => remoteKids(listed), [listed]);
  const parentsOnRail = useMemo(
    () => new Set([...families.keys(), ...remoteFamilies.keys()]),
    [families, remoteFamilies]
  );
  // The quiet fold's open sections (this browser's, like the rail's folds).
  const [quietOpen, setQuietOpen] = useState<Set<string>>(loadQuietOpen);
  const toggleQuiet = (dkey: string) =>
    setQuietOpen((cur) => {
      const next = new Set(cur);
      if (next.has(dkey)) next.delete(dkey);
      else next.add(dkey);
      saveQuietOpen(next);
      return next;
    });

  // Hostnames aren't unique on a tailnet — fall back to the MagicDNS name on
  // collision (same rule as the vanilla renderer).
  const hostCounts = useMemo(() => {
    const m = new Map<string, number>();
    const selfHost = devices?.self?.host || "";
    if (selfHost) m.set(selfHost, 1);
    for (const d of remoteDevs) m.set(d.host || "", (m.get(d.host || "") || 0) + 1);
    return m;
  }, [devices, remoteDevs]);

  // One drop handler for the whole rail — session rows and window rows hand it
  // the same (dragKey, targetKey, before) shape, and movedRailOrder does the
  // merge (never wiping the slot of a row that isn't in this snapshot) plus
  // the stale-sentinel prune.
  const openWins = useMemo(() => new Set(windows.map((w) => w.key)), [windows]);
  const moveInOrder = (dragKey: string, targetKey: string, before: boolean) => {
    if (!dragKey || dragKey === targetKey) return;
    ui.setOrder(
      movedRailOrder({
        saved: order,
        live: manualKeys,
        drag: dragKey,
        target: targetKey,
        before,
        // Closed verify/ext panes don't survive a reload, so their sentinels
        // must not pile up in the saved order. Session titles and the three
        // fixed windows keep their slots even while absent — a sleeping remote
        // device's rows, a closed assistant that reopens where you left it.
        stale: (k) =>
          (k.startsWith(windowKey("verify")) || k.startsWith(windowKey("ext"))) &&
          !openWins.has(k),
      })
    );
  };

  const cueFor = (title: string) =>
    dropCue && dropCue.title === title && dragging !== title ? dropCue.cue : null;

  // Reorder a dragged bar relative to a target section (a bar, or the fixed
  // "sessions" anchor). Only bars are draggable, so dragKey is never sessions.
  const moveSection = (dragKey: string, targetKey: string, before: boolean) => {
    if (!dragKey || dragKey === targetKey) return;
    const order = orderedSections(ui.barOrder, extKeys).filter((k) => k !== dragKey);
    let to = order.indexOf(targetKey);
    if (to < 0) to = order.length;
    else if (!before) to += 1;
    order.splice(to, 0, dragKey);
    ui.setBarOrder(order);
  };
  const secOver = (key: string, cue: "above" | "below") => setSecCue({ key, cue });
  const secLeave = (key: string) =>
    setSecCue((c) => (c && c.key === key ? null : c));
  // Drop-target handlers for the fixed session-list anchor (reused shape as
  // BarSlot's, but the anchor is never itself draggable).
  const sessionsDrop = {
    onDragOver: (ev: React.DragEvent) => {
      if (!ev.dataTransfer.types.includes(SECTION_MIME)) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = "move";
      const rect = (ev.currentTarget as HTMLElement).getBoundingClientRect();
      secOver(SESSIONS_KEY, ev.clientY - rect.top < rect.height / 2 ? "above" : "below");
    },
    onDragLeave: (ev: React.DragEvent) => {
      if (!(ev.currentTarget as HTMLElement).contains(ev.relatedTarget as Node))
        secLeave(SESSIONS_KEY);
    },
    onDrop: (ev: React.DragEvent) => {
      if (!ev.dataTransfer.types.includes(SECTION_MIME)) return;
      ev.preventDefault();
      const rect = (ev.currentTarget as HTMLElement).getBoundingClientRect();
      moveSection(
        ev.dataTransfer.getData(SECTION_MIME),
        SESSIONS_KEY,
        ev.clientY - rect.top < rect.height / 2
      );
      secLeave(SESSIONS_KEY);
    },
  };

  const rowProps = {
    onDragState: setDragging,
    onDropCue: (title: string, cue: "above" | "below" | null) =>
      setDropCue(cue ? { title, cue } : null),
    onDropRow: moveInOrder,
  };

  // One rail, two row kinds. The hybrid lists are materialized from railKeys
  // so sessions and windows interleave by the saved order, and rowIdx numbers
  // straight across both. Each section's list is built ONCE, here, because the
  // render below and the published railOrder must count the same rows.
  const winOnScreen = new Set(ui.gridRows.flat());
  const toRail = (sessionRows: Instance[], wins: WindowRow[]) => {
    const byKey = new Map<string, { key: string; inst?: Instance; win?: WindowRow }>();
    for (const i of sessionRows) byKey.set(i.title, { key: i.title, inst: i });
    for (const w of wins) byKey.set(w.key, { key: w.key, win: w });
    return railKeys.filter((k) => byKey.has(k)).map((k) => byKey.get(k)!);
  };
  // Windows are local by definition, so under device grouping they ride in
  // this device's section; a remote group holds sessions only.
  //
  // Each device's section is shaped the same way (./railPin), HERE, before
  // numbering — so what a fold takes out leaves railOrder too:
  //  1. a folded family (the default: lib/familyFold) takes its workers out,
  //     on this device and another alike — never the focused session, never
  //     a worker that needs you;
  //  2. the rows that need you are pinned to the section's top — a worker
  //     with its family (its parent above it), so it is listed once;
  //  3. a long section folds its idle rows behind "+N quiet".
  type Entry = { key: string; inst?: Instance; win?: WindowRow };
  const isQuietEntry = (e: Entry) =>
    !!e.inst && railClassOf(e.inst, needsKind.get(e.key)) === CLASS_IDLE;
  // The chip's tone (lib/stateWords): only a quiet (Idle) row folds — an
  // Offline one is red and keeps its Restart in sight.
  const toneOfEntry = (e: Entry): StateTone => (e.inst ? chipOf(deriveSessionState(e.inst), e.inst).tone : "quiet");
  const shapeSection = (dkey: string, full: Entry[]) => {
    const folded = foldFamilies(full, opened, ui.focused, needsSet);
    const collapsed = grouped && ui.collapsedDevices.has(dkey);
    // Manual pins only what a fold would hide (railPin pinsFor); Needs you
    // first pins every row that needs you.
    const runOf = new Map(full.map((e) => [e.key, e.inst && !e.inst.device ? e.inst.run?.id || "" : ""]));
    const pins = pinsFor(ui.railSort, pinSet, {
      sectionFolded: collapsed,
      inFoldedGroup: (k) => !!runOf.get(k) && ui.collapsedRuns.has(runOf.get(k)!),
    });
    const { pinned, rest } = pinNeedsYou(folded, pins);
    const q = foldQuiet(rest, {
      isQuiet: isQuietEntry,
      tone: toneOfEntry,
      needs: unquiet,
      focused: ui.focused,
      open: quietOpen.has(dkey),
      parents: parentsOnRail,
      total: folded.length,
    });
    return { dkey, all: folded, pinned, rest: q.list, quiet: q.quiet, collapsed };
  };
  const local = shapeSection("__self", toRail(localRows, windows));
  // Ship lanes: this device's rail split into run groups (each under its
  // header, folded or not) and the rest ("On their own"). Re-sequencing only —
  // the same entries, so the published keys below are still exactly what is
  // rendered, and a folded group leaves them the way a folded device does.
  // The pinned rows are out of it already: a folded group never hides one.
  const localSplit = splitRail(local.rest, runs, {
    collapsed: ui.collapsedRuns,
    act: effectiveActivity,
    // A group's "N need you" counts the one selector's rows (lib/needsYou).
    needs: needsSet,
  });
  const devRails = remoteDevs.map((dev) => shapeSection(dev.device, toRail(byDev.get(dev.device) || [], [])));
  // A peer's group folds under its own key, never a device's.
  const peerRails = peers.map((g) => shapeSection("peer:" + g.device, toRail(g.rows, [])));
  // Another device's (or a peer's) rows that need you, watched: when the
  // list has scrolled them out of sight — a long This-device section on a
  // 1280×800 screen — one line under the list says so and brings them into
  // view (pass-2 M11). The pinned rows are the ones that need you (and a
  // worker's parent lifted with it: not watched, it needs nothing).
  const farSections = grouped
    ? [
        ...remoteDevs.map((dev, i) => ({
          dkey: dev.device,
          label: deviceTitle(dev.host && hostCounts.get(dev.host) === 1 ? dev.host : dev.device, false),
          titles: devRails[i].pinned.filter((r) => r.inst && needsSet.has(r.key)).map((r) => r.key),
        })),
        ...peers.map((g, pi) => ({
          dkey: peerRails[pi].dkey,
          label: peerGroupWords(g).text,
          titles: peerRails[pi].pinned.filter((r) => r.inst && needsSet.has(r.key)).map((r) => r.key),
        })),
      ].filter((f) => f.titles.length > 0)
    : [];
  const outOfSight = useOutOfSight(farSections.flatMap((f) => f.titles));
  const farNeeds: FarNeeds[] = farSections
    .map((f) => {
      const titles = f.titles.filter((t) => outOfSight.has(t));
      const where: FarNeeds["where"] = titles.some((t) => outOfSight.get(t) === "below") ? "below" : "above";
      return { ...f, titles, where };
    })
    .filter((f) => f.titles.length > 0);
  // PUBLISH the rendered row order — grouping and folds applied,
  // i.e. exactly the sequence renderRail numbers below. The keymap's
  // Alt+N / Ctrl+Tab and the notification "[N]" prefixes read railOrder
  // instead of re-deriving it, so a number can never point at a row the
  // badge doesn't show. A folded device still draws (and numbers) the rows
  // that need you.
  const sectionKeys = (sec: ReturnType<typeof shapeSection>, body: string[]) =>
    sec.pinned.map((r) => r.key).concat(sec.collapsed ? [] : body);
  const displayedKeys: string[] = sectionKeys(local, splitKeys(localSplit)).concat(
    ...(grouped ? devRails.concat(peerRails).map((sec) => sectionKeys(sec, sec.rest.map((r) => r.key))) : [])
  );
  // Keyed by content: the array is rebuilt every render, and the store's
  // setRailOrder already no-ops on equal rows.
  const railSig = JSON.stringify(displayedKeys);
  useEffect(() => {
    useUi.getState().setRailOrder(displayedKeys);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [railSig]);
  // The rail follows the focus (./railFollow): a switch — by voice, keys or
  // the sky — scrolls the focused row into view, unfolding a run group or a
  // device section over it; a voice switch also pulses the row.
  const railFolds: RailFold[] = [
    ...localSplit.groups.map((g) => ({
      kind: "run" as const,
      id: g.id,
      collapsed: !!g.collapsed,
      keys: g.entries.map((e) => e.key),
    })),
    ...(grouped
      ? [
          ...[local, ...devRails, ...peerRails].map((sec) => ({
            kind: "device" as const,
            id: sec.dkey,
            collapsed: sec.collapsed,
            // The pinned rows are drawn while folded: nothing to unfold.
            keys: sec.all.filter((r) => !sec.pinned.includes(r)).map((r) => r.key),
          })),
        ]
      : []),
  ];
  const mruHead = ui.mru[0] || "";
  useRailFollow({
    focused: ui.focused,
    head: mruHead.startsWith("\u0000") ? mruHead : null,
    pulse: ui.railPulse,
    folds: railFolds,
    unfold: (f) => (f.kind === "run" ? ui.toggleRunCollapsed(f.id) : ui.toggleDeviceCollapsed(f.id)),
  });
  // The last NestInfo handed to each row, reused while it is unchanged so
  // the memoized rows don't all re-render on every Sidebar render.
  const nestSeen = useRef(new Map<string, NestInfo>());
  const stableNest = (key: string, n: NestInfo) => {
    const prev = nestSeen.current.get(key);
    if (prev && sameNest(prev, n)) return prev;
    nestSeen.current.set(key, n);
    return n;
  };
  let rowIdx = -1;
  // Family nesting is computed per rendered list, AFTER grouping and the
  // filter, so a worker indents only where it really sits directly under its
  // parent (or a sibling) on screen. It is paint only: `list` — and with it
  // rowIdx, the published railOrder above and every drop target — is used
  // exactly as given.
  const renderRail = (
    list: Array<{ key: string; inst?: Instance; win?: WindowRow }>,
    taskOf?: Map<string, ShipTask>
  ) => {
    const nest = railNesting(list.map((r) => ({ key: r.key, parent: r.inst?.parent })));
    return list.map((r, i) => {
      rowIdx += 1;
      const parent = r.inst?.parent;
      return r.inst ? (
        <SidebarRow
          key={r.key}
          inst={r.inst}
          idx={rowIdx}
          numbered={!calm}
          onScreen={onScreen.has(r.key)}
          dropCue={cueFor(r.key)}
          nest={stableNest(r.key, nest[i])}
          kids={(r.inst.device ? remoteFamilies : families).get(r.key)}
          fold={marks.get(r.key)}
          parentLive={!!parent && (r.inst.device ? remoteFamilies : families).get(parent)?.includes(r.inst) === true}
          runTask={taskOf?.get(r.key) ?? null}
          leadRun={r.inst.run?.role === "lead" ? runById.get(r.inst.run.id) ?? null : null}
          {...rowProps}
        />
      ) : (
        <WindowRowItem
          key={r.key}
          row={r.win!}
          idx={rowIdx}
          numbered={!calm}
          onScreen={winOnScreen.has(r.key)}
          dropCue={cueFor(r.key)}
          {...rowProps}
        />
      );
    });
  };

  // This device's rail: each run group's header, its rows (unless folded) and
  // its queued lines, then "On their own" (only under a group) and the rest.
  // Rendered in exactly splitKeys' sequence, so rowIdx === the published
  // railOrder position. Headers and queued lines don't touch rowIdx.
  const groupRepo = (entries: Array<{ inst?: Instance }>) =>
    entries.find((e) => e.inst?.folder)?.inst?.folder || "";
  const renderLocal = () => (
    <>
      {localSplit.groups.map((g) => (
        <Fragment key={"run:" + g.id}>
          <RunGroupHeader group={g} repoPath={groupRepo(g.entries)} />
          {!g.collapsed && renderRail(g.entries, g.taskOf)}
          {!g.collapsed &&
            g.queued.map((t, i) => <QueuedRow key={"q:" + t.id} task={t} pos={i} groupName={g.name} />)}
        </Fragment>
      ))}
      {/* A one-for-all / split family (its lead + workers) is a group in its
          own right: never filed under "On their own". */}
      {renderRail(localSplit.families, familyTaskOf)}
      {localSplit.groups.length + localSplit.families.length > 0 && localSplit.own.length > 0 && <OwnHeader />}
      {renderRail(localSplit.own, familyTaskOf)}
    </>
  );

  // A section's "+N quiet" line, at its end (./railPin foldQuiet). Not a rail
  // row: never numbered, never a drop target.
  const quietLine = (sec: ReturnType<typeof shapeSection>) =>
    sec.quiet > 0 && !sec.collapsed ? (
      <li className="quiet-fold" key={"quiet:" + sec.dkey}>
        <button
          type="button"
          className="quiet-fold-btn"
          aria-expanded={quietOpen.has(sec.dkey)}
          title={
            quietOpen.has(sec.dkey)
              ? "Fold the idle sessions away again — they keep their place"
              : "Show the idle sessions here — nothing in them needs you"
          }
          onClick={() => toggleQuiet(sec.dkey)}
        >
          {quietText(sec.quiet, quietOpen.has(sec.dkey))}
        </button>
      </li>
    ) : null;

  const cap = viewCap(effectiveViewMode(ui));
  // Counted off `listed`, not `instances`: the footer says how many sessions
  // you have, and a verify run the rail deliberately does not show must not be
  // one of them — "6 sessions" over a list of four is the bug the filter above
  // exists to prevent, moved down a div.
  const shownCount = listed.filter((i) => !ui.hidden.has(i.title)).length;
  const countHead =
    isFinite(cap) && shownCount > cap
      ? `${cap} of ${shownCount} shown`
      : `${listed.length} session${listed.length === 1 ? "" : "s"}`;

  // The head row (Find a session + order): Customize's switch for it
  // decides; a calm first hour (two sessions at most) has nothing to find —
  // "/" opens the finder either way.
  const findVisible = ui.showFilter && !calm;
  // The grid's first-run card (the setup checklist) — TerminalGrid's own test,
  // off the same GET /api/setup the footer's Setup chip reads.
  const firstRunCard = showSetupCard({
    sessions: instances.length,
    status: setup,
    onboarded: config?.onboarded,
  });
  // ONE setup signal in the footer: while the "Setup 1 of 3" chip is up, the
  // doctor's "setup issues" line is the same checklist said twice (with a
  // different count) — the chip opens the same modal, which lists the issue.
  const setupReq = setupCount(setup);
  const setupReqDone = !!setup && setupReq.total > 0 && setupReq.done === setupReq.total;
  const setupChip = showSetupChip({
    sessions: instances.length,
    status: setup,
    onboarded: config?.onboarded,
  });

  // The bars (Customize → Sidebar): the ones above the session list fold
  // into the Tools row (./ToolsFold), the ones the person moved below it
  // stay there. The gauges (Usage, Memory) are not the rail's: they live in
  // the top bar (usage/TopGauges), so the rail's height is sessions.
  // (The calm check covers the first render, before the effect above has
  // folded the calm defaults into hiddenBars.)
  const barOn = (key: string) =>
    !ui.hiddenBars.has(key) && !(calm && !ui.barsExplicit && calmHidesBar(key));
  const sections = orderedSections(ui.barOrder, extKeys);
  const anchorAt = sections.indexOf(SESSIONS_KEY);
  const isTool = (key: string) => key !== SESSIONS_KEY && !GAUGE_BARS.includes(key) && barOn(key);
  const toolsAbove = sections.slice(0, anchorAt).filter(isTool);
  const toolsBelow = sections.slice(anchorAt + 1).filter(isTool);
  const barLabel = (key: string) =>
    SIDEBAR_BARS.find((b) => b.key === key)?.label || extBars.find((b) => b.key === key)?.label || "";
  const barSlot = (key: string) => (
    <BarSlot
      key={key}
      barKey={key}
      dragging={secDrag === key}
      cue={secCue && secCue.key === key && secDrag !== key ? secCue.cue : null}
      onStart={setSecDrag}
      onEnd={() => {
        setSecDrag(null);
        setSecCue(null);
      }}
      onOver={secOver}
      onLeave={secLeave}
      onDropSection={moveSection}
    >
      {barContent(key, { onOpenChat })}
    </BarSlot>
  );

  return (
    <aside id="sidebar">
      <SidebarResizer />
      {toolsAbove.length > 0 && (
        // The Tools toggle shares the Find row: one row before the sessions.
        <ToolsFold labelOf={barLabel} side={findVisible ? <RailFind /> : undefined}>
          {toolsAbove.map(barSlot)}
        </ToolsFold>
      )}
      <div
              className={
                "sessions-block" +
                (secCue && secCue.key === SESSIONS_KEY ? ` drop-${secCue.cue}` : "")
              }
              {...sessionsDrop}
            >
              {/* Mount point: core/slots.js renders a bar here per registered addon. */}
              <div id="addon-bars" ref={addonBarsRef} />
              {findVisible && !toolsAbove.length && <RailFind />}
              <BulkBar />
              <MemoryWaitBar />
              <OfflineBar />
              <GuestBar />
              <PeerSharedRows />
              {config?.guest && (
                <div className="guest-note" id="guest-note" title="Only the sessions on your link are listed">
                  {guestNote(config.guest)}
                </div>
              )}
              <ul
                id="instance-list"
                onPointerEnter={() => setOverList(true)}
                onPointerLeave={() => setOverList(false)}
                // Only KEYBOARD focus freezes the order: a clicked row keeps
                // focus too, and that must not hold the sort until the next
                // click elsewhere.
                onFocus={(e) => setKeysInList(focusVisible(e.target))}
                onBlur={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setKeysInList(false);
                }}
              >
                {grouped && (
                  <DeviceHeader
                    devKey="__self"
                    label={deviceTitle(devices?.self?.host || "", true)}
                    count={localRows.length}
                    needs={localNeeds}
                    collapsed={local.collapsed}
                    title={"This device" + (devices?.self?.host ? " — " + devices.self.host : "")}
                    showForget={false}
                    onToggle={() => ui.toggleDeviceCollapsed("__self")}
                    onNeeds={() => useUi.getState().openDecisions({ target: "", scope: { device: "" } })}
                  />
                )}
                {renderRail(local.pinned)}
                {!local.collapsed && renderLocal()}
                {quietLine(local)}
                {grouped &&
                  remoteDevs.map((dev, di) => {
                    const devRows = byDev.get(dev.device) || [];
                    const dkey = dev.device;
                    const sec = devRails[di];
                    const d = dev as unknown as Record<string, unknown>;
                    // Connected: its session count. Otherwise what is wrong,
                    // in the count's place.
                    const offline = d.connected ? "" : !d.reachable ? "no MindFlock" : "not connected";
                    const host = dev.host && hostCounts.get(dev.host) === 1 ? dev.host : dkey;
                    // "Not one of your devices yet" and its Add to my
                    // devices… live in the header's ⋯ menu (lib/fleet
                    // sidebarDeviceNote), not as a banner in the list.
                    const { note, action } = sidebarDeviceNote(dev, devRows.length);
                    return (
                      <Fragment key={dkey}>
                        <DeviceHeader
                          devKey={dkey}
                          label={deviceTitle(host, false)}
                          count={offline ? null : devRows.length}
                          offline={offline}
                          needs={needsCount(devRows.map((i) => i.title), needsSet)}
                          collapsed={sec.collapsed}
                          title={
                            dev.host +
                            (dev.os ? "  ·  " + dev.os : "") +
                            (dev.ip ? "  ·  " + dev.ip : "") +
                            (d.member ? "  ·  One of your devices — remove it in Settings → Your devices" : "")
                          }
                          // A member stays connected through the shared device
                          // key, so forgetting its token disconnects nothing.
                          showForget={canDisconnect(dev)}
                          note={note}
                          action={action}
                          onToggle={() => ui.toggleDeviceCollapsed(dkey)}
                          onNeeds={() => useUi.getState().openDecisions({ target: "", scope: { device: dkey } })}
                        />
                        {renderRail(sec.pinned)}
                        {!sec.collapsed && renderRail(sec.rest)}
                        {quietLine(sec)}
                      </Fragment>
                    );
                  })}
                {grouped &&
                  peers.map((g, pi) => {
                    const sec = peerRails[pi];
                    // "Erik · connected", or — the link dropped, its rows
                    // remembered for a minute — "Erik · offline — reconnecting".
                    const words = peerGroupWords(g);
                    return (
                      <Fragment key={sec.dkey}>
                        <DeviceHeader
                          devKey={sec.dkey}
                          label={words.text}
                          count={g.rows.length}
                          needs={needsCount(g.rows.map((i) => i.title), needsSet)}
                          collapsed={sec.collapsed}
                          title={words.title}
                          showForget={false}
                          peer={g.label}
                          peerOffline={words.offline}
                          onToggle={() => ui.toggleDeviceCollapsed(sec.dkey)}
                        />
                        {renderRail(sec.pinned)}
                        {!sec.collapsed && renderRail(sec.rest)}
                        {quietLine(sec)}
                      </Fragment>
                    );
                  })}
              </ul>
              {/* No sessions at all (read, not still loading): ONE quiet line
                  — the main area holds the New session button; a second one
                  here said the same thing twice (workspace sweep, pass 2). */}
              {instancesRead && instances.length === 0 && (
                <p className="rail-empty" id="rail-empty">
                  {RAIL_EMPTY_TEXT}
                </p>
              )}
              {farNeeds.map((f) => {
                const words = farNeedsText(f);
                return (
                  <button
                    key={"far:" + f.dkey}
                    type="button"
                    className="far-needs"
                    data-device={f.dkey}
                    title={farNeedsTip(f, (t) => farName(t, ui.aliases))}
                    onClick={() =>
                      document
                        .getElementById("instance-list")
                        ?.querySelector<HTMLElement>('li[data-title="' + CSS.escape(f.titles[f.titles.length - 1]) + '"]')
                        ?.scrollIntoView({ block: "nearest", behavior: "smooth" })
                    }
                  >
                    <span className="far-arrow" aria-hidden="true">
                      {f.where === "below" ? "↓" : "↑"}
                    </span>
                    <span className="far-words">{words}</span>
                  </button>
                );
              })}
              {/* A button, never an <li>: everything inside #instance-list is
                  a rail row, and the rail's SSR tests split on '<li class="'. */}
              {(closedCount > 0 || favCount > 0) && (
                <div className="rail-foot-links">
                  {favCount > 0 && (
                    <button
                      type="button"
                      id="favorites-btn"
                      className="foot-link recent-link fav-link"
                      title="Sessions you starred to come back to: open one, or reopen a closed one as it was"
                      onClick={() => ui.openDialogFor("favorites")}
                    >
                      <Icon name="pin" size={12} /> Favorites
                    </button>
                  )}
                  {closedCount > 0 && (
                    <button
                      type="button"
                      id="recent-btn"
                      className="foot-link recent-link"
                      title="Reopen closed sessions or clear what they left on disk (Ctrl+Shift+T reopens the last one)"
                      onClick={() => ui.openDialogFor("recent")}
                    >
                      Recently closed
                    </button>
                  )}
                </div>
              )}
            </div>
      {toolsBelow.map(barSlot)}
      <footer id="sidebar-footer">
        {/* Setup: the doctor's warning and the "Setup 3/5" chip, side by
            side; both open the Setup checklist. The warning waits out the
            grid's first-run card — that card IS the checklist, and a second
            "setup issues" line beside it is noise. */}
        <div className="foot-row foot-setup">
          {doctorWarn.failing && !doctorWarn.dismissed && !firstRunCard && !setupChip && (
            <div id="doctor-warn">
              <span className="dw-text">
                <Icon name="st-failed" size={12} /> setup issues —
              </span>
              <button
                type="button"
                id="doctor-warn-open"
                className="linklike"
                onClick={() => ui.openDialogFor("setup")}
              >
                open Setup
              </button>
              <button
                type="button"
                id="doctor-warn-dismiss"
                title="Dismiss until reload"
                aria-label="Dismiss setup warning"
                onClick={doctorWarn.dismiss}
              >
                <Icon name="x" size={12} />
              </button>
            </div>
          )}
          {/* Amber while a REQUIRED step is left; gone once every required
              step is done — the optional ones are offers, and Setup stays in
              Settings and the palette. */}
          {!setupReqDone && (
            <span className="setup-chip-slot">
              <SetupChip />
            </span>
          )}
        </div>
        {/* The views' segmented control, and Terminals' pane counts (ViewRow). */}
        <ViewRow calm={calm} />
        {/* "Add more bars" is the opposite of what a first hour needs. */}
        {!calm && (
          <Hint id="customize" className="hint-footer">
            More sidebar bars — like <b>Prompts</b> — are under <b>Customize</b>.
          </Hint>
        )}
        <div className="foot-row foot-tools">
          <span id="session-count">{countHead}</span>
          <FooterCustomize />
          {/* Send feedback…, Keyboard shortcuts, What's new (HelpMenu). */}
          <HelpMenu />
        </div>
      </footer>
    </aside>
  );
}

/** A device section's header: "▾ This device   15 · 6 need you", or another
 * device's host name (as the device reports it — never re-cased or cut) with its
 * own counts. The header is the section's fold toggle. Its ⋯ holds what
 * concerns the device itself — "Not one of your devices yet · Add to my
 * devices…", Connect…, Disconnect… — so none of it sits in the session list.
 * The needs-you count is the attention tone, as everywhere. */
function DeviceHeader(props: {
  devKey: string;
  label: string;
  /** Its session count; null while it can't be read (see `offline`). */
  count: number | null;
  /** What is wrong with the device, in the count's place ("no MindFlock"). */
  offline?: string;
  /** How many of its sessions need you; 0 draws nothing. */
  needs?: number;
  collapsed: boolean;
  title: string;
  showForget: boolean;
  /** A peer link's group: the peer's name (the ⇄ marker says so). */
  peer?: string;
  /** That peer's link is down (its rows are remembered, greyed). */
  peerOffline?: boolean;
  /** The device's own line for the ⋯ menu (lib/fleet sidebarDeviceNote). */
  note?: string;
  /** "add": Add to my devices… (Settings → Your devices on it); "connect":
   * Your devices → Advanced's pasted-token pairing with this device
   * preselected, for a MindFlock too old to join. */
  action?: "add" | "connect" | null;
  onToggle(): void;
  /** The need-you count's door: Decisions with only this device's items. */
  onNeeds?(): void;
}) {
  // The Disconnect forgets the device's token — pairing it again is the only
  // way back — so it asks first, on a strip under the header (the row ✕'s
  // close-confirm; never confirm(): the desktop app has none).
  const [armed, setArmed] = useState(false);
  const [menu, setMenu] = useState(false);
  const disconnect = async () => {
    setArmed(false);
    try {
      await api(`/api/devices/${encodeURIComponent(props.devKey)}/disconnect`, {
        method: "POST",
      });
      toast("Disconnected " + props.label);
      refreshInstances();
    } catch (err) {
      toast("Disconnect failed: " + (err as Error).message);
    }
  };
  const counts = deviceCounts(props.count ?? 0, props.needs || 0);
  const hasMenu = !!props.note || !!props.action || props.showForget;
  const menuId = "dev-menu-" + props.devKey.replace(/[^\w-]/g, "_");
  return (
    <>
      <li
        className={"device-group" + (props.peerOffline ? " peer-offline" : "") + (props.needs ? " has-needs" : "")}
        title={props.title}
        data-device={props.devKey}
      >
        {/* The header is the fold toggle: a real button, so Tab reaches it and
            a screen reader hears whether the group is open. */}
        <button
          type="button"
          className="dev-toggle"
          aria-expanded={!props.collapsed}
          aria-label={
            props.label +
            (props.count != null ? ", " + props.count + (props.count === 1 ? " session" : " sessions") : "") +
            (props.offline ? ", " + props.offline : "")
          }
          onClick={props.onToggle}
        >
          <span className="dev-caret" aria-hidden="true">
            <Icon name={props.collapsed ? "chev-r" : "chev-d"} size={12} />
          </span>
          {props.peer && (
            // Connected / offline, before the name — the row chips' dot.
            <span className={"dev-peer-dot" + (props.peerOffline ? " off" : "")} aria-hidden="true" />
          )}
          <span className="dev-name">{props.label}</span>
          {props.peer && (
            <span className="dev-peer" title={`Shared by ${props.peer} over a peer link`} aria-hidden="true">
              <Icon name="device" size={12} />
            </span>
          )}
          <span className="dev-counts" aria-hidden="true">
            {props.offline ? (
              <span className="dev-count off">{props.offline}</span>
            ) : (
              <span className="dev-count">{counts.total}</span>
            )}
            {counts.needs && <span className="dev-sep">·</span>}
          </span>
        </button>
        {counts.needs && !props.onNeeds && <span className={"dev-needs " + NEED_YOU_COUNT_CLASS}>{counts.needs}</span>}
        {counts.needs && props.onNeeds && (
          // Its own button (not the fold toggle's): Decisions with only this
          // device's items, the scope said on screen with a Show all.
          <button
            type="button"
            className={"dev-needs dev-needs-btn " + NEED_YOU_COUNT_CLASS}
            title={"Open Decisions with only " + props.label + "'s — " + counts.needs}
            aria-label={counts.needs + " on " + props.label + ": open them in Decisions"}
            onClick={(e) => {
              e.stopPropagation();
              props.onNeeds?.();
            }}
          >
            {counts.needs}
          </button>
        )}
        {hasMenu && (
          <button
            type="button"
            className={"dev-more" + (menu ? " open" : "") + (props.action ? " has-action" : "")}
            title={props.note ? props.note + " — more" : "More for " + props.label}
            aria-label={"More for " + props.label}
            aria-haspopup="menu"
            aria-expanded={menu}
            aria-controls={menu ? menuId : undefined}
            onClick={(e) => {
              e.stopPropagation();
              setMenu(!menu);
              setArmed(false);
            }}
          >
            <Icon name="more" size={14} />
          </button>
        )}
      </li>
      {menu && (
        <li className="device-menu" id={menuId} role="menu" aria-label={props.label}>
          {props.note && <span className="dev-menu-note">{props.note}</span>}
          {props.action && (
            <button
              type="button"
              role="menuitem"
              className="dev-connect"
              data-add-device={props.action === "add" ? props.devKey : undefined}
              autoFocus
              onClick={(e) => {
                e.stopPropagation();
                setMenu(false);
                openDevicesFor({ device: props.devKey });
              }}
            >
              {props.action === "add" ? "Add to my devices…" : "Connect…"}
            </button>
          )}
          {props.showForget && (
            <button
              type="button"
              role="menuitem"
              className="dev-forget"
              autoFocus={!props.action}
              onClick={(e) => {
                e.stopPropagation();
                setMenu(false);
                setArmed(true);
              }}
            >
              Disconnect…
            </button>
          )}
        </li>
      )}
      {armed && props.showForget && (
        <li className="device-forget-confirm" role="group" aria-label={`Disconnect ${props.label}?`}>
          <span className="del-q">
            Disconnect {props.label}? This forgets its token — its sessions leave this list until you pair it again.
          </span>
          <span className="del-acts">
            <button type="button" className="danger" onClick={() => void disconnect()}>
              Disconnect
            </button>
            <button type="button" autoFocus onClick={() => setArmed(false)}>
              Cancel
            </button>
          </span>
        </li>
      )}
    </>
  );
}
