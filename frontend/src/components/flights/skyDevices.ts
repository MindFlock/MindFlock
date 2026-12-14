/**
 * Which device a Sky route runs on (UX unity pass 2, judge M7). A session
 * from another of your devices (`<device>::<title>`, the row's `device`)
 * sat among this device's routes with no mark. Two things fix that inside
 * the Sky: each card from another device wears its device's name on its bar
 * (`deviceTagOf`, SkyLine), and the routes are laid out this device's first,
 * then each other device's together (`groupByDevice`), so a device's routes
 * flow side by side instead of being strewn among yours.
 *
 * Pure (no component, no stylesheet).
 */
import type { Instance } from "../../api/types";

/** The tag on a remote route's bar: the device key and the name to show
 * (its hostname, else its key). null for a session on this device. */
export function deviceTagOf(row: Pick<Instance, "device" | "device_label"> | null | undefined): { key: string; label: string } | null {
  const key = String(row?.device || "").trim();
  if (!key) return null;
  return { key, label: String(row?.device_label || "").trim() || key };
}

/** `titles` reordered for the layout: this device's routes first, in their
 * order, then each other device's together, devices in the order their
 * first route came. Stable; a title with no row stays with this device's. */
export function groupByDevice(titles: readonly string[], rows: readonly Pick<Instance, "title" | "device">[]): string[] {
  const dev = new Map(rows.map((r) => [r.title, String(r.device || "")]));
  const local: string[] = [];
  const remote = new Map<string, string[]>();
  for (const t of titles) {
    const d = dev.get(t) || "";
    if (!d) local.push(t);
    else remote.set(d, [...(remote.get(d) || []), t]);
  }
  return [...local, ...[...remote.values()].flat()];
}
