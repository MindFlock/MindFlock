/** The bottom bar's usage item, at its far right (SPEC §5.5, OD-50): the
 * account in use on the computer you are working on (the focused session's
 * computer; this one when none is focused, or on Home), one logo and its
 * 5-hour %: `[C] 42%`; an amber dot in front at 80% or more; every account
 * of that agent out: `[C] all waiting · 3:40 pm`. When an account in use on
 * another of your computers is nearly out or waiting, a dot after it, never
 * its number (usageAcross workingItem). Opens the Usage popover upward
 * (components/usage/UsagePopover useUsagePopoverFrame), with every account
 * once and which computers use it.
 *
 * What it draws (the account in use, the all-waiting form, the `⇄ Work`
 * flash after a switch) is this folder's UsagePill (T-119). */

import { useInstances, useUsage } from "../../../../state/queries";
import { useNow } from "../../../../lib/useNow";
import { BarButton } from "../../BarItem";
import { registerBarItem, type BarItemProps } from "../../registry";
import { useUsagePopoverFrame } from "../../../usage/UsagePopover";
import type { UsageAnswer } from "./usageItemModel";
import { workingItem } from "./usageAcross";
import { useUsageSources } from "./useUsageSources";
import { UsagePill, pillTitle, useSwitchFlash } from "./UsagePill";
import "./usagePopover.css";

export const USAGE_ITEM_ID = "bottom.usage";

export function UsageItem({ ctx }: BarItemProps) {
  const usage = useUsage().data as UsageAnswer | undefined;
  const rows = useInstances().data;
  const inst = ctx.session ? rows?.find((r) => r.title === ctx.session) : undefined;
  const now = useNow(60_000) / 1000;
  const flash = useSwitchFlash(usage);
  const m = workingItem(useUsageSources(), inst?.device || "", inst ? inst.provider || inst.program : null, now);
  if (!m.agents.length && !m.cost && !flash && !m.elsewhere.length) return null;
  return (
    <BarButton label={pillTitle(m, flash, now)} dot={m.dot && !flash ? "attn" : undefined} className="mf-usage-item">
      <UsagePill m={m} flash={flash} nowSec={now} />
      {m.elsewhere.length > 0 && !flash && <span className="mf-usage-elsewhere" aria-hidden="true" />}
    </BarButton>
  );
}

registerBarItem({
  id: USAGE_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 90,
  label: "Usage",
  optional: true,
  render: UsageItem,
  popover: { title: "Usage", useFrame: useUsagePopoverFrame, width: 360 },
});
