/** The feature-tip card (rules and registry: lib/featureTips.ts).
 *
 * One small card beside a control, at most one at a time: the sentence, the
 * control's shortcut, ONE button that does the thing, **Got it** and a quiet
 * **No more tips**. It never takes focus (a tip must not take the keys from
 * someone typing to an agent) but is in the tab order (portalled to the end
 * of <body>), Escape inside it is Got it, and it fades by itself when left
 * alone. Hovering or focusing it holds it.
 *
 * Mounted once, by the top bar (App renders the top bar in the main window
 * only — never in a pop-out). Watches the store for the features being used
 * whether tips are on or off, so a tip turned on later never teaches what the
 * person already does. */

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useUi } from "../../state/store";
import { useConfig, useInstances } from "../../state/queries";
import { overlayOpen } from "../../lib/keymap";
import { lastSettingsScreen } from "../../lib/settingsLastScreen";
import { openSettings } from "../../lib/openSettings";
import { isPopoutWindow } from "../../lib/popout";
import {
  boxesTouch,
  loadTipsProgress,
  markDismissed,
  markShown,
  markUsed,
  nextTip,
  placeTip,
  saveTipsProgress,
  tipShouldHide,
  type FeatureTip,
  type TipBox,
  type TipWatch,
} from "../../lib/featureTips";
// When the page loaded and what counts as typing: lib/quietMoment's one rule.
import { PAGE_LOADED_AT, isTypingTarget, lastActed, listenForTyping } from "../../lib/quietMoment";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { onMac, platformKeys, shownKey, topBoxKey } from "../../lib/platform";
import "./FeatureTips.css";

/** How often the card looks for a tip, or checks the one up. */
const TICK_MS = 4_000;

function watchOf(): TipWatch {
  const s = useUi.getState();
  return {
    openDialog: s.openDialog,
    dialogTarget: s.dialogTarget,
    view: s.view,
    railSort: s.railSort,
    lastTab: s.lastTab,
    settingsScreen: lastSettingsScreen(),
  };
}

/** A text field outside a terminal has the focus with words in it (a
 * rename in place, a form, a draft): no tip now. A terminal's helper
 * textarea does not count, or a focused terminal would hold every tip off;
 * nor does an empty field waiting for a first word — Home's, which takes the
 * focus as it opens, held every tip off for good (round8 r8_0b at 1440 on a
 * slow runner). The first key typed counts (lastTypedAt). */
export function fieldFocused(el: Element | null = typeof document !== "undefined" ? document.activeElement : null): boolean {
  if (!el || typeof (el as HTMLElement).closest !== "function") return false;
  if ((el as HTMLElement).closest(".xterm, .ftip")) return false;
  if (!isTypingTarget(el)) return false;
  const value = (el as HTMLInputElement).value;
  if (typeof value === "string" && !(el as HTMLElement).isContentEditable) return value.trim() !== "";
  return true;
}

/** The anchor, when it is drawn and inside the window. */
function anchorEl(selector: string): HTMLElement | null {
  if (typeof document === "undefined") return null;
  let el: HTMLElement | null = null;
  try {
    el = document.querySelector<HTMLElement>(selector);
  } catch {
    return null;
  }
  if (!el) return null;
  const r = el.getBoundingClientRect();
  if (r.width < 4 || r.height < 4) return null;
  if (r.bottom < 0 || r.right < 0 || r.top > window.innerHeight || r.left > window.innerWidth) return null;
  return el;
}

/** How long the pointer's place and the last press count as "in use". */
const IN_USE_MS = 4_000;
/** The card's width and a guess at its height, before it is drawn. */
const CARD_W = 300;
const CARD_H = 110;
/** What counts as a control: the thing under the pointer or pressed. */
const CONTROL = "button, a, input, textarea, select, [role=button], [role=tab], [contenteditable], [tabindex], h1, h2, h3, label";

/** The control `el` is part of, as a box; null for none, or one so big it
 * is a whole area (a pane, a list) rather than a control. */
export function controlBox(el: Element | null, vw: number, vh: number): TipBox | null {
  if (!el || typeof (el as HTMLElement).closest !== "function") return null;
  const c = (el as HTMLElement).closest(CONTROL) || el;
  if (c === document.body || c === document.documentElement || c.closest(".ftip")) return null;
  const r = c.getBoundingClientRect();
  if (!r.width || !r.height || r.width * r.height > vw * vh * 0.25) return null;
  return { left: r.left, top: r.top, right: r.right, bottom: r.bottom };
}

/** Where the person is working now: the pointer and the last press (for a
 * few seconds), the focus. Read by the tick before a tip opens. */
const inUse = { x: -1, y: -1, movedAt: 0, pressed: null as Element | null, pressedAt: 0 };

/** The boxes of the controls in use now. */
function inUseBoxes(now: number): TipBox[] {
  if (typeof document === "undefined" || typeof window === "undefined") return [];
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const out: (TipBox | null)[] = [];
  if (now - inUse.movedAt < IN_USE_MS && inUse.x >= 0) out.push(controlBox(document.elementFromPoint?.(inUse.x, inUse.y) ?? null, vw, vh));
  if (now - inUse.pressedAt < IN_USE_MS) out.push(controlBox(inUse.pressed, vw, vh));
  const f = document.activeElement;
  if (f && f !== document.body && !(f as HTMLElement).closest?.(".xterm")) out.push(controlBox(f, vw, vh));
  return out.filter((b): b is TipBox => !!b);
}

/** What a tip never covers: the top bar, the tab row (the lower bar), the
 * bottom bar, any row of tabs, and the strips above a list (While you were
 * away, the sidebar's notices). Judge 8 finding 7. */
export const KEEP_CLEAR = "#topbar, .mf-lower-bar, .mf-bar--bottom, [role=tablist], #away-strip, .rail-notices";

function keepClearBoxes(): TipBox[] {
  if (typeof document === "undefined") return [];
  return [...document.querySelectorAll(KEEP_CLEAR)]
    .map((e) => e.getBoundingClientRect())
    .filter((r) => r.width > 0 && r.height > 0)
    .map((r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom }));
}

/** Where the card goes beside the anchor `selector` (lib/featureTips
 * placeTip), or null: no place clear of the bars and strips. */
function tipPlace(selector: string, cardH = CARD_H): { left: number; top: number } | null {
  const el = anchorEl(selector);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return placeTip({ left: r.left, top: r.top, right: r.right, bottom: r.bottom }, window.innerWidth, window.innerHeight, { w: CARD_W, h: cardH }, keepClearBoxes());
}

/** Whether a tip beside the anchor `selector` would cover a control in use. */
function tipCoversInUse(selector: string, now: number): boolean {
  const boxes = inUseBoxes(now);
  if (!boxes.length) return false;
  const at = tipPlace(selector);
  if (!at) return false;
  const card: TipBox = { left: at.left, top: at.top, right: at.left + Math.min(CARD_W, window.innerWidth - 16), bottom: at.top + CARD_H };
  return boxes.some((b) => boxesTouch(card, b));
}

/** The card's one button: what clicking the control would do, except where
 * the control only leads there (Settings opens on the last screen, Help on
 * its menu). */
const TRY: Partial<Record<string, () => void>> = {
  phone: () => openSettings("mobile"),
  shortcuts: () => useUi.getState().openDialogFor("shortcuts"),
};

export function FeatureTips() {
  const enabled = useUi((s) => s.tipsEnabled);
  const narrow = useUi((s) => s.narrow);
  const { data: config } = useConfig();
  const { data: instances } = useInstances();
  const sessions = Array.isArray(instances) ? instances.length : 0;
  const [up, setUp] = useState<{ tip: FeatureTip; at: number } | null>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);
  const progress = useRef(loadTipsProgress());
  const lastTyped = useRef(0);
  const held = useRef(false);
  const cardRef = useRef<HTMLDivElement | null>(null);
  const upRef = useRef(up);
  upRef.current = up;
  const popout = isPopoutWindow();

  const save = (next: typeof progress.current) => {
    if (next === progress.current) return;
    progress.current = next;
    saveTipsProgress(next);
  };

  // Used features, as the person works (tips on or off).
  useEffect(() => {
    if (popout) return;
    const check = () => {
      save(markUsed(progress.current, watchOf()));
      const cur = upRef.current;
      if (cur && progress.current.used.includes(cur.tip.id)) setUp(null);
      // A dialog opened: the tip goes now, not at the next tick, so it is
      // never left showing behind it (newcomer judge 5).
      else if (cur && useUi.getState().openDialog) setUp(null);
    };
    check();
    return useUi.subscribe(check);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [popout]);

  // Typing in a terminal or a text box: no tip now, and the one up goes.
  useEffect(() => {
    if (popout) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isTypingTarget(e.target)) return;
      lastTyped.current = Date.now();
      if (upRef.current && !cardRef.current?.contains(e.target as Node)) setUp(null);
    };
    // A rename field or a form takes the focus: the tip up goes now.
    const onFocus = (e: FocusEvent) => {
      if (upRef.current && fieldFocused(e.target as Element | null)) setUp(null);
    };
    // Where the pointer is and what was pressed: a tip never opens over
    // the control in use (tipCoversInUse).
    const onMove = (e: PointerEvent) => {
      inUse.x = e.clientX;
      inUse.y = e.clientY;
      inUse.movedAt = Date.now();
    };
    const onDown = (e: PointerEvent) => {
      inUse.pressed = e.target instanceof Element ? e.target : null;
      inUse.pressedAt = Date.now();
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("focusin", onFocus, true);
    window.addEventListener("pointermove", onMove, { capture: true, passive: true });
    window.addEventListener("pointerdown", onDown, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("focusin", onFocus, true);
      window.removeEventListener("pointermove", onMove, true);
      window.removeEventListener("pointerdown", onDown, true);
    };
  }, [popout]);

  // The tick: show the next tip, or check the one up.
  useEffect(() => {
    if (popout) return;
    const tick = () => {
      const ui = useUi.getState();
      save(markUsed(progress.current, watchOf()));
      const now = Date.now();
      listenForTyping();
      const ctx = {
        now,
        loadedAt: PAGE_LOADED_AT,
        view: ui.view,
        lastActedAt: lastActed(),
        enabled: enabled && !narrow,
        sessions,
        guest: !!config?.guest,
        overlay: overlayOpen() || !!ui.coachTour || ui.tourOpen,
        lastTypedAt: lastTyped.current,
        editing: fieldFocused(),
        hidden: typeof document !== "undefined" && document.visibilityState === "hidden",
        anchorShown: (sel: string) => !!anchorEl(sel),
        coversInUse: (sel: string) => tipCoversInUse(sel, now),
        placeable: (sel: string) => !!tipPlace(sel),
      };
      const cur = upRef.current;
      if (cur) {
        if (tipShouldHide(cur.tip, cur.at, ctx, held.current)) setUp(null);
        return;
      }
      const t = nextTip(progress.current, ctx);
      if (!t) return;
      save(markShown(progress.current, t.id, now));
      setUp({ tip: t, at: now });
    };
    const id = window.setInterval(tick, TICK_MS);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [popout, enabled, narrow, sessions, config?.guest]);

  // Place the card beside its anchor; again on resize and scroll.
  useLayoutEffect(() => {
    if (!up) {
      setPos(null);
      held.current = false;
      return;
    }
    const place = () => {
      const h = cardRef.current?.offsetHeight || 96;
      const at = tipPlace(up.tip.anchor, h);
      // No place clear of the bars and strips any more (a resize): it goes.
      if (!at) {
        if (anchorEl(up.tip.anchor)) setUp(null);
        return;
      }
      setPos(at);
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [up]);

  if (popout || !up || typeof document === "undefined") return null;
  const { tip } = up;
  const keys = tip.keys ? usableShortcuts(tip.keys) : [];
  // The top box's tip names the key the box itself shows (⌘K on a Mac, not
  // ⌘P: judge 6 daily, taste); every other tip its first usable shortcut.
  const chip = tip.keys === "palette" ? topBoxKey(onMac()) : keys.length ? shownKey(keys[0]) : "";

  const dismiss = () => {
    save(markDismissed(progress.current, tip.id));
    setUp(null);
  };
  const tryIt = () => {
    // Retired by the use itself (markUsed), or — a control whose use the
    // store can't see — by this press.
    save(markDismissed(progress.current, tip.id));
    setUp(null);
    const run = TRY[tip.id];
    if (run) run();
    else anchorEl(tip.anchor)?.click();
  };
  const off = () => {
    setUp(null);
    useUi.getState().setTipsEnabled(false);
  };

  return createPortal(
    <div
      ref={cardRef}
      className="ftip"
      role="note"
      aria-label={"Tip: " + tip.feature}
      data-tip={tip.id}
      style={pos ? { left: pos.left, top: pos.top } : { visibility: "hidden", left: 0, top: 0 }}
      onMouseEnter={() => (held.current = true)}
      onMouseLeave={() => (held.current = false)}
      onFocus={() => (held.current = true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) held.current = false;
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          dismiss();
        }
      }}
    >
      <p className="ftip-text">
        {/* This computer's keys, in the sentence and on the chip: ⌘P on a
            Mac, never "Ctrl+P" (daily judge, the slips seen twice). */}
        {platformKeys(tip.text, onMac())}
        {chip && (
          <>
            {" "}
            <kbd className="ftip-key">{chip}</kbd>
          </>
        )}
      </p>
      <div className="ftip-actions">
        <button type="button" className="btn btn-secondary btn-sm ftip-try" onClick={tryIt}>
          {tip.tryLabel}
        </button>
        <button type="button" className="btn btn-ghost btn-sm ftip-dismiss" onClick={dismiss}>
          Got it
        </button>
        <button type="button" className="btn btn-ghost btn-sm ftip-off" title="Turn feature tips off (Settings → General → Help)" onClick={off}>
          No more tips
        </button>
      </div>
    </div>,
    document.body
  );
}
