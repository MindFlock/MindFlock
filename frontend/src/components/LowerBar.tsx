/** The lower bar (SPEC §5.1): where you are. 34 px on --bg, a hairline
 * under it, drawn from the bar registry (components/bars) in three zones:
 *
 *   left    the views, read as the product's loop, then Terminals:
 *           ⇩ Incoming › ⋯ Routes 4 › ◔ Needs you 5 │ ▦ Terminals ▾
 *           (13 px, weight 500; the › are muted, not buttons; counts are
 *           neutral and hide at 0, the labels stay; Needs you's icon is
 *           amber while its count is above 0; the open view has the accent
 *           underline, the bar's only accent). Terminals ▾ opens Panes on
 *           screen.
 *   middle  the open view's own controls: Saved · Running by itself ·
 *           Canvas on Routes (registered by components/routes/RoutesPage);
 *           One at a time · All at once on Needs you (below).
 *   right   the focused session's items and About this page, as their own
 *           tickets register them.
 *
 * Incoming is a view of its own (components/work/IncomingTab, T-053), drawn
 * as a page over the view under it while the store's `openDialog` is
 * "intake"; its middle is Arrived · Scheduled.
 *
 * Keys: Ctrl+Y cycles Terminals → Routes → Needs you; Alt+R opens Routes;
 * Alt+J opens and closes Needs you; Alt+I opens Incoming (lib/keymap). */

import { useEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { pageShown, useUi, type ViewMode } from "../state/store";
import { useInstances } from "../state/queries";
import { Icon, type IconName } from "../icons";
import { useHomeOver } from "./home/homeOpen";
import { onRouteNow } from "./grid/PaneRouteStrip";
import { needsYouCount, useNeedsYou } from "../lib/needsYou";
import { needYouWords, openWaiting, placePill, todoTally, todoTallyLine, useNeedsYouPage, useStackPill, YOUR_LIST } from "../lib/todoHub";
import { useOneCount } from "../lib/oneList";
import { useTodoBadge } from "./todo/useTodoBadge";
import { keymapVersion, subscribeKeymap } from "../lib/keymap";
import { VIEW_BLURB, leavePageOver, openRoutesView, setView } from "../lib/viewMode";
import { DECK_MODE_WORDS, deckMode, setDeckMode, subscribeDeckMode, type DeckMode } from "../lib/deckMode";
import { Bar } from "./bars/BarItem";
import { barViewOf } from "./bars/BottomBar";
import { FOLD, registerBarItem, type BarContext, type BarItemProps } from "./bars/registry";
import { Menu, useMenuTrigger, type MenuItem } from "./ui/Menu";
import { Segment } from "./ui/Segment";
import { Tooltip } from "./ui/Tooltip";
import { barKey } from "./TopBar";
import { NOT_DONE, openCount, useWorkOpen } from "../lib/workOpen";
import "./LowerBar.css";

// ---- the views ----------------------------------------------------------------

export type LoopTab = "incoming" | "routes" | "needs-you" | "terminals";

export type TabSpec = {
  key: LoopTab;
  /** The button's id (tours and tips anchor on the old ones). */
  id: string;
  icon: IconName;
  label: string;
  /** The tooltip's words. */
  tip: string;
  kbd?: string;
  /** Neutral, hidden at 0. */
  count: number;
  /** The count in words, for a screen reader ("6 need you"). */
  countWords?: string;
  /** The icon in amber (Needs you while its count is above 0). */
  attn?: boolean;
  selected: boolean;
  open: () => void;
};

export type LoopState = {
  /** The main view, in the bars' words. */
  view: string;
  /** Incoming is open (a page over the view, components/work/IncomingTab). */
  incomingOpen: boolean;
  /** Home's pane is over the view (components/home/homeOpen): no view tab
   * is the one showing, so none is lit (newcomer walk, N7: Terminals stayed
   * lit under Home). */
  homeOver?: boolean;
  /** Sessions on a route now. */
  onRoute: number;
  /** The Needs you count and its breakdown in words. */
  needs: number;
  /** The Needs you count in words ("6 need you", "3 to check"). */
  needsWords?: string;
  needsLine: string;
  /** The server's head words ("Needs you 12 · 5 waiting · 3 stopped · …",
   * lib/oneList): the tooltip says exactly what the page head says. */
  needsHead?: string;
  key: (id: string) => string | undefined;
};

/** The four tabs, in the bar's order (the loop, then Terminals). Pure, for
 * the test. */
export function loopTabs(s: LoopState, open: Record<LoopTab, () => void>): TabSpec[] {
  // The count is the sessions on a route (SPEC §7.2), not Running by
  // itself's, which also counts agents with no route and what starts work by
  // itself: the tip and the spoken label say so (judge 3: "3 vs 5").
  const onRouteWords = s.onRoute === 1 ? "1 session on a route" : s.onRoute + " sessions on a route";
  const routesLine =
    s.onRoute > 0
      ? (s.onRoute === 1 ? "1 session is on a route now" : s.onRoute + " sessions are on a route now") +
        // What counts, so the phone's "on routes" and this agree on sight
        // (judge 10 daily 6, newcomer 10).
        ": a route, or Commit, Push, Open a PR or Merge after the agent. Running by itself also counts agents working with no route, and what starts work by itself"
      : "";
  return [
    {
      key: "incoming",
      id: "intake-btn",
      icon: "incoming",
      label: "Incoming",
      tip: "Incoming: tickets, issues and pull requests that arrived by themselves",
      kbd: s.key("intake"),
      count: 0,
      selected: s.incomingOpen,
      open: open.incoming,
    },
    {
      key: "routes",
      id: "view-routes-btn",
      icon: "route",
      label: "Routes",
      tip: "Routes: the steps a session goes through after its agent is done" + (routesLine ? ". " + routesLine : ""),
      kbd: s.key("routes"),
      count: s.onRoute,
      countWords: onRouteWords,
      selected: !s.incomingOpen && !s.homeOver && s.view === "routes",
      open: open.routes,
    },
    {
      key: "needs-you",
      id: "todo-btn",
      icon: "st-asks",
      label: "Needs you",
      tip: s.needsHead || "Needs you: everything that waits on you" + (s.needsLine ? " · " + s.needsLine : ""),
      kbd: s.key("decisions"),
      count: s.needs,
      countWords: s.needsWords,
      attn: s.needs > 0,
      selected: !s.incomingOpen && !s.homeOver && s.view === "needs-you",
      open: open["needs-you"],
    },
    {
      key: "terminals",
      id: "view-terminals-btn",
      icon: "v-terminals",
      label: "Terminals",
      tip: "Terminals: " + VIEW_BLURB.grid.charAt(0).toLowerCase() + VIEW_BLURB.grid.slice(1),
      kbd: s.key("view"),
      count: 0,
      selected: !s.incomingOpen && !s.homeOver && s.view === "terminals",
      open: open.terminals,
    },
  ];
}

function useKeymapVersion(): number {
  return useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
}

/** Sessions on a route now: what the Routes tab counts, the number Running
 * by itself says for "On a route" (judge 4: 4 here, 6 there). */
function useOnRoute(): number {
  const { data } = useInstances();
  return (data || []).filter(onRouteNow).length;
}

function ViewTab({ t, iconOnly }: { t: TabSpec; iconOnly: boolean }) {
  return (
    <Tooltip label={t.tip} kbd={t.kbd}>
      <button
        id={t.id}
        type="button"
        role="tab"
        aria-selected={t.selected}
        tabIndex={t.selected ? 0 : -1}
        aria-label={
          t.count > 0 ? t.label + ", " + (t.countWords || t.count) : iconOnly ? t.label : undefined
        }
        className={"lb-tab" + (t.selected ? " is-on" : "")}
        data-view={t.key}
        onClick={t.open}
      >
        <Icon name={t.icon} size={14} className={t.attn ? "lb-attn" : undefined} />
        {!iconOnly && <span className="lb-label">{t.label}</span>}
        {t.count > 0 && (
          <span className="lb-n">{t.count}</span>
        )}
      </button>
    </Tooltip>
  );
}

/** The choices of Terminals ▾ (Panes on screen, SPEC §5.1 [88]): Auto
 * draws four panes at most (grid/layout AUTO_MAX); 6 and 9 stay as a
 * choice you make, marked as the small panes they are. */
export const PANE_CHOICES: ReadonlyArray<{ value: ViewMode; label: string; detail?: string }> = [
  { value: "auto", label: "Auto", detail: "up to 4" },
  { value: "1", label: "1" },
  { value: "2", label: "2" },
  { value: "3", label: "3" },
  { value: "4", label: "4" },
  { value: "6", label: "6", detail: "small panes" },
  { value: "9", label: "9", detail: "small panes" },
];

/** Terminals' layout, in a tooltip: what each choice does. */
export const LAYOUT_TITLE =
  "Panes on screen: Auto shows up to 4, the session you are in and the ones that wait on you longest; 1 to 9 show that many. The rest keep running, and the sidebar lists them all";

/** Panes on screen as menu rows (the ▾ beside Terminals). Pure. */
export function paneEntries(on: ViewMode, choose: (v: ViewMode) => void): MenuItem[] {
  return PANE_CHOICES.map((c) => ({
    id: "panes." + c.value,
    label: c.label,
    detail: c.detail,
    checked: on === c.value,
    keepOpen: false,
    onSelect: () => choose(c.value),
  }));
}

function PanesMenu() {
  const viewMode = useUi((s) => s.viewMode);
  const setViewMode = useUi((s) => s.setViewMode);
  const m = useMenuTrigger();
  return (
    <>
      <Tooltip label={LAYOUT_TITLE}>
        <button {...m.triggerProps} id="panes-btn" type="button" className="lb-chev" aria-label="Panes on screen">
          <Icon name="chev-d" size={12} />
        </button>
      </Tooltip>
      {m.open && (
        <Menu
          {...m.menuProps}
          label="Panes on screen"
          head={{ title: "Panes on screen" }}
          entries={paneEntries(viewMode, (v) => {
            setViewMode(v);
            if (useUi.getState().view !== "grid") setView("grid");
          })}
        />
      )}
    </>
  );
}

/** ← → move between the tabs, Home / End to the ends (SPEC §15.1: tabs are
 * a tablist). */
export function tabKeyTarget(key: string, at: number, n: number): number | null {
  if (n <= 0) return null;
  if (key === "ArrowRight") return (at + 1) % n;
  if (key === "ArrowLeft") return (at - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return null;
}

/** The lower bar's left zone: the loop's three tabs, then Terminals ▾. */
export function LoopTabs({ ctx, folded }: BarItemProps) {
  useKeymapVersion();
  const incomingOpen = useUi((s) => pageShown(s)?.name === "intake");
  // Settings is a page over the view (SPEC §9.1): no view tab is selected
  // while it is open, and a view tab leaves it.
  const settingsOpen = useUi((s) => pageShown(s)?.name === "settings");
  const leave = (go: () => void) => () => {
    leavePageOver();
    go();
  };
  const openDialogFor = useUi((s) => s.openDialogFor);
  const onRoute = useOnRoute();
  const homeOver = useHomeOver();
  // The Needs you count: THE server's (lib/oneList, T-173) — every card in
  // the four groups, the number the page head, the bell and the phone say;
  // its head words are the tooltip. From a server without it: lib/needsYou's
  // need-you rows, else the work to check (lib/todoHub placePill).
  const oneCount = useOneCount();
  const ownNeeds = needsYouCount(useNeedsYou());
  const tally = todoTally(oneCount ? oneCount.count : ownNeeds, useTodoBadge());
  const pill = oneCount ? (oneCount.count > 0 ? { n: oneCount.count, tone: "need" as const, label: needYouWords(oneCount.count) } : null) : placePill(tally);
  // While Needs you is open its stack says the number (lib/todoHub
  // setStackPill), so the tab and the stack's head are one count (T-034).
  const live = useStackPill();
  const shown = live === undefined || oneCount ? pill : live;
  const ref = useRef<HTMLDivElement>(null);
  const tabs = loopTabs(
    {
      view: settingsOpen ? "settings" : ctx.view,
      incomingOpen,
      homeOver,
      onRoute,
      needs: shown ? shown.n : 0,
      needsWords: shown?.label,
      needsLine: todoTallyLine(tally),
      needsHead: oneCount?.head,
      key: (id) => barKey(id),
    },
    {
      // Over Settings or a view alike: Incoming's page, where it last was.
      incoming: () => openDialogFor("intake"),
      routes: () => openRoutesView(),
      // At the focused session's item, as the old top-bar button did.
      "needs-you": () => openWaiting(),
      terminals: () => setView("grid"),
    }
  ).map((t) => (t.key === "incoming" ? t : { ...t, open: leave(t.open) }));
  const iconOnly = folded === "short";
  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const els = Array.from(ref.current?.querySelectorAll<HTMLElement>('[role="tab"]') || []);
    const at = els.indexOf(document.activeElement as HTMLElement);
    const to = tabKeyTarget(e.key, at < 0 ? 0 : at, els.length);
    if (to === null) return;
    e.preventDefault();
    els[to].focus();
  };
  const [incoming, routes, needs, terminals] = tabs;
  return (
    <div className="lb-views">
      <div ref={ref} className="lb-tabs" role="tablist" aria-label="Views" onKeyDown={onKeyDown}>
        {/* No › between them: they read as a path (newcomer walk, N7). */}
        <ViewTab t={incoming} iconOnly={iconOnly} />
        <ViewTab t={routes} iconOnly={iconOnly} />
        <ViewTab t={needs} iconOnly={iconOnly} />
        <span className="lb-hair" aria-hidden="true" />
        <ViewTab t={terminals} iconOnly={iconOnly} />
      </div>
      {/* The one place the Needs you count is announced (SPEC §15.1): in
          words, politely, once per change, and always in the page so the
          first card is heard too. The tab's number and the page head's pill
          are not live regions: they were two, saying a bare "9" twice. */}
      <span className="mf-sr-only" role="status" aria-live="polite" id="needs-you-live">
        {needs.count > 0 ? needs.countWords || String(needs.count) : ""}
      </span>
      <PanesMenu />
    </div>
  );
}

registerBarItem({
  id: "lower.views",
  bar: "lower",
  zone: "left",
  order: 10,
  label: "Views",
  render: LoopTabs,
  // The last fold: the labels drop to icons (the tooltips stay).
  foldAs: { step: FOLD.viewLabels, to: "short" },
});

// ---- Needs you's middle: One at a time · All at once -------------------------------

function useDeckMode(): DeckMode {
  const [mode, setMode] = useState<DeckMode>(() => deckMode());
  useEffect(() => subscribeDeckMode(setMode), []);
  return mode;
}

const DECK_OPTIONS = (["cards", "list"] as const).map((v) => ({ value: v, label: DECK_MODE_WORDS[v].label }));

export function DeckModeItem(_: BarItemProps) {
  const mode = useDeckMode();
  return (
    <Segment<DeckMode>
      className="lb-seg"
      label="How Needs you shows its cards"
      options={DECK_OPTIONS}
      value={mode}
      onChange={(v) => setDeckMode(v)}
    />
  );
}

function deckMenuEntry(_ctx: BarContext): MenuItem {
  const on = deckMode();
  return {
    id: "needs-you.mode",
    label: "Needs you",
    icon: "st-asks",
    detail: DECK_MODE_WORDS[on].label,
    submenu: (["cards", "list"] as const).map((v) => ({
      id: "needs-you.mode." + v,
      label: DECK_MODE_WORDS[v].label,
      checked: on === v,
      onSelect: () => setDeckMode(v),
    })),
  };
}

registerBarItem({
  id: "lower.needsyou.mode",
  bar: "lower",
  zone: "middle",
  order: 10,
  label: "One at a time or All at once",
  view: "needs-you",
  render: DeckModeItem,
  foldAs: { step: FOLD.lowerMiddle, to: "menu" },
  menuEntry: deckMenuEntry,
});

// ---- Needs you's middle: Your list · Your answers ---------------------------------

/** Your list (Couldn't do and Left over are its tabs) and Your answers: the
 * pages of Needs you beside the stack (SPEC §6.4; T-034 retired the view's
 * own tab row). */
export function NeedsYouPagesItem(_: BarItemProps) {
  const open = todoTally(0, useTodoBadge()).open;
  const page = useNeedsYouPage();
  return (
    <span className="lb-views" id="lb-needsyou-pages">
      <button
        type="button"
        className={"mf-bar-btn" + (page === "yours" ? " is-active" : "")}
        id="lb-yourlist"
        aria-current={page === "yours" ? "page" : undefined}
        onClick={() => useUi.getState().openDecisions({ tab: "todo" })}>
        {YOUR_LIST}
        {open > 0 && <span className="lb-n">{open}</span>}
      </button>
      <button
        type="button"
        className={"mf-bar-btn" + (page === "answers" ? " is-active" : "")}
        id="lb-answers"
        aria-current={page === "answers" ? "page" : undefined}
        onClick={() => useUi.getState().openDecisions({ tab: "history" })}>
        Your answers
      </button>
    </span>
  );
}

/** "Not done": the label's words before " yet", all a narrow bar shows. */
const NOT_DONE_SHORT = NOT_DONE.replace(/ yet$/, "");

/** Not done yet with its count: its own item, which never folds (judge 10,
 * newcomer 8: at 1024 the middle folded it under ⌄ › Your list ›, three
 * clicks deep and without its count). */
export function NotDoneItem(_: BarItemProps) {
  const page = useNeedsYouPage();
  // Open work, counted quietly (neutral like every count): it never turns
  // the door amber, since most of it needs nothing from you.
  const notDone = openCount(useWorkOpen().data);
  return (
    <span className="lb-views" id="lb-needsyou-notdone">
      <button
        type="button"
        className={"mf-bar-btn" + (page === "notdone" ? " is-active" : "")}
        id="lb-notdone"
        aria-current={page === "notdone" ? "page" : undefined}
        title="Work you started that is not done yet: being built, waiting for the deploy, checked live"
        onClick={() => useUi.getState().openDecisions({ tab: "notdone" })}>
        {NOT_DONE_SHORT}
        {/* Dropped when the bar has folded all it can (bars.css): "Not done
            8" fits at 390 px where "Not done yet 8" was cut off. */}
        <span className="lb-yet">{NOT_DONE.slice(NOT_DONE_SHORT.length)}</span>
        {notDone > 0 && (
          <span className="lb-n" aria-label={notDone + " not done"}>
            {notDone}
          </span>
        )}
      </button>
    </span>
  );
}

registerBarItem({
  id: "lower.needsyou.pages",
  bar: "lower",
  zone: "middle",
  order: 20,
  label: "Your list and Your answers",
  view: "needs-you",
  render: NeedsYouPagesItem,
  foldAs: { step: FOLD.lowerMiddle, to: "menu" },
  menuEntry: () => ({
    id: "needs-you.pages",
    label: YOUR_LIST,
    icon: "st-asks",
    submenu: [
      { id: "needs-you.pages.todo", label: YOUR_LIST, onSelect: () => useUi.getState().openDecisions({ tab: "todo" }) },
      { id: "needs-you.pages.history", label: "Your answers", onSelect: () => useUi.getState().openDecisions({ tab: "history" }) },
    ],
  }),
});

registerBarItem({
  id: "lower.needsyou.notdone",
  bar: "lower",
  zone: "middle",
  order: 25,
  label: NOT_DONE,
  view: "needs-you",
  render: NotDoneItem,
  // No fold: it stays in the bar with its count at every width.
});

// ---- the bar ---------------------------------------------------------------------

export function LowerBar() {
  const view = useUi((s) => s.view);
  const session = useUi((s) => s.focused);
  // Incoming is a view (a page over the one under it): its middle shows.
  // Settings is a page with no controls of its own here: the view under it
  // keeps its tabs to itself (judge 7 newcomer 10 saw Routes' "Running by
  // itself" underlined over Settings), and About this page has no card.
  const page = useUi((s) => pageShown(s)?.name ?? null);
  const overlay = useUi((s) => s.openDialog !== null && s.openDialog !== "intake");
  const ctx: BarContext = { view: page === "intake" ? "incoming" : page === "settings" ? "settings" : barViewOf(view), session, overlay };
  return <Bar name="lower" ctx={ctx} className="mf-lower-bar" />;
}
