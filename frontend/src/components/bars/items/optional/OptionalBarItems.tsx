/** The bars' items that 1.0 took away, back as switches that start OFF
 * (SPEC §12.0 rule 4, §12.2 T2 · T12 · T13 · T16; OD-80; T-162):
 *
 *   upper.version    the version beside the logo (Help always shows it)
 *   upper.scheduled  one click to Incoming › Scheduled, with how many
 *                    scheduled runs failed
 *   upper.ideas      one click to Ideas
 *
 * (bottom.memcpu, Memory and CPU numbers while calm, is part of the bottom
 * bar's computer item now: its menu shows them, items/computer.)
 *
 * Each is an ordinary optional bar item with `defaultShown: false`, so its
 * switch is the person's `ui.bars` tick: Appearance › Layout › Optional items
 * (settings/screens/AppearanceLayout.tsx) and the bar's own right-click "Show
 * in the bar" write the same thing. The upper bar is drawn by hand
 * (TopBar.tsx places these slots). */

import { Icon } from "../../../../icons";
import { useDoctor } from "../../../../state/queries";
import { useUi } from "../../../../state/store";
import { useScheduleStatus } from "../../../../lib/useScheduleStatus";
import { failingSchedules } from "../../../../lib/templates";
import { engineVersion } from "../../../sidebar/engineVersion";
import { btnClass } from "../../../ui/Button";
import { Tooltip } from "../../../ui/Tooltip";
import { registerBarItem } from "../../registry";
import "./optional.css";

export const VERSION_ITEM_ID = "upper.version";
export const SCHEDULED_ITEM_ID = "upper.scheduled";
export const IDEAS_ITEM_ID = "upper.ideas";
/** Retired: the bottom bar's computer item shows Memory and CPU in its menu
 * (a saved layout's tick is dropped, state/bars). Kept only because
 * Appearance › Layout › Optional items still names it: drop it with that
 * row. */
export const MEMCPU_ITEM_ID = "bottom.memcpu";

/** The version beside the logo: "1.0.0". */
export function VersionItem() {
  const v = engineVersion(useDoctor().data?.version);
  if (!v) return null;
  return (
    <span className="tb-version" title={"MindFlock v" + v}>
      {v}
    </span>
  );
}

/** Scheduled, one click from the upper bar (Alt+S does the same). */
export function ScheduledItem() {
  const openDialogFor = useUi((s) => s.openDialogFor);
  const sched = useScheduleStatus();
  const failed = failingSchedules(sched.templates, sched.status).length;
  const label = failed ? "Scheduled · " + failed + (failed === 1 ? " run failed" : " runs failed") : "Scheduled";
  return (
    <Tooltip label={label} kbd="Alt+S">
      <button
        type="button"
        id="tb-scheduled"
        className={btnClass("ghost", "sm") + " tb-opt"}
        aria-label={label}
        onClick={() => openDialogFor("intake", "scheduled")}
      >
        <Icon name="schedule" size={14} />
        Scheduled
        {failed > 0 && <span className="tb-opt-count">{failed}</span>}
      </button>
    </Tooltip>
  );
}

/** Ideas, one click from the upper bar. */
export function IdeasItem() {
  const openDialogFor = useUi((s) => s.openDialogFor);
  return (
    <Tooltip label="Ideas">
      <button type="button" id="tb-ideas" className={btnClass("ghost", "sm") + " tb-opt"} onClick={() => openDialogFor("ideas")}>
        <Icon name="idea" size={14} />
        Ideas
      </button>
    </Tooltip>
  );
}

registerBarItem({
  id: VERSION_ITEM_ID,
  bar: "upper",
  zone: "left",
  order: 5,
  label: "Version",
  optional: true,
  defaultShown: false,
  render: VersionItem,
});
registerBarItem({
  id: SCHEDULED_ITEM_ID,
  bar: "upper",
  zone: "right",
  order: 10,
  label: "Scheduled",
  optional: true,
  defaultShown: false,
  render: ScheduledItem,
});
registerBarItem({
  id: IDEAS_ITEM_ID,
  bar: "upper",
  zone: "right",
  order: 11,
  label: "Ideas",
  optional: true,
  defaultShown: false,
  render: IdeasItem,
});
