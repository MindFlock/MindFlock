/** ui/Kbd — a key as it is shown in the app (SPEC §4.7): 11 px, radius 4, a
 * hairline edge with a heavier bottom, muted. On a Button it takes the
 * button's ink.
 *
 *   <Kbd>Enter</Kbd>
 *   <Kbd keys={["⌘", "K"]} />     one chip per key, side by side
 *
 * Arrow keys inside a Kbd are the one place arrows are written as text
 * (↑ ↓ ← →, SPEC §4.5). A Kbd is what a sighted person reads; it is hidden
 * from screen readers unless `label` names it, because the control it sits
 * on already carries the key (`aria-keyshortcuts`). */

import type { ReactNode } from "react";
import { shownKey } from "../../lib/platform";
import "./form.css";

export type KbdProps = {
  children?: ReactNode;
  /** Several keys pressed together, drawn as one chip each. */
  keys?: string[];
  /** The words a screen reader says ("Command K"); hidden without one. */
  label?: string;
  className?: string;
};

export function Kbd({ children, keys, label, className }: KbdProps) {
  const a11y = label ? { "aria-label": label } : { "aria-hidden": true as const };
  if (keys && keys.length) {
    return (
      <span className={"ui-kbds" + (className ? " " + className : "")} {...(label ? { role: "img" } : {})} {...a11y}>
        {keys.map((k, i) => (
          <kbd key={i} className="ui-kbd">
            {shownKey(k)}
          </kbd>
        ))}
      </span>
    );
  }
  return (
    <kbd className={"ui-kbd" + (className ? " " + className : "")} {...a11y}>
      {typeof children === "string" ? shownKey(children) : children}
    </kbd>
  );
}
