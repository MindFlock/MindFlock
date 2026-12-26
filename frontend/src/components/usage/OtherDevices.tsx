/** The Mem popover's "Your other devices" section: one quiet line per
 * linked device — "Mac mini · 10 cores · CPU 23% · 9.1 of 16 GB free" —
 * so another device's memory and CPU read without focusing one of its
 * sessions. The numbers are the capability reports this server already
 * pulls from each device every 30 s (`GET /api/placement/devices`, the same
 * report Settings → Your devices → Placement shows): fetched once each time
 * the popover opens, no poll of its own. A device whose report is missing or
 * stale reads "not reporting" (lib/placement `peerHeadline`); a server
 * without placement, or with no other device, shows nothing.
 *
 * Below it, the This computer popover's "Your other computers"
 * (OtherComputersSection). */

import { useQuery } from "@tanstack/react-query";
import { Icon } from "../../icons";
import { peerHeadline, placementApi } from "../../lib/placement";
import { otherLine, type OtherComputer } from "../bars/items/memory/thisComputerModel";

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
      <div className="usage-pop-head mem-pop-sec">Your other computers</div>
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

/** The This computer popover's "Your other computers" (SPEC §13.1;
 * bars/items/memory/MemoryPopover): each one's state in words ("fine",
 * "memory tight", "not connected"), its free memory and whether it takes
 * sessions. A row opens that computer's own popover in place. Nothing
 * linked: no section. */
export function OtherComputersSection({ rows, onOpen }: { rows: OtherComputer[]; onOpen?: (key: string) => void }) {
  if (!rows.length) return null;
  return (
    <div className="mf-comp-sec" data-others>
      <div className="mf-comp-sec-head">Your other computers</div>
      <ul className="mf-comp-others">
        {rows.map((c) => {
          const line = otherLine(c);
          return (
            <li key={c.key}>
              <button
                type="button"
                className="mf-comp-other"
                data-device={c.key}
                title={"Open " + c.name}
                onClick={() => onOpen?.(c.key)}
              >
                <Icon name="device" size={14} />
                <span className="mf-comp-other-name">{c.name}</span>
                <span className="mf-comp-other-line">{line}</span>
                <Icon name="chev-r" size={12} />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
