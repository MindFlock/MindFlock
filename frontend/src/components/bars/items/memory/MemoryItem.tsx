/** The bottom bar's memory item (memoryItemModel): `● Memory tight` or
 * `● CPU busy` while this computer runs short, `Eased · 1 moved` for 10
 * minutes after (the episode's moves, read only then), nothing while it is
 * calm. It opens the This computer popover (MemoryPopover) upward from
 * itself. */

import { useEffect, useState } from "react";
import { useMemory } from "../../../../state/queries";
import { useNow } from "../../../../lib/useNow";
import { BarButton } from "../../BarItem";
import { registerBarItem } from "../../registry";
import { ThisComputerPopover, useMemoryEpisode } from "./MemoryPopover";
import { easedMoved, memoryItemState, type ShortTrack } from "./memoryItemModel";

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
  // "Eased · 1 moved": what the episode that just eased moved, asked for
  // only while the item says Eased.
  const eased = memoryItemState(data, track, now).view?.kind === "eased";
  const episode = useMemoryEpisode(eased);
  const state = memoryItemState(data, track, now, eased ? easedMoved(episode, now) : 0);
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
      {anchor && <ThisComputerPopover anchor={anchor} onClose={() => setAnchor(null)} />}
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
