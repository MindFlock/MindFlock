/** `<Icon name size label?>`: one glyph of the MindFlock icon set (SPEC §4.5).
 *
 * Drawn in `currentColor` at 12, 14, 16 (default), 18 or 24 px, always with
 * the 1.6 stroke of the 24-unit grid. Without `label` the icon is decoration
 * and hidden from screen readers (the button or text beside it carries the
 * meaning); with `label` it is an image with that name. An icon-only button
 * puts the words on the button itself (`aria-label` and a tooltip) and leaves
 * the icon unlabelled; `findUnlabelledIconOnly` (icons/a11y.ts) checks that.
 *
 * Status glyphs (`st-*`) carry their state colour (SPEC §4.3); every other
 * glyph takes the colour of its text. */
import type { CSSProperties } from "react";
import { STATE_TONE, type IconName, type IconSize, type StateIconName } from "./names";
import { glyphMarkup } from "./sprite";
import "./Icon.css";

export type IconProps = {
  name: IconName;
  size?: IconSize;
  /** The words a screen reader says. Leave it out when the icon sits beside
   * text or inside a control that has its own label. */
  label?: string;
  className?: string;
  style?: CSSProperties;
};

export function Icon({ name, size = 16, label, className, style }: IconProps) {
  const tone = (STATE_TONE as Record<string, string | undefined>)[name];
  const cls = "mf-icon" + (tone ? " mf-icon-" + tone : "") + (className ? " " + className : "");
  const a11y = label ? { role: "img", "aria-label": label } : { "aria-hidden": true as const };
  return (
    <svg
      className={cls}
      data-icon={name}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      focusable="false"
      style={style}
      {...a11y}
      dangerouslySetInnerHTML={{ __html: glyphMarkup(name) }}
    />
  );
}

/** The state colour a status glyph is drawn in, or undefined for the rest. */
export function iconTone(name: IconName) {
  return STATE_TONE[name as StateIconName];
}
