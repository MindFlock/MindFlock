/** Feature tips: one short sentence about something a person plausibly hasn't
 * found yet, anchored beside the control, gone for good once they use it.
 * Pure (the registry and every rule), so vitest covers it; the card that
 * draws one is components/tips/FeatureTips.tsx.
 *
 * Calm by construction:
 *  - At most ONE tip on screen, and at most one appearance every TIP_GAP_MS.
 *  - Never in the first QUIET_AFTER_LOAD_MS after the page loads, and never
 *    before the person has a session (the first run is the welcome card's and
 *    the Get set up checklist's — onboarding/WelcomeTour, setup/).
 *  - Never over a dialog, a popover or a coach tour; never while a terminal
 *    or a text box has had keys in the last TYPING_QUIET_MS.
 *  - Only on the page it belongs to (`views`, Terminals for every tip so
 *    far), never on Needs you while you answer cards; and only in a quiet
 *    moment there: no click or key for ACT_QUIET_MS (judge 8, a working day,
 *    finding 9: "Routes shows every session's route…" opened over the Needs
 *    you list while cards were being answered; SPEC §6.6.1).
 *  - A tip whose feature was USED is never shown again (`used`, read from the
 *    store as the person works — whether tips are on or not). Dismissing one
 *    retires it too; one left alone fades after TIP_VISIBLE_MS and is retired
 *    after MAX_SHOWS appearances.
 *  - Off with one switch (Settings → General → Help → Show feature tips).
 *
 * Every tip names something that exists in this build; the anchors are the
 * controls' own ids (TopBar, sidebar/RailFind, grid/Pane). An anchor that
 * isn't on screen (a folded top-bar item, a hidden filter row, no pane open)
 * skips its tip for now.
 *
 * Per browser, never sent anywhere (docs/web-ui.md "Feature tips"):
 *  - `mf_feature_tips`    — { used, dismissed, shown, last } (TipsProgress)
 *  - `mf_feature_tips_on` — the switch; unset = the Show hints switch's value
 *    (`mf_hints`), so someone who turned hints off isn't handed tips instead. */

import { ACT_QUIET_MS, FIRST_MINUTES_MS, TYPING_QUIET_MS } from "./quietMoment";

/** What a tip's `used` rule reads: a slice of the UI store, plus the
 * Settings screen last open (lib/settingsLastScreen). */
export interface TipWatch {
  openDialog: string | null;
  dialogTarget: string | null;
  view: string;
  railSort: string;
  /** Per-session last pane tab (agent | shell | diff | queue | …). */
  lastTab: Record<string, string>;
  settingsScreen: string | null;
}

export interface FeatureTip {
  id: string;
  /** The feature's name, as the UI says it. */
  feature: string;
  /** One sentence, in the UI's voice. */
  text: string;
  /** CSS selector of the control the card sits beside. */
  anchor: string;
  /** A keymap action id (lib/keymap) whose live shortcut the card appends. */
  keys?: string;
  /** The label of the card's one button, which does the thing. */
  tryLabel: string;
  /** The person has used the feature: the tip never shows again. */
  used(w: TipWatch): boolean;
  /** The pages (store `view`s) it may show on; absent = TIP_VIEWS. */
  views?: readonly string[];
}

/** Where a tip shows when it names no page: Terminals, where the work is
 * watched, never Needs you (cards being answered), Routes or Reports. */
export const TIP_VIEWS: readonly string[] = ["grid"];

/** Whether `tip` may show on the page `view`. */
export function tipBelongs(tip: Pick<FeatureTip, "views">, view: string | undefined): boolean {
  return view === undefined || (tip.views || TIP_VIEWS).includes(view);
}

export const FEATURE_TIPS: readonly FeatureTip[] = [
  {
    id: "palette",
    feature: "The top box",
    text: "The top box sends what you write to the right session, or finds a session, a command or a setting by name.",
    anchor: "#palette-btn",
    keys: "palette",
    tryLabel: "Open it",
    used: (w) => w.openDialog === "palette",
  },
  {
    // The lower bar's Needs you (its button keeps the id `todo-btn`, and
    // the tip keeps its id so the progress people have stays). "To-do" is a
    // retired word (SPEC §17.4): what waits on you is Needs you.
    id: "todo",
    feature: "Needs you",
    text: "Needs you gathers what waits on you: questions, approvals and work ready to check.",
    anchor: "#todo-btn",
    keys: "decisions",
    tryLabel: "Open Needs you",
    used: (w) => w.view === "decisions" || w.openDialog === "todo",
  },
  {
    id: "rail-needs-you",
    feature: "Needs you first",
    text: "This switches the session list to Needs you first: sessions waiting on you rise to the top.",
    anchor: "#rail-sort-toggle",
    tryLabel: "Switch order",
    // The fleet order (the default) already puts them first.
    used: (w) => w.railSort !== "manual",
  },
  {
    id: "queue",
    feature: "Prompt queue",
    text: "The Queue tab holds prompts that run one after another, and waits out a usage limit for you.",
    anchor: '#grid [data-tab="queue"]',
    tryLabel: "Show the queue",
    used: (w) => Object.values(w.lastTab).includes("queue"),
  },
  {
    // The Overview is Routes › Canvas since 1.0; its door is the lower
    // bar's Routes tab (the id keeps the progress people already have).
    id: "sky",
    feature: "Routes",
    text: "Routes shows every session's route, what runs by itself, and the Canvas: every route at once on one map.",
    anchor: "#view-routes-btn",
    keys: "routes",
    tryLabel: "Show Routes",
    used: (w) => w.view === "sky" || w.view === "routes",
  },
  {
    id: "intake",
    feature: "Incoming",
    text: "Incoming lists your tickets, pull requests and issues, and starts a session from any of them.",
    anchor: "#intake-btn",
    keys: "intake",
    tryLabel: "Open Incoming",
    used: (w) => w.openDialog === "intake",
  },
  {
    id: "phone",
    feature: "Your phone",
    text: "Settings → Your phone has a QR code that opens your sessions on your phone, to answer and steer them.",
    anchor: "#settings-btn",
    tryLabel: "Show the code",
    used: (w) => w.settingsScreen === "mobile" || (w.openDialog === "settings" && w.dialogTarget === "mobile"),
  },
  {
    id: "shortcuts",
    feature: "Keyboard shortcuts",
    text: "Help → Keyboard shortcuts (Ctrl+/) lists every key; Change shortcuts… is in Settings › Keyboard.",
    anchor: "#tb-help-btn",
    keys: "sheet",
    tryLabel: "Show shortcuts",
    used: (w) => w.openDialog === "shortcuts",
  },
];

export function tipById(id: string): FeatureTip | undefined {
  return FEATURE_TIPS.find((t) => t.id === id);
}

// --- Pacing -----------------------------------------------------------------

/** No tip in the first minutes after a load (lib/quietMoment's one rule). */
export const QUIET_AFTER_LOAD_MS = FIRST_MINUTES_MS;
/** At most one tip appearance per this long (across loads). */
export const TIP_GAP_MS = 4 * 3600_000;
/** A tip left alone fades after this long (not a dismissal). */
export const TIP_VISIBLE_MS = 40_000;
/** ...and after this many appearances it is retired. */
export const MAX_SHOWS = 3;
/** Keys in a terminal or a text box this recently = typing: no tip. */
export { TYPING_QUIET_MS };

// --- Progress (per browser) ---------------------------------------------------

export const TIPS_PROGRESS_KEY = "mf_feature_tips";
export const TIPS_ON_KEY = "mf_feature_tips_on";

export interface TipsProgress {
  /** Tips whose feature was used. */
  used: string[];
  /** Tips the person dismissed (re-armed when the switch is turned back on). */
  dismissed: string[];
  /** Appearances so far, by tip id. */
  shown: Record<string, number>;
  /** Epoch ms of the last appearance (0 = never). */
  last: number;
}

export const EMPTY_PROGRESS: TipsProgress = { used: [], dismissed: [], shown: {}, last: 0 };

/** A stored value read leniently: anything malformed reads as empty. */
export function parseProgress(raw: unknown): TipsProgress {
  const o = (raw && typeof raw === "object" ? raw : {}) as Partial<TipsProgress>;
  const strs = (v: unknown) => (Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  const shown: Record<string, number> = {};
  if (o.shown && typeof o.shown === "object")
    for (const [k, v] of Object.entries(o.shown)) if (typeof v === "number" && isFinite(v)) shown[k] = v;
  return { used: strs(o.used), dismissed: strs(o.dismissed), shown, last: Number(o.last) || 0 };
}

/** This browser's progress (localStorage; empty when unreadable). */
export function loadTipsProgress(): TipsProgress {
  try {
    const raw = localStorage.getItem(TIPS_PROGRESS_KEY);
    return parseProgress(raw ? JSON.parse(raw) : null);
  } catch {
    return { ...EMPTY_PROGRESS };
  }
}

export function saveTipsProgress(p: TipsProgress): void {
  try {
    localStorage.setItem(TIPS_PROGRESS_KEY, JSON.stringify(p));
  } catch {
    /* private mode / quota: tips simply start over next load */
  }
}

/** Record every tip whose feature `w` shows in use. Returns the same object
 * when nothing changed (so a caller can skip the write). */
export function markUsed(p: TipsProgress, w: TipWatch): TipsProgress {
  const add = FEATURE_TIPS.filter((t) => !p.used.includes(t.id) && t.used(w)).map((t) => t.id);
  return add.length ? { ...p, used: [...p.used, ...add] } : p;
}

export function markDismissed(p: TipsProgress, id: string): TipsProgress {
  return p.dismissed.includes(id) ? p : { ...p, dismissed: [...p.dismissed, id] };
}

export function markShown(p: TipsProgress, id: string, now: number): TipsProgress {
  return { ...p, shown: { ...p.shown, [id]: (p.shown[id] || 0) + 1 }, last: now };
}

/** The switch turned back on: dismissed tips may show again (used ones never). */
export function rearm(p: TipsProgress): TipsProgress {
  return { ...p, dismissed: [], shown: {} };
}

/** The tip is retired for good on this browser. */
export function retired(p: TipsProgress, id: string): boolean {
  return p.used.includes(id) || p.dismissed.includes(id) || (p.shown[id] || 0) >= MAX_SHOWS;
}

// --- When one may show ------------------------------------------------------

export interface TipContext {
  now: number;
  /** When this page loaded (epoch ms). */
  loadedAt: number;
  /** The Show feature tips switch. */
  enabled: boolean;
  /** The person's own sessions (0 = still the first run's). */
  sessions: number;
  /** A guest link: never. */
  guest?: boolean;
  /** A dialog, popover or coach tour is open. */
  overlay: boolean;
  /** Epoch ms of the last key in a terminal or text box (0 = none). */
  lastTypedAt: number;
  /** A text field outside a terminal has focus: a rename, a form, the top
   * box (newcomer judge 5: a tip covered a route's title being renamed). */
  editing?: boolean;
  /** The page is hidden (another tab, minimized). */
  hidden?: boolean;
  /** The page open (the store's `view`): a tip shows only on its own. */
  view?: string;
  /** Epoch ms of the last click or key anywhere (0 = none since the load):
   * answering cards by J/K/Y/N or a click is no quiet moment. */
  lastActedAt?: number;
  /** The anchor is on screen. */
  anchorShown(selector: string): boolean;
  /** The tip, placed beside this anchor, would cover the control the
   * person is using: under the pointer, just pressed, or with the focus
   * (judge 6 newcomer 3: a tip opened over a route's title as it was
   * about to be renamed). Then that tip waits. */
  coversInUse?(selector: string): boolean;
  /** A place beside this anchor where the card covers no bar, tab row or
   * strip (placeTip finds one). false = none now: that tip waits. */
  placeable?(selector: string): boolean;
}

/** A box on screen, px. */
export interface TipBox {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

/** Whether two boxes touch, `pad` px of room around them counted. */
export function boxesTouch(a: TipBox, b: TipBox, pad = 8): boolean {
  return a.left < b.right + pad && b.left < a.right + pad && a.top < b.bottom + pad && b.top < a.bottom + pad;
}

/** Where a card `card` px big goes beside the anchor box `a` in a `vw` x
 * `vh` window without covering any `clear` box — the top bar, the tab row
 * (the lower bar), the bottom bar, the strip above a list (judge 8 finding
 * 7: "The top box sends…" sat on the Reports tab and the While you were
 * away strip, and the click on Reports did nothing). Below the anchor
 * first, pushed down past every bar it would touch; then above, pushed up;
 * then to its right and left. null when no place is clear: the tip waits. */
export function placeTip(a: TipBox, vw: number, vh: number, card: { w: number; h: number }, clear: readonly TipBox[], gap = 8): { left: number; top: number } | null {
  const w = Math.min(card.w, vw - 16);
  const h = card.h;
  const clampX = (x: number) => Math.max(8, Math.min(x, vw - w - 8));
  const box = (left: number, top: number): TipBox => ({ left, top, right: left + w, bottom: top + h });
  const hit = (b: TipBox) => clear.find((c) => boxesTouch(b, c, 2));
  const fits = (b: TipBox) => b.top >= 8 && b.bottom <= vh - 8 && b.left >= 8 && b.right <= vw - 8 && !boxesTouch(b, a, 2);
  // Slide a box down (dir 1) or up (dir -1) past whatever it touches.
  const slide = (left: number, top: number, dir: 1 | -1): TipBox | null => {
    let b = box(left, top);
    for (let i = 0; i < 8; i++) {
      const c = hit(b);
      if (!c) return fits(b) ? b : null;
      b = box(left, dir > 0 ? c.bottom + gap : c.top - gap - h);
    }
    return null;
  };
  const tries: Array<() => TipBox | null> = [
    () => slide(clampX(a.left), a.bottom + gap, 1),
    () => slide(clampX(a.left), a.top - gap - h, -1),
    () => slide(a.right + gap, Math.max(8, a.top), 1),
    () => slide(a.left - gap - w, Math.max(8, a.top), 1),
  ];
  for (const t of tries) {
    const b = t();
    if (b) return { left: b.left, top: b.top };
  }
  return null;
}

/** Why no tip may show right now ("" = one may). */
export function tipBlocker(p: TipsProgress, c: TipContext): string {
  if (!c.enabled) return "off";
  if (c.guest) return "guest";
  if (c.hidden) return "hidden";
  if (c.sessions < 1) return "first run";
  if (c.now - c.loadedAt < QUIET_AFTER_LOAD_MS) return "just loaded";
  if (p.last && c.now - p.last < TIP_GAP_MS) return "too soon";
  if (c.overlay) return "dialog";
  if (c.editing) return "editing";
  if (c.lastTypedAt && c.now - c.lastTypedAt < TYPING_QUIET_MS) return "typing";
  if (c.view === "decisions") return "answering";
  if (c.lastActedAt && c.now - c.lastActedAt < ACT_QUIET_MS) return "busy";
  return "";
}

/** No click or key this long before a tip may show (lib/quietMoment's). */
export { ACT_QUIET_MS };

/** The tip to show now, or null: the first in registry order that isn't
 * retired and whose anchor is on screen. */
export function nextTip(p: TipsProgress, c: TipContext): FeatureTip | null {
  if (tipBlocker(p, c)) return null;
  return FEATURE_TIPS.find((t) => !retired(p, t.id) && tipBelongs(t, c.view) && c.anchorShown(t.anchor) && c.placeable?.(t.anchor) !== false && !c.coversInUse?.(t.anchor)) || null;
}

/** A tip already on screen goes away (not a dismissal) when a dialog opens
 * over it, a text field takes the focus, the person types, the page
 * changes to one it doesn't belong to, its anchor leaves, or it has been up
 * long enough. */
export function tipShouldHide(
  tip: FeatureTip,
  shownAt: number,
  c: Pick<TipContext, "now" | "overlay" | "lastTypedAt" | "enabled" | "anchorShown" | "hidden" | "editing" | "view">,
  hovered = false
): boolean {
  if (!c.enabled || c.overlay || c.hidden || c.editing) return true;
  if (!tipBelongs(tip, c.view)) return true;
  if (c.lastTypedAt > shownAt) return true;
  if (!c.anchorShown(tip.anchor)) return true;
  return !hovered && c.now - shownAt >= TIP_VISIBLE_MS;
}
