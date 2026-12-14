/** Decisions — one small line icon per card family (lib/decisions
 * FAMILY_OF): the card's type at a glance, in its accent colour. Stroke
 * icons on a 20-unit grid, `currentColor`, no fill, so both themes and
 * every surface set follow the token they sit on. */

import type { ReactNode } from "react";
import type { DecisionFamily } from "../../lib/decisions";

const PATHS: Readonly<Record<DecisionFamily, ReactNode>> = {
  // A shield with a keyhole: it asks for permission.
  permission: (
    <>
      <path d="M10 2.5 16 4.8v4.6c0 3.7-2.5 6.6-6 8.1-3.5-1.5-6-4.4-6-8.1V4.8z" />
      <circle cx="10" cy="8.6" r="1.6" />
      <path d="M10 10.2v2.6" />
    </>
  ),
  // A speech bubble with a question mark.
  question: (
    <>
      <path d="M4 4.5h12a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5H9l-3.5 3v-3H4A1.5 1.5 0 0 1 2.5 13V6A1.5 1.5 0 0 1 4 4.5z" />
      <path d="M8.3 8a1.8 1.8 0 1 1 2.6 1.6c-.6.3-.9.7-.9 1.3" />
      <path d="M10 12.6v.1" />
    </>
  ),
  // A clipboard with a tick: finished work to check.
  check: (
    <>
      <rect x="4" y="3.5" width="12" height="14" rx="1.6" />
      <path d="M7.5 3.5V2.6h5v.9" />
      <path d="m7.2 10.6 2 2 3.8-4" />
    </>
  ),
  // A route: two stops joined by a winding line.
  route: (
    <>
      <circle cx="5" cy="15" r="1.8" />
      <circle cx="15" cy="5" r="1.8" />
      <path d="M6.8 15H12a2.5 2.5 0 0 0 0-5H8a2.5 2.5 0 0 1 0-5h5.2" />
    </>
  ),
  // A stop sign with a bar: the route stopped on a failure.
  halted: (
    <>
      <path d="M7 2.5h6L17.5 7v6L13 17.5H7L2.5 13V7z" />
      <path d="M10 6.3v4.6" />
      <path d="M10 13.6v.1" />
    </>
  ),
  // An arrow leaving a tray: the work goes out (commit, push, PR).
  ship: (
    <>
      <path d="M10 13V3.5" />
      <path d="m6.3 7 3.7-3.7L13.7 7" />
      <path d="M3.5 12.5v2.7c0 .8.7 1.5 1.5 1.5h10c.8 0 1.5-.7 1.5-1.5v-2.7" />
    </>
  ),
  // A folded map: a plan waiting for Go.
  plan: (
    <>
      <path d="m2.5 5 5-2 5 2 5-2v12l-5 2-5-2-5 2z" />
      <path d="M7.5 3v12" />
      <path d="M12.5 5v12" />
    </>
  ),
  // Three heads: a team run.
  team: (
    <>
      <circle cx="10" cy="6.2" r="2.3" />
      <circle cx="4.6" cy="8.2" r="1.7" />
      <circle cx="15.4" cy="8.2" r="1.7" />
      <path d="M6 16.5a4 4 0 0 1 8 0" />
      <path d="M1.8 15a2.8 2.8 0 0 1 4-2.4" />
      <path d="M18.2 15a2.8 2.8 0 0 0-4-2.4" />
    </>
  ),
};

export function DecisionIcon({ family, size = 16 }: { family: DecisionFamily; size?: number }) {
  return (
    <svg
      className="dc-icon"
      data-family={family}
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {PATHS[family]}
    </svg>
  );
}
