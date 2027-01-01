/** What a click on a sentence or a chip does: open what its Fact says
 * (`open`: a hash, a URL or a session). Nothing is worked out here. */

import { openSession } from "../../lib/quietSession";
import { useUi } from "../../state/store";
import { instances } from "../../lib/sessionActions";
import { openHash } from "./address";
import type { Fact, WorkRow } from "./projectsApi";

/** The session's title for a lineage id: the page's own work rows first,
 * then the sessions this window knows. "" when none. */
export function titleOf(lineageId: string, work: readonly WorkRow[] = []): string {
  const w = work.find((r) => r.lineage_id === lineageId);
  if (w?.title) return w.title;
  const row = instances().find((i) => (i as unknown as { lineage_id?: string }).lineage_id === lineageId);
  return row?.title || "";
}

/** Whether a fact opens anything. */
export function opens(f: Fact | null | undefined): boolean {
  const o = f?.open;
  return !!(o && (o.hash || o.url || o.session));
}

export function openFact(f: Fact | null | undefined, work: readonly WorkRow[] = []): void {
  const o = f?.open;
  if (!o) return;
  if (o.hash) openHash(o.hash);
  else if (o.url) window.open(o.url, "_blank", "noopener");
  else if (o.session) {
    const t = titleOf(o.session, work);
    if (!t) return;
    // Projects is a view of its own: the session's tile is on the grid (a
    // session named on the page was selected behind it, and nothing seemed
    // to happen).
    useUi.getState().setView("grid");
    openSession(t);
  }
}
