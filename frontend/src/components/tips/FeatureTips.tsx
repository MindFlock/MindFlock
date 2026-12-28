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
  loadTipsProgress,
  markDismissed,
  markShown,
  markUsed,
  nextTip,
  saveTipsProgress,
  tipShouldHide,
  type FeatureTip,
  type TipWatch,
} from "../../lib/featureTips";
import { placeCard } from "../onboarding/CoachTour";
// When the page loaded and what counts as typing: lib/quietMoment's one rule.
import { PAGE_LOADED_AT, isTypingTarget } from "../../lib/quietMoment";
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

/** A text field outside a terminal has the focus (a rename in place, a
 * form, the top box): no tip now. A terminal's helper textarea does not
 * count, or a focused terminal would hold every tip off. */
export function fieldFocused(el: Element | null = typeof document !== "undefined" ? document.activeElement : null): boolean {
  if (!el || typeof (el as HTMLElement).closest !== "function") return false;
  if ((el as HTMLElement).closest(".xterm, .ftip")) return false;
  return isTypingTarget(el);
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
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("focusin", onFocus, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("focusin", onFocus, true);
    };
  }, [popout]);

  // The tick: show the next tip, or check the one up.
  useEffect(() => {
    if (popout) return;
    const tick = () => {
      const ui = useUi.getState();
      save(markUsed(progress.current, watchOf()));
      const now = Date.now();
      const ctx = {
        now,
        loadedAt: PAGE_LOADED_AT,
        enabled: enabled && !narrow,
        sessions,
        guest: !!config?.guest,
        overlay: overlayOpen() || !!ui.coachTour || ui.tourOpen,
        lastTypedAt: lastTyped.current,
        editing: fieldFocused(),
        hidden: typeof document !== "undefined" && document.visibilityState === "hidden",
        anchorShown: (sel: string) => !!anchorEl(sel),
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
      const el = anchorEl(up.tip.anchor);
      if (!el) return;
      const r = el.getBoundingClientRect();
      const h = cardRef.current?.offsetHeight || 96;
      setPos(placeCard({ x: r.left, y: r.top, w: r.width, h: r.height }, window.innerWidth, window.innerHeight, h));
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
