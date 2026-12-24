/** The Prompts bar's menu: every saved prompt, opened from the bar's
 * "Paste ▾" button so the bar itself stays one line however many prompts
 * there are.
 *
 * A ui/Menu (SPEC §4.7): its head says where a pick lands, then yours, then
 * the built-ins, and "Manage prompts…" last behind a hairline. Picking one
 * hands it back to the bar, which pastes it — this menu never touches a
 * session. Its id is in the keymap's POPOVER_IDS, so a Delete or Ctrl+W
 * pressed at it can never end the session behind it. */

import type { Preset } from "../../lib/presets";
import { Menu, type CloseReason, type MenuEntry, type MenuHead } from "../ui/Menu";

/** The head: what it does, and where a pick goes. */
export function promptsMenuHead(targetLabel: string): MenuHead {
  return {
    icon: "terminal",
    title: "Paste a prompt",
    sub: targetLabel ? "Into " + targetLabel + ", not sent: press Enter to send" : "Select a session first",
  };
}

/** Yours, the built-ins, then Manage prompts…. */
export function promptsMenuEntries(
  mine: Preset[],
  builtins: Preset[],
  onPick: (p: Preset) => void,
  onManage: () => void,
): MenuEntry[] {
  const out: MenuEntry[] = [];
  if (mine.length) out.push({ kind: "group", label: "Yours" });
  for (const p of mine) out.push({ id: "u:" + p.name, label: p.name, onSelect: () => onPick(p) });
  if (builtins.length) out.push({ kind: "group", label: "Built-in" });
  for (const p of builtins) out.push({ id: "b:" + p.name, label: p.name, onSelect: () => onPick(p) });
  out.push({ kind: "group" });
  out.push({ id: "manage", label: "Manage prompts…", icon: "edit", onSelect: onManage });
  return out;
}

export function PromptsMenu({
  anchor,
  mine,
  builtins,
  targetLabel,
  onPick,
  onManage,
  onClose,
}: {
  anchor: HTMLElement;
  mine: Preset[];
  builtins: Preset[];
  /** Where a pick lands, for the head; "" when nowhere. */
  targetLabel: string;
  onPick(p: Preset): void;
  onManage(): void;
  /** `refocus`: give the keyboard back to the button (Esc). */
  onClose(refocus: boolean): void;
}) {
  return (
    <Menu
      id="prompts-menu"
      label="Paste a saved prompt"
      anchor={{ el: anchor }}
      head={promptsMenuHead(targetLabel)}
      width={300}
      entries={promptsMenuEntries(mine, builtins, onPick, onManage)}
      onClose={(r: CloseReason) => onClose(r === "escape" || r === "tab")}
    />
  );
}
