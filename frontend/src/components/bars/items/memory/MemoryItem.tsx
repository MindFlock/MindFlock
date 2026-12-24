/** The bottom bar's memory item (memoryItemModel): `● Memory tight` or
 * `● CPU busy` while this computer runs short, `Eased` for 10 minutes after,
 * nothing while it is calm. It opens today's memory popover (usage/
 * OverallMemory MemoryPopAt) upward from itself; the This computer popover
 * that replaces it is T-109's. */

import { useEffect, useState } from "react";
import { useMemory } from "../../../../state/queries";
import { useNow } from "../../../../lib/useNow";
import { BarButton } from "../../BarItem";
import { registerBarItem } from "../../registry";
import { MemoryPopAt } from "../../../usage/OverallMemory";
import { memoryItemState, type ShortTrack } from "./memoryItemModel";

export const MEMORY_ITEM_ID = "bottom.memory";

// Kept across remounts (a view change redraws the bar): "Eased" counts its
// ten minutes from the last reading that ran short, wherever it was seen.
let track: ShortTrack = null;

/** Tests only. */
export function _resetMemoryItem(): void {
  track = null;
}

export function MemoryItem() {
  const { data } = useMemory();
  const now = useNow(30_000);
  const state = memoryItemState(data, track, now);
  track = state.track;
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const view = state.view;
  // The item went away while its popover was open: close it.
  useEffect(() => {
    if (!view) setAnchor(null);
  }, [view]);
  if (!view) return null;
  return (
    <>
      <BarButton
        label={view.title}
        dot={view.dot ? "attn" : undefined}
        icon={view.kind === "eased" ? "check" : undefined}
        active={!!anchor}
        onClick={(el) => setAnchor((a) => (a ? null : el))}
      >
        {view.text}
      </BarButton>
      {anchor && <MemoryPopAt anchor={anchor} onClose={() => setAnchor(null)} />}
    </>
  );
}

registerBarItem({
  id: MEMORY_ITEM_ID,
  bar: "bottom",
  zone: "right",
  order: 80,
  label: "Memory",
  render: MemoryItem,
});
