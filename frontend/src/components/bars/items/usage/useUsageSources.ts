/** What each of your computers says about its own accounts (usageAcross.ts):
 * this one's poll, and the others' `GET /api/usage` over the device link. A
 * computer that stops answering keeps its last numbers. */

import { useQueries } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { devicePath } from "../../../../lib/devices";
import { useDevices, useInstances, useUsage } from "../../../../state/queries";
import type { Instance } from "../../../../api/types";
import { linkedDevices, selfName } from "../devices/devicesItemModel";
import type { UsageSource } from "./usageAcross";
import type { UsageAnswer, UsageRow } from "./usageItemModel";

/** This computer's own sessions (another's run on that one's accounts). */
export function rowsHere(rows: readonly Instance[] | null | undefined): UsageRow[] {
  return (rows || []).filter((r) => !r.device) as UsageRow[];
}

/** "mac-mini.local" → "mac-mini": the ending says nothing in a narrow bar. */
const shortHost = (name: string) => name.replace(/\.local$/i, "");

/** `fresh`: the pop-up is open, so each computer reads its accounts anew. */
export function useUsageSources(fresh = false, mine?: UsageAnswer | null): (UsageSource & { failed: boolean; asked: boolean })[] {
  const resp = useDevices().data;
  const rows = useInstances().data;
  const own = useUsage().data as UsageAnswer | undefined;
  const others = linkedDevices(resp);
  const answers = useQueries({
    queries: others.map((d) => ({
      queryKey: fresh ? ["device-usage", d.device, "refresh"] : ["device-usage", d.device],
      queryFn: () => api<UsageAnswer>(devicePath(d.device, "/api/usage" + (fresh ? "?refresh=1" : ""))),
      staleTime: fresh ? 0 : 25_000,
      refetchInterval: fresh ? (false as const) : 60_000,
      refetchIntervalInBackground: false,
      retry: false,
      enabled: d.connected !== false,
    })),
  });
  return [
    { device: "", name: shortHost(selfName(resp)), usage: mine ?? own, rows: rowsHere(rows), failed: false, asked: true },
    ...others.map((d, i) => ({
      device: d.device,
      name: shortHost(String(d.host || d.device)),
      usage: answers[i]?.data,
      rows: (rows || []).filter((r) => r.device === d.device && !r.peer_share) as UsageRow[],
      failed: d.connected === false || !!answers[i]?.isError,
      asked: !!answers[i]?.data,
    })),
  ];
}
