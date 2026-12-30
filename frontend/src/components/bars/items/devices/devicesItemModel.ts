/** Your computers as the bottom bar's computer item (items/computer), the
 * usage item and Settings › Your computers read them, from GET /api/devices:
 * which of them are linked, and what this one is called. */

import type { Device, DevicesResponse } from "../../../../api/types";

/** The switch's words (SPEC §5.5, §13.1): the same tick as Settings › Your
 * computers › When this computer runs short › Move them to. */
export const TAKES_LABEL = "Takes sessions when another runs short";

/** One of your other computers counts once it is linked: one of Your
 * devices, paired with a token, or answering now. A MindFlock merely seen on
 * the tailnet is not yours yet. */
export function isLinked(d: Partial<Device>): boolean {
  return !!(d.member || d.same_fleet || d.has_token || d.connected);
}

/** Your other computers (not this one), linked ones only. */
export function linkedDevices(resp: DevicesResponse | null | undefined): Device[] {
  const self = resp?.self?.device || "";
  return (resp?.devices || []).filter((d) => d && d.device && d.device !== self && isLinked(d));
}

/** What this computer is called: its hostname, else its tailnet name. */
export function selfName(resp: DevicesResponse | null | undefined): string {
  return String(resp?.self?.host || resp?.self?.device || "").trim() || "This computer";
}
