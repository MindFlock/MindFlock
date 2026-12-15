/** Button — THE button family (styles/system.css), one shape everywhere.
 *
 *   variant    look                          use it for
 *   primary    filled accent                 the ONE action a row or dialog
 *                                            is for: Answer, Done, Carry on,
 *                                            Retry, Restart, Yes, Start
 *   secondary  outline                       the alternatives: Skip, Open,
 *                                            Always, No…, Change schedule
 *   ghost      text only, a fill on hover    quiet extras: Show on Sky, ?
 *   danger     filled red                    a destructive confirm: Delete
 *   ghost + btn-broken   text in the red     a small destructive action:
 *                                            Remove a row, Discard draft
 *
 *   size       default 28px (a dialog, a detail pane); sm 24px (a list row)
 *
 * The rule: in a row that needs you, the FIRST action is primary, always.
 * Corners are --radius-control, the StateChip's own, so a chip and the
 * Answer beside it are one family.
 *
 * In JSX:   <Button variant="primary" size="sm" onClick={…}>Done</Button>
 * Classes:  <button className={btnClass("secondary", "sm")}>Skip</button>
 *           (the same as "btn btn-secondary btn-sm")
 *
 * `.btn-primary` on its own (no `.btn`) is the older spelling and still
 * draws the same primary; new code writes `btnClass`. */

import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "md" | "sm";

export function btnClass(variant: ButtonVariant = "secondary", size: ButtonSize = "md"): string {
  return "btn btn-" + variant + (size === "sm" ? " btn-sm" : "");
}

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
};

export function Button({ variant = "secondary", size = "md", className, type = "button", ...rest }: ButtonProps) {
  return <button type={type} className={btnClass(variant, size) + (className ? " " + className : "")} {...rest} />;
}
