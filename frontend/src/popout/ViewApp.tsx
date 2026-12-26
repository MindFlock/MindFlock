/** The app of a VIEW's window (lib/popout `?popview=sky|todo`): the Sky, or
 * Decisions, in an OS window of its own — torn off the main window like a session
 * (its button dragged out, its ⧉ New window, Alt+O), so it can sit on another
 * screen beside the grid.
 *
 * What it is: the slim window bar a session's pop-out has (the grip that
 * drags it back onto the main window, its name, Back to main window) over
 * the view itself — `<SkyView/>`, or `<DecisionsView windowed/>` (what
 * waits on you and your list; the "todo" key is its old name, kept so saved
 * windows and links still open it).
 *
 * What it is not: the main app. No rail, no grid, no top bar, no toasts or
 * OS notifications, no prefs sync; it writes no saved layout but its view's
 * own (lib/popout popoutMayWrite). A dialog it does not have opens in the main
 * window (lib/windowLink "dialog"); Decisions' "open that session" goes there
 * too ("select"). The Sky's cards defer to the main window for a session its
 * grid has on screen ("held"): one window holds a session's terminal.
 *
 * Back to main window (the bar, Ctrl/Cmd+W, closing the window) gives the
 * view back: the main window shows it again ("dock-view"). */

import { useEffect, useState } from "react";
import { refreshInstances, useExtensions } from "../state/queries";
import { tabForTarget, useUi, type DialogName } from "../state/store";
import { DecisionsView } from "../components/decisions/DecisionsView";
import { pickInDecisions } from "../lib/decisionsPick";
import {
  VIEW_LABEL,
  announcePopout,
  closeThisPopout,
  installPopoutRegistry,
  viewKey,
  type PopView,
} from "../lib/popout";
import { installPopoutLink } from "../lib/windowLink";
import { backToMainWindow, installKeymap, type KeymapHost } from "../lib/keymap";
import { forceActivity } from "../lib/stage";
import { syncExtensions } from "../extensions/host";
import { CanvasView } from "../components/routes/RoutesPage";
import { VIEW_DRAG_MIME } from "../components/grid/viewTear";
import { CommitDialog } from "../components/dialogs/CommitDialog";
import { MakePrDialog } from "../components/dialogs/MakePrDialog";
import { MoveSessionDialog } from "../components/dialogs/MoveSessionDialog";
import { CouldntDoDialog } from "../components/dialogs/CouldntDoDialog";
import { MemoryLowDialog } from "../components/dialogs/MemoryLowDialog";
import { TeamCloseAsk } from "../components/grid/TeamTab";
import { FolderPickerWindow } from "../components/FolderPickerWindow";
import { RouteStartMenu } from "../components/flights/RouteStartMenu";
import { PopoutBar, useForwardDialogs, useOwnTitle, useWindowChrome } from "./PopoutApp";
import type { SkyMode } from "../lib/skyLayout";

/** The dialogs a view's window mounts: what a Sky card's own pane menus open
 * on its session (the same set as a session's pop-out). Everything else
 * opens in the main window. */
export const VIEW_DIALOGS: ReadonlySet<DialogName> = new Set<DialogName>(["commit", "make-pr", "move", "couldnt-do"]);

const NO_HOST: KeymapHost = {
  togglePalette: () => {},
  toggleShortcuts: () => {},
  cycleWindow: () => {},
  rowAt: () => null,
  openDoctor: () => {},
};

const SKY_MODES: readonly SkyMode[] = ["all", "mine", "perched", "one"];

export function ViewApp({ view }: { view: PopView }) {
  const { macLights, shellButtons } = useWindowChrome();
  const label = VIEW_LABEL[view];
  useOwnTitle(label + " — MindFlock");
  // Tell the main window this view is here (browser path), and follow its
  // close request.
  useEffect(() => announcePopout(() => viewKey(view), { onClose: () => closeThisPopout() }), [view]);
  // The sessions in windows of their own: a Sky card for one says so.
  useEffect(() => installPopoutRegistry(), []);
  // The main window's word: what its grid holds, and requests for this view.
  useEffect(
    () =>
      installPopoutLink({
        sky:
          view === "sky"
            ? (focus, mode, raise) => {
                const ui = useUi.getState();
                if (mode && (SKY_MODES as readonly string[]).includes(mode)) ui.setSkyMode(mode as SkyMode);
                if (focus) ui.setFocused(focus);
                if (raise) raiseThisWindow();
              }
            : undefined,
        todo:
          view === "todo"
            ? (target, pick) => {
                // A session picked in the main window: its card comes
                // forward here when it has one (lib/decisionsPick); the main
                // window shows the session, so "open" changes nothing here.
                if (pick) {
                  if (target) pickInDecisions(target);
                  return;
                }
                // Decisions in this window: start where the main window's
                // door said (a session, a row, one of your list's views).
                const tab = tabForTarget(target);
                const ui = useUi.getState();
                useUi.setState({ deckStart: { target: tab ? "" : target || "", n: (ui.deckStart?.n || 0) + 1, ...(tab ? { tab } : {}) } });
                raiseThisWindow();
              }
            : undefined,
      }),
    [view]
  );
  useEffect(() => installKeymap(NO_HOST), []);
  useForwardDialogs(VIEW_DIALOGS);

  // Your list is the To-do extension's: feed the host its enabled set,
  // as the main window does (App.tsx). Activation only registers surfaces.
  // The body waits for that first sync: the dialog reads "is the extension
  // on" as it renders, and before the sync every extension reads as off.
  const ext = useExtensions();
  const [extReady, setExtReady] = useState(view !== "todo");
  useEffect(() => {
    if (view !== "todo") return;
    if (ext.isSuccess && ext.data) {
      syncExtensions(ext.data);
      setExtReady(true);
    } else if (ext.isError) setExtReady(true);
  }, [view, ext.isSuccess, ext.isError, ext.data]);

  // The events the view's lines and dots need: the main window's EventToasts
  // does this (and the toasts) for everyone there.
  useEffect(() => {
    const ev = window.mindflock?.events;
    if (!ev) return;
    const offs = [
      ev.subscribe("session.activity_changed", (env) => {
        if (env.session) forceActivity(env.session, env.new || "idle");
        refreshInstances();
      }),
      ev.subscribe("session.renamed", () => refreshInstances()),
      ev.subscribe("session.deleted", () => refreshInstances()),
      ev.subscribe("session.created", () => refreshInstances()),
    ];
    return () => offs.forEach((off) => off());
  }, []);

  return (
    <ViewWindow
      view={view}
      ready={extReady}
      macLights={macLights}
      shellButtons={shellButtons}
    />
  );
}

function raiseThisWindow() {
  try {
    window.focus();
  } catch {
    /* the browser said no */
  }
}

/** The window as drawn (SSR-testable: no effects). */
export function ViewWindow({
  view,
  ready = true,
  macLights = false,
  shellButtons = false,
}: {
  view: PopView;
  /** The view can draw (To-do: its extensions are known). */
  ready?: boolean;
  macLights?: boolean;
  shellButtons?: boolean;
}) {
  const label = VIEW_LABEL[view];
  return (
    <div id="popout-root" className={"view-window view-" + view} data-view={view}>
      <PopoutBar
        title={viewKey(view)}
        name={label}
        macLights={macLights}
        shellButtons={shellButtons}
        onBack={backToMainWindow}
        dragMime={VIEW_DRAG_MIME}
      />
      <div className="popout-body view-body">
        {!ready ? (
          <div className="popout-loading">Loading…</div>
        ) : view === "sky" ? (
          // The Canvas (Routes › Canvas): its code is fetched on first show.
          <CanvasView />
        ) : (
          <DecisionsView windowed />
        )}
      </div>
      <CommitDialog />
      <MakePrDialog />
      <MoveSessionDialog />
      <CouldntDoDialog />
      <MemoryLowDialog />
      <TeamCloseAsk />
      <FolderPickerWindow />
      <RouteStartMenu />
    </div>
  );
}
