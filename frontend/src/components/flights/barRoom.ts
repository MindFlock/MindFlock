/** The room a session's box needs at every zoom (judge 2 D11: no two boxes
 * may overlap at any zoom).
 *
 * Under 90 % a frame's title bar is drawn larger so it stays legible (the
 * name's font follows 1 / zoom up to a cap, the chip and the bar's middle by
 * `--sky-g`, a chip's border by 1px / zoom), so the same bar is wider the
 * further out the camera is: measured in Chrome on v1-fleet, a frame is
 * widest at the Canvas's smallest zoom, up to 62 % wider than at 100 %; its
 * height and its route's width do not change with the zoom. A layout made
 * from the width at one zoom therefore runs boxes into each other at a
 * smaller one.
 *
 * `widestBar(frame)` gives the frame's width with its bar drawn as at
 * `ZOOM_MIN`: an unseen copy of the frame element holding a copy of its bar
 * (at a glance, the far level of detail, `--sky-z` = ZOOM_MIN), laid out
 * beside the frame, read and removed. The copy is made again only when the
 * bar's text or the frame's classes change, so a zoom costs nothing. 0 when
 * the frame has no title bar or nothing is laid out (jsdom). */

import { ZOOM_MIN } from "../../lib/skyLayout";

const seen = new WeakMap<HTMLElement, { key: string; w: number }>();

export function widestBar(frame: HTMLElement): number {
  const bar = frame.querySelector<HTMLElement>(":scope > .skl-frame-bar");
  const host = frame.parentElement;
  if (!bar || !host) return 0;
  const key = frame.className + "\u0000" + bar.textContent;
  const was = seen.get(frame);
  if (was && was.key === key) return was.w;
  const probe = frame.cloneNode(false) as HTMLElement;
  for (const a of ["data-line", "data-sky-box", "data-tour", "aria-label", "role", "tabindex", "id"]) probe.removeAttribute(a);
  probe.setAttribute("aria-hidden", "true");
  probe.setAttribute("inert", "");
  probe.setAttribute("data-glance", "");
  probe.setAttribute("data-lod", "far");
  probe.classList.add("skl-room-probe");
  probe.style.setProperty("--sky-z", String(ZOOM_MIN));
  for (const [k, v] of [
    ["position", "absolute"],
    ["left", "0"],
    ["top", "0"],
    ["visibility", "hidden"],
    ["pointer-events", "none"],
    ["width", "max-content"],
    ["transform", "none"],
  ])
    probe.style.setProperty(k, v);
  const copy = bar.cloneNode(true) as HTMLElement;
  copy.removeAttribute("data-tour");
  copy.style.removeProperty("margin-left");
  copy.style.removeProperty("transform");
  probe.appendChild(copy);
  host.appendChild(probe);
  const w = probe.offsetWidth;
  probe.remove();
  seen.set(frame, { key, w });
  return w;
}
