/** The main area's views and every way between them (SPEC §5.1, the lower
 * bar; docs/web-ui.md "Two views: Terminals and Overview").
 *
 * The lower bar reads the views as the product's loop: Incoming › Routes ›
 * Needs you, then Terminals. In the store (`useUi.view`) they are:
 *
 *   grid       Terminals: the panes
 *   routes     the Routes page's Saved and Running tabs
 *   sky        the Routes page's Canvas (the Overview, drawn as lines)
 *   decisions  Needs you
 *
 * Incoming and Settings are pages too, but each is drawn OVER the view
 * under it (the store's `openDialog` is "intake" / "settings"). So every
 * door to a view here leaves them first (leavePageOver): before, Reports'
 * tab, Alt+R onto Routes already under Incoming, and the keys behind either
 * page changed the view under it and left the page on top, so nothing moved.
 *
 * The Canvas is the grid drawn another way: the same sessions, the same
 * focused one (`useUi.focused` is the only selection either view has), the
 * same open tab per session (`lastTab`). Switching keeps all of that; this
 * module only flips `useUi.view` and makes the flip from the grid to the
 * Canvas look like one picture turning into the other:
 *
 *   setView / toggleView   the lower bar's tabs, Ctrl+Y, the palette
 *   openRoutesView         Alt+R and the lower bar's Routes tab
 *   showInSky              a session's "Show in the Sky": the Canvas on it alone
 *   newSession             Ctrl/Alt+N and the upper bar's + New: the New dialog
 *                          in the grid, a new-session card mid-Canvas there
 *
 * The transition (installViewFlip): the store change is seen synchronously,
 * before React paints the other view, so each session's rectangle on screen
 * (its pane, or its line) is measured then; once the other view has laid out,
 * a ghost of each flies from the old rectangle to the new one (~250 ms) while
 * the new view fades in. `prefers-reduced-motion`: neither. Terminals are
 * never re-attached: they live in lib/terminals' registry, and a pane that
 * mounts again (in the other view) adopts the same xterm. */

import { pageShown, useUi, type MainView } from "../state/store";
import { motionReduced } from "./motion";
import { openHomeNew } from "../components/home/homeOpen";
import { topBoxNew } from "./topBoxOpen";
import { wentElsewhere } from "./wentElsewhere";

/** The views Ctrl+Y steps through, in the lower bar's order: Terminals →
 * Routes → Needs you (SPEC §14.2). */
export const VIEWS: readonly MainView[] = ["grid", "routes", "decisions"];

/** A view's name on screen (the lower bar's tab words). Labels only: the
 * ids ("grid", "sky", "decisions") and the saved `view` setting keep their
 * old names, so saved layouts don't break; the hashes say the new words
 * (lib/surfaceHash). */
export const viewLabel = (v: MainView) =>
  v === "sky" ? "Canvas" : v === "routes" ? "Routes" : v === "decisions" ? "Needs you" : v === "projects" ? "Projects" : v === "reports" ? "Numbers" : "Terminals";

/** The name a view had before 1.0 (SPEC §14.4 "What moved"), said once in
 * its tooltip so people who learned the old word still find it; the palette
 * and the voice catalog keep it as a search word. */
export const VIEW_WAS: Partial<Record<MainView, string>> = { sky: "the Overview", decisions: "Decisions" };

/** A view's name for a tooltip's head: "Canvas (was the Overview)". */
export const viewTitleName = (v: MainView) => viewLabel(v) + (VIEW_WAS[v] ? " (was " + VIEW_WAS[v] + ")" : "");

/** A view's name inside a sentence: "Go to the Canvas", "Go to Terminals". */
export const viewPhrase = (v: MainView) => (v === "sky" ? "the Canvas" : viewLabel(v));

/** The tabs' and the palette's words for a view. */
export const VIEW_BLURB: Record<MainView, string> = {
  grid: "Every agent's terminal and tabs, side by side, to talk to it directly",
  routes: "Your saved routes, what runs by itself, and the Canvas",
  sky: "Every task as a line on one map: where each one is, and what comes next",
  decisions: "Everything that waits on you, one card at a time or as a list",
  projects: "Each piece of work and its finish line: which one is slipping, and why",
  reports: "Projects' numbers: merged, sent back, usage and what couldn't be done",
};

/** The pages drawn over the view (store `openDialog`), not dialogs. */
const PAGES_OVER = new Set(["intake", "settings"]);

/** Whether Incoming or Settings is the page on screen. */
export function pageOverOpen(): boolean {
  return PAGES_OVER.has(useUi.getState().openDialog || "");
}

/** The page a person sees: Incoming or Settings when one is up, else the
 * view under it. The lower bar's tabs, the keys that toggle a view and the
 * top box's "Go to …" rows ask this, not the view alone. */
export function shownPage(): MainView | "incoming" | "settings" {
  const s = useUi.getState();
  // Under a dialog opened over it, the page is still the one you are on.
  const page = pageShown(s)?.name;
  if (page === "intake") return "incoming";
  if (page === "settings") return "settings";
  return s.view;
}

/** Leave Incoming or Settings, if one is up: a door to a view goes there. */
export function leavePageOver(): void {
  if (pageOverOpen()) useUi.getState().closeDialog();
}

export function setView(v: MainView) {
  // A tab is a place, the one on screen too: whatever is open over it
  // (Home open large) gets out of the way (lib/wentElsewhere).
  wentElsewhere();
  leavePageOver();
  // Into Needs you from elsewhere: a plain door — it starts at the oldest
  // card of the first group (SPEC §6.6), like the lower bar's tab.
  if (v === "decisions" && useUi.getState().view !== "decisions") return useUi.getState().openDecisions({ target: "", resume: true });
  useUi.getState().setView(v);
}

/** The views Ctrl+Y steps through, in the loop's order (SPEC §5.1:
 * Terminals → Routes → Needs you, then Terminals again). The Canvas is a
 * tab of Routes, so from it the next view is Needs you. */
export function nextView(v: MainView): MainView {
  return v === "grid" ? "routes" : v === "routes" || v === "sky" ? "decisions" : "grid";
}

/** Alt+R and the lower bar's Routes tab: the Routes page, on the tab it was
 * last on (the Canvas counts: it is a tab of Routes). Already there: stay. */
export function openRoutesView() {
  leavePageOver();
  const v = useUi.getState().view;
  if (v === "routes" || v === "sky") return;
  setView("routes");
}

/** Ctrl+Y: the next view of the cycle. */
export function toggleView() {
  // From Incoming (the loop's first stop) the next is Routes; from Settings,
  // the view after the one under it.
  const shown = shownPage();
  setView(shown === "incoming" ? "routes" : nextView(useUi.getState().view));
}

/** The sky on one session alone ("This session") — selects it, like
 * clicking its row. */
export function showInSky(title: string) {
  useUi.getState().showSky(title);
}

// --- The sky's own hooks (SkyView registers them while mounted) ---------------

export interface SkyHost {
  /** Open a new-session card in the middle of the view. */
  newHere(): void;
  /** Laid out and fitted: line rectangles can be read. */
  ready(): boolean;
  /** Each drawn line's rectangle on screen (client px). */
  lineRects(): Map<string, Box>;
}

let _sky: SkyHost | null = null;

export function registerSkyHost(h: SkyHost): () => void {
  _sky = h;
  return () => {
    if (_sky === h) _sky = null;
  };
}

/** Ctrl/Alt+N, + New and the empty states: in the sky, a card where you are
 * looking (the sky's New dialog); anywhere else, a phone-narrow window too,
 * Home's field with New session chosen (its Options is the dialog's full
 * form). */
export function newSession() {
  const s = useUi.getState();
  // Ctrl+P open: New in the box itself, the terminal still in sight.
  if (s.openDialog === "palette" && topBoxNew.now) return topBoxNew.now();
  if (s.view === "sky" && !s.narrow && _sky && !s.openDialog) _sky.newHere();
  else openHomeNew();
}

// --- The transition --------------------------------------------------------------

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** How long a ghost flies; the incoming view's fade is shorter (Sky.css). */
export const FLIP_MS = 250;
const MAX_GHOSTS = 12;

export function reducedMotion(): boolean {
  return motionReduced();
}

const boxOf = (r: DOMRect): Box => ({ x: r.left, y: r.top, w: r.width, h: r.height });
const visible = (b: Box) =>
  b.w > 4 && b.h > 4 && b.x + b.w > 0 && b.y + b.h > 0 && b.x < (window.innerWidth || 0) && b.y < (window.innerHeight || 0);

/** Each session pane's rectangle in the grid, by title. */
export function paneRects(root: ParentNode = document): Map<string, Box> {
  const out = new Map<string, Box>();
  for (const el of root.querySelectorAll<HTMLElement>(".pane[data-title]")) {
    const t = el.getAttribute("data-title") || "";
    if (t && !t.startsWith("\u0000")) out.set(t, boxOf(el.getBoundingClientRect()));
  }
  return out;
}

/** The pairs to fly: sessions on screen in both views, the focused one first
 * (it is the one the eye follows), capped. Pure, for the test. */
export function flipPairs(from: Map<string, Box>, to: Map<string, Box>, focused: string | null, max = MAX_GHOSTS): Array<{ title: string; from: Box; to: Box }> {
  const titles = [...from.keys()].filter((t) => to.has(t) && visible(from.get(t)!) && visible(to.get(t)!));
  titles.sort((a, b) => (a === focused ? -1 : b === focused ? 1 : 0));
  return titles.slice(0, max).map((title) => ({ title, from: from.get(title)!, to: to.get(title)! }));
}

function fly(pairs: ReturnType<typeof flipPairs>, focused: string | null) {
  for (const p of pairs) {
    const g = document.createElement("div");
    g.className = "view-ghost" + (p.title === focused ? " is-focused" : "");
    g.setAttribute("aria-hidden", "true");
    const at = (b: Box) => ({ left: b.x + "px", top: b.y + "px", width: b.w + "px", height: b.h + "px" });
    Object.assign(g.style, at(p.from));
    document.body.appendChild(g);
    const done = () => g.remove();
    if (typeof g.animate !== "function") {
      done();
      continue;
    }
    const a = g.animate([{ ...at(p.from), opacity: 0.9 }, { ...at(p.to), opacity: 0 }], { duration: FLIP_MS, easing: "cubic-bezier(.2,.7,.2,1)" });
    a.onfinish = done;
    a.oncancel = done;
  }
}

/** Wait (a frame at a time, up to ~20) until `ok()`, then run `go`. */
function whenReady(ok: () => boolean, go: () => void, frames = 20) {
  const step = (left: number) => {
    if (ok()) go();
    else if (left > 0) requestAnimationFrame(() => step(left - 1));
  };
  requestAnimationFrame(() => step(frames));
}

/** The grid's own scroll, kept across a trip to the sky. */
let gridScroll = 0;

/** Watch the store for a view switch and play it; returns the unhook. */
export function installViewFlip(): () => void {
  return useUi.subscribe((s, prev) => {
    if (s.view === prev.view || typeof document === "undefined") return;
    const toSky = s.view === "sky";
    const grid = document.getElementById("grid");
    if (toSky && grid) gridScroll = grid.scrollTop;
    const calm = reducedMotion();
    // Measured NOW: React has not painted the other view yet.
    const from = calm ? new Map<string, Box>() : toSky ? paneRects() : _sky?.lineRects() || new Map<string, Box>();
    // The fade starts on the next frame — the incoming view is committed by
    // then but not painted, and the outgoing one is gone (adding it now would
    // fade the old view in for a frame first).
    requestAnimationFrame(() => {
      if (calm) return;
      document.body.classList.add("view-switch");
      setTimeout(() => document.body.classList.remove("view-switch"), FLIP_MS + 40);
    });
    whenReady(
      () => (toSky ? !!_sky?.ready() : !!document.getElementById("grid")),
      () => {
        if (!toSky) {
          const g = document.getElementById("grid");
          if (g && gridScroll) g.scrollTop = gridScroll;
        }
        if (calm || !from.size) return;
        const to = toSky ? _sky?.lineRects() || new Map<string, Box>() : paneRects();
        fly(flipPairs(from, to, useUi.getState().focused), useUi.getState().focused);
      }
    );
  });
}
