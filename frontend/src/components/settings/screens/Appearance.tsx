/** Settings → Appearance (partial 102 + section 17's appearance wiring):
 * surface + accent swatch pickers, then the comfort switches — Reduce motion,
 * Take a break, Idle flock — which moved here from General (they are about
 * how the app looks and feels, not about the work). Server (ui.accent / ui.surface) is the
 * source of truth; localStorage (cs_accent / cs_surface) is the pre-paint
 * cache the inline <head> script reads. */

import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import {
  BREAK_MAX_MINUTES,
  BREAK_MIN_MINUTES,
  clampBreakMinutes,
  clampIdleMinutes,
  IDLE_MAX_MINUTES,
  IDLE_MIN_MINUTES,
} from "../../../lib/breakTimer";
import { rethemeAll } from "../../../lib/terminals";
import {
  clampTermFontSize,
  onTermFontChange,
  setTermFontSize,
  TERM_FONT_SIZE_MAX,
  TERM_FONT_SIZE_MIN,
  termFontSize,
} from "../../../lib/terminalFont";
import { toast } from "../../../lib/toast";
import { flashSaved } from "../savedCue";
import { setTheme } from "../../../lib/theme";
import { useUi } from "../../../state/store";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";

/* The aviary, in the order theme.css defines it: the quiet sets, then round the
   color wheel by the hue the window wears. Where a name exists in both
   dimensions the key is shared ("cardinal" is the red accent AND the red
   surface), so the two pickers read as one palette; Swallow (default) and the
   quiet sets are surface-only.

   No colours here on purpose: each swatch is a <ThemePreview>, painted by
   theme.css itself, so it shows the set exactly as it will look. */
const SURFACES: Array<[key: string, label: string]> = [
  ["", "Swallow"],
  ["raven", "Raven"],
  ["heron", "Heron"],
  ["owl", "Owl"],
  ["wren", "Wren"],
  ["magpie", "Magpie"],
  ["cardinal", "Cardinal"],
  ["macaw", "Scarlet Macaw"],
  ["pheasant", "Golden Pheasant"],
  ["oriole", "Oriole"],
  ["lorikeet", "Rainbow Lorikeet"],
  ["roller", "Lilac-breasted Roller"],
  ["goldfinch", "Goldfinch"],
  ["toucan", "Toco Toucan"],
  ["quetzal", "Quetzal"],
  ["greenjay", "Green Jay"],
  ["gouldian", "Gouldian Finch"],
  ["mallard", "Mallard"],
  ["kingfisher", "Kingfisher"],
  ["peacock", "Peacock"],
  ["bluejay", "Bluejay"],
  ["bunting", "Indigo Bunting"],
  ["violetear", "Violetear"],
  ["mandarin", "Mandarin Duck"],
  ["flamingo", "Flamingo"],
];

/** What sets each quiet set apart, under its name: one descriptor, never a
 * parenthesis on the name as well (pass 2, M12 — "Wren (warm paper)" over
 * "Cream paper" said it twice). The coloured sets wear their hue in the
 * preview; the quiet ones differ by a page tint and the ink, which the
 * preview's page and card show and this line names. */
export const SURFACE_NOTES: Record<string, string> = {
  "": "Default blue-grey",
  raven: "Pure black ink",
  heron: "Neutral silver",
  owl: "Low glare, no white",
  wren: "Warm cream paper",
  magpie: "High contrast",
};

/** A surface set as a tiny window — top bar, sidebar with four session dots
 * (working, needs you, failed, waiting), and the set's PAGE colour with a
 * card on it (its panel colour and border) holding a line of text, a line of
 * secondary text and an accent button. The page around the card is what
 * tells the quiet light sets apart (blue-grey, near-white, silver, grey,
 * cream, white with a hard edge). Every part is painted with the set's own CSS
 * variables: the element carries data-surface / data-mode, which theme.css
 * and tokens.css match (see theme.css "PREVIEWS"), so what you see is the
 * real palette in the mode you're in, wearing the accent you picked. */
function ThemePreview({ surface, light }: { surface: string; light: boolean }) {
  return (
    <span className="theme-preview" data-surface={surface} data-mode={light ? "light" : "dark"} aria-hidden="true">
      <span className="tp-bar" />
      <span className="tp-side">
        <i className="tp-dot tone-working" />
        <i className="tp-dot tone-attention" />
        <i className="tp-dot tone-broken" />
        <i className="tp-dot tone-waiting" />
      </span>
      <span className="tp-win">
        <span className="tp-card">
          <span className="tp-text">Aa</span>
          <span className="tp-muted" />
          <span className="tp-btn" />
        </span>
      </span>
    </span>
  );
}

// The accent swatches: a dot painted by theme.css's own accent block for that
// key (data-accent-preview), in the current mode.
const ACCENTS: Array<[string, string]> = [
  ["", "Violetear (default)"],
  ["cardinal", "Cardinal"],
  ["oriole", "Oriole"],
  ["goldfinch", "Goldfinch"],
  ["quetzal", "Quetzal"],
  ["bluejay", "Bluejay"],
  ["bunting", "Indigo Bunting"],
  ["flamingo", "Flamingo"],
  ["pheasant", "Golden Pheasant"],
  ["heron", "Heron"],
];

interface Dim {
  field: "accent" | "surface";
  attr: string;
  lsKey: string;
}

const DIMS: Record<string, Dim> = {
  accent: { field: "accent", attr: "data-accent", lsKey: "cs_accent" },
  surface: { field: "surface", attr: "data-surface", lsKey: "cs_surface" },
};

/** (Re)apply the cached appearance attributes on <html> — called once at
 * startup from main.tsx. */
export function applyStoredAppearance() {
  for (const dim of Object.values(DIMS)) {
    let saved = "";
    try {
      saved = localStorage.getItem(dim.lsKey) || "";
    } catch {
      /* storage unavailable */
    }
    if (saved) document.documentElement.setAttribute(dim.attr, saved);
    else document.documentElement.removeAttribute(dim.attr);
  }
}

/** The accent this browser has cached ("" = default). */
export function storedAccent(): string {
  try {
    return localStorage.getItem(DIMS.accent.lsKey) || "";
  } catch {
    return "";
  }
}

/** Take an accent chosen elsewhere — `ui.accent` synced from another of your
 * devices (lib/prefsSync.ts). Same paint as picking a swatch here, minus the
 * POST: the server already holds it, and writing it back would re-stamp it as
 * this device's own edit. */
export function adoptAccent(name: string) {
  const dim = DIMS.accent;
  if (name) document.documentElement.setAttribute(dim.attr, name);
  else document.documentElement.removeAttribute(dim.attr);
  try {
    if (name) localStorage.setItem(dim.lsKey, name);
    else localStorage.removeItem(dim.lsKey);
  } catch {
    /* storage unavailable */
  }
  rethemeAll();
}

function current(dim: Dim): string {
  return document.documentElement.getAttribute(dim.attr) || "";
}

function apply(dim: Dim, name: string) {
  if (name) document.documentElement.setAttribute(dim.attr, name);
  else document.documentElement.removeAttribute(dim.attr);
  try {
    if (name) localStorage.setItem(dim.lsKey, name);
    else localStorage.removeItem(dim.lsKey);
  } catch {
    /* storage unavailable */
  }
  // Cosmetic: a failed save stays per-browser — and says so, rather than
  // the next sync quietly putting the old one back.
  api("/api/settings", { json: { ui: { [dim.field]: name } } }).catch((e) =>
    toast(
      "Couldn't save the " + dim.field + " for your other devices — " +
        ((e as Error)?.message || "the server refused it"),
      { duration: 8000 }
    )
  );
  rethemeAll(); // open terminals pick up the new canvas/cursor colors
}

export function Appearance(_: ScreenProps) {
  const themeLight = useUi((s) => s.themeLight);
  const [accent, setAccent] = useState(() => current(DIMS.accent));
  const [surface, setSurface] = useState(() => current(DIMS.surface));

  const surfaceSwatch = ([name, label]: [string, string]) => (
    <button
      key={name || "default"}
      type="button"
      className={"accent-swatch surface-swatch" + (surface === name ? " active" : "")}
      data-surface-choice={name}
      onClick={() => {
        setSurface(name);
        apply(DIMS.surface, name);
      }}
    >
      <ThemePreview surface={name} light={themeLight} />
      <span className="sw-label">{label}</span>
      {SURFACE_NOTES[name] && <span className="sw-note">{SURFACE_NOTES[name]}</span>}
    </button>
  );

  return (
    <>
      <h3 className="set-section-title">Mode</h3>
      <p className="set-hint">Every theme below has both. The theme button in the top bar switches too.</p>
      <div id="mode-swatches" className="accent-swatches" role="radiogroup" aria-label="Light or dark">
        {(
          [
            [false, "Dark"],
            [true, "Light"],
          ] as const
        ).map(([isLight, label]) => (
          <button
            key={label}
            type="button"
            role="radio"
            aria-checked={themeLight === isLight}
            className={"accent-swatch" + (themeLight === isLight ? " active" : "")}
            data-mode-choice={isLight ? "light" : "dark"}
            onClick={() => setTheme(isLight)}
          >
            {label}
          </button>
        ))}
      </div>
      <h3 className="set-section-title">Theme</h3>
      <p className="set-hint">
        Each preview is the theme itself: its bar, sidebar, page and a card on it, text, an
        accent button and the working, needs-you, failed and waiting colours.
      </p>
      <div id="surface-swatches" className="accent-swatches">
        {SURFACES.map(surfaceSwatch)}
      </div>
      <h3 className="set-section-title">Accent</h3>
      <p className="set-hint">Highlights, buttons and the terminal cursor. Mix with any theme.</p>
      <div id="accent-swatches" className="accent-swatches">
        {ACCENTS.map(([name, label]) => (
          <button
            key={name || "default"}
            type="button"
            className={"accent-swatch" + (accent === name ? " active" : "")}
            data-accent-choice={name}
            onClick={() => {
              setAccent(name);
              apply(DIMS.accent, name);
            }}
          >
            <span
              className="sw-dot theme-preview"
              data-accent-preview={name}
              data-mode={themeLight ? "light" : "dark"}
            />
            {label}
          </button>
        ))}
      </div>
      <h3 className="set-section-title">Comfort</h3>
      <ReduceMotionRow />
      <SkyBirdsRow />
      <TakeABreakRow />
      <IdleFlockRow />
      <h3 className="set-section-title">Terminal</h3>
      <TerminalFontSizeRow />
    </>
  );
}

/** Terminal font size (`ui.terminal_font_size`, synced): every open terminal
 * takes the new size at once (lib/terminalFont), then the setting is saved
 * so your other devices and windows follow. Same sentence-with-a-field shape
 * as the break row below. */
function TerminalFontSizeRow() {
  const [size, setSize] = useState(termFontSize);
  const [draft, setDraft] = useState(String(size));
  useEffect(
    () =>
      onTermFontChange((why) => {
        if (why === "size") setSize(termFontSize());
      }),
    [],
  );
  useEffect(() => setDraft(String(size)), [size]);

  const commit = (el: HTMLInputElement) => {
    const raw = el.value;
    const next = clampTermFontSize(raw === "" ? size : raw);
    setDraft(String(next));
    if (next === size) return;
    setTermFontSize(next);
    setSize(next);
    api("/api/settings", { json: { ui: { terminal_font_size: next } } })
      .then(() => {
        if (!flashSaved(el)) toast("Terminal font size " + next + " px");
      })
      .catch((e: unknown) => {
        const why = e instanceof Error ? e.message : "";
        toast("Couldn't save the terminal font size" + (why ? ": " + why : ""));
      });
  };

  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Font size</span>
        <span className="set-hint notif-rule-desc break-every">
          Text in every terminal is{" "}
          <input
            type="number"
            aria-label="Terminal font size in pixels"
            data-setting="ui.terminal_font_size"
            min={TERM_FONT_SIZE_MIN}
            max={TERM_FONT_SIZE_MAX}
            step={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={(e) => commit(e.target)}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            }}
          />{" "}
          px.
        </span>
      </span>
    </div>
  );
}

/** Reduce motion: while an agent is running, cover its terminal with a static
 * "running" panel instead of the live (flickering) output — easier on the eyes.
 * Off by default; the cover lifts on interaction (see Pane's RunningCover). */
function ReduceMotionRow() {
  const reduceMotion = useUi((s) => s.reduceMotion);
  const setReduceMotion = useUi((s) => s.setReduceMotion);
  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Reduce motion</span>
        <span className="set-hint notif-rule-desc">
          Hide a running agent's scrolling output behind a still panel.
          <InfoTip>
            Clicking, scrolling or typing in that window brings the live output back; the panel
            returns after 10 seconds with no input. Only the Agent tab is covered.
          </InfoTip>
        </span>
      </span>
      {/* label wraps only the switch, so clicking the row text no longer flips it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={reduceMotion}
          onChange={(e) => {
            setReduceMotion(e.target.checked);
            if (!flashSaved(e.target)) toast(e.target.checked ? "Reduce motion on" : "Reduce motion off");
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** Birds in the Sky: the ambient flock drifting across the Sky's background
 * (SkyFlock). Off by default; on, the flock flies. Either way the weather
 * (clouds, the night tint) and the birds on your chains stay. */
function SkyBirdsRow() {
  const on = useUi((s) => s.skyBirds);
  const setOn = useUi((s) => s.setSkyBirds);
  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Birds in the Overview</span>
        <span className="set-hint notif-rule-desc">A flock drifting across the Overview's background. Off by default; the birds on your routes always stay.</span>
      </span>
      <label className="ca-switch">
        <input
          type="checkbox"
          aria-label="Birds in the Overview"
          checked={on}
          onChange={(e) => {
            setOn(e.target.checked);
            if (!flashSaved(e.target)) toast(e.target.checked ? "Birds in the Overview on" : "Birds in the Overview off");
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** Take a break: a reminder on a timer, with the flock from mindflock.ai flying
 * over your grid. Snooze pushes it back five minutes; "Resume Working" restarts
 * the full interval. Off by default — an app that interrupts you uninvited is a
 * worse app.
 *
 * The row's whole description is the sentence it configures, with the interval
 * editable in place. Shown whether or not the switch is on, because it is what
 * tells you what the switch does. */
function TakeABreakRow() {
  const on = useUi((s) => s.breakReminder);
  const every = useUi((s) => s.breakEveryMin);
  const setOn = useUi((s) => s.setBreakReminder);
  const setEvery = useUi((s) => s.setBreakEveryMin);
  // Local text state so the field can be empty mid-edit; the store only ever
  // sees a clamped whole number (typing "9" on the way to "90" would otherwise
  // be clamped to the 5-minute floor and eat the keystroke).
  const [draft, setDraft] = useState(String(every));
  useEffect(() => setDraft(String(every)), [every]);

  const commit = (el: HTMLInputElement) => {
    const raw = el.value;
    const next = clampBreakMinutes(raw === "" ? every : raw);
    setEvery(next);
    setDraft(String(next));
    if (!flashSaved(el) && on) toast("Break reminder every " + next + " min");
  };

  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Take a break</span>
        <span className="set-hint notif-rule-desc break-every">
          Reminder to take a break every{" "}
          <input
            type="number"
            aria-label="Minutes between break reminders"
            min={BREAK_MIN_MINUTES}
            max={BREAK_MAX_MINUTES}
            step={5}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={(e) => commit(e.target)}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            }}
          />{" "}
          minutes.
        </span>
      </span>
      {/* label wraps only the switch, so clicking the row text no longer flips it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            setOn(e.target.checked);
            if (!flashSaved(e.target)) {
              toast(e.target.checked ? "Break reminder on — every " + every + " min" : "Break reminder off");
            }
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

/** The idle flock: birds over the grid once nobody has touched this window for
 * a while. On by default, and the one animation in the app that is safe to
 * leave on — it can only appear when you are not there to be interrupted. The
 * delay is the same sentence-with-a-field shape as the break row above.
 *
 * "Touched" means a click, a keystroke, a scroll or a tap in THIS window; a
 * drifting mouse and a streaming agent are not you (see breaks/useIdle). */
function IdleFlockRow() {
  const on = useUi((s) => s.idleFlock);
  const after = useUi((s) => s.idleFlockAfterMin);
  const setOn = useUi((s) => s.setIdleFlock);
  const setAfter = useUi((s) => s.setIdleFlockAfterMin);
  // Local text state so the field can be empty mid-edit — same reason as the
  // break interval: typing "1" on the way to "15" must not commit a 1.
  const [draft, setDraft] = useState(String(after));
  useEffect(() => setDraft(String(after)), [after]);

  const commit = (el: HTMLInputElement) => {
    const raw = el.value;
    const next = clampIdleMinutes(raw === "" ? after : raw);
    setAfter(next);
    setDraft(String(next));
    if (!flashSaved(el) && on) toast("Idle flock after " + next + " min");
  };

  return (
    <div className="set-row set-switch-row">
      <span className="notif-rule-text">
        <span className="set-label">Idle flock</span>
        <span className="set-hint notif-rule-desc break-every">
          Fly the flock over your grid after{" "}
          <input
            type="number"
            aria-label="Minutes idle before the flock appears"
            min={IDLE_MIN_MINUTES}
            max={IDLE_MAX_MINUTES}
            step={5}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={(e) => commit(e.target)}
            onKeyDown={(e) => {
              if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            }}
          />{" "}
          minutes of no input. The first touch sends them home.
        </span>
      </span>
      {/* label wraps only the switch, so clicking the row text no longer flips it */}
      <label className="ca-switch">
        <input
          type="checkbox"
          checked={on}
          onChange={(e) => {
            setOn(e.target.checked);
            if (!flashSaved(e.target)) {
              toast(e.target.checked ? "Idle flock on — after " + after + " min" : "Idle flock off");
            }
          }}
        />
        <span className="ca-slider" />
      </label>
    </div>
  );
}

