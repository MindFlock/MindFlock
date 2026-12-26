/** The "Memory is tight" confirm a person's own start gets (lib/memoryConfirm
 * holds the rules; this is the surface, a ui/Confirm). Opens by itself when a
 * New, Duplicate, Start, Start all, Resume or Wake comes back 409
 * `memory_confirm`, and settles the waiting start.
 *
 * The filled default (Enter) is the safe choice (first-time judge, finding
 * 6: Enter did the risky thing under "may freeze the machine"):
 *   Start anyway (the quiet link) · Don't start · Put idle agents to sleep first.
 * Once the idle agents were put to sleep for this start (and it is still
 * tight), the go-ahead is "Start anyway" and Enter never presses it; red
 * when memory is very tight. Electron has no window.confirm: this is the
 * app's own dialog. */

import { useSyncExternalStore } from "react";
import { Confirm } from "../ui/Confirm";
import { currentMemoryConfirm, subscribeMemoryConfirm } from "../../lib/memoryConfirm";

export const SLEEP_FIRST = "Put idle agents to sleep first";
export const START_ANYWAY = "Start anyway";

export function MemoryLowDialog() {
  const p = useSyncExternalStore(subscribeMemoryConfirm, currentMemoryConfirm, currentMemoryConfirm);
  if (!p) return null;
  const critical = p.body.level === "critical";
  const start = () => p.resolve("start");
  return (
    <Confirm
      id="memory-confirm"
      panelId="memory-confirm-card"
      role="alertdialog"
      title={(critical ? "Memory is very tight. Start " : "Memory is tight. Start ") + p.what + "?"}
      body={p.body.message}
      verb={p.canSleep ? SLEEP_FIRST : START_ANYWAY}
      destructive={!p.canSleep && critical}
      noEnter={!p.canSleep}
      keepLabel="Don't start"
      onConfirm={p.canSleep ? () => p.resolve("sleep") : start}
      onCancel={() => p.resolve("cancel")}
      quiet={p.canSleep ? { label: START_ANYWAY, onClick: start } : undefined}
    >
      <p className="mc-what">
        {critical
          ? "MindFlock won't start " + p.what + " unless you say so. Putting idle agents to sleep frees their memory and keeps their conversations."
          : "Agents that start by themselves are waiting until memory recovers. Putting idle agents to sleep frees their memory and keeps their conversations."}
      </p>
    </Confirm>
  );
}
