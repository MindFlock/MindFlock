/** Tooltip — THE tooltip (SPEC §4.7): the float surface at radius 6, 12 px
 * words, an optional key chip, after 400 ms of hover or keyboard focus.
 * Required on every icon-only button, in place of `title=`.
 *
 *   <Tooltip label="Close" kbd="Esc">
 *     <button aria-label="Close"><Icon name="x" /></button>
 *   </Tooltip>
 *
 * Under the button by default, flipped above near the window's bottom edge
 * (placement.ts). Once one tooltip has shown, the next one within 300 ms
 * shows at once, so running the pointer along a toolbar reads every button.
 * Esc, a press, or leaving hides it. A touch never opens it.
 *
 * Screen readers: when the words are the button's own name (an icon-only
 * button's aria-label) they are not said twice; the key goes on the button
 * as `aria-keyshortcuts`. Other words become its description. */

import {
  cloneElement,
  isValidElement,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type ReactElement,
  type RefObject,
} from "react";
import { ariaKeyShortcuts } from "./Menu";
import { shownKey } from "../../lib/platform";
import { inLayer, useFloatPosition, type Align, type Side } from "./placement";
import "./float.css";

export const TOOLTIP_DELAY = 400;
const WARM_FOR = 300;
let lastHiddenAt = -Infinity;

/** The bubble alone: the words and the key chip. Tooltip draws it; a sheet
 * or a test can too. */
export function TooltipBubble({ label, kbd, id }: { label: string; kbd?: string; id?: string }) {
  return (
    <>
      <span className="mf-tip-text" id={id}>
        {label}
      </span>
      {kbd ? (
        <kbd className="mf-tip-kbd" aria-hidden="true">
          {shownKey(kbd)}
        </kbd>
      ) : null}
    </>
  );
}

type ChildProps = {
  "aria-label"?: string;
  "aria-describedby"?: string;
  "aria-keyshortcuts"?: string;
};

export type TooltipProps = {
  /** The words ("Close", "More actions"). */
  label: string;
  /** The key that does it, shown as a chip ("Esc", "⌘K", "Alt+1"). */
  kbd?: string;
  /** One element that takes focus: a button, a link, a tab. */
  children: ReactElement<ChildProps>;
  side?: Side;
  align?: Align;
  delay?: number;
  /** Hold it open (a sheet, a screenshot) or shut (`false`). */
  open?: boolean;
  disabled?: boolean;
};

export function Tooltip({ label, kbd, children, side = "bottom", align = "center", delay = TOOLTIP_DELAY, open, disabled }: TooltipProps) {
  const [shown, setShown] = useState(false);
  const wrapRef = useRef<HTMLSpanElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pressed = useRef(false);
  const id = useId();

  const visible = !disabled && (open ?? shown);

  const clear = () => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  };
  const show = (now: boolean) => {
    if (disabled || pressed.current) return;
    clear();
    if (now || performance.now() - lastHiddenAt < WARM_FOR) setShown(true);
    else timer.current = setTimeout(() => setShown(true), delay);
  };
  const hide = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setShown((s) => {
      if (s) lastHiddenAt = performance.now();
      return false;
    });
  }, []);

  useEffect(() => () => clear(), []);
  useEffect(() => {
    if (!shown) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") hide();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [shown, hide]);

  if (!isValidElement(children)) return children;
  const own = children.props["aria-label"];
  const describes = own !== label;
  const extra: ChildProps = {};
  if (describes) extra["aria-describedby"] = [children.props["aria-describedby"], id].filter(Boolean).join(" ");
  if (kbd && !children.props["aria-keyshortcuts"]) extra["aria-keyshortcuts"] = ariaKeyShortcuts(shownKey(kbd));

  return (
    <span
      ref={wrapRef}
      className="mf-tip-host"
      onPointerEnter={(e) => {
        if (e.pointerType !== "touch") show(false);
      }}
      onPointerLeave={() => {
        pressed.current = false;
        hide();
      }}
      onPointerDown={() => {
        pressed.current = true;
        hide();
      }}
      onFocus={(e) => {
        // Keyboard focus only: a click's focus is followed by its own press.
        if ((e.target as Element).matches?.(":focus-visible")) show(false);
      }}
      onBlur={() => {
        pressed.current = false;
        hide();
      }}
    >
      {cloneElement(children, extra)}
      {describes && !visible ? (
        <span id={id} hidden>
          {label}
        </span>
      ) : null}
      {visible ? <TooltipFloat wrap={wrapRef} label={label} kbd={kbd} id={describes ? id : undefined} side={side} align={align} /> : null}
    </span>
  );
}

function TooltipFloat({
  wrap,
  label,
  kbd,
  id,
  side,
  align,
}: {
  wrap: RefObject<HTMLSpanElement | null>;
  label: string;
  kbd?: string;
  id?: string;
  side: Side;
  align: Align;
}) {
  const surface = useRef<HTMLDivElement>(null);
  const el = wrap.current?.firstElementChild as HTMLElement | null | undefined;
  const { style, placement } = useFloatPosition({ el: el ?? null }, surface, { side, align, gap: 6 });
  return inLayer(
    <div ref={surface} role="tooltip" className="mf-float mf-tip" data-side={placement?.side} style={style}>
      <TooltipBubble label={label} kbd={kbd} id={id} />
    </div>,
  );
}
