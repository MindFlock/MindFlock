/** The pane's Verify start form, in place under the status line: what "⋯ ›
 * Verify" (and "Verify again") opens — what the agent should prove and
 * where — never a modal over the terminal (VerifyStartForm).
 *
 * The verify row that used to sit here retired with 1.0 (SPEC §6.8, T-038):
 *
 *  - a Verify that waits on you (your steps, Verified / Not verified…) or
 *    failed (Please fix it / Leave it) is the tile's decision card, in the
 *    status line (grid/PaneDecision), with the stack's words and answers;
 *  - one under way is the session at work: its status line says so, and ⋯
 *    has Stop verifying;
 *  - a passed one is the status icon.
 *
 * So this returns null until the form is opened. */

import { useEffect, type JSX } from "react";
import type { Instance } from "../../api/types";
import { closeVerifyForm, markVerifyRowMounted, useVerifyForm, VerifyStartForm } from "../behaviors/VerifyStartForm";
import "./PaneVerifyStrip.css";

export function PaneVerifyStrip({ inst }: { inst: Pick<Instance, "title"> & Partial<Pick<Instance, "repo" | "verify">> }): JSX.Element | null {
  const title = inst.title;
  const formOpen = useVerifyForm((s) => s.open === title);
  // The ⋯ menu opens the form here only where a pane can show it.
  useEffect(() => markVerifyRowMounted(title), [title]);
  if (!formOpen) return null;
  return (
    <div className="pv-strip is-form" role="group" aria-label="Verify" data-no-drag onMouseDown={(e) => e.stopPropagation()}>
      <VerifyStartForm title={title} repo={inst.repo} onClose={() => closeVerifyForm(null)} />
    </div>
  );
}
