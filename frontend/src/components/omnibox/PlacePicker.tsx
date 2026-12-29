/**
 * The top box's place picker: which computer new sessions start on, set
 * without words. Shown under the field only with more than one computer and
 * only while a line starts new work (pickerView): it never says one thing
 * while the lines say another. It shows the computer the words said
 * ("mac-mini", "from your words") until the person picks; a pick wins over
 * the words for every new line, and goes back to unset once the text is sent
 * or the box is emptied (placeChoice.ts). A session named stays where it is.
 * docs/web-ui.md "On another computer".
 */
import { useEffect } from "react";
import { Icon } from "../../icons";
import { Button } from "../ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { useDevices } from "../../state/queries";
import { HERE_CHOICE, pickerView, usePlaceChoice } from "./placeChoice";
import type { Piece } from "./thoughts";
import "./placePicker.css";

export function PlacePicker({ text, guest, pieces, failed }: { text: string; guest?: boolean; pieces: readonly Piece[] | null; failed: boolean }) {
  const m = useMenuTrigger();
  const { data } = useDevices();
  const computer = usePlaceChoice((s) => s.computer);
  const set = usePlaceChoice((s) => s.set);
  useEffect(() => {
    if (!text.trim()) usePlaceChoice.getState().reset();
  }, [text]);
  const others = (data?.devices || []).filter((d) => d.device && (d.connected || d.member));
  const view = guest || !text.trim() || !others.length ? null : pickerView(pieces, failed, computer, others);
  if (!view) return null;
  const entries: MenuEntry[] = [
    { kind: "group", label: "New sessions start on" },
    {
      id: "here",
      label: "This computer",
      icon: "device",
      checked: view.key === HERE_CHOICE,
      onSelect: () => set(HERE_CHOICE),
    },
    ...others.map((d) => ({
      id: "d:" + d.device,
      label: d.host || d.device,
      icon: "device" as const,
      detail: d.connected ? "" : "off now",
      checked: d.device === view.key,
      onSelect: () => set(d.device),
    })),
  ];
  return (
    <div className="tbx-where">
      <span className="tbx-where-label">New sessions start on</span>
      <Button size="sm" variant="quiet" {...m.triggerProps} title="Where new sessions start; a pick here wins over the computer your words say">
        <Icon name="device" size={12} />
        <span className="tbx-where-name">{view.label}</span>
        <Icon name="chev-d" size={12} />
      </Button>
      {view.why ? <span className="tbx-where-why">{view.why}</span> : null}
      {m.open ? <Menu {...m.menuProps} label="New sessions start on" side="bottom" align="start" entries={entries} /> : null}
    </div>
  );
}
