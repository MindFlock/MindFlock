/** A pane's Code map tab, as the pane mounts it: nothing until the tab is
 * first opened, then the map itself (./CodeMapTab's `CodeMap`, with the code
 * tree engine), fetched with the other pages that load on first open
 * (lazyPages.ts, lib/pagesChunk). Most panes never show their Map, and nine of them may be
 * on screen, so neither the code nor a fetch or poll is paid for until then. */

import { useEffect, useState } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";

export function CodeMapTab({ title, active }: { title: string; active: boolean }) {
  const [ever, setEver] = useState(active);
  useEffect(() => {
    if (active) setEver(true);
  }, [active]);
  const pages = usePagesChunk(ever || active);
  if (!ever) return null;
  if (!pages) return null; // the chunk is on its way (lib/pagesChunk)
  const { CodeMap } = pages;
  return <CodeMap title={title} active={active} />;
}
