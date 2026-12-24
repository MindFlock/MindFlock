/** Top bar (port of the 030 partial + section 17's chrome wiring):
 * sidebar/theme cluster, notifications bell and mic, the main menu (New /
 * Terminals · Overview / Incoming work / Decisions / Schedule / Settings, then the
 * command palette as an icon), centered wordmark, the Electron drag region,
 * and at its right end the gauges (usage, CPU, memory: usage/TopGauges).
 *
 * Only the daily loop is on the bar. Intake is work coming in; Decisions,
 * right after it, is work coming back to you — everything that waits on you
 * (agents stopped on you, work to check, and your own list:
 * components/decisions/DecisionsView; To-do folded into it). The bell is a feed of what happened; saved
 * prompts are a tab of Customize (the sidebar footer); Recently closed sits
 * under the session list; Shared files is a row of the sidebar's tool list;
 * Feedback is in the sidebar foot's ? Help menu. ⋯ appears only when a
 * narrow window folds something.
 *
 * On macOS the whole thing mirrors: the window shows the native traffic lights
 * top-left (electron/main.js `titleBarStyle: 'hidden'`), so the bar leaves room
 * for them and moves the logo / theme / bell cluster to the right — where a Mac
 * has nothing else, since our own – □ ✕ aren't drawn there. Same elements, same
 * behaviour, mirrored placement. */

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useShallow } from "zustand/react/shallow";
import { useUi } from "../state/store";
import { useConfig, useDoctor, useTestPlans } from "../state/queries";
import { needsYouBadge, needsYouCount, useNeedsYou } from "../lib/needsYou";
import { needYouWords, NEEDS_YOU_DOOR, openWaiting, placePill, placeTitle, todoTally } from "../lib/todoHub";
import { NEED_YOU_COUNT_CLASS } from "../lib/stateWords";
import { useTodoBadge } from "./todo/useTodoBadge";
import { Bird } from "./flights/Bird";
import { PoppedOutMenu } from "./PoppedOutMenu";
import { viewTearProps } from "./grid/viewTear";
import { usePoppedViews } from "../lib/popout";
import { Icon } from "../icons";
import { rethemeAll } from "../lib/terminals";
import { NotificationsBell } from "./NotificationsBell";
import { TopBarMic } from "./TopBarMic";
import { redrawFavicon } from "./EventToasts";
import { THEME_CHANGED } from "../lib/prefs";
import { setTheme } from "../lib/theme";
import { hasNativeWindowControls, isFullScreen, onFullScreenChanged } from "../lib/shell";
import { openSettings } from "../lib/openSettings";
import { inShell } from "../lib/shell";
import { keymapVersion, subscribeKeymap } from "../lib/keymap";
import { usableShortcuts } from "./palette/ShortcutsSheet";
import { useScheduleStatus } from "../lib/useScheduleStatus";
import { failingSchedules } from "../lib/templates";
import { useCalm } from "../lib/useCalm";
import { topBarQuiet } from "../lib/calm";
import { VIEWS, VIEW_BLURB, newSession, setView, toggleView, viewLabel, viewPhrase, viewTitleName } from "../lib/viewMode";
import { openWhatsNew } from "./whatsNew/WhatsNew";
import { INTAKE_TITLE } from "./intake/vocab";
import { openSessionFinder } from "../lib/sessionFinder";
import { engineVersion } from "./sidebar/engineVersion";
import { FeatureTips } from "./tips/FeatureTips";
import { TopGauges } from "./usage/TopGauges";
import { registerBarItem } from "./bars/registry";
import { useBarItemShown, useBarMenu } from "./bars/BarItem";
import { useLeftovers } from "./tidy/useLeftovers";
import { leftoverCount } from "./tidy/tidyModel";
import { TIDY_TODO_TARGET } from "./tidy/tidyModel";
import { ROUTER_BLURB, ROUTER_LABEL, toggleRouter, useRouterUi } from "../lib/promptRouter";

/** The Ideas item's tooltip (bar and ⋯ row alike). */
const IDEAS_TITLE = "Ideas — dump ideas here; MindFlock starts the next one when there's room";

/** What a narrow bar gives up, in order: the wordmark first (it is a label,
 * not a control), then the foldable items from the RIGHT end (Settings, then
 * then Schedule — and last the Terminals · Overview toggle) into one ⋯ that sits where they
 * were. New, Incoming work, Needs you and the palette never fold. Every argument is a measured
 * width in px, gaps included:
 * `room` the bar's content box, `fixed` everything that always shows,
 * `brand` the wordmark, `items` the foldable items left to right, `more` the ⋯.
 * Pure, so the rule is pinned by a test rather than by a screenshot. */
export interface BarWidths {
  room: number;
  fixed: number;
  brand: number;
  items: number[];
  more: number;
}
export interface BarFit {
  brand: boolean;
  /** How many of `items`, from the left, stay on the bar; the rest are in ⋯. */
  shown: number;
}
export function fitTopBar({ room, fixed, brand, items, more }: BarWidths): BarFit {
  // Half a px of slack: rects are fractional and a sum of them can land a
  // hair over a room it visibly fits.
  const fits = (w: number) => w <= room + 0.5;
  const upTo = (n: number) => items.slice(0, n).reduce((a, b) => a + b, fixed);
  if (fits(upTo(items.length) + brand)) return { brand: true, shown: items.length };
  if (fits(upTo(items.length))) return { brand: false, shown: items.length };
  let shown = items.length - 1;
  while (shown > 0 && !fits(upTo(shown) + more)) shown--;
  return { brand: false, shown };
}

/** A phone-narrow window: even with every foldable item in ⋯ the bar is wider
 * than the window, so ⋯ itself (and with it Router, Schedule, Ideas and
 * Settings), the finder and the Needs you count were under the right edge: at
 * 390 px there was no way to reach any of them. Such a bar is "tight" and
 * gives up what has another home (TopBar.css `.tb-tight`): the gauges (the
 * sidebar's foot), the logo, the microphone, the theme toggle and the finder
 * icon; Find a session and the theme become rows of ⋯. New, Incoming work,
 * Needs you with its count and ⋯ stay on screen. `w` holds the widths of the
 * bar at its full dress, so a tight bar does not measure itself roomy and
 * flip back. */
export function barTight(w: BarWidths, fit: BarFit): boolean {
  if (fit.brand) return false;
  const kept = w.items.slice(0, fit.shown).reduce((a, b) => a + b, w.fixed);
  return kept + (fit.shown < w.items.length ? w.more : 0) > w.room + 0.5;
}

// The upper bar's first optional item (T-009): the mic, until T-019 draws
// the bar from the registry. Right-click on the bar turns it off or on.
registerBarItem({
  id: "upper.mic",
  bar: "upper",
  zone: "right",
  order: 20,
  label: "Mic",
  optional: true,
  render: TopBarMic,
});

export function TopBar() {
  // Only the fields the bar reads: a bare useUi() re-rendered it on every
  // store write (a filter keystroke, a tab switch, a Thread "seen" mark).
  const ui = useUi(
    useShallow((s) => ({
      narrow: s.narrow,
      view: s.view,
      sidebarHidden: s.sidebarHidden,
      toggleSidebar: s.toggleSidebar,
      openDialogFor: s.openDialogFor,
    }))
  );
  const showMic = useBarItemShown("upper.mic");
  const barMenu = useBarMenu("upper");
  // In the store, not local state: Settings → Appearance → Mode drives the
  // same value (lib/theme.ts), so the moon and the Mode buttons always agree.
  const light = useUi((s) => s.themeLight);
  // The Router's button: lit while its window is open; never for a guest.
  const routerOpen = useRouterUi((s) => s.open);
  const guestBar = !!useConfig().data?.guest;
  const version = engineVersion(useDoctor().data?.version);
  // How much verification is waiting on you, without opening the dialog. Same
  // query and same helper the dialog itself uses, so the badge and the list can
  // never disagree — the discipline the Intake tab counts follow. The top bar is
  // mounted for the life of the page, which is deliberately what keeps this
  // (cheap, local-file) poll running: the point of a badge is to tell you about
  // the thing you were not already looking at.
  //
  // Verify has no button here any more (docs/behaviors.md §4): it is a stop on
  // the route, and behaviors that need you count in the Sky's Needs-you badge.
  // The list is still read so the bar keeps its poll warm for the chips and
  // the Sky.
  useTestPlans();
  // Schedule's badge: the scheduled templates whose last run FAILED — the
  // cards that say "Last run failed", nothing else. A schedule that is merely
  // set, or a run skipped because the last one was still going, is the
  // feature working and gets no mark.
  const sched = useScheduleStatus();
  const schedFailing = failingSchedules(sched.templates, sched.status).length;
  // The Sky toggle's badge: what needs you — THE one rule and count
  // (lib/needsYou), the number the rail, the Sky and To-do show too; in the
  // attention tone, a halted route included.
  const needs = useNeedsYou();
  const perch = needsYouBadge(needs);
  // Decisions' ONE count (lib/todoHub todoTally/placePill): what needs you
  // now — exactly lib/needsYou's count, attention tone; with none, the work
  // to check, quiet and labelled for what it is ("3 to check"); else
  // nothing. The breakdown is the tooltip's.
  const todo = todoTally(needsYouCount(needs), useTodoBadge());
  const todoCount = placePill(todo);
  // The calm first hour (lib/calm.ts topBarQuiet): Schedule is always on the
  // bar; while empty it is only drawn quiet until its first scheduled template.
  const quiet = topBarQuiet({
    calm: useCalm(),
    templates: sched.templates.length,
  });
  // Evaluated once: the shell can't grow or lose its title bar mid-run.
  const [mac] = useState(hasNativeWindowControls);
  // macOS hides the traffic lights in fullscreen — stop reserving their room.
  const [fullScreen, setFullScreen] = useState(false);

  // Whoever changed the theme — this toggle, Settings → Appearance, or a pref
  // adopted from another of your devices — repaint what the CSS can't reach.
  useEffect(() => {
    const onTheme = () => {
      rethemeAll(); // re-theme already-open terminals
      redrawFavicon(); // the tab favicon inverts with the theme
    };
    document.addEventListener(THEME_CHANGED, onTheme);
    return () => document.removeEventListener(THEME_CHANGED, onTheme);
  }, []);

  useEffect(() => {
    if (!mac) return;
    // Ask for the current state (a window already fullscreen at load never gets
    // a transition), then follow changes.
    let live = true;
    void isFullScreen().then((f) => {
      if (live) setFullScreen(f);
    });
    const off = onFullScreenChanged(setFullScreen);
    return () => {
      live = false;
      off();
    };
  }, [mac]);


  const toggleTheme = () => setTheme(!light);

  // Tooltip shortcuts come from the live keymap (rebinds included), never a
  // hand-typed string: in a browser tab, only keys the browser hands to the
  // page (Ctrl+N opens a browser window there — Alt+N is New).
  const [, setKeysVer] = useState(keymapVersion());
  useEffect(() => subscribeKeymap(() => setKeysVer(keymapVersion())), []);
  const tab = !inShell();
  const keys = (id: string) => {
    const k = usableShortcuts(id, tab);
    return k.length ? " (" + k.join(" / ") + ")" : "";
  };

  // One tooltip per item, worn by the bar button and by its row in ⋯ alike.
  const scheduleTitle =
    "Schedule — everything that starts by itself on a timer: templates and saved routes" +
    keys("schedule") +
    (schedFailing > 0
      ? "\n" +
        (schedFailing === 1
          ? "1 scheduled template's last run failed"
          : schedFailing + " scheduled templates' last runs failed")
      : "");

  // --- Fitting a narrow window (fitTopBar above) ---------------------------
  // The bar is fixed and never wraps, so whatever doesn't fit isn't squeezed,
  // it is simply under the window's edge — the palette icon first, since it
  // is last. So the bar MEASURES itself and folds, rather than guessing from
  // breakpoints: the words' widths change with the font, the theme set, a
  // badge, a rebound shortcut's absence, the mac lights' gap.
  //
  // The foldable items, in bar order (Schedule always among them).
  // The
  // Grid · Sky toggle folds last, only on a phone-narrow bar (its ⋯ row
  // switches to the other view, carrying the perch count; Ctrl+Y still does
  // too).
  //
  // The toggle's home is the sidebar's View row, beside the pane counts. The
  // bar wears it only on a phone-narrow window: there the sidebar is an
  // overlay and a phone has no Ctrl+Y, so without it there'd be no way to
  // switch views. A desktop window with the sidebar hidden doesn't get it —
  // Ctrl+Y and the palette still switch there, and the bar stays calm.
  const barViews = ui.narrow;
  const otherView = ui.view === "grid" ? "sky" : "grid";
  // Views in windows of their own (lib/popout): their buttons raise those
  // windows, and are no longer dragged out.
  const outViews = usePoppedViews();
  const perchLine = perch.count > 0 ? "\n" + needYouWords(perch.count) : "";
  const foldable = [
    barViews && {
      key: "view",
      label: "Switch to " + viewPhrase(otherView),
      title: viewTitleName(otherView) + " — " + VIEW_BLURB[otherView] + keys("view") + perchLine,
      count: perch.count,
      // A need-you count: the attention tone, never the failure red.
      failing: false,
      need: true,
      open: () => toggleView(),
    },
    !guestBar && {
      key: "router",
      label: ROUTER_LABEL,
      title: ROUTER_BLURB + keys("router"),
      count: 0,
      failing: false,
      need: false,
      open: () => toggleRouter(),
    },
    {
      key: "schedule",
      label: "Schedule",
      title: scheduleTitle,
      count: schedFailing,
      failing: true,
      need: false,
      open: () => ui.openDialogFor("schedule"),
    },
    { key: "ideas", label: "Ideas", title: IDEAS_TITLE, count: 0, failing: false, need: false, open: () => ui.openDialogFor("ideas") },
    { key: "settings", label: "Settings", title: "Settings", count: 0, failing: false, need: false, open: () => openSettings() },
  ].filter((f) => !!f);
  const [fit, setFit] = useState<BarFit>({ brand: true, shown: Infinity });
  // barTight: the gauges, the logo, the mic, the theme toggle and the finder
  // icon leave the bar.
  const [tight, setTight] = useState(false);
  const folded = foldable.slice(fit.shown);
  // Left over (components/tidy): finished sessions agents started that are
  // still open. No button of its own on this crowded bar, and the ⋯ stays
  // only the fold: a row in the ⋯ menu while the ⋯ is there and there is
  // something to tidy (at full width: Decisions → Left over).
  const leftovers = leftoverCount(useLeftovers().data);
  const tidyItem =
    leftovers > 0
      ? {
          key: "leftovers",
          label: "Left over — tidy up",
          title:
            leftovers +
            (leftovers === 1 ? " finished session" : " finished sessions") +
            " an agent started, still open — close them in one go",
          count: leftovers,
          failing: false,
          need: false,
          open: () => useUi.getState().openDialogFor("todo", TIDY_TODO_TARGET),
        }
      : null;
  const hasFolded = folded.length > 0;
  // What a tight bar hid, as rows of ⋯ (the mic has no row: it is held, not
  // clicked, and a phone has the phone page for voice).
  const tightItems = tight
    ? [
        {
          key: "find",
          label: "Find a session",
          title: "Find a session by name, branch, task or device",
          count: 0,
          failing: false,
          need: false,
          open: () => openSessionFinder(),
        },
        {
          key: "theme",
          label: light ? "Dark mode" : "Light mode",
          title: light ? "Switch to dark mode" : "Switch to light mode",
          count: 0,
          failing: false,
          need: false,
          open: () => toggleTheme(),
        },
      ]
    : [];
  const menuItems = [...folded, ...(hasFolded && tidyItem ? [tidyItem] : []), ...tightItems];
  const isFolded = (key: string) => folded.some((f) => f.key === key);
  const barRef = useRef<HTMLDivElement>(null);
  const startRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLElement>(null);
  const brandRef = useRef<HTMLSpanElement>(null);
  const gaugesRef = useRef<HTMLDivElement>(null);
  // A folded item (display:none, so the tours' target lookup skips it) has no
  // width to read: the last one it had stands in. Every item is on the bar at
  // first paint, so each is measured before it can ever be folded.
  const widths = useRef<Record<string, number>>({});
  const measure = useRef<() => void>(() => {});
  measure.current = () => {
    const bar = barRef.current;
    const start = startRef.current;
    const menu = menuRef.current;
    if (!bar || !start || !menu) return;
    const w = (el: Element | null) => (el ? el.getBoundingClientRect().width : 0);
    const gap = (el: Element) => parseFloat(getComputedStyle(el).columnGap) || 0;
    const seen = widths.current;
    const menuGap = gap(menu);
    // A tight bar (barTight) has hidden part of itself: what those parts
    // measured before stands in, or the bar would read itself roomy again.
    const tightNow = bar.classList.contains("tb-tight");
    const full = (key: string, now: number) => {
      if (!tightNow && now > 0) seen[key] = now;
      return tightNow ? seen[key] || now : now;
    };
    let fixed = 0;
    for (const el of Array.from(menu.children) as HTMLElement[]) {
      const key = el.dataset.fold || (el.classList.contains("tb-more") ? "more" : "");
      let width = w(el);
      // The finder icon a tight bar hid still counts at the width it had.
      if (el.id === "palette-btn") width = full("palette", width);
      if (!key) fixed += width + menuGap;
      // (A tight bar's ⋯ has dropped its count: its full width stands.)
      else if (width > 0 && !(tightNow && key === "more")) seen[key] = width;
    }
    const brandW = w(brandRef.current);
    if (brandW > 0) seen.brand = brandW;
    const cs = getComputedStyle(bar);
    const barGap = gap(bar);
    const end = bar.querySelector(".tb-end");
    // The desktop shell's – □ ✕ float over the drag tail (electron/main.js).
    const winctl = document.getElementById("mf-winctl");
    // The gauges (TopGauges) end where those buttons begin.
    const winctlW = w(winctl);
    const winctlVar = winctlW > 0 ? Math.ceil(winctlW) + "px" : "";
    if (bar.style.getPropertyValue("--winctl-w") !== winctlVar) bar.style.setProperty("--winctl-w", winctlVar);
    const room =
      bar.clientWidth - (parseFloat(cs.paddingLeft) || 0) - (parseFloat(cs.paddingRight) || 0) - winctlW;
    // The gauges sit in the drag tail and are the first thing under the edge.
    const gaugesW = full("gauges", w(gaugesRef.current));
    const bw: BarWidths = {
      room,
      // the left cluster + the start zone's gap + the kept menu items, then
      // the gap to the drag tail and, on a Mac, the mirrored cluster.
      // The gauges in the drag tail count too: the wordmark folds before
      // the cluster could run into it.
      fixed: full("left", w(start.firstElementChild)) + gap(start) + fixed - menuGap + barGap + gaugesW + (end ? barGap + full("end", w(end)) : 0),
      brand: (seen.brand || 0) + barGap,
      items: foldable.map((f) => (seen[f.key] || 0) + menuGap),
      // Never measured yet: the palette icon's box, which ⋯ shares.
      more: (seen.more || seen.palette || 0) + menuGap,
    };
    const next = fitTopBar(bw);
    setFit((prev) => {
      if (prev.brand === next.brand && prev.shown === next.shown) return prev;
      return next;
    });
    // The gauges are not what makes ⋯ unreachable, so they do not count here:
    // a window that only clips them keeps its theme toggle, mic and finder.
    const nextTight = barTight({ ...bw, fixed: bw.fixed - gaugesW }, next);
    setTight((prev) => (prev === nextTight ? prev : nextTight));
  };
  // Before paint, on every render: a count that appears, a badge landing on the bar — each is
  // folded in the same frame it is drawn, so the bar never shows itself
  // clipped (and never jumps on load).
  useLayoutEffect(() => measure.current());
  useEffect(() => {
    const bar = barRef.current;
    if (!bar || typeof ResizeObserver === "undefined") return;
    // The window resizing, and a web font swapping in under the words.
    const ro = new ResizeObserver(() => flushSync(() => measure.current()));
    ro.observe(bar);
    if (menuRef.current) ro.observe(menuRef.current);
    if (startRef.current?.firstElementChild) ro.observe(startRef.current.firstElementChild);
    // The gauges change width with their numbers, a device's name, a level.
    if (gaugesRef.current) ro.observe(gaugesRef.current);
    return () => ro.disconnect();
  }, []);

  // The ⋯ menu itself.
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement>(null);
  const moreBtn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!hasFolded) setMoreOpen(false);
  }, [hasFolded]);
  useEffect(() => {
    if (!moreOpen) return;
    moreRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    const onDown = (e: MouseEvent) => {
      if (!moreRef.current?.contains(e.target as Node)) setMoreOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        // Capture phase: this Escape is the menu's, not a dialog's below it.
        e.stopPropagation();
        e.preventDefault();
        setMoreOpen(false);
        moreBtn.current?.focus();
        return;
      }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      const rows = Array.from(moreRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || []);
      if (!rows.length) return;
      e.preventDefault();
      const at = rows.indexOf(document.activeElement as HTMLElement);
      const step = e.key === "ArrowDown" ? 1 : -1;
      rows[(at + step + rows.length) % rows.length].focus();
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [moreOpen]);
  const foldedCount = menuItems.reduce((n, f) => n + f.count, 0);
  const foldedFailing = menuItems.some((f) => f.count > 0 && f.failing);
  // A need-you count under ⋯ keeps the attention tone it has everywhere else.
  const foldedNeed = !foldedFailing && menuItems.some((f) => f.count > 0 && f.need);

  // The cluster that swaps sides on macOS. Defined once and rendered in exactly
  // one place, so the two layouts can't drift apart.
  // The logo is the version's home (pass-2 m13): its tooltip names the
  // running release, and a click opens What's new. The bar's centre keeps
  // only the window's title, "MindFlock".
  const aboutLine = "MindFlock" + (version ? " v" + version : "") + " — What's new";
  const logo = (
    <button type="button" id="brand-logo-btn" className="tb-version" title={aboutLine} aria-label={aboutLine} onClick={openWhatsNew}>
      <span id="brand-logo" aria-hidden="true" />
    </button>
  );
  const themeToggle = (
    <button
      id="theme-btn"
      type="button"
      title={light ? "Switch to dark mode" : "Switch to light mode"}
      aria-label="Toggle light / dark mode"
      onClick={toggleTheme}
    >
      {/* Monochrome, not ☀️/🌙: an emoji glyph paints its own colors, and a
          yellow moon on a yellow top bar (Goldfinch, Toucan) vanishes.
          currentColor follows --text, which regions.css rebinds per region,
          so these stay legible on a bar of any hue. */}
      <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">
        {light ? (
          <g fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <circle cx="12" cy="12" r="4.2" />
            <path d="M12 2.5v2.4M12 19.1v2.4M2.5 12h2.4M19.1 12h2.4M5.3 5.3l1.7 1.7M17 17l1.7 1.7M18.7 5.3L17 7M7 17l-1.7 1.7" />
          </g>
        ) : (
          <path
            fill="currentColor"
            d="M20.2 14.6A8.6 8.6 0 0 1 9.4 3.8a8.6 8.6 0 1 0 10.8 10.8z"
          />
        )}
      </svg>
    </button>
  );

  return (
    <div
      id="topbar"
      ref={barRef}
      className={tight ? "tb-tight" : undefined}
      data-mac={mac ? "" : undefined}
      data-mac-lights={mac && !fullScreen ? "" : undefined}
      {...barMenu.targetProps}
    >
      <div className="tb-start" ref={startRef}>
        <div className="tb-left">
          {!mac && logo}
          <button
            id="sidebar-toggle"
            type="button"
            title={(ui.sidebarHidden ? "Show" : "Hide") + " sidebar" + keys("sidebar")}
            aria-label="Toggle sidebar"
            onClick={() => ui.toggleSidebar()}
          >
            <svg
              viewBox="0 0 24 24"
              width="16"
              height="16"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinejoin="round"
            >
              <rect x="3" y="4" width="18" height="16" rx="2.5" />
              <line x1="9" y1="4" x2="9" y2="20" />
            </svg>
          </button>
          {!mac && themeToggle}
          {!mac && <NotificationsBell />}
          {/* The mic sits beside the bell (TopBarMic): talk to the focused
              session — the bell says what needs you, the mic answers it. */}
          {!mac && showMic && <TopBarMic />}
        </div>
        <nav className="tb-menu" ref={menuRef} aria-label="Main actions">
          <button
            id="new-btn"
            className="tb-new"
            title={"New session" + keys("new")}
            onClick={() => newSession()}
          >
            New
          </button>
          {/* The main area's two views of the same sessions (lib/viewMode):
              Terminals (panes) or the Overview (lines). Only on a phone-narrow
              window, whose sidebar (the toggle's home) is an overlay and
              which has no Ctrl+Y — `barViews` above; never just because a
              desktop sidebar is hidden. Glyphs alone, and the last thing a
              narrow bar folds. The
              Overview half wears the count of chains that need you — nothing at
              zero, the rule every count on this bar keeps. */}
          {barViews && (
          <span className={"tb-views" + (isFolded("view") ? " tb-folded" : "")} data-fold="view" role="group" aria-label="View">
            {VIEWS.map((v) => (
              <button
                key={v}
                id={"view-" + v + "-btn"}
                type="button"
                className={"tb-item tb-view" + (ui.view === v ? " active" : "")}
                aria-pressed={ui.view === v}
                data-tour={v === "sky" ? "view-sky" : undefined}
                title={
                  viewTitleName(v) +
                  (v === "sky" && outViews.has("sky")
                    ? " — in its own window: click to show it"
                    : " — " + VIEW_BLURB[v] + (v === "sky" ? " (drag it out for a window of its own)" : "")) +
                  keys(v === "decisions" ? "decisions" : "view")
                }
                onClick={() => setView(v)}
                {...(v === "sky" ? viewTearProps("sky") : {})}
              >
                {v === "sky" ? <Bird size={12} className="tb-view-icon" /> : v === "decisions" ? <Icon name="st-asks" size={12} className="tb-view-icon" /> : <Icon name="v-terminals" size={12} className="tb-view-icon" />}
                <span className="tb-view-word">{viewLabel(v)}</span>
                {v === "sky" && perch.count > 0 && (
                  <span className={"tb-count " + NEED_YOU_COUNT_CLASS} aria-label={needYouWords(perch.count)}>{perch.count}</span>
                )}
              </button>
            ))}
          </span>
          )}
          {/* Intake sits next to New because both are about starting sessions —
              one from scratch, one from what came in. */}
          <button
            id="intake-btn"
            className="tb-item"
            type="button"
            // The old name once, so people who learned "Intake" still find it
            // (usability study E04; the palette and voice keep it as a word).
            title={INTAKE_TITLE + keys("intake")}
            /* No aria-label on a wide bar: the visible "Incoming work" IS the
               name (an old one still said "Open work", two renames ago, so a
               screen reader announced a button nobody could see). A
               phone-narrow bar says "Incoming" — New, Incoming work and Decisions
               never fold, and the two-word name pushed To-do (now Decisions) off a 390 px
               bar — so there the full name rides the aria-label. */
            aria-label={ui.narrow ? "Incoming work" : undefined}
            onClick={() => ui.openDialogFor("intake")}
          >
            {ui.narrow ? "Incoming" : "Incoming work"}
          </button>
          {/* Decisions: work coming back to you — the other end of Intake's
              arc, so it sits right after it, and like Incoming work it never
              folds. Its word is the canonical "Needs you" (the unity A/B: it
              beat "Decisions" 20–0 for "what is waiting on me"); it opens
              the Decisions view at the session you are on (lib/store
              openDecisions). One count: attention fill = what needs you now
              (lib/needsYou's count, the same number everywhere), outlined =
              only the work to check, labelled "N to check". Nothing at zero,
              the rule every count on this bar keeps. */}
          <button
            id="todo-btn"
            className={"tb-item" + (ui.view === "decisions" ? " active" : "")}
            type="button"
            title={placeTitle(todo, keys("decisions")) + (outViews.has("todo") ? " — in its own window: click to show it" : "")}
            aria-label={todoCount ? NEEDS_YOU_DOOR + ", " + todoCount.label : NEEDS_YOU_DOOR}
            onClick={() => openWaiting()}
            {...viewTearProps("todo")}
          >
            {NEEDS_YOU_DOOR}
            {todoCount && (
              <span
                className={"tb-count tb-count-todo " + (todoCount.tone === "need" ? NEED_YOU_COUNT_CLASS : "is-quiet")}
                aria-hidden="true"
              >
                {todoCount.n}
              </span>
            )}
          </button>
          {/* No "Your list" door beside it (the owner, 2026-12-15: "having
              needs you and your list seems redundant they both go to the
              same menu"): Needs you is the one door, its tooltip says your
              own list is in there, and Decisions' head shows the Your list
              tab and + Add without scrolling. Alt+T, the palette, voice and
              #todo still open the tab itself. */}
          {/* Schedule: what starts by itself (templates, and saved chains with a
              schedule). Before it had a slot here, the only ways in were the
              palette and New's strip — the owner couldn't find it. */}
          {/* The Router (lib/promptRouter): one box that sends each prompt
              to the session it belongs to. Before Schedule, folds like it. */}
          {!guestBar && (
            <button
              id="router-btn"
              className={"tb-item" + (routerOpen ? " active" : "") + (isFolded("router") ? " tb-folded" : "")}
              data-fold="router"
              type="button"
              title={ROUTER_BLURB + keys("router")}
              aria-pressed={routerOpen}
              onClick={() => toggleRouter()}
            >
              {ROUTER_LABEL}
            </button>
          )}
          <button
            id="schedule-btn"
            className={"tb-item" + (quiet.schedule ? " tb-quiet" : "") + (isFolded("schedule") ? " tb-folded" : "")}
            data-fold="schedule"
            type="button"
            title={scheduleTitle}
            onClick={() => ui.openDialogFor("schedule")}
          >
            Schedule
            {/* Only a failure, in the failure red, and nothing at zero — the
                rule the Incoming work counts keep. */}
            {schedFailing > 0 && <span className="tb-count is-failing">{schedFailing}</span>}
          </button>
          {/* Ideas (components/ideas): the backlog MindFlock starts by itself
              when there are free cycles. No count: nothing here waits on you. */}
          <button
            id="ideas-btn"
            className={"tb-item" + (isFolded("ideas") ? " tb-folded" : "")}
            data-fold="ideas"
            type="button"
            title={IDEAS_TITLE}
            onClick={() => ui.openDialogFor("ideas")}
          >
            Ideas
          </button>
          {/* What is in windows of its own (lib/popout): sessions and views,
              each to show or bring back. Nothing while nothing is out. */}
          <PoppedOutMenu />
          <button
            id="settings-btn"
            className={"tb-item" + (isFolded("settings") ? " tb-folded" : "")}
            data-fold="settings"
            type="button"
            title="Settings"
            aria-label="Open Settings"
            onClick={() => openSettings()}
          >
            Settings
          </button>
          {/* What a narrow window folded (fitTopBar): one ⋯ where the folded
              items stood, carrying their counts, so a red badge is never lost
              with its word. The ids above stay on the (hidden) bar buttons.
              One more row joins them while it has a count: Left over
              (finished agent-started sessions to tidy). At full width there
              is no ⋯ (Shared files is a sidebar row, Feedback is in the
              sidebar's ? Help; Left over is a tab of Decisions). */}
          {hasFolded && (
            <div className="tb-more" ref={moreRef}>
              <button
                id="more-btn"
                ref={moreBtn}
                className="tb-item"
                type="button"
                title={"More — " + menuItems.map((f) => f.label).join(", ")}
                aria-label="More actions"
                aria-haspopup="menu"
                aria-expanded={moreOpen}
                onClick={() => setMoreOpen((v) => !v)}
              >
                <svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" fill="currentColor">
                  <circle cx="5" cy="12" r="1.9" />
                  <circle cx="12" cy="12" r="1.9" />
                  <circle cx="19" cy="12" r="1.9" />
                </svg>
                {foldedCount > 0 && (
                  <span className={"tb-count" + (foldedFailing ? " is-failing" : foldedNeed ? " " + NEED_YOU_COUNT_CLASS : "")}>{foldedCount}</span>
                )}
              </button>
              {moreOpen && (
                <div className="tb-more-menu" role="menu" aria-label="More actions">
                  {menuItems.map((f) => (
                    <button
                      key={f.key}
                      type="button"
                      role="menuitem"
                      className="tb-more-item"
                      data-fold-item={f.key}
                      title={f.title}
                      onClick={() => {
                        setMoreOpen(false);
                        f.open();
                      }}
                    >
                      <span>{f.label}</span>
                      {f.count > 0 && (
                        <span className={"tb-count" + (f.need ? " " + NEED_YOU_COUNT_CLASS : f.failing ? " is-failing" : "")}>{f.count}</span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
          {/* The magnifier last, as an icon: it opens the SAME session finder
              as the rail's "Find a session" and "/" (lib/sessionFinder) —
              one finder, however you reach it (pass-2 m12). The full command
              palette stays on its key (Ctrl+P), named in the tooltip; Overview's
              "Find a route…" searches routes, not sessions. Monochrome
              currentColor like #theme-btn — never an emoji. The id stays
              #palette-btn: tours and tips anchor on it. */}
          <button
            id="palette-btn"
            className="tb-item"
            type="button"
            title={"Find a session by name, branch, task or device" + keys("filter") + " — every command: the palette" + keys("palette")}
            aria-label="Find a session"
            onClick={() => openSessionFinder()}
          >
            <svg
              viewBox="0 0 24 24"
              width="15"
              height="15"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
            >
              <circle cx="10.5" cy="10.5" r="6" />
              <path d="M15 15l5 5" />
            </svg>
          </button>
        </nav>
      </div>
      {/* No title= on the wordmark: .tb-brand is pointer-events:none so the
          window-drag works across it, which also means a tooltip can never
          fire. The version sits beside the wordmark (the owner wants to see
          what is running at a glance, dev builds included) and opens What's
          new: a button that takes the pointer back from .tb-brand. */}
      <span className={"tb-brand" + (fit.brand ? "" : " tb-folded")} ref={brandRef}>
        MindFlock
        {(window as unknown as { mfshell?: { dev?: boolean } }).mfshell?.dev && (
          <span style={{ color: "var(--red)", fontWeight: 700 }}>-DEV</span>
        )}
        {version && (
          <button
            type="button"
            id="tb-version-word"
            className="tb-version-word"
            title="What's new"
            onClick={openWhatsNew}
          >
            v{version}
          </button>
        )}
      </span>
      {/* The drag tail, and at its right end the gauges (usage, CPU, Mem):
          always in sight, out of the rail. */}
      <div className="tb-drag">
        <TopGauges ref={gaugesRef} />
      </div>
      {/* macOS: the mirror of .tb-left. Ordered so the logo anchors the far
          corner, the way it does on the left everywhere else. */}
      {mac && (
        <div className="tb-end">
          {showMic && <TopBarMic />}
          <NotificationsBell />
          {themeToggle}
          {logo}
        </div>
      )}
      {/* Feature tips (lib/featureTips): one card at a time, portalled. */}
      <FeatureTips />
      {barMenu.menu}
    </div>
  );
}
