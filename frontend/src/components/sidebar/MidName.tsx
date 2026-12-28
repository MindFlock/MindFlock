/** A session name that ellipsizes in the MIDDLE (lib/midName): drawn inside
 * the caller's own title span, so its font, tooltip and click stay theirs.
 *
 * The tail (the name's last whole words) is always drawn. The head gives
 * way at a word: while it does not fit, the name is drawn as its first
 * whole words, "…", and the tail (judge 6 newcomer 2), measured in the
 * name's own font each time the space changes. The full name stays in the
 * layout (hidden) so the space it is given never depends on what is drawn,
 * and for a screen reader. Without a way to measure (no ResizeObserver),
 * CSS's ellipsis cuts the head as before. */

import { useLayoutEffect, useRef, useState } from "react";
import { splitName, wordCut } from "../../lib/midName";

let canvas: HTMLCanvasElement | null = null;

/** A measurer in `el`'s font, or null when the page cannot measure. */
function measurer(el: HTMLElement): ((s: string) => number) | null {
  if (typeof document === "undefined") return null;
  canvas = canvas || document.createElement("canvas");
  const ctx = canvas.getContext?.("2d");
  if (!ctx) return null;
  const cs = getComputedStyle(el);
  ctx.font = cs.font || [cs.fontStyle, cs.fontWeight, cs.fontSize, cs.fontFamily].join(" ");
  return (s) => ctx.measureText(s).width;
}

export function MidName({ text }: { text: string }) {
  const [head, tail] = splitName(text);
  const headRef = useRef<HTMLSpanElement>(null);
  const [cut, setCut] = useState<string | null>(null);

  useLayoutEffect(() => {
    const el = headRef.current;
    if (!el || !tail || typeof ResizeObserver === "undefined") {
      setCut(null);
      return;
    }
    const fit = () => {
      const width = measurer(el);
      // A pixel of slack: the browser's text and the canvas's round apart.
      setCut(width && el.scrollWidth > el.clientWidth ? wordCut(head, el.clientWidth - 1, width) : null);
    };
    fit();
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    return () => ro.disconnect();
  }, [head, tail]);

  if (!tail) return <>{text}</>;
  return (
    <span className={"mid-name" + (cut !== null ? " is-cut" : "")}>
      <span className="mid-head" ref={headRef}>
        {head}
      </span>
      <span className="mid-tail">{tail}</span>
      {cut !== null ? (
        <span className="mid-drawn" aria-hidden="true">
          {cut}…{tail}
        </span>
      ) : null}
    </span>
  );
}
