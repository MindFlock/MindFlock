/** When the rail groups its sessions by device.
 *
 * Sessions from another of your devices (titles `<device>::<name>`) or a
 * peer's shared ones ride on this rail too. With rows from two or more
 * devices, the rail groups them under a small header per device — this device
 * first — with its session count and how many of them need you, and each
 * header folds. A rail whose every row is on THIS device shows no headers
 * (there is nothing to tell apart). A rail whose only rows are on ONE other
 * device keeps its header too: with no header nothing would say those
 * sessions run somewhere else.
 *
 * Pure: the Sidebar passes the counts it already has. */

export interface RailDeviceCounts {
  /** Rows on this device (sessions and open windows). */
  local: number;
  /** Rows per other device or peer group, any order. */
  others: readonly number[];
}

export function showDeviceHeaders(c: RailDeviceCounts): boolean {
  const withRows = (c.local > 0 ? 1 : 0) + c.others.filter((n) => n > 0).length;
  return withRows >= 2 || (withRows === 1 && c.local === 0);
}

/** How many of `titles` are on the Needs you list. */
export function needsCount(titles: readonly string[], needs: ReadonlySet<string>): number {
  let n = 0;
  for (const t of titles) if (needs.has(t)) n += 1;
  return n;
}
