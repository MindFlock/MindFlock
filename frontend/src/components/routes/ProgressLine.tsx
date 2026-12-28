/** `<ProgressLine size …>`: every route drawing in the product (SPEC §7.4).
 *
 * One component in three sizes, all drawn from one `RouteLine`
 * (lib/routeLine), which is read from the saved route and the flight status,
 * never by hand:
 *
 *   dots   sidebar rows, Running by itself (folded), phone and list rows:
 *          solid 5 px circles 3 px apart, at most 9, then "+n"
 *   strip  the tile's status row and the strip under a compact card: the
 *          route chip, one solid 6 px segment per stop, "Step 2 of 5 · Run
 *          the tests" (no running time)
 *   full   the Route tab, Running by itself (open), the editor's preview, a
 *          tile alone, the phone's session page: 28 px solid stops with
 *          their glyph at a fixed 96 px pitch, left-aligned, so the line is
 *          (stops − 1) × 96 px; the current stop has a soft ring; names
 *          under each stop; it scrolls sideways with the current stop kept
 *          in view
 *
 * There is no bird at any size. Every stop is solid and told apart by colour
 * only (SPEC §4.3). Whatever needs you sits ABOVE the line, in `cardSlot`:
 * the decision card, or a failed stop's four actions (filled by the card
 * tickets); nothing is drawn below the stops but their names.
 *
 * At full size a stop opens a popover with its details and output and, for
 * the current or a failed stop, Run it again · Skip this stop · Jump here;
 * on an ended route, "Run again from here" on any stop; on a live one, its
 * "This session only ⋯" row (Edit… · Add a stop after › · Remove), T-167
 * (RouteActions).
 * The popover is local until ui/Popover lands (T-005); it closes on Esc, a
 * click outside or a scroll, and gives focus back to its stop. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import { Button } from "../ui/Button";
import type { Flight, FlightRow, FlightStep, StepKindDef } from "../../lib/flights";
import {
  dotsWindow,
  fullSentence,
  lineLabel,
  loopBadge,
  loopBadgeTitle,
  PITCH,
  railWidth,
  routeLineOf,
  scrollLeftFor,
  stepWord,
  stripText,
  type LineSize,
  type RouteLine,
  type RouteStop,
} from "../../lib/routeLine";
import { SessionOnlyMenu, type SessionOnlyEdits } from "./RouteActions";
import "./progressLine.css";

export type StopAction = (stepId: string, stop: RouteStop) => void;

export type ProgressLineProps = {
  size: LineSize;
  /** The feed, one of: the flight (preferred), a session row's brief, a
   * saved route with no run. */
  flight?: Flight | null;
  row?: FlightRow | null;
  plan?: { name: string; steps: FlightStep[] } | null;
  kinds?: readonly StepKindDef[] | null;
  /** The route chip (strip and full), e.g. the switch popover's `⋯ Ship it
   * ▾`. Without it the route's name is written plainly. */
  chip?: ReactNode;
  /** Strip: "Step 2 of 5" alone, without the stop's name (the tile's status
   * row, whose sentence already says what the stop does, SPEC §5.4). */
  brief?: boolean;
  /** Above the line, never below: the decision card, or a failed stop's
   * four actions. */
  cardSlot?: ReactNode;
  /** The stop popover's actions (full size), offered for the current or a
   * failed stop; one left out is not offered. */
  onRunAgain?: StopAction;
  onSkip?: StopAction;
  onJump?: StopAction;
  /** An ended route: "Run again from here", offered on every stop. */
  onRunAgainFrom?: StopAction;
  /** A live route: the popover's "This session only" row (RouteActions
   * `sessionOnlyEdits`), changing the session's own copy of the route. */
  sessionOnly?: SessionOnlyEdits;
  /** "Open on the canvas", offered when the route is too complex for a
   * line (branches, a split or join, more than one loop). */
  onOpenCanvas?: () => void;
  className?: string;
};

export function ProgressLine(props: ProgressLineProps) {
  const { size, flight, row, plan, kinds, chip, cardSlot, className } = props;
  const line = useMemo<RouteLine | null>(() => {
    if (flight) return routeLineOf({ flight, kinds });
    if (row) return routeLineOf({ row });
    if (plan) return routeLineOf({ plan, kinds });
    return null;
  }, [flight, row, plan, kinds]);
  if (!line || !line.stops.length) return null;
  const steps = flight?.steps || plan?.steps || null;
  const cls = "pl pl-" + size + (className ? " " + className : "");
  const card = cardSlot ? <div className="pl-card">{cardSlot}</div> : null;
  if (size === "dots")
    return (
      <span className={cls} data-route={line.name}>
        {card}
        <Dots line={line} />
      </span>
    );
  if (size === "strip")
    return (
      <div className={cls} data-route={line.name}>
        {card}
        <div className="pl-strip-row">
          <span className="pl-chip">{chip ?? line.name}</span>
          <Segments line={line} />
          <span className="pl-words">{props.brief ? stepWord(line) : stripText(line)}</span>
        </div>
      </div>
    );
  return <Full {...props} line={line} steps={steps} cls={cls} card={card} />;
}

function Dots({ line }: { line: RouteLine }) {
  const w = dotsWindow(line);
  return (
    <span className="pl-dots" role="img" aria-label={lineLabel(line)} title={lineLabel(line)} data-stops={line.stops.length}>
      {w.before > 0 && <span className="pl-more">+{w.before}</span>}
      {line.stops.slice(w.start, w.end).map((s) => (
        <i key={s.key} className={"pl-dot pl-t-" + s.tone + (s.current ? " pl-cur" : "")} />
      ))}
      {w.after > 0 && <span className="pl-more">+{w.after}</span>}
    </span>
  );
}

function Segments({ line }: { line: RouteLine }) {
  return (
    <span className="pl-segs" role="img" aria-label={lineLabel(line)} title={lineLabel(line)} data-stops={line.stops.length}>
      {line.stops.map((s) => (
        <i key={s.key} className={"pl-seg pl-t-" + s.tone + (s.current ? " pl-cur" : "")} />
      ))}
    </span>
  );
}

type Open = { key: string; x: number; y: number; top: number } | null;

function Full(props: ProgressLineProps & { line: RouteLine; steps: readonly FlightStep[] | null; cls: string; card: ReactNode }) {
  const { line, steps, cls, card, chip, onOpenCanvas } = props;
  const scroller = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<Open>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const n = line.stops.length;
  const { lead, next } = fullSentence(line, steps);

  // Keep the current stop in view when the line is wider than its column.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const left = scrollLeftFor(line.current, el.clientWidth, el.scrollLeft, n);
    if (left !== el.scrollLeft) el.scrollLeft = left;
  }, [line.current, n]);

  const close = (refocus: boolean) => {
    setOpen(null);
    if (refocus) opener.current?.focus();
  };
  const toggle = (s: RouteStop, btn: HTMLButtonElement) => {
    if (open?.key === s.key) return close(false);
    const r = btn.getBoundingClientRect();
    opener.current = btn;
    setOpen({ key: s.key, x: r.left + r.width / 2, y: r.bottom, top: r.top });
  };
  const stop = open ? line.stops.find((s) => s.key === open.key) : undefined;

  return (
    <div className={cls} data-route={line.name}>
      {card}
      <div className="pl-head">
        <span className="pl-chip">{chip ?? line.name}</span>
        <span className="pl-sep" aria-hidden="true" />
        <span className="pl-words">
          {lead}
          {next && <span className="pl-next"> — {next}</span>}
        </span>
      </div>
      <div className="pl-scroll" ref={scroller} onScroll={() => open && close(false)}>
        <ol className="pl-track" aria-label={lineLabel(line)} data-stops={n} style={{ width: n * PITCH }}>
          <span className="pl-rail" aria-hidden="true" style={{ width: railWidth(n) }}>
            {line.stops.slice(1).map((s, i) => (
              <i key={s.key} className={"pl-link" + (travelled(s) ? " pl-link-done" : "")} style={{ left: i * PITCH }} />
            ))}
          </span>
          {line.stops.map((s) => (
            <li key={s.key} className={"pl-stop pl-t-" + s.tone + (s.current ? " pl-cur" : "")} data-step={s.stepId}>
              <button
                type="button"
                className="pl-hit"
                aria-label={s.title + ", " + s.word.toLowerCase()}
                aria-expanded={open?.key === s.key}
                aria-haspopup="dialog"
                onClick={(e) => toggle(s, e.currentTarget)}
              >
                <span className="pl-discs">
                  {(s.members || [s]).map((m) => (
                    <span key={m.key} className={"pl-disc pl-t-" + m.tone + (m.current ? " pl-cur" : "")} title={m.title}>
                      <Icon name={m.tone === "done" ? "check" : m.glyph} size={14} />
                    </span>
                  ))}
                  {s.halt && (
                    <span className="pl-badge pl-badge-halt" title="Pauses before it runs">
                      ‖
                    </span>
                  )}
                  {s.count ? (
                    <span className="pl-badge pl-badge-count" title={s.count + " stops in this group"}>
                      {s.count}
                    </span>
                  ) : s.loop ? (
                    <span className="pl-badge pl-badge-loop" title={loopBadgeTitle(s.loop)}>
                      {loopBadge(s.loop)}
                    </span>
                  ) : null}
                </span>
                <span className="pl-name">{s.title || "Stop " + (s.index + 1)}</span>
                {s.status && <span className="pl-status">{s.status}</span>}
              </button>
            </li>
          ))}
        </ol>
      </div>
      {line.complex && (
        <div className="pl-canvas">
          {onOpenCanvas ? (
            <button type="button" className="linklike" onClick={onOpenCanvas}>
              Open on the canvas
            </button>
          ) : (
            <a className="linklike" href="#routes/canvas">
              Open on the canvas
            </a>
          )}
        </div>
      )}
      {stop && open && <StopPopover stop={stop} at={open} onClose={close} {...props} />}
    </div>
  );
}

/** The link into a stop is green once the route has reached that stop. */
function travelled(s: RouteStop): boolean {
  return s.tone !== "future";
}

/** Where a stop's popover goes, so all of it is in the window (judge 6
 * daily 11: on a route low in the page it hung off the bottom). Below the
 * stop when it fits; above it when there is more room there; else pinned to
 * the window's edge, scrolling inside (`maxH`). Left: centred on the stop,
 * kept 8 px inside both sides. Pure. */
export const POP_MARGIN = 8;
export function popPlace(
  at: { x: number; y: number; top?: number },
  size: { w: number; h: number },
  view: { w: number; h: number }
): { left: number; top: number; maxH: number } {
  const m = POP_MARGIN;
  const left = Math.max(m, Math.min(at.x - size.w / 2, view.w - size.w - m));
  const anchorTop = at.top ?? at.y;
  const below = view.h - (at.y + m) - m;
  const above = anchorTop - m - m;
  if (size.h <= below) return { left, top: at.y + m, maxH: below };
  if (size.h <= above) return { left, top: anchorTop - m - size.h, maxH: above };
  if (above > below) return { left, top: m, maxH: above };
  return { left, top: at.y + m, maxH: below };
}

export function StopPopover(props: ProgressLineProps & { stop: RouteStop; at: { x: number; y: number; top?: number }; onClose: (refocus: boolean) => void }) {
  const { stop, at, onClose, onRunAgain, onSkip, onJump, onRunAgainFrom, sessionOnly } = props;
  const box = useRef<HTMLDivElement>(null);
  // Placed once it can be measured; hidden until then, so it never flashes
  // where it doesn't fit.
  const [place, setPlace] = useState<{ left: number; top: number; maxH: number } | null>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el || typeof window === "undefined") return;
    const fit = () => {
      const r = el.getBoundingClientRect();
      setPlace(popPlace(at, { w: r.width || 280, h: el.scrollHeight || r.height }, { w: window.innerWidth, h: window.innerHeight }));
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, [at.x, at.y, at.top, stop.key]);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current(true);
      }
    };
    const down = (e: PointerEvent) => {
      const t = e.target as Node | null;
      // The "This session only" menu is portalled out of the popover.
      if (box.current && t && !box.current.contains(t) && !(t instanceof Element && t.closest(".pl-hit, .mf-menu"))) closeRef.current(false);
    };
    document.addEventListener("keydown", key, true);
    document.addEventListener("pointerdown", down, true);
    box.current?.focus();
    return () => {
      document.removeEventListener("keydown", key, true);
      document.removeEventListener("pointerdown", down, true);
    };
  }, []);
  const acts = stop.current || stop.tone === "danger";
  const act = (fn?: StopAction) => fn && (() => (fn(stop.stepId, stop), onClose(true)));
  const rows = stop.members || [];
  return (
    <div
      ref={box}
      className="pl-pop"
      role="dialog"
      aria-label={stop.title}
      tabIndex={-1}
      style={place ? { left: place.left, top: place.top, maxHeight: place.maxH } : { left: Math.max(POP_MARGIN, at.x - 140), top: at.y + POP_MARGIN, visibility: "hidden" }}
    >
      <div className="pl-pop-head">
        <Icon name={stop.glyph} size={16} />
        <b>{stop.title}</b>
        <span className={"pl-pop-word pl-t-" + stop.tone}>{stop.word}</span>
      </div>
      {stop.detail && <p className="pl-pop-line">{stop.detail}</p>}
      {stop.halt && <p className="pl-pop-line">Pauses before it runs.</p>}
      {stop.loop && <p className="pl-pop-line">{loopBadgeTitle(stop.loop)}</p>}
      {stop.inner && <p className="pl-pop-line">{stop.count} stops: {stop.inner.join(" · ")}</p>}
      {rows.length > 0 && (
        <ul className="pl-pop-list">
          {rows.map((m) => (
            <li key={m.key}>
              <i className={"pl-dot pl-t-" + m.tone} />
              {m.title} · {m.word.toLowerCase()}
            </li>
          ))}
        </ul>
      )}
      {stop.reason && <p className="pl-pop-line">{stop.reason}</p>}
      {(stop.output || stop.receipt) && <pre className="pl-pop-out">{stop.output || stop.receipt}</pre>}
      {acts && (onRunAgain || onSkip || onJump) && (
        <div className="pl-pop-acts">
          {onRunAgain && (
            <Button size="sm" onClick={act(onRunAgain)}>
              Run it again
            </Button>
          )}
          {onSkip && (
            <Button size="sm" onClick={act(onSkip)}>
              Skip this stop
            </Button>
          )}
          {onJump && (
            <Button size="sm" variant="ghost" onClick={act(onJump)}>
              Jump here
            </Button>
          )}
        </div>
      )}
      {onRunAgainFrom && stop.stepId && (
        <div className="pl-pop-acts">
          <Button size="sm" icon="restart" onClick={act(onRunAgainFrom)}>
            Run it again from here
          </Button>
        </div>
      )}
      {sessionOnly && !onRunAgainFrom && <SessionOnlyMenu stop={stop} edits={sessionOnly} onDone={() => onClose(true)} />}
    </div>
  );
}
