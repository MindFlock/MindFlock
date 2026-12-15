/** The top bar's gauges: the agent's usage, the CPU and the memory, always
 * in sight at the bar's right end (the owner, 2026-12-14: "things we always
 * want to see" — at the rail's foot they took rows sessions could use).
 * Usage first, then CPU, then Mem: "Claude 42%  CPU 31%  Mem 3.3/25 GB".
 *
 * Each is still its bar key's switch in Customize → Sidebar ("usage",
 * "memory"; sidebar/barDefs GAUGE_BARS), and the calm first hour keeps them
 * hidden as it did in the rail. Lives in the bar's drag tail (.tb-drag), so
 * the wordmark stays centred between two equal zones; the gaps between the
 * gauges still drag the desktop window, the gauges themselves do not.
 *
 * Narrow windows: the bar's fit (TopBar fitTopBar, #topbar[data-gauges])
 * drops the labels, then draws each gauge as a coloured dot with its
 * tooltip — after the version and the foldable items have made room, and
 * before the word "MindFlock" would go. */

import { forwardRef } from "react";
import { useUi } from "../../state/store";
import { useCalm } from "../../lib/useCalm";
import { calmHidesBar } from "../../lib/calm";
import { OverallMemory } from "./OverallMemory";
import { OverallUsage } from "./OverallUsage";

/** Whether a gauge's bar key is on: not hidden in Customize, and not one the
 * calm first hour hides while the person never chose (Sidebar's own rule). */
export function gaugeOn(key: string, o: { hidden: Set<string>; calm: boolean; explicit: boolean }): boolean {
  return !o.hidden.has(key) && !(o.calm && !o.explicit && calmHidesBar(key));
}

export const TopGauges = forwardRef<HTMLDivElement>(function TopGauges(_props, ref) {
  const hidden = useUi((s) => s.hiddenBars);
  const explicit = useUi((s) => s.barsExplicit);
  const calm = useCalm();
  const on = (k: string) => gaugeOn(k, { hidden, calm, explicit });
  const usage = on("usage");
  const memory = on("memory");
  if (!usage && !memory) return null;
  return (
    <div className="tb-gauges" id="tb-gauges" ref={ref} role="group" aria-label="Usage, CPU and memory">
      {usage && <OverallUsage />}
      {memory && <OverallMemory />}
    </div>
  );
});
