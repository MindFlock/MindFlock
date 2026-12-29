/** The bottom bar, mounted (SPEC §5.5): 30 px at the window's foot, what is
 * true right now. Each computer's free disk space, then the focused
 * session's facts at the left (items/disk, items/session),
 * this computer and the accounts at the right (items/memory, items/usage;
 * devices and working · queued come with their own items). Each item
 * registers itself when its module loads; this file loads them and draws
 * <Bar name="bottom"> from the shell's state. */

import { useUi } from "../../state/store";
import type { MainView } from "../../state/store";
import { Bar } from "./BarItem";
import type { BarContext, BarView } from "./registry";
// The disk item first at the left, before the session's facts.
import "./items/disk/DiskItem";
import "./items/session/SessionItems";
import "./items/fleet/FleetItem";
// Guest links ("2 guest links" while any is open) live with the people.
import "../sidebar/PeopleGroups";
import "./items/devices/DevicesItem";
import "./items/memory/MemoryItem";
import "./items/optional/OptionalBarItems";
import "./items/usage/UsageItem";
import "./items/notice/NoticeItem";

/** Today's main views in the bars' words: the grid is Terminals, the Routes
 * page and its Canvas (the sky) are Routes, the deck is Needs you. */
export function barViewOf(view: MainView): BarView {
  return view === "routes" || view === "sky" ? "routes" : view === "decisions" ? "needs-you" : view === "reports" ? "reports" : "terminals";
}

export function BottomBar() {
  const view = useUi((s) => s.view);
  const session = useUi((s) => s.focused);
  const overlay = useUi((s) => s.openDialog !== null);
  const ctx: BarContext = { view: barViewOf(view), session, overlay };
  return <Bar name="bottom" ctx={ctx} className="mf-bottom-bar" />;
}
