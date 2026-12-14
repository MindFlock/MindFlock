/** Fair share of the CPU (backend core/fair_share.py): a session whose
 * commands kept the CPU busy for minutes, while the machine is busy, gets a
 * lower CPU weight so new and small work gets room. Nothing is stopped and
 * nothing is capped: it still uses every cycle the others leave idle.
 *
 * Words for the row marker, the long-command chip and card, and the two
 * actions: Give it full speed and Never slow this session down. */

import { instApi } from "../api/client";
import type { FairShare, Instance } from "../api/types";
import { queryClient, refreshInstances } from "../state/queries";
import { displayName } from "../state/store";
import { errMsg } from "./format";
import { toast } from "./toast";

/** The session's fair-share word, or null (absent on an older server). */
export function fairShareOf(inst: Pick<Instance, "fair_share"> | null | undefined): FairShare | null {
  const f = inst?.fair_share;
  return f && typeof f === "object" ? f : null;
}

/** Whether the session is slowed to make room now. */
export function isSlowed(inst: Pick<Instance, "fair_share"> | null | undefined): boolean {
  return !!fairShareOf(inst)?.slowed;
}

/** The marker's text, small enough for a rail row. */
export const SLOWED_LABEL = "slowed";

/** The marker's tooltip: the server's reason, then what a click offers. */
export function slowedTitle(f: FairShare): string {
  const why = (f.why || "Slowed to make room for other work. Nothing was stopped.").trim();
  return why + " — click to give it full speed or never slow it down";
}

/** The line the long-command chip and card add when its session is slowed. */
export function slowedNote(inst: Pick<Instance, "fair_share"> | null | undefined): string {
  return isSlowed(inst) ? "Slowed to make room for other work (nothing was stopped)" : "";
}

function refresh(): void {
  void refreshInstances();
  void queryClient.invalidateQueries({ queryKey: ["fair-share"] });
}

/** `POST /api/instances/{title}/fair-share/full-speed`. */
export async function giveFullSpeed(title: string): Promise<boolean> {
  try {
    await instApi<{ full_speed: boolean }>(title, "/fair-share/full-speed", { method: "POST" });
  } catch (e) {
    toast("Couldn't give " + displayName(title) + " full speed — " + errMsg(e));
    return false;
  }
  toast(displayName(title) + " runs at full speed again until its agent restarts");
  refresh();
  return true;
}

/** `POST /api/instances/{title}/fair-share/pin` — "Never slow this session down". */
export async function pinFairShare(title: string, pinned: boolean): Promise<boolean> {
  try {
    await instApi<{ pinned: boolean }>(title, "/fair-share/pin", { method: "POST", json: { pinned } });
  } catch (e) {
    toast("Couldn't change that — " + errMsg(e));
    return false;
  }
  toast(pinned ? displayName(title) + " will never be slowed down" : displayName(title) + " may be slowed again to make room");
  refresh();
  return true;
}
