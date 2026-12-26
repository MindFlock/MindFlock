/** A pane's Code map tab, as the pane mounts it: nothing until the tab is
 * first opened, then the map itself (./CodeMapTab's `CodeMap`, with the code
 * tree engine), fetched with the other pages that load on first open
 * (lazyPages.ts). Most panes never show their Map, and nine of them may be
 * on screen, so neither the code nor a fetch or poll is paid for until then. */

import { lazy, Suspense, useEffect, useState } from "react";

const LazyCodeMap = lazy(() => import("../../lazyPages").then((m) => ({ default: m.CodeMap })));

export function CodeMapTab({ title, active }: { title: string; active: boolean }) {
  const [ever, setEver] = useState(active);
  useEffect(() => {
    if (active) setEver(true);
  }, [active]);
  if (!ever) return null;
  return (
    <Suspense fallback={null}>
      <LazyCodeMap title={title} active={active} />
    </Suspense>
  );
}
