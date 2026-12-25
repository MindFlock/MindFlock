/** The bars' items that 1.0 took away, back as switches that start OFF
 * (SPEC §12.0 rule 4, §12.2 T2 · T12 · T13 · T16; OD-80; T-162):
 *
 *   upper.version    the version beside the logo (Help always shows it)
 *   upper.scheduled  one click to Incoming › Scheduled, with how many
 *                    scheduled runs failed
 *   upper.ideas      one click to Ideas
 *   bottom.memcpu    Memory and CPU numbers while this computer is calm
 *                    (the memory item says "Memory tight" / "CPU busy" by
 *                    itself when it is not)
 *
 * Each is an ordinary optional bar item with `defaultShown: false`, so its
 * switch is the person's `ui.bars` tick: Appearance › Layout › Optional items
 * (settings/screens/AppearanceLayout.tsx) and the bar's own right-click "Show
 * in the bar" write the same thing. The upper bar is drawn by hand
 * (TopBar.tsx places these two slots); the bottom bar draws from the
 * registry. */

import { useState } from "react";
import { Icon } from "../../../../icons";
import { useDoctor, useMemory } from "../../../../state/queries";
import { useUi } from "../../../../state/store";
import { useScheduleStatus } from "../../../../lib/useScheduleStatus";
import { failingSchedules } from "../../../../lib/templates";
import { engineVersion } from "../../../sidebar/engineVersion";
import { fmtUsedOfTotal, machineFromReading } from "../../../usage/memoryModel";
import { btnClass } from "../../../ui/Button";
import { Tooltip } from "../../../ui/Tooltip";
import { BarButton } from "../../BarItem";
import { registerBarItem } from "../../registry";
import { ThisComputerPopover } from "../memory/MemoryPopover";
import { shortNow } from "../memory/memoryItemModel";
import type { MemoryReading } from "../../../../api/types";
import "./optional.css";

export const VERSION_ITEM_ID = "upper.version";
export const SCHEDULED_ITEM_ID = "upper.scheduled";
export const IDEAS_ITEM_ID = "upper.ideas";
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

/** "Memory 9.1 of 16 GB · CPU 18%", or "" when the reading has neither.
 * Pure. */
export function calmNumbers(r: MemoryReading | null | undefined): string {
  if (!r) return "";
  const m = machineFromReading(r);
  const mem = fmtUsedOfTotal(m.usedMb, m.totalMb);
  const util = r.cpu?.util;
  const cpu = typeof util === "number" && Number.isFinite(util) ? "CPU " + Math.round(util) + "%" : "";
  return [mem ? "Memory " + mem.replace(" / ", " of ") : "", cpu].filter(Boolean).join(" · ");
}

/** Memory and CPU numbers while this computer is calm; nothing while it runs
 * short (the memory item speaks then). Opens the This computer popover. */
export function MemCpuItem() {
  const { data } = useMemory();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const text = shortNow(data) ? "" : calmNumbers(data);
  if (!text) return null;
  return (
    <>
      <BarButton label="This computer: what is using memory and CPU" mono active={!!anchor} onClick={(el) => setAnchor((a) => (a ? null : el))}>
        {text}
      </BarButton>
      {anchor && <ThisComputerPopover anchor={anchor} onClose={() => setAnchor(null)} />}
    </>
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
registerBarItem({
  id: MEMCPU_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 79,
  label: "Memory and CPU",
  optional: true,
  defaultShown: false,
  render: MemCpuItem,
});
