/** The rail's head row: "Find a session" (the quick switcher, lib/
 * sessionFinder — "/" from anywhere outside a text field or terminal) and
 * the order control beside it. It replaced the "Filter by name or branch…"
 * box: the rail no longer narrows; the finder looks through every session,
 * on every device, by name, branch, task and device. */

import { useSyncExternalStore } from "react";
import { useUi } from "../../state/store";
import { RAIL_SORT_LABEL, type RailSortMode } from "../../lib/railSort";
import { openSessionFinder } from "../../lib/sessionFinder";
import { keymapVersion, subscribeKeymap } from "../../lib/keymap";
import { usableShortcuts } from "../palette/ShortcutsSheet";
import { Icon } from "../../icons";

/** The order control: Manual (the default) or Needs you first (lib/
 * railSort). One press flips it; Customize → Session list has the same
 * choice for when the row is hidden. The same ⇅ either way — lit (accent
 * fill) for Needs you first — so the row never shifts. */
export function RailSortToggle() {
  const mode = useUi((s) => s.railSort);
  const setMode = useUi((s) => s.setRailSort);
  const next: RailSortMode = mode === "manual" ? "needs_you" : "manual";
  const on = mode === "needs_you";
  return (
    <button
      id="rail-sort-toggle"
      type="button"
      className={"rail-sort-toggle" + (on ? " on" : "")}
      aria-pressed={on}
      aria-label={"Order: " + RAIL_SORT_LABEL[mode] + " — switch to " + RAIL_SORT_LABEL[next]}
      title={
        "Order: " +
        RAIL_SORT_LABEL[mode] +
        (on
          ? " — sessions that need you rise to the top by themselves (calmly: never while the pointer is over the list). Click for Manual."
          : " — your drag order. Click for Needs you first: sessions that need you rise to the top, your order kept inside each group.")
      }
      onClick={() => setMode(next)}
    >
      <Icon name="sort" size={14} />
    </button>
  );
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
      title={"Find a session by name, branch, task or device" + (key ? " (" + keys.join(" / ") + ")" : "")}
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
        title={"Find a session by name, branch, task or device" + (key ? " (" + keys.join(" / ") + ")" : "")}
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
