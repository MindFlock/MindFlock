/** The bottom bar's usage item, at its far right (SPEC §5.5, OD-50):
 * `[C] 42% │ [Codex] 18%`, each agent in use with its own logo and its
 * 5-hour %, the one with the least room first, at most two (a narrow window
 * keeps one); an amber dot in front at 80% or more; every account out:
 * `[C] all waiting · 3:40 pm`. Opens the Usage popover upward
 * (components/usage/UsagePopover useUsagePopoverFrame).
 *
 * What it draws (each pool's account in use, the all-waiting form, the
 * `⇄ Work` flash after a switch) is this folder's UsagePill (T-119).
 *
 * With other computers linked: the accounts in use now on any of them, each
 * once, with where (`41% laptop │ 63% ml-rig`; usageAcross.ts). */

import { useInstances, useUsage } from "../../../../state/queries";
import { useUi } from "../../../../state/store";
import { useNow } from "../../../../lib/useNow";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem, type BarItemProps } from "../../registry";
import { useUsagePopoverFrame } from "../../../usage/UsagePopover";
import { usageItemModel, type UsageAnswer } from "./usageItemModel";
import { accountsAcross, acrossItem } from "./usageAcross";
import { rowsHere, useUsageSources } from "./useUsageSources";
import { UsagePill, pillTitle, useSwitchFlash } from "./UsagePill";
import "./usagePopover.css";

export const USAGE_ITEM_ID = "bottom.usage";

export function UsageItem({ folded }: BarItemProps) {
  const usage = useUsage().data as UsageAnswer | undefined;
  const focused = useUi((s) => s.focused);
  const rows = useInstances().data;
  const inst = focused ? rows?.find((r) => r.title === focused) : undefined;
  const now = useNow(60_000) / 1000;
  const flash = useSwitchFlash(usage);
  const own = usageItemModel(usage, {
    focusedAgent: inst ? inst.provider || inst.program : null,
    nowSec: now,
    max: folded === "short" ? 1 : undefined,
    rows: rowsHere(rows),
  });
  // Every computer's accounts, each once: the ones in use now and where.
  const m = acrossItem(accountsAcross(useUsageSources(), now), own, now, folded === "short" ? 1 : undefined);
  if (!m.agents.length && !m.cost && !flash) return null;
  return (
    <BarButton label={pillTitle(m, flash, now)} dot={m.dot && !flash ? "attn" : undefined} className="mf-usage-item">
      <UsagePill m={m} flash={flash} nowSec={now} />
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
  foldAs: { step: FOLD.usageOne, to: "short" },
});
