/** A session renamed a moment ago keeps its new name on screen.
 *
 * A listing the server took before the rename can land after it (a poll
 * already on its way, a slow refetch). Without this its row would come back
 * under the old name for a beat, and the per-title state moved to the new
 * name would not find it. So each rename this browser saw is held here for
 * a short while: a row still under the old title is shown under the new one
 * (or left out, when the listing already has the new one too), until a
 * listing agrees or the hold runs out.
 *
 * A row is only taken for the renamed session when it is the same session:
 * the same lineage (or, on rows without one, the same branch). A new session
 * that took the freed old name a moment later stays itself.
 *
 * Leaf module: the instances query and lib/renameSession both use it. */

import type { Instance } from "../api/types";

/** How long a rename is held for a listing to catch up. */
export const RENAME_HOLD_MS = 15_000;

interface Held {
  to: string;
  at: number;
  lineage: string;
  branch: string;
}

const held = new Map<string, Held>();

function who(r: Partial<Instance> | undefined): { lineage: string; branch: string } {
  const x = (r || {}) as { lineage_id?: unknown; branch?: unknown };
  return {
    lineage: typeof x.lineage_id === "string" ? x.lineage_id : "",
    branch: typeof x.branch === "string" ? x.branch : "",
  };
}

function same(h: Held, r: Instance): boolean {
  const w = who(r);
  if (h.lineage && w.lineage) return h.lineage === w.lineage;
  if (h.branch && w.branch) return h.branch === w.branch;
  return !h.lineage && !h.branch;
}

/** Note that `from` is now called `to`. `row` is the session's row as it was
 * (its lineage and branch tell it from a new session of the old name). */
export function holdRename(from: string, to: string, row?: Partial<Instance>, now = Date.now()): void {
  if (!from || !to || from === to) return;
  // a → b, then b → c: whatever was held for a now means c.
  for (const h of held.values()) if (h.to === from) h.to = to;
  held.delete(to);
  // The same move told twice (this browser's answer, then the event): the
  // first told who the session is; a second without its row keeps that.
  const prev = held.get(from);
  const id = row || !prev || prev.to !== to ? who(row) : { lineage: prev.lineage, branch: prev.branch };
  held.set(from, { to, at: now, ...id });
}

/** The title `title` is known by now: the new name of a session renamed a
 * moment ago, else `title` itself. */
export function renamedTo(title: string, now = Date.now()): string {
  const h = held.get(title);
  return h && now - h.at <= RENAME_HOLD_MS ? h.to : title;
}

/** `rows` with every held rename applied (the same array when none applies).
 * A hold ends once a listing has the new title and not the old one. */
export function withRenames(rows: Instance[], now = Date.now()): Instance[] {
  if (!held.size) return rows;
  for (const [from, h] of held) if (now - h.at > RENAME_HOLD_MS) held.delete(from);
  if (!held.size) return rows;
  const titles = new Set(rows.map((r) => r.title));
  let changed = false;
  const out: Instance[] = [];
  for (const r of rows) {
    const h = held.get(r.title);
    const mine = !!h && same(h, r);
    // the listing has it under its new name too: the old row goes
    if (mine && titles.has(h.to)) {
      changed = true;
      continue;
    }
    const p = r.parent ? held.get(r.parent) : undefined;
    if (!mine && !p) {
      out.push(r);
      continue;
    }
    changed = true;
    out.push({ ...r, ...(mine ? { title: h.to } : {}), ...(p ? { parent: p.to } : {}) });
  }
  for (const [from, h] of held) if (titles.has(h.to) && !titles.has(from)) held.delete(from);
  return changed ? out : rows;
}

/** Test seam. */
export function _resetRenameHold(): void {
  held.clear();
}
