/** ui/Confirm — THE "are you sure" (SPEC §4.7): an S Dialog.
 *
 *  - The title asks with the name: "Close api-auth?".
 *  - The line under it says what is kept and how to undo: "The branch and its
 *    3 commits stay on disk. Recently closed can reopen it."
 *  - Two buttons: "Keep it" and the verb ("Close session"). The verb is red
 *    when it destroys something. Never "OK".
 *
 * Esc, the × and "Keep it" all call `onCancel`. Enter runs the verb, except
 * a destructive one: Enter never confirms something that deletes (T-025), so
 * a red verb shows no Enter and takes a click.
 *
 *   <Confirm title="Close api-auth?"
 *            body="The branch and its 3 commits stay on disk. Recently closed can reopen it."
 *            verb="Close session" destructive onConfirm={close} onCancel={keep} /> */

import type { ReactNode, RefObject } from "react";
import { Dialog, type DialogQuiet } from "./Dialog";

export interface ConfirmProps {
  /** Asks with the name: "Close api-auth?", "Delete the route “Nightly”?". */
  title: ReactNode;
  /** What is kept, and how to undo. */
  body: ReactNode;
  /** The verb that says what happens: "Close session", "Delete route". */
  verb: string;
  onConfirm(): void;
  onCancel(): void;
  /** Destroys something: the verb is drawn red. */
  destructive?: boolean;
  /** Defaults to "Keep it". */
  keepLabel?: string;
  /** Anything more the answer needs (a "Also delete the branch" box). */
  children?: ReactNode;
  initialFocus?: RefObject<HTMLElement | null>;
  inline?: boolean;
  /** Working on it: the verb is disabled (never sent twice). */
  busy?: boolean;
  /** Not ready to answer yet (a box left to tick). */
  disabled?: boolean;
  /** The layer's and the panel's ids (ui/Dialog). */
  id?: string;
  panelId?: string;
  role?: "dialog" | "alertdialog";
  /** The other way on, as the quiet link at the left ("Start anyway"). */
  quiet?: DialogQuiet;
  /** Enter never runs the verb, red or not (a risky go-ahead that is not
   * destructive: "Start anyway" once sleeping freed too little). */
  noEnter?: boolean;
}

export const KEEP_IT = "Keep it";

export function Confirm({
  title,
  body,
  verb,
  onConfirm,
  onCancel,
  destructive,
  keepLabel = KEEP_IT,
  children,
  initialFocus,
  inline,
  busy,
  disabled,
  id,
  panelId,
  role = "alertdialog",
  quiet,
  noEnter,
}: ConfirmProps) {
  return (
    <Dialog
      size="S"
      className="ui-confirm"
      title={title}
      purpose={body}
      onCancel={onCancel}
      cancelLabel={keepLabel}
      verb={{ label: verb, onRun: onConfirm, danger: destructive, noEnter: destructive || noEnter, busy, disabled }}
      initialFocus={initialFocus}
      inline={inline}
      id={id}
      panelId={panelId}
      role={role}
      quiet={quiet}
    >
      {children}
    </Dialog>
  );
}
