/** The "Memory is low" confirm a person's own start gets (lib/memoryConfirm
 * holds the rules; this is the surface, a ui/Confirm). Opens by itself when a
 * New, Duplicate, Start, Start all, Resume or Wake comes back 409
 * `memory_confirm`, and settles the waiting start:
 *   Put idle agents to sleep first (the quiet link) · Don't start · Start anyway.
 * Critically low: the go-ahead is red and takes a click (Enter never starts
 * it). Electron has no window.confirm: this is the app's own dialog. */

import { useSyncExternalStore } from "react";
import { Confirm } from "../ui/Confirm";
import { currentMemoryConfirm, subscribeMemoryConfirm } from "../../lib/memoryConfirm";

export function MemoryLowDialog() {
  const p = useSyncExternalStore(subscribeMemoryConfirm, currentMemoryConfirm, currentMemoryConfirm);
  if (!p) return null;
  const critical = p.body.level === "critical";
  return (
    <Confirm
      id="memory-confirm"
      panelId="memory-confirm-card"
      role="alertdialog"
      title={(critical ? "Memory is critically low. Start " : "Memory is low. Start ") + p.what + "?"}
      body={p.body.message}
      verb="Start anyway"
      destructive={critical}
      keepLabel="Don't start"
      onConfirm={() => p.resolve("start")}
      onCancel={() => p.resolve("cancel")}
      quiet={p.canSleep ? { label: "Put idle agents to sleep first", onClick: () => p.resolve("sleep") } : undefined}
    >
      <p className="mc-what">
        {critical
          ? "MindFlock won't start " + p.what + " unless you say so. Putting idle agents to sleep frees their memory and keeps their conversations."
          : "Agents that start by themselves are waiting until memory recovers. Putting idle agents to sleep frees their memory and keeps their conversations."}
      </p>
    </Confirm>
  );
}
