/** The upper bar (SPEC §5.1): what you do, app-wide, and the window itself.
 * 38 px on --panel; in the desktop app it is the window's title bar
 * (§5.1.1). Left to right:
 *
 *   [macOS: 76 px kept free for the traffic lights]
 *   logo + "MindFlock"   What's new in 1.0 (DEV builds add a red DEV chip;
 *                        no version number here: Help shows it)
 *   sidebar toggle       Sidebar · Ctrl+B
 *   a hairline, + New    the primary button: New session · Alt+N
 *   ░ drag ░ the top box (centred on the window, ≤ 540 px; T-020) ░ drag ░
 *   bell · ⋯ More · ? Help · Settings
 *   [Windows/Linux: – □ ✕, drawn by the shell today (#mf-winctl); T-142]
 *
 * The two side groups take equal flex so the box sits on the window's
 * centre, and keep their full width (min-width: max-content), so at 1024 px
 * nothing collides: the box gives way, never the buttons, and each drag
 * gutter keeps at least 16 px (TopBar.css).
 *
 * The views moved to the lower bar (LowerBar.tsx); usage and memory to the
 * bottom bar (T-018); the theme toggle, Shared files, Prompts, Recently
 * closed, Favorites, an update that is ready and the windows of their own
 * into ⋯ More (`moreEntries`). Router is the top box's job (T-020) and keeps
 * Alt+P; Ideas keeps its palette row until Your list holds it. Schedule keeps
 * Alt+S and, until Incoming › Scheduled holds it (T-053), a row of ⋯ that
 * says how many scheduled runs failed (the old Schedule button was the only
 * place that said so). */

import { useEffect, useState, useSyncExternalStore, type CSSProperties } from "react";
import { useUi } from "../state/store";
import { useTestPlans } from "../state/queries";
import { Icon } from "../icons";
import { rethemeAll } from "../lib/terminals";
import { NotificationsBell } from "./NotificationsBell";
import { TopBarMic } from "./TopBarMic";
import { redrawFavicon } from "./EventToasts";
import { THEME_CHANGED } from "../lib/prefs";
import { setTheme } from "../lib/theme";
import { hasNativeWindowControls, inShell, isFullScreen, onFullScreenChanged } from "../lib/shell";
import { openSettings } from "../lib/openSettings";
import { keymapVersion, subscribeKeymap } from "../lib/keymap";
import { usableShortcuts } from "./palette/ShortcutsSheet";
import { newSession } from "../lib/viewMode";
import { openWhatsNew } from "./whatsNew/WhatsNew";
import { openSessionFinder } from "../lib/sessionFinder";
import { FeatureTips } from "./tips/FeatureTips";
import { HelpMenu } from "./sidebar/HelpMenu";
import { registerBarItem } from "./bars/registry";
import { useBarItemShown, useBarMenu } from "./bars/BarItem";
import { btnClass } from "./ui/Button";
import { Kbd } from "./ui/Kbd";
import { Menu, useMenuTrigger, type MenuEntry, type MenuItem } from "./ui/Menu";
import { Tooltip } from "./ui/Tooltip";
import { usePopouts } from "../lib/popout";
import { poppedOutEntries, poppedOutMenuEntries } from "./PoppedOutMenu";
import { useHubUi } from "../lib/hub";
import { useScheduleStatus } from "../lib/useScheduleStatus";
import { failingSchedules } from "../lib/templates";
import "./TopBar.css";

// The upper bar's optional items (SPEC §5.1 "All three bars"): right-click
// on the bar turns each off or on. The bar is drawn by hand (the top box and
// the window buttons have slots of their own), so these are registered for
// that menu and placed below.
registerBarItem({
  id: "upper.mic",
  bar: "upper",
  zone: "center",
  order: 20,
  label: "Mic",
  optional: true,
  render: TopBarMic,
});
registerBarItem({
  id: "upper.help",
  bar: "upper",
  zone: "right",
  order: 30,
  label: "Help",
  optional: true,
  render: () => <HelpMenu variant="bar" />,
});

/** The shortcut a tooltip shows for a keymap id: the live keymap (rebinds
 * included), and in a browser tab only keys the browser hands to the page
 * (Ctrl+N opens a browser window there: Alt+N is New). */
export function barKey(id: string, inBrowser: boolean = !inShell()): string | undefined {
  return usableShortcuts(id, inBrowser)[0];
}

/** Re-render when the keymap changes, so every tooltip's key is current. */
function useKeymapVersion(): number {
  return useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
}

// ---- ⋯ More -------------------------------------------------------------------

/** The desktop shell's update bridge (electron/preload.js `mfupdate`). */
type UpdateBridge = {
  state?: () => Promise<{ app?: { state?: string; version?: string } } | null>;
  install?: () => Promise<unknown>;
};

function updateBridge(): UpdateBridge | null {
  if (typeof window === "undefined") return null;
  return (window as unknown as { mfupdate?: UpdateBridge }).mfupdate ?? null;
}

/** How often the bar asks the shell whether an app update has downloaded. */
export const UPDATE_POLL_MS = 60_000;

/** The version of an app update the shell has downloaded and can install
 * now (its state "ready"), or "" when there is none. Browsers: never. */
export function useUpdateReady(): string {
  const [ready, setReady] = useState("");
  useEffect(() => {
    const b = updateBridge();
    if (!b?.state) return;
    let live = true;
    const ask = () =>
      void b.state!()
        .then((s) => {
          if (!live) return;
          const app = s?.app;
          setReady(app?.state === "ready" ? String(app.version || "").replace(/^v/i, "") || "new" : "");
        })
        .catch(() => {});
    ask();
    const t = setInterval(ask, UPDATE_POLL_MS);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);
  return ready;
}

export type MoreState = {
  /** A downloaded app update's version ("" when none). */
  update: string;
  /** Scheduled templates whose last run failed. */
  schedFailing?: number;
  /** The sessions and views in windows of their own, as ui/Menu entries
   * (empty when none: no row). */
  windows: MenuEntry[];
  /** How many windows of their own. */
  windowCount: number;
  light: boolean;
  /** The live keys, by keymap id. */
  key: (id: string) => string | undefined;
};

export type MoreActions = {
  restartToUpdate: () => void;
  schedule?: () => void;
  sharedFiles: () => void;
  prompts: () => void;
  recent: () => void;
  favorites: () => void;
  theme: () => void;
};

/** ⋯ More's rows (SPEC §5.1 row 7), in order: Update ready · Restart to
 * update (only when downloaded), N in their own windows › (only when some
 * are out), then Shared files, Prompts, Recently closed, Favorites, and the
 * theme. No Help row: the ? is the one Help. Pure, for the test. */
export function moreEntries(s: MoreState, a: MoreActions): MenuEntry[] {
  const out: MenuEntry[] = [];
  if (s.update) {
    out.push({
      id: "update",
      label: "Update ready · Restart to update",
      icon: "update",
      detail: s.update === "new" ? undefined : "v" + s.update,
      onSelect: a.restartToUpdate,
    });
  }
  if (s.windowCount > 0) {
    out.push({
      id: "windows",
      label: s.windowCount + (s.windowCount === 1 ? " in its own window" : " in their own windows"),
      icon: "popout",
      submenu: s.windows,
    });
  }
  if (out.length) out.push({ kind: "group" });
  const row = (id: string, label: string, icon: MenuItem["icon"], keyId: string | null, run: () => void): MenuItem => ({
    id,
    label,
    icon,
    shortcut: keyId ? s.key(keyId) : undefined,
    onSelect: run,
  });
  out.push(
    row("shared", "Shared files", "shared", "hub", a.sharedFiles),
    row("prompts", "Prompts", "send", null, a.prompts),
    row("recent", "Recently closed", "restart", "reopen", a.recent),
    row("favorites", "Favorites", "pin", null, a.favorites)
  );
  // Until Incoming › Scheduled holds it (T-053): Schedule, and what failed.
  if (a.schedule) {
    const failed = s.schedFailing || 0;
    out.push({
      ...row("schedule", "Schedule", "schedule", "schedule", a.schedule),
      detail: failed > 0 ? failed + " failed" : undefined,
    });
  }
  out.push(
    { kind: "group" },
    row("theme", s.light ? "Dark theme" : "Light theme", "moon", "theme", a.theme)
  );
  return out;
}

function MoreMenu({ light }: { light: boolean }) {
  useKeymapVersion();
  const m = useMenuTrigger();
  const update = useUpdateReady();
  const titles = usePopouts((s) => s.titles);
  const views = usePopouts((s) => s.views);
  const aliases = useUi((s) => s.aliases);
  const popped = poppedOutEntries(titles, views, (t) => aliases[t] || t);
  const openDialogFor = useUi((s) => s.openDialogFor);
  const sched = useScheduleStatus();
  const entries = moreEntries(
    {
      update,
      schedFailing: failingSchedules(sched.templates, sched.status).length,
      // The submenu lists them without the menu's own group head.
      windows: poppedOutMenuEntries(popped).slice(1),
      windowCount: popped.length,
      light,
      key: (id) => barKey(id),
    },
    {
      restartToUpdate: () => void updateBridge()?.install?.(),
      schedule: () => openDialogFor("schedule"),
      sharedFiles: () => useHubUi.getState().toggle(),
      prompts: () => openDialogFor("prompts"),
      recent: () => openDialogFor("recent"),
      favorites: () => openDialogFor("favorites"),
      theme: () => setTheme(!light),
    }
  );
  return (
    <>
      <Tooltip label={update ? "More · an update is ready" : "More"}>
        <button
          {...m.triggerProps}
          id="more-btn"
          type="button"
          className={btnClass("ghost", "sm") + " tb-icon"}
          aria-label={update ? "More, an update is ready" : "More"}
        >
          <Icon name="more" size={16} />
          {update && <span className="tb-dot" aria-hidden="true" />}
        </button>
      </Tooltip>
      {m.open && <Menu {...m.menuProps} id="more-menu" label="More" side="bottom" align="end" entries={entries} />}
    </>
  );
}

// ---- the top box's slot -----------------------------------------------------------

/** Where the top box goes (T-020): centred on the window, 180–540 px. Until
 * it lands, the slot holds what the old bar's magnifier did: the session
 * finder (one finder, however you reach it), with the mic beside it. */
function TopBoxSlot({ showMic }: { showMic: boolean }) {
  useKeymapVersion();
  const k = barKey("filter");
  const pk = barKey("palette");
  return (
    <div className="tb-box-slot" id="tb-box">
      <button
        id="palette-btn"
        type="button"
        className="tb-box"
        aria-label="Find a session"
        title={
          "Find a session by name, branch, task or device" + (k ? " · " + k : "") + (pk ? " — every command: the palette · " + pk : "")
        }
        onClick={() => openSessionFinder()}
      >
        <Icon name="search" size={14} />
        <span className="tb-box-words">Find a session…</span>
        {k && <Kbd>{k}</Kbd>}
      </button>
      {showMic && <TopBarMic />}
    </div>
  );
}

// ---- the bar ------------------------------------------------------------------------

/** The window buttons the desktop shell overlays at the right end
 * (#mf-winctl, electron/main.js) until the app draws its own (T-142): the
 * bar's right group ends where they begin. */
function useWinctlWidth(): number {
  const [w, setW] = useState(0);
  useEffect(() => {
    const read = () => {
      const el = document.getElementById("mf-winctl");
      setW(el ? Math.ceil(el.getBoundingClientRect().width) : 0);
    };
    read();
    // The shell injects it after load; it never changes size after that.
    const t = setTimeout(read, 1500);
    window.addEventListener("resize", read);
    return () => {
      clearTimeout(t);
      window.removeEventListener("resize", read);
    };
  }, []);
  return w;
}

export function TopBar() {
  const sidebarHidden = useUi((s) => s.sidebarHidden);
  const toggleSidebar = useUi((s) => s.toggleSidebar);
  // In the store: Settings → Appearance → Mode drives the same value
  // (lib/theme.ts), so ⋯'s theme row and the Mode buttons always agree.
  const light = useUi((s) => s.themeLight);
  const showMic = useBarItemShown("upper.mic");
  const showHelp = useBarItemShown("upper.help");
  const barMenu = useBarMenu("upper");
  useKeymapVersion();
  // The bar is mounted for the life of the page, which keeps the (cheap,
  // local-file) verification poll warm for the chips and the Canvas.
  useTestPlans();
  // Evaluated once: the shell can't grow or lose its title bar mid-run.
  const [mac] = useState(hasNativeWindowControls);
  // macOS hides the traffic lights in fullscreen: stop keeping their room.
  const [fullScreen, setFullScreen] = useState(false);
  const winctl = useWinctlWidth();
  const dev = !!(typeof window !== "undefined" && (window as unknown as { mfshell?: { dev?: boolean } }).mfshell?.dev);

  // Whoever changed the theme (⋯, Settings → Appearance, Ctrl+Shift+L, a
  // pref adopted from another of your devices): repaint what CSS can't reach.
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
    // Ask for the current state (a window already fullscreen at load never
    // gets a transition), then follow changes.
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

  return (
    <header
      id="topbar"
      className="mf-upper-bar"
      role="toolbar"
      aria-label="The upper bar"
      data-mac={mac ? "" : undefined}
      data-mac-lights={mac && !fullScreen ? "" : undefined}
      style={winctl ? ({ "--winctl-w": winctl + "px" } as CSSProperties) : undefined}
      {...barMenu.targetProps}
    >
      <div className="tb-side tb-side-l">
        <Tooltip label="What's new in 1.0">
          <button type="button" id="brand-logo-btn" className="tb-brand" onClick={openWhatsNew}>
            <span id="brand-logo" aria-hidden="true" />
            <span className="tb-word">MindFlock</span>
            {dev && <span className="tb-dev">DEV</span>}
          </button>
        </Tooltip>
        <Tooltip label="Sidebar" kbd={barKey("sidebar")}>
          <button
            id="sidebar-toggle"
            type="button"
            className={btnClass("ghost", "sm") + " tb-icon"}
            aria-label={sidebarHidden ? "Show the sidebar" : "Hide the sidebar"}
            aria-pressed={!sidebarHidden}
            onClick={() => toggleSidebar()}
          >
            <Icon name="sidebar" size={16} />
          </button>
        </Tooltip>
        <span className="tb-hair" aria-hidden="true" />
        <Tooltip label="New session" kbd={barKey("new")}>
          <button id="new-btn" type="button" className={btnClass("primary", "sm") + " tb-new"} onClick={() => newSession()}>
            <Icon name="plus" size={14} />
            New
          </button>
        </Tooltip>
        <span className="tb-drag" aria-hidden="true" />
      </div>
      <TopBoxSlot showMic={showMic} />
      <div className="tb-side tb-side-r">
        <span className="tb-drag" aria-hidden="true" />
        <NotificationsBell />
        <MoreMenu light={light} />
        {showHelp && <HelpMenu variant="bar" />}
        <Tooltip label="Settings" kbd={barKey("settings")}>
          <button
            id="settings-btn"
            type="button"
            className={btnClass("ghost", "sm") + " tb-icon"}
            aria-label="Open Settings"
            onClick={() => openSettings()}
          >
            <Icon name="gear" size={16} />
          </button>
        </Tooltip>
      </div>
      {/* Feature tips (lib/featureTips): one card at a time, portalled. */}
      <FeatureTips />
      {barMenu.menu}
    </header>
  );
}
