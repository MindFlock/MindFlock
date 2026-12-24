/** The Routes page (SPEC §7.2): the lower bar's "Routes" view, with three
 * tabs: Saved · Running by itself · Canvas. In the code a route is a flight
 * (lib/flights); the page only ever says "route".
 *
 *   Saved     the saved routes: a list at the left, the picked one at the
 *             right (`#routes`, `#routes/saved/<id>`). A simple list for now;
 *             the editor comes with T-043.
 *   Running   every session on a route (`#routes/running`). A simple list for
 *             now; the full "Running by itself" page comes with T-045.
 *   Canvas    today's Overview (components/flights/SkyView), mounted
 *             unchanged with its prefs (`#routes/canvas`, `#routes/canvas/<title>`).
 *             Its code is a chunk of its own, fetched the first time the tab
 *             is opened (`CanvasView`).
 *
 * The tabs are not on the page: they sit in the lower bar's middle while
 * Routes is open (SPEC §5.1), registered below as the bar item
 * `lower.routes.tabs`. Until the shell mounts a lower bar (T-019), the page
 * draws that bar itself at its top (`StandInLowerBar`), so the tabs can be
 * reached; it stops the moment a real one is on screen.
 *
 * The views underneath: Saved and Running are the main view `routes`; the
 * Canvas is the main view `sky`, which every "Show in the Sky" door and the
 * Canvas's own window already speak. Which of Saved and Running the `routes`
 * view shows is this module's `useRoutesTab`. */

import { Suspense, lazy, useLayoutEffect, useMemo, useState } from "react";
import { create } from "zustand";
import { useUi } from "../../state/store";
import { useFlightPlans, useInstances } from "../../state/queries";
import { isLive, TRIGGER_LABEL, type FlightPlan } from "../../lib/flights";
import { selectSession } from "../../lib/sessionActions";
import type { Instance } from "../../api/types";
import { Bar, BarButton } from "../bars/BarItem";
import { FOLD, registerBarItem, type BarItemProps, type BarContext } from "../bars/registry";
import type { MenuItem } from "../ui/Menu";
import { AgentLogo } from "../ui/AgentLogo";
import { Button } from "../ui/Button";
import { Empty } from "../ui/Empty";
import { ProgressLine } from "./ProgressLine";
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
  running: "Everything that works or starts without you, with Stop on each row",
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

// ---- the tabs in the lower bar ----------------------------------------------

/** The rows each list tab shows, counted the same way the tab counts them. */
function onRoute(instances: readonly Instance[] | undefined): Instance[] {
  return (instances || []).filter((i) => !!i.flight && isLive(i.flight));
}

function useTabCounts(): Record<RoutesTab, number | null> {
  const { data: plans } = useFlightPlans();
  const { data: instances } = useInstances();
  return { saved: plans ? plans.length : null, running: onRoute(instances).length, canvas: null };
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
  const view = useUi((s) => s.view);
  const tab = useRoutesTab((s) => s.tab);
  return <RoutesTabStrip on={currentRoutesTab(view, tab)} counts={useTabCounts()} />;
}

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

/** Whether the shell has a lower bar of its own on screen. */
function shellLowerBar(): boolean {
  if (typeof document === "undefined") return false;
  return !!document.querySelector(".mf-bar--lower:not(.rp-standin)");
}

/** The lower bar, drawn by the page until the shell mounts one (T-019):
 * the same registry, so the tabs are the same item either way. */
function StandInLowerBar() {
  const session = useUi((s) => s.focused);
  const [shellHasOne, setShellHasOne] = useState(shellLowerBar);
  useLayoutEffect(() => setShellHasOne(shellLowerBar()), []);
  if (shellHasOne) return null;
  return <Bar name="lower" ctx={{ view: "routes", session }} className="rp-standin" />;
}

// ---- the Canvas -----------------------------------------------------------------

/** Today's Overview, fetched the first time it is shown: its code is a chunk
 * of its own (SPEC §7.2; the network panel shows it arrive on the tab). */
const LazySky = lazy(() => import("../flights/SkyView").then((m) => ({ default: m.SkyView })));

/** The Canvas: the Overview as it was, prefs and all. Also the Canvas's own
 * window (popout/ViewApp). */
export function CanvasView() {
  return (
    <Suspense fallback={<div className="rp-canvas-wait" aria-busy="true" aria-label="Opening the Canvas" />}>
      <LazySky />
    </Suspense>
  );
}

// ---- Saved --------------------------------------------------------------------

/** What starts a route, in the list's words ("By hand", "On a schedule"…). */
export function startsWords(p: Pick<FlightPlan, "trigger">): string {
  const k = p.trigger?.kind;
  if (!k) return TRIGGER_LABEL.manual;
  if (k === "schedule") return "On a schedule";
  return TRIGGER_LABEL[k] ?? TRIGGER_LABEL.manual;
}

function stopsWords(n: number): string {
  return n === 1 ? "1 stop" : n + " stops";
}

function SavedTab() {
  const { data: plans, isLoading } = useFlightPlans();
  const { data: instances } = useInstances();
  const savedId = useRoutesTab((s) => s.savedId);
  const list = plans || [];
  const picked = list.find((p) => p.id === savedId) || list[0] || null;
  const runningOn = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of onRoute(instances)) {
      const name = i.flight?.plan_name || "";
      m.set(name, (m.get(name) || 0) + 1);
    }
    return m;
  }, [instances]);

  if (plans === null) {
    return <Empty icon="route" title="Routes are not available" line="This server has no routes." />;
  }
  if (!isLoading && !list.length) {
    return <Empty icon="route" title="No saved routes yet" line="A route is the list of stops a session goes through after its agent is done." />;
  }
  return (
    <div className="rp-saved">
      <nav className="rp-list" aria-label="Saved routes">
        {list.map((p) => {
          const n = runningOn.get(p.name) || 0;
          const on = picked?.id === p.id;
          return (
            <button
              key={p.id}
              type="button"
              className={"rp-item" + (on ? " rp-item-on" : "")}
              aria-current={on ? "true" : undefined}
              onClick={() => openRoutes("saved", { id: p.id })}
            >
              <span className="rp-item-name">{p.name}</span>
              <span className="rp-item-sub">
                {[startsWords(p), stopsWords(p.steps.length), n ? n + " running" : ""].filter(Boolean).join(" · ")}
              </span>
            </button>
          );
        })}
      </nav>
      <section className="rp-col" aria-label={picked ? picked.name : "Saved route"}>
        {picked && (
          <>
            <h1 className="rp-title">{picked.name}</h1>
            {picked.description && <p className="rp-line">{picked.description}</p>}
            <p className="rp-sub">
              {startsWords(picked)} · {stopsWords(picked.steps.length)}
            </p>
            {picked.steps.length > 0 && (
              <ProgressLine size="full" plan={{ name: picked.name, steps: picked.steps }} className="rp-route-line" />
            )}
          </>
        )}
      </section>
    </div>
  );
}

// ---- Running ------------------------------------------------------------------

function RunningTab() {
  const { data: instances } = useInstances();
  const rows = onRoute(instances);
  return (
    <section className="rp-col rp-running" aria-label="Running by itself">
      <h1 className="rp-title">
        Running by itself <span className="rp-count">{rows.length}</span>
      </h1>
      <p className="rp-line">Everything that works or starts without you, on all your computers.</p>
      {rows.length === 0 ? (
        <Empty icon="route" title="No session is on a route" line="Pick a route where work starts, or on a pane." />
      ) : (
        <>
          <h2 className="rp-group">
            On a route <span className="rp-count">{rows.length}</span>
          </h2>
          <ul className="rp-rows">
            {rows.map((i) => (
              <li key={i.title} className="rp-row">
                <AgentLogo agent={i.program} size={16} />
                <span className="rp-row-name">{i.title}</span>
                <span className="rp-row-route">{i.flight?.plan_name}</span>
                <ProgressLine size="strip" row={i.flight} className="rp-row-line" />
                <Button
                  size="sm"
                  variant="quiet"
                  onClick={() => {
                    selectSession(i.title);
                    useUi.getState().setView("grid");
                  }}
                >
                  Open
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

// ---- the page -----------------------------------------------------------------

/** The main area while Routes is open (App renders it for the `routes` and
 * `sky` views). */
export function RoutesPage() {
  const view = useUi((s) => s.view);
  const tab = useRoutesTab((s) => s.tab);
  return <RoutesPageView on={currentRoutesTab(view, tab) ?? "saved"} />;
}

/** The page as drawn on one tab. */
export function RoutesPageView({ on }: { on: RoutesTab }) {
  return (
    <div id="routes-page" className={"rp-page rp-on-" + on} data-tab={on}>
      <StandInLowerBar />
      {on === "canvas" ? (
        <CanvasView />
      ) : (
        <div className="rp-body">{on === "running" ? <RunningTab /> : <SavedTab />}</div>
      )}
    </div>
  );
}

