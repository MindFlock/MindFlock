/** The bottom bar's devices item (SPEC §5.5, devicesItemModel):
 * `▭ ethan-laptop +2`, a red st-offline icon while one of your computers is
 * not connected. It opens Devices upward: each computer with its memory and
 * free disk space, its CPU and, for your other computers, its "Takes sessions when another runs
 * short" switch (the same tick as Settings › Your computers › When this
 * computer runs short › Move them to), then This computer › (the This computer popover,
 * memory/MemoryPopover), Add a computer… (the Add a computer dialog,
 * devices/AddComputer) and Your phone… (Settings › Your phone). */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import { useDevices, useMemory } from "../../../../state/queries";
import { placementApi } from "../../../../lib/placement";
import { openSettings } from "../../../../lib/openSettings";
import { openAddComputer } from "../../../devices/AddComputer";
import { Icon } from "../../../../icons";
import { Popover } from "../../../ui/Popover";
import { Switch } from "../../../ui/Switch";
import type { MenuItem } from "../../../ui/Menu";
import { ThisComputerPopover } from "../memory/MemoryPopover";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem } from "../../registry";
import { TAKES_LABEL, computerRows, devicesItemView, type ComputerRow } from "./devicesItemModel";
import type { Targets } from "../memory/thisComputerModel";
import "./devices.css";

export const DEVICES_ITEM_ID = "bottom.devices";

type Open = { what: "devices" | "this"; el: HTMLElement } | null;

export function DevicesItem() {
  const resp = useDevices().data;
  const v = devicesItemView(resp);
  const [open, setOpen] = useState<Open>(null);
  return (
    <>
      <BarButton
        label={v.title}
        icon="device"
        active={!!open}
        className="mf-devices-item"
        onClick={(el) => setOpen((o) => (o || !el ? null : { what: "devices", el }))}
      >
        {v.text}
        {v.offline > 0 && <Icon name="st-offline" size={12} className="mf-devices-off" />}
      </BarButton>
      {open?.what === "devices" && (
        <DevicesPopover
          anchor={open.el}
          onThisComputer={() => setOpen({ what: "this", el: open.el })}
          onClose={() => setOpen((o) => (o?.what === "devices" ? null : o))}
        />
      )}
      {open?.what === "this" && <ThisComputerPopover anchor={open.el} onClose={() => setOpen(null)} />}
    </>
  );
}

/** The footer rows (SPEC §5.5): This computer ›, Add a computer…, Your phone…. */
export function devicesFooter(onThisComputer: () => void): MenuItem[] {
  return [
    { id: "this-computer", label: "This computer", icon: "memory", onSelect: onThisComputer },
    { id: "add-computer", label: "Add a computer…", icon: "plus", onSelect: openAddComputer },
    { id: "phone", label: "Your phone…", icon: "phone", onSelect: () => openSettings("mobile") },
  ];
}

function DevicesPopover({ anchor, onThisComputer, onClose }: { anchor: HTMLElement; onThisComputer: () => void; onClose: () => void }) {
  const resp = useDevices().data;
  const reading = useMemory().data;
  // Each computer's last report, read while the popover is open (the server
  // pulls them every 30 s already; no poll while it is closed).
  const placement = useQuery({
    queryKey: ["placement-devices", "devices-pop"],
    queryFn: () => placementApi.devices(),
    refetchInterval: 30_000,
    refetchOnMount: "always",
    retry: false,
  });
  // The person's switches, the query Settings › Your computers reads.
  const takes = useQuery({
    queryKey: ["placement-takes"],
    queryFn: () => api<{ targets?: Targets }>("/api/placement/takes"),
    staleTime: 30_000,
    retry: false,
  });
  const qc = useQueryClient();
  const setTakes = async (key: string, on: boolean) => {
    await placementApi.saveSettings({ targets: { [key]: { takes: on } } });
    void qc.invalidateQueries({ queryKey: ["placement-takes"] });
    void qc.invalidateQueries({ queryKey: ["placement-settings"] });
    void qc.invalidateQueries({ queryKey: ["placement-devices"] });
  };
  const rows = computerRows(resp, reading, placement.isError ? null : placement.data, takes.data?.targets ?? null);
  return (
    <Popover title="Computers" anchor={{ el: anchor }} side="top" align="end" width={340} footer={devicesFooter(onThisComputer)} onClose={onClose}>
      <DevicesPopoverBody rows={rows} onTakes={(key, on) => void setTakes(key, on)} />
    </Popover>
  );
}

/** Each computer: its name, its memory and CPU, and, for another computer,
 * the switch (this computer's own is not a choice made here). */
export function DevicesPopoverBody({ rows, onTakes }: { rows: ComputerRow[]; onTakes(key: string, on: boolean): void }) {
  return (
    <ul className="mf-devices-pop">
      {rows.map((r) => (
        <li key={r.key} className="mf-devices-one" data-device={r.key} data-here={r.here || undefined}>
          <div className="mf-devices-head">
            <Icon name="device" size={14} />
            <span className="mf-devices-name">{r.name}</span>
            {r.here && <span className="mf-devices-tag">this one</span>}
            {!r.connected && <Icon name="st-offline" size={14} label="Not connected" />}
          </div>
          {r.note ? <div className="mf-devices-line mf-devices-note">{r.note}</div> : null}
          {r.memory || r.disk ? (
            <div className="mf-devices-line">
              {r.memory}
              {r.memory && r.disk ? <span className="mf-devices-sep"> · </span> : null}
              {r.disk ? (
                <span className="mf-devices-disk" data-tone={r.diskTone || undefined}>
                  {r.disk}
                </span>
              ) : null}
            </div>
          ) : null}
          {r.cpu ? <div className="mf-devices-line">{r.cpu}</div> : null}
          {!r.here && r.takes !== null && (
            <div className="mf-devices-takes" title={(r.takesWhy ? r.takesWhy + ". " : "") + "Also in Settings › Your computers."}>
              <span>{TAKES_LABEL}</span>
              <Switch checked={r.takes} onChange={(on) => onTakes(r.key, on)} label={TAKES_LABEL + ": " + r.name} />
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

registerBarItem({
  id: DEVICES_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 70,
  label: "Computers",
  optional: true,
  render: DevicesItem,
  foldAs: { step: FOLD.deviceName, to: "icon" },
});

