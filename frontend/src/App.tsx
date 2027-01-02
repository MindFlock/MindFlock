/** App shell — composes the ported components and owns cross-cutting wiring:
 * capability body-classes, activity debounce feed, keymap installation, the
 * special-pane descriptor list (logs / system logs / assistant chat / verify /
 * extension — open state lives in the UI store; the sidebar's Windows rows
 * close them), and feeding the extension host its enabled set. */

import { CornerStack } from "./components/corner/CornerStack";
import { ToastStack } from "./components/ui/Toast";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { api } from "./api/client";
import { setWheelDamping } from "./lib/terminals";
import { installAliasSync } from "./lib/aliasSync";
import { installPopoutRegistry, usePoppedViews } from "./lib/popout";
import { installMainLink } from "./lib/windowLink";
import { TearOffEdge } from "./components/grid/TearOffEdge";
import { installViewDockTarget } from "./components/grid/viewTear";

/** How often a guest's page re-says which session it is on (the server
 * forgets a focus after 90 s: core.guests.FOCUS_TTL_S). */
export const GUEST_FOCUS_HEARTBEAT_MS = 30_000;
import { useConfig, useExtensions, useInstances, useIntakeWarm } from "./state/queries";
import { useUi, type DialogName, type SpecialKind } from "./state/store";
import { followAutopilot, noteActivity, reconcileLoopReset } from "./lib/stage";
import { installKeymap, type KeymapHost } from "./lib/keymap";
import { dockView, selectRailKey, selectSession } from "./lib/sessionActions";
import { syncExtensions } from "./extensions/host";
import { ExtensionDialog } from "./extensions/ExtensionDialog";
import { TopBar } from "./components/TopBar";
import { LowerBar } from "./components/LowerBar";
import { BottomBar } from "./components/bars/BottomBar";
import { ConnBanner } from "./components/ConnBanner";
import { PhonePageLine } from "./components/banners/PhonePageLine";
import { MemoryNotice } from "./components/MemoryNotice";
import { LongCommandNotice } from "./components/LongCommandNotice";
import { StateNotice } from "./components/StateNotice";
import { EventToasts } from "./components/EventToasts";
import { Sidebar } from "./components/sidebar/Sidebar";
import { TerminalGrid, type SpecialPaneDesc } from "./components/grid/TerminalGrid";
import { TopBox, toggleTopBox } from "./components/omnibox/TopBox";
import { ShortcutsSheet } from "./components/palette/ShortcutsSheet";
import { NewSessionSlot } from "./components/dialogs/NewSessionSlot";
import { SettingsSlot } from "./components/settings/SettingsSlot";
import { installPageWarming } from "./lib/pagesChunk";
import { IncomingPage } from "./components/work/IncomingTab";
import { CustomizeDialog } from "./components/customize/CustomizeDialog";
import { PromptsDialog } from "./components/dialogs/PromptsDialog";
import { CommitDialog } from "./components/dialogs/CommitDialog";
import { PeerSessionViewer } from "./components/PeerSessionViewer";
import { MakePrDialog } from "./components/dialogs/MakePrDialog";
import { CornerCard } from "./components/decisions/CornerCard";
import { MemoryLowDialog } from "./components/dialogs/MemoryLowDialog";
import { TeamCloseAsk } from "./components/grid/TeamTab";
import { ChatPanel } from "./components/chat/ChatPanel";
import { RenameDialog } from "./components/dialogs/RenameDialog";
import { MoveSessionDialog } from "./components/dialogs/MoveSessionDialog";
import { AddComputerHost } from "./components/devices/AddComputer";
import { MoveToRepoDialog } from "./components/dialogs/MoveToRepoDialog";
import { CouldntDoDialog } from "./components/dialogs/CouldntDoDialog";
import { GuestNameDialog } from "./components/dialogs/GuestNameDialog";
import { RecentDialog } from "./components/dialogs/RecentDialog";
import { FavoritesDialog } from "./components/dialogs/FavoritesDialog";
import { IdeasDialog } from "./components/ideas/IdeasDialog";
import { SetupDialog, useDoctorAutoShow } from "./components/dialogs/SetupDialog";
import { ConnectGitHubDialog } from "./components/dialogs/ConnectGitHub";
import { TodoReminder } from "./components/dialogs/TodoReminder";
import { AssistantAgentDialog } from "./components/dialogs/AssistantAgentDialog";
import { RedZonesDialog } from "./components/dialogs/RedZonesDialog";
import { WelcomeTour } from "./components/onboarding/WelcomeTour";
import { FirstRunGate } from "./components/firstrun/FirstRunGate";
import { WhatsNew } from "./components/whatsNew/WhatsNew";
import { WhatMoved } from "./components/onboarding/WhatMoved";
import { CoachTourHost } from "./components/onboarding/CoachTour";
import { Breaks } from "./components/breaks/Breaks";
import { openSettings } from "./lib/openSettings";
import { FolderPickerWindow } from "./components/FolderPickerWindow";
import { installSurfaceHash } from "./lib/surfaceHash";
import { installVerifyRedirect } from "./lib/behaviorsFocus";
import { installViewFlip } from "./lib/viewMode";
import { focusHomeSoon, installFocusHome } from "./lib/focusHome";
import { RoutesPage } from "./components/routes/RoutesPage";
import { DecisionsView } from "./components/decisions/DecisionsView";
import { ReportsSlot } from "./components/reports/ReportsDoor";
import { ProjectsSlot } from "./components/projects/ProjectsDoor";
import { RouteStartMenu } from "./components/flights/RouteStartMenu";
import { HubPanel } from "./components/hub/HubPanel";
import { FeedbackDialog } from "./components/feedback/FeedbackDialog";
import { ReportProblem } from "./components/help/ReportProblem";
// About this page registers itself at the lower bar's right end (T-181).
import "./components/help/AboutPage";
import { AskHelp } from "./components/helpAsk/AskHelp";
// Last: its rows reuse the Sky's and the bell's parts, and a module first
// reached through it would move their sheets in the bundle (CSS order follows
// the import graph).

/** At or under this window width the main screen goes single-column. */
const NARROW_PX = 760;

export default function App() {
  const { data: config } = useConfig();
  const { data: instances } = useInstances();
  // Field selectors, not a bare useUi(): a bare subscription re-rendered the
  // whole app (and every child that is not memoized) on every store write —
  // a keystroke in the sidebar filter, a tab switch, a Thread "seen" mark.
  const focused = useUi((s) => s.focused);
  const sidebarHidden = useUi((s) => s.sidebarHidden);
  const sidebarWidth = useUi((s) => s.sidebarWidth);
  useDoctorAutoShow();
  // Intake's lists are upstream fan-outs, so they have to be fetched before the
  // dialog exists or the first thing it shows is a spinner. Gated on a
  // connected ticketing source — the same condition that decides whether the
  // dialog has anything to show at all.
  useIntakeWarm(!!config?.caps?.ticketing);

  // First-run: ONE surface. The checklist card on the empty grid (TerminalGrid)
  // while a required step is to do, the "Setup 3/5" chip (below) after, and
  // the Setup modal when either opens it. App never opens a tour: the one
  // welcome card (WelcomeTour) opens when the first-run card starts the first
  // session, and again only when asked (the palette, the ? sheet, Settings →
  // General → Help). Nothing else opens by itself (SPEC §10.3).
  // The pages that load on first open start loading when the pointer or the
  // keyboard reaches one of their doors (lib/pagesChunk).
  useEffect(installPageWarming, []);
  // Seed the server's alias mirror once per load: renames made before the
  // mirror existed live only in this browser's localStorage, and ntfy pushes
  // are formatted server-side. Merge-only on the server, so this cannot erase
  // renames another browser synced. Fire-and-forget — an older server without
  // the endpoint just keeps naming pushes by raw title.
  useEffect(() => {
    // The terminal's wheel speed below one line is enforced browser-side:
    // apply the stored speed at boot, not only when Settings → General mounts
    // (it used to reset to a full line on every reload until then).
    api<{ speed?: number }>("/api/scroll-speed")
      .then((s) => {
        if (s?.speed) setWheelDamping(s.speed);
      })
      .catch(() => {});
  }, []);

  // Renames: seed-and-adopt for the owner, read-only for a guest, and live
  // on `session.renamed` for both (lib/aliasSync). Waits for /api/config: the
  // two paths differ, and a guest's seed POST would be a 403.
  const isGuest = config ? !!config.guest : null;
  useEffect(() => {
    if (isGuest === null) return;
    installAliasSync(isGuest);
  }, [isGuest]);

  // Pop-out windows (lib/popout): keep the set of sessions in windows of
  // their own current — the grid, the rail and selection read it. Once; the
  // pop-out window itself never renders <App/>.
  useEffect(() => installPopoutRegistry(), []);
  // A view's window grip dropped on this window gives the view back.
  useEffect(() => installViewDockTarget(), []);
  // What the pop-outs ask of this window (lib/windowLink): a session up in
  // the grid (To-do's "Open session"), a dialog only this window has, and
  // where the Sky stands (its window starts there).
  useEffect(
    () =>
      installMainLink({
        select: (t) => selectSession(t),
        dialog: (name, target) => useUi.getState().openDialogFor(name as DialogName, target),
        sky: () => ({ focus: useUi.getState().focused, mode: useUi.getState().skyMode }),
        dockView: (v) => {
          if (v === "sky" || v === "todo") dockView(v);
        },
      }),
    []
  );

  // A guest's page tells the owner where it is: the session it has selected,
  // on every change and every 30 s while open (core.guests.note_focus) — the
  // owner's rail shows a pill with the guest's name on that row and can
  // follow it. Never from the owner's own browser, and not before the guest
  // has said who they are (GuestNameDialog): the pill carries their name.
  const focusedTitle = focused || "";
  const guestNamed = !!config?.guest?.name;
  useEffect(() => {
    if (!isGuest || !guestNamed || !focusedTitle) return;
    const report = () =>
      api("/api/instances/" + encodeURIComponent(focusedTitle) + "/focus", { json: {} }).catch(() => {});
    report();
    const t = setInterval(report, GUEST_FOCUS_HEARTBEAT_MS);
    return () => clearInterval(t);
  }, [isGuest, guestNamed, focusedTitle]);

  // Capability gating: body classes drive the caps-gate CSS (and addon CSS).
  useEffect(() => {
    const caps = config?.caps;
    document.body.classList.toggle("no-git", caps ? !caps.git : false);
    document.body.classList.toggle("no-tailscale", caps ? !caps.tailscale : false);
    document.body.classList.toggle("no-ticketing", caps ? !caps.ticketing : false);
  }, [config?.caps]);

  // Sidebar visibility class (CSS drops the sidebar column on <body>); let
  // the grid resize, then refit terminals.
  useEffect(() => {
    document.body.classList.toggle("sidebar-collapsed", sidebarHidden);
    const t = setTimeout(() => window.dispatchEvent(new Event("resize")), 60);
    return () => clearTimeout(t);
  }, [sidebarHidden]);

  // A phone-narrow window: the sidebar becomes an overlay that starts closed
  // (▯ in the top bar opens it), "Auto" view shows one pane, and picking a
  // session closes the overlay again. Nothing here is saved — widen the
  // window and the sidebar is wherever you left it.
  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(max-width: " + NARROW_PX + "px)");
    const apply = () => {
      useUi.getState().setNarrow(mq.matches);
      document.body.classList.toggle("narrow", mq.matches);
    };
    apply();
    mq.addEventListener?.("change", apply);
    return () => mq.removeEventListener?.("change", apply);
  }, []);
  useEffect(() => {
    const s = useUi.getState();
    if (s.narrow && !s.sidebarHidden && focused) s.toggleSidebar();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focused]);

  // Sidebar width (dragged from its right edge) drives the body grid column.
  // SidebarResizer writes the var directly while dragging; this is what makes
  // the committed width survive a reload.
  useEffect(() => {
    document.body.style.setProperty("--sidebar-w", sidebarWidth + "px");
  }, [sidebarWidth]);

  // Feed the activity debounce on every poll, and retire the post-Make-PR loop
  // pin once the real stage has left "pr". Without the reconcile the pin is
  // permanent for the life of the page: after one PR that session's guided
  // button stays on "Commit…" and never offers Push again.
  useEffect(() => {
    for (const inst of instances || []) {
      noteActivity(inst);
      reconcileLoopReset(inst);
      // Guaranteed path for following an autopilot run: the event gives
      // sub-second response, this makes sure a dropped or missed event cannot
      // leave the run unfollowed.
      followAutopilot(inst);
    }
  }, [instances]);

  // Special panes (logs / system logs / assistant chat / verify runs /
  // extension panes). All in the store: the sidebar's Windows rows are what
  // close them, so their open state can't live in this component.
  const specialOpen = useUi((s) => s.specialOpen);
  const verifyPanes = useUi((s) => s.verifyPanes);
  const extPanes = useUi((s) => s.extPanes);

  // FEED THE EXTENSION HOST ITS ENABLED SET. syncExtensions() is what
  // deactivates an extension that was disabled or removed — draining its
  // registrations and closing its panes and dialog — so this effect is also
  // the reap for extension windows: there is no separate "close panes whose
  // extension left" pass, deactivateExtension does it. Driven from the query,
  // not from the Settings toggle, so a disable made in another tab lands here
  // on the next manifest refetch.
  //
  // Guarded on a SUCCESSFUL query, deliberately (the verify reap's non-empty
  // guard, same reason): `data` is undefined while the first fetch is in
  // flight, and on a failed refetch the query reports an error while keeping
  // the last good data — syncing either would tear every extension down over
  // a network hiccup, dirty grid cells and typed SQL included.
  const extQuery = useExtensions();
  useEffect(() => {
    if (!extQuery.isSuccess || !extQuery.data) return;
    syncExtensions(extQuery.data);
  }, [extQuery.isSuccess, extQuery.data]);

  // REAP A WATCH WINDOW WHOSE SESSION HAS GONE. A verify run is a real session
  // and it can end without anybody closing its pane: it finishes, it is
  // cancelled, its plan is deleted, or it dies and `test_plans.prune` releases
  // the plan back to `due`. The pane is driven off a title in the store, so
  // none of those reach it — the head goes on saying "Verifying" over an empty
  // body forever, because the terminal socket behind it has nothing to attach
  // to. It reads as the feature being broken, and the fix is to stop rendering
  // a window onto something that is not there.
  //
  // Guarded on a NON-EMPTY list, deliberately: `instances` is `undefined` while
  // the first poll is in flight and `[]` on a failed one, and reaping against
  // either would shut a pane the user is watching every time the network
  // hiccups.
  useEffect(() => {
    if (!instances || !instances.length || !verifyPanes.length) return;
    const live = new Set(instances.map((i) => i.title));
    for (const session of verifyPanes) {
      if (!live.has(session)) useUi.getState().closeVerifyPane(session);
    }
  }, [instances, verifyPanes]);
  const toggleSpecial = useCallback(
    (kind: SpecialKind) => useUi.getState().toggleSpecial(kind),
    []
  );
  // The descs carry no close callback: the pane head's ✕ (SpecialPane's
  // CloseBtn) and the sidebar's window rows both derive the close action from
  // kind+ref, so the two controls can never disagree.
  const specialPanes = useMemo<SpecialPaneDesc[]>(() => {
    const meta: Record<string, { title: string }> = {
      logs: { title: "MindFlock logs" },
      syslogs: { title: "System logs" },
      chat: { title: "Assistant" },
      home: { title: "Home" },
    };
    const fixed: SpecialPaneDesc[] = specialOpen.map((kind) => ({
      key: kind,
      kind: kind as SpecialPaneDesc["kind"],
      title: meta[kind].title,
    }));
    // Verify runs are watch windows: read-only, closable, absent from the
    // session rail as SESSIONS (they are not work) — but their WINDOWS get a
    // sidebar row like every other open window.
    const runs: SpecialPaneDesc[] = verifyPanes.map((session) => ({
      key: "verify:" + session,
      kind: "verify",
      title: session,
      session,
    }));
    // Extension panes: one per open pane key, titled live from the store.
    const ext: SpecialPaneDesc[] = extPanes.map((p) => ({
      key: "ext:" + p.key,
      kind: "ext",
      title: p.title,
      extKey: p.key,
    }));
    return fixed.concat(runs, ext);
  }, [specialOpen, verifyPanes, extPanes]);

  // Keyboard: the host object gives the keymap reach into UI it can't import.
  const host = useMemo<KeymapHost>(() => {
    // The rail EXACTLY as the sidebar rendered and numbered it — sessions and
    // windows, drag order, device grouping, collapse and filter applied. Read
    // from railOrder (the sidebar publishes it after each render) rather than
    // re-derived, so the Alt+N number badges and the shortcuts cannot
    // disagree about what the Nth row is. Every earlier re-derivation drifted
    // somewhere: verify sessions, device grouping, the live filter.
    const stableKeys = () => useUi.getState().railOrder;
    const toggleDialog = (name: "shortcuts") => {
      const s = useUi.getState();
      if (s.openDialog === name) s.closeDialog();
      else s.openDialogFor(name);
    };
    return {
      togglePalette: () => toggleTopBox(),
      toggleShortcuts: () => toggleDialog("shortcuts"),
      cycleWindow: (dir) => {
        const keys = stableKeys();
        if (!keys.length) return;
        const s = useUi.getState();
        // The cursor is the last-SELECTED row: the MRU head while it's still
        // on the rail (selecting a window never moves `focused` — that's the
        // keyboard target, a session-only concept), else the focused session.
        const cur = keys.includes(s.mru[0]) ? s.mru[0] : s.focused;
        const i = cur ? keys.indexOf(cur) : -1;
        selectRailKey(keys[(i + dir + keys.length) % keys.length]);
      },
      rowAt: (index) => stableKeys()[index] ?? null,
      openDoctor: () => openSettings("doctor"),
    };
  }, []);

  useEffect(() => installKeymap(host), [host]);
  // New / Intake / Schedule / Settings (and the old #flights / #verify links)
  // in the URL hash: browser
  // Back closes the open one, a link opens it (lib/surfaceHash).
  useEffect(() => installSurfaceHash(), []);
  // Verify is a stop on the route, not a dialog: anything that still asks
  // for the Verify dialog lands on the behaviors in the Sky.
  useEffect(() => installVerifyRedirect(), []);
  // Grid ⇄ sky: each session's pane flies to its line and back (lib/viewMode).
  useEffect(() => installViewFlip(), []);
  const view = useUi((s) => s.view);
  // Focus never falls to the page body (SPEC §15.1, lib/focusHome): a removed
  // control hands it to what is left near it, and a view opened by a key
  // while nothing had focus (Alt+J from a terminal) takes it in its main area.
  useEffect(() => installFocusHome(), []);
  const viewSeen = useRef(view);
  useEffect(() => {
    if (viewSeen.current === view) return; // the first paint takes nothing
    viewSeen.current = view;
    return focusHomeSoon();
  }, [view]);
  // The Sky in a window of its own (lib/popout): this window keeps the grid.
  const popped = usePoppedViews();
  const skyOut = popped.has("sky");
  // Decisions in a window of its own (its key is "todo"): the grid here.
  const deckOut = popped.has("todo");
  // Needs you has one side column (SPEC §5 "One content column"): its list
  // takes the session sidebar's place on a wide window. Only a body class:
  // the store's sidebarHidden is not touched, so the sidebar comes back as
  // the person had it on leaving (components/decisions/Decisions.css).
  const narrowWin = useUi((s) => s.narrow);
  const needsYouRail = view === "decisions" && !deckOut && !narrowWin;
  useEffect(() => {
    document.body.classList.toggle("needs-you-rail", needsYouRail);
    const t = setTimeout(() => window.dispatchEvent(new Event("resize")), 60);
    return () => clearTimeout(t);
  }, [needsYouRail]);

  return (
    <>
      {/* The one corner stack (components/corner, lib/cornerStack): the
          warnings, the toasts and the welcome card, nearest the corner first,
          at most two showing with the corner card, never over a card or a
          dialog (first-time judge, finding 7). */}
      <CornerStack
        slots={{
          connection: <ConnBanner />,
          memory: <MemoryNotice />,
          "long-command": <LongCommandNotice />,
          toasts: <ToastStack inCorner />,
          welcome: <WelcomeTour />,
        }}
      />
      <StateNotice />
      {/* `/` on a phone: where the phone page is (P2), over the top bar. */}
      <PhonePageLine />
      {/* The two bars at the top (SPEC §5.1): what you do app-wide, then
          where you are (the views and the open view's own controls). */}
      <TopBar />
      <LowerBar />
      <Sidebar onOpenChat={() => toggleSpecial("chat")} />
      {/* The main area: the grid of panes, or the Routes page — Saved,
          Running, and the Canvas: the same sessions, the same focused one,
          drawn as lines (lib/viewMode.ts). */}
      {view === "routes" || (view === "sky" && !skyOut) ? (
        <RoutesPage />
      ) : view === "decisions" && !deckOut ? (
        // Decisions: everything waiting on you as a deck of cards (lib/decisions).
        <DecisionsView />
      ) : view === "projects" ? (
        // Projects: each piece of work and its finish line (components/projects).
        <ProjectsSlot />
      ) : view === "reports" ? (
        // Numbers, Projects' second tab: what Reports was (components/reports).
        <ReportsSlot />
      ) : (
        <TerminalGrid specialPanes={specialPanes} />
      )}
      {/* The bottom bar (SPEC §5.5): the focused session's facts, usage and
          memory. Fixed to the window's foot, so it comes after the main area
          here: Tab reaches it where the eye does, last (SPEC §15.1). */}
      <BottomBar />
      {/* While a session or a view is dragged: "drop to open in a new window". */}
      <TearOffEdge />

      {/* Dialogs (each renders null unless open) */}
      <NewSessionSlot />
      {/* Settings: a page over the view, under the two top bars (SPEC §9.1). */}
      <SettingsSlot onOpenSysLogsPane={() => toggleSpecial("syslogs")} />
      <IncomingPage />
      {/* To-do: what waits on you (the top bar's item after Intake). */}
      <CustomizeDialog />
      <PromptsDialog />
      <CommitDialog />
      <PeerSessionViewer />
      <MakePrDialog />
      <RenameDialog />
      <MoveSessionDialog />
      {/* Add a computer (T-145): every door calls openAddComputer(). */}
      <AddComputerHost />
      <MoveToRepoDialog />
      <CouldntDoDialog />
      <GuestNameDialog />
      <RecentDialog />
      <FavoritesDialog />
      <IdeasDialog />
      <SetupDialog />
      <ConnectGitHubDialog />
      {/* A timed todo whose time has come: pops up by itself (lib/todoTime). */}
      <TodoReminder />
      <AssistantAgentDialog />
      <RedZonesDialog />
      <ExtensionDialog />
      {/* A session asking you something: the pop-up opens only when asked
          for; an ask you can't see is the corner card, which never takes
          focus (SPEC §6.6.1). */}
      <CornerCard />
      {/* "Memory is low": a person's start asks first (lib/memoryConfirm). */}
      <MemoryLowDialog />
      <TeamCloseAsk />
      {/* The people on a session talking (lib/chat.ts): pops up by itself. */}
      <ChatPanel />
      {/* The Shared files drawer (its Send to session… is a step inside it; components/hub). */}
      <HubPanel />
      {/* Feedback about MindFlock itself (lib/feedback.ts). */}
      <FeedbackDialog />
      {/* Help › Report a problem… (components/help/ReportProblem, T-143). */}
      <ReportProblem />
      {/* Ask how something works (lib/helpAsk): the palette's question box. */}
      <AskHelp />
      <TopBox host={host} />
      <ShortcutsSheet />
      {/* The first run: one card, three steps (components/firstrun). */}
      <FirstRunGate />
      <WhatsNew />
      <WhatMoved />
      {/* The coach-mark tour on screen, if any (lib/tours): last, so its card
          and ring sit above whichever dialog it walks. */}
      <CoachTourHost />
      {/* The one floating folder picker every path field's Browse… opens
          (portalled to body, above the dialogs, under the toast). */}
      <FolderPickerWindow />
      {/* Where a route starts: carry on where it stopped, start at a stop,
          fly an ended route again (lib/routeStart) — a menu at the click. */}
      <RouteStartMenu />

      {/* Break reminder + the idle flock (Settings → General; both off-screen
          until their timers fire) */}
      <Breaks />

      {/* Headless: event-bus toasts, favicon/title badges */}
      <EventToasts />
    </>
  );
}
