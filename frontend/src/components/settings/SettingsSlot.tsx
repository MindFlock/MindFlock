/** Settings as the app mounts it: nothing until it is first opened, then the
 * page itself (./SettingsPage), fetched with the other pages that load on
 * first open (lazyPages.ts, SPEC §16; lib/pagesChunk). Once opened it stays mounted, closed
 * or not, as it always was: the page draws nothing while closed. */

import { useEffect, useState } from "react";
import { usePagesChunk } from "../../lib/pagesChunk";
import { pageShown, useUi } from "../../state/store";

export function SettingsSlot(props: { onOpenSysLogsPane?: () => void }) {
  const open = useUi((s) => pageShown(s)?.name === "settings");
  const [ever, setEver] = useState(open);
  useEffect(() => {
    if (open) setEver(true);
  }, [open]);
  const pages = usePagesChunk(open || ever);
  if (!open && !ever) return null;
  if (!pages) return null; // the chunk is on its way (lib/pagesChunk)
  const { SettingsPage } = pages;
  return <SettingsPage {...props} />;
}
