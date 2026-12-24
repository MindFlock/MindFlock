/** The ⋯ overflow: every action that applies but is not the one you came
 * for. A ⋯ button that opens a ui/Menu (SPEC §4.7): the one menu look, keys
 * and type-ahead, portalled to <body> and placed so all of it is on screen
 * (it flips up near the window's foot by itself). Esc closes the menu and
 * only the menu: the dialog behind keeps its own Esc.
 *
 * Renders nothing at all when there is nothing applicable — a ⋯ that opens
 * onto an empty box is worse than no ⋯. */

import type { SyntheticEvent } from "react";
import { Icon } from "../icons";
import { btnClass } from "./ui/Button";
import { Menu, useMenuTrigger, type MenuEntry } from "./ui/Menu";
import { Tooltip } from "./ui/Tooltip";

/** One entry in a ⋯ menu. */
export interface MenuItem {
  key: string;
  label: string;
  title?: string;
  /** Destructive: red, last, behind a hairline. Its onSelect asks first. */
  danger?: boolean;
  /** Starts a group: a hairline before it. */
  group?: boolean;
  /** Kept for callers that tag an item by name; not drawn. A
   * `skl-mi-group` class still starts a group, like `group`. */
  className?: string;
  /** A switch: on draws the check in the icon column. */
  checked?: boolean;
  onSelect(): void;
}

const stop = (e: SyntheticEvent) => e.stopPropagation();

const GROUP_CLASS = /(^|\s)skl-mi-group(\s|$)/;

/** The items as ui/Menu entries. */
export function overflowEntries(items: MenuItem[]): MenuEntry[] {
  const out: MenuEntry[] = [];
  for (const it of items) {
    if (out.length && (it.group || GROUP_CLASS.test(it.className || ""))) out.push({ kind: "group" });
    out.push({ id: it.key, label: it.label, danger: it.danger, checked: it.checked, onSelect: it.onSelect });
  }
  return out;
}

export function OverflowMenu({
  label,
  items,
}: {
  label: string;
  items: MenuItem[];
  /** No longer needed: the menu keeps itself on screen. */
  boundaryId?: string;
}) {
  const m = useMenuTrigger();
  if (!items.length) return null;
  return (
    <>
      <Tooltip label={label}>
        <button {...m.triggerProps} type="button" className={btnClass("quiet", "sm") + " btn-icon"} aria-label={label}>
          <Icon name="more" size={14} />
        </button>
      </Tooltip>
      {m.open && (
        // The menu is portalled to <body>, but React still bubbles its
        // events through this spot: a pick must not also click the card,
        // row or canvas the ⋯ sits on.
        <span style={{ display: "contents" }} onClick={stop} onMouseDown={stop} onPointerDown={stop} onDoubleClick={stop}>
          <Menu {...m.menuProps} label={label} align="end" entries={overflowEntries(items)} />
        </span>
      )}
    </>
  );
}
