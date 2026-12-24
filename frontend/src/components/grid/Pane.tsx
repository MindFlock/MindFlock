/** One session pane (port of app.js makePane, section 14): header with grip /
 * title / the person's choice of tabs and buttons (lib/paneHeader — Customize
 * → Pane header) / ⋯ always last, the terminal hosts, Diff + Map + Queue
 * tabs, and the budget-lock overlay (Map is git-gated exactly like Diff). The
 * header draws words while they fit and icons once they don't (measured —
 * `fitStep`); there is no Pause button — only ▶ Resume, on a paused
 * session. Terminals are adopted from lib/terminals' registry so they never
 * remount with the pane. */

import { gateCover } from "../../lib/waitWhy";
import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import type { Instance } from "../../api/types";
import { instApi } from "../../api/client";
import { refreshInstances, useConfig, useMemory } from "../../state/queries";
import { fmtMb, memoryReading, memoryTip, memoryTone, type MemoryTone } from "../../lib/sessionMemory";
import { useUi } from "../../state/store";
import { fmtUsd, displayBranch, firstLine } from "../../lib/format";
import { fastTrackStep, liveStep, nextStep, resetStep, withVerifyVerdict } from "../../lib/stage";
import { cleanupMissing, popOutSession, selectSession } from "../../lib/sessionActions";
import { sessionLabel } from "../../lib/sessionLabel";
import {
  focusTerm,
  freezeTerm,
  getTerm,
  peekTerm,
  releaseTerm,
  termCover,
  UNREACHABLE_MS,
  type DragScreenCtx,
  type TermHandle,
} from "../../lib/terminals";
import { startSession } from "../../lib/revive";
import { startWaiting } from "../../lib/launchGate";
import { isShown, repaintTerm, trackRepaint } from "../../lib/wsTerm";
import { toast } from "../../lib/toast";
import { copyPaneHistory } from "../../lib/paneHistory";
import { dropSideFor, type DropSide } from "./layout";
import { popoutSupported } from "../../lib/popout";
import { tearOffPlacement, trackDrag } from "./tearOff";
import type { DragCtx } from "./TerminalGrid";
import { DiffTab } from "./DiffTab";
import { HistoryOverlay } from "./HistoryOverlay";
import { PaneFindBar, type FindMode } from "./PaneFindBar";
import { PausedBody } from "./PausedBody";
import { HeldBody } from "./HeldBody";
import { SetupApproval } from "../setup/SetupApproval";
import { isHeldOffline } from "../../lib/heldOffline";
import { QueueTab } from "./QueueTab";
import { ThreadTab } from "./ThreadTab";
import { CodeMapTab, prefetchCodeMap } from "./CodeMapTab";
import { SessionUsageChip } from "../usage/SessionUsageChip";
import { AccountChip } from "./AccountChip";
import { DriveButton } from "../presence/Presence";
import { useMe } from "../../lib/presence";
import { FastTrackMenu } from "./FastTrackMenu";
import { PaneMoreMenu } from "./PaneMoreMenu";
import { SessionMenu } from "../sidebar/SessionMenu";
import { withVerifyItem } from "../sidebar/verifyMenu";
import { withPrReviewItem } from "../sidebar/prReviewMenu";
import { PaneVerifyStrip } from "./PaneVerifyStrip";
import { arrivingLine, cancelArrival } from "../../lib/placement";
import { PaneChecksStrip } from "../checks/PaneChecksStrip";
import { MidName } from "../sidebar/MidName";
import { hasUncommitted, sessionMenu } from "../../lib/sessionMenu";
import { actionCtx, sessionAction } from "../../lib/sessionActionTable";
import { folderInUseText } from "../../lib/sessionActions";
import { errorPop } from "../../lib/errorPop";
import { useCalm } from "../../lib/useCalm";
import { agentBlocked, agentBlockedState, deriveSessionState } from "../../lib/sessionState";
import { tileState } from "./tileState";
import { AgentBlockedBanner } from "../setup/AgentBlocked";
import { PaneFlightStrip } from "../flights/FlightStrip";
// After FlightStrip, whose Flights.css (unlayered) these tile rules adjust.
import "./paneRouteStrip.css";
import { SessionFlight } from "../flights/SessionFlight";
import { flightDrives, rowWaitsOnYou } from "../../lib/flights";
import { useSetup } from "../setup/useSetup";
import { VerdictChip } from "../dialogs/VerdictChip";
import { JointVerdictChip } from "../settings/screens/peer/JointCheck";
import { leadsTeamRun, newestReportTs, TEAM_RUN_LABEL, threadBadge } from "../../lib/thread";
import { effectiveActivity } from "../../lib/stage";
import {
  FIT_START,
  TITLE_ROOM_PX,
  fitForget,
  fitLevelOf,
  fitStep,
  headerItems,
  type FitSteps,
  type PaneButtonId,
  type PaneTabId,
  TAB_ICON,
} from "../../lib/paneHeader";
import { Icon } from "../../icons";
import { paneMenuReadout } from "../../lib/paneMenuReadout";
import { codemapSeenAt, redZoneChip, subscribeCodemapSeen } from "../../lib/codemapSeen";
import { mapTabBadge } from "../../lib/mapEntry";
import { arrivedTitle, dismissMapSituation, dismissedFor, mapSituation, subscribeMapDismissed } from "../../lib/mapSituation";
import { hereWords, isPeerRow, peerPaneStrip } from "../../lib/peerSessions";
import { guestName, isPeerFocus, useGuestFocus } from "../../lib/guestFocus";
import { chordLabel, keymapVersion, shortcutLabels, subscribeKeymap } from "../../lib/keymap";
import {
  ASK_WORKERS_KEYS,
  FLOCK_KEYS,
  flockAvailable,
  flockChipLabel,
  flockTooltip,
  closeWorkersMenu,
  openWorkersMenu,
  useWorkersMenu,
} from "../../lib/workersRequest";
import { WorkersMenu } from "./WorkersMenu";
import { useUnsentNoteCount } from "../../state/reviewNotes";
import { usePaneFamily } from "./paneFamily";

/** "thread" is the Team run tab (the plan, the merge order and the workers of
 * the team run this session leads), opened by its own button or
 * store.threadOpen; the id stays for saved tabs and links. */
type Tab = "agent" | "shell" | "diff" | "queue" | "map" | "flight" | "thread";

/** Tabs that need git (the Map reads the worktree's files, diff and imports). */
const GIT_TABS: ReadonlySet<string> = new Set(["diff", "map"]);
/** Idle before the focused pane warms its Map (a click-through of several panes must not start several). */
const MAP_PREFETCH_MS = 1500;

/** Tabs this pane can draw a body for. A saved or requested tab outside it
 * shows the Agent tab instead of an empty pane. */
const BODY_TABS: ReadonlySet<string> = new Set(["agent", "shell", "diff", "queue", "map", "flight", "thread"]);

/** The tab a pane actually shows for a saved/requested one: a git tab without
 * git, a Team run tab on a session that leads no team run, or a tab with no
 * body here, falls back to Agent. */
function paneTab(t: string, git: boolean, lead: boolean): Tab {
  if (!BODY_TABS.has(t)) return "agent";
  if (GIT_TABS.has(t) && !git) return "agent";
  if (t === "thread" && !lead) return "agent";
  return t as Tab;
}

/** The pane's − button. Hiding is not ending: ✕ means end/close everywhere
 * else (the rail row, a special window's head), so this one wears a minus. */
const HIDE_TITLE = "Hide window — the session keeps running (show it again from its row)";

/** A Sky card's pane (`embedded`) holds its session's terminals while it is
 * open: the grid's pane for the same title leaves them where they are (its
 * ref re-runs on every render and would pull them back), and adopts them
 * again the moment the last card closes. */
const embedHolds = new Map<string, number>();
const embedSubs = new Set<() => void>();
const notifyHolds = () => embedSubs.forEach((f) => f());
const subscribeHolds = (f: () => void) => {
  embedSubs.add(f);
  return () => {
    embedSubs.delete(f);
  };
};
function holdTerms(title: string): () => void {
  embedHolds.set(title, (embedHolds.get(title) || 0) + 1);
  notifyHolds();
  return () => {
    const n = (embedHolds.get(title) || 1) - 1;
    if (n > 0) embedHolds.set(title, n);
    else embedHolds.delete(title);
    notifyHolds();
  };
}

/** No-op drag wiring for an embedded pane: it isn't a grid slot. */
const NO_DRAG: DragCtx = { dragTitle: null, start: () => {}, hover: () => {}, commit: () => {}, end: () => {} };

function queueRelTime(ms: number): string {
  const m = Math.ceil(ms / 60000);
  if (m < 60) return m + "m";
  const h = Math.floor(m / 60);
  return h + "h " + (m - h * 60) + "m";
}

function PaneImpl({
  inst,
  drag = NO_DRAG,
  dragging = false,
  embedded = false,
}: {
  inst: Instance;
  drag?: DragCtx;
  dragging?: boolean;
  /** Drawn inside a Sky card (flights/SkyLine), not a grid slot: no grip, no
   * drag, no hide −; the tabs, their bodies and the terminals are the grid's
   * own (the same per-title tab, the same registry terminals). */
  embedded?: boolean;
}) {
  const title = inst.title;
  // A grid pane whose terminals a Sky card holds right now (holdTerms).
  const held = useSyncExternalStore(
    subscribeHolds,
    () => !embedded && (embedHolds.get(title) || 0) > 0,
    () => false
  );
  useLayoutEffect(() => (embedded ? holdTerms(title) : undefined), [embedded, title]);
  const { data: config } = useConfig();
  // The tooltips name live shortcuts (chords, Workers…): a rebinding redraws
  // the pane, which is memoized and would otherwise keep the old keys.
  useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
  const focused = useUi((s) => s.focused === title);
  const alias = useUi((s) => s.aliases[title]);
  const lastTab = useUi((s) => s.lastTab[title]);
  const setLastTab = useUi((s) => s.setLastTab);
  const reduceMotion = useUi((s) => s.reduceMotion);
  // The Team run tab (id "thread"): only on a session that leads a team run
  // (lib/thread leadsTeamRun) — its plan, merge order and workers. Its badge
  // counts workers that need YOUR answer plus reports newer than the last
  // time you looked.
  // Read off the instances cache, not useInstances(): the pane re-renders
  // only when its family (or its memory rank) changes, not on every poll.
  const family = usePaneFamily(title);
  // The machine's RAM and pressure level (the same poll as the rail's memory
  // line) — what colours the memory chip.
  const { data: sysMem } = useMemory();
  const threadSeen = useUi((s) => s.threadLastSeen[title] || 0);
  // A group's lead always has one: its plan and its one PR live there, from
  // before its first worker exists.
  const threadShown = leadsTeamRun(inst);
  const badge = threadBadge(family.children, threadSeen, effectiveActivity);
  // The Diff tab's badge: review notes left on the diff and not yet sent.
  const notesUnsent = useUnsentNoteCount(title);
  // The Chain tab (key "flight"): shown once the session has a live diagram
  // worth drawing (a chain, workers, a parent, an armed fast-track —
  // lib/flightDiagram); ⋯ → "Chain…" opens it on any session. Its badge: the
  // chain needs you, or halted.
  const flightNeeds = rowWaitsOnYou(inst.flight) || inst.flight?.state === "halted";
  const newestReport = newestReportTs(family.children);
  // The Map tab's badge: the rail row's zone chip (a breach, an unseen block,
  // the guard off…), else a quiet count of changed files (lib/mapEntry).
  const seenAt = useCallback(() => codemapSeenAt(title), [title]);
  const mapSeen = useSyncExternalStore(subscribeCodemapSeen, seenAt, seenAt);
  const dismissedAt = useCallback(() => dismissedFor(title), [title]);
  const mapDismissed = useSyncExternalStore(subscribeMapDismissed, dismissedAt, dismissedAt);
  const rzChip = redZoneChip(inst.redzone, mapSeen);
  const mapBadge = mapTabBadge(rzChip, inst.diff_stat?.files || 0);
  // What the Diff tab reloads on: the session's diff stats moving.
  const stat = inst.diff_stat;
  const un = stat?.uncommitted;
  const diffStamp = stat
    ? [stat.files, stat.additions, stat.deletions, un?.files ?? "", un?.additions ?? "", un?.deletions ?? ""].join(",")
    : "";
  // This pane's ⏩ fast-track picker, when it is the one open (Ctrl+K F, the
  // row › menu and the palette open it from anywhere, so it lives in the
  // store rather than here).
  const ftMenu = useUi((s) => (s.fastTrackMenu?.title === title ? s.fastTrackMenu : null));
  // State, not a ref: the picker measures itself against the ⏩ button, and a
  // picker opened in the same frame the pane mounts must re-render once it
  // exists.
  const [ftEl, setFtEl] = useState<HTMLButtonElement | null>(null);
  // This pane's Workers… picker (lib/workersRequest keeps which one is open:
  // the ⋯ menus and the palette open it from anywhere), hung under the
  // Workers control.
  const wkMenu = useWorkersMenu(title);
  const [wkEl, setWkEl] = useState<HTMLButtonElement | null>(null);
  // Same "assume capable until the server says otherwise" fallback as the other
  // caps consumers (SidebarRow, CommandPalette, lib/sessionActions) — keep the
  // four literals identical so a PR affordance added here can't silently start
  // out disabled while the same button stays live everywhere else.
  const caps = config?.caps ?? {
    git: true,
    tailscale: true,
    ticketing: true,
    github: true,
  };
  // A General session has no repo: its Diff and Map tabs (and every git
  // affordance below) are off, as on a server without git.
  const gitHere = caps.git !== false && !inst.general;

  const missing = !!inst.workspace_missing;
  const loading = inst.status === "loading";
  // Paused: the agent was stopped on purpose. The Agent tab is a placeholder
  // (PausedBody) and NO agent socket is opened — the server refuses one with
  // 4423 rather than relaunch the agent; Resume brings the terminal back.
  const paused = inst.status === "paused";

  // A shared-folder (peer) session has no companion shell (it would run
  // outside the sandbox), so a saved "shell" tab opens on the agent instead.
  const savedTab = (inst.peer_share && lastTab === "shell" ? "agent" : lastTab) || "agent";
  const [tab, setTab] = useState<Tab>(paneTab(savedTab, gitHere, threadShown));
  const [booted, setBooted] = useState(false);
  const [wsState, setWsState] = useState("connecting");
  const [shellStarted, setShellStarted] = useState(savedTab === "shell");
  // The shell terminal's own state and first bytes, for its cover (TermCover).
  const [shellState, setShellState] = useState("connecting");
  const [shellBooted, setShellBooted] = useState(false);
  // Held offline after a crash (lib/heldOffline, backend core/held.py): the
  // row says so, or the agent socket was refused with 4424 ("held"). Like
  // Paused, the Agent tab is a placeholder (HeldBody) and NO agent socket is
  // opened; its Start mounts the terminal again. `started` bridges the poll
  // between a taken Start and the row no longer saying held.
  const heldRow = !paused && isHeldOffline(inst);
  const [started, setStarted] = useState(false);
  useEffect(() => {
    if (!heldRow) setStarted(false);
  }, [heldRow]);
  const heldOff = !paused && ((heldRow && !started) || wsState === "held");
  // Which pane's full-history overlay is open (null = closed). Opened by the
  // header history button or Ctrl+↑/↓ (dragSel null), or by drag-selecting
  // past a terminal edge — dragSel then carries the terminal's in-progress
  // selection (and edge which end of it) so the overlay continues the same
  // drag seamlessly. pos picks where the view opens (Ctrl+↑ starts at the
  // very top).
  const [histPane, setHistPane] = useState<{
    kind: "agent" | "shell";
    dragSel: string | null;
    edge?: "top" | "bottom";
    pos?: "top" | "bottom";
    ctx?: DragScreenCtx;
    /** The TUI's pinned-prompt row at gesture time — the anchor of last
     * resort when the visible rows (tool output) aren't in the transcript. */
    ghostSel?: string | null;
    /** Set by Ctrl+F: open in find mode, prefilled with this. */
    find?: string;
  } | null>(null);
  // The in-place find bar (Ctrl+F on a live terminal), which terminal it
  // searches and how (see PaneFindBar); null = closed.
  const [paneFind, setPaneFind] = useState<{
    kind: "agent" | "shell";
    query: string;
    mode: FindMode;
  } | null>(null);
  // The server indexes an idle agent pane for Ctrl+F ahead of time (a
  // briefly tall window, a sweep through its scrollback — see backend
  // core/pane_scroll_find.background_index). It announces it first, and the
  // pane shows a still snapshot until it's done, so none of it is seen.
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    let thaw: (() => void) | null = null;
    const off = ev.subscribe("pane.find_index", (env) => {
      if (env.session !== title || ev.isReplay(env)) return;
      if (env.data?.active) {
        if (!thaw) thaw = freezeTerm(title, "agent");
      } else if (thaw) {
        thaw();
        thaw = null;
      }
    });
    return () => {
      off();
      thaw?.();
    };
  }, [title]);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const fitTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  // The same name the rail row shows (alias, else the ticket/PR label, else
  // the title), so a pane can be matched to its row by eye. The tooltip keeps
  // the raw title and branch.
  const label = sessionLabel(
    (inst as unknown as { display_title?: string }).display_title || title,
    inst.branch || ""
  );
  const displayName = alias || label.text;
  // The strip above the terminal (lib/peerSessions): on a peer's session,
  // whose it is and how you are in it (or that they are offline); on one of
  // MY sessions a peer is on, who is here — the rail pill's names.
  const { focus: presence } = useGuestFocus();
  const theirs = isPeerRow(inst);
  const strip = theirs
    ? peerPaneStrip(inst)
    : (() => {
        const here = hereWords(
          Object.values(presence)
            .filter((f) => f.title === title && isPeerFocus(f.link))
            .map((f) => guestName(f.label))
        );
        return here ? { text: here, offline: false } : null;
      })();
  // A session on another tailnet device says which one. Local sessions say
  // nothing: a row only carries `device` once a second device is in play.
  const deviceName = inst.device ? inst.device_label || inst.device : "";
  const nameTip =
    (displayName !== title ? title + "  ·  " : "") +
    (inst.branch || title) +
    (deviceName ? "  ·  on " + deviceName : "");
  // The kind tag ("(tix) ") rides in its own span: a narrow head drops it
  // (Pane.css) so the few characters that fit are the name, not the tag.
  const kindTag = !alias && label.kind ? "(" + label.kind + ") " : "";
  const titleText =
    kindTag && displayName.startsWith(kindTag) ? (
      <>
        <span className="title-kind">{kindTag}</span>
        <MidName text={displayName.slice(kindTag.length)} />
      </>
    ) : (
      // Middle-truncated: a "-2" suffix is what tells two panes apart.
      <MidName text={displayName} />
    );

  // Adopt a registry terminal into a host div; re-runs safely on remount.
  const adopt = useCallback(
    (kind: "agent" | "shell") => (el: HTMLDivElement | null) => {
      if (!el || missing || loading || (kind === "agent" && paused)) return;
      if (kind === "agent" && heldOff) return;
      if (held) return;
      const handle = getTerm(title, kind);
      if (!el.contains(handle.container)) el.appendChild(handle.container);
      handle.onHistoryDrag = (sel, edge, ctx) =>
        setHistPane({ kind, dragSel: sel, edge, ctx, ghostSel: ghostRef.current });
      if (kind === "agent") {
        // The agent TUI pins its own contextual prompt row ("❯ …") at the top
        // while scrolled back. Lift its text into the prompt bar (so the bar
        // tracks what you're LOOKING at, not just the latest prompt) and let
        // the render mask the duplicate row on desktop.
        handle.onTopRow = (t) => {
          const m = /^\s*[❯>]\s+(.+)$/.exec(t);
          const g = m && m[1].trim() ? m[1].trim() : null;
          ghostRef.current = g; // adopt()'s closures are stale — ref, not state
          setGhost(g);
        };
      }
      if (kind === "agent") {
        handle.onState = (s) => setWsState(s);
        handle.onBoot = () => setBooted(true);
        setWsState(handle.state);
        // Re-adopting an already-booted terminal (pane remounted by a grid
        // move) never fires onBoot again — sync the cover off its flag.
        if (handle.booted) setBooted(true);
      } else {
        handle.onState = (s) => setShellState(s);
        handle.onBoot = () => setShellBooted(true);
        setShellState(handle.state);
        if (handle.booted) setShellBooted(true);
      }
      // Fit AND repaint: an adopted container was detached (a grid move, the
      // trip to the sky and back), and its rows are not drawn again until
      // something writes them — the "white until I scroll" pane.
      requestAnimationFrame(() => repaintTerm(handle.term, () => handle.doFit()));
    },
    [title, missing, loading, paused, held, heldOff]
  );

  // Pausing with the pane open: drop the agent terminal (its socket would
  // only be refused now) so Resume starts a fresh one; the shell stays.
  useEffect(() => {
    if (!paused) return;
    releaseTerm(title, "agent");
    setBooted(false);
    setWsState("paused");
  }, [paused, title]);

  // Held with the pane open (the agent died and the server holds it): drop
  // the agent terminal so Start begins a fresh one — never a reconnect.
  const heldNow = heldRow && !started;
  useEffect(() => {
    if (!heldNow) return;
    releaseTerm(title, "agent");
    setBooted(false);
    setWsState("held");
  }, [heldNow, title]);

  const fitSoon = useCallback(() => {
    clearTimeout(fitTimer.current);
    fitTimer.current = setTimeout(() => {
      const t: TermHandle | undefined = peekTerm(title, tab === "shell" ? "shell" : "agent");
      // A refit that changes nothing does not redraw, and this also runs
      // when a tab REVEALS the terminal (the observer below re-arms on a tab
      // change): repaint it, so a terminal shown again is never left blank.
      if (t) repaintTerm(t.term, () => t.doFit());
    }, 120);
  }, [title, tab]);

  // The window coming back (focus, restore, un-occlusion, another display, a
  // GPU restart — lib/wsTerm installRepaintTriggers) repaints the terminal
  // this pane is showing. Read at repaint time: the tab and the xterm (a
  // reconnect builds a new one) may both have changed since. Rows only, no
  // fit: these fire on every alt-tab, and a size that really changed already
  // reaches the pane-body ResizeObserver below — a repaint never resizes tmux.
  useEffect(() => {
    if (missing || loading) return;
    const kind = tab === "shell" ? "shell" : tab === "agent" ? "agent" : null;
    if (!kind) return;
    return trackRepaint({
      shown: () => isShown(peekTerm(title, kind)?.container),
      repaint: () => {
        const t = peekTerm(title, kind);
        if (t) repaintTerm(t.term);
      },
    });
  }, [title, tab, missing, loading]);

  // Debounced refits on pane-body resize (drag/reorder reflows fire many).
  useEffect(() => {
    if (!bodyRef.current || missing || loading) return;
    const obs = new ResizeObserver(fitSoon);
    obs.observe(bodyRef.current);
    return () => obs.disconnect();
  }, [fitSoon, missing, loading]);

  // Whether the pinned prompt shows its whole body. Collapsed to one line by
  // default; ONLY the arrow toggles it — no hover magic.
  const [pinOpen, setPinOpen] = useState(false);
  // The agent TUI's own pinned-prompt row text, when its top row shows one
  // (scrolled back in Claude Code). Non-null → the bar mirrors it and the
  // duplicate row is masked. The ref mirrors the state for adopt()'s stale
  // closures (the gesture handler reads it at fire time).
  const [ghost, setGhost] = useState<string | null>(null);
  const ghostRef = useRef<string | null>(null);

  // What the bar shows: the TUI's contextual prompt while scrolled back (it
  // tracks the section you're reading), the session's latest prompt at live.
  const ghostCore = (ghost || "").replace(/[…]+\s*$/, "").replace(/\s+/g, " ").trim();
  const fullNorm = (inst.last_prompt_full || "").replace(/\s+/g, " ");
  const ghostIsLatest = !ghost || (!!fullNorm && fullNorm.includes(ghostCore.slice(0, 80)));
  // Before the transcript names one (or for an agent without a transcript
  // reader), the task it was created with (Instance.Task, first line).
  const createTask = firstLine(inst.task);
  const task = inst.last_prompt || createTask || null;
  const pinLine = ghost ?? task;

  // Expanding an OLDER prompt (the ghost isn't the latest) needs its full
  // body looked up server-side — only the latest prompt's body rides the
  // snapshot. The ghost's own width-truncated text shows while it loads.
  const [lookup, setLookup] = useState<{ q: string; text: string } | null>(null);
  useEffect(() => {
    if (!pinOpen || ghostIsLatest || ghostCore.length < 8) return;
    if (lookup?.q === ghostCore) return;
    let dead = false;
    instApi<{ text?: string | null } | null>(title, "/prompt?q=" + encodeURIComponent(ghostCore))
      .then((j) => {
        if (!dead && j?.text) setLookup({ q: ghostCore, text: j.text });
      })
      .catch(() => {});
    return () => {
      dead = true;
    };
  }, [pinOpen, ghostIsLatest, ghostCore, title, lookup]);

  // The header's purpose line (below): the purpose sentence, else the task
  // line; its ❯ shows the whole latest prompt.
  const [promptOpen, setPromptOpen] = useState(false);
  const purpose = (inst.purpose || "").trim();
  const purposeText = purpose || task || "";
  const promptBody = inst.last_prompt ? inst.last_prompt_full || inst.last_prompt : inst.task || task || "";
  const purposeTip = purpose && task ? purpose + "\n\nLatest prompt: " + task : purposeText;

  const pinBody = ghostIsLatest
    ? inst.last_prompt
      ? inst.last_prompt_full || inst.last_prompt
      : inst.task || task
    : lookup?.q === ghostCore
      ? lookup.text
      : ghost;

  // Only the pin's APPEARING or disappearing changes the terminal's height, and
  // it does so without touching .pane-body, so the ResizeObserver above never
  // fires for it. Expanding is not in this list on purpose: the body is an
  // overlay, so opening a prompt costs no refit and no tmux resize (which the
  // backend's activity classifier would have to rebaseline anyway). The bar's
  // own text is ellipsized to one line, so changing it can't change the height
  // either.
  const hasPin = !!ghost;
  useEffect(() => {
    fitSoon();
  }, [hasPin, fitSoon]);

  // Ctrl+↑ / Ctrl+↓ on the focused pane opens the full-history view (at the
  // top / bottom respectively). Once it's open its own handler owns these
  // keys for in-view jumps, so this only fires from normal mode. Capture
  // phase so it wins over xterm; real text fields keep their arrows (the
  // terminal's hidden textarea is exempt — that IS the normal-mode case).
  useEffect(() => {
    if (!focused || missing || loading || histPane) return;
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
      const a = document.activeElement;
      const editing =
        a &&
        (a.tagName === "INPUT" ||
          a.tagName === "TEXTAREA" ||
          a.tagName === "SELECT" ||
          (a as HTMLElement).isContentEditable === true);
      if (editing && !a.closest(".xterm")) return;
      e.preventDefault();
      e.stopPropagation();
      setHistPane({
        kind: tab === "shell" ? "shell" : "agent",
        dragSel: null,
        pos: e.key === "ArrowUp" ? "top" : "bottom",
      });
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [focused, missing, loading, histPane, tab]);

  // Ctrl+F on a focused terminal: find across the pane's WHOLE scrollback,
  // the way a browser finds in a page (prefilled with a one-line terminal
  // selection, as browsers do) — the live pane itself scrolls to each hit
  // (PaneFindBar). The server says how, per pane, by what its mouse wheel
  // scrolls (GET …/find): tmux's history, or the app's own; only a pane that
  // scrolls from neither (an alternate screen with no mouse — a pager) gets
  // the full-history overlay's find instead. Only when the keyboard is in
  // this pane: a dialog's own Ctrl+F filter must win over a pane that merely
  // stays "focused" underneath it.
  useEffect(() => {
    if (!focused || missing || loading || histPane || paneFind) return;
    if (tab !== "agent" && tab !== "shell") return;
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey) return;
      if (e.key !== "f" && e.key !== "F") return;
      const a = document.activeElement;
      if (a && a !== document.body && !paneRef.current?.contains(a)) return;
      // A real text field in the pane keeps its own Ctrl+F; the terminal's
      // hidden textarea is exempt — that IS the case this is for.
      const editing =
        a &&
        (a.tagName === "INPUT" ||
          a.tagName === "TEXTAREA" ||
          a.tagName === "SELECT" ||
          (a as HTMLElement).isContentEditable === true);
      if (editing && !a.closest(".xterm")) return;
      e.preventDefault();
      e.stopPropagation();
      const kind = tab === "shell" ? "shell" : "agent";
      const sel = peekTerm(title, kind)?.term.getSelection().trim() ?? "";
      const query = sel && !sel.includes("\n") && sel.length <= 200 ? sel : "";
      instApi<{ mode: FindMode | "overlay" }>(title, `/find?pane=${kind}`)
        .then((r) => r.mode)
        .catch(() => "overlay" as const)
        .then((mode) => {
          if (mode === "overlay") setHistPane({ kind, dragSel: null, pos: "bottom", find: query });
          else setPaneFind({ kind, query, mode });
        });
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [focused, missing, loading, histPane, paneFind, tab, title]);

  // The Map is warmed for the pane you are looking at (focused, git, not
  // already on the Map tab) after a short idle, so clicking Map paints at
  // once — nine panes may exist, so never for all of them at once.
  useEffect(() => {
    if (!focused || !gitHere || missing || loading || tab === "map") return;
    const t = setTimeout(() => void prefetchCodeMap(title), MAP_PREFETCH_MS);
    return () => clearTimeout(t);
  }, [focused, gitHere, missing, loading, tab, title]);

  const showTab = (t: Tab) => {
    // A tab click while the full-history overlay covers the body is
    // navigation, not a request to switch under glass: without this the
    // clicked tab highlighted while the overlay kept covering its content,
    // which reads as the tab being dead. Clicking the ACTIVE tab closes the
    // overlay too — "show me the tab" is what the press means either way.
    // The find bar searches one terminal, so it goes with the tab.
    setHistPane(null);
    setPaneFind(null);
    setTab(t);
    setLastTab(title, t);
    if (t === "shell") setShellStarted(true);
    setTimeout(() => peekTerm(title, t === "shell" ? "shell" : "agent")?.doFit(), 0);
  };

  // React to programmatic tab switches (e.g. the commit dialog switching to
  // the shell to watch pre-commit hooks). The pane's own tab buttons go
  // through showTab, which already updates local state, so this only fires
  // when lastTab is changed from outside the pane.
  useEffect(() => {
    if (!lastTab) return;
    const t = paneTab(lastTab, gitHere, threadShown);
    if (t === tab) return;
    // Same rule as showTab: a switch done FOR the user (the commit dialog
    // jumping to the shell to watch pre-commit hooks) must be visible, so the
    // history overlay closes rather than covering the tab it switched to.
    setHistPane(null);
    setPaneFind(null);
    setTab(t);
    if (t === "shell") setShellStarted(true);
    setTimeout(() => peekTerm(title, t === "shell" ? "shell" : "agent")?.doFit(), 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastTab]);
  // A team run that ends (or a lead that hands it on) takes its tab with it:
  // the pane goes back to the agent rather than an empty body.
  useEffect(() => {
    if (tab === "thread" && !threadShown) setTab("agent");
  }, [tab, threadShown]);

  // Looking at the Thread is what "seen" means: on open, and again whenever a
  // new report lands while it is open, so the badge only ever counts reports
  // you have not had in front of you.
  useEffect(() => {
    if (tab === "thread") useUi.getState().setThreadLastSeen(title);
  }, [tab, title, newestReport]);

  // Header drag wiring (shared semantics with special panes). A drag that ends
  // OUTSIDE the window tears the session off into a window of its own
  // (grid/tearOff, lib/popout); inside, it is the reorder, unchanged.
  const paneRef = useRef<HTMLElement | null>(null);
  const tear = useRef<{
    track: ReturnType<typeof trackDrag>;
    grabX: number;
    size: { width: number; height: number };
  } | null>(null);
  const headDrag = embedded ? {} : {
    draggable: true,
    onDragStart: (ev: React.DragEvent) => {
      const t = ev.target as HTMLElement;
      if (t.closest("select, input, textarea")) {
        ev.preventDefault();
        return;
      }
      ev.dataTransfer.setData("text/plain", title);
      ev.dataTransfer.effectAllowed = "move";
      drag.start(title);
      tear.current = null;
      if (!missing && !inst.pending && popoutSupported() && paneRef.current) {
        const r = paneRef.current.getBoundingClientRect();
        const grabX = ev.clientX - r.left;
        const size = { width: r.width, height: r.height };
        // The "drop to pop out" edge (grid/TearOffEdge) shows while it lasts.
        const edge = { label: displayName, drop: (pt: { x: number; y: number }) => popOutSession(title, tearOffPlacement(pt, grabX, size)) };
        tear.current = { track: trackDrag(edge), grabX, size };
      }
    },
    onDragEnd: (ev: React.DragEvent) => {
      drag.end();
      const t = tear.current;
      tear.current = null;
      if (!t) return;
      const out = t.track.end({ dropEffect: ev.dataTransfer.dropEffect, screenX: ev.screenX, screenY: ev.screenY });
      if (out) popOutSession(title, tearOffPlacement(out, t.grabX, t.size));
    },
  };
  const paneDrag = embedded ? {} : {
    onDragOver: (ev: React.DragEvent) => {
      if (!drag.dragTitle) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = "move";
      if (title === drag.dragTitle) return;
      const rect = paneRef.current!.getBoundingClientRect();
      drag.hover(title, dropSideFor(rect, ev.clientX, ev.clientY) as DropSide);
    },
    onDrop: (ev: React.DragEvent) => {
      ev.preventDefault();
      drag.commit();
    },
  };

  // A picker whose ⏩ button has gone (the pane lost its workspace, is still
  // loading, or has no git) closes rather than waiting to reappear later.
  const ftGone = missing || loading || flightDrives(inst.flight) || !fastTrackStep(inst);
  useEffect(() => {
    if (ftMenu && ftGone) useUi.getState().setFastTrackMenu(null);
  }, [ftMenu, ftGone]);
  // Likewise the Workers… picker once its control has gone.
  const wkGone = missing || loading || !flockAvailable(inst, config);
  useEffect(() => {
    if (wkMenu && wkGone) closeWorkersMenu();
  }, [wkMenu, wkGone]);
  const me = useMe(); // before the early returns: hooks run every render
  // The calm first hour (lib/calm.ts) folds Queue and ⏩ from a header that
  // is still the default; a customized one is left as chosen (headerItems).
  const calm = useCalm();
  const paneHeader = useUi((s) => s.paneHeader);
  // Words while they fit, icons once they don't, in three steps (every tab
  // named · the tab you are on named · icons — lib/paneHeader fitStep):
  // measured on the header itself before paint, re-measured when it resizes
  // and when what it holds changes (its data-fit-key).
  const headRef = useRef<HTMLDivElement | null>(null);
  const [fit, setFit] = useState<FitSteps>(FIT_START);
  const fitRef = useRef(fit);
  fitRef.current = fit;
  const fitKey = useRef("");
  const measureFit = useCallback(() => {
    const el = headRef.current;
    if (!el) return;
    let cur = fitRef.current;
    // A render still on its way: the DOM isn't the state being judged yet.
    if (drawnFitLevel(el) !== fitLevelOf(cur)) return;
    const key = el.dataset.fitKey || "";
    if (key !== fitKey.current) {
      fitKey.current = key;
      cur = fitForget(cur);
    }
    const next = fitStep(cur, el.clientWidth, headNeed(el));
    const was = fitRef.current;
    if (next.some((x, i) => x.icons !== was[i].icons || x.textNeed !== was[i].textNeed)) {
      fitRef.current = next;
      setFit(next);
    }
  }, []);
  // Before paint, but only when what the header holds has changed: its fit
  // key, its words↔icons state or its text (a cost ticking up). Measuring
  // runs getComputedStyle over every header child, and this used to run on
  // every render of every pane. Resizes are the ResizeObserver's below.
  const measuredSig = useRef<string | null>(null);
  useLayoutEffect(() => {
    const el = headRef.current;
    if (!el) return;
    const sig = headMeasureSig(el);
    if (sig === measuredSig.current) return;
    measuredSig.current = sig;
    measureFit();
  });
  useEffect(() => {
    const el = headRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measureFit());
    ro.observe(el);
    return () => ro.disconnect();
  }, [missing, loading, measureFit]);
  const fitLevel = fitLevelOf(fit);
  const icons = fitLevel === 3;
  // An agent that isn't installed (the terminal says `claude: not found`) or
  // isn't signed in (it sits at its first-run questions): the pane says what
  // that means and where the fix is.
  const { data: setupStatus } = useSetup();
  const noAgent = agentBlocked(inst, setupStatus?.logins);

  if (missing) {
    return (
      <section
        ref={paneRef as React.RefObject<HTMLElement>}
        className={"pane missing-pane" + (focused ? " focused" : "") + (embedded ? " pane-embedded" : "")}
        data-title={title}
        {...paneDrag}
      >
        <div className="pane-head" {...headDrag}>
          {!embedded && (
            <span className="grip" title="Drag to move this window">
              <Icon name="grip" size={14} />
            </span>
          )}
          <span className="title" title={nameTip}>{titleText}</span>
          <span className="stagechip s-missing" title="Workspace directory no longer exists">
            missing workspace
          </span>
          <span className="state">workspace gone</span>
          {!embedded && (
            <div className="head-tail">
              <button
                className="act pane-close"
                type="button"
                aria-label="Hide window"
                title={HIDE_TITLE}
                onClick={(e) => {
                  e.stopPropagation();
                  useUi.getState().setHidden(title, true);
                }}
              >
                −
              </button>
            </div>
          )}
        </div>
        <div className="pane-body">
          <div className="missing-body">
            <p>Workspace directory no longer exists.</p>
            <p className="muted missing-path">{inst.folder || inst.path || ""}</p>
            <button
              type="button"
              className="btn btn-danger missing-cleanup"
              onClick={(e) => {
                e.stopPropagation();
                cleanupMissing(title);
              }}
            >
              Delete
            </button>
          </div>
        </div>
      </section>
    );
  }

  if (loading) {
    // Draggable while it boots. Provisioning is the LONGEST a window is ever in
    // one state — a cold clone runs for minutes — and it was the one state you
    // could not move or drop onto, so you had to wait it out before arranging your
    // grid. Nothing about the drag touches the session; it is pure layout.
    return (
      <section
        ref={paneRef as React.RefObject<HTMLElement>}
        className={"pane loading-pane" + (dragging ? " dragging" : "")}
        data-title={title}
        {...paneDrag}
      >
        <div className="pane-head" {...headDrag}>
          {!embedded && (
            <span className="grip" title="Drag to move this window">
              <Icon name="grip" size={14} />
            </span>
          )}
          <span className="title" title={nameTip}>{titleText}</span>
          <span className="branch">{inst.branch ? "(" + displayBranch(inst) + ")" : ""}</span>
          <span className="state">provisioning…</span>
          {!embedded && (
            <div className="head-tail">
              <button
                className="act pane-close"
                type="button"
                aria-label="Hide window"
                title={HIDE_TITLE}
                onClick={(e) => {
                  e.stopPropagation();
                  useUi.getState().setHidden(title, true);
                }}
              >
                −
              </button>
            </div>
          )}
        </div>
        <div className="pane-body">
          <div className="provisioning">
            <div className="spinner" />
            {/* Only a provisioned session clones anything; a plain worktree is
                a quick `git worktree add`, and saying "clones the base repo"
                there had people waiting for a download that never happens. */}
            {inst.provisioned ? (
              <>
                <p>Provisioning workspace…</p>
                <p className="muted">
                  The first provisioned run clones the base repo — this can take a while.
                </p>
              </>
            ) : inst.in_place ? (
              <p>Starting the session…</p>
            ) : (
              <p>Creating worktree{inst.branch ? " on " + inst.branch : ""}…</p>
            )}
          </div>
        </div>
      </section>
    );
  }

  // The tile's state, read exactly as the rail row reads it (./tileState):
  // the chip on the purpose line, the band's tone and the "!" marker.
  const ss = noAgent ? agentBlockedState(noAgent) : deriveSessionState(inst);
  const tile = tileState(inst, ss);
  const chip = tile.chip;
  // A shared-folder (peer) session runs sandboxed: nextStep/fastTrackStep
  // offer nothing for it, and its companion shell is refused (no tab).
  const sharedFolder = !!inst.peer_share;
  const ns = nextStep(inst);
  // While a flight drives the session (running, parked on you, paused) the
  // flight owns the ship ladder: no ⏩ toggle to fight it, no guided button —
  // its strip is the next step. Both come back once it halts or lands.
  const flying = flightDrives(inst.flight);
  const ft = flying ? null : fastTrackStep(inst);
  // Workers (the Workers… picker; "Workers ✓" while every prompt asks for
  // them): this machine's own sessions, never a guest's, a peer's, a shared
  // folder or another device's.
  const flockShown = flockAvailable(inst, config);
  const flockOn = !!inst.flock;
  // ↺ is the owner's: never on a peer's session.
  const rs = theirs ? null : resetStep(inst);
  const step = liveStep(inst);
  const q = inst.queue;
  const pending = q?.pending || 0;
  const limitedMs = q?.limited_until ? q.limited_until * 1000 - Date.now() : 0;
  const holding = limitedMs > 0;
  const budget = inst.budget;
  const ds = inst.workspace_missing ? null : inst.diff_stat;
  const hasDiffStat = !!(ds && ((ds.files || 0) + (ds.additions || 0) + (ds.deletions || 0) > 0));
  // The memory chip (lib/sessionMemory): only with a reading. Its colour
  // weighs it against THIS machine's RAM and its sessions, so a peer's or
  // another device's session is judged by the absolute floors alone.
  const mem = memoryReading(inst.memory);
  const memLocal = !theirs && !inst.device;
  const memTone: MemoryTone = mem
    ? memoryTone(
        mem.mb,
        memLocal ? (sysMem?.total || 0) / 1048576 : 0,
        memLocal ? sysMem?.level : undefined,
        memLocal ? family.memRank : -1,
      )
    : "";
  // The guided button only wears the accent when pressing it is the thing to
  // do now: not while the agent is busy (working, asking, at its limit).
  // Quiet, it is still the same button, outlined. Hint and blocked steps keep
  // their own look. (A "Commit…" with nothing to commit isn't drawn at all —
  // shownStep below.)
  const act = effectiveActivity(inst);
  const quiet =
    !!ns && !ns.hint && !ns.disabled && (act === "working" || act === "clarify" || act === "limit");

  // What the header draws, in order: the person's choice (Customize → Pane
  // header, lib/paneHeader), less what this session can't have — Terminal
  // for a shared folder (its shell would run outside the sandbox), Diff and
  // Map without git, Thread without workers — plus the tab you are ON, shown
  // or not. The calm first hour folds Queue, Map and ⏩ from a default
  // header, except a Queue with something in it, a Map with changes or zone
  // state, or a fast-track someone set: those are state, not options.
  const queueBusy = pending > 0 || holding;
  // The Map arrives by itself when a situation calls for it (lib/mapSituation:
  // merge trouble, a rule hit, a plan waiting) and leaves when it is over.
  // Arriving only ADDS the tab — it never switches this pane's tab or moves
  // focus; a click on it opens the Map framed on what matters.
  const arrived = mapSituation({
    git: gitHere,
    redzone: inst.redzone,
    merge_state: inst.merge_state,
    shared_branch: inst.shared_branch,
    behind: inst.behind,
    seenAt: mapSeen,
    dismissed: mapDismissed,
  });
  const headerAll = headerItems(paneHeader, {
    active: tab,
    sharedFolder,
    git: gitHere,
    thread: threadShown,
    calm,
    queueBusy,
    mapArrived: !!arrived,
    flight: true,
    ftBusy: !!ft && (ft.lane !== "leave" || ft.halted || ft.active || !!ftMenu),
  });
  // One tab row per grid (UX unity, pass 1): a default header shows Queue,
  // Map and Route only for a session that HAS a queue, a map with something
  // on it or a route — otherwise they are in ⋯ ("Queue prompt…", "Map",
  // "Add a stop…"), and the tab you are on always stays. A header the person
  // customized keeps their choice.
  const tabHasState = (id: PaneTabId) =>
    id === "queue" ? queueBusy : id === "map" ? !!arrived : id === "flight" ? !!inst.flight : true;
  const items =
    paneHeader === null
      ? { ...headerAll, tabs: headerAll.tabs.filter((id) => id === tab || tabHasState(id)) }
      : headerAll;
  const shows = (id: PaneButtonId) => items.buttons.includes(id);
  const ftShown = !!ft && shows("fasttrack");
  // The ⋯ menu: the session's one menu (lib/sessionMenu), less the tabs this
  // header already shows, plus what only a pane has — and everything the
  // header leaves out (History, the next step) is in it.
  const menuCtx = actionCtx(title, { inst, caps });
  const visibleTabs: string[] = items.tabs;
  // The terminal whose history the copy button takes: the tab you are on, and
  // only a terminal tab (Diff, Map, Queue and Thread have no scrollback).
  const termTab: "agent" | "shell" | null = tab === "agent" || tab === "shell" ? tab : null;
  const copyHistory = () => {
    if (termTab) void copyPaneHistory(title, termTab);
  };
  // "Commit…" only once there is something to commit; until then the header
  // has no lead button (the agent's state chip says what it is doing).
  // A flight drives this session: its strip (above the terminal) is the next
  // step while it is in the air, and the guided button comes back after.
  const shownStep = flying || (ns && ns.label === "Commit…" && !hasUncommitted(inst)) ? null : ns;
  const openHistory = () => setHistPane({ kind: tab === "shell" ? "shell" : "agent", dragSel: null });
  // SHIP carries Verify's verdict beside Open PR, and asks first on a
  // failed checklist (lib/stage.ts withVerifyVerdict).
  // Verify (the session's own agent checking its work) sits beside it, and
  // Run PR review (the team's review route on its PR) after that.
  const menu = () =>
    withPrReviewItem(
      withVerifyItem(
        withVerifyVerdict(
          sessionMenu(inst, menuCtx, {
            visibleTabs,
            onHistory: shows("history") ? undefined : openHistory,
            onCopyHistory: termTab ? copyHistory : undefined,
            onNextStep: shows("next") ? undefined : shownStep ?? undefined,
          }),
          inst,
        ),
        inst,
      ),
      inst,
    );
  // The read-outs the header leaves out (the cost chip, the diff-stat), at
  // the top of ⋯ so they are still one click away.
  const menuSummary = paneMenuReadout(inst, {
    cost: !shows("cost"),
    diff: !shows("diffstat") && !!hasDiffStat,
    mem: !shows("memory") ? mem : null,
  });
  // No Pause button: pausing lives in the palette, the CLI and the API. A
  // session that IS paused (from there, or by an older build) shows ▶ Resume
  // here, next to ⋯, so the way back is never a menu away.
  const canResume = sessionAction("resume").enabled(menuCtx);
  // What makes the header's width change: the words↔icons fit re-measures
  // when this does (the cost ticking up doesn't count here — a text change
  // re-measures on its own, headMeasureSig).
  const fitKeyNow = [
    notesUnsent,
    items.tabs.join(","),
    items.buttons.join(","),
    mem ? 1 : 0,
    displayName,
    shownStep?.label ?? "",
    ft?.label ?? "",
    pending,
    holding ? 1 : 0,
    badge.count,
    mapBadge?.label ?? "",
    canResume ? 1 : 0,
    deviceName,
    inst.general ? 1 : 0,
  ].join("|");

  // Each tab with a Ctrl+K chord names it, under the user's rebinding.
  const chordTip = (letter: string) => " (" + chordLabel(letter) + ")";
  const tabEls: Record<PaneTabId, ReactNode> = {
    agent: (
      <button
        key="agent"
        data-tab="agent"
        role="tab"
        aria-selected={tab === "agent"}
        className={tab === "agent" ? "active" : ""}
        title="Agent — the session's agent CLI"
        onClick={(e) => { e.stopPropagation(); showTab("agent"); }}
      >
        <Icon name={TAB_ICON.agent} size={14} className="tab-icon" />
        <span className="tab-label">Agent</span>
      </button>
    ),
    shell: (
      <button
        key="shell"
        data-tab="shell"
        role="tab"
        aria-selected={tab === "shell"}
        className={tab === "shell" ? "active" : ""}
        title="Terminal — a shell in this session's folder"
        onClick={(e) => { e.stopPropagation(); showTab("shell"); }}
      >
        <Icon name={TAB_ICON.shell} size={14} className="tab-icon" />
        <span className="tab-label">Terminal</span>
      </button>
    ),
    diff: (
      <button
        key="diff"
        data-tab="diff"
        role="tab"
        aria-selected={tab === "diff"}
        className={tab === "diff" ? "active" : ""}
        title={"Diff — what this session changed" + chordTip("g")}
        aria-label={notesUnsent ? `Diff, ${notesUnsent} unsent review note${notesUnsent === 1 ? "" : "s"}` : undefined}
        onClick={(e) => { e.stopPropagation(); showTab("diff"); }}
      >
        <Icon name={TAB_ICON.diff} size={14} className="tab-icon" />
        <span className="tab-label">Diff</span>
        {notesUnsent > 0 && (
          <span
            className="queue-tab-badge diff-notes-badge"
            aria-hidden="true"
            title={`${notesUnsent} review note${notesUnsent === 1 ? "" : "s"} on the diff, not sent yet`}
          >
            {notesUnsent > 99 ? "99+" : String(notesUnsent)}
          </span>
        )}
      </button>
    ),
    map: (
      <span key="map" className={"map-tab-wrap" + (arrived ? " map-arrived" : "")}>
        <button
          data-tab="map"
          role="tab"
          aria-selected={tab === "map"}
          className={"map-tab" + (tab === "map" ? " active" : "") + (arrived ? " arrived" : "")}
          data-situation={arrived ? arrived.kind : undefined}
          title={
            arrived
              ? arrivedTitle(arrived) + chordTip("m")
              : "Code map — a picture of the code: where each agent is working, what could break, which folders an agent may touch" +
                chordTip("m") +
                (mapBadge ? "\n" + mapBadge.title : "")
          }
          aria-label={arrived ? "Map, " + arrived.why : mapBadge ? "Map, " + mapBadge.title : undefined}
          onClick={(e) => {
            e.stopPropagation();
            // Arrived: the click opens it framed on what it came for.
            if (arrived && tab !== "map") useUi.getState().openMap(title, arrived.focus);
            else showTab("map");
          }}
        >
          <Icon name={TAB_ICON.map} size={14} className="tab-icon" />
          <span className="tab-label">Map</span>
          {arrived ? (
            <span className="map-arrived-dot" aria-hidden="true" />
          ) : (
            mapBadge && (
              <span className={"queue-tab-badge map-badge " + mapBadge.cls} aria-hidden="true">
                {mapBadge.label}
              </span>
            )
          )}
        </button>
        {arrived && tab !== "map" && (
          <button
            type="button"
            className="map-arrived-x"
            title="Hide the Map — it won't come back for this"
            aria-label="Hide the Map for this"
            onClick={(e) => {
              e.stopPropagation();
              dismissMapSituation(title, arrived.key);
            }}
          >
            ×
          </button>
        )}
      </span>
    ),
    queue: (
      <button
        key="queue"
        data-tab="queue"
        role="tab"
        aria-selected={tab === "queue"}
        className={
          "queue-tab" +
          (tab === "queue" ? " active" : "") +
          (pending > 0 && q?.enabled === false ? " q-paused" : "") +
          (q?.loop ? " q-loop" : "") +
          (holding ? " q-limited" : "")
        }
        title={
          (holding
            ? q?.wait_for_limit !== false
              ? `Usage limit reached · auto-resumes in ${queueRelTime(limitedMs)} (${pending} queued)`
              : `Usage limit reached · queue stopped (${pending} queued)`
            : "Send a message now or queue prompts to auto-run — keeps the session going across usage limits" + chordTip("q"))
        }
        onClick={(e) => { e.stopPropagation(); showTab("queue"); }}
      >
        <Icon name={TAB_ICON.queue} size={14} className="tab-icon" />
        <span className="tab-label">Queue</span>
        {(pending > 0 || holding) && (
          <span className="queue-tab-badge">
            {holding ? <Icon name="st-waiting" size={12} label="Holding" /> : pending > 99 ? "99+" : String(pending)}
          </span>
        )}
      </button>
    ),
    flight: (
      <button
        key="flight"
        data-tab="flight"
        role="tab"
        aria-selected={tab === "flight"}
        className={"flight-tab" + (tab === "flight" ? " active" : "")}
        title={
          "Route — this session's live diagram: its workers, its route and how far it goes, and + to add a stop" +
          (flightNeeds ? "\n" + (inst.flight?.state === "halted" ? "The route halted — it needs you" : "The route needs you") : "")
        }
        onClick={(e) => { e.stopPropagation(); showTab("flight"); }}
      >
        <Icon name={TAB_ICON.flight} size={14} className="tab-icon" />
        <span className="tab-label">Route</span>
      </button>
    ),
    thread: (
      <button
        key="thread"
        data-tab="thread"
        role="tab"
        aria-selected={tab === "thread"}
        className={"thread-tab" + (tab === "thread" ? " active" : "")}
        title={
          TEAM_RUN_LABEL + " — the team run this session leads: its plan and merge order to approve, its workers, what they reported; write to any of them as you" + chordTip("t") +
          (badge.needs ? `\n${badge.needs} need${badge.needs === 1 ? "s" : ""} you` : "") +
          (badge.fresh ? `\n${badge.fresh} new report${badge.fresh === 1 ? "" : "s"}` : "")
        }
        onClick={(e) => { e.stopPropagation(); showTab("thread"); }}
      >
        <Icon name={TAB_ICON.thread} size={14} className="tab-icon" />
        <span className="tab-label">{TEAM_RUN_LABEL}</span>
        {badge.count > 0 && (
          <span className={"queue-tab-badge thread-badge" + (badge.needs ? " needs" : "")}>
            {badge.count > 99 ? "99+" : String(badge.count)}
          </span>
        )}
      </button>
    ),
  };

  const buttonEls: Record<PaneButtonId, ReactNode> = {
    next: shownStep ? (
      <button
        key="next"
        className={
          "nextstep" +
          (shownStep.hint ? " nextstep-hint" : "") +
          (shownStep.disabled ? " nextstep-blocked" : "") +
          (quiet ? " nextstep-quiet" : "")
        }
        type="button"
        disabled={!!shownStep.disabled}
        title={shownStep.title || "The next step for this session: " + shownStep.label.replace(/…$/, "")}
        onClick={(ev) => {
          ev.stopPropagation();
          if (!shownStep.disabled) shownStep.run();
        }}
      >
        {shownStep.label}
        {shownStep.external && (
          <>
            {" "}
            <Icon name="external" size={12} />
          </>
        )}
      </button>
    ) : null,
    fasttrack: ft ? (
      // THE per-session fast-track control: it names the target and opens
      // the picker. A control, not a status chip.
      <button
        key="fasttrack"
        ref={setFtEl}
        className={
          "nextstep nextstep-fast" +
          (ft.active ? " is-on" : "") +
          (ft.halted ? " nextstep-fast-halted" : "") +
          (ft.lane !== "leave" ? " is-set" : "") +
          (ftMenu ? " open" : "")
        }
        type="button"
        aria-haspopup="menu"
        aria-expanded={!!ftMenu}
        aria-label={
          "Goes as far as: " +
          (ft.lane === "leave" ? "Agent only" : ft.label) +
          (ft.halted ? ", halted" : "") +
          (ft.askFirst ? ", asks first" : "")
        }
        title={ft.title}
        data-ft-lane={ft.lane}
        onClick={(ev) => {
          ev.stopPropagation();
          useUi.getState().setFastTrackMenu(ftMenu ? null : { title });
        }}
      >
        {/* Off: the glyph and what it is, "Goes as far as…", while the
            header has room; just the glyph once it is icons. The bare glyph
            was found by 3 of 20 simulated people asked to make a session
            commit and push by itself, the words by 19 (workspace sweep,
            2026-12-14). The aria-label says "Goes as far as: Agent only". */}
        {ft.lane === "leave" && !ft.halted ? (
          <>
            <Icon name="route" size={14} />
            <span className="ft-word"> Goes as far as…</span>
          </>
        ) : (
          <>
            <Icon name="route" size={14} /> {ft.label}
            {ft.halted && <Icon name="st-failed" size={12} />}
          </>
        )}
        {ft.askFirst && (
          <span className="ft-ask" aria-hidden="true">
            ?
          </span>
        )}
      </button>
    ) : null,
    history: (
      <button
        key="history"
        className="act pane-hist"
        type="button"
        aria-label="Browse the full history"
        title="Browse the full history — scroll & select like a page (or drag a selection past the top of the terminal)"
        onClick={(e) => {
          e.stopPropagation();
          openHistory();
        }}
      >
        <svg
          className="btn-icon"
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M12 8v4l2 2" />
          <path d="M3.05 11a9 9 0 1 1 .5 4" />
          <path d="M3 22v-6h6" />
        </svg>
        <span className="btn-label" aria-hidden="true">History</span>
      </button>
    ),
    // The active terminal's whole history to the clipboard, one click.
    // Disabled, not hidden, on Diff / Map / Queue / Thread, so the row never
    // shifts as you change tabs.
    copy: (
      <button
        key="copy"
        className="act copy-history"
        type="button"
        disabled={!termTab}
        aria-label="Copy this pane's whole history"
        title={
          termTab
            ? `Copy this pane's whole history — the ${termTab === "shell" ? "Terminal" : "Agent"} tab's full scrollback`
            : "Copy this pane's whole history — open the Agent or Terminal tab first"
        }
        onClick={(e) => {
          e.stopPropagation();
          copyHistory();
        }}
      >
        <svg
          className="btn-icon"
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />
          <rect x="8" y="2" width="8" height="4" rx="1" />
        </svg>
      </button>
    ),
    cost: <SessionUsageChip key="cost" inst={inst} />,
    diffstat: hasDiffStat ? <CtxLine key="diffstat" inst={inst} /> : null,
    memory: mem ? (
      <span key="memory" className={"ctxline mem-chip" + (memTone ? " mem-" + memTone : "")} title={memoryTip(mem)}>
        {fmtMb(mem.mb)}
      </span>
    ) : null,
    // A Sky card isn't a grid slot: nothing to hide it from.
    hide: embedded ? null : (
      <button
        key="hide"
        className="act pane-close"
        type="button"
        aria-label="Hide window"
        title={HIDE_TITLE}
        onClick={(e) => {
          e.stopPropagation();
          useUi.getState().setHidden(title, true);
        }}
      >
        −
      </button>
    ),
  };

  return (
    <section
      ref={paneRef as React.RefObject<HTMLElement>}
      className={
        "pane" +
        (focused ? " focused" : "") +
        (dragging ? " dragging" : "") +
        (embedded ? " pane-embedded" : "") +
        (tile.tone ? " tile-" + tile.tone : "")
      }
      data-title={title}
      // In a Sky card a press makes it the session the keyboard is in, without
      // rearranging the grid behind the sky (selectSession's MRU/unhide).
      onMouseDown={() => (embedded ? useUi.getState().setFocused(title) : selectSession(title, { noKeyboard: true }))}
      {...paneDrag}
    >
      <div
        ref={headRef}
        className={"pane-head pane-head-fit" + FIT_CLASS[fitLevel]}
        data-fit-key={fitKeyNow}
        {...headDrag}
      >
        {!embedded && (
            <span className="grip" title="Drag to move this window">
              <Icon name="grip" size={14} />
            </span>
          )}
        <span className="title" title={nameTip}>
          {titleText}
        </span>
        {/* The one needs-you marker, the same on every tile that waits on
            you (a question, a permission, your step, a pause, a halt). Kept
            beside the amber band on purpose: a simulated test of dropping
            it where the band shows lost 0–9 with non-programmers (the quick
            cue, and one that isn't colour alone). Workspace sweep, pass 2. */}
        {tile.needsYou && (
          <span
            className="tile-needs-mark"
            role="img"
            aria-label={"Needs you: " + chip.label}
            title={"Needs you: " + chip.title}
          >
            !
          </span>
        )}
        {deviceName && (
          <span className="title-device" title={"Runs on " + deviceName}>
            {deviceName}
          </span>
        )}
        {inst.general && (
          // No repo, no branch: what the row is, said once (Move to repo… in
          // its ⋯ menu gives it one).
          <span className="title-general" title="General — no repo; it works in a folder of its own. More → Move to repo… gives it one">
            General
          </span>
        )}
        {(inst.behind || 0) > 0 && (
          // Not a .stagechip: those render 0x0 inside a pane head.
          <span className="pane-behind" title={`${inst.behind} commit(s) on the remote branch that this session doesn't have — Push offers to rebase`}>
            ↓{inst.behind} behind
          </span>
        )}
        <div className="tabs" data-tour="pane-tabs" role="tablist" aria-label="Session views" onKeyDown={tabArrowKey}>
          {items.tabs.map((id) => tabEls[id])}
        </div>
        {/* Free room sits here, so the buttons and ⋯ hold the right edge. */}
        <span className="head-spacer" aria-hidden="true" />
        <div className="actions">
          {step && (
            <span
              className={"stepnow is-" + step.tone + (step.href ? " is-link" : "")}
              title={step.title}
              onClick={
                step.href
                  ? (ev) => {
                      ev.stopPropagation();
                      window.open(step.href!, "_blank");
                    }
                  : undefined
              }
            >
              <span className="stepnow-dot" aria-hidden="true" />
              <span className="stepnow-text">{step.label}</span>
            </span>
          )}
          {rs && (
            <button
              className="nextstep nextstep-reset"
              type="button"
              title={rs.title}
              aria-label="Back to idle"
              onClick={(ev) => {
                ev.stopPropagation();
                rs.run();
              }}
            >
              {rs.label}
            </button>
          )}
          {/* Verify's verdict, next to Open PR; opens its checklist. */}
          <VerdictChip inst={inst} where="pane" />
          {/* A shared session: the joint check's verdict, when its link has one. */}
          {inst.peer_share && (
            <JointVerdictChip linkId={inst.peer_with?.link_id} peerName={inst.peer_with?.name} where="pane" />
          )}
          <AccountChip inst={inst} />
          {/* The keyboard is one person's at a time (lib/presence): "Driving"
              / "Watching — take control", only once someone else is here. */}
          <DriveButton inst={inst} me={me} />
          {/* Workers (lib/workersRequest): opens the Workers… picker — let
              the agent split this now, ask once, on every prompt ("Workers" with a
              check while that is on). A CONTROL like ⏩, never a .stagechip (those
              are hidden in a pane head). */}
          {flockShown && (
            <button
              key="flock"
              ref={setWkEl}
              className={"nextstep nextstep-flock" + (flockOn ? " is-on" : "") + (wkMenu ? " open" : "")}
              type="button"
              aria-haspopup="menu"
              aria-expanded={wkMenu}
              aria-label={"Workers" + (flockOn ? " — on every prompt" : "")}
              title={flockTooltip(flockOn, [
                shortcutLabels("flock")[0] || FLOCK_KEYS,
                shortcutLabels("workers")[0] || ASK_WORKERS_KEYS,
              ])}
              onClick={(ev) => {
                ev.stopPropagation();
                openWorkersMenu(title, true);
              }}
            >
              <span className="flock-bird" aria-hidden="true" />
              <span className="wk-word">{flockChipLabel(flockOn)}</span>
              {flockOn && <Icon name="check" size={12} label="on every prompt" />}
            </button>
          )}
          {/* The person's buttons, in their order (Customize → Pane header). */}
          {items.buttons.map((id) => buttonEls[id])}
        </div>
        <span className={"state" + (wsState !== "connected" ? " state-bad" : "")}>{wsState === "held" ? "offline" : wsState}</span>
        {/* Pinned right even when the header scrolls: ▶ Resume and ⋯ — always
            the last thing in the row — stay reachable without scrolling. */}
        <div className="head-tail">
        {canResume && (
          <button
            className="act pane-resume"
            type="button"
            aria-label="Resume session"
            title="Resume — starts the agent again in the same worktree"
            onClick={(e) => {
              e.stopPropagation();
              sessionAction("resume").run(title);
            }}
          >
            {/* Glyph only where the header is short of room. */}
            <Icon name="play" size={12} />
            {icons ? null : " Resume"}
          </button>
        )}
        {/* The New tour's last step points here (and at the tabs). */}
        <span className="pane-menu-hook" data-tour="pane-menu">
        <PaneMoreMenu btnRef={ft && !ftShown ? setFtEl : undefined}>
          {(close) => (
            <>
              {menuSummary.length > 0 && (
                <dl className="pane-more-summary" role="note" aria-label="This session">
                  {menuSummary.map((r) => (
                    <div key={r.label} className="pms-row">
                      <dt title={r.tip}>{r.label}</dt>
                      <dd title={r.tip}>{r.value}</dd>
                    </div>
                  ))}
                </dl>
              )}
              <SessionMenu
                model={menu()}
                onDone={close}
                onInUse={(t) => errorPop("Can't delete " + displayName, folderInUseText(t))}
              />
            </>
          )}
        </PaneMoreMenu>
        </span>
        </div>
      </div>
      {/* The header's second line: the state chip the rail shows, then what
          the session is doing in one plain sentence — its `purpose`, else
          its latest prompt (or the task it was made with). The ❯ drops the
          whole latest prompt over the pane. Tinted as the tile's attention
          band when it needs you (amber) or is halted / offline (red). */}
      <div
        className={"pane-purpose" + (tile.tone ? " tone-" + tile.tone : "") + (promptOpen ? " is-open" : "")}
        data-no-drag
      >
        {promptBody ? (
          <button
            type="button"
            className="pane-purpose-mark"
            aria-expanded={promptOpen}
            aria-label={promptOpen ? "Hide the latest prompt" : "Show the latest prompt"}
            title={promptOpen ? "Hide the latest prompt" : "Show the latest prompt"}
            onClick={(e) => {
              e.stopPropagation();
              setPromptOpen((v) => !v);
            }}
          >
            ❯
          </button>
        ) : null}
        <span
          className={"stagechip " + chip.cls}
          title={inst.pr_url ? "Open PR\n" + chip.title : chip.title}
          style={inst.pr_url ? { cursor: "pointer" } : undefined}
          onClick={
            inst.pr_url
              ? (ev) => {
                  ev.stopPropagation();
                  window.open(inst.pr_url!, "_blank");
                }
              : undefined
          }
        >
          {chip.label}
        </span>
        {purposeText ? (
          <span className="pane-purpose-text" title={purposeTip}>
            {purposeText}
          </span>
        ) : null}
        {promptOpen && promptBody ? <div className="pane-purpose-body">{promptBody}</div> : null}
      </div>
      <AgentBlockedBanner block={noAgent} title={title} />
      {/* Its own row, not in .pane-head (which hides chips): the flight's
          bird · chain · ●●●○○ · stop (elapsed), with Done / Skip on a Wait
          for me stop; the line itself opens the Chain tab. */}
      {inst.flight && <PaneFlightStrip inst={inst} />}
      {/* Verify: the agent checking its own work, and — when a person's
          steps are left — those steps with Confirm verified. Drawn on a
          never-verified session too (it returns null until "Verify" opens
          its start form). */}
      <PaneVerifyStrip inst={inst} />
      {/* Moved here from another device and held for its sender: what it
          waits for, and Cancel move (lib/placement arrivingLine). */}
      <PaneArrivingStrip inst={inst} />
      {/* The PR's checks, one line (only while a PR is open): Fix checks,
          Resolve comments, Watch, and the rows with each failed job's log end. */}
      <PaneChecksStrip inst={inst} />
      {strip && (
        <div
          className={"peer-strip" + (strip.offline ? " off" : "") + (theirs ? " theirs" : " here")}
          role="note"
        >
          {strip.text}
        </div>
      )}
      {/* The repository's setup/check commands waiting for your approval
          (core.setup_trust): the session says so here, with the text. */}
      {!missing && <SetupApproval inst={inst} />}
      <div className="pane-body" ref={bodyRef}>
        {paused ? (
          <PausedBody key="paused" title={title} hidden={tab !== "agent"} />
        ) : heldOff ? (
          <HeldBody
            key="held"
            title={title}
            reason={inst.held_reason}
            hidden={tab !== "agent"}
            onStarted={() => {
              // The hold is released: the agent-term div mounts again and
              // adopt() builds a fresh terminal (getTerm drops the refused one).
              setStarted(true);
              setBooted(false);
              setWsState("connecting");
            }}
          />
        ) : (
        <div
          key="agent-term"
          className={"pane-term agent-term" + (tab !== "agent" ? " hidden" : "")}
          ref={adopt("agent")}
        >
          {/* Pinned prompt, while the TUI is scrolled back: the prompt of
              the section you are reading (the ghost), mirrored over the TUI's
              own pinned row. At live the header's purpose line says what the
              session is doing, so there is no pin. One line by default;
              clicking the arrow — and only the arrow, no hover — drops the
              whole prompt OVER the terminal, capped at a few lines with its own
              scrollbar. Over, not in flow: expanding must not shove the output
              you are reading. Rendered before the terminal container adopt()
              appends, so it sits above the terminal in the flex column. */}
          {ghost ? (
            <div className={"prompt-pin" + (pinOpen ? " pin-open" : "")}>
              <button
                type="button"
                className="prompt-pin-mark"
                aria-expanded={pinOpen}
                // The ❯ is the visible mark; without a label it is also the
                // name a screen reader reads.
                aria-label={pinOpen ? "Collapse the prompt to one line" : "Show the whole prompt"}
                title={pinOpen ? "Collapse to one line" : "Show the whole prompt"}
                onClick={(e) => {
                  e.stopPropagation();
                  setPinOpen((v) => !v);
                }}
              >
                ❯
              </button>
              {/* The one-line summary is always RENDERED, even when open — it
                  is what holds the bar at exactly one line, so expanding never
                  resizes the terminal. Open, the body is drawn OVER the bar and
                  Pane.css hides this copy with visibility while it keeps
                  occupying that line — so there is no duplicated first line and
                  no blank row, and the terminal still never moves. */}
              <span className="prompt-pin-text">{pinLine}</span>
              {pinOpen ? <div className="prompt-pin-body">{pinBody}</div> : null}
              {/* While the TUI's own pinned row is being mirrored above, hide
                  the duplicate: a strip of terminal background over the top
                  row (desktop only by construction — mobile has no bar). */}
              <div className="ghost-row-mask" aria-hidden="true" />
            </div>
          ) : null}
          <TermCover title={title} kind="agent" state={wsState} booted={booted} wait={inst.waiting_for_memory} />
        </div>
        )}
        {shellStarted ? (
          <div className={"pane-term shell-term" + (tab !== "shell" ? " hidden" : "")} ref={adopt("shell")}>
            <TermCover title={title} kind="shell" state={shellState} booted={shellBooted} wait={inst.waiting_for_memory} />
          </div>
        ) : (
          <div className={"pane-term shell-term" + (tab !== "shell" ? " hidden" : "")} />
        )}
        {gitHere && (
          <div className={"pane-diff" + (tab !== "diff" ? " hidden" : "")}>
            <DiffTab title={title} active={tab === "diff"} stamp={diffStamp} />
          </div>
        )}
        {gitHere && (
          <div className={"pane-map" + (tab !== "map" ? " hidden" : "")}>
            <CodeMapTab title={title} active={tab === "map"} />
          </div>
        )}
        <div className={"pane-queue" + (tab !== "queue" ? " hidden" : "")}>
          <QueueTab title={title} active={tab === "queue"} />
        </div>
        {tab === "flight" && (
          <div className="pane-flight">
            <SessionFlight inst={inst} />
          </div>
        )}
        {threadShown && (
          <div className={"pane-thread" + (tab !== "thread" ? " hidden" : "")}>
            <ThreadTab title={title} active={tab === "thread"} />
          </div>
        )}
        {paneFind && (
          <PaneFindBar
            title={title}
            pane={paneFind.kind}
            mode={paneFind.mode}
            initialQuery={paneFind.query}
            onClose={() => {
              const kind = paneFind.kind;
              setPaneFind(null);
              setTimeout(() => focusTerm(title, kind), 0);
            }}
          />
        )}
        {histPane && (
          <HistoryOverlay
            title={title}
            pane={histPane.kind}
            dragSelection={histPane.dragSel}
            dragEdge={histPane.edge ?? "top"}
            dragCtx={histPane.ctx ?? null}
            dragGhost={histPane.ghostSel ?? null}
            initialPos={histPane.pos ?? "bottom"}
            initialFind={histPane.find}
            onClose={() => {
              const kind = histPane.kind;
              setHistPane(null);
              // Hand the keyboard straight back to the terminal the overlay
              // covered — closing should feel like returning, not leaving.
              selectSession(title, { noKeyboard: true });
              setTimeout(() => focusTerm(title, kind), 0);
            }}
          />
        )}
        {reduceMotion && chip.cls.split(" ").includes("s-running") && tab === "agent" && (
          <RunningCover paneRef={paneRef} />
        )}
        {budget?.locked && <BudgetLock title={title} budget={budget} />}
      </div>
      {ftMenu && ft && ftEl && (
        <FastTrackMenu
          title={title}
          anchor={ftEl}
          onClose={(refocus) => {
            const ui = useUi.getState();
            if (ui.fastTrackMenu?.title === title) ui.setFastTrackMenu(null);
            // Esc hands the keyboard back to the terminal the picker took it
            // from. Nothing else does: an outside click has put it wherever
            // the user clicked.
            if (refocus) setTimeout(() => focusTerm(title), 0);
          }}
        />
      )}
      {wkMenu && flockShown && wkEl && (
        <WorkersMenu
          title={title}
          anchor={wkEl}
          keys={[
            shortcutLabels("workers")[0] || ASK_WORKERS_KEYS,
            shortcutLabels("flock")[0] || FLOCK_KEYS,
          ]}
          onClose={(refocus) => {
            closeWorkersMenu();
            if (refocus) setTimeout(() => focusTerm(title), 0);
          }}
        />
      )}
    </section>
  );
}

/** Memoized: the grid hands each pane the same row object while that row is
 * unchanged (the instances query keeps identity), the same drag context and
 * the same flag, so a store write or a poll that does not touch this session
 * no longer re-renders every pane. Everything else a pane shows it subscribes
 * to itself (useUi field selectors, usePaneFamily, its tab queries). */
export const Pane = memo(PaneImpl);

/** Each fit step's class on the header (lib/paneHeader fitStep): every
 * word · Workers and the memory number give way · the tab you're on and
 * Diff named, ⏩ as its glyph · icons only. */
const FIT_CLASS = [" head-words", " head-lean", " head-tight", " head-icons"] as const;

/** The step a header is drawn at now, read off its class. */
function drawnFitLevel(head: { classList: { contains(c: string): boolean } }): number {
  const i = FIT_CLASS.findIndex((c) => head.classList.contains(c.trim()));
  return i < 0 ? 1 : i;
}

/** What decides whether the header needs measuring again: its data-fit-key,
 * whether it is drawn as icons, how many children it has and its text. Cheap
 * to read (no layout); equal signatures mean the last measurement holds. */
export function headMeasureSig(head: {
  dataset: { fitKey?: string };
  classList: { contains(c: string): boolean };
  childElementCount: number;
  textContent: string | null;
}): string {
  return [
    head.dataset.fitKey || "",
    head.classList.contains("head-icons")
      ? "i"
      : head.classList.contains("head-words")
        ? "W"
        : head.classList.contains("head-tight")
          ? "t"
          : head.classList.contains("head-lean")
            ? "l"
            : "w",
    head.childElementCount,
    head.textContent || "",
  ].join("\u0001");
}

/** The width a pane header's items take as they are drawn now, with the
 * session's name at its reserved room (TITLE_ROOM_PX, or its own width when
 * shorter): every in-flow child's box and margins, the gaps between them and
 * the header's padding. The spacer is free room, so it counts as nothing but
 * its gaps; children that aren't drawn (display: none) count as nothing at
 * all. Read before paint by the words↔icons fit (fitStep). */
function headNeed(head: HTMLElement): number {
  const cs = getComputedStyle(head);
  const px = (v: string) => parseFloat(v) || 0;
  let need = px(cs.paddingLeft) + px(cs.paddingRight);
  let drawn = 0;
  for (const el of Array.from(head.children) as HTMLElement[]) {
    if (!el.getClientRects().length) continue;
    const ecs = getComputedStyle(el);
    if (ecs.position === "absolute" || ecs.position === "fixed") continue;
    drawn++;
    if (el.classList.contains("head-spacer")) continue;
    need += px(ecs.marginLeft) + px(ecs.marginRight);
    // The name at its reserved room — but never less than the box it can't
    // shrink below (a narrow head's min-width keeps a short name's box wider
    // than its text). Counting the text alone let the words stay with the
    // row already overflowing, and the tab row was squeezed until a word
    // was cut ("Rout").
    if (el.classList.contains("title"))
      need += Math.max(px(ecs.minWidth), Math.min(textWidth(el.textContent || "", ecs.font) + 2, TITLE_ROOM_PX));
    else need += el.getBoundingClientRect().width;
  }
  return need + px(cs.columnGap) * Math.max(0, drawn - 1);
}

let measureCtx: CanvasRenderingContext2D | null | undefined;
/** A string's natural width in a font — the name's, which its own box can't
 * say once it has been squeezed. */
function textWidth(text: string, font: string): number {
  if (measureCtx === undefined) measureCtx = document.createElement("canvas").getContext("2d");
  if (!measureCtx) return text.length * 7;
  measureCtx.font = font;
  return measureCtx.measureText(text).width;
}

/** What a pane draws over one of its terminals (lib/terminals termCover):
 * "Loading session…" before the first bytes; a "Reconnecting…" line over the
 * old screen while the socket is down; after UNREACHABLE_MS down, "Can't reach
 * the session — retrying" with Retry; an ordered worker before its turn,
 * "Waiting its turn" with Start now; and when the server's errors ran out
 * the retries, the error with Retry. The terminal keeps its own socket — the
 * buttons only ask it (or the session) to go now. */
export function TermCover({
  title,
  kind,
  state,
  booted,
  wait,
}: {
  title: string;
  kind: "agent" | "shell";
  state: string;
  booted: boolean;
  /** Why its start waits in the launch gate (the row's `waiting_for_memory`). */
  wait?: Instance["waiting_for_memory"];
}) {
  const [, redraw] = useState(0);
  const [busy, setBusy] = useState(false);
  const h = peekTerm(title, kind);
  const since = h?.downSince || 0;
  const downFor = since ? Date.now() - since : 0;
  const cover = termCover(state, booted, downFor);
  // Redraw when the outage crosses UNREACHABLE_MS (nothing else would).
  useEffect(() => {
    if (cover !== "loading" && cover !== "reconnecting") return;
    if (!since) return;
    const t = setTimeout(() => redraw((n) => n + 1), Math.max(0, UNREACHABLE_MS - downFor) + 50);
    return () => clearTimeout(t);
  }, [cover, since, downFor]);
  const retry = (e: React.MouseEvent) => {
    e.stopPropagation();
    peekTerm(title, kind)?.retry();
  };
  if (cover === "none") return null;
  if (cover === "reconnecting")
    return (
      <div className="term-reconnecting" role="status">
        Reconnecting…
      </div>
    );
  if (cover === "loading")
    return (
      <div className="term-loading">
        <div className="spinner" />
        <p>{kind === "shell" ? "Loading shell…" : "Loading session…"}</p>
      </div>
    );
  if (cover === "waiting" && h?.waitingFor === "memory")
    return (
      <div className="term-loading term-cover" role="status">
        <p className="term-cover-head">{gateCover(wait).head}</p>
        <p>{gateCover(wait).body}</p>
        <button
          className="btn btn-primary"
          type="button"
          disabled={busy}
          title="Wake it now, past the launch gate"
          onClick={(e) => {
            e.stopPropagation();
            setBusy(true);
            void startWaiting(title).then((r) => {
              setBusy(false);
              if (r) peekTerm(title, kind)?.retry();
            });
          }}
        >
          {busy ? "Starting…" : <><Icon name="play" size={12} /> Start anyway</>}
        </button>
      </div>
    );
  if (cover === "waiting")
    return (
      <div className="term-loading term-cover" role="status">
        <p className="term-cover-head">Waiting its turn</p>
        <p>Its agent starts when the workers before it finish.</p>
        <button
          className="btn btn-primary"
          type="button"
          disabled={busy}
          title="Start this worker's agent now, before its turn"
          onClick={(e) => {
            e.stopPropagation();
            setBusy(true);
            void startSession(title).then((r) => {
              setBusy(false);
              // Taken: attach now rather than at the next 5 s check.
              if (r) peekTerm(title, kind)?.retry();
            });
          }}
        >
          {busy ? "Starting…" : <><Icon name="play" size={12} /> Start now</>}
        </button>
      </div>
    );
  if (cover === "failed")
    return (
      <div className="term-loading term-cover" role="alert">
        <p className="term-cover-head">{kind === "shell" ? "The shell didn't start" : "The session didn't attach"}</p>
        {h?.error ? <p className="term-cover-error">{h.error}</p> : null}
        <button className="btn btn-primary" type="button" onClick={retry}>
          Retry
        </button>
      </div>
    );
  return (
    <div className="term-loading term-cover" role="status">
      <p className="term-cover-head">Can't reach the session — retrying</p>
      <button className="btn btn-secondary" type="button" onClick={retry}>
        Retry
      </button>
    </div>
  );
}

/** Reduce-motion cover (Settings → General): while the agent is running, an
 * opaque panel hides the live terminal so its constant scrolling isn't
 * fatiguing. Any keypress, wheel, or click reveals the terminal and it
 * re-covers after a short idle. Listeners are capture-phase on the pane so they
 * fire before xterm's own handlers can stop propagation; the cover itself is
 * pointer-events:none, so the same interaction also reaches the terminal. */
function RunningCover({ paneRef }: { paneRef: React.RefObject<HTMLElement | null> }) {
  const [revealed, setRevealed] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    const el = paneRef.current;
    if (!el) return;
    const wake = () => {
      setRevealed(true);
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setRevealed(false), 10000);
    };
    const opts: AddEventListenerOptions = { capture: true, passive: true };
    el.addEventListener("keydown", wake, opts);
    el.addEventListener("wheel", wake, opts);
    el.addEventListener("pointerdown", wake, opts);
    return () => {
      clearTimeout(timer.current);
      el.removeEventListener("keydown", wake, opts);
      el.removeEventListener("wheel", wake, opts);
      el.removeEventListener("pointerdown", wake, opts);
    };
  }, [paneRef]);

  if (revealed) return null;
  return (
    <div className="running-cover" aria-hidden="true">
      <span className="rc-badge">
        <span className="rc-dot" />
        <span className="rc-label">running</span>
      </span>
      <span className="rc-hint">
        Clicking, scrolling, or typing anywhere in the window will make the content appear
      </span>
    </div>
  );
}

/** ←/→ (and Home/End) move between the header's tabs, as a tablist should;
 * Enter/Space on the focused tab opens it (it is a button). */
function tabArrowKey(e: React.KeyboardEvent<HTMLDivElement>) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
  const tabs = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]'));
  const i = tabs.indexOf(document.activeElement as HTMLElement);
  if (!tabs.length || i < 0) return;
  e.preventDefault();
  e.stopPropagation();
  const n = tabs.length;
  const j = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : (i + (e.key === "ArrowRight" ? 1 : -1) + n) % n;
  tabs[j].focus();
}

function ctxNum(n: number): string {
  if (n < 1000) return String(n);
  const k = n / 1000;
  return (k < 10 ? k.toFixed(1) : String(Math.round(k))).replace(/\.0$/, "") + "k";
}

function CtxLine({ inst }: { inst: Instance }) {
  const ds = inst.diff_stat!;
  const files = ds.files || 0,
    additions = ds.additions || 0,
    deletions = ds.deletions || 0;
  const plural = files === 1 ? " file" : " files";
  let tip = `Total change vs base: +${additions} −${deletions} across ${files}${plural}`;
  const un = ds.uncommitted;
  if (un) tip += ` · uncommitted +${un.additions || 0} −${un.deletions || 0}`;
  return (
    <span className="ctxline" title={tip}>
      <span className="ctx-add">+{ctxNum(additions)}</span>
      <span className="ctx-del">−{ctxNum(deletions)}</span>
      <span className="ctx-files">· {files}{plural}</span>
    </span>
  );
}

/** Budget lock overlay: typing paused until the ceiling is raised. */
function BudgetLock({
  title,
  budget,
}: {
  title: string;
  budget: { cost?: number; limit?: number };
}) {
  const cost = budget.cost || 0;
  const limit = budget.limit || 0;
  const suggested = Math.max(Math.ceil((cost + 1) * 2) / 2, Math.ceil(limit + 1));
  const [value, setValue] = useState(String(suggested));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [hiddenOptimistic, setHiddenOptimistic] = useState(false);
  if (hiddenOptimistic) return null;

  const raise = async (hours: number) => {
    const lim = parseFloat(value);
    if (!(lim > 0)) {
      setErr("Enter a dollar amount above your current spend.");
      return;
    }
    setErr("");
    setBusy(true);
    try {
      await instApi(title, "/budget/raise", { json: { limit: lim, hours } });
      toast(hours > 0 ? `Budget raised to ${fmtUsd(lim)} for ${hours}h` : `Budget raised to ${fmtUsd(lim)}`);
      setHiddenOptimistic(true); // the next poll confirms
      refreshInstances();
    } catch (e) {
      setErr("Couldn't raise budget: " + ((e as Error).message || "error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="budget-lock">
      <div className="bl-card">
        <h3>💸 Budget reached</h3>
        <p className="bl-msg">
          This session has spent {fmtUsd(cost)} of its {fmtUsd(limit)} budget. Typing is paused
          until you raise it.
        </p>
        <label className="bl-limit-row">
          New budget (USD)
          <input
            className="bl-limit"
            type="number"
            min="0"
            step="0.5"
            inputMode="decimal"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
        </label>
        <div className="bl-durations">
          {[1, 4, 24].map((h) => (
            <button key={h} type="button" className="bl-dur" disabled={busy} onClick={() => raise(h)}>
              {h} hour{h > 1 ? "s" : ""}
            </button>
          ))}
          <button type="button" className="bl-dur bl-forever" disabled={busy} onClick={() => raise(0)}>
            Forever
          </button>
        </div>
        <p className="bl-err error">{err}</p>
      </div>
    </div>
  );
}

/** The tile's line for a session moved HERE and still held for its sender:
 * "Arriving from mac-mini — its agent starts once mac-mini closes the
 * original", with Cancel move (the person here: its brief stays parked, the
 * input is freed). Null for every other session. */
function PaneArrivingStrip({ inst }: { inst: Instance }) {
  const [busy, setBusy] = useState(false);
  const a = arrivingLine(inst);
  if (!a) return null;
  const from = inst.handoff?.from || "the other device";
  return (
    <div className="pv-strip is-verifying pane-arriving" role="group" aria-label="Arriving" data-no-drag onMouseDown={(e) => e.stopPropagation()}>
      <div className="pv-row">
        <span className="pv-glyph" aria-hidden="true">
          ⇣
        </span>
        <span className="pv-text" title={a.title} aria-live="polite">
          Arriving from {from} — its agent starts once {from} closes the original
        </span>
        {a.closing ? (
          <span className="pv-text pane-arriving-closing" title={a.title}>
            closing…
          </span>
        ) : (
        <button
          type="button"
          className="btn btn-secondary btn-sm pv-btn"
          title="Cancel this move: keep its brief here, parked, and type into it now"
          disabled={busy}
          onClick={(e) => {
            e.stopPropagation();
            setBusy(true);
            void cancelArrival(inst.title).finally(() => setBusy(false));
          }}
        >
          Cancel move
        </button>
        )}
      </div>
    </div>
  );
}
