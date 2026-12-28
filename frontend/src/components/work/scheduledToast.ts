/** The scheduled toast's two ways on (judge 7 newcomer 6): Undo takes the
 * schedule back (the templates just saved, by the names the server gave
 * them), Open shows it in Incoming › Scheduled. New closes back to the page
 * it was opened over, so scheduling from Incoming stays on Incoming. */

import { errMsg } from "../../lib/format";
import { ensureTemplates } from "../../lib/templates";
import { toast } from "../../lib/toast";
import { useUi } from "../../state/store";

type Api = <T = unknown>(path: string, opts?: { method?: string; json?: unknown }) => Promise<T>;

/** The toast's action (Undo) and link (Open) for `saved` template names.
 * `here`: saved on this computer (its list here is fetched again). */
export function scheduledActions(saved: readonly string[], dapi: Api, here: boolean) {
  const names = saved.filter(Boolean);
  return {
    action: names.length
      ? {
          label: "Undo",
          ariaLabel: "Undo: take the schedule back",
          onClick: () =>
            void Promise.all(names.map((n) => dapi("/api/templates/" + encodeURIComponent(n), { method: "DELETE" }))).then(
              () => {
                if (here) void ensureTemplates(true);
                toast(names.length > 1 ? "Not scheduled. The " + names.length + " tasks are off Scheduled" : "Not scheduled. It is off Scheduled");
              },
              (e) => toast("Couldn't take it back: " + errMsg(e), { error: true })
            ),
        }
      : undefined,
    link: { label: "Open", onClick: () => useUi.getState().openDialogFor("intake", "scheduled") },
  };
}
