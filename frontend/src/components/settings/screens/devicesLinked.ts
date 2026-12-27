/** Settings › Your computers lists every computer the app treats as yours
 * (judge 4, daily finding 3: "Your other computers: None yet" while the
 * sidebar, the bottom bar and Move to already named mac-mini as mine).
 *
 * "Yours" is the bottom bar's rule (devicesItemModel.isLinked): one of Your
 * devices, paired with its access token, or answering now. The roster shows
 * Your devices (GET /api/fleet); this adds the paired ones that aren't among
 * them, each with its real state. Pure. */

import type { Device, DevicesResponse } from "../../../api/types";
import { linkedDevices } from "../../bars/items/devices/devicesItemModel";

/** Under the paired rows, once: what being paired gives, and what it doesn't. */
export const PAIRED_NOTE =
  "Paired with its access token: sessions can start and move there, but settings don't sync with it. Add it with Add a computer to share settings too.";

/** The paired computers that are yours but not on the roster (by key). */
export function pairedOnly(resp: DevicesResponse | null | undefined, memberKeys: readonly string[]): Device[] {
  const keys = new Set(memberKeys.map((k) => k.toLowerCase()));
  return linkedDevices(resp).filter((d) => !d.member && !keys.has(d.device.toLowerCase()));
}

/** One paired computer's line: its state now. */
export function pairedLine(d: Device): string {
  if (d.connected) {
    const n = d.sessions || 0;
    return "Connected" + (n ? " · " + n + (n === 1 ? " session" : " sessions") : "");
  }
  if (d.reachable && d.remote_control === false) return "Remote control is off there";
  if (d.reachable && d.needs_token) return "It asks for a new access token";
  return "Not connected" + (d.error ? ": " + d.error : "");
}
