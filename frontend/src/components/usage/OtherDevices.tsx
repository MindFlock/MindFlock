/** The Mem popover's "Your other devices" section: one quiet line per
 * linked device — "Mac mini · 10 cores · CPU 23% · 9.1 of 16 GB free" —
 * so another device's memory and CPU read without focusing one of its
 * sessions. The numbers are the capability reports this server already
 * pulls from each device every 30 s (`GET /api/placement/devices`, the same
 * report Settings → Your devices → Placement shows): fetched once each time
 * the popover opens, no poll of its own. A device whose report is missing or
 * stale reads "not reporting" (lib/placement `peerHeadline`); a server
 * without placement, or with no other device, shows nothing. */

import { useQuery } from "@tanstack/react-query";
import { peerHeadline, placementApi } from "../../lib/placement";

export function OtherDevicesSection({ open }: { open: boolean }) {
  const q = useQuery({
    queryKey: ["placement-devices", "mem-pop"],
    queryFn: () => placementApi.devices(),
    staleTime: 0,
    refetchOnMount: "always",
    retry: false,
    enabled: open,
  });
  const peers = q.isError ? [] : q.data?.peers || [];
  if (!peers.length) return null;
  return (
    <>
      <div className="usage-pop-head mem-pop-sec">Your other devices</div>
      <ul className="mem-pop-list mem-devices-list" id="mem-other-devices">
        {peers.map((p) => {
          const line = peerHeadline(p);
          const name = p.report?.label || p.host || p.device;
          return (
            <li key={p.device} data-device={p.device}>
              <div className={"mem-device-row" + (line === "not reporting" ? " is-quiet" : "")} title={name + ": " + line}>
                <span className="mem-pop-label">{name}</span>
                <span className="mem-device-line">{line}</span>
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}
