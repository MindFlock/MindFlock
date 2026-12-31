/** Places in the URL (SPEC §14.1): the surfaces — New, Incoming, Schedule
 * and Settings each get a hash (#new, #incoming/tickets, #schedule,
 * #settings/accounts), so browser Back closes the open one instead of leaving
 * the app, and a link opens it — and the main area's view under them. The
 * store's openDialog and view stay the one truth; this only mirrors them into
 * history and back.
 *
 *   open a surface        push one history entry with its hash
 *   switch to another     replace that entry (Back still goes to the view)
 *   close it in the app   step back over our entry (or strip the hash)
 *   Back / Forward        close / open whatever the hash now says
 *
 * Only these: a commit dialog or the palette is a moment, not a place.
 *
 * The views (the lower bar's tabs): `#terminals` (no hash still = Terminals);
 * the Routes page's tabs (components/routes/RoutesPage) `#routes` (Saved),
 * `#routes/saved/<id>`, `#routes/running` and `#routes/canvas` — the sky —
 * with `#routes/canvas/<title>` the sky on that session alone; `#needs-you`,
 * with `#needs-you/<title>` started on that session's card; Projects'
 * `#projects[/<id>[/finish-line/<point>|/tell/<person>]]`
 * (components/projects/address) and its Numbers tab, Reports'
 * `#reports[/<tab>]` and `#reports/work/<project>` (components/reports/address). A view switch
 * replaces the entry rather than pushing one (Back is for leaving a surface,
 * not for undoing a toggle); closing a surface lands back on the view's hash.
 *
 * Old forms still land, and are said in the new form from then on:
 * `#sky[/<title>]` → `#routes/canvas[/<title>]`; `#decisions[/<title>]` →
 * `#needs-you[/<title>]`; `#intake/<tab>` → `#incoming/<tab>` (Incoming is
 * a view of its own, drawn as a page: `#incoming`, `#incoming/scheduled`);
 * `#new/incoming` → `#incoming`; `#templates` → `#schedule`; `#new/ideas`
 * → `#your-list` (Needs you › Your list, where Ideas are a section, T-054).
 *
 * The Flights dialog is retired; its links still land (lib/flights
 * legacyFlightsRoute) and are rewritten in place to where they landed:
 * `#flights`, `#flights/sky/<title>`, `#flights/board` → `#routes/canvas…`;
 * `#flights/flyways[/<id>]` → the sky with the flyway shelf open;
 * `#flights/sources/<x>` → `#incoming/<x>`; `#flights/checklists` → the
 * Behaviors board (`#behaviors`); `#flights/checklists/<b>` → that branch's
 * behaviors in the Sky (`#routes/canvas`: its plan id is not known until the plans
 * load); `#flights/schedule` → `#schedule`.
 *
 * `#behaviors` / `#behaviors/<plan id>` (docs/behaviors.md §4) is a Sky
 * link, not a surface: it switches to the Sky and asks for the board or
 * that plan's card (lib/behaviorsFocus `openBehaviors`), and stays the
 * address until the view moves.
 *
 * Verify is not a surface any more (it is a stop on the route): an old
 * `#verify` link asks for the next behaviors that need you, `#verify/<branch>`
 * for that branch's, and both are rewritten in place to `#behaviors` (the
 * branch's plan id is not known until the plans load). */

import { useUi, type DialogName, type MainView } from "../state/store";
import { behaviorsHash, openBehaviors, parseBehaviorsHash, type BehaviorsTarget } from "./behaviorsFocus";
import { legacyFlightsRoute } from "./flights";
import { leftHome, wentElsewhere } from "./wentElsewhere";
import type { SkyMode } from "./skyLayout";
import { openRoutes, parseRoutesHash, routesHash, routesViewHash, useRoutesTab, type RoutesTab } from "../components/routes/RoutesPage";
import { openReports, parseReportsHash, reportsViewHash, useReportsTab, type ReportsAddress } from "../components/reports/address";
import { openProjects, parseProjectsHash, projectsViewHash, useProjectsAt, type ProjectsAddress } from "../components/projects/address";
import { awayHash, awayViewHash, parseAwayHash, setAwayFilter, subscribeAwayFilter, type AwayFilter } from "../components/decisions/AwayStrip";

const BY_HASH: Record<string, DialogName> = {
  new: "new-session",
  incoming: "intake",
  // Incoming's name before 1.0 (SPEC §14.1): an old link still lands.
  intake: "intake",
  todo: "todo",
  settings: "settings",
  // The Schedule window's links (and Templates', its name before): they land
  // on Incoming › Scheduled (T-055), rewritten by parseHash below.
  schedule: "schedule",
  templates: "schedule",
};
const BY_DIALOG: Partial<Record<DialogName, string>> = {
  ...Object.fromEntries(Object.entries(BY_HASH).map(([h, d]) => [d, h])),
  intake: "incoming",
  // Never held by the store (it opens Incoming › Scheduled), but a door that
  // asks for it is said as where it lands.
  schedule: "schedule",
  templates: "schedule",
};

export interface Surface {
  name: DialogName;
  target: string | null;
}

/** The hash for an open dialog, or "" when it isn't a surface. The target
 * (a Settings screen, an Incoming tab) rides after a slash; what follows
 * Incoming's "scheduled:" (the run a card opened it on, "new" = hand back to
 * New) is internal and left out: the address is `#incoming/scheduled`. */
export function hashFor(name: DialogName | null, target: string | null): string {
  const h = name ? BY_DIALOG[name] : undefined;
  if (!h) return "";
  // Settings' places keep their slashes (`#settings/health/logs`, SPEC §9.1).
  const enc = h === "settings" ? target?.split("/").map(encodeURIComponent).join("/") : target && encodeURIComponent(target);
  if ((h === "incoming" && target?.startsWith("scheduled:")) || h === "schedule") return "#incoming/scheduled";
  const t = target ? "/" + enc : "";
  return "#" + h + t;
}

/** What a hash asks for, or null for none / not ours. */
export function parseHash(hash: string): Surface | null {
  const m = /^#([a-z-]+)(?:\/(.*))?$/.exec(hash || "");
  if (!m || !BY_HASH[m[1]]) return null;
  // New's Incoming tab before 1.0: Incoming is a view of its own (T-053).
  if (m[1] === "new" && m[2] === "incoming") return { name: "intake", target: null };
  // New's Scheduled tab before 1.0, and the Schedule window: Incoming ›
  // Scheduled (T-055).
  if (m[1] === "new" && m[2] === "scheduled") return { name: "intake", target: "scheduled" };
  // New's Ideas before 1.0: Ideas are a section of Your list (a view hash).
  if (m[1] === "new" && m[2] === "ideas") return null;
  let target: string | null = null;
  if (m[2]) {
    try {
      target = decodeURIComponent(m[2]);
    } catch {
      target = null;
    }
  }
  return { name: BY_HASH[m[1]], target };
}

/** An old `#flights[/…]` link's target ("" for a bare `#flights`), or null
 * when the hash is not one. */
export function parseFlightsHash(hash: string): string | null {
  const m = /^#flights(?:\/(.*))?$/.exec(hash || "");
  if (!m) return null;
  try {
    return m[1] ? decodeURIComponent(m[1]) : "";
  } catch {
    return "";
  }
}

/** Terminals' hash. */
export const TERMINALS_HASH = "#terminals";
/** Needs you's hash; `#needs-you/<title>` starts on that session's card. */
export const NEEDS_YOU_HASH = "#needs-you";

/** Needs you › Your list (Ideas among it): `#your-list`. */
export const YOUR_LIST_HASH = "#your-list";

/** Needs you started on one session's card: `#needs-you/<title>`. */
export function needsYouHash(focus = ""): string {
  return NEEDS_YOU_HASH + (focus ? "/" + encodeURIComponent(focus) : "");
}

/** The view's own hash: `#terminals` for the grid, `#needs-you`, the Routes
 * page's tab (`#routes`, `#routes/running`…), or for the Canvas
 * `#routes/canvas`, or `#routes/canvas/<title>` on the focused session
 * alone. */
export function viewHash(s: { view: MainView; skyMode: SkyMode; focused: string | null }): string {
  if (s.view === "decisions") return awayViewHash() || NEEDS_YOU_HASH;
  if (s.view === "routes") return routesViewHash();
  if (s.view === "reports") return reportsViewHash();
  if (s.view === "projects") return projectsViewHash();
  if (s.view !== "sky") return TERMINALS_HASH;
  return routesHash({ tab: "canvas", title: s.skyMode === "one" && s.focused ? s.focused : undefined });
}

/** What a view hash asks for. */
export type ViewTarget =
  | { view: "grid"; focus: "" }
  | { view: "sky" | "decisions"; focus: string; page?: "your-list"; away?: AwayFilter }
  | { view: "routes"; focus: ""; tab: Exclude<RoutesTab, "canvas">; id?: string }
  | { view: "reports"; focus: ""; at: ReportsAddress }
  | { view: "projects"; focus: ""; at: ProjectsAddress };

/** A view hash: `#terminals` → the grid; `#routes/canvas[/<title>]` (or an
 * old `#sky[/<title>]`) → the sky on `focus` ("" = all); `#routes`,
 * `#routes/saved/<id>`, `#routes/running` → that tab of the Routes page;
 * `#needs-you[/<title>]` (or an old `#decisions[/<title>]`) → Needs you,
 * started on that session's card. */
export function parseViewHash(hash: string): ViewTarget | null {
  if (hash === TERMINALS_HASH) return { view: "grid", focus: "" };
  const rep = parseReportsHash(hash);
  if (rep) return { view: "reports", focus: "", at: rep };
  const proj = parseProjectsHash(hash);
  if (proj) return { view: "projects", focus: "", at: proj };
  const r = parseRoutesHash(hash);
  if (r) {
    if (r.tab === "canvas") return { view: "sky", focus: r.title || "" };
    return r.id ? { view: "routes", focus: "", tab: r.tab, id: r.id } : { view: "routes", focus: "", tab: r.tab };
  }
  if (hash === YOUR_LIST_HASH || hash === "#new/ideas") return { view: "decisions", focus: "", page: "your-list" };
  // While you were away's filters (components/decisions/AwayStrip).
  const away = parseAwayHash(hash);
  if (away) return { view: "decisions", focus: "", away };
  const d = /^#(?:needs-you|decisions)(?:\/(.*))?$/.exec(hash || "");
  if (d) {
    try {
      return { view: "decisions", focus: d[1] ? decodeURIComponent(d[1]) : "" };
    } catch {
      return { view: "decisions", focus: "" };
    }
  }
  const m = /^#sky(?:\/(.*))?$/.exec(hash || "");
  if (!m) return null;
  let focus = "";
  try {
    focus = m[1] ? decodeURIComponent(m[1]) : "";
  } catch {
    focus = "";
  }
  return { view: "sky", focus };
}

/** The address a view hash reads once it has landed: Needs you started on
 * a session keeps saying so (an old `#decisions/<title>` in the new form);
 * any other view says itself. */
export function landedViewHash(v: ViewTarget, now: string): string {
  if (v.view === "decisions" && v.page === "your-list") return YOUR_LIST_HASH;
  if (v.view === "decisions" && v.away) return awayHash(v.away);
  return v.view === "decisions" && v.focus ? needsYouHash(v.focus) : now;
}

/** Land on what a view hash asks for. */
function showView(v: ViewTarget) {
  if (v.view === "grid") useUi.getState().setView("grid");
  else if (v.view === "routes") openRoutes(v.tab, { id: v.id || "" });
  else if (v.view === "reports") openReports(v.at.tab, { project: v.at.project || "" });
  else if (v.view === "projects") openProjects(v.at);
  else if (v.view === "decisions" && v.page === "your-list") useUi.getState().openDecisions({ tab: "todo" });
  else if (v.view === "decisions" && v.away) {
    setAwayFilter(v.away);
    useUi.getState().openDecisions({ target: "" });
  }
  else if (v.view === "decisions") {
    setAwayFilter(null);
    useUi.getState().openDecisions(v.focus ? { target: v.focus } : {});
  }
  else useUi.getState().showSky(v.focus);
}

/** A `#behaviors[/<plan id>]` link's target — or an old `#verify[/<branch>]`
 * one's — or null when the hash is neither. */
export function parseBehaviorsLink(hash: string): BehaviorsTarget | null {
  return /^#(?:behaviors|verify)(?:\/|$)/.test(hash || "") ? parseBehaviorsHash(hash) : null;
}

/** The address a behaviors link reads once it has landed: a `#behaviors…`
 * link keeps its own; an old `#verify…` one reads `#behaviors`. */
export function behaviorsAddress(hash: string): string {
  return /^#verify(?:\/|$)/.test(hash || "") ? behaviorsHash() : hash;
}

/** The address an old `#flights/<old>` link reads once it has landed: the
 * board's `#behaviors` for a bare `checklists`, else what the store shows. */
function landedHash(old: string): string {
  const r = legacyFlightsRoute(old);
  if (r.to === "sky" && r.behaviors?.board) return behaviorsHash();
  return urlHash(useUi.getState());
}

/** Everything the URL says right now: the open surface's hash, else the
 * view's. */
const urlHash = (s: Parameters<typeof viewHash>[0] & { openDialog: DialogName | null; dialogTarget: string | null }) =>
  hashFor(s.openDialog, s.dialogTarget) || viewHash(s);

/** Whether this page load is the person's reload (not a link, not Back). */
export function wasReload(win: Window = window): boolean {
  try {
    const nav = win.performance?.getEntriesByType?.("navigation")?.[0] as PerformanceNavigationTiming | undefined;
    return nav?.type === "reload";
  } catch {
    return false;
  }
}

/** Wire the store to the URL; returns the unhook. */
export function installSurfaceHash(win: Window = window): () => void {
  const hist = win.history;
  const loc = win.location;
  // Whether the current history entry is one WE pushed for an open surface
  // (then closing it in the app steps back over it).
  let pushed = false;
  // A Back we triggered ourselves: its popstate must not re-close anything.
  let stepping = false;
  // A close waits one microtask before stepping back: a dialog that closes and
  // opens the next surface in the same tick (Schedule handing back to New)
  // is a switch, and a back() racing a pushState would lose the new entry.
  let pendingClose = false;
  const urlWith = (hash: string) => loc.pathname + loc.search + hash;

  const replace = (hash: string) => {
    try {
      hist.replaceState(null, "", urlWith(hash));
    } catch {
      /* a sandboxed frame: the app still works */
    }
  };

  // A link (or a reload) that names a surface opens it — and an old one
  // (#flights/sources/tickets, #templates) is rewritten in place to where it
  // landed (#incoming/tickets, #incoming/scheduled), so Back from it closes rather than
  // re-opens. A view hash sets the view; no hash keeps the one this device
  // remembers.
  // A reload shows the page that was on screen, without the moment on top
  // (docs/qa/1.0-leaving-and-returning.md, rule 5): New is a dialog, and its
  // words are kept in its draft for the next + New, so a reload of #new
  // lands on the view under it. A link to #new still opens it.
  const named = parseHash(loc.hash);
  const reloadedNew = named?.name === "new-session" && wasReload(win);
  const first = reloadedNew ? null : named;
  const firstView = parseViewHash(loc.hash);
  const firstFlights = parseFlightsHash(loc.hash);
  const firstBehaviors = parseBehaviorsLink(loc.hash);
  if (firstView) showView(firstView);
  // The store routes the retired name (lib/flights legacyFlightsRoute).
  if (firstFlights !== null) useUi.getState().openDialogFor("flights", firstFlights);
  // A behaviors link keeps its address (an old #verify one is rewritten to
  // #behaviors).
  if (firstBehaviors) {
    openBehaviors(firstBehaviors);
    const at = behaviorsAddress(loc.hash);
    if (at !== loc.hash) replace(at);
  }
  if (first || firstView || firstFlights !== null || !loc.hash || reloadedNew) {
    if (first) useUi.getState().openDialogFor(first.name, first.target);
    const now =
      firstFlights !== null
        ? landedHash(firstFlights)
        : firstView && !first
          ? landedViewHash(firstView, urlHash(useUi.getState()))
          : urlHash(useUi.getState());
    if (now !== loc.hash && (now || loc.hash)) {
      try {
        hist.replaceState(null, "", urlWith(now));
      } catch {
        /* a sandboxed frame: the app still works */
      }
    }
  }

  const unsub = useUi.subscribe((s, prev) => {
    if (s.openDialog === prev.openDialog && s.dialogTarget === prev.dialogTarget) {
      // Only the view moved: it shows in the URL unless a surface owns it
      // (then closing that surface lands on the view's hash). Out of Home
      // (#home) it takes an entry of its own: Back is Home again.
      const v = viewHash(s);
      if (v === viewHash(prev) || hashFor(s.openDialog, s.dialogTarget) || pendingClose || stepping) return;
      if (v === loc.hash) return;
      // Home open large sits on the grid: #home says it (Back onto Home's
      // entry from another view switches to the grid under it).
      if (loc.hash === "#home" && v === TERMINALS_HASH && !leftHome()) return;
      if (!leftHome()) return replace(v);
      try {
        hist.pushState(null, "", urlWith(v));
      } catch {
        /* a sandboxed frame: the app still works */
      }
      return;
    }
    const want = hashFor(s.openDialog, s.dialogTarget);
    const had = hashFor(prev.openDialog, prev.dialogTarget);
    if (want === loc.hash) return; // a popstate (or the first load) did it
    try {
      if (want && !had && !pendingClose) {
        hist.pushState(null, "", urlWith(want));
        pushed = true;
      } else if (want) {
        pendingClose = false;
        hist.replaceState(null, "", urlWith(want));
      } else if (pushed) {
        pendingClose = true;
        queueMicrotask(() => {
          if (!pendingClose) return;
          pendingClose = false;
          pushed = false;
          stepping = true;
          try {
            hist.back();
          } catch {
            stepping = false;
          }
        });
      } else if (loc.hash && parseHash(loc.hash)) {
        hist.replaceState(null, "", urlWith(viewHash(s)));
      }
    } catch {
      /* a sandboxed frame can refuse history writes: the app still works */
    }
  });

  // Saved ⇄ Running (and the route picked on Saved) are the Routes page's own
  // state, not the store's: say them too, the way a view switch is said.
  const unsubTab = useRoutesTab.subscribe(() => {
    const s = useUi.getState();
    if (s.view !== "routes" || hashFor(s.openDialog, s.dialogTarget) || pendingClose || stepping) return;
    const v = viewHash(s);
    if (v !== loc.hash) replace(v);
  });

  // Reports' tab and Work's project are the page's own state too.
  const unsubReports = useReportsTab.subscribe(() => {
    const s = useUi.getState();
    if (s.view !== "reports" || hashFor(s.openDialog, s.dialogTarget) || pendingClose || stepping) return;
    const v = viewHash(s);
    if (v !== loc.hash) replace(v);
  });

  // Which project, and Tell, are Projects' own state too.
  const unsubProjects = useProjectsAt.subscribe(() => {
    const s = useUi.getState();
    if (s.view !== "projects" || hashFor(s.openDialog, s.dialogTarget) || pendingClose || stepping) return;
    const v = viewHash(s);
    if (v !== loc.hash) replace(v);
  });

  // While you were away's filter is the strip's own state too.
  const unsubAway = subscribeAwayFilter(() => {
    const s = useUi.getState();
    if (s.view !== "decisions" || hashFor(s.openDialog, s.dialogTarget) || pendingClose || stepping) return;
    const v = viewHash(s);
    if (v !== loc.hash) replace(v);
  });

  const onPop = () => {
    const ui = useUi.getState();
    if (stepping) {
      stepping = false;
      // Back over our surface's entry lands on the view it was opened from:
      // say the view as it is now. Opened from Home (#home), it lands on
      // Home again (components/home/homeOpen opens it on this popstate).
      const v = viewHash(ui);
      if (v !== loc.hash && loc.hash !== "#home") replace(v);
      return;
    }
    // The person's Back (or Forward) is a change of place: what is open
    // over the view (Home open large) gets out of the way (lib/wentElsewhere).
    wentElsewhere();
    const old = parseFlightsHash(loc.hash);
    if (old !== null) {
      // An old Flights link pasted into this tab: open where it lands, and
      // say that address instead.
      pushed = false;
      // A dialog's own address first, so opening it replaces rather than
      // pushes a second entry.
      const r = legacyFlightsRoute(old);
      if (r.to !== "sky" && r.to !== "flyways") replace(hashFor(r.to, r.target));
      ui.openDialogFor("flights", old);
      const now = landedHash(old);
      if (now !== loc.hash) replace(now);
      return;
    }
    const behaviors = parseBehaviorsLink(loc.hash);
    if (behaviors) {
      // Back / Forward onto a behaviors link (or one pasted into this tab):
      // fly there, and keep saying it (switching to the Sky rewrote it).
      const at = behaviorsAddress(loc.hash);
      pushed = false;
      openBehaviors(behaviors);
      if (loc.hash !== at) replace(at);
      return;
    }
    const want = parseHash(loc.hash);
    if (want) {
      // Forward onto a surface (or a link pasted into this tab).
      if (ui.openDialog !== want.name || ui.dialogTarget !== want.target) ui.openDialogFor(want.name, want.target);
      pushed = false;
    } else if (ui.openDialog && BY_DIALOG[ui.openDialog]) {
      // Back from a surface: close it, and keep the view you are in.
      pushed = false;
      const view = parseViewHash(loc.hash);
      ui.closeDialog();
      // … or a link typed over an open page (`#needs-you/<title>` while on
      // Incoming): it names a session or another view, so go there.
      if (view && loc.hash !== viewHash(useUi.getState())) {
        showView(view);
        const at = landedViewHash(view, viewHash(useUi.getState()));
        if (at !== loc.hash) replace(at);
        return;
      }
      const v = viewHash(useUi.getState());
      if (v !== loc.hash) replace(v);
    } else {
      // Back / Forward between views (or a #routes or #sky link pasted into this tab).
      const view = parseViewHash(loc.hash);
      if (view) {
        showView(view);
        const at = landedViewHash(view, viewHash(useUi.getState()));
        if (at !== loc.hash) replace(at);
      } else if (!loc.hash) ui.setView("grid");
    }
  };
  win.addEventListener("popstate", onPop);
  return () => {
    unsub();
    unsubTab();
    unsubReports();
    unsubProjects();
    unsubAway();
    win.removeEventListener("popstate", onPop);
  };
}
