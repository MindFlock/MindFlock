/** Delete with Undo. The server's delete is final (a tombstone that syncs to
 * every computer), so the page waits before it sends it: the project leaves
 * the list at once, the toast offers Undo, and only when the toast is gone
 * is the delete sent. Leaving the page meanwhile sends it then. */

import { useSyncExternalStore } from "react";
import { api } from "../../api/client";
import { toast } from "../../lib/toast";
import { deleteProject, errorWords } from "./projectsApi";

/** How long Undo stays possible. */
export const UNDO_MS = 8000;

const pending = new Map<string, ReturnType<typeof setTimeout>>();
const subs = new Set<() => void>();
let snapshot: ReadonlySet<string> = new Set();

function changed() {
  snapshot = new Set(pending.keys());
  for (const f of [...subs]) f();
}

/** The ids deleted on screen whose delete is not sent yet. */
export function useHiddenProjects(): ReadonlySet<string> {
  return useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => snapshot,
    () => snapshot
  );
}

async function send(id: string, name: string) {
  pending.delete(id);
  try {
    await deleteProject(id);
  } catch (e) {
    toast(errorWords(e, `Couldn't delete ${name}.`), { error: true });
  } finally {
    changed();
  }
}

/** Delete `id` once Undo has had its time. */
export function deleteWithUndo(id: string, name: string) {
  if (pending.has(id)) return;
  pending.set(
    id,
    setTimeout(() => void send(id, name), UNDO_MS)
  );
  changed();
  toast(`Deleted ${name}.`, {
    duration: UNDO_MS,
    action: {
      label: "Undo",
      onClick: () => {
        const t = pending.get(id);
        if (t) clearTimeout(t);
        pending.delete(id);
        changed();
        toast(`${name} is back.`);
      },
    },
  });
}

/** Leaving the page sends what is still waiting (the tab may not come back). */
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    for (const [id, t] of pending) {
      clearTimeout(t);
      // Through api() like every call, with keepalive so the request outlives
      // the page. A failure only means the next visit still shows it.
      void api("/api/project/" + encodeURIComponent(id) + "/delete", { json: {}, keepalive: true }).catch(() => {});
    }
    pending.clear();
  });
}
