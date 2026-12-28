/** Help: the one `?` (SPEC §5.7, T-143, OD-61). In the upper bar between ⋯
 * and the gear ("Help · F1"); the sidebar foot has no `?` and ⋯ More has no
 * Help row: one Help, one place. A ui/Menu, 280 px, under the button:
 *
 *   Ask how something works…      the docs' answer and where it is
 *                                 (lib/helpAsk; SPEC §12.2 S52, as in 0.24)
 *   Stop all…                     Routes › Running by itself and its own
 *                                 Stop all confirm, which still asks first
 *                                 (judge 8, finding 5: it was found only by
 *                                 typing "stop" in the top box)
 *   Keyboard shortcuts   Ctrl /   the shortcut sheet (palette/ShortcutsSheet)
 *   Docs ↗                        the docs, in the browser
 *   Show me around (1 min)        the one tour, again (onboarding/
 *                                 WelcomeTour `showMeAround`; first-time
 *                                 judge, finding 10: it could not be found)
 *   What's new in 0.24            What's new (What moved for someone who
 *                                 updated from 0.x: whatsNew/open.ts)
 *   Report a problem…             ./ReportProblem; while agents' drafts wait
 *                                 it says "2 drafts from your agents" and
 *                                 opens them, with Send (feedback/
 *                                 FeedbackDialog; S53)
 *   About this page   Routes      the open view's card (./AboutPage)
 *   ─────────
 *   MindFlock 1.0.0   ✓ Up to date   (or Update ready · Restart)
 *
 * Its id is in the keymap's POPOVER_IDS, so a Delete or Ctrl+W pressed in it
 * never reaches the session behind. F1 opens it from anywhere (lib/keymap
 * "help"). A guest link has no Report a problem and no drafts (the server
 * refuses a guest both). */

import { useEffect, useState, useSyncExternalStore } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { Tooltip } from "../ui/Tooltip";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { useUi } from "../../state/store";
import { useConfig, useDoctor } from "../../state/queries";
import { api } from "../../api/client";
import { openFeedback, useFeedbackDrafts } from "../../lib/feedback";
import { openAskHelp } from "../../lib/helpAsk";
import { openStopAll } from "../../lib/stopAllOpen";
import { openWhatsNew } from "../whatsNew/open";
import { openSettings } from "../../lib/openSettings";
import { keymapVersion, subscribeKeymap } from "../../lib/keymap";
import { inShell } from "../../lib/shell";
import { useNeedsYouPage } from "../../lib/todoHub";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { engineVersion } from "../sidebar/engineVersion";
import { SHOW_ME_AROUND, showMeAround } from "../onboarding/WelcomeTour";
import { barViewOf } from "../bars/BottomBar";
import { pageWords, type PageId } from "../../words";
import { pageOf } from "./AboutPage";
import { docsUrl, openInBrowser, openReportProblem, useHelpUi } from "./helpUi";

/** Where the running release stands, for the menu's footer. */
export type UpdateLine =
  /** The desktop app downloaded this version: Restart installs it. */
  | { kind: "ready"; version: string }
  /** A newer release is out (not downloaded here). */
  | { kind: "available"; version: string }
  | { kind: "current" }
  /** Not looked up (updates off, no network): only the version. */
  | { kind: "unknown" };

export interface HelpState {
  /** The running version ("1.0.0"), "" for a development build. */
  version: string;
  update: UpdateLine;
  /** The shortcut sheet's key as shown ("Ctrl+/"). */
  sheetKey?: string;
  /** The open view's About card, or null (Settings, a session page). */
  page: PageId | null;
  /** Reports an agent drafted that wait to be read. */
  drafts: number;
  guest: boolean;
}

export interface HelpActions {
  ask(): void;
  /** Routes › Running by itself, its Stop all confirm open. */
  stopAll(): void;
  shortcuts(): void;
  docs(): void;
  tour(): void;
  whatsNew(): void;
  report(): void;
  about(page: PageId): void;
  drafts(): void;
  restart(): void;
  updates(): void;
}

/** Help's row for stopping everything, and its second line. */
export const STOP_ALL_ROW = "Stop all…";
export const STOP_ALL_SUB = "Everything running by itself · asks first";

/** "What's new in 1.0" from "1.0.3"; plain "What's new" without one. */
export function whatsNewLabel(version: string): string {
  const m = /^(\d+)\.(\d+)/.exec(version || "");
  return m ? "What's new in " + m[1] + "." + m[2] : "What's new";
}

/** "2 drafts from your agents": the reports the report_issue tool drafted. */
export function draftsLine(n: number): string {
  return n === 1 ? "1 draft from your agents" : n + " drafts from your agents";
}

/** The menu's rows, in order (SPEC §5.7). Pure, for the test. */
export function helpEntries(s: HelpState, a: HelpActions): MenuEntry[] {
  const out: MenuEntry[] = [
    ...(s.guest ? [] : [{ id: "ask", label: "Ask how something works…", icon: "help" as const, onSelect: a.ask }]),
    // How to stop everything, where a newcomer looks for it (judge 8,
    // finding 5). The confirm still asks before anything stops.
    ...(s.guest ? [] : [{ id: "stop-all", label: STOP_ALL_ROW, icon: "stop" as const, sub: STOP_ALL_SUB, onSelect: a.stopAll }]),
    { id: "shortcuts", label: "Keyboard shortcuts", icon: "keyboard", shortcut: s.sheetKey, onSelect: a.shortcuts },
    { id: "docs", label: "Docs", icon: "external", onSelect: a.docs },
    // The one tour, again: after the welcome card has gone it was nowhere.
    // A guest link has no + New for it to show.
    ...(s.guest ? [] : [{ id: "tour", label: SHOW_ME_AROUND, icon: "play" as const, onSelect: a.tour }]),
    { id: "whats-new", label: whatsNewLabel(s.version), icon: "update", onSelect: a.whatsNew },
  ];
  // While agents' drafts wait, Report a problem… opens them (with Send).
  if (!s.guest)
    out.push(
      s.drafts > 0
        ? { id: "report", label: "Report a problem…", icon: "send", sub: draftsLine(s.drafts), onSelect: a.drafts }
        : { id: "report", label: "Report a problem…", icon: "send", onSelect: a.report },
    );
  if (s.page) {
    const page = s.page;
    out.push({ id: "about", label: "About this page", icon: "help", detail: pageWords(page).name, onSelect: () => a.about(page) });
  }
  out.push({ kind: "group" });
  const name = "MindFlock" + (s.version ? " " + s.version : "");
  const u = s.update;
  if (u.kind === "ready") {
    out.push({ id: "version", label: "Update ready · Restart", icon: "update", detail: "v" + u.version, onSelect: a.restart });
  } else if (u.kind === "available") {
    out.push({ id: "version", label: name, icon: "update", detail: u.version + " is out", onSelect: a.updates });
  } else if (u.kind === "current") {
    out.push({ id: "version", label: name, icon: "check", disabled: "Up to date" });
  } else {
    out.push({ id: "version", label: name, icon: "update", detail: "Updates", onSelect: a.updates });
  }
  return out;
}

/** The desktop shell's update bridge (electron/preload.js `mfupdate`). */
type UpdateBridge = {
  state?: () => Promise<{ app?: { state?: string; version?: string } } | null>;
  install?: () => Promise<unknown>;
};

function updateBridge(): UpdateBridge | null {
  if (typeof window === "undefined") return null;
  return (window as unknown as { mfupdate?: UpdateBridge }).mfupdate ?? null;
}

/** Read the update state when the menu opens (never polled from here). */
function useUpdateLine(open: boolean): UpdateLine {
  const [line, setLine] = useState<UpdateLine>({ kind: "unknown" });
  useEffect(() => {
    if (!open) return;
    let live = true;
    const shell = updateBridge();
    const fromServer = () =>
      api<{ checked?: boolean; available?: boolean; latest?: string }>("/api/update/check")
        .then((c) => {
          if (!live) return;
          if (c?.available && c.latest) setLine({ kind: "available", version: String(c.latest).replace(/^v/i, "") });
          else if (c?.checked) setLine({ kind: "current" });
        })
        .catch(() => {});
    if (shell?.state) {
      void shell
        .state()
        .then((s) => {
          if (!live) return;
          if (s?.app?.state === "ready") setLine({ kind: "ready", version: String(s.app.version || "").replace(/^v/i, "") || "new" });
          else void fromServer();
        })
        .catch(() => void fromServer());
    } else void fromServer();
    return () => {
      live = false;
    };
  }, [open]);
  return line;
}

export function HelpMenu() {
  const guest = !!useConfig().data?.guest;
  const drafts = useFeedbackDrafts(!guest);
  const m = useMenuTrigger();
  useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
  const version = engineVersion(useDoctor().data?.version);
  const update = useUpdateLine(m.open);
  const view = useUi((s) => s.view);
  const incoming = useUi((s) => s.openDialog === "intake");
  const needsYouPage = useNeedsYouPage();
  const page = pageOf(incoming ? "incoming" : barViewOf(view), needsYouPage, view === "sky");
  const menuAsk = useHelpUi((s) => s.menuAsk);

  // F1: open (or close) this menu, as a click on the ? does.
  useEffect(() => {
    if (menuAsk) m.triggerProps.onClick();
  }, [menuAsk]); // eslint-disable-line react-hooks/exhaustive-deps

  const helpKey = usableShortcuts("help", !inShell())[0];
  const entries = helpEntries(
    { version, update, sheetKey: usableShortcuts("sheet", !inShell())[0], page, drafts, guest },
    {
      shortcuts: () => useUi.getState().openDialogFor("shortcuts"),
      docs: () => openInBrowser(docsUrl()),
      tour: () => showMeAround(),
      whatsNew: () => openWhatsNew(),
      ask: () => openAskHelp(),
      stopAll: () => openStopAll(),
      report: () => openReportProblem(),
      about: (p) => useHelpUi.getState().openAbout(p),
      drafts: () => openFeedback(),
      restart: () => void updateBridge()?.install?.(),
      updates: () => openSettings("advanced"),
    }
  );
  const draftLine = drafts === 1 ? "an agent drafted a report for you to read" : drafts + " reports drafted by agents wait for you to read";
  return (
    <>
      <Tooltip label="Help" kbd={helpKey}>
        <button
          {...m.triggerProps}
          id="tb-help-btn"
          type="button"
          className={btnClass("ghost", "sm") + " tb-icon"}
          aria-label={drafts > 0 ? "Help, " + draftLine : "Help"}
        >
          <Icon name="help" size={16} />
          {drafts > 0 && <span className="tb-dot" aria-hidden="true" />}
        </button>
      </Tooltip>
      {m.open && <Menu {...m.menuProps} id="help-menu" label="Help" side="bottom" align="end" width={280} entries={entries} />}
    </>
  );
}
