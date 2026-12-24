/** The rail's tools, folded: one "▸ Tools 6" row at the top of the sidebar,
 * over every bar the person keeps above the session list (Customize →
 * Sidebar decides which, and their order).
 *
 * The rail's top used to be six tool rows (eleven buttons) before the first
 * session, which left four sessions on a 1280×800 screen and pushed a second
 * device's sessions — the ones asking a question too — below the fold. The
 * sessions come first now.
 *
 * Opening Tools draws the bars in a POPOVER anchored under the row (pass-2
 * M11), floating over the list — never in the list's flow, so opening it
 * can't push a needs-you row off the rail. Each tool is its usual row there
 * (drag grip, buttons, counts). It closes on Escape (focus back on the
 * toggle), a press outside it, or a press of one of its plain buttons (the
 * tool opened what it opens); a button that opens a menu of its own keeps it
 * up. It is never remembered across reloads: the rail always starts with
 * the sessions in sight.
 *
 * The bars stay MOUNTED while closed (hidden, not unmounted): their polls and
 * the counts they keep go on, and the header counts and names the bars that
 * really draw something — a Tickets bar with no tracker connected renders
 * nothing and is not counted. */

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../icons";

/** The bar keys (`data-bar`) of the slots under `root` that draw something:
 * a slot always holds its grip, so one with nothing else is an empty bar. */
export function drawnBars(root: ParentNode | null): string[] {
  if (!root) return [];
  const out: string[] = [];
  root.querySelectorAll<HTMLElement>(".bar-slot[data-bar]").forEach((el) => {
    if (el.childElementCount > 1) out.push(el.dataset.bar || "");
  });
  return out;
}

/** "Assistant · Shared files · Database" — the folded row's names. */
export function toolsNames(keys: readonly string[], labelOf: (key: string) => string): string {
  return keys.map(labelOf).filter(Boolean).join(" · ");
}

/** A press inside a popup another component portalled to the body (a
 * bar's own menu, a dialog it opened) — not "outside" the Tools popover. */
function inPortalledPopup(t: Element): boolean {
  return !!t.closest('[role="menu"], [role="dialog"], [role="listbox"], [aria-modal="true"]');
}

/** Whether a press on `btn` (inside the popover) finishes with it: a plain
 * button did what it does; one that opens a menu of its own (aria-haspopup /
 * aria-expanded) keeps the popover up. */
export function closesTools(btn: Pick<Element, "hasAttribute"> | null): boolean {
  if (!btn) return false;
  return !(btn.hasAttribute("aria-haspopup") || btn.hasAttribute("aria-expanded"));
}

export function ToolsFold({
  labelOf,
  side,
  children,
}: {
  /** A bar key's name, as Customize → Sidebar lists it. */
  labelOf(key: string): string;
  /** Drawn beside the toggle on the same row (the rail's Find row): the
   * toggle is then just "▸ Tools 5", its names in the tooltip. */
  side?: ReactNode;
  children: ReactNode;
}) {
  // Never remembered: a reload starts with the sessions in sight.
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement | null>(null);
  const body = useRef<HTMLDivElement | null>(null);
  const toggleRef = useRef<HTMLButtonElement | null>(null);
  const [drawn, setDrawn] = useState<string[]>([]);
  // Count what the bars draw, now and whenever one appears or empties (a
  // tracker connected, an extension turned on).
  useLayoutEffect(() => {
    const el = body.current;
    if (!el) return;
    const read = () => {
      const next = drawnBars(el);
      setDrawn((prev) => (prev.join("\n") === next.join("\n") ? prev : next));
    };
    read();
    if (typeof MutationObserver === "undefined") return;
    const mo = new MutationObserver(read);
    mo.observe(el, { childList: true, subtree: true });
    return () => mo.disconnect();
  }, []);
  // Nothing left to show: closed.
  useEffect(() => {
    if (open && drawn.length === 0) setOpen(false);
  }, [open, drawn.length]);
  // Open: Escape, a press outside, or a finished button closes it.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      const t = e.target;
      if (!(t instanceof Element)) return;
      if (root.current?.contains(t) || inPortalledPopup(t)) return;
      setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      // A bar's own menu or a dialog takes its Escape first.
      const a = document.activeElement;
      if (a instanceof Element && !root.current?.contains(a) && inPortalledPopup(a)) return;
      e.stopPropagation();
      setOpen(false);
      toggleRef.current?.focus();
    };
    document.addEventListener("pointerdown", onDown, true);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("pointerdown", onDown, true);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open]);
  // Fit it inside the window: it floats over the list, scrolling itself if
  // the bars are taller than the room under the row.
  useLayoutEffect(() => {
    const el = body.current;
    if (!open || !el) return;
    const top = el.getBoundingClientRect().top;
    el.style.maxHeight = Math.max(160, window.innerHeight - top - 12) + "px";
  }, [open]);
  const names = toolsNames(drawn, labelOf);
  const toggleBtn = drawn.length > 0 && (
        <button
          ref={toggleRef}
          type="button"
          id="rail-tools-toggle"
          className="rail-tools-toggle"
          aria-expanded={open}
          aria-controls="rail-tools-body"
          title={(open ? "Close the tools" : "Show the tools") + (names ? ": " + names : "")}
          onClick={() => setOpen((v) => !v)}
        >
          <span className="rt-caret" aria-hidden="true">
            <Icon name={open ? "chev-d" : "chev-r"} size={12} />
          </span>
          <span className="rt-word">Tools</span>
          <span className="rt-count" aria-label={drawn.length + (drawn.length === 1 ? " tool" : " tools")}>
            {drawn.length}
          </span>
          {!open && names && !side && (
            <span className="rt-names" aria-hidden="true">
              {names}
            </span>
          )}
        </button>
  );
  return (
    <div ref={root} id="rail-tools" className={"rail-tools" + (open ? " open" : "") + (side ? " with-side" : "")}>
      {side ? (
        <div className="rail-head">
          {toggleBtn}
          {side}
        </div>
      ) : (
        toggleBtn
      )}
      <div
        id="rail-tools-body"
        ref={body}
        role="group"
        aria-label="Tools"
        hidden={!open}
        onClick={(e) => {
          const btn = e.target instanceof Element ? e.target.closest("button") : null;
          if (btn && body.current?.contains(btn) && closesTools(btn)) setOpen(false);
        }}
      >
        {children}
      </div>
    </div>
  );
}
