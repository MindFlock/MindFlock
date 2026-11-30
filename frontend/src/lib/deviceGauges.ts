/** The sidebar's Memory and Usage rows follow the device you are looking at.
 *
 * Focus a session that lives on another of YOUR devices (a `device` row of
 * the merged list — never a peer's shared session) and both rows read THAT
 * device's own numbers, named for it ("OtherBox · Memory 9.8 / 32 GB");
 * focus one of this machine's sessions (or none) and they are this machine's
 * again. The numbers come from the device itself through this server's relay
 * (`/api/devices/<device>/fwd/api/{memory,system/memory,memory/history,usage}`,
 * core.remote `_FWD_ALLOWED_GAUGES`): read-only, and polled for the ONE device
 * shown — never one poll per device.
 *
 * A device that cannot answer (offline, or a MindFlock too old to forward
 * these routes: 404/502) shows "Can't read <device>'s …" — never this
 * machine's numbers under its name. */

import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Instance, MemoryReading, UsageResponse } from "../api/types";
import type { MemoryDetail, MemoryHistory } from "../components/usage/memoryModel";
import { useInstances } from "../state/queries";
import { useUi } from "../state/store";
import { devicePath } from "./devices";

/** The device the gauges read: its key (the MagicDNS label the relay takes)
 * and the name to show. */
export interface GaugeDevice {
  key: string;
  label: string;
}

/** The device of the focused session when it is another of yours, else null
 * (this machine). A peer's shared session (`remote_peer` / `peer_share`) is
 * someone else's machine: its numbers are not ours to read. */
export function gaugeDeviceFor(
  rows: readonly Partial<Instance>[] | null | undefined,
  focused: string | null | undefined,
): GaugeDevice | null {
  if (!focused || !rows) return null;
  const row = rows.find((r) => r.title === focused);
  if (!row || !row.device) return null;
  if (row.peer_share || (row as { remote_peer?: boolean }).remote_peer) return null;
  const label = String((row as { device_label?: string }).device_label || "").trim() || row.device;
  return { key: row.device, label };
}

/** {@link gaugeDeviceFor} over the live list and focus. */
export function useGaugeDevice(): GaugeDevice | null {
  const { data: rows } = useInstances();
  const focused = useUi((s) => s.focused);
  return gaugeDeviceFor(rows, focused);
}

/** The row's words while a device can't be read. */
export function cantReadText(label: string, what: "memory" | "usage"): { head: string; title: string } {
  return {
    head: `${label} · can't read ${what}`,
    title:
      `Can't read ${label}'s ${what === "usage" ? "Claude usage" : "memory"} — it isn't answering, ` +
      `or its MindFlock is too old to share it. Update MindFlock there, or focus one of this machine's ` +
      `sessions for this machine's numbers.`,
  };
}

/** A device's memory reading with its sessions renamed to the titles THIS
 * server lists them under (`<device>::<title>`), so a click opens the right
 * row and aliases apply. */
export function namespaceDetail(detail: MemoryDetail | null | undefined, device: string): MemoryDetail | null {
  if (!detail) return null;
  const sessions = Array.isArray(detail.sessions)
    ? detail.sessions.map((s) => (s && s.title && !s.title.includes("::") ? { ...s, title: `${device}::${s.title}` } : s))
    : detail.sessions;
  return { ...detail, sessions };
}

// The polls mirror this machine's (state/queries): 15 s for memory, 60 s for
// the sparkline while its popover is open, 30 s for usage. Keyed by device,
// so switching back to one shows its last numbers at once.

/** `GET /api/memory` on `device` (per-session memory + the machine). */
export function useDeviceMemoryDetail(device: string | null, enabled = true) {
  return useQuery({
    queryKey: ["device-memory-detail", device],
    queryFn: () => api<MemoryDetail>(devicePath(device || "", "/api/memory")),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: false,
    enabled: !!device && enabled,
  });
}

/** `GET /api/system/memory` on `device` (its level, reasons and launch gate). */
export function useDeviceMemory(device: string | null, enabled = true) {
  return useQuery({
    queryKey: ["device-system-memory", device],
    queryFn: () => api<MemoryReading>(devicePath(device || "", "/api/system/memory")),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: false,
    enabled: !!device && enabled,
  });
}

/** The last hour on `device` — its Memory popover's sparkline. */
export function useDeviceMemoryHistory(device: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["device-memory-history", device, 60],
    queryFn: () => api<MemoryHistory>(devicePath(device || "", "/api/memory/history?minutes=60")),
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    retry: false,
    enabled: !!device && enabled,
  });
}

/** `GET /api/usage` on `device` — its plan windows and period totals. */
export function useDeviceUsage(device: string | null) {
  return useQuery({
    queryKey: ["device-usage", device],
    queryFn: () => api<UsageResponse>(devicePath(device || "", "/api/usage")),
    refetchInterval: 30_000,
    refetchOnWindowFocus: true,
    retry: false,
    enabled: !!device,
  });
}

/** The rows that live on `device` (its sessions' token sums feed the
 * Usage popover's Session row). */
export function rowsOnDevice(rows: readonly Instance[], device: string): Instance[] {
  return rows.filter((r) => r.device === device && !r.peer_share && !(r as { remote_peer?: boolean }).remote_peer);
}
