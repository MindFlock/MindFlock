/** The rail's tools, folded: one "▸ Tools 6 · Assistant · Shared files…" row
 * at the top of the sidebar, over every bar the person keeps above the
 * session list (Customize → Sidebar decides which, and their order).
 *
 * The rail's top used to be six tool rows (eleven buttons) before the first
 * session, which left four sessions on a 1280×800 screen and pushed a second
 * device's sessions — the ones asking a question too — below the fold. The
 * sessions come first now; each tool is one click away, its row exactly what
 * it was (drag grip, buttons, counts) once the fold is open.
 *
 * The bars stay MOUNTED while folded (hidden, not unmounted): their polls and
 * the counts they keep go on, and the header counts and names the bars that
 * really draw something — a Tickets bar with no tracker connected renders
 * nothing and is not counted. Open or folded is this browser's
 * (`mf_toolsopen`), like the rail's other folds. */

import { useLayoutEffect, useRef, useState, type ReactNode } from "react";

export const TOOLS_OPEN_KEY = "mf_toolsopen";

function loadOpen(): boolean {
  try {
    return typeof localStorage !== "undefined" && localStorage.getItem(TOOLS_OPEN_KEY) === "1";
  } catch {
    return false;
  }
}

function saveOpen(on: boolean) {
  try {
    localStorage.setItem(TOOLS_OPEN_KEY, on ? "1" : "0");
  } catch {
    /* storage unavailable */
  }
}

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
  const [open, setOpen] = useState(loadOpen);
  const body = useRef<HTMLDivElement | null>(null);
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
  const names = toolsNames(drawn, labelOf);
  const toggle = () => {
    saveOpen(!open);
    setOpen(!open);
  };
  const toggleBtn = drawn.length > 0 && (
        <button
          type="button"
          id="rail-tools-toggle"
          className="rail-tools-toggle"
          aria-expanded={open}
          aria-controls="rail-tools-body"
          title={(open ? "Fold the tools away" : "Show the tools") + (names ? ": " + names : "")}
          onClick={toggle}
        >
          <span className="rt-caret" aria-hidden="true">
            {open ? "▾" : "▸"}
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
    <div id="rail-tools" className={"rail-tools" + (open ? " open" : "") + (side ? " with-side" : "")}>
      {side ? (
        <div className="rail-head">
          {toggleBtn}
          {side}
        </div>
      ) : (
        toggleBtn
      )}
      <div id="rail-tools-body" ref={body} hidden={!open}>
        {children}
      </div>
    </div>
  );
}
