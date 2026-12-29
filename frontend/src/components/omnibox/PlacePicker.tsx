/**
 * The top box's place picker: which computer new work starts on, set
 * without words. Shown under the field only while there is text and more
 * than one computer; "This computer" by default, and back to it once the
 * text is sent or the box is emptied (placeChoice.ts). Words that say a
 * computer ("on ml-rig") still win for their line; a session named stays
 * where it is. docs/web-ui.md "On another computer".
 */
import { useEffect } from "react";
import { Icon } from "../../icons";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { useDevices } from "../../state/queries";
import { usePlaceChoice } from "./placeChoice";
import "./placePicker.css";

export function PlacePicker({ text, guest }: { text: string; guest?: boolean }) {
  const m = useMenuTrigger();
  const { data } = useDevices();
  const computer = usePlaceChoice((s) => s.computer);
  const set = usePlaceChoice((s) => s.set);
  useEffect(() => {
    if (!text.trim()) usePlaceChoice.getState().reset();
  }, [text]);
  const others = (data?.devices || []).filter((d) => d.device && (d.connected || d.member));
  if (guest || !text.trim() || !others.length) return null;
  const chosen = others.find((d) => d.device === computer);
  const label = chosen ? chosen.host || chosen.device : "This computer";
  const entries: MenuEntry[] = [
    { kind: "group", label: "New sessions start on" },
    {
      id: "here",
      label: "This computer",
      icon: "device",
      checked: !chosen,
      onSelect: () => set(""),
    },
    ...others.map((d) => ({
      id: "d:" + d.device,
      label: d.host || d.device,
      icon: "device" as const,
      detail: d.connected ? "" : "off now",
      checked: d.device === computer,
      onSelect: () => set(d.device),
    })),
  ];
  return (
    <div className="tbx-where">
      <span className="tbx-where-label">New sessions start on</span>
      <Button size="sm" variant="quiet" {...m.triggerProps} title="Where a new session starts when your words don't say a computer">
        <Icon name="device" size={12} />
        <span className="tbx-where-name">{label}</span>
        <Icon name="chev-d" size={12} />
      </Button>
      {m.open ? <Menu {...m.menuProps} label="New sessions start on" side="bottom" align="start" entries={entries} /> : null}
    </div>
  );
}
