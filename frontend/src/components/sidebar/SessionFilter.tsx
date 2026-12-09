/** Sidebar session filter (port of initSidebarFilter, app.js section 9).
 *
 * Shown when Customize → "Filter box" is on (the default). Off, "/" summons it
 * for one search: it goes away again when it loses focus empty. */

import { useUi } from "../../state/store";
import { RAIL_SORT_LABEL, type RailSortMode } from "../../lib/railSort";

/** The order control beside the box: Manual (the default) or Needs you first
 * (lib/railSort). One press flips it; Customize → Session list has the same
 * choice for when the box is hidden. The same ⇅ either way — lit (accent
 * fill) for Needs you first — so the filter row never shifts. */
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
      <span aria-hidden="true">⇅</span>
    </button>
  );
}

export function SessionFilter() {
  const filter = useUi((s) => s.filter);
  const setFilter = useUi((s) => s.setFilter);
  const peek = useUi((s) => s.filterPeek && !s.showFilter);
  const setFilterPeek = useUi((s) => s.setFilterPeek);
  return (
    <div id="sidebar-search">
      <input
        id="session-filter"
        type="text"
        placeholder="Filter by name or branch…  ( / )"
        autoComplete="off"
        spellCheck={false}
        aria-label="Filter sessions"
        value={filter}
        autoFocus={peek}
        onChange={(e) => setFilter(e.target.value)}
        onBlur={(e) => {
          if (peek && !e.target.value.trim()) setFilterPeek(false);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            setFilter("");
            setFilterPeek(false);
            (e.target as HTMLInputElement).blur();
          }
        }}
      />
      <button
        id="session-filter-clear"
        type="button"
        title="Clear filter"
        aria-label="Clear filter"
        onClick={(e) => {
          setFilter("");
          (
            (e.currentTarget.previousElementSibling as HTMLInputElement) || null
          )?.focus();
        }}
      >
        ✕
      </button>
      <RailSortToggle />
    </div>
  );
}
