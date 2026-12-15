/** Basic vs advanced Settings.
 *
 * A new user came to point MindFlock at a repo and a tracker and run agents;
 * the other screens (other machines, the phone, people, accounts, providers'
 * internals, orchestration, extensions, troubleshooting) are real features
 * but noise on day one. So the nav shows the basic screens until the person
 * flips "Show all settings" (was "Show advanced settings") at its foot, and the advanced controls that
 * live ON a basic screen sit in an <AdvancedFold> there: closed in basic
 * mode, open in advanced mode.
 *
 * The choice is a synced pref (`prefs.settings_advanced`, localStorage
 * `mf_settings_advanced` as the cache — lib/prefs.ts), so it follows the
 * person to their other devices like the theme does; it is never a
 * per-browser first-run flag.
 *
 * A deep link (palette, a Connections card, gotoScreen, lib/openSettings)
 * to an advanced screen still lands on it in basic mode: the active screen
 * is always in the nav — at the END, under an "Advanced" heading — without
 * flipping the saved mode. At the end, because in its usual place the
 * heading sat above it and every basic screen after it (Workspace and
 * Appearance read as advanced ones). */

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { lsKeyFor, notePrefWrite, readLocal, writeLocal, type KV } from "../../lib/prefs";
import "./settingsMode.css";

/** The localStorage key the pref is cached under. */
export const ADVANCED_LS = lsKeyFor("settings_advanced");

/** Whether this person chose to see advanced settings (default: no). */
export function readAdvancedMode(kv?: KV | null): boolean {
  return readLocal("settings_advanced", kv) === true;
}

/** Save the choice locally and queue it for the server (and so every one of
 * the person's devices). */
export function writeAdvancedMode(on: boolean, kv?: KV | null): void {
  writeLocal("settings_advanced", on, kv);
  notePrefWrite(ADVANCED_LS, kv);
}

/** The slice of a screen definition this module needs. */
export interface ModeScreen {
  key: string;
  group?: string;
  advanced?: boolean;
}

/** The screens the nav lists: every screen in advanced mode; in basic mode
 * the basic ones, in order, then the active screen when it is advanced (a
 * deep link landed there — the nav must show where you are) last, so its
 * "Advanced" heading never sits over a basic screen. */
export function navScreens<T extends ModeScreen>(screens: readonly T[], advanced: boolean, active: string): T[] {
  if (advanced) return [...screens];
  const basic = screens.filter((s) => !s.advanced);
  const peek = screens.find((s) => s.advanced && s.key === active);
  return peek ? [...basic, peek] : basic;
}

/** The heading to draw before nav item `i` of `shown`, or "" for none: the
 * group heading at each group's first screen, in both modes (the 2026-12
 * sweep's nav: the short list grouped too — Agents, Projects, Devices and
 * people — tested better than a flat list of seven). In basic mode a peeked
 * advanced screen sits last under "Advanced" instead, so it does not pass
 * for a basic one. */
export function navHeading(shown: readonly ModeScreen[], i: number, advanced: boolean): string {
  const s = shown[i];
  if (!advanced && s.advanced) return shown[i - 1]?.advanced ? "" : "Advanced";
  return s.group && s.group !== shown[i - 1]?.group ? s.group : "";
}

/** The switch's words. "All", not "advanced": what it hides is not expert,
 * just rarer (People, Security, logs). */
export const SHOW_ALL = "Show all settings";
export const SHOW_FEWER = "Show fewer settings";

/** The line under the switch in basic mode: how many screens it adds, and
 * the first few by name, so a person can tell whether what they want is
 * behind it ("11 more: Custom agents, Local model, …"). */
export function moreLine(hidden: readonly string[], names = 4): string {
  if (!hidden.length) return "";
  const shown = hidden.slice(0, names).join(", ");
  return hidden.length + " more: " + shown + (hidden.length > names ? ", …" : "");
}

/** Whether the person is in advanced mode — read by the folds on basic
 * screens (open by default in advanced mode, closed in basic). */
export const SettingsModeCtx = createContext<boolean>(false);

export function useAdvancedSettings(): boolean {
  return useContext(SettingsModeCtx);
}

/** The foot-of-nav switch. */
export function AdvancedToggle({
  advanced,
  hidden,
  onChange,
}: {
  advanced: boolean;
  /** The labels of the screens basic mode leaves out, in nav order. */
  hidden: readonly string[];
  onChange(on: boolean): void;
}) {
  const more = advanced ? "" : moreLine(hidden);
  return (
    <div className="set-mode-foot" data-tour="settings-advanced">
      <button
        type="button"
        id="settings-advanced-toggle"
        className="set-mode-toggle"
        aria-pressed={advanced}
        onClick={() => onChange(!advanced)}
      >
        {advanced ? SHOW_FEWER : SHOW_ALL}
      </button>
      {more ? <span className="set-mode-more">{more}</span> : null}
    </div>
  );
}

/** An "Advanced" section on a screen: power-user rows, folded. In basic mode
 * it is a CLOSED fold, so a rare setting is one click away on the screen it
 * belongs to rather than missing until the person finds the nav's "Show
 * advanced settings" (the 2026-12 settings sweep: "keep this computer awake"
 * and "make room when the CPU is busy" were unreachable from basic mode, and
 * Settings search could not name them). In advanced mode it starts open; the
 * person can collapse it either way.
 *
 * `basic` is kept for the callers that set it (Notifications' phone alerts
 * and longer alert list): it now changes nothing, since every fold shows in
 * basic mode. */
export function AdvancedFold({
  id,
  summary = "Advanced",
  defaultOpen,
  children,
}: {
  id: string;
  summary?: string;
  /** Kept for callers: every fold now shows (closed) in basic mode. */
  basic?: boolean;
  /** Whether it starts open; default: open in advanced mode. `false` keeps a
   * long, rarely-needed section (Connections' "More connections") folded
   * until asked for, whatever the mode. */
  defaultOpen?: boolean;
  children: ReactNode;
}) {
  const advanced = useAdvancedSettings();
  const initial = defaultOpen ?? advanced;
  const [open, setOpen] = useState(initial);
  useEffect(() => setOpen(initial), [initial]);
  return (
    <details
      className="pr-advanced set-adv-fold"
      id={id}
      data-advanced-fold=""
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>{summary}</summary>
      <div className="pr-advanced-body set-adv-fold-body">{children}</div>
    </details>
  );
}
