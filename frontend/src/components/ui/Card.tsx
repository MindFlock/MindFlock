/** ui/Card — a group of settings rows (SPEC §4.7, §9.1): the title (and an
 * optional one-line sub) OUTSIDE the card, then the card itself, radius 12,
 * its rows divided by hairlines. A card shows at most 6 rows; the rest go in
 * its **More options** fold, which says in one line what is inside.
 *
 *   <Card title="Sessions" sub="How sessions start and sleep"
 *         more={{ summary: "Idle timeout, start command, environment", children: <>…rows…</> }}>
 *     <Row …/> <Row …/>
 *   </Card>
 *
 * The fold opens from outside, three ways, so search, Changed from default
 * and a deep link can land on a row inside it:
 *   · a link to `#<row id>` (on load and on every hash change),
 *   · `revealRow(id)`: opens the fold that holds the row, scrolls to it,
 *     tints it for 3 s (--sel, SPEC §9.2) and focuses its control,
 *   · `moreOpen` / `onMoreOpenChange`, to hold the fold's state yourself.
 * The folded rows stay in the page (hidden), so a lookup by id finds them. */

import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import "./form.css";

/** The event `revealRow` sends; every Card listens for it. */
export const REVEAL_EVENT = "mf-reveal-row";

/** How long a landed row keeps its selection tint. */
export const LANDED_MS = 3000;

export type CardMore = {
  /** One line on what is inside ("Idle timeout, start command, environment"). */
  summary?: string;
  /** How many rows are inside (shown as "More options · 3"). */
  count?: number;
  children: ReactNode;
};

export type CardProps = {
  title: ReactNode;
  /** One muted line beside the title. */
  sub?: ReactNode;
  /** One small control at the right of the title ("Add a computer"). */
  action?: ReactNode;
  children?: ReactNode;
  more?: CardMore;
  /** Hold the fold's state yourself (else the card keeps it). */
  moreOpen?: boolean;
  onMoreOpenChange?(open: boolean): void;
  id?: string;
  /** The registry id of the setting a whole card edits (an editor, not a
   * row), so search and a `#<id>` link land on the card. */
  setting?: string;
  className?: string;
};

/** Finds a row by id — its own, or the registry id a row with a screen id
 * of its own carries as `data-setting` (ui/Row `setting`). Ids are matched
 * as given (no CSS escaping needed). */
export function rowById(id: string): HTMLElement | null {
  if (typeof document === "undefined" || !id) return null;
  return document.getElementById(id) ?? document.querySelector<HTMLElement>('[data-setting="' + id.replace(/["\\]/g, "\\$&") + '"]');
}

/** Scrolls to a row, tints it for 3 s and focuses its first control. */
function land(el: HTMLElement, focus: boolean) {
  el.scrollIntoView?.({ block: "center", behavior: "smooth" });
  el.classList.add("is-landed");
  const t = Number(el.dataset.uiLanded || 0);
  if (t) clearTimeout(t);
  el.dataset.uiLanded = String(setTimeout(() => el.classList.remove("is-landed"), LANDED_MS));
  if (focus) {
    const ctl = el.querySelector<HTMLElement>(
      ".ui-row-ctl button:not(:disabled), .ui-row-ctl input:not(:disabled), .ui-row-ctl select, .ui-row-ctl textarea, .ui-row-ctl [tabindex='0']",
    );
    ctl?.focus({ preventScroll: true });
  }
}

/** Opens the fold that holds row `id` (if any), then lands on the row.
 * Returns whether the row exists. */
export function revealRow(id: string, opts: { focus?: boolean } = {}): boolean {
  const el = rowById(id);
  if (!el) return false;
  document.dispatchEvent(new CustomEvent(REVEAL_EVENT, { detail: { id } }));
  // The fold renders open on the next frame; land after it.
  const go = () => land(el, opts.focus ?? true);
  if (typeof requestAnimationFrame === "function") requestAnimationFrame(() => requestAnimationFrame(go));
  else go();
  return true;
}

/** The fold button's words: "More options · 3". */
export function moreLabel(count?: number): string {
  return count ? `More options · ${count}` : "More options";
}

export function Card({ title, sub, action, children, more, moreOpen, onMoreOpenChange, id, setting, className }: CardProps) {
  const [ownOpen, setOwnOpen] = useState(false);
  const open = moreOpen ?? ownOpen;
  const setOpen = useCallback(
    (v: boolean) => {
      if (moreOpen === undefined) setOwnOpen(v);
      onMoreOpenChange?.(v);
    },
    [moreOpen, onMoreOpenChange],
  );
  const fold = useRef<HTMLDivElement>(null);
  const wrap = useRef<HTMLElement>(null);
  const auto = useId();
  const titleId = auto + "-title";
  const foldId = auto + "-fold";

  useEffect(() => {
    if (typeof document === "undefined") return;
    const holds = (rid: string) => {
      const el = rowById(rid);
      return !!el && !!fold.current && fold.current.contains(el);
    };
    const onReveal = (e: Event) => {
      const rid = (e as CustomEvent<{ id: string }>).detail?.id;
      if (rid && holds(rid)) setOpen(true);
    };
    const fromHash = () => {
      const rid = decodeURIComponent(location.hash.slice(1));
      const el = rid ? rowById(rid) : null;
      if (!el || !wrap.current?.contains(el)) return;
      if (holds(rid)) setOpen(true);
      requestAnimationFrame(() => requestAnimationFrame(() => land(el, true)));
    };
    document.addEventListener(REVEAL_EVENT, onReveal);
    window.addEventListener("hashchange", fromHash);
    fromHash();
    return () => {
      document.removeEventListener(REVEAL_EVENT, onReveal);
      window.removeEventListener("hashchange", fromHash);
    };
  }, [setOpen]);

  return (
    <section ref={wrap} id={id} className={"ui-card-wrap" + (className ? " " + className : "")} aria-labelledby={titleId} data-setting={setting}>
      <header className="ui-card-head">
        {/* h2: a card sits under its page's h1 (Settings), so a screen
            reader's heading list has no gap (SPEC §15.1). */}
        <h2 id={titleId} className="ui-card-title">
          {title}
        </h2>
        {sub ? <p className="ui-card-sub">{sub}</p> : null}
        {action ? <span className="ui-card-action">{action}</span> : null}
      </header>
      <div className="ui-card">
        {children}
        {more ? (
          <>
            <button type="button" className="ui-card-more" aria-expanded={open} aria-controls={foldId} onClick={() => setOpen(!open)}>
              <Icon name="chev-r" size={12} />
              <span className="ui-card-more-label">{moreLabel(more.count)}</span>
              {more.summary && !open ? <span className="ui-card-more-sum">· {more.summary}</span> : null}
            </button>
            <div ref={fold} id={foldId} className="ui-card-fold" hidden={!open}>
              {more.children}
            </div>
          </>
        ) : null}
      </div>
    </section>
  );
}
