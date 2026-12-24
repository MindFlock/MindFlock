/** The Flights glyph and the bird on a line: the MindFlock bird — the raven
 * of the website's hero and the app's flock (lib/flock.ts, `/bird.png`), not
 * a drawn gull. The sprite is one frame, white stripped to alpha, so it is
 * used as a CSS MASK over `currentColor`: the bird takes the colour of
 * wherever it sits (the top bar, the pane strip, the Sky, a tone). Its wings
 * are the part above the hinge line, so the marker flaps by scaling that band
 * about the hinge — the same beat flock.ts draws on its canvas. */

import type { CSSProperties, HTMLAttributes } from "react";
import { Icon, stopIconName, type IconSize } from "../../icons";
import "./SkyFlock.css";

/** The sprite (backend/web/static/bird.png) and its wing hinge, as flock.ts
 * reads them. */
export const SPRITE_URL = "/bird.png";
export const SPRITE_W = 216;
export const SPRITE_H = 160;
export const HINGE = 0.56;

/** The sprite at `width` px: its height, and the wing band (above the hinge)
 * and body band (below it) the marker draws as two masked halves. */
export function spriteBox(width: number): { w: number; h: number; wings: number; body: number } {
  const h = Math.round(((width * SPRITE_H) / SPRITE_W) * 10) / 10;
  const wings = Math.round(h * HINGE * 10) / 10;
  return { w: width, h, wings, body: Math.round((h - wings) * 10) / 10 };
}

/** `currentColor` through the sprite: the mask, at `size` / `position`. */
export function spriteMask(size: string, position: string): CSSProperties {
  const img = "url(" + SPRITE_URL + ")";
  return {
    backgroundColor: "currentColor",
    WebkitMaskImage: img,
    maskImage: img,
    WebkitMaskRepeat: "no-repeat",
    maskRepeat: "no-repeat",
    WebkitMaskSize: size,
    maskSize: size,
    WebkitMaskPosition: position,
    maskPosition: position,
  };
}

/** The viewer asked for no motion (false on a server render). */
export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** The still bird, ~16px, inline wherever a flight or a flyway is named. */
export function Bird({ size = 16, className = "" }: { size?: number; className?: string }) {
  return (
    <svg
      className={"fl-bird" + (className ? " " + className : "")}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      style={spriteMask("contain", "center")}
      aria-hidden="true"
      focusable="false"
    />
  );
}

/** The marker's look for a tone: the class the canvas colours it by
 * (FlywayCanvas.css: working green, `you` gold, halted red, paused grey), the
 * sprite's class, and whether its wings beat — only while the flock works,
 * and never for a viewer who asked for no motion. */
export function birdLook(tone: string, reduced = prefersReducedMotion()): { className: string; sprite: string; flaps: boolean } {
  const flaps = tone === "working" && !reduced;
  return { className: "fl-bird-marker tone-" + tone, sprite: "fl-bird-big fl-sprite-bird" + (flaps ? " fl-flapping" : ""), flaps };
}

/** The bird in hand (round 12): what a press on it says (`title`, lib/
 * stopEditing `birdAction`) and the pointer / key handlers the canvas drives
 * its click and its drag with. Without it the bird is a picture. */
export type BirdHand = { title: string; className?: string } & Pick<
  HTMLAttributes<HTMLSpanElement>,
  "onClick" | "onKeyDown" | "onPointerDown" | "onPointerMove" | "onPointerUp" | "onPointerCancel" | "onContextMenu"
>;

/** The bird on a line (the Sky, the pane's Flight tab), standing on the box
 * the flight is at: flapping while the flock works, still and gold when
 * perched on you, red when halted, grey when paused. Placed by `left` / `top`
 * so a move to the next box is a hop (a CSS transition), not a jump. With a
 * `hand` it is a button: a click halts / carries on / retries, a drag jumps
 * the flight (FlywayCanvas). Its name stays where it is; what a press does is
 * its title and its description. */
export function BirdMarker({ tone, x, y, label, size = 24, hand, className = "", formation = false }: { tone: string; x: number; y: number; label: string; size?: number; hand?: BirdHand; className?: string; /** Round 15: flying in the V behind the leader (`data-formation`). */ formation?: boolean }) {
  const look = birdLook(tone);
  const box = spriteBox(size);
  const whole = box.w + "px " + box.h + "px";
  const { title, className: held, ...on } = hand || { title: label };
  const cls = [look.className, className, held].filter(Boolean).join(" ");
  return (
    <span
      className={cls}
      style={{ left: x, top: y }}
      role={hand ? "button" : "img"}
      aria-label={label}
      aria-description={hand ? title : undefined}
      tabIndex={hand ? 0 : undefined}
      title={title}
      data-tour="flights-bird"
      data-formation={formation ? "v" : undefined}
      {...on}
    >
      <span className={look.sprite} style={{ width: box.w, height: box.h }}>
        <span className="fl-sprite-wings" style={{ top: 0, height: box.wings, ...spriteMask(whole, "0 0") }} />
        <span className="fl-sprite-body" style={{ top: box.wings, height: box.body, ...spriteMask(whole, "0 " + -box.wings + "px") }} />
      </span>
    </span>
  );
}

/** The icon sizes of the set (SPEC §4.5): a stop drawn at any other size
 * takes the nearest one, so every stop keeps the 1.6 stroke of the grid. */
const ICON_SIZES: readonly IconSize[] = [12, 14, 16, 18, 24];
export function nearestIconSize(px: number): IconSize {
  return ICON_SIZES.reduce((best, s) => (Math.abs(s - px) < Math.abs(best - px) ? s : best), 16 as IconSize);
}

/** A stop's icon by its kind (the palette, the boxes, the inspector's head):
 * the set's `stop-*` glyph (icons/names `stopIconName`), so Routes, the
 * Canvas and the shell draw one language. The stop that waits for you (`you`,
 * the older `perch`) is the raised hand. */
export function StopIcon({ kind, size = 16 }: { kind: string; size?: number }) {
  const perch = kind === "you" || kind === "perch";
  return <Icon name={stopIconName(kind)} size={nearestIconSize(size)} className={"fl-stop-icon" + (perch ? " fl-stop-icon-perch" : "")} />;
}
