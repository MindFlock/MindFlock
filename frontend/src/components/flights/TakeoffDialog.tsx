/** The "When <route> starts" dialog, retired (SPEC §7.6, §7.8): a saved
 * route's trigger is edited in its **Starts** row on Routes › Saved
 * (routes/RouteStarts). `TakeoffDialog` is kept as the door every old
 * "What starts it…" / "Takes off…" / a scheduled route's **Edit** still
 * opens: it opens Routes › Saved on that route with its Starts row in view
 * and focused, and closes itself. Nothing else changed for its callers.
 *
 * Also here, shared with the Starts row: the schedule's cron text and the
 * server's preview of it, and the hook's address with Copy. */

import { useEffect, useState, type JSX } from "react";
import { cronOf, cronPreview, onceOf, type CronPreview } from "../../lib/templates";
import { hookUrl, whenFormOf, type FlightPlan, type WhenForm } from "../../lib/flights";
import { toast } from "../../lib/toast";
import { useUi } from "../../state/store";
import { openRoutes } from "../routes/RoutesPage";
import { focusStartsOf } from "../routes/RouteStarts";
import "./StopParts.css";
import "./TakeoffDialog.css";

/** The cron text the server previews for a schedule's fields. */
export function whenCron(when: WhenForm): string {
  return (when.days === "cron" ? when.cron : when.days === "once" ? onceOf(when.date, when.at) : cronOf(when.at, when.days)).trim();
}

/** The cron text the server previews for a trigger ("" = not scheduled). */
export function triggerCron(plan: Pick<FlightPlan, "trigger">): string {
  if (plan.trigger.kind !== "schedule") return "";
  return whenCron(whenFormOf(plan.trigger.schedule));
}

/** The server's preview of a cron, fetched as it is typed (debounced). */
export function useCronPreview(cron: string): CronPreview | null {
  const [preview, setPreview] = useState<CronPreview | null>(null);
  useEffect(() => {
    if (!cron) {
      setPreview(null);
      return;
    }
    let live = true;
    const t = setTimeout(() => {
      cronPreview(cron)
        .then((pv) => live && setPreview(pv))
        .catch(() => live && setPreview(null));
    }, 300);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [cron]);
  return preview;
}

/** The hook's address, read-only, with Copy (once the plan is saved: the
 * server mints the token then). */
export function HookUrlRow({ plan }: { plan: FlightPlan }): JSX.Element {
  const url = hookUrl(plan.trigger);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(t);
  }, [copied]);
  if (!url) {
    return <span className="fl-fld-hint fl-hook-pending">Save to get the address outside systems POST to.</span>;
  }
  const copy = () => {
    const p = typeof navigator !== "undefined" && navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject(new Error("no clipboard"));
    p.then(
      () => {
        setCopied(true);
        toast("Copied the hook address");
      },
      () => toast("Couldn't copy — select the address and copy it")
    );
  };
  return (
    <span className="fl-hook-url">
      <input type="text" className="fl-input fl-mono" aria-label="Hook address" value={url} readOnly onFocus={(e) => e.currentTarget.select()} />
      <button type="button" className="btn btn-secondary fl-hook-copy" onClick={copy} title="Copy the address">
        {copied ? "Copied" : "Copy"}
      </button>
    </span>
  );
}

/** The door to a saved route's Starts row (the dialog that stood here
 * retired into it): a window open over the page (Schedule's card's Edit)
 * closes, Routes › Saved opens on `plan`, its Starts row scrolls into view
 * focused, and the caller's `onClose` runs. Draws nothing. */
export function TakeoffDialog({ plan, onClose }: { plan: FlightPlan; onClose(): void }): JSX.Element | null {
  useEffect(() => {
    focusStartsOf(plan.id);
    const ui = useUi.getState();
    if (ui.openDialog) ui.closeDialog();
    openRoutes("saved", { id: plan.id });
    onClose();
    // Once per opening: the door does not follow later renders.
  }, []);
  return null;
}
