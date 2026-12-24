/** The bottom bar's usage item, at its far right (SPEC §5.5, OD-50):
 * `[C] 42% │ [Codex] 18%`, each agent in use with its own logo and its
 * 5-hour %, the one with the least room first, at most two (a narrow window
 * keeps one); an amber dot in front at 80% or more; every account out:
 * `[C] all waiting · 3:40 pm`. Opens the Usage popover upward
 * (components/usage/UsagePopover useUsagePopoverFrame).
 *
 * The one-account form. The per-pool form (the in-use account, the
 * `⇄ Work` flash) is T-119's, in this folder's UsagePill. */

import { Fragment } from "react";
import { useInstances, useUsage } from "../../../../state/queries";
import { useUi } from "../../../../state/store";
import { useNow } from "../../../../lib/useNow";
import { AgentLogo } from "../../../ui/AgentLogo";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem, type BarItemProps } from "../../registry";
import { useUsagePopoverFrame } from "../../../usage/UsagePopover";
import { agentItemText, usageItemModel, type UsageAnswer } from "./usageItemModel";
import "./usagePopover.css";

export const USAGE_ITEM_ID = "bottom.usage";

export function UsageItem({ folded }: BarItemProps) {
  const usage = useUsage().data as UsageAnswer | undefined;
  const focused = useUi((s) => s.focused);
  const rows = useInstances().data;
  const inst = focused ? rows?.find((r) => r.title === focused) : undefined;
  const now = useNow(60_000) / 1000;
  const m = usageItemModel(usage, {
    focusedAgent: inst ? inst.provider || inst.program : null,
    nowSec: now,
    max: folded === "short" ? 1 : undefined,
  });
  if (!m.agents.length && !m.cost) return null;
  return (
    <BarButton label={m.title} dot={m.dot ? "attn" : undefined} className="mf-usage-item">
      {m.agents.length
        ? m.agents.map((a, i) => (
            <Fragment key={a.agent}>
              {i > 0 && <span className="mf-usage-sep" aria-hidden="true" />}
              <span className="mf-usage-one" data-agent={a.agent}>
                <AgentLogo agent={a.agent} size={12} decorative />
                <span>{agentItemText(a, now)}</span>
              </span>
            </Fragment>
          ))
        : m.cost && (
            <span className="mf-usage-one" data-agent={m.cost.agent}>
              <AgentLogo agent={m.cost.agent} size={12} decorative />
              <span>{m.cost.text}</span>
            </span>
          )}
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
