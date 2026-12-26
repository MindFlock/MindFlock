/** The rail's head row: "Find a session" (the quick switcher, lib/
 * sessionFinder — "/" from anywhere outside a text field or terminal) and
 * the order control beside it. It replaced the "Filter by name or branch…"
 * box: the rail no longer narrows; the finder looks through every session,
 * on every device, by name, branch, task and device. */

import { useSyncExternalStore } from "react";
import { useUi } from "../../state/store";
import { SORT_DETAIL, SORT_LABEL, sortChoices, type RailSort } from "./order";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { Tooltip } from "../ui/Tooltip";
import { btnClass } from "../ui/Button";
import { openSessionFinder } from "../../lib/sessionFinder";
import { keymapVersion, subscribeKeymap } from "../../lib/keymap";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { Icon } from "../../icons";

/** Sort ▾ (SPEC §5.2, ./order): What waits on you first (the default), By
 * name, By project — and a saved 0.24 choice (Your own order, Needs you
 * first) while it is the one in use, so it keeps its exact effect until the
 * person picks another. Customize → Session list has the same choice for
 * when the head is hidden. Lit while a fixed order is in use. */
export function RailSortToggle() {
  const mode = useUi((s) => s.railSort);
  const setMode = useUi((s) => s.setRailSort);
  const m = useMenuTrigger();
  const words = "Order: " + SORT_LABEL[mode] + " (" + SORT_DETAIL[mode] + ")";
  return (
    <>
      <Tooltip label={words}>
        <button
          {...m.triggerProps}
          id="rail-sort-toggle"
          type="button"
          className={btnClass("ghost", "sm") + " rail-sort-toggle" + (mode !== "fleet" ? " on" : "")}
          aria-label={words + " — change the order"}
        >
          <Icon name="sort" size={14} />
        </button>
      </Tooltip>
      {m.open && (
        <Menu
          {...m.menuProps}
          label="Order the sessions"
          align="end"
          entries={sortEntries(mode, setMode)}
        />
      )}
    </>
  );
}

/** Sort ▾'s rows: one per choice, the one in use checked. Pure. */
export function sortEntries(mode: RailSort, choose: (mode: RailSort) => void): MenuEntry[] {
  return sortChoices(mode).map((c) => ({
    id: "sort." + c,
    label: SORT_LABEL[c],
    sub: SORT_DETAIL[c][0].toUpperCase() + SORT_DETAIL[c].slice(1),
    checked: c === mode,
    onSelect: () => choose(c),
  }));
}

/** A magnifier drawn in the text colour (no icon font, no new colour). */
function FindGlyph() {
  return (
    <svg className="rail-find-glyph" width="12" height="12" viewBox="0 0 16 16" aria-hidden="true">
      <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.6" />
      <path d="M10.6 10.6 14 14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

/** The head's Find button (SidebarHead): the same finder, as a magnifier.
 * Customize → Session list → Find a session hides it ("/" still opens it). */
export function RailFindButton({ className }: { className?: string }) {
  useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
  const keys = usableShortcuts("filter");
  const key = keys[0] || "";
  return (
    <button
      id="rail-find"
      type="button"
      className={className}
      title={"Find a session by name, branch, task or computer" + (key ? " (" + keys.join(" / ") + ")" : "")}
      aria-label="Find a session"
      aria-keyshortcuts={key || undefined}
      onClick={() => openSessionFinder()}
    >
      <Icon name="search" size={14} />
    </button>
  );
}

export function RailFind() {
  // The key off the live keymap, rebinds included ("/" by default).
  useSyncExternalStore(subscribeKeymap, keymapVersion, keymapVersion);
  const keys = usableShortcuts("filter");
  const key = keys[0] || "";
  return (
    <div id="rail-find-row">
      <button
        id="rail-find"
        type="button"
        title={"Find a session by name, branch, task or computer" + (key ? " (" + keys.join(" / ") + ")" : "")}
        aria-keyshortcuts={key || undefined}
        onClick={() => openSessionFinder()}
      >
        <FindGlyph />
        <span className="rail-find-word">Find a session</span>
        {key && <kbd className="rail-find-key">{key}</kbd>}
      </button>
      <RailSortToggle />
    </div>
  );
}
