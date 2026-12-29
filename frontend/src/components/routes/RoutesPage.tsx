/** The Routes page (SPEC §7.2): the lower bar's "Routes" view, with three
 * tabs: Saved · Running by itself · Canvas. In the code a route is a flight
 * (lib/flights); the page only ever says "route".
 *
 *   Saved     the saved routes: a list at the left, the picked one in the
 *             list editor at the right (`#routes`, `#routes/saved/<id>`;
 *             RouteList + RouteEditor).
 *   Running   everything that works or starts without you
 *             (`#routes/running`): On a route · Agents working with no
 *             route · Starts by itself · Helpers still running, each with
 *             its Stop, and Stop all (RunningByItself, T-184; a route row is
 *             RunningList's, the card inline).
 *   Canvas    today's Overview (components/flights/SkyView), mounted
 *             unchanged with its prefs (`#routes/canvas`, `#routes/canvas/<title>`).
 *             Its code is a chunk of its own, fetched the first time the tab
 *             is opened (`CanvasView`).
 *
 * The tabs sit in the lower bar's middle while Routes is open (SPEC §5.1),
 * registered below as the bar item `lower.routes.tabs` and drawn by the
 * shell's lower bar (components/LowerBar.tsx). When the bar is too narrow
 * for them (390 px) it folds them into its ▾; then the page draws the same
 * strip at its top (`rp-page-tabs`, only while the bar draws none: the bar's
 * strip counts itself in `useBarTabs`), so the tabs stay one press away and
 * are never on screen twice.
 *
 * The views underneath: Saved and Running are the main view `routes`; the
 * Canvas is the main view `sky`, which every "Show in the Sky" door and the
 * Canvas's own window already speak. Which of Saved and Running the `routes`
 * view shows is this module's `useRoutesTab`. */

import { useEffect, useLayoutEffect } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";
import { create } from "zustand";
import { useUi } from "../../state/store";
import { queryClient, useFlightPlans } from "../../state/queries";
import type { Instance } from "../../api/types";
import { focusRunning, onARoute, setRoutesPicker, setRunOpener } from "../../lib/routesPick";
import { BarButton } from "../bars/BarItem";
import { FOLD, registerBarItem, type BarItemProps, type BarContext } from "../bars/registry";
import type { MenuItem } from "../ui/Menu";
import { SavedRoutes } from "./RouteEditor";
import { RunningByItself, liveCount, pickedRow, useUnattended, type RunningAnswer } from "./RunningByItself";
import "./routesPage.css";

// ---- the address ------------------------------------------------------------

export type RoutesTab = "saved" | "running" | "canvas";

/** Where on the Routes page: the tab, the saved route picked on Saved, the
 * session the Canvas shows alone. */
export type RoutesAddress = { tab: RoutesTab; id?: string; title?: string };

export const ROUTES_TABS: readonly RoutesTab[] = ["saved", "running", "canvas"];

/** The tabs' words (SPEC §7.2; Canvas is OD-9). */
export const ROUTES_TAB_LABEL: Record<RoutesTab, string> = {
  saved: "Saved",
  running: "Running by itself",
  canvas: "Canvas",
};

const ROUTES_TAB_TIP: Record<RoutesTab, string> = {
  saved: "The routes you saved, and the one you are editing",
  // Its number counts every row still going, so it can be more than the
  // Routes door's (newcomer judge 10, finding 10).
  running: "Everything that works or starts without you, on a route or not, with Stop on each row. Its number counts all of them; Routes counts the sessions on a route",
  canvas: "Every session's route on one board, with the birds",
};

function decode(s: string | undefined): string {
  if (!s) return "";
  try {
    return decodeURIComponent(s);
  } catch {
    return "";
  }
}

/** `#routes`, `#routes/saved[/<id>]`, `#routes/running`,
 * `#routes/canvas[/<title>]` → the address; anything else → null. */
export function parseRoutesHash(hash: string): RoutesAddress | null {
  const m = /^#routes(?:\/([^/]*)(?:\/(.*))?)?$/.exec(hash || "");
  if (!m) return null;
  const tab = m[1] || "saved";
  if (tab === "saved") {
    const id = decode(m[2]);
    return id ? { tab, id } : { tab };
  }
  if (tab === "running") return { tab };
  if (tab === "canvas") {
    const title = decode(m[2]);
    return title ? { tab, title } : { tab };
  }
  return { tab: "saved" };
}

/** The address as a hash: the inverse of `parseRoutesHash`. Saved with no
 * route picked is the page's own `#routes`. */
export function routesHash(a: RoutesAddress): string {
  if (a.tab === "running") return "#routes/running";
  if (a.tab === "canvas") return "#routes/canvas" + (a.title ? "/" + encodeURIComponent(a.title) : "");
  return a.id ? "#routes/saved/" + encodeURIComponent(a.id) : "#routes";
}

// ---- which tab ----------------------------------------------------------------

type RoutesTabState = {
  /** The tab the `routes` view shows (the Canvas is the `sky` view). */
  tab: "saved" | "running";
  /** The saved route picked on Saved ("" none). */
  savedId: string;
};

/** Saved or Running, and the picked route: the page's own state, for the
 * life of the page (a reload starts on Saved, or where the hash says). */
export const useRoutesTab = create<RoutesTabState>(() => ({ tab: "saved", savedId: "" }));

/** The tab on screen: the Canvas while the main view is the sky. */
export function currentRoutesTab(view: string, tab: RoutesTabState["tab"]): RoutesTab | null {
  if (view === "sky") return "canvas";
  if (view === "routes") return tab;
  return null;
}

/** The hash of the `routes` view as it stands. */
export function routesViewHash(): string {
  const { tab, savedId } = useRoutesTab.getState();
  return routesHash(tab === "saved" ? { tab, id: savedId || undefined } : { tab });
}

/** Open the Routes page on a tab: Saved with a route picked, Running, or
 * the Canvas (on one session alone when `title` is given). Left out, the
 * tab is the one the page was last on (Saved the first time). */
export function openRoutes(tab?: RoutesTab, opts: { id?: string; title?: string } = {}) {
  const ui = useUi.getState();
  if (tab === "canvas") {
    ui.showSky(opts.title || "");
    return;
  }
  if (tab) useRoutesTab.setState(tab === "saved" ? { tab, savedId: opts.id ?? useRoutesTab.getState().savedId } : { tab });
  ui.setView("routes");
}

/** A session picked in the sidebar while Saved or Running is open
 * (lib/routesPick): on a route, Running by itself opens on its row. */
setRoutesPicker((title) => {
  const inst = (queryClient.getQueryData<Instance[]>(["instances"]) || []).find((i) => i.title === title);
  if (!onARoute(inst)) return false;
  useRoutesTab.setState({ tab: "running" });
  focusRunning(title);
  return true;
});

/** The list Running by itself reads (its `useUnattended`; the tab count
 * reads it too, so it is live while Routes is open). */
const RUNNING_KEY = ["unattended-running"] as const;
/** How often, and how many times, the list is read for a new run's row. */
export const RUN_ROW_EVERY_MS = 500;
export const RUN_ROW_TRIES = 20;

/** Read the list again until it has `title`'s row (true), or give up
 * (false). Stops early once the page is no longer on Running by itself. */
export async function waitForRunRow(title: string, every = RUN_ROW_EVERY_MS, tries = RUN_ROW_TRIES): Promise<boolean> {
  for (let i = 0; i < tries; i++) {
    if (i) await new Promise((r) => setTimeout(r, every));
    if (useUi.getState().view !== "routes" || useRoutesTab.getState().tab !== "running") return false;
    await queryClient.refetchQueries({ queryKey: RUNNING_KEY });
    const d = queryClient.getQueryData<RunningAnswer | null>(RUNNING_KEY);
    if (d && pickedRow(d.rows || [], title)) return true;
  }
  return false;
}

/** A session New started on a route from this page: its run on Running by
 * itself (lib/routesPick `showStartedRun`). The create answers before the
 * session and its run are made, and the page goes to the terminal for a
 * session it has no row for, so its row is opened once the list has it; till
 * then the page shows the list, where the row comes in. */
setRunOpener((title) => {
  useRoutesTab.setState({ tab: "running" });
  void waitForRunRow(title).then((has) => {
    if (has) focusRunning(title);
  });
});

// ---- the tabs in the lower bar ----------------------------------------------

/** Saved counts the saved routes; Running by itself the rows on that page
 * still going by themselves, the same number its page head says
 * (RunningByItself `liveCount`; null until the list is read). */
function useTabCounts(): Record<RoutesTab, number | null> {
  const { data: plans } = useFlightPlans();
  const { data: unattended } = useUnattended();
  const running = unattended ? liveCount(unattended.rows) : null;
  return { saved: plans ? plans.length : null, running, canvas: null };
}

function tabEntry(t: RoutesTab, on: RoutesTab | null, n: number | null): MenuItem {
  return {
    id: "routes." + t,
    label: ROUTES_TAB_LABEL[t],
    icon: t === "canvas" ? "bird" : undefined,
    detail: n === null ? undefined : String(n),
    checked: on === t,
    onSelect: () => openRoutes(t),
  };
}

/** Saved · 14 · Running by itself · 8 · Canvas: the lower bar's middle on
 * Routes. The active tab carries the accent underline (routesPage.css). */
export function RoutesTabs(_: BarItemProps) {
  useBeforePaint(() => {
    useBarTabs.setState((s) => ({ up: s.up + 1 }));
    return () => useBarTabs.setState((s) => ({ up: s.up - 1 }));
  }, []);
  const view = useUi((s) => s.view);
  const tab = useRoutesTab((s) => s.tab);
  return <RoutesTabStrip on={currentRoutesTab(view, tab)} counts={useTabCounts()} />;
}

/** How many of the lower bar's tab strips are drawn now: 0 while it has
 * folded them into its ▾ (or the person took them off the bar). */
export const useBarTabs = create<{ up: number }>(() => ({ up: 0 }));
const useBeforePaint = typeof window === "undefined" ? useEffect : useLayoutEffect;

/** The tabs as drawn, for a given open tab and counts. */
export function RoutesTabStrip({ on, counts }: { on: RoutesTab | null; counts: Record<RoutesTab, number | null> }) {
  return (
    <div className="rp-tabs" role="group" aria-label="Routes">
      {ROUTES_TABS.map((t) => (
        <BarButton
          key={t}
          label={ROUTES_TAB_TIP[t]}
          icon={t === "canvas" ? "bird" : undefined}
          active={on === t}
          className={"rp-tab" + (on === t ? " rp-tab-on" : "")}
          onClick={() => openRoutes(t)}
        >
          {ROUTES_TAB_LABEL[t]}
          {counts[t] !== null && <span className="rp-tab-n">{counts[t]}</span>}
        </BarButton>
      ))}
    </div>
  );
}

/** The ▾'s rows when the lower bar is too narrow for the tabs. */
function tabsMenuEntry(ctx: BarContext): MenuItem {
  const s = useUi.getState();
  const on = currentRoutesTab(s.view, useRoutesTab.getState().tab);
  return {
    id: "routes.tabs",
    label: "Routes",
    icon: "route",
    detail: on ? ROUTES_TAB_LABEL[on] : undefined,
    submenu: ROUTES_TABS.map((t) => tabEntry(t, ctx.view === "routes" ? on : null, null)),
  };
}

registerBarItem({
  id: "lower.routes.tabs",
  bar: "lower",
  zone: "middle",
  order: 10,
  label: "Routes tabs",
  view: "routes",
  render: RoutesTabs,
  foldAs: { step: FOLD.lowerMiddle, to: "menu" },
  menuEntry: tabsMenuEntry,
});

// ---- the Canvas -----------------------------------------------------------------

/** The Canvas: the Overview as it was, prefs and all. Also the Canvas's own
 * window (popout/ViewApp). Its code comes with the pages that load on first
 * open (lazyPages.ts, lib/pagesChunk; SPEC §7.2): the network panel shows
 * the chunk arrive on the first visit. */
export function CanvasView() {
  const pages = usePagesChunk(true);
  if (!pages) return <div className="rp-canvas-wait" aria-busy="true" aria-label="Opening the Canvas" />;
  const { SkyView } = pages;
  return <SkyView />;
}

// ---- Saved --------------------------------------------------------------------

/** The saved routes: the list and the list editor (RouteEditor, T-043). */
function SavedTab() {
  const savedId = useRoutesTab((s) => s.savedId);
  return <SavedRoutes picked={savedId} onPick={(id) => openRoutes("saved", { id })} />;
}

// ---- Running ------------------------------------------------------------------

/** Everything that works or starts without you, with its Stop (T-184). */
function RunningTab() {
  return <RunningByItself />;
}

// ---- the page -----------------------------------------------------------------

/** The main area while Routes is open (App renders it for the `routes` and
 * `sky` views). */
export function RoutesPage() {
  const view = useUi((s) => s.view);
  const tab = useRoutesTab((s) => s.tab);
  const counts = useTabCounts();
  const barHasTabs = useBarTabs((s) => s.up > 0);
  return <RoutesPageView on={currentRoutesTab(view, tab) ?? "saved"} counts={barHasTabs ? undefined : counts} />;
}

/** The page as drawn on one tab; with `counts`, the tabs at its top (for
 * when the lower bar has folded its own away). */
export function RoutesPageView({ on, counts }: { on: RoutesTab; counts?: Record<RoutesTab, number | null> }) {
  return (
    <div id="routes-page" className={"rp-page rp-on-" + on} data-tab={on}>
      {counts && (
        <div className="rp-page-tabs">
          <RoutesTabStrip on={on} counts={counts} />
        </div>
      )}
      {on === "canvas" ? (
        <CanvasView />
      ) : (
        // The page's main area (the Canvas brings its own <main>): a key that
        // opens Routes lands focus here, and a screen reader can jump to it.
        <main className="rp-body" aria-label="Routes">
          {/* The view's one h1 (SPEC §15.1): the tabs above say the rest. */}
          <h1 className="mf-sr-only">Routes</h1>
          {on === "running" ? <RunningTab /> : <SavedTab />}
        </main>
      )}
    </div>
  );
}

