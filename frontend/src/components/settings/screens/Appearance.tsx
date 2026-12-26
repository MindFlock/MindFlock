/** Settings › Appearance (SPEC §9.3), on ui/Card + ui/Row:
 *
 *   Mode              Dark · Light (new installs start on Dark: index.html's
 *                     cs_theme_default)
 *   Your bird         the 25 bird themes, painted by theme.css; Swallow is
 *                     the default; ten in view, the rest in More options.
 *                     The one place a theme is picked.
 *   Accent            10; the default is the brand violet (Violetear) [OD-49]
 *   Density           Comfortable · Compact (state/density.ts, ui.density)
 *   Motion & comfort  Reduce motion · Birds on the Canvas · Idle flock after
 *                     · Take a break after
 *   Layout            Sidebar and Tile head: the Customize window's pages
 *   Optional items    the removed display items, back as switches that
 *                     start off (AppearanceLayout.tsx, T-162)
 *   Terminal          Font size · Scroll speed on desktop · on the phone
 *
 * Server (ui.accent / ui.surface) is the source of truth; localStorage
 * (cs_accent / cs_surface) is the pre-paint cache the inline <head> script
 * reads. */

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
import { rethemeAll, setWheelDamping } from "../../../lib/terminals";
import {
  clampTermFontSize,
  onTermFontChange,
  setTermFontSize,
  TERM_FONT_SIZE_MAX,
  TERM_FONT_SIZE_MIN,
  termFontSize,
} from "../../../lib/terminalFont";
import { toast } from "../../../lib/toast";
import { setTheme } from "../../../lib/theme";
import { useUi } from "../../../state/store";
import type { ScreenProps } from "../SettingsDialog";
import { InfoTip } from "../../InfoTip";
import { DENSITIES, DENSITY_LABELS, setDensity, useDensity, type Density } from "../../../state/density";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { Switch } from "../../ui/Switch";
import { savedAt, SettingNumberRow } from "../rows";
import { OptionalItemsCard } from "./AppearanceLayout";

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

/** How many bird themes show before Your bird's More options. */
export const BIRDS_IN_VIEW = 10;

export function Appearance(_: ScreenProps) {
  const themeLight = useUi((s) => s.themeLight);
  const [accent, setAccent] = useState(() => current(DIMS.accent));
  const [surface, setSurface] = useState(() => current(DIMS.surface));

  const surfaceSwatch = ([name, label]: [string, string]) => (
    <button
      key={name || "default"}
      type="button"
      role="radio"
      aria-checked={surface === name}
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
      <Card title="Mode">
        <Row id="mode-swatches" label="Light or dark" help="Every bird has both. The theme button in the top bar switches too.">
          <Segment
            value={themeLight ? "light" : "dark"}
            onChange={(v) => setTheme(v === "light")}
            options={[
              { value: "dark", label: "Dark" },
              { value: "light", label: "Light" },
            ]}
          />
        </Row>
      </Card>
      <Card
        title="Your bird"
        sub="Each preview is the theme itself, in the mode you are in"
        more={{
          summary: SURFACES.length - BIRDS_IN_VIEW + " more birds",
          children: (
            <div id="surface-swatches-more" className="accent-swatches set-swatch-grid" role="radiogroup" aria-label="More birds">
              {SURFACES.slice(BIRDS_IN_VIEW).map(surfaceSwatch)}
            </div>
          ),
        }}
      >
        <div id="surface-swatches" className="accent-swatches set-swatch-grid" role="radiogroup" aria-label="Your bird">
          {SURFACES.slice(0, BIRDS_IN_VIEW).map(surfaceSwatch)}
        </div>
      </Card>
      <Card title="Accent" sub="Highlights, buttons and the terminal cursor">
        <div id="accent-swatches" className="accent-swatches set-swatch-grid" role="radiogroup" aria-label="Accent">
          {ACCENTS.map(([name, label]) => (
            <button
              key={name || "default"}
              type="button"
              role="radio"
              aria-checked={accent === name}
              className={"accent-swatch" + (accent === name ? " active" : "")}
              data-accent-choice={name}
              onClick={() => {
                setAccent(name);
                apply(DIMS.accent, name);
              }}
            >
              <span className="sw-dot theme-preview" data-accent-preview={name} data-mode={themeLight ? "light" : "dark"} />
              {label}
            </button>
          ))}
        </div>
      </Card>
      <Card title="Density">
        <DensityRow />
      </Card>
      <Card title="Motion & comfort">
        <ReduceMotionRow />
        <SkyBirdsRow />
        <IdleFlockRow />
        <TakeABreakRow />
      </Card>
      <LayoutCard />
      <OptionalItemsCard />
      <Card title="Terminal">
        <TerminalFontSizeRow />
        <ScrollSpeedRow />
        <SettingNumberRow
          id="ui.mobile_scroll_speed"
          group="ui"
          field="mobile_scroll_speed"
          min={1}
          max={9}
          default={3}
          unit="lines"
          label="Scroll speed on the phone"
          help="Lines per row your finger drags on the phone page"
        />
      </Card>
    </>
  );
}

/** Density (SPEC §4.2, OD-14): Comfortable or Compact, synced (ui.density). */
function DensityRow() {
  const d = useDensity();
  return (
    <Row id="appearance-density" label="Row height" help="Compact fits more rows on small screens" default={DENSITY_LABELS.comfortable}>
      <Segment
        value={d}
        onChange={(v) => {
          void setDensity(v as Density).then(() => savedAt("appearance-density"));
        }}
        options={DENSITIES.map((k) => ({ value: k, label: DENSITY_LABELS[k] }))}
      />
    </Row>
  );
}

/** Layout: the Customize window's two pages, each opened on its own. */
function LayoutCard() {
  const openDialogFor = useUi((s) => s.openDialogFor);
  const setPage = useUi((s) => s.setCustomizePage);
  const open = (page: "sidebar" | "pane") => {
    setPage(page);
    openDialogFor("customize");
  };
  return (
    <Card title="Layout">
      <Row id="appearance-layout-sidebar" label="Sidebar" help="Which bars it shows, and in what order">
        <Button size="sm" variant="quiet" onClick={() => open("sidebar")}>
          Customize…
        </Button>
      </Row>
      <Row id="appearance-layout-tile" label="Tile head" help="The tabs and buttons along the top of a session tile">
        <Button size="sm" variant="quiet" onClick={() => open("pane")}>
          Customize…
        </Button>
      </Row>
    </Card>
  );
}

/** A whole-minutes box for the comfort rows: the store only ever sees a
 * clamped number (typing "9" on the way to "90" must not commit 9). */
function MinutesField({
  value,
  min,
  max,
  clamp,
  onCommit,
  label,
}: {
  value: number;
  min: number;
  max: number;
  clamp(raw: unknown): number;
  onCommit(n: number): void;
  label: string;
}) {
  const [draft, setDraft] = useState(String(value));
  useEffect(() => setDraft(String(value)), [value]);
  return (
    <Field
      className="set-num"
      type="number"
      label={label}
      min={min}
      max={max}
      step={5}
      value={draft}
      end={<span className="set-unit">min</span>}
      onChange={setDraft}
      onBlur={() => {
        const next = clamp(draft === "" ? value : draft);
        setDraft(String(next));
        if (next !== value) onCommit(next);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
      }}
    />
  );
}

/** Terminal font size (`ui.terminal_font_size`, synced): every open terminal
 * takes the new size at once (lib/terminalFont), then the setting is saved
 * so your other devices and windows follow. */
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

  const commit = () => {
    const next = clampTermFontSize(draft === "" ? size : draft);
    setDraft(String(next));
    if (next === size) return;
    setTermFontSize(next);
    setSize(next);
    api("/api/settings", { json: { ui: { terminal_font_size: next } } })
      .then(() => {
        if (!savedAt("ui.terminal_font_size")) toast("Terminal font size " + next + " px");
      })
      .catch((e: unknown) => {
        const why = e instanceof Error ? e.message : "";
        toast("Couldn't save the terminal font size" + (why ? ": " + why : ""));
      });
  };

  return (
    <Row id="ui.terminal_font_size" label="Font size" help="Size of the text in every terminal" default="13 px">
      <Field
        className="set-num"
        type="number"
        data-setting="ui.terminal_font_size"
        min={TERM_FONT_SIZE_MIN}
        max={TERM_FONT_SIZE_MAX}
        step={1}
        value={draft}
        end={<span className="set-unit">px</span>}
        onChange={setDraft}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}

/** Reduce motion: while an agent is running, cover its terminal with a static
 * "running" panel instead of the live (flickering) output — easier on the eyes.
 * Off by default; the cover lifts on interaction (see Pane's RunningCover). */
function ReduceMotionRow() {
  const reduceMotion = useUi((s) => s.reduceMotion);
  const setReduceMotion = useUi((s) => s.setReduceMotion);
  return (
    <Row
      id="prefs.reduce_motion"
      label={
        <>
          Reduce motion
          <InfoTip>
            Clicking, scrolling or typing in that window brings the live output back; the panel returns after 10
            seconds with no input. Only the Agent tab is covered.
          </InfoTip>
        </>
      }
      help="Hide a running agent's scrolling output behind a still panel"
    >
      <Switch
        checked={reduceMotion}
        onChange={(on) => {
          setReduceMotion(on);
          if (!savedAt("prefs.reduce_motion")) toast(on ? "Reduce motion on" : "Reduce motion off");
        }}
      />
    </Row>
  );
}

/** Birds on the Canvas: the ambient flock drifting across the Canvas's
 * background (SkyFlock). Off by default; on, the flock flies. Either way the
 * weather (clouds, the night tint) and the birds on your routes stay. */
export const SKY_BIRDS_LABEL = "Birds on the Canvas";
export const SKY_BIRDS_HELP = "A flock drifting behind Routes › Canvas. Off by default; the birds on your routes always stay.";

function SkyBirdsRow() {
  const on = useUi((s) => s.skyBirds);
  const setOn = useUi((s) => s.setSkyBirds);
  return (
    <Row id="appearance-sky-birds" label={SKY_BIRDS_LABEL} help={SKY_BIRDS_HELP}>
      <Switch
        checked={on}
        onChange={(v) => {
          setOn(v);
          if (!savedAt("appearance-sky-birds")) toast(v ? SKY_BIRDS_LABEL + " on" : SKY_BIRDS_LABEL + " off");
        }}
      />
    </Row>
  );
}

/** Take a break: a reminder on a timer, with the flock from mindflock.ai flying
 * over your grid. Snooze pushes it back five minutes; "Resume Working" restarts
 * the full interval. Off by default — an app that interrupts you uninvited is a
 * worse app. The interval box shows whether or not the switch is on: it is
 * what tells you what the switch does. */
function TakeABreakRow() {
  const on = useUi((s) => s.breakReminder);
  const every = useUi((s) => s.breakEveryMin);
  const setOn = useUi((s) => s.setBreakReminder);
  const setEvery = useUi((s) => s.setBreakEveryMin);
  return (
    <Row id="prefs.break_on" label="Take a break after" help="Reminder to take a break every so many minutes of work">
      <MinutesField
        label="Minutes between break reminders"
        value={every}
        min={BREAK_MIN_MINUTES}
        max={BREAK_MAX_MINUTES}
        clamp={clampBreakMinutes}
        onCommit={(n) => {
          setEvery(n);
          if (!savedAt("prefs.break_on") && on) toast("Break reminder every " + n + " min");
        }}
      />
      <Switch
        checked={on}
        onChange={(v) => {
          setOn(v);
          if (!savedAt("prefs.break_on")) toast(v ? "Break reminder on — every " + every + " min" : "Break reminder off");
        }}
      />
    </Row>
  );
}

/** The idle flock: birds over the grid once nobody has touched this window for
 * a while. On by default, and the one animation in the app that is safe to
 * leave on — it can only appear when you are not there to be interrupted.
 *
 * "Touched" means a click, a keystroke, a scroll or a tap in THIS window; a
 * drifting mouse and a streaming agent are not you (see breaks/useIdle). */
function IdleFlockRow() {
  const on = useUi((s) => s.idleFlock);
  const after = useUi((s) => s.idleFlockAfterMin);
  const setOn = useUi((s) => s.setIdleFlock);
  const setAfter = useUi((s) => s.setIdleFlockAfterMin);
  return (
    <Row id="prefs.idle_flock" label="Idle flock after" help="Fly the flock over your grid after this many idle minutes">
      <MinutesField
        label="Minutes idle before the flock appears"
        value={after}
        min={IDLE_MIN_MINUTES}
        max={IDLE_MAX_MINUTES}
        clamp={clampIdleMinutes}
        onCommit={(n) => {
          setAfter(n);
          if (!savedAt("prefs.idle_flock") && on) toast("Idle flock after " + n + " min");
        }}
      />
      <Switch
        checked={on}
        onChange={(v) => {
          setOn(v);
          if (!savedAt("prefs.idle_flock")) toast(v ? "Idle flock on — after " + after + " min" : "Idle flock off");
        }}
      />
    </Row>
  );
}

/** Terminal scroll speed on desktop (moved from General, T-061). Slider
 * position = thirds of a line (1–9 → 0.33…3); tmux gets the whole-line
 * part and the fractional residue applies client-side (setWheelDamping). */
function ScrollSpeedRow() {
  const [pos, setPos] = useState(3);
  const fmt = (v: number) => String(Math.round(v * 100) / 100);
  // "1 line", "0.33 lines", "2 lines": the unit agrees with the number.
  const unit = (v: number) => (fmt(v) === "1" ? "line" : "lines");

  useEffect(() => {
    (async () => {
      try {
        const s = await api<{ speed?: number }>("/api/scroll-speed");
        if (s?.speed) {
          setPos(Math.round(s.speed * 3));
          setWheelDamping(s.speed);
        }
      } catch {
        /* keep the default */
      }
    })();
  }, []);

  const commit = async (p: number) => {
    const want = p / 3;
    try {
      const s = await api<{ speed?: number }>("/api/scroll-speed", { json: { speed: want } });
      if (s?.speed) {
        setPos(Math.round(s.speed * 3));
        setWheelDamping(s.speed);
      }
      // "Saved" by the row (the value already reads beside the slider).
      if (!savedAt("scroll-speed-row"))
        toast("Terminal scroll speed: " + fmt(s?.speed ?? want) + " " + unit(s?.speed ?? want));
    } catch (err) {
      const why = (err as Error)?.message;
      toast("Scroll speed change failed" + (why ? ": " + why : ""));
    }
  };

  return (
    <Row
      id="scroll-speed-row"
      label="Scroll speed on desktop"
      help="How far the mouse wheel scrolls a terminal; below 1 a notch is damped"
      default="1 line"
    >
      <span className="ss-row">
        <input
          type="range"
          id="scroll-speed"
          aria-label="Terminal scroll speed on desktop"
          min={1}
          max={9}
          step={1}
          value={pos}
          onChange={(e) => setPos(parseInt(e.target.value, 10))}
          onMouseUp={() => commit(pos)}
          onTouchEnd={() => commit(pos)}
          onKeyUp={(e) => {
            if (e.key === "ArrowLeft" || e.key === "ArrowRight") commit(pos);
          }}
        />
        <span id="scroll-speed-val" className="ss-val">
          {fmt(pos / 3)} {unit(pos / 3)}
        </span>
      </span>
    </Row>
  );
}
