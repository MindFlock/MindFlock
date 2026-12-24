/** Button — THE button family (styles/system.css), one shape everywhere
 * (SPEC §4.7, the form kit).
 *
 *   variant    look                          use it for
 *   primary    filled accent                 the ONE action a row or dialog
 *                                            is for: Answer, Done, Carry on,
 *                                            Retry, Restart, Yes, Start
 *   secondary  outline                       the alternatives: Skip, Open,
 *                                            Always, No…, Change schedule
 *   quiet      text only, a fill on hover    quiet extras: Show on Sky, ?,
 *                                            a link-like "Set up…" in a row
 *              (`ghost` is its older name and draws the same)
 *   danger     filled red                    a destructive confirm: Delete
 *   ghost + btn-broken   text in the red     a small destructive action:
 *                                            Remove a row, Discard draft
 *
 *   size       sm 24px (a list row) · md 28px (default: a dialog, a detail
 *              pane, a settings row) · lg 36px (a first-run or empty-state
 *              call to action)
 *
 * The rule: in a row that needs you, the FIRST action is primary, always.
 * Corners are --radius-control, the StateChip's own, so a chip and the
 * Answer beside it are one family.
 *
 * In JSX:   <Button variant="primary" size="sm" onClick={…}>Done</Button>
 *           <Button variant="primary" icon="plus" kbd="Enter">Start</Button>
 *           <Button variant="quiet" icon="x" aria-label="Close" />  (icon-only:
 *             give it an aria-label and wrap it in a ui/Tooltip)
 * Classes:  <button className={btnClass("secondary", "sm")}>Skip</button>
 *           (the same as "btn btn-secondary btn-sm")
 *
 * `.btn-primary` on its own (no `.btn`) is the older spelling and still
 * draws the same primary; new code writes `btnClass`. */

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { Kbd } from "./Kbd";
import "./form.css";

export type ButtonVariant = "primary" | "secondary" | "quiet" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

/** The classes of a button. `quiet` draws the system's ghost tier. */
export function btnClass(variant: ButtonVariant = "secondary", size: ButtonSize = "md"): string {
  const tier = variant === "quiet" ? "ghost" : variant;
  return "btn btn-" + tier + (size === "sm" ? " btn-sm" : size === "lg" ? " btn-lg" : "");
}

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** A glyph before the words (or alone: then give the button an aria-label). */
  icon?: IconName;
  /** The key that presses it, shown at the end ("Enter", "⇧Y"). */
  kbd?: string;
  children?: ReactNode;
};

export function Button({ variant = "secondary", size = "md", icon, kbd, className, type = "button", children, ...rest }: ButtonProps) {
  const iconOnly = icon !== undefined && (children === undefined || children === null || children === false);
  const cls = btnClass(variant, size) + (iconOnly ? " btn-icon" : "") + (className ? " " + className : "");
  return (
    <button type={type} className={cls} {...rest}>
      {icon ? <Icon name={icon} size={size === "lg" ? 16 : 14} /> : null}
      {children}
      {kbd ? <Kbd>{kbd}</Kbd> : null}
    </button>
  );
}
