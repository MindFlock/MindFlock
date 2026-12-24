/// <reference types="vite/client" />
/** The sprite, read once at build time and split into its symbols.
 *
 * `sprite.svg` is the one source of every glyph. `<Icon>` draws a glyph by
 * copying its symbol's markup into its own `<svg>` instead of pointing a
 * `<use href="#…">` at a hidden sprite: popped-out windows and portals then
 * draw the same icons with nothing to mount first, the server render (the
 * icons test) holds the real shapes, and the working icon's ring can turn
 * under plain CSS. */
import spriteSource from "./sprite.svg?raw";
import type { IconName } from "./names";

export const SPRITE_SOURCE: string = spriteSource;

const SYMBOL = /<symbol id="([^"]+)" viewBox="0 0 24 24">([\s\S]*?)<\/symbol>/g;

/** Each symbol's id → its inner markup (paths, circles, rects). */
export const GLYPHS: ReadonlyMap<string, string> = new Map(
  Array.from(spriteSource.matchAll(SYMBOL), (m) => [m[1], m[2]] as [string, string])
);

export function glyphMarkup(name: IconName): string {
  return GLYPHS.get(name) ?? "";
}
